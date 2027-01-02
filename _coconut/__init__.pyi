# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: MyPy stub file for __coconut__._coconut.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

import sys
import typing as _t
from typing_extensions import Literal as _Literal, ParamSpec as _ParamSpec, TypeVar as _TypeVar

import collections as _collections
import enum as _enum
import copy as _copy
import functools as _functools
import types as _types
import itertools as _itertools
import operator as _operator
import threading as _threading
import os as _os
import warnings as _warnings
import contextlib as _contextlib
import traceback as _traceback
import weakref as _weakref
import time as _time
import multiprocessing as _multiprocessing
import pickle as _pickle
import inspect as _inspect
import array as _array
from multiprocessing import dummy as _multiprocessing_dummy

if sys.version_info >= (3,):
    import builtins as _builtins
else:
    import __builtin__ as _builtins

if sys.version_info >= (3,):
    import copyreg as _copyreg
else:
    import copy_reg as _copyreg

if sys.version_info >= (3,):
    from itertools import zip_longest as _zip_longest
else:
    from itertools import izip_longest as _zip_longest

if sys.version_info < (3, 3):
    _abc = _collections
else:
    from collections import abc as _abc

if sys.version_info >= (3, 4):
    import asyncio as _asyncio
else:
    import trollius as _asyncio  # type: ignore

# (async_generator has no type information, and the async functions it decorates look like coroutines rather than async generators)
_async_generator_P = _ParamSpec("_async_generator_P")
class _async_generator:
    @staticmethod
    def async_generator(coroutine_maker: _t.Callable[_async_generator_P, _t.Awaitable[_t.Any]]) -> _t.Callable[_async_generator_P, _t.AsyncGenerator[_t.Any, _t.Any]]: ...
    @staticmethod
    async def yield_(value: _t.Any = None) -> _t.Any: ...

# (the optional dependencies below only fail to import when they aren't installed, so their ignores are often unused)

if sys.version_info >= (3, 14):
    # (MyPy can be told to check for Python 3.14 when its own types for the standard library are too old to have this)
    import string.templatelib as _tstr  # type: ignore[import, unused-ignore]
else:
    # (what t-strings compile to here is the backport's Template)
    import tstr as _tstr  # type: ignore[import, unused-ignore]

try:
    import numpy as _numpy  # type: ignore[import, unused-ignore]
    import numpy.typing as _npt  # type: ignore[import, unused-ignore]
except ImportError:
    _numpy = ...
    _npt = ...
else:
    _abc.Sequence.register(_numpy.ndarray)

# -----------------------------------------------------------------------------------------------------------------------
# TYPING:
# -----------------------------------------------------------------------------------------------------------------------

if sys.version_info >= (3, 11):
    typing = _t
else:
    # (which has everything that typing does, and what the header backports to typing, such as Unpack)
    import typing_extensions as _typing_extensions
    typing = _typing_extensions
# (what the data types whose fields have types use, which at runtime is always from typing)
if sys.version_info >= (3, 11):
    from typing import NamedTuple as NamedTuple
else:
    from typing_extensions import NamedTuple as NamedTuple
# (what the classes that &: makes are decorated with, which at runtime only does anything if all of the protocols are runtime-checkable)
from typing_extensions import runtime_checkable as runtime_checkable
# (always false when the code runs; its type is what makes MyPy know that what's in an if on it always gets evaluated, even in
#  an expression (see show_only_to_type_checkers in coconut/compiler/nested_calls.py))
TYPE_CHECKING: _Literal[True] = ...
collections = _collections
copy = _copy
functools = _functools
types = _types
itertools = _itertools
from _coconut import operator as operator
threading = _threading
os = _os
warnings = _warnings
contextlib = _contextlib
traceback = _traceback
weakref = _weakref
time = _time
multiprocessing = _multiprocessing
inspect = _inspect
array = _array

multiprocessing_dummy = _multiprocessing_dummy

copyreg = _copyreg
asyncio = _asyncio
asyncio_Return = StopIteration
def asyncio_From(awaitable: _t.Any) -> _t.Any: ...
def asyncio_coroutine(func: _t.Callable[..., _t.Any]) -> _t.Callable[..., _t.Any]: ...
async_generator = _async_generator
tstr = _tstr
pickle = _pickle
if sys.version_info >= (2, 7):
    OrderedDict = collections.OrderedDict
else:
    OrderedDict = dict

# (what the names of the built-in exception groups are compiled to for targets below 3.11)
if sys.version_info >= (3, 11):
    from builtins import BaseExceptionGroup as BaseExceptionGroup
    from builtins import ExceptionGroup as ExceptionGroup
else:
    from exceptiongroup import BaseExceptionGroup as BaseExceptionGroup  # type: ignore[import, unused-ignore]
    from exceptiongroup import ExceptionGroup as ExceptionGroup  # type: ignore[import, unused-ignore]

external_packages: _t.Dict[str, _t.Any] = ...
def missing_package(
    err: _t.Optional[_builtins.BaseException],
    mod_name: _t.Optional[str] = None,
    needed_by: _t.Optional[str] = None,
    unneeded_ver: _t.Optional[_t.Tuple[int, ...]] = None,
) -> _builtins.BaseException: ...

abc = _abc
abc.Sequence.register(collections.deque)

numpy = _numpy
npt = _npt  # Fake, like typing

# only used in type comments in compiled code (which are never evaluated), so these don't exist at runtime
from typing_extensions import TypeGuard as TypeGuard
from typing_extensions import TypeIs as TypeIs
from typing_extensions import Self as _Self
# (likewise only used in code that only type checkers see, namely the type aliases that type statements define
#  below Python 3.12; typeshed only has typing.TypeAliasType on Python 3.12+)
from typing_extensions import TypeAliasType as TypeAliasType
# (which isn't always the same type as that of what a type statement makes)
if sys.version_info >= (3, 12):
    _TypeAlias = _t.Union[TypeAliasType, _t.TypeAliasType]
else:
    _TypeAlias = TypeAliasType
# (what makes the type aliases for type expressions, type <type>, which type checkers see as Annotated[<type>, ...]; the name has
#  to stay the same, since type checkers don't recognize Annotated under another name that a stub gives it)
from typing_extensions import Annotated as Annotated
# (what code that only type checkers see uses for a type expression whose attributes are used, as in '(type int).__value__')
type_alias: _TypeAlias
# (what the '|'s in a type annotation compile to below --target 3.10 where they might not be between types; see _coconut_type_or
#  in the header)
from typing import Union as Union
def type_or(__first: _t.Any, *rest: _t.Any) -> _t.Any: ...
class data_items:
    """What the classes that type checkers see the fields of generic data types as coming from have in addition
    to those fields, namely everything else that a NamedTuple has.

    Only used in code that only type checkers see, so it doesn't exist at runtime."""
    _fields: _t.ClassVar[_t.Tuple[str, ...]]
    _field_defaults: _t.ClassVar[_t.Dict[str, _t.Any]]
    @classmethod
    def _make(cls, iterable: _t.Iterable[_t.Any]) -> _Self: ...
    def _asdict(self) -> _t.Dict[str, _t.Any]: ...
    def _replace(self, **kwargs: _t.Any) -> _Self: ...
    def __replace__(self, **kwargs: _t.Any) -> _Self: ...
class data_fields(data_items):
    """The same, but for those data types that don't also have a data_pattern."""
    # (see _DataTypeWithBasePattern)
    @property
    def _coconut_matched_any(self) -> _Self: ...
_Tco_data_fields = _t.TypeVar("_Tco_data_fields", covariant=True)
class data_items_of(data_items, _t.Generic[_Tco_data_fields]):
    """The same as data_fields_of, but for those data types that also have a data_pattern."""
class data_fields_of(data_fields, data_items_of[_Tco_data_fields]):
    """What those classes have for data types with sequence methods of their own, which type checkers see as tuples of what those
    methods give instead of as the tuple of their fields, which is what this is generic in, for data patterns to use
    (MyPy also sees some of the variants of unions with a lot of them that way; see Compiler.data_mypy_item_type).

    Only used in code that only type checkers see, so it doesn't exist at runtime."""
_Tco_pattern_class = _t.TypeVar("_Tco_pattern_class", covariant=True)
_Tco_pattern_fields = _t.TypeVar("_Tco_pattern_fields", covariant=True)
class _DataTypeWithPattern(_t.Protocol[_Tco_pattern_class]):
    """What data types whose fields have narrower types in a pattern than as attributes (which is only Expected, whose result and
    error can each be None, but not when a pattern matches) look like to type checkers: _coconut_pattern_class is what patterns see
    the class as, and _coconut_pattern_fields the tuple of what its positional patterns match."""
    @property
    def _coconut_pattern_class(self) -> _Tco_pattern_class: ...
class _DataTypeWithPatternFields(_t.Protocol[_Tco_pattern_fields]):
    # (separate since an Expected only has this for other type checkers than MyPy)
    @property
    def _coconut_pattern_fields(self) -> _Tco_pattern_fields: ...
class data_pattern:
    """The base class of what MyPy sees patterns match generic data types as. That's a base class of the data type that isn't generic
    and that has the same fields, since MyPy sees matching a generic data type itself as matching it with Any for its type
    parameters, whatever they are in what's matched, but doesn't change the type of something that's always an instance.

    Only used in code that only MyPy sees, so it doesn't exist at runtime."""
    _coconut_is_data: bool
class data_with_pattern:
    """What the classes that MyPy sees the fields of those data types as coming from have in addition to their data_pattern.

    Only used in code that only MyPy sees, so it doesn't exist at runtime."""
    @property
    def _coconut_matched_as(self) -> _t.Callable[[_Self], None]: ...
_Tco_pattern = _t.TypeVar("_Tco_pattern", covariant=True)
_T_with_pattern = _t.TypeVar("_T_with_pattern")
class _DataTypeWithBasePattern(_t.Protocol[_T_with_pattern, _Tco_pattern]):
    """What those data types look like to MyPy (but not what their subclasses do, which can't use the same data_pattern: for those,
    _coconut_matched_as only takes instances of the subclass, but _coconut_matched_any is still an instance of the data type)."""
    # (the data type with Any for its type parameters, which patterns also bind names for all of what they match to, just as they do
    #  when they match the data type itself: MyPy sees data types as invariant, so if they bound them to the data type with its own
    #  type parameters, MyPy would reject valid code, such as returning a Some[T] as an Option[T | U])
    @property
    def _coconut_matched_any(self) -> _T_with_pattern: ...
    @property
    def _coconut_matched_as(self) -> _t.Callable[[_T_with_pattern], None]: ...
    @property
    def _coconut_data_pattern(self) -> _Tco_pattern: ...
class _DataTypeWithNamedPattern(_t.Protocol[_Tco_pattern]):
    """What data types that have a data_pattern with a _coconut_named_ version of each field for keyword patterns to match look like
    to MyPy (which is only Expected, for the same reason as in _DataTypeWithPattern)."""
    @property
    def _coconut_named_data_pattern(self) -> _Tco_pattern: ...
_T_pattern = _t.TypeVar("_T_pattern")
_T_instance = _t.TypeVar("_T_instance")
_T_unpacked = _t.TypeVar("_T_unpacked")
_T_tuple = _t.TypeVar("_T_tuple", bound=_t.Tuple[_t.Any, ...])
# (it's Any for a class that MyPy only sees as a data_fields_of since it has a base class that MyPy doesn't know anything about)
_T_fields_tuple = _TypeVar("_T_fields_tuple", default=_t.Any)
@_t.overload
def data_fields_tuple(item: data_items_of[_T_fields_tuple]) -> _T_fields_tuple:
    """What type checkers see a data pattern as getting the fields from, which, for most data types, is the data type itself."""
@_t.overload
def data_fields_tuple(item: _DataTypeWithPatternFields[_T_pattern]) -> _T_pattern: ...
@_t.overload
def data_fields_tuple(item: _T_instance) -> _T_instance: ...
class data_own:
    """The base classes that type checkers see before tuple in a data type that defines the methods of tuple with these names,
    such that its own can take and return anything (see data_ops).

    Only used in code that only type checkers see, so it doesn't exist at runtime."""
    class lt:
        __lt__: _t.Any
    class le:
        __le__: _t.Any
    class gt:
        __gt__: _t.Any
    class ge:
        __ge__: _t.Any
    class contains:
        # (in always gives a bool)
        def __contains__(self, item: _t.Any, /) -> bool: ...
    class getitem:
        __getitem__: _t.Any
    class reversed:
        __reversed__: _t.Any
    class count:
        count: _t.Any
    class index:
        index: _t.Any
class data_ops:
    """The base class that type checkers see before tuple in a data type whose body defines any of these operators: data
    types replace tuple's with ones that return NotImplemented, so their own can take and return anything. Pyright checks an
    override only against the first version of the method in each base class, so it accepts them; MyPy checks tuple's too, so
    it needs type: ignore comments (see Compiler.ignore_data_op_errs).

    Only used in code that only type checkers see, so it doesn't exist at runtime."""
    def __add__(self, *args: _t.Any, **kwargs: _t.Any) -> _t.Any: ...
    def __mul__(self, *args: _t.Any, **kwargs: _t.Any) -> _t.Any: ...
    def __rmul__(self, *args: _t.Any, **kwargs: _t.Any) -> _t.Any: ...
zip_longest = _zip_longest

numpy_modules: _t.Any = ...
xarray_modules: _t.Any = ...
pandas_modules: _t.Any = ...
jax_numpy_modules: _t.Any = ...

tee_type: _t.Any = ...
reiterables: _t.Any = ...
UserDict: _t.Any = ...
UserList: _t.Any = ...
fmappables: _t.Any = ...
mappings_from_dicts: _t.Any = ...
str_like_types: _t.Tuple[_t.Type[_t.Any], ...] = ...
class _MissingItem(_enum.Enum):
    MISSING = 0
# (a literal, so that type checkers narrow it away once it's been checked for)
missing_item: _Literal[_MissingItem.MISSING] = ...
_T_get_class = _t.TypeVar("_T_get_class")
def get_class(get_cell: _t.Callable[[], object], get_by_name: _t.Callable[[], _T_get_class]) -> _T_get_class: ...
_T_super_class = _t.TypeVar("_T_super_class")
def super_class(get_cell: _t.Callable[[], object], get_by_name: _t.Callable[[], _t.Type[_T_super_class]]) -> _t.Type[_T_super_class]: ...
def super_obj(obj: _t.Any, get_cls: _t.Callable[[], _t.Type[_T_super_class]]) -> _T_super_class: ...
class union_base:
    """Base class of the base classes of all unions."""
class union_variant:
    """Base class of all union variants."""
# (what makes type checkers look at a type before something else, which only code that only type checkers see uses, so this doesn't
#  exist at runtime; see Compiler.recursive_union_types)
_T_type_first = _t.TypeVar("_T_type_first")
class type_first(_t.Generic[_T_type_first]): ...
def union_variant_bases(from_bases: _t.Tuple[_t.Any, ...], *own_bases: _t.Any) -> _t.Tuple[_t.Any, ...]:
    """Get the base classes other than its union that a class variant with the given base classes has."""
_T_named = _t.TypeVar("_T_named", bound=_t.Callable[..., _t.Any])
def class_named(name: str) -> _t.Callable[[_T_named], _T_named]:
    """Decorator that gives a class or function that's defined under an internal name (such as the base class of a union) its name."""
# (the functions of a where block in a class body, which type checkers would otherwise take for methods)
where_func = staticmethod
def hide_temp_vars(namespace: _t.MutableMapping[str, _t.Any]) -> None:
    """Keep the temporary variables in the given namespace of a class from becoming part of the class."""
temp_vars_hook: _t.Any = ...
# (the __hash__ of a union variant that has an __eq__ of its own but gets its __hash__ from the with: block
#  of its union, which type checkers see as having the type of that __hash__, whatever its return type)
union_hash: _t.Any = ...
# (these copy what's unpacked in a display or call before anything after it is evaluated, for Python below 3.9, which makes no
#  difference to the type of what it's unpacked into)
def unpacked_items(items: _T_unpacked) -> _T_unpacked: ...
def unpacked_mapping(mapping: _T_unpacked) -> _T_unpacked: ...
# (the +, *, and reversed * of data types with base classes, which are the ones that those define, if any)
data_add: _t.Any = ...
data_mul: _t.Any = ...
data_rmul: _t.Any = ...
data_reversed: _t.Any = ...
# (the __contains__, count, and index of data types, which go through their __iter__, and their _make, _replace, __replace__, _asdict, and __repr__,
#  and the properties of their starred field and, where namedtuple's go through __getitem__ or __len__
#  (namedtuple_fields_use_overrides, as below Python 3.8, on PyPy, and on GraalPy), of their other fields, which get their
#  fields without going through their sequence methods)
data_fields_make: _t.Any = ...
data_fields_replace: _t.Any = ...
data_fields_asdict: _t.Any = ...
data_fields_repr: _t.Any = ...
data_copy_replace: _t.Any = ...
unannotate_match: _t.Any = ...
namedtuple_fields_use_overrides: bool = ...
data_field_getters: _t.Any = ...
data_star_field_getter: _t.Any = ...
data_hide_base_types: _t.Any = ...
imatmul = _operator.imatmul
def with_cause(exc: _t.Union[_builtins.BaseException, _t.Type[_builtins.BaseException]], cause: _t.Union[_builtins.BaseException, _t.Type[_builtins.BaseException], None]) -> _builtins.BaseException: ...
# (a type variable with just one constraint, which typing.TypeVar doesn't allow)
with_single_constraint: _t.Any = ...
# (this is True at runtime; it's for expressions where MyPy doesn't take not TYPE_CHECKING to be False)
at_runtime: _t.Literal[False] = ...
# type-checker-only (see Compiler.show_only_mypy); MyPy takes MYPY to always be true, and other type checkers go by the last of
#  the definitions of only_for_mypy
MYPY: bool = ...
if MYPY:
    def only_for_mypy() -> None: ...
else:
    def only_for_mypy() -> _t.NoReturn: ...

# (see Matcher.get_unmatched)
if MYPY:
    unmatched: _t.Any = ...
else:
    unmatched: _t.NoReturn = ...

# type-checker-only exhaustiveness checking (see coconut/compiler/exhaustiveness.py);
#  these are only ever called behind TYPE_CHECKING, so at runtime they're just no-ops
@_t.final
class UnknownBase:
    """Nothing is one of these, so only a class with a base class that type checkers don't know anything about could be. The
    checks allow those to be left over, since when they're generic, Pyright never sees isinstance as ruling them out."""
    # (the checks look at the fields of what a data pattern doesn't handle every instance of (see unhandled_data_type), and
    #  this is all that's left of what could be anything, such as an object, once it's narrowed to that)
    def __getitem__(self, index: _t.Any) -> _t.Any: ...
def match_must_be_total(unhandled: UnknownBase) -> None:
    """Rejects anything left unhandled by a match that must be total."""
_T_leftover = _t.TypeVar("_T_leftover")
# (only looks at the tuples that are left over if nothing else is, since type checkers narrow an Any to a tuple to check its
#  length, after which both are left over; for an Any, both of these apply, so type checkers see the result as an Any)
@_t.overload
def tuple_leftover(unhandled: _T_leftover, unhandled_not_tuple: _t.NoReturn) -> _T_leftover: ...
@_t.overload
def tuple_leftover(unhandled: object, unhandled_not_tuple: _T_leftover) -> _T_leftover: ...
class ExhaustiveMatch:
    """What union_leftover returns when no union variants are left unhandled."""
_T_variant = _t.TypeVar("_T_variant", bound=union_variant)
class UnhandledUnionVariants(_t.Generic[_T_variant]):
    """What union_leftover returns when the given union variants are left unhandled."""
# (an empty leftover has to come first, since otherwise some type checkers would match it to the next overload)
@_t.overload
def union_leftover(unhandled: _t.NoReturn) -> ExhaustiveMatch: ...  # type: ignore[overload-overlap]
@_t.overload
def union_leftover(unhandled: UnknownBase) -> ExhaustiveMatch: ...
@_t.overload
def union_leftover(unhandled: _T_variant) -> UnhandledUnionVariants[_T_variant]: ...  # type: ignore[overload-overlap]
@_t.overload
def union_leftover(unhandled: object) -> ExhaustiveMatch: ...
def match_must_handle_union(leftover: ExhaustiveMatch) -> None:
    """Rejects any union variants left unhandled by a match."""
def match_already_handled() -> _t.NoReturn:
    """Marks where no case matched something that a case handles as unreachable."""
def match_items(item: object) -> _t.Any:
    """Gets something with the items of item that a sequence pattern can get by their positions."""
class _DataType(_t.Protocol):
    """What data types look like to type checkers."""
    _coconut_is_data: bool
class _StarredDataType(_t.Protocol):
    """What data types with a starred field look like to type checkers."""
    _coconut_data_starred: bool
class _DefaultedDataType(_t.Protocol):
    """What data types that can be constructed from no arguments, but whose constructors don't show it, look like to type checkers."""
    _coconut_data_defaults: _t.Mapping[int, None]
_T_data = _t.TypeVar("_T_data", bound=_t.Type[_DataType])
_T_cls = _t.TypeVar("_T_cls", bound=type)
_T_named_tuple = _t.TypeVar("_T_named_tuple", bound=_t.Type[_t.NamedTuple])
_P_cls = _ParamSpec("_P_cls")
# match_class(cls, cls) gives the class to match against in the code that only type checkers see, which
#  is Any when Python's class patterns would match differently than Coconut's or wouldn't work at all:
#  for data types with a starred field (whose positional patterns match their elements instead), for
#  unions of classes (which the ParamSpec rejects, since it can only match one signature), and for other
#  subclasses of tuple than data types (since some type checkers, e.g. MyPy, see a list of several data
#  types as a list of plain tuple types, which Python's class patterns match as themselves)
@_t.overload
def match_class(cls: _t.Type[_StarredDataType], cls_again: object) -> _t.Any: ...
@_t.overload
def match_class(cls: _t.Type[_DataTypeWithPattern[_T_pattern]], cls_again: object) -> _t.Type[_T_pattern]: ...
@_t.overload
def match_class(cls: _T_data, cls_again: _t.Callable[_P_cls, object]) -> _T_data: ...
if not MYPY:
    # (which Pyright doesn't do, so it can know what's in a named tuple)
    @_t.overload
    def match_class(cls: _T_named_tuple, cls_again: _t.Callable[_P_cls, object]) -> _T_named_tuple: ...
@_t.overload
def match_class(cls: _t.Type[_t.Tuple[_t.Any, ...]], cls_again: object) -> _t.Any: ...
@_t.overload
def match_class(cls: _T_cls, cls_again: _t.Callable[_P_cls, object]) -> _T_cls: ...
@_t.overload
def match_class(cls: object, cls_again: object) -> _t.Any: ...
# what type checkers match the patterns that Python doesn't have for the items of an iterable against: all of its items, and an
#  iterator, a list, and a tuple of the ones that a name captures (which type checkers take to be a sequence of these four things).
#  What's left of a union can also be something that isn't iterable, which the patterns then don't match
@_t.overload
def matched_iterable(item: _t.Union[int, float, None]) -> _t.Tuple[()]: ...  # type: ignore[overload-overlap]
@_t.overload
def matched_iterable(item: _t.Union[_t.Iterable[_T_instance], int, float, None]) -> _t.Tuple[_t.List[_T_instance], _t.Iterator[_T_instance], _t.List[_T_instance], _t.Tuple[_T_instance, ...]]: ...
@_t.overload
def matched_iterable(item: object) -> _t.Any: ...
def _same_instance(item: _T_instance) -> _T_instance: ...
# what type checkers see (. matches <pattern>) as, given the function that it compiles to, going by what that says about what matches,
#  if anything (which can't be an overload of one function, since to MyPy, a function that takes an Any could match any of them),
#  since MyPy sees what a function that takes an Any narrows the items of an iterable to as an Any, and doesn't allow
#  functions that narrow to different types in the same list
_T_section_co = _t.TypeVar("_T_section_co", covariant=True)
class BaseMatchesSection:
    """What (. matches <pattern>) is to type checkers."""
    def __call__(self, item: _t.Any, /) -> bool: ...
class MatchesSection(BaseMatchesSection, _t.Generic[_T_section_co]):
    """What (. matches <pattern>) is to type checkers if everything that matches is one of the given type."""
    def __call__(self, item: _t.Any, /) -> TypeGuard[_T_section_co]: ...
class ExactMatchesSection(MatchesSection[_T_section_co]):
    """What (. matches <pattern>) is to type checkers if what matches is exactly everything that is one of the given type."""
    def __call__(self, item: _t.Any, /) -> TypeIs[_T_section_co]: ...  # type: ignore
def matches_test_section(func: _t.Callable[[_t.Any], bool]) -> BaseMatchesSection: ...
def matches_section(func: _t.Callable[[_t.Any], TypeGuard[_T_instance]]) -> MatchesSection[_T_instance]: ...
def exact_matches_section(func: _t.Callable[[_t.Any], TypeIs[_T_instance]]) -> ExactMatchesSection[_T_instance]: ...
# matches_data_section(cls, ...) is the same for (. matches cls(...) | ...) where the compiler doesn't know what cls is, such as when it's
#  imported, which says what matches if every cls is a data type (other classes could be a base class of the type of what gets
#  matched, which only knowing that it's an instance of the base class would then lose)
_T_data1 = _t.TypeVar("_T_data1", bound=_DataType)
_T_data2 = _t.TypeVar("_T_data2", bound=_DataType)
_T_data3 = _t.TypeVar("_T_data3", bound=_DataType)
@_t.overload
def matches_data_section(cls1: _t.Type[_T_data1]) -> MatchesSection[_T_data1]: ...
@_t.overload
def matches_data_section(cls1: _t.Type[_T_data1], cls2: _t.Type[_T_data2]) -> MatchesSection[_t.Union[_T_data1, _T_data2]]: ...
@_t.overload
def matches_data_section(cls1: _t.Type[_T_data1], cls2: _t.Type[_T_data2], cls3: _t.Type[_T_data3]) -> MatchesSection[_t.Union[_T_data1, _T_data2, _T_data3]]: ...
@_t.overload
def matches_data_section(*classes: object) -> BaseMatchesSection: ...
# pattern_class(cls) is what MyPy sees patterns that match cls as matching instead (see data_pattern), if there's something
if MYPY:
    @_t.overload
    def pattern_class(cls: _t.Type[_DataTypeWithBasePattern[_T_with_pattern, _T_pattern]]) -> _T_pattern: ...
    @_t.overload
    def pattern_class(cls: _T_instance) -> _T_instance: ...
    # (the same for keyword patterns for what's called Expected, which might not be the built-in)
    @_t.overload
    def pattern_class_for_names(cls: _t.Type[_DataTypeWithNamedPattern[_T_pattern]]) -> _T_pattern: ...
    @_t.overload
    def pattern_class_for_names(cls: object) -> _t.Any: ...
else:
    # (what comes after the overloads can't be a def, which would be taken to be their implementation)
    pattern_class = pattern_class_for_names = _same_instance
# isinstance_class(cls) is the same for an isinstance check of what a pattern for cls is for, except that it gives cls if that's Expected or
#  inherits from something that MyPy doesn't know the type of: as far as MyPy knows, such a class has every attribute, which
#  pattern_class gives an Any for if it isn't a data type, and could inherit from any other class, so checking for one variant of a
#  union would leave all of the others that do. mypy_isinstance_class is for
#  `not _coconut.MYPY and cls or _coconut.mypy_isinstance_class(cls)`, which Pyright then sees as just cls, since it only takes what
#  fails a check not to be a cls if it sees a class there, not a call.
if MYPY:
    class _OwnIsinstanceClass(_t.Protocol):
        _coconut_is_own_isinstance_class: bool
    _T_own_isinstance_class = _t.TypeVar("_T_own_isinstance_class", bound=_t.Type[_OwnIsinstanceClass])
    @_t.overload
    def isinstance_class(cls: _T_own_isinstance_class) -> _T_own_isinstance_class: ...
    @_t.overload
    def isinstance_class(cls: _t.Type[_DataTypeWithBasePattern[_T_with_pattern, _T_pattern]]) -> _T_pattern: ...
    @_t.overload
    def isinstance_class(cls: _T_instance) -> _T_instance: ...
    mypy_isinstance_class = isinstance_class
else:
    isinstance_class = _same_instance
    def mypy_isinstance_class(cls: object) -> _t.NoReturn: ...
# how MyPy sees Coconut's own matching code get what's in something that it saw match a pattern_class: its attributes from
#  matched_any(item), which has Any for its type parameters, as it does for whatever matches a generic data type, and its items from
#  matched_items(item), which is the same if all that MyPy knows about item is that it matched, and item itself otherwise
if MYPY:
    class _HasMatchedAny(_t.Protocol[_Tco_pattern]):
        @property
        def _coconut_matched_any(self) -> _Tco_pattern: ...
    @_t.overload
    def matched_any(item: _HasMatchedAny[_T_pattern]) -> _T_pattern: ...
    @_t.overload
    def matched_any(item: _T_instance) -> _T_instance: ...
    @_t.overload
    def matched_items(item: _T_tuple) -> _T_tuple: ...
    @_t.overload
    def matched_items(item: _HasMatchedAny[_T_pattern]) -> _T_pattern: ...
    @_t.overload
    def matched_items(item: _T_instance) -> _T_instance: ...
else:
    matched_any = matched_items = _same_instance
_Tco_fields = _t.TypeVar("_Tco_fields", covariant=True)
class _DataTypeWithFields(_t.Protocol[_Tco_fields]):
    """What data types whose __match_args__ has the given type look like to type checkers."""
    _coconut_is_data: bool
    @property
    def __match_args__(self) -> _Tco_fields: ...
# isinstance(x, unhandled_data_type(cls, num_pos)[0] or cls) is only true for what a pattern for cls with just that many positional
#  patterns, which match anything, handles, as far as we can tell: what's in the tuple is a class that nothing is an instance of
#  if that isn't every instance of cls, and otherwise cls or None, so that type checkers don't think that one side of the or is
#  never used (type checkers only know what class cls is after the or if it's a union, and it's in a tuple so that they don't
#  infer what the type variable is from what isinstance takes)
_T_data_0 = _t.TypeVar("_T_data_0", bound=_t.Type[_DataTypeWithFields[_t.Tuple[()]]])
_T_data_1 = _t.TypeVar("_T_data_1", bound=_t.Type[_DataTypeWithFields[_t.Tuple[object]]])
_T_data_2 = _t.TypeVar("_T_data_2", bound=_t.Type[_DataTypeWithFields[_t.Tuple[object, object]]])
_T_data_3 = _t.TypeVar("_T_data_3", bound=_t.Type[_DataTypeWithFields[_t.Tuple[object, object, object]]])
_T_data_4 = _t.TypeVar("_T_data_4", bound=_t.Type[_DataTypeWithFields[_t.Tuple[object, object, object, object]]])
_T_data_5 = _t.TypeVar("_T_data_5", bound=_t.Type[_DataTypeWithFields[_t.Tuple[object, object, object, object, object]]])
_T_handled = _t.TypeVar("_T_handled")
if sys.version_info >= (3, 10):
    @_t.overload
    def unhandled_data_type(cls: _types.UnionType, num_pos: int) -> _t.Tuple[None]: ...
# (type checkers can't tell what a pattern for a type alias from another file handles, so what it doesn't is taken to be unreachable)
@_t.overload
def unhandled_data_type(cls: _TypeAlias, num_pos: int) -> _t.NoReturn: ...
@_t.overload
def unhandled_data_type(cls: _t.Type[_StarredDataType], num_pos: int) -> _t.Tuple[_t.Tuple[_t.Type[UnknownBase]]]: ...
@_t.overload
def unhandled_data_type(cls: _T_data_0, num_pos: _t.Literal[0]) -> _t.Tuple[_t.Optional[_T_data_0]]: ...  # type: ignore[overload-overlap]
@_t.overload
def unhandled_data_type(cls: _T_data_1, num_pos: _t.Literal[1]) -> _t.Tuple[_t.Optional[_T_data_1]]: ...  # type: ignore[overload-overlap]
@_t.overload
def unhandled_data_type(cls: _T_data_2, num_pos: _t.Literal[2]) -> _t.Tuple[_t.Optional[_T_data_2]]: ...  # type: ignore[overload-overlap]
@_t.overload
def unhandled_data_type(cls: _T_data_3, num_pos: _t.Literal[3]) -> _t.Tuple[_t.Optional[_T_data_3]]: ...  # type: ignore[overload-overlap]
@_t.overload
def unhandled_data_type(cls: _T_data_4, num_pos: _t.Literal[4]) -> _t.Tuple[_t.Optional[_T_data_4]]: ...  # type: ignore[overload-overlap]
@_t.overload
def unhandled_data_type(cls: _T_data_5, num_pos: _t.Literal[5]) -> _t.Tuple[_t.Optional[_T_data_5]]: ...  # type: ignore[overload-overlap]
@_t.overload
def unhandled_data_type(cls: _t.Type[_DataTypeWithFields[_t.Tuple[object, ...]]], num_pos: _t.Literal[0, 1, 2, 3, 4, 5]) -> _t.Tuple[_t.Tuple[_t.Type[UnknownBase]]]: ...
@_t.overload
def unhandled_data_type(cls: _T_handled, num_pos: int) -> _t.Tuple[_t.Optional[_T_handled]]: ...
if not MYPY:
    # (Pyright doesn't match generic protocols, such as collections.abc.Iterable, to the type variable of an overload)
    @_t.overload
    def unhandled_data_type(cls: object, num_pos: int) -> _t.Tuple[None]: ...
# (value,)[index_if_known(x)] is value, or if x is an Any, an Any, since type checkers think that an Any that's equal to some
#  values, such as enum members, can't be anything else
@_t.overload
def index_if_known(x: UnknownBase) -> _t.Any: ...
@_t.overload
def index_if_known(x: object) -> _t.Literal[0]: ...
# (type checkers only see data types without a starred field as the tuple of what positional patterns for them match, for which
#  data_fields_tuple still has to come after this)
@_t.overload
def fields_of(cls: _t.Type[_StarredDataType]) -> _t.Callable[[object], _t.Any]: ...
@_t.overload
def fields_of(cls: _t.Type[_DataType]) -> _t.Callable[[_T_instance], _T_instance]: ...
@_t.overload
def fields_of(cls: object) -> _t.Callable[[object], _t.Any]: ...
@_t.overload
def match_unhandled(unhandled: _t.NoReturn) -> _t.NoReturn: ...
@_t.overload
def match_unhandled(unhandled: object) -> None: ...

# type-checker-only checking of the cases of case defs (see coconut/compiler/case_checks.py), none of which exists at runtime
_T_exact = _t.TypeVar("_T_exact")
class exactly(_t.Generic[_T_exact]):
    """exactly(x) is only one of these for the type of x itself, rather than for any type that allows x."""
    value: _T_exact
    def __init__(self, value: _T_exact) -> None: ...
@_t.final
class fits:
    """What value_fits and class_fits return if the type allows it."""
    def __bool__(self) -> _t.Literal[True]: ...
@_t.final
class doesnt_fit:
    """What value_fits and class_fits return if the type doesn't allow it."""
    def __bool__(self) -> _t.Literal[False]: ...
@_t.overload
def value_fits(exact: exactly[_T_exact], value: _T_exact) -> fits:  # type: ignore[overload-overlap]
    """Checks whether the type that exact is for allows the given value."""
@_t.overload
def value_fits(exact: object, value: object) -> doesnt_fit: ...
@_t.overload
def class_fits(exact: exactly[_T_exact], cls: _t.Callable[..., _T_exact]) -> fits:  # type: ignore[overload-overlap]
    """Checks whether the type that exact is for allows any instance of the given class."""
@_t.overload
def class_fits(exact: object, cls: object) -> doesnt_fit: ...
@_t.overload
def instance_fits(exact: object, value: None) -> doesnt_fit: ...
@_t.overload
def instance_fits(exact: exactly[_T_exact], value: _t.Optional[_T_exact]) -> fits:  # type: ignore[overload-overlap]
    """Checks whether the class that exact is for allows anything, other than None, of the type of the given value."""
@_t.overload
def instance_fits(exact: object, value: object) -> doesnt_fit: ...
# (instance_fits can't check for a generic class)
@_t.overload
def sequence_fits(value: None) -> doesnt_fit: ...  # type: ignore[overload-overlap]
@_t.overload
def sequence_fits(value: _t.Optional[_t.Sequence[object]]) -> fits:  # type: ignore[overload-overlap]
    """Checks whether something of the type of the given value is a sequence, or could be if it isn't None."""
@_t.overload
def sequence_fits(value: object) -> doesnt_fit: ...
@_t.overload
def mapping_fits(value: None) -> doesnt_fit: ...  # type: ignore[overload-overlap]
@_t.overload
def mapping_fits(value: _t.Optional[_t.Mapping[_T_exact, object]]) -> fits:  # type: ignore[overload-overlap]
    """Checks whether something of the type of the given value is a mapping, or could be if it isn't None."""
@_t.overload
def mapping_fits(value: object) -> doesnt_fit: ...
@_t.overload
def instance_of(cls: _t.Type[_T_exact], as_type: object) -> _T_exact:
    """Get an instance of what a pattern is for the instances of, which could also be several classes or a union, where as_type is
    of that type if it's one."""
@_t.overload
def instance_of(cls: _t.Tuple[_t.Type[_T_exact], ...], as_type: object) -> _T_exact: ...
@_t.overload
def instance_of(cls: object, as_type: _T_exact) -> _T_exact: ...
def is_instance(x: object, instance: _T_exact) -> TypeIs[_T_exact]:
    """isinstance, but for something returned by instance_of."""
@_t.overload
def match_must_be_class(cls: _t.Union[_TypeAlias, _t._SpecialForm]) -> _t.NoReturn:
    """Marks what's after it as unreachable if a pattern is for a union that isinstance doesn't take, or a type alias from another file."""
@_t.overload
def match_must_be_class(cls: object) -> None: ...
@_t.overload
def match_must_fit(fit: doesnt_fit) -> _t.NoReturn:
    """Marks a case for a class that a type signature doesn't allow an instance of as unreachable for it."""
@_t.overload
def match_must_fit(fit: object) -> None: ...
@_t.overload
def match_must_be_first(fit: fits) -> _t.NoReturn:
    """Marks a case that only gets what an earlier type signature takes as unreachable for a later one."""
@_t.overload
def match_must_be_first(fit: object) -> None: ...
@_t.overload
def maybe_fits(fit: doesnt_fit) -> doesnt_fit:  # type: ignore[overload-overlap]
    """Whether any of what a type allows (if it's a union, only some of that might) fits."""
@_t.overload
def maybe_fits(fit: object) -> fits: ...
@_t.overload
def misfit(fit: doesnt_fit) -> fits:  # type: ignore[overload-overlap]
    """Whether match_must_fit would mark a case as unreachable."""
@_t.overload
def misfit(fit: object) -> doesnt_fit: ...
@_t.overload
def nothing_left(unhandled: _t.NoReturn) -> fits:  # type: ignore[overload-overlap]
    """Whether the cases before have handled everything that the given argument could be."""
@_t.overload
def nothing_left(unhandled: object) -> doesnt_fit: ...
@_t.overload
def only_for_never(unhandled: _t.NoReturn) -> None:  # type: ignore[overload-overlap]
    """Marks what's after it as unreachable unless what it's given is."""
@_t.overload
def only_for_never(unhandled: object) -> _t.NoReturn: ...

# type-checker-only checking of sequence patterns (see text_check in coconut/compiler/matching.py), none of which exists at runtime:
#  matched_text((item,)) gives a MatchedText for an item whose type only allows strings, which a sequence pattern (other than under
#  Coconut's old rules, until v4) doesn't match, and must_not_be_text doesn't take one of those, unless the item could
#  also be an Any (as in a str | Any), which could be an object
#  (the item goes in a tuple so that type checkers check its whole type at once, rather than each of the types in a union on its own)
_T_text = _t.TypeVar("_T_text", bound=_t.Union[_builtins.str, _builtins.bytes, _builtins.bytearray])
_Tcontra_text = _t.TypeVar("_Tcontra_text", contravariant=True)
@_t.final
class MatchedText(_t.Generic[_Tcontra_text]):
    """What matched_text returns for a string."""
    def match(self, item: _Tcontra_text) -> None: ...
@_t.overload
def matched_text(item: _t.Tuple[_t.NoReturn]) -> None: ...  # type: ignore[overload-overlap]
@_t.overload
def matched_text(item: _t.Tuple[_T_text]) -> MatchedText[_T_text]: ...  # type: ignore[overload-overlap]
@_t.overload
def matched_text(item: object) -> None: ...
def must_not_be_text(text: _t.Optional[MatchedText[object]]) -> None:
    """Rejects matching a sequence pattern against something that can only be a string."""
def must_not_be_text_in_expr(text: _t.Optional[MatchedText[object]]) -> _t.Literal[False]:
    """must_not_be_text for use in the middle of an expression."""

Ellipsis = _builtins.Ellipsis
NotImplemented = _builtins.NotImplemented
NotImplementedError = _builtins.NotImplementedError
BaseException = _builtins.BaseException
Exception = _builtins.Exception
AttributeError = _builtins.AttributeError
ImportError = _builtins.ImportError
IndexError = _builtins.IndexError
KeyError = _builtins.KeyError
NameError = _builtins.NameError
TypeError = _builtins.TypeError
ValueError = _builtins.ValueError
StopIteration = _builtins.StopIteration
StopAsyncIteration = _builtins.StopAsyncIteration
GeneratorExit = _builtins.GeneratorExit
RuntimeError = _builtins.RuntimeError
TimeoutError = _builtins.TimeoutError
callable = _builtins.callable
chr = _builtins.chr
classmethod = _builtins.classmethod
compile = _builtins.compile
complex = _builtins.complex
all = _builtins.all
any = _builtins.any
bool = _builtins.bool
bytes = _builtins.bytes
dict = _builtins.dict
dir = _builtins.dir
enumerate = _builtins.enumerate
eval = _builtins.eval
filter = _builtins.filter
float = _builtins.float
frozenset = _builtins.frozenset
getattr = _builtins.getattr
hasattr = _builtins.hasattr
hash = _builtins.hash
id = _builtins.id
int = _builtins.int
# re-exported (rather than assigned) so that type checkers narrow types after _coconut.isinstance checks, which
#  pattern-matching relies on (e.g. for indexing into one data type out of a Union of them), and after _coconut.len
#  checks, which it relies on for indexing into tuples (e.g. into a tuple[int, ...] after checking that it has two items)
if sys.version_info >= (3,):
    from builtins import isinstance as isinstance
    from builtins import len as len
else:
    from __builtin__ import isinstance as isinstance
    from __builtin__ import len as len
issubclass = _builtins.issubclass
iter = _builtins.iter
list = _builtins.list
locals = _builtins.locals
globals = _builtins.globals
map = _builtins.map
min = _builtins.min
max = _builtins.max
next = _builtins.next
object = _builtins.object
ord = _builtins.ord
print = _builtins.print
property = _builtins.property
range = _builtins.range
reversed = _builtins.reversed
set = _builtins.set
setattr = _builtins.setattr
slice = _builtins.slice
sorted = _builtins.sorted
str = _builtins.str
sum = _builtins.sum
super = _builtins.super
# (MyPy sees an alias of tuple as a tuple without type arguments, which can't be given any, and which --strict disallows)
from builtins import tuple as tuple
zip = _builtins.zip
vars = _builtins.vars
repr = _builtins.repr
ascii = _builtins.ascii
bytearray = _builtins.bytearray
__import__ = _builtins.__import__
