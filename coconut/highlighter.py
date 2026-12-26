#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Syntax highlighting for Coconut code.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# ----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

from pygments import highlight
from pygments.lexers import Python3Lexer, PythonConsoleLexer
from pygments.token import Text, Operator, Keyword, Name, Number, String
from pygments.lexer import words, bygroups, combined, default, include, using, this
from pygments.util import shebang_matches
from pygments.formatters import Terminal256Formatter

from coconut.constants import (
    highlight_builtins,
    new_operators,
    tabideal,
    default_encoding,
    code_exts,
    shebang_regex,
    magic_methods,
    template_ext,
    highlight_exceptions,
    main_prompt,
    style_env_var,
    default_style,
    fake_styles,
)
from coconut.terminal import logger

# -----------------------------------------------------------------------------------------------------------------------
# PATTERNS:
# -----------------------------------------------------------------------------------------------------------------------

# (website/build.py converts all of the lexer's patterns to JavaScript, whose \w and \b only know about ASCII, and which doesn't
#  have everything that Python's regexes do)

identifier = Python3Lexer.uni_name

# (what's on the next line is only part of the same statement after a backslash or in brackets)
space = r"(?:[^\S\n]|\\\s)+"

# up to three levels of brackets
parens = r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)"

# not after a backslash, which makes a word a name, or a dot, which makes it an attribute
word_start = r"(?<![\\.])"

# the start of a name or a keyword, other than the keywords that can come after a name, so that a soft keyword before this isn't
#  a name (for what isn't ASCII, this only has to tell letters from operators)
letter = r"(?:[^\W\d]|[^\x00-\xbf\xd7\xf7\u2000-\u2bff])"
word_ahead = r"(?!(?:and|as|async" + space + r"(?:match" + space + r")?for|else|for|from|if|import|in|is|matches|not" + space + r"in|or|then|where)\b)\\?" + letter

# the start of a value or a pattern, where what could also be an operator after a name isn't if there's only space before it
value_ahead = r"(?:" + word_ahead + r"|[\d\"'{(\[]|(?:==|\*\*?|[-+~<])[^\s=])"

# the soft keywords, except where they're names
soft_keywords = word_start + r"(?::?(?:" + r"|".join((
    r"(?:match|case|cases|then|matches)(?=" + space + value_ahead + r")",
    # (an infix check with nothing before it, as in x matches `f` or case `f` y:, but not matches `f` x or case `f` x)
    r"matches(?=" + space + r"`)(?<=[^\s(\[{,:][^\S\n]matches)",
    r"case(?=" + space + r"`[^`\n]*`[^\n]*(?::|\s=\s))",
    r"match(?=" + space + r"(?:async" + space + r")?(?:for|with)\b)(?<=[^\s(\[{,:]\smatch)",
    r"(?:addpattern|copyclosure|recursive)(?=" + space + r"(?:addpattern|async|case|class|copyclosure|data|def|match|recursive|yield)\b)",
    r"type(?=" + space + r"(?:" + word_ahead + r"|[\"'])|\s*" + parens + r"\s*(?:->|\u2192)|\s*\((?:[^()]|\([^()]*\))*;|(?<=:type)" + space + r"\()",
    r"final(?=" + space + word_ahead + r")",
    r"lazy(?=" + space + r"(?:from|import)\b)",
    r"operator(?=" + space + r"(?:" + word_ahead + r"|(?![=:]\s)[^\s\w()\[\]{},;#\"'`]+\w*\s*(?:[,;)#]|$)))",
    # (x where: and x = where:, but not if where:)
    r"where(?=\s*:(?![:=]))(?<=[^\s(\[{,:]\swhere)" + r"".join(
        r"(?<!\b" + kwd + r"\swhere)" for kwd in ("and", "as", "case", "elif", "except", "for", "if", "in", "is", "lambda", "match", "not", "or", "while", "with")
    ),
)) + r")\b|\u03bb(?!\w))"

# the operators that are more than one character, which can have an = after them (although only some of those are operators)
operators = r"(?:" + r"|".join(new_operators) + r"|\*\*|//|<<|>>)(?:(?<![^?]\?)=(?!=))?|==|[-+*/%&|^<>!:]=(?!=)|\.\.\."

# a custom operator (if there's nothing right next to it, since otherwise it could be two operators), but not the .> of (.> 1)
custom_operator = r"(?<=[\s(])(?!(?<=\()\.[^\s)]*\s)[-+*/%&|^~<>=!?$@.]{2,}(?=[\s),;])"


# -----------------------------------------------------------------------------------------------------------------------
# LEXERS:
# -----------------------------------------------------------------------------------------------------------------------


def lenient_add_filter(self, *args, **kwargs):
    """Disables the raiseonerror filter."""
    if args and args[0] != "raiseonerror":
        self.original_add_filter(*args, **kwargs)


class CoconutPythonLexer(Python3Lexer):
    """Coconut-style Python syntax highlighter."""
    name = "coconut_python"
    aliases = ["coconut_python", "coconut_py", "coconut_python3", "coconut_py3"]
    filenames = ["*" + template_ext]

    def __init__(self, stripnl=False, stripall=False, ensurenl=True, tabsize=tabideal, encoding=default_encoding):
        """Initialize the Python syntax highlighter."""
        Python3Lexer.__init__(self, stripnl=stripnl, stripall=stripall, ensurenl=ensurenl, tabsize=tabsize, encoding=encoding)
        self.original_add_filter, self.add_filter = self.add_filter, lenient_add_filter


class CoconutPythonConsoleLexer(PythonConsoleLexer):
    """Coconut-style Python console syntax highlighter."""
    name = "coconut_pycon"
    aliases = ["coconut_pycon", "coconut_pycon3"]
    filenames = []

    def __init__(self, stripnl=False, stripall=False, ensurenl=True, tabsize=tabideal, encoding=default_encoding, python3=True):
        """Initialize the Python console syntax highlighter."""
        PythonConsoleLexer.__init__(self, stripnl=stripnl, stripall=stripall, ensurenl=ensurenl, tabsize=tabsize, encoding=encoding, python3=python3)
        self.original_add_filter, self.add_filter = self.add_filter, lenient_add_filter


def make_tokens():
    """Get the rules for highlighting Coconut."""
    # (copying the lists too, so that this doesn't change Python3Lexer)
    tokens = dict((state, rules[:]) for state, rules in Python3Lexer.tokens.items())

    # (the versions of Pygments for old Pythons don't highlight what's in f-strings, so they don't have separate states for f-strings
    #  or the expressions in them, and those for Python 2 only accept a py_str as the name of a state)
    has_expr = "expr" in tokens
    expr = "expr" if has_expr else "root"

    tokens[expr] = [
        # (only for speed)
        (r"[^\S\n]+", Text),
        (soft_keywords, Keyword),
        (r"(?i)(?=[bru]{0,2}[dft][bdfrt]{0,2}[\"'])", bygroups(), py_str("prefixed-string")),
        include("numbers"),
        (custom_operator, Operator),
        (operators, Operator),
    ] + tokens[expr] + [
        # (custom operators can have anything in them)
        (r"[^\w\s]", Operator),
    ]

    tokens["root"] = [
        (r"^" + main_prompt.strip(), Operator),
        # (unlike in Pygments, a backslash can be before a quote, and there can be a d in the prefix)
        (
            r"^([^\S\n]*)([rRuUbBdD]{0,3})(\"\"\"(?:[^\\]|\\[\s\S])*?\"\"\"|'''(?:[^\\]|\\[\s\S])*?''')",
            bygroups(Text, String.Affix, String.Doc),
        ),
        (word_start + r"(:?(?:data|union))(" + space + r")(?=" + word_ahead + r")", bygroups(Keyword, Text), py_str("classname")),
        # (case(...) =, match for ... in ..., match with ..., and where: are only keywords at the start of a line, since they'd be names anywhere else,
        #  and case(x) on its own is a call)
        (r"^([^\S\n]*)(:?(?:case(?=\()(?!\((?:[^()\n]|\([^()\n]*\))*\)[^\S\n]*(?:#|$))|match(?=" + space + r"(?:async" + space + r")?(?:for|with)\b)|where(?=\s*:\s*(?:#|$))))", bygroups(Text, Keyword)),
        # def x `op` y
        (
            r"(def)(" + space + r")(" + parens + r"|\\?" + identifier + r")?(\s*)(`)(\s*)((?:" + identifier + r"\s*\.\s*)*\\?)(" + identifier + r")(\s*)(`)",
            bygroups(Keyword, Text, using(this), Text, Operator, Text, using(this), Name.Function, Text, Operator),
        ),
        (r"def(?=\s*\()", Keyword),
    ] + tokens["root"]
    # (soft_keywords has these)
    tokens[py_str("soft-keywords")] = []

    # what can be before the name in a definition
    tokens[py_str("before-name")] = [
        (r"(final)(" + space + r")(?=" + word_ahead + r")", bygroups(Keyword, Text)),
        (r"\\", Text),
        # (the A of def A.f(x))
        (r"(" + identifier + r")(\s*)(\.)(\s*)(?=\\?" + letter + r")", bygroups(Name, Text, Operator, Text)),
    ]
    tokens["funcname"] = [
        include("before-name"),
        include("magicfuncs"),
        # (as opposed to a parameter, as in def x + y or def x => y)
        (identifier + r"(?=\s*(?:[(\[;#]|:(?!:)|=(?![=>])|$))", Name.Function, py_str("#pop")),
        default(py_str("#pop")),
    ]
    tokens["classname"] = [
        include("before-name"),
    ] + tokens["classname"] + [
        default(py_str("#pop")),
    ]

    # strings that Pygments (or an old version of it) doesn't have, which are those with a d, f, or t in the prefix
    escape_state = py_str("stringescape")
    f_escape_state = py_str("fstringescape") if has_expr else escape_state
    tokens[py_str("prefixed-string")] = []
    for quote, state in (('"""', "tdq"), ("'''", "tsq"), ('"', "dq"), ("'", "sq")):
        quote_type = String.Single if "'" in quote else String.Double
        raw_state = py_str(state + "s")
        raw_f_state = py_str(state + "f") if has_expr else raw_state
        tokens["prefixed-string"] += [
            (r"(?i)((?=[bdfrtu]*r)[bdfrtu]*[ft][bdfrtu]*)(" + quote + r")", bygroups(String.Affix, quote_type), raw_f_state),
            (r"(?i)([bdfrtu]*[ft][bdfrtu]*)(" + quote + r")", bygroups(String.Affix, quote_type), combined(f_escape_state, raw_f_state)),
            (r"(?i)([bdfrtu]*r[bdfrtu]*)(" + quote + r")", bygroups(String.Affix, quote_type), raw_state),
            (r"(?i)([bdfrtu]+)(" + quote + r")", bygroups(String.Affix, quote_type), combined(escape_state, raw_state)),
        ]
        if len(quote) == 3:
            # (a quote after a backslash doesn't end a raw string either)
            for string_state in set((raw_state, raw_f_state)):
                tokens[string_state] = [(r"\\[\\\"']", String.Escape)] + tokens[string_state]
    tokens["prefixed-string"].append(default(py_str("#pop")))
    if has_expr:
        # (statement lambdas in f-strings)
        tokens["expr-keywords"] += [
            (r"def\b", Keyword),
        ]

    tokens["builtins"] += [
        (words(highlight_builtins, prefix=r"(?<!\.)", suffix=r"\b"), Name.Builtin),
        (words(highlight_exceptions, prefix=r"(?<!\.)", suffix=r"\b"), Name.Exception),
    ]
    tokens["numbers"] = [
        (r"0[bB][01_]+", Number.Integer),
        (r"0[oO][0-7_]+", Number.Integer),
        (r"0[xX][\da-fA-F_]+", Number.Integer),
        # (but not the . of 1..2 or 1.real)
        (r"(?:\d[\d_]*(?:\.\d[\d_]*|\.(?=[eE][-+]?\d|[jJiI]\b)|\.(?![.\w]))?|\.\d[\d_]*)(?:[eE][-+]?\d[\d_]*)?(?:[jJiI]\b)?", Number.Integer),
    ]
    tokens["magicfuncs"] += [
        (words(magic_methods, suffix=r"\b"), Name.Function.Magic),
    ]
    return tokens


class CoconutLexer(Python3Lexer):
    """Coconut syntax highlighter."""
    name = "coconut"
    aliases = ["coconut", "coco", "coc"]
    filenames = ["*" + ext for ext in code_exts]

    tokens = make_tokens()

    def __init__(self, stripnl=False, stripall=False, ensurenl=True, tabsize=tabideal, encoding=default_encoding):
        """Initialize the Python syntax highlighter."""
        Python3Lexer.__init__(self, stripnl=stripnl, stripall=stripall, ensurenl=ensurenl, tabsize=tabsize, encoding=encoding)
        self.original_add_filter, self.add_filter = self.add_filter, lenient_add_filter

    def analyse_text(text):
        return shebang_matches(text, shebang_regex)


def highlight_coconut_for_terminal(code):
    """Highlight Coconut code for the terminal."""
    style = os.getenv(style_env_var, default_style)
    if style not in fake_styles:
        try:
            return highlight(code, CoconutLexer(), Terminal256Formatter(style=style))
        except Exception:
            logger.log_exc()
    return code
