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
import unicodedata

from coconut.constants import (
    openindent,
    closeindent,
    strwrapper,
    unwrapper,
    open_chars,
    close_chars,
    tabideal,
    reserved_vars,
    reserved_compiler_symbols,
    custom_op_var,
)
from coconut.util import lazy_regex
from coconut.compiler.util import lineno, split_at_top_level, close_char_for, find_top_level_assign, on_one_line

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

# what to use instead of operators from other languages that look like typos of Coconut's, or like two of Python's (or None if
#  there's nothing in particular)
other_language_op_hints = {
    "!!": "to get an item, use 'xs[n]', or 'xs$[n]' for any iterable",
    "<=>": "to compare two values, use '<', '==', or '>'",
    ">>>": "to compose functions, use '..>', as in 'f ..> g', or, to shift bits, use '>>'",
    "<<<": "to compose functions, use '<..', as in 'g <.. f', or, to shift bits, use '<<'",
    ">=>": "to compose functions, use '..>', as in 'f ..> g', or '..?>' if 'f' can return None",
    "<=<": "to compose functions, use '<..', as in 'g <.. f', or '<?..' if 'f' can return None",
    "&&&": "to call two functions on the same value, use 'lift(,)(f, g)'",
    "<|>": "to use another value when the first is None, use '??', as in 'x ?? y'",
    "<&>": "to call a function on what's in something, use 'fmap', as in 'xs |> fmap$(f)'",
    "..<": "for the numbers from a up to b, use 'range(a, b)'",
    "<*>": None,
    "***": None,
}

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
# what to use instead of a 'try' expression
safe_call_advice = " (to use a default when calling a function raises an exception, use 'safe_call(f, x).result_or(default)')"
# where an expression has to go, so that a statement there is inside an expression, as in 'f(x, return)' (but not after
#  '.', 'def', 'as', or 'import', where a keyword would be a name, as in 'x.return')
in_expression_re = lazy_regex(
    r"(?:[=(\[{,:<>+\-*/%@&|^~!$?]|(?<![\w.])(?:or|and|not|if|else|in|is|await|yield|yield[ \t]+from))[ \t\x0c]*\Z",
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
final_definition_re = lazy_regex(r"(?:(?:async|match|addpattern|copyclosure|recursive|yield|case)[ \t]+)*(def|data|class|union)[ \t]+([^\W\d]\w*)", re.U)
# an assignment to one thing, as in 'x = y where:' or 'self.x: int = match y:' (or an augmented one, as in 'x += y where:')
assigned_target_re = lazy_regex(
    r"([^\W\d]\w*(?:\.[^\W\d]\w*|\[[^\[\]]*\])*)[ \t]*(?::(?!=)[^=]*)?(?:\*\*|//|<<|>>|[-+*/%@&|^])?=(?![=>])",
    re.U,
)

# what's wrong with a 'return' at the end of an assignment function
assign_def_return_message = (
    "an assignment function returns its last expression without 'return' (leave off the 'return', or, to"
    + " use 'return', define the function with 'def f(...):', or the case with 'case(...):', instead)"
)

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
# (including the ones that something else could be meant by anywhere but at the start of a line)
line_start_op_re = lazy_regex(r"(==|!=|<=|>=|\*\*|//)")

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
section_op_re = r"(?:\*\*|//|<<|>>|<=|>=|==|!=|[-+*/%@&|^<>]|`|(?:and|or|in|is|not|(?<=[ \t\x0c])matches(?=[ \t]+[\w(\[{" + strwrapper + r"]))\b)"
# an operator implicit partial, where an expression can start
section_start_re = lazy_regex(
    r"(?:^|[=(\[{,:]|[|.]\??\*{0,2}>|(?:^|[^\w])(?:return|yield|in|else|if))[ \t\x0c]*(\.)[ \t\x0c]*" + section_op_re,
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
c_conditional_re = lazy_regex(r"[^\s(\[{,=?:.|<*][ \t]*\?[ \t]*(?:[^\s?.\[(=)\]},:#>|*][^\n\x0c]*|(?<=\s\?\s)[(\[][^\n\x0c]*[)\]][ \t]*):(?!=)")
c_conditional_message = "use 'a if cond else b' instead of 'cond ? a : b'"
# the Elvis operator, as in 'x ?: default', from languages like Kotlin and Groovy
elvis_message = "use '??' instead of '?:' (as in 'x ?? default', which is 'default' when 'x' is None, or 'x or default' for when 'x' is falsy)"
# (not a name at the start of an expression, as in 'self |> f', since a keyword doesn't come before a binary operator)
first_word_re = lazy_regex(r"([^\W\d]\w*)[ \t]+(?![|,)+/%&^<>!?]|\*+[ \t]|-[ \t>]|(?:and|or|in|is)\b)[^\s=]", re.U)

# statement keywords from other languages, what to use instead, and what the rest of the line has to look like
#  for it to be that statement (rather than, say, a call of a function with that name)
other_language_func_def_re = lazy_regex(r"[ \t]+[^\W\d]\w*[ \t]*[(<]", re.U)
other_language_block_re = lazy_regex(r"[^\n\x0c]*[:{][ \t]*(?:\x0c|\Z)")
other_language_one_line_block_re = lazy_regex(r"[^\n\x0c:]*(?:[{][ \t]*(?:\x0c|\Z)|:(?!=))")
other_language_statement_keywords = {
    "function": ("def", other_language_func_def_re),
    "func": ("def", other_language_func_def_re),
    "fn": ("def", other_language_func_def_re),
    "fun": ("def", other_language_func_def_re),
    "catch": ("except", other_language_block_re),
    "switch": ("match", other_language_one_line_block_re),
    "elsif": ("elif", other_language_one_line_block_re),
    "elseif": ("elif", other_language_one_line_block_re),
    "foreach": ("for", other_language_one_line_block_re),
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
negated_block_re = lazy_regex(
    r"(" + "|".join(negated_block_keywords) + r")[ \t]+((?:[^:()\[\]\n]|\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\])+?)[ \t]*:(?:[ \t]+(?!=)\S.*)?\Z",
    re.U,
)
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
# a block keyword's line that ends with '{' rather than ':' (where the newlines in brackets are form feeds), but not one that ends
#  with the start of a set or dict, as in 'def f(x) = {' or 'for x in {'
brace_block_re = lazy_regex(
    r"(?:(?:if|elif|for|while|with|except|(?:(?:async|match|addpattern|copyclosure|recursive|yield)[ \t]+)*(?:def|data)|class|match|case)\b"
    + r"[^\n\x0c]*(?:[)\]?" + unwrapper + r"]|\.\w+|(?<![\w.])(?!(?:in|is|if|then|else|and|or|not)\b)\w+)|(?:else|try|finally)\b)"
    + r"[ \t]*\{[ \t]*(?:\x0c|\Z)",
    re.U,
)
# a data type with an empty block in '{}', as in 'data A(x) {}'
empty_data_block_re = lazy_regex(r"((?:\w+[ \t]+)*data[ \t]+\w+[ \t]*\([^\n\x0c{}]*[\w)])([ \t]*\{[ \t\x0c]*\})[ \t]*\Z", re.U)
brace_block_message = "blocks start with ':' and are indented, rather than being in '{...}'"
# a block in '{...}' on one line, as in 'def f(x) { return x }' or 'else { y }' (but not a set or dict, as in
#  'for x in {1, 2}')
one_line_brace_block_re = lazy_regex(
    r"(?:(?:if|elif|for|while|with|except|def|data|class|match|case)\b[^\n\x0c{:]*?(?:[)\]" + unwrapper + r"]|(?<![\w.])(?!(?:in|is|if|else|and|or|not)\b)\w+)|(?:else|try|finally)\b)"
    + r"([ \t]*\{[ \t]*)([^\n\x0c]*?)[ \t;]*\}\Z",
    re.U,
)
# a one-line block followed by its 'elif', 'else', 'except', or 'finally' on the same line, as in 'if x: a else: b'
same_line_continuation_re = lazy_regex(
    r"(?:(?:async[ \t]+)?for|if|elif|else|while|try|except|finally)\b[^\n]*:[ \t]*[^\s#][^\n]*?[^\w.](elif\b|else(?=[ \t]*:)|except\b|finally(?=[ \t]*:))",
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
    # (most lines don't have a comment, and this gets called for a lot of them)
    return (comment_hold_re.sub("", line) if "#" in line else line).rstrip()


def code_end(text):
    """Get where the code in processed text ends, without any comments, blank lines, or indentation markers after it."""
    end = None
    while len(text) != end:
        end = len(text)
        text = text.rstrip(indent_chars + " \t\n\x0c")
        comment_match = comment_hold_re.search(text, text.rfind("\n") + 1)
        if comment_match:
            text = text[:comment_match.start()]
    return end


def line_start_op_message(op):
    """The message for a line that starts with the given operator."""
    return "a line can't start with '" + op + "'; to continue the expression from the line before, put parentheses around the whole expression"


def code_line_at(original, loc):
    """Get (where its code starts, its code without any comment) for the line containing loc."""
    start, end = line_bounds(original, loc)
    code = strip_line(original[start:end])
    return end - len(code), strip_comment(code)


def nth_line_start(text, ln):
    """Get where the line with the given number (counting from 1) starts in text."""
    start = 0
    for _ in range(ln - 1):
        start = text.find("\n", start) + 1 or len(text)
    return start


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


# the name of the function that a line starts to define
def_header_name_re = lazy_regex(
    r"(?:(?:async|match|addpattern|copyclosure|recursive|yield|case)[ \t]+)*def[ \t]+([^\W\d]\w*)[ \t]*[(\[:]",
    re.U,
)


def block_starts(original, loc):
    """Get (start index, line) for the line that loc is in, and then for each of the lines whose blocks it's in, innermost first."""
    line_start, line_end = line_bounds(original, loc)
    header = line_start, original[line_start:line_end]
    while header is not None:
        yield header
        header = enclosing_header(original, header[0])


def other_function_of(original, bind_loc, loc):
    """Get the name of the function whose body binds what's at bind_loc, if loc isn't in it, otherwise None."""
    # (not that of one that has it as a parameter, since unrelated functions often have parameters with the same names)
    for start, line in block_starts(original, bind_loc):
        stripped = strip_line(line)
        if re.match(r"(?:match[ \t]+)?(?:class|data|union)\b", stripped):
            return None
        header_match = def_header_name_re.match(stripped)
        if header_match:
            return None if start + len(line) > bind_loc or any(start == other_start for other_start, _ in block_starts(original, loc)) else header_match.group(1)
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


def typed_pattern_message(cls, name):
    """Get (message, how to match an instance of the class cls and call it name) for a pattern that's a type and a name, as
    in 'case int n:' or Haskell's 'case Some x:'."""
    instance_pattern = class_instance_pattern(cls, name)
    return (
        "use '" + instance_pattern + "' to match an instance of '" + cls + "' and call it '" + name + "'"
        + ("" if cls in self_matching_classes else " (or '" + cls + "(" + name + ")' to match its first field)"),
        instance_pattern,
    )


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


def piped_placeholder(original, loc):
    """If the '_' at loc is in an expression that something is piped into, as in 'x |> _ + 1', where an implicit lambda
    ('x |> => _ + 1') was likely meant, get that expression, or else None."""
    if not original.startswith("_", loc) or re.match(r"\w", original[loc + 1:loc + 2]):
        return None
    line_start, line_end = line_bounds(original, loc)
    open_index = unclosed_bracket(original[line_start:loc], loc - line_start)
    start = line_start if open_index is None else line_start + open_index + 1
    before = top_level_text(original[start:loc])
    pipe = max([-1] + [found.end() for found in re.finditer(r"\|\??\*{0,2}>", before)])
    if pipe == -1 or re.search(r"=>|->|(?<![\w.])lambda(?!\w)", before[pipe:]):
        return None
    close_index = closing_bracket(original, loc, line_end)
    code = strip_comment(original[start + pipe:close_index if close_index is not None else line_end])
    stage = code[:re.search(r"\|\??\*{0,2}>|[,;\x0c]|\Z", top_level_text(code)).start()].strip(" \t")
    # (only an expression that uses '_', rather than '_' as a function, as in gettext's '_("hello")')
    if re.match(r"_[ \t]*(?:\(|\Z)", stage) or re.search(r"=>|->|(?<![\w.])lambda(?!\w)", stage):
        return None
    return stage


# a definition of a type as several others, as in Haskell and F#'s 'type Shape = Circle of float | Square of float'
type_variants_re = lazy_regex(r"type[ \t]+([^\W\d]\w*)[ \t]*=(?!=)[ \t]*(.+)", re.U)
# a lambda with more than one parameter without parentheses around them, as in 'x, y => x + y'
unparenthesized_lambda_re = lazy_regex(r"(?:^|[(=,\[{]|\|>)[ \t\x0c]*((?:[^\W\d]\w*[ \t\x0c]*,[ \t\x0c]*)+[^\W\d]\w*)[ \t\x0c]*(=>|->)", re.U)


def misread_names_message(original, loc, name, is_undefined):
    """If the undefined name at loc is only there because of code written as in another language, or that means something else
    than it looks like, as in 'type Shape = Circle | Square', '{a: 1}', 'f$(x, y => x + y)', 'class Point(x, y)', or
    'x is [a, b]', get (what identifies the mistake, the message, suggestion, where the message points (or None for the name),
    the names that are undefined because of it wherever they're used), or else None. The message is None if something else
    explains it. is_undefined is a function that determines if a given name is undefined at loc."""
    if not original.startswith(name, loc):
        return None
    code_start, code = code_line_at(original, loc)
    before, after = original[code_start:loc], original[loc + len(name):code_start + len(code)]
    open_index = unclosed_bracket(before, len(before))

    # Haskell's '[x | x <- xs]', whose '<-' gets a warning
    if open_index is not None and before[open_index] == "[" and "<-" in code:
        close_index = closing_bracket(code, loc - code_start, len(code))
        if re.search(r"(?<!\|)\|(?!\|).*[\w)\]][ \t\x0c]*<-[ \t\x0c]*[\w(\[]", top_level_text(code[open_index + 1:close_index]), re.U):
            return (("comprehension", code_start + open_index), None, None, None, ())

    # variants of a type
    found = type_variants_re.match(code)
    if found:
        variants = [variant.strip() for variant in split_top_level(found.group(2), "|")]
        has_of = any(re.match(r"[A-Z]\w*[ \t]+of\b", variant) for variant in variants)
        if has_of or len(variants) > 1 and all(re.match(r"[A-Z]\w*\Z", variant) and is_undefined(variant) for variant in variants):
            return (("variants" if has_of else "undefined variants", code_start), variants_message(found.group(1), "'type " + found.group(1) + " = ...'"), None, None, [variant.split()[0] for variant in variants if variant])

    # TypeScript's object types
    found = re.match(r"type[ \t]+([^\W\d]\w*)[ \t]*=[ \t]*\{", code, re.U)
    if found and open_index == found.end() - 1 and re.match(r"[ \t]*:(?![:=])", after):
        return (("fields", code_start), "for a type with fields, use 'data " + found.group(1) + "(" + name + ": <type>, ...)'", None, code_start, ())

    # the keys of a dict
    if open_index is not None and before[open_index] == "{" and re.search(r"[{,][ \t\x0c]*\Z", before) and re.match(r"[ \t]*:(?![:=])", after):
        return (("keys", code_start + open_index), "for the string '" + name + "' as a key, put quotes around it", (name, '"' + name + '"'), None, ())

    # the parameters of a lambda
    for found in unparenthesized_lambda_re.finditer(code):
        params, arrow = found.groups()
        names = [param.strip() for param in params.split(",")]
        body = original[code_start + found.end():expression_end(original, code_start + found.end())]
        if name in names[:-1] and code_start + found.start(1) <= loc <= code_start + found.end() + len(body) and re.search(r"(?<![\w.])" + name + r"(?!\w)", body, re.U):
            return (
                ("params", code_start + found.start(1)),
                "a lambda with more than one parameter needs parentheses around them, as in '(" + ", ".join(names) + ") " + arrow + " ...'",
                (code[found.start(1):found.end()], "(" + params + ") " + arrow),
                code_start + found.start(1),
                (),
            )

    # the fields of a class
    found = re.match(r"class[ \t]+([^\W\d]\w*)(?:[ \t]*\[[^\[\]]*\])?[ \t]*\(([ \t\x0c]*[^\W\d]\w*[ \t\x0c]*(?:,[ \t\x0c]*[^\W\d]\w*[ \t\x0c]*)*),?[ \t\x0c]*\)", code, re.U)
    if found and loc < code_start + found.end():
        fields = [field.strip() for field in found.group(2).split(",")]
        if all(not field[0].isupper() and is_undefined(field) for field in fields):
            return (
                ("fields", code_start),
                "what's in parentheses after a class's name is its base classes; for one with fields, use 'data " + found.group(1) + "(" + ", ".join(fields) + ")'",
                None,
                None,
                fields,
            )

    # a pattern after an 'is'
    #  (which could be a call of a function if it isn't of a class)
    found = re.search(r"(?<![\w.])(is(?:[ \t]+|(?=[\[(]))(?:not(?:[ \t]+|(?=[\[(])))?)((?:(?:" + "|".join(builtin_type_names) + r"|(?:\w+\.)*[A-Z]\w*)[ \t]*\(|[\[(]).*)", code[:loc - code_start], re.U)
    #  (not just something in parentheses, as in 'x is (y)')
    if found and open_index is not None and not (found.group(2).startswith("(") and "," not in code[found.start(2):]):
        pattern_loc = found.start(2)
        pattern_open = code.index(found.group(2)[re.search(r"[\[(]", found.group(2)).start()], pattern_loc)
        pattern_end = closing_bracket(code, pattern_open + 1, len(code))
        if pattern_end is not None and loc - code_start < pattern_end:
            pattern = on_one_line(code[pattern_loc:pattern_end + 1])
            can_quote = len(pattern) <= max_quoted_params_len and not any(c in pattern for c in unquotable_chars)
            names = [found_name for found_name in re.findall(r"(?<![\w.])[^\W\d]\w*(?!\w|[ \t]*[.(])", pattern[pattern_open - pattern_loc:], re.U) if is_undefined(found_name)]
            return (
                ("is", code_start + found.start(1)),
                "'is' checks whether two things are the same object; to match a pattern, use 'match " + (pattern if can_quote else "<pattern>") + " in <value>:', or 'matches' to only test it",
                None,
                None,
                names,
            )

    # a comment from another language, as in 'x = 1  -- comment'
    if re.search(r"[ \t]--[ \t]*\Z", before):
        return (("comment", code_start), "'--' is two '-'s; to start a comment, use '#'", ("--", "#"), None, ())

    # a string in '`'s
    if after.startswith("`") and re.search(r"(?:^|[=(\[{,+])[ \t]*`\Z", before) and re.match(r"`[ \t]*(?:[)\]},+]|\Z)", after):
        return (("backticks", loc), "backticks call a function, as in 'x `f` y'; for a string, use quotes", ("`" + name + "`", '"' + name + '"'), None, ())

    # Kotlin's 'xs.map { it * 2 }'
    if name == "it" and (re.search(r"\|>[^|]*\Z", before) or open_index is not None and re.search(r"[\w$]\Z", before[:open_index], re.U)):
        return (("it", code_start), "for a function of its argument, use a lambda, as in 'x => x + 1', or an implicit lambda, as in '=> _ + 1'", None, None, ())
    return None


# a one-line function that starts with an assignment to a type, as in 'def f(x: int): int = x', up to the type
def_with_colon_type_re = lazy_regex(r"(?:(?:async|match|addpattern|copyclosure|recursive)[ \t]+)*def[ \t]+[^\W\d][\w.]*[ \t]*(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\][ \t]*)?\((?:[^()]|\([^()]*\))*\)[ \t]*:[ \t]*\Z", re.U)


# what shows where a case ends: brackets, and the ends of lines, along with the start of a block after them
case_structure_re = lazy_regex(r"[()\[\]{}]|" + closeindent + r"|\n(?:[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*\n)*" + openindent + r"|" + openindent + r"|\n")


def case_text_after(original, loc):
    """Get what comes after loc in the case that starts in its line: the rest of its pattern, its guard, and its body."""
    case_start, _ = code_line_at(original, loc)
    brackets, indents = 0, 0
    for char_match in case_structure_re.finditer(original, case_start):
        char = char_match.group(0)
        if char in "([{":
            brackets += 1
        elif char in ")]}":
            brackets -= 1
        elif char == closeindent:
            indents -= 1
        elif openindent in char:
            indents += 1
            continue
        if indents <= 0 and brackets <= 0 and (char == "\n" or char == closeindent) and char_match.start() >= loc:
            return original[loc:char_match.start()]
    return original[loc:]


def misread_type_message(original, loc, name, data_type_fields={}, is_other_type=False):
    """If the name of a type that's being assigned to at loc is there because of a type written as in another language, as in
    'def f(x: int): int = x', or a pattern that was meant to match instances of it, as in 'case int:', get (the message,
    suggestion, what identifies the mistake), or else None. data_type_fields has the fields of the known data types, if known, and
    is_other_type is whether the name is that of a union, type alias, or class."""
    is_builtin = name in builtin_type_names
    if not (is_builtin or name[:1].isupper()) or not original.startswith(name, loc):
        return None
    code_start, code = code_line_at(original, loc)
    code_before = code[:loc - code_start]
    if (
        code_before.rstrip().endswith(":")
        and def_with_colon_type_re.match(code_before)
        and re.match(r"[ \t]*=(?!=)", code[len(code_before) + len(name):])
        # (the names of constants look like 'MAX_SIZE', unlike those of types)
        and (len(name) == 1 or not name.isupper())
        # (as in 'def f(x): N = x + 1; return N')
        and ";" not in top_level_text(code[len(code_before):])
    ):
        return (
            "this function's body just assigns to '" + name + "' (to give the type of what a function returns, use '->' instead of ':', as in 'def f(x) -> " + name + " = ...')",
            None,
            ("return type", code_start),
        )
    if (is_builtin or is_other_type or name in data_type_fields) and re.match(r"case\b", code) and in_pattern(original, loc) and re.search(r"(?:case|[(\[,|])[ \t\x0c]*\Z", code_before) and re.match(r"[ \t\x0c]*(?:[:,)\]=|]|(?:if|as)\b)", original[loc + len(name):]):
        # (a data pattern has to match all of the data type's fields)
        pattern = name + "(" + ", ".join(data_type_fields.get(name) or ()) + ")"
        return (
            "the name '" + name + "' in a pattern matches anything and gets assigned to it (to match an instance of '" + name + "', use '" + pattern + "')",
            (name, pattern),
            ("type pattern", code_start),
        )
    return None


def imported_name_pattern_hint(original, loc, name):
    """Get what to start the hint in the warning about the given imported name being assigned to at loc with if that's in a pattern that
    was probably meant to match instances of it, as in 'case Leaf:' after 'from tree import Leaf', or what it's equal to."""
    if not (
        name[:1].isupper()
        and in_pattern(original, loc)
        and re.search(r"(?:\b(?:case|match)|[(\[,|=:])[ \t\x0c]*\Z", original[max(0, loc - 50):loc])
        and re.match(r"[ \t\x0c]*(?:[:,)\]}=|]|(?:if|as|in|and|or)\b)", original[loc + len(name):])
    ):
        return ""
    # (the names of constants look like 'MAX_SIZE', unlike those of types)
    elif len(name) > 1 and name.isupper():
        return "to match what's equal to it, use '==" + name + "', or "
    else:
        # (a data pattern has to match all of the data type's fields)
        return "to match an instance of it, use '" + name + "()', with patterns for its fields if it's a data type, or "


# a function that returns something only if it has a 'return' (rather than a generator)
returning_def_re = lazy_regex(r"(?:(?:async|match|addpattern|copyclosure|recursive)[ \t]+)*def[ \t]+[^\W\d]", re.U)
# the case of a 'case def' (if it's in one)
case_def_case_re = lazy_regex(r"(?:match[ \t]+)?case[ \t]*\(")


def def_without_return(original, loc, end, names=None):
    """If the statement at original[loc:end] ends a function (or a case of a 'case def'), or one of the branches of an 'if' or
    'match' that ends one, such that in many other languages, the function would return it, get (where the function starts, and
    whether it's a case), or else None. If names, the names that the statement uses, is given, it has to use one of the
    function's parameters."""
    line_start, line_end = line_bounds(original, loc)
    # what the function is, going out from the statement through the headers that it's in
    level = indentation_of(original[line_start:line_end])
    header_start, header = line_start, original[line_start:loc]
    if not strip_line(header).strip():
        header_start, header = enclosing_header(original, loc) or (None, None)
    while header is not None:
        header_code = strip_line(header)
        if returning_def_re.match(header_code) or case_def_case_re.match(header_code) and in_case_def(original, header_start):
            break
        if not re.match(r"(?:if|elif|else|match|case)\b", header_code):
            return None
        header_start, header = enclosing_header(original, header_start) or (None, None)
    else:
        return None
    # (what comes before the function's name in its header can't have a '(' in it)
    params = re.match(r"[^(]*\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)[ \t]*(?:->[^:]*|if\b[^:]*)?:(?!=)", strip_comment(header_code))
    if not params or names is not None and not names & set(re.findall(r"(?<![\w.])[^\W\d]\w*", params.group(1), re.U)):
        return None
    # (only the end of the line can come after the statement, and then only other branches)
    if original[end:line_end].strip(" \t") and not comment_hold_re.match(original[end:line_end]):
        return None
    def_level = indentation_of(original[header_start:line_bounds(original, header_start)[1]])
    def_end = len(original)
    next_start = line_end + 1
    while next_start < len(original):
        next_end = line_bounds(original, next_start)[1]
        next_line = original[next_start:next_end]
        next_code = strip_comment(strip_line(next_line))
        if next_code:
            next_level = indentation_of(next_line)
            if next_level <= def_level:
                def_end = next_start
                break
            if next_level <= level:
                if not re.match(r"(?:elif|else|case)\b", next_code):
                    return None
                level = next_level
        next_start = next_end + 1
    # (a generator doesn't return anything)
    if re.search(r"(?<![\w.])yield\b", original[header_start:def_end]):
        return None
    return (header_start, case_def_case_re.match(header_code) is not None)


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


def is_annotation(original, loc):
    """Whether what's at loc comes right after the ':' or '->' of a type annotation, rather than e.g. the ':' of a dict."""
    line_start, _ = line_bounds(original, loc)
    before = original[line_start:loc]
    if re.search(r"->[ \t]*\Z", before):
        return True
    if not re.search(r"\w[ \t]*:[ \t]*\Z", before):
        return False
    open_index = unclosed_bracket(original, loc)
    if open_index is None:
        return re.match(r"[ \t]*[^\W\d][\w.]*[ \t]*:[ \t]*\Z", before, re.U) is not None
    return original[open_index] == "(" and is_param_list(original, open_index)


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
        and not re.match(r"match[ \t]+(?:def|addpattern|yield|copyclosure|recursive|data|class|async|with)\b", stripped)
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
        or re.match(r"case\b.*[=:]\Z", outer_code) and not ends_with_where_re.search(outer_code) and in_match_expr(original, outer_header[0])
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


# the header of a try statement and that of an except clause that handles NameErrors
try_header_re = lazy_regex(r"try[ \t]*:")
except_name_error_re = lazy_regex(r"except\b[ \t]*(?:\*[ \t]*)?(?::|[^\n:]*(?<!\w)NameError\b)")
function_header_re = lazy_regex(r"(?:(?:async|match|addpattern|case|copyclosure|recursive|yield)[ \t]+)*def\b")


def in_try_for_name_error(original, loc):
    """Whether the code at loc runs in the body of a try statement that handles any NameError that it raises."""
    line_start, _ = line_bounds(original, loc)
    header = (line_start, original[line_start:loc])
    while header is not None:
        code = strip_line(header[1])
        # (a function doesn't run where it's defined)
        if function_header_re.match(code):
            return False
        if try_header_re.match(code):
            header_indent = indentation_of(header[1])
            for _, line in lines_after_block(original, header):
                clause = strip_line(line)
                if indentation_of(line) > header_indent:
                    continue
                if indentation_of(line) < header_indent or not clause.startswith("except"):
                    break
                if except_name_error_re.match(clause):
                    return True
        header = enclosing_header(original, header[0])
    return False


# a 'where:' on a line of its own (rather than after the statement whose names its block defines)
where_line_re = lazy_regex(r"where[ \t]*:\Z")
# the same, but possibly missing its ':' or with its block after it, as in 'where' or 'where y = 1'
where_line_start_re = lazy_regex(r"where[ \t]*(?::|$|\n|#\d|[^\W\d]\w*(?:[ \t]*[(,][^=\n]*)?[ \t]*=(?!=))", re.U)
# a 'where:' at the end of a line, whether on its own or after its statement
ends_with_where_re = lazy_regex(r"(?<![\w.])where[ \t]*:\Z")


# a 'where:' with (the start of) its block after it on the same line
where_colon_re = lazy_regex(r"(?<![\w.])where[ \t]*:(?!=)")


def enclosing_where(original, loc):
    """Get (where the statement that it's for starts, where its block ends, where the line with the 'where:' starts) for the innermost
    'where:' block that loc is in, or None."""
    line_start, line_end = line_bounds(original, loc)
    where_match = where_colon_re.search(top_level_text(original[line_start:loc]))
    if where_match:
        header = (line_start, original[line_start:line_end])
        block_end = line_end
    else:
        header = enclosing_header(original, loc)
        while header is not None and not ends_with_where_re.search(strip_comment(strip_line(header[1])).rstrip()):
            header = enclosing_header(original, header[0])
        if header is None:
            return None
        block_end = next(lines_after_block(original, header), (len(original), None))[0]
    stmt_start = header[0]
    # (one on a line of its own is for the match expression lined up with it)
    if strip_line(header[1]).startswith("where"):
        header_indent = indentation_of(header[1])
        for prev_start, prev_line in previous_lines(original, header[0]):
            if indentation_of(prev_line) <= header_indent:
                stmt_start = prev_start
                break
    return stmt_start, block_end, header[0]


def match_expr_where_without_colon(original, loc):
    """Get (message, where it points) if what makes the 'match' block whose case is at loc not a match expression is that the 'where:' after
    it is missing its ':', or None."""
    header = enclosing_header(original, loc)
    if header is None or not in_match_expr(original, loc):
        return None
    after = next(lines_after_block(original, header), None)
    if after is None or not re.match(r"where\b(?![ \t]*:)", strip_line(after[1])):
        return None
    return (missing_where_colon_message, after[0] + len(after[1]) - len(strip_line(after[1])))


missing_where_colon_message = "expected ':' and then an indented block after 'where' (as in 'where:' followed by 'y = 1')"


def is_last_in_block(original, header):
    """Whether the block of header, the (start index, line) of a processed line, is the last thing in the block that header is
    in, other than a 'where:' for it."""
    header_indent = indentation_of(header[1])
    for i, (_, line) in enumerate(lines_after_block(original, header)):
        if indentation_of(line) < header_indent:
            return True
        if i == 0 and not where_line_start_re.match(strip_line(line)) or i > 0 and indentation_of(line) == header_indent:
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


# the first line of a Haskell-style 'where' on a line of its own, as in 'where y = 1'
haskell_where_re = lazy_regex(r"where[ \t]+[^\W\d]\w*(?:(?:[ \t]+[^\W\d]\w*)+|[ \t]*\([^()]*\))?[ \t]*=(?![=>])", re.U)


# a 'where:' in brackets (where newlines are form feeds), and the first statement of its block
bracketed_where_re = lazy_regex(r"[ \t\x0c]*(where)[ \t\x0c]*:(?!=)([^;]*)")
where_block_stmt_re = lazy_regex(r"(?:[^\x0c]*[^\x0c=!<>:])?=(?!=)|(?:async|class|def|from|import)\b")


def bracketed_where_message(original, loc):
    """Get (message, where it points) if loc is at a 'where:' that's inside brackets, as in 'x = [y where: y = 1]', or None."""
    where_match = bracketed_where_re.match(original, loc)
    if not where_match:
        return None
    open_index = unclosed_bracket(original, loc)
    if open_index is None:
        return None
    # (what's after it could also be the body of a lambda with a parameter called where, or a value in a dictionary)
    if re.search(r"(?<![\w.])lambda\b[^:]*\Z", top_level_text(original[open_index + 1:loc]), re.U):
        return None
    block_start = where_match.start(2)
    block_end = closing_bracket(original, block_start, where_match.end())
    block = top_level_text(original[block_start:where_match.end() if block_end is None else block_end])
    if not where_block_stmt_re.match(block.lstrip(" \t\x0c")):
        return None
    return (
        "'where:' can't go inside brackets (put it at the end of the whole statement, after the last bracket, as in 'x = [y] where:')",
        where_match.start(1),
    )


# a statement whose expression is missing before its 'where:', as in 'return where:'
missing_where_item_re = lazy_regex(r"(?<![\w.])(return|yield(?:[ \t]+from)?|raise|assert|del)[ \t]+(where)[ \t]*:(?!=)", re.U)


def missing_where_item_message(original, loc):
    """Get (message, where it points) for a 'where:' right after the keyword of a statement on the line that parsing stopped on, as
    in 'return where:', or None."""
    line_start, line_end = line_bounds(original, loc)
    where_match = missing_where_item_re.search(original, line_start, line_end)
    if not where_match or unclosed_bracket(original, where_match.start(2)) is not None:
        return None
    kwd = where_match.group(1)
    return (
        "expected an expression between '" + kwd + "' and 'where:' (as in '" + kwd + " x where:'; only an assignment"
        + " can leave it out, as in 'x = where:')",
        where_match.start(2),
    )


# the assignments of a 'where:' on one line up to the '=' of one after a ',', as in 'x = y where: y = 1, z ='
comma_where_re = lazy_regex(r"(?<![\w.])where[ \t]*:[ \t]*[^\W\d]\w*[ \t]*=(?!=)[^=\n]*[^=\s!<>:,\n](,)[ \t]*[^\W\d]\w*[ \t]*\Z", re.U)


def comma_where_message(original, loc):
    """Get (message, where it points) if parsing stopped after the ',' between two assignments of a 'where:', as in
    'x = y + z where: y = 1, z = 2', or None."""
    line_start, line_end = line_bounds(original, loc)
    text = top_level_text(original[line_start:line_end])
    for equals_match in re.finditer(r"(?<![=!<>:])=(?![=>])", text):
        comma_match = comma_where_re.search(text[:equals_match.start()])
        if comma_match:
            if loc < line_start + comma_match.start(1):
                return None
            return ("the statements after 'where:' are separated by ';' rather than ',' (as in 'x = y + z where: y = 1; z = 2')", line_start + comma_match.start(1))
    return None


def misplaced_where_message(original, loc):
    """Get (message, where it points) if the line containing loc is a 'where:' on a line of its own that doesn't come right after
    a match expression or doesn't have a block after it, or loc is at a 'where:' after what isn't an expression in a case of one,
    or None. Can also have a suggestion, as in match_expr_stmt_message."""
    line_start, line_end = line_bounds(original, loc)
    line = original[line_start:line_end]
    where_start = line_start + len(line) - len(strip_line(line))
    match_expr_msg = (
        "the 'where:' of a match expression goes after its 'match' block, at the same indentation as the line with its 'match'"
        + " (and one for just one of its cases goes at the end of the line with the case's result, as in 'case 1 = y where:')"
    )
    if not where_line_re.match(strip_comment(strip_line(line))):
        where_match = re.compile(r"[ \t]*(where)[ \t]*:").match(original, loc)
        if where_match:
            case_equals = case_equals_index(strip_comment(strip_line(line)))
            if case_equals is not None and in_match_expr(original, loc):
                return match_expr_stmt_message(original, where_start + case_equals + 1)
        is_haskell_where = loc <= where_start + len("where ") and (haskell_where_re.match(strip_line(line)) or strip_comment(strip_line(line)).rstrip() == "where")
        #  (one with no ':' and with its block on the lines after it, where the parser can stop at the start of the block)
        prev = next(previous_lines(original, loc), None)
        if prev is not None and strip_comment(strip_line(prev[1])).rstrip() == "where" and indentation_of(line) > indentation_of(prev[1]):
            is_haskell_where = True
            where_start = prev[0] + len(prev[1]) - len(strip_line(prev[1]))
        #  (or a 'where:' with no block after it, where the parser can also stop at the start of the next line)
        elif prev is not None and loc <= where_start and where_line_re.match(strip_comment(strip_line(prev[1]))):
            return ("expected an indented block after 'where:'", prev[0] + len(prev[1]) - len(strip_line(prev[1])))
        if is_haskell_where:
            # (after a match expression, only the ':' is missing)
            where_line_start = line_bounds(original, where_start)[0]
            where_indent = indentation_of(original[where_line_start:line_bounds(original, where_start)[1]])
            header = next(((start, prev_line) for start, prev_line in previous_lines(original, where_line_start) if indentation_of(prev_line) <= where_indent), None)
            if header is not None and indentation_of(header[1]) == where_indent and in_match_expr(original, next(previous_lines(original, where_line_start))[0]):
                return (missing_where_colon_message, where_start)
            return ("'where' goes at the end of the line with the statement it's for, with a ':' and an indented block after it (as in 'x = y + 1 where:' followed by 'y = 1')", where_start)
        return None
    if not continued_on_next_line_re.match(original[line_start + len(strip_comment(line)):]):
        return ("expected an indented block after 'where:'", where_start)
    # one that's lined up with the cases of a match expression, or with an assignment function whose block ends with one
    for_match = in_match_expr(original, loc)
    where_match_is = ""
    if not for_match:
        indent = indentation_of(line)
        # the statement before it, and the last one in that statement's block, if any
        prev = last_in_prev = None
        for prev in previous_lines(original, loc):
            prev_indent = indentation_of(prev[1])
            if prev_indent <= indent:
                if prev_indent == indent and block_keyword_of(prev[1]) in ("elif", "else", "except", "finally"):
                    continue
                break
            if last_in_prev is None or prev_indent < indentation_of(last_in_prev[1]):
                last_in_prev = prev
            # (or a match expression inside of the block of the statement before it)
            if match_expr_header_re.search(strip_comment(strip_line(prev[1]))):
                where_match_is = ", which is further in than this"
        for_match = (
            last_in_prev is not None and is_match_header(last_in_prev[1])
            and indentation_of(prev[1]) == indent and assign_def_header_re.match(strip_comment(strip_line(prev[1])))
        )
    return (
        match_expr_msg.replace(" (and", where_match_is + " (and", 1)
        if for_match or where_match_is else
        "'where:' goes at the end of the line with the statement it's for, as in 'x = y where:' (only that of a match expression"
        + " goes on a line of its own, right after its 'match' block)",
        where_start,
    )


def match_expr_stmt_message(original, loc):
    """Get (message, where it points, suggestion) for the statement at loc where the result of a match expression's case has
    to be an expression, as in 'case 1 = return y', or in the last line of its block, as in 'z = y'."""
    line_start, line_end = line_bounds(original, loc)
    line = strip_line(original[line_start:line_end])
    line_loc = line_end - len(line)
    # (a pattern from another language with a ':' in it, as in 'case n: int = 1', which looks like 'case <pattern>: <result>')
    pattern_match = re.match(r"case[ \t]+(([^\W\d]\w*)[ \t]*:[ \t]*([^\W\d][\w.:]*))[ \t]*(?:if\b.*?)?(?<![=!<>:])=(?![=>])", line, re.U)
    if pattern_match and (cons_pattern_re.match(pattern_match.group(1)) or is_class_name(pattern_match.group(3))):
        pattern, name, cls = pattern_match.groups()
        message = cons_pattern_message(pattern)
        if message is None:
            message, instance_pattern = annotated_pattern_message(name, cls)
            return (message, line_loc + pattern_match.start(1), (pattern, instance_pattern))
        return (message, line_loc + pattern_match.start(1), None)

    code = original[loc:line_end]
    loc = line_end - len(strip_line(code))
    code = strip_comment(strip_line(code))
    what = "the result of a match expression's case" if line_loc != loc else "the last line of a match expression's case"
    word = re.match(r"\w*", code, re.U).group(0)
    if word == "return" and code != word:
        if line_loc != loc:
            case_header = strip_comment(line)[:-len(code)].rstrip()
        else:
            header = enclosing_header(original, loc)
            case_header = strip_comment(strip_line(header[1])) if header is not None else ""
        # (for 'case <pattern>: return <result>', which looks like a match statement's case but isn't one here)
        if re.match(r"case\b", case_header, re.U) and case_header.endswith(":"):
            return (
                "a match expression's cases are 'case <pattern> = <result>', without a 'return' (if this was meant to be a match"
                + " statement in a function that uses 'return', define the function with ':' instead of '=')",
                loc, ("return ", ""),
            )
        return (what + " doesn't need a 'return' (leave it off)", loc, ("return ", ""))
    if assigned_target_re.match(code):
        instead = "an assignment"
    elif word in hard_keywords:
        instead = ("an '" if word in ("if", "import", "assert", "async") else "a '") + word + "' statement"
    elif ";" in top_level_text(code):
        instead = "several statements separated by ';'" + ("" if line_loc == loc else " (put the others before it, in an indented block after the '=')")
    else:
        instead = "a statement"
    message = what + " has to be an expression, not " + instead
    if word in ("raise", "assert"):
        message += " (use '(" + word + ")(...)', which " + word + "s its argument, instead)"
    elif word == "if":
        message += " (use a conditional expression, as in 'if cond then a else b')"
    return (message, loc, None)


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


def in_whole_value_parens(original, loc):
    """Whether loc is right after a parenthesis (or on the line after it) that's right after the = or return in its line, and that
    isn't closed until the end of a line."""
    paren_index = unclosed_bracket(original, loc)
    if paren_index is None or original[paren_index] != "(" or strip_line(original[paren_index + 1:loc]).strip() or unclosed_bracket(original, paren_index) is not None:
        return False
    before = strip_line(original[line_bounds(original, paren_index)[0]:paren_index]).rstrip(" \t\x0c")
    if before != "return" and not plain_assign_eq_re.search(before + " ", len(before) - 1):
        return False
    close_ind = split_at_top_level(original, (), start=paren_index + 1, stop_at=")")[1]
    return re.compile(r"[ \t\x0c]*(?:#\d+" + unwrapper + r")?(?:\n|\Z)").match(original, close_ind + 1) is not None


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
                or plain_assign_eq_re.search(before + " ", len(before) - 1) and not plain_assign_eq_re.search(targets) and not re.match(r"lambda\b", before)
            ):
                if before.endswith("=") and ":" not in targets and block_keyword_of(before) is None and only_in_pattern_re.match(targets):
                    return ("a match expression can't be assigned to a pattern, so assign it to a variable first", match_start)
                continue
        if before.endswith("=>"):
            return (
                "a match expression can't be the body of a lambda, so define a function for it, as in 'def f(x) = match x:', and use that",
                match_start,
            )
        if in_whole_value_parens(original, match_start):
            return ("a match expression can't go in parentheses, so leave them off (as in 'x = match ...:')", match_start)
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
    r"(?:^match[ \t]+|^|(?<=[(\[,])|(?<=[(\[,][ \t]))[ \t]*([^\W\d]\w*)([ \t]*(::|\+)[ \t]*)([^\W\d]\w*)(?![\w.(\[{])",
    re.U,
)
# the same, with a class pattern on at least one side, as in 'Comment(text) + rest'
class_pattern_re = r"[^\W\d][\w.]*\((?:[^()]|\([^()]*\))*\)"
class_split_re = lazy_regex(
    r"(?:^match[ \t]+|^|(?<=[(\[,])|(?<=[(\[,][ \t]))[ \t]*(?:(" + class_pattern_re + r")|([^\W\d]\w*))([ \t]*(::|\+)[ \t]*)"
    r"(?:(" + class_pattern_re + r")|([^\W\d]\w*|\[[^\[\]]*\]))(?![\w.(\[{])",
    re.U,
)
# a split pattern with a starred name in the sequence pattern on at least one side, as in '[first, *_] + [last]'
split_part_re = r"(?:[\[(][^()\[\]\n]*[\])]|[^\W\d]\w*)"
starred_split_re = lazy_regex(
    r"(?:^match[ \t]+|^|(?<=[(\[,])|(?<=[(\[,][ \t]))(?<!\w[(\[])[ \t]*(" + split_part_re + r")([ \t]*(::|\+)[ \t]*)(" + split_part_re + r")(?![\w.(\[{])",
    re.U,
)
# a split pattern with only names and other patterns in parentheses in it, as in '("a" | "b") + rest'
in_parens_re = r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)"
parens_split_re = lazy_regex(
    r"(?:^match[ \t]+|^|(?<=[(\[,|])|(?<=[(\[,|][ \t]))[ \t]*(?:(" + in_parens_re + r")|[^\W\d]\w*)[ \t]*(::|\+)[ \t]*"
    r"(?:(" + in_parens_re + r")|[^\W\d]\w*)(?![\w.(\[{])(?![ \t]*(?:::|\+))",
    re.U,
)
# a class pattern without parentheses next to a string or sequence pattern, as in '"a" + str(rest)'
class_after_literal_re = lazy_regex(r"[\])" + unwrapper + r"][ \t]*(::|\+)[ \t]*(" + class_pattern_re + r")", re.U)
# a split pattern whose first part ends with an 'as', as in '"a" as x + rest'
as_split_re = lazy_regex(r"(?<![\w.])as[ \t]+[^\W\d]\w*[ \t]*(::|\+)", re.U)
starred_part_re = lazy_regex(r"[\[(](?:.*,)?[ \t]*\*[ \t]*([^\W\d]\w*)[ \t]*(?:,.*)?[\])]\Z", re.U)


# the '=' or '==' of an equality check after a keyword argument's name, as in 'f(x= =y)', or the '=' of a keyword argument
#  without a name, as in 'f(=x)', and what a line with a pattern in it has
keyword_arg_equals_re = lazy_regex(r"[(,][ \t\x0c]*(?:([^\W\d]\w*)[ \t]*=[ \t\x0c]+)?(={1,2})(?![=>])[ \t]*[\w(\[{" + strwrapper + r"-]", re.U)
pattern_word_re = lazy_regex(r"(?<![\w.])(?:match|matches|case|for|def|except|as|data)\b")


def pattern_keyword_arg_message(original, endpoint):
    """Get (message, where it points) for a keyword argument that's written as in a pattern, as in 'f(x= =y)' or 'f(=x)' (which
    the parser can go past, since what they're in could be a pattern), or None."""
    code_start, code = code_line_at(original, endpoint)
    if pattern_word_re.search(code):
        return None
    for found in keyword_arg_equals_re.finditer(code):
        name, loc = found.group(1), code_start + found.start(2)
        call_open = unclosed_bracket(original, loc)
        if (
            loc > endpoint
            or not name and found.group(2) != "="
            or call_open is None
            or original[call_open] != "("
            or not re.search(r"[\w)\]$]\Z", original[:call_open], re.U)
        ):
            continue
        # (what's being assigned to is a pattern)
        call_close = closing_bracket(original, loc, len(original))
        if call_close is None or re.search(r"(?<![=!<>])=(?![=>])", top_level_text(original[call_close + 1:line_bounds(original, call_close)[1]])):
            continue
        if name:
            return ("a keyword argument has just one '=' (as in '" + name + "=y'; only a pattern can have an equality check after the '=')", loc)
        return ("a keyword argument needs a name before its '=' (to pass a variable as the argument with the same name, put the '=' after it, as in 'f(x=)')", loc)
    return None


# a class pattern joined with a string in a pattern, as in 'int(n) + "px"' or 'str(key) + ":" + int(value)'
string_split_re = lazy_regex(
    strwrapper + r"\d+" + unwrapper + r"[ \t]*\+[ \t]*([^\W\d][\w.]*)\(([^\W\d]\w*)?\)(?![\w.(\[{])"
    r"|(?<![\w.])([^\W\d][\w.]*)\(([^\W\d]\w*)?\)[ \t]*\+[ \t]*" + strwrapper,
    re.U,
)


def string_split_message(text, start, end, loc):
    """Get (message, loc) for a string pattern in text[start:end] with a class pattern that starts at or before loc in it, or None."""
    for split_match in string_split_re.finditer(text[start:end]):
        cls_group = 1 if split_match.group(1) else 3
        cls_loc = start + split_match.start(cls_group)
        cls, name = split_match.group(cls_group), split_match.group(cls_group + 1) or "_"
        if cls_loc <= loc:
            return (
                "what's joined with a string in a pattern has to be a name, which matches a string (as in '" + name + "')"
                + ("" if cls == "str" else " or, to convert it, a view pattern in parentheses (as in '(" + cls + " -> " + name + ")', which raises any error that '" + cls + "' does, or '(safe_call$(" + cls + ") -> Expected(" + name + "))', which just doesn't match then)"),
                cls_loc,
            )
    return None


def bare_split_message(text, start, end, loc):
    """Get (message, loc, suggestion) for a split pattern in text[start:end] with a name on both sides that ends at or
    before loc, as in 'case x :: rest:' or 'def f(h + t)', or with a class pattern that isn't in brackets that starts before
    loc, as in 'Comment(text) + rest = xs', or with a starred name in it, as in '[first, *_] + [last] = xs', or None."""
    message_and_loc = string_split_message(text, start, end, loc)
    if message_and_loc is not None:
        return message_and_loc
    for split_match in bare_split_re.finditer(text[start:end]):
        if start + split_match.end() > loc or split_match.group(1) in reserved_vars or split_match.group(4) in reserved_vars:
            continue
        name, op_text, rest = split_match.group(1), split_match.group(2), split_match.group(4)
        return (
            "the patterns on both sides of '" + split_match.group(3) + "' are names, but one of them has to be a sequence"
            + " pattern in brackets (to match the first item, use '[" + name + "]" + op_text + rest + "'"
            # (sequence patterns only match strings until v4, and give a list for the rest of one)
            + (", or, for a string, get its first character and the rest with [0] and [1:] instead)" if split_match.group(3) == "+" else ")"),
            start + split_match.start(1),
            (name + op_text + rest, "[" + name + "]" + op_text + rest),
        )
    for split_match in class_split_re.finditer(text[start:end]):
        first_cls, first_name, op_text, op, second_cls, second_name = split_match.groups()
        cls = first_cls or second_cls
        if start + split_match.start(3) > loc or cls is None or not is_class_name(cls.split("(")[0]):
            continue
        old = (first_cls or first_name) + op_text + (second_cls or second_name)
        new = (first_name or "[" + first_cls + "]") + op_text + (second_name or "[" + second_cls + "]")
        can_quote = not any(c in old for c in unquotable_chars)
        return (
            "the patterns on both sides of '" + op + "' have to match sequences, so a pattern for one item needs brackets around it (as in '"
            + (new if can_quote else "[" + cls.split("(")[0] + "(...)] " + op + " rest") + "')",
            start + split_match.start(3) - len(first_cls or first_name),
            (old, new) if can_quote else None,
        )
    for split_match in starred_split_re.finditer(text[start:end]):
        first, op_text, op, second = split_match.groups()
        first_star, second_star = starred_part_re.match(first), starred_part_re.match(second)
        if start + split_match.start(2) > loc or not (first_star or second_star):
            continue
        old = first + op_text + second
        # (anything else next to them would also match any number of items, so there's no telling what was meant)
        new = None
        if not re.match(r"[ \t]*(?:::|\+)", text[start + split_match.end():end]) and (first_star is None or second_star is None) and first[0] in "[(" and second[0] in "[(":
            inner = [part[1:-1].strip().rstrip(",").rstrip() for part in (first, second)]
            new = first[0] + ", ".join(items for items in inner if items) + ("]" if first[0] == "[" else ")")
            if any(c in new for c in unquotable_chars):
                new = None
        return (
            "a sequence pattern next to a '" + op + "' can't have a starred name in it, like '*" + (first_star or second_star).group(1)
            + "' (instead of '" + op + "', use a single sequence pattern with a starred name in it, as in '" + (new or "[first, *middle, last]") + "')",
            start + split_match.start(1),
            (old, new) if new is not None else None,
        )
    # (what says where one part ends has to be a string or sequence pattern itself, rather than another pattern of them)
    for split_match in parens_split_re.finditer(text[start:end]):
        first, op, second = split_match.groups()
        if start + split_match.start(2) > loc:
            continue
        for part, part_start in ((first, split_match.start(1)), (second, split_match.start(3))):
            while part is not None and re.match(r"\(" + in_parens_re + r"\)\Z", part):
                part, part_start = part[1:-1], part_start + 1
            inside = None if part is None else top_level_text(part[1:-1])
            if inside is None or "," in inside:
                continue
            literal = "[x]" if op == "::" or "[" in inside else '"a"'
            needs_literal = "one side of '" + op + "' in a pattern has to be a string or a sequence in brackets" if op == "+" else "one side of '::' in a pattern has to be a sequence in brackets"
            if re.search(r"\bas[ \t]+[^\W\d]\w*[ \t]*\Z", inside, re.U):
                return (
                    needs_literal + ", without an 'as' (to give a name to the whole pattern, put the 'as' at the end, as in '"
                    + literal + " " + op + " rest as whole')",
                    start + part_start,
                )
            if re.search(r"\||\bor\b", inside):
                other_literal = "[_, x]" if literal == "[x]" else '"b"'
                return (
                    needs_literal + ", rather than several alternatives in parentheses (give each alternative its own '" + op + "', as in '"
                    + literal + " " + op + " rest | " + other_literal + " " + op + " rest')",
                    start + part_start,
                )
    for split_match in class_after_literal_re.finditer(text[start:end]):
        op, cls = split_match.groups()
        if start + split_match.start(1) <= loc and is_class_name(cls.split("(")[0]):
            can_quote = not any(c in cls for c in unquotable_chars)
            return (
                "only names, strings, and sequences in brackets can be next to a '" + op + "' in a pattern without parentheses around them (use '"
                + op + " (" + (cls if can_quote else cls.split("(")[0] + "(...)") + ")')",
                start + split_match.start(2),
                (cls, "(" + cls + ")") if can_quote else None,
            )
    for split_match in as_split_re.finditer(top_level_text(text[start:end])):
        op = split_match.group(1)
        if start + split_match.end() <= loc + 1:
            return (
                "an 'as' in a pattern can't have a '" + op + "' after it (to give a name to the whole pattern, put the 'as' at the end, as in '[x] " + op + " rest as whole')",
                start + split_match.start(),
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
        # (an '=' for the '==' in a conditional expression, as in 'x = f(1) if y = 2 else 3')
        or re.search(r"(?<![\w.])if\b", top_level_text(text))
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


# what ends (or might end) a pattern after 'matches'
matches_pattern_end_re = lazy_regex(r"(?<![\w.])(?:if|else|and|or|for)\b|(?<!:):(?![:=])|=(?!=)|=>", re.U)

# what comes before a pattern in the middle of a line, the keyword right before it, and what comes after it
inner_pattern_starts = (
    (lazy_regex(r"(?:match[ \t]+)?(?:async[ \t]+)?with\b"), "as", lazy_regex(r"(?<!:):(?![:=])|,")),
    (lazy_regex(r"(?:async[ \t]+)?(?:match[ \t]+)?(?:async[ \t]+)?(?=for\b)"), "for", lazy_regex(r"(?<![\w.])in\b", re.U)),
)


def inner_pattern_at(original, endpoint):
    """If the parser stopped in the pattern after 'with ... as' or '[match] for' (or the 'for' of a comprehension), or right after one, get (where the pattern starts,
    where it ends, whether it's in a 'with' or a 'for'), or None."""
    code_start, code = code_line_at(original, endpoint)
    for before_regex, kwd, after_regex in inner_pattern_starts:
        before_match = before_regex.match(code)
        if not before_match:
            continue
        # (what a 'with' opens can all be in parentheses)
        paren_match = re.compile(r"[ \t]*\(").match(code, before_match.end()) if kwd == "as" else None
        close_index = closing_bracket(code, paren_match.end(), len(code)) if paren_match else None
        if close_index is not None and re.match(r"[ \t]*:", code[close_index + 1:]):
            code_start += paren_match.end()
            code = code[paren_match.end():close_index]
        top_code = top_level_text(code)
        # (a 'with' can have several patterns, of which the parser stopped in or right after the last one it got to)
        kwd_match = None
        for found in re.finditer(r"(?<![\w.])" + kwd + r"\b[ \t\x0c]*", top_code[:endpoint - code_start], re.U):
            kwd_match = found
        if kwd_match is None:
            continue
        end_match = after_regex.search(top_code, kwd_match.end())
        end = code_start + (end_match.start() if end_match else len(code))
        return None if endpoint > end else (code_start + kwd_match.end(), end, "with" if kwd == "as" else kwd)
    # (or after the 'for' of a comprehension)
    open_index = unclosed_bracket(original, endpoint)
    close_index = None if open_index is None else closing_bracket(original, open_index + 1, len(original))
    while close_index is not None:
        contents = top_level_text(original[open_index + 1:close_index])
        for for_match in re.finditer(r"(?<=[^\w.])for\b[ \t\x0c]*(?=[^\w \t\x0c]|[^\W\d][\w.]*[ \t]*[(\[{])", contents, re.U):
            in_match = re.compile(r"(?<![\w.])in\b", re.U).search(contents, for_match.end())
            start, end = open_index + 1 + for_match.end(), open_index + 1 + (len(contents) if in_match is None else in_match.start())
            if start <= endpoint <= end:
                return None if in_match is None else (start, end, "for")
        open_index = unclosed_bracket(original, open_index)
        close_index = None if open_index is None else closing_bracket(original, open_index + 1, len(original))
    return None


def inner_pattern_message(original, endpoint):
    """Get (message, loc[, suggestion]) for what can't be in a pattern after 'with ... as' or '[match] for', as in
    'with f() as x + y:', or None."""
    inner_pattern = inner_pattern_at(original, endpoint)
    if inner_pattern is None:
        return None
    start, end, _ = inner_pattern
    message = (
        bare_split_message(original, start, end, endpoint)
        or missing_pattern_as_message(original, start, end)
        or comprehension_pattern_message(original, start, end)
    )
    if message is not None:
        return message
    comma_loc = pattern_missing_comma_loc(original, start, end)
    # (outside of any brackets, it's more likely that the ':' after the pattern is missing, as in 'with f() as x print(x)')
    if comma_loc is None or unclosed_bracket(original[start:end], comma_loc - start) is None:
        return None
    return ("expected ',' between patterns", comma_loc)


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
        # (or one that can't be combined with the others, as in 'tf"..."')
        letters = prefix.lower()
        if len(prefix) > 1 and not letters.strip("rbftd"):
            kinds = [kind for letter, kind in (("f", "an f-string"), ("t", "a t-string"), ("b", "bytes")) if letter in letters]
            if len(set(letters)) < len(letters):
                return ("'" + prefix + "' can't be a string prefix, since it has the same letter twice", endpoint - len(prefix_before.group(1)))
            if len(kinds) > 1:
                return ("a string can't be both " + " and ".join(kinds) + ", so it can't have the prefix '" + prefix + "'", endpoint - len(prefix_before.group(1)))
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
    #  (or with a block in '{...}' after it)
    for_match = re.match(r"((?:async[ \t]+)?for[ \t]*)\((?:(?:const|let|var)[ \t]+)?([^()]*?[ \t](?:in|of)[ \t][^\n{]*)\)[ \t]*(?=(?!in\b)[:{\w])", line_code, re.U)
    if for_match:
        header = re.sub(r"[ \t]of[ \t]", " in ", for_match.group(2).strip(), count=1)
        if any(c in header for c in indent_chars + strwrapper + unwrapper):
            return ("remove the parentheses around the 'for' loop's header, as in 'for x in xs:'", True)
        return (
            "remove the parentheses around the 'for' loop's header ('for " + header + ":')",
            True,
            (for_match.group(0) + ":", for_match.group(1).rstrip() + " " + header + ":") if line_code.startswith(":", for_match.end()) else None,
        )

    return foreign_match_message(original, endpoint)


# the header of a union up to its ':', as in 'union Shape', 'union Tree[T]', or 'union Shape from Base'
union_header_re = lazy_regex(r"union[ \t]+([^\W\d]\w*)(?:[ \t]*\[[^\[\]]*\])?(?:[ \t]+from[ \t]+[^:\n]*[^:\s])?", re.U)


def union_header_message(original, endpoint):
    """Get the message (with where it points and its suggestion, if any) for a union whose header is wrong, as in
    'union Shape' without its ':', 'union Shape(Base):' with its bases in parentheses (rather than after 'from'),
    'union Shape: data Circle(r)' with a variant on the same line, or 'union:' without a name, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    full_line = original[line_start:line_end]
    stripped_line = strip_comment(strip_line(full_line))
    text_start = line_start + len(full_line) - len(strip_line(full_line))
    # (with another keyword, as in 'data union Shape:' or 'type Shape = union:')
    other_match = re.match(r"(?:(?:data|class|type)[ \t]+union[ \t]+([^\W\d]\w*(?:\[[^\[\]]*\])?)[^=]*|(?:type[ \t]+)?([^\W\d]\w*(?:\[[^\[\]]*\])?)[ \t]*=[ \t]*union[ \t]*):\Z", stripped_line, re.U)
    if other_match and continued_on_next_line_re.match(original[line_end:]):
        return ("a union is defined with just 'union' (as in 'union " + (other_match.group(1) or other_match.group(2)) + ":')", text_start)
    if not re.match(r"union\b", stripped_line):
        return None
    block_follows = continued_on_next_line_re.match(original[line_end:]) is not None
    header_match = union_header_re.match(stripped_line)
    if header_match:
        header = header_match.group(0)
        rest = stripped_line[header_match.end():]
        # (with its type parameters but no block)
        if not rest.strip() and not block_follows and re.search(r"[\w][ \t]*\[", header, re.U):
            return ("a union needs a ':' and then an indented block of its variants after '" + header + "'", text_start + len(header))
        # (with a 'with' in its header, rather than in its block)
        if block_follows and re.match(r"[ \t]*with\b.*:\Z", rest):
            return (
                "a union's base classes go after 'from', and the methods that all of its variants share go in a 'with:' block at the"
                + " end of its own block",
                text_start + len(header) + len(rest) - len(rest.lstrip(" \t")),
            )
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


# a line of a union's block with a variant but with a '|', ',', or ';' before or after it (as groups 1 and 2), as in '| data
#  Circle(r)' or 'Circle(r: float),'
separated_variant_re = lazy_regex(
    r"(?:(\|)[ \t]*)?(?:data[ \t]+)?[A-Z]\w*[ \t]*(?:\[[^\[\]]*\])?[ \t]*(?:\((?:[^()]|\([^()]*\))*\))?[ \t]*(?:([|,;]).*)?\Z",
)


def union_block_message(original, endpoint):
    """Get (message, where it points) if the parser stopped at a line of a union's (or data type's) block with its variants
    separated as in another language, as in '| Circle(r)' or 'data Circle(r),', or at a 'with:' that isn't in the union's
    block, or None."""
    code_start = line_loc_of(original, endpoint)
    if code_start is None:
        return None
    line_end = line_bounds(original, endpoint)[1]
    code = strip_comment(original[code_start:line_end])
    header = enclosing_header(original, endpoint)
    if header is not None and block_keyword_of(header[1]) is None and re.match(r"union\b.*:\Z", strip_comment(strip_line(header[1]))):
        found = separated_variant_re.match(code)
        if found and code.endswith(")") and not re.match(r"data\b|\|", code):
            name_and_bracket = re.match(r"\w+[ \t]*[(\[]", code, re.U).group(0)
            return (
                "expected 'data' before '" + re.match(r"\w+", code, re.U).group(0) + "' to define a variant of the union",
                code_start,
                (name_and_bracket, "data " + name_and_bracket),
            )
        if found and (found.group(1) or found.group(2)):
            group = 1 if found.group(1) else 2
            return (
                "each of a union's variants goes on its own line, as 'data Variant(fields)', without any '" + found.group(group) + "'",
                code_start + found.start(group),
            )
        if code == "with" and continued_on_next_line_re.match(original[line_end:]):
            return ("expected ':' after 'with'", code_start, ("with", "with:"))
    data_match = None if header is None else re.match(r"data[ \t]+([^\W\d]\w*)[ \t]*(?:\[[^\[\]]*\])?[ \t]*:\Z", strip_comment(strip_line(header[1])), re.U)
    if data_match and code.startswith("|"):
        return (variants_message(data_match.group(1), "'data " + data_match.group(1) + ":' with '| ...' lines"), header[0] + len(header[1]) - len(strip_line(header[1])))
    if code in ("with:", "with"):
        indent = indentation_of(original[line_bounds(original, endpoint)[0]:line_end])
        for _, prev_line in previous_lines(original, endpoint):
            # (not after a union that already has one)
            if strip_comment(strip_line(prev_line)) == "with:":
                break
            if indentation_of(prev_line) <= indent:
                if indentation_of(prev_line) == indent and re.match(r"union\b.*:\Z", strip_comment(strip_line(prev_line))):
                    return ("the 'with:' of a union goes in its block, at the same indentation as its variants", code_start)
                break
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


# the start of a case of a 'case def' that gives a value, as in 'case(n if n > 0) =' (with its body on the lines after it)
value_case_header_re = lazy_regex(r"case[ \t]*\([^\n]*[^=<>!:]=\Z")


def value_case_end_message(original, endpoint):
    """Get (message, where it points) if what ends at endpoint is the block of a 'case(...) =' of a 'case def' and its last
    statement isn't an expression (or match expression) for the function to return, or None."""
    after = original[endpoint:]
    if not re.match(r"[ \t\n]*(?:" + closeindent + r"|\Z)", after):
        return None
    stmt = next(previous_lines(original, endpoint), None)
    header = None if stmt is None else enclosing_header(original, stmt[0])
    while header is not None and not (value_case_header_re.match(strip_comment(strip_line(header[1]))) and in_case_def(original, header[0])):
        stmt, header = header, enclosing_header(original, header[0])
    next_code = re.match(r"[\s" + indent_chars + r"]*", after).end()
    if header is None or next_code < len(after) and indentation_of(original[slice(*line_bounds(original, endpoint + next_code))]) > indentation_of(header[1]):
        return None
    #  (the start of the statement, rather than its last clause, such as its 'else')
    if re.match(r"(?:elif|else|except|finally)\b", strip_line(stmt[1])):
        stmt_indent = indentation_of(stmt[1])
        for start, line in previous_lines(original, stmt[0]):
            if indentation_of(line) == stmt_indent:
                stmt = start, line
                if not re.match(r"(?:elif|else|except|finally)\b", strip_line(line)):
                    break

    start, line = stmt
    code = strip_comment(strip_line(line))
    keyword = re.match(r"(?:async[ \t]+)?(" + match_block_kwds + r"|\w*)", code, re.U).group(1)
    defn_match = final_definition_re.match(code)
    assign_match = assigned_target_re.match(code)
    returned = None
    use = "use 'case(...):' with 'return'"
    if defn_match:
        instead, returned = "a '" + defn_match.group(1) + "'", defn_match.group(2)
    elif assign_match:
        instead, returned = "an assignment", assign_match.group(1)
    elif plain_assign_eq_re.search(top_level_text(code)) and keyword != "lambda":
        instead, use = "an assignment", None
    elif keyword == "match" and not is_match_header(line):
        instead = "a destructuring 'match'"
    elif " " in keyword:
        instead = "a '" + keyword + "'"
    elif keyword in hard_keywords and keyword not in ("await", "lambda", "not", "yield"):
        instead = ("an '" if keyword[0] in "aeiou" else "a '") + keyword + "'"
        if keyword == "if":
            use = "use a conditional expression, as in 'if cond then a else b', or 'case(...):' with 'return'"
        elif keyword == "raise":
            use = "use '(raise)(...)', which raises its argument, instead"
        elif keyword not in ("for", "try", "while", "with"):
            use = "if there's nothing to return, use 'case(...):'"
    else:
        return None
    if returned is not None:
        use = None if any(c in returned for c in unquotable_chars) else "to return " + returned + ", end with '" + returned + "' on a line of its own"
    return (
        "the block of a case with an '=' has to end with an expression for the function to return, not " + instead + ("" if use is None else " (" + use + ")"),
        start + len(line) - len(strip_line(line)),
    )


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


def in_comprehension_item(line, index):
    """Whether the given index in the given line of code is inside of what a comprehension in it evaluates for every item."""
    # (that's what comes before a for that's in the same brackets, or in ones around those)
    depth = sum(1 if c in "([{" else -1 for c in line[:index] if c in "([{)]}")
    outermost_depth = depth
    for part_match in re.finditer(r"[(\[{]|[)\]}]|\bfor\b", line[index:]):
        part = part_match.group(0)
        if part == "for":
            if 0 < depth == outermost_depth:
                return True
        else:
            depth += 1 if part in "([{" else -1
            outermost_depth = min(depth, outermost_depth)
    return False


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


def unclosed_bracket(text, end, stop_at=None):
    """Get the index of the innermost bracket in text[:end] that isn't closed before end, or None (including, if stop_at is given, if
    that character comes after it)."""
    depth = 0
    for i in range(end - 1, -1, -1):
        if text[i] in ")]}":
            depth += 1
        elif text[i] in "([{":
            if depth == 0:
                return i
            depth -= 1
        elif text[i] == stop_at:
            return None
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
        # (not in its guard, its result, or a body on the same line)
        return not (
            re.search(r"[^\w.]if\b|(?<!:):(?![=:])", top_line[:loc_in_line], re.U)
            or case_equals_re.search(top_line[:loc_in_line])
        )
    if kwd == "match":
        # (only in 'match <pattern> in <value>:', not in the value, nor in the subject of 'match <subject>:')
        return re.search(r"[^\w.]in\b", top_line[loc_in_line:], re.U) is not None
    return False


def unparenthesized_after_then(original, start, endpoint):
    """Get (an error message, where) if what's after the last 'then' between start and endpoint is something that has to be in
    parentheses there, else None."""
    then_match = None
    for then_match in re.finditer(r"(?<![\w.])then\b[ \t\x0c]*", top_level_text(original[start:endpoint]) + " ", re.U):
        pass
    if then_match is None:
        return None
    item_start = min(start + then_match.end(), endpoint)
    item = re.split(r"(?<![\w.])else\b|\n", top_level_text(original[item_start:]), maxsplit=1, flags=re.U)[0]
    if re.match(r"if\b", item):
        what, example = "conditional expression", "(if b then c else d)"
    elif re.match(r"(?:(?:async|copyclosure|match)[ \t]+)*def\b|(?:\w+|\(\s*\))?[ \t]*(?:=>|\u21d2)|lambda\b", item, re.U):
        what, example = "lambda", "(x => y)"
    else:
        return None
    return ("a " + what + " between 'then' and 'else' has to be in parentheses (as in 'if a then " + example + " else z')", item_start)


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


# why ':' can't be in custom operators, which are found in the source before it's parsed (e.g. if ':-' could be a custom operator,
#  'xs[:-1]' wouldn't be a slice anymore in a file that declares it)
why_no_colon_in_op = ", which always separates what's before and after it, as in 'xs[i:j]'"


star_import_from_re = lazy_regex(r"(?:^|\n)[ \t" + indent_chars + r"]*from[ \t]+([^\W\d.][\w.]*|\.+[\w.]*)[ \t]+import[ \t]*\*", re.U)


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
    # (a ':' before or after an unknown operator, as in 'if x <+>:', isn't part of it)
    run_without_colons = run.strip(":")
    if len(run_without_colons) > 1 and not is_op_sequence(run_without_colons):
        run_start += run.index(run_without_colons)
        run = run_without_colons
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
    if run in other_language_op_hints and not in_op_def:
        hint = other_language_op_hints[run] or "to use it as a custom operator, declare it first with 'operator " + run + "', or import it with 'from <module> import operator " + run + "'"
        return ("unknown operator '" + run + "' (" + hint + ")", run_start, None)
    # (a '*' or '**' parameter without its name, as in 'def f(*: int)')
    star_match = re.match(r"(\*\*?):\Z", run)
    if star_match and is_param_list(original, unclosed_bracket(original, run_start)):
        return ("expected a parameter name after '" + star_match.group(1) + "'", run_start + len(star_match.group(1)), None)
    if run.endswith(":") and not in_op_def and run[:-1] in operand_ops:
        code_before = strip_line(original[line_bounds(original, run_start)[0]:run_start]).rstrip()
        # ('except*' without an exception type)
        if run == "*:" and code_before == "except":
            return ("expected an exception type after 'except*'", run_start + 1, None)
        # (an operator right before the ':' of a block, as in 'if x >:')
        if block_keyword_of(code_before) is not None and not strip_comment(original[run_end:line_bounds(original, run_end)[1]]):
            return ("expected an expression after '" + run[:-1] + "'", run_start + len(run) - 1, None)
        # (an operator between a name and the ':' of its type annotation, as in 'y@: int = 5')
        if re.match(r"[^\W\d][\w.]*\Z", code_before, re.U) and re.match(r"[ \t]*[^\W\d][^=\n]*=(?!=)", original[run_end:], re.U):
            return ("expected an expression after '" + run[:-1] + "'", run_start + len(run) - 1, None)
    # (an operator function definition is defining a new operator, rather than misspelling one)
    op, typo_kind = (None, None) if in_op_def else closest_op(run)
    # (two operators with nothing between them, as in 'x +/y', unless it looks more like one with swapped or extra
    #  characters, as in '|>>')
    if not in_op_def and (typo_kind is None or typo_kind > 1):
        for i in range(1, len(run)):
            if run[:i] in operand_ops and run[:i] != "~" and run[i:] in binary_only_ops:
                return ("expected an expression between '" + run[:i] + "' and '" + run[i:] + "'", run_start + i, None)
    if op is not None:
        message = "unknown operator '" + run + "' (did you mean '" + op + "'?"
        # (star imports don't import custom operators, since the compiler can't know about those)
        star_import_match = None if ":" in run or in_op_def else star_import_from_re.search(original)
        if star_import_match:
            message += " if it's a custom operator, import it with 'from " + star_import_match.group(1) + " import operator " + run + "', as 'import *' doesn't"
        return (message + ")", run_start, (run, op))
    if ":" in run:
        return ("unknown operator '" + run + "' (which can't be a custom operator, as those can't contain ':'" + why_no_colon_in_op + ")", run_start, None)
    return ("unknown operator '" + run + "' (to use it as a custom operator, declare it first with 'operator " + run + "', or import it with 'from <module> import operator " + run + "')", run_start, None)


# a condition in parentheses, without a ':' after it, before something that's assigned to, as in 'if (x > 0) x = 0'
parenthesized_condition_re = lazy_regex(r"(?:if|elif|while)[ \t]*\([^()]*\)(?=[ \t]+[^\W\d][\w.]*[ \t]*\Z)", re.U)


def augmented_assign_message(original, endpoint):
    """If the parser stopped at the '=' of an augmented assignment in an expression, as in 'x = y += 1' or 'f(x += 1)', or to
    something that can't be assigned to, as in 'f(x) += 1', get (message, where it is), or None."""
    op_match = re.search(r"[" + re.escape(op_chars) + r"]+\Z", original[:endpoint])
    if not op_match or op_match.group(0) not in section_ops or not re.match(r"=(?!=)", original[endpoint:]):
        return None
    op, op_loc = op_match.group(0), op_match.start()
    open_index = unclosed_bracket(original, op_loc)
    code_start, _ = code_line_at(original, op_loc)
    if open_index is not None:
        # (an update section, as in '(.x += 1)')
        if re.match(r"[ \t\x0c]*\.", original[open_index + 1:]):
            return None
    else:
        target = top_level_text(original[code_start:op_loc])
        # (after a condition in parentheses, as in 'while (x > 0) x -= 1')
        cond_match = parenthesized_condition_re.match(target)
        if cond_match:
            return ("expected ':' after the condition", code_start + cond_match.end() - 1)
        annotated_match = re.match(r"([^\W\d][\w.]*)[ \t]*:", target, re.U)
        if annotated_match and block_keyword_of(target) is None:
            return ("'" + op + "=' can't come after a type annotation (as in '" + annotated_match.group(1) + " " + op + "= 1', with no annotation)", op_loc)
        if not re.search(r"=(?!=)", target) and not re.match(r"(?:" + "|".join(hard_keywords) + r")\b", target):
            return ("'" + op + "=' can only assign to a name, an attribute, or an item (as in 'x " + op + "= 1')", op_loc)
    # (Rust's ranges, as in '0..=10')
    range_match = re.search(r"(?<![\w.])(\w+)[ \t]*\Z", original[code_start:op_loc], re.U) if op == ".." else None
    range_end_match = re.match(r"=[ \t]*(\w+)(?![\w.(\[])", original[endpoint:], re.U) if range_match else None
    if range_end_match and (range_match.group(1).isdigit() or range_end_match.group(1).isdigit()):
        start, stop = range_match.group(1), range_end_match.group(1)
        if open_index is not None and re.search(r"[\w)\]]\[\Z", original[:open_index + 1], re.U):
            return ("for a slice, use ':', as in 'xs[" + start + ":" + (str(int(stop) + 1) if stop.isdigit() else stop + " + 1") + "]'", op_loc)
        return ("for the numbers from " + start + " to " + stop + ", use 'range(" + start + ", " + (str(int(stop) + 1) if stop.isdigit() else stop + " + 1") + ")'", op_loc)
    return (
        "'" + op + "=' is an assignment, so it can't go inside an expression ("
        + ("to pass a value on to a function, use '|>', or '|?>' if it can be None" if op == ">>" else "use '" + op + "' to just get the result")
        + ")",
        op_loc,
    )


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
        if first == "print" and re.search(r"(?:^|[\n\x0c;:]|" + openindent + r"|" + closeindent + r")[ \t]*\Z", first_text[:-len(first)]):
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


# an attempt at an operator section with 'matches' for its operator that isn't one, as in '(matches int())', or as in
#  '(.matches int())', which is an attribute called matches
matches_section_re = lazy_regex(
    r"(?:\A|[^\w.)\]} \t\x0c" + unwrapper + r"])[ \t\x0c]*(\.?(not[ \t]+)?matches)(?=[ \t]+(?!(?:in|is|and|or|not|if|else|for|as)\b)([\w(\[{" + strwrapper + r"]))",
    re.U,
)
no_matches_section_space_message = (
    "found '.matches', which accesses an attribute called 'matches' (for an operator section, which makes a function that tests a"
    + " pattern, put a space after the '.', as in '(. matches <pattern>)')"
)
# an assignment to a name and a backtick call with nothing between it and the '=', as in 'x `f`= y', which looks like it's in-place
#  (with what's assigned if it's simple enough to go after a backtick call without parentheses; but not with a custom operator,
#  which does have an in-place version)
infix_assign_re = lazy_regex(
    r"(?:\A|[\n;:" + indent_chars + r"])[ \t" + indent_chars + r"]*([^\W\d]\w*)[ \t]*(`[ \t]*(?!" + custom_op_var + r")[^\W\d][\w.]*[ \t]*`)=(?![=>])[ \t]*(-?[\w.]+(?=[ \t]*(?:[;\n#]|\Z)))?",
    re.U,
)
# an operator section of 'matches' without its pattern, as in '(. matches)', which is also an attribute called matches
no_pattern_section_re = lazy_regex(r"[(\[{,|>=:][ \t\x0c]*(\.[ \t]+matches)[ \t\x0c]*(?=[)\]},;\n#|/%&?]|(?:and|or|if|else|for|in|is)\b|\Z)")
no_section_pattern_message = (
    "found '. matches' without a pattern, which accesses an attribute called 'matches' (for an operator section, which makes a function"
    + " that tests a pattern, put the pattern after it, as in '(. matches int())'; for the attribute, use '.matches', without a space)"
)

# where the pattern of a 'matches' test ends
after_matches_test_re = lazy_regex(r"[,;]|=>|->|(?<![=!<>])=(?!=)|:|(?<![\w.])(?:and|or|if|else|for|in|is|lambda|where)\b", re.U)


def matches_section_message(original, section_match):
    """Get (message, where it is, suggestion) for a match of matches_section_re."""
    section, negated, _ = section_match.groups()
    test = ("not " if negated else "") + "matches"
    if section.startswith("."):
        return (no_matches_section_space_message, section_match.start(1), (section, ". matches"))
    return (
        "expected an expression before '" + test + "' (for an operator section, use '(. " + test + " ...)')",
        section_match.start(1),
        (section, ". " + test) if original[:section_match.start(1)].rstrip(" \t\x0c").endswith("(") else None,
    )


# a 'matches' test, or an operator section of one, up to a keyword that's not part of its pattern
matches_pattern_kwd_re = lazy_regex(
    r"(?:[\w)\]}" + unwrapper + r"]|(\.))[ \t\x0c]*(?<![\w.])(?:not[ \t]+)?matches[ \t]+[^,;:=]*?(?<![\w.])(and|or|as|if)\b",
    re.U,
)


def matches_pattern_kwd_message(original, endpoint):
    """If the parser stopped at an 'as' in the pattern of a 'matches' test, or an 'and', 'or', or 'as' in an operator section of one,
    which need parentheses there, or an 'if', get (message, where it is), or None."""
    code_start, _ = code_line_at(original, endpoint)
    open_index = unclosed_bracket(original, endpoint)
    if open_index is not None:
        code_start = max(code_start, open_index + 1)
    # (without what's in any brackets)
    text = top_level_text(original[code_start:line_bounds(original, endpoint)[1]])
    for kwd_match in matches_pattern_kwd_re.finditer(text):
        dot, kwd = kwd_match.groups()
        kwd_start = code_start + kwd_match.start(2)
        if (kwd == "as" or dot) and len(original[:kwd_start].rstrip(" \t\x0c")) <= endpoint <= kwd_start + len(kwd) + 1:
            if kwd == "if":
                return ("the pattern of a 'matches' test can't have a guard (use a lambda and 'and' instead, as in 'x => x matches int() and x > 0')", kwd_start)
            pattern = "(<pattern> " + kwd + (" <name>)" if kwd == "as" else " <pattern>)")
            return (
                "a pattern with '" + kwd + "' needs parentheses around it after 'matches' (as in '" + ("(. matches " + pattern + ")" if dot else "x matches " + pattern) + "'"
                + (", or, to test something else too, use a lambda, as in 'x => x matches <pattern> " + kwd + " ...'" if kwd != "as" else "")
                + ")",
                kwd_start,
            )
    return None


# a data or class pattern after the end of the pattern of a 'matches' test, as in 'x matches A(y) or data B(y)'
matches_then_pattern_re = lazy_regex(r"(?<![\w.])matches\b.*?(?<![\w.])(and|or)[ \t\x0c]+(data|class)[ \t]+[^\W\d][\w.]*[ \t]*\(", re.U)


def matches_then_pattern_message(original, endpoint):
    """Get (message, where it points) for a data or class pattern after an 'and' or 'or' that isn't part of the pattern of the
    'matches' test before it, as in 'x matches A(y) or data B(y)', or None."""
    code_start = line_loc_of(original, endpoint)
    if code_start is None:
        return None
    open_index = unclosed_bracket(original, endpoint)
    if open_index is not None:
        code_start = max(code_start, open_index + 1)
    found = matches_then_pattern_re.search(top_level_text(original[code_start:line_bounds(original, endpoint)[1]]))
    if not found or not code_start + found.start(1) <= endpoint <= code_start + found.end():
        return None
    return (
        "a pattern with '" + found.group(1) + "' needs parentheses around it after 'matches' (as in 'x matches (<pattern> "
        + found.group(1) + " <pattern>)')",
        code_start + found.start(1),
    )


# an operator or keyword in a pattern with what comes after it missing
missing_pattern_part_re = lazy_regex(
    r"(?:(?P<star>(?<=[(\[{,])[ \t\x0c]*(?P<stars>\*\*?))|(?P<op>(?<!\|)\|(?!\|)|::|->|(?<![\w.])(?:and|or|as)(?!\w)))"
    + r"[ \t\x0c]*(?=(?P<end>[,)\]}]|:(?!:)|=(?!=)|(?:if|in)\b)|\Z)",
    re.U,
)


# the start of the parameters of a pattern-matching function or a 'case def' case
case_or_def_params_re = lazy_regex(r"\s*(?:(?:\w+[ \t]+)*def[ \t]+[^\W\d]\w*|case)[ \t]*(?:\[[ \t]*\])?[ \t]*\([^()\[\]{}]*\Z", re.U)


def missing_pattern_part_message(original, endpoint):
    """Get (message, where it points) if something in the pattern that parsing stopped on is missing what comes after it, as in
    'case [x, *]:', 'case {"a": 1, **}:', 'case x or:', or 'match x as in y:', or None."""
    line_start, line_end = line_bounds(original, endpoint)
    code = strip_comment(original[line_start:line_end])
    kwd = block_keyword_of(code)
    # (a destructuring assignment, as in '[x, *] = xs')
    is_target = re.match(r"(?:\[[ \t]*\]|\([ \t]*\)|\{[ \t]*\})[ \t]*=(?!=)", top_level_text(strip_line(code))) is not None
    if kwd not in ("case", "match") and not is_target:
        return None
    for found in missing_pattern_part_re.finditer(code):
        group = "stars" if found.group("star") else "op"
        part, end = found.group(group), found.group("end")
        part_loc = line_start + found.start(group)
        if part_loc > endpoint:
            return None
        if (
            # (parsing got further, so this isn't what's wrong, unless it's a pattern that's missing at the end of a 'match ... in')
            endpoint > line_start + found.end() + 1 and end != "in"
            or not (in_pattern(original, part_loc) or is_target and found.group("star") and unclosed_bracket(original, part_loc) is not None)
            # (the '*' before keyword-only parameters)
            or part == "*" and top_level_text(code[:found.start(group)]).count("(") == 1 and case_or_def_params_re.match(top_level_text(code[:found.start(group)]))
            # (an operator function, or the end of a lazy list)
            or end == ")" and (part == "|" or re.search(r"\([ \t\x0c]*\Z", code[:found.start(group)]))
            # (an 'in' pattern, as in 'match x or in xs in y:', or a guard in what isn't one)
            or end == "in" and (kwd == "case" or len(re.findall(r"(?<![\w.])in\b", top_level_text(code[found.end(group):]), re.U)) > 1)
            or end == "=" and kwd == "match"
        ):
            continue
        if part == "*":
            return ("expected a name after '*' (as in '*rest', or '*_' to match any number of items without naming them)", part_loc)
        if part == "**":
            return ("expected a name after '**' (as in '**rest', or '**_' to ignore the rest)", part_loc)
        return ("expected a " + ("name" if part == "as" else "pattern") + " after '" + part + "'", part_loc)
    not_match = re.match(r"match[ \t]+(not)[ \t]+in\b", strip_line(code))
    if not_match:
        return ("expected a pattern before 'not in' (as in 'match <pattern> not in <value>:')", line_start + len(code) - len(strip_line(code)) + not_match.start(1))
    return None


# a 'where:' after the header of a block, as in 'if x where:'
block_where_re = lazy_regex(r"(?:(?:async|match)[ \t]+)*(if|elif|while|for|with)\b[^:\n]*[^\s:][^:\n]*?(?<![\w.])(where)[ \t]*:(?!=)", re.U)


def block_where_message(original, endpoint):
    """Get (message, where it points) for a 'where:' after the header of a block, as in 'if x where:', on the line that parsing
    stopped on, or None."""
    code_start, code = code_line_at(original, endpoint)
    found = block_where_re.match(top_level_text(code))
    if not found or code_start + found.start(2) > endpoint + 1:
        return None
    return (
        "'where:' goes after a statement on one line, not the header of a block, like this '" + found.group(1)
        + "' (put its statements before the '" + found.group(1) + "' instead)",
        code_start + found.start(2),
    )


def annotated_guard_advice(original, open_index, endpoint):
    """Get what to add to the message for an 'if' without an 'else' before endpoint if it could be meant to be a guard after the
    last of the parameters or fields that start at open_index, which are only patterns (and so can only have one) without type
    annotations, as in 'data D(n: int if n > 0)' or 'def f(n: int if n > 0) = n', or None."""
    if original[open_index] != "(" or not original.startswith(")", endpoint):
        return None
    header = pattern_params_header(original, open_index)
    top_params = top_level_text(original[open_index + 1:endpoint])
    last_param = top_params.rsplit(",", 1)[-1]
    annotated_match = re.search(r"(?:^|,)[ \t\x0c]*([^\W\d]\w*)[ \t\x0c]*:(?![:=])[ \t\x0c]*([^\W\d][\w.]*)?", top_params, re.U)
    # (an 'if' in a default isn't meant to be a guard)
    if header is None or annotated_match is None or re.search(r"(?<![=!<>])=(?!=)", last_param):
        return None
    header, kind, item_kind = header
    name, cls = annotated_match.groups()
    return (
        ", or, for a guard, leave out the type annotations, since a guard makes the " + kind + "'s " + item_kind + "s patterns, which can't have them"
        + (" (use '" + class_instance_pattern(cls, name) + "' to match an instance of '" + cls + "' and call it '" + name + "')" if cls else "")
        + ("; to give the function a type signature, write it as a 'case def' with a 'type(...) -> <type>' line" if re.search(r"def[ \t]+\w", header) else "")
    )


matches_test_re = lazy_regex(r"(?:[\w)\]}" + unwrapper + r"]|(\.))[ \t\x0c]+(?:not[ \t\x0c]+)?matches[ \t\x0c]+(.*)\Z", re.U | re.S)


def enclosing_matches_test(original, open_index):
    """Get a match of matches_test_re for the 'matches' test, if any, whose pattern the bracket at open_index is in."""
    while open_index is not None:
        outer_index = unclosed_bracket(original, open_index)
        start = line_bounds(original, open_index)[0]
        if outer_index is not None:
            start = max(start, outer_index + 1)
        test_match = matches_test_re.search(top_level_text(original[start:open_index]))
        if test_match and not after_matches_test_re.search(test_match.group(2)):
            return test_match
        open_index = outer_index
    return None


def in_nested_param_pattern(original, open_index):
    """Whether the bracket at open_index looks like it's in (or starts) a pattern in the parameters of a function or data type, rather
    than starting them or being in a default or a type annotation."""
    while open_index is not None:
        outer_index = unclosed_bracket(original, open_index)
        if is_param_list(original, outer_index):
            param = top_level_text(original[outer_index + 1:open_index]).rsplit(",", 1)[-1]
            return not re.search(r"(?<![=!<>])=(?!=)|(?<!:):(?![:=])", param)
        open_index = outer_index
    return False


def missing_else_message(original, endpoint):
    """Get the message (and where it is) for an 'if' without an 'else' before endpoint, which could be meant to be a guard in a
    'matches' test, as in 'x matches n if n > 1'."""
    message = "expected 'else' in conditional expression ('a if cond else b')"
    code_start, _ = code_line_at(original, endpoint)
    guard_match = re.search(r"(?:[\w)\]}" + unwrapper + r"]|(\.))[ \t\x0c]+matches[ \t]+(.*)(?<![\w.])if\b", original[code_start:endpoint], re.U)
    if guard_match and not after_matches_test_re.search(top_level_text(guard_match.group(2))):
        message += ", or, since the pattern of a 'matches' test can't have a guard, use " + (
            "a lambda and 'and' (as in 'x => x matches int() and x > 0')" if guard_match.group(1) else "'and' (as in 'x matches int() and x > 0')"
        ) + ", or an infix check in the pattern (as in 'Point(`. > 0`, _)')"
    else:
        open_index = unclosed_bracket(original, endpoint)
        advice = None if open_index is None else annotated_guard_advice(original, open_index, endpoint)
        # (an 'if' in a default isn't meant to be a guard)
        if advice is not None:
            message += advice
        elif (
            open_index is not None
            and (in_pattern(original, endpoint) or in_nested_param_pattern(original, open_index))
            and not re.search(r"(?<![=!<>])=(?!=)", top_level_text(original[open_index + 1:endpoint]).rsplit(",", 1)[-1])
        ):
            message += ", or, for a guard, put the 'if' after the whole pattern (or, to check just one item, use an infix check, as in '[*_, x `. > 0`, *_]')"
    return message, False


# the header of a 'for', 'if', or 'while' with an 'if' in it that has no 'else' (without what's in any brackets)
header_guard_re = lazy_regex(r"(?:async[ \t]+)?(?:(for)\b[^:]*[^\w.]in|if|elif|while)\b([^:]*[^\w.])(if)\b([^:]*):", re.U)


def header_guard_message(code, code_start):
    """If code, which starts at code_start, is the header of a 'for', 'if', or 'while' with an 'if' without an 'else' in it, get
    (message, where it is), or None."""
    guard_match = header_guard_re.match(top_level_text(code))
    if not guard_match or re.search(r"(?<![\w.])(?:then|else)\b", guard_match.group(0), re.U):
        return None
    is_for, before_if, _, _ = guard_match.groups()
    if is_for:
        message = (
            "a 'for' loop can't have an 'if' in its header (put an 'if' statement in the loop, or loop over a comprehension, as in"
            + " 'for x in [x for x in xs if x > 0]:')"
        )
    elif re.search(r"(?<![\w.])matches\b", before_if, re.U):
        message = "the pattern of a 'matches' test can't have a guard (use 'and' instead, as in 'x matches int() and x > 0')"
    else:
        message = "a condition can't have an 'if' in it without an 'else' (to test two things, use 'and')"
    return (message, code_start + guard_match.start(3))


def after_matches_test_message(original, endpoint):
    """If the parser stopped at something that can't come after a 'matches' test, as in 'x matches int() |> print', or after an
    attempt at an operator section with 'matches', as in '(matches int())', get (message, where it is, suggestion), or None."""
    code_start, _ = code_line_at(original, endpoint)
    open_index = unclosed_bracket(original, endpoint)
    if open_index is not None:
        code_start = max(code_start, open_index)
    for section_match in matches_section_re.finditer(original, code_start, line_bounds(original, endpoint)[1]):
        if re.match(r"[ \t]*[\w.]*\Z", original[section_match.end():max(section_match.end(), endpoint)], re.U):
            return matches_section_message(original, section_match) if section_match.start(1) <= endpoint else None
    #  (or with nothing to test, as in 'if x and not matches int():')
    no_value_match = re.search(r"(?<![\w.])(?:if|elif|while|assert|return|and|or|not)[ \t\x0c]+((?:not[ \t]+)?matches)[ \t]+\Z", original[code_start:endpoint], re.U)
    if no_value_match and re.match(r"(?!(?:" + "|".join(pattern_keywords) + r"|else|for)\b)[\w(\[{" + strwrapper + "]", original[endpoint:], re.U):
        test = re.sub(r"[ \t]+", " ", no_value_match.group(1))
        return ("expected an expression before '" + test + "' (as in 'x " + test + " <pattern>')", code_start + no_value_match.start(1), None)
    #  (or with 'match' rather than 'matches')
    section_match = re.compile(r"\.[ \t]+(match)[ \t]+(?=[\w(\[{" + strwrapper + "])", re.U).search(original, code_start, line_bounds(original, endpoint)[1])
    if section_match and section_match.start() <= endpoint and not re.search(r"[\w)\]}" + unwrapper + r"][ \t\x0c]*\Z", original[code_start:section_match.start()], re.U):
        return ("an operator section that tests a pattern uses 'matches', not 'match' (as in '(. matches <pattern>)')", section_match.start(1), ("match", "matches"))
    #  (or a tuple pattern without parentheses in a condition, as in 'if x matches 1, 2:')
    if original.startswith(",", endpoint) and open_index is None and re.match(r"(?:if|elif|while)\b.*(?<![\w.])matches[ \t]+[^:]*\Z", original[code_start:endpoint], re.U):
        return ("a tuple pattern after 'matches' needs parentheses around it (as in 'x matches (1, 2)')", endpoint, None)
    #  (or with its pattern left out, as in '(1 matches .)')
    dot_match = re.search(r"(?<![\w.])matches[ \t]+(\.)[ \t]*\Z", original[code_start:endpoint], re.U)
    pattern_loc = code_start + dot_match.start(1) if dot_match else None
    if not dot_match:
        #  (or just left out, as in '(. not matches)')
        section_match = re.compile(r"(?:\.[ \t]*not[ \t]+|`[ \t]*\.[ \t]+)matches[ \t]*([)`])").search(original, code_start, line_bounds(original, endpoint)[1])
        if section_match and section_match.start() <= endpoint:
            pattern_loc = section_match.start(1)
    if pattern_loc is not None:
        return (
            "expected a pattern after 'matches' (an operator section of 'matches' can only leave out the value, as in '(. matches <pattern>)')",
            pattern_loc,
            None,
        )
    # (the parser stops before, inside, or after the operator)
    op_start = len(original[:endpoint].rstrip(" \t\x0c"))
    if original[op_start - 1] not in op_chars:
        op_start = endpoint
    while op_start > code_start and original[op_start - 1] in op_chars:
        op_start -= 1
    op_match = re.match(r"[ \t\x0c]*(?:" + binary_only_op_re.pattern + r"|([+\-*])[ \t\x0c])", original[op_start:])
    if not op_match:
        return None
    before = top_level_text(original[code_start + (open_index == code_start):op_start])
    tests = list(re.finditer(r"(?:[\w)\]}" + unwrapper + r"][ \t\x0c]+|\.(?:[ \t\x0c]+|(?=not\b)))(?:not[ \t]+)?matches[ \t]+(?=[^ \t])", before, re.U))
    if not tests or after_matches_test_re.search(before[tests[-1].end():]):
        return None
    op = op_match.group(op_match.lastindex)
    if tests[-1].group().startswith("."):
        return (
            "expected ')' after the pattern in an operator section of 'matches' (for anything else, use a lambda, as in 'x => (x matches <pattern>) " + op + " ...')",
            op_start + op_match.start(op_match.lastindex),
            None,
        )
    return (
        "a 'matches' test needs parentheses around it before '" + op + "' (as in '(x matches <pattern>) " + op + " ...')",
        op_start + op_match.start(op_match.lastindex),
        None,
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


mixed_braces_error = "a '{...}' literal can't mix 'key: value' items and plain items (a dict needs 'key: value' for every item, and a set can't have any)"


def mixed_braces_message(original, endpoint, stripped_after):
    """If the parser stopped in a {...} literal that mixes 'k: v' items and plain items, say so,
    as the message or (message, where it points)."""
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
    #  (a key with a value but no ':', as in '{"a": 1, "b" 2}')
    key_match = re.match(strwrapper + r"\d+" + unwrapper + r"(?=[ \t\x0c]+[\w(\[{" + strwrapper + r"])", items[-1], re.U)
    if key_match and kinds == set((True,)) and not at_colon:
        return ("expected ':' after the key", len(stripped_before) - len(items[-1]) + key_match.end())
    if items[-1]:
        kinds.add(at_colon or is_dict_item(items[-1]))
    #  (and the items after the one it stopped in, as in 'fd{"a", "b": 1}', where it stops at the first ',')
    close_index = closing_bracket(original, endpoint, len(original))
    if close_index is not None:
        kinds.update(is_dict_item(item.strip(" \t\x0c\n")) for item in split_top_level(original[endpoint:close_index], ",")[1:] if item.strip(" \t\x0c\n"))
    if len(kinds) > 1:
        spread = next((item for item in split_top_level(original[open_index + 1:close_index or endpoint], ",") if item.strip(" \t\x0c\n").startswith("...")), None)
        if spread is not None:
            spread = spread.strip(" \t\x0c\n")[len("..."):]
            return "use '**' instead of '...' to include the items of another dict" + ("" if any(c in spread for c in unquotable_chars) else " (as in '**" + spread + "')")
        return mixed_braces_error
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
        typed_match = re.match(r"[ \t\x0c]*(([^\W\d][\w.]*)[ \t]+([^\W\d]\w*))[ \t\x0c]*(?:=[\s\S]*)?\Z", original[item_start:item_end], re.U)
        if comma_loc is not None and typed_match and is_class_name(typed_match.group(2)):
            message, instance_pattern = typed_pattern_message(*typed_match.groups()[1:])
            return (message, item_start + typed_match.start(1), (typed_match.group(1), instance_pattern))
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
            #  (a type and a name, as in 'def f(int x)')
            typed_match = re.match(r"[ \t\x0c]*([^\W\d][\w.]*(?:\[[^\[\]]*\])?)[ \t]+([^\W\d]\w*)[ \t\x0c]*(?:=[\s\S]*)?\Z", original[item_start:item_end], re.U)
            if typed_match and is_class_name(typed_match.group(1).split("[")[0]):
                cls, name = typed_match.groups()
                cls_loc, old = item_start + typed_match.start(1), original[item_start + typed_match.start(1):item_start + typed_match.end(2)]
                #   (or, in a pattern-matching function, a pattern)
                header = pattern_params_header(original, open_index)
                params_end = closing_bracket(original, open_index + 1, len(original))
                if header is not None and (
                    re.search(r"\b(?:match|addpattern|case)\b", header[0])
                    or not all(
                        plain_param(param) or re.match(r"[ \t\x0c]*[^\W\d][\w.]*(?:\[[^\[\]]*\])?[ \t]+[^\W\d]\w*[ \t\x0c]*(?:=|\Z)", param, re.U)
                        for param in split_top_level(original[open_index + 1:params_end], ",")
                    )
                ):
                    if "[" in cls:
                        return (annotated_pattern_message(name, None)[0], cls_loc)
                    message, instance_pattern = typed_pattern_message(cls, name)
                    return (message, cls_loc, (old, instance_pattern))
                return ("a " + what[:-1] + "'s type goes after its name (as in '" + name + ": " + cls + "')", cls_loc, (old, name + ": " + cls))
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
    elif re.match(r"\?[ \t\x0c]*[,)]", after) and before.endswith(","):
        # (a placeholder in partial application, as in 'reduce$(def (acc, x) => acc + x, ?, 0)')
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


# the start of a statement lambda that uses the deprecated '->', up to its arrow
arrow_stmt_lambda_re = lazy_regex(r"(?<![\w.])def(?:[ \t\x0c]*(\((?:[^()]|\([^()]*\))*\))|[ \t\x0c]+([^\W\d]\w*))?[ \t\x0c]*->", re.U)


def lambda_in_arrow_stmt_lambda_message(original, endpoint):
    """Get (message, loc, suggestion) for parsing stopping in a statement lambda that uses '->' but has a lambda that uses
    '=>' in it, as in 'def (x) -> map$(y => y + x)', or None."""
    # (the parser gets past the end of the line if everything on it parses as something else)
    line_start, _ = line_bounds(original, len(original[:endpoint].rstrip()))
    for lambda_match in arrow_stmt_lambda_re.finditer(original, line_start):
        if lambda_match.end() > endpoint:
            break
        body = original[lambda_match.end():].split("\n", 1)[0]
        close_index = closing_bracket(body, 0, len(body))
        body = strip_comment(body[:close_index])
        top_level_arrow = re.match(r"(.*?)=>", top_level_text(body))
        # (what's before a '=>' that isn't in brackets can be a return type, as in 'def (x) -> int => x')
        if re.search(r"[,;]|\bdef\b", top_level_arrow.group(1), re.U) if top_level_arrow else "=>" in body:
            params = lambda_match.group(1) or lambda_match.group(2)
            return (
                "lambdas inside a statement lambda that uses '->' can't use '=>' (use '=>' for the statement lambda as well, as in"
                + " 'def " + (" ".join(params.split()) + " " if params else "") + "=> ...')",
                lambda_match.end() - len("->"),
                ("->", "=>"),
            )
    return None


# the start of a lambda that isn't a statement lambda but has a return type that isn't just a name, up to the '=>' after it
lambda_with_return_type_re = lazy_regex(
    r"(?<![\w.)\]])(\((?:[^()]|\([^()]*\))*\)|[^\W\d]\w*)[ \t\x0c]*->[ \t\x0c]*([^\W\d]\w*[ \t]*[.\[|?][^=;()\n]*?)[ \t\x0c]*=>",
    re.U,
)


def lambda_with_return_type_message(original, endpoint):
    """Get (message, loc) for parsing stopping in the return type of a lambda that can't have one, as in '(x) -> list[int] => x',
    or None."""
    line_start, _ = line_bounds(original, len(original[:endpoint].rstrip()))
    for lambda_match in lambda_with_return_type_re.finditer(original, line_start):
        if lambda_match.start() > endpoint:
            break
        if lambda_match.start(2) <= endpoint <= lambda_match.end() and not re.search(r"\bdef[ \t]*\Z", original[line_start:lambda_match.start()]):
            return (
                "only a statement lambda can have a return type (as in 'def " + " ".join(lambda_match.group(1).split()) + " -> "
                + " ".join(lambda_match.group(2).split()) + " => ...')",
                lambda_match.start(2),
            )
    return None


# a block in the body of a lambda, up to its ':' (as group 1, with group 2 being its keyword)
lambda_block_header_re = lazy_regex(r"(?:=>|->|;|\x0c)[ \t\x0c]*((?:async[ \t]+)?(match[ \t]+(?:async[ \t]+)?(?:for|with)|if|for|while|with|match)\b[^;\x0c]*)\Z", re.U)
# the start of a statement that isn't an expression
stmt_start_re = lazy_regex(
    r"(?:" + "|".join(simple_statement_keywords) + r")\b|(?!lambda\b)[^\W\d][\w.]*(?:[ \t]*,[ \t]*[^\W\d][\w.]*)*[ \t]*[+\-*/%@&|^]{0,2}=(?![=>])",
    re.U,
)


# the keywords of a match for or match with statement (after any async before them)
match_block_kwds = r"match[ \t]+(?:async[ \t]+)?(?:for|with)\b"


def block_in_lambda_message(kwd):
    """Get the message for a block that starts with the given keyword in the body of a lambda."""
    return "a lambda's body can't have a block in it, like this '" + kwd + "' (use a 'def' function instead)"


def stmt_in_lambda_message(original, endpoint, stripped_before, stripped_after):
    """Get (message, loc) for parsing stopping at a block in the body of a lambda, as in '(def (x) => for y in x: print(y))', or
    at a statement in the body of one that isn't separated from the one on the line before it, or None."""
    open_index = unclosed_bracket(original, endpoint)
    start = line_bounds(original, len(stripped_before))[0] if open_index is None else open_index + 1
    body = top_level_text(original[start:len(stripped_before)])
    if not re.search(r"=>|->", body):
        return None

    colon_match = re.match(r"([^:;=\x0c\n]*):(?![:=])", top_level_text(stripped_after))
    if stripped_before.endswith(":"):
        header, after_colon = body[:-1], original[len(stripped_before):]
    elif colon_match:
        header = body + " " * (len(original) - len(stripped_after) - len(stripped_before)) + colon_match.group(1)
        after_colon = stripped_after[colon_match.end():]
    else:
        header = None
    block_match = None if header is None else lambda_block_header_re.search(header)
    # (what's after the ':' could also be what 'if ... then ... else ...' has after 'then')
    if block_match and (block_match.group(2) != "if" or re.match(r"[ \t]*[\x0c\n]", after_colon) or stmt_start_re.match(after_colon.lstrip(" \t"))):
        return block_in_lambda_message(block_match.group(2)), start + block_match.start(1)

    if (
        open_index is not None
        and "\x0c" in original[len(stripped_before):len(original) - len(stripped_after)]
        and re.search(r"(?<![\w.])def\b[^=]*(?:=>|->)", body, re.U)
        and stmt_start_re.match(stripped_after)
    ):
        return ("each statement in a statement lambda but the last needs a ';' after it", len(stripped_before))
    return None


def is_block_of_stmts(block):
    """Determine whether the given code, which starts after the openindent of an indented block, is more than one expression."""
    first_line, _, rest = block.partition("\n")
    return bool(
        stmt_start_re.match(first_line.lstrip(" \t"))
        or block_keyword_re.match(first_line.lstrip(" \t"))
        # (which is in the same block unless its indentation changes)
        or closeindent not in first_line and re.match(r"(?:[ \t]*\n)*[ \t]*[^\s" + closeindent + "]", rest)
    )


# where a lambda can start
lambda_start_re = r"(?:(?<![=!<>:])=|[(\[{,]|=>|\|\*{0,2}>|(?<![\w.])(?:return|else))[ \t\x0c]*"


# an operator or keyword whose operand can't be a lambda without parentheses around it (unlike those of pipes, function
#  composition, and infix calls), and the lambda after it, up to its arrow (or, for one that starts with 'lambda' or 'def',
#  that)
lambda_operand_re = lazy_regex(
    r"(?:(?<![\w.])(or|and|not[ \t]+in|not|is[ \t]+not|is|in|await)(?=[ \t\x0c(])|(?<=[\w)\]}" + unwrapper + r"])[ \t\x0c]*(?<![" + re.escape(op_chars) + r"])("
    + "|".join(re.escape(op) for op in ("==", "!=", "<=", ">=", "<<", ">>", "//", "**", "??", "::", "+", "-", "*", "/", "%", "@", "&", "|", "^", "<", ">"))
    + r")(?![" + re.escape(op_chars) + r"]))[ \t\x0c]*"
    + r"((?:(?!" + "|".join(hard_keywords) + r"\b)[^\W\d]\w*|\((?:[^()]|\([^()]*\))*\)|)[ \t\x0c]*(?:=>|->)"
    + r"|(?:lambda|(?:(?:async|match|copyclosure)[ \t]+)*def[ \t]*(?=\(|=>|\w+[ \t]*=>))(?!\w))",
    re.U,
)


def lambda_operand_message(original, endpoint):
    """Get (message, where it points, suggestion) for a lambda that's the right operand of an operator but isn't in
    parentheses, as in 'a or b => c', where the parser stopped, or None."""
    code_start, code = code_line_at(original, endpoint)
    for operand_match in lambda_operand_re.finditer(code):
        lambda_loc, arrow_end = code_start + operand_match.start(3), code_start + operand_match.end(3)
        old_arrow = operand_match.group(3).endswith("->")
        # (the parser also gets past the deprecated '->', since what's around it could be a type)
        if lambda_loc > endpoint or endpoint > arrow_end and not (old_arrow and endpoint >= expression_end(original, arrow_end)) or old_arrow and is_in_type(original, lambda_loc):
            continue
        # (the return type of a function that defines an operator, as in 'def self @ (other: Vec) -> float')
        if old_arrow and def_start_re.match(code) and not re.search(r"[=:]", top_level_text(code[:operand_match.start()])):
            continue
        op = " ".join((operand_match.group(1) or operand_match.group(2)).split())
        body_start = arrow_end
        if operand_match.group(3) == "lambda":
            colon_match = re.search(r":(?![:=])", top_level_text(original[arrow_end:line_bounds(original, endpoint)[1]]))
            if not colon_match:
                return None
            body_start += colon_match.end()
        # (which is only where the lambda ends if there's nothing after it that isn't part of it)
        lambda_end = expression_end(original, body_start)
        if not original[body_start:lambda_end].strip(" \t\x0c"):
            return None
        old = original[lambda_loc:lambda_end]
        can_quote = not any(c in old for c in unquotable_chars) and not re.search(r"(?<![\w.])for\b", old)
        operand = re.search(r"(?<![\w.])[^\W\d][\w.]*\Z", code[:operand_match.start()].rstrip(" \t"), re.U)
        example = (operand.group(0) + " " if operand and operand.group(0) not in hard_keywords else "... " if op not in ("not", "await") else "") + op + " "
        shown = old if can_quote and len(old) <= max_quoted_params_len else "x => ..."
        return (
            "a lambda after '" + op + "' has to be in parentheses (as in '" + example + "(" + shown.replace("->", "=>") + ")')",
            lambda_loc,
            (old, "(" + old.replace("->", "=>") + ")") if can_quote else None,
        )
    return None


def lambda_params_message(stripped_before, stripped_after):
    """If stripped_before ends with the parameters of a lambda that needs to be a statement lambda, say so."""
    # (which can be a pattern without parentheses around it, as in '[x, y] => x')
    is_pattern = stripped_before.endswith(("]", "}")) and stripped_after.startswith("=>")
    if not is_pattern and (not stripped_after.startswith(("=>", "->")) or not stripped_before.endswith(")")):
        return None
    open_index = opening_bracket(stripped_before, len(stripped_before) - 1)
    if open_index is None or stripped_before[open_index] != ("(" if not is_pattern else "[" if stripped_before.endswith("]") else "{"):
        return None
    before_params = stripped_before[:open_index].rstrip(" \t\x0c")
    # (not if the parentheses are a call, as in f(x) -> ..., or the parameters of a def, as in def (x) => ...)
    word_match = re.search(r"\w+\Z", before_params, re.U)
    if word_match and (word_match.group(0) not in hard_keywords or word_match.group(0) == "def"):
        return None
    if before_params.endswith((")", "]", "}", ".")) or is_pattern and not re.search(lambda_start_re + r"\Z", before_params):
        return None
    params = stripped_before[open_index:] if is_pattern else stripped_before[open_index + 1:-1]
    param_list = split_top_level(params, ",")
    if all(lambda_param_re.match(param) for param in param_list):
        return None
    if any(re.match(r"[ \t]*[^\W\d]\w*[ \t]+[^\W\d]\w*[ \t]*\Z", param, re.U) for param in param_list):
        return "expected ',' between the lambda's parameters"
    if len(params) <= max_quoted_params_len and not any(c in params for c in indent_chars + strwrapper + unwrapper + "\n"):
        shown = "'def (" + params.strip() + ") => ...'"
    else:
        shown = "'def (...) => ...'"
    if not is_pattern and any(annotated_param_re.match(param) for param in param_list):
        return "a lambda with type annotations has to be a statement lambda (" + shown + ")"
    return "a lambda that pattern-matches its arguments has to be a statement lambda (" + shown + ")"


function_type_params_message = (
    "the parameters of a function type can't have names or defaults, only types (as in '(int) -> int';"
    + " to give them names or defaults, use a typing.Protocol with a '__call__' method)"
)
# a parameter with a name, and maybe a type or default, as opposed to just a type
named_param_re = lazy_regex(r"[ \t\x0c]*(?:\*{1,2}[ \t]*)?([^\W\d]\w*)[ \t]*(?:\?[ \t]*)?(?::(?![:=])|=(?![=>]))", re.U)
# what comes before a type in a statement (or in the parameters of a function or the fields of a data type)
before_type_re = lazy_regex(
    r"type[ \t]+[^\W\d]\w*[ \t]*(?:\[[^\[\]]*\])?[ \t]*=(?![=>])"
    + r"|(?!(?:" + "|".join(colon_block_keywords) + r"|match|case|lambda|def)\b)[^\W\d][\w.]*(?:\[[^\[\]]*\])?[ \t]*:(?![:=])[^=]*\Z"
    + r"|(?:[^:=]*[^\w.])?def\b.*->[^=:]*\Z"
    + r"|type[ \t]*\(.*->",
    re.U | re.S,
)
before_param_type_re = lazy_regex(r"[ \t\x0c]*(?:\*{1,2}[ \t]*)?[^\W\d]\w*[ \t]*:(?![:=])[^=]*\Z", re.U | re.S)
type_kwd_re = lazy_regex(r"(?:^|[^\w.])type[ \t]+[^,=]*\Z", re.U)


def is_in_type(original, loc):
    """Whether what's at loc is part of a type (going by what comes before it), as in an annotation or a type alias."""
    while True:
        open_index = unclosed_bracket(original, loc)
        start = code_line_at(original, loc)[0] if open_index is None else open_index + 1
        before = top_level_text(original[start:loc])
        if type_kwd_re.search(before):
            return True
        if open_index is None:
            return before_type_re.match(before) is not None
        if is_param_list(original, open_index):
            return before_param_type_re.match(before.rsplit(",", 1)[-1]) is not None
        # (or the bounds and defaults of type parameters)
        if original[open_index] == "[" and named_type_param_header_re.search(original[:open_index]):
            return True
        # (type (x) is a call)
        if re.search(r"(?<![\w.])type[ \t]*\Z", original[:open_index], re.U):
            return False
        loc = open_index


# what comes before type parameters
named_type_param_header_re = lazy_regex(r"(?<![\w.])(?:def|class|data|union|type)[ \t]+[^\W\d]\w*[ \t]*\Z", re.U)


def named_type_param_loc(original, open_index):
    """Get where the first parameter with a name is in the parentheses at open_index, if they have the parameters of a function
    type in them, as in '(a: int) -> int', or None."""
    close_index = closing_bracket(original, open_index + 1, len(original))
    if close_index is None or original[open_index] != "(" or not re.match(r"[ \t\x0c]*(?:->|=>)", original[close_index + 1:]):
        return None
    before = original[:open_index].rstrip(" \t\x0c")
    word_match = re.search(r"\w+\Z", before, re.U)
    # (not if the parentheses are a call or the parameters of a function)
    if is_param_list(original, open_index) or before.endswith((")", "]", "}")) or word_match and word_match.group(0) not in ("async", "type"):
        return None
    start = open_index + 1
    for param in split_top_level(original[start:close_index], ","):
        param_match = named_param_re.match(param)
        if param_match:
            return start + param_match.start(1) if is_in_type(original, open_index) else None
        start += len(param) + 1
    return None


# the start of a line with the types of a function's parameters, as in 'type(x: int) -> str'
type_signature_re = lazy_regex(r"type[ \t]*(?:\[[^\[\]\n]*\][ \t]*)?\(")


def type_signature_message(original, endpoint):
    """Get (message, where it points) for a 'type(...) -> <type>' signature with names for its parameters that isn't in a
    'case def', as in 'type(x: int) -> str' above an ordinary function, or None."""
    code_start, code = code_line_at(original, endpoint)
    type_match = type_signature_re.match(code)
    if type_match is None or in_case_def(original, endpoint):
        return None
    close_index = closing_bracket(code, type_match.end(), len(code))
    if (
        close_index is None
        or not re.match(r"[ \t]*->", code[close_index + 1:])
        or not any(named_param_re.match(param) for param in split_top_level(code[type_match.end():close_index], ","))
    ):
        return None
    return (
        "a 'type(...) -> <type>' signature can only be in a 'case def' (any other function's types go in its definition, as in"
        + " 'def f(x: int) -> str')",
        code_start,
    )


def function_type_message(original, endpoint):
    """Get (message, where it points) for a function type with names or defaults for its parameters that parsing stopped in or at
    the end of, as in 'x: (a: int, b: str = "") -> int', or None."""
    before = original[:endpoint].rstrip(" \t\x0c")
    open_index = opening_bracket(before, len(before) - 1) if before.endswith(")") else None
    if open_index is None:
        after_loc = len(original) - len(original[endpoint:].lstrip(" \t\x0c"))
        open_index = after_loc if original.startswith("(", after_loc) else unclosed_bracket(original, endpoint)
    while open_index is not None:
        param_loc = named_type_param_loc(original, open_index)
        if param_loc is not None:
            return function_type_params_message, param_loc
        open_index = unclosed_bracket(original, open_index)
    return None


# the parameters of a function type that start with a * or ** and aren't in parentheses, as in '**P -> int'
starred_function_type_re = lazy_regex(r"(?:[(\[,:=|]|->)[ \t\x0c]*((\*\*?)[ \t]*([^\W\d][\w.]*))[ \t\x0c]*->", re.U)


def starred_function_type_message(original, endpoint):
    """Get (message, where it points, suggestion) for the parameters of a function type not being in parentheses, as in
    'f: **P -> int', on the line that parsing stopped on, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    for match in starred_function_type_re.finditer(original, line_start, line_end):
        if match.start(1) <= endpoint and is_in_type(original, match.start(1)):
            params = match.group(2) + match.group(3)
            return (
                "the parameters of a function type with a '" + match.group(2) + "' need parentheses around them, as in '(" + params + ") -> ...'",
                match.start(1),
                (match.group(1) + original[match.end(1):match.end()], "(" + params + ") ->"),
            )
    return None


# what ends with an operand of a '|' in a type, such as 'int | str'
type_union_operand_re = lazy_regex(r"\|[ \t\x0c]*(?![ \t\x0c|>])([^,;:=|>]+)\Z", re.U)


def function_type_in_union_message(original, endpoint):
    """Get (message, where it points) for a function type without parentheses around it after a '|' that parsing stopped in or
    at the arrow of, as in 'x: int | str -> int', or None."""
    arrow_match = re.match(r"[^=\n\x0c]*?->", original[endpoint:])
    if arrow_match is None:
        return None
    arrow_loc = endpoint + arrow_match.end() - len("->")
    open_index = unclosed_bracket(original, arrow_loc)
    start = code_line_at(original, arrow_loc)[0] if open_index is None else open_index + 1
    before = original[start:arrow_loc].rstrip(" \t\x0c")
    operand_match = type_union_operand_re.search(top_level_text(before))
    if operand_match is None or not is_in_type(original, arrow_loc):
        return None
    return "a function type in a '|' needs its own parentheses, as in 'int | (str -> int)'", start + operand_match.start(1)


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


def missing_operand_message(text, original=None):
    """If text (which original starts with, if it's given) ends with an operator or keyword that needs an expression after it, say so."""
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
        if kwd == "not" and original is not None and (re.search(r"(?<![\w.])matches[ \t]+not\Z", text) or in_pattern(original, len(text))):
            return "expected a pattern after 'not'"
        return "expected an expression after '" + kwd + "'"
    return None


# an operator (as group 1) right before a closing bracket that has something before it (which makes it neither an operator function
#  nor a parameter list's '*' or '/', and leaves out the '|)' of a lazy list), which is never valid
operand_before_bracket_re = lazy_regex(
    r"[\w)\]}" + unwrapper + r"][ \t\x0c]*(?<![" + re.escape(op_chars) + r"])((?:" + "|".join(re.escape(op) for op in binary_only_ops if op != "|")
    + r"|\*\*|[+\-*])|(?<=[ \t\x0c])(?:and|or|in|is))[ \t\x0c]*[)\]}]",
    re.U,
)


def missing_operand_in_brackets_message(text):
    """If text has an operator or keyword that needs an expression after it right before a closing bracket, say so."""
    operand_match = operand_before_bracket_re.search(text)
    return None if operand_match is None else missing_operand_message(text[:operand_match.end(1)])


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
    # (if the parser stopped at a comment on a line of its own, what's wrong is whatever comes after it, or that nothing does)
    while line_end < len(original) and not strip_comment(strip_line(original[line_start:line_end])) and "#" in original[line_start:line_end]:
        endpoint = line_end + 1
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
    return not param or param in ("/", "*") or re.match(r"\*{0,2}[^\W\d]\w*[ \t\x0c]*(?::(?!:)|=|\Z)", param, re.U) is not None


def annotated_pattern_param_message(original, endpoint):
    """Get the message (with where it should point and its suggestion) for a type annotation on a parameter of a
    pattern-matching function, as in 'match def f(x: int) = x', 'def f((a, b), n: int) = a', 'def ((a, b), n: int) => a',
    or 'case(x: int) = x' in a 'case def', or None. Such parameters are patterns, which can't have annotations: a pattern
    that matches instances of the type checks it instead (and a 'case def' can declare its types with a 'type(...)' line).

    The parser stops at the annotation's ':', or, if every parameter up to there could be a normal function's, as in
    'def f(n: int, (a, b)) = a', at the first parameter that's a pattern, or after the name that it starts with, as in
    'def f(n: int, x + [1]) = x' and 'def f(n: int, int(x)) = x'."""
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
    is_lambda = False
    if def_match is None:
        def_match = re.search(r"(?<![\w.])((?:(?:async|match|copyclosure)[ \t]+)*)def[ \t]*(?:\[[^\[\]]*\][ \t]*)?\Z", before_params)
        is_lambda = def_match is not None
    in_case = def_match is None and re.match(r"case[ \t]*\Z", before_params) is not None and in_case_def(original, endpoint)
    #  (a 'match data', or a 'data' with a pattern as one of its fields)
    data_match = re.match(r"(match[ \t]+)?data[ \t]+[^\W\d]\w*[ \t]*(?:\[[^\[\]]*\][ \t]*)?\Z", before_params, re.U)
    if def_match is None and data_match is None and not in_case:
        return None
    params_text = original[open_index + 1:close_index]
    top_params = top_level_text(params_text)
    params = [(match.start(), match.end()) for match in re.finditer(r"[^,]+", top_params)]
    loc_index = loc - open_index - 1
    if original.startswith(":", loc) and not original.startswith((":=", "::"), loc):
        colon_index = loc_index
    else:
        # (the parser only got past an annotation if the parameter it stopped at is the first one that's a pattern)
        colon_index = None
        for param_start, param_end in params:
            if param_start <= loc_index < param_end:
                if plain_param(params_text[param_start:param_end]) or params_text[param_start:loc_index].strip(" \t\x0c") and not (
                    re.match(r"[ \t\x0c]*[^\W\d][\w.]*[ \t\x0c]*\Z", params_text[param_start:loc_index], re.U)
                    and re.match(r"[(+|.]|::|(?:as|and|or|is|in|if)\b", params_text[loc_index:param_end])
                ):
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
    all_plain = all(plain_param(params_text[start:end]) or data_match and params_text[start:end].strip(" \t\x0c").startswith("*") for start, end in params)
    if not in_case and not re.search(r"\b(?:match|addpattern|case)\b", (def_match or data_match).group(1) or "") and (
        all_plain
        # (a 'x -> int' in a data type's fields is more likely meant to be 'x: int' than a view pattern, and a 'x"int"' isn't
        #  a pattern)
        or data_match and ("->" in top_params or re.search(r"\w" + strwrapper, top_params))
    ):
        return None
    if in_case:
        what = "a 'case def' case's patterns"
    elif def_match:
        what = "the parameters of a pattern-matching " + ("lambda" if is_lambda else "function") + " are patterns, which"
    elif data_match.group(1):
        what = "the fields of a 'match data' are patterns, which"
    else:
        what = "a data type's fields are all patterns if one of them is, and patterns"
    suggestion = None
    if re.match(r"[^\W\d]\w*\Z", name, re.U) and name not in hard_keywords and re.match(r"[^\W\d][\w.]*\Z", annotation, re.U):
        instance_pattern = class_instance_pattern(annotation, name)
        advice = "use '" + instance_pattern + "' to match an instance of '" + annotation + "' and call it '" + name + "'"
        suggestion = (params_text[param_start:annotation_end].strip(" \t\x0c"), instance_pattern)
        if in_case:
            advice = "put them in a 'type(...) -> <type>' line in the 'case def', or " + advice
        elif data_match:
            #  (without 'match', annotations are fine, but don't check anything)
            advice += "; for annotations that aren't checked at runtime, leave off the 'match'" if all_plain else ""
        elif is_lambda:
            advice = "leave them off, or " + advice
        else:
            advice += "; to give the function a type signature, write it as a 'case def' with a 'type(...) -> <type>' line"
    elif in_case:
        advice = "put them in a 'type(...) -> <type>' line in the 'case def'"
    elif data_match or is_lambda:
        advice = ("leave them off; " if is_lambda else "") + "a pattern like 'int(n)' or 'Point() as p' matches an instance of a class"
    else:
        advice = (
            "a pattern like 'int(n)' or 'Point() as p' matches an instance of a class; to give the function a type signature,"
            + " write it as a 'case def' with a 'type(...) -> <type>' line"
        )
    return (what + " can't have type annotations (" + advice + ")", open_index + 1 + colon_index, suggestion)


def pattern_data_type_params_message(original, endpoint):
    """Get the message (with where it should point and no suggestion) for type parameters on a data type whose fields are
    patterns, as in 'match data D[T](x: T, int() as n)', where the parser stops at the '[', or 'data D[T](x, int() as n)', where it
    stops at the first field that's a pattern, or after the name that it starts with, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    header_match = re.compile(r"[" + indent_chars + r" \t]*(match[ \t]+)?data[ \t]+[^\W\d]\w*[ \t]*\[", re.U).match(original, line_start)
    close_index = closing_bracket(original, header_match.end(), line_end) if header_match else None
    params_match = re.compile(r"[ \t]*\(").match(original, close_index + 1) if close_index is not None else None
    params_end = closing_bracket(original, params_match.end(), line_end) if params_match else None
    if params_end is None:
        return None
    type_params_index = header_match.end() - 1
    all_plain = all(plain_param(param) for param in split_top_level(original[params_match.end():params_end], ","))
    if header_match.group(1):
        if endpoint > type_params_index:
            return None
        message = (
            "a 'match data' can't have type parameters, since its fields are patterns, which can't have type annotations"
            + " (a pattern like 'int(n)' or 'Point() as p' matches an instance of a class"
            + ("; for annotations that aren't checked at runtime, leave off the 'match'" if all_plain else "") + ")"
        )
    else:
        if all_plain or not params_match.end() <= endpoint < params_end:
            return None
        # (what it stopped at has to be a pattern, or what goes on with one after a name, rather than, say, 'x y')
        at_field_start = original[:endpoint].rstrip(" \t\x0c")[-1:] in "(,"
        if not re.match(r"[^\s=:]" if at_field_start else r"[(+|.]|::|(?:as|and|or|is|in|if)\b", original[endpoint:params_end].lstrip(" \t\x0c")):
            return None
        message = "a data type's fields are all patterns if one of them is, and a data type whose fields are patterns can't have type parameters"
    return message, type_params_index, None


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
# the 'def' of a statement lambda, what can start or come after the first of its parameters when they're missing their
#  parentheses, as in '[x, y] => x', 'x or y => x', or 'int() as x => x', and what only comes after a function's parameters
lambda_def_re = lazy_regex(r"(?<![\w.])def[ \t]+(?=[^\s(])")
bare_lambda_params_re = lazy_regex(
    r"(?:[\[{" + strwrapper + r"]|\d|==|\*{1,2}[^\W\d]"
    + r"|[^\W\d][\w.]*(?![\w.])(?:\([ \t\x0c]*\))?[ \t]*(?:(?:or|and|as|if)\b|::(?!=)|\+[ \t]|,|:[ \t]*[^\W\d][\w.]*(?:\[[ \t\x0c]*\])?[ \t]*\Z))",
    re.U,
)
lambda_params_end_re = lazy_regex(r"(?<![=!<>:])=(?!=)|->|;|(?<![\w.])(?:def|lambda)\b|(?<!:):(?![:=])[^:]*(?<!:):(?![:=])")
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
    # (and Elixir's 'do' instead of the ':')
    do_match = re.search(r"[ \t]+do\Z", guard) if not end_match else None
    if do_match:
        guard = guard[:do_match.start()]
    params = original[open_index + 1:close_index].strip(" \t\x0c")
    old = original[open_index:loc] + code[:guard_end].rstrip(" \t\x0c")
    if not guard or re.search(r"(?:^|[^\w.])if\b", top_level_text(params), re.U) or any(c in header + old for c in unquotable_chars):
        return (message, loc)
    params = params.rstrip(",").rstrip(" \t\x0c")
    new = "(" + (params + " " if params else "") + "if " + guard + ")"
    return (message + " (as in '" + header + new + "')", loc, (old, new + (":" if do_match else "")))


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


def unparenthesized_params_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for a pattern-matching lambda without parentheses around its
    parameters, as in 'def x or y => x' or 'def [x, y] => x', or None."""
    code_start, code = code_line_at(original, endpoint)
    top_code = top_level_text(code)
    for found in lambda_def_re.finditer(code):
        params_start = found.end()
        if code_start + params_start > endpoint + 1:
            break
        # (what's in the same brackets as the 'def', up to its '=>')
        params_end = expression_end(code, params_start)
        params = code[params_start:params_end]
        if top_code[found.start()] == " ":
            top_params = top_level_text(params)
        else:
            #  (including any other parameters, which, in a call, would look like other arguments)
            params = code[params_start:]
            top_params = top_level_text(params)
        arrow = re.search(r"=>", top_params)
        if arrow is None or code_start + params_start + arrow.start() < endpoint:
            continue
        params, top_params = params[:arrow.start()].rstrip(" \t\x0c"), top_params[:arrow.start()].rstrip(" \t\x0c")
        if not bare_lambda_params_re.match(top_params) or lambda_params_end_re.search(top_params):
            continue
        #  (at the start of a statement, a ':' is more likely to be that of a function that's missing its parameters)
        if not found.start() and re.search(r"(?<!:):(?!:)", top_params):
            continue
        can_quote = len(params) <= max_quoted_params_len and not any(c in params for c in unquotable_chars)
        return (
            ("a statement lambda with more than one parameter needs parentheses around them" if "," in top_params else "a statement lambda needs parentheses around its parameters")
            + " (as in 'def (" + (params if can_quote else "...") + ") => ...')",
            code_start + params_start,
            ("def " + params, "def (" + params + ")") if can_quote and found.group(0) == "def " else None,
        )
    return None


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

    # 'def' instead of 'case', as in 'def (0) = 1'
    def_match = re.match(r"def[ \t]*\(", code)
    if def_match and len(code_before) <= def_match.end():
        return ("expected 'case' rather than 'def' (the cases of a 'case def' look like 'case(...) = ...')", code_start, (def_match.group(0), "case("))

    # (or before it, as in 'def case(0) = 1')
    def_match = re.match(r"((?:(?:match|addpattern|case)[ \t]+)*def[ \t]+)case[ \t]*\(", code)
    if def_match and len(code_before) <= def_match.end():
        return ("the cases of a 'case def' don't have a 'def' (they look like 'case(...) = ...')", code_start, (def_match.group(1) + "case", "case"))

    # both a ':' and an '=' after the patterns, as in 'case(x): = 1'
    both_match = re.match(r"case[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*(:[ \t]*=|=[ \t]*:)(?!=)", code)
    if both_match and code_start + both_match.start(1) <= endpoint:
        return (
            "use either '=' or ':' after a 'case def' case's patterns, not both ('case(<patterns>) = <result>', or"
            + " 'case(<patterns>):' followed by statements)",
            code_start + both_match.start(1),
            (both_match.group(0), code[:both_match.start(1)].rstrip() + " ="),
        )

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
        elif patterns in ("else", "otherwise", "default"):
            patterns = "_"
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

    # a type signature without parentheses, as in 'type int -> int' or 'type: int -> int'
    if re.match(r"type(?:[ \t]*:|[ \t]+)(?![ \t]*(?:[=(]|\w+[ \t]*[=(\[])).*(?:->|=>)", code, re.U) and len(code_before) <= len("type ") + 1:
        return ("a type signature in a 'case def' is written as 'type(...) -> <type>', with its parameters in parentheses", code_start)

    # type parameters after 'type' instead of after the function's name, as in 'type[T](x: T) -> T'
    if re.match(r"type[ \t]*\[[^=]*\][ \t]*\(", code) and in_case_def(original, endpoint):
        header = enclosing_header(original, endpoint)
        name_match = None if header is None else re.search(r"\bdef[ \t]+(\w+)[ \t]*:", header[1], re.U)
        return (
            "the type parameters of a 'case def' go after its name" + (" (as in 'case def " + name_match.group(1) + "[T]:')" if name_match else "") + ", not after 'type'",
            code_start + code.index("["),
        )

    # a type signature with a body, as in 'type(x: int) -> int = x', or without a return type, as in 'type(x: int):'
    type_match = re.match(r"type[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*(?:(->)[^=:]*)?(=(?![=>])|=>|:|\Z)", code)
    if type_match and len(code_before) >= len("type("):
        message = "a type signature in a 'case def' is written as 'type(...) -> <type>' on its own line"
        if type_match.group(2) == "=>":
            return (
                "use '->' instead of '=>' before the return type of a type signature (as in 'type(...) -> <type>')",
                code_start + type_match.start(2),
                ("=>", "->"),
            )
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
        return (
            "use 'case _ =' instead of '" + old + "' (a match expression can only contain cases, as in 'case <pattern> = <result>')",
            code_start,
            (old, "case _ ="),
        )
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
    if has_cases and rest.startswith("->"):
        return (
            "a 'case def' can't have a return type annotation after its name (put it in a 'type(...) -> <type>' line at the start of"
            + " its block)",
            rest_loc,
        )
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
    if data_match and not re.search(r"(?:^|[^\w.])lambda\b|[^:]:[ \t]*-?\d", line, re.U) and any(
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
    # (a case of a 'case def' with something else wrong in it)
    if def_match.group(1) == "case" and in_case_def(original, endpoint):
        return None
    params = [param.strip(" \t\x0c") for param in top_level_text(def_match.group(3)).split(",")]
    if not (
        def_match.group(5) and def_match.group(4)
        or any(param in ("/", "*") or re.match(r"[^\W\d]\w*[ \t\x0c]*:", param, re.U) for param in params)
    ):
        return None
    name_and_bracket = def_match.group(1) + ("[" if def_match.group(2) else "(")
    # (pointing at the start of the definition, which can be on an earlier line than the parser stopped at)
    return (
        "expected 'def' before '" + def_match.group(1) + "' to define a function",
        line_loc_of(original, endpoint),
        (name_and_bracket, "def " + name_and_bracket),
    )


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
    # (not in the block of a one-line 'match <pattern> in <value>:', whose pattern must be what's wrong)
    if match_in_pattern_at(original, word_start) is not None:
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
        if word == "raise" and re.search(r"(?<![\w.])from\b", arg, re.U):
            return (message + " (use '(raise)(<exception>, <cause>)' instead)", False)
        message += " (use '(" + word + ")(...)', which " + ("raises" if word == "raise" else "asserts") + " its argument, instead)"
        # (not for 'assert cond, msg', whose arguments don't fit '(assert)(cond, msg)' as is)
        if original.startswith(",", arg_end):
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
                + " (only '.[]' and '.$[]' by themselves, which are the functions that get an item, leave it out"
                + ("; for the function that gets an item of '" + chain[1:-2] + "', leave out the '.', as in '" + chain[1:] + "'" if re.match(r"\.\w+\[\]\Z", chain, re.U) else "") + ")",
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
            return (implicit_partial_call_message, line_start + end)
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


# an update section with the wrong operator, as in '(.x := 1)' or '(.x: 1)'
update_colon_re = lazy_regex(r"\([ \t\x0c]*\.(?:[^\W\d]\w*|\[[^\[\]\n]*\])(?:\.[^\W\d]\w*|\[[^\[\]\n]*\])*[ \t\x0c]*(:=?)(?!:)", re.U)


def update_colon_message(original, endpoint):
    """Get (message, where it points, suggestion) if the parser stopped in an update section that has a ':=' or ':' instead of an '=', as
    in 'p |> (.x := 1)', or None."""
    line_start, line_end = line_bounds(original, endpoint)
    for match in update_colon_re.finditer(original, line_start, line_end):
        if match.start() <= endpoint <= match.end():
            return ("an update section uses '=', not '" + match.group(1) + "' (as in '(.x = 1)')", match.start(1), (match.group(1), "=") if match.group(1) == ":=" else None)
    return None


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


# (for a call of nothing, as in '.(x)')
implicit_partial_call_message = (
    "expected an attribute name after '.' (an implicit partial looks like '.attr' or '.method(args)'; to call what it's given, use a lambda, as in 'f => f(x)')"
)


# where what comes before an operator section's '.' without its own parentheses starts, and what can come after it
left_section_start_re = lazy_regex(
    r"^|[,;]|(?<!:):(?!:)|=>|->|(?<![=!<>])=(?![=>])|" + pipe_or_compose_re.pattern
    + r"|(?:^|[^\w.])(?:return|yield|from|if|then|else|assert|await|lambda|for|while|elif|case|match)(?!\w)",
    re.U,
)
after_left_section_re = lazy_regex(
    r"\Z|[\n\x0c,;)\]}:#]|" + pipe_or_compose_re.pattern + r"|(?:if|else|then|for|async|where)\b", re.U,
)
# the end of what comes before that '.', which has to be an operator with an operand before it
section_dot_operand_re = lazy_regex(
    r"[\w)\]}" + unwrapper + r"][ \t\x0c]*(?:"
    + "|".join(re.escape(op) for op in section_ops if op not in ("?", "=")) + r"|`[^`]*`|(?<![\w.])(?:not[ \t]+in|is[ \t]+not|and|or|in|is))\Z",
    re.U,
)


def unparenthesized_left_section_message(original, endpoint):
    """Get the message for parsing stopping at the '.' of an operator section with its '.' on the right and without its own
    parentheses, as in 'f(1 + ., x)', 'f(x |> ., y)', or 'g = 1 + .', or at one used as part of a slice, as in 'xs[:.]', or None."""
    before = original[:endpoint].rstrip(" \t\x0c")
    if not before.endswith(".") or not after_left_section_re.match(original[endpoint:].lstrip(" \t")):
        return None
    dot_loc = len(before) - 1
    open_loc = unclosed_bracket(original, dot_loc)
    start = line_loc_of(original, endpoint) if open_loc is None else open_loc + 1
    if start is None:
        return None
    contents = original[start:dot_loc]
    top_contents = top_level_text(contents)
    if (
        open_loc is not None
        and original[open_loc] == "["
        and re.search(r"[\w)\]}$" + unwrapper + r"]\Z", original[:open_loc], re.U)
        and re.search(r"(?:^|[^:]):[ \t\x0c]*\Z|^[ \t\x0c]*\Z", top_contents)
    ):
        if not top_contents.strip():
            return ("an index can't be left out with a '.' (use 'xs[]', or a lambda, as in 'i => xs[i]')", dot_loc)
        return ("part of a slice can't be left out with a '.' (use a lambda, as in 'i => xs[:i]')", dot_loc)
    starts = list(left_section_start_re.finditer(top_contents))
    # (a pipe or composition right before the '.' is the section's operator, whose operand can have others in it, unless there's
    #  another after the '.', in which case it's more likely an implicit partial without its attribute)
    last_op = pipe_or_compose_re.match(starts[-1].group())
    if last_op and not top_contents[starts[-1].end():].strip(" \t\x0c"):
        if (
            pipe_or_compose_re.match(original[endpoint:].lstrip(" \t\x0c"))
            or not re.search(r"[\w)\]}" + unwrapper + r"]\Z", contents[:starts[-1].start()].rstrip(" \t\x0c"), re.U)
        ):
            return None
        starts = [match for match in starts if not pipe_or_compose_re.match(match.group())]
    operand_start = starts[-1].end()
    operand = contents[operand_start:]
    if not last_op and not section_dot_operand_re.search(operand.rstrip(" \t\x0c")):
        return None
    # (it's fine as the only thing in its parentheses, as in '(1+.)' or 'map$(1+.)')
    if open_loc is not None and original[open_loc] == "(" and not operand_start and original[endpoint:].lstrip(" \t\x0c").startswith(")"):
        return None
    return ("an operator implicit partial needs its own parentheses (" + quoted_section(operand + ".") + ")", dot_loc)


# an operator (that has an operator function) that's all of an item in some brackets, or its value, as in 'f(key=+)', up to where it ends
lone_operator_re = lazy_regex(
    r"(?:[\[({,:]|(?<=[\w \t])=)[ \t\x0c]*(" + "|".join(re.escape(op) for op in section_ops if op != "?")
    + r"|(?:not[ \t]+in|is[ \t]+not|and|or|in|is|not)(?!\w))[ \t\x0c]*(?=[,)\]}])",
    re.U,
)


def lone_operator_message(original, endpoint):
    """Get the message for parsing stopping at an operator that's one of several arguments or items all by itself, as in
    'reduce(+, xs)', where an operator function needs its own parentheses, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    open_index = unclosed_bracket(original, endpoint)
    header_start = line_start if open_index is None else line_bounds(original, open_index)[0]
    # (where a function's parameters or a pattern are, '*' and '/' mean something else)
    if re.search(r"(?<![\w.])(?:def|lambda|data|case|match|matches)\b|=>", original[header_start:line_end]):
        return None
    for match in lone_operator_re.finditer(original, line_start, line_end):
        # (the parser stops before the bracket, or the '$' before it, for a '|', since '(|' starts a lazy list)
        start = match.start() - original.startswith("$", match.start() - 1) if match.group().startswith("(|") else match.start(1)
        if start <= endpoint <= match.end():
            # (an operator function doesn't make sense as an index, so there, as in 'xs[-]', it's more likely missing an operand)
            item_open = unclosed_bracket(original, match.start(1))
            if item_open is not None and original[item_open] == "[" and re.search(r"[\w)\]}$" + unwrapper + r"]\Z", original[:item_open], re.U):
                return None
            op = re.sub(r"[ \t]+", " ", match.group(1))
            return ("an operator function needs its own parentheses ('(" + op + ")')", match.start(1))
    return None


# an operator section of an operator that only has one operand, as in '(. not ready)'
unary_op_section_re = lazy_regex(r"\([ \t]*\.[ \t]*(not\b(?!\W+(?:in|matches)\b)|~)[ \t]*")


def unary_op_section_message(original, endpoint):
    """Get the message for an operator section of an operator that only has one operand, as in '(.not `isinstance` int)', on the line
    that parsing stopped on, or None."""
    line_start, line_end = line_bounds(original, endpoint)
    section_match = unary_op_section_re.search(original[line_start:line_end])
    if section_match is None:
        return None
    op = section_match.group(1)
    start, end = line_start + section_match.start(), line_start + section_match.end()
    close_loc = closing_bracket(original, end, len(original))
    rest = "" if close_loc is None else original[end:close_loc].strip()
    if re.match(r"`|(?:is|in|matches)\b|[<>=!]=|[<>]", rest) and not any(c in rest for c in unquotable_chars):
        fix = "use '(=> " + op + (" " if op == "not" else "") + "_ " + rest + ")' instead"
    else:
        fix = "for a function that applies '" + op + "', use the operator function '(" + op + ")'"
    return (
        "an operator section leaves out one of an operator's two operands, and '" + op + "' only has one (" + fix + ")",
        start + section_match.group(0).index(op),
    )


def unparenthesized_infix_in_section_message(original, endpoint):
    """Get the message for a backtick call (or a custom operator, which has been replaced with one) that's in the operand of
    an operator section without parentheses around it, as in '(. + x `f` y)' or '(x `f` y + .)', or None."""
    open_loc = unclosed_bracket(original, endpoint)
    if open_loc is None or original[open_loc] != "(":
        return None
    close_loc = closing_bracket(original, endpoint, len(original))
    if close_loc is None:
        return None
    contents = original[open_loc + 1:close_loc]
    top_contents = top_level_text(contents)
    if "," in top_contents or not_just_operators_re.search(top_contents) or assign_eq_re.search(top_contents):
        return None
    # (the operator that the section is for can also be a backtick call, but then its '.' is right next to it)
    stripped = top_contents.strip(" \t\x0c")
    operand = re.sub(r"\A\.[ \t\x0c]*`[^`]*`|`[^`]*`[ \t\x0c]*\.\Z", "", stripped)
    if operand == stripped and not (len(section_dots(contents)) == 1 and (stripped.startswith(".") or stripped.endswith("."))):
        return None
    infix_match = re.search(r"`[^`]*`", operand)
    if not infix_match:
        return None
    return (
        "a backtick call or custom operator in the operand of an operator section needs its own parentheses (as in '(. + (x `f` y))')",
        open_loc + 1 + top_contents.index(infix_match.group(0), top_contents.index(operand)),
    )


def multiple_updates_message(original, endpoint):
    """Explain a ',' after the value of an update section, as in '(.x = 1, .y = 2)' or '(.x = 1, 2)' (an update
    section makes one update, and a tuple value needs its own parentheses), or a ';', as in '(.x = 1; .y = 2)',
    if that's where the parser stopped, as (message, where the ',' is) or (message, that, suggestion), or else None."""
    comma_loc = endpoint + len(original[endpoint:]) - len(original[endpoint:].lstrip(" \t\x0c"))
    sep = original[comma_loc:comma_loc + 1]
    if sep not in (",", ";"):
        return None
    open_loc = unclosed_bracket(original, endpoint)
    if open_loc is None or original[open_loc] != "(" or not looks_like_update(original[open_loc + 1:endpoint]):
        return None
    close_loc = closing_bracket(original, comma_loc, len(original))
    if close_loc is None or original[close_loc] != ")":
        return None
    contents = original[open_loc + 1:close_loc]
    updates = [part.strip(" \t\x0c") for part in split_top_level(contents, sep)]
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
    if sep == ";":
        return None
    # (the first of several arguments of a call or partial)
    before = original[:open_loc]
    if before.endswith("$") or re.search(r"[\w)\]]\Z", before, re.U) and not hard_keyword_at_end_re.search(before):
        section = updates[0]
        can_quote = not any(c in section for c in unquotable_chars)
        return (
            "an update section needs its own parentheses next to other arguments, as in '" + ("(" + section + ")" if can_quote else "f((.x = 1), y)") + "'",
            comma_loc,
        ) + (((section, "(" + section + ")"),) if can_quote else ())
    return ("expected ')' after the update section's value (a tuple as the value needs its own parentheses, as in '(.x = (1, 2))')", comma_loc)


call_open_re = lazy_regex(r"(?<=[\w)\]])\$?\(", re.U)


def update_next_to_args_message(original, endpoint):
    """Get the message for the first update section without its own parentheses that's next to other arguments in a call on the line
    that the parser stopped on, if it's before where it stopped, as in 'map(.x = 1, xs)' at the start of a statement, where the
    parser gets to the end (since that could have been an assignment to something that's called), or None."""
    line_start, _ = line_bounds(original, endpoint)
    for open_match in call_open_re.finditer(original, line_start, endpoint):
        close_loc = closing_bracket(original, open_match.end(), len(original))
        if close_loc is None or original[close_loc] != ")" or hard_keyword_at_end_re.search(original, line_start, open_match.start()):
            continue
        args = split_top_level(original[open_match.end():close_loc], ",")
        if len(args) < 2:
            continue
        arg_loc = open_match.end()
        for i, arg in enumerate(args):
            arg_end = arg_loc + len(arg)
            if arg_end > endpoint:
                break
            if looks_like_update(arg.strip(" \t\x0c")):
                if i == 0:
                    return multiple_updates_message(original, arg_end)
                op_match = assign_eq_re.search(top_level_text(arg))
                return update_path_message(original, arg_loc + op_match.start())
            arg_loc = arg_end + 1
    return None


def match_in_pattern_at(original, endpoint):
    """If the parser stopped at the start of the block of a 'match <pattern> in <value>:', which it does when it couldn't parse
    the pattern, since the header also parses as that of a 'match <value>:' block of 'case' blocks (or, if it ends with a
    guard, which those can't have, at the ':'), get (where the pattern starts, where it ends), or None."""
    code_start = line_loc_of(original, endpoint)
    if code_start is None:
        return None
    if endpoint <= code_start:
        header_start, header_line = next(iter(previous_lines(original, endpoint)), (None, None))
        if header_line is None or enclosing_header(original, endpoint) != (header_start, header_line):
            return None
    #  (with its block on the same line, as in 'match x in xs: pass')
    else:
        header_start, header_line = code_start, original[code_start:endpoint + original.startswith(":", endpoint)]
    header_match = re.match(r"[ \t" + indent_chars + r"]*match\b(.*?[^\w.])in\b.*(?<!:):[ \t\x0c" + indent_chars + r"]*\Z", strip_comment(top_level_text(header_line)), re.U)
    return None if header_match is None else (header_start + header_match.start(1), header_start + header_match.end(1))


def pattern_text_at(original, endpoint):
    """If the parser stopped in the pattern of a case, in one of the parameters of a function (or fields of a data type)
    that can be patterns, after 'with ... as' or '[match] for', in a 'match <pattern> in <value>:', or on the left-hand side of
    an assignment, or right after one, get (where the pattern starts, its text, what goes before a guard for it, as in 'case ' or
    'def f(', or just the keyword for a 'with', 'for', or 'match', where a guard would go after something else, or None for an
    assignment), or None."""
    line_start, line_end = line_bounds(original, endpoint)
    code_start = line_loc_of(original, endpoint)
    if code_start is None or endpoint < code_start:
        return None
    code = strip_comment(original[code_start:line_end])
    if re.match(r"case\b(?![ \t]+(?:def|data|class)\b)", code) and not in_case_def(original, endpoint):
        #  (but not one that's meant to be a variant of a union, as in 'case Circle(r: float)' under 'data Shape:')
        header = enclosing_header(original, endpoint)
        header_match = None if header is None else re.match(r"(case|data|class|union)[ \t]+([^\W\d]\w*)[^\n]*:\Z", strip_comment(strip_line(header[1])), re.U)
        if header_match and (header_match.group(1) != "case" or is_class_name(header_match.group(2))):
            return None
        start = code_start + len("case")
        # (up to its guard, or the '=' or ':' after it)
        text = pattern_end_re.split(top_level_text(code[len("case"):]), maxsplit=1)[0]
        return None if endpoint > start + len(text) else (start, original[start:start + len(text)], "case ")
    #  (or the 'match <pattern>:' of a deprecated 'case <value>:' block, but not a match statement in a case's block)
    if re.match(r"match\b(?![ \t]*(?:def|data|with|for|async)\b)", code):
        header = enclosing_header(original, endpoint)
        if header is not None and re.match(r"cases?\b(?![ \t]*(?:def|data)\b)[^\n]*:\Z", strip_comment(strip_line(header[1]))):
            outer_header = enclosing_header(original, header[0])
            if outer_header is None or not is_match_header(outer_header[1]):
                start = code_start + len("match")
                text = pattern_end_re.split(top_level_text(code[len("match"):]), maxsplit=1)[0]
                if endpoint <= start + len(text) and not re.search(r"(?<![\w.])in\b", text, re.U):
                    return start, original[start:start + len(text)], "match "
    # (in the outermost brackets that have parameters in them, since any others are in one of those parameters)
    params = None
    open_index = unclosed_bracket(original[line_start:line_end], endpoint - line_start)
    while open_index is not None:
        if original[line_start + open_index] == "(":
            header_match = pattern_params_header(original, line_start + open_index)
            if header_match is not None:
                params = line_start + open_index + 1, header_match[0]
        open_index = unclosed_bracket(original[line_start:line_end], open_index)
    if params is not None:
        params_start, header = params
        start = params_start + top_level_text(original[params_start:endpoint]).rfind(",") + 1
        close_index = closing_bracket(original, params_start, line_end)
        text = split_top_level(original[start:line_end if close_index is None else close_index], ",")[0]
        text = text[:len(pattern_end_re.split(top_level_text(text), maxsplit=1)[0])]
        return None if endpoint > start + len(text) else (start, text, header + (" (" if header.endswith("def") else "("))
    match_in_pattern = match_in_pattern_at(original, endpoint)
    if match_in_pattern is not None:
        start, end = match_in_pattern
        return start, original[start:end], "match"
    inner_pattern = inner_pattern_at(original, endpoint)
    if inner_pattern is not None:
        start, end, kwd = inner_pattern
        return start, original[start:end], kwd
    first_word = re.match(r"\w*", code, re.U).group(0)
    #  (or inside of the brackets that are all of an assignment's left-hand side)
    if code[:1] in ("(", "[", "{") and endpoint > code_start:
        close_index = closing_bracket(code, 1, len(code))
        if close_index is not None and endpoint - code_start <= close_index and re.match(r"[ \t]*=(?![=>])", code[close_index + 1:]):
            return code_start, code[:close_index + 1], None
    if (
        re.match(r"[ \t]*=(?![=>])", original[endpoint:])
        # (not another operator, as in '===')
        and not re.search(r"[-+*/%@&|^~<>=!.:$?]\Z", original[code_start:endpoint])
        and unclosed_bracket(code, endpoint - code_start) is None
        and first_word not in hard_keywords
    ):
        return code_start, original[code_start:endpoint], None
    return None


def destructuring_text_at(original, endpoint):
    """If the parser stopped partway through the pattern of a destructuring assignment or a 'match <pattern> in <value>:', as in
    'match A(_) as B(y) = x', or at the start of the block of the latter, get (where the pattern starts, its text, 'match', or
    None if it doesn't start with that), or None."""
    match_in_pattern = match_in_pattern_at(original, endpoint)
    if match_in_pattern is not None:
        start, end = match_in_pattern
        return start, original[start:end], "match"
    code_start, code = code_line_at(original, endpoint)
    first_word = re.match(r"\w*", code, re.U).group(0)
    if first_word in hard_keywords:
        return None
    end_match = plain_assign_eq_re.search(top_level_text(code))
    if end_match is None and first_word == "match":
        end_match = re.search(r"(?<![\w.])in\b", top_level_text(code), re.U)
    if end_match is None or endpoint > code_start + end_match.start():
        return None
    pattern_start = len("match") if first_word == "match" else 0
    return code_start + pattern_start, code[pattern_start:end_match.start()], first_word if pattern_start else None


# what ends a pattern: its guard, or the '=' or ':' after it
pattern_end_re = lazy_regex(r"(?<![\w.])if\b|(?<![=!<>:])=(?!=)|(?<!:):(?![:=])", re.U)
# what a pattern with an expression in it has: a view pattern's '->', an infix check's '`', or an '==' or 'is' check
expression_in_pattern_re = lazy_regex(r"->|`|(?:\A|[(\[{,|:]|(?<![\w.])(?:and|or))[ \t\x0c]*(?:==|is\b)", re.U)
# an '==' pattern joined with '+', where it comes first (as group 1, with its value as group 2 or 3), as in '==start + rest',
#  or last (as group 4, with its value as group 5 or 6), as in 'rest + ==end'
joined_equality_re = lazy_regex(
    r"(\([ \t]*==[ \t]*([\w.]+)[ \t]*\)|==[ \t]*([\w.]+))[ \t\x0c]*\+(?!=)|\+[ \t\x0c]*(\([ \t]*==[ \t]*([\w.]+)[ \t]*\)|==[ \t]*([\w.]+))",
    re.U,
)
# JavaScript's '...rest' and Rust's '..rest' and '..'
rest_pattern_re = lazy_regex(r"(?:\A|[(\[,])[ \t\x0c]*(\.\.\.?[ \t]*([^\W\d]\w*)?)[ \t\x0c]*(?=[)\],]|\Z)", re.U)
# a range, as in '1..5' or Rust's '1..=5'
range_pattern_re = lazy_regex(r"(-?\d\w*|" + strwrapper + r"\d+" + unwrapper + r")[ \t]*\.\.\.?=?[ \t]*(-?\d\w*|" + strwrapper + r"\d+" + unwrapper + r")")
# a comparison
comparison_re = lazy_regex(r"(?<![-+*/%@&|^~<>=!.:$?])(?:<=|>=|!=|==|<|>)(?![-+*/%@&|^~<>=!.:$?])|(?<![\w.])(?:not[ \t]+)?in(?!\w)", re.U)
math_pattern_re = lazy_regex(
    r"(?:\A|[(\[{,|=]|(?<!:):|(?<![\w.])(?:and|or))[ \t\x0c]*([\w.]+)[ \t]*(\+|-|\*\*?|//?|%)[ \t]*([\w.]+)[ \t\x0c]*(?=[)\]},|]|(?:and|or)\b|\Z)",
    re.U,
)
# a field that has to be equal to something, without the space that keeps '= ==' from being '===', as in 'Point(x===y)'
field_equality_re = lazy_regex(r"[(,][ \t\x0c]*([^\W\d]\w*)[ \t]*(===)(?!=)", re.U)
# a check that something isn't something else that starts with 'is not', as in 'case is not None:'
is_not_pattern_re = lazy_regex(r"(?:\A|[(\[{,|:]|(?<![=<>!])=|(?<![\w.])(?:and|or|not))[ \t\x0c]*(is[ \t]+not[ \t]+(\w[\w.]*))", re.U)
# a negation with a '!', or one with a 'not' that comes after what binds more tightly than it does
negated_pattern_re = lazy_regex(r"(?:\A|[(\[{,|:+]|(?<![=<>!])=|(?<![\w.])(?:and|or|not))[ \t\x0c]*(!)(?!=)|([|+])[ \t\x0c]*not\b", re.U)
# Haskell's 'x:xs' (as opposed to 'n: int')
cons_pattern_re = lazy_regex(r"([^\W\d]\w*):((?:[^\W\d]\w*:)*(?:[^\W\d]\w*s|rest|tail|tl|t|_))\Z", re.U)
# a name with a ':' and something after it in parentheses or square brackets, as in the 'n: int' of '(n: int, m)'
annotated_pattern_re = lazy_regex(r"[(\[,][ \t\x0c]*([^\W\d]\w*)[ \t]*(:)(?![:=])[ \t]*", re.U)
# Rust's 'Point { x, y }', and JavaScript's '{ x, y }'
brace_class_pattern_re = lazy_regex(r"(?<![\w.])([A-Z]\w*(?:\.\w+)*)[ \t]*(\{)", re.U)
dotted_item_pattern_re = lazy_regex(r"[(\[{,][ \t\x0c]*([^\W\d]\w*(?:\.[^\W\d]\w*)+)[ \t\x0c]*(?=[)\]},:])", re.U)
brace_names_pattern_re = lazy_regex(r"(?<!\w)\{[ \t]*((?:[^\W\d]\w*[ \t]*,[ \t]*)*(?!(?:True|False|None)\b)[^\W\d]\w*)[ \t]*,?[ \t]*\}", re.U)


# a class and its arguments without parentheses, as in Haskell's 'Cons x xs'
unparenthesized_class_pattern_re = lazy_regex(r"([^\W\d][\w.]*)((?:[ \t]+[^\W\d]\w*)+)\Z", re.U)
# words that aren't likely to be the names of classes or variables in a pattern
pattern_soft_keywords = ("data", "match", "case", "type", "addpattern", "copyclosure", "recursive", "operator", "where", "when", "async", "is", "as", "in")


def exclamation_pattern_message(pattern, loc):
    """The message for a pattern that starts with a '!' at the given location."""
    m = re.match(r"!([ \t]*)(\w+|[(\[{])", pattern, re.U)
    return ("a pattern uses 'not' instead of '!' (as in 'not None')", loc, (m.group(0), "not " + m.group(2)) if m else None)


def is_class_name(name):
    """Whether name (possibly dotted) is likely to be that of a class: a built-in one or one that's capitalized."""
    return name in builtin_type_names or name.split(".")[-1][:1].isupper()


def range_pattern_message(range_match, header):
    """Get (message,) for a match of range_pattern_re in a pattern that comes after header."""
    low, high = range_match.groups()
    if low.startswith(strwrapper) or high.startswith(strwrapper):
        low, high = '"a"', '"z"'
    if header in ("with", "for", "match"):
        return ("a pattern can't be a range (to check if something's in one, use an 'if', as in 'if " + low + " <= n <= " + high + ":')",)
    return ("a pattern can't be a range (use a guard, as in '" + header + "n if " + low + " <= n <= " + high + (")" if header.endswith("(") else "") + "')",)


def cons_pattern_message(pattern):
    """Get the message for Haskell's 'x:xs', or None if pattern doesn't look like one."""
    if not cons_pattern_re.match(pattern):
        return None
    items = pattern.split(":")
    split_pattern = "".join("[" + item + "] + " for item in items[:-1]) + items[-1]
    return "use '" + split_pattern + "' (or '" + split_pattern.replace("+", "::") + "', for any iterable) instead of '" + pattern + "' to match the first item and the rest"


def dict_pattern_key_message(key):
    """Get the message for a plain name as the key of a dict pattern, as in 'case {name: value}:'."""
    return (
        "a dict pattern's keys can't be plain names like '" + key + "' (use '\"" + key + "\"' for the string key, or '=="
        + key + "' for the key that " + key + " holds)"
    )


# a key of a dict pattern or an item of a set pattern in parentheses (which can only have one level of others in them), and a plain
#  name in one
paren_const_re = lazy_regex(r"(?<=[{,])[ \t]*(\((?:[^(){}]|\([^(){}]*\))*\))[ \t]*(?=(:(?!=))|[,}])", re.U)
name_in_parens_re = lazy_regex(r"[(,][ \t(]*([^\W\d]\w*)(?=[ \t]*[,)])", re.U)


def paren_const_name_message(original, start, end):
    """Get (message, where it points) for a plain name in parentheses as the key of a dict pattern or an item of a set pattern
    between start and end, as in 'case {(name, 1): value}:', or None."""
    for const_match in paren_const_re.finditer(original, start, end):
        const = const_match.group(1)
        open_index = unclosed_bracket(original, const_match.start(1))
        if open_index is None or original[open_index] != "{":
            continue
        for name_match in name_in_parens_re.finditer(const):
            name = name_match.group(1)
            if name not in ("True", "False", "None"):
                if "," not in const and const_match.group(2):
                    message = dict_pattern_key_message(name)
                else:
                    message = "the constants in a dict or set pattern can't be plain names like '" + name + "' (use '==" + name + "' for the value that " + name + " holds)"
                return message, const_match.start(1) + name_match.start(1)
    return None


# a constant that can be the key of a dict pattern or an item of a set pattern: a number, a string, a dotted name, or a
#  name that's a constant
pattern_const_re = lazy_regex(
    r"(?:[-+]?[ \t]*\d[\w.]*(?:[ \t]*[-+][ \t]*[-+]?\d[\w.]*[jJ])?|(?:[A-Za-z]{0,3}" + strwrapper + r"\d+" + unwrapper + r"[ \t\x0c]*)+"
    + r"|[^\W\d]\w*(?:[ \t]*\.[ \t]*[^\W\d]\w*)+|True|False|None)\Z",
    re.U,
)


def pattern_const_message(text, what):
    """Get (message, index in text of what it's about) for text that's where a constant in a dict or set pattern goes, where what
    is what to call those, if it isn't one, or None."""
    const = text.strip(" \t\x0c")
    index = len(text) - len(text.lstrip(" \t\x0c"))
    if not const or const.startswith("=") or pattern_const_re.match(const):
        return None
    if const == "_":
        return what + " can't be '_', since they have to be what to look for", index
    if re.match(r"[^\W\d]\w*\Z", const, re.U):
        if what.startswith("a dict"):
            return dict_pattern_key_message(const), index
        return what + " can't be plain names like '" + const + "' (use '==" + const + "' for the value that " + const + " holds)", index
    if const.startswith("*"):
        return what + " can't have '" + (const if len(const) <= max_quoted_section_len and not any(c in const for c in unquotable_chars) else "*...") + "' in them", index
    if const[0] in "([{" and closing_bracket(const, 1, len(const)) == len(const) - 1:
        if const[0] != "(":
            return what + " can't be " + ("lists" if const[0] == "[" else "sets or dicts") + ", which aren't hashable" + (" (for a tuple, use '(...)')" if const[0] == "[" else ""), index
        items = split_top_level(const[1:-1], ",")
        item_start = index + 1
        for item in items:
            message_and_index = pattern_const_message(item, what if len(items) == 1 else "the constants in a dict or set pattern")
            if message_and_index is not None:
                message, item_index = message_and_index
                return message, item_start + item_index
            item_start += len(item) + 1
        return None
    # (only if what's there is an expression, rather than, say, two constants with nothing between them)
    if not re.search(r"[-+*/%&|^<>(\[$]", const) or re.search(r"->|=", const) or pattern_pair_re.search(const):
        return None
    can_quote = len(const) <= max_quoted_section_len and not any(c in const for c in unquotable_chars)
    if not can_quote:
        const = "(...)"
    elif atom_start(const) != 0:
        const = "(" + const + ")"
    if what.startswith("the constants"):
        what = "the items of a tuple in a dict or set pattern"
    return what + " have to be constants or '==' checks (as in '==" + const + "')", index


# the brace that a dict or set pattern starts with, and any prefix that it has
pattern_brace_re = lazy_regex(r"(?<![\w.])(?:[sm]|f?s|sf?|f)?\{", re.I)


def brace_pattern_message(original, start, end):
    """Get (message, where it points[, suggestion]) for what can't be in a dict or set pattern in the patterns between start and
    end, as in 'case s{a, *_}:', 'case {name: x}:', 'case {1 + 1: x}:', or 'case {"a": x, *rest}:', or None."""
    for brace_match in pattern_brace_re.finditer(original, start, end):
        item_start = brace_match.end()
        # (not in an expression in a pattern, as in 'case f({a, b}) -> x:' or 'case ==s{a, b}:', where anything is fine)
        if not re.search(r"(?:\A|[(\[{,|]|(?<!:):|(?<![=!<>])=|(?<![\w.])(?:and|or))[ \t\x0c]*\Z", original[start:brace_match.start()], re.U):
            continue
        close_index = closing_bracket(original, item_start, end)
        if close_index is None or re.match(r"[ \t\x0c]*->", original[close_index + 1:]):
            continue
        items = split_top_level(original[item_start:close_index], ",")
        colons = [re.search(r"(?<!:):(?![:=])", top_level_text(item)) for item in items]
        is_dict = any(colons) or any(item.strip(" \t\x0c").startswith("**") for item in items)
        for item, colon in zip(items, colons):
            stripped = item.strip(" \t\x0c")
            item_loc = item_start + len(item) - len(item.lstrip(" \t\x0c"))
            star_match = re.match(r"(\*(?!\*)|\.\.\.?)[ \t]*([^\W\d]\w*)?\Z", stripped, re.U)
            if star_match and is_dict:
                name = star_match.group(2)
                if name in (None, "_"):
                    return "a dict pattern doesn't need '" + stripped + "', since it already allows any other items", item_loc
                return "use '**" + name + "' instead of '" + stripped + "' for the rest of the items in a dict pattern", item_loc, (stripped, "**" + name)
            elif star_match and star_match.group(2) != "_":
                return "a set pattern can't bind the rest of the items (use '*_' to allow other items without binding them)", item_loc
            eq_match = plain_assign_eq_re.search(top_level_text(item)) if not colon and not star_match else None
            if eq_match and item[:eq_match.start()].strip(" \t\x0c"):
                return "a dict pattern's items use ':' rather than '=' (as in '{\"a\": x}')", item_start + eq_match.start()
            if not star_match and (colon or not is_dict):
                message_and_index = pattern_const_message(item[:colon.start()] if colon else item, "a dict pattern's keys" if is_dict else "a set pattern's items")
                if message_and_index is not None:
                    message, index = message_and_index
                    return message, item_start + index
            item_start += len(item) + 1
    return None


def foreign_destructuring_message(original, endpoint):
    """Get (message, where it points) for a destructuring assignment whose pattern is written as in another language, as in
    Haskell's '(x:rest) = xs' or JavaScript's '{a: b} = xs', or None."""
    code_start, code = code_line_at(original, endpoint)
    found = re.match(r"(?:let[ \t]+)?\([ \t]*([\w: \t]+?)[ \t]*\)[ \t]*=(?![=>])", code, re.U)
    message = cons_pattern_message(re.sub(r"[ \t]*:[ \t]*", ":", found.group(1))) if found else None
    if message is not None:
        return (message, code_start + found.start(1))
    found = re.match(r"\{(?:[^{}]*,)?[ \t]*([^\W\d]\w*)[ \t]*:(?![:=])[^{}]*\}[ \t]*=(?![=>])", code, re.U)
    if found and found.group(1) not in ("True", "False", "None"):
        return (dict_pattern_key_message(found.group(1)), code_start + found.start(1))
    found = re.match(r"\{[^{}]*\}[ \t]*=(?![=>])", code)
    return paren_const_name_message(original, code_start, code_start + found.end()) if found else None


def annotated_pattern_message(name, cls):
    """Get (message, how to match an instance of the class cls and call it name) for a type annotation in a pattern, as in
    'case n: int:', where cls is None if it's not just the name of a class."""
    instance_pattern = None if cls is None else class_instance_pattern(cls, name)
    return (
        "patterns can't have type annotations ("
        + (
            "a pattern like 'int(n)' or 'Point() as p' matches an instance of a class"
            if cls is None else
            "use '" + instance_pattern + "' to match an instance of '" + cls + "' and call it '" + name + "'"
        ) + ")",
        instance_pattern,
    )


def foreign_pattern_message(original, endpoint):
    """Get the message (with where it points and its suggestion, if any) for something that can't be in a pattern, but is what
    a guard is for or can be in a pattern in other languages, as in 'case x > 5:', 'case [x, ...rest]:', 'case (x:xs):',
    'case (n: int, m):', 'case 1..5:', or 'case Point { x, y }:', or None."""
    pattern = pattern_text_at(original, endpoint)
    if pattern is None:
        return None
    start, text, header = pattern
    stripped = text.strip(" \t\x0c")
    close = ")" if header is not None and header.endswith("(") else ""
    has_guard = header not in ("with", "for", "match")

    # (only up to where the parser stopped, since there's nothing wrong with the pattern before that)
    def find(regex, group):
        for found in regex.finditer(text):
            if start + found.start(group) <= endpoint:
                return found
        return None

    equality_match = find(field_equality_re, 2)
    if equality_match:
        return (
            "to match a field that's equal to something, put a space before the '==' (as in '" + equality_match.group(1) + "= ==...')",
            start + equality_match.start(2),
            ("===", "= =="),
        )

    # (where 'n when' could just be missing a ',' anywhere else)
    when_match = re.search(r"[ \t](when|where)[ \t]+(?=[^\s,])", top_level_text(text)) if header == "case " else None
    if when_match:
        when = when_match.group(1)
        example = "case n if n > 0" + (" = <result>" if in_match_expr(original, endpoint) else ":")
        return ("use 'if' instead of '" + when + "' for a case's guard (as in '" + example + "')", start + when_match.start(1), (when, "if"))

    joined_match = find(joined_equality_re, 0) if has_guard or header == "match" else None
    if joined_match:
        is_start = joined_match.group(1) is not None
        value = joined_match.group(2) or joined_match.group(3) if is_start else joined_match.group(5) or joined_match.group(6)
        guard = "if s." + ("starts" if is_start else "ends") + "with(" + value + ")"
        return (
            "a '==' pattern can't be joined to others with '+' (to match a string that " + ("starts" if is_start else "ends") + " with the value of '" + value + "', use "
            + ("a guard, as in '" + (header or "case ") + "s " + guard + close if has_guard else "a condition, as in '" + guard + ":") + "')",
            start + joined_match.start(1 if is_start else 4),
        )

    names_match = find(brace_names_pattern_re, 0) if header is None or not brace_class_pattern_re.search(text) else None
    if not names_match and not re.search(r"(?<![\w.])for\b", text) and (header is not None or not plain_assign_eq_re.search(top_level_text(text))):
        message = brace_pattern_message(original, start, start + len(text))
        if message is not None and message[1] <= endpoint:
            return message

    # (an 'is' pattern can't have a 'not' in it)
    is_not_match = find(is_not_pattern_re, 1)
    if is_not_match:
        fixed = "not " + ("" if is_not_match.group(2) == "None" else "is ") + is_not_match.group(2)
        return ("a pattern uses 'not' instead of 'is not' (as in '" + fixed + "')", start + is_not_match.start(1), (is_not_match.group(1), fixed))
    # (which can have an expression, comprehension, or guard in it, if this isn't really a case or function)
    if expression_in_pattern_re.search(text) or re.search(r"(?<![\w.])(?:if|for)\b", text):
        return None
    rest_match = find(rest_pattern_re, 1)
    #  (but not in a type, as in 'Tuple[int, ...]')
    rest_open = unclosed_bracket(text, rest_match.start(1)) if rest_match else None
    if rest_match and not (rest_open is not None and text[rest_open] == "[" and re.search(r"[\w)\]]\Z", text[:rest_open], re.U)):
        rest = rest_match.group(1)
        is_param = close and rest == stripped
        name = rest_match.group(2) or ("args" if is_param else "_")
        return (
            "use '*" + name + "' instead of '" + rest + "' " + ("for" if is_param else "to match") + " any number of " + ("arguments" if is_param else "items"),
            start + rest_match.start(1),
            (rest, "*" + name),
        )
    concat_index = text.find("++")
    if concat_index != -1 and not re.match(r"operator\b", stripped) and start + concat_index <= endpoint:
        return ("use '+' instead of '++' in a pattern (as in '[first] + rest')", start + concat_index, ("++", "+"))
    if names_match:
        names = [name.strip() for name in names_match.group(1).split(",") if name.strip() != "_"]
        return (
            "a set pattern can only have constants in it" + (" (to match a dict, use '{" + ", ".join('"' + name + '": ' + name for name in names) + "}')" if names else ""),
            start + names_match.start(),
        )
    if header is None:
        # (where a dotted name could be meant as something to assign to)
        dotted_match = find(dotted_item_pattern_re, 1) if not plain_assign_eq_re.search(top_level_text(text)) else None
        if dotted_match:
            name = dotted_match.group(1)
            return (
                "an attribute in the pattern of a destructuring assignment needs '==' to check for its value (as in '==" + name + "')",
                start + dotted_match.start(1),
                (name, "==" + name),
            )
        return None
    args_match = unparenthesized_class_pattern_re.match(stripped.strip("() \t")) if header == "case " or not has_guard else None
    if args_match and is_class_name(args_match.group(1)) and not any(word in hard_keywords + pattern_soft_keywords for word in args_match.group(0).split()):
        cls, names = args_match.group(1), args_match.group(2).split()
        if len(names) == 1:
            message, fixed = typed_pattern_message(cls, names[0])
        else:
            fixed = cls + "(" + ", ".join(names) + ")"
            message = "a class pattern's arguments go in parentheses (as in '" + fixed + "')"
        return (message, start + text.index(cls), (args_match.group(0), fixed))
    # (an optional parameter in TypeScript, where the parser stops at the ':' of its type)
    optional_match = re.match(r"([^\W\d]\w*)\?\Z", stripped, re.U)
    if optional_match and "def " in header:
        return ("a parameter that can be left out needs a default value (as in '" + optional_match.group(1) + ": int? = None')", start + text.index("?"))

    range_match = find(range_pattern_re, 0)
    if range_match:
        return range_pattern_message(range_match, header) + (start + range_match.start(),)
    comparison_match = find(comparison_re, 0)
    #  (where '==n' is itself a pattern)
    if comparison_match and comparison_match.group(0) == "==" and not re.search(r"(?<!\w)(?!(?:and|or)\b)\w+[ \t\x0c]*\Z|[)\]}" + unwrapper + r"][ \t\x0c]*\Z", text[:comparison_match.start()], re.U):
        return None
    #  (and 'x ==n' is more likely missing a ',')
    if comparison_match and comparison_match.group(0) == "==" and re.search(r"\s\Z", text[:comparison_match.start()]) and re.match(r"\S", text[comparison_match.end():]):
        return None
    if comparison_match and not has_guard:
        return ("a pattern can't have a comparison in it (use an 'if' in the block of the '" + header + "' instead)", start + comparison_match.start())
    if comparison_match and (header == "case " or not comparison_match.group(0).endswith("in")):
        op = " ".join(comparison_match.group(0).split())
        op_loc = start + comparison_match.start()
        #  (a '==' for the '=' before a match expression case's result or a parameter's default)
        if op == "==" and header == "case " and in_match_expr(original, endpoint) and case_equals_index(code_line_at(original, endpoint)[1]) is None:
            return ("use '=' instead of '==' after a case's pattern in a match expression ('case <pattern> = <result>')", op_loc, ("==", "="))
        if op == "==" and header == "case " and text.lstrip(" \t").startswith("(") and in_case_def(original, endpoint):
            return ("use '=' instead of '==' after a 'case def' case's patterns ('case(<patterns>) = <result>')", op_loc, ("==", "="))
        if op == "==" and close and unclosed_bracket(text, comparison_match.start()) is None:
            return (
                "use '=' instead of '==' for a parameter's default value (or, to check a parameter, use a guard, as in '" + header + "n if n == 0)')",
                op_loc,
                ("==", "="),
            )
        field_match = re.search(r"(?<![\w.])([^\W\d][\w.]*)\((?:[^()]*,)?[ \t\x0c]*([^\W\d]\w*)[ \t]*\Z", text[:comparison_match.start()], re.U)
        if op == "==" and field_match and field_match.group(1) not in hard_keywords:
            #  (where a '=' followed by a name would match anything instead of checking for equality)
            value_name = re.match(r"[ \t]*(?!(?:None|True|False)\b)([^\W\d]\w*)(?![\w.(\[" + strwrapper + r"])", text[comparison_match.end():], re.U)
            if value_name:
                return (
                    "to check that a field is equal to a variable, use '= ==' instead of '==' (as in '"
                    + field_match.group(1) + "(" + field_match.group(2) + "= ==" + value_name.group(1) + ")')",
                    op_loc,
                    ("==", "= =="),
                )
            return ("use '=' instead of '==' to match a field by name (as in '" + field_match.group(1) + "(" + field_match.group(2) + "=1)')", op_loc, ("==", "="))
        name_before = re.search(r"(?:\A|[^\w.])([^\W\d]\w*)[ \t]*\Z", text[:comparison_match.start()], re.U)
        value_after = re.match(r"[ \t]*(-?[\w.]+)[ \t)\],]*\Z", text[comparison_match.end():], re.U)
        name = name_before.group(1) if name_before else "n"
        guard = " if " + name + " " + op + " " + (value_after.group(1) if value_after else "...")
        whole = not text[:name_before.start(1) if name_before else comparison_match.start()].strip("( \t\x0c")
        #  (inside of a bigger pattern, a guard for the whole pattern has nothing to use for what isn't given a name, and doesn't
        #   change where a search pattern, as in '[*_, n > 5, *_]', finds its match)
        in_bracket = unclosed_bracket(text, comparison_match.start()) is not None
        item_value = re.match(r"[ \t]*(-?[\w.]+)[ \t]*(?=([,|)\]}])|\Z)", text[comparison_match.end():], re.U)
        if op == "!=":
            value = item_value.group(1) if item_value else "0"
            is_const = value in ("None", "True", "False") or re.match(r"-?\d|\w+\.", value, re.U)
            return (
                "a pattern uses 'not' instead of '!=' (as in 'not " + ("" if is_const else "==") + value + (" as " + name if name_before else "") + "')",
                op_loc,
            )
        if in_bracket and (not whole or item_value and item_value.group(2) == ","):
            check = "`. " + op + " " + (item_value.group(1) if item_value else "...") + "`"
            return (
                "a pattern can't have a comparison in it (use an infix check, as in '" + (name + " " if name_before else "") + check + "')",
                op_loc,
            )
        return (
            "a pattern can't have a comparison in it (use a guard, as in '" + header + (name if whole else "<pattern>") + guard + close + "')",
            op_loc,
        )
    not_match = find(negated_pattern_re, 0)
    if not_match and not_match.group(1):
        return exclamation_pattern_message(text[not_match.start(1):], start + not_match.start(1))
    if not_match:
        op = not_match.group(2)
        return (
            "a 'not' in a pattern can't come right after a '" + op + "'"
            + (" (use 'or' instead, as in 'None or not int()')" if op == "|" else ""),
            start + not_match.start(2),
        )

    message = cons_pattern_message(stripped.strip("()[]"))
    if message is not None:
        return (message, start + len(text) - len(text.lstrip(" \t\x0c([")))
    for annotated_match in annotated_pattern_re.finditer(text):
        name, colon_loc = annotated_match.group(1), start + annotated_match.start(2)
        bracket_index = unclosed_bracket(text, annotated_match.start(2))
        if colon_loc > endpoint or bracket_index is None or text[bracket_index] == "{":
            continue
        annotation = text[annotated_match.end():expression_end(text, annotated_match.end())]
        class_match = re.search(r"(?<![\w.])([^\W\d][\w.]*)\Z", text[:bracket_index], re.U)
        is_name = re.match(r"[^\W\d][\w.]*\Z", annotation, re.U)
        if class_match and not re.match(r"[^\W\d][\w.]*\[", annotation, re.U) and not (is_name and is_class_name(annotation)):
            return ("use '=' instead of ':' to match a field by name (as in '" + class_match.group(1) + "(" + name + "=1)')", colon_loc)
        message, instance_pattern = annotated_pattern_message(name, annotation if is_name else None)
        return (message, colon_loc, None if instance_pattern is None else (text[annotated_match.start(1):annotated_match.end()] + annotation, instance_pattern))

    # (some math, where '==(x + 1)' could be meant)
    math_match = find(math_pattern_re, 2)
    if math_match and (math_match.group(2) != "+" or re.match(r"\d", math_match.group(1)) or re.match(r"\d", math_match.group(3))):
        math = text[math_match.start(1):math_match.end(3)]
        # (with a space after the '=' before it, as in 'Point(x=y + 1)', since '===' would be something else)
        eq = "=" if text[:math_match.start(1)].endswith("=") else ""
        return (
            "a pattern can't do math (to check for equality with the value of an expression, use '==(" + math + ")')",
            start + math_match.start(1),
            (eq + math, eq + (" " if eq else "") + "==(" + math + ")"),
        )

    # (the end of a pattern with its block in '{...}' after it, as in 'case 1 {')
    if header == "case " and original.startswith("{", endpoint) and text[:endpoint - start].strip():
        close_index = closing_bracket(text, endpoint - start + 1, len(text))
        if close_index is not None and not text[close_index + 1:].strip() and start + len(text) == line_bounds(original, endpoint)[1]:
            return (brace_block_message, endpoint)
    brace_match = find(brace_class_pattern_re, 1)
    if brace_match:
        name = brace_match.group(1)
        return (
            "a class pattern's arguments go in parentheses (as in '" + name + "(x, y)', or '" + name + "(x=1)' to match a field by name)",
            start + brace_match.start(2),
        )
    return None


# a 'case def' or 'addpattern def' somewhere that only an expression can go
def_in_expr_re = lazy_regex(r"(?:(?:\A|.*?(?<![\w.])return)[ \t]*|.*?[=(\[{,|>$][ \t\x0c]*)(?<![\w.])((case|addpattern)[ \t]+def)\b", re.U)


def def_in_expr_message(original, endpoint):
    """Get (message, where it points) for a 'case def' or 'addpattern def' in an expression, as in 'f(case def:' followed by its
    cases or 'xs |> map$(addpattern def (0) => 1)', or None."""
    code_start, code = code_line_at(original, endpoint)
    found = def_in_expr_re.match(code)
    if not found or endpoint < code_start + found.start(1) or found.start(1) == 0 and unclosed_bracket(original, code_start) is None:
        return None
    if found.group(2) == "case":
        message = (
            "a 'case def' can't go in an expression (define it before the expression and use its name, or, for a function without"
            + " a name, combine functions with one case each, as in 'addpattern((def (0) => 1), (def (n) => n * 2))')"
        )
    else:
        message = "an 'addpattern def' can't go in an expression (use the 'addpattern' built-in, as in 'addpattern(f, (def (0) => 1))')"
    return (message, code_start + found.start(1))


# a statement lambda that starts a line, and ends it with its arrow
lambda_header_re = lazy_regex(r"((?:(?:async|copyclosure|recursive|match)[ \t]+)*def[ \t]*\(.*\S[ \t]*)=>[ \t\x0c]*\Z")

# what comes before a value on its line, as in 'x = ', 'def f(x) = ', or 'return ', and in a statement lambda or not, 'f = x => '
value_prefix = r"(.*?(?<![=!<>:+\-*/%@&|^~.?])=(?![=>])[ \t]*|return[ \t]+|.*=>[ \t]*)"
# how other languages write matches, with what's being matched (after a value_prefix, as group 1) as group 2
foreign_matches = (
    lazy_regex(value_prefix + r"?(?:case|match|switch)[ \t]+(.+?)[ \t]+(?:of|with|do)[ \t]*[:{]?\Z", re.U),
    #  (with its cases on the same line, as in 'y = case x of 1 -> 2')
    lazy_regex(value_prefix + r"(?:case|match|switch)[ \t]+((?:(?!->|=>)[^:=])+?)[ \t]+(?:of|with|do)\b(?=[ \t]+[|{\w(\[].*(?:->|=>))", re.U),
    lazy_regex(r"()case[ \t]+((?:(?!->|=>)[^:=])+?)[ \t]+of\b(?=[ \t]+[|{\w(\[])", re.U),
    lazy_regex(value_prefix + r"?((?:[\w.]|\([^()]*\)|\[[^\[\]]*\])+)[ \t]+match[ \t]*(?:\{|:(?:\x0c|\Z))", re.U),
    #  (only after a value_prefix, since 'switch x:' has its own message, and the others are valid without one)
    lazy_regex(value_prefix + r"(?:case|switch|when)[ \t]+(.+?)[ \t]*(?::\Z|\{(?:\x0c|\Z))", re.U),
    lazy_regex(value_prefix + r"match[ \t]+(.+?)[ \t]*\{(?:\x0c|\Z|(?=[^{}]*=>))", re.U),
)


# a match of one pattern with a 'with' rather than an 'in'
match_with_pattern_re = lazy_regex(r"match[ \t]+(?!(?:async[ \t]+)?with\b)[^=:]*?[^=:\s][ \t]+(with)[ \t]+[^\s:=][^:=]*:\Z")


def foreign_match_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for a match written as in another language, like Haskell's 'case x of',
    OCaml's 'match x with', Scala's 'x match {', or 'y = switch x:', on the line containing endpoint (or, for one that isn't
    in an assignment or a 'return', on the line before it), or None."""
    candidates = [endpoint] + [prev_start for prev_start, _ in list(previous_lines(original, endpoint))[:1]]
    for i, loc in enumerate(candidates):
        if i == 0:
            message = def_in_expr_message(original, loc)
            if message is not None:
                return message
        code_start, code = code_line_at(original, loc)
        #  (one pattern, as in 'match x with [a, b]:')
        with_match = match_with_pattern_re.match(top_level_text(code)) if i == 0 else None
        if with_match and endpoint <= code_start + with_match.end():
            return ("to match one pattern, use 'match <pattern> in <value>:' instead of 'match <value> with <pattern>:'", code_start + with_match.start(1))
        lambda_match = lambda_header_re.match(code)
        if lambda_match and endpoint >= code_start + lambda_match.end(1) and unclosed_bracket(original, code_start) is None:
            return (
                "a lambda's body can't be an indented block (put it on the same line as its '=>', or give the function a name to use a block, as in 'def f(...):')",
                code_start + lambda_match.end(1),
            )
        for match_re in foreign_matches:
            found = match_re.match(code)
            if not found or i > 0 and found.group(1) or endpoint < code_start + found.end(1):
                continue
            is_value = bool(found.group(1))
            loc = code_start + (found.end(1) if is_value else 0)
            old = code[loc - code_start:found.end()].rstrip("\x0c")
            value = found.group(2)
            shown = " ... ".join(word for word in (old[:found.start(2) - loc + code_start].strip(), old[found.end(2) - loc + code_start:].strip()) if word)
            shown = "... " + shown if old.startswith(value) else shown
            has_unquotable = any(c in value for c in unquotable_chars)
            return (
                "use 'match " + ("<value>" if has_unquotable else value) + ":' with indented "
                + ("'case <pattern> = <result>' lines" if is_value else "'case <pattern>:' blocks") + " instead of '" + shown + "'",
                loc,
                None if has_unquotable or "{" in old or found.end() < len(code) else (old, "match " + value + ":"),
            )
    return None


# words that other languages start definitions with, with what to use instead
foreign_definition_words = {
    "struct": "data", "record": "data", "dataclass": "data", "data class": "data", "case class": "data",
    "enum": "union", "enum class": "union",
    "trait": "class", "interface": "class", "abstract class": "class",
}
def_modifiers = ("async", "match", "addpattern", "copyclosure", "recursive", "yield", "case")
# the start of a function definition, up to its def
def_start_re = lazy_regex(r"\s*(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def\b")
foreign_definition_re = lazy_regex(
    r"(" + "|".join(sorted((word.replace(" ", r"[ \t]+") for word in foreign_definition_words), key=len, reverse=True))
    + r")[ \t]+([A-Z]\w*)[ \t]*(?=[(\[{:=<]|\Z)",
    re.U,
)
misplaced_modifier_re = lazy_regex(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*(def[ \t]+(" + "|".join(def_modifiers) + r"))[ \t]+((?:final[ \t]+(?=[^\W\d]))?[^\W\d]\w*)", re.U)
# a function or a pattern after a 'let', as in OCaml's 'let f x = x + 1' or Rust's 'let Some(x) = y'
let_def_re = lazy_regex(
    r"(let|const|var|val)(?:[ \t]+rec\b)?[ \t]+(?:([^\W\d]\w*)(?:[ \t]*(\((?:[^()]|\([^()]*\))*\))|((?:[ \t]+[^\W\d]\w*)+))|\{[^{}]*\})[ \t]*=(?![=>])",
    re.U,
)
# (after any decorator on the same line)
words_before_def_re = lazy_regex(r"(@[ \t]*[^\s@].*?|[^\W\d]\w*(?:[ \t]+[^\W\d]\w*)*)[ \t]+(def|class|data|union)[ \t]+[^\W\d]", re.U)
unparenthesized_params_re = lazy_regex(
    r"((?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+[^\W\d]\w*)((?:[ \t]+[^\W\d]\w*)+)[ \t]*(?:=(?![=>])|:(?!=)|->)",
    re.U,
)
curried_params_re = lazy_regex(
    r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+([^\W\d]\w*)[ \t]*(\((?:[^()]|\([^()]*\))*\))[ \t]*\([ \t]*(?!as\b)\*{0,2}[^\W\d]\w*(?:[^\w()](?:[^()]|\([^()]*\))*)?\)[ \t]*(?:=(?![=>])|:|->)",
    re.U,
)
# type parameters in '<...>', as in 'def f<T>(x: T)', and types with their arguments in it, as in 'x: List<int> = []'
angle_type_params_re = lazy_regex(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*(?:def|class|data|union|type)[ \t]+([^\W\d]\w*)[ \t]*(<([^<>()]*)>)(?=[ \t]*(?:[(:=]|\Z))", re.U)
angle_type_args_re = lazy_regex(r"(?::|->|[<\[(,|])[ \t]*([^\W\d][\w.]*)<([\w., \t\[\]<>|]*)>[ \t\x0c]*(?=[)\],|:]|=(?!=)|\Z)", re.U)
# a class's or data type's (or union's) base classes, written as in other languages
foreign_bases_re = lazy_regex(
    r"(class|(?:match[ \t]+)?data|union)[ \t]+([^\W\d]\w*(?:\[[^\[\]]*\])?)[ \t]*(\((?:[^()]|\([^()]*\))*\))?[ \t]*(?:(extends|implements|inherits|from|with|<:?)[ \t]*(?=[^\W\d])|(?=\([^()]))",
    re.U,
)
# a type with several variants written as in other languages, as in 'type Shape = Circle(r: float) | Square(s: float)',
#  'data Maybe a = Just a | Nothing', or 'union Shape(Circle, Square)', up to its '=', '(', or '{'
foreign_union_re = lazy_regex(r"(type|union|enum|data)[ \t]+([^\W\d]\w*)(?:[ \t]*\[[^\[\]]*\])?(?:(?:[ \t]+[^\W\d]\w*)*[ \t]*=(?!=)|[ \t]*[({])", re.U)
foreign_variant_re = lazy_regex(r"\|?[ \t]*(?:data[ \t]+[^\W\d]|[A-Z]\w*[ \t]*\()", re.U)


def variants_message(name, instead):
    """Get the message for a definition of the type name with several variants as in another language, like instead."""
    return (
        "for a data type with several variants, use 'union " + name + ":' with a 'data Variant(fields)' line for each one, instead of "
        + instead
    )


# a definition with the type of what it returns before its name, as in 'int f(x) = x'
return_type_first_re = lazy_regex(
    r"(" + "|".join(builtin_type_names + tuple(c_declaration_types) + ("void",)) + r"|[A-Z]\w*)(?:\[[^\[\]]*\])?[ \t]+([^\W\d]\w*)[ \t]*\([^()]*\)[ \t]*(?:=(?![=>])|\{|:(?!=))", re.U,
)
# a definition with an expression after its '->', as in 'def f(x) -> x + 1'
arrow_def_re = lazy_regex(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+[^\W\d]\w*[ \t]*(\((?:[^()]|\([^()]*\))*\))[ \t]*(->)(?![ \t]*(?:" + "|".join(builtin_type_names) + r"|[A-Z]\w*)\b)[ \t]*([^=:\n]+)\Z", re.U)
# Haskell's guards, as in 'f x | x > 0 = 1'
haskell_guard_re = lazy_regex(r"(?:def[ \t]+)?([^\W\d]\w*)(?:(?:[ \t]+\w+)+|[ \t]*\([^()]*\))[ \t]*(\|)(?![|>*?=])[^=|]*?(?:[<>=!]=[^=|]*?)*[ \t]=(?![=>])", re.U)
# a backtick, up to the next one, with something other than the name of a function (or a call that gives one) between them
#  (or an operator, or an operator section that something is wrong with)
backtick_string_re = lazy_regex(r"`(?![ \t]*(?:[^\W\d][\w.]*(?:\$?[(\[][^`\n]*[)\]])?[ \t]*`|\(|`|\.[ \t]|[-+*/%@&|^~<>=!]))(?![^`\n]*[ \t]\.[ \t]*`)[^`\n]+`", re.U)
# a binary operator in backticks, with what's before it and what's after it, as in '`>`', '`> 2`', or '`. > 2 and . < 6`'
backtick_operator_re = lazy_regex(r"`[ \t]*(\.?)[ \t]*(\|\*{0,2}>|\*\*|//|<<|>>|[<>=!]=|(?:not[ \t]+)?in(?!\w)|is(?:[ \t]+not)?(?!\w)|(?:and|or)(?!\w)|[-+*/%@&|^<>])[ \t]*([^`\n]*?)[ \t]*`", re.U)
# a value with a type after it, as in Rust's 'x as int', where only a type can go after an 'as'
as_type_re = lazy_regex(r"((?<![\w.])[^\W\d][\w.]*|[)\]])[ \t]+(as[!?]?)[ \t]+([^\W\d][\w.]*)", re.U)
# the arguments of a function in Elixir's '&(&1 + 1)' and Swift's '{ $0 + 1 }'
numbered_arg_re = lazy_regex(r"(?:(?<![\w)\]}&" + unwrapper + r" \t])|(?<![\w)\]}&" + unwrapper + r"])[ \t])([&$]\d+)(?![\w.])", re.U)


def foreign_code_message(original, endpoint):
    """Get (message, whether it's about the line or where it points[, suggestion]) for a line written as in another language
    that would otherwise look like something else, as in 'x = `hello ${name}`', 'y = x as int', 'f x | x > 0 = 1', or
    'def f(x) -> x + 1', or None."""
    code_start, code = code_line_at(original, endpoint)
    stopped_at = endpoint - code_start
    stripped_before, stripped_after = original[:endpoint].rstrip(" \t\x0c"), original[endpoint:].lstrip(" \t\x0c")
    after_loc = len(original) - len(stripped_after)
    open_index = unclosed_bracket(original, endpoint)

    # operators in backticks
    backtick_ops = [
        found for found in backtick_operator_re.finditer(code)
        if found.start() <= stopped_at <= found.end() and not code.count("`", 0, found.start()) % 2
    ]
    if backtick_ops:
        found = backtick_ops[0]
        dot, op, operand = found.groups()
        op = " ".join(op.split())
        if operand and not dot and not re.search(r"[<>]", operand):  # (HTML)
            fixed = "`. " + op + " " + operand + "`"
            return ("an operator section needs a '.' for its argument (as in '" + fixed + "')", code_start + found.start(), (found.group(0), fixed))
        if dot and re.search(r"(?:^|[ \t(])\.(?=[ \t]|[<>=!])", operand):
            return ("an operator section can only use its argument once (use a function, as in '`x => x " + op + " " + re.sub(r"(^|[ \t(])\.(?=[ \t]|[<>=!])", r"\1x", operand) + "`')", code_start + found.start())

    # strings
    found = backtick_string_re.search(code) if code.count("`") >= 2 else None
    if found and found.start() <= stopped_at <= found.end() and not code.count("`", 0, found.start()) % 2:
        return ("strings go in quotes, while '`'s call a function (to put a value in a string, use an f-string, as in 'f\"hello {name}\"')", code_start + found.start())
    if stripped_before.endswith(".") and re.search(unwrapper + r"[ \t]+\.\Z", stripped_before) and stripped_after.startswith(strwrapper):
        return ("use '+' instead of '.' to join strings", len(stripped_before) - 1, (".", "+"))

    # definitions
    found = re.match(r"(type[ \t]+[^\W\d]\w*)[ \t]*\(([^\W\d]\w*(?:[ \t]*,[ \t]*[^\W\d]\w*)*)\)[ \t]*=(?![=>])", code, re.U)
    if found and stopped_at <= found.end():
        new = found.group(1) + "[" + found.group(2) + "]"
        return ("type parameters go in '[...]' (as in '" + new + " = ...')", code_start + found.end(1), (code[:found.end(2) + 1], new))
    found = return_type_first_re.match(code)
    if found and stopped_at <= found.end():
        type_name, name = found.groups()
        type_name = c_declaration_types.get(type_name, "None" if type_name == "void" else type_name)
        return ("functions are defined with 'def', with the type of what they return after their parameters (as in 'def " + name + "(...) -> " + (type_name or "int") + ":')", code_start)
    found = arrow_def_re.match(code)
    if found and stopped_at >= found.end(2):
        params = set(re.findall(r"[(,][ \t\x0c]*\*{0,2}([^\W\d]\w*)", found.group(1), re.U))
        if params & set(re.findall(r"(?<![\w.])[^\W\d]\w*", found.group(3), re.U)):
            return ("use '=' instead of '->' before what a function returns (while '->' goes before its type)", code_start + found.start(2), ("->", "="))
    found = haskell_guard_re.match(code)
    if found and found.start(2) <= stopped_at <= found.end() and found.group(1) not in hard_keywords + reserved_vars:
        return (
            "for a function with guards, use 'case def " + found.group(1) + ":', followed by an indented block with a line like 'case(x if x > 0) = 1' for each one",
            code_start + found.start(2),
        )
    found = re.match(r"(?:match[ \t]+)?data[ \t]+[^\W\d]\w*[ \t]*\([^()]*\)[ \t]*(=)(?![=>])", code, re.U)
    if found and stopped_at <= found.end():
        return ("the methods of a data type go in an indented block after a ':', rather than an '='", code_start + found.start(1))
    found = re.match(r"case[ \t]+def[ \t]+([^\W\d]\w*)[ \t]*=(?![=>])[ \t]*\S", code, re.U)
    if found and stopped_at <= found.end():
        return ("the cases of a 'case def' go in an indented block after 'case def " + found.group(1) + ":', each on its own line", code_start + code.index("="))
    found = re.match(r"impl\b[ \t]*(?:.*[ \t]for[ \t]+)?([^\W\d]\w*)[ \t]*[:{]", code, re.U)
    if found:
        return ("there's no 'impl', since methods go in the block of the class or data type that they're for (as in 'class " + found.group(1) + ":' or 'data " + found.group(1) + "(...):')", code_start)
    found = re.match(r"infix[lr]?(?:[ \t]+\d+)?[ \t]+([^\w\s]+)\Z", code, re.U)
    if found and not any(c in found.group(1) for c in unquotable_chars):
        return (
            "use 'operator' to declare a custom operator (as in 'operator " + found.group(1).strip("`") + "'), which always has the same precedence as '`f`'",
            code_start,
            (code, "operator " + found.group(1)) if "`" not in found.group(1) else None,
        )

    # variables
    found = re.match(r"(?:let|var|val|const)[ \t]+mut[ \t]+([^\W\d]\w*)[ \t]*(?::[^=\n]*)?=(?!=)", code, re.U)
    if found:
        name = found.group(1)
        return ("use '" + name + " = ...' instead of 'let mut " + name + " = ...' (variables don't need declaring)", code_start, (code[:found.end(1)], name))
    if (
        stripped_after.startswith(":=") and open_index is None
        and re.match(r"(?!(?:" + "|".join(hard_keywords) + r")\b)[\w.,*()\[\] \t]+\Z", code[:stopped_at], re.U)
        and block_keyword_of(code) is None
    ):
        return ("use '=' to assign a variable (':=' is for assigning inside an expression)", after_loc, (":=", "="))
    found = re.match(r"[^\W\d]\w*[ \t]*:(?!=)[^=:]*?,[ \t]*[^\W\d]\w*[ \t]*(?::(?!=)|=(?![=>]))", code, re.U)
    if found and stripped_after.startswith(",") and open_index is None and block_keyword_of(code) is None:
        return ("a type annotation can only be on one variable at a time (put each one on its own line)", after_loc)

    found = re.match(r"operator[ \t]+([^\s\w=;][^\s=;]*|[^\W\d]\w*)[ \t]+(?=[^\W\d]\w*\Z|[^\s\w=;,.()\[\]{}#]+\Z)", code, re.U)
    if found and stopped_at >= len("operator") and found.group(1) not in hard_keywords:
        return ("'operator' declares just one operator (put each one on a line of its own)", code_start + found.end())
    found = re.match(r"operator[ \t]+([^\s\w=;][^\s=;]*)[ \t]+=(?!=)", code)
    if found:
        op = found.group(1)
        return ("'operator " + op + "' only declares the operator (define it on the next line, as in '(" + op + ") = f')", code_start + found.end() - 1)

    # imports
    found = re.match(r"(?:import[ \t]*\{([^{}]*)\}[ \t]*from\b[ \t]*" + strwrapper + r"|from[ \t]+([\w.]+)[ \t]+import[ \t]*\{([^{}]*)\})", code, re.U)
    if found:
        names = (found.group(1) or found.group(3) or "").strip()
        if not names or any(c in names for c in unquotable_chars):
            names = "..."
        return ("the names that an import imports don't go in '{...}' (use 'from " + (found.group(2) or "<module>") + " import " + names + "')", code_start)

    found = re.match(r"from[ \t]+([\w.]+)[ \t]+import[ \t]*\[([\w., \t]*)\]", code, re.U)
    if found:
        return ("the names that an import imports don't go in '[...]' (use 'from " + found.group(1) + " import " + (found.group(2).strip() or "...") + "')", code_start + code.index("["))
    found = re.match(r"from\b[^\n]*[^\w.]import[ \t]*\(?[ \t]*(?:\*[ \t]*(,)|[^*\n]*,[ \t]*(\*)(?![*\w]))", code, re.U)
    if found:
        return ("'import *' can't import anything else with it, since it already imports everything", code_start + max(found.start(1), found.start(2)))
    found = re.match(r"(?:import|from[ \t]+([\w.]+))[ \t]+(lazy)[ \t]+(?!as\b)(import[ \t]+)?[^\W\d]", code, re.U)
    if found and bool(found.group(1)) == bool(found.group(3)):
        return ("'lazy' goes at the start of an import (as in 'lazy " + ("from " + found.group(1) + " import ..." if found.group(1) else "import json") + "')", code_start + found.start(2))

    # expressions
    found = numbered_arg_re.search(code)
    if found and stopped_at <= found.end():
        return ("a function's arguments don't have numbers like '" + found.group(1) + "' (use a lambda, as in 'x => x + 1')", code_start + found.start(1))
    amp_loc = after_loc if stripped_after.startswith("&") else endpoint - 1 if original[endpoint - 1:endpoint] == "&" else None
    if amp_loc is not None and re.search(r"(?:[(\[{,]|(?<![=!<>])=|[|]\*{0,2}>)[ \t\x0c]*\Z", original[:amp_loc]):
        found = re.match(r"&(?:mut[ \t]+)?([^\W\d][\w.]*)", original[amp_loc:], re.U)
        if found:
            return ("to pass something on, just use its name (as in '" + found.group(1) + "'), without a '&'", amp_loc, (found.group(0), found.group(1)))
    message = matches_pattern_kwd_message(original, endpoint)
    if message is not None:
        return message
    top_code = top_level_text(code)
    for found in as_type_re.finditer(code):
        if (
            abs(stopped_at - found.start(2)) <= 1 or open_index is None and stopped_at >= found.end()
        ) and not re.match(r"(?:.*[^\w.])?(?:import|with|except|case|match|for)\b", code[:found.start(2)], re.U) and not (
            # (nor in a pattern on the left-hand side of an assignment, as in 'data A(x) as B(y) = z')
            (top_code[found.start(2)] == "a" or re.match(r"[ \t]*[(\[{]", code[found.end():]))
            and plain_assign_eq_re.search(top_code, found.end())
        ):
            value, _, type_name = found.groups()
            can_quote = value not in ")]"
            if type_name not in builtin_type_names:
                return ("'as' can't say what type something is (use 'typing.cast(" + type_name + ", " + (value if can_quote else "...") + ")' instead)", code_start + found.start(2))
            call = type_name + "(" + (value if can_quote else "...") + ")"
            return ("'as' can't convert something to another type (use '" + call + "' instead)", code_start + found.start(2), (found.group(0), call) if can_quote else None)
    return None


# a function with its return type after a ':', as in 'def f(x: int): int[] = [x]', for types that can't be assigned to
colon_def_re = r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*(def[ \t]+[^\W\d][\w.]*)[ \t]*(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\][ \t]*)?\((?:[^()]|\([^()]*\))*\)([ \t]*:[ \t]*)"
colon_return_type_re = lazy_regex(
    colon_def_re
    + r"((?:[^\W\d][\w.]*(?:\[(?:[^\[\]=\n]|\[[^\[\]=\n]*\])*\])?(?=[$\[?])|\([^()=\n]*;[^()=\n]*\))(?:\$?\[\]|\?)*)[ \t]*=(?![=>])",
    re.U,
)
colon_return_type_block_re = lazy_regex(
    colon_def_re + r"((?!(?:" + "|".join(hard_keywords) + r")\b)[^\W\d][\w.]*(?:\[(?:[^\[\]=\n]|\[[^\[\]=\n]*\])*\])?)[ \t]*:[ \t]*(?=(?:" + "|".join(simple_statement_keywords) + r")\b)",
    re.U,
)
# a name for what the pattern after it matches, as in Haskell's 'xs@(x:_)' and Rust's 'n @ 1'
as_pattern_re = lazy_regex(r"(?<![\w.])([^\W\dA-Z]\w*)[ \t]*(@)[ \t]*(?=[\w(\[{'\"" + strwrapper + r"])", re.U)
# Rust's macros, and what to do instead
macro_re = lazy_regex(r"(?<![\w.])([^\W\d]\w*)!(?=[(\[{])", re.U)
macro_advice = {
    "format": "to put values in a string, use an f-string, as in 'f\"{x}\"'",
    "vec": "for a list, use '[...]'",
    "panic": "to raise an error, use 'raise ValueError(...)'",
    "todo": "to raise an error, use 'raise NotImplementedError(...)'",
    "unimplemented": "to raise an error, use 'raise NotImplementedError(...)'",
    "unreachable": "to raise an error, use 'raise AssertionError(...)'",
    "assert": "use an 'assert' statement, as in 'assert x > 0'",
    "assert_eq": "use an 'assert' statement, as in 'assert x == y'",
    "assert_ne": "use an 'assert' statement, as in 'assert x != y'",
}
# Scala's 'for (x <- xs) yield x' and 'for { x <- xs } yield x' where an expression goes
for_yield_re = lazy_regex(r"(?:=(?![=>])|(?<![\w.])return\b)[ \t]*(for\b)", re.U)
# Elixir's atoms, and its maps and structs
atom_re = lazy_regex(r"(?:[=({,>]|(?<![\w)\]])\[|(?<![\w.])(?:return|then)\b)[ \t]*(:[^\W\d]\w*)(?=[ \t]*(?:[,)\]}]|=>|\|>|\Z)|[ \t]+(?:if|else)\b)", re.U)
percent_map_re = lazy_regex(r"(?:^|[=(\[{,>]|(?<![\w.])return\b)[ \t]*(%([^\W\d][\w.]*)?\{)", re.U)
# a function defined by the arguments that it's for, as in Haskell's 'fact 0 = 1'
haskell_case_re = lazy_regex(r"([^\W\d]\w*)((?:[ \t]+(?:\d+|[^\W\d]\w*|\[\]))*[ \t]+(?:\d+|\[\])(?:[ \t]+(?:\d+|[^\W\d]\w*|\[\]))*)[ \t]+=(?![=>])", re.U)


def foreign_return_type_message(original, loc):
    """Get (message, where it points, suggestion) for a function with its return type after a ':' on the line that loc is on, if
    it's of a kind that can't be assigned to, as in 'def f(x): int[] = [x]', or None."""
    code_start, code = code_line_at(original, loc)
    #  (or before a statement, as in 'def f(x): int: return x')
    block_match = colon_return_type_block_re.match(code)
    if block_match and block_match.start(2) <= loc - code_start:
        return (
            "use '->' instead of ':' before a function's return type (as in 'def f(...) -> int:')",
            code_start + block_match.start(2) + block_match.group(2).index(":"),
            (block_match.group(2) + block_match.group(3) + ":", " -> " + block_match.group(3) + ":"),
        )
    found = colon_return_type_re.match(code)
    if not found or not found.start(2) <= loc - code_start <= found.end():
        return None
    def_start, colon, return_type = found.groups()
    return (
        "to give the type of what a function returns, use '->' instead of ':'" + ("" if any(c in return_type for c in unquotable_chars) else ", as in '" + def_start + "(...) -> " + return_type + " = ...'"),
        code_start + found.start(2) + colon.index(":"),
        (colon + return_type, " -> " + return_type),
    )


def foreign_idiom_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for something that Coconut does another way than the language it's from, as
    in 'def f(x): int[] = [x]', 'let mutable x = 1', 'println!(x)', 'x = for (y <- ys) yield y', 'x = :atom', '%{a: 1}',
    'fact 0 = 1', 's"hello $name"', 'case n @ [x]', or 'type P = { x: int; y: int }', or None."""
    code_start, code = code_line_at(original, endpoint)
    stopped_at = endpoint - code_start

    not_names = hard_keywords + reserved_vars + ("do", "then")

    # definitions
    message = foreign_return_type_message(original, endpoint)
    if message is not None:
        return message
    found = re.match(r"def[ \t]+(?:\([^()]*\)|[^\W\d]\w*)[ \t]*(?:`\w+`|[" + re.escape(op_chars) + r"]{2,})[ \t]*(\[)[^\[\]]*\][ \t]*\(", code, re.U)
    if found and stopped_at <= found.end():
        return (
            "a function defined between its parameters can't have type parameters after its name (define it like any other function instead,"
            + " as in 'def (<+>)[T](x: T, y: T)' for an operator)",
            code_start + found.start(1),
        )
    found = re.match(r"let[ \t]+mutable[ \t]+([^\W\d]\w*)[ \t]*(?::[^=\n]*)?=(?!=)", code, re.U)
    if found:
        name = found.group(1)
        return ("use '" + name + " = ...' instead of 'let mutable " + name + " = ...' (variables don't need declaring)", code_start, (code[:found.end(1)], name))
    found = haskell_case_re.match(code)
    if found and stopped_at <= found.end() and not any(word in not_names for word in re.findall(r"[^\W\d]\w*", found.group(0), re.U)):
        name, args = found.groups()
        return (
            "functions are defined with 'def' (for one with several cases, use 'case def " + name + ":', followed by an indented block with a line like 'case("
            + ", ".join(args.split()) + ") = ...' for each one)",
            code_start,
        )
    if re.match(r"\|(?![|>*?=])[^|]*[^|=<>!:]=(?![=>])", code):
        header = enclosing_header(original, endpoint)
        def_match = re.match(r"def[ \t]+([^\W\d]\w*)", strip_line(header[1]), re.U) if header is not None else None
        if def_match:
            return (
                "for a function with guards, use 'case def " + def_match.group(1) + ":', followed by an indented block with a line like 'case(x if x > 0) = 1' for each one",
                code_start,
            )
    found = re.match(r"type[ \t]+([^\W\d]\w*)[ \t]*=[ \t]*\{[ \t]*([^\W\d]\w*)[ \t]*:[^{}:;\n]*;", code, re.U)
    if found and stopped_at <= found.end():
        return ("for a type with fields, use 'data " + found.group(1) + "(" + found.group(2) + ": <type>, ...)'", code_start)

    # patterns
    found = as_pattern_re.search(code, max(0, len(code[:stopped_at].rstrip(" \t@")) - 1))
    if not found:
        found = as_pattern_re.search(code)
    if found and found.start() <= stopped_at <= found.end() + 1 and found.group(1) not in not_names and in_pattern(original, code_start + found.start(1)):
        return ("to give a name to all of what a pattern matches, use 'as' after the pattern instead of '@' before it (as in '[x, *xs] as " + found.group(1) + "')", code_start + found.start(2))

    #  (Rust's '0..=9'; see foreign_pattern_message for the other ways to write a range)
    for found in range_pattern_re.finditer(code):
        if "=" in found.group(0) and found.start() <= stopped_at <= found.end() and in_pattern(original, code_start + found.start()):
            return range_pattern_message(found, "case(" if re.match(r"case[ \t]*\(", code) else "case ") + (code_start + found.start(),)

    # expressions
    for found in macro_re.finditer(code):
        if found.start() <= stopped_at <= found.end() + 1:
            name, loc = found.group(1), code_start + found.end() - 1
            if name in ("print", "println", "eprint", "eprintln"):
                return ("to print, use 'print(...)'", loc, (name + "!", "print"))
            return (
                "a '!' can't come after a value (" + (macro_advice.get(name) or "leave off the '!', since there are no macros") + ")",
                loc,
            )
    for found in for_yield_re.finditer(code):
        # (not in a comprehension with something missing before it)
        if stopped_at <= found.end(1) and unclosed_bracket(code, found.start(1)) is None:
            return ("'for' can't start an expression (use a comprehension, as in '[f(x) for x in xs]')", code_start + found.start(1))
    for found in atom_re.finditer(code):
        # (but not what's after the ':' in e.g. 'if x:', 'x[1, :n]', or 'lambda:x')
        open_index = unclosed_bracket(code, found.start(1))
        if (
            found.start(1) - 1 <= stopped_at <= found.start(1) + 1
            and found.group(1)[1:] not in not_names
            and not re.match(r"(?:from|import)\b", code)
            and not (open_index is not None and is_param_list(code, open_index))
            and (open_index is None or code[open_index] != "[" or not re.search(r"[\w)\]}$][ \t]*\Z", code[:open_index], re.U))
        ):
            return ("there are no atoms like '" + found.group(1) + "' (use a string, a member of an 'enum.Enum', or the variants of a 'union')", code_start + found.start(1))
    for found in percent_map_re.finditer(code):
        if found.start(1) - 1 <= stopped_at <= found.end(1):
            name = found.group(2)
            return (
                "the fields of a data type or class go in parentheses, as in '" + name + "(x=1)'" if name
                else "a dict doesn't have a '%' before it, and its keys need quotes if they're strings, as in '{\"x\": 1}'",
                code_start + found.start(1),
            )
    # (where the parser can stop before or after the 's' or '$' before a string)
    for prefix_loc in (endpoint - 1, endpoint):
        if re.match(r"[s$]" + strwrapper, original[max(prefix_loc, 0):]) and not re.search(r"[\w.)\]}" + unwrapper + r"]\Z", original[:prefix_loc], re.U):
            return ("to put values in a string, use an f-string, as in 'f\"hello {name}\"'", prefix_loc)
    return None


def angle_type_args_message(original, endpoint):
    """Get (message, where it points, suggestion) for a type with its arguments in '<...>', as in 'x: List<int> = []', or None."""
    line_start, line_end = line_bounds(original, endpoint)
    for found in angle_type_args_re.finditer(strip_comment(original[line_start:line_end])):
        if line_start + found.start(1) <= endpoint <= line_start + found.end():
            old = found.group(1) + "<" + found.group(2) + ">"
            new = old.replace("<", "[").replace(">", "]")
            return ("the arguments of a type go in '[...]' rather than '<...>' (as in '" + new + "')", line_start + found.end(1), (old, new))
    return None


def foreign_definition_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for a definition of a function, data type, union, or class that's written
    as in another language, or that has its parts in the wrong order, as in 'def match f(x) = x', 'let f x = x', 'def f x = x',
    'def f<T>(x: T) = x', 'struct Point(x, y)', 'data Point { x, y }', 'data Point(x, y)(Base)', or
    'type Shape = Circle(r: float) | Square(s: float)', or None."""
    code_start, code = code_line_at(original, endpoint)
    stopped_at = endpoint - code_start

    # the words that it starts with
    found = misplaced_modifier_re.match(code)
    if found and stopped_at <= found.end():
        old, modifier, name = found.groups()
        example = "'case def " + name + ":'" if modifier == "case" else "'" + modifier + " def " + name + "(...)'"
        return (
            "'" + modifier + "' goes before 'def' (as in " + example + ")",
            code_start + found.start(2),
            (old, modifier + " def") if modifier != "case" or code.startswith(":", found.end()) else None,
        )

    found = foreign_definition_re.match(code)
    #  (but not a 'class' pattern, as in 'case class Point(x, y):')
    match_header = enclosing_header(original, endpoint) if found and found.group(1).startswith("case") and code.endswith(":") else None
    if found and not (match_header is not None and is_match_header(match_header[1])):
        word, name = " ".join(found.group(1).split()), found.group(2)
        kind = foreign_definition_words[word]
        example, note = {
            "data": ("'data " + name + "(x, y)'", ""),
            "union": ("'union " + name + ":' with a 'data Variant(fields)' line for each variant", "; for an enumeration of constants, use a class that inherits from 'enum.Enum'"),
            "class": ("'class " + name + ":'", ""),
        }[kind]
        return (
            "use '" + kind + "' instead of '" + word + "' (as in " + example + note + ")",
            code_start,
            (found.group(1), kind) if code[found.end():].startswith(("(", "[")) or kind == "class" else None,
        )

    found = let_def_re.match(code)
    if found and stopped_at <= found.end() and found.group(2) not in hard_keywords:
        let, name, params, names = found.groups()
        #  (a class pattern, as in 'let Some(x) = y', or a function)
        if name is None or params and name[0].isupper():
            return (
                "variables don't need declaring, so, to match a pattern, leave off the '" + let + "'" + (" (to define a function, use 'def' instead)" if params else ""),
                code_start,
            )
        new = "def " + name + (params or "(" + ", ".join(names.split()) + ")")
        has_unquotable = any(c in new for c in unquotable_chars)
        return (
            "functions are defined with 'def'" + ("" if has_unquotable else " (as in '" + new + " = ...')"),
            code_start,
            None if has_unquotable else (code[:found.end(3 if params else 4)], new),
        )

    # its parameters, or type parameters
    found = unparenthesized_params_re.match(code)
    if (
        found and found.start(2) <= stopped_at <= found.end(2)
        and not any(word in hard_keywords for word in found.group(2).split())
        #  (where 'final' comes before the name, as in 'def final x = 1')
        and found.group(1).split()[-1] != "final"
    ):
        fixed = found.group(1) + "(" + ", ".join(found.group(2).split()) + ")"
        return (
            "a function's parameters go in parentheses after its name (as in '" + fixed + "')",
            code_start + found.end(1),
            (found.group(1) + found.group(2), fixed),
        )

    #  (more than one set of them, as in Scala's 'def add(x)(y) = x + y')
    found = curried_params_re.match(code)
    if found and stopped_at == found.end(2):
        return ("a function can only have one set of parameters (to call it with only some of them, use partial application, as in '" + found.group(1) + "$(1)')", endpoint)

    found = angle_type_params_re.match(code)
    if found and found.end(1) <= stopped_at:
        name, old, params = found.groups()
        return (
            "type parameters go in '[...]' rather than '<...>' (as in '" + name + "[" + params + "]')",
            code_start + found.start(2),
            (name + old, name + "[" + params + "]"),
        )

    # the variants of a type, or its fields
    found = foreign_union_re.match(code)
    if found and found.end(2) <= stopped_at and found.group(2) not in reserved_vars + other_statement_words:
        kind, name = found.groups()
        opener, rest = code[found.end() - 1], code[found.end():]
        if opener == "=":
            variants = top_level_text(rest).split("|")
            next_line = original[code_start + len(code):].lstrip("\n \t" + openindent) if not rest.strip() else ""
            if (
                kind == "union"
                or kind != "type" and len(variants) > 1
                or kind == "type" and (len(variants) > 1 and foreign_variant_re.match(rest.strip()) or foreign_variant_re.match(next_line))
            ):
                return (variants_message(name, "'" + kind + " " + name + " = ... | ...'"), code_start)
        elif kind == "union":
            return (
                "a union's variants go in an indented block after 'union " + name + ":' (as 'data Variant(fields)' lines)"
                + ("; for a type with only one variant, use 'data " + name + "(...)' instead" if opener == "(" else ""),
                code_start + found.end() - 1,
            )
        elif opener == "{" and kind == "data":
            return ("a data type's fields go in parentheses after its name, as in 'data " + name + "(x, y)'", code_start + found.end() - 1)

    found = re.match(r"(class)[ \t]+([^\W\d]\w*(?:\[[^\[\]]*\])?)[ \t]*\([ \t]*[^\W\d]\w*[ \t]*:(?![:=])[ \t]*[^\s)]", code, re.U)
    if found and found.end(2) <= stopped_at:
        return (
            "a class can't have fields in parentheses after its name (use 'data' instead of 'class', as in 'data " + found.group(2) + "(...)')",
            code_start,
            ("class " + found.group(2), "data " + found.group(2)),
        )

    found = re.match(r"(?:match[ \t]+)?data[ \t]+[^\W\d]\w*[^:]*:[ \t]*((?:" + "|".join(def_modifiers) + r")[ \t]+)*def\b", top_level_text(code), re.U)
    if found and found.start(0) <= stopped_at:
        def_loc = code.index("def", top_level_text(code).index(":"))
        return ("the methods of a data type go in an indented block after its ':'", code_start + (found.start(1) if found.group(1) else def_loc))

    # its base classes
    found = foreign_bases_re.match(code)
    if found and found.end(2) <= stopped_at <= found.end():
        kind, name, params, word = found.groups()
        if word is None and (kind == "class" or params is None) or word == "from" and kind != "class":
            return None
        base = re.match(r"\(?([\w.]*)", code[found.end():], re.U).group(1)
        if not base:
            return None
        loc = code_start + (found.end() if word is None else found.start(4))
        if kind == "class":
            return ("a class's base classes go in parentheses after its name (as in 'class " + name + "(" + base + ")')", loc)
        what = "a union's" if kind == "union" else "a data type's"
        return (
            what + " base classes go after 'from' (as in '" + kind + " " + name + ("(...)" if params else "") + " from " + base + "')",
            loc,
            None if word is None else (word, "from"),
        )
    return None


# a function whose body is a value, as in 'def f(x) =', or a case that gives a value, as in 'case(x) =' in a 'case def'
value_def_re = lazy_regex(
    r"(?:(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+" + def_signature + r"[ \t]*(?:->[^=\n]*)?|case[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*)=(?![=>])",
    re.U,
)
# what comes before and after where the parser stops in an assignment (which can be after the operator in '+=')
before_assignment_re = lazy_regex(r"[ \t]*[^\W\d]\w*(?:\.[^\W\d]\w*|\[[^\[\]]*\])*[ \t]*(?:\*\*|//|<<|>>|[-+*/%@&|^])?\Z", re.U)
after_assignment_re = lazy_regex(r"(?:\*\*|//|<<|>>|[-+*/%@&|^])?=(?![=>])")
# a block in '{...}' for the body of a lambda or function, which starts with a statement
brace_body_re = lazy_regex(r"\{[ \t\x0c]*(?:return|let|const|var|if|for|while|raise|throw)\b")
# a condition that checks if something matches a pattern, as in Rust's 'if let Some(x) = y:' or 'if y match Some(x):'
foreign_matches_re = lazy_regex(
    r"(?:if|elif|while)\b(?:[ \t]+(let|match)[ \t]+(?!(?:in|is|and|or|not|if|matches)\b)[\w\[({][^\n=]*(?<![!<>:])=(?!=)"
    + r"|[^\n:]*?(?:[)\]}]|(?<![\w.])(?!(?:in|is|and|or|not|if|elif|while)\b)\w+)[ \t]+(match|matches[ \t]+case)[ \t]+(?!(?:in|is|and|or|not|if|else|then|for|matches)\b)[\w\[({])",
    re.U,
)
# the end of a line followed by one that goes on with a conditional expression, as in 'if x then y' followed by 'else z'
else_on_next_line_re = lazy_regex(r"[^\n]*\n(?:[ \t]*\n)*[" + indent_chars + r" \t]*else\b(?![ \t]*:)")
# 'then' (or, for a loop, 'do') instead of a ':', as in 'if x then' or 'while x do'
foreign_colon_re = lazy_regex(r"(?:(if|elif|case)\b(?![ \t]*(?:\(|def\b|data\b)).*?[^\w.](then|do(?=[ \t]*:?[ \t]*\Z))|(while|for)\b.*?[^\w.](do))(?!\w)[ \t]*(:?)", re.U)


def foreign_block_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for the body of a function or the first line of a block that's written as
    in another language, as in 'x => { return x }', 'def f(x) = y = x', 'if x then:', or 'if let Some(x) = y:', or a guard
    after the '=' of a function or case, as in 'def f(x) = 1 if x > 0', or None."""
    code_start, code = code_line_at(original, endpoint)
    stopped_at = endpoint - code_start
    stripped_after = original[endpoint:].lstrip(" \t\x0c")
    after_loc = len(original) - len(stripped_after)
    open_index = unclosed_bracket(original, endpoint)

    if open_index is None and re.search(r"(?<![\w.])if\b.*(?<![\w.])then\b(?!.*(?<![\w.])else\b)", top_level_text(original[code_start:endpoint]), re.U):
        unparenthesized = unparenthesized_after_then(original, code_start, endpoint)
        if unparenthesized is not None:
            return unparenthesized

    # the body of a function, or of a case of a 'case def', and, for ones that can have a guard before their '=', that of
    #  a match expression's case
    what = "the body of a case with an '='" if code.startswith("case") else "an assignment function's body"
    value_def = value_def_re.match(code)
    if value_def and stopped_at > value_def.end() and open_index is None:
        body_before = code[value_def.end():stopped_at]
        if stripped_after.startswith(";"):
            return (
                what + " can only be one expression when it's on the same line (for several statements, put them in an indented block after the '=')",
                after_loc,
            )
        params = body_before.strip()
        if re.match(r"\([^()]*\)\Z", params) and re.match(r"=(?![=>])", stripped_after) and not code.startswith("case"):
            can_quote = len(params) <= max_quoted_params_len and not any(c in params for c in unquotable_chars)
            return (
                "a function can only have one set of parameters (to return another function, use a lambda, as in '" + (params if can_quote else "(y)") + " => ...')",
                after_loc,
                (body_before.lstrip() + "=", params + " =>") if can_quote else None,
            )
        if before_assignment_re.match(body_before) and after_assignment_re.match(stripped_after):
            return (
                what + " has to be an expression, not an assignment (for statements, use '" + ("case" if code.startswith("case") else "def f") + "(...):' instead)",
                code_start + value_def.end() + len(body_before) - len(body_before.lstrip()),
            )
    body_start = value_def.end() if value_def else (case_equals_index(code) or -1) + 1
    if body_start and open_index is None and stopped_at >= len(code):
        body = top_level_text(code[body_start:])
        # (that ends with an 'if' that has a condition)
        if_match = re.search(r"(?<![\w.])if\b(?!.*(?<![\w.])(?:if|else|then|for|lambda)\b)(?=.*[\w)\]}" + unwrapper + r"]\Z)", body, re.U)
        if if_match and re.search(r"[^\w.]matches[ \t]", body[:if_match.start()]):
            return missing_else_message(original, code_start + body_start + if_match.end())
        if if_match and not hard_keyword_at_end_re.search(body) and "=>" not in body:
            example = "def f(n if n > 0)" if not code.startswith("case") else "case(n if n > 0)" if value_def else "case n if n > 0"
            return (
                "expected 'else' in conditional expression ('a if cond else b'), or, for a guard, put the 'if' before the '=' (as in '" + example + " = ...')",
                code_start + body_start + if_match.start(),
            )

    # a body in '{...}'
    if open_index is not None and original[open_index] == "{" and (
        brace_body_re.match(original, open_index)
        or re.match(r";|=(?![=>])", stripped_after) and not re.search(r"[:,]", top_level_text(original[open_index + 1:endpoint]))
    ):
        before_brace = original[line_bounds(original, open_index)[0]:open_index].rstrip(" \t")
        lambda_match = re.search(r"(?:(\([^()]*\)|[^\W\d]\w*)[ \t]*)?=>\Z", before_brace, re.U)
        if lambda_match:
            params = lambda_match.group(1) or ""
            if len(params) > max_quoted_params_len or any(c in params for c in unquotable_chars):
                params = "(...)"
            elif params and not params.startswith("("):
                params = "(" + params + ")"
            return (
                "a lambda's body can't be a block in '{...}' (for a body with statements, use 'def " + (params + " " if params else "") + "=> ...; ...')",
                open_index,
            )
        if value_def_re.match(strip_line(before_brace) + "\n") and before_brace.endswith("="):
            return ("a function's body can't be in '{...}' (use 'def f(...):' with an indented block after it)", open_index)

    # a conditional expression without its 'else', as in 'x = if a then b' (in brackets, this is explained below)
    top_level = top_level_text(code)
    if (
        open_index is None and stopped_at >= len(code)
        and not foreign_colon_re.match(code)
        and re.search(r"(?<![\w.])if\b.*(?<![\w.])then\b[ \t]*\S", top_level, re.U)
        and len(re.findall(r"(?<![\w.])then\b", top_level, re.U)) > len(re.findall(r"(?<![\w.])else\b", top_level, re.U))
        and not hard_keyword_at_end_re.search(code)
        and re.search(r"[\w)\]}" + unwrapper + r"]\Z", code, re.U)
    ):
        return (
            "expected 'else' after 'if ... then ...' " + (
                "(to continue the expression on the next line, put parentheses around the whole expression)" if else_on_next_line_re.match(original, endpoint)
                else "(a conditional expression looks like 'if cond then a else b')"
            ),
            code_start + len(code) - 1,
        )

    # the first lines of blocks
    matches_match = foreign_matches_re.match(code)
    if matches_match:
        word_start = max(matches_match.start(1), matches_match.start(2))
        if word_start <= stopped_at <= matches_match.end():
            return (
                "to check whether a value matches a pattern, use '<value> matches <pattern>' (or, to also use the names in the pattern, 'match <pattern> in <value>:')",
                code_start + word_start,
            )
    colon_match = foreign_colon_re.match(code)
    if colon_match:
        kwd, word = colon_match.group(1) or colon_match.group(3), colon_match.group(2) or colon_match.group(4)
        word_start = colon_match.start(2) if colon_match.group(2) else colon_match.start(4)
        top_level = top_level_text(code)
        after_word = code[word_start + len(word):] if open_index is not None else top_level[word_start + len(word):]
        if (
            stopped_at >= word_start
            and top_level.startswith(word, word_start)
            and not re.search(r"(?<!:):(?!:)|(?<![\w.])(?:if|then|do)\b", top_level[len(kwd):word_start], re.U)
            # (if it has its 'else', then it's a whole conditional expression)
            and (open_index is None or not re.search(r"(?<![\w.])(?:if|then|else)\b", after_word, re.U))
            and len(re.findall(r"(?<![\w.])else\b", after_word, re.U)) <= len(re.findall(r"(?<![\w.])if\b", after_word, re.U))
        ):
            message = "use ':' instead of '" + word + "' after " + (
                "a case's pattern" if kwd == "case" else "the header of a '" + kwd + "' loop" if kwd in ("while", "for") else "the condition of an '" + kwd + "' statement"
            )
            if kwd == "if" and not colon_match.group(5) and colon_match.end() < len(code):
                if else_on_next_line_re.match(original, code_start):
                    return (
                        message + " (or, for a conditional expression, put parentheses around all of it, since it continues on the next line)",
                        code_start + word_start,
                    )
                message += " (or, for a conditional expression, add an 'else', as in 'if cond then a else b')"
            return (
                message,
                code_start + word_start,
                (code[len(code[:word_start].rstrip()):colon_match.end()], ":" if colon_match.end() == len(code) else ": "),
            )
    return None


# what's compared or combined in a condition, and a block or definition that can't come after a ';'
condition_op_re = lazy_regex(r"==|!=|<=|>=|(?<![=\-<|])>(?!>)|<(?![<|*])|(?<![\w.])(?:and|or|not|is)\b", re.U)
after_semicolon_re = lazy_regex(r"(?:(def|if|while|for|with|class|data|union)\b[ \t]*(?=[\w(])|(match)\b(?=[^\n;=]*[^:\n;=]:(?![:=]))|(try)[ \t]*:|(async)[ \t]+(?:def|for|with)\b|(@)[ \t]*\w)", re.U)


def misplaced_block_message(original, endpoint, get_ln):
    """Get (message, whether it's about the line or where it points[, suggestion]) for a block that's missing what goes with
    it, as in 'try: f()' on its own or 'match x == 5: f()', or that's where it can't be, as in 'x = 1; if x: f()', or for a
    function without its 'def', as in 'f(x) => 2', or None."""
    code_start, code = code_line_at(original, endpoint)
    code_before = original[code_start:endpoint]
    after_loc = endpoint + len(original[endpoint:]) - len(original[endpoint:].lstrip(" \t\x0c"))
    open_index = unclosed_bracket(original, endpoint)

    # a 'try' with its block on the same line and nothing after it
    if not strip_line(code_before).strip() and not re.match(r"(?:except|finally)\b", code):
        prev = next(previous_lines(original, endpoint), None)
        if prev is not None and re.match(r"try[ \t]*:[ \t]*\S", strip_comment(strip_line(prev[1]))) and indentation_of(prev[1]) >= indentation_of(original[line_bounds(original, endpoint)[0]:]):
            return ("expected 'except' or 'finally' after the 'try' block on line " + str(get_ln(prev[0])), True)

    # a 'match' that isn't followed by cases, as in 'match x == 5: f()', where only an 'if' or a pattern makes sense
    match_line = (code_start, code)
    if not strip_line(code_before).strip() and not re.match(r"(?:case|else|default)\b", code):
        match_line = enclosing_header(original, endpoint)
        if match_line is not None:
            match_line = code_line_at(original, match_line[0] + len(match_line[1]))
            if not match_line[1].endswith(":"):
                match_line = None
    if match_line is not None and open_index is None:
        match_start, match_code = match_line
        colon_match = re.match(r"match\b[ \t]*([^\s:=](?:[^:]|::)*?)[ \t]*:(?![:=])", top_level_text(match_code))
        if colon_match and match_start + colon_match.end() <= endpoint and is_match_header(colon_match.group(0)) and not re.search(r"(?<![=!<>])=(?!=)", colon_match.group(1)):
            subject = match_code[colon_match.start(1):colon_match.end(1)]
            can_quote = len(subject) <= max_quoted_params_len and not any(c in subject for c in unquotable_chars)
            if condition_op_re.search(top_level_text(subject)):
                return (
                    "to run a block if a condition is true, use 'if' instead of 'match' (as in 'if " + (subject if can_quote else "x == y") + ":')",
                    match_start,
                    ("match " + subject, "if " + subject) if can_quote and match_code.startswith("match " + subject) else None,
                )
            if match_start == code_start and not re.match(r"[ \t]*case\b", code[colon_match.end():]):
                return (
                    "a 'match <value>:' has to have 'case <pattern>:' blocks in an indented block after it (to match only one pattern, use 'match <pattern> in "
                    + (subject if can_quote else "<value>") + ":')",
                    match_start,
                )

    #  (or a match expression, as in 'y = match x: 1')
    found = re.match(value_prefix + r"match\b[ \t]*[^\s:=](?:[^:=]|::)*:(?![:=])[ \t]*(?!case\b)[^\s:]", top_level_text(code), re.U)
    if found and found.end() - 1 <= len(code_before) and open_index is None:
        return ("a match expression's cases go in an indented block after its 'match <value>:', as 'case <pattern> = <result>' lines", code_start + found.end(1))

    # a compound statement after a ';'
    for index in [i for i, c in enumerate(top_level_text(code[:len(code_before) + 1])) if c == ";"]:
        stmt_start = len(code) - len(code[index + 1:].lstrip(" \t\x0c"))
        stmt_match = after_semicolon_re.match(code[stmt_start:])
        if stmt_match and stmt_start <= len(code_before):
            what = stmt_match.group(stmt_match.lastindex)
            if what != "@" and re.search(r"=>|->", top_level_text(code[:index])):
                return block_in_lambda_message(what), code_start + stmt_start
            return (("a decorator" if what == "@" else "'" + what + "'") + " can't come after a ';' (put it on a line of its own)", code_start + stmt_start)

    # a function defined with '=>' or '->' and no 'def', as in 'f(x) => 2'
    def_match = re.match(r"([^\W\d]\w*)[ \t]*(\([^()]*\))[ \t]*(=>|->)[ \t]*[^\s:]", code, re.U)
    if def_match and len(code_before) >= def_match.end(2) and def_match.group(1) not in hard_keywords + reserved_vars and ":" not in top_level_text(code):
        signature = "def " + def_match.group(1) + def_match.group(2)
        can_quote = len(signature) <= max_quoted_params_len and not any(c in signature for c in unquotable_chars)
        return (
            "expected 'def' before '" + def_match.group(1) + "' (a function definition looks like '" + (signature if can_quote else "def f(x)") + " = ...')",
            code_start,
            (code[:def_match.end(3)], signature + " =") if can_quote else None,
        )
    #  (or without its parentheses, as in 'add x y => x + y')
    def_match = re.match(r"([^\W\d]\w*)((?:[ \t]+[^\W\d]\w*)+)[ \t]*(=>|->)[ \t]*[^\s:]", code, re.U)
    if def_match and len(code_before) >= def_match.end(2) and not any(word in hard_keywords + reserved_vars + other_statement_words + ("print",) for word in re.findall(r"\w+", def_match.group(1) + def_match.group(2), re.U)):
        signature = "def " + def_match.group(1) + "(" + ", ".join(def_match.group(2).split()) + ")"
        return (
            "expected 'def' before '" + def_match.group(1) + "' (a function definition looks like '" + signature + " = ...')",
            code_start,
            (code[:def_match.end(3)], signature + " ="),
        )

    # a dotted name in the pattern of a destructuring assignment, as in 'match [a, b.c] = xs'
    if re.match(r"=(?![=>])", original[after_loc:]) and open_index is None and re.match(r":?match\b", code):
        for name_match in re.finditer(r"[\[(,][ \t]*([^\W\d]\w*(?:\.[^\W\d]\w*)+)[ \t]*(?=[\]),])", code_before, re.U):
            name = name_match.group(1)
            return (
                "a dotted name in the pattern of a destructuring assignment needs '==' before it, to check for its value (as in '==" + name + "')",
                code_start + name_match.start(1),
                (name, "==" + name),
            )
    return None


def range_slice_message(original, endpoint):
    """Get (message, where it points) for a range as an index, as in Rust's 'xs[1..]' or 'xs[..2]', or None."""
    open_index = unclosed_bracket(original, endpoint)
    if open_index is None or not re.search(r"[\w)\]]\$?\[\Z", original[:open_index + 1], re.U):
        return None
    found = re.compile(r"\[[ \t]*(-?\w*)[ \t]*\.\.[ \t]*(-?\w*)[ \t]*\]", re.U).match(original, open_index)
    if not found:
        return None
    start, stop = found.groups()
    return ("use ':' instead of '..' for a slice (as in 'xs[" + (start or ("" if stop else "1")) + ":" + stop + "]')", found.end(1))


# what's likely a loop up to a number or variable with Haskell's syntax for infinite ranges, as in '[1..]' or '[1, 3 ..]'
infinite_range_re = lazy_regex(r"(?<![\w)\]])\[[ \t]*(-?\d+)[ \t]*(?:,[ \t]*(-?\d+)[ \t]*)?\.\.+[ \t]*\]", re.U)
# something in brackets that isn't in parentheses where the parameters of a function go, as in 'def f 0 = 1' or 'def f [] = 0'
def_literal_re = lazy_regex(
    r"((?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+[^\W\d]\w*)[ \t]+"
    r"((?:\d[\w.]*|" + strwrapper + r"[^" + unwrapper + r"]*" + unwrapper + r"|\[[^\[\]]*\])(?:[ \t]+[^\W\d]\w*)*)[ \t]*(?:=(?![=>])|:(?!=))",
    re.U,
)
with_assign_re = lazy_regex(r"(?:async[ \t]+)?with\b[ \t]*(\([ \t]*)?([^\W\d]\w*|[A-Z]\w*[ \t]*\([^()]*\)|\[[^\[\]]*\])[ \t]*:?=(?!=)[ \t]*([^:]+?)[ \t]*:", re.U)
match_assign_block_re = lazy_regex(r"match[ \t]+([^=\n]*[^=\s!<>])[ \t]*=[ \t]*([^=\n>][^\n]*?)(?:[ \t]+else)?[ \t]*:", re.U)

match_with_assign_re = lazy_regex(r"((?:async[ \t]+)?match[ \t]+(?:async[ \t]+)?with)[ \t]+([^=\n]*[^=\s!<>:])[ \t]*=(?![=>])[ \t]*([^\n:]*?)[ \t]*:", re.U)


def with_assign_message(original, loc):
    """Get (message, where it points) for a 'with' that uses '=' instead of 'as', as in 'with f = open(x):' or
    'with (f = open(x)):', on the line containing loc, or None."""
    code_start, code = code_line_at(original, loc)
    with_match = with_assign_re.match(code)
    if not with_match:
        #  (or with the name after the value, as in 'with open(x) = f:')
        name_match = re.match(r"(?:async[ \t]+)?with\b([^=:]*[\w)\]])[ \t]*(=)[ \t]*[^\W\d]\w*[ \t]*:", code, re.U)
        return ("use 'as' instead of '=' to give what a 'with' opens a name", code_start + name_match.start(2)) if name_match else None
    paren, name, value = with_match.groups()
    if any(c in name for c in unquotable_chars):
        name = "x"
    if paren and value.endswith(")"):
        value = value[:-1].rstrip()
    can_quote = not re.search(r"[,=]", top_level_text(value)) and not any(c in value for c in unquotable_chars)
    return (
        "'with' gives what it opens a name with 'as' (as in 'with " + (value if can_quote else "open(path)") + " as " + name + ":')",
        code_start + with_match.start(2),
    )


# a value and then 'match' and a pattern, as in 'y = x match int()', after something else on the line (so the value isn't a keyword typed wrong)
value_match_re = lazy_regex(
    r"[=(\[{,;]|(?<![\w.])(?:return|assert|and|or|not|if|elif|while|yield|in|then|else)[ \t]", re.U,
)
value_match_word_re = lazy_regex(
    r"(?:[)\]}" + unwrapper + r"]|(?<![\w.])(?!(?:" + "|".join(k for k in hard_keywords if k not in ("None", "True", "False")) + r"|match|matches|case|data|addpattern|recursive|copyclosure)\b)\w+)"
    + r"[ \t]+((?:is[ \t]+)?match|is[ \t]+matches)[ \t]+(?!(?:" + "|".join(k for k in hard_keywords if k not in ("None", "True", "False")) + r"|matches|data)\b)(?=[\w(\[" + strwrapper + r"])",
    re.U,
)
# the start of an 'except' clause, up to the name that it gives the exception, if any
except_start_re = lazy_regex(r"except\b[ \t]*\*?")
# a 'with' that has its 'match' after it, and one with a guard, as in 'with cm as Point(x, y) if x > 0:'
with_match_re = lazy_regex(r"(?:async[ \t]+)?with[ \t]+match[ \t]+(?!(?:" + "|".join(k for k in hard_keywords if k not in ("await", "not", "lambda")) + r"|matches)\b)(?=[\w(\[{" + strwrapper + "])", re.U)
with_for_re = lazy_regex(r"(?:match[ \t]+)?with[ \t]+(?:match[ \t]+)?(for)\b")
with_guard_re = lazy_regex(r"(?:match[ \t]+)?(?:async[ \t]+)?(?:match[ \t]+)?with\b[^:]*?(?:([^\w.]as\b)[^:,]*)?[^\w.](if)\b(?![ \t]*(?:as\b|:))([^:]*):", re.U)
with_then_for_re = lazy_regex(r"(?:match[ \t]+)?(async[ \t]+)?(?:match[ \t]+)?with\b[^:]*[^\w.](for)\b[ \t]*([^\W\d]\w*)?[^:]*:", re.U)
# 'await' used as if it were a function, by composing it or passing it to another function
composed_await_re = lazy_regex(r"(?:\.\.\??\*{0,2}>[ \t\x0c]*)(await)\Z")
passed_await_re = lazy_regex(r"[(,][ \t\x0c]*(await)\Z")


def except_clause_message(code):
    """Get (message, where it points in code, how far from there parsing can have stopped[, suggestion]) for an 'except' clause on the
    line of code that has a pattern in it, or a guard that doesn't start with 'if', or None."""
    start_match = except_start_re.match(code)
    if not start_match:
        return None
    use_matches = "(to match it against a pattern, use a guard, as in 'except <type> as <name> if <name> matches <pattern>:')"
    match_match = re.compile(r"[ \t]*(match|case)[ \t]+[^\W\d]", re.U).match(code, start_match.end())
    if match_match:
        return ("an 'except' clause needs the type of exception to catch " + use_matches, match_match.start(1), len("match") + 1)
    top_code = top_level_text(code)
    name_match = re.compile(r"[^\n:]*?[^\w.]as[ \t]+(?=([^\s:]))").match(top_code, start_match.end())
    if name_match:
        if name_match.group(1) in "([{" or re.compile(r"\w+[ \t]*[(.]", re.U).match(top_code, name_match.end()):
            return ("an 'except' clause can only give the exception a name after its 'as' " + use_matches, name_match.end(), code.find(":", name_match.end()) - name_match.end() + 1)
        guard_match = re.compile(r"\w+[ \t]+(when|where|and)[ \t]+(?=[^\s:])", re.U).match(top_code, name_match.end())
        if guard_match:
            word = guard_match.group(1)
            return (
                "use 'if' instead of '" + word + "' for the guard of an 'except' clause (as in 'except <type> as <name> if <guard>:')",
                guard_match.start(1), len(word) + 1, (word, "if"),
            )
    paren_match = re.compile(r"[ \t]*\(([^()\n,]*[^()\n,\w.]as[ \t]+\w+[ \t]*)\)", re.U).match(code, start_match.end())
    if paren_match:
        return (
            "an 'except' clause can't have parentheses around its type and name together (as in '" + code[:start_match.end()].rstrip(" \t") + " <type> as <name>:')",
            paren_match.start(1) - 1, len(paren_match.group(0)),
        )
    return None


def misread_syntax_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for code that uses another language's meaning for something, or puts something
    where only something similar can go, as in '[1..]', 'xs.[0]', 'with f = open(x):', or 'x = head:tail', or None."""
    before, after = original[:endpoint], original[endpoint:]
    code_start, code = code_line_at(original, endpoint)
    stripped_before, stripped_after = before.rstrip(" \t\x0c"), after.lstrip(" \t\x0c")
    after_loc = len(original) - len(stripped_after)
    open_index = unclosed_bracket(original, endpoint)
    can_quote = not any(c in code for c in unquotable_chars)

    if c_for_re.match(code):
        return ("use 'for i in range(start, stop):' instead of a C-style 'for (...; ...; ...)' loop", False)
    # '<=' written backwards
    backwards_match = re.compile(r"(?<![=!<>:+*/%|&^@~.?-])=<(?![<=|.*?$:])").search(original, max(endpoint - 1, 0), endpoint + 2)
    if backwards_match:
        return ("use '<=' instead of '=<'", backwards_match.start(), ("=<", "<="))
    #  (or as '=>', which makes a lambda)
    if stripped_after.startswith("=>") and not (open_index is None and re.match(r"case\b", code)) and re.search(
        r"(?<![\w.])(?:if|elif|while|assert)\b(?:(?!\b(?:then|else|for|def)\b|[=-]>)[^\n,;:])*\Z",
        top_level_text(stripped_before[code_start if open_index is None else open_index + 1:]), re.U,
    ):
        return ("'=>' makes a lambda, which can't be a condition here (to check whether something is greater than or equal to something else, use '>=')", after_loc)
    #  (or 'lambda' or 'def' in a comprehension's condition, where the parser can stop in the 'def')
    lambda_loc = endpoint - 1 if before.endswith("d") and stripped_after.startswith("ef") else after_loc
    if open_index is not None and re.match(r"(?:lambda|def)\b", original[lambda_loc:]):
        comprehension = top_level_text(original[open_index + 1:lambda_loc])
        if comprehension_for_re.search(comprehension) and re.search(r"[^\w.]if[ \t\x0c]+\Z", comprehension, re.U):
            return ("a lambda can't be a condition, since it's always true (use just what it returns, as in '[x for x in xs if x > 0]')", lambda_loc)
    # Haskell's 'f $ g $ x'
    spaced_partial_match = re.compile(r"[\w)\]}][ \t]+(\$)[ \t]+[^\s)\]},]", re.U).search(original, code_start, code_start + len(code))
    if spaced_partial_match and spaced_partial_match.start() < endpoint and (
        re.match(r"\$(?!\w)|[ \t]*\$[ \t]", before[-1:] + after)
        # (including before a string, which can't be an argument in implicit function application, as in 'f $ "a"')
        or stripped_before.endswith("$") and stripped_after.startswith((strwrapper, "{"))
        # (or a call, as in 'f $ g(x)' or 'f $ g$(x) $ y')
        or re.search(r"[ \t]\$[ \t]+[^\W\d][\w.]*[ \t]*\Z", before, re.U) and stripped_after.startswith(("(", "$", "[", "{"))
    ):
        return (
            "'$' is for partial application, as in 'f$(x)' (to call a function with what comes after it, use '<|', as in 'f <| (g <| x)')",
            spaced_partial_match.start(1),
        )
    # ranges
    range_match = infinite_range_re.match(original, open_index) if open_index is not None and original[open_index] == "[" else None
    if range_match:
        start, second = range_match.groups()
        step = "" if second is None else ", " + str(int(second) - int(start))
        return ("for all of the numbers from " + start + " on, use 'count(" + start + step + ")'", open_index)
    range_match = re.compile(r"(?<![\w.])(\d+)[ \t]*\.\.\.[ \t]*(\d+)(?![\w.])").search(original, code_start, code_start + len(code))
    if range_match and range_match.start() <= endpoint <= range_match.end():
        start, stop = range_match.groups()
        return ("for the numbers from " + start + " to " + stop + ", use 'range(" + start + ", " + str(int(stop) + 1) + ")'", range_match.start())
    # an item, as in F#'s 'xs.[0]'
    if stripped_after.startswith("[") and re.search(
        r"(?<![\w.)\]}])[^\W\d]\w*(?:\.\w+|\[[^\[\]]*\]|\([^()]*\))*\.\Z", original[code_start:len(stripped_before)], re.U,
    ):
        return ("to get an item, leave off the '.' (as in 'xs[0]')", len(stripped_before) - 1, (".[", "["))
    # unpacking, as in '[*x, **y]' or 'f$(*?)'
    if open_index is not None and original[open_index] in "[(" and not re.search(r"[\w)\]}$" + unwrapper + r"][ \t]*\Z", original[:open_index], re.U):
        items = top_level_text(original[open_index + 1:endpoint] + after[:len(after) - len(stripped_after) + 2])
        unpack_match = re.search(r"(?:\A|,)[ \t\x0c]*\*\*", items)
        #  (while something like '(** 2)' is more likely to be an operator section)
        if unpack_match and (original[open_index] == "[" or "," in items):
            return (
                "'**' can only unpack into a call or a dict (to unpack the items of something, use '*')",
                open_index + unpack_match.end() - 1,
            )
    placeholder_match = re.search(r"(\*\*?)[ \t]*\?\Z", before + after[:re.match(r"[*? \t]*", after).end()])
    if placeholder_match and open_index is not None and original[open_index - 1:open_index] == "$":
        return ("'?' stands for one argument, so it can't be unpacked with '" + placeholder_match.group(1) + "' (a partial already takes any other arguments after the ones that it has)", placeholder_match.start(1))
    # lambdas in Haskell's '\(x, y) -> x + y', where '\(...)' is a passthrough (while the '\x' in '\x -> x' is an escaped name)
    if re.match(r"(?:->|=>)", stripped_after) and re.search(r"\\\d+" + unwrapper + r"\Z", stripped_before):
        return ("lambdas don't start with a '\\' (use '(x) => x' instead of '\\(x) -> x')", stripped_before.rindex("\\"))
    # 'async' where there's no function, as in 'x = async f(x)'
    async_match = re.search(r"(?<![\w.])async[ \t]+\Z", before + after[:len(after) - len(after.lstrip(" \t"))], re.U)
    if async_match and re.match(r"(?!(?:def|for|with|match|copyclosure|addpattern|recursive|yield|case)\b)[^\W\d][\w.]*[ \t]*\(", stripped_after, re.U):
        return ("'async' goes before a 'def', 'for', or 'with' (to wait for what an async function returns, use 'await')", async_match.start(), ("async ", "await "))
    # 'await' where a function goes, as in 'f = g ..> await' or 'map(await, xs)'
    await_match = composed_await_re.search(stripped_before)
    if await_match:
        return (
            "'await' isn't a function, so it can't be composed (to compose an async function 'f' with a function 'g' that takes"
            + " what awaiting it gives, use 'f `and_then` g', or 'f `and_then_await` g' if 'g' is async too)",
            await_match.start(1),
        )
    await_match = passed_await_re.search(stripped_before)
    if await_match and re.match(r"[),]", stripped_after):
        return (
            "'await' isn't a function, so it can't be passed to one (use a comprehension, as in '[await x for x in xs]',"
            + " or, to call an async function on every item at the same time, 'await async_map(f, xs)')",
            await_match.start(1),
        )
    # 'match' rather than 'matches' for checking whether a value matches a pattern
    for value_match in value_match_word_re.finditer(code):
        if code_start + value_match.start(1) > endpoint:
            break
        if endpoint <= code_start + value_match.end() + 1 and value_match_re.search(code[:value_match.start()] + (" " if value_match.start() else "")):
            return (
                "to check whether a value matches a pattern, use '<value> matches <pattern>'",
                code_start + value_match.start(1),
                (value_match.group(1), "matches"),
            )
    message = except_clause_message(code)
    if message is not None and abs(endpoint - code_start - message[1]) <= message[2]:
        return (message[0], code_start + message[1]) + message[3:]
    # type arguments, or an index, separated as if they were the items of a tuple type
    if open_index is not None and original[open_index] == "[" and stripped_after.startswith(";") and re.search(r"[\w)\]]\Z", original[:open_index], re.U):
        items = [item.strip() for item in split_at_top_level(original[open_index + 1:], ";", stop_at=")]}")[0]]
        can_show = all(items) and len(items) > 1 and not any(c in "".join(items) for c in unquotable_chars + "\n")
        return (
            "use ',' instead of ';' between what's in the brackets after a value" + (" (as in '[" + ", ".join(items) + "]')" if can_show else ""),
            after_loc,
        )
    # assignments in headers
    message = with_assign_message(original, endpoint)
    if message is not None:
        return message
    with_match = with_match_re.match(code)
    if with_match and code_start + with_match.end() <= endpoint:
        return ("'match' goes before 'with', as in 'match with open(path) as f'", code_start + with_match.group().index("match"))
    with_for_match = with_for_re.match(code)
    if with_for_match and code_start + with_for_match.start(1) <= endpoint:
        return (
            "only 'async with for' can enter a context manager and loop over what it gives at once (instead, use 'with <manager> as xs:', with 'for x in xs:' in its block)",
            code_start + with_for_match.start(1),
        )
    guard_match = with_guard_re.match(top_level_text(code))
    if guard_match and code_start + guard_match.start(2) <= endpoint and not re.search(r"(?<![\w.])(?:then|else)\b", guard_match.group(3)):
        return (
            "a 'with' can't have an 'if' in its header (put an 'if' statement in its block instead"
            + ("" if guard_match.group(1) else ", or, to choose what it opens, use 'a if cond else b'") + ")",
            code_start + guard_match.start(2),
        )
    #  (or, after its 'as', a conditional expression, as in 'with open(p) as f if g(x) else h:')
    if guard_match and guard_match.group(1) and code_start + guard_match.start(2) <= endpoint and re.search(r"(?<![\w.])else\b", guard_match.group(3)):
        as_match = re.match(r"[^\w.]as[ \t]+([^\W\d]\w*)[ \t]*\Z", code[guard_match.start(1):guard_match.start(2)], re.U)
        return (
            "in a 'with', a conditional expression goes before the 'as' (as in 'with a if cond else b as " + (as_match.group(1) if as_match else "x") + ":')",
            code_start + guard_match.start(2),
        )
    #  (or a 'for', as in 'async with p() for line:')
    then_for_match = with_then_for_re.match(top_level_text(code))
    if then_for_match and endpoint <= code_start + then_for_match.end() and code_start + then_for_match.start(2) <= after_loc:
        is_async, _, name = then_for_match.groups()
        return (
            "a 'with' can't have a 'for' in its header (use 'with ... as xs:', with '" + ("async " if is_async else "") + "for " + (name or "x") + " in xs:' in its block)",
            code_start + then_for_match.start(2),
        )
    #  (or a 'with' that's missing its 'with', as in 'match f(x) as y:')
    match_as_match = re.match(r"match[ \t]+(?!(?:with|def|data|for|async)\b)[^:]*[\w)\]}" + unwrapper + r"][ \t]+(as)\b[ \t]*[^\s:][^:]*:(?!=)", top_level_text(code), re.U)
    if match_as_match and endpoint <= code_start + match_as_match.end() and not re.search(r"(?<![\w.])(?:in|if)\b", match_as_match.group(0), re.U):
        next_line = original[line_bounds(original, endpoint)[1]:].lstrip(" \t\n" + openindent)
        return (
            "to give what's being matched a name, use ':=' instead of 'as' (as in 'match (x := f(y)):')"
            if re.match(r"case\b", next_line) else
            "expected 'with' between 'match' and what to open (as in 'match with open(path) as f:'; to match a value, use 'match <pattern> in <value>:')",
            code_start + (match_as_match.start(1) if re.match(r"case\b", next_line) else len("match")),
        )
    # a match for or match with statement as the last thing in an assignment function or case, where only a match expression could go
    block_match = re.match(match_block_kwds, code)
    if block_match and endpoint <= code_start + block_match.end():
        header = enclosing_header(original, endpoint)
        header_code = "" if header is None else strip_comment(strip_line(header[1]))
        outer_def = assign_def_header_re.match(header_code)
        if outer_def or value_case_header_re.match(header_code) and in_case_def(original, header[0]):
            return (
                ("an assignment function has to end with an expression for it" if outer_def else "the block of a case with an '=' has to end with an expression for the function")
                + " to return, not a '" + block_match.group() + "'" + (" block (use 'def " + outer_def.group(1) + "(...):' with 'return')" if outer_def else " (use 'case(...):' with 'return')"),
                code_start,
            )
    #  (or before what's opened, in a 'match with')
    match_with_match = match_with_assign_re.match(code)
    if match_with_match and code_start + match_with_match.end(2) <= endpoint + 1:
        header, pattern, value = match_with_match.groups()
        return (
            "in a 'match with', the pattern goes after 'as' (as in '" + (header + " " + value + " as " + pattern if can_quote else "match with <context manager> as <pattern>") + ":')",
            code_start + match_with_match.start(2),
        )
    match_match = match_assign_block_re.match(code)
    #  (not the '=' of a keyword argument, as in 'match Point(x=y) in z:')
    if match_match and code_start + match_match.end() > endpoint - 1 and unclosed_bracket(code, match_match.end(1)) is None:
        pattern, value = match_match.groups()
        return (
            "to run a block if a pattern matches, use 'in' instead of '=' (as in 'match "
            + (pattern + " in " + value if can_quote else "<pattern> in <value>") + ":')",
            code_start + match_match.end(1),
        )
    # a last case, as in 'case else:'
    else_match = re.match(r"case[ \t]+(else|otherwise|default)[ \t]*[:=]", code)
    if else_match and code_start + else_match.start(1) <= endpoint + 1:
        return ("for a case that matches anything, use 'case _'", code_start + else_match.start(1), ("case " + else_match.group(1), "case _"))
    # parameters that aren't names, as in 'def f 0 = 1'
    def_match = def_literal_re.match(code)
    if def_match:
        fixed = def_match.group(1) + "(" + def_match.group(2) + ")" if can_quote and " " not in def_match.group(2) else "def f(0)"
        return ("a function's parameters go in parentheses after its name (as in '" + fixed + "')", code_start + def_match.start(2))
    # an assignment with a ':' at the end, as in 'x = f(y):'
    assign_match = re.match(r"([^\W\d][\w.]*)[ \t]*=(?![=>])[ \t]*([^\s:](?:[^\n]*[\w)\]}])?)[ \t]*:[ \t]*\Z", strip_comment(code), re.U)
    if (
        assign_match and open_index is None
        and assign_match.group(1) not in hard_keywords + reserved_vars
        and not re.search(r"(?<![\w.])(?:lambda|def|match|where|if)\b|=>|->", assign_match.group(2), re.U)
    ):
        return ("an assignment doesn't end with a ':'", code_start + assign_match.end(2))
    # a conditional expression with both kinds of syntax, as in 'x if y then z'
    if re.match(r"then\b", stripped_after) and re.search(
        r"(?:(?<![\w.])(?!(?:" + "|".join(hard_keywords) + r")\b)\w+|[)\]}" + unwrapper + r"])[ \t]+if[ \t][^,;=]*\Z", before[code_start if open_index is None else open_index + 1:], re.U,
    ):
        return ("use 'if cond then a else b' or 'a if cond else b'", after_loc)
    # a ':' in a value, as in Haskell's 'x = head:tail', or for a lambda, as in 'f = x: x + 1'
    value_match = re.match(
        r"(?:[^\W\d][\w.]*[ \t]*=|return\b)[ \t]*(\(?)([^\W\d]\w*|\d+)(\)?)[ \t]*(:)(?![:=])[ \t]*(\S.*)",
        strip_comment(code),
        re.U | re.S,
    )
    if value_match and bool(value_match.group(1)) == bool(value_match.group(3)) and value_match.start(4) <= endpoint - code_start <= value_match.start(5):
        name, rest = value_match.group(2), value_match.group(5).rstrip()
        after_loc = code_start + value_match.start(4)
        if re.search(r"(?<![\w.])" + name + r"\b", rest, re.U):
            return (
                "expected '=>' rather than ':' after a lambda's parameters (as in '" + name + " => " + (rest if not any(c in rest for c in unquotable_chars) else "...") + "')",
                after_loc,
            )
        elif re.match(r"(?:[^\W\d]\w*|\[[^\[\]]*\])\Z", rest, re.U) and (name[0].isdigit() or not is_class_name(rest)):
            return ("to put an item at the start of a list, use '[" + name + "] + " + rest + "' (or '::', for any iterable)", after_loc)
    return None


# a statement lambda without its '=>' (as group 1, with group 2 being its parameters or name)
stmt_lambda_params_re = lazy_regex(lambda_start_re + r"(?:(?:async|match|copyclosure)[ \t]+)*(def\b[ \t]*(\((?:[^()]|\([^()]*\))*\)|[^\W\d]\w*))[ \t]*\Z", re.U)
# a function with a name after a keyword that needs an expression, as in 'yield from def f():' (where 'yield def f():' is fine)
named_def_operand_re = lazy_regex(r"(?<![\w.])(yield[ \t]+from|await|or|and|not|in|is)[ \t]+(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+([^\W\d]\w*)[ \t]*[(\[]", re.U)
# several names where a lambda can start, as in 'map$(x y => x + y)' or Haskell's '\x y -> x + y'
juxtaposed_params_re = lazy_regex(lambda_start_re.replace("(?:", "(", 1) + r"(\\?[^\W\d]\w*(?:[ \t]+[^\W\d]\w*)+)[ \t]*\Z", re.U)
# the rest of the parameters of a statement lambda without parentheses around them, as in 'def x, y => x + y'
more_stmt_lambda_params_re = lazy_regex(r"((?:,[ \t]*[^\W\d]\w*[ \t]*)+)(?:=>|->)", re.U)
# a pattern-matching or async lambda without its 'def', as in 'match [x, y] => x' or 'async (x) => x'
lambda_without_def_re = lazy_regex(lambda_start_re + r"((match|async)[ \t]+(\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\]|[^\W\d]\w*))[ \t]*=>", re.U)
# functions from other languages with parentheses around their parameters, as in 'fn (x) => x' or 'function(x) { return x }'
foreign_lambda_re = lazy_regex(lambda_start_re + r"((?:function|func|fun|fn)[ \t]*(\([^()]*\))[ \t]*(=>|->|\{))", re.U)
# a conditional expression with its values in '{...}', as in 'if x { a } else { b }', up to and after the first one
before_if_braces_re = lazy_regex(lambda_start_re + r"(if)\b((?:(?!(?<![\w.])(?:if|then|else|for|lambda)\b)[^\n:])*[^\s:])[ \t]*\Z", re.U)
after_if_braces_re = lazy_regex(r"\{[^\n]*\}[ \t\x0c]*(?:else\b|[)\],]|\Z)")
# ML's 'let y = x in ...' in an expression (at the start of a statement, 'let y = x in xs' could just have an extra 'let')
before_let_in_re = lazy_regex(r"\S.*(?<![\w.])(let)[ \t]+(?:rec[ \t]+)?[^\W\d]\w*(?:[ \t]+[^\W\d]\w*)*[ \t]*\Z", re.U)


def foreign_expression_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for something in an expression that's written as in another language, as
    in 'map$(def (x): x + 1)', 'f(x: 1)', 'if x { a } else { b }', or 'x in not y', or None."""
    before = original[:endpoint]
    code_start, code = code_line_at(original, endpoint)
    code_before = original[code_start:endpoint]
    stripped_before, stripped_after = before.rstrip(" \t\x0c"), original[endpoint:].lstrip(" \t\x0c")
    after_loc = len(original) - len(stripped_after)
    open_index = unclosed_bracket(original, endpoint)

    # lambdas
    found = named_def_operand_re.search(code)
    if found and code_start + found.start() <= endpoint <= code_start + found.end():
        name = found.group(2)
        return (
            "a function in an expression can't have a name ("
            + ("define it before this, and then use 'yield from " + name + "(...)'" if found.group(1).startswith("yield") else "use a statement lambda, as in 'def (x) => x + 1'")
            + ")",
            code_start + found.start(2),
        )
    found = stmt_lambda_params_re.search(code_before)
    if found and re.match(r":(?![:=])|=(?![=>])", stripped_after) and "=>" not in original[after_loc:expression_end(original, after_loc)]:
        params = found.group(1)
        return (
            "use '=>' instead of '" + stripped_after[0] + "' after a statement lambda's parameters (as in 'def (x) => x + 1')",
            after_loc,
            (original[code_start + found.start(1):after_loc + 1], params + " =>") if not any(c in params for c in unquotable_chars) else None,
        )
    if found and not found.group(2).startswith("(") and stripped_after.startswith("("):
        return ("a function in an expression can't have a name (use a statement lambda, as in 'def (x) => x + 1')", code_start + found.start(2))
    more_params = more_stmt_lambda_params_re.match(stripped_after)
    if found and more_params and not found.group(2).startswith("("):
        params = found.group(2) + more_params.group(1).rstrip()
        return (
            "a statement lambda with more than one parameter needs parentheses around them (as in 'def (" + params + ") => ...')",
            code_start + found.start(2),
            ("def " + params, "def (" + params + ")"),
        )
    for found in lambda_without_def_re.finditer(code):
        if found.start(1) <= len(code_before) and found.group(3) not in hard_keywords:
            old, kwd, params = found.groups()
            if not params.startswith("("):
                params = "(" + params + ")"
            has_unquotable = any(c in params for c in unquotable_chars)
            return (
                ("a pattern-matching" if kwd == "match" else "an async") + " lambda is written with '" + kwd + " def' (as in '"
                + kwd + " def " + ("(...)" if has_unquotable else params) + " => ...')",
                code_start + found.start(1),
                None if has_unquotable else (old, kwd + " def " + params),
            )
    for found in foreign_lambda_re.finditer(code):
        if found.start(1) <= len(code_before):
            old, params, arrow = found.groups()
            if any(c in params for c in unquotable_chars):
                params = "(...)"
            message = "use '" + params + " => ...' instead of '" + re.match(r"\w+", old).group(0) + " " + params + " " + arrow + " ...'"
            if arrow == "{":
                return (message + " (or, for more than one statement, 'def " + params + " => ...; ...')", code_start + found.start(1))
            return (message, code_start + found.start(1), (old, params + " =>") if params in old else None)
    # (with a name, as in 'g = f(x) => 2')
    lambda_match = re.search(lambda_start_re + r"([^\W\d]\w*)[ \t]*(\([^()]*\))[ \t]*\Z", code_before, re.U)
    if lambda_match and stripped_after.startswith("=>") and lambda_match.group(1) not in hard_keywords + reserved_vars:
        params = lambda_match.group(2)
        can_quote = len(params) <= max_quoted_params_len and not any(c in params for c in unquotable_chars)
        return (
            "a lambda can't have a name (use '" + (params if can_quote else "(...)") + " => ...' instead of '" + lambda_match.group(1) + (params if can_quote else "(...)") + " => ...')",
            code_start + lambda_match.start(1),
            (code[lambda_match.start(1):lambda_match.end(2)], params) if can_quote else None,
        )
    found = juxtaposed_params_re.search(code_before)
    if (
        found and stripped_after.startswith(("=>", "->"))
        and not re.match(r"type\b", code)
        and not any(word in hard_keywords + reserved_vars + ("True", "False", "None") for word in found.group(2).split())
    ):
        names = found.group(2).lstrip("\\").split()
        as_params = "more than one parameter needs parentheses and commas (as in '(" + ", ".join(names) + ") => ...')"
        #  (after a pipe, there's more likely a function)
        after_pipe = found.group(1).startswith("|")
        as_arg = "a lambda that's an argument has to be in parentheses (as in '" + names[0] + ("$" if after_pipe else "") + "(" + ", ".join(names[1:]) + " => ...)')"
        if found.group(2).startswith("\\"):
            return ("a lambda with " + as_params, code_start + found.start(2))
        return (as_arg if after_pipe else "a lambda with " + as_params + ", and " + as_arg, code_start + found.start(2))
    value_def = value_def_re.match(code)
    if value_def and re.match(r"yield\b", stripped_after) and not code_before[value_def.end():].strip():
        return ("a 'yield' has to be in parentheses here (as in '(yield x)')", after_loc)
    found = before_let_in_re.match(code_before)
    if found and re.match(r"=(?![=>]).*(?<![\w.])in\b", stripped_after, re.U):
        return ("use 'where:' instead of 'let ... in ...' (as in 'x = y + 1 where:', followed by an indented block with 'y = 1')", code_start + found.start(1))

    # conditional expressions and blocks
    found = before_if_braces_re.search(code_before) if after_if_braces_re.match(stripped_after) else None
    if found:
        return ("a conditional expression looks like 'if cond then a else b' or 'a if cond else b', without any '{...}'", code_start + found.start(1))
    if re.match(r"elif\b", stripped_after) and re.search(r"(?<![\w.])if\b.*(?<![\w.])then\b", code_before, re.U):
        return ("use 'else if' instead of 'elif' in a conditional expression", after_loc, ("elif", "else if"))
    found = re.match(r"(?:if|elif|for|while|try|except)\b(.*?):(?!=)[ \t]*[^\s#].*[^\w.]\Z", code_before, re.U)
    if found and open_index is None and re.match(r"else\b", stripped_after) and not re.search(r"(?<![\w.])(?:if|for|lambda)\b", code_before[found.start(1):], re.U):
        return ("'else' has to start a new line, at the same indentation as the block it continues, and have a ':' after it", after_loc)
    if re.match(r"else[ \t]+\Z", code_before) and re.match(r"\w", stripped_after, re.U):
        if ":" in top_level_text(code).replace("::", "") and block_keyword_of(stripped_after) is None and not re.match(r"(?:do|then)\b", stripped_after):
            return ("an 'else' can't have a condition (use 'elif <cond>:' instead)", code_start, ("else", "elif"))
        return ("expected ':' after 'else'", code_start + len("else") - 1)
    message = header_guard_message(code, code_start) if open_index is None else None
    if message is not None:
        return message
    if re.match(r"case\b", stripped_after) and open_index is None and re.match(r"(?:(?:.*[^=!<>:])?=|return\b)?[ \t]*match\b.*:[ \t]*\Z", code_before):
        return ("each 'case' of a 'match' goes on its own line, in the indented block after 'match ...:'", after_loc)
    found = re.match(r"case[ \t]*[:=][ \t]*", code)
    if found and len(code_before) <= found.end():
        header = enclosing_header(original, endpoint)
        if header is not None and is_match_header(header[1]) or in_match_expr(original, endpoint):
            return ("expected a pattern after 'case' (use 'case _' to match anything)", code_start + len("case") - 1)

    # comprehensions (and loops)
    if stripped_after.startswith("<-") and re.search(r"(?<![\w.])for[ \t]+[^\n:=]*\Z", code_before):
        return ("use 'in' instead of '<-' after 'for' (as in 'for x in xs')", after_loc, ("<-", "in"))
    if (
        open_index is None
        and re.match(r"(?:async[ \t]+)?for\b[^\n]*[^\w.]in\b", stripped_after)
        and code_before.strip()
        and not code_before.rstrip().endswith((":", ";"))
    ):
        if re.match(r"(?:async[ \t]+)?for\b", code_before.lstrip(" \t" + indent_chars)) and ":" not in top_level_text(code_before):
            return ("a 'for' loop can only have one 'for ... in ...' (put a second one in an indented loop inside it)", after_loc)
        return ("a comprehension needs brackets around it (as in '[x * 2 for x in xs]', or, for a generator, '(x * 2 for x in xs)')", after_loc)
    if (
        open_index is not None
        and stripped_after.startswith(",")
        and comprehension_for_re.search(split_top_level(top_level_text(original[open_index + 1:endpoint]), ",")[-1])
    ):
        return (
            "expected 'for' or 'if' rather than ',' after a comprehension's 'for ... in ...'"
            " (as in '[(x, y) for x in xs for y in ys if x < y]')",
            after_loc,
        )
    if open_index is not None and re.match(r"for\b", stripped_after):
        items = original[open_index + 1:endpoint].strip(" \t\x0c")
        is_call = original[open_index] == "(" and re.search(r"[\w)\]}$]\Z", original[:open_index], re.U)
        if "," in top_level_text(items) and not is_call:
            can_quote = len(items) <= max_quoted_params_len and not any(c in items for c in unquotable_chars)
            return (
                "a comprehension can only have one thing before its 'for' (to make tuples, use parentheses, as in '(" + (items if can_quote else "k, v") + ") for ...')",
                open_index + 1,
                (items, "(" + items + ")") if can_quote else None,
            )

    # the arguments of a call in '{...}', as in Rust's 'Point { x: 1, y: 2 }' and Scala's 'xs.map { x => x + 1 }', and updates
    #  with 'with', as in F#'s '{ point with x = 1 }'
    found = re.search(r"(?<![\w.])([^\W\d][\w.]*)[ \t]*\Z", code_before, re.U)
    #  (where the parser stops before the name if there's no space after it)
    class_match = re.match(r"([A-Z]\w*)\{", stripped_after, re.U)
    if class_match and (not found or found.group(1) in hard_keywords) and class_match.group(1) not in ("True", "False", "None"):
        return ("the arguments of a call go in parentheses rather than '{...}' (as in '" + class_match.group(1) + "(...)')", after_loc + class_match.end(1))
    if found and stripped_after.startswith("{") and found.group(1) not in hard_keywords + reserved_vars + ("True", "False", "None") and block_keyword_of(code) is None:
        braces = original[after_loc:closing_bracket(original, after_loc + 1, len(original)) or len(original)]
        if "=>" in braces or found.group(1).split(".")[-1][:1].isupper():
            return (
                "the arguments of a call go in parentheses rather than '{...}' (as in '" + found.group(1) + ("$" if re.search(r"\|\*{0,2}>[ \t]*\Z", code_before[:found.start()]) else "") + "(...)')",
                after_loc,
            )
    update_match = re.match(r"with[ \t]*([({]?)[ \t]*([^\W\d]\w*)[ \t]*(=(?![=>])|:(?!=))[ \t]*", stripped_after, re.U)
    if update_match and (update_match.group(1) or update_match.group(3) == "="):
        updated_start = atom_start(stripped_before)
        updated, before_updated = stripped_before[updated_start:], original[code_start:updated_start].rstrip(" \t\x0c")
        if (
            updated and updated not in hard_keywords and re.match(r"[\w(]", updated, re.U)
            and block_keyword_of(code) is None and not re.search(r"(?<![\w.])(?:union|import|as)\Z", before_updated)
        ):
            value_start = after_loc + update_match.end()
            value = original[value_start:expression_end(original, value_start)].rstrip("}")
            if not value or len(value) > max_quoted_section_len or any(c in value for c in unquotable_chars):
                value = "..."
            return (
                "to get a copy of something with a field changed, use an update section (as in '"
                + (updated if len(updated) <= max_quoted_params_len and not any(c in updated for c in unquotable_chars) else "x")
                + " |> (." + update_match.group(2) + " = " + value + ")')",
                after_loc,
            )

    if re.match(r"!(?!=)", stripped_after) and re.search(r"(?<![\w.])matches\Z", stripped_before):
        return exclamation_pattern_message(stripped_after, after_loc)
    if re.match(r"!(?!=)", stripped_after) and re.search(r"[\w)\]]\Z", stripped_before, re.U):
        return ("a '!' can't come after a value", after_loc, ("!", ""))

    # a statement lambda with a ':' and no parameters, as in 'f = def:'
    no_params_match = re.search(r"([^\W\d]\w*)?[ \t]*(?:(?<![=!<>])=|=>|[(\[,]|(?<![\w.])return)[ \t\x0c]*(def)[ \t]*:\Z", stripped_before, re.U)
    if no_params_match and not (open_index is not None and original[open_index] == "{"):
        name = no_params_match.group(1) if stripped_before[no_params_match.end(1):no_params_match.start(2)].strip() == "=" and open_index is None else None
        return (
            "a statement lambda needs '()' and '=>' after its 'def' (as in 'def () => 1'; for a function with an indented block, use 'def " + (name or "f") + "():')",
            no_params_match.start(2),
        )

    # keyword arguments with a ':', as in 'f(x: 1)', and lambdas with one, as in 'map$(x: x + 1)'
    name_match = re.search(r"[(,][ \t\x0c]*([^\W\d]\w*)[ \t]*:\Z", stripped_before, re.U)
    if name_match and open_index is not None and original[open_index] == "(" and unclosed_bracket(original, name_match.start(1)) == open_index:
        name = name_match.group(1)
        func_match = re.search(r"([^\W\d][\w.]*\$?|[)\]]\$?)\Z", original[:open_index], re.U)
        value = original[after_loc:expression_end(original, after_loc)]
        # (with a type and a value, as in 'f(x: int = 1)')
        if func_match and func_match.group(1) not in hard_keywords + reserved_vars and not is_param_list(original, open_index) and re.match(r"[^\W\d][^=\n]*[^=\s<>!:]?[ \t]*=(?![=>])", value, re.U):
            return ("a keyword argument can't have a type annotation (as in '" + (func_match.group(1) if func_match.group(1)[0] not in ")]" else "f") + "(" + name + "=...)')", len(stripped_before) - 1)
        if (
            func_match and value
            and func_match.group(1) not in hard_keywords + reserved_vars
            and not re.search(r"=>|->", value)
            and not re.match(r"class\b", code)
            and not is_param_list(original, open_index)
            and not in_pattern(original, endpoint)
        ):
            func = func_match.group(1) if func_match.group(1)[0] not in ")]" else "f"
            can_quote = len(value) <= max_quoted_section_len and not any(c in value for c in unquotable_chars)
            if value != name and re.search(r"(?<![\w.])" + name + r"\b", value, re.U):
                return (
                    "expected '=>' rather than ':' after a lambda's parameters (as in '" + name + " => " + (value if can_quote else "...") + "')",
                    len(stripped_before) - 1,
                )
            return (
                "keyword arguments use '=' rather than ':' (as in '" + func + "(" + name + "=" + (value if can_quote else "...") + ")')",
                len(stripped_before) - 1,
                (original[name_match.start(1):after_loc], name + "="),
            )

    # operators
    found = re.search(r"(?<![\w.])(in|is[ \t]+not)[ \t]+\Z", before, re.U)
    word = "not" if found and found.group(1) == "in" else "in"
    if found and re.match(word + r"\b", stripped_after):
        old = found.group(1) + original[found.end(1):after_loc] + word
        return ("use 'not in' instead of '" + " ".join(old.split()) + "'", found.start(1), (old, "not in"))
    #  (with a type after it)
    if re.match(r"=>[ \t]*[(\[]*(?:" + "|".join(builtin_type_names) + r"|[A-Z]\w*)\b", stripped_after) and (
        re.match(r"type[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?[ \t]*=(?!=)", code_before, re.U)
        or open_index is None and re.match(r"[^\W\d][\w.]*[ \t]*:(?!=)[^=]*\Z", code_before, re.U) and block_keyword_of(code) is None
        or is_param_list(original, open_index) and re.search(r"[(,][ \t\x0c]*\*{0,2}[^\W\d]\w*[ \t]*:[^=:]*\Z", original[open_index:endpoint], re.U)
    ):
        return ("the type of a function uses '->' rather than '=>' (as in 'int -> str')", after_loc, ("=>", "->"))
    if stripped_after.startswith(")") and open_index is not None and re.match(r"\(\|(?!\))", original[open_index:]):
        return ("expected '|)' to end the lazy list that starts with '(|'", after_loc, (")", "|)"))
    if stripped_after.startswith("|)") and open_index is not None and re.match(r"\((?!\|)", original[open_index:]) and re.search(r"[\w)\]}" + unwrapper + r"]\Z", stripped_before, re.U):
        return ("expected '(|' to start the lazy list that ends with '|)'", open_index, ("(", "(|"))
    return None


# an assignment after the value of another one, as in 'x = 5 y = 6' or 'x = 5, y = 6'
second_assignment_re = lazy_regex(r"[^\W\d][\w.]*[ \t]*=(?![=>])[^=\n]*?([^\s=,][ \t]*,?)[ \t]+([^\W\d]\w*)[ \t]*\Z", re.U)
# the result of a pipe being assigned to, as in 'x |> f = y'
assigned_pipe_re = lazy_regex(r"[^=]*(?:\|\??\*{0,2}>|<\*{0,2}\??\|)[^=]*\Z")
# the start of a lambda up to the name in an assignment in its body, as in 'lambda x: y = 1'
lambda_assignment_re = lazy_regex(r"(?<![\w.])lambda\b([^:()\[\]{}]*):[ \t]*([^\W\d][\w.]*)[ \t]*\Z", re.U)


def namedtuple_without_values_message(original, endpoint):
    """Get (message, where it points) for an anonymous namedtuple with a type but no value for the item that the parser stopped in,
    as in 'x: (a: int, b: str)', or None."""
    open_index = unclosed_bracket(original, endpoint)
    while open_index is not None and original[open_index] != "(":
        open_index = unclosed_bracket(original, open_index)
    close_index = None if open_index is None else closing_bracket(original, open_index + 1, len(original))
    if close_index is None or is_param_list(original, open_index) or re.match(r"[ \t\x0c]*(?:->|=>)", original[close_index + 1:]):
        return None
    # (not if the parentheses are a call)
    prefix_match = re.search(r"([\w.]+|[)\]}$" + unwrapper + r"])\Z", original[:open_index].rstrip(" \t\x0c"), re.U)
    if prefix_match and (prefix_match.group(1) not in hard_keywords or prefix_match.group(1) == "def"):
        return None
    items = [item for item in split_top_level(original[open_index + 1:close_index], ",") if item.strip(" \t\x0c")]
    if len(items) < 2 and not is_in_type(original, open_index):
        return None
    item_start = open_index + 1
    for item in items:
        if not annotated_param_re.match(item) or re.match(r"[ \t\x0c]*\*", item):
            return None
        if not re.search(r"(?<![=!<>:])=(?![=>])", top_level_text(item)):
            name_loc = item_start + len(item) - len(item.lstrip(" \t\x0c"))
            return (
                "an anonymous namedtuple needs a value for every item, as in '(x=1, y=2)' (for a type with named fields, define a data type, as in 'data Point(x: int, y: int)')",
                name_loc,
            ) if name_loc <= endpoint else None
        item_start += len(item) + 1
    return None


def spread_message(original, loc, name=None, after=False):
    """Get (message, suggestion or None) for the JavaScript-style '...' at loc, where name is what it's before (or after, if after),
    if that can be shown."""
    open_index = unclosed_bracket(original, loc)
    open_bracket = None if open_index is None else original[open_index]
    item_start = 0 if open_index is None else len(original[:loc]) - len(split_top_level(original[open_index + 1:loc], ",")[-1])
    has_args = open_index is not None and re.search(r"[\w)\]}$" + unwrapper + r"]\Z", original[:open_index], re.U) and not before_bracket_keyword_re.search(original[:open_index])
    is_call = has_args and open_bracket == "("
    shown = (name or "xs") + "..." if after else "..." + (name or "xs")
    unpacked = ("**" if open_bracket == "{" else "*") + (name or "xs")
    use = "use '" + unpacked + "' instead of '" + shown + "'"
    # (it can also have a space in it, or be a single character)
    suggestion = (shown, unpacked) if name and original.startswith(shown, loc - len(name) if after else loc) else None
    close_index = None if open_index is None else closing_bracket(original, open_index + 1, len(original))
    if (
        open_bracket is None
        or has_args and open_bracket == "["
        or not after and original[item_start:loc].strip(" \t\x0c\n")
        # (something in parentheses, rather than a tuple)
        or open_bracket == "(" and not is_call and close_index is not None and "," not in top_level_text(original[open_index + 1:close_index])
    ):
        return "'...' can't be called" + (", as in '" + shown + "'" if name else "") + " (to unpack something, use '*" + (name or "xs") + "' in a call, list, or tuple)", None
    if is_call:
        return use + " to pass all the items of an iterable as arguments (or '**" + (name or "xs") + "' for keyword arguments)", suggestion
    elif open_bracket == "{":
        return use + " to include the items of another dict (or '*" + (name or "xs") + "' for the items of an iterable in a set)", suggestion
    else:
        return use + " to include the items of another iterable", suggestion


# a keyword that what's in the bracket after it isn't the arguments of a call of
before_bracket_keyword_re = lazy_regex(r"(?<![\w.])(?:" + "|".join(hard_keywords) + r")[ \t\x0c]*\Z", re.U)


def other_mistake_message(original, endpoint):
    """Get (message, where it points[, suggestion]) for a likely mistake that nothing else has explained, as in 'f await x',
    '[x if x > 0 for x in xs]', or 'import .x', or None."""
    before = original[:endpoint]
    stripped_before, stripped_after = before.rstrip(" \t\x0c"), original[endpoint:].lstrip(" \t\x0c")
    after_loc = len(original) - len(stripped_after)
    has_space_before = len(stripped_before) < after_loc
    code_start, code = code_line_at(original, endpoint)
    code_before = original[code_start:endpoint]
    open_index = unclosed_bracket(original, endpoint)
    open_bracket = original[open_index] if open_index is not None else None
    # (what's before the parser stopped in the item that it stopped in)
    item_before = split_top_level(top_level_text(original[open_index + 1:endpoint]), ",")[-1] if open_index is not None else top_level_text(code_before)

    # definitions
    found = re.match(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+([^\W\d][\w.]*)[ \t]*\(", code, re.U)
    if found and open_index is None and stripped_before.endswith(")") and opening_bracket(original, len(stripped_before) - 1) == code_start + found.end() - 1 and stripped_after.startswith("["):
        return ("type parameters go before a function's parameters (as in 'def " + found.group(1) + "[T](x: T)')", after_loc)
    found = re.match(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+([" + re.escape(op_chars) + r"]+)[ \t]*\(", code)
    if found and endpoint <= code_start + found.end():
        op = found.group(1)
        return ("the name of an operator function goes in parentheses (as in 'def (" + op + ")(x, y)'" + ("" if op in known_ops else ", after declaring it with 'operator " + op + "'") + ")", code_start + found.start(1))
    found = re.match(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def\b[^\n]*\)[ \t]*->[ \t]*([^\W\d][^,()\n]*)\Z", code_before, re.U)
    if found and open_index is None and stripped_after.startswith(","):
        return ("expected just one type after '->' (for a tuple type, use '(" + found.group(1).strip() + "; ...)')", after_loc)
    if re.match(r"case\b[ \t]*[^\s:=][^\n]*\Z", code_before) and open_index is None and has_space_before and re.match(r"(?:" + "|".join(simple_statement_keywords) + r")\b", stripped_after):
        return ("expected ':' after the case's pattern", len(stripped_before))
    found = re.match(r"type[ \t]*(\[[^\[\]]*\])[ \t]+([^\W\d]\w*)[ \t]*=(?!=)", code, re.U)
    if found:
        return ("type parameters go after a type alias's name (as in 'type " + found.group(2) + found.group(1) + " = ...')", code_start + found.start(1))
    found = re.match(r"type[ \t]+([^\W\d]\w*(?:\[[^\[\]]*\])?)[ \t]*(:)(?:\Z|(?![:=]))", code, re.U)
    if found and (found.end() == len(code) or endpoint <= code_start + found.end()):
        return ("expected '=' rather than ':' in a 'type' statement (as in 'type " + found.group(1) + " = int')", code_start + found.start(2))
    if re.match(r"class[ \t]+[^\W\d]\w*[ \t]+\Z", code_before, re.U) and re.match(r"[^\W\d]", stripped_after, re.U):
        return ("expected '(' or ':' after the class's name", code_start + re.match(r"class[ \t]+\w+", code, re.U).end())
    if re.match(r"yield[ \t]+def[ \t]+[^\W\d][^\n]*\)\Z", code, re.U) and code_start + len(code) == len(stripped_before):
        return ("expected '=' or ':' after the function's parameters", len(stripped_before))
    found = re.match(r"(class)[ \t]+[^\W\d]\w*[^\n]*\)\Z|(data)[ \t]+[^\W\d]\w*[^\n]*[^\w.]from[ \t]+[^\n]*[\w)\]]\Z", code_before.rstrip(" \t"), re.U)
    if found and open_index is None and has_space_before and re.match(r"[^\W\d]", stripped_after, re.U) and ":" not in top_level_text(code_before):
        return ("expected ':' after the " + ("class" if found.group(1) else "data type") + "'s base classes", len(stripped_before))

    if open_bracket == "(" and is_param_list(original, open_index):
        found = re.match(r"[ \t\x0c]*((?:\*\*?[ \t]*)?[^\W\d]\w*)[ \t]*\Z", item_before, re.U)
        if found and stripped_after.startswith("*"):
            if found.group(1).startswith("*"):
                return ("expected ',' or ')' after the parameter '" + found.group(1) + "'", after_loc)
            stars = re.match(r"\*+", stripped_after).group(0)
            return ("the '" + stars + "' of a parameter goes before its name (as in '" + stars + found.group(1) + "')", after_loc)
        if found and re.match(r"=(?![=>])", stripped_after) and found.group(1).startswith("*"):
            return ("a parameter with a '*' can't have a default value", after_loc)
        if found and stripped_after.startswith("..") and "*" not in found.group(1):
            return ("use '*" + found.group(1) + "' instead of '" + found.group(1) + "...' for any number of arguments", after_loc)

    # (something like 'f(args...)')
    if open_index is not None and not in_pattern(original, endpoint) and not is_in_type(original, endpoint):
        found = re.match(r"[ \t\x0c]*((?:[^\W\d]\w*\.)*[^\W\d]\w*)[ \t\x0c]*\Z", item_before, re.U)
        # (not a type like 'tuple[int...]')
        is_subscript = open_bracket == "[" and re.search(r"[\w)\]}]\Z", original[:open_index], re.U)
        if found and not is_subscript and re.match(r"(?:\.\.\.|\u2026)[ \t\x0c]*[,)\]}]", stripped_after):
            message, suggestion = spread_message(original, after_loc, found.group(1), after=True)
            return (message, after_loc, suggestion)
        # (or like '[...f(x)]', where the parser can also get past the '...')
        item_loc = endpoint - len(item_before.lstrip(" \t\x0c\n"))
        found = re.match(r"(?:\.\.\.|\u2026)(?=([^\W\d]\w*)[\w.]*[(\[])", original[item_loc:], re.U)
        if found and not is_subscript and found.group(1) not in hard_keywords:
            spread = split_top_level(original[item_loc + len(found.group(0)):closing_bracket(original, open_index + 1, len(original)) or len(original)], ",")[0]
            spread = spread.strip(" \t\x0c\n")
            message, suggestion = spread_message(original, item_loc, None if any(c in spread for c in unquotable_chars) else spread)
            return (message, item_loc, suggestion)

    # imports
    found = re.match(r"import[ \t]*(\.+)[ \t]*([^\W\d]\w*)?", code, re.U)
    if found and (endpoint <= code_start + found.end()):
        return ("relative imports need 'from' (as in 'from " + found.group(1) + " import " + (found.group(2) or "x") + "')", code_start + found.start(1))
    # (an operator that's already been declared has been replaced with its name)
    declared_op = custom_op_var + r"(?:_U[0-9a-f]+)+"
    if re.match(r"(?:lazy[ \t]+)?import[ \t]+operator[ \t]*\Z", code_before) and (stripped_after[:1] in op_chars or re.match("`" + declared_op + "`", stripped_after)):
        return ("custom operators are imported from a module (as in 'from <module> import operator " + strip_comment(code[len(code_before):]).strip() + "')", after_loc)
    found = re.match(r"\([ \t]*([^\s\w()\[\]{},]+|" + declared_op + r")[ \t]*\)", stripped_after)
    if found and re.match(r"(?:lazy[ \t]+)?from\b[^\n]*[^\w.]import\b[^\n]*(?<![\w.])operator[ \t]*\Z", code_before):
        return ("a custom operator is imported without parentheses (as in 'import operator " + found.group(1) + "')", after_loc, found.group(0, 1))
    if stripped_after.startswith(".") and re.match(r"(?:lazy[ \t]+)?(?:import|from)\b", code):
        if re.search(r"(?<![\w.])as[ \t]+[^\W\d]\w*\Z", code_before, re.U):
            return ("expected just a name after 'as' (without any '.')", after_loc)
        found = re.match(r"((?:lazy[ \t]+)?from[ \t]+)([\w.]+)[ \t]+import[ \t]+([^\W\d]\w*)\Z", code_before, re.U)
        if found:
            return ("what's imported can't have a '.' in it (use 'from " + found.group(2) + ("" if found.group(2).endswith(".") else ".") + found.group(3) + " import ...')", after_loc)

    if re.match(r"(?:lazy[ \t]+)?from[ \t]+(?:\.*[^\W\d][\w.]*|\.+)\Z", code, re.U):
        return ("expected 'import' after the module in 'from ... import ...'", code_start + len(code))

    # statements
    found = re.match(r"raise[ \t]+(from)\b", code)
    if found and endpoint <= code_start + found.end():
        return ("expected an exception between 'raise' and 'from'", code_start + found.start(1))
    found = re.match(r"from\b[ \t]*", stripped_after)
    if found and stripped_before.endswith(")"):
        args_start = opening_bracket(original, len(stripped_before) - 1)
        if args_start is not None and re.search(r"\([ \t]*raise[ \t]*\)[ \t]*\Z", original[:args_start]):
            cause_start = after_loc + found.end()
            cause = original[cause_start:expression_end(original, cause_start)]
            args = original[args_start + 1:len(stripped_before) - 1]
            is_simple = cause.strip() and args.strip() and not re.search(r",[ \t]*\Z", args)
            return (
                "'(raise)' takes what caused the exception as its second argument, rather than after a 'from' (as in '(raise)(<exception>, <cause>)')",
                after_loc,
            ) + ((((original[len(stripped_before) - 1:cause_start] + cause), ", " + cause + ")"),) if is_simple else ())
    if re.match(r"del\b", code) and open_index is None:
        if has_space_before and re.search(r"[\w)\]]\Z", stripped_before, re.U) and re.match(r"(?!(?:" + "|".join(hard_keywords) + r")\b)[^\W\d]", stripped_after, re.U):
            return ("expected ',' between what to delete", len(stripped_before))
        if re.search(r"[)\w][ \t]*\Z", code_before, re.U) and (not stripped_after or stripped_after[0] in "\n,;#"):
            return ("'del' can only delete a name, an attribute, or an item (as in 'del xs[0]')", code_start + re.match(r"del[ \t]*", code).end())
    if re.match(r"(?:async[ \t]+)?with\b", code) and open_index is None and stripped_after.startswith(("->", "=>")):
        return ("use 'as' instead of '" + stripped_after[:2] + "' to give what a 'with' opens a name", after_loc, (stripped_after[:2], "as"))
    if re.match(r"@[ \t]*[\w.]+", code) and open_index is None and has_space_before and re.match(r"=(?!=)", stripped_after):
        return ("a decorator has to come right before a 'def' or 'class'", code_start)

    # 'final' and 'lazy' somewhere that they don't mean anything, as in 'x = final 5'
    found = re.search(r"(?:\A|[=(\[{,:]|(?<![\w.])(?:return|yield))[ \t\x0c]*(final|lazy)[ \t]+(?=[\w(\[{" + strwrapper + r"-])", code, re.U)
    if found and found.end() <= len(code_before) + 1 <= found.end() + len(re.match(r"\w*", code[found.end():], re.U).group(0)) + 1 and code[:found.end()].strip() not in ("lazy", "final class"):
        kwd = found.group(1)
        assigned = re.match(r"([^\W\d]\w*)[ \t]*=[ \t]*\Z", code[:found.start(1)], re.U)
        value = code[found.end():]
        can_quote = len(value) <= max_quoted_section_len and not any(c in value for c in unquotable_chars)
        return (
            "'final' goes before the name of a variable, not before its value (as in 'final " + (assigned.group(1) if assigned else "x") + " = " + (value if assigned and can_quote else "1") + "')"
            if kwd == "final" else "'lazy' is only for imports (as in 'lazy import json'); to put off evaluating something, use a function (as in '=> x')",
            code_start + found.start(1),
        )

    # a type annotation on the name that a 'with' or 'for' assigns to, as in 'with f() as x: int:' or 'for x: int in xs:'
    found = re.match(r"(?:async[ \t]+)?(?:(with)\b.*[^\w.]as|(for))[ \t]+([^\W\d]\w*)[ \t]*(:)[ \t]*([^\W\d][\w.]*(?:\[.*\])?)[ \t]*(?(1):\Z|in\b)", code, re.U)
    if found and not any(c in found.group(5) for c in unquotable_chars):
        return (
            "the name that a '" + (found.group(1) or found.group(2)) + "' block assigns to can't have a type annotation (put it on a line before the block, as in '"
            + found.group(3) + ": " + found.group(5) + "')",
            code_start + found.start(4),
        )

    #  (or in a call, as in 'f(final x)')
    for found in re.finditer(r"[(,][ \t\x0c]*(final)[ \t]+[^\W\d]\w*[ \t\x0c]*[),=]", code, re.U):
        call_open = unclosed_bracket(original, code_start + found.start(1))
        if (
            code_start + found.start(1) < endpoint
            and call_open is not None
            and original[call_open] == "("
            and not is_param_list(original, call_open)
            and re.search(r"[\w)\]$]\Z", original[:call_open], re.U)
        ):
            return ("'final' is only for variables where they're assigned to (as in 'final x = 1'), and parameters, not for arguments", code_start + found.start(1))

    # 'type' before a value rather than a type, as in 'type 5'
    if re.search(r"(?<![\w.])type[ \t]+\Z", before, re.U):
        found = re.match(r"\d[\w.]*", stripped_after)
        if found:
            return ("expected a type after 'type' (to get what type a value has, use 'type(" + found.group(0) + ")')", after_loc)

    # a type parameter with two ':'s, as in 'class A[T: int: str]:'
    found = re.match(r"(?:[^\W\d]\w*[ \t]+)*?(?:def|class|data|union|type)[ \t]+[^\W\d]\w*[ \t]*\[", code, re.U)
    if found:
        param_start = code_start + found.end()
        params_end = closing_bracket(original, param_start, len(original))
        for param in split_top_level(original[param_start:params_end], ",") if params_end is not None else ():
            colons = list(re.finditer(r"(?<!:):(?![:=])", top_level_text(param)))
            if len(colons) > 1 and param_start + colons[1].start() < endpoint and not re.search(r"(?<![\w.])lambda\b", param):
                return (
                    "expected ',' or ']' after the type parameter's bound, not another ':' (for a default, use '=', as in '[T: int = bool]')",
                    param_start + colons[1].start(),
                )
            param_start += len(param) + 1

    # an anonymous namedtuple with types instead of values, as in 'def f() -> (x: int, y: int):'
    message_and_loc = namedtuple_without_values_message(original, endpoint)
    if message_and_loc is not None:
        return message_and_loc

    # assignments
    if re.match(r"=(?![=>])", stripped_after):
        #  (a second '=', as in 'type Pair[T = int = str] = int' or 'f(x=1=2)')
        if open_bracket in ("(", "[") and re.search(r"(?<![=!<>:+\-*/%@&|^~.?])=(?![=>])", item_before):
            if open_bracket == "[":
                what = "type parameter's default" if named_type_param_header_re.search(original[:open_index]) else None
            elif is_param_list(original, open_index):
                what = "parameter's default value"
            else:
                what = "keyword argument's value" if re.search(r"[\w)\]$]\Z", original[:open_index], re.U) else None
            if what is not None:
                return (
                    "expected ',' or '" + ("]" if open_bracket == "[" else ")") + "' after the " + what + ", not another '='"
                    + (" (to check for equality, use '==')" if open_bracket == "(" else ""),
                    after_loc,
                )
        if open_bracket == "{" and re.search(r"(?:[^\W\d]\w*|" + strwrapper + r"\d+" + unwrapper + r")\Z", stripped_before, re.U) and not re.search(r":(?!=)", item_before):
            return ("a dict's items use ':' rather than '=' (as in '{\"a\": 1}', or 'dict(a=1)')", after_loc)
        found = re.match(r"([^\W\d]\w*(?:-[^\W\d]\w*)+)[ \t]*\Z", code_before, re.U)
        if found and not any(word in hard_keywords for word in found.group(1).split("-")):
            return ("names can't have '-' in them (use '_', as in '" + found.group(1).replace("-", "_") + "')", code_start + found.group(1).index("-"), (found.group(1), found.group(1).replace("-", "_")))
        if re.match(r"\d\w*[^\W\d]\w*[ \t]*\Z", code_before, re.U):
            return ("names can't start with a digit", code_start)
        if open_index is None:
            found = re.match(r"((?:[^\W\d]\w*|\)|\])(?:\.[^\W\d]\w*|\[[^\[\]]*\])+)[ \t]*(`[^`]*`)[ \t]*\Z", code_before, re.U)
            if found and not any(c in found.group(0) for c in unquotable_chars):
                target, func = found.groups()
                return ("a backtick call has no in-place version (use '" + target + " = " + target + " " + func + " ...')", after_loc)
            found = lambda_assignment_re.search(code_before)
            if found:
                return (lambda_stmt_message(("(" + found.group(1).strip() + ")") if found.group(1).strip() else "", found.group(2) + " ="), code_start + found.start(2))
            if assigned_pipe_re.match(item_before) and block_keyword_of(code) is None:
                return ("the result of a pipe can't be assigned to (to give it a name, put the name first, as in 'y = x |> f')", after_loc)
            found = second_assignment_re.match(code_before)
            if found and not re.search(r"(?<![\w.])(?:lambda|if|else|for|in|is|and|or|not)\Z", code_before[:found.start(2)].rstrip(), re.U):
                return (
                    "expected ';' or a new line before '" + found.group(2) + " = ...'"
                    + (" (to assign to several names at once, put them all first, as in 'x, y = 1, 2')" if found.group(1).endswith(",") else ""),
                    code_start + found.end(1) - (1 if found.group(1).endswith(",") else 0),
                )
    found = re.search(r"(?<![\w.])(and|or|not|in|is)[ \t]*(?==(?![=>]))", code_before + stripped_after[:1])
    if found:
        return ("expected an expression after '" + found.group(1) + "'", code_start + found.end(1))
    found = re.match(r"\([ \t]*([^\W\d]\w*[ \t]*:(?![=:])[^()=\n]*)\Z", code_before, re.U)
    if found and re.match(r"\)[ \t]*=(?![=>])", stripped_after) and not any(c in found.group(1) for c in unquotable_chars):
        return ("a variable with a type annotation can't be in parentheses (as in '" + found.group(1).strip() + " = ...')", code_start)

    #  (a type alias with a default for one of its type parameters, but without the type that it's an alias of)
    found = re.match(r"type[ \t]+([^\W\d]\w*)[ \t]*\[", code, re.U)
    if found and closing_bracket(code, found.end(), len(code)) == len(code) - 1:
        second_default = re.search(r"\A[^,]*?(?<![=!<>])=(?![=>])[^,]*?(?<![=!<>])(=)(?![=>])", top_level_text(code[found.end():-1]))
        if second_default:
            return ("expected ',' or ']' after the type parameter's default, not another '='", code_start + found.end() + second_default.start(1))
        return ("expected '=' and a type after the type alias's type parameters (as in 'type " + found.group(1) + "[T] = list[T]')", code_start + len(code))

    # comprehensions
    if open_index is not None:
        if re.match(r"(?:async[ \t]+)?for\b", stripped_after):
            found = None
            for found in re.finditer(r"(?<![\w.])(if|else)\b", item_before):
                pass
            if found is not None and found.group(1) == "if" and item_before[:found.start()].strip():
                return (
                    "expected 'else' after 'if' (to leave items out of a comprehension, put the 'if' at its end, as in '[x for x in xs if x > 0]')",
                    open_index + 1 + original[open_index + 1:endpoint].rindex("if"),
                )
        if re.match(r"else\b", stripped_after) and comprehension_for_re.search(item_before):
            return ("a comprehension can't have an 'else' at its end (to choose between two values for each item, put 'a if cond else b' before the 'for')", after_loc)
        if stripped_after.startswith("*") and re.search(r"(?<![\w.])for\b[^\n]*[^\w.]in\Z", item_before.rstrip()):
            return ("a 'for' loops over just one iterable, without a '*'", after_loc)
        if re.search(r"[^\w.]async[ \t]+\Z", code_before) and re.search(r"[ \t\x0c]in\b", original[after_loc:closing_bracket(original, after_loc, len(original)) or len(original)]):
            return ("expected 'for' after 'async'", after_loc)

    # dicts and sets
    if open_bracket == "{":
        found = re.search(r"[,{][ \t\x0c]*:\Z", stripped_before)
        if found:
            return ("expected a key before ':'", len(stripped_before) - 1)
        if stripped_after.startswith("**") and stripped_before.endswith(",") and not in_pattern_or_params(original, endpoint):
            return (mixed_braces_error, after_loc)
        # (a '*' after 'key: value' items, where after other items it would be fine)
        found = re.match(r"\*(?!\*)(?:[ \t]*([^\W\d][\w.]*)[ \t\x0c\n]*(?=[,}]))?", stripped_after, re.U)
        if found and stripped_before.endswith(","):
            dict_pattern = destructuring_text_at(original, endpoint)
            if dict_pattern is not None:
                message = brace_pattern_message(original, dict_pattern[0], dict_pattern[0] + len(dict_pattern[1]))
                if message is not None:
                    return message
            return ("a dict can't have a '*' in it (to include all the items of another dict, use '**" + (found.group(1) or "...") + "')", after_loc)
        if stripped_after.startswith("**") and stripped_before.endswith(":"):
            return ("'**' can't come after a key (to include all the items of another dict, put it on its own, as in '{**d, \"a\": 1}')", after_loc)
        if stripped_after.startswith(":") and item_before.strip().startswith("*") and not item_before.strip().startswith("**"):
            return ("a starred expression can't be a dict's key", len(before) - len(item_before.lstrip(" \t\x0c")))
        found = re.search(r"(?<![\w.])([sSmM])\Z", original[:open_index], re.U)
        if found and (stripped_after.startswith(":") or stripped_before.endswith(":")):
            kind = "set" if found.group(1).lower() == "s" else "multiset"
            return ("a " + kind + " can't have 'key: value' items (for a dict, leave off the '" + found.group(1) + "')", open_index - 1)

    # indexes and slices
    if open_bracket == "[" and re.search(r"[\w)\]}$" + unwrapper + r"]\Z", original[:open_index], re.U):
        if len(split_top_level(re.sub(r"::", ": ", item_before).replace(":=", "  "), ":")) > 3 and not re.search(r"(?<![\w.])lambda\b", item_before):
            return ("a slice can only have two ':'s (as in 'xs[start:stop:step]')", after_loc if stripped_after.startswith(":") else len(stripped_before) - 1)
        if original[:open_index].endswith("$") and stripped_after.startswith(","):
            return ("'$[...]' takes just one index or slice (as in 'xs$[0]' or 'xs$[1:5]')", after_loc)

    # sections, attributes, and placeholders
    found = re.search(r"\([ \t]*((?:" + "|".join(re.escape(op) for op in binary_only_ops) + r"|\*\*|[-+*]))[ \t]*\.\Z", before)
    if found and stripped_after.startswith(")"):
        op = found.group(1)
        return ("expected an expression before '" + op + "' (for a function that takes both operands, use '(" + op + ")')", found.start(1))
    if stripped_before.endswith(".") and re.search(r"[\w)\]}" + unwrapper + r"]\.\Z", stripped_before, re.U) and not re.search(r"(?<![\w.])\d+\.\Z", stripped_before):
        if re.match(strwrapper, stripped_after):
            return ("expected an attribute name after '.' (to get the attribute with the name in a string, use 'getattr(x, name)')", after_loc)
        if stripped_after.startswith("?"):
            return ("use '?.' instead of '.?' (as in 'x?.y')", len(stripped_before) - 1, (".?", "?."))
        if stripped_after[:1] in ("{", ")", "]", "}", ",", ";"):
            return ("expected an attribute name after '.'", after_loc)
    found = re.search(r"(?<![\w.])(\d+)\.([^\W\d]\w*)\Z", before, re.U)
    if found and re.match(r"[(\[]", original[endpoint:]):
        return ("to get an attribute of a number, put the number in parentheses (as in '(" + found.group(1) + ")." + found.group(2) + "')", found.start(1), (found.group(0), "(" + found.group(1) + ")." + found.group(2)))
    found = re.search(r"(?<![\w.])(\d[\d_.]*)([^\W\d]\w*)\Z", before, re.U)
    if found and re.match(r"[(\[]", original[endpoint:]):
        return ("expected an operator between '" + found.group(1) + "' and '" + found.group(2) + bracket_contents_names[original[endpoint]] + "' (only a name can be multiplied by the number right before it, as in '2x')", found.start(2))
    if stripped_after.startswith("$") and (name_position_re.search(stripped_before) or not code_before.strip()):
        if re.match(r"\$[^\W\d]", stripped_after, re.U):
            return ("names can't start with '$' (partial application has it after the function, as in 'f$(x)')", after_loc)
        return ("expected a function before '$' (for partial application, as in 'f$(x)')", after_loc)
    if open_bracket == "(" and original[:open_index].endswith("$") and re.search(r"[(,][ \t\x0c]*\?\Z", stripped_before) and re.match(r"[\w(\[{" + strwrapper + "]", stripped_after, re.U):
        return ("expected ',' after '?', which stands for a whole argument (as in 'f$(?, x)')", len(stripped_before))
    found = re.search(r"[\[{,][ \t\x0c]*(\*\*?)[ \t\x0c]*(?=[)\]}])", original[line_bounds(original, endpoint)[0]:])
    if found and found.start(1) >= 0 and line_bounds(original, endpoint)[0] + found.start(1) <= endpoint:
        return ("expected an expression after '" + found.group(1) + "'", line_bounds(original, endpoint)[0] + found.end(1))

    # conditional expressions and operators
    if re.match(r"elif\b", stripped_after) and re.search(r"[\w)\]}" + unwrapper + r"][ \t\x0c]+if\b", item_before, re.U):
        return ("use 'else' instead of 'elif' in a conditional expression (as in 'a if x else b if y else c')", after_loc)
    if re.match(r"not\b", stripped_after) and re.search(r"(?<![\w.])is[ \t]+not\Z", stripped_before):
        return ("'not' appears twice in a row", after_loc, ("not not", "not"))

    # quotes inside of a string, as in '"say "hi""'
    if stripped_before.endswith(unwrapper) and not has_space_before and re.match(r"\w[^\n" + strwrapper + r"]*" + strwrapper, stripped_after, re.U):
        return ("expected an operator after the string (to have quotes in a string, put a '\\' before them, or use the other kind of quotes around it)", after_loc)

    # a string with a prefix that doesn't exist, as in 'z"abc"'
    found = re.match(r"([A-Za-z]{1,3})" + strwrapper, stripped_after)
    if found and not re.search(r"\w\Z", before, re.U) and found.group(1) not in hard_keywords:
        return ("strings can't have the prefix '" + found.group(1) + "'", after_loc)

    # lambdas
    if re.search(r"(?<![\w.])lambda[ \t]+[^:()\[\]{}]*\w[ \t]+\Z", code_before, re.U) and re.match(r"(?!where\b)[^\W\d]\w*[ \t]*[,:=]|\*", stripped_after, re.U):
        return ("expected ',' between the lambda's parameters", len(stripped_before))
    found = re.match(r"print[ \t]+([^\W\d]\w*)[ \t]*\Z", code_before, re.U)
    if found and stripped_after.startswith(("=>", "->")):
        return ("a lambda that's an argument has to be in parentheses (as in 'print(" + found.group(1) + " " + stripped_after[:2] + " ...)')", code_start + found.start(1))

    if re.match(r"=>[ \t\x0c]*[^\s#]", stripped_after) and re.search(r"[\w)\]" + unwrapper + r"]\Z", stripped_before, re.U):
        params = stripped_before[atom_start(stripped_before):]
        if open_bracket == "{" and not item_before.strip()[:-len(params)].strip():
            return ("a dict's items use ':' rather than '=>' (as in '{\"a\": 1}')", after_loc)
        if params in hard_keywords + ("None", "True", "False"):
            return None
        #  (an operator function definition, as in 'def x `op` y => x')
        if re.match(r"(?:(?:" + "|".join(def_modifiers) + r")[ \t]+)*def[ \t]+[^\W\d(]", code_before, re.U) and open_index is None and "=" not in code_before:
            return ("use '=' instead of '=>' in an assignment function ('def x `f` y = ...')", after_loc, ("=>", "="))
        if re.match(r"[^\W\d]\w*\Z", params, re.U):
            return ("a lambda here has to be in parentheses (as in '(" + params + " => ...)')", len(stripped_before) - len(params))
        is_const = re.match(r"\d|" + strwrapper, params)
        return (
            "a lambda's parameters have to be names (as in 'x => x + 1')"
            + (", unless it's a statement lambda, which can match patterns (as in 'def (" + (params if params[0].isdigit() else "\"a\"") + ") => ...')" if is_const else ""),
            len(stripped_before) - len(params),
        )

    # a missing '.' between a call and a method, as in 'x.strip()lower()'
    found = re.search(r"[)\]]([^\W\d]\w*)\Z", before, re.U)
    if found and re.match(r"[(\[]", original[endpoint:]) and found.group(1) not in hard_keywords + reserved_vars:
        first = before[atom_start(before[:found.start(1)]):found.start(1)]
        if re.match(r"[\w(\[{]", first, re.U):
            return ("expected '.' or an operator between '" + show_atom(first) + "' and '" + found.group(1) + bracket_contents_names[original[endpoint]] + "'", found.start(1))

    # 'await' and lambdas as arguments in implicit function application, as in 'str await f(x)'
    found = re.match(r"await\b|lambda\b", stripped_after)
    if found and has_space_before:
        func = stripped_before[atom_start(stripped_before):]
        if func and re.match(r"[\w(\[{" + strwrapper + "]", func, re.U) and (func == "print" or func not in juxtaposed_exclude_words):
            if not re.match(r"[^\W\d][\w.]*\Z", func, re.U):
                return ("expected an operator before '" + found.group(0) + "'", len(stripped_before))
            after_pipe = re.search(r"\|\??\*{0,2}>[ \t\x0c]*\Z", stripped_before[:-len(func)])
            arg = original[after_loc:expression_end(original, after_loc)] if found.group(0) == "await" else re.match(r"[^:\n]*", stripped_after).group(0) + ": ..."
            if len(arg) > max_quoted_params_len or any(c in arg for c in unquotable_chars) or re.search(r"[<|>]", arg):
                arg = found.group(0) + " ..."
            return (
                ("a lambda" if found.group(0) == "lambda" else "an 'await'") + " that's an argument has to be in parentheses (as in '"
                + func + ("$" if after_pipe else "") + "(" + arg + ")')",
                after_loc,
            )
    return None


match_after_for_message = "'match' goes before 'for', as in 'match for (a, b) in xs'"


# where a pattern can start in another one
pattern_start_re_str = r"(?:\A|[(\[{,|:]|(?<![\w.])(?:and|or|not))[ \t\x0c]*"
# an operator function as a pattern (as group 1), as in 'case (+):'
operator_pattern_re = lazy_regex(pattern_start_re_str + r"(\([ \t]*([" + re.escape(op_chars) + r"]+)[ \t]*\))[ \t\x0c]*(?=[)\]},|:]|(?:and|or|as)\b|\Z)", re.U)
# an 'as' after a pattern (as group 1) followed by a pattern other than just a name, or a dotted name (as group 2)
pattern_after_as_re = lazy_regex(
    r"(?<=[^,=:|+\-(\[{])[ \t\x0c]+(as)(?:[ \t\x0c]*[(\[{]|[ \t\x0c]+[^\W\d][\w.]*[(\[{]|[ \t\x0c]+([^\W\d]\w*(?:\.[^\W\d]\w*)+)(?![\w.(\[{]))",
    re.U,
)
# an '==' pattern (with its value as group 1) followed by an operator (as group 2) that can't be in a pattern, with the same spaces on both sides of it
equality_op_re = lazy_regex(
    pattern_start_re_str + r"==[ \t]*([\w.]+(?:\([^()\n]*\)|\[[^\[\]\n]*\]|\.\w+)*)(?:[ \t]+(\?\?|//?|%|-|<<|>>|\|>)[ \t]+|(\?\?|//?|%|-|<<|>>|\|>))(?=[\w(\[" + strwrapper + r"])",
    re.U,
)


# the 'in' (as group 1) after the pattern of a 'matches' test, up to where the parser stopped, as in '(x matches [a] in xs'
matches_in_re = lazy_regex(
    r"(?<![\w.])matches[ \t]+(?:(?!(?:and|or|if|else|for|in)\b)[^,:;=]|==)*(?<!\w)(?<!not )(in)\b(?:(?!(?:and|or|if|else|for)\b)[^,:;=])*\Z",
    re.U,
)


# what ends before the function of a view pattern
before_view_re = lazy_regex(r".*(?:[,:]|(?<![|<?*])\|(?![|?*>])|(?<![\w.])(?:and|or|not|in)\b)", re.U | re.S)
# an operator in the function of a view pattern, which can only be in parentheses (other than a '-' or '~' before the function)
view_operator_re = lazy_regex(r"(?<=\S)[ \t\x0c]*(?:[-+*/%@&^|<>`\u2026]|\.\.|=|\?\?|\$(?![(\[]))|(?<![\w.])(?:is|if|matches|lambda|await)\b", re.U)


def unparenthesized_view_message(original, start, end, endpoint):
    """Get (message, where it points, suggestion) for a view pattern that the parser got to in the pattern at original[start:end] with a
    function that needs parentheses, as in 'case [f ..> g -> x]:', or None."""
    for arrow_match in re.finditer(r"->", original[start:end]):
        arrow_loc = start + arrow_match.start()
        open_index = unclosed_bracket(original, arrow_loc)
        item_start = start if open_index is None else max(start, open_index + 1)
        before = original[item_start:arrow_loc]
        before_match = before_view_re.match(top_level_text(before))
        func = before[0 if before_match is None else before_match.end():]
        func_loc = arrow_loc - len(func.lstrip(" \t\x0c"))
        func = func.strip(" \t\x0c")
        if func_loc > endpoint:
            break
        if func and view_operator_re.search(top_level_text(func)) and not is_in_type(original, arrow_loc):
            shown = None if any(c in func for c in unquotable_chars) else func
            return (
                "the function of a view pattern needs parentheses around it if there are any operators in it (as in '(" + (shown or "f ..> g") + ") -> ...')",
                func_loc,
                None if shown is None else (shown, "(" + shown + ")"),
            )
    return None


def misplaced_pattern_syntax_message(original, endpoint):
    """Get (message, where it points) for something in or around a pattern that can't be there, as in 'case A(x) as B(y):',
    'case (|):', 'match x in xs as y:', or 'for x in xs where x > 0:', or for the pattern in 'type((a, b): (int; int)) -> int',
    or None."""
    after = original[endpoint:]
    stripped_after = after.lstrip(" \t\x0c")
    after_loc = len(original) - len(stripped_after)
    code_start, code = code_line_at(original, endpoint)
    code_before = original[code_start:endpoint]
    open_index = unclosed_bracket(original, endpoint)
    top_before = top_level_text(code_before)

    if open_index is None and re.search(r"[\w)\]}" + unwrapper + r"][ \t\x0c]*\Z", code_before, re.U):
        # (the parser only stops at one of these once what's before it is a whole header)
        if re.match(r"where[ \t]+[^\s:=]", stripped_after) and re.match(r"(?:async[ \t]+)?for\b.*[^\w.]in\b.*[^\w.]\Z", top_before, re.U):
            return (
                "a 'for' loop can't have a 'where' in its header"
                #  (but not for a 'where' that's meant to define something, as in 'for x in xs where xs = [1]:')
                + ("" if plain_assign_eq_re.search(top_level_text(original[after_loc:line_bounds(original, endpoint)[1]])) else (
                    " (put an 'if' statement in the loop, or loop over a comprehension, as in 'for x in [x for x in xs if x > 0]:')"
                )),
                after_loc,
            )
        match_in = re.match(r"match[ \t(\[{].*?[^\w.](in)\b.*[^\w.]\Z", top_before, re.U)
        if match_in and re.match(r"as\b", stripped_after):
            return (
                "the value after the 'in' of a 'match <pattern> in <value>' can't be given a name with 'as' (put the 'as' in the pattern, as in"
                + " 'match (<pattern> as <name>) in <value>:')",
                after_loc,
            )
    # (what's between the 'matches' and the 'in' has to be just the pattern)
    item_before = top_before if open_index is None else top_level_text(original[open_index + 1:endpoint])
    #  (in parentheses, the parser only stops after the value after the 'in')
    matches_in = matches_in_re.search(item_before + (" " * (after_loc - endpoint) + "in" if re.match(r"in\b", stripped_after) else ""))
    if matches_in and not re.search(r"(?<![\w.])for\b", item_before, re.U):
        return (
            "expected just a pattern after 'matches', without an 'in' (use '<value> matches <pattern>', or a 'match <pattern> in <value>:' block)",
            endpoint - len(item_before) + matches_in.start(1),
        )

    # assigning to 'f$', which is valid on its own
    if open_index is None and re.match(r"[^\W\d][\w.]*\$[ \t]*\Z", code_before, re.U) and re.match(r"=(?![=>])", stripped_after):
        name = code_before.strip(" \t$")
        return (
            "can't assign to '" + name + "$' (a '$' after a name is for partial application, as in '" + name + "$(x)', or indexing an iterator, as in '" + name + "$[0]')",
            code_start + code_before.index("$"),
        )

    # the parameters of a type(...) signature
    type_match = re.match(r"type[ \t]*\(", code)
    if type_match and in_case_def(original, endpoint) and open_index == code_start + type_match.end() - 1:
        param_start = open_index + 1 + top_level_text(original[open_index + 1:endpoint]).rfind(",") + 1
        close_index = closing_bracket(original, open_index + 1, len(original))
        param = "" if close_index is None else split_top_level(original[param_start:close_index], ",")[0]
        param_loc = param_start + len(param) - len(param.lstrip(" \t\x0c"))
        if re.match(r"[ \t\x0c]*(?:[^\W\d][\w.]*[ \t]*)?[(\[{]", param, re.U) and endpoint <= param_loc + len(param.split("(")[0].strip()) + 1:
            return (
                "the parameters of a type signature in a 'case def' have to be names, not patterns (as in 'type(pair: (int; str)) -> int', which can go with"
                + " a 'case((a, b)) = ...')",
                param_loc,
            )

    pattern = pattern_text_at(original, endpoint)
    if pattern is None or pattern[2] is None:
        pattern = destructuring_text_at(original, endpoint) or pattern
    if pattern is None:
        return None
    start, text, header = pattern
    stopped = endpoint - start

    for found in pattern_after_as_re.finditer(text):
        if found.start(1) <= stopped <= found.end():
            if found.group(2):
                return ("expected just a name after the 'as' in a pattern, without a '.'", start + found.start(2))
            return (
                "expected just a name after the 'as' in a pattern (to match two patterns against the same value, use 'and', as in '<pattern> and <pattern>')",
                start + found.start(1),
            )
    if header is None:
        return None
    view_message = unparenthesized_view_message(original, start, start + len(text), endpoint)
    if view_message is not None:
        return view_message
    for found in equality_op_re.finditer(text):
        # (after a 'match', the parser can go on past the pattern, since what's after it could be just a value)
        if found.end(1) <= stopped and (stopped <= found.end() or header == "match"):
            op = found.group(2) or found.group(3)
            return (
                "the value of a '==' pattern needs parentheses around it if it has a '" + op + "' in it (as in '==("
                + ("..." if any(c in found.group(1) for c in unquotable_chars) else found.group(1)) + " " + op + " ...)')",
                start + found.start(2 if found.group(2) else 3),
            )
    for found in operator_pattern_re.finditer(text):
        if found.start(1) <= stopped and found.group(2) in operand_ops:
            op_func = "(" + found.group(2) + ")"
            return ("an operator function can't be a pattern (to check for equality with it, use '==" + op_func + "')", start + found.start(1))
    # (but not a view pattern whose function is a lambda without any parameters, as in '(-> f) -> x')
    arrow_match = re.match(r"([ \t(]*)->", text)
    if arrow_match:
        close_index = closing_bracket(text, text.find("(") + 1, len(text)) if "(" in arrow_match.group(1) else None
        if close_index is None or not re.search(r"->", text[close_index:]):
            return ("expected a function before the '->' of a view pattern (as in '(f) -> x')", start + arrow_match.end(1))
    return None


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

    # an arrow or a pipe with a space in it, as in 'x - > x' (where the parser stops before the '>', or, after a function's
    #  parameters, before the '-')
    spaced_op_match = re.compile(r"(?<![<>=!:*/%@&|^+.?~-])([-=|])[ \t]+>(?![=>.*|?])").search(original, max(line_start, len(stripped_before) - 1), line_end)
    if spaced_op_match and spaced_op_match.start() <= endpoint:
        op = spaced_op_match.group(1) + ">"
        return ("'" + op + "' can't have a space in it", spaced_op_match.start(), (spaced_op_match.group(0), op))

    # names for the parameters of a function type, as in 'x: (a: int) -> int', or a 'case def' signature on its own
    message_and_loc = (
        type_signature_message(original, endpoint)
        or starred_function_type_message(original, endpoint)
        or function_type_message(original, endpoint)
        or function_type_in_union_message(original, endpoint)
    )
    if message_and_loc is not None:
        return message_and_loc

    # a statement lambda without parentheses around its parameters, as in 'def x or y => x'
    message = unparenthesized_params_message(original, endpoint)
    if message is not None:
        return message

    # part of a pattern that's missing, as in 'case x or:', and a pattern after the end of the one of a 'matches' test, as in
    #  'x matches A(y) or data B(y)'
    message = missing_pattern_part_message(original, endpoint) or matches_then_pattern_message(original, endpoint)
    if message is not None:
        return message

    # syntax from other languages, as in Haskell's 'case x of', OCaml's 'fun x -> x', or '// comment'
    message = other_language_message(original, endpoint) or foreign_code_message(original, endpoint) or foreign_idiom_message(original, endpoint)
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

    # a 'where:' in brackets or on a line of its own that isn't lined up with a match expression, a match expression in another
    #  expression, and one that's missing its ':'
    message = (
        bracketed_where_message(original, endpoint)
        or missing_where_item_message(original, endpoint)
        or block_where_message(original, endpoint)
        or comma_where_message(original, endpoint)
        or misplaced_where_message(original, endpoint)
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

    # case patterns from other languages: a type and a name, as in 'case int n:', and a type annotation, as in 'case n: int:'
    #  (or in a match expression's case, as in 'case int n = <result>')
    case_line = strip_comment(strip_line(original[line_bounds(original, endpoint)[0]:line_bounds(original, endpoint)[1]])).rstrip()
    case_equals = case_equals_index(case_line)
    if case_equals is not None:
        case_match = re.match(r"case[ \t]+(.*?)[ \t]*\Z", case_line[:case_equals])
    else:
        #  (with its block after its ':', or a statement, as in 'case n: int: pass')
        case_match = re.match(r"case[ \t]+(.*):\Z", case_line)
        if not case_match:
            case_match = re.match(r"case[ \t]+([^\W\d]\w*[ \t]*:[ \t]*([^\W\d][\w.:]*)):[ \t]+", case_line, re.U)
            if case_match and (
                endpoint > (line_loc_of(original, endpoint) or 0) + case_match.end()
                or not (cons_pattern_re.match(case_match.group(1)) or is_class_name(case_match.group(2)))
            ):
                case_match = None
    if case_match:
        pattern = case_match.group(1)
        message = cons_pattern_message(pattern.strip())
        if message is not None:
            return (message, False)
        typed_match = re.match(r"(?!_[ \t])([^\W\d][\w.]*)[ \t]+([^\W\d]\w*)[ \t]*\Z", pattern, re.U)
        if typed_match and not any(word in hard_keywords + pattern_soft_keywords for word in typed_match.groups()):
            message, instance_pattern = typed_pattern_message(*typed_match.groups())
            return (message, False, (typed_match.group(0), instance_pattern))
        annotated_match = re.match(r"([^\W\d]\w*)[ \t]*:[ \t]*([^\W\d][\w.]*)[ \t]*\Z", pattern, re.U)
        if annotated_match:
            name, cls = annotated_match.groups()
            instance_pattern = class_instance_pattern(cls, name)
            return (
                "patterns can't have type annotations (use '" + instance_pattern + "' to match an instance of '" + cls + "' and call it '" + name + "')",
                False,
                (annotated_match.group(0), instance_pattern),
            )

    # a type's arguments in '<...>', as in 'x: List<int>', and anything else that can't be in a pattern, as in 'case x > 5:',
    #  'case [x, ...rest]:', or 'case Point { x, y }:', and a 'when' guard, as in 'case n when n > 0:'
    message = angle_type_args_message(original, endpoint) or foreign_pattern_message(original, endpoint)
    if message is not None:
        return message

    # a match expression's case lined up with the line its 'match' is on, rather than in its 'match' block, as in a
    #  'case _ = <result>' after its other cases
    if case_equals is not None and not in_match_expr(original, endpoint):
        line_indent = indentation_of(full_line)
        for _, prev_line in previous_lines(original, endpoint):
            if indentation_of(prev_line) <= line_indent:
                if indentation_of(prev_line) == line_indent and match_expr_header_re.search(strip_comment(strip_line(prev_line))):
                    return ("the cases of a match expression go inside its 'match' block, at the same indentation as its other 'case's", True)
                break

    # Haskell's '(x:rest) = xs', and JavaScript's '{a: b} = xs'
    message = foreign_destructuring_message(original, endpoint)
    if message is not None:
        return message

    # a type annotation on a parameter of a pattern-matching function, as in 'match def f(x: int) = x'
    message = annotated_pattern_param_message(original, endpoint)
    if message is not None:
        return message

    # type parameters on a data type with patterns as its fields, as in 'match data D[T](x: T, int() as n)'
    message = pattern_data_type_params_message(original, endpoint)
    if message is not None:
        return message

    # a guard in the middle of the arguments of a 'case def' case or a pattern-matching function, as in
    #  'case(n if n < 0, io) = n', rather than after the last one
    message = misplaced_guard_message(original, endpoint)
    if message is not None:
        return message

    # a type like 'int[]?' outside of a type annotation, where 'int[]' is an implicit partial, as in
    #  'TypedDict("A", {"x": int[]?})' (one like 'int?' does parse there, so for that, see item_handle)
    stripped_before = original[:endpoint].rstrip(" \t\x0c")
    if (
        re.match(r"[ \t\x0c]*\?(?![ \t\x0c]*[?(\[.$])", original[endpoint:])
        and re.search(r"[\w)\]" + unwrapper + r"]\$?\[[ \t\x0c]*\]\Z", stripped_before, re.U)
    ):
        message = "a type outside of a type annotation needs 'type' before it"
        type_match = re.search(r"(?<![\w.)\]])[^\W\d][\w.]*(?:\$?\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\])+\Z", stripped_before, re.U)
        if type_match is None or any(c in type_match.group(0) for c in "\x0c" + strwrapper + unwrapper):
            return (message + ", as in 'type int[]?'", endpoint)
        type_code = original[type_match.start():original.index("?", endpoint) + 1]
        return (message + " ('type " + type_code + "')", endpoint, (type_code, "type " + type_code))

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
        # (or in a method call that's an implicit partial, as in '.f(1, ?)')
        method_match = re.search(r"(?:\.[^\W\d]\w*)+[ \t]*\Z", original[:open_index], re.U) if open_index is not None and original[open_index] == "(" else None
        if method_match and not expr_end_re.search(original, 0, method_match.start()):
            method = method_match.group(0).strip()
            return (
                "'?' can only be a placeholder in partial application, which the implicit partial '" + method + "(...)' isn't"
                " (use a lambda instead, as in '(obj, arg) => obj" + method + "(..., arg)')",
                endpoint,
            )

    # a union whose header is wrong, as in 'union Shape' without its ':' or 'union Shape(Base):', or any other definition
    #  that's written as in another language or in the wrong order, as in 'struct Point(x, y)' or 'def match f(x) = x'
    message_and_loc = (
        union_header_message(original, endpoint)
        or union_block_message(original, endpoint)
        or foreign_definition_message(original, endpoint)
    )
    if message_and_loc is not None:
        return message_and_loc

    # a 'case data' without its 'data', as in 'case Shape:' followed by 'case Circle(r: float)', which is a union
    message_and_loc = missing_case_data_message(original, endpoint)
    if message_and_loc is not None:
        return message_and_loc

    # the body of a function or the first line of a block written as in another language, as in 'x => { return x }' or
    #  'if x then:'
    message = (
        foreign_block_message(original, endpoint)
        or misplaced_block_message(original, endpoint, get_ln)
        or range_slice_message(original, endpoint)
        or misread_syntax_message(original, endpoint)
        #  (or a lambda without parentheses after an operator, as in 'a or b => c')
        or lambda_operand_message(original, endpoint)
    )
    if message is not None:
        return message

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
                message = multiple_updates_message(original, endpoint)
                if message is not None:
                    return message
                message = "';' separates statements, so it can't go inside parentheses"
                # (a tuple type in an expression, as in 'cast((int; str), x)')
                close_index = closing_bracket(original, open_index + 1, len(original))
                if (
                    close_index is not None
                    and not re.search(r"[\w)\]]\Z", before[:open_index])
                    and all(
                        re.match(r"\s*(?:\.\.\.|[^\W\d][\w.]*(?:\[[^\[\]]*\]|\?)*)\s*\Z", item, re.U)
                        for item in top_level_text(original[open_index + 1:close_index]).split(";")
                    )
                ):
                    message += " (a tuple type needs a 'type' before it outside of annotations, as in 'type (int; str)')"
                return (message, endpoint + len(after) - len(stripped_after))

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
        r"(\([^()]*\)|[^\W\d]\w*)[ \t]*=>[ \t\x0c]*([^\W\d]\w*(?:\.[^\W\d]\w*|\[[^\[\]]*\])*)[ \t]*(" + augmented_ops + r")?\Z",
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
        target = lambda_assign_match.group(2)
        assignment = ("..." if any(c in target for c in unquotable_chars) else target) + " " + (lambda_assign_match.group(3) or assign_op_match.group(1) or "") + "="
        arrow_end = before.index("=>", lambda_assign_match.end(1)) + 2
        return (
            lambda_stmt_message(params, assignment),
            lambda_assign_match.start(1),
            (original[lambda_assign_match.start(1):arrow_end], "def " + params + " =>"),
        )

    # an assignment function that ends with a block, as in 'def f(n) =' followed by 'if n == 0:' and 'else:' blocks,
    #  rather than with an expression for it to return (where the parser stops at the end of the function, rather than at
    #  the end of a line with a mistake in it, as in 'assert n <')
    if re.match(r"[ \t\n]*(?:" + closeindent + r"|\Z)", after) and re.search(r"[\n" + closeindent + r"][ \t]*\Z", before):
        last_loc = code_end(before) - 1
        child = None
        header = enclosing_header(original, last_loc) if last_loc >= 0 else None
        while header is not None and not assign_def_header_re.match(strip_comment(strip_line(header[1]))):
            child = header
            header = enclosing_header(original, header[0])
        block_match = re.match(r"(?:async[ \t]+)?(" + match_block_kwds + r"|if|elif|else|for|while|with|try|except|finally|match)\b", strip_line(child[1])) if header is not None and child is not None else None
        else_loc = child[0] + len(child[1]) - len(strip_line(child[1])) if block_match and block_match.group(1) == "else" else None
        # (a definition, as in 'def g(y):', 'match def g(y):', or 'class A:', which is likely what was meant to be returned)
        defn_match = final_definition_re.match(strip_line(child[1])) if header is not None and child is not None else None
        if defn_match:
            return (
                "an assignment function has to end with an expression for it to return, not a '" + defn_match.group(1)
                + "' block (to return " + defn_match.group(2) + ", end with '" + defn_match.group(2) + "' on a line of its own)",
                child[0] + len(child[1]) - len(strip_line(child[1])),
            )
        #  (a statement that ends with a 'match <value>:' or 'where:' block, as in 'return match y:' or 'x = y where:')
        assign_match = assigned_target_re.match(strip_line(child[1])) if header is not None and child is not None and not block_match else None
        if assign_match:
            target = assign_match.group(1)
            return (
                "an assignment function has to end with an expression for it to return, not an assignment"
                + (" (to return " + target + ", end with '" + target + "' on a line of its own)" if not any(c in target for c in unquotable_chars) else ""),
                child[0] + len(child[1]) - len(strip_line(child[1])),
            )
        if header is not None and child is not None and re.match(r"return\b", strip_line(child[1])):
            return (assign_def_return_message, child[0] + len(child[1]) - len(strip_line(child[1])), ("return ", ""))
        #  (pointing at where the statement starts, as in its 'if', rather than at its last clause, as in its 'else')
        if block_match and block_match.group(1) in ("elif", "else", "except", "finally"):
            child_indent = indentation_of(child[1])
            for start, line in previous_lines(original, child[0]):
                if indentation_of(line) < child_indent:
                    break
                if indentation_of(line) == child_indent:
                    child = start, line
                    block_match = re.match(r"(" + match_block_kwds + r"|if|elif|else|for|while|with|try|except|finally|match)\b", strip_line(line))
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

    # an operator function without its own parentheses, as in 'reduce(+, xs)', 'f(x, and)', or 'f(key=+)'
    lone_op_message = lone_operator_message(original, endpoint)
    if lone_op_message is not None:
        return lone_op_message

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
    section_dot_message = (
        unary_op_section_message(original, endpoint)
        or misused_section_dot_message(original, endpoint)
        or unparenthesized_left_section_message(original, endpoint)
        or unparenthesized_infix_in_section_message(original, endpoint)
    )
    if section_dot_message is not None:
        return section_dot_message
    #  (and any other operator that has to come after an expression, as in 'x => < 0', 'x + /y', or '=> **2')
    op_match = binary_only_op_re.match(stripped_after)
    if op_match and expression_start_re.search(before) and not re.match(r"[ \t]*[)\]}]", stripped_after[op_match.end():]):
        op = op_match.group(1) or op_match.group(2)
        prev_op = next((prev_op for prev_op in operand_ops if prev_op != "=" and stripped_before.endswith(prev_op)), None)
        if prev_op is not None:
            #  (or another language's operator, as in 'f >=> g')
            if before.endswith(prev_op) and after.startswith(op) and prev_op + op in other_language_op_hints:
                return unknown_op_message(original, endpoint)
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
        while header is not None and not re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def\b", strip_line(header[1])):
            header = enclosing_header(original, header[0])
        if header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+[^\W\d]\w*[ \t]*\([ \t]*self\b", strip_line(header[1]), re.U):
            return ("expected an object before '" + attr + "' (as in 'self" + attr + "')", line_loc_of(original, endpoint), (attr, "self" + attr))
        return ("expected an object before '" + attr + "' (to set an attribute, use 'obj" + attr + " = ...')", line_loc_of(original, endpoint))

    # any other assignment to an implicit partial, as in 'obj |> .x = 1' (an update section without its parentheses)
    #  or '(.m().x = 1)' (an update section with a method call in its path)
    message = update_path_message(original, endpoint) or update_colon_message(original, endpoint)
    if message is not None:
        return message

    # an operator right before 'where', as in 'x = a + where:'
    where_match = re.search(r"(\S)[ \t]+where[ \t]*:[ \t]*\Z", strip_comment(stripped_before))
    if where_match:
        #  (or the '=' of a function or a case, as if it were the '= where:' of an assignment)
        code = strip_line(line_before)
        case_equals = case_equals_index(code)
        if re.search(r"(?<![=!<>:])=[ \t]*where[ \t]*:\Z", strip_comment(code)) and (
            assign_def_header_re.match(code[:code.rfind("=") + 1])
            or case_equals is not None and case_equals == code.rfind("=")
        ):
            return (
                "'= where:' is only for an assignment (for a function or a case, use an indented block right after the '=', which"
                + " ends with the result too)",
                len(stripped_before) - len(code[code.rfind("="):].lstrip("= \t")),
            )
        # (one with its block on the same line)
        if where_match.group(1) == "=" and re.match(r"[^\s#]", stripped_after) and re.search(r"(?<![=!<>:+\-*/%@&|^~.?])=[ \t]*where[ \t]*:\Z", strip_comment(code)):
            return (
                "what's after '= where:' goes in an indented block on the lines after it, which ends with the value to assign",
                line_loc_of(original, endpoint),
            )
        message = missing_operand_message(stripped_before[:where_match.end(1)])
        if message is not None:
            return (message, where_match.end(1) - 1)

    # a variable's ':' without a type annotation at the end of a line, as in 'x:' in a class body
    if (
        re.match(r"[^\W\d][\w.]*[ \t]*:\Z", strip_comment(line_before))
        and not strip_comment(stripped_after.split("\n", 1)[0])
        and not continued_on_next_line_re.match(original[line_end:])
        and block_keyword_of(full_line) is None
        and not re.match(r"lambda\b", line_before)
    ):
        return ("expected a type annotation after ':'", len(stripped_before) - 1)

    # 'lazy' without 'import' or 'from', as in 'lazy json'
    if re.match(r"lazy[ \t]+\Z", line_before) and re.match(r"(?!import\b|from\b)[^\W\d]", stripped_after, re.U) and not re.search(r"(?:^|[^\w.])import\b", original[endpoint:line_end], re.U):
        return ("expected 'import' (or 'from') after 'lazy' (as in 'lazy import json')", len(stripped_before))

    # a type alias without '=', as in 'type IntList list[int]'
    type_alias_match = re.match(r"(type[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?)[ \t]+\Z", line_before, re.U)
    if type_alias_match and not re.match(r"=(?![=>])|\Z", stripped_after):
        return ("expected '=' after '" + type_alias_match.group(1) + "'", len(stripped_before))
    #  (or of a tuple that isn't in parentheses, as in 'type Pair = int, str')
    type_tuple_match = re.match(r"(type[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?[ \t]*=)(?![=>])[ \t]*([^\n]*)", strip_comment(strip_line(full_line)), re.U)
    if type_tuple_match:
        types = [part.strip(" \t\x0c" + indent_chars) for part in split_at_top_level(type_tuple_match.group(2), ",")[0]]
        if len(types) > 1 and all(types) and not any(c in "".join(types) for c in unquotable_chars + ":="):
            return (
                "expected one type after '=' in a 'type' statement (for a tuple type, use '(" + "; ".join(types) + ")')",
                original.index(",", line_start + full_line.index("=")),
            )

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
        # (type parameters on the left of an infix or operator function definition, as in 'def [T](x: T) <+> (y: T) = x')
        infix_name_match = re.match(
            r"[^\[]*def[ \t]*\[[^\]]*\][ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]*(`[ \t]*[^\W\d]\w*[ \t]*`|[^\w\s()\[\]{},:;'\"`#\\=]+)[ \t]*(?:\(|[^\W\d])",
            stripped_line,
            re.U,
        )
        if infix_name_match and infix_name_match.group(1) != "->":
            name = infix_name_match.group(1)
            name = name.strip("` \t") if name.startswith("`") else name
            if name.startswith(custom_op_var) or not re.match(r"\w", name, re.U):
                name = "(" + name + ")"
            return ("type parameters go after a function's name, so its parameters all have to as well (as in 'def " + name + "[T](x: T, y: T)')", False)
        return ("expected a function name after 'def'", False)
    if re.match(r"case[ \t]+data[ \t]*[:\[]", stripped_line):
        return ("expected a name after 'data'", False)
    if re.match(r"class[ \t]*[\[(:]", stripped_line):
        return ("expected a class name after 'class'", False)

    # an infix function definition with all of its parameters after its name, as in 'def `to`(a, b):'
    infix_def_match = re.match(
        r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+(`[ \t]*([^\W\d][\w.]*)[ \t]*`)[ \t]*\(",
        stripped_line,
        re.U,
    )
    if infix_def_match:
        def_loc = line_loc_of(original, endpoint)
        params_loc = def_loc + infix_def_match.end()
        close_index = closing_bracket(original, params_loc, len(original))
        # (it can have one parameter after its name, which is then its only one)
        if close_index is not None and "," in top_level_text(original[params_loc:close_index]):
            name = infix_def_match.group(2)
            if name.startswith(custom_op_var):
                return (
                    "the parameters of an operator go on both sides of it (as in 'def (a) `" + name + "` (b)'), or else it goes in parentheses (as in 'def (`" + name + "`)(a, b)')",
                    def_loc + infix_def_match.start(1),
                )
            return (
                "the parameters of an infix function go on both sides of its name (as in 'def (a) `" + name + "` (b)'), or, for the usual"
                + " kind of definition, leave out the '`'s, since any function can be called with them (as in 'def " + name + "(a, b)')",
                def_loc + infix_def_match.start(1),
            )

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
            return (
                "a function's return type goes after its parameters (as in 'def " + two_names_match.group(2) + "(...) -> " + return_type + ":'), not before its name",
                type_loc,
            )
        return ("expected '(' after the function's name '" + type_or_name + "'", type_loc)

    # a 'case def' or 'case data' without ':' after its name, as in 'case def f' followed by its cases
    case_def_match = re.match(r"((?:(?:async|addpattern|copyclosure|recursive)[ \t]+)*case[ \t]+(?:def|data)[ \t]+[^\W\d]\w*(?:[ \t]*\[[^\[\]]*\])?)[ \t]*\Z", strip_comment(stripped_line), re.U)
    if case_def_match:
        case_def_header = case_def_match.group(1)
        return (
            "expected ':' after '" + case_def_header + "'",
            line_start + full_line.index(case_def_header) + len(case_def_header),
            (case_def_header, case_def_header + ":"),
        )

    # 'def' without parameters, as in 'def f = 1'
    name_match = re.match(r"((?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+([^\W\d]\w*)(?:[ \t]*\[[^\[\]]*\])?)[ \t]*\Z", line_before, re.U)
    if name_match and re.match(r"=(?![=>])|:", stripped_after):
        #  (or, if its block is made of 'case' and 'type' lines, 'case' before the 'def', as in 'def f:' followed by
        #   'case(0) = 1')
        if stripped_after.startswith(":") and not name_match.group(1).startswith("case"):
            body_match = re.match(r":[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*\n+" + openindent + r"[ \t]*(case|type)[ \t]*\(", stripped_after)
            if body_match:
                def_start = line_loc_of(original, endpoint)
                is_match = name_match.group(1).startswith("match")
                if def_start is None:
                    def_start = False
                elif not is_match:
                    def_start += name_match.group(1).index("def")
                return (
                    "expected 'case' " + ("rather than 'match' " if is_match else "") + "before 'def' (a function made of 'case(...) = ...' lines looks like 'case def " + name_match.group(2) + ":')",
                    def_start,
                    ("match def", "case def") if is_match else ("def " + name_match.group(2), "case def " + name_match.group(2)),
                )
        example = "def " + name_match.group(2) + ("() = ..." if stripped_after.startswith("=") else "():")
        return (
            "expected parameters after the function name (as in '" + example + "')",
            len(stripped_before),
            (name_match.group(1), name_match.group(1) + "()"),
        )
    #  (or ':', as in 'def f' followed by an indented block)
    if name_match and not strip_comment(stripped_after.split("\n", 1)[0]) and continued_on_next_line_re.match(original[line_end:]):
        return (
            "expected parameters and ':' after the function name (as in 'def " + name_match.group(2) + "():')",
            len(stripped_before),
            (name_match.group(1), name_match.group(1) + "():"),
        )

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
        re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+" + def_signature + r"[ \t]+\Z", line_before, re.U)
        and re.match(r"[^\s=:{]", stripped_after)
        and not stripped_after.startswith("->")
    ):
        return ("expected '=' or ':' after the function's parameters", len(stripped_before))

    # a return type annotation with no '=' or ':' after it, as in 'def f(x) -> int ...'
    if (
        re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+" + def_signature + r"[ \t]*->[ \t]*[^\W\d][\w.]*(?:\[[^\]]*\])?[ \t]+\Z", line_before, re.U)
        and re.match(r"\.\.\.|[^\s=:{\[.]", stripped_after)
    ):
        return ("expected '=' or ':' after the return type annotation", len(stripped_before))

    arrow_lambda_message = lambda_in_arrow_stmt_lambda_message(original, endpoint)
    if arrow_lambda_message is not None:
        return arrow_lambda_message
    return_type_message = lambda_with_return_type_message(original, endpoint)
    if return_type_message is not None:
        return return_type_message

    # a statement lambda without '=>', as in 'def (x) print(x)', or without '->' before its return type annotation, as
    #  in 'def (x) int => x'
    #  (but not at the start of a statement, where it's an operator function definition, as in 'def (x) <+> (y) = ...')
    #  (unless the operator is one that can't be defined, as in 'def (x) or (y) => x')
    lambda_match = (
        re.search(r"(?:[=(\[{,:]|=>|[^\w.](?:return|yield|in|else|and|or|not))[ \t\x0c]*def[ \t]*\((?:[^()]|\([^()]*\))*\)", full_line, re.U)
        or re.match(r"[" + indent_chars + r" \t]*def[ \t]*\((?:[^()]|\([^()]*\))*\)(?=[ \t]*or\b[^=\n]*=>)", full_line)
    )
    if lambda_match and line_start + lambda_match.end() <= endpoint:
        rest = full_line[lambda_match.end():]
        stripped_rest = rest.lstrip(" \t\x0c")
        if stripped_rest.startswith("->"):
            type_match = re.match(r"->[ \t]*[^\W\d][\w.]*(?:\[[^\]]*\])?[ \t]+(?=\w)", stripped_rest, re.U)
            if type_match:
                return (
                    "expected '=>' after the statement lambda's return type annotation",
                    line_start + lambda_match.end() + len(rest) - len(stripped_rest) + len(type_match.group(0).rstrip(" \t")),
                )
        elif stripped_rest.startswith("=>") or not re.match(r"[^\s=:]", stripped_rest):
            pass
        elif rest != stripped_rest:
            return_type_match = re.match(r"([^\W\d][\w.]*)(?:\[[^\]]*\])?[ \t]*=>", stripped_rest, re.U)
            if return_type_match:
                return_type = return_type_match.group(1)
                return (
                    "expected '->' before the return type annotation",
                    line_start + lambda_match.end() + len(rest) - len(stripped_rest),
                    (return_type, "-> " + return_type),
                )
            return (
                "expected '=>' after the statement lambda's parameters"
                + (" (which all go in the same parentheses, as in 'def (<pattern> or <pattern>) => ...')" if re.match(r"or[ \t]*\(|or\b[^=]*=>", stripped_rest) else ""),
                line_start + lambda_match.end(),
            )

    # an implicit partial without an attribute, as in 'x |> .(args)' or 'x |> . |> f'
    if re.search(r"(?:\|[*?]{0,3}>|<[*?]{0,3}\|)[ \t\x0c]*\.\Z", stripped_before) and re.match(r"[(|<)\],]|\Z", stripped_after):
        return (
            implicit_partial_call_message if stripped_after.startswith("(")
            else "expected an attribute name after '.' (an implicit partial looks like '.attr' or '.method(args)')",
            len(stripped_before),
        )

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
                if re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*case[ \t]+def\b", strip_line(header_line)):
                    return ("expected '=' or ':' after the case's patterns", len(stripped_before))
                break

    # a 'case def' case without 'case', as in '(n) = n' under 'case def f:'
    case_patterns_match = re.match(r"\((?:[^()]|\([^()]*\))*\)(?=[ \t]*(?:=(?![=>])|:))", stripped_after)
    if not line_before.strip() and case_patterns_match:
        header = enclosing_header(original, endpoint)
        if header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*case[ \t]+def\b", strip_line(header[1])):
            case_patterns = case_patterns_match.group(0)
            return (
                "expected 'case' before the case's patterns (as in 'case(...) = ...')",
                len(original) - len(stripped_after),
                (case_patterns, "case" + case_patterns),
            )

    # a 'case def' case with nothing after its '=', as in 'case(0) =' followed by the next case (or a match expression's
    #  case, as in 'case 0 =')
    if not line_before.strip():
        value_case_message = value_case_end_message(original, endpoint)
        if value_case_message is not None:
            return value_case_message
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
    if (
        not line_before.strip()
        and strip_comment(strip_line(full_line))
        and in_case_def(original, endpoint)
        #  (other than after a 'where:' that's missing its block)
        and not ends_with_where_re.search(strip_comment(strip_line(next(previous_lines(original, endpoint))[1])))
    ):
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
        if header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*case[ \t]+def\b", strip_line(header[1])):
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
    if infix_match and re.search(r"[-+*/%@&|^<>(\[{,:=][ \t\x0c]*\Z", stripped_before):
        return ("expected an argument before '`" + infix_match.group(1) + "`' (an infix call looks like 'a `f` b')", len(original) - len(stripped_after))

    # a 'for' without 'in', as in 'for x xs:'
    for_target = r"(?:[^\W\d][\w.]*(?:\([^()]*\))?|\([^()]*\)|\[[^\[\]]*\])"
    for_match = re.search(r"(?:^|[^\w.])for[ \t]+(" + for_target + r"(?:[ \t]*,[ \t]*" + for_target + r")*)[ \t]+\Z", before, re.U)
    if for_match and not re.match(r"in\b", stripped_after) and re.match(r"[\w(\[{" + strwrapper + "]", stripped_after, re.U) and not re.match(r"(?:" + "|".join(hard_keywords) + r")\b", stripped_after):
        if re.match(r"of[ \t]", stripped_after):
            return ("use 'in' instead of 'of' in a 'for' loop ('for " + for_match.group(1) + " in ...')", len(stripped_before), ("of", "in"))
        if for_match.group(1) == "match":
            return (match_after_for_message, for_match.start(1))
        return ("expected 'in' after 'for " + for_match.group(1) + "'", len(stripped_before))

    # an assignment expression without a name, as in '( := 1)'
    if stripped_after.startswith(":=") and re.search(r"[(\[{,][ \t\x0c]*\Z", stripped_before):
        return ("expected a name before ':='", len(original) - len(stripped_after))

    # an infix call without a function, as in 'a `` b'
    if stripped_before.endswith("`") and stripped_after.startswith("`"):
        return ("expected a function between the '`'s (an infix call looks like 'a `f` b')", len(original) - len(stripped_after))

    # an unmatched '`', as in 'a `f b' (which is the one after the pairs of them that the parser got past)
    line_code = strip_comment(full_line)
    backticks = [i for i, c in enumerate(line_code) if c == "`"]
    if len(backticks) % 2 == 1:
        first_ind = 0
        while first_ind + 1 < len(backticks) and line_start + backticks[first_ind + 1] < endpoint:
            first_ind += 2
        return ("unmatched '`' (an infix call looks like 'a `f` b')", line_start + backticks[first_ind])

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
        and not re.search(r"(?:^|[^\w.])(?:" + "|".join(hard_keywords + ("match", "case", "matches")) + r")\Z", before[:not_match.end(1)], re.U)
    ):
        return ("'not' can't come right after an expression (use 'is not' or 'not in')", not_match.start(2))
    #  (or '~', as in 'x ~ y')
    if re.match(r"~(?!=)", stripped_after) and re.search(r"[\w)\]}" + unwrapper + r"]\Z", stripped_before, re.U) and not re.search(
        r"(?:^|[^\w.])(?:" + "|".join(hard_keywords + ("match", "case")) + r")\Z", stripped_before, re.U,
    ):
        return ("'~' only has one operand, so it can't come right after an expression (for exclusive or, use '^')", len(original) - len(stripped_after))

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
    if final_match and re.match(r"[^\s=:]|\Z|\n", stripped_after):
        return ("expected '=' after 'final " + final_match.group(1) + "' (as in 'final " + final_match.group(1) + " = 1')", len(stripped_before))

    #  (including in a 'case def' type signature, as in 'type(x: int) int')
    if re.match(r"type[ \t]*\((?:[^()]|\([^()]*\))*\)[ \t]+\Z", line_before):
        return_type_match = re.match(r"([^\W\d][\w.]*)[ \t]*(?:\[[^\]\n]*\])?[ \t]*(?:\n|\Z)", stripped_after, re.U)
        header = enclosing_header(original, endpoint)
        if return_type_match and header is not None and re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*case[ \t]+def\b", strip_line(header[1])):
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

    # an expression or block on the line of a 'try' or 'finally' with no ':', as in 'try f(x) except ValueError: 1'
    kwd_match = re.match(r"(try|finally)[ \t]+(?=[\w(\[{" + strwrapper + r"])", strip_line(full_line), re.U)
    if kwd_match and strip_line(line_before).rstrip() in ("", kwd_match.group(1)):
        message = "expected ':' after '" + kwd_match.group(1) + "'"
        if kwd_match.group(1) == "try":
            message += safe_call_advice
        return (message, False)

    # statements in lambdas
    message = stmt_in_lambda_message(original, endpoint, stripped_before, stripped_after)
    if message is not None:
        return message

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
        kwd_before_match = re.search(r"(?:^|[^\w.])(in|is|not|and|or|if|elif|while|return|assert|await|yield(?:[ \t]+from)?)[ \t\x0c]*\Z", before_word, re.U)
        if kwd_before_match and not (kwd_before_match.group(1) == "not" and word in ("in", "is")) and not (kwd_before_match.group(1) == "is" and word == "not"):
            return ("expected an expression after '" + kwd_before_match.group(1) + "'", len(before_word))
        stripped_before_word = before_word.rstrip(" \t\x0c")
        prev_op = next((prev_op for prev_op in operand_ops if stripped_before_word.endswith(prev_op)), None)
        if prev_op is not None and prev_op not in ("~", "::") and not (prev_op == "->" and word == "def"):
            return ("expected an expression after '" + prev_op + "'", len(before_word))
    if word_after and word in simple_statement_keywords and re.match(r"else[ \t]+\Z", strip_line(original[line_start:len(before_word)])):
        return ("expected ':' after 'else'", len(before_word.rstrip()), ("else " + word, "else: " + word))
    if word_after and word in simple_statement_keywords and not re.match(r"[ \t]*=(?!=)", after[len(word_after):]):
        message = statement_in_expression_message(original, len(before_word), word)
        if message is not None:
            return message
    #  (or a block that starts inside an expression, as in 'x = try f(x) except ValueError: 1')
    if (
        word_after and word in ("try", "with", "while", "class")
        and (in_expression_re.search(before_word) or re.search(r"(?<![\w.])return[ \t]+\Z", before_word, re.U))
        and not re.search(r"(?<!:):[ \t]*\Z", before_word)
        and re.match(r"[ \t]*:(?![:=])|[ \t]+[\w(\[{]", after[len(word_after):], re.U)
    ):
        message = "'" + word + "' starts a statement, so it can't go inside an expression"
        if word == "try":
            message += safe_call_advice
        return (message, len(before_word))
    if word_after and word in non_expr_keywords and name_position_re.search(before_word) and match_in_pattern_at(original, len(before_word)) is None:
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
    #  (or in an 'assert', as in 'assert x = 1')
    is_assert = re.match(r"assert\b", line_before) and unclosed_bracket(original, endpoint) is None and not stripped_after.startswith("=>")
    if (
        (block_keyword_of(full_line) in ("if", "elif", "while") or is_assert)
        and re.match(r"=(?![=>])", stripped_after)
        and not re.search(r"[=!<>:+\-*/%&|^@~.]\Z", stripped_before)
    ):
        if is_assert:
            return ("use '==' to check for equality in an 'assert'", len(original) - len(stripped_after), ("=", "=="))
        # (after a condition in parentheses, as in 'if (x > 0) x = 0')
        cond_match = parenthesized_condition_re.match(top_level_text(line_before))
        if cond_match:
            return ("expected ':' after the condition", line_loc_of(original, endpoint) + cond_match.end() - 1)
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
    if stripped_before.endswith("&") and after.startswith("&") or stripped_after.startswith("&&"):
        return ("use 'and' instead of '&&'", False, ("&&", "and"))
    if stripped_before.endswith("|") and after.startswith("|"):
        return ("use 'or' instead of '||'", False, ("||", "or"))
    if re.match(r"![\w(]", stripped_after, re.U) and (not line_before.strip() or prefix_position_re.search(stripped_before)):
        return ("use 'not' instead of '!'", False, ("!", "not"))
    if stripped_before.endswith("==") and after.startswith("="):
        field_match = re.search(r"(?<!\w)[A-Z]\w*\((?:[^()]*,)?[ \t]*([^\W\d]\w*)[ \t]*==\Z", stripped_before, re.U)
        for_field = " (or, to match a field that's equal to something, '" + field_match.group(1) + "= ==...')" if field_match else ""
        return ("use '==' (or 'is') instead of '==='" + for_field, False, ("===", "=="))
    if before.endswith("<") and after.startswith(">") and not before.endswith("<<"):
        # (which joins strings and lists in Haskell and Elixir)
        return ("use '!=' instead of '<>' (or, to join strings or lists, '+')", False, ("<>", "!=") if not re.search(r"[" + unwrapper + r"\]][ \t]*<\Z", before) and not re.match(r">[ \t]*[" + strwrapper + r"\[]", after) else ("<>", "+"))
    if before.endswith("<") and after.startswith("$>"):
        return ("use 'fmap' instead of '<$>' (as in 'xs |> fmap$(f)', or declare it first with 'operator <$>')", False, None)
    if before.endswith("<") and after.startswith("$"):
        return ("use 'fmap' and 'const' instead of '<$' (as in 'xs |> fmap$(const(x))')", False, None)
    message = augmented_assign_message(original, endpoint)
    if message is not None:
        return message
    # a keyword argument that's written as in a pattern, as in 'f(x= =y)' or 'f(=x)'
    message = pattern_keyword_arg_message(original, endpoint)
    if message is not None:
        return message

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
        # (where what's wrong with a case whose result is a block is the pattern before the '=', as in 'case x :: rest =')
        case_start, case_end = line_loc_of(original, endpoint), line_bounds(original, endpoint)[1]
        case_equals = None if case_start is None else case_equals_index(original[case_start:case_end])
        if case_equals is not None and endpoint <= case_start + case_equals:
            message_and_loc = bare_split_message(original, case_start + len("case"), case_start + case_equals, endpoint)
            if message_and_loc is not None:
                return message_and_loc
        message = missing_operand_message(stripped_before, original)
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
        return ("use either 'lambda x: ...' or 'x => ...', not both", False)
    # (looking at the whole line, since where in it the parser stops can vary)
    line_text = strip_line(full_line)
    funcdef_match = named_funcdef_start_re.match(line_text)
    if funcdef_match:
        params_close = closing_bracket(line_text, funcdef_match.end(), len(line_text))
        #  (a return type with a ':' or '=>' before it, as in 'def f(x): int:' followed by a block or 'def f(x) => int = x')
        type_match = params_close is not None and re.compile(
            r"[ \t]*(:|=>)[ \t]*(?:[^\W\d][\w.]*)(?:\[[^\n=]*\])?[ \t]*(?::\Z|=(?![=>]))", re.U,
        ).match(strip_comment(line_text), params_close + 1)
        if type_match and (type_match.group(1) == "=>" or type_match.group(0).endswith(":") and continued_on_next_line_re.match(original[line_end:])):
            return (
                "use '->' instead of '" + type_match.group(1) + "' before a function's return type (as in 'def " + funcdef_match.group(1) + "(...) -> int:')",
                False,
            )
        if params_close is not None and arrow_after_params_re.match(line_text, params_close + 1):
            return ("use '=' instead of '=>' in an assignment function ('def " + funcdef_match.group(1) + "(...) = ...')", False, ("=>", "="))
    section = unparenthesized_section(strip_comment(line_text))
    if section is not None:
        return ("an operator implicit partial needs its own parentheses (" + quoted_section(section) + ")", False)
    # (but not the '=>' of a lambda in the case's result)
    if stripped_after.startswith("=>") and block_keyword_of(full_line) == "case" and re.match(r"(?:[^=]|[=!<>]=)*=>", top_level_text(line_text)):
        if in_case_def(original, endpoint):
            return ("use '=' instead of '=>' after a 'case def' case's patterns ('case(<patterns>) = <result>')", False, ("=>", "="))
        if in_match_expr(original, endpoint):
            return ("use '=' instead of '=>' after a case pattern in a match expression ('case <pattern> = <result>')", False, ("=>", "="))
        return ("use ':' instead of '=>' after a case pattern ('case <pattern>: <result>')", False, (before[len(stripped_before):] + "=>", ":"))
    # an operator after the parentheses of a case in a 'case def', as in 'case(0, _) | (_, 0) = 0'
    case_op_match = re.match(r"\||(?:or|and|as)\b|,", stripped_after)
    if case_op_match and stripped_before.endswith(")") and in_case_def(original, endpoint):
        case_open = opening_bracket(stripped_before, len(stripped_before) - 1)
        if case_open is not None and re.match(r"case[ \t]*\Z", strip_line(original[line_bounds(original, case_open)[0]:case_open])):
            op = case_op_match.group(0)
            message = "the patterns of a 'case def' case all go in the same parentheses, one for each parameter, so '" + op + "' goes inside of them"
            if op in ("|", "or"):
                message += " (as in 'case(<pattern> " + op + " <pattern>)'), or, for alternatives for more than one parameter, use another case"
            return (message, len(original) - len(stripped_after))
    message = lambda_params_message(stripped_before, stripped_after)
    if message is None:
        # (the parser can also stop inside the parameters, as in '(a: int) => a')
        close_index = closing_bracket(original, endpoint, line_end)
        if close_index is not None:
            #  (which can have a return type with a ':' after them in TypeScript, as in '(a: int): int => a')
            after_params = re.sub(r"\A[ \t\x0c]*(?::[ \t]*[^\W\d][\w.]*(?:\[[^\[\]\n]*\])?[ \t]*(?==>))?", "", original[close_index + 1:], flags=re.U)
            message = lambda_params_message(original[:close_index + 1], after_params)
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

    # an 'else' without an 'if', as in 'x = a else b' (or, on a line of its own, an 'else' block without its ':')
    if re.match(r"else[ \t]*(?:\n|\Z)", stripped_after) and not line_before and continued_on_next_line_re.match(original[line_end:]):
        return ("expected ':' after 'else'", len(original) - len(stripped_after) + len("else"))
    if re.match(r"else\b(?![ \t]*:)", stripped_after):
        open_index = unclosed_bracket(original, endpoint)
        item = top_level_text(original[open_index + 1:endpoint]).split(",")[-1] if open_index is not None else top_level_text(line_before)
        if not re.search(r"(?:^|[^\w.])(?:if|match|case|for|while|try|except|else)\b", item, re.U):
            return ("expected 'if' before 'else' (a conditional expression looks like 'a if cond else b')", len(original) - len(stripped_after))

    # a conditional expression without its 'if', as in 'x = a then b else c'
    if re.match(r"then\b[^\n]*(?<![\w.])else\b", stripped_after, re.U):
        open_index = unclosed_bracket(original, endpoint)
        item = top_level_text(original[open_index + 1:endpoint]).split(",")[-1] if open_index is not None else top_level_text(line_before)
        if not re.search(r"(?:^|[^\w.])(?:if|match|case|for|while|elif)\b", item, re.U):
            return ("expected 'if' before the condition (a conditional expression looks like 'if cond then a else b' or 'a if cond else b')", len(original) - len(stripped_after))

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
            unparenthesized = unparenthesized_after_then(original, open_index + 1, endpoint)
            if unparenthesized is not None:
                return unparenthesized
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
                # (a guard inside the parentheses of a pattern, as in 'case (a, b if a < b):')
                line_start, _ = line_bounds(original, open_index)
                case_match = re.search(r"(?:^|[^\w.])(case|match)[ \t]*(?:[^\W\d][\w.]*)?\Z", original[line_start:open_index], re.U)
                if_loc = endpoint - len(item) + list(re.finditer(r"(?<![\w.])if\b", item, re.U))[-1].start()
                if original[open_index] == "(" and case_match and not in_case_def(original, endpoint):
                    if case_match.group(1) == "case":
                        return (
                            "expected 'else' in conditional expression ('a if cond else b'), or, for a guard, put the 'if' after the pattern"
                            + " (as in 'case (a, b) if a < b')",
                            if_loc,
                        )
                    if re.match(r"\)[ \t]*(?:in|not[ \t]+in)\b", stripped_after):
                        return (
                            "expected 'else' in conditional expression ('a if cond else b'), or, for a guard, put the 'if' after the value"
                            + " to match (as in 'match (a, b) in x if a < b')",
                            if_loc,
                        )
                return missing_else_message(original, endpoint)

    # dict and set literals with both kinds of items
    message = mixed_braces_message(original, endpoint, stripped_after)
    if message is not None:
        return message if isinstance(message, tuple) else (message, False)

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
    match_in_pattern = match_in_pattern_at(original, endpoint)
    if match_in_pattern is not None:
        pattern_start, pattern_end = match_in_pattern
        message_and_loc = (
            bare_split_message(original, pattern_start, pattern_end, endpoint)
            or missing_pattern_as_message(original, pattern_start, pattern_end)
            or comprehension_pattern_message(original, pattern_start, pattern_end)
        )
        # (or 'match ==a + b in x:')
        if message_and_loc is None and joined_equality_re.search(original[pattern_start:pattern_end]):
            message_and_loc = foreign_pattern_message(original, pattern_end)
        comma_loc = None if message_and_loc is not None else pattern_missing_comma_loc(original, pattern_start, pattern_end)
        if comma_loc is not None:
            message_and_loc = ("expected ',' between patterns", comma_loc)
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
                return (dict_pattern_key_message(key), key_loc)
        message_and_loc = paren_const_name_message(original, line_start, line_end)
        if message_and_loc is not None and in_pattern(original, message_and_loc[1]):
            return message_and_loc
        # (or the prefix of a dict literal, as in 'case d{}:')
        for prefix_match in re.finditer(r"(?<![\w.])(d|fd|df)[ \t]*\{", full_line, re.I):
            prefix, prefix_loc = prefix_match.group(1), line_start + prefix_match.start(1)
            if in_pattern(original, prefix_loc):
                return (
                    "dict patterns don't have prefixes like '" + prefix + "' (use '{...}', which matches any mapping with those keys, or"
                    + " '{..., **{}}' for only a mapping with no other keys)",
                    prefix_loc,
                )

    # what can't be in a pattern after 'with ... as' or '[match] for', as in 'with f() as x + y:'
    message = inner_pattern_message(original, endpoint)
    if message is not None:
        return message

    # a split pattern with a name on both sides after 'matches', as in 'if text matches prefix + rest:', or a name that can't be
    #  in one, as in 'x matches s{a, *_}'
    for matches_match in re.finditer(r"\bmatches[ \t]+", original[line_start:line_end]):
        pattern_start = line_start + matches_match.end()
        if pattern_start <= endpoint:
            message_and_loc = bare_split_message(original, pattern_start, line_end, endpoint)
            if message_and_loc is not None and (message_and_loc[1] == pattern_start or message_and_loc == string_split_message(original, pattern_start, line_end, endpoint)):
                return message_and_loc
            pattern_text = top_level_text(original[pattern_start:expression_end(original, pattern_start)])
            pattern_end = pattern_start + len(matches_pattern_end_re.split(pattern_text, maxsplit=1)[0])
            if endpoint <= pattern_end:
                message_and_loc = brace_pattern_message(original, pattern_start, pattern_end)
                if message_and_loc is not None:
                    return message_and_loc

    # a guard inside of a pattern that can't also be an expression, as in 'case {==key: x if x > 0}:' (see missing_else_message for others)
    open_index = unclosed_bracket(original, endpoint)
    if open_index is not None and re.match(r"if\b", stripped_after):
        matches_test = enclosing_matches_test(original, open_index)
        guard_text = top_level_text(original[endpoint:closing_bracket(original, endpoint, line_end) or line_end])
        if (
            matches_test is not None or in_pattern(original, endpoint) or in_nested_param_pattern(original, open_index)
        ) and not re.search(r"(?<![\w.])(?:else|then|for)\b", guard_text, re.U):
            if matches_test is None:
                message = (
                    "a guard can't be inside of a pattern (put the 'if' after the whole pattern, or, to check just one item, use an infix check,"
                    + " as in '[*_, x `. > 0`, *_]')"
                )
            else:
                message = (
                    "the pattern of a 'matches' test can't have a guard (use an infix check in the pattern, as in 'Point(`. > 0`, _)', or "
                    + ("a lambda and 'and', as in 'x => x matches int() and x > 0')" if matches_test.group(1) else "'and', as in 'x matches int() and x > 0')")
                )
            return (message, endpoint + len(original[endpoint:]) - len(original[endpoint:].lstrip(" \t\x0c")))

    # two patterns with nothing between them, as in 'case Node(l r):'
    if kwd in ("case", "match") and not is_variant and in_pattern(original, endpoint):
        pattern_start = line_start + len(full_line) - len(full_line.lstrip(" \t" + indent_chars)) + len(kwd)
        # (which comes after the 'for' in 'match for <pattern> in <value>:')
        for_match = re.match(r"[ \t]*for\b", original[pattern_start:line_end]) if kwd == "match" else None
        if for_match:
            pattern_start += for_match.end()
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
            # (except that 'catch e:' would become 'except e:', which catches e rather than naming the exception e, and that
            #  a 'match' has to have a block)
            is_fix = first_word != "catch" and (first_word != "switch" or line_code.endswith((":", "{")))
            return ("use '" + replacement + "' instead of '" + first_word + "'", False, (first_word, replacement) if is_fix else None)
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
        return (
            "use 'from " + module + " import " + names + "' instead of 'import ... from ...'",
            False,
            (import_from_match.group(0).rstrip(), "from " + module + " import " + names),
        )
    # two imported names without a ',' between them, as in 'import a b' or 'from a import b c'
    import_match = import_names_re.match(line_code)
    if import_match:
        line_code_start = line_start + len(full_line) - len(strip_line(full_line))
        # (parentheses around the names to import, as in Haskell's 'import Data.List (sort)', or around only some modules)
        if stripped_after.startswith("(") and not re.match(r"(?:lazy[ \t]+)?from\b", line_code):
            names_match = re.match(r"(\w+(?:\.\w+)*)[ \t]*\([ \t]*([\w, \t]*?)[ \t]*\)[ \t]*\Z", line_code[import_match.end():], re.U)
            if names_match:
                module, names = names_match.groups()
                return (
                    "to import names from a module, use 'from " + module + " import " + (names or "...") + "'",
                    len(original) - len(stripped_after),
                    ("import" + line_code[import_match.end() - 1:], "from " + module + " import " + names) if names else None,
                )
            return ("the parentheses in an 'import' go around everything that it imports (as in 'import (a, b as c)')", len(original) - len(stripped_after))
        for names in re.finditer(r"[^,()]+", line_code[import_match.end():]):
            words = list(re.finditer(r"[\w.]+", names.group(0), re.U))
            for word, next_word in zip(words, words[1:]):
                if word.group(0) == "qualified":
                    return (
                        "leave off the 'qualified' (names from an imported module always need its name before them)",
                        line_code_start + import_match.end(),
                        ("qualified " + next_word.group(0), next_word.group(0)),
                    )
                # (what comes after 'operator' could be an operator that's already been declared)
                if "as" not in (word.group(0), next_word.group(0)) and not next_word.group(0).startswith(custom_op_var):
                    return ("expected ',' between imported names", line_code_start + import_match.end() + names.start() + word.end())
    for_await_match = re.match(r"for[ \t]+await\b", line_code)
    if for_await_match:
        # (JavaScript's 'for await' does both)
        return (
            "use 'async for' instead of 'for await' (or, to await each item of an ordinary iterable, 'for x in xs:' with 'await x' in its body)",
            False,
            (for_await_match.group(0), "async for"),
        )
    #  (or both, which can also be in a comprehension)
    comp_for_await_match = re.compile(r"(?<![\w.])((async[ \t]+)?for[ \t]+)(await)[ \t]*(?=[\w(\[{*])(?!in\b)", re.U).search(original, line_start, line_end)
    if comp_for_await_match and comp_for_await_match.start(3) <= endpoint:
        if comp_for_await_match.group(2):
            return (
                "'async for' already awaits each item, so leave off the 'await' (as in 'async for x in xs')",
                comp_for_await_match.start(3),
                (comp_for_await_match.group(0), comp_for_await_match.group(1)),
            )
        return (
            "use 'async for' instead of 'for await' (or, to await each item of an ordinary iterable, 'await x for x in xs')",
            comp_for_await_match.start(1),
            (comp_for_await_match.group(0), "async " + comp_for_await_match.group(1)),
        )
    if c_for_re.match(line_code):
        return ("use 'for i in range(start, stop):' instead of a C-style 'for (...; ...; ...)' loop", False)
    empty_data_match = empty_data_block_re.match(line_code)
    if empty_data_match:
        return (
            "leave off the '{}', since '" + empty_data_match.group(1) + "' is already a complete data type",
            False,
            None if "\x0c" in empty_data_match.group(2) else (empty_data_match.group(2), ""),
        )
    if brace_block_re.match(line_code):
        return (brace_block_message, False)
    brace_match = one_line_brace_block_re.match(line_code)
    if brace_match:
        body = brace_match.group(2)
        return (
            brace_block_message,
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
            and first_word not in other_statement_words + ("self",)
            # (a module name before 'import', as in 'math import log10', isn't a misspelled keyword)
            and not re.match(r"[ \t]+import\b", strip_line(full_line)[first_word_match.end(1):])
        ):
            import difflib  # (here since most code doesn't have any errors, and starting up should be fast)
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
            if func == "matches" and before[:func_match.start(1)].endswith("."):
                return (no_matches_section_space_message, func_match.start(1) - 1, (".matches", ". matches"))
            if func[0] in ")]":
                return ("strings can't be arguments in implicit function application (call the function with parentheses instead)", False)
            if func in ("import", "from"):
                return ("the name of a module doesn't go in quotes", len(original) - len(stripped_after))
            if func in ("as", "def", "class", "global", "nonlocal"):
                return ("expected a name after '" + func + "', not a string", len(original) - len(stripped_after))
            if func in other_language_prints:
                return ("to print, use 'print(...)' instead of '" + func + " ...'", False)
            #  (as an argument of a call, it could also be missing the '=' of a keyword argument, as in 'print(x, end "")')
            open_index = unclosed_bracket(original, endpoint)
            as_kwarg = ""
            if open_index is not None and re.search(r"[\w)\]$]\(\Z", original[:open_index + 1], re.U) and re.search(r"[(,][ \t\x0c]*" + func + r"[ \t]+\Z", before, re.U):
                as_kwarg = ", or '" + func + "=...' for a keyword argument,"
            return ("strings can't be arguments in implicit function application (use '" + func + "(...)'" + as_kwarg + " instead)", False)

    # implicit function application after 'await', as in 'await f x'
    await_func_match = re.search(r"\bawait[ \t]+([^\W\d][\w.]*)[ \t]+$", before, re.U)
    if await_func_match and await_func_match.group(1) not in hard_keywords:
        arg_match = re.match(r"\w+", stripped_after, re.U)
        if arg_match and arg_match.group(0) not in hard_keywords:
            func = await_func_match.group(1)
            arg = arg_match.group(0) if re.match(r"[ \t]*($|[)\]},;#\r\n])", stripped_after[arg_match.end():]) else "..."
            return (
                "implicit function application needs parentheses around it after 'await' (use 'await ("
                + func + " " + arg + ")' or 'await " + func + "(" + arg + ")' instead)",
                False,
            )

    await_call_match = re.search(r"\bawait[ \t]+([^\W\d][\w.]*)[(\[]", before, re.U)
    if await_call_match and stripped_before.endswith((")", "]")) and re.match(r"(?!(?:" + "|".join(hard_keywords + ("matches", "where", "match", "then")) + r")\b)\w", stripped_after, re.U):
        awaited = stripped_before[await_call_match.start(1):]
        if atom_start(awaited) == 0:
            arg = re.match(r"\w+", stripped_after, re.U).group(0)
            return (
                "expected an operator between '" + show_atom(awaited) + "' and '" + arg + "' (implicit function application needs parentheses around it after 'await')",
                len(stripped_before),
            )

    # a mapping pattern with '**rest' before other items, as in 'case {**rest, "a": 1}:'
    #  (on this line, or, if the parser got to the start of this line, the one before it)
    pattern_lines = [(line_start, original[line_start:endpoint])]
    if not line_before:
        pattern_lines += list(previous_lines(original, endpoint))[:1]
    for pattern_line_start, pattern_line in pattern_lines:
        for rest_match in re.finditer(r"\{[^{}]*?(\*\*[^\W\d]\w*)[ \t\x0c]*,[ \t\x0c]*[^\s}]", pattern_line, re.U):
            if (
                in_pattern(original, pattern_line_start + rest_match.start())
                # (in a destructuring assignment, as in '{**rest, "a": x} = y')
                or re.match(r"[ \t]*\{[ \t]*\}[ \t]*=(?!=)", top_level_text(strip_line(original[pattern_line_start:line_bounds(original, pattern_line_start)[1]])))
            ):
                return ("'" + rest_match.group(1) + "' has to come last in a mapping pattern", pattern_line_start + rest_match.start(1))

    # a set pattern that binds the rest of the items, as in 'case {1, *rest}:'
    for pattern_line_start, pattern_line in pattern_lines:
        pattern_line = original[pattern_line_start:line_bounds(original, pattern_line_start)[1]]
        for rest_match in re.finditer(r"\{(?:[^{}:]*,|(?=[ \t]*\*(?!\*)))[ \t]*\*{1,2}([^\W\d]\w*)[ \t]*\}", pattern_line, re.U):
            if rest_match.group(1) != "_" and pattern_line_start + rest_match.start() <= endpoint and in_pattern(original, pattern_line_start + rest_match.start()):
                return (
                    "a set pattern can't bind the rest of the items (use '*_' to allow other items without binding them)",
                    pattern_line_start + rest_match.start(1),
                )

    # a data type or union with keyword arguments, as in 'data D(x) from Base, flag=True'
    kwd = block_keyword_of(full_line)
    if kwd in ("data", "match") or re.match(r"[ \t]*union\b", strip_line(full_line)):
        kwarg_match = re.search(r"\b(data|union)\b.*\bfrom\b[^:]*,[ \t]*([^\W\d]\w*)[ \t]*=(?!=)", top_level_text(full_line), re.U)
        if kwarg_match:
            return (
                ("a data type" if kwarg_match.group(1) == "data" else "a union")
                + " can't have keyword arguments (instead, use them for a class that it inherits from, as in 'class Parent(Base, " + kwarg_match.group(2) + "=...)')",
                line_start + kwarg_match.start(2),
            )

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
        message = missing_operand_message(stripped_before, original)
        if message is not None:
            next_line_match = continued_on_next_line_re.match(after)
            if next_line_match and stripped_before.endswith(("=>", "->")) and is_block_of_stmts(original[endpoint + next_line_match.end():]):
                message = "a lambda's body can't be an indented block (use a 'def' function instead)"
            elif next_line_match:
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
            what = "a pattern" if kwd_match.group(1) == "not" and in_pattern(original, len(pre_colon)) else "an expression"
            return ("expected " + what + " after '" + kwd_match.group(1) + "'", False)

    # the end of a line that needs something more
    if re.match(r"[ \t]*(?:#\d+" + unwrapper + r")?[ \t]*(?:\n|\Z)", after):
        stripped_line = strip_comment(strip_line(full_line))
        block_kwd = block_keyword_of(full_line)
        if block_kwd is not None and not stripped_line.endswith(":"):
            # (a function definition with something after its parameters or return type annotation, as in
            #  'def f(x) -> int x + 1', is more likely missing its '=')
            if block_kwd == "def":
                sig_match = re.match(
                    r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+" + def_signature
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
            bare_kwd_match = re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*(def|class)[ \t]*\Z", stripped_line)
            if bare_kwd_match:
                kind = "function" if bare_kwd_match.group(1) == "def" else "class"
                return ("expected a " + kind + " name after '" + bare_kwd_match.group(1) + "'", False)
            # (a 'def' with a name but no parameters, which needs them, not a ':')
            bare_name_match = re.match(r"(?:(?:async|addpattern|copyclosure|recursive|match|yield)[ \t]+)*def[ \t]+([^\W\d]\w*)[ \t]*\Z", stripped_line, re.U)
            if bare_name_match:
                return ("expected parameters after the function name (as in 'def " + bare_name_match.group(1) + "():')", False)
            if block_kwd not in colonless_block_keywords or (block_kwd in ("match", "case") and stripped_line != block_kwd):
                # (the cases of a match expression end their patterns with '=')
                sep = "=" if block_kwd == "case" and in_match_expr(original, endpoint) else ":"
                code_loc = line_loc_of(original, endpoint)
                if code_loc is None:
                    return ("expected '" + sep + "'", False)
                next_line = after.lstrip(" \t").lstrip("\n")
                # (Haskell's guards on the lines after 'f x', as in '| x > 0 = 1')
                guard_match = re.match(re.escape(openindent) + r"?[ \t]*\|(?![|>*?=])[^|\n]*[^\n=<>!:]=(?![=>])", next_line) if block_kwd == "def" else None
                name_match = re.match(r"def[ \t]+([^\W\d]\w*)", stripped_line, re.U) if guard_match else None
                if name_match:
                    return (
                        "for a function with guards, use 'case def " + name_match.group(1) + ":', followed by an indented block with a line like 'case(x if x > 0) = 1' for each one",
                        False,
                    )
                message_and_loc = missing_end_colon_message(stripped_line, code_loc + len(stripped_line.rstrip(" \t")), sep)
                # (a method without a body, as in other languages' interfaces)
                if block_kwd == "def" and not re.match(r"(?:[ \t]*(?:#[^\n]*)?\n)*" + re.escape(openindent), next_line):
                    return ("expected ':' and then the function's body (which is just '...' for one that only declares its type, as in a Protocol)",) + message_and_loc[1:2]
                return message_and_loc
        # (a keyword that takes an expression right before an 'if', as in 'match x in if x > 0:', unless the 'if' starts
        #  a Coconut-style conditional expression, as in 'x in if a then b else c')
        kwd_if_match = re.search(r"(?:^|[^\w.])(in|is|not|and|or)[ \t]+if\b", stripped_line, re.U)
        if kwd_if_match and not re.search(r"(?:^|[^\w.])then\b", stripped_line, re.U) and line_loc_of(original, endpoint) is not None:
            return ("expected an expression after '" + kwd_if_match.group(1) + "'", line_loc_of(original, endpoint) + kwd_if_match.start(1))
        message = header_guard_message(*reversed(code_line_at(original, endpoint)))
        if message is not None:
            return message
        # (where 'case' and 'match' can have an 'if' guard)
        if block_kwd not in ("if", "elif", "while", "case", "match") and re.search(r"(?:^|[^\w])if\b(?!.*\belse\b)", stripped_line, re.U):
            return missing_else_message(original, endpoint)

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
        first_op_match = continuation_start_re.match(rest_of_line) or line_start_op_re.match(rest_of_line)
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
            # ('yield def', 'match def', 'addpattern def', 'copyclosure def', and 'recursive def' start function definitions)
            if re.match(r"(?:(?:" + "|".join(kwd for kwd in def_modifiers if kwd != "case") + r")[ \t]+)+def\b", prev_stripped):
                prev_kwd = "def"
            opens_block = prev_stripped.endswith(":") or (prev_kwd == "def" and prev_stripped.endswith("="))
            line_indent = full_line[:len(full_line) - len(full_line.lstrip(indent_chars + " \t"))]
            continuation_match = continuation_start_re.match(rest_of_line) or line_start_op_re.match(rest_of_line)
            if continuation_match and not opens_block:
                return (line_start_op_message(continuation_match.group(1)), True)
            if opens_block and openindent not in line_indent:
                if re.search(r"\bwhere[ \t]*:\Z", prev_stripped):
                    prev_kwd = "where"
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
                # (or a line before it is what's indented wrong)
                stmts, starts = [], []
                stmt_start = 0
                err_ind = None
                for stmt_line in original.split("\n"):
                    code = strip_comment(strip_line(stmt_line))
                    if code:
                        if stmt_start == line_start:
                            err_ind = len(stmts)
                        stmts.append((indentation_of(stmt_line), code))
                        starts.append(stmt_start)
                    stmt_start += len(stmt_line) + 1
                misindented = None if err_ind is None else misindented_statement(stmts, err_ind, lambda ind: get_ln(starts[ind]))
                if misindented is not None:
                    message, ind = misindented
                    return (message, code_line_at(original, starts[ind])[0])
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
            # (an 'except' after an 'except*', or the other way around)
            if kwd == "except":
                line_indentation = indentation_of(full_line)
                for prev_start, prev_line in previous_lines(original, endpoint):
                    prev_indentation = indentation_of(prev_line)
                    if prev_indentation <= line_indentation:
                        prev_except = re.match(r"except\b[ \t]*(\*?)", strip_line(prev_line))
                        this_except = re.match(r"except\b[ \t]*(\*?)", strip_line(full_line))
                        if prev_indentation == line_indentation and prev_except and prev_except.group(1) != this_except.group(1):
                            return ("a 'try' can't have both 'except' and 'except*' blocks", True)
                        break
            # (an 'elif' after a 'match <pattern> in <value>:' block)
            if kwd == "elif":
                line_indentation = indentation_of(full_line)
                for _, prev_line in previous_lines(original, endpoint):
                    prev_indentation = indentation_of(prev_line)
                    if prev_indentation <= line_indentation:
                        if (
                            prev_indentation == line_indentation and block_keyword_of(prev_line) == "match"
                            and strip_comment(strip_line(prev_line)).endswith(":")
                        ):
                            return ("a 'match' block can have an 'else', but not an 'elif' (put an 'if' inside of its 'else' instead)", True)
                        break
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
            if outer_header is not None and value_case_header_re.match(strip_comment(strip_line(outer_header[1]))) and in_case_def(original, outer_header[0]):
                return (
                    "the block of a case with an '=' has to end with an expression for the function to return, not a destructuring 'match'"
                    + " (use 'case(...):' with 'return')",
                    header[0] + len(header[1]) - len(strip_line(header[1])),
                )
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
            message = "expected 'case' (the match expression on line " + header_ln + " can only contain cases, as in 'case <pattern> = <result>'"
            # (a docstring for an assignment function whose body is the match expression)
            if (
                re.match(r"\w*" + strwrapper, rest_of_line) and prev is not None and prev[0] == header[0]
                and re.match(r"(?:\w+[ \t]+)*def\b", strip_line(header[1]))
            ):
                message += "; to give the function a docstring, end its 'def' line with the '=', and put the docstring and then the match expression in its block"
            return (message + ")", True)
        if rest_of_line and not re.match(r"(?:case|else)\b", rest_of_line) and header is not None and is_match_header(header[1]):
            # (a 'default:' case, as in a 'switch' statement from other languages)
            if re.match(r"default[ \t]*:", rest_of_line):
                return (
                    "use 'case _:' instead of 'default:' (the 'match' block on line " + str(get_ln(header[0])) + " can only contain 'case' blocks)",
                    True,
                    ("default", "case _"),
                )
            message = "expected 'case' (the 'match' block on line " + str(get_ln(header[0])) + " can only contain 'case' blocks"
            # (a pattern and a value with no 'in' between them, as in 'match [x] xs:', which is more likely a 'match <pattern>
            #  in <value>:' missing its 'in' than a 'match' of an implicit function application)
            subject = re.match(r"match[ \t]+(.*?)[ \t]*:\Z", strip_comment(strip_line(header[1])))
            #  (or with an 'of' there, as in 'match [x] of xs:')
            of_match = re.match(r"(.*[\w)\]}])[ \t]+of[ \t]+([^\W\d][\w.]*)\Z", top_level_text(subject.group(1)), re.U) if subject else None
            if of_match:
                return (
                    "use 'in' instead of 'of' to match one pattern (as in 'match <pattern> in " + of_match.group(2) + ":')",
                    header[0] + header[1].index("of", header[1].index(subject.group(1)) + of_match.end(1)),
                    ("of " + of_match.group(2), "in " + of_match.group(2)),
                )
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
                    header_code = strip_comment(strip_line(header_line))
                    # (including one that starts with another keyword, as in 'match def f(x) =')
                    if block_keyword_of(header_line) == "def" and header_code.endswith("=") or assign_def_header_re.match(header_code):
                        # (an 'else: <value>' lined up with a 'match' that would otherwise be the match expression that it ends with)
                        if re.match(r"else\b", strip_line(last[1])) and last_sibling is not None and is_match_header(last_sibling):
                            return (match_expr_else_message, last[0] + len(last[1]) - len(strip_line(last[1])))
                        # (the parser stops at the line after it, if there is one)
                        is_end = not after.strip(" \t\n\x0c" + indent_chars)
                        # (a statement that an assignment function that doesn't return anything could be meant to end with)
                        stmt_match = re.match(r"(?:assert|del|raise)\b", strip_line(last[1]))
                        def_match = stmt_match and assign_def_header_re.match(header_code)
                        if def_match:
                            return (
                                "the last line of an assignment function ('def f(...) =') must be an expression, not "
                                + ("an 'assert'" if stmt_match.group(0) == "assert" else "a '" + stmt_match.group(0) + "'")
                                + " (if there's nothing to return, use 'def " + def_match.group(1) + "(...):')",
                                last[0] + len(last[1]) - len(strip_line(last[1])),
                            )
                        return ("the last line of an assignment function ('def f(...) =') must be an expression", False if is_end else last[0] + len(last[1]))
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
                return (
                    "expected 'class' before '" + class_match.group(1) + "' to define a class",
                    line_loc_of(original, endpoint),
                    (name_and_next, "class " + name_and_next),
                )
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
            return (
                "expected ',' between the names being assigned to",
                line_start + len(full_line) - len(full_line.lstrip(indent_chars + " \t")) + len(names_match.group(1)),
            )

    # a variable and its type annotation without a ':' between them, as in 'x List[str] = []'
    annotation_match = re.match(r"([^\W\d]\w*)([ \t]+)([^\W\d][\w.]*)([ \t]*\[[^\]]*\])?[ \t]*=(?![=>])", strip_comment(strip_line(full_line)), re.U)
    if (
        annotation_match
        and annotation_match.group(1) not in hard_keywords + other_statement_words + ("data", "match", "case", "operator")
        and (annotation_match.group(4) or annotation_match.group(3) in builtin_type_names or annotation_match.group(3)[0].isupper())
    ):
        name_loc = line_start + len(full_line) - len(full_line.lstrip(indent_chars + " \t"))
        name, annotation = annotation_match.group(1), annotation_match.group(3)
        return (
            "expected ':' before the type annotation of '" + name + "'",
            name_loc + annotation_match.end(1),
            (name + annotation_match.group(2) + annotation, name + ": " + annotation),
        )

    # more than one update in an update section, as in '(.x = 1, .y = 2)'
    updates_message = multiple_updates_message(original, endpoint) or update_next_to_args_message(original, endpoint)
    if updates_message is not None:
        return updates_message

    # an implicit partial that goes on past what implicit partials support, as in '.a[0].b'
    partial_message = unsupported_implicit_partial_message(original, endpoint)
    if partial_message is not None:
        return partial_message

    # something before a definition on the same line, as in 'static def f(x) = x' or '@decorator def f(x) = x'
    code_start, code = code_line_at(original, endpoint)
    words_match = words_before_def_re.match(code)
    if words_match and endpoint - code_start == words_match.start(2):
        words, kwd = words_match.groups()
        if words.startswith("@"):
            return ("a decorator goes on its own line, before the line with the '" + kwd + "'", code_start)
        if words == "final" and kwd == "def":
            return ("'final' goes after 'def' (as in 'def final f(...)')", code_start, ("final def", "def final"))
        if not any(word in hard_keywords + reserved_vars for word in words.split()):
            return ("'" + words + "' can't go before '" + kwd + "'", code_start, (code[:words_match.end(2)], kwd))

    # expressions written as in another language, as in 'f(x: 1)' or 'x in not y'
    message = foreign_expression_message(original, endpoint)
    if message is not None:
        return message

    # what can't come after a 'matches' test, as in 'x matches int() |> print', or what isn't a section of one, as in '(matches int())'
    message = after_matches_test_message(original, endpoint)
    if message is not None:
        return message

    # two expressions with nothing between them, as in 'xs map$(f)'
    #  (last, since words from other languages, as in 'function f(x):', have better explanations)
    message_and_loc = juxtaposed_expressions_message(original, endpoint)
    if message_and_loc is not None:
        return message_and_loc

    # anything else that's likely enough to be worth explaining
    message = other_mistake_message(original, endpoint) or misplaced_pattern_syntax_message(original, endpoint)
    if message is not None:
        return message

    # an expression that goes on on the next line without parentheses, where the parser got to the end of the line, since its operator
    #  could have been being defined, as in 'assert f(x)' followed by '== (1, 2)'
    code_start, code = code_line_at(original, endpoint)
    continuation_match = continuation_start_re.match(code) or line_start_op_re.match(code)
    if continuation_match and next(previous_lines(original, endpoint), None) is not None:
        return (line_start_op_message(continuation_match.group(1)), code_start)
    return None


# -----------------------------------------------------------------------------------------------------------------------
# BRACKETS AND INDENTATION:
# -----------------------------------------------------------------------------------------------------------------------


class Bracket(object):
    """An opening bracket in some code, and the one that closes it, if any."""
    __slots__ = ("char", "ln", "col", "indent", "ends_line", "close_ln", "close_col", "close_lines_up")

    def __init__(self, char, ln, col, line):
        self.char = char
        # (these all count from 0)
        self.ln = ln
        self.col = col
        self.indent = len(line) - len(line.lstrip())
        self.ends_line = not strip_comment(line[col + 1:])
        self.close_ln = self.close_col = None
        self.close_lines_up = False

    def lines_up_with(self, char, line):
        """Whether the given line, which starts with the given closing bracket, looks like that's what's supposed to close this."""
        return self.ends_line and close_char_for(self.char) == char and self.indent == len(line) - len(line.lstrip())


# (a letter right before a quote is only part of the string if it starts a word and could be a prefix)
line_string_regex = lazy_regex(r"""(?:(?<!\w)[bdfrtuBDFRTU]{1,3})?("{3}(?:\\.|[^\\])*?"{3}|'{3}(?:\\.|[^\\])*?'{3}|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|#""", re.U)
keywords_after_string = frozenset(("if", "else", "for", "and", "or", "in", "is", "not", "as", "then", "where", "from", "matches", "async", "with"))


def find_unclosed_string(line, open_col):
    """Get the column of the quote of the string that's likely what isn't closed in the given line, where the string that isn't closed if
    they're paired up from the start of the line is at open_col, since leaving out a quote makes every quote after it start a string
    instead of ending one, or the other way around, as in 'f("a, "b")', where what's right after the '"a, "' is a name."""
    for match in line_string_regex.finditer(line, 0, open_col):
        if match.group(1) is None:
            break
        after_match = re.match(r"\w+", line[match.end():], re.U)
        if after_match and after_match.group() not in keywords_after_string:
            return match.start(1)
        # (as in 'f(a", "b")', where the '"' before the ', ' is what isn't matched)
        last_match = re.search(r"\w+\Z", line[:match.start()], re.U)
        if last_match and last_match.group() not in keywords_after_string and last_match.group().lower() not in ("return", "yield", "assert", "case", "raise", "await", "import", "lambda"):
            return match.start(1)
    return open_col


def is_meant_to_close(lines, bracket, ln):
    """Whether the given line starts with what looks like it's supposed to close the given bracket, with everything in between indented
    like it's in it."""
    line = lines[ln]
    code = line.lstrip()
    return (
        code[:1] == close_char_for(bracket.char)
        and len(line) - len(code) == bracket.indent
        and not any(line.strip() and len(line) - len(line.lstrip()) <= bracket.indent for line in lines[bracket.ln + 1:ln])
    )


def misplaced_bracket(lines, get_ln, err_ln=None, err_col=None):
    """Find the bracket that's likely wrong in the given lines of processed source from how the lines are indented, given where there's a
    closing bracket that doesn't go with the last opening one that isn't closed (or None, for when there's an opening one that never
    gets closed), since the mistake is often in a line before that, as in

        x = (
            f(a, b
        )

    Returns (message, its line, its column), where the line and column count from 0, or None if there's nothing to go by. get_ln converts
    an index into lines into a line number for messages."""
    opens = []
    all_closed = []
    closed_in = {}  # {how many are still open: the ones closed inside of them}
    for ln, line in enumerate(lines):
        code = strip_comment(line)
        for col, char in enumerate(code):
            if char in open_chars:
                opens.append(Bracket(char, ln, col, code))
            elif char in close_chars:
                starts_line = not code[:col].strip()
                if starts_line and opens and not opens[-1].lines_up_with(char, code):
                    for outer in opens[:-1][::-1]:
                        if outer.lines_up_with(char, code):
                            inner = opens[-1]
                            if inner.ln == ln:
                                break
                            return (
                                "unclosed open '" + inner.char + "' (the '" + char + "' on line " + str(get_ln(ln))
                                + " looks like it goes with the '" + outer.char + "' on line " + str(get_ln(outer.ln)) + ")",
                                inner.ln, inner.col,
                            )
                if (ln, col) == (err_ln, err_col):
                    is_shifted = starts_line and any(
                        closed.lines_up_with(char, code) and is_meant_to_close(lines, closed, ln) for closed in closed_in.get(len(opens), ())
                    )
                    # (the first one that closed something too early makes the ones after it do that too)
                    for closed in all_closed if is_shifted else ():
                        close_ln = next((i for i in range(closed.close_ln + 1, ln + 1) if is_meant_to_close(lines, closed, i)), None)
                        if closed.ends_line and not closed.close_lines_up and close_ln is not None:
                            return (
                                "unmatched close '" + char + "' (or else the one on line " + str(get_ln(close_ln)) + " is, since this one closes the '"
                                + closed.char + "' on line " + str(get_ln(closed.ln)) + ")",
                                closed.close_ln, closed.close_col,
                            )
                    return None
                if opens:
                    closed = opens.pop()
                    closed.close_ln, closed.close_col, closed.close_lines_up = ln, col, starts_line and closed.lines_up_with(char, code)
                    closed_in.setdefault(len(opens), []).append(closed)
                    all_closed.append(closed)
    return None


def starts_block(code):
    """Whether the given statement ends in the ':' or '=' that starts a block."""
    return code.endswith(":") or assign_def_header_re.match(code) is not None


def misindented_statement(stmts, err_ind, get_ln):
    """Find the statement that's likely indented wrong, given the (width of its indentation, code without any comment) of each statement and
    the index of the one that's indented in a way that it can't be, since the mistake is often in one before that, as in

        if x:
                y = 1
            z = 2

    Returns (message, the index of the statement), or None if there's nothing to go by. get_ln converts an index into stmts into a line
    number for messages."""
    width = stmts[err_ind][0]
    prev_ind = err_ind - 1

    def usual_step(first_ind):
        """How much blocks are usually indented by, going by the ones other than the one that the given statement is the first one in and its own."""
        steps = {}
        for ind in range(1, len(stmts)):
            step = stmts[ind][0] - stmts[ind - 1][0]
            if step > 0 and ind not in (first_ind, first_ind + 1, err_ind):
                steps[step] = steps.get(step, 0) + 1
        return min(steps, key=lambda step: (-steps[step], step)) if steps else tabideal

    if width < stmts[prev_ind][0]:
        header_ind = prev_ind
        while header_ind >= 0 and stmts[header_ind][0] >= width:
            header_ind -= 1
        if header_ind < 0:
            return None
        header_width = stmts[header_ind][0]
        # (as in a 'match x:' followed by a 'case' that isn't indented, which is in the block that this is supposed to be in)
        if header_ind and stmts[header_ind - 1][0] == stmts[header_ind][0] and starts_block(stmts[header_ind - 1][1]):
            code = stmts[header_ind - 1][1]
            return "expected an indented block after '" + (block_keyword_of(code) or code.split()[0]) + "' on line " + str(get_ln(header_ind - 1)), header_ind
        # (as in a 'match x:' that's indented by one space less than what comes after it)
        outer_ind = header_ind - 1
        while outer_ind >= 0 and stmts[outer_ind][0] >= header_width:
            outer_ind -= 1
        if outer_ind >= 0 and width - stmts[outer_ind][0] == usual_step(outer_ind + 1) != header_width - stmts[outer_ind][0]:
            return "expected more indentation (line " + str(get_ln(err_ind)) + " looks like it's in the same block, but it's indented by more)", header_ind
        if (
            width - header_width == usual_step(header_ind + 1) != stmts[header_ind + 1][0] - header_width
            # (it's the only statement that's indented by that much, except for ones that are supposed to be in its own block)
            and (
                all(stmt_width > stmts[header_ind + 1][0] for stmt_width, _ in stmts[header_ind + 2:err_ind])
                or starts_block(stmts[header_ind + 1][1]) and stmts[header_ind + 2][0] == stmts[header_ind + 1][0]
            )
        ):
            if stmts[header_ind + 1][1].startswith("="):
                return "expected something to assign to before '='", header_ind + 1
            return "unexpected indent (line " + str(get_ln(err_ind)) + " looks like it's in the same block, but it's indented by less)", header_ind + 1
        return None

    prev_width, prev_code = stmts[prev_ind]
    if starts_block(prev_code) or prev_ind < 1:
        return None
    before_width, before_code = stmts[prev_ind - 1]
    looks_like = "line " + str(get_ln(err_ind)) + " looks like it's in the same block, but it's indented by more"
    # (as in a 'def f(x):' followed by a line that isn't indented by enough)
    if before_width < prev_width and starts_block(before_code):
        if width - before_width == usual_step(prev_ind) != prev_width - before_width:
            return "expected more indentation (" + looks_like + ")", prev_ind
        return None
    # (as in one line that isn't indented in the middle of a block, where everything after it still is)
    if before_width >= width and not definition_start_re.match(prev_code) and err_ind + 1 < len(stmts) and stmts[err_ind + 1][0] >= width:
        same_ind = prev_ind - 1
        while same_ind >= 0 and stmts[same_ind][0] > width:
            same_ind -= 1
        if same_ind >= 0 and stmts[same_ind][0] == width:
            return "expected more indentation (" + looks_like + ", as is line " + str(get_ln(same_ind)) + ")", prev_ind
    return None


definition_start_re = lazy_regex(r"@|(?:(?:async|match|addpattern|copyclosure|recursive|yield|case)[ \t]+)*(?:def|class|data|union)\b")


# -----------------------------------------------------------------------------------------------------------------------
# FORMAT STRINGS:
# -----------------------------------------------------------------------------------------------------------------------

f_str_start_re = lazy_regex(r"[a-zA-Z]{1,3}[\"']")
# the text of a format string outside of its replacement fields, up to the next character that could end it
f_str_text_re = lazy_regex(r"""\\N\{[^{}"'\n]*\}|\\[^{}]|[^{}"'\n\\]+|.""", re.S)
f_str_conversion_re = lazy_regex(r"""!([ \t]*[^\s:{}"'!]*[ \t]*)""")
f_str_expr_token_re = lazy_regex(r"""(?P<space>[ \t\x0c\n]+)|(?P<comment>#[^\n]*)|(?P<name>\w+)|(?P<quote>["'])|(?P<op>!=|.)""", re.U | re.S)
unclosed_f_str_field_message = "unclosed open '{' in format string (escape braces by doubling to '{{' and '}}')"


def loc_to_line_col(source, loc):
    """Get the 0-based (line, column) of a location in the source."""
    return source.count("\n", 0, loc), loc - (source.rfind("\n", 0, loc) + 1)


def line_col_to_loc(source, line, col):
    """Get the location in the source of a 0-based line and column."""
    loc = 0
    for _ in range(line):
        loc = source.index("\n", loc) + 1
    return loc + col


def not_f_str_expr_message(text):
    """Say why the given code (without any strings or comments), which can be the value of an assignment, can't be a format string's
    expression, or return None."""
    if len(split_top_level(text, ";")) > 1:
        return "';' separates statements, so it can't go in a format string's expression"
    if find_top_level_assign(text) != -1:
        return "'=' assigns in a statement, so it can't go in a format string's expression (use '==' to compare, or '(name := value)' to assign)"
    if text.startswith("*"):
        return "a starred expression has to be in a tuple, list, or call (for a tuple, add a comma, as in '{*x,}')"
    return None


class FStrScanner(object):
    """Finds the expressions of the format string whose first quote is at start in source, which is code as it was written, and
    what's wrong with its text or the brackets in it, if anything, as an error with a message, a loc, and an endpoint. If it has a
    mistake in it, a quote like its own in an expression can either start a string there, as in f"{d["a"]}", or end the format string
    because there's a '}' missing, as in f"{x". quoted_string_regex matches a whole string."""

    def __init__(self, source, start, raw, quoted_string_regex, is_valid=False):
        self.source = source
        self.start = start
        self.raw = raw
        self.quoted_string_regex = quoted_string_regex
        self.is_valid = is_valid  # whether everything in it is known to be closed
        self.quote = source[start] * (3 if source.startswith(source[start] * 3, start) else 1)
        self.exprs = []  # the (start, end) of each expression
        self.fields = []  # where each replacement field that we're in starts
        self.message = self.loc = self.endpoint = None
        self.reached_end = False  # whether it's the end of the source that's the problem
        self.scan_text(start + len(self.quote))

    def found(self, message, loc, endpoint=None):
        """Record what's wrong."""
        self.message = message
        self.loc = loc
        self.endpoint = loc + 1 if endpoint is None else endpoint

    def scan_text(self, i):
        """Scan everything from i, which isn't in an expression, to the end of the format string."""
        source, quote = self.source, self.quote
        while i is not None and i < len(source):
            if source.startswith(quote, i):
                if self.fields:
                    self.found(unclosed_f_str_field_message, self.fields[-1])
                return
            char = source[i]
            if char == "\n" and len(quote) == 1:
                if self.fields:
                    self.found(unclosed_f_str_field_message, self.fields[-1])
                return
            # (as in Python, there aren't any escaped braces in format specs)
            if char in "{}" and not self.fields and source[i + 1:i + 2] == char:
                i += 2
            elif char == "{":
                self.fields.append(i)
                if len(self.fields) > 3:
                    self.found("format specifications can only be nested two deep, as in f'{x:{y:{z}}}'", i)
                    return
                i = self.scan_expr(i + 1)
            elif char == "}":
                if not self.fields:
                    self.found("single '}' in format string (escape braces by doubling to '{{' and '}}')", i)
                    return
                self.fields.pop()
                i += 1
            else:
                match = f_str_text_re.match(source, i)
                # (a raw string can't have an escape with braces in it)
                i = i + 1 if self.raw and match.group().startswith("\\N{") else match.end()
        if i is not None:
            self.reached_end = True
            if self.fields:
                self.found(unclosed_f_str_field_message, self.fields[-1])

    def scan_expr(self, start):
        """Scan the expression from start and what comes after it, up to the format spec or the end of the replacement field. Returns
        where that is, or None if there's something wrong."""
        source, quote = self.source, self.quote
        field_start = self.fields[-1]
        opens = []
        # (whether something that could be a value was right before this)
        after_operand = had_newline = False
        comment = nested_str = None
        i = start
        while i < len(source):
            match = f_str_expr_token_re.match(source, i)
            kind, text = match.lastgroup, match.group()
            if kind == "space":
                had_newline = had_newline or "\n" in text
            elif kind == "comment":
                comment = i
            elif kind == "quote":
                str_match = self.quoted_string_regex.match(source, i)
                if str_match is None or source.startswith(quote, i) and (
                    after_operand and not self.is_valid
                    # (as in the """ after '{x' that ends the format string and starts another)
                    or not str_match.group().startswith(quote)
                ):
                    if source.startswith(quote, i):
                        self.found_unclosed(opens)
                    else:
                        self.found(
                            "unclosed string (a string has to end on the line that it starts on, unless its quotes are tripled)"
                            if not source.startswith(text * 3, i) else "unclosed string (nothing closes the " + text * 3 + " here)",
                            i,
                        )
                    return None
                if source.startswith(quote, i) and "}" in str_match.group():
                    nested_str = i
                i = str_match.end()
                after_operand = had_newline = False
                continue
            # (as in a triple-quoted string with '{x' on one line of it)
            elif kind == "name" and had_newline and after_operand and not opens and text not in hard_keywords + ("matches", "then"):
                break
            elif text in open_chars:
                opens.append(i)
            elif text == "}" and not opens or text in ("!", ":") and not opens:
                return self.scan_field_end(start, i)
            elif text in close_chars:
                if not opens:
                    self.found("unmatched close '" + text + "'", i)
                    return None
                open_loc = opens.pop()
                if close_char_for(source[open_loc]) != text:
                    self.found("mismatched open '" + source[open_loc] + "' and close '" + text + "'", open_loc, i + 1)
                    return None
            if kind not in ("space", "comment"):
                # (a prefix is part of the string after it)
                is_prefix = re.match(r"[a-zA-Z]{1,3}[\"']", source[i:i + 4]) is not None and all(char in "bdfrtuBDFRTU" for char in text)
                after_operand = text in close_chars or kind == "name" and text not in hard_keywords + ("matches", "then") and not is_prefix
                had_newline = False
            i = match.end()
        else:
            self.reached_end = True
        if nested_str is not None and len(quote) == 1:
            self.found("unclosed string (a string has to end on the line that it starts on, unless its quotes are tripled)", nested_str)
        elif comment is not None and quote in source[comment:].split("\n", 1)[0]:
            self.found("unclosed open '{' in format string (the '#' after it starts a comment, which goes on until the end of the line)", field_start)
        else:
            self.found_unclosed(opens)
        return None

    def found_unclosed(self, opens):
        """Record that the last of the given brackets, or else the replacement field, isn't closed."""
        if opens:
            self.found("unclosed open '" + self.source[opens[-1]] + "'", opens[-1])
        else:
            self.found(unclosed_f_str_field_message, self.fields[-1])

    def scan_field_end(self, start, end):
        """Scan what comes after the expression from start to end. Returns where what's after that is, or None if there's something wrong."""
        self.exprs.append((start, end))
        if not self.source[start:end].strip():
            self.found("empty expression in format string", self.fields[-1], end + 1)
            return None
        if self.source[end] == "!":
            match = f_str_conversion_re.match(self.source, end)
            if match.group(1).rstrip() not in ("r", "s", "a"):
                self.found("invalid conversion '" + match.group().strip() + "' in format string (expected '!r', '!s', or '!a')", end, end + len(match.group().rstrip()))
                return None
            end = match.end()
            if self.source[end:end + 1] not in (":", "}"):
                self.found(unclosed_f_str_field_message, self.fields[-1])
                return None
        # (the end of the field is left for scan_text)
        return end + 1 if self.source[end] == ":" else end


# -----------------------------------------------------------------------------------------------------------------------
# ANYTHING ELSE:
# -----------------------------------------------------------------------------------------------------------------------


unexpected_token_re = lazy_regex(
    r"[^\W\d]\w*|\d[\w.]*|(?:[^\W\d]\w*)?" + strwrapper + r"\d+" + unwrapper + r"|\\?\\\d+" + unwrapper + r"|[()\[\]{},;`]|[^\s\w()\[\]{},;`" + strwrapper + r"]+",
    re.U,
)


def unexpected_token(original, endpoint):
    """Get (a message about what's at endpoint, which is as far as parsing the processed source original got, where that is) for when
    there's nothing better to say."""
    # (the parser can stop partway through a name, as when it starts with a keyword)
    word_start = endpoint - len(re.search(r"\w*\Z", original[line_bounds(original, endpoint)[0]:endpoint], re.U).group(0))
    if re.match(r"\w", original[endpoint:endpoint + 1], re.U) and re.match(r"[^\W\d]", original[word_start:word_start + 1], re.U):
        endpoint = word_start
    # (in brackets, the next token can be on the next line)
    loc = endpoint + len(original[endpoint:]) - len(original[endpoint:].lstrip(" \t\x0c"))
    token_match = unexpected_token_re.match(original, loc)
    token = "" if token_match is None else token_match.group(0).rstrip(indent_chars)
    if not token or token.startswith("#"):
        return "unexpected end of the line", code_end(original[:loc])
    return "unexpected string" if strwrapper in token else "unexpected '" + token + "'", loc


def get_ln_func(adjust, original):
    """Make a get_ln for diagnose_parse_error from the compiler's line number adjustment."""
    return lambda index: adjust(lineno(index, original))
