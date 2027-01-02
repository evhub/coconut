#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Finds functions that a loop keeps and that use a variable that the loop gives a new value on every iteration.

Once such functions are called, all of them use the last value of the variable, which is practically never what was meant
(copyclosure functions keep the values). This only finds functions that are certainly kept until after the iteration that
they're made in: those added to a collection that nothing else in the loop could use. It goes through the compiled code of the
loop's body, since that has everything that keeps functions (such as pipelines) in the same form, but only to give a warning, so
whatever it can't tell, it leaves out.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import itertools

from coconut.constants import (
    keyword_vars,
    lnwrapper,
    funcwrapper,
    reserved_prefix,
    python_builtins,
    coconut_specific_builtins,
)
from coconut.compiler.util import (
    lazy_regex,
    is_lambda_expr,
    kept_exprs,
    split_display,
)
from coconut.compiler.scoping import (
    NAME,
    NEWLINE,
    INDENT,
    DEDENT,
    OTHER,
    Renamer,
    Scope,
    assign_ops,
    join_toks,
    tokenize,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# {method that adds something to a collection: how many arguments it takes, the last of which is what it adds}
adding_methods = {
    "append": 1,
    "add": 1,
    "appendleft": 1,
    "insert": 2,
    "setdefault": 2,
}

# what moves the variable that a while loop depends on forward (or back)
step_ops = ("+=", "-=", "*=", "/=", "//=", "<<=", ">>=")

# how many levels of functions in functions, or of variables that are assigned to other ones, to look into
max_depth = 10

block_keywords = ("if", "elif", "else", "for", "while", "try", "except", "finally", "with")
exit_keywords = ("return", "raise", "break")

# what gives something new each time that it's evaluated, even if it doesn't use anything that the loop gives a new value: getting
#  the next item of something, and making an empty container (or object), which is only of use if something gets put in it
new_value_regex = lazy_regex(
    r"(?<![\w.])(?:next|input)\)?\(|\.(?:pop|popleft|popitem|readline|get_nowait|recv)\(|\.get\(\)"
    r"|^\(*(?:\[\]|\{\}|(?:_coconut\.)?(?:list|dict|set|object|deque)\(\))\)*$",
)

funcdef_ref_regex = lazy_regex(re.escape(funcwrapper) + r"([0-9]+)\b")
def_name_regex = lazy_regex(r"(?:async\s+)?def\s+([^\W\d]\w*)\s*[(\[]", re.U)
match_check_regex = lazy_regex(reserved_prefix + r"_\w*match_check\w*\Z")
no_match_regex = lazy_regex(r"(" + reserved_prefix + r"_\w*match_check\w*) is False\Z")
# what never returns, other than by raising an exception
ends_program_regex = lazy_regex(r"\(*(?:(?:sys\.)?exit|quit|os\._exit|os\.abort|_coconut_raise)\)*\(|assert False\b")
suspends_regex = lazy_regex(r"\b(?:yield|await)\b")
called_name_regex = lazy_regex(r"(?<![\w.])([^\W\d]\w*)\)?\(", re.U)
method_call_regex = lazy_regex(r"\.\s*[^\W\d]\w*\)?\(", re.U)


# -----------------------------------------------------------------------------------------------------------------------
# STATEMENTS:
# -----------------------------------------------------------------------------------------------------------------------


class Stmt(object):
    """A statement (or a clause of one) of compiled code, whose tokens (those of its header, for one that has a block) are those
    from start to end."""
    __slots__ = ("word", "start", "end", "block")

    def __init__(self, word, start, end, block=None):
        self.word = word
        self.start = start
        self.end = end
        self.block = block


def other_clauses(stmts):
    """Get the clauses at the start of the given statements, which are of the statement before them."""
    return itertools.takewhile(lambda stmt: stmt.word in ("elif", "except", "else", "finally"), stmts)


class CannotParse(Exception):
    """Raised for compiled code that isn't laid out as LoopFunctionFinder needs it to be."""


class State(object):
    """What's known at a point in the body of a loop: the names that have been given a new value since the iteration started,
    and {name: the tokens (start, end) of what it's assigned to or the reference of the function it's the name of}."""
    __slots__ = ("new_names", "values")

    def __init__(self, new_names=(), values=()):
        self.new_names = set(new_names)
        self.values = dict(values)

    def copy(self):
        """Copy the state."""
        return State(self.new_names, self.values)

    def become_any_of(self, states):
        """Change this to what's known if any of the given states could be the current one."""
        if states:
            # (Coconut only uses its own variables where they've been assigned to)
            made_names = [name for state in states for name in state.new_names if name.startswith(reserved_prefix)]
            self.new_names = set(states[0].new_names).intersection(*[state.new_names for state in states[1:]]).union(made_names)
            self.values = {
                name: value for name, value in states[0].values.items()
                if all(state.values.get(name) == value for state in states[1:])
            }


class KeptFunction(object):
    """A function that a loop keeps: the names of the variables that it uses the latest values of, the line number of the
    statement that keeps it, and, if it's from a def statement, that function's name, original, and loc, and the names of what
    keeps it (see kept_exprs)."""
    __slots__ = ("names", "ln", "def_info", "keepers")

    def __init__(self, names, ln, def_info, keepers):
        self.names = names
        self.ln = ln
        self.def_info = def_info
        self.keepers = keepers


# -----------------------------------------------------------------------------------------------------------------------
# FINDER:
# -----------------------------------------------------------------------------------------------------------------------


class LoopFunctionFinder(object):
    """Finds the functions that a loop with the given compiled header and body keeps (see above), where new_names are the names
    that the header gives a new value on every iteration, is_while is whether it's a while loop, and comp is the compiler."""

    def __init__(self, comp, header, body, new_names, is_while=False):
        self.comp = comp
        self.is_while = is_while
        self.header = header
        self.new_names = new_names
        self.all_toks, self.toks, _ = tokenize(body)
        self.end = len(self.toks) - 4
        inds = {tok: i for i, tok in enumerate(self.all_toks)}
        # the index in all_toks of each token
        self.all_inds = [inds[tok] for tok in self.toks[:self.end]]
        # [(the start and end of the tokens of a collection, the statement that adds to it, whether that only adds functions, the
        #  functions that it adds which use the variables of the loop)]
        self.additions = []
        # the names that the loop assigns to
        self.assigned_names = set(new_names)
        # where the block of the loop itself ends, before any else clause
        self.body_end = self.end
        # the names of the functions that the loop calls, other than those of built-ins
        self.called_names = set()

    # PARSING:

    def after(self, i):
        """Get the index after the token at i, or after what closes it if it opens brackets or a block."""
        close = self.toks[i].close
        return (i if close is None else close) + 1

    def find(self, texts, i, end):
        """Get the index of the first token between i and end that's one of those given and isn't in brackets, or end."""
        while i < end and self.toks[i].text not in texts:
            i = self.after(i)
        return min(i, end)

    def find_assign_op(self, start, end):
        """Get the index of the first assignment operator between the given indices, or end if there isn't one."""
        op_ind = self.find(tuple(assign_ops) + ("lambda",), start, end)
        return op_ind if op_ind < end and self.toks[op_ind].text != "lambda" else end

    def code(self, start, end):
        """Get the code of the tokens between the given indices."""
        if start >= end:
            return ""
        return join_toks([
            tok for tok in self.all_toks[self.all_inds[start]:self.all_inds[end - 1] + 1]
            if not (tok.kind == OTHER and tok.text.startswith(lnwrapper))
        ])

    def line_number(self, i):
        """Get the line number of the line that the token at i is in, or None if it doesn't have one."""
        for tok in self.all_toks[self.all_inds[i]:]:
            if tok.kind == OTHER and tok.text.startswith(lnwrapper):
                return int(re.match(r"[0-9]+", tok.text[len(lnwrapper):]).group())
        return None

    def block_at(self, i):
        """Get (the statements of the block that starts after the colon before i, the index after it)."""
        while i < self.end and self.toks[i].kind == NEWLINE:
            i += 1
        if self.toks[i].kind != INDENT or self.toks[i].close is None:
            raise CannotParse()
        close = self.toks[i].close
        return self.stmts(i + 1, close), close + 1

    def stmts(self, i, end):
        """Get the statements between the given indices."""
        toks = self.toks
        stmts = []
        while i < end:
            if toks[i].kind in (NEWLINE, INDENT, DEDENT) or toks[i].text == ";":
                i += 1
                continue
            line_end = i
            while line_end < end and toks[line_end].kind not in (NEWLINE, INDENT, DEDENT):
                line_end = self.after(line_end)
            if line_end > end:
                raise CannotParse()
            word = toks[i].text
            if word == "async" and toks[i + 1].text in block_keywords:
                word = toks[i + 1].text
            # (in the compiled code so far, functions are references, which start like a def does)
            is_def_ref = word == "def" and toks[i + 1].text == ":"
            if toks[line_end - 1].text == ":" and not is_def_ref:
                block, next_i = self.block_at(line_end)
                stmts.append(Stmt(word, i, line_end - 1, block))
                i = next_i
            elif word in block_keywords:
                raise CannotParse()
            else:
                while i < line_end:
                    stmt_end = self.find((";",), i, line_end)
                    if i < stmt_end:
                        stmts.append(Stmt(toks[i].text, i, stmt_end))
                    i = stmt_end + 1
        return stmts

    # NAMES:

    def names_used(self, code, names, only_later=False, func_name=None):
        """Get which of the given names the given code (that of func_name, if given) uses from outside of it. If only_later, only
        includes those that are looked up once a function in the code is called, and that no function in it declares."""
        inspected = self.comp.show_names_used_in_code_added_before(code, names, inside=(func_name,))
        finder = Renamer(self.comp, names)
        finder.go_through(inspected, Scope("root"))
        found = set()
        excluded = set()
        for use in finder.uses:
            if not finder.is_root_var(use):
                continue
            in_function = False
            scope = use.scope
            while scope is not None:
                in_function = in_function or scope.kind == "function"
                if use.name in scope.declared:
                    excluded.add(use.name)
                scope = scope.parent
            if use.kind != "annotation" and (in_function or not only_later):
                found.add(use.name)
        return found - excluded if only_later else found

    def target_names(self, start, end):
        """Get the names that the target between the given indices binds, or None if it's (partly) something else."""
        names = set()
        for i in range(start, end):
            tok = self.toks[i]
            if tok.kind == NAME and tok.text not in keyword_vars and (i + 1 == end or self.toks[i + 1].text in (",", ")", "]")):
                names.add(tok.text)
            elif tok.text not in ("(", ")", "[", "]", ",", "*"):
                return None
        return names

    def walrus_names(self, start, end):
        """Get the names that any := between the given indices assigns to."""
        return set(tok.text for tok, next_tok in zip(self.toks[start:end], self.toks[start + 1:end]) if next_tok.text == ":=")

    # FUNCTIONS:

    def raw_code(self, code):
        """Get the given code with the definitions of all the functions in it, as they are before they're processed."""
        for _ in range(max_depth):
            new_code = self.comp.with_raw_funcdefs(code)
            if new_code == code:
                break
            code = new_code
        return code

    def get_funcdef(self, func_id):
        """Get (the decorators, the definition) of the function with the given reference."""
        decorators, funcdef = self.comp.get_raw_funcdef(func_id)
        return decorators, self.raw_code(funcdef)

    def names_used_when_called(self, func_name, funcdef, names):
        """Get which of the given names the function with the given name and definition uses the latest value of when it's called."""
        prefix_match = self.comp.raw_funcdef_prefix_regex.match(funcdef.lstrip())
        if prefix_match and "copyclosure" in prefix_match.group():
            return set()
        return self.names_used(self.comp.raw_funcdef_prefix_regex.sub("", funcdef), names, only_later=True, func_name=func_name)

    def functions_in(self, code, state, depth=0):
        """Get ([(names, def_info, keepers) for each function that what the given expression evaluates to keeps] (see KeptFunction),
        whether it only has functions in it)."""
        functions = []
        only_functions = True
        for kept_code, bound_names, keepers in kept_exprs(code):
            names = state.new_names - bound_names
            value = state.values.get(kept_code)
            func_name = self.comp.lambda_builder_names.get(kept_code, kept_code)
            if is_lambda_expr(kept_code):
                functions.append((self.names_used(kept_code, names, only_later=True), None, keepers))
            elif func_name in self.comp.add_code_before:
                funcdef = self.comp.match_func_code.get(func_name, self.comp.add_code_before[func_name])
                # (type checkers can see something else)
                func_match = funcdef_ref_regex.search(funcdef)
                if func_match:
                    _, funcdef = self.get_funcdef(int(func_match.group(1)))
                functions.append((self.names_used_when_called(func_name, funcdef, names), None, keepers))
            elif isinstance(value, tuple) and depth < max_depth:
                inner_functions, only_inner_functions = self.functions_in(self.code(*value), state, depth + 1)
                functions += [(inner_names, def_info, keepers + inner_keepers) for inner_names, def_info, inner_keepers in inner_functions]
                only_functions = only_functions and only_inner_functions
            elif isinstance(value, int):
                decorators, funcdef = self.get_funcdef(value)
                # (a decorator could make it into anything)
                if decorators.strip():
                    only_functions = False
                else:
                    original, loc = self.comp.get_ref("func", value)[:2]
                    functions.append((self.names_used_when_called(kept_code, funcdef, names), (kept_code, original, loc), keepers))
            else:
                only_functions = False
        return functions, only_functions

    # GOING THROUGH THE LOOP:

    def is_collection(self, start, end):
        """Whether what's between the given indices is a name, attribute, or item of one."""
        toks = self.toks
        if toks[start].kind != NAME or toks[start].text in keyword_vars or toks[start].text.startswith(reserved_prefix):
            return False
        i = start + 1
        while i < end:
            if toks[i].text == "." and toks[i + 1].kind == NAME:
                i += 2
            elif toks[i].text == "[" and toks[i].close is not None:
                i = toks[i].close + 1
            else:
                return False
        return i == end

    def find_addition(self, stmt):
        """If the given statement (without a block) just adds something to a collection, get (the start and end of the tokens of the
        collection, the code of what's added), otherwise None."""
        toks = self.toks
        start, end = stmt.start, stmt.end
        op_ind = self.find_assign_op(start, end)
        if op_ind < end:
            value = self.code(op_ind + 1, end)
            if self.find_assign_op(op_ind + 1, end) < end:
                return None
            elif toks[op_ind].text == "+=":
                return (start, op_ind, value) if toks[op_ind + 1].text in ("[", "(") and self.is_collection(start, op_ind) else None
            # the item that's assigned to is what's in the last brackets
            item_ind = start
            while item_ind < op_ind and self.after(item_ind) < op_ind:
                item_ind = self.after(item_ind)
            if toks[item_ind].text == "[" and item_ind > start and self.is_collection(start, item_ind):
                return start, item_ind, value
            return None

        close = toks[start].close
        if toks[start].text == "(" and close is not None and toks[close + 1].text == "(":
            start, method_end, args_ind = start + 1, close, close + 1
        else:
            args_ind = start
            while args_ind < end and self.after(args_ind) < end:
                args_ind = self.after(args_ind)
            method_end = args_ind
        if toks[args_ind].text != "(" or self.after(args_ind) != end or method_end - start < 3 or toks[method_end - 2].text != ".":
            return None
        args = split_display(self.code(args_ind + 1, end - 1))
        if len(args) > 1 and not args[-1].strip():
            args.pop()
        if adding_methods.get(toks[method_end - 1].text) != len(args) or not self.is_collection(start, method_end - 2):
            return None
        return start, method_end - 2, args[-1]

    def leaves_loop(self, stmts, in_inner_loop):
        """Whether going through the given statements always leaves the loop, where in_inner_loop is whether they're in a loop in it."""
        for i, stmt in enumerate(stmts):
            if stmt.word in exit_keywords and not (stmt.word == "break" and in_inner_loop):
                return True
            if stmt.block is None:
                if ends_program_regex.match(self.code(stmt.start, stmt.end)):
                    return True
                continue
            if stmt.word not in ("if", "with", "try", "for", "while"):
                continue
            header = self.code(stmt.start + 1, stmt.end)
            if stmt.word in ("for", "while"):
                if not self.has_break(stmt.block) and (header == "True" or any(
                    self.leaves_loop(clause.block, in_inner_loop) for clause in other_clauses(stmts[i + 1:])
                )):
                    return True
                continue
            # {the keyword of each other clause of the statement: whether all of those with that keyword leave the loop}
            clauses = {}
            for clause in other_clauses(stmts[i + 1:]):
                clauses[clause.word] = clauses.get(clause.word, True) and self.leaves_loop(clause.block, in_inner_loop)
            if clauses.pop("finally", False):
                return True
            leaves = self.leaves_loop(stmt.block, in_inner_loop)
            if stmt.word == "try":
                # (the else clause comes after the try block)
                leaves = clauses.pop("else", False) or leaves
            elif stmt.word == "if" and "else" not in clauses:
                # (the last case of a match statement is an if for whether none of the others matched)
                match_check = no_match_regex.match(header)
                leaves = leaves and match_check is not None and all(
                    self.leaves_loop(block, in_inner_loop) for block in self.case_blocks(stmts[:i], match_check.group(1))
                )
            if leaves and all(clauses.values()):
                return True
        return False

    def has_break(self, stmts):
        """Whether there's any break in the given statements (other than in those of a loop that are certainly for that loop)."""
        return any(stmt.word == "break" or stmt.block and stmt.word not in ("for", "while") and self.has_break(stmt.block) for stmt in stmts)

    def case_blocks(self, stmts, match_check):
        """Get the blocks of the cases in the given statements of the match statement with the given variable for whether it matched."""
        blocks = []
        for stmt in stmts:
            header = self.code(stmt.start + 1, stmt.end)
            if header == match_check + " is True":
                blocks.append(stmt.block)
            elif header == match_check + " is False":
                blocks += self.case_blocks(stmt.block, match_check)
        return blocks

    def ends_early(self, stmts):
        """Whether nothing after the given statements comes after them, for what's known after an if or try statement."""
        return bool(stmts) and (stmts[-1].word == "continue" or self.leaves_loop(stmts, False))

    def go_through(self, stmts, state, rest=(), in_inner_loop=False):
        """Go through the given statements, updating the state that they start in, where rest has (the statements, whether they're in a
        loop in the loop) for what comes after the blocks that they're in."""
        # the state before the if or try statement that the current clause is in, and those that its clauses so far can end in
        before, ends = state.copy(), []
        for i, stmt in enumerate(stmts):
            after = ((stmts[i + 1:], in_inner_loop),) + rest
            if stmt.word in ("try", "except"):
                after += tuple(
                    (clause.block, in_inner_loop) for clause in other_clauses(stmts[i + 1:])
                    if clause.word == "finally" or clause.word == "else" and stmt.word == "try"
                )
            if stmt.block is None:
                self.simple_stmt(stmt, state, after)
                continue

            header = self.code(stmt.start + 1, stmt.end)
            walrus_names = self.walrus_names(stmt.start, stmt.end)
            if walrus_names and (self.names_used(header, state.new_names) or new_value_regex.search(header)):
                state.new_names |= walrus_names
            if stmt.word in ("if", "try"):
                before, ends = state.copy(), []
            if header == "TYPE_CHECKING":
                stmt.block = []
            # (what comes after a pattern that didn't match doesn't use the names that it binds)
            elif stmt.word == "finally" or match_check_regex.match(header) or stmt.word == "else" and stmts[i - 1].word in ("try", "except", "for", "while"):
                self.go_through(stmt.block, state, after, in_inner_loop)
            elif stmt.word in ("if", "elif", "else", "try", "except"):
                inner_state = before.copy()
                self.go_through(stmt.block, inner_state, after, in_inner_loop)
                if not self.ends_early(stmt.block):
                    ends.append(inner_state)
                state.become_any_of(ends + ([before] if stmt.word in ("if", "elif") else []))
            elif stmt.word == "with":
                item_start = stmt.start + 1
                while item_start < stmt.end:
                    item_end = self.find((",",), item_start, stmt.end)
                    as_ind = self.find(("as",), item_start, item_end)
                    if as_ind < item_end:
                        self.assign(self.target_names(as_ind + 1, item_end), self.code(item_start, as_ind), state)
                    item_start = item_end + 1
                self.go_through(stmt.block, state, after, in_inner_loop)
            elif stmt.word in ("for", "while"):
                inner_state = state.copy()
                if stmt.word == "for":
                    in_ind = self.find(("in",), stmt.start, stmt.end)
                    for_ind = stmt.start + (self.toks[stmt.start].text == "async")
                    self.assign(self.target_names(for_ind + 1, in_ind), self.code(in_ind + 1, stmt.end), inner_state)
                self.go_through(stmt.block, inner_state, after, in_inner_loop=True)
                state.become_any_of([inner_state, state.copy()])
            else:
                # (a class body, or something that only type checkers see)
                self.assign(self.target_names(stmt.start + 1, stmt.start + 2), "", state)

    def assign(self, names, value, state, value_toks=None):
        """Update the state for an assignment of the given value (whose tokens are value_toks, if it's just that) to the given names."""
        for name in names or ():
            state.values.pop(name, None)
        if not names:
            return
        self.assigned_names |= names
        if self.names_used(value, state.new_names) or new_value_regex.search(value.strip()):
            state.new_names |= names
        else:
            state.new_names -= names
        if value_toks is not None and len(names) == 1:
            state.values[list(names)[0]] = value_toks

    def simple_stmt(self, stmt, state, rest):
        """Go through the given statement, which doesn't have a block."""
        toks = self.toks
        start, end = stmt.start, stmt.end
        func_match = funcdef_ref_regex.match(self.code(start, end))
        if func_match:
            func_id = int(func_match.group(1))
            name_match = def_name_regex.match(self.comp.raw_funcdef_prefix_regex.sub("", self.get_funcdef(func_id)[1].lstrip()))
            if name_match:
                state.values[name_match.group(1)] = func_id
                state.new_names.discard(name_match.group(1))
            return

        found = self.find_addition(stmt)
        if found is not None:
            collection_start, collection_end, value = found
            functions, only_functions = self.functions_in(value, state)
            # (if the loop ends right after this, the variables don't change again)
            is_last = any(self.leaves_loop(rest_stmts, in_inner_loop) for rest_stmts, in_inner_loop in rest)
            self.additions.append((collection_start, collection_end, stmt, only_functions, [
                KeptFunction(names, self.line_number(start), def_info, keepers)
                for names, def_info, keepers in functions if names and not is_last
            ]))
            return

        walrus_names = self.walrus_names(start, end)
        if walrus_names:
            self.assign(walrus_names, self.code(start, end), state)
        op_ind = self.find_assign_op(start, end)
        if op_ind == end or toks[op_ind].text != "=":
            return
        # (an annotation comes after the target)
        colon_ind = self.find((":",), start, op_ind)
        value_start = op_ind + 1
        targets = [(start, colon_ind)]
        while True:
            next_op = self.find_assign_op(value_start, end)
            if next_op == end:
                break
            targets.append((value_start, next_op))
            value_start = next_op + 1
        for target in targets:
            is_name = target[1] == target[0] + 1
            self.assign(self.target_names(*target), self.code(value_start, end), state, value_toks=(value_start, end) if is_name else None)

    # PUTTING IT TOGETHER:

    def changed_by_loop(self, stmts):
        """Get the names that the given statements and those in them change the values of, rather than giving them new ones."""
        names = set()
        for stmt in stmts:
            if stmt.block is not None:
                names |= self.changed_by_loop(stmt.block)
                continue
            op_ind = self.find_assign_op(stmt.start, stmt.end)
            if op_ind == stmt.end:
                continue
            targets = self.target_names(stmt.start, self.find((":",), stmt.start, op_ind)) or set()
            if self.toks[op_ind].text != "=":
                names |= targets
            elif targets:
                names |= self.names_used(self.code(op_ind + 1, stmt.end), targets)
        return names

    def find_progress_name(self, stmts):
        """Get the name of the variable that decides when a while loop with the given statements ends, if every iteration certainly
        moves it on, as in 'while i < n: ...; i += 1' or 'while node: ...; node = node.next', such that whatever gets calculated from
        it is a new value on every iteration, or else None."""
        names = list(self.names_used(self.header, self.assigned_names | self.changed_by_loop(stmts)))
        if len(names) != 1 or any(self.has_continue(stmt.block) for stmt in stmts if stmt.block):
            return None
        name = names[0]
        for stmt in stmts:
            if stmt.block is None and self.toks[stmt.start].text == name:
                op_ind = stmt.start + 1
                op = self.toks[op_ind].text
                if op in step_ops or op == "=" and re.match(
                    r"\(*" + name + r"(?:[ \t]*[-+*/]|\[|\.\w+\Z)",
                    self.code(op_ind + 1, stmt.end),
                    re.U,
                ):
                    return name
        return None

    def has_continue(self, stmts):
        """Whether there's any continue in the given statements, including for the loops in them."""
        return any(stmt.word == "continue" or stmt.block and self.has_continue(stmt.block) for stmt in stmts)

    def other_code(self, additions):
        """Get all the code that the loop could run, other than the given additions' collections and the functions that they keep."""
        left_out = set()
        for start, end, stmt, only_functions, _ in additions:
            left_out.update(range(start, end) if not only_functions else range(stmt.start, stmt.end))
            if only_functions:
                # (what's in the brackets that say where in the collection to put it is still used)
                for i in range(start, self.find_assign_op(start, stmt.end) if self.toks[end].text == "[" else end):
                    if self.toks[i].text == "[":
                        left_out.difference_update(range(i, self.toks[i].close + 1))
        code = self.header + "\n" + self.code_without(left_out)

        # put in the code of the functions that it uses
        out = [code]
        defs = {}
        for func_id in funcdef_ref_regex.findall(code):
            decorators, funcdef = self.get_funcdef(int(func_id))
            name_match = def_name_regex.match(self.comp.raw_funcdef_prefix_regex.sub("", funcdef.lstrip()))
            out.append(decorators)
            if name_match is None:
                out.append(funcdef)
            else:
                defs.setdefault(name_match.group(1), []).append(funcdef)
        done = set()
        i = 0
        while i < len(out):
            out[i] = self.comp.with_f_str_exprs(out[i])
            for name in re.findall(r"(?<![\w.])[^\W\d]\w*", out[i], re.U):
                if name in done:
                    continue
                done.add(name)
                out += defs.get(name, [])
                func_name = self.comp.lambda_builder_names.get(name, name)
                if func_name in self.comp.add_code_before:
                    out.append(self.raw_code(self.comp.match_func_code.get(func_name, self.comp.add_code_before[func_name])))
            i += 1
        return "\n".join(out)

    def code_without(self, left_out):
        """Get the code of the body (but not any else clause) without the tokens with the given indices."""
        left_out_inds = set(self.all_inds[i] for i in left_out)
        return "".join(
            tok.text for i, tok in enumerate(self.all_toks[:self.all_inds[self.body_end - 1] + 1])
            if i not in left_out_inds
        )

    def find_kept(self):
        """Get [(the name of the variable that the collection is in, KeptFunction) for each function that the loop certainly keeps],
        and set called_names."""
        try:
            stmts, self.body_end = self.block_at(1 if self.toks[0].text == ":" else 0)
            self.go_through(stmts, State(self.new_names))
            progress_name = self.find_progress_name(stmts) if self.is_while else None
            if progress_name is not None:
                self.additions = []
                self.go_through(stmts, State(self.new_names.union((progress_name,))))
        except CannotParse:
            return []
        if not any(kept for _, _, _, _, kept in self.additions):
            return []

        changed_names = self.changed_by_loop(stmts)
        all_code = self.other_code(self.additions)
        # (whatever the function is given to could call it before the loop goes on)
        if suspends_regex.search(all_code):
            return []
        # (what a while loop's condition uses can make this the last iteration)
        if any(re.search(r"(?<![\w.])" + name + r"\s*=\s*(?:True|False)\b", all_code, re.U) for name in self.names_used(self.header, self.assigned_names)):
            return []
        self.called_names = set(called_name_regex.findall(all_code)).difference(keyword_vars, python_builtins, coconut_specific_builtins)
        found = []
        for start, end, stmt, _, kept in self.additions:
            root = self.toks[start].text
            if not kept or self.uses_collection(all_code, root, self.code(start, end)):
                continue
            # (if every iteration assigns to the same item, it only keeps the last function, which is right to use the last value)
            op_ind = self.find_assign_op(start, stmt.end)
            if (
                op_ind < stmt.end and self.toks[op_ind].text == "="
                and not self.names_used(self.code(start, op_ind), self.assigned_names | changed_names)
            ):
                continue
            for function in kept:
                function.names = sorted(function.names - changed_names - set((root,)))
                if function.names:
                    found.append((root, function))
        return found

    def uses_collection(self, code, root, collection):
        """Whether the given code could use the given collection, which is (in an attribute or item of) the variable root."""
        is_attr = collection != root and collection[len(root):].lstrip().startswith(".")
        for match in re.finditer(r"(?<![\w.])" + root + r"\b(\s*\.\s*(\w+)(\)?\()?)?", code, re.U):
            if not is_attr or not match.group(1) or match.group(3):
                return True
            attr = re.match(r"\s*\.\s*(\w+)", collection[len(root):], re.U).group(1)
            if match.group(2) == attr:
                return True
        return False
