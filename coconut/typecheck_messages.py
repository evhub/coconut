#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Rewrites type checkers' messages about compiled Coconut code so that they
talk about what the Coconut code says rather than the internals it compiles to (e.g.
"(. + int)" rather than "_coconut_add_right_section[int]"). Other than
coconut.root, it uses only the standard library, so that other tools (e.g. editor plugins) can copy it.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import ast

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# the operators of the operator function classes in Coconut's stubs (_coconut_<name>_func)
op_func_symbols = {
    "add": "+",
    "minus": "-",
    "sub": "-",
    "mul": "*",
    "truediv": "/",
    "floordiv": "//",
    "mod": "%",
    "pow": "**",
    "matmul": "@",
    "and": "&",
    "or": "|",
    "xor": "^",
    "lshift": "<<",
    "rshift": ">>",
    "lt": "<",
    "gt": ">",
    "le": "<=",
    "ge": ">=",
    "eq": "==",
    "ne": "!=",
    "is_not": "is not",
    "in": "in",
    "not_in": "not in",
    "bool_and": "and",
    "bool_or": "or",
}

# the built-ins that Coconut's stubs give classes of their own (also _coconut_<name>_func)
builtin_func_names = {
    "ident": "ident",
    "fmap": "fmap",
    "memoize": "memoize",
    "mapreduce": "mapreduce",
    "collectby": "collectby",
    "parallel_mapreduce": "mapreduce",
    "parallel_collectby": "collectby",
}

# Coconut's stubs give these built-ins (and these exceptions, warnings, and protocols) the name _coconut_<name>
builtin_names = (
    "iter",
    "map",
    "zip",
    "zip_longest",
    "filter",
    "reversed",
    "enumerate",
    "count",
    "range",
    "cycle",
    "flatten",
    "reiterable",
    "scan",
    "starmap",
    "multiset",
    "groupsof",
    "windowsof",
    "tee",
    "cartesian_product",
    "lift",
    "ident",
    "fmap",
    "super",
    "type",
    "py_str",
    "frozendict",
    "mapreduce",
    "collectby",
    "Expected",
    "MatchError",
    "CoconutWarning",
)

# other names that compiled code and Coconut's stubs use, and what to call them instead
renamed_names = {
    "_coconut_partial": "partial",
    "_coconut_complex_partial": "partial",
    "_coconut_complex_partial_of": "partial",
    "_coconut_lambda_partial": "partial",
    "_coconut_builtin_partial": "partial",
    "_coconut_map_partial": "partial",
    "_coconut_filter_partial": "partial",
    "_coconut_takewhile_partial": "partial",
    "_coconut_starmap_partial": "partial",
    "_coconut_scan_partial": "partial",
    "_coconut_comma_op": "(,)",
    "_coconut_chain_op": "(::)",
    "_coconut_updater": "update section",
    "_coconut_is_not_none": "(. is not None)",
    "_coconut_lru_cache_wrapper": "_lru_cache_wrapper",
    "_coconut_base_compose": "compose",
    "_coconut_iter_getitem": "$[]",
    # (what the types of an except clause with a guard get passed to)
    "_coconut_caught": "except",
    "_coconut_map_using_processes": "process_map",
    "_coconut_map_using_threads": "thread_map",
    "_coconut_itemgetter": "itemgetter",
    "_coconut_amap": "AsyncIterator",
    # (the argument of attribute and method sections like (.attr) and (.method()))
    "_coconut_obj": "obj",
}

# matches anything that refers to Coconut's internals
internal_name_regex = re.compile(r"(?<![\w.])_{1,2}coconut")

# the module prefixes of internal names, e.g. _coconut.operator.add or __coconut__._coconut_partial
internal_module_regex = re.compile(r"(?<![\w.])(?:_coconut_patterns\.(?:fields\.)?|(?:__coconut__|__coconut|_coconut)\.)(?:(?:typing|operator|collections|abc|itertools|functools|builtins)\.)*")

# Pyright's names for type variables include the scope they're from (e.g. _T@_coconut_comma_op),
#  and MyPy's names for the NamedTuple bases of data types include their position (e.g. Point@base1)
internal_scope_regex = re.compile(r"(?<![\w.])(\w+)@(?:_coconut\w*|base\d+)\b")

section_regex = re.compile(r"(?<![\w.])_coconut_(\w+?)_(right|left)_section\[")
# (as in the stubs of versions of Coconut before each operator had its own classes for its sections)
old_section_regex = re.compile(r"(?<![\w.])_coconut_(operator|left)_section\[")
any_section_regex = re.compile(r"(?<![\w.])_coconut_(?:right|left)_section(?:\[[^][|]*\])?(?:\s*\|\s*(?:_coconut\.operator\.)?_coconut_(?:right|left)_section(?:\[[^][|]*\])?)*")
# (what the parameters that are patterns rather than names are called in the signatures that type checkers see)
pattern_param_regex = re.compile(r"(?<![\w.])_coconut_match_arg_(\d+)\b")
itemgetter_regex = re.compile(r"(?<![\w.])_coconut_itemgetter_(neg_)?(\d+)\b")
op_func_regex = re.compile(r"(?<![\w.])_coconut_(\w+?)_func\b")
anon_namedtuple_regex = re.compile(r"(?<![\w.])_coconut_anon_namedtuple((?:_\d+\w+?)+)(?=\W|$)(\[)?")
builtin_regex = re.compile(r"(?<![\w.])_coconut_(" + "|".join(builtin_names) + r"|Supports\w+)\b")
renamed_regex = re.compile(r"(?<![\w.])(" + "|".join(sorted(renamed_names, key=len, reverse=True)) + r")\b")
quoted_compose_regex = re.compile(r'(?:\bfunction\s+)?"_coconut_base_compose"')
# what type checkers say about functions that don't go together in a composition, whose functions other than the first are given to
#  _coconut_base_compose in tuples with how they're composed
compose_arg_regexes = (
    # Pyright
    re.compile(r'^Argument of type "(?P<func>.*)" cannot be assigned to parameter "(?P<param>_[f-i]\d*)" of type ".*" in function "_coconut_(?:base|forward|back)_compose"'),
    # MyPy
    re.compile(r'^Argument (?P<index>\d+) to "_coconut_(?P<kind>base|forward|back)_compose" has incompatible type (?:"(?P<func>[^"]*)"|overloaded function); expected "(?P<expected>[^"]*)"'),
)
# (what Pyright says the type of the function would have to be, on a later line, after which it can explain why it isn't; it indents
#  with non-breaking spaces, which \s only matches with re.U on Python 2)
compose_expected_regex = re.compile(r'^(?P<indent>\s*)(?:Type ".*" is not assignable to type|No overloaded function matches type) "(?:_coconut_generic_func \| .* \| \((?P<or_expected>\(.*)\)|(?P<expected>\(.*))"$', re.M | re.U)
# (MyPy can't always tell which function is the one that doesn't go with the others)
compose_mismatch_regexes = (
    re.compile(r'^Cannot infer value of type parameter "\w+" of "_coconut_(?:base|forward|back)_compose"'),
    re.compile(r'^Value of type variable "\w+" of "_coconut_(?:base|forward|back)_compose" cannot be "[^"]*"'),
    re.compile(r'^No overload variant of "_coconut_(?:base|forward|back)_compose" matches argument types? .*?(?=  \[|\Z)'),
)
compose_mismatch_message = "One of the functions in this composition can't be called with what the one before it returns"
compose_call_message = 'This composition calls "{func}" with "{given}", which it doesn\'t accept'
compose_return_message = 'This composition needs "{ret}" from "{func}", which returns something else'
compose_not_func_message = 'This composition calls "{func}", which isn\'t a function'
fmap_array_regex = re.compile(r'"_coconut_array" in function "fmap"')
fmap_overloads_regex = re.compile(r'(No overloads for "fmap" match the provided arguments)\s*\Z')
fmap_overloads_hint = " (either the function that it got can't take what's in the object, which for a mapping is one (key, value) tuple at a time, or fmap doesn't support that type of object)"
unexplained_overloads_regex = re.compile(r'No overloads for "[^"]*" match the provided arguments\s*\Z')
# (after which it can have the type of its error, which is BaseException if it's left out)
expected_type_regex = re.compile(r"(?<![\w.])(?:__coconut__\.)?(?:_coconut_)?Expected\[")
# the name of a custom operator's function: _coconut_op, then _U and the hex code point of each of its characters,
#  as in _coconut_op_U3c_U2b_U3e for <+>
custom_op_regex = re.compile(r"(?<!\w)_coconut_op((?:_U[0-9a-f]+)+)\b")
# the names that Coconut gives the variables of where blocks and of the cases of case defs, type parameters below Python 3.12,
#  and dotted functions, as in _coconut_where_x_0 for x (but not _coconut_case_match_to_0, which is what a case matches)
scoped_name_regex = re.compile(r"(?<!\w)_coconut_(?:where|typevar|dotted|case(?!_match_(?:to|check)_\d|_def_exhaustiveness_check_))_(\w+?)_\d+\b", re.U)
# (and of comprehensions that Coconut made out of map and filter, or whose variables it had to rename, as in _coconut_comp_x or
#  _coconut_comp_1_x for x)
comp_var_regex = re.compile(r"(?<!\w)_coconut_comp_(?:\d+_)?(?=[^\W\d])", re.U)

# the checks that Coconut generates for type checkers to make sure that pattern-matching
#  handles everything it has to (see coconut/compiler/exhaustiveness.py), as Pyright and MyPy report them
union_check_regexes = (
    # Pyright
    re.compile(r'^Argument of type "UnhandledUnionVariants\[(?P<unhandled>.*?)\]" cannot be assigned to parameter "leftover" of type "ExhaustiveMatch" in function "match_must_handle_union"'),
    # MyPy
    #  (which shows any Any in what's left over, as from a value that could also be anything, outside the brackets)
    re.compile(r'^Argument 1 to "match_must_handle_union" has incompatible type\s+"(?P<before>(?:Any\s*\|\s*)*)UnhandledUnionVariants\[(?P<unhandled>.*?)\](?P<after>(?:\s*\|\s*Any)*)";\s+expected\s+"ExhaustiveMatch"'),
)
union_check_message = "not every union variant is handled (unhandled: {unhandled})"
# (the same check as generated for case data by versions of Coconut before union replaced it)
case_data_check_regexes = (
    # Pyright
    re.compile(r'^Argument of type "UnhandledCaseDataVariants\[(?P<unhandled>.*?)\]" cannot be assigned to parameter "leftover" of type "ExhaustiveMatch" in function "match_must_handle_case_data"'),
    # MyPy
    re.compile(r'^Argument 1 to "match_must_handle_case_data" has incompatible type\s+"(?P<before>(?:Any\s*\|\s*)*)UnhandledCaseDataVariants\[(?P<unhandled>.*?)\](?P<after>(?:\s*\|\s*Any)*)";\s+expected\s+"ExhaustiveMatch"'),
)
case_data_check_message = "not every case data variant is handled (unhandled: {unhandled})"
total_check_regexes = (
    # Pyright
    re.compile(r'^Argument of type "(?P<unhandled>.*?)" cannot be assigned to parameter "unhandled" of type "(?:UnknownBase|NoReturn|Never)" in function "match_must_be_total"'),
    # MyPy
    re.compile(r'^Argument 1 to "match_must_be_total" has incompatible type\s+"(?P<unhandled>.*?)";\s+expected\s+"(?:UnknownBase|NoReturn|Never)"'),
)
total_check_message = "not every possible value is handled, but this match must be total (unhandled: {unhandled})"

# what type checkers say about a data pattern that never matches (see _coconut_NeverMatches in Coconut's stubs), which the
#  compiler can only warn about itself if the data type is defined in the same file
never_matches_regexes = (
    # Pyright
    re.compile(r'^Type "_coconut_NeverMatches\[(?P<cls>\w+).*?" is not assignable to declared type "_coconut_matched_fields"'),
    # MyPy
    re.compile(r'^Incompatible types in assignment\s+\(expression has type\s+"_coconut_NeverMatches\[(?P<cls>\w+).*?",\s+variable has type\s+"[Tt]uple\[Any, \.\.\.\]"\)'),
)
never_matches_message = (
    "data pattern '{cls}(...)' never matches, since it leaves out fields of '{cls}' without defaults or has too many positional patterns"
    " (data patterns match all of the data type's fields; end it with '**_' to ignore the rest, or use 'class {cls}()' or '{cls}(*_)' to only check the type)"
)

# what type checkers say about an update section that sets something to a value of another type (see _coconut_update_target_t in
#  Coconut's stubs)
update_type_regexes = (
    # Pyright
    re.compile(r'^Argument of type "(?P<new>.*?)" cannot be assigned to parameter "_coconut_new_value" of type "(?P<old>.*?)" in function "__call__"', re.S),
    # MyPy
    re.compile(r'^Argument 1 to "__call__" of\s+"_coconut_update_target_t" has\s+incompatible type\s+"(?P<new>.*?)";\s+expected\s+"(?P<old>.*?)"', re.S),
)
update_type_message = 'update gives something of type "{old}" a value of type "{new}"'

# (what never_matches_message starts with, and what type checkers say about too many positional arguments in a class pattern, or
#  about the fields that those would get, which is what they see instead below Python 3.10)
never_matches_copy_regex = re.compile(r"data pattern '(?P<cls>\w+)\(\.\.\.\)' never matches")
too_many_patterns_regex = re.compile(r'Too many positional patterns for class (?:pattern|"(?P<cls>\w+))|Index -?\d+ is out of range for type (?P<indexed_cls>\w+)|Tuple index out of range')

# what type checkers say about a sequence pattern that something that can only be a string gets matched against (see matched_text in
#  Coconut's stubs)
text_check_regexes = (
    # Pyright
    re.compile(r'^Argument of type "MatchedText\[(?P<type>.*?)\]" cannot be assigned to parameter "text"'),
    # MyPy
    re.compile(r'^Argument 1 to "must_not_be_text(?:_in_expr)?" has incompatible type\s+"MatchedText\[(?P<type>.*?)\]";\s+expected\s'),
)
text_check_message = (
    "sequence pattern for something of type {type}, but sequence patterns don't match strings (they still do until Coconut v4, with a deprecation"
    " warning, but the rest of the string is then a list); use 's[0]' and 's[1:]' after a 'case \"\":' instead, or a string pattern like '\"prefix\" + rest'"
)
# (what Pyright sees something as after a check that it can't pass)
impossible_subclass_regex = re.compile(r"<subclass of [^>]*>\s*\|\s*")

# what Pyright and MyPy say about an attribute of a Union type itself, which is what a union is to them,
#  so they report accessing the static methods, class methods, and class attributes of a union
#  (a generic union on a target of 3.12+ is defined with a type statement, so it's a TypeAliasType)
union_attr_regexes = (
    # Pyright
    re.compile(r'^Cannot access attribute "(?P<attr>\w+)" for class "(?:UnionType|TypeAliasType)"'),
    # MyPy
    re.compile(r'^"UnionType\[.*\]" has no attribute "(?P<attr>\w+)"'),
)
union_attr_hint = ' (type checkers see a union as the Union of its variants, so if this is one, access "{attr}" through one of its variants instead)'

# what MyPy says, once for each of the classes that a data type gets the method from (tuple, Sequence, ...) and for each data
#  variant of the union, about a method in the with: block of a union whose types don't match tuple's
union_method_regex = re.compile(
    r'^Definition\s+of\s+"(?P<method>\w+)"\s+in\s+base\s+class\s+"_coconut_union_(?P<union>\w+)"\s+is\s+incompatible\s+with\s+definition'
    r'\s+in\s+base\s+class\s+"(?P<base>\w+)"'
)
tuple_base_names = ("tuple", "Sequence", "Reversible", "Collection", "Iterable", "Container")
# what type checkers say about a method of a data type (or of anything else that inherits from tuple) whose types don't match tuple's
tuple_method_regexes = (
    # Pyright
    re.compile(r'^Method "(?P<method>\w+)" overrides class "tuple" in an incompatible manner(?=\n(?:.*\n)*?.* type mismatch: )'),
    # MyPy
    re.compile(
        r'^(?:Argument\s+\d+\s+of\s+"(?P<method>\w+)"\s+is\s+incompatible\s+with\s+supertype\s+"(?:builtins\.)?tuple";\s+supertype\s+defines\s+the\s+argument\s+type\s+as\s+"[^"]*"'
        r'|Return\s+type\s+"[^"]*"\s+of\s+"(?P<returning_method>\w+)"\s+incompatible\s+with\s+return\s+type\s+"[^"]*"\s+in\s+supertype\s+"(?:builtins\.)?tuple")'
    ),
)
tuple_method_hint = " (data types are tuples, so to override one of tuple's methods, leave out the types that don't match its)"
# (except for these, since type checkers get what a data type gives when it's iterated over from how the type that its __iter__
#  returns is written, and since len raises an error for anything other than an int)
tuple_method_hints = {
    "__iter__": ' (data types are tuples, so to override tuple\'s __iter__, write the type that it returns as "Iterator[...]", or leave it out)',
    "__len__": "",
}
# what Pyright says about a __contains__ of a data type that doesn't return a bool (which it gets from _coconut.data_own.contains)
own_contains_regex = re.compile(r'^(Method "__contains__" overrides class ")contains"')
# how type checkers show the fields of a data type with its own __iter__ or __getitem__, which are just a tuple in the Coconut code
data_fields_of_regex = re.compile(r'"(?:_coconut\.)?data_(?:fields|items)_of\[([^"]*)\]"')
# how Pyright shows the Never that the type of a field that's just a generic union is in a Union with (see
#  Compiler.recursive_union_types), which adds nothing to the type (unless Coconut puts it there, Pyright leaves it out itself)
union_never_type = r"(?:(?:\w+\.)*_coconut_never_type_\w+|NoReturn|Never)"
union_never_regex = re.compile(r"(?<![\w.])" + union_never_type + r" \| | \| " + union_never_type + r"(?![\w.\[])", re.U)
union_method_message = 'Definition of "{method}" in union "{union}" is incompatible with definition in base class "{base}"'
union_tuple_method_message = 'Definition of "{method}" in union "{union}" is incompatible with the one that its data variants get from "tuple"{hint}'
union_method_copy_regex = re.compile(r'Definition of "\w+" in union "\w+" is incompatible with ')

# what type checkers say about something that can be iterated over, but isn't an iterator, being given a type of Iterator[T] (or
#  passed to next), which is what's wrong with giving that type to what most of Coconut's lazy built-ins and syntax give
iterable_type = r'"(?:Iterable|Sequence|[Ll]ist|[Tt]uple|reiterable|flatten|scan|count|cycle|range|reversed|groupsof|windowsof|cartesian_product|multi_enumerate|iterate|unfold|_coconut_\w+)(?:\[[^"]*\])?"'
pyright_not_an_iterator_regex = re.compile(
    r'\n\s+"[^"\n]*" is incompatible with protocol "(?:Iterator\[(?P<item>[^"\n]*)\]|SupportsNext\[[^"\n]*)"\n\s+"__next__" is not present(?![\s\S]*"__iter__" is )',
    re.U,
)
mypy_not_an_iterator_regexes = (
    re.compile(iterable_type + r'(?:,\s+variable\s+has\s+type|[,;]\s+expected)\s+"Iterator\[(?P<item>[^"]*)\](?:\s+\|\s+None)?"\)?'),
    re.compile(r'^No\s+overload\s+variant\s+of\s+"next"\s+matches\s+argument\s+types?\s+' + iterable_type + r'(?:,\s+"[^"]*")?'),
)
iterator_type_hint = ' (it\'s iterable, but it isn\'t an iterator, so write "{coconut_item}$[]" instead of "Iterator[{item}]", or use iter(...) to get an iterator)'
iterator_next_hint = " (it's iterable, but it isn't an iterator, so use next(iter(...)) instead)"

# what type checkers say about a class pattern with positional arguments for a class that has no __match_args__
no_match_args_regexes = (
    # Pyright
    re.compile(r'^Too many positional patterns for class "(?P<cls>[^"]+)"; expected 0 but received \d+'),
    # MyPy
    re.compile(r'^Class\s+"(?P<cls>[^"]+)"\s+doesn\'t\s+define\s+"__match_args__"'),
)
no_match_args_hint = (
    ' (positional arguments in a class pattern match the attributes that the class lists in "__match_args__", and "{cls}" doesn\'t list any,'
    ' so match its attributes by name instead, as in "{cls}(attr=pattern)")'
)

# what type checkers say about an operator that tuples and lists have, but that a Sequence (T[] in Coconut) doesn't
sequence_operand_regex = re.compile(
    r"""(?:Operator\s+"|Unsupported\s+(?:left\s+)?operand\s+types?\s+for\s+)(?P<op>[+*]|[<>]=?)=?"?(?:\s+not\s+supported\s+for\s+types)?\s+"""
    + r"""\(?(?:"[^"]*"\s+and\s+)?"Sequence\[(?P<item>[^"]+)\]"(?:\s+and\s+"[^"]*")?\)?"""
)
sequence_operand_hint = ' (a "{item_atom}[]" can be any kind of sequence, so it has no "{op}"; use a tuple type like "({item}; ...)", or a list type, instead)'

# what MyPy says about adding a Sequence to a list or a tuple (where it doesn't know which overload of __add__ was meant)
sequence_add_regex = re.compile(
    r'^No\s+overload\s+variant\s+of\s+"__add__"\s+of\s+"(?:list|tuple)"\s+matches\s+argument\s+type\s+"Sequence\[(?P<item>[^"]+)\]"'
)

# what type checkers say about something that can be iterated over, but isn't a sequence, being given the type of one
lazy_type = r'"(?P<lazy>Iterable|Iterator|Generator|map|filter|zip|zip_longest|enumerate|reversed|reiterable|flatten|scan|cycle|groupsof|windowsof|starmap|cartesian_product|multi_enumerate)\['
sequence_type = r'"(?:Sequence|[Ll]ist)\['
not_a_sequence_regexes = (
    # Pyright
    re.compile(r'^(?:Argument of type|Type) ' + lazy_type + r'[^"]*" (?:cannot be assigned to parameter "[^"]*" of type|is not assignable to (?:declared|return) type) ' + sequence_type + r'[^"]*"(?: in function "[^"]*")?'),
    # MyPy
    re.compile(r'^Argument\s+(?:\d+|"[^"]*")\s+to\s+"[^"]*"(?:\s+of\s+"[^"]*")?\s+has\s+incompatible\s+type\s+' + lazy_type + r'[^"]*";\s+expected\s+' + sequence_type + r'[^"]*"'),
    re.compile(r'^Incompatible\s+return\s+value\s+type\s+\(got\s+' + lazy_type + r'[^"]*",\s+expected\s+' + sequence_type + r'[^"]*"\)'),
    re.compile(r'^Incompatible\s+types\s+in\s+assignment\s+\(expression\s+has\s+type\s+' + lazy_type + r'[^"]*",\s+variable\s+has\s+type\s+' + sequence_type + r'[^"]*"\)'),
)
not_a_sequence_hint = ' (this is only iterable, not a sequence, so put it in a list first, as in "... |> list")'

# what type checkers say about a method that the class of an object doesn't have
no_method_regexes = (
    # Pyright
    re.compile(r'^Cannot access attribute "(?P<attr>\w+)" for class "(?P<cls>\w+)(?:\[(?P<args>[^"]*)\])?"'),
    re.compile(r'^"(?P<attr>\w+)" is not a known attribute of "(?P<cls>None)"'),
    # MyPy
    re.compile(r'^"(?P<cls>\w+)(?:\[(?P<args>[^"]*)\])?"\s+has\s+no\s+attribute\s+"(?P<attr>\w+)"(?:;\s+maybe\s+"[^"]*"(?:(?:,|\s+or|,\s+or)\s+"[^"]*")*\?)?'),
    re.compile(r'^Item\s+"(?P<cls>None)"\s+of\s+"[^"]*"\s+has\s+no\s+attribute\s+"(?P<attr>\w+)"'),
)
# {what class it's a method of in other languages: {its name: what to use in Coconut}}
iterable_method_hints = {
    ("map", "select"): 'xs |> map$(f)',
    ("filter", "where"): 'xs |> filter$(f)',
    ("reduce", "fold", "foldl", "foldLeft", "fold_left", "inject"): 'xs |> reduce$(f, ?, init)',
    ("flatMap", "flat_map", "concatMap", "bind"): 'xs |> map$(f) |> flatten',
    ("forEach", "for_each", "foreach", "each", "iter"): 'for x in xs: f(x)',
    ("collect", "toList", "to_list", "toArray", "to_vec"): 'xs |> list',
    ("length", "size", "len"): 'len(xs)',
    ("take",): 'xs$[:n]',
    ("drop", "skip"): 'xs$[n:]',
    ("head", "first"): 'xs$[0]',
    ("tail",): 'xs$[1:]',
    ("zip", "zipWith", "zip_with"): 'zip(xs, ys)',
    ("enumerate", "zipWithIndex", "with_index", "withIndex"): 'enumerate(xs)',
    ("takeWhile", "take_while"): 'takewhile(f, xs)',
    ("dropWhile", "drop_while", "skip_while"): 'dropwhile(f, xs)',
    ("contains", "includes", "member"): 'x in xs',
    ("some", "exists"): 'any(f(x) for x in xs)',
    ("every", "forall", "forAll"): 'all(f(x) for x in xs)',
    ("mkString", "join"): '", ".join(xs)',
    ("groupBy", "group_by"): 'xs |> collectby$(f)',
    ("sortBy", "sort_by", "sorted", "sortWith"): 'xs |> sorted$(key=f)',
    ("sum",): 'sum(xs)',
}
string_method_hints = {
    ("length", "size", "len"): 'len(s)',
    ("toUpperCase", "to_uppercase", "toUpper", "upcase"): 's.upper()',
    ("toLowerCase", "to_lowercase", "toLower", "downcase"): 's.lower()',
    ("trim",): 's.strip()',
    ("trimStart", "trim_start"): 's.lstrip()',
    ("trimEnd", "trim_end"): 's.rstrip()',
    ("startsWith", "starts_with"): 's.startswith(...)',
    ("endsWith", "ends_with"): 's.endswith(...)',
    ("contains", "includes"): 'sub in s',
    ("chars",): 'list(s)',
    ("replaceAll",): 's.replace(...)',
    ("toInt", "parseInt"): 'int(s)',
    ("substring", "slice"): 's[i:j]',
}
list_method_hints = {
    ("push", "push_back", "add"): 'xs.append(x)',
    ("unshift",): 'xs.insert(0, x)',
    ("concat",): 'xs + ys',
    ("indexOf",): 'xs.index(x)',
    ("reversed",): 'reversed(xs)',
}
none_method_hints = {
    ("map",): 'x |?> f',
    ("bind", "flatMap", "flat_map", "and_then", "andThen"): 'x |?> f',
    ("unwrap_or", "getOrElse", "get_or_else", "withDefault", "or_else", "orElse", "getOrDefault"): 'x ?? default',
    ("is_some", "isSome", "isDefined", "nonEmpty"): 'x is not None',
    ("is_none", "isNone"): 'x is None',
}
expected_method_hints = {
    ("map",): 'exp |> fmap$(f)',
    ("bind", "flatMap", "flat_map", "andThen", "chain"): 'exp.and_then(f)',
    ("map_err", "mapError", "mapLeft"): 'exp.map_error(f)',
    ("unwrap_or", "getOrElse", "get_or_else", "withDefault", "getOrDefault"): 'exp.result_or(default)',
    ("unwrap_or_else",): 'exp.result_or_else(f)',
    ("is_ok", "isOk", "isRight", "isSuccess"): 'if exp',
    ("is_err", "isErr", "isError", "isLeft", "isFailure"): 'if not exp',
    ("value", "ok"): 'exp.result',
    ("get",): 'exp.unwrap()',
    ("err",): 'exp.error',
    ("orElse",): 'exp.or_else(f)',
}
iterable_classes = (
    "list", "List", "tuple", "Tuple", "set", "frozenset", "deque", "range", "Sequence", "Iterable", "Iterator", "Generator", "Collection",
    "map", "filter", "zip", "zip_longest", "enumerate", "reversed", "reiterable", "flatten", "scan", "count", "cycle", "groupsof", "windowsof", "starmap",
)
method_hints_for = {"str": (string_method_hints,), "None": (none_method_hints,), "Expected": (expected_method_hints,)}
method_hints_for.update((cls, (iterable_method_hints,)) for cls in iterable_classes)
method_hints_for["list"] = method_hints_for["List"] = (list_method_hints, iterable_method_hints)
no_method_hint = ' (use "{instead}" instead)'
# the methods of lists that change them, which a Sequence (T[] in Coconut) doesn't have
list_mutators = ("append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse")
no_mutator_hint = ' (a "{item_atom}[]" can be any kind of sequence, including ones that can\'t change, so use "list[{item}]" for a list)'

# what type checkers say about what's on either side of a '::' when it's not iterable
chain_regexes = (
    # Pyright
    re.compile(r'^Argument of type "reiterable\[[^"]*" cannot be assigned to parameter "iterable" of type "Iterable\[Iterable\[[^"]*" in function "flatten"'),
    # MyPy
    re.compile(r'^Generator\s+has\s+incompatible\s+item\s+type\s+"[^"]*";\s+expected\s+"Iterable\[[^"]*"'),
)
chain_hint = ' (if this is from "::", both sides of it have to be iterable, so to add one item to an iterable, put the item in brackets, as in "[x] :: xs")'

# what type checkers say about the type argument in Type[()], which is how Python writes the type of an empty tuple only for Tuple[()]
empty_tuple_type_regexes = (
    # Pyright
    re.compile(r'^Too few type arguments provided for "[^"]*"; expected \d+ but received 0'),
    re.compile(r'^Zero-length tuple is not allowed in this context'),
    re.compile(r'^Expected class but received "tuple\[\(\)\]"'),
    # MyPy
    re.compile(r'^"[^"]*"\s+expects\s+\d+\s+type\s+arguments?,\s+but\s+none\s+given'),
)
empty_tuple_type_hint = ' (if you meant the type of an empty tuple, write "(;)" instead of "()")'

# what type checkers say about a function that takes several arguments being given to something that calls it with one tuple
tuple_arg_regexes = (
    # Pyright (whose message can have lines about something else after the first)
    re.compile(
        r'^Argument of type "\((?P<params>\w+: [Tt]uple\[[^"]*)\) -> [^"]*" cannot be assigned to parameter "[^"]*" of type "\([^",()]*\) -> [^"]*" in function "[^"]*"'
        r'(?=\n[^\n]*(?:\n[^\n]*)?\n\s+Extra parameter ")',
        re.U,
    ),
    # MyPy
    re.compile(
        r'^Argument\s+(?:\d+|"[^"]*")\s+to\s+"[^"]*"\s+has\s+incompatible\s+type\s+"Callable\[\[Any(?P<more_params>(?:,\s+Any)+)\],\s+[^"]*";'
        r'\s+expected\s+"Callable\[\[tuple\[(?P<items>[^"]*)"'
    ),
)
tuple_arg_hint = ' (this gets called with one tuple, so to take it apart, use another pair of parentheses, as in "def (({params})) => ...")'

# where type checkers suggest writing the type of a tuple in Python's syntax rather than Coconut's, for an annotation that's a tuple
tuple_type_hints = (
    # MyPy
    (re.compile(r"Use\s+Tuple\[\(\)\]\s+instead\s+of\s+\(\)"), "Use (;) instead of ()"),
    (re.compile(r"Use\s+Tuple\[T1,\s+\.\.\.,\s+Tn\]\s+instead\s+of"), "Use (T1; ...; Tn) instead of"),
    # Pyright
    (re.compile(r"Use tuple\[T1, \.\.\., Tn\] to indicate a tuple type"), "Use (T1; ...; Tn) to indicate a tuple type, (;) to indicate the type of an empty tuple,"),
)

# what MyPy messages end with after the message itself (e.g. "  [arg-type]")
mypy_error_code_regex = re.compile(r"\s+\[[\w-]+\]\s*$")

# matches type checkers' reports of unneeded type: ignore and pyright: ignore comments: MyPy's
# 'Unused "type: ignore" comment' (or 'Unused "type: ignore[code]" comment') and Pyright's
# 'Unnecessary "# type: ignore" comment', 'Unnecessary "# pyright: ignore" comment', and
# 'Unnecessary "# pyright: ignore" rule: "reportX"'
unused_ignore_report_regex = re.compile(
    r'(?:Unused|Unnecessary)\s+"(?:#\s*)?(?:(?P<type>type):\s*ignore(?:\[[^\]]*\])?"\s+comment|pyright:\s*ignore"\s+(?:comment|rule:\s+"(?P<rule>\w+)"))',
)

# matches the start of a statement in compiled code that has code that type checkers don't check (groups: indentation, whether it's
#  what's in the if that they don't check, and any code on the same line)
type_checking_if_regex = re.compile(r"(\s*)if\s+(not\s+)?TYPE_CHECKING:\s*([^#\s]?)")
else_regex = re.compile(r"(\s*)else:\s*([^#\s]?)")

# matches what type checkers put types and names in, and the number of the Coconut line at the end of a line of compiled code
quoted_regex = re.compile(r'"[^"]*"')
coconut_line_num_regex = re.compile(r"#\s*\d+\b[^#]*$")

# matches MyPy's note about an annotation in a function with no annotations (which it can wrap with --pretty)
unchecked_annotation_regex = re.compile(r"By\s+default\s+the\s+bodies\s+of\s+untyped\s+functions\s+are\s+not\s+checked")
internal_var_regex = re.compile(r"\s*_coconut\w* = ")

# matches MyPy's note that a type: ignore comment doesn't cover the error on its line, for the comments with error codes that
#  Coconut puts on the definitions of methods (see Compiler.annotate_union_self, Compiler.ignore_data_op_errs, and
#  Compiler.ignore_untyped_def)
internal_ignore_note_regex = re.compile(r'not\s+covered\s+by\s+"type:\s+ignore\[(?:misc|(?:override|no-untyped-def),\s+unused-ignore)\]"\s+comment')
# the same for the ones that it puts on the calls of the functions of view patterns (see Matcher.match_view)
view_ignore_note_regex = re.compile(r'not\s+covered\s+by\s+"type:\s+ignore\[arg-type,\s+call-overload,\s+unused-ignore\]"\s+comment')
# type checkers' messages about a function that can end without returning anything, which are about its def, or, if it's tail
#  recursive, about the return None that Coconut puts at its end (Pyright's come first)
missing_return_regex = re.compile(r'Function with declared return type "[^\n]*" must return value on all code paths|Missing return statement(?=\s|$)')
returns_none_regex = re.compile(r'Type "None" is not assignable to return type "[^\n]*"|Incompatible return value type \(got "None", expected "[^\n]*"\)')
# the variables that say whether a match statement with one pattern, or one with cases, matched
match_check_var_regex = re.compile(r"_coconut_match_check_\d+$")
case_check_var_regex = re.compile(r"_coconut_case_match_check_\d+$")
func_def_nodes = (ast.FunctionDef,) + ((ast.AsyncFunctionDef,) if hasattr(ast, "AsyncFunctionDef") else ())
match_fall_through_hint = " (when the match on line {ln} fails, the function ends without returning anything, so it needs an 'else:')"
case_fall_through_hint = " (when no case of the match on line {ln} matches, the function ends without returning anything, so it needs more cases or an 'else:')"
# (which are the only lines that it puts them on, unlike comments in the Coconut code)
method_def_regex = re.compile(r"\s*(?:@|(?:async\s+)?def\s)")

# matches MyPy's error for a variable that it can't work out all of the type of, for one of the variables that a nested call gets
#  split up into only for type checkers (see coconut/compiler/nested_calls.py) or that a statement lambda is assigned to, which it
#  doesn't say about the call or a lambda itself
internal_annotation_regex = re.compile(r'Need\s+type\s+annotation\s+for\s+"_coconut_(?:stage|lambda)_\d+"')

# matches MyPy's error about the variance of a protocol's type variable, and a compiled class that uses a type variable that Coconut
#  made for a type parameter, whose variance is inferred, other than by MyPy, which doesn't support TypeVar(..., infer_variance=True)
protocol_variance_regex = re.compile(r"(?:Invariant|Covariant|Contravariant)\s+type\s+variable\s+\S+\s+used\s+in\s+protocol\s+where\s+\w+\s+one\s+is\s+expected")
type_param_class_regex = re.compile(r"\s*class\b.*\b_coconut_typevar_")

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def mentions_internals(message):
    """Whether a type checker's message still refers to Coconut's internals."""
    return internal_name_regex.search(message) is not None


def get_unchecked_lines(compiled_lines):
    """Get the indices of the lines of compiled code that type checkers don't check since they only run when not TYPE_CHECKING.

    Type checkers don't report the unneeded type: ignore and pyright: ignore comments on those lines."""
    unchecked = set()
    # (the indentation of each if TYPE_CHECKING that we could get to the else of, and of the unchecked block that we're in)
    checked_if_indents = []
    unchecked_indent = None
    for i, line in enumerate(compiled_lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = line[:-len(stripped)]
        if unchecked_indent is not None:
            if len(indent) > len(unchecked_indent):
                unchecked.add(i)
                continue
            unchecked_indent = None
        if_match = type_checking_if_regex.match(line)
        else_match = else_regex.match(line)
        if if_match is not None:
            starts_unchecked, code_after = if_match.group(2), if_match.group(3)
        elif else_match is not None:
            starts_unchecked, code_after = indent in checked_if_indents, else_match.group(2)
        else:
            starts_unchecked = code_after = None
        if starts_unchecked and code_after:
            unchecked.add(i)
        elif starts_unchecked:
            unchecked_indent = indent
        checked_if_indents = [if_indent for if_indent in checked_if_indents if len(if_indent) < len(indent)]
        if if_match is not None and not starts_unchecked:
            checked_if_indents.append(indent)
    return unchecked


def unused_ignore_comment_regex(message):
    """If the message is a type checker's report of an unneeded type: ignore or pyright: ignore comment,
    get a regex that matches that comment (and only comments that would ignore the same thing), else None.

    Coconut's generated code has such comments of its own, which aren't always needed, and copies the
    comments on a line of Coconut code to every line that that line compiles to, so these reports are
    only worth showing if the Coconut code has that comment and none of its copies are needed."""
    match = unused_ignore_report_regex.search(message)
    if match is None:
        return None
    if match.group("type"):
        return re.compile(r"#\s*type:\s*ignore\b")
    if match.group("rule"):
        return re.compile(r"#\s*pyright:\s*ignore\[[^\]]*\b" + match.group("rule") + r"\b")
    return re.compile(r"#\s*pyright:\s*ignore(?!\[)")


def terminates(stmts):
    """Determine whether the given statements (as from ast) always return, raise, or, in a tail-recursive function, start over."""
    last_stmt = stmts[-1] if stmts else None
    return isinstance(last_stmt, (ast.Return, ast.Raise, ast.Continue)) or (
        isinstance(last_stmt, ast.If) and terminates(last_stmt.body) and terminates(last_stmt.orelse)
    )


def is_type_checking_if(stmt):
    """Determine whether the given statement (as from ast) is an if TYPE_CHECKING without an else."""
    return isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Name) and stmt.test.id == "TYPE_CHECKING" and not stmt.orelse


def get_match_check(stmt):
    """If the given statement (as from ast) is an if that checks whether a pattern matched, get (the name of the variable that says
    so, whether it's a match that the if checks for), else (None, None)."""
    if isinstance(stmt, ast.If):
        # (the first is for match statements with one pattern, the second for ones with cases)
        if isinstance(stmt.test, ast.Name) and match_check_var_regex.match(stmt.test.id):
            return stmt.test.id, True
        if isinstance(stmt.test, ast.Compare) and isinstance(stmt.test.left, ast.Name) and case_check_var_regex.match(stmt.test.left.id):
            checked_for = stmt.test.comparators[0]
            return stmt.test.left.id, getattr(checked_for, "value", None) is True or getattr(checked_for, "id", None) == "True"
    return None, None


def find_fall_through(message, compiled_lines, line_ind):
    """If the message, about the given line of compiled code, says that a function can end without returning anything, and that's
    certainly because nothing in the match that it ends with matched, get (the index of the compiled line for that match, whether
    it has cases), else None."""
    is_missing_return = missing_return_regex.match(message) is not None
    if not is_missing_return and not returns_none_regex.match(message):
        return None
    try:
        tree = ast.parse("\n".join(compiled_lines) + "\n")
    except Exception:
        # (it's for a newer Python than this one)
        return None
    func = None
    for node in ast.walk(tree):
        if isinstance(node, func_def_nodes) and node.lineno <= line_ind + 1 and (func is None or node.lineno > func.lineno):
            func = node
    if func is None or is_missing_return and line_ind + 1 >= func.body[0].lineno:
        return None
    body = func.body
    # tail-recursive functions are compiled to a loop that ends with a return None of Coconut's own
    if isinstance(body[-1], ast.While) and "_coconut_tre_check" in "".join(compiled_lines[body[-1].lineno - 1:body[-1].body[-1].lineno]):
        return_none = body[-1].body[-1]
        if not isinstance(return_none, ast.Return) or not is_missing_return and return_none.lineno != line_ind + 1:
            return None
        body = body[-1].body[:-1]
    elif not is_missing_return:
        return None
    if not body:
        return None

    last_stmt = body[-1]
    check_var, checks_for_match = get_match_check(last_stmt)
    if check_var is None:
        return None
    if match_check_var_regex.match(check_var):
        # (without an else, the only thing in it is what it tells type checkers about what didn't match)
        else_stmts = last_stmt.orelse
        has_else = bool(else_stmts) and not (
            len(else_stmts) == 1 and is_type_checking_if(else_stmts[0]) and all(isinstance(stmt, ast.Assert) for stmt in else_stmts[0].body)
        )
        return None if has_else or not terminates(last_stmt.body) else (last_stmt.lineno - 1, False)
    # (what's run if no case matches is either in the else of the last check for a match, or in a check for there not being one)
    unmatched_stmts = [last_stmt]
    while checks_for_match and unmatched_stmts and not is_type_checking_if(unmatched_stmts[-1]):
        last_stmt = unmatched_stmts[-1]
        inner_check_var, checks_for_match = get_match_check(last_stmt)
        if inner_check_var != check_var:
            return None
        unmatched_stmts = last_stmt.orelse
    if not checks_for_match:
        if last_stmt.orelse:
            return None
        unmatched_stmts = last_stmt.body
    # (without an else, the only thing in it checks for type checkers whether every possible value is handled)
    if len(unmatched_stmts) != 1 or not is_type_checking_if(unmatched_stmts[0]):
        return None
    if not any(isinstance(node, ast.Attribute) and node.attr == "match_unhandled" for node in ast.walk(unmatched_stmts[0])):
        return None
    for node in ast.walk(func):
        if get_match_check(node) == (check_var, True) and not terminates(node.body):
            return None
    return unmatched_stmts[0].lineno - 1, True


def add_fall_through_hint(message, coconut_ln, has_cases):
    """Add which match the function that the message is about can end without returning anything after (see find_fall_through)."""
    match = missing_return_regex.match(message) or returns_none_regex.match(message)
    hint = (case_fall_through_hint if has_cases else match_fall_through_hint).format(ln=coconut_ln)
    return message[:match.end()] + hint + message[match.end():]


def has_internal_notes(message):
    """Whether the notes that MyPy gives with the given error message are only about Coconut's internals, as the ones for
    functions that can't be composed are, since they list all of the overloads of _coconut_base_compose."""
    return compose_mismatch_message in message


def is_internal_note(message, compiled_lines, line_ind):
    """Whether the message, about the given line of compiled code, is MyPy's note that it isn't checking the function that an
    annotation is in (since it doesn't check functions with no annotations), but for one of Coconut's own variables, its note
    about one of Coconut's own type: ignore comments, or its error about one of Coconut's own variables needing an annotation or
    being declared with the wrong variance."""
    if internal_annotation_regex.search(message):
        return True
    if internal_ignore_note_regex.search(message):
        line_regex = method_def_regex
    elif unchecked_annotation_regex.search(message) or view_ignore_note_regex.search(message):
        line_regex = internal_var_regex
    elif protocol_variance_regex.search(message):
        line_regex = type_param_class_regex
    else:
        return False
    return 0 <= line_ind < len(compiled_lines) and line_regex.match(compiled_lines[line_ind]) is not None


# matches what type checkers say where isinstance or issubclass is given a type alias, which Coconut's take (and which the compiler
#  only knows to be one, and so only shows type checkers what it stands for, if it's from the same file; see
#  Compiler.isinstance_calls_proc)
type_alias_class_regex = re.compile(
    r'Argument\s+2(?:\s+to\s+"(?:isinstance|issubclass)")?\s+has\s+incompatible\s+type\s+"(?:[^"]*\W)?TypeAliasType\b[^"]*";\s+expected\s+"_ClassInfo"'
    r'|Argument\s+of\s+type\s+"[^"]*"\s+cannot\s+be\s+assigned\s+to\s+parameter\s+"class_or_tuple"\s+of\s+type\s+"_ClassInfo"(?:.|\n)*"TypeAliasType"\s+is\s+not\s+assignable\s+to\s+(?:"type"|type\s+"_ClassInfo")',
)
# matches what MyPy can also say about that
generic_class_regex = re.compile(r"Parameterized\s+generics\s+cannot\s+be\s+used\s+with\s+class\s+or\s+instance\s+checks")
python_isinstance_regex = re.compile(r"\bpy_is(?:instance|subclass)\b")


def get_type_alias_class_lines(messages):
    """Get the places of the given [(place, MyPy message), ...] where isinstance or issubclass is given a type alias."""
    return frozenset(place for place, message in messages if type_alias_class_regex.search(message))


def is_type_alias_class_error(message, compiled_line, has_type_alias=False):
    """Whether the message, about the given line of compiled code, is a type checker's error about isinstance or issubclass being
    given a type alias, where has_type_alias is whether that line is known to do that."""
    return (
        type_alias_class_regex.search(message) is not None
        or has_type_alias and generic_class_regex.search(message) is not None
    ) and python_isinstance_regex.search(compiled_line) is None


# matches what Pyright can say about an update section in a loop that updates a variable that it's narrowed, as in 'x |>= (.n = 1)'
#  under 'if isinstance(x, A):', since it gives a lambda's parameter the type Never if it gets to it before it knows what the variable
#  can be after the loop's first time (see update_check_lambda in the compiler)
unknown_update_regex = re.compile(
    r'Argument of type "(?:\(_coconut_upd_obj: Never\b[^\n]*" cannot be assigned to parameter "_coconut_check"'
    r'|[^\n]*" cannot be assigned to parameter "_coconut_new_value" of type "Never")'
)


class CopiedErrors(object):
    """Finds the errors that are about the same code, or another copy of it, as the same error that it already has. Type
    checkers check the code of a case of a case def with several type(...) signatures once for each of them (see
    coconut/compiler/case_checks.py), and what's wrong with it for one of them is usually wrong with it for all of them,
    other than for the types that the message gives.

    This also finds the errors about Coconut's isinstance being given what only Python's own doesn't take (see
    is_type_alias_class_error), for which mypy_messages has to have all of MyPy's [((path, line index), message), ...], and
    Pyright's errors about updates of what it doesn't know the type of yet (see unknown_update_regex)."""

    def __init__(self, mypy_messages=()):
        self.type_alias_class_lines = get_type_alias_class_lines(mypy_messages)
        # {(path, compiled line, message without its types): the index of the first such line with that error}
        self.first_line_inds = {}
        # the (path, line index, start of the error)s of the errors so far
        self.line_errors = set()
        # {(path, number of a Coconut line): the names of the data types that have a data pattern on it that never matches}
        self.never_matching = {}
        # the (path, start of the error)s of the errors about a method of a union not matching the one in another class
        self.union_methods = set()

    def is_copy(self, message, path, compiled_lines, line_ind):
        """Whether the given error message for the given line of the compiled Coconut code at the given path shouldn't be shown."""
        if not 0 <= line_ind < len(compiled_lines):
            return False
        # (which includes the number of the Coconut line that it's from)
        compiled_line = compiled_lines[line_ind].strip()
        line_num = coconut_line_num_regex.search(compiled_line)
        if not line_num:
            return False
        if is_type_alias_class_error(message, compiled_line, (path, line_ind) in self.type_alias_class_lines):
            return True
        if unknown_update_regex.match(message):
            return True
        message = clean_message(message)
        # (type checkers also check how many positional patterns there are in the match statements that they see the cases as, which
        #  come after what checks the data patterns)
        never_match = never_matches_copy_regex.search(message)
        if never_match:
            self.never_matching.setdefault((path, line_num.group(0)), []).append(never_match.group("cls"))
        too_many_match = too_many_patterns_regex.search(message)
        if too_many_match:
            never_matching = self.never_matching.get((path, line_num.group(0)), ())
            cls = too_many_match.group("cls") or too_many_match.group("indexed_cls")
            if cls in never_matching or cls is None and never_matching:
                return True
        union_method = union_method_copy_regex.match(message)
        if union_method:
            key = path, union_method.group(0)
            is_copy = key in self.union_methods
            self.union_methods.add(key)
            return is_copy
        # (the other lines of a Pyright message only explain the first, and it can report the same argument of a call of a class
        #  several times with different ones, having tried to work out its type parameters in several ways)
        first_line = message if mypy_error_code_regex.search(message) else message.split("\n", 1)[0]
        # (MyPy can say that a composition's functions don't go together for several reasons)
        if compose_mismatch_message in first_line:
            first_line = compose_mismatch_message
        line_error = path, line_ind, " ".join(first_line.split())
        if line_error in self.line_errors:
            return True
        self.line_errors.add(line_error)
        message = " ".join(quoted_regex.sub('""', message.split("\n", 1)[0]).split())
        return self.first_line_inds.setdefault((path, compiled_line, message), line_ind) != line_ind


def drop_covered_overload_errors(diagnostics):
    """Get the given Pyright diagnostics without the errors that only say that no overload of a function matches where there's
    another error inside of the same call. When only one overload could have been meant, Pyright reports both that and what's
    wrong with the arguments for that overload. For fmap, that's always the overload for arrays, whatever the object is, so
    there it's the other way around."""
    diagnostics_by_file = {}
    for diagnostic in diagnostics:
        if diagnostic.get("severity") == "error" and not fmap_array_regex.search(diagnostic.get("message", "")):
            diagnostics_by_file.setdefault(diagnostic.get("file", ""), []).append(diagnostic)

    def get_span(diagnostic):
        """Get the (line, column)s where the given diagnostic starts and ends."""
        return tuple((pos.get("line", 0), pos.get("character", 0)) for pos in (diagnostic.get("range", {}).get(end, {}) for end in ("start", "end")))

    def is_covered(diagnostic):
        """Whether the given diagnostic is such an error."""
        if diagnostic.get("severity") != "error" or not unexplained_overloads_regex.match(diagnostic.get("message", "")):
            return False
        start, end = get_span(diagnostic)
        for other in diagnostics_by_file[diagnostic.get("file", "")]:
            other_start, other_end = get_span(other)
            if start <= other_start and other_end <= end and other.get("rule") == "reportArgumentType":
                # (the language server doesn't show messages about Coconut's internals)
                if not mentions_internals(clean_message(other.get("message", ""))):
                    return True
        return False

    def is_about_arrays(diagnostic):
        """Whether the given diagnostic is an error about something that fmap got not being an array, in a call with such an error."""
        return fmap_array_regex.search(diagnostic.get("message", "")) and any(
            unexplained_overloads_regex.match(other.get("message", ""))
            and get_span(other)[0] <= get_span(diagnostic)[0] and get_span(diagnostic)[1] <= get_span(other)[1]
            for other in diagnostics_by_file.get(diagnostic.get("file", ""), ())
        )

    diagnostics = [diagnostic for diagnostic in diagnostics if not is_about_arrays(diagnostic)]
    return [diagnostic for diagnostic in diagnostics if not is_covered(diagnostic)]


def split_bracketed(text, start):
    """Split the comma-separated contents of the brackets that open right before text[start]
    into their top-level items, returning (items, index after the closing bracket), or (None, start)."""
    items = []
    depth = 0
    item_start = start
    i = start
    while i < len(text):
        c = text[i]
        if c in "[(":
            depth += 1
        elif c in "])":
            if depth == 0:
                if c != "]":
                    return None, start
                items.append(text[item_start:i].strip())
                return items, i + 1
            depth -= 1
        elif c == "," and depth == 0:
            items.append(text[item_start:i].strip())
            item_start = i + 1
        elif c == "\n":
            return None, start
        i += 1
    return None, start


def decode_anon_namedtuple_fields(encoded_fields):
    """Get the fields of an anonymous namedtuple from the end of its type's name, written as
    _<length><name> for each field (see anon_namedtuple_type_name in coconut/compiler/util.py), or None."""
    fields = []
    i = 0
    while i < len(encoded_fields):
        if encoded_fields[i] != "_":
            return None
        start = j = i + 1
        while j < len(encoded_fields) and encoded_fields[j].isdigit():
            j += 1
        if j == start:
            return None
        end = j + int(encoded_fields[start:j])
        if end > len(encoded_fields):
            return None
        fields.append(encoded_fields[j:end])
        i = end
    return fields


def rewrite_generics(message, regex, render):
    """Rewrite each match of regex (which ends with an open bracket) and the bracketed type arguments
    after it with render(match, type arguments), unless render returns None."""
    pieces = []
    last = 0
    for match in regex.finditer(message):
        if match.start() < last:
            continue
        type_args, end = split_bracketed(message, match.end())
        if type_args is None:
            continue
        rendered = render(match, type_args)
        if rendered is None:
            continue
        pieces.append(message[last:match.start()])
        pieces.append(rendered)
        last = end
    pieces.append(message[last:])
    return "".join(pieces)


def render_section(match, type_args):
    """Render an operator section type like _coconut_add_right_section[int] as (. + int)."""
    if len(type_args) != 1 or match.group(1) not in op_func_symbols:
        return None
    op = op_func_symbols[match.group(1)]
    if match.group(2) == "left":
        return "(" + type_args[0] + " " + op + " .)"
    else:
        return "(. " + op + " " + type_args[0] + ")"


def render_old_section(match, type_args):
    """Render an operator section type like _coconut_operator_section[_coconut_add_func, int] as (. + int)."""
    if len(type_args) != 2:
        return None
    func, operand = type_args
    op_match = op_func_regex.match(func)
    if not op_match or op_match.end() != len(func) or op_match.group(1) not in op_func_symbols:
        return None
    op = op_func_symbols[op_match.group(1)]
    if match.group(1) == "left":
        return "(" + operand + " " + op + " .)"
    else:
        return "(. " + op + " " + operand + ")"


def leave_out_default_errors(message):
    """Write Expected[int, BaseException] as it's usually written, Expected[int]."""

    def render(match, type_args):
        if len(type_args) != 2:
            return None
        result, error = map(leave_out_default_errors, type_args)
        return "Expected[" + result + ("" if error == "BaseException" else ", " + error) + "]"

    return rewrite_generics(message, expected_type_regex, render)


def rewrite_anon_namedtuples(message):
    """Rewrite anonymous namedtuple types into what they'd look like in Coconut."""
    pieces = []
    last = 0
    for match in anon_namedtuple_regex.finditer(message):
        if match.start() < last:
            continue
        fields = decode_anon_namedtuple_fields(match.group(1))
        if fields is None:
            continue
        end = match.end()
        if match.group(2):
            type_args, end = split_bracketed(message, match.end())
            if type_args is None or len(type_args) != len(fields):
                continue
            rendered = "(" + ", ".join(field + ": " + type_arg for field, type_arg in zip(fields, type_args)) + ")"
        else:
            rendered = "(" + ", ".join(fields) + ")"
        pieces.append(message[last:match.start()])
        pieces.append(rendered)
        last = end
    pieces.append(message[last:])
    return "".join(pieces)


def render_custom_op(match):
    """Render the name of a custom operator's function, like _coconut_op_U3c_U2b_U3e, as its operator function, (<+>)."""
    return "(" + "".join(chr(int(code_point, 16)) for code_point in match.group(1).split("_U")[1:]) + ")"


def to_coconut_type(typ):
    """Write a type from a type checker's message the way that Coconut does, if it's a tuple, Sequence, or Iterable."""
    match = re.match(r"([Tt]uple|Sequence|Iterable)\[", typ)
    type_args, end = split_bracketed(typ, match.end()) if match else (None, None)
    if type_args is None or end != len(typ):
        return typ
    if match.group(1) in ("Sequence", "Iterable"):
        return coconut_type_atom(type_args[0]) + ("[]" if match.group(1) == "Sequence" else "$[]")
    if type_args == ["()"]:
        return "(;)"
    return "(" + "; ".join(to_coconut_type(type_arg) for type_arg in type_args) + (";" if len(type_args) == 1 else "") + ")"


def coconut_type_atom(typ):
    """Do the same as to_coconut_type, but for something that comes before a [] or $[]."""
    new_typ = to_coconut_type(typ)
    return new_typ if new_typ != typ or re.match(r"[\w.]+(?:\[.*\])?\Z", typ) else "(" + typ + ")"


def rewrite_check_message(message):
    """Rewrite the messages of the checks of pattern-matching that Coconut generates for type checkers, or return None."""
    first_line, newline, rest = message.partition("\n")
    for regexes, new_message in (
        (union_check_regexes, union_check_message),
        (case_data_check_regexes, case_data_check_message),
        (total_check_regexes, total_check_message),
    ):
        for regex in regexes:
            # (MyPy wraps its messages with --pretty, so this also looks past the first line)
            match = regex.match(first_line) or regex.match(message)
            if match:
                unhandled = match.group("unhandled")
                groups = match.groupdict()
                # (with any Any around it, as Pyright shows it inside the brackets)
                if groups.get("before"):
                    unhandled = " ".join(groups["before"].split()) + " " + unhandled
                if groups.get("after"):
                    unhandled += " " + " ".join(groups["after"].split())
                code_match = mypy_error_code_regex.search(message)
                return new_message.format(unhandled=unhandled) + ("  " + code_match.group(0).strip() if code_match else "")
    for regex in never_matches_regexes:
        match = regex.match(first_line) or regex.match(message)
        if match:
            code_match = mypy_error_code_regex.search(message)
            return never_matches_message.format(cls=match.group("cls")) + ("  " + code_match.group(0).strip() if code_match else "")
    for regex in text_check_regexes:
        match = regex.match(first_line) or regex.match(message)
        if match:
            code_match = mypy_error_code_regex.search(message)
            typ = " ".join(impossible_subclass_regex.sub("", match.group("type")).split())
            return text_check_message.format(type=typ) + ("  " + code_match.group(0).strip() if code_match else "")
    return None


def add_union_attr_hint(message):
    """Explain a type checker's message about accessing an attribute of a Union type, if it's one, since that's
    what accessing a static method, class method, or class attribute of a union gives."""
    first_line, newline, rest = message.partition("\n")
    for regex in union_attr_regexes:
        match = regex.match(first_line)
        if match:
            hint = union_attr_hint.format(attr=match.group("attr"))
            code_match = mypy_error_code_regex.search(first_line)
            if code_match:
                first_line = first_line[:code_match.start()] + hint + first_line[code_match.start():]
            else:
                first_line += hint
            return first_line + newline + rest
    return message


def add_tuple_method_hint(message):
    """Explain a type checker's message about a method that overrides one of tuple's with different types, if it's one."""
    for regex in tuple_method_regexes:
        match = regex.match(message)
        if match:
            method = match.group("method") or match.group("returning_method")
            return message[:match.end()] + tuple_method_hints.get(method, tuple_method_hint) + message[match.end():]
    return message


def rewrite_union_method_message(message):
    """Rewrite MyPy's message about a method of a union not matching the one in another base class of its variants, if it's one."""

    def rewrite(match):
        is_tuple_base = match.group("base") in tuple_base_names
        return (union_tuple_method_message if is_tuple_base else union_method_message).format(
            hint=tuple_method_hints.get(match.group("method"), tuple_method_hint), **match.groupdict()
        )

    return union_method_regex.sub(rewrite, message)


def split_callable(typ):
    """Get the (parameters, return type) of a type like (int) -> str or Callable[[int], str], or None if it isn't one."""
    if typ.startswith("("):
        depth = 0
        for i, c in enumerate(typ):
            if c in "([":
                depth += 1
            elif c in ")]":
                depth -= 1
                if depth == 0:
                    return (typ[1:i], typ[i + 1:][len(" -> "):]) if typ[i + 1:].startswith(" -> ") else None
        return None
    if typ.startswith("Callable[["):
        items, _ = split_bracketed(typ, len("Callable["))
        if items and len(items) == 2 and items[0].endswith("]"):
            return items[0][1:-1], items[1]
    return None


def composed_func_type(typ):
    """Get the type of the function in the type of what compiled code gives _coconut_base_compose for it."""
    if typ.startswith("tuple["):
        items, end = split_bracketed(typ, len("tuple["))
        if items and len(items) == 3 and end == len(typ):
            return items[0]
    return typ


def rewrite_compose_message(message):
    """Rewrite a type checker's message about functions that don't go together in a composition to say so, if it's one."""
    for regex in compose_mismatch_regexes:
        if regex.match(message):
            return regex.sub(lambda match: compose_mismatch_message, message)
    for regex in compose_arg_regexes:
        match = regex.match(message)
        if not match:
            continue
        groups = match.groupdict()
        func = composed_func_type(groups["func"] or "overloaded function")
        explanation = ""
        if groups.get("param"):
            expected_match = compose_expected_regex.search(message, match.end())
            expected = (expected_match.group("expected") or expected_match.group("or_expected")) if expected_match else ""
            if expected_match and expected_match.group("expected"):
                # (moved up to where the line that they explain was)
                indent = len(expected_match.group("indent"))
                for line in message[expected_match.end():].split("\n")[1:]:
                    if not line[:indent + 1].isspace():
                        break
                    explanation += "\n" + line[indent:]
            is_first = groups["param"] == "_f0" or expected.startswith("(**")
            rest = ""
        else:
            is_first = groups["index"] == ("2" if groups["kind"] == "back" else "1")
            expected = composed_func_type(groups["expected"])
            rest = message[match.end():]
        given = split_callable(expected)
        if is_first and split_callable(func) is None and func != "overloaded function" and not func.startswith("type["):
            new_message = compose_not_func_message.format(func=func)
        elif is_first or not given or not given[0] or given[0] in ("...", "Any", "Never") or mentions_internals(given[0]):
            new_message, explanation = compose_mismatch_message, ""
        elif (split_callable(func) or ("",))[0] == given[0]:
            # (where what the composition itself has to be a function to is known, MyPy can also blame the last function for it)
            new_message = compose_return_message.format(func=func, ret=given[1])
        else:
            new_message = compose_call_message.format(func=func, given=given[0])
        return new_message + explanation + rest
    return message


def add_iterator_hint(message):
    """Explain a type checker's message about using something that isn't an iterator, but can be iterated over, as one, if it's one."""
    # (a name in a pattern that already has another type should get another name instead)
    if message.startswith("Incompatible types in capture pattern"):
        return message
    match = pyright_not_an_iterator_regex.search(message)
    if match:
        hint_ind = message.index("\n")
    else:
        match = next((match for match in (regex.search(message) for regex in mypy_not_an_iterator_regexes) if match), None)
        if not match:
            return message
        hint_ind = match.end()
    item = match.groupdict().get("item")
    if item:
        # (Pyright's names for type variables include the scope they're from)
        item = re.sub(r"(\w)@\w+", r"\1", item)
        hint = iterator_type_hint.format(item=item, coconut_item=coconut_type_atom(item))
    else:
        hint = iterator_next_hint
    return message[:hint_ind] + hint + message[hint_ind:]


def add_no_match_args_hint(message):
    """Explain a type checker's message about positional arguments in a pattern for a class with no __match_args__, if it's one."""
    for regex in no_match_args_regexes:
        # (MyPy wraps its messages with --pretty, so this also looks past the first line)
        match = regex.match(message)
        if match:
            # (MyPy also gives the module that the class is from)
            hint = no_match_args_hint.format(cls=match.group("cls").split(".")[-1])
            return message[:match.end()] + hint + message[match.end():]
    return message


def add_sequence_operand_hint(message):
    """Explain a type checker's message about using an operator on a Sequence that only particular kinds of sequences have, if it's one."""
    match = sequence_operand_regex.match(message) or sequence_add_regex.match(message)
    if match is None:
        return message
    item = " ".join(match.group("item").split())
    hint = sequence_operand_hint.format(item=to_coconut_type(item), item_atom=coconut_type_atom(item), op=match.groupdict().get("op", "+"))
    return message[:match.end()] + hint + message[match.end():]


def add_no_method_hint(message):
    """Give what to use instead in a type checker's message about a method from another language that there isn't one of in Python
    or Coconut, or about changing a Sequence, if it's one."""
    for regex in no_method_regexes:
        match = regex.match(message)
        if not match:
            continue
        cls, attr = match.group("cls"), match.group("attr")
        hint = None
        if cls == "Sequence" and attr in list_mutators and match.group("args"):
            item = " ".join(match.group("args").split())
            hint = no_mutator_hint.format(item=to_coconut_type(item), item_atom=coconut_type_atom(item))
        for method_hints in method_hints_for.get(cls, ()):
            for names, instead in method_hints.items():
                if hint is None and attr in names:
                    hint = no_method_hint.format(instead=instead)
        if hint is not None:
            return message[:match.end()] + hint + message[match.end():]
    return message


def add_simple_hint(message, regexes, hint):
    """Add the given hint to a type checker's message after what one of the given regexes matches at its start, if any does."""
    for regex in regexes:
        match = regex.match(message)
        if match:
            return message[:match.end()] + hint + message[match.end():]
    return message


def add_tuple_arg_hint(message):
    """Explain a type checker's message about a function of several arguments that gets called with one tuple, if it's one."""
    for regex in tuple_arg_regexes:
        match = regex.match(message)
        if not match:
            continue
        groups = match.groupdict()
        if groups.get("params"):
            # (split_bracketed splits up what's in the brackets, so this gives it the end of them too)
            params, _ = split_bracketed(groups["params"] + "]", 0)
            names = [param.split(":")[0].strip() for param in params or ()]
            items, _ = split_bracketed(params[0], params[0].index("[") + 1) if params else (None, None)
        else:
            items, _ = split_bracketed(" ".join(groups["items"].split()), 0)
            names = list("abcdefgh"[:groups["more_params"].count("Any") + 1])
        if items is None or len(items) != len(names) or not all(re.match(r"\w+\Z", name, re.U) for name in names):
            continue
        return message[:match.end()].rstrip() + tuple_arg_hint.format(params=", ".join(names)) + message[match.end():]
    return message

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


def clean_message(message):
    """Rewrite a Pyright or MyPy message about compiled Coconut code to not refer to Coconut's internals where possible.

    Pyright messages can have more lines that explain the first; a rewritten exhaustiveness check
    replaces them all, since they only explain the internals. Anything that isn't recognized is left as-is."""
    message = leave_out_default_errors(message)
    message = add_union_attr_hint(message)
    message = rewrite_union_method_message(message)
    message = rewrite_compose_message(message)
    message = own_contains_regex.sub(r'\1tuple"', message)
    message = data_fields_of_regex.sub(r'"\1"', message)
    message = union_never_regex.sub("", message)
    message = add_tuple_method_hint(message)
    message = add_iterator_hint(message)
    message = add_no_match_args_hint(message)
    message = add_sequence_operand_hint(message)
    message = add_simple_hint(message, not_a_sequence_regexes, not_a_sequence_hint)
    message = add_no_method_hint(message)
    message = add_simple_hint(message, empty_tuple_type_regexes, empty_tuple_type_hint)
    message = add_simple_hint(message, chain_regexes, chain_hint)
    message = add_tuple_arg_hint(message)
    message = fmap_overloads_regex.sub(lambda match: match.group(1) + fmap_overloads_hint, message)
    for hint_regex, coconut_hint in tuple_type_hints:
        message = hint_regex.sub(coconut_hint, message)
    if (
        not mentions_internals(message)
        and not any(internal in message for internal in ("@base", "match_must_", "must_not_be_text", "._coconut_op_"))
    ):
        return message

    for regex in update_type_regexes:
        message = regex.sub(lambda match: update_type_message.format(**match.groupdict()), message)

    check_message = rewrite_check_message(message)
    if check_message is not None:
        return check_message

    message = custom_op_regex.sub(render_custom_op, message)
    message = scoped_name_regex.sub(r"\1", message)
    message = comp_var_regex.sub("", message)
    message = internal_module_regex.sub("", message)
    message = internal_scope_regex.sub(r"\1", message)
    message = rewrite_generics(message, section_regex, render_section)
    message = rewrite_generics(message, old_section_regex, render_old_section)
    message = any_section_regex.sub("operator section", message)
    message = pattern_param_regex.sub(r"arg\1", message)
    message = rewrite_anon_namedtuples(message)
    message = itemgetter_regex.sub(lambda m: "(.[" + ("-" if m.group(1) else "") + m.group(2) + "])", message)
    message = op_func_regex.sub(lambda m: "(" + op_func_symbols[m.group(1)] + ")" if m.group(1) in op_func_symbols else m.group(0), message)
    message = op_func_regex.sub(lambda m: builtin_func_names.get(m.group(1), m.group(0)), message)
    message = quoted_compose_regex.sub("function composition", message)
    message = builtin_regex.sub(r"\1", message)
    message = renamed_regex.sub(lambda m: renamed_names[m.group(1)], message)
    return message
