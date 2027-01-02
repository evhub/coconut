#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Renames variables in compiled code (such as those of where statements), following Python's scoping rules.

The variables that a where statement's block defines are only available in its statement, and those that a case of a
case def binds are only available in that case, which is done by renaming them (for a case def, only when another case
uses the same name for something else). What has to be renamed is only known once the block or case has been compiled
(which, for a block, comes after the statement that uses it), and depends on what each name in the compiled code refers
to, which this works out from the compiled code itself (rather than from the source), since that's what Python's scoping
rules get applied to, and since it includes the code that Coconut generates. The compiled code can't be parsed with
Python's own ast or symtable, since it can use the syntax of a newer Python than the one that's running the compiler, and
since it still has references to strings, etc. in it.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import ast
from collections import OrderedDict

from coconut.constants import (
    PY2,
    const_vars,
    openindent,
    closeindent,
    strwrapper,
    unwrapper,
    lnwrapper,
    reserved_prefix,
    comp_var_prefix,
    wildcard,
    func_var,
    lambda_func_start,
    is_data_var,
)
from coconut.compiler.util import (
    lazy_regex,
    is_private_name,
    mangle_private_names,
    ln_marker_pattern,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# what the names that an augmented assignment that's compiled to a normal one assigns to start with when it's the statement
#  of a where statement, as in 'x |>= f where: ...', so that they can be told apart from any others in it
where_target_prefix = reserved_prefix + "_where_target_"

# the lines around the code of a case of a match expression whose pattern binds any of the names that a where block for it
#  does, where the first one has those names after it
case_names_start = reserved_prefix + "_case_names_start"
case_names_end = reserved_prefix + "_case_names_end"
innermost_case_names_regex = lazy_regex(
    r"^([ \t" + openindent + closeindent + r"]*)" + case_names_start + r"([^\n]*)\n"
    + r"((?:(?!" + case_names_start + r").)*?)" + case_names_end + r"\n",
    re.M | re.S,
)

# kinds of tokens
NAME, OP, STR, RAW_STR, PASSTHROUGH, NEWLINE, INDENT, DEDENT, OTHER, END = range(10)

token_regex = lazy_regex(
    r"(?P<space>(?:[ \t\f\r]|\\\n)+)"
    # (what comes before the quotes of a string isn't a name)
    r"|(?P<prefix>(?<!\w)[bBrRuUfFtT]{1,2}(?=[\"'" + strwrapper + r"]))"
    r"|(?P<name>[^\W\d]\w*)"
    r"|(?P<number>0[xXoObB][0-9a-fA-F_]+|(?:[0-9][0-9_]*(?:\.(?!\.)[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][-+]?[0-9_]+)?[jJ]?)"
    r"|" + strwrapper + r"(?P<str>[0-9]+)" + unwrapper
    + r"|#(?P<comment>[0-9]+)" + unwrapper
    + r"|\\\\?(?P<passthrough>[0-9]+)" + unwrapper
    + r"|(?P<ln>" + ln_marker_pattern + r")"
    r"|(?P<raw_comment>\#[^\n]*)"
    r"|(?P<raw_str>'''(?:[^\\]|\\.)*?'''|\"\"\"(?:[^\\]|\\.)*?\"\"\"|'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\")"
    r"|(?P<op>:=|[=!<>]=|->|\.\.\.|(?:\*\*|//|>>|<<|[-+*/%@&|^])=?|.)",
    re.U | re.S,
)

type_comment_regex = lazy_regex(r"(\s*type:\s*)(?!ignore\b)(.*)", re.S)

open_brackets = ("(", "[", "{")
close_brackets = (")", "]", "}")

assign_ops = frozenset(("=", "+=", "-=", "*=", "/=", "%=", "@=", "&=", "|=", "^=", "**=", "//=", ">>=", "<<="))

# the names of the functions that Coconut makes for code that isn't in one, such as a pattern in an expression, or for the
#  default of a pattern-matching function's argument, and of the functions that build functions
made_func_name_regex = lazy_regex(reserved_prefix + r"_(?:matches|matches_section|match_(?:comp|default|outer|temp)|\w+_builder)_[0-9]+\Z")

# what the builder of a statement lambda gets the locals of where it's called as (see Compiler.handle_expr_scope_closure)
lambda_locals_regex = lazy_regex(reserved_prefix + r"_lambda_locals_[0-9]+\Z")

# what looks like a name in a Python pattern but doesn't bind one
not_bound_in_patterns = frozenset((wildcard, "as") + const_vars)

# (is not and not in only count once)
comparison_ops = frozenset(("<", ">", "<=", ">=", "==", "!=", "in", "is"))

# the name in the namespace of a copyclosure function of what gets the class that it's in, if it uses it (see SuperFinder)
class_getter_var = reserved_prefix + "_get_cls"

# what ends the body of a lambda that isn't in brackets of its own
lambda_end_toks = frozenset((",", ":", "=", ";", "for", "async", "as"))

# -----------------------------------------------------------------------------------------------------------------------
# TOKENS:
# -----------------------------------------------------------------------------------------------------------------------


class Token(object):
    """A token of compiled code, whose text gets changed to rename things."""
    __slots__ = ("kind", "text", "ref", "close")

    def __init__(self, kind, text, ref=None):
        self.kind = kind
        self.text = text
        # the index of what a token that's a reference refers to
        self.ref = ref
        # for what opens brackets or a block, the index of what closes it (if anything does)
        self.close = None


def tokenize(code):
    """Split compiled code into tokens, returning (all of them, those that matter to Python, followed
    by ENDs, [(index in those of what comes after it, token) for each comment])."""
    all_toks = []
    toks = []
    comments = []
    open_inds = []
    # (index, index of what it closes or None) for each of the last DEDENTs, if only NEWLINEs have come after them
    last_dedents = []
    for match in token_regex.finditer(code):
        group = match.lastgroup
        text = match.group()
        kind = OTHER
        ref = None
        if group == "name":
            kind = NAME
        elif group == "str":
            kind = STR
            ref = match.group("str")
        elif group == "raw_str":
            kind = RAW_STR
        elif group == "passthrough":
            kind = PASSTHROUGH
            ref = match.group("passthrough")
        elif group == "comment":
            ref = match.group("comment")
        elif group == "op":
            in_brackets = open_inds and toks[open_inds[-1]].kind == OP
            if text == "\n":
                kind = OTHER if in_brackets else NEWLINE
            elif text == openindent:
                kind = OTHER if in_brackets else INDENT
            elif text == closeindent:
                kind = OTHER if in_brackets else DEDENT
            else:
                kind = OP
        tok = Token(kind, text, ref)
        all_toks.append(tok)
        if group == "comment":
            comments.append((len(toks), tok))
        if kind == OTHER and group != "number":
            continue
        if kind == INDENT and last_dedents:
            # (without a header between them, a dedent and then an indent just go on with the same block, as in the compiled
            #  code of a pattern-matching function between what matches its patterns and its body)
            dedent_ind, open_ind = last_dedents.pop()
            toks[dedent_ind].kind = tok.kind = NEWLINE
            if open_ind is not None:
                toks[open_ind].close = None
                open_inds.append(open_ind)
            toks.append(tok)
            continue
        if kind not in (NEWLINE, DEDENT):
            last_dedents = []
        if kind == OP and text in open_brackets or kind == INDENT:
            open_inds.append(len(toks))
        elif kind == OP and text in close_brackets or kind == DEDENT:
            open_ind = None
            if open_inds and (toks[open_inds[-1]].kind == INDENT) == (kind == DEDENT):
                open_ind = open_inds.pop()
                toks[open_ind].close = len(toks)
            if kind == DEDENT:
                last_dedents.append((len(toks), open_ind))
        toks.append(tok)
    # (what comes next is looked at up to four tokens ahead)
    toks += [Token(END, "")] * 4
    return all_toks, toks, comments


def join_toks(toks):
    """Join the given tokens (all of those of some code) back into code."""
    return "".join([tok.text for tok in toks])


# -----------------------------------------------------------------------------------------------------------------------
# SCOPES:
# -----------------------------------------------------------------------------------------------------------------------


class Scope(object):
    """A scope of compiled code."""
    __slots__ = ("kind", "parent", "bound", "declared", "field_defaults", "leaky_brackets", "clauses_start", "is_generator", "first_param", "def_scope", "name", "is_made", "first_iterable", "exec_call")

    def __init__(self, kind, parent=None):
        # one of:
        # - "root": the one that the where statement is in, or that a case of a case def would have if it were a function of
        #    its own
        # - "function": that of a function or lambda
        # - "class": that of a class body, whose names aren't visible in the functions, etc. in it
        # - "comprehension"
        # - "transparent": the one that type parameters are in, in which the names of the class body it's in are visible
        # - "exec": the namespace that code in an exec is run in, in which those are visible, including in the functions in it
        self.kind = kind
        self.parent = parent
        # {each name it binds: how many uses of names came before it did}
        self.bound = {}
        # {each name it declares: "global" or "nonlocal"}
        self.declared = {}
        # whether the default values of the fields of the data type that this is the body of are still to come
        self.field_defaults = False
        # if it's that of a list comprehension in code that Python 2, which runs those in the scope that they're in, might run,
        #  the tokens of its brackets
        self.leaky_brackets = None
        # if it's that of a comprehension, how many uses of names came before its for clauses, which come after its elements
        self.clauses_start = None
        # whether it's that of a generator expression
        self.is_generator = False
        # if it's that of a function or lambda, its first parameter, if that's one that takes a positional argument
        self.first_param = None
        # if it's that of a function, the scope that its definition is in
        self.def_scope = None
        # if it's that of a class body or a function (other than a lambda), what that's called
        self.name = None
        # whether it's that of a function, lambda, or generator expression that Coconut makes for code that isn't in one, or of the
        #  code in an exec
        self.is_made = False
        # if it's that of a comprehension whose first iterable is just a name, that name
        self.first_iterable = None
        # if it's that of the code in an exec, the tokens of (the function that runs it, the name of the variable with its namespace,
        #  the string with the code)
        self.exec_call = None


class NameUse(object):
    """A use of a name that might be one of the variables being renamed."""
    __slots__ = ("tok", "name", "scope", "num", "kind", "other_tok")

    def __init__(self, tok, name, scope, num, kind, other_tok=None):
        self.tok = tok
        self.name = name
        self.scope = scope
        self.num = num
        # one of:
        # - "name"
        # - "import": what's imported by an import without an as ('import name' or 'from module import name')
        # - "import_parts": the first part of what's imported by an import of a submodule ('import name.submodule', where
        #    other_tok is that last part)
        # - "definition": the name of a function or class in its definition (where other_tok is what that starts with, after
        #    any decorators), unless only type checkers see it
        # - "deleted": a name that a del deletes
        # - "string": a name in a string that Coconut made
        # - "annotation": a name in an annotation
        self.kind = kind
        self.other_tok = other_tok


class Renamer(object):
    """Finds what the names in pieces of compiled code refer to, and renames the variables of the root scopes that the pieces
    are run in.

    comp is the compiler, names are the names to look for (or None for all of them), and in_module and in_class are whether the
    root scopes are those of the top level of a module or of a class body, rather than those of functions."""

    # whether what's being gone through is the statement of a where statement
    in_main_stmt = False
    # whether the functions and classes that get renamed keep their __name__
    keep_def_names = False

    def __init__(self, comp, names, in_module=False, in_class=False):
        self.comp = comp
        self.names = names
        self.in_module = in_module
        self.in_class = in_class
        # all the uses of names so far, numbered in order (where the value of an assignment comes before its targets)
        self.uses = []
        # what refers to other code, as (token, [(the code, all of its tokens) for each piece of it], function from the new
        #  pieces to the new text of the token), where what's in other code comes after what refers to that code
        self.nested_code = []
        # (string, name) tokens for each entry like '"name": lambda: name' in what lazy annotations look names up in, and for what
        #  the builders of statement lambdas look up in the locals of where they're called
        self.closure_entries = []
        # {the name of each builder: {each variable that it looks up, in order: the tokens of the strings that it does that with}}
        self.builder_lookups = {}
        # (its scope, the CodeWalker for it) for the code of each exec
        self.exec_codes = []
        # (the scope it's in, its tokens) for each global or nonlocal statement
        self.declaration_stmts = []

    def go_through(self, code, scope):
        """Find all the uses of names in the given compiled code, which is run in the given scope, returning all of its tokens."""
        walker = CodeWalker(self, code)
        walker.code(scope)
        return walker.all_toks

    def add_use(self, tok, scope, kind="name", name=None, other_tok=None):
        """Add a use in the given scope of the name that the given token is, unless it's not one of the names to look for."""
        if name is None:
            name = tok.text
        if self.names is None or name in self.names:
            self.uses.append(NameUse(tok, name, scope, len(self.uses), kind, other_tok))

    def add_binding(self, tok, scope, name=None, for_type_checkers=False, **kwargs):
        """Add a use of a name that binds it in the given scope (see add_use), where for_type_checkers is whether only type
        checkers see it do that."""
        scope.bound.setdefault(tok.text if name is None else name, len(self.uses))
        self.add_use(tok, scope, name=name, **kwargs)

    def is_root_var(self, use):
        """Determine whether the given use of a name refers to a variable of the root scope that it's in (if that has one of that
        name) rather than of a scope inside of it or to a global."""
        # (whether the names of a class body that's the next scope are visible from the use)
        class_visible = True
        scope = use.scope
        while scope.kind != "root":
            declared = scope.declared.get(use.name)
            if declared == "global":
                return False
            if declared is None and use.name in scope.bound:
                if scope.kind != "class":
                    return False
                # (what a class body uses before it binds it is a global)
                if class_visible:
                    return self.in_module and use.num < scope.bound[use.name]
            if scope.kind != "transparent":
                class_visible = scope.kind == "exec"
            scope = scope.parent
        return class_visible or not self.in_class

    def get_outer_names(self, exprs):
        """Get which of the names any of the given compiled expressions use for something outside of the expression."""
        for expr in exprs:
            self.go_through(expr, Scope("root"))
        return set([use.name for use in self.uses if self.is_root_var(use)])

    def get_closed_over_names(self, comp_code):
        """Get the variables of the given compiled comprehension that functions and generator expressions in it use."""
        self.go_through("(" + comp_code + ")", Scope("root"))
        names = set()
        for use in self.uses:
            closed_over = False
            scope = use.scope
            while scope.kind != "root" and use.name not in scope.bound:
                closed_over = closed_over or scope.kind == "function" or scope.is_generator
                scope = scope.parent
            if closed_over and scope.kind == "comprehension" and scope.parent.kind == "root":
                names.add(use.name)
        return names

    def get_deleted_closure_var(self, funcdef):
        """Get the first name that a function in the given compiled code deletes even though a scope inside of that function uses
        it (which wasn't allowed before Python 3.2), or None if there isn't one."""
        self.go_through(funcdef, Scope("root"))
        for deleted in self.uses:
            if deleted.kind != "deleted" or deleted.scope.kind != "function" or deleted.name in deleted.scope.declared:
                continue
            for use in self.uses:
                in_closure = False
                scope = use.scope
                while use.name == deleted.name and scope is not None and scope is not deleted.scope:
                    if scope.kind != "class" and use.name in scope.bound or use.name in scope.declared:
                        break
                    # (in Python 2, a list comprehension doesn't have a scope of its own)
                    in_closure = in_closure or scope.leaky_brackets is None
                    scope = scope.parent
                if in_closure and scope is deleted.scope:
                    return deleted.name
        return None

    def is_leaked_var(self, use):
        """Determine whether the given use of a name refers to a variable of a list comprehension that Python 2 gives to the
        root scope that it's in."""
        scope = use.scope
        while scope.kind != "root" and use.name not in scope.bound and use.name not in scope.declared:
            scope = scope.parent
        return self.get_leaky_comp(scope) is not None

    def get_leaky_comp(self, scope):
        """Get the scope of the outermost list comprehension that the given scope is that of or in if Python 2 runs what's in
        that scope in the root scope, otherwise None."""
        while scope.leaky_brackets is not None:
            if scope.parent.kind == "root":
                return scope
            scope = scope.parent
        return None

    def rename_uses(self, should_rename, new_names):
        """Rename all the uses for which should_rename(use) to what new_names has for their names."""
        renamed_toks = set()
        for use in self.uses:
            new_name = new_names.get(use.name)
            if new_name is None or not should_rename(use):
                continue
            renamed_toks.add(use.tok)
            if use.kind == "import":
                use.tok.text += " as " + new_name
            elif use.kind == "import_parts":
                # (importing the submodule under a name of its own keeps that from binding the original name)
                use.other_tok.text += " as " + self.comp.get_temp_var("import") + ", " + use.name + " as " + new_name
            elif use.kind == "string":
                use.tok.text = '"' + new_name + '"'
            elif use.kind == "definition" and self.keep_def_names:
                use.tok.text = new_name
                # (this has to be the innermost decorator, so that the others see the right name)
                use.other_tok.text = '@_coconut.class_named(_coconut_py_str("' + use.name + '"))\n' + use.other_tok.text
            else:
                use.tok.text = new_name

        for str_tok, name_tok in self.closure_entries:
            if name_tok in renamed_toks:
                # (what goes in the namespace is the variable itself, not the item of it that class_store makes the new name)
                name_tok.text = name_tok.text.split("[0]", 1)[0]
                str_tok.text = '"' + name_tok.text + '"'

        # at the top level of a module, the renamed variables are globals
        for _, stmt_toks in self.declaration_stmts if self.in_module else ():
            global_names = [tok.text for tok in stmt_toks if tok in renamed_toks]
            if global_names:
                nonlocal_names = [tok.text for tok in stmt_toks[1:] if tok.kind == NAME and tok not in renamed_toks]
                for tok in stmt_toks:
                    tok.text = ""
                stmt_toks[0].text = "global " + ", ".join(global_names) + ("; nonlocal " + ", ".join(nonlocal_names) if nonlocal_names else "")

        self.update_nested_code()

    def update_nested_code(self):
        """Update the tokens that refer to other code once the tokens of that code have been changed."""
        for tok, pieces, make_text in reversed(self.nested_code):
            new_pieces = [join_toks(toks) for _, toks in pieces]
            if new_pieces != [code for code, _ in pieces]:
                tok.text = make_text(*new_pieces)

    def add_lazy_list(self, walker, i, scope, uses_start):
        """Do whatever has to be done about the lazy list that the token of the given CodeWalker at i makes in the given scope,
        after going through it, where uses_start is how many uses of names came before those in it."""

    def add_field_defaults(self, walker, i, scope):
        """Do whatever has to be done about the defaults of the fields of a data type in the given scope, which are those of the
        __new__ at i in the tokens of the given CodeWalker, and are gone through as if they were outside of the class."""

    def add_funcdef(self, walker, i, params_ind, scope):
        """Do whatever has to be done about the function whose definition in the given scope has its name at i and its parameters
        at params_ind in the tokens of the given CodeWalker."""


def rename_in_expr(comp, code, new_names):
    """Rename what the given compiled expression uses each of the names in new_names for from outside of the expression."""
    renamer = Renamer(comp, new_names)
    toks = renamer.go_through(code, Scope("root"))
    renamer.rename_uses(renamer.is_root_var, new_names)
    return join_toks(toks)


class WhereRenamer(Renamer):
    """Renames the variables of a where statement, where names are the names that could be variables of its block (the ones
    that anything in it binds), and in_module and in_class are whether the where statement is directly at the top level of a
    module or in a class body."""

    def __init__(self, comp, names, in_module, in_class):
        super(WhereRenamer, self).__init__(comp, names, in_module, in_class)
        self.root = Scope("root")
        # how many uses came before the where statement's statement assigned to each name that it assigns to
        self.assigned_by_stmt = {}
        # {the name of each function of a block in a class body: [(what its parameters start with, what its definition does), ...]}
        self.class_funcs = OrderedDict()
        # {each name that the block binds: its new name}
        self.new_names = OrderedDict()

    def rename(self, block, value_code, main_stmt, get_new_name):
        """Rename the variables of the given compiled block of a where statement to what get_new_name gives for each of them, in the
        block, in any code that only gets the value for the given compiled statement, and in that statement, returning all three."""
        block_toks = self.go_through(block, self.root)
        block_vars = [
            name for name, _ in sorted(self.root.bound.items(), key=lambda item: item[1])
            if name in self.names and name not in self.root.declared
        ]
        value_toks = self.go_through(value_code, self.root)
        self.in_main_stmt = True
        main_toks = self.go_through(main_stmt, self.root)
        self.new_names.update([(name, get_new_name(name)) for name in block_vars])
        self.rename_uses(self.is_block_var, self.new_names)
        # the functions of a block in a class body aren't methods of the class, but type checkers would take them for ones, giving
        #  errors for their first parameters and for how they're called, unless they're told otherwise (other than those that take
        #  self, which the class can use as methods, and pattern-matching ones, whose first parameter already takes anything)
        for funcs in self.class_funcs.values():
            first_params = [first_param for first_param, _ in funcs]
            if "self" not in first_params and not all(first_param.startswith(reserved_prefix) for first_param in first_params):
                for _, def_tok in funcs:
                    def_tok.text = "@_coconut.where_func\n" + def_tok.text
        return join_toks(block_toks), join_toks(value_toks), join_toks(main_toks)

    def add_funcdef(self, walker, i, params_ind, scope):
        """Note the functions of a block in a class body."""
        toks = walker.toks
        if self.in_class and not self.in_main_stmt and scope is self.root and toks[i].text in self.names:
            self.class_funcs.setdefault(toks[i].text, []).append((toks[params_ind + 1].text, walker.definition_start(i)))

    def is_block_var(self, use):
        """Determine whether the given use of a name that's one of the block's variables refers to that variable."""
        return use.num < self.assigned_by_stmt.get(use.name, len(self.uses)) and (self.is_root_var(use) or self.is_leaked_var(use))


class PatternRenamer(Renamer):
    """Renames what the pattern of a case of a match expression binds in the case, where names are the names that it binds."""

    def __init__(self, comp, names, in_module, in_class):
        super(PatternRenamer, self).__init__(comp, names, in_module, in_class)
        self.binding_toks = set()
        # {each name: how many uses of names came before it was bound (other than for type checkers)}
        self.bound_at = {}

    def add_binding(self, tok, scope, name=None, for_type_checkers=False, **kwargs):
        """Add a use of a name that binds it."""
        self.binding_toks.add(tok)
        if scope.kind == "root" and not for_type_checkers:
            self.bound_at.setdefault(tok.text if name is None else name, len(self.uses))
        super(PatternRenamer, self).add_binding(tok, scope, name=name, for_type_checkers=for_type_checkers, **kwargs)

    def rename(self, code):
        """Rename what the pattern binds in the given compiled code for the case to new names."""
        toks = self.go_through(code, Scope("root"))
        self.rename_uses(self.is_pattern_var, dict([(name, self.comp.get_temp_var(("case", name))) for name in self.names]))
        return join_toks(toks)

    def is_pattern_var(self, use):
        """Determine whether the given use of a name refers to what the pattern binds, which what comes before that in the pattern
        doesn't."""
        return (use.tok in self.binding_toks or use.num >= self.bound_at[use.name]) and (self.is_root_var(use) or self.is_leaked_var(use))


class CaseRenamer(Renamer):
    """Renames the variables of the cases of a case def, which are all in one function, so that each case only has the ones
    that it binds itself, as it would if it were a function of its own."""
    keep_def_names = True

    def rename(self, cases, get_new_name):
        """Rename each name that one of the given compiled cases binds and another one uses without binding it to what
        get_new_name gives for it, returning (the new cases, {name: new name}, {name: "global" or "nonlocal"} for the names
        that have to be declared before all of the cases, since only one that no code before it uses can be declared in one)."""
        self.roots = [Scope("root") for _ in cases]
        case_toks = [self.go_through(code, root) for code, root in zip(cases, self.roots)]

        # the cases that use each name for something outside of them
        used_in = dict([(name, []) for name in self.names])
        for use in self.uses:
            root = self.get_root(use)
            if self.is_root_var(use) and not self.has_var(root, use.name) and root not in used_in[use.name]:
                used_in[use.name].append(root)
        to_declare = OrderedDict()
        for scope, stmt_toks in self.declaration_stmts:
            for tok in stmt_toks[1:] if scope.kind == "root" else ():
                if tok.text in self.names:
                    if scope not in used_in[tok.text]:
                        used_in[tok.text].append(scope)
                    to_declare[tok.text] = stmt_toks[0].text
        for name in tuple(to_declare):
            if len(used_in[name]) < 2:
                del to_declare[name]

        self.new_names = OrderedDict()
        for use in self.uses:
            if use.name not in self.new_names and used_in[use.name] and self.is_case_var(use):
                self.new_names[use.name] = get_new_name(use.name)
        self.rename_uses(self.is_case_var, self.new_names)
        for scope, stmt_toks in self.declaration_stmts:
            names = [tok.text for tok in stmt_toks[1:] if tok.kind == NAME]
            names_left = [name for name in names if name not in to_declare]
            if scope.kind == "root" and names_left != names:
                stmt_toks[0].text = stmt_toks[0].text + " " + ", ".join(names_left) if names_left else "pass"
                for tok in stmt_toks[1:]:
                    tok.text = ""
        return [join_toks(toks) for toks in case_toks], self.new_names, to_declare

    def rename_in_case(self, code, case_ind):
        """Rename what rename did in more code for the case with the given index."""
        self.uses = []
        self.nested_code = []
        self.closure_entries = []
        toks = self.go_through(code, self.roots[case_ind])
        self.rename_uses(self.is_case_var, self.new_names)
        return join_toks(toks)

    def get_root(self, use):
        """Get the scope of the case that the given use of a name is in."""
        scope = use.scope
        while scope.kind != "root":
            scope = scope.parent
        return scope

    def has_var(self, root, name):
        """Determine whether the case with the given scope binds the given name itself."""
        return name in root.bound and name not in root.declared

    def is_case_var(self, use):
        """Determine whether the given use of a name refers to a variable that the case that it's in binds."""
        return self.is_root_var(use) and self.has_var(self.get_root(use), use.name) or self.is_leaked_var(use)


class CheckedCaseRenamer(Renamer):
    """Renames the variables of one case of a typed case def in the code that type checkers check it with, where all of the
    cases are in one function that has the parameters of a type signature (see coconut/compiler/case_checks.py)."""

    def __init__(self, comp, names):
        super(CheckedCaseRenamer, self).__init__(comp, names)
        self.root = Scope("root")
        # {the number of each use in a guard}
        self.guard_uses = set()

    def add_code(self, code, is_guard=False):
        """Add a piece of the code of the case, returning its tokens."""
        uses_start = len(self.uses)
        toks = self.go_through(code, self.root)
        if is_guard:
            self.guard_uses.update(range(uses_start, len(self.uses)))
        return toks

    def names_used(self):
        """Get the names that the code so far uses something outside of itself for."""
        return set(use.name for use in self.uses if self.is_root_var(use) and (use.name not in self.root.bound or use.name in self.root.declared))

    def hoist_declarations(self):
        """Remove any global and nonlocal statements for the whole case, returning (name, "global" or "nonlocal") for each name
        in them."""
        declared = []
        for scope, stmt_toks in self.declaration_stmts:
            if scope is self.root:
                declared += [(tok.text, stmt_toks[0].text) for tok in stmt_toks[1:] if tok.kind == NAME]
                stmt_toks[0].text = "pass"
                for tok in stmt_toks[1:]:
                    tok.text = ""
        return declared

    def rename(self, new_names, guard_names, tok_lists):
        """Rename the case's variables with the given names (which guard_names takes precedence over in guards), returning the
        new code for each of the given lists of tokens."""
        self.rename_uses(lambda use: use.num in self.guard_uses and self.is_case_var(use), guard_names)
        self.rename_uses(
            lambda use: not (use.num in self.guard_uses and use.name in guard_names) and self.is_case_var(use),
            new_names,
        )
        return [join_toks(toks) for toks in tok_lists]

    def is_case_var(self, use):
        """Determine whether the given use of a name refers to a variable of the case."""
        return self.is_root_var(use) or self.is_leaked_var(use)


class ClassBodyRenamer(Renamer):
    """Renames what the names that code in a class body uses refer to, so that it can use what the names are outside of the
    class."""

    def __init__(self, comp, names):
        super(ClassBodyRenamer, self).__init__(comp, names, in_class=True)
        self.root = Scope("root")

    def rename(self, pieces, get_new_name):
        """Rename each name that the given pieces of compiled code use in the class body itself, rather than in a function or
        comprehension in them (which can't see the names of a class body), without binding it there, to what get_new_name gives
        for it, returning (the new pieces, {name: new name}). Also keeps list comprehensions that use any of the names from being
        run in the class body in Python 2, since they could then see its names, or overwrite them."""
        piece_toks = [self.go_through(piece, self.root) for piece in pieces]
        new_names = OrderedDict()
        for use in self.uses:
            if self.is_outer_var(use):
                if use.name not in new_names:
                    new_names[use.name] = get_new_name(use.name)
            elif not self.is_root_var(use):
                comp_scope = self.get_leaky_comp(use.scope)
                if comp_scope is not None:
                    open_tok, close_tok = comp_scope.leaky_brackets
                    open_tok.text, close_tok.text = "_coconut.list(", ")"
        self.rename_uses(self.is_outer_var, new_names)
        return [join_toks(toks) for toks in piece_toks], new_names

    def is_outer_var(self, use):
        """Determine whether the given use of a name in the class body itself refers to something outside of the class (other
        than in an annotation, which type checkers wouldn't take what it's renamed to in)."""
        return use.kind != "annotation" and use.name not in self.root.bound and use.name not in self.root.declared and self.is_root_var(use)


class CopiedClassVarRenamer(Renamer):
    """Makes what type checkers see of a copyclosure function in the body of a class get the variables of the class that it has copies of
    as attributes of the class, since that's the only way that they let an ordinary function there get them."""

    def rename(self, code, cls_code, shown_names):
        """Get the given compiled definition of the function with each of the names as an attribute of the given code for the class, called
        what shown_names has for it."""
        toks = self.go_through(code, Scope("root"))
        # (a nonlocal statement can only have the name itself)
        declared = set(tok.text for _, stmt_toks in self.declaration_stmts for tok in stmt_toks)
        self.rename_uses(
            lambda use: use.kind in ("name", "annotation") and self.is_in_func(use.scope) and self.is_root_var(use),
            dict((name, cls_code + "." + shown_names[name]) for name in self.names if name not in declared),
        )
        self.update_nested_code()
        return join_toks(toks)

    def is_in_func(self, scope):
        """Whether the given scope is that of or in a function, rather than, e.g., being where its defaults are evaluated."""
        while scope is not None and scope.kind != "function":
            scope = scope.parent
        return scope is not None


class SuperFinder(Renamer):
    """Gives each super() that isn't directly in the function that it's in the source of the arguments that it has there, for:
    - list, set, and dict comprehensions, which Python 3.12 and up run in the function that they're in (while below that, they're run
      in one of their own, which super() doesn't work in), if comps_are_funcs, and
    - anything that Coconut compiles to a function or generator expression, such as what's in a lazy list or a pattern in an
      expression, or to code in an exec, such as the defaults of a copyclosure function, and
    - the copyclosure functions in a class, whose code is run outside of it, which is also why any __class__ in them is replaced, and
      any private names are mangled.
    Both the class and the first parameter of the function are looked up when super() is called, as Python does.

    Any other super() that can never work is instead added to wrong_supers (see check_super)."""

    # what the first parameters of methods are usually called
    usual_self_names = ("self", "cls", "mcs", "mcls", "metacls", "this")

    def __init__(self, comp, comps_are_funcs, class_code, super_code):
        super(SuperFinder, self).__init__(comp, ("super", "__class__"), in_module=True)
        self.comps_are_funcs = comps_are_funcs
        # (gets the code for __class__ in a method of the class that's called what it's given)
        self.class_code = class_code
        self.super_code = super_code
        # the scopes of the execs that pass_class has been called for
        self.class_execs = set()
        # (the number of the line of the source that it's on, before any adjusting, how to find it there (see find_in_source), the
        #  class (or None if it's not in a method), the first parameter of the method that it's in, what it's in ("lambda",
        #  "function", "generator", or "class"), the first parameter of that) for each super() that can never work
        self.wrong_supers = []
        # (its token (or what refers to the code that it's in), its token, the plain code that comes after it) for each super()
        self.super_calls = []
        # {each token of the defaults of a data type's fields, which are run in the body of its class: the scope that it's in}
        self.field_default_toks = {}

    def add_super_args(self, code_pieces, might_have_super):
        """Get the given compiled code of a module (in pieces from split_top_level_blocks) with what super_code gives for the name of
        the class, that of the first parameter of the function, whether the function is a method, and whether it's in something
        that Coconut makes (and whether its code is run outside of the class, in which case class_getter_var gets the class) in place
        of each super() that needs that. might_have_super gets whether a piece might have any in it."""
        new_pieces = list(code_pieces)
        # {the index of each piece with a super() in it: all of its tokens}
        found_toks = OrderedDict()
        scope = Scope("root")
        for i, piece in enumerate(code_pieces):
            if might_have_super(piece):
                found_toks[i] = self.go_through(piece, scope)
        super_uses = {use.tok: use for use in self.uses if use.kind == "name" and use.name == "super"}
        class_uses = {use.tok: use for use in self.uses if use.kind == "name" and use.name == "__class__"}
        outer_toks = {}
        for tok, pieces, _ in self.nested_code:
            for _, piece_toks in pieces:
                outer_toks.update(dict.fromkeys(piece_toks, outer_toks.get(tok, tok)))

        exec_wrong_supers = []
        changed = False
        for toks in list(found_toks.values()) + [piece_toks for _, pieces, _ in self.nested_code for _, piece_toks in pieces]:
            for i, tok in enumerate(toks):
                if tok in super_uses and [next_tok.text for next_tok in toks[i + 1:i + 3]] == ["(", ")"]:
                    scope = super_uses[tok].scope
                    outer_tok = outer_toks.get(tok, tok)
                    self.super_calls.append((outer_tok, tok, self.get_code_after(toks, i + 3)))
                    default_scope = self.field_default_toks.get(outer_tok)
                    if default_scope is not None and self.get_func_scope(scope)[0] is self.get_func_scope(default_scope)[0]:
                        self.wrong_supers.append((self.super_calls[-1],) + self.check_class_super(default_scope))
                        continue
                    exec_scope = self.get_class_exec(scope)
                    if exec_scope is not None:
                        wrong_super = self.check_super(scope, toks, i + 3)
                        if wrong_super is not None:
                            exec_wrong_supers.append((self.super_calls[-1],) + wrong_super)
                            continue
                    super_args = self.get_super_args(scope, exec_scope)
                    if super_args is not None:
                        if exec_scope is not None:
                            self.pass_class(exec_scope)
                        tok.text = self.super_code(*super_args)
                        toks[i + 1].text = toks[i + 2].text = ""
                        changed = True
                    else:
                        wrong_super = self.check_super(scope, toks, i + 3)
                        if wrong_super is not None:
                            self.wrong_supers.append((self.super_calls[-1],) + wrong_super)
                elif tok in super_uses and self.is_class_var_super(toks, i):
                    wrong_super = self.check_super(super_uses[tok].scope, toks, i + self.class_var_super_len)
                    if wrong_super is not None:
                        self.super_calls.append((outer_toks.get(tok, tok), tok, self.get_code_after(toks, i + self.class_var_super_len)))
                        self.wrong_supers.append((self.super_calls[-1],) + wrong_super)
                elif tok in class_uses:
                    exec_scope = self.get_class_exec(class_uses[tok].scope)
                    if exec_scope is not None:
                        self.pass_class(exec_scope)
                        self.replace_class_name(toks, i)
                        changed = True

        for exec_scope, walker in self.exec_codes:
            changed = self.mangle_private_names(exec_scope, walker) or changed

        # (type checkers usually see the same code as what's in an exec, where it also has its own line numbers)
        shown = [(found[0][2],) + found[1:] for found in self.wrong_supers]
        self.wrong_supers += [found for found in exec_wrong_supers if (found[0][2],) + found[1:] not in shown]
        if self.wrong_supers:
            # {token: (the number of its line, before any adjusting, (how many lines after it, how many tokens after it))}
            places = {}
            ln = None
            line = 0
            for toks in reversed(list(found_toks.values())):
                for tok in reversed(toks):
                    if tok.text == "\n":
                        ln = None
                        line += 1
                    elif tok.kind == OTHER and tok.text.startswith(lnwrapper):
                        ln_match = self.comp.ln_number_regex.match(tok.text)
                        ln = None if ln_match is None else int(ln_match.group(1))
                    places[tok] = ln, (line, len(places))
            # (as for the line number comments, a line without a marker is from the line after that of the last one with a marker;
            #  see Compiler.endline_repl)
            next_ln = None
            for toks in found_toks.values():
                for tok in toks:
                    ln, place = places[tok]
                    if ln is None:
                        places[tok] = next_ln, place
                    else:
                        next_ln = ln + 1
            self.wrong_supers = [
                (places[super_call[0]][0], self.find_in_source(super_call, places)) + wrong_super[1:]
                for wrong_super in self.wrong_supers
                for super_call in (wrong_super[0],)
            ]
        if changed:
            self.update_nested_code()
            for i, toks in found_toks.items():
                new_pieces[i] = join_toks(toks)
        return "".join(new_pieces)

    # how many tokens there are from the "super" to the end of the call in is_class_var_super
    class_var_super_len = 16

    def is_class_var_super(self, toks, ind):
        """Whether the "super" at toks[ind] is that of a super() in the default of an argument of a pattern-matching function in a class
        body, '(super if <param> is _coconut_sentinel else <param>)()', from before it was known that the class body doesn't define one
        (see make_match_default)."""
        texts = [tok.text for tok in toks[ind:ind + self.class_var_super_len] if tok.text.strip()]
        return texts[1:2] + texts[3:6] + texts[7:] == ["if", "is", "_coconut_sentinel", "else", ")", "(", ")"] and texts[2] == texts[6]

    def add_field_defaults(self, walker, i, scope):
        params_ind = next(ind for ind in range(i, len(walker.toks)) if walker.toks[ind].text == "(")
        self.field_default_toks.update(dict.fromkeys(walker.toks[params_ind:walker.toks[params_ind].close], scope))

    def get_code_after(self, toks, ind):
        """Get what the code at toks[ind], after a super(), starts with that would be the same in the source, such as '.f(x'."""
        code = ""
        for tok in [tok for tok in toks[ind:ind + 8] if tok.text.strip()][:4]:
            if tok.kind not in (NAME, OP) or tok.text.startswith((reserved_prefix, "lambda", closeindent, openindent)):
                break
            code += tok.text
        return code

    def find_in_source(self, super_call, places):
        """Get a function that gets (start, end) of the given one of super_calls in the code of its statement in the source, or None if
        that's not certain, where places has the place of each token."""
        outer_tok, tok, code_after = super_call
        ln, (line, _) = places[outer_tok]
        # (all of those that look the same, which are in the same order in the source unless Coconut split them up into several lines)
        same = [call for call in self.super_calls if places[call[0]][0] == ln and call[2] == code_after]
        same.sort(key=lambda call: -places[call[0]][1][1])
        ordinal = [call[1] for call in same].index(tok) if all(places[call[0]][1][0] == line for call in same) else None

        def find(source):
            inds = [
                match.span() for match in re.finditer(r"(?<!\w)super[ \t]*\(\s*\)", source, re.U)
                if re.sub(r"\s+", "", source[match.end():]).startswith(code_after)
            ]
            if len(inds) == 1:
                return inds[0]
            return inds[ordinal] if ordinal is not None and len(inds) == len(same) else None
        return find

    def get_func_scope(self, scope):
        """Get (the scope of the innermost lambda, function, or generator expression that the given scope is that of or in, other
        than those that Coconut makes, the ones of what Coconut makes between them, whether there's a comprehension between them)."""
        made_scopes = []
        in_comp = False
        while scope is not None and (scope.is_made or scope.kind == "comprehension" and not scope.is_generator):
            if scope.is_made:
                made_scopes.append(scope)
            else:
                in_comp = True
            scope = scope.parent
        return scope, made_scopes, in_comp

    def get_class_scope(self, scope):
        """Get (the scope of the class that __class__ is in the given scope or None if it isn't one, those of the functions between
        them)."""
        funcs = []
        while scope is not None and scope.kind != "class":
            # (there can be a variable called that)
            if "__class__" in scope.bound or "__class__" in scope.declared:
                return None, funcs
            if scope.kind == "function" and not scope.is_made:
                funcs.append(scope)
            scope = scope.def_scope or scope.parent
        return scope, funcs

    def get_class_name(self, scope):
        """Get what the class whose body has the given scope is called in the functions in it."""
        cls_name = scope.name
        # (a class in the body of another one is called by the names of both)
        while scope.parent is not None and scope.parent.kind in ("class", "transparent", "exec"):
            scope = scope.parent
            if scope.kind == "class":
                cls_name = scope.name + "." + cls_name
        return cls_name

    def get_class_exec(self, scope):
        """Get the scope of the outermost exec that the code of the function in a class that the given scope is in is run in, or None if
        it's not run in one, such that it can use __class__."""
        func_scope, _, _ = self.get_func_scope(scope)
        cls_scope, _ = self.get_class_scope(scope)
        if func_scope is None or cls_scope is None:
            return None
        exec_scope = None
        scope = func_scope
        while scope is not cls_scope:
            if scope.exec_call is not None:
                exec_scope = scope
            scope = scope.def_scope or scope.parent
        return exec_scope

    def pass_class(self, exec_scope):
        """Put a function that gets the class that the exec with the given scope is in into the namespace that its code is run in."""
        exec_tok, vars_tok, _ = exec_scope.exec_call
        if exec_scope not in self.class_execs:
            self.class_execs.add(exec_scope)
            cls_name = self.get_class_name(self.get_class_scope(exec_scope)[0])
            exec_tok.text = "{vars_var}[\"{getter}\"] = lambda: {cls}; {exec_func}".format(
                vars_var=vars_tok.text,
                getter=class_getter_var,
                cls=self.class_code(cls_name),
                exec_func=exec_tok.text,
            )

    def mangle_private_names(self, exec_scope, walker):
        """Mangle the private names, as in self.__x, in the code of the exec with the given scope, which the given CodeWalker is for,
        as Python does in the class that the exec is in, returning whether there are any."""
        scope = exec_scope
        while scope is not None and scope.kind != "class":
            scope = scope.def_scope or scope.parent
        if scope is None:
            return False
        nested_toks = {tok: [toks for _, toks in pieces] for tok, pieces, _ in self.nested_code}
        exec_strs = set(exec_call_scope.exec_call[2] for exec_call_scope, _ in self.exec_codes)
        # (Python does it itself in the classes in it, and the function's own name is what gets looked up in its namespace)
        skipped = set()
        for start, end, body_scope in walker.bodies:
            if body_scope.kind == "class":
                skipped.update(walker.toks[start:end])
        def_ind = next((i for i, tok in enumerate(walker.toks) if tok.text == "def"), None)
        if def_ind is not None:
            skipped.add(walker.toks[def_ind + 1])
        changed = False
        tok_lists = [walker.all_toks]
        while tok_lists:
            for tok in tok_lists.pop():
                if tok in skipped:
                    continue
                elif tok in nested_toks and tok not in exec_strs:
                    tok_lists += nested_toks[tok]
                elif tok.kind == NAME and is_private_name(tok.text):
                    tok.text = mangle_private_names(tok.text, scope.name)
                    changed = True
        return changed

    def replace_class_name(self, toks, ind):
        """Get the class from what pass_class adds rather than from the __class__ at toks[ind], or for Python 2, rather than from the
        '_coconut.get_class(lambda: __class__, lambda: <class>)' that it's in (see Compiler.base_name_handle)."""
        inds = [i for i in range(max(0, ind - 10), ind) if toks[i].text.strip()][-6:]
        if [toks[i].text for i in inds] == ["_coconut", ".", "get_class", "(", "lambda", ":"]:
            end = next(i for i in range(ind, len(toks)) if toks[i].text == ")") + 1
            start = inds[0]
        else:
            start, end = ind, ind + 1
        for tok in toks[start:end]:
            tok.text = ""
        toks[start].text = class_getter_var + "()"

    def get_super_args(self, scope, exec_scope):
        """Get what super_code needs for a super() in the given scope, where exec_scope is what get_class_exec gives for it, or None if it
        doesn't need any arguments, or if it doesn't work there on any Python."""
        func_scope, made_scopes, in_comp = self.get_func_scope(scope)
        if (
            func_scope is None
            or func_scope.kind != "function"
            or not made_scopes and exec_scope is None and not (in_comp and self.comps_are_funcs)
        ):
            return None
        param = func_scope.first_param
        cls_scope, _ = self.get_class_scope(scope)
        if param is None or cls_scope is None or any(made.kind == "function" and param in made.bound for made in made_scopes):
            return None
        # (a copyclosure function in a class is defined directly in the exec that's in the class instead)
        is_method = func_scope.def_scope is not None and (func_scope.def_scope.kind == "class" or func_scope.def_scope is exec_scope)
        return self.get_class_name(cls_scope), param, is_method, bool(made_scopes), exec_scope is not None

    def check_super(self, scope, toks, end_ind):
        """Get what wrong_supers needs for a super() in the given scope that ends before toks[end_ind], if it can never work because
        it's in a lambda, function, or generator expression in a method, or directly in the body of a class, otherwise None. That's
        only if it's certain, since what it's in can be a method itself, such as one that a decorator adds to a class."""
        func_scope, _, _ = self.get_func_scope(scope)
        if func_scope is not None and func_scope.kind == "class":
            return self.check_class_super(func_scope.parent)
        cls_scope, funcs = self.get_class_scope(scope)
        if func_scope is None or cls_scope is None or not funcs:
            return None
        method = funcs[-1]
        param = func_scope.first_param
        if func_scope.is_generator:
            kind = "generator"
            # (super() uses the iterator that it goes through, which can be the object)
            if func_scope.first_iterable == funcs[0].first_param is not None:
                return None
        elif func_scope.kind != "function" or func_scope is method:
            return None
        else:
            kind = "lambda" if func_scope.name is None or func_scope.name.startswith(lambda_func_start) else "function"
            if param is not None and (
                param == method.first_param
                or param in self.usual_self_names
                or param.startswith(reserved_prefix)
                or param != wildcard and not self.is_super_given(param, toks, end_ind)
            ):
                return None
        return self.get_class_name(cls_scope), self.get_method_param(method), kind, param

    def check_class_super(self, scope):
        """Get what wrong_supers needs for a super() directly in the body of a class that's in the given scope."""
        cls_scope, funcs = self.get_class_scope(scope)
        if cls_scope is None or not funcs:
            return None, None, "class", None
        return self.get_class_name(cls_scope), self.get_method_param(funcs[-1]), "class", None

    def get_method_param(self, method):
        """Get what the first parameter of the method with the given scope is called, or None if it isn't certain."""
        method_param = method.first_param
        if method_param is not None and method_param.startswith(reserved_prefix):
            # (a pattern-matching function's parameters are bound in its body)
            method_param = next((name for name in self.usual_self_names if name in method.bound), None)
        return method_param

    def is_super_given(self, name, toks, end_ind):
        """Whether anything that's called on a super() that ends before toks[end_ind] is given the variable with the given name, or
        something made from it, other than its attributes."""
        stmt_end = next((i for i in range(end_ind, len(toks)) if toks[i].kind in (NEWLINE, INDENT, DEDENT)), len(toks))
        toks = [tok for tok in toks[end_ind:stmt_end + 1] if tok.kind != OTHER]
        depth = 0
        for i, tok in enumerate(toks):
            if tok.text in open_brackets:
                depth += 1
            elif tok.text in close_brackets:
                depth -= 1
                if depth < 0:
                    break
            elif not depth:
                if tok.text != "." and toks[i - 1].text != ".":
                    break
            elif tok.text == name and toks[i - 1].text != "." and toks[i + 1].text not in (".", "="):
                return True
        return False


class HandlerDeclarationMover(Renamer):
    """Moves each global or nonlocal statement in an except clause to before the try statement if its else clause uses any of the
    names that it's about. Python goes through the else clause before the except clauses below Python 3.13, so there, it says that
    the names are used before they're declared, while a declaration does the same thing anywhere before those uses."""

    def __init__(self, comp):
        super(HandlerDeclarationMover, self).__init__(comp, None, in_module=True)
        # {token: the index in the code (not counting any in it, as in f-strings) of it or of what it's in}
        self.inds = {}

    def move_declarations(self, code):
        """Get the given compiled code of a module with the declarations that have to be moved moved."""
        walker = CodeWalker(self, code)
        walker.code(Scope("root"))
        self.inds = {tok: i for i, tok in enumerate(walker.toks)}
        for tok, pieces, _ in self.nested_code:
            for _, piece_toks in pieces:
                self.inds.update(dict.fromkeys(piece_toks, self.inds.get(tok, -1)))

        moved = False
        for try_ind, handlers_ind, else_ind, else_end in self.find_try_elses(walker):
            for scope, stmt_toks in self.declaration_stmts:
                decl_ind = self.inds.get(stmt_toks[0], -1)
                if not handlers_ind < decl_ind < else_ind or not stmt_toks[0].text.isalpha():
                    continue
                names = set(tok.text for tok in stmt_toks[1:] if tok.kind == NAME)
                # (what no version of Python allows is left as it is)
                if (
                    self.uses_any(names, scope, else_ind, else_end)
                    and not self.uses_any(names, scope, try_ind, decl_ind)
                    and not any(
                        other_scope is scope and else_ind < other_ind < else_end
                        and self.uses_any(names & set(tok.text for tok in other_toks), scope, self.inds[stmt_toks[-1]], other_ind)
                        for other_scope, other_toks in self.declaration_stmts
                        for other_ind in (self.inds.get(other_toks[0], -1),)
                    )
                ):
                    stmt = stmt_toks[0].text + " " + "".join([", " if tok.text == "," else tok.text for tok in stmt_toks[1:]])
                    walker.toks[try_ind].text = stmt + "\n" + walker.toks[try_ind].text
                    for tok in stmt_toks:
                        tok.text = ""
                    stmt_toks[0].text = "pass"
                    moved = True
        return join_toks(walker.all_toks) if moved else code

    def uses_any(self, names, scope, start, end):
        """Whether anything between the given indices uses any of the given names in the given scope itself."""
        return any(use.scope is scope and use.name in names and start < self.inds.get(use.tok, -1) < end for use in self.uses)

    def find_try_elses(self, walker):
        """Get (the index of its try, that of its first except, that of its else, where that ends) for each try statement with an
        else clause in the code of the given CodeWalker, where outer ones come before those in them."""
        toks = walker.toks
        try_elses = []
        # for each block that the current token is in, the indices of the try and the first except of the statement it's at
        blocks = [None]
        for i, tok in enumerate(toks):
            if tok.kind == INDENT:
                blocks.append(None)
            elif tok.kind == DEDENT and len(blocks) > 1:
                blocks.pop()
            elif tok.kind == NAME and (i == 0 or toks[i - 1].kind in (NEWLINE, INDENT, DEDENT)):
                if tok.text == "try" and toks[i + 1].text == ":":
                    blocks[-1] = (i, None)
                elif blocks[-1] is not None and tok.text == "except":
                    blocks[-1] = (blocks[-1][0], blocks[-1][1] or i)
                elif blocks[-1] is not None and blocks[-1][1] and tok.text == "else" and toks[i + 1].text == ":":
                    start = i + 2
                    while toks[start].kind == NEWLINE:
                        start += 1
                    if toks[start].kind == INDENT and toks[start].close is not None:
                        try_elses.append(blocks[-1] + (i, toks[start].close))
                elif tok.text != "finally":
                    blocks[-1] = None
        return sorted(try_elses)


class NonlocalToGlobal(Renamer):
    """Makes the nonlocal statements in a copyclosure function for variables from outside of it into global ones. Its code is run in
    an exec, where its copies of the variables around it are the globals, so that's what makes it keep its own state in them."""

    def __init__(self, comp):
        super(NonlocalToGlobal, self).__init__(comp, None)

    def change_declarations(self, code):
        """Get the given compiled code of a copyclosure function with the declarations that have to be changed changed."""
        toks = self.go_through(code, Scope("root"))
        for scope, stmt_toks in self.declaration_stmts:
            if stmt_toks[0].text != "nonlocal":
                continue
            names = {"global": [], "nonlocal": []}
            for tok in stmt_toks[1:]:
                if tok.kind == NAME:
                    names["global" if self.is_from_outside(tok.text, scope) else "nonlocal"].append(tok.text)
            if names["global"]:
                for tok in stmt_toks:
                    tok.text = ""
                stmt_toks[0].text = "; ".join(kwd + " " + ", ".join(names[kwd]) for kwd in ("global", "nonlocal") if names[kwd])
        self.update_nested_code()
        return join_toks(toks)

    def is_from_outside(self, name, scope):
        """Determine whether the given name, which is declared nonlocal in the given scope, is a variable from outside of the code."""
        scope = scope.parent
        while scope is not None and scope.kind != "root":
            if scope.kind == "function" and name in scope.bound and name not in scope.declared:
                return False
            scope = scope.parent
        return True


class InlinedCompRenamer(Renamer):
    """Renames the variables of list, set, and dict comprehensions that would break other uses of their names on Python 3.12+.

    It runs the comprehensions in a function (or in another comprehension) in that function itself. So if something around the function
    (or the other comprehension) has a variable of the same name as one of the comprehension's, whatever else in there uses that can get
    the wrong value or raise a NameError (or even crash Python) if something in the comprehension closes over its variable, or if
    a lambda or another comprehension in there uses the outer one. Those can be ones that Coconut makes, as for 'f(x) ?? x' or
    'map$(. + x)'. (That happens in class bodies too; see Compiler.breaks_names_in_class_body.)"""

    def rename(self, code):
        """Get the given compiled statements with all the variables that have to be renamed renamed."""
        toks = self.go_through(code, Scope("root"))
        uses_by_name = OrderedDict()
        for use in self.uses:
            uses_by_name.setdefault(use.name, []).append((use, self.get_scope_of(use.name, use.scope)))
        # {new name: [(the scope of the comprehension, the name of its variable)] for the variables to rename to that}
        to_rename = OrderedDict()
        for name, uses in uses_by_name.items():
            comp_scopes = set(scope for _, scope in uses if scope is not None and self.is_inlined(scope))
            for comp_scope in sorted(comp_scopes, key=lambda scope: scope.bound[name]):
                if self.breaks_others(name, comp_scope, uses):
                    num = 0
                    new_name = comp_var_prefix + name
                    # (comprehensions in each other need different names so that they don't break each other)
                    while new_name in uses_by_name or any(self.is_in(comp_scope, other) or self.is_in(other, comp_scope) for other, _ in to_rename.get(new_name, ())):
                        num += 1
                        new_name = comp_var_prefix + str(num) + "_" + name
                    to_rename.setdefault(new_name, []).append((comp_scope, name))
        if not to_rename:
            return code
        for new_name, renamed in to_rename.items():
            self.rename_uses(lambda use: (self.get_scope_of(use.name, use.scope), use.name) in renamed, {renamed[0][1]: new_name})
        return join_toks(toks)

    def breaks_others(self, name, comp_scope, uses):
        """Whether the variable with the given name of the given comprehension might break other uses of that name, given
        [(use, the scope that has what it refers to)] for all of them."""
        func_scope = self.get_func_scope(comp_scope)
        closed_over = any(scope is comp_scope and self.get_func_scope(use.scope) is not func_scope for use, scope in uses)
        scope = comp_scope
        while scope is not func_scope:
            scope = scope.parent
            outer_scope = self.get_scope_of(name, scope)
            if outer_scope is scope:
                if scope is func_scope:
                    return False
                # (the other comprehension's variable might get renamed itself)
                continue
            # (globals only break in a comprehension, and only before Python 3.12.4)
            if scope.kind in ("function", "comprehension") and (scope.kind == "comprehension" or outer_scope is not None and outer_scope.kind != "root"):
                outer_uses = [use for use, used_scope in uses if used_scope is outer_scope and self.is_in(use.scope, scope)]
                if outer_uses and (closed_over or any(use.scope is not scope for use in outer_uses)):
                    return True
        return False

    def is_inlined(self, scope):
        """Whether Python 3.12+ runs what's in the given scope in the scope around it."""
        return scope.kind == "comprehension" and not scope.is_generator

    def get_func_scope(self, scope):
        """Get the scope of the function (or class body, generator expression, or module) that runs what's in the given scope."""
        while self.is_inlined(scope):
            scope = scope.parent
        return scope

    def get_scope_of(self, name, scope):
        """Get the scope that has the variable that the given name refers to in the given scope, or None if it's a global one."""
        class_visible = True
        while scope is not None:
            declared = scope.declared.get(name)
            if declared == "global":
                return None
            if declared is None and name in scope.bound and (class_visible or scope.kind != "class"):
                return scope
            if scope.kind != "transparent":
                class_visible = scope.kind == "exec"
            scope = scope.parent
        return None

    def is_in(self, scope, outer_scope):
        """Whether the given scope is the given outer one or in it."""
        while scope is not None and scope is not outer_scope:
            scope = scope.parent
        return scope is not None


class LazyListCapturer(Renamer):
    """Makes the lazy lists (including lazy chains and lazy list comprehensions) in a comprehension keep the values that the
    comprehension's variables have when they're made. What's in a lazy list is only evaluated once it's needed, by which time
    the comprehension can have moved on, so the lazy list has to get them from a scope of its own: in [(| x, y |) for x in xs],
    (| x, y |) becomes _coconut.next(<(| x, y |)> for x in (x,)), which, unlike giving the lambdas in a lazy list defaults, also
    works for lazy list comprehensions, and doesn't change what type checkers think is in the lazy list.

    (What an assignment expression in a comprehension assigns to isn't one of the comprehension's variables.)"""

    def __init__(self, comp):
        super(LazyListCapturer, self).__init__(comp, None)
        # (its CodeWalker, the index of its _coconut_lazy_list, its scope, how many uses of names came before those in it, how
        #  many came before the end of it) for each lazy list, where those in others come before them
        self.lazy_lists = []

    def capture(self, elems, clauses):
        """Get the given compiled elements and clauses of a comprehension with the variables captured in all the lazy lists in
        them, as (the elements, the clauses)."""
        pieces = list(elems) + [clauses]
        walker = CodeWalker(self, "(" + ",".join(pieces) + ")")
        tok_lens = [len(tok.text) for tok in walker.all_toks]
        walker.expr(0, walker.end, Scope("root"))

        captured = False
        outermost_start = None
        for walker_in, i, scope, start, end in reversed(self.lazy_lists):
            # (whatever a lazy list captures is also what the ones inside of it get)
            if outermost_start is None or end <= outermost_start:
                outermost_start = start
                captured = self.capture_in(walker_in, i, scope, start, end) or captured
        if not captured:
            return elems, clauses
        self.update_nested_code()

        new_pieces = []
        toks = iter(zip(walker.all_toks, tok_lens))
        next(toks)
        for piece in pieces:
            new_piece = ""
            old_len = 0
            while old_len < len(piece):
                tok, tok_len = next(toks)
                new_piece += tok.text
                old_len += tok_len
            new_pieces.append(new_piece)
            next(toks)
        return new_pieces[:-1], new_pieces[-1]

    def add_lazy_list(self, walker, i, scope, uses_start):
        """Add a lazy list to look at once everything has been gone through."""
        self.lazy_lists.append((walker, i, scope, uses_start, len(self.uses)))

    def capture_in(self, walker, i, scope, start, end):
        """Capture the variables that the given lazy list, which isn't in another one, uses, returning whether it uses any that
        weren't captured already."""
        toks = walker.toks
        close = toks[i + 1].close
        # (the operands of a chain that get looked up when it's made don't need to be captured; see make_lazy_list)
        eager_toks = [toks[ind + 4] for ind in range(i, close) if toks[ind].text == "_coconut_eager_thunk"]
        names = set()
        for use in self.uses[start:end]:
            if not (use.tok in eager_toks and use.scope.parent is scope):
                names.update(name for name in self.names_used(use, scope) if self.should_capture(name, use.scope, scope, start))

        # the for clause, if there already is one because of a comprehension inside of this one
        clause_toks = []
        if [tok.text for tok in toks[max(i - 4, 0):i]] == ["_coconut", ".", "next", "("]:
            clause_ends = [walker.all_toks.index(toks[ind]) for ind in (close, toks[i - 1].close)]
            clause_toks = walker.all_toks[clause_ends[0] + 1:clause_ends[1]]
        old_names = set(tok.text for tok in clause_toks if tok.kind == NAME) - set(("for", "in"))
        if names <= old_names:
            return False

        names_str = ", ".join(sorted(names | old_names))
        clause = " for " + names_str + " in (" + ("(" + names_str + ")" if ", " in names_str else names_str) + ",)"
        if clause_toks:
            for tok in clause_toks:
                tok.text = ""
            clause_toks[0].text = clause
        else:
            toks[i].text = "_coconut.next(" + toks[i].text
            toks[close].text += clause + ")"
        return True

    def names_used(self, use, scope):
        """Get the names, out of those that could be variables of something that the given scope is in, that the given use of a
        name uses, which is just the name itself unless it's a function that's defined outside of the comprehension."""
        names = None
        if use.name.startswith(reserved_prefix):
            names = self.comp.names_used_in_code_added_before(use.name, self.names_bound_around(scope))
        return [use.name] if names is None else names

    def names_bound_around(self, scope):
        """Get all the names that the given scope and those it's in bind."""
        names = set()
        while scope is not None:
            names.update(scope.bound)
            scope = scope.parent
        return names

    def should_capture(self, name, scope, lazy_scope, lazy_start):
        """Determine whether the given name in the given scope inside of a lazy list is the variable of a comprehension that the
        lazy list is in that's already bound when the lazy list is made."""
        in_lazy_list = scope is not lazy_scope
        while name not in scope.bound and scope.parent is not None:
            scope = scope.parent
            in_lazy_list = in_lazy_list and scope is not lazy_scope
        if in_lazy_list or scope.kind != "comprehension":
            return False
        # (the elements of a comprehension come before its for clauses, but are evaluated after them)
        return scope.bound[name] < lazy_start or lazy_start < scope.clauses_start


class CodeWalker(object):
    """Goes through a piece of compiled code for a Renamer, finding all the uses of names in it.

    Unless otherwise specified, its methods go through what starts at an index into its tokens (and ends by the index end),
    which is run in the given scope, and return the index of what comes after it. Since compiled code can have code that
    isn't Python passed through in it, they have to be able to get to the end of anything."""

    def __init__(self, renamer, code):
        self.renamer = renamer
        self.comp = renamer.comp
        self.all_toks, self.toks, self.comments = tokenize(code)
        self.end = len(self.toks) - 4
        # (start, end, scope) for each body of a function or class, where those in others come after them
        self.bodies = []
        # where the current 'if TYPE_CHECKING:' and 'if not TYPE_CHECKING:' blocks end
        self.type_checking_end = 0
        self.runtime_end = 0
        # the indices of the parentheses that open around the lambdas of a lazy list, and of those lambdas (see make_lazy_list)
        self.made_lambda_brackets = set()
        self.made_lambdas = set()

    def code(self, scope):
        """Go through all the code, which is statements."""
        i = 0
        while i < self.end:
            i = self.stmt(i, self.end, scope)
        for i, tok in self.comments:
            self.type_comment(i, tok, scope)

    def after(self, i):
        """Get the index after the token at i, or after what closes it if it opens brackets or a block."""
        close = self.toks[i].close
        return (i if close is None else close) + 1

    def find(self, texts, i, end):
        """Find the first token between i and end that's one of those given and isn't in brackets, or end if there is none."""
        while i < end and self.toks[i].text not in texts:
            i = self.after(i)
        return min(i, end)

    def find_line_end(self, i, end):
        """Find the end of the line that the token at i is in."""
        while i < end and self.toks[i].kind not in (NEWLINE, INDENT, DEDENT):
            i = self.after(i)
        return min(i, end)

    def bind(self, i, scope, **kwargs):
        """Go through the name at i, which is bound in the given scope."""
        renamer = self.renamer
        tok = self.toks[i]
        if self.unmark_target(tok):
            pass
        elif not (renamer.in_main_stmt and scope.kind == "root"):
            renamer.add_binding(tok, scope, for_type_checkers=i < self.type_checking_end, **kwargs)
        # what the where statement's statement assigns to isn't the block's variable of that name, and neither is what uses it
        #  after that (as when the rest of a pattern does), other than after what's only assigned for type checkers
        elif i >= self.type_checking_end:
            renamer.assigned_by_stmt.setdefault(tok.text, len(renamer.uses))
        return i + 1

    def bind_definition(self, i, scope):
        """Go through the name at i, which is that of a function or class in its definition, which is in the given scope."""
        if i < self.type_checking_end:
            return self.bind(i, scope)
        return self.bind(i, scope, kind="definition", other_tok=self.definition_start(i))

    def definition_start(self, i):
        """Get the token that the definition (after any decorators) of the function or class whose name is at i starts with."""
        return self.toks[i - 2 if self.toks[i - 2].text == "async" else i - 1]

    def unmark_target(self, tok):
        """If the given token is a name with where_target_prefix, remove that and return True."""
        if tok.text.startswith(where_target_prefix):
            tok.text = tok.text[len(where_target_prefix):]
            return True
        return False

    # STATEMENTS:

    def stmts(self, i, end, scope):
        """Go through all the statements between i and end."""
        while i < end:
            i = self.stmt(i, end, scope)
        return end

    def stmt(self, i, end, scope):
        """Go through the statement at i, or for a compound statement without a scope of its own, only its header."""
        toks = self.toks
        word = toks[i].text
        next_is_name = toks[i + 1].kind == NAME
        line_end = self.find_line_end(i, end)
        if i == line_end or word == ";":
            return i + 1
        elif word == "@":
            return self.expr(i + 1, line_end, scope)
        elif word in ("async", "lazy") and next_is_name:
            return i + 1
        elif word == "def" and next_is_name:
            return self.funcdef(i + 1, end, scope)
        elif word == "class" and next_is_name:
            return self.classdef(i + 1, end, scope)
        elif word in ("if", "elif", "while"):
            self.type_checking_block(i + 1)
            return self.expr(i + 1, line_end, scope, stops=(":",)) + 1
        elif word in ("else", "try", "finally"):
            return i + 2
        elif word == "for":
            in_ind = self.find(("in",), i + 1, line_end)
            header_end = self.expr(in_ind + 1, line_end, scope, stops=(":",))
            self.target(i + 1, in_ind, scope)
            return header_end + 1
        elif word in ("with", "except"):
            return self.as_items(i + 1, line_end, scope) + 1
        # (the cases of a match statement, which Coconut only uses for type checkers)
        elif word in ("match", "case") and i + 2 < line_end and toks[line_end - 1].text == ":":
            pattern_end = i + 1
            if word == "case":
                pattern_end = self.find(("if",), i + 1, line_end)
                self.pattern(i + 1, pattern_end, scope)
            return self.expr(pattern_end, line_end, scope)

        stmt_end = self.find((";",), i, line_end)
        if word == "import":
            return self.import_items(i + 1, stmt_end, scope)
        elif word == "from":
            import_ind = self.find(("import",), i + 1, stmt_end)
            return self.import_items(import_ind + 1, stmt_end, scope, from_module=True)
        elif word in ("global", "nonlocal"):
            return self.declaration(i, stmt_end, scope)
        elif word == "del":
            return self.target(i + 1, stmt_end, scope, kind="deleted")
        elif word == "type" and next_is_name:
            return self.type_alias(i + 1, stmt_end, scope)
        else:
            return self.simple_stmt(i, stmt_end, scope)

    def type_checking_block(self, i):
        """Keep track of where the block of an if ends if its condition, at i, is TYPE_CHECKING or not TYPE_CHECKING."""
        toks = self.toks
        negated = toks[i].text == "not"
        if negated:
            i += 1
        if toks[i].text == "TYPE_CHECKING" and toks[i + 1].text == ":":
            i += 2
            while toks[i].kind == NEWLINE:
                i += 1
            if toks[i].close is None:
                return
            if negated:
                self.runtime_end = toks[i].close
            else:
                self.type_checking_end = max(toks[i].close, self.type_checking_end)

    def simple_stmt(self, i, end, scope):
        """Go through an assignment or expression statement (or one like a return, which is no different from the latter)."""
        toks = self.toks
        # each target, then any annotation, then any value
        parts = []
        annotated = False
        start = ind = i
        # (nothing after a lambda is a target)
        while ind < end and toks[ind].text != "lambda":
            if toks[ind].text in assign_ops or toks[ind].text == ":" and not parts:
                annotated = annotated or toks[ind].text == ":"
                parts.append((start, ind))
                start = ind + 1
            ind = self.after(ind)
        parts.append((start, end))
        targets = parts[:1] if annotated else parts[:-1]
        if toks[i].text == is_data_var and scope.kind == "class":
            scope.field_defaults = True

        # what pattern-matching code saves so that it can restore it if the pattern doesn't match is what the statement
        #  assigns to
        if (
            self.renamer.in_main_stmt
            and i < self.runtime_end
            and len(targets) == 1
            and toks[i].text.startswith(reserved_prefix)
            and toks[start].kind == NAME
            and start + 1 == end
        ):
            return end

        for ind, (start, part_end) in reversed(tuple(enumerate(parts))):
            if ind >= len(targets):
                self.expr(start, part_end, scope, in_annotation=annotated and ind == 1)
        for start, target_end in targets:
            # (Coconut's own code for the annotation of a variable on targets that don't have them)
            if toks[start].text == "__annotations__" and toks[start + 1].text == "[" and toks[start + 2].kind == RAW_STR:
                if not (self.renamer.in_main_stmt and scope.kind == "root"):
                    self.renamer.add_binding(toks[start + 2], scope, kind="string", name=toks[start + 2].text[1:-1])
            else:
                self.target(start, target_end, scope)
        return end

    def target(self, i, end, scope, **kwargs):
        """Go through the target between i and end of an assignment (or of a del)."""
        toks = self.toks
        while i < end:
            item_end = self.find((",",), i, end)
            if toks[i].text == "*":
                i += 1
            if toks[i].kind == NAME and i + 1 == item_end:
                self.bind(i, scope, **kwargs)
            elif toks[i].text in ("(", "[") and toks[i].close == item_end - 1:
                self.target(i + 1, item_end - 1, scope, **kwargs)
            else:
                self.expr(i, item_end, scope)
            i = item_end + 1
        return end

    def as_items(self, i, end, scope):
        """Go through the items of a with statement, or what an except clause catches, returning the index of the colon."""
        toks = self.toks
        close = toks[i].close
        # (the items of a with statement can be in parentheses)
        if toks[i].text == "(" and close is not None and toks[close + 1].text == ":" and self.find(("as",), i + 1, close) < close:
            self.as_items(i + 1, close, scope)
            return close + 1
        while i < end and toks[i].text != ":":
            i = self.expr(i, end, scope, stops=(",", ":", "as"))
            if i < end and toks[i].text == "as":
                target_end = self.find((",", ":"), i + 1, end)
                i = self.target(i + 1, target_end, scope)
            if i < end and toks[i].text == ",":
                i += 1
        return i

    def pattern(self, i, end, scope):
        """Go through the pattern between i and end of a case of a match statement."""
        toks = self.toks
        for i in range(i, end):
            # (other than attributes, the names of keyword arguments, wildcards, and what isn't a name)
            if toks[i].kind == NAME and toks[i - 1].text != "." and toks[i + 1].text != "=" and toks[i].text not in not_bound_in_patterns:
                if toks[i + 1].text in (".", "("):
                    self.renamer.add_use(toks[i], scope)
                else:
                    self.bind(i, scope)
        return end

    def import_items(self, i, end, scope, from_module=False):
        """Go through what an import statement imports."""
        toks = self.toks
        if toks[i].text == "(" and toks[i].close is not None:
            i, end = i + 1, toks[i].close
        while i < end:
            item_end = self.find((",",), i, end)
            as_ind = self.find(("as",), i, item_end)
            if as_ind + 1 < item_end:
                self.bind(as_ind + 1, scope)
            elif toks[i].kind == NAME:
                if i + 1 == item_end:
                    self.bind(i, scope, kind="import")
                elif not from_module:
                    self.bind(i, scope, kind="import_parts", other_tok=toks[item_end - 1])
            i = item_end + 1
        return end

    def declaration(self, i, end, scope):
        """Go through a global or nonlocal statement."""
        renamer = self.renamer
        toks = self.toks
        # (which, in the where statement's statement, is about what that assigns to)
        if not (renamer.in_main_stmt and scope.kind == "root"):
            for tok in toks[i + 1:end]:
                if tok.kind == NAME:
                    scope.declared[tok.text] = toks[i].text
                    if toks[i].text == "nonlocal" and scope.kind != "root":
                        renamer.add_use(tok, scope)
            renamer.declaration_stmts.append((scope, toks[i:end]))
        return end

    def type_alias(self, i, end, scope):
        """Go through a type alias statement from its name on."""
        name_ind = i
        i, value_scope = self.type_params(i + 1, scope)
        self.expr(i, end, value_scope, in_annotation=True)
        self.bind(name_ind, scope)
        return end

    def funcdef(self, i, end, scope):
        """Go through a function definition from its name on."""
        toks = self.toks
        name_ind = i
        def_scope = scope
        # (unlike anything else in its body, a data type's fields come from outside of it)
        if scope.field_defaults and toks[i].text == "__new__":
            scope.field_defaults = False
            self.renamer.add_field_defaults(self, i, scope.parent)
            scope = scope.parent
        i, outer_scope = self.type_params(i + 1, scope)
        self.renamer.add_funcdef(self, name_ind, i, def_scope)
        inner_scope = Scope("function", outer_scope)
        inner_scope.def_scope = def_scope
        inner_scope.name = toks[name_ind].text
        inner_scope.is_made = made_func_name_regex.match(inner_scope.name) is not None
        close = toks[i].close
        if toks[i].text == "(" and close is not None:
            i += 1
            if toks[i].kind == NAME:
                inner_scope.first_param = toks[i].text
            while i < close:
                if toks[i].kind == NAME:
                    i = self.bind(i, inner_scope)
                    if toks[i].text == ":":
                        i = self.expr(i + 1, close, outer_scope, stops=(",", "="), in_annotation=True)
                    if toks[i].text == "=":
                        i = self.expr(i + 1, close, scope, stops=(",",))
                else:
                    i += 1
            i = close + 1
        if toks[i].text == "->":
            i = self.expr(i + 1, self.find_line_end(i, end), outer_scope, stops=(":",), in_annotation=True)
        self.bind_definition(name_ind, def_scope)
        return self.body(i + 1, end, inner_scope)

    def classdef(self, i, end, scope):
        """Go through a class definition from its name on."""
        toks = self.toks
        name_ind = i
        i, outer_scope = self.type_params(i + 1, scope)
        if toks[i].text == "(":
            self.brackets(i, outer_scope)
            i = self.after(i)
        inner_scope = Scope("class", outer_scope)
        inner_scope.name = toks[name_ind].text
        i = self.body(i + 1, end, inner_scope)
        self.bind_definition(name_ind, scope)
        return i

    def type_params(self, i, scope):
        """Go through any type parameters at i, returning (the index after them, the scope that can use them)."""
        toks = self.toks
        close = toks[i].close
        if toks[i].text != "[" or close is None:
            return i, scope
        scope = Scope("transparent", scope)
        i += 1
        while i < close:
            if toks[i].kind == NAME:
                i = self.expr(self.bind(i, scope), close, scope, stops=(",",), in_annotation=True)
            else:
                i += 1
        return close + 1, scope

    def body(self, i, end, scope):
        """Go through the body of a function or class, which starts at i, right after the colon."""
        toks = self.toks
        start = i
        while start < end and toks[start].kind == NEWLINE:
            start += 1
        if toks[start].kind == INDENT and toks[start].close is not None:
            body_end = toks[start].close
        else:
            start, body_end = i, self.find_line_end(i, end)
        self.bodies.append((start, body_end, scope))
        return self.stmts(start, body_end, scope)

    def type_comment(self, i, tok, scope):
        """Go through the comment with the given token, which comes before the token at i, if it's a type comment, where
        scope is the one that the code is run in."""
        match = type_comment_regex.match(self.comp.get_ref("comment", tok.ref))
        if match is None:
            return
        # (the types of what a function takes and returns come before its body)
        for start, end, body_scope in self.bodies:
            if start < i <= end:
                scope = body_scope
        self.annotation_text(tok, match.group(2), scope, lambda new_type: self.comp.wrap_comment(match.group(1) + new_type))

    # EXPRESSIONS:

    def expr(self, i, end, scope, stops=(), in_annotation=False, in_call=False):
        """Go through the expressions between i and end, stopping at the first of the tokens in stops that isn't in brackets.

        in_annotation is whether they're (in) an annotation, in which strings are annotations too, and in_call is whether
        they're in parentheses, which could be those of a call."""
        toks = self.toks
        while i < end and toks[i].text not in stops:
            tok = toks[i]
            next_text = toks[i + 1].text
            if tok.text == "lambda":
                i = self.lambda_expr(i, end, scope)
                continue
            elif tok.kind == NAME:
                if i > 0 and toks[i - 1].text == "." or in_call and next_text == "=" or self.unmark_target(tok):
                    pass
                elif next_text == ":=":
                    # (which, in the where statement's statement, is a part of the value, which uses the block's variables)
                    target_scope = scope
                    while target_scope.kind == "comprehension":
                        target_scope = target_scope.parent
                    self.renamer.add_binding(tok, target_scope)
                else:
                    self.renamer.add_use(tok, scope, kind="annotation" if in_annotation else "name")
                    if next_text == "(" and tok.text in self.renamer.builder_lookups:
                        self.builder_call(i)
            elif tok.text in open_brackets and tok.close is not None:
                uses_start = len(self.renamer.uses)
                self.brackets(i, scope, in_annotation)
                if i > 0 and toks[i - 1].text == "_coconut_lazy_list":
                    self.renamer.add_lazy_list(self, i - 1, scope, uses_start)
            elif tok.kind in (STR, RAW_STR):
                self.string(i, scope, in_annotation)
            elif tok.kind == PASSTHROUGH and tok.ref in self.comp.passthrough_exprs:
                self.nested_exprs(tok, [self.comp.passthrough_exprs[tok.ref]], scope, self.comp.wrap_passthrough_expr)
            i = self.after(i)
        return min(i, end)

    def builder_call(self, i):
        """Note which names the call at i of the builder of a statement lambda gives it for what it looks up in the locals there
        (see Compiler.handle_expr_scope_closure)."""
        toks = self.toks
        end = self.after(i + 1)
        for str_toks in self.renamer.builder_lookups[toks[i].text].values():
            i += 1
            while i < end and not (toks[i].text == "lambda" and toks[i + 2].kind == NAME):
                i += 1
            if i < end:
                self.renamer.closure_entries += [(str_tok, toks[i + 2]) for str_tok in str_toks]

    def brackets(self, i, scope, in_annotation=False):
        """Go through what's in the brackets that open at i."""
        toks = self.toks
        end = self.after(i) - 1
        open_tok, close_tok = toks[i], toks[end]
        if in_annotation and toks[i].text == "[" and toks[i - 1].text in ("Literal", "Annotated"):
            in_annotation = False
            if toks[i - 1].text == "Annotated":
                i = self.expr(i + 1, end, scope, stops=(",",), in_annotation=True)
        elif open_tok.text == "(":
            if toks[i + 1].text == "lambda" and toks[i + 2].text == func_var + "s":
                self.made_lambda_brackets.add(end + 2)
            elif i in self.made_lambda_brackets or i > 1 and toks[i - 1].text == "in" and toks[i - 2].text == func_var:
                item_ind = i + 1
                while item_ind < end:
                    self.made_lambdas.add(item_ind)
                    item_ind = self.find((",",), item_ind, end) + 1
        before = [tok.text for tok in toks[max(0, i - 4):i]]
        i += 1
        for_ind = self.find(("for",), i, end)
        if for_ind == end:
            self.expr(i, end, scope, in_annotation=in_annotation, in_call=open_tok.text == "(")
            return end + 1

        comp_scope = Scope("comprehension", scope)
        if open_tok.text == "[" and not self.comp.target.startswith("3"):
            comp_scope.leaky_brackets = (open_tok, close_tok)
        comp_scope.is_generator = open_tok.text == "("
        # (for lazy lists (see also LazyListCapturer) and for the comprehensions of sets, frozensets, and multisets)
        comp_scope.is_made = comp_scope.is_generator and (
            toks[for_ind + 1].text == func_var
            or before[1:] == ["_coconut", ".", "next"]
            or before in (["_coconut", ".", "set", "("], ["_coconut", ".", "frozenset", "("])
            or before[2:] == ["_coconut_multiset", "("]
        )
        first_in_ind = self.find(("in",), for_ind + 1, end)
        if toks[first_in_ind + 1].kind == NAME and toks[first_in_ind + 2].text in close_brackets + ("for", "if"):
            comp_scope.first_iterable = toks[first_in_ind + 1].text
        self.expr(i, for_ind, comp_scope)
        comp_scope.clauses_start = len(self.renamer.uses)
        # (the first iterable is evaluated outside of the comprehension)
        iter_scope = scope
        while for_ind < end:
            in_ind = self.find(("in",), for_ind + 1, end)
            self.target(for_ind + 1, in_ind, comp_scope)
            i = self.expr(in_ind + 1, end, iter_scope, stops=("if", "for", "async"))
            iter_scope = comp_scope
            for_ind = self.expr(i, end, comp_scope, stops=("for",))
        return end + 1

    def lambda_expr(self, i, end, scope):
        """Go through a lambda."""
        toks = self.toks
        inner_scope = Scope("function", scope)
        inner_scope.is_made = i in self.made_lambdas or toks[i + 1].text.startswith(reserved_prefix)
        i += 1
        if toks[i].kind == NAME:
            inner_scope.first_param = toks[i].text
        while i < end and toks[i].text != ":":
            if toks[i].kind == NAME:
                i = self.bind(i, inner_scope)
                if toks[i].text == "=":
                    i = self.expr(i + 1, end, scope, stops=(",", ":"))
            else:
                i += 1
        return self.expr(i + 1, end, inner_scope, stops=lambda_end_toks)

    def string(self, i, scope, in_annotation):
        """Go through any code in the string at i."""
        comp = self.comp
        toks = self.toks
        tok = toks[i]
        if tok.kind == RAW_STR:
            if in_annotation:
                # (which is in an annotation in a string itself, so the strings in it can't be references)
                quote = tok.text[-1]
                self.annotation_str(tok, tok.text, scope, lambda annotation: quote + annotation.replace("\\", r"\\").replace(quote, "\\" + quote) + quote)
            else:
                # (the name of a class body that a default looks up (see Compiler.make_match_default), or the name of a type alias,
                #  which type checkers want to be that of what it's assigned to (see Compiler.type_alias_stmt_handle))
                before = "".join(prev_tok.text for prev_tok in toks[max(0, i - 8):i])
                if before == "_coconut.locals().get(" or before.endswith("=_coconut.TypeAliasType("):
                    self.renamer.add_use(tok, scope, kind="string", name=tok.text[1:-1])
                # (what the builder of a statement lambda looks up in the locals of where it's called; see builder_call)
                elif scope.is_made and lambda_locals_regex.match(scope.first_param or "") and scope.first_param in (toks[i - 2].text, toks[i + 2].text):
                    self.renamer.builder_lookups.setdefault(scope.name, OrderedDict()).setdefault(tok.text, []).append(tok)
                # (an entry in what lazy annotations or the code of a copyclosure method look names up in; see closure_dict_str
                #  and proc_funcdef)
                value_toks = toks[i + 2:i + 5]
                if value_toks and value_toks[0].text == "lambda":
                    value_toks = value_toks[2:]
                if toks[i + 1].text == ":" and value_toks and value_toks[0].text == tok.text[1:-1]:
                    self.renamer.closure_entries.append((tok, value_toks[0]))
        elif tok.ref in comp.f_str_exprs:
            _, strchar = comp.get_ref("str", tok.ref)
            string_parts = comp.f_str_parts[tok.ref]
            origin = comp.string_origins[tok.ref]
            self.nested_exprs(tok, comp.f_str_exprs[tok.ref], scope, lambda *exprs: comp.wrap_compiled_f_str(strchar, string_parts, list(exprs), origin))
        elif tok.ref in comp.exec_str_code:
            # (which sees all the names where the exec is, and defines its own names in a namespace of its own)
            code = comp.exec_str_code[tok.ref]
            walker = CodeWalker(self.renamer, code)
            self.renamer.nested_code.append((tok, [(code, walker.all_toks)], comp.wrap_exec_str))
            exec_scope = Scope("exec", scope)
            exec_scope.is_made = True
            exec_scope.exec_call = toks[i - 2], toks[i + 2], tok
            self.renamer.exec_codes.append((exec_scope, walker))
            walker.code(exec_scope)
        elif in_annotation or tok.ref in comp.annotation_strs:
            text, strchar = comp.get_ref("str", tok.ref)
            self.annotation_str(tok, strchar + text + strchar, scope, comp.wrap_annotation_str)
        return i + 1

    def nested_exprs(self, tok, exprs, scope, make_text):
        """Go through the expressions that the given token refers to, where make_text gives its new text from new ones."""
        walkers = [CodeWalker(self.renamer, expr) for expr in exprs]
        self.renamer.nested_code.append((tok, [(expr, walker.all_toks) for expr, walker in zip(exprs, walkers)], make_text))
        for walker in walkers:
            walker.expr(0, walker.end, scope)

    def annotation_str(self, tok, literal, scope, make_text):
        """Go through the annotation in the given string literal, where make_text gives the new text of its token."""
        try:
            annotation = ast.literal_eval(("u" if PY2 else "") + literal)
        except (ValueError, SyntaxError):
            return
        self.annotation_text(tok, annotation, scope, make_text)

    def annotation_text(self, tok, annotation, scope, make_text):
        """Go through the given annotation (as Python source), where make_text gives the new text of its token."""
        walker = CodeWalker(self.renamer, annotation)
        self.renamer.nested_code.append((tok, [(annotation, walker.all_toks)], make_text))
        walker.expr(0, walker.end, scope, in_annotation=True)


class AlwaysRunFinder(object):
    """Finds the tokens (in toks) of what the given CodeWalker is for that Python always gets to when it runs that, which leaves out
    whatever depends on a condition or a loop, or is only run later, as in a lambda, as well as everything after a statement that
    might keep what comes after it from being run."""

    def __init__(self, walker):
        self.walker = walker
        self.toks = []

    def stmts(self, i, end):
        """Find the tokens of the statements between i and end."""
        walker = self.walker
        toks = walker.toks
        while i < end:
            line_end = walker.find_line_end(i, end)
            stmt_end = walker.find((";",), i, line_end)
            word_ind = i + 1 if toks[i].text == "async" and toks[i + 1].kind == NAME else i
            word = toks[word_ind].text
            header_end = walker.find((":",), i, line_end)
            if word in ("def", "class") or word == "if" and toks[i + 1].text == "TYPE_CHECKING" and i + 2 == header_end:
                if walker.after(header_end) >= line_end:
                    # (what's between the header and its block is a marker for a type comment)
                    while line_end < end and toks[line_end].kind != INDENT:
                        line_end += 1
                    line_end = walker.after(line_end)
                i = line_end
            # (an else here is that of a loop, whose body can end the loop without getting to it)
            elif word in ("if", "while", "for", "with", "try", "match", "else"):
                return self.expr(word_ind + 1, header_end)
            elif word == "assert":
                return self.expr(i + 1, walker.find((",",), i, stmt_end))
            else:
                # (the values of type aliases are only evaluated once they're needed)
                if word not in ("import", "from", "global", "nonlocal") and not (word == "type" and toks[i + 1].kind == NAME):
                    self.expr(i, stmt_end)
                if word in ("return", "raise", "break", "continue") or any(tok.text == "yield" for tok in toks[i:stmt_end]):
                    return
                i = stmt_end + 1

    def expr(self, i, end):
        """Find the tokens of the expressions, which can be parts of a statement, between i and end."""
        toks = self.walker.toks
        while i < end:
            # (the index of each token of the expression that isn't in brackets or a lambda)
            inds = []
            while i < end and toks[i].text not in (",", ":", ":=") and toks[i].text not in assign_ops:
                if toks[i].text == "lambda":
                    i = self.after_lambda(i, end)
                else:
                    inds.append(i)
                    i = self.walker.after(i)
            i += 1
            texts = [toks[ind].text for ind in inds]
            if "if" in texts:
                if_ind = texts.index("if") + 1
                inds, texts = inds[if_ind:], texts[if_ind:]
            comparisons = 0
            for ind, text in zip(inds, texts):
                # (what comes after the second operator of a chain of comparisons only gets evaluated if the first one is true)
                comparisons += text in comparison_ops
                if text in ("and", "or", "else") or comparisons > 1:
                    break
                self.toks.append(toks[ind])
                if text in open_brackets and toks[ind].close is not None:
                    self.brackets(ind + 1, toks[ind].close)

    def after_lambda(self, i, end):
        """Get the index after the lambda at i."""
        toks = self.walker.toks
        i = self.walker.find((":",), i, end) + 1
        while i < end and toks[i].text not in lambda_end_toks:
            i = self.after_lambda(i, end) if toks[i].text == "lambda" else self.walker.after(i)
        return min(i, end)

    def brackets(self, i, end):
        """Find the tokens of what's in brackets between i and end."""
        find = self.walker.find
        for_ind = find(("for",), i, end)
        if for_ind < end:
            # (only the first iterable is always evaluated)
            i = find(("in",), for_ind, end) + 1
            end = find(("if", "for", "async"), i, end)
        self.expr(i, end)


def names_always_used(comp, code, is_expr=False):
    """Get the names that running the given compiled code, which is that of (the start of) the body of a function, or an expression
    in one if is_expr, always uses, in order, other than those that it might bind itself anywhere in it."""
    renamer = Renamer(comp, None)
    walker = CodeWalker(renamer, code)
    finder = AlwaysRunFinder(walker)
    root = Scope("root")
    if is_expr:
        walker.expr(0, walker.end, root)
        finder.expr(0, walker.end)
    else:
        walker.code(root)
        finder.stmts(0, walker.end)
    own_names = set(root.bound).union(tok.text for _, stmt_toks in renamer.declaration_stmts for tok in stmt_toks)
    uses = dict([(use.tok, use) for use in renamer.uses if use.kind in ("name", "deleted")])
    names = []
    for tok in finder.toks:
        if tok in uses:
            names += [uses[tok].name] if renamer.is_root_var(uses[tok]) else []
        elif tok.kind == STR and tok.ref in comp.f_str_exprs:
            for expr in comp.f_str_exprs[tok.ref]:
                names += names_always_used(comp, expr, is_expr=True)
        elif tok.kind == PASSTHROUGH and tok.ref in comp.passthrough_exprs:
            names += names_always_used(comp, comp.passthrough_exprs[tok.ref], is_expr=True)
    return [name for name in OrderedDict.fromkeys(names) if name not in own_names]


def used_when_run(comp, code, name):
    """Determine whether evaluating the given compiled expression, and then, if it's just a lambda, calling it, could use what the given
    name is outside of it, rather than only what calls something that it makes, which might not happen until later."""
    renamer = Renamer(comp, (name,))
    renamer.go_through(code, Scope("root"))
    is_lambda = code.lstrip("( ").startswith("lambda ")
    for use in renamer.uses:
        scope = use.scope
        while scope.kind != "root" and not scope.is_generator and (
            scope.kind != "function" or is_lambda and scope.parent.kind == "root"
        ):
            scope = scope.parent
        if scope.kind == "root" and renamer.is_root_var(use):
            return True
    return False


def names_in_target(comp, target):
    """Get all the names that the given compiled target of an assignment uses or binds."""
    renamer = Renamer(comp, None)
    walker = CodeWalker(renamer, target)
    walker.target(0, walker.end, Scope("root"))
    return set([use.name for use in renamer.uses])


def separate_case_names(comp, code, **kwargs):
    """Rename what's bound by the pattern of each case marked with case_names_start and case_names_end in the given compiled code,
    so that they're separate variables from those of the where blocks for the case (which the later cases need if the guard of
    that one fails, and which can have other types)."""
    while case_names_start in code:
        case_match = innermost_case_names_regex.search(code)
        indent, names, case_code = case_match.groups()
        case_code = PatternRenamer(comp, names.split(), **kwargs).rename(case_code)
        code = code[:case_match.start()] + indent + case_code + code[case_match.end():]
    return code
