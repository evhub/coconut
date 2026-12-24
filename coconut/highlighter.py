#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Evan Hubinger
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
from pygments.token import Text, Operator, Keyword, Name, Number
from pygments.lexer import words, bygroups
from pygments.util import shebang_matches
from pygments.formatters import Terminal256Formatter

from coconut.constants import (
    highlight_builtins,
    keyword_vars,
    new_operators,
    tabideal,
    default_encoding,
    code_exts,
    reserved_vars,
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


class CoconutLexer(Python3Lexer):
    """Coconut syntax highlighter."""
    name = "coconut"
    aliases = ["coconut", "coco", "coc"]
    filenames = ["*" + ext for ext in code_exts]

    # (copying the lists too, so that this doesn't change Python3Lexer)
    tokens = dict((state, rules[:]) for state, rules in Python3Lexer.tokens.items())
    tokens["root"] = [
        (main_prompt.strip(), Operator),
        (r"|".join(new_operators), Operator),
        # (what's after data or union is only a name being defined if it's a name on the same line, as opposed to when data
        #  is a variable, as in 'data if data else []'; and the website runs these patterns in JavaScript, whose \w is ASCII)
        (
            r'(?<![\\.\w])(?:(:?match)((?:[^\S\n]|\\\s)+))?(:?data|:?union)((?:[^\S\n]|\\\s)+)(?=[^\W\d]|[^\x00-\x7f])(?!(?:' + r"|".join(keyword_vars + reserved_vars) + r')\b)',
            bygroups(Keyword, Text, Keyword, Text), py_str("classname"),
        ),
        (r'def(?=\s*\()', Keyword),
    ] + tokens["root"]
    # (this is what root and the expressions in f-strings use, but the versions of Pygments for old Pythons don't have it)
    #  (and those for Python 2 only accept a py_str as the name of a new state)
    tokens[py_str("expr")] = [
        (r"|".join(new_operators), Operator),
    ] + tokens.get("expr", [])
    # (custom operators can have these in them)
    tokens["expr" if "expr" in Python3Lexer.tokens else "root"] += [
        (r"[!?$]", Operator),
    ]
    tokens["keywords"] += [
        # (neither escaped names nor attributes are keywords)
        (words(reserved_vars, prefix=r"(?<![\\.]):?", suffix=r"\b"), Keyword),
    ]
    tokens["builtins"] += [
        (words(highlight_builtins, suffix=r"\b"), Name.Builtin),
        (words(highlight_exceptions, suffix=r"\b"), Name.Exception),
    ]
    tokens["numbers"] = [
        (r"0b[01_]+", Number.Integer),
        (r"0o[0-7_]+", Number.Integer),
        (r"0x[\da-fA-F_]+", Number.Integer),
        (r"\d[\d_]*(\.\d[\d_]*)?((e|E)[\d_]+)?(j|J|i|I)?", Number.Integer),
    ] + tokens["numbers"]
    tokens["magicfuncs"] += [
        (words(magic_methods, suffix=r"\b"), Name.Function.Magic),
    ]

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
