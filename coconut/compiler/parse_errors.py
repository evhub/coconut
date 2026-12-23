#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Explains why parsing failed, for the messages of CoconutParseErrors.

The compiler parses in one pass, without an error-recovering parser, so when parsing fails, all it
knows is the furthest point that the parser reached. diagnose_parse_error looks at the processed
source around that point (where strings and comments have been replaced with holds and indentation
with markers) for the common mistakes that end up there, such as a missing ':', a missing
indented block, a binary operator with nothing after it, or an operator from another language.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import difflib
import unicodedata

from coconut.constants import (
    openindent,
    closeindent,
    strwrapper,
    unwrapper,
    reserved_vars,
    reserved_compiler_symbols,
    custom_op_var,
)
from coconut.util import lazy_regex
from coconut.compiler.util import lineno

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

indent_chars = openindent + closeindent

# a comment hold at the end of a line
comment_hold_re = lazy_regex(r"[ \t]*#\d+" + unwrapper + r"[ \t]*\Z")

# the non-ASCII characters that Coconut's grammar parses (as alternatives to operators, like '\u2192' for '->', or to explain
#  them, like curly quotes), and the compiler's own markers, which aren't invalid characters in its processed source
grammar_unicode_chars = (
    "\xa6\xab\xac\xbb\xd7\xf7\u037e\u03bb\u2018\u2019\u201c\u201d\u2026\u207b\u2191\u2192\u21a4\u21a6\u21d2\u2218\u2229\u222a"
    + "\u2260\u2264\u2265\u2286\u2287\u228a\u228b\u23e8"
    + "".join(sym for sym in reserved_compiler_symbols if len(sym) == 1)
)


def char_message(char):
    """Get the message for the character char, which can't be where it is."""
    return "invalid character '%s' (U+%04X)" % (char, ord(char))


def invalid_char_message(char):
    """Get the message for the character char, which can't be in Coconut code outside of strings and comments, as in a
    symbol or non-breaking space pasted from elsewhere, or None if it can be (or might be part of a name)."""
    if ord(char) < 128 or char in grammar_unicode_chars:
        return None
    category = unicodedata.category(char)
    # (letters, digits, and combining marks can be in names)
    if category[0] in "LNM" or category == "Pc":
        return None
    if category[0] in "ZC":
        return "invalid non-printable character U+%04X" % (ord(char),)
    return char_message(char)


# operators that need an expression after them (longest first, so the longest match wins)
operand_ops = tuple(sorted((
    "|>", "|*>", "|**>", "<|", "<*|", "<**|", "|?>", "|?*>", "|?**>", "<?|", "<*?|", "<**?|",
    "..", "..>", "<..", "..*>", "<*..", "..**>", "<**..", "..?>", "<?..", "..?*>", "<*?..", "..?**>", "<**?..",
    "->", "=>", "::", "??", "&:", ":=",
    "+", "-", "*", "/", "//", "%", "@", "**", "<<", ">>", "&", "|", "^", "~",
    "<", ">", "<=", ">=", "==", "!=",
    "=", "+=", "-=", "*=", "/=", "//=", "%=", "@=", "**=", "<<=", ">>=", "&=", "|=", "^=", "??=", "|>=", "::=", "..=",
), key=len, reverse=True))

# built-in types, which are likely to be type annotations
builtin_type_names = (
    "int", "float", "complex", "str", "bytes", "bool", "list", "dict", "set", "frozenset", "tuple", "object", "type",
    "bytearray", "range", "slice", "None",
)

# characters that operators are made of (not counting '$', for partial application), every operator, and the operators
#  from other languages that have their own messages
op_chars = "+-*/%@&|^~<>=!.:?"
known_ops = frozenset(operand_ops + ("<:", "?", "?.", ".", ":", "...", "!"))
other_language_ops = ("&&", "||", "===", "<>")

# keywords that need an expression after them
operand_keywords = (
    "and", "or", "not", "in", "is", "if", "else", "lambda", "await", "assert", "del", "matches",
    "elif", "while", "for", "with", "from", "import", "as",
)
operand_keyword_at_end_re = lazy_regex(r"(?:^|[^\w.])(" + "|".join(operand_keywords) + r")\Z", re.U)
operand_keyword_before_colon_re = lazy_regex(
    r"(?:^|[^\w.])(" + "|".join(k for k in operand_keywords if k not in ("else", "lambda")) + r")\Z",
    re.U,
)

# what can't start an expression (so an operator right before it is missing its operand)
# the start of a function or data definition's parameters, up to its '('
def_header_re = lazy_regex(r"(?:^|[^\w.])(def|data)(?:[ \t]+[^\W\d][\w.]*)?(?:\[[^\]]*\])?[ \t]*\Z", re.U)
# the header of an assignment function, as in 'def f(n) =' (with its body on the lines after it)
assign_def_header_re = lazy_regex(r"(?:(?:async|match|addpattern|copyclosure|recursive|yield)[ \t]+)*def[ \t]+([^\W\d]\w*)[^\n]*[^=<>!:]=\Z", re.U)

no_operand_re = lazy_regex(r"[ \t\x0c]*(?:\Z|\n|\|?\)|[\]},;]|:(?!=)|#\d+" + unwrapper + r")")

# keywords that start statements, for suggesting fixes to misspelled ones (most common first, to break ties)
statement_keywords = (
    "def", "class", "return", "import", "from", "assert", "if", "elif", "else", "for", "while", "with", "try",
    "except", "finally", "raise", "match", "case", "data", "yield", "lambda", "pass", "break", "continue", "del",
    "global", "nonlocal", "async", "await", "where", "operator",
)
min_keyword_similarity = 0.75
# Coconut's other words that can start statements, which aren't misspellings of the above
other_statement_words = ("final", "lazy", "type", "addpattern", "copyclosure", "recursive", "cases")

# the 'for ... in ...' of a comprehension
comprehension_for_re = lazy_regex(r"(?:^|[^\w.])for\b[\s\S]*[^\w.]in\b", re.U)

# block keywords that always need a ':' on the same line
colon_block_keywords = ("if", "elif", "else", "for", "while", "with", "class", "try", "except", "finally")

# the 'for ... in ... if' of a comprehension, up to the end of its 'if' clause
comprehension_if_re = lazy_regex(r"(?:^|[^\w.])for\b[\s\S]*[^\w.]in\b[\s\S]*[^\w.]if\b(?![\s\S]*[^\w.](?:else|for)\b)", re.U)

# keywords that can never be names
hard_keywords = (
    "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del", "elif", "else", "except",
    "finally", "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass",
    "raise", "return", "try", "while", "with", "yield",
)
hard_keyword_at_end_re = lazy_regex(r"(?:^|[(,]|[^\w.])(" + "|".join(hard_keywords) + r")[ \t]*\Z", re.U)
hard_keyword_assign_re = lazy_regex(r"(" + "|".join(hard_keywords) + r")[ \t]*=(?!=)")
doubled_keyword_re = lazy_regex(r"(?<![\w.])(" + "|".join(k for k in hard_keywords if k != "not") + r")[ \t]+(\1)\b", re.U)
# a ':' typed twice, as in 'else: :' (which, in a slice, as in 'xs[: :2]', is fine)
doubled_colon_re = lazy_regex(r"(?<![:=<>!])(:)[ \t]+(:)(?![:=])")
# a name typed twice in a definition, as in 'class A A:' or 'def MyClass MyClass.method(self):'
doubled_def_name_re = lazy_regex(r"(?<![\w.])(?:def|class|data)[ \t]+([^\W\d]\w*)[ \t]+(\1)\b", re.U)
# any name typed twice (which is only an error where the parser stopped, since 'print print' is implicit application)
doubled_name_re = lazy_regex(r"(?<![\w.])([^\W\d]\w*)[ \t]+(\1)\b", re.U)
# operators that can't appear twice in a row (unlike '-' in '- -x', ':' in 'xs[: :2]', '->' in 'a -> -> b', or '.' in
#  the section '(obj . .)'), other than binary operators like '==', which get 'expected an expression between ...'
doubled_op_re = lazy_regex(r"(?<![-+*/%@&|^~<>=!.:$?\d])(\.\.\.|\*\*|\*|@|:=|\.)[ \t]+(\1)(?![-+*/%@&|^~<>=!.:$?\d)\]},])")

# keywords that can't start an expression (unlike not, lambda, await, and yield)
non_expr_keywords = tuple(k for k in hard_keywords if k not in ("not", "lambda", "await", "yield", "async"))
# keywords that start simple statements, which can't go inside expressions, as in 'x = y or return None'
simple_statement_keywords = ("return", "raise", "assert", "pass", "break", "continue", "del", "import", "global", "nonlocal")
# where an expression has to go, so that a statement there is inside an expression, as in 'f(x, return)' (but not after
#  '.', 'def', 'as', or 'import', where a keyword would be a name, as in 'x.return')
in_expression_re = lazy_regex(
    r"(?:[=(\[{,:<>+\-*/%@&|^~!$?]|(?<![\w.])(?:or|and|not|if|else|in|is|await))[ \t\x0c]*\Z",
    re.U,
)

# where a name (or an expression) has to go
name_position_re = lazy_regex(
    r"(?:[=(\[{,.:]|(?:^|[^\w])(?:import|def|class|as|global|nonlocal|del|return)|"
    + "|".join(re.escape(op) for op in operand_ops)
    + r")[ \t\x0c]*\Z",
    re.U,
)

# where a prefix operator (like not) can go
prefix_position_re = lazy_regex(r"(?:[=(\[{,:]|(?:^|[^\w])(?:if|elif|while|and|or|not|return|assert))[ \t\x0c]*\Z", re.U)

# the keywords that start blocks
block_keywords = (
    "if", "elif", "else", "while", "for", "def", "class", "with", "try", "except", "finally",
    "match", "case", "cases", "data", "where", "addpattern", "copyclosure", "recursive", "yield",
)
block_keyword_re = lazy_regex(r"(?:async[ \t]+)?(" + "|".join(block_keywords) + r")\b")

# block keywords that can start a line that doesn't end in ':' (e.g. data Point(x, y), case def f(0) = 1)
colonless_block_keywords = ("data", "match", "case", "yield", "addpattern", "copyclosure", "recursive")

# what each block that has to come right after another block needs to come after
follow_block_needs = {
    "else": "an 'if', 'for', 'while', 'try', or 'match' block",
    "elif": "an 'if' block",
    "except": "a 'try' block",
    "finally": "a 'try' block",
}
follow_block_re = lazy_regex(r"(" + "|".join(follow_block_needs) + r")\b")

# the first line of a definition that is a block, as in 'def g(y):', 'match def g(y):', 'async def g(y):', or 'class A:'
final_definition_re = lazy_regex(r"(?:(?:async|match|addpattern|copyclosure|recursive|yield|case)[ \t]+)*(def|data|class)[ \t]+([^\W\d]\w*)", re.U)

# the first line of a match expression (the processed '<lhs> = match <value>:', 'return match <value>:',
#  or 'def f(...) = match <value>:'), and where what it gives when no other case matches goes
match_expr_header_re = lazy_regex(r"(?:[^=!<>:]=|(?<![\w.])return)[ \t]*match\b.*:\Z", re.U)
# (the ':' of one, up to the first of its cases)
match_expr_cases_re = lazy_regex(r":(?:\s|#\d+" + unwrapper + "|" + openindent + r")*case\b", re.U)
match_expr_else_message = (
    "what a match expression gives when no other case matches goes inside its 'match' block, as a final"
    + " 'case _ = <result>' at the same indentation as its other 'case's"
)
# the '=' between the pattern (and guard) of a match expression's case and its result, as in 'case <pattern> = <result>',
#  in the top-level text after its 'case' (as group 1; not part of an operator like '==', nor the deprecated '=x'
#  equality pattern, which comes at the start of the pattern or after an operator)
case_equals_re = lazy_regex(r"(?<=[\w)\]}" + unwrapper + r"])[ \t]*(=)(?![=>])", re.U)

# the end of a line followed by a more indented line, as when an expression is meant to continue on the next line
continued_on_next_line_re = lazy_regex(r"[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*\n(?:[ \t]*\n)*" + openindent)

# operators that can't start an expression, so a line that starts with one is continuing the expression before it
continuation_ops = tuple(
    op for op in operand_ops
    if not op.endswith("=") and (("|" in op and op != "|") or ".." in op or op in ("??", "::"))
)
continuation_start_re = lazy_regex(
    r"(" + "|".join(re.escape(op) for op in continuation_ops) + r"|\.(?=[ \t]*[^\W\d])|(?:and|or)\b)",
    re.U,
)

continuation_end_re = lazy_regex(
    r"(?:^|[^\w.])(" + "|".join(re.escape(op) for op in continuation_ops) + r"|(?:and|or)\b)\Z",
    re.U,
)

# operators that can only go between two expressions (longest first), and where an expression has to start
binary_only_ops = tuple(sorted((
    "<", ">", "<=", ">=", "==", "!=", "/", "//", "%", "<<", ">>", "&", "|", "^",
) + continuation_ops, key=len, reverse=True))
binary_only_op_re = lazy_regex(r"(" + "|".join(re.escape(op) for op in binary_only_ops) + r")(?![=<>|*?.&^/%])|(\*\*?)(?=[ \t]*\d)")
# operators that have operator sections, as in '(x |> .)' and '(. |> f)' (longest first): all but lambdas, assignments,
#  '&:' and the unary '~'
section_ops = tuple(
    op for op in operand_ops
    if op not in ("->", "=>", ":=", "&:", "~", "=") and (not op.endswith("=") or op in ("<=", ">=", "==", "!="))
)
# something meant to be an operator section, up to an operator with nothing after it, as in '(x +' or '(x not in'
left_section_re = lazy_regex(
    r"\(([^()\n]*?[^\s(" + re.escape(op_chars) + r"])[ \t]*"
    + r"(" + "|".join(re.escape(op) for op in section_ops) + r"|(?<![\w.])(?:not[ \t]+in|is[ \t]+not|and|or|in|is))\Z",
    re.U,
)
# an operator that's a keyword or '@' right after a '(', as in '(in xs)', where the parser gets past the operator, since
#  '(in)' is an operator function
keyword_right_section_re = lazy_regex(r"\([ \t]*(not[ \t]+in|is[ \t]+not|in|is|@)[ \t]*\Z")
# a unary operator applied to an operator section's '.', as in '(not .' or '(- .'
unary_section_re = lazy_regex(r"\([ \t]*(not|[-~])[ \t]*\.\Z")
# what an operator section's '.' can be next to (other than the section's parentheses): an operator
section_dot_before_re = lazy_regex(r"(?:[-+*/%@&|^<>=!?:~]|(?:^|[^\w.])(?:and|or|in|is|not))\Z", re.U)
section_dot_after_re = lazy_regex(r"(?:[-+*/%@&|^<>=!?:~]|(?:and|or|in|is|not)\b)", re.U)
# what makes the contents of some parentheses more than operators and their operands: a ':' (other than in '::'), a
#  lambda's arrow, an unpacking, or a keyword (other than the operators that are keywords)
not_just_operators_re = lazy_regex(
    r"(?<!:):(?!:)|=>|->|^[ \t\x0c]*\*"
    + r"|(?:^|[^\w.])(?:lambda|for|if|else|await|yield|async|def|match|case|where|then|matches|while|with|del|assert"
    + r"|return|raise|import|from|as)(?!\w)",
    re.U,
)
# pipes and function composition, whose operands are whole functions (longest first)
pipe_or_compose_re = lazy_regex("|".join(re.escape(op) for op in continuation_ops if op not in ("??", "::")))

expression_start_re = lazy_regex(
    r"(?:[=(\[{,:]|=>|(?:^|[^\w])(?:if|elif|while|and|or|not|return|assert|in|else|yield|await|lambda[^:]*:))[ \t\x0c]*\Z"
    + "|(?:" + "|".join(re.escape(op) for op in operand_ops if op not in ("=", "~")) + r")[ \t\x0c]+\Z",
    re.U,
)

# what comes after 'def' in a function definition, up to its return type annotation: a name and parameters, as in
#  'def f(x)', or an operator function's operands, as in 'def -self' or 'def self @ (other: Vec)'
def_signature = (
    r"(?:[^\W\d][\w.]*[ \t]*(?:\[[^\]]*\])?[ \t]*\((?:[^()]|\([^()]*\))*\)"
    + r"|[-+~][ \t]*[^\W\d]\w*"
    + r"|[^\W\d]\w*[ \t]*[^\w\s()\[\]{}=:,'\"`$]+[ \t]*(?:[^\W\d]\w*|\((?:[^()]|\([^()]*\))*\)))"
)

# a function definition's header without its 'def', as in 'f(x):'
missing_def_re = lazy_regex(r"([^\W\d][\w.]*)(\[[^\]]*\])?\([^()]*\)[ \t]*(->[^:]*)?:\Z", re.U)

# an assignment function definition without 'def', as in 'f(x, /) = x' (see missing_assign_def_message)
missing_assign_def_re = lazy_regex(r"([^\W\d][\w.]*)(\[[^\]]*\])?\(((?:[^()]|\([^()]*\))*)\)[ \t]*(->[^=:]*)?(?:=(?![=>])|(:)(?!=))", re.U)

# a data type definition without 'data', as in 'Point(x: int, y: int)' or 'Point3(z: int) from Point'
missing_data_re = lazy_regex(
    r"([A-Z]\w*)(\[[^\]]*\])?\(((?:[^()]|\([^()]*\))*)\)[ \t]*(?:from[ \t]+[^\W\d][\w.]*[ \t]*)?\Z",
    re.U,
)

# the start of a named function definition (for 'def f(x) => ...')
named_funcdef_start_re = lazy_regex(
    r"(?:async[ \t]+)?(?:(?:match|addpattern|case|copyclosure|recursive)[ \t]+)*def[ \t]+([^\W\d]\w*)[ \t]*\(",
    re.U,
)

# what comes after a function definition's parameters when it uses '=>' instead of '=' (with an optional return type)
arrow_after_params_re = lazy_regex(r"[ \t\x0c]*(?:->[^=]*)?=>")

# binary operators that can come after the '.' of an operator implicit partial (as in .+1)
section_op_re = r"(?:\*\*|//|<<|>>|<=|>=|==|!=|[-+*/%@&|^<>]|`|(?:and|or|in|is|not)\b)"
# an operator implicit partial, where an expression can start
section_start_re = lazy_regex(
    r"(?:^|[=(\[{,:]|(?:^|[^\w])(?:return|yield|in|else|if))[ \t\x0c]*(\.)[ \t\x0c]*" + section_op_re,
    re.U,
)
max_quoted_section_len = 20
# an operator section with both of its operands left out, as in '(.+.)' or '(. * .)', meant as an operator function
both_operands_section_re = lazy_regex(
    r"(\([ \t]*\.[ \t]*(\*\*|//|<<|>>|<=|>=|==|!=|[-+*/%@&|^<>]|(?:and|or|in|is[ \t]+not|is|not[ \t]+in)\b)[ \t]*\.[ \t]*\))"
)

name_or_close_re = r"([^\W\d]\w*|[)\]])"
implicit_string_arg_re = lazy_regex(name_or_close_re + r"[ \t]+\Z", re.U)

# two strings next to each other, with their prefixes (like the 'b' of a bytes literal)
adjacent_strs_re = lazy_regex(
    r"(?<!\w)([A-Za-z]{0,3})" + strwrapper + r"\d+" + unwrapper
    + r"(?=(?:[ \t\x0c]|#\d+" + unwrapper + r")*([A-Za-z]{0,3})" + strwrapper + ")",
    re.U,
)
incdec_re = lazy_regex(name_or_close_re + r"[ \t]*(\+\+|--)\Z", re.U)
# a C-style conditional expression, like 'cond ? a : b': something that can end an expression, then a '?' that isn't
#  part of a None-aware operator ('?.', '?[', '?(', '??') or the end of an optional type ('int?)', 'int? =', 'int?:'),
#  then something other than a comment, then a ':' on the same line (lines joined inside brackets are separated by
#  form feeds), where the '?' isn't part of a None-aware pipe or composition operator either ('|?>', '..?>', '<*?|')
c_conditional_re = lazy_regex(r"[^\s(\[{,=?:.|<*][ \t]*\?[ \t]*[^\s?.\[(=)\]},:#>|*][^\n\x0c]*:(?!=)")
c_conditional_message = "use 'a if cond else b' instead of 'cond ? a : b'"
# the Elvis operator, as in 'x ?: default', from languages like Kotlin and Groovy
elvis_message = "use '??' instead of '?:' (as in 'x ?? default', which is 'default' when 'x' is None, or 'x or default' for when 'x' is falsy)"
first_word_re = lazy_regex(r"([^\W\d]\w*)[ \t]+[^\s=]", re.U)

# statement keywords from other languages, what to use instead, and what the rest of the line has to look like
#  for it to be that statement (rather than, say, a call of a function with that name)
other_language_func_def_re = lazy_regex(r"[ \t]+[^\W\d]\w*[ \t]*[(<]", re.U)
other_language_block_re = lazy_regex(r"[^\n\x0c]*[:{][ \t]*(?:\x0c|\Z)")
other_language_statement_keywords = {
    "function": ("def", other_language_func_def_re),
    "func": ("def", other_language_func_def_re),
    "fn": ("def", other_language_func_def_re),
    "fun": ("def", other_language_func_def_re),
    "catch": ("except", other_language_block_re),
    "switch": ("match", other_language_block_re),
    "elsif": ("elif", other_language_block_re),
    "elseif": ("elif", other_language_block_re),
    "foreach": ("for", other_language_block_re),
    "throw": ("raise", lazy_regex(r"[ \t]+[^\W\d]", re.U)),
}
# variable declarations from other languages, like 'let x = 1'
declaration_re = lazy_regex(r"(let|var|val|const)[ \t]+(?:mut[ \t]+)?([^\W\d]\w*)[ \t]*(?::[^=\n]*)?=(?!=)", re.U)
# typed variable declarations from other languages, like 'int x = 1', with the Python type to annotate with instead
#  (or None if there isn't one, as for C++'s 'auto')
c_declaration_types = {
    "int": "int", "long": "int", "short": "int", "float": "float", "double": "float", "char": "str", "string": "str",
    "String": "str", "str": "str", "bool": "bool", "boolean": "bool", "auto": None,
}
c_declaration_re = lazy_regex(r"(" + "|".join(c_declaration_types) + r")[ \t]+([^\W\d]\w*)[ \t]*=(?!=)", re.U)
# negated conditions from other languages, like Ruby's 'unless x:', with what to use instead
negated_block_keywords = {"unless": "if", "until": "while"}
negated_block_re = lazy_regex(r"(" + "|".join(negated_block_keywords) + r")[ \t]+([^\n]*?)[ \t]*:\Z", re.U)
# printing functions from other languages (or the names that start them, as in 'console.log')
other_language_prints = {
    "console": r"console\.(?:log|error|warn|info)",
    "System": r"System\.(?:out|err)\.print(?:ln)?",
    "println": "println",
    "puts": "puts",
    "echo": "echo",
}
# JavaScript's 'import x from y'
import_from_re = lazy_regex(r"import[ \t]+([^\n]+?)[ \t]+from[ \t]+([\w.]+)[ \t]*\Z", re.U)
# the names an 'import' or 'from ... import' imports
import_names_re = lazy_regex(r"(?:lazy[ \t]+)?(?:from[ \t]+\.*[\w.]*[ \t]+)?import[ \t]+", re.U)
# C's 'for (init; cond; step)' (or without the parentheses, as in Go)
c_for_re = lazy_regex(r"for[ \t]*(?:\([^;\n]*|[^;:\n]*);[^;\n]*;")
# a block keyword's line that ends with '{' rather than ':' (where the newlines in brackets are form feeds)
brace_block_re = lazy_regex(r"(?:if|elif|else|for|while|with|try|except|finally|def|class|match|case)\b[^\n\x0c]*\{[ \t]*(?:\x0c|\Z)")
# a block in '{...}' on one line, as in 'def f(x) { return x }' or 'else { y }' (but not a set or dict, as in
#  'for x in {1, 2}')
one_line_brace_block_re = lazy_regex(
    r"(?:(?:if|elif|for|while|with|except|def|class|match|case)\b[^\n\x0c{:]*?(?:[)\]" + unwrapper + r"]|(?<![\w.])(?!(?:in|is|if|else|and|or|not)\b)\w+)|(?:else|try|finally)\b)"
    + r"([ \t]*\{[ \t]*)([^\n\x0c]*?)[ \t;]*\}\Z",
    re.U,
)
# a one-line block followed by its 'elif', 'else', 'except', or 'finally' on the same line, as in 'if x: a else: b'
same_line_continuation_re = lazy_regex(
    r"(?:if|elif|else|for|while|try|except|finally)\b[^\n]*:[ \t]*[^\s#][^\n]*?[^\w.](elif\b|else(?=[ \t]*:)|except\b|finally(?=[ \t]*:))",
    re.U,
)

# a lambda parameter that a normal lambda can have (a name with an optional default, *args, **kwargs, *, or /)
lambda_param_re = lazy_regex(r"[ \t\x0c]*(?:(?:\*\*?)?[^\W\d]\w*(?:[ \t\x0c]*=(?!=).*)?|\*|/)?[ \t\x0c]*\Z", re.U | re.S)
annotated_param_re = lazy_regex(r"[ \t\x0c]*(?:\*\*?)?[^\W\d]\w*[ \t\x0c]*:(?!=)", re.U)
max_quoted_params_len = 40

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def strip_line(line):
    """Strip indentation markers and leading whitespace from a processed line."""
    return line.lstrip(indent_chars + " \t")


def strip_comment(line):
    """Strip a trailing comment hold and whitespace from a processed line."""
    return comment_hold_re.sub("", line).rstrip()


def line_bounds(original, loc):
    """Get the start and end indices of the line containing loc."""
    start = original.rfind("\n", 0, loc) + 1
    end = original.find("\n", loc)
    if end == -1:
        end = len(original)
    return start, end


def indentation_of(line):
    """Get the width of a processed line's indentation."""
    line = line.lstrip(indent_chars)
    return len(line) - len(line.lstrip(" \t"))


def previous_lines(original, loc):
    """Yield (start index, line) for each non-blank line before the line containing loc, last first."""
    start, _ = line_bounds(original, loc)
    while start > 0:
        prev_start = original.rfind("\n", 0, start - 1) + 1
        line = original[prev_start:start - 1]
        if strip_comment(strip_line(line)):
            yield prev_start, line
        start = prev_start


def enclosing_header(original, loc):
    """Get (start index, line) for the line whose block the line containing loc is in, or None."""
    line_start, line_end = line_bounds(original, loc)
    indent_width = indentation_of(original[line_start:line_end])
    # (a line with no indentation isn't in any block, which this would otherwise only find out by going through every
    #  line before it)
    if not indent_width:
        return None
    for start, line in previous_lines(original, loc):
        if indentation_of(line) < indent_width:
            return start, line
    return None


# the header of a data type, as in 'data Point(x: int, y: int):', with the data type's name
data_header_re = lazy_regex(r"(?:match[ \t]+)?data[ \t]+([^\W\d]\w*)[ \t]*(?:\[[^\]]*\][ \t]*)?\(", re.U)
# the header of a method, as in 'def norm(self) =', with its first parameter
method_header_re = lazy_regex(
    r"(?:(?:async|match|addpattern|copyclosure|recursive|yield|case)[ \t]+)*def[ \t]+[^\W\d]\w*[ \t]*(?:\[[^\]]*\][ \t]*)?\([ \t\x0c]*([^\W\d]\w*)",
    re.U,
)


def method_params_close(stripped, method_match):
    """Get the index of the ')' that closes the parameters of the method header stripped, matched by method_header_re,
    or None."""
    # (the '(' right before the first parameter, which can have whitespace after it, as in 'def f( self)')
    return closing_bracket(stripped, stripped.rindex("(", 0, method_match.start(1)) + 1, len(stripped))


def data_field_method(original, loc, name):
    """If loc is in the body of a method of a data type that has a field named name, as in the 'x' of
    'def norm(self) = (x**2 + y**2)**0.5' in a 'data Point(x, y):', get (the data type's name, the method's
    first parameter), or else None."""
    self_name = None
    line_start, line_end = line_bounds(original, loc)
    header = (line_start, original[line_start:line_end])
    while header is not None:
        header_start, header_line = header
        stripped = strip_comment(strip_line(header_line))
        stripped_start = header_start + len(header_line) - len(header_line.lstrip(indent_chars + " \t"))
        method_match = method_header_re.match(stripped)
        data_match = data_header_re.match(stripped)
        if method_match:
            if self_name is not None:
                # (a method of a class inside a method)
                return None
            params_close = method_params_close(stripped, method_match)
            # (not in the method's own parameters, as in 'def f(self, n=x)')
            if params_close is None or stripped_start + params_close > loc:
                return None
            decorator_line = next(previous_lines(original, header_start), (None, ""))[1]
            if re.match(r"@(?:staticmethod|classmethod)\b", strip_line(decorator_line)):
                return None
            self_name = method_match.group(1)
        elif data_match:
            if self_name is None:
                return None
            open_index = data_match.end() - 1
            close_index = closing_bracket(stripped, open_index + 1, len(stripped))
            if close_index is None:
                return None
            field_names = []
            for field in split_top_level(stripped[open_index + 1:close_index], ","):
                field_match = re.match(r"[ \t\x0c]*\*{0,2}([^\W\d]\w*)[ \t\x0c]*(?::|=|\Z)", field, re.U)
                if field_match:
                    field_names.append(field_match.group(1))
            return (data_match.group(1), self_name) if name in field_names else None
        elif re.match(r"class\b", stripped) or (self_name is not None and header_start != line_start and block_keyword_of(header_line) == "def"):
            return None
        header = enclosing_header(original, header_start)
    return None


def enclosing_method_self(original, loc):
    """If loc is in the body of a method of a class or data type, as in the 'this' of 'def area(self) = this.w * this.h',
    get the method's first parameter, or else None."""
    self_name = None
    line_start, line_end = line_bounds(original, loc)
    header = (line_start, original[line_start:line_end])
    while header is not None:
        header_start, header_line = header
        stripped = strip_comment(strip_line(header_line))
        if self_name is not None:
            return self_name if re.match(r"(?:class|(?:match[ \t]+)?data)\b", stripped) else None
        method_match = method_header_re.match(stripped)
        if method_match:
            stripped_start = header_start + len(header_line) - len(header_line.lstrip(indent_chars + " \t"))
            params_close = method_params_close(stripped, method_match)
            # (not in the method's own parameters, as in 'def f(self, n=this)')
            if params_close is None or stripped_start + params_close > loc:
                return None
            decorator_line = next(previous_lines(original, header_start), (None, ""))[1]
            if re.match(r"@(?:staticmethod|classmethod)\b", strip_line(decorator_line)):
                return None
            self_name = method_match.group(1)
        elif header_start != line_start and block_keyword_of(header_line) in ("class", "data"):
            return None
        header = enclosing_header(original, header_start)
    return None


# builtin classes whose class patterns match the whole object with one positional argument, as in 'int(n)'
self_matching_classes = ("bool", "bytearray", "bytes", "dict", "float", "frozenset", "int", "list", "set", "str", "tuple")


def class_instance_pattern(cls, name):
    """A pattern that matches an instance of the class cls and calls it name, as in 'int(n)' or 'Point() as p'."""
    return cls + "(" + name + ")" if cls in self_matching_classes else cls + "() as " + name


def placeholder_lambda_arg(original, loc):
    """If the '_' at loc is in an argument of a partial application that uses it in an expression, as in Scala's
    'map$(_ * 2)', where an implicit lambda ('=> _ * 2') was likely meant, get that argument, or else None."""
    if not original.startswith("_", loc) or re.match(r"\w", original[loc + 1:loc + 2]):
        return None
    # (brackets don't span lines, since newlines in them are form feeds, so only look at this line, which keeps this
    #  fast enough to run for every '_')
    line_start, line_end = line_bounds(original, loc)
    open_index = unclosed_bracket(original[line_start:loc], loc - line_start)
    if open_index is None:
        return None
    open_index += line_start
    if original[open_index] != "(" or not original[:open_index].endswith("$"):
        return None
    close_index = closing_bracket(original, loc, line_end)
    if close_index is None:
        return None
    top_args = top_level_text(original[open_index + 1:close_index])
    arg_start = top_args.rfind(",", 0, loc - open_index - 1) + 1
    arg_end = top_args.find(",", loc - open_index - 1)
    arg = original[open_index + 1 + arg_start:open_index + 1 + (arg_end if arg_end >= 0 else len(top_args))].strip(" \t\x0c")
    # (only an expression that uses '_', not just '_' or a lambda)
    if arg == "_" or re.search(r"=>|->|(?<![\w.])lambda(?!\w)|[\x0c" + strwrapper + unwrapper + "]", arg) or re.match(r"[^\W\d]\w*[ \t]*=(?!=)", arg, re.U):
        return None
    return arg


def semicolon_ended_lambda(original, loc, name):
    """If loc is just after a ';' that ends a lambda with a parameter named name, as in the last 'x' of
    'f = x => print(x); x', get the lambda's parameters and its '=>' (as in 'x =>'), or else None."""
    line_start = line_bounds(original, loc)[0]
    top_before = top_level_text(original[line_start:loc])
    semicolon_index = top_before.rfind(";")
    if semicolon_index < 0:
        return None
    statement_start = top_before.rfind(";", 0, semicolon_index) + 1
    statement = original[line_start + statement_start:line_start + semicolon_index]
    for lambda_match in re.finditer(r"(\([^()]*\)|(?<![\w.])[^\W\d]\w*)[ \t]*=>", statement, re.U):
        # (not a statement lambda, which goes on past the ';', or a lambda in brackets that close before the ';')
        if re.search(r"(?<![\w.])def[ \t]*\Z", statement[:lambda_match.start()]) or closing_bracket(statement, lambda_match.end(), len(statement)) is not None:
            continue
        params = lambda_match.group(1)
        param_names = []
        for param in split_top_level(params[1:-1], ",") if params.startswith("(") else [params]:
            param_match = re.match(r"[ \t\x0c]*\*{0,2}([^\W\d]\w*)", param, re.U)
            if param_match:
                param_names.append(param_match.group(1))
        if name in param_names:
            return lambda_match.group(0)
    return None


def is_case_data_variant(original, open_index):
    """Whether the '(' at open_index starts the fields of a variant of a 'case data' (as in 'case Circle(r: float)')."""
    if not re.search(r"(?:^|[\n" + indent_chars + r"])[ \t]*case[ \t]+[^\W\d]\w*[ \t]*\Z", original[:open_index], re.U):
        return False
    header = enclosing_header(original, open_index)
    return header is not None and re.match(r"case[ \t]+data\b", strip_line(header[1])) is not None


def is_param_list(original, open_index):
    """Whether the bracket at open_index starts the parameters of a function (including the 'type(...)' signatures of
    a 'case def') or the fields of a data type (including the variants of a 'case data')."""
    if open_index is None or original[open_index] != "(":
        return False
    if def_header_re.search(original[:open_index]) or is_case_data_variant(original, open_index):
        return True
    if re.search(r"(?:^|[\n" + indent_chars + r"])[ \t]*type[ \t]*\Z", original[:open_index]):
        header = enclosing_header(original, open_index)
        return header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive)[ \t]+)*case[ \t]+def\b", strip_line(header[1])) is not None
    return False


def is_match_header(line):
    """Whether a processed line starts a Python-style 'match value:' block (of 'case' blocks)."""
    stripped = strip_comment(strip_line(line))
    return (
        block_keyword_of(line) == "match"
        and stripped.endswith(":")
        # (not 'match def f(...):' or Coconut's 'match pattern in value:', whose blocks are normal blocks)
        and not re.match(r"match[ \t]+(?:def|addpattern|yield|copyclosure|recursive|data|class|async)\b", stripped)
        and not re.search(r"[^\w.]in\b", top_level_text(stripped), re.U)
    )


def in_assign_def_block(original, header):
    """Whether header, the (start index, line) of a processed line, is in the block of an assignment function (or of a
    'case def' case with an '=' or a case of a match expression), whose last statement can be a match expression."""
    outer_header = enclosing_header(original, header[0])
    if outer_header is None:
        return False
    outer_code = strip_comment(strip_line(outer_header[1]))
    return bool(
        assign_def_header_re.match(outer_code)
        or re.match(r"case[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*=\Z", outer_code) and in_case_def(original, outer_header[0])
        or re.match(r"case\b.*[=:]\Z", outer_code) and in_match_expr(original, outer_header[0])
    )


def lines_after_block(original, header):
    """Get (start index, line) for each line with code after the block of header, the (start index, line) of a processed
    line, starting with the first line after it that's no more indented than header."""
    header_indent = indentation_of(header[1])
    start = line_bounds(original, header[0])[1] + 1
    in_block = True
    while start <= len(original):
        end = original.find("\n", start)
        if end == -1:
            end = len(original)
        line = original[start:end]
        if strip_comment(strip_line(line)) and (not in_block or indentation_of(line) <= header_indent):
            in_block = False
            yield start, line
        start = end + 1


# a 'where:' on a line of its own (rather than after the statement whose names its block defines)
where_line_re = lazy_regex(r"where[ \t]*:\Z")


def is_last_in_block(original, header):
    """Whether the block of header, the (start index, line) of a processed line, is the last thing in the block that header is
    in, other than a 'where:' for it."""
    header_indent = indentation_of(header[1])
    for i, (_, line) in enumerate(lines_after_block(original, header)):
        if indentation_of(line) < header_indent:
            return True
        if i == 0 and not where_line_re.match(strip_comment(strip_line(line))) or i > 0 and indentation_of(line) == header_indent:
            return False
    return True


def in_match_expr(original, loc):
    """Whether the line containing loc is in the block of a match expression: a 'match <value>:' block whose value is
    assigned or returned (as in '<lhs> = match <value>:') or is the result of a case of another match expression, or one
    that's the last thing in the block of an assignment function (or of a case with an '=')."""
    header = enclosing_header(original, loc)
    if header is None:
        return False
    if match_expr_header_re.search(strip_comment(strip_line(header[1]))):
        return True
    return is_match_header(header[1]) and in_assign_def_block(original, header) and is_last_in_block(original, header)


def misplaced_match_expr_else(original, loc):
    """For the line containing loc in the block of a 'match <value>:' block, get where the 'else' lined up with that
    'match' starts if it would be the match expression at the end of an assignment function (or of a 'case def' case
    with an '=') but for that 'else' (whose block is last instead), or None."""
    header = enclosing_header(original, loc)
    if header is None or not is_match_header(header[1]) or not in_assign_def_block(original, header):
        return None
    header_indent = indentation_of(header[1])
    else_loc = None
    for start, line in lines_after_block(original, header):
        if else_loc is None:
            if indentation_of(line) != header_indent or not re.match(r"else\b", strip_line(line)):
                return None
            else_loc = start + len(line) - len(strip_line(line))
        elif indentation_of(line) <= header_indent:
            return else_loc if indentation_of(line) < header_indent else None
    return else_loc


def misplaced_where_message(original, loc):
    """Get (message, where it points) if the line containing loc is a 'where:' on a line of its own that doesn't come right after
    a match expression or doesn't have a block after it, or loc is at a 'where:' after the result of a case of one, or None."""
    line_start, line_end = line_bounds(original, loc)
    line = original[line_start:line_end]
    match_expr_msg = "the 'where:' of a match expression goes after its 'match' block, at the same indentation as the line with its 'match'"
    if not where_line_re.match(strip_comment(strip_line(line))):
        where_match = re.compile(r"[ \t]*(where)[ \t]*:").match(original, loc)
        if where_match and block_keyword_of(line) == "case" and in_match_expr(original, loc):
            return (match_expr_msg, where_match.start(1))
        return None
    where_start = line_start + len(line) - len(strip_line(line))
    if not continued_on_next_line_re.match(original[line_start + len(strip_comment(line)):]):
        return ("expected an indented block after 'where:'", where_start)
    # one that's lined up with the cases of a match expression, or with an assignment function whose block ends with one
    for_match = in_match_expr(original, loc)
    if not for_match:
        indent = indentation_of(line)
        # the statement before it, and the last one in that statement's block, if any
        prev = last_in_prev = None
        for prev in previous_lines(original, loc):
            prev_indent = indentation_of(prev[1])
            if prev_indent <= indent:
                break
            if last_in_prev is None or prev_indent < indentation_of(last_in_prev[1]):
                last_in_prev = prev
        for_match = (
            last_in_prev is not None and is_match_header(last_in_prev[1])
            and indentation_of(prev[1]) == indent and assign_def_header_re.match(strip_comment(strip_line(prev[1])))
        )
    return (
        match_expr_msg
        if for_match else
        "'where:' goes at the end of the line with the statement it's for, as in 'x = y where:' (only that of a match expression"
        + " goes on a line of its own, right after its 'match' block)",
        where_start,
    )


def match_expr_missing_colon_message(original, loc):
    """Get what missing_end_colon_message gives if the line containing loc is the first line of a match expression but for the
    ':' at its end, as in 'x = match y' followed by its cases, or None."""
    line_start, line_end = line_bounds(original, loc)
    code = strip_comment(original[line_start:line_end])
    if code.endswith(":") or not match_expr_header_re.search(top_level_text(code) + ":") or not match_expr_cases_re.match(":" + original[line_start + len(code):]):
        return None
    return missing_end_colon_message(code, line_start + len(code))


# what a pattern can have at its top level (see top_level_text) but the left-hand side of an ordinary assignment can't
only_in_pattern_re = lazy_regex(r"match\b|.*(?:[^\w\s.,*()\[\]]|(?<![\w.])(?:\d|(?:and|or|as|is|in)\b)|\w[ \t]*\([^()]*\)[ \t]*(?:,|\Z))", re.U)


def misplaced_match_expr_message(original, loc):
    """Get (message, where it points) if loc is in the 'match <value>:' of a match expression that's somewhere that one can't go,
    such as in another expression, as in 'f(match x:' or 'y = 1 + match x:' followed by its cases, or None."""
    line_start = line_bounds(original, loc)[0]
    for match_match in re.finditer(r"(?<![\w.])match\b", original[line_start:loc], re.U):
        match_start = line_start + match_match.start()
        colon_index = line_start + match_match.end()
        depth = 0
        while colon_index < len(original) and (depth or original[colon_index] not in ":)]}\n"):
            depth += (original[colon_index] in "([{") - (original[colon_index] in ")]}")
            colon_index += 1
        if colon_index + 1 < loc or not match_expr_cases_re.match(original[colon_index:]):
            continue
        before = strip_line(original[line_start:match_start]).rstrip(" \t\x0c")
        if unclosed_bracket(original, match_start) is None:
            # (a match statement, or the whole value of a return, of an assignment, or of an assignment function or a case)
            before = before[top_level_text(before).rfind(";") + 1:].lstrip(" \t\x0c")
            targets = top_level_text(before[:-1])
            if (
                before in ("", "return")
                or ":" in targets and block_keyword_of(before) is not None
                or plain_assign_eq_re.search(before + " ", len(before) - 1) and not plain_assign_eq_re.search(targets) and ":" not in targets
            ):
                if before.endswith("=") and block_keyword_of(before) is None and only_in_pattern_re.match(targets):
                    return ("a match expression can't be assigned to a pattern, so assign it to a variable first", match_start)
                continue
        return (
            "a match expression has to be the whole value of an assignment (as in 'x = match ...:'), 'return', assignment"
            + " function, or match expression case, so to use its value here, assign it to a variable first",
            match_start,
        )
    return None


def case_equals_index(code):
    """Get the index in code, a stripped processed line starting with 'case', of the '=' between the pattern (and guard)
    of its case and its result, as in 'case <pattern> = <result>', or None."""
    case_match = re.match(r"case\b", code)
    if not case_match:
        return None
    equals_match = case_equals_re.search(top_level_text(code[case_match.end():]))
    return case_match.end() + equals_match.start(1) if equals_match else None


def missing_end_colon_message(code, code_end, sep=":"):
    """Get the message for a block's first line, whose code ends at code_end, missing the ':' at its end (or sep, as in
    the '=' of a match expression's case), pointing at its last character, with a suggestion to add it after its last
    name, number, or closing bracket."""
    token_match = re.search(r"(?:[^\W\d]\w*|\d[\w.]*|[)\]}])\Z", code.rstrip(" \t"), re.U)
    message = "expected '" + sep + "'"
    if token_match is None:
        return (message, code_end - 1)
    return (message, code_end - 1, (token_match.group(0), token_match.group(0) + (" " if sep == "=" else "") + sep))


# a split pattern with a name on both sides, as in 'x :: rest' or 'h + t' (where one side has to be a sequence pattern in
#  brackets), after the start of a pattern, a '(' or '[', or a ','
bare_split_re = lazy_regex(
    r"(?:^|(?<=[(\[,])|(?<=[(\[,][ \t]))[ \t]*([^\W\d]\w*)([ \t]*(::|\+)[ \t]*)([^\W\d]\w*)(?![\w.(\[{])",
    re.U,
)


def bare_split_message(text, start, end, loc):
    """Get (message, loc, suggestion) for a split pattern in text[start:end] with a name on both sides that ends at or
    before loc, as in 'case x :: rest:' or 'def f(h + t)', or None."""
    for split_match in bare_split_re.finditer(text[start:end]):
        if start + split_match.end() > loc or split_match.group(1) in reserved_vars or split_match.group(4) in reserved_vars:
            continue
        name, op_text, rest = split_match.group(1), split_match.group(2), split_match.group(4)
        return (
            "the patterns on both sides of '" + split_match.group(3) + "' are names, but one of them has to be a sequence"
            + " pattern in brackets (to match the first item, use '[" + name + "]" + op_text + rest + "')",
            start + split_match.start(1),
            (name + op_text + rest, "[" + name + "]" + op_text + rest),
        )
    return None


# the '=' of an assignment (not '==', '!=', '<=', '>=', ':=', '=>', or an augmented assignment like '+=' or '|>=')
plain_assign_eq_re = lazy_regex(r"(?<![=!<>:+\-*/%@&|^~.?])=(?![=>])")

# the start of a statement that a chained assignment can't be (a pattern can start with 'match')
non_assign_stmt_re = lazy_regex(
    r"(?:def|lambda|if|elif|else|while|for|with|return|yield|assert|async|class|data|del|global|nonlocal|import|from"
    + r"|raise|print|case|where|then|operator|type)\b",
)

# something only a pattern can be, as opposed to an expression that was meant to be compared, as in 'x = y + 1 = 2':
# a sequence or string pattern joined with '+' or '::', a dict pattern, a class or data pattern, a literal in a sequence
# pattern, or an 'as'/'is'/'of' pattern
looks_like_pattern_re = lazy_regex(
    r"[\])" + unwrapper + r"][ \t]*\+|\+[ \t]*[\[(" + strwrapper + r"]|::|\{|\w\(|[\[(,][ \t]*(?:-?\d|[A-Za-z]{0,3}" + strwrapper + r")"
    + r"|\b(?:as|is|of)\b",
)


def chained_pattern_assignment_message(original, line_text_start, endpoint):
    """Get (message, loc, suggestion) for a chained assignment to a pattern that the parser stopped at one of the '='s
    of, as in 'x = [a] + rest = xs' (where only Python's assignment targets can be chained, but an 'and' pattern can both
    bind a name and destructure, as in 'x and [a] + rest = xs'), or None."""
    # (the parser stops at the last '=' when the pattern comes last, as in 'x = [a] + rest = xs', but at the second one
    #  when it comes first, as in '[a] + rest = x = xs', so the whole statement has to be looked at)
    line_text = original[line_text_start:line_bounds(original, endpoint)[1]]
    comment_loc = top_level_text(line_text).find("#")
    if comment_loc != -1:
        line_text = line_text[:comment_loc]
    eq_locs = [eq_match.start() for eq_match in plain_assign_eq_re.finditer(top_level_text(line_text))]
    if len(eq_locs) < 2 or not line_text[eq_locs[-1] + 1:].strip():
        return None
    text = line_text[:eq_locs[-1]].rstrip(" \t\x0c")
    targets = [text[start:stop].strip() for start, stop in zip([0] + [loc + 1 for loc in eq_locs[:-1]], eq_locs[:-1] + [len(text)])]
    # in a pattern, only a name binds (an attribute or index like 'a.b' would be compared to the value instead)
    pattern_targets = [target for target in targets if looks_like_pattern_re.search(target)]
    if (
        not all(targets) or non_assign_stmt_re.match(targets[0]) or not pattern_targets
        or not all(target in pattern_targets or re.match(r"[^\W\d]\w*\Z", target, re.U) for target in targets)
    ):
        return None
    and_pattern = " and ".join(targets)
    if strwrapper in text or unwrapper in text:
        shown, suggestion = "x and [a] + rest", None
    else:
        shown, suggestion = and_pattern, (text, and_pattern)
    return (
        "only names, attributes, indexes, and tuples or lists of them can be chained in an assignment (to bind a name and"
        + " destructure with a pattern at once, use an 'and' pattern, as in '" + shown + " = ...')",
        line_text_start,
        suggestion,
    )


# a class pattern followed by a name, as in 'int() n' (which is missing its 'as'), at the start of a pattern, after a '('
#  or '[', or after a ','
class_pattern_name_re = lazy_regex(
    r"(?:(?:^|[^\w.])(?:case|match)[ \t]|[(\[,]|^)[ \t]*([^\W\d][\w.]*\((?:[^()]|\([^()]*\))*\))([ \t]+)([^\W\d]\w*)(?![\w.(\[{])",
    re.U,
)


def missing_pattern_as_message(text, start, end, name_loc=None):
    """Get (message, loc, suggestion) for a class pattern followed by a name with no 'as' between them in text[start:end],
    as in 'case int() n:', or None. If name_loc is given, the name has to start there."""
    for name_match in class_pattern_name_re.finditer(text[start:end]):
        name = name_match.group(3)
        if name in hard_keywords or name_loc is not None and start + name_match.start(3) != name_loc:
            continue
        class_name = name_match.group(1)[:name_match.group(1).index("(")]
        class_pattern = class_name + ("()" if name_match.group(1).endswith("()") else "(...)")
        return (
            "expected 'as' between '" + class_pattern + "' and '" + name + "' (to give what '" + class_pattern
            + "' matches the name '" + name + "', use '" + class_pattern + " as " + name + "')",
            start + name_match.start(2),
            (")" + name_match.group(2) + name, ") as " + name),
        )
    return None


def comprehension_pattern_message(original, start, end):
    """Get (message, loc) for a comprehension in the patterns in original[start:end], as in 'case [x for x in xs]:', or None."""
    for for_match in re.finditer(r"(?<![\w.])for(?![\w.])", original[start:end], re.U):
        open_index = unclosed_bracket(original, start + for_match.start())
        if open_index is None or open_index < start:
            continue
        # (not in an expression in a pattern, as in 'case f([x for x in xs]) -> y:' or 'case ==[x for x in xs]:')
        close_index = closing_bracket(original, open_index + 1, end)
        if close_index is None or "->" in original[close_index:end] or not re.search(r"(?:^|[(\[{,|]|[^\w.](?:and|or|match|case))[ \t\x0c]*\Z", original[start:open_index], re.U):
            continue
        return "a comprehension can't be used as a pattern", open_index
    return None


def in_pattern_or_params(original, loc):
    """Whether loc in the processed source original looks like it's in a pattern of a case or match line or in
    the parameters of a function or data type (which can be patterns)."""
    if in_pattern(original, loc):
        return True
    open_index = unclosed_bracket(original, loc)
    while open_index is not None:
        if is_param_list(original, open_index):
            return True
        open_index = unclosed_bracket(original, open_index)
    return False


# Haskell's 'case x of' and OCaml's 'match x with'
other_language_match_re = lazy_regex(r"(case[ \t]+(.+?)[ \t]+of|match[ \t]+(.+?)[ \t]+with)[ \t]*:?\Z", re.U)
# OCaml's 'fun x -> x' and SML's 'fn x => x'
other_language_lambda_re = lazy_regex(r"(?:^|[^\w.])((?:fun|fn)[ \t]+((?:[^\W\d]\w*[ \t]+)*[^\W\d]\w*)[ \t]*(?:->|=>))", re.U)


def python2_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for Python 2 syntax that Python 3 removed at endpoint, like
    'lambda (x, y): x + y' or the 'ur' prefix of 'ur"..."', or None."""
    before, after = original[:endpoint], original[endpoint:]
    # a string prefix with 'u' and other letters, as in 'ur"..."' (which parses as the name 'u' next to 'r"..."')
    prefix_before = re.search(r"(?<![\w.])([A-Za-z]+)\Z", before)
    prefix_after = re.match(r"([A-Za-z]*)" + strwrapper, after)
    if prefix_before and prefix_after:
        prefix = prefix_before.group(1) + prefix_after.group(1)
        if len(prefix) > 1 and "u" in prefix.lower():
            new_prefix = prefix.replace("u", "").replace("U", "")
            return (
                "'u' can't be combined with other string prefixes (use '" + new_prefix + "' instead of '" + prefix + "')",
                endpoint - len(prefix_before.group(1)),
                (prefix, new_prefix),
            )
    # Python 2's tuple parameters in a lambda, as in 'lambda (x, y): x + y'
    lambda_match = re.search(r"(?:^|[^\w.])(lambda[ \t\x0c]+)((?:[^\W\d]\w*[ \t\x0c]*,[ \t\x0c]*)*)\Z", before, re.U)
    if lambda_match and after.startswith("("):
        depth = 0
        close_index = None
        for i, c in enumerate(after):
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
                if depth == 0:
                    close_index = i
                    break
            elif c == "\n":
                break
        colon_match = None
        if close_index is not None:
            colon_match = re.match(r"((?:[ \t\x0c]*,[ \t\x0c]*[^\W\d]\w*)*)[ \t\x0c]*:(?!=)", after[close_index + 1:], re.U)
        single_param_match = re.match(r"\([ \t\x0c]*([^\W\d]\w*)[ \t\x0c]*\)\Z", after[:close_index + 1], re.U) if colon_match else None
        if single_param_match:
            return (
                "lambda parameters can't be in parentheses (use 'lambda " + single_param_match.group(1) + ": ...')",
                endpoint,
                (single_param_match.group(0), single_param_match.group(1)),
            )
        if colon_match:
            params = lambda_match.group(2) + after[:close_index + 1] + colon_match.group(1)
            message = (
                "lambdas can't unpack their parameters, as in Python 2's 'lambda (x, y): ...' (to unpack a tuple argument, use a"
                + " pattern-matching lambda, as in 'def ((x, y)) => ...')"
            )
            loc = endpoint - len(lambda_match.group(1)) - len(lambda_match.group(2))
            if any(c in params for c in indent_chars + strwrapper + unwrapper + "\x0c"):
                return (message, loc)
            return (
                message,
                loc,
                (lambda_match.group(1) + params + after[close_index + 1 + len(colon_match.group(1)):close_index + 1 + colon_match.end()], "def (" + params + ") =>"),
            )
    return None


def other_language_message(original, endpoint):
    """Get (message, whether it's about the line or where it points[, suggestion]) for syntax from other languages on
    the line containing endpoint, like Haskell's 'case x of' or OCaml's 'match x with' (or on the line before it),
    OCaml's 'fun x -> x', comments like '// comment', Haskell's '/=' and type signatures, Rust's '|x| x + 1', or
    'for (x in xs):', or None."""
    line_start, line_end = line_bounds(original, endpoint)
    line_code = strip_comment(strip_line(original[line_start:line_end]))
    lambda_match = other_language_lambda_re.search(line_code)
    if lambda_match:
        params = lambda_match.group(2).split()
        if all(param not in hard_keywords for param in params):
            new_params = params[0] if len(params) == 1 else "(" + ", ".join(params) + ")"
            return (
                "use '" + new_params + " => ...' instead of '" + lambda_match.group(1) + " ...' (as in 'x => x + 1', or"
                + " '(x, y) => x + y' for more than one parameter)",
                line_loc_of(original, endpoint) + lambda_match.start(1),
                (lambda_match.group(1), new_params + " =>"),
            )
    # comments from other languages, as in '// comment' or '/* comment */'
    comment_match = re.search(r"(?:^|[ \t])(//|/\*)", line_code)
    if comment_match and (comment_match.group(1) == "/*" or comment_match.start(1) == 0):
        if comment_match.group(1) == "//":
            return ("use '#' for comments instead of '//' (which is floor division)", True, ("//", "#"))
        return ("use '#' for comments instead of '/* ... */'", line_loc_of(original, endpoint) + comment_match.start(1), None)
    # Haskell's '/=', as in 'if x /= y:'
    stripped_before = original[:endpoint].rstrip(" \t\x0c")
    if stripped_before.endswith("/") and not stripped_before.endswith("//") and re.match(r"=(?!=)", original[endpoint:]):
        return ("use '!=' instead of '/=' (which is in-place division)", endpoint - 1, ("/=", "!="))
    # Haskell's type signatures, as in 'f :: Int -> Int'
    type_sig_match = re.match(r"([^\W\d]\w*)[ \t]*::[ \t]*[^\W\d][^\n]*->", line_code, re.U)
    if type_sig_match:
        return (
            "use type annotations, as in 'def " + type_sig_match.group(1) + "(x: int) -> int:', instead of a type signature like '"
            + type_sig_match.group(1) + " :: Int -> Int'",
            True,
        )
    # Rust's closures, as in '|x| x + 1' (rather than a lazy list, as in '(|x| y|)')
    closure_match = re.search(
        r"(?:^|[(,=][ \t]*)(\|[ \t]*([^\W\d]\w*(?:[ \t]*,[ \t]*[^\W\d]\w*)*)[ \t]*\|)[ \t]*[^\s|)\]},](?![^\n]*\|\))",
        line_code,
        re.U,
    )
    if closure_match:
        params = [param.strip() for param in closure_match.group(2).split(",")]
        new_params = params[0] if len(params) == 1 else "(" + ", ".join(params) + ")"
        return (
            "use '" + new_params + " => ...' instead of '" + closure_match.group(1) + " ...' (as in 'x => x + 1', or"
            + " '(x, y) => x + y' for more than one parameter)",
            line_loc_of(original, endpoint) + closure_match.start(1),
            (closure_match.group(1), new_params + " =>"),
        )
    # a parenthesized 'for' loop header, as in 'for (x in xs):'
    for_match = re.match(r"((?:async[ \t]+)?for[ \t]*)\(([^()]*?[ \t]in[ \t][^\n]*)\)[ \t]*:", line_code)
    if for_match:
        header = for_match.group(2).strip()
        if any(c in header for c in indent_chars + strwrapper + unwrapper):
            return ("remove the parentheses around the 'for' loop's header, as in 'for x in xs:'", True)
        return (
            "remove the parentheses around the 'for' loop's header ('for " + header + ":')",
            True,
            (for_match.group(0), for_match.group(1).rstrip() + " " + header + ":"),
        )

    candidates = [line_code]
    prev = next(iter(previous_lines(original, endpoint)), None)
    if prev is not None:
        candidates.append(strip_comment(strip_line(prev[1])))
    for i, code in enumerate(candidates):
        match_with_match = other_language_match_re.match(code)
        if match_with_match:
            subject = match_with_match.group(2) or match_with_match.group(3)
            if any(c in subject for c in indent_chars + strwrapper + unwrapper):
                subject = "<value>"
            message = (
                "use 'match " + subject + ":' with indented 'case <pattern>:' blocks instead of '"
                + match_with_match.group(1).split()[0] + " ... " + match_with_match.group(1).split()[-1] + "'"
            )
            # (pointing at the line before when it's there)
            if i == 1:
                return (message, line_loc_of(original, prev[0]), None if subject == "<value>" else (match_with_match.group(0), "match " + subject + ":"))
            return (message, True, None if subject == "<value>" else (match_with_match.group(0), "match " + subject + ":"))
    return None


# the header of a union up to its ':', as in 'union Shape', 'union Tree[T]', or 'union Shape from Base'
union_header_re = lazy_regex(r"union[ \t]+([^\W\d]\w*)(?:[ \t]*\[[^\[\]]*\])?(?:[ \t]+from[ \t]+[^:\n]*[^:\s])?", re.U)


def union_header_message(original, endpoint):
    """Get the message (with where it points and its suggestion, if any) for a union whose header is wrong, as in
    'union Shape' without its ':', 'union Shape(Base):' with its bases in parentheses (rather than after 'from'),
    'union Shape: data Circle(r)' with a variant on the same line, or 'union:' without a name, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    full_line = original[line_start:line_end]
    stripped_line = strip_comment(strip_line(full_line))
    if not re.match(r"union\b", stripped_line):
        return None
    text_start = line_start + len(full_line) - len(strip_line(full_line))
    block_follows = continued_on_next_line_re.match(original[line_end:]) is not None
    header_match = union_header_re.match(stripped_line)
    if header_match:
        header = header_match.group(0)
        rest = stripped_line[header_match.end():]
        # (without ':', with the union's block after it)
        if not rest.strip() and block_follows:
            return (
                "expected ':' after '" + header + "'",
                text_start + len(header),
                None if strwrapper in header or unwrapper in header else (header, header + ":"),
            )
        # (with something after its ':' on the same line, which needs to go in the union's block)
        colon_match = re.match(r"[ \t]*:(?!=)[ \t]*(?=\S)", rest)
        if colon_match and endpoint >= text_start + header_match.end() + colon_match.end():
            return (
                "a union's variants go on their own lines, in the indented block after '" + header + ":'",
                text_start + header_match.end() + colon_match.end(),
            )
    # (with its bases in parentheses, as for a class, rather than after 'from')
    bases_match = re.match(r"union[ \t]+([^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?)([ \t]*\(((?:[^()]|\([^()]*\))*)\))[ \t]*:\Z", stripped_line, re.U)
    if bases_match and block_follows:
        bases = bases_match.group(3).strip()
        old = bases_match.group(1) + bases_match.group(2)
        new = bases_match.group(1) + (" from " + bases if bases else "")
        # (not showing what's in strings, whose text isn't in the processed line)
        has_strings = strwrapper in old or unwrapper in old
        if not bases:
            message = "a union has no parentheses after its name"
        elif has_strings:
            message = "a union's base classes go after 'from', not in parentheses"
        else:
            message = "a union's base classes go after 'from', not in parentheses (as in 'union " + new + ":')"
        return (
            message,
            text_start + bases_match.end(1) + len(bases_match.group(2)) - len(bases_match.group(2).lstrip(" \t")),
            None if has_strings else (old, new),
        )
    # (without a name)
    if re.match(r"union[ \t]*(?:\[[^\[\]]*\][ \t]*)?:\Z", stripped_line) and block_follows:
        return ("expected a name after 'union'", text_start + len("union"))
    return None


def missing_case_data_message(original, endpoint):
    """Get the message (with where it points and its suggestion) for a 'case data' without its 'data', as in 'case
    Shape:' followed by variants like 'case Circle(r: float)', where the parser stopped at a variant, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    if not re.match(r"case[ \t]+[^\W\d]\w*[ \t]*(?:\(|\Z)", strip_comment(strip_line(original[line_start:line_end])), re.U):
        return None
    header = enclosing_header(original, endpoint)
    if header is None:
        return None
    header_match = re.match(r"([ \t" + indent_chars + r"]*)(case[ \t]+)([^\W\d]\w*)[ \t]*:\Z", strip_comment(header[1]), re.U)
    if not header_match:
        return None
    # (not a 'case' in a 'match' block, whose block can't have 'case' blocks either)
    outer_header = enclosing_header(original, header[0])
    if outer_header is not None and is_match_header(outer_header[1]):
        return None
    name = header_match.group(3)
    if name in reserved_vars or name in hard_keywords:
        return None
    return (
        "expected 'union' rather than 'case' to define a type whose variants are in its block (as in 'union " + name + ":' with a 'data Variant(fields)' line for each one)",
        header[0] + header_match.start(2),
        (header_match.group(2) + name, "union " + name),
    )


def case_block_missing_def(original, loc):
    """For the line containing loc in a 'case <name>:' block, which is the deprecated form of a match statement but
    meant as a 'case def' here (since that line is one of its cases, as in 'case(0) = 1'), get the error for the 'def'
    missing after the block's 'case', as (message, loc, suggestion), or None if it's not in such a block."""
    header = enclosing_header(original, loc)
    header_match = None if header is None else re.match(r"(case)[ \t]+([^\W\d]\w*)[ \t]*:", strip_line(header[1]), re.U)
    if not header_match:
        return None
    header_start, header_line = header
    case_start = header_start + len(header_line) - len(strip_line(header_line))
    return ("expected 'def' after 'case' (as in 'case def " + header_match.group(2) + ":')", case_start + header_match.end(1), ("case", "case def"))


# the header of a 'case def', as in 'case def f:' (with its name and then what's after it)
case_def_header_re = lazy_regex(
    r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*case[ \t]+def\b(?:[ \t]+([^\W\d]\w*)[ \t]*(?:\[[^\[\]]*\])?)?[ \t]*(.*)\Z",
    re.U,
)


def case_def_header(original, loc):
    """Get the match of case_def_header_re for the 'case def' whose block of cases loc is in, or None."""
    header = enclosing_header(original, loc)
    return None if header is None else case_def_header_re.match(strip_comment(strip_line(header[1])))


def in_case_def(original, loc):
    """Whether loc is in the block of cases of a 'case def'."""
    return case_def_header(original, loc) is not None


def block_keyword_of(line):
    """Get the keyword a processed line's block starts with, if any."""
    match = block_keyword_re.match(strip_line(line))
    return match.group(1) if match else None


def opening_bracket(text, close_index):
    """Get the index of the bracket that the closing bracket at close_index in text closes, or None."""
    depth = 0
    for i in range(close_index, -1, -1):
        if text[i] in ")]}":
            depth += 1
        elif text[i] in "([{":
            depth -= 1
            if depth == 0:
                return i
    return None


def closing_bracket(text, start, end):
    """Get the index of the first bracket in text[start:end] that closes a bracket opened before start, or None."""
    depth = 0
    for i in range(start, end):
        if text[i] in "([{":
            depth += 1
        elif text[i] in ")]}":
            if depth == 0:
                return i
            depth -= 1
    return None


def unclosed_bracket(text, end):
    """Get the index of the innermost bracket in text[:end] that isn't closed before end, or None."""
    depth = 0
    for i in range(end - 1, -1, -1):
        if text[i] in ")]}":
            depth += 1
        elif text[i] in "([{":
            if depth == 0:
                return i
            depth -= 1
    return None


def top_level_text(text):
    """Blank out what's inside brackets in text (keeping its length)."""
    chars = []
    depth = 0
    for c in text:
        if c in ")]}":
            depth -= 1
        chars.append(c if depth <= 0 else " ")
        if c in "([{":
            depth += 1
    return "".join(chars)


def in_pattern(original, loc):
    """Whether loc in the processed source original looks like it's in the pattern of a case or match line."""
    line_start, line_end = line_bounds(original, loc)
    line = original[line_start:line_end]
    kwd = block_keyword_of(line)
    top_line = top_level_text(line)
    loc_in_line = loc - line_start
    if kwd == "case":
        # (not in its guard)
        return not re.search(r"[^\w.]if\b", top_line[:loc_in_line], re.U)
    if kwd == "match":
        # (only in 'match <pattern> in <value>:', not in the value, nor in the subject of 'match <subject>:')
        return re.search(r"[^\w.]in\b", top_line[loc_in_line:], re.U) is not None
    return False


def line_loc_of(original, loc):
    """Get the start of the text on the line containing loc, or None if there's none."""
    line_start, line_end = line_bounds(original, loc)
    full_line = original[line_start:line_end]
    text_start = line_start + len(full_line) - len(full_line.lstrip(indent_chars + " \t"))
    return text_start if text_start < line_end else None


def is_op_sequence(run):
    """Whether the run of operator characters run is an operator, possibly with unary operators after it (as in '*-')
    or an implicit partial's '.' before it (as in '(.+1)')."""
    if run.startswith(".") and run[1:] in known_ops:
        return True
    return any(run[:i] in known_ops and all(c in "-+~." for c in run[i:]) for i in range(len(run), 0, -1))


def closest_op(run):
    """Get (the operator that's one typo away from the run of operator characters run, which kind of typo it is) or
    (None, None) if there isn't one, where the kinds are 0 to 3 in order of preference: preferring
    swapped characters (as in '|>*' for '|*>'), then an extra character (as in '|>>' for '|>'), then a wrong one, then a
    missing one, and then the one that starts with more of run."""
    candidates = []
    for i in range(len(run) - 1):
        candidates.append((0, run[:i] + run[i + 1] + run[i] + run[i + 2:]))
    for i in range(len(run)):
        candidates.append((1, run[:i] + run[i + 1:]))
    for i in range(len(run)):
        for c in op_chars:
            candidates.append((2, run[:i] + c + run[i + 1:]))
    for i in range(len(run) + 1):
        for c in op_chars:
            candidates.append((3, run[:i] + c + run[i:]))

    def common_prefix_len(op):
        n = 0
        while n < min(len(op), len(run)) and op[n] == run[n]:
            n += 1
        return n
    found = [(kind, -common_prefix_len(op), op) for kind, op in candidates if op != run and len(op) >= 2 and op in known_ops]
    if not found:
        return None, None
    kind, _, op = min(found)
    return op, kind


def unknown_op_message(original, endpoint):
    """If the parser stopped in or right before a run of operator characters that isn't an operator, say so,
    as (message, where the run starts, (run, the operator it's likely a typo of) or None), or return None."""
    run_start = endpoint
    while run_start > 0 and original[run_start - 1] in op_chars:
        run_start -= 1
    run_end = endpoint
    while run_end < len(original) and original[run_end] in op_chars:
        run_end += 1
    run = original[run_start:run_end]
    # (in an operator function definition, as in 'def (x) +++ (y) = ...', a run is one operator, even if it could be
    #  several, like '+' and unary '+'s)
    in_op_def = re.match(
        r"(?:(?:async|match|addpattern|case|copyclosure|recursive)[ \t]+)*def[ \t]+(?:\([^()]*\)|[^\W\d]\w*)[ \t]*\Z",
        strip_line(original[line_bounds(original, run_start)[0]:run_start]),
        re.U,
    )
    if len(run) < 2 or run in other_language_ops or (is_op_sequence(run) and not in_op_def):
        return None
    if run == "?:":
        return (elvis_message, run_start, (run, "??"))
    # (custom operators that have been declared are operators)
    if re.search(r"(?:^|[^\w.])operator[ \t]+" + re.escape(run) + "(?![" + re.escape(op_chars) + "])", original, re.U):
        return None
    # (a '*' or '**' parameter without its name, as in 'def f(*: int)')
    star_match = re.match(r"(\*\*?):\Z", run)
    if star_match and is_param_list(original, unclosed_bracket(original, run_start)):
        return ("expected a parameter name after '" + star_match.group(1) + "'", run_start + len(star_match.group(1)), None)
    # (an operator function definition is defining a new operator, rather than misspelling one)
    op, typo_kind = (None, None) if in_op_def else closest_op(run)
    # (two operators with nothing between them, as in 'x +/y', unless it looks more like one with swapped or extra
    #  characters, as in '|>>')
    if not in_op_def and (typo_kind is None or typo_kind > 1):
        for i in range(1, len(run)):
            if run[:i] in operand_ops and run[:i] != "~" and run[i:] in binary_only_ops:
                return ("expected an expression between '" + run[:i] + "' and '" + run[i:] + "'", run_start + i, None)
    if op is not None:
        return ("unknown operator '" + run + "' (did you mean '" + op + "'?)", run_start, (run, op))
    return ("unknown operator '" + run + "' (to use it as a custom operator, declare it first with 'operator " + run + "')", run_start, None)


def unparenthesized_generator_message(original, endpoint, stripped_after):
    """If the parser stopped at a generator expression that's one of several arguments of a call, say so."""
    open_index = unclosed_bracket(original, endpoint)
    if open_index is None or original[open_index] != "(":
        return None
    # (only in calls, as in f(...), not in tuples)
    if not re.search(r"[\w)\]}][ \t\x0c]*\Z", original[:open_index], re.U):
        return None
    args_before = top_level_text(original[open_index + 1:endpoint])
    if stripped_after.startswith(",") and comprehension_for_re.search(split_top_level(args_before, ",")[-1]):
        pass
    elif re.match(r"for\b", stripped_after) and "," in args_before:
        pass
    else:
        return None
    return "a generator expression has to be in its own parentheses unless it's a call's only argument (as in 'f((x for x in xs), y)')"


def is_dict_item(item):
    """Whether an item in a {...} literal is a dict item ('k: v' or '**d') rather than a set item."""
    # (:: and := aren't the ':' of a dict item)
    return item.startswith("**") or len(split_top_level(item.replace("::", "  ").replace(":=", "  "), ":")) > 1


# words that can come right before an expression without being the function in implicit function application
juxtaposed_exclude_words = hard_keywords + (
    "True", "False", "None", "match", "case", "data", "where", "operator", "addpattern", "copyclosure", "recursive", "type", "print",
)

# what to call a bracketed expression by the bracket it starts with
bracket_contents_names = {"(": "(...)", "[": "[...]", "{": "{...}"}


def atom_start(text):
    """Get the index in text where the atom (a name, attribute, call, index, etc.) that text ends with starts, if
    text[:end] ends with one."""
    i = len(text)
    while i > 0:
        c = text[i - 1]
        if c in ")]}":
            depth = 0
            for j in range(i - 1, -1, -1):
                if text[j] in ")]}":
                    depth += 1
                elif text[j] in "([{":
                    depth -= 1
                    if depth == 0:
                        break
            else:
                return i
            i = j
        elif c == unwrapper:
            j = text.rfind(strwrapper, 0, i)
            if j == -1:
                return i
            i = j
        elif re.match(r"[\w.$]", c, re.U):
            i -= 1
        else:
            break
    return i


def show_atom(atom):
    """Show an atom from atom_start in a message, with the contents of its brackets left out if it's long."""
    if len(atom) > 20 or any(c in atom for c in "\n\x0c"):
        atom = re.sub(r"([(\[{])[^\n]*?([)\]}])", r"\1...\2", top_level_text(atom).replace("\x0c", " "))
        atom = re.sub(r"\.\.\.[ ]*\.\.\.", "...", re.sub(r"\((?:[ ]+)\)", "(...)", atom))
    return atom


def juxtaposed_expressions_message(original, endpoint):
    """If the parser stopped at the second of two expressions with nothing between them (as in 'xs map$(f)' or
    'cache {1: 2}'), which implicit function application (as in 'f x') parsed as much of as it could, get
    (message, where the operator is missing), or, if it's a name typed twice (as in 'range range(10)'),
    (message, where the second one is, suggestion)."""
    before = original[:endpoint]
    after = original[endpoint:]
    # (the parser stops either after the second one's name, if it's called or indexed, as in 'xs map$(f)', or before
    #  it, if it's a dict or set literal, as in 'cache {1: 2}')
    # (or after the '$' of a partial application, as in 'xs map$(f)')
    name_match = re.search(r"(?<![\w.$])([^\W\d][\w.]*)(\$?)\Z", before, re.U)
    trailer_match = re.match(r"[(\[]" if name_match and name_match.group(2) else r"\$?[(\[]", after)
    stripped_after = after.lstrip(" \t\x0c")
    brace_match = re.match(r"([A-Za-z]{0,2})\{", stripped_after)
    second_name = None
    if name_match and trailer_match:
        second = name_match.group(1) + name_match.group(2) + after[:trailer_match.end() - 1] + bracket_contents_names[trailer_match.group(0)[-1]]
        first_end = name_match.start(1)
        second_name = name_match.group(1)
    elif brace_match and not name_match or brace_match and len(after) != len(stripped_after):
        second = brace_match.group(1) + "{...}"
        first_end = endpoint
    elif re.search(r"[ \t\x0c]\.\Z", before) and after.startswith("["):
        # (or after the '.' of an implicit partial that indexes, as in 'func$(args) .[0]')
        second = ".[...]"
        first_end = endpoint - 1
    else:
        # (or after the second one's call or index, as in '[s for s in xs if s Rect(w, w)]')
        open_index = opening_bracket(original, endpoint - 1) if before.endswith((")", "]")) else None
        called_match = re.search(r"(?<![\w.$])([^\W\d][\w.]*)(\$?)\Z", original[:open_index], re.U) if open_index is not None else None
        if not called_match:
            return None
        second = called_match.group(1) + called_match.group(2) + bracket_contents_names[original[open_index]]
        first_end = called_match.start(1)
        second_name = called_match.group(1)
    first_text = original[:first_end].rstrip(" \t\x0c")
    # (with nothing between them, only after a string, as in '"a: "str(x)')
    if len(first_text) == first_end and not first_text.endswith(unwrapper) or first_text.endswith(("$", ".")):
        return None
    first = first_text[atom_start(first_text):]
    # (an implicit partial, as in '.method(args)' in 'x |> .method(args) f$(y)', counts as an expression)
    if first.startswith(".") and re.match(r"\.(?:[^\W\d]|\[)", first, re.U) and re.search(r"(?:[(\[{,=]|\|\*{0,2}>|<\*{0,2}\||\.\.\*{0,2}>|<\*{0,2}\.\.)[ \t\x0c]*\Z", first_text[:-len(first)]):
        pass
    elif not first or first in juxtaposed_exclude_words or not re.match(r"[\w(\[{" + strwrapper + "]", first, re.U):
        # ('print x(y)' is more likely Python 2's print statement than a missing operator)
        if first == "print" and re.match(r"(?:^|[\n\x0c;:]|" + openindent + r"|" + closeindent + r")[ \t]*\Z", first_text[:-len(first)]):
            return "expected '(' after 'print' (only names, attributes, constants, and numbers can be arguments in implicit function application, as in 'f x')", len(first_text)
        return None
    # (not after a keyword that takes a name, as in 'def f x(y)')
    if re.search(r"(?:^|[^\w.])(?:def|class|data|import|from|as|global|nonlocal|operator|type|lambda)[ \t]+\Z", first_text[:-len(first)], re.U):
        return None
    # a range from other languages, as in Scala's '0 to len(xs)' or Kotlin's '0 until len(xs)'
    if first in ("to", "until") and second_name is not None and second.startswith(second_name + "("):
        start_match = re.search(r"(?<![\w.])(-?[\w.]+)[ \t]+\Z", first_text[:-len(first)], re.U)
        close_index = closing_bracket(original, first_end + len(second_name) + 1, len(original))
        if start_match and close_index is not None and not re.match(r"(?:in|for|if|else|and|or|not|return)\Z", start_match.group(1)):
            start, stop = start_match.group(1), original[first_end:close_index + 1]
            if strwrapper not in stop and "\x0c" not in stop:
                range_text = "range(" + start + ", " + (stop + " + 1" if first == "to" else stop) + ")"
                return (
                    "for the numbers from " + start + " " + first + " " + stop + ", use '" + range_text + "'",
                    len(first_text) - len(first),
                    (original[len(first_text) - len(first) - len(start_match.group(0)):close_index + 1], range_text),
                )
    # ('new' before a class's call, as in 'new Point(1, 2)', from languages that make instances that way)
    if first == "new" and second_name is not None and second.startswith(second_name + "("):
        return (
            "use '" + second_name + "(...)' instead of 'new " + second_name + "(...)' (calling a class makes an instance of it)",
            len(first_text) - len(first),
            (original[len(first_text) - len(first):first_end + len(second_name)], second_name),
        )
    # (the same name twice, as in 'range range(10)', is more likely a typo)
    if second_name is not None and first == second_name:
        return ("'" + first + "' appears twice in a row", first_end, (original[len(first_text) - len(first):first_end + len(first)], first))
    # (in brackets, it's more likely a missing ',', as in 'f(a b(c))')
    what = "',' or an operator" if unclosed_bracket(original, len(first_text)) is not None else "an operator"
    return (
        ("expected " + what + " before '" + second + "'" if strwrapper in first else "expected " + what + " between '" + show_atom(first) + "' and '" + second + "'")
        + " (only names, attributes, constants, and numbers can be arguments in implicit function application, as in 'f x')",
        len(first_text),
    )


# words that can go between two patterns
pattern_keywords = ("as", "is", "and", "or", "not", "in", "if", "matches", "where")

pattern_pair_re = lazy_regex(
    r"((?<![\w.])[^\W\d][\w.]*|(?<![\w.])\d[\w.]*|[)\]}]|" + unwrapper + r")([ \t\x0c]+)([^\W\d][\w.]*|\d|[\[{]|[A-Za-z]{0,3}" + strwrapper + ")",
    re.U,
)


def pattern_missing_comma_loc(text, start, end, brackets_outside=False):
    """Get where a ',' is missing between two patterns in text[start:end] (as in 'Node(l r)'), or None."""
    for pair in pattern_pair_re.finditer(text, start, end):
        first, second = pair.group(1), pair.group(3)
        if first in pattern_keywords or second in pattern_keywords or second in hard_keywords:
            continue
        # (outside of brackets, only between names and constants, as in 'case a b:', unless brackets_outside, since,
        #  e.g., 'case(x) []' in a 'case def' is more likely missing its '=')
        if not brackets_outside and not text[start:pair.start(2)].count("(") + text[start:pair.start(2)].count("[") + text[start:pair.start(2)].count("{") > (
            text[start:pair.start(2)].count(")") + text[start:pair.start(2)].count("]") + text[start:pair.start(2)].count("}")
        ) and (first[0] in ")]}" + unwrapper or second[0] in "[{" or strwrapper in second):
            continue
        return pair.start(2)
    return None


def mixed_braces_message(original, endpoint, stripped_after):
    """If the parser stopped in a {...} literal that mixes 'k: v' items and plain items, say so."""
    stripped_before = original[:endpoint].rstrip(" \t\x0c")
    # (the parser can stop right before or right after the ':' of a dict item)
    at_colon = stripped_after.startswith(":") or stripped_before.endswith(":") and not stripped_before.endswith("::")
    if at_colon and not stripped_after.startswith(":"):
        endpoint = len(stripped_before) - 1
    elif not stripped_after.startswith((",", "}", ":")):
        return None
    open_index = unclosed_bracket(original, endpoint)
    if open_index is None or original[open_index] != "{":
        return None
    items = [item.strip(" \t\x0c\n") for item in split_top_level(original[open_index + 1:endpoint], ",")]
    # (lambdas' colons aren't the ':' of a dict item)
    if any(re.search(r"(?:^|[^\w.])lambda\b", item, re.U) for item in items):
        return None
    kinds = set(is_dict_item(item) for item in items[:-1] if item)
    if items[-1]:
        kinds.add(at_colon or is_dict_item(items[-1]))
    #  (and the items after the one it stopped in, as in 'fd{"a", "b": 1}', where it stops at the first ',')
    close_index = closing_bracket(original, endpoint, len(original))
    if close_index is not None:
        kinds.update(is_dict_item(item.strip(" \t\x0c\n")) for item in split_top_level(original[endpoint:close_index], ",")[1:] if item.strip(" \t\x0c\n"))
    if len(kinds) > 1:
        return "a '{...}' literal can't mix 'key: value' items and plain items (a dict needs 'key: value' for every item, and a set can't have any)"
    return None


def missing_comma_message(original, endpoint, stripped_before, stripped_after):
    """If the parser stopped at an item of a dict or a keyword argument right after another one with no ',' between
    them (as in '{"a": 1 "b": 2}' or 'f(a=1 b=2)'), or at a parameter's type annotation with no ':' before it, get
    (message, where the ',' or ':' is missing[, suggestion])."""
    open_index = unclosed_bracket(original, endpoint)
    if open_index is None:
        return None
    item_start = open_index + 1 + top_level_text(original[open_index + 1:endpoint]).rfind(",") + 1
    item_end = closing_bracket(original, endpoint, len(original))
    if item_end is None:
        item_end = len(original)
    after_comma = top_level_text(original[endpoint:item_end]).find(",")
    if after_comma != -1:
        item_end = endpoint + after_comma
    item = top_level_text(original[item_start:item_end])
    # (lambdas' colons aren't the ':' of a dict item)
    if re.search(r"(?:^|[^\w.])lambda\b", item, re.U):
        return None
    # two dict items, as in '{"a": 1 "b": 2}'
    if original[open_index] == "{" and len(split_top_level(item.replace("::", "  ").replace(":=", "  "), ":")) > 2:
        # (the parser stops at the start of the second item)
        return "expected ',' between the items of a dict", len(stripped_before)
    # two parameters, as in 'def f(x y)', or data fields, as in 'data D(x y)'
    # (or patterns, as in 'case(x y) = x' in a 'case def')
    if original[open_index] == "(" and re.search(r"(?:^|[\n" + indent_chars + r"])[ \t]*case[ \t]*\Z", original[:open_index]):
        comma_loc = pattern_missing_comma_loc(original, open_index + 1, item_end)
        if comma_loc is not None:
            return "expected ',' between patterns", comma_loc
    header_match = re.search(r"(?:^|[^\w.])(def|data)(?:[ \t]+[^\W\d][\w.]*)?(?:\[[^\]]*\])?[ \t]*\Z", original[:open_index], re.U)
    if original[open_index] == "(" and (header_match or is_param_list(original, open_index)):
        # (a parameter and its type annotation without a ':' between them, as in 'def f(x int)' or 'def f(x list[int])')
        colon_match = re.match(
            r"[ \t\x0c]*\*{0,2}([^\W\d]\w*)([ \t\x0c]+)([^\W\d][\w.]*)(?:\[[^\]]*\])?\??[ \t\x0c]*(?:->[ \t\x0c]*[^\W\d][\w.]*(?:\[[^\]]*\])?[ \t\x0c]*)?(?:=[\s\S]*)?\Z",
            top_level_text(original[item_start:item_end]),
            re.U,
        )
        if colon_match and (
            original[item_start + colon_match.end(3):].startswith("[")
            or colon_match.group(3) in builtin_type_names
            or colon_match.group(3)[0].isupper()
        ):
            message = "expected ':' before the type annotation of '" + colon_match.group(1) + "'"
            if "\x0c" in colon_match.group(2):
                return message, item_start + colon_match.start(2)
            param_and_type = original[item_start + colon_match.start(1):item_start + colon_match.end(3)]
            return message, item_start + colon_match.start(2), (param_and_type, colon_match.group(1) + ": " + colon_match.group(3))
        # (the parser stops either before the second one or, if the first one's annotation can be an implicit call, as in
        #  'x: int y: str', after it)
        last_pair = None
        for pair in re.finditer(r"[\w)\]}]([ \t\x0c]+)(?:\*{0,2}[^\W\d]\w*|\*|/)[ \t\x0c]*(?=[:=,)]|\Z|as\b)", top_level_text(original[item_start:item_end]), re.U):
            if item_start + pair.start(1) <= endpoint:
                last_pair = pair
        if last_pair is not None:
            what = "fields" if (header_match.group(1) == "data" if header_match else is_case_data_variant(original, open_index)) else "parameters"
            return "expected ',' between " + what, item_start + last_pair.start(1)
    # two keyword arguments, as in 'f(a=1 b=2)'
    name_match = re.search(r"[^\W\d]\w*\Z", stripped_before, re.U)
    if (
        original[open_index] == "("
        and re.match(r"=(?!=)", stripped_after)
        and name_match
        and re.match(r"[ \t\x0c]*[^\W\d]\w*[ \t\x0c]*=(?![=>])[^\n]*[^\s=]", original[item_start:endpoint], re.U)
    ):
        # (the parser stops after the second argument's name)
        return "expected ',' between keyword arguments", len(original[:name_match.start()].rstrip(" \t\x0c"))
    # a positional argument and then a keyword argument, as in 'f(x key=1)' or 'f(.user key=1)'
    #  (the parser stops after the keyword argument's name, having taken it as an argument in implicit function
    #  application)
    before_name = stripped_before[:name_match.start()] if name_match else ""
    if (
        original[open_index] == "("
        and re.match(r"=(?![=>])", stripped_after)
        and name_match
        and name_match.group(0) not in hard_keywords + reserved_vars
        and re.search(r"[\w)\]}" + unwrapper + r"][ \t\x0c]+\Z", before_name, re.U)
        and not re.search(r"(?:^|[^\w.])(?:" + "|".join(hard_keywords + reserved_vars) + r")[ \t\x0c]+\Z", before_name, re.U)
    ):
        comma_loc = len(before_name.rstrip(" \t\x0c"))
        old_text = original[comma_loc:name_match.end()]
        return (
            "expected ',' before the keyword argument '" + name_match.group(0) + "'",
            comma_loc,
            None if "\x0c" in old_text else (old_text, ", " + name_match.group(0)),
        )
    return None


def split_top_level(text, sep):
    """Split text on sep where it isn't inside brackets."""
    parts = []
    depth = 0
    start = 0
    for i, c in enumerate(text):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


stmt_lambda_arg_re = lazy_regex(r"\s*((?:(?:async|copyclosure|match)\s+)*def\b(?:\s*\((?:[^()]|\([^()]*\))*\)|[^;()]*?)\s*(?:(?:->[^;=]*?)?=>|->))", re.U)


def find_stmt_lambda(arg):
    """Get the start of the unparenthesized statement lambda that the given argument is or ends with, as in
    'f ..> def (x) => x', or None."""
    start_match = re.search(r"\b(?:(?:async|copyclosure|match)\s+)*def\b", top_level_text(arg), re.U)
    lambda_match = start_match and stmt_lambda_arg_re.match(arg, start_match.start())
    return " ".join(lambda_match.group(1).split()) if lambda_match else None


def stmt_lambda_arg_message(original, endpoint):
    """Get the message for parsing stopping at a keyword argument or ** in a call's arguments, or at the : or ** of an item
    in a dictionary, that comes after an unparenthesized statement lambda, as in 'sorted(xs, def (x) => -x, reverse=True)', or
    at another statement lambda that comes right after one, as in 'addpattern(def (0) => 1 def (n) => n)', or None."""
    # (the parser stops at a keyword argument's =, and before or after a ** or an item's :)
    before = original[:endpoint].rstrip(" \t\x0c")
    after = original[endpoint:].lstrip(" \t\x0c")
    args_end = endpoint
    missing_comma = False
    if before.endswith("**"):
        args_end = len(before) - 2
        brackets = "({"
    elif after.startswith("**"):
        brackets = "({"
    elif before.endswith(":"):
        args_end = len(before) - 1
        brackets = "{"
    elif re.match(r":(?!=)", after):
        brackets = "{"
    elif re.match(r"=(?![=>])", after):
        brackets = "("
    elif stmt_lambda_arg_re.match(original, endpoint):
        missing_comma = True
        brackets = "(["
    else:
        return None
    open_index = unclosed_bracket(original, args_end)
    if open_index is None or original[open_index] not in brackets:
        return None
    args = split_top_level(original[open_index + 1:args_end], ",")
    if missing_comma:
        lambda_start = find_stmt_lambda(args[-1])
        if lambda_start is None:
            return None
        return "each of several statement lambdas has to be wrapped in parentheses, with commas between them (as in '(" + lambda_start + " ...), ...')"
    for arg in args[:-1]:
        lambda_start = find_stmt_lambda(arg)
        if lambda_start is not None:
            return (
                "statement lambdas include any commas after them, so one that is followed by another "
                + ("item" if original[open_index] == "{" else "argument")
                + " has to be wrapped in parentheses (as in '(" + lambda_start + " ...), ...')"
            )
    return None


def lambda_params_message(stripped_before, stripped_after):
    """If stripped_before ends with the parameters of a lambda that needs to be a statement lambda, say so."""
    if not stripped_after.startswith(("=>", "->")) or not stripped_before.endswith(")"):
        return None
    open_index = opening_bracket(stripped_before, len(stripped_before) - 1)
    if open_index is None or stripped_before[open_index] != "(":
        return None
    before_params = stripped_before[:open_index].rstrip(" \t\x0c")
    # (not if the parentheses are a call, as in f(x) -> ..., or the parameters of a def, as in def (x) => ...)
    word_match = re.search(r"\w+\Z", before_params, re.U)
    if word_match and (word_match.group(0) not in hard_keywords or word_match.group(0) == "def"):
        return None
    if before_params.endswith((")", "]", "}", ".")):
        return None
    params = stripped_before[open_index + 1:-1]
    param_list = split_top_level(params, ",")
    if all(lambda_param_re.match(param) for param in param_list):
        return None
    if any(re.match(r"[ \t]*[^\W\d]\w*[ \t]+[^\W\d]\w*[ \t]*\Z", param, re.U) for param in param_list):
        return "expected ',' between the lambda's parameters"
    if len(params) <= max_quoted_params_len and not any(c in params for c in indent_chars + strwrapper + unwrapper + "\n"):
        shown = "'def (" + params.strip() + ") => ...'"
    else:
        shown = "'def (...) => ...'"
    if any(annotated_param_re.match(param) for param in param_list):
        return "a lambda with type annotations has to be a statement lambda (" + shown + ")"
    return "a lambda that pattern-matches its arguments has to be a statement lambda (" + shown + ")"


def lambda_stmt_message(params, assignment, in_parens=False):
    """Get the message for a lambda with the given parameters that isn't a statement lambda but has a statement that starts
    with the given assignment in its body."""
    if params and not params.startswith("("):
        params = "(" + params + ")"
    stmt_lambda = "def " + (params + " " if params else "") + "=> " + assignment + " ...; ..."
    return (
        "only statement lambdas can have statements like '" + assignment + " ...' in their body (as in '"
        + ("(" + stmt_lambda + ")" if in_parens else stmt_lambda) + "', with a ';' after each statement but the last)"
    )


# a lambda whose body starts on the next line with an assignment to several names, as in 'y =>' followed by 'a, b = y'
lambda_block_re = lazy_regex(
    r"(?:(\([^()]*\)|[^\W\d]\w*)[ \t]*)?=>[ \t]*(?:\x0c[ \t]*)*\x0c([ \t]+)((?:\*?[^\W\d]\w*[ \t]*,[ \t]*)+\*?([^\W\d]\w*)[ \t]*=)(?![=>])",
    re.U,
)
# where a line of a block can end and the next one can start, such that they can't be parts of the same expression, other than
#  as a call or index (or implicit function application) that's split across the lines
block_line_end_re = lazy_regex(r"[\w)\]}" + unwrapper + r"]\Z", re.U)
block_line_start_re = lazy_regex(r"(?!(?:for|async|if|else|and|or|not|in|is)\b)[\w(\[{\\" + strwrapper + "]", re.U)


def lambda_blocks(original, open_index):
    """Find the lambdas directly in the brackets that open at open_index that aren't statement lambdas, but whose body is an
    indented block that starts with an assignment to several names, as in
        f(
            y =>
                a, b = y
                [a, b],
            3,
        )
    where 'b = y[a, b]' is actually a keyword argument that comes after 'y => a'.

    Yields (the lambda's location, the location that its block ends at, the last name assigned to, the message about it)."""
    close_index = closing_bracket(original, open_index + 1, len(original))
    end = len(original) if close_index is None else close_index
    for match in lambda_block_re.finditer(original, open_index + 1, end):
        if unclosed_bracket(original, match.start()) != open_index:
            continue
        arg = split_top_level(original[open_index + 1:match.start()], ",")[-1]
        if re.search(r"(?<![\w.])def\b", arg, re.U):
            continue
        params, indent, assignment, name = match.groups()
        # split what's left of the brackets into lines, leaving out the lines that are inside of other brackets, up to the
        #  first one that isn't in the block
        lines = []
        block_end = match.end()
        for line in split_top_level(original[match.end():end], "\x0c"):
            if lines and line.strip() and not line.startswith(indent):
                break
            block_end += len(line) + 1
            if line.strip():
                lines.append(line.rstrip())
        # (if there's nothing between its first two lines that could make them parts of the same expression, it's a block)
        if len(lines) > 1 and block_line_end_re.search(lines[0]) and block_line_start_re.match(lines[1], len(indent)):
            yield match.start(), min(block_end, end), name, lambda_stmt_message(params, assignment, in_parens=True)


def unparenthesized_section(line_text):
    """Get the first operator implicit partial (as in .+1) in line_text that doesn't have its own parentheses, if any."""
    for match in section_start_re.finditer(line_text):
        dot = match.start(1)
        # (the section is everything up to the first ',' or unmatched closing bracket)
        close_index = closing_bracket(line_text, dot, len(line_text))
        in_brackets = line_text[dot:len(line_text) if close_index is None else close_index]
        section = split_top_level(in_brackets, ",")[0]
        # (it's fine as the only thing in its parentheses, as in (.+1) or map$(.+1))
        if (
            line_text[:dot].rstrip(" \t\x0c").endswith("(")
            and close_index is not None
            and line_text[close_index] == ")"
            and section == in_brackets
        ):
            continue
        return section
    return None


def quoted_section(section):
    """Show how to write the operator implicit partial section with parentheses."""
    section = section.strip()
    if len(section) <= max_quoted_section_len and not any(c in section for c in indent_chars + strwrapper + unwrapper):
        return "'(" + section + ")'"
    return "as in '(.+1)'"


def missing_operand_message(text):
    """If text ends with an operator or keyword that needs an expression after it, say so."""
    for op in operand_ops:
        # (| starts a lazy list, so it isn't the | operator)
        if text.endswith(op) and not (op == "|" and text.endswith("(|")):
            return "expected an expression after '" + op + "'"
    kwd_match = operand_keyword_at_end_re.search(text)
    if kwd_match:
        kwd = kwd_match.group(1)
        if kwd == "import":
            return "expected something to import after 'import'"
        if kwd == "from":
            # (from in 'yield from' or 'raise ... from' takes an expression)
            if re.search(r"(?:^|[^\w.])yield[ \t]+from\Z", text, re.U):
                return "expected an expression after 'yield from'"
            if not re.match(r"from\Z", strip_line(text[text.rfind("\n") + 1:])):
                return "expected an expression after 'from'"
            return "expected a module after 'from'"
        if kwd == "as":
            return "expected a name after 'as'"
        return "expected an expression after '" + kwd + "'"
    return None


# -----------------------------------------------------------------------------------------------------------------------
# DIAGNOSIS:
# -----------------------------------------------------------------------------------------------------------------------


def diagnose_parse_error(original, endpoint, get_ln):
    """Say what's likely wrong when parsing the processed source original got no further than endpoint.

    Returns (message, loc, suggestion), where loc is where the error should point (or None to keep
    pointing where the parser failed) and suggestion is (old, new), a replacement of the text old at or
    near the error with new that fixes it (or None), or returns None if nothing in particular looks
    wrong. get_ln converts an index into original into a line number for messages.
    """
    line_start, line_end = line_bounds(original, endpoint)
    full_line = original[line_start:line_end]
    line_text_start = line_start + len(full_line) - len(full_line.lstrip(indent_chars + " \t"))
    # point at the start of the line for errors about the line as a whole (if it has anything on it)
    line_loc = line_text_start if line_text_start < line_end else None
    message = diagnose_parse_error_message(original, endpoint, get_ln)
    if message is None:
        return None
    message, about_line, suggestion = message if len(message) == 3 else message + (None,)
    # (about_line can also be where exactly the error should point)
    if not isinstance(about_line, bool):
        return message, about_line, suggestion
    # (if the parser stopped at the start of a line, the error is about that line, rather than wherever the statement
    #  the parser was in started, e.g. a misspelled 'def' after a decorator, rather than the decorator)
    if endpoint <= line_text_start:
        about_line = True
    return message, line_loc if about_line else None, suggestion


def plain_param(param):
    """Whether param, a parameter in a function definition, is a normal parameter (a name with an optional
    annotation and default, '*args', '**kwargs', '/', or '*') rather than a pattern."""
    param = param.strip(" \t\x0c")
    return not param or param in ("/", "*") or re.match(r"\*{0,2}[^\W\d]\w*[ \t\x0c]*(?:[:=]|\Z)", param, re.U) is not None


def annotated_pattern_param_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a type annotation on a parameter of a
    pattern-matching function, as in 'match def f(x: int) = x', 'def f((a, b), n: int) = a', or 'case(x: int) = x' in
    a 'case def', or None. Such parameters are patterns, which can't have annotations: a pattern that matches
    instances of the type checks it instead (and a 'case def' can declare its types with a 'type(...)' line).

    The parser stops at the annotation's ':', or, if every parameter up to there could be a normal function's, as in
    'def f(n: int, (a, b)) = a', at the first parameter that's a pattern."""
    after = original[endpoint:]
    loc = endpoint + len(after) - len(after.lstrip(" \t\x0c"))
    line_start, line_end = line_bounds(original, endpoint)
    open_index = unclosed_bracket(original[line_start:loc], loc - line_start)
    if open_index is None:
        return None
    open_index += line_start
    close_index = closing_bracket(original, loc, line_end)
    if original[open_index] != "(" or close_index is None:
        return None
    before_params = strip_line(original[line_start:open_index])
    def_match = re.match(
        r"((?:(?:async|match|addpattern|copyclosure|recursive|yield|case)[ \t]+)*)def[ \t]+[^\W\d][\w.]*[ \t]*(?:\[[^\[\]]*\][ \t]*)?\Z",
        before_params,
        re.U,
    )
    in_case = def_match is None and re.match(r"case[ \t]*\Z", before_params) is not None and in_case_def(original, endpoint)
    if def_match is None and not in_case:
        return None
    params_text = original[open_index + 1:close_index]
    top_params = top_level_text(params_text)
    params = [(match.start(), match.end()) for match in re.finditer(r"[^,]+", top_params)]
    loc_index = loc - open_index - 1
    if original.startswith(":", loc) and not original.startswith(":=", loc):
        colon_index = loc_index
    else:
        # (the parser only got past an annotation if the parameter it stopped at is the first one that's a pattern)
        colon_index = None
        for param_start, param_end in params:
            if param_start <= loc_index < param_end:
                if params_text[param_start:loc_index].strip(" \t\x0c") or plain_param(params_text[param_start:param_end]):
                    return None
                break
            annotated_match = re.match(r"[ \t\x0c]*\*{0,2}[^\W\d]\w*[ \t\x0c]*(:)(?!=)", params_text[param_start:param_end], re.U)
            if annotated_match and colon_index is None:
                colon_index = param_start + annotated_match.start(1)
        else:
            return None
        if colon_index is None:
            return None
    # (the parameter that the annotation is on: its name or pattern, and its annotation, which ends at its default)
    param_start, param_end = [(start, end) for start, end in params if start <= colon_index < end][0]
    annotation_end = top_params.find("=", colon_index, param_end)
    if annotation_end == -1:
        annotation_end = param_end
    name = params_text[param_start:colon_index].strip(" \t\x0c")
    annotation = params_text[colon_index + 1:annotation_end].strip(" \t\x0c")
    if not name or not annotation:
        return None
    # (without 'match' or 'addpattern', it's only a pattern-matching function, and so this is only what's wrong with it,
    #  if one of its parameters is a pattern)
    if (
        not in_case
        and not re.search(r"\b(?:match|addpattern|case)\b", def_match.group(1))
        and all(plain_param(params_text[start:end]) for start, end in params)
    ):
        return None
    what = "a 'case def' case's patterns" if in_case else "the parameters of a pattern-matching function are patterns, which"
    suggestion = None
    if re.match(r"[^\W\d]\w*\Z", name, re.U) and name not in hard_keywords and re.match(r"[^\W\d][\w.]*\Z", annotation, re.U):
        instance_pattern = class_instance_pattern(annotation, name)
        advice = "use '" + instance_pattern + "' to match an instance of '" + annotation + "' and call it '" + name + "'"
        suggestion = (params_text[param_start:annotation_end].strip(" \t\x0c"), instance_pattern)
        if in_case:
            advice = "put them in a 'type(...) -> <type>' line in the 'case def', or " + advice
        else:
            advice += "; to give the function a type signature, write it as a 'case def' with a 'type(...) -> <type>' line"
    elif in_case:
        advice = "put them in a 'type(...) -> <type>' line in the 'case def'"
    else:
        advice = (
            "a pattern like 'int(n)' or 'Point() as p' matches an instance of a class; to give the function a type signature,"
            + " write it as a 'case def' with a 'type(...) -> <type>' line"
        )
    return (what + " can't have type annotations (" + advice + ")", open_index + 1 + colon_index, suggestion)


# what comes before the '(' of the parameters of a function definition that can be a pattern-matching function (including
#  a statement lambda), as in 'addpattern def f', or of the fields of a data type, which can be patterns too
pattern_params_header_re = lazy_regex(
    r"(?:^|[^\w.])((?:(?:async|match|addpattern|copyclosure|recursive|yield)[ \t]+)*def(?:[ \t]+[^\W\d][\w.]*)?(?:[ \t]*\[[^\[\]]*\])?"
    + r"|(?:match[ \t]+)?data[ \t]+[^\W\d]\w*)[ \t]*\Z",
    re.U,
)


def pattern_params_header(original, open_index):
    """Get (what comes before the '(' at open_index, what it defines, what its items are called) if it starts the
    patterns of a 'case def' case or the parameters of a function (or the fields of a data type) that can be patterns,
    which can have a guard, or None."""
    line_start, _ = line_bounds(original, open_index)
    before_params = strip_line(original[line_start:open_index])
    if re.match(r"case[ \t]*\Z", before_params) and in_case_def(original, open_index):
        return "case", "case", "argument"
    header_match = pattern_params_header_re.search(before_params)
    if header_match is None:
        return None
    header = header_match.group(1)
    if re.match(r"(?:match[ \t]+)?data\b", header):
        return header, "data type", "field"
    return header, "function", "argument"


# characters that can't be in what messages quote or suggest replacing: the compiler's markers and line breaks
unquotable_chars = indent_chars + strwrapper + unwrapper + "\x0c\n"

# a guard, as in 'if n > 0', with the words that other languages use for them
guard_start_re = lazy_regex(r"(?:if|when|where)\b[ \t]*")
# what ends patterns or a guard: the '=', ':', or '=>' before the body
guard_end_re = lazy_regex(r"(?<![=!<>:])(?:=(?!=)|:(?![:=]))")


def guard_after_params_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a guard after the parentheses of the patterns
    of a 'case def' case or of the parameters of a function (or the fields of a data type), as in 'case(n) if n < 0 = n',
    or None. A guard goes inside them, as in 'case(n if n < 0) = n'."""
    after = original[endpoint:]
    loc = endpoint + len(after) - len(after.lstrip(" \t\x0c"))
    before = original[:endpoint].rstrip(" \t\x0c")
    _, line_end = line_bounds(original, loc)
    code = strip_comment(original[loc:line_end])
    guard_match = guard_start_re.match(code)
    if not guard_match or not before.endswith(")"):
        return None
    close_index = len(before) - 1
    open_index = opening_bracket(original, close_index)
    header = None if open_index is None else pattern_params_header(original, open_index)
    if header is None:
        return None
    header, _, item_kind = header
    # (a statement lambda's parameters come after a space, as in 'def (x) => x')
    if header.endswith("def"):
        header += " "
    message = "a guard ('if <cond>') goes inside the parentheses, after the last " + item_kind
    # (showing where the guard goes, when that's all on one line and there's no guard there already)
    end_match = guard_end_re.search(top_level_text(code), guard_match.end())
    guard_end = end_match.start() if end_match else len(code)
    guard = code[guard_match.end():guard_end].strip(" \t\x0c")
    params = original[open_index + 1:close_index].strip(" \t\x0c")
    old = original[open_index:loc] + code[:guard_end].rstrip(" \t\x0c")
    if not guard or re.search(r"(?:^|[^\w.])if\b", top_level_text(params), re.U) or any(c in header + old for c in unquotable_chars):
        return (message, loc)
    params = params.rstrip(",").rstrip(" \t\x0c")
    new = "(" + (params + " " if params else "") + "if " + guard + ")"
    return (message + " (as in '" + header + new + "')", loc, (old, new))


def foreign_guard_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a guard that starts with 'when' or 'where'
    rather than 'if' in the patterns of a 'case def' case or the parameters of a function, as in 'case(n when n < 0) = n',
    or None."""
    after = original[endpoint:]
    loc = endpoint + len(after) - len(after.lstrip(" \t\x0c"))
    guard_match = re.match(r"(when|where)[ \t]+(?=[\w(\[{" + strwrapper + r"])", original[loc:], re.U)
    if not guard_match or not re.search(r"[\w)\]}" + unwrapper + r"][ \t\x0c]*\Z", original[:loc], re.U):
        return None
    open_index = unclosed_bracket(original, loc)
    if open_index is None or original[open_index] != "(":
        return None
    header = pattern_params_header(original, open_index)
    if header is None:
        return None
    word = guard_match.group(1)
    example = header[0] + (" " if header[0].endswith("def") else "") + "(n if n > 0)"
    return ("use 'if' instead of '" + word + "' for a guard (as in '" + example + "')", loc, (word, "if"))


def case_def_block_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a line in the block of a 'case def' that
    isn't one of its cases as they're supposed to be written, i.e. 'case(<patterns>) = <result>', or None."""
    header_match = case_def_header(original, endpoint)
    if header_match is None:
        return None
    name = header_match.group(1)
    line_start, line_end = line_bounds(original, endpoint)
    line = original[line_start:line_end]
    code = strip_comment(strip_line(line))
    code_start = line_start + len(line) - len(strip_line(line))
    code_before = original[code_start:endpoint].rstrip(" \t\x0c")

    # (where the patterns in code end if they're from start on: at its '=', or at the ':' at its end)
    def patterns_from(start):
        end_match = guard_end_re.search(top_level_text(code), start)
        return code[start:end_match.start()].strip(" \t\x0c") if end_match else ""

    # the function's name on a case, as in 'def f(0) = 1' or 'case f(0) = 1', which only the 'case def' has
    if name is not None:
        named_match = re.match(
            r"((?:(?:async|match|addpattern|copyclosure|recursive|case)[ \t]+)*(?:def[ \t]+)?)" + re.escape(name) + r"[ \t]*(\((?:[^()]|\([^()]*\))*\))[ \t]*(?:=(?![=>])|:|->|\Z)",
            code,
            re.U,
        )
        if named_match and len(code_before) <= len(named_match.group(1)):
            old = code[:named_match.end(2)]
            new = "case" + named_match.group(2)
            message = "the cases of a 'case def' are written without the function's name"
            if any(c in old for c in unquotable_chars):
                return (message + " (as in 'case(...) = ...')", code_start)
            return (message + " (as in '" + new + "')", code_start, (old, new))

    # 'match' instead of 'case', as in 'match(0) = 1'
    if re.match(r"match[ \t]*\(", code) and len(code_before) <= len("match"):
        return ("expected 'case' rather than 'match' (the cases of a 'case def' look like 'case(...) = ...')", code_start, ("match", "case"))

    # patterns that aren't in parentheses, as in 'case 0 = 1' or 'case x, y:'
    bare_match = re.match(r"case[ \t]+(?![(=:]|(?:def|data)\b)", code)
    if bare_match and code_before == "case":
        message = "the patterns of a 'case def' case go in parentheses"
        patterns = patterns_from(bare_match.end())
        old = code[:bare_match.end()] + patterns
        #  (with a type and a name, as in 'case int n = 1', or a 'when' guard, as in other languages)
        typed_match = re.match(r"([^\W\d][\w.]*)[ \t]+([^\W\d]\w*)\Z", patterns, re.U)
        if typed_match and not any(word in hard_keywords for word in typed_match.groups()):
            patterns = class_instance_pattern(*typed_match.groups())
        patterns = re.sub(r"[ \t]when[ \t]+", " if ", patterns)
        if (
            not patterns
            or any(c in patterns for c in unquotable_chars)
            # (not suggesting patterns that need another fix)
            or pattern_missing_comma_loc(patterns, 0, len(patterns)) is not None
        ):
            return (message + " (as in 'case(...) = ...')", code_start)
        new = "case(" + patterns + ")"
        return (message + " (as in '" + new + "')", code_start, (old, new))

    # something other than an '=' or ':' after a case's patterns
    if re.match(r"case[ \t]*\((?:[^()]|\([^()]*\))*\)\Z", code_before):
        after = original[endpoint:line_end]
        stripped_after = after.lstrip(" \t\x0c")
        after_loc = endpoint + len(after) - len(stripped_after)
        if stripped_after.startswith("->"):
            #  (a return type annotation, as in 'case(0) -> int = 1', which goes in a 'type(...) -> ...' signature)
            if guard_end_re.search(top_level_text(stripped_after), len("->")):
                return ("a 'case def' case can't have a return type annotation (put it in a 'type(...) -> <type>' line in the 'case def')", after_loc)
        for arrow in ("->", "=="):
            if stripped_after.startswith(arrow):
                return ("use '=' instead of '" + arrow + "' after a 'case def' case's patterns ('case(<patterns>) = <result>')", after_loc, (arrow, "="))

    # a type signature with a body, as in 'type(x: int) -> int = x', or without a return type, as in 'type(x: int):'
    type_match = re.match(r"type[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*(?:(->)[^=:]*)?(=(?![=>])|:|\Z)", code)
    if type_match and len(code_before) >= len("type("):
        message = "a type signature in a 'case def' is written as 'type(...) -> <type>' on its own line"
        if not type_match.group(1):
            return ("expected '->' and a return type after the parameters (" + message + ")", code_start + code.index(")", type_match.start()))
        if type_match.group(2):
            return (message + ", with the function's cases after it", code_start + type_match.start(2))

    return None


def else_case_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for an 'else' as the last case of a 'case def' or
    match expression, as in 'else = 1' (or, in a 'case def', what other languages call it, as in 'default: ...'), or None."""
    line_start, line_end = line_bounds(original, endpoint)
    line = original[line_start:line_end]
    code_start = line_start + len(line) - len(strip_line(line))
    else_match = re.match(r"(else|default|otherwise)[ \t]*(=(?![=>])|:(?![:=]))", strip_comment(strip_line(line)))
    if not else_match or len(original[code_start:endpoint].rstrip(" \t\x0c")) > len(else_match.group(1)):
        return None
    old = else_match.group(0)
    if in_case_def(original, endpoint):
        new = "case(*_)" + old[len(else_match.group(1)):]
        return ("use '" + new + "' instead of '" + old + "' (a 'case def' can only contain cases, and '*_' matches any arguments)", code_start, (old, new))
    if old.startswith("else") and old.endswith("=") and in_match_expr(original, endpoint):
        return ("use 'case _ =' instead of '" + old + "' (a match expression can only contain cases, as in 'case <pattern> = <result>')", code_start, (old, "case _ ="))
    return None


def case_def_header_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a 'case def' whose header has something other
    than a ':' after its name, as in 'case def f(n):', or has something after that, as in 'case def f: case(0) = 1',
    or None."""
    line_start, line_end = line_bounds(original, endpoint)
    line = original[line_start:line_end]
    code = strip_comment(strip_line(line))
    code_start = line_start + len(line) - len(strip_line(line))
    header_match = case_def_header_re.match(code)
    if not header_match or header_match.group(1) is None or header_match.group(1) in hard_keywords:
        return None
    name, rest = header_match.groups()
    if any(c in rest for c in strwrapper + unwrapper):
        return None
    rest_loc = code_start + header_match.start(2)
    header = code[:header_match.start(2)].rstrip(" \t\x0c")
    # (whether there's a block of cases after it)
    has_cases = re.match(r"[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*\n(?:[ \t]*\n)*" + openindent + r"[ \t]*(?:case|type)[ \t]*\(", original[code_start + len(code):]) is not None
    if rest.startswith("("):
        close_index = closing_bracket(rest, 1, len(rest))
        if close_index is None:
            return None
        after_params = rest[close_index + 1:].strip(" \t\x0c")
        if has_cases:
            return (
                "a 'case def' has no parameters after its name, since each of its cases has its own (use '" + header + ":' followed by 'case(...) = ...' lines)",
                rest_loc,
                (code, header + ":") if after_params in ("", ":") else None,
            )
        if re.match(r"=(?![=>])|:|->", after_params):
            return (
                "a 'case def' is written as '" + header + ":' followed by a block of 'case(...) = ...' lines (or use '"
                + header.replace("case ", "match ", 1) + "(...)' for a function with only one case)",
                rest_loc,
            )
        return None
    if has_cases and re.match(r"=\Z", rest):
        return ("expected ':' rather than '=' after '" + header + "'", rest_loc, (code, header + ":"))
    if re.match(r":[ \t]*(?:case|type)[ \t]*\(", rest):
        return ("the cases of a 'case def' go in an indented block after '" + header + ":'", rest_loc + rest.index(":") + 1)
    return None


def misplaced_guard_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a guard in the middle of the patterns of a
    'case def' case or of the parameters of a pattern-matching function (or the fields of a 'match data'), as in
    'case(n if n < 0, io) = n', or None. A guard applies to the whole case, and so goes after the last argument (where
    it can use all of them), as in 'case(n, io if n < 0) = n'.

    The parser stops at the ',' after the guard, where a conditional expression would have its 'else'. (With a default,
    as in 'case(n, x=a if c, y)', that might be what's missing, so that keeps the conditional expression's message.)"""
    after = original[endpoint:]
    loc = endpoint + len(after) - len(after.lstrip(" \t\x0c"))
    if not original.startswith(",", loc):
        return None
    open_index = unclosed_bracket(original, loc)
    if open_index is None or original[open_index] != "(":
        return None
    header = pattern_params_header(original, open_index)
    if header is None:
        return None
    header, what, item_kind = header
    # (the argument with the guard, which is the last one before the ',')
    item_start = open_index + 1 + top_level_text(original[open_index + 1:loc]).rfind(",") + 1
    top_item = top_level_text(original[item_start:loc])
    if_match = re.search(r"(?:^|[^\w.])(if)\b", top_item, re.U)
    if not if_match or re.search(r"[^\w.](?:else|for)\b", top_item[if_match.end(1):], re.U):
        return None
    pattern = original[item_start:item_start + if_match.start(1)].strip(" \t\x0c")
    guard = original[item_start + if_match.end(1):loc].strip(" \t\x0c")
    if not pattern or not guard or re.search(r"(?<![=!<>:])=(?!=)", top_level_text(pattern)):
        return None
    message = "a guard ('if <cond>') applies to the whole " + what + ", so it goes after the last " + item_kind
    guard_loc = item_start + if_match.start(1)
    # (showing where the guard goes, when the arguments are on one line and have no guard at the end already)
    close_index = closing_bracket(original, loc + 1, len(original))
    if close_index is None:
        return (message, guard_loc)
    params = original[open_index:close_index + 1]
    # (the arguments after the guard, without any trailing ',', which, after the last argument, would come before the guard)
    rest = original[loc + 1:close_index].strip(" \t\x0c").rstrip(",").rstrip(" \t\x0c")
    if (
        re.search(r"(?:^|[^\w.])if\b", top_level_text(rest), re.U)
        or any(c in params + header for c in unquotable_chars)
    ):
        return (message, guard_loc)
    item = original[item_start:loc]
    fixed_params = (
        original[open_index:item_start] + item[:len(item) - len(item.lstrip(" \t"))] + pattern
        + (", " + rest if rest else "") + " if " + guard + ")"
    )
    # (a statement lambda's parameters come after a space, as in 'def (x) => x')
    if header.endswith("def"):
        header += " "
    return (message + " (as in '" + header + fixed_params + "')", guard_loc, (params, fixed_params))


def missing_assign_def_message(original, endpoint):
    """Get the message (with its suggestion) for an assignment or one-line function definition without 'def',
    as in 'f(x, /) = x', 'f(x: int) = x', or 'f(x) -> int: ...', or None. With '=', only parameters that can't be
    patterns count, since 'Point(x, y) = p' is a pattern-matching assignment (and 'f(x) -> y = z' is a view pattern)."""
    line_start, line_end = line_bounds(original, endpoint)
    line = strip_comment(strip_line(original[line_start:line_end]))
    # (a data type without 'data', as in 'Point(x: int, y: int)', since a call can't have type annotations)
    data_match = missing_data_re.match(line)
    if data_match and not re.search(r"(?:^|[^\w.])lambda\b", line, re.U) and any(
        re.match(r"\*{0,2}[^\W\d]\w*[ \t\x0c]*:(?!=)", param.strip(" \t\x0c"), re.U)
        for param in top_level_text(data_match.group(3)).split(",")
    ):
        name_and_bracket = data_match.group(1) + ("[" if data_match.group(2) else "(")
        return (
            "expected 'data' before '" + data_match.group(1) + "' to define a data type",
            line_loc_of(original, endpoint),
            (name_and_bracket, "data " + name_and_bracket),
        )
    def_match = missing_assign_def_re.match(line)
    if not def_match or def_match.group(1).split(".")[0] in non_expr_keywords:
        return None
    params = [param.strip(" \t\x0c") for param in top_level_text(def_match.group(3)).split(",")]
    if not (
        def_match.group(5) and def_match.group(4)
        or any(param in ("/", "*") or re.match(r"[^\W\d]\w*[ \t\x0c]*:", param, re.U) for param in params)
    ):
        return None
    name_and_bracket = def_match.group(1) + ("[" if def_match.group(2) else "(")
    # (pointing at the start of the definition, which can be on an earlier line than the parser stopped at)
    return ("expected 'def' before '" + def_match.group(1) + "' to define a function", line_loc_of(original, endpoint), (name_and_bracket, "def " + name_and_bracket))


def expression_end(text, start):
    """Find where the expression starting at start ends: before a ',', ';', or unmatched close bracket, the end of the
    line, or a comment."""
    depth = 0
    i = start
    while i < len(text):
        c = text[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif c in "\n#;" or c == "," and depth == 0:
            break
        i += 1
    return len(text[:i].rstrip(" \t\x0c"))


def statement_in_expression_message(original, word_start, word):
    """Explain a simple statement keyword like 'return' where an expression has to go, as in 'x = y or return None', or
    return None if it isn't in an expression."""
    before_word = original[:word_start]
    line_start = original.rfind("\n", 0, word_start) + 1
    stripped_before_word = before_word.rstrip(" \t\x0c")
    if not strip_line(original[line_start:word_start]).strip() or stripped_before_word.endswith(";"):
        return None
    word_end = word_start + len(word)
    space_after = re.match(r"[ \t]*", original[word_end:]).group(0)
    # 'return' in a lambda, as in 'x => return x' or 'lambda x: return x', where it can just be left off
    lambda_match = re.search(r"(?:(=>|->)|(?<![\w.])lambda\b[^:\n]*(:))[ \t]*\Z", before_word, re.U)
    if lambda_match:
        if word != "return":
            return None
        arrow_start = lambda_match.start(1) if lambda_match.group(1) else lambda_match.start(2)
        arrow = lambda_match.group(1) or lambda_match.group(2)
        return (
            "lambdas return the value of their body, so they don't need 'return' (as in 'x => x + 1')",
            False,
            (original[arrow_start:word_end] + space_after, arrow + " "),
        )
    if not in_expression_re.search(before_word):
        return None
    message = "'" + word + "' starts a statement, so it can't go inside an expression"
    line_end = line_bounds(original, word_start)[1]
    line_text = original[line_start:word_start]
    code_start = line_start + len(line_text) - len(line_text.lstrip(" \t" + openindent + closeindent))
    # a one-line 'case' block outside of a 'match' block, as in 'case [x]: pass' (which, since 'case' is a soft keyword,
    #  is otherwise read as an annotation of 'case[x]')
    if re.match(r"case\b", original[code_start:]) and stripped_before_word.endswith(":"):
        header = enclosing_header(original, code_start)
        if header is None or not is_match_header(header[1]):
            return ("'case' has to be inside a 'match value:' block", code_start)
    # 'cond or return x' or 'cond and return x' as a whole statement, which is 'if not cond: return x' or 'if cond: return
    #  x' (or, after an assignment, as in 'x = y or return None', which needs the 'if' on its own line)
    cond_match = re.search(r"(?<![\w.])(or|and)[ \t]*\Z", before_word, re.U)
    if cond_match:
        # (after any earlier statement on the same line, as in 'print(x); x or return', where the fix can't be an 'if'
        #  statement, which has to start its line)
        line_code_start = code_start
        code_start += original[code_start:cond_match.start()].rfind(";") + 1
        code_start += len(original[code_start:cond_match.start()]) - len(original[code_start:cond_match.start()].lstrip(" \t"))
        assign_match = None
        for assign_match in re.finditer(r"(?<![=!<>:+\-*/%@&|^~$?])=(?!=)", original[code_start:cond_match.start()]):
            pass
        cond_start = code_start + (assign_match.end() if assign_match is not None else 0)
        cond = original[cond_start:cond_match.start()].strip()
        if cond and unclosed_bracket(cond, len(cond)) is None:
            # (as a whole statement, the statement after 'or' or 'and' goes to the end of the line, or to a ';')
            whole_statement = assign_match is None and unclosed_bracket(original[code_start:word_start], word_start - code_start) is None
            if whole_statement:
                stmt = strip_comment(original[word_start:line_end]).split(";", 1)[0].rstrip(" \t\x0c")
            else:
                stmt = original[word_start:expression_end(original, word_end)]
            if cond_match.group(1) == "or":
                simple_cond = re.match(r"[\w.]+(?:\([^()]*\)|\[[^\[\]]*\])?\Z", cond, re.U)
                if_stmt = "if not " + (cond if simple_cond else "(" + cond + ")") + ": " + stmt
            else:
                if_stmt = "if " + cond + ": " + stmt
            # (the message can't show strings, which are held elsewhere in the processed source)
            shown_if_stmt = if_stmt if strwrapper not in if_stmt and len(if_stmt) <= 50 else None
            if shown_if_stmt is None and strwrapper not in cond and len(cond) <= 30:
                shown_if_stmt = if_stmt[:len(if_stmt) - len(stmt)] + word + " ..."
            if whole_statement and "\n" not in stmt:
                return (
                    message + " (use '" + (shown_if_stmt or ("if not ...: " if cond_match.group(1) == "or" else "if ...: ") + word + " ...") + "')",
                    False,
                    (original[cond_start:word_start + len(stmt)], if_stmt) if cond_start == line_code_start else None,
                )
            if word not in ("raise", "assert"):
                return (message + " (use an 'if' statement" + (", as in '" + shown_if_stmt + "'" if shown_if_stmt else "") + ")", False)
    # 'raise' and 'assert', which have functions, '(raise)' and '(assert)', that work anywhere an expression can go
    if word in ("raise", "assert"):
        arg_start = word_end + len(space_after)
        arg_end = expression_end(original, arg_start)
        arg = original[arg_start:arg_end]
        message += " (use '(" + word + ")(...)', which " + ("raises" if word == "raise" else "asserts") + " its argument, instead)"
        # (not for 'raise ... from ...' or 'assert cond, msg', whose arguments don't fit '(raise)(exc, from_exc)' as is)
        if word == "raise" and re.search(r"(?<![\w.])from\b", arg, re.U) or original.startswith(",", arg_end):
            return (message, False)
        return (message, False, (original[word_start:arg_end], "(" + word + ")(" + arg + ")"))
    if re.search(r"(?<![\w.])(?:else|or|and)[ \t]*\Z", before_word, re.U):
        return (message + " (use an 'if' statement instead)", False)
    return (message, False)


def assert_commas_message(original, endpoint):
    """Get (message, loc) for an 'assert' with more than a condition and a message, as in 'assert x > 0, "x is", x', or
    one that ends with a comma, where the parser stopped at or after the comma that's wrong, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    code = strip_comment(original[line_start:line_end])
    body_start = len(code) - len(strip_line(code))
    if not re.match(r"assert\b", code[body_start:]):
        return None
    top_code = top_level_text(code)
    commas = [i for i in range(body_start, len(code)) if top_code[i] == ","]
    if commas and commas[-1] == len(code) - 1 and endpoint >= line_start + commas[-1]:
        return (
            "an 'assert' can't end with a comma (its message goes after the comma, as in 'assert x > 0, \"x must be"
            + " positive\"')",
            line_start + commas[-1],
        )
    if len(commas) >= 2 and endpoint >= line_start + commas[1]:
        return (
            "an 'assert' takes just a condition and an optional message (to show several values in the message, put them"
            + " in one f-string, as in 'assert x > 0, f\"{x = }, {y = }\"')",
            line_start + commas[1],
        )
    return None


# the '.' of an attribute or index implicit partial, as in '.attr', '.[index]' or '.$[index]' (or one that's missing its
#  attribute, as in '.(args)'): one that doesn't come after something it could be getting an attribute of (including at
#  the end of the line before, as in a chain of method calls with one call per line, and where anything after a comment
#  counts as that), where a composition operator that ends in '..', as in 'f <.. .attr', isn't such a thing
#  (but '...' is, since it's Ellipsis)
implicit_partial_dot_re = lazy_regex(
    r"(?:(?<![\w.)\]}" + unwrapper + r"])(?<![\w.)\]}" + unwrapper + r"][ \t\x0c])|(?<=[^.]\.\.[ \t\x0c]))\.(?=\\?[^\W\d]|\$?\[|\()",
    re.U,
)
expr_end_re = lazy_regex(r"(?:[\w)\]}" + unwrapper + r"]|(?<![^.]\.)\.)[ \t\x0c]*\Z", re.U)
implicit_partial_name_re = lazy_regex(r"\.\\?[^\W\d]\w*", re.U)
# what can come next in the chain of things that an implicit partial applies: an attribute, as in '.attr' (or with a '?'
#  before it, as in '?.attr'), or the start of a call, an index, an iterator index or a partial application, as in '(',
#  '[', '$[' or '$(' (or with a '?' before it, as in '?[')
implicit_partial_attr_re = lazy_regex(r"[ \t]*(\??)\.[ \t]*\\?[^\W\d]\w*", re.U)
implicit_partial_group_re = lazy_regex(r"[ \t]*(\??\$?)(?=[(\[])")
# a '.' with no attribute after it, right before one of those starts, as in the second '.' of '.attr.[index]'
implicit_partial_extra_dot_re = lazy_regex(r"[ \t]*\.(?=[ \t]*\??\$?[(\[])")


def implicit_partial_steps(text, dot):
    """Split the implicit partial that starts with the '.' at text[dot] into the things that it applies, in order, as
    (kind, where it ends) for each of them, where kind is 'attr' for '.attr', 'call' for '(...)', 'index' for '[...]',
    'iter index' for '$[...]', 'empty index' for '[]' or '$[]', or 'other' for anything else that can come after an
    expression ('$(...)', '?.attr', '?[...]' or '?(...)'), with 'dotted ' before the kind of one after the first that
    has a '.' right before it (as in the '.[...]' of '.attr.[...]'), stopping at the first thing that's none of those
    (or that's missing its closing bracket)."""
    steps = []
    pos = dot
    while True:
        attr_match = implicit_partial_attr_re.match(text, pos)
        if attr_match:
            steps.append(("other" if attr_match.group(1) else "attr", attr_match.end()))
        else:
            # (the first index comes right after the '.', as in '.[index]', and nothing else does)
            extra_dot_match = implicit_partial_extra_dot_re.match(text, pos) if pos != dot else None
            group_match = implicit_partial_group_re.match(text, extra_dot_match.end() if extra_dot_match else pos + 1 if pos == dot else pos)
            if not group_match:
                break
            close_index = closing_bracket(text, group_match.end() + 1, len(text))
            if close_index is None:
                break
            opener = group_match.group(1) + text[group_match.end()]
            steps.append((
                ("dotted " if extra_dot_match else "") + (
                    "empty index" if opener in ("[", "$[") and not text[group_match.end() + 1:close_index].strip(" \t")
                    else {"(": "call", "[": "index", "$[": "iter index"}.get(opener, "other")
                ),
                close_index + 1,
            ))
        pos = steps[-1][1]
    return steps


def implicit_partial_supported(steps):
    """Get how many of the given steps of an implicit partial (see implicit_partial_steps), from the start, make up
    an implicit partial: any chain of attributes, indexes, and calls of an attribute (as in '.a[0].b(x)')."""
    for i, (kind, _) in enumerate(steps):
        if not (kind in ("attr", "index", "iter index") or kind == "call" and i > 0 and steps[i - 1][0] == "attr"):
            return i
    return len(steps)


def unsupported_implicit_partial_message(original, endpoint):
    """Explain an implicit partial with something in it that implicit partials don't support, as in '.m(x)(y)',
    '.[0](x)' or '.(x)' (only an attribute can be called, so that a call is always a method call), '.a?.b' or
    '.f$(x)' (only attributes, method calls and indexes can be chained), '.a[]' (only '.[]' and '.$[]' by
    themselves leave out the index), or '.a.[0]' (only the first index has a '.' before it), if that's where the
    parser stopped, as (message, where it stops being supported, suggestion) or (message, that), or else None."""
    line_start = max(original.rfind("\n", 0, endpoint), original.rfind("\x0c", 0, endpoint)) + 1
    line_ends = [end for end in (original.find("\n", endpoint), original.find("\x0c", endpoint)) if end != -1]
    line = original[line_start:min(line_ends) if line_ends else len(original)]
    for dot_match in implicit_partial_dot_re.finditer(line):
        dot = dot_match.start()
        if expr_end_re.search(original, 0, line_start + dot):
            continue
        steps = implicit_partial_steps(line, dot)
        # what's supported: any chain of attributes, method calls and indexes
        supported = implicit_partial_supported(steps)
        # what isn't: anything else in the chain (where '.[]' and '.$[]' are the functions that get an item)
        if supported == len(steps) or [kind for kind, _ in steps] == ["empty index"]:
            continue
        end = steps[supported - 1][1] if supported else dot + 1
        chain_end = steps[-1][1]
        # (where the parser has to have stopped in that, rather than at some other error before it)
        if not end <= endpoint - line_start <= chain_end:
            continue
        chain = line[dot:chain_end]
        # (strings and comments are only placeholders here, so they can't be shown in the message)
        showable = strwrapper not in chain and unwrapper not in chain
        # (where what's not supported starts, after any whitespace)
        unsupported_start = end + len(line[end:]) - len(line[end:].lstrip(" \t"))
        # an index with nothing in it, as in '.a[]' or '.[][0]'
        if steps[supported][0] == "empty index":
            return (
                "an index of an implicit partial can't be empty" + (", as in '" + chain + "'" if showable else "")
                + " (only '.[]' and '.$[]' by themselves, which are the functions that get an item, leave it out)",
                line_start + unsupported_start,
            )
        # a '.' with no attribute after it, as in '.a.[0]' or '.m().(x)'
        if steps[supported][0].startswith("dotted "):
            message = "expected an attribute name after '.'" + (" in '" + chain + "'" if showable else "")
            if steps[supported][0] in ("dotted index", "dotted iter index"):
                message += " (only the first index of an implicit partial comes after a '.', as in '.[0]'; to index what comes before it, leave out the '.'"
                # (which is only shown when that's all that's wrong with it)
                without_dot = line[dot:unsupported_start] + line[unsupported_start + 1:chain_end].lstrip(" \t")
                without_dot_steps = implicit_partial_steps(without_dot, 0)
                if (
                    showable
                    and without_dot_steps
                    and without_dot_steps[-1][1] == len(without_dot)
                    and implicit_partial_supported(without_dot_steps) == len(without_dot_steps)
                ):
                    return (message + ": '" + without_dot + "')", line_start + unsupported_start, (chain, without_dot))
                return (message + ", as in '.a[0]')", line_start + unsupported_start)
            if steps[supported][0] == "dotted call":
                message += " (an implicit partial can only call a method by its name, as in '.m(x)' or '.a[0].m(x)')"
            else:
                message += " (an implicit partial is a chain of attributes, method calls, and indexes, as in '.a[0].b(x)')"
            return (message, line_start + unsupported_start)
        # a call of nothing, as in '.(x)'
        if not supported:
            if steps[0][0] != "call":
                continue
            return ("expected an attribute name after '.' (an implicit partial looks like '.attr' or '.method(args)')", line_start + end)
        lambda_body = "_" + (chain if implicit_partial_name_re.match(chain) else chain[1:])
        in_parens = line[:dot].rstrip(" \t").endswith("(") and line[chain_end:].lstrip(" \t").startswith(")")
        implicit_lambda = "=> " + lambda_body if in_parens else "(=> " + lambda_body + ")"
        # a call of what an index or another call returns, as in '.m(x)(y)' or '.[0](x)'
        if steps[supported][0] == "call":
            message = (
                "an implicit partial can only call a method by its name (as in '.m(x)' or '.a[0].m(x)'), not what an index"
                + " or another call returns"
                + (
                    ", as in '" + chain + "', which looks like calling '" + line[dot:end].rstrip(" \t") + "' itself" if showable
                    else ", which looks like calling the implicit partial itself"
                )
            )
            example = "(=> _.m(x)(y))"
        # anything else, as in '.a?.b' or '.f$(x)'
        else:
            message = (
                "an implicit partial can only be a chain of attributes, method calls, and indexes (as in '.a[0].b(x)')"
                + (", not '" + chain + "'" if showable else "")
            )
            example = "(=> _.a?.b)"
        if not showable:
            return (message + " (use an implicit lambda instead, as in '" + example + "')", line_start + end, (chain, implicit_lambda))
        return (message + " (use an implicit lambda instead: '" + implicit_lambda + "')", line_start + end, (chain, implicit_lambda))
    return None


# the start of an update section's contents, as in '.attr = value' or '.[index] += value'
update_path_start_re = lazy_regex(r"[ \t\x0c]*\.(?:[^\W\d]|\$?\[)", re.U)
# an '=' that assigns, as in '=', '+=', '<<=' or '|>=' (so not one in '==', '!=', '<=', '>=', ':=' or '=>')
assign_eq = r"(?<![=!])(?<!(?<!<)<)(?<!(?<![>|*?.])>)(?<!(?<!:):)=(?![=>])"
assign_eq_re = lazy_regex(assign_eq)
# the contents of an update section up to its operator, with no value after it, as in '.attr =' or '.[index] +='
update_missing_value_re = lazy_regex(r"[ \t\x0c]*\.(?:[^\W\d]|\$?\[)[^=]*" + assign_eq + r"[ \t\x0c]*\Z", re.U)


def looks_like_update(text):
    """Whether text looks like the contents of an update section, as in '.attr = value'."""
    top_text = top_level_text(text)
    return bool(update_path_start_re.match(top_text) and assign_eq_re.search(top_text))


# the rest of an assignment operator from somewhere in it, as in '=', '+=' or '|>=' (or the '=' of '+=' or '>=' of '|>=')
rest_of_assign_op_re = lazy_regex(r"[ \t\x0c]*[-+|&*/%<>@^?.:]*" + assign_eq)
# the start of an assignment operator at the end of some text, as in the '+' of '+=' or '..>' of '..>='
start_of_assign_op_re = lazy_regex(r"[ \t\x0c]*[-+|&*/%<>@^?.:]*[ \t\x0c]*\Z")


def update_path_message(original, endpoint):
    """Explain an assignment to an implicit partial, as in '.a.m(x).b = 1' or '.a$[0] = 1' (the path of an update section
    can only be attributes and indexes) or 'obj |> .a[0].b = 1' (an update section needs its own parentheses), if the
    parser stopped at the assignment's operator, as (message, where the error is), or else None."""
    op_match = rest_of_assign_op_re.match(original, endpoint)
    if not op_match:
        return None
    path_end = start_of_assign_op_re.search(original, 0, endpoint).start()
    line_start, _ = line_bounds(original, path_end)
    line = original[line_start:path_end]
    for dot_match in implicit_partial_dot_re.finditer(line):
        dot = dot_match.start()
        if expr_end_re.search(original, 0, line_start + dot):
            continue
        steps = implicit_partial_steps(line, dot)
        if not steps or steps[-1][1] != len(line) or implicit_partial_supported(steps) != len(steps):
            continue
        path = line[dot:]
        # (strings and comments are only placeholders here, so they can't be shown in the message)
        showable = strwrapper not in path and unwrapper not in path
        kinds = [kind for kind, _ in steps]
        for kind, what, example, why in (
            ("call", "method calls", ".a.m(x).b", "an updated copy can't replace what a method returns"),
            (
                "iter index", "iterator indexes", ".a$[0]",
                "an updated copy can't replace an item of an iterator (for an item of a sequence, use '[...]' instead of '$[...]')",
            ),
        ):
            if kind in kinds:
                # (pointing at the method or the iterator index, where a method's name is the step before its call)
                step = kinds.index(kind) - (kind == "call")
                step_start = line_start + (steps[step - 1][1] if step else dot + (kind != "call"))
                return (
                    "the path of an update section can only be attributes and indexes (as in '(.a[0].b = 1)'), not " + what
                    + " (as in '" + (path if showable else example) + "'), since " + why,
                    step_start + len(original[step_start:]) - len(original[step_start:].lstrip(" \t")),
                )
        # (right after an open parenthesis is where an update section goes, so that's some other error)
        open_loc = unclosed_bracket(original, line_start + dot)
        if open_loc is not None and original[open_loc] == "(" and not original[open_loc + 1:line_start + dot].strip(" \t\x0c"):
            return None
        op = original[path_end:op_match.end()].strip(" \t\x0c")
        return (
            "an update section needs its own parentheses, as in '(" + (path + " " + op + " ..." if showable else ".x = 1") + ")'",
            line_start + dot,
        )
    return None


def right_section_message(original, open_loc, op_loc, op, op_end=None):
    """Get the message for the binary operator op at op_loc that has nothing before it but the '(' at open_loc, as in
    '(|> f)' or '(/ 2)', which is probably meant to be the operator section '(. |> f)' or '(. / 2)'."""
    message = "expected an expression before '" + op + "'"
    if op_end is None:
        op_end = op_loc + len(op)
    close_loc = closing_bracket(original, op_end, len(original))
    contents = original[open_loc + 1:len(original) if close_loc is None else close_loc]
    # (not in a tuple, as in '( % 10, 2)', nor for an assignment, as in '(|>= f)')
    if "," in top_level_text(contents) or (original.startswith("=", op_end) and not original.startswith("==", op_end)):
        return (message, op_loc)
    return (
        message + " (for an operator section, use '(. " + op + " ...)')",
        op_loc,
        (original[open_loc:op_end], "(. " + op),
    )


def section_dots(contents):
    """Get where in the contents of some parentheses there's a '.' that stands in for an operator section's left out
    operand, as in '. + 1' or '1 + .' (so not the '.' of an attribute, a number, an implicit partial or '..')."""
    top_text = top_level_text(contents)
    dots = []
    for dot_match in re.finditer(r"\.", top_text):
        text_before = top_text[:dot_match.start()].rstrip(" \t\x0c")
        text_after = top_text[dot_match.end():].lstrip(" \t\x0c")
        if (
            (not text_before or section_dot_before_re.search(text_before))
            and (not text_after or section_dot_after_re.match(text_after))
            and (text_before or text_after)
        ):
            dots.append(dot_match.start())
    return dots


def misused_section_dot_message(original, endpoint):
    """Get the message for parsing stopping at an operator section's '.' that's inside a longer expression, as in
    '(1 + . + 2)', or that isn't the only one, as in '(. + 1 + .)', or None."""
    before = original[:endpoint].rstrip(" \t\x0c")
    if not before.endswith("."):
        return None
    dot_loc = len(before) - 1
    open_loc = unclosed_bracket(original, dot_loc)
    if open_loc is None or original[open_loc] != "(":
        return None
    close_loc = closing_bracket(original, dot_loc, len(original))
    if close_loc is None or original[close_loc] != ")":
        return None
    contents = original[open_loc + 1:close_loc]
    # (not in a tuple or a call's arguments, where an operator section needs its own parentheses)
    if "," in top_level_text(contents):
        return None
    # (nor in a keyword argument, a comprehension, a lambda, or anything else that's more than operators)
    top_contents = top_level_text(contents)
    if not_just_operators_re.search(top_contents) or assign_eq_re.search(top_contents):
        return None
    dots = section_dots(contents)
    dot_in_contents = dot_loc - open_loc - 1
    if dot_in_contents not in dots:
        return None
    # (what's between pipes and compositions is a function of its own, so there a '.' at either end is an operator
    #  section that needs its own parentheses, as in '(x |> . + 1)')
    operand_start = 0
    operand_end = len(contents)
    for pipe_match in pipe_or_compose_re.finditer(top_contents):
        if pipe_match.end() <= dot_in_contents:
            operand_start = pipe_match.end()
        elif pipe_match.start() > dot_in_contents:
            operand_end = pipe_match.start()
            break
    operand = contents[operand_start:operand_end].strip(" \t\x0c")
    if operand != "." and (operand_start, operand_end) != (0, len(contents)):
        if len(section_dots(operand)) == 1 and (operand.startswith(".") or operand.endswith(".")):
            return ("an operator implicit partial needs its own parentheses (" + quoted_section(operand) + ")", dot_loc)
        return None
    if len(dots) > 1:
        # (both operands of one operator left out, as in '(. + .)', is an operator function, which has its own message)
        if both_operands_section_re.match(original[open_loc:close_loc + 1]):
            return None
        return (
            "an operator section only leaves out one operand, so it can only have one '.'"
            + " (for a function of several arguments, use a lambda, as in '(x, y) => x + y')",
            dot_loc,
        )
    # (a '.' at either end is where an operator section's '.' goes, so that's some other error)
    if not contents[:dot_in_contents].strip(" \t\x0c") or not contents[dot_in_contents + 1:].strip(" \t\x0c"):
        return None
    message = (
        "an operator section is one operator with one of its operands left out, as in '(. + 1)' or '(1 + .)',"
        + " so its '.' can't go in the middle of a longer expression (use an implicit lambda instead"
    )
    if (
        any(c in contents for c in indent_chars + strwrapper + unwrapper + "\x0c")
        or re.search(r"(?:^|[^\w.])_(?!\w)", contents, re.U)
    ):
        return (message + ", as in '(=> 1 + _ + 2)')", dot_loc)
    implicit_lambda = "(=> " + (contents[:dot_in_contents] + "_" + contents[dot_in_contents + 1:]).strip(" \t") + ")"
    return (
        message + ": '" + implicit_lambda + "')",
        dot_loc,
        (original[open_loc:close_loc + 1], implicit_lambda),
    )


def multiple_updates_message(original, endpoint):
    """Explain a ',' after the value of an update section, as in '(.x = 1, .y = 2)' or '(.x = 1, 2)' (an update
    section makes one update, and a tuple value needs its own parentheses), if that's where the parser stopped,
    as (message, where the ',' is) or (message, that, suggestion), or else None."""
    comma_loc = endpoint + len(original[endpoint:]) - len(original[endpoint:].lstrip(" \t\x0c"))
    if not original.startswith(",", comma_loc):
        return None
    open_loc = unclosed_bracket(original, endpoint)
    if open_loc is None or original[open_loc] != "(" or not looks_like_update(original[open_loc + 1:endpoint]):
        return None
    close_loc = closing_bracket(original, comma_loc, len(original))
    if close_loc is None or original[close_loc] != ")":
        return None
    contents = original[open_loc + 1:close_loc]
    updates = [part.strip(" \t\x0c") for part in split_top_level(contents, ",")]
    if updates and not updates[-1]:
        updates.pop()
    if len(updates) > 1 and all(looks_like_update(update) for update in updates):
        chained = " ..> ".join("(" + update + ")" for update in updates)
        message = "an update section only makes one update (to make several, chain update sections with '..>'"
        # (there's no one line to show or replace if the updates are on several)
        if "\x0c" in contents:
            return (message + ", as in '(.x = 1) ..> (.y = 2)')", comma_loc)
        # (strings and comments are only placeholders here, so they can't be shown in the message)
        if strwrapper in contents or unwrapper in contents:
            return (message + ", as in '(.x = 1) ..> (.y = 2)')", comma_loc, (contents, chained))
        return (message + ": '" + chained + "')", comma_loc, (contents, chained))
    return ("expected ')' after the update section's value (a tuple as the value needs its own parentheses, as in '(.x = (1, 2))')", comma_loc)


def diagnose_parse_error_message(original, endpoint, get_ln):
    """Get (message, whether the message is about the line as a whole) or (message, that, suggestion)
    for diagnose_parse_error, or None (where, instead of whether the message is about the line as a whole,
    there can be where exactly the error should point)."""
    before = original[:endpoint]
    after = original[endpoint:]
    line_start, line_end = line_bounds(original, endpoint)
    full_line = original[line_start:line_end]
    line_before = strip_line(original[line_start:endpoint])
    stripped_before = before.rstrip(" \t\x0c")
    stripped_after = after.lstrip(" \t\x0c")

    # a character that can't be in code at all, as in a symbol or non-breaking space pasted from elsewhere
    if stripped_after:
        char_message = invalid_char_message(stripped_after[0])
        if char_message is not None:
            return (char_message, endpoint + len(after) - len(stripped_after))

    # a keyword typed twice, as in 'from from typing import List' or 'assert assert x' (except 'not', since 'not not x'
    #  is fine)
    doubled_match = doubled_keyword_re.search(strip_comment(full_line))
    #  (or a name typed twice in a definition, as in 'class A A:')
    if not doubled_match:
        doubled_match = doubled_def_name_re.search(strip_comment(full_line))
    #  (or an operator typed twice, as in 'PI * * r ** 2' or 'self. .x', though not the dots of 'from . . import x')
    if not doubled_match and not re.match(r"from\b", strip_line(full_line)):
        doubled_match = doubled_op_re.search(strip_comment(full_line))
    if not doubled_match:
        for colon_match in doubled_colon_re.finditer(strip_comment(full_line)):
            open_index = unclosed_bracket(original, line_start + colon_match.start())
            if open_index is None or original[open_index] != "[":
                doubled_match = colon_match
                break
    #  (or any other name typed twice, where the parser stopped, as in 'x x: int = 1', 'lazy lazy from m import x', or
    #  'case [x] :: rest rest:')
    if not doubled_match:
        for name_match in doubled_name_re.finditer(strip_comment(full_line)):
            colon_after = re.match(r"[ \t]*:?", full_line[name_match.end(2):]).end()
            if (
                name_match.group(1) not in hard_keywords
                and name_match.start(2) <= endpoint - line_start <= name_match.end(2) + colon_after
            ):
                doubled_match = name_match
                break
    if doubled_match:
        return (
            "'" + doubled_match.group(1) + "' appears twice in a row",
            line_start + doubled_match.start(2),
            (doubled_match.string[doubled_match.start(1):doubled_match.end(2)], doubled_match.group(1)),
        )

    # syntax from other languages, as in Haskell's 'case x of', OCaml's 'fun x -> x', or '// comment'
    message = other_language_message(original, endpoint)
    if message is not None:
        return message

    # Python 2 syntax that Python 3 removed, as in 'lambda (x, y): x + y' or 'ur"..."'
    message = python2_message(original, endpoint)
    if message is not None:
        return message

    # an 'assert' with more than a condition and a message, as in 'assert x > 0, "x is", x', or one ending with a comma
    message = assert_commas_message(original, endpoint)
    if message is not None:
        return message

    # a 'where:' on a line of its own that isn't lined up with a match expression, a match expression in another expression, and
    #  one that's missing its ':'
    message = (
        misplaced_where_message(original, endpoint)
        or misplaced_match_expr_message(original, endpoint)
        or match_expr_missing_colon_message(original, endpoint)
    )
    if message is not None:
        return message

    # a guard after the parentheses that it goes in, as in 'case(n) if n < 0 = n' in a 'case def' or 'match def f(n) if
    #  n < 0 = n', or one that starts with 'when', as in 'case(n when n < 0) = n'
    message = guard_after_params_message(original, endpoint) or foreign_guard_message(original, endpoint)
    if message is not None:
        return message

    # a case of a 'case def' that isn't written as one, as in 'match(0) = 1' or 'case 0 = 1', and a 'case def' that has
    #  its parameters after its name, as in 'case def f(n):'
    message = (
        case_def_block_message(original, endpoint)
        or case_def_header_message(original, endpoint)
        #  (or that has an 'else', which a match expression can't have either)
        or else_case_message(original, endpoint)
    )
    if message is not None:
        return message

    # case patterns from other languages: a type and a name, as in 'case int n:', a type annotation, as in
    #  'case n: int:', and a 'when' guard, as in 'case n when n > 0:' (or in a match expression's case, as in
    #  'case int n = <result>')
    case_line = strip_comment(strip_line(original[line_bounds(original, endpoint)[0]:line_bounds(original, endpoint)[1]])).rstrip()
    case_equals = case_equals_index(case_line)
    if case_equals is not None:
        case_match = re.match(r"case[ \t]+(.*?)[ \t]*\Z", case_line[:case_equals])
        case_example = "case n if n > 0 = <result>"
    else:
        case_match = re.match(r"case[ \t]+(.*):\Z", case_line)
        case_example = "case n if n > 0:"
    if case_match:
        pattern = case_match.group(1)
        typed_match = re.match(r"([^\W\d][\w.]*)[ \t]+([^\W\d]\w*)[ \t]*\Z", pattern, re.U)
        soft_keywords = ("data", "match", "case", "type", "addpattern", "copyclosure", "recursive", "operator", "where", "async", "is", "as", "in")
        if typed_match and not any(word in hard_keywords + soft_keywords for word in typed_match.groups()):
            cls, name = typed_match.groups()
            instance_pattern = class_instance_pattern(cls, name)
            return (
                "use '" + instance_pattern + "' to match an instance of '" + cls + "' and call it '" + name + "'",
                False,
                (typed_match.group(0), instance_pattern),
            )
        annotated_match = re.match(r"([^\W\d]\w*)[ \t]*:[ \t]*([^\W\d][\w.]*)[ \t]*\Z", pattern, re.U)
        if annotated_match:
            name, cls = annotated_match.groups()
            instance_pattern = class_instance_pattern(cls, name)
            return (
                "patterns can't have type annotations (use '" + instance_pattern + "' to match an instance of '" + cls + "' and call it '" + name + "')",
                False,
                (annotated_match.group(0), instance_pattern),
            )
        when_match = re.search(r"[ \t]when[ \t]", top_level_text(pattern))
        if when_match:
            return ("use 'if' instead of 'when' for a case's guard (as in '" + case_example + "')", False, ("when", "if"))

    # a match expression's case lined up with the line its 'match' is on, rather than in its 'match' block, as in a
    #  'case _ = <result>' after its other cases
    if case_equals is not None and not in_match_expr(original, endpoint):
        line_indent = indentation_of(full_line)
        for _, prev_line in previous_lines(original, endpoint):
            if indentation_of(prev_line) <= line_indent:
                if indentation_of(prev_line) == line_indent and match_expr_header_re.search(strip_comment(strip_line(prev_line))):
                    return ("the cases of a match expression go inside its 'match' block, at the same indentation as its other 'case's", True)
                break

    # a type annotation on a parameter of a pattern-matching function, as in 'match def f(x: int) = x'
    message = annotated_pattern_param_message(original, endpoint)
    if message is not None:
        return message

    # a guard in the middle of the arguments of a 'case def' case or a pattern-matching function, as in
    #  'case(n if n < 0, io) = n', rather than after the last one
    message = misplaced_guard_message(original, endpoint)
    if message is not None:
        return message

    # a '?' placeholder in a normal call, as in 'f(?, 1)', rather than in partial application
    if re.match(r"\?[ \t\x0c]*[,)]", original[endpoint:]):
        open_index = unclosed_bracket(original, endpoint)
        func_match = re.search(r"(?<![\w.])([^\W\d][\w.]*)[ \t]*\Z", original[:open_index], re.U) if open_index is not None and original[open_index] == "(" else None
        if func_match and func_match.group(1) not in hard_keywords:
            func = func_match.group(1)
            return (
                "'?' can only be a placeholder in partial application (use '" + func + "$(...)' instead of '" + func + "(...)')",
                endpoint,
                (original[func_match.start(1):open_index + 1], func + "$("),
            )

    # a union whose header is wrong, as in 'union Shape' without its ':' or 'union Shape(Base):'
    message_and_loc = union_header_message(original, endpoint)
    if message_and_loc is not None:
        return message_and_loc

    # a 'case data' without its 'data', as in 'case Shape:' followed by 'case Circle(r: float)', which is a union
    message_and_loc = missing_case_data_message(original, endpoint)
    if message_and_loc is not None:
        return message_and_loc

    # a statement lambda as an argument in implicit function application, as in 'print def(x) => x'
    lambda_arg_match = re.search(
        r"(?:^|[^\w.])([^\W\d]\w*)[ \t]+def[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*(?:->[^=]*)?=>",
        strip_comment(full_line),
        re.U,
    )
    if lambda_arg_match and lambda_arg_match.group(1) not in hard_keywords + reserved_vars:
        return ("statement lambdas can't be arguments in implicit function application (use '" + lambda_arg_match.group(1) + "(...)' instead)", False)

    # a keyword argument or ** after a statement lambda in a call, as in 'sorted(xs, def (x) => -x, reverse=True)', or another
    #  item after one in a dictionary, as in '{1: def (x) => x, 2: 3}'
    stmt_lambda_message = stmt_lambda_arg_message(original, endpoint)
    if stmt_lambda_message is not None:
        return (stmt_lambda_message, False)

    # 'def' after the function's name, as in 'plus1 def(x) = x + 1' or 'first def[T](xs: list[T]) -> T:'
    swapped_def_match = re.match(r"([^\W\d]\w*)([ \t]+)def[ \t]*([(\[])", strip_line(full_line), re.U)
    if (
        swapped_def_match
        and swapped_def_match.group(1) not in hard_keywords + reserved_vars
        and line_loc_of(original, endpoint) is not None
    ):
        name = swapped_def_match.group(1)
        return (
            "'def' goes before the function's name (as in 'def " + name + "(...)')",
            line_loc_of(original, endpoint),
            (swapped_def_match.group(0), "def " + name + swapped_def_match.group(3)),
        )

    # a ';' inside parentheses, as in 'x => (print(x); x)', where it can't separate statements
    if stripped_after.startswith(";"):
        open_index = unclosed_bracket(before, len(before))
        if open_index is not None:
            lambda_match = re.search(r"(\([^()]*\)|[^\W\d]\w*)[ \t\x0c]*=>[ \t\x0c]*\Z", before[:open_index], re.U)
            if (
                lambda_match
                and original[open_index] == "("
                and not re.search(r"(?<![\w.])def[ \t]*\Z", before[:lambda_match.start(1)])
            ):
                params = lambda_match.group(1)
                close_index = closing_bracket(original, endpoint, len(original))
                body = original[open_index + 1:close_index] if close_index is not None and original[close_index] == ")" else None
                message = (
                    "only statement lambdas can have more than one statement, separated by ';' (as in '(def " + params
                    + " => print(" + params.strip("()").split(",")[0].strip() + "); ...)', which returns its last statement's value)"
                )
                if body is None or any(c in body for c in indent_chars + strwrapper + unwrapper + "\x0c#"):
                    return (message, lambda_match.start(1))
                return (
                    message,
                    lambda_match.start(1),
                    (original[lambda_match.start(1):close_index + 1], "(def " + params + " => " + body.strip() + ")"),
                )
            # (';' can go in square brackets, which it makes a multidimensional array literal, as in '[1, 2; 3, 4]',
            #  and a C-style 'for (...; ...; ...)' loop is explained below)
            if original[open_index] == "(" and not re.search(r"(?<![\w.])for[ \t]*\Z", before[:open_index]):
                return ("';' separates statements, so it can't go inside parentheses", endpoint + len(after) - len(stripped_after))

    # a lambda that isn't a statement lambda with an indented block that starts with an assignment to several names, as in
    #  'y =>' followed by 'a, b = y' and '[a, b]', where the parser only stops after that assignment
    open_index = unclosed_bracket(original, endpoint)
    if open_index is not None:
        for lambda_loc, block_end, _, message in lambda_blocks(original, open_index):
            if lambda_loc < endpoint <= block_end:
                return (message, lambda_loc)

    # an assignment in the body of a lambda that isn't a statement lambda, as in 'map$(x => y = 1/x; y * 2)'
    #  (or an augmented assignment, as in 'x => total += x', where the parser stops after the '+')
    augmented_ops = r"\*\*|//|<<|>>|[-+*/%@&|^]"
    lambda_assign_match = re.search(
        r"(\([^()]*\)|[^\W\d]\w*)[ \t]*=>[ \t\x0c]*([^\W\d]\w*)[ \t]*(" + augmented_ops + r")?\Z",
        before,
        re.U,
    )
    assign_op_match = re.match(r"(" + augmented_ops + r")?=(?![=>])", stripped_after)
    if (
        lambda_assign_match
        and assign_op_match
        and not (lambda_assign_match.group(3) and assign_op_match.group(1))
        and not re.search(r"(?<![\w.])def[ \t]*\Z", before[:lambda_assign_match.start(1)])
    ):
        params = lambda_assign_match.group(1)
        if not params.startswith("("):
            params = "(" + params + ")"
        assignment = lambda_assign_match.group(2) + " " + (lambda_assign_match.group(3) or assign_op_match.group(1) or "") + "="
        arrow_end = before.index("=>", lambda_assign_match.end(1)) + 2
        return (
            lambda_stmt_message(params, assignment),
            lambda_assign_match.start(1),
            (original[lambda_assign_match.start(1):arrow_end], "def " + params + " =>"),
        )

    # an assignment function that ends with a block, as in 'def f(n) =' followed by 'if n == 0:' and 'else:' blocks,
    #  rather than with an expression for it to return (where the parser stops at the end of the function)
    if re.match(r"[ \t\n]*(?:" + closeindent + r"|\Z)", after):
        last_loc = len(before.rstrip(" \t\n" + closeindent)) - 1
        child = None
        header = enclosing_header(original, last_loc) if last_loc >= 0 else None
        while header is not None and not assign_def_header_re.match(strip_comment(strip_line(header[1]))):
            child = header
            header = enclosing_header(original, header[0])
        block_match = re.match(r"(if|elif|else|for|while|with|try|except|finally|match)\b", strip_line(child[1])) if header is not None and child is not None else None
        else_loc = child[0] + len(child[1]) - len(strip_line(child[1])) if block_match and block_match.group(1) == "else" else None
        # (a definition, as in 'def g(y):', 'match def g(y):', or 'class A:', which is likely what was meant to be returned)
        defn_match = final_definition_re.match(strip_line(child[1])) if header is not None and child is not None else None
        if defn_match:
            return (
                "an assignment function has to end with an expression for it to return, not a '" + defn_match.group(1)
                + "' block (to return " + defn_match.group(2) + ", end with '" + defn_match.group(2) + "' on a line of its own)",
                child[0] + len(child[1]) - len(strip_line(child[1])),
            )
        #  (pointing at where the statement starts, as in its 'if', rather than at its last clause, as in its 'else')
        if block_match and block_match.group(1) in ("elif", "else", "except", "finally"):
            child_indent = indentation_of(child[1])
            for start, line in previous_lines(original, child[0]):
                if indentation_of(line) < child_indent:
                    break
                if indentation_of(line) == child_indent:
                    child = start, line
                    block_match = re.match(r"(if|elif|else|for|while|with|try|except|finally|match)\b", strip_line(line))
                    if not block_match or block_match.group(1) not in ("elif", "else", "except", "finally"):
                        break
        if block_match:
            name = assign_def_header_re.match(strip_comment(strip_line(header[1]))).group(1)
            child_loc = child[0] + len(child[1]) - len(strip_line(child[1]))
            if block_match.group(1) == "match":
                # (a 'match <value>:' block at the end of an assignment function is a match expression, which is what it returns,
                #  so what's wrong is something about it as a match expression)
                if is_match_header(child[1]):
                    if else_loc is not None:
                        return (match_expr_else_message, else_loc)
                    return (
                        "an assignment function has to end with an expression for it to return, or with a match expression"
                        + " (a 'match <value>:' block of cases like 'case <pattern> = <result>')",
                        child_loc,
                    )
                return (
                    "an assignment function has to end with an expression for it to return, not a destructuring"
                    + " 'match <pattern> in <value>:' block (use 'def " + name + "(...):' with 'return')",
                    child_loc,
                )
            kwd = block_match.group(1)
            return (
                "an assignment function has to end with an expression for it to return, not " + ("an '" if kwd == "if" else "a '")
                + kwd + "' block (use "
                + ("a conditional expression, as in 'if cond then a else b', or " if kwd == "if" else "")
                + "'def " + name + "(...):' with 'return')",
                child_loc,
            )

    # an assignment function definition without 'def', as in 'f(x, /) = x' or 'f(x: int) = x'
    assign_def_message = missing_assign_def_message(original, endpoint)
    if assign_def_message is not None:
        return assign_def_message

    # binary operators with nothing before them, as in 'x = |> f' or 'f(and x)'
    #  (where the parser stops either before the operator or, if it starts an operator function like '(|>)', after it)
    #  (including at the start of something meant to be an operator section, as in '(|> f)' for '(. |> f)')
    op_match = continuation_start_re.match(stripped_after)
    if op_match and op_match.group(1) != "." and prefix_position_re.search(stripped_before):
        op_loc = len(original) - len(stripped_after)
        if re.search(r"\([ \t]*\Z", before) and re.match(r"[ \t]*[^\s)\]}]", stripped_after[op_match.end():]):
            return right_section_message(original, len(stripped_before) - 1, op_loc, op_match.group(1))
        return ("expected an expression before '" + op_match.group(1) + "'", op_loc)
    op_match = continuation_end_re.search(stripped_before)
    if op_match and op_match.group(1) != "." and re.search(r"[(\[{,][ \t\x0c]*\Z", stripped_before[:op_match.start(1)]):
        section_open = re.search(r"\([ \t]*\Z", stripped_before[:op_match.start(1)])
        if section_open and re.match(r"[ \t]*[^\s)\]}]", after):
            return right_section_message(original, section_open.start(), op_match.start(1), op_match.group(1))
        return ("expected an expression before '" + op_match.group(1) + "'", op_match.start(1))
    #  (or '(/ 2)' for '(. / 2)', and '(** 2)' for '(. ** 2)')
    section_match = re.search(r"\([ \t]*((?:" + "|".join(re.escape(op) for op in binary_only_ops) + r"|\*\*))[ \t]*\Z", before)
    if section_match and re.match(r"[ \t]*[^\s)\]}]", after) and (section_match.group(1) != "**" or re.match(r"[ \t]*\d", after)):
        return right_section_message(original, section_match.start(), section_match.start(1), section_match.group(1))
    #  (or '(in xs)' for '(. in xs)', and '(is not None)' for '(. is not None)')
    section_match = keyword_right_section_re.search(before)
    if section_match and re.match(r"[ \t]*[^\s)\]}]", after):
        return right_section_message(
            original,
            section_match.start(),
            section_match.start(1),
            re.sub(r"[ \t]+", " ", section_match.group(1)),
            op_end=section_match.end(1),
        )

    # a unary operator applied to an operator section's '.', as in '(not .)' or '(- .)', for the operator function
    unary_section_match = unary_section_re.search(stripped_before)
    if unary_section_match and stripped_after.startswith(")"):
        op = unary_section_match.group(1)
        return (
            "an operator section leaves out one of an operator's two operands, and '" + op + "' here only has one"
            + " (for a function that applies '" + op + "', use the operator function '(" + op + ")')",
            unary_section_match.start(),
            (original[unary_section_match.start():endpoint + after.index(")") + 1], "(" + op + ")"),
        )

    # an operator section's '.' in the middle of a longer expression, as in '(1 + . + 2)', or more than one of them
    section_dot_message = misused_section_dot_message(original, endpoint)
    if section_dot_message is not None:
        return section_dot_message
    #  (and any other operator that has to come after an expression, as in 'x => < 0', 'x + /y', or '=> **2')
    op_match = binary_only_op_re.match(stripped_after)
    if op_match and expression_start_re.search(before) and not re.match(r"[ \t]*[)\]}]", stripped_after[op_match.end():]):
        op = op_match.group(1) or op_match.group(2)
        prev_op = next((prev_op for prev_op in operand_ops if prev_op != "=" and stripped_before.endswith(prev_op)), None)
        if prev_op is not None:
            return ("expected an expression between '" + prev_op + "' and '" + op + "'", len(original) - len(stripped_after))
        # (but not a positional-only parameter marker in a function definition without its 'def', as in 'f(x, /):')
        if not (op == "/" and re.match(r"[ \t]*[,)]", stripped_after[1:]) and missing_def_re.match(strip_comment(strip_line(full_line)))):
            return ("expected an expression before '" + op + "'", len(original) - len(stripped_after))

    #  (including '**', which can only unpack things in calls and dicts, as in '=> ** b')
    if stripped_after.startswith("**") and not stripped_after.startswith("**="):
        prev_op = next((prev_op for prev_op in operand_ops if stripped_before.endswith(prev_op)), None)
        if prev_op is not None and prev_op not in ("*", "**"):
            if prev_op == "=":
                return ("expected an expression before '**'", len(original) - len(stripped_after))
            return ("expected an expression between '" + prev_op + "' and '**'", len(original) - len(stripped_after))

    # a keyword argument without a name, as in 'f(a=1, =2)'
    if re.match(r"=(?![=>])", stripped_after) and re.search(r"[(,][ \t\x0c]*\Z", stripped_before):
        open_index = unclosed_bracket(original, endpoint)
        if open_index is not None and original[open_index] == "(":
            return ("expected a name before '='", len(original) - len(stripped_after))

    # a statement that starts with '=', as in '= 1'
    if re.match(r"=(?![=>])", strip_line(full_line)) and line_loc_of(original, endpoint) is not None:
        return ("expected something to assign to before '='", line_loc_of(original, endpoint))

    # an assignment to an attribute without its object, as in '.x = 1' (in a method, for 'self.x = 1')
    #  (or to an item of it, as in '.x[0] = 1')
    attr_assign_match = re.match(
        r"\.([^\W\d]\w*)(?:\.[^\W\d]\w*|\[[^\[\]]*\])*[ \t]*(?:(?:\+|-|\*\*|\*|//|/|%|@|&|\||\^|<<|>>|\?\?|\|>|::|\.\.)?=(?![=>])|:(?!=))",
        strip_line(full_line),
        re.U,
    )
    if attr_assign_match and line_loc_of(original, endpoint) is not None:
        attr = "." + attr_assign_match.group(1)
        header = enclosing_header(original, endpoint)
        while header is not None and not re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def\b", strip_line(header[1])):
            header = enclosing_header(original, header[0])
        if header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def[ \t]+[^\W\d]\w*[ \t]*\([ \t]*self\b", strip_line(header[1]), re.U):
            return ("expected an object before '" + attr + "' (as in 'self" + attr + "')", line_loc_of(original, endpoint), (attr, "self" + attr))
        return ("expected an object before '" + attr + "' (to set an attribute, use 'obj" + attr + " = ...')", line_loc_of(original, endpoint))

    # any other assignment to an implicit partial, as in 'obj |> .x = 1' (an update section without its parentheses)
    #  or '(.m().x = 1)' (an update section with a method call in its path)
    message = update_path_message(original, endpoint)
    if message is not None:
        return message

    # an operator right before 'where', as in 'x = a + where:'
    where_match = re.search(r"(\S)[ \t]+where[ \t]*:[ \t]*\Z", strip_comment(stripped_before))
    if where_match:
        message = missing_operand_message(stripped_before[:where_match.end(1)])
        if message is not None:
            return (message, where_match.end(1) - 1)

    # a variable's ':' without a type annotation at the end of a line, as in 'x:' in a class body
    if (
        re.match(r"[^\W\d][\w.]*[ \t]*:\Z", strip_comment(line_before))
        and not strip_comment(stripped_after.split("\n", 1)[0])
        and not continued_on_next_line_re.match(original[line_end:])
        and block_keyword_of(full_line) is None
    ):
        return ("expected a type annotation after ':'", len(stripped_before) - 1)

    # 'lazy' without 'import' or 'from', as in 'lazy json'
    if re.match(r"lazy[ \t]+\Z", line_before) and re.match(r"(?!import\b|from\b)[^\W\d]", stripped_after, re.U) and not re.search(r"(?:^|[^\w.])import\b", original[endpoint:line_end], re.U):
        return ("expected 'import' (or 'from') after 'lazy' (as in 'lazy import json')", len(stripped_before))

    # a type alias without '=', as in 'type IntList list[int]'
    type_alias_match = re.match(r"(type[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?)[ \t]+\Z", line_before, re.U)
    if type_alias_match and not re.match(r"=(?![=>])|\Z", stripped_after):
        return ("expected '=' after '" + type_alias_match.group(1) + "'", len(stripped_before))

    # a statement that starts with ',' or a None-aware '?', as in ', y = 1, 2', '?.method()', or '?$(x)'
    start_match = re.match(r",|\?(?:\.|\[|\(|\$)", strip_line(full_line))
    if start_match and line_loc_of(original, endpoint) is not None:
        return ("expected an expression before '" + start_match.group(0) + "'", line_loc_of(original, endpoint))

    # nothing before a ',', as in '[, 1]' (where the parser stops either before or after the ',')
    comma_loc = None
    if re.search(r"[(\[{][ \t\x0c]*\Z", stripped_before) and re.match(r",(?![ \t\x0c]*[)\]}])", stripped_after):
        comma_loc = len(original) - len(stripped_after)
    comma_match = re.search(r"[(\[{][ \t\x0c]*(,)\Z", stripped_before)
    if comma_match and not re.match(r"[)\]}]", stripped_after):
        comma_loc = comma_match.start(1)
    if comma_loc is not None:
        open_index = unclosed_bracket(original, comma_loc)
        if is_param_list(original, open_index):
            return ("expected a parameter before ','", comma_loc)
        return ("expected an expression before ','", comma_loc)

    # a function definition without 'def', as in 'f(x):' followed by an indented block
    def_match = missing_def_re.match(strip_comment(strip_line(full_line)))
    if (
        def_match
        and not def_match.group(1).split(".")[0] in non_expr_keywords
        # (with a capitalized name, it's more likely a class, as in 'Stack(Generic):', unless it has a return type annotation)
        and (def_match.group(3) or not def_match.group(1)[0].isupper() or "." in def_match.group(1))
        and continued_on_next_line_re.match(original[line_end:])
    ):
        name_and_bracket = def_match.group(1) + ("[" if def_match.group(2) else "(")
        return ("expected 'def' before '" + def_match.group(1) + "' to define a function", False, (name_and_bracket, "def " + name_and_bracket))

    # 'def' or 'class' without a name, as in 'def (x) = x', 'def [T](x: T) = x', 'case def:', or 'class (A):' (or
    #  'case data:')
    stripped_line = strip_line(full_line)
    #  (unless what's in the parentheses is an operator, as in 'def (<+>) = ...' or, in a class, 'def (+):', which
    #  is an operator function definition without its parameters; a declared custom operator is its function's name)
    op_def_match = re.match(
        r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*(def[ \t]*\([ \t]*(?:[^\s\w()\[\]{},:;'\"`#\\]+|" + custom_op_var + r"(?:_U[0-9a-f]+)+)[ \t]*\))[ \t]*(=(?![=>])|:|->)",
        stripped_line,
        re.U,
    )
    if op_def_match:
        example = op_def_match.group(1) + "(...)" + (" = ..." if op_def_match.group(2) == "=" else ":")
        return ("expected parameters after the operator function (as in '" + example + "')", False)
    if (
        re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*(?:=(?![=>])|:|->)", stripped_line)
        or re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]*[\[:]", stripped_line)
        or re.match(r"case[ \t]+def[ \t]*:", stripped_line)
    ):
        return ("expected a function name after 'def'", False)
    if re.match(r"case[ \t]+data[ \t]*[:\[]", stripped_line):
        return ("expected a name after 'data'", False)
    if re.match(r"class[ \t]*[\[(:]", stripped_line):
        return ("expected a class name after 'class'", False)

    # a function definition with two names, as in 'def int add(x, y):', with a C-style return type before the name
    two_names_match = re.match(
        r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+([^\W\d][\w.]*(?:\[[^\[\]]*\])?)[ \t]+([^\W\d]\w*)[ \t]*[(\[]",
        stripped_line,
        re.U,
    )
    if two_names_match and two_names_match.group(1) not in non_expr_keywords:
        type_or_name = two_names_match.group(1)
        type_loc = line_loc_of(original, endpoint)
        type_loc = False if type_loc is None else type_loc + two_names_match.start(1)
        if type_or_name in builtin_type_names + ("void",) or type_or_name[0].isupper() or "[" in type_or_name:
            return_type = "None" if type_or_name == "void" else type_or_name
            return ("a function's return type goes after its parameters (as in 'def " + two_names_match.group(2) + "(...) -> " + return_type + ":'), not before its name", type_loc)
        return ("expected '(' after the function's name '" + type_or_name + "'", type_loc)

    # a 'case def' or 'case data' without ':' after its name, as in 'case def f' followed by its cases
    case_def_match = re.match(r"((?:(?:async|addpattern|copyclosure|recursive)[ \t]+)*case[ \t]+(?:def|data)[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?)[ \t]*\Z", strip_comment(stripped_line), re.U)
    if case_def_match:
        case_def_header = case_def_match.group(1)
        return ("expected ':' after '" + case_def_header + "'", line_start + full_line.index(case_def_header) + len(case_def_header), (case_def_header, case_def_header + ":"))

    # 'def' without parameters, as in 'def f = 1'
    name_match = re.match(r"((?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def[ \t]+([^\W\d]\w*)(?:[ \t]*\[[^\[\]]*\])?)[ \t]*\Z", line_before, re.U)
    if name_match and re.match(r"=(?![=>])|:", stripped_after):
        #  (or, if its block is made of 'case' and 'type' lines, 'case' before the 'def', as in 'def f:' followed by
        #   'case(0) = 1')
        if stripped_after.startswith(":") and not name_match.group(1).startswith("case"):
            body_match = re.match(r":[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*\n+" + openindent + r"[ \t]*(case|type)[ \t]*\(", stripped_after)
            if body_match:
                def_start = line_loc_of(original, endpoint)
                def_start = False if def_start is None else def_start + name_match.group(1).index("def")
                return (
                    "expected 'case' before 'def' (a function made of 'case(...) = ...' lines looks like 'case def " + name_match.group(2) + ":')",
                    def_start,
                    ("def " + name_match.group(2), "case def " + name_match.group(2)),
                )
        example = "def " + name_match.group(2) + ("() = ..." if stripped_after.startswith("=") else "():")
        return ("expected parameters after the function name (as in '" + example + "')", len(stripped_before), (name_match.group(1), name_match.group(1) + "()"))
    #  (or ':', as in 'def f' followed by an indented block)
    if name_match and not strip_comment(stripped_after.split("\n", 1)[0]) and continued_on_next_line_re.match(original[line_end:]):
        return ("expected parameters and ':' after the function name (as in 'def " + name_match.group(2) + "():')", len(stripped_before), (name_match.group(1), name_match.group(1) + "():"))

    # a return type annotation without '->', as in 'def f(x) int = x'
    #  (unless it's a parameter, as in 'def f(x) x + 1', which is more likely missing its '=')
    def_params_match = re.match(r"(?:async[ \t]+)?def[ \t]+[^\W\d]\w*[ \t]*(?:\[[^\]]*\])?[ \t]*\(([^()]*)\)[ \t]+\Z", line_before, re.U)
    if def_params_match:
        return_type_match = re.match(r"([^\W\d][\w.]*)[ \t]*(?:\[[^\]\n]*\])?[ \t]*(?:=(?![=>])|:)", stripped_after, re.U)
        param_names = [re.match(r"[ \t\x0c]*\**([\w]*)", param, re.U).group(1) for param in def_params_match.group(1).split(",")]
        if return_type_match and return_type_match.group(1) not in param_names:
            return_type = return_type_match.group(1)
            return ("expected '->' before the return type annotation", len(original) - len(stripped_after), (return_type, "-> " + return_type))

    # parameters with no '=' or ':' after them, as in 'def f(x) (x, x)' or 'def -self ...'
    if (
        re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def[ \t]+" + def_signature + r"[ \t]+\Z", line_before, re.U)
        and re.match(r"[^\s=:{]", stripped_after)
        and not stripped_after.startswith("->")
    ):
        return ("expected '=' or ':' after the function's parameters", len(stripped_before))

    # a return type annotation with no '=' or ':' after it, as in 'def f(x) -> int ...'
    if (
        re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def[ \t]+" + def_signature + r"[ \t]*->[ \t]*[^\W\d][\w.]*(?:\[[^\]]*\])?[ \t]+\Z", line_before, re.U)
        and re.match(r"\.\.\.|[^\s=:{\[.]", stripped_after)
    ):
        return ("expected '=' or ':' after the return type annotation", len(stripped_before))

    # a statement lambda without '=>', as in 'def (x) print(x)', or without '->' before its return type annotation, as
    #  in 'def (x) int => x'
    #  (but not at the start of a statement, where it's an operator function definition, as in 'def (x) <+> (y) = ...')
    lambda_match = re.search(r"(?:[=(\[{,:]|=>|[^\w.](?:return|yield|in|else|and|or|not))[ \t\x0c]*def[ \t]*\((?:[^()]|\([^()]*\))*\)", full_line, re.U)
    if lambda_match and line_start + lambda_match.end() <= endpoint:
        rest = full_line[lambda_match.end():]
        stripped_rest = rest.lstrip(" \t\x0c")
        if stripped_rest.startswith("->"):
            type_match = re.match(r"->[ \t]*[^\W\d][\w.]*(?:\[[^\]]*\])?[ \t]*", stripped_rest, re.U)
            if type_match and not stripped_rest[type_match.end():].startswith("=>") and re.match(r"[^\s=:]", stripped_rest[type_match.end():]):
                return ("expected '=>' after the statement lambda's return type annotation", line_start + lambda_match.end() + len(rest) - len(stripped_rest) + len(type_match.group(0).rstrip(" \t")))
        elif stripped_rest.startswith("=>") or not re.match(r"[^\s=:]", stripped_rest):
            pass
        elif rest != stripped_rest:
            return_type_match = re.match(r"([^\W\d][\w.]*)(?:\[[^\]]*\])?[ \t]*=>", stripped_rest, re.U)
            if return_type_match:
                return_type = return_type_match.group(1)
                return ("expected '->' before the return type annotation", line_start + lambda_match.end() + len(rest) - len(stripped_rest), (return_type, "-> " + return_type))
            return ("expected '=>' after the statement lambda's parameters", line_start + lambda_match.end())

    # an implicit partial without an attribute, as in 'x |> .(args)' or 'x |> . |> f'
    if re.search(r"(?:\|[*?]{0,3}>|<[*?]{0,3}\|)[ \t\x0c]*\.\Z", stripped_before) and re.match(r"[(|<)\],]|\Z", stripped_after):
        return ("expected an attribute name after '.' (an implicit partial looks like '.attr' or '.method(args)')", len(stripped_before))

    # parentheses that aren't a call around '**' or a mix of named and unnamed items, as in '(*args, **kwargs)' or
    #  '(x=1, 2)' (where the parser stops after them)
    #  (only when nothing comes after them, since '(*args, **kwargs) f(*args)' is more likely a lambda missing its '=>')
    if stripped_before.endswith(")") and re.match(r"[)\]},:]|\n|\Z", stripped_after):
        paren_open = opening_bracket(original, len(stripped_before) - 1)
        paren_prefix = original[:paren_open].rstrip(" \t\x0c") if paren_open is not None else None
        is_call = paren_prefix is not None and re.search(r"[\w)\]}$" + unwrapper + r"]\Z", paren_prefix) and not re.search(r"(?:^|[^\w.])(?:" + "|".join(hard_keywords) + r")\Z", paren_prefix, re.U)
        if paren_open is not None and original[paren_open] == "(" and not is_call:
            items = [item.strip(" \t\x0c\n") for item in split_top_level(original[paren_open + 1:len(stripped_before) - 1], ",")]
            items = [item for item in items if item]
            named = [bool(re.match(r"[^\W\d]\w*[ \t\x0c]*=(?![=>])", item, re.U)) for item in items]
            if any(item.startswith("**") for item in items):
                return ("'**' can only unpack into a call or a dict", paren_open)
            if any(named) and not all(named):
                return ("an anonymous namedtuple needs a name for every item (as in '(x=1, y=2)')", paren_open)

    # a 'case def' case without '=' or ':', as in 'case(0) 1'
    if (
        re.match(r"case[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]+\Z", line_before)
        and re.match(r"[\w(\[{" + strwrapper + "]", stripped_after, re.U)
        and not re.match(r"(?:" + "|".join(pattern_keywords) + r")\b", stripped_after)
    ):
        line_indent_width = indentation_of(full_line)
        for _, header_line in previous_lines(original, endpoint):
            if indentation_of(header_line) < line_indent_width:
                if re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*case[ \t]+def\b", strip_line(header_line)):
                    return ("expected '=' or ':' after the case's patterns", len(stripped_before))
                break

    # a 'case def' case without 'case', as in '(n) = n' under 'case def f:'
    case_patterns_match = re.match(r"\((?:[^()]|\([^()]*\))*\)(?=[ \t]*(?:=(?![=>])|:))", stripped_after)
    if not line_before.strip() and case_patterns_match:
        header = enclosing_header(original, endpoint)
        if header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*case[ \t]+def\b", strip_line(header[1])):
            case_patterns = case_patterns_match.group(0)
            return ("expected 'case' before the case's patterns (as in 'case(...) = ...')", len(original) - len(stripped_after), (case_patterns, "case" + case_patterns))

    # a 'case def' case with nothing after its '=', as in 'case(0) =' followed by the next case (or a match expression's
    #  case, as in 'case 0 =')
    if not line_before.strip():
        prev = next(previous_lines(original, endpoint), None)
        prev_code = None if prev is None else strip_comment(strip_line(prev[1]))
        if (
            prev_code is not None
            and (
                re.match(r"case[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*=\Z", prev_code)
                or case_equals_index(prev_code) == len(prev_code) - 1 and in_match_expr(original, prev[0])
            )
            and indentation_of(full_line) <= indentation_of(prev[1])
        ):
            prev_start, prev_line = prev
            return ("expected an expression after '='", prev_start + len(prev_line) - len(strip_line(prev_line)) + len(prev_code) - 1)

    # anything else in the block of a 'case def', as in 'x = 1' under 'case def f:'
    if not line_before.strip() and strip_comment(strip_line(full_line)) and in_case_def(original, endpoint):
        return ("a 'case def' can only contain cases ('case(...) = ...') and type signatures ('type(...) -> <type>'), after its docstring", True)

    # a 'case data' without its name followed by anything else, as in 'case data:' followed by a docstring (as long as
    #  it isn't a 'case' of a 'match', whose pattern can be the name 'data')
    if not line_before:
        header = enclosing_header(original, endpoint)
        if header is not None and re.match(r"case[ \t]+data[ \t]*[:\[]", strip_line(header[1])):
            outer = enclosing_header(original, header[0])
            if outer is None or not re.match(r"(?:match|case)\b", strip_line(outer[1])):
                header_start, header_line = header
                data_start = header_start + len(header_line) - len(strip_line(header_line)) + strip_line(header_line).index("data")
                return ("expected a name after 'data'", data_start + len("data"))

    # the variants of a 'case data' without its 'case', as in 'data Shape:' followed by 'case Circle(r: float)', which is
    #  a union
    if re.match(r"case[ \t]+[A-Za-z_]\w*[ \t]*\(", line_before):
        header = enclosing_header(original, endpoint)
        #  (or without its name, as in 'case data:')
        if header is not None and re.match(r"case[ \t]+data[ \t]*[:\[]", strip_line(header[1])):
            header_start, header_line = header
            data_start = header_start + len(header_line) - len(strip_line(header_line)) + strip_line(header_line).index("data")
            return ("expected a name after 'data'", data_start + len("data"))
        header_match = None if header is None else re.match(r"data[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?[ \t]*:", strip_line(header[1]), re.U)
        if header_match:
            header_start, header_line = header
            data_start = header_start + len(header_line) - len(strip_line(header_line))
            return (
                "expected 'union' rather than 'data' to define a type whose variants are in its block (as in 'union Shape:' with a 'data Variant(fields)' line for each one)",
                data_start,
                ("data", "union"),
            )

    # a 'case def' case without its patterns, as in 'case = []' under 'case def f:'
    if re.match(r"case[ \t]*\Z", line_before) and re.match(r"(?:=(?![=>])|:(?!=))", stripped_after):
        header = enclosing_header(original, endpoint)
        if header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*case[ \t]+def\b", strip_line(header[1])):
            return ("expected the case's patterns after 'case' (as in 'case(...) = ...')", len(stripped_before))

    # a 'case' block of 'case def' cases without its 'def', as in 'case f:' followed by 'case(0) = 1'
    if re.match(r"case[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*\Z", line_before) and re.match(r"=(?![=>])", stripped_after):
        missing_def = case_block_missing_def(original, endpoint)
        if missing_def is not None:
            return missing_def

    # a method definition without the method's name, as in 'def MyClass.(self):'
    method_match = re.search(r"(?:^|[^\w.])def[ \t]+([^\W\d][\w.]*\.)\Z", stripped_before, re.U)
    if method_match and re.match(r"[(\[]", stripped_after):
        return ("expected a method name after '" + method_match.group(1) + "'", len(stripped_before))

    # a type parameter without a name, as in 'class A[: str]'
    type_param_match = re.search(r"(?:^|[^\w.])(?:def|class|data|type)[ \t]+[^\W\d][\w.]*\[(?:[^\[\]]*,)?[ \t]*:\Z", stripped_before, re.U)
    if type_param_match:
        return ("expected a type parameter before ':'", len(stripped_before) - 1)

    # a statement that starts with a type annotation, as in ': List[str] = []'
    if re.match(r":(?!=)[ \t]*[^\W\d][\w.]*(?:[ \t]*\[[^\n]*\])?[ \t]*(?:=(?![=>])|\Z)", strip_comment(strip_line(full_line)), re.U) and line_loc_of(original, endpoint) is not None:
        return ("expected a name before ':'", line_loc_of(original, endpoint))

    # a backslash without a name after it, as in '\ = 5' (for '\data = 5')
    if stripped_before.endswith("\\") and not re.match(r"[^\W\d]", after, re.U):
        return ("expected a name after '\\' (as in '\\data')", len(stripped_before) - 1)

    # an infix call without its first argument, as in 'case(`isinstance` int)'
    infix_match = re.match(r"`[ \t]*([^\W\d][\w.]*)[ \t]*`", stripped_after, re.U)
    if infix_match and re.search(r"[(\[{,:=][ \t\x0c]*\Z", stripped_before):
        return ("expected an argument before '`" + infix_match.group(1) + "`' (an infix call looks like 'a `f` b')", len(original) - len(stripped_after))

    # a 'for' without 'in', as in 'for x xs:'
    for_target = r"(?:[^\W\d][\w.]*(?:\([^()]*\))?|\([^()]*\)|\[[^\[\]]*\])"
    for_match = re.search(r"(?:^|[^\w.])for[ \t]+(" + for_target + r"(?:[ \t]*,[ \t]*" + for_target + r")*)[ \t]+\Z", before, re.U)
    if for_match and not re.match(r"in\b", stripped_after) and re.match(r"[\w(\[{" + strwrapper + "]", stripped_after, re.U) and not re.match(r"(?:" + "|".join(hard_keywords) + r")\b", stripped_after):
        if re.match(r"of[ \t]", stripped_after):
            return ("use 'in' instead of 'of' in a 'for' loop ('for " + for_match.group(1) + " in ...')", len(stripped_before), ("of", "in"))
        return ("expected 'in' after 'for " + for_match.group(1) + "'", len(stripped_before))

    # an assignment expression without a name, as in '( := 1)'
    if stripped_after.startswith(":=") and re.search(r"[(\[{,][ \t\x0c]*\Z", stripped_before):
        return ("expected a name before ':='", len(original) - len(stripped_after))

    # an infix call without a function, as in 'a `` b'
    if stripped_before.endswith("`") and stripped_after.startswith("`"):
        return ("expected a function between the '`'s (an infix call looks like 'a `f` b')", len(original) - len(stripped_after))

    # an unmatched '`', as in 'a `f b' (pairing them up from the end of the line, so the unmatched one is the first)
    line_code = strip_comment(full_line)
    if line_code.count("`") % 2 == 1:
        return ("unmatched '`' (an infix call looks like 'a `f` b')", line_start + line_code.index("`"))

    # partial application without a function, as in 'x = $(1)', or iterator slicing without an iterable, as in 'x = $[1:]'
    if expression_start_re.search(before):
        if re.match(r"\$[ \t]*\(", stripped_after):
            return ("expected a function before '$' (partial application looks like 'f$(x)')", len(original) - len(stripped_after))
        if re.match(r"\$[ \t]*\[", stripped_after):
            return ("expected an iterable before '$[' (iterator slicing looks like 'xs$[1:]')", len(original) - len(stripped_after))

    if stripped_before.endswith("$") and expression_start_re.search(stripped_before[:-1]) and re.match(r"[ \t]*[(\[]", after):
        if after.lstrip(" \t").startswith("("):
            return ("expected a function before '$' (partial application looks like 'f$(x)')", len(stripped_before) - 1)
        return ("expected an iterable before '$[' (iterator slicing looks like 'xs$[1:]')", len(stripped_before) - 1)

    # 'data' without a name, as in 'data (x)' with a 'from' or ':' after it, 'data (x: int)', 'data [T](x: T)', or
    # 'data from Tree'
    data_line = strip_line(full_line)
    if re.match(r"data[ \t]*\([^()]*\)[ \t]*(?:from\b|:)|data[ \t]+(?:\[|from\b)", data_line) or (
        # (a field with a type annotation can't be in a call of something named 'data')
        re.match(r"data[ \t]*\((?:[^()]*,)?[ \t\x0c]*\*{0,2}[^\W\d]\w*[ \t]*:(?!=)", data_line, re.U)
        and not re.search(r"(?:^|[^\w.])lambda\b", data_line, re.U)
    ):
        return ("expected a name after 'data'", False)

    # 'not' right after an expression, as in 'if x not None:' (for 'if x is not None:')
    not_match = re.search(r"([\w)\]}" + unwrapper + r"])[ \t]+(not)[ \t]+\Z", before, re.U)
    if (
        not_match
        and not re.match(r"in\b", stripped_after)
        and not re.search(r"(?:^|[^\w.])(?:" + "|".join(hard_keywords + ("match", "case")) + r")\Z", before[:not_match.end(1)], re.U)
    ):
        return ("'not' can't come right after an expression (use 'is not' or 'not in')", not_match.start(2))

    # 'match' without a value, as in 'match :', or without a pattern, as in 'match in x:'
    if re.match(r"[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*(?:\n|\Z)", after):
        if re.match(r"match[ \t]*:", line_before):
            return ("expected an expression after 'match'", len(stripped_before) - 1)
        in_match = re.match(r"match([ \t]+)in\b", line_before)
        if in_match:
            return ("expected a pattern after 'match'", line_loc_of(original, endpoint) + in_match.start(1))

    # empty type parameters, as in 'def f[](x: T) = x'
    if re.search(r"(?:^|[^\w.])(?:def|class|data|type)[ \t]+[^\W\d]\w*\[\Z", before, re.U) and stripped_after.startswith("]"):
        return ("expected type parameters between '[' and ']'", len(stripped_before))

    # 'import' without 'from', as in 'typing import List' (for 'from typing import List')
    module_match = re.match(r"(?:lazy[ \t]+)?([\w.]+)[ \t]+\Z", line_before, re.U) if re.match(r"import\b", stripped_after) else None
    module_loc = None if module_match is None else line_loc_of(original, endpoint) + module_match.start(1)
    if module_match is None and re.match(r"lazy[ \t]+\Z", line_before):
        module_match = re.match(r"([\w.]+)[ \t]+import\b", stripped_after, re.U)
        module_loc = len(original) - len(stripped_after)
    if module_match and module_match.group(1) not in hard_keywords + other_statement_words:
        return ("expected 'from' before '" + module_match.group(1) + "' (as in 'from " + module_match.group(1) + " import ...')", module_loc)

    # a name after a data type's name, as in 'data Empty Tree' (for 'data Empty from Tree')
    if re.match(r"data[ \t]+[^\W\d]\w*[ \t]+\Z", line_before, re.U) and re.match(r"(?!from\b)[^\W\d]", stripped_after, re.U):
        return ("expected '(', 'from', or ':' after the data type's name", len(stripped_before))

    # 'final' without '=', as in 'final x 1'
    final_match = re.match(r"final[ \t]+([^\W\d]\w*)[ \t]*\Z", line_before, re.U)
    if final_match and re.match(r"[^\s=:]", stripped_after):
        return ("expected '=' after 'final " + final_match.group(1) + "' (as in 'final " + final_match.group(1) + " = 1')", len(stripped_before))

    #  (including in a 'case def' type signature, as in 'type(x: int) int')
    if re.match(r"type[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]+\Z", line_before):
        return_type_match = re.match(r"([^\W\d][\w.]*)[ \t]*(?:\[[^\]\n]*\])?[ \t]*(?:\n|\Z)", stripped_after, re.U)
        header = enclosing_header(original, endpoint)
        if return_type_match and header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*case[ \t]+def\b", strip_line(header[1])):
            return_type = return_type_match.group(1)
            return ("expected '->' before the return type annotation", len(original) - len(stripped_after), (return_type, "-> " + return_type))

    # a value without '=' after 'global' or 'nonlocal' names, as in 'global x 1'
    global_match = re.match(r"((?:global|nonlocal)[ \t]+[^\W\d]\w*(?:[ \t]*,[ \t]*[^\W\d]\w*)*)[ \t]+\Z", line_before, re.U)
    if global_match and re.match(r"[\d(\[{" + strwrapper + "-]", stripped_after):
        return ("expected '=' after '" + global_match.group(1) + "'", len(stripped_before))

    # type parameters without ',' or ':' between them, as in 'def f[T U]' or 'class A[T int]', or with nothing after
    #  a ':', as in 'class A[T: ]'
    type_params_re = r"(?:(?:async|addpattern|copyclosure|recursive|match|case)[ \t]+)*(?:def|class|data|type)[ \t]+[^\W\d][\w.]*[ \t]*\[(?:[^\[\]]*,)?[ \t]*(\*{0,2})([^\W\d]\w*)"
    type_param_match = re.match(type_params_re + r"[ \t]+\Z", line_before, re.U)
    second_match = re.match(r"[^\W\d][\w.]*", stripped_after, re.U)
    if type_param_match and second_match:
        # (only a plain type parameter can have a bound, unlike '*Ts' and '**P')
        if second_match.group(0) in builtin_type_names and not type_param_match.group(1):
            return ("expected ':' between the type parameter '" + type_param_match.group(2) + "' and its bound", len(stripped_before))
        return ("expected ',' between type parameters", len(stripped_before))
    if re.match(type_params_re + r"[ \t]*:[ \t]*\Z", line_before, re.U) and re.match(r"[,\]]", stripped_after):
        return ("expected a bound after ':' (as in '[T: int]')", len(stripped_before) - 1)

    # names without commas between them, as in 'global a b'
    if re.match(r"(?:global|nonlocal)[ \t]+[^\W\d]\w*(?:[ \t]*,[ \t]*[^\W\d]\w*)*[ \t]+\Z", line_before, re.U) and re.match(r"[^\W\d]", stripped_after, re.U):
        return ("expected ',' between names", len(stripped_before))

    # a keyword with nothing after it before a ',', as in 'except , ValueError:'
    kwd_match = re.search(r"(?:^|[^\w.])(except|return|assert|yield|del|raise|in|for|if|import)\Z", stripped_before, re.U)
    if kwd_match and stripped_after.startswith(","):
        what = "an exception" if kwd_match.group(1) == "except" else "a name" if kwd_match.group(1) == "import" else "an expression"
        return ("expected " + what + " after '" + kwd_match.group(1) + "'", len(original) - len(stripped_after))

    # 'for' without a target, as in '[x for  in xs]'
    for_match = re.search(r"(?:^|[^\w.])for[ \t\x0c]+(in)\b", top_level_text(original[line_start:line_end]) if unclosed_bracket(original, endpoint) is None else original[unclosed_bracket(original, endpoint):line_end], re.U)
    if for_match:
        return ("expected a name between 'for' and 'in'", False)

    # a data type's fields with a name after them, as in 'data Leaf(item) Tree' (for 'data Leaf(item) from Tree')
    if re.match(r"data[ \t]+[^\W\d]\w*[ \t]*(?:\[[^\]]*\])?[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]+\Z", line_before, re.U) and re.match(r"(?!from\b)[^\W\d]", stripped_after, re.U):
        return ("expected 'from' or ':' after the data type's fields", len(stripped_before))

    # 'except' without an exception type, as in 'except as err:'
    if re.match(r"except[ \t]*\Z", line_before) and re.match(r"as\b", stripped_after):
        return ("expected an exception type between 'except' and 'as'", len(original) - len(stripped_after))

    # a dict item without a key, as in '{: 1}'
    key_colon_match = re.search(r"\{[ \t\x0c]*(:)\Z", stripped_before)
    if key_colon_match and not stripped_after.startswith((":", "}")):
        return ("expected a key before ':'", key_colon_match.start(1))

    # 'from' without a module, as in 'from import x'
    if re.match(r"(?:lazy[ \t]+)?from[ \t]*\Z", line_before) and re.match(r"import\b", stripped_after):
        return ("expected a module after 'from'", len(original) - len(stripped_after))

    # a parameter without a name, as in 'def f(: int)', or a parameter's ':' without a type annotation, as in 'def f(x: )'
    #  (where the parser stops either before the ':' or after it)
    colon_loc = None
    if re.search(r"[(,][ \t\x0c]*\Z", stripped_before) and re.match(r":(?![=:])", stripped_after):
        colon_loc = len(original) - len(stripped_after)
    colon_match = re.search(r"[(,][ \t\x0c]*(:)\Z", stripped_before)
    if colon_match:
        colon_loc = colon_match.start(1)
    if colon_loc is not None:
        open_index = unclosed_bracket(original, colon_loc)
        if is_param_list(original, open_index):
            return ("expected a parameter before ':'", colon_loc)
    if re.search(r"[^:]:\Z", stripped_before) and re.match(r"[,)]", stripped_after):
        open_index = unclosed_bracket(original, endpoint)
        if is_param_list(original, open_index):
            return ("expected a type annotation after ':'", len(stripped_before) - 1)

    # 'from' without 'import', as in 'from typing List'
    if re.match(r"(?:lazy[ \t]+)?from[ \t]+\.*[\w.]*[ \t]+\Z", line_before, re.U) and re.match(r"(?!import\b)[^\W\d]", stripped_after, re.U):
        return ("expected 'import' after the module in 'from ... import ...'", len(original) - len(stripped_after))

    # 'addpattern', 'copyclosure', or 'recursive' without 'def', as in 'addpattern f(0) = 1'
    kwd_match = re.match(r"(addpattern|copyclosure|recursive)[ \t]+(?!(?:async|def|match|case|addpattern|copyclosure|recursive)\b)[^\W\d]\w*[ \t]*[(=]", strip_line(full_line), re.U)
    if kwd_match:
        kwd = kwd_match.group(1)
        return ("expected 'def' after '" + kwd + "' (as in '" + kwd + " def f(...) = ...')", False, (kwd, kwd + " def"))

    # 'async' before something it can't go before, as in 'async x = 1'
    if re.match(r"async[ \t]*\Z", line_before) and not re.match(r"(?:def|for|with|match|addpattern|copyclosure|recursive|case)\b|=(?!=)", stripped_after):
        return ("'async' has to come right before 'def', 'for', or 'with'", False)

    # 'global' or 'nonlocal' without any names
    kwd_match = re.match(r"(global|nonlocal)[ \t]*\Z", strip_comment(line_before))
    if kwd_match and not re.match(r"[^\W\d]", strip_comment(original[endpoint:line_end]).strip(), re.U):
        return ("expected a name after '" + kwd_match.group(1) + "'", False)

    # keywords used as names
    word_before = re.search(r"\w*\Z", before, re.U).group(0)
    word_after = re.match(r"\w*", after, re.U).group(0)
    word = word_before + word_after
    before_word = before[:len(before) - len(word_before)]
    #  (or, for keywords that come after an expression, a missing expression, as in '[ for x in xs]' or '{k:  for k in ks}')
    if word_after and word in ("for", "if", "else", "in", "is", "and", "or") and (
        re.search(r"(?:\(\||[(\[{,])[ \t\x0c]*\Z", before_word)
        or re.search(r"(?<!:):[ \t\x0c]*\Z", before_word) and original[unclosed_bracket(original, len(before_word)) or 0] == "{"
    ):
        return ("expected an expression before '" + word + "'", len(before_word))
    if word_after and word == "as" and re.search(r"(?:^|[^\w.])import[ \t\x0c]*\Z", before_word, re.U):
        return ("expected something to import before 'as'", len(before_word))
    if word_after and word in ("for", "if", "else", "in", "is", "and", "or", "as"):
        kwd_before_match = re.search(r"(?:^|[^\w.])(in|is|not|and|or|if|elif|while|return|assert)[ \t\x0c]*\Z", before_word, re.U)
        if kwd_before_match and not (kwd_before_match.group(1) == "not" and word in ("in", "is")) and not (kwd_before_match.group(1) == "is" and word == "not"):
            return ("expected an expression after '" + kwd_before_match.group(1) + "'", len(before_word))
        stripped_before_word = before_word.rstrip(" \t\x0c")
        prev_op = next((prev_op for prev_op in operand_ops if stripped_before_word.endswith(prev_op)), None)
        if prev_op is not None and prev_op not in ("~", "::") and not (prev_op == "->" and word == "def"):
            return ("expected an expression after '" + prev_op + "'", len(before_word))
    if word_after and word in simple_statement_keywords and not re.match(r"[ \t]*=(?!=)", after[len(word_after):]):
        message = statement_in_expression_message(original, len(before_word), word)
        if message is not None:
            return message
    if word_after and word in non_expr_keywords and name_position_re.search(before_word):
        if re.search(r"(?:->|=>)[ \t]*\Z", before_word) and word not in ("if", "in", "is", "and", "or", "else", "for", "as"):
            return ("'" + word + "' starts a statement, so it needs a statement lambda ('def (args) => ...')", False)
        return ("'" + word + "' is a keyword, so it can't be used as a name", False)
    kwd_match = hard_keyword_at_end_re.search(stripped_before)
    if kwd_match and re.match(r"[ \t]*=(?!=)", after):
        return ("'" + kwd_match.group(1) + "' is a keyword, so it can't be used as a name", False)
    kwd_match = hard_keyword_assign_re.match(line_before)
    if kwd_match:
        return ("'" + kwd_match.group(1) + "' is a keyword, so it can't be used as a name", False)

    # invalid digits in hexadecimal, octal, and binary literals, as in '0b102'
    #  (only where the parser stopped inside the literal, since, e.g., '0x' alone is '0 * x', an implicit coefficient)
    num_match = re.match(r"0([xXoObB])\w*\Z", word)
    if num_match and word_before and word_after and not before_word.endswith(".") and not re.match(r"0(?:[xX](?:_?[0-9a-fA-F])+|[oO](?:_?[0-7])+|[bB](?:_?[01])+)\Z", word):
        kind = {"x": "hexadecimal", "o": "octal", "b": "binary"}[num_match.group(1).lower()]
        # (Python 2's long integer suffix, as in '0x1FL')
        if word[-1] in "lL" and re.match(r"0(?:[xX](?:_?[0-9a-fA-F])+|[oO](?:_?[0-7])+|[bB](?:_?[01])+)\Z", word[:-1]):
            return ("integers can't have an '" + word[-1] + "' suffix (use '" + word[:-1] + "')", endpoint, (word, word[:-1]))
        # (pointing at the invalid digit, where the parser stopped)
        return ("invalid " + kind + " literal '" + word + "'", endpoint)

    # '=' in a condition, as in 'if x = 1:'
    if (
        block_keyword_of(full_line) in ("if", "elif", "while")
        and re.match(r"=(?!=)", stripped_after)
        and not re.search(r"[=!<>:+\-*/%&|^@~.]\Z", stripped_before)
    ):
        return ("use '==' to check for equality in a condition (or ':=' to assign a value and check it)", False)

    # an operator section with both operands left out, as in '(.+.)', for an operator function like '(+)'
    for both_match in both_operands_section_re.finditer(full_line):
        if both_match.start() <= endpoint - line_start <= both_match.end():
            op_func = "(" + re.sub(r"[ \t]+", " ", both_match.group(2)) + ")"
            return (
                "an operator function with both operands left out is written '" + op_func + "', not '" + both_match.group(1) + "'",
                line_start + both_match.start(),
                (both_match.group(1), op_func),
            )

    # operators that don't exist, like '|>>' or an undeclared custom operator
    unknown_op = unknown_op_message(original, endpoint)
    if unknown_op is not None:
        return unknown_op

    # operators from other languages
    if stripped_before.endswith("&") and after.startswith("&"):
        return ("use 'and' instead of '&&'", False, ("&&", "and"))
    if stripped_before.endswith("|") and after.startswith("|"):
        return ("use 'or' instead of '||'", False, ("||", "or"))
    if re.match(r"![\w(]", stripped_after, re.U) and (not line_before.strip() or prefix_position_re.search(stripped_before)):
        return ("use 'not' instead of '!'", False, ("!", "not"))
    if stripped_before.endswith("==") and after.startswith("="):
        return ("use '==' (or 'is') instead of '==='", False, ("===", "=="))
    if before.endswith("<") and after.startswith(">") and not before.endswith("<<"):
        return ("use '!=' instead of '<>'", False, ("<>", "!="))
    # a stray '=' after an operator or a ':', as in 'x = = 1', 'x += = 1', 'x: = 1', or '(n : = 10)'
    if re.match(r"=(?!=)", stripped_after):
        if stripped_before.endswith(":") and not stripped_before.endswith("::"):
            open_index = unclosed_bracket(original, len(stripped_before))
            in_header = open_index is not None and original[open_index] == "(" and def_header_re.search(original[:open_index])
            if open_index is not None and original[open_index] == "(" and not in_header:
                return ("use ':=' (with no space in it) for an assignment expression", False, (original[len(stripped_before) - 1:endpoint + 1], ":="))
            if in_header or open_index is None and re.match(r"[^\W\d][\w.]*[ \t]*:\Z", line_before.rstrip(" \t"), re.U):
                return ("expected a type annotation after ':'", False)
            if open_index is not None and original[open_index] == "{":
                return ("expected an expression after ':'", False)
        message = missing_operand_message(stripped_before)
        # (including at the end of a chained assignment, as in 'x = 1 =')
        if message is None and no_operand_re.match(stripped_after[1:]):
            message = "expected an expression after '='"
        if message is not None:
            return message, False

    # ':=' where only '=' works, as in 'x := 1' as a statement or 'def f(x := 1)'
    if stripped_after.startswith(":=") and re.search(r"[\w)\]]\Z", stripped_before, re.U):
        open_index = unclosed_bracket(original, len(stripped_before))
        if open_index is None and re.match(r"[^\W\d][\w.]*[ \t]*\Z", line_before, re.U):
            return ("use '=' to assign a variable (':=' is for assigning inside an expression)", False, (":=", "="))
        if open_index is not None and original[open_index] == "(" and def_header_re.search(original[:open_index]):
            return ("use '=' to give a parameter a default value", False, (":=", "="))
        if open_index is None:
            return ("an assignment expression with ':=' has to be in parentheses here", False)

    incdec_match = incdec_re.search(stripped_before)
    if incdec_match and no_operand_re.match(after):
        op = incdec_match.group(2)[0]
        if incdec_match.group(1)[0] in ")]":
            return ("use 'x " + op + "= 1' instead of 'x" + op + op + "'", False)
        target = incdec_match.group(1)
        return ("use '" + target + " " + op + "= 1' instead of '" + target + op + op + "'", False, (target + op + op, target + " " + op + "= 1"))
    if re.search(r"(?:^|[^\w])else[ \t]+\Z", line_before, re.U) and re.match(r"if\b", stripped_after):
        return ("use 'elif' instead of 'else if'", False, ("else if", "elif"))
    if c_conditional_re.search(full_line):
        return (c_conditional_message, False)
    if stripped_after.startswith(("->", "=>")) and re.search(r"\blambda\b(?!.*:)", line_before):
        return ("use either 'lambda x: ...' or 'x -> ...' (or 'x => ...'), not both", False)
    # (looking at the whole line, since where in it the parser stops can vary)
    line_text = strip_line(full_line)
    funcdef_match = named_funcdef_start_re.match(line_text)
    if funcdef_match:
        params_close = closing_bracket(line_text, funcdef_match.end(), len(line_text))
        if params_close is not None and arrow_after_params_re.match(line_text, params_close + 1):
            return ("use '=' instead of '=>' in an assignment function ('def " + funcdef_match.group(1) + "(...) = ...')", False, ("=>", "="))
    section = unparenthesized_section(strip_comment(line_text))
    if section is not None:
        return ("an operator implicit partial needs its own parentheses (" + quoted_section(section) + ")", False)
    if stripped_after.startswith("=>") and block_keyword_of(full_line) == "case":
        if in_case_def(original, endpoint):
            return ("use '=' instead of '=>' after a 'case def' case's patterns ('case(<patterns>) = <result>')", False, ("=>", "="))
        if in_match_expr(original, endpoint):
            return ("use '=' instead of '=>' after a case pattern in a match expression ('case <pattern> = <result>')", False, ("=>", "="))
        return ("use ':' instead of '=>' after a case pattern ('case <pattern>: <result>')", False, (before[len(stripped_before):] + "=>", ":"))
    message = lambda_params_message(stripped_before, stripped_after)
    if message is None:
        # (the parser can also stop inside the parameters, as in '(a: int) => a')
        close_index = closing_bracket(original, endpoint, line_end)
        if close_index is not None:
            message = lambda_params_message(original[:close_index + 1], original[close_index + 1:].lstrip(" \t\x0c"))
    if message is not None:
        return message, False

    # an 'else' after a comprehension's 'if'
    if re.match(r"else\b", stripped_after):
        open_index = unclosed_bracket(original, endpoint)
        if open_index is not None and comprehension_if_re.search(top_level_text(original[open_index + 1:endpoint])):
            return ("a comprehension's 'if' can't have an 'else' (to choose between two values for each item, put 'a if cond else b' before the 'for')", False)

    # lambda parameters (which have to be, with a '**') without '=>', as in '(*args, **kwargs) f(*args)'
    if stripped_before.endswith(")") and re.match(r"[\w(\[{" + strwrapper + "]", stripped_after, re.U):
        params_open = opening_bracket(stripped_before, len(stripped_before) - 1)
        if params_open is not None and stripped_before[params_open] == "(" and not re.search(r"[\w)\]}" + unwrapper + r"][ \t]*\Z", stripped_before[:params_open], re.U):
            if any(re.match(r"[ \t\x0c]*\*\*[^\W\d]", param, re.U) for param in split_top_level(stripped_before[params_open + 1:-1], ",")):
                return ("expected '=>' after the lambda's parameters", len(stripped_before))

    # an 'else' without an 'if', as in 'x = a else b'
    if re.match(r"else\b(?![ \t]*:)", stripped_after):
        open_index = unclosed_bracket(original, endpoint)
        item = top_level_text(original[open_index + 1:endpoint]).split(",")[-1] if open_index is not None else top_level_text(line_before)
        if not re.search(r"(?:^|[^\w.])(?:if|match|case|for|while|try|except|else)\b", item, re.U):
            return ("expected 'if' before 'else' (a conditional expression looks like 'a if cond else b')", len(original) - len(stripped_after))

    # a conditional expression without its value, as in 'x = if y else 2', or with a ':', as in 'f = x => if x: 1 else: 2'
    #  (where the parser stops at the 'else' or after the ':')
    cond_before = stripped_before[:-1] if stripped_before.endswith(":") and not stripped_before.endswith("::") else stripped_before
    if cond_before is not stripped_before or re.match(r"else\b", stripped_after):
        cond_match = re.search(
            r"(?:[=(\[{,]|=>|->|(?<![\w.])(?:return|yield))[ \t\x0c]*(if)\b((?:(?!(?<![\w.])(?:if|then|else|for|lambda)\b)[^\n:])*)\Z",
            cond_before,
            re.U,
        )
        if cond_match and cond_match.group(2).strip(" \t\x0c"):
            if cond_before is not stripped_before:
                message = "a conditional expression uses 'then' rather than ':' (as in 'if cond then a else b', or 'a if cond else b')"
                value_match = re.match(r"([^\n\x0c:]+?)[ \t]+else[ \t]*:", stripped_after)
                if value_match:
                    return (
                        message,
                        len(cond_before),
                        (
                            original[cond_match.start(1):len(original) - len(stripped_after) + value_match.end()],
                            "if " + cond_match.group(2).strip(" \t\x0c") + " then " + value_match.group(1).strip() + " else",
                        ),
                    )
                return (message, len(cond_before))
            return (
                "expected 'then' and a value after the condition (a conditional expression looks like 'if cond then a else b' or 'a if cond else b')",
                len(stripped_before),
            )

    # a Coconut-style conditional expression without its 'else' in brackets, as in '(if a then b' followed by more on the
    #  next line (where the parser stops at the start of that line)
    open_index = unclosed_bracket(original, endpoint)
    if open_index is not None:
        item = top_level_text(original[open_index + 1:endpoint]).split(",")[-1]
        then_count = len(re.findall(r"(?:^|[^\w.])then\b", item, re.U))
        if then_count > len(re.findall(r"(?:^|[^\w.])else\b", item, re.U)) and re.search(r"(?:^|[^\w.])if\b", item, re.U):
            if re.search(r"(?:^|[^\w.])then\Z", stripped_before, re.U):
                return ("expected an expression after 'then'", len(stripped_before) - len("then"))
            if not re.match(r"else\b", stripped_after):
                return ("expected 'else' after 'if ... then ...' (a conditional expression looks like 'if cond then a else b')", len(stripped_before))

    # an attribute access without the attribute's name, as in 'self. = x'
    if re.search(r"(?:(?<![\w.])[^\W\d]\w*|[)\]])\.\Z", stripped_before, re.U) and re.match(r"[=)\]},:;]|\n|\Z", stripped_after):
        return ("expected an attribute name after '.'", len(stripped_before) - 1)
    #  (or an implicit partial without its attribute, as in 'f(key=.)' or '[., 1]')
    if re.search(r"(?:[\[{,]|(?<![=!<>:+\-*/%&|^@])=)[ \t\x0c]*\.\Z", stripped_before) and re.match(r"[,)\]}]", stripped_after):
        return ("expected an attribute name after '.' (an implicit partial looks like '.attr' or '.method(args)')", len(stripped_before) - 1)

    # a method definition without the class's name, as in 'def .method(self):'
    if re.search(r"(?:^|[^\w.])def[ \t]+\Z", before, re.U) and re.match(r"\.[^\W\d]\w*", stripped_after, re.U):
        return ("expected a name before '" + re.match(r"\.[^\W\d]\w*", stripped_after, re.U).group(0) + "'", len(original) - len(stripped_after))

    # a conditional expression without its 'else' in brackets, as in '(a if cond)'
    if stripped_after[:1] in (")", "]", "}", ","):
        open_index = unclosed_bracket(original, endpoint)
        if open_index is not None:
            item = top_level_text(original[open_index + 1:endpoint]).split(",")[-1]
            if (
                re.search(r"(?:^|[^\w.])if\b", item, re.U)
                and not re.search(r"[^\w.](?:else|for)\b", item, re.U)
                # (rather than a condition missing its last operand, as in '(a if a <)')
                and not any(item.rstrip().endswith(op) for op in operand_ops)
            ):
                return ("expected 'else' in conditional expression ('a if cond else b')", False)

    # dict and set literals with both kinds of items
    message = mixed_braces_message(original, endpoint, stripped_after)
    if message is not None:
        return message, False

    # a class pattern and a name with no 'as' between them, as in 'case int() n:' or 'def f(int() n)' (rather than a
    #  missing ',')
    if in_pattern_or_params(original, endpoint):
        message_and_loc = missing_pattern_as_message(original, line_start, line_end, name_loc=endpoint)
        if message_and_loc is not None:
            return message_and_loc

    # missing commas between the items of a dict or keyword arguments
    message_and_loc = missing_comma_message(original, endpoint, stripped_before, stripped_after)
    if message_and_loc is not None:
        return message_and_loc

    # a 'case data' variant's fields without ',' or ':' between them, as in 'case Leaf(value T)'
    kwd = block_keyword_of(full_line)
    variant_match = re.match(r"([ \t" + indent_chars + r"]*case[ \t]+[^\W\d]\w*[ \t]*)\(", full_line, re.U) if kwd == "case" else None
    is_variant = variant_match is not None and is_case_data_variant(original, line_start + variant_match.end(1))
    if is_variant:
        open_index = line_start + variant_match.end(1)
        close_index = closing_bracket(original, open_index + 1, line_end)
        if close_index is not None:
            fields_text = top_level_text(original[open_index + 1:close_index])
            item_ends = [open_index + 1 + i for i, c in enumerate(fields_text) if c == ","] + [close_index]
            for item_end in item_ends:
                message_and_loc = missing_comma_message(original, item_end, original[:item_end].rstrip(" \t\x0c"), original[item_end:])
                if message_and_loc is not None:
                    return message_and_loc

    # a split pattern with a name on both sides in a destructuring assignment, as in 'x :: rest = xs'
    line_text_start = line_loc_of(original, endpoint)
    if re.match(r"[ \t]*=(?![=>])", after) and line_text_start is not None and (unclosed_bracket(original, endpoint) or -1) < line_start:
        message_and_loc = (
            bare_split_message(original, line_text_start, endpoint, endpoint)
            or comprehension_pattern_message(original, line_text_start, endpoint)
            or chained_pattern_assignment_message(original, line_text_start, endpoint)
        )
        if message_and_loc is not None:
            return message_and_loc
    #  (or in the header of a 'match <pattern> in <value>:' block that the parser stopped at the start of, since it parses
    #  as a 'match <value>:' block of 'case' blocks, as in 'match x :: rest in xs:')
    header = enclosing_header(original, endpoint) if line_text_start is not None and endpoint <= line_text_start else None
    if header is not None and block_keyword_of(header[1]) == "match" and next(iter(previous_lines(original, endpoint)), None) == header:
        header_start = header[0] + len(header[1]) - len(header[1].lstrip(" \t" + indent_chars)) + len("match")
        in_match = re.search(r"[^\w.]in\b", top_level_text(header[1][header_start - header[0]:]), re.U)
        if in_match:
            message_and_loc = (
                bare_split_message(original, header_start, header_start + in_match.start(), endpoint)
                or missing_pattern_as_message(original, header_start, header_start + in_match.start())
                or comprehension_pattern_message(original, header_start, header_start + in_match.start())
            )
            if message_and_loc is not None:
                return message_and_loc

    # a plain name as a dict pattern's key, as in 'case {name: value}:' (where keys have to be constants, dotted names, or
    #  equality checks)
    if kwd in ("case", "match") and not is_variant:
        for key_match in re.finditer(r"[{,][ \t]*([^\W\d]\w*)[ \t]*:(?![=:])", full_line, re.U):
            key, key_loc = key_match.group(1), line_start + key_match.start(1)
            open_index = unclosed_bracket(original, key_loc)
            if (
                key not in ("True", "False", "None")
                and open_index is not None
                and original[open_index] == "{"
                and in_pattern(original, key_loc)
            ):
                return (
                    "a dict pattern's keys can't be plain names like '" + key + "' (use '\"" + key + "\"' for the string key, or '=="
                    + key + "' for the key that " + key + " holds)",
                    key_loc,
                )

    # two patterns with nothing between them, as in 'case Node(l r):'
    if kwd in ("case", "match") and not is_variant and in_pattern(original, endpoint):
        pattern_start = line_start + len(full_line) - len(full_line.lstrip(" \t" + indent_chars)) + len(kwd)
        # (the pattern ends at the guard or ':' of a case or the 'in' of a match)
        top_pattern = top_level_text(original[pattern_start:line_end])
        end_match = re.search(r"[^\w.](?:if|in)\b|(?<!:):(?![=:])", top_pattern, re.U) if kwd == "case" else re.search(r"[^\w.]in\b", top_pattern, re.U)
        pattern_end = pattern_start + end_match.start() if end_match else line_end
        # (or a split pattern with a name on both sides, as in 'case x :: rest:', or a class pattern and a name with no
        #  'as' between them, as in 'case [int() n, y]:')
        message_and_loc = (
            bare_split_message(original, pattern_start, pattern_end, endpoint)
            or missing_pattern_as_message(original, pattern_start, min(pattern_end, endpoint))
            or comprehension_pattern_message(original, pattern_start, pattern_end)
        )
        if message_and_loc is not None:
            return message_and_loc
        comma_loc = pattern_missing_comma_loc(original, pattern_start, pattern_end, brackets_outside=re.match(r"case[ \t]", strip_line(full_line)) is not None)
        if comma_loc is not None:
            # (where two bracketed patterns are as likely to be missing an operator, as in 'case [x, y] tail:')
            if original[comma_loc - 1] in ")]}" + unwrapper or original[comma_loc:].lstrip(" \t\x0c")[:1] in ("[", "{", "("):
                return ("expected ',' or an operator (like '::' or '+') between patterns", comma_loc)
            return ("expected ',' between patterns", comma_loc)
    #  (or in brackets in a pattern-matching function's parameters, as in 'def last_two(_ + [a b]):')
    params_open = unclosed_bracket(original, endpoint)
    while params_open is not None:
        def_match = def_header_re.search(original[:params_open]) if original[params_open] == "(" else None
        if def_match and def_match.group(1) == "def":
            # (or a split pattern with a name on both sides, as in 'def f(x :: xs) = x')
            message_and_loc = (
                bare_split_message(original, params_open + 1, line_end, endpoint)
                or comprehension_pattern_message(original, params_open + 1, closing_bracket(original, params_open + 1, line_end) or line_end)
            )
            if message_and_loc is not None:
                return message_and_loc
            comma_loc = pattern_missing_comma_loc(original, params_open + 1, line_end)
            if comma_loc is not None and unclosed_bracket(original, comma_loc) != params_open:
                return ("expected ',' between patterns", comma_loc)
            break
        params_open = unclosed_bracket(original, params_open)

    # generator expressions that aren't a call's only argument
    message = unparenthesized_generator_message(original, endpoint, stripped_after)
    if message is not None:
        return message, False

    # Python 2's 'raise E, msg'
    raise_match = re.match(r"raise[ \t]+([\w.]+)[ \t]*\Z", line_before, re.U)
    if raise_match and stripped_after.startswith(","):
        return ("to raise an exception with a message, call the exception ('raise " + raise_match.group(1) + "(...)')", False)

    # 'where' to filter a comprehension, as in '[x for x in xs where x > 0]', from languages like Haskell and SQL
    for where_match in re.finditer(r"(?<![\w.])where(?=[ \t\x0c(\[{])", full_line, re.U):
        open_index = unclosed_bracket(original, line_start + where_match.start())
        if open_index is not None and open_index >= line_start and re.search(
            r"(?<![\w.])for[ \t\x0c][^\n]*?[ \t\x0c)\]}]in(?![\w.])",
            top_level_text(original[open_index + 1:line_start + where_match.start()]),
            re.U,
        ):
            return (
                "use 'if' instead of 'where' to filter a comprehension (as in '[x for x in xs if x > 0]')",
                line_start + where_match.start(),
                ("where", "if"),
            )

    # 'where' without its ':' and block
    if (
        re.search(r"[^\w.]where[ \t]*\Z", before, re.U)
        and not re.search(r"(?:^|[^\w.])(?:def|class|import|from|as|global|nonlocal|del)[ \t]+where[ \t]*\Z", line_before, re.U)
        and line_before.strip() != "where"
        and not stripped_after.startswith(":")
    ):
        return ("'where' needs a ':' and then an indented block of statements after it", False)

    # statements from other languages
    line_code = strip_comment(strip_line(full_line))
    first_word_match = first_word_re.match(line_code)
    if first_word_match and first_word_match.group(1) in other_language_statement_keywords:
        first_word = first_word_match.group(1)
        replacement, rest_re = other_language_statement_keywords[first_word]
        if rest_re.match(line_code, len(first_word)):
            # (except that 'catch e:' would become 'except e:', which catches e rather than naming the exception e)
            return ("use '" + replacement + "' instead of '" + first_word + "'", False, None if first_word == "catch" else (first_word, replacement))
    declaration_match = declaration_re.match(line_code)
    if declaration_match:
        kwd, name = declaration_match.groups()
        if kwd == "const":
            return ("use 'final " + name + " = ...' (or just '" + name + " = ...') instead of 'const " + name + " = ...'", False)
        return ("use '" + name + " = ...' instead of '" + kwd + " " + name + " = ...' (variables don't need declaring)", False)
    c_declaration_match = c_declaration_re.match(line_code)
    if c_declaration_match:
        kwd, name = c_declaration_match.groups()
        py_type = c_declaration_types[kwd]
        if py_type is None:
            return ("use '" + name + " = ...' instead of '" + kwd + " " + name + " = ...' (variables don't need declaring)", False, (kwd + " " + name, name))
        return (
            "use '" + name + ": " + py_type + " = ...' instead of '" + kwd + " " + name + " = ...' (a variable's type goes in an annotation after its name)",
            False,
            (c_declaration_match.group(0)[:c_declaration_match.end(2)], name + ": " + py_type),
        )
    negated_match = negated_block_re.match(line_code)
    if negated_match:
        kwd, cond = negated_match.groups()
        replacement = negated_block_keywords[kwd]
        simple_cond = re.match(r"[\w.]+(?:\([^()]*\)|\[[^\[\]]*\])?\Z", cond, re.U)
        new_cond = cond if simple_cond else "(" + cond + ")"
        return (
            "use '" + replacement + " not ...:' instead of '" + kwd + " ...:'",
            False,
            (kwd + " " + cond, replacement + " not " + new_cond) if strwrapper not in cond else None,
        )
    import_from_match = import_from_re.match(line_code)
    if import_from_match:
        names, module = import_from_match.groups()
        if names.startswith("{") and names.endswith("}"):
            names = names[1:-1].strip()
        return ("use 'from " + module + " import " + names + "' instead of 'import ... from ...'", False, (import_from_match.group(0).rstrip(), "from " + module + " import " + names))
    # two imported names without a ',' between them, as in 'import a b' or 'from a import b c'
    import_match = import_names_re.match(line_code)
    if import_match:
        line_code_start = line_start + len(full_line) - len(strip_line(full_line))
        for names in re.finditer(r"[^,()]+", line_code[import_match.end():]):
            words = list(re.finditer(r"[\w.]+", names.group(0), re.U))
            for word, next_word in zip(words, words[1:]):
                if "as" not in (word.group(0), next_word.group(0)):
                    return ("expected ',' between imported names", line_code_start + import_match.end() + names.start() + word.end())
    if c_for_re.match(line_code):
        return ("use 'for i in range(start, stop):' instead of a C-style 'for (...; ...; ...)' loop", False)
    if brace_block_re.match(line_code):
        return ("blocks start with ':' and are indented, rather than being in '{...}'", False)
    brace_match = one_line_brace_block_re.match(line_code)
    if brace_match:
        body = brace_match.group(2)
        return (
            "blocks start with ':' and are indented, rather than being in '{...}'",
            False,
            (line_code[brace_match.start(1):], ": " + body) if body and "{" not in body else None,
        )
    continuation_match = same_line_continuation_re.match(line_code)
    if continuation_match:
        return ("'" + continuation_match.group(1) + "' has to start a new line, at the same indentation as the block it continues", False)

    # misspelled keywords at the start of the line
    first_word_match = first_word_re.match(strip_line(full_line))
    if first_word_match:
        first_word = first_word_match.group(1)
        if (
            first_word not in hard_keywords
            and first_word not in statement_keywords
            and first_word not in other_statement_words
            # (a module name before 'import', as in 'math import log10', isn't a misspelled keyword)
            and not re.match(r"[ \t]+import\b", strip_line(full_line)[first_word_match.end(1):])
        ):
            scored = sorted(
                (
                    (difflib.SequenceMatcher(None, first_word, kwd).ratio(), -i, kwd)
                    for i, kwd in enumerate(statement_keywords)
                ),
                reverse=True,
            )
            close = [kwd for ratio, _, kwd in scored if ratio >= min_keyword_similarity][:2]
            if close:
                return ("did you mean " + " or ".join("'" + kwd + "'" for kwd in close) + "?", False, (first_word, close[0]) if len(close) == 1 else None)

    # implicit concatenation of bytes and str literals
    if any(("b" in strs_match.group(1).lower()) != ("b" in strs_match.group(2).lower()) for strs_match in adjacent_strs_re.finditer(full_line)):
        return ("bytes and str literals can't be implicitly concatenated (use '.encode()' or '.decode()' to convert between bytes and str)", False)

    # strings in implicit function application (including with prefixes, like f-strings)
    if re.match(r"[rRbBfFuUtTdD]{0,3}" + strwrapper, stripped_after):
        func_match = implicit_string_arg_re.search(before)
        if func_match:
            func = func_match.group(1)
            if func[0] in ")]":
                return ("strings can't be arguments in implicit function application (call the function with parentheses instead)", False)
            if func in other_language_prints:
                return ("to print, use 'print(...)' instead of '" + func + " ...'", False)
            return ("strings can't be arguments in implicit function application (use '" + func + "(...)' instead)", False)

    # a mapping pattern with '**rest' before other items, as in 'case {**rest, "a": 1}:'
    #  (on this line, or, if the parser got to the start of this line, the one before it)
    pattern_lines = [(line_start, original[line_start:endpoint])]
    if not line_before:
        pattern_lines += list(previous_lines(original, endpoint))[:1]
    for pattern_line_start, pattern_line in pattern_lines:
        for rest_match in re.finditer(r"\{[^{}]*?(\*\*[^\W\d]\w*)[ \t\x0c]*,[ \t\x0c]*[^\s}]", pattern_line, re.U):
            if in_pattern(original, pattern_line_start + rest_match.start()):
                return ("'" + rest_match.group(1) + "' has to come last in a mapping pattern", pattern_line_start + rest_match.start(1))

    # missing operands
    if no_operand_re.match(after):
        if stripped_before.endswith(",") and stripped_after.startswith(","):
            return ("expected an expression between ',' and ','", False)
        if line_before.rstrip(" \t") == "@":
            return ("expected a decorator after '@'", False)
        case_match = re.match(r"(?:async[ \t]+)?case[ \t]*(:?)\Z", strip_comment(line_before))
        if case_match and (case_match.group(1) or stripped_after.startswith(":")):
            return ("expected a pattern after 'case'", False)
        # a dict or mapping pattern item with no value, as in '{1: }'
        if (
            stripped_before.endswith(":") and not stripped_before.endswith("::")
            and re.match(r"[},]", stripped_after)
        ):
            open_index = unclosed_bracket(original, len(stripped_before))
            if open_index is not None and original[open_index] == "{":
                return ("expected a pattern after ':'" if in_pattern(original, open_index) else "expected an expression after ':'", False)
        # a lambda with no body, as in 'lambda x:', or no ':', as in 'lambda x'
        #  (a top-level 'lambda' in its brackets, if any, not followed by a ':' that ends the parameters)
        lambda_open_index = unclosed_bracket(stripped_before, len(stripped_before))
        lambda_match = re.search(
            r"(?:^|[^\w.])lambda\b([^:\n]*)(:?)\Z",
            top_level_text(stripped_before[0 if lambda_open_index is None else lambda_open_index + 1:]),
            re.U,
        )
        if lambda_match and not stripped_after.startswith(":"):
            if lambda_match.group(2):
                return ("expected an expression after the lambda's ':'", False)
            return ("expected ':' after the lambda's parameters" if lambda_match.group(1).strip() else "expected ':' after 'lambda'", False)
        # an 'else' block without its ':', as in 'else' followed by an indented block, rather than a conditional
        #  expression's 'else'
        if strip_comment(strip_line(full_line)).rstrip(" \t") == "else" and line_loc_of(original, endpoint) is not None:
            return missing_end_colon_message("else", line_loc_of(original, endpoint) + len("else"))
        message = missing_operand_message(stripped_before)
        if message is not None:
            if continued_on_next_line_re.match(after):
                message += " (to continue the expression on the next line, put parentheses around the whole expression)"
            # (at the end of an update section, as in '(.x =)')
            open_index = unclosed_bracket(original, endpoint)
            if (
                open_index is not None
                and original[open_index] == "("
                and stripped_after.startswith(")")
                and update_missing_value_re.match(original[open_index + 1:endpoint])
            ):
                return message + " (an update section needs the new value, as in '(.x = 1)')", False
            # (at the end of something meant to be an operator section, as in '(1 +)' for '(1 + .)')
            left_section_match = left_section_re.search(stripped_before)
            if (
                left_section_match
                and stripped_after.startswith(")")
                and not re.search(r",|=>|:|(?:^|[^\w.])lambda\b|^[ \t]*not\b", top_level_text(left_section_match.group(1)), re.U)
            ):
                operand, op = left_section_match.groups()
                op = re.sub(r"[ \t]+", " ", op)
                message = "expected an expression after '" + op + "'"
                section = "(" + operand + " " + op + " .)"
                if any(c in operand for c in indent_chars + strwrapper + unwrapper):
                    return message + " (for an operator section, use '(... " + op + " .)')", False
                old_section = original[left_section_match.start(1) - 1:endpoint + after.index(")") + 1]
                return (
                    message + " (for an operator section, use '" + section + "')",
                    False,
                    None if "\x0c" in old_section else (old_section, section),
                )
            return message, False

    # an operator right before a ':', which the parser can get past (as in 'if x and:' or 'x[1+:]')
    if stripped_before.endswith(":") and not stripped_before.endswith("::"):
        pre_colon = stripped_before[:-1].rstrip(" \t\x0c")
        for op in operand_ops:
            if pre_colon.endswith(op) and not pre_colon.endswith(":" + op):
                return ("expected an expression after '" + op + "'", False)
        kwd_match = operand_keyword_before_colon_re.search(pre_colon)
        if kwd_match:
            return ("expected an expression after '" + kwd_match.group(1) + "'", False)

    # the end of a line that needs something more
    if re.match(r"[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*(?:\n|\Z)", after):
        stripped_line = strip_comment(strip_line(full_line))
        block_kwd = block_keyword_of(full_line)
        if block_kwd is not None and not stripped_line.endswith(":"):
            # (a function definition with something after its parameters or return type annotation, as in
            #  'def f(x) -> int x + 1', is more likely missing its '=')
            if block_kwd == "def":
                sig_match = re.match(
                    r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def[ \t]+" + def_signature
                    + r"([ \t]*->[ \t]*[^\W\d][\w.]*(?:\[[^\]]*\])?)?[ \t]+(?!->)(?=[^\s=:{])",
                    stripped_line,
                    re.U,
                )
                if sig_match:
                    where = "the return type annotation" if sig_match.group(1) else "the function's parameters"
                    return ("expected '=' or ':' after " + where, line_loc_of(original, endpoint) + len(sig_match.group(0).rstrip(" \t")))
            # (a case with '->' and a result rather than ':' (or, in a match expression, '='), as in 'case 0 -> "zero"', as
            #  in other languages, where the '->' made a view pattern, unless an indented block comes after it)
            if block_kwd == "case" and not after.lstrip(" \t").lstrip("\n").startswith(openindent) and not in_case_def(original, endpoint):
                arrow_index = top_level_text(stripped_line).find("->")
                if arrow_index != -1 and line_loc_of(original, endpoint) is not None:
                    arrow_loc = line_loc_of(original, endpoint) + arrow_index
                    # (replacing the space before the '->' too, for 'case 0: "zero"' or 'case 0 = "zero"')
                    arrow = stripped_line[len(stripped_line[:arrow_index].rstrip(" \t")):arrow_index + 2]
                    if in_match_expr(original, endpoint):
                        return ("use '=' instead of '->' after a case pattern in a match expression ('case <pattern> = <result>')", arrow_loc, (arrow, " ="))
                    return ("use ':' instead of '->' after a case pattern ('case <pattern>: <result>')", arrow_loc, (arrow, ":"))
            # (a 'def' or 'class' with nothing after it, which needs a name, not a ':')
            bare_kwd_match = re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*(def|class)[ \t]*\Z", stripped_line)
            if bare_kwd_match:
                kind = "function" if bare_kwd_match.group(1) == "def" else "class"
                return ("expected a " + kind + " name after '" + bare_kwd_match.group(1) + "'", False)
            # (a 'def' with a name but no parameters, which needs them, not a ':')
            bare_name_match = re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match)[ \t]+)*def[ \t]+([^\W\d]\w*)[ \t]*\Z", stripped_line, re.U)
            if bare_name_match:
                return ("expected parameters after the function name (as in 'def " + bare_name_match.group(1) + "():')", False)
            if block_kwd not in colonless_block_keywords or (block_kwd in ("match", "case") and stripped_line != block_kwd):
                # (the cases of a match expression end their patterns with '=')
                sep = "=" if block_kwd == "case" and in_match_expr(original, endpoint) else ":"
                code_loc = line_loc_of(original, endpoint)
                if code_loc is None:
                    return ("expected '" + sep + "'", False)
                return missing_end_colon_message(stripped_line, code_loc + len(stripped_line.rstrip(" \t")), sep)
        # (a keyword that takes an expression right before an 'if', as in 'match x in if x > 0:', unless the 'if' starts
        #  a Coconut-style conditional expression, as in 'x in if a then b else c')
        kwd_if_match = re.search(r"(?:^|[^\w.])(in|is|not|and|or)[ \t]+if\b", stripped_line, re.U)
        if kwd_if_match and not re.search(r"(?:^|[^\w.])then\b", stripped_line, re.U) and line_loc_of(original, endpoint) is not None:
            return ("expected an expression after '" + kwd_if_match.group(1) + "'", line_loc_of(original, endpoint) + kwd_if_match.start(1))
        # (where 'case' and 'match' can have an 'if' guard)
        if block_kwd not in ("if", "elif", "while", "case", "match") and re.search(r"(?:^|[^\w])if\b(?!.*\belse\b)", stripped_line, re.U):
            return ("expected 'else' in conditional expression ('a if cond else b')", False)

    # a block's first line without its ':' (as in 'for x in xs print(x)')
    block_kwd = block_keyword_of(full_line)
    if (
        block_kwd in colon_block_keywords
        and re.match(r"(?:async[ \t]+)?\w+[ \t\x0c]*\S", line_before, re.U)
        and ":" not in top_level_text(strip_comment(line_text)).replace("::", "").replace(":=", "")
        # (not if the line continues on the next one, where its ':' could be)
        and unclosed_bracket(line_text, len(line_text)) is None
    ):
        return ("expected ':'", False)

    # indentation
    if not line_before or not full_line[:endpoint - line_start].strip(indent_chars + " \t"):
        rest_of_line = strip_line(original[endpoint:line_end] if line_before else full_line)
        prev = next(previous_lines(original, endpoint), None)
        # (an operator at the start of the first line of a file or block, as in '|> f')
        first_op_match = continuation_start_re.match(rest_of_line)
        if first_op_match and first_op_match.group(1) != "." and (
            prev is None
            or strip_comment(strip_line(prev[1])).endswith(":")
            or block_keyword_of(prev[1]) == "def" and strip_comment(strip_line(prev[1])).endswith("=")
        ):
            return ("expected an expression before '" + first_op_match.group(1) + "'", line_loc_of(original, endpoint))
        if prev is not None:
            prev_start, prev_line = prev
            prev_stripped = strip_comment(strip_line(prev_line))
            prev_kwd = block_keyword_of(prev_line)
            opens_block = prev_stripped.endswith(":") or (prev_kwd == "def" and prev_stripped.endswith("="))
            line_indent = full_line[:len(full_line) - len(full_line.lstrip(indent_chars + " \t"))]
            continuation_match = continuation_start_re.match(rest_of_line)
            if continuation_match and not opens_block:
                return (
                    "a line can't start with '" + continuation_match.group(1) + "'; to continue the expression from the line before, put parentheses around the whole expression",
                    True,
                )
            if opens_block and openindent not in line_indent:
                if re.search(r"\bwhere[ \t]*:\Z", prev_stripped):
                    prev_kwd = "where"
                # (where 'yield def', 'addpattern def', 'copyclosure def', and 'recursive def' start function definitions)
                elif prev_kwd in ("yield", "addpattern", "copyclosure", "recursive") and re.search(r"(?:^|[ \t])def\b", prev_stripped):
                    prev_kwd = "def"
                return (
                    "expected {an_expr}an indented block after {what}line {ln}".format(
                        an_expr="" if prev_stripped.endswith(":") else "an expression or ",
                        what="'" + prev_kwd + "' on " if prev_kwd else "",
                        ln=get_ln(prev_start),
                    ),
                    True,
                )
            if not opens_block and openindent in line_indent:
                # (after a line that starts a block but is missing its ':', and that's a whole statement without it,
                #  as in 'class A' or 'match [x] in y')
                prev_code = strip_comment(prev_line)
                if (
                    prev_kwd in colon_block_keywords
                    or prev_kwd in ("data", "match", "case") and not re.search(r"[^=!<>:]=(?!=)", top_level_text(prev_stripped))
                ):
                    # (pointing at the last character of the line, since what comes after it can be a comment)
                    return missing_end_colon_message(prev_code, prev_start + len(prev_code))
                return ("unexpected indent", True)

        # blocks that have to come right after another block
        follow_match = follow_block_re.match(rest_of_line)
        if follow_match:
            kwd = follow_match.group(1)
            # (an 'except' after a bare 'except:', which has to be the last one)
            if kwd == "except":
                line_indentation = indentation_of(full_line)
                for prev_start, prev_line in previous_lines(original, endpoint):
                    prev_indentation = indentation_of(prev_line)
                    if prev_indentation < line_indentation:
                        break
                    if prev_indentation == line_indentation:
                        prev_code = strip_comment(strip_line(prev_line))
                        if re.match(r"except[ \t]*:", prev_code):
                            return ("the bare 'except:' on line " + str(get_ln(prev_start)) + " has to be the last 'except'", True)
                        if not re.match(r"except\b", prev_code):
                            break
            # (an 'else' lined up with a match expression, which, since 'else' ends its 'case's, goes with them)
            if kwd == "else":
                line_indentation = indentation_of(full_line)
                for prev_start, prev_line in previous_lines(original, endpoint):
                    prev_indentation = indentation_of(prev_line)
                    if prev_indentation < line_indentation:
                        break
                    if prev_indentation == line_indentation:
                        if match_expr_header_re.search(strip_comment(strip_line(prev_line))):
                            return (match_expr_else_message, True)
                        break
                # (and an 'else' lined up with the 'case's of a match statement, where a final 'case _:' could go instead)
                else_header = enclosing_header(original, endpoint)
                if else_header is not None and is_match_header(else_header[1]):
                    return (
                        "the 'else' of a 'match' statement goes after its 'match' block, at the same indentation as its 'match'"
                        + " (or use a final 'case _:' instead)",
                        True,
                    )
            return ("'" + kwd + "' must come right after " + follow_block_needs[kwd] + " at the same indentation", True)

        # anything but 'case' blocks in a 'match' block
        header = enclosing_header(original, endpoint)
        # (a destructuring 'match <pattern> in <value>:' block as the last thing in an assignment function,
        #  where only a match expression, which has to be made up of 'case's, could go)
        if (
            rest_of_line and not re.match(r"(?:case|else)\b", rest_of_line)
            and header is not None and block_keyword_of(header[1]) == "match" and not is_match_header(header[1])
            and re.search(r"[^\w.]in\b", top_level_text(strip_comment(strip_line(header[1]))), re.U)
        ):
            outer_header = enclosing_header(original, header[0])
            outer_def = assign_def_header_re.match(strip_comment(strip_line(outer_header[1]))) if outer_header is not None else None
            if outer_def:
                return (
                    "an assignment function has to end with an expression for it to return, not a destructuring"
                    + " 'match <pattern> in <value>:' block (use 'def " + outer_def.group(1) + "(...):' with 'return')",
                    header[0] + len(header[1]) - len(strip_line(header[1])),
                )
        # (in a match expression, whose cases each give a result)
        if rest_of_line and not re.match(r"(?:case|else)\b", rest_of_line) and in_match_expr(original, endpoint):
            header_ln = str(get_ln(header[0]))
            default_match = re.match(r"default[ \t]*(?::|=(?![=>]))", rest_of_line)
            if default_match:
                return (
                    "use 'case _ =' instead of '" + default_match.group(0) + "' (the match expression on line " + header_ln
                    + " can only contain cases, as in 'case <pattern> = <result>')",
                    True,
                    (default_match.group(0), "case _ ="),
                )
            return ("expected 'case' (the match expression on line " + header_ln + " can only contain cases, as in 'case <pattern> = <result>')", True)
        if rest_of_line and not re.match(r"(?:case|else)\b", rest_of_line) and header is not None and is_match_header(header[1]):
            # (a 'default:' case, as in a 'switch' statement from other languages)
            if re.match(r"default[ \t]*:", rest_of_line):
                return ("use 'case _:' instead of 'default:' (the 'match' block on line " + str(get_ln(header[0])) + " can only contain 'case' blocks)", True, ("default", "case _"))
            message = "expected 'case' (the 'match' block on line " + str(get_ln(header[0])) + " can only contain 'case' blocks"
            # (a pattern and a value with no 'in' between them, as in 'match [x] xs:', which is more likely a 'match <pattern>
            #  in <value>:' missing its 'in' than a 'match' of an implicit function application)
            subject = re.match(r"match[ \t]+(.*?)[ \t]*:\Z", strip_comment(strip_line(header[1])))
            if subject:
                pattern_value = re.match(r"(.*[\w)\]}])[ \t]+([^\W\d][\w.]*)\Z", top_level_text(subject.group(1)), re.U)
                if pattern_value and not re.search(r"[^\w\s.()\[\]{}`,]|[^\w.](?:is|in|not|and|or|if|else)\b", pattern_value.group(1), re.U):
                    pattern = subject.group(1)[:pattern_value.end(1)]
                    message += "; to match one pattern, put 'in' between the pattern and the value, as in 'match " + (
                        "<pattern> in <value>:'" if any(c in pattern for c in indent_chars + strwrapper + unwrapper)
                        else pattern + " in " + pattern_value.group(2) + ":'"
                    )
            return (message + ")", True)

        # 'case' blocks outside of a 'match' block
        #  (where the parser stops at the start of the 'case' block, expecting it to be an old-style 'case value:' block of
        #  'match pattern:' blocks)
        if prev is not None and not re.match(r"match\b", rest_of_line):
            prev_start, prev_line = prev
            prev_stripped = strip_comment(strip_line(prev_line))
            if (
                block_keyword_of(prev_line) == "case"
                and prev_stripped.endswith(":")
                and not re.match(r"case[ \t]+(?:def|data|class)\b", prev_stripped)
                and openindent in line_indent
            ):
                prev_header = enclosing_header(original, prev_start)
                if prev_header is None or not is_match_header(prev_header[1]):
                    return ("'case' has to be inside a 'match value:' block", prev_start + len(prev_line) - len(strip_line(prev_line)))

        # blocks that need another block after them
        if closeindent in full_line[:endpoint - line_start] or before.rstrip(" \t\n").endswith(closeindent):
            line_indent_width = indentation_of(full_line)
            for header_start, header_line in previous_lines(original, endpoint):
                if indentation_of(header_line) <= line_indent_width:
                    if block_keyword_of(header_line) == "try" and not re.match(r"(?:except|finally)\b", rest_of_line):
                        return ("expected 'except' or 'finally' after the 'try' block on line " + str(get_ln(header_start)), True)
                    break

    # an assignment function's block that doesn't end in an expression
    if re.match(r"[ \t\n\x0c]*" + closeindent, after):
        lines = previous_lines(original, endpoint)
        last = next(lines, None)
        if last is not None:
            last_indent_width = indentation_of(last[1])
            last_sibling = None
            for header_start, header_line in lines:
                if last_sibling is None and indentation_of(header_line) == last_indent_width:
                    last_sibling = header_line
                if indentation_of(header_line) < last_indent_width:
                    if block_keyword_of(header_line) == "def" and strip_comment(strip_line(header_line)).endswith("="):
                        # (an 'else: <value>' lined up with a 'match' that would otherwise be the match expression that it ends with)
                        if re.match(r"else\b", strip_line(last[1])) and last_sibling is not None and is_match_header(last_sibling):
                            return (match_expr_else_message, last[0] + len(last[1]) - len(strip_line(last[1])))
                        return ("the last line of an assignment function ('def f(...) =') must be an expression", False)
                    break

    # decorators that aren't followed by a function, class, data type, or union (including a 'case data' or one of its
    #  cases)
    #  (last, since, e.g., a misspelled 'def' after a decorator has a better explanation)
    #  (wherever on the line after it the parser stops, as in 'addpattern(f)' for '@addpattern(f)')
    if True:
        prev = next(previous_lines(original, endpoint), None)
        if prev is not None and strip_line(prev[1]).startswith("@") and not re.match(
            r"(?:@|(?:async[ \t]+)?(?:(?:match|addpattern|case|copyclosure|recursive|yield)[ \t]+)*def\b|class\b|(?:(?:match|case)[ \t]+)?data\b|union\b)",
            strip_line(full_line) if line_end > endpoint else "",
        ):
            prev_start, prev_line = prev
            return ("a decorator has to come right before a 'def' or 'class'", prev_start + len(prev_line) - len(strip_line(prev_line)))

    # a block without a keyword, as in 'TYPE_CHECKING:' (for 'if TYPE_CHECKING:')
    if stripped_before.endswith(":") and continued_on_next_line_re.match(after) and unclosed_bracket(original, endpoint) is None:
        stripped_line = strip_comment(strip_line(full_line))
        if (
            stripped_line.endswith(":")
            and block_keyword_of(full_line) is None
            and not stripped_line.startswith("@")
            and not re.search(
                r"(?:^|[^\w.])(?:lambda|match|case|def|class|data|where|operator|type|async|await|yield|return)\b|(?:^|[^=!<>:+\-*/%@&|^~?.])=(?![=>])",
                top_level_text(stripped_line),
                re.U,
            )
        ):
            # (a capitalized name, as in 'Vec:' or 'Stack[T](Generic):', is more likely a class without 'class', though not
            #  a constant, as in 'TYPE_CHECKING:')
            class_match = re.match(r"([A-Z]\w*[a-z]\w*)(?:\[[^\[\]]*\])?(?:\([^()]*\))?[ \t]*:\Z", stripped_line)
            if class_match:
                # (including the bracket or ':' after the name, so editors don't put a space before it)
                name_and_next = stripped_line[:class_match.end(1) + 1]
                return ("expected 'class' before '" + class_match.group(1) + "' to define a class", line_loc_of(original, endpoint), (name_and_next, "class " + name_and_next))
            return ("expected a keyword like 'if', 'for', 'while', or 'with' at the start of a line that starts a block", line_loc_of(original, endpoint))

    # patterns without commas between them in brackets being assigned to, as in '_ + [a b] = xs'
    if re.match(r"=(?![=>])", stripped_after) and unclosed_bracket(original, endpoint) is None:
        comma_loc = pattern_missing_comma_loc(original, line_loc_of(original, endpoint) or line_start, endpoint)
        if comma_loc is not None and unclosed_bracket(original, comma_loc) is not None:
            return ("expected ',' between patterns", comma_loc)

    # a Haskell-style data declaration, as in 'data Point = Point(x, y)' or 'data Shape = Circle(r) | Square(s)'
    data_decl_match = re.match(r"((?:match[ \t]+)?data[ \t]+([^\W\d]\w*))[ \t]*\Z", line_before, re.U)
    if data_decl_match and re.match(r"=(?![=>])", stripped_after):
        data_name = data_decl_match.group(2)
        value = strip_comment(stripped_after[1:].split("\n", 1)[0]).strip()
        same_match = re.match(re.escape(data_name) + r"[ \t]*(\([^()]*\))\Z", value)
        if same_match:
            fixed = data_decl_match.group(1) + same_match.group(1)
            whole_line = strip_comment(strip_line(full_line)).rstrip()
            return (
                "use '" + fixed + "' instead of '" + data_decl_match.group(1) + " = " + value + "' (a data type's fields go in parentheses after its name)",
                line_loc_of(original, endpoint),
                (whole_line, fixed) if strwrapper not in whole_line and unwrapper not in whole_line else None,
            )
        if "|" in top_level_text(value):
            return (
                "for a data type with several variants, use 'union " + data_name + ":' with a 'data Variant(fields)' line for each one, instead of 'data " + data_name + " = ... | ...'",
                line_loc_of(original, endpoint),
            )
        return ("a data type's fields go in parentheses after its name, as in 'data " + data_name + "(x, y)'", line_loc_of(original, endpoint))

    # a Haskell-style function definition, as in 'f x y = x + y', where (unlike 'a b = 1, 2' or 'a b = xs') the value
    #  isn't a tuple and uses the parameters
    haskell_match = re.match(r"([^\W\d]\w*)((?:[ \t]+[^\W\d]\w*)+)[ \t]*\Z", line_before, re.U)
    if haskell_match and re.match(r"=(?![=>])", stripped_after):
        value = strip_comment(stripped_after[1:].split("\n", 1)[0])
        words = re.findall(r"\w+", line_before, re.U)
        name, params = haskell_match.group(1), haskell_match.group(2).split()
        if (
            "," not in top_level_text(value)
            and set(params) & set(re.findall(r"(?<![\w.])[^\W\d]\w*", value, re.U))
            and not any(word in hard_keywords + other_statement_words for word in words)
            and words[-1] not in builtin_type_names
        ):
            signature = "def " + name + "(" + ", ".join(params) + ")"
            return (
                "expected 'def' before '" + name + "' (a function definition looks like '" + signature + " = ...')",
                line_loc_of(original, endpoint),
                (haskell_match.group(0).rstrip(" \t"), signature),
            )

    # names without commas between them being assigned to, as in 'a b = 1, 2' or 'self.x y = 1, 2'
    #  (late, since declarations from other languages, as in 'let x = 1', have better explanations)
    target = r"[^\W\d]\w*(?:\.[^\W\d]\w*)*"
    if re.match(target + r"(?:[ \t]*,[ \t]*" + target + r")*[ \t]+" + target + r"(?:[ \t]*,[ \t]*" + target + r")*[ \t]*\Z", line_before, re.U) and re.match(r"=(?![=>])", stripped_after):
        names_match = re.match(r"(" + target + r"(?:[ \t]*,[ \t]*" + target + r")*)[ \t]+[^\W\d]", line_before, re.U)
        words = re.findall(r"\w+", line_before, re.U)
        # (not when the last one is a type, as in 'x int = 1', which is missing the ':' of a type annotation)
        if not any(word in hard_keywords + other_statement_words for word in words) and words[-1] not in builtin_type_names:
            return ("expected ',' between the names being assigned to", line_start + len(full_line) - len(full_line.lstrip(indent_chars + " \t")) + len(names_match.group(1)))

    # a variable and its type annotation without a ':' between them, as in 'x List[str] = []'
    annotation_match = re.match(r"([^\W\d]\w*)([ \t]+)([^\W\d][\w.]*)([ \t]*\[[^\]]*\])?[ \t]*=(?![=>])", strip_comment(strip_line(full_line)), re.U)
    if (
        annotation_match
        and annotation_match.group(1) not in hard_keywords + other_statement_words + ("data", "match", "case", "operator")
        and (annotation_match.group(4) or annotation_match.group(3) in builtin_type_names or annotation_match.group(3)[0].isupper())
    ):
        name_loc = line_start + len(full_line) - len(full_line.lstrip(indent_chars + " \t"))
        name, annotation = annotation_match.group(1), annotation_match.group(3)
        return ("expected ':' before the type annotation of '" + name + "'", name_loc + annotation_match.end(1), (name + annotation_match.group(2) + annotation, name + ": " + annotation))

    # more than one update in an update section, as in '(.x = 1, .y = 2)'
    updates_message = multiple_updates_message(original, endpoint)
    if updates_message is not None:
        return updates_message

    # an implicit partial that goes on past what implicit partials support, as in '.a[0].b'
    partial_message = unsupported_implicit_partial_message(original, endpoint)
    if partial_message is not None:
        return partial_message

    # two expressions with nothing between them, as in 'xs map$(f)'
    #  (last, since words from other languages, as in 'function f(x):', have better explanations)
    message_and_loc = juxtaposed_expressions_message(original, endpoint)
    if message_and_loc is not None:
        return message_and_loc

    return None


def get_ln_func(adjust, original):
    """Make a get_ln for diagnose_parse_error from the compiler's line number adjustment."""
    return lambda index: adjust(lineno(index, original))
