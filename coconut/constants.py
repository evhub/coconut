#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Fred Buchanan, Claude
License: Apache 2.0
Description: This file contains all the global constants used across Coconut.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import os
import string
import platform
import re
import datetime as dt
from warnings import warn
from collections import defaultdict

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def fixpath(path):
    """Uniformly format a path."""
    return os.path.normpath(os.path.realpath(os.path.expanduser(path)))


def get_bool_env_var(env_var, default=None):
    """Get a boolean from an environment variable."""
    boolstr = os.getenv(env_var, "").lower()
    if boolstr in ("true", "yes", "on", "1", "t"):
        return True
    elif boolstr in ("false", "no", "off", "0", "f"):
        return False
    else:
        if boolstr not in ("", "none", "default"):
            warn("{env_var} has invalid value {value!r} (defaulting to {default})".format(env_var=env_var, value=os.getenv(env_var), default=default))
        return default


def get_path_env_var(env_var, default):
    """Get a path from an environment variable."""
    return fixpath(os.getenv(env_var, default))


# -----------------------------------------------------------------------------------------------------------------------
# VERSION CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

version_banner = "Coconut " + VERSION_STR

if DEVELOP:
    version_tag = "develop"
else:
    version_tag = "v" + VERSION

version_tuple = tuple(VERSION.split("."))

WINDOWS = os.name == "nt"
# (WebAssembly, e.g. Pyodide in the browser, where C extensions can't be installed and there are no processes or threads)
WASM = sys.platform in ("emscripten", "wasi")
PYPY = platform.python_implementation() == "PyPy"
CPYTHON = platform.python_implementation() == "CPython"
PY26 = sys.version_info < (2, 7)
PY32 = sys.version_info >= (3, 2)
PY33 = sys.version_info >= (3, 3)
PY34 = sys.version_info >= (3, 4)
PY35 = sys.version_info >= (3, 5)
PY36 = sys.version_info >= (3, 6)
PY37 = sys.version_info >= (3, 7)
PY38 = sys.version_info >= (3, 8)
PY39 = sys.version_info >= (3, 9)
PY310 = sys.version_info >= (3, 10)
PY311 = sys.version_info >= (3, 11)
PY312 = sys.version_info >= (3, 12)
PY313 = sys.version_info >= (3, 13)
PY314 = sys.version_info >= (3, 14)
IPY = (
    PY36
    and (PY311 or not PYPY)
    and not (PYPY and WINDOWS)
    and sys.version_info[:2] != (3, 7)
)
MYPY = (
    # (MyPy 1.19, the last version to support Python 3.9, gets many of the built-in stubs' types wrong)
    PY310
    and not PYPY
)
# Pyright is the type checker the test suite checks against by default (MyPy is also tested)
PYRIGHT = (
    PY310
    and not PYPY
)
LSP = PY39

XONSH = (
    PY35
    and not (PYPY and PY39)
    and (PY38 or not PY36)
)
NUMPY = (
    not PYPY
    and (PY2 or PY34)
)

py_version_str = sys.version.split()[0]

# -----------------------------------------------------------------------------------------------------------------------
# PYPARSING CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# set this to False only ever temporarily for ease of debugging
use_fast_pyparsing_reprs = get_bool_env_var("COCONUT_FAST_PYPARSING_REPRS", True)

warn_on_multiline_regex = False
warn_on_undefined_ParseResults_name = False

default_whitespace_chars = " \t\f"  # the only non-newline whitespace Python allows

varchars = string.ascii_letters + string.digits + "_"

use_computation_graph_env_var = "COCONUT_USE_COMPUTATION_GRAPH"

num_displayed_timing_items = 100

save_new_cache_items = get_bool_env_var("COCONUT_ALLOW_SAVE_TO_CACHE", True)

cache_validation_info = DEVELOP

reverse_any_of_env_var = "COCONUT_REVERSE_ANY_OF"
reverse_any_of = get_bool_env_var(reverse_any_of_env_var, False)

# below constants are experimentally determined to maximize performance

use_packrat_parser = True  # True also gives us better error messages
packrat_cache_size = None  # only works because final() clears the cache

# (streamlining the grammar takes about as long as parsing 20 lines, and parsing with it afterwards isn't any faster)
streamline_grammar_for_len = None

use_pyparsing_cache_file = True

adaptive_any_of_env_var = "COCONUT_ADAPTIVE_ANY_OF"
use_adaptive_any_of = get_bool_env_var(adaptive_any_of_env_var, True)

use_line_by_line_parser = False

# the length of the files that aren't compiled with incremental parsing: 0 for always disabled; float("inf") for always enabled
#  (this determines when compiler.util.enable_incremental_parsing() is used)
# incremental parsing reuses the failures from parsing a file before, but doesn't memoize successes, and has to keep every
#  failure (and, for the cache file, load and save them), which takes longer than parsing everything again: from 1 KB to
#  40 KB, compiling a file for the first time takes 1.9x as long as without incremental parsing, with 3-4x the memory, and
#  recompiling it after an edit takes 1.2-1.5x as long (or, without a cache file, as in the language server, 1.0-1.25x)
incremental_parsing_env_var = "COCONUT_INCREMENTAL_PARSING"
disable_incremental_for_len = 40960 if get_bool_env_var(incremental_parsing_env_var, False) else 0

# note that _parseIncremental produces much smaller caches
use_incremental_if_available = False

# these only apply to use_incremental_if_available, not compiler.util.enable_incremental_parsing()
default_incremental_cache_size = None
repeatedly_clear_incremental_cache = True
never_clear_incremental_cache = False
# also applies to compiler.util.enable_incremental_parsing() if incremental_mode_cache_successes is True
incremental_use_hybrid = True

# this is what gets used in compiler.util.enable_incremental_parsing()
incremental_mode_cache_size = None
incremental_cache_limit = 2097152  # clear cache when it gets this large
incremental_texts_limit = 8  # how many whole files incremental parsing keeps the cache items of (see forget_old_incremental_texts)
incremental_mode_cache_successes = False  # if False, also disables hybrid mode
require_cache_clear_frac = 0.3125  # require that at least this much of the cache must be cleared on each cache clear

use_left_recursion_if_available = False

# -----------------------------------------------------------------------------------------------------------------------
# COMPILER CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# set these to True only ever temporarily for ease of debugging
embed_on_internal_exc = get_bool_env_var("COCONUT_EMBED_ON_INTERNAL_EXC", False)
test_computation_graph_pickling = False

# should be the minimal ref count observed by maybe_copy_elem
min_observed_ref_count = (
    defaultdict(lambda: 2, attach=1) if PY314
    else 4 if PY311
    else 5
)

minimum_recursion_limit = 128
# shouldn't be raised any higher to avoid stack overflows
default_recursion_limit = 1920

if sys.getrecursionlimit() < default_recursion_limit:
    sys.setrecursionlimit(default_recursion_limit)

# modules that numpy-like arrays can live in
jax_numpy_modules = (
    "jaxlib",
)
pandas_modules = (
    "pandas",
)
xarray_modules = (
    "xarray",
)
numpy_modules = (
    "numpy",
    "torch",
) + (
    jax_numpy_modules
    + pandas_modules
    + xarray_modules
)

legal_indent_chars = " \t"  # the only Python-legal indent chars

non_syntactic_newline = "\f"  # must be a single character

lazy_get_func = "_coconut_lazy_get"

# type checkers see anonymous namedtuples as instances of generic NamedTuple classes named with this prefix and their
#  field names (see anon_namedtuple_type_name), using type variables named with the other prefix and their index
anon_namedtuple_type_prefix = "_coconut_anon_namedtuple"
anon_namedtuple_typevar_prefix = "_coconut_anon_T"

# how many times to try to terminate child processes on exit (they can get respawned),
#  and how long to wait for them to exit each time before killing them
kill_children_max_rounds = 5
kill_children_timeout = 3

# how often the processes that compile files for another one check whether it's still there
parent_check_interval = 1  # seconds

# how deeply to nest the cases of a match for the sake of type checkers (well below the 100 levels of indentation that Python
#  allows in total, which includes everything that the match is in and the code that checks its patterns)
max_match_nesting = 20

# how many asserts that narrow types for type checkers in a loop in the body of a try can each be in a try of their own, which
#  Pyright takes exponentially long to check (see Compiler.narrowing_assert_proc)
max_narrowing_tries_in_loop = 12

# about how many times type checkers can check what's in nested calls before they get split up for them (see
#  coconut/compiler/nested_calls.py), with MyPy, and for all of the ones that a loop assigns anything from put together
max_nested_call_checks = 200
max_nested_call_checks_in_loop = 50

# how many method calls with lambdas can be in each other's lambdas before MyPy gets shown something else for them, since it checks
#  what's in each one once for each type in the union that it's called on, if it is one
max_nested_method_calls = 1

# how many variants a union, and a generic one, has to have for MyPy not to see those whose fields refer to a union as the tuple of
#  their fields, which it would take too long to check (see Compiler.data_mypy_item_type)
min_mypy_nominal_variants = 10
min_mypy_nominal_generic_variants = 6

# how long the repr of a value shown in the error message of a failed assert can be
max_assert_msg_repr_len = 1000

# how much of the source of a pattern to show in the error raised when it doesn't match
max_shown_pattern_len = 500

# the most characters of the parameters of a lambda to show in a warning about it
max_shown_lambda_params_len = 60

# both must be in ascending order and must be unbroken with no missing 2 num vers
#  and must be kept in sync with eols and targets below
supported_py2_vers = (
    (2, 6),
    (2, 7),
)
supported_py3_vers = (
    (3, 2),
    (3, 3),
    (3, 4),
    (3, 5),
    (3, 6),
    (3, 7),
    (3, 8),
    (3, 9),
    (3, 10),
    (3, 11),
    (3, 12),
    (3, 13),
    (3, 14),
    (3, 15),
)

# the newest version of Python whose syntax Coconut supports (all valid code for that version is valid Coconut)
newest_py3_ver_str = ".".join(str(num) for num in supported_py3_vers[-1])

# must be in ascending order and kept up-to-date with https://devguide.python.org/versions
py_vers_with_eols = (
    # (target, eol date)
    ("38", dt.datetime(2024, 11, 1)),
    ("39", dt.datetime(2025, 11, 1)),
    ("310", dt.datetime(2026, 11, 1)),
    ("311", dt.datetime(2027, 11, 1)),
    ("312", dt.datetime(2028, 11, 1)),
    ("313", dt.datetime(2029, 11, 1)),
    ("314", dt.datetime(2030, 11, 1)),
    ("315", dt.datetime(2031, 11, 1)),
)

# must match supported vers above and must be replicated in DOCS
specific_targets = (
    "2",
    "27",
    "3",
    "33",
    "34",
    "35",
    "36",
    "37",
    "38",
    "39",
    "310",
    "311",
    "312",
    "313",
    "314",
    "315",
)
pseudo_targets = {
    "universal": "",
    "univ": "",
    "26": "2",
    "32": "3",
}

targets = ("",) + specific_targets

template_ext = ".py_template"

default_encoding = "utf-8"

# ignored at the start of Coconut code, as in Python
byte_order_mark = "\ufeff"

hash_prefix = "# __coconut_hash__ = "
hash_sep = "\x00"

reserved_prefix = "_coconut"

# prefer Compiler.get_temp_var to proliferating more vars here
none_coalesce_var = reserved_prefix + "_x"
func_var = reserved_prefix + "_func"
lazy_item_var = reserved_prefix + "_lazy_item"
# what the names of the functions that statement lambdas are compiled to start with
lambda_func_start = reserved_prefix + "_lambda_"
is_data_var = reserved_prefix + "_is_data"
starred_data_var = reserved_prefix + "_data_starred"
# (a variable of a comprehension that needed a new name has this before its name, with a number and an underscore in between if
#  that's taken)
comp_var_prefix = reserved_prefix + "_comp_"
# (the base class of a union, which type checkers see as the Union of its variants, has this before its name)
union_base_prefix = reserved_prefix + "_union_"
# (and the variable that makes type checkers look at it before its base class has this)
union_type_prefix = reserved_prefix + "_union_type_"
# the class that makes them look at a generic union before its variants, and the alias for Never that makes them look at what the
#  variants are tuples of before it, have these (see Compiler.recursive_union_types)
type_first_prefix = reserved_prefix + "_type_first_"
union_never_prefix = reserved_prefix + "_never_type_"
data_fields_prefix = reserved_prefix + "_data_fields_"
data_items_prefix = reserved_prefix + "_data_items_"
data_tuple_prefix = reserved_prefix + "_data_tuple_"
data_pattern_prefix = reserved_prefix + "_data_pattern_"
# (for the fields that MyPy sees keyword patterns for an Expected as matching)
named_field_prefix = reserved_prefix + "_named_"
data_pattern_field_prefix = "_" + reserved_prefix + "_data_field_"
custom_op_var = reserved_prefix + "_op"
data_defaults_var = reserved_prefix + "_data_defaults"

# the groups of methods of the tuple of its fields that a data type that defines some of them should define all of, since
#  the rest still use its fields (see Compiler.warn_inconsistent_data_methods), plus the sequence methods that go with them
#  but that it doesn't need to define, since by default they go through them (reversed() through __len__ and __getitem__,
#  and $[...] through __getitem__), and the operators that define the comparisons in operator function definitions
data_seq_methods = ("__iter__", "__getitem__", "__len__")
# (the sequence methods that tuple has its own versions of, rather than going through its others, as a Sequence does)
data_seq_search_methods = ("__contains__", "count", "index")
data_optional_seq_methods = ("__reversed__", "__iter_getitem__")
data_cmp_methods = ("__lt__", "__le__", "__gt__", "__ge__")
data_cmp_ops = {
    "__eq__": "==",
    "__lt__": "<",
    "__le__": "<=",
    "__gt__": ">",
    "__ge__": ">=",
}
# the operators of tuple that data types replace with ones that return NotImplemented (type checkers see a data type whose
#  body defines any of them as getting them first from _coconut.data_ops; see Compiler.make_datadef)
data_tuple_ops = ("__add__", "__mul__", "__rmul__")
# the other methods of tuple that a data type can define with types that don't match tuple's (type checkers see a data type that
#  defines any of them as getting them first from the class for it in _coconut.data_own; __iter__ isn't one of them, since type
#  checkers see a data type that defines it as a tuple of what it gives instead, nor is __len__, since len needs an int)
data_own_methods = data_cmp_methods + ("__contains__", "__getitem__", "__reversed__", "count", "index")

# the methods other than class methods that take their class as their first argument
implicit_cls_methods = ("__new__", "__init_subclass__", "__class_getitem__")

# prefer Matcher.get_temp_var to proliferating more vars here
match_first_arg_var = reserved_prefix + "_match_first_arg"
# (what the first parameter of a pattern-matching method that takes its class first is called, since type checkers require
#  a name like it there; Python mangles it, so that, as with match_first_arg_var, nothing can pass it by keyword or refer to
#  it by accident; see Compiler.match_func_first_arg)
match_cls_arg_var = "__cls"
match_to_args_var = reserved_prefix + "_match_args"
# (the length of match_to_args_var, which pattern-matching functions that check it get once; see match_args_len_code)
match_to_args_len_var = match_to_args_var + "_len"
match_to_kwargs_var = reserved_prefix + "_match_kwargs"
function_match_error_var = reserved_prefix + "_FunctionMatchError"
match_set_name_var = reserved_prefix + "_match_set_name"
match_temp_var = reserved_prefix + "_match_temp"
# (what the temporary variables that nothing needs once a pattern has been matched are called; see Compiler.class_temp_vars_proc)
pattern_temp_var_names = frozenset(("match_to", "match_check", "match_temp", "match_result", "case_match_to", "case_match_check", "case_fact"))

# should match reserved_compiler_symbols below
openindent = "\u204b"  # reverse pilcrow
closeindent = "\xb6"  # pilcrow
strwrapper = "\u25b6"  # black right-pointing triangle
early_passthrough_wrapper = "\u2038"  # caret
lnwrapper = "\u2021"  # double dagger
unwrapper = "\u23f9"  # stop square
errwrapper = "\u24d8"  # circled letter i
tempsep = "\u22ee"  # vertical ellipsis
funcwrapper = "def:"

# must be tuples for .startswith / .endswith purposes
indchars = (openindent, closeindent, "\n")
comment_chars = ("#", lnwrapper)

# open_chars and close_chars MUST BE IN THE SAME ORDER
open_chars = "([{"  # opens parenthetical
close_chars = ")]}"  # closes parenthetical

str_chars = "'\""  # string open/close chars

# together should include all the constants defined above
delimiter_symbols = tuple(open_chars + close_chars + str_chars) + (
    strwrapper,
    early_passthrough_wrapper,
    unwrapper,
    "`",
    ":",
    ",",
    ";",
) + indchars + comment_chars
reserved_compiler_symbols = delimiter_symbols + (
    reserved_prefix,
    errwrapper,
    tempsep,
    funcwrapper,
)

tabideal = 4  # spaces to indent code for displaying

# built-ins that are often piped into by mistake as calls with all but their last argument (as in xs |> map(f), rather
#  than xs |> map$(f), which raises a TypeError), with how many positional arguments a call of each one needs; piping
#  into a call of one with fewer than that is warned about (unless the name is assigned or imported in the file)
pipe_into_call_builtin_min_args = {
    # (these all take a function or size first and then what to work on)
    "map": 2,
    "filter": 2,
    "starmap": 2,
    "reduce": 2,
    "takewhile": 2,
    "dropwhile": 2,
    "scan": 2,
    "fmap": 2,
    "groupsof": 2,
    "windowsof": 2,
    "collectby": 2,
    "mapreduce": 2,
    "process_map": 2,
    "thread_map": 2,
    # (and these don't return functions, so piping into a call of one with nothing to work on, like xs |> list(),
    #  is never what's meant)
    "sorted": 1,
    "list": 1,
    "tuple": 1,
    "set": 1,
    "frozenset": 1,
    "sum": 1,
    "len": 1,
    "min": 1,
    "max": 1,
    "any": 1,
    "all": 1,
    "enumerate": 1,
    "reversed": 1,
    "flatten": 1,
    "reiterable": 1,
    "consume": 1,
    "print": 1,
    "str": 1,
    "repr": 1,
    "bytes": 1,
    "int": 1,
    "float": 1,
    "bool": 1,
    "dict": 1,
    "abs": 1,
    "round": 1,
    "next": 1,
    "iter": 1,
    "zip": 1,
    "range": 1,
}
# (the same for the methods of a string literal, as in xs |> ", ".join(), where a single argument is what's missing, and
#  which never return functions)
pipe_into_call_str_methods = (
    "join",
    "format",
    "startswith",
    "endswith",
    "find",
    "index",
    "rfind",
    "rindex",
    "count",
    "partition",
    "rpartition",
    "removeprefix",
    "removesuffix",
    "center",
    "ljust",
    "rjust",
    "zfill",
    "translate",
)
justify_len = 79  # ideal line length

taberrfmt = 2  # spaces to indent exceptions
min_squiggles_in_err_msg = 1
default_max_err_msg_lines = 10
# (how much of a line that's longer than this to show)
max_err_msg_line_len = 300

# how many warnings about the same thing (if they're ones that get limited) to show for each file
max_repeated_warnings = 3

# how many syntax errors to show for each file, and how many lines to parse again to find them (as many as the file has, times the first,
#  plus the second)
max_syntax_errs = 20
max_reparsed_lines_factor = 3
min_reparsed_lines = 1000

# for pattern-matching
default_matcher_style = "python warn"
wildcard = "_"
# what wildcards in patterns become in the assignment targets that type checkers see for them
match_wildcard_target = "_coconut_wildcard"

# how far back to look for the name before a call's ( or a keyword argument's =, and for the ( of the call that an argument is in
max_name_lookbehind = 200
max_call_arg_lookbehind = 10000

in_place_op_funcs = {
    "|?>=": "_coconut_none_pipe",
    "|?*>=": "_coconut_none_star_pipe",
    "|?**>=": "_coconut_none_dubstar_pipe",
    "<?|=": "_coconut_back_none_pipe",
    "<*?|=": "_coconut_back_none_star_pipe",
    "<**?|=": "_coconut_back_none_dubstar_pipe",
    "..=": "_coconut_back_compose",
    "<..=": "_coconut_back_compose",
    "..>=": "_coconut_forward_compose",
    "<*..=": "_coconut_back_star_compose",
    "..*>=": "_coconut_forward_star_compose",
    "<**..=": "_coconut_back_dubstar_compose",
    "..**>=": "_coconut_forward_dubstar_compose",
    "<?..=": "_coconut_back_none_compose",
    "..?>=": "_coconut_forward_none_compose",
    "<*?..=": "_coconut_back_none_star_compose",
    "..?*>=": "_coconut_forward_none_star_compose",
    "<**?..=": "_coconut_back_none_dubstar_compose",
    "..?**>=": "_coconut_forward_none_dubstar_compose",
}

# for update sections, (.<path> <op>= <value>), maps each augmented assignment operator
#  to a function that computes the new value as (old, value) => old <op> value
#  (these are evaluated in the header, so they can use anything defined there)
update_op_funcs = {
    "+=": "_coconut.operator.add",
    "-=": "_coconut.operator.sub",
    "*=": "_coconut.operator.mul",
    "/=": "_coconut.operator.truediv",
    "//=": "_coconut.operator.floordiv",
    "%=": "_coconut.operator.mod",
    "**=": "_coconut.operator.pow",
    "@=": "_coconut_matmul",
    "&=": "_coconut.operator.and_",
    "|=": "_coconut.operator.or_",
    "^=": "_coconut.operator.xor",
    "<<=": "_coconut.operator.lshift",
    ">>=": "_coconut.operator.rshift",
    "??=": "_coconut_none_coalesce",
    # like the :: operator, but without the laziness, since the value has already been evaluated
    "::=": "lambda a, b: _coconut_flatten((a, b))",
    "|>=": "_coconut_pipe",
    "|*>=": "_coconut_star_pipe",
    "|**>=": "_coconut_dubstar_pipe",
    "<|=": "_coconut_back_pipe",
    "<*|=": "_coconut_back_star_pipe",
    "<**|=": "_coconut_back_dubstar_pipe",
}
update_op_funcs.update(in_place_op_funcs)

# for type checking update sections, maps each operator to the expression that type checkers see as the new value
#  given the old value and the update's value (other operators only get their path checked)
update_check_formats = {
    "=": "{value}",
    "+=": "({old}) + ({value})",
    "-=": "({old}) - ({value})",
    "*=": "({old}) * ({value})",
    "/=": "({old}) / ({value})",
    "//=": "({old}) // ({value})",
    "%=": "({old}) % ({value})",
    "**=": "({old}) ** ({value})",
    "@=": "({old}) @ ({value})",
    "&=": "({old}) & ({value})",
    "|=": "({old}) | ({value})",
    "^=": "({old}) ^ ({value})",
    "<<=": "({old}) << ({value})",
    ">>=": "({old}) >> ({value})",
    "??=": "({old} if {old} is not None else {value})",
    "|>=": "({value})({old})",
    "|*>=": "({value})(*{old})",
    "|**>=": "({value})(**{old})",
    "<|=": "({old})({value})",
    "<*|=": "({old})(*{value})",
    "<**|=": "({old})(**{value})",
}

# the flags allowed in a "# coconut: <flags>" directive at the top of a file, mapped to
#  the compiler attribute and value that they set while compiling that file
file_directive_flags = {
    "--strict": ("strict", True),
    "--pure": ("pure", True),
    "--no-tco": ("no_tco", True),
    "--no-wrap-types": ("no_wrap", True),
    "--use-mypy-types": ("use_mypy_types", True),
}

# deprecated flags still allowed in "# coconut: <flags>" directives, mapped to the flags that replace them
deprecated_file_directive_flags = {
    "--no-infer-variance": "--use-mypy-types",
}

op_func_protocols = {
    "add": "_coconut_SupportsAdd",
    "minus": "_coconut_SupportsMinus",
    "mul": "_coconut_SupportsMul",
    "pow": "_coconut_SupportsPow",
    "truediv": "_coconut_SupportsTruediv",
    "floordiv": "_coconut_SupportsFloordiv",
    "mod": "_coconut_SupportsMod",
    "and": "_coconut_SupportsAnd",
    "xor": "_coconut_SupportsXor",
    "or": "_coconut_SupportsOr",
    "lshift": "_coconut_SupportsLshift",
    "rshift": "_coconut_SupportsRshift",
    "matmul": "_coconut_SupportsMatmul",
    "inv": "_coconut_SupportsInv",
    "lt": "_coconut_SupportsLt",
    "le": "_coconut_SupportsLe",
    "gt": "_coconut_SupportsGt",
    "ge": "_coconut_SupportsGe",
}

allow_explicit_keyword_vars = (
    "async",
    "await",
)

keyword_vars = (
    "and",
    "as",
    "assert",
    "break",
    "class",
    "continue",
    "def",
    "del",
    "elif",
    "else",
    "except",
    "finally",
    "for",
    "from",
    "global",
    "if",
    "import",
    "in",
    "is",
    "lambda",
    "not",
    "or",
    "pass",
    "raise",
    "return",
    "try",
    "while",
    "with",
    "yield",
    "nonlocal",
) + allow_explicit_keyword_vars

const_vars = (
    "True",
    "False",
    "None",
)

# names that can be backslash-escaped
reserved_vars = (
    "data",
    "match",
    "case",
    "cases",
    "where",
    "final",
    "addpattern",
    "then",
    "operator",
    "type",
    "copyclosure",
    "recursive",
    "lazy",
    "matches",
    "union",
    "\u03bb",  # lambda
)

# words that can't be what a type expression (type <type>) starts with when they come after type (without a backslash), since
#  they either can come after any name, as in type is int, or can't be the start of a type at all
not_after_type_keyword_vars = tuple(kwd for kwd in keyword_vars if kwd != "async") + ("matches", "then", "where", "\u03bb")

# constants from other languages, and the Python constants to use instead
other_language_constants = {
    "true": "True",
    "TRUE": "True",
    "false": "False",
    "FALSE": "False",
    "null": "None",
    "NULL": "None",
    "nullptr": "None",
    "nil": "None",
    "none": "None",
    "undefined": "None",
    "Nothing": "None",
}

# what other languages call keywords, when they start a statement with a name after them, as in 'delete x', and the keywords to use instead
other_language_keywords = {
    "delete": "del",
    "throw": "raise",
    "include": "import",
    "require": "import",
    "using": "import",
}

# functions from other languages, and what to use instead, when they're used as functions
other_language_functions = {
    "typeof": "type",
    "instanceof": "isinstance",
    "length": "len",
    "strlen": "len",
    "parseInt": "int",
    "parseFloat": "float",
    "toString": "str",
    "foldl": "reduce",
    "zipWith": "map",
    "takeWhile": "takewhile",
    "dropWhile": "dropwhile",
    "putStrLn": "print",
    "printf": "print",
    "printfn": "print",
    "groupBy": "collectby",
    "group_by": "collectby",
    "chunksOf": "groupsof",
    "chunk_every": "groupsof",
    "chunk": "groupsof",
    "chunks": "groupsof",
    "chunked": "groupsof",
    "batched": "groupsof",
    "sliding_window": "windowsof",
    "windowed": "windowsof",
    "zip_with": "map",
    "zipwith": "map",
    "concat": "flatten",
    "accumulate": "scan",
    "identity": "ident",
    "println": "print",
}

# functions from other languages that can't be replaced with just another name, when they're used as functions, and what to do instead
other_language_function_advice = {
    "foldr": "to fold from the right, use 'xs |> reversed |> reduce$((acc, x) => ..., ?, init)'",
    "fold": "to fold from the left, use 'xs |> reduce$((acc, x) => ..., ?, init)'",
    "fold_left": "to fold from the left, use 'xs |> reduce$((acc, x) => ..., ?, init)'",
    "concatMap": "use 'xs |> map$(f) |> flatten'",
    "flatMap": "use 'xs |> map$(f) |> flatten'",
    "flat_map": "use 'xs |> map$(f) |> flatten'",
    "head": "to get the first item, use 'xs[0]', or 'xs$[0]' for any iterable, or 'match [x] + rest in xs:' for both the first item and the rest",
    "tail": "to get everything after the first item, use 'xs[1:]', or 'xs$[1:]' for any iterable, or 'match [x] + rest in xs:' for both the first item and the rest",
    "first": "to get the first item, use 'xs[0]', or 'xs$[0]' for any iterable",
    "last": "to get the last item, use 'xs[-1]', or 'xs$[-1]' for any iterable",
    "take": "to get the first n items, use 'xs[:n]', or 'xs$[:n]' for any iterable",
    "drop": "to get everything after the first n items, use 'xs[n:]', or 'xs$[n:]' for any iterable",
    "islice": "to slice any iterable, use 'xs$[start:stop]'",
    "chain": "to join iterables lazily, use 'xs :: ys', or 'flatten(xss)' for an iterable of iterables",
    "pairwise": "for each item with the one after it, use 'xs |> windowsof$(2)'",
    "partition": "to split items by whether they pass a test, use 'xs |> collectby$(f)', which gives a dictionary with the items for 'True' and 'False'",
    "unique": "for each different item once, use 'list(dict.fromkeys(xs))'",
    "distinct": "for each different item once, use 'list(dict.fromkeys(xs))'",
    "compose": "to compose functions, use 'f ..> g', which calls 'f' first, or 'f <.. g', which calls 'g' first",
    "partial": "to partially apply a function, use 'f$(x)'",
    "curry": "to call a function with only some of its arguments, partially apply it, as in 'f$(x)'",
    "uncurry": "to call a function with the items of a tuple, use 'pair |*> f', or 'f(*pair)'",
    "foreach": "to do something for each item for its side effects, use 'for x in xs:'",
    "for_each": "to do something for each item for its side effects, use 'for x in xs:'",
    "fst": "to get the first item of a pair, use 'pair[0]', or '.[0]' as a function",
    "snd": "to get the second item of a pair, use 'pair[1]', or '.[1]' as a function",
    "tap": "to call a function on a value for its side effects and keep the value, use 'x |> ident$(side_effect=f)'",
    "replicate": "to repeat an item, use '[x] * n'",
    "mapM_": "to call a function for each item for its side effects, use 'for x in xs: f(x)'",
    "forM_": "to do something for each item for its side effects, use 'for x in xs:'",
    "sprintf": "to put values in a string, use an f-string, as in 'f\"{x}\"'",
    "failwith": "to raise an error, use 'raise ValueError(...)'",
    "failwithf": "to raise an error, use 'raise ValueError(...)'",
    "panic": "to raise an error, use 'raise ValueError(...)'",
    "mod": "for the remainder, use 'x % y'",
    "div": "for integer division, use 'x // y'",
}

# what other languages call the results of functions that can fail, when they're used like classes, and what to do instead
other_language_results = {
    "Ok": "Expected(result)",
    "Err": "Expected(error=err)",
    "Right": "Expected(result)",
    "Left": "Expected(error=err)",
}

# types from other languages, and the types to use instead
other_language_types = dict(
    ((name, "int") for name in ("i8", "i16", "i32", "i64", "i128", "u8", "u16", "u32", "u64", "u128", "usize", "isize", "Int", "Integer")),
    f32="float",
    f64="float",
    Double="float",
    String="str",
    Bool="bool",
    Boolean="bool",
    Vec="list",
    Array="list",
    HashMap="dict",
    HashSet="set",
)
# (these are also likely names for something else, so they're only taken to be types in type annotations)
other_language_annotations = {
    "number": "float",
    "string": "str",
    "boolean": "bool",
    "double": "float",
    "void": "None",
    "unit": "None",
}
other_language_generic_types = {
    "Option": "for the type of a value that can be None, put a '?' after its type, as in 'int?'",
    "Maybe": "for the type of a value that can be None, put a '?' after its type, as in 'int?'",
    "Result": "for a result or an exception, use 'Expected[T, E]', or, for other kinds of errors, define a 'union' of your own",
    "Either": "for a result or an exception, use 'Expected[T, E]', or, for other kinds of errors, define a 'union' of your own",
}

# what's often used from the standard library without remembering to import it, and where it's from
often_unimported_names = dict(
    (name, module)
    for module, names in (
        ("typing", (
            "Any", "Callable", "ClassVar", "Final", "Generic", "Iterable", "Iterator", "List", "Dict", "Literal", "Mapping", "NamedTuple", "Optional",
            "Protocol", "Self", "Sequence", "TypedDict", "TypeVar", "Union", "Never", "NoReturn", "assert_never", "Awaitable", "AsyncIterable",
            "AsyncIterator", "Coroutine", "Generator", "Hashable", "MutableMapping", "TypeAlias", "overload", "cast",
        )),
        ("dataclasses", ("dataclass",)),
        ("enum", ("Enum",)),
        ("abc", ("ABC", "abstractmethod")),
        ("pathlib", ("Path",)),
        ("collections", ("Counter", "defaultdict", "deque", "namedtuple")),
        ("functools", ("cached_property", "lru_cache", "total_ordering", "wraps")),
        ("itertools", ("combinations", "permutations")),
        ("operator", ("attrgetter", "itemgetter")),
        ("contextlib", ("contextmanager",)),
        ("datetime", ("datetime", "timedelta")),
        ("decimal", ("Decimal",)),
        ("fractions", ("Fraction",)),
    )
    for name in names
)
# (as in 'math.pi')
often_unimported_modules = ("asyncio", "functools", "itertools", "json", "math", "operator", "os", "random", "re", "sys", "time")

# (in the modules that functional languages have for lists and other collections)
other_language_collection_functions = {
    "map": "map",
    "filter": "filter",
    "fold": "reduce",
    "foldl": "reduce",
    "fold_left": "reduce",
    "reduce": "reduce",
    "scan": "scan",
    "length": "len",
    "sum": "sum",
    "max": "max",
    "min": "min",
    "sort": "sorted",
    "sorted": "sorted",
    "rev": "reversed",
    "reverse": "reversed",
    "zip": "zip",
    "concat": "flatten",
    "group_by": "collectby",
    "groupBy": "collectby",
    "chunk_every": "groupsof",
    "chunkBySize": "groupsof",
    "windowed": "windowsof",
    "to_list": "list",
    "toList": "list",
    "ofSeq": "list",
}

# functions (and constants) that other languages have in modules that are always available, and what to use instead
other_language_module_functions = {
    "List": other_language_collection_functions,
    "Seq": other_language_collection_functions,
    "Array": other_language_collection_functions,
    "Enum": other_language_collection_functions,
    "Stream": other_language_collection_functions,
    "IO": {
        "puts": "print",
    },
    "Math": dict(
        ((name, "math." + name) for name in (
            "floor", "ceil", "trunc", "sqrt", "pow", "exp", "log", "log2", "log10", "hypot", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
        )),
        max="max",
        min="min",
        abs="abs",
        round="round",
        random="random.random",
        PI="math.pi",
        E="math.e",
    ),
    "JSON": {
        "parse": "json.loads",
        "stringify": "json.dumps",
    },
}

# what other languages wrap optional values in
other_language_optional_types = ("Some", "Just")

# deprecated Coconut built-ins (which --strict disables) and what to use instead
# methods that change their object in place and return None, with what returns a changed copy instead
in_place_method_alternatives = {
    "sort": "sorted",
    "reverse": "reversed",
}

deprecated_builtin_replacements = {
    "of": "call",
    "parallel_map": "process_map",
    "concurrent_map": "thread_map",
    "recursive_iterator": "recursive_generator",
    "prepattern": "addpattern",
    "datamaker": "makedata",
}
# those that are just other names for their replacements
deprecated_builtin_aliases = ("of", "parallel_map", "concurrent_map", "recursive_iterator")

# the forms of typing (and collections.abc) that Coconut has its own type annotation syntax for, which --strict
#  disallows in type annotations, by where they come from (Concatenate has its own syntax only inside a Callable)
coconut_type_syntax_forms = {
    "typing.Callable": "Callable",
    "typing_extensions.Callable": "Callable",
    "collections.abc.Callable": "Callable",
    "typing.Optional": "Optional",
    "typing_extensions.Optional": "Optional",
    "typing.Union": "Union",
    "typing_extensions.Union": "Union",
    "typing.Tuple": "Tuple",
    "typing_extensions.Tuple": "Tuple",
    "typing.Sequence": "Sequence",
    "typing_extensions.Sequence": "Sequence",
    "collections.abc.Sequence": "Sequence",
    "typing.Iterable": "Iterable",
    "typing_extensions.Iterable": "Iterable",
    "collections.abc.Iterable": "Iterable",
    "typing.Concatenate": "Concatenate",
    "typing_extensions.Concatenate": "Concatenate",
}

# names that Python 3 gives the class that they're used in, which Python 2 has to be told
super_names = (
    # (not py_super, which always has to be given its arguments on Python 2)
    "super",
    "__class__",
)

# functions that shouldn't be TCOd, since they look at the frame that they're called from, or since type checkers give calls
#  of them special treatment: built-ins, what has to be imported to get a function, and the modules that they're all in (each
#  of which only applies where the name is known to be that; see Compiler.known_import_targets)
untcoable_builtins = (
    "locals",
    "globals",
    "super",
    "py_super",
)
untcoable_imports = {
    "cast": ("typing.cast", "typing_extensions.cast"),
    "exc_info": ("sys.exc_info",),
}
untcoable_modules = (
    "sys",
    "traceback",
    "typing",
    "typing_extensions",
)

# functions that look at the frames above the one that they're called from: what calls them itself isn't TCOd, since the function
#  that calls TCOd functions in a loop would be one of those (calling warnings.warn with a stacklevel does that too, and each
#  of these only applies where it's known to be what's called; see Compiler.looks_at_callers)
frame_inspecting_funcs = (
    "sys._getframe",
    "sys._getframemodulename",
    "inspect.currentframe",
    "inspect.stack",
    "traceback.extract_stack",
    "traceback.format_stack",
    "traceback.print_stack",
)

# what has to be imported to call any of those, or warnings.warn (see Compiler.looks_at_callers)
frame_inspecting_imports = frozenset(
    imported
    for func in frame_inspecting_funcs + ("warnings.warn",)
    for imported in (func, func.split(".", 1)[0])
)

# regexes for the header functions that shouldn't be TCOd
untcoable_header_funcs = (
    # x matches <pattern> just calls a match function, which doesn't need tco
    r"_coconut_matches(_builder)?_[0-9]+",
)

# regexes for all of the above
untcoable_funcs = (
    untcoable_builtins
    + tuple(sorted(untcoable_imports))
    + tuple(module + r"\.[a-zA-Z0-9_.]+" for module in untcoable_modules)
    + untcoable_header_funcs
)

# the built-ins that are generic types, so what they're subscripted with in a type annotation is always types
generic_builtins = (
    "dict",
    "frozenset",
    "list",
    "set",
    "tuple",
    "type",
)

# calls of these built-ins with a generator expression use it up before they return, so the generator expression
#  can't go on to use its function's variables after tail recursion elimination has given them new values (which is only
#  relied on where the name is known to be the built-in; see Compiler.known_import_targets)
gen_expr_consuming_builtins = (
    "all",
    "any",
    "dict",
    "frozenset",
    "list",
    "max",
    "min",
    "next",
    "reduce",
    "set",
    "sorted",
    "sum",
    "tuple",
)

# the built-ins that return an iterator that keeps the functions and iterators that it's given without calling or iterating over
#  any of them until it's iterated over itself, and those of them that never end
infinite_iter_builtins = (
    "cycle",
    "iterate",
    "unfold",
)
lazy_iter_builtins = infinite_iter_builtins + (
    "cartesian_product",
    "dropwhile",
    "enumerate",
    "filter",
    "flatten",
    "groupsof",
    "map",
    "multi_enumerate",
    "reiterable",
    "reversed",
    "scan",
    "starmap",
    "takewhile",
    "thread_map",
    "windowsof",
    "zip",
    "zip_longest",
)

# the built-ins that return a function that keeps the functions that it's given without calling any of them until it's called itself
func_making_builtins = (
    "and_then",
    "const",
    "flip",
    "lift",
    "lift_apart",
)

# tail calls to these built-ins aren't tail call optimized, since they never return a tail call themselves, so it would
#  only slow them down (calls of what they return, as in 'return getattr(self, name)(node)', still are, and so are calls
#  of anything that might not be the built-in, such as the user's own 'any'; see Compiler.known_import_targets)
tco_unneeded_builtins = (
    "abs",
    "all",
    "any",
    "bool",
    "bytes",
    "chr",
    "dict",
    "divmod",
    "enumerate",
    "filter",
    "float",
    "format",
    "frozenset",
    "hash",
    "id",
    "int",
    "isinstance",
    "issubclass",
    "iter",
    "len",
    "list",
    "map",
    "max",
    "min",
    "next",
    "ord",
    "pow",
    "print",
    "range",
    "repr",
    "reversed",
    "round",
    "set",
    "sorted",
    "str",
    "sum",
    "tuple",
    "type",
    "zip",
    # Coconut built-ins
    "all_equal",
    "call",
    "cartesian_product",
    "collectby",
    "const",
    "consume",
    "count",
    "cycle",
    "dropwhile",
    "flatten",
    "flip",
    "fmap",
    "groupsof",
    "ident",
    "lift",
    "makedata",
    "derive_data_methods",
    "mapreduce",
    "multi_enumerate",
    "multiset",
    "reduce",
    "reiterable",
    "scan",
    "starmap",
    "takewhile",
    "tee",
    "windowsof",
)

# nor are tail calls to these header functions and classes, which can't return a tail call either: everything in the
#  _coconut namespace, like the set that s{...} compiles to on some targets, and what Coconut's own syntax compiles to
#  calls of, like partials (f$(x)), operator sections ((.+1)), compositions (f ..> g), and implicit calls (f x), but not
#  statement lambdas (_coconut_lambda_N), which are the user's own functions
tco_unneeded_header_funcs = (
    r"_coconut\.[a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*",
    "_coconut_arr_concat_op",
    "_coconut_attritemgetter",
    "_coconut_back_compose",
    "_coconut_back_dubstar_compose",
    "_coconut_back_dubstar_pipe",
    "_coconut_back_none_compose",
    "_coconut_back_none_dubstar_compose",
    "_coconut_back_none_dubstar_pipe",
    "_coconut_back_none_pipe",
    "_coconut_back_none_star_compose",
    "_coconut_back_none_star_pipe",
    "_coconut_back_pipe",
    "_coconut_back_star_compose",
    "_coconut_back_star_pipe",
    "_coconut_base_compose",
    "_coconut_bool_and",
    "_coconut_bool_or",
    "_coconut_builtin_partial",
    "_coconut_call_or_coefficient",
    "_coconut_chain",
    "_coconut_chain_op",
    "_coconut_comma_op",
    "_coconut_complex_partial",
    "_coconut_dict_merge",
    "_coconut_dubstar_pipe",
    "_coconut_eager_thunk",
    "_coconut_flatten",
    "_coconut_forward_compose",
    "_coconut_forward_dubstar_compose",
    "_coconut_forward_none_compose",
    "_coconut_forward_none_dubstar_compose",
    "_coconut_forward_none_star_compose",
    "_coconut_forward_star_compose",
    "_coconut_frozendict",
    "_coconut_if_op",
    "_coconut_implicit_lambda",
    "_coconut_in",
    "_coconut_iter_getitem",
    "_coconut_lambda_partial",
    "_coconut_lazy_list",
    "_coconut_left_section",
    "_coconut_map",
    "_coconut_matmul",
    "_coconut_minus",
    "_coconut_mk_anon_namedtuple",
    "_coconut_mk_dict",
    "_coconut_multiset",
    "_coconut_none_coalesce",
    "_coconut_none_dubstar_pipe",
    "_coconut_none_pipe",
    "_coconut_none_star_pipe",
    "_coconut_not_in",
    "_coconut_partial",
    "_coconut_pipe",
    "_coconut_py_str",
    "_coconut_star_pipe",
    "_coconut_type",
    "_coconut_update",
    "_coconut_updater",
)

tco_unneeded_funcs = tco_unneeded_builtins + tco_unneeded_header_funcs

# all the functions that user code could define its own version of that tail calls to aren't tail call optimized
shadowable_no_tco_funcs = frozenset(tco_unneeded_builtins + untcoable_builtins + tuple(untcoable_imports))

# modules that what's imported from under the name of a built-in is that built-in, or, for the ones in itertools, does the
#  same thing in the same way
modules_of_builtins = (
    "builtins",
    "__builtin__",
    "functools",
    "itertools",
    "coconut.__coconut__",
    "__coconut__",
)

# the modules that a star import is known not to replace any built-ins from, and what it gets of what's in untcoable_imports
star_importable_modules = {
    "typing": ("cast",),
    "typing_extensions": ("cast",),
}

new_to_old_stdlib = {
    # new_name: (old_name, before_version_info)
    "builtins": ("__builtin__", (3,)),
    "configparser": ("ConfigParser", (3,)),
    "copyreg": ("copy_reg", (3,)),
    "dbm.gnu": ("gdbm", (3,)),
    "queue": ("Queue", (3,)),
    "reprlib": ("repr", (3,)),
    "socketserver": ("SocketServer", (3,)),
    "_thread": ("thread", (3,)),
    "tkinter": ("Tkinter", (3,)),
    "http.cookiejar": ("cookielib", (3,)),
    "http.cookies": ("Cookie", (3,)),
    "html.entities": ("htmlentitydefs", (3,)),
    "html.parser": ("HTMLParser", (3,)),
    "http.client": ("httplib", (3,)),
    "tkinter.tix": ("Tix", (3,)),
    "tkinter.ttk": ("ttk", (3,)),
    "tkinter.constants": ("Tkconstants", (3,)),
    "tkinter.dnd": ("Tkdnd", (3,)),
    "tkinter.colorchooser": ("tkColorChooser", (3,)),
    "tkinter.commondialog": ("tkCommonDialog", (3,)),
    "tkinter.filedialog": ("tkFileDialog", (3,)),
    "tkinter.font": ("tkFont", (3,)),
    "tkinter.messagebox": ("tkMessageBox", (3,)),
    "tkinter.simpledialog": ("tkSimpleDialog", (3,)),
    "urllib.robotparser": ("robotparser", (3,)),
    "xmlrpc.client": ("xmlrpclib", (3,)),
    "xmlrpc.server": ("SimpleXMLRPCServer", (3,)),
    "urllib.request": ("urllib2", (3,)),
    "urllib.error": ("urllib2", (3,)),
    "urllib.parse": ("urllib", (3,)),
    "pickle": ("cPickle", (3,)),
    "collections.abc": ("collections", (3, 3)),
    "_dummy_thread": ("dummy_thread", (3,)),
    # ./ in old_name denotes from ... import ...
    "io.StringIO": ("StringIO./StringIO", (2, 7)),
    "io.BytesIO": ("cStringIO./StringIO", (2, 7)),
    "importlib.reload": ("imp./reload", (3, 4)),
    "itertools.filterfalse": ("itertools./ifilterfalse", (3,)),
    "itertools.zip_longest": ("itertools./izip_longest", (3,)),
    "math.gcd": ("fractions./gcd", (3, 5)),
    "time.process_time": ("time./clock", (3, 3)),
    "shlex.quote": ("pipes./quote", (3, 3)),

    # third-party backports
    "asyncio": ("trollius", (3, 4)),
    "enum": ("aenum", (3, 4)),
    "contextlib.asynccontextmanager": ("async_generator./asynccontextmanager", (3, 7)),
    "contextlib.aclosing": ("async_generator./aclosing", (3, 10)),
    "inspect.isasyncgen": ("async_generator./isasyncgen", (3, 6)),
    "inspect.isasyncgenfunction": ("async_generator./isasyncgenfunction", (3, 6)),
    "sys.get_asyncgen_hooks": ("async_generator./get_asyncgen_hooks", (3, 6)),
    "sys.set_asyncgen_hooks": ("async_generator./set_asyncgen_hooks", (3, 6)),
    "string.templatelib": ("tstr", (3, 14)),
    "builtins.ExceptionGroup": ("exceptiongroup./ExceptionGroup", (3, 11)),
    "builtins.BaseExceptionGroup": ("exceptiongroup./BaseExceptionGroup", (3, 11)),

    # typing_extensions (even though we have special support for getting
    #  these from typing, we need to do this for the sake of type checkers)
    "typing.AsyncContextManager": ("typing_extensions./AsyncContextManager", (3, 6)),
    "typing.AsyncGenerator": ("typing_extensions./AsyncGenerator", (3, 6)),
    "typing.AsyncIterable": ("typing_extensions./AsyncIterable", (3, 6)),
    "typing.AsyncIterator": ("typing_extensions./AsyncIterator", (3, 6)),
    "typing.Awaitable": ("typing_extensions./Awaitable", (3, 6)),
    "typing.ChainMap": ("typing_extensions./ChainMap", (3, 6)),
    "typing.ClassVar": ("typing_extensions./ClassVar", (3, 6)),
    "typing.ContextManager": ("typing_extensions./ContextManager", (3, 6)),
    "typing.Coroutine": ("typing_extensions./Coroutine", (3, 6)),
    "typing.Counter": ("typing_extensions./Counter", (3, 6)),
    "typing.DefaultDict": ("typing_extensions./DefaultDict", (3, 6)),
    "typing.Deque": ("typing_extensions./Deque", (3, 6)),
    "typing.NamedTuple": ("typing_extensions./NamedTuple", (3, 6)),
    "typing.NewType": ("typing_extensions./NewType", (3, 6)),
    "typing.NoReturn": ("typing_extensions./NoReturn", (3, 6)),
    "typing.overload": ("typing_extensions./overload", (3, 6)),
    "typing.Text": ("typing_extensions./Text", (3, 6)),
    "typing.Type": ("typing_extensions./Type", (3, 6)),
    "typing.TYPE_CHECKING": ("typing_extensions./TYPE_CHECKING", (3, 6)),
    "typing.get_type_hints": ("typing_extensions./get_type_hints", (3, 6)),
    "typing.OrderedDict": ("typing_extensions./OrderedDict", (3, 7)),
    "typing.final": ("typing_extensions./final", (3, 8)),
    "typing.Final": ("typing_extensions./Final", (3, 8)),
    "typing.Literal": ("typing_extensions./Literal", (3, 8)),
    "typing.Protocol": ("typing_extensions./Protocol", (3, 8)),
    "typing.runtime_checkable": ("typing_extensions./runtime_checkable", (3, 8)),
    "typing.TypedDict": ("typing_extensions./TypedDict", (3, 8)),
    "typing.get_origin": ("typing_extensions./get_origin", (3, 8)),
    "typing.get_args": ("typing_extensions./get_args", (3, 8)),
    "typing.Annotated": ("typing_extensions./Annotated", (3, 9)),
    "typing.Concatenate": ("typing_extensions./Concatenate", (3, 10)),
    "typing.ParamSpec": ("typing_extensions./ParamSpec", (3, 10)),
    "typing.ParamSpecArgs": ("typing_extensions./ParamSpecArgs", (3, 10)),
    "typing.ParamSpecKwargs": ("typing_extensions./ParamSpecKwargs", (3, 10)),
    "typing.TypeAlias": ("typing_extensions./TypeAlias", (3, 10)),
    "typing.TypeGuard": ("typing_extensions./TypeGuard", (3, 10)),
    "typing.is_typeddict": ("typing_extensions./is_typeddict", (3, 10)),
    "typing.assert_never": ("typing_extensions./assert_never", (3, 11)),
    "typing.assert_type": ("typing_extensions./assert_type", (3, 11)),
    "typing.clear_overloads": ("typing_extensions./clear_overloads", (3, 11)),
    "typing.dataclass_transform": ("typing_extensions./dataclass_transform", (3, 11)),
    "typing.get_overloads": ("typing_extensions./get_overloads", (3, 11)),
    "typing.LiteralString": ("typing_extensions./LiteralString", (3, 11)),
    "typing.Never": ("typing_extensions./Never", (3, 11)),
    "typing.NotRequired": ("typing_extensions./NotRequired", (3, 11)),
    "typing.reveal_type": ("typing_extensions./reveal_type", (3, 11)),
    "typing.Required": ("typing_extensions./Required", (3, 11)),
    "typing.Self": ("typing_extensions./Self", (3, 11)),
    "typing.TypeVarTuple": ("typing_extensions./TypeVarTuple", (3, 11)),
    "typing.Unpack": ("typing_extensions./Unpack", (3, 11)),
    "typing.override": ("typing_extensions./override", (3, 12)),
    "typing.TypeAliasType": ("typing_extensions./TypeAliasType", (3, 12)),
    "typing.get_original_bases": ("typing_extensions./get_original_bases", (3, 12)),
    "types.get_original_bases": ("typing_extensions./get_original_bases", (3, 12)),
    "collections.abc.Buffer": ("typing_extensions./Buffer", (3, 12)),
    "typing.TypeIs": ("typing_extensions./TypeIs", (3, 13)),
    "typing.ReadOnly": ("typing_extensions./ReadOnly", (3, 13)),
    "typing.NoDefault": ("typing_extensions./NoDefault", (3, 13)),
    "typing.get_protocol_members": ("typing_extensions./get_protocol_members", (3, 13)),
    "typing.is_protocol": ("typing_extensions./is_protocol", (3, 13)),
    "types.CapsuleType": ("typing_extensions./CapsuleType", (3, 13)),
    "warnings.deprecated": ("typing_extensions./deprecated", (3, 13)),
    "typing.evaluate_forward_ref": ("typing_extensions./evaluate_forward_ref", (3, 14)),
    "annotationlib.Format": ("typing_extensions./Format", (3, 14)),
    "annotationlib.get_annotations": ("typing_extensions./get_annotations", (3, 14)),
    "annotationlib.type_repr": ("typing_extensions./type_repr", (3, 14)),
    "io.Reader": ("typing_extensions./Reader", (3, 14)),
    "io.Writer": ("typing_extensions./Writer", (3, 14)),
    "typing.TypeForm": ("typing_extensions./TypeForm", (3, 15)),
    "typing.NoExtraItems": ("typing_extensions./NoExtraItems", (3, 15)),
    "typing.disjoint_base": ("typing_extensions./disjoint_base", (3, 15)),
}

# all the packages outside of the standard library that compiled code can need, which it only imports once it needs them (see
#  missing_package in the header for what happens then if they're missing, and all_reqs for what installs them)
external_packages = {
    # module: (package on PyPI, what needs it, (first Python it's available for, first one after that it isn't available for),
    #  first Python that doesn't need it), where None is for no such Python
    "typing_extensions": ("typing_extensions", "newer features of typing need", ((2, 7), None), None),
    "exceptiongroup": ("exceptiongroup", "except* clauses and ExceptionGroup need", ((3, 7), None), (3, 11)),
    "tstr": ("tstr", 'template strings (t"...") need', ((3, 10), None), (3, 14)),
    "async_generator": ("async_generator", "async generators compiled with --target 3.5 need", ((3, 5), None), None),
    "anyio": ("anyio", "async_map needs", ((3, 6), None), None),
    "numpy": ("numpy", "Coconut's support for arrays needs", ((2, 7), None), None),
    "trollius": ("trollius", "async functions need", ((2, 7), (3,)), (3, 5)),
    "aenum": ("aenum", "enum needs", ((2, 7), None), (3, 4)),
    "backports.functools_lru_cache": ("backports.functools-lru-cache", "memoize needs", ((2, 6), None), (3, 2)),
    # (these are for the modules by the same names, so whatever needs them just imports them)
    "typing": ("typing", "typing needs", ((2, 7), (3, 5)), (3, 5)),
    "dataclasses": ("dataclasses", "dataclasses needs", ((3, 6), (3, 7)), (3, 7)),
    "concurrent.futures": ("futures", "concurrent.futures needs", ((2, 6), (3,)), (3, 2)),
}

# modules that compiled code gets from the header instead of importing them
import_existing = {
    "typing": "_coconut.typing",
}

self_match_types = (
    "bool",
    "bytearray",
    "bytes",
    "dict",
    "float",
    "frozenset",
    "int",
    "py_int",
    "list",
    "set",
    "str",
    "py_str",
    "tuple",
)

python_builtins = (
    "abs", "aiter", "all", "anext", "any", "ascii",
    "bin", "bool", "breakpoint", "bytearray", "bytes",
    "callable", "chr", "classmethod", "compile", "complex",
    "delattr", "dict", "dir", "divmod",
    "enumerate", "eval", "exec",
    "filter", "float", "format", "frozenset",
    "getattr", "globals",
    "hasattr", "hash", "help", "hex",
    "id", "input", "int", "isinstance", "issubclass", "iter",
    "len", "list", "locals",
    "map", "max", "memoryview", "min",
    "next",
    "object", "oct", "open", "ord",
    "pow", "print", "property",
    "range", "repr", "reversed", "round",
    "set", "setattr", "slice", "sorted", "staticmethod", "str", "sum", "super",
    "tuple", "type",
    "vars",
    "zip",
    'Ellipsis',
    "__import__",
    "__lazy_import__",
    '__name__',
    '__file__',
    '__annotations__',
    '__debug__',
    '__build_class__',
    '__loader__',
    '__package__',
    '__spec__',
)

# module globals that are set without being assigned in the module (in packages, in the case of __path__),
#  which it can also assign without shadowing anything
python_module_globals = (
    "__doc__",
    "__builtins__",
    "__cached__",
    "__path__",
)

python_exceptions = (
    '_IncompleteInputError', 'ArithmeticError', 'AssertionError', 'AttributeError', 'BaseException', 'BaseExceptionGroup', 'BlockingIOError', 'BrokenPipeError', 'BufferError', 'BytesWarning', 'ChildProcessError', 'ConnectionAbortedError', 'ConnectionError', 'ConnectionRefusedError', 'ConnectionResetError', 'DeprecationWarning', 'EOFError', 'EncodingWarning', 'EnvironmentError', 'Exception', 'ExceptionGroup', 'FileExistsError', 'FileNotFoundError', 'FloatingPointError', 'FutureWarning', 'GeneratorExit', 'IOError', 'ImportError', 'ImportWarning', 'IndentationError', 'IndexError', 'InterruptedError', 'IsADirectoryError', 'KeyError', 'KeyboardInterrupt', 'LookupError', 'MemoryError', 'ModuleNotFoundError', 'NameError', 'NotADirectoryError', 'NotImplemented', 'NotImplementedError', 'OSError', 'OverflowError', 'PendingDeprecationWarning', 'PermissionError', 'ProcessLookupError', 'PythonFinalizationError', 'RecursionError', 'ReferenceError', 'ResourceWarning', 'RuntimeError', 'RuntimeWarning', 'StopAsyncIteration', 'StopIteration', 'SyntaxError', 'SyntaxWarning', 'SystemError', 'SystemExit', 'TabError', 'TimeoutError', 'TypeError', 'UnboundLocalError', 'UnicodeDecodeError', 'UnicodeEncodeError', 'UnicodeError', 'UnicodeTranslateError', 'UnicodeWarning', 'UserWarning', 'ValueError', 'Warning', 'WindowsError', 'ZeroDivisionError'
)

always_keep_parse_name_prefix = "HAS_"
keep_if_unchanged_parse_name_prefix = "IS_"

# -----------------------------------------------------------------------------------------------------------------------
# COMMAND CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

code_exts = (".coco", ".coc", ".coconut")  # in order of preference
comp_ext = ".py"
notebook_ext = ".ipynb"

main_sig = "Coconut: "

main_prompt = ">>> "
more_prompt = "    "
python_more_prompt = "... "  # (only for code copied from Python's own interpreter)

default_use_cache_dir = get_bool_env_var("COCONUT_USE_CACHE_DIR", PY34)
coconut_cache_dir = "__coconut_cache__"
recorded_err_ext = ".err"  # added to the name of what a file in there would be compiled to for the error in it, if it has one
# where, in the folder that the operating system has for each user's caches, the compiled code that can't go next to its source goes
user_cache_subdirs = ("coconut", "compiled")

# how -m/--module, which runs the module in another process, tells automatic compilation there, if it's on, what it compiled
auto_compilation_env_var = "COCONUT_AUTO_COMPILATION"

mypy_path_env_var = "MYPYPATH"

style_env_var = "COCONUT_STYLE"
vi_mode_env_var = "COCONUT_VI_MODE"
home_env_var = "COCONUT_HOME"

force_verbose_logger = get_bool_env_var("COCONUT_FORCE_VERBOSE", False)

coconut_home = get_path_env_var(home_env_var, "~")

use_color_env_var = "COCONUT_USE_COLOR"
error_color_code = "31"
log_color_code = "93"

default_style = "default"
fake_styles = ("none", "list")

prompt_histfile = get_path_env_var(
    "COCONUT_HISTORY_FILE",
    os.path.join(coconut_home, ".coconut_history"),
)
prompt_multiline = True
prompt_vi_mode = get_bool_env_var(vi_mode_env_var, False)
prompt_wrap_lines = True
prompt_history_search = True
prompt_use_suggester = False

base_dir = os.path.dirname(os.path.abspath(fixpath(__file__)))

base_stub_dir = os.path.dirname(base_dir)
stub_dir_names = (
    "__coconut__",
    "_coconut",
    "coconut",
)
installed_stub_dir = os.path.join(coconut_home, ".coconut_stubs")
# (when other processes are installing the stubs too)
install_stubs_attempts = 20
install_stubs_retry_interval = 0.05

pyright_config_file = os.path.join(coconut_home, ".coconut_pyrightconfig.json")
pyright_cache_dir = os.path.join(coconut_home, ".coconut_pyright_cache")
pyright_cache_format = 2  # increment whenever what goes in the cache, or how it's decided what to check, changes
pyright_cache_days = 30  # how long to keep the cache for a project that isn't being checked anymore

watch_interval = .1  # seconds
# how long to wait before warning about what a file that was deleted was compiled to
watch_removed_delay = 1  # seconds

# how many compiled files whose source is gone to list in one warning
max_stale_files_shown = 5

# how many of the files that depend on one that was saved --watch runs Pyright on at a time (twice as many each time, up to a
#  limit): the first few are quick to check, and if something else is saved, only the ones that were being checked have to be
#  checked again, but running Pyright on few files at a time takes longer in all (about twice as long for 50 as for 200)
watch_first_batch_size = 25
watch_max_batch_size = 200
thread_join_interval = .1  # seconds

info_tabulation = 18  # offset for tabulated info messages

rtfd_url = "http://coconut.readthedocs.io/en/" + version_tag
tutorial_url = rtfd_url + "/HELP.html"
documentation_url = rtfd_url + "/DOCS.html"
ai_docs_url = rtfd_url + "/llms.txt"

# comments added to the top of compiled files (so that, e.g., AI agents know to edit the source and how to write Coconut)
generated_file_comment = "# This file was generated by the Coconut compiler; edit the Coconut source code rather than this file.\n"
generated_file_from_source_comment = "# This file was compiled from {source} by the Coconut compiler; edit that file rather than this one.\n"
coconut_guide_comment = "# For a guide to writing Coconut, see " + ai_docs_url + " (or run 'coconut --ai-docs').\n"

new_issue_url = "https://github.com/evhub/coconut/issues/new"
report_this_text = "(you should report this at " + new_issue_url + ")"

# names that also do something in the interpreter without being called, as in Python 3.13+, unless they've been redefined
interpreter_exit_names = ("exit", "quit")
interpreter_help_name = "help"
interpreter_clear_name = "clear"

exit_chars = (
    "\x04",  # Ctrl-D
    "\x1a",  # Ctrl-Z
)
ansii_escape = "\x1b"

# should match special characters above
reserved_command_symbols = exit_chars + (
    ansii_escape,
)

# always use atomic --xxx=yyy rather than --xxx yyy
#  and don't include --run, --quiet, or --target as they're added separately
coconut_base_run_args = ("--keep-lines",)
coconut_sys_kwargs = dict(default_target="sys", default_jobs="0")  # passed to Command.cmd

default_mypy_args = (
    "--pretty",
)
verbose_mypy_args = (
    "--show-traceback",
    "--show-error-context",
    "--warn-unused-configs",
    "--warn-redundant-casts",
    "--warn-return-any",
    "--warn-incomplete-stub",
)

mypy_silent_non_err_prefixes = (
    "Success:",
)
mypy_silent_err_prefixes = (
    "Found ",
)
mypy_err_infixes = (
    ": error: ",
)
mypy_non_err_infixes = (
    ": note: ",
)

extra_pyright_args = {
    "reportPossiblyUnboundVariable": False,
}
# (Pyright keeps the types of everything that it's checked, but most of what it creates only lives for a moment, so with the
#  little space (16 MB) that Node has for new objects by default, over a third of its time on a large project is garbage collection)
pyright_node_options = (
    "--max-semi-space-size=64",
)
# by default, --pyright-threads is no more than there's enough work and memory for, or than --jobs allows: each thread has to
#  load the built-ins and whatever else is imported everywhere for itself, and then keeps the types of most of the files
min_files_per_pyright_thread = 50
# (checking about 500 files with 4 threads takes 12% less time than with 2, and each one takes as much memory as the last)
max_default_pyright_threads = 4
pyright_thread_memory = 300 * 1024 ** 2
pyright_thread_memory_per_file = 3 * 1024 ** 2
# what Pyright says when one of its threads (which are processes) couldn't be started or stopped before it was done
pyright_thread_errs = (
    "Worker process exited unexpectedly",
    "Fatal error from worker",
    "Failed to start child process",
)

oserror_retcode = 127
# (what a process that Ctrl-C stopped exits with on Windows)
windows_interrupted_retcode = 0xc000013a

kilobyte = 1024
min_stack_size_kbs = 160

# (how many times, and how many seconds apart, to try to open or replace a file that something else is using on Windows)
max_windows_file_tries = 100
windows_file_retry_interval = 0.01

# (WebAssembly platforms, e.g. Pyodide, have no processes)
base_default_jobs = "sys" if not PY26 and not WASM else 0

# (the most processes that ProcessPoolExecutor allows on Windows, which can't wait for more of them at once)
max_windows_jobs = 61

# the formatter splits lines that are this many characters or longer, unless set with --line-length or [tool.coconut]
default_format_line_length = 90

high_proc_prio = True

mypy_install_arg = "install"
jupyter_install_arg = "install"

mypy_builtin_regex = re.compile(r"\b(reveal_type|reveal_locals)\b")

interpreter_uses_auto_compilation = True
interpreter_uses_coconut_breakpoint = True
interpreter_uses_incremental = get_bool_env_var("COCONUT_INTERPRETER_USE_INCREMENTAL_PARSING", True)

command_resources_dir = os.path.join(base_dir, "command", "resources")
# (as of Python 3.15, .start files are what runs code when Python starts, instead of import lines in .pth files, which will be ignored from 3.18 on)
coconut_startup_files = (
    os.path.join(command_resources_dir, "zcoconut.pth"),
    os.path.join(command_resources_dir, "zcoconut.start"),
)
auto_compilation_site_dir = os.path.join(base_dir, "command", "auto_compilation_site")
spawned_main_script = os.path.join(base_dir, "command", "spawned_main.py")

interpreter_compiler_var = "__coconut_compiler__"
# what the headers that aren't in a file are compiled under
header_code_filename = "<Coconut header>"
# the names the bytecode of the headers that the interpreter runs its code under and that coconut.__coconut__ runs
#  are cached under (in coconut/__pycache__; see coconut.util.compile_string_cached)
interpreter_header_cache_name = "_coconut_interpreter_header.py"
coconut_module_header_cache_name = "_coconut_module_header.py"

jupyter_console_commands = ("console", "qtconsole")

create_package_retries = 1

use_fancy_call_output = get_bool_env_var("COCONUT_FANCY_CALL_OUTPUT", False)
call_timeout = 0.01

max_orig_lines_in_log_loc = 2


# -----------------------------------------------------------------------------------------------------------------------
# HIGHLIGHTER CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

shebang_regex = r'coconut(?:-run)?'

interp_only_builtins = (
    "reload",
    "exit",
    "quit",
)

coconut_specific_builtins = (
    "TYPE_CHECKING",
    "Expected",
    "breakpoint",
    "help",
    "reduce",
    "takewhile",
    "dropwhile",
    "tee",
    "count",
    "makedata",
    "derive_data_methods",
    "consume",
    "process_map",
    "thread_map",
    "addpattern",
    "recursive_generator",
    "fmap",
    "starmap",
    "reiterable",
    "scan",
    "groupsof",
    "memoize",
    "zip_longest",
    "override",
    "flatten",
    "ident",
    "call",
    "safe_call",
    "flip",
    "const",
    "lift",
    "lift_apart",
    "all_equal",
    "collectby",
    "mapreduce",
    "multi_enumerate",
    "cartesian_product",
    "multiset",
    "frozendict",
    "sentinel",
    "cycle",
    "iterate",
    "unfold",
    "windowsof",
    "and_then",
    "and_then_await",
    "async_map",
    "py_bytes",
    "py_chr",
    "py_dict",
    "py_hex",
    "py_input",
    "py_int",
    "py_map",
    "py_object",
    "py_oct",
    "py_open",
    "py_print",
    "py_range",
    "py_str",
    "py_super",
    "py_zip",
    "py_filter",
    "py_reversed",
    "py_enumerate",
    "py_raw_input",
    "py_xrange",
    "py_repr",
    "py_breakpoint",
    "py_min",
    "py_max",
    "py_sum",
    "py_pow",
    "py_round",
    "py_isinstance",
    "py_issubclass",
    "_namedtuple_of",
    "reveal_type",
    "reveal_locals",
)

# builtins that must be imported from the exact right target header
must_use_specific_target_builtins = (
    "super",
)

# every feature that any version of Python's __future__ has
future_features = (
    "nested_scopes",
    "generators",
    "division",
    "absolute_import",
    "with_statement",
    "print_function",
    "unicode_literals",
    "barry_as_FLUFL",
    "generator_stop",
    "annotations",
)

coconut_exceptions = (
    "MatchError",
    "CoconutWarning",
)

# the built-ins that are classes, which Python's own isinstance accepts (see isinstance_calls_proc in the compiler)
builtin_classes = frozenset((
    "bool", "bytearray", "bytes",
    "classmethod", "complex",
    "dict",
    "enumerate",
    "filter", "float", "frozenset",
    "int",
    "list",
    "map", "memoryview",
    "object",
    "property",
    "range", "reversed",
    "set", "slice", "staticmethod", "str", "super",
    "tuple", "type",
    "zip",
    "Expected", "count", "cycle", "frozendict", "multiset",
    "py_bytes", "py_dict", "py_int", "py_object", "py_str",
) + python_exceptions + coconut_exceptions)

# the names besides those that start with _coconut that type checkers see the header's import * as importing, which are all of
#  the public ones in __coconut__/__init__.pyi (which header_test.py checks)
type_checked_builtins = tuple(
    name for name in coconut_specific_builtins
    if name not in ("breakpoint", "help", "py_raw_input", "py_xrange", "reveal_type", "reveal_locals") and not name.startswith("_")
) + coconut_exceptions + (
    "MYPY",
    "enumerate",
    "filter",
    "isinstance",
    "issubclass",
    "map",
    "max",
    "min",
    "reversed",
    "zip",
    # deprecated:
    "concurrent_map",
    "datamaker",
    "of",
    "parallel_map",
    "prepattern",
    "recursive_iterator",
)

highlight_builtins = coconut_specific_builtins + interp_only_builtins + python_builtins
highlight_exceptions = coconut_exceptions + python_exceptions
all_builtins = frozenset(
    python_builtins
    + python_module_globals
    + python_exceptions
    + coconut_specific_builtins
    + coconut_exceptions
)

# the magic methods that operator definition syntax ('def a + b:' and 'def -a:') defines in a class body,
#  by number of operands and operator
python_op_magic_methods = {
    2: {
        "+": "__add__",
        "-": "__sub__",
        "*": "__mul__",
        "@": "__matmul__",
        "/": "__truediv__",
        "//": "__floordiv__",
        "%": "__mod__",
        "**": "__pow__",
        "<<": "__lshift__",
        ">>": "__rshift__",
        "&": "__and__",
        "^": "__xor__",
        "|": "__or__",
        "<": "__lt__",
        "<=": "__le__",
        ">": "__gt__",
        ">=": "__ge__",
        "==": "__eq__",
        "!=": "__ne__",
    },
    1: {
        "-": "__neg__",
        "+": "__pos__",
        "~": "__invert__",
    },
}

# in-place mutating methods of built-in types that --pure warns about calling as statements
pure_mutating_methods = (
    "append",
    "extend",
    "insert",
    "remove",
    "pop",
    "popitem",
    "clear",
    "sort",
    "reverse",
    "update",
    "setdefault",
    "add",
    "discard",
    "difference_update",
    "intersection_update",
    "symmetric_difference_update",
    "appendleft",
    "extendleft",
    "popleft",
    "rotate",
    "__setitem__",
    "__delitem__",
    "__setattr__",
    "__delattr__",
)

# methods where --pure allows initializing attributes on self/cls
pure_mutation_ok_methods = (
    "__init__",
    "__new__",
    "__post_init__",
    "__init_subclass__",
    "__set_name__",
    "__setstate__",
)

# builtins that are defined (so using them isn't an undefined name) but that are new
#  or uncommon enough that assigning to them shouldn't warn about shadowing a builtin
unshadow_checked_builtins = frozenset((
    "override",  # Coconut's, which is fine to replace with typing.override
    "frozendict",  # 3.15
    "sentinel",  # 3.15
    "ImportCycleError",  # 3.15
    "PythonFinalizationError",  # 3.13
    "_IncompleteInputError",  # 3.13
    "__lazy_import__",  # 3.15
    "exit",
    "quit",
    "copyright",
    "credits",
    "license",
) + python_module_globals)

magic_methods = (
    "__fmap__",
    "__iter_getitem__",
)

new_operators = (
    r"@",
    r"\$",
    r"`",
    r"::",
    r";+",
    r"(?:<\*?\*?\??)?(?!\.\.\.)\.\.(?:\??\*?\*?>)?",  # ..
    r"\|\??\*?\*?>",
    r"<\*?\*?\??\|",
    r"->",
    r"=>",
    r"\?\??",
    r"<:",
    r"&:",
    # not raw strings since we want the actual unicode chars
    "\u2192",  # ->
    "\u21d2",  # =>
    "\\??\\*?\\*?\u21a6",  # |>
    "\u21a4\\*?\\*?\\??",  # <|
    "<?\\*?\\*?\\??\u2218\\??\\*?\\*?>?",  # ..
    "\xd7",  # *
    "\u2191",  # **
    "\xf7",  # /
    "\u207b",  # -
    "\xac=",  # !=
    "\u2260",  # !=
    "\u2264",  # <=
    "\u2265",  # >=
    "\u2229",  # &
    "\u222a",  # |
    "\xab",  # <<
    "\xbb",  # >>
    "\u2026",  # ...
    "\u2286",  # C=
    "\u2287",  # ^reversed
    "\u228a",  # C!=
    "\u228b",  # ^reversed
    "\u23e8",  # 10
)

# -----------------------------------------------------------------------------------------------------------------------
# INSTALLATION CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

package_name = "coconut" + ("-develop" if DEVELOP else "")

author = "Evan Hubinger"
author_email = "evanjhub@gmail.com"

description = "Simple, elegant, Pythonic functional programming."
website_url = "http://coconut-lang.org"

license_name = "Apache-2.0"

pure_python_env_var = "COCONUT_PURE_PYTHON"
PURE_PYTHON = get_bool_env_var(pure_python_env_var, False)

# the different categories here are defined in requirements.py,
#  tuples denote the use of environment markers
all_reqs = {
    "main": (
        ("argparse", "py<27"),
        ("psutil", "py>=27;py<3"),
        ("psutil", "py3;notwasm"),
        ("futures", "py<3"),
        ("backports.functools-lru-cache", "py<3"),
        ("prompt_toolkit", "py<3"),
        ("prompt_toolkit", "py>=3"),
        ("pygments", "py<39"),
        ("pygments", "py>=39"),
        ("typing_extensions", "py<36"),
        ("typing_extensions", "py==36"),
        ("typing_extensions", "py==37"),
        ("typing_extensions", "py==38"),
        ("typing_extensions", "py>=39"),
        ("trollius", "py<3;cpy"),
        ("aenum", "py<34"),
        ("dataclasses", "py==36"),
        ("typing", "py<35"),
        ("async_generator", "py35"),
        ("tstr", "py310"),
        ("exceptiongroup", "py37;py<311"),
        ("anyio", "py36"),
        "setuptools",
    ),
    "cpython": (
        "cPyparsing",
    ),
    "purepython": (
        "pyparsing",
    ),
    "kernel": (
        ("ipython", "py<3"),
        ("ipython", "py3;py<37"),
        ("ipython", "py==37"),
        ("ipython", "py==38"),
        ("ipython", "py>=39;py<311"),
        ("ipython", "py>=311"),
        ("ipykernel", "py<3"),
        ("ipykernel", "py3;py<38"),
        ("ipykernel", "py>=38;py<310"),
        ("ipykernel", "py>=310"),
        ("jupyter-client", "py<35"),
        ("jupyter-client", "py==35"),
        ("jupyter-client", "py>=36"),
        ("jedi", "py<39"),
        ("jedi", "py>=39"),
        ("pywinpty", "py<3;windows"),
    ),
    "jupyter": (
        "jupyter",
        ("jupyter-console", "py<35"),
        ("jupyter-console", "py>=35;py<37"),
        ("jupyter-console", "py>=37"),
        "papermill",
    ),
    "jupyterlab": (
        ("jupyterlab", "py35"),
    ),
    "jupytext": (
        ("jupytext", "py3"),
    ),
    # (every requirement here has to be installable on every Python its marker allows, since otherwise
    #  pip silently installs an old version of Coconut whose requirements it can install instead)
    "mypy": (
        ("mypy[python2]", "py>=310"),
        # (no version of MyPy runs on Python < 3.7)
        ("mypy[python2]", "py==39"),
        ("mypy[python2]", "py==38"),
        ("mypy[python2]", "py==37"),
        "types-backports",
        ("typing", "py<35"),
    ),
    "pyright": (
        ("pyright", "py37"),
        "types-backports",
        ("typing", "py<35"),
    ),
    "lsp": (
        ("jedi", "py>=39"),
        ("pyflakes", "py>=39"),
    ),
    "watch": (
        "watchdog",
    ),
    "xonsh": (
        ("xonsh", "py<36"),
        ("xonsh", "py>=36;py<311"),
        ("xonsh", "py311"),
    ),
    "dev": (
        ("pre-commit", "py3"),
        "requests",
        "vprof",
        "py-spy",
    ),
    "docs": (
        "sphinx",
        ("pygments", "py<39"),
        ("pygments", "py>=39"),
        "myst-parser",
        "pydata-sphinx-theme",
        # these are necessary to fix a sphinx error
        "sphinxcontrib_applehelp",
        "sphinxcontrib_htmlhelp",
    ),
    "numpy": (
        ("numpy", "py<3;cpy"),
        ("numpy", "py34;py<39"),
        ("numpy", "py>=39"),
        ("pandas", "py36"),
        ("xarray", "py310"),
    ),
    "numpy_tests": (
        # arrays from a library that only implements the Python array API standard
        ("array-api-strict", "py310"),
    ),
    "tests": (
        ("pytest", "py<36"),
        ("pytest", "py>=36;py<38"),
        ("pytest", "py>=38"),
        "pexpect",
        "pytest_remotedata",  # fixes a pytest error
        ("coverage", "py>=311"),
    ),
}

# min versions are inclusive
unpinned_min_versions = {
    "cPyparsing": (2, 4, 7, 2, 6, 0),
    ("pre-commit", "py3"): (4,),
    ("psutil", "py3;notwasm"): (7,),
    "jupyter": (1, 1),
    "types-backports": (0, 1),
    ("futures", "py<3"): (3, 4),
    ("argparse", "py<27"): (1, 4),
    "pexpect": (4,),
    ("coverage", "py>=311"): (7, 18),
    ("trollius", "py<3;cpy"): (2, 2),
    "requests": (2, 32),
    ("xarray", "py310"): (2025,),
    ("array-api-strict", "py310"): (2, 6),
    ("dataclasses", "py==36"): (0, 8),
    ("aenum", "py<34"): (3, 1, 18),
    "pydata-sphinx-theme": (0, 25),
    "myst-parser": (5,),
    "sphinxcontrib_applehelp": (2,),
    "sphinxcontrib_htmlhelp": (2,),
    ("pyright", "py37"): (1, 1),
    ("pyflakes", "py>=39"): (3, 4),
    ("jupyter-console", "py>=37"): (6, 6),
    ("typing", "py<35"): (3, 10),
    ("ipykernel", "py>=310"): (7,),
    ("jedi", "py>=39"): (0, 19),
    ("pygments", "py>=39"): (2, 21),
    ("xonsh", "py311"): (0, 25),
    ("async_generator", "py35"): (1, 10),
    ("tstr", "py310"): (0, 4),
    ("exceptiongroup", "py37;py<311"): (1,),
    ("ipython", "py>=311"): (9,),
    "py-spy": (0, 4),
    # whenever this is upgraded, it means we also need to add the new stuff to new_to_old_stdlib
    ("typing_extensions", "py>=39"): (4, 16),
    # (Coconut's own MyPy tests only run where the MYPY flag above is set, which is only on Python 3.10+)
    ("mypy[python2]", "py>=310"): (2, 5),
}

pinned_min_versions = {
    # don't upgrade these; they're the last versions of MyPy that support these versions of Python
    ("mypy[python2]", "py==39"): (1, 19),
    ("mypy[python2]", "py==38"): (1, 14),
    ("mypy[python2]", "py==37"): (1, 4),
    # don't upgrade this; it breaks myst-parser
    "sphinx": (8,),
    # don't upgrade this; some extensions implicitly require numpy<2
    ("numpy", "py>=39"): (1, 26),
    # don't upgrade this; it breaks xonsh
    ("pytest", "py>=38"): (8, 0),
    # don't upgrade these; they break on Python 3.9
    ("numpy", "py34;py<39"): (1, 18),
    ("ipython", "py>=39;py<311"): (8, 18),
    # don't upgrade these; they break on Python 3.8
    ("ipykernel", "py>=38;py<310"): (6,),
    ("ipython", "py==38"): (8, 12),
    ("typing_extensions", "py==38"): (4, 12),
    # don't upgrade these; they break on Python 3.7
    ("ipython", "py==37"): (7, 34),
    ("typing_extensions", "py==37"): (4, 7),
    # don't upgrade these; they break on Python 3.6
    ("anyio", "py36"): (3,),
    ("xonsh", "py>=36;py<311"): (0, 11),
    ("pandas", "py36"): (1, 1),
    ("jupyter-client", "py>=36"): (7, 1, 2),
    ("typing_extensions", "py==36"): (4, 1),
    ("pytest", "py>=36;py<38"): (7,),
    # don't upgrade these; they break on Python 3.5
    ("ipykernel", "py3;py<38"): (5, 5),
    ("ipython", "py3;py<37"): (7, 9),
    ("jupyter-console", "py>=35;py<37"): (6, 1),
    ("jupyter-client", "py==35"): (6, 1, 12),
    ("jupytext", "py3"): (1, 8),
    ("jupyterlab", "py35"): (2, 2),
    ("xonsh", "py<36"): (0, 9),
    ("typing_extensions", "py<36"): (3, 10),
    # don't upgrade this to allow all versions
    ("prompt_toolkit", "py>=3"): (1,),
    # don't upgrade this; it breaks on Python 2.6
    ("pytest", "py<36"): (3,),
    # don't upgrade this; it breaks on unix
    "vprof": (0, 36),
    # don't upgrade this; it breaks on Python 3.4
    ("pygments", "py<39"): (2, 3),
    # don't upgrade these; they break on Python 2
    "setuptools": (44,),
    ("jupyter-client", "py<35"): (5, 3),
    ("pywinpty", "py<3;windows"): (0, 5),
    ("jupyter-console", "py<35"): (5, 2),
    ("ipython", "py<3"): (5, 4),
    ("ipykernel", "py<3"): (4, 10),
    ("psutil", "py>=27;py<3"): (6,),
    ("prompt_toolkit", "py<3"): (1,),
    "watchdog": (0, 10),
    "papermill": (1, 2),
    ("numpy", "py<3;cpy"): (1, 16),
    ("backports.functools-lru-cache", "py<3"): (1, 6),
    "pytest_remotedata": (0, 3),
    # don't upgrade this; it breaks with old IPython versions
    ("jedi", "py<39"): (0, 17),
    # Coconut requires pyparsing 2
    "pyparsing": (2, 4, 7),
}

min_versions = {}
min_versions.update(pinned_min_versions)
min_versions.update(unpinned_min_versions)

# max versions are exclusive; None implies that the max version should
#  be generated by incrementing the min version; multiple Nones implies
#  that the element corresponding to the last None should be incremented
_ = None
max_versions = {
    ("jupyter-client", "py==35"): _,
    "pyparsing": _,
    "cPyparsing": (_, _, _, _, _,),
    ("prompt_toolkit", "py<3"): _,
    ("jedi", "py<39"): _,
    ("pywinpty", "py<3;windows"): _,
    ("ipython", "py3;py<37"): _,
    ("pytest", "py>=38"): _,
}

classifiers = (
    "Development Status :: 5 - Production/Stable",
    "Intended Audience :: Developers",
    "Topic :: Software Development",
    "Topic :: Software Development :: Code Generators",
    "Topic :: Software Development :: Compilers",
    "Topic :: Software Development :: Interpreters",
    "Topic :: Software Development :: Libraries :: Python Modules",
    "Topic :: Utilities",
    "Environment :: Console",
    "Operating System :: OS Independent",
    "Programming Language :: Python",
    "Programming Language :: Python :: 2",
    "Programming Language :: Python :: 2.6",
    "Programming Language :: Python :: 2.7",
    "Programming Language :: Python :: 3",
    "Programming Language :: Python :: 3.2",
    "Programming Language :: Python :: 3.3",
    "Programming Language :: Python :: 3.4",
    "Programming Language :: Python :: 3.5",
    "Programming Language :: Python :: 3.6",
    "Programming Language :: Python :: 3.7",
    "Programming Language :: Python :: 3.8",
    "Programming Language :: Python :: 3.9",
    "Programming Language :: Python :: 3.10",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Programming Language :: Python :: 3.14",
    "Programming Language :: Python :: 3.15",
    "Programming Language :: Other",
    "Programming Language :: Other Scripting Engines",
    "Programming Language :: Python :: Implementation :: CPython",
    "Programming Language :: Python :: Implementation :: PyPy",
    "Framework :: IPython",
    "Framework :: Jupyter",
    "Typing :: Typed",
)

search_terms = (
    "functional",
    "programming",
    "language",
    "compiler",
    "pattern",
    "pattern-matching",
    "algebraic",
    "data type",
    "data types",
    "lambda",
    "lambdas",
    "evaluation",
    "lazy list",
    "lazy lists",
    "tail",
    "recursion",
    "call",
    "recursive",
    "recursive_iterator",
    "infix",
    "function",
    "composition",
    "compose",
    "partial",
    "application",
    "currying",
    "curry",
    "pipeline",
    "pipe",
    "unicode",
    "operator",
    "operators",
    "frozenset",
    "literal",
    "syntax",
    "destructuring",
    "assignment",
    "fold",
    "datamaker",
    "prepattern",
    "iterator",
    "generator",
    "none",
    "coalesce",
    "coalescing",
    "statement",
    "lru_cache",
    "memoization",
    "backport",
    "typing",
    "embed",
    "PEP 622",
    "overrides",
    "islice",
    "itertools",
    "functools",
) + (
    coconut_specific_builtins
    + coconut_exceptions
    + magic_methods
    + reserved_vars
)

exclude_install_dirs = (
    os.path.join("coconut", "tests", "dest"),
    "docs",
    "cpython",
    "pyprover",
    "bbopt",
    "coconut-prelude",
)
exclude_docs_dirs = (
    ".pytest_cache",
    "README.*",
    # instructions and skills for AI coding assistants, not documentation pages
    ".claude",
    "editors",
    # the source of the website (coconut-lang.org), which is built separately
    "website",
)

script_names = (
    "coconut",
    ("coconut-develop" if DEVELOP else "coconut-release"),
    ("coconut-py2" if PY2 else "coconut-py3"),
    "coconut-py" + str(sys.version_info[0]) + "." + str(sys.version_info[1]),
) + tuple(
    "coconut-v" + ".".join(version_tuple[:i]) for i in range(1, len(version_tuple) + 1)
)

pygments_lexers = (
    "coconut = coconut.highlighter:CoconutLexer",
    "coconut_python = coconut.highlighter:CoconutPythonLexer",
    "coconut_pycon = coconut.highlighter:CoconutPythonConsoleLexer",
)

papermill_engines = (
    "coconut = coconut.papermill_engine:engine",
)

setuptools_distribution_names = ("bdist", "sdist")

requests_sleep_times = (0, 0.1, 0.2, 0.3, 0.4, 1)

# -----------------------------------------------------------------------------------------------------------------------
# INTEGRATION CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# must be replicated in DOCS; must include --line-numbers for xonsh line number extraction
coconut_kernel_kwargs = dict(target="sys", line_numbers=True, keep_lines=True)  # passed to Compiler.setup

icoconut_dir = os.path.join(base_dir, "icoconut")

ai_docs_file = os.path.join(command_resources_dir, "llms.txt")
# what the AI guide has in place of newest_py3_ver_str, which coconut.util.get_ai_docs fills in
ai_docs_newest_python_marker = "{newest_python}"

# python -m <module> puts the current directory first on sys.path, so a module or package in it with the
#  same name as the one being run (or as anything that one imports) would be imported instead; this code
#  is run with python -c (which puts the current directory first on sys.path as '') to run a module like
#  -m does but without the current directory on sys.path, removing it before anything that could come from
#  it is imported (sys is built in); it's used for subprocesses started in directories we don't control, like
#  the Jupyter kernel (which Jupyter starts in the notebook's directory) and the language server's workers
python_module_launch_code_template = "import sys; sys.path[:1] == [''] and sys.path.pop(0); import runpy; runpy.run_module('{module}', run_name='__main__', alter_sys=True)"

icoconut_custom_kernel_name = "coconut"
icoconut_custom_kernel_dir = os.path.join(icoconut_dir, icoconut_custom_kernel_name)

icoconut_custom_kernel_install_loc = "/".join(("share", "jupyter", "kernels", icoconut_custom_kernel_name))
icoconut_custom_kernel_file_loc = "/".join(("coconut", "icoconut", icoconut_custom_kernel_name, "kernel.json"))

icoconut_default_kernel_names = (
    "coconut_py",
    "coconut_py2",
    "coconut_py3",
)
icoconut_default_kernel_dirs = tuple(
    os.path.join(icoconut_dir, kernel_name)
    for kernel_name in icoconut_default_kernel_names
)

icoconut_old_kernel_names = (
    "coconut2",
    "coconut3",
)

mimetype = "text/x-python3"
codemirror_mode = {
    "name": "ipython",
    "version": 3,
}

all_keywords = keyword_vars + const_vars + reserved_vars

conda_build_env_var = "CONDA_BUILD"

# xonsh modes that Coconut always compiles (interactive commands)
enabled_xonsh_modes = ("single",)
# setting this (e.g. $COCONUT_XONSH_EXEC = True) also compiles code xonsh runs in exec mode (.xsh files, execx, ...)
xonsh_exec_env_var = "COCONUT_XONSH_EXEC"

# 1 is safe, 2 seems to work okay, and 3 breaks stuff like '"""\n(\n)\n"""'
num_assemble_logical_lines_tries = 1

# -----------------------------------------------------------------------------------------------------------------------
# DOCUMENTATION CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

without_toc = """
..
    <insert toctree here>
"""

with_toc = """
.. toctree::
   :maxdepth: 2

   FAQ
   HELP
   DOCS
   CONTRIBUTING
"""

project = "Coconut"
copyright = "2015-{y} Evan Hubinger, licensed under Apache 2.0".format(
    y=dt.datetime.now().year,
)

highlight_language = "coconut"
