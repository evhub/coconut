#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Utilities for use in the compiler.
"""

# Table of Contents:
#   - Imports
#   - Computation Graph
#   - Parsing Introspection
#   - Targets
#   - Parse Elements
#   - Utilities
#   - Extras

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import re
import ast
import inspect
import __future__
import itertools
import weakref
import warnings
from types import CodeType
from functools import reduce
from operator import itemgetter
from collections import defaultdict, OrderedDict
from bisect import bisect_left, bisect_right
from contextlib import contextmanager
from pprint import pformat, pprint
from weakref import ref as wkref

from coconut._pyparsing import (
    CPYPARSING,
    MODERN_PYPARSING,
    USE_COMPUTATION_GRAPH,
    SUPPORTS_INCREMENTAL,
    SUPPORTS_ADAPTIVE,
    SUPPORTS_PACKRAT_CONTEXT,
    set_packrat_context,
    INCREMENTAL_CACHES_REUSED_FAILURES,
    ZeroOrMore,
    OneOrMore,
    Optional,
    FollowedBy,
    SkipTo,
    CharsNotIn,
    ParseElementEnhance,
    ParseException,
    ParseBaseException,
    ParseResults,
    Combine,
    Regex,
    Empty,
    Literal,
    CaselessLiteral,
    Group,
    ParserElement,
    ParseExpression,
    MatchFirst,
    NotAny,
    Or,
    And,
    StringStart,
    _trim_arity,
    _ParseResultsWithOffset,
    line as _line,
    lineno as _lineno,
    all_parse_elements,
    nestedExpr,
    originalTextFor,
)

from coconut.root import _coconut_partial as partial
from coconut.integrations import embed
from coconut.util import (
    pickle,
    override,
    clip,
    get_name,
    get_target_info,
    memoize,
    get_clock_time,
    const,
    pickleable_obj,
    lazy_regex,
)
from coconut.terminal import (
    logger,
    complain,
    internal_assert,
    trace,
)
from coconut.constants import (
    CPYTHON,
    anon_namedtuple_type_prefix,
    open_chars,
    close_chars,
    openindent,
    closeindent,
    default_whitespace_chars,
    supported_py2_vers,
    supported_py3_vers,
    tabideal,
    embed_on_internal_exc,
    reserved_vars,
    packrat_cache_size,
    min_observed_ref_count,
    indchars,
    comment_chars,
    non_syntactic_newline,
    allow_explicit_keyword_vars,
    keyword_vars,
    const_vars,
    not_after_type_keyword_vars,
    reserved_prefix,
    incremental_mode_cache_size,
    default_incremental_cache_size,
    repeatedly_clear_incremental_cache,
    unwrapper,
    lnwrapper,
    strwrapper,
    incremental_cache_limit,
    incremental_texts_limit,
    incremental_mode_cache_successes,
    use_adaptive_any_of,
    use_fast_pyparsing_reprs,
    require_cache_clear_frac,
    reverse_any_of,
    all_keywords,
    always_keep_parse_name_prefix,
    keep_if_unchanged_parse_name_prefix,
    incremental_use_hybrid,
    test_computation_graph_pickling,
    gen_expr_consuming_builtins,
    lazy_iter_builtins,
    func_making_builtins,
    none_coalesce_var,
)
from coconut.exceptions import (
    CoconutException,
    CoconutInternalException,
    CoconutDeferredSyntaxError,
)

# cPyparsing calls os.path.commonprefix, which is deprecated on Python 3.15+, producing a deprecation
#  warning for every parse (attributed to the parse calls in this module), so we silence those here
warnings.filterwarnings(
    "ignore",
    message=r"os\.path\.commonprefix\(\) is deprecated",
    category=DeprecationWarning,
    module=r"coconut\.compiler\.util",
)

# -----------------------------------------------------------------------------------------------------------------------
# COMPUTATION GRAPH:
# -----------------------------------------------------------------------------------------------------------------------

indexable_evaluated_tokens_types = (ParseResults, list, tuple)


def evaluate_all_tokens(all_tokens, is_final=False, evaluated_toklists=(), expand_inner=True):
    """Recursively evaluate all the tokens in all_tokens.
    Very performance sensitive.

    Returns (evaluated tokens, ExceptionNode to short-circuit with, warnings for the WarningsNode of the evaluated tokens)."""
    all_evaluated_toks = []
    later_exc_node = None
    warnings = None
    for toks in all_tokens:
        if evaluated_toklists:
            evaluated_toks = evaluate_inner_tokens(toks, is_final, evaluated_toklists)
        else:
            # (avoid the overhead of the calls for strings and for nodes that evaluate to them, which are most tokens)
            toks_type = type(toks)
            if toks_type is str:
                all_evaluated_toks.append(toks)
                continue
            elif toks_type is ComputationNode:
                evaluated_toks = toks.evaluate()
                if type(evaluated_toks) is str:
                    all_evaluated_toks.append(evaluated_toks)
                    continue
                evaluated_toks = evaluate_node_result(evaluated_toks, is_final)
            else:
                evaluated_toks = evaluate_inner_tokens(toks, is_final)
        if isinstance(evaluated_toks, special_evaluated_nodes):
            # what's evaluated is used without the warnings found evaluating it, which go with what this evaluates to
            if isinstance(evaluated_toks, WarningsNode):
                if warnings is None:
                    warnings = evaluated_toks.warnings
                else:
                    warnings += evaluated_toks.warnings
                evaluated_toks = evaluated_toks.tokens
            # if we're a final parse, ExceptionNodes will just be raised, but otherwise, if we see any, we need to
            #  short-circuit the computation and return them, since they imply this parse contains invalid syntax
            #  (except that the rest still gets evaluated after an error that a syntax error in it should win over)
            elif isinstance(evaluated_toks, LaterExceptionNode):
                if later_exc_node is None:
                    later_exc_node = evaluated_toks
                continue
            else:
                return None, evaluated_toks, None
        if expand_inner and isinstance(evaluated_toks, MergeNode):
            all_evaluated_toks = ParseResults(all_evaluated_toks)
            all_evaluated_toks += evaluated_toks  # use += to avoid an unnecessary copy
        else:
            all_evaluated_toks.append(evaluated_toks)
    if later_exc_node is not None:
        return None, later_exc_node, None
    return all_evaluated_toks, None, warnings


def make_modified_tokens(old_tokens, new_toklist=None, new_tokdict=None, cls=ParseResults):
    """Construct a modified ParseResults object from the given ParseResults object."""
    if new_toklist is None:
        if DEVELOP:  # avoid the overhead of the call if not develop
            internal_assert(new_tokdict is None, "if new_toklist is None, new_tokdict must be None", new_tokdict)
        new_toklist = old_tokens._ParseResults__toklist
        new_tokdict = old_tokens._ParseResults__tokdict
    # we have to pass name=None here and then set __name after otherwise
    #  the constructor might generate a new tokdict item we don't want;
    #  this also ensures that asList and modal don't matter, since they
    #  only do anything when you name is not None, so we don't pass them
    new_tokens = cls(new_toklist)
    new_tokens._ParseResults__name = old_tokens._ParseResults__name
    new_tokens._ParseResults__parent = old_tokens._ParseResults__parent
    new_tokens._ParseResults__accumNames.update(old_tokens._ParseResults__accumNames)
    if new_tokdict is not None:
        new_tokens._ParseResults__tokdict.update(new_tokdict)
    return new_tokens


def evaluate_tokens(tokens, is_final=False):
    """Evaluate the given tokens in the computation graph."""
    if not USE_COMPUTATION_GRAPH:
        return tokens
    final_evaluate_tokens.enabled = True  # special variable used by cached_parse
    return evaluate_inner_tokens(tokens, is_final)


def evaluate_inner_tokens(tokens, is_final=False, evaluated_toklists=()):
    """Evaluate the given tokens once something in the computation graph is already being evaluated.
    Very performance sensitive."""
    if isinstance(tokens, ParseResults):

        # evaluate the list portion of the ParseResults
        old_toklist = tokens._ParseResults__toklist
        new_toklist = None
        for eval_old_toklist, eval_new_toklist in evaluated_toklists:
            if old_toklist == eval_old_toklist:
                new_toklist = eval_new_toklist
                break
        warnings = None
        if new_toklist is None:
            new_toklist, exc_node, warnings = evaluate_all_tokens(old_toklist, is_final, evaluated_toklists)
            if exc_node is not None:
                return exc_node
            # (avoid the overhead of everything below if there's no dictionary portion, which there almost never is; the
            #  evaluated toklist can also be ParseResults, if anything was merged into it, which already are the new tokens)
            if type(new_toklist) is list and not tokens._ParseResults__tokdict:
                new_tokens = tokens.copy()
                new_tokens._ParseResults__toklist = new_toklist
                return new_tokens if warnings is None else WarningsNode(new_tokens, warnings)
            # overwrite evaluated toklists rather than appending, since this
            #  should be all the information we need for evaluating the dictionary
            evaluated_toklists = ((old_toklist, new_toklist),)

        # evaluate the dictionary portion of the ParseResults
        new_tokdict = {}
        for name, occurrences in tokens._ParseResults__tokdict.items():
            new_occurrences = []
            for value, position in occurrences:
                if value is None:  # fake value created by build_new_toks_for
                    new_value = None
                else:
                    new_value = evaluate_inner_tokens(value, is_final, evaluated_toklists)
                    if isinstance(new_value, special_evaluated_nodes):
                        if not isinstance(new_value, WarningsNode):
                            return new_value
                        warnings = new_value.warnings if warnings is None else warnings + new_value.warnings
                        new_value = new_value.tokens
                new_occurrences.append(_ParseResultsWithOffset(new_value, position))
            new_tokdict[name] = new_occurrences

        new_tokens = make_modified_tokens(tokens, new_toklist, new_tokdict)

        if DEVELOP:  # avoid the overhead of the call if not develop
            internal_assert(set(tokens._ParseResults__tokdict.keys()) <= set(new_tokens._ParseResults__tokdict.keys()), "evaluate_inner_tokens on ParseResults failed to maintain tokdict keys", (tokens, "->", new_tokens))

        if warnings is not None:
            return WarningsNode(new_tokens, warnings)
        return new_tokens

    else:

        if evaluated_toklists:
            for eval_old_toklist, eval_new_toklist in evaluated_toklists:
                indices = multi_index_lookup(eval_old_toklist, tokens, indexable_types=indexable_evaluated_tokens_types)
                if indices is not None:
                    new_tokens = eval_new_toklist
                    for ind in indices:
                        new_tokens = new_tokens[ind]
                    return new_tokens
            complain(
                lambda: CoconutInternalException(
                    "inefficient reevaluation of tokens: {tokens} not in:\n{toklists}".format(
                        tokens=tokens,
                        toklists=pformat([eval_old_toklist for eval_old_toklist, eval_new_toklist in evaluated_toklists]),
                    ),
                ),
            )

        # base cases (performance sensitive; should be in likelihood order):
        if isinstance(tokens, (str, bool)) or tokens is None:
            return tokens

        elif isinstance(tokens, (ComputationNode, ManagedNode, SideEffectNode)):
            return evaluate_node_result(tokens.evaluate(), is_final)

        elif isinstance(tokens, list):
            result, exc_node, warnings = evaluate_all_tokens(tokens, is_final, evaluated_toklists)
            if exc_node is not None:
                return exc_node
            return result if warnings is None else WarningsNode(result, warnings)

        elif isinstance(tokens, tuple):
            result, exc_node, warnings = evaluate_all_tokens(tokens, is_final, evaluated_toklists, expand_inner=False)
            if exc_node is not None:
                return exc_node
            return tuple(result) if warnings is None else WarningsNode(tuple(result), warnings)

        elif isinstance(tokens, ExceptionNode):
            if is_final:
                tokens.evaluate()
            return tokens

        elif isinstance(tokens, DeferredNode):
            return tokens

        elif isinstance(tokens, WarningsNode):
            return evaluate_warnings_node(tokens, is_final)

        else:
            raise CoconutInternalException("invalid computation graph tokens", tokens)


def evaluate_node_result(result, is_final):
    """Get the tokens to use for a node in the computation graph from what evaluating it gave."""
    if is_final and isinstance(result, ExceptionNode):
        result.evaluate()
    elif isinstance(result, ParseResults):
        return make_modified_tokens(result, cls=MergeNode)
    elif isinstance(result, list):
        if len(result) == 1:
            return result[0]
        else:
            return MergeNode(result)
    elif isinstance(result, WarningsNode):
        return evaluate_warnings_node(result, is_final)
    else:
        return result


def evaluate_warnings_node(node, is_final):
    """Evaluate a WarningsNode that's among the tokens of a parse or is what a node evaluated to, showing its warnings
    if it's a final parse and otherwise giving a WarningsNode of what it evaluates to (see WarningsNode)."""
    result = node.tokens
    if isinstance(result, ParseResults):
        result = make_modified_tokens(result, cls=MergeNode)
    elif isinstance(result, list):
        result = result[0] if len(result) == 1 else MergeNode(result)
    if is_final:
        for warning in node.warnings:
            warning.evaluate()
        return result
    return WarningsNode(result, node.warnings)


class MergeNode(ParseResults):
    """A special type of ParseResults object that should be merged into outer tokens."""
    __slots__ = ()


def build_new_toks_for(tokens, new_toklist, unchanged=False):
    """Build new tokens from tokens to return just new_toklist."""
    # (avoid the overhead of looking for names to keep if there aren't any names, which there almost never are)
    if tokens._ParseResults__name is None and not tokens._ParseResults__tokdict:
        return new_toklist
    if USE_COMPUTATION_GRAPH and not isinstance(new_toklist, ExceptionNode):
        keep_names = [
            n for n in tokens._ParseResults__tokdict
            if n.startswith(always_keep_parse_name_prefix) or unchanged and n.startswith(keep_if_unchanged_parse_name_prefix)
        ]
        if tokens._ParseResults__name is not None and (
            tokens._ParseResults__name.startswith(always_keep_parse_name_prefix)
            or unchanged and tokens._ParseResults__name.startswith(keep_if_unchanged_parse_name_prefix)
        ):
            keep_names.append(tokens._ParseResults__name)
        if keep_names:
            new_tokens = make_modified_tokens(tokens, new_toklist)
            for name in keep_names:
                new_tokens[name] = None
            return new_tokens
    return new_toklist


cached_trim_arity = memoize()(_trim_arity)


class ComputationNode(pickleable_obj):
    """A single node in the computation graph."""
    __slots__ = ("action", "original", "loc", "tokens", "trim_arity")
    pprinting = False
    override_original = None
    add_to_loc = 0

    @classmethod
    @contextmanager
    def using_overrides(cls):
        override_original, cls.override_original = cls.override_original, None
        add_to_loc, cls.add_to_loc = cls.add_to_loc, 0
        try:
            yield
        finally:
            cls.override_original = override_original
            cls.add_to_loc = add_to_loc

    def __new__(cls, action, original, loc, tokens, trim_arity=True, ignore_no_tokens=False, ignore_one_token=False, greedy=False):
        """Create a ComputionNode to return from a parse action.

        If ignore_no_tokens, then don't call the action if there are no tokens.
        If ignore_one_token, then don't call the action if there is only one token.
        If greedy, then never defer the action until later."""
        if test_computation_graph_pickling:
            with CombineToNode.enable_pickling():
                try:
                    pickle.dumps(action, protocol=pickle.HIGHEST_PROTOCOL)
                except Exception:
                    raise ValueError("unpickleable action in ComputationNode: " + repr(action))
        if ignore_no_tokens and len(tokens) == 0 or ignore_one_token and len(tokens) == 1:
            # could be a ComputationNode, so we can't have an __init__
            return build_new_toks_for(tokens, tokens, unchanged=True)
        else:
            self = super(ComputationNode, cls).__new__(cls)
            self.action = action
            self.original = original
            self.loc = loc
            self.tokens = tokens
            self.trim_arity = trim_arity
            if greedy:
                final_evaluate_tokens.enabled = True  # special variable used by cached_parse
                return self.evaluate()
            else:
                return self

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, (self.action, self.original, self.loc, self.tokens, self.trim_arity))

    @property
    def name(self):
        """Get the name of the action."""
        name = getattr(self.action, "__name__", None)
        # repr(action) not defined for all actions, so must only be evaluated if getattr fails
        return name if name is not None else repr(self.action)

    def evaluate(self):
        """Get the result of evaluating the computation graph at this node.

        Very performance sensitive."""
        # note that this should never cache, since if a greedy Wrap that doesn't add to the packrat context
        #  hits the cache, it'll get the same ComputationNode object, but since it's greedy that object needs
        #  to actually be reevaluated
        if logger.tracing and not final_evaluate_tokens.enabled:
            logger.log_tag("cached_parse invalidated by", self)

        if self.trim_arity:
            using_action = cached_trim_arity(self.action)
        else:
            using_action = self.action
        using_original = self.original if self.override_original is None else self.override_original
        using_loc = self.loc + self.add_to_loc
        evaluated_toks = evaluate_inner_tokens(self.tokens)

        if logger.tracing:  # avoid the overhead of the call if not tracing
            logger.log_trace(self.name, using_original, using_loc, evaluated_toks, self.tokens)
        warnings = None
        if isinstance(evaluated_toks, special_evaluated_nodes):
            if not isinstance(evaluated_toks, WarningsNode):
                return evaluated_toks  # short-circuit if we got an ExceptionNode
            # (the action gets the tokens without the warnings found evaluating them, which go with what it returns)
            warnings = evaluated_toks.warnings
            evaluated_toks = evaluated_toks.tokens
        try:
            result = using_action(
                using_original,
                using_loc,
                evaluated_toks,
            )
        except CoconutException:
            raise
        except (Exception, AssertionError):
            logger.print_exc()
            error = CoconutInternalException("error computing action " + self.name + " of evaluated tokens", evaluated_toks)
            if embed_on_internal_exc:
                logger.warn_err(error)
                embed(depth=2)
            else:
                raise error

        out = build_new_toks_for(evaluated_toks, result)
        if logger.tracing:  # avoid the overhead if not tracing
            dropped_keys = set(self.tokens._ParseResults__tokdict.keys())
            if isinstance(out, ParseResults):
                dropped_keys -= set(out._ParseResults__tokdict.keys())
            if dropped_keys:
                logger.log_tag(self.name, "DROP " + repr(dropped_keys), wrap=False)
        if warnings is not None:
            return add_warnings(out, warnings)
        return out

    def __repr__(self):
        """Get a representation of the entire computation graph below this node."""
        if not logger.tracing:
            logger.warn_err(CoconutInternalException("ComputationNode.__repr__ called when not tracing"))
        inner_repr = "\n".join("\t" + line for line in repr(self.tokens).splitlines())
        if self.pprinting:
            return '("' + self.name + '",\n' + inner_repr + "\n)"
        else:
            return self.name + "(\n" + inner_repr + "\n)"


class DeferredNode(object):
    """A node in the computation graph that has had its evaluation explicitly deferred."""
    __slots__ = ("original", "loc", "tokens")

    def __init__(self, original, loc, tokens):
        self.original = original
        self.loc = loc
        self.tokens = tokens

    def evaluate(self):
        """Evaluate the deferred computation."""
        return unpack(self.tokens)


class SideEffectNode(object):
    """A node in the computation graph that performs a side effect when evaluated."""
    __slots__ = ("result", "side_effect")

    def __init__(self, result, side_effect):
        self.result = result
        self.side_effect = side_effect

    def evaluate(self):
        """Call the stored function to get the result."""
        self.side_effect()
        return self.result


class ManagedNode(pickleable_obj):
    """A node in the computation graph that evaluates its tokens inside of the context manager
    manager(original, loc, node), for managers that have to be active whenever the tokens they
    manage get evaluated (as with manage_evaluation) rather than while they get parsed (as with manage)."""
    __slots__ = ("manager", "original", "loc", "tokens")

    def __init__(self, manager, original, loc, tokens):
        self.manager = manager
        self.original = original
        self.loc = loc
        self.tokens = tokens

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, (self.manager, self.original, self.loc, self.tokens))

    def evaluate(self):
        """Evaluate the managed tokens inside of the manager."""
        using_original = self.original if ComputationNode.override_original is None else ComputationNode.override_original
        with self.manager(using_original, self.loc + ComputationNode.add_to_loc, self):
            evaluated_toks = evaluate_tokens(self.tokens)
        if isinstance(evaluated_toks, WarningsNode):
            return add_warnings(self.evaluated_result(evaluated_toks.tokens), evaluated_toks.warnings)
        return self.evaluated_result(evaluated_toks)

    def evaluated_result(self, evaluated_toks):
        """Get what evaluating the managed tokens gives, from the tokens they evaluated to."""
        # a single token without any names is used as it is, just as if the manager wasn't there, rather than
        #  merged into the outer tokens (returning a list makes evaluate_tokens do that), since merging turns
        #  the outer tokens' new toklist into a ParseResults, which evaluate_tokens then reuses as the value of
        #  any name for all of the outer tokens, making those tokens contain themselves
        if (
            isinstance(evaluated_toks, ParseResults)
            and len(evaluated_toks._ParseResults__toklist) == 1
            and not evaluated_toks._ParseResults__tokdict
        ):
            return evaluated_toks._ParseResults__toklist
        return evaluated_toks


class ExceptionNode(object):
    """A node in the computation graph that stores an exception that will be raised upon final evaluation."""
    __slots__ = ("exception_maker",)

    def __init__(self, exception_maker):
        if not USE_COMPUTATION_GRAPH:
            raise exception_maker()
        self.exception_maker = exception_maker

    def evaluate(self):
        """Raise the stored exception."""
        raise self.exception_maker()


class LaterExceptionNode(ExceptionNode):
    """An ExceptionNode for an error that isn't a syntax error, such as those of --pure, which a syntax error in
    the same statement should be reported instead of: what comes after it still gets evaluated, so that any syntax
    error found by handling it is raised first."""
    __slots__ = ()


class WarningsNode(pickleable_obj):
    """What a node in the computation graph evaluated to (tokens), together with warnings that were found evaluating it
    but are only to be shown if the parse it's in gets used (as nodes that show them when evaluated), the way that an
    ExceptionNode's error only gets raised then (see Compiler.name_handle).

    Since what's greedy gets evaluated as it's parsed, including in parses that don't get used, evaluating anything
    that the tokens of a WarningsNode are in gives a WarningsNode of what they evaluate to, with its warnings (so that
    actions get the tokens without them, and what they return gets them), until the evaluation that's final, which
    shows them. Among the tokens of a parse, and as what a node evaluates to, a WarningsNode stands for its tokens
    as they would be there without the warnings."""
    __slots__ = ("tokens", "warnings")

    def __init__(self, tokens, warnings):
        self.tokens = tokens
        self.warnings = warnings

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, (self.tokens, self.warnings))

    def __repr__(self):
        """Get a representation of the tokens and the warnings found evaluating them."""
        return "WarningsNode(" + repr(self.tokens) + ", " + repr(self.warnings) + ")"


# the nodes that evaluate_tokens can evaluate to that aren't tokens
special_evaluated_nodes = (ExceptionNode, WarningsNode)


def add_warnings(tokens, warnings):
    """Add the given warnings (found evaluating what tokens came from) to what a node evaluated to (see WarningsNode)."""
    if isinstance(tokens, ExceptionNode):
        return tokens
    if isinstance(tokens, WarningsNode):
        return WarningsNode(tokens.tokens, warnings + tokens.warnings)
    return WarningsNode(tokens, warnings)


class CombineToNode(Combine, pickleable_obj):
    """Modified Combine to work with the computation graph."""
    __slots__ = ()
    validation_dict = None
    pickling_enabled = False

    def _combine(self, original, loc, tokens):
        """Implement the parse action for Combine."""
        combined_tokens = super(CombineToNode, self).postParse(original, loc, tokens)
        if DEVELOP:  # avoid the overhead of the call if not develop
            internal_assert(len(combined_tokens) == 1, "Combine produced multiple tokens", combined_tokens)
        return combined_tokens[0]

    @override
    def postParse(self, original, loc, tokens):
        """Create a ComputationNode for Combine."""
        return ComputationNode(self._combine, original, loc, tokens, ignore_no_tokens=True, ignore_one_token=True, trim_arity=False)

    def __reduce__(self):
        if self.pickling_enabled:
            return (identifier_to_parse_elem, (parse_elem_to_identifier(self, self.validation_dict),))
        else:
            return super(CombineToNode, self).__reduce__()

    @classmethod
    @contextmanager
    def enable_pickling(cls, validation_dict=None):
        """Context manager to enable pickling for CombineToNode."""
        old_validation_dict, cls.validation_dict = cls.validation_dict, validation_dict
        old_pickling_enabled, cls.pickling_enabled = cls.pickling_enabled, True
        try:
            yield
        finally:
            cls.pickling_enabled = old_pickling_enabled
            cls.validation_dict = old_validation_dict


if USE_COMPUTATION_GRAPH:
    combine = CombineToNode
else:
    combine = Combine


def add_action(item, action, make_copy=None):
    """Add a parse action to the given item."""
    if make_copy is None:
        item = maybe_copy_elem(item, "attach")
    elif make_copy:
        item = item.copy()
    return item.addParseAction(action)


def get_func_args(func):
    """Inspect a function to determine its argument names."""
    code = getattr(func, "__code__", None)
    if isinstance(code, CodeType):  # (which is much faster than using inspect)
        return list(code.co_varnames[:code.co_argcount])
    elif PY2:
        return inspect.getargspec(func)[0]
    else:
        return inspect.getfullargspec(func)[0]


def should_trim_arity(func):
    """Determine if we need to call _trim_arity on func."""
    annotation = getattr(func, "trim_arity", None)
    if annotation is not None:
        return annotation
    try:
        func_args = get_func_args(func)
    except TypeError:
        return True
    if not func_args:
        return True
    if func_args[0] == "self":
        func_args.pop(0)
    if func_args[:3] == ["original", "loc", "tokens"]:
        return False
    return True


class NoGraphAction(pickleable_obj):
    """A parse action for when there is no computation graph that, like ComputationNode, doesn't call action when
    there are no tokens or only one token and it's set to ignore those."""
    __slots__ = ("action", "trim_arity", "ignore_no_tokens", "ignore_one_token")

    def __init__(self, action, trim_arity, ignore_no_tokens, ignore_one_token):
        self.action = action
        self.trim_arity = trim_arity
        self.ignore_no_tokens = ignore_no_tokens
        self.ignore_one_token = ignore_one_token

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, (self.action, self.trim_arity, self.ignore_no_tokens, self.ignore_one_token))

    def __call__(self, original, loc, tokens):
        if self.ignore_no_tokens and len(tokens) == 0 or self.ignore_one_token and len(tokens) == 1:
            return tokens
        using_action = cached_trim_arity(self.action) if self.trim_arity else self.action
        return using_action(original, loc, tokens)


def attach(item, action, ignore_no_tokens=None, ignore_one_token=None, ignore_arguments=None, trim_arity=None, make_copy=None, **kwargs):
    """Set the parse action for the given item to create a node in the computation graph."""
    if ignore_arguments is None:
        ignore_arguments = getattr(action, "ignore_arguments", False)
    # if ignore_arguments, then we can just pass in the computation graph and have it be ignored
    if not ignore_arguments:
        # use the action's annotations to generate the defaults
        if ignore_no_tokens is None:
            ignore_no_tokens = getattr(action, "ignore_no_tokens", False)
        if ignore_one_token is None:
            ignore_one_token = getattr(action, "ignore_one_token", False)
        if trim_arity is None:
            trim_arity = should_trim_arity(action)
        if USE_COMPUTATION_GRAPH:
            # only include keyword arguments in the partial that are not the same as the default
            if ignore_no_tokens:
                kwargs["ignore_no_tokens"] = ignore_no_tokens
            if ignore_one_token:
                kwargs["ignore_one_token"] = ignore_one_token
            if not trim_arity:
                kwargs["trim_arity"] = trim_arity
            action = partial(ComputationNode, action, **kwargs)
        # (without the computation graph, actions are called right away, but still not on the tokens they ignore)
        elif ignore_no_tokens or ignore_one_token:
            action = NoGraphAction(action, trim_arity, ignore_no_tokens, ignore_one_token)
    return add_action(item, action, make_copy)


def final_evaluate_tokens(tokens):
    """Same as evaluate_tokens but should only be used once a parse is assured."""
    if not final_evaluate_tokens.enabled:  # handled by cached_parse
        return tokens
    result = evaluate_tokens(tokens, is_final=True)
    # clear packrat cache after evaluating tokens so error creation gets to see the cache
    clear_packrat_cache()
    return result


final_evaluate_tokens.enabled = True


def final(item, manager=None):
    """Collapse the computation graph upon parsing the given item (inside manager(original, loc, tokens) if given)."""
    # evaluate_tokens expects a computation graph, so we just call add_action directly
    if manager is None:
        return add_action(trace(item), final_evaluate_tokens)
    return add_action(trace(item), ManagedFinalEvaluator(manager))


class ManagedFinalEvaluator(pickleable_obj):
    """A parse action that does final_evaluate_tokens inside of manager(original, loc, tokens) (see final)."""
    __slots__ = ("manager",)

    def __init__(self, manager):
        self.manager = manager

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, (self.manager,))

    def __call__(self, original, loc, tokens):
        if not final_evaluate_tokens.enabled:  # handled by cached_parse
            return tokens
        with self.manager(original, loc, tokens):
            return final_evaluate_tokens(tokens)


def defer(item):
    """Defers evaluation of the given item.
    Only does any actual deferring if USE_COMPUTATION_GRAPH is True."""
    return add_action(item, DeferredNode)


def unpack(tokens):
    """Evaluate and unpack the given computation graph."""
    logger.log_tag("unpack", tokens)
    tokens = final_evaluate_tokens(tokens)
    if isinstance(tokens, ParseResults) and len(tokens) == 1:
        tokens = tokens[0]
    return tokens


def in_incremental_mode():
    """Determine if we are using incremental parsing mode."""
    return ParserElement._incrementalEnabled and not ParserElement._incrementalWithResets


def force_reset_packrat_cache():
    """Forcibly reset the packrat cache and all packrat stats, keeping how incremental parsing is set up."""
    if ParserElement._incrementalEnabled:
        # (both of these have to be found before incremental parsing is disabled, since disabling it changes them: without
        #  the settings it was enabled with, it would be enabled again with the defaults, which, for incremental mode, cache
        #  successes as well, so that the cache of each parse in incremental mode after one in an isolated_packrat_cache
        #  would get much larger)
        cache_size = incremental_mode_cache_size if in_incremental_mode() else default_incremental_cache_size
        incremental_info = ParserElement.getIncrementalInfo()
        ParserElement._incrementalEnabled = False
        ParserElement.enableIncremental(
            cache_size,
            **incremental_info  # no comma for py2
        )
    else:
        ParserElement._packratEnabled = False
        ParserElement.enablePackrat(packrat_cache_size)


def swap_packrat_cache(new_cache=None):
    """Replace the packrat cache with new_cache (or, if not given, forcibly reset it), returning the old one.

    Without incremental parsing, on cPyparsing, this replaces what's in ParserElement.packrat_cache rather than
    ParserElement.packrat_cache itself, since it's done for every inner parse, and changing an attribute of ParserElement
    makes all the parsing after it slower (see set_packrat_context)."""
    if CPYPARSING and not ParserElement._incrementalEnabled:
        packrat_cache = ParserElement.packrat_cache
        old_cache = packrat_cache.cache
        packrat_cache.cache = old_cache.__class__() if new_cache is None else new_cache
    else:
        old_cache = ParserElement.packrat_cache
        if new_cache is None:
            force_reset_packrat_cache()
        else:
            ParserElement.packrat_cache = new_cache
    return old_cache


@contextmanager
def isolated_packrat_cache():
    """Give the parses in this context their own packrat cache, so that they leave the current one as it was.

    In incremental mode, the current cache is saved to the cache file, where entries from parsing the file with a
    different grammar (like the parse for an error's possible causes) would look like how far parsing the file got
    the next time it's compiled."""
    if not ParserElement._packratEnabled:
        yield
        return
    old_cache_stats = ParserElement.packrat_cache_stats[:]
    # (resetting the cache replaces these, rather than clearing them, so nothing from the parses in this context gets
    #  into the ones put back)
    old_incremental_state = [
        (attr, getattr(ParserElement, attr)) for attr in incremental_state_attrs if hasattr(ParserElement, attr)
    ] if ParserElement._incrementalEnabled else []
    old_cache = swap_packrat_cache()
    try:
        yield
    finally:
        swap_packrat_cache(old_cache)
        ParserElement.packrat_cache_stats[:] = old_cache_stats
        for attr, value in old_incremental_state:
            setattr(ParserElement, attr, value)


@contextmanager
def parsing_context(inner_parse=None):
    """Context to manage the packrat cache across parse calls."""
    current_cache_matters = (
        inner_parse is not False
        and ParserElement._packratEnabled
    )
    new_cache_matters = (
        inner_parse is not True
        and ParserElement._incrementalEnabled
        and not ParserElement._incrementalWithResets
    )
    will_clear_cache = (
        not ParserElement._incrementalEnabled
        or ParserElement._incrementalWithResets
    )
    if (
        current_cache_matters
        and new_cache_matters
        and ParserElement._incrementalWithResets
    ):
        incrementalWithResets, ParserElement._incrementalWithResets = ParserElement._incrementalWithResets, False
        try:
            yield
        finally:
            ParserElement._incrementalWithResets = incrementalWithResets
            dehybridize_cache()
    elif (
        current_cache_matters
        and will_clear_cache
    ):
        # give inner parser a new packrat cache, storing the old one
        old_cache_stats = ParserElement.packrat_cache_stats[:]
        old_cache = swap_packrat_cache()
        try:
            yield
        finally:
            swap_packrat_cache(old_cache)
            if logger.verbose:
                ParserElement.packrat_cache_stats[0] += old_cache_stats[0]
                ParserElement.packrat_cache_stats[1] += old_cache_stats[1]
    elif not will_clear_cache:
        try:
            yield
        finally:
            dehybridize_cache()
    else:
        yield


@contextmanager
def unshared_incremental_text(text, inner_parse=None):
    """Context for parsing text that isn't a whole file (anything but inner_parse=False) without making incremental
    parsing compare it to every other text it's parsed.

    For each new text, incremental parsing finds what it has in common with every text it's parsed before, so that it
    can reuse the cached parses of their common prefixes and suffixes, and keeps that list for as long as the cache
    lasts. Coconut also parses many small texts along the way (each line for operator definitions, f-string expressions,
    the rest of the file from each character of an f-string, ...), so without this, the lists (and the time it takes to
    make them) would grow with the square of how many texts a process has parsed, never shrinking even when the cache is
    cleared (e.g. after every file the command line compiles). So these texts are only compared with themselves (so
    parsing the same text again still reuses its cached parses), and are forgotten once they're parsed."""
    if not ParserElement._incrementalEnabled or inner_parse is False:
        yield
        return
    all_prefixes_and_suffixes = ParserElement._instring_prefixes_and_suffixes
    if text in all_prefixes_and_suffixes:
        yield
        return
    furthest_locs = ParserElement._furthest_locs
    had_furthest_loc = text in furthest_locs
    all_prefixes_and_suffixes[text] = [(text, len(text), len(text))]
    try:
        yield
    finally:
        all_prefixes_and_suffixes.pop(text, None)
        if not had_furthest_loc:
            furthest_locs.pop(text, None)
        getattr(ParserElement, "_incremental_highest_locs", {}).pop(text, None)


class StartOfStrGrammar(object):
    """A container object that denotes grammars that should always be parsed at the start of the string."""
    __slots__ = ("grammar", "parse_element_index", "__weakref__")
    start_marker = StringStart()

    def __init__(self, grammar):
        self.grammar = grammar
        if all_parse_elements is not None:
            self.parse_element_index = len(all_parse_elements)
            all_parse_elements.append(wkref(self))

    def with_start_marker(self):
        """Get the grammar with the start marker."""
        internal_assert(not CPYPARSING, "StartOfStrGrammar.with_start_marker() should only be necessary without cPyparsing")
        return self.start_marker + self.grammar

    def apply(self, grammar_transformer):
        """Apply a function to transform the grammar."""
        self.grammar = grammar_transformer(self.grammar)

    @property
    def name(self):
        return get_name(self.grammar)

    def setName(self, *args, **kwargs):
        """Equivalent to .grammar.setName."""
        return self.grammar.setName(*args, **kwargs)


# maps (id(grammar), for_scan, add_unpack) to (grammar, prepped grammar)
_prepped_grammar_cache = {}


def prep_grammar(grammar, for_scan, streamline=False, add_unpack=False):
    """Prepare a grammar item to be used as the root of a parse.

    Results are cached, since preparing a grammar (especially with add_unpack,
    which copies it) is expensive and the same root grammars are used repeatedly."""
    if streamline:
        return _prep_grammar(grammar, for_scan, streamline, add_unpack)
    cache_key = (id(grammar), for_scan, add_unpack)
    cached = _prepped_grammar_cache.get(cache_key)
    # check identity in case the original grammar was garbage collected and its id reused
    if cached is not None and cached[0] is grammar:
        return cached[1]
    prepped = _prep_grammar(grammar, for_scan, streamline, add_unpack)
    _prepped_grammar_cache[cache_key] = (grammar, prepped)
    return prepped


def _prep_grammar(grammar, for_scan, streamline=False, add_unpack=False):
    """Prepare a grammar item to be used as the root of a parse (uncached)."""
    if isinstance(grammar, StartOfStrGrammar):
        if for_scan:
            grammar = grammar.with_start_marker()
        else:
            grammar = grammar.grammar
    if add_unpack:
        grammar = add_action(grammar, unpack)
    grammar = trace(grammar)
    if streamline:
        grammar.streamlined = False
        grammar.streamline()
    else:
        grammar.streamlined = True
    return grammar.parseWithTabs()


def parse(grammar, text, inner=None, eval_parse_tree=True, **kwargs):
    """Parse text using grammar."""
    with parsing_context(inner), (unshared_incremental_text(text, inner) if ParserElement._incrementalEnabled else noop_context):
        result = prep_grammar(grammar, for_scan=False).parseString(text, **kwargs)
        if eval_parse_tree:
            result = unpack(result)
        return result


def all_matches(grammar, text, inner=None, eval_parse_tree=True):
    """Find all matches for grammar in text."""
    kwargs = {}
    if CPYPARSING and isinstance(grammar, StartOfStrGrammar):
        grammar = grammar.grammar
        kwargs["maxStartLoc"] = 0
    with parsing_context(inner), (unshared_incremental_text(text, inner) if ParserElement._incrementalEnabled else noop_context):
        for tokens, start, stop in prep_grammar(grammar, for_scan=True).scanString(text, **kwargs):
            if eval_parse_tree:
                tokens = unpack(tokens)
            yield tokens, start, stop


def first_match(grammar, text, inner=None, eval_parse_tree=True):
    """Get the (tokens, start, stop) of the first match for grammar in text, or (None, None, None) if there isn't one."""
    matches = all_matches(grammar, text, inner, eval_parse_tree)
    # (without being closed, all_matches would stay in its parsing_context until it's garbage collected, which on PyPy
    #  can be in the middle of some later parse, whose packrat cache would then be replaced with the one from before this,
    #  so that its errors wouldn't see how far it had gotten)
    try:
        for tokens, start, stop in matches:
            return tokens, start, stop
        return None, None, None
    finally:
        matches.close()


def cached_parse(
    computation_graph_cache,
    grammar,
    text,
    inner=None,
    eval_parse_tree=True,
    scan_string=False,
    include_tokens=True,
    cache_prefixes=False,
):
    """Version of parse that caches the result when it's a pure ComputationNode."""
    if not include_tokens:
        eval_parse_tree = False
    if not CPYPARSING:  # caching is only supported on cPyparsing
        if scan_string:
            return first_match(grammar, text, inner, eval_parse_tree)
        else:
            return parse(grammar, text, inner)

    hit_key = None
    if cache_prefixes:
        # only iterate over keys, not items, so we don't mark everything as alive
        for key in computation_graph_cache:
            prefix, is_at_end = key
            # the assumption here is that if the prior parse didn't make it to the end,
            #  then we can freely change the text after the end of where it made it,
            #  but if it did make it to the end, then we can't add more text after that
            if (
                is_at_end and text == prefix
                or not is_at_end and text.startswith(prefix)
            ):
                hit_key = key
                break
    # without cache_prefixes, only parses that made it to the end are stored,
    #  so the only key that can match is the text itself
    elif (text, True) in computation_graph_cache:
        hit_key = (text, True)

    if hit_key is not None:
        if scan_string:
            tokens, start, stop = computation_graph_cache[hit_key]
        else:
            tokens = computation_graph_cache[hit_key]
        if DEVELOP:
            logger.record_stat("cached_parse", True)
            logger.log_tag("cached_parse hit", (hit_key[0], text[len(hit_key[0]):], tokens))
    else:
        # disable token evaluation by final() to allow us to get a ComputationNode;
        #  this makes long parses very slow, however, so once a greedy parse action
        #  is hit such that evaluate_tokens gets called, evaluate_tokens will set
        #  final_evaluate_tokens.enabled back to True, which speeds up the rest of the
        #  parse and tells us that something greedy happened so we can't cache
        final_evaluate_tokens.enabled = False
        # without incremental parsing, the parse gets a packrat cache of its own (see parsing_context), which is kept for
        #  evaluating what it parsed, so that the errors and warnings made while evaluating it (e.g. for an f-string in the
        #  expression of another one) see how far parsing it got, as they do with incremental parsing, whose cache is kept
        #  (the parse itself then doesn't need a context of its own, which it would get a new cache from)
        eval_in_parse_context = include_tokens and eval_parse_tree and not ParserElement._incrementalEnabled
        with parsing_context(inner) if eval_in_parse_context else noop_context:
            parse_inner = False if eval_in_parse_context else inner
            try:
                if scan_string:
                    tokens, start, stop = first_match(grammar, text, parse_inner, eval_parse_tree=False)
                else:
                    stop, tokens = parse(grammar, text, parse_inner, eval_parse_tree=False, returnLoc=True)
                if not include_tokens:
                    tokens = bool(tokens)
                if not final_evaluate_tokens.enabled:
                    is_at_end = True if stop is None else stop >= len(text)
                    if cache_prefixes or is_at_end:
                        prefix = text if stop is None else text[:stop + 1]
                        if scan_string:
                            computation_graph_cache[(prefix, is_at_end)] = tokens, start, stop
                        else:
                            computation_graph_cache[(prefix, is_at_end)] = tokens
            finally:
                if DEVELOP:
                    logger.record_stat("cached_parse", False)
                    logger.log_tag(
                        "cached_parse miss " + ("-> stored" if not final_evaluate_tokens.enabled else "(not stored)"),
                        text,
                        multiline=True,
                    )
                final_evaluate_tokens.enabled = True
            if eval_in_parse_context:
                tokens = unpack(tokens)
                eval_parse_tree = False

    if include_tokens and eval_parse_tree:
        # (in a packrat context of its own, like the parse that's being evaluated: evaluating parse results clears the
        #  packrat cache, which, without incremental parsing, would otherwise be the cache of the parse that this is
        #  in, so that the errors and warnings made later in that parse wouldn't see how far it had gotten, making them
        #  end where they start, unlike with incremental parsing)
        with parsing_context(inner):
            tokens = unpack(tokens)
    if scan_string:
        return tokens, start, stop
    else:
        return tokens


def try_parse(grammar, text, inner=None, eval_parse_tree=True):
    """Attempt to parse text using grammar else None."""
    try:
        return parse(grammar, text, inner, eval_parse_tree)
    except ParseBaseException:
        return None


def cached_try_parse(cache, grammar, text, inner=None, eval_parse_tree=True, **kwargs):
    """Cached version of try_parse."""
    if not CPYPARSING:  # scan_string on StartOfStrGrammar is only fast on cPyparsing
        return try_parse(grammar, text, inner, eval_parse_tree)
    if not isinstance(grammar, StartOfStrGrammar):
        grammar = StartOfStrGrammar(grammar)
    tokens, start, stop = cached_parse(cache, grammar, text, inner, eval_parse_tree, scan_string=True, **kwargs)
    return tokens


def does_parse(grammar, text, inner=None):
    """Determine if text can be parsed using grammar."""
    return try_parse(grammar, text, inner, eval_parse_tree=False)


def cached_does_parse(cache, grammar, text, inner=None, **kwargs):
    """Cached version of does_parse."""
    return cached_try_parse(cache, grammar, text, inner, include_tokens=False, **kwargs)


def parse_where(grammar, text, inner=None):
    """Determine where the first parse is."""
    tokens, start, stop = first_match(grammar, text, inner, eval_parse_tree=False)
    return start, stop


def cached_parse_where(cache, grammar, text, inner=None, **kwargs):
    """Cached version of parse_where."""
    tokens, start, stop = cached_parse(cache, grammar, text, inner, scan_string=True, include_tokens=False, **kwargs)
    return start, stop


def match_in(grammar, text, inner=None):
    """Determine if there is a match for grammar anywhere in text."""
    start, stop = parse_where(grammar, text, inner)
    internal_assert((start is None) == (stop is None), "invalid parse_where results", (start, stop))
    return start is not None


def cached_match_in(cache, grammar, text, inner=None, **kwargs):
    """Cached version of match_in."""
    start, stop = cached_parse_where(cache, grammar, text, inner, **kwargs)
    internal_assert((start is None) == (stop is None), "invalid cached_parse_where results", (start, stop))
    return start is not None


def transform(grammar, text, inner=None):
    """Transform text by replacing matches to grammar."""
    kwargs = {}
    if CPYPARSING and isinstance(grammar, StartOfStrGrammar):
        grammar = grammar.grammar
        kwargs["maxStartLoc"] = 0
    with parsing_context(inner), (unshared_incremental_text(text, inner) if ParserElement._incrementalEnabled else noop_context):
        result = prep_grammar(grammar, add_unpack=True, for_scan=True).transformString(text, **kwargs)
        if result == text:
            result = None
        return result


# -----------------------------------------------------------------------------------------------------------------------
# TARGETS:
# -----------------------------------------------------------------------------------------------------------------------

# (these are in coconut.compiler_settings so that they can be used without importing the compiler)
from coconut.compiler_settings import (  # NOQA
    on_new_python,
    raw_sys_target,
    sys_target,
    get_psf_target,
)


def get_vers_for_target(target):
    """Gets a list of the versions supported by the given target."""
    target_info = get_target_info(target)
    if not target_info:
        return supported_py2_vers + supported_py3_vers
    elif len(target_info) == 1:
        if target_info == (2,):
            return supported_py2_vers
        elif target_info == (3,):
            return supported_py3_vers
        else:
            raise CoconutInternalException("invalid target info", target_info)
    elif target_info[0] == 2:
        return tuple(ver for ver in supported_py2_vers if ver >= target_info)
    elif target_info[0] == 3:
        return tuple(ver for ver in supported_py3_vers if ver >= target_info)
    else:
        raise CoconutInternalException("invalid target info", target_info)


def get_target_info_smart(target, mode="lowest"):
    """Converts target into a length 2 Python version tuple.

    Modes:
    - "lowest" (default): Gets the lowest version supported by the target.
    - "highest": Gets the highest version supported by the target.
    - "nearest": Gets the supported version that is nearest to the current one.
    """
    supported_vers = get_vers_for_target(target)
    if mode == "lowest":
        return supported_vers[0]
    elif mode == "highest":
        return supported_vers[-1]
    elif mode == "nearest":
        sys_ver = sys.version_info[:2]
        if sys_ver in supported_vers:
            return sys_ver
        elif sys_ver > supported_vers[-1]:
            return supported_vers[-1]
        elif sys_ver < supported_vers[0]:
            return supported_vers[0]
        else:
            raise CoconutInternalException("invalid sys version", sys_ver)
    else:
        raise CoconutInternalException("unknown get_target_info_smart mode", mode)


# -----------------------------------------------------------------------------------------------------------------------
# PARSING INTROSPECTION:
# -----------------------------------------------------------------------------------------------------------------------

# incremental lookup indices
_lookup_elem = 0
_lookup_orig = 1
_lookup_loc = 2
# _lookup_bools = 3
# _lookup_context = 4
assert _lookup_elem == 0, "lookup must start with elem"

# incremental value indices
_value_exc_loc_or_ret = 0
_value_furthest_loc = 1
_value_highest_loc_offset = 2
_value_useful = -1
assert _value_exc_loc_or_ret == 0, "value must start with exc loc / ret"
assert _value_useful == -1, "value must end with usefullness obj"

# the state of incremental parsing that resetting the packrat cache resets (along with the cache itself)
incremental_state_attrs = ("_instring_prefixes_and_suffixes", "_furthest_locs", "_incremental_highest_locs")

# how far parsing a string got in incremental mode, counting the parses that made the results it reused (which the
#  cache doesn't show; see get_highest_parse_loc), on cPyparsing (but not pure-Python pyparsing, which has no
#  incremental mode)
get_incremental_highest_loc = getattr(ParserElement, "getIncrementalHighestLoc", None)


def shallow_copy_elem(item):
    """Copy the given grammar element without copying the elements it contains, which pyparsing's copy
    method also copies (recursively, for ParseExpressions), though modifying the copy (by adding parse
    actions or appending alternatives) doesn't modify them."""
    if isinstance(item, ParseExpression):
        new_item = ParserElement.copy(item)
        new_item.exprs = item.exprs[:]
        return new_item
    return item.copy()


def maybe_copy_elem(item, name):
    """Copy the given grammar element if it's referenced somewhere else."""
    item_ref_count = sys.getrefcount(item) if CPYTHON else float("inf")
    if on_new_python:
        temp_grammar_item_ref_count = 1
    elif isinstance(min_observed_ref_count, dict):
        temp_grammar_item_ref_count = min_observed_ref_count[name]
    else:
        temp_grammar_item_ref_count = min_observed_ref_count
    internal_assert(lambda: item_ref_count >= temp_grammar_item_ref_count, "add_action got item with too low ref count", (item, type(item), item_ref_count))
    if item_ref_count <= temp_grammar_item_ref_count:
        if DEVELOP:
            logger.record_stat("maybe_copy_" + name, False)
        return item
    else:
        if DEVELOP:
            logger.record_stat("maybe_copy_" + name, True)
        return shallow_copy_elem(item)


def hasaction(elem):
    """Determine if the given grammar element has any actions associated with it."""
    return (
        MODERN_PYPARSING
        or elem.parseAction
        or elem.resultsName is not None
        or elem.debug
    )


@contextmanager
def using_fast_grammar_methods():
    """Enables grammar methods that modify their operands when they aren't referenced elsewhere."""
    if MODERN_PYPARSING:
        yield
        return

    def fast_add(self, other):
        if hasaction(self):
            return old_add(self, other)
        self = maybe_copy_elem(self, "add")
        self += other
        return self
    old_add, And.__add__ = And.__add__, fast_add

    def fast_or(self, other):
        if hasaction(self):
            return old_or(self, other)
        self = maybe_copy_elem(self, "or")
        self |= other
        return self
    old_or, MatchFirst.__or__ = MatchFirst.__or__, fast_or

    try:
        yield
    finally:
        And.__add__ = old_add
        MatchFirst.__or__ = old_or


def get_func_closure(func):
    """Get variables in func's closure."""
    if PY2:
        varnames = func.func_code.co_freevars
        cells = func.func_closure
    else:
        varnames = func.__code__.co_freevars
        cells = func.__closure__
    return {v: c.cell_contents for v, c in zip(varnames, cells)}


def get_pyparsing_cache():
    """Extract the underlying pyparsing packrat cache."""
    packrat_cache = ParserElement.packrat_cache
    if isinstance(packrat_cache, dict):  # if enablePackrat is never called
        return packrat_cache
    elif CPYPARSING:
        return packrat_cache.cache  # cPyparsing adds this
    else:  # on pyparsing we have to do this
        try:
            # this is sketchy, so errors should only be complained
            #  use .set instead of .get for the sake of MODERN_PYPARSING
            return get_func_closure(packrat_cache.set.__func__)["cache"]
        except Exception as err:
            complain(err)
            return {}


def packrat_cache_in_use():
    """Whether parsing anything now could change a packrat cache that matters: one that incremental parsing keeps
    across parses, or one with entries from a parse that's still going on (which, on cPyparsing, any other parse
    clears, changing where that parse's later errors and warnings end)."""
    return ParserElement._incrementalEnabled or bool(get_pyparsing_cache())


def should_clear_cache(force=False):
    """Determine if we should be clearing the packrat cache."""
    if force:
        return True
    elif not ParserElement._packratEnabled:
        return False
    elif ParserElement._incrementalEnabled:
        if not in_incremental_mode():
            return repeatedly_clear_incremental_cache
        if (
            incremental_cache_limit is not None
            and len(ParserElement.packrat_cache) > incremental_cache_limit
        ):
            return "smart"
        return False
    else:
        return True


def add_packrat_cache_items(new_items, clear_first=False):
    """Add the given items to the packrat cache."""
    if clear_first:
        ParserElement.packrat_cache.clear()
    if new_items:
        if PY2 or not CPYPARSING:
            for lookup, value in new_items:
                ParserElement.packrat_cache.set(lookup, value)
        else:
            ParserElement.packrat_cache.update(new_items)


def execute_clear_strat(clear_cache):
    """Clear PyParsing cache using clear_cache."""
    orig_cache_len = None
    if clear_cache is True:
        # clear cache without resetting stats
        ParserElement.packrat_cache.clear()
    elif clear_cache == "smart":
        orig_cache_len = execute_clear_strat("useless")
        cleared_frac = (orig_cache_len - len(get_pyparsing_cache())) / orig_cache_len
        if cleared_frac < require_cache_clear_frac:
            logger.log("Packrat cache pruning using 'useless' strat failed; falling back to 'second half' strat.")
            execute_clear_strat("second half")
    else:
        internal_assert(CPYPARSING, "unsupported clear_cache strategy", clear_cache)
        cache = get_pyparsing_cache()
        orig_cache_len = len(cache)
        if clear_cache == "useless":
            keys_to_del = []
            for lookup, value in cache.items():
                if not value[_value_useful][0]:
                    keys_to_del.append(lookup)
            for del_key in keys_to_del:
                del cache[del_key]
        elif clear_cache == "second half":
            all_keys = tuple(cache.keys())
            for del_key in all_keys[len(all_keys) // 2: len(all_keys)]:
                del cache[del_key]
        else:
            raise CoconutInternalException("invalid clear_cache strategy", clear_cache)
    return orig_cache_len


def dehybridize_cache():
    """Dehybridize any hybrid entries in the incremental parsing cache."""
    if (
        CPYPARSING
        # if we're not in incremental mode, we just throw away the cache
        #  after every parse, so no need to dehybridize it
        and in_incremental_mode()
        and ParserElement.getIncrementalInfo()["hybrid_mode"]
    ):
        cache = get_pyparsing_cache()
        new_entries = {}
        for lookup, value in cache.items():
            cached_item = value[0]
            if cached_item is not True and not isinstance(cached_item, int):
                new_entries[lookup] = (True,) + value[1:]
        cache.update(new_entries)


def clear_packrat_cache(force=False):
    """Clear the packrat cache if applicable.
    Very performance-sensitive for incremental parsing mode."""
    clear_cache = should_clear_cache(force=force)
    if clear_cache:
        if DEVELOP:
            start_time = get_clock_time()
        orig_cache_len = execute_clear_strat(clear_cache)
        # always dehybridize after cache clear so we're dehybridizing the fewest items
        dehybridize_cache()
        if DEVELOP and orig_cache_len is not None:
            logger.log("Pruned packrat cache from {orig_len} items to {new_len} items using {strat!r} strategy ({time} secs).".format(
                orig_len=orig_cache_len,
                new_len=len(get_pyparsing_cache()),
                strat=clear_cache,
                time=get_clock_time() - start_time,
            ))
    return clear_cache


def get_cache_items_for(original, only_useful=False, exclude_stale=True):
    """Get items from the pyparsing cache filtered to only be from parsing original."""
    cache = get_pyparsing_cache()
    for lookup, value in cache.items():
        got_orig = lookup[_lookup_orig]
        internal_assert(lambda: isinstance(got_orig, (bytes, str)), "failed to look up original in pyparsing cache item", (lookup, value))
        if ParserElement._incrementalEnabled:
            (is_useful,) = value[_value_useful]
            if only_useful and not is_useful:
                continue
            if exclude_stale and is_useful >= 2:
                continue
        if got_orig == original:
            yield lookup, value


def same_incremental_text(text):
    """In incremental mode, get the string object that incremental parsing knows text by, if it's parsed (or been
    told about) a string equal to text, or else text.

    Incremental parsing looks up the strings it's parsed (and the cache items for them) by equality, which compares
    every character of two equal strings unless they're the same object, so parsing a new string object equal to one
    it's parsed before (as the language server does when it compiles the same text again, and as compiling a file
    that hasn't changed since its cache file was saved does) would compare the whole text for every cache item it
    reused (several times the time it takes to parse a large file)."""
    if in_incremental_mode():
        for other, _, _ in ParserElement._instring_prefixes_and_suffixes.get(text, ()):
            if other == text:
                return other
    return text


# the whole texts that incremental parsing knows (not the parts of them that are parsed on their own, which
#  unshared_incremental_text forgets as soon as they're parsed), from the least to the most recently parsed, each with
#  whether parsing it succeeded (see forget_old_incremental_texts)
incremental_texts = OrderedDict()


def add_incremental_text(text):
    """In incremental mode, make the texts parsed after this compare themselves to text (as they do to every whole
    file parsed before them), so that they can reuse the cache items from parsing text for what they have in common
    with it, even though text hasn't been parsed in this process (as for the items loaded from a cache file)."""
    if in_incremental_mode():
        all_prefixes_and_suffixes = ParserElement._instring_prefixes_and_suffixes
        if text not in all_prefixes_and_suffixes:
            all_prefixes_and_suffixes[text] = [(text, len(text), len(text))]
            # (as if parsing it had succeeded, since its cache items were saved after it was parsed; see
            #  forget_old_incremental_texts)
            incremental_texts[text] = True


def forget_old_incremental_texts(text, succeeded):
    """After parsing text (a whole file) in incremental mode, forget the texts parsed before it that can't be reused
    any more, or that have been parsed less recently than the incremental_texts_limit texts parsed most recently.

    Incremental parsing compares each new text with every text it knows (every whole file parsed since the cache was
    last reset), keeping a list of their common prefixes and suffixes for each one and going through it for every parse
    that it doesn't find cached for the new text itself, and it keeps the cache items for each one, so without this,
    each compile in a long language server session would take longer than the one before it, and use more memory
    (until the cache got so large that half of it was thrown away). An earlier version of the same file (one that has
    at least half of it in common with text, at its start and end) can't be reused once text is parsed and has the
    useful cache items of the earlier version for what they have in common (see forget_incremental_texts), since later
    versions will have more in common with text, except that, if parsing text failed, the last version that parsing
    succeeded for is kept, since parsing text stopped where it failed, so that only the earlier version has cache items
    for what comes after that."""
    if not in_incremental_mode():
        return
    all_prefixes_and_suffixes = ParserElement._instring_prefixes_and_suffixes
    # (resetting the cache resets what incremental parsing knows)
    for known_text in tuple(incremental_texts):
        if known_text not in all_prefixes_and_suffixes:
            del incremental_texts[known_text]
    if text not in all_prefixes_and_suffixes:
        return
    incremental_texts.pop(text, None)
    incremental_texts[text] = succeeded

    forget = {}
    for other, prefix_len, suffix_len in all_prefixes_and_suffixes[text]:
        if (
            other is not text
            and other in incremental_texts
            and prefix_len + suffix_len >= max(len(other), len(text)) // 2
            and (succeeded or not incremental_texts[other])
        ):
            forget[other] = None if INCREMENTAL_CACHES_REUSED_FAILURES else (prefix_len, suffix_len)
    num_to_forget = len(incremental_texts) - len(forget) - incremental_texts_limit
    if num_to_forget > 0:
        for other in incremental_texts:
            if other is not text and other not in forget:
                forget[other] = None
                num_to_forget -= 1
                if not num_to_forget:
                    break
    if forget:
        forget_incremental_texts(forget, text)


def forget_incremental_texts(forget, text):
    """Make incremental parsing forget the texts in forget (a dict from each one to its common prefix and suffix lengths
    with text, if the cache items for what it has in common with text should be kept for text, or else None), and their
    cache items.

    Before cPyparsing 2.4.7.2.5.1, which caches each failure that parsing text reuses from another text for text too
    (see INCREMENTAL_CACHES_REUSED_FAILURES), the cache items for another text that parsing text could reuse are moved
    to text (where they're useful, as in get_cache_items_reused_from), since parsing a later text would otherwise parse
    again everything after an edit that has since been parsed without one (e.g. after edits in two places, each one
    followed by a parse)."""
    cache = get_pyparsing_cache()
    text_len = len(text)
    # for each text to forget, what get_cache_items_reused_from compares the location of each of its items to, and how
    #  far each of its items in the common suffix moves (the same as there, but inlined here, since this is done for each
    #  item after each parse)
    bounds = {}
    for other, prefix_and_suffix_lens in forget.items():
        if prefix_and_suffix_lens is None:
            bounds[other] = None
        else:
            prefix_len, suffix_len = prefix_and_suffix_lens
            bounds[other] = (prefix_len - 1, len(other) - suffix_len, text_len - len(other))
    # (the items of the texts to forget are found without running any Python code for each item in the cache, and
    #  moved one at a time, letting go of each one before moving the next, so that there's never a second copy of them;
    #  the rest is bound locally, since it's done for each of those items)
    lookup_elem, lookup_orig, lookup_loc = _lookup_elem, _lookup_orig, _lookup_loc
    value_exc_loc_or_ret, value_furthest_loc, value_useful = _value_exc_loc_or_ret, _value_furthest_loc, _value_useful
    forget_lookups = list(itertools.compress(cache, map(bounds.__contains__, map(itemgetter(lookup_orig), cache))))
    pop_lookup, pop_value = forget_lookups.pop, cache.pop
    while forget_lookups:
        lookup = pop_lookup()
        value = pop_value(lookup)
        other_bounds = bounds[lookup[lookup_orig]]
        if other_bounds is None:
            continue
        usefulness = value[value_useful][0]
        if not usefulness or usefulness >= 2:
            continue
        prefix_bound, suffix_bound, shift = other_bounds
        loc = lookup[lookup_loc]
        # (any item that text has where one is moved to is the same, since parsing text would have reused the one moved
        #  there instead of parsing it again)
        if loc < prefix_bound and value[value_furthest_loc] < prefix_bound:
            cache[lookup[:lookup_orig] + (text,) + lookup[lookup_orig + 1:]] = value
        elif loc > suffix_bound:
            exc_loc_or_ret = value[value_exc_loc_or_ret]
            if exc_loc_or_ret is not True:
                # (a fatal failure's exception loc is cached as ~loc)
                exc_loc_or_ret = exc_loc_or_ret + shift if exc_loc_or_ret >= 0 else ~(~exc_loc_or_ret + shift)
            cache[(lookup[lookup_elem], text, loc + shift) + lookup[lookup_loc + 1:]] = (
                (exc_loc_or_ret, value[value_furthest_loc] + shift) + value[value_furthest_loc + 1:]
            )

    all_prefixes_and_suffixes = ParserElement._instring_prefixes_and_suffixes
    furthest_locs = ParserElement._furthest_locs
    highest_locs = getattr(ParserElement, "_incremental_highest_locs", {})
    for other in forget:
        all_prefixes_and_suffixes.pop(other, None)
        furthest_locs.pop(other, None)
        highest_locs.pop(other, None)
        incremental_texts.pop(other, None)
    for known_text, prefixes_and_suffixes in all_prefixes_and_suffixes.items():
        if any(other in forget for other, _, _ in prefixes_and_suffixes):
            all_prefixes_and_suffixes[known_text] = [
                (other, prefix_len, suffix_len)
                for other, prefix_len, suffix_len in prefixes_and_suffixes
                if other not in forget
            ]


def get_cache_items_reused_from(other, original, include_stale=False):
    """Get the cache items from parsing other (which must have been loaded from a cache file, so that they start out
    stale) that parsing original reused, moved to where they are in original.

    Incremental parsing reuses the items for other where it's in a common prefix or suffix of original and other, but
    only ever caches anything for original when it doesn't (before cPyparsing 2.4.7.2.5.1, which caches the failures it
    reuses for original too, but not the ones that parsing original didn't reuse, such as the stale ones), so without
    these, a cache saved after parsing an edited file would only cover what was parsed again after the edit. Stale
    items (ones parsing original didn't use) that it could have used are included too if include_stale (see
    Compiler.pickle_cache)."""
    if other == original:  # then get_cache_items_for already gets them
        return
    for got_other, prefix_len, suffix_len in ParserElement._instring_prefixes_and_suffixes.get(original, ()):
        if got_other is other:
            break
    else:
        return
    other_len = len(other)
    shift = len(original) - other_len
    for lookup, value in get_pyparsing_cache().items():
        if lookup[_lookup_orig] is not other:
            continue
        (usefulness,) = value[_value_useful]
        if not usefulness or usefulness >= 2 and not include_stale:
            continue
        loc = lookup[_lookup_loc]
        furthest_loc = value[_value_furthest_loc]
        # these are the same conditions under which cPyparsing reuses an item for another string
        #  (where a prefix hit takes precedence over a suffix hit, though both might apply)
        if loc < prefix_len - 1 and furthest_loc < prefix_len - 1:
            yield lookup[:_lookup_orig] + (original,) + lookup[_lookup_orig + 1:], value
        elif loc > other_len - suffix_len:
            exc_loc_or_ret = value[_value_exc_loc_or_ret]
            if exc_loc_or_ret is not True:
                # (a fatal failure's exception loc is cached as ~loc)
                exc_loc_or_ret = exc_loc_or_ret + shift if exc_loc_or_ret >= 0 else ~(~exc_loc_or_ret + shift)
            yield (
                (lookup[_lookup_elem], original, loc + shift) + lookup[_lookup_loc + 1:],
                (exc_loc_or_ret, furthest_loc + shift) + value[_value_furthest_loc + 1:],
            )


def unique_cache_items(*all_cache_items):
    """Chain the given iterables of cache items, leaving out the items whose lookups an earlier item had."""
    seen_lookups = set()
    for cache_items in all_cache_items:
        for lookup, value in cache_items:
            if lookup not in seen_lookups:
                seen_lookups.add(lookup)
                yield lookup, value


def get_highest_parse_loc(original, include_stale=False):
    """Get the highest observed parse location.
    Note that there's no point in filtering for successes/failures, since we always see both at the same locations.

    Stale entries (ones loaded from a cache file that this parse hasn't used) are skipped unless include_stale, which
    is for after parsing has failed: when reparsing a file with a parse error, the cache items reused at the start of
    the error's statement stand in for parsing the rest of it, so the stale entries from parsing the same original
    before are the only ones that show how far parsing got (whereas, during parsing, they'd show how far parsing
    eventually gets, rather than how far it's gotten). That's only an approximation, though (reusing the results of
    parsing other texts leaves no entries at all), so in incremental mode, where cPyparsing records how far each parse
    got, this uses that instead, whatever include_stale is."""
    # in incremental mode, reusing a cached result skips caching all the parses that made it, and reusing a result
    #  from parsing another text skips caching anything for this one, so if cPyparsing records how far parsing original
    #  got, counting those parses, that's what the cache would show without incremental mode
    if ParserElement._incrementalEnabled and get_incremental_highest_loc is not None:
        highest_loc = get_incremental_highest_loc(original)
        if highest_loc is not None:
            return highest_loc
    # this is called for every error and warning, so it avoids get_cache_items_for's per-item overhead,
    #  and checks the location before doing a potentially expensive comparison of the original string
    highest_loc = 0
    skip_stale = ParserElement._incrementalEnabled and not include_stale
    for lookup, value in get_pyparsing_cache().items():
        loc = lookup[_lookup_loc]
        if loc <= highest_loc:
            continue
        if skip_stale and value[_value_useful][0] >= 2:
            continue
        if lookup[_lookup_orig] == original:
            highest_loc = loc
    return highest_loc


def mark_cache_stale_for(original, mark_stale=True):
    """In incremental mode, before parsing original again, treat the cache items from parsing it before the way a cache
    file's are treated when they're loaded (see Compiler.pickle_cache and Compiler.unpickle_cache).

    Marking the items stale takes a while for a large cache, and only matters for saving the cache afterwards (how far
    parsing got, which it was also for, is recorded for each parse by the versions of cPyparsing that Coconut
    requires; see get_highest_parse_loc), so without mark_stale, this only removes the items that loading them from a
    cache file would leave out."""
    if not in_incremental_mode() or original not in ParserElement._furthest_locs:
        return
    cache = get_pyparsing_cache()
    max_loc = len(original) - 1
    new_items = []
    del_keys = []
    for lookup, value in cache.items():
        if lookup[_lookup_orig] == original:
            usefulness = value[_value_useful][0]
            if usefulness >= 2:
                continue
            loc = lookup[_lookup_loc]
            if usefulness and 0 < loc < max_loc:
                if mark_stale:
                    new_items.append((lookup, value[:-1] + ([usefulness + 1],)))
            else:
                del_keys.append(lookup)
    for lookup in del_keys:
        del cache[lookup]
    add_packrat_cache_items(new_items)


# for each text parsed in incremental mode, the (loc, start of the whitespace before loc) of each place where parsing it
#  did something that reusing the cached failures of the parses over that place would skip (see dont_reuse_failures_over)
failures_not_to_reuse = {}


def dont_reuse_failures_over(original, loc):
    """Make the failures cached for the parses of original that were parsing over loc (when this is called) not be
    reused by later parses (once remove_failures_not_to_reuse removes them), since that would skip what was done at loc.

    Coconut handles each statement as soon as it's parsed, and some things (e.g. type parameters) as soon as they're
    parsed, even inside a parse that goes on to fail (e.g. each statement in a block that turns out to have a syntax error
    in it further down shows its warnings before that error does), which plain parsing (like incremental parsing within
    a single parse) only ever skips for what it's already done in the same parse. But reusing a cached failure from an
    earlier parse skips the whole parse that failed, so that what was done along the way (e.g. showing those warnings)
    would only be done the first time a text with that failure in it is parsed. So everything that does something there
    that doesn't just go into what parsing returns calls this."""
    dont_reuse_failures_over.count += 1
    if in_incremental_mode():
        # (a parse that's parsing over loc has started a parse at loc or at the whitespace before it; see
        #  remove_failures_not_to_reuse)
        ws_start = loc
        while ws_start > 0 and original[ws_start - 1] in default_whitespace_chars:
            ws_start -= 1
        failures_not_to_reuse.setdefault(original, []).append((loc, ws_start))


# how many times dont_reuse_failures_over has been called, for checking whether anything has called it
dont_reuse_failures_over.count = 0


def remove_failures_not_to_reuse():
    """Remove the cached failures that dont_reuse_failures_over said not to reuse, which must be done once the parse that
    it was called during is done (but before the cache is saved), since the failures are only cached once they fail."""
    if not failures_not_to_reuse:
        return
    places_by_original = {}
    for original, places in failures_not_to_reuse.items():
        places = sorted(set(places))
        places_by_original[original] = ([loc for loc, _ in places], [ws_start for _, ws_start in places])
    failures_not_to_reuse.clear()
    if not in_incremental_mode():
        return
    cache = get_pyparsing_cache()
    del_keys = []
    for lookup, value in cache.items():
        locs_and_ws_starts = places_by_original.get(lookup[_lookup_orig])
        if locs_and_ws_starts is None:
            continue
        exc_loc = value[_value_exc_loc_or_ret]
        # (a success is parsed again whenever it's reused)
        if exc_loc is True or isinstance(exc_loc, tuple):
            continue
        # a parse was parsing over loc if it started at or before loc, and it or a parse it did (or a parse that made a
        #  result that it reused) started at or after the whitespace before loc, since it's parsed what was at loc (or a
        #  parse it did has) by the time it does anything there (which would be the first place at or after where it
        #  started that isn't whitespace, if it did it before parsing anything else)
        start_loc = lookup[_lookup_loc]
        locs, ws_starts = locs_and_ws_starts
        i = bisect_left(locs, start_loc)
        # (the whitespace before each place starts no earlier than the whitespace before the places before it, so only
        #  the first place at or after where the parse started needs checking)
        if i < len(locs) and ws_starts[i] <= start_loc + value[_value_highest_loc_offset]:
            del_keys.append(lookup)
    for lookup in del_keys:
        del cache[lookup]


def enable_incremental_parsing(reason="explicit enable_incremental_parsing call"):
    """Enable incremental parsing mode where prefix/suffix parses are reused."""
    # (without the computation graph, parse results hold indices into their compile's references, so a later
    #  compile can't reuse them)
    if not SUPPORTS_INCREMENTAL or not USE_COMPUTATION_GRAPH:
        return False
    if in_incremental_mode():  # incremental mode is already enabled
        return True
    ParserElement._incrementalEnabled = False
    try:
        ParserElement.enableIncremental(
            incremental_mode_cache_size,
            still_reset_cache=False,
            cache_successes=incremental_mode_cache_successes,
            hybrid_mode=incremental_mode_cache_successes and incremental_use_hybrid,
        )
    except ImportError as err:
        raise CoconutException(str(err))
    logger.log("Incremental parsing mode enabled due to {reason}.".format(reason=reason))
    return True


def disable_incremental_parsing():
    """Properly disable incremental parsing mode."""
    if in_incremental_mode():
        ParserElement._incrementalEnabled = False
        ParserElement._incrementalWithResets = False
        force_reset_packrat_cache()


def parse_elem_to_identifier(elem, validation_dict=None):
    """Get the identifier for the given parse element."""
    identifier = elem.parse_element_index
    internal_assert(lambda: elem == all_parse_elements[identifier](), "failed to look up parse element by identifier", lambda: (elem, all_parse_elements[identifier]()))
    if validation_dict is not None:
        validation_dict[identifier] = elem.__class__.__name__
    return identifier


identifier_regex = lazy_regex(r"^[^\W\d]\w*$", re.U)


def iter_identifiers(tokens):
    """Iterate over all the identifier strings in the given (possibly nested) tokens."""
    if isinstance(tokens, str):
        if identifier_regex.match(tokens):
            yield tokens
    else:
        for tok in tokens:
            for ident in iter_identifiers(tok):
                yield ident


def validate_parse_elem_identifiers(validation_dict):
    """Check that all the identifiers in the given validation_dict refer to the same kinds of parse elements.

    Release builds don't save validation info (validation_dict is None), since a
    cache is only used by the Coconut version that wrote it, which has the same grammar."""
    if validation_dict is None:
        return True
    for identifier, elem_name in validation_dict.items():
        if identifier < len(all_parse_elements):
            maybe_elem = all_parse_elements[identifier]()
            if maybe_elem is not None and maybe_elem.__class__.__name__ != elem_name:
                return False
    return True


def identifier_to_parse_elem(identifier, validation_dict=None):
    """Get the parse element for the given identifier."""
    if identifier < len(all_parse_elements):
        maybe_elem = all_parse_elements[identifier]()
        if maybe_elem is not None:
            if validation_dict is not None:
                internal_assert(maybe_elem.__class__.__name__ == validation_dict[identifier], "parse element pickle-unpickle inconsistency", (maybe_elem, validation_dict[identifier]))
            return maybe_elem
    return None


# -----------------------------------------------------------------------------------------------------------------------
# PARSE ELEMENTS:
# -----------------------------------------------------------------------------------------------------------------------

class MatchAny(MatchFirst):
    """Version of MatchFirst that always uses adaptive parsing."""
    all_match_anys = []

    def __init__(self, *args, **kwargs):
        super(MatchAny, self).__init__(*args, **kwargs)
        self.all_match_anys.append(weakref.ref(self))

    def __or__(self, other):
        if isinstance(other, MatchAny):
            self = maybe_copy_elem(self, "any_or")
            return self.append(other)
        else:
            return MatchFirst([self, other])

    @override
    def copy(self):
        self = super(MatchAny, self).copy()
        self.all_match_anys.append(weakref.ref(self))
        return self

    if not use_fast_pyparsing_reprs:
        def __str__(self):
            return self.__class__.__name__ + ":" + super(MatchAny, self).__str__()


if SUPPORTS_ADAPTIVE:
    MatchAny.setAdaptiveMode(True)


def any_of(*exprs, **kwargs):
    """Build a MatchAny of the given MatchFirst."""
    use_adaptive = kwargs.pop("use_adaptive", use_adaptive_any_of) and SUPPORTS_ADAPTIVE
    reverse = reverse_any_of
    if DEVELOP:
        reverse = kwargs.pop("reverse", reverse)
    internal_assert(not kwargs, "excess keyword arguments passed to any_of", kwargs)

    AnyOf = MatchAny if use_adaptive else MatchFirst

    flat_exprs = []
    for e in exprs:
        if (
            # don't merge MatchFirsts when we're reversing
            not (reverse and not use_adaptive)
            and e.__class__ == AnyOf
            and not hasaction(e)
        ):
            flat_exprs.extend(e.exprs)
        else:
            flat_exprs.append(e)

    if reverse:
        flat_exprs = reversed([trace(e) for e in exprs])

    return AnyOf(flat_exprs)


class Wrap(ParseElementEnhance):
    """PyParsing token that wraps the given item in the given context manager."""
    global_instance_counter = 0
    nesting_depths = defaultdict(int)
    # tells cPyparsing that it doesn't have to try this where the wrapped item can't start with the character there (since
    #  nothing that a wrapper does matters if all that happens inside of it is that)
    failsLikeExpr = True

    def __init__(self, item, wrapper, greedy=False, include_in_packrat_context=True, packrat_nesting_group=None):
        super(Wrap, self).__init__(item)
        self.wrapper = wrapper
        self.greedy = greedy
        self.include_in_packrat_context = SUPPORTS_PACKRAT_CONTEXT and include_in_packrat_context
        self.packrat_nesting_group = packrat_nesting_group
        self.identifier = Wrap.global_instance_counter
        Wrap.global_instance_counter += 1

    @property
    def wrapped_name(self):
        return get_name(self.expr) + " (Wrapped)"

    def parse_wrapped(self, original, loc, args, kwargs):
        """Parse the wrapped item inside of the right packrat_context.

        The packrat_context is required to allow the packrat cache to distinguish between wrapped
        and unwrapped parses. Only supported natively on cPyparsing.

        If the wrapper is in a packrat_nesting_group, parses are also distinguished
        by how many of the wrappers in that group they're inside of and which ones
        (in order), which is needed when what a wrapped parse produces depends on
        all the wrappers around it, not just on whether there are any (e.g. a
        statement lambda in a comprehension that's in another comprehension, which
        would otherwise reuse what it was parsed as when only the inner comprehension
        had been found). And since the parses inside a wrapper in a packrat_nesting_group
        record what they find in the wrapper's context (e.g. the variables of a
        comprehension, for the statement lambdas in it), when successes are cached
        (which incremental mode doesn't do), they're also distinguished by where the
        wrapper started, so that a wrapper never reuses what a parse inside another
        wrapper (that started somewhere else) found, which would leave it out of the
        wrapper's own context.

        (This isn't a context manager, since it runs for every wrapped parse, and a
        generator-based context manager's overhead is a noticeable part of compile times.)"""
        if not self.include_in_packrat_context:
            return self.parse_wrapped_item(original, loc, *args, **kwargs)
        nesting_group = self.packrat_nesting_group
        if nesting_group is None:
            identifier = self.identifier
        else:
            Wrap.nesting_depths[nesting_group] += 1
            if ParserElement._incrementalEnabled:
                identifier = (self.identifier, Wrap.nesting_depths[nesting_group])
            else:
                identifier = (self.identifier, Wrap.nesting_depths[nesting_group], loc)
        old_packrat_context = ParserElement.packrat_context
        new_packrat_context = old_packrat_context | frozenset((identifier,))
        set_packrat_context(new_packrat_context)
        try:
            return self.parse_wrapped_item(original, loc, *args, **kwargs)
        finally:
            if ParserElement.packrat_context != new_packrat_context:
                internal_assert(False, "invalid popped Wrap identifier", self.identifier)
            set_packrat_context(old_packrat_context)
            if nesting_group is not None:
                Wrap.nesting_depths[nesting_group] -= 1

    def parse_wrapped_item(self, original, loc, doActions=True):
        """Parse the wrapped item (evaluating it right away if greedy)."""
        parse_loc, tokens = ParseElementEnhance.parseImpl(self, original, loc, doActions)
        # (when only looking ahead, no actions have run, so there's nothing to evaluate; and trying to anyway would never
        #  finish for an empty result with a name whose action would have replaced it, since pyparsing puts it in itself)
        if self.greedy and doActions:
            if logger.tracing and not final_evaluate_tokens.enabled:
                logger.log_tag("cached_parse invalidated by", self)
            tokens = ParseResults(evaluate_tokens(tokens))
        return parse_loc, tokens

    @override
    def parseImpl(self, original, loc, *args, **kwargs):
        """Wrapper around ParseElementEnhance.parseImpl."""
        if logger.tracing:  # avoid the overhead of the call if not tracing
            logger.log_trace(self.wrapped_name, original, loc)
        # (the same as logger.indent_tracing(), without a context manager's overhead)
        logger.trace_ind += 1
        try:
            reparse = False
            parse_loc = None
            while parse_loc is None:  # lets wrapper catch errors to trigger a reparse
                with (self.wrapper(original, loc, self, reparse=True) if reparse else self.wrapper(original, loc, self)):
                    parse_loc, tokens = self.parse_wrapped(original, loc, args, kwargs)
                if reparse and parse_loc is None:
                    raise CoconutInternalException("illegal double reparse in", self)
                reparse = True
        finally:
            logger.trace_ind -= 1
        if logger.tracing:  # avoid the overhead of the call if not tracing
            logger.log_trace(self.wrapped_name, original, loc, tokens)
        return parse_loc, tokens

    def __str__(self):
        return self.wrapped_name

    def __repr__(self):
        return self.wrapped_name


def manage(item, manager, include_in_packrat_context, greedy=True, packrat_nesting_group=None):
    """Attach a manager to the given parse item.

    include_in_packrat_context should be True if the manager changes whether a parse can succeed and False otherwise.
    packrat_nesting_group should be given if what a parse inside produces depends on all the managers in that group
    that it's inside of (see Wrap.parse_wrapped).
    """
    return Wrap(item, manager, include_in_packrat_context=include_in_packrat_context, greedy=greedy, packrat_nesting_group=packrat_nesting_group)


def handle_and_manage(item, handler, manager, **kwargs):
    """Attach a handler and a manager to the given parse item."""
    return manage(attach(item, handler), manager, **kwargs)


def manage_evaluation(item, manager):
    """Attach a manager to the given parse item that is entered whenever the item's tokens are evaluated.

    Unlike manage, this doesn't evaluate the item's tokens as soon as the item is parsed, so the handlers
    inside of the item still run in the same order relative to the handlers outside of it as without the manager."""
    if USE_COMPUTATION_GRAPH:
        return add_action(item, partial(ManagedNode, manager))
    # without the computation graph, tokens are evaluated as they're parsed
    else:
        return Wrap(item, manager, include_in_packrat_context=False)


# the sets of alternatives that are currently being evaluated, innermost last, each as
#  [loc of the set, loc of the alternative in the set that is currently being evaluated (or None)]
alternatives_stack = []


@contextmanager
def alternatives_manage(original, loc, item):
    """Manage a set of alternatives (see alternatives)."""
    alternatives_stack.append([loc, None])
    try:
        yield
    finally:
        alternatives_stack.pop()


@contextmanager
def alternative_manage(original, loc, item):
    """Manage one alternative in the innermost set of alternatives (see alternative)."""
    if alternatives_stack:
        alternatives_set = alternatives_stack[-1]
        outer_alternative, alternatives_set[1] = alternatives_set[1], loc
        try:
            yield
        finally:
            alternatives_set[1] = outer_alternative
    else:
        yield


def alternatives(item):
    """Mark the given item as a set of alternatives, each marked with alternative, only one of which ends
    up being used (e.g. the patterns of the cases in a match block, or the patterns in an or pattern), such
    that a name bound in one alternative isn't a rebinding of the same name bound in another (see
    current_alternatives and are_alternatives)."""
    return manage_evaluation(item, alternatives_manage)


def alternative(item):
    """Mark the given item as one alternative in the set of alternatives that it is inside of (see alternatives)."""
    return manage_evaluation(item, alternative_manage)


def current_alternatives():
    """Get which alternative of which sets of alternatives is currently being evaluated,
    outermost first, as a tuple of (loc of the set, loc of the alternative)."""
    return tuple(
        (set_loc, alternative_loc)
        for set_loc, alternative_loc in alternatives_stack
        if alternative_loc is not None
    )


def are_alternatives(first_alternatives, second_alternatives):
    """Determine whether two places, each given by its current_alternatives(), are in different alternatives
    of the same set of alternatives, such that only one of the two can end up being used."""
    for (first_set, first_alternative), (second_set, second_alternative) in zip(first_alternatives, second_alternatives):
        if first_set != second_set:
            return False
        if first_alternative != second_alternative:
            return True
    return False


# the whole patterns that are currently being evaluated, innermost last, each as the loc where it starts
patterns_stack = []


@contextmanager
def whole_pattern_manage(original, loc, item):
    """Manage a whole pattern (see whole_pattern)."""
    patterns_stack.append(loc)
    try:
        yield
    finally:
        patterns_stack.pop()


def whole_pattern(item):
    """Mark the given item as a whole pattern, all of whose names get matched together (e.g. the pattern of a case,
    or the parameters of a pattern-matching function), such that a name repeated in it, as in 'Rect(w, w)', checks
    that each occurrence matches the same value rather than binding the name again (see current_pattern_start)."""
    return manage_evaluation(item, whole_pattern_manage)


def current_pattern_start():
    """Get the loc where the innermost whole pattern that is currently being evaluated starts (or None)."""
    return patterns_stack[-1] if patterns_stack else None


class NoopContext(object):
    """A context manager that does nothing (and, unlike noop_ctx(), can be reused)."""
    __slots__ = ()

    def __enter__(self):
        pass

    def __exit__(self, exc_type, exc_value, traceback):
        pass


noop_context = NoopContext()


# the identifiers in the packrat context of the items of disable_inside, disable_outside, and disable_unbracketed_inside
disabling_identifiers = set()


class DisableInsideItemManager(object):
    """The manager of the items of disable_inside, which counts how many of them parsing is inside of.

    (These managers are classes, rather than generator-based context managers, since they're
    used for some very commonly parsed items, like implicit function calls.)"""
    __slots__ = ("level",)
    # every manager, for outside_disabled_items
    all_managers = []

    def __init__(self):
        self.level = 0  # number of wrapped items deep we are
        self.all_managers.append(self)

    def __call__(self, original, loc, wrap):
        return self

    def __enter__(self):
        self.level += 1

    def __exit__(self, exc_type, exc_value, traceback):
        self.level -= 1


class DisableInsideElemManager(object):
    """The manager of the elems of disable_inside, which stops them from matching inside of its items
    (or, if invert, outside of them)."""
    __slots__ = ("item_manager", "invert")

    def __init__(self, item_manager, invert):
        self.item_manager = item_manager
        self.invert = invert

    def __call__(self, original, loc, wrap):
        if (self.item_manager.level > 0) is self.invert:
            return noop_context
        raise ParseException(original, loc, wrap.errmsg, wrap)


def disable_inside(item, *elems, **kwargs):
    """Prevent elems from matching inside of item (or inside of any of the items, if item is a tuple).

    Returns (item(s) with elems disabled, *new versions of elems).
    """
    _invert = kwargs.pop("_invert", False)
    internal_assert(not kwargs, "excess keyword arguments passed to disable_inside", kwargs)

    manage_item = DisableInsideItemManager()
    for each_item in (item if isinstance(item, tuple) else (item,)):
        wrapped_item = Wrap(each_item, manage_item, include_in_packrat_context=True)
        disabling_identifiers.add(wrapped_item.identifier)
        yield wrapped_item

    # (the elems don't need to be in the packrat context, since whether they can match only depends on whether parsing is
    #  inside one of the items, which the items being in it already tells apart, and their managers don't change how
    #  anything inside of them parses; leaving them out lets parses inside of them reuse the same parses elsewhere)
    manage_elem = DisableInsideElemManager(manage_item, _invert)
    for elem in elems:
        yield Wrap(elem, manage_elem, include_in_packrat_context=False)


def lines_with_depths(text):
    """Yield (where it starts, where it ends, its indentation depth, its code without its indentation) for each line of the given
    preprocessed code, using the indentation markers, which don't appear inside of brackets, for its depth."""
    depth = 0
    line_start = 0
    while line_start <= len(text):
        line_end = text.find("\n", line_start)
        if line_end == -1:
            line_end = len(text)
        line = text[line_start:line_end]
        content = line.lstrip(" \t" + openindent + closeindent)
        indent = line[:len(line) - len(content)]
        yield line_start, line_end, depth + indent.count(openindent) - indent.count(closeindent), content
        depth += line.count(openindent) - line.count(closeindent)
        line_start = line_end + 1


class IndentedLines(object):
    """The lines of some preprocessed code and which blocks they're in, which are worked out for all of them at once, since going
    through the lines around each place that something about them is needed for would take time quadratic in how many there are."""
    __slots__ = ("starts", "last_end", "depths", "contents", "headers", "ends")
    by_text = {}

    def __init__(self, text):
        self.starts = []
        self.last_end = len(text)
        self.depths = []
        self.contents = []  # the code of each line, without its indentation
        # for each line, the last statement before it that's indented less, which is the header of the block that it's in (or None)
        self.headers = []
        # for each statement, the next one that isn't indented more, before which any block that it's the header of ends (or None)
        self.ends = []
        open_stmts = []  # the statements that don't have an end yet, each of which is indented more than the one before it
        for ln, (start, _, depth, content) in enumerate(lines_with_depths(text)):
            self.starts.append(start)
            self.depths.append(depth)
            self.contents.append(content)
            self.ends.append(None)
            if content and not content.startswith("#"):
                while open_stmts and self.depths[open_stmts[-1]] >= depth:
                    self.ends[open_stmts.pop()] = ln
                self.headers.append(open_stmts[-1] if open_stmts else None)
                open_stmts.append(ln)
            else:
                self.headers.append(next((stmt_ln for stmt_ln in reversed(open_stmts) if self.depths[stmt_ln] < depth), None))

    @classmethod
    def of(cls, text):
        """Get the IndentedLines for the given text."""
        self = cls.by_text.get(text)
        if self is None:
            self = cls.by_text[text] = cls(text)
        return self

    def line_at(self, loc):
        """Get the index of the line that the given location is in (or None if there isn't one)."""
        return bisect_right(self.starts, loc) - 1 if 0 <= loc <= self.last_end else None


class BracketRegions(object):
    """The regions that brackets split some preprocessed code (in which every bracket is a real one, since strings and
    comments are placeholders) into, which are only worked out as far as they're needed.

    Each region is what's directly inside of a pair of brackets, other than region 0, which is what isn't in any."""
    __slots__ = ("text", "matches", "scanned_to", "bracket_locs", "regions", "outer_regions", "depths", "ended", "elem_locs", "last_elem_locs")
    # what disable_unbracketed_inside can stop from matching (without this, see DisableUnbracketedInside)
    elem_strs = ("`", "::", "=>", "\u21d2")
    scan_regex = re.compile(r"[(\[{]|[)\]}]|" + r"|".join(re.escape(elem_str) for elem_str in elem_strs))
    by_text = {}

    def __init__(self, text):
        self.text = text
        self.matches = self.scan_regex.finditer(text)
        self.scanned_to = 0
        self.bracket_locs = []  # where each bracket found so far is
        self.regions = [0]  # the region before the first bracket, and then the one after each of them
        # for each region:
        self.outer_regions = [None]  # the one that it's directly inside of
        self.depths = [0]  # how many brackets it's inside of
        self.ended = [False]  # whether its closing bracket has been found
        self.elem_locs = [{}]  # {elem_str: where it was last found directly in the region}
        # {elem_str: where it last is in the text (or -1)}
        self.last_elem_locs = {}

    @classmethod
    def of(cls, text):
        """Get the BracketRegions for the given text."""
        self = cls.by_text.get(text)
        if self is None:
            self = cls.by_text[text] = cls(text)
        return self

    def scan_next(self):
        """Look for the next thing that matters in the text (returning whether there was one)."""
        match = next(self.matches, None)
        if match is None:
            self.scanned_to = len(self.text) + 1
            return False
        loc = match.start()
        found = match.group()
        region = self.regions[-1]
        if found in self.elem_strs:
            self.elem_locs[region][found] = loc
        else:
            if found in "([{":
                self.outer_regions.append(region)
                self.depths.append(self.depths[region] + 1)
                self.ended.append(False)
                self.elem_locs.append({})
                region = len(self.depths) - 1
            elif region != 0:
                self.ended[region] = True
                region = self.outer_regions[region]
            self.bracket_locs.append(loc)
            self.regions.append(region)
        self.scanned_to = loc + 1
        return True

    def region_at(self, loc):
        """Get the region that loc is in."""
        while self.scanned_to < loc:
            self.scan_next()
        return self.regions[bisect_left(self.bracket_locs, loc)]

    def depth_at(self, loc):
        """Get how many brackets loc is inside of."""
        return self.depths[self.region_at(loc)]

    def might_find(self, elem_str, loc):
        """Whether the elem_str is anywhere from loc on in the same region as it (or loc isn't in any brackets)."""
        last_loc = self.last_elem_locs.get(elem_str)
        if last_loc is None:
            last_loc = self.last_elem_locs[elem_str] = self.text.rfind(elem_str)
        if last_loc < loc:
            return False
        region = self.region_at(loc)
        if region == 0:
            return True
        while not self.ended[region] and self.scan_next():
            pass
        return self.elem_locs[region].get(elem_str, -1) >= loc


class DisableUnbracketedInsideManager(object):
    """The manager of the elem of disable_unbracketed_inside, which stops it from matching inside of its items, except in
    any brackets inside of them."""
    __slots__ = ("depth",)
    # every manager, for outside_disabled_items
    all_managers = []

    def __init__(self):
        self.depth = None  # how many brackets the innermost of the items that parsing is inside of is inside of
        self.all_managers.append(self)

    def __call__(self, original, loc, wrap):
        # (if an item further out is inside of just as many brackets as loc is, then so is the innermost)
        if self.depth is not None and BracketRegions.of(original).depth_at(loc) == self.depth:
            raise ParseException(original, loc, wrap.errmsg, wrap)
        return noop_context


class DisableUnbracketedInside(ParseElementEnhance):
    """PyParsing token for an item of disable_unbracketed_inside.

    If elem_strs (from BracketRegions.elem_strs), which have to be everything that the elem matches, are given, the elem is only
    disabled where it is somewhere that disabling it matters. Everywhere else, which is almost everywhere, the item gets parsed just as
    it does outside of this, so that where it's tried both ways (as the contents of all parentheses are, since they could
    be the left operand of an operator section), it's only parsed once.

    Whether the elem can match somewhere depends on how many brackets that is inside of (which is always the same for the
    same place in the same code) and how many the item is inside of, so the latter goes in the packrat context."""
    failsLikeExpr = True

    def __init__(self, item, manager, elem_strs=()):
        super(DisableUnbracketedInside, self).__init__(item)
        internal_assert(set(elem_strs) <= set(BracketRegions.elem_strs), "invalid elem_strs for disable_unbracketed_inside", elem_strs)
        self.manager = manager
        self.elem_strs = elem_strs
        self.identifier = Wrap.global_instance_counter
        Wrap.global_instance_counter += 1
        disabling_identifiers.add(self.identifier)

    @override
    def parseImpl(self, original, loc, *args, **kwargs):
        """Parse the item with the elem disabled if that matters."""
        brackets = BracketRegions.of(original)
        if self.elem_strs and not any(brackets.might_find(elem_str, loc) for elem_str in self.elem_strs):
            return ParseElementEnhance.parseImpl(self, original, loc, *args, **kwargs)
        manager = self.manager
        old_depth = manager.depth
        manager.depth = depth = brackets.depth_at(loc)
        if SUPPORTS_PACKRAT_CONTEXT:
            old_packrat_context = ParserElement.packrat_context
            set_packrat_context(frozenset(
                [identifier for identifier in old_packrat_context if not (isinstance(identifier, tuple) and identifier[0] == self.identifier)]
                + [(self.identifier, depth)]
            ))
        try:
            return ParseElementEnhance.parseImpl(self, original, loc, *args, **kwargs)
        finally:
            manager.depth = old_depth
            if SUPPORTS_PACKRAT_CONTEXT:
                set_packrat_context(old_packrat_context)

    def __str__(self):
        return get_name(self.expr) + " (Unbracketed)"

    def __repr__(self):
        return str(self)


def disable_unbracketed_inside(item, elem, *elem_strs):
    """Prevent elem from matching inside of item, except in any brackets inside of item.

    If given, elem_strs have to be everything that elem matches (see DisableUnbracketedInside).

    Returns (item with elem disabled, new version of elem).
    """
    manager = DisableUnbracketedInsideManager()
    return (
        DisableUnbracketedInside(item, manager, elem_strs),
        Wrap(elem, manager, include_in_packrat_context=False),
    )


@contextmanager
def outside_disabled_items():
    """Parse code that isn't directly part of what's being parsed (such as an expression in an f-string, which can get parsed
    while what the f-string is in still is) as if it weren't in any of the items of disable_inside, disable_outside, or
    disable_unbracketed_inside that what's being parsed is in."""
    old_levels = [(manager, manager.level) for manager in DisableInsideItemManager.all_managers if manager.level]
    old_depths = [(manager, manager.depth) for manager in DisableUnbracketedInsideManager.all_managers if manager.depth is not None]
    if not old_levels and not old_depths:
        yield
        return
    for manager, _ in old_levels:
        manager.level = 0
    for manager, _ in old_depths:
        manager.depth = None
    # (being inside of one of them again has to change the packrat context)
    if SUPPORTS_PACKRAT_CONTEXT:
        old_packrat_context = ParserElement.packrat_context
        set_packrat_context(frozenset(
            identifier for identifier in old_packrat_context
            if (identifier[0] if isinstance(identifier, tuple) else identifier) not in disabling_identifiers
        ))
    try:
        yield
    finally:
        for manager, level in old_levels:
            manager.level = level
        for manager, depth in old_depths:
            manager.depth = depth
        if SUPPORTS_PACKRAT_CONTEXT:
            set_packrat_context(old_packrat_context)


def disable_outside(item, *elems):
    """Prevent elems from matching outside of item (or outside of all of the items, if item is a tuple).

    Returns (item(s) with elems enabled, *new versions of elems).
    """
    for wrapped in disable_inside(item, *elems, _invert=True):
        yield wrapped


@memoize()
def labeled_group(item, label):
    """A labeled pyparsing Group."""
    return Group(item(label))


def fake_labeled_group_handle(label, tokens):
    """Pickleable handler for fake_labeled_group."""
    internal_assert(label in tokens, "failed to label with " + repr(label) + " for tokens", tokens)
    [item], = tokens
    return item


def fake_labeled_group(item, label):
    """Apply a label to an item in a group and then destroy the group.
    Only useful with special labels that stick around."""
    return attach(labeled_group(item, label), partial(fake_labeled_group_handle, label))


def add_labels(tokens):
    """Parse action to gather all the attached labels."""
    item, = tokens
    return (item, tokens._ParseResults__tokdict.keys())


def invalid_syntax_handle(msg, original, loc, tokens, suggestion=None):
    """Pickleable handler for invalid_syntax."""
    raise CoconutDeferredSyntaxError(msg, loc, suggestion=suggestion)


invalid_syntax_handle.trim_arity = False  # fixes pypy issue


def invalid_syntax(item, msg, suggestion=None, **kwargs):
    """Mark a grammar item as an invalid item that raises a syntax err with msg (and, if given, the suggestion
    (old, new) for fixing it)."""
    if isinstance(item, str):
        item = Literal(item)
    elif isinstance(item, tuple):
        item = reduce(lambda a, b: a | b, map(Literal, item))
    return attach(item, partial(invalid_syntax_handle, msg, suggestion=suggestion), ignore_arguments=True, **kwargs)


def skip_to_in_line(item):
    """Skip parsing to the next match of item in the current line."""
    return SkipTo(item, failOn=Literal("\n"))


skip_whitespace = SkipTo(CharsNotIn(default_whitespace_chars)).suppress()


def reuses_successes():
    """Whether what's parsed successfully is reused when the same thing is parsed again in the same place. If it is, what's looked
    ahead at should be parsed with its actions, since that's how it's parsed when it's then actually needed, which makes it another
    parse than one without them (and an action that isn't greedy doesn't do anything until it's known to be needed)."""
    return USE_COMPUTATION_GRAPH and ParserElement._packratEnabled and not ParserElement._incrementalEnabled


class ReusableNotAny(NotAny):
    """NotAny, but for when what's tried is, if it's there, parsed right after this in the same place, so that it only has to
    be parsed once."""

    def parseImpl(self, instring, loc, doActions=True):
        """Check that what this is given isn't at loc."""
        if not doActions or not reuses_successes():
            return super(ReusableNotAny, self).parseImpl(instring, loc, doActions)
        try:
            self.expr._parse(instring, loc, doActions)
        except (ParseException, IndexError):
            return loc, []
        raise ParseException(instring, loc, self.errmsg, self)


class Longest(Or):
    """Or, but without parsing whichever of the alternatives turns out to be the longest again."""

    def parseImpl(self, instring, loc, doActions=True):
        """Find the longest of the alternatives (or the first of those that are)."""
        if not doActions or not reuses_successes():
            return super(Longest, self).parseImpl(instring, loc, doActions)
        best = None
        furthest_err = None
        for elem in self.exprs:
            try:
                parsed = elem._parse(instring, loc, doActions)
            except ParseException as err:
                err.__traceback__ = None  # (which, as in pyparsing's Or, would keep everything that this parsed alive)
                if furthest_err is None or err.loc > furthest_err.loc:
                    furthest_err = err
            except IndexError:
                if furthest_err is None or len(instring) > furthest_err.loc:
                    furthest_err = ParseException(instring, len(instring), elem.errmsg, self)
            else:
                if best is None or parsed[0] > best[0]:
                    best = parsed
        if best is not None:
            return best
        furthest_err.msg = self.errmsg
        raise furthest_err


def longest(*args):
    """Match the longest of the given grammar elements."""
    internal_assert(len(args) >= 2, "longest expects at least two args")
    return Longest([elem + skip_whitespace for elem in args])


@memoize(64)
def compile_regex(regex, options=None):
    """Compiles the given regex to support unicode."""
    if options is None:
        options = re.U
    else:
        options |= re.U
    return re.compile(regex, options)


def lazy_compile_regex(regex, options=None):
    """compile_regex, but compiled the first time it's used (see lazy_regex), for regexes defined at import time."""
    return lazy_regex(regex, re.U if options is None else options | re.U)


def any_name_pattern(*names):
    """Get a regex pattern for any of the given names on their own, rather than as an attribute or a part of a longer name.

    What comes before the name is only looked at after it, since the start of a regex is what decides how fast it is to look for
    (as in '(?<![\\w.])name', which has to be tried at every character, rather than only where there's a 'n')."""
    return "(?:" + "|".join(name + r"(?<![\w.]" + name + ")" for name in names) + r")(?!\w)"


def find_name(name, text, start=0, end=None, or_attr=True):
    """Iterate over where the given name is in text[start:end] on its own, rather than as a part of a longer name (or, unless or_attr,
    as an attribute). This is much faster than compiling a regex that's only for that name."""
    if end is None:
        end = len(text)
    while True:
        start = text.find(name, start, end)
        if start == -1:
            return
        name_end = start + len(name)
        before, after = text[start - 1:start], text[name_end:name_end + 1]
        if not (before == "_" or before.isalnum() or before == "." and not or_attr or after == "_" or after.isalnum()):
            yield start
        start = name_end


def has_name(name, text, or_attr=True):
    """Whether the given name is in text on its own (see find_name)."""
    return any(True for _ in find_name(name, text, or_attr=or_attr))


def replace_name(name, replacement, text, and_spaces=False):
    """Replace the given name everywhere that it's in text on its own (see find_name), and, if and_spaces, a space on each side."""
    out = []
    end = 0
    for start in find_name(name, text):
        out.append(text[end:start - 1 if and_spaces and start > end and text[start - 1] == " " else start])
        out.append(replacement)
        end = start + len(name)
        if and_spaces and text.startswith(" ", end):
            end += 1
    return "".join(out) + text[end:]


class ScannedToken(Empty):
    """Base class for PyParsing tokens whose find_end(instring, loc) method scans the text itself to get (where the token that
    starts at loc ends, or None if there isn't one there, how far in instring that depended on).

    Scanning the text, rather than building the token out of other parse elements, keeps a lookahead from leaving cache
    entries all the way through what it skips over, since how far the cache's entries reach is how errors tell how far
    parsing got (see get_highest_parse_loc)."""

    def __init__(self, name):
        super(ScannedToken, self).__init__()
        self.name = name
        self.errmsg = "Expected " + self.name
        self.mayReturnEmpty = True
        self.mayIndexError = False

    def find_end(self, instring, loc):
        """Get (where the token that starts at loc ends or None, how far in instring that depended on)."""
        raise NotImplementedError("find_end not implemented for " + repr(self))

    def parseImpl(self, instring, loc, *args, **kwargs):
        """Check for the token at loc."""
        end, furthest_loc = self.find_end(instring, loc)
        # incremental parsing only reuses results that never looked past where the text changed,
        #  so it needs to know how far this looked, as the built-in parse elements tell it
        furthest_locs = getattr(ParserElement, "_furthest_locs", None)
        if furthest_locs is not None and in_incremental_mode():
            furthest_locs[instring] = max(furthest_locs[instring], furthest_loc)
        if end is None:
            raise ParseException(instring, loc, self.errmsg, self)
        return end, []


class LastIndentedBlock(ScannedToken):
    """PyParsing token that matches, without consuming anything, where everything from here up to the end of the
    indented block that this is in is a single header (which may go over several lines inside of brackets) followed
    by a single indented block (e.g. where a compound statement is the last statement in the block it's in), and then,
    optionally, a header that starts with a match of last_clause_regex, if given, followed by a single indented block."""
    indent_marker_regex = lazy_regex("[" + openindent + closeindent + "]", re.U)

    def __init__(self, last_clause_regex=None):
        super(LastIndentedBlock, self).__init__("last indented block")
        self.last_clause_regex = None if last_clause_regex is None else lazy_regex(last_clause_regex, re.U)

    def find_block_end(self, instring, loc):
        """Get (where a header at loc and the single indented block after it end, or None if that's not what's there, how far in
        instring that depended on)."""
        level = 0
        for marker in self.indent_marker_regex.finditer(instring, loc):
            if marker.group() == openindent:
                # (the header is a single logical line, after which only blank lines and comments can come before its
                #  block: otherwise, as for 'match = x' and then 'y where:' with its block, the block isn't the header's)
                if level == 0:
                    for line in instring[loc:marker.start()].split("\n")[1:]:
                        if line.strip() and not line.lstrip().startswith("#"):
                            return None, marker.end()
                level += 1
            else:
                level -= 1
                # (the header can't be the end of the block that it's in)
                if level <= 0:
                    return (marker.end() if level == 0 else None), marker.end()
        return None, len(instring) - 1

    def find_end(self, instring, loc):
        """Get (loc if there is such a block starting there else None, how far in instring that depended on)."""
        end, furthest_loc = self.find_block_end(instring, loc)
        if end is not None and self.last_clause_regex is not None and self.last_clause_regex.match(instring, end):
            end, furthest_loc = self.find_block_end(instring, end)
        # (the indented block has to be directly followed by the end of the block that the header is in)
        return (loc if end is not None and instring.startswith(closeindent, end) else None), furthest_loc


class FirstOnLine(ScannedToken):
    """PyParsing token that matches, without consuming anything, where there's nothing but indentation before it on its line."""

    def __init__(self):
        super(FirstOnLine, self).__init__("start of line")

    def find_end(self, instring, loc):
        """Get (loc if there's nothing before it on its line else None, how far in instring that depended on)."""
        return (None if instring[instring.rfind("\n", 0, loc) + 1:loc].strip(" \t\f" + openindent + closeindent) else loc), loc


class TypeExprKeyword(ScannedToken):
    """PyParsing token for the type at the start of a type expression (type <type>).

    Since type is an ordinary name, and everything that's valid Python has to keep its meaning, this only matches where what
    comes after it couldn't come after a name: another name, a string, or an ellipsis, or, in parentheses, which would
    otherwise be the arguments of a call, an (<item>; <item>) tuple type or anything followed by an arrow or by a ? that nothing
    None-coalescing can come after. An explicit :type is always the start of one."""
    explicit_regex = lazy_regex(r":type\b", re.U)
    # (every custom operator, including those that are words, is in backticks or is a name at this point)
    start_regex = lazy_regex(
        r"type\b(?=[ \t\f]*(?:"
        + r"(?P<paren>\()"
        + r"|[" + strwrapper + r"\u2026]"
        + r"|\.\.\."
        + r"|\\?(?![0-9]|(?:" + "|".join(not_after_type_keyword_vars) + r")\b|async\s+(?:match\s+)?for\b)\w"
        + r"))",
        re.U,
    )
    # (everything that start_regex could have looked at)
    lookahead_regex = lazy_regex(r"\w*[ \t\f]*\\?\w*(?:\s+\w*){0,2}", re.U)
    bracket_regex = lazy_regex(r"[()\[\]{};]|\n|\bdef\b", re.U)
    after_paren_regex = lazy_regex(r"[ \t\f]*(?:->|\u2192|\?(?![ \t\f]*[.(\[$?]))", re.U)

    def __init__(self):
        super(TypeExprKeyword, self).__init__("type expression")

    def find_end(self, instring, loc):
        """Get (where the type keyword at loc ends, or None if it isn't one, how far in instring that depended on)."""
        explicit_match = self.explicit_regex.match(instring, loc)
        if explicit_match:
            return explicit_match.end(), explicit_match.end()
        match = self.start_regex.match(instring, loc)
        if match is None:
            return None, min(self.lookahead_regex.match(instring, loc).end(), len(instring) - 1)
        elif match.group("paren") is None:
            return match.end(), match.end()
        depth = 0
        has_def = has_semicolon = False
        for token_match in self.bracket_regex.finditer(instring, match.start("paren")):
            token = token_match.group()
            if token in ("(", "[", "{"):
                depth += 1
            elif token in (")", "]", "}"):
                depth -= 1
                if depth == 0:
                    after_match = self.after_paren_regex.match(instring, token_match.end())
                    is_type = has_semicolon or after_match is not None
                    return (match.end() if is_type else None), (after_match or token_match).end()
            elif token == "\n":
                break
            elif depth == 1:
                # (a ; after a def is the end of a statement in a statement lambda)
                if token == ";":
                    has_semicolon = has_semicolon or not has_def
                else:
                    has_def = True
        return None, len(instring) - 1


class CompAhead(ScannedToken):
    """PyParsing token that matches, without consuming anything, right after an opening bracket, where there's a for in
    those brackets that isn't in any other brackets in them, as there is wherever a comprehension is what's in them.

    With incomplete, it also matches where there's an async or a match after something else, even without a for, since trying to
    parse that as a comprehension is what gets the furthest. With only, it only matches where nothing else can be what's in them (nor could anything else be parsed any further
    than the for): where there's no comma, semicolon, or = before the for (all of which could still be part of a lambda) and
    it doesn't start with a ** (unless in_dict). With dict_comp, it only matches where it could be a dictionary comprehension:
    where there's a colon before the for that isn't a lambda's or in a := or it starts with a **. With only_dict_comp, it only
    matches where nothing but a dictionary comprehension could be parsed any further than the colon: where there's such a colon
    and none of the above or := before the for and it doesn't start with a *.

    Every bracket could be the start of many different things, most of which start with an expression, which has to be parsed
    again for each comprehension that it could be in (see Wrap.parse_wrapped), so, without finding out first which of them
    it can be, brackets in brackets would take exponentially long to parse."""
    # (compiled code, unlike source code when it's parsed, can have strings in it)
    token_regex = lazy_regex(r":=|[()\[\]{},;:\n]|(?<![=!<>:])=(?![=>])|(?<![\\\w])(?:for|async|match|lambda)\b|(?<!\w)[0-9][0-9_]*(?:[eE][0-9]+)?[jJ]?(?:for|async)\b|'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"", re.U)
    dubstar_regex = lazy_regex(r"[ \t\f]*(?:\*\*|\u2191)", re.U)
    star_regex = lazy_regex(r"[ \t\f]*\*(?!\*)")

    def __init__(self, incomplete=False, only=False, in_dict=False, dict_comp=False, only_dict_comp=False):
        super(CompAhead, self).__init__("comprehension")
        self.incomplete = incomplete
        self.only = only
        self.in_dict = in_dict
        self.dict_comp = dict_comp
        self.only_dict_comp = only_dict_comp

    def find_end(self, instring, loc):
        """Get (loc if there is such a for in the brackets that loc is in else None, how far in instring that depended on)."""
        starts_with_dubstar = self.dubstar_regex.match(instring, loc) is not None
        could_be_other = starts_with_dubstar and not self.in_dict
        dict_comp_colon = False
        walrus = False
        open_lambdas = 0
        depth = 0
        for match in self.token_regex.finditer(instring, loc):
            token = match.group()
            # (a keyword can come right after a number, as in [1for x in xs])
            if token[0].isdigit():
                token = "async" if token.endswith("async") else "for"
            if token in open_chars:
                depth += 1
            elif token in close_chars:
                depth -= 1
                if depth < 0:
                    return None, match.end()
            elif token == "\n":
                return None, match.end()
            elif depth == 0:
                if token == "for" or self.incomplete and token in ("async", "match") and instring[loc:match.start()].strip():
                    matches = not (
                        self.only and could_be_other
                        or self.dict_comp and not (dict_comp_colon or starts_with_dubstar)
                        or self.only_dict_comp and (could_be_other or walrus or not dict_comp_colon or self.star_regex.match(instring, loc))
                    )
                    # (an async or a match without a for after it might just be a name, as in '{x.match: x for x in xs}')
                    if matches or token == "for":
                        return (loc if matches else None), match.end()
                elif token == "lambda":
                    open_lambdas += 1
                elif token == ":=":
                    walrus = True
                elif token == ":":
                    if open_lambdas:
                        open_lambdas -= 1
                    else:
                        dict_comp_colon = True
                elif token in ",;=":
                    could_be_other = True
        return None, len(instring) - 1


class InStatementAhead(ScannedToken):
    """PyParsing token that matches, without consuming anything, where there's an = in the statement that starts here (or, if
    char is ";", a semicolon after it) that isn't in any brackets in it.

    The statement can be in brackets itself, as in a statement lambda. With only_in_brackets, this also matches if it isn't.

    What a statement starts with could be the start of many kinds of statements, so, without finding out first which ones it can
    be, statement lambdas in statement lambdas would take exponentially long to parse (see Wrap.parse_wrapped)."""
    token_regex = lazy_regex(r"[()\[\]{};\n]|(?<![=!<>:])=(?![=>])", re.U)

    def __init__(self, char, only_in_brackets=False):
        super(InStatementAhead, self).__init__("'" + char + "'")
        self.char = char
        self.only_in_brackets = only_in_brackets

    def find_end(self, instring, loc):
        """Get (loc if there is such a char there else None, how far in instring that depended on)."""
        depth = 0
        ended = False
        for match in self.token_regex.finditer(instring, loc):
            token = match.group()
            if token in open_chars:
                depth += 1
            elif token in close_chars:
                depth -= 1
                if depth < 0:
                    return None, match.end()
            elif token == "\n":
                return (loc if self.only_in_brackets else None), match.end()
            elif depth == 0 and not ended:
                if token == self.char:
                    return loc, match.end()
                ended = token == ";"
        return (loc if self.only_in_brackets else None), len(instring) - 1


class DestructuringAhead(ScannedToken):
    """PyParsing token that matches, without consuming anything, after a data or class keyword that starts a pattern to
    destructure with, as in 'data A(x) = y', rather than a definition: where there's an = in the rest of the statement's
    header that isn't in any brackets.

    The name of a class is handled as soon as it's parsed, so trying to parse the pattern as a definition first would record
    that its name gets assigned there."""
    token_regex = lazy_regex(r"[()\[\]{}:;\n]|(?<![=!<>:])=(?![=>])", re.U)

    def __init__(self):
        super(DestructuringAhead, self).__init__("destructuring assignment")

    def find_end(self, instring, loc):
        """Get (loc if there is such an = there else None, how far in instring that depended on)."""
        depth = 0
        for match in self.token_regex.finditer(instring, loc):
            token = match.group()
            if token in open_chars:
                depth += 1
            elif token in close_chars:
                depth -= 1
                if depth < 0:
                    return None, match.end()
            elif depth == 0 or token == "\n":
                return (loc if token == "=" else None), match.end()
        return None, len(instring) - 1


class NamedTupleAhead(ScannedToken):
    """PyParsing token that matches, without consuming anything, at a parenthesis where a lambda's parameters could start but
    don't: where what comes after its closing parenthesis can't be a lambda arrow, and everything in it is <name>=<value>, so
    that it can only be a named tuple, and trying to parse it as parameters wouldn't have gotten any further than that does.

    The values of the named tuple would otherwise all be parsed again as the defaults of the lambda's parameters, taking
    exponentially long for named tuples in named tuples (see Wrap.parse_wrapped)."""
    token_regex = lazy_regex(r"[()\[\]{},\n]", re.U)
    item_start_regex = lazy_regex(r"[ \t\f]*(?:\\?\w+[ \t\f]*(=(?![=>]))?|(\)))?", re.U)
    # (a # starts a comment, which an arrow could still come after)
    arrow_regex = lazy_regex(r"[ \t\f]*([=-]>|[\u2192\u21d2#])?", re.U)

    def __init__(self):
        super(NamedTupleAhead, self).__init__("named tuple")

    def find_end(self, instring, loc):
        """Get (loc if there is such a parenthesis there else None, how far in instring that depended on)."""
        if not instring.startswith("(", loc):
            return None, loc
        depth = 0
        for match in self.token_regex.finditer(instring, loc):
            token = match.group()
            if token in open_chars:
                depth += 1
            elif token in close_chars:
                depth -= 1
                if depth == 0:
                    arrow_match = self.arrow_regex.match(instring, match.end())
                    return (loc if arrow_match.group(1) is None else None), min(arrow_match.end() + 1, len(instring) - 1)
            elif token == "\n":
                return None, match.end()
            if depth == 1 and token in "(,":
                item_start_match = self.item_start_regex.match(instring, match.end())
                if item_start_match.lastindex is None:
                    return None, min(item_start_match.end() + 1, len(instring) - 1)
        return None, len(instring) - 1


class PythonNameAhead(ScannedToken):
    """PyParsing token that matches, without consuming anything, where there's a keyword that can also be a name, given with
    everything that can be right before it, that has to be a name there since what it's in is then valid Python (which always
    means what it does in Python), rather than the keyword.

    With after_colon, that's where the colon right before the name (which could instead be there to say that what's after it is a
    keyword) is Python's, as in 'xs[0:matches]', '{x:matches}', or 'if x:matches(y)', but not in '(x :matches (1, 2))'. Otherwise,
    it's where a colon is what comes after the name, and that colon is a slice's or a dict's, as in 'xs[\u03bb:]' or '{\u03bb:1}'."""
    # (a keyword that can come after an operand can't be what a pattern starts with, unlike anything else that starts like this)
    pattern_start_regex = lazy_regex(
        r"[ \t\f]*(?!(?:and|or|if|else|in|is|not|for|async)\b)[\w'\"\\{" + strwrapper + r"]",
        re.U,
    )
    subscripted_regex = lazy_regex(
        r"(?:[" + re.escape(close_chars) + unwrapper + r"]|(?<!\w)(?!(?<!\.)(?:" + "|".join(keyword_vars) + r")\b)\w+)[ \t\f]*\Z",
        re.U,
    )
    incomplete_item_regex = lazy_regex(r"\b(?:if|for)\b(?!.*\belse\b)", re.U)
    # (what's right before the opening bracket of a set that has to be a set, which isn't valid Python)
    set_letter_regex = lazy_regex(r"(?<!\w)(?:s|m|fs)\Z", re.U)
    innermost_brackets_regex = lazy_regex(r"[(\[{][^()\[\]{}]*[)\]}]")
    single_colon_regex = lazy_regex(r"(?<!:):(?![:=])")
    lambda_regex = lazy_regex(r"\blambda\b|(?<!\w)\u03bb[ \t\f]+(?!(?:and|or|if|else|in|is|not|for|async)\b)[\w*]", re.U)
    block_regex = lazy_regex(r"[^\w]*(?:if|elif|while|for|with|case|async|class|except|else|try|finally|def|match)\b", re.U)

    def __init__(self, regex, after_colon=False):
        super(PythonNameAhead, self).__init__("name")
        self.name_regex = lazy_regex(r"[ \t\f]*" + regex, re.U)
        self.after_colon = after_colon

    @staticmethod
    def find_open_char(instring, loc):
        """Get the index of the innermost bracket that loc is in, or of the end of the line before it if there isn't one."""
        depth = 0
        for i in range(loc - 1, -1, -1):
            if instring[i] == "\n":
                return i
            elif instring[i] in close_chars:
                depth += 1
            elif instring[i] in open_chars:
                if depth == 0:
                    return i
                depth -= 1
        return -1

    def is_name_before_colon(self, before, open_char, is_python_braces, has_prefix):
        """Whether the colon after a name is Python's, given what's before the name in the innermost brackets (or line) that it's in,
        and whether there's a colon right before it that says that it's a keyword."""
        removed = 1
        while removed:
            before, removed = self.innermost_brackets_regex.subn(" ", before)
        # (the colon after a lambda's parameters also ends the default of the last one, as in 'lambda x=\u03bb: 1')
        lambda_match = None
        for lambda_match in self.lambda_regex.finditer(before):
            pass
        if lambda_match is not None and not self.single_colon_regex.search(before, lambda_match.end()):
            return True
        if is_python_braces:
            # (a dict's colon can only be the one after its key, rather than one after a lambda in a value, as in '{x: \u03bb:1}')
            key = before.rsplit(",", 1)[-1]
            return not key.strip() or not has_prefix and not self.single_colon_regex.search(key)
        if open_char != "\n" or has_prefix:
            return False
        # (outside of any brackets, it can be the colon of an annotation, as in '\u03bb: int = 1', or the one that ends the header
        #  of a block, as in 'if x == \u03bb: y = 1', but not one after either the header or an '=')
        stmt = before.rsplit(";", 1)[-1].strip(default_whitespace_chars + openindent + closeindent)
        return not stmt or (
            self.block_regex.match(stmt) is not None
            and find_top_level_assign(stmt) == -1
            and not self.single_colon_regex.search(stmt[:-1] if stmt.endswith(":") else stmt)
        )

    def find_end(self, instring, loc):
        """Get (loc if there is such a name there else None, how far in instring that depended on)."""
        name_match = self.name_regex.match(instring, loc)
        if name_match is None:
            return None, loc
        furthest_loc = min(name_match.end() + 1, len(instring) - 1)
        open_loc = self.find_open_char(instring, loc)
        open_char = instring[open_loc] if open_loc >= 0 else "\n"
        in_subscript = open_char == "[" and self.subscripted_regex.search(instring[:open_loc]) is not None
        is_python_braces = open_char == "{" and not self.set_letter_regex.search(instring[:open_loc])
        if not self.after_colon:
            has_prefix = name_match.group().lstrip().startswith(":")
            is_name = in_subscript or self.is_name_before_colon(instring[open_loc + 1:loc], open_char, is_python_braces, has_prefix)
            return (loc if is_name else None), furthest_loc
        if (
            self.pattern_start_regex.match(instring, name_match.end())
            or open_char in "([" and not in_subscript
            or open_char == "{" and not is_python_braces
            or open_char == "\n" and self.block_regex.match(instring, open_loc + 1) is None
        ):
            return None, furthest_loc

        # everything that's separated by commas has to be able to have a colon in it (or, for a block, there aren't any commas)
        items, end = split_at_top_level(instring, "," if open_char != "\n" else "", open_loc + 1, stop_at=close_chars + "\n")
        furthest_loc = min(end + 1, len(instring) - 1)
        start = open_loc + 1
        for item in items:
            if start <= loc <= start + len(item):
                before = split_at_top_level(item[:loc - start], ":")[0]
                after = split_at_top_level(item[name_match.end() - start:], ":")[0]
                if (
                    # (the only place for a slice's or a pair's colon in 'x if y else z' is after it)
                    open_char != "\n" and self.incomplete_item_regex.search(before[-1])
                    or not in_subscript and (len(before) > 1 or len(after) > 1 and after[0].strip() and "lambda" not in after[0])
                ):
                    return None, furthest_loc
            elif open_char == "{" and item.strip() and not item.lstrip().startswith("**") and len(split_at_top_level(item, ":")[0]) == 1:
                return None, furthest_loc
            start += len(item) + 1
        return loc, furthest_loc


class WhereAhead(ScannedToken):
    """PyParsing token that matches, without consuming anything, where there's a where that starts the block of a where statement,
    rather than a name at the end of the header of some other block, as in 'if x `f` where:'."""
    where_regex = lazy_regex(r"[ \t]*where[ \t]*:[ \t]*[\n#]")

    def __init__(self):
        super(WhereAhead, self).__init__("where")

    def find_end(self, instring, loc):
        """Get (loc if there is such a where there else None, how far in instring that depended on)."""
        match = self.where_regex.match(instring, loc)
        if match is None:
            return None, min(loc + len("where:"), len(instring) - 1)
        line = instring[instring.rfind("\n", 0, loc) + 1:loc]
        is_header = PythonNameAhead.block_regex.match(line) is not None and find_top_level_assign(line) == -1
        return None if is_header else loc, match.end()


def regex_item(regex, options=None):
    """pyparsing.Regex except it always uses unicode."""
    if options is None:
        options = re.U
    else:
        options |= re.U
    return Regex(regex, options)


any_char = regex_item(r".", re.DOTALL)


def nested_brackets_pattern(opener, closer, depth=4):
    """Get the pattern of a regex that matches any text in the given kind of brackets, including up to depth levels of others
    of that kind nested in it."""
    not_brackets = "[^" + re.escape(opener + closer) + "]*"
    pattern = ""
    for _ in range(depth + 1):
        pattern = re.escape(opener) + not_brackets + ("(?:" + pattern + not_brackets + ")*" if pattern else "") + re.escape(closer)
    return pattern


def nested_brackets(opener, closer):
    """Match any text in the given kind of brackets, including any others of that kind nested in it."""
    return (
        # (very few brackets have too many levels of others nested in them for the regex, which is much faster)
        regex_item(nested_brackets_pattern(opener, closer))
        | originalTextFor(nestedExpr(opener, closer, ignoreExpr=None))
    )


def fixto(item, output):
    """Force an item to result in a specific output."""
    return attach(item, const([output]), ignore_arguments=True)


def addspace_handle(original, loc, tokens):
    """Join the given tokens into one with spaces between them."""
    return " ".join(tokens)


def addspace(item):
    """Condense and adds space to the tokenized output."""
    return attach(item, addspace_handle, ignore_no_tokens=True, ignore_one_token=True)


def condense_handle(original, loc, tokens):
    """Join the given tokens into one."""
    return "".join(tokens)


def condense(item):
    """Condense the tokenized output."""
    return attach(item, condense_handle, ignore_no_tokens=True, ignore_one_token=True)


@memoize()
def maybeparens(lparen, item, rparen, prefer_parens=False):
    """Wrap an item in optional parentheses, only applying them if necessary."""
    if prefer_parens:
        return lparen.suppress() + item + rparen.suppress() | item
    else:
        return item | lparen.suppress() + item + rparen.suppress()


def interleaved_tokenlist(required_item, other_item, sep, allow_trailing=False, at_least_two=False, multi_group=True):
    """Create a grammar to match interleaved required_items and other_items,
    where required_item must show up at least once."""
    sep = sep.suppress()

    def one_or_more_group(item):
        return Group(OneOrMore(item)) if multi_group else OneOrMore(Group(item))

    if at_least_two:
        out = (
            # required sep other (sep other)*
            Group(required_item)
            + one_or_more_group(sep + other_item)
            # other (sep other)* sep required (sep required)*
            | (
                Group(other_item + ZeroOrMore(sep + other_item))
                if multi_group else
                Group(other_item) + ZeroOrMore(Group(sep + other_item))
            ) + one_or_more_group(sep + required_item)
            # required sep required (sep required)*
            | (
                Group(required_item + OneOrMore(sep + required_item))
                if multi_group else
                Group(required_item) + OneOrMore(Group(sep + required_item))
            )
        )
    else:
        out = (
            Optional(one_or_more_group(other_item + sep))
            + (
                Group(required_item + ZeroOrMore(sep + required_item))
                if multi_group else
                Group(required_item) + ZeroOrMore(Group(sep + required_item))
            ) + Optional(one_or_more_group(sep + other_item))
        )
    out += ZeroOrMore(
        one_or_more_group(sep + required_item)
        | one_or_more_group(sep + other_item)
    )
    if allow_trailing:
        out += Optional(sep)
    return out


@memoize()
def tokenlist(item, sep, suppress=True, allow_trailing=True, at_least_two=False, require_sep=False, suppress_trailing=False):
    """Create a list of tokens matching the item."""
    if suppress:
        sep = sep.suppress()
    if suppress_trailing:
        trailing_sep = sep.suppress()
    else:
        trailing_sep = sep
    if not require_sep:
        out = item + (OneOrMore if at_least_two else ZeroOrMore)(sep + item)
        if allow_trailing:
            out += Optional(trailing_sep)
    elif not allow_trailing:
        out = item + OneOrMore(sep + item)
    elif at_least_two:
        out = item + OneOrMore(sep + item) + Optional(trailing_sep)
    elif suppress_trailing:
        out = item + OneOrMore(sep + item) + Optional(trailing_sep) | item + trailing_sep
    else:
        out = OneOrMore(item + sep) + Optional(item)
    return out


def add_list_spacing(tokens):
    """Parse action to add spacing after seps but not elsewhere."""
    out = []
    for i, tok in enumerate(tokens):
        out.append(tok)
        if i % 2 == 1 and i < len(tokens) - 1:
            out.append(" ")
    return "".join(out)


add_list_spacing.ignore_zero_tokens = True
add_list_spacing.ignore_one_token = True


def itemlist(item, sep, suppress_trailing=True, **kwargs):
    """Create a list of items separated by seps with comma-like spacing added.
    A trailing sep is allowed."""
    return attach(
        tokenlist(item, sep, suppress=False, suppress_trailing=suppress_trailing, **kwargs),
        add_list_spacing,
    )


def exprlist(expr, op, **kwargs):
    """Create a list of exprs separated by ops with plus-like spacing added.
    No trailing op is allowed."""
    return addspace(tokenlist(expr, op, suppress=False, allow_trailing=False, **kwargs))


def stores_loc_action(loc, tokens):
    """Action that just parses to loc."""
    internal_assert(len(tokens) == 0, "invalid store loc tokens", tokens)
    return str(loc)


always_match = Empty()
stores_loc_item = attach(always_match, stores_loc_action)
# tells cPyparsing that it doesn't have to run this item's action to find out that what comes after it can't match
stores_loc_item.pureActions = True


def disallow_keywords(kwds, with_suffix=""):
    """Prevent the given kwds from matching."""
    return regex_item(r"(?!(?:" + "|".join(kwds) + r")\b" + re.escape(with_suffix) + r")").suppress()


def disambiguate_literal(literal, not_literals, fixesto=None):
    """Get an item that matchesl literal and not any of not_literals."""
    item = regex_item(
        r"(?!" + "|".join(re.escape(s) for s in not_literals) + ")"
        + re.escape(literal)
    )
    if fixesto is not None:
        item = fixto(item, fixesto)
    return item


def any_keyword_in(kwds):
    """Match any of the given keywords."""
    return regex_item(r"(?:" + r"|".join(kwds) + r")\b")


def base_keyword(name, explicit_prefix=False, require_whitespace=False):
    """Construct a grammar which matches name as a Python keyword."""
    kwd_regex = name + r"\b" + (r"(?=\s)" if require_whitespace else "")
    base_kwd = regex_item(kwd_regex)
    if explicit_prefix and name in reserved_vars + allow_explicit_keyword_vars:
        # this matches exactly what combine(Optional(explicit_prefix.suppress()) + base_kwd) would, and fails at the
        #  same place (after the prefix, if the prefix is there), but since a keyword is tried in many more places than
        #  it's found, it first checks in one parse that either the prefix or the keyword is next (rather than taking
        #  six parses to find that neither is), and it then finds a keyword without a prefix in one parse
        return (
            FollowedBy(regex_item(r"(?:" + explicit_prefix.pattern + r")|" + kwd_regex))
            + (
                base_kwd
                | explicit_prefix.suppress() + regex_item(kwd_regex).leaveWhitespace()
            )
        )
    else:
        return base_kwd


boundary = regex_item(r"\b")


def any_len_perm_with_one_of_each_group(*groups_and_elems):
    """Matches any len permutation of elems that contains at least one of each group."""
    elems = []
    groups = defaultdict(set)
    for item in groups_and_elems:
        if isinstance(item, tuple):
            g, e = item
        else:
            g, e = None, item
        if g is not None:
            groups[g].add(len(elems))
        elems.append(e)

    def has_all_groups(used):
        return all(used & grp for grp in groups.values())

    # The elems are always mutually exclusive (distinct keywords or prefixes), so this matches one elem at a time,
    # each followed by what can come after it, rather than trying one alternative for each ordering of each subset
    # of the elems: that grows factorially with the number of elems (1631 alternatives for six of them), and since
    # every statement that might start a def tries them all, adding one keyword made compiling 20% slower.
    continuations = {}

    def continuation(used):
        """Match one or more of the elems not in used, ending once each group is present (or None if impossible).
        Matching as many as possible comes before stopping, so that a prefix is only matched last."""
        if used in continuations:
            return continuations[used]
        alts = []
        for i, elem in enumerate(elems):
            if i in used:
                continue
            new_used = used | frozenset((i,))
            rest = continuation(new_used)
            if has_all_groups(new_used):
                alt = elem if rest is None else elem + Optional(rest)
            elif rest is not None:
                alt = elem + rest
            else:
                continue
            alts.append(alt)
        continuations[used] = MatchFirst(alts) if len(alts) > 1 else alts[0] if alts else None
        return continuations[used]

    out = continuation(frozenset())
    if has_all_groups(frozenset()):
        out = Optional(out)
    return out


def any_len_perm(*optional, **kwargs):
    """Any length permutation of optional and required."""
    required = kwargs.pop("required", ())
    internal_assert(not kwargs, "invalid any_len_perm kwargs", kwargs)

    groups_and_elems = []
    groups_and_elems.extend(optional)
    groups_and_elems.extend(enumerate(required))
    return any_len_perm_with_one_of_each_group(*groups_and_elems)


def any_len_perm_at_least_one(*elems, **kwargs):
    """Any length permutation of elems that includes at least one of the elems and all the required."""
    required = kwargs.pop("required", ())
    internal_assert(not kwargs, "invalid any_len_perm kwargs", kwargs)

    groups_and_elems = []
    groups_and_elems.extend((-1, e) for e in elems)
    groups_and_elems.extend(enumerate(required))
    return any_len_perm_with_one_of_each_group(*groups_and_elems)


def caseless_literal(literalstr, suppress=False, disambiguate=False):
    """Version of CaselessLiteral that always parses to the given literalstr."""
    out = CaselessLiteral(literalstr)
    if suppress:
        out = out.suppress()
    else:
        out = fixto(out, literalstr)
    if disambiguate:
        out = disallow_keywords(k for k in all_keywords if k.startswith((literalstr[0].lower(), literalstr[0].upper()))) + out
    return out


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def ordered(items):
    """Return the items in a deterministic order."""
    if PY2:
        return sorted(items)
    else:
        return items


def pprint_tokens(tokens):
    """Pretty print tokens."""
    pprinting, ComputationNode.pprinting = ComputationNode.pprinting, True
    try:
        pprint(eval(repr(tokens)))
    finally:
        ComputationNode.pprinting = pprinting


def getline(loc, original):
    """Get the line at loc in original."""
    return _line(loc, original.replace(non_syntactic_newline, "\n"))


# matches code that ends in something that a bracket after it calls, indexes, or has the parameters of, rather than making a tuple or list
before_call_or_index_regex = lazy_compile_regex(
    r"(?:[)\]}" + unwrapper + r"]"
    + r"|(?<!\w)(?!(?:and|as|assert|await|elif|else|for|if|in|is|lambda|matches|not|or|raise|return|while|with|yield)[ \t]*\Z)"
    + r"(?!(?:match|case)[ \t]+\Z)\w+"
    + r")[ \t]*\Z",
    re.U,
)
# matches code that ends in the name of something that a square bracket after it has the type parameters of
before_type_params_regex = lazy_compile_regex(r"(?<![\w.])(?:def|class|data|union|type)[ \t]+\w+[ \t]*\Z", re.U)
# matches what's outside of any brackets in code that ends right before brackets with parameters of a function in them
before_params_regex = lazy_compile_regex(r"(?<![\w.])def\b(?:(?![-=]>|→|⇒).)*\Z", re.U)

continued_line_regex = lazy_compile_regex("[ \t" + non_syntactic_newline + "]*" + non_syntactic_newline + "[ \t]*")


def on_one_line(code):
    """Put preprocessed code (so with its strings and comments replaced) that continues onto several lines on one, as it would
    be written if it fit on one: without what are only trailing commas or whitespace inside of brackets."""
    out = ""
    # (what of it isn't in brackets)
    outside = ""
    # [where it is in out, the number of commas in it] for each open bracket
    opens = []
    start = 0
    for match in continued_line_regex.finditer(code):
        line = code[start:match.start()]
        for i, c in enumerate(line):
            if c in open_chars:
                opens.append([len(out) + i, 0])
            elif c in close_chars:
                opens = opens[:-1]
            elif not opens:
                outside += c
            elif c == ",":
                opens[-1][1] += 1
        out += line
        start = match.end()
        if code[start:start + 1] in close_chars:
            if out.endswith(",") and opens:
                open_ind, num_commas = opens[-1]
                before = out[:open_ind]
                # (the comma is what makes (x,) a tuple, and x[y,] an index with one)
                if (
                    num_commas > 1
                    or out[open_ind] != ("[" if before_call_or_index_regex.search(before) else "(")
                    or before_type_params_regex.search(before)
                    or len(opens) == 1 and before_params_regex.search(outside)
                ):
                    out = out[:-1]
        elif out[-1:] not in open_chars:
            # (lazy lists end in |))
            if out.endswith(",") and code.startswith("|)", start):
                out = out[:-1]
            out += " "
    return out + code[start:]


def anchor_col(snippet_line, col, real_line):
    """Convert col in snippet_line into the corresponding column in real_line, where
    snippet_line is a (possibly reformatted) version of real_line."""
    snippet_line = snippet_line.rstrip("\r\n")
    if snippet_line == real_line:
        return clip(col, 0, len(real_line))
    snippet_contents = snippet_line.strip()
    snippet_indent = len(snippet_line) - len(snippet_line.lstrip())
    if not snippet_contents:
        return clip(col, 0, len(real_line))
    # find where the snippet's contents start in real_line (they will usually
    #  only differ in their indentation, e.g. if real_line uses tabs)
    if snippet_contents == real_line.strip():
        contents_start = len(real_line) - len(real_line.lstrip())
    else:
        contents_start = real_line.find(snippet_contents)
        if contents_start == -1:
            # (what comes later in the line can differ too, such as the spaces before a comment)
            contents_start = len(real_line) - len(real_line.lstrip())
            if not real_line.startswith(snippet_contents[:max(col - snippet_indent, 0)], contents_start):
                return clip(col, 0, len(real_line))
    if col < snippet_indent:
        return clip(col, 0, contents_start)
    return clip(col - snippet_indent + contents_start, 0, len(real_line))


def powerset(items, min_len=0):
    """Return the powerset of the given items."""
    return itertools.chain.from_iterable(
        itertools.combinations(items, comb_len) for comb_len in range(min_len, len(items) + 1)
    )


def multi_index_lookup(iterable, item, indexable_types, default=None):
    """Nested lookup of item in iterable."""
    for i, inner_iterable in enumerate(iterable):
        if inner_iterable == item:
            return (i,)
        if isinstance(inner_iterable, indexable_types):
            inner_indices = multi_index_lookup(inner_iterable, item, indexable_types)
            if inner_indices is not None:
                return (i,) + inner_indices
    return default


def append_it(iterator, last_val):
    """Iterate through iterator then yield last_val."""
    return itertools.chain(iterator, (last_val,))


def join_args(*arglists):
    """Join split argument tokens."""
    return ", ".join(arg for args in arglists for arg in args if arg)


def paren_join(items, sep):
    """Join items by sep with parens around individual items but not the whole."""
    return items[0] if len(items) == 1 else "(" + (") " + sep + " (").join(items) + ")"


def addskip(skips, skip):
    """Add a line skip to the skips."""
    if skip < 1:
        complain(CoconutInternalException("invalid skip of line " + str(skip)))
    else:
        skips.append(skip)
    return skips


def count_end(teststr, testchar):
    """Count instances of testchar at end of teststr."""
    count = 0
    x = len(teststr) - 1
    while x >= 0 and teststr[x] == testchar:
        count += 1
        x -= 1
    return count


def paren_change(inputstr, opens=open_chars, closes=close_chars):
    """Determine the parenthetical change of level (num closes - num opens)."""
    count = 0
    for c in inputstr:
        if c in opens:  # open parens/brackets/braces
            count -= 1
        elif c in closes:  # close parens/brackets/braces
            count += 1
    return count


def strip_enclosing_parens(inputstr):
    """Strip any parentheses that enclose the whole of inputstr."""
    inputstr = inputstr.strip()
    while inputstr.startswith("(") and inputstr.endswith(")"):
        depth = 0
        for i, c in enumerate(inputstr):
            if c in open_chars:
                depth += 1
            elif c in close_chars:
                depth -= 1
            if depth == 0 and i < len(inputstr) - 1:
                return inputstr
        inputstr = inputstr[1:-1].strip()
    return inputstr


raise_call_regex = lazy_compile_regex(r"(\(*)_coconut_raise(\)*)(?=\()")


def get_raise_call(expr):
    """If the given (compiled) expression is just a call of (raise), get it without any parentheses around it, or else None. Since it
    never returns, it doesn't need a return, which MyPy would give an error for in a function that returns None."""
    inner_expr = strip_enclosing_parens(expr)
    raise_call = raise_call_regex.match(inner_expr)
    if raise_call and len(raise_call.group(1)) == len(raise_call.group(2)):
        args = inner_expr[raise_call.end():]
        # (if there's anything after the call, its parentheses don't enclose all of that)
        if strip_enclosing_parens(args) != args:
            return inner_expr
    return None


# (anything at the top level of an expression that means it isn't just a conditional expression to split)
tail_ternary_token_regex = lazy_compile_regex(r"[()\[\]{}]|,|:=|\b(?:if|else|lambda|for|yield)\b", options=re.U)


def split_ternary_once(inputstr):
    """Split the given (compiled) expression at the top level of a conditional expression.
    Returns (value if true, condition, value if false) if it's a conditional expression,
    True if it's a single value with nothing at its top level that could make it not one, and otherwise None."""
    depth = 0
    if_ind = None
    for match in tail_ternary_token_regex.finditer(inputstr):
        token = match.group()
        if token in open_chars:
            depth += 1
        elif token in close_chars:
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0:
            if token == "if" and if_ind is None:
                if_ind = match.start()
            elif token == "else" and if_ind is not None:
                return (
                    inputstr[:if_ind].strip(),
                    inputstr[if_ind + len("if"):match.start()].strip(),
                    inputstr[match.end():].strip(),
                )
            else:
                return None
    if depth != 0 or if_ind is not None:
        return None
    return True


# what splits an expression into the expressions whose values it can have, or means that it can't be split like that
tail_expr_token_regex = lazy_compile_regex(r"[()\[\]{}]|,|:=|\b(?:if|else|or|and|lambda|for|yield)\b", options=re.U)
# what means that an expression can only be True or False, or that it might not be
bool_expr_token_regex = lazy_compile_regex(r"[()\[\]{}]|,|:=|[<>=!]|\b(?:not|is|in|if|else|or|and|lambda|for|yield)\b", options=re.U)


def find_at_top_level(regex, inputstr):
    """Get the matches of the given regex, which has to match every bracket, that aren't in any brackets in inputstr
    (or None if its brackets don't match)."""
    depth = 0
    matches = []
    for match in regex.finditer(inputstr):
        token = match.group()
        if token in open_chars:
            depth += 1
        elif token in close_chars:
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0:
            matches.append(match)
    return None if depth else matches


# (only for code without any backslashes in it)
simple_str_regex = lazy_compile_regex(r"""'''.*?'''|\"\"\".*?\"\"\"|'[^']*'|"[^"]*\"""", re.S)
# what would end an expression in an f-string, or needs to be in parentheses in one, before Python 3.12
f_str_expr_token_regex = lazy_compile_regex(r"[()\[\]{}]|[!:=]|\b(?:lambda|yield)\b", options=re.U)
# what has to be in parentheses in an f-string on any target
f_str_lambda_regex = lazy_compile_regex(r"[()\[\]{}]|\blambda\b", options=re.U)


def make_old_f_str_expr(expr, target_info):
    """Get what the given (compiled) expression has to be in an f-string on a target below 3.12, in quotes that it doesn't have
    in it, or None if it can't be in one."""
    if "\\" in expr:
        return None
    code = simple_str_regex.sub("''", expr)
    if "#" in code or target_info < (3, 7) and async_or_await_regex.search(code):
        return None
    top_level_tokens = find_at_top_level(f_str_expr_token_regex, code)
    if top_level_tokens is None:
        return None
    return "(" + expr + ")" if top_level_tokens else expr


# the braces in the text of an f-string, and anything else that can have braces in it (names of characters, other than in raw strings)
f_str_brace_regex = lazy_compile_regex(r"\\\\|\\N\{[^{}]*\}|[{}]")
raw_f_str_brace_regex = lazy_compile_regex(r"[{}]")


def f_str_close_braces(text, raw):
    """Get the locations of the closing braces in the text after an expression in an f-string."""
    for match in (raw_f_str_brace_regex if raw else f_str_brace_regex).finditer(text):
        if match.group() == "}":
            yield match.start()


def next_f_str_field_depth(depth, text, raw):
    """Get the depth of the replacement field that starts after the given text of an f-string, where depth is that of the one
    before the text (or 0 if there isn't one). A field's depth is 1 if it isn't in the format spec of another one, 2 if it's in
    the format spec of one that isn't, and so on."""
    if depth:
        for _ in f_str_close_braces(text, raw):
            depth -= 1
            if not depth:
                break
    return depth + 1


def split_f_str_field(string_parts, depths, i, raw):
    """Split the ith replacement field, where depths has the depth of each one, from what's after it in an f-string. Returns
    (the index of the next field that isn't in it, the string_parts in it that come after its expression, the text after it)."""
    end = i + 1
    while end < len(depths) and depths[end] > depths[i]:
        end += 1
    # (the text that the field ends in can also have the ends of others that are in it)
    close_braces = tuple(f_str_close_braces(string_parts[end], raw))
    field_end = close_braces[depths[end - 1] - depths[i]]
    return end, string_parts[i + 1:end] + [string_parts[end][:field_end]], string_parts[end][field_end + 1:]


# what comes after an expression in an f-string: the end of its field, or the start of its format spec
f_str_field_end_regex = lazy_compile_regex(r"(?:![rsa])?([}:])")


# the conversion after an expression in an f-string, if it has one
f_str_conversion_regex = lazy_compile_regex(r"!([^:{}]*)")


def f_str_text_error(string_parts, depths, raw):
    """Say what's wrong with the text before, between, and after the expressions of an f-string, where depths has the depth of
    the replacement field for each expression (see next_f_str_field_depth), or return None if nothing is."""
    for i, part in enumerate(string_parts):
        depth = 0
        if i > 0:
            depth = depths[i - 1]
            conversion = f_str_conversion_regex.match(part)
            if conversion is not None and conversion.group(1).rstrip() not in ("r", "s", "a"):
                return "invalid conversion '!" + conversion.group(1).strip() + "' in format string (expected '!r', '!s', or '!a')"
        close_braces = tuple(f_str_close_braces(part, raw))[depth:]
        # (outside of a replacement field, each '}' has to be escaped by another one right after it)
        if len(close_braces) % 2 or any(end != start + 1 for start, end in zip(close_braces[::2], close_braces[1::2])):
            return "single '}' in format string (escape braces by doubling to '{{' and '}}')"
    return None


def is_old_f_str_text(string_parts):
    """Whether the given text before, between, and after the expressions of an f-string is valid on a target below 3.12."""
    # how many fields the format spec that we're in is nested in
    depth = 0
    for i, part in enumerate(string_parts):
        if i > 0:
            field_end = f_str_field_end_regex.match(part)
            if field_end is None:
                return False
            if field_end.group(1) == ":":
                depth += 1
            part = part[field_end.end():]
        while depth:
            brace = re.search(r"[{}]", part)
            if brace is None:
                return False
            if brace.group() == "{":
                # (a format spec can't have escaped braces, and one in a format spec can't have any more expressions)
                if brace.end() != len(part) or depth > 1:
                    return False
                break
            depth -= 1
            part = part[brace.end():]
    return depth == 0


def get_old_f_str_quotes(strchar, string_parts, exprs):
    """Get the quotes for an f-string with the given text and expressions on a target below 3.12, where they can't be in the
    expressions too, which are the given ones if possible, or None if there aren't any that work."""
    # (what's escaped can be anything)
    texts = [re.sub(r"\\.", "", part, flags=re.S) for part in string_parts]
    ends_with = texts[-1][-1:]
    texts += exprs
    other_char = "'" if strchar[0] == '"' else '"'
    for quotes in (strchar, other_char * len(strchar), strchar[0] * 3, other_char * 3):
        if (
            ends_with != quotes[0]
            and not any(quotes in text or len(quotes) == 1 and "\n" in text for text in texts)
        ):
            return quotes
    return None


def split_tail_expr(inputstr):
    """If the given (compiled) expression evaluates to the value of one of the expressions that it's made of, get
    ("if", [value if true, condition, value if false]) for a conditional expression or ("or" or "and", its operands) for an
    or or and, and otherwise get (None, None)."""
    inputstr = strip_enclosing_parens(inputstr)
    matches = find_at_top_level(tail_expr_token_regex, inputstr)
    if not matches:
        return None, None
    tokens = [match.group() for match in matches]
    if not all(token in ("if", "else", "or", "and") for token in tokens):
        return None, None
    if "if" in tokens or "else" in tokens:
        if "if" not in tokens or "else" not in tokens or tokens.index("else") < tokens.index("if"):
            return None, None
        op = "if"
        separators = [matches[tokens.index("if")], matches[tokens.index("else")]]
    else:
        # (or binds less tightly than and)
        op = "or" if "or" in tokens else "and"
        separators = [match for match, token in zip(matches, tokens) if token == op]
    starts = [0] + [match.end() for match in separators]
    ends = [match.start() for match in separators] + [len(inputstr)]
    return op, [inputstr[start:end].strip() for start, end in zip(starts, ends)]


# (the start of the lambda that None-aware operators on anything other than a name compile to where they can't use an assignment
#  expression, as in (lambda _coconut_x: (y if _coconut_x is None else _coconut_x))(x()), which is always called right there)
none_aware_lambda_start = "(lambda " + none_coalesce_var + ": "


def split_none_aware_lambda(inputstr):
    """If the given (compiled) expression is a call of the lambda of a None-aware operator, split it into (the body of the
    lambda, the value that it's called with), and otherwise return None."""
    inputstr = strip_enclosing_parens(inputstr)
    if not inputstr.startswith(none_aware_lambda_start):
        return None
    _, body_end = split_at_top_level(inputstr, "", start=1, stop_at=close_chars)
    _, value_end = split_at_top_level(inputstr, "", start=body_end + 2, stop_at=close_chars)
    if inputstr[body_end:body_end + 2] != ")(" or value_end != len(inputstr) - 1:
        return None
    return inputstr[len(none_aware_lambda_start):body_end], inputstr[body_end + 2:value_end]


def is_bool_expr(inputstr):
    """Whether the given (compiled) expression, which split_tail_expr can't split, can only be True or False, whatever the
    objects in it are: a not, or a comparison that only uses is, is not, in, and not in."""
    inputstr = strip_enclosing_parens(inputstr)
    matches = find_at_top_level(bool_expr_token_regex, inputstr)
    if not matches:
        return False
    tokens = set(match.group() for match in matches)
    if matches[0].group() == "not" and matches[0].start() == 0:
        tokens.difference_update("<>=!")
    return tokens <= set(("not", "is", "in"))


# (the brackets and keywords that decide whether a line of compiled code stores its scope)
#  (other than the lambdas of None-aware operators, which don't last any longer than the operators do, and the ones that only
#  type checkers see in implicit partials and update sections)
stored_lambda_regex_str = r"\blambda\b(?! (?:" + none_coalesce_var + r":|_coconut_obj:|_coconut_upd_obj,))"
stores_scope_token_regex = lazy_compile_regex(r"[()\[\]{}]|\bfor\b|" + stored_lambda_regex_str, options=re.U)
# what comes right before the parentheses of a call that uses up the generator expressions it's given before it returns
#  (including a built-in in parentheses, which is what piping into it compiles to, the calls that set and dict comprehensions
#  compile to on targets that need them, and any join method, since that could only be wrong for an object that isn't a string
#  and whose join method is lazy), where a name in a group only does if it's the built-in
gen_expr_consumer_regex = lazy_compile_regex(
    r"(?:(?<![\w.])_coconut\.(?:" + "|".join(gen_expr_consuming_builtins) + r")"
    + r"|(?<![\w.])(" + "|".join(gen_expr_consuming_builtins) + r")"
    + r"|(?<![\w.)\]}])\((" + "|".join(gen_expr_consuming_builtins) + r")\)"
    + r"|(?<![\w.])_coconut_multiset"
    + r"|(?<![\w.])_coconut_mk_dict\(_coconut\.iter"
    + r"|\.join)[ \t]*$",
    options=re.U,
)
# what a comprehension assigns to
comprehension_target_regex = lazy_compile_regex(r"\bfor\b((?:(?!\bin\b).)*)\bin\b", options=re.U | re.S)
word_regex = lazy_compile_regex(r"(?<![\w.])[^\W\d]\w*", options=re.U)


def comprehension_target_names(line):
    """Get the names that the comprehensions in the given line of code assign to (and any others in what they assign to)."""
    return frozenset(
        name
        for target_match in comprehension_target_regex.finditer(line)
        for name in word_regex.findall(target_match.group(1))
    )


# the arrow of a lambda (with the name that's its only parameter, if it has no parentheses), or the parameters of a keyword lambda
lambda_params_regex = lazy_compile_regex(
    r"(?:(?<![\w.])([^\W\d]\w*)[ \t]*)?(?:[=-]>|[\u21d2\u2192])|(?:\blambda\b|\u03bb)([^:]*):",
    options=re.U | re.S,
)


def expr_bound_names(line):
    """Get the names that the lambdas and comprehensions in the given line of (pre-processed) source might bind, which are
    all the names in their parameters or in what they assign to that aren't called."""
    bound_code = [target_match.group(1) for target_match in comprehension_target_regex.finditer(line)]
    for params_match in lambda_params_regex.finditer(line):
        if params_match.group(1) is not None or params_match.group(2) is not None:
            bound_code.append(params_match.group(1) or params_match.group(2))
            continue
        # find the parentheses before the arrow
        params_end = params_match.start()
        while params_end > 0 and line[params_end - 1].isspace():
            params_end -= 1
        depth = 0
        for i in range(params_end - 1, -1, -1):
            if line[i] in close_chars:
                depth += 1
            elif line[i] in open_chars:
                depth -= 1
                if depth <= 0:
                    bound_code.append(line[i:params_end])
                    break
            elif depth == 0:
                break
    return frozenset(
        name_match.group()
        for code in bound_code
        for name_match in word_regex.finditer(code)
        if not code[name_match.end():].lstrip().startswith("(")
    )


def stores_scope(line, is_builtin):
    """Determine whether the given line of compiled code has anything in it that keeps a reference to the scope
    it's in to use later: a lambda, or a generator expression that isn't used up right away by the call it's in,
    as in 'sum(x for x in xs)' (list, set, and dict comprehensions are run right away too, so they don't count,
    and neither do for loops).

    is_builtin gets whether the name of a built-in is known to be that built-in there."""
    open_groups = []
    gen_exprs = []
    for match in stores_scope_token_regex.finditer(line):
        token = match.group()
        if token == "lambda":
            return True
        elif token in open_chars:
            open_groups.append({
                "open": token,
                "start": match.start(),
                "has_for": False,
                "parent": open_groups[-1] if open_groups else None,
            })
        elif token in close_chars:
            if open_groups:
                open_groups.pop()
        # (a for that isn't in any brackets is a for loop's)
        elif open_groups:
            group = open_groups[-1]
            if group["open"] == "(" and not group["has_for"]:
                gen_exprs.append(group)
            group["has_for"] = True
    if not gen_exprs:
        return False
    target_names = comprehension_target_names(line)

    def is_consumer(func):
        """Whether calling what the given code ends in uses up the generator expressions that it's given."""
        match = gen_expr_consumer_regex.search(func)
        if not match:
            return False
        name = match.group(1) or match.group(2)
        return name is None or name not in target_names and is_builtin(name)

    for gen_expr in gen_exprs:
        before = line[:gen_expr["start"]]
        # the only argument of a call that uses it up, as in 'sum(x for x in xs)'
        if is_consumer(before):
            continue
        # a positional argument of one, as in 'max((x for x in xs), default=0)'
        call = gen_expr["parent"]
        if (
            call is not None
            and call["open"] == "("
            and not call["has_for"]
            and before.rstrip().endswith(("(", ","))
            and is_consumer(line[:call["start"]])
        ):
            continue
        return True
    return False


lambda_regex = lazy_compile_regex(r"\blambda\b")
stored_lambda_regex = lazy_compile_regex(stored_lambda_regex_str)


def in_lambda(line, index, body_only=False):
    """Determine whether the given index in a line of compiled code is inside of a lambda (other than that of a None-aware
    operator), or, if body_only, inside of what any lambda does when it's called (rather than in the defaults of its
    parameters, which are evaluated outside of it)."""
    for lambda_match in (lambda_regex if body_only else stored_lambda_regex).finditer(line, 0, index):
        depth = 0
        in_body = False
        for c in line[lambda_match.end():index]:
            if c in open_chars:
                depth += 1
            elif c in close_chars:
                depth -= 1
                # (the lambda ends where the brackets it's in do)
                if depth < 0:
                    break
            elif depth == 0:
                if c == ":":
                    in_body = True
                # (or at a comma after its arguments)
                elif c == "," and in_body:
                    break
        else:
            if in_body or not body_only:
                return True
    return False


def is_called_at(code, start, end):
    """Determine whether what is at code[start:end] in the given compiled code is called right there,
    including in parentheses of its own, which is what a pipe into it or an infix call of it is compiled to."""
    after = code[end:].lstrip()
    if after.startswith("("):
        return True
    return (
        after.startswith(")")
        and after[1:].lstrip().startswith("(")
        and code[:start].rstrip().endswith("(")
    )


def is_plain_positional_args(args, num_args=None):
    """Determine whether the given (compiled) arguments of a call are just num_args positional arguments (any number if it's None),
    with no keyword or starred arguments."""
    arg_list = [arg for arg in split_at_top_level(args, ",")[0] if arg.strip()]
    return num_args in (None, len(arg_list)) and not any(
        arg.lstrip().startswith("*") or find_top_level_assign(arg) != -1
        for arg in arg_list
    )


def is_lambda_expr(inputstr):
    """Determine whether the given compiled expression is a (possibly parenthesized) lambda."""
    return re.match(r"lambda\b", strip_enclosing_parens(inputstr)) is not None


def close_char_for(open_char):
    """Get the close char for the given open char."""
    return close_chars[open_chars.index(open_char)]


def ind_change(inputstr):
    """Determine the change in indentation level (num opens - num closes)."""
    return inputstr.count(openindent) - inputstr.count(closeindent)


def max_indentation(code):
    """Get the most levels of indentation that anything in the given compiled code has."""
    level = max_level = 0
    for char in code:
        if char == openindent:
            level += 1
            max_level = max(max_level, level)
        elif char == closeindent:
            level -= 1
    return max_level


# a definition or assignment of any name at the start of a line of compiled code (see first_def_locs)
any_def_regex = lazy_regex(
    r"(?:(?:async|copyclosure|recursive)\s+|(?:matchsig|matchdefaults|matchself|case)\s+\d+" + re.escape(unwrapper) + r")*def\s+(\w+)\s*[\[(]"
    + r"|(\w+)\s*(?::[^=\n]*)?=(?!=)",
    re.U,
)


@memoize(64)
def first_def_locs(code, top_level):
    """Get where the first line of the given compiled block that defines each name that it defines at its top level starts,
    by name (see defined_before_use, which asks about a lot of names in the same block)."""
    def_locs = {}
    level = 0
    loc = 0
    for line in code.splitlines(True):
        content = line.lstrip(openindent + closeindent + " \t")
        level += ind_change(line[:len(line) - len(content)])
        if level == top_level:
            def_match = any_def_regex.match(content)
            if def_match:
                def_locs.setdefault(def_match.group(1) or def_match.group(2), loc)
        level += ind_change(content)
        loc += len(line)
    return def_locs


def defined_before_use(code, name, ignore_uses=False, top_level=0):
    """Determine whether the given compiled block defines the given name at its top level
    (with a def or an assignment) before anything in it refers to that name.

    The block can have the unprocessed function definitions that Compiler.with_raw_funcdefs gives, whose
    keywords and references before the def (as for a match def's signature, a typed case def's types, or the names
    of a pattern-matching method's first argument) still make them definitions, except for addpattern, which uses
    the definition before it.
    If ignore_uses is passed, any definition at the top level counts, even after a use. top_level is the
    indentation level of the block's top level (1 for the indented body of a class that starts with its colon)."""
    first_def_loc = first_def_locs(code, top_level).get(name)
    if first_def_loc is None:
        return False
    return ignore_uses or compile_regex(r"\b" + re.escape(name) + r"\b").search(code[:first_def_loc]) is None


# (a name, or a tuple of names, with or without a type)
assign_target_regex = lazy_regex(
    r"\(?[ \t]*(\*?[^\W\d]\w*(?:[ \t]*,[ \t]*\*?[^\W\d]\w*)*)[ \t]*,?[ \t]*\)?[ \t]*(?::[^=\n]*)?=(?!=)[ \t]*",
    re.U,
)


def assigned_names(code):
    """Get the names that lines of the given compiled code (other than in the functions and classes in it) assign to."""
    names = set()
    for line in code.splitlines():
        line = line.lstrip(openindent + closeindent + " \t")
        target_match = assign_target_regex.match(line)
        while target_match is not None:
            names.update(name.strip(" \t*") for name in target_match.group(1).split(","))
            line = line[target_match.end():]
            target_match = assign_target_regex.match(line)
    return names


def join_words(words, conjunction):
    """Join the given words into an English list, as in "a, b, and c" (for "and")."""
    if len(words) <= 2:
        return (" " + conjunction + " ").join(words)
    return ", ".join(words[:-1]) + ", " + conjunction + " " + words[-1]


def tuple_str_of(items, add_quotes=False, add_parens=True):
    """Make a tuple repr of the given items."""
    item_tuple = tuple(items)
    if add_quotes:
        # calling repr on each item ensures we strip unwanted u prefixes on Python 2
        out = ", ".join(repr(x) for x in item_tuple)
    else:
        out = ", ".join(item_tuple)
    out += ("," if len(item_tuple) == 1 else "")
    if add_parens:
        out = "(" + out + ")"
    return out


def anon_namedtuple_type_name(fields):
    """Get the name of the class that type checkers see anonymous namedtuples with the given fields as.

    Each field is written as _<length><name>, such that anon_namedtuple_fields_of can get the fields back."""
    return anon_namedtuple_type_prefix + "".join("_" + str(len(field)) + field for field in fields)


anon_namedtuple_type_regex = lazy_regex(anon_namedtuple_type_prefix + r"(_\w+)", re.U)


def anon_namedtuple_fields_of(encoded_fields):
    """Get the fields from what follows the prefix of a name made by anon_namedtuple_type_name, or None if it isn't one."""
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
        field = encoded_fields[j:end]
        if end > len(encoded_fields) or not identifier_regex.match(field) or field.startswith("_"):
            return None
        fields.append(field)
        i = end
    return fields or None


def tuple_str_of_str(argstr, add_parens=True):
    """Make a tuple repr of the given comma-delimited argstr."""
    out = argstr + ("," if argstr else "")
    if add_parens:
        out = "(" + out + ")"
    return out


def dict_to_str(inputdict, quote_keys=False, quote_values=False):
    """Convert a dictionary of code snippets to a dict literal."""
    return "{" + ", ".join(
        (repr(key) if quote_keys else str(key)) + ": " + (repr(value) if quote_values else str(value))
        for key, value in ordered(inputdict.items())
    ) + "}"


def split_comment(line, move_indents=False):
    """Split line into base and comment."""
    if move_indents:
        line, indent = split_trailing_indent(line, handle_comments=False)
    else:
        indent = ""
    comment_start = len(line)
    for c in comment_chars:
        i = line.find(c, 0, comment_start)
        if i != -1:
            comment_start = i
    return line[:comment_start] + indent, line[comment_start:]


def extract_line_num_from_comment(line, default=None):
    """Extract the line number from a line with a line number comment, else return default."""
    _, all_comments = split_comment(line)
    for comment in all_comments.split("#"):
        words = comment.strip().split(None, 1)
        if words:
            first_word = words[0].strip(":")
            try:
                return int(first_word)
            except ValueError:
                pass
    logger.log("failed to extract line num comment from", line)
    return default


def rem_comment(line):
    """Remove a comment from a line."""
    base, comment = split_comment(line)
    return base


def get_comment(line):
    """Extract a comment from a line if it has one."""
    base, comment = split_comment(line)
    return comment


def should_indent(code):
    """Determines whether the next line should be indented.

    Expects code with its strings removed (e.g. by Compiler.remove_strs), since
    brackets and comment characters in strings would otherwise count."""
    last_line = rem_comment(code.splitlines()[-1]).rstrip()
    return last_line.endswith((":", "=", "\\")) or paren_change(last_line) < 0


def split_leading_comments(inputstr):
    """Split into leading comments and rest."""
    comments = ""
    indent, base = split_leading_indent(inputstr)

    while base.startswith(comment_chars):
        comment_line, rest = base.split("\n", 1)

        got_comment, got_indent = split_trailing_indent(comment_line)
        comments += got_comment + "\n"
        indent += got_indent

        got_indent, base = split_leading_indent(rest)
        indent += got_indent

    return comments, indent + base


def split_trailing_comment(inputstr):
    """Split into rest and trailing comment."""
    parts = inputstr.rsplit("\n", 1)
    if len(parts) == 1:
        return parts[0], ""
    else:
        rest, last_line = parts
        last_line, comment = split_comment(last_line)
        return rest + "\n" + last_line, comment


all_indchars = "".join(indchars)


def split_leading_indent(inputstr, max_indents=None):
    """Split inputstr into leading indent and main."""
    if max_indents is None:
        main = inputstr.lstrip()
        while main.startswith(indchars):
            main = main.lstrip(all_indchars).lstrip()
        return inputstr[:len(inputstr) - len(main)], main
    indents = []
    while (max_indents > 0 and inputstr.startswith(indchars)) or inputstr.lstrip() != inputstr:
        got_ind, inputstr = inputstr[0], inputstr[1:]
        # max_indents only refers to openindents/closeindents, not all indchars
        if got_ind in (openindent, closeindent):
            max_indents -= 1
        indents.append(got_ind)
    return "".join(indents), inputstr


def split_trailing_indent(inputstr, max_indents=None, handle_comments=True):
    """Split inputstr into leading indent and main."""
    if max_indents is None:
        main = inputstr.rstrip()
        while main.endswith(indchars):
            main = main.rstrip(all_indchars).rstrip()
        indent = inputstr[len(main):]
        # (only comments that aren't on the first line are moved)
        if not handle_comments or "\n" not in main:
            return main, indent
        indents_from_end = [indent]
        inputstr = main
    else:
        indents_from_end = []
        while (max_indents > 0 and inputstr.endswith(indchars)) or inputstr.rstrip() != inputstr:
            inputstr, got_ind = inputstr[:-1], inputstr[-1]
            # max_indents only refers to openindents/closeindents, not all indchars
            if got_ind in (openindent, closeindent):
                max_indents -= 1
            indents_from_end.append(got_ind)
    if handle_comments:
        # move the trailing comment to before the indentation in front of it, and keep doing that
        #  for comments on lines with only indentation before them (since, e.g., each blank line
        #  after a block has its own line number marker, all of which can come after its dedents)
        comments = []
        while True:
            rest, comment = split_trailing_comment(inputstr)
            if not comment:
                break
            if comments and rest.rsplit("\n", 1)[-1].strip("".join(indchars) + " \t"):
                break
            inputstr, inner_indent = split_trailing_indent(rest, max_indents, handle_comments=False)
            if max_indents is not None:
                max_indents -= inner_indent.count(openindent) + inner_indent.count(closeindent)
            comments.append(comment)
            indents_from_end.append(inner_indent)
        inputstr += "".join(reversed(comments))
    return inputstr, "".join(reversed(indents_from_end))


def split_leading_trailing_indent(line, symmetric=False, **kwargs):
    """Split leading and trailing indent."""
    # (nearly every line doesn't have anything but whitespace around it, which is much faster to find)
    if not symmetric and not kwargs and openindent not in line and closeindent not in line:
        main = line.lstrip()
        base = main.rstrip()
        if "\n" not in base:
            return line[:len(line) - len(main)], base, main[len(base):]
    leading_indent, line = split_leading_indent(line, **kwargs)
    if symmetric:
        kwargs["max_indents"] = leading_indent.count(openindent)
    line, trailing_indent = split_trailing_indent(line, **kwargs)
    return leading_indent, line, trailing_indent


def rem_and_count_indents(inputstr):
    """Removes and counts the ind_change (opens - closes)."""
    no_opens = inputstr.replace(openindent, "")
    num_opens = len(inputstr) - len(no_opens)
    no_indents = no_opens.replace(closeindent, "")
    num_closes = len(no_opens) - len(no_indents)
    return no_indents, num_opens - num_closes


def rem_and_collect_indents(inputstr):
    """Removes and collects all indents into (non_indent_chars, indents)."""
    non_indent_chars, change_in_level = rem_and_count_indents(inputstr)
    if change_in_level == 0:
        indents = ""
    elif change_in_level < 0:
        indents = closeindent * (-change_in_level)
    else:
        indents = openindent * change_in_level
    return non_indent_chars, indents


def collapse_indents(indentation):
    """Removes all openindent-closeindent pairs."""
    non_indent_chars, indents = rem_and_collect_indents(indentation)
    return non_indent_chars + indents


def is_blank(line):
    """Determine whether a line is blank."""
    line, _ = rem_and_count_indents(rem_comment(line))
    return not line or line.isspace()


def strip_comments_and_join_lines(code, join_lines=True, comments=None):
    """Remove comments and line breaks outside of strings from the given expression. If comments is a list, adds the text of the
    comments (without the #) to it.

    Inside f-string replacement fields (as inside brackets), line breaks and comments
    are insignificant (PEP 701), so this gives an equivalent single-line expression.
    If not join_lines, only removes comments."""
    out = []
    i = 0
    quote = None
    while i < len(code):
        c = code[i]
        if quote is None:
            if c == "#":
                comment_start = i + 1
                while i < len(code) and code[i] != "\n":
                    i += 1
                if comments is not None:
                    comments.append(code[comment_start:i].rstrip())
            elif join_lines and c == "\\" and code[i + 1:i + 2] == "\n":
                out.append(" ")
                i += 2
            elif join_lines and c in "\r\n":
                out.append(" ")
                i += 1
            elif c in "'\"":
                quote = c * 3 if code.startswith(c * 3, i) else c
                out.append(quote)
                i += len(quote)
            else:
                out.append(c)
                i += 1
        elif c == "\\":
            out.append(code[i:i + 2])
            i += 2
        elif code.startswith(quote, i):
            out.append(quote)
            i += len(quote)
            quote = None
        else:
            out.append(c)
            i += 1
    return "".join(out)


def interleaved_join(first_list, second_list):
    """Interleaves two lists of strings and joins the result.

    Example: interleaved_join(['1', '3'], ['2']) == '123'
    The first list must be 1 longer than the second list.
    """
    internal_assert(len(first_list) == len(second_list) + 1, "invalid list lengths to interleaved_join", (first_list, second_list))
    interleaved = []
    for first_second in zip(first_list, second_list):
        interleaved.extend(first_second)
    interleaved.append(first_list[-1])
    return "".join(interleaved)


def none_aware_temp_var(base_var):
    """Make the name of a temporary variable for a None-aware operator from the given temporary variable.

    It's a dunder name since it can end up in a class namespace, where e.g. Enum would make any other name a member."""
    return "_" + base_var + "__"


assignment_expr_target_regex = lazy_regex(r"(?<![\w.])([^\W\d]\w*)\s*:=", re.U)
none_aware_list_regex = lazy_regex(r"\((_" + re.escape(reserved_prefix) + r"_\w+__)\.__setitem__\(0, ")
none_aware_temp_assign_regex = lazy_regex(r"\(_" + re.escape(reserved_prefix) + r"_\w+__ := ")


def has_assignment_expr(code):
    """Determine if the given compiled code contains an assignment expression,
    ignoring those Coconut uses for None-aware operators (naive string analysis is safe
    here since strings have been replaced with markers)."""
    return ":=" in none_aware_temp_assign_regex.sub("", code)


def has_none_aware_temp_var(code):
    """Determine if the given compiled code assigns a temporary variable for a None-aware operator."""
    return none_aware_temp_assign_regex.search(code) is not None


def block_code(header, body):
    """Get the code (with openindent and closeindent, as from handle_indentation) of a compound statement with the given
    header (e.g. 'if x') and body."""
    return header + ":\n" + openindent + body + ("" if body.endswith(closeindent) else "\n") + closeindent


def handle_indentation(inputstr, add_newline=False, extra_indent=0):
    """Replace tabideal indentation with openindent and closeindent.
    Ignores whitespace-only lines."""
    out_lines = []
    prev_ind = None
    for line in inputstr.splitlines():
        line = line.rstrip()
        if line:
            new_ind_str, _ = split_leading_indent(line)
            internal_assert(new_ind_str.strip(" ") == "", "invalid indentation characters for handle_indentation", new_ind_str)
            internal_assert(len(new_ind_str) % tabideal == 0, "invalid indentation level for handle_indentation", len(new_ind_str))
            new_ind = len(new_ind_str) // tabideal
            if prev_ind is None:  # first line
                indent = ""
            elif new_ind > prev_ind:  # indent
                indent = openindent * (new_ind - prev_ind)
            elif new_ind < prev_ind:  # dedent
                indent = closeindent * (prev_ind - new_ind)
            else:
                indent = ""
            out_lines.append(indent + line)
            prev_ind = new_ind
    if add_newline:
        out_lines.append("")
    if prev_ind > 0:
        out_lines[-1] += closeindent * prev_ind
    out = "\n".join(out_lines)
    if extra_indent:
        out = openindent * extra_indent + out + closeindent * extra_indent
    internal_assert(lambda: out.count(openindent) == out.count(closeindent), "failed to properly handle indentation in", out)
    return out


def literal_eval(py_code, python_warnings=None):
    """Version of ast.literal_eval that attempts to be version-independent.

    The warnings Python gives for py_code (e.g. for an invalid escape sequence) aren't shown,
    but are added to python_warnings, if it's given."""
    try:
        with warnings.catch_warnings(record=True) as caught_warnings:
            warnings.simplefilter("always")
            compiled = compile(
                py_code,
                "<string>",
                "eval",
                (
                    ast.PyCF_ONLY_AST
                    | __future__.unicode_literals.compiler_flag
                    | __future__.division.compiler_flag
                ),
            )
        if python_warnings is not None:
            python_warnings.extend(caught_warnings)
        return ast.literal_eval(compiled)
    except BaseException:
        raise CoconutInternalException("failed to literal eval", py_code)


def normalize_indent_markers(lines):
    """Normalize the location of indent markers to the earliest equivalent location."""
    new_lines = lines[:]
    for i in range(1, len(new_lines)):
        # (most lines don't start with any)
        first_char = new_lines[i][:1]
        if not first_char.isspace() and first_char not in indchars:
            continue
        indent, line = split_leading_indent(new_lines[i])
        if indent:
            j = i - 1  # the index to move the initial indent to
            while j > 0:
                if is_blank(new_lines[j]):
                    new_lines[j], indent = rem_and_collect_indents(new_lines[j] + indent)
                    j -= 1
                else:
                    break
            new_lines[j] += indent
            new_lines[i] = line
    return new_lines


def add_int_and_strs(int_part=0, str_parts=(), parens=False):
    """Get an int/str that adds the int part and str parts."""
    if not str_parts:
        return int_part
    if int_part:
        str_parts.append(str(int_part))
    if len(str_parts) == 1:
        return str_parts[0]
    out = " + ".join(str_parts)
    if parens:
        out = "(" + out + ")"
    return out


def base_move_loc(original, loc, chars_to_move_forwards):
    """Move loc in original in accordance with chars_to_move_forwards."""
    visited_locs = set()
    while 0 <= loc <= len(original) - 1:
        c = original[loc]
        for charset, forwards in chars_to_move_forwards.items():
            if c in charset:
                break
        else:  # no break
            break
        if forwards:
            if loc >= len(original) - 1:
                break
            next_loc = loc + 1
        else:
            if loc <= 1:
                break
            next_loc = loc - 1
        if next_loc in visited_locs:
            loc = next_loc
            break
        visited_locs.add(next_loc)
        loc = next_loc
    return loc


def move_loc_to_non_whitespace(original, loc, backwards=False):
    """Move the given loc in original to the closest non-whitespace in the given direction.
    Won't ever move far enough to set loc to 0 or len(original)."""
    return base_move_loc(
        original,
        loc,
        chars_to_move_forwards={
            # for loc, move backwards on newlines/indents, which we can do safely without removing anything from the error
            indchars: False,
            default_whitespace_chars: not backwards,
        },
    )


def move_endpt_to_non_whitespace(original, loc, backwards=False):
    """Same as base_move_loc but for endpoints specifically."""
    return base_move_loc(
        original,
        loc,
        chars_to_move_forwards={
            # for endpt, ignore newlines/indents to avoid introducing unnecessary lines into the error
            default_whitespace_chars: not backwards,
            # always move forwards on unwrapper to ensure we don't cut wrapped objects in the middle
            unwrapper: True,
        },
    )


# matches a marker of the line number that code came from, which, for code that only came from some of the lines that the
#  statement on that line continues onto, is followed by the indices of the first and last of those (see Compiler.wrap_line_number)
ln_marker_pattern = re.escape(lnwrapper) + r"[0-9]+(?:\.[0-9]+\.[0-9]+)?" + re.escape(unwrapper)

blank_code_pattern = r"(?:[ \t]|" + ln_marker_pattern + r"|\#[0-9]+" + re.escape(unwrapper) + ")*"
blank_line_end_regex = lazy_compile_regex(blank_code_pattern + r"\n")
# what goes on with the block or the compound statement right before it
continues_statement_regex = lazy_compile_regex(
    r"(?:" + blank_code_pattern + r"\n)*" + blank_code_pattern + r"(?:" + openindent + r"|(?:else|elif|except|finally)\b)",
)


def split_top_level_blocks(code):
    """Split compiled code that still has indentation markers in it into pieces that each have one statement with a block that isn't
    in any other block, and everything between that and the one before it. All of the clauses of a statement are in the same piece,
    and what goes on for one piece is on lines of its own.

    Most of the time, only a few of these have what a pass over the compiled code is looking for, which is easy to find out, so
    that the pass can leave all the other ones as they are."""
    if closeindent not in code:
        return [code]
    pieces = []
    start = 0
    depth = 0
    next_open, next_close = code.find(openindent), code.find(closeindent)
    while next_close != -1:
        if next_open != -1 and next_open < next_close:
            depth += 1
            next_open = code.find(openindent, next_open + 1)
            continue
        loc, next_close = next_close, code.find(closeindent, next_close + 1)
        depth = max(0, depth - 1)
        if depth:
            continue
        # what comes next is either on the next line or, if this is at the start of a line, right after this
        line_end = blank_line_end_regex.match(code, loc + 1)
        if line_end is not None:
            end = line_end.end()
        elif not code[code.rfind("\n", 0, loc) + 1:loc].strip(closeindent + " \t"):
            end = loc + 1
        else:
            continue
        if continues_statement_regex.match(code, end) is not None:
            continue
        # (never splitting up what's in brackets)
        piece = code[start:end]
        if all(piece.count(open_char) == piece.count(close_char) for open_char, close_char in zip(open_chars, close_chars)):
            pieces.append(piece)
            start = end
    if start < len(code):
        pieces.append(code[start:])
    return pieces


def move_endpt_before_comments(original, endpoint):
    """Move the given endpoint (which comes after the last character of the text it ends)
    back past any whitespace, indentation, and comments right before it."""
    skip_chars = default_whitespace_chars + "".join(indchars)
    while endpoint > 0:
        if original[endpoint - 1] in skip_chars:
            endpoint -= 1
        elif original[endpoint - 1] == unwrapper:
            # comments are replaced with #N followed by unwrapper, and line numbers are marked with lnwrapper, N, unwrapper
            marker_start = endpoint - 1
            while marker_start > 0 and (original[marker_start - 1].isdigit() or original[marker_start - 1] == "."):
                marker_start -= 1
            if marker_start == endpoint - 1 or marker_start == 0 or original[marker_start - 1] not in ("#", lnwrapper):
                break
            endpoint = marker_start - 1
        else:
            break
    # don't cut wrapped objects in the middle
    if endpoint < len(original) and original[endpoint] == unwrapper:
        endpoint += 1
    return endpoint


def clip_endpt_to_expr(original, loc, endpoint):
    """If the given endpoint is past the end of the logical line that loc is in, or of the innermost brackets around it, move
    it back to the end of that line, or to the comma or line break after what's at loc in those brackets (or their end)."""
    item_end = None
    level = 0
    for i in range(loc, endpoint):
        c = original[i]
        if c in "([{":
            level += 1
        elif c in ")]}":
            level -= 1
            if level < 0:
                return i if item_end is None else item_end
        elif level == 0:
            if c == "\n":
                return i
            # (a line break in brackets is a \x0c)
            elif c in ",\x0c" and item_end is None and i > loc:
                item_end = i
    return endpoint


# the brackets, separators, and names in a compiled expression, where a '.' before a name makes it an attribute, and an '='
#  after it makes it the name of a keyword argument, or of a lambda's parameter that has a default
free_name_token_regex = lazy_regex(r"[()\[\]{},]|:(?!=)|(\.\s*)?(?<!\w)([^\W\d]\w*)(\s*=(?!=))?", re.U)


def free_names_in_expr(code, only_when_called=False):
    """Get the names that the given compiled expression uses from outside of it, which leaves out those that it only
    uses where a lambda or comprehension in it binds them.

    If only_when_called, the expression has to be a lambda, and the names that it only uses in the defaults of its
    parameters, which are evaluated when the lambda is created, are also left out.

    Doesn't look into the code that the given code only refers to (such as passthroughs and f-strings)."""
    tokens = [(match.group(2) or match.group(), match) for match in free_name_token_regex.finditer(code)]

    def scan_lambda(i, include_defaults=True):
        """Get (the free names of the lambda whose parameters start at tokens[i], the index of the token it ends at)."""
        params = set()
        names = set()
        while i < len(tokens) and tokens[i][0] != ":" and tokens[i][0] not in close_chars:
            token, match = tokens[i]
            i += 1
            if token != ",":
                params.add(token)
                # (a parameter's default is evaluated outside of the lambda)
                if match.group(3):
                    default_names, i = scan(i, stop_at=(",", ":"))
                    if include_defaults:
                        names |= default_names
        body_names, i = scan(i + 1, stop_at=(",", ":", "for", "async"))
        return names | (body_names - params), i

    def scan(i, stop_at=()):
        """Get (the free names of the code that starts at tokens[i], the index of the bracket or stop_at token it ends at)."""
        names = set()
        # if the code is a comprehension, what it assigns to and the names in its first iterable, which is evaluated outside of it
        target_names = set()
        first_iterable_names = None
        add_to = names
        while i < len(tokens):
            token, match = tokens[i]
            if token in close_chars or token in stop_at:
                break
            i += 1
            if token in open_chars:
                inner_names, i = scan(i)
                i += 1
                add_to |= inner_names
            elif token == "lambda":
                inner_names, i = scan_lambda(i)
                add_to |= inner_names
            elif token == "for":
                add_to = target_names
            elif token == "in" and add_to is target_names:
                if first_iterable_names is None:
                    add_to = first_iterable_names = set()
                else:
                    add_to = names
            elif token in ("if", "async") and add_to is first_iterable_names:
                add_to = names
            elif match.group(2) and not match.group(1) and not match.group(3) and token not in keyword_vars + const_vars:
                add_to.add(token)
        return (first_iterable_names or set()) | (names - target_names), i

    if only_when_called:
        return scan_lambda(1, include_defaults=False)[0]
    return scan(0)[0]


comp_clause_regex = lazy_regex(r"\b(async\s+for|for|in|if)\b")
async_or_await_regex = lazy_regex(r"\b(?:async|await)\b")
# (including what await is compiled to on Python 2 targets)
yield_or_await_regex = lazy_regex(r"\b(?:yield(\s+_coconut\.asyncio_From)?|(await|async\s+for))\b")


def find_comp_clauses(code):
    """Find the clauses of the comprehension in the given compiled code, returning (its own clauses, those of any
    comprehensions inside brackets in it), each as a list of (keyword, whether it's async, index).

    Also finds any other uses of the same keywords (e.g. the 'in' of a comparison)."""
    depth = 0
    last = 0
    own_clauses = []
    nested_clauses = []
    for match in comp_clause_regex.finditer(code):
        for c in code[last:match.start()]:
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
        last = match.start()
        is_async = match.group(1).startswith("async")
        clause = ("for" if is_async else match.group(1), is_async, match.start())
        if depth == 0:
            own_clauses.append(clause)
        else:
            nested_clauses.append(clause)
    return own_clauses, nested_clauses


def own_yield_or_await(code):
    """Get the first of any 'yield', 'await', or 'async for' in the given compiled code that needs the function that the code
    is in to be a generator or asynchronous, rather than being in a lambda or asynchronous generator expression in it."""
    for match in yield_or_await_regex.finditer(code):
        if in_lambda(code, match.start(), body_only=True):
            continue
        py2_await, async_kwd = match.groups()
        if not async_kwd:
            return "await" if py2_await else "yield"
        # find whether any of the brackets that it's in are those of a generator expression
        depth = 0
        in_gen_expr = False
        for i in range(match.start() - 1, -1, -1):
            if code[i] in close_chars:
                depth += 1
            elif code[i] in open_chars:
                depth -= 1
                if depth < 0:
                    depth = 0
                    close_ind = split_at_top_level(code, "", start=i + 1, stop_at=close_chars)[1]
                    if code[i] == "(" and any(kwd == "for" for kwd, _, _ in find_comp_clauses(code[i + 1:close_ind])[0]):
                        in_gen_expr = True
                        break
        if not in_gen_expr:
            return "await" if async_kwd == "await" else "async for"
    return None


def find_first_comp_iterable(own_clauses, code):
    """Find the (start, end) of the first iterable of the comprehension in the given compiled code (which may start with
    the comprehension's element) from its own clauses, as found by find_comp_clauses."""
    # (the element could have an 'in' or 'if' of its own, but not a 'for')
    clauses = iter(own_clauses)
    for kwd, _, _ in clauses:
        if kwd == "for":
            break
    for kwd, _, loc in clauses:
        if kwd == "in":
            # the first iterable goes from the first own 'in' to the next own clause
            return loc + len(kwd), next((end for kwd, _, end in clauses if kwd != "in"), len(code))
    return None


def comp_target_end(original, loc):
    """Get the index of the 'in' after the target (or pattern) of the for clause of a comprehension that starts at loc."""
    depth = 0
    for match in re.compile(r"[(\[{)\]}]|\bin\b", re.U).finditer(original, loc):
        if match.group() in open_chars:
            depth += 1
        elif match.group() in close_chars:
            depth -= 1
        elif depth == 0:
            return match.start()
    return loc


def split_comp_targets(comp):
    """Split the given (compiled) clauses of a comprehension into (the targets of its for clauses, the rest of each clause)."""
    own_clauses, _ = find_comp_clauses(comp)
    targets, others = [], []
    for i, (kwd, _, loc) in enumerate(own_clauses):
        clause_end = own_clauses[i + 1][-1] if i + 1 < len(own_clauses) else len(comp)
        (targets if kwd == "for" else others).append(comp[loc:clause_end])
    return targets, others


def comp_target_names(comp):
    """Get the names that might be bound by the for clauses of the comprehension with the given (compiled) clauses, in order,
    leaving out those of any other comprehensions inside of it (unlike comprehension_target_names)."""
    return [name for target in split_comp_targets(comp)[0] for name in word_regex.findall(target) if name not in keyword_vars]


# (what splits a display into its items, unless it's part of the parameters of a lambda)
display_token_regex = lazy_regex(r"[()\[\]{},]|:(?!=)|\blambda\b")


def split_display(code):
    """Split the given (compiled) inside of the brackets of a display into its items (or their keys and values)."""
    items = []
    depth = 0
    # (how many lambdas we're in the parameters of)
    in_params = 0
    item_start = 0
    for match in display_token_regex.finditer(code):
        token = match.group()
        if token in open_chars:
            depth += 1
        elif token in close_chars:
            depth -= 1
        elif depth > 0:
            pass
        elif token == "lambda":
            in_params += 1
        elif token == ":" and in_params:
            in_params -= 1
        elif not in_params:
            items.append(code[item_start:match.start()])
            item_start = match.end()
    items.append(code[item_start:])
    return items


comp_for_regex = lazy_regex(r"\bfor\b")


def is_tuple_display(code):
    """Whether the given (compiled) expression is just a tuple display in parentheses."""
    if not code.startswith("(") or split_at_top_level(code, "", start=1, stop_at=close_chars)[1] != len(code) - 1:
        return False
    inside = code[1:-1]
    return not inside.strip() or len(split_display(inside)) > 1 and not find_at_top_level(comp_for_regex, inside)


# what a dict display or comprehension compiles to on targets without PEP 448, and an implicit lambda to (see implicit_lambdef_handle)
display_func_regex = lazy_regex(r"(?:_coconut_mk_dict|_coconut\.iter|_coconut_implicit_lambda)(?=\()")


def stored_exprs(code):
    """Get the compiled expressions that the given one stores if it's a tuple, list, set, or dict display or a comprehension,
    including in others inside of it, or otherwise just the expression itself, each along with the names that any comprehensions
    in the given expression that it's inside of might bind. What's unpacked (with a star) isn't stored, only what's in it is."""
    code = code.strip()
    star = "*" if code.startswith("*") else ""
    code = strip_enclosing_parens(code.lstrip("*"))
    for_loc = next((loc for kwd, _, loc in find_comp_clauses(code)[0] if kwd == "for"), None)
    if for_loc is not None:
        bound_names = frozenset(comp_target_names(code))
        return [
            (stored_code, inner_bound_names | bound_names)
            for item in split_display(code[:for_loc])
            for stored_code, inner_bound_names in stored_exprs(item)
        ]
    items = split_display(code)
    if len(items) == 1:
        just_code = [] if star else [(code, frozenset())]
        if is_lambda_expr(code):
            return just_code
        ternary = split_ternary_once(code)
        if isinstance(ternary, tuple):
            if_true, cond, if_false = ternary
            return ([] if cond == "TYPE_CHECKING" else stored_exprs(star + if_true)) + stored_exprs(star + if_false)
        func_match = display_func_regex.match(code)
        if func_match:
            code = code[func_match.end():]
        # (get what's inside of the brackets if they enclose all of what's left of the expression)
        if not func_match and code[:1] not in ("[", "{") or split_at_top_level(code, "", start=1, stop_at=close_chars)[1] != len(code) - 1:
            return just_code
        items = [code[1:-1]]
    return [stored for item in items for stored in stored_exprs(item)]


# a call of a (possibly parenthesized or dotted) name, if the brackets around its arguments match, an argument passed by keyword,
#  and what's just a lambda
name_call_regex = lazy_regex(r"(\()?([^\W\d]\w*(?:\.[^\W\d]\w*)*)(?(1)\))(\(.*\))\Z", re.U | re.S)
kwd_arg_regex = lazy_regex(r"\w+[ \t]*=(?!=)", re.U)
lambda_start_regex = lazy_regex(r"(?:_coconut_implicit_lambda\()?lambda\b")


def split_name_call(code):
    """If the given compiled expression is just a call of a name, get (the name, the arguments of the call, without the names of
    those that are passed by keyword), or else (None, [])."""
    call_match = name_call_regex.match(strip_enclosing_parens(code.strip()))
    if call_match is None:
        return None, []
    _, name, call_args = call_match.groups()
    if split_at_top_level(call_args, "", start=1, stop_at=close_chars)[1] != len(call_args) - 1:
        return None, []
    return name, [strip_enclosing_parens(kwd_arg_regex.sub("", arg.strip(), count=1)) for arg in split_display(call_args[1:-1])]


def lambdas_in_name_call(code):
    """If the given compiled expression is just a call of a name, get (the name, the lambdas that are arguments of the call
    themselves), or else (None, [])."""
    name, args = split_name_call(code)
    return name, [
        stored_code for arg in args if lambda_start_regex.match(arg)
        for stored_code, _ in stored_exprs(arg) if is_lambda_expr(stored_code)
    ]


# what the calls of functions that make a function out of the functions that they're given, and only call them once it's called,
#  compile to
func_maker_regex = lazy_regex(r"(?:_coconut_(?:\w+_compose|(?:lambda_|complex_)?partial)|(?:functools\.)?partial)\Z")


def kept_exprs(code):
    """Get the compiled expressions that what the given one evaluates to keeps, without having called them: those that it stores
    (see stored_exprs), and, for any of those that's a composition, a partial, or a call of one of the built-ins that keep what
    they're given (such as map, which only calls its function once it's iterated over), what that was given.
    Gives (the expression, the names that comprehensions around it might bind, the names of what keeps it, outermost first, which
    are only right if they're really those of the built-ins, or empty if it's just stored) for each."""
    kept = []
    for stored_code, bound_names in stored_exprs(code):
        name, args = split_name_call(stored_code)
        if name is None or name not in lazy_iter_builtins + func_making_builtins and func_maker_regex.match(name) is None:
            kept.append((stored_code, bound_names, ()))
            continue
        for arg in args:
            for kept_code, inner_bound_names, keepers in kept_exprs(arg):
                kept.append((kept_code, bound_names | inner_bound_names, (name,) + keepers))
    return kept


def enclosing_comp_start(code, loc):
    """Find the opening bracket of the innermost comprehension in the given compiled code that the given index in the code is
    in the scope of, which its first iterable isn't, or None if there isn't one."""
    depth = 0
    for i in range(loc - 1, -1, -1):
        if code[i] in close_chars:
            depth += 1
        elif code[i] in open_chars:
            depth -= 1
            if depth < 0:
                depth = 0
                inside = code[i + 1:split_at_top_level(code, "", start=i + 1, stop_at=close_chars)[1]]
                own_clauses = find_comp_clauses(inside)[0]
                if any(kwd == "for" for kwd, _, _ in own_clauses):
                    iter_start, iter_end = find_first_comp_iterable(own_clauses, inside)
                    if not iter_start <= loc - (i + 1) < iter_end:
                        return i
                loc = i
    return None


def get_comp_async_kind(comp):
    """Determine whether the comprehension with the given (compiled) element and clauses is asynchronous because of an await or
    async for of its own ("own"), only because of an asynchronous comprehension in it ("nested"), which makes it asynchronous
    on Python 3.11+ but is an error before that, or not at all (None).

    A generator expression in it with an await or async for of its own is an asynchronous generator on any version, which
    doesn't make what it's in asynchronous. (Lambdas can't have an await or async for outside of one of those.)"""
    kind = None
    code = "[" + comp + "]"
    for match in async_or_await_regex.finditer(code):
        start = enclosing_comp_start(code, match.start())
        if start == 0:
            return "own"
        elif start is not None and code[start] != "(" and enclosing_comp_start(code, start) == 0:
            kind = "nested"
    return kind


# {(seps, stop_at): the regex for any character that matters to split_at_top_level when it's given those}
split_at_regexes = {}


def split_at_top_level(text, seps, start=0, stop_at=None):
    """Split text (from start) at the given separators where they're not inside any brackets.
    Stops at the first stop_at character not inside any brackets (or the end), returning (parts, index of stop)."""
    regex = split_at_regexes.get((seps, stop_at))
    if regex is None:
        regex = split_at_regexes[seps, stop_at] = re.compile("[" + re.escape("([{)]}" + "".join(seps) + (stop_at or "")) + "]")
    parts = []
    depth = 0
    part_start = start
    for match in regex.finditer(text, start):
        c = match.group()
        if depth == 0 and stop_at is not None and c in stop_at:
            end = match.start()
            break
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c in seps:
            parts.append(text[part_start:match.start()])
            part_start = match.end()
    else:
        end = max(start, len(text))
    parts.append(text[part_start:end])
    return parts, end


def replace_spans(text, replacements):
    """Replace each of the given (start, end, what to replace it with) in text, starting from the last one."""
    parts = []
    parts_start = len(text)
    for start, end, replacement in sorted(replacements, reverse=True):
        # (this is in what was already replaced)
        if end > parts_start:
            text = text[:parts_start] + "".join(reversed(parts))
            parts = []
            parts_start = len(text)
        parts += [text[end:parts_start], replacement]
        parts_start = start
    parts.append(text[:parts_start])
    return "".join(reversed(parts))


def find_top_level_assign(text):
    """Find the index of the first = in text that's an assignment (not ==, <=, etc.) and not inside any brackets, or -1."""
    if "=" not in text:
        return -1
    depth = 0
    for i, c in enumerate(text):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif (
            depth == 0
            and c == "="
            and text[i + 1:i + 2] != "="
            and (i == 0 or text[i - 1] not in "=<>!:")
        ):
            return i
    return -1


def split_named_def_annotations(def_stmt):
    """Get the (compiled) text of the parameter and return annotations of the given (compiled) def statement,
    each along with the name that __annotations__ would have it under."""
    # find the parameter list, skipping over any type parameters
    _, params_start = split_at_top_level(def_stmt, (), stop_at="(")
    if params_start >= len(def_stmt):
        return []
    params, params_end = split_at_top_level(def_stmt, ",", start=params_start + 1, stop_at=")")
    annotations = []
    for param in params:
        param_match = re.match(r"\s*\**\s*(\w+)\s*:", param, re.U)
        if param_match:
            annotation = param[param_match.end():]
            assign_index = find_top_level_assign(annotation)
            if assign_index != -1:
                annotation = annotation[:assign_index]
            annotations.append((param_match.group(1), annotation))
    rest = def_stmt[params_end + 1:].lstrip()
    if rest.startswith("->"):
        (return_annotation,), _ = split_at_top_level(rest, (), start=len("->"), stop_at=":")
        annotations.append(("return", return_annotation))
    return annotations


def split_def_annotations(def_stmt):
    """Get the (compiled) text of the parameter and return annotations of the given (compiled) def statement."""
    return [annotation for _, annotation in split_named_def_annotations(def_stmt)]


def get_annotation_names(annotation, private_attrs=False):
    """Get the names that the given annotation (as Python source) looks up in its scope, as well as, if private_attrs, the
    private attributes that it uses, each with a dot before it (as in A.__attr, which gets the name .__attr)."""
    return list(find_annotation_names(annotation, private_attrs))


# (the same few annotations usually get used many times)
@memoize(512)
def find_annotation_names(annotation, private_attrs):
    """get_annotation_names, but returns a tuple."""
    import io
    import keyword
    import tokenize
    # (on Python 2, unwrapping a string annotation gives a byte string, but io.StringIO needs unicode)
    if not isinstance(annotation, str):
        annotation = annotation.decode("utf-8")
    try:
        tokens = [
            tok for tok in tokenize.generate_tokens(io.StringIO(annotation.strip()).readline)
            if tok[0] not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER)
        ]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return ()
    names = []
    for i, tok in enumerate(tokens):
        if (
            tok[0] == tokenize.NAME
            # (None, True, and False aren't keywords on Python 2)
            and not keyword.iskeyword(tok[1])
            and tok[1] not in ("None", "True", "False")
            # keyword arguments
            and not (i + 1 < len(tokens) and tokens[i + 1][1] == "=")
        ):
            is_attr = i > 0 and tokens[i - 1][1] == "."
            name = "." + tok[1] if is_attr else tok[1]
            if (not is_attr or private_attrs and is_private_name(tok[1])) and name not in names:
                names.append(name)
    return tuple(names)


def replace_names(code, replacements):
    """Replace names, other than in attributes, in the given (compiled) code. replacements is [(name, what to replace it with), ...]."""
    for name, replacement in replacements:
        code = compile_regex(r"(?<![\w.])" + re.escape(name) + r"(?!\w)").sub(lambda match: replacement, code)
    return code


def is_private_name(name):
    """Whether Python mangles the given name in a class body."""
    return name.startswith("__") and not name.endswith("__")


def mangle_private_names(dotted_name, cls_name):
    """Get what Python mangles the private names in the given (possibly dotted) name to in the class with the given name."""
    cls_name = cls_name.lstrip("_")
    if not cls_name:
        return dotted_name
    return ".".join("_" + cls_name + name if is_private_name(name) else name for name in dotted_name.split("."))


def mangled_private_attrs(dotted_name):
    """Get the given dotted name of something in the body of a class with the names in it that Python mangles as what it
    mangles them to (other than the first name, which isn't in a class)."""
    parts = dotted_name.split(".")
    return ".".join(parts[:1] + [
        mangle_private_names(name, cls_name)
        for cls_name, name in zip(parts, parts[1:])
    ])


def add_stmt_to_end_of_block(block, stmt):
    """Add the given statement to the end of the given (compiled) indented block."""
    end_index = block.rfind(closeindent)
    internal_assert(end_index != -1, "invalid block", block)
    before_end = block[:end_index]
    if not before_end.endswith("\n"):
        before_end += "\n"
    return before_end + stmt + "\n" + block[end_index:]


def is_same_bracket_level(original, loc1, loc2):
    """Check if loc2 is inside the same brackets as loc1 (and not nested any deeper), e.g. two type parameters in the same list."""
    depth = 0
    for c in original[loc1:loc2]:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def import_stmt_end(original, start):
    """Find the end of the import statement that start is in: the first semicolon or newline after start outside
    parentheses, not after a backslash (strings and comments are placeholders, so the parentheses can just be counted)."""
    depth = 0
    for i in range(start, len(original)):
        c = original[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth <= 0 and (c == ";" or c == "\n" and original[i - 1] != "\\"):
            return i
    return len(original)


# the (strg, loc, line number of loc) of the last call to lineno
last_lineno = (None, 0, 1)


class InnerText(str):
    """The text of code that's inside of a string in other code, such as an expression in an f-string, which knows where in
    that code the string is."""

    def __new__(cls, text, outer_original, outer_loc):
        self = super(InnerText, cls).__new__(cls, text)
        self.outer_original = outer_original
        self.outer_loc = outer_loc
        return self


class LocatedToken(str):
    """A token that knows where in the original it is, for what can only be checked once more than it has been parsed."""

    def __new__(cls, text, loc):
        self = super(LocatedToken, cls).__new__(cls, text)
        self.loc = loc
        return self

    def __reduce__(self):
        # (since tokens can be pickled as part of the parse cache)
        return (self.__class__, (str(self), self.loc))


def iter_strings(tokens):
    """Iterate over all the strings in the given (possibly nested) tokens."""
    if isinstance(tokens, str):
        yield tokens
    elif tokens is not None:
        for tok in tokens:
            for string in iter_strings(tok):
                yield string


def inner_text_key(original):
    """Get a hashable object that tells the given text apart from any other that's in a different place in the same source."""
    if not isinstance(original, InnerText):
        return None
    return (str(original), original.outer_loc, inner_text_key(original.outer_original))


def outer_text(original, loc):
    """Get the (original, loc) outside of any strings that the given one is in."""
    while isinstance(original, InnerText):
        original, loc = original.outer_original, original.outer_loc
    return original, loc


def lineno(loc, strg):
    """Version of PyParsing's lineno that, if it's given the same strg as last time, only counts the lines between loc and
    the last loc, since counting them from the start every time takes a long time in a long file. For code that's in
    a string, this is the line that the string is on."""
    global last_lineno
    if isinstance(strg, InnerText):
        strg, loc = outer_text(strg, loc)
    last_strg, last_loc, ln = last_lineno
    if strg is not last_strg or loc < 0:
        ln = _lineno(loc, strg)
    elif loc >= last_loc:
        ln += strg.count("\n", last_loc, loc)
    else:
        ln -= strg.count("\n", loc, last_loc)
    if loc >= 0:
        last_lineno = (strg, loc, ln)
    return ln


def same_line(original, loc1, loc2):
    """Check if two locations are on the same line in the original string."""
    return lineno(loc1, original) == lineno(loc2, original)


class AssociativeFlattener(ast.NodeTransformer):
    """Flatten nested uses of associative operations in compiled code (and, or, function composition,
    and :: chains), so that code that only differs in how those are grouped compares equal."""
    zero_dump = ast.dump(ast.parse("0", mode="eval").body)
    false_dump = ast.dump(ast.parse("False", mode="eval").body)

    @staticmethod
    def is_call_to(node, func_name):
        """Whether node is a call to the function with the given name with at least one positional argument."""
        return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == func_name and bool(node.args)

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        values = []
        for value in node.values:
            if isinstance(value, ast.BoolOp) and type(value.op) is type(node.op):
                values.extend(value.values)
            else:
                values.append(value)
        node.values = values
        return node

    def chain_thunks(self, node):
        """Get the list of thunks in the given :: chain, or None if it isn't one."""
        if not self.is_call_to(node, "_coconut_chain"):
            return None
        reiterable = node.args[0]
        if not self.is_call_to(reiterable, "_coconut_lazy_list") or not isinstance(reiterable.args[0], ast.GeneratorExp):
            return None
        generators = reiterable.args[0].generators
        if len(generators) != 1 or not isinstance(generators[0].iter, ast.Tuple):
            return None
        return generators[0].iter.elts

    def visit_Call(self, node):
        self.generic_visit(node)
        # function composition: _coconut_base_compose(f, (g, stars, none_aware), ...)
        if self.is_call_to(node, "_coconut_base_compose"):
            first = node.args[0]
            # (backward composition nests in the first position)
            args = list(first.args) if self.is_call_to(first, "_coconut_base_compose") else [first]
            for arg in node.args[1:]:
                if (
                    isinstance(arg, ast.Tuple)
                    and len(arg.elts) == 3
                    and self.is_call_to(arg.elts[0], "_coconut_base_compose")
                    and ast.dump(arg.elts[1]) == self.zero_dump
                    and ast.dump(arg.elts[2]) == self.false_dump
                ):
                    inner_args = arg.elts[0].args
                    args.append(ast.Tuple(elts=[inner_args[0], arg.elts[1], arg.elts[2]], ctx=ast.Load()))
                    args.extend(inner_args[1:])
                else:
                    args.append(arg)
            node.args = args
        # :: chains: _coconut_chain(_coconut_lazy_list(_coconut_func() for _coconut_func in (thunk, ...)))
        thunks = self.chain_thunks(node)
        if thunks is not None:
            new_thunks = []
            for thunk in thunks:
                inner_thunks = self.chain_thunks(thunk.body) if isinstance(thunk, ast.Lambda) else None
                if inner_thunks is None:
                    new_thunks.append(thunk)
                else:
                    new_thunks.extend(inner_thunks)
            thunks[:] = new_thunks
        return node


def is_atomic_source(code):
    """Determine whether the given (preprocessed) Coconut code is definitely a single atom
    (a name, number, string, or bracketed expression, plus any attribute accesses, calls, and
    subscripts), such that no operator could bind more tightly to part of it."""
    depth = 0
    for c in code.strip():
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and not (c.isalnum() or c in "_.$" + strwrapper + unwrapper):
            return False
    return True


# the tokens of (preprocessed) Coconut type annotations, for TypeSyntaxConverter (with any run of operator
#  characters, as in '->' or '==', as one token, and whitespace and comments skipped)
type_token_regex = lazy_regex(
    r"(?P<skip>[ \t\f\r\n" + openindent + closeindent + r"]+|#\d+" + unwrapper + r")"
    + r"|(?P<str>" + strwrapper + r"\d+" + unwrapper + r")"
    + r"|(?P<name>[^\W\d]\w*)"
    + r"|(?P<number>\.?\d[\w.]*)"
    + r"|(?P<open>[(\[{])"
    + r"|(?P<close>[)\]}])"
    + r"|(?P<sep>[,;])"
    + r"|(?P<op>[-+*/%@&|^~<>=!:?$.]+)"
    + r"|(?P<other>.)",
    re.U,
)


def tokenize_type(code):
    """Tokenize the given (preprocessed) Coconut type annotation code into (kind, text, start, end) tuples."""
    return [
        (match.lastgroup, match.group(), match.start(), match.end())
        for match in type_token_regex.finditer(code)
        if match.lastgroup != "skip"
    ]


def match_type_brackets(tokens):
    """Get a dict from the index of each opening bracket in tokens to the index of the bracket that closes it
    (leaving out brackets that aren't closed by the matching kind of bracket)."""
    matches = {}
    stack = []
    for i, (kind, text, _, _) in enumerate(tokens):
        if kind == "open":
            stack.append(i)
        elif kind == "close":
            if not stack:
                continue
            open_i = stack.pop()
            if close_char_for(tokens[open_i][1]) == text:
                matches[open_i] = i
    return matches


def type_atom_end(tokens, matches, i):
    """Get the index after the atom (with any trailers) that starts at tokens[i], or None if it doesn't start one."""
    kind, text, _, _ = tokens[i]
    if kind in ("name", "number", "str") or (kind, text) == ("op", "..."):
        i += 1
    elif kind == "open" and i in matches:
        i = matches[i] + 1
    else:
        return None
    while i < len(tokens):
        kind, text, _, _ = tokens[i]
        if (kind, text) == ("op", ".") and i + 1 < len(tokens) and tokens[i + 1][0] == "name":
            i += 2
        elif kind == "open" and text in "([" and i in matches:
            i = matches[i] + 1
        elif (kind, text) == ("op", "?"):
            i += 1
        elif (kind, text) == ("op", "$") and i + 1 < len(tokens) and tokens[i + 1][1] == "[" and i + 1 in matches:
            i = matches[i + 1] + 1
        else:
            break
    return i


def type_precedence(code):
    """Get how tightly the given (preprocessed) Coconut type binds: "atom" for an atom with any trailers (as in 'int',
    'List[int]', 'int?', or '(int -> str)'), "or" for a union of those (as in 'int | str'), and "test" for anything
    else (as in 'int -> str', or anything else that might not bind tightly enough to be in a union)."""
    tokens = tokenize_type(code)
    matches = match_type_brackets(tokens)
    num_parts = 0
    i = 0
    while True:
        if i >= len(tokens):
            return "test"
        i = type_atom_end(tokens, matches, i)
        if i is None:
            return "test"
        num_parts += 1
        if i == len(tokens):
            return "atom" if num_parts == 1 else "or"
        if tokens[i][:2] != ("op", "|"):
            return "test"
        i += 1


def paren_type_for(code, precedences):
    """Parenthesize the given (preprocessed) Coconut type unless its precedence is one of the given ones."""
    return code if type_precedence(code) in precedences else "(" + code + ")"


class TypeSyntaxConverter(object):
    """Converts the forms of typing (and collections.abc) that Coconut has its own type annotation syntax for, as in
    'Optional[int]', into that syntax, as in 'int?', in (preprocessed) Coconut code.

    resolve is called with the dotted name in front of a subscript, as in 'typing.Optional', and returns which form
    it refers to (a value of coconut_type_syntax_forms) or None."""
    # (what can come before and after any type in a type annotation without binding more tightly to part of it, as in
    #  'x: <type> = ...', 'def f() -> <type>:', 'List[<type>, ...]', '(<type>; ...)', or 'T <: <type>')
    safe_before = (("open", "("), ("open", "["), ("sep", ","), ("sep", ";"), ("op", ":"), ("op", "->"), ("op", "="), ("op", "<:"))
    safe_after = (("close", ")"), ("close", "]"), ("sep", ","), ("sep", ";"), ("op", ":"), ("op", "="))
    # (what can come after a type that binds more tightly to part of it, for a type expression, as in 'type <type> if ...', which
    #  can have any ordinary code after it)
    unsafe_after_type_expr = (("op", "|"), ("op", "?"), ("open", "["), ("op", "$"), ("op", "->"), ("op", "&:"))
    converted_forms = ("Callable", "Optional", "Union", "Tuple", "Sequence", "Iterable")

    def __init__(self, code, resolve):
        self.code = code
        self.resolve = resolve
        self.tokens = tokenize_type(code)
        self.matches = match_type_brackets(self.tokens)

    def token_index_at(self, loc):
        """Get the index of the token that starts at loc, or None."""
        for i, (_, _, start, _) in enumerate(self.tokens):
            if start == loc:
                return i
            if start > loc:
                break
        return None

    def form_at(self, i):
        """Get (form, open bracket index) for a subscripted dotted name starting at token i, or None."""
        if self.tokens[i][0] != "name" or i > 0 and self.tokens[i - 1][:2] == ("op", "."):
            return None
        parts = [self.tokens[i][1]]
        j = i + 1
        while j + 1 < len(self.tokens) and self.tokens[j][:2] == ("op", ".") and self.tokens[j + 1][0] == "name":
            parts.append(self.tokens[j + 1][1])
            j += 2
        if j >= len(self.tokens) or self.tokens[j][:2] != ("open", "[") or j not in self.matches:
            return None
        return self.resolve(".".join(parts)), j

    def elements(self, open_i):
        """Get the (start, stop) token indices of each comma-separated element in the brackets opened at open_i,
        or None if one is empty (except for a trailing comma)."""
        close_i = self.matches[open_i]
        elems = []
        start = i = open_i + 1
        while i < close_i:
            if self.tokens[i][:2] == ("sep", ","):
                elems.append((start, i))
                start = i + 1
            elif i in self.matches:
                i = self.matches[i]
            i += 1
        if start < close_i:
            elems.append((start, close_i))
        if any(start == stop for start, stop in elems):
            return None
        return elems

    def is_only(self, start, stop, kind, text=None):
        """Whether the tokens from start to stop are just one token of the given kind (and text)."""
        return stop == start + 1 and self.tokens[start][0] == kind and (text is None or self.tokens[start][1] == text)

    def is_starred(self, start):
        """Whether the element at start is starred, as in '*Ts'."""
        return self.tokens[start][:2] in (("op", "*"), ("op", "**"))

    def convert_range(self, start, stop):
        """Get the code of the tokens from start to stop with the forms in it converted."""
        out = []
        last = self.tokens[start][2]
        i = start
        while i < stop:
            converted = self.convert_form_at(i, start, stop)
            if converted is None:
                i += 1
            else:
                new_code, end_i = converted
                out.append(self.code[last:self.tokens[i][2]] + new_code)
                last = self.tokens[end_i - 1][3]
                i = end_i
        out.append(self.code[last:self.tokens[stop - 1][3]])
        return "".join(out)

    def convert_form_at(self, i, start=0, stop=None):
        """Convert the form starting at token i (in the tokens from start to stop, which is what it's checked against
        to see whether it needs parentheses), returning (new code, index of the token after it) or None."""
        if stop is None:
            stop = len(self.tokens)
        found = self.form_at(i)
        if found is None:
            return None
        form, open_i = found
        close_i = self.matches[open_i]
        if form not in self.converted_forms or close_i >= stop:
            return None
        converted = self.convert_form(form, open_i)
        if converted is None:
            return None
        prec = type_precedence(converted)
        if prec != "atom":
            before = self.tokens[i - 1][:2] if i > start else None
            after = self.tokens[close_i + 1][:2] if close_i + 1 < stop else None
            or_op = ("op", "|") if prec == "or" else None
            in_type_expr = before == ("name", "type")
            if (
                not (before is None or in_type_expr or before in self.safe_before or before == or_op)
                or not (after is None or after in self.safe_after or after == or_op or in_type_expr and after not in self.unsafe_after_type_expr)
            ):
                converted = "(" + converted + ")"
        return converted, close_i + 1

    def convert_form(self, form, open_i):
        """Convert the given form subscripted at open_i, or return None if it has no Coconut type syntax."""
        elems = self.elements(open_i)
        if not elems:
            return None
        if form == "Callable":
            return self.convert_callable(elems)
        if any(self.is_starred(start) or self.is_only(start, stop, "op", "...") for start, stop in elems):
            return None
        args = [self.convert_range(start, stop) for start, stop in elems]
        if form in ("Optional", "Sequence", "Iterable"):
            if len(args) != 1:
                return None
            return paren_type_for(args[0], ("atom",)) + {"Optional": "?", "Sequence": "[]", "Iterable": "$[]"}[form]
        if form == "Union":
            # (a string can't be in a '|' at runtime, as in '"Node" | None', which Union[...] is fine with)
            if len(args) < 2 or any(self.is_only(start, stop, "str") for start, stop in elems):
                return None
            return " | ".join(paren_type_for(arg, ("atom", "or")) for arg in args)
        if form == "Tuple":
            # (Tuple[()] is the empty tuple)
            if args == ["()"]:
                return "(;)"
            return "(" + "; ".join(args) + (";" if len(args) == 1 else "") + ")"
        return None

    def convert_callable(self, elems):
        """Convert Callable[<params>, <ret>], as in Callable[[int], str] to 'int -> str', or return None."""
        if len(elems) != 2:
            return None
        (params_start, params_stop), (ret_start, ret_stop) = elems
        ret = self.convert_range(ret_start, ret_stop)
        params_tok = self.tokens[params_start]
        # Callable[..., <ret>]
        if self.is_only(params_start, params_stop, "op", "..."):
            return "-> " + ret
        # Callable[<ParamSpec>, <ret>]
        if self.is_only(params_start, params_stop, "name"):
            return "(**" + params_tok[1] + ") -> " + ret
        # Callable[[<args>], <ret>]
        if params_tok[:2] == ("open", "[") and self.matches.get(params_start) == params_stop - 1:
            param_elems = self.elements(params_start)
            paramspec = None
        # Callable[Concatenate[<args>, <ParamSpec>], <ret>]
        else:
            found = self.form_at(params_start)
            if found is None or found[0] != "Concatenate" or self.matches[found[1]] != params_stop - 1:
                return None
            param_elems = self.elements(found[1])
            if not param_elems or not self.is_only(param_elems[-1][0], param_elems[-1][1], "name"):
                return None
            paramspec = self.tokens[param_elems.pop()[0]][1]
        if param_elems is None or any(self.is_starred(start) or self.is_only(start, stop, "op", "...") for start, stop in param_elems):
            return None
        params = [self.convert_range(start, stop) for start, stop in param_elems]
        if paramspec is not None:
            params.append("**" + paramspec)
        # ('() -> int' has no parameters, and () isn't a type anyway)
        elif params == ["()"]:
            return None
        elif len(params) == 1 and type_precedence(params[0]) == "atom":
            return params[0] + " -> " + ret
        return "(" + ", ".join(params) + ") -> " + ret


# -----------------------------------------------------------------------------------------------------------------------
# EXTRAS:
# -----------------------------------------------------------------------------------------------------------------------


class FixPytestNames(ast.NodeTransformer):
    """Renames invalid names added by pytest assert rewriting."""

    def fix_name(self, name):
        """Make the given pytest name a valid but non-colliding identifier."""
        return name.replace("@", reserved_prefix + "_pytest_")

    def visit_Name(self, node):
        """Special method to visit ast.Names."""
        node.id = self.fix_name(node.id)
        return node

    def visit_alias(self, node):
        """Special method to visit ast.aliases."""
        node.asname = self.fix_name(node.asname)
        return node


def is_literal_code(code):
    """Determine whether the given Python expression is just a literal (or a tuple, list, dict, or set of them), such that it
    doesn't matter where it's evaluated."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ast.literal_eval(code)
    except Exception:
        return False
    # (Python 3.9+ also accepts set() as a literal, but set is a name like any other)
    return not names_in_code(code)


def is_inert_node(node, is_operand=False):
    """Determine whether evaluating the given ast node can't do anything other than make its value, which is to say that it's a
    literal, a name, a lambda, a list, tuple, set, or dict display of such things, or an operator applied to literals and
    displays (is_operand), rather than to names, whose types could make it do anything."""
    kind = type(node).__name__
    if kind in ("Constant", "Num", "Str", "Bytes", "NameConstant", "Ellipsis"):
        return True
    elif kind == "Name":
        return not is_operand
    elif kind == "Lambda":
        return not is_operand and all(is_inert_node(default) for default in node.args.defaults + getattr(node.args, "kw_defaults", []) if default is not None)
    elif kind in ("List", "Tuple", "Set"):
        return all(is_inert_node(elt) for elt in node.elts)
    elif kind == "Dict":
        # (the key of a ** is None)
        return all(key is not None and is_inert_node(key) for key in node.keys) and all(is_inert_node(value) for value in node.values)
    elif kind == "UnaryOp":
        return not isinstance(node.op, ast.Not) and is_inert_node(node.operand, is_operand=True)
    elif kind == "BinOp":
        # (not those that raise a ZeroDivisionError, as in 1 / 0, which is how some code raises one)
        return isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)) and is_inert_node(node.left, is_operand=True) and is_inert_node(node.right, is_operand=True)
    # (what Coconut compiles lambdas without parameters to)
    elif kind == "Call":
        return isinstance(node.func, ast.Name) and node.func.id == "_coconut_implicit_lambda" and all(is_inert_node(arg) for arg in node.args)
    else:
        return False


def inert_expr_kind(code):
    """Get "string", "placeholder" (for ... and None), "name", or "expression" for what the given Python expression is if
    evaluating it can't do anything other than make its value (see is_inert_node), or None if it could or can't be parsed."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            node = ast.parse(code, mode="eval").body
    except Exception:
        return None
    if not is_inert_node(node):
        return None
    kind = type(node).__name__
    value = getattr(node, "value", None)
    if kind in ("Str", "Bytes") or kind == "Constant" and isinstance(value, (str, bytes)):
        return "string"
    # (None is a Name on Python 2)
    elif kind == "Ellipsis" or kind in ("Constant", "NameConstant") and value in (None, Ellipsis) or getattr(node, "id", None) == "None":
        return "placeholder"
    else:
        return "name" if kind == "Name" else "expression"


def computed_value_names(code):
    """If the given Python expression just computes something from other values, as in 'x + 1', 'x == y', or an f-string, such that
    there's no use for it if its value is thrown away (other than to see if it raises an error), get the names in it, else None."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            node = ast.parse(code, mode="eval").body
    except Exception:
        return None
    # (not the operators that some libraries use as statements, as in 'first_task >> second_task')
    if not (
        isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow))
        or isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.USub))
        or isinstance(node, ast.Compare)
        or type(node).__name__ == "JoinedStr"
    ):
        return None
    # (dividing by zero does something: it raises an error)
    divisor = node.right if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) else None
    if (divisor.value if hasattr(divisor, "value") else getattr(divisor, "n", None)) == 0:
        return None
    # (looking for something in what isn't one of the function's parameters could do something, as when it's deprecated)
    used = node.comparators[-1] if isinstance(node, ast.Compare) and isinstance(node.ops[-1], (ast.In, ast.NotIn)) else node
    return set(child.id for child in ast.walk(used) if isinstance(child, ast.Name))


def is_constant_code(code):
    """Determine whether the given Python expression is just an immutable literal, such that it's the same every time it's evaluated."""
    if not is_literal_code(code):
        return False
    try:
        hash(ast.literal_eval(code))
    except TypeError:
        return False
    return True


def names_in_code(code):
    """Get the names that the given Python code refers to or assigns to, or None if it can't be parsed."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    return set(node.id for node in ast.walk(tree) if isinstance(node, ast.Name))


def pytest_rewrite_asserts(code, module_name=reserved_prefix + "_pytest_module"):
    """Uses pytest to rewrite the assert statements in the given code."""
    from _pytest.assertion.rewrite import rewrite_asserts  # hidden since it's not always available

    module_name = module_name.encode("utf-8")
    tree = ast.parse(code)
    rewrite_asserts(tree, module_name)
    fixed_tree = ast.fix_missing_locations(FixPytestNames().visit(tree))
    return ast.unparse(fixed_tree)


@contextmanager
def adaptive_manager(original, loc, item, reparse=False):
    """Manage the use of MatchFirst.setAdaptiveMode."""
    if reparse:
        cleared_cache = clear_packrat_cache()
        if cleared_cache is not True:
            item.include_in_packrat_context = True
        MatchFirst.setAdaptiveMode(False, usage_weight=10)
        try:
            yield
        finally:
            MatchFirst.setAdaptiveMode(False, usage_weight=1)
            if cleared_cache is not True:
                item.include_in_packrat_context = False
    else:
        MatchFirst.setAdaptiveMode(True)
        try:
            yield
        except Exception as exc:
            if DEVELOP:
                logger.log("reparsing due to:", exc)
                logger.record_stat("adaptive", False)
        else:
            if DEVELOP:
                logger.record_stat("adaptive", True)
        finally:
            MatchFirst.setAdaptiveMode(False)
