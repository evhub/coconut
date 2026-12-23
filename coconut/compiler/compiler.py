#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude, Adam Forest (ad4mf06), Sam (esvanha), nae3x
License: Apache 2.0
Description: Compiles Coconut code into Python code.
"""

# Table of Contents:
#   - Imports
#   - Utilities
#   - Compiler
#   - Processors
#   - Handlers
#   - Managers
#   - Checking Handlers
#   - Endpoints
#   - Binding

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import os
import re
import ast
import __future__
import warnings
from contextlib import contextmanager
from functools import update_wrapper
from collections import OrderedDict, defaultdict
from threading import Lock
from copy import copy

from coconut._pyparsing import (
    USE_COMPUTATION_GRAPH,
    CPYPARSING,
    USE_CACHE,
    SUPPORTS_INCREMENTAL,
    ParseBaseException,
    ParseResults,
    ParserElement,
    FollowedBy,
    col as getcol,
    nums,
    _trim_arity,
    all_parse_elements,
    __version__ as pyparsing_version,
)

from coconut.root import _coconut_partial as partial
from coconut.constants import (
    PY35,
    supported_py3_vers,
    byte_order_mark,
    indchars,
    default_whitespace_chars,
    keyword_vars,
    const_vars,
    python_op_magic_methods,
    file_directive_flags,
    deprecated_file_directive_flags,
    openindent,
    closeindent,
    strwrapper,
    pipe_into_call_builtin_min_args,
    type_union_call_arg_indices,
    errwrapper,
    lnwrapper,
    unwrapper,
    open_chars,
    close_chars,
    str_chars,
    tabideal,
    match_to_args_var,
    match_to_kwargs_var,
    new_to_old_stdlib,
    reserved_prefix,
    function_match_error_var,
    legal_indent_chars,
    format_var,
    none_coalesce_var,
    is_data_var,
    starred_data_var,
    union_base_prefix,
    data_fields_prefix,
    data_defaults_var,
    data_seq_methods,
    data_optional_seq_methods,
    data_seq_search_methods,
    data_cmp_methods,
    data_cmp_ops,
    data_tuple_ops,
    funcwrapper,
    non_syntactic_newline,
    lazy_get_func,
    anon_namedtuple_typevar_prefix,
    reserved_vars,
    other_language_constants,
    deprecated_builtin_replacements,
    deprecated_builtin_aliases,
    coconut_type_syntax_forms,
    in_place_method_alternatives,
    generated_file_comment,
    generated_file_from_source_comment,
    early_passthrough_wrapper,
    super_names,
    tco_unneeded_builtins,
    untcoable_builtins,
    untcoable_imports,
    untcoable_modules,
    shadowable_no_tco_funcs,
    modules_of_builtins,
    star_importable_modules,
    custom_op_var,
    all_keywords,
    reserved_compiler_symbols,
    delimiter_symbols,
    reserved_command_symbols,
    streamline_grammar_for_len,
    all_builtins,
    highlight_exceptions,
    pure_mutation_ok_methods,
    unshadow_checked_builtins,
    in_place_op_funcs,
    update_check_formats,
    match_first_arg_var,
    match_cls_arg_var,
    implicit_cls_methods,
    import_existing,
    use_adaptive_any_of,
    reverse_any_of,
    tempsep,
    disable_incremental_for_len,
    save_new_cache_items,
    cache_validation_info,
    incremental_mode_cache_size,
    incremental_cache_limit,
    use_line_by_line_parser,
    coconut_cache_dir,
    wildcard,
    match_wildcard_target,
    max_name_lookbehind,
    max_call_arg_lookbehind,
    max_match_nesting,
)
from coconut.compiler_settings import CompilerSettings
from coconut.util import (
    pickle,
    disabled_gc,
    clip,
    literal_lines,
    clean,
    get_target_info,
    get_clock_time,
    get_name,
    assert_remove_prefix,
    assert_remove_suffix,
    dictset,
    noop_ctx,
    create_method,
    univ_open,
    staledict,
    ensure_dir,
    checksum,
    lazy_regex,
    OperatorImportFinder,
    is_nonword_name_char,
    nonword_name_start_chars,
)
from coconut.exceptions import (
    CoconutException,
    CoconutSyntaxError,
    CoconutParseError,
    CoconutStyleError,
    CoconutTargetError,
    CoconutInternalException,
    CoconutSyntaxWarning,
    CoconutDeferredSyntaxError,
    CoconutInternalSyntaxError,
)
from coconut.terminal import (
    logger,
    complain,
    internal_assert,
)
from coconut.compiler.matching import (
    Matcher,
    case_prefilters,
    type_checking_declarations,
    match_funcdef_setup_code,
    match_args_len_code,
    case_kwargs_code,
    get_match_names,
    get_all_match_names,
    get_match_class,
    narrowing_lines,
    type_checking_block,
)
from coconut.compiler.grammar import (
    Grammar,
    make_lazy_list,
    make_lazy_comp,
    make_lambda,
    disallow_yield_and_await,
    get_infix_items,
    typedef_callable_handle,
    op_funcdef_handle,
    pipe_info,
    implicit_partial_split,
    implicit_partial_pieces,
    implicit_partial_apply,
    implicit_partial_display,
    implicit_partial_runtime,
    partial_func_for,
    partial_op_item_handle,
    left_section_func_for,
    infix_ops_for_funcs,
    left_section_ops,
    partial_arr_concat_handle,
    update_section_item,
    update_section_handle,
    split_args_list,
    join_match_funcdef,
    get_pos_args,
    arg_span_regex,
    has_default,
    collapse_non_syntactic_newlines_handle,
    comp_pipe_handle,
    compose_expr_handle,
    NoneCoalesceResult,
    PlaceholderPartialResult,
    ImplicitPartialResult,
    plain_name_regex,
)
from coconut.compiler.parse_errors import (
    char_message,
    diagnose_parse_error,
    lambda_blocks,
    unclosed_bracket,
    closing_bracket,
    top_level_text,
    split_top_level,
    previous_lines,
    line_bounds,
    enclosing_header,
    indentation_of,
    strip_line,
    strip_comment,
    get_ln_func,
    c_conditional_re,
    c_conditional_message,
    data_field_method,
    semicolon_ended_lambda,
    enclosing_method_self,
    placeholder_lambda_arg,
    other_language_prints,
    elvis_message,
)
from coconut.compiler.util import (
    lineno,
    InnerText,
    LocatedToken,
    iter_strings,
    outer_text,
    defined_before_use,
    assigned_names,
    isolated_packrat_cache,
    get_pyparsing_cache,
    anchor_col,
    ExceptionNode,
    LaterExceptionNode,
    WarningsNode,
    ComputationNode,
    StartOfStrGrammar,
    MatchAny,
    CombineToNode,
    on_new_python,
    get_vers_for_target,
    extract_line_num_from_comment,
    getline,
    addskip,
    count_end,
    paren_change,
    is_lambda_expr,
    split_display,
    split_tail_expr,
    find_at_top_level,
    f_str_lambda_regex,
    make_old_f_str_expr,
    is_old_f_str_text,
    next_f_str_field_depth,
    split_f_str_field,
    get_old_f_str_quotes,
    split_none_aware_lambda,
    stored_lambda_regex,
    is_bool_expr,
    block_code,
    stores_scope,
    expr_bound_names,
    word_regex,
    in_lambda,
    is_called_at,
    is_plain_positional_args,
    ind_change,
    is_blank,
    max_indentation,
    rem_comment,
    split_comment,
    attach,
    split_leading_indent,
    split_trailing_indent,
    split_leading_trailing_indent,
    parse,
    does_parse,
    transform,
    cached_parse,
    cached_try_parse,
    cached_does_parse,
    cached_parse_where,
    cached_match_in,
    match_in,
    get_target_info_smart,
    none_aware_temp_var,
    has_assignment_expr,
    split_leading_comments,
    split_at_top_level,
    find_top_level_assign,
    compile_regex,
    lazy_compile_regex,
    append_it,
    interleaved_join,
    add_list_spacing,
    strip_comments_and_join_lines,
    handle_indentation,
    tuple_str_of,
    join_words,
    anon_namedtuple_type_name,
    anon_namedtuple_type_regex,
    anon_namedtuple_fields_of,
    identifier_regex,
    join_args,
    get_highest_parse_loc,
    literal_eval,
    should_trim_arity,
    rem_and_count_indents,
    normalize_indent_markers,
    prep_grammar,
    ordered,
    tuple_str_of_str,
    dict_to_str,
    close_char_for,
    base_keyword,
    enable_incremental_parsing,
    mark_cache_stale_for,
    disable_incremental_parsing,
    move_loc_to_non_whitespace,
    move_endpt_to_non_whitespace,
    move_endpt_before_comments,
    handle_and_manage,
    manage,
    manage_evaluation,
    final,
    current_alternatives,
    are_alternatives,
    strip_enclosing_parens,
    whole_pattern,
    current_pattern_start,
    same_line,
    is_same_bracket_level,
    has_nested_async_comp,
    async_or_await_regex,
    assignment_expr_target_regex,
    split_comp_targets,
    comp_target_names,
    find_comp_clauses,
    find_first_comp_iterable,
    free_names_in_expr,
    stored_lambdas,
    is_constant_code,
    inert_expr_kind,
    split_def_annotations,
    split_named_def_annotations,
    get_annotation_names,
    add_stmt_to_end_of_block,
    is_atomic_source,
    import_stmt_end,
    TypeSyntaxConverter,
    tokenize_type,
    match_type_brackets,
    type_atom_end,
    AssociativeFlattener,
    get_cache_items_for,
    get_cache_items_reused_from,
    add_incremental_text,
    same_incremental_text,
    unique_cache_items,
    dont_reuse_failures_over,
    remove_failures_not_to_reuse,
    forget_old_incremental_texts,
    clear_packrat_cache,
    packrat_cache_in_use,
    add_packrat_cache_items,
    parse_elem_to_identifier,
    identifier_to_parse_elem,
    validate_parse_elem_identifiers,
    iter_identifiers,
    _lookup_orig,
    _lookup_loc,
    _value_exc_loc_or_ret,
)
from coconut.compiler.scoping import (
    Renamer,
    Scope,
    WhereRenamer,
    CaseRenamer,
    ClassBodyRenamer,
    LazyListCapturer,
    type_comment_regex,
    where_target_prefix,
    case_names_start,
    case_names_end,
    names_always_used,
    names_in_target,
    separate_case_names,
)
from coconut.compiler.expression_lines import (
    SourceStatement,
    get_indent_width,
)
from coconut.compiler.exhaustiveness import (
    exhaustiveness_tree,
    case_def_exhaustiveness_tree,
    pattern_coverage,
    is_any,
    Unanalyzable,
    narrowable_subject,
    implied_checks,
    handled_checks,
    adds_to_checks,
    usable_checks,
    implied_cond,
    excluded_cond,
    MatchNarrowing,
)
from coconut.compiler.header import (
    minify_header,
    getheader,
    get_future_imports,
)

# end: IMPORTS
# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


# the name a custom operator is replaced with before parsing (with the backticks around it, if any), as in
#  '`_coconut_op_U2295`' for '\u2295', with the hex code points of its characters as group 2
custom_op_name_re = lazy_regex(r"(?<!\w)(`)?" + custom_op_var + r"((?:_U[0-9a-f]+)+)(?(1)`)(?!\w)")


# (the parameters of a pattern-matching function that isn't in a class; see Compiler.match_func_first_arg)
match_args_paramdef = "*{match_to_args_var}, **{match_to_kwargs_var}".format(
    match_to_args_var=match_to_args_var,
    match_to_kwargs_var=match_to_kwargs_var,
)
typed_match_args_paramdef = "*{match_to_args_var}: _coconut.typing.Any, **{match_to_kwargs_var}: _coconut.typing.Any".format(
    match_to_args_var=match_to_args_var,
    match_to_kwargs_var=match_to_kwargs_var,
)
# (the parameters of one that is)
match_func_paramdef = match_first_arg_var + "=_coconut_sentinel, " + match_args_paramdef
typed_match_func_paramdef = match_first_arg_var + ": _coconut.typing.Any = _coconut_sentinel, " + typed_match_args_paramdef
# (the parameters of a pattern-matching method that takes its class first, whose first parameter
#  is left unannotated so that type checkers see it as the class; see Compiler.match_func_first_arg)
cls_match_func_paramdef = match_cls_arg_var + "=_coconut_sentinel, " + match_args_paramdef
typed_cls_match_func_paramdef = match_cls_arg_var + "=_coconut_sentinel, " + typed_match_args_paramdef


comment_marker_regex = lazy_regex(r"#(\d+)" + re.escape(unwrapper))
type_ignore_comment_regex = lazy_regex(r"^\s*type:\s*ignore(\[[^\]]*\])?\s*(#.*)?$")
# (matches at the start of a comment that type checkers would read as a type comment)
type_comment_start_regex = lazy_regex(r"#(\s*)type:")
# (matches in comments that tell other tools something about the whole statement that they're on, e.g. pylint: disable=...)
statement_comment_regex = lazy_regex(
    r"\b(?:noqa|nosec|nosemgrep)\b|\b(?:type|pyright|mypy|pyre|pytype|ty|pylint|ruff|flake8|isort|fmt|yapf|pragma)\s*:|\bpyre-",
    re.IGNORECASE,
)
# the '...' default of a parameter in compiled parameters, as in a case def's type(...) signatures (see Compiler.case_def_type_default)
ellipsis_default_regex = lazy_regex(r"=\.\.\.(?=\s*[,)])")
# (finds everything that might be a name, including in strings, so it can find too many but never too few)
name_regex = lazy_regex(r"[^\W\d]\w*", re.U)
# where names starting with reserved_prefix, like the temporary variables (see get_temp_var), might be: from reserved_prefix
#  to the end of the name it's in, wherever it is, since a temporary variable can also be the start of a longer name (as in
#  '__coconut_none_coalesce_0__') or come right after an escape in a string of code (as in '\n_coconut_match_temp_0 = 1')
reserved_name_regex = lazy_regex(reserved_prefix + r"\w*", re.U)
# whitespace and comments (which are markers in the source being parsed) at the start or end of an argument
arg_padding_start_regex = lazy_regex(r"(?:\s|#\d+" + unwrapper + r")*")
arg_padding_end_regex = lazy_regex(r"(?:\s|#\d+" + unwrapper + r")*\Z")
# a '|' operator (rather than part of a pipe like '|>' or '<|', a composition pipe like '..|>', or '||')
bitor_op_regex = lazy_regex(r"(?<![<|.])\|(?![|>?*])")
# a call of a name (for finding calls that are piped into)
pipe_into_call_start_regex = lazy_regex(r"([^\W\d]\w*)[ \t]*\(", re.U)
# the end of a forward pipe (|>, |*>, |?>, ..., or a unicode one like ↦), or the start of a backward pipe (<|, ..., or ↤)
forward_pipe_end_regex = lazy_regex("(?:\\|\\??\\*{0,2}>|\u21a6)\\Z")
backward_pipe_start_regex = lazy_regex("<\\*{0,2}\\??\\||\u21a4")
# the end or start of a function composition operator (.., ..>, <.., ..*>, <*?.., ..., or a unicode one like ∘ or ∘>)
compose_op_end_regex = lazy_regex("(?:(?<!\\.)\\.\\.(?:\\??\\*{0,2}>)?|<\\*{0,2}\\??\\.\\.|\u2218(?:\\??\\*{0,2}>)?|<\\*{0,2}\\??\u2218)\\Z")
compose_op_start_regex = lazy_regex("\\.\\.(?!\\.)|<\\*{0,2}\\??(?:\\.\\.|\u2218)|\u2218")


def loop_part(item, manager):
    """Manage a part of a loop with the given manager (see Compiler.loop_manage) both while it's parsed, for the handlers in
    it that run then (greedy ones, such as those for the names of classes and of final variables), and whenever it's
    evaluated, for the rest, without evaluating it as soon as it's parsed, which would run its handlers even when the parse
    goes unused (as for the target of a for loop that turns out to be a match for loop's pattern)."""
    return manage(manage_evaluation(item, manager), manager, include_in_packrat_context=False, greedy=False)


def reserved_name_parts(found):
    """Get the parts of a match of reserved_name_regex that could be a name: those that end where it ends or where an
    underscore comes next, longest first."""
    end = len(found)
    while end > 0:
        yield found[:end]
        end = found.rfind("_", 0, end)


def set_to_iterable(tokens):
    """Converts set literal tokens to an iterable of their items.

    Uses lists rather than tuples, since type checkers infer the types of a tuple's
    items as literals (e.g. multiset((1, 2)) is a multiset[Literal[1, 2]] for Pyright)."""
    internal_assert(len(tokens) == 1, "invalid set maker tokens", tokens)
    if "comp" in tokens:
        return "(" + tokens[0] + ")"
    elif "list" in tokens or "test" in tokens:
        return "[" + tokens[0] + "]"
    elif "testlist_star_expr" in tokens:
        # (set_star_expr_handle already makes these iterables)
        return tokens[0]
    else:
        raise CoconutInternalException("invalid set maker item", tokens[0])


def strip_raw_and_b(string):
    """Strip r and b prefixes from a string token, returning (raw, has_b, string)."""
    raw = False
    has_b = False
    while string:
        if string[0] in "rR":
            raw = True
        elif string[0] in "bB":
            has_b = True
        else:
            break
        string = string[1:]
    return raw, has_b, string


def get_imported_names(imports):
    """Returns all the names imported by imports = [[imp1], [imp2, as], ...] and whether there is a star import."""
    saw_names = []
    saw_star = False
    for imp in imports:
        imp_name = imp[-1].split(".", 1)[0]
        if imp_name == "*":
            saw_star = True
        else:
            saw_names.append(imp_name)
    return saw_names, saw_star


def special_starred_import_handle(imp_all=False):
    """Handles the [from *] import * Coconut Easter egg."""
    out = handle_indentation(
        """
try:
    _coconut_norm_file = _coconut.os.path.normpath(_coconut.os.path.realpath(__file__))
    _coconut_norm_dir = _coconut.os.path.normpath(_coconut.os.path.realpath(_coconut.os.path.dirname(__file__)))
except _coconut.NameError:
    _coconut_norm_file = _coconut_norm_dir = ""
_coconut_seen_imports = _coconut.set()
for _coconut_base_path in _coconut_sys.path:
    for _coconut_dirpath, _coconut_dirnames, _coconut_filenames in _coconut.os.walk(_coconut_base_path):
        _coconut_paths_to_imp = []
        for _coconut_fname in _coconut_filenames:
            if _coconut.os.path.splitext(_coconut_fname)[-1] == ".py":
                _coconut_fpath = _coconut.os.path.normpath(_coconut.os.path.realpath(_coconut.os.path.join(_coconut_dirpath, _coconut_fname)))
                if _coconut_fpath != _coconut_norm_file:
                    _coconut_paths_to_imp.append(_coconut_fpath)
        for _coconut_dname in _coconut_dirnames:
            _coconut_dpath = _coconut.os.path.normpath(_coconut.os.path.realpath(_coconut.os.path.join(_coconut_dirpath, _coconut_dname)))
            if "__init__.py" in _coconut.os.listdir(_coconut_dpath) and _coconut_dpath != _coconut_norm_dir:
                _coconut_paths_to_imp.append(_coconut_dpath)
        for _coconut_imp_path in _coconut_paths_to_imp:
            _coconut_imp_name = _coconut.os.path.splitext(_coconut.os.path.basename(_coconut_imp_path))[0]
            if _coconut_imp_name in _coconut_seen_imports:
                continue
            _coconut_seen_imports.add(_coconut_imp_name)
            _coconut.print("Importing {}...".format(_coconut_imp_name), end="", flush=True)
            try:
                __import__(_coconut_imp_name)
            except:
                _coconut.print(" Failed.")
            else:
                _coconut.print(" Imported.")
        _coconut_dirnames[:] = []
        """,
    )
    if imp_all:
        out += "\n" + handle_indentation(
            """
for _coconut_m in _coconut.tuple(_coconut_sys.modules.values()):
    _coconut_d = _coconut.getattr(_coconut_m, "__dict__", None)
    if _coconut_d is not None:
        for _coconut_k, _coconut_v in _coconut_d.items():
            if not _coconut_k.startswith("_"):
                _coconut.locals()[_coconut_k] = _coconut_v
            """,
        )
    else:
        out += "\n" + handle_indentation(
            """
for _coconut_n, _coconut_m in _coconut.tuple(_coconut_sys.modules.items()):
    _coconut.locals()[_coconut_n] = _coconut_m
            """,
        )
    return out


def reconstitute_paramdef(pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg):
    """Convert the results of split_args_list back into a parameter defintion string."""
    args_list = []
    if pos_only_args:
        for arg in pos_only_args:
            if has_default(arg):
                name, default = arg
                args_list.append(name + "=" + default)
            else:
                args_list.append(arg)
        args_list.append("/")
    args_list += req_args
    for name, default in default_args:
        args_list.append(name + "=" + default)
    if star_arg is not None:
        args_list.append("*" + star_arg)
    elif kwd_only_args:
        args_list.append("*")
    for name, default in kwd_only_args:
        if default is None:
            args_list.append(name)
        else:
            args_list.append(name + "=" + default)
    if dubstar_arg is not None:
        args_list.append("**" + dubstar_arg)
    return ", ".join(args_list)


def unparen_match_tokens(tokens):
    """Get the pattern inside any parentheses around the given pattern-matching tokens."""
    while "paren" in tokens:
        tokens = tokens[0]
    return tokens


def has_top_level_char(code, chars):
    """Determine if any of the given characters are in code outside of any brackets."""
    level = 0
    for c in code:
        level += paren_change(c)
        if level == 0 and c in chars:
            return True
    return False


def count_bitor_operands(node):
    """Count the operands of the '|' operators in the given AST, however they're grouped (as in A | (B | C))."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return count_bitor_operands(node.left) + count_bitor_operands(node.right)
    return 1


def split_bitor_operands(snip):
    """Split the given preprocessed code into the operands of its top-level '|' operators, as in 'A | B | None', including
    those of parenthesized unions in it, ignoring parentheses around all of it and any whitespace or comments around each
    operand."""
    snip = arg_padding_end_regex.sub("", arg_padding_start_regex.sub("", snip, count=1))
    # (remove parentheses around all of it, as in '(A | B)')
    while snip.startswith("("):
        depth = 0
        close = None
        for i, c in enumerate(snip):
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
                if depth == 0:
                    close = i
                    break
        if close != len(snip) - 1:
            break
        snip = arg_padding_end_regex.sub("", arg_padding_start_regex.sub("", snip[1:-1], count=1))
    # (strings and comments are placeholders, so the brackets can just be counted)
    operands = []
    depth = 0
    start = 0
    for i, c in enumerate(snip):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and bitor_op_regex.match(snip, i):
            operands.append(snip[start:i])
            start = i + 1
    operands.append(snip[start:])
    # (including those of parenthesized unions in it, as in 'A | (B | C)')
    all_operands = []
    for operand in operands:
        operand = arg_padding_end_regex.sub("", arg_padding_start_regex.sub("", operand, count=1))
        inner_operands = split_bitor_operands(operand) if operand.startswith("(") else [operand]
        if len(inner_operands) > 1:
            all_operands.extend(inner_operands)
        else:
            all_operands.append(operand)
    return all_operands


def assignable_namedexpr(item):
    """Make the given compiled testlist_star_namedexpr (e.g. a match subject) safe to assign to a variable."""
    # (unparenthesized walruses like match x := y, are allowed in match subjects but not on the right side of an assignment)
    return "(" + item + ")" if ":=" in item else item


def split_star_expr_tokens(tokens, is_dict=False):
    """Split testlist_star_expr or dict_literal tokens."""
    groups = [[]]
    has_star = False
    has_comma = False
    for tok_grp in tokens:
        if tok_grp == ",":
            has_comma = True
        elif len(tok_grp) == 1:
            internal_assert(not is_dict, "found non-star non-pair item in dict literal", tok_grp)
            groups[-1].append(tok_grp[0])
        elif len(tok_grp) == 2:
            internal_assert(not tok_grp[0].lstrip("*"), "invalid star expr item signifier", tok_grp[0])
            has_star = True
            groups.append(tok_grp[1])
            groups.append([])
        elif len(tok_grp) == 3:
            internal_assert(is_dict, "found dict key-value pair in non-dict tokens", tok_grp)
            k, c, v = tok_grp
            internal_assert(c == ":", "invalid colon in dict literal item", c)
            groups[-1].append((k, v))
        else:
            raise CoconutInternalException("invalid testlist_star_expr tokens", tokens)
    if not groups[-1]:
        groups.pop()
    return groups, has_star, has_comma


def join_dict_group(group, as_tuples=False):
    """Join group from split_star_expr_tokens$(is_dict=True)."""
    items = []
    for k, v in group:
        if as_tuples:
            items.append("(" + k + ", " + v + ")")
        else:
            items.append(k + ": " + v)
    if as_tuples:
        return tuple_str_of(items, add_parens=False)
    else:
        return ", ".join(items)


def call_decorators(decorators, func_name):
    """Convert decorators into function calls on func_name."""
    out = func_name
    for decorator in reversed(decorators.splitlines()):
        internal_assert(decorator.startswith("@"), "invalid decorator", decorator)
        base_decorator = rem_comment(decorator[1:])
        out = "(" + base_decorator + ")(" + out + ")"
    return out


def dedent_d_string(text, loc, placeholder=None):
    """Apply PEP 822 dedentation to string contents.
    The text must start with a newline (the required newline after opening quotes).
    If placeholder is given, it is treated as non-whitespace for indentation calculation
    but preserved in the output."""

    if not text.startswith("\n"):
        raise CoconutDeferredSyntaxError("d-string contents must start with a newline after opening quotes", loc)
    text = text[1:]  # remove leading newline (not included in result)

    lines = text.split("\n")

    # determine common indentation
    # blank lines are ignored except the last line (closing quotes line)
    indent = None
    for i, line in enumerate(lines):
        is_last = i == len(lines) - 1
        # X is an arbitrary non-whitespace character
        check_line = line.replace(placeholder, "X") if placeholder else line
        if not is_last and check_line.strip() == "":
            continue
        stripped = check_line.lstrip()
        line_indent = check_line[:len(check_line) - len(stripped)]
        if indent is None:
            indent = line_indent
        else:
            common = ""
            for a, b in zip(indent, line_indent):
                if a == b:
                    common += a
                else:
                    break
            indent = common

    if indent is None:
        indent = ""

    # apply dedentation
    result_lines = []
    for i, line in enumerate(lines):
        is_last = i == len(lines) - 1
        check_line = line.replace(placeholder, "X") if placeholder else line
        if check_line.strip() == "" and not is_last:
            result_lines.append("")
        elif line.startswith(indent):
            result_lines.append(line[len(indent):])
        elif indent.startswith(check_line) and check_line.strip() == "":
            result_lines.append("")
        else:
            raise CoconutDeferredSyntaxError("inconsistent indentation in d-string", loc)

    return "\n".join(result_lines)


def get_source_path_from(codepath, destpath):
    """Get the path to the Coconut source codepath from the directory of the compiled file destpath, with / as the separator
    (or None if either isn't given or there isn't one, e.g. when they're on different drives on Windows)."""
    if codepath is None or destpath is None:
        return None
    try:
        source_path = os.path.relpath(os.path.abspath(codepath), os.path.dirname(os.path.abspath(destpath)))
    except ValueError:
        return None
    return source_path.replace(os.sep, "/")


def get_cache_path(codepath):
    """Get the cache filename to use for the given codepath."""
    code_dir, code_fname = os.path.split(codepath)

    cache_dir = os.path.join(code_dir, coconut_cache_dir)
    ensure_dir(cache_dir, logger=logger)

    pickle_fname = code_fname + ".pkl"
    return os.path.join(cache_dir, pickle_fname)


class CompilerMethodCaller(object):
    """Create a function that will call the given compiler method."""
    # don't set anything up here since it'll be overwritten by update_wrapper

    def __init__(self, method_name, trim_arity, kwargs):
        update_wrapper(self, getattr(Compiler, method_name))
        self.trim_arity = False
        self._method_name = method_name
        self._trim_arity = trim_arity
        self._kwargs = kwargs
        if kwargs:
            self.__name__ = py_str(self.__name__ + "$(" + ", ".join(str(k) + "=" + repr(v) for k, v in kwargs.items()) + ")")

    def __reduce__(self):
        return (self.__class__, (self._method_name, self._trim_arity, self._kwargs))

    def __call__(self, original, loc, tokens_or_item):
        """Performance sensitive."""
        method = getattr(Compiler.current_compiler, self._method_name)
        if self._kwargs:
            if self._trim_arity:
                return _trim_arity(partial(method, **self._kwargs))(original, loc, tokens_or_item)
            else:
                return method(original, loc, tokens_or_item, **self._kwargs)
        else:
            if self._trim_arity:
                method = _trim_arity(method)
            return method(original, loc, tokens_or_item)


# end: UTILITIES
# -----------------------------------------------------------------------------------------------------------------------
# COMPILER:
# -----------------------------------------------------------------------------------------------------------------------


class Compiler(Grammar, CompilerSettings):
    """The Coconut compiler."""
    lock = Lock()
    current_compiler = None
    # (the warning about populating the parsing cache is shown once per process, rather than for every file compiled,
    #  and this is on the class since each --jobs job gets its own copy of the compiler)
    shown_populating_cache_warning = False
    # the text that the incremental cache items loaded from the current file's cache file are for
    cache_file_original = None

    preprocs = [
        lambda self: self.prepare,
        lambda self: self.str_proc,
        lambda self: self.passthrough_proc,
        lambda self: self.operator_proc,
        lambda self: self.name_chars_proc,
        lambda self: self.ind_proc,
    ]

    reformatprocs = [
        # deferred_code_proc must come first
        lambda self: self.deferred_code_proc,
        lambda self: partial(self.base_passthrough_repl, wrap_char=early_passthrough_wrapper),
        lambda self: self.reind_proc,
        lambda self: self.endline_repl,
        lambda self: partial(self.base_passthrough_repl, wrap_char="\\"),
        lambda self: self.str_repl,
        # name_chars_repl must come after str_repl, since names can also be in the strings that the compiler makes
        lambda self: self.name_chars_repl,
    ]
    postprocs = reformatprocs + [
        lambda self: self.renumber_temp_vars_proc,
        lambda self: self.python_check_proc,
        lambda self: self.header_proc,
        lambda self: self.polish,
    ]

    def __init__(self, *args, **kwargs):
        """Create a new compiler with the given parsing parameters."""
        self.setup(*args, **kwargs)
        self.reset()

    def copy(self, snapshot=False):
        """Create a blank copy of the compiler, or a non-blank copy if snapshot=True."""
        if snapshot:
            old_reduce, self.__reduce__ = self.__reduce__, create_method(object.__reduce__, self, self.__class__)
            try:
                return copy(self)
            finally:
                self.__reduce__ = old_reduce
        else:
            return copy(self)

    temp_var_counts = None
    operators = None
    # while compiling input for the interpreter, the names that its earlier input defined (see check_undefined_name)
    interpreter_names = None
    # what the interpreter's earlier input defined (see remember_module_names)
    earlier_names = None

    def get_empty_scope(self, inner=False):
        """Get an empty scope for the parsing_context."""
        parent = self.current_parsing_context("scope")
        if parent is not None and parent["all_vars"] is None:
            inner = True
        return {
            "final_vars": {},
            "pure_vars": {},
            # (the locations in pure_vars of the names of functions and classes, and of type aliases, which a later def can
            #  add to, as with 'addpattern def', but not replace)
            "pure_def_locs": set(),
            # (and the locations in final_vars of those names, which, as in --pure mode, a later def can add to)
            "final_def_locs": set(),
            "all_vars": None if inner else set(),
            "parent": parent,
            "callbacks": [],
        }

    def reset(self, keep_state=False, filename=None):
        """Reset references.

        IMPORTANT: When adding anything here, consider whether it should also be added to inner_environment.
        """
        self.filename = filename
        self.header_source_path = None
        self.compiling_whole_file = False
        self.parsing_xonsh = False
        # the locations of the lines that check_expr_stmt has found that look like they were meant to go on with the ones before them
        self.continued_line_locs = set()
        self.outer_ln = None
        # which expression of which f-string is being compiled, if any (since locations in it are relative to its start)
        self.f_str_expr_key = None
        self.err_lines_cache = None
        self.indchar = None
        self.comments = defaultdict(dictset)
        # the lines of each statement that spans several, by the number of its first one: [(line number, preprocessed line), ...]
        self.continued_lines = {}
        self.wrapped_type_ignore = None
        # every reference added, in order, and each reference by its identifier (see add_ref)
        self.refs = []
        self.refs_by_index = {}
        # how many references came before each one identified by what it refers to (see add_ref)
        self.ref_ordinals = {}
        # the compiled expressions of the f-strings that are compiled to f-strings, by the reference to their string (see unhide_code)
        self.f_str_exprs = {}
        # and, for Renamer, the parts of their strings around those expressions, the compiled expressions that are passed
        #  through and statements in strings, by the reference to them, and the references to the annotations in strings
        #  (and to the strings in any other annotations)
        self.f_str_parts = {}
        self.passthrough_exprs = {}
        self.exec_str_code = {}
        self.annotation_strs = set()
        self.strs_in_annotations = set()
        # the f-string in the source that each string that one is compiled to came from, by the references to both
        self.string_origins = {}
        # the expressions (after pre-processing) of the f-strings in the source that were compiled to something that has their
        #  expressions in it (see f_string_handle)
        self.inline_f_str_exprs = {}
        self.skips = []
        self.docstring = ""
        # what name_chars_proc replaced characters with, and what each of those replaced
        self.name_char_subs = {}
        self.replaced_name_chars = {}
        # need to keep temp_var_counts in interpreter to avoid overwriting typevars
        if self.temp_var_counts is None or not keep_state:
            self.temp_var_counts = defaultdict(int)
        # what temp_var_counts started at, and the base name of each temporary variable made since (see
        #  renumber_temp_vars_proc)
        self.temp_var_start_counts = dict(self.temp_var_counts)
        self.temp_var_bases = {}
        # the names starting with reserved_prefix that the code being compiled has in it (e.g. in its strings), which
        #  temporary variables are never given
        self.source_reserved_names = frozenset()
        # but always overwrite temp_vars_by_key since they store locs that will be invalidated
        self.temp_vars_by_key = {}
        # {the name of each function that when_expr_setnames_known is for: the names of the lambdas and comprehensions around it}
        self.enclosing_setnames = defaultdict(set)
        # {the name of each function made by match_comp_for_handle: (a function that gets the code that defines it to return the
        #  given code, the function from match_func_definer for it, the names that it returns, the ones that might not be bound,
        #  what the for clause that gets the items it matches starts with)}
        self.match_comp_funcs = {}
        # {the name of each function that match_func_definer is for: its definition, without that of any function that builds it}
        self.match_func_code = {}
        # {the name of each builder made by handle_expr_scope_closure: the name of the function that it builds}
        self.lambda_builder_names = {}
        # the names of the variables made by class_store
        self.class_store_vars = set()
        # the names that assignment expressions anywhere in the file assign to
        self.namedexpr_targets = set()
        # ("stmt_assigned" holds the locs of all assignments other than of the parameters of lambdas and the variables of
        #  comprehensions (which are also recorded in parses that don't get used), "module_assigned" the ones at module level,
        #  "imported_not_as_module" the locs of imports other than ones like 'import a' and 'import a.b', which bind a to the
        #  module a, "set_to_module" the locs of the a in those, and "reexported" the locs of imports like
        #  'from a import b as b' that mark b as explicitly re-exported (PEP 484), and of imports in class bodies, which make
        #  class attributes)
        #  (with (the location of the f-string, the location in its expression) in f_str_expr_assigned)
        self.name_info = defaultdict(lambda: {"imported": set(), "imported_not_as_module": set(), "set_to_module": set(), "reexported": set(), "referenced": set(), "assigned": set(), "expr_assigned": set(), "stmt_assigned": set(), "module_assigned": set(), "f_str_expr_assigned": set(), "handled": set()})
        # pipes into (or compositions of) calls of built-ins like xs |> map(f), to warn about if the built-in isn't shadowed,
        #  as (name, call, loc, composed)
        self.pipe_into_calls = []
        self.lazy_from_import_locs = {}
        # what each name that's imported is imported as (e.g. 'typing.Optional' for 'from typing import Optional', or
        #  'typing' for 'import typing'), and the locations of the subscripted names in type annotations, as in
        #  'Optional[int]', to check for the forms of typing that Coconut has its own type syntax for (with --strict)
        self.import_targets = defaultdict(set)
        self.annotation_subscript_locs = set()
        # names of all the fields of the data types defined so far, by data type name, with a * before a starred one (or None if
        #  we don't know them), which pattern-matching uses to tell type checkers how the data types will be matched
        self.data_type_fields = {}
        # names of the data types defined so far with a starred field, whose data patterns type checkers can't follow
        self.starred_data_type_names = set()
        # names of the classes defined so far (including data types and the base classes of unions) whose instances are known
        #  not to have a __dict__, to warn about data types that use functools.cached_property, which needs one
        self.no_dict_class_names = {"object", "_coconut.union_base", "_coconut.union_variant", "_coconut.typing.Generic"}
        # numbers of fields of the data types defined so far that are plain tuples of them (or None for the base classes that
        #  they can have), for read_known_data_fields
        self.plain_data_types = dict.fromkeys(("object", "_coconut.union_base", "_coconut.union_variant", "_coconut.typing.Generic"))
        # names of the required fields of the data types defined so far, which pattern-matching uses
        #  to warn about data patterns that can never match
        self.data_type_required_fields = {}
        # locations of addpattern defs by function name, so that the functions they redefine can be marked as such
        self.addpattern_def_locs = defaultdict(set)
        # locations of the names of definitions reported for redefining a name that --pure mode or 'final' keeps from
        #  being reassigned, which don't need check_redefined_func's warning too
        self.redefinition_err_locs = set()
        self.star_import = False
        # the locations of the star imports that could replace built-ins, the names of the star importable modules (see
        #  star_importable_modules) that there are star imports from, and the names in global statements and in passthroughs,
        #  for known_import_targets
        self.shadowing_star_import_locs = set()
        self.known_star_imports = set()
        self.global_names = set()
        self.passthrough_names = set()
        # whether globals() is used in a way that could define names (as in 'globals().update(...)')
        self.globals_modified = False
        # the names that are defined as classes so far, for known_import_targets (or None in the interpreter, where later
        #  input can redefine them)
        self.class_names = None if keep_state else set()
        # whether everything has been parsed, so that every name that the code defines is known
        self.done_parsing = False
        # need to keep earlier_names in interpreter, since later input uses what earlier input defined
        if self.earlier_names is None or not keep_state:
            self.earlier_names = {"assigned": set(), "import_targets": defaultdict(set), "unknown": False}
        # whether from __future__ import annotations has to be added to the header
        self.future_annotations = False
        # whether the code explicitly does from __future__ import annotations (which turns off lazy annotations)
        self.explicit_future_annotations = False
        # whether the code has \(...) or \\ passthroughs, whose code doesn't have to be Python (e.g. Cython)
        self.user_passthrough = False
        self.kept_lines = []
        self.num_lines = 0
        self.original_lines = ()
        self.disable_name_check = False
        if self.operators is None or not keep_state:
            self.operators = []
            self.operator_repl_table = []
        self.add_code_before = {}
        self.add_code_before_regexes = {}
        self.add_code_before_replacements = {}
        self.add_code_before_ignore_names = {}
        # (names whose replacements refer to other names in add_code_before whose code has already been added)
        self.add_code_before_already_added = set()
        # (whether each name in add_code_before is made only of word characters; see could_add_code_before_in)
        self.add_code_before_is_word = {}
        self.add_code_before_nonword_names = []
        self.remaining_original = None
        self.shown_warnings = set()
        self.stmt_warnings = None
        self.collected_name_warnings = None
        self.deferred_errs = {}
        if not keep_state:
            self.computation_graph_caches = defaultdict(staledict)
        self.parsing_context = defaultdict(list)

    @contextmanager
    def inner_environment(self, ln=None, f_str_expr_key=None):
        """Set up compiler to evaluate inner expressions.

        If f_str_expr_key is given, which has to be different for each one in the code they're in, they're the
        expressions of f-strings, which can use whatever is around the f-string."""
        if ln is None:
            ln = self.outer_ln
        outer_ln, self.outer_ln = self.outer_ln, ln
        line_numbers, self.line_numbers = self.line_numbers, False
        keep_lines, self.keep_lines = self.keep_lines, False
        comments, self.comments = self.comments, defaultdict(dictset)
        continued_lines, self.continued_lines = self.continued_lines, {}
        wrapped_type_ignore, self.wrapped_type_ignore = self.wrapped_type_ignore, None
        skips, self.skips = self.skips, []
        docstring, self.docstring = self.docstring, ""
        kept_lines, self.kept_lines = self.kept_lines, []
        num_lines, self.num_lines = self.num_lines, 0
        remaining_original, self.remaining_original = self.remaining_original, None
        shown_warnings, stmt_warnings = self.shown_warnings, self.stmt_warnings
        # (warnings in f-strings are the same as any others in the statement that the f-string is in)
        if f_str_expr_key is None:
            self.shown_warnings = set()
            self.stmt_warnings = None
        collected_name_warnings, self.collected_name_warnings = self.collected_name_warnings, None
        deferred_errs, self.deferred_errs = self.deferred_errs, {}
        annotation_subscript_locs, self.annotation_subscript_locs = self.annotation_subscript_locs, set()
        outer_scope = self.current_parsing_context("scope")
        parsing_context = self.parsing_context
        old_f_str_expr_key = self.f_str_expr_key
        if f_str_expr_key is None:
            self.parsing_context = defaultdict(list)
            # (assignment expressions in f-strings also assign to the variables of where statements and of the scopes they're in)
            self.parsing_context["where"] = parsing_context["where"]
            inner_scope = self.get_empty_scope(inner=True)
        else:
            self.f_str_expr_key = (f_str_expr_key, old_f_str_expr_key)
            inner_scope = self.get_empty_scope()
        inner_scope["outside_f_str"] = outer_scope
        try:
            with self.add_to_parsing_context({
                "scope": inner_scope,
            }):
                with ComputationNode.using_overrides():
                    yield
        finally:
            self.outer_ln = outer_ln
            self.line_numbers = line_numbers
            self.keep_lines = keep_lines
            self.comments = comments
            self.continued_lines = continued_lines
            self.wrapped_type_ignore = wrapped_type_ignore
            self.skips = skips
            self.docstring = docstring
            self.kept_lines = kept_lines
            self.num_lines = num_lines
            self.remaining_original = remaining_original
            self.shown_warnings = shown_warnings
            self.stmt_warnings = stmt_warnings
            self.collected_name_warnings = collected_name_warnings
            self.deferred_errs = deferred_errs
            self.annotation_subscript_locs = annotation_subscript_locs
            self.parsing_context = parsing_context
            self.f_str_expr_key = old_f_str_expr_key

    @contextmanager
    def disable_checks(self):
        """Run the block without checking names or strict errors."""
        disable_name_check, self.disable_name_check = self.disable_name_check, True
        strict, self.strict = self.strict, False
        try:
            yield
        finally:
            self.disable_name_check = disable_name_check
            self.strict = strict

    def post_transform(self, grammar, text):
        """Version of transform for post-processing."""
        with self.complain_on_err():
            with self.disable_checks():
                return transform(grammar, text)
        return None

    def get_temp_var(self, base_name="temp", loc=None):
        """Get a unique temporary variable name."""
        if isinstance(base_name, tuple):
            base_name = "_".join(base_name)
        if loc is None:
            key = None
        else:
            key = (base_name, loc, self.f_str_expr_key)
        if key is not None:
            got_name = self.temp_vars_by_key.get(key)
            if got_name is not None:
                return got_name
        # (make_lambda has to be able to tell which functions are those of statement lambdas)
        if self.minify and base_name != "lambda":
            base_name = ""
        var_name = None
        while var_name is None or var_name in self.source_reserved_names:
            var_name = reserved_prefix + "_" + base_name + "_" + str(self.temp_var_counts[base_name])
            self.temp_var_counts[base_name] += 1
        self.temp_var_bases[var_name] = base_name
        if key is not None:
            self.temp_vars_by_key[key] = var_name
        return var_name

    def source_ln(self, original, loc):
        """Get the line of the source that loc is on, which, in brackets that span lines, can be after the one that its
        statement starts on (which is what self.adjust(lineno(loc, original)) is)."""
        original, loc = outer_text(original, loc)
        ln = self.adjust(lineno(loc, original))
        continued_lines = self.continued_lines.get(ln, ())
        line_ind = original.count(non_syntactic_newline, original.rfind("\n", 0, loc) + 1, loc)
        return continued_lines[line_ind][0] if line_ind < len(continued_lines) else ln

    def loc_in_context(self, loc):
        """Get a key for loc (for get_temp_var) that's different in each of the packrat contexts that what's parsed there
        can be parsed in (e.g. inside of different lambdas and comprehensions; see Wrap.parse_wrapped).

        That's for code that's made once for what's at loc and kept outside of what parsing it returns (e.g. in
        add_code_before), which, when what's made depends on that context (e.g. the variables of the lambdas and
        comprehensions it's in), has to be made separately for each one, since what's parsed at loc in one context, such
        as in a failed attempt at parsing a comprehension around it as something else, isn't necessarily what's
        compiled, and which attempts there are depends on what the cache had in it."""
        return (loc, getattr(ParserElement, "packrat_context", None))

    @classmethod
    def method(cls, method_name, is_action=None, **kwargs):
        """Get a function that always dispatches to getattr(current_compiler, method_name)$(**kwargs)."""
        cls_method = getattr(cls, method_name)
        if is_action is None:
            is_action = not method_name.endswith("_manage")
        method = CompilerMethodCaller(
            method_name=method_name,
            trim_arity=should_trim_arity(cls_method) if is_action else False,
            kwargs=kwargs,
        )
        internal_assert(
            not method.trim_arity
            and hasattr(cls_method, "ignore_arguments") is hasattr(method, "ignore_arguments")
            and hasattr(cls_method, "ignore_no_tokens") is hasattr(method, "ignore_no_tokens")
            and hasattr(cls_method, "ignore_one_token") is hasattr(method, "ignore_one_token"),
            "failed to properly wrap method",
            method_name,
        )
        return method

    @classmethod
    def method_of(cls, method_name, is_action, kwargs):
        """Version of Compiler.method for use in pickling."""
        return cls.method(method_name, is_action, **kwargs)

    @classmethod
    def bind(cls):
        """Binds reference objects to the proper parse actions."""
        # handle parsing_context for class definitions
        cls.classdef <<= handle_and_manage(
            cls.classdef_ref,
            cls.method("classdef_handle"),
            cls.method("class_manage"),
            include_in_packrat_context=False,
        )
        cls.datadef <<= handle_and_manage(
            cls.datadef_ref,
            cls.method("datadef_handle"),
            cls.method("class_manage"),
            include_in_packrat_context=False,
        )
        cls.match_datadef <<= handle_and_manage(
            cls.match_datadef_ref,
            cls.method("match_datadef_handle"),
            cls.method("class_manage"),
            include_in_packrat_context=False,
        )
        cls.case_datadef <<= handle_and_manage(
            cls.case_datadef_ref,
            cls.method("case_datadef_handle"),
            cls.method("class_manage"),
            include_in_packrat_context=False,
        )
        cls.case_data_variant <<= manage(
            cls.case_data_variant_ref,
            cls.method("union_variant_manage"),
            include_in_packrat_context=False,
        )
        cls.union_stmt <<= handle_and_manage(
            cls.union_ref,
            cls.method("union_stmt_handle"),
            cls.method("class_manage"),
            include_in_packrat_context=False,
        )
        cls.nested_union <<= manage(
            cls.union_ref,
            cls.method("union_variant_manage"),
            include_in_packrat_context=False,
        )
        cls.union_data_variant <<= manage(
            cls.union_data_variant_ref,
            cls.method("union_variant_manage"),
            include_in_packrat_context=False,
        )
        cls.union_match_data_variant <<= handle_and_manage(
            cls.union_match_data_variant_ref,
            cls.method("union_match_data_variant_handle"),
            cls.method("union_variant_manage"),
            include_in_packrat_context=False,
        )
        cls.union_class_variant <<= handle_and_manage(
            cls.union_class_variant_ref,
            cls.method("union_class_variant_handle"),
            cls.method("union_variant_manage"),
            include_in_packrat_context=False,
        )

        # handle parsing_context for function definitions
        # (checking first that a statement lambda could start here, since they're tried wherever a test could start)
        cls.stmt_lambdef <<= FollowedBy(cls.stmt_lambdef_start) + handle_and_manage(
            cls.stmt_lambdef_ref,
            cls.method("stmt_lambdef_handle"),
            cls.method("func_manage", is_stmt_lambda=True),
            include_in_packrat_context=False,
        )
        cls.decoratable_normal_funcdef_stmt <<= handle_and_manage(
            cls.decoratable_normal_funcdef_stmt_ref,
            cls.method("decoratable_funcdef_stmt_handle"),
            cls.method("func_manage"),
            include_in_packrat_context=False,
        )
        cls.decoratable_async_funcdef_stmt <<= handle_and_manage(
            cls.decoratable_async_funcdef_stmt_ref,
            cls.method("decoratable_funcdef_stmt_handle", is_async=True),
            cls.method("func_manage", is_async=True),
            # yield from compiles differently in async functions
            include_in_packrat_context=True,
        )

        # handle parsing_context for the parts of loops that run on every iteration
        cls.while_loop_cond <<= loop_part(cls.namedexpr_test, cls.method("loop_manage", kind="while", part="cond"))
        cls.while_loop_body <<= loop_part(cls.nocolon_suite, cls.method("loop_manage", kind="while", part="body"))
        cls.for_loop_target <<= loop_part(cls.assignlist, cls.method("loop_manage", kind="for", part="target"))
        cls.for_loop_match_target <<= loop_part(cls.many_match, cls.method("loop_manage", kind="for", part="target"))
        cls.for_loop_body <<= loop_part(cls.nocolon_suite, cls.method("loop_manage", kind="for", part="body"))

        # handle parsing_context for type aliases
        cls.type_alias_stmt <<= handle_and_manage(
            cls.type_alias_stmt_ref,
            cls.method("type_alias_stmt_handle"),
            cls.method("scope_manage"),
            include_in_packrat_context=False,
        )

        # handle parsing_context for where statements
        cls.where_stmt <<= handle_and_manage(
            cls.where_stmt_ref,
            cls.method("where_stmt_handle"),
            cls.method("where_stmt_manage"),
            include_in_packrat_context=False,
        )
        cls.implicit_return_where <<= handle_and_manage(
            cls.implicit_return_where_ref,
            cls.method("where_stmt_handle"),
            cls.method("where_stmt_manage"),
            include_in_packrat_context=False,
        )
        cls.block_where_stmt <<= handle_and_manage(
            cls.block_where_stmt_ref,
            cls.method("block_where_stmt_handle"),
            cls.method("where_stmt_manage"),
            include_in_packrat_context=False,
        )
        cls.match_expr_where <<= handle_and_manage(
            cls.match_expr_where_ref,
            cls.method("match_expr_where_handle"),
            cls.method("match_expr_where_manage"),
            include_in_packrat_context=False,
        )

        # the warnings for a statement are only shown once it's been evaluated without errors
        cls.stmt <<= final(cls.stmt_ref, manager=cls.method("stmt_warnings_manage"))

        # the start of a statement that can't be parsed is only handled for its syntax errors
        cls.unparsed_stmt_start <<= manage(
            cls.unparsed_stmt_start_ref,
            cls.method("unparsed_stmt_start_manage"),
            include_in_packrat_context=False,
        )
        cls.unparsed_implicit_return_start <<= manage(
            cls.unparsed_implicit_return_start_ref,
            cls.method("unparsed_stmt_start_manage"),
            include_in_packrat_context=False,
        )

        # handle parsing_context for expr_setnames
        #  (we need include_in_packrat_context here because some parses will be in an expr_setname context and some won't,
        #  and packrat_nesting_group because what's inside can depend on all of the expr_setname contexts it's in, e.g. a
        #  statement lambda, which closes over the variables of all the lambdas and comprehensions around it)
        cls.expr_lambdef <<= FollowedBy(cls.expr_lambdef_start) + manage(
            cls.expr_lambdef_ref,
            cls.method("has_expr_setname_manage", is_lambda=True),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.lambdef_no_cond <<= FollowedBy(cls.expr_lambdef_start) + manage(
            cls.lambdef_no_cond_ref,
            cls.method("has_expr_setname_manage", is_lambda=True),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.match_comp_expr <<= handle_and_manage(
            cls.match_comp_expr_ref,
            cls.method("normal_comp_expr_handle"),
            cls.method("has_expr_setname_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.normal_comp_expr <<= handle_and_manage(
            cls.normal_comp_expr_ref,
            cls.method("normal_comp_expr_handle"),
            cls.method("has_expr_setname_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.normal_dict_comp <<= handle_and_manage(
            cls.normal_dict_comp_ref,
            cls.method("normal_dict_comp_handle"),
            cls.method("has_expr_setname_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.match_dict_comp <<= handle_and_manage(
            cls.match_dict_comp_ref,
            cls.method("normal_dict_comp_handle"),
            cls.method("has_expr_setname_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.unpack_dict_comp <<= handle_and_manage(
            cls.unpack_dict_comp_ref,
            cls.method("unpack_dict_comp_handle"),
            cls.method("has_expr_setname_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.unpack_comp_expr <<= handle_and_manage(
            cls.unpack_comp_expr_ref,
            cls.method("unpack_comp_expr_handle"),
            cls.method("has_expr_setname_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )

        cls.except_guard_header <<= handle_and_manage(
            cls.except_guard_header_ref,
            cls.method("except_guard_header_handle"),
            cls.method("except_guard_manage"),
            include_in_packrat_context=True,
            packrat_nesting_group="expr_setnames",
        )
        cls.except_guard_types <<= manage(
            cls.except_guard_types_ref,
            cls.method("comp_it_item_manage"),
            include_in_packrat_context=True,
        )
        cls.except_guard_setname <<= manage(
            cls.except_guard_setname_ref,
            cls.method("except_guard_setname_manage"),
            include_in_packrat_context=True,
        )

        # handle parsing_context for where assignment expressions can't go
        #  (so that None-aware operators know when they can't use them)
        cls.comp_it_item <<= manage(
            cls.comp_it_item_ref,
            cls.method("comp_it_item_manage"),
            include_in_packrat_context=True,
        )
        lambda_param_default = manage(
            cls.lambda_param_default_ref,
            cls.method("lambda_param_default_manage"),
            include_in_packrat_context=True,
        )
        # (likewise for what functions they can't use the variables of, and for whether they're in a class body)
        param_default = manage(
            cls.param_default_ref,
            cls.method("param_default_manage"),
            include_in_packrat_context=True,
        )
        cls.unpack_comp_item <<= manage(
            cls.unpack_comp_item_ref,
            cls.method("unpack_comp_item_manage"),
            include_in_packrat_context=True,
        )

        # greedy handlers (we need to know about them even if suppressed and/or they use the parsing_context)
        cls.comment <<= attach(cls.comment_tokens, cls.method("comment_handle"), greedy=True)
        cls.type_param <<= attach(cls.type_param_ref, cls.method("type_param_handle"), greedy=True)
        cls.where_item <<= attach(cls.where_item_ref, cls.method("where_item_handle"), greedy=True)
        cls.implicit_return_where_item <<= attach(cls.implicit_return_where_item_ref, cls.method("where_item_handle"), greedy=True)
        cls.block_where_item <<= attach(cls.block_where_item_ref, cls.method("where_item_handle"), greedy=True)

        # name handlers
        cls.refname <<= attach(cls.name_ref, cls.method("name_handle"))
        cls.nonfinal_setname <<= attach(
            cls.name_ref,
            cls.method("name_handle", assign=True),
        )
        cls.nonfinal_module_setname <<= attach(
            cls.name_ref,
            cls.method("name_handle", assign=True, is_module=True),
        )
        cls.final_setname <<= attach(
            cls.final_setname_ref,
            cls.method("name_handle", assign=True, is_final=True),
            greedy=True,
        )
        cls.nonfinal_outer_setname <<= attach(
            cls.name_ref,
            cls.method("name_handle", assign=True, outer_setname=True),
        )
        cls.final_outer_setname <<= attach(
            cls.final_setname_ref,
            cls.method("name_handle", assign=True, outer_setname=True, is_final=True),
            greedy=True,
        )
        cls.nonfinal_classname <<= attach(
            cls.name_ref,
            cls.method("name_handle", assign=True, outer_setname=True, classname=True),
            greedy=True,
        )
        cls.final_classname <<= attach(
            cls.final_setname_ref,
            cls.method("name_handle", assign=True, outer_setname=True, classname=True, is_final=True),
            greedy=True,
        )
        cls.expr_setname <<= attach(
            cls.name_ref,
            cls.method("name_handle", assign=True, expr_setname=True),
            greedy=True,
        )

        # abnormally named handlers
        cls.moduledoc_item <<= attach(cls.moduledoc, cls.method("set_moduledoc"))
        cls.endline <<= attach(cls.endline_ref, cls.method("endline_handle"))
        cls.normal_pipe_expr <<= attach(cls.normal_pipe_expr_tokens, cls.method("pipe_expr_handle"))
        cls.comp_pipe_item <<= attach(cls.comp_pipe_item_ref, cls.method("comp_pipe_item_handle"))
        cls.compose_expr <<= attach(cls.compose_expr_ref, cls.method("compose_handle"), ignore_one_token=True)
        cls.chain_expr <<= attach(cls.chain_expr_ref, cls.method("chain_handle"), ignore_one_token=True)
        cls.none_coalesce_expr <<= attach(cls.none_coalesce_expr_ref, cls.method("none_coalesce_handle"))
        # (these just join their tokens, after checking them for unparenthesized ?? operands)
        cls.comparison <<= attach(cls.comparison_ref, cls.method("comparison_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.and_expr <<= attach(cls.and_expr_ref, cls.method("binary_op_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.xor_expr <<= attach(cls.xor_expr_ref, cls.method("binary_op_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.bar_expr <<= attach(cls.bar_expr_ref, cls.method("binary_op_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.not_test <<= attach(cls.not_test_ref, cls.method("none_coalesce_neighbors_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.test_item <<= attach(cls.test_item_ref, cls.method("none_coalesce_neighbors_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.return_typedef <<= attach(cls.return_typedef_ref, cls.method("signature_typedef_handle"))
        cls.power_in_impl_call <<= attach(cls.power, cls.method("power_in_impl_call_check"))
        cls.partial_op_item <<= attach(cls.partial_op_item_tokens, cls.method("partial_op_item_handle"))

        # handle all atom + trailers constructs with item_handle
        cls.trailer_atom <<= attach(cls.trailer_atom_ref, cls.method("item_handle"))
        cls.no_partial_trailer_atom <<= attach(cls.no_partial_trailer_atom_ref, cls.method("item_handle"))
        cls.simple_assign <<= attach(cls.simple_assign_ref, cls.method("simple_assign_handle"))
        cls.expr_simple_assign <<= attach(cls.expr_simple_assign_ref, cls.method("simple_assign_handle"))
        cls.unsafe_simple_assign <<= attach(cls.unsafe_simple_assign_ref, cls.method("simple_assign_handle"))
        cls.param_default <<= attach(param_default, cls.method("param_default_handle"))
        cls.lambda_param_default <<= attach(lambda_param_default, cls.method("param_default_handle"))
        cls.basic_stmt <<= attach(cls.basic_stmt_ref, cls.method("basic_stmt_handle"))

        # handle all star assignments with star_assign_item_check
        cls.star_assign_item <<= attach(cls.star_assign_item_ref, cls.method("star_assign_item_check"))
        cls.expr_star_assign_item <<= attach(cls.expr_star_assign_item_ref, cls.method("star_assign_item_check"))

        # handle all string atoms with string_atom_handle
        cls.implicit_partial_chain <<= attach(cls.implicit_partial_chain_tokens, cls.method("implicit_partial_handle"))
        cls.update_section_arg <<= attach(cls.update_section_tokens, cls.method("update_section_arg_handle"))
        cls.methodcaller_call_args <<= attach(cls.methodcaller_call_args_ref, cls.method("methodcaller_call_args_handle"))
        cls.string_atom <<= attach(cls.string_atom_ref, cls.method("string_atom_handle"))
        cls.custom_op_name_str <<= attach(cls.custom_op_name_str_ref, cls.method("custom_op_name_str_handle"))
        cls.f_string_atom <<= attach(cls.f_string_atom_ref, cls.method("string_atom_handle"))

        # handle all keyword funcdefs with keyword_funcdef_handle
        cls.keyword_funcdef <<= attach(cls.keyword_funcdef_ref, cls.method("keyword_funcdef_handle"))
        cls.async_keyword_funcdef <<= attach(cls.async_keyword_funcdef_ref, cls.method("keyword_funcdef_handle"))

        # standard handlers of the form name <<= attach(name_tokens, method("name_handle")) (implies name_tokens is reused)
        cls.function_call <<= attach(cls.function_call_tokens, cls.method("function_call_handle"))
        cls.testlist_star_namedexpr <<= attach(cls.testlist_star_namedexpr_tokens, cls.method("testlist_star_expr_handle"))
        cls.ellipsis <<= attach(cls.ellipsis_tokens, cls.method("ellipsis_handle"))
        cls.f_string <<= attach(cls.f_string_tokens, cls.method("f_string_handle"))
        cls.t_string <<= attach(cls.t_string_tokens, cls.method("t_string_handle"))
        cls.d_string <<= attach(cls.d_string_ref, cls.method("d_string_handle"))
        cls.db_string <<= attach(cls.db_string_ref, cls.method("d_string_handle"))
        cls.df_string <<= attach(cls.df_string_ref, cls.method("d_f_string_handle"))
        cls.dt_string <<= attach(cls.dt_string_ref, cls.method("d_f_string_handle", is_t=True))
        cls.unsafe_anything_stmt <<= attach(cls.unsafe_anything_stmt_ref, cls.method("xonsh_passthrough_handle"))
        cls.unsafe_xonsh_command <<= attach(cls.unsafe_xonsh_command_ref, cls.method("xonsh_passthrough_handle"))
        cls.funcname_typeparams <<= attach(cls.funcname_typeparams_tokens, cls.method("funcname_typeparams_handle"))
        cls.op_funcname_typeparams <<= attach(cls.op_funcname_typeparams_tokens, cls.method("funcname_typeparams_handle"))

        # standard handlers of the form name <<= attach(name_ref, method("name_handle"))
        cls.term <<= attach(cls.term_ref, cls.method("term_handle"))
        cls.factor <<= attach(cls.factor_ref, cls.method("unary_and_power_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.power <<= attach(cls.power_ref, cls.method("unary_and_power_handle"), ignore_no_tokens=True, ignore_one_token=True)
        cls.set_literal <<= attach(cls.set_literal_ref, cls.method("set_literal_handle"))
        cls.lazy_list <<= attach(cls.lazy_list_ref, cls.method("lazy_list_handle"))
        cls.lazy_comp <<= attach(cls.lazy_comp_ref, cls.method("lazy_comp_handle"))
        cls.set_letter_literal <<= attach(cls.set_letter_literal_ref, cls.method("set_letter_literal_handle"))
        cls.dict_letter_literal <<= attach(cls.dict_letter_literal_ref, cls.method("dict_letter_literal_handle"))
        cls.import_stmt <<= attach(cls.import_stmt_ref, cls.method("import_handle"))
        cls.complex_raise_stmt <<= attach(cls.complex_raise_stmt_ref, cls.method("complex_raise_stmt_handle"))
        cls.augassign_stmt <<= attach(cls.augassign_stmt_ref, cls.method("augassign_stmt_handle"))
        cls.kwd_augassign <<= attach(cls.kwd_augassign_ref, cls.method("kwd_augassign_handle"))
        cls.destructuring_stmt <<= attach(cls.destructuring_stmt_ref, cls.method("destructuring_stmt_handle"))
        cls.full_match <<= attach(cls.full_match_ref, cls.method("full_match_handle"))
        cls.name_match_funcdef <<= attach(cls.name_match_funcdef_ref, cls.method("name_match_funcdef_handle"))
        # (both parameters of an infix pattern-matching function are matched together, as one whole pattern)
        cls.op_match_funcdef <<= whole_pattern(attach(cls.op_match_funcdef_ref, cls.method("op_match_funcdef_handle")))
        cls.python_op_funcdef <<= attach(cls.python_op_funcdef_ref, cls.method("python_op_funcdef_handle"))
        cls.python_op_match_funcdef <<= whole_pattern(attach(cls.python_op_match_funcdef_ref, cls.method("python_op_match_funcdef_handle")))
        cls.python_op_name_funcdef <<= attach(cls.python_op_name_funcdef_ref, cls.method("python_op_name_funcdef_handle"))
        cls.python_op_name_match_funcdef <<= attach(cls.python_op_name_match_funcdef_ref, cls.method("python_op_name_match_funcdef_handle"))
        # (greedy, since nothing that goes on from there is a function definition)
        cls.undefinable_op_funcdef <<= attach(cls.undefinable_op_funcdef_ref, cls.method("undefinable_op_funcdef_handle"), greedy=True)
        cls.undefinable_op_case_funcdef <<= attach(cls.undefinable_op_case_funcdef_ref, cls.method("undefinable_op_funcdef_handle"), greedy=True)
        cls.def_match_funcdef <<= attach(cls.def_match_funcdef_ref, cls.method("join_match_funcdef_handle"))
        cls.equals_match_funcdef <<= attach(cls.equals_match_funcdef_ref, cls.method("join_match_funcdef_handle"))
        cls.base_case_funcdef <<= attach(cls.base_case_funcdef_ref, cls.method("base_case_funcdef_handle"))
        cls.case_funcdef_case <<= manage(
            attach(cls.case_funcdef_case_ref, cls.method("case_funcdef_case_handle")),
            cls.method("case_funcdef_clause_manage"),
            include_in_packrat_context=False,
        )
        cls.case_funcdef_type <<= manage(
            cls.case_funcdef_type_ref,
            cls.method("case_funcdef_clause_manage", is_type=True),
            include_in_packrat_context=False,
        )
        cls.yield_from <<= attach(cls.yield_from_ref, cls.method("yield_from_handle"))
        cls.yield_from_stmt <<= attach(cls.yield_from_stmt_ref, cls.method("yield_from_handle", is_stmt=True))
        cls.typedef <<= attach(cls.typedef_ref, cls.method("signature_typedef_handle"))
        # handle parsing_context for type annotations (used to avoid lazy import reference resolution in them)
        cls.typedef_test <<= manage(
            cls.typedef_test_ref,
            cls.method("typedef_manage"),
            include_in_packrat_context=True,
        )
        cls.typedef_default <<= attach(cls.typedef_default_ref, cls.method("signature_typedef_handle"))
        cls.unsafe_typedef_default <<= attach(cls.unsafe_typedef_default_ref, cls.method("unsafe_typedef_handle"))
        cls.typed_assign_stmt <<= attach(cls.typed_assign_stmt_ref, cls.method("typed_assign_stmt_handle"))
        cls.with_stmt <<= attach(cls.with_stmt_ref, cls.method("with_stmt_handle"))
        cls.await_expr <<= attach(cls.await_expr_ref, cls.method("await_expr_handle"))
        cls.cases_stmt <<= attach(cls.cases_stmt_ref, cls.method("cases_stmt_handle"))
        cls.assign_match_expr_stmt <<= attach(cls.assign_match_expr_stmt_ref, cls.method("assign_match_expr_stmt_handle"))
        cls.typed_assign_match_expr_stmt <<= attach(cls.typed_assign_match_expr_stmt_ref, cls.method("typed_assign_match_expr_stmt_handle"))
        cls.return_match_expr <<= attach(cls.return_match_expr_ref, cls.method("return_match_expr_handle"))
        # (every kind of statement that can have decorators tries to parse them in its own parsing contexts)
        cls.decorators <<= handle_and_manage(
            cls.decorators_ref,
            cls.method("decorators_handle"),
            cls.method("decorators_manage"),
            include_in_packrat_context=False,
        )
        cls.unsafe_typedef_callable <<= attach(cls.unsafe_typedef_callable_ref, cls.method("unsafe_typedef_callable_handle"))
        cls.unsafe_typedef_or_expr <<= attach(cls.unsafe_typedef_or_expr_ref, cls.method("unsafe_typedef_or_expr_handle"))
        cls.testlist_star_expr <<= attach(cls.testlist_star_expr_ref, cls.method("testlist_star_expr_handle"))
        cls.list_expr <<= attach(cls.list_expr_ref, cls.method("list_expr_handle"))
        cls.set_star_expr <<= attach(cls.set_star_expr_ref, cls.method("set_star_expr_handle"))
        cls.dict_literal <<= attach(cls.dict_literal_ref, cls.method("dict_literal_handle"))
        cls.new_testlist_star_expr <<= attach(cls.new_testlist_star_expr_ref, cls.method("new_testlist_star_expr_handle"))
        cls.anon_namedtuple <<= attach(cls.anon_namedtuple_ref, cls.method("anon_namedtuple_handle"))
        cls.base_match_for_stmt <<= attach(cls.base_match_for_stmt_ref, cls.method("base_match_for_stmt_handle"))
        cls.async_with_for_stmt <<= attach(cls.async_with_for_stmt_ref, cls.method("async_with_for_stmt_handle"))
        cls.unsafe_typedef_tuple <<= attach(cls.unsafe_typedef_tuple_ref, cls.method("unsafe_typedef_tuple_handle"))
        cls.unpack_typedef <<= attach(cls.unpack_typedef_ref, cls.method("unpack_typedef_handle"))
        cls.star_unpack_typedef <<= attach(cls.star_unpack_typedef_ref, cls.method("star_unpack_typedef_handle"))
        cls.star_subscript <<= attach(cls.star_subscript_ref, cls.method("star_unpack_typedef_handle"))
        cls.varargs_typedef <<= attach(cls.varargs_typedef_ref, cls.method("typedef_handle"))
        cls.kwargs_typedef <<= attach(cls.kwargs_typedef_ref, cls.method("typedef_handle"))
        cls.impl_call <<= attach(cls.impl_call_ref, cls.method("impl_call_handle"))
        cls.protocol_intersect_expr <<= attach(cls.protocol_intersect_expr_ref, cls.method("protocol_intersect_expr_handle"))

        # these handlers just do strict/target checking
        cls.u_string <<= attach(cls.u_string_ref, cls.method("u_string_check"))
        cls.global_stmt <<= attach(cls.global_stmt_ref, cls.method("global_check"))
        cls.nonlocal_stmt <<= attach(cls.nonlocal_stmt_ref, cls.method("nonlocal_check"))
        cls.keyword_lambdef <<= attach(cls.keyword_lambdef_ref, cls.method("lambdef_check"))
        cls.star_sep_arg <<= attach(cls.star_sep_arg_ref, cls.method("star_sep_check"))
        cls.star_sep_setarg <<= attach(cls.star_sep_setarg_ref, cls.method("star_sep_check"))
        cls.slash_sep_arg <<= attach(cls.slash_sep_arg_ref, cls.method("slash_sep_check"))
        cls.slash_sep_setarg <<= attach(cls.slash_sep_setarg_ref, cls.method("slash_sep_check"))
        cls.endline_semicolon <<= attach(cls.endline_semicolon_ref, cls.method("endline_semicolon_check"))
        cls.async_stmt <<= attach(cls.async_stmt_ref, cls.method("async_stmt_check"))
        cls.async_comp_for <<= attach(cls.async_comp_for_ref, cls.method("async_comp_check"))
        cls.match_comp_for <<= attach(cls.match_comp_for_ref, cls.method("match_comp_for_handle"))
        cls.matches_test <<= attach(cls.matches_test_ref, cls.method("matches_test_handle"))
        cls.simple_assert_stmt <<= attach(cls.simple_assert_stmt_ref, cls.method("simple_assert_stmt_handle"))
        cls.namedexpr <<= attach(cls.namedexpr_ref, cls.method("namedexpr_check"))
        cls.new_namedexpr <<= attach(cls.new_namedexpr_ref, cls.method("new_namedexpr_check"))
        cls.match_dotted_name_const <<= attach(cls.match_dotted_name_const_ref, cls.method("match_dotted_name_const_handle"))
        cls.except_types <<= attach(cls.except_types_ref, cls.method("except_types_handle"))
        cls.except_guard_clause <<= attach(cls.except_guard_clause_ref, cls.method("except_guard_clause_handle"))
        cls.except_star_clause <<= attach(cls.except_star_clause_ref, cls.method("except_star_clause_check"))
        cls.finally_clause <<= attach(cls.finally_clause_ref, cls.method("finally_clause_check"))
        cls.subscript_star <<= cls.subscript_star_ref
        cls.subscriptlist <<= attach(cls.subscriptlist_ref, cls.method("subscriptlist_handle"))
        # (not greedy, so that it only warns if the pattern is actually used, rather than, say, in 'match = 1')
        cls.match_check_equals <<= attach(cls.match_check_equals_ref, cls.method("match_check_equals_check"))

    def copy_skips(self):
        """Copy the line skips."""
        return self.skips[:]

    def set_skips(self, skips):
        """Set the line skips."""
        skips.sort()
        internal_assert(lambda: len(set(skips)) == len(skips), "duplicate line skip(s) in skips", skips)
        self.skips = skips

    def adjust(self, ln, skips=None):
        """Converts a parsing line number into an original line number (skips has to be sorted without duplicates)."""
        if skips is None:
            skips = self.skips
        # find how many skips come before the ln-th line that isn't skipped with a binary search, since skips[i] - i is
        #  one more than how many lines before skips[i] aren't skipped
        low, high = 0, len(skips)
        while low < high:
            mid = (low + high) // 2
            if skips[mid] - mid <= ln:
                low = mid + 1
            else:
                high = mid
        return ln + low

    def reformat_post_deferred_code_proc(self, snip, **kwargs):
        """Do post-processing that comes after deferred_code_proc."""
        return self.apply_procs(self.reformatprocs[1:], snip, reformatting=True, log=False, **kwargs)

    def unmangle_custom_ops(self, code):
        """Replace the names of declared custom operators in code (to show it) with the operators themselves, as in
        '`_coconut_op_U2295`' (what the custom operator '\u2295' is replaced with before parsing) with '\u2295'."""
        if custom_op_var not in code:
            return code

        def unmangle(match):
            if custom_op_var + match.group(2) not in self.operators:
                return match.group()
            return "".join(chr(int(code_point, 16)) for code_point in match.group(2).split("_U")[1:])
        return custom_op_name_re.sub(unmangle, code)

    def as_written(self, text):
        """Turn names, strings, and code passthroughs from the preprocessed source in text (to show it) back into how they
        were written."""
        if unwrapper in text:
            text = self.hidden_code_regex.sub(self.ref_as_written, text)
        return self.restore_name_chars(self.unmangle_custom_ops(text))

    def ref_as_written(self, marker):
        """Get the string or code passthrough that the given match of hidden_code_regex refers to as it was written."""
        wrap_char, index = marker.groups()
        try:
            if wrap_char == strwrapper:
                text, strchar = self.get_str_ref(index)
                return strchar + text + strchar
            ref = self.get_ref("passthrough", index)
        except CoconutInternalException:
            return marker.group()
        return self.show_passthrough(ref, is_line=wrap_char == "\\\\")

    def show_passthrough(self, ref, is_line):
        """Show the code passthrough with the given reference data as it was written."""
        text = ref[0] if isinstance(ref, tuple) else ref
        if is_line:
            return "\\\\" + (ref[2] if isinstance(ref, tuple) else "") + text
        return "\\(" + text + ")"

    def compiled_as_written(self, code):
        """Get the given piece of compiled code to show it in a message, or '...' if it isn't what was written."""
        code = self.unmangle_custom_ops(code)
        return "..." if reserved_prefix in code else code

    def reformat(self, snip, ignore_errors, for_display=False, **kwargs):
        """Post process a preprocessed snippet. Set for_display to reformat it to be shown, as in an error message, rather
        than compiled."""
        if for_display:
            return self.unmangle_custom_ops(self.reformat(snip, ignore_errors, show_passthroughs=True, **kwargs))
        with noop_ctx() if ignore_errors else self.complain_on_err():
            try:
                return self.apply_procs(
                    self.reformatprocs,
                    snip,
                    reformatting=True,
                    log=False,
                    ignore_errors=ignore_errors,
                    **kwargs  # no comma for py2
                )
            except Exception:
                if not ignore_errors:
                    raise
                # (source code being shown, as in an error message, can have what look like the markers for deferred
                #  code in it, as in a line that starts with 'def:', so show it without processing those)
                logger.log_exc()
                return self.reformat_post_deferred_code_proc(snip, **kwargs)
        return snip

    # the start of a reference to a string, comment, or passthrough that's cut off right before its end
    partial_ref_regex = lazy_compile_regex("(" + re.escape(strwrapper) + "|" + re.escape(early_passthrough_wrapper) + r"|#|\\\\?)([0-9]+)\Z")

    def with_ordinal_ref_index(self, snip):
        """Give the reference that the end of snip cuts off before its end (where a location can be, e.g. that of an
        error at the end of a comment) the identifier it would have if references were numbered in order, as they were
        before they were identified by what they refer to (see add_ref), so that the location in what reformatting
        snip shows, which includes the identifier, stays the same."""
        partial_ref = self.partial_ref_regex.search(snip)
        if partial_ref is not None:
            ordinal = self.ref_ordinals.get(partial_ref.group(2))
            if ordinal is not None:
                return snip[:partial_ref.start(2)] + ordinal
        return snip

    def reformat_locs(self, snip, loc, endpt=None, endpt_after_text=False, **kwargs):
        """Reformats a snippet and adjusts the locations in it.

        Set endpt_after_text when endpt comes right after the text it ends (rather than pointing at a character)."""
        internal_assert("ignore_errors" not in kwargs, "cannot pass ignore_errors to reformat_locs")
        kwargs["ignore_errors"] = True

        if kwargs.get("for_display"):
            # (a location at the name of a custom operator, inside the backticks around it, which showing the code
            #  replaces along with the name, points at its start or end instead)
            if snip.startswith(custom_op_var, loc) and snip[:loc].endswith("`"):
                loc -= 1
            if endpt is not None and snip[endpt:endpt + 1] == "`" and re.search(r"`" + custom_op_var + r"(?:_U[0-9a-f]+)+\Z", snip[:endpt]):
                endpt += 1

        new_snip = self.reformat(snip, **kwargs)
        new_loc = len(self.reformat(self.with_ordinal_ref_index(snip[:loc]), **kwargs))
        if loc < len(snip) and snip[loc] not in default_whitespace_chars + "".join(indchars):
            # (reformatting can drop the whitespace at the end of snip[:loc], such as the indentation before loc, so skip it)
            while new_loc < len(new_snip) and new_snip[new_loc].isspace():
                new_loc += 1
        else:
            new_loc = move_loc_to_non_whitespace(new_snip, new_loc)
        if endpt is None:
            return new_snip, new_loc

        new_endpt = len(self.reformat(self.with_ordinal_ref_index(snip[:endpt]), **kwargs))
        if not endpt_after_text:
            new_endpt = move_endpt_to_non_whitespace(new_snip, new_endpt)
        new_endpt = clip(new_endpt, min=new_loc)

        return new_snip, new_loc, new_endpt

    def reformat_without_adding_code_before(self, code, **kwargs):
        """Reformats without adding code before and instead returns what would have been added."""
        got_code_to_add_before = {}
        reformatted_code = self.reformat(code, put_code_to_add_before_in=got_code_to_add_before, **kwargs)
        return reformatted_code, tuple(got_code_to_add_before.keys()), got_code_to_add_before.values()

    def extract_deferred_code(self, code):
        """Extract the code to be added before in code."""
        got_code_to_add_before = {}
        procd_out = self.deferred_code_proc(code, put_code_to_add_before_in=got_code_to_add_before)
        added_names = tuple(got_code_to_add_before.keys())
        add_code_before = "\n".join(got_code_to_add_before.values())
        return procd_out, added_names, add_code_before

    def literal_eval(self, code, python_warnings=None):
        """Version of ast.literal_eval that reformats first."""
        return literal_eval(self.reformat(code, ignore_errors=False), python_warnings)

    def eval_now(self, code):
        """Reformat and evaluate a code snippet and return code for the result."""
        try:
            python_warnings = []
            result = self.literal_eval(code, python_warnings)
            # (code that Python warns about, e.g. a string with an invalid escape sequence, is left as is,
            #  so that Python warns about it where the compiled code is compiled)
            if python_warnings:
                return code
            if result is None or isinstance(result, (bool, int, float, complex)):
                return ascii(result)
            elif isinstance(result, bytes):
                return self.wrap_str_of(result, expect_bytes=True)
            elif isinstance(result, str):
                return self.wrap_str_of(result)
            else:
                raise CoconutInternalException("failed to eval_now", code, extra="got: " + repr(result))
        except CoconutInternalException as err:
            complain(err)
            return code

    def strict_err(self, *args, **kwargs):
        """Raise a CoconutStyleError if in strict mode."""
        internal_assert("extra" not in kwargs, "cannot pass extra=... to strict_err")
        if self.strict:
            raise self.make_err(CoconutStyleError, *args, **kwargs)

    def strict_warn(self, *args, **kwargs):
        internal_assert("extra" not in kwargs, "cannot pass extra=... to strict_warn")
        if self.strict:
            self.syntax_warning(*args, extra="remove --strict to dismiss", **kwargs)

    def syntax_warning(self, message, original, loc, **kwargs):
        """Show a CoconutSyntaxWarning. Usage:
            self.syntax_warning(message, original, loc)
        """
        # (see name_handle)
        if self.collected_name_warnings is not None:
            self.collected_name_warnings.append((message, loc, kwargs))
            return
        # (the locations in the expressions of f-strings are relative to their starts)
        key = (message, loc, outer_text(original, loc)[1])
        if key not in self.shown_warnings:
            dont_reuse_failures_over(original, loc)
            warning = self.make_err(CoconutSyntaxWarning, message, original, loc, **kwargs)
            if self.stmt_warnings is None:
                logger.warn_err(warning)
            else:
                self.stmt_warnings.append(warning)
            self.shown_warnings.add(key)

    def get_comment_at(self, original, loc):
        """Get the comment on the line at the given location."""
        original, loc = outer_text(original, loc)
        ln = self.adjust(lineno(loc, original))
        comment_markers = self.comments[ln]
        if not comment_markers:
            # the comment may not have been parsed yet (e.g. when checking code inside a lambda), so look for it
            #  directly in the line (including after any brackets that loc is in, which is where comments in them are)
            line_end = original.find("\n", loc)
            comment_markers = self.comment_marker_regex.findall(original[original.rfind("\n", 0, loc) + 1:len(original) if line_end == -1 else line_end])
        return self.reformat(" ".join(comment_markers), ignore_errors=True)

    def has_noqa_comment(self, original, loc):
        """Check if the given location has a NOQA comment."""
        return self.noqa_regex.search(self.get_comment_at(original, loc))

    def has_type_ignore_comment(self, original, loc):
        """Check if the given location has a type: ignore comment."""
        return self.type_ignore_regex.search(self.get_comment_at(original, loc))

    def strict_err_or_warn(self, msg, original, loc, noqa_able=False, **kwargs):
        """Raises an error if in strict mode, otherwise raises a warning.

        Set noqa_able=True when the error is non-greedy and comments have been
        parsed, allowing NOQA suppression. Use noqa_able=False (default) when
        errors are greedy and comments haven't been recorded yet.
        """
        raise_err_func = kwargs.pop("raise_err_func", None)
        pure_err = kwargs.pop("pure_err", False)
        internal_assert("extra" not in kwargs, "cannot pass extra=... to strict_err_or_warn")
        if noqa_able:
            if self.has_noqa_comment(original, loc):
                return None
            msg += " (add '# NOQA' to suppress)"
        if self.strict:
            kwargs["extra"] = (
                ("remove --pure to dismiss; " if pure_err else "")
                + "remove --strict to downgrade to a warning"
            )
            if raise_err_func is None:
                raise self.make_err(CoconutStyleError, msg, original, loc, **kwargs)
            else:
                return raise_err_func(CoconutStyleError, msg, original, loc, **kwargs)
        else:
            self.syntax_warning(msg, original, loc, **kwargs)

    def pure_error(self, msg, original, loc, **kwargs):
        """If in pure mode, warn, or in strict mode get an error for the handler to return (None means carry on).

        The error has to be returned rather than raised (see deferred_error) since handlers also run for code
        with a syntax error after it in the same statement, such as the item of a where statement, or a statement
        lambda, which have to be handled before the rest of the statement is parsed: an error that got raised
        there would be reported instead of the syntax error."""
        if self.pure:
            kwargs.setdefault("raise_err_func", self.deferred_error)
            return self.strict_err_or_warn(msg, original, loc, pure_err=True, **kwargs)

    def pure_warn(self, msg, original, loc, noqa_able=False, **kwargs):
        """If in pure mode, warn, even in strict mode, since this is for the checks that can only guess at whether
        the code is impure (such as from the name of a method), which shouldn't be errors."""
        internal_assert("extra" not in kwargs, "cannot pass extra=... to pure_warn")
        if self.pure:
            if noqa_able:
                if self.has_noqa_comment(original, loc):
                    return
                msg += " (add '# NOQA' to suppress)"
            self.syntax_warning(msg, original, loc, extra="remove --pure to dismiss", **kwargs)

    @contextmanager
    def complain_on_err(self):
        """Complain about any parsing-related errors raised inside."""
        try:
            yield
        except ParseBaseException as err:
            # don't reformat, since we might have gotten here because reformat failed
            complain(self.make_parse_err(err, include_ln=False, reformat=False, endpoint=True))
        except CoconutException as err:
            complain(err)

    def remove_strs(self, inputstring, inner_environment=True, **kwargs):
        """Remove strings/comments from the given input if possible."""
        try:
            with (self.inner_environment() if inner_environment else noop_ctx()):
                return self.str_proc(inputstring, check_markers=False, **kwargs)
        except CoconutSyntaxError:
            logger.log_exc()
        return None

    def get_matcher(self, original, loc, check_var, name_list=None):
        """Get a Matcher object."""
        return Matcher(self, original, loc, check_var, name_list=name_list)

    # the kinds of references that preprocessing replaces code with, whose identifiers depend only on what they refer to
    content_addressed_reftypes = ("str", "f_str", "comment", "passthrough")
    # whether pre is running
    preprocessing = False

    def add_ref(self, reftype, data):
        """Add a reference and return the identifier.

        The strings, comments, and passthroughs that preprocessing replaces are identified by a checksum of what they
        are, rather than by how many references came before them, so that adding or removing one (as most edits to
        a file eventually do) doesn't change the preprocessed text from there to the end, which is what incremental
        parsing (as in the language server, or with the parsing cache) can't reuse its cache for (so that, with
        sequential identifiers, it would reparse the rest of the file)."""
        ref = (reftype, data)
        self.refs.append(ref)
        refs_by_index = self.refs_by_index
        if self.preprocessing and reftype in self.content_addressed_reftypes:
            ref_repr = repr(ref)
            if not isinstance(ref_repr, bytes):
                ref_repr = ref_repr.encode("utf-8")
            index_num = checksum(ref_repr)
            # (a reference that would get the same identifier as one before it, such as an equal one, gets the next
            #  one that's free)
            while str(index_num) in refs_by_index:
                index_num += 1
            index = str(index_num)
            self.ref_ordinals[index] = str(len(self.refs) - 1)
        else:
            index_num = len(self.refs) - 1
            while str(index_num) in refs_by_index:
                index_num += 1
            index = str(index_num)
        refs_by_index[index] = ref
        return index

    def get_ref(self, reftype, index):
        """Retrieve a reference."""
        try:
            got_reftype, data = self.refs_by_index[str(int(index))]
        except (KeyError, ValueError):
            raise CoconutInternalException(
                "no reference at invalid index",
                index,
                extra="number of references: {num_refs}; wanted reftype: {reftype}".format(num_refs=len(self.refs), reftype=reftype),
            )
        if reftype is None:
            return got_reftype, data
        else:
            # (the message is only built if the check fails, since this runs for every reference
            #  and repr of the data, which can include the whole source and function scopes, is slow)
            internal_assert(
                got_reftype == reftype,
                lambda: "wanted {reftype} reference; got {got_reftype} reference".format(reftype=reftype, got_reftype=got_reftype),
                extra=lambda: "index: {index}; data: {data!r}".format(index=index, data=data),
            )
            return data

    def get_str_ref(self, index):
        """Get the (text, quotes) of a reference to a string, or to an f-string that hasn't been compiled, as when reformatting
        or in code that is passed through to Python."""
        reftype, data = self.get_ref(None, index)
        if reftype == "str":
            return data
        elif reftype == "f_str":
            strchar, string_parts, exprs = data
            text = interleaved_join(string_parts, exprs)
            return text, strchar
        else:
            raise CoconutInternalException("unknown str ref type", reftype)

    def code_used_by(self, code_pieces):
        """Iterate over (code, the names it uses that nothing before it does) for each of the given pieces of compiled code
        and the code of the statement lambdas in them, with the expressions of the f-strings in them put back."""
        names = []
        code_pieces = list(code_pieces)
        while code_pieces:
            code, _ = self.unhide_code(self.with_raw_funcdefs(code_pieces.pop(0)))
            first_new_name = len(names)
            for name in word_regex.findall(code):
                if name not in names:
                    names.append(name)
                    # (the code that makes a statement lambda in another lambda or in a comprehension isn't there until
                    #  that's been parsed; see handle_expr_scope_closure)
                    if name in self.lambda_builder_names:
                        code_pieces.append(self.lambda_builder_names[name])
                    elif name in self.add_code_before:
                        code_pieces.append(self.add_code_before[name])
            yield code, names[first_new_name:]

    def names_used_by(self, code_pieces):
        """Get the names that any of the given pieces of compiled code might use, in order, including in the statement
        lambdas and f-strings in them (and possibly some that they don't, such as the names of keyword arguments)."""
        return [name for _, names in self.code_used_by(code_pieces) for name in names]

    def wrap_str(self, text, strchar, multiline=False):
        """Wrap a string."""
        if multiline:
            strchar *= 3
        return strwrapper + self.add_ref("str", (text, strchar)) + unwrapper

    def wrap_f_str(self, strchar, string_parts, exprs):
        """Wrap a format string."""
        return strwrapper + self.add_ref("f_str", (strchar, string_parts, exprs)) + unwrapper

    def wrap_compiled_f_str(self, strchar, string_parts, exprs, origin):
        """Wrap the text of a format string that is compiled to one, given and keeping track of its expressions as compiled
        by inner_parse_eval but before post-processing, where origin is the reference to it in the source. Returns None if
        the target is below 3.12, where not everything can go in a format string, and what's in it can't."""
        compiled_exprs = [self.inner_post(expr) for expr in exprs]
        if self.target_info < (3, 12):
            compiled_exprs = [make_old_f_str_expr(expr, self.target_info) for expr in compiled_exprs]
            if None in compiled_exprs or not is_old_f_str_text(string_parts):
                return None
            strchar = get_old_f_str_quotes(strchar, string_parts, compiled_exprs)
            if strchar is None:
                return None
        else:
            compiled_exprs = [
                "(" + compiled_expr + ")" if "lambda" in compiled_expr and find_at_top_level(f_str_lambda_regex, expr) else compiled_expr
                for expr, compiled_expr in zip(exprs, compiled_exprs)
            ]
        # (a replacement field starting with {{ would be an escaped brace)
        compiled_exprs = [" " + expr if expr.startswith("{") else expr for expr in compiled_exprs]
        wrapped = self.wrap_str(interleaved_join(string_parts, compiled_exprs), strchar)
        index = wrapped[len(strwrapper):-len(unwrapper)]
        self.f_str_exprs[index] = exprs
        self.f_str_parts[index] = string_parts
        self.string_origins[index] = origin
        return wrapped

    def wrap_passthrough_expr(self, expr):
        """Wrap an expression as compiled by inner_parse_eval but before post-processing as a passthrough."""
        wrapped = self.wrap_passthrough(self.inner_post(expr))
        self.passthrough_exprs[wrapped[1:-1]] = expr
        return wrapped

    def wrap_annotation_str(self, annotation):
        """Wrap a string of the given annotation (which is Python source)."""
        wrapped = self.wrap_str_of(annotation)
        self.annotation_strs.add(wrapped[len(strwrapper):-len(unwrapper)])
        return wrapped

    def wrap_exec_str(self, code):
        """Wrap a string of the given compiled statements (which have already been through deferred_code_proc)."""
        wrapped = self.wrap_str_of(self.reformat_post_deferred_code_proc(code))
        self.exec_str_code[wrapped[len(strwrapper):-len(unwrapper)]] = code
        return wrapped

    hidden_code_regex = lazy_compile_regex("(" + re.escape(strwrapper) + "|" + re.escape(early_passthrough_wrapper) + r"|\\\\?)([0-9]+)" + re.escape(unwrapper))
    format_arg_regex = lazy_compile_regex(r"\b" + format_var + r"_[0-9]+=\($")

    def unhide_code(self, code, only_f_strs=False):
        """Put back the code that the given compiled code only refers to, which the compiler doesn't look into: where
        statements, code that is passed through to Python, and the expressions of f-strings (just those if only_f_strs).
        Returns (the code, [(start, end, kind of code) for each piece that was put back, the ones inside of others last])."""
        if unwrapper not in code:
            return code, []
        out = []
        out_len = 0
        hidden = []
        last_end = 0
        for marker in self.hidden_code_regex.finditer(code):
            wrap_char, index = marker.groups()
            try:
                reftype, ref = self.get_ref(None, index)
            except CoconutInternalException:
                continue
            if wrap_char == strwrapper:
                # (an f-string in passed through code hasn't been compiled)
                exprs = ref[2] if reftype == "f_str" else self.f_str_exprs.get(index)
                if not exprs:
                    continue
                kind = "f-string"
                kept = marker.group()
                text = "{" + "}{".join(exprs) + "}"
            elif reftype == "passthrough":
                kind = "f-string" if self.format_arg_regex.search(code[:marker.start()]) else "passthrough"
                if only_f_strs and kind != "f-string":
                    continue
                kept = ""
                text = ref[0] if isinstance(ref, tuple) else ref
            else:
                continue
            text, hidden_in_text = self.unhide_code(text, only_f_strs)
            before = code[last_end:marker.start()] + kept
            out.append(before)
            out_len += len(before)
            hidden.append((out_len, out_len + len(text), kind))
            for start, end, inner_kind in hidden_in_text:
                hidden.append((out_len + start, out_len + end, inner_kind if kind == "f-string" else kind))
            out.append(text)
            out_len += len(text)
            last_end = marker.end()
        out.append(code[last_end:])
        return "".join(out), hidden

    def with_f_str_exprs(self, code):
        """Put back the expressions of any f-strings in the given compiled code, so that it can be checked for what only means
        the same thing in some places (such as yield, await, and :=, which are part of the function that they're in)."""
        if not self.f_str_exprs and not self.passthrough_exprs:
            return code
        return self.unhide_code(code, only_f_strs=True)[0]

    def wrap_str_of(self, text, expect_bytes=False):
        """Wrap a string of a string."""
        # (which might be a name, whose characters name_chars_repl couldn't find once they're escaped)
        text_repr = ascii(text if expect_bytes else self.restore_name_chars(text))
        if expect_bytes:
            internal_assert(text_repr[0] == "b", "expected bytes but got str", text)
            text_repr = text_repr[1:]
        internal_assert(text_repr[0] == text_repr[-1] and text_repr[0] in ("'", '"'), "cannot wrap str of", text)
        return ("b" if expect_bytes else "") + self.wrap_str(text_repr[1:-1], text_repr[-1])

    def wrap_passthrough(self, text, multiline=True, early=False, source_indent=None):
        """Wrap a passthrough.

        If given, source_indent is the indentation of the line the passthrough
        started on, which its later lines are reindented relative to."""
        if not multiline and text[:1].isspace():
            stripped_text = text.lstrip()
            # (the whitespace is only there to show the passthrough as it was written; see base_passthrough_repl)
            text = (stripped_text, None, text[:-len(stripped_text)] if stripped_text else text)
        elif source_indent is not None and "\n" in text:
            text = (text, source_indent)
        if early:
            # early passthroughs can be nested, so un-nest them
            while early_passthrough_wrapper in text:
                text = self.base_passthrough_repl(text, wrap_char=early_passthrough_wrapper)
            out = early_passthrough_wrapper
        elif multiline:
            out = "\\"
        else:
            out = "\\\\"
        out += self.add_ref("passthrough", text) + unwrapper
        if not multiline:
            out += "\n"
        return out

    def wrap_comment(self, text):
        """Wrap a comment."""
        return "#" + self.add_ref("comment", text) + unwrapper

    def add_comment_to_first_line(self, code, text):
        """Add a wrapped comment with the given text to the end of the first line of code."""
        first_line, newline, rest = code.partition("\n")
        # (a function definition with type comments for its parameters is split into multiple lines
        #  at each non_syntactic_newline, so the comment goes before the first one to be on the first line)
        if non_syntactic_newline in first_line:
            first_part, nsn, rest_of_line = first_line.partition(non_syntactic_newline)
            return first_part + " " + self.wrap_comment(text) + nsn + rest_of_line + newline + rest
        # (comments have to come before any line number marker)
        code_part, sep, ln_part = first_line.partition(lnwrapper)
        return code_part + " " + self.wrap_comment(text) + sep + ln_part + newline + rest

    def wrap_error(self, error_maker):
        """Create a symbol that will raise the given error in postprocessing."""
        return errwrapper + self.add_ref("error_maker", error_maker) + unwrapper

    def raise_or_wrap_error(self, *args, **kwargs):
        """Raise or defer if USE_COMPUTATION_GRAPH else wrap."""
        always_wrap = kwargs.pop("always_wrap", False)
        error_maker = partial(self.make_err, *args, **kwargs)
        if not USE_COMPUTATION_GRAPH:
            return self.wrap_error(error_maker)
        # differently-ordered any ofs can push these errors earlier than they should be, requiring us to defer them
        elif always_wrap or use_adaptive_any_of or reverse_any_of:
            return ExceptionNode(error_maker)
        else:
            raise error_maker()

    def deferred_error(self, errtype, message, original, loc, **kwargs):
        """Make an error (as with make_err) for a handler to return, such that the error
        is only raised once the statement that the handler ran for has been parsed.

        The error is made right away, so that it's about the code that has been parsed so far, and, for code that
        gets handled more than once, only the first time, which is also when its warning would have been shown."""
        key = (errtype, message, loc)
        err = self.deferred_errs.get(key)
        if err is None:
            err = self.deferred_errs[key] = self.make_err(errtype, message, original, loc, **kwargs)
        if USE_COMPUTATION_GRAPH:
            return LaterExceptionNode(lambda: err)
        else:
            return self.wrap_error(lambda: err)

    def type_ignore_comment(self):
        """Get a "type: ignore" comment."""
        if self.wrapped_type_ignore is None:
            self.wrapped_type_ignore = self.wrap_comment(" type: ignore")
        return self.wrapped_type_ignore

    def is_type_ignore_comment(self, comment_marker):
        """Determine whether the given wrapped comment is just a type: ignore comment."""
        if not (comment_marker.startswith("#") and comment_marker.endswith(unwrapper)):
            return False
        try:
            text = self.get_ref("comment", comment_marker[1:-1])
        except CoconutInternalException:
            return False
        return bool(type_ignore_comment_regex.match(text))

    def comments_to_add_to(self, line, comments):
        """Get the comments to add to the given line, skipping redundant type: ignore comments
        (since type checkers don't allow multiple type: ignore comments on the same line)."""
        if not comments:
            return comments
        has_type_ignore = any(
            self.is_type_ignore_comment("#" + marker + unwrapper)
            for marker in comment_marker_regex.findall(line)
        )
        out = []
        for comment in comments:
            if self.is_type_ignore_comment(comment):
                if has_type_ignore:
                    continue
                has_type_ignore = True
            out.append(comment)
        return out

    def wrap_line_number(self, ln):
        """Wrap a line number."""
        return lnwrapper + str(ln) + unwrapper

    def wrap_loc(self, original, loc):
        """Wrap a location."""
        ln = lineno(loc, original)
        return self.wrap_line_number(ln)

    def mark_lines_with_ln(self, code, ln):
        """Give every line of the given generated code the given line number.

        Otherwise, generated lines after the last line of a statement get the next line's number,
        and thus that line's comments (e.g. type: ignore) and error locations."""
        marker = self.wrap_line_number(ln)
        return "\n".join(
            # (deferred function definitions are expanded later, so they can't be marked)
            line + marker if line.strip(openindent + closeindent + " \t") and not line.lstrip(openindent + closeindent + " \t").startswith(funcwrapper) else line
            for line in code.split("\n")
        )

    def last_ln_in(self, code, start_ln, code_lines_only=False):
        """Get the last line number in the given compiled code that starts at start_ln (including inside of deferred functions)
        (or, if code_lines_only, the last line number of a line with code on it, rather than of e.g. a blank line or comment after it)."""
        code = self.with_raw_funcdefs(code)
        if not code_lines_only:
            return max([start_ln] + [int(ln) for ln in self.ln_number_regex.findall(code)])
        last_ln = start_ln
        for line in code.splitlines():
            lns = self.ln_number_regex.findall(line)
            if lns and self.ln_number_regex.sub("", line).strip(" \t" + openindent + closeindent):
                last_ln = max([last_ln] + [int(ln) for ln in lns])
        return last_ln

    def first_ln_in(self, lines):
        """Get the first line number marked in the given lines of compiled code, if there is one."""
        for line in lines:
            ln_match = self.ln_number_regex.search(line)
            if ln_match is not None:
                return int(ln_match.group(1))
        return None

    def mark_first_line_with_ln(self, code, ln):
        """Give the first line of the given generated code the given line number.

        Needed for code whose first line wouldn't otherwise have the right line number,
        e.g. because the newline before it was suppressed or because it was reordered."""
        first_line, sep, rest = code.partition("\n")
        if split_leading_trailing_indent(first_line)[1].startswith(funcwrapper):
            # deferred function definitions are expanded later, so we can't add to their line,
            #  but marking the line before (which ends up blank) sets the line number for them
            return self.wrap_line_number(ln - 1) + "\n" + code
        return first_line + self.wrap_line_number(ln) + sep + rest

    def apply_procs(self, procs, inputstring, log=True, **kwargs):
        """Apply processors to inputstring."""
        for get_proc in procs:
            proc = get_proc(self)
            inputstring = proc(inputstring, **kwargs)
            if log:
                logger.log_tag(getattr(proc, "__name__", proc), inputstring, multiline=True)
        return inputstring

    def pre(self, inputstring, **kwargs):
        """Perform pre-processing."""
        log = kwargs.get("log", True)
        was_preprocessing, self.preprocessing = self.preprocessing, True
        try:
            out = self.apply_procs(self.preprocs, str(inputstring), **kwargs)
        finally:
            self.preprocessing = was_preprocessing
        if log:
            logger.log_tag("skips", self.skips)
        return out

    def post(self, result, **kwargs):
        """Perform post-processing."""
        internal_assert(isinstance(result, str), "got non-string parse result", result)
        log = kwargs.get("log", True)
        if log:
            logger.log_tag("before post-processing", result, multiline=True)
        return self.apply_procs(self.postprocs, result, **kwargs)

    def getheader(self, which, use_hash=None, polish=True):
        """Get a formatted header."""
        header = getheader(
            which,
            use_hash=use_hash,
            target=self.target,
            no_tco=self.no_tco,
            strict=self.strict,
            no_wrap=self.no_wrap,
        )
        if polish:
            header = self.polish(header)
        return header

    @property
    def target_info(self):
        """Return information on the current target as a version tuple."""
        return get_target_info(self.target)

    @property
    def lazy_annotations(self):
        """Whether to backport Python 3.14's lazy annotations (rather than leaving them as strings or evaluating them eagerly)."""
        return self.target_info < (3, 14) and not self.no_wrap and not self.explicit_future_annotations

    def get_err_lines(self, original):
        """Get the lines of original (with their newlines), and where each of them starts, for make_err.

        These are only worked out again when original changes, since otherwise a file with a warning on every line
        would take time proportional to the square of its length."""
        if self.err_lines_cache is None or self.err_lines_cache[0] is not original:
            lines = tuple(literal_lines(original, True))
            starts = [0]
            for line in lines:
                starts.append(starts[-1] + len(line))
            self.err_lines_cache = (original, lines, starts)
        return self.err_lines_cache[1:]

    def make_err(self, errtype, message, original, loc=0, ln=None, extra=None, reformat=True, endpoint=None, include_causes=False, use_startpoint=False, suggestion=None, **kwargs):
        """Generate an error of the specified type.

        suggestion, if given, is (old, new), a replacement of the text old at or near the error with new that fixes it
        (offered by editors as a quick fix)."""
        logger.log_loc("raw_loc", original, loc)
        logger.log_loc("raw_endpoint", original, endpoint)
        raw_loc = loc
        # parse errors point at where parsing failed, while the endpoints of other errors and warnings come right after
        #  the last character of the code they're about
        is_parse_err = include_causes

        # move loc back to end of most recent actual text (unless the error is about what looks like an indentation marker
        #  in the source itself; see marker_chars_proc)
        if reformat or original[loc:loc + 1] not in (openindent, closeindent):
            loc = move_loc_to_non_whitespace(original, loc)
        logger.log_loc("loc", original, loc)

        # whether ln is the line of the logical line that loc is in, which, if it's in brackets that span lines,
        #  can be before the line that loc is on (set below)
        ln_is_loc_line = False

        # get endpoint
        startpoint = None
        highest_parse_loc = None
        if endpoint is None:
            endpoint = reformat
        if endpoint is False:
            endpoint = loc
        else:
            if endpoint is True:
                if self.remaining_original is None:
                    endpoint = get_highest_parse_loc(original, include_stale=is_parse_err)
                else:
                    startpoint = ComputationNode.add_to_loc
                    raw_endpoint = get_highest_parse_loc(self.remaining_original, include_stale=is_parse_err)
                    endpoint = startpoint + raw_endpoint
                logger.log_loc("highest_parse_loc", original, endpoint)
                highest_parse_loc = endpoint
            if is_parse_err:
                endpoint = move_endpt_to_non_whitespace(original, endpoint, backwards=True)
            else:
                # (leaving out any whitespace, comments, and blank lines that the parser looked ahead to)
                endpoint = move_endpt_before_comments(original, endpoint)
            endpoint = clip(endpoint, min=loc)
        logger.log_loc("endpoint", original, endpoint)

        # process startpoint
        if startpoint is not None:
            startpoint = move_loc_to_non_whitespace(original, startpoint)
            logger.log_loc("startpoint", original, startpoint)

        # explain the error if we can, or else determine possible causes
        if include_causes and message is None and highest_parse_loc is not None:
            diagnosis = self.diagnose_parse_err(original, max(raw_loc, highest_parse_loc))
            if diagnosis is not None:
                message, diagnosis_loc, diagnosis_suggestion = diagnosis
                if diagnosis_suggestion is not None:
                    # (keeping any spaces at the start, as in ' ->', which reformatting drops)
                    suggestion = tuple(text[:len(text) - len(text.lstrip(" \t"))] + self.reformat(text, ignore_errors=True) for text in diagnosis_suggestion)
                include_causes = False
                # point at the line the error is about
                if diagnosis_loc is not None:
                    loc = endpoint = diagnosis_loc
                    startpoint = None
                    if ln is not None and self.outer_ln is None:
                        ln = self.adjust(lineno(loc, original))
                        ln_is_loc_line = True
        # if parsing a statement that spans lines, like a match statement and its cases, failed after its first line,
        #  point at the line it failed on, rather than where the statement starts
        #  (including a line in brackets that span lines, which ind_proc separates with \x0c rather than \n)
        if is_parse_err and startpoint is None and ("\n" in original[loc:endpoint] or "\x0c" in original[loc:endpoint]):
            endpt_line_start = max(original.rfind("\n", 0, endpoint), original.rfind("\x0c", 0, endpoint)) + 1
            endpt_line_text_start = endpt_line_start + len(original[endpt_line_start:endpoint]) - len(original[endpt_line_start:endpoint].lstrip(default_whitespace_chars + "".join(indchars)))
            if endpt_line_text_start < endpoint:
                loc = endpt_line_text_start
                if ln is not None and self.outer_ln is None:
                    ln = self.adjust(lineno(loc, original))
                    ln_is_loc_line = True
        if include_causes:
            self.internal_assert(extra is None, original, loc, "make_err cannot include causes with extra")
            causes = dictset()
            # (in their own packrat cache, since a check at the start of original would otherwise add entries for
            #  original that, saved to the cache file, would make the next compile's error point past where it is)
            with isolated_packrat_cache():
                for check_loc in dictset((loc, endpoint, startpoint)):
                    if check_loc is not None:
                        cause = self.cached_try_parse("make_err", self.parse_err_msg, original[check_loc:], inner=True, cache_prefixes=True)
                        if cause:
                            causes.add(cause)
            if causes:
                extra = "possible cause{s}: {causes}".format(
                    s="s" if len(causes) > 1 else "",
                    causes=", ".join(ordered(causes)),
                )
            else:
                extra = None

        # use startpoint if appropriate
        if startpoint is None:
            use_startpoint = False
        else:
            if use_startpoint is None:
                use_startpoint = (
                    "\n" not in original[loc:endpoint]
                    and "\n" in original[startpoint:loc]
                )
            if use_startpoint:
                loc = startpoint

        # get line number
        if ln is None:
            if self.outer_ln is None and isinstance(original, InnerText):
                ln = self.source_ln(original, loc)
            elif self.outer_ln is None:
                ln = self.adjust(lineno(loc, original))
                ln_is_loc_line = True
            else:
                ln = self.outer_ln

        # get line indices for the error locs
        #  (an error in an f-string's expression just shows that expression)
        original = str(original)
        original_lines, line_starts = self.get_err_lines(original)
        loc_line_ind = clip(lineno(loc, original) - 1, max=len(original_lines) - 1)

        # build the source snippet that the error is referring to
        endpt_line_ind = lineno(endpoint, original) - 1
        snippet = "".join(original_lines[loc_line_ind:endpt_line_ind + 1])

        # fix error locations to correspond to the snippet
        loc_in_snip = getcol(loc, original) - 1
        endpt_in_snip = endpoint - line_starts[loc_line_ind]
        logger.log_loc("loc_in_snip", snippet, loc_in_snip)
        logger.log_loc("endpt_in_snip", snippet, endpt_in_snip)

        # reformat the snippet and fix error locations to match
        if reformat:
            snippet, loc_in_snip, endpt_in_snip = self.reformat_locs(snippet, loc_in_snip, endpt_in_snip, endpt_after_text=not is_parse_err, for_display=True)
            logger.log_loc("reformatted_loc", snippet, loc_in_snip)
            logger.log_loc("reformatted_endpt", snippet, endpt_in_snip)

        # build the error, with its message, like the snippet, in terms of the code as it was written
        #  (whatever the message quotes from the processed source has the names of custom operators, and what
        #  name_chars_proc replaced characters with, in it)
        if message is not None:
            message = self.as_written(message)
        if extra is not None:
            kwargs["extra"] = self.as_written(extra)
        if suggestion is not None:
            suggestion = tuple(self.as_written(text) for text in suggestion)
        location = self.get_err_location(snippet, loc_in_snip, endpt_in_snip, ln)
        # (ln is the line that loc's logical line starts on, but the error can be on a later line of it, if it's in
        #  brackets that span lines, and the error message shows the line the error starts on)
        if ln_is_loc_line and location is not None:
            ln = location[0] + 1
        err = errtype(
            message,
            snippet,
            loc_in_snip,
            ln,
            endpoint=endpt_in_snip,
            filename=self.filename,
            **kwargs  # no comma
        ).set_formatting(
            point_to_endpoint=True if use_startpoint else None,
            max_err_msg_lines=2 if use_startpoint else None,
        )
        err.location = location
        if suggestion is not None and suggestion[0] and suggestion[0] != suggestion[1]:
            err.suggestion = tuple(suggestion)
        return err

    def get_err_location(self, snippet, loc_in_snip, endpt_in_snip, ln):
        """Get the 0-based (line, col, end_line, end_col) of an error in the original source.

        The snippet starts at or before original line ln (1-based) and may differ from the
        original source lines (e.g. in indentation), so it is re-anchored on the original lines."""
        if ln is None or not self.original_lines:
            return None
        max_line_ind = len(self.original_lines) - 1
        snippet_lines = snippet.split("\n")

        # ln can point past the first line of the snippet (e.g. if the snippet starts
        #  with a multiline string), so search backwards for the snippet's first line
        start_line_ind = clip(ln - 1, 0, max_line_ind)
        first_snippet_line = snippet_lines[0].strip()
        for back in range(len(snippet_lines)):
            check_ind = start_line_ind - back
            if check_ind < 0:
                break
            if self.original_lines[check_ind].strip() == first_snippet_line:
                start_line_ind = check_ind
                break

        # the original line of each line of the snippet, which skips the blank lines and comments in brackets that
        #  span lines, which aren't in the snippet
        snippet_line_inds = [start_line_ind]
        for snippet_line in snippet_lines[1:]:
            line_ind = snippet_line_inds[-1] + 1
            stripped_snippet_line = snippet_line.strip()
            if stripped_snippet_line and not stripped_snippet_line.startswith("#"):
                while line_ind < max_line_ind and (not self.original_lines[line_ind].strip() or self.original_lines[line_ind].lstrip().startswith("#")):
                    line_ind += 1
            snippet_line_inds.append(line_ind)

        def get_line_col(ind_in_snip):
            ind_in_snip = clip(ind_in_snip, 0, len(snippet))
            before = snippet[:ind_in_snip]
            line_offset = before.count("\n")
            col_in_snip = ind_in_snip - (before.rfind("\n") + 1)
            line_ind = clip(snippet_line_inds[line_offset], 0, max_line_ind)
            return line_ind, anchor_col(snippet_lines[line_offset], col_in_snip, self.original_lines[line_ind])

        line, col = get_line_col(loc_in_snip)
        end_line, end_col = get_line_col(loc_in_snip if endpt_in_snip is None else endpt_in_snip)
        if (end_line, end_col) < (line, col):
            end_line, end_col = line, col
        return line, col, end_line, end_col

    def make_syntax_err(self, err, original, after_parsing=False):
        """Make a CoconutSyntaxError from a CoconutDeferredSyntaxError."""
        msg, loc, span_regex = err.args[:3]
        suggestion = err.args[3] if len(err.args) > 3 else None
        endpoint = not after_parsing
        if span_regex is not None:
            span_loc, span_endpoint = self.find_span(original, loc, span_regex)
            if span_endpoint is not None:
                loc, endpoint = span_loc, span_endpoint
        return self.make_err(CoconutSyntaxError, msg, original, loc, endpoint=endpoint, suggestion=suggestion)

    def diagnose_parse_err(self, original, endpoint):
        """Say what's likely wrong when parsing original got no further than endpoint, or return None."""
        try:
            return diagnose_parse_error(original, clip(endpoint, max=len(original)), get_ln_func(self.adjust, original))
        except Exception:
            # (a bug here shouldn't hide the actual parse error, except in develop, where it should be found and fixed,
            #  rather than just showing up as an error that's missing its explanation)
            if DEVELOP:
                raise
            logger.log_exc()
            return None

    def make_parse_err(self, err, msg=None, include_ln=True, **kwargs):
        """Make a CoconutParseError from a ParseBaseException."""
        original = err.pstr
        loc = err.loc
        # the error can be in trailing indentation markers past the end of the
        #  actual source, so get the line number of the closest actual text
        #  (which, past the end of the text, is the end of the last line with text on it)
        if include_ln:
            text_end = len(original.rstrip(default_whitespace_chars + "".join(indchars)))
            ln = self.adjust(lineno(min(move_loc_to_non_whitespace(original, loc), text_end), original))
        else:
            ln = None

        return self.make_err(CoconutParseError, msg, original, loc, ln, include_causes=True, use_startpoint=None, **kwargs)

    def make_internal_syntax_err(self, original, loc, msg, item, extra):
        """Make a CoconutInternalSyntaxError."""
        message = msg + ": " + repr(item)
        return self.make_err(CoconutInternalSyntaxError, message, original, loc, extra=extra)

    def internal_assert(self, cond, original, loc, msg=None, item=None):
        """Version of internal_assert that raises CoconutInternalSyntaxErrors."""
        if not cond or callable(cond):  # avoid the overhead of another call if we know the assert will pass
            internal_assert(cond, msg, item, exc_maker=partial(self.make_internal_syntax_err, original, loc))

    def inner_parse_eval(
        self,
        original,
        loc,
        inputstring,
        parser=None,
        preargs={"strip": True},
        postargs={"header": "none", "initial": "none", "final_endline": False},
        with_parsed=False,
    ):
        """Parse eval code in an inner environment. If with_parsed, also returns the compiled code before post-processing."""
        if parser is None:
            parser = self.eval_parser
        outer_ln = self.outer_ln
        if outer_ln is None:
            outer_ln = self.adjust(lineno(loc, original))
        dont_reuse_count = dont_reuse_failures_over.count
        with self.inner_environment(ln=outer_ln):
            self.streamline(parser, inputstring, inner=True)
            pre_procd = self.pre(inputstring, **preargs)
            parsed = self.cached_parse("inner_parse_eval", parser, pre_procd)
            result = self.post(parsed, **postargs)
        # (see stmt_warnings_manage)
        if dont_reuse_failures_over.count != dont_reuse_count:
            dont_reuse_failures_over(original, loc)
        return (result, self.ln_number_regex.sub("", parsed).strip()) if with_parsed else result

    # what could be a starred item of a tuple in a replacement field
    f_str_star_regex = lazy_compile_regex(r"(?:^|,)\s*\*(?!\*)")

    def compile_f_str_expr(self, original, loc, co_expr, expr_ind):
        """Compile the given expression, which is the one at index expr_ind of the f-string at loc.

        Returns (the expression after pre-processing, the compiled expression before post-processing, whether it uses anything
        whose code gets added before the statement that uses it)."""
        # (line breaks and comments are allowed in replacement fields (PEP 701))
        if "\n" in co_expr or "#" in co_expr:
            co_expr = strip_comments_and_join_lines(co_expr)
        # (as are yield expressions that aren't in parentheses)
        if self.yield_start_regex.match(co_expr):
            co_expr = "(" + co_expr + ")"
        parser = self.star_eval_parser if self.f_str_star_regex.search(co_expr) else self.eval_parser
        dont_reuse_count = dont_reuse_failures_over.count
        with self.inner_environment(
            ln=self.source_ln(original, loc) if self.outer_ln is None else self.outer_ln,
            f_str_expr_key=(self.loc_in_context(loc), expr_ind),
        ):
            self.streamline(parser, co_expr, inner=True)
            pre_procd = self.pre(co_expr, strip=True)
            inner_original = ComputationNode.override_original = InnerText(pre_procd, original, loc)
            try:
                parsed = self.cached_parse("inner_parse_eval", parser, pre_procd)
            except CoconutDeferredSyntaxError as err:
                raise self.make_syntax_err(err, inner_original)
            except ParseBaseException as err:
                diagnosis = self.diagnose_parse_err(inner_original, err.loc)
                raise CoconutDeferredSyntaxError(
                    "parsing failed for format string expression: " + co_expr + ("" if diagnosis is None else " (" + diagnosis[0] + ")"),
                    loc,
                )
            uses_code_before = self.uses_code_added_before(parsed)
            if not uses_code_before:
                py_expr = self.post(parsed, header="none", initial="none", final_endline=False)
                if not self.cached_does_parse("f_string_handle", self.no_unquoted_newlines, py_expr):
                    raise CoconutDeferredSyntaxError("illegal complex expression in format string: " + co_expr, loc)
        # (see stmt_warnings_manage)
        if dont_reuse_failures_over.count != dont_reuse_count:
            dont_reuse_failures_over(original, loc)
        return pre_procd, self.ln_number_regex.sub("", parsed).strip(), uses_code_before

    def inner_post(self, parsed):
        """Perform the post-processing of inner_parse_eval on what it parsed something to."""
        with self.inner_environment(ln=1 if self.outer_ln is None else self.outer_ln):
            return self.post(parsed, header="none", initial="none", final_endline=False, log=False)

    @contextmanager
    def parsing(self, keep_state=False, codepath=None):
        """Acquire the lock and reset the parser."""
        filename = None if codepath is None else os.path.basename(codepath)
        with self.lock:
            # (changing an attribute of a class makes CPython start over caching its attribute lookups)
            if Compiler.current_compiler is not self:
                Compiler.current_compiler = self
            self.reset(keep_state, filename)
            # parsing with cPyparsing creates very little cyclic garbage but a huge number of
            #  objects, so the cyclic garbage collector is pure overhead there (but parsing with
            #  pure-Python pyparsing creates a lot of cyclic garbage, so it needs the collector)
            with disabled_gc() if CPYPARSING else noop_ctx():
                yield

    def streamline(self, grammars, inputstring=None, force=False, inner=False):
        """Streamline the given grammar(s) for the given inputstring."""
        for grammar in grammars if isinstance(grammars, tuple) else (grammars,):
            input_len = 0 if inputstring is None else len(inputstring)
            if force or (streamline_grammar_for_len is not None and input_len > streamline_grammar_for_len):
                start_time = get_clock_time()
                prep_grammar(grammar, for_scan=False, streamline=True)
                logger.log_lambda(
                    lambda: "Streamlined {grammar} in {time} seconds{info}.".format(
                        grammar=get_name(grammar),
                        time=get_clock_time() - start_time,
                        info="" if inputstring is None else " (streamlined due to receiving input of length {length})".format(
                            length=input_len,
                        ),
                    ),
                )
            elif inputstring is not None and not inner:
                logger.log("No streamlining done for input of length {length}.".format(length=input_len))

    import_kwd_regex = lazy_compile_regex(r"\bimport\b")
    # the 'operator' before the name of a custom operator in 'from module import operator <op>'
    imp_operator_kwd_regex = lazy_compile_regex(r":?\boperator[ \t]+\Z")

    def find_imported_name(self, original, loc, name):
        """Find where the import statement at loc imports name, returning (where it starts, where it ends),
        or (loc, False) if it can't be found. A custom operator imported with 'operator <op>' starts at the 'operator'."""
        import_match = self.import_kwd_regex.search(original, loc)
        if not import_match:
            return loc, False
        stmt_end = import_stmt_end(original, import_match.end())
        name_regex = r"(?<![\w.])" + re.escape(name)
        # (preferring the name on its own, as in 'import a.b as b', to the start of a dotted name, as in 'import b.c')
        for regex in (name_regex + r"(?![\w.])", name_regex + r"\b"):
            name_match = re.compile(regex).search(original, import_match.end(), stmt_end)
            if name_match:
                name_start, name_end = name_match.span()
                operator_kwd_match = self.imp_operator_kwd_regex.search(original, import_match.end(), name_start)
                if operator_kwd_match:
                    name_start = operator_kwd_match.start()
                return name_start, name_end
        return loc, False

    def get_all_names(self, original):
        """Get the names in the strings in __all__ assignments (and __all__ += ..., __all__.extend(...), etc.) in original."""
        names = set()
        for all_match in re.finditer(r"(?<![\w.])__all__\s*(?:(?::[^=\n]*)?\+?=|\.\s*(?:extend|append)\s*\()", original):
            # find the end of the statement (strings and comments are placeholders, so the parentheses can just be counted)
            depth = 0
            stmt_end = len(original)
            for i in range(all_match.end(), len(original)):
                c = original[i]
                if c in "([{":
                    depth += 1
                elif c in ")]}":
                    depth -= 1
                elif depth <= 0 and (c == ";" or c == "\n" and original[i - 1] != "\\"):
                    stmt_end = i
                    break
            for str_match in re.finditer(re.escape(strwrapper) + r"(\d+)" + re.escape(unwrapper), original[all_match.end():stmt_end]):
                try:
                    reftype, data = self.get_ref(None, str_match.group(1))
                except CoconutInternalException:
                    continue
                if reftype == "str":
                    text, strchar = data
                    names.add(text)
        return names

    def is_same_from_import(self, original, first_loc, second_loc):
        """Whether the lines of first_loc and second_loc both import from the same module without 'as',
        as in 'from typing import TYPE_CHECKING' twice, so that the second just imports the same thing again."""
        first_match = self.from_import_line_regex.match(original, original.rfind("\n", 0, first_loc) + 1)
        if first_match is None:
            return False
        second_match = self.from_import_line_regex.match(original, original.rfind("\n", 0, second_loc) + 1)
        return second_match is not None and first_match.group(1) == second_match.group(1)

    def get_string_annotation_names(self, original):
        """Get the names used in strings that are type annotations in original, as in
        'def f(x: "Node") -> "Optional[Node]"', 'List["Node"]', 'cast("Node", x)', or 'TypeVar("T", bound="Node")'."""
        names = set()
        for str_match in self.string_annotation_regex.finditer(original):
            try:
                reftype, data = self.get_ref(None, str_match.group(1))
            except CoconutInternalException:
                continue
            if reftype != "str":
                continue
            text, strchar = data
            if not self.type_expr_regex.match(text):
                continue
            # (the string is an annotation if it's in brackets of a subscript, as in 'List["Node"]', the first argument
            #  of cast or the bound of a TypeVar, or comes after the ':' or '->' of an annotation outside of other brackets)
            open_bracket = None
            depth = 0
            for i in range(str_match.start() - 1, -1, -1):
                c = original[i]
                if c in ")]}":
                    depth += 1
                elif c in "([{":
                    if depth == 0:
                        open_bracket = i
                        break
                    depth -= 1
                elif depth == 0 and c == "\n":
                    break
            # (only looking at the line that what's before it ends on, since looking through everything before each string
            #  takes a long time in a long file)
            before_end = str_match.start()
            while before_end > 0 and original[before_end - 1].isspace():
                before_end -= 1
            before = original[original.rfind("\n", 0, before_end) + 1:before_end]
            if (
                open_bracket is not None and original[open_bracket] == "["
                or before.endswith("->")
                or before.endswith(":") and (open_bracket is None or original[open_bracket] == "(")
                or self.type_expr_arg_end_regex.search(before)
            ):
                names.update(self.type_expr_name_regex.findall(text))
        return names

    def get_import_name_locs(self, original, name, include_escaped=True):
        """Get the locations of name in the import statements that import something as it, including, if include_escaped,
        where it's escaped, as in 'import \\len' (whose location is that of the backslash)."""
        info = self.name_info.get(name)
        import_locs = set()
        if info is None:
            return import_locs
        for imp_loc in info["imported"]:
            stmt_end = import_stmt_end(original, imp_loc)
            for name_match in re.finditer(r"(?<![\w.])" + re.escape(name) + r"(?!\w)", original[imp_loc:stmt_end], re.U):
                name_loc = imp_loc + name_match.start()
                if original[name_loc - 1] != "\\":
                    import_locs.add(name_loc)
                elif include_escaped:
                    import_locs.add(name_loc - 1)
        return import_locs

    def is_reassigned_import(self, original, name):
        """Whether name, which is imported, is also assigned to by something other than an import (or by one that escapes it,
        since whether --strict should also suggest type syntax for the forms of typing imported that way is undecided)."""
        info = self.name_info.get(name)
        if info is None:
            return False
        # (names are also recorded as assigned where the parser tried them as, e.g., lambda parameters, but those are
        #  places they're referenced, unlike real assignments)
        return bool(info["assigned"] - info["referenced"] - self.get_import_name_locs(original, name, include_escaped=False))

    def remember_module_names(self, original):
        """Remember the module-level names that the input that was just compiled defines, for when the interpreter's later
        input uses them (see known_import_targets)."""
        for name, info in self.name_info.items():
            if name in self.global_names or info["module_assigned"]:
                import_locs = self.get_import_name_locs(original, name)
                if name in self.global_names or info["module_assigned"] - import_locs:
                    self.earlier_names["assigned"].add(name)
                self.earlier_names["import_targets"][name] |= self.import_targets.get(name, set())
        for module in self.known_star_imports:
            for name in star_importable_modules[module]:
                self.earlier_names["import_targets"][name].add(module + "." + name)
        self.earlier_names["assigned"] |= self.passthrough_names
        if self.shadowing_star_import_locs or self.globals_modified:
            self.earlier_names["unknown"] = True

    def is_interpreter_builtin(self, name):
        """Whether the interpreter has the given name as the built-in that it normally is."""
        value = self.interpreter_names[name]
        return any(
            hasattr(module, name) and getattr(module, name) is value
            for module in map(sys.modules.get, modules_of_builtins)
        )

    def known_import_targets(self, original, loc, in_scope, is_stmt_lambda, name, ignore_unknown=False):
        """Get what the given name is known to be at loc in the given scope (that of the function, for something in the body
        of a function that's being processed): the set of what it's imported as (see import_targets), which is empty for a
        name that nothing defines, such as that of a built-in, and has only "class <name>" in it for a module-level class
        that's the only thing by that name (see note_if_class), or None if it's defined some other way, or might be.

        If ignore_unknown, only what defines the name itself counts, not what could define any name (a star import or the use
        of globals()), which is for when nothing goes wrong if the name turns out to be something else.

        (Compiled code should still depend on this as little as possible, since names can also be defined where the compiler
        can't see it, as with 'module.any = ...' or in the globals that coconut_exec is given.)"""
        # (an f-string's expression is in the code around the f-string)
        texts = [(original, loc)]
        while isinstance(original, InnerText):
            original, loc = original.outer_original, original.outer_loc
            texts.append((original, loc))

        targets = set(self.earlier_names["import_targets"].get(name, ()))
        if (
            name in self.earlier_names["assigned"]
            or name in self.passthrough_names
            or not ignore_unknown and (self.globals_modified or self.earlier_names["unknown"] and self.interpreter_names is None)
        ):
            return None

        # find whether the name is bound in a scope that the function can see, and if so, whether at module level
        info = self.name_info.get(name)
        is_bound = False
        in_module_scope = False
        if info is not None:
            scope = in_scope
            while scope is not None:
                if scope["all_vars"] is None:
                    # (this scope's names aren't tracked, so it has to be assumed that whatever's bound somewhere is bound here)
                    if is_stmt_lambda:
                        return None
                    is_bound = in_module_scope = bool(info["stmt_assigned"])
                    break
                # (the names of a class aren't visible in the functions defined in it, while the cases of a 'case def' have
                #  scopes of their own, whose names its body can also see)
                if (
                    name in scope["all_vars"] and (scope is in_scope or not scope.get("is_class"))
                    or scope is in_scope and any(name in case_scope["all_vars"] for case_scope in scope.get("case_scopes", ()))
                ):
                    is_bound = True
                    in_module_scope = scope["parent"] is None
                    break
                scope = scope["parent"]
            if not is_bound and (name in self.global_names or info["module_assigned"]):
                is_bound = in_module_scope = True
        if is_bound:
            import_locs = self.get_import_name_locs(original, name)
            if (
                self.class_names is not None
                and name in self.class_names
                and in_module_scope
                and info["module_assigned"]
                and len(info["stmt_assigned"]) == 1
            ):
                targets.add("class " + name)
            elif not import_locs or info["stmt_assigned"] - import_locs:
                return None
            else:
                targets |= self.import_targets[name]

        # a statement lambda can also see the names of the lambdas and comprehensions that it's in
        if is_stmt_lambda:
            for text, text_loc in texts:
                line_start = text.rfind("\n", 0, text_loc) + 1
                line_end = text.find("\n", text_loc)
                if name in expr_bound_names(text[line_start:len(text) if line_end == -1 else line_end]):
                    return None

        # a star import could define anything that isn't imported or defined after it
        if self.shadowing_star_import_locs and not ignore_unknown and (not is_bound or in_module_scope):
            last_star_loc = max(self.shadowing_star_import_locs)
            if not is_bound or any(name_loc < last_star_loc for name_loc in info["imported"] | info["stmt_assigned"]):
                return None
        if not is_bound:
            for module in self.known_star_imports:
                if name in star_importable_modules[module]:
                    targets.add(module + "." + name)

        # if there's still something to parse, the name could be bound there
        if not self.done_parsing and self.could_bind_name(original[loc:], name, ignore_unknown):
            return None

        # the interpreter also knows about what was defined some other way (e.g. by a star import or by '%run')
        if (
            self.interpreter_names is not None
            and name in self.interpreter_names
            and not (targets and ignore_unknown)
            and not self.is_interpreter_builtin(name)
        ):
            return None

        return targets

    def could_bind_name(self, source, name, ignore_unknown=False):
        """Whether the given (pre-processed) source, which might not have been parsed yet, could bind the given name: whether
        there's a star import in it (unless ignore_unknown), or the name is anywhere in it other than as an attribute or as
        something that's called."""
        if not ignore_unknown and self.star_import_regex.search(source):
            return True
        for name_match in compile_regex(r"(?<![\w.])" + re.escape(name) + r"(?!\w)(?:[ \t]*(\())?", re.U).finditer(source):
            before = source[source.rfind("\n", 0, name_match.start()) + 1:name_match.start()]
            if not name_match.group(1) or self.def_before_name_regex.search(before):
                return True
        return False

    def is_known_builtin(self, name_targets, name):
        """Whether name is known to be the built-in of that name, where name_targets is known_import_targets for the
        scope that it's in."""
        targets = name_targets(name)
        return targets is not None and all(target in [module + "." + name for module in modules_of_builtins] for target in targets)

    def is_known_class(self, name_targets, name):
        """Whether name is known to be a class that this module defines, where name_targets is known_import_targets for the
        scope that it's in."""
        return self.class_names is not None and name in self.class_names and name_targets(name) == set(["class " + name])

    def is_known_no_tco_func(self, name_targets, name, is_module):
        """Whether name is known to be what's meant by it in shadowable_no_tco_funcs, or, if is_module, in untcoable_modules,
        where name_targets is known_import_targets for the function that it's in."""
        if not is_module and name in tco_unneeded_builtins:
            return self.is_known_builtin(name_targets, name)
        # (tail call optimizing these would add a frame that they can see, or keep type checkers from seeing what they are,
        #  while not doing it if they turn out to be something else only leaves a tail call that isn't optimized)
        elif not is_module and name in untcoable_builtins:
            return self.is_known_builtin(partial(name_targets, ignore_unknown=True), name)
        targets = name_targets(name, ignore_unknown=True)
        if targets is None:
            return False
        elif is_module:
            return all(target == name for target in targets)
        else:
            return bool(targets) and all(target in untcoable_imports[name] for target in targets)

    def resolve_typing_form(self, original, resolved, dotted_name):
        """Get which of the forms of typing that Coconut has its own type syntax for (as in coconut_type_syntax_forms)
        the given dotted name refers to, as in 'Optional' after 'from typing import Optional', or None (including for a
        name that's also assigned to by something other than an import, which might be something else), caching it
        in resolved."""
        if dotted_name not in resolved:
            name, dot, attrs = dotted_name.partition(".")
            targets = self.import_targets.get(name)
            if not targets or self.is_reassigned_import(original, name):
                resolved[dotted_name] = None
            else:
                forms = set(coconut_type_syntax_forms.get(target + dot + attrs) for target in targets)
                resolved[dotted_name] = forms.pop() if len(forms) == 1 else None
        return resolved[dotted_name]

    def check_annotation_typing_forms(self, original):
        """Disallow, with --strict, the forms of typing that Coconut has its own type syntax for in type annotations,
        as in 'Optional[int]' rather than 'int?' (which can only be checked once all the imports are known)."""
        if not self.strict:
            return
        resolve = partial(self.resolve_typing_form, original, {})
        checked_until = 0
        for loc in sorted(self.annotation_subscript_locs):
            # (forms inside a form that's converted are converted along with it)
            if loc < checked_until:
                continue
            line_start = original.rfind("\n", 0, loc) + 1
            line_end = original.find("\n", loc)
            if line_end == -1:
                line_end = len(original)
            converter = TypeSyntaxConverter(original[line_start:line_end], resolve)
            form_i = converter.token_index_at(loc - line_start)
            converted = None if form_i is None else converter.convert_form_at(form_i)
            if converted is None:
                continue
            new_code, end_i = converted
            endpoint = line_start + converter.tokens[end_i - 1][3]
            checked_until = endpoint
            if self.has_noqa_comment(original, loc):
                continue
            old, new = (self.reformat(code, ignore_errors=True) for code in (original[loc:endpoint], new_code))
            # ((;) is too new to require it yet, since code that uses it doesn't compile with the last stable version)
            if new == "(;)":
                continue
            self.strict_err(
                "use Coconut's type syntax '{new}' rather than '{old}' (add '# NOQA' to suppress)".format(
                    new=" ".join(new.split()),
                    old=" ".join(old.split()),
                ),
                original,
                loc,
                endpoint=endpoint,
                # (only for code that's on one line, since the code between lines in brackets isn't kept as it was)
                suggestion=(old, new) if "\n" not in old and non_syntactic_newline not in original[loc:endpoint] else None,
            )

    def run_final_checks(self, original, keep_state=False):
        """Run post-parsing checks to raise any necessary errors/warnings."""
        self.check_other_language_operators(original)
        self.check_annotation_typing_forms(original)
        # only check for unused imports/etc. if we're not keeping state accross parses
        if not keep_state:
            # (as with pyflakes, imports of names in __all__ are exports rather than unused, and so are imports
            #  of dunders like __version__ or __doc__, which are about the module itself)
            exported_names = self.get_all_names(original)
            string_annotation_names = None
            for name, info in self.name_info.items():
                if info["imported"] and not info["referenced"] and name not in exported_names and not (name.startswith("__") and name.endswith("__")):
                    # (names used only in string annotations, as in 'def f() -> "Node"', are used too)
                    if string_annotation_names is None:
                        string_annotation_names = self.get_string_annotation_names(original)
                    if name in string_annotation_names:
                        continue
                    # always pass an endpoint, since otherwise it'll be the end of the file, since we've finished parsing
                    for loc in info["imported"]:
                        # (a NOQA comment on the first line of the import also counts, and imports like
                        #  'from a import b as b' are explicit re-exports)
                        if self.has_noqa_comment(original, loc) or loc in info["reexported"]:
                            continue
                        name_loc, name_endpoint = self.find_imported_name(original, loc, name)
                        if name in self.operators:
                            message = "found unused import of custom operator '" + self.unmangle_custom_ops(name) + "'"
                        else:
                            message = "found unused import " + repr(self.reformat(name, ignore_errors=True))
                        self.strict_err_or_warn(message, original, name_loc, noqa_able=True, endpoint=name_endpoint)
            found_calls = defaultdict(int)
            for name, call, loc, composed in self.pipe_into_calls:
                # (only if the built-in isn't shadowed: names are also recorded as assigned where the parser tried them
                #  as, e.g., lambda parameters, but those are places they're referenced, unlike real assignments)
                info = self.name_info.get(name)
                if info is None or not (info["imported"] or info["assigned"] - info["referenced"]):
                    # (the pipes in a pipeline, and the functions in a composition, are checked in order,
                    #  so this is the found_calls[name, loc]-th one)
                    call_loc, call_endpoint, call_source = self.find_pipe_into_call(original, loc, name, found_calls[name, loc])
                    found_calls[name, loc] += 1
                    if call_source is None:
                        call_loc, call_endpoint, call_source = loc, False, self.reformat(call, ignore_errors=True)
                    self.warn_pipe_into_call(original, call_loc, name, call_source, composed, endpoint=call_endpoint)
        self.pipe_into_calls = []

    def check_other_language_operators(self, original):
        """Warn on operators from other languages that are valid Coconut with a different meaning: a '.' with spaces
        around it, as in 'f . g' (function composition in Haskell, but attribute access here), and '++' between two
        expressions, as in 'xs ++ ys' (concatenation in Haskell, but '+' followed by unary '+' here), and '<-' between
        two names, as in '[x * 2 | x <- xs]' (iteration in Haskell, but '<' followed by unary '-' here), and Haskell's
        operator sections '(+ 1)' and '(* 2)'."""
        for spaced_dot_match in self.spaced_dot_regex.finditer(original):
            first, second = spaced_dot_match.group(1), spaced_dot_match.group(3)
            if first in all_keywords or second in all_keywords:
                continue
            dot_loc = spaced_dot_match.start(2) + spaced_dot_match.group(2).index(".")
            self.strict_err_or_warn(
                (
                    "found '.' with spaces around it, which accesses an attribute, as in '{first}.{second}' (to compose"
                    + " functions, use '..', as in '{first} .. {second}')"
                ).format(first=first if first[0] not in ")]}" else "(...)", second=second),
                original,
                dot_loc,
                noqa_able=True,
                endpoint=dot_loc + 1,
                suggestion=(".", ".."),
            )
        for double_plus_match in self.double_plus_regex.finditer(original):
            plus_loc = double_plus_match.start(2) + double_plus_match.group(2).index("++")
            self.strict_err_or_warn(
                "found '++', which is '+' followed by unary '+' (to add or concatenate, use '+', as in 'xs + ys')",
                original,
                plus_loc,
                noqa_able=True,
                endpoint=plus_loc + 2,
                suggestion=("++", "+"),
            )
        for unary_section_match in self.unary_section_regex.finditer(original):
            op, operand = unary_section_match.group(1)[0], unary_section_match.group(1)[1:].strip()
            # ('(+1)' can be a number, as in '(-1) if neg else (+1)', so only where a function goes: as an argument, or
            #  piped into or composed)
            if op == "+" and not re.search(r"(?:[(,]|\|\**>|\.\.\**>?|<\**\.\.)[ \t\x0c]*\Z", original[:unary_section_match.start()]):
                continue
            self.strict_err_or_warn(
                (
                    "found '({op} {operand})', which {does} (for an operator section, use '(. {op} {operand})')"
                ).format(
                    op=op,
                    operand=operand,
                    does="is unary '+' applied to '" + operand + "'" if op == "+" else "unpacks '" + operand + "' into a tuple",
                ),
                original,
                unary_section_match.start(),
                noqa_able=True,
                endpoint=unary_section_match.end(),
                suggestion=(unary_section_match.group(0), "(. " + op + " " + operand + ")"),
            )
        for left_arrow_match in self.left_arrow_regex.finditer(original):
            first, second = left_arrow_match.group(1), left_arrow_match.group(3)
            if first in all_keywords or second in all_keywords:
                continue
            arrow_loc = left_arrow_match.start(2) + left_arrow_match.group(2).index("<-")
            self.strict_err_or_warn(
                (
                    "found '<-', which is '<' followed by unary '-', as in '{first} < -{second}' (to loop over '{second}',"
                    + " use 'for {first} in {second}', as in '[f({first}) for {first} in {second}]')"
                ).format(first=first, second=second),
                original,
                arrow_loc,
                noqa_able=True,
                endpoint=arrow_loc + 2,
            )

    def pickle_cache(self, original, cache_path, include_incremental=True, include_stale=False):
        """Pickle the pyparsing cache for original to cache_path.

        Stale incremental cache items (ones loaded from cache_path that parsing original didn't use) are left out unless
        include_stale, which is for when parsing original failed, since the next parse of original needs them to tell how
        far parsing got (see get_highest_parse_loc).

        The loaded items that parsing original reused are included too when the file has changed since they were saved,
        so that the cache keeps covering the whole file after each edit, rather than just what was parsed again."""
        internal_assert(all_parse_elements is not None, "pickle_cache requires cPyparsing")
        if not save_new_cache_items:
            logger.log("Skipping saving cache items due to environment variable.")
            return

        validation_dict = {} if cache_validation_info else None

        # incremental cache
        pickleable_cache_items = []
        if ParserElement._incrementalEnabled and include_incremental:
            all_cache_items = get_cache_items_for(original, only_useful=True, exclude_stale=not include_stale)
            if self.cache_file_original is not None and self.cache_file_original != original:
                # (the items for original take precedence over the reused items for the same lookups, though they're
                #  only ever made where no reused item applies)
                all_cache_items = unique_cache_items(
                    all_cache_items,
                    get_cache_items_reused_from(self.cache_file_original, original, include_stale=include_stale),
                )
            # note that exclude_stale is fine here because that means it was never used,
            #  since _parseIncremental sets usefullness to True when a cache item is used
            for lookup, value in all_cache_items:
                if incremental_mode_cache_size is not None and len(pickleable_cache_items) > incremental_mode_cache_size:
                    logger.log(
                        "Got too large incremental cache: "
                        + str(len(get_pyparsing_cache())) + " > " + str(incremental_mode_cache_size)
                    )
                    break
                if len(pickleable_cache_items) >= incremental_cache_limit:
                    break
                loc = lookup[_lookup_loc]
                # only include cache items that aren't at the start or end, since those
                #  are the only ones that parseIncremental will reuse
                if 0 < loc < len(original) - 1:
                    elem = lookup[0]
                    identifier = parse_elem_to_identifier(elem, validation_dict)
                    pickleable_lookup = (identifier,) + lookup[1:]
                    internal_assert(value[_value_exc_loc_or_ret] is True or isinstance(value[_value_exc_loc_or_ret], int), "cache must be dehybridized before pickling", value[_value_exc_loc_or_ret])
                    pickleable_cache_items.append((pickleable_lookup, value))

        # adaptive cache
        all_adaptive_items = []
        for wkref in MatchAny.all_match_anys:
            match_any = wkref()
            if match_any is not None and match_any.adaptive_usage is not None:
                identifier = parse_elem_to_identifier(match_any, validation_dict)
                match_any.expr_order.sort(key=lambda i: (-match_any.adaptive_usage[i], i))
                all_adaptive_items.append((identifier, (match_any.adaptive_usage, match_any.expr_order)))
                logger.log("Caching adaptive item:", match_any, (match_any.adaptive_usage, match_any.expr_order))

        # computation graph cache
        computation_graph_cache_items = []
        for (call_site_name, grammar_elem), cache in self.computation_graph_caches.items():
            identifier = parse_elem_to_identifier(grammar_elem, validation_dict)
            computation_graph_cache_items.append(((call_site_name, identifier), cache))

        logger.log("Saving {num_inc} incremental, {num_adapt} adaptive, and {num_comp_graph} computation graph cache items to {cache_path!r}.".format(
            num_inc=len(pickleable_cache_items),
            num_adapt=len(all_adaptive_items),
            num_comp_graph=sum(len(cache) for _, cache in computation_graph_cache_items) if computation_graph_cache_items else 0,
            cache_path=cache_path,
        ))
        pickle_info_obj = {
            "VERSION": VERSION,
            "pyparsing_version": pyparsing_version,
            "validation_dict": validation_dict,
            "pickleable_cache_items": pickleable_cache_items,
            "all_adaptive_items": all_adaptive_items,
            "computation_graph_cache_items": computation_graph_cache_items,
        }
        try:
            with CombineToNode.enable_pickling(validation_dict):
                with univ_open(cache_path, "wb") as pickle_file:
                    pickle.dump(pickle_info_obj, pickle_file, protocol=pickle.HIGHEST_PROTOCOL)
        except Exception:
            logger.log_exc()
            return False
        else:
            return True
        finally:
            # clear the packrat cache when we're done so we don't interfere with anything else happening in this process
            clear_packrat_cache(force=True)

    def unpickle_cache(self, cache_path):
        """Unpickle and load the given incremental cache file."""
        internal_assert(all_parse_elements is not None, "unpickle_cache requires cPyparsing")

        if not os.path.exists(cache_path):
            return False
        try:
            with univ_open(cache_path, "rb") as pickle_file:
                pickle_info_obj = pickle.load(pickle_file)
        except Exception:
            logger.log_exc()
            return False
        if (
            pickle_info_obj["VERSION"] != VERSION
            or pickle_info_obj["pyparsing_version"] != pyparsing_version
        ):
            return False

        # unpack pickle_info_obj
        validation_dict = pickle_info_obj["validation_dict"]

        # if the grammar has changed (e.g. during development), the cache is invalid
        if not validate_parse_elem_identifiers(validation_dict):
            logger.log("Ignoring incremental cache with inconsistent grammar:", cache_path)
            return False
        if ParserElement._incrementalEnabled:
            pickleable_cache_items = pickle_info_obj["pickleable_cache_items"]
        else:
            pickleable_cache_items = []
        all_adaptive_items = pickle_info_obj["all_adaptive_items"]
        computation_graph_cache_items = pickle_info_obj["computation_graph_cache_items"]

        # incremental cache
        new_cache_items = []
        for pickleable_lookup, value in pickleable_cache_items:
            maybe_elem = identifier_to_parse_elem(pickleable_lookup[0], validation_dict)
            if maybe_elem is not None:
                internal_assert(value[_value_exc_loc_or_ret] is True or isinstance(value[_value_exc_loc_or_ret], int), "attempting to unpickle hybrid cache item", value[_value_exc_loc_or_ret])
                # (every item is for the same text, which pickling only stores once, though incremental parsing
                #  might already know it by another string object, e.g. if it's parsed the file before in this process)
                if self.cache_file_original is None:
                    self.cache_file_original = same_incremental_text(pickleable_lookup[_lookup_orig])
                lookup = (maybe_elem,) + pickleable_lookup[1:]
                if lookup[_lookup_orig] is not self.cache_file_original:
                    lookup = lookup[:_lookup_orig] + (self.cache_file_original,) + lookup[_lookup_orig + 1:]
                usefullness = value[-1][0]
                internal_assert(usefullness, "loaded useless cache item", (lookup, value))
                stale_value = value[:-1] + ([usefullness + 1],)
                new_cache_items.append((lookup, stale_value))
        add_packrat_cache_items(new_cache_items)
        # the items are for the text the file was before (or still is), which incremental parsing only reuses items for
        #  if it knows about it, as it does for every text it's parsed
        if self.cache_file_original is not None:
            add_incremental_text(self.cache_file_original)

        # adaptive cache
        for identifier, (adaptive_usage, expr_order) in all_adaptive_items:
            maybe_elem = identifier_to_parse_elem(identifier, validation_dict)
            if maybe_elem is not None:
                maybe_elem.adaptive_usage = adaptive_usage
                maybe_elem.expr_order = expr_order

        max_cache_size = min(
            incremental_mode_cache_size or float("inf"),
            incremental_cache_limit or float("inf"),
        )
        if max_cache_size != float("inf"):
            pickleable_cache_items = pickleable_cache_items[-max_cache_size:]

        # computation graph cache
        for (call_site_name, identifier), cache in computation_graph_cache_items:
            maybe_elem = identifier_to_parse_elem(identifier, validation_dict)
            if maybe_elem is not None:
                self.computation_graph_caches[(call_site_name, maybe_elem)].update(cache)

        num_inc = len(pickleable_cache_items)
        num_adapt = len(all_adaptive_items)
        num_comp_graph = sum(len(cache) for _, cache in computation_graph_cache_items) if computation_graph_cache_items else 0
        return num_inc, num_adapt, num_comp_graph

    def load_cache_for(self, inputstring, codepath):
        """Load cache_path (for the given inputstring and filename)."""
        if not SUPPORTS_INCREMENTAL:
            raise CoconutException("the parsing cache requires cPyparsing (run '{python} -m pip install --upgrade cPyparsing' to fix)".format(python=sys.executable))
        filename = os.path.basename(codepath)
        self.cache_file_original = None

        if len(inputstring) < disable_incremental_for_len:
            incremental_enabled = enable_incremental_parsing(reason="input length")
            if incremental_enabled:
                incremental_info = "incremental parsing mode enabled due to len == {input_len} < {max_len}".format(
                    input_len=len(inputstring),
                    max_len=disable_incremental_for_len,
                )
            else:
                incremental_info = "failed to enable incremental parsing mode"
        else:
            disable_incremental_parsing()
            incremental_enabled = False
            incremental_info = "not using incremental parsing mode due to len == {input_len} >= {max_len}".format(
                input_len=len(inputstring),
                max_len=disable_incremental_for_len,
            )

        if (
            # only load the cache if we're using anything that makes use of it
            incremental_enabled
            or use_adaptive_any_of
            or use_line_by_line_parser
        ):
            cache_path = get_cache_path(codepath)
            did_load_cache = self.unpickle_cache(cache_path)
            if did_load_cache:
                num_inc, num_adapt, num_comp_graph = did_load_cache
                logger.log("Loaded {num_inc} incremental, {num_adapt} adaptive, and {num_comp_graph} computation graph cache items for {filename!r} ({incremental_info}).".format(
                    num_inc=num_inc,
                    num_adapt=num_adapt,
                    num_comp_graph=num_comp_graph,
                    filename=filename,
                    incremental_info=incremental_info,
                ))
            else:
                logger.log("Failed to load cache for {filename!r} from {cache_path!r} ({incremental_info}).".format(
                    filename=filename,
                    cache_path=cache_path,
                    incremental_info=incremental_info,
                ))
                if incremental_enabled and not Compiler.shown_populating_cache_warning:
                    Compiler.shown_populating_cache_warning = True
                    logger.warn("Populating initial parsing cache (initial compilation may take a while; pass --no-cache to disable)...")
        else:
            cache_path = None
            logger.log("Declined to load cache for {filename!r} ({incremental_info}).".format(
                filename=filename,
                incremental_info=incremental_info,
            ))

        return cache_path, incremental_enabled

    def cached_parse(self, call_site_name, parser, text, **kwargs):
        """Call cached_parse using self.computation_graph_caches."""
        return cached_parse(self.computation_graph_caches[(call_site_name, parser)], parser, text, **kwargs)

    def cached_try_parse(self, call_site_name, parser, text, **kwargs):
        """Call cached_try_parse using self.computation_graph_caches."""
        return cached_try_parse(self.computation_graph_caches[(call_site_name, parser)], parser, text, **kwargs)

    def cached_does_parse(self, call_site_name, parser, text, **kwargs):
        """Call cached_does_parse using self.computation_graph_caches."""
        return cached_does_parse(self.computation_graph_caches[(call_site_name, parser)], parser, text, **kwargs)

    def cached_parse_where(self, call_site_name, parser, text, **kwargs):
        """Call cached_parse_where using self.computation_graph_caches."""
        return cached_parse_where(self.computation_graph_caches[(call_site_name, parser)], parser, text, **kwargs)

    def cached_match_in(self, call_site_name, parser, text, **kwargs):
        """Call cached_match_in using self.computation_graph_caches."""
        return cached_match_in(self.computation_graph_caches[(call_site_name, parser)], parser, text, **kwargs)

    def parse_line_by_line(self, init_parser, line_parser, original):
        """Apply init_parser then line_parser repeatedly."""
        if not USE_COMPUTATION_GRAPH:
            raise CoconutException("line-by-line parsing not supported", extra="run 'pip install --upgrade cPyparsing' to fix")
        with ComputationNode.using_overrides():
            ComputationNode.override_original = original
            out_parts = []
            init = True
            cur_loc = 0
            while cur_loc < len(original):
                self.remaining_original = original[cur_loc:]
                ComputationNode.add_to_loc = cur_loc
                parser = init_parser if init else line_parser
                results = self.cached_parse(
                    "parse_line_by_line",
                    parser,
                    self.remaining_original,
                    inner=False,
                    cache_prefixes=True,
                )
                if len(results) == 1:
                    got_loc, = results
                else:
                    got, got_loc = results
                    out_parts.append(got)
                got_loc = int(got_loc)
                internal_assert(got_loc >= cur_loc and (init or got_loc > cur_loc), "invalid line by line parse", (cur_loc, got_loc, results), extra=lambda: "in: " + repr(self.remaining_original.split("\n", 1)[0]))
                cur_loc = got_loc
                init = False
        return "".join(out_parts)

    def get_file_directives(self, inputstring, codepath=None):
        """Get the compiler attributes to set from the "# coconut: <flags>" directives in the comments at the top of the given code."""
        directives = {}
        for ln, line in enumerate(inputstring.splitlines(), 1):
            stripped = line.strip()
            if not stripped:
                continue
            if not stripped.startswith("#"):
                break
            match = self.file_directive_regex.match(stripped)
            if match is None:
                continue
            for flag in match.group(1).split():
                if flag in deprecated_file_directive_flags:
                    new_flag = deprecated_file_directive_flags[flag]
                    logger.warn_err(CoconutSyntaxWarning(
                        "deprecated flag " + repr(flag) + " in '# coconut:' file directive (use " + repr(new_flag) + " instead)",
                        line,
                        line.index(flag),
                        ln,
                        filename=None if codepath is None else os.path.basename(codepath),
                    ))
                    flag = new_flag
                if flag not in file_directive_flags:
                    raise CoconutSyntaxError(
                        "unsupported flag " + repr(flag) + " in '# coconut:' file directive",
                        line,
                        line.index(flag),
                        ln,
                        extra="supported flags are " + ", ".join(file_directive_flags),
                        filename=None if codepath is None else os.path.basename(codepath),
                    )
                attr, value = file_directive_flags[flag]
                directives[attr] = value
        return directives

    @contextmanager
    def using_file_directives(self, inputstring, codepath=None):
        """Apply the "# coconut: <flags>" directives at the top of the given code while compiling it."""
        directives = self.get_file_directives(inputstring, codepath)
        if not directives:
            yield
            return
        logger.log("Using file directives:", directives)
        old_values = dict((attr, getattr(self, attr)) for attr in directives)
        try:
            for attr, value in directives.items():
                setattr(self, attr, value)
            yield
        finally:
            for attr, value in old_values.items():
                setattr(self, attr, value)

    def parse(
        self,
        inputstring,
        parser,
        preargs,
        postargs,
        streamline=True,
        keep_state=False,
        codepath=None,
        use_cache=None,
        destpath=None,
    ):
        """Use the parser to parse the inputstring with appropriate setup and teardown.

        If codepath and destpath are given, the header says where the source is relative to the compiled file
        (which tracebacks use to show the Coconut source that each line of compiled code came from)."""
        # (as in Python, a UTF-8 byte order mark at the start of the code is ignored)
        if inputstring.startswith(byte_order_mark):
            inputstring = inputstring[len(byte_order_mark):]
        if use_cache is None:
            use_cache = USE_CACHE
        use_cache = use_cache and codepath is not None
        with self.parsing(keep_state, codepath), self.using_file_directives(inputstring, codepath):
            # (rather than code from the interpreter, a notebook, etc., which use the value of the last statement, or, as in
            #  a file with '# %%' cells, of the last one in each cell)
            self.compiling_whole_file = preargs.get("nl_at_eof_check", False) and "# %%" not in inputstring
            self.parsing_xonsh = parser is self.xonsh_parser or parser is self.xonsh_exec_parser
            self.header_source_path = get_source_path_from(codepath, destpath)
            self.source_reserved_names = frozenset(
                part
                for found in reserved_name_regex.findall(inputstring)
                for part in reserved_name_parts(found)
            )
            if streamline:
                self.streamline(parser, inputstring)
            # unpickling must happen after streamlining and must occur in the
            #  compiler so that it happens in the same process as compilation
            if use_cache:
                cache_path, incremental_enabled = self.load_cache_for(inputstring, codepath)
            else:
                cache_path = None
            pre_procd = parsed = None
            parsed_whole_text = False
            try:
                with logger.gather_parsing_stats():
                    try:
                        pre_procd = self.pre(inputstring, keep_state=keep_state, **preargs)
                        # handle module-level scope
                        with self.add_to_parsing_context({
                            # (where the interpreter, which keeps state, knows the names its earlier input defined)
                            "scope": self.get_empty_scope(inner=keep_state and self.interpreter_names is None),
                        }):
                            if isinstance(parser, tuple):
                                init_parser, line_parser = parser
                                parsed = self.parse_line_by_line(init_parser, line_parser, pre_procd)
                            else:
                                pre_procd = same_incremental_text(pre_procd)
                                # (only the cache file needs to leave out what parsing the same text before cached
                                #  that this parse doesn't reuse)
                                mark_cache_stale_for(pre_procd, mark_stale=cache_path is not None)
                                parsed_whole_text = True
                                parsed = parse(parser, pre_procd, inner=False)
                            # (before the scope's callbacks run, which are for checks that need every name to be known)
                            self.done_parsing = True
                        out = self.post(parsed, keep_state=keep_state, **postargs)
                        if keep_state:
                            self.remember_module_names(pre_procd)
                    except ParseBaseException as err:
                        raise self.make_parse_err(err)
                    except CoconutDeferredSyntaxError as err:
                        internal_assert(pre_procd is not None, "invalid deferred syntax error in pre-processing", err)
                        raise self.make_syntax_err(err, pre_procd, after_parsing=parsed is not None)
                    # RuntimeError, not RecursionError, for Python < 3.5
                    except (RecursionError if PY35 else RuntimeError) as err:
                        raise CoconutException(
                            str(err), extra="try again with --recursion-limit greater than the current "
                            + str(sys.getrecursionlimit()) + " (you may also need to increase --stack-size)",
                        )
            finally:
                remove_failures_not_to_reuse()
                if cache_path is not None and pre_procd is not None:
                    self.pickle_cache(pre_procd, cache_path, include_incremental=incremental_enabled, include_stale=parsed is None)
                self.cache_file_original = None
                if parsed_whole_text:
                    forget_old_incremental_texts(pre_procd, succeeded=parsed is not None)
            self.run_final_checks(pre_procd, keep_state)
        return out

# end: COMPILER
# -----------------------------------------------------------------------------------------------------------------------
# PROCESSORS:
# -----------------------------------------------------------------------------------------------------------------------

    def prepare(self, inputstring, strip=False, nl_at_eof_check=False, **kwargs):
        """Prepare a string for processing."""
        kept_lines = tuple(literal_lines(inputstring))
        # save the original source lines for error locations (but not when parsing inner code)
        if self.outer_ln is None:
            self.original_lines = kept_lines
        if nl_at_eof_check and inputstring and not inputstring.endswith("\n"):
            end_index = len(inputstring) - 1 if inputstring else 0
            self.strict_err("missing new line at end of file", inputstring, end_index)
        self.num_lines = len(kept_lines)
        if self.keep_lines:
            self.kept_lines = kept_lines
        inputstring = "\n".join(kept_lines)
        if strip:
            inputstring = inputstring.strip()
        return inputstring

    def wrap_str_hold(self, hold):
        """Wrap a string hold from str_proc."""
        if hold["type"] == "string":
            return self.wrap_str(hold["contents"], hold["start"])
        elif hold["type"] == "f string":
            return self.wrap_f_str(hold["start"], hold["str_parts"], hold["exprs"])
        else:
            raise CoconutInternalException("invalid str_proc hold type", hold["type"])

    def str_hold_contents(self, hold, append=None):
        """Get the contents of a string hold from str_proc."""
        if hold["type"] == "string":
            if append is not None:
                hold["contents"] += append
            return hold["contents"]
        elif hold["type"] == "f string":
            if append is not None:
                hold["str_parts"][-1] += append
            return hold["str_parts"][-1]
        else:
            raise CoconutInternalException("invalid str_proc hold type", hold["type"])

    # (which mean something else once the source has been processed; the rest of reserved_compiler_symbols are Coconut syntax)
    marker_char_regex = lazy_compile_regex("[" + "".join(sym for sym in reserved_compiler_symbols if len(sym) == 1 and ord(sym) >= 128) + "]")

    def marker_chars_proc(self, code, original, loc):
        """Process code from the source (without strings or comments), starting at loc, that might have characters in it that the
        compiler uses as its own markers. They're only valid in xonsh commands, where letters that aren't used in the source
        stand in for them until name_chars_repl."""
        if self.parsing_xonsh:
            return self.marker_char_regex.sub(lambda match: self.get_name_char_sub(match.group()), code)
        match = self.marker_char_regex.search(code)
        if match is not None:
            raise self.make_err(CoconutParseError, char_message(match.group()), original, loc + match.start(), reformat=False)
        return code

    def str_proc(self, inputstring, check_markers=True, **kwargs):
        """Process strings and comments."""
        # (these are rare, so find out whether there are any at once)
        has_markers = check_markers and self.marker_char_regex.search(inputstring) is not None
        out = []
        found = None  # store of characters that might be the start of a string
        hold = None  # dictionary of information on the string/comment we're currently in
        skips = self.copy_skips()

        i = 0
        while i <= len(inputstring):
            try:
                c = inputstring[i]
            except IndexError:
                internal_assert(i == len(inputstring), "invalid index in str_proc", (inputstring, i))
                c = "\n"

            if hold is not None:
                internal_assert(found is None, "str_proc error, got both hold and found", (hold, found))
                if hold["type"] == "comment":
                    if c == "\n":
                        out += [self.wrap_comment(hold["comment"]), c]
                        hold = None
                    else:
                        # (going one character at a time takes a long time, so skip to the end of the comment)
                        comment_end = inputstring.find("\n", i)
                        if comment_end == -1:
                            comment_end = len(inputstring)
                        hold["comment"] += inputstring[i:comment_end]
                        i = comment_end - 1

                else:
                    if hold["type"] == "string":
                        is_f = False
                    elif hold["type"] == "f string":
                        is_f = True
                    else:
                        raise CoconutInternalException("invalid str_proc string hold type", hold["type"])
                    done = False  # whether the string is finished
                    rerun = False  # whether we want to rerun the loop with the same i next iteration

                    # if we're inside an f string expr
                    if hold.get("in_expr", False):
                        internal_assert(is_f, "in_expr should only be for f string holds, not", hold)
                        # (only getting the rest of the text, which takes a long time in a long file, if it might be parsed)
                        remaining_text = inputstring[i:] if c in str_chars or c in "}:!" or c.isspace() else None
                        if c == "#":
                            # comments are allowed in f string exprs (PEP 701), and quotes in them don't start strings
                            comment_end = inputstring.find("\n", i)
                            if comment_end == -1:
                                comment_end = len(inputstring)
                            hold["exprs"][-1] += inputstring[i:comment_end]
                            i = comment_end - 1
                            str_start = None
                        elif remaining_text is None:
                            str_start = None
                        else:
                            str_start, str_stop = self.cached_parse_where("str_proc", self.string_start, remaining_text, cache_prefixes=True)
                        if c == "#":
                            pass
                        elif str_start is not None:  # str_start >= 0; if > 0 means there is whitespace before the string
                            hold["exprs"][-1] += remaining_text[:str_stop]
                            # add any skips from where we're fast-forwarding (except don't include c since we handle that below)
                            for j in range(1, str_stop):
                                if inputstring[i + j] == "\n":
                                    skips = addskip(skips, self.adjust(lineno(i + j, inputstring)))
                            i += str_stop - 1
                        elif hold["paren_level"] < 0:
                            hold["paren_level"] += paren_change(c)
                            hold["exprs"][-1] += c
                        elif hold["paren_level"] > 0:
                            raise self.make_err(CoconutSyntaxError, "imbalanced parentheses in format string expression", inputstring, i, reformat=False)
                        elif remaining_text is not None and self.cached_does_parse("str_proc", self.end_f_str_expr, remaining_text, cache_prefixes=True):
                            hold["in_expr"] = False
                            hold["str_parts"].append(c)
                        else:
                            hold["paren_level"] += paren_change(c)
                            hold["exprs"][-1] += c

                    # if we might be at the end of the string
                    elif hold["stop"] is not None:
                        if c == hold["start"][0]:
                            hold["stop"] += c
                        elif len(hold["stop"]) > len(hold["start"]):
                            raise self.make_err(CoconutSyntaxError, "invalid number of closing " + repr(hold["start"][0]) + "s", inputstring, i, reformat=False)
                        elif hold["stop"] == hold["start"]:
                            done = True
                            rerun = True
                        else:
                            self.str_hold_contents(hold, append=hold["stop"])
                            hold["stop"] = None
                            rerun = True

                    # if we might be at the start of an f string expr
                    elif hold.get("saw_brace", False):
                        internal_assert(is_f, "saw_brace should only be for f string holds, not", hold)
                        hold["saw_brace"] = False
                        field_depth = next_f_str_field_depth(hold["field_depth"], self.str_hold_contents(hold), hold["raw"])
                        # (as in Python, there aren't any escaped braces in format specs)
                        if c == "{" and field_depth == 1:
                            self.str_hold_contents(hold, append=c)
                        elif c == "}":
                            raise self.make_err(CoconutSyntaxError, "empty expression in format string", inputstring, i, reformat=False)
                        else:
                            hold["in_expr"] = True
                            hold["field_depth"] = field_depth
                            hold["exprs"].append("")
                            rerun = True

                    # (in non-raw strings, \N{...} is a named unicode escape, not a replacement field)
                    elif is_f and c == "{" and not (
                        not hold["raw"]
                        and self.str_hold_contents(hold).endswith("\\N")
                        and count_end(self.str_hold_contents(hold)[:-1], "\\") % 2 == 1
                    ):
                        hold["saw_brace"] = True
                        self.str_hold_contents(hold, append=c)
                    # backslashes should escape quotes, but nothing else
                    elif count_end(self.str_hold_contents(hold), "\\") % 2 == 1:
                        self.str_hold_contents(hold, append=c)
                    elif c == hold["start"]:
                        done = True
                    elif c == hold["start"][0]:
                        hold["stop"] = c
                    else:
                        if c != "\\" and c != "\n":
                            # (going one character at a time takes a long time, so skip past what's just part of the string)
                            contents_end = self.str_contents_regex.match(inputstring, i + 1).end()
                            c = inputstring[i:contents_end]
                            i = contents_end - 1
                        self.str_hold_contents(hold, append=c)

                    if rerun:
                        i -= 1

                    # wrap the string if it's complete
                    if done:
                        if is_f:
                            # handle dangling detections
                            if hold["saw_brace"]:
                                raise self.make_err(CoconutSyntaxError, "format string ends with unescaped brace (escape by doubling to '{{')", inputstring, i, reformat=False)
                            if hold["in_expr"]:
                                raise self.make_err(CoconutSyntaxError, "imbalanced braces in format string (escape braces by doubling to '{{' and '}}')", inputstring, i, reformat=False)
                        out.append(self.wrap_str_hold(hold))
                        hold = None
                    # add a line skip if c is inside the string (not done) and we wont be seeing this c again (not rerun)
                    elif not rerun and c == "\n":
                        if not hold.get("in_expr", False) and len(hold["start"]) == 1:
                            # (a backslash right before the linebreak continues the string onto the next line)
                            contents = self.str_hold_contents(hold)
                            if not contents.endswith("\n") or count_end(contents[:-1], "\\") % 2 != 1:
                                raise self.make_err(CoconutSyntaxError, "linebreak in non-multi-line string", inputstring, i, reformat=False)
                        skips = addskip(skips, self.adjust(lineno(i, inputstring)))

            elif found is not None:

                # determine if we're at the start of a string
                #  (num_quotes is how many quotes the string starts with, which for
                #  an empty string is two, even though its hold's start is one quote)
                num_quotes = len(found)
                if c == found[0] and len(found) < 3:
                    found += c
                elif len(found) == 1:  # found == "_"
                    hold = {
                        "start": found,
                        "stop": None,
                        "contents": ""
                    }
                    found = None
                    i -= 1
                elif len(found) == 2:  # found == "__"
                    # empty string; will be wrapped immediately below
                    hold = {
                        "start": found[0],
                        "stop": found[-1],
                    }
                    found = None
                    i -= 1
                else:  # found == "___"
                    internal_assert(len(found) == 3, "invalid number of string starts", found)
                    hold = {
                        "start": found,
                        "stop": None,
                    }
                    found = None
                    i -= 1

                # start the string hold if we're at the start of a string
                if hold is not None:
                    # (where its first quote is, for the error if nothing closes it)
                    hold["loc"] = i - num_quotes + 1
                    is_f_check_str = inputstring[clip(i - num_quotes + 1 - self.start_f_str_regex_len, min=0): i - num_quotes + 1]
                    is_f = self.start_f_str_regex.search(is_f_check_str)
                    if is_f:
                        hold.update({
                            "type": "f string",
                            "raw": "r" in is_f.group(0).lower(),
                            "str_parts": [""],
                            "exprs": [],
                            # the depth of the last replacement field (see next_f_str_field_depth)
                            "field_depth": 0,
                            "saw_brace": False,
                            "in_expr": False,
                            "paren_level": 0,
                        })
                    else:
                        hold.update({
                            "type": "string",
                            "contents": "",
                        })
                    if hold["stop"]:  # empty string; wrap immediately
                        out.append(self.wrap_str_hold(hold))
                        hold = None

            elif c == "#":
                hold = {
                    "type": "comment",
                    "comment": "",
                }
            elif c in str_chars:
                found = c
            else:
                if i < len(inputstring):
                    # (going one character at a time takes a long time, so skip to where a string or comment might start)
                    code_end = self.code_before_str_regex.match(inputstring, i + 1).end()
                    c = inputstring[i:code_end]
                    if has_markers:
                        c = self.marker_chars_proc(c, inputstring, i)
                    i = code_end - 1
                out.append(c)
            i += 1

        if hold is not None and "loc" in hold:
            # (pointing at where the string starts, since its end is the end of the input)
            raise self.make_err(
                CoconutSyntaxError,
                "unclosed string (nothing closes the " + hold["start"] + " here)",
                inputstring,
                hold["loc"],
                endpoint=hold["loc"] + len(hold["start"]),
            )
        if hold is not None or found is not None:
            raise self.make_err(CoconutSyntaxError, "unclosed string", inputstring, i, reformat=False)

        self.set_skips(skips)
        return "".join(out)

    def passthrough_proc(self, inputstring, **kwargs):
        """Process python passthroughs."""
        # passthroughs are rare, so short-circuit if we know there are none
        if "\\" not in inputstring:
            return inputstring + "\n"

        out = []
        found = None  # store of characters that might be the start of a passthrough
        hold = None  # the contents of the passthrough so far
        count = None  # current parenthetical level (num closes - num opens)
        multiline = None  # if in a passthrough, is it a multiline passthrough
        skips = self.copy_skips()

        for i, c in enumerate(append_it(inputstring, "\n")):
            if hold is not None:
                # we specify that we only care about parens, not brackets or braces
                count += paren_change(c, opens="(", closes=")")
                if count >= 0 and c == hold:
                    # the indentation that the passthrough's later lines are relative to
                    line_start = inputstring.rfind("\n", 0, i - len(found)) + 1
                    line = inputstring[line_start:]
                    source_indent = line[:len(line) - len(line.lstrip(" \t"))]
                    out.append(self.wrap_passthrough(found, multiline, source_indent=source_indent))
                    self.user_passthrough = True
                    self.passthrough_names.update(word_regex.findall(found))
                    found = None
                    hold = None
                    count = None
                    multiline = None
                else:
                    if c == "\n":
                        skips = addskip(skips, self.adjust(lineno(i, inputstring)))
                    found += c
            elif found:
                if c == "\\":
                    found = ""
                    hold = "\n"
                    count = 0
                    multiline = False
                elif c == "(":
                    found = ""
                    hold = ")"
                    count = -1
                    multiline = True
                else:
                    out += ["\\", c]
                    found = None
            elif c == "\\":
                found = True
            else:
                out.append(c)

        if hold is not None or found is not None:
            raise self.make_err(CoconutSyntaxError, "unclosed passthrough", inputstring, i)

        self.set_skips(skips)
        return "".join(out)

    def declare_operator(self, op, raw_line, ln, keep_state=False):
        """Declare op, from the given line, as a custom operator, returning its name."""
        def operator_err(message, **kwargs):
            return self.make_err(CoconutSyntaxError, message, raw_line, ln=self.adjust(ln), endpoint=False, **kwargs)
        if op in all_keywords:
            raise operator_err("cannot redefine keyword " + repr(op))
        if op.isdigit():
            raise operator_err("cannot redefine number " + repr(op))
        if self.existing_operator_regex.match(op):
            raise operator_err("cannot redefine existing operator " + repr(op))
        # (strings and code passthroughs have already been replaced with references to them)
        ref_match = self.hidden_code_regex.search(op)
        if ref_match:
            wrap_char, index = ref_match.groups()
            if wrap_char == strwrapper:
                reftype, ref = self.get_ref(None, index)
                strchar = ref[0] if reftype == "f_str" else ref[1]
                ref_repr = "'\"'" if strchar.startswith('"') else '"\'"'
            else:
                ref_repr = "'\\\\'" if wrap_char == "\\\\" else "'\\('"
                ref_repr += ", which starts a code passthrough"
            raise operator_err("invalid custom operator", extra="cannot contain " + ref_repr)
        for sym in reserved_compiler_symbols + reserved_command_symbols:
            if sym in op:
                raise operator_err("invalid custom operator", extra="cannot contain " + ascii(sym))
        op_name = custom_op_var
        for c in op:
            op_name += "_U" + hex(ord(c))[2:]
        # if we're keeping state, then we're at the interpreter, so to support reevaluation
        #  (which the interpreter often does), we need to allow repeated operator declarations
        if not keep_state and op_name in self.operators:
            raise operator_err("custom operator already declared")
        self.operators.append(op_name)
        # (every replacement keeps all the whitespace around the operator, so that the code, when it's shown with the
        #  operators' names turned back into the operators, as in an error message, is the code as it was written)
        self.operator_repl_table.append((
            op,
            compile_regex(r"\((\s*)" + re.escape(op) + r"(\s*)\)"),
            "in parens",
            op_name,
        ))
        any_delimiter = r"|".join(re.escape(sym) for sym in delimiter_symbols)
        # in-place version (x <op>= y), unless <op>= is already an operator (e.g. for !, since != is)
        if not self.existing_operator_regex.match(op + "="):
            self.operator_repl_table.append((
                op,
                compile_regex(r"(^|\s|(?<!\\)\b|" + any_delimiter + r")" + re.escape(op) + r"=(?!=)"),
                ("in-place", op_name + "_U" + hex(ord("="))[2:]),
                "`" + op_name + "`=",
            ))
        self.operator_repl_table.append((
            op,
            compile_regex(r"(^|\s|(?<!\\)\b|" + any_delimiter + r")" + re.escape(op) + r"(?=\s|\b|$|" + any_delimiter + r")"),
            "prepend group 1",
            "`" + op_name + "`",
        ))
        return op_name

    def replace_operators(self, code):
        """Replace the uses of declared custom operators in the given code with their names."""
        for op, repl, repl_type, repl_to in self.operator_repl_table:
            if op not in code:  # (which is a lot faster to check than looking for repl)
                continue
            if repl_type == "in parens":
                def sub_func(match):
                    return "(" + match.group(1) + repl_to + match.group(2) + ")"
            elif repl_type == "prepend group 1":
                def sub_func(match):
                    return match.group(1) + repl_to
            elif isinstance(repl_type, tuple) and repl_type[0] == "in-place":
                # if <op>= was itself declared as an operator, that takes precedence
                if repl_type[1] in self.operators:
                    continue

                def sub_func(match):
                    return match.group(1) + repl_to
            else:
                raise CoconutInternalException("invalid operator_repl_table repl_type", repl_type)
            code = repl.sub(sub_func, code)
        return code

    imported_as_regex = lazy_compile_regex(r"[ \t]+as\b")

    def operator_proc(self, inputstring, keep_state=False, **kwargs):
        """Process custom operator definitions."""
        out = []
        skips = self.copy_skips()
        import_finder = OperatorImportFinder()
        for i, raw_line in enumerate(literal_lines(inputstring, keep_newlines=True)):
            ln = i + 1
            base_line = rem_comment(raw_line)
            stripped_line = base_line.lstrip()

            in_import_parens = import_finder.in_parens_of is not None and stripped_line != base_line
            # (each 'operator <op>' that a from import imports, which is never valid Python)
            imported_ops = import_finder.find(base_line)

            # 'operator <op>' on a line of its own
            op = None
            if not in_import_parens:
                op = self.cached_try_parse("operator_proc", self.operator_stmt, stripped_line)
            #  (whitespace, just the word operator, or a backslash continuation means it's not
            #  an operator declaration (e.g. it's something like "operator = 1" instead)
            if op is not None:
                op = op.strip()
                if not op or op.endswith("\\") or self.whitespace_regex.search(op):
                    op = None

            if op is not None:
                if stripped_line != base_line:
                    raise self.make_err(CoconutSyntaxError, "operator declaration statement only allowed at top level", raw_line, ln=self.adjust(ln), endpoint=False)
                self.declare_operator(op, raw_line, ln, keep_state)
                skips = addskip(skips, self.adjust(ln))
            else:
                # (the line is kept as written, with just the imported operators replaced by their names, so that comments on
                #  it like NOQA still apply and so that error messages, which show names as their operators, show it)
                replaced_to = 0
                for module, at_top_level, op_match in imported_ops:
                    def import_err(message):
                        return self.make_err(
                            CoconutSyntaxError,
                            message.format(import_stmt="from {module} import operator {op}".format(
                                module=module,
                                op=self.reformat(op_match.group(1), ignore_errors=True),
                            )),
                            raw_line,
                            op_match.start(),
                            ln=self.adjust(ln),
                            endpoint=op_match.end(),
                        )
                    if not at_top_level:
                        raise import_err("custom operators can only be imported at the start of a top-level line, as in '{import_stmt}'")
                    if self.imported_as_regex.match(base_line, op_match.end()):
                        raise import_err("custom operators can't be imported with 'as' (use '{import_stmt}')")
                    out += [raw_line[replaced_to:op_match.start(1)], self.declare_operator(op_match.group(1), raw_line, ln, keep_state)]
                    replaced_to = op_match.end(1)
                # (what's before the operators can only be the rest of the import)
                out.append(self.replace_operators(raw_line[replaced_to:]))

        self.set_skips(skips)
        return "".join(out)

    def get_name_char_sub(self, c):
        """Get the letter that name_chars_proc replaces the given character with, which is one that isn't in the source."""
        name_char_sub = self.name_char_subs.get(c)
        if name_char_sub is None:
            # (these are the syllables of the Yi script, starting from one that depends on only the character, so that the
            #  same one is usually used for it everywhere)
            first_sub, num_subs = 0xa000, 1165
            for i in range(num_subs):
                name_char_sub = chr(first_sub + (ord(c) + i) % num_subs)
                if name_char_sub not in self.replaced_name_chars and not any(name_char_sub in line for line in self.original_lines):
                    break
            else:
                raise CoconutInternalException("ran out of letters to replace characters in names with")
            self.name_char_subs[c] = name_char_sub
            self.replaced_name_chars[name_char_sub] = c
        return name_char_sub

    def name_chars_proc(self, inputstring, **kwargs):
        """Replace the characters in names that \\w doesn't match (such as the vowel signs of Hindi and Thai, or a combining
        accent) with letters that aren't used in the source until name_chars_repl, so that \\w matches every character of a
        name. Each is replaced with a single letter, so locations stay the same."""
        name_chars = "".join(sorted(c for c in set(inputstring) if is_nonword_name_char(c)))
        if not name_chars:
            return inputstring
        name_chars_regex = compile_regex(r"(?:(?<=\w)|(?=[" + nonword_name_start_chars + r"]))[" + name_chars + r"]+")
        return name_chars_regex.sub(lambda match: "".join(self.get_name_char_sub(c) for c in match.group()), inputstring)

    def restore_name_chars(self, code):
        """Turn what name_chars_proc replaced characters in names with back into those characters."""
        for name_char_sub, c in self.replaced_name_chars.items():
            code = code.replace(name_char_sub, c)
        return code

    def name_chars_repl(self, inputstring, reformatting=False, **kwargs):
        """Undo name_chars_proc."""
        # (the code of an inner expression, as in an f-string, is only part of the code being compiled, which still needs
        #  its names to be the same as in the rest of it)
        if self.outer_ln is not None and not reformatting:
            return inputstring
        return self.restore_name_chars(inputstring)

    def leading_whitespace(self, inputstring, ln=None):
        """Get leading whitespace (of line ln)."""
        leading_ws = []
        warned = False
        for i, c in enumerate(inputstring):
            if c in legal_indent_chars:
                leading_ws.append(c)
            else:
                break
            if self.indchar is None:
                self.indchar = c
            # (only once per line)
            elif c != self.indchar and not warned:
                self.strict_err_or_warn("found mixing of tabs and spaces", inputstring, i, ln=ln, endpoint=i + 1)
                warned = True
        return "".join(leading_ws)

    def ind_proc(self, inputstring, **kwargs):
        """Process indentation and ensure balanced parentheses."""
        lines = tuple(literal_lines(inputstring))
        new = []  # new lines
        current = None  # indentation level of previous line
        levels = []  # indentation levels of all previous blocks, newest at end
        skips = self.copy_skips()

        # [(open_char, line, col_ind, adj_ln, line_id) at which the open was seen, oldest to newest]
        opens = []
        # indentation levels at which a return/raise/break/continue statement has ended the current block
        terminal_indents = set()
        # (line number, line) for each of the lines that new[-1] is made of
        continued_lines = []
        # split_comment(new[-1]), kept up to date as lines are joined onto new[-1] (or None to recompute it),
        #  since splitting all of new[-1] again for each line of a long bracketed expression would be quadratic
        last_split = None

        for ln in range(1, len(lines) + 1):  # ln is 1-indexed
            line = lines[ln - 1]  # lines is 0-indexed
            line_rstrip = line.rstrip()
            if line != line_rstrip:
                # (a line of just form feeds is a page break, which PEP 8 allows, rather than trailing whitespace)
                if line.strip("\x0c"):
                    self.strict_err("found trailing whitespace", line, len(line), self.adjust(ln))
                line = line_rstrip
            if last_split is None and new:
                last_split = split_comment(new[-1])
            last_line, last_comment = last_split if new else (None, None)

            if not line or line.lstrip().startswith("#"):  # blank line or comment
                if opens:  # inside parens
                    skips = addskip(skips, self.adjust(ln))
                else:
                    new.append(line)
                    last_split = None
                    continued_lines = []
            elif last_line is not None and last_line.endswith("\\"):  # backslash line continuation
                self.strict_err("found backslash continuation (use parenthetical continuation instead)", new[-1], len(last_line) - 1, self.adjust(ln - 1), endpoint=len(last_line))
                skips = addskip(skips, self.adjust(ln))
                line_base, line_comment = split_comment(line)
                last_split = (last_line[:-1] + non_syntactic_newline + line_base, line_comment + last_comment)
                new[-1] = last_split[0] + last_split[1]
                self.add_continued_line(continued_lines, self.adjust(ln), line)
            elif opens:  # inside parens
                skips = addskip(skips, self.adjust(ln))
                line_base, line_comment = split_comment(line)
                last_split = (last_line + non_syntactic_newline + line_base, line_comment + last_comment)
                new[-1] = last_split[0] + last_split[1]
                self.add_continued_line(continued_lines, self.adjust(ln), line)
            else:
                # (as in Python, the indentation starts after any form feed at the start of the line)
                line = line[line.rfind("\x0c", 0, len(line) - len(line.lstrip())) + 1:]
                continued_lines = [(self.adjust(ln), line)]
                check = self.leading_whitespace(line, self.adjust(ln))
                if self.strict:
                    terminal_indents = self.check_unreachable(line, check, ln, terminal_indents)
                if current is None:
                    if check:
                        raise self.make_err(CoconutSyntaxError, "illegal initial indent", line, 0, self.adjust(ln))
                    else:
                        current = ""
                elif current == check:
                    pass
                elif check in levels:  # dedent
                    point = levels.index(check) + 1
                    line = closeindent * (len(levels[point:]) + 1) + line
                    levels = levels[:point]
                    current = levels.pop()
                elif check.startswith(current):  # indent, since current != check
                    levels.append(current)
                    current = check
                    line = openindent + line
                else:
                    message = "illegal dedent to unused indentation level"
                    # (as when the previous line is indented with a tab and this one with spaces)
                    if any((c in check) != (c in current) for c in legal_indent_chars if c in check + current) and current and check:
                        message = (
                            "inconsistent use of tabs and spaces in indentation (this line's indentation isn't the same"
                            + " as any enclosing block's, since one uses tabs where the other uses spaces)"
                        )
                    raise self.make_err(CoconutSyntaxError, message, line, 0, self.adjust(ln), endpoint=len(check))
                new.append(line)
                last_split = None

            # handle parentheses/brackets/braces
            line_id = object()
            for i, c in enumerate(line):
                if c in open_chars:
                    opens.append((c, line, i, self.adjust(len(new)), line_id))
                elif c in close_chars:
                    if not opens:
                        raise self.make_err(CoconutSyntaxError, "unmatched close " + repr(c), line, i, self.adjust(len(new)))
                    open_char, _, open_col_ind, _, open_line_id = opens.pop()
                    if c != close_char_for(open_char):
                        if open_line_id is line_id:
                            err_kwargs = {"loc": open_col_ind, "endpoint": i}
                        else:
                            err_kwargs = {"loc": i}
                        raise self.make_err(
                            CoconutSyntaxError,
                            "mismatched open " + repr(open_char) + " and close " + repr(c),
                            original=line,
                            ln=self.adjust(len(new)),
                            **err_kwargs
                        ).set_formatting(point_to_endpoint=True)

        self.set_skips(skips)
        if new:
            last_line = rem_comment(new[-1])
            if last_line.endswith("\\"):
                raise self.make_err(CoconutSyntaxError, "illegal final backslash continuation", new[-1], len(last_line), self.adjust(len(new)))
        for open_char, open_line, open_col_ind, open_adj_ln, _ in opens:
            raise self.make_err(CoconutSyntaxError, "unclosed open " + repr(open_char), open_line, open_col_ind, open_adj_ln)
        new.append(closeindent * len(levels))
        return "\n".join(new)

    def add_continued_line(self, continued_lines, ln, line):
        """Record that the statement on the given lines continues on the given line."""
        if continued_lines:
            self.continued_lines[continued_lines[0][0]] = continued_lines
            continued_lines.append((ln, line))

    def check_unreachable(self, line, indent, ln, terminal_indents):
        """Raise an error on a statement that comes after a return, raise, break, or continue
        statement at the same indentation level, which can never run. Returns the new terminal_indents.
        (Based on the unreachable code detection nae3x designed in #904.)"""
        # blocks deeper than this line have ended (and so have any blocks that this line starts a new one of)
        terminal_indents = set(ind for ind in terminal_indents if len(ind) <= len(indent))
        if indent in terminal_indents:
            # return x followed by a bare yield is the standard way to make a function a generator, and a where: is part of the return
            if self.generator_idiom_regex.match(line, len(indent)) or self.match_expr_where_regex.match(line, len(indent)):
                return terminal_indents
            terminal_indents.discard(indent)
            comment = self.reformat(" ".join(self.comment_marker_regex.findall(line)), ignore_errors=True)
            if not self.noqa_regex.search(comment):
                self.strict_err(
                    "found unreachable code after a return, raise, break, or continue statement (add '# NOQA' to suppress)",
                    line,
                    len(indent),
                    self.adjust(ln),
                )
        if self.terminal_stmt_regex.match(line, len(indent)):
            terminal_indents.add(indent)
        return terminal_indents

    @property
    def tabideal(self):
        """Local tabideal."""
        return 1 if self.minify else tabideal

    def reind_proc(self, inputstring, ignore_errors=False, **kwargs):
        """Add back indentation."""
        out_lines = []
        level = 0

        is_fake = False
        for next_line_is_real, line in literal_lines(inputstring, True, yield_next_line_is_real=True):
            line, comment = split_comment(line.strip())

            indent, line = split_leading_indent(line)
            level += ind_change(indent)
            if level < 0:
                if not ignore_errors:
                    logger.log_lambda(lambda: "failed to reindent:\n" + repr(inputstring) + "\nat line:\n" + line)
                    complain("negative indentation level: " + repr(level))
                level = 0

            if line:
                line = " " * self.tabideal * (level + int(is_fake)) + line

            line, indent = split_trailing_indent(line)
            level += ind_change(indent)

            # handle indentation markers interleaved with comment/endline markers
            comment, change_in_level = rem_and_count_indents(comment)
            level += change_in_level
            if level < 0:
                if not ignore_errors:
                    logger.log_lambda(lambda: "failed to reindent:\n" + repr(inputstring) + "\nat line:\n" + line)
                    complain("negative interleaved indentation level: " + repr(level))
                level = 0

            line = (line + comment).rstrip()
            out_lines.append(line)

            is_fake = not next_line_is_real

        if not ignore_errors and level != 0:
            logger.log_lambda(lambda: "failed to reindent:\n" + inputstring)
            complain("non-zero final indentation level: " + repr(level))
        return "\n".join(out_lines)

    def ln_comment(self, ln):
        """Get an end line comment."""
        # CoconutInternalExceptions should always be caught and complained here
        if self.keep_lines:
            internal_assert(
                # keep this as a lambda to prevent it from breaking release builds
                lambda: 1 <= ln <= len(self.kept_lines) + 2,
                "out of bounds line number",
                ln,
                "not in range [1, " + str(len(self.kept_lines) + 2) + "]",
            )
            if ln >= len(self.kept_lines) + 1:  # trim too large
                lni = -1
            else:
                lni = ln - 1

        # line number must be at start of comment for extract_line_num_from_comment
        if self.line_numbers and self.keep_lines:
            if self.minify:
                comment = str(ln) + " " + self.kept_lines[lni]
            else:
                comment = str(ln) + ": " + self.kept_lines[lni]
        elif self.keep_lines:
            if self.minify:
                comment = self.kept_lines[lni]
            else:
                comment = " " + self.kept_lines[lni]
        elif self.line_numbers:
            if self.minify:
                comment = str(ln)
            else:
                comment = str(ln) + " (line in Coconut source)"
        else:
            return ""

        if self.keep_lines:
            # the kept line's own type comment (e.g. a type: ignore) is added to the compiled line separately, and MyPy 2.5+
            #  reads type comments anywhere in a comment and doesn't allow more than one on a line, so make sure that type
            #  checkers don't see the copy (the # is only there because it could also be the kept line that starts with type:)
            comment = type_comment_start_regex.sub(r"#\1type :", "#" + comment)[1:]

        return self.wrap_comment(comment)

    def endline_repl(self, inputstring, reformatting=False, ignore_errors=False, **kwargs):
        """Add end of line comments."""
        # first, figure out which source line each line came from
        lines_with_src_lns = []  # (line, source line number or None, whether the line had a line number)
        ln = 1  # line number in pre-processed original
        for line in literal_lines(inputstring):
            add_one_to_ln = False
            src_ln = None
            has_wrapped_ln = False
            try:

                # extract line number information
                lnwrapper_split = line.split(lnwrapper)
                has_wrapped_ln = len(lnwrapper_split) > 1
                if has_wrapped_ln:
                    line = lnwrapper_split.pop(0).rstrip()
                    for ln_str in lnwrapper_split:
                        internal_assert(ln_str.endswith(unwrapper), "invalid wrapped line number in", line)
                        new_ln = int(ln_str[:-1])
                        # note that it is possible for this to decrease the line number,
                        #  since there are circumstances where the compiler will reorder lines
                        ln = new_ln
                        add_one_to_ln = True

                src_ln = self.adjust(ln)

            except CoconutInternalException as err:
                if not ignore_errors:
                    complain(err)

            lines_with_src_lns.append((line, src_ln, has_wrapped_ln))
            if add_one_to_ln and ln <= self.num_lines - 1:
                ln += 1

        # then add comments based on source line number
        #  (a blank line only gets its source line's comments if that source line didn't compile to anything
        #  else, since otherwise e.g. a type: ignore could end up on a line of its own)
        src_lns_with_content = set(src_ln for line, src_ln, has_wrapped_ln in lines_with_src_lns if line.strip())
        src_lns_with_blank_comments = set()
        out_lines = []
        split_lines = {}
        if self.line_numbers and not reformatting and self.continued_lines:
            split_lines = self.split_by_source_line(lines_with_src_lns)
        for i, (line, src_ln, has_wrapped_ln) in enumerate(lines_with_src_lns):
            if i in split_lines:
                out_lines += split_lines[i]
                continue
            if src_ln is not None:
                try:
                    # (lines that are just generated comments, e.g. a function's type comment, don't need the source line's comments)
                    if (not reformatting or has_wrapped_ln) and not line.lstrip().startswith("#"):
                        if line.strip() or (src_ln not in src_lns_with_content and src_ln not in src_lns_with_blank_comments):
                            comments = self.comments_to_add_to(line, self.comments[src_ln])
                            if comments and not line.strip():
                                src_lns_with_blank_comments.add(src_ln)
                            line += " ".join(comments)
                    if not reformatting and line.rstrip() and not line.lstrip().startswith("#"):
                        line += self.ln_comment(src_ln)
                except CoconutInternalException as err:
                    if not ignore_errors:
                        complain(err)
            out_lines.append(line)
        return "\n".join(out_lines)

    def split_by_source_line(self, lines_with_src_lns):
        """Split the lines of compiled code of each statement that spans several lines of source, inside of their brackets, such
        that each part is on a line of its own with the number of the line of source that it came from (see expression_lines).
        Returns {index of the line: [line, ...]} (with their comments) for the lines that that changes."""
        line_inds_of = defaultdict(list)
        for i, (line, src_ln, _) in enumerate(lines_with_src_lns):
            if src_ln in self.continued_lines and line.strip():
                line_inds_of[src_ln].append(i)
        out = {}
        for first_ln, line_inds in line_inds_of.items():
            # (comments on the statement that say something about the line that they're on, like type: ignore, have to stay on
            #  the same line as all of it)
            comment_markers = ["#" + index + unwrapper for comment in self.comments[first_ln] for index in comment_marker_regex.findall(comment)]
            if any(statement_comment_regex.search(self.get_ref("comment", marker[1:-1])) for marker in comment_markers):
                continue
            src_lns, src_lines = zip(*self.continued_lines[first_ln])
            code_lines = [lines_with_src_lns[i][0] for i in line_inds]
            split_lines = SourceStatement(src_lines, self.string_origins, self.inline_f_str_exprs).split_lines(code_lines)
            for i, line, parts in zip(line_inds, code_lines, split_lines):
                if len(parts) > 1 or parts[0][1] != 0:
                    out[i] = self.join_split_line(line, parts, src_lns, src_lines, comment_markers)
        return out

    def join_split_line(self, line, parts, src_lns, src_lines, comment_markers):
        """Get the lines that the given line of compiled code becomes when it's split into the given parts (see SourceStatement)."""
        # put the comments on each line of the source on the first part that came from it (or else at the end)
        comments_on = defaultdict(list)
        part_line_inds = [line_ind for _, line_ind in parts]
        for comment_marker in comment_markers:
            for part_ind, line_ind in enumerate(part_line_inds):
                if comment_marker in src_lines[line_ind]:
                    break
            else:
                part_ind = len(parts) - 1
            comments_on[part_ind].append(comment_marker)

        line_indent = line[:len(line) - len(line.lstrip())]
        out = []
        for i, (part, line_ind) in enumerate(parts):
            if i:
                # (indented as in the source, but always by at least one level)
                indent = max(get_indent_width(src_lines[line_ind]) - get_indent_width(src_lines[0]), tabideal)
                part = line_indent + " " * (indent * self.tabideal // tabideal) + part
            out.append(part + " ".join(comments_on[i]) + self.ln_comment(src_lns[line_ind]))
        return out

    def base_passthrough_repl(self, inputstring, wrap_char, ignore_errors=False, show_passthroughs=False, **kwargs):
        """Add back passthroughs, as they were written if show_passthroughs."""
        # this gets called a lot but passthroughs are rare, so short-circuit if we know there are none
        if wrap_char not in inputstring:
            return inputstring

        out = []
        index = None
        is_line = False  # whether it's a passthrough of the rest of the line (which starts with two wrap_chars in the source)
        for c in append_it(inputstring, None):
            try:

                if index is not None:
                    if c is not None and c in nums:
                        index += c
                    elif c == wrap_char and not index:
                        is_line = True
                    elif c == unwrapper and index:
                        ref = self.get_ref("passthrough", index)
                        if show_passthroughs and wrap_char == "\\":
                            ref = self.show_passthrough(ref, is_line)
                        elif isinstance(ref, tuple) and ref[1] is None:
                            ref, _, _ = ref
                        elif isinstance(ref, tuple):
                            # reindent the passthrough's later lines to match the
                            #  indentation of the compiled line it's now on
                            text, source_indent = ref
                            compiled_line = "".join(out).rsplit("\n", 1)[-1]
                            compiled_indent = compiled_line[:len(compiled_line) - len(compiled_line.lstrip(" \t"))]
                            lines = text.split("\n")
                            ref = "\n".join(
                                [lines[0]] + [
                                    compiled_indent + line[len(source_indent):] if line.startswith(source_indent) else line
                                    for line in lines[1:]
                                ],
                            )
                        out.append(ref)
                        index = None
                    else:
                        out += [wrap_char, index]
                        if c is not None:
                            out.append(c)
                        index = None
                elif c is not None:
                    if c == wrap_char:
                        index = ""
                        is_line = False
                    else:
                        out.append(c)

            except CoconutInternalException as err:
                if not ignore_errors:
                    complain(err)
                if index is not None:
                    out += [wrap_char, index]
                    index = None
                if c is not None:
                    out.append(c)

        return "".join(out)

    comment_marker_regex = lazy_compile_regex(r"#[0-9]+" + unwrapper)

    def str_repl(self, inputstring, reformatting=False, ignore_errors=False, **kwargs):
        """Add back strings and comments."""
        out = []
        comment = None
        string = None

        for i, c in enumerate(append_it(inputstring, None)):
            try:

                if comment is not None:
                    if c is not None and c in nums:
                        comment += c
                    elif c == unwrapper and comment:
                        ref = self.get_ref("comment", comment)
                        if out and not out[-1].endswith("\n"):
                            out[-1] = out[-1].rstrip(" ")
                            if not self.minify:
                                out[-1] += "  "  # put two spaces before comment
                        out += ["#", ref]
                        comment = None
                    else:
                        raise CoconutInternalException("invalid comment marker in", getline(i, inputstring))
                elif string is not None:
                    if c is not None and c in nums:
                        string += c
                    elif c == unwrapper and string:
                        text, strchar = self.get_str_ref(string)
                        out += [strchar, text, strchar]
                        string = None
                    else:
                        raise CoconutInternalException("invalid string marker in", getline(i, inputstring))
                elif c is not None:
                    # a '#' that doesn't start a comment marker is a literal '#' (e.g. in a
                    #  string in a passthrough, as with f"{'#' + x}" on targets below 3.12)
                    if c == "#" and self.comment_marker_regex.match(inputstring, i):
                        comment = ""
                    elif c == strwrapper:
                        string = ""
                    else:
                        out.append(c)

            except CoconutInternalException as err:
                if not ignore_errors:
                    complain(err)
                if comment is not None:
                    internal_assert(string is None, "invalid detection of string and comment markers in", inputstring)
                    out += ["#", comment]
                    comment = None
                if string is not None:
                    out += [strwrapper, string]
                    string = None
                if c is not None:
                    out.append(c)

        return "".join(out)

    def split_docstring(self, block):
        """Split a code block into a docstring and a body."""
        try:
            first_line, rest_of_lines = block.split("\n", 1)
        except ValueError:
            pass
        else:
            raw_first_line = split_leading_trailing_indent(rem_comment(first_line))[1]
            if self.cached_match_in("split_docstring", self.just_a_string, raw_first_line, inner=True):
                return first_line, rest_of_lines
        return None, block

    def tre_return_handle(self, func_name, func_args, func_store, mock_var, always_mock, self_name, rebinds_self, original, loc, tokens):
        """Handler for tre_return_grammar."""
        args = ", ".join(tokens)
        # (the arguments that func_args are rebound to: for a method whose tail call of itself rebinds its first argument too,
        #  those of calling the function with self_name first, which is what the method bound to self_name does)
        rebind_args = self_name + (", " + args if args else "") if rebinds_self else args

        # for a method, look up self.method once, and check that it's still the method, bound to self
        if self_name is None:
            func_ref = func_name
            pre_check = ""
            tre_check = func_name + " is " + func_store
            check_errs = "_coconut.NameError"
        else:
            func_ref = self.get_temp_var("tre_method", loc)
            pre_check = func_ref + " = " + self_name + "." + func_name + "\n"
            # (MyPy sees self.method as a function, without __func__ or __self__, but the rest of the line is generated, and
            #  the ignore isn't needed where MyPy doesn't check the method, or sees self.method as Any; func_store is declared
            #  for type checkers by method_tre_stores_code, since MyPy doesn't see a global statement in a class body)
            tre_check = (
                func_ref + ".__func__ is " + func_store + " and " + func_ref + ".__self__ is " + self_name
                + self.wrap_comment(" type: ignore[attr-defined, union-attr, unused-ignore]")
            )
            check_errs = "(_coconut.NameError, _coconut.AttributeError)"

        # we have to use func_ref not func_store here since we use
        #  this when we fail to verify that func_ref is func_store
        if self.no_tco:
            tco_recurse = "return " + func_ref + "(" + args + ")"
        else:
            tco_recurse = "return _coconut_tail_call_of(" + func_ref + ")(" + args + ")"

        if func_args == rebind_args:
            tre_recurse = "continue"
        # the arguments can only be rebound directly if they're exactly the function's positional arguments; anything else
        #  (defaults, keyword or starred arguments, or the wrong number of arguments, which has to raise a TypeError) goes
        #  through the mock, which binds the arguments the way the function does
        elif always_mock or not is_plain_positional_args(rebind_args, len(func_args.split(",")) if func_args else 0):
            tre_recurse = (tuple_str_of_str(func_args) + " = " if func_args else "") + mock_var + "(" + rebind_args + ")" + "\ncontinue"
        else:
            tre_recurse = tuple_str_of_str(func_args) + " = " + tuple_str_of_str(rebind_args) + "\ncontinue"

        tre_check_var = self.get_temp_var("tre_check", loc)
        return pre_check + handle_indentation(
            """
try:
    {tre_check_var} = {tre_check}
except {check_errs}:
    {tre_check_var} = False
if {tre_check_var}:
    {tre_recurse}
else:
    {tco_recurse}
            """,
            add_newline=True,
        ).format(
            tre_check_var=tre_check_var,
            tre_check=tre_check,
            check_errs=check_errs,
            tre_recurse=tre_recurse,
            tco_recurse=tco_recurse,
        )

    tre_return_handle.trim_arity = False  # fixes pypy issue

    def tre_return_grammar(self, func_name, func_args, func_store, mock_var, always_mock=False, self_name=None, rebinds_self=False):
        """Generate grammar element that matches a string which is just a TRE return statement
        (of a call to func_name, or of self_name.func_name if self_name is given, for methods).

        The arguments of the call are bound with mock_var if always_mock or they aren't just the function's
        positional arguments. If rebinds_self, func_args include the method's first argument, which they're
        rebound to self_name along with the rest (as for a pattern-matching method, which takes its first argument
        as one of *args); otherwise, a method's first argument isn't one of func_args."""
        if self_name is None:
            func_ref = base_keyword(func_name)
        else:
            func_ref = base_keyword(self_name) + self.dot + base_keyword(func_name)
        # (a call written as a pipe or an infix call, as in 'return x |> f', is compiled to '(f)(x)')
        self.tre_func_name <<= (func_ref | self.lparen + func_ref + self.rparen).suppress()
        return StartOfStrGrammar(attach(
            self.tre_return_base,
            partial(self.tre_return_handle, func_name, func_args, func_store, mock_var, always_mock, self_name, rebinds_self),
        ))

    def tre_transform(self, tre_return_grammar, text):
        """Transform the TRE return statement in text with tre_return_grammar (from tre_return_grammar).

        That's parsed with a packrat cache of its own, since what tre_return_grammar matches depends on the function that
        tre_func_name was last set to match, which the packrat cache wouldn't tell apart (tre_func_name is the same
        grammar element whatever function it matches), so that incremental parsing, which keeps its cache across parses
        (and, for a line of code, reuses it for that line wherever it is), would reuse the failure of a return statement
        that calls one function to match TRE for another (in the same file, or in another parse of it) for a function
        that it does call (e.g. 'return f(x)' in a function named f after a method named f with the same line, which
        can't be TRE for the method, since it doesn't call it on its first argument), and since the grammar elements
        that tre_return_grammar makes for each function are made again for each compile, its cache items could never
        be reused by another compile anyway, but would be kept for as long as the cache is."""
        with isolated_packrat_cache():
            return self.post_transform(tre_return_grammar, text)

    def detect_is_gen(self, raw_lines):
        """Determine if the given function code is for a generator."""
        level = 0  # indentation level
        func_until_level = None  # whether inside of an inner function

        # normalize_indent_markers is required for func_until_level to work
        for line in normalize_indent_markers(raw_lines):
            indent, line, dedent = split_leading_trailing_indent(line)

            level += ind_change(indent)

            # update func_until_level
            if func_until_level is not None and level <= func_until_level:
                func_until_level = None

            # detect inner functions
            if func_until_level is None and self.def_regex.match(line):
                func_until_level = level

            # search for yields if not in an inner function or lambda
            if func_until_level is None:
                shown_line = self.with_f_str_exprs(line)
                if (
                    any(not in_lambda(shown_line, match.start(), body_only=True) for match in self.yield_regex.finditer(shown_line))
                    # yield from in async generators on 3.5
                    or self.async_generator_yield_from_regex.search(shown_line)
                ):
                    return True

            level += ind_change(dedent)

        return False

    def tail_call_refs(self, expr, tre_return_grammar, self_ref_regex):
        """Get the indices, among the function's references to itself in the given (compiled) expression that it returns,
        of the ones that are tail calls (whether or not tail recursion elimination was done on them)."""
        op, pieces = split_tail_expr(expr)
        none_aware_lambda = split_none_aware_lambda(expr)
        if none_aware_lambda is not None:
            return self.tail_call_refs(none_aware_lambda[0], tre_return_grammar, self_ref_regex)
        elif op is None:
            return set([0]) if self.tre_transform(tre_return_grammar, "return " + expr) is not None else set()
        tail_calls = set()
        num_refs = 0
        for i, piece in enumerate(pieces):
            if i == len(pieces) - 1 or op == "if" and i == 0:
                tail_calls.update(num_refs + ref_ind for ref_ind in self.tail_call_refs(piece, tre_return_grammar, self_ref_regex))
            num_refs += len(self_ref_regex.findall(piece))
        return tail_calls

    def early_return_code(self, original, loc, expr, if_true):
        """Get the code that returns the value of the given (compiled) operand of an or (if if_true) or an and (otherwise) if
        that's what the or or and evaluates to, and whether the code needs a temporary variable for it."""
        op, pieces = split_tail_expr(expr)
        if op == "if":
            if_true_expr, cond, if_false_expr = pieces
            if_true_code, if_true_needs_temp_var = self.early_return_code(original, loc, if_true_expr, if_true)
            if_false_code, if_false_needs_temp_var = self.early_return_code(original, loc, if_false_expr, if_true)
            return block_code("if " + cond, if_true_code) + block_code("else", if_false_code), if_true_needs_temp_var or if_false_needs_temp_var
        elif op is not None and (op == "or") is if_true:
            # (as for 'a or b' in '(a or b) or c')
            codes, need_temp_vars = zip(*[self.early_return_code(original, loc, piece, if_true) for piece in pieces])
            return "".join(codes), any(need_temp_vars)
        elif op is not None:
            # (as for 'a and b' in 'a and b or c', which can only be true, and thus b, if a is true)
            cond = (" " + op + " ").join(pieces[:-1])
            code, needs_temp_var = self.early_return_code(original, loc, pieces[-1], if_true)
            return block_code("if " + (cond if if_true else "not (" + cond + ")"), code), needs_temp_var
        inner_expr = strip_enclosing_parens(expr)
        # (other than a name with a global or nonlocal statement, which could be reassigned in between testing it and returning it)
        if plain_name_regex.match(inner_expr) and self.is_independent_expr(original, inner_expr):
            return block_code("if " + (inner_expr if if_true else "not " + inner_expr), "return " + inner_expr), False
        elif is_bool_expr(inner_expr):
            if if_true:
                cond = inner_expr
            elif inner_expr.startswith("not"):
                cond = assert_remove_prefix(inner_expr, "not").strip()
            else:
                cond = "not (" + inner_expr + ")"
            return block_code("if " + cond, "return " + str(if_true)), False
        else:
            temp_var = self.get_temp_var("tail_operand", loc)
            return temp_var + " = " + expr + "\n" + block_code("if " + (temp_var if if_true else "not " + temp_var), "return " + temp_var), True

    def transform_returns(self, original, loc, raw_lines, tre_return_grammar=None, is_async=False, is_gen=False, self_ref_regex=None, name_targets=None):
        """Apply TCO, TRE, async, and generator return universalization to the given function.

        name_targets, which is only needed for functions that aren't async or generators, is known_import_targets for it.

        Returns (func_code, whether TCO was done, whether TRE was done, whether a generator returns a value
        in a way that needs _coconut_returning_async_gen or _coconut_returning_gen, self_refs).

        If self_ref_regex, which matches the function's references to itself, is given (which requires tre_return_grammar),
        self_refs says what became of each of them, in order, as (where it is, its index among the references in its
        line, how many of those there are, whether it's called right there, and why it wasn't turned into a loop
        iteration, or None if it was): see recursive_ref_err for where and the reasons."""
        lines = []  # transformed lines
        tco = False  # whether tco was done
        tre = False  # whether tre was done
        gen_returns_value = False  # whether a generator returns a value in a way that needs a decorator
        level = 0  # indentation level
        disabled_until_level = None  # whether inside of a disabled block
        disabled_by = None  # the keyword of that block
        func_until_level = None  # whether inside of an inner function
        tre_stopped_by = None  # (what stopped TRE from being attempted from then on, its line number if known)
        self_refs = []  # see above
        last_ln = None  # the last line number seen
        attempt_tre = tre_return_grammar is not None  # whether to even attempt tre
        normal_func = not (is_async or is_gen)  # whether this is a normal function
        attempt_tco = normal_func and not self.no_tco  # whether to even attempt tco

        # sanity checks
        self.internal_assert(not (not normal_func and (attempt_tre or attempt_tco)), original, loc, "cannot tail call optimize async/generator functions")

        if (
            not normal_func
            # don't transform generator returns if they're supported
            and (not is_gen or self.target_info >= (3, 3))
            # don't transform async returns if they're supported
            and (not is_async or self.target_info >= (3, 5))
            # don't transform async generators if they're supported (including returning values from them)
            and (not (is_gen and is_async) or self.target_info >= (3, 16))
        ):
            func_code = "".join(raw_lines)
            return func_code, tco, tre, False, self_refs

        def tail_transform(base):
            """Apply TRE or TCO to the given return statement.
            Returns (the transformed statement, or None if neither applies, whether TRE was done)."""
            # (both only match return statements, so lines without 'return' in them, which most of a function's lines
            #  are, don't need to be parsed, unless parsing them could change the packrat cache)
            if "return" not in base and not packrat_cache_in_use():
                return None, False
            if attempt_tre:
                tre_base = self.tre_transform(tre_return_grammar, base)
                if tre_base is not None:
                    return tre_base, True
            if attempt_tco:
                # (what isn't tail call optimized because of its name only isn't if it's known to be what it's named after)
                tco_return = self.tco_return
                name_match = self.return_func_name_regex.match(base)
                if name_match:
                    name, is_attr = name_match.groups()
                    if (
                        name in (untcoable_modules if is_attr else shadowable_no_tco_funcs)
                        and not self.is_known_no_tco_func(name_targets, name, is_module=bool(is_attr))
                    ):
                        tco_return = self.shadowed_tco_return
                    # (classes can't return tail calls, so making a tail call of one would only call it from the same frame)
                    elif self.is_known_class(name_targets, name) and does_parse(self.return_name_call, base):
                        return None, False
                tco_base = self.post_transform(tco_return, base)
                if tco_base is not None:
                    return tco_base, False
            return None, False

        def tail_transform_expr(expr, num_refs, tre_ref_inds, is_inner=False):
            """Apply TRE or TCO to the tail calls in returning the given expression.

            num_refs is how many of the function's references to itself come before the expression in its line (if
            self_ref_regex), tre_ref_inds is the set to add the indices of those that TRE is done on to, and is_inner is
            whether the expression is part of an or, and, or None-aware operator that's being transformed.

            Returns (the transformed code, or None if there are no tail calls to transform, whether it needs a temporary
            variable for an operand of one of those, which type checkers shouldn't see)."""
            def hide_temp_var(code):
                """Have type checkers see the original expression, since they wouldn't narrow any types based on a temporary
                variable, or use the function's return type to infer the type of one."""
                return code if is_inner else block_code("if TYPE_CHECKING", "return " + expr) + block_code("else", code)

            # what None-aware operators compile to when they can't use an assignment expression to only evaluate x once,
            #  as in 'return (lambda _coconut_x: (f(n - 1) if _coconut_x is None else _coconut_x))(x())'
            none_aware_lambda = split_none_aware_lambda(expr)
            if none_aware_lambda is not None:
                body, value = none_aware_lambda
                body_code, _ = tail_transform_expr(body, num_refs, tre_ref_inds, is_inner=True)
                if body_code is None:
                    return None, False
                return hide_temp_var(none_coalesce_var + " = (" + value + ")\n" + body_code), is_inner

            op, pieces = split_tail_expr(expr)
            if op is None:
                new_base, did_tre = tail_transform("return " + expr)
                if did_tre:
                    tre_ref_inds.add(num_refs)
                return new_base, False

            # a conditional expression, or, or and with tail calls in it, as in 'return f(n - 1) if n else n' or
            #  'return not n or f(n - 1)', becomes if statements with a return for each value that it can have, so that those
            #  can be transformed (and since it's never a tail call itself, it's only transformed if it has any in it)
            last_num_refs = num_refs
            if self_ref_regex is not None:
                last_num_refs += sum(len(self_ref_regex.findall(piece)) for piece in pieces[:-1])
            last_code, needs_temp_var = tail_transform_expr(pieces[-1], last_num_refs, tre_ref_inds, is_inner or op != "if")
            if op == "if":
                if_true, cond, if_false = pieces
                if_true_code, if_true_needs_temp_var = tail_transform_expr(if_true, num_refs, tre_ref_inds, is_inner)
                if if_true_code is None and last_code is None:
                    return None, False
                code = block_code("if " + cond, if_true_code or "return " + if_true) + (last_code or "return " + if_false)
                return code, needs_temp_var or if_true_needs_temp_var
            if last_code is None:
                return None, False
            code = ""
            for operand in pieces[:-1]:
                operand_code, operand_needs_temp_var = self.early_return_code(original, loc, operand, if_true=op == "or")
                code += operand_code
                needs_temp_var = needs_temp_var or operand_needs_temp_var
            code += last_code
            if needs_temp_var:
                code = hide_temp_var(code)
            return code, needs_temp_var and is_inner

        # normalize_indent_markers is required for ..._until_level to work
        norm_lines = list(normalize_indent_markers(raw_lines))

        # the next line number after each line, to find the lines that have none of their own
        next_lns = []
        if self_ref_regex is not None:
            next_ln = None
            for line in reversed(norm_lines):
                next_lns.append(next_ln)
                ln_match = self.ln_number_regex.search(line)
                if ln_match:
                    next_ln = int(ln_match.group(1))
            next_lns.reverse()

        for line_ind, line in enumerate(norm_lines):
            indent, _body, dedent = split_leading_trailing_indent(line)
            base, comment = split_comment(_body)
            line_lns = self.ln_number_regex.findall(comment)
            prev_ln = last_ln
            line_ln = int(line_lns[0]) if line_lns else None
            if line_ln is not None:
                last_ln = line_ln
            tre_ref_inds = set()  # the indices of the function's references to itself in this line that TRE is done on
            is_inner_def_line = False  # whether this is the line that an inner function's definition starts on

            level += ind_change(indent)

            # update disabled_until_level and func_until_level
            if disabled_until_level is not None and level <= disabled_until_level:
                disabled_until_level = None
            if func_until_level is not None and level <= func_until_level:
                func_until_level = None

            # detect inner functions
            if func_until_level is None and self.def_regex.match(base):
                func_until_level = level
                is_inner_def_line = True
                if disabled_until_level is None:
                    disabled_until_level = level
                # functions store scope so no TRE anywhere
                if attempt_tre:
                    # (a statement lambda's definition has no line number, and comes right before the line it's in)
                    tre_stopped_by = ("function", next_lns[line_ind] if line_ln is None and next_lns else line_ln)
                attempt_tre = False

            # tco and tre shouldn't touch scopes that depend on actual return statements
            #  or scopes where we can't insert a continue
            if normal_func and disabled_until_level is None:
                disable_match = self.tco_disable_regex.match(base)
                if disable_match:
                    disabled_until_level = level
                    disabled_by = disable_match.group().split()[-1]

            # check if there is anything that stores a scope reference, and if so,
            #  disable TRE, since it can't handle that
            if attempt_tre and stores_scope(self.with_f_str_exprs(base), partial(self.is_known_builtin, name_targets)):
                tre_stopped_by = ("lambda" if stored_lambda_regex.search(self.with_f_str_exprs(base)) else "generator expression", line_ln)
                attempt_tre = False

            # attempt tco/tre/async universalization
            if disabled_until_level is None:

                # handle generator/async returns
                if not normal_func and self.return_regex.match(base):
                    to_return = assert_remove_prefix(base, "return").strip()
                    if to_return:
                        to_return = "(" + to_return + ")"
                    # returning values from async generators needs 3.16 (PEP 828), so below that
                    #  (but above 3.5, where the async_generator backport supports it) yield the value
                    #  to _coconut_returning_async_gen, which turns it into the StopAsyncIteration
                    if is_async and is_gen and (3, 6) <= self.target_info < (3, 16) and to_return:
                        line = indent + "yield _coconut_async_gen_return" + to_return + "; return" + comment + dedent
                        gen_returns_value = True
                        ret_err = None
                    # only use trollius Return when trollius is imported
                    elif is_async and self.target_info < (3, 4):
                        ret_err = "_coconut.asyncio_Return"
                    # for generators, raise StopIteration if return isn't supported (but bare returns
                    #  are supported in generators on all versions, so leave those alone)
                    elif self.target_info < (3, 3) and to_return:
                        if self.target.startswith("2"):
                            ret_err = "_coconut.StopIteration"
                        # raising StopIteration in a generator is an error on Python >= 3.7 (PEP 479), so on targets
                        #  that support Python 3, raise _coconut_gen_return (a StopIteration) instead, and decorate the
                        #  function with _coconut_returning_gen, which turns that error back into returning the value
                        else:
                            ret_err = "_coconut_gen_return"
                            gen_returns_value = True
                    else:
                        ret_err = None
                    if ret_err is not None:
                        line = indent + "raise " + ret_err + "(" + to_return + ")" + comment + dedent

                # handle async generator yields
                if is_async and is_gen and self.target_info < (3, 6):
                    if self.yield_regex.match(base):
                        to_yield = assert_remove_prefix(base, "yield").strip()
                        line = indent + "await _coconut.async_generator.yield_(" + to_yield + ")" + comment + dedent
                    elif self.yield_regex.search(self.with_f_str_exprs(base)):
                        raise self.make_err(
                            CoconutTargetError,
                            "found Python 3.6 async generator yield in non-statement position (Coconut only backports async generator yields to 3.5 if they are at the start of the line)",
                            original,
                            loc,
                            target="36",
                        )

                # TRE and TCO
                if attempt_tre or attempt_tco:
                    if self.return_regex.match(base):
                        new_base, _ = tail_transform_expr(assert_remove_prefix(base, "return").strip(), 0, tre_ref_inds)
                    else:
                        new_base, _ = tail_transform(base)

                    if new_base is not None:
                        # (otherwise all but the last line of a transformed return that spans multiple lines would get the
                        #  line number after the one before it, which isn't the return's if it's e.g. the last case of a case def)
                        if "\n" in new_base:
                            return_lns = self.ln_number_regex.findall(comment)
                            if return_lns:
                                new_base = self.mark_lines_with_ln(new_base, int(return_lns[0]))
                        line = indent + new_base + comment + dedent
                        if tre_ref_inds:
                            tre = True
                            # when tco is available, tre falls back on it if the function is changed
                            tco = tco or not self.no_tco
                        else:
                            tco = True

            # record what became of the function's references to itself in this line, including in the code that
            #  the line only refers to, which is never transformed
            if self_ref_regex is not None:
                searchable, hidden = self.unhide_code(base)
                ref_matches = list(self_ref_regex.finditer(searchable))
                base_matches = list(self_ref_regex.finditer(base)) if hidden else ref_matches
                hidden_kinds = [
                    next((kind for start, end, kind in reversed(hidden) if start <= ref_match.start() < end), None)
                    for ref_match in ref_matches
                ]
                if hidden_kinds.count(None) > len(tre_ref_inds) and self.return_regex.match(base):
                    tail_calls = self.tail_call_refs(assert_remove_prefix(base, "return").strip(), tre_return_grammar, self_ref_regex)
                else:
                    tail_calls = ()
                num_in_base = 0
                for ref_ind, (ref_match, hidden_kind) in enumerate(zip(ref_matches, hidden_kinds)):
                    if func_until_level is not None and not is_inner_def_line:
                        why_not = ("in", "function", None)
                    elif hidden_kind is not None:
                        why_not = ("not tail", None, None) if hidden_kind == "f-string" else ("in", hidden_kind, None)
                    elif num_in_base in tre_ref_inds:
                        why_not = None
                    elif num_in_base < len(base_matches) and in_lambda(base, base_matches[num_in_base].start()):
                        why_not = ("in", "lambda", None)
                    elif num_in_base not in tail_calls:
                        why_not = ("not tail", None, None)
                    elif disabled_until_level is not None:
                        why_not = ("in", disabled_by, None)
                    else:
                        internal_assert(tre_stopped_by is not None, "tail recursive call not eliminated in", base)
                        why_not = ("after",) + tre_stopped_by
                    if hidden_kind is None:
                        num_in_base += 1

                    self_refs.append((
                        (line_ln, prev_ln, next_lns[line_ind]),
                        ref_ind,
                        len(ref_matches),
                        is_called_at(searchable, ref_match.start(), ref_match.end()),
                        why_not,
                    ))

            level += ind_change(dedent)
            lines.append(line)

        func_code = "".join(lines)
        return func_code, tco, tre, gen_returns_value, self_refs

    def compiled_annotation_source(self, annotation):
        """Get the Python source of the given compiled annotation (which might have been wrapped in a string)."""
        source = self.reformat(annotation.strip(), ignore_errors=True).strip()
        # below 3.7 (where there's no from __future__ import annotations) we wrap all function annotations in strings
        if self.target_info < (3, 7) and not self.no_wrap:
            try:
                unwrapped = ast.literal_eval(source)
            except (ValueError, SyntaxError):
                pass
            else:
                # (on Python 2, a string literal without a prefix is a byte string, though the rest of the compiler needs unicode)
                if not isinstance(unwrapped, str) and isinstance(unwrapped, py_str):
                    unwrapped = unwrapped.decode("utf-8")
                if isinstance(unwrapped, str):
                    # (an annotation that's just a string ends with a space instead of being wrapped; see wrap_typedef)
                    source = re.sub(r" (?=[\"']+$)", "", source) if unwrapped.endswith(" ") else unwrapped
        return source

    def def_lazy_annotations(self, def_stmt):
        """Get the annotations of the given (compiled) def statement if they should be made lazy, otherwise None."""
        # (Python 2 doesn't have function annotations, so they're type comments there)
        if not self.lazy_annotations or self.target_info < (3,):
            return None
        return split_def_annotations(def_stmt) or None

    def annotation_closure_names(self, annotations):
        """Get the names that the given (compiled) annotations might use from the functions they're in."""
        closure_names = []
        for annotation in annotations:
            for name in get_annotation_names(self.compiled_annotation_source(annotation)):
                if name not in closure_names:
                    closure_names.append(name)
        return closure_names

    def closure_dict_str(self, closure_names):
        """Get the code for the closure dictionary that lazy annotations use to look up the given names."""
        return "{" + ", ".join('"' + name + '": lambda: ' + name for name in closure_names) + "}"

    def extending_addpattern_ln(self, original, loc, func_name):
        """Get the line number of an 'addpattern def' of func_name that comes after loc in the same block, if there is one."""
        for addpattern_loc in sorted(self.addpattern_def_locs.get(func_name, ())):
            if addpattern_loc > loc:
                level = 0
                for c in original[loc:addpattern_loc]:
                    level += ind_change(c)
                    if level < 0:
                        break
                if level == 0:
                    return self.adjust(lineno(addpattern_loc, original))
        return None

    def addpattern_def_case_def_hint(self, name, imported):
        """The suggestion of 'case def' for an 'addpattern def' that adds patterns to an imported or assigned function."""
        return (
            "put all of the patterns of '{name}' in one 'case def {name}:' where it's defined, or"
            + (", if that isn't your code," if imported else "")
            + " in a new function with 'case def' whose last case calls '{name}'"
            + "; or use explicit '\\{name}' syntax when purposefully redefining '{name}'"
        ).format(name=name)

    def def_of_name_before(self, original, loc, name):
        """Whether a function definition of name comes before loc in the same scope, in the same block as loc or in a
        block around it (judged from the source)."""
        line_start = original.rfind("\n", 0, loc) + 1
        line_end = original.find("\n", loc)
        if line_end == -1:
            line_end = len(original)
        indentation = indentation_of(original[line_start:line_end])
        # (including 'def final f', which an 'addpattern def' can add to)
        def_re = compile_regex(
            r"(?:(?:async|match|addpattern|case|copyclosure|recursive|yield)[ \t]+)*def[ \t]+(?:final[ \t]+)?" + re.escape(name) + r"[ \t]*[(\[:]",
        )
        for prev_start, prev_line in previous_lines(original, loc):
            prev_indentation = indentation_of(prev_line)
            if prev_indentation > indentation:
                continue
            prev_stmt = strip_comment(strip_line(prev_line))
            if prev_indentation < indentation:
                # (the header of a block around loc, which only starts a new scope if it's a function or class)
                if self.scope_header_regex.match(prev_stmt):
                    return False
                indentation = prev_indentation
            elif def_re.match(prev_stmt):
                return True
        return False

    def for_target_after_loop(self, original, loc, prev_loc):
        """Whether loc is in the target of a for loop that comes after the for loop whose target prev_loc is in, rather
        than inside of it (judged from the source)."""
        line_start = original.rfind("\n", 0, loc) + 1
        prev_line_start = original.rfind("\n", 0, prev_loc) + 1
        if (
            prev_line_start >= line_start
            or not self.for_target_prefix_regex.search(original[line_start:loc])
            or not self.for_target_prefix_regex.search(original[prev_line_start:prev_loc])
        ):
            return False
        # (the earlier loop is over once a line is no more indented than the line that it starts on)
        prev_indentation = indentation_of(original[prev_line_start:prev_loc])
        if indentation_of(original[line_start:loc]) <= prev_indentation:
            return True
        for start, line in previous_lines(original, loc):
            if start <= prev_line_start:
                break
            if indentation_of(line) <= prev_indentation:
                return True
        return False

    def at_module_level(self, original, loc):
        """Whether loc is outside of every function and class (judged from the source)."""
        header = enclosing_header(original, loc)
        while header is not None:
            header_start, header_line = header
            if self.scope_header_regex.match(strip_comment(strip_line(header_line))):
                return False
            header = enclosing_header(original, header_start)
        return True

    def might_be_star_imported_before(self, original, loc, name):
        """Whether, where loc is at module level, name might only be defined by a star import, since no import of it
        or assignment to it at module level comes before loc (judged from what's been compiled)."""
        if not self.star_import or not self.at_module_level(original, loc):
            return False
        info = self.name_info.get(name)
        if info is None:
            return True
        return not any(
            other_loc < loc and not same_line(original, loc, other_loc)
            for other_loc in info["module_assigned"]
        ) and not any(
            other_loc < loc and not same_line(original, loc, other_loc) and self.at_module_level(original, other_loc)
            for other_loc in info["imported"]
        )

    def original_line_span(self, original, ln):
        """Get the (start, end) of the text (without its indentation) of the given line of the pre-processed original."""
        start = 0
        for _ in range(ln - 1):
            start = original.find("\n", start) + 1
            if start == 0:
                return None
        end = original.find("\n", start)
        if end == -1:
            end = len(original)
        text = original[start:end]
        stripped = text.strip(default_whitespace_chars + openindent + closeindent)
        if not stripped:
            return None
        start += text.index(stripped)
        return start, start + len(stripped)

    def funcdef_sig_span(self, original, loc):
        """Get the (start, end) of the signature of the function whose definition (with its decorators) starts at loc,
        which is everything from after its 'def' up to the ':' or '=' that its body comes after."""
        def_match = self.funcdef_start_regex.match(original, loc)
        if def_match is None:
            return loc, loc
        start = def_match.end()
        end = original.find("\n", start)
        if end == -1:
            end = len(original)
        depth = 0
        for i in range(start, end):
            c = original[i]
            if c in open_chars:
                depth += 1
            elif c in close_chars:
                depth -= 1
            elif depth == 0 and (
                c == ":" and original[i + 1:i + 2] != "="
                or c == "=" and original[i + 1:i + 2] != "=" and original[i - 1] not in "=<>!:"
            ):
                end = i
                break
        sig = original[start:end]
        return start + len(sig) - len(sig.lstrip()), start + len(sig.rstrip())

    def funcdef_name_span(self, original, loc):
        """Get the (start, end) of the name of the function whose definition (with its decorators) starts at loc
        (or of its whole signature, if its name doesn't come first in it, as in an infix definition)."""
        name_match = self.funcdef_name_regex.match(original, loc)
        if name_match is None:
            return self.funcdef_sig_span(original, loc)
        # (group 2 is the name of a custom operator's function, as in 'def (<op>)(a, b):')
        group = 1 if name_match.group(1) is not None else 2
        return name_match.start(group), name_match.end(group)

    def shown_func_name(self, func_name, in_call=False):
        """Get the given (compiled) name of a function as it's written in the source, which for a custom operator is
        the operator (in parentheses if in_call, which is how it's called like a function)."""
        shown_name = self.unmangle_custom_ops(func_name)
        if in_call and shown_name != func_name:
            shown_name = "(" + shown_name + ")"
        return shown_name

    def recursive_err(self, original, loc, no_tre_because=None, ln=None, message=None):
        """Make the error for a 'recursive def' function that tail recursion elimination can't be relied on for at all (which
        no_tre_because says why), which points at the given line if there is one and otherwise at the function's name."""
        if message is None:
            message = "'recursive def' requires tail recursion elimination, which " + no_tre_because
        span = None if ln is None else self.original_line_span(original, ln)
        if span is None:
            span = self.funcdef_name_span(original, loc)
        return self.make_err(CoconutSyntaxError, self.unmangle_custom_ops(message), original, span[0], endpoint=span[1])

    def recursive_ref_err(self, original, loc, func_name, self_ref, self_ref_regex, where, ref_ind, num_refs, is_call, why_not):
        """Make the error for a use that a 'recursive def' function makes of itself (as self_ref) that wasn't turned into a
        loop iteration, which points at that use in the source.

        where is the line numbers of (the use if known, the last line before it, the first line after it), and why_not is
        ("not tail", None, None), ("in", the kind of code it's in that TRE isn't done in, None), or
        ("after", what stops TRE from being done after it, that thing's line number if known)."""
        reason, what, what_ln = why_not
        message = (
            "'recursive def' requires all of the recursion of '{name}' to be turned into a loop, which is only done for tail calls of it,"
            + " as in 'return {self_ref}(...)', but "
        )
        if reason == "not tail":
            if is_call:
                message += (
                    "this call isn't a tail call, since its result isn't returned as it is (pass whatever is still to be done with"
                    + " the result along as an argument instead, e.g. as an accumulator)"
                )
            else:
                message += (
                    "here '{self_ref}' is used without being called (whatever gets hold of it this way, as in 'map({self_ref}, xs)',"
                    + " can call it without that call being turned into a loop iteration)"
                )
        elif reason == "in" and what == "function":
            message += "this use of it is in a function defined inside of '{name}', where it isn't a tail call of '{name}'"
        elif reason == "in" and what == "lambda":
            message += "this use of it is in a lambda, where it isn't a tail call of '{name}'"
        elif reason == "in" and what == "passthrough":
            message += "this use of it is in code that is passed through to Python as it is, where tail calls aren't turned into loop iterations"
        elif reason == "in" and what in ("for", "while"):
            message += "this tail call is in a '{what}' loop, where tail calls aren't turned into loop iterations (return the call after the loop instead)"
        elif reason == "in":
            message += (
                "this tail call is in a '{what}' block, where tail calls aren't turned into loop iterations, since the block isn't"
                + " done until the call returns (move the call out of the '{what}' block)"
            )
        else:
            internal_assert(reason == "after", "invalid reason for not doing TRE", why_not)
            message += (
                "this tail call comes after a {what}" + ("" if what_ln is None else " (on line {what_ln})") + " in the same function,"
                + " where tail calls aren't turned into loop iterations, since the {what} could go on using the variables that the"
                + " loop gives new values (" + (
                    "use a list comprehension instead, which is run right away" if what == "generator expression"
                    else "move the {what} into another function"
                ) + ", or make the tail call before it)"
            )
        message = message.format(
            name=self.shown_func_name(func_name),
            self_ref=self.shown_func_name(self_ref, in_call=True),
            what="nested function" if reason == "after" and what == "function" else what,
            what_ln=None if what_ln is None else self.adjust(what_ln),
        )

        # find the use in the source: on its line if that's known, and otherwise on the first of the lines it could be on
        #  that has one, which are the ones after the last line before it up to the first line after it, and then that
        #  last line before it
        ln, prev_ln, next_ln = where
        if ln is not None:
            search_lns = [ln]
        else:
            if prev_ln is None:
                prev_ln = lineno(loc, original)
            search_lns = list(range(prev_ln + 1, (prev_ln if next_ln is None else next_ln) + 1)) + [prev_ln]
        sig_span = self.funcdef_sig_span(original, loc)
        for search_ln in search_lns:
            line_span = self.original_line_span(original, search_ln)
            if line_span is None:
                continue
            # (leaving out the function's name where it's defined)
            refs = [
                ref_match for ref_match in self_ref_regex.finditer(original, line_span[0], line_span[1])
                if not sig_span[0] <= ref_match.start() < sig_span[1]
            ]
            if not refs:
                continue
            # (the same one of the uses on its line as it is in the compiled code, if there are just as many of them there)
            ref_match = refs[ref_ind if search_ln == ln and len(refs) == num_refs else 0]
            endpoint = ref_match.end()
            # (including the arguments of a call)
            if original[endpoint:line_span[1]].lstrip().startswith("("):
                _, close_ind = split_at_top_level(original[:line_span[1]], (), start=original.index("(", endpoint) + 1, stop_at=")")
                endpoint = min(close_ind + 1, line_span[1])
            return self.make_err(CoconutSyntaxError, message, original, ref_match.start(), endpoint=endpoint)
        span = None if ln is None else self.original_line_span(original, ln)
        if span is None:
            span = self.funcdef_name_span(original, loc)
        return self.make_err(CoconutSyntaxError, message, original, span[0], endpoint=span[1])

    def outer_func_names(self, scope, names):
        """Get which of the given names might be variables of the functions that the given class scope is in."""
        outer_names = set()
        while scope is not None and scope["parent"] is not None:
            if scope["all_vars"] is None:
                return sorted(names - set(keyword_vars + const_vars))
            if not scope.get("is_class"):
                outer_names |= names & scope["all_vars"]
            scope = scope["parent"]
        return sorted(outer_names)

    def proc_funcdef(self, original, loc, decorators, funcdef, is_async, in_method, is_stmt_lambda, annotation_scope=(False, False), func_scope=None):
        """Determines if TCO or TRE can be done and if so does it,
        handles dotted function names, and universalizes async functions.

        Also checks 'recursive def' functions, which asserts that TRE is done on all of the function's uses of itself."""
        raw_lines = list(literal_lines(funcdef, True))
        def_stmt = raw_lines.pop(0)
        out = []
        has_decorators = bool(decorators)
        # (why TRE can't be done on the function at all, for 'recursive def' to report, and where to point when reporting it)
        no_tre_because = None
        no_tre_ln = None
        if decorators:
            if self.method_kind_decorator_regex.search(decorators):
                no_tre_because = "isn't done on static methods and class methods (do the recursion in a function outside of the class, and call that)"
            else:
                no_tre_because = "isn't done on decorated functions (decorate a function that calls this one instead)"
            # (pointing at the first of the other decorators)
            no_tre_ln = next((
                int(ln)
                for line in decorators.splitlines() if rem_comment(line).strip()
                for ln in self.ln_number_regex.findall(line)
            ), None)

        # detect keyword functions
        addpattern = False
        copyclosure = False
        typed_case_def = False
        is_recursive = False
        match_signature = None
        match_params = None
        # (for a pattern-matching method, the names that its patterns bind its first argument to, and whether it's a case def;
        #  see match_self_prefix)
        match_self_names = None
        is_case_def = False
        # (the functions for the defaults of a pattern-matching function's arguments; see make_match_default)
        match_defaults_code = ""
        done = False
        while not done:
            if def_stmt.startswith("matchsig "):
                def_stmt = assert_remove_prefix(def_stmt, "matchsig ")
                match_sig_ref, def_stmt = def_stmt.split(unwrapper, 1)
                match_signature, match_params = self.get_ref("match_sig", match_sig_ref)
            elif def_stmt.startswith("matchself "):
                def_stmt = assert_remove_prefix(def_stmt, "matchself ")
                match_self_ref, def_stmt = def_stmt.split(unwrapper, 1)
                match_self_names, is_case_def = self.get_ref("match_self", match_self_ref)
            elif def_stmt.startswith("matchdefaults "):
                def_stmt = assert_remove_prefix(def_stmt, "matchdefaults ")
                match_defaults_ref, def_stmt = def_stmt.split(unwrapper, 1)
                match_defaults_code = self.deferred_code_proc(self.get_ref("match_defaults", match_defaults_ref))
            elif def_stmt.startswith("addpattern "):
                def_stmt = assert_remove_prefix(def_stmt, "addpattern ")
                addpattern = True
            elif def_stmt.startswith("copyclosure "):
                def_stmt = assert_remove_prefix(def_stmt, "copyclosure ")
                copyclosure = True
            elif def_stmt.startswith("recursive "):
                def_stmt = assert_remove_prefix(def_stmt, "recursive ")
                is_recursive = True
            elif def_stmt.startswith("case "):
                def_stmt = assert_remove_prefix(def_stmt, "case ")
                case_def_ref, def_stmt = def_stmt.split(unwrapper, 1)
                type_param_code, all_type_defs, check_defs = self.get_ref("case_def", case_def_ref)
                typed_case_def = True
            elif def_stmt.startswith("def"):
                done = True
            else:
                raise CoconutInternalException("invalid function definition statement", funcdef)

        # extract information about the function
        with self.complain_on_err():
            try:
                split_func_tokens = self.cached_parse("proc_funcdef", self.split_func, def_stmt)

                self.internal_assert(len(split_func_tokens) == 2, original, loc, "invalid function definition splitting tokens", split_func_tokens)
                func_name, func_arg_tokens = split_func_tokens

                func_paramdef = ", ".join("".join(arg) for arg in func_arg_tokens)

                # arguments that should be used to call the function; must be in the order in which they're defined
                func_args = []
                for arg in func_arg_tokens:
                    if len(arg) > 1 and arg[0] in ("*", "**"):
                        func_args.append(arg[1])
                    elif arg[0] not in ("*", "/"):
                        func_args.append(arg[0])
                func_args = ", ".join(func_args)
            except BaseException:
                func_name = None
                raise

        # run target checks if func info extraction succeeded
        if func_name is not None:
            # raises DeferredSyntaxErrors which shouldn't be complained
            pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(func_arg_tokens, loc)
            if pos_only_args and self.target_info < (3, 8):
                raise self.make_err(
                    CoconutTargetError,
                    "found Python 3.8 positional-only argument{s} (use 'match def' to produce universal code)".format(
                        s="s" if len(pos_only_args) > 1 else "",
                    ),
                    original,
                    loc,
                    target="38",
                )
            if kwd_only_args and self.target_info < (3,):
                raise self.make_err(
                    CoconutTargetError,
                    "found Python 3 keyword-only argument{s} (use 'match def' to produce universal code)".format(
                        s="s" if len(kwd_only_args) > 1 else "",
                    ),
                    original,
                    loc,
                    target="3",
                )

        def_name = func_name  # the name used when defining the function

        # handle dotted function definition
        undotted_name = None
        if func_name is not None and "." in func_name:
            undotted_name = func_name.rsplit(".", 1)[-1]
            def_name = self.get_temp_var(("dotted", undotted_name), loc)

        # pyright reports redefining a function on the original definition rather than on the redefinition,
        #  so if this function will be redefined by a later addpattern def, we tell pyright that's intended here
        redefined_by_addpattern = (
            func_name is not None
            and undotted_name is None
            and any(addpattern_loc > loc for addpattern_loc in self.addpattern_def_locs.get(func_name, ()))
        )
        # give type checkers the signature that a pattern-matching function's patterns give it (see match_func_signature),
        #  by redefining it as a function with that signature that returns what it returns
        #  (not when compiling for MyPy, which doesn't allow redefining a function with a different signature and
        #  gives the function type Any if it's redefined anyway; methods, decorated functions, and functions that addpattern
        #  adds to keep taking anything, since what's defined isn't the function itself, as do functions that a later
        #  addpattern def redefines, which then takes anything, since the signature only covers this function's patterns)
        redefined_by_match_signature = (
            match_signature is not None
            and not self.use_mypy_types
            and func_name is not None
            and undotted_name is None
            and not redefined_by_addpattern
            and not (addpattern or copyclosure or typed_case_def or has_decorators or in_method or annotation_scope[0])
        )
        if redefined_by_addpattern or redefined_by_match_signature:
            def_stmt = self.add_comment_to_first_line(def_stmt, " pyright: ignore[reportRedeclaration]")

        # detect pattern-matching functions
        is_match_func = func_paramdef in (match_args_paramdef, match_func_paramdef, cls_match_func_paramdef)

        # handle addpattern functions
        if addpattern:
            if func_name is None:
                raise CoconutInternalException("could not find name in addpattern function definition", def_stmt)
            if no_tre_because is None:
                no_tre_because = "isn't done on 'addpattern def' functions (put all of the patterns of '{name}' in one 'case def {name}:' instead)".format(name=func_name)
            # binds most tightly, except for TCO
            addpattern_decorator = self.get_temp_var("addpattern", loc)
            # type checkers only see the first branch, so they never see the lambda, which would hide the type of the combined function
            #  (the header defines TYPE_CHECKING, and pyright only recognizes the bare name, not _coconut.typing.TYPE_CHECKING);
            #  the combined function takes what the base function takes, so if the base function might have a signature from
            #  its patterns (see match_func_signature), which only covers its own patterns, type checkers see it through
            #  _coconut_mark_as_match, which makes it take anything (MyPy never sees those signatures, and requires the
            #  combined function to take exactly what the base function takes when the two are defined in the same file)
            type_checking_base_func = func_name if self.use_mypy_types else "_coconut_mark_as_match(" + func_name + ")"
            # (where the name isn't defined by a function definition before this one, as when it's imported or assigned,
            #  Pyright reports that the type of the base function "could not be determined because it refers to itself",
            #  even though it still works out the type of the combined function)
            # (and MyPy doesn't count a star import as defining a name, so where the name might come from one, it reports
            #  that the base function is "used before definition", since the function definition after it defines it)
            # (when compiling for MyPy, Pyright's ignore comment is left out, since a 'type: ignore' in the comment on the
            #  source line, which goes after it, wouldn't count for MyPy if it weren't at the start of the comment, and
            #  MyPy's own is left out when there is one there, since only one 'type: ignore' can go on the line)
            if self.def_of_name_before(original, loc, func_name):
                type_checking_ignore = ""
            elif self.use_mypy_types:
                if self.might_be_star_imported_before(original, loc, func_name) and not self.has_type_ignore_comment(original, loc):
                    type_checking_ignore = self.wrap_comment(" type: ignore[used-before-def]")
                else:
                    type_checking_ignore = ""
            else:
                type_checking_ignore = self.wrap_comment(" pyright: ignore[reportGeneralTypeIssues]")
            out.append(
                handle_indentation(
                    """
if TYPE_CHECKING:
    {addpattern_decorator} = _coconut_addpattern({type_checking_base_func}){type_checking_ignore}
else:
    try:
        {addpattern_decorator} = _coconut_addpattern({func_name})
    except _coconut.NameError:
        _coconut.warnings.warn({no_prev_func_warning}, _coconut_CoconutWarning)
        {addpattern_decorator} = lambda f: f
                    """,
                    add_newline=True,
                ).format(
                    func_name=func_name,
                    type_checking_base_func=type_checking_base_func,
                    type_checking_ignore=type_checking_ignore,
                    no_prev_func_warning=self.wrap_str_of(
                        "Deprecated use of 'addpattern def {name}' with no pre-existing '{name}' function (use 'match def {name}' for the first definition or switch to 'case def' syntax)".format(
                            # (a custom operator's function is shown as the operator function, like (<+>))
                            name="(" + self.unmangle_custom_ops(func_name) + ")" if func_name in self.operators else func_name,
                        ),
                    ),
                    addpattern_decorator=addpattern_decorator,
                ),
            )
            decorators += "@" + addpattern_decorator + "\n"

        # modify function definition to use def_name
        if def_name != func_name:
            def_stmt = compile_regex(r"\b" + re.escape(func_name) + r"\b").sub(def_name, def_stmt)

        # detect generators
        is_gen = self.detect_is_gen(raw_lines)

        # handle async functions
        if is_async:
            if is_recursive:
                raise self.recursive_err(original, loc, no_tre_because or "isn't done on async functions", no_tre_ln)
            force_gen = False
            if not self.target:
                raise self.make_err(
                    CoconutTargetError,
                    "async function definition requires a specific target",
                    original,
                    loc,
                    target="sys",
                )
            elif self.target_info >= (3, 5):
                if is_gen and self.target_info < (3, 6):
                    decorators += "@_coconut.async_generator.async_generator\n"
                def_stmt = "async " + def_stmt
            elif is_gen:
                raise self.make_err(
                    CoconutTargetError,
                    "found Python 3.6 async generator (Coconut can only backport async generators as far back as 3.5)",
                    original,
                    loc,
                    target="35",
                )
            else:
                decorators += "@_coconut.asyncio_coroutine\n"
                # raise StopIteration/Return will only work if we ensure it's a generator
                force_gen = True

            func_code, _, _, async_gen_returns_value, _ = self.transform_returns(original, loc, raw_lines, is_async=True, is_gen=is_gen)
            if async_gen_returns_value:
                decorators += "@_coconut_returning_async_gen\n"
            if force_gen:
                func_code += "\n" + handle_indentation(
                    """
if False:
    yield
                    """,
                    extra_indent=1,
                )

        # handle normal functions
        else:
            in_class_body, in_function = annotation_scope
            attempt_tre = (
                func_name is not None
                and not is_gen
                and not is_stmt_lambda
                and not decorators
            )
            # in a method, TRE turns tail calls of the method on its first argument (self.method(...)) into a loop,
            #  as long as self.method is still that method, bound to self; this needs a global to store the method in,
            #  so it's only done in classes that aren't in functions (where the class could be made more than once)
            #  (a pattern-matching method takes its first argument as one of *args, and calls itself on whatever name its patterns
            #  bind that to, which a tail call then rebinds along with the rest of its arguments; see match_self_prefix)
            tre_self_name = None
            if attempt_tre and in_class_body:
                if match_self_names is not None:
                    first_arg = match_self_names[0] if len(match_self_names) == 1 else None
                else:
                    first_arg = pos_only_args[0] if pos_only_args else req_args[0] if req_args else None
                if (
                    not in_function
                    and undotted_name is None
                    and first_arg is not None
                    and not has_default(first_arg)
                ):
                    tre_self_name = first_arg
                else:
                    attempt_tre = False
                    if no_tre_because is not None:
                        pass
                    elif in_function:
                        no_tre_because = "isn't done on methods of classes that are defined inside of a function"
                    elif undotted_name is not None:
                        pass
                    elif match_self_names is None:
                        no_tre_because = "isn't done on methods without a first positional argument to call themselves on"
                    elif not match_self_names:
                        no_tre_because = (
                            "isn't done on pattern-matching methods whose patterns don't give their first argument a name to call"
                            + " themselves on (give it one, as in '{example}')"
                        ).format(example="case(self, ...)" if is_case_def else "def {name}(self, ...)".format(name=func_name))
                    else:
                        no_tre_because = (
                            "isn't done on pattern-matching methods whose patterns give their first argument more than one name"
                            + " ({names}), since only their calls of themselves on one name could be turned into loop iterations"
                            + " (give it just one name{in_every_case})"
                        ).format(
                            names=join_words(["'" + name + "'" for name in match_self_names], "and"),
                            in_every_case=", the same in every case" if is_case_def else "",
                        )

            # check that TRE can be done on 'recursive def' functions
            if is_recursive:
                if no_tre_because is None:
                    if is_gen:
                        no_tre_because = "isn't done on generators (functions with 'yield' in them)"
                    # (the recursive calls of a function defined with a dotted name aren't turned into loop iterations when
                    #  they're also tail call optimized, or on Python 2, since what they look up isn't the function that's checked for)
                    elif undotted_name is not None:
                        no_tre_because = "can't be relied on for functions defined with a dotted name (define '{name}' in the body of its class instead)".format(name=undotted_name)
                    # (its tail calls to itself all go through the function that addpattern makes)
                    elif func_name is not None:
                        addpattern_ln = self.extending_addpattern_ln(original, loc, func_name)
                        if addpattern_ln is not None:
                            no_tre_because = (
                                "doesn't turn the recursion of functions that 'addpattern def' adds patterns to (as on line {ln}) into a loop, since"
                                + " their calls of themselves go through all of the patterns (put all of the patterns of '{name}' in one 'case def {name}:' instead)"
                            ).format(
                                ln=addpattern_ln,
                                name=func_name,
                            )
                if no_tre_because is not None or not attempt_tre:
                    raise self.recursive_err(original, loc, no_tre_because or "isn't done on this kind of function", no_tre_ln)
                # (inside of the function, its name wouldn't mean the function; without the computation graph,
                #  the names of a scope include ones that only failed attempts at parsing assigned)
                if (
                    tre_self_name is None
                    and USE_COMPUTATION_GRAPH
                    and func_scope is not None
                    and func_scope["all_vars"] is not None
                    and func_name in func_scope["all_vars"]
                ):
                    raise self.recursive_err(
                        original,
                        loc,
                        message="'recursive def' function '{name}' also uses '{name}' as the name of one of its own arguments or variables, so '{name}' inside of it doesn't have to be the function".format(name=func_name),
                    )
                # (leaving out the prefix of a string, as in 'f"..."' in a function named 'f', and looking up an attribute
                #  of the function, as in 'f.calls += 1', which doesn't call it, unless that's how it's called)
                not_name_char = r"(?![\w" + strwrapper + r"])(?!\s*\.\s*(?!__call__\b|__get__\b)[^\W\d])"
                if tre_self_name is None:
                    # (and the name of a keyword argument)
                    self_ref_regex = compile_regex(r"(?<![\w.])" + re.escape(func_name) + not_name_char + r"(?!\s*=(?!=))", options=re.U)
                else:
                    self_ref_regex = compile_regex(r"(?<![\w.])" + re.escape(tre_self_name) + r"\s*\.\s*" + re.escape(func_name) + not_name_char, options=re.U)
            else:
                self_ref_regex = None

            if attempt_tre:
                # (a pattern-matching method's tail call of itself on tre_self_name rebinds all of its arguments, as a call of
                #  the function with tre_self_name first would)
                tre_rebinds_self = tre_self_name is not None and match_self_names is not None
                if tre_self_name is None or tre_rebinds_self:
                    tre_func_args = func_args
                else:
                    # (the method's first argument doesn't change)
                    tre_func_args = ", ".join(arg.strip() for arg in func_args.split(",")[1:])
                    pos_only_args, req_args = (pos_only_args[1:], req_args) if pos_only_args else (pos_only_args, req_args[1:])
                # (the mock is only defined if a tail call ends up using it, which they all do if the arguments
                #  can't just be rebound, i.e. if any of them is starred or keyword-only; otherwise, it's only tail
                #  calls that don't pass exactly the function's positional arguments that need it, e.g. to fill
                #  in defaults, since a tail call that does pass them all binds them just as the rebinding does)
                mock_var = self.get_temp_var("mock", loc)
                always_mock = bool(tre_func_args) and bool(star_arg or kwd_only_args or dubstar_arg)
                func_store = self.get_temp_var("recursive_func", loc)
                tre_return_grammar = self.tre_return_grammar(func_name, tre_func_args, func_store, mock_var, always_mock, tre_self_name, tre_rebinds_self)
            else:
                mock_var = func_store = tre_return_grammar = None

            func_code, tco, tre, gen_returns_value, self_refs = self.transform_returns(
                original,
                loc,
                raw_lines,
                tre_return_grammar,
                is_gen=is_gen,
                self_ref_regex=self_ref_regex,
                name_targets=partial(self.known_import_targets, original, loc, func_scope, is_stmt_lambda),
            )
            if gen_returns_value:
                decorators += "@_coconut_returning_gen\n"

            # check that TRE was done on every use that a 'recursive def' function makes of itself
            if is_recursive:
                self_ref = func_name if tre_self_name is None else tre_self_name + "." + func_name
                for ref in self_refs:
                    if ref[-1] is not None:
                        raise self.recursive_ref_err(original, loc, func_name, self_ref, self_ref_regex, *ref)
                if not self_refs:
                    if tre_self_name is None:
                        message = "'recursive def' function '{name}' never calls itself, so it has no recursion to turn into a loop (remove 'recursive')"
                    else:
                        message = (
                            "'recursive def' method '{name}' never calls itself on its first argument, as in 'return {self_ref}(...)', which is"
                            + " the only recursion of a method that is turned into a loop"
                        )
                    raise self.recursive_err(original, loc, message=message.format(name=func_name, self_ref=self_ref))
                internal_assert(tre, "failed to do TRE on 'recursive def' function", func_name)

            if tre:
                # build mock to handle arg rebinding
                if not compile_regex(r"\b" + mock_var + r"\b").search(func_code):
                    mock_def = ""
                else:
                    # find defaults and replace them with sentinels
                    #  (note that we can't put the original defaults in the actual defaults here,
                    #  since we don't know if func_store will be available at mock definition)
                    # (each default is looked up by its index in __defaults__, or its name in __kwdefaults__ if it's keyword-only)
                    names_with_defaults = []
                    num_pos_defaults = 0
                    mock_pos_only_args = []
                    for arg in pos_only_args:
                        if has_default(arg):
                            name, default = arg
                            mock_pos_only_args.append((name, "_coconut_sentinel"))
                            names_with_defaults.append((name, "__defaults__[" + str(num_pos_defaults) + "]"))
                            num_pos_defaults += 1
                        else:
                            mock_pos_only_args.append(arg)
                    mock_default_args = []
                    for name, default in default_args:
                        mock_default_args.append((name, "_coconut_sentinel"))
                        # (the default of a pattern-matching function's first parameter is _coconut_sentinel, which is the
                        #  mock's default already)
                        if not (is_match_func and name in (match_first_arg_var, match_cls_arg_var)):
                            names_with_defaults.append((name, "__defaults__[" + str(num_pos_defaults) + "]"))
                        num_pos_defaults += 1
                    mock_kwd_only_args = []
                    for name, default in kwd_only_args:
                        if default is None:
                            mock_kwd_only_args.append((name, None))
                        else:
                            mock_kwd_only_args.append((name, "_coconut_sentinel"))
                            names_with_defaults.append((name, '__kwdefaults__["' + name + '"]'))

                    # create mock def that uses original function defaults
                    mock_paramdef = reconstitute_paramdef(mock_pos_only_args, req_args, mock_default_args, star_arg, mock_kwd_only_args, dubstar_arg)
                    mock_body_lines = []
                    for name, default_lookup in names_with_defaults:
                        mock_body_lines.append(
                            "if {name} is _coconut_sentinel: {name} = {orig_func}.{default_lookup} {type_ignore}".format(
                                name=name,
                                orig_func=func_store + ("._coconut_tco_func" if tco else ""),
                                default_lookup=default_lookup,
                                type_ignore=self.type_ignore_comment(),
                            ),
                        )
                    mock_body_lines.append("return " + tuple_str_of_str(tre_func_args))
                    # (the mock's return type is Any so that type checkers keep the declared types of the
                    #  arguments it rebinds, rather than inferring its return type from each call, as Pyright does)
                    mock_def = handle_indentation(
                        """
def {mock_var}({mock_paramdef}):{return_type_comment}
    {mock_body}
                        """,
                        add_newline=True,
                    ).format(
                        mock_var=mock_var,
                        mock_paramdef=mock_paramdef,
                        return_type_comment=self.wrap_comment(" type: (...) -> _coconut.typing.Any"),
                        mock_body="\n".join(mock_body_lines),
                    )

                # assemble tre'd function
                def_ln = lineno(loc, original)
                comment, rest = split_leading_comments(func_code)
                indent, base, dedent = split_leading_trailing_indent(rest, max_indents=1)
                base, base_dedent = split_trailing_indent(base)
                docstring, base = self.split_docstring(base)

                # the line numbers of the blank lines after the function end up on its last line, where the
                #  last one would win, so they go on a line of their own after the function instead
                #  (where they still give any comments on those lines a place to go)
                last_line_start = base.rfind("\n") + 1
                found_lns = []

                def keep_first_ln(match):
                    """Keep only the first line number marker."""
                    found_lns.append(match.group(0))
                    return match.group(0) if len(found_lns) == 1 else ""

                func_last_ln = self.last_ln_in(base, def_ln)
                base = base[:last_line_start] + self.ln_marker_regex.sub(keep_first_ln, base[last_line_start:])
                trailing_lns = "".join(found_lns[1:])

                # the code that's added around the function's body goes with the first line of the function,
                #  since it runs when the function is defined or called, rather than with whatever line comes
                #  before or after it (e.g. a docstring, or the blank line after the function)
                def_ln_marker = self.wrap_line_number(def_ln)
                func_code_out = [
                    comment,
                    indent,
                ]
                if docstring is not None:
                    func_code_out += [docstring, "\n"]
                func_code_out += [
                    self.mark_lines_with_ln(mock_def, def_ln),
                    "while True:", def_ln_marker, "\n",
                    openindent,
                    base, base_dedent,
                ]
                if "\n" not in base_dedent:
                    func_code_out.append("\n")
                func_code_out += ["return None", def_ln_marker]
                if "\n" not in dedent:
                    func_code_out.append("\n")
                func_code_out += [closeindent, dedent]
                if tre_self_name is not None:
                    func_code_out += ["global ", func_store, def_ln_marker, "\n"]
                func_code_out += [func_store, " = ", def_name, def_ln_marker, "\n"]
                # (so that the lines after the function go back to the right line numbers)
                func_code_out += [trailing_lns, self.wrap_line_number(func_last_ln), "\n"]
                func_code = "".join(func_code_out)

            if tco:
                decorators += "@_coconut_tco\n"  # binds most tightly (aside from below)

        func_code = self.read_known_data_fields(partial(self.known_import_targets, original, loc, func_scope, is_stmt_lambda), func_code)

        # backport Python 3.14's lazy annotations once the function is defined (and decorated)
        #  (functions defined directly in class bodies get them from _coconut_lazy_annotate_namespace in classdef_handle;
        #  this has to be after decorating and not a decorator itself, since type checkers treat decorated methods differently)
        lazy_annotate_stmt = ""
        in_class_body, in_function = annotation_scope
        lazy_annotations = None if is_match_func or in_class_body or func_name is None else self.def_lazy_annotations(def_stmt)
        if lazy_annotations is not None:
            closure_names = self.annotation_closure_names(lazy_annotations) if in_function else []
            # (the closure dictionary is only made if the annotations are accessed, since this runs for every function that a
            #  call of the function that it's in makes)
            # (this goes with the first line of the function, since it runs when the function is defined, followed by
            #  a line that goes back to the function's last line number, so the lines after it keep the right line numbers)
            lazy_annotate_stmt = self.mark_lines_with_ln(
                "if not TYPE_CHECKING: _coconut_lazy_annotate_def("
                + func_name
                + (", None, lambda: " + self.closure_dict_str(closure_names) if closure_names else "")
                + ")\n",
                lineno(loc, original),
            ) + self.wrap_line_number(
                max([lineno(loc, original)] + [int(ln) for ln in self.ln_number_regex.findall(self.with_raw_funcdefs(def_stmt + func_code))]),
            ) + "\n"

        # handle typed case def functions (must happen before decorators are cleared out)
        type_code = None
        if typed_case_def:
            internal_assert(len(all_type_defs) not in (0, 2), "invalid typed case def all_type_defs", all_type_defs)
            if undotted_name is not None:
                all_type_defs = [
                    "def " + def_name + assert_remove_prefix(type_def, "def " + func_name)
                    for type_def in all_type_defs
                ]
            # the type signatures are the same kind of function as the case def itself, so that their return types mean what
            #  they would on it (see case_def_type_def_kind), except below Python 3.5, which has no async def (there, an async
            #  case def's type signatures get _coconut.asyncio_coroutine, as it does, which type checkers see as returning
            #  Any), and that, on 3.5, an async generator is declared as the function that returns it that it is, since 3.5
            #  doesn't allow yield in async def (so its signatures don't get the decorator that makes it one, which turns a
            #  coroutine into an async generator)
            decl_async = is_async and self.target_info >= (3, 5) and (not is_gen or self.target_info >= (3, 6))
            decl_gen = is_gen and (decl_async or not is_async)
            type_def_decorators = "".join(
                line for line in decorators.splitlines(True)
                if line != "@_coconut.async_generator.async_generator\n"
            )
            type_def_lines = []
            for i, type_def in enumerate(all_type_defs):
                is_overload = i < len(all_type_defs) - 1
                is_impl = len(all_type_defs) > 1 and not is_overload
                type_def = self.case_def_type_def_kind(type_def, is_impl, decl_async, decl_gen)
                type_def = self.deferred_code_proc(type_def)
                # (pyright doesn't report redefining overloads)
                if redefined_by_addpattern and not is_overload:
                    type_def = self.add_comment_to_first_line(type_def, " pyright: ignore[reportRedeclaration]")
                type_def_lines.append(
                    ("@_coconut.typing.overload\n" if is_overload else "")
                    + type_def_decorators
                    + type_def
                )
            if undotted_name is not None:
                type_def_lines.append("{func_name} = {def_name}".format(
                    func_name=func_name,
                    def_name=def_name,
                ))
            check_defs = [self.deferred_code_proc(check_def) for check_def in check_defs]
            if check_defs and in_method and undotted_name is None:
                # the exhaustiveness checks need to bind their arguments the same way the function does
                method_kind_decorators = "".join("@" + kind + "\n" for kind in self.method_kind_decorator_regex.findall(decorators))
                # (the methods that take their class first without being declared class methods, like __new__, bind it as class methods do)
                if not method_kind_decorators and func_name in implicit_cls_methods:
                    method_kind_decorators = "@classmethod\n"
                check_defs = [method_kind_decorators + check_def for check_def in check_defs]
            type_code = self.deferred_code_proc(type_param_code) + "\n".join(type_def_lines + check_defs)

        # add attribute to mark pattern-matching functions
        #  (after the typed case def's signatures get the other decorators, since type checkers see what it returns as taking anything,
        #  except for a pattern-matching __new__ that takes its class first, which they see as it's defined, so that they can see
        #  what it constructs; see match_func_first_arg)
        if is_match_func:
            is_cls_new = func_name == "__new__" and func_paramdef == cls_match_func_paramdef
            if match_params is None:
                decorators += "@_coconut_mark_new_as_match\n" if is_cls_new else "@_coconut_mark_as_match\n"  # binds most tightly
            else:
                # (what combines the patterns of an addpattern function only has a signature, and no annotations)
                annotated = not (addpattern or redefined_by_addpattern or is_stmt_lambda)
                decorators += (
                    ("@_coconut_new_match_params(" if is_cls_new else "@_coconut_match_params(")
                    + self.match_params_args(match_params, def_stmt if annotated else None, annotation_scope)
                    + ")\n"  # binds most tightly
                )

        # handle dotted function definition
        dotted_assign_comment = ""
        if undotted_name is not None:
            # type checkers don't allow assigning to methods or changing attributes' types, which is what addpattern on a dotted name does
            if addpattern:
                dotted_assign_comment = " " + self.type_ignore_comment()
            # (these go with the first line of the function, where a type: ignore for them would go)
            out += [
                def_stmt,
                func_code,
                "\n",
                self.mark_lines_with_ln(
                    handle_indentation(
                        '''
{def_name}.__name__ = _coconut_py_str("{undotted_name}")
{temp_var} = _coconut.getattr({def_name}, "__qualname__", None)
if {temp_var} is not None:
    {def_name}.__qualname__ = _coconut_py_str("{func_name}" if "." not in {temp_var} else {temp_var}.rsplit(".", 1)[0] + ".{func_name}")
                    ''',
                        add_newline=True,
                    ).format(
                        def_name=def_name,
                        func_name=func_name,
                        undotted_name=undotted_name,
                        temp_var=self.get_temp_var("qualname", loc),
                    ),
                    lineno(loc, original),
                ),
            ]
            # decorating the function must come after __name__ has been set,
            #  and if it's a copyclosure function, it has to happen outside the exec
            if not copyclosure:
                out += [func_name, " = ", call_decorators(decorators, def_name), dotted_assign_comment, self.wrap_loc(original, loc), "\n"]
                decorators = ""
            # (since the lines above go back to the first line of the function)
            if self.ln_number_regex.search(func_code):
                out = [self.back_to_last_line_number("".join(out), original, loc)]
        else:
            def_code = decorators + def_stmt + func_code
            decorators = ""
            # type checkers only allow redefining a function when the redefinition is conditional,
            #  so we put addpattern functions inside an always-true if (which changes nothing at runtime);
            #  the trailing pass keeps MyPy from treating the if as a conditional overload, since its
            #  overload merging crashes on a later redefinition of a decorated function of the same name
            #  (the pass goes with the def's line, like the rest of the def statement, rather than getting the next line's number
            #  or the function's last line's, which would make that line look like it goes on to the next statement, after which
            #  the next line gets its own number again)
            if addpattern:
                def_code = handle_indentation(
                    """
if True:
    {def_code}
    pass{def_ln_marker}
                    """,
                    add_newline=True,
                ).format(
                    def_code=def_code,
                    def_ln_marker=self.wrap_loc(original, loc),
                )
                def_code = self.back_to_last_line_number(def_code, original, loc)
            out.append(def_code)

        # handle copyclosure functions and type_code
        if copyclosure:
            vars_var = self.get_temp_var("func_vars", loc)
            func_from_vars = vars_var + '["' + def_name + '"]'
            # for dotted copyclosure function definition, decoration was deferred until now
            if decorators:
                func_from_vars = call_decorators(decorators, func_from_vars)
                decorators = ""
            code = match_defaults_code + "".join(out)
            match_defaults_code = ""
            # (locals() in a class body doesn't have the variables of the functions that the class is in)
            outer_names = []
            if annotation_scope == (True, True):
                outer_names += self.outer_func_names(func_scope["parent"], self.get_code_names(code))
                outer_names += OrderedDict.fromkeys(name for name in self.word_regex.findall(code) if name in self.class_store_vars)
            outer_vars_code = "".join(
                "try: " + vars_var + '.update({"' + name + '": ' + name + "})\nexcept _coconut.NameError: pass\n"
                for name in outer_names
            )
            # (the generated code goes with the first line of the function, rather than the generated lines after the
            #  function getting the next line's number, after which the next line gets its own number again)
            def_ln = lineno(loc, original)
            before_code, after_code = handle_indentation(
                '''
if TYPE_CHECKING:
    {type_code}
    {vars_var} = {{"{def_name}": {def_name}}}
else:
    {vars_var} = _coconut.globals().copy()
    {outer_vars_code}{vars_var}.update(_coconut.locals())
    _coconut_exec({code_str}, {vars_var})
{func_name} = {func_from_vars}{dotted_assign_comment}
                ''',
                add_newline=True,
            ).split("{type_code}")
            out = [
                self.back_to_last_line_number(
                    self.mark_lines_with_ln(before_code, def_ln)
                    + self.mark_first_line_with_ln(code if type_code is None else type_code, def_ln)
                    + self.mark_lines_with_ln(
                        after_code.format(
                            func_name=func_name,
                            def_name=def_name,
                            vars_var=vars_var,
                            outer_vars_code=outer_vars_code,
                            code_str=self.wrap_exec_str(code),
                            func_from_vars=func_from_vars,
                            dotted_assign_comment=dotted_assign_comment,
                        ),
                        def_ln,
                    ),
                    original,
                    loc,
                ),
            ]
        elif type_code:
            # the type checking code goes with the first line of the function
            def_ln = lineno(loc, original)
            before_code, after_code = handle_indentation(
                '''
if TYPE_CHECKING:
    {type_code}
else:
    {code}
                ''',
                add_newline=True,
            ).split("{code}")
            out = [
                self.mark_lines_with_ln(before_code.format(type_code=type_code), def_ln)
                + self.mark_first_line_with_ln("".join(out), def_ln)
                + after_code,
            ]

        if redefined_by_match_signature:
            def_ln = lineno(loc, original)
            sig_code = handle_indentation(
                """
if TYPE_CHECKING:
    @_coconut_match_signature({func_name}){type_ignore}
    def {func_name}({signature}): ...
                """,
                add_newline=True,
            ).format(
                func_name=func_name,
                signature=match_signature,
                type_ignore=self.type_ignore_comment(),
            )
            # (this goes with the first line of the function, followed by a line that goes back to the function's last line number)
            lazy_annotate_stmt = self.mark_lines_with_ln(sig_code, def_ln) + self.wrap_line_number(
                max([def_ln] + [int(ln) for ln in self.ln_number_regex.findall(self.with_raw_funcdefs("".join(out)))]),
            ) + "\n"

        internal_assert(not decorators, "unhandled decorators", decorators)
        if lazy_annotate_stmt:
            # the function might not end in a newline if it ends in a dedent
            if not out[-1].endswith("\n"):
                out.append("\n")
            out.append(lazy_annotate_stmt)
        return match_defaults_code + "".join(out)

    def modify_add_code_before(self, add_code_before_names, code_modifier):
        """Apply code_modifier to all the code corresponding to add_code_before_names."""
        for name in add_code_before_names:
            self.add_code_before[name] = code_modifier(self.add_code_before[name])
            replacement = self.add_code_before_replacements.get(name)
            if replacement is not None:
                self.add_code_before_replacements[name] = code_modifier(replacement)

    def add_code_before_marker_with_replacement(self, replacement, add_code_before, add_spaces=True, ignore_names=None):
        """Add code before a marker that will later be replaced."""
        # temp_marker will be set back later, but needs to be a unique name until then for add_code_before
        temp_marker = self.get_temp_var("add_code_before_marker")

        self.add_code_before[temp_marker] = add_code_before
        self.add_code_before_replacements[temp_marker] = replacement
        if ignore_names is not None:
            self.add_code_before_ignore_names[temp_marker] = ignore_names
        if add_spaces:
            # if we're adding spaces, modify the regex to remove them later
            self.add_code_before_regexes[temp_marker] = compile_regex(r"( |\b)%s( |\b)" % (temp_marker,))

        return " " + temp_marker + " " if add_spaces else temp_marker

    def compile_add_code_before_regexes(self):
        """Compile all add_code_before regexes."""
        for name in self.add_code_before:
            if name not in self.add_code_before_regexes:
                self.add_code_before_regexes[name] = compile_regex(r"\b%s\b" % (name,))
            if name not in self.add_code_before_is_word:
                word_match = self.word_regex.match(name)
                is_word = word_match is not None and word_match.end() == len(name)
                self.add_code_before_is_word[name] = is_word
                if not is_word:
                    self.add_code_before_nonword_names.append(name)

    def add_code_before_in_line_order(self, line):
        """Get the (name, raw code) of each add_code_before name in line, in the order of where each name first is in
        line.

        That's the order their code is added before line in, which only depends on the compiled code, whereas the order
        they were added to add_code_before in depends on the order their handlers ran in during parsing, including in
        failed attempts at parsing what they're in, which incremental parsing can skip by reusing their failures."""
        found = []
        for i, (name, raw_code) in enumerate(ordered(self.add_code_before.items())):
            match = self.add_code_before_regexes[name].search(line)
            if match is not None:
                found.append((match.start(), i, name, raw_code))
        found.sort()
        return [(name, raw_code) for _, _, name, raw_code in found]

    def could_add_code_before_in(self, line):
        """Whether any add_code_before regex could match line.

        For a name made only of word characters (as every name so far is), its regex (r'\\bname\\b' or
        r'( |\\b)name( |\\b)') matches exactly when the name is one of the line's whole words, which is much faster to
        check for every name at once than searching the line for each one."""
        if len(self.add_code_before_is_word) != len(self.add_code_before):
            return True
        for name in self.add_code_before_nonword_names:
            if self.add_code_before_regexes[name].search(line):
                return True
        for word in self.word_regex.findall(line):
            if word in self.add_code_before:
                return True
        return False

    def get_raw_funcdef(self, func_id):
        """Get (what goes before the given deferred function, its definition), unprocessed."""
        decorators, funcdef = self.get_ref("func", func_id)[2:4]
        defaults_match = self.match_defaults_regex.search(funcdef)
        if defaults_match:
            decorators = self.get_ref("match_defaults", defaults_match.group(1)) + decorators
        return decorators, funcdef

    def with_raw_funcdefs(self, inputstring):
        """Replace the deferred functions in the given code with their unprocessed definitions, for inspecting what the code defines."""
        out = []
        for raw_line in literal_lines(inputstring, True):
            bef_ind, line, aft_ind = split_leading_trailing_indent(raw_line)
            if line.startswith(funcwrapper):
                func_id = int(assert_remove_prefix(line, funcwrapper))
                line = "".join(self.get_raw_funcdef(func_id))
            out += [bef_ind, line, aft_ind]
        return "".join(out)

    def deferred_code_proc(self, inputstring, add_code_at_start=False, ignore_names=(), ignore_errors=False, no_replace_names=(), **kwargs):
        """Process all forms of previously deferred code. All such deferred code needs to be handled here so we can properly handle nested deferred code.

        The code for the add_code_before names in ignore_names has already been added (e.g. before the line that the code
        being processed is going to be added before), so it isn't added again, but what refers to them still needs to be
        replaced with their add_code_before_replacements, except in the code (and replacements) of the names in
        no_replace_names, where it already has been or mustn't be (e.g. in the code for a name, which defines it)."""
        put_code_to_add_before_in = kwargs.get("put_code_to_add_before_in", None)  # keep put_code_to_add_before_in in kwargs
        self.compile_add_code_before_regexes()

        out = []
        # the depth of the current line, and, for each depth, where the last statement at that depth starts in raw_lines and
        #  out (for adding code before an 'elif' or 'except' clause, which has to go before the whole statement it's in)
        depth = 0
        stmt_starts = {}
        # how many pieces of code have been added at the start (if add_code_at_start), in order, since later ones can use earlier ones
        num_at_start = 0
        raw_lines = tuple(literal_lines(inputstring, True))
        for i, raw_line in enumerate(raw_lines):
            bef_ind, line, aft_ind = split_leading_trailing_indent(raw_line)
            depth += ind_change(bef_ind)
            # (what a line ends with can have a line number after it)
            end_depth = depth + ind_change(line) + ind_change(aft_ind)
            is_clause = self.continuing_clause_regex.match(line) is not None

            # look for deferred errors
            while errwrapper in raw_line and unwrapper in raw_line.split(errwrapper, 1)[1]:
                pre_err_line, err_line = raw_line.split(errwrapper, 1)
                err_ref, post_err_line = err_line.split(unwrapper, 1)
                if not ignore_errors:
                    raise self.get_ref("error_maker", err_ref)()
                raw_line = pre_err_line + " " + post_err_line

            # look for functions
            if line.startswith(funcwrapper):
                func_id = int(assert_remove_prefix(line, funcwrapper))
                original, loc, decorators, funcdef, is_async, in_method, is_stmt_lambda, annotation_scope, func_scope = self.get_ref("func", func_id)

                # process inner code (we use tempsep to tell what was newly added before the funcdef)
                decorators = self.deferred_code_proc(decorators, add_code_at_start=True, ignore_names=ignore_names, no_replace_names=no_replace_names, **kwargs)
                raw_funcdef = self.deferred_code_proc(tempsep + funcdef, ignore_names=ignore_names, no_replace_names=no_replace_names, **kwargs)

                pre_funcdef, post_funcdef = raw_funcdef.split(tempsep)
                func_indent, func_code, func_dedent = split_leading_trailing_indent(post_funcdef, symmetric=True)

                # (the code of where statements is only hidden so that it doesn't get processed again, but proc_funcdef needs
                #  to see all of the function's code)
                func_code = self.base_passthrough_repl(func_code, wrap_char=early_passthrough_wrapper)

                try:
                    func_code = self.proc_funcdef(original, loc, decorators, func_code, is_async, in_method, is_stmt_lambda, annotation_scope, func_scope)
                except CoconutDeferredSyntaxError as err:
                    if not isinstance(original, InnerText):
                        raise
                    # (its location is one in the f-string's expression that the function is in)
                    raise self.make_syntax_err(err, original, after_parsing=True)

                out += [
                    bef_ind,
                    pre_funcdef,
                    func_indent,
                    func_code,
                    func_dedent,
                    aft_ind,
                ]

            # look for add_code_before regexes
            elif self.add_code_before and self.could_add_code_before_in(line):
                inner_ignore_names = ignore_names
                for name, raw_code in self.add_code_before_in_line_order(line):
                    regex = self.add_code_before_regexes[name]
                    # (replacing an earlier name can change the line)
                    if not regex.search(line):
                        continue
                    replacement = self.add_code_before_replacements.get(name)

                    # a name whose code has already been added still needs its replacement
                    if name in ignore_names:
                        if replacement is not None and name not in no_replace_names:
                            replacement = self.deferred_code_proc(replacement, ignore_names=ignore_names, no_replace_names=no_replace_names + (name,), **kwargs)
                            line, _ = regex.subn(lambda match: replacement, line)
                        continue

                    # once a name is found, don't add its code again for the same line
                    inner_ignore_names += (name,) + self.add_code_before_ignore_names.get(name, ())
                    # (the names that add_code_before_ignore_names gives for a name are already replaced in its code)
                    inner_no_replace_names = no_replace_names + (name,) + self.add_code_before_ignore_names.get(name, ())

                    # handle replacement
                    if replacement is not None:
                        replacement_ignore_names = inner_ignore_names
                        if name in self.add_code_before_already_added:
                            replacement_ignore_names += tuple(self.add_code_before)
                        replacement = self.deferred_code_proc(replacement, ignore_names=replacement_ignore_names, no_replace_names=inner_no_replace_names, **kwargs)
                        line, _ = regex.subn(lambda match: replacement, line)

                    if raw_code:
                        # process inner code
                        code_to_add = self.deferred_code_proc(raw_code, ignore_names=inner_ignore_names, no_replace_names=inner_no_replace_names, **kwargs)

                        # add code and update indents
                        if put_code_to_add_before_in is not None:
                            put_code_to_add_before_in[name] = code_to_add
                        elif add_code_at_start:
                            out.insert(num_at_start, code_to_add + "\n")
                            num_at_start += 1
                            stmt_starts = {stmt_depth: (stmt_i, stmt_start + 1) for stmt_depth, (stmt_i, stmt_start) in stmt_starts.items()}
                        elif is_clause and depth in stmt_starts:
                            stmt_i, stmt_start = stmt_starts[depth]
                            clause_ln = self.first_ln_in(raw_lines[i:])
                            if clause_ln is not None:
                                code_to_add = self.mark_lines_with_ln(code_to_add, clause_ln)
                                # (so that the start of the statement doesn't get the line number after the clause's)
                                if self.ln_number_regex.search(out[stmt_start]) is None:
                                    out[stmt_start] = self.mark_first_line_with_ln(out[stmt_start], self.first_ln_in(raw_lines[stmt_i:]))
                            out.insert(stmt_start, code_to_add + "\n")
                            stmt_starts[depth] = (stmt_i, stmt_start + 1)
                        else:
                            out += [bef_ind, code_to_add, "\n"]
                            bef_ind = ""

                out += [bef_ind, line, aft_ind]

            else:
                out += [bef_ind, line, aft_ind]

            # (blank lines, which can still have line numbers, and comments don't start a new statement)
            if not is_clause and line and not line.isspace() and not line.startswith(("#", lnwrapper)):
                stmt_starts[depth] = (i, len(out) - 2)
            depth = end_depth

        return "".join(out)

    def header_proc(self, inputstring, header="file", initial="initial", use_hash=None, **kwargs):
        """Add the header."""
        pre_header = self.getheader(initial, use_hash=use_hash, polish=False)
        source = self.header_source_path or self.filename
        if source is not None:
            pre_header = pre_header.replace(
                generated_file_comment,
                generated_file_from_source_comment.format(source=source),
                1,
            )
        main_header = self.getheader(header, polish=False)
        if self.minify:
            main_header = minify_header(main_header)
        # (the classes type checkers see anonymous namedtuples as, and the globals that they see tail-recursive methods store
        #  themselves in, are only needed for type checking whole files)
        if header != "none":
            inputstring = self.anon_namedtuple_types_code(inputstring) + self.method_tre_stores_code(inputstring) + inputstring
        out = pre_header + self.docstring + main_header + inputstring
        if self.future_annotations:
            out = out.replace("from __future__ import generator_stop\n", "from __future__ import generator_stop, annotations\n", 1)
        return out

    def renumber_temp_vars_proc(self, inputstring, **kwargs):
        """Number the temporary variables (see get_temp_var) in the order that they first appear in the compiled code.

        Otherwise, what they're numbered would depend on how many times the code that makes them was handled during
        parsing, which depends on what the parsing cache had in it (e.g. compiling with --cache could number them
        differently each time, and differently from compiling with --no-cache), rather than only on the compiled code.
        Only names that temporary variables were given are renamed, and those never appear in the source (see
        get_temp_var), so this can't change any of its strings or comments."""
        # (inner code, like the expressions of f-strings, is renumbered along with the code that it's in)
        if self.outer_ln is not None or not self.temp_var_bases:
            return inputstring
        temp_var_bases, self.temp_var_bases = self.temp_var_bases, {}

        def temp_var_in(found):
            """Get the temporary variable that the match of reserved_name_regex found starts with, if any."""
            for part in reserved_name_parts(found):
                if part in temp_var_bases:
                    return part
            return None

        new_names = {}
        next_nums = {}
        for match in reserved_name_regex.finditer(inputstring):
            name = temp_var_in(match.group())
            if name is None or name in new_names:
                continue
            base_name = temp_var_bases[name]
            num = next_nums.get(base_name, self.temp_var_start_counts.get(base_name, 0))
            new_name = reserved_prefix + "_" + base_name + "_" + str(num)
            while new_name in self.source_reserved_names:
                num += 1
                new_name = reserved_prefix + "_" + base_name + "_" + str(num)
            new_names[name] = new_name
            next_nums[base_name] = num + 1
        # (so that the interpreter's next input numbers its temporary variables after the ones this one used)
        for base_name in set(temp_var_bases.values()):
            self.temp_var_counts[base_name] = next_nums.get(base_name, self.temp_var_start_counts.get(base_name, 0))
        if all(old_name == new_name for old_name, new_name in new_names.items()):
            return inputstring

        def rename(match):
            found = match.group()
            name = temp_var_in(found)
            if name is None:
                return found
            return new_names[name] + found[len(name):]
        return reserved_name_regex.sub(rename, inputstring)

    def polish(self, inputstring, final_endline=True, **kwargs):
        """Does final polishing touches."""
        return inputstring.rstrip() + ("\n" if final_endline else "")

    def compiled_code_runs_here(self):
        """Whether the Python running the compiler can run code compiled for the current target."""
        target_vers = get_vers_for_target(self.target)
        return sys.version_info[:2] in target_vers or on_new_python and target_vers[-1] == supported_py3_vers[-1]

    def python_check_proc(self, inputstring, header="file", python_check=None, **kwargs):
        """Compile the compiled code of a whole module (or, if python_check, of a block of code without a header,
        as for the interpreter) with Python's own compiler, so that the errors only it finds (e.g. 'return' outside
        a function) point at the Coconut source when compiling, rather than at the compiled code when it's run."""
        if python_check is None:
            python_check = header != "none"
        if (
            not python_check
            or self.outer_ln is not None
            # (passthroughs can be code for something other than Python, like Cython)
            or self.user_passthrough
            or not self.compiled_code_runs_here()
        ):
            return inputstring
        # (the header is left out, since compiling it takes longer than compiling most code, except for
        #  its __future__ imports, which can change what Python accepts)
        future_imports = get_future_imports(self.target, self.no_wrap)
        if self.future_annotations:
            future_imports = future_imports.replace("from __future__ import generator_stop\n", "from __future__ import generator_stop, annotations\n", 1)
        code = "# -*- coding: utf-8 -*-\n" + self.docstring + future_imports + inputstring
        try:
            with warnings.catch_warnings(record=True) as python_warnings:
                warnings.simplefilter("always")
                compile(
                    code.encode("utf-8") if PY2 else code,
                    self.filename or "<string>",
                    "exec",
                    # (code at the top level of a module can use await where it's run like a notebook cell, e.g. in IPython)
                    getattr(ast, "PyCF_ALLOW_TOP_LEVEL_AWAIT", 0),
                    dont_inherit=True,
                )
        except SyntaxError as err:
            raise self.make_python_syntax_err(err, code)
        # (anything else, e.g. code nested too deeply for Python's compiler, is left for Python to report when the code is run)
        except Exception:
            logger.log_exc()
        else:
            for warning in python_warnings:
                self.warn_python_warning(warning, code)
        return inputstring

    def find_python_err_ln(self, code_lines, line_ind):
        """Find the line of Coconut source that the given line of compiled code came from, or None if it can't be found."""
        ln = None
        if self.line_numbers or self.keep_lines:
            # (the nearest line at or before it that has a line number)
            for line in reversed(code_lines[:line_ind + 1]):
                ln = self.compiled_line_src_ln(line)
                if ln is not None:
                    break
        else:
            # (without line number comments, use the source line that the compiled line is a copy of, if there's just one)
            code_part = rem_comment(code_lines[line_ind]).strip()
            if code_part:
                copied_lns = [i + 1 for i, line in enumerate(self.original_lines) if rem_comment(line).strip() == code_part]
                if len(copied_lns) == 1:
                    ln, = copied_lns
        if ln is None or not 1 <= ln <= len(self.original_lines):
            return None
        return ln

    def compiled_line_src_ln(self, line):
        """Get the line of Coconut source that the given line of compiled code says it came from, if it does
        (which requires line numbers or kept lines)."""
        if self.line_numbers and not self.keep_lines and not self.minify:
            # (the line number comment comes after any other comments, which could start with numbers)
            ln_match = re.search(r"#(\d+) \(line in Coconut source\)\s*$", line)
            return int(ln_match.group(1)) if ln_match else None
        return extract_line_num_from_comment(line)

    def python_err_source_loc(self, ln, text="", code_lines=None):
        """Get (original source, start, end, line number) of text in source line ln, if text is there just once,
        or else of the whole line (also looking for text in the lines after ln that don't have compiled lines of their own,
        like the rest of a statement in brackets, if code_lines, the lines of the compiled code, are given, and then in the
        rest of the statement that ln is part of, if it spans several lines)."""
        original = "\n".join(self.original_lines)
        # [(first line, last line), ...] of what to look for text in
        line_ranges = [(ln, ln)]
        if text and code_lines is not None and (self.line_numbers or self.keep_lines):
            later_lns = [src_ln for src_ln in (self.compiled_line_src_ln(line) for line in code_lines) if src_ln is not None and src_ln > ln]
            line_ranges = [(ln, min(later_lns) - 1 if later_lns else len(self.original_lines))]
            line_ranges += sorted(
                (first_ln, continued_lines[-1][0])
                for first_ln, continued_lines in self.continued_lines.items()
                if first_ln <= ln <= continued_lines[-1][0]
            )
        for first_ln, last_ln in line_ranges:
            source_lines = "\n".join(self.original_lines[first_ln - 1:last_ln])
            if text and source_lines.count(text) == 1:
                text_ind = source_lines.index(text)
                loc = sum(len(line) + 1 for line in self.original_lines[:first_ln - 1]) + text_ind
                endpoint = loc + len(text)
                ln = first_ln + source_lines.count("\n", 0, text_ind)
                break
        else:
            line_start = sum(len(line) + 1 for line in self.original_lines[:ln - 1])
            source_line = self.original_lines[ln - 1]
            loc = line_start + len(source_line) - len(source_line.lstrip())
            endpoint = line_start + len(source_line.rstrip())
        return original, loc, endpoint, ln

    def make_python_syntax_err(self, err, code):
        """Make a CoconutSyntaxError for a SyntaxError that Python's compiler raised for compiled code,
        pointing at the Coconut source line that the compiled line came from."""
        message = err.msg or "invalid syntax"
        if message.startswith("duplicate ") and "'_'" in message:
            message += " (only pattern-matching functions can have several parameters called '_', as in 'match def (_, _) => ...')"
        code_lines = code.split("\n")
        line_ind = clip((err.lineno or 1) - 1, min=0, max=len(code_lines) - 1)
        compiled_line = code_lines[line_ind]

        # find the text that the error points at in the compiled line
        text = ""
        if err.offset:
            start = err.offset - 1
            end_offset = getattr(err, "end_offset", None)
            if getattr(err, "end_lineno", None) == err.lineno and end_offset is not None and end_offset > err.offset:
                text = compiled_line[start:end_offset - 1]
            else:
                word = re.match(r"\w+|\S", compiled_line[start:])
                if word:
                    text = word.group()
            text = rem_comment(text).strip()

        ln = self.find_python_err_ln(code_lines, line_ind)
        if ln is None:
            code_part = rem_comment(compiled_line).rstrip()
            point = code_part.find(text) if text else -1
            return CoconutSyntaxError(
                message,
                code_part,
                point if point >= 0 else len(code_part) - len(code_part.lstrip()),
                extra="in the compiled Python",
                endpoint=point + len(text) if point >= 0 else len(code_part),
                filename=self.filename,
            )
        original, loc, endpoint, ln = self.python_err_source_loc(ln, text, code_lines)
        return self.make_err(CoconutSyntaxError, message, original, loc, ln=ln, reformat=False, endpoint=endpoint)

    # (Python 3.12+ quotes the escape sequence, while older versions don't, 3.14+ puts it first,
    #  and PyPy 3.10 and older leave out its backslash)
    invalid_escape_warning_regexes = (
        lazy_compile_regex(r"invalid (?P<octal>octal )?escape sequence '?\\?(?P<escape>.+?)'?$"),
        lazy_compile_regex(r'"\\?(?P<escape>.+?)" is an invalid (?P<octal>octal )?escape sequence\.'),
    )

    def warn_python_warning(self, warning, code):
        """Show a warning that Python's compiler gave for compiled code (e.g. for 'x is 1') as a
        CoconutSyntaxWarning (or, with --strict, an error) at the Coconut source line it's about."""
        if not issubclass(warning.category, (SyntaxWarning, DeprecationWarning)) or not warning.lineno:
            return
        message = str(warning.message)
        # (Coconut gives its own warning about return, break, and continue in finally blocks, for any target)
        if "in a 'finally' block" in message:
            return
        code_lines = code.split("\n")
        if not 1 <= warning.lineno <= len(code_lines):
            return
        ln = self.find_python_err_ln(code_lines, warning.lineno - 1)
        # (warnings about code that isn't from a line of the source are left out)
        if ln is None:
            return
        # (pointing at an invalid escape sequence, if the warning is about one, and suggesting escaping its backslash,
        #  which gives the string the same value, except for octal escapes, which mean a character)
        text = suggestion = escape_match = None
        for escape_regex in self.invalid_escape_warning_regexes:
            escape_match = escape_regex.match(message)
            if escape_match:
                text = "\\" + escape_match.group("escape")
                break
        message += " (add '# NOQA' to suppress)"
        original, loc, endpoint, text_ln = self.python_err_source_loc(ln, text, code_lines)
        # (warnings with a NOQA comment on the line they're about, or on the first line of its statement, are left out too)
        if self.noqa_regex.search(self.original_lines[ln - 1]) or self.noqa_regex.search(self.original_lines[text_ln - 1]):
            return
        ln = text_ln
        if escape_match and not escape_match.group("octal") and original[loc:endpoint] == text:
            suggestion = (text, "\\" + text)
        if self.strict:
            raise self.make_err(
                CoconutStyleError,
                message,
                original,
                loc,
                ln=ln,
                reformat=False,
                endpoint=endpoint,
                extra="remove --strict to downgrade to a warning",
                suggestion=suggestion,
            )
        self.syntax_warning(message, original, loc, ln=ln, reformat=False, endpoint=endpoint, suggestion=suggestion)

# end: PROCESSORS
# -----------------------------------------------------------------------------------------------------------------------
# HANDLERS:
# -----------------------------------------------------------------------------------------------------------------------

    call_start_regex = lazy_compile_regex(r"[\w.$ \t]*\(", re.U)

    def check_lambda_blocks(self, original, loc, kwd_args):
        """Raise the right error for a positional argument that comes after the given (compiled) keyword arguments of the call
        at loc if they're only there because of lambdas with blocks in them (see lambda_blocks)."""
        # (loc is where the call, its parentheses, or its first argument starts)
        call_match = self.call_start_regex.match(original, loc)
        open_index = call_match.end() - 1 if call_match else unclosed_bracket(original, loc)
        if open_index is None:
            return
        blocks = {name: (lambda_loc, message) for lambda_loc, _, name, message in lambda_blocks(original, open_index)}
        kwd_names = [kwd_arg.split("=", 1)[0] for kwd_arg in kwd_args]
        if all(name in blocks for name in kwd_names):
            lambda_loc, message = blocks[kwd_names[0]]
            raise CoconutDeferredSyntaxError(message, lambda_loc, r"[^\x0c]*?=>")

    def split_function_call(self, original, loc, tokens, keep_order=False):
        """Split into positional arguments and keyword arguments.

        With keep_order, keyword arguments after double star unpacking stay after it (in dubstar_args) when the target
        supports that (3.5+), since moving them would change the order they're evaluated in and the order of the **kwargs
        the function gets (PEP 468)."""
        pos_args = []
        star_args = []
        kwd_args = []
        dubstar_args = []
        keep_kwd_order = keep_order and self.target_info >= (3, 5)
        for arg in tokens:
            kwd_dest = dubstar_args if keep_kwd_order and dubstar_args else kwd_args
            argstr = "".join(arg)
            if len(arg) == 1:
                if kwd_args or dubstar_args:
                    if not dubstar_args:
                        self.check_lambda_blocks(original, loc, kwd_args)
                    raise CoconutDeferredSyntaxError(
                        "positional arguments must come before keyword arguments",
                        loc,
                        arg_span_regex(re.escape(argstr)) + r"(?=[ \t\f]*[,)])",
                    )
                elif star_args:
                    # if we've already seen a star arg, this pos arg has to stay after it
                    #  (natively on 3.5+, otherwise by making it a star arg)
                    if self.target_info >= (3, 5):
                        star_args.append(argstr)
                    else:
                        star_args.append("*(" + argstr + ",)")
                else:
                    pos_args.append(argstr)
            elif len(arg) == 2:
                if arg[0] == "*":
                    # star args can come after keyword args (but not double star args), and are
                    #  always evaluated before keyword args, so they can be moved before them
                    if dubstar_args:
                        raise CoconutDeferredSyntaxError(
                            "star unpacking must come before double star unpacking",
                            loc,
                            arg_span_regex(r"\*[ \t\f]*" + re.escape(arg[1])),
                        )
                    star_args.append(argstr)
                elif arg[0] == "**":
                    dubstar_args.append(argstr)
                elif arg[1] == "=":
                    kwd_dest.append(arg[0] + "=" + arg[0])
                elif arg[0] == "...":
                    shorthand_loc, shorthand_endpoint = self.find_span(original, loc, r"\.\.\.\s*=\s*" + re.escape(arg[1]) + r"(?!\w)")
                    self.strict_err_or_warn(
                        "'...={name}' shorthand is deprecated, use '{name}=' shorthand instead".format(name=arg[1]),
                        original,
                        shorthand_loc,
                        noqa_able=True,
                        suggestion=("...=" + arg[1], arg[1] + "="),
                        endpoint=shorthand_endpoint,
                    )
                    kwd_dest.append(arg[1] + "=" + arg[1])
                else:
                    kwd_dest.append(argstr)
            else:
                raise CoconutInternalException("invalid function call argument", arg)

        # universalize multiple unpackings
        if self.target_info < (3, 5):
            if len(star_args) > 1:
                star_args = ["*_coconut.itertools.chain(" + ", ".join(arg.lstrip("*") for arg in star_args) + ")"]
            if len(dubstar_args) > 1:
                dubstar_args = ["**_coconut_dict_merge(" + ", ".join(arg.lstrip("*") for arg in dubstar_args) + ", for_func=True)"]

        return pos_args, star_args, kwd_args, dubstar_args

    def function_call_handle(self, original, loc, tokens):
        """Enforce properly ordered function parameters."""
        return "(" + join_args(*self.split_function_call(original, loc, tokens, keep_order=True)) + ")"

    def methodcaller_call_args_handle(self, original, loc, tokens):
        """Process the arguments of a method call implicit partial like .method(args)."""
        return join_args(*self.split_function_call(original, loc, tokens, keep_order=True))

    def get_partial_func(self, args, func):
        """Get the name of the partial function for partially applying the given compiled function to the given
        compiled arguments (see partial_func_for).

        Partials of built-ins like map (e.g. map$(.+1)) only get the types that check their function against the
        iterables each call gives when not compiling for MyPy (--use-mypy-types, which --mypy implies), since MyPy
        can't solve those types when they're composed (e.g.
        making filter$(. > 0) ..> list take an Iterable[Never])."""
        return partial_func_for(args, None if self.use_mypy_types else func)

    def pipe_item_split(self, original, loc, tokens):
        """Process a pipe item, which could be a partial, an attribute access, a method call, or an expression.

        Return (type, split) where split is, for each type:
            - expr: (expr,)
            - partial: (func, pos_args, kwd_args)
            - implicit partial: the steps of an attribute access, method call, and/or indexing implicit partial
                (see implicit_partial_split)
            - right op partial: (op, arg)
            - right arr concat partial: (op, arg)
            - update: (update_tuple,)
            - await: ()
            - namedexpr: (varname,)
        """
        # list implies artificial tokens, which must be expr
        if isinstance(tokens, list) or "expr" in tokens:
            internal_assert(len(tokens) == 1, "invalid pipe item", tokens)
            return "expr", tokens
        elif "partial" in tokens:
            func, args = tokens
            pos_args, star_args, kwd_args, dubstar_args = self.split_function_call(original, loc, args, keep_order=True)
            return "partial", (func, join_args(pos_args, star_args), join_args(kwd_args, dubstar_args))
        elif "implicit partial" in tokens or "paren implicit partial" in tokens:
            return "implicit partial" if "implicit partial" in tokens else "paren implicit partial", implicit_partial_split(tokens)
        elif "op partial" in tokens:
            inner_toks, = tokens
            self.check_partial_op_precedence(original, loc, inner_toks)
            if "left partial" in inner_toks:
                _, arg, _, op, _ = inner_toks
                return "partial", (op, arg, "")
            elif "right partial" in inner_toks:
                _, op, _, arg, _ = inner_toks
                return "right op partial", (op, arg)
            else:
                raise CoconutInternalException("invalid op partial tokens in pipe_item", inner_toks)
        elif "update" in tokens:
            path, op, value = tokens
            return "update", (update_section_item(tokens), (path, op, value))
        elif "arr concat partial" in tokens:
            inner_toks, = tokens
            if "left arr concat partial" in inner_toks:
                arg, op = inner_toks
                internal_assert(op.lstrip(";") == "", "invalid arr concat op", op)
                return "partial", ("_coconut_arr_concat_op", str(len(op)) + ", " + arg, "")
            elif "right arr concat partial" in inner_toks:
                op, arg = inner_toks
                internal_assert(op.lstrip(";") == "", "invalid arr concat op", op)
                return "right arr concat partial", (op, arg)
            else:
                raise CoconutInternalException("invalid arr concat partial tokens in pipe_item", inner_toks)
        elif "await" in tokens:
            internal_assert(len(tokens) == 1 and tokens[0] == "await", "invalid await pipe item tokens", tokens)
            return "await", ()
        elif "namedexpr" in tokens:
            if self.target_info < (3, 8):
                raise self.make_err(
                    CoconutTargetError,
                    "named expression partial in pipe only supported for targets 3.8+",
                    original,
                    loc,
                    target="38",
                )
            varname, = tokens
            return "namedexpr", (varname,)
        else:
            raise CoconutInternalException("invalid pipe item tokens", tokens)

    def check_none_coalesce_operands(self, original, tokens):
        """Warn about any unparenthesized ?? expression in the given operands and operators of a lower-precedence operator,
        since Coconut v4 will follow Python 3.16 (PEP 824) in giving ?? a lower precedence than or (i.e. than all such operators)."""
        for i, tok in enumerate(tokens):
            # (pipe operands are groups)
            if isinstance(tok, ParseResults) and len(tok) == 1:
                tok = tok[0]
            if not isinstance(tok, NoneCoalesceResult):
                continue
            neighbor_ops = [
                tokens[j] for j in (i - 1, i + 1)
                if 0 <= j < len(tokens) and isinstance(tokens[j], str) and not isinstance(tokens[j], NoneCoalesceResult)
            ]
            self.strict_err_or_warn(
                "unparenthesized None-coalescing operator '??' next to '{op}' will group differently in Coconut v4, which, like Python 3.16, gives '??' a lower precedence than 'or' (wrap the '??' expression in parentheses to keep its current meaning)".format(
                    op=neighbor_ops[0].strip() if neighbor_ops else "an operator",
                ),
                original,
                tok.loc,
                noqa_able=True,
            )

    def check_pipe_into_call(self, loc, func, composed=False):
        """Note a pipe into a call of a built-in with too few arguments, like xs |> map(f) (where xs |> map$(f) is meant),
        which calls what the built-in returns rather than the built-in, to warn about once the whole file has been parsed
        (unless the built-in's name is assigned or imported somewhere in it); likewise for compositions of such calls,
        like map(f) ..> list, if composed."""
        name = func.split("(", 1)[0]
        min_args = pipe_into_call_builtin_min_args.get(name)
        if min_args is None or not func.endswith(")"):
            return
        # (strings are placeholders while parsing; print is a function, even on Python 2)
        try:
            call = compile(
                re.sub(strwrapper + r"\d+" + unwrapper, "''", func),
                "<string>",
                "eval",
                ast.PyCF_ONLY_AST | __future__.print_function.compiler_flag,
            ).body
        except SyntaxError:
            return
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == name):
            return
        # (unpacked arguments could be enough arguments; Python 2 keeps them in starargs and kwargs)
        if (
            getattr(call, "starargs", None) is not None
            or getattr(call, "kwargs", None) is not None
            or any(isinstance(arg, getattr(ast, "Starred", ())) for arg in call.args)
            or any(keyword.arg is None for keyword in call.keywords)
        ):
            return
        if len(call.args) < min_args:
            self.pipe_into_calls.append((name, func, loc, composed))

    def check_type_union_call(self, original, loc, func, call_args, prev_trailers):
        """Warn about a call of cast, isinstance, or issubclass (the compiled func, with its compiled call_args, in the
        item at loc after prev_trailers) whose type is a top-level 'A | B', when targeting Pythons below 3.10: '|' only
        works between types on Python 3.10+, and Coconut only compiles it to typing.Union where it knows it's between
        types (in type annotations, type aliases and type parameters), since elsewhere it could just as well be between,
        e.g., ints or sets."""
        name = func.rsplit(".", 1)[-1]
        # (isinstance and issubclass are only checked as the built-ins, not as methods)
        if name != func and name != "cast":
            return
        arg_index = type_union_call_arg_indices[name]
        # (strings are placeholders while parsing)
        try:
            call = compile(
                "_coconut_f" + re.sub(strwrapper + r"\d+" + unwrapper, "''", call_args),
                "<string>",
                "eval",
                ast.PyCF_ONLY_AST | __future__.print_function.compiler_flag,
            ).body
        except SyntaxError:
            return
        if not isinstance(call, ast.Call) or len(call.args) <= arg_index:
            return
        # (a star argument before it could be any number of arguments; Python 2 keeps those in starargs)
        if getattr(call, "starargs", None) is not None or any(
            isinstance(arg, getattr(ast, "Starred", ())) for arg in call.args[:arg_index + 1]
        ):
            return
        type_arg = call.args[arg_index]
        if not (isinstance(type_arg, ast.BinOp) and isinstance(type_arg.op, ast.BitOr)):
            return
        num_types = count_bitor_operands(type_arg)

        # (this call is the one after the other calls of name in prev_trailers, as in x.cast(1).cast(A | B, y))
        skip = sum(
            1 for i, trailer in enumerate(prev_trailers[:-1])
            if trailer == "." + name and isinstance(prev_trailers[i + 1], str) and prev_trailers[i + 1].startswith("(")
        )
        arg_loc, arg_endpoint = self.find_call_arg(original, loc, name, skip, arg_index)
        types = None
        if arg_loc is None:
            arg_loc, arg_endpoint, shown_arg = loc, False, "A | B"
        else:
            arg_snip = original[arg_loc:arg_endpoint]
            shown_arg = self.reformat(arg_snip, ignore_errors=True, for_display=True)
            # (only if all its operands can be found)
            operands = split_bitor_operands(arg_snip)
            if len(operands) == num_types:
                types = [self.reformat(operand, ignore_errors=True, for_display=True) for operand in operands]
        # (on one line, for arguments that span several)
        one_line_arg = re.sub(r"\s*\n\s*", " ", shown_arg)
        if name == "cast":
            fix = "use a type alias ('type Alias = {arg}', then 'cast(Alias, ...)') or 'typing.Union[{items}]' instead".format(
                arg=one_line_arg,
                items=", ".join(types) if types is not None else "A, B",
            )
            suggestion = None
        else:
            fix = "use a tuple of the types instead ('{name}(..., ({items}))')".format(
                name=name,
                items=", ".join(types) if types is not None else "A, B",
            )
            suggestion = None if types is None or "\n" in shown_arg else (shown_arg, "(" + ", ".join(types) + ")")
        self.strict_err_or_warn(
            "'{arg}' as a type outside of type annotations and type aliases needs Python 3.10+, so this call of '{name}' raises a TypeError on the older Pythons that the current target supports; {fix}, or compile with '--target 3.10'".format(
                arg=one_line_arg,
                name=name,
                fix=fix,
            ),
            original,
            arg_loc,
            noqa_able=True,
            endpoint=arg_endpoint,
            suggestion=suggestion,
        )

    def find_call_arg(self, original, loc, name, skip, arg_index):
        """Find the arg_index-th argument of the call of name in the item at loc (after skip other calls of name in it),
        returning (where it starts, where it ends), without any whitespace or comments around it, or (None, None) if it
        can't be found."""
        # (strings and comments are placeholders, so the brackets can just be counted)
        depth = 0
        paren_loc = None
        i = loc
        while i < len(original):
            c = original[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
                if depth < 0:
                    return None, None
            elif (
                depth == 0
                and original.startswith(name, i)
                and (i == 0 or not (original[i - 1].isalnum() or original[i - 1] == "_"))
            ):
                after = i + len(name)
                while after < len(original) and original[after] in " \t":
                    after += 1
                if after < len(original) and original[after] == "(":
                    if skip == 0:
                        paren_loc = after
                        break
                    skip -= 1
                    i = after
                    continue
            i += 1
        if paren_loc is None:
            return None, None
        # (split the arguments at the commas between them)
        depth = 0
        arg_start = paren_loc + 1
        args_found = 0
        for i in range(paren_loc + 1, len(original)):
            c = original[i]
            if c in "([{":
                depth += 1
            elif c in ")]}" and depth > 0:
                depth -= 1
            elif depth == 0 and c in ",)":
                if args_found == arg_index:
                    arg = original[arg_start:i]
                    start = arg_start + len(arg_padding_start_regex.match(arg).group(0))
                    end = arg_start + len(arg_padding_end_regex.sub("", arg))
                    if start >= end:
                        return None, None
                    return start, end
                if c == ")":
                    return None, None
                args_found += 1
                arg_start = i + 1
        return None, None

    def find_pipe_into_call(self, original, loc, name, skip):
        """Find the call of name that's piped into in the pipeline at loc, or composed in the composition at loc
        (skipping the first skip of them), returning (where it starts, where it ends, its source) or (None, None, None)
        if it can't be found."""
        for ref in sorted(self.name_info[name]["referenced"]):
            if ref < loc:
                continue
            match = pipe_into_call_start_regex.match(original, ref)
            if match is None or match.group(1) != name:
                continue
            # (strings and comments are placeholders, so the parentheses can just be counted)
            depth = 0
            end = None
            for i in range(match.end() - 1, len(original)):
                if original[i] in "([{":
                    depth += 1
                elif original[i] in ")]}":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
            if end is None:
                continue
            # (piped into or composed, from before or after)
            before, after = original[:ref].rstrip(), original[end:].lstrip()
            if not (
                forward_pipe_end_regex.search(before)
                or backward_pipe_start_regex.match(after)
                or compose_op_end_regex.search(before)
                or compose_op_start_regex.match(after)
            ):
                continue
            if skip:
                skip -= 1
                continue
            return ref, end, self.reformat(original[ref:end], ignore_errors=True)
        return None, None, None

    def warn_pipe_into_call(self, original, loc, name, call, composed=False, endpoint=False):
        """Warn about a pipe into a call of a built-in with too few arguments, like xs |> map(f),
        or, if composed, a composition of one, like map(f) ..> list."""
        # (fixed by replacing the call as it's written, or, if it spans several lines, by adding the '$')
        if not call.split("(", 1)[1][:-1].strip():
            suggestion = (call, name)
        elif "\n" in call:
            suggestion = (name + "(", name + "$(")
        else:
            suggestion = (call, name + "$" + call[len(name):])
        # (on one line, for calls that span several)
        # (a function rather than r"\1\2" as the replacement, since Python 2 can't fill in a group that didn't match)
        call = re.sub(r"([(\[{]) | ([)\]}])", lambda match: match.group(1) or match.group(2), re.sub(r"\s*\n\s*", " ", call))
        args = call.split("(", 1)[1][:-1]
        if not args.strip():
            fix = "leave off the parentheses ('" + name + "')"
        else:
            fix = "use partial application ('" + name + "$(" + args + ")')"
        if composed:
            msg = "composing '{call}' composes what '{call}' returns, not '{name}' itself, which raises a TypeError; to compose '{name}', {fix}"
        else:
            msg = "piping into '{call}' calls what '{call}' returns with what's piped in, not '{name}' itself, which raises a TypeError; to pipe into '{name}', {fix}"
        self.strict_err_or_warn(
            msg.format(
                call=call,
                name=name,
                fix=fix,
            ),
            original,
            loc,
            noqa_able=True,
            endpoint=endpoint,
            suggestion=suggestion,
        )

    def warn_implicit_partial_operand(self, original, loc, partial, op, is_left=True, is_comparison=False, is_unary=False, in_section=False):
        """Warn that the given attribute access or indexing implicit partial (e.g. .x) is an operand of op, which then gets the
        function itself, not what it returns: a comparison compares the function, and any other operator raises a TypeError.

        in_section is for when it's the operand of an operator section, as in (.x + .), which makes a function of the
        other operand, so what's meant takes both what the implicit partial is applied to and the other operand."""
        applied_to = partial[1:] if partial[1] in "[$" else partial
        if in_section:
            fix = "a lambda ('(a, b) => " + ("a" + applied_to + " " + op + " b" if is_left else "a " + op + " b" + applied_to) + "')"
        elif is_unary:
            fix = (
                "an implicit lambda ('(=> " + op + "_" + applied_to + ")')"
                # ((+) isn't unary, so there's no operator function to compose with for unary +)
                + (" or function composition ('(" + partial + ") ..> (" + op + ")')" if op in ("-", "~") else "")
            )
        else:
            fix = (
                "an implicit lambda ('(=> " + ("_" + applied_to + " " + op + " ..." if is_left else "... " + op + " _" + applied_to) + ")')"
                + " or function composition ('(" + partial + ") ..> (" + (". " + op + " ..." if is_left else "... " + op + " .") + ")')"
            )
        # (pointing at the implicit partial and the operator, if they can be found on the line)
        loc, endpoint = self.find_span(original, loc, (
            re.escape(op) + r"\s*" + re.escape(partial) if is_unary or not is_left
            else re.escape(partial) + r"\s*" + re.escape(op)
        ))
        self.strict_err_or_warn(
            "{what} implicit partial '{partial}' {does} (this will be a syntax error in Coconut v4); to {do} what it returns, use {fix}".format(
                what="comparison with" if is_comparison else "'" + op + "' with",
                partial=partial,
                does=(
                    "compares the function itself, not what it returns" if is_comparison
                    else "applies '" + op + "' to the function itself, not what it returns, which raises a TypeError"
                ),
                do="compare" if is_comparison else "apply '" + op + "' to",
                fix=fix,
            ),
            original,
            loc,
            noqa_able=True,
            endpoint=endpoint,
        )

    def find_span(self, original, loc, regex):
        """Get (loc, endpoint) for an error pointing at the first match of regex (or of its first group, if it has one)
        on the rest of the line from loc, or (loc, None), for the default endpoint, if there isn't one."""
        line_end = original.find("\n", loc)
        span_match = re.compile(regex).search(original, loc, len(original) if line_end == -1 else line_end)
        if span_match is None:
            return loc, None
        group = 1 if span_match.re.groups else 0
        return span_match.start(group), span_match.end(group)

    def check_implicit_partial_operands(self, original, loc, tokens, is_comparison=False):
        """Warn about any attribute access or indexing implicit partial (e.g. .x) that's an operand of the operators
        in tokens (alternating operands and operators)."""
        for i in range(0, len(tokens), 2):
            operand = tokens[i]
            if isinstance(operand, ImplicitPartialResult) and operand.display is not None:
                is_left = i + 1 < len(tokens)
                op = (tokens[i + 1] if is_left else tokens[i - 1]).strip()
                self.warn_implicit_partial_operand(original, loc, operand.display, op, is_left=is_left, is_comparison=is_comparison)
                break

    def unary_and_power_handle(self, original, loc, tokens):
        """Process factors (unary operators applied to a power) and the right sides of ** (which can also start with unary
        operators), checking for attribute access and indexing implicit partials."""
        for i, tok in enumerate(tokens):
            if isinstance(tok, ImplicitPartialResult) and tok.display is not None:
                # (** binds tighter than the unary operators before it, as in -.x**2, so check it first)
                if i + 1 < len(tokens):
                    self.warn_implicit_partial_operand(original, loc, tok.display, "**")
                elif i > 0 and tokens[i - 1] != "**":
                    self.warn_implicit_partial_operand(original, loc, tok.display, tokens[i - 1], is_unary=True)
                elif i > 0:
                    self.warn_implicit_partial_operand(original, loc, tok.display, "**", is_left=False)
                break
        return "".join(tokens)

    def comparison_handle(self, original, loc, tokens):
        """Process comparisons, checking for comparisons with attribute access and indexing implicit partials."""
        self.check_implicit_partial_operands(original, loc, tokens, is_comparison=True)
        return self.none_coalesce_neighbors_handle(original, loc, tokens)

    def binary_op_handle(self, original, loc, tokens):
        """Process +, -, <<, >>, &, ^, and | expressions, checking for attribute access and indexing implicit partials."""
        self.check_implicit_partial_operands(original, loc, tokens)
        return " ".join(tokens)

    def none_coalesce_neighbors_handle(self, original, loc, tokens):
        """Process comparisons, not, and, and or (which just join their tokens), checking their operands for ?? expressions."""
        self.check_none_coalesce_operands(original, tokens)
        return " ".join(tokens)

    def comp_pipe_item_handle(self, original, loc, tokens):
        """Process function composition pipes, checking their operands for ?? expressions
        and calls of built-ins with too few arguments."""
        self.check_none_coalesce_operands(original, tokens)
        for func in tokens[::2]:
            self.check_pipe_into_call(loc, func, composed=True)
        return comp_pipe_handle(loc, tokens)

    def compose_handle(self, original, loc, tokens):
        """Process function composition, checking for a Haskell-style range like '[1..10]' and for calls of built-ins
        with too few arguments."""
        if len(tokens) == 2 and all(re.match(r"\d[\d_]*\Z", func) for func in tokens):
            start, stop = tokens
            if re.search(r"[\w)\]]\[\s*\Z", original[:loc], re.U):
                instead = "for a slice, use ':', as in 'xs[" + start + ":" + stop + "]'"
            else:
                instead = "for the numbers from " + start + " to " + stop + ", use 'range(" + start + ", " + str(int(stop.replace("_", "")) + 1) + ")'"
            raise CoconutDeferredSyntaxError(
                "'..' composes functions, so '" + start + ".." + stop + "' isn't a range (" + instead + ")",
                loc,
                re.escape(start) + r"[ \t]*\.\.[ \t]*" + re.escape(stop) + r"(?![\w.])",
            )
        for func in tokens:
            self.check_pipe_into_call(loc, func, composed=True)
        return compose_expr_handle(tokens)

    def warn_in_place_method_pipe(self, original, loc, method, what_gets_none):
        """Warn about piping into a method that changes its object in place and returns None, like '.sort()', where
        what_gets_none (e.g. 'the rest of the pipeline') gets that None."""
        method_match = re.compile(r"\.[ \t]*" + method + r"[ \t]*\(").search(original, loc)
        self.strict_err_or_warn(
            "'.{method}()' {what} in place and returns None, so {what_gets_none} is None (use '{alternative}' to get a {adjective} copy instead)".format(
                method=method,
                what="sorts a list" if method == "sort" else "reverses a list",
                what_gets_none=what_gets_none,
                alternative=in_place_method_alternatives[method],
                adjective="sorted" if method == "sort" else "reversed",
            ),
            original,
            method_match.start() if method_match else loc,
            noqa_able=True,
            endpoint=method_match.end() - 1 if method_match else None,
        )

    def is_independent_expr(self, original, expr):
        """Whether evaluating the given compiled expression does nothing, and gives the same thing whatever has been run before
        it: whether it's a literal, a name that isn't assigned anywhere other than in its own scope, a lambda without
        defaults, or a tuple, list, set, or dict display of those."""
        expr = strip_enclosing_parens(expr)
        if self.is_literal_methodcaller_args(expr):
            return True
        if plain_name_regex.match(expr):
            return not re.search(r"\b(?:global|nonlocal)\b[^\n]*\b" + re.escape(expr) + r"\b", original)
        if is_lambda_expr(expr):
            return "=" not in expr.split(":", 1)[0]
        in_brackets = expr[:1] in ("[", "{") and split_at_top_level(expr, "", start=1, stop_at=close_chars)[1] == len(expr) - 1
        items = split_display(expr[1:-1] if in_brackets else expr)
        return (in_brackets or len(items) > 1) and all(self.is_independent_expr(original, item) for item in items)

    def can_swap_evaluation(self, original, expr, later_exprs):
        """Whether it can't make a difference that the given compiled expression is evaluated before later_exprs (each of which
        can also be unpacked, as in '*xs') rather than after them, assuming that operators and attributes that don't involve
        a call only compute a value."""
        return (
            all(self.is_independent_expr(original, later_expr) for later_expr in later_exprs) and ":=" not in expr
            or self.is_independent_expr(original, expr) and not any(":=" in later_expr for later_expr in later_exprs)
            # (including the code in f-strings and passthroughs)
            or not any(self.runs_code_regex.search(self.unhide_code(code)[0]) for code in [expr] + later_exprs)
        )

    def pipe_expr_handle(self, original, loc, tokens):
        """Process pipes, checking their operands for ?? expressions."""
        self.check_none_coalesce_operands(original, tokens)
        return self.pipe_handle(original, loc, tokens)

    def pipe_handle(self, original, loc, tokens, **kwargs):
        """Process pipe calls."""
        self.internal_assert(set(kwargs) <= set(("top", "outer", "value_used")), original, loc, "unknown pipe_handle keyword arguments", kwargs)
        top = kwargs.get("top", True)
        # (whether this is the whole pipeline, rather than the part of it before its last item, and if so, whether
        #  its value is used, as in 'ys = xs |> f' or 'xs |>= f', rather than it being an expression statement)
        outer = kwargs.get("outer", True)
        value_used = kwargs.get("value_used", None)
        if len(tokens) == 1:
            item = tokens.pop()
            if not top:  # defer to other pipe_handle call
                return item

            # we've only been given one operand, so we can't do any optimization, so just produce the standard object
            name, split_item = self.pipe_item_split(original, loc, item)
            if name == "expr":
                expr, = split_item
                return expr
            elif name == "partial":
                self.internal_assert(len(split_item) == 3, original, loc)
                func, pos_args, kwd_args = split_item
                # (a left operator section, e.g. (1+.), since other partials' functions are never bare operator functions)
                if not kwd_args and func in left_section_ops:
                    return left_section_func_for(func, pos_args) + "(" + join_args(split_item) + ")"
                return self.get_partial_func(join_args(split_item[1:]), func) + "(" + join_args(split_item) + ")"
            elif name in ("implicit partial", "paren implicit partial"):
                return self.implicit_partial_handle(item)
            elif name == "right op partial":
                return partial_op_item_handle(item)
            elif name == "right arr concat partial":
                return partial_arr_concat_handle(item)
            elif name == "update":
                return update_section_handle(item)
            elif name == "await":
                raise CoconutDeferredSyntaxError("await in pipe must have something piped into it", loc)
            elif name == "namedexpr":
                raise CoconutDeferredSyntaxError("named expression partial in pipe must have something piped into it", loc)
            else:
                raise CoconutInternalException("invalid split pipe item", split_item)

        else:
            item, op = tokens.pop(), tokens.pop()
            direction, stars, none_aware = pipe_info(op)
            star_str = "*" * stars

            if direction == "backwards":
                # for backwards pipes, we just reuse the machinery for forwards pipes
                inner_item = self.pipe_handle(original, loc, tokens, top=False, outer=False)
                if isinstance(inner_item, str):
                    inner_item = [inner_item]  # artificial pipe item
                return self.pipe_handle(original, loc, [item, "|" + ("?" if none_aware else "") + star_str + ">", inner_item], outer=outer, value_used=value_used)

            elif none_aware:
                return self.none_aware_code(
                    loc,
                    self.pipe_handle(original, loc, tokens, outer=False),
                    lambda first_ref, ref: "(None if {first_ref} is None else {pipe})".format(
                        first_ref=first_ref,
                        pipe=self.pipe_handle(original, loc, [[ref], "|" + star_str + ">", item], outer=outer, value_used=value_used),
                    ),
                    "in a None-coalescing pipe",
                )

            elif direction == "forwards":
                # if this is an implicit partial, we have something to apply it to, so optimize it
                name, split_item = self.pipe_item_split(original, loc, item)

                # parenthesized attribute and item sections, e.g. (.x), are applied like unparenthesized ones, e.g. .x,
                #  rather than called (since type checkers don't give the parameters of lambdas that are called directly
                #  types, and those sections are lambdas to type checkers), except when star piped into
                if name == "paren implicit partial":
                    if not stars:
                        name = "implicit partial"
                    else:
                        name, split_item = "expr", (self.implicit_partial_handle(item),)

                # merge consecutive update sections on the same object into a single update
                if name == "update" and not stars:
                    updates = [split_item]
                    # (stop at the first item, since that's the object being updated)
                    while (
                        len(tokens) >= 3
                        and not isinstance(tokens[-1], list)  # list implies artificial tokens
                        and "update" in tokens[-1]
                        and pipe_info(tokens[-2]) == ("forwards", 0, False)
                    ):
                        prev_item, _ = tokens.pop(), tokens.pop()
                        updates.append(self.pipe_item_split(original, loc, prev_item)[1])
                    updates.reverse()

                subexpr = self.pipe_handle(original, loc, tokens, outer=False)

                # (piping into a method that changes its object in place and returns None, as in 'xs |> .sort() |> f'
                #  or 'ys = xs |> .sort()', where the rest of the pipeline or the assignment gets None)
                #  (only with the arguments 'list.sort' and 'list.reverse' take, since other types' methods with those
                #  names, like a polars DataFrame's 'sort("col")', can return a sorted copy)
                if (
                    name == "implicit partial"
                    and len(split_item) == 1
                    and split_item[0][0] == "call"
                    and split_item[0][1] in in_place_method_alternatives
                    and not stars
                    and all(
                        re.match(r"[ \t\x0c]*(?:key|reverse)[ \t\x0c]*=(?!=)", arg) if split_item[0][1] == "sort" else not arg.strip()
                        for arg in split_top_level(split_item[0][2], ",") if arg.strip() or split_item[0][2].strip()
                    )
                ):
                    if not outer:
                        self.warn_in_place_method_pipe(original, loc, split_item[0][1], "the rest of the pipeline")
                    elif value_used or value_used is None and re.search(r"(?:(?<![=!<>:+\-*/%@&|^~])=|(?<![\w.])return|[(\[{,])[ \t]*\Z", original[:loc]):
                        self.warn_in_place_method_pipe(original, loc, split_item[0][1], "the pipeline's value")

                if name == "expr":
                    func, = split_item
                    self.check_pipe_into_call(loc, func)
                    # (a partial with a ?, as in x |> f$(?, y), which would evaluate y before x)
                    if isinstance(func, PlaceholderPartialResult) and not stars and self.can_swap_evaluation(original, subexpr, func.values_after):
                        return "({f})({args})".format(f=func.func, args=join_args((func.args_before, subexpr, func.args_after)))
                    # Pyright types the parameters of a lambda that's called directly as if its arguments
                    #  weren't unpacked, so pass star piped lambdas to the star pipe functions instead,
                    #  whose overloads give the lambda's parameters their types
                    if stars and is_lambda_expr(func):
                        return "{pipe}({x}, {f})".format(
                            pipe="_coconut_star_pipe" if stars == 1 else "_coconut_dubstar_pipe",
                            x=subexpr,
                            f=func,
                        )
                    return "({f})({stars}{x})".format(f=func, stars=star_str, x=subexpr)
                elif name == "partial":
                    func, partial_args, partial_kwargs = split_item
                    # (a left operator section, as in 3 |> (2 ** .), whose operator can go in directly)
                    left_arg = partial_args.strip()
                    if (
                        func in infix_ops_for_funcs
                        and not stars
                        and not partial_kwargs
                        and left_arg
                        and not left_arg.startswith("*")
                        and len(split_top_level(left_arg, ",")) == 1
                    ):
                        return "(({arg}) {op} ({x}))".format(arg=left_arg, op=infix_ops_for_funcs[func], x=subexpr)
                    return "({f})({args})".format(f=func, args=join_args((partial_args, star_str + subexpr, partial_kwargs)))
                elif name == "implicit partial":
                    if stars:
                        kinds = set(step[0] for step in split_item)
                        raise CoconutDeferredSyntaxError(
                            "cannot star pipe into " + (
                                "attribute access or method call" if "index" not in kinds
                                else "item getting" if "call" not in kinds and len(implicit_partial_pieces(split_item)) == 1
                                else "attribute access, method call, or item getting"
                            ),
                            loc,
                        )
                    # (applied to what's piped in directly, e.g. (x).a[0].b(y), rather than by making a function and calling it)
                    return implicit_partial_apply("(" + subexpr + ")", split_item)
                elif name == "right op partial":
                    if stars:
                        raise CoconutDeferredSyntaxError("cannot star pipe into operator partial", loc)
                    op, arg = split_item
                    # (as in 3 |> (.**2), whose operator can go in directly)
                    if op in infix_ops_for_funcs:
                        return "(({x}) {op} ({arg}))".format(x=subexpr, op=infix_ops_for_funcs[op], arg=arg)
                    return "({op})({x}, {arg})".format(op=op, x=subexpr, arg=arg)
                elif name == "await":
                    internal_assert(not split_item, "invalid split await pipe item tokens", split_item)
                    if stars:
                        raise CoconutDeferredSyntaxError("cannot star pipe into await", loc)
                    return self.await_expr_handle(original, loc, [subexpr])
                elif name == "update":
                    if stars:
                        raise CoconutDeferredSyntaxError("cannot star pipe into update section", loc)
                    check = self.update_check_lambda([update_toks for _, update_toks in updates])
                    return "_coconut_update({obj}, {updates}{check})".format(
                        obj=subexpr,
                        updates=", ".join(update for update, _ in updates),
                        # (_coconut_update ignores _coconut_check, which only type checkers see; see update_check_lambda)
                        check="" if check is None else ", _coconut_check=((" + check + ") if TYPE_CHECKING else None)",
                    )
                elif name == "right arr concat partial":
                    if stars:
                        raise CoconutDeferredSyntaxError("cannot star pipe into array concatenation operator partial", loc)
                    op, arg = split_item
                    internal_assert(op.lstrip(";") == "", "invalid arr concat op", op)
                    return "_coconut_arr_concat_op({dim}, {x}, {arg})".format(dim=len(op), x=subexpr, arg=arg)
                elif name == "namedexpr":
                    if stars:
                        raise CoconutDeferredSyntaxError("cannot star pipe into named expression partial", loc)
                    varname, = split_item
                    namedexpr = "{varname} := {item}".format(varname=varname, item=subexpr)
                    self.add_namedexpr_target(namedexpr)
                    return "(" + namedexpr + ")"
                else:
                    raise CoconutInternalException("invalid split pipe item", split_item)

            else:
                raise CoconutInternalException("invalid pipe operator direction", direction)

    def simple_assign_handle(self, original, loc, tokens):
        """Process assignment targets, checking for mutation in --pure mode."""
        for trailer in tokens[1:]:
            if not isinstance(trailer, str) and len(trailer) == 1 and trailer[0] == "?":
                message = "can't assign to or delete an expression with a None-coalescing '?' in it"
                if USE_COMPUTATION_GRAPH:
                    raise CoconutDeferredSyntaxError(message, loc)
                # (without the computation graph, this runs for expressions that are only tried as targets, as in the
                #  value of 'x = y?.z', so the error can only be raised once it's in what the code compiles to)
                return self.wrap_error(partial(self.make_err, CoconutSyntaxError, message, original, loc))
        if self.pure and len(tokens) > 1:
            base, first_trailer = tokens[0], tokens[1]
            func_context = self.current_parsing_context("func")
            func_name = None if func_context is None else func_context["name"]
            # allow initializing attributes on self/cls in constructors
            is_constructor_init = (
                base in ("self", "cls")
                and isinstance(first_trailer, str)
                and first_trailer.startswith(".")
                and func_name is not None
                and func_name.rsplit(".", 1)[-1] in pure_mutation_ok_methods
            )
            if not is_constructor_init:
                err = self.pure_error(
                    "disallowed mutation of an attribute or item (mutating objects is prohibited in --pure mode; make an updated copy instead, e.g. with an update section such as 'obj |> (.attr = x)')",
                    original,
                    loc,
                    noqa_able=True,
                )
                if err is not None:
                    return err
        return self.item_handle(original, loc, tokens)

    def param_default_handle(self, original, loc, tokens):
        """Process parameter defaults, checking for mutable defaults in --pure mode."""
        default, = tokens
        type_sig_depths = self.current_parsing_context("case_def_type")
        if type_sig_depths is not None and type_sig_depths == (len(self.parsing_context["func"]), len(self.parsing_context["expr_setnames"])):
            return self.case_def_type_default(original, loc, default)
        if self.pure and self.mutable_default_regex.match(default):
            # (pointing at the default, which ends at the end of its brackets)
            default_loc = loc
            while default_loc < len(original) and original[default_loc] in "= \t\f":
                default_loc += 1
            bracket_loc = default_loc
            while bracket_loc < len(original) and (original[bracket_loc].isalnum() or original[bracket_loc] in "_."):
                bracket_loc += 1
            default_endpoint = self.bracket_end(original, bracket_loc)
            err = self.pure_error(
                "disallowed mutable default argument (it would be shared across calls; use an immutable default like a tuple or None instead)",
                original,
                loc if default_endpoint is None else default_loc,
                noqa_able=True,
                endpoint=default_endpoint,
            )
            if err is not None:
                return err
        return default

    def case_def_type_default(self, original, loc, default):
        """Process the default of a parameter of a case def's type(...) signature, which only type checkers see, and so
        should be '...', with the actual default in the case(...) patterns (applying it would make what only type
        checkers see change what the code does)."""
        if default == "=" + self.ellipsis_handle():
            # (type checkers accept '...' as the default of a parameter of any type only in a function that does nothing
            #  else, which is what a signature with it compiles to (see base_case_funcdef_handle), and only as a literal
            #  '...', which isn't what it compiles to below Python 3, so there it's cast to Any instead)
            if self.ellipsis_handle() != "...":
                return "=" + self.any_type_ellipsis()
            return default
        default_loc = loc
        while default_loc < len(original) and original[default_loc] in "= \t\f":
            default_loc += 1
        _, default_endpoint = split_at_top_level(original, (), start=default_loc, stop_at=",)")
        # (the name of the parameter starts right after the '(' or ',' before it)
        param_start = loc
        depth = 0
        while param_start > 0:
            c = original[param_start - 1]
            if c in ")]}":
                depth += 1
            elif c in "([{" and depth > 0:
                depth -= 1
            elif c in "([{," and depth == 0:
                break
            param_start -= 1
        name_match = self.param_name_regex.match(original, param_start)
        default_text = self.reformat(original[default_loc:default_endpoint].rstrip(), ignore_errors=True)
        if name_match is None or not default_text or "\n" in default_text or len(default_text) > 40:
            example = ""
        else:
            example = ", as in 'case(..., " + name_match.group(1) + "=" + default_text + ")'"
        err = self.strict_err_or_warn(
            "defaults in 'type(...)' signatures are only seen by type checkers, so this one never applies (use '= ...' in"
            + " the signature, and give the actual default in the 'case(...)' patterns" + example + ")",
            original,
            default_loc,
            noqa_able=True,
            endpoint=default_endpoint,
            raise_err_func=self.deferred_error,
        )
        if err is not None:
            return err
        return default

    def bracket_end(self, original, loc):
        """Get the index just after the bracket that closes the bracket at loc, or None if there's no bracket at loc."""
        if loc >= len(original) or original[loc] not in "([{":
            return None
        depth = 0
        for i in range(loc, len(original)):
            if original[i] in "([{":
                depth += 1
            elif original[i] in ")]}":
                depth -= 1
                if depth == 0:
                    return i + 1
        return None

    def is_imported_module(self, expr):
        """Determine whether the given (compiled) expression refers to a module imported with 'import mod' (rather than
        'from pkg import mod') in the scope it's in or one around it, where no scope in between shadows it.
        (Only used in --pure mode, where the imported name can't be reassigned in its own scope.)"""
        name = expr.split(".", 1)[0]
        scope = self.current_parsing_context("scope")
        in_scope = True
        while scope is not None:
            # (the names of a class around the scope aren't visible in it)
            visible = in_scope or not scope.get("is_class")
            if visible and expr in scope.get("module_paths", ()):
                return True
            # (the names of each scope aren't known here (see get_empty_scope), so it might be shadowed)
            if scope["all_vars"] is None or (visible and name in scope["all_vars"]):
                return False
            # (what's in an f-string can see the same names as what's around it)
            in_scope = in_scope and scope.get("outside_f_str") is not None
            scope = scope["parent"]
        return False

    # a line that starts with what looks like it was meant to go on with the line before it: a + or -, which is only a sign
    #  there, or the start of a .name or .name(...), which is only a function there
    continued_line_regex = lazy_compile_regex(r"\n(?:\s|#\d+" + unwrapper + r")*(?P<op>[+-](?!>)(?P<space>\s)?|\.[^\W\d])", re.U)
    comment_ref_regex = lazy_compile_regex(r"#\d+" + unwrapper)
    # what a statement that ends with an expression starts with, or, if that's not what it starts with, has in it (along with
    #  what find_top_level_assign finds)
    ends_with_expr_regex = lazy_compile_regex(r"(?:return|raise|assert|yield)\b")
    coconut_augassign_regex = lazy_compile_regex(r"(?:[|.>][?*]*>|::)=")
    # what an expression that might be inert (see inert_expr_kind) starts with, and what its compiled code does if it's a lambda
    inert_expr_start_regex = lazy_compile_regex(r"[\[{(+~.\d-]|[^\W\d]\w*(?:[ \t]*(?:,|#|;|\n)|\Z)", re.U)
    inert_lambda_regex = lazy_compile_regex(r"\(*(?:lambda\b|_coconut_implicit_lambda\(|_coconut_lambda_\d+\)*\Z)")
    # the headers of blocks in which evaluating something could be all that's wanted (to see if it raises an error, or so
    #  that type checkers see it), and of those that start a new scope
    tried_block_regex = lazy_compile_regex(r"(?:async\s+)?(?:try|with)\b|(?:if|elif)\b.*\bTYPE_CHECKING\b")
    def_block_regex = lazy_compile_regex(r"(?:\w+\s+)*def\b")
    class_block_regex = lazy_compile_regex(r"(?:(?:case|match)\s+)?(?:class|data|union)\s+[^\W\d]", re.U)

    def expr_stmt_is_wanted(self, original, loc, kind):
        """Determine whether the statement at loc, which is just an expression of the given kind (see inert_expr_kind), is
        somewhere where that can be of use even though its value is thrown away."""
        header_start = line_bounds(original, loc)[0]
        header = (header_start, original[header_start:loc])
        while header is not None:
            header_code = strip_line(header[1])
            if self.tried_block_regex.match(header_code):
                return True
            elif self.def_block_regex.match(header_code):
                return False
            elif self.class_block_regex.match(header_code):
                # (a metaclass's __prepare__ can make a name in a class body do something)
                return kind == "name"
            header = enclosing_header(original, header[0])
        # (the values of the statements outside of any function are shown by the interpreter, notebooks, etc.)
        return not self.compiling_whole_file

    def follows_assign_or_return(self, original, loc):
        """Determine whether the statement at loc starts right below one in the same block that ends with an expression but
        isn't just an expression, such as an assignment or a return."""
        line_start = line_bounds(original, loc)[0]
        if strip_line(original[line_start:loc]):
            return False
        prev_start, prev_line = next(previous_lines(original, loc), (None, ""))
        if prev_start is None or indentation_of(prev_line) != indentation_of(original[line_start:loc]):
            return False
        prev_stmt = split_top_level(strip_comment(strip_line(prev_line)), ";")[-1].strip()
        return (
            find_top_level_assign(prev_stmt) != -1
            or self.ends_with_expr_regex.match(prev_stmt) is not None
            or self.coconut_augassign_regex.search(prev_stmt) is not None
        )

    def check_expr_stmt(self, original, loc, stmt):
        """Check for a statement at loc that's just an expression, with the given compiled code, whose value is thrown away even
        though it can't do anything else, or even though the next line looks like it was meant to be part of the expression or
        it looks like it was meant to be part of the statement before it. Returns an error to return if there is one, otherwise
        None."""
        # (xonsh runs some of these as commands)
        if self.parsing_xonsh:
            return None
        end = original.find("\n", loc)
        continued = self.continued_line_regex.match(original, end) if end != -1 else None
        may_be_inert = self.inert_expr_start_regex.match(original, loc) or self.inert_lambda_regex.match(stmt)
        if not continued and not may_be_inert:
            return None

        stmts = split_top_level(self.comment_ref_regex.sub("", original[loc:end if end != -1 else len(original)]), ";")
        source = stmts[0].rstrip()
        kind = None
        if may_be_inert:
            # (what's in a string doesn't matter here, other than for an f-string, which has a prefix)
            for code in (source, stmt) if self.inert_lambda_regex.match(stmt) else (source,):
                kind = kind or inert_expr_kind(self.str_ref_regex.sub("''", code).replace("\n", " ").strip())
            if kind in ("string", "placeholder"):
                return None
            # (evaluating a name that was imported can do something if the import was lazy, and is also how some code marks
            #  the import as used, while using __class__ gives a method a cell for it)
            if kind == "name" and (source.startswith("__") or source in self.name_info and self.name_info[source]["imported"]):
                kind = None
            if kind is not None and self.expr_stmt_is_wanted(original, loc, kind):
                return None

        # (with a space after it, a + or - can't have been meant as a sign, as the one in 'print(x)' and then '-x' could be)
        already_found = loc in self.continued_line_locs
        if continued and (
            len(stmts) > 1
            or kind is None and (not (already_found or continued.group("space")) or find_top_level_assign(source) != -1)
        ):
            continued = None
        if continued:
            self.continued_line_locs.add(continued.start("op"))
        # (the lines that go on after the first one don't need another warning)
        if already_found:
            return None
        # (if what it compiles to doesn't start with the + or - too, it passes the result to something, as in '+ x |> print')
        continues_prev = source.startswith(("+", "-")) and not source.startswith("->") and (
            kind is not None
            or source[1:2].isspace() and stmt.startswith(source[0]) and not self.expr_stmt_is_wanted(original, loc, "expression")
        ) and self.follows_assign_or_return(original, loc)

        if kind is not None:
            msg = "this statement does nothing, since it's just an expression whose value is thrown away"
            hint = " (the '{op}' that {line} starts with doesn't continue {continues}; put parentheses around the whole expression if it's supposed to)"
        elif continued or continues_prev:
            msg = "the value of this expression is thrown away"
            hint = ", since the '{op}' that {line} starts with doesn't continue {continues} (put parentheses around the whole expression if it's supposed to)"
        else:
            return None
        if continues_prev:
            msg += hint.format(op=source[0], line="it", continues="the line before it")
        elif continued:
            msg += hint.format(op=continued.group("op")[0], line="the next line", continues="it")
        return self.strict_err_or_warn(msg, original, loc, noqa_able=True, endpoint=loc + len(source), raise_err_func=self.deferred_error)

    # (in source with the contents of its brackets blanked out) an unparenthesized await that's the left operand of a backtick
    #  call, or of a custom operator, which has been turned into one by now, where nothing after that can bind less tightly than
    #  it, such as a pipe, which would use what it returns
    await_infix_regex = lazy_compile_regex(
        r"await\b\s*(?:[\w.$]|{str_ref}|\( *\)|\[ *\]|\{{ *\}})+\s*`[^`]*`(?:[\w\s`$()\[\]{{}}+*/%@&^~-]|\.(?!\.)|{str_ref})*\Z".format(str_ref=strwrapper + r"\d+" + unwrapper),
        re.U,
    )

    def check_await_infix(self, original, loc):
        """Check for a statement at loc that's just a backtick call or custom operator whose left operand is an unparenthesized
        await, which is all that the await applies to.
        Returns an error to return if there is one, otherwise None."""
        # (the interpreter, etc. use the value of a statement outside of any function)
        if not original.startswith("await", loc) or not (self.parsing_context["func"] or self.compiling_whole_file):
            return None
        line = self.comment_ref_regex.sub("", original[loc:line_bounds(original, loc)[1]])
        source = top_level_text(split_top_level(line, ";")[0])
        if not self.await_infix_regex.match(source) or any(word in all_keywords and word not in const_vars for word in source.split()[1:]):
            return None
        return self.strict_err_or_warn(
            "this only awaits the left operand, then throws away what the call or custom operator returns, since await binds more tightly"
            " (to await what it returns, put parentheses around it, as in 'await (a `f` b)', or otherwise around the await, as in '(await a) `f` b')",
            original,
            loc,
            noqa_able=True,
            raise_err_func=self.deferred_error,
        )

    def basic_stmt_handle(self, original, loc, tokens):
        """Process basic statements, checking for ones that are just an expression that does nothing, for those that don't await
        what was likely meant to be awaited, and for in-place mutating method calls in --pure mode."""
        stmt, = tokens
        err = self.check_expr_stmt(original, loc, stmt)
        if err is None:
            err = self.check_await_infix(original, loc)
        if err is not None:
            return err
        if self.pure:
            match = self.mutating_method_call_regex.match(stmt)
            # (calling a function of a module, as in 'import vec as V; V.update(v, x)', mutates no object)
            # (only a warning, even with --strict, since whether the method mutates anything is only a guess from its name)
            if match and not self.is_imported_module(stmt[:match.start("method") - 1].lstrip("(").strip()):
                self.pure_warn(
                    "possible call to in-place mutating method '{method}' (mutating objects is prohibited in --pure mode, though this is only a guess from the method's name; build a new value instead, e.g. with a comprehension or pipeline)".format(method=match.group("method")),
                    original,
                    loc,
                    noqa_able=True,
                )
        return stmt

    methodcaller_literal_arg_regex = lazy_compile_regex(
        r"\s*(?:[^\W\d]\w*\s*=\s*)?(?:(?P<strs>(?:" + strwrapper + r"\d+" + unwrapper + r"\s*)+)|[-+]?\.?\d[\w.]*(?:[eE][-+]?\d+)?j?|None|True|False)\s*$",
    )
    str_ref_regex = lazy_compile_regex(strwrapper + r"(\d+)" + unwrapper)
    literal_slice_regex = lazy_compile_regex(r"_coconut\.slice\(([^()]*)\)")
    # names that can't be attributes in some Python version's syntax (exec and print are keywords on Python 2)
    unsafe_attr_names = frozenset(keyword_vars + const_vars + ("exec", "print"))

    def is_literal_methodcaller_args(self, args):
        """Determine whether the given methodcaller arguments are all literals (plain strings, numbers, None, True, and False),
        optionally passed by keyword."""
        parts = args.split(",")
        if not parts[-1].strip():  # trailing comma
            parts.pop()
        for part in parts:
            match = self.methodcaller_literal_arg_regex.match(part)
            if not match:
                return False
            strs = match.group("strs")
            # f-strings can contain arbitrary expressions
            if strs is not None and any(
                self.get_ref(None, index)[0] != "str"
                for index in self.str_ref_regex.findall(strs)
            ):
                return False
        return True

    def is_lambda_safe_attr_path(self, name):
        """Determine whether the given dotted attribute path can be accessed the same way in a lambda as with attrgetter."""
        return all(
            plain_name_regex.match(part)
            and part not in self.unsafe_attr_names
            # (private names would be mangled in a lambda in a class body, but not in attrgetter/methodcaller)
            and not (part.startswith("__") and not part.endswith("__"))
            for part in name.split(".")
        )

    def is_literal_index_args(self, args):
        """Determine whether the given indexing implicit partial arguments are all literals (as in is_literal_methodcaller_args),
        including slices with literal bounds."""
        return self.is_literal_methodcaller_args(self.literal_slice_regex.sub(r"\1", args))

    def implicit_partial_handle(self, tokens):
        """Process attribute access, method call, and/or indexing implicit partials (e.g. .a, .m(x), .[0], or .a[0].m(x))."""
        steps = implicit_partial_split(tokens)
        runtime = implicit_partial_runtime(implicit_partial_pieces(steps))
        # type checkers see the equivalent lambda, which gets its argument's type from the context (e.g. in xs |> map$(.x)),
        #  rather than attrgetter/methodcaller, which return Any; but the runtime keeps attrgetter/methodcaller (and
        #  itemgetter, Coconut's own indexing objects, and compositions of those), which (unlike lambdas) can be pickled, as
        #  with process_map; a method's arguments and an index are only put in the lambda when they're literals, since in a
        #  class body a lambda can't see the class's names (and it can't contain e.g. await or a walrus)
        #  (the header defines TYPE_CHECKING, and pyright only recognizes the bare name, not _coconut.typing.TYPE_CHECKING)
        #  (a single plain index (e.g. .[0]) is left as operator.itemgetter, since its stub already gives it the type of
        #  indexing with its index, including when it's called directly (where pyright gives a lambda assigned in a ternary
        #  no argument types) and in mypy (which unions both branches))
        if (
            not (len(steps) == 1 and steps[0][:2] == ("index", "["))
            and all(
                self.is_literal_index_args(step[2]) if step[0] == "index"
                else self.is_lambda_safe_attr_path(step[1]) and (step[0] == "attr" or not step[2] or self.is_literal_methodcaller_args(step[2]))
                for step in steps
            )
        ):
            code = "((lambda _coconut_obj: {body}) if TYPE_CHECKING else {runtime})".format(
                body=implicit_partial_apply("_coconut_obj", steps),
                runtime=runtime,
            )
        else:
            code = runtime
        return ImplicitPartialResult(code, implicit_partial_display(steps))

    def is_lambda_safe_expr(self, expr):
        """Determine whether the given compiled expression means the same thing inside a lambda here as outside of one."""
        if self.is_literal_methodcaller_args(expr):
            return True
        expr = self.with_f_str_exprs(expr)
        return (
            # in a class body, a lambda can't see the class's names
            not self.assignment_exprs_bind_in_class_body()
            # := changes meaning inside lambdas, and await and yield can't be in them
            #  (naive string analysis is safe here since strings have been replaced with markers)
            and not has_assignment_expr(expr)
            and self.await_yield_regex.search(expr) is None
        )

    def update_check(self, path, op, value, update_var):
        """Get the expression that type checkers check the given update section's (path, op, value) tokens with, given the
        name of the object being updated (_coconut_upd_obj) and of the update's (path, op, value) tuple, which are the
        parameters of the lambda that update_check_lambda makes, or None if it can't be checked."""
        old = "_coconut_upd_obj"
        # updating a slice (e.g. of a tuple) can change the length, so only the path is checked
        check_new = True
        for step in path:
            if isinstance(step, str):  # .attr
                if not self.is_lambda_safe_attr_path(step):
                    return None
                old += "." + step
            else:  # [index] or [index, ...] (as in update_section_item)
                indices = [index for index in step if index != ","]
                index = indices[0] if len(indices) == 1 and len(step) == 1 else tuple_str_of(indices)
                if not self.is_lambda_safe_expr(index):
                    return None
                if "_coconut.slice(" in index:
                    check_new = False
                old += "[" + index + "]"
        new_format = update_check_formats.get(op)
        if not check_new or new_format is None or op == "@=" and self.target_info < (3, 5):
            return old  # (just checks that the path exists)
        new = new_format.format(
            old=old,
            # a literal's own type is more precise than its type as an item of the update's tuple (e.g. for Literal types)
            value=value if self.is_literal_methodcaller_args(value) else update_var + "[2]",
        )
        return "_coconut_update_target(" + old + ")(" + new + ")"

    def update_check_lambda(self, updates):
        """Get the lambda that type checkers check the given update sections' (path, op, value) tokens with, or None if none
        of them can be checked. The lambda is passed (as _coconut_check) to the _coconut_update call that applies the updates,
        whose stub calls it with the object being updated and each update's (path, op, value) tuple, such that it checks that
        each path exists on the object and that each new value has the type of what it replaces (as the result of an update
        has the same type as the object updated), without repeating the object or putting the updates' values in the lambda
        (which, since in a class body a lambda can't see the class's names, would mean something different there)."""
        params = ["_coconut_upd_" + str(i) for i in range(len(updates))]
        checks = []
        for update_var, (path, op, value) in zip(params, updates):
            check = self.update_check(path, op, value, update_var)
            if check is not None:
                checks.append(check)
        if not checks:
            return None
        return "lambda _coconut_upd_obj, " + ", ".join(params) + ": (" + ", ".join(checks) + ",)"

    def update_section_arg_handle(self, tokens):
        """Process update sections that are the only argument to a function call (e.g. map$(.hp -= 1))."""
        runtime = update_section_handle(tokens)
        path, op, value = tokens
        check = self.update_check_lambda([(path, op, value)])
        # as with attribute access implicit partials (see implicit_partial_handle), type checkers see a lambda, which gets its
        #  argument's type from the call, such that they can check the update against it, rather than _coconut_updater,
        #  whose __call__ is generic; that's only done here, since without a context (e.g. heal = (.hp += 10)) the lambda's
        #  argument and result would have no type, whereas _coconut_updater's result has the type of its argument
        if check is None or not self.is_lambda_safe_expr(value):
            return runtime
        return "((lambda _coconut_obj: _coconut_update(_coconut_obj, {update}, _coconut_check={check})) if TYPE_CHECKING else {runtime})".format(
            update=update_section_item(tokens),
            check=check,
            runtime=runtime,
        )

    def item_handle(self, original, loc, tokens):
        """Process trailers."""
        # (subscripted dotted names in type annotations, as in 'typing.Optional[int]', are checked for the forms of typing
        #  that Coconut has its own type syntax for once all the imports are known; see check_annotation_typing_forms)
        if self.strict and self.current_parsing_context("typedef") is not None:
            for trailer in tokens[1:]:
                if not isinstance(trailer, str) or not trailer.startswith((".", "[")):
                    break
                if trailer.startswith("["):
                    self.annotation_subscript_locs.add(loc)
                    break
        out = tokens.pop(0)
        for i, trailer in enumerate(tokens):
            if isinstance(trailer, str):
                # (calls of cast, isinstance and issubclass with 'A | B' as their type, below Python 3.10)
                if (
                    trailer.startswith("(")
                    and (out in type_union_call_arg_indices or out.endswith(".cast"))
                    and self.target_info < (3, 10)
                ):
                    self.check_type_union_call(original, loc, out, trailer, tokens[:i])
                out += trailer
            elif len(trailer) == 1:
                if trailer[0].startswith("type:"):
                    self.check_empty_tuple_types(original, loc, [out])
                if trailer[0] == "$[]":
                    out = "_coconut_partial(_coconut_iter_getitem, " + out + ")"
                elif trailer[0] == "$":
                    out = "_coconut_partial(_coconut_partial, " + out + ")"
                elif trailer[0] == "[]":
                    out = "_coconut_partial(_coconut.operator.getitem, " + out + ")"
                elif trailer[0] == ".":
                    self.strict_err_or_warn("'obj.' as a shorthand for 'getattr$(obj)' is deprecated (just use the getattr partial)", original, loc, noqa_able=True)
                    out = "_coconut_partial(_coconut.getattr, " + out + ")"
                elif trailer[0] == "type:[]":
                    out = "_coconut.typing.Sequence[" + out + "]"
                elif trailer[0] == "type:$[]":
                    out = "_coconut.typing.Iterable[" + out + "]"
                elif trailer[0] == "type:?":
                    out = "_coconut.typing.Optional[" + out + "]"
                elif trailer[0] == "?":
                    # short-circuit the rest of the evaluation
                    rest_of_trailers = tokens[i + 1:]
                    if len(rest_of_trailers) == 0:
                        # (as in 'cond ? a : b', from languages with a '?:' operator)
                        line_end = original.find("\n", loc)
                        if c_conditional_re.search(original[loc:] if line_end == -1 else original[loc:line_end]):
                            raise CoconutDeferredSyntaxError(c_conditional_message, loc)
                        # (as in 'x ?: default', from languages with an Elvis operator)
                        elvis_match = re.match(r"[^\n]*?(\?[ \t]*:)(?!=)", original[loc:])
                        if elvis_match:
                            raise CoconutDeferredSyntaxError(
                                elvis_message,
                                loc,
                                span_regex=r"\?[ \t]*:",
                                suggestion=(elvis_match.group(1), "??"),
                            )
                        raise CoconutDeferredSyntaxError("None-coalescing '?' must have something after it", loc)

                    def make_code(first_ref, ref):
                        not_none_tokens = [ref]
                        not_none_tokens.extend(rest_of_trailers)
                        return "(None if {first_ref} is None else {rest})".format(
                            first_ref=first_ref,
                            rest=self.item_handle(original, loc, not_none_tokens),
                        )
                    return self.none_aware_code(loc, out, make_code, "after a None-coalescing '?'")
                else:
                    raise CoconutInternalException("invalid trailer symbol", trailer[0])
            elif len(trailer) == 2:
                if trailer[0] == "$[":
                    out = "_coconut_iter_getitem(" + out + ", " + trailer[1] + ")"
                elif trailer[0] == "$(":
                    args = trailer[1][1:-1]
                    if not args:
                        raise CoconutDeferredSyntaxError("a partial application argument is required", loc)
                    out = self.get_partial_func(args, out) + "(" + out + ", " + args + ")"
                elif trailer[0] == "$[":
                    out = "_coconut_iter_getitem(" + out + ", " + trailer[1] + ")"
                elif trailer[0] == "$(?":
                    seen_star = False
                    for arg in trailer[1]:
                        if len(arg) == 2 and arg[0] == "*":
                            seen_star = True
                        elif seen_star and len(arg) == 1 and arg[0] == "?":
                            raise CoconutDeferredSyntaxError(
                                "'?' placeholders in partial application can't come after star unpacking (*args), since their position wouldn't be known",
                                loc,
                                r"\$\([^\n]*?\*[^\n]*?,[ \t\f]*(\?)(?=[ \t\f]*[,)])",
                            )
                    pos_args, star_args, base_kwd_args, dubstar_args = self.split_function_call(original, loc, trailer[1])

                    func = out
                    has_question_mark = False
                    needs_complex_partial = False

                    argdict_pairs = []
                    last_pos_i = -1
                    for i, arg in enumerate(pos_args):
                        if arg == "?":
                            has_question_mark = True
                        else:
                            if last_pos_i != i - 1:
                                needs_complex_partial = True
                            argdict_pairs.append(str(i) + ": " + arg)
                    if has_question_mark and star_args:
                        needs_complex_partial = True

                    pos_kwargs = []
                    kwd_args = []
                    for i, arg in enumerate(base_kwd_args):
                        if arg.endswith("=?"):
                            has_question_mark = True
                            needs_complex_partial = True
                            pos_kwargs.append(arg[:-2])
                        else:
                            kwd_args.append(arg)

                    if not has_question_mark:
                        raise CoconutInternalException("no question mark in question mark partial", trailer[1])

                    if needs_complex_partial:
                        extra_args_str = join_args(star_args, kwd_args, dubstar_args)
                        if argdict_pairs or pos_kwargs or extra_args_str:
                            partial_code = (
                                "_coconut_complex_partial("
                                + func
                                + ", {" + ", ".join(argdict_pairs) + "}"
                                + ", " + str(len(pos_args))
                                + ", " + tuple_str_of(pos_kwargs, add_quotes=True)
                                + (", " if extra_args_str else "") + extra_args_str
                                + ")"
                            )
                        else:
                            raise CoconutDeferredSyntaxError("a non-? partial application argument is required", loc)
                    else:
                        args = join_args([arg for arg in pos_args if arg != "?"], star_args, kwd_args, dubstar_args)
                        partial_code = self.get_partial_func(args, func) + "(" + func + ", " + args + ")"

                    # (so that piping into it can be compiled to a call; anything after it in the item makes this a plain str)
                    if pos_args.count("?") == 1 and not pos_kwargs:
                        placeholder_ind = pos_args.index("?")
                        pos_args_after = pos_args[placeholder_ind + 1:]
                        out = PlaceholderPartialResult(
                            partial_code,
                            func,
                            args_before=join_args(pos_args[:placeholder_ind]),
                            args_after=join_args(pos_args_after, star_args, kwd_args, dubstar_args),
                            values_after=pos_args_after + star_args + [arg.split("=", 1)[1] for arg in kwd_args] + dubstar_args,
                        )
                    else:
                        out = partial_code

                else:
                    raise CoconutInternalException("invalid special trailer", trailer[0])
            else:
                raise CoconutInternalException("invalid trailer tokens", trailer)
        return out

    item_handle.ignore_one_token = True

    def set_moduledoc(self, tokens):
        """Set the docstring."""
        moduledoc, endline = tokens
        self.docstring = self.reformat(moduledoc, ignore_errors=False) + "\n\n"
        return endline

    def yield_from_handle(self, original, loc, tokens, is_stmt=False):
        """Process yield from, which needs a backport below Python 3.3 and,
        in async generators (PEP 828), below Python 3.16."""
        expr, = tokens

        # PEP 828 yield from in async generators (which aren't supported at all below 3.5)
        if self.in_async_func_body() and (3, 5) <= self.target_info < (3, 16):
            if self.target_info < (3, 6):
                # the async_generator backport supports yield from natively
                out = "await _coconut.async_generator.yield_from_(" + expr + ")"
                return out if is_stmt else "(" + out + ")"
            delegator = self.get_temp_var("async_yield_from", loc)
            loop = handle_indentation(
                '''
{delegator} = _coconut_async_yield_from({expr})
{done}, {item} = await {delegator}.send(None)
while not {done}:
    try:
        {sent} = yield {item}
    except _coconut.BaseException as {err}:
        {done}, {item} = await {delegator}.throw({err})
    else:
        {done}, {item} = await {delegator}.send({sent})
                ''',
            ).format(
                expr=expr,
                delegator=delegator,
                done=self.get_temp_var("async_yield_from_done", loc),
                item=self.get_temp_var("async_yield_from_item", loc),
                sent=self.get_temp_var("async_yield_from_sent", loc),
                err=self.get_temp_var("async_yield_from_err", loc),
            )
            result = delegator + ".result"

        elif self.target_info < (3, 3):
            result = self.get_temp_var("yield_from_return", loc)
            loop = handle_indentation(
                '''
{yield_from_var} = _coconut.iter({expr})
while True:
    try:
        yield _coconut.next({yield_from_var})
    except _coconut.StopIteration as {yield_err_var}:
        {ret_val_name} = {yield_err_var}.args[0] if _coconut.len({yield_err_var}.args) > 0 else None
        break
                ''',
            ).format(
                expr=expr,
                yield_from_var=self.get_temp_var("yield_from", loc),
                yield_err_var=self.get_temp_var("yield_err", loc),
                ret_val_name=result,
            )

        else:
            return "yield from " + expr

        if is_stmt:
            return loop
        self.add_code_before[result] = loop
        return result

    def endline_handle(self, original, loc, tokens):
        """Add line number information to end of line."""
        endline, = tokens
        lines = tuple(literal_lines(endline, True))
        if self.minify:
            lines = lines[0]
        out = []
        ln = lineno(loc, original)
        for endline in lines:
            out += [self.wrap_line_number(ln), endline]
            ln += 1
        return "".join(out)

    def comment_handle(self, original, loc, tokens):
        """Store comment in comments."""
        comment_marker, = tokens
        ln = self.adjust(lineno(loc, original))
        self.comments[ln].add(comment_marker)
        return ""

    def kwd_augassign_handle(self, original, loc, tokens):
        """Process global/nonlocal augmented assignments."""
        name, _ = tokens
        return name + "\n" + self.augassign_stmt_handle(original, loc, tokens)

    def augassign_stmt_handle(self, original, loc, tokens):
        """Process augmented assignments."""
        name, augassign = tokens

        # a where statement's statement assigns to what's outside of it, rather than to its block's variable of that name, which
        #  would otherwise only be clear from the compiled code when it doesn't also have to get what the name is there
        where_context = self.current_parsing_context("where")
        if (
            where_context is not None
            and where_context["assigns"] is None
            and where_context["scope"] is self.current_parsing_context("scope")
            and plain_name_regex.match(name)
        ):
            name = where_target_prefix + name

        if "pipe" in augassign:
            pipe_op, partial_item = augassign
            pipe_tokens = [ParseResults([name], name="expr"), pipe_op, partial_item]
            return name + " = " + self.pipe_handle(original, loc, pipe_tokens, value_used=True)

        self.internal_assert("simple" in augassign, original, loc, "invalid augmented assignment rhs tokens", augassign)
        op, item = augassign

        if op in ("|>=", "|?>=") and isinstance(item, PlaceholderPartialResult):
            pipe_tokens = [ParseResults([name], name="expr"), op, ParseResults([item], name="expr")]
            return name + " = " + self.pipe_handle(original, loc, pipe_tokens, value_used=True)
        elif op == "|>=":
            return name + " = (" + item + ")(" + name + ")"
        elif op == "|*>=":
            return name + " = (" + item + ")(*" + name + ")"
        elif op == "|**>=":
            return name + " = (" + item + ")(**" + name + ")"
        elif op == "<|=":
            return name + " = " + name + "((" + item + "))"
        elif op == "<*|=":
            return name + " = " + name + "(*(" + item + "))"
        elif op == "<**|=":
            return name + " = " + name + "(**(" + item + "))"
        elif op in in_place_op_funcs:
            return name + " = " + in_place_op_funcs[op] + "(" + name + ", (" + item + "))"
        elif op == "??=":
            return self.none_coalesce_augassign_code(loc, name, item)
        elif op.startswith("`"):  # custom operator
            op_name = assert_remove_suffix(assert_remove_prefix(op, "`"), "`=")
            return name + " = " + op_name + "(" + name + ", (" + item + "))"
        elif op == "::=":
            ichain_var = self.get_temp_var("lazy_chain", loc)
            # this is necessary to prevent a segfault caused by self-reference
            return (
                ichain_var + " = " + name + "\n"
                + name + " = _coconut_flatten(" + self.lazy_list_handle(loc, [ichain_var, "(" + item + ")"]) + ")"
            )
        else:
            return name + " " + op + " " + item

    def none_coalesce_augassign_code(self, loc, name, item):
        """Compile name ??= item, which only evaluates item and assigns it if name is None
        (evaluating name's object, and its index if it's subscripted, only once)."""
        setup = []
        target = name
        if not plain_name_regex.match(name):
            # split the target into the object it's an attribute or item of and that attribute or item
            attr_match = self.trailing_attr_regex.match(name)
            if attr_match:
                obj, attr = attr_match.groups()
                trailer = "." + attr
            else:
                obj = trailer = None
                if name.endswith("]"):
                    level = 0
                    for i in range(len(name) - 1, -1, -1):
                        level += paren_change(name[i])
                        if level == 0:
                            if i > 0:
                                obj, index = name[:i], name[i + 1:-1]
                                if plain_name_regex.match(index) or self.simple_index_regex.match(index):
                                    trailer = "[" + index + "]"
                                elif not has_top_level_char(index, ":*"):
                                    # (not a slice or starred index, so it can be put in a variable)
                                    index_var = self.get_temp_var("none_coalesce_index", loc)
                                    setup.append(index_var + " = " + index)
                                    trailer = "[" + index_var + "]"
                            break
            if trailer is not None:
                if plain_name_regex.match(obj):
                    target = obj + trailer
                else:
                    obj_var = self.get_temp_var("none_coalesce_obj", loc)
                    setup.insert(0, obj_var + " = " + obj)
                    target = obj_var + trailer
        return "".join(line + "\n" for line in setup) + handle_indentation("""
if {target} is None:
    {target} = {item}
        """).format(target=target, item=item)

    def none_aware_code(self, loc, value, make_code, where, none_result="None"):
        """Compile a None-aware operation on value, which must be evaluated exactly once.

        make_code(first_ref, ref) should return the compiled code given expressions that
        refer to value, where first_ref is evaluated first (as what's compared to None)
        and ref is used for any later references, and none_result should be the result
        when value is None (if it's known without evaluating anything else). Lambdas are avoided where possible,
        since they can't see class-level names or contain await or yield."""
        if value == "None":
            return make_code(value, value) if none_result is None else none_result
        if plain_name_regex.match(value):
            return make_code(value, value)
        if self.can_use_assignment_expr():
            temp_var = none_aware_temp_var(self.get_temp_var("none_coalesce"))
            # MyPy doesn't see names that assignment expressions bind directly in a class body until the next statement
            if self.assignment_exprs_bind_in_class_body():
                self.add_code_before[temp_var] = handle_indentation("""
if TYPE_CHECKING:
    {temp_var} = _coconut_sentinel
                """).format(temp_var=temp_var)
            return make_code("(" + temp_var + " := " + value + ")", temp_var)
        lambda_body = make_code(none_coalesce_var, none_coalesce_var)
        # := changes meaning inside lambdas, and await and yield can't be in them
        #  (naive string analysis is safe here since strings have been replaced with markers)
        shown_body = self.with_f_str_exprs(lambda_body)
        if has_assignment_expr(shown_body):
            disallowed = "assignment expressions"
        else:
            await_yield_match = self.await_yield_regex.search(shown_body)
            disallowed = None if await_yield_match is None else "'" + await_yield_match.group(0) + "'"
        if disallowed is not None:
            raise CoconutDeferredSyntaxError(
                "{disallowed} can't be used {where} here, since that requires compiling it to an assignment expression, which needs"
                " --target 3.8 or higher and isn't allowed in comprehension iterables, comprehensions directly in class bodies, or type annotations".format(
                    disallowed=disallowed,
                    where=where,
                ),
                loc,
            )
        return "(" + make_lambda(lambda_body, none_coalesce_var) + ")(" + value + ")"

    def none_coalesce_handle(self, original, loc, tokens):
        """Process the None-coalescing operator."""
        return NoneCoalesceResult(self.none_coalesce_code(loc, tokens), loc)

    none_coalesce_handle.ignore_one_token = True

    def none_coalesce_code(self, loc, tokens):
        """Compile the None-coalescing operator."""
        if len(tokens) == 1:
            return tokens[0]
        elif tokens[0] == "None":
            return self.none_coalesce_code(loc, tokens[1:])
        elif match_in(self.just_non_none_atom, tokens[0]):
            return tokens[0]
        else:
            else_expr = self.none_coalesce_code(loc, tokens[1:])
            return self.none_aware_code(
                loc,
                tokens[0],
                lambda first_ref, ref: "({else_expr} if {first_ref} is None else {ref})".format(
                    else_expr=else_expr,
                    first_ref=first_ref,
                    ref=ref,
                ),
                "with the None-coalescing operator",
                none_result=else_expr,
            )

    class_kwd_regex = lazy_compile_regex(r"\bclass\b")
    inherit_object_regex = lazy_compile_regex(r"\(\s*object\s*,?\s*\)")

    def classdef_handle(self, original, loc, tokens):
        """Process class definitions."""
        decorators, name, paramdefs, classlist_toks, body = tokens
        # (type params on >= 3.12 and type var assignments on < 3.12)
        typevar_defs = self.class_typevar_defs("" if self.target_info >= (3, 12) else "".join(paramdefs))
        body = self.lazy_annotate_class_body(original, loc, classlist_toks, body)
        return typevar_defs + self.make_classdef(original, loc, decorators, name, paramdefs, classlist_toks, body)

    def lazy_annotate_class_call(self, cls_context, always=False, closure_names=(), data_fields=()):
        """Get the call that goes at the end of the body of a class to backport Python 3.14's lazy annotations to it, or None if
        it doesn't need one, which depends on its class parsing context, cls_context, unless always.

        closure_names are the names that the annotations that Coconut adds to it might use from the functions that it's in, and
        data_fields, for a data type with typed fields, are the names of its fields."""
        if not self.lazy_annotations or not (always or cls_context.get("lazy_annotations")):
            return None
        all_closure_names = list(cls_context.get("lazy_annotation_closure_names", ()))
        all_closure_names += [name for name in closure_names if name not in all_closure_names]
        return (
            "_coconut_lazy_annotate_namespace(_coconut.locals(), _coconut.globals()"
            + (", " + self.closure_dict_str(all_closure_names) if all_closure_names else "")
            # (below 3.7, we wrap variable annotations in strings ourselves; see typed_assign_stmt_handle)
            + (", string_annotations=True" if cls_context.get("lazy_string_annotations") or data_fields and self.target_info < (3, 7) else "")
            + (", data_fields=" + tuple_str_of(data_fields, add_quotes=True) if data_fields else "")
            + ")"
        )

    def lazy_annotate_class_body(self, original, loc, classlist_toks, body):
        """Backport Python 3.14's lazy annotations to the given body of the class being defined, whose base classes are
        classlist_toks, if it needs them (which depends on the current class parsing context, so it has to be called in that
        of the class)."""
        lazy_annotate_call = self.lazy_annotate_class_call(self.current_parsing_context("class", {}))
        # (a class without a body can only have annotations in its bases, as those of a statement lambda, which aren't its own)
        if lazy_annotate_call is None or closeindent not in body:
            return body
        # type checkers don't need to see this, but they don't allow any statements other than
        #  annotations in TypedDict and NamedTuple class bodies, so those need a type: ignore too
        #  (which some versions of MyPy only respect on the first line of a multi-line if)
        # (this goes with the last line of code in the class, rather than getting the next line's number and comments,
        #  then goes back to the class's last line, including any blank lines and comments after its code, which the
        #  next statement's line number follows from)
        last_ln_marker = self.wrap_line_number(self.last_ln_in(body, lineno(loc, original), code_lines_only=True))
        back_to_last_ln = self.wrap_line_number(self.last_ln_in(body, lineno(loc, original)))
        classlist_code = "".join("".join(arg) for arg in classlist_toks)
        if "TypedDict" in classlist_code or "NamedTuple" in classlist_code:
            lazy_annotate_stmt = (
                "if not TYPE_CHECKING: " + self.type_ignore_comment() + last_ln_marker + "\n"
                + openindent + lazy_annotate_call + last_ln_marker + closeindent
            )
        else:
            lazy_annotate_stmt = "if not TYPE_CHECKING: " + lazy_annotate_call + last_ln_marker
        return add_stmt_to_end_of_block(body, lazy_annotate_stmt + "\n" + back_to_last_ln)

    def make_classdef(self, original, loc, decorators, name, paramdefs, classlist_toks, body, variant_bases=None):
        """Make a class definition (other than the definitions of the type variables for its type parameters
        that go before it below 3.12; see classdef_handle).

        variant_bases are, for a union's class variant, (the base classes that go before its own,
        the base classes that go after its own)."""
        out = ""
        class_name = name

        # paramdefs are type params on >= 3.12 and type var assignments on < 3.12
        if self.target_info >= (3, 12):
            if paramdefs:
                name += "[" + ", ".join(paramdefs) + "]"

        out += decorators + "class " + name

        # handle classlist
        base_classes = []
        known_bases = []  # None if there are any that we can't know
        universal_cls_kwargs = None
        if classlist_toks or variant_bases is not None:
            pos_args, star_args, kwd_args, dubstar_args = self.split_function_call(original, loc, classlist_toks, keep_order=True)

            # check for just inheriting from object
            if (
                len(pos_args) == 1
                and pos_args[0] == "object"
                and not star_args
                and not kwd_args
                and not dubstar_args
            ):
                # point at the (object) of the class itself, not at its decorators or body
                object_loc, object_endpoint, suggestion = loc, None, None
                class_match = self.class_kwd_regex.search(original, loc)
                if class_match:
                    object_match = self.inherit_object_regex.search(original, class_match.end())
                    if object_match:
                        object_loc, object_endpoint = object_match.span()
                        # (fixed by removing it, if it's on one line)
                        if "\f" not in object_match.group(0):
                            suggestion = (object_match.group(0), "")
                self.strict_err_or_warn(
                    "unnecessary inheriting from object (Coconut does this automatically)",
                    original,
                    object_loc,
                    endpoint=object_endpoint,
                    noqa_able=True,
                    suggestion=suggestion,
                )

            # the base classes of a union's class variant go around its own (except for any that it already has,
            #  which can't be repeated, and object, which would have to come last)
            if variant_bases is not None:
                first_bases, last_bases = variant_bases
                pos_args = first_bases + [arg for arg in pos_args if arg != "object"]
                last_bases = [base for base in last_bases if base not in pos_args]
                if star_args:
                    # (as for positional arguments after star args; see split_function_call)
                    star_args = star_args + [base if self.target_info >= (3, 5) else "*(" + base + ",)" for base in last_bases]
                else:
                    pos_args = pos_args + last_bases

            known_bases = None if star_args or kwd_args or dubstar_args else pos_args

            # universalize if not Python 3
            if not self.target.startswith("3"):

                if star_args:
                    pos_args += ["_coconut_handle_cls_stargs(" + join_args(star_args) + ")"]
                    star_args = ()

                if kwd_args or dubstar_args:
                    universal_cls_kwargs = join_args(kwd_args, dubstar_args)
                    kwd_args = dubstar_args = ()

                # (as separate items, so that the class's keyword arguments can go to the first one)
                base_classes.extend(arg for arg in pos_args if arg)

            else:
                # Generic goes after the other base classes but before any keyword arguments
                #  (after star args natively on 3.5+, otherwise chained onto the one star arg allowed there)
                generic_args = []
                if paramdefs and self.target_info < (3, 12):
                    generic = self.get_generic_for_typevars()
                    if star_args and self.target_info < (3, 5):
                        internal_assert(len(star_args) == 1, "star args not universalized", star_args)
                        star_args = ["*_coconut.itertools.chain(" + star_args[0][1:] + ", (" + generic + ",))"]
                    else:
                        generic_args.append(generic)
                base_classes.append(join_args(pos_args, star_args, generic_args, kwd_args, dubstar_args))

        if paramdefs and self.target_info < (3, 12) and not (classlist_toks and self.target.startswith("3")):
            base_classes.append(self.get_generic_for_typevars())

        if not self.target.startswith("3"):
            if not classlist_toks and variant_bases is None or universal_cls_kwargs is not None and not base_classes:
                base_classes.append("_coconut.object")
            if universal_cls_kwargs is not None:
                # the class's keyword arguments go to its first base class, which has its metaclass create it with
                #  them (once, as Python 3 does), while type checkers see the class's bases as written
                #  (the first rather than the last since Python 2 calls the first base class's metaclass, though
                #  that means the keyword arguments are evaluated before the other base classes)
                first_base = base_classes.pop(0)
                first_base_with_kwargs = "_coconut_handle_cls_kwargs[" + first_base + ", _coconut.dict(" + universal_cls_kwargs + ")]"
                # (which MyPy sees as Annotated[first_base, ...], but Pyright doesn't allow
                #  Annotated base classes, while MyPy doesn't allow conditional ones)
                if not self.use_mypy_types:
                    first_base_with_kwargs = "(" + first_base + " if TYPE_CHECKING else " + first_base_with_kwargs + ")"
                base_classes.insert(0, first_base_with_kwargs)

        # (a class body starts with its colon, after which a simple body is at the top level, while a block body is indented)
        has_slots = known_bases is not None and any(
            defined_before_use(body[1:], "__slots__", ignore_uses=True, top_level=top_level) for top_level in (0, 1)
        )
        self.note_if_no_dict(class_name, known_bases, self.with_raw_funcdefs(body) if has_slots else "", has_slots)
        self.note_if_class(class_name, known_bases, decorators)

        joined_bases = ", ".join(base_classes)
        if lazy_get_func + "(" in joined_bases:
            # type checkers can't handle lazily-imported base classes
            internal_assert(body.startswith(":"), "invalid class body", body)
            body = ":" + self.type_ignore_comment() + body[1:]
        out += "(" + joined_bases + ")" + body

        # add override detection
        #  (which goes with the last line of code in the class, rather than getting the next line's number and comments,
        #  then goes back to the class's last line, including any blank lines and comments after its code, which the
        #  next statement's line number follows from)
        if self.target_info < (3, 6):
            class_ln = lineno(loc, original)
            out += (
                "_coconut_call_set_names(" + name + ")" + self.wrap_line_number(self.last_ln_in(body, class_ln, code_lines_only=True)) + "\n"
                + self.wrap_line_number(self.last_ln_in(body, class_ln)) + "\n"
            )

        return out

    def match_datadef_handle(self, original, loc, tokens):
        """Process pattern-matching data blocks."""
        if len(tokens) == 4:
            decorators, name, match_tokens, stmts = tokens
            inherit = None
        elif len(tokens) == 5:
            decorators, name, match_tokens, inherit, stmts = tokens
        else:
            raise CoconutInternalException("invalid match_datadef tokens", tokens)
        defaults_def, new_def, replace_def, namedtuple_call, fields, field_types = self.make_match_data_parts(original, loc, decorators, name, match_tokens)
        if self.data_defines_ops(self.data_body_code(stmts)):
            ops_base_def, namedtuple_call = self.make_data_ops_base(name, fields, {i: field_type for i, field_type in enumerate(field_types) if field_type is not None}, namedtuple_call)
            defaults_def += ops_base_def
        return self.assemble_data(original, loc, decorators, name, namedtuple_call, inherit, new_def + replace_def, stmts, fields, fields_def=defaults_def, field_types=field_types)

    def make_match_data_parts(self, original, loc, decorators, name, match_tokens):
        """Get the parts of the pattern-matching data type at loc that its patterns (match_tokens) make: (the definitions that go
        before it for its defaults, the definition of its __new__, which checks them, the definition of its _replace, which checks
        them again, the class of its fields, its fields, their types, which are None for those that don't have one)."""
        self.data_type_fields[name] = None

        if len(match_tokens) == 1:
            matches, = match_tokens
            cond = None
        elif len(match_tokens) == 2:
            matches, cond = match_tokens
        else:
            raise CoconutInternalException("invalid pattern-matching tokens in data", match_tokens)

        check_var = self.get_temp_var("match_check", loc)
        matcher = self.get_matcher(original, loc, check_var, name_list=[])
        matcher.match_function_toks(matches)
        if cond is not None:
            matcher.add_guard(cond)

        matching = matcher.out()
        # (the error shows the data line, rather than the first decorator's line)
        pattern_error = self.pattern_error(original, self.get_data_loc(original, loc, decorators), match_to_args_var, check_var, function_match_error_var)
        # (if the patterns use the name cls, it can't also be the usual name for __new__'s first argument)
        new_cls = "_coconut_cls" if "cls" in self.get_code_names(matching) else "cls"
        new_def = handle_indentation(
            '''
def __new__({new_cls}, {match_func_paramdef}):
    {check_var} = False
    {matching}
    {pattern_error}
    return _coconut.tuple.__new__({new_cls}, {arg_tuple})
            ''',
            add_newline=True,
        ).format(
            new_cls=new_cls,
            match_func_paramdef=self.get_match_func_paramdef(),
            check_var=check_var,
            matching=matching,
            pattern_error=pattern_error,
            arg_tuple=tuple_str_of(matcher.name_list),
        )
        replace_def = self.match_data_replace_def(loc, matches, matcher.name_list)
        field_types = self.match_data_field_types(loc, matches, matcher.name_list)
        namedtuple_call = self.make_namedtuple_call(name, matcher.name_list, types=field_types)
        return "".join(matcher.default_defs), new_def, replace_def, namedtuple_call, matcher.name_list, tuple(field_types.get(i) for i in range(len(matcher.name_list)))

    def match_data_replace_def(self, loc, matches, fields):
        """Get a _replace for a pattern-matching data type that reruns its constructor's checks.

        If the constructor's arguments can't be recovered from the fields, which requires each argument's
        pattern to bind a field to the whole argument (e.g. x, int() as x, or x `isinstance` int) and each
        field to be bound that way, the _replace just substitutes in the new values without checking them
        (like namedtuple's, which can't be used since on some Python implementations, e.g. PyPy, it calls __new__)."""
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(matches, loc)
        field_inds = dict((field, i) for i, field in enumerate(fields))
        recovered_fields = set()

        def recover_arg(match):
            """Get an expression for the value of the given argument with the new fields, or None if it can't be recovered."""
            names = [name for name in get_match_names(match) if name in field_inds]
            if not names:
                return None
            recovered_fields.update(names)
            # all of these names are bound to the same value, so just use whichever is being replaced
            #  (reading the old one through tuple's __getitem__, since the data type can define its own)
            expr = "_coconut_tuple_getitem(_self, " + str(field_inds[names[0]]) + ")"
            for name in reversed(names):
                expr = 'kwds.get("' + name + '", ' + expr + ")"
            return expr

        call_args = []
        for match in [arg[0] if has_default(arg) else arg for arg in pos_only_args] + req_args + [match for match, default in default_args]:
            arg = recover_arg(match)
            if arg is None:
                return self.match_data_unchecked_replace_def(fields)
            call_args.append(arg)
        for match, default in kwd_only_args:
            arg = recover_arg(match)
            if arg is None:
                return self.match_data_unchecked_replace_def(fields)
            call_args.append(get_match_names(match)[0] + "=" + arg)
        # star args must come after keyword args to support Python 2
        for star, match in (("*", star_arg), ("**", dubstar_arg)):
            if match is not None:
                arg = recover_arg(match)
                if arg is None:
                    return self.match_data_unchecked_replace_def(fields)
                call_args.append(star + arg)
        if recovered_fields != set(fields):
            return self.match_data_unchecked_replace_def(fields)

        # (type checkers see overriding _replace as an invalid override of NamedTuple's, whose type is already right)
        return handle_indentation(
            """
if not TYPE_CHECKING:
    def _replace(_self, {kwd_only}_coconut_match_new=__new__, **kwds):
        _coconut_unexpected_fields = _coconut.set(kwds) - _coconut.set({fields_tuple})
        if _coconut_unexpected_fields:
            raise _coconut.TypeError("Got unexpected field names: " + _coconut.repr(_coconut.list(_coconut_unexpected_fields)))
        return _coconut_match_new(_self.__class__, {call_args})
            """,
            add_newline=True,
        ).format(
            kwd_only=("*, " if self.target.startswith("3") else ""),
            fields_tuple=tuple_str_of(fields, add_quotes=True),
            call_args=", ".join(call_args),
        )

    def match_data_field_types(self, loc, matches, fields):
        """Get the types of the fields of a pattern-matching data type that its patterns show, as a dict from
        field indices to types (for make_namedtuple_call), such that e.g. x is an int in data Point(int(x), int(y)).

        A field has a type if it's bound to the whole argument by a pattern that only matches instances of
        a built-in type or a data type (see get_match_class), or to the star or double star argument."""
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(matches, loc)
        field_types = {}

        def add_types(match, typedef):
            for name in get_match_names(match):
                field_types.setdefault(name, []).append(typedef)

        for match in [arg[0] if has_default(arg) else arg for arg in pos_only_args] + req_args + [match for match, default in default_args + kwd_only_args]:
            add_types(match, get_match_class(match, () if self.no_wrap else self.data_type_fields))
        # (with --no-wrap, types aren't deferred, so data types might not be defined yet, and typing might be a stand-in)
        if not self.no_wrap:
            if star_arg is not None:
                add_types(star_arg, "_coconut.typing.Tuple[_coconut.typing.Any, ...]")
            if dubstar_arg is not None:
                add_types(dubstar_arg, "_coconut.typing.Dict[str, _coconut.typing.Any]")

        types = {}
        for i, field in enumerate(fields):
            typedefs = field_types.get(field, ())
            # (fields bound in more than one argument are only bound if the arguments are equal, but might have different types)
            if len(typedefs) == 1 and typedefs[0] is not None:
                types[i] = typedefs[0]
        return types

    def match_data_unchecked_replace_def(self, fields):
        """Get a _replace for a pattern-matching data type that substitutes in new values without checking them."""
        return handle_indentation(
            """
if not TYPE_CHECKING:
    def _replace(_self, **kwds):
        result = _coconut.tuple.__new__(_self.__class__, _coconut.map(kwds.pop, {fields_tuple}, _coconut.tuple.__iter__(_self)))
        if kwds:
            raise _coconut.TypeError("Got unexpected field names: " + _coconut.repr(_coconut.list(kwds)))
        return result
            """,
            add_newline=True,
        ).format(
            fields_tuple=tuple_str_of(fields, add_quotes=True),
        )

    data_stmt_start_regex = lazy_compile_regex(r"\s*(data)\s+\w+\s*[(\[]")
    case_data_kwds_regex = lazy_compile_regex(r"\b(case)[^\S\n]+data\b")
    # (the decorators at the start of a statement, and any blank lines between them)
    decorators_before_regex = lazy_compile_regex(r"(?:[^\S\n]*(?:@[^\n]*)?\n)*[^\S\n]*")
    # (a statement in a union that looks like a data variant without its 'data', as in 'Circle(r)')
    union_missing_data_regex = lazy_compile_regex(r"([A-Z]\w*)[^\S\n]*(?:\[[^\]\n]*\][^\S\n]*)?\(")
    # (what looks like a definition of __union_variants__ or __union__, for the errors that they can't be defined in a union)
    union_variants_attr_regex = lazy_compile_regex(r"(?<![\w.])__union_variants__(?=[^\S\n]*(?:\(|:|=(?!=)))")
    union_attr_regex = lazy_compile_regex(r"(?<![\w.])__union__(?=[^\S\n]*(?:\(|:|=(?!=)))")

    def case_datadef_handle(self, original, loc, tokens):
        """Process case data blocks, the deprecated spelling of unions, which they compile the same as (see
        union_stmt_handle): each 'case' line is a data variant, and the other statements are its with: block."""
        decorators, name, paramdefs, inherit, docstring, body = tokens
        # (with decorators, loc is at the first one, rather than at the case data line)
        data_loc = self.get_data_loc(original, loc, decorators)
        variants = []
        shared_stmts = []
        for item in body:
            if "variant" in item:
                variant_loc, variant_decorators, variant_name, variant_args, variant_stmts = item
                variants.append(("data", int(variant_loc), [variant_decorators, variant_name, (), variant_args, "", variant_stmts]))
            elif "stmt" in item:
                item_loc, stmt = item
                # (the statements get reordered, so the first line of each needs its line number)
                shared_stmts.append(self.mark_first_line_with_ln(stmt, lineno(int(item_loc), original)))
            else:
                raise CoconutInternalException("invalid case data body item", item)
        if not variants:
            # (writing the variants as data statements is an easy mistake to make, so point it out)
            for item_loc, _ in body:
                data_stmt_match = self.data_stmt_start_regex.match(original, int(item_loc))
                if data_stmt_match:
                    raise CoconutDeferredSyntaxError(
                        "the cases of a case data are written as 'case <name>(<fields>)', not 'data <name>(<fields>)'"
                        + " (but 'case data' is deprecated: use 'union " + name + ":' instead, whose variants are written that way)",
                        data_stmt_match.start(1),
                        r"data\b",
                    )
            raise CoconutDeferredSyntaxError("case data must have at least one case", data_loc)
        kwds_match = self.case_data_kwds_regex.search(original, data_loc)
        kwds_loc, kwds_endpoint = kwds_match.span() if kwds_match else (data_loc, None)
        self.strict_err_or_warn(
            "'case data' is deprecated and will be removed in Coconut v4 (use 'union " + name + ":' instead, with 'data' rather than"
            + " 'case' before each of its variants and its other statements in a 'with:' block at the end of it, which 'coconut --format' does for you)",
            original,
            kwds_loc,
            endpoint=kwds_endpoint,
            noqa_able=True,
        )
        return self.make_union(original, {
            "decorators": decorators,
            "name": name,
            "paramdefs": paramdefs,
            "inherit": inherit,
            "docstring": docstring,
            "variants": variants,
            "shared_stmts": shared_stmts,
            "data_loc": data_loc,
            "body_loc": int(body[0][0]),
            "kind": "case data",
        }, loc=loc)

    def union_class_variant_handle(self, original, loc, tokens):
        """Process the class variants of unions, in their own parsing context, for the handler
        of their union to make (see union_stmt_handle and make_classdef)."""
        decorators, name, paramdefs, classlist_toks, body = tokens
        return (decorators, name, paramdefs, classlist_toks, self.lazy_annotate_class_body(original, loc, classlist_toks, body))

    def union_match_data_variant_handle(self, original, loc, tokens):
        """Process the pattern-matching data variants of unions, whose patterns are compiled in their own parsing context, as
        those of a match data would be, for the handler of their union to make (see union_stmt_handle and make_match_data_parts)."""
        decorators, name, paramdefs, match_tokens, inherit, stmts = tokens
        return (decorators, name, paramdefs, inherit, stmts) + self.make_match_data_parts(original, loc, decorators, name, match_tokens)

    def union_stmt_handle(self, original, loc, tokens):
        """Process unions, which define a sum type whose variants are data types, classes, or other unions.

        At runtime, the union is a base class of all of its variants; for type checkers,
        it's the Union of its variants (which is what allows them to check exhaustiveness)."""
        return self.make_union(original, self.get_union_info(original, loc, tokens), loc=loc)

    def get_union_info(self, original, loc, tokens, nested=False):
        """Get what make_union needs from the tokens of a union (which is in another union if nested)."""
        decorators, name, paramdefs, inherit, docstring, body = tokens
        # (with decorators, loc is at the first one, rather than at the union line)
        data_loc = self.get_data_loc(original, loc, decorators)
        if nested and paramdefs:
            raise CoconutDeferredSyntaxError(
                "a union in a union can't have type parameters of its own (give them to the outermost union, whose type parameters all of its variants share)",
                data_loc,
                r"union[^\S\n]+\w+[^\S\n]*(\[)",
            )
        variants = []
        shared_stmts = []
        body_loc = None
        with_loc = None
        for item in body:
            item_loc = int(item[0])
            # (errors point at what's after the decorators, if any)
            stmt_loc = self.decorators_before_regex.match(original, item_loc).end()
            if with_loc is not None:
                raise CoconutDeferredSyntaxError(
                    "a union can only have one 'with:' block" if "with" in item else "a union's 'with:' block has to come last in it, after all of its variants",
                    stmt_loc,
                    r"\w+|\S",
                )
            if "data" in item:
                _, variant_decorators, variant_name, variant_paramdefs, variant_args, variant_inherit, variant_stmts = item
                self.check_union_variant_paramdefs(original, item_loc, variant_decorators, variant_paramdefs, "data")
                self.check_union_attrs_not_defined(original, item_loc, self.data_body_code(variant_stmts), "the body of one of its variants")
                variants.append(("data", item_loc, [variant_decorators, variant_name, (), variant_args, variant_inherit, variant_stmts]))
            elif "match data" in item:
                _, variant = item
                # (which, unlike a match data on its own, are parsed with type parameters, for this error)
                self.check_union_variant_paramdefs(original, item_loc, variant[0], variant[2], "data")
                self.check_union_attrs_not_defined(original, item_loc, self.data_body_code(variant[4]), "the body of one of its variants")
                variants.append(("match data", item_loc, variant))
            elif "class" in item:
                _, variant = item
                self.check_union_variant_paramdefs(original, item_loc, variant[0], variant[2], "class")
                # (a class body starts with its colon, after which a simple body is on the same line, at the top level,
                #  while a block body is indented on the lines after it)
                class_body_code = self.with_raw_funcdefs(variant[4])[1:]
                for top_level in (0, 1):
                    self.check_union_attrs_not_defined(original, item_loc, class_body_code, "the body of one of its variants", top_level)
                variants.append(("class", item_loc, variant))
            elif "union" in item:
                variants.append(("union", item_loc, self.get_union_info(original, item_loc, item[1:], nested=True)))
            elif "with" in item:
                _, stmts_loc, stmts = item
                with_loc = item_loc
                body_loc = int(stmts_loc)
                self.check_union_attrs_not_defined(original, body_loc, self.with_raw_funcdefs("".join(stmts)), "its 'with:' block")
                # (the with: block goes before the variants, so its first line needs its line number)
                shared_stmts.append(self.mark_first_line_with_ln("".join(stmts), lineno(body_loc, original)))
            elif "case" in item:
                raise CoconutDeferredSyntaxError(
                    "the variants of a union are written as 'data <name>(<fields>)', not 'case <name>(<fields>)'",
                    stmt_loc,
                    r"case\b",
                    suggestion=("case", "data"),
                )
            elif "stmt" in item:
                missing_data_match = self.union_missing_data_regex.match(original, stmt_loc)
                if missing_data_match:
                    variant_name = missing_data_match.group(1)
                    raise CoconutDeferredSyntaxError(
                        "expected 'data' before '" + variant_name + "' to define a variant of the union",
                        stmt_loc,
                        r"\w+",
                        suggestion=(variant_name, "data " + variant_name),
                    )
                raise CoconutDeferredSyntaxError(
                    "a union can only have a docstring, then its variants ('data', 'class', or 'union' statements), then a 'with:' block;"
                    + " put anything else, such as the methods that all of its variants share, in its 'with:' block (at the end of it)",
                    stmt_loc,
                    r"\w+|\S",
                )
            else:
                raise CoconutInternalException("invalid union body item", item)
        if not variants:
            raise CoconutDeferredSyntaxError("a union must have at least one variant (a 'data', 'class', or 'union' statement in it)", data_loc, r"union\b")
        return {
            "decorators": decorators,
            "name": name,
            "paramdefs": paramdefs,
            "inherit": inherit,
            "docstring": docstring,
            "variants": variants,
            "shared_stmts": shared_stmts,
            "data_loc": data_loc,
            "body_loc": body_loc,
            "kind": "union",
        }

    def check_union_variant_paramdefs(self, original, loc, decorators, paramdefs, kwd):
        """Raise an error for type parameters on the variant of a union at loc, whose keyword is kwd."""
        if paramdefs:
            raise CoconutDeferredSyntaxError(
                "a union's variants can't have type parameters of their own (give them to the union, whose type parameters all of its variants share)",
                self.get_data_loc(original, loc, decorators),
                kwd + r"[^\S\n]+\w+[^\S\n]*(\[)",
            )

    def check_union_attrs_not_defined(self, original, loc, code, where, top_level=0):
        """Raise an error if code, which is where (in a union, at loc), defines __union_variants__ or __union__ at top_level (see
        defined_before_use), which Coconut sets on the union to its variants and to the union itself (see make_union)."""
        for attr, attr_regex, value in (
            ("__union_variants__", self.union_variants_attr_regex, "its variants"),
            ("__union__", self.union_attr_regex, "the union itself"),
        ):
            if defined_before_use(code, attr, ignore_uses=True, top_level=top_level):
                name_loc = attr_regex.search(original, loc)
                raise CoconutDeferredSyntaxError(
                    "a union's '" + attr + "' is set by Coconut to " + value + ", so it can't be defined in " + where,
                    name_loc.start() if name_loc else loc,
                    attr,
                )

    def make_union(self, original, info, loc=None, outer=None):
        """Make the union (or case data) that info describes (see get_union_info).

        For the outermost union (at loc), returns its code; for a union in a union, outer is what it gets from the unions it's
        in (see below), and it returns (its code, the names of its variants that aren't unions, including those of the unions
        in it), since the variants of a union in a union are also variants of the unions it's in."""
        name = info["name"]
        decorators = info["decorators"]
        data_loc = info["data_loc"]
        base_name = union_base_prefix + name
        endline = self.wrap_loc(original, data_loc) + "\n"
        out = []

        # since the base class has to come before the variants, statements get reordered,
        #  so make sure the first line of each piece has the right line number
        def with_ln(code, item_loc):
            """Mark the first line of code with the line number of item_loc."""
            return self.mark_first_line_with_ln(code, lineno(item_loc, original))

        # handle type parameters (type params on >= 3.12 and type var assignments on < 3.12), which the variants of the outermost
        #  union, including the variants of the unions in it, share
        if outer is None:
            paramdefs = info["paramdefs"]
            native_params = ""
            own_typevar_defs = ""
            if self.target_info >= (3, 12):
                if paramdefs:
                    native_params = "[" + ", ".join(paramdefs) + "]"
            else:
                own_typevar_defs = "".join(paramdefs)
            # (which go with the union line, rather than with the first decorator's line)
            out.append(self.class_typevar_defs(self.mark_lines_with_ln(own_typevar_defs, lineno(data_loc, original))))
            param_args = self.get_type_param_args(paramdefs)
            any_param_args = self.get_any_type_param_args(paramdefs)
            params = {
                "paramdefs": paramdefs,
                "native_params": native_params,
                "args": param_args,
                "subscript": "[" + ", ".join(param_args) + "]" if param_args else "",
                "any_subscript": "[" + ", ".join(any_param_args) + "]" if any_param_args else "",
            }
            outer_from_bases = []
            outer_shared_code = ""
        else:
            params = outer["params"]
            outer_from_bases = outer["from_bases"]
            outer_shared_code = outer["shared_code"]
        params_subscript = params["subscript"]

        # (inside a class body, the union and its variants, as forward references, have to be qualified by the classes they're in)
        cls_context = self.current_parsing_context("class")
        name_prefix = cls_context["name_prefix"] if cls_context is not None else ""

        # (the class parsing contexts of the variants, including those of the unions in it, are kept in the union's own)
        union_class = cls_context if outer is None else outer["class"]["variant_classes"][name]

        # type checkers see self in a method of the base class as an instance of the base class, which isn't any of the variants,
        #  so it can't be used where the union is expected (as in a method that returns Neg(self)) or matched exhaustively, even
        #  though it's always one of the variants, so we tell them that it's an instance of the union
        # (for a generic union, that's as the Union of its variants, since when Pyright infers the variance of its type parameters
        #  from the first of these methods that it looks at, going through the union's own name takes it around in a circle
        #  that leaves the type parameters in the type of that method unsolved wherever it's called; and for a union in a
        #  function or class, since type checkers don't all see its name as a type there, as it's assigned rather than defined)
        self_type = name_prefix + name
        if params["args"] or name_prefix or self.parsing_context["func"]:
            self_type = self.union_of_types([
                name_prefix + variant_name + params_subscript
                for variant_name in self.union_leaf_variant_names(info)
            ])
        shared_stmts = [self.annotate_union_self(stmt, name + params_subscript, self_type) for stmt in info["shared_stmts"]]

        # the variants inherit from the base classes given with from again after their own (see below), so any base class that's
        #  a call, which might not give the same class again, is only evaluated once
        own_from_bases = []
        if info["inherit"]:
            for base in split_at_top_level(info["inherit"], ",")[0]:
                base = base.strip()
                if "(" in base:
                    base_var = union_base_prefix + "from_" + name + "_" + str(len(own_from_bases))
                    out += [base_var, " = ", base, endline]
                    base = base_var
                if base:
                    own_from_bases.append(base)
        # (the base classes given with from that the variants list again, including those of the unions that this union is in,
        #  which come after its own, as its variants' own come before them; object, which every class ends with anyway,
        #  would be a duplicate base below 3)
        from_bases = []
        for base in own_from_bases + outer_from_bases:
            if base != "object" and base not in from_bases:
                from_bases.append(base)
        if outer is None:
            base_bases = ["_coconut.union_base"] + own_from_bases
            if params["paramdefs"] and self.target_info < (3, 12):
                base_bases.append(self.get_generic_for_typevars())
        else:
            # (a union in a union is a variant of it, whose own base classes come after it)
            base_bases = [outer["base"]] + own_from_bases + [base for base in outer_from_bases if base not in own_from_bases]

        # type checkers see __union_variants__ (which is set below, once the variants exist) as a ClassVar of the variants that
        #  aren't unions, including those of the unions in it (a union in a union overrides the one it inherits with a narrower
        #  type, which Pyright reports, since it could be reassigned)
        if params["any_subscript"]:
            # (except in a generic union, where naming the variants there makes Pyright lose the types of fields that refer to
            #  the union, since it infers the variance of the union's type parameters from all of its members, which would go
            #  around in a circle through the variants' fields, so there, they're seen as subclasses of the union, which, since
            #  a ClassVar can't refer to type variables, is generic in Any)
            variant_type = "_coconut.typing.Type[" + name_prefix + base_name + params["any_subscript"] + "]"
        else:
            variant_types = [
                "_coconut.typing.Type[" + name_prefix + variant_name + "]"
                for variant_name in self.union_leaf_variant_names(info)
            ]
            variant_type = self.union_of_types(variant_types)
        variants_typedef = "_coconut.typing.ClassVar[_coconut.typing.Tuple[" + variant_type + ", ...]]"
        variants_decl = self.union_class_var_decl("__union_variants__", variants_typedef, outer is not None)
        # (and __union__, which is set below too, as a ClassVar of the base class itself, generic in Any in a generic union,
        #  which a union in a union narrows in the same way)
        union_typedef = "_coconut.typing.ClassVar[_coconut.typing.Type[" + name_prefix + base_name + params["any_subscript"] + "]]"
        union_decl = self.union_class_var_decl("__union__", union_typedef, outer is not None)

        # base class (with the with: block)
        #  (which is defined under an internal name (see below), so it has to be given its real name)
        base_name_str = "_coconut_py_str(" + repr(name) + ")"
        if decorators:
            # decorators apply to the base class, as they would to a class with later subclasses: before the
            #  variants are defined, such that they inherit from whatever the decorators return
            #  (and after the base class has its real name, so that's the name the decorators see)
            out += [decorators, "@_coconut.class_named(", base_name_str, ")", endline]
        out += [
            "class ", base_name, params["native_params"], "(", ", ".join(base_bases), "):", endline,
            openindent,
            info["docstring"],
            "__slots__ = ()", endline,
            "if TYPE_CHECKING:", endline,
            openindent, variants_decl, endline, union_decl, endline, closeindent,
            # (the names of the variants, which mark the base classes of unions as soon as they exist, before their variants
            #  do, for the error that instantiating the union itself raises, which type checkers don't need to see, and would
            #  see as a different type in a union in it; see union_base in the header)
            "else:", endline,
            openindent,
            "_coconut_union_variants = ", tuple_str_of(self.union_leaf_variant_names(info), add_quotes=True), endline,
            closeindent,
        ] + shared_stmts
        if shared_stmts:
            # (which always need this below 3.14, since we annotate self in them (see annotate_union_self))
            lazy_annotate_call = self.lazy_annotate_class_call(
                union_class,
                always=self.target.startswith("3"),
                closure_names=get_annotation_names(self.reformat(self_type, ignore_errors=True)) if self.parsing_context["func"] else (),
            )
            if lazy_annotate_call is not None:
                out += ["if not TYPE_CHECKING: ", lazy_annotate_call, endline]
        out.append(closeindent)
        if not decorators:
            out += ["_coconut.class_named(", base_name_str, ")(", base_name, ")", endline]
        # the runtime sees the base class, which with --no-wrap must be defined before the variants, since
        #  their field types can refer to it, but otherwise is defined after them, since type checkers
        #  don't resolve references to the type checking definition properly after another definition
        # (the header defines TYPE_CHECKING, and pyright only recognizes the bare name, not _coconut.typing.TYPE_CHECKING)
        runtime_def = [name, " = ", base_name, endline]
        if self.no_wrap:
            out += ["if not TYPE_CHECKING:", endline, openindent] + runtime_def + [closeindent]

        # variants, which inherit from the base class, which comes first in their bases, such that the with: block in it replaces
        #  the methods that data variants would otherwise get from their fields' tuple class and generate themselves (which they
        #  leave out if the with: block defines them; see assemble_data), as if each variant's body had them, while the base
        #  classes of the union come after their own fields or base classes, as for a data type with a from: the variants list
        #  them again after their own, which puts their own before them even if they're tuples themselves
        #  (the with: blocks of the unions that this union is in apply to its variants too, after its own)
        own_shared_code = self.with_raw_funcdefs("".join(shared_stmts))
        shared_code = outer_shared_code + own_shared_code
        base = base_name + params_subscript
        data_variant_decorators = self.union_data_variant_decorators(info)
        # (the methods that the with: block defines are warned about here, once, rather than in each data variant)
        if data_variant_decorators:
            self.warn_inconsistent_data_methods(
                original,
                data_loc,
                info["body_loc"],
                info["kind"],
                name,
                lambda method_name: defined_before_use(own_shared_code, method_name, ignore_uses=True),
                lambda method_name: True,
                # (the methods that the with: block defines get derived for each variant that's decorated with derive_data_methods)
                all(self.derives_data_methods(variant_decorators) for variant_decorators in data_variant_decorators),
                is_union=True,
            )
        self.note_if_no_dict(base_name, base_bases, own_shared_code)
        self.note_if_plain_data(base_name, base_bases, own_shared_code, decorators)
        variant_names = []
        for variant_kind, variant_loc, variant in info["variants"]:
            if variant_kind in ("data", "match data"):
                if variant_kind == "data":
                    variant_decorators, variant_name, _, variant_args, variant_inherit, variant_stmts = variant
                else:
                    variant_decorators, variant_name, _, variant_inherit, variant_stmts = variant[:5]
                variant_names.append(variant_name)
                # (object, which would have to come last, is left out, as are its union's base classes that it already has)
                variant_bases = [variant_base.strip() for variant_base in split_at_top_level(variant_inherit, ",")[0]] if variant_inherit else []
                variant_bases = [variant_base for variant_base in variant_bases if variant_base and variant_base != "object"]
                variant_inherit = ", ".join(variant_bases + ["_coconut.union_variant"] + [from_base for from_base in from_bases if from_base not in variant_bases])
                variant_paramdefs = params["paramdefs"] if self.target_info >= (3, 12) else ()
                variant_of = (base, shared_code, info["kind"] + " variant", union_class["variant_classes"][variant_name])
                if variant_kind == "data":
                    variant_def = self.make_datadef(original, variant_loc, [
                        variant_decorators,
                        variant_name,
                        variant_paramdefs,
                        variant_args,
                        variant_inherit,
                        variant_stmts,
                    ], generic_args=params["args"], variant_of=variant_of)
                else:
                    variant_def = self.make_match_data_variant(original, variant_loc, variant, variant_paramdefs, variant_inherit, variant_of)
            elif variant_kind == "class":
                variant_decorators, variant_name, _, classlist_toks, body = variant
                variant_names.append(variant_name)
                variant_def = self.make_classdef(
                    original,
                    variant_loc,
                    variant_decorators,
                    variant_name,
                    params["paramdefs"] if self.target_info >= (3, 12) else (),
                    classlist_toks,
                    body,
                    variant_bases=([base], ["_coconut.union_variant"] + from_bases),
                )
            else:
                internal_assert(variant_kind == "union", "invalid union variant kind", variant_kind)
                # (every line before the body of a union's base class already has its line number)
                variant_decorators = True
                variant_def, nested_variant_names = self.make_union(original, variant, outer={
                    "class": union_class,
                    "params": params,
                    "base": base,
                    "from_bases": from_bases,
                    "shared_code": shared_code,
                })
                variant_names += nested_variant_names
            # (with decorators, every line before the variant's body already has its line number)
            out.append(variant_def if variant_decorators else with_ln(variant_def, variant_loc))
        # (each variant warns about its own methods, while the methods that the with: block defines are warned about here, once)
        no_dict_variants = [variant_name for variant_name in variant_names if variant_name in self.no_dict_class_names]
        if no_dict_variants:
            self.warn_no_dict_cached_property(
                original,
                info["body_loc"],
                info["kind"] + " '" + name + "'",
                (
                    "its variants have" if len(no_dict_variants) == len(variant_names)
                    else "its variant '" + no_dict_variants[0] + "' has" if len(no_dict_variants) == 1
                    else "its variants " + join_words(["'" + variant_name + "'" for variant_name in no_dict_variants], "and") + " have"
                ),
                info["kind"] + " " + name + " from Base",
            )

        # while the type checker sees the Union of the variants
        union_members = [variant_name + params_subscript for variant_name in variant_names]
        if params["paramdefs"] and self.target_info >= (3, 12):
            # (type checkers don't let the value of a type statement in a class body see the names in the class body,
            #  so there the variants are qualified by the classes they're in)
            type_checking_def = "type " + name + params["native_params"] + " = " + " | ".join(name_prefix + member for member in union_members)
        elif params["paramdefs"]:
            type_checking_def = name + " = _coconut.typing.Union[" + ", ".join(union_members) + "]"
        else:
            # (the X | Y form, rather than Union[X, Y], also lets type checkers accept isinstance(x, name);
            #  it's fine on any target since it's only seen by type checkers, which require 3.10+ anyway)
            type_checking_def = name + " = " + " | ".join(union_members)
        # (and the runtime sets __union_variants__, now that the variants exist, to what their names are bound to, and __union__ to
        #  the base class, which is what the union's name is bound to, after any decorators, and which every variant inherits it
        #  from, since the base class comes first in the bases of each of its variants, which puts it before the base classes of
        #  the unions that its union is in, and before any other base classes, in the variant's MRO)
        out += [
            "if TYPE_CHECKING:", endline,
            openindent, type_checking_def, endline, closeindent,
            "else:", endline,
            openindent, base_name, ".__union_variants__ = ", tuple_str_of(variant_names), endline,
            base_name, ".__union__ = ", base_name, endline,
        ] + ([] if self.no_wrap else runtime_def) + [
            closeindent,
        ]
        if outer is not None:
            return "".join(out), variant_names
        return self.back_to_last_line_number("".join(out), original, loc)

    def union_of_types(self, types):
        """Get the type that type checkers see as the Union of the given types."""
        # (type checkers reject a Union of one type)
        return types[0] if len(types) == 1 else "_coconut.typing.Union[" + ", ".join(types) + "]"

    def union_class_var_decl(self, attr, typedef, overrides):
        """Declare attr, which Coconut sets at runtime on the base class of a union (see make_union), with the given type, for
        type checkers, in the base class, where, if overrides (in a union in a union), it overrides the one that the base class
        inherits with a narrower type, which Pyright reports, since it could be reassigned."""
        ignore = " pyright: ignore[reportIncompatibleVariableOverride]" if overrides else ""
        if self.target_info >= (3, 6):
            decl = attr + ": " + self.wrap_typedef(typedef, for_py_typedef=True, always_wrap=True)
            if ignore:
                decl += self.wrap_comment(ignore)
            return decl
        return attr + " = " + self.any_type_ellipsis() + self.wrap_comment(" type: " + typedef + ("  #" + ignore if ignore else ""))

    def make_match_data_variant(self, original, loc, variant, paramdefs, inherit, variant_of):
        """Make the pattern-matching data variant (see union_match_data_variant_handle) of a union at loc, which inherits
        from inherit after its fields, and is generic in the given type parameters (on targets that have them), where
        variant_of is as for make_datadef."""
        decorators, name, _, _, stmts, defaults_def, new_def, replace_def, namedtuple_call, fields, field_types = variant
        body_code = self.data_body_code(stmts)
        shared_code = variant_of[1]
        # a __new__ or _replace that the with: block of the union defines replaces the one that checks the patterns, as one
        #  that the variant's body defines would (see shared_stmts_override), but our __new__ is only deleted after the
        #  _replace that checks the patterns again has kept it, so that _replace still checks them
        extra_stmts = new_def
        if not self.shared_stmts_override(body_code, shared_code, "_replace"):
            extra_stmts += replace_def
        if self.shared_stmts_override(body_code, shared_code, "__new__"):
            extra_stmts += handle_indentation(
                """
if not TYPE_CHECKING:
    del __new__
                """,
                add_newline=True,
            )
        if self.data_defines_ops(body_code):
            ops_base_def, namedtuple_call = self.make_data_ops_base(name, fields, {i: field_type for i, field_type in enumerate(field_types) if field_type is not None}, namedtuple_call)
            defaults_def += ops_base_def
        return self.assemble_data(original, loc, decorators, name, namedtuple_call, inherit, extra_stmts, stmts, fields, paramdefs, fields_def=defaults_def, variant_of=variant_of, field_types=field_types)

    def union_leaf_variant_names(self, info):
        """Get the names of the variants of the union that info describes that aren't unions, including those of the unions in it."""
        out = []
        for variant_kind, _, variant in info["variants"]:
            if variant_kind == "union":
                out += self.union_leaf_variant_names(variant)
            else:
                out.append(variant[1])
        return out

    def union_data_variant_decorators(self, info):
        """Get the decorators of all the data variants of the union that info describes, including those of the unions in it."""
        out = []
        for variant_kind, _, variant in info["variants"]:
            if variant_kind in ("data", "match data"):
                out.append(variant[0])
            elif variant_kind == "union":
                out += self.union_data_variant_decorators(variant)
        return out

    def annotate_union_self(self, code, union_type, self_type):
        """Annotate the self parameter of the methods in the given code from the with: block of the union union_type with
        self_type (for methods that aren't static or class methods, whose self parameter is just a name or already
        annotated as union_type; see annotate_union_self_param), including in the type signatures of typed case defs."""
        out = []
        for raw_line in literal_lines(code, True):
            bef_ind, line, aft_ind = split_leading_trailing_indent(raw_line)
            func_ref_match = self.func_ref_regex.match(line)
            if func_ref_match:
                func_data = self.get_ref("func", func_ref_match.group(1))
                decorators, funcdef = func_data[2:4]
                new_funcdef = funcdef
                if (
                    not self.method_kind_decorator_regex.search(decorators)
                    # (MyPy reports the annotation where the parameter is, which below 3 is on a line with its type
                    #  comment, after which MyPy doesn't see an ignore comment)
                    and (self.target.startswith("3") or not self.use_mypy_types)
                ):
                    case_def_match = self.case_def_prefix_regex.match(funcdef)
                    if case_def_match:
                        # the definition of a typed case def takes anything, and type checkers see its self parameter
                        #  only in its type signatures and in the checks that its cases handle what those say they do
                        #  (see base_case_funcdef_handle), which only type checkers see, so those get the annotation
                        type_param_code, all_type_defs, check_defs = self.get_ref("case_def", case_def_match.group(2))
                        name_match = self.def_name_regex.match(all_type_defs[0]) if all_type_defs else None
                        # (which are implicitly static or class methods)
                        if name_match and name_match.group(1) not in implicit_cls_methods:
                            new_funcdef = (
                                funcdef[:case_def_match.start(2)]
                                + self.add_ref("case_def", (
                                    type_param_code,
                                    [self.annotate_union_self_param(type_def, union_type, self_type) for type_def in all_type_defs],
                                    [self.annotate_union_self_param(check_def, union_type, self_type) for check_def in check_defs],
                                ))
                                + funcdef[case_def_match.end(2):]
                            )
                    else:
                        name_match = self.def_name_regex.match(funcdef)
                        # (which are implicitly static or class methods)
                        if name_match and name_match.group(1) not in implicit_cls_methods:
                            new_funcdef = self.annotate_union_self_param(funcdef, union_type, self_type)
                if new_funcdef != funcdef:
                    line = (
                        funcwrapper
                        + self.add_ref("func", func_data[:3] + (new_funcdef,) + func_data[4:])
                        + line[func_ref_match.end():]
                    )
            out += [bef_ind, line, aft_ind]
        return "".join(out)

    def annotate_union_self_param(self, funcdef, union_type, self_type):
        """Annotate the first parameter of the function definition funcdef with self_type, which is how type checkers should
        see union_type, the union whose with: block it's in, if it's just a name (see plain_first_param_regex) or already
        annotated with union_type, ignoring type checkers' error that it isn't a supertype of the class that it's in."""
        funcdef = self.strip_union_self_annotation(funcdef, union_type)
        param_match = self.plain_first_param_regex.match(funcdef)
        if not param_match:
            return funcdef
        # (type checkers report annotating self with a type that isn't a supertype of the class it's in,
        #  which a union isn't for them, since they see it as the Union of the variants, where the
        #  parameter is, but still use the annotation)
        param_start, param_end = param_match.span(2)
        if self.target.startswith("3"):
            # (with --no-wrap-types, the annotation still can't be evaluated eagerly, since self_type isn't defined until after
            #  the methods are, and unlike the annotations in the code being compiled, nobody asked for this one)
            self_typedef = self.wrap_typedef(self_type, for_py_typedef=True, always_wrap=self.no_wrap and self.target_info < (3, 14))
            funcdef = funcdef[:param_start] + param_match.group(2) + ": " + self_typedef + funcdef[param_end:]
            return self.add_comment_to_first_line(
                funcdef,
                " type: ignore[misc]" if self.use_mypy_types else " pyright: ignore[reportGeneralTypeIssues]",
            )
        # (as in typedef_handle, the parameter, with the comma after it if there is one, goes on its own
        #  line with its type comment, after which the ignore comment goes)
        comma_match = self.leading_comma_regex.match(funcdef, param_end)
        if comma_match:
            param_end = comma_match.end()
        return (
            funcdef[:param_start]
            + non_syntactic_newline
            + funcdef[param_start:param_end]
            + self.wrap_comment(" type: " + self_type + "  # pyright: ignore[reportGeneralTypeIssues]")
            + non_syntactic_newline
            + funcdef[param_end:]
        )

    def strip_union_self_annotation(self, funcdef, union_type):
        """Remove the annotation of the first parameter of the function definition funcdef if it's exactly union_type, the
        union whose with: block it's in, so that annotate_union_self_param annotates it the same way as when it has none."""
        param_match = self.first_param_regex.match(funcdef)
        if not param_match:
            return funcdef
        name_end = param_match.end()
        if self.target.startswith("3"):
            colon_match = self.annotation_colon_regex.match(funcdef, name_end)
            if not colon_match:
                return funcdef
            annotation_start = colon_match.end()
            # (below 3.7, the annotation is wrapped in a string, which is the replacement of a marker; see wrap_typedef)
            marker_match = self.comma_then_marker_regex.match(funcdef, annotation_start)
            replacement = None
            if marker_match and not marker_match.group(1):
                replacement = self.add_code_before_replacements.get(marker_match.group(2))
            if replacement is not None:
                if not (replacement.startswith(strwrapper) and replacement.endswith(unwrapper)):
                    return funcdef
                reftype, data = self.get_ref(None, replacement[len(strwrapper):-len(unwrapper)])
                if reftype != "str":
                    return funcdef
                annotation = data[0]
                annotation_end = marker_match.end()
            else:
                annotation_end = annotation_start
                depth = 0
                while annotation_end < len(funcdef) and (depth or funcdef[annotation_end] not in ",)="):
                    c = funcdef[annotation_end]
                    if c in "\n" + non_syntactic_newline:
                        return funcdef
                    elif c in "([{":
                        depth += 1
                    elif c in ")]}":
                        depth -= 1
                    annotation_end += 1
                annotation = funcdef[annotation_start:annotation_end]
            if annotation_end >= len(funcdef) or funcdef[annotation_end] not in ",)":
                return funcdef
            stripped = funcdef[:name_end] + funcdef[annotation_end:]
        else:
            # (the annotation is a type comment on the parameter's own line, which is the replacement of a marker; see typedef_handle)
            marker_match = self.comma_then_marker_regex.match(funcdef, name_end)
            if not marker_match:
                return funcdef
            replacement = self.add_code_before_replacements.get(marker_match.group(2))
            comment_end = unwrapper + non_syntactic_newline
            if replacement is None or not (replacement.startswith("#") and replacement.endswith(comment_end)):
                return funcdef
            reftype, comment = self.get_ref(None, replacement[1:-len(comment_end)])
            if reftype != "comment" or not comment.startswith(" type:"):
                return funcdef
            annotation = assert_remove_prefix(comment, " type:")
            stripped = (
                funcdef[:param_match.start(2)].rstrip(non_syntactic_newline)
                + param_match.group(2)
                + (marker_match.group(1) or "")
                + funcdef[marker_match.end():]
            )
        if "".join(annotation.split()) != "".join(union_type.split()):
            return funcdef
        return stripped

    def datadef_handle(self, original, loc, tokens):
        """Process data blocks."""
        return self.make_datadef(original, loc, tokens)

    def make_datadef(self, original, loc, tokens, generic_args=None, variant_of=None):
        """Create a data type from data block tokens.

        generic_args are the type parameters (as subscript arguments) that the data type is generic in
        (by default, those of its own type parameters), which its fields' types can refer to.

        variant_of is, for a union variant (which is made in the handler for its union), (the base class of the variants, the
        code of the union's with: block, what kind of variant it is for messages, its class parsing context)."""
        if len(tokens) == 5:
            decorators, name, paramdefs, original_args, stmts = tokens
            inherit = None
        elif len(tokens) == 6:
            decorators, name, paramdefs, original_args, inherit, stmts = tokens
        else:
            raise CoconutInternalException("invalid datadef tokens", tokens)
        self.data_type_fields[name] = None
        # (the line that the generated code goes with; see assemble_data)
        data_ln = lineno(self.get_data_loc(original, loc, decorators), original)

        all_args = []  # (string definition, typedef or None) for all args
        base_args = []  # names of all the non-starred args
        req_args = 0  # number of required arguments
        starred_arg = None  # starred arg if there is one else None
        starred_typedef = None  # typedef for the starred arg if there is one else None
        types = {}  # arg position to typedef for arg
        arg_defaults = {}  # arg position to default for arg
        default_exprs = {}  # arg position to code of default for arg
        for i, arg in enumerate(original_args):

            star, default, typedef = False, None, None
            if "name" in arg:
                argname, = arg
            elif "default" in arg:
                argname, default = arg
            elif "star" in arg:
                argname, = arg
                star = True
            elif "type star" in arg:
                argname, typedef = arg
                star = True
            elif "type" in arg:
                argname, typedef = arg
            elif "type default" in arg:
                argname, typedef, default = arg
            else:
                raise CoconutInternalException("invalid data arg tokens", arg)

            if argname.startswith("_"):
                raise CoconutDeferredSyntaxError("data fields cannot start with an underscore", loc, arg_span_regex(r"\*?", argname))
            if argname in base_args:
                # (pointing at the second one)
                span_regex = arg_span_regex(r"\*?", argname)
                raise CoconutDeferredSyntaxError(
                    "duplicate data field '{name}'".format(name=argname),
                    loc,
                    None if span_regex is None else r"[(,][ \t\f]*" + re.escape(argname) + r"(?![\w.])[^\n]*?" + span_regex,
                )
            if star:
                internal_assert(default is None, "invalid default in starred data field", default)
                if i != len(original_args) - 1:
                    raise CoconutDeferredSyntaxError("starred data field must come last", loc, arg_span_regex(r"\*", argname))
                starred_arg = argname
                starred_typedef = typedef
            else:
                if default is not None:
                    arg_defaults[i] = "__new__.__defaults__[{i}]".format(i=len(arg_defaults))
                    default_exprs[i] = default
                elif arg_defaults:
                    raise CoconutDeferredSyntaxError(
                        "data fields with defaults must come after data fields without",
                        loc,
                        arg_span_regex("", argname),
                    )
                else:
                    req_args += 1
                base_args.append(argname)
            if typedef:
                types[i] = "_coconut.typing.Tuple[" + typedef + ", ...]" if star else typedef
            all_args.append((("*" if star else "") + argname, typedef))

        self.data_type_required_fields[name] = tuple(base_args[:req_args])
        self.data_type_fields[name] = tuple(base_args + ([] if starred_arg is None else ["*" + starred_arg]))

        # (a field named cls would conflict with the usual name for __new__'s first argument)
        new_cls = "_coconut_cls" if "cls" in base_args or starred_arg == "cls" else "cls"
        body_code = self.data_body_code(stmts)
        shared_code = variant_of[1] if variant_of is not None else ""
        namedtuple_args = base_args + ([] if starred_arg is None else [starred_arg])

        defaults_def = ""
        if default_exprs:
            default_inds = ordered(default_exprs)
            defaults_def, new_defaults = self.make_data_defaults(original, loc, paramdefs, namedtuple_args, [default_exprs[i] for i in default_inds], body_code)
            for i, default in zip(default_inds, new_defaults):
                arg_str, typedef = all_args[i]
                all_args[i] = (arg_str + "=" + default, typedef)

        def shared_overrides(method_name):
            """Whether the with: block of a union replaces our version of the given method (see shared_stmts_override)."""
            return self.shared_stmts_override(body_code, shared_code, method_name)

        # a __new__ that the body (or the with: block of a union) defines replaces ours, and type checkers
        #  don't allow redefining it, so we leave ours out unless the body uses it first or the field defaults need it
        keep_new = arg_defaults or not self.data_body_overrides(body_code, shared_code, "__new__")

        if generic_args is None:
            generic_args = self.get_type_param_args(paramdefs)
        new_return_type = self.data_new_return_type(name, paramdefs, generic_args, types)
        new_sig_end = self.data_new_sig_end(new_return_type)

        extra_stmts = ""
        if starred_arg is not None:
            # the methods that handle the starred field are only for runtime, since type checkers
            #  see them as invalid overrides of NamedTuple's, whose types are already right for data types
            if starred_typedef is None:
                starred_arg_property_def = "def " + starred_arg + "(self):"
            elif self.target.startswith("3"):
                starred_arg_property_def = "def " + starred_arg + "(self) -> " + self.wrap_typedef(types[len(original_args) - 1], for_py_typedef=True) + ":"
            else:
                starred_arg_property_def = "def " + starred_arg + "(self):" + self.wrap_type_comment(types[len(original_args) - 1], is_return=True)
            if base_args:
                if keep_new:
                    extra_stmts += handle_indentation(
                        '''
def __new__({new_cls}, {all_args}){new_sig_end}
    return _coconut.tuple.__new__({new_cls}, {base_args_tuple} + {starred_arg})
                        ''',
                        add_newline=True,
                    ).format(
                        new_cls=new_cls,
                        all_args=self.join_data_new_args(all_args, data_ln),
                        new_sig_end=new_sig_end,
                        base_args_tuple=tuple_str_of(base_args),
                        starred_arg=starred_arg,
                    )
                extra_stmts += self.data_star_methods(
                    shared_overrides,
                    starred_arg,
                    '''
def __repr__(self):
    _coconut_fields = _coconut_tuple_getitem(self, _coconut_all_fields)
    return "{name}({repr_format})" % ({repr_fields},)
                    ''',
                    ("_make", '''
@_coconut.classmethod
def _make(cls, iterable, {kwd_only}new=_coconut.tuple.__new__, len={tuple_len}):
    result = new(cls, iterable)
    if len(result) < {req_args}:
        raise _coconut.TypeError("Expected at least {req_args} argument(s), got %d" % len(result))
    return result
                    '''),
                    ("_asdict", '''
def _asdict(self):
    return _coconut.OrderedDict((f, _coconut.getattr(self, f)) for f in self._fields)
                    '''),
                    ("_replace", '''
def _replace(_self, **kwds):
    result = _self._make(_coconut.tuple(_coconut.map(kwds.pop, {quoted_base_args_tuple}, {self_iter})) + kwds.pop("{starred_arg}", _self.{starred_arg}))
    if kwds:
        raise _coconut.TypeError("Got unexpected field names: " + _coconut.repr(kwds.keys()))
    return result
                    '''),
                    (starred_arg, '''
@_coconut.property
{starred_arg_property_def}
    return {starred_items}
                    '''),
                ).format(
                    name=name,
                    # (the body can define its own _asdict, so the fields are read directly)
                    repr_format=", ".join(arg + "=%r" for arg in base_args + ["*" + starred_arg]),
                    repr_fields=", ".join(["_coconut_fields[" + str(i) + "]" for i in range(len(base_args))] + ["_coconut_fields[" + str(len(base_args)) + ":]"]),
                    starred_arg=starred_arg,
                    starred_arg_property_def=starred_arg_property_def,
                    req_args=req_args,
                    # (a data type can define its own __getitem__, __len__, and __iter__, so its fields go through tuple's)
                    starred_items="_coconut_tuple_getitem(self, _coconut.slice(" + str(len(base_args)) + ", None))",
                    quoted_base_args_tuple=tuple_str_of(base_args, add_quotes=True),
                    tuple_len="_coconut_tuple_len",
                    self_iter="_coconut_tuple_getitem(_self, _coconut_all_fields)",
                    kwd_only=("*, " if self.target.startswith("3") else ""),
                )
            else:
                if keep_new:
                    extra_stmts += handle_indentation(
                        '''
def __new__({new_cls}, {all_args}){new_sig_end}
    return _coconut.tuple.__new__({new_cls}, {arg})
                        ''',
                        add_newline=True,
                    ).format(
                        new_cls=new_cls,
                        all_args=self.join_data_new_args(all_args, data_ln),
                        new_sig_end=new_sig_end,
                        arg=starred_arg,
                    )
                extra_stmts += self.data_star_methods(
                    shared_overrides,
                    starred_arg,
                    '''
def __repr__(self):
    return "{name}(*{arg}=%r)" % ({self_items},)
                    ''',
                    ("_make", '''
@_coconut.classmethod
def _make(cls, iterable, {kwd_only}new=_coconut.tuple.__new__, len=None):
    return new(cls, iterable)
                    '''),
                    ("_asdict", '''
def _asdict(self):
    return _coconut.OrderedDict([("{arg}", {self_items})])
                    '''),
                    ("_replace", '''
def _replace(_self, **kwds):
    result = _self._make(kwds.pop("{arg}", {self_iter}))
    if kwds:
        raise _coconut.TypeError("Got unexpected field names: " + _coconut.repr(kwds.keys()))
    return result
                    '''),
                    (starred_arg, '''
@_coconut.property
{starred_arg_property_def}
    return {self_items}
                    '''),
                ).format(
                    name=name,
                    arg=starred_arg,
                    starred_arg_property_def=starred_arg_property_def,
                    kwd_only=("*, " if self.target.startswith("3") else ""),
                    self_items="_coconut_tuple_getitem(self, _coconut_all_fields)",
                    self_iter="_coconut_tuple_getitem(_self, _coconut_all_fields)",
                )
        elif keep_new and arg_defaults:
            extra_stmts += handle_indentation(
                '''
def __new__({new_cls}, {all_args}){new_sig_end}
    return _coconut.tuple.__new__({new_cls}, {base_args_tuple})
                ''',
                add_newline=True,
            ).format(
                new_cls=new_cls,
                all_args=self.join_data_new_args(all_args, data_ln),
                new_sig_end=new_sig_end,
                base_args_tuple=tuple_str_of(base_args),
            )

        if arg_defaults:
            # (only pattern-matching uses the first of these, and the second is the namedtuple attribute that other libraries
            #  get the defaults from; type checkers can't see that __new__.__defaults__ exists)
            extra_stmts += handle_indentation(
                '''
if not TYPE_CHECKING:
    {data_defaults_var} = {arg_defaults}
    _field_defaults = {field_defaults}
                ''',
                add_newline=True,
            ).format(
                data_defaults_var=data_defaults_var,
                arg_defaults=dict_to_str(arg_defaults),
                field_defaults="{" + ", ".join('"' + base_args[i] + '": ' + default for i, default in ordered(arg_defaults.items())) + "}",
            )
            # (once the field defaults have been taken from our __new__, it has to make way for
            #  one that the with: block of a union defines, which it would otherwise hide)
            if shared_overrides("__new__"):
                extra_stmts += handle_indentation(
                    """
if not TYPE_CHECKING:
    del __new__
                    """,
                    add_newline=True,
                )

        # data types replace tuple's +, *, and reversed * (see data_tuple_ops), so a body can define its own with any signature,
        #  but type checkers hold those to tuple's, so they see a data type whose body defines any of them as getting them
        #  first from _coconut.data_ops, whose versions take and return anything; that satisfies Pyright, which checks an
        #  override against the first version of the method in each base class, but not MyPy, which checks every class in
        #  the MRO, including tuple (the ones a data type doesn't define return NotImplemented, see assemble_data, which type
        #  checkers see as they are, so data types that define none of them compile as they did)
        data_ops = self.data_defines_ops(body_code)

        fields_def = ""
        if types and generic_args or starred_arg is not None:
            # type checkers need a class of their own to see the fields as coming from when the fields' types refer to
            #  type parameters, since a functional NamedTuple can't be generic (the type parameters have no meaning in
            #  its field types), such that e.g. Box[int]().x is an int, and when there's a starred field, since the data
            #  type is then the tuple of its other fields followed by the starred field's elements, which no NamedTuple is
            fields_def, namedtuple_call = self.make_data_fields_base(name, namedtuple_args, types, paramdefs, generic_args, data_ln, starred_arg, starred_typedef, new_return_type, data_ops)
        else:
            namedtuple_call = self.make_namedtuple_call(name, namedtuple_args, types)
            if data_ops:
                fields_def, namedtuple_call = self.make_data_ops_base(name, namedtuple_args, types, namedtuple_call)

        return self.assemble_data(
            original,
            loc,
            decorators,
            name,
            namedtuple_call,
            inherit,
            extra_stmts,
            stmts,
            base_args,
            paramdefs,
            match_args_differ=starred_arg is not None,
            fields_def=defaults_def + fields_def,
            variant_of=variant_of,
            field_names=namedtuple_args,
            field_types=tuple(types.get(i) for i in range(len(namedtuple_args))),
        )

    def data_in_class_body(self):
        """Determine whether the data type that's being defined is directly in the body of another class."""
        cls_stack = self.parsing_context["class"]
        return len(cls_stack) > 1 and not cls_stack[-2]["in_method"]

    def in_class_body_vars(self, original, loc, names, class_ind=-1):
        """Get which of the given names might be names of the class body with the given index in the class parsing contexts, which
        what's at loc, with the current scope, is directly in."""
        class_vars = self.current_parsing_context("scope")["parent"]["all_vars"]
        # (what the header of a compound statement binds, such as a for loop's variable, isn't known until after what's in it)
        if class_vars is None or ind_change(original[self.parsing_context["class"][class_ind]["loc"]:loc]) > 1:
            return names
        return names & class_vars

    def get_data_default_store(self, loc, name, kind="data_default"):
        """Get where to store what the given name is outside of the data type at loc for the defaults of its fields (or for its
        body, if kind is "data_outer"; see separate_data_body_vars)."""
        if self.data_in_class_body() and self.parsing_context["func"]:
            return self.class_store(kind + "_" + name, loc, class_ind=-2)
        store_var = self.get_temp_var((kind, name), loc)
        # (a class body can't see the names of a class body that it's in; see def_for_class_lambda)
        return "_coconut.globals()[" + repr(store_var) + "]" if self.data_in_class_body() else store_var

    def make_data_defaults(self, original, loc, paramdefs, field_names, defaults, body_code):
        """Make the given defaults of the fields of a data type, which are run in its class body, use what the names in them
        are outside of it, as those of a function do, where body_code is the code of its body. Any that would be something else
        there are stored in variables, which is only necessary for names that the class body binds, such as those of its fields,
        and for those of a class body that it's in.

        Returns (definitions that go before the data type, new defaults)."""
        names = set()
        for default in defaults:
            self.get_code_names(default, names)
        # (type parameters are only defined in the data type on 3.12+, and have names of Coconut's own below it)
        names -= set(keyword_vars + const_vars + ("TYPE_CHECKING",)) | set(paramdef.split(":", 1)[0].split("=", 1)[0].strip("* ") for paramdef in paramdefs)
        if not names:
            return "", defaults

        need_store = names & set(field_names)
        # (at the top level of a module, what's in the body after the defaults doesn't change what they see)
        if self.parsing_context["func"] or self.data_in_class_body():
            need_store |= names & self.get_code_names(body_code)
        if self.data_in_class_body():
            need_store |= self.in_class_body_vars(original, loc, names, class_ind=-2)
        need_store = set(name for name in need_store if not name.startswith(reserved_prefix))
        if not need_store:
            return "", defaults

        # (the code that defines a default's statement lambdas goes right before what the default is in, so if that uses any of
        #  the names, such as for a default of its own, the whole default has to go before the data type)
        early_defaults = [
            i for i, default in enumerate(defaults)
            if any(name in self.add_code_before for name in self.get_code_names(default)) and self.get_code_names(default, own_scope_only=True) & need_store
        ]
        new_defaults, stores = ClassBodyRenamer(self, need_store).rename(
            [default for i, default in enumerate(defaults) if i not in early_defaults],
            partial(self.get_data_default_store, loc),
        )
        defs = [store + " = " + name + "\n" for name, store in stores.items()]
        for i in early_defaults:
            store = self.get_data_default_store(loc, str(i))
            defs.append(store + " = " + defaults[i] + "\n")
            new_defaults.insert(i, store)
        return "".join(defs), new_defaults

    def separate_data_body_vars(self, loc, field_names, body):
        """Make what the given compiled body of a data type uses in the class body itself, rather than in a method, be what it is
        outside of the data type, even if it has the name of a field, as Coconut's own code for the fields binds their names in
        the class body.

        Returns (definitions that go before the data type, the new body, which has to be wrapped as an early passthrough (see
        process_deferred_code)), or None if the body is fine as it is."""
        names = self.get_code_names(body, own_scope_only=True) & set(field_names)
        if not names:
            return None
        # (unlike a default, the body can't see the names of a class body that the data type is in, as a lambda there can't)
        in_class_body = self.data_in_class_body()
        (new_body,), stores = ClassBodyRenamer(self, names).rename(
            [self.process_deferred_code(body)],
            partial(self.get_data_default_store, loc, kind="data_outer" if in_class_body else "data_default"),
        )
        if not stores:
            return None
        return "".join(store + " = " + ("(lambda: " + name + ")()" if in_class_body else name) + "\n" for name, store in stores.items()), new_body

    def data_field_annotations(self, field_names, field_types):
        """Get the statements that annotate the given fields of a data type in its body with their types (see assemble_data)."""
        if not any(field_types):
            return []
        annotations = [
            # (the necessary add_code_before will already have been done for the class that the fields come from)
            (name, self.wrap_typedef(typedef or "_coconut.typing.Any", for_py_typedef=self.target_info >= (3, 6), duplicate=True, for_runtime=True))
            for name, typedef in zip(field_names, field_types)
        ]
        if self.target_info >= (3, 6):
            return [name + ": " + annotation for name, annotation in annotations]
        return ["__annotations__ = {" + ", ".join('"' + name + '": ' + annotation for name, annotation in annotations) + "}"]

    def get_any_type_param_args(self, paramdefs):
        """Get the arguments to subscript a generic class with for the given type parameter definitions, as for
        get_type_param_args, but with Any for each type variable, ... for each parameter specification, and any number
        of Anys for each type variable tuple, for type annotations that can't refer to type variables, such as ClassVars."""
        if not paramdefs:
            return []
        if self.target_info < (3, 12):
            kinds = [TypeVarFunc for TypeVarFunc, _ in self.current_parsing_context("typevars")["new_typevars"]]
        else:
            kinds = [
                "ParamSpec" if paramdef.startswith("**") else "TypeVarTuple" if paramdef.startswith("*") else "TypeVar"
                for paramdef in (paramdef.strip() for paramdef in paramdefs)
            ]
        any_args = []
        for kind in kinds:
            if kind == "ParamSpec":
                any_args.append("...")
            elif kind == "TypeVarTuple":
                any_tuple = "_coconut.typing.Tuple[_coconut.typing.Any, ...]"
                any_args.append("*" + any_tuple if self.target_info >= (3, 11) else "_coconut.typing.Unpack[" + any_tuple + "]")
            else:
                internal_assert(kind == "TypeVar", "invalid type parameter kind", kind)
                any_args.append("_coconut.typing.Any")
        return any_args

    def get_type_param_args(self, paramdefs):
        """Get the arguments to subscript a generic class with for the given type parameter definitions."""
        if not paramdefs:
            return []
        if self.target_info < (3, 12):
            return self.get_typevar_args()
        param_args = []
        for paramdef in paramdefs:
            param_name = paramdef.split(":", 1)[0].split("=", 1)[0].strip()
            param_args.append(param_name.lstrip("*") if param_name.startswith("**") else param_name)
        return param_args

    def make_data_fields_base(self, name, namedtuple_args, types, paramdefs, generic_args, data_ln, starred_arg=None, starred_typedef=None, new_return_type=None, data_ops=False):
        """Define a class with the given fields for a data type that is generic or has a starred field to inherit from,
        where data_ln is the line number that the data type's generated code goes with, new_return_type is
        what type checkers should see the data type's constructor return (see data_new_return_type), and data_ops
        is whether type checkers should see it get its operators from _coconut.data_ops first (see make_datadef).

        Returns (definition, base class)."""
        base_name = data_fields_prefix + name
        field_types = [types.get(i, "_coconut.typing.Any") for i in range(len(namedtuple_args))]
        # (type parameters that no field's type can refer to are left to the data type itself)
        is_generic = bool(types and generic_args)
        if not is_generic:
            class_name = base_name
            generic = ""
            base = base_name
        elif self.target_info >= (3, 12):
            # (the type parameters are the data type's, which are only in scope in its own definition)
            class_name = base_name + "[" + ", ".join(paramdefs) + "]"
            generic = ""
            base = base_name + "[" + ", ".join(generic_args) + "]"
        else:
            class_name = base_name
            generic = "_coconut.typing.Generic[" + ", ".join(generic_args) + "]"
            base = base_name + "[" + ", ".join(generic_args) + "]"

        # type parameters infer their variance, and a type checker that gives every NamedTuple a __replace__ that takes
        #  its fields (as Pyright does from Python 3.13) counts that against them, which makes every type parameter of
        #  a NamedTuple invariant, so type checkers see a tuple class that declares the fields itself instead (see
        #  make_data_fields_class); the exception is MyPy, which treats the type parameters of data types as invariant
        #  either way, and so sees a NamedTuple, with its more precise _replace and _fields, wherever one can be generic
        #  (that takes the class syntax, which needs variable annotations, which there are none of below 3.6) and can
        #  describe the data type (which it can't with a starred field, whose elements are the data type's own)
        # (at runtime, a NamedTuple made with the class syntax still has to be given its data type's name)
        set_name_stmt = "_coconut.class_named(_coconut_py_str(" + repr(name) + "))(" + base_name + ")\n"
        if self.use_mypy_types and self.target_info >= (3, 6) and starred_arg is None:
            # (a NamedTuple made with the class syntax can't have other base classes, so this doesn't get data_ops, which
            #  only helps type checkers other than MyPy anyway)
            type_checking_def = self.make_namedtuple_class(class_name, generic, namedtuple_args, field_types)
            runtime_is_type_checking_def = self.target_info >= (3, 12)
        else:
            type_checking_def = self.make_data_fields_class(class_name, generic, namedtuple_args, field_types, data_ln, starred_arg, starred_typedef, new_return_type, data_ops)
            runtime_is_type_checking_def = False

        if runtime_is_type_checking_def:
            fields_def = type_checking_def + "if not TYPE_CHECKING:\n" + openindent + set_name_stmt + closeindent
        else:
            if not is_generic:
                # (without type parameters, what the data type inherits from at runtime doesn't need a class of its own)
                runtime_def = base_name + " = " + self.make_namedtuple_call(name, namedtuple_args, types, duplicate=True) + "\n"
            elif self.target_info >= (3, 12):
                runtime_def = self.make_namedtuple_class(class_name, generic, namedtuple_args, field_types) + set_name_stmt
            else:
                # the class syntax only supports generic NamedTuples at runtime on 3.11+, so at runtime
                #  a generic subclass of a functional NamedTuple stands in for it
                runtime_def = "".join([
                    "class ", base_name, "(", self.make_namedtuple_call(name, namedtuple_args, types, duplicate=True), ", ", generic, "):\n",
                    openindent, "__slots__ = ()\n", closeindent,
                ])
            fields_def = "".join([
                "if TYPE_CHECKING:\n",
                openindent, type_checking_def, closeindent,
                "else:\n",
                openindent, runtime_def, closeindent,
            ])
        return fields_def, base

    def make_data_ops_base(self, name, namedtuple_args, types, namedtuple_call):
        """Define the base class of a data type whose fields can be a NamedTuple (made by the given call) that type checkers see
        as getting its operators from _coconut.data_ops first (see make_datadef), which at runtime is just that NamedTuple.

        Returns (definition, base class)."""
        base_name = data_fields_prefix + name
        fields_def = "".join([
            "if TYPE_CHECKING:\n",
            openindent,
            "class ", base_name, "(_coconut.data_ops, ", namedtuple_call, "):\n",
            openindent, "pass\n", closeindent,
            closeindent,
            "else:\n",
            openindent, base_name, " = ", self.make_namedtuple_call(name, namedtuple_args, types, duplicate=True), "\n", closeindent,
        ])
        return fields_def, base_name

    def make_namedtuple_class(self, class_name, generic, namedtuple_args, field_types):
        """Define a NamedTuple with the given fields using the class syntax (which is the only way to define a generic one)."""
        out = ["class ", class_name, "(_coconut.typing.NamedTuple", (", " + generic if generic else ""), "):\n", openindent]
        for argname, field_type in zip(namedtuple_args, field_types):
            out += [argname, ": ", self.wrap_typedef(field_type, for_py_typedef=True), self.data_field_type_ignore(argname), "\n"]
        out.append(closeindent)
        return "".join(out)

    def data_field_type_ignore(self, argname):
        """Get the comment, if any, to put on the line that declares the given field of a generic data type for type checkers,
        which, as for a NamedTuple made by calling it, shouldn't see a field that replaces one of tuple's methods as an error."""
        return " " + self.type_ignore_comment() if argname in ("count", "index") else ""

    def make_data_fields_class(self, class_name, generic, namedtuple_args, field_types, data_ln, starred_arg=None, starred_typedef=None, new_return_type=None, data_ops=False):
        """Define the class that type checkers see the fields of a data type as coming from where they can't be shown
        a NamedTuple: a tuple of the fields' types whose constructor and attributes are the fields (everything else
        that a NamedTuple has comes from _coconut.data_fields, which only exists for type checkers), which gets its
        operators from _coconut.data_ops first if data_ops (see make_datadef).

        A starred field, which is always the last one, is the tuple of all the elements after the other fields.

        Only for code that only type checkers see, so the fields' types are always wrapped in strings (as they have
        to be in the base class to refer to anything defined later, including the data type itself)."""
        def always_wrap(typedef, duplicate=True):
            return self.wrap_typedef(typedef, for_py_typedef=False, duplicate=duplicate, always_wrap=True)

        # (data fields can't start with an underscore, so this can't be a field)
        new_cls = "_cls" if "cls" in namedtuple_args else "cls"
        use_annotations = self.target.startswith("3")
        if starred_arg is None:
            num_base_args = len(namedtuple_args)
            tuple_types = [always_wrap(field_type, duplicate=False) for field_type in field_types]
            new_arg_types = field_types
        else:
            num_base_args = len(namedtuple_args) - 1
            starred_typedef = starred_typedef or "_coconut.typing.Any"
            field_types = field_types[:-1] + ["_coconut.typing.Tuple[" + starred_typedef + ", ...]"]
            tuple_types = [always_wrap(field_type, duplicate=False) for field_type in field_types[:-1]]
            starred_type = always_wrap(starred_typedef, duplicate=False)
            if not tuple_types:
                tuple_types = [starred_type, "..."]
            elif self.use_mypy_types:
                # (MyPy rejects indexing a tuple of the other fields followed by the elements past the other fields,
                #  so it sees a tuple of any number of any of them instead)
                tuple_types = ["_coconut.typing.Union[" + ", ".join(tuple_types + [starred_type]) + "]", "..."]
            else:
                tuple_types.append("_coconut.typing.Unpack[_coconut.typing.Tuple[" + starred_type + ", ...]]")
            new_arg_types = field_types[:-1] + [starred_typedef]
        new_arg_names = namedtuple_args[:num_base_args] + ["*" + argname for argname in namedtuple_args[num_base_args:]]
        if use_annotations:
            new_args = ", ".join(argname + ": " + always_wrap(arg_type) for argname, arg_type in zip(new_arg_names, new_arg_types))
        else:
            new_args = self.join_data_new_args(list(zip(new_arg_names, new_arg_types)), data_ln)
        out = [
            "class ", class_name, "(", ("_coconut.data_ops, " if data_ops else ""), "_coconut.typing.Tuple[", ", ".join(tuple_types), "], _coconut.data_fields", (", " + generic if generic else ""), "):\n",
            openindent,
            # (as at runtime, a starred field can't be matched positionally by a class pattern)
            "__match_args__ = ", tuple_str_of(namedtuple_args[:num_base_args], add_quotes=True), "\n",
            # (the bodies are never run, and are written such that there's nothing in them for type checkers to reject
            #  when they get the type of a field wrong, as some do for recursive types that another module uses first,
            #  nor when the constructor returns the data type, which is a subclass that type checkers don't let
            #  this class's instances be)
            "def __new__(", new_cls, ", ", new_args, ")", self.data_new_sig_end(new_return_type), "\n",
            openindent,
            "return _coconut.tuple.__new__(" + new_cls + ")" if new_return_type is None else "raise _coconut.NotImplementedError()",
            "\n", closeindent,
        ]
        for i, (argname, field_type) in enumerate(zip(namedtuple_args, field_types)):
            property_def = "def " + argname + "(self)"
            property_body = "raise _coconut.NotImplementedError()"
            type_ignore = self.data_field_type_ignore(argname)
            if use_annotations:
                property_def += " -> " + always_wrap(field_type) + ":" + type_ignore
            elif self.use_mypy_types:
                # (MyPy only applies an ignore comment on a function's first line, whether ours or
                #  one from the data line, to the function's type comment if that's on the next line)
                property_def += ":" + type_ignore + "\n" + self.wrap_type_comment(field_type, is_return=True)
            elif type_ignore:
                # (other type checkers report what's wrong with a type comment on the comment's line, which only has a line
                #  number if it's the function's first line, which then has no room for the ignore comment, so the type is
                #  left for them to infer from the tuple's)
                property_def += ":" + type_ignore
                property_body = "return self[" + str(i) + (":" if i >= num_base_args else "") + "]"
            else:
                property_def += ":" + self.wrap_type_comment(field_type, is_return=True)
            out += [
                "@_coconut.property\n",
                property_def, "\n",
                openindent, property_body, "\n", closeindent,
            ]
        out.append(closeindent)
        return "".join(out)

    def data_new_return_type(self, name, paramdefs, generic_args, types):
        """Get the type that type checkers should see the constructor of the data type name return, given its type
        parameters (paramdefs) and the arguments that subscript it with them (generic_args), and its fields' types
        (types), or None for them to infer it, which they do unless some type parameters aren't in any field's type.

        Type checkers can only solve such a type parameter from the type they expect the data type to be, which they
        don't know when the data type is called through something else, e.g. when Coconut tail-calls it, and there they
        leave it unsolved, such that, given union Either[L, R] with data Right(r: R), they wouldn't see Right(x) as
        an Either[int, str], so the constructor returns the data type with Any for those type parameters instead."""
        if not generic_args:
            return None
        field_types = " ".join(types.values())
        # (a ParamSpec or TypeVarTuple can't be Any, so it's left for type checkers to solve as before)
        not_typevars = set()
        if self.target_info >= (3, 12):
            not_typevars.update(paramdef.split(":", 1)[0].split("=", 1)[0].strip().lstrip("*") for paramdef in paramdefs if paramdef.startswith("*"))
        else:
            typevar_info = self.current_parsing_context("typevars")
            if typevar_info is not None:
                not_typevars.update(typevar_name for TypeVarFunc, typevar_name in typevar_info["new_typevars"] if TypeVarFunc != "TypeVar")
        return_args = []
        for arg in generic_args:
            if (
                arg.startswith("*")
                or not re.match(r"[^\W\d]\w*$", arg, re.U)
                or arg in not_typevars
                or re.search(r"(?<![\w.])" + re.escape(arg) + r"(?!\w)", field_types)
            ):
                return_args.append(arg)
            else:
                return_args.append("_coconut.typing.Any")
        if return_args == generic_args:
            return None
        # (inside a class body, the data type, as a forward reference, has to be qualified by the classes it's in)
        cls_context = self.current_parsing_context("class")
        name_prefix = cls_context["name_prefix"] if cls_context is not None else ""
        return name_prefix + name + "[" + ", ".join(return_args) + "]"

    def data_new_sig_end(self, return_type):
        """Get the end of the line that defines a data type's __new__, from after its closing parenthesis, for a __new__
        that type checkers should see return return_type (or None for them to infer what it returns)."""
        if return_type is None:
            return ":"
        elif self.target.startswith("3"):
            # (always wrapped, since it refers to the data type, which doesn't exist yet)
            return " -> " + self.wrap_typedef(return_type, for_py_typedef=False, always_wrap=True) + ":"
        else:
            return ":" + self.wrap_type_comment(return_type, is_return=True)

    def join_data_new_args(self, all_args, data_ln):
        """Join the (arg definition, typedef or None) pairs for a data type's __new__ into a typed argument list,
        where data_ln is the line number that the data type's generated code goes with."""
        if self.target.startswith("3"):
            out = []
            for arg_str, typedef in all_args:
                if typedef is not None:
                    argname, eq, default = arg_str.partition("=")
                    arg_str = argname + ": " + self.wrap_typedef(typedef, for_py_typedef=True) + eq + default
                out.append(arg_str)
            return ", ".join(out)
        else:
            # Python 2 doesn't support annotations (or trailing commas after *args), so use type comments
            #  (with each typed argument on its own line, since some versions of MyPy apply
            #  an argument's type comment to the first argument on its line; each of those lines
            #  needs its line number, since otherwise it would get the number of the line after the data line,
            #  which is where type checkers would then report e.g. an undefined name in the argument's type)
            line_end = self.wrap_line_number(data_ln) + non_syntactic_newline
            out = ""
            for i, (arg_str, typedef) in enumerate(all_args):
                if typedef is not None and not out.endswith(non_syntactic_newline):
                    out += line_end
                out += arg_str
                if i < len(all_args) - 1:
                    out += ","
                if typedef is not None:
                    out += self.wrap_type_comment(typedef) + line_end
                elif i < len(all_args) - 1:
                    out += " "
            return out

    def make_namedtuple_call(self, name, namedtuple_args, types=None, of_args=None, duplicate=False):
        """Construct a namedtuple call."""
        if types:
            wrapped_types = [
                self.wrap_typedef(types.get(i, "_coconut.typing.Any"), for_py_typedef=False, duplicate=duplicate)
                for i in range(len(namedtuple_args))
            ]
        else:
            wrapped_types = None
        if name is None:
            return (
                "_coconut_mk_anon_namedtuple("
                + tuple_str_of(namedtuple_args, add_quotes=True)
                + ("" if wrapped_types is None else ", " + tuple_str_of(wrapped_types))
                + ("" if of_args is None else ", of_args=" + tuple_str_of(of_args) + "")
                + ")"
            )
        elif wrapped_types is None:
            return '_coconut.collections.namedtuple("' + name + '", ' + tuple_str_of(namedtuple_args, add_quotes=True) + ')' + ("" if of_args is None else tuple_str_of(of_args))
        else:
            return '_coconut.typing.NamedTuple("' + name + '", [' + ", ".join(
                '("' + argname + '", ' + wrapped_type + ")"
                for argname, wrapped_type in zip(namedtuple_args, wrapped_types)
            ) + "])" + ("" if of_args is None else tuple_str_of(of_args))

    def data_body_code(self, stmts):
        """Get the code of the given data body tokens, for inspecting what it defines."""
        return self.with_raw_funcdefs("".join(
            "".join(stmt) for stmt in stmts
            # (the location of the first statement of a complex body isn't code)
            if not isinstance(stmt, str) or not stmt.isdigit()
        ))

    def get_data_loc(self, original, loc, decorators):
        """Get the location of the start of the data line of the data type definition at loc, which is at its first decorator if it
        has any, in which case the data line is the line after the last line of its decorators (as the class line is)."""
        if not decorators:
            return loc
        start_ln = lineno(loc, original)
        data_loc = loc
        for _ in range(self.last_ln_in(decorators, start_ln) + 1 - start_ln):
            next_newline = original.find("\n", data_loc)
            if next_newline == -1:
                break
            data_loc = next_newline + 1
        return data_loc

    def shared_stmts_override(self, body_code, shared_code, name):
        """Determine whether the with: block (shared_code) of a union replaces the given generated
        method of one of its variants (whose body is body_code): they define it, and the variant's body doesn't
        refer to it at all (since a body that defines it itself replaces both, and one that uses the generated
        one, as in addpattern def __add__, needs it)."""
        return (
            bool(shared_code)
            and defined_before_use(shared_code, name, ignore_uses=True)
            and not compile_regex(r"(?<![\w.])" + re.escape(name) + r"(?!\w)").search(body_code)
        )

    def data_has_bases(self, inherit):
        """Determine whether a data type that inherits from the given base classes has any that could define methods that its
        tuple methods would hide, where all union variants inherit from _coconut.union_variant (see make_union)."""
        return inherit is not None and inherit != "_coconut.union_variant"

    def data_defines_ops(self, body_code):
        """Determine whether type checkers have to see a data type with the given body as getting its operators from
        _coconut.data_ops first (see make_datadef)."""
        return any(defined_before_use(body_code, op_name, ignore_uses=True) for op_name in data_tuple_ops)

    def data_body_overrides(self, body_code, shared_code, name):
        """Determine whether a data type leaves out the given generated method because its body (body_code)
        replaces it, by defining it before using it (see defined_before_use), or because it's a union
        variant whose union's with: block (shared_code) replaces it (see shared_stmts_override)."""
        return (
            defined_before_use(body_code, name)
            or self.shared_stmts_override(body_code, shared_code, name)
        )

    def data_defines(self, body_code, shared_code, name):
        """Determine whether a data type (whose body is body_code) has its own version of the given method, rather than
        the one that it would get from the tuple of its fields: its body defines it, or it's a union variant whose union's
        with: block (shared_code) defines it."""
        return defined_before_use(body_code, name, ignore_uses=True) or bool(shared_code) and defined_before_use(shared_code, name, ignore_uses=True)

    def find_block_def(self, original, body_loc, name, fallback_loc):
        """Get (loc, endpoint) for the name of the first definition of the given method in the block whose first
        statement is at body_loc (e.g. the body of a data type) and not nested in another one, or (fallback_loc, None)
        if there isn't one (or body_loc is None)."""
        if body_loc is None:
            return fallback_loc, None
        op = data_cmp_ops.get(name)
        def_regex = compile_regex(
            r"\bdef\s+(" + re.escape(name) + r")\b|^(" + re.escape(name) + r")\s*(?::[^=\n]*)?=(?!=)"
            + (r"|\bdef\s*(\(\s*" + re.escape(op) + r"\s*\))" if op is not None else "")
        )
        for content_loc, content in self.block_lines(original, body_loc):
            def_match = def_regex.search(content)
            if def_match:
                group = next(i for i in range(1, def_regex.groups + 1) if def_match.group(i) is not None)
                return content_loc + def_match.start(group), content_loc + def_match.end(group)
        return fallback_loc, None

    def block_lines(self, original, body_loc):
        """Get the (loc, text) of each line of code (without its indentation) at the top level of the block whose first
        statement is at body_loc."""
        line_start = original.rfind("\n", 0, body_loc) + 1
        body_indent = None
        while line_start < len(original):
            line_end = original.find("\n", line_start)
            if line_end == -1:
                line_end = len(original)
            line = original[line_start:line_end]
            # (the lines where the indentation changes start with markers for that)
            content = line.lstrip(openindent + closeindent + " \t")
            if content and not content.startswith("#"):
                content_start = len(line) - len(content)
                indent = len(line[:content_start].replace(openindent, "").replace(closeindent, ""))
                if body_indent is None:
                    body_indent = indent
                elif indent < body_indent:
                    break
                if indent == body_indent:
                    yield line_start + content_start, content
            line_start = line_end + 1

    def note_if_class(self, name, bases, decorators):
        """Keep track of the given name being defined as a class, unless it has decorators or keyword arguments (e.g. a
        metaclass), or bases is None because it might, since those could define it as something else."""
        if self.class_names is not None and not decorators and bases is not None and not any("=" in base or "*" in base for base in bases):
            self.class_names.add(name)

    def note_if_no_dict(self, name, bases, body_code, has_slots=True):
        """Keep track of whether the instances of the class with the given name, base classes, and body are known not to have
        a __dict__, which is only if its __slots__ is empty (has_slots is whether it has any) and all of its base classes
        are known not to have one."""
        if has_slots and all(base.split("[")[0].strip() in self.no_dict_class_names for base in bases) and not self.other_slots_regex.search(body_code):
            self.no_dict_class_names.add(name)
        else:
            self.no_dict_class_names.discard(name)

    def note_if_plain_data(self, name, bases, body_code, decorators, num_fields=None):
        """Keep track of whether the data type with the given name, base classes, body, decorators, and number of fields (or None
        for the base class of a union) is a plain tuple of its fields, without its own way to get them or which of them there are."""
        if (
            not decorators
            and all(self.plain_data_types.get(base.split("[")[0].strip(), 0) is None for base in bases)
            and not any(defined_before_use(body_code, method, ignore_uses=True) for method in ("__getitem__", "__len__", "__match_args__"))
        ):
            self.plain_data_types[name] = num_fields

    match_data_fields_regex = lazy_compile_regex(r"_coconut_match_data_fields\((\w+), (\w+), [^,()]+, ([0-9]+)\)")

    def read_known_data_fields(self, name_targets, func_code):
        """Make the code of a function, where name_targets is known_import_targets for it, get the fields of the plain data
        types that this module defines from instances of them directly, rather than by calling _coconut_match_data_fields (which
        still handles instances of their subclasses), since that's much faster."""
        def direct_read(call):
            item, name, num_pos = call.groups()
            if self.plain_data_types.get(name) != int(num_pos) or not self.is_known_class(name_targets, name):
                return call.group(0)
            return "{item} if _coconut_type({item}) is {name} and _coconut.len({item}) == {num_pos} else {call}".format(
                item=item,
                name=name,
                num_pos=num_pos,
                call=call.group(0),
            )
        return self.match_data_fields_regex.sub(direct_read, func_code)

    def warn_no_dict_cached_property(self, original, body_loc, what, who, header):
        """Warn about the methods decorated with cached_property in the block whose first statement is at body_loc (or None),
        which defines what (e.g. "data type 'Report'"), since who (e.g. 'data types have') no __dict__. header is how to write
        a definition of it that inherits from a class."""
        if body_loc is None:
            return
        for line_loc, line in self.block_lines(original, body_loc):
            decorator_match = self.cached_property_decorator_regex.match(line)
            if decorator_match:
                self.strict_err_or_warn(
                    "cached_property doesn't work on {what}, since {who} no __dict__ to store the result in;"
                    " to use it, inherit from a class (as in '{header}', with 'class Base' defined normally)".format(
                        what=what,
                        who=who,
                        header=header,
                    ),
                    original,
                    line_loc,
                    noqa_able=True,
                    endpoint=line_loc + decorator_match.end(),
                )

    # (the decorators end with the markers for their line numbers, rather than with a newline)
    derive_data_methods_decorator_regex = lazy_compile_regex(r"^[ \t]*@[ \t]*derive_data_methods(?![\w.(\[ \t])", re.MULTILINE)

    def derives_data_methods(self, decorators):
        """Whether the given decorators of a data type include derive_data_methods."""
        return bool(decorators) and self.derive_data_methods_decorator_regex.search(decorators) is not None

    def warn_inconsistent_data_methods(self, original, loc, body_loc, kind, name, defines, is_own, derives, field_names=(), is_union=False):
        """Warn about the methods of the data type (or, if is_union, the with: block of the union) of the given kind at loc,
        whose body starts at body_loc (or None if it's on the data line), which defines the ones that defines says it does (and
        is_own says which of them it defines itself, rather than getting them from its union), that are inconsistent
        with the ones that it otherwise gets from the tuple of its fields, except for the ones that derive_data_methods
        derives, if derives (whether it's decorated with derive_data_methods, or for a union, all of its data variants are).

        field_names are the names of its fields, which it can't define methods with the names of."""
        # (each group is the methods that it should define all of, if it defines any of the ones that it's triggered by;
        #  a data type that only defines __contains__, count, or index, which are often something else, doesn't need the
        #  other sequence methods, but one that defines its other sequence methods needs them, since tuple's search its fields)
        for group, triggers, what in (
            (
                data_seq_methods + tuple(method_name for method_name in data_seq_search_methods if method_name not in field_names),
                data_seq_methods + data_optional_seq_methods,
                "come from the tuple of its fields",
            ),
            (data_cmp_methods, data_cmp_methods, "compare the tuples of its fields"),
        ):
            triggered = [method_name for method_name in triggers if defines(method_name)]
            defined = [method_name for method_name in group if defines(method_name)] + [method_name for method_name in triggered if method_name not in group]
            missing = [method_name for method_name in group if not defines(method_name)]
            if not triggered or not missing or not any(is_own(method_name) for method_name in defined):
                continue
            # (derive_data_methods derives the comparisons that it doesn't define from the ones that it does, and its other
            #  sequence methods from its __getitem__ and __len__, but raises an error if it defines others without them)
            missing_core = [method_name for method_name in missing if method_name in ("__getitem__", "__len__")]
            if derives:
                if not missing_core:
                    continue
                missing = missing_core
            effects = []
            for method_name in missing:
                effects += {
                    "__iter__": ["iteration", "unpacking"],
                    "__getitem__": ["indexing", "slicing"] + (["$[...]"] if not defines("__iter_getitem__") else []),
                    "__len__": ["len()", "truthiness"],
                    "__contains__": ["in"],
                    "count": ["count()"],
                    "index": ["index()"],
                    "__lt__": ["<"],
                    "__le__": ["<="],
                    "__gt__": [">"],
                    "__ge__": [">="],
                }[method_name]
            if missing_core and not defines("__reversed__"):
                effects.append("reversed()")
            if derives:
                fix = (
                    "define {missing_and} too, or leave out {triggered}"
                    " (@derive_data_methods can only derive the others from __getitem__ and __len__, so it raises an error without them)"
                )
            elif not missing_core:
                fix = "define {missing_and} too, leave out {triggered}, or {derive_them}"
            elif len(missing_core) < len(missing):
                fix = "define {missing_and} too, leave out {triggered}, or define just {missing_core_and} and {derive_them}"
            else:
                fix = "define {missing_and} too, or leave out {triggered}"
            warn_loc, warn_endpoint = self.find_block_def(original, body_loc, next(method_name for method_name in defined if is_own(method_name)), loc)
            self.strict_err_or_warn(
                (
                    "{kind} '{name}' defines {defined} but not {missing}, so {those} still {what} and {match} its {defined}"
                    " (affecting {effects}{total_ordering}); " + fix
                ).format(
                    kind=kind,
                    name=name,
                    defined=join_words(defined, "and"),
                    triggered=join_words(triggered, "and"),
                    missing=join_words(missing, "or"),
                    missing_and=join_words(missing, "and"),
                    missing_core_and=join_words(missing_core, "and"),
                    # (derive_data_methods can't be applied to a union itself)
                    derive_them="put @derive_data_methods before each of its data variants" if is_union else "use @derive_data_methods",
                    those="those" if len(missing) > 1 else "that",
                    what=what if len(missing) > 1 else what.replace("come ", "comes ").replace("compare ", "compares "),
                    match="don't match" if len(missing) > 1 else "doesn't match",
                    effects=join_words(effects, "and"),
                    total_ordering="; functools.total_ordering can't fill {them} in, since tuple already defines {them}".format(
                        them="them" if len(missing) > 1 else "it",
                    ) if group is data_cmp_methods else "",
                ),
                original,
                warn_loc,
                noqa_able=True,
                endpoint=warn_endpoint,
            )
        if defines("__eq__") and not defines("__hash__") and is_own("__eq__"):
            warn_loc, warn_endpoint = self.find_block_def(original, body_loc, "__eq__", loc)
            self.strict_err_or_warn(
                "{kind} '{name}' defines __eq__ but not __hash__, so its hash still comes from the tuple of its fields, which breaks sets and dicts"
                " whenever instances that are equal have different fields; define __hash__ to match, or set __hash__ = None to make it unhashable".format(
                    kind=kind,
                    name=name,
                ),
                original,
                warn_loc,
                noqa_able=True,
                endpoint=warn_endpoint,
            )

    def data_star_methods(self, shared_overrides, starred_arg, repr_def, *runtime_defs):
        """Get the template for the methods of a data type with a starred field, leaving out those that
        the with: block of its union replaces (according to shared_overrides).

        runtime_defs are (name, definition) for the methods that are only for runtime."""
        out = '_coconut_data_star_field = "' + starred_arg + '"\n'
        if not shared_overrides("__repr__"):
            out += handle_indentation(repr_def, add_newline=True)
        runtime_code = "\n".join(method_def for method_name, method_def in runtime_defs if not shared_overrides(method_name))
        if runtime_code:
            out += "if not TYPE_CHECKING:\n" + handle_indentation(runtime_code, add_newline=True, extra_indent=1)
        return out

    def assemble_data(self, original, loc, decorators, name, namedtuple_call, inherit, extra_stmts, stmts, match_args, paramdefs=(), match_args_differ=False, fields_def="", variant_of=None, field_names=None, field_types=()):
        """Create a data class definition from the given components.

        variant_of is, for a union variant, whose type variables are handled by its union, (the base class of the variants,
        which comes first in its bases, the code of the union's with: block, what kind of variant it is for messages, its class
        parsing context).

        field_names are the names of all the fields, including a starred one (by default, match_args), and field_types are their
        types (with None for each one that doesn't have one).

        IMPORTANT: Any changes to assemble_data must be reflected in the
        definition of Expected in header.py_template.
        """
        if match_args_differ:
            self.starred_data_type_names.add(name)
        if field_names is None:
            field_names = match_args
        data_name = name

        # a data type is the tuple of its fields, so one whose body (or whose union's with: block) defines some of
        #  tuple's methods but not the others that go with them warns, since the others still use its fields (as for an
        #  __eq__ without a __hash__)
        body_code = self.data_body_code(stmts)
        shared_code = variant_of[1] if variant_of is not None else ""

        def defines(method_name):
            """Whether the data type has its own version of the given method (see data_defines)."""
            return self.data_defines(body_code, shared_code, method_name)

        def is_own(method_name):
            """Whether the data type's body defines the given method itself (rather than getting it from the with: block of
            its union, which warns about them itself; see make_union)."""
            return defined_before_use(body_code, method_name, ignore_uses=True)
        if "complex" in stmts:
            body_loc = int(stmts[-2])
        else:
            body_loc = None
        self.warn_inconsistent_data_methods(
            original,
            loc,
            body_loc,
            "data type" if variant_of is None else variant_of[2],
            data_name,
            defines,
            is_own,
            self.derives_data_methods(decorators),
            field_names,
        )
        bases = split_at_top_level(inherit, ",")[0] if inherit else []
        if variant_of is not None:
            bases.append(variant_of[0])
        bases = [base for base in bases if base.strip()]
        self.note_if_no_dict(data_name, bases, body_code)
        if not match_args_differ:
            self.note_if_plain_data(data_name, bases, body_code, decorators, len(field_names))
        self.note_if_class(data_name, bases, decorators)
        if data_name in self.no_dict_class_names:
            self.warn_no_dict_cached_property(
                original,
                body_loc,
                ("data type" if variant_of is None else variant_of[2]) + " '" + data_name + "'",
                "data types have",
                "data " + data_name + "(...) from Base",
            )
        # (the class that a data type gets its fields from has their types too, but only the class that a type annotation is in has
        #  it in its __annotations__, which is where other libraries look for it)
        own_methods = self.data_field_annotations(field_names, field_types)
        # (namedtuple's _make, _replace, and _asdict go through its __len__ and __iter__, which it can define, as does its
        #  __repr__ on PyPy 2, so it gets ones that use the tuple of its fields, as everything else that's about its fields
        #  does; data types with a starred field already have their own)
        #  (as does the __replace__ that namedtuple has on Python 3.13+, which is what copy.replace uses, so that goes
        #  through the data type's _replace, which, for a pattern-matching data type, checks its patterns)
        for method_name, method_def in (
            () if match_args_differ else (
                ("_make", "_coconut.classmethod(_coconut.data_fields_make)"),
                ("_replace", "_coconut.data_fields_replace"),
                ("_asdict", "_coconut.data_fields_asdict"),
                ("__repr__", "_coconut.data_fields_repr"),
            )
        ) + (
            ("__replace__", "_coconut.data_copy_replace"),
        ):
            if not defines(method_name):
                own_methods.append(method_name + " = " + method_def)
        # (where namedtuple's fields are properties that go through its own __getitem__, as they do below Python 3.8 and on
        #  PyPy, or its own __len__, as on GraalPy, whatever the target, they get ones that read the tuple of its fields
        #  instead, which the header works out once by trying a namedtuple; its starred field, if any, already has its own)
        getter_names = field_names[:-1] if match_args_differ else field_names
        if getter_names:
            own_methods.append(
                "if _coconut.namedtuple_fields_use_overrides: "
                + "(" + ", ".join(getter_names) + ",) = _coconut.data_field_getters(" + str(len(getter_names)) + ")"
            )
        # create class
        #  (the generated code before the class body goes with the data line, rather than whatever line comes before it)
        data_ln = lineno(self.get_data_loc(original, loc, decorators), original)
        out = []
        # paramdefs are type params on >= 3.12 and type var assignments on < 3.12
        if self.target_info >= (3, 12):
            own_typevar_defs = ""
            if paramdefs:
                name += "[" + ", ".join(paramdefs) + "]"
        else:
            own_typevar_defs = "".join(paramdefs)
        if variant_of is None:
            out += [self.class_typevar_defs(self.mark_lines_with_ln(own_typevar_defs, data_ln))]
        else:
            internal_assert(not own_typevar_defs, "union variant with its own type parameters", paramdefs)
        fields_def_ind = len(out)
        out += [
            self.mark_lines_with_ln(fields_def, data_ln),
            decorators,
            "class ",
            name,
            "(",
        ]
        # (the base class of a union's variants comes before their fields, such that the methods of the with: block
        #  of the union, which are in it, replace the ones the fields' tuple class has)
        if variant_of is not None:
            out += [variant_of[0], ", "]
        out += [namedtuple_call]
        if inherit is not None:
            out += [", ", inherit]
        if paramdefs and self.target_info < (3, 12):
            out += [", ", self.get_generic_for_typevars()]
        if not self.target.startswith("3"):
            out.append(", _coconut.object")
        out += [
            "):",
            # (even with decorators, since the line of a decorator that's assigned to a variable
            #  first, as a decorator that isn't just a name or a call is below 3.9, has no line number)
            self.wrap_line_number(data_ln),
            "\n",
            openindent,
        ]

        # add universal statements
        all_extra_stmts = handle_indentation(
            """
__slots__ = ()
{is_data_var} = True
{match_args_code}
            """,
            add_newline=True,
        ).format(
            is_data_var=is_data_var,
            match_args_code=(
                # (type checkers expect __match_args__ to list all the fields, including the starred one, and
                #  the type-checker-only marker tells the code that only type checkers see to not use it)
                "if TYPE_CHECKING:\n" + openindent + starred_data_var + " = True\n" + closeindent
                + "else:\n" + openindent + "__match_args__ = " + tuple_str_of(match_args, add_quotes=True) + "\n" + closeindent
            ) if match_args_differ else (
                "__match_args__ = " + tuple_str_of(match_args, add_quotes=True)
            ),
        )
        has_bases = self.data_has_bases(inherit)
        # (methods that the body defines itself, with a def of either kind or a case def, are skipped, since type checkers
        #  don't allow redefining them, unless the body uses the default one first, as in addpattern def __add__;
        #  for a union variant, so are the ones that its union's with: block defines and its body doesn't
        #  refer to, since they would otherwise hide the shared ones, which the variant inherits)
        for method_name, method_def in [
            # (tuple's would otherwise hide the ones that the data type's other base classes define, since it comes first;
            #  without the type comment, type checkers would give these the types of tuple's)
            (op_name, op_name + " = _coconut.data_" + op_name.strip("_") + self.wrap_comment(" type: _coconut.typing.Any") if has_bases else "def " + op_name + "(self, other): return _coconut.NotImplemented")
            for op_name in data_tuple_ops
        ] + [
            ("__ne__", "__ne__ = _coconut.object.__ne__"),
            # (tuple's __eq__ returns NotImplemented for anything that isn't a tuple, so that the other object's __eq__ gets
            #  to decide, as it does for namedtuples and dataclasses, e.g. for unittest.mock.ANY and pytest.approx)
            ("__eq__", "def __eq__(self, other):\n    return (self.__class__ is other.__class__ or not _coconut.isinstance(other, _coconut.tuple)) and _coconut.tuple.__eq__(self, other)"),
            ("__hash__", "def __hash__(self):\n    return _coconut.tuple.__hash__(self) ^ _coconut.hash(self.__class__)"),
        ]:
            if not self.data_body_overrides(body_code, shared_code, method_name):
                all_extra_stmts += handle_indentation(method_def, add_newline=True)
            elif method_name == "__hash__" and self.shared_stmts_override(body_code, shared_code, "__hash__") and not self.shared_stmts_override(body_code, shared_code, "__eq__"):
                # (a class with an __eq__ but no __hash__ of its own is unhashable, so a variant with an __eq__ (ours or its
                #  body's) needs a __hash__ that gets the one that the with: block defines, as if its body had it)
                all_extra_stmts += "__hash__ = _coconut.union_hash\n"
        # (pickling and copying use the fields rather than __new__, which may not take them, unless the body customizes them)
        if not any(self.data_body_overrides(body_code, shared_code, method_name) for method_name in ("__reduce__", "__reduce_ex__", "__getnewargs__", "__getnewargs_ex__")):
            own_methods.append("__reduce__ = _coconut_data_reduce")
        # (type checkers already see the methods that these replace as having the types that they have)
        if own_methods:
            all_extra_stmts += "if not TYPE_CHECKING:\n" + openindent + "\n".join(own_methods) + "\n" + closeindent
        all_extra_stmts += extra_stmts
        # backport Python 3.14's lazy annotations (as in lazy_annotate_class_body)
        lazy_annotate_call = self.lazy_annotate_class_call(
            self.current_parsing_context("class") if variant_of is None else variant_of[3],
            always=any(field_types),
            closure_names=self.annotation_closure_names(typedef for typedef in field_types if typedef) if self.parsing_context["func"] else (),
            data_fields=field_names if any(field_types) else (),
        )
        if lazy_annotate_call is not None and "complex" not in stmts and "simple" not in stmts:
            all_extra_stmts += "if not TYPE_CHECKING: " + lazy_annotate_call + "\n"
            lazy_annotate_call = None
        # (the generated statements go with the data line, rather than whatever line comes before them)
        all_extra_stmts = self.mark_lines_with_ln(all_extra_stmts, data_ln)

        # manage docstring
        rest = None
        if "simple" in stmts and len(stmts) == 1:
            out += [all_extra_stmts]
            rest = stmts[0]
        elif "docstring" in stmts and len(stmts) == 1:
            # (the generated statements go back to the data line, so the docstring's last line comes after them again)
            out += [stmts[0], all_extra_stmts, self.wrap_line_number(self.last_ln_in(stmts[0], data_ln)), "\n"]
        elif "complex" in stmts and len(stmts) == 2:
            stmts_loc, body = stmts
            out += [all_extra_stmts]
            # the newline before the body is suppressed, so its first line needs its line number
            rest = self.mark_first_line_with_ln("".join(body), lineno(int(stmts_loc), original))
        elif "complex" in stmts and len(stmts) == 3:
            docstring, stmts_loc, body = stmts
            out += [docstring, all_extra_stmts]
            rest = self.mark_first_line_with_ln("".join(body), lineno(int(stmts_loc), original))
        elif "empty" in stmts and len(stmts) == 1:
            out += [all_extra_stmts.rstrip(), stmts[0]]
        else:
            raise CoconutInternalException("invalid inner data tokens", stmts)

        # create full data definition
        if rest is not None and rest != "pass\n":
            out.append(rest)
        # (which line of the data type is the last one with code on it, and which one is its last one)
        data_code = "".join(out)
        last_code_ln = self.last_ln_in(data_code, data_ln, code_lines_only=True)
        last_ln = self.last_ln_in(data_code, data_ln)
        if rest is not None:
            separated_vars = self.separate_data_body_vars(loc, field_names, rest)
            if separated_vars is not None:
                outer_defs, new_rest = separated_vars
                # (as for where statements, the next statement has to start on its own line)
                out[-1] = self.wrap_passthrough(new_rest[:-1] if new_rest.endswith("\n") else new_rest, early=True) + "\n"
                out[fields_def_ind] = self.mark_lines_with_ln(fields_def + "".join(
                    outer_def for outer_def in literal_lines(outer_defs, True) if outer_def not in fields_def
                ), data_ln)
        if lazy_annotate_call is not None:
            # (which goes with the last line of code in the data type, then goes back to its last line, as for classes)
            out += [
                "if not TYPE_CHECKING: ", lazy_annotate_call, self.wrap_line_number(last_code_ln), "\n",
                self.wrap_line_number(last_ln), "\n",
            ]
        out.append(closeindent)

        # add override detection
        #  (which goes with the last line of code in the data type, rather than getting the next line's number and comments,
        #  then goes back to the data type's last line, as for classes)
        if self.target_info < (3, 6):
            out += [
                "_coconut_call_set_names(", name, ")", self.wrap_line_number(last_code_ln), "\n",
                self.wrap_line_number(last_ln), "\n",
            ]

        return "".join(out)

    def anon_namedtuple_handle(self, original, loc, tokens):
        """Handle anonymous named tuples."""
        names = []
        types = {}
        items = []
        for i, tok in enumerate(tokens):
            if len(tok) == 2:
                name, item = tok
            elif len(tok) == 3:
                name, typedef, item = tok
                types[i] = typedef
            else:
                raise CoconutInternalException("invalid anonymous named item", tok)
            if item == "=":
                item = name
            elif name == "...":
                shorthand_loc, shorthand_endpoint = self.find_span(original, loc, r"\.\.\.\s*=\s*" + re.escape(item) + r"(?!\w)")
                self.strict_err_or_warn(
                    "'...={item}' shorthand is deprecated, use '{item}=' shorthand instead".format(item=item),
                    original,
                    shorthand_loc,
                    noqa_able=True,
                    suggestion=("...=" + item, item + "=") if re.match(r"[^\W\d]\w*\Z", item, re.U) else None,
                    endpoint=shorthand_endpoint,
                )
                if item.startswith(lazy_get_func + "(") and item.endswith(")"):
                    name = item[len(lazy_get_func) + 1:-1]
                else:
                    name = item
            names.append(name)
            items.append(item)

        out = self.make_namedtuple_call(None, names, types, of_args=items)

        # type checkers see an instance of a generic NamedTuple class with these fields (defined at the top of the file;
        #  see anon_namedtuple_types_code), whose type parameters the stub for _coconut_mk_anon_namedtuple gets from
        #  of_args, such that the fields have the types of their values (that class needs class variable annotations)
        if self.target_info >= (3, 6) and all(identifier_regex.match(name) and not name.startswith("_") for name in names):
            internal_assert(out.endswith(")"), "invalid anonymous namedtuple call", out)
            out = out[:-1] + ", _coconut_type=(" + anon_namedtuple_type_name(names) + " if TYPE_CHECKING else None))"
        return out

    def anon_namedtuple_types_code(self, code):
        """Get the definitions of the classes that type checkers see the anonymous namedtuples in code as."""
        if self.target_info < (3, 6):
            return ""
        all_fields = []
        seen = set()
        for match in anon_namedtuple_type_regex.finditer(code):
            encoded_fields = match.group(1)
            if encoded_fields not in seen:
                seen.add(encoded_fields)
                fields = anon_namedtuple_fields_of(encoded_fields)
                if fields is not None:
                    all_fields.append(fields)
        if not all_fields:
            return ""
        # (namedtuples are immutable, so their type parameters can be covariant)
        typevars = [anon_namedtuple_typevar_prefix + str(i) for i in range(max(len(fields) for fields in all_fields))]
        lines = ["if TYPE_CHECKING:"]
        for typevar in typevars:
            lines.append('    {typevar} = _coconut.typing.TypeVar("{typevar}", covariant=True)'.format(typevar=typevar))
        for fields in all_fields:
            lines.append("    class {name}(_coconut.typing.NamedTuple, _coconut.typing.Generic[{typevars}]):".format(
                name=anon_namedtuple_type_name(fields),
                typevars=", ".join(typevars[:len(fields)]),
            ))
            for field, typevar in zip(fields, typevars):
                lines.append("        {field}: {typevar}{type_ignore}".format(
                    field=field,
                    typevar=typevar,
                    # (fields can have the names of tuple's methods, which type checkers say they can't override)
                    type_ignore="  # type: ignore" if field in ("count", "index") else "",
                ))
        return "\n".join(lines) + "\n"

    def method_tre_stores_code(self, code):
        """Get the declarations, for type checkers, of the globals that the tail-recursive methods in code store themselves
        in (see proc_funcdef): the global statements that make them globals are in class bodies, where MyPy doesn't see
        them, so it would otherwise report the methods' references to them as undefined (and then see the first parameter
        of a pattern-matching method as an instance of its class, rather than as Any, as it's annotated)."""
        names = []
        for name in self.method_tre_store_regex.findall(code):
            if name not in names:
                names.append(name)
        if not names:
            return ""
        return "if TYPE_CHECKING:\n" + "".join(
            "    " + name + " = None  # type: _coconut.typing.Any\n"
            for name in names
        )

    def ensure_module_or_create_fake(self, mod_name, type_ignore=True):
        """Create a fake module if it does not already exist."""
        return handle_indentation("""
try:
    {mod_name}{type_ignore}
except:
    {mod_name} = _coconut.types.ModuleType(_coconut_py_str("{mod_name}"))
else:
    if not _coconut.isinstance({mod_name}, _coconut.types.ModuleType):{type_ignore}
        {mod_name} = _coconut.types.ModuleType(_coconut_py_str("{mod_name}"))
        """).format(
            mod_name=mod_name,
            type_ignore=" " + self.type_ignore_comment() if type_ignore else "",
        )

    def make_import_stmt(self, imp_from, imp, imp_as, raw=False, lazy=False):
        """Generate an import statement."""
        if not raw and imp != "*":
            module_path = (imp if imp_from is None else imp_from).split(".", 1)
            existing_imp = import_existing.get(module_path[0])
            if existing_imp is not None:
                # (the header defines TYPE_CHECKING, and pyright only recognizes the bare name, not _coconut.typing.TYPE_CHECKING)
                return handle_indentation(
                    """
if TYPE_CHECKING:
    {raw_import}
else:
    try:
        {imp_name} = {imp_lookup}
    except _coconut.AttributeError as _coconut_imp_err:
        raise _coconut.ImportError(_coconut.str(_coconut_imp_err))
                    """,
                ).format(
                    raw_import=self.make_import_stmt(imp_from, imp, imp_as, raw=True),
                    imp_name=imp_as if imp_as is not None else imp,
                    imp_lookup=".".join([existing_imp] + module_path[1:] + ([imp] if imp_from is not None else [])),
                )
        if lazy == "emulated":
            out_lines = [
                "if TYPE_CHECKING:",
                openindent + self.make_import_stmt(imp_from, imp, imp_as, raw=True),
                closeindent + "else:",
                openindent,
            ]
            if imp_from is None and imp_as is None and "." in imp:
                # (like Python, 'import a.b' binds a, here to a lazy module a that imports a.b when it's loaded, rather
                #  than setting a.b on whatever a already is, which could be the real module a)
                top_name = imp.split(".", 1)[0]
                out_lines.append(handle_indentation(
                    """
try:
    _coconut_lazy_parent = {top_name}
except _coconut.NameError:
    _coconut_lazy_parent = None
{top_name} = _coconut_lazy_module("{top_name}", submodule="{imp}", parent=_coconut_lazy_parent)
del _coconut_lazy_parent
                    """,
                ).format(top_name=top_name, imp=imp))
            else:
                bind_to = imp_as if imp_as is not None else imp
                module = imp_from if imp_from is not None else imp
                out_lines.append('{bind_to} = _coconut_lazy_module("{module}"{attr_param}{globals_param})'.format(
                    bind_to=bind_to,
                    module=module,
                    attr_param=', attr="' + imp + '"' if imp_from is not None else "",
                    # (relative imports are resolved against the importing module's package)
                    globals_param=", importer_globals=_coconut.globals()" if module.startswith(".") else "",
                ))
            out_lines.append(closeindent)
            return "\n".join(out_lines)
        else:
            internal_assert(not lazy or lazy == "native", "invalid lazy import type", lazy)
            return (
                ("lazy " if lazy else "")
                + ("from " + imp_from + " " if imp_from is not None else "")
                + "import " + imp
                + (" as " + imp_as if imp_as is not None else "")
            )

    def single_import(self, loc, path, imp_as, type_ignore=False, lazy=False, explicit_as=False):
        """Generate import statements from a fully qualified import and the name to bind it to.

        explicit_as is for imports like 'import a as a' and 'from a import b as b', whose 'as' clauses
        type checkers take to mark explicit re-exports (PEP 484), so they have to be kept."""
        out = []

        parts = path.split("./")  # denotes from ... import ...
        if len(parts) == 1:
            imp_from, imp = None, parts[0]
        else:
            imp_from, imp = parts

        if imp == imp_as:
            if not explicit_as:
                imp_as = None
        elif imp.endswith("." + imp_as):
            if imp_from is None:
                imp_from = ""
            imp_from += imp.rsplit("." + imp_as, 1)[0]
            imp, imp_as = imp_as, None

        if imp_as is not None and "." in imp_as:
            import_as_var = self.get_temp_var("import", loc)
            out.append(self.make_import_stmt(imp_from, imp, import_as_var, lazy=lazy))
            fake_mods = imp_as.split(".")
            for i in range(1, len(fake_mods)):
                mod_name = ".".join(fake_mods[:i])
                out.append(self.ensure_module_or_create_fake(mod_name))
            out.append(".".join(fake_mods) + " = " + import_as_var)
        else:
            out.append(self.make_import_stmt(imp_from, imp, imp_as, lazy=lazy))

        if type_ignore:
            for i, line in enumerate(out):
                out[i] = line + self.type_ignore_comment()

        return out

    def universal_import(self, loc, imports, imp_from=None, lazy=False):
        """Generate code for a universal import of imports from imp_from.
        imports = [[imp1], [imp2, as], ...]"""
        importmap = []  # [((imp | old_imp, imp, version_check), imp_as, type_ignore, explicit_as), ...]
        for imps in imports:
            if len(imps) == 1:
                imp, imp_as = imps[0], imps[0]
                explicit_as = False
            else:
                imp, imp_as = imps
                explicit_as = imp == imp_as and "." not in imp_as
            if imp_from is not None:
                imp = imp_from + "./" + imp  # marker for from ... import ...

            old_imp = None
            type_ignore = False
            path = imp.split(".")
            for i in reversed(range(1, len(path) + 1)):
                base, exts = ".".join(path[:i]), path[i:]
                clean_base = base.replace("/", "")
                if clean_base in new_to_old_stdlib:
                    old_imp, version_check = new_to_old_stdlib[clean_base]
                    if old_imp.endswith("#"):
                        type_ignore = True
                        old_imp = old_imp[:-1]
                    if exts:
                        old_imp += "."
                        if "/" in base and "/" not in old_imp:
                            old_imp += "/"  # marker for from ... import ...
                        old_imp += ".".join(exts)
                    break

            if old_imp is None:
                paths = (imp,)
            elif not self.target:  # universal compatibility
                paths = (old_imp, imp, version_check)
            elif get_target_info_smart(self.target, mode="lowest") >= version_check:  # if lowest is above, we can safely use new
                paths = (imp,)
            elif self.target.startswith("2"):  # "2" and "27" can safely use old
                paths = (old_imp,)
            elif self.target_info < version_check:  # "3" should be compatible with all 3+
                paths = (old_imp, imp, version_check)
            else:  # "35" and above can safely use new
                paths = (imp,)
            importmap.append((paths, imp_as, type_ignore, explicit_as))

        stmts = []
        for paths, imp_as, type_ignore, explicit_as in importmap:
            if len(paths) == 1:
                more_stmts = self.single_import(loc, paths[0], imp_as, lazy=lazy, explicit_as=explicit_as)
                stmts.extend(more_stmts)
            else:
                old_imp, new_imp, version_check = paths
                # TODO: we have to do this craziness to get mypy to statically handle the version check
                stmts.append(
                    handle_indentation("""
if TYPE_CHECKING or _coconut_sys.version_info >= {version_check}:
    {new_imp} {type_ignore}
else:
    {old_imp}
                """).format(
                        version_check=version_check,
                        new_imp="\n".join(self.single_import(loc, new_imp, imp_as, lazy=lazy, explicit_as=explicit_as)),
                        # should only type: ignore the old import
                        old_imp="\n".join(self.single_import(loc, old_imp, imp_as, type_ignore=type_ignore, lazy=lazy, explicit_as=explicit_as)),
                        type_ignore=self.type_ignore_comment(),
                    ),
                )
        return "\n".join(stmts)

    def stmt_at_top_level(self, original, loc):
        """Determine whether the statement starting at loc is unindented."""
        line_start = original.rfind("\n", 0, loc) + 1
        return not original[line_start:loc].replace(closeindent, "")

    def import_handle(self, original, loc, tokens):
        """Universalizes imports."""
        if len(tokens) == 2:
            imp_from = None
            lazy, imports = tokens
        elif len(tokens) == 3:
            lazy, imp_from, imports = tokens
        else:
            raise CoconutInternalException("invalid import tokens", tokens)

        internal_assert(lazy in ("lazy", ""), original, loc, "invalid import type token", lazy)
        if not lazy:
            lazy = None
        # native lazy imports are only allowed at the top level (not inside
        #  functions, classes, or try/except blocks), so we only use them for
        #  unindented statements and otherwise emulate them
        elif self.target_info >= (3, 15) and self.stmt_at_top_level(original, loc):
            lazy = "native"
        else:
            lazy = "emulated"

        if imp_from == "__future__":
            if lazy:
                raise self.make_err(CoconutSyntaxError, "cannot lazy import from __future__", original, loc)
            # from __future__ import annotations turns annotations into strings (rather than lazily evaluating them),
            #  which the header only does itself when it's backporting lazy annotations (on 3.7 through 3.13)
            if "annotations" in get_imported_names(imports)[0]:
                self.explicit_future_annotations = True
                if (self.no_wrap or self.target_info >= (3, 14)) and self.target_info >= (3, 7):
                    self.future_annotations = True
            else:
                self.strict_err_or_warn("unnecessary from __future__ import (Coconut does these automatically)", original, loc, noqa_able=True)
            return ""

        imports = list(imports)
        imported_names, star_import = get_imported_names(imports)
        self.star_import = self.star_import or star_import
        if star_import:
            if imp_from in star_importable_modules:
                self.known_star_imports.add(imp_from)
            else:
                self.shadowing_star_import_locs.add(loc)
            if lazy:
                raise self.make_err(CoconutSyntaxError, "cannot lazy import *", original, loc)
            if not self.has_noqa_comment(original, loc):
                self.strict_warn("found * import; these disable Coconut's undefined name detection (add '# NOQA' to suppress)", original, loc)
        if imp_from == "*" or (imp_from is None and star_import):
            if not (len(imports) == 1 and imports[0] == "*"):
                raise self.make_err(CoconutSyntaxError, "only [from *] import * allowed, not from * import name", original, loc)
            self.syntax_warning("[from *] import * is a Coconut Easter egg and should not be used in production code", original, loc)
            return special_starred_import_handle(imp_all=bool(imp_from))
        reexported_names = set(imp[0] for imp in imports if len(imp) == 2 and imp[0] == imp[1] and "." not in imp[1])
        # (as with pyflakes, imports in a class body make class attributes, which aren't unused even if the class never refers to them)
        in_class_body = self.current_parsing_context("class") is not None and not self.in_method
        # TYPE_CHECKING is already defined, and importing it would make it a variable of the scope that the import is in,
        #  where compiled code from before the import already uses it (which is only fine in a class body)
        if imp_from in ("typing", "typing_extensions") and not in_class_body:
            imports = [imp for imp in imports if not imp[0] == imp[-1] == "TYPE_CHECKING"]
        new_names = get_imported_names(imports)[0]
        for imp_name in imported_names:
            self.name_info[imp_name]["imported"].add(loc)
            if in_class_body or imp_name in reexported_names:
                self.name_info[imp_name]["reexported"].add(loc)
            # references to emulated lazy from-imports are resolved at the reference
            #  site (see name_handle), matching native lazy import reification
            if lazy == "emulated" and imp_from is not None and imp_name in new_names:
                self.lazy_from_import_locs.setdefault(imp_name, loc)
        # ('import a.b' makes 'a' refer to 'a', 'import a.b as c' makes 'c' refer to 'a.b', and 'from a import b as c'
        #  makes 'c' refer to 'a.b')
        for imp in imports:
            if imp[-1] == "*":
                continue
            if imp_from is None:
                target = imp[0] if len(imp) == 2 else imp[0].split(".", 1)[0]
            else:
                target = imp_from + "." + imp[0]
            imp_name = imp[-1].split(".", 1)[0]
            self.import_targets[imp_name].add(target)
            if target != imp_name:
                self.name_info[imp_name]["imported_not_as_module"].add(loc)
        # (for is_imported_module, what 'import a.b' and 'import a.b as c' make refer to modules: 'a' and 'a.b', and 'c')
        scope = self.current_parsing_context("scope")
        if imp_from is None and scope is not None:
            module_paths = scope.setdefault("module_paths", set())
            for imp in imports:
                if len(imp) == 2:
                    module_paths.add(imp[1])
                else:
                    path_parts = imp[0].split(".")
                    for i in range(1, len(path_parts) + 1):
                        module_paths.add(".".join(path_parts[:i]))
        if not imports:
            return "pass"
        import_code = self.universal_import(loc, imports, imp_from=imp_from, lazy=lazy)
        submodules_code = self.renamed_submodules_code(loc, imports) if imp_from is None else None
        if submodules_code is not None:
            import_code = self.mark_lines_with_ln(import_code + "\n" + submodules_code, lineno(loc, original))
        return import_code

    def renamed_submodules_code(self, loc, imports):
        """Get what to add after the given imports if they're in the block of a where statement or in a case of a case def and
        import any submodules, for type checkers to know that the modules those are in have them, or None if there's nothing
        to add.

        There, 'import a.b' compiles to 'import a.b as x, a as y' (see scoping.Renamer; in a case, only if another case uses
        some other a, which isn't known yet), after which Pyright doesn't know that y has a b. It does if y is instead the a
        that an 'import a.b' in a class binds."""
        where_context = self.current_parsing_context("where")
        scope = self.current_parsing_context("scope")
        # (what the name of a module refers to has all the submodules that the block or case has imported so far)
        if where_context is not None and where_context["assigns"] is not None and where_context["scope"] is scope:
            submodules_by_loc = where_context["submodules"]
        elif "case_submodules" in scope:
            submodules_by_loc = scope["case_submodules"]
        else:
            return None
        submodules_by_loc[loc] = [imp[0] for imp in imports if len(imp) == 1 and "." in imp[0]]
        top_names = dictset(imp[0].split(".", 1)[0] for imp in imports if len(imp) == 1)
        submodules = dictset(
            submodule for submodule_loc in sorted(submodules_by_loc) if submodule_loc <= loc
            for submodule in submodules_by_loc[submodule_loc] if submodule.split(".", 1)[0] in top_names
        )
        if not submodules:
            return None
        class_name = self.get_temp_var("submodules", loc)
        # (whatever's wrong with importing them is already reported for the import itself)
        ignore = " " + self.wrap_comment(" pyright: ignore")
        return handle_indentation(
            """
if TYPE_CHECKING:
    class {class_name}:
        {imports}
    {assigns}
            """,
        ).format(
            class_name=class_name,
            imports="\n".join(self.make_import_stmt(None, submodule, None, raw=True) + ignore for submodule in submodules),
            assigns="\n".join(
                top_name + " = " + class_name + "." + top_name for top_name in top_names
                if any(submodule.startswith(top_name + ".") for submodule in submodules)
            ),
        )

    def complex_raise_stmt_handle(self, loc, tokens):
        """Process Python 3 raise from statement."""
        raise_expr, from_expr = tokens
        if self.target.startswith("3"):
            return "raise " + raise_expr + " from " + from_expr
        else:
            return handle_indentation(
                '''
{raise_from_var} = {raise_expr}
{raise_from_var}.__cause__ = {from_expr}
raise {raise_from_var}
                ''',
            ).format(
                raise_from_var=self.get_temp_var("raise_from", loc),
                raise_expr=raise_expr,
                from_expr=from_expr,
            )

    def check_nested_async_comp(self, original, loc, elem, comp):
        """Check for asynchronous comprehensions nested inside non-asynchronous comprehensions (Python 3.11).
        Returns an error to return if there is one, otherwise None."""
        if self.target_info < (3, 11) and has_nested_async_comp(self.with_f_str_exprs(elem), self.with_f_str_exprs(comp)):
            return self.raise_or_wrap_error(
                CoconutTargetError,
                "found Python 3.11 asynchronous comprehension nested inside a non-asynchronous comprehension",
                original,
                loc,
                target="311",
            )
        return None

    # (next only gets the first item of the generator expression, so nothing changes the variables after that)
    next_call_before_regex = lazy_compile_regex(r"(?<![\w.])next\s*\(\s*(?:\(\s*)?\Z")

    # what gets the names that a pattern of a comprehension binds (see match_comp_for_handle)
    match_comp_call_regex = lazy_compile_regex(r"in \((_coconut_match_comp_\d+)\(")

    # what comes before the def of a function that proc_funcdef hasn't processed yet, other than async
    raw_funcdef_prefix_regex = lazy_compile_regex(r"\b(?:(?:copyclosure|recursive|addpattern)\s+|(?:matchsig|matchself|case)\s+\d+" + unwrapper + r")+(?=(?:async\s+)?def\b)")

    def show_names_used_in_code_added_before(self, code, names, inside=()):
        """Replace the functions in the given compiled code whose definitions get added before it (those of statement lambdas
        and of the patterns of matches; see uses_code_added_before) with tuples of the given names that they use from
        outside of them, for inspecting what the code uses. Leaves out the functions in inside."""
        def names_used(match):
            used_names = self.names_used_in_code_added_before(match.group(), names, inside)
            return match.group() if used_names is None else "(" + "".join(name + ", " for name in used_names) + ")"
        return self.word_regex.sub(names_used, code)

    def names_used_in_code_added_before(self, func_name, names, inside=()):
        """Get which of the given names the function with the given name uses from outside of it, in order, or None if it isn't
        one whose definition gets added before the code that it's used in (see show_names_used_in_code_added_before)."""
        func_name = self.lambda_builder_names.get(func_name, func_name)
        if func_name in inside or func_name not in self.add_code_before:
            return None
        func_code = self.match_func_code.get(func_name, self.add_code_before[func_name])
        func_code = self.raw_funcdef_prefix_regex.sub("", self.with_raw_funcdefs(func_code))
        finder = Renamer(self, names)
        finder.go_through(self.show_names_used_in_code_added_before(func_code, names, inside + (func_name,)), Scope("root"))
        return sorted(set(use.name for use in finder.uses if finder.is_root_var(use)))

    def finish_comp(self, loc, elems, comp):
        """Do what can only be done once all of the comprehension with the given (compiled) elements and clauses has been
        handled, returning (the elements, the clauses)."""
        own_clauses = find_comp_clauses(comp)[0] if self.match_comp_funcs else ()
        # (any other comprehensions inside of this one have already done this for their own patterns)
        match_calls = [self.match_comp_call_regex.match(comp, clause_loc) for _, _, clause_loc in own_clauses]
        hides_outer_names = False
        for func_name in [match_call.group(1) for match_call in match_calls if match_call]:
            get_func_code, define_func, bound_names, unsure_names, item_clause = self.match_comp_funcs[func_name]

            # a pattern can bind different names depending on what it matches, and it's only an error for a name that it
            #  didn't bind to be used, so the function that matches it shouldn't try to return those that nothing uses
            if unsure_names:
                before_target, after_target = comp.split(" for " + tuple_str_of(bound_names) + " in (" + func_name + "(", 1)
                # (the first iterable is evaluated outside of the comprehension, where the names are different variables)
                _, other_clauses = split_comp_targets(before_target + " in ((" + after_target)
                used_names = self.names_used_by(elems + other_clauses[1:])
                left_names = [name for name in bound_names if name not in unsure_names or name in used_names]
                if len(left_names) < len(bound_names):
                    target = returned = tuple_str_of(left_names)
                    if not left_names:
                        target, returned = self.get_temp_var("match_comp_dummy", (func_name, loc)), "None"
                    define_func(get_func_code(returned))
                    comp = before_target + " for " + target + " in (" + func_name + "(" + after_target

            comp, outer_names = self.close_over_comp_names(loc, func_name, define_func, item_clause, comp)
            hides_outer_names = hides_outer_names or bool(outer_names)

        elems, comp = self.capture_in_lazy_lists(elems, comp)
        if hides_outer_names and len(elems) == 1 and not self.target.startswith("3"):
            # (Python 2 gives the variables of a list comprehension to the scope that it's in, where they'd overwrite the ones
            #  that its pattern uses; dictionary comprehensions are always compiled to generator expressions there)
            elem_var = self.get_temp_var("match_comp_elem", loc)
            elems, comp = [elem_var], "for " + elem_var + " in (" + elems[0] + " " + comp + ")"
        return elems, comp

    def close_over_comp_names(self, loc, func_name, define_func, item_clause, comp):
        """Have the function with the given name, which matches a pattern of the comprehension with the given (compiled)
        clauses (see match_comp_for_handle), get all the variables that it uses of that comprehension and of the lambdas and
        comprehensions around it, returning (the new clauses, the variables of the comprehension that it uses something outside
        of the comprehension with the same name as)."""
        before_clause, after_clause = comp.split(item_clause, 1)
        used_names = self.names_used_in_code_added_before(func_name, set(comp_target_names(comp)))
        earlier_names = set(comp_target_names(before_clause)).intersection(used_names)
        # (what the pattern uses can't be a variable that only it or a later clause binds)
        outer_names = [name for name in used_names if name not in earlier_names]

        if earlier_names:
            # (the pattern can bind the same names itself, so it has to get what they were before its clause starts)
            func_var = self.get_temp_var("match_comp_func", (func_name, loc))
            comp = (
                before_clause + "for " + func_var + " in (" + func_name + ",) " + item_clause
                + after_clause.replace(" in (" + func_name + "(", " in (" + func_var + "(", 1)
            )

        outer_args = []
        if outer_names:
            # only the first iterable is evaluated outside of the comprehension, so that's where what the names are there has to
            #  come from (the else is never needed, but, without a use of the names outside of the lambda, Python 3.12+ loses
            #  what they are if they're variables of a function around the one that the comprehension is in)
            names_var = self.get_temp_var("match_comp_outer", (func_name, loc))
            iter_var = self.get_temp_var("match_comp_iter", (func_name, loc))
            names_tuple = tuple_str_of(outer_names)
            outer_args = ["*" + names_var + "()"]
            iter_start, iter_end = find_first_comp_iterable(find_comp_clauses(comp)[0], comp)
            comp = "for {names_var}, {iter_var} in (((lambda: {names}) if True else {names}, {iterable}),) {target} {iter_var}{rest}".format(
                names_var=names_var,
                iter_var=iter_var,
                names=names_tuple,
                iterable=comp[iter_start:iter_end].strip(),
                target=comp[:iter_start],
                rest=" " + comp[iter_end:] if comp[iter_end:] else "",
            )

        def close_over_names(enclosing_names):
            """Have the function get the variables that it uses out of those of the comprehension and the given names."""
            names = [
                name for name in self.names_used_in_code_added_before(func_name, enclosing_names.union(used_names))
                if name not in outer_names
            ]
            define_func(self.match_func_code[func_name], names + outer_names, names + outer_args)

        if used_names:
            close_over_names(set())
        self.when_expr_setnames_known(func_name, self.enclosing_expr_setnames()[1:], close_over_names)
        return comp, outer_names

    def capture_in_lazy_lists(self, elems, comp):
        """Make the lazy lists in the comprehension with the given (compiled) elements and clauses capture its variables (see
        LazyListCapturer), returning (the elements, the clauses)."""
        if "_coconut_reiterable" not in self.with_f_str_exprs(" ".join(elems) + " " + comp):
            return elems, comp
        return LazyListCapturer(self).capture(elems, comp)

    def check_stored_lambdas(self, original, loc, elems, comp):
        """Check for lambdas that the comprehension at loc, with the given (compiled) elements and clauses, stores which use a
        variable that it binds, since they all only look it up once they're called.
        Returns an error to return if there is one, otherwise None."""
        late_names = set()
        for elem in elems:
            if "lambda" not in elem:
                continue
            full_elem, hidden = self.unhide_code(elem)
            # (code that is passed through can have anything in it, including strings that haven't been replaced)
            if any(kind != "f-string" for _, _, kind in hidden):
                full_elem = elem
            full_elem = self.show_names_used_in_code_added_before(full_elem, set(comp_target_names(comp)))
            for lambda_code, inner_bound_names in stored_lambdas(full_elem):
                late_names |= (
                    free_names_in_expr(lambda_code, only_when_called=True)
                    - inner_bound_names
                    - set(assignment_expr_target_regex.findall(lambda_code))
                )
        # (the names in for clauses that aren't bound by them are the ones in targets like the one of 'for xs[i] in ...')
        late_names &= self.current_parsing_context("expr_setnames")["new_names"]
        used_names = []
        for name in comp_target_names(comp) if late_names else ():
            if name in late_names and name not in used_names:
                used_names.append(name)
        if not used_names or self.next_call_before_regex.search(original[:loc]):
            return None
        plural = len(used_names) > 1
        return self.strict_err_or_warn(
            "every lambda that this comprehension makes will use the latest {values} of {names} when it's called, not the {ones} that it was made with"
            " (use a statement lambda, as in 'def (...) => ...', which captures {them}, or partial application, as in 'f$({args})')".format(
                values="values" if plural else "value",
                names=join_words(["'" + name + "'" for name in used_names], "and"),
                ones="ones" if plural else "one",
                them="their values" if plural else "its value",
                args=", ".join(used_names),
            ),
            original,
            loc,
            noqa_able=True,
            raise_err_func=self.deferred_error,
        )

    def normal_comp_expr_handle(self, original, loc, tokens):
        """Process standard list/set/generator comprehensions."""
        elem, comp = tokens
        err = self.check_nested_async_comp(original, loc, elem, comp)
        if err is None:
            err = self.check_stored_lambdas(original, loc, [elem], comp)
        if err is not None:
            return err
        (elem,), comp = self.finish_comp(loc, [elem], comp)
        return elem + " " + comp

    def normal_dict_comp_handle(self, original, loc, tokens):
        """Process standard dictionary comprehension."""
        key, val, comp = tokens
        err = self.check_nested_async_comp(original, loc, key + ": " + val, comp)
        if err is None:
            err = self.check_stored_lambdas(original, loc, [key, val], comp)
        if err is not None:
            return err
        (key, val), comp = self.finish_comp(loc, [key, val], comp)
        # on < 3.9 have to use _coconut.dict since it's different than py_dict (through _coconut_mk_dict, which it is
        #  at runtime, and the _coconut.iter, which doesn't do anything to a generator, since otherwise Pyright
        #  would give the values of {k: 0 for k in ks} the type Literal[0], rather than int)
        if self.target_info >= (3, 9):
            return "{" + key + ": " + val + " " + comp + "}"
        elif async_or_await_regex.search(self.with_f_str_exprs(key + " " + val + " " + comp)):
            # an asynchronous comprehension written as a generator expression would be an asynchronous
            #  generator, which dict can't iterate over, so we have to convert a real dict comprehension
            return "_coconut_mk_dict({" + key + ": " + val + " " + comp + "})"
        else:
            return "_coconut_mk_dict(_coconut.iter(((" + key + "), (" + val + ")) " + comp + "))"

    def unpack_comp_expr_handle(self, original, loc, tokens):
        """Process PEP 798 iterable unpacking in list/set/generator comprehensions."""
        item, comp = tokens
        err = self.check_stored_lambdas(original, loc, [item], comp)
        if err is not None:
            return err
        (item,), comp = self.finish_comp(loc, [item], comp)
        if self.target_info >= (3, 15):
            return "*" + item + " " + comp
        # [*e for x in xs] is equivalent to [y for x in xs for y in e]
        unpack_var = self.get_temp_var("unpack_item", loc)
        return unpack_var + " " + comp + " for " + unpack_var + " in " + item

    def unpack_dict_comp_handle(self, original, loc, tokens):
        """Process PEP 798 dict unpacking in dict comprehensions."""
        item, comp = tokens
        err = self.check_stored_lambdas(original, loc, [item], comp)
        if err is not None:
            return err
        (item,), comp = self.finish_comp(loc, [item], comp)
        if self.target_info >= (3, 15):
            return "{**" + item + " " + comp + "}"
        # {**e for x in xs} is equivalent to {k: m[k] for x in xs for m in (e,) for k in m.keys()}
        map_var = self.get_temp_var("unpack_mapping", loc)
        key_var = self.get_temp_var("unpack_key", loc)
        unpack_comp = comp + " for " + map_var + " in (" + item + ",) for " + key_var + " in " + map_var + ".keys()"
        return self.normal_dict_comp_handle(original, loc, [key_var, map_var + "[" + key_var + "]", unpack_comp])

    def pattern_error(self, original, loc, value_var, check_var, match_error_class='_coconut_MatchError', ln_marker=""):
        """Construct a pattern-matching error message (raised unconditionally if check_var is None)."""
        base_line = clean(self.reformat(getline(loc, original), ignore_errors=True, for_display=True)).strip()
        line_wrap = self.wrap_str_of(base_line)
        raise_stmt = "raise {match_error_class}({line_wrap}, {value_var}){ln_marker}\n".format(
            value_var=value_var,
            match_error_class=match_error_class,
            line_wrap=line_wrap,
            ln_marker=ln_marker,
        )
        if check_var is None:
            return raise_stmt
        return "if " + check_var + " is False:" + ln_marker + "\n" + openindent + raise_stmt + closeindent

    def full_match_handle(self, original, loc, tokens):
        """Process match blocks (or destructuring statements, whose stmts are None)."""
        else_suite = None
        if tokens[-1] is not None and "else" in tokens[-1]:
            else_suite, = tokens[-1]
            tokens = tokens[:-1]
        if len(tokens) == 4:
            matches, match_type, item, stmts = tokens
            cond = None
        elif len(tokens) == 5:
            matches, match_type, item, cond, stmts = tokens
        else:
            raise CoconutInternalException("invalid match statement tokens", tokens)

        if match_type == "in":
            invert = False
        elif match_type == "not in":
            invert = True
        else:
            raise CoconutInternalException("invalid match type", match_type)

        match_to_var = self.get_temp_var("match_to", loc)
        match_check_var = self.get_temp_var("match_check", loc)

        matching = self.get_matcher(original, loc, match_check_var)
        matching.match(matches, match_to_var)
        if cond:
            matching.add_guard(cond)

        if stmts is None:
            matched, unmatched = None, "raise"
        elif invert:
            matched, unmatched = else_suite, stmts
        else:
            matched, unmatched = stmts, else_suite
        narrowing = self.get_match_narrowing(item, [(matches, cond, matched)], unmatched)
        matching.subject_check = narrowing.matched[0]
        matching.hides_guards = narrowing.hides_guards[0]
        out = handle_indentation(
            '''
{match_to_var} = {item}
{match}
            ''',
        ).format(
            match_to_var=match_to_var,
            item=assignable_namedexpr(item),
            match=matching.build(stmts, invert=invert, else_suite=else_suite, unmatched_check=narrowing.unmatched),
        )
        if stmts is None:
            out += self.pattern_error(original, loc, match_to_var, match_check_var)
            if matching.subject_check is not None:
                out += type_checking_block(narrowing_lines(matching.subject_check), kwd="elif")
        return out

    def destructuring_stmt_handle(self, original, loc, tokens):
        """Process match assign blocks."""
        matches, item = tokens
        self.check_destructuring_function_name(original, loc)
        return self.full_match_handle(original, loc, [matches, "in", item, None])

    # what can come before a pattern that's in another one, other than a bracket
    before_inner_match_regex = lazy_compile_regex(r".*(?:->|,|(?<!:):(?!:)|(?<![=<>!])=(?!=))", re.S)
    or_kwd_regex = lazy_compile_regex(r"\bor\b")
    # what else can bind the names of a function's variables or look at which of them there are
    unsure_name_blockers = frozenset(("nonlocal", "locals", "vars", "dir", "globals", "exec", "eval"))

    def fix_or_pattern_as(self, original, loc, as_names):
        """Get (the start, the end, what to replace it with) for the or pattern after loc that ends by binding the given names with
        as, which only binds them in its last alternative, such that all of them do, or None if there isn't one, as when there
        are already parentheses around that alternative."""
        as_match = re.compile(r"\s+".join(r"\bas\s+\\?" + re.escape(name) for name in as_names) + r"\b", re.U).search(original, loc)
        if as_match is None:
            return None
        # what comes before the as, with dots for any brackets in it, back to the bracket that all of it is in
        before_as = ""
        depth = 0
        start = as_match.start()
        while start > loc and (depth or original[start - 1] not in "([{"):
            start -= 1
            c = original[start]
            depth += (c in ")]}") - (c in "([{")
            before_as = ("." if depth or c in "([{" else c) + before_as
        before_match = self.before_inner_match_regex.match(before_as)
        if before_match:
            start += before_match.end()
            before_as = before_as[before_match.end():]
        if not self.or_kwd_regex.search(before_as):
            return None
        start += len(before_as) - len(before_as.lstrip())
        return start, as_match.end(), "(" + original[start:as_match.start()].rstrip() + ") " + as_match.group()

    def unsure_name_checks(self, original, loc, matcher):
        """Get everything that check_unsure_names has to know about the given matcher, which matched the parameters of a
        pattern-matching function, which come after loc."""
        as_checks = OrderedDict()
        other_names = []
        for name, or_matches in matcher.get_unsure_names().items():
            last_match = or_matches[0][-1]
            if "and" in last_match:
                last_match = last_match[-1]
            fix = None
            if (
                len(or_matches) == 1
                and "as" in last_match
                and name in last_match[1:]
                and not any(name in get_all_match_names(match) for match in or_matches[0][:-1])
            ):
                fix = self.fix_or_pattern_as(original, loc, last_match[1:])
            if fix is None:
                other_names.append(name)
            else:
                as_checks.setdefault(fix, []).append(name)
        return loc, as_checks, other_names

    def check_unsure_names(self, original, unsure_checks, code, is_expr=False):
        """Warn about any names that not every alternative of an or pattern of a pattern-matching function binds, going by the given
        unsure_name_checks, that the given compiled code, which is the function's guard if is_expr or its body otherwise, always
        uses. Returns an error to return if there is one, otherwise None."""
        loc, as_checks, other_names = unsure_checks
        if not as_checks and not other_names:
            return None
        # (the names could be bound, or looked at, by something that isn't a normal assignment)
        if self.get_code_names(code) & self.unsure_name_blockers:
            return None
        used_names = names_always_used(self, self.raw_funcdef_prefix_regex.sub("", self.with_raw_funcdefs(code)), is_expr)
        for (start, end, fixed), names in as_checks.items():
            unsure_names = [name for name in names if name in used_names]
            if unsure_names:
                old, fixed = [self.reformat(text, ignore_errors=True, for_display=True) for text in (original[start:end], fixed)]
                is_one_line = "\n" not in old
                if not is_one_line:
                    old, fixed = " ".join(old.split()), " ".join(fixed.split())
                err = self.strict_err_or_warn(
                    "the 'as' in '{old}' only applies to its last alternative, so using {names} is an error when another one matches (use '{fixed}' instead)".format(
                        old=old,
                        fixed=fixed,
                        names=join_words(["'" + name + "'" for name in unsure_names], "and"),
                    ),
                    original,
                    start,
                    noqa_able=True,
                    endpoint=end,
                    suggestion=(old, fixed) if is_one_line else None,
                    raise_err_func=self.deferred_error,
                )
                if err is not None:
                    return err
        unsure_names = [name for name in used_names if name in other_names]
        if not unsure_names:
            return None
        name_match = re.compile(r"(?<![\w.])(?<!==)" + re.escape(unsure_names[0]) + r"(?!\w|\s*[(.]|\s*=(?!=))", re.U).search(original, loc)
        return self.strict_err_or_warn(
            "{names} {are} only bound by some of the alternatives of an or pattern, so using {them} is an error when another one matches (bind {them} in every alternative)".format(
                names=join_words(["'" + name + "'" for name in unsure_names], "and"),
                are="is" if len(unsure_names) == 1 else "are",
                them="it" if len(unsure_names) == 1 else "them",
            ),
            original,
            loc if name_match is None else name_match.start(),
            noqa_able=True,
            endpoint=None if name_match is None else name_match.end(),
            raise_err_func=self.deferred_error,
        )

    def join_match_funcdef_handle(self, original, loc, tokens):
        """Join the pieces of a pattern-matching function together."""
        # (without the computation graph, an error from name_match_funcdef_handle gets here)
        if not isinstance(tokens[0], tuple):
            return tokens[0]
        before_colon, after_docstring, unsure_checks = tokens[0]
        body = tokens[-1]
        err = self.check_unsure_names(original, unsure_checks, body)
        if err is not None:
            return err
        return join_match_funcdef([(before_colon, after_docstring)] + list(tokens[1:]))

    def name_match_funcdef_handle(self, original, loc, tokens, mark_ln=True):
        """Process match defs. Result must be passed to join_match_funcdef_handle.

        Unless mark_ln is False (for code whose lines all get the same line number, e.g. statement lambdas), the pattern-matching
        code is marked with the def's line number."""
        if len(tokens) == 2:
            func, matches = tokens
            cond = None
        elif len(tokens) == 3:
            func, matches, cond = tokens
        else:
            raise CoconutInternalException("invalid match function definition tokens", tokens)

        check_var = self.get_temp_var("match_check", loc)
        first_arg = self.match_func_first_arg(original)
        matcher = self.get_matcher(original, loc, check_var)
        matcher.match_function_toks(matches, first_arg=first_arg)
        unsure_checks = self.unsure_name_checks(original, loc, matcher)
        if cond is not None:
            matcher.add_guard(cond)
            err = self.check_unsure_names(original, unsure_checks, cond, is_expr=True)
            if err is not None:
                return err
            # (it could be what checks which alternative matched)
            unsure_checks = loc, {}, []

        before_colon = "def " + func + "(" + self.get_match_func_paramdef(first_arg) + ")"
        # (statement lambdas are only called where they're defined, so type checkers don't need a signature for them, and aren't methods)
        if mark_ln:
            before_colon = self.match_self_prefix(loc, [matches]) + before_colon
        before_colon = self.match_sig_prefix(
            self.match_func_signature(loc, matches) if mark_ln else None,
            self.get_match_params(loc, matches),
        ) + self.match_defaults_prefix([
            self.mark_lines_with_ln(default_def, lineno(loc, original)) if mark_ln else default_def
            for default_def in matcher.default_defs
        ]) + before_colon
        after_docstring = (
            openindent
            + check_var + " = False\n"
            + matcher.out()
            # we only include match_to_args_var here because match_to_kwargs_var is modified during matching
            + self.pattern_error(original, loc, match_to_args_var, check_var, function_match_error_var)
            + matcher.guards_for_type_checkers()
            # closeindent because the suite will have its own openindent/closeindent
            + closeindent
        )
        # (it comes after the docstring if there is one, so it wouldn't otherwise get the def's line number)
        if mark_ln:
            after_docstring = self.mark_lines_with_ln(after_docstring, lineno(loc, original))
        return before_colon, after_docstring, unsure_checks

    def op_match_funcdef_handle(self, original, loc, tokens):
        """Process infix match defs. Result must be passed to join_match_funcdef_handle."""
        if len(tokens) == 3:
            func, args = get_infix_items(tokens)
            cond = None
        elif len(tokens) == 4:
            func, args = get_infix_items(tokens[:-1])
            cond = tokens[-1]
        else:
            raise CoconutInternalException("invalid infix match function definition tokens", tokens)
        name_tokens = [func, args]
        if cond is not None:
            name_tokens.append(cond)
        return self.name_match_funcdef_handle(original, loc, name_tokens)

    def python_op_magic_method(self, loc, op, left_args, right_args, params=None):
        """Get the magic method that operator definition syntax for a Python operator defines: 'def a + b:', with the
        given operands on the left and right of the operator, or, with params, 'def (+)(a, b):', where params is
        the tokens of the parameters (None if they couldn't be split)."""
        named = left_args is None
        func_context = self.current_parsing_context("func")
        if func_context is None or not func_context["in_class_body"]:
            raise CoconutDeferredSyntaxError(
                "operator definition syntax for a Python operator (as in '{example}') defines the operator's magic method, so it can only be used directly in a class body (use 'operator' to define a new operator)".format(
                    example="def ({op})(a, b):".format(op=op) if named else "def a {op} b:".format(op=op),
                ),
                loc,
            )
        if not named:
            num_args = len(left_args) + len(right_args)
            operands = "an operand only on its left" if left_args and not right_args else "{n} operand(s)".format(n=num_args)
            if not right_args:
                num_args = None
        elif params is None:
            # (if there's just one method that it could be, it's that one)
            possible_num_args = [n for n in python_op_magic_methods if op in python_op_magic_methods[n]]
            num_args = possible_num_args[0] if len(possible_num_args) == 1 else None
            operands = "these parameters"
        else:
            # (the operands are the parameters that positional arguments can be passed to)
            num_args = 0
            for param in params:
                if param[0] == "*" and len(param) > 1:
                    num_args = None
                    break
                elif param[0] == "*" or param[0] == "**":
                    break
                elif param[0] != "/":
                    num_args += 1
            operands = "a starred parameter" if num_args is None else "{n} parameter(s)".format(n=num_args)
            # (__pow__ is the one binary operator method with a third parameter, for pow(base, exp, mod))
            if op == "**" and num_args == 3:
                num_args = 2
        if num_args not in python_op_magic_methods or op not in python_op_magic_methods[num_args]:
            raise CoconutDeferredSyntaxError(
                "can't define '{op}' with {operands} (supported: {binary} with two {operand}s, and {unary} with one, as in '{example}')".format(
                    op=op,
                    operands=operands,
                    binary=" ".join(python_op_magic_methods[2]),
                    unary=" ".join(python_op_magic_methods[1]),
                    operand="parameter" if named else "operand",
                    example="def (-)(self):" if named else "def -self:",
                ),
                loc,
            )
        return python_op_magic_methods[num_args][op]

    def python_op_funcdef_handle(self, original, loc, tokens):
        """Process operator definitions for Python operators (def a + b:)."""
        left_args, op, right_args = tokens
        magic_method = self.python_op_magic_method(loc, op, left_args, right_args)
        return op_funcdef_handle([left_args, magic_method, right_args])

    def python_op_match_funcdef_handle(self, original, loc, tokens):
        """Process pattern-matching operator definitions for Python operators (match def a + b:)."""
        left_args, op, right_args = tokens[:3]
        magic_method = self.python_op_magic_method(loc, op, left_args, right_args)
        return self.op_match_funcdef_handle(original, loc, [left_args, magic_method, right_args] + list(tokens[3:]))

    def python_op_name_funcdef_handle(self, original, loc, tokens):
        """Process operator definitions for Python operators that name the operator function (def (+)(a, b):)."""
        op, type_params, params = tokens
        magic_method = self.python_op_magic_method(loc, op, None, None, self.split_params(params))
        return self.funcname_typeparams_handle(original, loc, [magic_method] + list(type_params)) + params

    def python_op_name_match_funcdef_handle(self, original, loc, tokens):
        """Process pattern-matching operator definitions for Python operators that name the operator function (match def (+)(a, b):)."""
        op, type_params, matches = tokens[:3]
        magic_method = self.python_op_magic_method(loc, op, None, None, matches)
        return self.name_match_funcdef_handle(original, loc, [self.funcname_typeparams_handle(original, loc, [magic_method] + list(type_params)), matches] + list(tokens[3:]))

    def undefinable_op_funcdef_handle(self, original, loc, tokens):
        """Raise the error for a definition of an operator function that isn't one that can be defined,
        as in 'def (|>)(x, f):' or, without an 'operator <->' before it, 'def (<->)(x, y):'."""
        op_group, = tokens
        open_loc = original.index("(", loc)
        # (the operator as it was written)
        op = " ".join(original[open_loc + 1:original.index(")", open_loc)].split())
        python_ops = " ".join(list(python_op_magic_methods[2]) + [unary for unary in python_op_magic_methods[1] if unary not in python_op_magic_methods[2]])
        if "Python operator" in op_group:
            message = "'case def' can't define the Python operator '{op}' (use 'match def ({op})(...)', and 'addpattern def ({op})(...)' for each further pattern, directly in a class body)"
        elif "name" in op_group:
            message = "'{op}' isn't an operator, so there is no '({op})' to define (for a function named '{op}', leave out the parentheses; for a custom operator, declare it first with 'operator {op}')"
        elif "undeclared operator" in op_group and not self.existing_operator_regex.match(op):
            message = "unknown operator '{op}' (to define it as a custom operator, declare it first with 'operator {op}')"
        else:
            message = "can't define the operator '{op}' (a 'def' can only define a custom operator, declared with 'operator <op>', or, directly in a class body, one of the Python operators {python_ops})"
        raise CoconutDeferredSyntaxError(message.format(op=op, python_ops=python_ops), open_loc)

    def split_params(self, params):
        """Split the compiled parameters of a function definition, in their parentheses, into the tokens
        of each of them (see split_args_list), or None if they can't be split."""
        # (on targets without annotations, the annotations will have been replaced by markers for the type comments)
        bare_params = self.word_regex.sub(lambda m: "" if m.group(0) in self.add_code_before else m.group(0), params)
        bare_params = bare_params.replace(non_syntactic_newline, " ")
        try:
            split_func_tokens = self.cached_try_parse("split_params", self.split_func, "def _" + bare_params)
        except ParseBaseException:
            return None
        if split_func_tokens is None:
            return None
        _, func_arg_tokens = split_func_tokens
        return func_arg_tokens

    def first_param_name(self, params, loc):
        """Get the name of the first parameter in the given compiled parameters, in their parentheses,
        or None if it doesn't take one positionally or they can't be split."""
        func_arg_tokens = self.split_params(params)
        if func_arg_tokens is None:
            return None
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(func_arg_tokens, loc)
        pos_args = pos_only_args + req_args + [name for name, default in default_args]
        if not pos_args:
            return None
        first_arg = pos_args[0]
        return first_arg[0] if isinstance(first_arg, tuple) else first_arg

    def case_funcdef_case_handle(self, tokens):
        """Add the names that a case of a case def assigns to in its own scope (or None if they aren't known) to its tokens."""
        all_vars = self.current_parsing_context("scope")["all_vars"]
        # (without the computation graph, the names of a scope include ones that only failed attempts at parsing assigned)
        return [" ".join(sorted(all_vars)) if USE_COMPUTATION_GRAPH and all_vars is not None else None] + list(tokens)

    code_name_regex = lazy_compile_regex(
        re.escape(lnwrapper) + "[0-9]+" + re.escape(unwrapper)
        + "|" + re.escape(funcwrapper) + "([0-9]+)"
        + "|([0-9]+)" + re.escape(unwrapper)
        + r"|(?<![\w.])([^\W\d]\w*)",
        re.U,
    )

    def get_code_names(self, code, names=None, own_scope_only=False):
        """Get all the names in the given compiled code, other than attributes, including those in the functions, f-strings,
        annotations, etc. that it refers to, adding them to names if given.

        If own_scope_only, those that are only in the bodies of deferred functions are left out."""
        if names is None:
            names = set()
        for func_index, ref_index, name in self.code_name_regex.findall(code):
            if name:
                if name not in names:
                    names.add(name)
                    if name in self.add_code_before:
                        self.get_code_names(self.add_code_before[name] or "", names, own_scope_only)
                        self.get_code_names(self.add_code_before_replacements.get(name) or "", names, own_scope_only)
            elif func_index:
                decorators, funcdef = self.get_raw_funcdef(func_index)
                if own_scope_only:
                    funcdef = funcdef.split(openindent, 1)[0]
                self.get_code_names(decorators + "\n" + funcdef, names, own_scope_only)
            elif ref_index:
                reftype, ref = self.get_ref(None, ref_index)
                if ref_index in self.f_str_exprs:
                    ref = self.f_str_exprs[ref_index]
                elif ref_index in self.exec_str_code:
                    ref = self.exec_str_code[ref_index]
                elif (
                    reftype == "str" and ref_index not in self.annotation_strs and ref_index not in self.strs_in_annotations
                    or reftype == "comment" and not type_comment_regex.match(ref)
                ):
                    continue
                parts = [ref]
                while parts:
                    part = parts.pop()
                    if isinstance(part, str):
                        self.get_code_names(part, names, own_scope_only)
                    elif isinstance(part, (tuple, list)):
                        parts += part
        return names

    declaration_stmt_regex = lazy_compile_regex(r"\b(?:global|nonlocal)\b([^\n;]*)", re.U)
    for_targets_regex = lazy_compile_regex(r"\bfor\b(.*?)\bin\b", re.U | re.S)

    def separate_case_vars(self, loc, case_vars, pattern_vars, case_codes):
        """Keep the variables that each of the given compiled cases of a case def binds from being what the other cases use, since
        all of them get compiled to one function, by renaming those that another case uses without binding them, where
        case_vars has the names that each case assigns to (see case_funcdef_case_handle), and pattern_vars those that the
        patterns of each case bind.

        Returns (the new code of each case, {name: new name} for what was renamed, declarations that have to go before all of
        the cases, a function to rename the names in more code for the case with a given index), where the new code has to be
        wrapped as an early passthrough (see process_deferred_code), or None if the cases are fine as they are."""
        if len(case_codes) < 2:
            return None

        # find the names that might have to be renamed, which most case defs don't have any of
        code_names = [self.get_code_names(case_code) for case_code in case_codes]
        bound_names = []
        names_known_bound = []
        for i, case_code in enumerate(case_codes):
            bound_names.append(set(
                # (case_vars doesn't always have the targets of assignment expressions)
                name for name in (code_names[i] if case_vars[i] is None else set(case_vars[i].split()) | (code_names[i] & self.namedexpr_targets))
                # (all the cases share the names of Coconut's own that they use)
                if not name.startswith(reserved_prefix)
            ))
            if not self.target.startswith("3"):
                # (Python 2 gives the variables of a list comprehension to the scope that it's in)
                for for_targets in self.for_targets_regex.findall(case_code):
                    self.get_code_names(for_targets, bound_names[-1])
            # (the other names in case_vars might not be the case's own variables, such as those of where statements, of matches
            #  tests, and of assignment expressions in lambdas)
            names_known_bound.append(set(pattern_vars[i]))
        maybe_bound = set().union(*bound_names)
        used_in = defaultdict(set)
        for i in range(len(case_codes)):
            for name in code_names[i] & maybe_bound - names_known_bound[i]:
                used_in[name].add(i)
        names = set(name for i in range(len(case_codes)) for name in bound_names[i] if used_in[name] - set((i,)))
        for i, case_code in enumerate(case_codes):
            if "global" in code_names[i] or "nonlocal" in code_names[i]:
                for declared_names in self.declaration_stmt_regex.findall(case_code):
                    for name in self.get_code_names(declared_names):
                        if any(name in code_names[j] for j in range(len(case_codes)) if j != i):
                            names.add(name)
        if not names:
            return None

        # (that some name in one case could be a variable of another doesn't mean that it is one, as for that of a keyword argument)
        renamer = CaseRenamer(self, names)
        new_codes, new_names, to_declare = renamer.rename(
            [self.process_deferred_code(case_code) for case_code in case_codes],
            get_new_name=lambda name: self.get_temp_var(("case", name), loc),
        )
        if not new_names and not to_declare:
            return None
        declarations = "".join(kind + " " + name + "\n" for name, kind in to_declare.items())
        return new_codes, new_names, declarations, renamer.rename_in_case

    def base_case_funcdef_handle(self, original, loc, tokens):
        """Process case def function definitions."""
        if len(tokens) == 2:
            name_toks, cases = tokens
            docstring = None
        elif len(tokens) == 3:
            name_toks, docstring, cases = tokens
        else:
            raise CoconutInternalException("invalid case function definition tokens", tokens)

        type_param_code = ""
        own_type_params = ()
        type_params = ""
        if len(name_toks) == 1:
            name, = name_toks
        else:
            name, paramdefs = name_toks
            # paramdefs are type params on >= 3.12 and type var assignments on < 3.12
            if self.target_info >= (3, 12):
                type_params = "[" + ", ".join(paramdefs) + "]"
                name += type_params
            else:
                type_param_code = "".join(paramdefs)
                own_type_params = [paramdef.split("=", 1)[0].strip() for paramdef in paramdefs]

        check_var = self.get_temp_var("match_check", loc)

        all_case_code = []
        all_type_defs = []
        all_typed_params = []
        all_type_sigs = []
        # the parameters of each case (None for cases that handle nothing), for the exhaustiveness checks
        case_params = []
        args_len_used = False
        all_matches = [case_toks[2] for case_toks in cases if "match" in case_toks]
        # (the matchers of all the cases come first, so that they can share what they check; see case_prefilters)
        matchers = {}
        for case_ind, case_toks in enumerate(cases):
            if "match" in case_toks:
                matcher = self.get_matcher(original, loc, check_var)
                # (the later cases match the same arguments)
                matcher.shares_subject = True
                matcher.match_function_toks(case_toks[2], include_setup=False)
                unsure_checks = self.unsure_name_checks(original, int(case_toks[1]), matcher)
                has_guard = len(case_toks) == 5
                if has_guard:
                    matcher.add_guard(case_toks[3])
                # (if there's a guard, it could be what checks which alternative matched)
                err = self.check_unsure_names(original, unsure_checks, case_toks[3 if has_guard else -1], is_expr=has_guard)
                if err is not None:
                    return err
                matchers[case_ind] = matcher
        prefilters = dict(zip(
            ordered(matchers),
            case_prefilters([matchers[case_ind] for case_ind in ordered(matchers)], lambda: self.get_temp_var("case_fact")),
        ))
        kwargs_store_code, kwargs_code = case_kwargs_code([matchers[case_ind] for case_ind in ordered(matchers)])
        kwargs_code = dict(zip(ordered(matchers), kwargs_code))
        # (the later cases set the arguments back to a copy of them that only type checkers see before matching them, for the
        #  same reason as the later cases of a match do; see match_subject_reset)
        args_orig_var = None
        if len(matchers) > 1:
            args_orig_var, reset_args = self.match_subject_reset(match_to_args_var)
            for case_ind in list(ordered(matchers))[1:]:
                matchers[case_ind].type_checking_setup.append(reset_args)
        declarations_placeholder = self.type_checking_declarations_placeholder([matchers[case_ind] for case_ind in ordered(matchers)], check_var)
        body_placeholder = reserved_prefix + "_body_for" + check_var
        match_outs = {}
        for case_ind in ordered(matchers):
            match_outs[case_ind] = matchers[case_ind].out(body=body_placeholder)
        for case_ind, case_toks in enumerate(cases):
            if "match" in case_toks:
                if len(case_toks) == 4:
                    _, case_loc, matches, body = case_toks
                    cond = None
                else:
                    _, case_loc, matches, cond, body = case_toks
                case_params.append(self.get_case_def_params(matches, cond, loc))
                matcher = matchers[case_ind]
                args_len_used = args_len_used or matcher.args_len_used
                case_code = "if not " + check_var + ":\n" + openindent + self.prefiltered_match_code(
                    kwargs_code[case_ind] + match_outs[case_ind],
                    prefilters[case_ind],
                ) + closeindent
                # (the body is a suite, so it has its own indentation, which the block that it goes in already has)
                before_indent, body = body.split(openindent, 1)
                body, after_dedent = body.rsplit(closeindent, 1)
                internal_assert(not before_indent.strip(), "invalid case def body", case_toks)
                body = before_indent + body + after_dedent
                # the code that checks the case's patterns gets the case's line number
                before_body, after_body = (
                    self.mark_lines_with_ln(code, lineno(int(case_loc), original))
                    for code in case_code.split(body_placeholder + "\n")
                )
                all_case_code.append(before_body + body + after_body)
            elif "type" in case_toks:
                typed_params, typed_ret = case_toks
                all_typed_params.append(typed_params)
                all_type_sigs.append(typed_params + typed_ret)
                # (type checkers only accept a '...' default for a parameter of any type in a function that does nothing
                #  else; see case_def_type_default)
                func_arg_tokens = self.split_params(typed_params) if "=..." in typed_params else None
                if func_arg_tokens is not None and any(arg[1:] == ["=", "..."] for arg in func_arg_tokens):
                    body = self.ellipsis_handle()
                else:
                    body = "return " + self.any_type_ellipsis()
                all_type_defs.append(handle_indentation("""
def {name}{typed_params}{typed_ret}
    {docstring}
    {body}
                """).format(
                    name=name,
                    typed_params=typed_params,
                    typed_ret=typed_ret,
                    docstring=docstring if docstring is not None else "",
                    body=body,
                ))
            else:
                raise CoconutInternalException("invalid case_funcdef case_toks", case_toks)

        # (pointing at the 'def <name>' of the header, rather than the whole block)
        header_span_regex = r"def[ \t\f]+\w+"
        if not all_case_code:
            raise CoconutDeferredSyntaxError("case def with no case patterns", loc, header_span_regex)
        if type_param_code and not all_type_defs:
            raise CoconutDeferredSyntaxError("type parameters in case def but no type cases", loc, header_span_regex)
        if type_param_code and self.hoist_method_typevar_defs(original, loc, type_param_code):
            type_param_code = ""

        if len(all_type_defs) > 1:
            # the implementation of the overloads takes anything, annotated as Any so that type checkers don't take
            #  its first argument to be self, except that a method that takes its class first has to call it what the
            #  first type signature does (type checkers want the name of a class parameter, and they check that
            #  the implementation accepts each signature, so it has to accept its first argument by that name too)
            first_param = ""
            if self.match_func_first_arg(original) == match_cls_arg_var:
                first_param = self.first_param_name(all_typed_params[0], loc) or "cls"
                first_param += ", "
            all_type_defs.append(handle_indentation("""
def {name}({first_param}{star_params}):
    {docstring}
    return {ellipsis}
            """).format(
                name=name,
                first_param=first_param,
                star_params=(
                    self.typedef_handle(["*_coconut_args", "_coconut.typing.Any", ", "])
                    + self.typedef_handle(["**_coconut_kwargs", "_coconut.typing.Any", ""])
                ),
                docstring=docstring if docstring is not None else "",
                ellipsis=self.any_type_ellipsis(),
            ))

        match_case_toks = [cases[case_ind] for case_ind in ordered(matchers)]
        separated_vars = self.separate_case_vars(loc, [case_toks[0] for case_toks in match_case_toks], [matchers[case_ind].all_names() for case_ind in ordered(matchers)], all_case_code)
        if separated_vars is None:
            new_names, declarations, rename_in_case = {}, "", None
        else:
            all_case_code, new_names, declarations, rename_in_case = separated_vars

        # the code before and after the cases gets the case def's line number
        #  (and then we go back to the last line of the case def for whatever comes after it)
        case_def_ln = lineno(loc, original)
        first_arg = self.match_func_first_arg(original)
        before_cases, after_cases = handle_indentation("""
def {name}({match_func_paramdef}):
    {docstring}
    {declarations}{check_var} = False{check_var_type}
    {setup_code}
    {args_orig_code}{args_len_code}{kwargs_store_code}{all_case_code}
    {error}
        """).split("{all_case_code}")
        before_cases = self.mark_lines_with_ln(
            before_cases.format(
                name=name,
                match_func_paramdef=self.get_match_func_paramdef(first_arg),
                docstring=docstring if docstring is not None else "",
                declarations=declarations,
                check_var=check_var,
                # (so that type checkers can tell the end of the function is unreachable when every case returns)
                check_var_type=self.wrap_comment(" type: _coconut.bool"),
                setup_code=match_funcdef_setup_code(
                    first_arg,
                    annotated=self.match_func_params_annotated(),
                    first_has_default=any(has_default(arg) for matches in all_matches for arg in get_pos_args(matches, loc)[:1]),
                ),
                # (which goes before the cases, rather than in the first one, which type checkers don't see as always running)
                args_orig_code="" if args_orig_var is None else handle_indentation("""
if TYPE_CHECKING:
    {args_orig_var} = {match_to_args_var}
                """, add_newline=True).format(args_orig_var=args_orig_var, match_to_args_var=match_to_args_var),
                args_len_code=match_args_len_code() + "\n" if args_len_used else "",
                kwargs_store_code=kwargs_store_code,
            ),
            case_def_ln,
        )
        all_case_code = self.fill_type_checking_declarations(
            "\n".join(all_case_code),
            declarations_placeholder,
            [matchers[case_ind] for case_ind in ordered(matchers)],
            [lineno(int(case_toks[1]), original) for case_toks in match_case_toks],
            same_subject=False,
            rename_in_case=rename_in_case,
        )
        last_ln = self.last_ln_in(all_case_code, case_def_ln)
        if separated_vars is not None:
            all_case_code = self.wrap_passthrough(all_case_code, early=True)
        after_cases = self.mark_lines_with_ln(
            after_cases.format(
                error=self.pattern_error(original, loc, match_to_args_var, check_var, function_match_error_var),
            ),
            case_def_ln,
        )
        func_code = before_cases + all_case_code + after_cases
        # (the line that goes back to the last line goes before the final dedent,
        #  since more code can get added to the end of the function, as with yield case def)
        func_code, final_dedent = split_trailing_indent(func_code)
        func_code = func_code.rstrip("\n") + "\n" + self.wrap_line_number(last_ln) + "\n" + final_dedent

        default_defs = [
            self.mark_lines_with_ln(default_def, lineno(int(cases[case_ind][1]), original))
            for case_ind in ordered(matchers) for default_def in matchers[case_ind].default_defs
        ]
        # (the type parameters are only defined for type checkers unless something other than the type signatures uses them)
        if type_param_code and self.get_code_names(func_code + "".join(default_defs)) & set(own_type_params):
            default_defs.insert(0, self.mark_lines_with_ln("if not TYPE_CHECKING:\n" + openindent + type_param_code + closeindent, case_def_ln))
        func_code = (
            self.match_sig_prefix(None, self.get_case_def_match_params(loc, all_matches, all_type_sigs, own_type_params))
            + self.match_defaults_prefix(default_defs)
            + self.match_self_prefix(loc, all_matches, is_case_def=True, new_names=new_names)
            + func_code
        )

        if not (type_param_code or all_type_defs):
            return func_code

        check_defs = []
        # type: ignore on the case def line ignores the type errors there, including exhaustiveness errors
        if not self.has_type_ignore_comment(original, loc):
            for i, typed_params in enumerate(all_typed_params):
                check_def = self.case_def_exhaustiveness_check(original, loc, i, type_params, typed_params, case_params)
                if check_def is not None:
                    check_defs.append(check_def)

        return "case " + self.add_ref("case_def", (type_param_code, all_type_defs, check_defs)) + unwrapper + func_code

    def make_match_default(self, original, loc, default_expr, names, in_data, in_pattern=False):
        """Make the function that evaluates the given default of an argument of the current pattern-matching function (or
        of a field of the current pattern-matching data type, if in_data), which goes before that function (or data type), so
        that names in the default are what they are there (except for the given names, which that function has matched so far
        and passes to it), but still what they are there when it's called, since that's when the default is evaluated.

        As for the default of an ordinary function, that includes the names of a class body that it's directly in, but, since
        nothing can see those once the class body is done, they're what they are when the function is defined.

        If in_pattern, default_expr is code in one of the function's patterns instead (see Matcher.get_code_to_run), which can't
        see the names of a class body, just like the rest of the function (and which type checkers do see, unless it's in one).

        Returns (its definition, how the pattern-matching function refers to it)."""
        disallow_yield_and_await(
            self.with_f_str_exprs(default_expr),
            loc,
            "code that uses a name before its pattern binds it" if in_pattern else "the default of a pattern-matching function's argument",
            "that's evaluated in a function of its own" if in_pattern else "those are evaluated in a function of their own",
        )
        name = self.get_temp_var("match_outer" if in_pattern else "match_default")
        if in_data:
            in_class_body, in_function, class_ind = self.data_in_class_body(), bool(self.parsing_context["func"]), -2
        else:
            func_context = self.current_parsing_context("func", {})
            # (a statement lambda in a lambda or comprehension is defined in a function of its own; see handle_expr_scope_closure)
            in_class_body = func_context.get("in_class_body", False) and not self.enclosing_expr_setnames()
            in_function, class_ind = func_context.get("in_function", False), -1

        params = list(names)
        if in_class_body and not in_pattern:
            maybe_class_vars = set(
                class_var for class_var in self.get_code_names(default_expr)
                if class_var not in names and class_var not in keyword_vars + const_vars + ("TYPE_CHECKING",) and not class_var.startswith(reserved_prefix)
            )
            # (what a where statement's statement uses isn't known until its block, which comes after it)
            if in_data or not func_context["is_stmt_lambda"]:
                maybe_class_vars = self.in_class_body_vars(original, loc, maybe_class_vars, class_ind)

            def get_class_var(class_var):
                """Get what the given name is in the default."""
                param = self.get_temp_var(("match_default", class_var))
                # (Python replaces private names in classes, but not in strings)
                if class_var.startswith("__") and not class_var.endswith("__"):
                    params.append(param + "=" + class_var)
                    return param
                # (CodeWalker.string expects exactly this)
                params.append(param + '=_coconut.locals().get("' + class_var + '", _coconut_sentinel)')
                return "(" + class_var + " if " + param + " is _coconut_sentinel else " + param + ")"
            (default_expr,), _ = ClassBodyRenamer(self, maybe_class_vars).rename([default_expr], get_class_var)

        code = "def " + name + "(" + ", ".join(params) + "):\n" + openindent + "return " + default_expr + "\n" + closeindent
        if in_class_body:
            code, name = self.def_for_class_lambda("match_outer" if in_pattern else "match_default", name, code, None, in_function, class_ind)
        elif in_pattern:
            return code, name
        # (type checkers would see whatever type the default has as one of the types of the argument)
        return "if not TYPE_CHECKING:\n" + openindent + code + closeindent, name

    def match_defaults_prefix(self, match_defaults):
        """Get the prefix (see proc_funcdef) that has the given functions that make_match_default made go before a
        pattern-matching function."""
        if not match_defaults:
            return ""
        return "matchdefaults " + self.add_ref("match_defaults", "".join(match_defaults)) + unwrapper

    def match_sig_prefix(self, signature, match_params):
        """Get the prefix (see proc_funcdef) that gives a pattern-matching function the signature that type checkers see it
        with (see match_func_signature) and the one that inspect.signature shows for it (see get_match_params)."""
        if signature is None and match_params is None:
            return ""
        return "matchsig " + self.add_ref("match_sig", (signature, match_params)) + unwrapper

    def get_match_params(self, loc, matches):
        """Get the parameters that callers can pass to a pattern-matching function with the given patterns, for inspect.signature
        to show, as the string for them that _coconut_match_params takes and their annotations (as name and source tuples),
        or None if they can't be written as parameters (which is when match_func_signature can't write them either)."""
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(matches, loc)
        in_class_body = self.current_parsing_context("func", {}).get("in_class_body", False)
        names = set()
        params = []
        annotations = []

        def add_param(match, default, name, stars=""):
            names.add(name)
            params.append(stars + name + ("" if default is None else "=" + self.match_param_default(default)))
            # (type checkers don't see the signatures of methods, and names in patterns, unlike in annotations, can't be ones
            #  that the class defines)
            cls_name = None if stars or in_class_body else self.get_match_class_or_union(match)
            if cls_name is not None:
                annotations.append((name, cls_name))

        def add_var_param(match, default_name, stars):
            match_names = get_match_names(match)
            add_param(match, None, match_names[0] if len(match_names) == 1 and match_names[0] not in names else default_name, stars)

        # (like Matcher.match_in_args_kwargs, which only lets named arguments that aren't positional-only be passed by keyword,
        #  and which nothing can be passed by keyword to if two of them have the same name)
        num_pos_only = len(pos_only_args)
        for i, arg in enumerate(pos_only_args + req_args + default_args):
            match, default = arg if has_default(arg) else (arg, None)
            match_names = get_match_names(match)
            if len(match_names) > 1:
                return None
            elif not match_names or match_names[0] in names:
                # (where one before it can be passed by keyword, or it can but has the name of one that can't)
                if default is not None and num_pos_only < i or match_names and 0 < len(pos_only_args) <= i:
                    return None
                num_pos_only = max(num_pos_only, i + 1)
                match_names = ["_coconut_match_arg_" + str(i)]
            add_param(match, default, match_names[0])
        if star_arg is not None:
            add_var_param(star_arg, match_to_args_var, "*")
        elif kwd_only_args:
            params.append("*")
        for match, default in kwd_only_args:
            match_names = get_match_names(match)
            if len(match_names) != 1 or match_names[0] in names:
                return None
            add_param(match, default, match_names[0])
        if dubstar_arg is not None:
            add_var_param(dubstar_arg, match_to_kwargs_var, "**")
        return (str(num_pos_only) + " " + ", ".join(params),), tuple(annotations)

    def match_param_default(self, default):
        """Get how to show the given default (from the tokens of a pattern-matching function's arguments) in a signature:
        just '...' for one that has to be evaluated in each call (see _coconut_lazy_signature)."""
        default_expr, = default
        default_code = self.reformat(default_expr, ignore_errors=False).strip()
        return default_code if is_constant_code(default_code) else "..."

    def get_case_def_match_params(self, loc, all_matches, all_type_sigs, own_type_params):
        """get_match_params for a case def with the given patterns for each case and the given type signatures, where
        own_type_params are the names of its type parameters if they're only defined for type checkers (as they are below 3.12).

        If there's exactly one type signature, that's what gets shown, as type checkers see it, except that a parameter that
        no case takes by keyword is positional-only, and one with a default that not every case has a default for goes in
        *args and **kwargs, since not passing it and passing its default (as some libraries do) aren't the same thing.
        Otherwise, it's what covers every case (see _coconut_merge_match_params)."""
        if len(all_type_sigs) != 1:
            all_params = []
            for matches in all_matches:
                match_params = self.get_match_params(loc, matches)
                if match_params is None:
                    return None
                (params,), _ = match_params
                if params not in all_params:
                    all_params.append(params)
            return tuple(all_params), ()

        type_sig, = all_type_sigs
        func_arg_tokens = self.split_params(type_sig[:split_at_top_level(type_sig, (), start=1, stop_at=")")[1] + 1])
        if func_arg_tokens is None:
            return None
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(func_arg_tokens, loc)

        def default_in_all_cases(name, i=None):
            """Get the default that every case has for a parameter, given its index if it can be passed positionally,
            or None if they don't all have one."""
            defaults = []
            for matches in all_matches:
                if i is None:
                    _, _, case_default_args, _, case_kwd_only_args, _ = split_args_list(matches, loc)
                    case_args = [arg for arg in case_default_args + case_kwd_only_args if name in get_match_names(arg[0])]
                else:
                    case_args = get_pos_args(matches, loc)[i:i + 1]
                if not case_args or not has_default(case_args[0]) or case_args[0][1] is None:
                    return None
                defaults.append(self.match_param_default(case_args[0][1]))
            return defaults[0] if len(set(defaults)) == 1 else "..."

        def passable_by_keyword(name, i):
            """Whether any case has a parameter with the given index that can be passed by the given name."""
            for matches in all_matches:
                case_pos_only_args, _, _, _, _, case_dubstar_arg = split_args_list(matches, loc)
                case_arg, = get_pos_args(matches, loc)[i:i + 1] or [None]
                if case_dubstar_arg is not None or (
                    case_arg is not None
                    and i >= len(case_pos_only_args)
                    and name in get_match_names(case_arg[0] if has_default(case_arg) else case_arg)
                ):
                    return True
            return False

        params = []
        num_pos_only = 0
        only_some_cases = False
        for i, arg in enumerate(pos_only_args + req_args + default_args):
            name = arg[0] if has_default(arg) else arg
            if i < len(pos_only_args) or not passable_by_keyword(name, i):
                num_pos_only = i + 1
            if has_default(arg):
                default = default_in_all_cases(name, i)
                if default is None:
                    only_some_cases = True
                    break
                name += "=" + default
            params.append(name)
        num_pos_only = min(num_pos_only, len(params))
        kwd_params = []
        if star_arg is not None:
            params.append("*" + star_arg)
        elif only_some_cases:
            params.append("*" + match_to_args_var)
        for name, default in kwd_only_args:
            if default is not None:
                default = default_in_all_cases(name)
                if default is None:
                    only_some_cases = True
                    continue
                name += "=" + default
            kwd_params.append(name)
        if kwd_params and "*" not in "".join(param[:1] for param in params):
            params.append("*")
        params += kwd_params
        if dubstar_arg is not None:
            params.append("**" + dubstar_arg)
        elif only_some_cases:
            params.append("**" + match_to_kwargs_var)
        annotations = []
        for name, annotation in split_named_def_annotations("def _" + type_sig) if self.match_func_params_annotated() else ():
            source = self.compiled_annotation_source(annotation)
            if not any(annotation_name in own_type_params for annotation_name in get_annotation_names(source)):
                annotations.append((name, source))
        return (str(num_pos_only) + " " + ", ".join(params),), tuple(annotations)

    def match_params_args(self, match_params, def_stmt, annotation_scope):
        """Get the arguments to _coconut_match_params for what get_match_params or get_case_def_match_params gives, along with the
        annotations of def_stmt, unless that's None, in which case the function doesn't get any."""
        all_params, annotations = match_params
        args = [self.wrap_str_of(params) for params in all_params]
        if len(args) > 1:
            args = ["(" + ", ".join(args) + ")"]
        # (only the return annotation is one that the source has, since the patterns are what have the parameters')
        def_annotations = [] if def_stmt is None else [
            annotation for name, annotation in split_named_def_annotations(def_stmt) if name == "return"
        ]
        if def_stmt is not None and self.match_func_params_annotated() and (annotations or def_annotations):
            args.append("{" + ", ".join('"' + name + '": ' + self.wrap_annotation_str(annotation) for name, annotation in annotations) + "}")
            in_class_body, in_function = annotation_scope
            closure_names = self.annotation_closure_names([annotation for _, annotation in annotations] + def_annotations) if in_function else []
            if closure_names:
                args.append("closure=" + self.closure_dict_str(closure_names))
            if in_class_body:
                args.append("classdict=_coconut.locals()")
        return ", ".join(args)

    def match_self_prefix(self, loc, all_matches, is_case_def=False, new_names={}):
        """Get the prefix (see proc_funcdef) that gives a pattern-matching method defined directly in a class body (with the
        patterns of each of its cases in all_matches) the names, in order, that its patterns bind its first argument to when
        that comes first and has no default, since tail recursion elimination turns its tail calls of itself on that name, as
        in 'return self.method(...)', into loop iterations, or "" for any other pattern-matching function. new_names has the
        names that had to be renamed (see separate_case_vars)."""
        if not self.current_parsing_context("func", {}).get("in_class_body", False):
            return ""
        names = []
        for matches in all_matches:
            pos_only_args, req_args, _, _, _, _ = split_args_list(matches, loc)
            pos_args = pos_only_args + req_args
            if pos_args and not has_default(pos_args[0]):
                for name in get_match_names(pos_args[0]):
                    if name not in names:
                        names.append(name)
        # (more than one name is only used in an error message)
        if len(names) == 1:
            names = [new_names.get(names[0], names[0])]
        return "matchself " + self.add_ref("match_self", (tuple(names), is_case_def)) + unwrapper

    def case_def_type_def_kind(self, type_def, is_impl, decl_async, decl_gen):
        """Make type_def, one of the type signatures of a typed case def that base_case_funcdef_handle made (or, if is_impl,
        the implementation of its overloads, which takes and returns anything), an async def if decl_async, and a generator
        if decl_gen, so that its return type means what it would on the corresponding Python function: what awaiting it
        gives for an async function, and the whole generator for a generator (e.g. Iterator[int] or AsyncIterator[int]),
        which type checkers then check is one.

        A signature with a '...' default can't be a generator, since it has to do nothing else (see case_def_type_default),
        so it's left as the function that returns the generator (or async generator) that it is, as is the implementation."""
        body = "return " + self.any_type_ellipsis()
        internal_assert(type_def.endswith((body + closeindent, self.ellipsis_handle() + closeindent)), "invalid typed case def type signature", type_def)
        is_gen = decl_gen and not is_impl and type_def.endswith(body + closeindent)
        if is_gen:
            body_start = len(type_def) - len(body + closeindent)
            body_indent = type_def[type_def.rfind("\n", 0, body_start) + 1:body_start]
            # (an async generator can't return a value, and nor can a generator below Python 3.3, where it raises
            #  StopIteration instead, as a return in a generator gets compiled to there, which type checkers also see as not
            #  falling off the end of it)
            if decl_async:
                end = ""
            elif self.target_info < (3, 3):
                end = "\n" + body_indent + "raise _coconut.StopIteration(" + self.any_type_ellipsis() + ")"
            else:
                end = "\n" + body_indent + body
            type_def = (
                type_def[:body_start]
                + "yield " + self.any_type_ellipsis()
                + end
                + closeindent
            )
        # (an async def without a yield in it is a coroutine, so an async generator's signature that isn't a generator isn't async)
        if decl_async and (is_gen or not decl_gen):
            type_def = "async " + type_def
        return type_def

    def get_case_def_params(self, matches, cond, loc):
        """Get the parameters of a case def case for exhaustiveness checking (see case_def_exhaustiveness_tree),
        or None for a case that handles nothing (one with a guard)."""
        if cond is not None:
            return None
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(matches, loc)
        pos_params = []
        for i, arg in enumerate(pos_only_args + req_args + default_args):
            match, default = arg if has_default(arg) else (arg, None)
            # (the names that each pattern can be passed by as a keyword argument, as in Matcher.match_in_args_kwargs,
            #  which positional-only ones can't be)
            names = [] if i < len(pos_only_args) else get_match_names(match)
            pos_params.append((match, default is not None, names))
        kwd_params = [(match, default is not None, get_match_names(match)) for match, default in kwd_only_args]
        return pos_params, star_arg, kwd_params, dubstar_arg

    def case_def_exhaustiveness_check(self, original, loc, sig_index, type_params, typed_params, case_params):
        """Get a type-checker-only function checking that the cases of a case def handle
        every call that the given type signature allows (just the union variants in
        those calls, unless in --pure mode)."""
        func_arg_tokens = self.split_params(typed_params)
        if func_arg_tokens is None:
            return None
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(func_arg_tokens, loc)
        signature = (
            [(arg[0], True, True) if has_default(arg) else (arg, False, True) for arg in pos_only_args]
            + [(name, False, False) for name in req_args]
            + [(name, True, False) for name, _ in default_args],
            star_arg,
            [(name, default is not None) for name, default in kwd_only_args],
            dubstar_arg,
        )
        tree = case_def_exhaustiveness_tree(
            signature,
            case_params,
            self.pure,
            self.data_type_fields,
            self.get_temp_var,
            self.wrap_loc(original, loc),
        )
        if tree is None:
            return None
        # (type checkers only accept a '...' default for a parameter of any type in a function that does nothing else,
        #  so the check's parameters get it cast to Any instead, as they already do below Python 3; see case_def_type_default)
        if self.ellipsis_handle() == "...":
            typed_params = ellipsis_default_regex.sub(lambda m: "=" + self.any_type_ellipsis(), typed_params)
        return (
            "def " + self.get_temp_var(("case_def_exhaustiveness_check", str(sig_index)), loc) + type_params + typed_params
            # (works for targets with and without annotations)
            + self.typedef_handle(["None"]) + "\n"
            + openindent + tree + closeindent
        )

    def lazy_list_handle(self, loc, tokens):
        """Process lazy lists."""
        return make_lazy_list(loc, tokens, self.with_f_str_exprs)

    def lazy_comp_handle(self, loc, tokens):
        """Process lazy list comprehensions."""
        comp, = tokens
        return make_lazy_comp(loc, comp, self.with_f_str_exprs)

    def chain_handle(self, loc, tokens):
        """Process chain calls."""
        if len(tokens) == 1:
            return tokens[0]
        else:
            return "_coconut_flatten(" + make_lazy_list(loc, tokens, self.with_f_str_exprs, eager_names=True) + ")"

    def set_literal_handle(self, tokens):
        """Converts set literals to the right form for the target Python."""
        internal_assert(len(tokens) == 1 and len(tokens[0]) == 1, "invalid set literal tokens", tokens)
        contents, = tokens
        if "testlist_star_expr" in contents and self.target_info >= (3, 5):
            # set_star_expr_handle makes a list literal on 3.5+, so it can just become a set literal
            items = contents[0]
            internal_assert(items.startswith("[") and items.endswith("]"), "invalid starred set literal items", items)
            return "{" + items[1:-1] + "}"
        elif self.target_info < (2, 7) or "testlist_star_expr" in contents:
            return "_coconut.set(" + set_to_iterable(contents) + ")"
        else:
            return "{" + contents[0] + "}"

    def set_letter_literal_handle(self, original, loc, tokens):
        """Process set literals with set letters."""
        if len(tokens) == 1:
            set_type = tokens[0]
            if set_type == "s":
                return "_coconut.set()"
            elif set_type in ("f", "fs"):
                if set_type == "f":
                    self.strict_err_or_warn("'f{}' as an empty frozenset is deprecated, since f{k: v} is a frozendict (use 'fs{}' instead)", original, loc, noqa_able=True, suggestion=("f{}", "fs{}"))
                return "_coconut.frozenset()"
            elif set_type == "m":
                return "_coconut_multiset()"
            else:
                raise CoconutInternalException("invalid set type", set_type)
        elif len(tokens) == 2:
            set_type, set_items = tokens
            internal_assert(len(set_items) == 1, "invalid set literal item", tokens[0])
            if set_type == "s":
                return self.set_literal_handle([set_items])
            elif set_type in ("f", "fs"):
                return "_coconut.frozenset(" + set_to_iterable(set_items) + ")"
            elif set_type == "m":
                return "_coconut_multiset(" + set_to_iterable(set_items) + ")"
            else:
                raise CoconutInternalException("invalid set type", set_type)
        else:
            raise CoconutInternalException("invalid set literal tokens", tokens)

    def dict_letter_literal_handle(self, tokens):
        """Process dict literals with dict letters."""
        dict_type, dict_code = tokens
        if dict_type == "d":
            return dict_code
        elif dict_type in ("f", "fd"):
            if dict_code in ("{}", "_coconut.dict()"):
                return "_coconut_frozendict()"
            return "_coconut_frozendict(" + dict_code + ")"
        else:
            raise CoconutInternalException("invalid dict type", dict_type)

    def stmt_lambdef_handle(self, original, loc, tokens):
        """Process multi-line lambdef statements."""
        # (what a statement lambda compiles to depends on the lambdas and comprehensions it's in; see loc_in_context)
        name = self.get_temp_var("lambda", self.loc_in_context(loc))

        if len(tokens) == 5:
            got_kwds, params, stmts_toks, followed_by, end_loc = tokens
            typedef = None
        else:
            got_kwds, params, typedef, stmts_toks, followed_by, end_loc = tokens

        # since a statement lambda is a def, type checkers can't give its parameters types from where it's passed, as they
        #  can for a lambda (e.g. in xs |> map$(def ((i, x)) => i * x)), and they treat its first parameter as self when it's
        #  defined directly in a class body, which a lambda's isn't; so when it's passed to a call or is directly in a class
        #  body, they see the equivalent lambda instead, if there is one (not when it's assigned elsewhere, since pyright
        #  infers what calling an unannotated def returns from the arguments of each call, but not for an assigned lambda)
        type_checking_lambda = None
        is_call_arg = False
        if typedef is None and "async" not in got_kwds and len(stmts_toks) == 2 and "tests" in stmts_toks and not stmts_toks[0]:
            # (statement lambdas are parsed in their own function parsing context; see func_manage)
            in_class_body = self.current_parsing_context("func", {}).get("in_class_body", False)
            is_call_arg = self.is_call_arg_position(original, loc)
            if is_call_arg or in_class_body:
                type_checking_lambda = self.stmt_lambdef_type_checking_lambda(params, stmts_toks[1])

        # avoid regenerating the code if we already built it on a previous call
        if name not in self.add_code_before:
            if followed_by == ",":
                self.strict_err_or_warn("found statement lambda followed by comma; this isn't recommended as it can be unclear whether the comma is inside or outside the lambda (just wrap the lambda in parentheses)", original, loc)
            else:
                internal_assert(followed_by == "", "invalid stmt_lambdef followed_by", followed_by)
                if len(stmts_toks) == 2:
                    self.check_stmt_lambdef_commas(original, loc, int(end_loc), is_expr="tests" in stmts_toks)

            is_async = False
            add_kwds = []
            for kwd in got_kwds:
                if kwd == "async":
                    self.internal_assert(not is_async, original, loc, "duplicate stmt_lambdef async keyword", kwd)
                    is_async = True
                elif kwd == "copyclosure":
                    add_kwds.append(kwd)
                else:
                    raise CoconutInternalException("invalid stmt_lambdef keyword", kwd)

            if len(stmts_toks) == 1:
                stmts, = stmts_toks
            elif len(stmts_toks) == 2:
                stmts, last = stmts_toks
                if "tests" in stmts_toks:
                    stmts = stmts.asList() + ["return " + last]
                else:
                    stmts = stmts.asList() + [last]
            else:
                raise CoconutInternalException("invalid statement lambda body tokens", stmts_toks)

            body = openindent + "\n".join(stmts) + closeindent

            if typedef is None:
                colon = ":"
            else:
                colon = self.typedef_handle([typedef])
            if isinstance(params, str):
                funcdef = "def " + name + params + colon + "\n" + body
            else:
                match_tokens = [name] + list(params)
                match_funcdef = self.name_match_funcdef_handle(original, loc, match_tokens, mark_ln=False)
                if not isinstance(match_funcdef, tuple):
                    return match_funcdef
                before_colon, after_docstring, unsure_checks = match_funcdef
                err = self.check_unsure_names(original, unsure_checks, body)
                if err is not None:
                    return err
                funcdef = (
                    before_colon
                    + colon
                    + "\n"
                    + after_docstring
                    + body
                )

            decorators = ""
            funcdef = " ".join(add_kwds + [funcdef])

            funcdef_code = self.decoratable_funcdef_stmt_handle(original, loc, [decorators, funcdef], is_async, is_stmt_lambda=True)
            if type_checking_lambda is not None:
                # (type checkers never see the def, so they don't check its body twice or as a method's)
                funcdef_code = (
                    "if TYPE_CHECKING:\n"
                    + openindent + name + " = " + type_checking_lambda + "\n" + closeindent
                    + "else:\n"
                    + openindent + funcdef_code + closeindent
                )
            self.add_code_before[name] = funcdef_code

        runtime = self.handle_expr_scope_closure(name, loc)
        # (in a call, the lambda has to be right there for type checkers to give its parameters types from the call)
        if type_checking_lambda is not None and is_call_arg:
            return "(" + type_checking_lambda + " if TYPE_CHECKING else " + runtime + ")"
        return runtime

    # a name before an = that could make what comes after it a keyword argument
    kwarg_before_regex = lazy_compile_regex(r"(?:^|[^\w.])([^\W\d]\w*)[ \t\x0c]*=\Z")
    # the end of what a call's ( could come right after
    callee_end_regex = lazy_compile_regex(r"([^\W\d]\w*|[)\]$])[ \t\x0c]*\Z")
    yield_or_await_regex = lazy_compile_regex(r"\b(?:yield|await)\b")
    super_or_class_cell_regex = lazy_compile_regex(r"\b(?:super|__class__)\b")
    # a parameter that a lambda can have (a name with an optional default, *args, **kwargs, *, or /)
    plain_lambda_param_regex = lazy_compile_regex(r"\s*(?:(?:\*\*?)?[^\W\d]\w*(?:\s*=[\s\S]*)?|\*|/)?\s*\Z")
    python_name_regex = lazy_compile_regex(r"[^\W\d]\w*\Z")

    def is_call_arg_position(self, original, loc):
        """Determine whether the expression at loc in original is an argument to a call (possibly in parentheses
        of its own)."""
        i = self.last_non_space_before(original, loc)
        while i >= 0 and original[i] == "(":
            if self.is_call_paren(original, i):
                return True
            # (parentheses around the expression)
            i = self.last_non_space_before(original, i)
        if i < 0:
            return False
        if original[i] == "=":
            kwarg_match = self.kwarg_before_regex.search(original, max(0, i - max_name_lookbehind), i + 1)
            if kwarg_match is None:
                return False
            i = kwarg_match.start(1)
        elif original[i] == ",":
            pass
        else:
            return False
        # find the bracket that the argument list is in (which, since indentation markers are only ever outside of
        #  brackets, has to come after any indentation markers)
        depth = 0
        stop = max(-1, i - max_call_arg_lookbehind)
        for j in range(i - 1, stop, -1):
            c = original[j]
            if c in ")]}":
                depth += 1
            elif c in "([{":
                if depth == 0:
                    return c == "(" and self.is_call_paren(original, j)
                depth -= 1
            elif c in (openindent, closeindent):
                return False
        return False

    @staticmethod
    def last_non_space_before(text, loc):
        """Get the index of the last character before loc in text that isn't a space or tab, or -1."""
        i = loc - 1
        while i >= 0 and text[i] in " \t\x0c":
            i -= 1
        return i

    # what can separate the parts of a statement, the brackets that they can be in, and what starts a lambda (whose parameters
    #  can only have commas between them that aren't in parentheses in a keyword lambda)
    separator_regex = lazy_compile_regex(r"[()\[\]{},:;]|(?<![=<>!:])=(?![=>])|\b(?:lambda|" + "\u03bb" + r"|def)\b")
    # the start of a statement lambda
    stmt_lambdef_start_regex = lazy_compile_regex(r"\s*:?\s*(?:(?:async|copyclosure|match)\s+)*def\b")
    # what no statement lambda can have after it, so that parsing fails there, which gets its own explanation if it's because the
    #  lambda has a comma in it (see parse_errors.stmt_lambda_arg_message)
    not_after_stmt_lambdef_regex = lazy_compile_regex(r"\s*(?:=(?![=>])|:|\*\*)")
    # a name and an = after a comma, as in a keyword argument
    kwarg_after_regex = lazy_compile_regex(r"\s*([^\W\d]\w*)\s*=(?![=>])")
    # what comes before the parentheses around the parameters of a function or the fields of a data type
    before_params_regex = lazy_compile_regex(r"\b(?:def|data(?=[ \t\x0c]+[^\W\d]))\b[ \t\x0c]*(?:[\w.]+[ \t\x0c]*(?:\[[^()\n]*\][ \t\x0c]*)?)?\Z")
    # what comes before the [ of a subscript (or what's in a list, if it's a keyword)
    before_subscript_regex = lazy_compile_regex(r"(\w+|[)\]}$." + unwrapper + r"])[ \t\x0c]*\Z")
    lazy_list_start_regex = lazy_compile_regex(r"\(\|(?![)>?]|\*[>?*])")

    # what a statement lambda with a comma in it can be in, what the comma looks like it separates, and, where that can have
    #  names, what a name after the comma looks like it's for
    stmt_lambdef_places = {
        "call": ("a call's arguments", "the call's arguments", "a keyword argument to the call"),
        "params": ("a parameter's default", "the parameters", "another parameter"),
        "tuple": ("a tuple", "the tuple's items", "another item"),
        "list": ("a list", "the list's items", None),
        "lazy list": ("a lazy list", "the lazy list's items", None),
        "set": ("a set", "the set's items", None),
        "dict": ("a dictionary", "the dictionary's items", None),
        "subscript": ("a subscript", "the subscript's items", None),
    }

    def separators(self, text, start, end):
        """Yield what the separator_regex finds in text[start:end], other than brackets, what's inside of them, and the parameters
        of lambdas, and where what comes after it starts."""
        depth = 0
        in_lambda_params = 0
        for match in self.separator_regex.finditer(text, start, end):
            tok = match.group()
            if tok in ("(", "[", "{"):
                depth += 1
            elif tok in (")", "]", "}"):
                depth -= 1
            elif depth == 0:
                if tok in ("lambda", "\u03bb"):
                    in_lambda_params += 1
                elif not in_lambda_params:
                    yield tok, match.end()
                elif tok == ":":
                    in_lambda_params -= 1

    def stmt_lambdef_place(self, original, loc):
        """Get which of the stmt_lambdef_places the statement lambda at loc in original is in, or None if there's nothing there
        that shows that it's in one of them."""
        # find the bracket that it's in, or, if it isn't in one, where the statement that it's in starts
        depth = 0
        open_index = start = None
        for i in range(loc - 1, max(-1, loc - 1 - max_call_arg_lookbehind), -1):
            c = original[i]
            if c in ")]}":
                depth += 1
            elif c in "([{":
                if depth == 0:
                    open_index = i
                    start = i + 1
                    break
                depth -= 1
            elif depth == 0 and c in (openindent, closeindent, "\n"):
                if start is None:
                    start = i + 1
                if c != "\n":
                    break
            if i == 0 and start is None:
                start = 0
        if start is None:
            return None

        bracket = None if open_index is None else original[open_index]
        before = "" if open_index is None else original[max(0, open_index - max_name_lookbehind):open_index]
        if bracket == "(":
            if self.before_params_regex.search(before):
                return "params"
            if self.is_call_paren(original, open_index):
                return "call"
            if self.lazy_list_start_regex.match(original, open_index):
                return "lazy list"
        elif bracket == "[":
            before_match = self.before_subscript_regex.search(before)
            return "subscript" if before_match and before_match.group(1) not in keyword_vars else "list"
        # (a comma before an = is between the things that a tuple gets assigned to)
        last_separator = None
        for tok, _ in self.separators(original, start, loc):
            if tok in (",", ":", ";"):
                last_separator = tok
        if bracket == "{":
            return "dict" if last_separator == ":" else "set"
        # (in parentheses, a name and an = are the start of a tuple with named items)
        return "tuple" if last_separator == "," or bracket == "(" and self.kwarg_after_regex.match(original, start) else None

    def check_stmt_lambdef_commas(self, original, loc, end_loc, is_expr):
        """Warn if the last statement of the statement lambda in original[loc:end_loc], which is just an expression if is_expr, has
        a comma in it, outside of any brackets, that looks like it separates the lambda from something else, as in
        'f(def (x) => x, y)', where the lambda returns a tuple and is the only argument, or 'f(def (x) => x, key=y)', where it
        assigns to x and key."""
        name_after = None
        in_value = is_expr
        # (whether what comes after a comma is nothing or another statement lambda, so that the comma looks like it separates
        #  the items of a tuple even if there's nothing else that shows that there is one)
        in_tuple = False
        has_comma = has_targets = False
        for tok, i in self.separators(original, self.stmt_lambdef_start_regex.match(original, loc).end(), end_loc):
            # (any commas after another statement lambda are in that one)
            if tok == "def":
                break
            elif tok == ";":
                name_after = None
                in_value = is_expr
                in_tuple = has_comma = has_targets = False
            # (assigning to several things, as in a, b = b, a, is what the commas are for)
            elif tok == "=":
                in_value = not has_targets
            elif tok == ",":
                name_match = None if is_expr else self.kwarg_after_regex.match(original, i)
                if name_match:
                    name_after = name_after or name_match.group(1)
                elif not in_value:
                    has_targets = True
                else:
                    has_comma = True
                    in_tuple = in_tuple or not original[i:end_loc].strip() or self.stmt_lambdef_start_regex.match(original, i) is not None
        if name_after is None and not has_comma or self.not_after_stmt_lambdef_regex.match(original, end_loc):
            return
        place = self.stmt_lambdef_place(original, loc)
        if place is None:
            if not in_tuple:
                return
            place = "tuple"
        where, separated, named = self.stmt_lambdef_places[place]
        if name_after is not None and named is not None:
            self.strict_err_or_warn("found statement lambda in " + where + " with ', " + name_after + " = ...' after it; the comma is inside the lambda, making that part of an assignment in the lambda's body, rather than " + named + " (wrap the lambda in parentheses)", original, loc)
        elif has_comma:
            self.strict_err_or_warn(
                "found statement lambda in " + where + " with a comma in its last " + ("expression" if is_expr else "statement")
                + "; the comma is inside the lambda, making what it " + ("returns" if is_expr else "assigns") + " a tuple, rather than separating "
                + separated + " (wrap the lambda in parentheses, or the tuple if a tuple is what's intended)",
                original,
                loc,
            )

    def is_call_paren(self, text, paren_index):
        """Determine whether the ( at paren_index in text starts the arguments of a call."""
        callee_match = self.callee_end_regex.search(text, max(0, paren_index - max_name_lookbehind), paren_index)
        return callee_match is not None and callee_match.group(1) not in keyword_vars

    def uses_code_added_before(self, code):
        """Whether code, such as the body of a statement lambda, uses anything whose code gets added before the line that
        uses it.

        That includes the builders of the statement lambdas in it that close over the variables of lambdas and
        comprehensions that it's in (see handle_expr_scope_closure), whose code is only added once those are parsed, but,
        in a lambda, needs to be added inside of it (where its own variables are) all the same. So whether there are any doesn't
        depend on whether their code was already added by an attempt at parsing what this is in that went on to fail
        (which, with incremental parsing, where successes aren't cached, depends on which attempts incremental parsing
        skips by reusing their failures from an earlier parse), nor on which other names have been made (as checking
        whether each of them is in body would, since one can start with another)."""
        self.compile_add_code_before_regexes()
        for name in self.word_regex.findall(code):
            if name in self.add_code_before or name in self.lambda_builder_names:
                return True
        return any(code_name in code for code_name in self.add_code_before_nonword_names)

    def stmt_lambdef_type_checking_lambda(self, params, body):
        """Get the lambda that type checkers should see for a statement lambda with the given parameters
        that just returns body, or None if there isn't one."""
        # a lambda can't contain yield or await, the code for nested statement lambdas and such gets added before the line
        #  that uses them, a walrus can't assign to a comprehension's variables, and, while super() works in a lambda
        #  in a class body at runtime, type checkers only allow it in a def
        if (
            self.yield_or_await_regex.search(self.with_f_str_exprs(body))
            or self.super_or_class_cell_regex.search(body)
            or self.uses_code_added_before(body)
        ):
            return None
        if isinstance(params, str):
            # (a lambda can't have type annotations, but then the def already has types)
            internal_assert(params.startswith("(") and params.endswith(")"), "invalid statement lambda params", params)
            param_str = params[1:-1]
            if not all(self.plain_lambda_param_regex.match(param) for param in split_at_top_level(param_str, ",")[0]):
                return None
            return "(lambda " + param_str + ": (" + body + "))"
        # pattern-matching statement lambdas: just positional arguments that are names or sequences of names, which a
        #  comprehension can bind, as in (lambda _coconut_lambda_arg_0: [i * x for [i, x] in (_coconut_lambda_arg_0,)][0])
        matches = params[0]
        try:
            pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(matches, None)
        except CoconutDeferredSyntaxError:
            return None
        if pos_only_args or default_args or star_arg is not None or kwd_only_args or dubstar_arg is not None:
            return None
        lambda_params = []
        for_clauses = []
        bound_names = []
        for i, arg in enumerate(req_args):
            arg = unparen_match_tokens(arg)
            if "var" in arg and arg[0] != wildcard:
                lambda_params.append(arg[0])
                bound_names.append(arg[0])
                continue
            arg_name = "_coconut_lambda_arg_" + str(i)
            lambda_params.append(arg_name)
            if "var" not in arg:
                clauses = self.match_tokens_to_clauses(arg, arg_name, bound_names)
                if clauses is None:
                    return None
                for_clauses += clauses
        if len(set(bound_names)) != len(bound_names):
            return None
        if for_clauses:
            if ":=" in body:
                return None
            body = "[(" + body + ") " + " ".join(for_clauses) + "][0]"
        return "(lambda " + ", ".join(lambda_params) + ": (" + body + "))"

    def match_tokens_to_clauses(self, tokens, value, bound_names):
        """Get comprehension for clauses that bind the names that the given sequence pattern, which must just destructure
        sequences into names, binds when matching value (to the same values), or None (adding the names it binds to bound_names)."""
        if "sequence" not in tokens and "star" not in tokens:
            return None
        elems = []
        nested_clauses = []
        for group in tokens:
            if "capture" in group:
                # (a starred name in a pattern is bound to a slice of the sequence, while a starred target always gets a list,
                #  and starred targets need Python 3)
                if len(group) != 1 or "var" not in group[0] or group[0][0] != wildcard or not self.target.startswith("3"):
                    return None
                elems.append("*" + match_wildcard_target)
                continue
            if "literal" in group:
                matches = []
                for _, seq_matches in group:
                    matches.extend(seq_matches)
            elif "elem" in group:
                matches = group
            else:
                return None
            for match in matches:
                match = unparen_match_tokens(match)
                if "var" in match:
                    varname, = match
                    if varname == wildcard:
                        elems.append(match_wildcard_target)
                    else:
                        bound_names.append(varname)
                        elems.append(varname)
                else:
                    # (nested patterns get their own clauses, so that they're destructured the same way)
                    elem_name = value + "_" + str(len(elems))
                    elems.append(elem_name)
                    clauses = self.match_tokens_to_clauses(match, elem_name, bound_names)
                    if clauses is None:
                        return None
                    nested_clauses += clauses
        # (only when value is iterable, so that it just doesn't match when nothing gives it a type, as when it's an object)
        return ["for [" + ", ".join(elems) + "] in ((" + value + ",) if _coconut.isinstance(" + value + ", _coconut.abc.Iterable) else ())"] + nested_clauses

    def simple_assert_stmt_handle(self, tokens):
        """Add a more informative error message to asserts of simple comparisons.

        Compiles assert <left> <op> <right> into
            assert <left> <op> <right>, _coconut_assert_msg("<left> <op> <right>", "<left>", <left>, ...)
        where only operands that aren't literals are shown. Since the operands
        are just names, attributes, and constant subscripts, re-evaluating them
        on failure is safe (and since the condition is left unchanged, type
        checkers can still narrow based on it)."""
        left, op, right = tokens
        expr = left[0] + " " + op + " " + right[0]
        shown_operands = []
        for operand in (left, right):
            if "ref" in operand and operand[0] not in shown_operands:
                shown_operands.append(operand[0])
        if not shown_operands:
            return "assert " + expr
        msg_args = [self.wrap_str_of(self.reformat(expr, ignore_errors=True))]
        for operand in shown_operands:
            msg_args += [self.wrap_str_of(self.reformat(operand, ignore_errors=True)), operand]
        return "assert " + expr + ", _coconut_assert_msg(" + ", ".join(msg_args) + ")"

    def match_comp_for_handle(self, original, loc, tokens):
        """Build a pattern-matching comprehension for clause
        (#887, which ad4mf06 first worked on in #901).

        Compiles [async] [match] for <pattern> in <iterable> into
            [async] for <item> in <iterable> for (<bound names>,) in (<match func>(<item>),)
        such that the names bound by the pattern become normal comprehension
        variables usable in the result and in any subsequent clauses."""
        clause, rest = tokens
        if len(clause) == 3:
            async_kwd, matches, iterable = clause
            self.internal_assert(async_kwd == "async", original, loc, "invalid async match comprehension tokens", tokens)
            if self.target_info < (3, 6):
                return self.raise_or_wrap_error(
                    CoconutTargetError,
                    "found Python 3.6 async comprehension",
                    original,
                    loc,
                    target="36",
                )
            for_kwd = "async for "
        else:
            matches, iterable = clause
            for_kwd = "for "

        # (what the function compiles to depends on the lambdas and comprehensions it's in; see loc_in_context)
        loc_in_context = self.loc_in_context(loc)
        func_name = self.get_temp_var("match_comp", loc_in_context)
        item_var = self.get_temp_var("match_comp_item", loc_in_context)
        check_var = self.get_temp_var("match_check", loc_in_context)

        bound_names = []
        matcher = self.get_matcher(original, loc, check_var, name_list=bound_names)
        matcher.outer_params = []
        matcher.match(matches, item_var)

        # type checkers only infer what an unannotated function returns from the argument it's called with when
        #  the function is simple enough, which the matching code often isn't, so if Python's match statement
        #  can bind all of the pattern's names, that is all that they get to see of the match function
        shadow_stmts, shadow_names = matcher.type_checking_shadow_stmts()
        only_show_shadow = bool(shadow_stmts) and set(bound_names) <= set(shadow_names)
        matcher.include_type_checking_shadow = not only_show_shadow

        match_code = matcher.build()
        pattern_code = "\n".join([match_code] + [expr for _, _, expr in matcher.outer_params])
        disallow_yield_and_await(self.with_f_str_exprs(pattern_code), loc, "a comprehension's pattern", "patterns in expressions are matched in a function of their own")
        match_error = self.pattern_error(original, loc, item_var, check_var)

        # the names bound by the pattern become comprehension variables; also, other names
        #  in the pattern (e.g. the 'Pair' in 'Pair(a, b)') might have been spuriously recorded
        #  as comprehension variables by trying to parse the pattern as a normal for target
        expr_setnames_context = self.current_parsing_context("expr_setnames")
        if expr_setnames_context is not None:
            expr_setnames_context["new_names"] -= set(iter_identifiers(matches)) - set(bound_names)
            expr_setnames_context["new_names"] |= set(bound_names)

        if bound_names:
            bound_tuple = tuple_str_of(bound_names)
            unpack = bound_tuple
        else:
            bound_tuple = "None"
            unpack = self.get_temp_var("match_comp_dummy", loc_in_context)

        def get_func_code(returned):
            """Get the definition of the match function, which returns the given code."""
            funcdef = handle_indentation(
                """
def {func_name}({params}):
    if TYPE_CHECKING:
        {shadow_stmts}
    else:
        {match_code}
        {match_error}
    return {returned}
                """ if only_show_shadow else """
def {func_name}({params}):
    {match_code}
    {match_error}
    return {returned}
                """,
                add_newline=True,
            ).format(
                func_name=func_name,
                params=", ".join([item_var] + [
                    param + "=" + make_lambda(expr, ", ".join(names)) for param, names, expr in matcher.outer_params
                ]),
                shadow_stmts=shadow_stmts.rstrip(),
                match_code=match_code,
                match_error=match_error,
                returned=returned,
            )

            return self.decoratable_funcdef_stmt_handle(original, loc, [funcdef], is_stmt_lambda=True)

        # the match function only needs to evaluate the pattern (the result expression and any other clauses stay in the
        #  comprehension), and what it has to close over is only known once those are parsed (see close_over_comp_names)
        define_func = self.match_func_definer("match_comp", func_name, loc)
        define_func(get_func_code(bound_tuple))
        unsure_names = [name for name in bound_names if name not in matcher.definite_names()]
        item_clause = for_kwd + item_var + " in "
        self.match_comp_funcs[func_name] = get_func_code, define_func, bound_names, unsure_names, item_clause

        out = item_clause + iterable + " for " + unpack + " in (" + func_name + "(" + item_var + "),)"
        if rest:
            out += " " + rest
        return out

    def in_class_expr(self):
        """Whether what's being parsed is directly in a class body, or in a lambda or comprehension there."""
        return self.current_parsing_context("class") is not None and not self.in_method

    def match_func_definer(self, kind, func_name, loc):
        """Get a function that has the definition of the function with the given name, which matches a pattern in an expression at
        loc, go before the statement that the expression is in.

        If it's also given parameters, and the arguments for them, the function is instead built by a function with those
        parameters, which is called with those arguments wherever func_name is used. That's how the function can use the
        variables of the lambdas and comprehensions that it's used in, which it isn't defined inside of."""
        loc_in_context = self.loc_in_context(loc)
        in_class_body = self.in_class_expr()
        in_function = bool(self.parsing_context["func"])

        def define_func(func_code, params=(), args=()):
            """Define the function with the given code (see match_func_definer)."""
            self.match_func_code[func_name] = func_code
            code, ref = func_code, func_name
            if params:
                ref = self.get_temp_var(kind + "_builder", loc_in_context)
                code = handle_indentation(
                    """
def {builder_name}({params}):
    {func_code}
    return {func_name}
                    """,
                    add_newline=True,
                ).format(
                    builder_name=ref,
                    params=", ".join(params),
                    func_code=func_code.rstrip("\n"),
                    func_name=func_name,
                )
            if in_class_body:
                code, ref = self.def_for_class_lambda(kind, ref, code, loc_in_context, in_function)
            if params:
                ref += "(" + ", ".join(args) + ")"
            self.add_code_before[func_name] = code
            if ref != func_name:
                self.add_code_before_replacements[func_name] = ref
            else:
                self.add_code_before_replacements.pop(func_name, None)
        return define_func

    def matches_test_handle(self, original, loc, tokens):
        """Process <item> [not] matches <pattern> boolean pattern tests (#253).

        Compiles <item> matches <pattern> into
            <match func>(<item>)
        where <match func> is defined before the statement as
            def <match func>(<match to>):
                <match code>
                return <match check>
        such that the names bound by the pattern stay local to <match func>
        (which takes those that the pattern uses before it binds them as arguments).
        If the pattern uses any lambda parameters or comprehension variables,
        <match func> is instead built by a function that takes them as arguments."""
        item, matches_kwd, pattern = tokens
        if matches_kwd == "matches":
            negate = False
        elif matches_kwd == "not matches":
            negate = True
        else:
            raise CoconutInternalException("invalid matches keyword", matches_kwd)
        self.check_none_coalesce_operands(original, [item])

        # a test with a pattern that always matches is always True, which is almost certainly a mistake
        try:
            irrefutable = is_any(pattern_coverage(pattern, self.data_type_fields))
        except Unanalyzable:
            irrefutable = False
        if irrefutable:
            result = "False" if negate else "True"
            if "var" in pattern and pattern[0] != wildcard:
                msg = (
                    "'{matches_kwd} {name}' is always {result}, since a bare name in a pattern matches anything (and assigns to it);"
                    " to check for equality with {name}, use '{matches_kwd} =={name}', or to check that the value is an instance of {name}, use '{matches_kwd} {name}()'"
                ).format(matches_kwd=matches_kwd, name=pattern[0], result=result)
            else:
                msg = "'{matches_kwd}' pattern always matches, so the test is always {result}".format(matches_kwd=matches_kwd, result=result)
            self.strict_err_or_warn(msg, original, loc, noqa_able=True)

        # (what the function compiles to depends on the lambdas and comprehensions it's in; see loc_in_context)
        loc_in_context = self.loc_in_context(loc)
        func_name = self.get_temp_var("matches", loc_in_context)
        match_to_var = self.get_temp_var("match_to", loc_in_context)
        check_var = self.get_temp_var("match_check", loc_in_context)

        matcher = self.get_matcher(original, loc, check_var)
        matcher.match(pattern, match_to_var)
        match_code = matcher.build()
        disallow_yield_and_await(self.with_f_str_exprs(match_code), loc, "a 'matches' pattern", "patterns in expressions are matched in a function of their own")

        in_class_body = self.in_class_expr()

        # if everything the pattern matches is an instance of some class, tell type checkers
        #  that the value is one if the test is True (in a type comment, so it's never evaluated)
        #  (but not in class bodies, where type checkers see the function as a method)
        match_cls = None if in_class_body else self.get_match_class_or_union(pattern)
        if match_cls is None:
            return_type = "_coconut.bool"
        else:
            return_type = "_coconut.TypeGuard[" + match_cls + "]"
        # (names that the pattern both uses for what they were before the match and binds)
        early_names = matcher.names_used_before_bound()
        type_comment = self.wrap_comment(" type: (" + ", ".join(["_coconut.typing.Any"] * (1 + len(early_names))) + ") -> " + return_type)

        funcdef = handle_indentation(
            """
def {func_name}({params}):{type_comment}
    {match_code}
    return {check_var}
            """,
            add_newline=True,
        ).format(
            func_name=func_name,
            params=", ".join([match_to_var] + early_names),
            type_comment=type_comment,
            match_code=match_code,
            check_var=check_var,
        )
        func_code = self.decoratable_funcdef_stmt_handle(original, loc, [funcdef], is_stmt_lambda=True)

        define_func = self.match_func_definer("matches", func_name, loc)
        define_func(func_code)

        # if the pattern uses names bound by any enclosing lambdas or comprehensions, the match function
        #  has to be built inside of them; we only know all of their names once they're done being parsed
        def close_over_names(enclosing_names):
            used_names = self.names_used_in_code_added_before(func_name, enclosing_names)
            define_func(func_code, used_names, used_names)

        self.when_expr_setnames_known(func_name, self.expr_setnames_contexts_out_to(None), close_over_names)

        return ("not " if negate else "") + func_name + "(" + ", ".join([item] + early_names) + ")"

    def match_func_signature(self, loc, matches):
        """Get the parameters of a function with the signature that a pattern-matching function's patterns give it, for
        type checkers to check calls to it with (see proc_funcdef), or None if they can't be written as parameters.

        Each parameter is named after the name its pattern binds the whole argument to, and its type is the class that
        everything its pattern matches is an instance of (see get_match_class_or_union), or Any. A parameter whose pattern
        doesn't bind the whole argument to a name, or that comes before one that doesn't (and so can't be passed by keyword
        either, since the arguments before it have to fill the positions before it), is positional-only."""
        # (type checkers only read annotations on targets that have them; see match_func_params_annotated)
        if not self.match_func_params_annotated():
            return None
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(matches, loc)
        any_type = "_coconut.typing.Any"

        def annotation(match):
            cls_name = self.get_match_class_or_union(match)
            # (a string, since a data type might be defined after the function)
            return any_type if cls_name is None else '"' + cls_name + '"'

        # (name, annotation, whether it has a default) for each positional parameter, where name is None if it's unnamed
        pos_params = []
        req_len = 0
        for i, arg in enumerate(pos_only_args + req_args + default_args):
            match, default = arg if has_default(arg) else (arg, None)
            names = get_match_names(match)
            if len(names) > 1:
                return None
            name = names[0] if names else None
            # (like Matcher.match_in_args_kwargs, which only lets named arguments that aren't positional-only be passed by keyword)
            if (i < len(pos_only_args) or name is None) and default is None:
                req_len = i + 1
            pos_params.append((name, annotation(match), default is not None, i < len(pos_only_args) or name is None))

        used_names = set()
        num_pos_only = 0
        for i, (name, _, _, pos_only) in enumerate(pos_params):
            if name is not None:
                if name in used_names:
                    return None
                used_names.add(name)
            if pos_only or i < req_len:
                # (a positional-only parameter can't come after one that can be passed by keyword)
                if i > num_pos_only:
                    return None
                num_pos_only += 1

        params = []
        for i, (name, typedef, has_default_value, _) in enumerate(pos_params):
            if name is None:
                name = "_coconut_match_arg_" + str(i)
            # (below 3.8, there's no '/', but type checkers treat parameters starting with '__' as positional-only)
            if i < num_pos_only and self.target_info < (3, 8):
                name = "__" + name
            params.append(name + ": " + typedef + (" = ..." if has_default_value else ""))
            if i == num_pos_only - 1 and self.target_info >= (3, 8):
                params.append("/")

        def var_name(match, default_name):
            names = get_match_names(match)
            if len(names) == 1 and names[0] not in used_names:
                used_names.add(names[0])
                return names[0]
            return default_name

        if star_arg is not None:
            params.append("*" + var_name(star_arg, match_to_args_var) + ": " + any_type)
        elif kwd_only_args:
            params.append("*")
        for match, default in kwd_only_args:
            names = get_match_names(match)
            if len(names) != 1 or names[0] in used_names:
                return None
            used_names.add(names[0])
            params.append(names[0] + ": " + annotation(match) + (" = ..." if default is not None else ""))
        if dubstar_arg is not None:
            params.append("**" + var_name(dubstar_arg, match_to_kwargs_var) + ": " + any_type)
        return ", ".join(params)

    def get_match_class_or_union(self, pattern):
        """Get a type that everything the given pattern matches is an instance of (see get_match_class),
        including a Union for or patterns of different classes, or None if there isn't one."""
        if "paren" in pattern:
            return self.get_match_class_or_union(pattern[0])
        if "or" in pattern:
            cls_names = []
            for or_pattern in pattern:
                cls_name = self.get_match_class_or_union(or_pattern)
                if cls_name is None:
                    return None
                if cls_name not in cls_names:
                    cls_names.append(cls_name)
            return cls_names[0] if len(cls_names) == 1 else "_coconut.typing.Union[" + ", ".join(cls_names) + "]"
        return get_match_class(pattern, self.data_type_fields)

    def get_parent_expr_setnames(self):
        """Get all expr_setnames in parent contexts, but not the current context."""
        expr_setname_context = self.current_parsing_context("expr_setnames")
        parent_setnames = set()
        if expr_setname_context is not None:
            parent_context = expr_setname_context["parent"]
            while parent_context:
                parent_setnames |= parent_context["new_names"]
                parent_context = parent_context["parent"]
        return parent_setnames

    def expr_setnames_contexts_out_to(self, outermost_context):
        """Get the expr_setnames contexts from the current one out to outermost_context (or all of them if it's None)."""
        contexts = []
        context = self.current_parsing_context("expr_setnames")
        while context is not None:
            contexts.append(context)
            if context is outermost_context:
                break
            context = context["parent"]
        return contexts

    def enclosing_expr_setnames(self):
        """Get the expr_setnames contexts of the enclosing lambdas and comprehensions whose variables can be seen from here,
        from the inside out (the first iterable of a comprehension and the defaults of a lambda's parameters are evaluated
        outside of it)."""
        contexts = []
        context = self.current_parsing_context("expr_setnames")
        while context is not None:
            if not context["outside"]:
                contexts.append(context)
            context = context["parent"]
        return contexts

    def when_expr_setnames_known(self, func_name, contexts, callback):
        """Call callback with the names that the given expr_setnames contexts around what's being parsed, which uses the function
        with the given name, bind, which are only known once what they're for is done being parsed. Does nothing if there
        aren't any contexts."""
        if not contexts:
            return
        succeeded_contexts = self.expr_setnames_contexts_out_to(contexts[-1])

        def setnames_callback():
            # (an attempt at parsing this that's inside of a failed attempt at parsing one of the enclosing lambdas or
            #  comprehensions doesn't count, since what it found depends on what failed, and incremental parsing skips
            #  failed attempts that it can reuse the failures of from an earlier parse)
            if not all(context["succeeded"] for context in succeeded_contexts):
                return
            # this can be parsed more than once, and the last attempt at parsing it isn't necessarily the one that's
            #  used (and names can be missing from the contexts when parts of the enclosing lambdas or comprehensions are
            #  cached from an earlier attempt), so we use the names bound by all the enclosing contexts that any
            #  successful attempt at parsing this has seen
            all_setnames = self.enclosing_setnames[func_name]
            for setnames_context in contexts:
                all_setnames |= setnames_context["new_names"] | setnames_context["namedexpr_targets"]
            callback(all_setnames)

        contexts[-1]["callbacks"].append(setnames_callback)

    def handle_expr_scope_closure(self, name, loc):
        """Extracts the definition of a name to a separate function that closes on the values that
        all the variables of the enclosing lambdas and comprehensions have where it's defined."""
        contexts = self.enclosing_expr_setnames()
        if not contexts:
            return name

        # (statement lambdas are parsed in their own function parsing context; see func_manage)
        func_context = self.current_parsing_context("func", {})
        loc_in_context = self.loc_in_context(loc)
        builder_name = self.get_temp_var("lambda_builder", loc_in_context)
        locals_var = self.get_temp_var("lambda_locals", loc_in_context)
        refs_var = self.get_temp_var("lambda_refs", loc_in_context)
        self.lambda_builder_names[builder_name] = name

        def define_builder(enclosing_names):
            names = sorted(enclosing_names)
            # that can include names that aren't actually variables of the enclosing lambdas and comprehensions
            #  (e.g. names in a pattern that the pattern doesn't bind), which is
            #  why names that aren't local where the function is defined are looked up from there instead; names
            #  that aren't bound yet there (e.g. the variables of later for clauses) are left unbound, just as they
            #  are there (the actual code for the function will automatically be added by add_code_before for name)
            builder_ref = builder_name
            builder_code = "".join(
                ["def " + builder_name + "(" + (locals_var + ", " + refs_var if names else "") + "):\n" + openindent]
                + ([
                    # (type checkers just see all of the variables as Any, without looking at the builder's
                    #  arguments, which they'd otherwise see as those of a method in a class body)
                    "if TYPE_CHECKING:\n" + openindent,
                    " = ".join(names) + " = _coconut.typing.cast(_coconut.typing.Any, None)\n" + closeindent,
                    "else:\n" + openindent,
                ] + [
                    "try: " + setname + " = " + locals_var + "[" + repr(setname) + "] if " + repr(setname) + " in " + locals_var
                    + " else " + refs_var + "()[" + str(i) + "]()\n"
                    + "except _coconut.NameError: pass\n"
                    for i, setname in enumerate(names)
                ] + [closeindent] if names else [])
                + ["return " + name + closeindent]
            )
            if func_context.get("in_class_body", False):
                builder_code, builder_ref = self.def_for_class_lambda("lambda", builder_name, builder_code, loc_in_context, in_function=func_context["in_function"])
            self.add_code_before[builder_name] = builder_code
            # locals() only has the variables of the enclosing lambdas and comprehensions that the code where
            #  it's called refers to, so we refer to all of them in the lambda used to look up non-local names
            #  (which type checkers can't be shown, since they object to the names that aren't bound yet)
            self.add_code_before_replacements[builder_name] = (
                builder_ref + "("
                + (
                    "_coconut.locals(), TYPE_CHECKING or (lambda: ("
                    + "".join("lambda: " + setname + ", " for setname in names)
                    + "))" if names else ""
                )
                + ")"
            )

        self.when_expr_setnames_known(builder_name, contexts, define_builder)
        return builder_name

    def decoratable_funcdef_stmt_handle(self, original, loc, tokens, is_async=False, is_stmt_lambda=False):
        """Wrap the given function for later processing."""
        if len(tokens) == 1:
            funcdef, = tokens
            decorators = ""
        elif len(tokens) == 2:
            decorators, funcdef = tokens
        else:
            raise CoconutInternalException("invalid function definition tokens", tokens)
        addpattern_match = self.addpattern_def_regex.match(funcdef)
        if addpattern_match:
            self.addpattern_def_locs[addpattern_match.group(1)].add(loc)
        if not decorators and not is_stmt_lambda:
            self.check_redefined_func(original, loc, funcdef)
        # determine whether the function is defined directly in a class body and whether it's inside another function
        #  (statement lambdas are also parsed in their own function parsing context)
        func_context = self.current_parsing_context("func", {})
        annotation_scope = (func_context.get("in_class_body", False), func_context.get("in_function", False))
        # functions defined directly in class bodies get lazy annotations from the class (see classdef_handle)
        if annotation_scope[0]:
            def_annotations = self.def_lazy_annotations(next(literal_lines(funcdef, True), ""))
            if def_annotations is not None:
                self.mark_class_lazy_annotations(self.annotation_closure_names(def_annotations), in_function=annotation_scope[1])
        # (the function's own scope, which is inside the scope that its decorators are run in)
        func_scope = self.current_parsing_context("scope")
        return funcwrapper + self.add_ref("func", (original, loc, decorators, funcdef, is_async, self.in_method, is_stmt_lambda, annotation_scope, func_scope)) + "\n"

    def await_expr_handle(self, original, loc, tokens):
        """Check for Python 3.5 await expression."""
        await_expr, = tokens
        # (what the guard compiles to is a comprehension, which couldn't have an await in it before Python 3.6)
        if self.target and self.target_info < (3, 6) and self.current_parsing_context("except_guard") is not None:
            raise self.make_err(
                CoconutTargetError,
                "await in the guard of an 'except' clause requires Python 3.6",
                original,
                loc,
                target="36",
            )
        if not self.target:
            raise self.make_err(
                CoconutTargetError,
                "await requires a specific target",
                original,
                loc,
                target="sys",
            )
        elif self.target_info >= (3, 5):
            return "await " + await_expr
        elif self.target_info >= (3, 3):
            # we have to wrap the yield here so it doesn't cause the function to be detected as an async generator
            return "(" + self.wrap_passthrough("yield from") + " " + await_expr + ")"
        else:
            # this yield is fine because we can detect the _coconut.asyncio_From
            return "(yield _coconut.asyncio_From(" + await_expr + "))"

    def unsafe_typedef_handle(self, original, loc, tokens):
        """Process type annotations without a comma after them."""
        # we add an empty string token to take the place of the comma,
        #  but it should be empty so we don't actually put a comma in
        return self.signature_typedef_handle(original, loc, tokens.asList() + [""])

    def wrap_code_before(self, add_code_before_list):
        """Wrap code to add before by putting it behind a TYPE_CHECKING check."""
        if not add_code_before_list:
            return ""
        return "if TYPE_CHECKING:\n" + openindent + "\n".join(add_code_before_list) + closeindent

    def wrap_typedef(self, typedef, for_py_typedef, duplicate=False, always_wrap=False, for_runtime=False):
        """Wrap a type definition in a string to defer it unless --no-wrap or __future__.annotations
        (always_wrap wraps it regardless, for code that only type checkers see, and for_runtime is for code that they don't).

        One that's just a string, which type checkers don't allow in another string, is left as it is, unless for_runtime,
        since Coconut's lazy annotations evaluate what's in the string."""
        typedef = self.rename_typevars_in_str_typedef(typedef)
        if not always_wrap and (self.no_wrap or for_py_typedef and self.target_info >= (3, 7)):
            if strwrapper in typedef:
                self.strs_in_annotations.update(self.str_ref_regex.findall(typedef))
            return typedef
        elif self.is_str_typedef(typedef) and not for_runtime:
            # (as what's in a string that this wraps never ends with a space, a string that does tells them not to evaluate it)
            if for_py_typedef and not always_wrap and self.lazy_annotations:
                text, strchar = self.get_ref("str", typedef[1:-1])
                typedef = self.wrap_str(text + " ", strchar)
            self.annotation_strs.add(typedef[1:-1])
            return typedef
        else:
            reformatted_typedef, ignore_names, add_code_before_list = self.reformat_without_adding_code_before(typedef, ignore_errors=False)
            wrapped = self.wrap_annotation_str(reformatted_typedef)
            if duplicate:
                # duplicate means that the necessary add_code_before will already have been done
                add_code_before = ""
            else:
                # since we're wrapping the typedef, also wrap the code to add before
                add_code_before = self.wrap_code_before(add_code_before_list)
            return self.add_code_before_marker_with_replacement(wrapped, add_code_before, ignore_names=ignore_names)

    def wrap_type_comment(self, typedef, is_return=False, add_newline=False):
        typedef = self.rename_typevars_in_str_typedef(typedef)
        reformatted_typedef, ignore_names, add_code_before_list = self.reformat_without_adding_code_before(typedef, ignore_errors=False)
        if is_return:
            type_comment = " type: (...) -> " + reformatted_typedef
        else:
            type_comment = " type: " + reformatted_typedef
        wrapped = self.wrap_comment(type_comment)
        if add_newline:
            wrapped += non_syntactic_newline
        # since we're wrapping the typedef, also wrap the code to add before
        add_code_before = self.wrap_code_before(add_code_before_list)
        return self.add_code_before_marker_with_replacement(wrapped, add_code_before, ignore_names=ignore_names)

    def is_str_typedef(self, typedef):
        """Determine whether the given type annotation is just a string (a forward reference)."""
        return (
            typedef.startswith(strwrapper)
            and typedef.find(unwrapper) == len(typedef) - 1
            and typedef[1:-1] not in self.f_str_exprs
            and self.get_ref(None, typedef[1:-1])[0] == "str"
        )

    def rename_typevars_in_str_typedef(self, typedef):
        """Rename any type parameters referenced in a type annotation that is just a string (a forward reference),
        since type parameters are renamed on targets that don't support them, and type checkers read those strings."""
        if not self.is_str_typedef(typedef):
            return typedef
        typevar_info = self.current_parsing_context("typevars")
        if typevar_info is None:
            return typedef
        renames = dict((name, new_name) for name, new_name in typevar_info["all_typevars"].items() if name != new_name)
        if not renames:
            return typedef
        text, strchar = self.get_ref("str", typedef[1:-1])
        new_text = re.sub(
            r"(?<![\w.])(" + "|".join(re.escape(name) for name in renames) + r")(?!\w)",
            lambda match: renames[match.group(1)],
            text,
        )
        if new_text == text:
            return typedef
        return strwrapper + self.add_ref("str", (new_text, strchar)) + unwrapper

    def check_empty_tuple_types(self, original, loc, typedefs):
        """Suggest (;) if any of the given compiled types, which are part of one in Coconut's type syntax, is a ()."""
        if any(not typedef.strip("()") for typedef in typedefs):
            self.strict_err_or_warn("'()' isn't a type (use '(;)' for the type of an empty tuple)", original, loc, noqa_able=True)

    def in_typed_signature(self, original, loc):
        """Determine whether the function signature that the annotation at loc is in has an annotation that looks like a type
        (rather than a value, which an annotation can also be), judging by whether it starts with a name that isn't called."""
        line_start = original.rfind("\n", 0, loc) + 1
        line_end = original.find("\n", loc)
        tokens = tokenize_type(original[line_start:] if line_end == -1 else original[line_start:line_end])
        matches = match_type_brackets(tokens)
        # (the parameters are what the annotation is in, or if it's that of what the function returns, what's before the ->)
        params = [
            (open_i, close_i) for open_i, close_i in matches.items()
            if tokens[open_i][1] == "(" and (
                tokens[open_i][2] < loc - line_start < tokens[close_i][2]
                or close_i + 1 < len(tokens) and tokens[close_i + 1][2] == loc - line_start
            )
        ]
        if not params:
            return False
        open_i, close_i = max(params)
        if any(tok[1] == "lambda" for tok in tokens[open_i:close_i]):
            return False
        starts = []
        i = open_i + 1
        while i < close_i:
            if tokens[i][:2] == ("op", ":") and tokens[i - 1][0] == "name":
                starts.append(i + 1)
            i = matches.get(i, i) + 1
        if tokens[close_i + 1:] and tokens[close_i + 1][1] == "->":
            starts.append(close_i + 2)
        for start in starts:
            end = type_atom_end(tokens, matches, start) if start < len(tokens) and tokens[start][0] == "name" else None
            if end is not None and not any(tok[1] == "(" for tok in tokens[start:end]):
                return True
        return False

    def signature_typedef_handle(self, original, loc, tokens):
        """Process the type annotations in the signatures of functions."""
        # (the type comes after the name of a parameter, which can have stars before it)
        typedef = tokens[0] if len(tokens) == 1 else tokens[2] if tokens[0] in ("*", "**") else tokens[1]
        if typedef == "()" and self.in_typed_signature(original, loc):
            self.check_empty_tuple_types(original, loc, [typedef])
        return self.typedef_handle(tokens)

    def typedef_handle(self, tokens):
        """Process Python 3 type annotations."""
        if len(tokens) == 1:  # return typedef
            typedef, = tokens
            if self.target.startswith("3"):
                return " -> " + self.wrap_typedef(typedef, for_py_typedef=True) + ":"
            else:
                return ":\n" + self.wrap_type_comment(typedef, is_return=True)
        else:  # argument typedef
            # (*args and **kwargs come with their stars)
            stars = ""
            if tokens[0] in ("*", "**"):
                stars, tokens = tokens[0], tokens[1:]
            if len(tokens) == 3:
                varname, typedef, comma = tokens
                default = ""
            elif len(tokens) == 4:
                varname, typedef, default, comma = tokens
            else:
                raise CoconutInternalException("invalid type annotation tokens", tokens)
            if self.target.startswith("3"):
                return stars + varname + ": " + self.wrap_typedef(typedef, for_py_typedef=True) + default + comma
            else:
                # (each typed argument goes on its own line, since some versions of MyPy apply
                #  an argument's type comment to the first argument on its line, and the stars of *args and **kwargs
                #  go on the same line as their names, since MyPy 2.5 ignores the type comment of '*\nargs')
                return non_syntactic_newline + stars + varname + default + comma + self.wrap_type_comment(typedef, add_newline=True)

    def type_checking_declaration(self, name, typedef):
        """Declare the type of the given name in a way that only type checkers see."""
        return handle_indentation(
            '''
if TYPE_CHECKING:
    {name} = {ellipsis}{comment}
            ''',
        ).format(
            name=name,
            ellipsis=self.any_type_ellipsis(),
            comment=self.wrap_type_comment(typedef),
        )

    def typed_assign_stmt_handle(self, tokens):
        """Process Python 3.6 variable type annotations."""
        if len(tokens) == 2:
            name, typedef = tokens
            value = None
        elif len(tokens) == 3:
            name, typedef, value = tokens
        else:
            raise CoconutInternalException("invalid variable type annotation tokens", tokens)

        # (only annotations of simple names are stored in __annotations__)
        stores_annotation = self.simple_name_regex.match(name) is not None

        if self.target_info >= (3, 6):
            out = name + ": " + self.wrap_typedef(typedef, for_py_typedef=True) + ("" if value is None else " = " + value)
        else:
            if name.startswith("(") and name.endswith(")"):
                name = name[1:-1]
            if value is not None:
                out = name + " = " + value + self.wrap_type_comment(typedef)
            else:
                # an annotation without a value doesn't assign anything (so, e.g., a dataclass or NamedTuple field
                #  annotated that way has no default, and self.x: int doesn't set self.x), so only type checkers
                #  see the assignment that the type comment needs
                out = self.type_checking_declaration(name, typedef)
            # (functions don't evaluate or store the annotations of their variables)
            if stores_annotation and self.annotation_scope_kind() != "function":
                out += "\n" + handle_indentation(
                    '''
if "__annotations__" not in _coconut.locals():
    __annotations__ = {{}}
__annotations__["{name}"] = {annotation}
                    ''',
                ).format(
                    name=name,
                    annotation=self.wrap_typedef(typedef, for_py_typedef=False, duplicate=True, for_runtime=True),
                )

        # backport Python 3.14's lazy annotations for classes and modules
        #  (functions don't store the annotations of their variables)
        if self.lazy_annotations and stores_annotation:
            scope_kind = self.annotation_scope_kind()
            if scope_kind == "module":
                out += "\n_coconut_lazy_annotate_namespace(_coconut.globals(), _coconut.globals())"
            elif scope_kind == "class":
                self.mark_class_lazy_annotations(
                    get_annotation_names(self.reformat(typedef, ignore_errors=True)),
                    in_function=bool(self.parsing_context["func"]),
                )
                # below 3.7, we wrap variable annotations in strings ourselves, which Python 3.14+ won't evaluate
                if self.target_info < (3, 7):
                    self.current_parsing_context("class")["lazy_string_annotations"] = True
        return out

    def mark_class_lazy_annotations(self, annotation_names, in_function):
        """Mark the current class (inside a function if in_function) as needing lazy annotations that use the given names."""
        cls_context = self.current_parsing_context("class")
        internal_assert(cls_context is not None, "lazy annotations outside of a class body")
        cls_context["lazy_annotations"] = True
        # classes inside functions can use the functions' variables in their annotations
        if in_function:
            closure_names = cls_context.setdefault("lazy_annotation_closure_names", [])
            for name in annotation_names:
                if name not in closure_names:
                    closure_names.append(name)

    def annotation_scope_kind(self):
        """Determine whether variable annotations here are in a "class" body, at "module" level, or in a "function"."""
        cls_context = self.current_parsing_context("class")
        if cls_context is not None:
            return "function" if cls_context["in_method"] else "class"
        return "function" if self.parsing_context["func"] else "module"

    def with_stmt_handle(self, tokens):
        """Process with statements."""
        withs, body = tokens
        if len(withs) == 1 or self.target_info >= (2, 7):
            return "with " + ", ".join(withs) + body
        else:
            return (
                "".join("with " + expr + ":\n" + openindent for expr in withs[:-1])
                + "with " + withs[-1] + body
                + closeindent * (len(withs) - 1)
            )

    def ellipsis_handle(self, tokens=None):
        if self.target.startswith("3"):
            return "..."
        else:
            return "_coconut.Ellipsis"

    ellipsis_handle.ignore_arguments = True

    def any_type_ellipsis(self):
        """Get an ellipsis cast to Any type."""
        return "_coconut.typing.cast(_coconut.typing.Any, {ellipsis})".format(ellipsis=self.ellipsis_handle())

    def type_checking_declarations_placeholder(self, matchers, check_var):
        """If MyPy should see declarations of the names that the given matchers, the cases of one match (or case def) whose
        check_var is check_var, bind (see type_checking_declarations), which go where the first of them would declare its
        own, have that one put a placeholder for them there instead (and the others declare none of their own), which
        fill_type_checking_declarations replaces with them once the code of all of the cases has been made (when all of
        their type checking shadows have been, which the declarations are made from), and get it (otherwise None)."""
        if len(matchers) < 2 or not self.use_mypy_types or self.target_info < (3, 10) or not any(matcher.all_names() for matcher in matchers):
            return None
        placeholder = reserved_prefix + "_names_declaration_for" + check_var
        matchers[0].names_declaration = placeholder + "\n"
        for matching in matchers[1:]:
            matching.names_declaration = ""
        return placeholder

    def fill_type_checking_declarations(self, code, placeholder, matchers, lns, same_subject, rename_in_case=None):
        """Replace the line of the given placeholder (from type_checking_declarations_placeholder, or None for no placeholder)
        in the given code with the declarations of the names that the given matchers, which all match the same thing if
        same_subject (the cases of a match, rather than those of a case def), bind, giving the code for each of them the
        corresponding line number in lns, and, if given, renaming the names in it with rename_in_case(code, index)."""
        if placeholder is None:
            return code
        declarations = type_checking_declarations(
            matchers,
            lambda case_code, i: self.mark_lines_with_ln(case_code if rename_in_case is None else rename_in_case(case_code, i), lns[i]),
            same_subject=same_subject,
        )
        ln_markers = "(?:" + re.escape(lnwrapper) + "[0-9]+" + re.escape(unwrapper) + ")*"
        placeholder_line = re.escape(placeholder) + ln_markers + "\n"
        if not declarations:
            # (if the placeholder is all that's in its if TYPE_CHECKING block, the block goes too)
            code, num_subs = re.subn(
                "if TYPE_CHECKING:" + ln_markers + "\n" + re.escape(openindent) + placeholder_line + re.escape(closeindent),
                "",
                code,
                count=1,
            )
            if num_subs:
                return code
        code, num_subs = re.subn(placeholder_line, lambda match: declarations, code, count=1)
        internal_assert(num_subs == 1, "failed to find the placeholder for the declarations of the names that a match binds", placeholder)
        return code

    def match_case_matcher(self, match_var, check_var, original, tokens):
        """Build the matcher for the given case."""
        if len(tokens) == 3:
            loc, matches, stmts = tokens
            cond = None
        elif len(tokens) == 4:
            loc, matches, cond, stmts = tokens
        else:
            raise CoconutInternalException("invalid case match tokens", tokens)
        matching = self.get_matcher(original, int(loc), check_var)
        # (the later cases, and the exhaustiveness check after them, match the same match_var)
        matching.shares_subject = True
        matching.add_fact_root(match_var)
        matching.match(matches, match_var)
        if cond:
            matching.add_guard(cond)
        return matching

    def prefiltered_match_code(self, match_code, prefilter):
        """Put match_code, the code that matches a case, after the definitions of the facts that the case shares with later
        cases, and under the condition it checks first, if any (see case_prefilters)."""
        fact_defs, cond = prefilter
        if cond is None:
            return match_code
        return fact_defs + "if TYPE_CHECKING or " + cond + ":\n" + openindent + match_code + closeindent

    def match_case_tokens(self, match_var, check_var, original, tokens, top, matching=None, prefilter=(None, None), match_out=None):
        """Build code for matching the given case (whose matcher is matching, if it's already been built, and whose out() is
        match_out, if it's already been called)."""
        if matching is None:
            matching = self.match_case_matcher(match_var, check_var, original, tokens)
        if match_out is None:
            match_out = matching.out()
        loc = int(tokens[0])
        stmts = tokens[-1]
        # the code that checks the case's pattern gets the case's line number (rather than the line number
        #  of the match/case line before it, which is what lines without line numbers would otherwise get)
        # check_var is declared as a bool, and checked with is True and is False rather than for truthiness,
        #  so that type checkers (e.g. Pyright) can tell that once one case matches, no later case runs, and
        #  that the code after the cases can only be reached through a case or the exhaustiveness check
        match_code = (
            matching.build(set_check_var=top, declare_check_var=top, set_check_var_only=True)
            + self.prefiltered_match_code(match_out, prefilter)
        )
        return (
            self.mark_lines_with_ln(match_code + "if " + check_var + " is True:\n", lineno(loc, original))
            + openindent + matching.guards_for_type_checkers() + "".join(stmts) + closeindent
        )

    def match_case_else_line(self, check_var, original, tokens, after_exclusive=False):
        """Build the line that checks that no earlier case matched before the given case (just an else if the case before it is
        exclusive; see get_match_narrowing)."""
        return self.mark_lines_with_ln("else:\n" if after_exclusive else "if " + check_var + " is False:\n", lineno(int(tokens[0]), original))

    def put_in_block(self, block, code, header, ln=None):
        """Put the given lines of code at the start of the given block of compiled code (at the start of the indented block
        after header, if it starts with that), with the given line number or else that of header, if it has one."""
        before, indent, after = block.partition(openindent) if block.startswith(header) else ("", "", block)
        ln = self.first_ln_in([before]) if ln is None else ln
        return before + indent + (code if ln is None else self.mark_lines_with_ln(code, ln)) + after

    def is_assert_never_code(self, code):
        """Whether the given compiled code is just a call to assert_never."""
        if not isinstance(code, str):
            code = "".join(code)
        content = code.lstrip(":").replace(openindent, "").replace(closeindent, "")
        content = self.ln_marker_regex.sub("", content).strip()
        return "\n" not in content and self.assert_never_call_regex.match(content) is not None

    def type_ignore_first_line(self, code):
        """Add a type: ignore comment to the assert_never call in the given compiled code."""
        if not isinstance(code, str):
            code = "".join(code)
        lines = code.split("\n")
        for i, line in enumerate(lines):
            if "assert_never(" in line:
                # (comments have to come before any line number marker)
                code_part, sep, ln_part = line.partition(lnwrapper)
                lines[i] = code_part + self.type_ignore_comment() + sep + ln_part
                break
        return "\n".join(lines)

    def check_unreachable_cases(self, original, cases, default, pattern_endpoints=None):
        """Warn about cases (or an else) that come after a case that always matches, and so can never run
        (which Python makes a syntax error). If given, pattern_endpoints has where each case's pattern (or guard)
        ends (as the location of the '=' or ':' after it); otherwise, it's found from the ':' after it."""
        for i, case in enumerate(cases):
            is_last = i == len(cases) - 1
            if is_last and default is None:
                break
            # cases with guards (which have four tokens) can always fail
            if len(case) != 3:
                continue
            case_loc, matches, _ = case
            try:
                irrefutable = is_any(pattern_coverage(matches, self.data_type_fields))
            except Unanalyzable:
                irrefutable = False
            if irrefutable:
                pattern_loc, pattern_endpoint = self.find_case_pattern(original, int(case_loc))
                if pattern_endpoints is not None:
                    pattern_endpoint = pattern_endpoints[i]
                self.strict_err_or_warn(
                    "irrefutable pattern makes the remaining {what} unreachable (Python makes this a syntax error)".format(
                        what="else" if is_last else "cases",
                    ),
                    original,
                    pattern_loc,
                    noqa_able=True,
                    endpoint=pattern_endpoint,
                )
                break

    def find_case_pattern(self, original, loc):
        """Find the start and end of the pattern of the case whose keyword ends at loc
        (or (loc, None), for the default endpoint, if the end can't be found)."""
        while loc < len(original) and original[loc] in " \t\f":
            loc += 1
        depth = 0
        for i in range(loc, len(original)):
            c = original[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif depth <= 0 and c == ":":
                return loc, i
            elif depth <= 0 and c == "\n":
                break
        return loc, None

    def irrefutable_pattern_names(self, matches):
        """Get the names that the given pattern binds if it's one that always matches just by binding names (_, a name,
        or either of those with as <name>s, in any parentheses), or None for any other pattern."""
        while "paren" in matches:
            matches, = matches
        if "var" in matches:
            name, = matches
            return [] if name == wildcard else [name]
        if "as" in matches:
            names = self.irrefutable_pattern_names(matches[0])
            if names is None:
                return None
            # (the as names come first, as in match_as, which binds even _ after an as)
            names = list(matches[1:]) + names
            # (binding the same name twice checks that the values are equal, which can fail)
            if len(set(names)) != len(names):
                return None
            return names
        return None

    def split_irrefutable_case(self, cases, default):
        """Split off a final case that has no guard, comes after other cases, and whose pattern always matches just by
        binding names (as in case _: or case other:), and so is just another way of writing an else (that first binds those
        names to the value being matched), and is compiled as one, so that the two always do exactly the same thing.
        Returns (the other cases, the tokens of the final case or None, the names it binds)."""
        if default is None and len(cases) > 1:
            last_case = cases[-1]
            if len(last_case) == 3:
                names = self.irrefutable_pattern_names(last_case[1])
                if names is not None:
                    return cases[:-1], last_case, names
        return cases, None, []

    def irrefutable_case_binding(self, original, case, names, match_var):
        """Get the code that binds the names that an irrefutable final case (from split_irrefutable_case) binds, which gets
        the case's line number, as the code that checks the pattern of any other case does."""
        return self.mark_lines_with_ln(" = ".join(names + [match_var]) + "\n", lineno(int(case[0]), original)) if names else ""

    def match_subject_reset(self, match_var):
        """Get (the name of a copy of match_var that only type checkers see, the line that sets match_var back to it).

        Each case's checks narrow match_var, to what they match or what they don't, which type checkers don't always see
        as the same as what it was (e.g. Pyright sees a tuple[int, ...] whose length was checked as a tuple[int, int] |
        tuple[int, ...] afterwards, which can't be indexed past 1, and an Any whose class was checked as a Circle | Any,
        which an exhaustiveness check sees as an unhandled Circle), so the later cases, any exhaustiveness check after them,
        and the binding of any irrefutable final case (the only code after the first case's checks that type checkers see
        use match_var) set match_var back to that copy first (see match_cases_code), which the first case makes."""
        orig_var = match_var + "_orig"
        return orig_var, match_var + " = " + orig_var

    def match_exhaustiveness_check(self, original, loc, match_var, cases, default):
        """Get type-checker-only code checking the exhaustiveness of the given match cases, for where none of them matched
        (after resetting match_var; see match_subject_reset).
        Returns (code, default), with an assert_never in default marked to not be type checked (the default, which includes the
        body of any final case that always matches, such as case _:, is never run if the match is total, so the check has to
        see what gets to it)."""
        total = self.pure
        case_patterns = [
            # (cases with guards, which have four tokens, can always fail)
            [case[1]] if len(case) == 3 else None
            for case in cases
        ]
        if default is not None:
            if not self.is_assert_never_code(default):
                # the else handles everything
                return "", default
            # match x: ... else: assert_never(x) means the match must be total (and that the check is ours)
            total = True
            default = self.type_ignore_first_line(default)
        # type: ignore on the match line ignores the type errors there, including exhaustiveness errors
        if self.has_type_ignore_comment(original, loc):
            return "", default
        ln_marker = self.wrap_loc(original, loc)
        code = exhaustiveness_tree([match_var], case_patterns, total, self.data_type_fields, self.get_temp_var, ln_marker, unmatched=True)
        if code is None:
            return "", default
        _, reset_match_var = self.match_subject_reset(match_var)
        return reset_match_var + ln_marker + "\n" + code, default

    # a line that type checkers can't get past (as the last one of a block)
    ends_block_regex = lazy_compile_regex(r"(?:return|raise|break|continue)\b")

    def may_fall_through(self, code):
        """Whether what comes after the given compiled block of code (or suite, which starts with a colon) might run after it,
        judging by its last line."""
        top_level = 1 if code.lstrip().startswith(":") else 0
        level = 0
        last_level, last_line = 0, ""
        for line in code.split("\n"):
            indent, line = split_leading_indent(line)
            level += ind_change(indent)
            if not is_blank(line) and not line.startswith((case_names_start, case_names_end)):
                last_level, last_line = level, line
            level += ind_change(line)
        return last_level != top_level or self.ends_block_regex.match(last_line) is None

    def narrow_match_item(self, item, cases, unmatched, handled, ends, unmatched_ends):
        """Get what to tell type checkers about item, the compiled expression that a match matches, for get_match_narrowing:
        (item, or None if there's nothing to say about it, and then for each case, the condition for it to be something that the
        case might match, whether anything needs to know that (which has another value at the end for unmatched), and whether
        the case's guard does, and so should only be shown to type checkers once they do)."""
        nothing = None, [None] * len(cases), [False] * (len(cases) + 1), [False] * len(cases)
        expr = narrowable_subject(item)
        if expr is None or expr.startswith(reserved_prefix):
            return nothing
        assign_regex = compile_regex(r"(?<![\w.])" + re.escape(expr) + r"[ \t]*(?:[-+*/%@&|^:]|//|\*\*|<<|>>)?=(?!=)")
        bound_names = self.names_bound_by_patterns(matches for matches, _, _ in cases)
        if (
            name_regex.match(expr).group() in bound_names
            or any(":=" in code for code in iter_strings([matches for matches, _, _ in cases]))
            or any(cond and assign_regex.search(cond) for _, cond, _ in cases)
        ):
            return nothing

        implied = []
        for i, (matches, _, _) in enumerate(cases):
            checks = implied_checks(matches)
            if checks is not None and usable_checks(checks, bound_names) == checks:
                # (some type checkers don't allow comparing it to a value that it's known not to be, as an earlier case handled it)
                checks = [check for check in checks if check[0] == "class" or not any(check in earlier_checks for earlier_checks in handled[:i])] or checks
                implied.append(implied_cond(expr, checks, self.data_type_fields))
            else:
                implied.append(None)
        if not any(implied) and not any(handled):
            return nothing

        # (strings are hidden, so any constant indexes are left out)
        expr_regex = compile_regex(r"(?<![\w.])" + re.escape(expr.split("[", 1)[0]) + r"(?!\w)")

        def uses_expr(code):
            return bool(code) and any(expr_regex.search(used_code) for used_code, _ in self.code_used_by([code]))
        assigns = any(code is not None and assign_regex.search(code) for code in [code for _, _, code in cases] + [unmatched])
        after_depends = assigns or unmatched_ends or any(ends)
        guard_uses = [uses_expr(cond) for _, cond, _ in cases]
        needs = [
            guard_uses[i] or uses_expr(code) or after_depends and not ends[i]
            for i, (_, _, code) in enumerate(cases)
        ] + [after_depends and not unmatched_ends or uses_expr(unmatched)]
        # (names that a guard assigns can also be used if it's false)
        hides_guards = [implied[i] is not None and guard_uses[i] and ":=" not in cond for i, (_, cond, _) in enumerate(cases)]
        return expr, implied, needs, hides_guards

    def names_bound_by_patterns(self, patterns):
        """Get the names that any of the given patterns might bind."""
        return set(name for matches in patterns for name in get_all_match_names(matches))

    def get_match_narrowing(self, item, cases, unmatched, match_var=None, default_binds=False, has_check=False):
        """Work out what to tell type checkers about what a match statement (or match expression, match ... in statement, or
        destructuring statement) matches where they could tell that from an equivalent Python match: about item, the compiled
        expression that it matches, which they don't narrow, since the compiled code only checks a copy of it, and about
        match_var, that copy, if it can have more than one case, since each one after the first sets it back to what it was (see
        match_subject_reset), which includes whatever the cases before it handle. Returns a MatchNarrowing.

        cases has the (pattern, guard or None, code) of each case, and unmatched is the code that runs if none of them match,
        where None for either code means that it's just what comes after the statement. default_binds is whether unmatched binds
        names to match_var, and has_check is whether an exhaustiveness check comes before it.

        What a case matched only gets asserted where that makes a difference (since the case or its guard uses item, or since
        the code after the match only runs after some of the cases, or after some of them assign to it). If the code after the
        match can run after such a case, then type checkers, which can't tell that check_var is still True there, would think
        that the later cases could too, with item still narrowed (which for an Any makes it a Circle | Any, which can't be used
        as an Any), so those have to go in an else instead (see MatchNarrowing.exclusive). item never gets assigned what it was
        before, since that would keep type checkers from narrowing it in lambdas, and could make it a local variable.

        They also have to if every way to get to the code after the match assigns the same name, since type checkers would
        otherwise think that it might not have been assigned."""
        narrowing = MatchNarrowing(len(cases))
        # (what has a where block is hidden)
        cases = [(matches, cond, None if code is None else self.unhide_code("".join(code))[0]) for matches, cond, code in cases]
        unmatched = None if unmatched is None else self.unhide_code("".join(unmatched))[0]
        bound_names = self.names_bound_by_patterns(matches for matches, _, _ in cases)
        handled = [
            [] if cond else usable_checks(handled_checks(matches, self.data_type_fields), bound_names)
            for matches, cond, _ in cases
        ]
        ends = [code is not None and not self.may_fall_through(code) for _, _, code in cases]
        unmatched_ends = unmatched is not None and not self.may_fall_through(unmatched)
        expr, implied, needs, hides_guards = self.narrow_match_item(item, cases, unmatched, handled, ends, unmatched_ends)

        all_code = [code for _, _, code in cases if code is not None] + ([] if unmatched is None else [unmatched])
        # (which only matters for the cases that don't end what they're in)
        max_depth = 0 if all(ends) else max(max_indentation(self.with_raw_funcdefs(code)) for code in all_code)

        def depth_after(i, depth):
            """How deeply nested what comes after the given case is if it goes in an else, given how deeply nested the case is."""
            return depth + (1 if i == 0 or narrowing.exclusive[i - 1] else 2)
        all_exclusive = False
        if match_var is not None and (unmatched is not None or has_check):
            names_assigned = [assigned_names(code) for code, code_ends in zip(all_code, ends + [unmatched_ends]) if not code_ends]
            if names_assigned and set.intersection(*names_assigned):
                depth = 0
                for i, case_ends in enumerate(ends):
                    if not case_ends:
                        depth = depth_after(i, depth)
                        narrowing.exclusive[i] = True
                all_exclusive = depth + max_depth <= max_match_nesting
                if not all_exclusive:
                    narrowing.exclusive = [False] * len(cases)

        depth = 0
        # what the earlier cases handle, how much of that type checkers have been told that item isn't, whether we know that
        #  item is still what they matched, and whether the code after an earlier case can also get to the next one, as far as
        #  type checkers know (so that they'd forget what they were only told if the earlier case didn't match)
        excluded = []
        num_told = 0
        knows_item = expr is not None
        rejoins = False
        for i, (matches, _, code) in enumerate(cases + [(None, None, unmatched)]):
            is_unmatched = i == len(cases)
            told_before = num_told
            conds = []
            if knows_item and needs[i]:
                conds.append(excluded_cond(expr, excluded[num_told:]))
                num_told = len(excluded)
            if default_binds if is_unmatched else get_all_match_names(matches) and adds_to_checks(matches, excluded):
                conds.append(excluded_cond(match_var, excluded))
            before = " and ".join(cond for cond in conds if cond) or None
            if is_unmatched:
                narrowing.unmatched = before
                break
            narrowing.before[i] = before

            can_narrow = needs[i]
            if needs[i] and not ends[i] and not all_exclusive:
                new_depth = depth_after(i, depth)
                narrowing.exclusive[i] = new_depth + max_depth <= max_match_nesting
                if narrowing.exclusive[i]:
                    depth = new_depth
                else:
                    can_narrow = knows_item = False
            if can_narrow:
                narrowing.matched[i] = implied[i]
                narrowing.hides_guards[i] = hides_guards[i]
            # (if either is exclusive, then what comes after this case goes in the same block as it; see match_cases_code)
            if rejoins and not narrowing.exclusive[i] and not narrowing.exclusive[i - 1]:
                num_told = told_before
            else:
                rejoins = not ends[i] and not narrowing.exclusive[i]
            excluded += [check for check in handled[i] if check not in excluded]
        return narrowing

    def match_cases_code(self, original, loc, item, match_var, check_var, cases, exhaustiveness_code, default, default_code, irrefutable_case=None, bound_names=(), where_names=()):
        """Build the code for all the given cases, which match item, with the given exhaustiveness check code after them, and
        then default_code, which checks that none of them matched itself (unless they all return), and whose body is default
        (or None for no default_code). If default comes from an irrefutable final case, irrefutable_case is that case, and
        bound_names has the names that default starts by binding to match_var. See with_case_names for where_names."""
        matchers = [self.match_case_matcher(match_var, check_var, original, case) for case in cases]
        orig_var, reset_match_var = self.match_subject_reset(match_var)
        # (where there's an exhaustiveness check, it resets match_var, and then narrows it to what's left)
        default_binds = bool(bound_names) and not exhaustiveness_code
        if exhaustiveness_code or default_binds or len(matchers) > 1:
            matchers[0].type_checking_setup.append(orig_var + " = " + match_var)
        narrowing = self.get_match_narrowing(
            item,
            [(case[1], case[2] if len(case) == 4 else None, case[-1]) for case in cases],
            default,
            match_var,
            default_binds,
            bool(exhaustiveness_code),
        )
        for i, matching in enumerate(matchers):
            matching.subject_check = narrowing.matched[i]
            matching.hides_guards = narrowing.hides_guards[i]
            if i > 0:
                matching.type_checking_setup.append(reset_match_var)
            matching.type_checking_setup += narrowing_lines(narrowing.before[i])
        prefilters = case_prefilters(matchers, lambda: self.get_temp_var("case_fact"))
        declarations_placeholder = self.type_checking_declarations_placeholder(matchers, check_var)
        match_outs = [matching.out() for matching in matchers]
        out = ""
        closes = ""
        for i, (case, matching, prefilter, match_out) in enumerate(zip(cases, matchers, prefilters, match_outs)):
            case_code = self.with_case_names(
                self.match_case_tokens(match_var, check_var, original, case, i == 0, matching, prefilter, match_out),
                matching.all_names() if where_names else (),
                where_names,
            )
            if i == 0:
                out += case_code
            else:
                out += self.match_case_else_line(check_var, original, case, narrowing.exclusive[i - 1]) + openindent + case_code
                # (what only runs if this case doesn't match has to go in the same block)
                if narrowing.exclusive[i - 1] or narrowing.exclusive[i]:
                    closes += closeindent
                else:
                    out += closeindent
        out = self.fill_type_checking_declarations(
            out,
            declarations_placeholder,
            matchers,
            [lineno(int(case[0]), original) for case in cases],
            same_subject=True,
        )

        # what goes where none of the cases matched
        ln_marker = self.wrap_loc(original, loc)
        default_header = "if " + check_var + " is False"
        checks_code = exhaustiveness_code
        unmatched_lines = narrowing_lines(narrowing.unmatched)
        if default_code and not exhaustiveness_code:
            if default_binds:
                # (MyPy gives a name the type of the first thing it's assigned, which it then can't be assigned anything else
                #  after this match, so any names that no other case binds get assigned match_var before it's narrowed as well)
                other_names = self.names_bound_by_patterns(case[1] for case in cases)
                new_names = [name for name in bound_names if name not in other_names] if unmatched_lines else []
                unmatched_lines.insert(0, " = ".join(new_names + [reset_match_var]))
            default_code = self.put_in_block(
                default_code,
                type_checking_block(unmatched_lines),
                default_header,
                lineno(int(irrefutable_case[0]), original) if default_binds else None,
            )
        else:
            # (after the exhaustiveness check, which nothing gets past if there's nothing left)
            checks_code += "".join(line + ln_marker + "\n" for line in unmatched_lines)
        exclusive = narrowing.exclusive[-1]
        if exclusive and default_code and not checks_code:
            default_code = "else" + assert_remove_prefix(default_code, default_header)
        default_code = self.with_case_names(default_code, bound_names, where_names)
        if checks_code:
            out += (
                ("else" if exclusive else default_header) + ":" + ln_marker + "\n" + openindent
                + "if TYPE_CHECKING:" + ln_marker + "\n" + openindent + checks_code + closeindent
            )
            if not exclusive:
                out += closeindent
            out = self.back_to_last_line_number(out, original, loc) + default_code
            if exclusive:
                out += closeindent
        else:
            out += default_code
        return out + closes

    def with_case_names(self, case_code, bound_names, where_names):
        """Mark the code of a case of a match expression with those of the names its pattern binds that are also in where_names,
        the names that the where blocks for it and for the match expressions that it's in bind (for separate_case_names)."""
        names = [name for name in bound_names if name in where_names]
        if not names:
            return case_code
        return case_names_start + " " + " ".join(names) + "\n" + case_code + case_names_end + "\n"

    def cases_stmt_handle(self, original, loc, tokens):
        """Process case blocks."""
        if len(tokens) == 3:
            block_kwd, item, cases = tokens
            default = None
        elif len(tokens) == 4:
            block_kwd, item, cases, default = tokens
        else:
            raise CoconutInternalException("invalid case tokens", tokens)

        # (pointing at just the keyword)
        kwd_match = compile_regex(r"\b" + block_kwd + r"\b").search(original, loc)
        kwd_loc, kwd_endpoint = kwd_match.span() if kwd_match else (loc, None)
        if block_kwd == "case":
            self.strict_err_or_warn(
                "deprecated case keyword at top level in case ...: match ...: block (use Python 3.10 match ...: case ...: syntax instead)",
                original,
                kwd_loc,
                endpoint=kwd_endpoint,
                noqa_able=True,
            )
        elif block_kwd == "cases":
            self.syntax_warning(
                "deprecated cases keyword at top level in cases ...: match ...: block (use Python 3.10 match ...: case ...: syntax instead)",
                original,
                kwd_loc,
                endpoint=kwd_endpoint,
            )
        else:
            self.internal_assert(block_kwd == "match", original, loc, "invalid case statement keyword", block_kwd)

        self.check_unreachable_cases(original, cases, default)
        cases, irrefutable_case, bound_names = self.split_irrefutable_case(cases, default)
        if irrefutable_case is not None:
            default = "".join(irrefutable_case[-1])

        check_var = self.get_temp_var("case_match_check", loc)
        match_var = self.get_temp_var("case_match_to", loc)

        # (the exhaustiveness check gets the body of an irrefutable final case without the name it binds,
        #  so that case other: assert_never(other) works the same way as case _: assert_never(x))
        exhaustiveness_code, default = self.match_exhaustiveness_check(original, loc, match_var, cases, default)
        if irrefutable_case is not None:
            # (the check of whether no earlier case matched gets the case's line number, as it does for any other case)
            default = (
                self.mark_lines_with_ln(":\n", lineno(int(irrefutable_case[0]), original))
                + openindent + self.irrefutable_case_binding(original, irrefutable_case, bound_names, match_var) + default + closeindent
            )
        return (
            match_var + " = " + assignable_namedexpr(item) + "\n"
            + self.match_cases_code(
                original, loc, item, match_var, check_var, cases, exhaustiveness_code,
                default, "" if default is None else "if " + check_var + " is False" + default,
                irrefutable_case, bound_names,
            )
        )

    def split_match_expr_body(self, original, body, set_result, where_names):
        """Split the body of a match expression case into (stmts, result expr, newline), or, if its result is another match
        expression, (stmts and all the code for that, None, None). See match_expr_handle for set_result and where_names."""
        if "block" in body:
            stmts = "".join(body[0])
            result_toks = body[1:]
        elif "expr" in body:
            stmts = ""
            result_toks = body
        else:
            raise CoconutInternalException("invalid match expression body tokens", body)
        if len(result_toks) == 1:
            nested_loc, nested_toks = result_toks[0][0], result_toks[0][1:]
            return stmts + self.match_expr_handle(original, int(nested_loc), set_result, nested_toks, where_names), None, None
        result, end = result_toks
        return stmts, result, end

    # (the ':' of a deprecated 'else:' in a match expression, after the 'else')
    match_expr_else_colon_regex = lazy_compile_regex(r"else[ \t]*:")

    def match_expr_case_bodies(self, original, cases, default):
        """Get (the cases, with the body of each in place of its '=' or ':' and body, the location of each one's '=' or ':',
        the body of the else, or None) from the tokens of the cases and else of a match expression, warning about the
        deprecated 'case <pattern>: <result>' and 'else: <result>' (an error with --strict)."""
        new_cases = []
        sep_locs = []
        for case in cases:
            sep_body = case[-1]
            if "equals" in sep_body:
                sep_loc, body = sep_body
            elif "colon" in sep_body:
                sep_loc, body = sep_body
                colon_loc = int(sep_loc)
                self.strict_err_or_warn(
                    "'case <pattern>: <result>' in a match expression is deprecated and will be removed in Coconut v4"
                    + " (use 'case <pattern> = <result>' instead, which 'coconut --format' does for you)",
                    original,
                    colon_loc,
                    noqa_able=True,
                    endpoint=colon_loc + 1,
                    suggestion=(":", " ="),
                )
            else:
                raise CoconutInternalException("invalid match expression case tokens", case)
            new_cases.append(list(case[:-1]) + [body])
            sep_locs.append(int(sep_loc))
        if default is not None:
            if "else" not in default:
                raise CoconutInternalException("invalid match expression else tokens", default)
            else_loc, default = default
            else_loc = int(else_loc)
            else_match = self.match_expr_else_colon_regex.match(original, else_loc)
            self.strict_err_or_warn(
                "'else: <result>' in a match expression is deprecated and will be removed in Coconut v4"
                + " (use a final 'case _ = <result>' instead, which 'coconut --format' does for you)",
                original,
                else_loc,
                noqa_able=True,
                endpoint=else_loc + len("else"),
                suggestion=(else_match.group(0), "case _ =") if else_match else None,
            )
        return new_cases, sep_locs, default

    def split_match_expr_tokens(self, tokens):
        """Split the tokens of a match expression into (item, cases, else or None, where or None)."""
        item, cases = tokens[:2]
        default = where = None
        for toks in tokens[2:]:
            if "where" in toks:
                where = toks
            else:
                default = toks
        return item, cases, default, where

    def nested_match_exprs(self, tokens):
        """Get the tokens of all the match expressions that are the results of cases in the match expression with the given tokens."""
        _, cases, default, _ = self.split_match_expr_tokens(tokens)
        nested = []
        for _, body in [case[-1] for case in cases] + ([] if default is None else [default]):
            # (see split_match_expr_body)
            if len(body) == ("block" in body) + 1:
                nested.append(body[-1][1:])
                nested += self.nested_match_exprs(nested[-1])
        return nested

    def match_expr_handle(self, original, loc, set_result, tokens, outer_where_names=None, first_stmt="", final_stmt=""):
        """Compile a match expression into a case block that does set_result (an assignment or a return) on the result of whichever
        case matches, after first_stmt and followed by final_stmt. If it's the result of a case of another match expression, outer_where_names
        are the names that the where blocks of the match expressions that it's in bind."""
        item, cases, default, where = self.split_match_expr_tokens(tokens)
        nested = outer_where_names is not None
        where_names = (outer_where_names or ()) + (() if where is None else tuple(where[0].split()))
        returns = set_result == "return "
        cases, sep_locs, default = self.match_expr_case_bodies(original, cases, default)
        self.check_unreachable_cases(original, cases, default, pattern_endpoints=sep_locs)
        cases, irrefutable_case, bound_names = self.split_irrefutable_case(cases, default)
        if irrefutable_case is not None:
            default = irrefutable_case[-1]

        bodies = [self.split_match_expr_body(original, case[-1], set_result, where_names) for case in cases]
        # the exhaustiveness check gets the default without set_result, so that it can recognize a bare assert_never
        default_body = None if default is None else self.split_match_expr_body(original, default, set_result, where_names)
        raw_default = None if default is None else default_body[0] + (default_body[1] or "")

        check_var = self.get_temp_var("case_match_check", loc)
        match_var = self.get_temp_var("case_match_to", loc)
        exhaustiveness_code, raw_default = self.match_exhaustiveness_check(original, loc, match_var, cases, raw_default)

        def set_result_in(body, raw_body=None):
            """Add set_result to the given body, where raw_body is the body as possibly changed by the exhaustiveness check."""
            stmts, result, end = body
            # the code for another match expression already does set_result
            if result is None:
                return stmts
            # the exhaustiveness check only ever changes a bare assert_never result (by adding a type: ignore comment)
            new_result = result if raw_body is None else raw_body[len(stmts):]
            # handle return *a, b the same way normal returns do (except around a type: ignore comment)
            if returns and new_result == result:
                new_result = self.new_testlist_star_expr_handle([result])
            # (end goes after any type: ignore comment, since end can include comments)
            return stmts + set_result + new_result + end

        cases = [
            list(case[:-1]) + [set_result_in(body)]
            for case, body in zip(cases, bodies)
        ]
        first_line = match_var + " = " + assignable_namedexpr(item) + "\n"
        # (if there's code before this that isn't on the lines before it)
        if nested or where is not None or first_stmt:
            first_line = self.mark_lines_with_ln(first_line, lineno(loc, original))

        # every case that matches either returns or assigns, so if we
        #  return, we only get past the cases when nothing has matched
        if default is not None:
            default_code = set_result_in(default_body, raw_default)
            if irrefutable_case is not None:
                default_code = self.irrefutable_case_binding(original, irrefutable_case, bound_names, match_var) + default_code
            default = default_code
            if not returns:
                default_code = "if " + check_var + " is False:\n" + openindent + default_code + closeindent
        else:
            # (the error comes after the match expression, but should point to its first line)
            default = "raise"
            default_code = self.pattern_error(original, loc, match_var, None if returns else check_var, ln_marker=self.wrap_loc(original, loc))
        out = first_line + self.match_cases_code(
            original, loc, item, match_var, check_var, cases, exhaustiveness_code,
            default, default_code,
            irrefutable_case, bound_names, where_names,
        )
        if default == "raise":
            out = self.back_to_last_line_number(out, original, loc)

        if first_stmt:
            first_stmt = self.mark_lines_with_ln(first_stmt, lineno(loc, original))
        if final_stmt:
            final_stmt = self.back_to_last_line_number(self.mark_lines_with_ln(final_stmt, lineno(loc, original)), original, loc, code_before=out)
        if where is not None:
            where_init = "".join(where[1:])
            out = self.back_to_last_line_number(out, original, loc, code_before=where_init)
            return first_stmt + self.add_where_block(original, loc, where[0].split(), where_init, final_stmt, value_code=out)
        return first_stmt + out + final_stmt

    def back_to_last_line_number(self, code, original, loc, code_before=""):
        """Add a line after the given code that goes back to its last line number (including that of code_before, which comes before it).

        Lines without line numbers get the line after the last line number before them,
        so this is needed after any code that ends with an earlier line number than it started with
        (e.g. one that points to the first line of a multi-line statement)."""
        last_ln = self.last_ln_in(code_before + code, lineno(loc, original))
        return code + self.wrap_line_number(last_ln) + "\n"

    def assign_match_expr_stmt_handle(self, original, loc, tokens):
        """Process <lhs> = match <value>: ... match expressions."""
        lhs_tokens, match_tokens = tokens[0], tokens[1:]
        lhs = "".join(lhs_tokens)
        final_stmt = ""
        # the left-hand side can assign to a name that a where block also binds (but that only the match expression uses that one
        #  of), so if it uses any of those, it has to come after the match expression
        all_match_tokens = [match_tokens] + self.nested_match_exprs(match_tokens)
        where_blocks = [self.split_match_expr_tokens(toks)[-1] for toks in all_match_tokens]
        if any(where is not None and not names_in_target(self, lhs).isdisjoint(where[0].split()) for where in where_blocks):
            result_var = self.get_temp_var("match_result", loc)
            lhs, final_stmt = result_var, lhs + " = " + result_var + "\n"
        return self.match_expr_handle(original, loc, lhs + " = ", match_tokens, final_stmt=final_stmt)

    # (what in an annotation is about the variable rather than its type, which can go around its type)
    type_qualifier_regex = lazy_compile_regex(r"(?:[\w.]+\.)?(?:Final|ClassVar|InitVar)(?:\[(.*)\])?\Z", re.S)

    def with_code_before_already_added(self, code):
        """Get the given code such that any code that it needs before it, which is already there, doesn't get added again."""
        self.compile_add_code_before_regexes()
        for name, _ in self.add_code_before_in_line_order(code):
            marker = self.add_code_before_marker_with_replacement(name, "", add_spaces=False)
            self.add_code_before_already_added.add(marker)
            code = self.add_code_before_regexes[name].sub(marker, code)
        return code

    def typed_assign_match_expr_stmt_handle(self, original, loc, tokens):
        """Process <lhs>: <type> = match <value>: ... match expressions.

        The cases assign to a variable that has the given type for type checkers, so that they check each case's result
        against it, and then <lhs>: <type> = <variable> does exactly what it would for any other value (and is the only
        assignment to <lhs>, which might be Final)."""
        name, typedef = tokens[:2]
        result_var = self.get_temp_var("match_result", loc)

        result_type = typedef
        while result_type:
            qualifier_match = self.type_qualifier_regex.match(result_type)
            if not qualifier_match:
                break
            result_type = qualifier_match.group(1)
        # (without a type, as in x: Final = ..., type checkers infer it from the results)
        if not result_type:
            declaration = ""
        # (functions don't evaluate the annotations of their variables)
        elif self.target_info >= (3, 6) and self.annotation_scope_kind() == "function":
            declaration = result_var + ": " + self.wrap_typedef(result_type, for_py_typedef=True) + "\n"
        # (in a class, an annotation would make it a field of a dataclass for type checkers, which a type comment doesn't)
        else:
            # (any code that the type needs, such as the class for a &:, isn't only for type checkers here (see wrap_typedef))
            code_before = ""
            if self.no_wrap or self.target_info >= (3, 7):
                _, code_names, code_to_add = self.reformat_without_adding_code_before(result_type, ignore_errors=False)
                if code_names:
                    code_before = self.add_code_before_marker_with_replacement("", "\n".join(code_to_add), ignore_names=code_names)
                    result_type = self.with_code_before_already_added(result_type)
            declaration = self.type_checking_declaration(result_var, result_type).replace("if TYPE_CHECKING:", "if TYPE_CHECKING:" + code_before, 1) + "\n"
        if declaration:
            typedef = self.with_code_before_already_added(typedef)

        return self.match_expr_handle(
            original, loc, result_var + " = ", tokens[2:],
            first_stmt=declaration,
            final_stmt=self.typed_assign_stmt_handle([name, typedef, result_var]) + "\n",
        )

    def return_match_expr_handle(self, original, loc, tokens):
        """Process return match <value>: ... match expressions (also used for def f(...) = match <value>: ...)."""
        return self.match_expr_handle(original, loc, "return ", tokens)

    def f_str_literal_text(self, text, strchar, raw):
        """Escape the given text such that it shows up as-is in the literal part of an f-string."""
        text = text.replace("{", "{{").replace("}", "}}")
        # (raw strings can't escape anything, but in them backslashes already show up as-is)
        return text if raw else self.unraw_text(text, strchar)

    def unraw_text(self, text, strchar):
        """Get the text of a raw string as that of one that isn't, or escape the given text such that it shows up as-is."""
        return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace(strchar[0], "\\" + strchar[0])

    def compile_xonsh_substitutions(self, original, loc, code):
        """Compile the Coconut code in the @(...) Python substitutions in raw xonsh code.

        The code should have its strings and comments removed, and any @(...)
        whose contents don't compile (e.g. because they use xonsh syntax) is left as is.
        Everything else is xonsh's, so what looked like custom operators in it is put back as it was written."""
        out = []
        last = 0
        start = code.find("@(")
        while start != -1:
            # strings and comments have been removed, so all parens are real
            depth = 0
            end = None
            for i in range(start + 1, len(code)):
                depth += paren_change(code[i])
                if depth == 0:
                    end = i
                    break
            if end is None:
                break
            co_expr = self.reformat(code[start + 2:end], ignore_errors=True)
            try:
                _, parsed_expr = self.inner_parse_eval(original, loc, co_expr, with_parsed=True)
            except (CoconutException, ParseBaseException):
                logger.log_exc()
            else:
                out.append(self.unmangle_custom_ops(code[last:start]) + "@(" + self.wrap_passthrough_expr(parsed_expr) + ")")
                last = end + 1
            start = code.find("@(", end + 1)
        out.append(self.unmangle_custom_ops(code[last:]))
        return "".join(out)

    def xonsh_passthrough_handle(self, original, loc, tokens):
        """Pass through raw xonsh code, compiling the Coconut code in any @(...) Python substitutions."""
        code = collapse_non_syntactic_newlines_handle(tokens)
        if "@(" not in code:
            return self.unmangle_custom_ops(code)
        return self.compile_xonsh_substitutions(original, loc, code)

    def custom_op_name_str_handle(self, original, loc, tokens):
        """Process (<op>).__name__ for a custom operator <op>: the name of the operator's function, as a string literal.

        The name is known when compiling, so that it's what the operator is always found under (also where its function
        is one that was defined under another name, as in '(<op>) = f'), and what tools that read the code rather than
        run it see (as type checkers do with the names in __all__)."""
        op_name, = tokens
        if op_name not in self.operators:
            # (not an operator, but such a name written out, which is a name like any other, or an error about it)
            name = self.name_handle(original, original.find(op_name, loc), [op_name])
            return "(" + name + ").__name__" if isinstance(name, str) else name
        # (naming the operator uses it, as far as its import is concerned, but doesn't need its function to be defined)
        self.name_info[op_name]["referenced"].add(loc)
        return self.wrap_str(op_name, '"')

    # the = specifier at the end of the expression in a replacement field, with any whitespace and line continuations after it
    f_str_eq_specifier_regex = lazy_compile_regex(r"=(?:\s|\\\n)*\Z")
    # the rest of a replacement field after its expression when that was probably supposed to go on with a :: operator
    #  (rather than having a format spec that starts with a colon, as in f"{x::>10}")
    f_str_chain_regex = lazy_compile_regex(r"::\s*[\w(\[]", re.U)

    def f_string_handle(self, original, loc, tokens, is_t=False):
        """Process Python 3.6 format strings and Python 3.14 template strings."""
        string, = tokens

        # strip raw r
        raw = string.startswith("r")
        if raw:
            string = string[1:]

        # strip wrappers
        internal_assert(string.startswith(strwrapper) and string.endswith(unwrapper), "invalid f string item", string)
        string = string[1:-1]

        # an f-string that refers to a normal string has already been compiled (to the literal syntax, on 3.6+),
        #  as when tail call optimization parses the arguments of a compiled return statement again
        reftype, ref_data = self.get_ref(None, string)
        if reftype == "str":
            return ("t" if is_t else "f") + ("r" if raw else "") + strwrapper + string + unwrapper

        # get f string parts
        internal_assert(reftype == "f_str", "wanted f_str reference; got " + str(reftype) + " reference", ref_data)
        strchar, string_parts, exprs = ref_data
        string_parts, exprs = list(string_parts), list(exprs)

        # warn if there are no exprs
        if not exprs:
            self.strict_err_or_warn(("t" if is_t else "f") + "-string with no expressions", original, loc, noqa_able=True)

        # warn about iterator chains that aren't in parentheses
        for expr, rest in zip(exprs, string_parts[1:]):
            if self.f_str_chain_regex.match(rest):
                self.strict_err_or_warn(
                    "found '::' after '{expr}' in {kind}-string, where the first ':' starts the format specification, as in Python (put the whole expression in parentheses to use Coconut's '::' operator)".format(
                        expr=expr.strip(),
                        kind="t" if is_t else "f",
                    ),
                    original,
                    loc,
                    noqa_able=True,
                )

        # find which replacement fields are in the format specs of others
        depths = []
        depth = 0
        for part in string_parts:
            depth = next_f_str_field_depth(depth, part, raw)
            depths.append(depth)
        if depths.pop() != 1:
            raise CoconutDeferredSyntaxError("imbalanced braces in format string (escape braces by doubling to '{{' and '}}')", loc)
        if max(depths or [0]) > 3:
            raise CoconutDeferredSyntaxError("format specifications can only be nested two deep, as in f'{x:{y:{z}}}'", loc)

        # handle Python 3.8 f string = specifier
        for i, expr in enumerate(exprs):
            # the = specifier shows the expression without comments (but with line breaks)
            shown_expr = strip_comments_and_join_lines(expr, join_lines=False) if "#" in expr else expr
            eq_specifier = self.f_str_eq_specifier_regex.search(shown_expr)
            if eq_specifier is not None:
                # (a raw string can't have the expression in it if that has the same quotes)
                if raw and (strchar[0] in shown_expr or "\n" in shown_expr):
                    raw = False
                    string_parts = [self.unraw_text(part, strchar) for part in string_parts]
                before = string_parts[i]
                string_parts[i] = assert_remove_suffix(before, "{") + self.f_str_literal_text(shown_expr, strchar, raw) + "{"
                exprs[i] = shown_expr[:eq_specifier.start()]
                # with no conversion or format spec, the = specifier uses repr
                if string_parts[i + 1].startswith("}"):
                    string_parts[i + 1] = "!r" + string_parts[i + 1]

        # compile Coconut expressions
        pre_procd_exprs = []
        parsed_exprs = []
        uses_code_before = False
        for i, co_expr in enumerate(exprs):
            pre_procd_expr, parsed_expr, expr_uses_code_before = self.compile_f_str_expr(original, loc, co_expr, i)
            pre_procd_exprs.append(pre_procd_expr)
            parsed_exprs.append(parsed_expr)
            uses_code_before = uses_code_before or expr_uses_code_before
        # (the code to add before the statement is found from the names of what it's for, so those have to be in the compiled code
        #  itself, rather than in a string or behind a reference to them)
        if uses_code_before:
            self.inline_f_str_exprs[string] = pre_procd_exprs

        # handle t-strings
        if is_t:
            if self.target_info >= (3, 14) and not uses_code_before:
                # Native t-string syntax
                return "t" + ("r" if raw else "") + self.wrap_compiled_f_str(strchar, string_parts, parsed_exprs, origin=string)
            else:
                # build the Template with the tstr backport from the values of the compiled expressions, rather than
                #  with tstr.t, which evaluates them in its caller's frame (which tail call optimization changes, and
                #  which doesn't have the variables of enclosing functions that only the t-string uses)
                return self.backport_t_string(string_parts, exprs, parsed_exprs, depths, strchar, raw)

        else:
            # reconstitute string
            if self.target_info >= (3, 6) and not uses_code_before:
                wrapped = self.wrap_compiled_f_str(strchar, string_parts, parsed_exprs, origin=string)
                if wrapped is not None:
                    return "f" + ("r" if raw else "") + wrapped

            return self.format_call(
                string_parts,
                [expr if uses_code_before else self.wrap_passthrough_expr(expr) for expr in parsed_exprs],
                depths,
                strchar,
                raw,
                origin=string,
            )

    def wrap_f_str_text(self, text, strchar, raw, origin=None):
        """Wrap a string of the given text from the f-string that origin is the reference to."""
        # (a raw string can't end with an odd number of backslashes, but the text before a replacement field can)
        if raw and count_end(text, "\\") % 2 == 1:
            raw = False
            text = self.unraw_text(text, strchar)
        wrapped = self.wrap_str(text, strchar)
        if origin is not None:
            self.string_origins[wrapped[1:-1]] = origin
        return ("r" if raw else "") + wrapped

    def format_call(self, string_parts, args, depths, strchar, raw, origin=None):
        """Compile an f-string to a call of str.format, where args are its compiled expressions and depths are how deep each of
        them is (see next_f_str_field_depth)."""
        string_parts, args, depths = list(string_parts), list(args), list(depths)
        # (str.format doesn't support anything three deep, so what that's in has to be formatted first, by a call of its own)
        for i in reversed(range(len(args))):
            if depths[i] == 2 and depths[i + 1:i + 2] == [3]:
                end, field_parts, rest = split_f_str_field(string_parts, depths, i, raw)
                args[i:end] = [self.format_call(
                    ["{"] + field_parts[:-1] + [field_parts[-1] + "}"],
                    args[i:end],
                    [depth - 1 for depth in depths[i:end]],
                    strchar,
                    raw,
                    origin,
                )]
                string_parts[i + 1:end + 1] = ["}" + rest]
                depths[i:end] = [2]
        names = [format_var + "_" + str(i) for i in range(len(args))]
        return self.wrap_f_str_text(interleaved_join(string_parts, names), strchar, raw, origin) + ".format(" + ", ".join(
            name + "=(" + arg + ")" for name, arg in zip(names, args)
        ) + ")"

    def backport_t_string(self, string_parts, exprs, compiled_exprs, depths, strchar, raw):
        """Compile a t-string to a call of the tstr backport's Template.

        string_parts and exprs alternate as in the source, where string_parts end with the { that starts a replacement
        field (including those nested in format specs) and start with the rest of the field after its expression, and depths
        are how deep each field is (see next_f_str_field_depth)."""
        args = []
        text = string_parts[0]
        i = 0
        while True:
            # literal text, where {{ and }} are escaped braces
            if i < len(exprs):
                text = assert_remove_suffix(text, "{")
            args.append(self.wrap_f_str_text(text.replace("{{", "{").replace("}}", "}"), strchar, raw))
            if i >= len(exprs):
                break

            # a replacement field: its expression, then !conversion and :format_spec
            end, field_parts, text = split_f_str_field(string_parts, depths, i, raw)
            after_expr = field_parts[0]
            conversion = "None"
            if after_expr.startswith("!"):
                conversion = '"' + after_expr[1] + '"'
                after_expr = after_expr[2:]
            internal_assert(not after_expr or after_expr.startswith(":"), "invalid t-string replacement field end", after_expr)
            field_parts[0] = after_expr[1:]
            if end > i + 1:
                format_spec = self.format_call(
                    field_parts,
                    compiled_exprs[i + 1:end],
                    [depth - 1 for depth in depths[i + 1:end]],
                    strchar,
                    raw,
                )
            else:
                format_spec = self.wrap_f_str_text(field_parts[0], strchar, raw)
            args.append(
                "_coconut.tstr.Interpolation(("
                + compiled_exprs[i]
                # (as in Python, the expression's text doesn't include trailing whitespace)
                + "), " + self.wrap_str_of(exprs[i].rstrip())
                + ", " + conversion
                + ", " + format_spec
                + ")"
            )
            i = end
        return "_coconut.tstr.Template(" + ", ".join(args) + ")"

    def t_string_handle(self, original, loc, tokens):
        """Process Python 3.14 template strings."""
        return self.f_string_handle(original, loc, tokens, is_t=True)

    def d_string_handle(self, loc, tokens):
        """Process PEP 822 d-strings (dedented strings)."""
        string, = tokens

        raw, has_b, string = strip_raw_and_b(string)

        # unwrap string ref
        internal_assert(string.startswith(strwrapper) and string.endswith(unwrapper), "invalid d string item", string)
        text, strchar = self.get_ref("str", string[1:-1])

        # must be triple-quoted
        if len(strchar) != 3:
            raise CoconutDeferredSyntaxError("d-string prefix requires triple-quoted string", loc)

        # apply dedentation
        text = dedent_d_string(text, loc)

        # Python 2 only supports br"..." not rb"..."
        return ("b" if has_b else "") + ("r" if raw else "") + self.wrap_str(text, strchar)

    def d_f_string_handle(self, original, loc, tokens, is_t=False):
        """Process d-string combined with f or t prefix."""
        string, = tokens

        # strip raw r
        raw = string.startswith("r")
        if raw:
            string = string[1:]

        # unwrap f-string ref
        internal_assert(string.startswith(strwrapper) and string.endswith(unwrapper), "invalid df string item", string)
        strchar, string_parts, exprs = self.get_ref("f_str", string[1:-1])

        # must be triple-quoted
        if len(strchar) != 3:
            raise CoconutDeferredSyntaxError("d-string prefix requires triple-quoted string", loc)

        # apply dedentation to the f-string parts using placeholder for expressions;
        # null bytes can't appear in Python source code so they're safe to use here
        placeholder = "\x00"
        full_text = placeholder.join(string_parts)
        internal_assert(lambda: full_text.count(placeholder) == len(string_parts) - 1, "placeholder character found in d-string contents", string_parts)
        new_parts = dedent_d_string(full_text, loc, placeholder=placeholder).split(placeholder)

        # re-wrap as f-string ref and delegate to f_string_handle
        new_ref = self.wrap_f_str(strchar, new_parts, exprs)
        new_token = ("r" if raw else "") + new_ref
        return self.f_string_handle(original, loc, [new_token], is_t=is_t)

    def decorators_handle(self, loc, tokens):
        """Process decorators."""
        defs = []
        decorators = []
        for tok in tokens:
            if "simple" in tok and len(tok) == 1:
                decorators.append("@" + tok[0])
            elif "complex" in tok and len(tok) == 1:
                if self.target_info >= (3, 9):
                    decorators.append("@" + tok[0])
                else:
                    varname = self.get_temp_var("decorator", loc)
                    defs.append(varname + " = " + tok[0])
                    decorators.append("@" + varname + "\n")
            else:
                raise CoconutInternalException("invalid decorator tokens", tok)
        return "".join(defs + decorators)

    def unsafe_typedef_callable_handle(self, original, loc, tokens):
        """Handle -> in type annotations."""
        args = [arg for arg_toks in (tokens[1] if len(tokens) == 3 else []) for arg in arg_toks]
        self.check_empty_tuple_types(original, loc, args + [tokens[-1]])
        return typedef_callable_handle(loc, tokens)

    def unsafe_typedef_or_expr_handle(self, original, loc, tokens):
        """Handle Type | Type typedefs."""
        internal_assert(len(tokens) >= 2, "invalid union typedef tokens", tokens)
        self.check_empty_tuple_types(original, loc, tokens)
        if self.target_info >= (3, 10):
            return " | ".join(tokens)
        else:
            return "_coconut.typing.Union[" + ", ".join(tokens) + "]"

    def subscriptlist_handle(self, original, loc, tokens):
        """Handle subscripts, universalizing Python 3.11 starred expressions in them."""
        items = tokens[::2]
        out = add_list_spacing(tokens)
        starred = [item.startswith("*") for item in items]
        if self.target_info >= (3, 11) or not any(starred):
            return out
        # x[*a, b] is equivalent to x[(*a, b)] (PEP 646), but that doesn't work with slices
        if any(":" in item for item in items):
            return self.check_py("311", "starred expression in indexing with slices", original, loc, [out])
        if self.target_info >= (3, 5):
            return "(" + out + ("," if len(tokens) == 1 else "") + ")"
        to_chain = [item[1:] if is_star else "(" + item + ",)" for item, is_star in zip(items, starred)]
        return "_coconut.tuple(_coconut.itertools.chain(" + ", ".join(to_chain) + "))"

    def testlist_star_expr_handle(self, original, loc, tokens, is_list=False):
        """Handle naked a, *b."""
        groups, has_star, has_comma = split_star_expr_tokens(tokens)
        is_sequence = has_comma or is_list

        if not is_sequence and not has_star:
            self.internal_assert(len(groups) == 1 and len(groups[0]) == 1, original, loc, "invalid single-item testlist_star_expr tokens", tokens)
            out = groups[0][0]

        elif not has_star:
            self.internal_assert(len(groups) == 1, original, loc, "testlist_star_expr group splitting failed on", tokens)
            out = tuple_str_of(groups[0], add_parens=False)

        # naturally supported on 3.5+
        elif is_sequence and self.target_info >= (3, 5):
            to_literal = []
            for g in groups:
                if isinstance(g, list):
                    to_literal.extend(g)
                else:
                    to_literal.append("*" + g)
            out = tuple_str_of(to_literal, add_parens=False)

        # otherwise universalize
        else:
            to_chain = []
            for g in groups:
                if isinstance(g, list):
                    if g:
                        to_chain.append(tuple_str_of(g))
                else:
                    to_chain.append(g)
            self.internal_assert(to_chain, original, loc, "invalid naked a, *b expression", tokens)

            # return immediately, since we handle is_list here
            if is_list:
                return "_coconut.list(_coconut.itertools.chain(" + ", ".join(to_chain) + "))"
            else:
                return "_coconut.tuple(_coconut.itertools.chain(" + ", ".join(to_chain) + "))"

        if is_list:
            return "[" + out + "]"
        else:
            return out  # the grammar wraps this in parens as needed

    def list_expr_handle(self, original, loc, tokens):
        """Handle non-comprehension list literals."""
        return self.testlist_star_expr_handle(original, loc, tokens, is_list=True)

    def set_star_expr_handle(self, original, loc, tokens):
        """Handle the items of set literals with starred items, like {a, *b}, making an iterable of them."""
        # on 3.5+, make a list literal, which set_literal_handle can turn back into a native set literal
        if self.target_info >= (3, 5):
            groups, has_star, has_comma = split_star_expr_tokens(tokens)
            items = []
            for g in groups:
                if isinstance(g, list):
                    items.extend(g)
                else:
                    items.append("*" + g)
            self.internal_assert(items, original, loc, "invalid starred set literal", tokens)
            return "[" + ", ".join(items) + "]"
        else:
            return "(" + self.testlist_star_expr_handle(original, loc, tokens) + ")"

    def make_dict(self, tok_grp):
        """Construct a dictionary literal out of the given group."""
        # on < 3.9 have to use _coconut.dict since it's different than py_dict (through _coconut_mk_dict, which it is
        #  at runtime, but which type checkers see as giving the type of a dict literal, rather than of a call to dict,
        #  which Pyright would type as, e.g., dict[Literal['a'], Literal[1]] for {"a": 1})
        if self.target_info >= (3, 9):
            return "{" + join_dict_group(tok_grp) + "}"
        else:
            return "_coconut_mk_dict((" + join_dict_group(tok_grp, as_tuples=True) + "))"

    def dict_literal_handle(self, tokens):
        """Handle {**d1, **d2}."""
        if not tokens:
            # on < 3.9 have to use _coconut.dict since it's different than py_dict
            return "{}" if self.target_info >= (3, 9) else "_coconut.dict()"

        groups, has_star, _ = split_star_expr_tokens(tokens, is_dict=True)

        if not has_star:
            internal_assert(len(groups) == 1, "dict_literal group splitting failed on", tokens)
            return self.make_dict(groups[0])

        # supported on 3.5, but only guaranteed to be ordered on 3.7
        elif self.target_info >= (3, 7):
            to_literal = []
            for g in groups:
                if not isinstance(g, list):
                    to_literal.append("**" + g)
                elif g:
                    to_literal.append(join_dict_group(g))
            return "{" + ", ".join(to_literal) + "}"

        # otherwise universalize
        else:
            to_merge = []
            for g in groups:
                if not isinstance(g, list):
                    to_merge.append(g)
                elif g:
                    to_merge.append(self.make_dict(g))
            return "_coconut_dict_merge(" + ", ".join(to_merge) + ")"

    def new_testlist_star_expr_handle(self, tokens):
        """Handles new starred expressions that only started being allowed
        outside of parentheses in Python 3.9."""
        item, = tokens
        # (only tuples need the parentheses, since a starred expression on its own isn't allowed anyway,
        #  and adding them otherwise would stop TCO from seeing through parentheses that are already there)
        if (3, 5) <= self.target_info <= (3, 8) and len(split_at_top_level(item, ",")[0]) > 1:
            return "(" + item + ")"
        else:
            return item

    def base_match_for_stmt_handle(self, original, loc, tokens):
        """Handle match for loops."""
        matches, item, body = tokens

        match_to_var = self.get_temp_var("match_to", loc)
        match_check_var = self.get_temp_var("match_check", loc)

        matcher = self.get_matcher(original, loc, match_check_var)
        matcher.match(matches, match_to_var)

        match_code = matcher.build()
        match_error = self.pattern_error(original, loc, match_to_var, match_check_var)

        return handle_indentation(
            """
for {match_to_var} in {item}:
    {match_code}
    {match_error}
{body}
            """,
            add_newline=True,
        ).format(
            match_to_var=match_to_var,
            item=item,
            match_code=match_code,
            match_error=match_error,
            body=body,
        )

    def except_types_handle(self, original, loc, tokens):
        """Handle the types of an except clause."""
        types, = tokens
        if USE_COMPUTATION_GRAPH:
            # find each type that's a call of a built-in exception class, which might turn out to have been redefined
            for exc_type in split_at_top_level(strip_enclosing_parens(types), ",")[0]:
                call_match = self.simple_call_regex.match(strip_enclosing_parens(exc_type))
                if call_match is None:
                    continue
                name, call_args = call_match.groups()
                # (naive string analysis is safe here since strings have been replaced with markers)
                if (
                    name in highlight_exceptions
                    and name != "NotImplemented"
                    and strip_enclosing_parens(call_args) != call_args.strip()
                    and self.exception_call_regex(name).search(original, loc) is not None
                ):
                    scope = self.current_parsing_context("scope")
                    self.root_scope(scope)["callbacks"].append(partial(
                        self.check_called_exception_type,
                        original,
                        loc,
                        name,
                        call_args,
                        scope,
                        self.outer_ln,
                    ))
        return "(" + types + ")" if "list" in tokens else types

    def exception_call_regex(self, name):
        """Get a regex for the start of a call of the exception class of the given name."""
        return re.compile(r"(?<![\w.])" + name + r"[ \t]*\(")

    def check_called_exception_type(self, original, loc, name, call_args, scope, outer_ln):
        """Run a deferred check for a call of the given built-in exception class being used as one of the types of the except
        clause whose types start at loc, as in 'except OSError(errno=2):'."""
        if not self.is_known_builtin(partial(self.known_import_targets, original, loc, scope, False), name):
            return
        call_match = self.exception_call_regex(name).search(original, loc)
        call_loc = call_match.start()
        close_loc = closing_bracket(original, call_match.end(), len(original))
        if original[original.rfind("\n", 0, loc) + 1:loc].rstrip(" \t(").endswith("*"):
            suggestion = ""
        else:
            # (a guard for the arguments, as in 'e.errno == 2' for 'errno=2', where that's simple)
            attr_match = re.match(r"\([ \t]*([^\W\d]\w*)[ \t]*=[ \t]*(\w+)[ \t]*\)\Z", call_args, re.U)
            suggestion = ", or a guard to catch only some of them, as in 'except {name} as e if {guard}:'".format(
                name=name,
                guard="e.{0} == {1}".format(*attr_match.groups()) if attr_match else "<guard>",
            )
        self.strict_err_or_warn(
            (
                "'{name}(...)' in an 'except' clause can't catch anything, but raises a TypeError once there's an exception to catch,"
                + " since it's an exception rather than a type of exception (use '{name}' to catch any {name}{suggestion})"
            ).format(name=name, suggestion=suggestion),
            original,
            call_loc,
            ln=outer_ln,
            noqa_able=True,
            endpoint=close_loc + 1 if close_loc is not None else False,
        )

    def except_guard_header_handle(self, original, loc, tokens):
        """Handle the types, name, and guard of an except clause with a guard.

        Compiles except <types> as <name> if <guard> into
            except _coconut_except_if([(<name>, <guard>) for <name> in _coconut_caught(<types>)]) as <name>
        or, on targets that support Python 2, where list comprehensions leak their variables, into
            except _coconut_except_if(_coconut_caught(<types>), lambda <name>: <guard>) as <name>
        such that Python itself evaluates the guard while looking for a clause that handles the exception, which means that,
        when it's false, the exception goes on to the next clause as if this one weren't there. (The guard isn't put in a
        generator expression, since those turn any StopIteration raised in them into something else.)"""
        types, name, guard = tokens
        shown_guard = self.with_f_str_exprs(guard)

        # naive string analysis is safe here since strings have been replaced with markers
        if has_assignment_expr(self.with_f_str_exprs(types)):
            raise self.make_err(
                CoconutSyntaxError,
                "assignment expressions can't be used in the exception types of an 'except' clause with a guard",
                original,
                loc,
            )
        if self.yield_regex.search(shown_guard):
            raise self.make_err(
                CoconutSyntaxError,
                "'yield' can't be used in the guard of an 'except' clause (put the check inside of the clause instead)",
                original,
                loc,
            )
        if has_assignment_expr(shown_guard):
            if name and re.search(r"(?<![\w.])" + re.escape(name) + r"\s*:=", shown_guard):
                raise self.make_err(
                    CoconutSyntaxError,
                    "the guard of an 'except' clause can't assign to '{name}', since that's the exception being caught".format(name=name),
                    original,
                    loc,
                )
            if not self.can_use_assignment_expr():
                raise self.make_err(
                    CoconutSyntaxError,
                    "assignment expressions can't be used in the guard of an 'except' clause in a class body",
                    original,
                    loc,
                )
            if strip_enclosing_parens(guard) == guard:
                guard = "(" + guard + ")"

        guard_var = name
        if guard_var:
            self.current_parsing_context("expr_setnames")["new_names"].add(guard_var)
        else:
            guard_var = self.get_temp_var("caught_exc", self.loc_in_context(loc))
        caught = "_coconut_caught(" + types + ")"
        if self.target.startswith("3"):
            caught_if = "[(" + guard_var + ", " + guard + ") for " + guard_var + " in " + caught + "]"
        else:
            caught_if = caught + ", lambda " + guard_var + ": " + guard
        # (functions in the guard couldn't see the exception if it were in the scope of a class body)
        in_class_body = self.parsing_context["expr_scope"][-2:-1] == ["class"]
        return "except _coconut_except_if(" + caught_if + ")" + (" as " + name if name else ""), None if in_class_body else guard

    def except_guard_clause_handle(self, original, loc, tokens):
        """Handle except clauses with guards (see except_guard_header_handle)."""
        (header, guard), body = tokens
        if guard is None:
            return header + ":" + body
        # (type checkers only narrow types based on the guard if it's checked in the clause itself, where the code to add
        #  before it, which has already been added before the statement, mustn't be added again)
        checked_guard = self.add_code_before_marker_with_replacement(guard, "", add_spaces=False)
        self.add_code_before_already_added.add(checked_guard)
        return handle_indentation(
            """
{header}:
    if TYPE_CHECKING:
        assert {guard}
{body}
            """,
        ).format(
            header=header,
            guard=checked_guard,
            body=body,
        )

    def async_with_for_stmt_handle(self, original, loc, tokens):
        """Handle async with for loops."""
        if self.target_info < (3, 5):
            raise self.make_err(CoconutTargetError, "async with for statements require Python 3.5+", original, loc, target="35")

        inner_toks, = tokens

        if "match" in inner_toks:
            is_match = True
        else:
            internal_assert("normal" in inner_toks, "invalid async_with_for_stmt inner_toks", inner_toks)
            is_match = False

        loop_vars, iter_item, body = inner_toks
        temp_var = self.get_temp_var("async_with_for", loc)

        if is_match:
            loop = "async " + self.base_match_for_stmt_handle(
                original,
                loc,
                [loop_vars, temp_var, body],
            )
        else:
            loop = handle_indentation(
                """
async for {loop_vars} in {temp_var}:
{body}
                """,
            ).format(
                loop_vars=loop_vars,
                temp_var=temp_var,
                body=body,
            )

        return handle_indentation(
            """
async with {iter_item} as {temp_var}:
    {loop}
            """,
        ).format(
            iter_item=iter_item,
            temp_var=temp_var,
            loop=loop
        )

    # (strings are replaced with strwrapper, N, unwrapper, after any prefix, and comments with #N, unwrapper)
    implicit_concat_regex = lazy_compile_regex(
        r"(?:[A-Za-z]*" + strwrapper + r"\d+" + unwrapper + r"(?:[ \t\f]|#\d+" + unwrapper + r")*)*[A-Za-z]*" + strwrapper + r"\d+" + unwrapper,
    )

    def string_atom_handle(self, original, loc, tokens, allow_silent_concat=False):
        """Handle concatenation of string literals."""
        internal_assert(len(tokens) >= 1, "invalid string literal tokens", tokens)
        if len(tokens) == 1:
            return tokens[0]
        else:
            if not allow_silent_concat:
                # (pointing at just the strings)
                strings_match = self.implicit_concat_regex.match(original, loc)
                self.strict_err_or_warn(
                    "found implicit string concatenation (use explicit '+' instead)",
                    original,
                    loc,
                    endpoint=strings_match.end() if strings_match else None,
                    noqa_able=True,
                )
            has_f_str = any(s.startswith("f") for s in tokens)
            # (before Python 3.9, what's in any of several f-strings is on the line that the first one is on)
            if any(s.endswith(")") for s in tokens) or has_f_str and self.target_info < (3, 9):  # has .format() calls
                # parens are necessary for string_atom_handle
                return "(" + " + ".join(tokens) + ")"
            elif has_f_str:
                return " ".join(tokens)
            else:
                return self.eval_now(" ".join(tokens))

    string_atom_handle.ignore_one_token = True

    def unsafe_typedef_tuple_handle(self, original, loc, tokens):
        """Handle Tuples in typedefs."""
        if not tokens:
            return "_coconut.typing.Tuple[()]"
        self.check_empty_tuple_types(original, loc, [tok_grp[0] for tok_grp in tokens if tok_grp != "," and len(tok_grp) == 1])
        # starred items, as in (int; *Ts), go in the subscript of the Tuple, which can only have them from 3.11,
        #  so below that, they're Unpacked instead (rather than being unpacked as in a tuple display)
        if self.target_info < (3, 11):
            tokens = [
                [self.star_unpack_typedef_handle([tok_grp[1]])] if tok_grp != "," and len(tok_grp) == 2 else tok_grp
                for tok_grp in tokens
            ]
        tuple_items = self.testlist_star_expr_handle(original, loc, tokens)
        return "_coconut.typing.Tuple[" + tuple_items + "]"

    def unpack_typedef_handle(self, tokens):
        """Handle **kwargs: **Type -> Unpack[Type] in type annotations."""
        typedef, = tokens
        return "_coconut.typing.Unpack[" + typedef + "]"

    def star_unpack_typedef_handle(self, tokens):
        """Handle *Type -> Unpack[Type] in type annotations (*args: *Ts and X[*Ts]) on < 3.11."""
        typedef, = tokens
        if self.target_info >= (3, 11):
            return "*" + typedef
        else:
            return "_coconut.typing.Unpack[" + typedef + "]"

    def term_handle(self, original, loc, tokens):
        """Handle terms seperated by mul-like operators."""
        self.check_implicit_partial_operands(original, loc, tokens)
        out = [tokens[0]]
        for i in range(1, len(tokens), 2):
            op, term = tokens[i:i + 2]
            if op == "@" and self.target_info < (3, 5):
                out = ["_coconut_matmul(" + " ".join(out) + ", " + term + ")"]
            else:
                out += [op, term]
        return " ".join(out)

    term_handle.ignore_one_token = True

    def impl_call_handle(self, original, loc, tokens):
        """Process implicit function application or coefficient syntax."""
        internal_assert(len(tokens) >= 2, "invalid implicit call / coefficient tokens", tokens)
        first_is_num = self.cached_does_parse("impl_call_handle", self.number, tokens[0])
        self.check_impl_call_across_lines(original, loc, first_is_num)
        if first_is_num:
            if self.cached_does_parse("impl_call_handle", self.number, tokens[1]):
                raise CoconutDeferredSyntaxError(
                    "expected ',' or an operator between '" + self.compiled_as_written(tokens[0]) + "' and '" + self.compiled_as_written(tokens[1])
                    + "' (multiplying two or more numeric literals with implicit coefficient syntax is prohibited)",
                    loc,
                    re.escape(tokens[0]) + r"[ \t\f]+" + re.escape(tokens[1]) + r"(?![\w.])",
                )
            return "(" + " * ".join(tokens) + ")"
        else:
            return "_coconut_call_or_coefficient(" + ", ".join(tokens) + ")"

    def check_impl_call_across_lines(self, original, loc, first_is_num):
        """Warn on implicit function application or coefficient syntax between items on separate lines in brackets, as in
        '[\n    a\n    b\n]', which is much more likely to be missing a ',' than to mean '[a(b)]'."""
        # (the first item ends at the first whitespace outside of its brackets, where newlines in brackets are \x0c)
        depth = 0
        item_end = loc
        while item_end < len(original):
            c = original[item_end]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    return
                depth -= 1
            elif c == "\n":
                return
            elif depth == 0 and c in " \t\x0c":
                break
            item_end += 1
        sep_end = item_end
        while sep_end < len(original) and original[sep_end] in " \t\x0c":
            sep_end += 1
        # (not if what's on the next line continues the first item, as in '(xs\n    .method() arg)')
        if "\x0c" not in original[item_end:sep_end] or original[sep_end:sep_end + 1] in ".([$?":
            return
        first = self.reformat(original[loc:item_end], ignore_errors=True)
        what = "'" + first + "'" if "\n" not in first and len(first) <= 40 else "it"
        message = (
            "found implicit coefficient syntax across lines"
            if first_is_num else
            "found implicit function application across lines"
        )
        does = ("multiplies " + what + " by" if first_is_num else "calls " + what + " with") + " what's on the next line"
        # (in a statement lambda, as in 'def (x) =>' followed by 'y = 1/x' and 'y * 2' on separate lines in brackets,
        #  it's the ';' that ends each statement that's missing)
        open_index = unclosed_bracket(original, loc)
        if open_index is not None and re.search(r"(?<![\w.])def\b[^\n\x0c]*=>", top_level_text(original[open_index + 1:loc]), re.U):
            message += " in a statement lambda (which " + does + "; to end the statement there, add a ';' after " + what + ")"
            sep = ";"
        else:
            message += " (which " + does + "; if they're separate items, add a ',' after " + what + ")"
            sep = ","
        self.strict_err_or_warn(
            message,
            original,
            loc,
            endpoint=item_end,
            noqa_able=True,
            # (fixed by adding the separator, unless the first item spans lines, which reformatting doesn't keep the indentation of)
            suggestion=(first, first + sep) if "\n" not in first else None,
        )

    def keyword_funcdef_handle(self, tokens):
        """Process function definitions with keywords in front."""
        keywords, funcdef = tokens
        for kwd in keywords:
            if kwd == "yield":
                funcdef += handle_indentation(
                    """
if False:
    yield
                    """,
                    add_newline=True,
                    extra_indent=1,
                )
            else:
                # new keywords here must be replicated in def_regex and addpattern_def_regex and handled in proc_funcdef
                internal_assert(kwd in ("addpattern", "copyclosure", "recursive"), "unknown deferred funcdef keyword", kwd)
                funcdef = kwd + " " + funcdef
        return funcdef

    def protocol_intersect_expr_handle(self, loc, tokens):
        if len(tokens) == 1:
            return tokens[0]
        internal_assert(len(tokens) >= 2, "invalid protocol intersection tokens", tokens)
        protocol_var = self.get_temp_var("protocol_intersection", loc)
        self.add_code_before[protocol_var] = handle_indentation(
            '''
class {protocol_var}({tokens}, _coconut.typing.Protocol): pass
            ''',
        ).format(
            protocol_var=protocol_var,
            tokens=", ".join(tokens),
        )
        return protocol_var

    protocol_intersect_expr_handle.ignore_one_token = True

# end: HANDLERS
# -----------------------------------------------------------------------------------------------------------------------
# MANAGERS:
# -----------------------------------------------------------------------------------------------------------------------

    def current_parsing_context(self, name, default=None):
        """Get the current parsing context for the given name."""
        stack = self.parsing_context[name]
        if stack:
            return stack[-1]
        else:
            return default

    @contextmanager
    def add_to_parsing_context(self, name_obj_dict):
        """Put all the given objects on their respective parsing context stacks."""
        for name, obj in name_obj_dict.items():
            self.parsing_context[name].append(obj)
        succeeded = False
        try:
            yield
            succeeded = True
        finally:
            for name in name_obj_dict:
                popped_ctx = self.parsing_context[name].pop()
                # callbacks only run once what's in the context has been parsed successfully: scope callbacks are
                #  deferred checks (e.g. for undefined names), which we skip if an error is propagating, since names
                #  defined after the error was hit would show up as undefined, hiding the actual error, and the
                #  callbacks of lambdas and comprehensions (expr_setnames) build the code for what's defined in them,
                #  which must not depend on the failed attempts at parsing them, since incremental parsing skips the
                #  attempts whose failures it reuses from an earlier parse (see handle_expr_scope_closure)
                if "callbacks" in popped_ctx:
                    popped_ctx["succeeded"] = succeeded
                    if succeeded:
                        for callback in popped_ctx["callbacks"]:
                            callback()

    def funcname_typeparams_handle(self, original, loc, tokens):
        """Handle function names with type parameters."""
        if len(tokens) == 1:
            name, = tokens
            return name
        else:
            name, paramdefs = tokens
            # paramdefs are type params on >= 3.12 and type var assignments on < 3.12
            if self.target_info >= (3, 12):
                return name + "[" + ", ".join(paramdefs) + "]"
            typevar_defs = "".join(paramdefs)
            if self.hoist_method_typevar_defs(original, loc, typevar_defs):
                return name
            return self.add_code_before_marker_with_replacement(name, typevar_defs, add_spaces=False)

    funcname_typeparams_handle.ignore_one_token = True

    def hoist_method_typevar_defs(self, original, loc, typevar_defs):
        """If the function being defined is a method (i.e. defined directly in a class body), have the given definitions
        of the type variables for its type parameters go before its class (see class_typevar_defs) and return True
        (where loc is in the line that they then go with, rather than with the class line)."""
        func_context = self.current_parsing_context("func")
        if func_context is None or not func_context["in_class_body"]:
            return False
        func_scope = self.current_parsing_context("scope")
        if not self.can_hoist_typevar_defs_out_of(func_scope["parent"], self.new_typevar_referenced_names()):
            return False
        cls_context = self.current_parsing_context("class")
        internal_assert(cls_context is not None, "method outside of a class", typevar_defs)
        self.add_hoisted_typevar_defs(cls_context, self.mark_lines_with_ln(typevar_defs, lineno(loc, original)), self.new_typevar_referenced_names())
        return True

    def class_store(self, kind, loc, class_ind=-1):
        """Get where to store something for the code of the class body with the given index in the class parsing contexts that
        can't see the names of the class body, such as that of a lambda or comprehension, which could run after the function
        that the class is in, if it's in one, is called again."""
        store_var = self.get_temp_var(kind + "_store", loc)
        self.add_hoisted_typevar_defs(
            self.parsing_context["class"][class_ind],
            # (this isn't an if expression since MyPy would see its type as that of either side of it)
            handle_indentation(
                """
if TYPE_CHECKING:
    {store_var} = _coconut.typing.cast(_coconut.typing.Any, None)
else:
    {store_var} = [None]
                """,
                add_newline=True,
            ).format(store_var=store_var),
            frozenset(),
        )
        self.class_store_vars.add(store_var)
        return store_var + "[0]"

    def def_for_class_lambda(self, kind, name, code, loc, in_function, class_ind=-1):
        """For the given code that defines the function with the given name in a class body, which is in a function if
        in_function, get (code that defines it such that lambdas and comprehensions in the class body, which can't see
        class-level names, can use it, how they refer to it).

        Outside of functions, it's a global, set and looked up via globals() since type checkers don't understand a global
        statement in a class, and there can't be a second one if the same code goes in two places (see stmt_lambdef_handle).
        It isn't called name, since the code goes outside of the class if it's for the default of a data field that does (see
        make_data_defaults)."""
        if in_function:
            store = self.class_store(kind, loc, class_ind)
        else:
            store = "_coconut.globals()[" + repr(self.get_temp_var(kind + "_store", loc)) + "]"
        return code.rstrip("\n") + "\n" + store + " = " + name + "\ndel " + name + "\n", store

    def class_typevar_defs(self, own_typevar_defs=""):
        """Get the definitions of the type variables that go before the current class on targets below 3.12: those for its
        own type parameters (own_typevar_defs), followed by those for the type parameters of its methods and of the classes
        in its body, as well as (on any target) those of the variables for class_store.

        A type variable defined in a class body wouldn't be visible in the bodies of the methods of that class (where
        type parameters are on 3.12+), so the type variables of a class that is directly in the body of another class
        go before that other class too (and so on, out to a scope that isn't a class body), and aren't returned."""
        cls_stack = self.parsing_context["class"]
        internal_assert(cls_stack, "class_typevar_defs called outside of a class")
        all_defs = []
        if own_typevar_defs:
            all_defs.append((own_typevar_defs, self.new_typevar_referenced_names()))
        all_defs += cls_stack[-1].get("hoisted_typevar_defs", [])
        if len(cls_stack) < 2 or cls_stack[-2]["in_method"]:
            return "".join(typevar_defs for typevar_defs, _ in all_defs)
        outer_class_scope = self.current_parsing_context("scope")["parent"]
        staying_defs = []
        for typevar_defs, referenced_names in all_defs:
            if self.can_hoist_typevar_defs_out_of(outer_class_scope, referenced_names):
                self.add_hoisted_typevar_defs(cls_stack[-2], typevar_defs, referenced_names)
            else:
                staying_defs.append(typevar_defs)
        return "".join(staying_defs)

    def add_hoisted_typevar_defs(self, cls_context, typevar_defs, referenced_names):
        """Have the given definitions of type variables go before the class with the given parsing context."""
        hoisted_defs = cls_context.setdefault("hoisted_typevar_defs", [])
        if (typevar_defs, referenced_names) not in hoisted_defs:
            hoisted_defs.append((typevar_defs, referenced_names))

    def new_typevar_referenced_names(self):
        """Get the names that the bounds, constraints, and defaults of the type parameters of the current scope look up."""
        typevar_info = self.current_parsing_context("typevars")
        if typevar_info is None:
            return frozenset()
        return frozenset(
            name
            for _, typevar_name in typevar_info["new_typevars"]
            for name in typevar_info["referenced_names"].get(typevar_name, ())
        )

    def can_hoist_typevar_defs_out_of(self, class_scope, referenced_names):
        """Whether definitions of type variables whose bounds, constraints, and defaults look up referenced_names can go
        before the class whose body has the given scope, rather than in that body, which they can't if they look up names
        that the class body defines (which type parameters can do on 3.12+, but which aren't visible outside of it)."""
        return class_scope is None or class_scope["all_vars"] is None or not (referenced_names & class_scope["all_vars"])

    def type_param_handle(self, original, loc, tokens):
        """Compile a type param into an assignment."""
        args = ""
        raw_bound = None
        bound_op = None
        bound_op_type = ""
        stars = ""

        # PEP 696 defaults come last, after an "=" (or "=unstarred" for a TypeVarTuple default that isn't unpacked)
        toks = list(tokens)
        default = None
        starred_default = False
        if len(toks) >= 2 and isinstance(toks[-2], str) and toks[-2] in ("=", "=unstarred"):
            default = toks.pop()
            starred_default = toks.pop() == "="
        # (the bound, constraints, and default, if any)
        referenced_typedefs = [default] if default is not None else []

        if "TypeVar" in tokens:
            TypeVarFunc = "TypeVar"
            bound_op_type = "bound"
            if len(toks) == 2:
                name_loc, name = toks
            else:
                name_loc, name, bound_op, bound = toks
                # raw_bound is for >=3.12, so it is for_py_typedef, but args is for <3.12, so it isn't
                raw_bound = self.wrap_typedef(bound, for_py_typedef=True)
                args = ", bound=" + self.wrap_typedef(bound, for_py_typedef=False)
                referenced_typedefs.append(bound)
        elif "TypeVar constraint" in tokens:
            TypeVarFunc = "TypeVar"
            bound_op_type = "constraint"
            name_loc, name, bound_op, constraints = toks
            # for_py_typedef is different in the two cases here as above
            # constraints must be parenthesized (a tuple), else they'd be parsed as multiple type params
            #  (including a single constraint, which needs a trailing comma to stay a tuple)
            raw_bound = "(" + ", ".join(self.wrap_typedef(c, for_py_typedef=True) for c in constraints) + ("," if len(constraints) == 1 else "") + ")"
            args = ", " + ", ".join(self.wrap_typedef(c, for_py_typedef=False) for c in constraints)
            referenced_typedefs.extend(constraints)
        elif "TypeVarTuple" in tokens:
            TypeVarFunc = "TypeVarTuple"
            name_loc, name = toks
            stars = "*"
        elif "ParamSpec" in tokens:
            TypeVarFunc = "ParamSpec"
            name_loc, name = toks
            stars = "**"
        else:
            raise CoconutInternalException("invalid type_param tokens", tokens)

        if bound_op is not None:
            self.internal_assert(bound_op_type in ("bound", "constraint"), original, loc, "invalid type_param bound_op", bound_op)
            styled_bound_op = "<:" if bound_op_type == "bound" else ":"
            # (spaced as in 'T <: int' and 'T: (int, str)')
            if styled_bound_op == ":":
                bound_op_suggestion = (name + " " + bound_op, name + ":")
            elif bound_op == ":":
                bound_op_suggestion = (name + ":", name + " <:")
            else:
                bound_op_suggestion = (bound_op, styled_bound_op)
            if bound_op == "<=":
                self.strict_err_or_warn(
                    "use of " + repr(bound_op) + " as a type parameter " + bound_op_type + " declaration operator is deprecated (Coconut style is to use '<:' for bounds and ':' for constaints)",
                    original,
                    loc,
                    suggestion=bound_op_suggestion,
                )
            else:
                self.internal_assert(bound_op in (":", "<:"), original, loc, "invalid type_param bound_op", bound_op)
                if bound_op_type == "bound" and bound_op != "<:" or bound_op_type == "constraint" and bound_op != ":":
                    self.strict_err(
                        "found use of " + repr(bound_op) + " as a type parameter " + bound_op_type + " declaration operator (Coconut style is to use '<:' for bounds and ':' for constaints)",
                        original,
                        loc,
                        suggestion=bound_op_suggestion,
                    )

        # on >= 3.12, return a type param
        if self.target_info >= (3, 12):
            raw_default = ""
            if default is not None:
                raw_default = " = " + ("*" if TypeVarFunc == "TypeVarTuple" and starred_default else "") + self.wrap_typedef(default, for_py_typedef=True)
                # 3.12 has type parameter syntax but not defaults, which we can't mix with the TypeVar backport
                if self.target_info < (3, 13):
                    return self.check_py("313", "type parameter default (or use a target below 3.12)", original, loc, [""])
            typevar_info = self.current_parsing_context("typevars")
            if typevar_info is not None:
                typevar_info["own_type_params"].append(name)
            return stars + name + (": " + raw_bound if raw_bound is not None else "") + raw_default

        # on < 3.12, return a type variable assignment

        kwargs = ""
        if default is not None:
            default_type = self.wrap_typedef(default, for_py_typedef=False)
            if TypeVarFunc == "TypeVarTuple" and starred_default:
                default_type = "_coconut.typing.Unpack[" + default_type + "]"
            kwargs += ", default=" + default_type
        # type parameters infer their variance (PEP 695), but MyPy doesn't support infer_variance
        #  (https://github.com/python/mypy/issues/17811), so it's left out when compiling for MyPy
        if TypeVarFunc == "TypeVar" and not self.use_mypy_types:
            kwargs += ", infer_variance=True"

        name_loc = int(name_loc)
        internal_assert(name_loc == loc if TypeVarFunc == "TypeVar" else name_loc >= loc, "invalid name location for " + TypeVarFunc, (name_loc, loc, tokens))

        typevar_info = self.current_parsing_context("typevars")
        if typevar_info is not None:
            # check to see if we already parsed this exact typevar, in which case just reuse the existing temp_name
            if typevar_info["typevar_locs"].get(name, None) == name_loc:
                name = typevar_info["all_typevars"][name]
            else:
                if name in typevar_info["all_typevars"]:
                    raise CoconutDeferredSyntaxError("type variable {name!r} already defined".format(name=name), loc)
                temp_name = self.get_temp_var(("typevar", name), name_loc)
                typevar_info["all_typevars"][name] = temp_name
                typevar_info["new_typevars"].append((TypeVarFunc, temp_name))
                typevar_info["typevar_locs"][name] = name_loc
                typevar_info["referenced_names"][temp_name] = frozenset(
                    referenced_name
                    for typedef in referenced_typedefs
                    for referenced_name in get_annotation_names(self.reformat(typedef, ignore_errors=True))
                )
                name = temp_name

        # TypeVar doesn't allow a single constraint (which type parameters do), so we set it afterwards
        #  (using a TypeVar with the constraint twice to get it processed the same way as other constraints)
        set_single_constraint = ""
        constraint_args = args
        if bound_op_type == "constraint" and len(constraints) == 1:
            set_single_constraint = 'if not TYPE_CHECKING: {name}.__constraints__ = _coconut.typing.TypeVar("{name}"{constraint_args}{constraint_args}).__constraints__[:1]\n'
            args = ""

        return ('{name} = _coconut.typing.{TypeVarFunc}("{name}"{args}{kwargs}){type_ignore}\n' + set_single_constraint).format(
            name=name,
            TypeVarFunc=TypeVarFunc,
            args=args,
            constraint_args=constraint_args,
            kwargs=kwargs,
            # typeshed only allows default= on 3.13+ (it's supported at runtime by typing_extensions)
            type_ignore=self.type_ignore_comment() if default is not None else "",
        )

    def get_generic_for_typevars(self):
        """Get the Generic instances for the current typevars."""
        return "_coconut.typing.Generic[" + ", ".join(self.get_typevar_args()) + "]"

    def get_typevar_args(self):
        """Get the arguments to subscript a generic class with for the current typevars."""
        internal_assert(self.target_info < (3, 12), "get_typevar_args should only be used on targets < 3.12")
        typevar_info = self.current_parsing_context("typevars")
        internal_assert(typevar_info is not None, "get_typevar_args called with no typevars")
        generics = []
        for TypeVarFunc, name in typevar_info["new_typevars"]:
            if TypeVarFunc in ("TypeVar", "ParamSpec"):
                generics.append(name)
            elif TypeVarFunc == "TypeVarTuple":
                if self.target_info >= (3, 11):
                    generics.append("*" + name)
                else:
                    generics.append("_coconut.typing.Unpack[" + name + "]")
            else:
                raise CoconutInternalException("invalid TypeVarFunc", TypeVarFunc, "(", name, ")")
        return generics

    def type_alias_stmt_handle(self, original, loc, tokens):
        """Handle type alias statements."""
        if len(tokens) == 2:
            name, typedef = tokens
            paramdefs = ()
        else:
            name, paramdefs, typedef = tokens

        # paramdefs are type params on >= 3.12 and type var assignments on < 3.12
        if self.target_info >= (3, 12):
            if paramdefs:
                name += "[" + ", ".join(paramdefs) + "]"
            return "type " + name + " = " + self.wrap_typedef(typedef, for_py_typedef=True)

        type_params = None
        if paramdefs:
            typevar_info = self.current_parsing_context("typevars")
            internal_assert(typevar_info is not None, "missing typevars for type alias with type params", tokens)
            type_params = "(" + ", ".join(typevar for _, typevar in typevar_info["new_typevars"]) + ",)"

        # variable annotations need 3.6+, and names declared global or nonlocal can't be annotated
        if self.target_info >= (3, 6) and not re.search(r"\b(?:global|nonlocal)\b[^\n]*\b" + re.escape(name) + r"\b", original):
            type_alias_def = name + ": _coconut.typing.TypeAlias = " + self.wrap_typedef(typedef, for_py_typedef=False)
        # otherwise, with --no-wrap-types, TypeAlias goes in a type comment instead
        elif self.no_wrap:
            type_alias_def = name + " = " + self.wrap_typedef(typedef, for_py_typedef=False) + self.wrap_type_comment("_coconut.typing.TypeAlias")
        # but without it, the value is a string (so that it can refer to what's defined later), which Pyright doesn't take as
        #  a type alias with TypeAlias in a type comment, so type checkers are shown a TypeAliasType instead, which MyPy and
        #  Pyright both treat as a type alias (with the given type parameters) whose value can be a string
        else:
            type_alias_def = (
                name + ' = _coconut.TypeAliasType("' + name + '", '
                + self.wrap_typedef(typedef, for_py_typedef=False)
                + ("" if type_params is None else ", type_params=" + type_params)
                + ")"
            )

        # with --no-wrap-types, the value is evaluated right away, as with any other assignment
        if self.no_wrap:
            return "".join(paramdefs) + type_alias_def

        # otherwise, type checkers see a plain type alias, but at runtime, as on 3.12+, the value is only evaluated when it's accessed
        #  (the header defines TYPE_CHECKING, and pyright only recognizes the bare name, not _coconut.typing.TYPE_CHECKING)
        type_alias_args = [
            repr(name),
            self.wrap_typedef(typedef, for_py_typedef=False, duplicate=True, for_runtime=True),
            "_coconut.globals()",
        ]
        closure_names = get_annotation_names(self.reformat(typedef, ignore_errors=True))
        scope_kind = self.annotation_scope_kind()
        if scope_kind == "class":
            type_alias_args.append("_coconut.locals()")
            type_alias_args.append(self.closure_dict_str(closure_names) if self.parsing_context["func"] else "None")
        elif scope_kind == "function":
            type_alias_args.append("None")
            type_alias_args.append(self.closure_dict_str(closure_names))
        else:
            type_alias_args.append("None")
            type_alias_args.append("None")
        if type_params is not None:
            type_alias_args.append(type_params)
        while type_alias_args[-1] == "None":
            type_alias_args.pop()
        return "".join(paramdefs) + handle_indentation(
            """
if TYPE_CHECKING:
    {type_alias_def}
else:
    {name} = _coconut_type_alias({type_alias_args})
            """,
            add_newline=True,
        ).format(
            type_alias_def=type_alias_def,
            name=name,
            type_alias_args=", ".join(type_alias_args),
        )

    def where_item_handle(self, tokens):
        """Manage where items."""
        where_context = self.current_parsing_context("where")
        internal_assert(not where_context["assigns"], "invalid where_context", where_context)
        where_context["assigns"] = set()
        return tokens

    def match_expr_where_handle(self, tokens):
        """Process the where block of a match expression, which comes after what uses its names."""
        return [" ".join(sorted(self.current_parsing_context("where")["assigns"]))] + list(tokens)

    @contextmanager
    def where_stmt_manage(self, original, loc, item, assigns=None):
        """Manage where statements."""
        with self.add_to_parsing_context({
            "where": {
                # what the block assigns to (or None while handling the statement)
                "assigns": assigns,
                "scope": self.current_parsing_context("scope"),
                # {the location of each import in the block: the submodules it imports} (see renamed_submodules_code)
                "submodules": {},
            },
        }):
            yield

    def match_expr_where_manage(self, original, loc, item):
        """Manage the where block of a match expression (only the block itself is in the context)."""
        return self.where_stmt_manage(original, loc, item, assigns=set())

    @contextmanager
    def stmt_warnings_manage(self, original, loc, tokens):
        """Manage the final evaluation of a statement such that the warnings from handling it are only shown if
        it doesn't turn out to have a syntax error in it (as in 'xs[0] = .a[0 1]' with --pure, where the mutation
        is found before the missing comma), since a statement with a syntax error in it just gets that error.

        (The warnings of the statements in a statement's body are shown when those statements are evaluated.)"""
        shown_warnings = self.shown_warnings.copy()
        stmt_warnings, self.stmt_warnings = self.stmt_warnings, []
        dont_reuse_count = dont_reuse_failures_over.count
        try:
            yield
        except CoconutException:
            # (a warning that doesn't get shown here shouldn't count as shown)
            self.shown_warnings = shown_warnings
            raise
        else:
            for warning in self.stmt_warnings:
                logger.warn_err(warning)
            # (what's done in an inner parse, such as that of an f-string's expressions, is done at its own locations
            #  in its own text, but it's done here in this one, so that the failures this statement is in mustn't be
            #  reused either)
            if dont_reuse_failures_over.count != dont_reuse_count:
                dont_reuse_failures_over(original, loc)
        finally:
            self.stmt_warnings = stmt_warnings

    @contextmanager
    def unparsed_stmt_start_manage(self, original, loc, item):
        """Manage the handling of the part of a statement that could be parsed when the statement couldn't be, which
        is only handled for the syntax errors in it: what could be parsed isn't necessarily what's there (e.g. the
        'a.b' of an 'a.b(...)' with a syntax error in the '...' is no expression statement), so no style errors, no
        warnings, and no names are to come of it."""
        # (a warning that doesn't get shown here shouldn't count as shown)
        shown_warnings, self.shown_warnings = self.shown_warnings, self.shown_warnings.copy()
        try:
            with self.disable_checks():
                with logger.collect_warnings():
                    yield
        finally:
            self.shown_warnings = shown_warnings

    def process_deferred_code(self, code):
        """Process all the deferred code in the given compiled code so that the names in all of it can be renamed, after which
        it has to be wrapped as an early passthrough, so that it doesn't get processed again."""
        code = self.deferred_code_proc(code)
        # nested where statements, etc. are early passthroughs, which have to be unwrapped first
        #  so that the names get renamed inside of them too
        while early_passthrough_wrapper in code:
            code = self.base_passthrough_repl(code, wrap_char=early_passthrough_wrapper)
        return code

    def where_stmt_handle(self, original, loc, tokens):
        """Process where statements."""
        main_stmt, body_stmts = tokens

        where_assigns = self.current_parsing_context("where")["assigns"]
        internal_assert(lambda: where_assigns is not None, "missing where_assigns")

        where_init = "".join(body_stmts)
        # the main statement goes after the where block, but still needs the line number of its own line
        #  (unless it already has one, as with the result of a block where statement),
        #  after which we go back to the last line of the where block for whatever comes next
        if self.ln_number_regex.search(main_stmt):
            where_final = main_stmt + "\n"
        else:
            where_final = self.back_to_last_line_number(
                self.mark_lines_with_ln(main_stmt, lineno(loc, original)) + "\n",
                original,
                loc,
                code_before=where_init,
            )
        return self.add_where_block(original, loc, where_assigns, where_init, where_final)

    def add_where_block(self, original, loc, where_assigns, where_init, main_stmt, value_code=""):
        """Put where_init, the code of a where block that binds the names in where_assigns, before the code of the statement
        it's for, with its variables renamed in both. value_code is any code that gets the value for main_stmt, everything in
        which uses the block's variables, even if it assigns to them too (as an assignment expression in main_stmt does)."""
        out = where_init + value_code + main_stmt
        if not where_assigns:
            return out.replace(where_target_prefix, "")

        parts = [self.process_deferred_code(part) for part in (where_init, value_code, main_stmt)]

        # (where_assigns also has the names that anything inside of the block binds in a scope of its own)
        scope = self.current_parsing_context("scope")
        scope_kwargs = {"in_module": scope["parent"] is None, "in_class": scope.get("is_class", False)}
        # (all the code in value_code can be seen now, so this is where the marks for the names of cases in it are handled)
        parts[1] = separate_case_names(self, parts[1], **scope_kwargs)
        renamer = WhereRenamer(self, where_assigns, **scope_kwargs)
        out = "".join(renamer.rename(*parts, get_new_name=lambda name: self.get_temp_var(("where", name), loc)))

        # keep the final newline outside of the passthrough so that the next statement
        #  starts on its own line (otherwise e.g. a following function definition breaks)
        internal_assert(out.endswith("\n"), "invalid where statement output", out)
        return self.wrap_passthrough(out[:-1], early=True) + "\n"

    def block_where_stmt_handle(self, original, loc, tokens):
        """Process block where statements (<lhs> = where: <stmts> <result expr>)."""
        lhs_tokens, body_stmts, result = tokens
        main_stmt = "".join(lhs_tokens) + " = " + result.rstrip("\n")
        return self.where_stmt_handle(original, loc, [main_stmt, body_stmts])

    @property
    def in_method(self):
        """Determine if currently in a method."""
        cls_context = self.current_parsing_context("class")
        return cls_context is not None and cls_context["name"] is not None and cls_context["in_method"]

    @contextmanager
    def scope_manage(self, original=None, loc=None, item=None):
        """Manage a context that opens a new scope."""
        prev_typevar_info = self.current_parsing_context("typevars")
        with self.add_to_parsing_context({
            "scope": self.get_empty_scope(),
            "typevars": {
                "all_typevars": {} if prev_typevar_info is None else prev_typevar_info["all_typevars"].copy(),
                "new_typevars": [],
                "typevar_locs": {},
                # the names that the bounds, constraints, and defaults of each of new_typevars look up
                "referenced_names": {},
                # the names of the scope's own type parameters on 3.12+, where they aren't defined outside of it
                "own_type_params": [],
            },
        }):
            yield

    @contextmanager
    def loop_manage(self, original, loc, item, kind, part):
        """Manage a part of a loop that runs on every iteration: the target of a for loop (part="target"), the condition
        of a while loop (part="cond"), or the body of either (part="body"), where whatever binds a name in the loop's own
        scope rebinds it on every iteration (see binding_loop)."""
        with self.add_to_parsing_context({
            "loop": {
                "kind": kind,
                "part": part,
                "scope": self.current_parsing_context("scope"),
                # (how many function, class, lambda, and comprehension bodies were around the loop)
                "expr_scope_depth": len(self.parsing_context["expr_scope"]),
            },
        }):
            yield

    def root_scope(self, scope):
        """Get the outermost scope around the given scope (that of the module, or of an inner environment)."""
        while scope["parent"] is not None:
            scope = scope["parent"]
        return scope

    def outside_f_strs(self, scope):
        """Get the scope that what's assigned in the given scope is assigned in, which, for the scope of an expression in
        an f-string (see inner_environment), is the one that the f-string is in."""
        while scope.get("outside_f_str") is not None:
            scope = scope["outside_f_str"]
        return scope

    def is_implicit_lambda_param(self, original, expr_setnames_context):
        """Whether a '_' that's read here, in the given expr_setnames context (see has_expr_setname_manage), is the
        parameter of an implicit lambda, as in '=> _ + 1', rather than a '_' bound by a lambda or comprehension around it
        or outside of any of them."""
        context = expr_setnames_context
        while context is not None:
            if self.implicit_lambda_start_regex.match(original, context["loc"]):
                if not context["outside"]:
                    return True
            elif wildcard in context["new_names"]:
                return False
            context = context["parent"]
        return False

    loop_alternatives_hint = (
        "use a comprehension, recursion, or a built-in like 'map', 'filter', 'reduce', 'scan', 'iterate', or 'unfold'"
        + " instead of the loop, or 'consume(map(f, xs))' for side effects"
    )

    def loop_binding_warning(self, name, is_final, loop_context, original, loc, endpoint, raise_err_func, root_scope):
        """Warn about the name at loc, which is final or else being checked by --pure mode, being bound on every iteration
        of the loop of loop_context (see binding_loop), or, in strict mode, get an error for name_handle to return.

        Returns (whether the binding is reported, the error or None)."""
        if self.has_noqa_comment(original, loc):
            return False, None
        if name in self.operators:
            what = "custom operator '{op}'".format(op=self.unmangle_custom_ops(name))
        else:
            what = "variable '{name}'".format(name=name)
        loop = "the {kind} loop {binding}".format(
            kind=loop_context["kind"],
            binding={
                "target": "that binds it",
                "cond": "whose condition binds it",
                "body": "it's bound in",
            }[loop_context["part"]],
        )
        if is_final:
            msg = "final {what} is rebound on every iteration of {loop} (which will be an error in Coconut v4; remove 'final', or {hint})"
        else:
            msg = "disallowed rebinding of {what} on every iteration of {loop} (all variable reassignment is prohibited in --pure mode; {hint})"
        msg = msg.format(what=what, loop=loop, hint=self.loop_alternatives_hint)
        kwargs = dict(noqa_able=True, pure_err=not is_final, endpoint=endpoint)
        # (handlers can also run for parses that don't get used, as greedy ones, such as those for the names of classes and
        #  of final variables, do, and as any handler can inside of a greedy one, such as the one for a lambda that a
        #  parenthesized assignment expression gets parsed as first, so, without errors to wrap, the warnings wait until
        #  everything has been parsed, which also shows each one only once)
        if not self.strict:
            root_scope["callbacks"].append(partial(self.strict_err_or_warn, msg, original, loc, ln=self.outer_ln, **kwargs))
            return True, None
        return True, self.strict_err_or_warn(msg, original, loc, raise_err_func=raise_err_func, **kwargs)

    def binding_loop(self, var_scope, is_namedexpr_target):
        """Get the context (see loop_manage) of the innermost loop that a name being bound in var_scope here is bound on every
        iteration of, or None: the loop has to be in var_scope itself, rather than around a function or class (with its own
        scope) that the name is bound in, nor around an expression lambda that the name is bound in (as an assignment
        expression's target can be), which binds it anew every time it's called, as does a comprehension the names that it
        binds itself (such as those of a pattern in a match comprehension), though not the target of an assignment expression
        in it, which is bound in the scope around it."""
        expr_scopes = self.parsing_context["expr_scope"]
        for loop_context in reversed(self.parsing_context["loop"]):
            if loop_context["scope"] is var_scope:
                inner_expr_scopes = expr_scopes[loop_context["expr_scope_depth"]:]
                if "lambda" in inner_expr_scopes or "comprehension" in inner_expr_scopes and not is_namedexpr_target:
                    return None
                return loop_context
        return None

    @contextmanager
    def class_manage(self, original, loc, item):
        """Manage the class parsing context."""
        cls_stack = self.parsing_context["class"]
        if cls_stack:
            cls_context = cls_stack[-1]
            if cls_context["name"] is None:  # this should only happen when the managed class item will fail to fully parse
                name_prefix = cls_context["name_prefix"]
            elif cls_context["in_method"]:  # if we're in a function, we shouldn't use the prefix to look up the class
                name_prefix = ""
            else:
                name_prefix = cls_context["name_prefix"] + cls_context["name"] + "."
        else:
            name_prefix = ""
        cls_stack.append({
            "name_prefix": name_prefix,
            "name": None,
            "in_method": False,
            "loc": loc,
        })
        try:
            # handles support for class type variables and opens a new scope
            with self.scope_manage():
                # (a class's names aren't visible in the functions defined in it; see is_imported_module)
                self.current_parsing_context("scope")["is_class"] = True
                with self.add_to_parsing_context({"expr_scope": "class"}):
                    yield
        finally:
            cls_stack.pop()

    @contextmanager
    def union_variant_manage(self, original, loc, item):
        """Manage the class parsing context for the variants of unions (and case data), which are
        defined alongside their base class rather than inside of it."""
        # variants are defined in the scope enclosing the union,
        #  but they still see its type parameters (which live in "typevars")
        cls_stack = self.parsing_context["class"]
        scope_stack = self.parsing_context["scope"]
        outer_class = cls_stack.pop() if cls_stack else None
        outer_scope = scope_stack.pop() if scope_stack else None
        variant_class = None
        try:
            with self.class_manage(original, loc, item):
                variant_class = self.current_parsing_context("class")
                # names visible in the union (e.g. its type parameters) are visible in its variants
                variant_scope = self.current_parsing_context("scope")
                if outer_scope is not None and outer_scope["all_vars"] is not None and variant_scope["all_vars"] is not None:
                    variant_scope["all_vars"].update(outer_scope["all_vars"])
                yield
                # the variants are made in the handler for the (outermost) union, so the type variables
                #  that go before them (see class_typevar_defs) go before the union
                if outer_class is not None:
                    for typevar_defs, referenced_names in self.current_parsing_context("class").get("hoisted_typevar_defs", ()):
                        self.add_hoisted_typevar_defs(outer_class, typevar_defs, referenced_names)
        finally:
            if outer_scope is not None:
                scope_stack.append(outer_scope)
            if outer_class is not None:
                cls_stack.append(outer_class)
                # (which is needed to make the variant, in the handler for the (outermost) union; see make_union)
                if variant_class is not None:
                    outer_class.setdefault("variant_classes", {})[variant_class["name"]] = variant_class

    @contextmanager
    def func_manage(self, original, loc, item, is_async=False, is_stmt_lambda=False):
        """Manage the function parsing context."""
        if is_stmt_lambda:
            is_async = self.stmt_lambdef_async_regex.match(original, loc) is not None
        cls_context = self.current_parsing_context("class")
        # whether the function is defined directly in a class body, and inside of another function
        in_class_body = cls_context is not None and not cls_context["in_method"]
        in_function = bool(self.parsing_context["func"])
        if cls_context is not None:
            in_method, cls_context["in_method"] = cls_context["in_method"], True
        # (match, not search, since searching ahead for the next def at every place a function could start is quadratic)
        func_name_match = self.funcdef_name_regex.match(original, loc)
        func_name = (func_name_match.group(1) or func_name_match.group(2)) if func_name_match else None
        # (the match includes the function's decorators, since loc is where they start)
        takes_cls = in_class_body and not is_stmt_lambda and func_name_match is not None and (
            func_name in implicit_cls_methods
            or self.classmethod_decorator_regex.search(func_name_match.group(0)) is not None
        )
        try:
            # handles support for function type variables and opens a new scope
            with self.scope_manage():
                with self.add_to_parsing_context({
                    "func": {
                        "name": func_name,
                        # whether it's a method that takes its class as its first argument (see match_func_first_arg)
                        "takes_cls": takes_cls,
                        "in_class_body": in_class_body,
                        "in_function": in_function,
                        "is_async": is_async,
                        "is_stmt_lambda": is_stmt_lambda,
                    },
                    "expr_scope": "function",
                }):
                    yield
        finally:
            if cls_context is not None:
                cls_context["in_method"] = in_method

    @contextmanager
    def case_funcdef_clause_manage(self, original, loc, item, is_type=False):
        """Manage the scope for each case clause in a case def (and, for its type(...) signatures,
        which only type checkers see, the defaults of their parameters; see param_default_handle)."""
        context = {
            # (with {the location of each import in the case: the submodules it imports}; see renamed_submodules_code)
            "scope": dict(self.get_empty_scope(), case_submodules={}),
        }
        if is_type:
            # (how deep in functions and lambdas the signature's own parameters are, so that the
            #  parameters of any lambda in it don't count as the signature's)
            context["case_def_type"] = (len(self.parsing_context["func"]), len(self.parsing_context["expr_setnames"]))
        if context["scope"]["parent"] is not None:
            context["scope"]["parent"].setdefault("case_scopes", []).append(context["scope"])
        with self.add_to_parsing_context(context):
            yield

    @contextmanager
    def has_expr_setname_manage(self, original, loc, item, is_lambda=False):
        """Handle parses that can assign expr_setname (lambdas and comprehensions)."""
        is_implicit_lambda = is_lambda and self.implicit_lambda_start_regex.match(original, loc)
        with self.add_to_parsing_context({
            "expr_setnames": {
                "parent": self.current_parsing_context("expr_setnames"),
                "new_names": set((wildcard,) if is_implicit_lambda else ()),
                "namedexpr_targets": set(),
                "callbacks": [],
                "loc": loc,
                # whether what's being parsed is evaluated outside of the lambda or comprehension (see outside_expr_scope_manage)
                "outside": 0,
                "first_iterable_loc": None,
            },
            "expr_scope": "lambda" if is_lambda else "comprehension",
        }):
            yield

    @contextmanager
    def except_guard_manage(self, original, loc, item):
        """Manage the header of an except clause with a guard (see except_guard_header_handle)."""
        with self.add_to_parsing_context({"except_guard": {}}):
            with self.has_expr_setname_manage(original, loc, item):
                yield

    @contextmanager
    def except_guard_setname_manage(self, original, loc, item):
        """Manage the name of an except clause with a guard, which is bound outside of the guard as well as in it."""
        guard_scope = self.parsing_context["expr_scope"].pop()
        try:
            yield
        finally:
            self.parsing_context["expr_scope"].append(guard_scope)

    @contextmanager
    def outside_expr_scope_manage(self, expr_setnames_context):
        """Mark what's parsed inside as evaluated outside of the given lambda or comprehension, such
        that it can't see that lambda or comprehension's variables (if expr_setnames_context is not None)."""
        if expr_setnames_context is None:
            yield
        else:
            expr_setnames_context["outside"] += 1
            try:
                yield
            finally:
                expr_setnames_context["outside"] -= 1

    @contextmanager
    def comp_it_item_manage(self, original, loc, item):
        """Manage comprehension iterables, which can't contain assignment expressions, and the first of
        which is evaluated outside of the comprehension."""
        expr_setnames_context = self.current_parsing_context("expr_setnames")
        is_first = False
        if expr_setnames_context is not None:
            if expr_setnames_context["first_iterable_loc"] is None:
                expr_setnames_context["first_iterable_loc"] = loc
            is_first = expr_setnames_context["first_iterable_loc"] == loc
        with self.no_assignment_expr_manage(original, loc, item):
            with self.outside_expr_scope_manage(expr_setnames_context if is_first else None):
                yield

    @contextmanager
    def lambda_param_default_manage(self, original, loc, item):
        """Manage the defaults of a lambda's parameters, which are evaluated outside of the lambda."""
        with self.outside_expr_scope_manage(self.current_parsing_context("expr_setnames")):
            yield

    @contextmanager
    def outside_func_manage(self):
        """Manage parts of a function's definition that are evaluated outside of the function."""
        func_context = self.parsing_context["func"].pop()
        cls_context = self.current_parsing_context("class")
        if cls_context is not None:
            in_method, cls_context["in_method"] = cls_context["in_method"], not func_context["in_class_body"]
        try:
            with self.add_to_parsing_context({"outside_func": func_context}):
                yield
        finally:
            if cls_context is not None:
                cls_context["in_method"] = in_method
            self.parsing_context["func"].append(func_context)

    @contextmanager
    def param_default_manage(self, original, loc, item):
        """Manage the defaults of a function's parameters, which are evaluated outside of the function."""
        expr_scope = self.parsing_context["expr_scope"].pop()
        scope = self.parsing_context["scope"].pop()
        try:
            with self.outside_func_manage():
                yield
        finally:
            self.parsing_context["scope"].append(scope)
            self.parsing_context["expr_scope"].append(expr_scope)

    @contextmanager
    def decorators_manage(self, original, loc, item):
        """Manage the decorators of a function or class, which are evaluated outside of it."""
        expr_scope = self.parsing_context["expr_scope"].pop()
        scope = self.parsing_context["scope"].pop()
        try:
            if expr_scope == "class":
                cls_context = self.parsing_context["class"].pop()
                try:
                    yield
                finally:
                    self.parsing_context["class"].append(cls_context)
            else:
                internal_assert(expr_scope == "function", "invalid expr_scope for decorators", expr_scope)
                with self.outside_func_manage():
                    yield
        finally:
            self.parsing_context["scope"].append(scope)
            self.parsing_context["expr_scope"].append(expr_scope)

    @contextmanager
    def no_assignment_expr_manage(self, original, loc, item):
        """Manage parses that can't contain assignment expressions (e.g. comprehension iterables)."""
        with self.add_to_parsing_context({"expr_scope": "no_assignment_expr"}):
            yield

    @contextmanager
    def unpack_comp_item_manage(self, original, loc, item):
        """Manage the unpacked item of a PEP 798 comprehension, which becomes a comprehension iterable below 3.15."""
        if self.target_info >= (3, 15):
            yield
        else:
            with self.no_assignment_expr_manage(original, loc, item):
                yield

    def in_async_func_body(self):
        """Determine whether the code being compiled is directly in the body of an async function
        (and not in a lambda, comprehension, or class inside of it)."""
        for scope in reversed(self.parsing_context["expr_scope"]):
            if scope != "no_assignment_expr":
                if scope != "function":
                    return False
                break
        else:
            return False
        func_context = self.current_parsing_context("func")
        return func_context is not None and func_context["is_async"]

    def can_use_assignment_expr(self):
        """Determine whether the code being compiled can contain an assignment expression here."""
        if self.target_info < (3, 8) or self.current_parsing_context("typedef") is not None:
            return False
        scopes = self.parsing_context["expr_scope"]
        if "no_assignment_expr" in scopes:
            return False
        # assignment expressions in comprehensions bind in the enclosing scope, which can't be a class body
        in_comprehension = False
        for scope in reversed(scopes):
            if scope == "comprehension":
                in_comprehension = True
            elif scope == "class":
                return not in_comprehension
            else:
                return True
        return True

    def match_func_params_annotated(self):
        """Determine whether the parameters of pattern-matching functions are annotated as Any (see get_match_func_paramdef)."""
        # (_coconut.typing.Any is only available at runtime from 3.5 on)
        return self.target_info >= (3, 5)

    def get_match_func_paramdef(self, first_arg=match_first_arg_var):
        """Get the parameters of a pattern-matching function whose first parameter, if it has one, is called first_arg (see
        match_func_first_arg).

        Where the target allows it, they're annotated as Any, which keeps type checkers from treating the first one
        as self in methods (when it can be anything the patterns match) and lets them infer return types from the body
        (which they don't do from each call for a function this complex), except for the first parameter of a method
        that takes its class first, which type checkers should see as the class."""
        if first_arg is None:
            return typed_match_args_paramdef if self.match_func_params_annotated() else match_args_paramdef
        if first_arg == match_cls_arg_var:
            return typed_cls_match_func_paramdef if self.match_func_params_annotated() else cls_match_func_paramdef
        internal_assert(first_arg == match_first_arg_var, "invalid first parameter of a pattern-matching function", first_arg)
        return typed_match_func_paramdef if self.match_func_params_annotated() else match_func_paramdef

    # (__class__ as a variable, rather than as an attribute)
    class_cell_regex = lazy_compile_regex(r"(?<![\w.])__class__\b")

    def match_func_first_arg(self, original):
        """Get what the first parameter of the pattern-matching function being defined is called, or None if it doesn't have
        one, since it's slower to have one, and only super() needs it, which gets the object from the first parameter of the
        function that it's in, and so can only be used in a class (or where a function that this one is in defines __class__).

        For a method that takes its class as its first argument (__new__, __init_subclass__, __class_getitem__, or a class
        method), that's __cls, since type checkers require a name like cls there (and, unlike cls, Python mangles __cls in a
        class body, so a keyword argument named cls still goes to the patterns); otherwise, it's a reserved name. Either way,
        the patterns bind their own names."""
        func_context = self.current_parsing_context("func")
        if func_context is not None and func_context["takes_cls"]:
            return match_cls_arg_var
        elif (
            self.current_parsing_context("class") is None
            and not (func_context is not None and func_context["in_function"] and self.class_cell_regex.search(original))
        ):
            return None
        else:
            return match_first_arg_var

    def assignment_exprs_bind_in_class_body(self):
        """Determine whether an assignment expression here would bind its name directly in a class body."""
        scopes = self.parsing_context["expr_scope"]
        return bool(scopes) and scopes[-1] == "class"

    def repeats_pattern_name(self, original, loc, name, pattern_start, prev_locs):
        """Determine whether the name bound at loc repeats a name that the same whole pattern, which starts at
        pattern_start, bound before it, given the locs where the name was bound before, as in 'Rect(w, w)', where
        the second w checks that it matches the same value as the first rather than binding w again."""
        if pattern_start is None or self.namedexpr_op_regex.match(original, loc + len(name)):
            return False
        return any(
            pattern_start <= prev_loc < loc
            # (the target of an assignment expression in the pattern, as in a view pattern's function, isn't one of
            #  the pattern's names)
            and not self.namedexpr_op_regex.match(original, prev_loc + len(name))
            for prev_loc in prev_locs
        )

    def name_handle(self, original, loc, tokens, assign=False, outer_setname=False, expr_setname=False, classname=False, is_final=False, is_module=False):
        """Handle the given base name (see base_name_handle).

        The names of classes and of final variables and the names that expressions bind (the parameters of lambdas,
        the variables of comprehensions, and the targets of assignment expressions) are handled greedily, as soon as
        they're parsed, so their handlers also run for parses that don't get used. What they find is an error with
        --strict, which gets wrapped so that it's only raised if the parse gets used, so, without --strict, the warnings
        they find go with what they return, in a WarningsNode, which shows them only once the parse it's in is final
        (see greedy_name_warnings_handle), rather than right away (or not at all)."""
        if not (USE_COMPUTATION_GRAPH and not self.strict and (classname or expr_setname or is_final)):
            return self.base_name_handle(original, loc, tokens, assign, outer_setname, expr_setname, classname, is_final, is_module)
        warnings = []
        collected_name_warnings, self.collected_name_warnings = self.collected_name_warnings, warnings
        try:
            result = self.base_name_handle(original, loc, tokens, assign, outer_setname, expr_setname, classname, is_final, is_module)
        finally:
            self.collected_name_warnings = collected_name_warnings
        if not warnings or isinstance(result, ExceptionNode):
            return result
        # (relative to loc, since incremental parsing can reuse what's returned here at a different loc)
        relative_warnings = []
        for message, warning_loc, kwargs in warnings:
            relative_kwargs = []
            for key, value in sorted(kwargs.items()):
                if key == "endpoint" and isinstance(value, int) and not isinstance(value, bool):
                    key, value = "endpoint_offset", value - loc
                relative_kwargs.append((key, value))
            relative_warnings.append((message, warning_loc - loc, tuple(relative_kwargs)))
        show_warnings = ComputationNode(
            self.method("greedy_name_warnings_handle", warnings=tuple(relative_warnings)),
            original,
            loc,
            ParseResults([]),
            trim_arity=False,
        )
        return WarningsNode(result, (show_warnings,))

    def greedy_name_warnings_handle(self, original, loc, tokens, warnings):
        """Show the warnings that the handler of a name that gets handled greedily found (see name_handle), now that
        the parse that it's in is final."""
        for message, loc_offset, kwargs in warnings:
            kwargs = dict(kwargs)
            if "endpoint_offset" in kwargs:
                kwargs["endpoint"] = loc + kwargs.pop("endpoint_offset")
            self.syntax_warning(message, original, loc + loc_offset, **kwargs)

    def base_name_handle(self, original, loc, tokens, assign=False, outer_setname=False, expr_setname=False, classname=False, is_final=False, is_module=False):
        """Handle the given base name."""
        if classname:
            internal_assert(outer_setname and not expr_setname, "classname should always imply outer_setname", tokens)
        if outer_setname or expr_setname:
            internal_assert(assign, "classname/funcname/expr_setname should always imply assign", tokens)
        if is_final:
            internal_assert(assign and not expr_setname, "only setnames should ever be final", tokens)

        name, = tokens

        if name.startswith("\\"):
            name = name[1:]
            escaped = True
        else:
            escaped = False

        if self.disable_name_check:
            return name

        # these are all handled greedily, so they should always be wrapped
        is_greedy = classname or expr_setname or is_final
        # use this for all errors here to make sure we don't raise spurious errors
        local_raise_or_wrap_error = partial(
            self.raise_or_wrap_error,
            always_wrap=is_greedy,
        )

        # where the name starts and ends in the source (the loc of a name declared final with 'final <name>' is
        #  that of its 'final')
        name_start = loc
        if not original.startswith(("\\" if escaped else "") + name, loc):
            final_kwd_match = self.final_kwd_regex.match(original, loc)
            if final_kwd_match:
                name_start = final_kwd_match.end()
        name_end = name_start + len(name) + (1 if escaped else 0)

        if not escaped:
            typevar_info = self.current_parsing_context("typevars")
            if typevar_info is not None:
                typevars = typevar_info["all_typevars"]
                if name in typevars:
                    # if we're looking at the same position where the typevar was defined,
                    #  then we shouldn't treat this as a typevar, since then it's either
                    #  a reparse of a setname in a typevar, or not a typevar at all
                    typevar_loc = typevar_info["typevar_locs"].get(name, None)
                    if typevar_loc != loc:
                        if assign:
                            if typevar_loc is not None and is_same_bracket_level(original, typevar_loc, loc):
                                return local_raise_or_wrap_error(
                                    CoconutSyntaxError,
                                    "duplicate type parameter '{name}'".format(name=name),
                                    original,
                                    loc,
                                    endpoint=loc + len(name) if original.startswith(name, loc) else None,
                                )
                            # type parameters are renamed on targets below 3.12 (the only targets where they're
                            #  in typevar_info), so they can't be reassigned (e.g. by a comprehension) there
                            return local_raise_or_wrap_error(
                                CoconutTargetError,
                                "found Python 3.12 reassignment of type parameter '{name}'".format(name=name),
                                original,
                                loc,
                                target="312",
                                endpoint=loc + len(name) if original.startswith(name, loc) else None,
                            )
                        # note that this is the one case where we return early that isn't an error
                        return typevars[name]

        # register non-mid-expression variable assignments inside of where statements for later mangling
        if assign and not expr_setname:
            for where_context in self.parsing_context["where"]:
                if where_context["assigns"] is not None:
                    where_context["assigns"].add(name)

        cls_context = self.current_parsing_context("class")
        expr_setnames_context = self.current_parsing_context("expr_setnames")

        if classname:
            self.internal_assert(cls_context is not None, original, loc, "found classname outside of class", tokens)
            cls_context["name"] = name

        if expr_setname:
            self.internal_assert(expr_setnames_context is not None, original, loc, "found expr_setname outside of has_expr_setname_manage", tokens)
            expr_setnames_context["new_names"].add(name)

        scope = self.current_parsing_context("scope")
        self.internal_assert(scope is not None, original, loc, "no scope context")

        # whether this is the first time that a handler that isn't greedy has handled the name here (since the greedy ones
        #  for the same name can also handle it in parses that don't get used, as for the parameters of a lambda that an
        #  assignment expression gets parsed as first, which mustn't keep the warnings about it from being shown)
        handled_key = (assign, loc, self.f_str_expr_key)
        is_new = handled_key not in self.name_info[name]["handled"]
        if not is_greedy:
            self.name_info[name]["handled"].add(handled_key)

        # track assigned/referenced early so that even if we return early with an
        #  error, the name is marked as used (e.g. for unused import checking)
        #  (what's in an f-string is where the f-string is)
        outer_original, outer_loc = outer_text(original, loc)
        if assign:
            self.name_info[name]["assigned"].add(outer_loc)
            self.name_info[name]["expr_assigned" if expr_setname else "stmt_assigned"].add(outer_loc)
            if expr_setname and outer_original is not original:
                self.name_info[name]["f_str_expr_assigned"].add((outer_loc, loc))
            # (assignments in the module's own scope, rather than to, say, the parameters of a function or lambda defined
            #  in it or the variables of a comprehension in it)
            assigned_scope = scope["parent"] if outer_setname else self.outside_f_strs(scope)
            if not expr_setname and assigned_scope is not None and assigned_scope["parent"] is None:
                self.name_info[name]["module_assigned"].add(outer_loc)
            if (
                outer_setname
                and scope["parent"] is not None
                and scope["parent"]["all_vars"] is not None
            ):
                scope["parent"]["all_vars"].add(name)
            elif not expr_setname:
                var_scope = self.outside_f_strs(scope)
                if var_scope["all_vars"] is not None:
                    var_scope["all_vars"].add(name)
        else:
            self.name_info[name]["referenced"].add(outer_loc)
            # globals() and enum.global_enum can define names that undefined name checking can't see
            #  (as in 'globals().update(...)')
            if not escaped and (
                name == "global_enum"
                or name == "globals" and self.globals_call_modifying_regex.match(original, loc + len(name))
            ):
                self.globals_modified = True

        # the scope that the name is assigned in, which for the name of a function or class (or a type alias)
        #  is the one around the scope of its own that it's parsed in
        #  (but not for the first name of a dotted function name, as in 'def obj.method(...)', which isn't assigned)
        var_scope = (
            scope["parent"] if (
                outer_setname
                and scope["parent"] is not None
                and not self.dotted_name_rest_regex.match(original, loc + len(name))
            ) else scope
        )

        # where the innermost whole pattern that the name is bound in starts, if any (a name repeated in one pattern, as in
        #  'Rect(w, w)', checks that each occurrence matches the same value, rather than binding the name again)
        pattern_start = current_pattern_start() if assign and not expr_setname and not outer_setname else None

        # final variable checking (setting final_vars happens at the end)
        final_vars = var_scope["final_vars"]
        final_def_locs = var_scope["final_def_locs"]
        if (
            assign
            and not escaped
            # at least on py3, expr_setnames shadow rather than overwrite, so we allow them
            and not expr_setname
            and name in final_vars
            and final_vars[name] != loc  # allow reassign in same loc (speculative parsing duplicate)
            and not self.repeats_pattern_name(original, loc, name, pattern_start, (final_vars[name],))
        ):
            # (as in --pure mode, which makes every name final, a definition of a name that a final definition bound
            #  can add to it, with 'addpattern def', '@overload', or a property's '.setter', '.getter', or '.deleter',
            #  but can't replace it; see the pure variable checking below)
            redefines = outer_setname and final_vars[name] in final_def_locs
            if not (redefines and self.definition_adds_to_previous(original, name_start, name)):
                if redefines:
                    self.redefinition_err_locs.add(name_start)
                return local_raise_or_wrap_error(
                    CoconutSyntaxError,
                    "disallowed redefinition of final '{name}' (a later definition of a final name can only add to it, with 'addpattern def', '@overload', or a property's '.setter', '.getter', or '.deleter')".format(name=name)
                    if redefines else
                    "disallowed reassignment of final variable '{name}'".format(name=name),
                    original,
                    loc,
                    extra="use explicit '\\{name}' syntax to bypass final checking".format(name=name),
                    endpoint=loc + len(name) if original.startswith(name, loc) else None,
                )

        safe_to_show_warnings = (
            # in strict mode, errors are wrapped and we should always do that
            self.strict
            # in non-strict mode, only check when using computation graph
            or USE_COMPUTATION_GRAPH and (
                # (greedy handlers, which can run more than once for a name, as for parses that don't get used, show their
                #  warnings when what they return gets evaluated, as for each parse that gets used; see name_handle)
                is_greedy
                # and otherwise only if it's a new assignment (to avoid duplicate warnings)
                or is_new
            )
        )

        # a name bound on every iteration of a loop is rebound each time, which, for a final name, will be an error in
        #  Coconut v4, and which --pure mode disallows (other than for _, which is never reassigned in --pure mode)
        loop_reported = False
        loop_context = self.binding_loop(var_scope, self.namedexpr_op_regex.match(original, name_end)) if (
            assign
            and not escaped
            and not expr_setname
            and (is_final or self.pure and name != wildcard)
            # (deleting a name, as in 'del x', doesn't bind it)
            and not self.del_target_prefix_regex.search(original, original.rfind("\n", 0, loc) + 1, loc)
            # (nor does repeating a name in a pattern, as in 'Rect(w, w)', besides the first time)
            and (is_final or not self.repeats_pattern_name(original, loc, name, pattern_start, var_scope["pure_vars"].get(name, ())))
        ) else None
        if loop_context is not None:
            loop_reported, err = self.loop_binding_warning(
                name,
                is_final,
                loop_context,
                original,
                name_start,
                name_end,
                raise_err_func=local_raise_or_wrap_error,
                root_scope=self.root_scope(var_scope),
            )
            if err is not None:
                return err

        # pure variable checking (setting pure_vars happens at the end)
        if self.pure:
            pure_vars = var_scope["pure_vars"]
            pure_def_locs = var_scope["pure_def_locs"]
            set_to_module = self.name_info[name]["set_to_module"]
            if is_module:
                set_to_module.add(loc)
            # names bound in different alternatives, such as the patterns of different cases of
            #  one match block or different patterns of one or pattern, don't reassign each other
            #  (which only goes for the names that the patterns bind, not for the targets of assignment
            #  expressions inside of the patterns, which get assigned even if the pattern doesn't match)
            name_alternatives = () if self.namedexpr_op_regex.match(original, loc + len(name)) else current_alternatives()
            reassigned_locs = [
                prev_loc
                for prev_loc, prev_alternatives in pure_vars.get(name, {}).items()
                if prev_loc != loc  # allow reassign in same loc (speculative parsing duplicate)
                and not are_alternatives(prev_alternatives, name_alternatives)
                # (nor do 'import a.b' and 'import a.c', which both bind a to the same module)
                and not (is_module and prev_loc in set_to_module)
                # (nor do the names of the exceptions in different except clauses of one try statement)
                and not (
                    self.is_except_name(original, loc)
                    and self.is_except_name(original, prev_loc)
                    and self.in_separate_blocks(original, min(prev_loc, loc), max(prev_loc, loc))
                )
            ] if (
                assign
                and not escaped
                and not expr_setname
                and safe_to_show_warnings
                # (a binding that's been reported for rebinding the name on every iteration of a loop gets just that)
                and not loop_reported
                # (only the first occurrence of a name repeated in one pattern binds it, so only it can rebind it)
                and not self.repeats_pattern_name(original, loc, name, pattern_start, pure_vars.get(name, ()))
            ) else ()
            # a definition of a name that another definition bound first can add to it, with 'addpattern def',
            #  '@overload', or a property's '.setter', '.getter', or '.deleter', but can't replace it
            if (
                reassigned_locs
                and outer_setname
                and any(prev_loc in pure_def_locs for prev_loc in reassigned_locs)
                and self.definition_adds_to_previous(original, name_start, name)
            ):
                reassigned_locs = [prev_loc for prev_loc in reassigned_locs if prev_loc not in pure_def_locs]
            if reassigned_locs:
                redefines = outer_setname and all(prev_loc in pure_def_locs for prev_loc in reassigned_locs)
                if redefines:
                    self.redefinition_err_locs.add(name_start)
                is_addpattern_def = outer_setname and self.addpattern_def_name_prefix_regex.match(original[original.rfind("\n", 0, loc) + 1:loc])
                err = self.pure_error(
                    # (there's no explicit syntax to bypass the check for a custom operator's function)
                    "disallowed redefinition of custom operator '{op}' (all variable reassignment is prohibited in --pure mode, so a later definition of a name can only add to it, with 'addpattern def', '@overload', or a property's '.setter', '.getter', or '.deleter')".format(op=self.unmangle_custom_ops(name))
                    if redefines and name in self.operators else
                    "disallowed reassignment of custom operator '{op}' (all variable reassignment is prohibited in --pure mode; try reworking to be more functional)".format(op=self.unmangle_custom_ops(name))
                    if name in self.operators else
                    "disallowed reassignment of variable '{name}' by 'addpattern def' (all variable reassignment is prohibited in --pure mode; {hint})".format(
                        name=name,
                        hint=self.addpattern_def_case_def_hint(name, imported=bool(self.name_info[name]["imported"])),
                    )
                    if is_addpattern_def else
                    "disallowed redefinition of '{name}' (all variable reassignment is prohibited in --pure mode, so a later definition of a name can only add to it, with 'addpattern def', '@overload', or a property's '.setter', '.getter', or '.deleter'; or bypass with explicit '\\{name}' syntax if necessary)".format(name=name)
                    if redefines else
                    "disallowed reassignment of variable '{name}' by a for loop (a for loop's variable stays bound after the loop, so reusing it in a later loop reassigns it, and all variable reassignment is prohibited in --pure mode; give each loop its own variable, or use a comprehension or a built-in such as 'map' or 'filter' instead; or bypass with explicit '\\{name}' syntax if necessary)".format(name=name)
                    if any(self.for_target_after_loop(original, loc, prev_loc) for prev_loc in reassigned_locs) else
                    "disallowed reassignment of variable '{name}' (all variable reassignment is prohibited in --pure mode; try reworking to be more functional or bypass with explicit '\\{name}' syntax if necessary)".format(name=name),
                    original,
                    loc,
                    raise_err_func=local_raise_or_wrap_error,
                    endpoint=loc + len(name) if original.startswith(name, loc) else None,
                )
                if err is not None:
                    return err

        func_context = self.current_parsing_context("func")
        is_class_attr = assign and cls_context and (
            not self.in_method
            and (
                # for classnames, we need special handling for nested classes
                True if not classname
                #  - outer class (len == 1): this is the name of the class, not a class attr
                else False if len(self.parsing_context["class"]) <= 1
                #  - class defined directly in a method (immediate parent has in_method):
                #       not a class attr, this is a variable in the method's local scope
                else False if self.parsing_context["class"][-2].get("in_method")
                #  - nested class as attribute (immediate parent does NOT have in_method):
                #       this is a class attr just like any other
                else True
            )
            # the name of a method is a class attr too (but its parsing context is already the method's)
            or (
                outer_setname
                and not classname
                and func_context is not None
                and func_context["in_class_body"]
                and func_context["name"] == name
            )
        )

        # compiled code checks the bare TYPE_CHECKING (since that's all that type checkers like pyright recognize,
        #  besides typing.TYPE_CHECKING), so it has to stay False at runtime, which importing it from typing,
        #  setting it to typing.TYPE_CHECKING, or setting it to False (as in the usual fallback for when typing
        #  isn't available) keep it
        keeps_type_checking_false = assign and not escaped and name == "TYPE_CHECKING" and self.keeps_type_checking_false(original, loc)
        if assign and not escaped and name == "TYPE_CHECKING" and not keeps_type_checking_false:
            return local_raise_or_wrap_error(
                CoconutSyntaxError,
                "cannot redefine 'TYPE_CHECKING', since Coconut's compiled code relies on it being False at runtime (importing it from typing or setting it to typing.TYPE_CHECKING or False is fine; use explicit '\\TYPE_CHECKING' syntax if you're sure)",
                original,
                loc,
                endpoint=loc + len(name) if original.startswith(name, loc) else None,
            )

        if (
            assign
            and not escaped
            # if we're not using the computation graph, then name is handled
            #  greedily, which means this might be an invalid parse, in which
            #  case we can't be sure this is actually shadowing a builtin;
            #  BUT if we're on strict mode, then it's an actual error, rather
            #  than a warning, which means we can just wrap it
            and safe_to_show_warnings
            # if we're creating a class attribute, then we're not actually shadowing anything
            and not is_class_attr
            # nor if we're deleting the name (as in 'del some_import')
            and not self.del_target_prefix_regex.search(original, original.rfind("\n", 0, loc) + 1, loc)
        ):
            # (importing TYPE_CHECKING from typing, or setting it to False, as is usual in Python, is fine)
            if name in all_builtins and name not in unshadow_checked_builtins and not keeps_type_checking_false:
                err = self.strict_err_or_warn(
                    "assignment shadows builtin '{name}' (use explicit '\\{name}' syntax when purposefully assigning to builtin names)".format(name=name),
                    original,
                    loc,
                    raise_err_func=local_raise_or_wrap_error,
                    endpoint=loc + len(name) if original.startswith(name, loc) else None,
                )
                if err is not None:
                    return err
            # Only check for shadowing by imports on earlier lines; if all imports
            # are on the same line as the current loc, this is the import statement
            # itself, and later imports (e.g. 'def f(): from x import y as f') can't
            # be shadowed by this assignment
            # (and not for imports that can't have run in the same scope first, as in
            #  'try: from x import y' / 'except ImportError: y = None', nor, for 'import a' or
            #  'import a.b', for others of the same kind, which bind 'a' to the same module)
            if any(
                imp_loc < outer_loc
                and not same_line(outer_original, outer_loc, imp_loc)
                and not self.in_separate_blocks(outer_original, imp_loc, outer_loc)
                and not self.is_same_from_import(outer_original, imp_loc, outer_loc)
                for imp_loc in self.name_info[name]["imported_not_as_module" if is_module else "imported"]
            ):
                err = self.strict_err_or_warn(
                    "assignment shadows imported custom operator '{op}' (to redefine it instead, remove the import and declare it with 'operator {op}')".format(op=self.unmangle_custom_ops(name))
                    if name in self.operators else
                    # (an 'addpattern def' of an imported function doesn't add patterns to it, but defines a new function
                    #  of the same name, which shadows the import, and which only the code that comes after it uses)
                    "'addpattern def' shadows imported '{name}' with a new function rather than adding patterns to the imported one ({hint})".format(
                        name=name,
                        hint=self.addpattern_def_case_def_hint(name, imported=True),
                    )
                    if outer_setname and self.addpattern_def_name_prefix_regex.match(original[original.rfind("\n", 0, loc) + 1:loc]) else
                    "assignment shadows imported '{name}' (use explicit '\\{name}' syntax when purposefully redefining imported names)".format(name=name),
                    original,
                    loc,
                    raise_err_func=local_raise_or_wrap_error,
                    endpoint=loc + len(name) if original.startswith(name, loc) else None,
                )
                if err is not None:
                    return err

        # undefined name checking
        #  (which needs the computation graph, since without it, handlers run during
        #  speculative parses, before all the names they might reference are recorded)
        if (
            not assign
            and not escaped
            and USE_COMPUTATION_GRAPH
            and safe_to_show_warnings
            and not self.star_import
            and scope["all_vars"] is not None
            and name not in all_builtins
            and name not in unshadow_checked_builtins
            and (name != wildcard or placeholder_lambda_arg(original, loc) is not None)
            and (expr_setnames_context is None or (
                name not in expr_setnames_context["new_names"]
                and name not in self.get_parent_expr_setnames()
            ))
        ):
            parent_scope = scope
            while parent_scope["parent"] is not None:
                parent_scope = parent_scope["parent"]
            in_stmt_lambda = any(
                func_context["is_stmt_lambda"]
                for func_context in self.parsing_context["func"] + self.parsing_context["outside_func"]
            )
            parent_scope["callbacks"].append(partial(self.check_undefined_name, original, loc, name, scope, expr_setnames_context, self.outer_ln, in_stmt_lambda))

        # in --pure mode, _ is never reassigned however many times it's bound, as a name for what goes unused, so reading it
        #  could get any of the values that it's been bound to (other than in an implicit lambda, as in '=> _ + 1', where _ is
        #  the lambda's parameter, which is bound anew every time the lambda is called)
        if (
            self.pure
            and not assign
            and not escaped
            and name == wildcard
            and safe_to_show_warnings
            and not self.is_implicit_lambda_param(original, expr_setnames_context)
        ):
            err = self.pure_error(
                "disallowed read of '_' ('_' is the name for what goes unused, which --pure mode lets be bound any number of times, so reading it is prohibited in --pure mode; give what it's bound to a name of its own)",
                original,
                loc,
                noqa_able=True,
                raise_err_func=local_raise_or_wrap_error,
                endpoint=name_end,
            )
            if err is not None:
                return err

        # only mark as final after all checks pass
        if is_final:
            final_vars[name] = loc
            # (the name of a function or class, or of a type alias, rather than the first name of a dotted function name, as in
            #  'def final obj.method(...)')
            if outer_setname and not self.dotted_name_rest_regex.match(original, name_end):
                final_def_locs.add(loc)
        if (
            self.pure
            and assign
            and not escaped
            and not expr_setname
            # wildcard matching uses setname but doesn't actually assign the name,
            #  so we need this to avoid false positives
            and name != wildcard
        ):
            pure_vars.setdefault(name, {})[loc] = name_alternatives
            if outer_setname:
                pure_def_locs.add(loc)

        if name == "exec":
            if self.target.startswith("3"):
                return name
            elif assign:
                return local_raise_or_wrap_error(
                    CoconutTargetError,
                    "found Python-3-only assignment to 'exec' as a variable name",
                    original,
                    loc,
                    target="3",
                    endpoint=loc + len(name) if original.startswith(name, loc) else None,
                )
            else:
                return "_coconut_exec"
        elif not assign and name in super_names and not self.target.startswith("3"):
            if self.in_method:
                enclosing_cls = cls_context["name_prefix"] + cls_context["name"]
                return self.add_code_before_marker_with_replacement(name, "__class__ = " + enclosing_cls + "\n", add_spaces=False)
            else:
                return name
        elif not escaped and name.startswith(reserved_prefix) and name not in self.operators:
            return local_raise_or_wrap_error(
                CoconutSyntaxError,
                "variable names cannot start with reserved prefix '{prefix}' (use explicit '\\{name}' syntax if intending to access Coconut internals)".format(prefix=reserved_prefix, name=name),
                original,
                loc,
                endpoint=loc + len(name) if original.startswith(name, loc) else None,
            )
        elif (
            not assign
            and not escaped
            and name in self.lazy_from_import_locs
            and outer_loc > self.lazy_from_import_locs[name]
            and self.current_parsing_context("typedef") is None
        ):
            return lazy_get_func + "(" + name + ")"
        # (since TYPE_CHECKING is already defined, setting it to what it already is only has to do anything in a class
        #  body; see import_handle for why it can't be done elsewhere)
        elif keeps_type_checking_false and not is_class_attr and self.type_checking_false_regex.match(original, loc):
            return "_coconut_type_checking"
        else:
            return name

    # which clauses can follow each kind of clause in the same statement such that
    #  at most one of the two clauses runs
    exclusive_branch_clauses = {
        "if": ("elif", "else"),
        "elif": ("elif", "else"),
        "try": ("except",),
        "except": ("except", "else"),
        "case": ("case", "else"),
    }

    def is_except_name(self, original, loc):
        """Determine whether the name at loc is what an except clause calls the exception."""
        return self.except_name_prefix_regex.match(original[original.rfind("\n", 0, loc) + 1:loc]) is not None

    def in_separate_blocks(self, original, first_loc, second_loc):
        """Determine whether first_loc and the later second_loc can't both run in the same scope:
        either they're in different branches of the same if/elif/else, try/except, or match/case
        statement, or first_loc is in the body of a function or class that second_loc isn't in."""
        # find each line's indentation depth (using the indentation markers, which don't
        #  appear inside of brackets) and content up to second_loc's line
        lines = []
        first_ln = second_ln = None
        depth = 0
        line_start = 0
        while second_ln is None and line_start <= len(original):
            line_end = original.find("\n", line_start)
            if line_end == -1:
                line_end = len(original)
            line = original[line_start:line_end]
            content = line.lstrip(" \t" + openindent + closeindent)
            indent = line[:len(line) - len(content)]
            if line_start <= first_loc <= line_end:
                first_ln = len(lines)
            if line_start <= second_loc <= line_end:
                second_ln = len(lines)
            lines.append((depth + indent.count(openindent) - indent.count(closeindent), content))
            depth += line.count(openindent) - line.count(closeindent)
            line_start = line_end + 1
        if first_ln is None or second_ln is None or first_ln >= second_ln:
            return False

        def is_stmt(ln):
            return lines[ln][1] and not lines[ln][1].startswith("#")

        def clause_kind(ln):
            match = self.branch_clause_regex.match(lines[ln][1])
            return match.group(1) if match else None

        def enclosing_header(ln):
            """Get the line of the header of the block that the given line is in."""
            for header_ln in range(ln - 1, -1, -1):
                if is_stmt(header_ln) and lines[header_ln][0] < lines[ln][0]:
                    return header_ln
            return None

        later_stmts = [ln for ln in range(first_ln + 1, second_ln + 1) if is_stmt(ln)]
        # first_loc might be in the body of a one-line clause or function on its own line (as in 'if c: from x import y')
        if clause_kind(first_ln) is not None or self.scope_header_regex.match(lines[first_ln][1]):
            header_ln = first_ln
        else:
            header_ln = enclosing_header(first_ln)
        # go through each block that first_loc is in, from the innermost out, looking for
        #  a function or class body that second_loc isn't in, or a later clause of the same
        #  statement, with no other statements between them, that second_loc is in
        while header_ln is not None:
            header_depth = lines[header_ln][0]
            # once second_loc is in the same block too, no block further out can separate them
            if all(lines[ln][0] > header_depth for ln in later_stmts):
                return False
            if self.scope_header_regex.match(lines[header_ln][1]):
                return True
            if all(lines[ln][0] >= header_depth for ln in later_stmts):
                later_clauses = [ln for ln in later_stmts if lines[ln][0] == header_depth]
                allowed_clauses = self.exclusive_branch_clauses.get(clause_kind(header_ln), ())
                if all(clause_kind(ln) in allowed_clauses for ln in later_clauses):
                    return True
            header_ln = enclosing_header(header_ln)
        return False

    def keeps_type_checking_false(self, original, loc):
        """Determine whether the assignment to TYPE_CHECKING at loc is an import of it from typing or setting it to typing.TYPE_CHECKING or False."""
        line_start = original.rfind("\n", 0, loc) + 1
        # TYPE_CHECKING = False (or typing.TYPE_CHECKING)
        if not original[line_start:loc].strip(" \t" + openindent + closeindent) and self.type_checking_false_regex.match(original, loc):
            return True
        # from typing import TYPE_CHECKING (or as TYPE_CHECKING), including in parenthesized multi-line imports
        before = original[:loc].rstrip()
        if before.endswith(" as") or before.endswith("\tas"):
            if not before[:-2].rstrip().endswith("TYPE_CHECKING"):
                return False
        return self.typing_import_regex.search(original, max(0, loc - 4096), loc) is not None

    @contextmanager
    def typedef_manage(self, original, loc, item):
        """Manage type annotations."""
        with self.add_to_parsing_context({"typedef": {}}):
            yield

    def check_undefined_name(self, original, loc, name, scope, expr_setnames_context, outer_ln, in_stmt_lambda=False):
        """Run a deferred check for name being undefined in the scope chain.

        We need outer_ln=self.outer_ln to be put in the partial so we know what
        the outer_ln was when this check was set up."""
        # names might have been defined by modifying globals()
        if self.globals_modified:
            return
        # (or by the interpreter's earlier input)
        if self.interpreter_names is not None and self.restore_name_chars(name) in self.interpreter_names:
            return
        # expr setnames (e.g. comprehension variables) can be added after the name is referenced
        current_context = expr_setnames_context
        while current_context is not None:
            if name in current_context["new_names"]:
                return
            current_context = current_context["parent"]
        current_scope = scope
        while current_scope is not None:
            if current_scope["all_vars"] is None or name in current_scope["all_vars"]:
                return
            current_scope = current_scope["parent"]
        # an inner comprehension can use an outer comprehension's variable, which is bound later
        #  on the same line (e.g. '[tuple(x for x in xs) for xs in xss]'), but the inner
        #  comprehension can get processed (and cached) in a failed parse attempt before the
        #  outer comprehension's context exists, which also loses the inner comprehension's
        #  own context, so for names referenced inside an expr setname context, also allow
        #  any name bound by an expr setname on the same logical line (real newlines only
        #  occur in the preprocessed source between logical lines, since newlines inside
        #  brackets are replaced)
        #  (excluding the reference's own loc, since speculative parses, e.g. as
        #  lambda parameters, can record bindings there)
        #  (the same goes for names referenced inside a statement lambda, which gets
        #  processed as soon as it's parsed, even in a failed parse attempt before the
        #  context of the comprehension that it's in exists)
        if expr_setnames_context is not None or in_stmt_lambda:
            outer_original, outer_loc = outer_text(original, loc)
            if any(
                assign_loc != outer_loc and "\n" not in outer_original[min(outer_loc, assign_loc):max(outer_loc, assign_loc)]
                for assign_loc in self.name_info[name]["expr_assigned"]
            ) or any(
                f_str_loc == outer_loc and assign_loc != loc
                for f_str_loc, assign_loc in self.name_info[name]["f_str_expr_assigned"]
            ):
                return
        # keywords that can be used as names (e.g. where) might have been speculatively
        #  parsed as names when they're actually being used as keywords (e.g. x = where:)
        if name in reserved_vars and original[loc + len(name):].lstrip(" \t").startswith(":"):
            return
        generic_message = message = "found undefined name '{name}' (use explicit '\\{name}' syntax to bypass)".format(name=name)
        suggestion = None
        # a custom operator that's declared but not defined
        if name in self.operators:
            message = "found undefined custom operator '{op}' (define it after declaring it, as in '({op}) = ...' or 'def a {op} b = ...')".format(
                op=self.unmangle_custom_ops(name),
            )
        # 'recursive' as a decorator, rather than the keyword that goes before 'def'
        if name == "recursive" and original[:loc].rstrip(" \t").endswith("@"):
            message = "found undefined name 'recursive' ('recursive' isn't a decorator, but a keyword that goes before 'def', as in 'recursive def f(...)')"
        # a list pattern in destructuring assignment, as in 'match [a, b] = xs', is an assignment to an item of a
        #  variable named 'match' instead, since anything that's valid Python keeps its Python meaning; ':match'
        #  always means the keyword
        subscript_match = re.match(r"match[ \t]+\[", original[loc:]) if name == "match" else None
        if subscript_match:
            depth = 0
            for i in range(loc + subscript_match.end() - 1, len(original)):
                if original[i] in "([{":
                    depth += 1
                elif original[i] in ")]}":
                    depth -= 1
                    if depth == 0:
                        break
                elif original[i] == "\n":
                    break
            if original[i] == "]" and re.match(r"[ \t]*=(?![=>])", original[i + 1:]):
                pattern = original[loc + subscript_match.end() - 1:i + 1]
                message = (
                    "found undefined name 'match' ('match [...] = ...' assigns to an item of a variable named 'match', so for"
                    + " destructuring assignment with a list pattern, use ':match [...] = ...')"
                )
                suggestion = tuple(self.reformat(text, ignore_errors=True) for text in (original[loc:i + 1], ":match " + pattern))
        # a function definition without 'def', as in 'square(n) = n * n', is a destructuring assignment with a class
        #  pattern instead (where capitalized names are more likely to be classes, and keywords that can be names, like
        #  'case', are more likely to be misplaced keywords)
        #  (whether the name is at the start of its line is checked without a regex on everything before it, since
        #  that would take time proportional to the length of the file for every undefined name)
        elif name not in reserved_vars and not name[:1].isupper() and not original[original.rfind("\n", 0, loc) + 1:loc].strip(" \t" + openindent + closeindent):
            call_match = re.match(r"[ \t]*\(", original[loc + len(name):]) if original.startswith(name, loc) else None
            close_index = None
            if call_match:
                depth = 0
                for i in range(loc + len(name) + call_match.end() - 1, len(original)):
                    if original[i] in "([{":
                        depth += 1
                    elif original[i] in ")]}":
                        depth -= 1
                        if depth == 0:
                            close_index = i
                            break
                    elif original[i] == "\n":
                        break
            if close_index is not None and re.match(r"[ \t]*=(?![=>])", original[close_index + 1:]):
                message = (
                    "found undefined name '{name}' ('{name}(...) = ...' without 'def' is a destructuring assignment that matches"
                    + " against a class named '{name}'; to define a function, use 'def {name}(...) = ...')"
                ).format(name=name)
                suggestion = (name, "def " + name)
        # a data type's field in one of its methods without 'self.', as in 'def norm(self) = (x**2 + y**2)**0.5'
        field_method = data_field_method(original, loc, name) if suggestion is None and original.startswith(name, loc) else None
        if field_method is not None:
            data_name, self_name = field_method
            message = "found undefined name '{name}' (to get the field '{name}' of '{data_name}', use '{self_name}.{name}')".format(
                name=name,
                data_name=data_name,
                self_name=self_name,
            )
            suggestion = (name, self_name + "." + name)
        # a parameter of a lambda that a ';' ended, as in 'f = x => print(x); x', where the 'x' after the ';' is a
        #  separate statement
        lambda_header = semicolon_ended_lambda(original, loc, name) if suggestion is None and original.startswith(name, loc) else None
        if lambda_header is not None:
            message = (
                "found undefined name '{name}' (the ';' ends the lambda '{header} ...', so this '{name}' is outside it;"
                + " for a lambda with more than one statement, use a statement lambda, as in 'def {header} ...; ...')"
            ).format(name=name, header=re.sub(r"\s+", " ", lambda_header))
            suggestion = (lambda_header, "def " + lambda_header)
        # Python 2's long integer suffix, as in '10L', which multiplies '10' by 'L'
        long_match = re.search(r"(?<![\w.])(?:[1-9](?:_?\d)*|0+)\Z", original[:loc]) if name in ("L", "l") and suggestion is None else None
        if long_match:
            message = "found undefined name '{name}' ('{num}{name}' multiplies '{num}' by '{name}', since integers can't have an '{name}' suffix; use '{num}')".format(
                name=name,
                num=long_match.group(0),
            )
            suggestion = (long_match.group(0) + name, long_match.group(0))
        # 'this' in a method, from languages where that's the object a method is called on
        method_self = enclosing_method_self(original, loc) if name == "this" and suggestion is None and original.startswith(name, loc) else None
        if method_self is not None and method_self != "this":
            message = "found undefined name 'this' (to refer to the object that a method is called on, use its first parameter, '{self_name}')".format(
                self_name=method_self,
            )
            suggestion = ("this", method_self)
        # '_' in a partial application's argument, as in Scala's 'map$(_ * 2)', rather than in an implicit lambda
        placeholder_arg = placeholder_lambda_arg(original, loc) if name == wildcard and suggestion is None else None
        if placeholder_arg is not None:
            message = "found undefined name '_' (for a function of its argument, use an implicit lambda, as in '=> {arg}')".format(arg=placeholder_arg)
            suggestion = (placeholder_arg, "=> " + placeholder_arg)
        # a range from other languages, as in Scala's '1 to 10' or Kotlin's '0 until n'
        if name in ("to", "until") and suggestion is None and original.startswith(name, loc):
            range_atom = r"-?[\w.]+(?:\([^()\n]*\))?"
            start_match = re.search(r"(?<![\w.])(" + range_atom + r")[ \t]+\Z", original[:loc], re.U)
            stop_match = re.match(r"[ \t]+(" + range_atom + r")", original[loc + len(name):], re.U)
            if start_match and stop_match and not re.match(r"(?:" + "|".join(reserved_vars + ("in", "for", "if", "else", "and", "or", "not")) + r")\Z", start_match.group(1)):
                start, stop = start_match.group(1), stop_match.group(1)
                if name == "to":
                    stop = str(int(stop) + 1) if re.match(r"-?\d+\Z", stop) else stop + " + 1"
                message = "found undefined name '{name}' (for the numbers from {start} {name} {stop_as_written}, use 'range({start}, {stop})')".format(
                    name=name,
                    start=start,
                    stop=stop,
                    stop_as_written=stop_match.group(1),
                )
                suggestion = (original[loc - len(start_match.group(0)):loc + len(name) + stop_match.end()], "range(" + start + ", " + stop + ")")
        # printing functions from other languages, as in 'console.log(...)'
        print_match = re.match(other_language_prints[name] + r"(?=[ \t]*\()", original[loc:]) if name in other_language_prints and suggestion is None else None
        if print_match:
            message = "found undefined name '{name}' (to print, use 'print(...)')".format(name=name)
            suggestion = (print_match.group(0), "print")
        # 'end' on its own line, as in Ruby or Lua, which ends a block
        if name == "end" and suggestion is None and re.match(r"[ \t" + openindent + closeindent + r"]*end[ \t]*(?:#\d+" + unwrapper + r")?(?:\n|\Z)", original[original.rfind("\n", 0, loc) + 1:]):
            message = "found undefined name 'end' (blocks end where their indentation does, so they don't need an 'end')"
        # deprecated built-ins, as in 'of' (for 'call'), which aren't defined with --strict
        if suggestion is None and name in deprecated_builtin_replacements:
            message = "found deprecated Coconut built-in '{name}'{disabled} (use '{replacement}' instead)".format(
                name=name,
                disabled=", which --strict disables" if self.strict else "",
                replacement=deprecated_builtin_replacements[name],
            )
            if name in deprecated_builtin_aliases:
                suggestion = (name, deprecated_builtin_replacements[name])
        # constants from other languages, as in 'true' or 'null'
        if suggestion is None and name in other_language_constants:
            message = "found undefined name '{name}' (did you mean '{constant}'?)".format(name=name, constant=other_language_constants[name])
            suggestion = (name, other_language_constants[name])
        # Python 2's 'except E, e:', which catches 'E' or 'e' instead of binding the exception to 'e'
        except_match = None if suggestion is not None else re.search(
            r"(?:^|\n)[ \t" + openindent + closeindent + r"]*except\*?[ \t]+[^\n]*?[^\s,(]([ \t]*,[ \t]*)\Z",
            original[:loc],
        )
        if except_match and not name[:1].isupper() and re.match(r"[ \t]*(?::|if\b)", original[loc + len(name):]) and original.startswith(name, loc):
            message = (
                "found undefined name '{name}' ('except E, {name}:' catches either 'E' or '{name}'; to give the exception"
                + " the name '{name}', use 'except E as {name}:')"
            ).format(name=name)
            suggestion = (except_match.group(1) + name, " as " + name)
        # a comment from another language, as in 'x = 1  // comment', which divides by 'comment'
        if suggestion is None and re.search(r"[ \t]//[ \t]*\Z", original[:loc]):
            message = "found undefined name '{name}' ('//' is floor division; to start a comment, use '#')".format(name=name)
            suggestion = ("//", "#")
        # (the interpreter shows a NameError for an undefined name when it runs the code anyway, so it only warns when
        #  there's more to say about it, as in 'square(n) = n * n')
        if self.interpreter_names is not None and message == generic_message:
            return
        self.strict_err_or_warn(
            message,
            original,
            loc,
            ln=outer_ln,
            noqa_able=True,
            endpoint=loc + len(name) if original.startswith(name, loc) else False,
            suggestion=suggestion,
        )

    def previous_def_line(self, original, loc, name):
        """Get (start index, line) for the last line before loc that starts with a 'def' of name, or None."""
        def_re = re.compile(
            r"(?:(?:async|match|addpattern|copyclosure|recursive|case)[ \t]+)*def[ \t]+" + re.escape(name) + r"[ \t]*[(\[]",
            re.U,
        )
        for prev_start, prev_line in previous_lines(original, loc):
            if def_re.match(strip_line(prev_line)):
                return prev_start, prev_line
        return None

    def check_destructuring_function_name(self, original, loc):
        """Warn on a destructuring assignment whose class pattern is the name of a function defined before it,
        as in 'fact(n) = n * fact(n - 1)' after 'def fact(0) = 1', which is more likely a function definition
        missing its 'def' (or 'addpattern def')."""
        name_match = re.match(r"[ \t]*([^\W\d]\w*)[ \t]*\(", original[loc:], re.U)
        # (where capitalized names are more likely to be classes)
        if not name_match or name_match.group(1)[:1].isupper() or name_match.group(1) in reserved_vars:
            return
        name = name_match.group(1)
        line_end = original.find("\n", loc)
        if line_end == -1:
            line_end = len(original)
        close_index = closing_bracket(original, loc + name_match.end(), line_end)
        if close_index is None or not re.match(r"[ \t]*=(?![=>])", original[close_index + 1:]):
            return
        prev_def = self.previous_def_line(original, loc, name)
        if prev_def is None:
            return
        self.strict_err_or_warn(
            (
                "'{name}(...) = ...' without 'def' is a destructuring assignment that matches against a class named '{name}',"
                + " but '{name}' is the function defined on line {ln} (to add a pattern to it, use 'addpattern def {name}(...) = ...',"
                + " or put all of its patterns in one 'case def')"
            ).format(name=name, ln=self.adjust(lineno(prev_def[0], original))),
            original,
            loc + name_match.start(1),
            noqa_able=True,
            endpoint=loc + name_match.end(1),
            suggestion=(name, "addpattern def " + name),
        )

    def definition_adds_to_previous(self, original, name_start, name):
        """Whether the definition of the given name, which starts at name_start, adds to an earlier definition of the
        same name rather than replacing it, which only a def can do: an 'addpattern def' (or a def decorated with
        '@addpattern(<name>)'), which adds a pattern to the function, a def decorated with '@overload' or the def right
        after one, which add to the overloads of the function, or a def decorated with '@<name>.setter', '.getter', or
        '.deleter', which adds to a property."""
        line_start, line_end = line_bounds(original, name_start)
        def_match = self.def_name_prefix_regex.match(original[line_start:name_start])
        if not def_match:
            return False
        if "addpattern" in def_match.group(1).split():
            return True
        indentation = indentation_of(original[line_start:line_end])
        escaped_name = re.escape(name)
        adding_decorator_regex = re.compile(
            r"@[ \t]*(?:" + escaped_name + r"[ \t]*\.[ \t]*(?:setter|getter|deleter)[ \t]*$|(?:_coconut\.)?addpattern[ \t]*\([ \t]*" + escaped_name + r"[ \t]*[,)])",
            re.U,
        )
        # the decorators of the def
        stmt_start = line_start
        for prev_start, prev_line in previous_lines(original, line_start):
            decorator = strip_comment(strip_line(prev_line))
            if indentation_of(prev_line) != indentation or not decorator.startswith("@"):
                break
            if self.overload_decorator_regex.match(decorator) or adding_decorator_regex.match(decorator):
                return True
            stmt_start = prev_start
        # the def that ends a chain of overloads, which is the implementation of the function, comes right after
        #  the last of them, in the same block
        for prev_start, prev_line in previous_lines(original, stmt_start):
            prev_indentation = indentation_of(prev_line)
            if prev_indentation < indentation:
                return False
            if prev_indentation == indentation:
                prev_header = strip_comment(strip_line(prev_line))
                if not re.match(
                    r"(?:(?:async|match|addpattern|case|copyclosure|recursive|yield)[ \t]+)*def(?:[ \t]+final)?(?:[ \t]+" + escaped_name + r"|[ \t]*\([ \t]*" + escaped_name + r"[ \t]*\))[ \t]*[(\[:]",
                    prev_header,
                    re.U,
                ):
                    return False
                for _, decorator_line in previous_lines(original, prev_start):
                    decorator = strip_comment(strip_line(decorator_line))
                    if indentation_of(decorator_line) != indentation or not decorator.startswith("@"):
                        return False
                    if self.overload_decorator_regex.match(decorator):
                        return True
                return False
        return False

    def check_redefined_func(self, original, loc, funcdef):
        """Warn on an undecorated function definition that replaces the definition of the same name right before it,
        as in 'def fact(n) = n * fact(n - 1)' after 'def fact(0) = 1'."""
        # (the name, or, as in 'def (<op>)(a, b):', the function of a custom operator, which is a name in the processed code)
        def_match = re.match(
            r"(?:async[ \t]+)?((?:match[ \t]+)?def(?:[ \t]+([^\W\d]\w*)|[ \t]*\([ \t]*(" + custom_op_var + r"(?:_U[0-9a-f]+)+)[ \t]*\)))[ \t]*[(\[]",
            original[loc:],
            re.U,
        )
        if not def_match:
            return
        name = def_match.group(2)
        if name is None:
            name = "(" + def_match.group(3) + ")"
            name_regex = r"[ \t]*\([ \t]*" + re.escape(def_match.group(3)) + r"[ \t]*\)"
        else:
            name_regex = r"[ \t]+" + re.escape(name)
        # (not if the def has already been reported for redefining a name that --pure mode or 'final' keeps from being
        #  reassigned)
        if loc + def_match.start(2 if def_match.group(2) is not None else 3) in self.redefinition_err_locs:
            return
        line_start = original.rfind("\n", 0, loc) + 1
        line_end = original.find("\n", loc)
        if line_end == -1:
            line_end = len(original)
        # (not if it doesn't start its line, as after a ';')
        if original[line_start:loc].strip(openindent + closeindent + " \t"):
            return
        indentation = indentation_of(original[line_start:line_end])
        # the statement right before this one in the same block
        prev_stmt = None
        for prev_start, prev_line in previous_lines(original, loc):
            prev_indentation = indentation_of(prev_line)
            if prev_indentation < indentation:
                return
            if prev_indentation == indentation:
                prev_stmt = (prev_start, prev_line)
                break
        if prev_stmt is None:
            return
        prev_start, prev_line = prev_stmt
        # (including 'def final f', though a def that replaces it is an error, which name_handle reports)
        prev_match = re.match(
            r"(?:async[ \t]+)?((?:(?:match|addpattern|copyclosure|recursive)[ \t]+)*)def(?:[ \t]+final)?" + name_regex + r"[ \t]*([(\[].*)",
            strip_comment(strip_line(prev_line)),
            re.U,
        )
        if not prev_match:
            return
        # (not if the definition before it is decorated, as with typing.overload)
        before_prev = next(previous_lines(original, prev_start), None)
        if before_prev is not None and indentation_of(before_prev[1]) == indentation and strip_line(before_prev[1]).startswith("@"):
            return
        is_match_func = (
            match_args_paramdef in next(literal_lines(funcdef, True), "")
            or "match" in prev_match.group(1) or "addpattern" in prev_match.group(1)
            or self.looks_like_pattern_params(prev_match.group(2))
        )
        message = "this 'def' replaces the '{name}' defined right before it on line {ln}".format(
            name=name,
            ln=self.adjust(lineno(prev_start, original)),
        )
        if is_match_func:
            message += (
                " (to add a pattern to the pattern-matching function '{name}' instead, use 'addpattern def {name}(...)',"
                + " or put all of its patterns in one 'case def')"
            ).format(name=name)
            suggestion = (def_match.group(1), "addpattern def " + name)
        else:
            message += ", which is never used"
            suggestion = None
        self.strict_err_or_warn(
            message,
            original,
            loc + def_match.start(1),
            noqa_able=True,
            endpoint=loc + def_match.end(1),
            suggestion=suggestion,
        )

    def looks_like_pattern_params(self, params_text):
        """Whether the processed text starting with a function's parameters (and maybe its type parameters before them)
        has a parameter that's a pattern rather than a plain name (with maybe a type annotation and default)."""
        if params_text.startswith("["):
            close_index = closing_bracket(params_text, 1, len(params_text))
            if close_index is None:
                return False
            params_text = params_text[close_index + 1:].lstrip(" \t")
        if not params_text.startswith("("):
            return False
        close_index = closing_bracket(params_text, 1, len(params_text))
        if close_index is None:
            return False
        params = params_text[1:close_index]
        top_params = top_level_text(params)
        start = 0
        for i in range(len(top_params) + 1):
            if i == len(top_params) or top_params[i] == ",":
                param = params[start:i].strip(" \t\x0c")
                start = i + 1
                if param and not re.match(r"(?:\*{0,2}[^\W\d]\w*(?:[ \t]*:[^=]*)?(?:[ \t]*=[\s\S]*)?|[*/])\Z", param, re.U):
                    return True
        return False

# end: MANAGERS
# -----------------------------------------------------------------------------------------------------------------------
# CHECKING HANDLERS:
# -----------------------------------------------------------------------------------------------------------------------

    def check_strict(self, name, original, loc, tokens=(None,), only_warn=False, always_warn=False, noqa_able=True, suggestion=None, endpoint=None):
        """Check that syntax meets --strict requirements (pointing at original[loc:endpoint], if endpoint is given)."""
        self.internal_assert(len(tokens) == 1, original, loc, "invalid " + name + " tokens", tokens)
        if noqa_able and self.has_noqa_comment(original, loc):
            return tokens[0]
        message = "found " + name
        if noqa_able:
            message += " (add '# NOQA' to suppress)"
        kwargs = {"suggestion": suggestion}
        if endpoint is not None:
            kwargs["endpoint"] = endpoint
        if self.strict:
            if only_warn:
                if not always_warn:
                    kwargs["extra"] = "remove --strict to dismiss"
                self.syntax_warning(message, original, loc, **kwargs)
            else:
                if always_warn:
                    kwargs["extra"] = "remove --strict to downgrade to a warning"
                return self.raise_or_wrap_error(CoconutStyleError, message, original, loc, **kwargs)
        elif always_warn:
            self.syntax_warning(message, original, loc, **kwargs)
        return tokens[0]

    def lambdef_check(self, original, loc, tokens):
        """Check for Python-style lambdas."""
        return self.check_strict("Python-style lambda", original, loc, tokens, noqa_able=False)

    def endline_semicolon_check(self, original, loc, tokens):
        """Check for semicolons at the end of lines."""
        # only warn since this can have a real impact in jupyter notebooks (#859)
        # (fixed by removing it, along with any spaces before it, which would otherwise be trailing whitespace)
        spaces_start = loc
        while spaces_start > 0 and original[spaces_start - 1] in " \t":
            spaces_start -= 1
        return self.check_strict(
            "semicolon at end of line",
            original,
            loc,
            tokens,
            only_warn=True,
            suggestion=(original[spaces_start:loc] + ";", ""),
            endpoint=loc + 1,
        )

    def u_string_check(self, original, loc, tokens):
        """Check for Python-2-style unicode strings."""
        return self.check_strict(
            "Python-2-style unicode string (all Coconut strings are unicode strings)",
            original,
            loc,
            tokens,
            always_warn=True,
            # (fixed by removing the u)
            suggestion=(original[loc], ""),
            endpoint=loc + 1,
        )

    def match_dotted_name_const_handle(self, loc, tokens):
        """Keep track of where the dotted names in patterns are, for match_dotted_name_const_check."""
        name, = tokens
        return LocatedToken(name, loc)

    def match_dotted_name_const_check(self, original, name):
        """Check for Python-3.10-style implicit dotted name match check, where name is a LocatedToken."""
        if not self.has_noqa_comment(original, name.loc):
            self.strict_err(
                "found Python-3.10-style dotted name in pattern-matching (Coconut style is to use '=={name}' not '{name}') (add '# NOQA' to suppress)".format(name=name),
                original,
                name.loc,
                suggestion=(name, "==" + name),
                endpoint=name.loc + len(name),
            )

    def match_check_equals_check(self, original, loc, tokens):
        """Check for old-style =item in pattern-matching (dropping the '=', but keeping the error in --strict mode)."""
        checked = self.check_strict(
            "deprecated equality-checking '=...' pattern; use '==...' instead",
            original,
            loc,
            tokens,
            always_warn=True,
            suggestion=("=", "=="),
            endpoint=loc + len(tokens[0]),
        )
        return "" if checked == tokens[0] else checked

    def partial_op_item_handle(self, original, loc, tokens):
        """Handle operator function implicit partials."""
        tok_grp, = tokens
        self.check_partial_op_precedence(original, loc, tok_grp)
        self.check_partial_op_operand(original, loc, tok_grp)
        return partial_op_item_handle(tokens)

    # the operator functions whose operands can't usefully be functions, and the operators they're the functions of:
    #  arithmetic and bitwise operators, which raise a TypeError for a function, and comparison operators
    partial_op_arithmetic_funcs = {
        "_coconut.operator.add": "+",
        "_coconut_minus": "-",
        "_coconut.operator.mul": "*",
        "_coconut.operator.truediv": "/",
        "_coconut.operator.floordiv": "//",
        "_coconut.operator.mod": "%",
        "_coconut_matmul": "@",
        "_coconut.operator.pow": "**",
        "_coconut.operator.lshift": "<<",
        "_coconut.operator.rshift": ">>",
        "_coconut.operator.and_": "&",
        "_coconut.operator.or_": "|",
        "_coconut.operator.xor": "^",
    }
    partial_op_comparison_funcs = {
        "_coconut.operator.eq": "==",
        "_coconut.operator.ne": "!=",
        "_coconut.operator.lt": "<",
        "_coconut.operator.gt": ">",
        "_coconut.operator.le": "<=",
        "_coconut.operator.ge": ">=",
        "_coconut_in": "in",
        "_coconut_not_in": "not in",
        "_coconut.operator.is_": "is",
        "_coconut.operator.is_not": "is not",
    }

    def check_partial_op_operand(self, original, loc, tok_grp):
        """Check for operator function implicit partials whose operand is an attribute access or indexing implicit
        partial, such as (.x + .), where the operator gets the function .x itself, not what it returns
        (as check_implicit_partial_operands does for the operators' normal uses, e.g. .x + 1)."""
        if "right partial" in tok_grp:
            _, op_func, _, arg, _ = tok_grp
            is_left = False
        elif "left partial" in tok_grp:
            _, arg, _, op_func, _ = tok_grp
            is_left = True
        else:
            raise CoconutInternalException("invalid operator function implicit partial token group", tok_grp)
        if not isinstance(arg, ImplicitPartialResult) or arg.display is None:
            return
        is_comparison = op_func in self.partial_op_comparison_funcs
        op = self.partial_op_comparison_funcs.get(op_func) or self.partial_op_arithmetic_funcs.get(op_func)
        if op is not None:
            self.warn_implicit_partial_operand(original, loc, arg.display, op, is_left=is_left, is_comparison=is_comparison, in_section=True)

    def check_partial_op_precedence(self, original, loc, tok_grp):
        """Check for operator function implicit partials whose operand binds less tightly than their
        operator, such as (.%2==0), which is x => x % (2==0) rather than x => x % 2 == 0."""
        if "right partial" in tok_grp:
            op_start, _, arg_start, _, arg_end = tok_grp
        elif "left partial" in tok_grp:
            arg_start, _, arg_end, _, op_end = tok_grp
        else:
            raise CoconutInternalException("invalid operator function implicit partial token group", tok_grp)
        arg_start, arg_end = int(arg_start), int(arg_end)
        raw_arg = original[arg_start:arg_end].rstrip()
        # an atom binds more tightly than any operator (and pipes treat some atoms specially, so they can't be checked below)
        if is_atomic_source(raw_arg):
            return
        arg_end = arg_start + len(raw_arg)

        # build each version from the original source, so that it keeps its spacing
        if "right partial" in tok_grp:
            op_start = int(op_start)
            partial_loc = original.rfind(".", 0, op_start)
            # (skip the check if the stored locations don't line up with the partial)
            if partial_loc == -1 or original[partial_loc + 1:op_start].strip():
                return
            raw_op = original[partial_loc + 1:arg_start]
            raw_partial = "(." + raw_op + raw_arg + ")"
            raw_means = "x" + raw_op + "(" + raw_arg + ")"
            raw_reads_as = "x" + raw_op + raw_arg
            raw_explicit = "(." + raw_op + "(" + raw_arg + "))"
        else:
            op_end = int(op_end)
            # (skip the check if the stored locations don't line up with the partial)
            if not original[op_end:].startswith("."):
                return
            partial_loc = arg_start
            raw_op = original[arg_end:op_end]
            raw_partial = "(" + raw_arg + raw_op + ".)"
            raw_means = "(" + raw_arg + ")" + raw_op + "x"
            raw_reads_as = raw_arg + raw_op + "x"
            raw_explicit = "((" + raw_arg + ")" + raw_op + ".)"
        means, reads_as = (self.reformat(code, ignore_errors=True).strip() for code in (raw_means, raw_reads_as))

        # the operand is ambiguous if reading the partial as normal code would group it differently
        #  (including when that wouldn't even compile, as in (. == not y))
        means_code = self.compile_section_check_expr(original, loc, means)
        if means_code is None:
            return
        if means_code == self.compile_section_check_expr(original, loc, reads_as):
            return
        self.strict_err_or_warn(
            "ambiguous operator partial '{partial}', which means 'x => {means}', not 'x => {reads_as}', since its operand extends to the closing parenthesis (this will be a syntax error in Coconut v4); write '{explicit}' to keep the current meaning, or use a lambda or function composition instead".format(
                partial=self.reformat(raw_partial, ignore_errors=True).strip(),
                means=means,
                reads_as=reads_as,
                explicit=self.reformat(raw_explicit, ignore_errors=True).strip(),
            ),
            original,
            partial_loc,
            noqa_able=True,
        )

    def compile_section_check_expr(self, original, loc, code):
        """Compile the given Coconut expression into a normalized form for comparing how it groups (None if it doesn't compile)."""
        try:
            with self.disable_checks():
                with logger.collect_warnings():
                    py_code = self.inner_parse_eval(original, loc, code)
            # (temporary variable numbers can differ between otherwise identical code)
            py_code = self.temp_var_num_regex.sub(r"\1", py_code)
            tree = ast.parse(py_code.strip(), mode="eval")
        except Exception:
            logger.log_exc()
            return None
        return ast.dump(AssociativeFlattener().visit(tree))

    def power_in_impl_call_check(self, original, loc, tokens):
        """Check for exponentation in implicit function application / coefficient syntax."""
        return self.check_strict(
            "syntax with new behavior in Coconut v3; 'f x ** y' is now equivalent to 'f(x**y)' not 'f(x)**y'",
            original,
            loc,
            tokens,
            only_warn=True,
        )

    def check_py(self, version, name, original, loc, tokens, syntax_regex=None):
        """Check for Python-version-specific syntax (pointing at the match of syntax_regex at loc, if given and it matches)."""
        self.internal_assert(len(tokens) == 1, original, loc, "invalid " + name + " tokens", tokens)
        version_info = get_target_info(version)
        if self.target_info < version_info:
            syntax_match = None if syntax_regex is None else syntax_regex.match(original, loc)
            return self.raise_or_wrap_error(
                CoconutTargetError,
                "found Python " + ".".join(str(v) for v in version_info) + " " + name,
                original,
                loc,
                target=version,
                endpoint=None if syntax_match is None else syntax_match.end(),
            )
        else:
            return tokens[0]

    def global_check(self, original, loc, tokens):
        """Check for global statement in --pure mode, and record the names it declares as module-level names."""
        err = self.pure_error("global statements are disabled in --pure mode", original, loc, noqa_able=True)
        if err is not None:
            return err
        global_stmt, = tokens
        # (assigning a global name in a function defines it at the module level for undefined name checking)
        names_match = self.global_names_regex.match(global_stmt)
        if names_match:
            self.global_names.update(names_match.group(1).replace(",", " ").split())
        module_scope = self.current_parsing_context("scope")
        if names_match and module_scope is not None:
            while module_scope["parent"] is not None:
                module_scope = module_scope["parent"]
            if module_scope["all_vars"] is not None:
                module_scope["all_vars"].update(names_match.group(1).replace(",", " ").split())
        return global_stmt

    def nonlocal_check(self, original, loc, tokens):
        """Check for Python 3 nonlocal statement."""
        err = self.pure_error("nonlocal statements are disabled in --pure mode", original, loc, noqa_able=True)
        if err is not None:
            return err
        return self.check_py("3", "nonlocal statement", original, loc, tokens, syntax_regex=compile_regex(r"nonlocal\b"))

    def star_assign_item_check(self, original, loc, tokens):
        """Check for Python 3 starred assignment."""
        return self.check_py("3", "starred assignment (prefix the assignment or for loop with 'match' for universal code)", original, loc, tokens, syntax_regex=compile_regex(r"\*\s*\w+(?![\w.(\[])"))

    def star_sep_check(self, original, loc, tokens):
        """Check for Python 3 keyword-only argument separator."""
        return self.check_py("3", "keyword-only argument separator (use a pattern-matching function, 'match def', for universal code)", original, loc, tokens, syntax_regex=compile_regex(r"\*"))

    def slash_sep_check(self, original, loc, tokens):
        """Check for Python 3.8 positional-only arguments."""
        return self.check_py("38", "positional-only argument separator (use a pattern-matching function, 'match def', for universal code)", original, loc, tokens, syntax_regex=compile_regex(r"/"))

    def async_stmt_check(self, original, loc, tokens):
        """Check for Python 3.5 async for/with."""
        return self.check_py("35", "async for/with", original, loc, tokens, syntax_regex=compile_regex(r"async\s+(?:for|with)\b"))

    def async_comp_check(self, original, loc, tokens):
        """Check for Python 3.6 async comprehension."""
        return self.check_py("36", "async comprehension", original, loc, tokens, syntax_regex=compile_regex(r"async\s+for\b"))

    def add_namedexpr_target(self, namedexpr):
        """Keep track of what the given compiled assignment expression assigns to."""
        target_match = assignment_expr_target_regex.search(namedexpr)
        if target_match is None:
            return
        target = target_match.group(1)
        self.namedexpr_targets.add(target)
        # (one in a lambda, even if it's in a comprehension there, is a variable of the lambda)
        expr_setnames_context = self.current_parsing_context("expr_setnames")
        for expr_scope in reversed(self.parsing_context["expr_scope"]):
            if expr_scope == "function":
                break
            elif expr_scope in ("lambda", "comprehension"):
                if expr_scope == "lambda" and not expr_setnames_context["outside"]:
                    expr_setnames_context["namedexpr_targets"].add(target)
                    break
                expr_setnames_context = expr_setnames_context["parent"]

    def namedexpr_check(self, original, loc, tokens):
        """Check for Python 3.8 assignment expressions."""
        self.add_namedexpr_target(tokens[0])
        return self.check_py("38", "assignment expression", original, loc, tokens, syntax_regex=compile_regex(r"\w+\s*:="))

    def new_namedexpr_check(self, original, loc, tokens):
        """Check for Python 3.10 assignment expressions."""
        self.add_namedexpr_target(tokens[0])
        return self.check_py("310", "assignment expression in syntactic location only supported for 3.10+", original, loc, tokens, syntax_regex=compile_regex(r"\w+\s*:="))

    new_scope_ast_nodes = (ast.FunctionDef, ast.Lambda, ast.ClassDef) + ((ast.AsyncFunctionDef,) if hasattr(ast, "AsyncFunctionDef") else ())
    loop_ast_nodes = (ast.For, ast.While) + ((ast.AsyncFor,) if hasattr(ast, "AsyncFor") else ())

    def finally_clause_check(self, original, loc, tokens):
        """Check for return, break, and continue statements that exit finally blocks (PEP 765)."""
        code = "".join(tokens)
        exiting_stmt = self.finally_exiting_stmt(code)
        # (a NOQA comment on the 'finally' line or on the statement's line suppresses it)
        if exiting_stmt is not None and not self.has_noqa_comment(original, loc):
            # (pointing at the statement's keyword, which is the first one in the block, unless there's a function
            #  or class before it, which could have its own, or else at the 'finally')
            stmt_match = compile_regex(r"\b" + exiting_stmt + r"\b").search(original, loc)
            if stmt_match is not None and not compile_regex(r"\b(?:def|class)\b").search(original, loc, stmt_match.start()):
                stmt_loc, stmt_endpoint = stmt_match.start(), stmt_match.end()
            else:
                stmt_loc, stmt_endpoint = loc, loc + len("finally") if original.startswith("finally", loc) else None
            self.strict_err_or_warn(
                "'{stmt}' in a 'finally' block swallows any exception being raised{and_return} (Python 3.14 warns about this, per PEP 765); move it out of the 'finally' block".format(
                    stmt=exiting_stmt,
                    and_return=" and overrides any value being returned" if exiting_stmt == "return" else "",
                ),
                original,
                stmt_loc,
                noqa_able=True,
                endpoint=stmt_endpoint,
            )
        return code

    def finally_exiting_stmt(self, finally_code):
        """Find a return, break, or continue statement that would exit the given compiled finally clause, if any."""
        try:
            py_code = self.reformat(finally_code, ignore_errors=True)
            finally_body = ast.parse("try:\n    pass\n" + py_code).body[0].finalbody
        except Exception:
            # (the compiled code might not be parseable by the current Python, in which case we just skip the check)
            logger.log_exc()
            return None

        def find(node, in_loop):
            if isinstance(node, self.new_scope_ast_nodes):
                return None
            if isinstance(node, ast.Return):
                return "return"
            if not in_loop and isinstance(node, (ast.Break, ast.Continue)):
                return "break" if isinstance(node, ast.Break) else "continue"
            # (a break or continue in a loop's else clause exits the enclosing loop)
            if isinstance(node, self.loop_ast_nodes):
                for child in node.body:
                    found = find(child, True)
                    if found is not None:
                        return found
                children = node.orelse
            else:
                children = ast.iter_child_nodes(node)
            for child in children:
                found = find(child, in_loop)
                if found is not None:
                    return found
            return None

        for stmt in finally_body:
            found = find(stmt, False)
            if found is not None:
                return found
        return None

    def except_star_clause_check(self, original, loc, tokens):
        """Check for Python 3.11 except* statements."""
        return self.check_py("311", "except* statement", original, loc, tokens, syntax_regex=compile_regex(r"except\s*\*"))

# end: CHECKING HANDLERS
# -----------------------------------------------------------------------------------------------------------------------
# ENDPOINTS:
# -----------------------------------------------------------------------------------------------------------------------

    def parse_single(self, inputstring, **kwargs):
        """Parse line code."""
        return self.parse(inputstring, self.single_parser, {}, {"header": "none", "initial": "none"}, streamline=False, **kwargs)

    def parse_file(self, inputstring, addhash=True, **kwargs):
        """Parse file code."""
        if addhash:
            use_hash = self.genhash(inputstring)
        else:
            use_hash = None
        return self.parse(inputstring, self.file_parser, {"nl_at_eof_check": True}, {"header": "file", "use_hash": use_hash}, **kwargs)

    def parse_exec(self, inputstring, **kwargs):
        """Parse exec code."""
        return self.parse(inputstring, self.file_parser, {}, {"header": "file", "initial": "none"}, **kwargs)

    def parse_package(self, inputstring, package_level=0, addhash=True, **kwargs):
        """Parse package code."""
        internal_assert(package_level >= 0, "invalid package level", package_level)
        if addhash:
            use_hash = self.genhash(inputstring, package_level)
        else:
            use_hash = None
        return self.parse(inputstring, self.file_parser, {"nl_at_eof_check": True}, {"header": "package:" + str(package_level), "use_hash": use_hash}, **kwargs)

    def parse_block(self, inputstring, python_check=False, **kwargs):
        """Parse block code (checking the compiled code with Python's own compiler, if python_check,
        which is only for code that will be run like a whole module, as by the interpreter)."""
        return self.parse(inputstring, self.file_parser, {}, {"header": "none", "initial": "none", "python_check": python_check}, **kwargs)

    def parse_sys(self, inputstring, **kwargs):
        """Parse code to use the Coconut module."""
        return self.parse(inputstring, self.file_parser, {}, {"header": "sys", "initial": "none"}, **kwargs)

    def parse_eval(self, inputstring, **kwargs):
        """Parse eval code."""
        return self.parse(inputstring, self.eval_parser, {"strip": True}, {"header": "none", "initial": "none", "final_endline": False}, **kwargs)

    def parse_lenient(self, inputstring, newline=False, **kwargs):
        """Parse any code."""
        return self.parse(inputstring, self.file_parser, {"strip": True}, {"header": "none", "initial": "none", "final_endline": newline}, **kwargs)

    def parse_xonsh(self, inputstring, exec_mode=False, **kwargs):
        """Parse xonsh code: an interactive command, or, with exec_mode, a whole file
        (which isn't stripped, so that its line numbers stay the same)."""
        if exec_mode:
            compiled = self.parse(inputstring, self.xonsh_exec_parser, {}, {"header": "none", "initial": "none"}, streamline=False, **kwargs)
        else:
            compiled = self.parse(inputstring, self.xonsh_parser, {"strip": True}, {"header": "none", "initial": "none"}, streamline=False, **kwargs)
        # xonsh's parser can't parse an annotated **kwargs after *args (and type checkers don't check xonsh code)
        return compiled.replace(typed_match_func_paramdef, match_func_paramdef).replace(typed_match_args_paramdef, match_args_paramdef)

    def warm_up(self, streamline=False, enable_incremental_mode=False, set_debug_names=False):
        """Warm up the compiler by streamlining the file_parser."""
        if set_debug_names:
            self.set_grammar_names()
        self.streamline(self.file_parser, force=streamline)
        self.streamline(self.eval_parser, force=streamline)
        if enable_incremental_mode:
            enable_incremental_parsing(reason="explicit warm_up call")


# end: ENDPOINTS
# -----------------------------------------------------------------------------------------------------------------------
# BINDING:
# -----------------------------------------------------------------------------------------------------------------------

with Compiler.add_to_grammar_init_time():
    Compiler.bind()

# end: BINDING
