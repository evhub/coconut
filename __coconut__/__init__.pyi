# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: MyPy stub file for __coconut__.py.

Conventions used throughout this stub:
- Every name here should match what the generated header (coconut/compiler/templates/header.py_template)
  defines at runtime, with argument names and positional/keyword-ness matching the runtime signatures.
- Coconut's lazy iterator types (map, zip, reiterable, scan, ...) are typed as covariant generics in the
  type of the elements they produce, and are only declared to support the operations (len, indexing,
  reversed, in, .count(), .index(), ...) that they actually implement at runtime.
- Places where `_t.Any` remains are either genuinely dynamic (e.g. the heterogeneous fields of a data type
  being fmapped over) or not expressible in the type system (e.g. the leaves of an arbitrarily nested iterable).
"""

# -----------------------------------------------------------------------------------------------------------------------
# TYPE VARS:
# -----------------------------------------------------------------------------------------------------------------------

import sys
import typing as _t

_Callable = _t.Callable[..., _t.Any]
_Iterable = _t.Iterable[_t.Any]
_Tuple = _t.Tuple[_t.Any, ...]
_Sequence = _t.Sequence[_t.Any]

_T = _t.TypeVar("_T")
_U = _t.TypeVar("_U")
_V = _t.TypeVar("_V")
_W = _t.TypeVar("_W")
_X = _t.TypeVar("_X")
_Y = _t.TypeVar("_Y")
_Z = _t.TypeVar("_Z")

_S = _t.TypeVar("_S")
_K = _t.TypeVar("_K")
_K2 = _t.TypeVar("_K2")
_V2 = _t.TypeVar("_V2")

_T1 = _t.TypeVar("_T1")
_T2 = _t.TypeVar("_T2")
_T3 = _t.TypeVar("_T3")
_T4 = _t.TypeVar("_T4")
_T5 = _t.TypeVar("_T5")

_Tco = _t.TypeVar("_Tco", covariant=True)
_Uco = _t.TypeVar("_Uco", covariant=True)
_Vco = _t.TypeVar("_Vco", covariant=True)
_Wco = _t.TypeVar("_Wco", covariant=True)
_Xco = _t.TypeVar("_Xco", covariant=True)
_Yco = _t.TypeVar("_Yco", covariant=True)
_Zco = _t.TypeVar("_Zco", covariant=True)

_Tcontra = _t.TypeVar("_Tcontra", contravariant=True)
_Ucontra = _t.TypeVar("_Ucontra", contravariant=True)
_Vcontra = _t.TypeVar("_Vcontra", contravariant=True)
_Wcontra = _t.TypeVar("_Wcontra", contravariant=True)
_Xcontra = _t.TypeVar("_Xcontra", contravariant=True)
_Ycontra = _t.TypeVar("_Ycontra", contravariant=True)
_Zcontra = _t.TypeVar("_Zcontra", contravariant=True)

_Tfunc = _t.TypeVar("_Tfunc", bound=_Callable)
_Ufunc = _t.TypeVar("_Ufunc", bound=_Callable)
_Tfunc_co = _t.TypeVar("_Tfunc_co", bound=_Callable, covariant=True)
_Tfunc_contra = _t.TypeVar("_Tfunc_contra", bound=_Callable, contravariant=True)
_Ts = _TypeVarTuple("_Ts")

_Tclass = _t.TypeVar("_Tclass", bound=type)
_Titer = _t.TypeVar("_Titer", bound=_Iterable)
_T_iter_func = _t.TypeVar("_T_iter_func", bound=_t.Callable[..., _Iterable])
_Texc = _t.TypeVar("_Texc", bound=BaseException)
_Texc2 = _t.TypeVar("_Texc2", bound=BaseException)
_Texc3 = _t.TypeVar("_Texc3", bound=BaseException)
_Texc4 = _t.TypeVar("_Texc4", bound=BaseException)
_Texc5 = _t.TypeVar("_Texc5", bound=BaseException)
_Tnon_base_exc = _t.TypeVar("_Tnon_base_exc", bound=Exception)
_Tnon_base_exc2 = _t.TypeVar("_Tnon_base_exc2", bound=Exception)
_Tnon_base_exc3 = _t.TypeVar("_Tnon_base_exc3", bound=Exception)
_Tnon_base_exc4 = _t.TypeVar("_Tnon_base_exc4", bound=Exception)
_Tnon_base_exc5 = _t.TypeVar("_Tnon_base_exc5", bound=Exception)

# things that reiterable/tee always consider reiterable and so return unchanged
_Treiterable = _t.TypeVar(
    "_Treiterable",
    bound=_t.Union[
        _t.Sequence[_t.Any],
        _t.Mapping[_t.Any, _t.Any],
        _t.AbstractSet[_t.Any],
        "reiterable[_t.Any]",
        "iterate[_t.Any]",
        "unfold[_t.Any]",
        "_coconut_lazy_slice[_t.Any]",
    ],
)

# typing_extensions always ships with the type checker's copy of typeshed, where it has everything that newer versions of
#  Python added to typing, whichever version of Python is being checked against
from typing_extensions import ParamSpec as _ParamSpec, Concatenate as _Concatenate

_P = _ParamSpec("_P")
_Q = _ParamSpec("_Q")

class _SupportsIndex(_t.Protocol):
    def __index__(self) -> int: ...

class _SupportsReversed(_t.Protocol[_Tco]):
    """Anything with a __reversed__ method (whatever __reversed__ returns is what reversed() gives back)."""
    def __reversed__(self) -> _Tco: ...

class _coconut_SupportsData(_t.Protocol):
    """Protocol satisfied by all Coconut data types except Expected (which has no _asdict in this stub)."""
    _coconut_is_data: bool
    def _asdict(self) -> _t.Any: ...

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

if sys.version_info >= (3,):
    import builtins as _builtins
else:
    import __builtin__ as _builtins

import functools as _functools
import itertools as _itertools
import collections as _collections
import contextlib as _contextlib

from typing_extensions import Self as _Self
from typing_extensions import deprecated as _deprecated
from typing_extensions import TypeGuard as _TypeGuard
from typing_extensions import TypeIs as _TypeIs
from typing_extensions import TypeVar as _TypeVar, TypeVarTuple as _TypeVarTuple, Unpack as _Unpack

import _coconut as __coconut  # we mock _coconut as a package since mypy doesn't handle namespace classes very well
_coconut = __coconut


# -----------------------------------------------------------------------------------------------------------------------
# STUB:
# -----------------------------------------------------------------------------------------------------------------------

if sys.version_info < (3,):
    from future_builtins import *
    from io import open

    str = unicode

    py_raw_input = raw_input
    py_xrange = xrange

    class range(_t.Iterable[int]):
        """
        range(stop) -> range object
        range(start, stop[, step]) -> range object

        Return an object that produces a sequence of integers from start (inclusive)
        to stop (exclusive) by step.  range(i, j) produces i, i+1, i+2, ..., j-1.
        start defaults to 0, and stop is omitted!  range(4) produces 0, 1, 2, 3.
        These are exactly the valid indices for a list of 4 elements.
        When step is given, it specifies the increment (or decrement).
        """
        def __init__(self,
            start: _t.Optional[int] = ...,
            stop: _t.Optional[int] = ...,
            step: _t.Optional[int] = ...,
            ) -> None: ...
        def __iter__(self) -> _t.Iterator[int]: ...
        def __reversed__(self) -> _t.Iterable[int]: ...
        def __len__(self) -> int: ...
        def __contains__(self, elem: int) -> bool: ...

        @_t.overload
        def __getitem__(self, index: _SupportsIndex) -> int: ...
        @_t.overload
        def __getitem__(self, index: slice) -> _t.Iterable[int]: ...

        def __hash__(self) -> int: ...
        def count(self, elem: int) -> int: ...
        def index(self, elem: int) -> int: ...
        def __copy__(self) -> range: ...

    def _coconut_exec(obj: _t.Any, globals: _t.Dict[_t.Text, _t.Any] = None, locals: _t.Dict[_t.Text, _t.Any] = None) -> None: ...

else:
    _coconut_exec = exec

if sys.version_info < (3, 7):
    def breakpoint(*args: _t.Any, **kwargs: _t.Any) -> _t.Any:
        """
        breakpoint(*args, **kws)

        Call sys.breakpointhook(*args, **kws).  sys.breakpointhook() must accept
        whatever arguments are passed.

        By default, this drops you into the pdb debugger.
        """
        ...

if sys.version_info < (3, 10):
    class _SupportsAnext(_t.Protocol[_Tco]):
        def __anext__(self) -> _Tco: ...

    @_t.overload
    def anext(async_iterator: _SupportsAnext[_T]) -> _T:
        """
        Return the next item from the async iterator.

        If default is given and the async iterator is exhausted, it is returned instead of raising StopAsyncIteration.
        """
        ...
    @_t.overload
    def anext(async_iterator: _SupportsAnext[_t.Awaitable[_T]], default: _U) -> _t.Awaitable[_t.Union[_T, _U]]: ...

    EncodingWarning = Warning

_StopException = _t.Union[_t.Type[BaseException], _t.Tuple[_t.Type[BaseException], ...]]

if sys.version_info < (3, 16):
    class _SupportsAiter(_t.Protocol[_Tco]):
        def __aiter__(self) -> _Tco: ...

    @_t.overload
    def aiter(async_iterable: _SupportsAiter[_T], /) -> _T:
        """
        Return an AsyncIterator for an AsyncIterable object.

        If stop_value or stop_exception is given, the first argument is instead a function to call and await the result of for each item,
        until that's equal to stop_value or raises stop_exception (an exception class or a tuple of them).
        """
        ...
    @_t.overload
    def aiter(callable: _t.Callable[[], _t.Awaitable[_t.Optional[_T]]], /, stop_value: None, *, stop_exception: _StopException = ...) -> _t.AsyncIterator[_T]:
        ...
    @_t.overload
    def aiter(callable: _t.Callable[[], _t.Awaitable[_T]], /, stop_value: object, *, stop_exception: _StopException = ...) -> _t.AsyncIterator[_T]:
        ...
    @_t.overload
    def aiter(callable: _t.Callable[[], _t.Awaitable[_T]], /, *, stop_exception: _StopException) -> _t.AsyncIterator[_T]:
        ...

if sys.version_info < (3, 13):
    PythonFinalizationError = RuntimeError

if sys.version_info < (3, 15):
    ImportCycleError = ImportError


# the py_ versions always refer to the original Python built-ins (map, zip, filter,
#  reversed, and enumerate are redefined below as Coconut's enhanced versions)
py_bytes = _builtins.bytes
py_chr = _builtins.chr
py_dict = _builtins.dict
py_hex = _builtins.hex
py_input = _builtins.input
py_int = _builtins.int
py_map = _builtins.map
py_object = _builtins.object
py_oct = _builtins.oct
py_open = _builtins.open
py_print = _builtins.print
py_range = _builtins.range
py_str = _builtins.str
py_super = _builtins.super
py_zip = _builtins.zip
py_filter = _builtins.filter
py_reversed = _builtins.reversed
py_enumerate = _builtins.enumerate
py_repr = _builtins.repr
py_breakpoint = breakpoint
py_min = _builtins.min
py_max = _builtins.max
py_sum = _builtins.sum
py_pow = _builtins.pow
py_round = _builtins.round
py_isinstance = _builtins.isinstance
py_issubclass = _builtins.issubclass

# the built-ins that the header reassigns on some Python 3 version (others aren't defined by the header at all)
min = _builtins.min
max = _builtins.max
# (these have to be imported, since type checkers only narrow what Python's own are called with)
from builtins import isinstance as isinstance, issubclass as issubclass
_coconut_isinstance = _builtins.isinstance
_coconut_issubclass = _builtins.issubclass


# what calls of iter that use the arguments that it has as of Python 3.16 compile to
class _SupportsIter(_t.Protocol[_Tco]):
    def __iter__(self) -> _Tco: ...
class _SupportsIntGetitem(_t.Protocol[_Tco]):
    def __getitem__(self, i: int, /) -> _Tco: ...

@_t.overload
def _coconut_iter(iterable: _SupportsIter[_T], /) -> _T:
    ...
@_t.overload
def _coconut_iter(iterable: _SupportsIntGetitem[_T], /) -> _t.Iterator[_T]:
    ...
@_t.overload
def _coconut_iter(callable: _t.Callable[[], _t.Optional[_T]], /, stop_value: None, *, stop_exception: _StopException = ...) -> _t.Iterator[_T]:
    ...
@_t.overload
def _coconut_iter(callable: _t.Callable[[], _T], /, stop_value: object, *, stop_exception: _StopException = ...) -> _t.Iterator[_T]:
    ...
@_t.overload
def _coconut_iter(callable: _t.Callable[[], _T], /, *, stop_exception: _StopException) -> _t.Iterator[_T]:
    ...


_coconut_py_str = py_str
_coconut_super = super
_coconut_range = range
_coconut_type = type


TYPE_CHECKING = _t.TYPE_CHECKING


_coconut_sentinel: _t.Any = ...


@_t.overload
def _coconut_lazy_module(name: str, *, importer_globals: _t.Optional[_t.Dict[str, _t.Any]] = None) -> _coconut.types.ModuleType: ...
@_t.overload
def _coconut_lazy_module(name: str, *, attr: str, importer_globals: _t.Optional[_t.Dict[str, _t.Any]] = None) -> _t.Any: ...


def _coconut_lazy_get(obj: _T) -> _T: ...


class CoconutWarning(Warning):
    """Exception class used for all Coconut warnings."""
_coconut_CoconutWarning = CoconutWarning


class MatchError(Exception):
    """Pattern-matching error. Has attributes .pattern, .value, and .message."""
    max_val_repr_len: int
    pattern: _t.Optional[_t.Text]
    value: _t.Any
    def __init__(self, pattern: _t.Optional[_t.Text] = None, value: _t.Any = None, _unmatched_kwargs: _t.Iterable[_t.Text] = (), _left_out: _t.Any = None) -> None: ...
    @property
    def message(self) -> _t.Text: ...
_coconut_MatchError = MatchError


_coconut_pattern_calls: _t.List[None] = ...
def _coconut_get_function_match_error() -> _t.Type[MatchError]: ...


def _coconut_tco(func: _Tfunc) -> _Tfunc:
    return func


def _coconut_tail_call_of(func: _T) -> _T:
    return func


# -----------------------------------------------------------------------------------------------------------------------
# ITERATOR BUILT-INS:
# -----------------------------------------------------------------------------------------------------------------------

class _coconut_has_iter(_t.Iterable[_Tco]):
    """Base class for Coconut's lazy iterables that wrap a single underlying iterable."""
    iter: _t.Iterable[_t.Any]
    def get_new_iter(self) -> _t.Iterable[_t.Any]:
        """Tee the underlying iterator."""
        ...
    def __iter__(self) -> _t.Iterator[_Tco]: ...
    # (keeps Pyright from taking this to be a _coconut_SupportsFmap, since it has an overload of its own; see fmap)
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> map[_U]: ...


class reiterable(_coconut_has_iter[_Tco]):
    """Allow an iterator to be iterated over multiple times with the same results.

    Note that, if the given iterable is already reiterable (a Sequence, Mapping,
    Set, reiterable, or iterate/unfold object), reiterable just returns it unchanged.

    reiterable objects are thread-safe: they can be iterated over and indexed into
    from multiple threads at once, and the underlying iterator is only ever advanced
    by one thread at a time."""
    @_t.overload
    def __new__(cls, iterable: _Treiterable) -> _Treiterable: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, iterable: _t.Iterable[_Tco]) -> reiterable[_Tco]: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _t.Iterable[_Tco]: ...
    def __reversed__(self) -> _t.Iterable[_Tco]: ...
    def __len__(self) -> int: ...
    def __contains__(self, elem: object) -> bool: ...
    def __copy__(self) -> reiterable[_Tco]: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of elem in the iterable."""
        ...
# (for the iterators in compiled lazy lists and :: chains, which are only checked once here, since what's in them is checked
#  again for every overload of what they're passed to, which takes exponentially long when they're nested)
def _coconut_lazy_list(items: _t.Iterable[_T]) -> reiterable[_T]: ...


# map.using_processes is process_map and map.using_threads is thread_map
class _coconut_map_using_processes(_t.Protocol):
    """The type of map.using_processes, which is process_map."""
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1], _T], iter1: _t.Iterable[_T1], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3, _T4], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[..., _T], iter1: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...

class _coconut_map_using_threads(_t.Protocol):
    """The type of map.using_threads, which is thread_map."""
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1], _T], iter1: _t.Iterable[_T1], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3, _T4], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[..., _T], iter1: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...


class map(_builtins.map[_T]):
    """Coconut's enhanced map. Supports len, indexing, slicing, reversed, in, .count(), .index(), fmap, repr,
    multiple iteration (when the underlying iterables can be iterated over multiple times),
    the strict=True keyword argument, the func/iters attributes, and the
    using_processes/using_threads attributes (which are process_map/thread_map)."""
    func: _t.Callable[..., _T]
    iters: _t.Tuple[_t.Iterable[_t.Any], ...]
    using_processes: _t.ClassVar[_coconut_map_using_processes]
    using_threads: _t.ClassVar[_coconut_map_using_threads]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1], _T], iter1: _t.Iterable[_T1], /, *, strict: bool = False) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, strict: _t.Literal[False] = False) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, strict: _t.Literal[False] = False) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3, _T4], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, strict: _t.Literal[False] = False) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3, _T4, _T5], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], iter5: _t.Iterable[_T5], /, *, strict: _t.Literal[False] = False) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[..., _T], iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], iter3: _t.Iterable[_t.Any], iter4: _t.Iterable[_t.Any], iter5: _t.Iterable[_t.Any], iter6: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: _t.Literal[False] = False) -> _Self: ...
    # with multiple iterables, map(..., strict=True) is implemented as (and returns) a starmap over a zip(..., strict=True)
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2], _S], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, strict: _t.Literal[True]) -> starmap[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3], _S], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, strict: _t.Literal[True]) -> starmap[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[..., _S], iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: _t.Literal[True]) -> starmap[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[..., _S], iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: bool) -> _t.Union[map[_S], starmap[_S]]: ...  # type: ignore[misc]
    def __iter__(self) -> _t.Iterator[_T]: ...  # type: ignore[override]
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _T: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _Self: ...
    def __reversed__(self) -> _Self: ...
    def __len__(self) -> int: ...
    def __copy__(self) -> _Self: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_T], _U]) -> map[_U]: ...
_coconut_map = map


class _coconut_base_parallel_map(map[_T]):
    """Base class for process_map and thread_map."""
    result: _t.Optional[_t.Tuple[_T, ...]]
    chunksize: int
    strict: bool
    stream: bool
    ordered: bool
    timeout: _t.Optional[float]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1], _T], iter1: _t.Iterable[_T1], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3, _T4], _T], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[..., _T], iter1: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], chunksize: int = 1, strict: bool = False, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> _Self: ...
    @classmethod
    def multiple_sequential_calls(cls, max_workers: _t.Optional[int] = None) -> _contextlib.AbstractContextManager[None]:
        """Context manager that causes nested calls to use the same pool."""
        ...
    def to_tuple(self) -> _t.Tuple[_T, ...]:
        """Execute the map operation and return the results as a tuple."""
        ...
    def to_stream(self) -> _t.Iterator[_T]:
        """Stream the map operation, yielding results one at a time."""
        ...
    def __next__(self) -> _T:
        """Take the next result from a separate iteration over the map, which has the same order and options as any other.

        Without stream=True, the first call runs the whole map (which is only ever run once). With stream=True, the first call
        inside of a multiple_sequential_calls block starts a stream, each call gives that stream's next result as soon as it
        is available (whichever finishes first if ordered=False), and the stream ends with the block."""
        ...

class process_map(_coconut_base_parallel_map[_T]):
    """Multi-process implementation of map. Requires arguments to be pickleable.

    For multiple sequential calls, use:
        with process_map.multiple_sequential_calls():
            ...
    """

class thread_map(_coconut_base_parallel_map[_T]):
    """Multi-thread implementation of map.

    For multiple sequential calls, use:
        with thread_map.multiple_sequential_calls():
            ...
    """

parallel_map = process_map
concurrent_map = thread_map


class zip(_builtins.zip[_Tco]):
    """Coconut's enhanced zip. Supports len, indexing, slicing, reversed, in, .count(), .index(), fmap, repr,
    multiple iteration (when the underlying iterables can be iterated over multiple times),
    strict=True on all Python versions, and the iters attribute."""
    iters: _t.Tuple[_t.Iterable[_t.Any], ...]
    strict: bool
    @_t.overload
    def __new__(cls, *, strict: bool = False) -> zip[_t.Any]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /, *, strict: bool = False) -> zip[_t.Tuple[_T1]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3, _T4]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], iter5: _t.Iterable[_T5], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3, _T4, _T5]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], iter3: _t.Iterable[_t.Any], iter4: _t.Iterable[_t.Any], iter5: _t.Iterable[_t.Any], iter6: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: bool = False) -> zip[_t.Tuple[_t.Any, ...]]: ...
    def __iter__(self) -> _t.Iterator[_Tco]: ...  # type: ignore[override]
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _Self: ...
    def __reversed__(self) -> _Self: ...
    def __len__(self) -> int: ...
    def __copy__(self) -> _Self: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> map[_U]: ...
_coconut_zip = zip


class zip_longest(zip[_Tco]):
    """Coconut's enhanced version of itertools.zip_longest. Supports all the same features
    as Coconut's enhanced zip, as well as the fillvalue attribute."""
    fillvalue: _t.Any
    @_t.overload
    def __new__(cls, *, fillvalue: object = None) -> zip_longest[_t.Any]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /, *, fillvalue: object = None) -> zip_longest[_t.Tuple[_T1]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /) -> zip_longest[_t.Tuple[_t.Optional[_T1], _t.Optional[_T2]]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, fillvalue: _S) -> zip_longest[_t.Tuple[_t.Union[_T1, _S], _t.Union[_T2, _S]]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /) -> zip_longest[_t.Tuple[_t.Optional[_T1], _t.Optional[_T2], _t.Optional[_T3]]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, fillvalue: _S) -> zip_longest[_t.Tuple[_t.Union[_T1, _S], _t.Union[_T2, _S], _t.Union[_T3, _S]]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /) -> zip_longest[_t.Tuple[_t.Optional[_T1], _t.Optional[_T2], _t.Optional[_T3], _t.Optional[_T4]]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, fillvalue: _S) -> zip_longest[_t.Tuple[_t.Union[_T1, _S], _t.Union[_T2, _S], _t.Union[_T3, _S], _t.Union[_T4, _S]]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /, *iterables: _t.Iterable[_T1]) -> zip_longest[_t.Tuple[_t.Optional[_T1], ...]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /, *iterables: _t.Iterable[_T1], fillvalue: _S) -> zip_longest[_t.Tuple[_t.Union[_T1, _S], ...]]: ...
_coconut_zip_longest = zip_longest


class filter(_builtins.filter[_T]):
    """Coconut's enhanced filter. Supports reversed, in, .count(), .index(), fmap, repr, multiple iteration
    (when the underlying iterable can be iterated over multiple times), and the func/iter attributes."""
    func: _t.Optional[_t.Callable[[_t.Any], _t.Any]]
    iter: _t.Iterable[_t.Any]
    @_t.overload
    def __new__(cls, function: _t.Optional[_coconut_is_not_none], iterable: _t.Iterable[_t.Optional[_T]]) -> filter[_T]: ...
    # (operator sections, e.g. (. > 0) and (0 < .), are never type guards, but their generic __call__ overloads
    #  could match the TypeGuard overloads, which made pyright give e.g. xs |> filter$(. > 0) elements of type Any; so could
    #  partials that return Any, which are also partials that return bool, unlike partials of type guards)
    @_t.overload
    def __new__(cls, function: _t.Union[__coconut.operator._coconut_complex_partial_of[bool], __coconut.operator._coconut_left_section[_t.Any]], iterable: _t.Iterable[_T]) -> filter[_T]: ...
    # (the same goes for anything else that returns Any, such as a composition like .age ..> (. > 0))
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T], _coconut_unknown], iterable: _t.Iterable[_T]) -> filter[_T]: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_S], _TypeGuard[_T]], iterable: _t.Iterable[_S]) -> filter[_T]: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_S], _TypeIs[_T]], iterable: _t.Iterable[_S]) -> filter[_T]: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T], object], iterable: _t.Iterable[_T]) -> filter[_T]: ...
    def __iter__(self) -> _t.Iterator[_T]: ...  # type: ignore[override]
    def __reversed__(self) -> filter[_T]: ...
    def __copy__(self) -> filter[_T]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_T], _U]) -> map[_U]: ...
_coconut_filter = filter


class enumerate(_builtins.enumerate[_T]):
    """Coconut's enhanced enumerate. Supports len, indexing, slicing, in, .count(), .index(), fmap, repr,
    multiple iteration (when the underlying iterable can be iterated over multiple times),
    and the iter/start attributes."""
    iter: _t.Iterable[_T]
    start: int
    def __new__(cls, iterable: _t.Iterable[_T], start: _SupportsIndex = 0) -> enumerate[_T]: ...
    def __iter__(self) -> _t.Iterator[_t.Tuple[int, _T]]: ...  # type: ignore[override]
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _t.Tuple[int, _T]: ...
    @_t.overload
    def __getitem__(self, index: slice) -> enumerate[_T]: ...
    def __len__(self) -> int: ...
    def __copy__(self) -> enumerate[_T]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_t.Tuple[int, _T]], _U]) -> map[_U]: ...
_coconut_enumerate = enumerate


class reversed(_coconut_has_iter[_Tco]):
    """Coconut's enhanced reversed. Supports len, indexing, slicing, in, .count(), .index(),
    fmap, repr, multiple iteration (when the underlying iterable can be iterated over
    multiple times), and the iter attribute.

    As with Python's reversed, next() takes items from it one at a time (from a separate
    iterator, so that iterating over it still gives every item). Additionally, reversed(range(...)) returns a range, and reversing anything other than a
    list or a tuple that defines __reversed__ just calls its __reversed__ method (e.g. reversing
    a Coconut map gives back a map). Sequences are always typed as producing a reversed object."""
    @_t.overload
    def __new__(cls, iterable: range) -> range: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, iterable: _t.Sequence[_Tco]) -> reversed[_Tco]: ...
    @_t.overload
    def __new__(cls, iterable: _SupportsReversed[_S]) -> _S: ...  # type: ignore[misc]
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _t.Iterable[_Tco]: ...
    def __reversed__(self) -> _t.Iterable[_Tco]: ...
    def __len__(self) -> int: ...
    def __contains__(self, elem: object) -> bool: ...
    def __copy__(self) -> reversed[_Tco]: ...
    def __next__(self) -> _Tco: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the reversed iterable."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of elem in the reversed iterable."""
        ...
_coconut_reversed = reversed


# starmap.using_processes/using_threads return process_map/thread_map objects
class _coconut_starmap_using_processes(_t.Protocol):
    """starmap.using_processes(function, iterable, **kwargs) is starmap(function, iterable, map_using=process_map$(**kwargs))."""
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1], _T], iterable: _t.Iterable[_t.Tuple[_T1]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2], _T], iterable: _t.Iterable[_t.Tuple[_T1, _T2]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3], _T], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3, _T4], _T], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3, _T4]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[..., _T], iterable: _t.Iterable[_t.Iterable[_t.Any]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> process_map[_T]: ...

class _coconut_starmap_using_threads(_t.Protocol):
    """starmap.using_threads(function, iterable, **kwargs) is starmap(function, iterable, map_using=thread_map$(**kwargs))."""
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1], _T], iterable: _t.Iterable[_t.Tuple[_T1]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2], _T], iterable: _t.Iterable[_t.Tuple[_T1, _T2]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3], _T], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[[_T1, _T2, _T3, _T4], _T], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3, _T4]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...
    @_t.overload
    def __call__(self, function: _t.Callable[..., _T], iterable: _t.Iterable[_t.Iterable[_t.Any]], *, chunksize: int = 1, stream: bool = False, ordered: bool = True, timeout: _t.Optional[float] = None) -> thread_map[_T]: ...


class starmap(_itertools.starmap[_Tco]):
    """Coconut's enhanced version of itertools.starmap. Supports len, indexing, slicing,
    reversed, in, .count(), .index(), fmap, repr, multiple iteration (when the underlying
    iterable can be iterated over multiple times), keyword arguments, and the func/iter attributes.

    If map_using is passed, instead returns map_using(args => function(*args), iterable)
    (e.g. map_using=process_map), using a function that can be pickled if function can be.
    starmap.using_processes/starmap.using_threads do that with process_map/thread_map."""
    func: _t.Callable[..., _Tco]
    iter: _t.Iterable[_t.Iterable[_t.Any]]
    using_processes: _t.ClassVar[_coconut_starmap_using_processes]
    using_threads: _t.ClassVar[_coconut_starmap_using_threads]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1], _Tco], iterable: _t.Iterable[_t.Tuple[_T1]], *, map_using: None = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2], _Tco], iterable: _t.Iterable[_t.Tuple[_T1, _T2]], *, map_using: None = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3], _Tco], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3]], *, map_using: None = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3, _T4], _Tco], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3, _T4]], *, map_using: None = None) -> _Self: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[..., _Tco], iterable: _t.Iterable[_t.Iterable[_t.Any]], *, map_using: None = None) -> _Self: ...
    # with map_using, starmap returns whatever map_using does
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1], _S], iterable: _t.Iterable[_t.Tuple[_T1]], *, map_using: _t.Callable[..., _t.Iterable[_t.Any]]) -> _t.Iterable[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2], _S], iterable: _t.Iterable[_t.Tuple[_T1, _T2]], *, map_using: _t.Callable[..., _t.Iterable[_t.Any]]) -> _t.Iterable[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3], _S], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3]], *, map_using: _t.Callable[..., _t.Iterable[_t.Any]]) -> _t.Iterable[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[[_T1, _T2, _T3, _T4], _S], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3, _T4]], *, map_using: _t.Callable[..., _t.Iterable[_t.Any]]) -> _t.Iterable[_S]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, function: _t.Callable[..., _S], iterable: _t.Iterable[_t.Iterable[_t.Any]], *, map_using: _t.Callable[..., _t.Iterable[_t.Any]]) -> _t.Iterable[_S]: ...  # type: ignore[misc]
    def __iter__(self) -> _t.Iterator[_Tco]: ...  # type: ignore[override]
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _Self: ...
    def __reversed__(self) -> _Self: ...
    def __len__(self) -> int: ...
    def __copy__(self) -> _Self: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> starmap[_U]: ...
_coconut_starmap = starmap


class _coconut_base_while(_coconut_has_iter[_T]):
    """Base class for Coconut's takewhile and dropwhile."""
    func: _t.Callable[[_T], object]
    def __copy__(self) -> _Self: ...
    def __hash__(self) -> int: ...
    def __contains__(self, elem: object) -> bool: ...
    def __next__(self) -> _T:
        """Take the next item from a separate iterator over the object, which doesn't change what iterating over it gives."""
        ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...


class takewhile(_coconut_base_while[_T]):
    """Coconut's enhanced version of itertools.takewhile. Supports in, .count(), .index(), fmap,
    repr, pickling, multiple iteration (when the underlying iterable can be iterated over
    multiple times), keyword arguments, and the func/iter attributes."""
    # (see filter; dropwhile can't narrow what it gives, since that can have anything in it after the first item)
    @_t.overload
    def __new__(cls, predicate: _coconut_is_not_none, iterable: _t.Iterable[_t.Optional[_T]]) -> takewhile[_T]: ...
    @_t.overload
    def __new__(cls, predicate: _t.Union[__coconut.operator._coconut_complex_partial_of[bool], __coconut.operator._coconut_left_section[_t.Any]], iterable: _t.Iterable[_T]) -> takewhile[_T]: ...
    @_t.overload
    def __new__(cls, predicate: _t.Callable[[_T], _coconut_unknown], iterable: _t.Iterable[_T]) -> takewhile[_T]: ...
    @_t.overload
    def __new__(cls, predicate: _t.Callable[[_S], _TypeGuard[_T]], iterable: _t.Iterable[_S]) -> takewhile[_T]: ...
    @_t.overload
    def __new__(cls, predicate: _t.Callable[[_S], _TypeIs[_T]], iterable: _t.Iterable[_S]) -> takewhile[_T]: ...
    @_t.overload
    def __new__(cls, predicate: _t.Callable[[_T], object], iterable: _t.Iterable[_T]) -> takewhile[_T]: ...
    # (here and in dropwhile, this is for the language server, which looks for the _T that it gives here)
    def __iter__(self) -> _t.Iterator[_T]: ...


class dropwhile(_coconut_base_while[_T]):
    """Coconut's enhanced version of itertools.dropwhile. Supports in, .count(), .index(), fmap,
    repr, pickling, multiple iteration (when the underlying iterable can be iterated over
    multiple times), keyword arguments, and the func/iter attributes."""
    def __new__(cls, predicate: _t.Callable[[_T], object], iterable: _t.Iterable[_T]) -> dropwhile[_T]: ...
    def __iter__(self) -> _t.Iterator[_T]: ...


@_t.overload
def tee(iterable: _Treiterable, n: int = 2) -> _t.Tuple[_Treiterable, ...]: ...
@_t.overload
def tee(iterable: _t.Iterator[_T], n: int = 2) -> _t.Tuple[_t.Iterator[_T], ...]: ...
@_t.overload
def tee(iterable: _t.Iterable[_T], n: int = 2) -> _t.Tuple[_t.Iterable[_T], ...]:
    """Coconut's optimized version of itertools.tee.

    Reiterable objects (Sequences, Mappings, Sets, reiterables, and iterate/unfold objects) are returned unchanged
    (n times), copyable iterators are copied, and everything else uses itertools.tee."""
    ...
_coconut_tee = tee


@_t.overload
def reduce(function: _t.Callable[[_T, _S], _T], iterable: _t.Iterable[_S], initial: _T) -> _T: ...
@_t.overload
def reduce(function: _t.Callable[[_T, _T], _T], iterable: _t.Iterable[_T]) -> _T:
    """Coconut's version of functools.reduce, which additionally supports keyword arguments."""
    ...


class scan(_coconut_has_iter[_Tco]):
    """Reduce func over iterable, yielding intermediate results,
    optionally starting from initial."""
    func: _t.Callable[[_t.Any, _t.Any], _Tco]
    initial: _t.Any
    @_t.overload
    def __new__(cls, function: _t.Callable[[_Tco, _Tco], _Tco], iterable: _t.Iterable[_Tco]) -> scan[_Tco]: ...
    @_t.overload
    def __new__(cls, function: _t.Callable[[_Tco, _T], _Tco], iterable: _t.Iterable[_T], initial: _Tco) -> scan[_Tco]: ...
    def __len__(self) -> int: ...
    def __copy__(self) -> scan[_Tco]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
_coconut_scan = scan


class _coconut_count(_t.Iterable[_T]):
    """count(start, step) returns an infinite iterator starting at start and increasing by step.

    If step is None or 0, count behaves like itertools.repeat."""
    start: _T
    step: _t.Optional[_T]
    @_t.overload
    def __new__(cls, start: int = 0, step: _t.Optional[int] = 1) -> _coconut_count[int]: ...
    @_t.overload
    def __new__(cls, start: _T, step: _t.Optional[_T] = ...) -> _coconut_count[_T]: ...
    def __iter__(self) -> _t.Iterator[_T]: ...
    def __contains__(self, elem: object) -> bool: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _T: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _t.Iterable[_T]: ...
    def __reversed__(self) -> _coconut_count[_T]: ...
    def __hash__(self) -> int: ...
    def count(self, elem: object) -> int | float:
        """Count the number of times elem appears in the count."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of elem in the count."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_T], _U]) -> map[_U]: ...
# necessary since we define .count()
count = _coconut_count


# what fmap returns for asynchronous iterables
class _coconut_amap(_t.AsyncIterator[_T]):
    async def __anext__(self) -> _T: ...
    async def aclose(self) -> None:
        """Close the asynchronous iterable being mapped over, if it can be closed."""
        ...


class cycle(_coconut_has_iter[_Tco]):
    """cycle is a modified version of itertools.cycle with a times parameter
    that controls the number of times to cycle through the given iterable
    before stopping."""
    times: _t.Optional[int]
    def __new__(
        cls,
        iterable: _t.Iterable[_Tco],
        times: _t.Optional[_SupportsIndex] = None,
    ) -> cycle[_Tco]: ...
    def __contains__(self, elem: object) -> bool: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> map[_Tco]: ...
    def __hash__(self) -> int: ...
    def count(self, elem: object) -> int | float:
        """Count the number of times elem appears in the cycle."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of elem in the cycle."""
        ...
    def __copy__(self) -> cycle[_Tco]: ...
    def __len__(self) -> int: ...
    def __reversed__(self) -> cycle[_Tco]: ...
_coconut_cycle = cycle


class _coconut_lazy_slice(_t.Iterable[_Tco]):
    """A lazy slice of a reiterable, which can be iterated over multiple times.

    Gives the elements of iter at indices start, start + step, start + 2*step, ...,
    either exactly length of them or, if length is None, those before index stop (if not None).
    If length is None, step must be positive, and if start or stop is negative, then the slice is
    computed anew from a new iterator over iter each time it's iterated over."""
    iter: _t.Iterable[_Tco]
    start: int
    stop: _t.Optional[int]
    step: int
    length: _t.Optional[int]
    def __iter__(self) -> _t.Iterator[_Tco]: ...
    def __len__(self) -> int: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _t.Iterable[_Tco]: ...
    def __reversed__(self) -> _coconut_lazy_slice[_Tco]: ...
    def __copy__(self) -> _coconut_lazy_slice[_Tco]: ...
    def __hash__(self) -> int: ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> map[_U]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the slice."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the slice."""
        ...


class iterate(_t.Iterable[_T]):
    """iterate(func, seed) returns the infinite iterator seed, func(seed), func(func(seed)), ...
    (starting from None if no seed is passed).

    If times is passed, only the first times elements are produced (so func is called times - 1 times),
    which additionally enables len, reversed, and negative indices.

    Iterating over an iterate object again starts over from seed, so func should be pure.
    Indexing and slicing are efficient: iterate(func, seed)$[n] just applies func n times."""
    func: _t.Callable[[_T], _T]
    seed: _T
    times: _t.Optional[int]
    @_t.overload
    def __new__(
        cls,
        func: _t.Callable[[_T], _T],
        seed: _T,
        times: _t.Optional[_SupportsIndex] = None,
    ) -> iterate[_T]: ...
    # (for MyPy, which only goes by the type of seed, as in iterate((. |?> f), seed))
    @_t.overload
    def __new__(
        cls,
        func: _t.Callable[[_t.Optional[_T]], _t.Optional[_T]],
        seed: _T,
        times: _t.Optional[_SupportsIndex] = None,
    ) -> iterate[_t.Optional[_T]]: ...
    @_t.overload
    def __new__(
        cls,
        func: _t.Callable[[_t.Optional[_T]], _T],
        seed: None = None,
        times: _t.Optional[_SupportsIndex] = None,
    ) -> iterate[_t.Optional[_T]]: ...
    def __iter__(self) -> _t.Iterator[_T]: ...
    def __len__(self) -> int: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _T: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _coconut_lazy_slice[_T]: ...
    def __reversed__(self) -> _coconut_lazy_slice[_T]: ...
    def __copy__(self) -> iterate[_T]: ...
    def __hash__(self) -> int: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterate (requires times to be passed)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterate (if times isn't passed, never returns when elem never appears)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_T], _U]) -> map[_U]: ...


class unfold(_t.Iterable[_Tco]):
    """unfold(func, seed) builds an iterator from a state, starting from seed (or None if no seed is passed).

    func(state) should return (value, next_state) to yield value and continue from next_state,
    or None to stop. For example, the digits of 1234 from the right are
        unfold(n => None if n == 0 else (n % 10, n // 10), 1234)

    Iterating over an unfold object again starts over from seed, so func should be pure."""
    func: _t.Callable[[_t.Any], _t.Optional[_t.Tuple[_Tco, _t.Any]]]
    seed: _t.Any
    @_t.overload
    def __new__(
        cls,
        func: _t.Callable[[_S], _t.Optional[_t.Tuple[_Tco, _S]]],
        seed: _S,
    ) -> unfold[_Tco]: ...
    @_t.overload
    def __new__(
        cls,
        func: _t.Callable[[_t.Optional[_S]], _t.Optional[_t.Tuple[_Tco, _S]]],
        seed: None = None,
    ) -> unfold[_Tco]: ...
    def __iter__(self) -> _t.Iterator[_Tco]: ...
    @_t.overload
    def __iter_getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __iter_getitem__(self, index: slice) -> _t.Iterable[_Tco]: ...
    def __copy__(self) -> unfold[_Tco]: ...
    def __hash__(self) -> int: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the unfold (never returns if the unfold is infinite)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the unfold (never returns if the unfold is infinite and elem never appears)."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> map[_U]: ...


class groupsof(_coconut_has_iter[_t.Tuple[_Tco, ...]]):
    """groupsof(size, iterable) splits iterable into groups (tuples) of the given size.

    If the length of the iterable is not divisible by size, the last group will be shorter.
    If that is not the desired behavior, fillvalue can be passed and will be used to pad the last group."""
    size: int
    fillvalue: _t.Any
    @_t.overload
    def __new__(
        cls,
        size: _SupportsIndex,
        iterable: _t.Iterable[_Tco],
    ) -> groupsof[_Tco]: ...
    @_t.overload
    def __new__(
        cls,
        size: _SupportsIndex,
        iterable: _t.Iterable[_T],
        fillvalue: _S,
    ) -> groupsof[_t.Union[_T, _S]]: ...
    def __hash__(self) -> int: ...
    def __copy__(self) -> groupsof[_Tco]: ...
    def __len__(self) -> int: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _t.Tuple[_Tco, ...]: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _coconut_lazy_slice[_t.Tuple[_Tco, ...]]: ...
    def __reversed__(self) -> _t.Iterable[_t.Tuple[_Tco, ...]]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
_coconut_groupsof = groupsof


class windowsof(_coconut_has_iter[_t.Tuple[_Tco, ...]]):
    """Produces an iterable that effectively mimics a sliding window over iterable of the given size.
    The step determines the spacing between windowsof.

    If the size is larger than the iterable, windowsof will produce an empty iterable.
    If that is not the desired behavior, fillvalue can be passed and will be used in place of missing values."""
    size: int
    fillvalue: _t.Any
    step: int
    @_t.overload
    def __new__(
        cls,
        size: _SupportsIndex,
        iterable: _t.Iterable[_Tco],
        *,
        step: _SupportsIndex = 1,
    ) -> windowsof[_Tco]: ...
    @_t.overload
    def __new__(
        cls,
        size: _SupportsIndex,
        iterable: _t.Iterable[_T],
        fillvalue: _S,
        step: _SupportsIndex = 1,
    ) -> windowsof[_t.Union[_T, _S]]: ...
    def __hash__(self) -> int: ...
    def __copy__(self) -> windowsof[_Tco]: ...
    def __len__(self) -> int: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _t.Tuple[_Tco, ...]: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _coconut_lazy_slice[_t.Tuple[_Tco, ...]]: ...
    def __reversed__(self) -> _t.Iterable[_t.Tuple[_Tco, ...]]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...
_coconut_windowsof = windowsof


class flatten(_coconut_has_iter[_Tco]):
    """Flatten an iterable of iterables into a single iterable.
    Only flattens the top level of the iterable unless levels is passed
    (levels=0 returns the iterable unchanged and levels=None flattens all levels,
    except that strings and bytes are treated as single items unless
    flatten_strings=True is passed, which flattens them into their characters or ints).

    Note that flatten does not support len or indexing (use iterator slicing instead)."""
    levels: _t.Optional[int]
    flatten_strings: bool
    @_t.overload
    def __new__(
        cls,
        iterable: _t.Iterable[_t.Iterable[_Tco]],
        levels: _t.Literal[1] = 1,
    ) -> flatten[_Tco]: ...
    @_t.overload
    def __new__(  # type: ignore[misc]
        cls,
        iterable: _Titer,
        levels: _t.Literal[0],
    ) -> _Titer: ...
    @_t.overload
    def __new__(
        cls,
        iterable: _t.Iterable[_t.Iterable[_t.Iterable[_Tco]]],
        levels: _t.Literal[2],
    ) -> flatten[_Tco]: ...
    @_t.overload
    def __new__(
        cls,
        iterable: _t.Iterable[_t.Any],
        levels: _t.Optional[_SupportsIndex],
        *,
        flatten_strings: bool = ...,
    ) -> flatten[_t.Any]: ...
    def __reversed__(self) -> _t.Iterable[_Tco]: ...
    def __hash__(self) -> int: ...
    def __copy__(self) -> flatten[_Tco]: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the flattened iterable."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of elem in the flattened iterable."""
        ...
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> _t.Union[flatten[_U], map[_U]]: ...  # type: ignore[override]
# (see _coconut_lazy_list)
def _coconut_flatten(iterable: _t.Iterable[_t.Iterable[_T]]) -> flatten[_T]: ...
def _coconut_chain(iterables: _t.Iterable[_t.Iterable[_T]]) -> flatten[_T]: ...


class cartesian_product(_t.Iterable[_Tco]):
    """Coconut's enhanced version of itertools.product. Supports len, indexing, slicing,
    reversed, in, .count(), .index(), fmap, repr, multiple iteration (when the underlying
    iterables can be iterated over multiple times), and the iters/repeat attributes.

    Additionally supports Cartesian products of numpy arrays (in which case a numpy
    array is returned instead)."""
    iters: _t.Tuple[_t.Iterable[_t.Any], ...]
    repeat: int
    @_t.overload
    def __new__(cls) -> cartesian_product[_t.Tuple[()]]: ...
    if not MYPY:  # (MyPy doesn't let __new__ return anything else)
        @_t.overload
        def __new__(cls, arr: _coconut_array, /, *arrs: _coconut_array, repeat: _SupportsIndex = 1) -> _t.Any: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /) -> cartesian_product[_t.Tuple[_T1]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /) -> cartesian_product[_t.Tuple[_T1, _T2]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /) -> cartesian_product[_t.Tuple[_T1, _T2, _T3]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /) -> cartesian_product[_t.Tuple[_T1, _T2, _T3, _T4]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /, *, repeat: _t.Literal[2]) -> cartesian_product[_t.Tuple[_T1, _T1]]: ...
    @_t.overload
    def __new__(cls, iter1: _t.Iterable[_T1], /, *, repeat: _t.Literal[3]) -> cartesian_product[_t.Tuple[_T1, _T1, _T1]]: ...
    @_t.overload
    def __new__(cls, *iterables: _t.Iterable[_T1], repeat: _SupportsIndex = 1) -> cartesian_product[_t.Tuple[_T1, ...]]: ...
    def __iter__(self) -> _t.Iterator[_Tco]: ...
    def __len__(self) -> int: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _Tco: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _coconut_lazy_slice[_Tco]: ...
    def __reversed__(self) -> _t.Iterable[_Tco]: ...
    def __contains__(self, elem: object) -> bool: ...
    def __copy__(self) -> cartesian_product[_Tco]: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the product."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the product."""
        ...
    @property
    def all_iters(self) -> _t.Iterator[_t.Iterable[_t.Any]]: ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> map[_U]: ...
_coconut_cartesian_product = cartesian_product


class multi_enumerate(_coconut_has_iter[_t.Tuple[_t.Tuple[int, ...], _t.Any]]):
    """Enumerate an iterable of iterables. Works like enumerate, but indexes
    through inner iterables and produces a tuple index representing the index
    in each inner iterable. Supports indexing.

    For numpy arrays, effectively equivalent to:
        it = np.nditer(iterable, flags=["multi_index", "refs_ok"])
        for x in it:
            yield it.multi_index, x

    Also supports len for numpy arrays and other arrays (those with __array_namespace__).
    """
    def __new__(cls, iterable: _t.Iterable[_t.Any]) -> multi_enumerate: ...
    @property
    def is_numpy(self) -> bool: ...
    @property
    def is_array(self) -> bool: ...
    @_t.overload
    def __getitem__(self, index: _SupportsIndex) -> _t.Tuple[_t.Tuple[int, ...], _t.Any]: ...
    @_t.overload
    def __getitem__(self, index: slice) -> _t.Iterable[_t.Tuple[_t.Tuple[int, ...], _t.Any]]: ...
    def __len__(self) -> int: ...
    def __copy__(self) -> multi_enumerate: ...
    def __contains__(self, elem: object) -> bool: ...
    def count(self, elem: object) -> int:
        """Count the number of times elem appears in the iterable (without using it up)."""
        ...
    def index(self, elem: object) -> int:
        """Find the index of the first occurrence of elem in the iterable (without using it up)."""
        ...


def consume(
    iterable: _t.Iterable[_T],
    keep_last: _t.Optional[int] = 0,
) -> _t.Deque[_T]:
    """consume(iterable, keep_last) fully exhausts iterable and returns the last keep_last elements."""
    ...


# -----------------------------------------------------------------------------------------------------------------------
# FUNCTION BUILT-INS:
# -----------------------------------------------------------------------------------------------------------------------

@_t.overload
def call(_func: _t.Callable[_P, _T], /, *args: _P.args, **kwargs: _P.kwargs) -> _T:
    """Function application operator function.

    Equivalent to:
        def call(f, /, *args, **kwargs) = f(*args, **kwargs).
    """
    ...
# (Pyright can only use the above for calls of call itself, not for passing it as a function of a given number of arguments)
@_t.overload
def call(_func: _t.Callable[[_T1], _T], _x: _T1, /) -> _T: ...
@_t.overload
def call(_func: _t.Callable[[_T1, _T2], _T], _x: _T1, _y: _T2, /) -> _T: ...
@_t.overload
def call(_func: _t.Callable[[_T1, _T2, _T3], _T], _x: _T1, _y: _T2, _z: _T3, /) -> _T: ...
@_t.overload
def call(_func: _t.Callable[[], _T], /) -> _T: ...

_coconut_tail_call = call
of = _deprecated("use call instead")(call)


class _coconut_SupportsResult(_t.Protocol[_Tco]):
    @property
    def result(self) -> _t.Optional[_Tco]: ...

_Tco_error = _TypeVar("_Tco_error", bound=BaseException, covariant=True, default=BaseException)

class _coconut_ExpectedConstructor(_t.Generic[_Tco, _Tco_error]):
    """What constructs an Expected, which has to be in a base class of it that comes before tuple, since MyPy ignores what the type
    variables are in the type that __new__ returns if that's the class that it's defined in."""
    # (with Expected's own type variables, so that Expected[int](...), and subclasses of Expected[int], check the result that
    #  they're given)
    # (the error of an Expected with a result is Any, so that it can be used as one with any type of error, as it couldn't be if
    #  that were a BaseException, and so that a variable that starts out as one can still be set to one with an error, as it
    #  couldn't be if that were a NoReturn)
    @_t.overload
    def __new__(
        cls,
        result: _Tco,
        error: None = None,
    ) -> Expected[_Tco, _t.Any]: ...
    @_t.overload
    def __new__(
        cls,
        result: None = None,
        *,
        error: _Tco_error,
    ) -> Expected[_t.NoReturn, _Tco_error]: ...
    @_t.overload
    def __new__(
        cls,
        result: None,
        error: _Tco_error,
    ) -> Expected[_t.NoReturn, _Tco_error]: ...

if MYPY:
    class _coconut_ExpectedPattern(__coconut.data_pattern):
        """What MyPy sees positional patterns for Expected match (see data_pattern in the _coconut stub)."""
        __match_args__ = ("_coconut_result", "_coconut_error")
        # (as in _coconut_patterns below)
        @property
        def _coconut_result(self) -> _t.Any: ...
        @property
        def _coconut_error(self) -> _t.Any: ...
        # (what keyword patterns match)
        @property
        def _coconut_named_result(self) -> _t.Any: ...
        @property
        def _coconut_named_error(self) -> _t.Any: ...
    class _coconut_ExpectedWithPattern(__coconut.data_with_pattern, _coconut_ExpectedPattern, _t.Generic[_Tco, _Tco_error]):
        @property
        def _coconut_result(self) -> _Tco: ...
        @property
        def _coconut_error(self) -> _t.Optional[_Tco_error]: ...
        @property
        def _coconut_named_result(self) -> _Tco: ...
        @property
        def _coconut_named_error(self) -> _Tco_error: ...
        @property
        def _coconut_data_pattern(self) -> _t.Type[_coconut_ExpectedPattern]: ...
        # (MyPy takes a Type[...] to possibly be a subclass, so that not all Expecteds match a positional pattern, but they are all
        #  instances of Expected)
        _coconut_is_own_isinstance_class: bool
        @property
        def _coconut_named_data_pattern(self) -> _t.Type[_coconut_ExpectedPattern]: ...
        @property
        def _coconut_matched_any(self) -> Expected[_t.Any, _t.Any]: ...
else:
    class _coconut_ExpectedWithPattern(_t.Generic[_Tco, _Tco_error]): ...

class Expected(
    _coconut_ExpectedConstructor[_Tco, _Tco_error],
    _t.Tuple[_t.Optional[_Tco], _t.Optional[_Tco_error]],
    _coconut_ExpectedWithPattern[_Tco, _Tco_error],
    _t.Generic[_Tco, _Tco_error],
):
    '''Coconut's Expected built-in is a Coconut data that represents a value
    that may or may not be an error, similar to Haskell's Either.

    Effectively equivalent to:
        NOT_GIVEN = sentinel("NOT_GIVEN")

        data Expected[T, E <: BaseException = BaseException](result: T? = None, error: E? = None):
            def __new__(cls, result: T? | NOT_GIVEN = NOT_GIVEN, error: E? = None):
                if result is NOT_GIVEN and error is None:
                    raise TypeError("Expected must have either a result or an error")
                if result is not NOT_GIVEN and error is not None:
                    raise TypeError("Expected cannot have both a result and an error")
                return makedata(cls, None if result is NOT_GIVEN else result, error)
            def __repr__(self) -> str:
                if self.result is None and self.error is not None:
                    return f"{self.__class__.__name__}(error={self.error!r})"
                return super().__repr__()
            def __bool__(self) -> bool:
                return self.error is None
            def __fmap__[U](self, func: T -> U) -> Expected[U, E]:
                """Maps func over the result if it exists.

                __fmap__ should be used directly only when fmap is not available (e.g. when consuming an Expected in vanilla Python).
                """
                return self.__class__(func(self.result)) if self else self
            def and_then[U, F <: BaseException](self, func: T -> Expected[U, F]) -> Expected[U, E | F]:
                """Maps a T -> Expected[U] over an Expected[T] to produce an Expected[U].
                Implements a monadic bind. Equivalent to fmap ..> .join()."""
                return self |> fmap$(func) |> .join()
            def join[F <: BaseException](self: Expected[Expected[T, F], E]) -> Expected[T, E | F]:
                """Monadic join. Converts Expected[Expected[T]] to Expected[T]."""
                if not self:
                    return self
                if not self.result `isinstance` Expected:
                    raise TypeError("Expected.join() requires an Expected[Expected[_]]")
                return self.result
            def map_error[F <: BaseException](self, func: E -> F) -> Expected[T, F]:
                """Maps func over the error if it exists."""
                return self if self else self.__class__(error=func(self.error))
            def handle[U, F <: BaseException](self, err_type: type[F], handler: F -> U) -> Expected[T | U, E]:
                """Recover from the given err_type by calling handler on the error to determine the result."""
                if not self and isinstance(self.error, err_type):
                    return self.__class__(handler(self.error))
                return self
            def expect_error[F <: BaseException](self, *err_types: type[F]) -> Expected[T, F]:
                """Raise any errors that do not match the given error types."""
                if not self and not isinstance(self.error, err_types):
                    raise self.error
                return self
            def unwrap(self) -> T:
                """Unwrap the result or raise the error."""
                if not self:
                    raise self.error
                return self.result
            def or_else[U, F <: BaseException](self, func: E -> Expected[U, F]) -> Expected[T | U, F]:
                """Return self if no error, otherwise return the result of evaluating func on the error."""
                if self:
                    return self
                got = func(self.error)
                if not got `isinstance` Expected:
                    raise TypeError("Expected.or_else() requires a function that returns an Expected")
                return got
            def result_or_else[U](self, func: E -> U) -> T | U:
                """Return the result if it exists, otherwise return the result of evaluating func on the error."""
                return self.result if self else func(self.error)
            def result_or[U](self, default: U) -> T | U:
                """Return the result if it exists, otherwise return the default.

                Since .result_or() completely silences errors, it is highly recommended that you
                call .expect_error() first to explicitly declare what errors you are okay silencing.
                """
                return self.result if self else default

    In this stub, an Expected constructed with an error is typed as Expected[NoReturn, E], which (since Expected is
    covariant) is compatible with Expected[T, E] for any T, and one constructed with a result as Expected[T, Any].
    '''
    __slots__ = ()
    _coconut_is_data: bool
    __match_args__ = ("result", "error")
    _coconut_data_defaults: _t.Mapping[int, None] = ...
    @property
    def _coconut_pattern_class(self) -> _coconut_patterns.Expected[_t.Any, _t.Any]: ...
    # (MyPy uses the tuple itself, whose types isinstance(x, Expected) keeps when it makes _Tco and _Tco_error into Any, so that it
    #  can tell which types of error a match doesn't handle)
    if not MYPY:
        @property
        def _coconut_pattern_fields(self) -> _coconut_patterns.fields.Expected[_Tco, _t.Optional[_Tco_error]]: ...
    @property
    def result(self) -> _t.Optional[_Tco]: ...
    @property
    def error(self) -> _t.Optional[_Tco_error]: ...
    def __bool__(self) -> bool: ...
    # (this is only here to keep Expected from being a _coconut_SupportsFmapOver, since that would make MyPy see two overloads of
    #  fmap that match, which makes it a lot slower and less precise)
    def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_Tco], _U]) -> Expected[_U, _Tco_error]:
        """Maps func over the result if it exists.

        __fmap__ should be used directly only when fmap is not available (e.g. when consuming an Expected in vanilla Python).
        """
        ...
    def and_then(self, func: _t.Callable[[_Tco], Expected[_U, _Texc]]) -> Expected[_U, _t.Union[_Tco_error, _Texc]]:
        """Maps a T -> Expected[U] over an Expected[T] to produce an Expected[U].
        Implements a monadic bind. Equivalent to fmap ..> .join()."""
        ...
    def join(self: _coconut_SupportsResult[Expected[_T, _Texc]]) -> Expected[_T, _t.Union[_Tco_error, _Texc]]:
        """Monadic join. Converts Expected[Expected[T]] to Expected[T]."""
        ...
    def map_error(self, func: _t.Callable[[_Tco_error], _Texc]) -> Expected[_Tco, _Texc]:
        """Maps func over the error if it exists."""
        ...
    def handle(
        self,
        err_type: _t.Union[_t.Type[_Texc], _t.Tuple[_t.Union[_t.Type[_Texc], _coconut._TypeAlias, _t._SpecialForm], ...], _coconut._TypeAlias, _t._SpecialForm],
        handler: _t.Callable[[_Texc], _U],
    ) -> Expected[_t.Union[_Tco, _U], _Tco_error]:
        """Recover from the given err_type by calling handler on the error to determine the result."""
        ...
    if MYPY:
        # (when it's given several types, MyPy would otherwise only find a base class of all of them)
        @_t.overload
        def expect_error(self, _err1: _t.Type[_Texc], _err2: _t.Type[_Texc2], /) -> Expected[_Tco, _t.Union[_Texc, _Texc2]]: ...
        @_t.overload
        def expect_error(self, _err1: _t.Type[_Texc], _err2: _t.Type[_Texc2], _err3: _t.Type[_Texc3], /) -> Expected[_Tco, _t.Union[_Texc, _Texc2, _Texc3]]: ...
        @_t.overload
        def expect_error(self, *err_types: _t.Type[_Texc]) -> Expected[_Tco, _Texc]: ...
        @_t.overload
        def expect_error(self, *err_types: _t.Union[_t.Type[BaseException], _coconut._TypeAlias, _t._SpecialForm]) -> Expected[_Tco, _t.Any]: ...
    else:
        def expect_error(self, *err_types: _t.Union[_t.Type[_Texc], _coconut._TypeAlias, _t._SpecialForm]) -> Expected[_Tco, _Texc]:
            """Raise any errors that do not match the given error types."""
            ...
    def unwrap(self) -> _Tco:
        """Unwrap the result or raise the error."""
        ...
    def or_else(self, func: _t.Callable[[_Tco_error], Expected[_U, _Texc]]) -> Expected[_t.Union[_Tco, _U], _Texc]:
        """Return self if no error, otherwise return the result of evaluating func on the error."""
        ...
    def result_or_else(self, func: _t.Callable[[_Tco_error], _U]) -> _t.Union[_Tco, _U]:
        """Return the result if it exists, otherwise return the result of evaluating func on the error."""
        ...
    def result_or(self, default: _U) -> _t.Union[_Tco, _U]:
        """Return the result if it exists, otherwise return the default.

        Since .result_or() completely silences errors, it is highly recommended that you
        call .expect_error() first to explicitly declare what errors you are okay silencing.
        """
        ...

_coconut_Expected = Expected

_coconut_ExpectedOf = Expected[_Tco, _Tco_error]

class _coconut_patterns:
    """What type checkers see as the class in patterns for a data type whose fields have narrower types in them (see
    _DataTypeWithPattern in the _coconut stub), under the same name, since that's what their messages show."""
    class Expected(_coconut_ExpectedOf[_Tco, _Tco_error], _t.Generic[_Tco, _Tco_error]):
        """An Expected(res) pattern only matches if there's no error, and an Expected(error=err) pattern only if there's no result, so
        err is only None for a result of None if there wasn't an Expected(res) case first."""
        __match_args__ = ("result", "_coconut_error_or_none")
        @property
        def result(self) -> _Tco: ...
        @property
        def error(self) -> _Tco_error: ...
        @property
        def _coconut_error_or_none(self) -> _t.Optional[_Tco_error]: ...
    class fields:
        """What type checkers see as the tuple of the fields that positional patterns match, also under the same name (which is how
        Coconut knows that an error about there not being that many fields is about a pattern that never matches)."""
        class Expected(_t.Tuple[_Tco, _Uco], _t.Generic[_Tco, _Uco]): ...


@_t.overload
def safe_call(_func: _t.Callable[_P, _T], /, *args: _P.args, **kwargs: _P.kwargs) -> Expected[_T, Exception]:
    """safe_call is a version of call that catches any Exceptions and
    returns an Expected containing either the result or the error.

    Equivalent to:
        def safe_call(f, /, *args, **kwargs):
            try:
                return Expected(f(*args, **kwargs))
            except Exception as err:
                return Expected(error=err)
    """
    ...
# (as for call above; MyPy can also only partially apply safe_call to a function with these)
# (their ... goes on its own line since jedi before 0.18, which the language server uses below Python 3.9, reads a one-line
#  def f(x, /) -> Name[T]: ... as the annotated assignment Name[T]: ..., which breaks its completions)
@_t.overload
def safe_call(_func: _t.Callable[[_T1], _T], _x: _T1, /) -> Expected[_T, Exception]:
    ...
@_t.overload
def safe_call(_func: _t.Callable[[_T1, _T2], _T], _x: _T1, _y: _T2, /) -> Expected[_T, Exception]:
    ...
@_t.overload
def safe_call(_func: _t.Callable[[_T1, _T2, _T3], _T], _x: _T1, _y: _T2, _z: _T3, /) -> Expected[_T, Exception]:
    ...
@_t.overload
def safe_call(_func: _t.Callable[[], _T], /) -> Expected[_T, Exception]:
    ...
# (and Pyright can't use any of those when _func is an operator section, which is overloaded)
if not MYPY:
    @_t.overload
    def safe_call(_func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], _x: _t.Any, /) -> Expected[_t.Any, Exception]:
        ...


# based on call above, but only supports positional arguments (and allows coefficients)
@_t.overload
def _coconut_call_or_coefficient(
    _func: _t.Callable[[], _U],
) -> _U: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _t.Callable[[_T], _U],
    _x: _T,
) -> _U: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _t.Callable[[_T, _U], _V],
    _x: _T,
    _y: _U,
) -> _V: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _t.Callable[[_T, _U, _V], _W],
    _x: _T,
    _y: _U,
    _z: _V,
) -> _W: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _t.Callable[..., _T],
    *args: _t.Any,
) -> _T: ...
# (an array can be multiplied with something of another type, which gives an array, though not always one of the same type)
@_t.overload
def _coconut_call_or_coefficient(
    _func: _Tarray,
    *args: _Tarray,
) -> _Tarray: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _coconut_array,
    *args: _t.Any,
) -> _t.Any: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _t.Union[complex, _t.SupportsFloat],
    _x: _coconut_array,
    *args: _t.Any,
) -> _t.Any: ...
@_t.overload
def _coconut_call_or_coefficient(
    _func: _T,
    *args: _T,
) -> _T: ...


@_t.overload
def recursive_generator(func: _t.Callable[_P, _Treiterable]) -> _t.Callable[_P, _Treiterable]: ...  # type: ignore[overload-overlap]
@_t.overload
def recursive_generator(func: _t.Callable[_P, _t.Iterable[_T]]) -> _t.Callable[_P, reiterable[_T]]:
    """Decorator that memoizes a generator (or any function that returns an iterator).
    Particularly useful for recursive generators, which may require recursive_generator to function properly.

    Calls with equal arguments return the same reiterable."""
    ...
recursive_iterator = recursive_generator


# Coconut's override is presented to type checkers as typing_extensions.override (as documented),
#  which is what makes MyPy/Pyright check that an overridden method actually exists. Note that
#  both MyPy and Pyright special-case override by its fully-qualified name (discarding its declared
#  return type), so no stub can additionally make the __override__ attribute it sets visible.
from typing_extensions import override as override


class _coconut_lru_cache_wrapper(_t.Generic[_P, _Tco]):
    """The memoized function returned by memoize. Has the same signature as the
    wrapped function, plus the functools.lru_cache methods."""
    __wrapped__: _t.Callable[_P, _Tco]
    def __call__(self, *args: _P.args, **kwargs: _P.kwargs) -> _Tco: ...
    def cache_info(self) -> _functools._CacheInfo: ...
    def cache_clear(self) -> None: ...
    if sys.version_info >= (3, 9):
        def cache_parameters(self) -> _functools._CacheParameters: ...
    def __copy__(self) -> _Self: ...
    def __deepcopy__(self, memo: _t.Any, /) -> _Self: ...
    @_t.overload
    def __get__(self, obj: None, objtype: _t.Optional[type] = None) -> _Self: ...
    @_t.overload
    def __get__(self: _coconut_lru_cache_wrapper[_Concatenate[_T, _Q], _U], obj: _T, objtype: _t.Optional[type] = None) -> _coconut_lru_cache_wrapper[_Q, _U]: ...

class _coconut_memoize_recursive_sentinel:
    """The type of memoize.RECURSIVE."""

class _coconut_memoize_func:
    """Decorator that memoizes a function, preventing it from being recomputed
    if it is called multiple times with the same arguments.

    memoize(maxsize=None, typed=False) works like functools.lru_cache (but with maxsize
    defaulting to None), memoize(func) is the same as memoize()(func), and
    memoize(maxsize=memoize.RECURSIVE) produces a memoized function whose cache is
    cleared after each top-level call returns."""
    RECURSIVE: _coconut_memoize_recursive_sentinel
    @_t.overload
    def __call__(self, user_function: _t.Callable[_P, _T], /) -> _coconut_lru_cache_wrapper[_P, _T]: ...
    @_t.overload
    def __call__(self, *, user_function: _t.Callable[_P, _T]) -> _coconut_lru_cache_wrapper[_P, _T]: ...
    @_t.overload
    def __call__(self, maxsize: _coconut_memoize_recursive_sentinel, typed: bool = False) -> _t.Callable[[_t.Callable[_P, _T]], _t.Callable[_P, _T]]: ...
    @_t.overload
    def __call__(self, maxsize: _t.Optional[int] = None, typed: bool = False) -> _t.Callable[[_t.Callable[_P, _T]], _coconut_lru_cache_wrapper[_P, _T]]: ...

memoize: _coconut_memoize_func


def _coconut_call_set_names(cls: object) -> None: ...


class _coconut_yield_from(_t.Generic[_T]):
    sent: _t.Any
    result: _t.Any
    def __init__(self, iterable: _t.Iterable[_T]) -> None: ...
    def __iter__(self) -> _coconut_yield_from[_T]: ...
    def __next__(self) -> _T: ...
    def next(self) -> _T: ...
    def throw(self, err: BaseException) -> None: ...
class _coconut_async_yield_from(_t.Generic[_T]):
    """Delegates from an async generator to an async iterable, for yield from in async generators (PEP 828)."""
    result: _t.Any
    def __init__(self, aiterable: _t.AsyncIterable[_T]) -> None: ...
    async def send(self, value: _t.Any) -> _t.Tuple[bool, _T]: ...
    async def throw(self, err: BaseException) -> _t.Tuple[bool, _T]: ...
# returning from an async generator below Python 3.16 yields this and then returns,
#  so type checkers should treat it as never yielding anything
def _coconut_async_gen_return(value: object) -> _t.NoReturn: ...
def _coconut_returning_async_gen(async_gen_func: _T) -> _T: ...
class _coconut_gen_return(StopIteration): ...
def _coconut_returning_gen(gen_func: _T) -> _T: ...


class _coconut_base_pattern_func:
    FunctionMatchError: _t.Type[MatchError]
    patterns: _t.List[_Callable]
    def __init__(self, *funcs: _Callable) -> None: ...
    def add_pattern(self, func: _Callable) -> None: ...
    def __call__(self, *args: _t.Any, **kwargs: _t.Any) -> _t.Any: ...

@_t.overload
def addpattern(
    base_func: _t.Callable[[_T], _U],
    *,
    allow_any_func: bool = False,
) -> _t.Callable[[_t.Callable[[_V], _W]], _t.Callable[[_t.Union[_T, _V]], _t.Union[_U, _W]]]: ...
@_t.overload
def addpattern(
    base_func: _t.Callable[..., _U],
    *,
    allow_any_func: bool = False,
) -> _t.Callable[[_t.Callable[..., _W]], _t.Callable[..., _t.Union[_U, _W]]]: ...
@_t.overload
def addpattern(
    base_func: _t.Callable[[_T], _U],
    _add_func: _t.Callable[[_V], _W],
    *,
    allow_any_func: bool = False,
) -> _t.Callable[[_t.Union[_T, _V]], _t.Union[_U, _W]]: ...
@_t.overload
def addpattern(
    base_func: _t.Callable[..., _T],
    _add_func: _t.Callable[..., _U],
    *,
    allow_any_func: bool = False,
) -> _t.Callable[..., _t.Union[_T, _U]]: ...
@_t.overload
def addpattern(
    base_func: _Callable,
    *add_funcs: _Callable,
    allow_any_func: bool = False,
) -> _t.Callable[..., _t.Any]:
    """Decorator to add new cases to a pattern-matching function (where the new case is checked last).

    Pass allow_any_func=True to allow any object as the base_func rather than just pattern-matching functions.
    If add_funcs are passed, addpattern(base_func, add_func) is equivalent to addpattern(base_func)(add_func).
    """
    ...

# what addpattern def uses: the combined function keeps base_func's signature (rather than going through addpattern's
#  overloads, which would make it take one argument), which MyPy requires when the two are definitions of the same name,
#  and returns what either function returns (when base_func might have a signature from its patterns, which only covers
#  base_func's patterns, the compiler passes it through _coconut_mark_as_match first, so that the combined function takes
#  anything; see Compiler.match_func_signature)
def _coconut_addpattern(
    base_func: _t.Callable[_P, _T],
    *,
    allow_any_func: bool = False,
) -> _t.Callable[[_t.Callable[..., _U]], _t.Callable[_P, _t.Union[_T, _U]]]: ...

@_deprecated("use addpattern instead")
def prepattern(
    base_func: _t.Callable[..., _T],
    *,
    allow_any_func: bool = False,
) -> _t.Callable[[_t.Callable[..., _U]], _t.Callable[..., _t.Union[_T, _U]]]:
    """DEPRECATED: use addpattern instead."""
    ...


# (pattern-matching functions take anything, and MyPy doesn't let methods be called on instances when their
#  first parameter is optional, as it is in pattern-matching functions, so they're typed by just what they return)
def _coconut_mark_as_match(func: _t.Callable[..., _T]) -> _t.Callable[..., _T]:
    return func

# (a pattern-matching __new__ calls its first parameter __cls and doesn't annotate it, and since nothing binds that parameter,
#  MyPy doesn't mind that it's optional, so a pattern-matching __new__ is seen as it's defined, which lets type checkers see
#  what it constructs; see Compiler.match_func_first_arg)
def _coconut_mark_new_as_match(func: _Tfunc) -> _Tfunc:
    return func

# (these also give the function the signature that inspect.signature shows for it, which type checkers don't look at;
#  see Compiler.get_match_params)
def _coconut_match_params(
    all_params: _t.Union[str, _t.Tuple[str, ...]],
    annotations: _t.Optional[_t.Dict[str, str]] = None,
    closure: _t.Optional[_t.Mapping[_t.Text, _t.Callable[[], _t.Any]]] = None,
    classdict: _t.Optional[_t.Mapping[_t.Text, _t.Any]] = None,
) -> _t.Callable[[_t.Callable[..., _T]], _t.Callable[..., _T]]: ...

def _coconut_new_match_params(
    all_params: _t.Union[str, _t.Tuple[str, ...]],
    annotations: _t.Optional[_t.Dict[str, str]] = None,
    closure: _t.Optional[_t.Mapping[_t.Text, _t.Callable[[], _t.Any]]] = None,
    classdict: _t.Optional[_t.Mapping[_t.Text, _t.Any]] = None,
) -> _t.Callable[[_Tfunc], _Tfunc]: ...


# (pattern-matching functions that aren't methods are redefined for type checkers as functions with the signature that
#  their patterns give them, decorated with _coconut_match_signature(<the function>) to return what the function returns;
#  see Compiler.match_func_signature)
def _coconut_match_signature(func: _t.Callable[..., _T], /) -> _t.Callable[[_t.Callable[_P, _t.Any]], _t.Callable[_P, _T]]: ...


class _coconut_lazy_annotations(_t.Dict[_t.Text, _t.Any]):
    """The __annotations__ of a function, class, or module, which (as in Python 3.14) are only evaluated when they're accessed."""


def _coconut_lazy_annotate_def(
    obj: _t.Any,
    classdict: _t.Optional[_t.Mapping[_t.Text, _t.Any]] = None,
    closure: _t.Union[None, _t.Mapping[_t.Text, _t.Callable[[], _t.Any]], _t.Callable[[], _t.Mapping[_t.Text, _t.Callable[[], _t.Any]]]] = None,
) -> None: ...


def _coconut_lazy_annotated(func: _Tfunc) -> _Tfunc: ...
def _coconut_lazy_annotated_method(func: _Tfunc) -> _Tfunc: ...
def _coconut_lazy_annotated_in(
    classdict: _t.Optional[_t.Mapping[_t.Text, _t.Any]],
    closure: _t.Callable[[], _t.Mapping[_t.Text, _t.Callable[..., _t.Any]]],
) -> _t.Callable[[_Tfunc], _Tfunc]: ...


def _coconut_lazy_annotate_namespace(
    namespace: _t.MutableMapping[_t.Text, _t.Any],
    globals: _t.Dict[_t.Text, _t.Any],
    closure: _t.Optional[_t.Mapping[_t.Text, _t.Callable[[], _t.Any]]] = None,
    string_annotations: bool = False,
    data_fields: _t.Tuple[_t.Text, ...] = (),
) -> None: ...


def _coconut_type_alias(
    name: _t.Text,
    source: _t.Text,
    globals: _t.Dict[_t.Text, _t.Any],
    classdict: _t.Optional[_t.Mapping[_t.Text, _t.Any]] = None,
    closure: _t.Optional[_t.Mapping[_t.Text, _t.Callable[[], _t.Any]]] = None,
    type_params: _t.Tuple[_t.Any, ...] = (),
) -> _t.Any: ...


class _coconut_star_import:
    def __init__(self, namespace: _t.Dict[_t.Text, _t.Any], name: _t.Text, level: int = 0) -> None: ...
    def finish(self) -> None: ...

_coconut_header_vars: _t.Dict[_t.Text, _t.Any]


# the exponents of power sections (e.g. (.**2)) whose operands get the types _coconut_positive_int and _coconut_negative_int
_coconut_positive_int_literal = _t.Literal[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25]
_coconut_negative_int_literal = _t.Literal[-1, -2, -3, -4, -5, -6, -7, -8, -9, -10, -11, -12, -13, -14, -15, -16, -17, -18, -19, -20]


# (bounded so that MyPy doesn't try to make these whatever type is expected of a section, like the list[int] in xs: list[int] = (.+1))
_T_right_section = _t.TypeVar("_T_right_section", bound=__coconut.operator._coconut_right_section[_t.Any])
_T_unknown_base = _t.TypeVar("_T_unknown_base", bound=_coconut_unknown)
_T_left_section = _t.TypeVar("_T_left_section", bound=__coconut.operator._coconut_left_section[_t.Any])

# a right operator section (e.g. (.+1)) of one of Coconut's operator functions compiles to
#  _coconut_complex_partial(<operator function>, {1: <operand>}, 2, ())
# (the first overload is only for functions of type Any, which match every overload: since it returns a base class of what the
#  others return, that's the type that type checkers give the call, rather than an unknown one; the overload for operator
#  sections comes next, since they're the most common, and trying each overload takes time)
@_t.overload
def _coconut_complex_partial(
    _coconut_func: __coconut.UnknownBase,
    _coconut_argdict: _t.Dict[_t.Literal[1], _t.Any],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> __coconut.operator._coconut_complex_partial_of[_t.Any]: ...
# (without an overload of its own, Pyright takes exponentially long for (. not in d) where the type of d depends on the result)
@_t.overload
def _coconut_complex_partial(
    _coconut_func: _coconut_containment_func,
    _coconut_argdict: _t.Dict[_t.Literal[1], object],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> __coconut.operator._coconut_complex_partial_of[bool]: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: __coconut.operator._coconut_sectionable[_t.Callable[[_T], _T_right_section], _t.Any],
    _coconut_argdict: _t.Dict[_t.Literal[1], _T],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> _T_right_section: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: __coconut.operator._coconut_is_not_func,
    _coconut_argdict: _t.Dict[_t.Literal[1], None],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> _coconut_is_not_none: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: __coconut.operator._coconut_pow_func,
    _coconut_argdict: _t.Dict[_t.Literal[1], _coconut_positive_int_literal],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> __coconut.operator._coconut_pow_right_section[__coconut.operator._coconut_positive_int]: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: __coconut.operator._coconut_pow_func,
    _coconut_argdict: _t.Dict[_t.Literal[1], _coconut_negative_int_literal],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> __coconut.operator._coconut_pow_right_section[__coconut.operator._coconut_negative_int]: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: __coconut.operator._coconut_pow_func,
    _coconut_argdict: _t.Dict[_t.Literal[1], _T],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> __coconut.operator._coconut_pow_right_section[_T]: ...
# (only a class with a base class whose type isn't known matches this, which has to come before the ones for specific classes,
#  since it'd match all of those too)
@_t.overload
def _coconut_complex_partial(
    _coconut_func: _t.Type[_T_unknown_base],
    _coconut_argdict: _t.Dict[int, _t.Any],
    _coconut_arglen: int,
    _coconut_pos_kwargs: _t.Sequence[_t.Text],
    *args: _t.Any,
    **kwargs: _t.Any,
) -> __coconut.operator._coconut_complex_partial_of[_T_unknown_base]: ...
# (what these are iterables of depends on how many arguments they get)
@_t.overload
def _coconut_complex_partial(
    _coconut_func: _t.Type[cartesian_product[_t.Any]],
    _coconut_argdict: _t.Dict[int, _t.Any],
    _coconut_arglen: int,
    _coconut_pos_kwargs: _t.Sequence[_t.Text],
    *args: _t.Any,
    **kwargs: _t.Any,
) -> __coconut.operator._coconut_complex_partial_of[cartesian_product[_t.Tuple[_t.Any, ...]]]: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: _t.Type[zip[_t.Any]],
    _coconut_argdict: _t.Dict[int, _t.Any],
    _coconut_arglen: int,
    _coconut_pos_kwargs: _t.Sequence[_t.Text],
    *args: _t.Any,
    **kwargs: _t.Any,
) -> __coconut.operator._coconut_complex_partial_of[zip[_t.Tuple[_t.Any, ...]]]: ...
# (so that which overload of a function gets used, such as of a dictionary's get, depends on the argument that it gets)
@_t.overload
def _coconut_complex_partial(
    _coconut_func: _t.Callable[[_t.Any, _T], _U],
    _coconut_argdict: _t.Dict[_t.Literal[1], _T],
    _coconut_arglen: _t.Literal[2],
    _coconut_pos_kwargs: _t.Tuple[()],
) -> __coconut.operator._coconut_complex_partial_of[_U]: ...
@_t.overload
def _coconut_complex_partial(
    _coconut_func: _t.Callable[..., _T],
    _coconut_argdict: _t.Dict[int, _t.Any],
    _coconut_arglen: int,
    _coconut_pos_kwargs: _t.Sequence[_t.Text],
    *args: _t.Any,
    **kwargs: _t.Any,
) -> __coconut.operator._coconut_complex_partial_of[_T]: ...


class _coconut_is_not_none(__coconut.operator._coconut_complex_partial_of[bool]):
    """The operator section (. is not None), which filter takes the Nones out of an iterable with."""


def _coconut_left_section(func: __coconut.operator._coconut_sectionable[_t.Any, _t.Callable[[_T], _T_left_section]], operand: _T, /) -> _T_left_section: ...


_coconut_partial = _coconut.functools.partial


# (always true for MyPy, whatever it's set to)
MYPY = False

# (what comes after a call to this is only for MyPy, see import_star_from in header.py)
if MYPY:
    def _coconut_after_mypy() -> None: ...
else:
    def _coconut_after_mypy() -> _t.NoReturn: ...

class _coconut_fmap_func(_t.Protocol):
    """fmap, or any other function that gives a multiset for a multiset and a list for a list."""
    @_t.overload
    def __call__(self, func: _t.Callable[[_t.Any], _t.Any], obj: multiset[_t.Any], /) -> multiset[_t.Any]: ...
    @_t.overload
    def __call__(self, func: _t.Callable[[_t.Any], _t.Any], obj: _t.List[_t.Any], /) -> _t.List[_t.Any]: ...

class _coconut_ident_func(_t.Protocol):
    """ident, or any other function that calls side_effect on its argument and then returns it."""
    def __call__(self, x: _T, *, side_effect: _t.Optional[_t.Callable[[_t.Any], _t.Any]] = None) -> _T: ...

class _coconut_ident_partial(_coconut.functools.partial[_t.Any]):
    """ident$(side_effect=...)"""
    def __call__(self, x: _T, /) -> _T: ...

# (type checkers take what the first overload of an overloaded function returns as _T, which for fmap would always be a
#  multiset; MyPy only sees the second of these overloads, since given a partial[Any], it says that fmap returns the same
#  type as the object that it's given)
if not MYPY:
    @_t.overload
    def _coconut_lambda_partial(func: _coconut_fmap_func, /, *args: _t.Any, **kwargs: _t.Any) -> _coconut.functools.partial[_t.Any]: ...
@_t.overload
def _coconut_lambda_partial(func: _coconut_fmap_func, /, *args: _t.Any, **kwargs: _t.Any) -> _t.Any: ...
# (without this, Pyright would leave ident's own type parameter in the types that it infers, as in and_then(x => x |> f |> fmap$(ident$(side_effect=(y => ...)))))
@_t.overload
def _coconut_lambda_partial(func: _coconut_ident_func, /, *, side_effect: _t.Callable[[_t.Any], _t.Any]) -> _coconut_ident_partial: ...
@_t.overload
def _coconut_lambda_partial(func: _t.Callable[..., _T], /, *args: _t.Any, **kwargs: _t.Any) -> _coconut.functools.partial[_T]:
    """The functools.partial used for a partial with a lambda in its arguments (e.g. map$(x => x + 1)), whose arguments
    type checkers don't check against func's parameters, since that would give the lambda's parameters func's type
    variables, which nothing has solved yet (making e.g. x + 1 an error)."""
    ...


# the types of partials of map, filter, takewhile, starmap, and scan given just their function (e.g. map$(.+1)), which hold the type of
#  that function and check it against the iterables each call gives, as map(func, *iterables) etc. do (type checkers'
#  own support for functools.partial doesn't work for overloaded functions like map given overloaded or generic
#  functions like str or (.+1), with which pyright made e.g. map$(.+1)([1]) an error)
class _coconut_partial_of_func(_t.Generic[_Tco]):
    func: _t.Callable[..., _t.Any]
    args: _t.Tuple[_t.Any, ...]
    keywords: _t.Dict[str, _t.Any]

class _coconut_map_partial(_coconut_partial_of_func[_Tco]):
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[[_T1], _T]], iter1: _t.Iterable[_T1], /, *, strict: bool = False) -> map[_T]: ...
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[[_T1, _T2], _T]], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], /, *, strict: _t.Literal[False] = False) -> map[_T]: ...
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[[_T1, _T2, _T3], _T]], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, strict: _t.Literal[False] = False) -> map[_T]: ...
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[[_T1, _T2, _T3, _T4], _T]], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, strict: _t.Literal[False] = False) -> map[_T]: ...
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[[_T1, _T2, _T3, _T4, _T5], _T]], iter1: _t.Iterable[_T1], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], iter5: _t.Iterable[_T5], /, *, strict: _t.Literal[False] = False) -> map[_T]: ...
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[..., _T]], iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], iter3: _t.Iterable[_t.Any], iter4: _t.Iterable[_t.Any], iter5: _t.Iterable[_t.Any], iter6: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: _t.Literal[False] = False) -> map[_T]: ...
    @_t.overload
    def __call__(self: _coconut_map_partial[_t.Callable[..., _T]], iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: bool) -> _t.Union[map[_T], starmap[_T]]: ...

class _coconut_filter_partial(_coconut_partial_of_func[_Tco]):
    @_t.overload
    def __call__(self: _coconut_filter_partial[_t.Optional[_coconut_is_not_none]], iterable: _t.Iterable[_t.Optional[_T]], /) -> filter[_T]: ...
    @_t.overload
    def __call__(self: _coconut_filter_partial[_t.Union[__coconut.operator._coconut_complex_partial_of[bool], __coconut.operator._coconut_left_section[_t.Any]]], iterable: _t.Iterable[_T], /) -> filter[_T]: ...
    @_t.overload
    def __call__(self: _coconut_filter_partial[_t.Callable[[_t.Any], _coconut_unknown]], iterable: _t.Iterable[_T], /) -> filter[_T]: ...
    @_t.overload
    def __call__(self: _coconut_filter_partial[_t.Callable[[_S], _TypeGuard[_T]]], iterable: _t.Iterable[_S], /) -> filter[_T]: ...
    @_t.overload
    def __call__(self: _coconut_filter_partial[_t.Callable[[_S], _TypeIs[_T]]], iterable: _t.Iterable[_S], /) -> filter[_T]: ...
    # (what's filtered keeps the type of what's in the iterable, rather than getting the type of func's parameter, as it
    #  would if this checked one against the other, since self is matched first, which would make e.g. filter$(bool)
    #  and filter$(nonempty) for a def nonempty(x: Sized) filters of object and Sized)
    @_t.overload
    def __call__(self: _coconut_filter_partial[_t.Callable[[_t.Any], object]], iterable: _t.Iterable[_T], /) -> filter[_T]: ...

class _coconut_takewhile_partial(_coconut_partial_of_func[_Tco]):
    @_t.overload
    def __call__(self: _coconut_takewhile_partial[_coconut_is_not_none], iterable: _t.Iterable[_t.Optional[_T]], /) -> takewhile[_T]: ...
    @_t.overload
    def __call__(self: _coconut_takewhile_partial[_t.Union[__coconut.operator._coconut_complex_partial_of[bool], __coconut.operator._coconut_left_section[_t.Any]]], iterable: _t.Iterable[_T], /) -> takewhile[_T]: ...
    @_t.overload
    def __call__(self: _coconut_takewhile_partial[_t.Callable[[_t.Any], _coconut_unknown]], iterable: _t.Iterable[_T], /) -> takewhile[_T]: ...
    @_t.overload
    def __call__(self: _coconut_takewhile_partial[_t.Callable[[_S], _TypeGuard[_T]]], iterable: _t.Iterable[_S], /) -> takewhile[_T]: ...
    @_t.overload
    def __call__(self: _coconut_takewhile_partial[_t.Callable[[_S], _TypeIs[_T]]], iterable: _t.Iterable[_S], /) -> takewhile[_T]: ...
    @_t.overload
    def __call__(self: _coconut_takewhile_partial[_t.Callable[[_t.Any], object]], iterable: _t.Iterable[_T], /) -> takewhile[_T]: ...

class _coconut_starmap_partial(_coconut_partial_of_func[_Tco]):
    @_t.overload
    def __call__(self: _coconut_starmap_partial[_t.Callable[[_T1], _T]], iterable: _t.Iterable[_t.Tuple[_T1]], /) -> starmap[_T]: ...
    @_t.overload
    def __call__(self: _coconut_starmap_partial[_t.Callable[[_T1, _T2], _T]], iterable: _t.Iterable[_t.Tuple[_T1, _T2]], /) -> starmap[_T]: ...
    @_t.overload
    def __call__(self: _coconut_starmap_partial[_t.Callable[[_T1, _T2, _T3], _T]], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3]], /) -> starmap[_T]: ...
    @_t.overload
    def __call__(self: _coconut_starmap_partial[_t.Callable[[_T1, _T2, _T3, _T4], _T]], iterable: _t.Iterable[_t.Tuple[_T1, _T2, _T3, _T4]], /) -> starmap[_T]: ...
    @_t.overload
    def __call__(self: _coconut_starmap_partial[_t.Callable[..., _T]], iterable: _t.Iterable[_t.Iterable[_t.Any]], /) -> starmap[_T]: ...

class _coconut_scan_partial(_coconut_partial_of_func[_Tco]):
    @_t.overload
    def __call__(self: _coconut_scan_partial[_t.Callable[[_T, _T], _T]], iterable: _t.Iterable[_T], /) -> scan[_T]: ...
    @_t.overload
    def __call__(self: _coconut_scan_partial[_t.Callable[[_T, _S], _T]], iterable: _t.Iterable[_S], initial: _T, /) -> scan[_T]: ...

# the types of partials of zip given one to three iterables (e.g. zip$(xs)), which hold the types of those iterables, and which
#  Pyright checks a lot faster than its own support for functools.partial (it does get the same types from that)
class _coconut_zip_partial(_coconut_partial_of_func[_Tco]):
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1]]], iter2: _t.Iterable[_T2], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1], _t.Iterable[_T2]]], iter3: _t.Iterable[_T3], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1], _t.Iterable[_T2], _t.Iterable[_T3]]], iter4: _t.Iterable[_T4], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3, _T4]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1]]], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1], _t.Iterable[_T2]]], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3, _T4]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1]]], iter2: _t.Iterable[_T2], iter3: _t.Iterable[_T3], iter4: _t.Iterable[_T4], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3, _T4]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1]]], /, *, strict: bool = False) -> zip[_t.Tuple[_T1]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1], _t.Iterable[_T2]]], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_T1], _t.Iterable[_T2], _t.Iterable[_T3]]], /, *, strict: bool = False) -> zip[_t.Tuple[_T1, _T2, _T3]]: ...
    @_t.overload
    def __call__(self: _coconut_zip_partial[_t.Tuple[_t.Iterable[_t.Any], ...]], iter1: _t.Iterable[_t.Any], iter2: _t.Iterable[_t.Any], /, *iterables: _t.Iterable[_t.Any], strict: bool = False) -> zip[_t.Tuple[_t.Any, ...]]: ...

# (MyPy can't solve the types above when they're composed, e.g. making filter$(. > 0) ..> list take an Iterable[Never])
if MYPY:
    _coconut_builtin_partial = _coconut.functools.partial
else:
    # (the _coconut_ prefix on these parameters keeps user code from passing them by keyword, rather than /, since jedi before
    #  0.18, which the language server uses below Python 3.9, parses stubs as Python 3.7, without /, so it reads a one-line
    #  def f(x, /) -> Name[T]: ... as the annotated assignment Name[T]: ..., which breaks its completions)
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[map[_t.Any]], _coconut_function: _T) -> _coconut_map_partial[_T]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[filter[_t.Any]], _coconut_function: _T) -> _coconut_filter_partial[_T]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[takewhile[_t.Any]], _coconut_function: _T) -> _coconut_takewhile_partial[_T]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[starmap[_t.Any]], _coconut_function: _T) -> _coconut_starmap_partial[_T]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[scan[_t.Any]], _coconut_function: _T) -> _coconut_scan_partial[_T]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[zip[_t.Any]], _coconut_iter1: _T1, *, strict: bool = False) -> _coconut_zip_partial[_t.Tuple[_T1]]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[zip[_t.Any]], _coconut_iter1: _T1, _coconut_iter2: _T2, *, strict: bool = False) -> _coconut_zip_partial[_t.Tuple[_T1, _T2]]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Type[zip[_t.Any]], _coconut_iter1: _T1, _coconut_iter2: _T2, _coconut_iter3: _T3, *, strict: bool = False) -> _coconut_zip_partial[_t.Tuple[_T1, _T2, _T3]]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def _coconut_builtin_partial(_coconut_func: _t.Callable[..., _T], *args: _t.Any, **kwargs: _t.Any) -> _coconut.functools.partial[_T]:
        """The functools.partial used for a partial of map, filter, takewhile, starmap, scan, or zip (e.g. map$(.+1)), whose type is one of
        the _coconut_*_partial types above when it's given just its function, or one to three iterables for zip (and is
        otherwise a functools.partial whose arguments type checkers don't check against func's parameters)."""
        ...


class _coconut_SupportsIterGetitemIndex(_t.Protocol[_Tco]):
    """Anything with an __iter_getitem__ method that takes an index (whatever it returns is what $[] gives back)."""
    def __iter_getitem__(self, index: int, /) -> _Tco: ...

class _coconut_SupportsIterGetitemSlice(_t.Protocol[_Tco]):
    """Anything with an __iter_getitem__ method that takes a slice (whatever it returns is what $[] gives back)."""
    def __iter_getitem__(self, index: slice, /) -> _Tco: ...

# (type checkers check what's in an iterable, such as the items of a lazy list, again for every overload that they try, which takes
#  exponentially longer the more they're nested, so for MyPy, the ones for Coconut's own iterables, which never have an
#  __iter_getitem__ that returns anything else, come first; Pyright, which stops at the first overload that matches, is faster
#  without those, and with the ones for slices before the ones for indices)
if MYPY:
    @_t.overload
    def _coconut_iter_getitem(
        iterable: _coconut_has_iter[_T],
        index: _SupportsIndex,
        ) -> _T: ...
    @_t.overload
    def _coconut_iter_getitem(
        iterable: _coconut_has_iter[_T],
        index: slice,
        ) -> _t.Iterable[_T]: ...
@_t.overload
def _coconut_iter_getitem(
    iterable: _coconut_SupportsIterGetitemSlice[_T],
    index: slice,
    ) -> _T: ...
@_t.overload
def _coconut_iter_getitem(
    iterable: _t.Iterable[_T],
    index: slice,
    ) -> _t.Iterable[_T]: ...
@_t.overload
def _coconut_iter_getitem(
    iterable: _coconut_SupportsIterGetitemIndex[_T],
    index: int,
    ) -> _T: ...
@_t.overload
def _coconut_iter_getitem(
    iterable: _t.Iterable[_T],
    index: _SupportsIndex,
    ) -> _T:
    """Iterator slicing works just like sequence slicing, including support for negative indices and slices, and support for `slice` objects in the same way as can be done with normal slicing.

    Coconut's iterator slicing is very similar to Python's `itertools.islice`, but unlike `itertools.islice`, Coconut's iterator slicing supports negative indices, and will preferentially call an object's `__iter_getitem__` (always used if available) or `__getitem__` (only used if the object is a collections.abc.Sequence). Coconut's iterator slicing is also optimized to work well with all of Coconut's built-in objects, only computing the elements of each that are actually necessary to extract the desired slice.

    Some code taken from more_itertools under the terms of its MIT license.
    """
    ...


def _coconut_attritemgetter(
    attr: _t.Optional[_t.Text],
    *is_iter_and_items: _t.Tuple[bool, _t.Any],
) -> _t.Callable[[_t.Any], _t.Any]: ...


# update sections, (.<path> <op> <value>), where each update is (path, op, value)
#  and each step of a path is either an attribute name or a one-element list of an index
_coconut_update_t = _t.Tuple[_t.Tuple[_t.Any, ...], _t.Text, _t.Any]
# _coconut_check is a lambda that only type checkers see, which checks that each update's path exists on obj and that its
#  new value has the type of what it replaces (as _coconut_update's result has the type of obj), given obj and each update
#  (see Compiler.update_check_lambda), by passing the new value to _coconut_update_target(<old value>), or, if it's an item of
#  something, to _coconut_update_target(<old value>, <what it's an item of>)
def _coconut_update(
    obj: _T,
    *updates: _Unpack[_Ts],
    _coconut_check: _t.Optional[_t.Callable[[_T, _Unpack[_Ts]], object]] = None,
) -> _T:
    """Return a copy of obj with each update applied in turn, without mutating obj."""
    ...
# implicit lambdas, (=> <body>), compile to _coconut_implicit_lambda(lambda _=None: <body>), which type checkers see as
#  taking any arguments, rather than giving its parameter a type from where it's used (which MyPy can't do for a lambda
#  with an optional parameter where a required one is expected, as for map); except when the body uses _, where type
#  checkers instead see a lambda that takes exactly one argument (see implicit_lambdef_handle in the compiler)
def _coconut_implicit_lambda(func: _t.Callable[..., _T], /) -> _t.Callable[..., _T]: ...


class _coconut_update_target_t(_t.Generic[_V]):
    # (typecheck_messages.py uses the name of this parameter to recognize what Pyright says about it)
    def __call__(self, _coconut_new_value: _V, /) -> None: ...
class _coconut_sets_anything(_t.Protocol):  # (something whose items can be set to a value of any type, such as a pandas.DataFrame)
    def __setitem__(self, key: _t.Any, value: _coconut_unknown, /) -> None: ...
class _coconut_array_indexer(_t.Protocol):  # (such as the .loc of a pandas.DataFrame)
    @property
    def ndim(self) -> int: ...
    def __setitem__(self, key: _t.Any, value: _t.Any, /) -> None: ...
# (what an array's items are set to gets broadcast, so it can be a number where they're arrays)
# (without a / after these parameters, since with one, older versions of jedi fail to complete what's imported from here)
@_t.overload
def _coconut_update_target(old: _t.Any, container: _t.Union[_coconut_array, _coconut_array_indexer, _coconut_sets_anything]) -> _coconut_update_target_t[_t.Any]: ...
@_t.overload
def _coconut_update_target(old: _V, container: object = ...) -> _coconut_update_target_t[_V]:
    """Get a function that only type checkers see, which takes a value of the type of what an update replaces."""
    ...
class _coconut_updater:
    """Update section (.<path> <op> <value>). Calling it on an object returns an updated copy without mutating the original."""
    updates: _t.Tuple[_coconut_update_t, ...]
    def __init__(self, *updates: _coconut_update_t) -> None: ...
    def __call__(self, obj: _T) -> _T: ...


# type checkers have to report compositions of functions that don't go together, so none of the overloads below can match those,
#  but they also have to accept every function that could go together with the ones it's composed with, and neither checker
#  always works out what a generic function (one that returns something of whatever type it's given) takes or returns when
#  it's composed; those are the only functions that _coconut_generic matches, since only a type variable that isn't solved yet
#  (or Any) can be a _coconut_unknown
class _coconut_unknown: ...
class _coconut_generic_func(_t.Protocol):
    def __call__(self, arg: _t.Any, /) -> _t.Union[
        _coconut_unknown,
        _t.Iterable[_t.Union[_coconut_unknown, _t.Iterable[_coconut_unknown]]],
        _t.Tuple[_t.Any, _coconut_unknown],
        _t.Tuple[_coconut_unknown, _t.Any],
    ]: ...
# (Pyright takes a partial of a generic function to return just that function's type variable; only _coconut_generic_func is
#  used for MyPy, since it doesn't report most functions that don't go together with the partials here)
_coconut_generic = _t.Union[
    _coconut_generic_func,
    _functools.partial[_coconut_unknown],
    _functools.partial[_t.List[_coconut_unknown]],
]

# what comes after the first function in a composition, as (func, number of stars, whether none-aware)
_coconut_then = _t.Tuple[_t.Callable[[_T], _U], _t.Literal[0], _t.Literal[False]]
_coconut_then_generic = _t.Tuple[_coconut_generic, _t.Literal[0], _t.Literal[False]]
_coconut_then_or_generic_func = _t.Tuple[_t.Union[_coconut_generic_func, _t.Callable[[_T], _U]], _t.Literal[0], _t.Literal[False]]
_coconut_none_then = _t.Tuple[_t.Callable[[_T], _U], _t.Literal[0], _t.Literal[True]]
_coconut_star_then = _t.Tuple[_Callable, _t.Literal[1, 2], bool]
_coconut_star_or_none_then = _t.Union[_coconut_star_then, _t.Tuple[_Callable, _t.Literal[0], _t.Literal[True]]]
# (not using _coconut_star_or_none_then, since MyPy doesn't find the type variables with a union in a union; for Pyright, generic
#  functions have a tuple of their own, and after _coconut_then, since it would otherwise take every lambda and implicit partial to
#  be generic, and so not check what comes after them)
_coconut_then_or_unchecked = _t.Union[_coconut_then[_T, _U], _coconut_then_generic, _coconut_star_then, _t.Tuple[_Callable, _t.Literal[0], _t.Literal[True]]]
_coconut_then_or_unchecked_func = _t.Union[_coconut_then_or_generic_func[_T, _U], _coconut_star_then, _t.Tuple[_Callable, _t.Literal[0], _t.Literal[True]]]
_coconut_any_then = _t.Tuple[_Callable, int, bool]

# function composition (f ..> g, g <.. f, etc.) compiles directly to _coconut_base_compose; for each number of functions, the
#  overload that checks all of them comes before the ones that don't check what comes right after a generic, starred, or
#  none-aware function, and compositions of more functions than that only have their first functions checked (each checker has
#  its own overloads, since they get different things wrong; these are as few as possible, since checking a composition can
#  mean checking every function in it, and any compositions in those, with every overload; MyPy also has a limit of 49)
if MYPY:
    # (MyPy matches an overloaded function with the first of its overloads that could match while there are type variables that
    #  it hasn't solved yet, such as list's one without arguments, so a type variable that's bound to something iterable
    #  is needed to get, e.g., ..> map$(f) ..> list to give a list[T])
    _Ui = _t.TypeVar("_Ui", bound=_Iterable)
    _Vi = _t.TypeVar("_Vi", bound=_Iterable)
    _Wi = _t.TypeVar("_Wi", bound=_Iterable)
    # (these are Any where it can't work out what they are, instead of an error that asks for a type annotation)
    _Ta = _TypeVar("_Ta", default=_t.Any)
    _Ua = _TypeVar("_Ua", default=_t.Any)
    _Va = _TypeVar("_Va", default=_t.Any)
    _Wa = _TypeVar("_Wa", default=_t.Any)
    _Xa = _TypeVar("_Xa", default=_t.Any)
    # (it also only keeps the parameters of the first overload of an overloaded function that's called first, so if it could
    #  be overloaded, which these find out by its number of arguments, calls to the composition aren't checked)
    class _coconut_overloaded1(_t.Protocol[_Tco]):
        @_t.overload
        def __call__(self, arg1: _t.Any, /) -> _Tco: ...
        @_t.overload
        def __call__(self, arg1: _t.Any, arg2: _t.Any, /) -> _Tco: ...
    class _coconut_overloaded0(_t.Protocol[_Tco]):
        @_t.overload
        def __call__(self) -> _Tco: ...
        @_t.overload
        def __call__(self, arg1: _t.Any, /) -> _Tco: ...
    _coconut_generic_or_overloaded = _t.Union[_coconut_overloaded1[object], _coconut_overloaded0[object], _coconut_generic_func]

    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic_or_overloaded, _f1: _coconut_then[_t.Any, _Ua]) -> _t.Callable[..., _Ua]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic_or_overloaded, _f1: _coconut_then_or_unchecked_func[_t.Any, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va]) -> _t.Callable[..., _Va]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _Ui], _f2: _coconut_then[_Ui, _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_then[_Ua, _Va]) -> _t.Callable[_P, _Va]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_star_or_none_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic_or_overloaded, _f1: _coconut_then_or_unchecked_func[_t.Any, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then_or_unchecked_func[_Va, _Wa]) -> _t.Callable[..., _Wa]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _Vi], _f3: _coconut_then[_Vi, _W]) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W]) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then[_Va, _Wa]) -> _t.Callable[_P, _Wa]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_star_or_none_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic_or_overloaded, _f1: _coconut_then_or_unchecked_func[_t.Any, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then_or_unchecked_func[_Va, _Wa], _f4: _coconut_then_or_unchecked_func[_Wa, _Xa]) -> _t.Callable[..., _Xa]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _Wi], _f4: _coconut_then[_Wi, _X]) -> _t.Callable[_P, _X]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X]) -> _t.Callable[_P, _X]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then_or_unchecked_func[_Va, _Wa], _f4: _coconut_then[_Wa, _Xa]) -> _t.Callable[_P, _Xa]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then_or_unchecked_func[_Va, _Wa], _f4: _coconut_star_or_none_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic_or_overloaded, _f1: _coconut_then_or_unchecked_func[_t.Any, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then_or_unchecked_func[_Va, _Wa], _f4: _coconut_then_or_unchecked_func[_Wa, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[..., _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _Ta], _f1: _coconut_then_or_unchecked_func[_Ta, _Ua], _f2: _coconut_then_or_unchecked_func[_Ua, _Va], _f3: _coconut_then_or_unchecked_func[_Va, _Wa], _f4: _coconut_then_or_unchecked_func[_Wa, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _t.Optional[_T]], _f1: _coconut_none_then[_T, _U]) -> _t.Callable[_P, _t.Optional[_U]]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic_or_overloaded, _f1: _coconut_none_then[_t.Any, _U]) -> _t.Callable[..., _t.Optional[_U]]: ...
    # (MyPy crashes if a type variable tuple has to match a union of tuples)
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _t.Tuple[_T1, _T2]], _f1: _t.Tuple[_t.Callable[[_T1, _T2], _U], _t.Literal[1], _t.Literal[False]]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _t.Any], _f1: _coconut_star_then) -> _t.Callable[_P, _t.Any]: ...
else:
    # (Pyright takes all overloads of a name to belong together, unless there's something else with that name between them)
    def _coconut_base_compose() -> None: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_then[_t.Any, _U]) -> _t.Callable[..., _U]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then_or_unchecked[_T, _U], _f2: _coconut_then_or_unchecked[_U, _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_then_or_unchecked[_t.Any, _U], _f2: _coconut_then_or_unchecked[_U, _V]) -> _t.Callable[..., _V]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W]) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then_or_unchecked[_T, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W]) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_then_or_unchecked[_t.Any, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W]) -> _t.Callable[..., _W]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X]) -> _t.Callable[_P, _X]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then_or_unchecked[_T, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W], _f4: _coconut_then_or_unchecked[_W, _X]) -> _t.Callable[_P, _X]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_then_or_unchecked[_t.Any, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W], _f4: _coconut_then_or_unchecked[_W, _X]) -> _t.Callable[..., _X]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X], _f5: _coconut_then[_X, _Y]) -> _t.Callable[_P, _Y]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then_or_unchecked[_T, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W], _f4: _coconut_then_or_unchecked[_W, _X], _f5: _coconut_then_or_unchecked[_X, _Y]) -> _t.Callable[_P, _Y]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_then_or_unchecked[_t.Any, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W], _f4: _coconut_then_or_unchecked[_W, _X], _f5: _coconut_then_or_unchecked[_X, _Y]) -> _t.Callable[..., _Y]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X], _f5: _coconut_then[_X, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then_or_unchecked[_T, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W], _f4: _coconut_then_or_unchecked[_W, _X], _f5: _coconut_then_or_unchecked[_X, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_then_or_unchecked[_t.Any, _U], _f2: _coconut_then_or_unchecked[_U, _V], _f3: _coconut_then_or_unchecked[_V, _W], _f4: _coconut_then_or_unchecked[_W, _X], _f5: _coconut_then_or_unchecked[_X, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[..., _t.Any]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _t.Optional[_T]], _f1: _coconut_none_then[_T, _U]) -> _t.Callable[_P, _t.Optional[_U]]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _coconut_generic, _f1: _coconut_none_then[_t.Any, _U]) -> _t.Callable[..., _t.Optional[_U]]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _t.Tuple[_Unpack[_Ts]]], _f1: _t.Tuple[_t.Callable[[_Unpack[_Ts]], _U], _t.Literal[1], _t.Literal[False]]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _t.Any], _f1: _coconut_star_then) -> _t.Callable[_P, _t.Any]: ...
    # (Pyright explains why the last of the overloads that could have been meant doesn't match, so these are the ones above that
    #  check everything)
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W]) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X]) -> _t.Callable[_P, _X]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X], _f5: _coconut_then[_X, _Y]) -> _t.Callable[_P, _Y]: ...
    @_t.overload
    def _coconut_base_compose(_f0: _t.Callable[_P, _T], _f1: _coconut_then[_T, _U], _f2: _coconut_then[_U, _V], _f3: _coconut_then[_V, _W], _f4: _coconut_then[_W, _X], _f5: _coconut_then[_X, _t.Any], *_fs: _coconut_any_then) -> _t.Callable[_P, _t.Any]: ...

def and_then(
    first_async_func: _t.Callable[_P, _t.Awaitable[_U]],
    second_func: _t.Callable[[_U], _V],
) -> _t.Callable[_P, _t.Coroutine[_t.Any, _t.Any, _V]]:
    """Compose an async function with a normal function.

    Effectively equivalent to:
        def and_then[**T, U, V](
            first_async_func: async (**T) -> U,
            second_func: U -> V,
        ) -> async (**T) -> V =
            async def (*args, **kwargs) -> (
                first_async_func(*args, **kwargs)
                |> await
                |> second_func
            )
    """
    ...

def and_then_await(
    first_async_func: _t.Callable[_P, _t.Awaitable[_U]],
    second_async_func: _t.Callable[[_U], _t.Awaitable[_V]],
) -> _t.Callable[_P, _t.Coroutine[_t.Any, _t.Any, _V]]:
    """Compose two async functions.

    Effectively equivalent to:
        def and_then_await[**T, U, V](
            first_async_func: async (**T) -> U,
            second_async_func: async U -> V,
        ) -> async (**T) -> V =
            async def (*args, **kwargs) -> (
                first_async_func(*args, **kwargs)
                |> await
                |> second_async_func
                |> await
            )
    """
    ...


# all forward/backward/none composition functions MUST be kept in sync:
# (see _coconut_base_compose above for what (..>) and (<..) have overloads for; the others also accept functions that don't go
#  together, giving Any, since anything iterable can be starred, and only operator functions such as (..?>) use the rest)

if MYPY:
    @_t.overload
    def _coconut_forward_compose(_g: _t.Union[_coconut_overloaded1[object], _coconut_overloaded0[object]], _f: _t.Callable[[_t.Any], _U]) -> _t.Callable[..., _U]: ...
    @_t.overload
    def _coconut_forward_compose(_g: _t.Callable[_P, _T], _f: _t.Callable[[_T], _U]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_forward_compose(_g: _coconut_generic_func, _f: _t.Callable[[_t.Any], _U]) -> _t.Callable[..., _U]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _coconut_generic_or_overloaded, _g: _t.Union[_coconut_generic_func, _t.Callable[[_t.Any], _U]], _f: _t.Callable[[_U], _V]) -> _t.Callable[..., _V]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _t.Callable[_P, _T], _g: _t.Callable[[_T], _U], _f: _t.Callable[[_U], _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _t.Callable[_P, _T], _g: _t.Callable[[_T], _Ui], _f: _t.Callable[[_Ui], _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _t.Callable[_P, _t.Any], _g: _coconut_generic_func, _f: _t.Callable[[_t.Any], _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _coconut_generic_or_overloaded, _g: _coconut_generic_func, _f: _t.Callable[[_t.Any], _V]) -> _t.Callable[..., _V]: ...
    # (so that (..>) can be given to reduce with an initial function whose parameters have names)
    @_t.overload
    def _coconut_forward_compose(_g: _t.Callable[[_T], _T], _f: _t.Callable[[_T], _T]) -> _t.Callable[..., _T]: ...
    @_t.overload
    def _coconut_forward_compose(_f: _Tfunc) -> _Tfunc: ...
    @_t.overload
    def _coconut_forward_compose(_i: _Callable, _h: _Callable, _g: _Callable, _f: _Callable, *funcs: _Callable) -> _Callable: ...
else:
    def _coconut_forward_compose() -> None: ...
    @_t.overload
    def _coconut_forward_compose(_g: _t.Callable[_P, _T], _f: _t.Callable[[_T], _U]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_forward_compose(_g: _coconut_generic, _f: _t.Callable[[_t.Any], _U]) -> _t.Callable[..., _U]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _t.Callable[_P, _T], _g: _t.Callable[[_T], _U], _f: _t.Callable[[_U], _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _t.Callable[_P, _T], _g: _t.Union[_coconut_generic, _t.Callable[[_T], _U]], _f: _t.Callable[[_U], _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_forward_compose(_h: _coconut_generic, _g: _t.Union[_coconut_generic, _t.Callable[[_t.Any], _U]], _f: _t.Callable[[_U], _V]) -> _t.Callable[..., _V]: ...
    # (as above, for what Pyright says)
    @_t.overload
    def _coconut_forward_compose(_h: _t.Callable[_P, _T], _g: _t.Callable[[_T], _U], _f: _t.Callable[[_U], _V]) -> _t.Callable[_P, _V]: ...
    @_t.overload
    def _coconut_forward_compose(_f: _Tfunc) -> _Tfunc: ...
    @_t.overload
    def _coconut_forward_compose(_i: _Callable, _h: _Callable, _g: _Callable, _f: _Callable, *funcs: _Callable) -> _Callable:
        """Forward composition operator (..>).

        (..>)(f, g) is effectively equivalent to (*args, **kwargs) -> g(f(*args, **kwargs))."""
        ...

if MYPY:
    @_t.overload
    def _coconut_back_compose(_f: _t.Callable[[_t.Any], _U], _g: _t.Union[_coconut_overloaded1[object], _coconut_overloaded0[object]]) -> _t.Callable[..., _U]: ...
    @_t.overload
    def _coconut_back_compose(_f: _t.Callable[[_T], _U], _g: _t.Callable[_P, _T]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_back_compose(_f: _t.Callable[[_t.Any], _U], _g: _coconut_generic_func) -> _t.Callable[..., _U]: ...
    # (so that (<..) can be given to reduce with an initial function whose parameters have names)
    @_t.overload
    def _coconut_back_compose(_f: _t.Callable[[_T], _T], _g: _t.Callable[[_T], _T]) -> _t.Callable[..., _T]: ...
    @_t.overload
    def _coconut_back_compose(_f: _Tfunc) -> _Tfunc: ...
    @_t.overload
    def _coconut_back_compose(_f: _Callable, _g: _Callable, _h: _Callable, *funcs: _Callable) -> _Callable: ...
else:
    def _coconut_back_compose() -> None: ...
    @_t.overload
    def _coconut_back_compose(_f: _t.Callable[[_T], _U], _g: _t.Callable[_P, _T]) -> _t.Callable[_P, _U]: ...
    @_t.overload
    def _coconut_back_compose(_f: _t.Callable[[_t.Any], _U], _g: _coconut_generic) -> _t.Callable[..., _U]: ...
    @_t.overload
    def _coconut_back_compose(_f: _Tfunc) -> _Tfunc: ...
    @_t.overload
    def _coconut_back_compose(_f: _Callable, _g: _Callable, _h: _Callable, *funcs: _Callable) -> _Callable:
        """Backward composition operator (<..).

        (<..)(f, g) is effectively equivalent to (*args, **kwargs) -> f(g(*args, **kwargs))."""
        ...


@_t.overload
def _coconut_forward_none_compose(
    _g: _t.Callable[_P, _t.Optional[_T]],
    _f: _t.Callable[[_T], _U],
    ) -> _t.Callable[_P, _t.Optional[_U]]: ...
@_t.overload
def _coconut_forward_none_compose(
    _g: _t.Callable[..., _t.Optional[_T]],
    _f: _t.Callable[[_T], _U],
    ) -> _t.Callable[..., _t.Optional[_U]]: ...
@_t.overload
def _coconut_forward_none_compose(*funcs: _Callable) -> _Callable:
    """Forward none-aware composition operator (..?>).

    (..?>)(f, g) is effectively equivalent to (*args, **kwargs) -> g?(f(*args, **kwargs))."""
    ...

@_t.overload
def _coconut_back_none_compose(
    _f: _t.Callable[[_T], _U],
    _g: _t.Callable[_P, _t.Optional[_T]],
    ) -> _t.Callable[_P, _t.Optional[_U]]: ...
@_t.overload
def _coconut_back_none_compose(
    _f: _t.Callable[[_T], _U],
    _g: _t.Callable[..., _t.Optional[_T]],
    ) -> _t.Callable[..., _t.Optional[_U]]: ...
@_t.overload
def _coconut_back_none_compose(*funcs: _Callable) -> _Callable:
    """Backward none-aware composition operator (<..?).

    (<..?)(f, g) is effectively equivalent to (*args, **kwargs) -> f?(g(*args, **kwargs))."""
    ...


@_t.overload
def _coconut_forward_star_compose(
    _g: _t.Callable[_P, _t.Tuple[_T]],
    _f: _t.Callable[[_T], _U],
    ) -> _t.Callable[_P, _U]: ...
@_t.overload
def _coconut_forward_star_compose(
    _g: _t.Callable[_P, _t.Tuple[_T, _U]],
    _f: _t.Callable[[_T, _U], _V],
    ) -> _t.Callable[_P, _V]: ...
@_t.overload
def _coconut_forward_star_compose(
    _g: _t.Callable[_P, _t.Tuple[_T, _U, _V]],
    _f: _t.Callable[[_T, _U, _V], _W],
    ) -> _t.Callable[_P, _W]: ...
@_t.overload
def _coconut_forward_star_compose(
    _g: _t.Callable[..., _t.Tuple[_T]],
    _f: _t.Callable[[_T], _U],
    ) -> _t.Callable[..., _U]: ...
@_t.overload
def _coconut_forward_star_compose(
    _g: _t.Callable[..., _t.Tuple[_T, _U]],
    _f: _t.Callable[[_T, _U], _V],
    ) -> _t.Callable[..., _V]: ...
@_t.overload
def _coconut_forward_star_compose(
    _g: _t.Callable[..., _t.Tuple[_T, _U, _V]],
    _f: _t.Callable[[_T, _U, _V], _W],
    ) -> _t.Callable[..., _W]: ...
@_t.overload
def _coconut_forward_star_compose(*funcs: _Callable) -> _Callable:
    """Forward star composition operator (..*>).

    (..*>)(f, g) is effectively equivalent to (*args, **kwargs) -> g(*f(*args, **kwargs))."""
    ...

@_t.overload
def _coconut_back_star_compose(
    _f: _t.Callable[[_T], _U],
    _g: _t.Callable[_P, _t.Tuple[_T]],
    ) -> _t.Callable[_P, _U]: ...
@_t.overload
def _coconut_back_star_compose(
    _f: _t.Callable[[_T, _U], _V],
    _g: _t.Callable[_P, _t.Tuple[_T, _U]],
    ) -> _t.Callable[_P, _V]: ...
@_t.overload
def _coconut_back_star_compose(
    _f: _t.Callable[[_T, _U, _V], _W],
    _g: _t.Callable[_P, _t.Tuple[_T, _U, _V]],
    ) -> _t.Callable[_P, _W]: ...
@_t.overload
def _coconut_back_star_compose(
    _f: _t.Callable[[_T], _U],
    _g: _t.Callable[..., _t.Tuple[_T]],
    ) -> _t.Callable[..., _U]: ...
@_t.overload
def _coconut_back_star_compose(
    _f: _t.Callable[[_T, _U], _V],
    _g: _t.Callable[..., _t.Tuple[_T, _U]],
    ) -> _t.Callable[..., _V]: ...
@_t.overload
def _coconut_back_star_compose(
    _f: _t.Callable[[_T, _U, _V], _W],
    _g: _t.Callable[..., _t.Tuple[_T, _U, _V]],
    ) -> _t.Callable[..., _W]: ...
@_t.overload
def _coconut_back_star_compose(*funcs: _Callable) -> _Callable:
    """Backward star composition operator (<*..).

    (<*..)(f, g) is effectively equivalent to (*args, **kwargs) -> f(*g(*args, **kwargs))."""
    ...


@_t.overload
def _coconut_forward_none_star_compose(
    _g: _t.Callable[_P, _t.Optional[_t.Tuple[_T]]],
    _f: _t.Callable[[_T], _U],
    ) -> _t.Callable[_P, _t.Optional[_U]]: ...
@_t.overload
def _coconut_forward_none_star_compose(
    _g: _t.Callable[_P, _t.Optional[_t.Tuple[_T, _U]]],
    _f: _t.Callable[[_T, _U], _V],
    ) -> _t.Callable[_P, _t.Optional[_V]]: ...
@_t.overload
def _coconut_forward_none_star_compose(
    _g: _t.Callable[_P, _t.Optional[_t.Tuple[_T, _U, _V]]],
    _f: _t.Callable[[_T, _U, _V], _W],
    ) -> _t.Callable[_P, _t.Optional[_W]]: ...
@_t.overload
def _coconut_forward_none_star_compose(
    _g: _t.Callable[..., _t.Optional[_t.Tuple[_T]]],
    _f: _t.Callable[[_T], _U],
    ) -> _t.Callable[..., _t.Optional[_U]]: ...
@_t.overload
def _coconut_forward_none_star_compose(
    _g: _t.Callable[..., _t.Optional[_t.Tuple[_T, _U]]],
    _f: _t.Callable[[_T, _U], _V],
    ) -> _t.Callable[..., _t.Optional[_V]]: ...
@_t.overload
def _coconut_forward_none_star_compose(
    _g: _t.Callable[..., _t.Optional[_t.Tuple[_T, _U, _V]]],
    _f: _t.Callable[[_T, _U, _V], _W],
    ) -> _t.Callable[..., _t.Optional[_W]]: ...
@_t.overload
def _coconut_forward_none_star_compose(*funcs: _Callable) -> _Callable:
    """Forward none-aware star composition operator (..?*>).

    (..?*>)(f, g) is effectively equivalent to (*args, **kwargs) -> g?(*f(*args, **kwargs))."""
    ...

@_t.overload
def _coconut_back_none_star_compose(
    _f: _t.Callable[[_T], _U],
    _g: _t.Callable[_P, _t.Optional[_t.Tuple[_T]]],
    ) -> _t.Callable[_P, _t.Optional[_U]]: ...
@_t.overload
def _coconut_back_none_star_compose(
    _f: _t.Callable[[_T, _U], _V],
    _g: _t.Callable[_P, _t.Optional[_t.Tuple[_T, _U]]],
    ) -> _t.Callable[_P, _t.Optional[_V]]: ...
@_t.overload
def _coconut_back_none_star_compose(
    _f: _t.Callable[[_T, _U, _V], _W],
    _g: _t.Callable[_P, _t.Optional[_t.Tuple[_T, _U, _V]]],
    ) -> _t.Callable[_P, _t.Optional[_W]]: ...
@_t.overload
def _coconut_back_none_star_compose(
    _f: _t.Callable[[_T], _U],
    _g: _t.Callable[..., _t.Optional[_t.Tuple[_T]]],
    ) -> _t.Callable[..., _t.Optional[_U]]: ...
@_t.overload
def _coconut_back_none_star_compose(
    _f: _t.Callable[[_T, _U], _V],
    _g: _t.Callable[..., _t.Optional[_t.Tuple[_T, _U]]],
    ) -> _t.Callable[..., _t.Optional[_V]]: ...
@_t.overload
def _coconut_back_none_star_compose(
    _f: _t.Callable[[_T, _U, _V], _W],
    _g: _t.Callable[..., _t.Optional[_t.Tuple[_T, _U, _V]]],
    ) -> _t.Callable[..., _t.Optional[_W]]: ...
@_t.overload
def _coconut_back_none_star_compose(*funcs: _Callable) -> _Callable:
    """Backward none-aware star composition operator (<*?..).

    (<*?..)(f, g) is effectively equivalent to (*args, **kwargs) -> f?(*g(*args, **kwargs))."""
    ...


@_t.overload
def _coconut_forward_dubstar_compose(
    _g: _t.Callable[_P, _t.Dict[_t.Text, _t.Any]],
    _f: _t.Callable[..., _T],
    ) -> _t.Callable[_P, _T]: ...
# @_t.overload
# def _coconut_forward_dubstar_compose(
#     _g: _t.Callable[..., _t.Dict[_t.Text, _t.Any]],
#     _f: _t.Callable[..., _T],
#     ) -> _t.Callable[..., _T]: ...
@_t.overload
def _coconut_forward_dubstar_compose(*funcs: _Callable) -> _Callable:
    """Forward double star composition operator (..**>).

    (..**>)(f, g) is effectively equivalent to (*args, **kwargs) -> g(**f(*args, **kwargs))."""
    ...

@_t.overload
def _coconut_back_dubstar_compose(
    _f: _t.Callable[..., _T],
    _g: _t.Callable[_P, _t.Dict[_t.Text, _t.Any]],
    ) -> _t.Callable[_P, _T]: ...
# @_t.overload
# def _coconut_back_dubstar_compose(
#     _f: _t.Callable[..., _T],
#     _g: _t.Callable[..., _t.Dict[_t.Text, _t.Any]],
#     ) -> _t.Callable[..., _T]: ...
@_t.overload
def _coconut_back_dubstar_compose(*funcs: _Callable) -> _Callable:
    """Backward double star composition operator (<**..).

    (<**..)(f, g) is effectively equivalent to (*args, **kwargs) -> f(**g(*args, **kwargs))."""
    ...


@_t.overload
def _coconut_forward_none_dubstar_compose(
    _g: _t.Callable[_P, _t.Optional[_t.Dict[_t.Text, _t.Any]]],
    _f: _t.Callable[..., _T],
    ) -> _t.Callable[_P, _t.Optional[_T]]: ...
# @_t.overload
# def _coconut_forward_none_dubstar_compose(
#     _g: _t.Callable[..., _t.Optional[_t.Dict[_t.Text, _t.Any]]],
#     _f: _t.Callable[..., _T],
#     ) -> _t.Callable[..., _t.Optional[_T]]: ...
@_t.overload
def _coconut_forward_none_dubstar_compose(*funcs: _Callable) -> _Callable:
    """Forward none-aware double star composition operator (..?**>).

    (..?**>)(f, g) is effectively equivalent to (*args, **kwargs) -> g?(**f(*args, **kwargs))."""
    ...

@_t.overload
def _coconut_back_none_dubstar_compose(
    _f: _t.Callable[..., _T],
    _g: _t.Callable[_P, _t.Optional[_t.Dict[_t.Text, _t.Any]]],
    ) -> _t.Callable[_P, _t.Optional[_T]]: ...
# @_t.overload
# def _coconut_back_none_dubstar_compose(
#     _f: _t.Callable[..., _T],
#     _g: _t.Callable[..., _t.Optional[_t.Dict[_t.Text, _t.Any]]],
#     ) -> _t.Callable[..., _t.Optional[_T]]: ...
@_t.overload
def _coconut_back_none_dubstar_compose(*funcs: _Callable) -> _Callable:
    """Backward none-aware double star composition operator (<**?..).

    (<**?..)(f, g) is effectively equivalent to (*args, **kwargs) -> f?(**g(*args, **kwargs))."""
    ...



def _coconut_pipe(
    x: _T,
    f: _t.Callable[[_T], _U],
) -> _U:
    """Pipe operator (|>). Equivalent to (x, f) -> f(x)."""
    ...
@_t.overload
def _coconut_star_pipe(
    xs: _t.Tuple[()],
    f: _t.Callable[[], _T],
) -> _T: ...
@_t.overload
def _coconut_star_pipe(
    xs: _t.Tuple[_T1],
    f: _t.Callable[[_T1], _T],
) -> _T: ...
@_t.overload
def _coconut_star_pipe(
    xs: _t.Tuple[_T1, _T2],
    f: _t.Callable[[_T1, _T2], _T],
) -> _T: ...
@_t.overload
def _coconut_star_pipe(
    xs: _t.Tuple[_T1, _T2, _T3],
    f: _t.Callable[[_T1, _T2, _T3], _T],
) -> _T: ...
@_t.overload
def _coconut_star_pipe(
    xs: _Iterable,
    f: _t.Callable[..., _T],
) -> _T:
    """Star pipe operator (*|>). Equivalent to (xs, f) -> f(*xs)."""
    ...
def _coconut_dubstar_pipe(
    kws: _t.Mapping[_t.Text, _t.Any],
    f: _t.Callable[..., _T],
) -> _T:
    """Double star pipe operator (**|>). Equivalent to (kws, f) -> f(**kws)."""
    ...

def _coconut_back_pipe(
    f: _t.Callable[[_T], _U],
    x: _T,
) -> _U:
    """Backward pipe operator (<|). Equivalent to (f, x) -> f(x)."""
    ...
@_t.overload
def _coconut_back_star_pipe(
    f: _t.Callable[[], _T],
    xs: _t.Tuple[()],
) -> _T: ...
@_t.overload
def _coconut_back_star_pipe(
    f: _t.Callable[[_T1], _T],
    xs: _t.Tuple[_T1],
) -> _T: ...
@_t.overload
def _coconut_back_star_pipe(
    f: _t.Callable[[_T1, _T2], _T],
    xs: _t.Tuple[_T1, _T2],
) -> _T: ...
@_t.overload
def _coconut_back_star_pipe(
    f: _t.Callable[[_T1, _T2, _T3], _T],
    xs: _t.Tuple[_T1, _T2, _T3],
) -> _T: ...
@_t.overload
def _coconut_back_star_pipe(
    f: _t.Callable[..., _T],
    xs: _Iterable,
) -> _T:
    """Backward star pipe operator (<*|). Equivalent to (f, xs) -> f(*xs)."""
    ...
def _coconut_back_dubstar_pipe(
    f: _t.Callable[..., _T],
    kws: _t.Mapping[_t.Text, _t.Any],
) -> _T:
    """Backward double star pipe operator (<**|). Equivalent to (f, kws) -> f(**kws)."""
    ...

def _coconut_none_pipe(
    x: _t.Optional[_T],
    f: _t.Callable[[_T], _U],
) -> _t.Optional[_U]:
    """Nullable pipe operator (|?>). Equivalent to (x, f) -> f(x) if x is not None else None."""
    ...
def _coconut_none_star_pipe(
    xs: _t.Optional[_Iterable],
    f: _t.Callable[..., _T],
) -> _t.Optional[_T]:
    """Nullable star pipe operator (|?*>). Equivalent to (xs, f) -> f(*xs) if xs is not None else None."""
    ...
def _coconut_none_dubstar_pipe(
    kws: _t.Optional[_t.Mapping[_t.Text, _t.Any]],
    f: _t.Callable[..., _T],
) -> _t.Optional[_T]:
    """Nullable double star pipe operator (|?**>). Equivalent to (kws, f) -> f(**kws) if kws is not None else None."""
    ...

def _coconut_back_none_pipe(
    f: _t.Callable[[_T], _U],
    x: _t.Optional[_T],
) -> _t.Optional[_U]:
    """Nullable backward pipe operator (<?|). Equivalent to (f, x) -> f(x) if x is not None else None."""
    ...
def _coconut_back_none_star_pipe(
    f: _t.Callable[..., _T],
    xs: _t.Optional[_Iterable],
) -> _t.Optional[_T]:
    """Nullable backward star pipe operator (<*?|). Equivalent to (f, xs) -> f(*xs) if xs is not None else None."""
    ...
def _coconut_back_none_dubstar_pipe(
    f: _t.Callable[..., _T],
    kws: _t.Optional[_t.Mapping[_t.Text, _t.Any]],
) -> _t.Optional[_T]:
    """Nullable backward double star pipe operator (<**?|). Equivalent to (kws, f) -> f(**kws) if kws is not None else None."""
    ...


def _coconut_assert_msg(expr: _t.Text, *names_and_values: _t.Any) -> _t.Text: ...
def _coconut_eager_thunk(thunk: _t.Callable[[], _T], class_vars: _t.Mapping[_t.Text, _t.Any] = ...) -> _t.Callable[[], _T]: ...
def _coconut_assert(cond: _t.Any, msg: _t.Optional[_t.Text] = None) -> None:
    """Assert operator (assert). Asserts condition with optional message."""
    assert cond, msg


def _coconut_raise(
    exc: _t.Optional[_t.Union[BaseException, _t.Type[BaseException]]] = None,
    from_exc: _t.Optional[BaseException] = None,
) -> _t.NoReturn:
    """Raise operator (raise). Raises exception with optional cause."""
    ...


# (a class, so that lift can tell type checkers what lifting it gives, since they can't work that out from overloads)
class _coconut_bool_and_or:
    """The type of _coconut_bool_and and _coconut_bool_or."""
    def __call__(self, a: _T, b: _U) -> _t.Union[_T, _U]: ...

class _coconut_bool_and_func(_coconut_bool_and_or):
    """Boolean and operator (and). Equivalent to (a, b) -> a and b."""
    @_t.overload
    def __call__(self, a: _t.Literal[True], b: _T) -> _T: ...
    @_t.overload
    def __call__(self, a: _T, b: _U) -> _t.Union[_T, _U]: ...
_coconut_bool_and: _coconut_bool_and_func

class _coconut_bool_or_func(_coconut_bool_and_or):
    """Boolean or operator (or). Equivalent to (a, b) -> a or b."""
    @_t.overload
    def __call__(self, a: None, b: _T) -> _T: ...
    @_t.overload
    def __call__(self, a: _t.Literal[False], b: _T) -> _T: ...
    @_t.overload
    def __call__(self, a: _T, b: _U) -> _t.Union[_T, _U]: ...
_coconut_bool_or: _coconut_bool_or_func


# (these only have classes so that _coconut_complex_partial can have an overload for just their sections)
class _coconut_containment_func:
    def __call__(self, a: object, b: _t.Union[_t.Container[_t.Any], _t.Iterable[_t.Any]], /) -> bool: ...
class _coconut_in_func(_coconut_containment_func):
    """Containment operator (in). Equivalent to (a, b) -> a in b."""
_coconut_in: _coconut_in_func
class _coconut_not_in_func(_coconut_containment_func):
    """Negative containment operator (not in). Equivalent to (a, b) -> a not in b."""
_coconut_not_in: _coconut_not_in_func


@_t.overload
def _coconut_none_coalesce(a: _T, b: None) -> _T: ...
@_t.overload
def _coconut_none_coalesce(a: None, b: _T) -> _T: ...
@_t.overload
def _coconut_none_coalesce(a: _t.Optional[_T], b: _U) -> _t.Union[_T, _U]:
    """None coalescing operator (??). Equivalent to (a, b) -> a if a is not None else b."""
    ...


# (an instance of its own class so that the right operator sections of it, e.g. (.-1), can get the same types)
class _coconut_minus_func(__coconut.operator._coconut_sectionable[__coconut.operator._coconut_minus_make_right, __coconut.operator._coconut_minus_make_left]):
    # (the binary overloads come first so that passing (-) where a function of two arguments is expected uses them)
    @_t.overload
    def __call__(self, a: __coconut.operator._SupportsSub[_Tcontra, _Tco], b: _Tcontra, /) -> _Tco: ...
    @_t.overload
    def __call__(self, a: _Tcontra, b: __coconut.operator._SupportsRSub[_Tcontra, _Tco], /) -> _Tco: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
    @_t.overload
    def __call__(self, a: __coconut.operator._SupportsNeg[_Tco], /) -> _Tco:
        """Minus operator (-). Effectively equivalent to (a, b=None) => a - b if b is not None else -a."""
        ...
_coconut_minus: _coconut_minus_func


@_t.overload
def _coconut_comma_op(_x: _T) -> _t.Tuple[_T]: ...
@_t.overload
def _coconut_comma_op(_x: _T, _y: _U) -> _t.Tuple[_T, _U]: ...
@_t.overload
def _coconut_comma_op(_x: _T, _y: _U, _z: _V) -> _t.Tuple[_T, _U, _V]: ...
@_t.overload
def _coconut_comma_op(*args: _T) -> _t.Tuple[_T, ...]: ...
@_t.overload
def _coconut_comma_op(*args: _t.Any) -> _Tuple:
    """Comma operator (,). Equivalent to (*args) -> args."""
    ...


@_t.overload
def _coconut_chain_op(
    iter1: _t.Iterable[_T],
    iter2: _t.Iterable[_U],
    /,
) -> flatten[_t.Union[_T, _U]]:
    ...
@_t.overload
def _coconut_chain_op(*iterables: _t.Iterable[_T]) -> flatten[_T]:
    """Iterator chaining operator (::). Equivalent to (*iterables) => flatten(iterables).

    Unlike a :: b, (::)(a, b) evaluates its arguments when it's called, rather than lazily."""
    ...


def _coconut_if_op(cond: _t.Any, if_true: _T, if_false: _U) -> _t.Union[_T, _U]:
    """If operator (if). Equivalent to (cond, if_true, if_false) => if_true if cond else if_false."""
    ...


if sys.version_info < (3, 5):
    @_t.overload
    def _coconut_matmul(a: _T, b: _T) -> _T: ...
    @_t.overload
    def _coconut_matmul(a: _t.Any, b: _t.Any) -> _t.Any:
        """Matrix multiplication operator (@). Implements operator.matmul on any Python version."""
        ...
else:
    _coconut_matmul = _coconut.operator.matmul



def makedata(data_type: _t.Type[_T], *args: _t.Any, fallback_to_init: bool = False) -> _T:
    """Construct an object of the given data_type containing the given arguments."""
    ...
@_deprecated("use makedata instead")
def datamaker(data_type: _t.Type[_T]) -> _t.Callable[..., _T]:
    """DEPRECATED: use makedata instead."""
    ...


def derive_data_methods(cls: _T) -> _T:
    """Class decorator for data types that derives the comparison and sequence methods that a data type doesn't define
    from the ones that it does (comparisons as functools.total_ordering does, and __iter__ from __getitem__ and __len__).

    Type checkers don't see the derived methods, but see tuple's, in a tuple of what the data type's own sequence methods give."""
    ...


def _coconut_data_reduce(self: _t.Any) -> _t.Tuple[_t.Any, ...]:
    """Pickle and copy an object of a Coconut data type by its fields, as makedata does."""
    ...


class multiset(_collections.Counter[_T]):
    """multiset is a version of set that counts the number of times each element is added.

    Subclass of collections.Counter that additionally implements the full Set and MutableSet
    interfaces (and is registered as a collections.abc.MutableSet). Set operations with other
    sets treat them as having each of their items once."""
    def add(self, item: _T) -> None:
        """Add an element to a multiset."""
        ...
    def discard(self, item: _T) -> None:
        """Remove an element from a multiset if it is a member."""
        ...
    def remove(self, item: _T, *, allow_missing: bool = False) -> None:
        """Remove an element from a multiset; it must be a member."""
        ...
    @_t.overload
    def pop(self) -> _T:
        """With no arguments, remove and return one occurrence of some element of a multiset (raising a KeyError if it's empty).
        With arguments, the same as Counter.pop(item[, default])."""
        ...
    @_t.overload
    def pop(self, key: _T, /) -> int: ...
    @_t.overload
    def pop(self, key: _T, default: int, /) -> int: ...
    @_t.overload
    def pop(self, key: _T, default: _U, /) -> _t.Union[int, _U]: ...
    def isdisjoint(self, other: _t.Iterable[_t.Any]) -> bool:
        """Return True if a multiset has no elements in common with another iterable."""
        ...
    def __le__(self, other: _t.Union[_collections.Counter[_t.Any], _t.AbstractSet[_t.Any]]) -> bool: ...
    def __lt__(self, other: _t.Union[_collections.Counter[_t.Any], _t.AbstractSet[_t.Any]]) -> bool: ...
    def __ge__(self, other: _t.Union[_collections.Counter[_t.Any], _t.AbstractSet[_t.Any]]) -> bool: ...
    def __gt__(self, other: _t.Union[_collections.Counter[_t.Any], _t.AbstractSet[_t.Any]]) -> bool: ...
    def __xor__(self, other: _t.Union[_collections.Counter[_U], _t.AbstractSet[_U]]) -> multiset[_t.Union[_T, _U]]: ...
    def __add__(self, other: _collections.Counter[_U]) -> multiset[_t.Union[_T, _U]]: ...
    def __sub__(self, other: _t.Union[_collections.Counter[_U], _t.AbstractSet[_U]]) -> multiset[_T]: ...
    def __and__(self, other: _t.Union[_collections.Counter[_U], _t.AbstractSet[_U]]) -> multiset[_T]: ...
    def __or__(self, other: _t.Union[_collections.Counter[_U], _t.AbstractSet[_U]]) -> multiset[_t.Union[_T, _U]]: ...  # type: ignore[override]
    def __rxor__(self, other: _t.AbstractSet[_U]) -> multiset[_t.Union[_T, _U]]: ...
    def __rsub__(self, other: _t.AbstractSet[_U]) -> multiset[_U]: ...
    def __rand__(self, other: _t.AbstractSet[_U]) -> multiset[_U]: ...
    def __ror__(self, other: _t.AbstractSet[_U]) -> multiset[_t.Union[_T, _U]]: ...  # type: ignore[override]
    def __ixor__(self, other: _t.Union[_t.Mapping[_T, int], _t.AbstractSet[_T]]) -> _Self: ...  # type: ignore[override,misc]
    def __isub__(self, other: _t.Union[_t.Mapping[_T, int], _t.AbstractSet[_t.Any]]) -> _Self: ...  # type: ignore[override,misc]
    def __iand__(self, other: _t.Union[_t.Mapping[_T, int], _t.AbstractSet[_t.Any]]) -> _Self: ...  # type: ignore[override,misc]
    def __ior__(self, other: _t.Union[_t.Mapping[_T, int], _t.AbstractSet[_T]]) -> _Self: ...  # type: ignore[override,misc]
    def __pos__(self) -> multiset[_T]: ...
    def __neg__(self) -> multiset[_T]: ...
    def count(self, item: _T) -> int:
        """Return the number of times an element occurs in a multiset.
        Equivalent to multiset[item], but additionally verifies the count is non-negative."""
        ...
    def total(self) -> int:
        """Compute the sum of the counts in a multiset.
        Note that total is different from len(multiset), which only counts the unique elements."""
        ...
    if not MYPY:
        def __sizeof__(self) -> object: ...  # type: ignore[override]
    def __fmap__(self, func: _t.Callable[[_T], _U]) -> multiset[_U]: ...
_coconut_multiset = multiset


# (the same as typeshed's frozendict except for its constructor, and used on all Python versions so that code type checks
#  the same way on all of them, since Pyright checks calls to typeshed's frozendict against its __init__, which takes no arguments)
class frozendict(_t.Mapping[_K, _Vco]):
    """frozendict(mapping=(), /, **kwargs) is an immutable, hashable mapping (backported from Python 3.15).
    Like dict, it keeps insertion order, but equality and hashing don't depend on it."""
    @_t.overload
    def __init__(self) -> None: ...
    @_t.overload
    def __init__(self: frozendict[str, _Vco], **kwargs: _Vco) -> None: ...
    @_t.overload
    def __init__(self, map: _t.Mapping[_K, _Vco], /) -> None: ...
    @_t.overload
    def __init__(self: frozendict[str, _Vco], map: _t.Mapping[str, _Vco], /, **kwargs: _Vco) -> None: ...
    @_t.overload
    def __init__(self, iterable: _t.Iterable[_t.Tuple[_K, _Vco]], /) -> None: ...
    @_t.overload
    def __init__(self: frozendict[str, _Vco], iterable: _t.Iterable[_t.Tuple[str, _Vco]], /, **kwargs: _Vco) -> None: ...
    def copy(self) -> frozendict[_K, _Vco]: ...
    @_t.overload
    @classmethod
    def fromkeys(cls, iterable: _t.Iterable[_T], value: None = None, /) -> frozendict[_T, _t.Optional[_t.Any]]: ...
    @_t.overload
    @classmethod
    def fromkeys(cls, iterable: _t.Iterable[_T], value: _S, /) -> frozendict[_T, _S]: ...
    @_t.overload  # type: ignore[override, unused-ignore]
    def get(self, key: _K, default: None = None, /) -> _t.Optional[_Vco]: ...
    @_t.overload
    def get(self, key: _K, default: _Vco, /) -> _Vco: ...  # type: ignore[misc, unused-ignore]  # pyright: ignore[reportGeneralTypeIssues]
    @_t.overload
    def get(self, key: _K, default: _T, /) -> _t.Union[_Vco, _T]: ...
    def keys(self) -> _t.KeysView[_K]: ...
    def values(self) -> _t.ValuesView[_Vco]: ...
    def items(self) -> _t.ItemsView[_K, _Vco]: ...
    def __len__(self) -> int: ...
    def __getitem__(self, key: _K, /) -> _Vco: ...
    def __reversed__(self) -> _t.Iterator[_K]: ...
    def __iter__(self) -> _t.Iterator[_K]: ...
    def __hash__(self) -> int: ...
    def __class_getitem__(cls, item: _t.Any, /) -> _t.Any: ...
    def __or__(self, value: _t.Mapping[_T1, _T2], /) -> frozendict[_t.Union[_K, _T1], _t.Union[_Vco, _T2]]: ...
    @_t.overload
    def __ror__(self, value: _t.Dict[_T1, _T2], /) -> _t.Dict[_t.Union[_K, _T1], _t.Union[_Vco, _T2]]: ...
    @_t.overload
    def __ror__(self, value: frozendict[_T1, _T2], /) -> frozendict[_t.Union[_K, _T1], _t.Union[_Vco, _T2]]: ...
_coconut_frozendict = frozendict


# (type checkers only see what they recognize as a sentinel as one: MyPy, for which MYPY is always true, doesn't see through
#  an alias of typing_extensions.sentinel, and Pyright only knows typing_extensions.Sentinel, its old name; MyPy below 2.5
#  doesn't know about sentinels, and so sees them as Any)
if MYPY:
    from typing_extensions import sentinel as sentinel  # type: ignore[attr-defined, unused-ignore]
else:
    from typing_extensions import Sentinel as _Sentinel
    sentinel = _Sentinel


# (every object has the __sizeof__ that these take, except for those of Coconut's own types that have their own overloads of fmap,
#  so that type checkers can get to these, and then to the most common types, before those; see fmap)
class _coconut_SupportsFmapOver(_t.Protocol[_Tco, _Ucontra, _Vco]):
    """Anything with an __fmap__ method that takes a function from _Tco to _Ucontra."""
    def __sizeof__(self) -> int: ...
    def __fmap__(self, func: _t.Callable[[_Tco], _Ucontra], /) -> _Vco: ...

# (for the overloads of fmap that only Pyright sees; see below)
if not MYPY:
    class _coconut_SupportsFmap(_t.Protocol[_Tfunc_contra, _Tco]):
        """Anything with an __fmap__ method."""
        def __sizeof__(self) -> int: ...
        def __fmap__(self, func: _Tfunc_contra, /) -> _Tco: ...

    class _coconut_SupportsFmapToExactly(_t.Protocol[_Tco, _U, _Vco]):
        """_coconut_SupportsFmapOver, but __fmap__ has to take a function to exactly _U."""
        def __sizeof__(self) -> int: ...
        def __fmap__(self, func: _t.Callable[[_Tco], _U], /) -> _Vco: ...

    class _coconut_any_result: ...
    class _coconut_SupportsGenericFmap(_t.Protocol[_Tco, _Vco]):
        """Anything with an __fmap__ method that takes a function from _Tco to anything, even to a type it can't know about."""
        def __sizeof__(self) -> int: ...
        @_t.overload
        def __fmap__(self, func: _t.Callable[[_Tco], _t.Any], /) -> _Vco: ...
        @_t.overload
        def __fmap__(self, func: _t.Callable[[_Tco], _coconut_any_result], /) -> object: ...

_Tdata = _t.TypeVar("_Tdata", bound=_coconut_SupportsData)
# (bytearray has to come before bytes, since older type checkers treat bytearray as a subtype of bytes)
_Tarray = _t.TypeVar("_Tarray", bound="_coconut_array")
_Tbytes = _t.TypeVar("_Tbytes", bytearray, bytes)

_coconut_section = _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]]


# type checkers check fmap's overloads in order, and to check a nested call to fmap (e.g. xs |> fmap$(f) |> fmap$(g)), they check
#  all of its overloads again for every overload that they get to, which takes exponentially longer the more calls are nested,
#  so the most common types come first (Pyright only remembers what it found for the last eight types that the overloads
#  expect the nested call to have, so it's a lot faster when it gets to at most that many)
# (the overloads for Coconut's own types use nominal types rather than Protocols so that lambdas get the right argument types, and
#  since objects with a __getattr__, like xarray objects, would otherwise match any Protocol)
# (given a lambda, whose type has Any in it on its own, MyPy checks what's in it again for every overload with the right number of
#  parameters, and once more for each one that matches, and it gives the call a type with Any in it if they disagree, so it should
#  see as few of these as possible)
# (nothing matches this one, but type checkers take what fmap$(func) returns, for whatever they don't know to depend on what it's
#  called with, to be what the first overload returns, whatever that takes; for MyPy, that's everything)
@_t.overload
def fmap(func: _t.NoReturn, obj: _t.NoReturn, _coconut_no_call: _t.NoReturn) -> _t.Any: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: Expected[_T, _Texc]) -> Expected[_U, _Texc]: ...
if not MYPY:
    # (when Pyright matches an object with a generic __fmap__, it doesn't solve the type parameters of __fmap__ if the type that
    #  func returns has the type parameters of the function or class that the call is in in it, and gives fmap's result a type
    #  with __fmap__'s own type parameters in it, or no type at all, so in that case, the first of these overloads doesn't match,
    #  and the last of them makes what func returns Any in the type of the result; MyPy, for which MYPY is always true, gets all
    #  of it right, so it doesn't see any of these; Pyright also matches an overloaded func, such as a class like str, only after
    #  obj, so where the result has to be of a given type, it hasn't solved the type parameters of a generic __fmap__ yet when it
    #  needs them, so there's also one that hands a class to __fmap__ as it is)
    @_t.overload
    def fmap(func: _t.Callable[[_T], _U], obj: _coconut_SupportsFmapToExactly[_T, _U, _V]) -> _V: ...
    @_t.overload
    def fmap(func: _Tclass, obj: _coconut_SupportsFmap[_Tclass, _V]) -> _V: ...
    @_t.overload
    def fmap(func: _t.Callable[[_T], _t.Any], obj: _coconut_SupportsGenericFmap[_T, _V]) -> _V: ...
    @_t.overload
    def fmap(func: _t.Callable[[_T], _U], obj: _t.List[_T]) -> _t.List[_U]: ...
    # (fmap makes any iterator a map, so this is what nested calls for those get)
    @_t.overload
    def fmap(func: _t.Callable[[_T], _U], obj: map[_T]) -> map[_U]: ...
    @_t.overload
    def fmap(func: _t.Callable[[_T], _U], obj: multiset[_T]) -> multiset[_U]: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _coconut_SupportsFmapOver[_T, _U, _V]) -> _V: ...  # type: ignore[overload-overlap]
@_t.overload
def fmap(func: _t.Callable[[_t.Any], _t.Any], obj: _Tdata) -> _Tdata: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.Tuple[_T, ...]) -> _t.Tuple[_U, ...]: ...
# (only MyPy gets to this one, since Pyright already matched it above, where MyPy would match it before a subclass's __fmap__)
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.List[_T]) -> _t.List[_U]: ...
@_t.overload
def fmap(func: _t.Callable[[_t.Tuple[_K, _V]], _t.Tuple[_K2, _V2]], obj: _t.Dict[_K, _V], *, starmap_over_mappings: _t.Literal[False] = False) -> _t.Dict[_K2, _V2]: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.Set[_T]) -> _t.Set[_U]: ...
# (MyPy doesn't need its own overload for each of Coconut's own types, since the others that match them give the same type)
if not MYPY:
    @_t.overload
    def fmap(func: _t.Callable[[_T], _U], obj: starmap[_T]) -> starmap[_U]: ...
    @_t.overload
    def fmap(func: _t.Callable[[_T], _U], obj: flatten[_T]) -> _t.Union[flatten[_U], map[_U]]: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.Union[_t.Iterator[_T], map[_T], zip[_T], filter[_T], _t.KeysView[_T], _t.ValuesView[_T], _coconut_has_iter[_T], _coconut_count[_T], iterate[_T], unfold[_T], _coconut_lazy_slice[_T], cartesian_product[_T]]) -> map[_U]: ...
if not MYPY:
    @_t.overload
    def fmap(func: _t.Callable[[_t.Tuple[int, _T]], _U], obj: enumerate[_T]) -> map[_U]: ...
    # (Pyright solves the type parameters of what func takes when it's partially applied, as in fmap$(.+1), before it knows what obj
    #  is, so for the operator sections, which are overloaded, it gets something that then doesn't match obj; this one and the
    #  ones below are for that, and only match when the overloads before them for the same obj don't)
    @_t.overload
    def fmap(func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], obj: multiset[_t.Any]) -> multiset[_t.Any]: ...
@_t.overload
def fmap(func: _t.Callable[[str], str], obj: str) -> str: ...
@_t.overload
def fmap(func: _t.Callable[[int], int], obj: _Tbytes) -> _Tbytes: ...
@_t.overload
def fmap(func: _t.Callable[[int], _U], obj: range) -> map[_U]: ...
@_t.overload
def fmap(func: _t.Callable[[_t.Tuple[_K, _V]], _t.Tuple[_K2, _V2]], obj: frozendict[_K, _V], *, starmap_over_mappings: _t.Literal[False] = False) -> frozendict[_K2, _V2]: ...
@_t.overload
def fmap(func: _t.Callable[[_K, _V], _t.Tuple[_K2, _V2]], obj: frozendict[_K, _V], *, starmap_over_mappings: _t.Literal[True]) -> frozendict[_K2, _V2]: ...
@_t.overload
def fmap(func: _t.Callable[[_K, _V], _t.Tuple[_K2, _V2]], obj: _t.Dict[_K, _V], *, starmap_over_mappings: _t.Literal[True]) -> _t.Dict[_K2, _V2]: ...
@_t.overload
def fmap(func: _t.Callable[[_t.Tuple[_K, _V]], _t.Tuple[_K2, _V2]], obj: _t.Mapping[_K, _V], *, starmap_over_mappings: _t.Literal[False] = False) -> _t.Mapping[_K2, _V2]: ...
@_t.overload
def fmap(func: _t.Callable[[_K, _V], _t.Tuple[_K2, _V2]], obj: _t.Mapping[_K, _V], *, starmap_over_mappings: _t.Literal[True]) -> _t.Mapping[_K2, _V2]: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.AsyncIterable[_T]) -> _coconut_amap[_U]: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.FrozenSet[_T]) -> _t.FrozenSet[_U]: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.MutableSequence[_T]) -> _t.MutableSequence[_U]: ...
@_t.overload
def fmap(func: _t.Callable[[_t.Tuple[_K, _V]], _U], obj: _t.ItemsView[_K, _V]) -> map[_U]: ...
if not MYPY:
    @_t.overload
    def fmap(func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], obj: _t.List[_t.Any]) -> _t.List[_t.Any]: ...
    @_t.overload
    def fmap(func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], obj: _t.Tuple[_t.Any, ...]) -> _t.Tuple[_t.Any, ...]: ...
    @_t.overload
    def fmap(func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], obj: _t.Set[_t.Any]) -> _t.Set[_t.Any]: ...
    @_t.overload
    def fmap(func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], obj: _t.FrozenSet[_t.Any]) -> _t.FrozenSet[_t.Any]: ...
    @_t.overload
    def fmap(func: _t.Union[__coconut.operator._coconut_right_section[_t.Any], __coconut.operator._coconut_left_section[_t.Any]], obj: _t.Union[_t.Iterator[_t.Any], _t.KeysView[_t.Any], _t.ValuesView[_t.Any], range]) -> map[_t.Any]: ...
@_t.overload
def fmap(func: _t.Callable[..., _t.Any], obj: _coconut_array) -> _t.Any: ...
@_t.overload
def fmap(func: _t.Callable[[_T], _U], obj: _t.Iterable[_T], *, fallback_to_init: bool = False) -> _t.Iterable[_U]:
    """fmap(func, obj) creates a copy of obj with func applied to its contents.

    Supports:
    * Coconut data types
    * `str`, `dict`, `list`, `tuple`, `set`, `frozenset`, `bytes`, `bytearray`
    * `dict` (maps over .items())
    * `range`, iterators, and what a `dict`'s .keys(), .values(), and .items() return (gives a lazy `map`)
    * `array.array`, `types.MappingProxyType`, and the containers in `collections`
    * asynchronous iterables
    * numpy arrays (calls func on each element, as np.vectorize does)
    * pandas objects (uses .apply)

    Override by defining obj.__fmap__(func).
    """
    ...

_coconut_fmap = fmap


# (_coconut_handle_cls_kwargs[first_base, keyword_args] is only used as the first base class of a class
#  with keyword arguments, compiled for Python 2 and MyPy, which allows Annotated base classes)
from typing_extensions import Annotated as _Annotated
_coconut_handle_cls_kwargs = _Annotated


def _coconut_handle_cls_stargs(*args: _t.Any) -> _t.Any: ...


# (type checkers only see this on lambdas, since they see definitions of functions that don't need it; the lambda's parameters
#  aren't the ones that it takes)
def _coconut_def_params(pos_only: int = ..., kwd_only: int = ..., required: _t.Tuple[int, ...] = ..., star_arg: bool = ..., dubstar_arg: bool = ...) -> _t.Callable[[_t.Callable[..., _T]], _t.Callable[..., _T]]: ...


# (what isinstance and issubclass narrow to is the same as without it)
def _coconut_unionable(obj: _T, /) -> _T: ...


# (a tuple's items can have different types, which there's no way to split up into the right types)
@_t.overload
def _coconut_unpack(values: _t.Tuple[_t.Any, ...], before: _t.Optional[int], after: _t.Optional[int], nested: _t.Dict[int, _t.Any] = ...) -> _t.Any: ...
@_t.overload
def _coconut_unpack(values: _t.Iterable[_T], before: _t.Literal[1], after: _t.Literal[0]) -> _t.Tuple[_T, _t.List[_T]]: ...
@_t.overload
def _coconut_unpack(values: _t.Iterable[_T], before: _t.Literal[2], after: _t.Literal[0]) -> _t.Tuple[_T, _T, _t.List[_T]]: ...
@_t.overload
def _coconut_unpack(values: _t.Iterable[_T], before: _t.Literal[0], after: _t.Literal[1]) -> _t.Tuple[_t.List[_T], _T]: ...
@_t.overload
def _coconut_unpack(values: _t.Iterable[_T], before: _t.Literal[1], after: _t.Literal[1]) -> _t.Tuple[_T, _t.List[_T], _T]: ...
@_t.overload
def _coconut_unpack(values: _t.Iterable[_t.Any], before: _t.Optional[int], after: _t.Optional[int], nested: _t.Dict[int, _t.Any] = ...) -> _t.Any: ...


_coconut_self_match_types: _t.Tuple[_t.Type[_t.Any], ...] = (bool, bytearray, bytes, dict, float, frozenset, int, py_int, list, set, str, py_str, tuple)


# (what data patterns read the fields of data types through at runtime, which type checkers don't see them use)
def _coconut_tuple_getitem(self: _t.Tuple[_t.Any, ...], index: _t.Any, /) -> _t.Any: ...
def _coconut_tuple_len(self: _t.Tuple[_t.Any, ...], /) -> int: ...
_coconut_all_fields: slice
def _coconut_fields_eq(self: _t.Tuple[_t.Any, ...], other: _t.Any, /) -> bool: ...
def _coconut_fields_hash(self: _t.Tuple[_t.Any, ...], /) -> int: ...


def _coconut_self_match(cls: _t.Any, item: _t.Any) -> bool: ...
# (class patterns only call this for what isn't an ordinary class, and the other branch is what type checkers should see)
def _coconut_checkable(cls: object) -> _t.NoReturn: ...
def _coconut_matched_class(cls: _T) -> _T: ...


_coconut_iterable_types: _t.FrozenSet[_t.Type[_t.Iterable[_t.Any]]]
def _coconut_match_take(iterator: _t.Iterable[_T], iterable: _t.Any, num: _t.Optional[int], taken: _t.Any) -> _t.Tuple[_T, ...]: ...
def _coconut_match_rest(iterator: _T, iterable: _t.Any, num: int, taken: _t.Any) -> _T: ...
class _coconut_match_iterators:
    def __bool__(self) -> bool: ...
    def __nonzero__(self) -> bool: ...
    def take(self, iterator: _t.Iterable[_T], iterable: _t.Any, num: _t.Optional[int] = None) -> _t.Tuple[_T, ...]: ...
    def view(self, iterator: _T, iterable: _t.Any, num: int = 0) -> _T: ...
    def tee(self, iterator: _t.Iterator[_T]) -> _t.Iterator[_T]: ...
    def copy(self, iterator: _t.Iterator[_T]) -> _t.Iterator[_T]: ...
    def give(self, value: _T) -> _T: ...
    def give_all(self, *values: _t.Any) -> _t.List[_t.Any]: ...
    def finish(self, nums: _t.Tuple[int, ...], *values: _t.Any) -> _t.List[_t.Any]: ...
    def clear(self) -> None: ...
class _coconut_pattern_iterators(_coconut_match_iterators):
    def __init__(self, FunctionMatchError: _t.Any, iterable: _t.Any = None, taken: _t.Any = ()) -> None: ...
    def __call__(self, *args: _t.Any) -> _t.Any: ...

def _coconut_is_data_type(cls: _t.Any) -> bool: ...
# (these can also return None, but the code that uses them checks for that before it does anything else with what they
#  return, which type checkers don't see where it's used in another block, as by the alternatives of an or pattern)
_T_data = _t.TypeVar("_T_data", bound=__coconut._DataType)
class _coconut_NeverMatches(_t.Generic[_T_data]):
    """What _coconut_match_fields returns for a data pattern that never matches, since it leaves out fields without defaults
    or has more patterns than fields, which isn't a _coconut_matched_fields, what it always gets assigned to."""
# (this isn't in the _coconut namespace, since at the top level of a module, Pyright would have to work out what _coconut is
#  there to know what this is, which in a loop can depend on what's in the loop, so it would say that it refers to itself)
_coconut_matched_fields = _t.Tuple[_t.Any, ...]
# (a pattern with only keyword arguments leaves out a field without a default if the data type has more of those than it has
#  arguments, any of which could also be for an attribute that isn't a field)
_coconut_MakeableFrom0 = _t.Union[_t.Callable[[], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[()]]]]
_coconut_MakeableFrom1 = _t.Union[_t.Callable[[_t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object]]], _coconut_MakeableFrom0]
_coconut_MakeableFrom2 = _t.Union[_t.Callable[[_t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object]]], _coconut_MakeableFrom1]
_coconut_MakeableFrom3 = _t.Union[_t.Callable[[_t.Any, _t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object, object]]], _coconut_MakeableFrom2]
_coconut_MakeableFrom4 = _t.Union[_t.Callable[[_t.Any, _t.Any, _t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object, object, object]]], _coconut_MakeableFrom3]
_coconut_MakeableFrom5 = _t.Union[_t.Callable[[_t.Any, _t.Any, _t.Any, _t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object, object, object, object]]], _coconut_MakeableFrom4]
# (a pattern like int(n), where int really is the built-in, which binds n to the whole thing)
if not MYPY:
    @_t.overload
    def _coconut_match_fields(
        item: _T,
        cls: _t.Type[_t.Union[_builtins.int, _builtins.float, _builtins.str, _builtins.bytes, _builtins.bytearray, _builtins.list[_t.Any], _builtins.tuple[_t.Any, ...], _builtins.dict[_t.Any, _t.Any], _builtins.set[_t.Any], _builtins.frozenset[_t.Any]]],
        cls_name: _t.Literal["bool", "int", "py_int", "float", "str", "py_str", "bytes", "bytearray", "list", "tuple", "dict", "set", "frozenset"],
        num_pos: _t.Literal[1],
    ) -> _t.Tuple[_T]: ...
# (a data type that can be constructed from just that many arguments has defaults for the rest)
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Type[__coconut._DefaultedDataType],
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Tuple[_t.Text, ...] = ...,
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Union[_t.Callable[[], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[()]]]],
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Union[_t.Callable[[_t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object]]]],
    cls_name: _t.Text,
    num_pos: _t.Literal[1],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Union[_t.Callable[[_t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object]]]],
    cls_name: _t.Text,
    num_pos: _t.Literal[2],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Union[_t.Callable[[_t.Any, _t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object, object]]]],
    cls_name: _t.Text,
    num_pos: _t.Literal[3],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Union[_t.Callable[[_t.Any, _t.Any, _t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object, object, object]]]],
    cls_name: _t.Text,
    num_pos: _t.Literal[4],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Union[_t.Callable[[_t.Any, _t.Any, _t.Any, _t.Any, _t.Any], object], _t.Type[__coconut._DataTypeWithFields[_t.Tuple[object, object, object, object, object]]]],
    cls_name: _t.Text,
    num_pos: _t.Literal[5],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Type[_T_data],
    cls_name: _t.Text,
    num_pos: _t.Literal[0, 1, 2, 3, 4, 5],
) -> _coconut_NeverMatches[_T_data]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _coconut_MakeableFrom1,
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Tuple[_t.Text],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _coconut_MakeableFrom2,
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Tuple[_t.Text, _t.Text],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _coconut_MakeableFrom3,
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Tuple[_t.Text, _t.Text, _t.Text],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _coconut_MakeableFrom4,
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Tuple[_t.Text, _t.Text, _t.Text, _t.Text],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _coconut_MakeableFrom5,
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Tuple[_t.Text, _t.Text, _t.Text, _t.Text, _t.Text],
) -> _t.Tuple[_t.Any, ...]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Type[_T_data],
    cls_name: _t.Text,
    num_pos: _t.Literal[0],
    names: _t.Union[_t.Tuple[_t.Text], _t.Tuple[_t.Text, _t.Text], _t.Tuple[_t.Text, _t.Text, _t.Text], _t.Tuple[_t.Text, _t.Text, _t.Text, _t.Text], _t.Tuple[_t.Text, _t.Text, _t.Text, _t.Text, _t.Text]],
) -> _coconut_NeverMatches[_T_data]: ...
@_t.overload
def _coconut_match_fields(
    item: _t.Any,
    cls: _t.Any,
    cls_name: _t.Text,
    num_pos: int,
    names: _t.Tuple[_t.Text, ...] = ...,
    star: bool = ...,
    dubstar: bool = ...,
    data: bool = ...,
) -> _t.Tuple[_t.Any, ...]: ...
# (a data type is the tuple of its fields, but type checkers see one with its own sequence methods as a tuple of what those give,
#  and _T_fields_tuple is as in data_fields_tuple)
_T_fields_tuple = _TypeVar("_T_fields_tuple", default=_t.Any)
@_t.overload
def _coconut_match_data_fields(
    item: __coconut.data_items_of[_T_fields_tuple],
    cls: _t.Any,
    cls_name: _t.Text,
    num_pos: int,
    names: _t.Tuple[_t.Text, ...] = ...,
    star: bool = ...,
    dubstar: bool = ...,
    data: bool = ...,
) -> _T_fields_tuple: ...
# (what Pyright knows to be another data type before it's matched is a made-up subclass of both of them after isinstance, whose fields
#  it takes from the other one, so it shouldn't get them from the item)
@_t.overload
def _coconut_match_data_fields(
    item: _T,
    cls: _t.Type[_T],
    cls_name: _t.Text,
    num_pos: int,
    names: _t.Tuple[_t.Text, ...] = ...,
    star: bool = ...,
    dubstar: bool = ...,
    data: bool = ...,
) -> _T: ...
@_t.overload
def _coconut_match_data_fields(
    item: _T,
    cls: _t.Any,
    cls_name: _t.Text,
    num_pos: int,
    names: _t.Tuple[_t.Text, ...] = ...,
    star: bool = ...,
    dubstar: bool = ...,
    data: bool = ...,
) -> _T: ...


# (what except clauses with guards compile to: the exception being handled if it's one of the given types)
@_t.overload
def _coconut_caught(types: _t.Type[_Texc]) -> _t.Tuple[_Texc, ...]: ...
@_t.overload
def _coconut_caught(types: _t.Tuple[_t.Type[_Texc], _t.Type[_Texc2]]) -> _t.Tuple[_t.Union[_Texc, _Texc2], ...]: ...
@_t.overload
def _coconut_caught(types: _t.Tuple[_t.Type[_Texc], _t.Type[_Texc2], _t.Type[_Texc3]]) -> _t.Tuple[_t.Union[_Texc, _Texc2, _Texc3], ...]: ...
@_t.overload
def _coconut_caught(types: _t.Tuple[_t.Type[_Texc], _t.Type[_Texc2], _t.Type[_Texc3], _t.Type[_Texc4]]) -> _t.Tuple[_t.Union[_Texc, _Texc2, _Texc3, _Texc4], ...]: ...
@_t.overload
def _coconut_caught(types: _t.Tuple[_t.Type[_Texc], _t.Type[_Texc2], _t.Type[_Texc3], _t.Type[_Texc4], _t.Type[_Texc5]]) -> _t.Tuple[_t.Union[_Texc, _Texc2, _Texc3, _Texc4, _Texc5], ...]: ...
@_t.overload
def _coconut_caught(types: _t.Tuple[_t.Type[_Texc], ...]) -> _t.Tuple[_Texc, ...]: ...


@_t.overload
def _coconut_except_if(caught: _t.Iterable[_t.Tuple[_Texc, _t.Any]]) -> _t.Type[_Texc]: ...
@_t.overload
def _coconut_except_if(caught: _t.Iterable[_Texc], guard: _t.Callable[[_Texc], _t.Any]) -> _t.Type[_Texc]: ...


# (what except* clauses compile to below Python 3.11: exc catches an instance of this class to type checkers, since the name of the
#  exception that it catches is then given one, and group is what split was last assigned to it, which is what each clause catches)
if sys.version_info >= (3, 11):
    class _coconut_except_star(BaseException):
        exc: _t.ClassVar[_t.Type[_coconut_except_star]]
        group: _t.Type[BaseExceptionGroup[BaseException]]
        matched: BaseException
        result: BaseException
        unhandled: bool
        def __init__(self, exc: BaseException, num_clauses: int) -> None: ...
        def clause(self, num: int) -> bool: ...
        @_t.overload
        def split(self, types: _t.Type[_Tnon_base_exc]) -> _t.Type[ExceptionGroup[_Tnon_base_exc]]: ...
        @_t.overload
        def split(self, types: _t.Type[_Texc]) -> _t.Type[BaseExceptionGroup[_Texc]]: ...
        @_t.overload
        def split(self, types: _t.Tuple[_t.Type[_Tnon_base_exc], _t.Type[_Tnon_base_exc2]]) -> _t.Type[ExceptionGroup[_t.Union[_Tnon_base_exc, _Tnon_base_exc2]]]: ...
        @_t.overload
        def split(self, types: _t.Tuple[_t.Type[_Tnon_base_exc], _t.Type[_Tnon_base_exc2], _t.Type[_Tnon_base_exc3]]) -> _t.Type[ExceptionGroup[_t.Union[_Tnon_base_exc, _Tnon_base_exc2, _Tnon_base_exc3]]]: ...
        @_t.overload
        def split(self, types: _t.Tuple[_t.Type[_Tnon_base_exc], _t.Type[_Tnon_base_exc2], _t.Type[_Tnon_base_exc3], _t.Type[_Tnon_base_exc4]]) -> _t.Type[ExceptionGroup[_t.Union[_Tnon_base_exc, _Tnon_base_exc2, _Tnon_base_exc3, _Tnon_base_exc4]]]: ...
        @_t.overload
        def split(self, types: _t.Tuple[_t.Type[_Tnon_base_exc], _t.Type[_Tnon_base_exc2], _t.Type[_Tnon_base_exc3], _t.Type[_Tnon_base_exc4], _t.Type[_Tnon_base_exc5]]) -> _t.Type[ExceptionGroup[_t.Union[_Tnon_base_exc, _Tnon_base_exc2, _Tnon_base_exc3, _Tnon_base_exc4, _Tnon_base_exc5]]]: ...
        @_t.overload
        def split(self, types: _t.Tuple[_t.Type[_Tnon_base_exc], ...]) -> _t.Type[ExceptionGroup[_Tnon_base_exc]]: ...
        @_t.overload
        def split(self, types: _t.Tuple[_t.Type[_Texc], ...]) -> _t.Type[BaseExceptionGroup[_Texc]]: ...
        def __enter__(self) -> _t.Any: ...
        def __exit__(self, *args: _t.Any) -> None: ...
        def done(self) -> bool: ...
else:
    _coconut_except_star: _t.Any


@_t.overload
def _coconut_dict_merge(*dicts: _t.Mapping[_T, _U], for_func: bool = False) -> _t.Dict[_T, _U]: ...
@_t.overload
def _coconut_dict_merge(*dicts: _t.Mapping[_T, _t.Any], for_func: bool = False) -> _t.Dict[_T, _t.Any]: ...
@_t.overload
def _coconut_dict_merge(*dicts: _t.Mapping[_t.Any, _t.Any], for_func: bool = False) -> _t.Dict[_t.Any, _t.Any]: ...


class _coconut_flipped(_t.Generic[_Tfunc_co]):
    """The type of flip(func) (not a real class): func with its positional arguments reversed.

    Since how many arguments get reversed depends on how many are passed (for functions with default arguments),
    this has an overload for each number of positional arguments (up to five), first without and then with keyword
    arguments (which are passed through as they are, and so aren't type-checked here)."""
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[[_T], _V]], _a: _T, /) -> _V: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[[_T, _U], _V]], _b: _U, _a: _T, /) -> _V: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[[_T, _U, _V], _W]], _c: _V, _b: _U, _a: _T, /) -> _W: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[[_T, _U, _V, _W], _X]], _d: _W, _c: _V, _b: _U, _a: _T, /) -> _X: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[[_T, _U, _V, _W, _X], _Y]], _e: _X, _d: _W, _c: _V, _b: _U, _a: _T, /) -> _Y: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[_Concatenate[_T, _P], _V]], _a: _T, /, **kwargs: _t.Any) -> _V: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[_Concatenate[_T, _U, _P], _V]], _b: _U, _a: _T, /, **kwargs: _t.Any) -> _V: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[_Concatenate[_T, _U, _V, _P], _W]], _c: _V, _b: _U, _a: _T, /, **kwargs: _t.Any) -> _W: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[_Concatenate[_T, _U, _V, _W, _P], _X]], _d: _W, _c: _V, _b: _U, _a: _T, /, **kwargs: _t.Any) -> _X: ...
    @_t.overload
    def __call__(self: _coconut_flipped[_t.Callable[_Concatenate[_T, _U, _V, _W, _X, _P], _Y]], _e: _X, _d: _W, _c: _V, _b: _U, _a: _T, /, **kwargs: _t.Any) -> _Y: ...


@_t.overload
def flip(func: _Tfunc, nargs: None = None) -> _coconut_flipped[_Tfunc]: ...
@_t.overload
def flip(func: _t.Callable[_P, _T], nargs: _t.Literal[0, 1]) -> _t.Callable[_P, _T]: ...
@_t.overload
def flip(func: _t.Callable[_Concatenate[_T, _U, _P], _V], nargs: _t.Literal[2]) -> _t.Callable[_Concatenate[_U, _T, _P], _V]: ...
@_t.overload
def flip(func: _t.Callable[_Concatenate[_T, _U, _V, _P], _W], nargs: _t.Literal[3]) -> _t.Callable[_Concatenate[_V, _U, _T, _P], _W]: ...
@_t.overload
def flip(func: _t.Callable[..., _T], nargs: _t.Optional[_SupportsIndex] = None) -> _t.Callable[..., _T]:
    """Given a function, return a new function with inverse argument order.
    If nargs is passed, only the first nargs arguments are reversed."""
    ...


# (side_effect isn't Callable[[_T], Any], since then a partial like ident$(side_effect=print) would have
#  type checkers solve _T as what print takes, object, rather than staying generic)
def ident(x: _T, *, side_effect: _t.Optional[_t.Callable[[_t.Any], _t.Any]] = None) -> _T:
    """The identity function. Generally equivalent to x -> x. Useful in point-free programming.
    Accepts one keyword-only argument, side_effect, which specifies a function to call on the argument before it is returned."""
    ...
_coconut_ident = ident


class const(_t.Generic[_Tco]):
    """Create a function that, whatever its arguments, just returns the given value."""
    def __init__(self, value: _Tco) -> None: ...
    @property
    def value(self) -> _Tco: ...
    def __call__(self, *args: _t.Any, **kwargs: _t.Any) -> _Tco: ...


if MYPY:
    _coconut_mypy_section = _t.Union[
        __coconut.operator._coconut_right_section[_t.Any],
        __coconut.operator._coconut_left_section[_t.Any],
        __coconut.operator._coconut_itemgetter[_t.Any],
        __coconut.operator._coconut_itemgetter_0,
        __coconut.operator._coconut_itemgetter_1,
        __coconut.operator._coconut_itemgetter_2,
        __coconut.operator._coconut_itemgetter_3,
        __coconut.operator._coconut_itemgetter_neg_1,
    ]
    _coconut_mypy_overloaded = _t.Union[_coconut_bool_and_or, _coconut_generic_or_overloaded]
else:
    class _coconut_mypy_section:
        """Any operator or item section, but only to MyPy."""
    class _coconut_mypy_overloaded:
        """Any function that could be overloaded, but only to MyPy."""

class lift(_t.Generic[_Tfunc_co]):
    """Lift a function up so that all of its arguments are functions that all take the same arguments.

    For a binary function f(x, y) and two unary functions g(z) and h(z), lift works as the S' combinator:
        lift(f)(g, h)(z) == f(g(z), h(z))

    In general, lift is equivalent to:
        def lift(f) = ((*func_args, **func_kwargs) => (*args, **kwargs) => (
            f(*(g(*args, **kwargs) for g in func_args), **{k: h(*args, **kwargs) for k, h in func_kwargs.items()}))
        )

    lift also supports a shortcut form such that lift(f, *func_args, **func_kwargs) is equivalent to lift(f)(*func_args, **func_kwargs).
    """
    @property
    def func(self) -> _Tfunc_co: ...
    @_t.overload
    def __new__(cls, func: _Tfunc_co) -> lift[_Tfunc_co]: ...
    # (MyPy can't work out what a function lifted over operator sections, whose __call__s are overloaded, takes, or what an
    #  overloaded one returns)
    @_t.overload
    def __new__(cls, func: _coconut_mypy_overloaded, _g: _coconut_mypy_section, /, *func_args: _coconut_mypy_section) -> _t.Callable[[_t.Any], _t.Any]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[..., _W], _g: _coconut_mypy_section, /, *func_args: _coconut_mypy_section) -> _t.Callable[[_t.Any], _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _coconut_mypy_overloaded, _g: _coconut_mypy_overloaded, /, *func_args: _Callable, **func_kwargs: _Callable) -> _t.Callable[..., _t.Any]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[..., _W], _g: _coconut_mypy_overloaded, /, *func_args: _Callable, **func_kwargs: _Callable) -> _t.Callable[..., _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T], _W], _g: _t.Callable[_P, _T], /) -> _t.Callable[_P, _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U], _W], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], /) -> _t.Callable[_P, _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U, _V], _W], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], _i: _t.Callable[_P, _V], /) -> _t.Callable[_P, _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U, _V, _X], _W], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], _i: _t.Callable[_P, _V], _j: _t.Callable[_P, _X], /) -> _t.Callable[_P, _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U, _V, _X, _Y], _W], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], _i: _t.Callable[_P, _V], _j: _t.Callable[_P, _X], _k: _t.Callable[_P, _Y], /) -> _t.Callable[_P, _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U], _W], _g: _t.Callable[_P, _T], _h: _t.Callable[..., _U], /) -> _t.Callable[_P, _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _coconut_mypy_overloaded, *func_args: _Callable, **func_kwargs: _Callable) -> _t.Callable[..., _t.Any]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[..., _W], *func_args: _Callable, **func_kwargs: _Callable) -> _t.Callable[..., _W]: ...  # type: ignore[misc]
    # (as above)
    @_t.overload
    def __call__(self, _g: _coconut_mypy_section, _h: _coconut_mypy_section, /) -> _t.Callable[[_t.Any], _t.Any]: ...  # type: ignore[overload-overlap]
    @_t.overload
    def __call__(self, _g: _coconut_mypy_section, _h: _t.Callable[_P, _t.Any], /) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def __call__(self, _g: _coconut_mypy_overloaded, /, *func_args: _Callable, **func_kwargs: _Callable) -> _t.Callable[..., _t.Any]: ...
    @_t.overload
    def __call__(self, _g: _t.Callable[_P, _t.Any], _h: _coconut_mypy_section, /) -> _t.Callable[_P, _t.Any]: ...
    @_t.overload
    def __call__(self: lift[_coconut_bool_and_or], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], /) -> _t.Callable[_P, _t.Union[_T, _U]]: ...
    @_t.overload
    def __call__(self: lift[_t.Callable[[_T], _W]], _g: _t.Callable[_P, _T], /) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def __call__(self: lift[_t.Callable[[_T, _U], _W]], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], /) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def __call__(self: lift[_t.Callable[[_T, _U, _V], _W]], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], _i: _t.Callable[_P, _V], /) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def __call__(self: lift[_t.Callable[[_T, _U, _V, _X], _W]], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], _i: _t.Callable[_P, _V], _j: _t.Callable[_P, _X], /) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def __call__(self: lift[_t.Callable[[_T, _U, _V, _X, _Y], _W]], _g: _t.Callable[_P, _T], _h: _t.Callable[_P, _U], _i: _t.Callable[_P, _V], _j: _t.Callable[_P, _X], _k: _t.Callable[_P, _Y], /) -> _t.Callable[_P, _W]: ...
    @_t.overload
    def __call__(self, *func_args: _Callable, **func_kwargs: _Callable) -> _Callable: ...
_coconut_lift = lift

class lift_apart(lift[_Tfunc_co]):
    """Lift a function up so that all of its arguments are functions that each take separate arguments.

    For a binary function f(x, y) and two unary functions g(z) and h(z), lift_apart works as the D2 combinator:
        lift_apart(f)(g, h)(z, w) == f(g(z), h(w))

    In general, lift_apart is equivalent to:
        def lift_apart(func) = (*func_args, **func_kwargs) => (*args, **kwargs) => func(
            *(f(x) for f, x in zip(func_args, args, strict=True)),
            **{k: func_kwargs[k](kwargs[k]) for k in func_kwargs.keys() | kwargs.keys()},
        )

    lift_apart also supports a shortcut form such that lift_apart(f, *func_args, **func_kwargs) is equivalent to lift_apart(f)(*func_args, **func_kwargs).
    """
    @_t.overload
    def __new__(cls, func: _Tfunc_co) -> lift_apart[_Tfunc_co]: ...
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T], _W], _g: _t.Callable[[_X], _T], /) -> _t.Callable[[_X], _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U], _W], _g: _t.Callable[[_X], _T], _h: _t.Callable[[_Y], _U], /) -> _t.Callable[[_X, _Y], _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T, _U, _V], _W], _g: _t.Callable[[_X], _T], _h: _t.Callable[[_Y], _U], _i: _t.Callable[[_Z], _V], /) -> _t.Callable[[_X, _Y, _Z], _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T1, _T2, _T3, _T4], _W], _g: _t.Callable[[_U], _T1], _h: _t.Callable[[_V], _T2], _i: _t.Callable[[_X], _T3], _j: _t.Callable[[_Y], _T4], /) -> _t.Callable[[_U, _V, _X, _Y], _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[[_T1, _T2, _T3, _T4, _T5], _W], _g: _t.Callable[[_U], _T1], _h: _t.Callable[[_V], _T2], _i: _t.Callable[[_X], _T3], _j: _t.Callable[[_Y], _T4], _k: _t.Callable[[_Z], _T5], /) -> _t.Callable[[_U, _V, _X, _Y, _Z], _W]: ...  # type: ignore[misc]
    @_t.overload
    def __new__(cls, func: _t.Callable[..., _W], *func_args: _Callable, **func_kwargs: _Callable) -> _t.Callable[..., _W]: ...  # type: ignore[misc]
    @_t.overload  # type: ignore[override]
    def __call__(self: lift_apart[_t.Callable[[_T], _W]], _g: _t.Callable[[_X], _T], /) -> _t.Callable[[_X], _W]: ...
    @_t.overload
    def __call__(self: lift_apart[_t.Callable[[_T, _U], _W]], _g: _t.Callable[[_X], _T], _h: _t.Callable[[_Y], _U], /) -> _t.Callable[[_X, _Y], _W]: ...
    @_t.overload
    def __call__(self: lift_apart[_t.Callable[[_T, _U, _V], _W]], _g: _t.Callable[[_X], _T], _h: _t.Callable[[_Y], _U], _i: _t.Callable[[_Z], _V], /) -> _t.Callable[[_X, _Y, _Z], _W]: ...
    @_t.overload
    def __call__(self: lift_apart[_t.Callable[[_T1, _T2, _T3, _T4], _W]], _g: _t.Callable[[_U], _T1], _h: _t.Callable[[_V], _T2], _i: _t.Callable[[_X], _T3], _j: _t.Callable[[_Y], _T4], /) -> _t.Callable[[_U, _V, _X, _Y], _W]: ...
    @_t.overload
    def __call__(self: lift_apart[_t.Callable[[_T1, _T2, _T3, _T4, _T5], _W]], _g: _t.Callable[[_U], _T1], _h: _t.Callable[[_V], _T2], _i: _t.Callable[[_X], _T3], _j: _t.Callable[[_Y], _T4], _k: _t.Callable[[_Z], _T5], /) -> _t.Callable[[_U, _V, _X, _Y, _Z], _W]: ...
    @_t.overload
    def __call__(self, *func_args: _Callable, **func_kwargs: _Callable) -> _Callable: ...  # pyright: ignore[reportIncompatibleMethodOverride]


def all_equal(iterable: _t.Iterable[_t.Any], to: object = ...) -> bool:
    """For a given iterable, check whether all elements in that iterable are equal to each other.
    If 'to' is passed, check that all the elements are equal to that value.

    Supports numpy arrays. Assumes transitivity and 'x != y' being equivalent to 'not (x == y)'.
    """
    ...


# the type of map_using: anything that works like map(func, iterable)
_coconut_MapUsing = _t.Callable[..., _t.Iterable[_t.Any]]

class _coconut_collectby_func(_t.Protocol):
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: None = None,
        *,
        reduce_func: None = None,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.DefaultDict[_U, _t.List[_T]]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: _t.Callable[[_T], _W],
        *,
        reduce_func: None = None,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.DefaultDict[_U, _t.List[_W]]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: None = None,
        *,
        reduce_func: _t.Union[_t.Callable[[_T, _T], _T], _t.Literal[False]],
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.Dict[_U, _T]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: _t.Callable[[_T], _W],
        *,
        reduce_func: _t.Union[_t.Callable[[_W, _W], _W], _t.Literal[False]],
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.Dict[_U, _W]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: None = None,
        *,
        reduce_func: _t.Callable[[_X, _T], _X],
        reduce_func_init: _X,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.Dict[_U, _X]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: _t.Callable[[_T], _W],
        *,
        reduce_func: _t.Callable[[_X, _W], _X],
        reduce_func_init: _X,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.Dict[_U, _X]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _t.Any],
        iterable: _t.Iterable[_T],
        value_func: _t.Optional[_t.Callable[[_T], _t.Any]] = None,
        *,
        collect_in: _V,
        reduce_func: _t.Union[_t.Callable[[_t.Any, _t.Any], _t.Any], None, _t.Literal[False]] = False,
        reduce_func_init: _t.Any = ...,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _V: ...

class _coconut_parallel_collectby_func(_t.Protocol):
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: None = None,
        *,
        reduce_func: None = None,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.DefaultDict[_U, _t.List[_T]]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: _t.Callable[[_T], _W],
        *,
        reduce_func: None = None,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.DefaultDict[_U, _t.List[_W]]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: None = None,
        *,
        reduce_func: _t.Union[_t.Callable[[_T, _T], _T], _t.Literal[False]],
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.Dict[_U, _T]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: _t.Callable[[_T], _W],
        *,
        reduce_func: _t.Union[_t.Callable[[_W, _W], _W], _t.Literal[False]],
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.Dict[_U, _W]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: None = None,
        *,
        reduce_func: _t.Callable[[_X, _T], _X],
        reduce_func_init: _X,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.Dict[_U, _X]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _U],
        iterable: _t.Iterable[_T],
        value_func: _t.Callable[[_T], _W],
        *,
        reduce_func: _t.Callable[[_X, _W], _X],
        reduce_func_init: _X,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.Dict[_U, _X]: ...
    @_t.overload
    def __call__(
        self,
        key_func: _t.Callable[[_T], _t.Any],
        iterable: _t.Iterable[_T],
        value_func: _t.Optional[_t.Callable[[_T], _t.Any]] = None,
        *,
        collect_in: _V,
        reduce_func: _t.Union[_t.Callable[[_t.Any, _t.Any], _t.Any], None, _t.Literal[False]] = False,
        reduce_func_init: _t.Any = ...,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _V: ...

class _coconut_collectby_type(_coconut_collectby_func, _t.Protocol):
    """Collect the items in iterable into a dictionary of lists keyed by key_func(item).

    If value_func is passed, collect value_func(item) into each list instead of item.

    If reduce_func is passed, instead of collecting the items into lists, reduce over
    the items for each key with reduce_func, effectively implementing a MapReduce operation.

    If map_using is passed, calculate key_func and value_func by mapping them over
    the iterable using map_using as map. Useful with process_map/thread_map.
    """
    using_processes: _coconut_parallel_collectby_func
    using_threads: _coconut_parallel_collectby_func

collectby: _coconut_collectby_type


class _coconut_mapreduce_func(_t.Protocol):
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_U, _W]],
        iterable: _t.Iterable[_T],
        *,
        reduce_func: None = None,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.DefaultDict[_U, _t.List[_W]]: ...
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_U, _W]],
        iterable: _t.Iterable[_T],
        *,
        reduce_func: _t.Union[_t.Callable[[_W, _W], _W], _t.Literal[False]],
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.Dict[_U, _W]: ...
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_U, _W]],
        iterable: _t.Iterable[_T],
        *,
        reduce_func: _t.Callable[[_X, _W], _X],
        reduce_func_init: _X,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _t.Dict[_U, _X]: ...
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_t.Any, _t.Any]],
        iterable: _t.Iterable[_T],
        *,
        collect_in: _V,
        reduce_func: _t.Union[_t.Callable[[_t.Any, _t.Any], _t.Any], None, _t.Literal[False]] = False,
        reduce_func_init: _t.Any = ...,
        map_using: _t.Optional[_coconut_MapUsing] = None,
    ) -> _V: ...

class _coconut_parallel_mapreduce_func(_t.Protocol):
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_U, _W]],
        iterable: _t.Iterable[_T],
        *,
        reduce_func: None = None,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.DefaultDict[_U, _t.List[_W]]: ...
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_U, _W]],
        iterable: _t.Iterable[_T],
        *,
        reduce_func: _t.Union[_t.Callable[[_W, _W], _W], _t.Literal[False]],
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.Dict[_U, _W]: ...
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_U, _W]],
        iterable: _t.Iterable[_T],
        *,
        reduce_func: _t.Callable[[_X, _W], _X],
        reduce_func_init: _X,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _t.Dict[_U, _X]: ...
    @_t.overload
    def __call__(
        self,
        key_value_func: _t.Callable[[_T], _t.Tuple[_t.Any, _t.Any]],
        iterable: _t.Iterable[_T],
        *,
        collect_in: _V,
        reduce_func: _t.Union[_t.Callable[[_t.Any, _t.Any], _t.Any], None, _t.Literal[False]] = False,
        reduce_func_init: _t.Any = ...,
        ordered: bool = False,
        chunksize: int = 1,
        max_workers: _t.Optional[int] = None,
        timeout: _t.Optional[float] = None,
    ) -> _V: ...

class _coconut_mapreduce_type(_coconut_mapreduce_func, _t.Protocol):
    """Map key_value_func over iterable, then collect the values into a dictionary of lists keyed by the keys.

    If reduce_func is passed, instead of collecting the values into lists, reduce over
    the values for each key with reduce_func, effectively implementing a MapReduce operation.

    If collect_in is passed, initialize the collection from collect_in rather than as a
    collections.defaultdict (if reduce_func=None) or an empty dict (otherwise).

    If map_using is passed, calculate key_value_func by mapping them over
    the iterable using map_using as map. Useful with process_map/thread_map.
    """
    using_processes: _coconut_parallel_mapreduce_func
    using_threads: _coconut_parallel_mapreduce_func

mapreduce: _coconut_mapreduce_type
_coconut_mapreduce = mapreduce


def _namedtuple_of(**kwargs: _T) -> _t.Tuple[_T, ...]:
    """Construct an anonymous namedtuple of the given keyword arguments."""
    ...



@_t.overload
def async_map(
    async_func: _t.Callable[[_T1], _t.Awaitable[_U]],
    iter1: _t.Iterable[_T1],
    /,
    *,
    strict: bool = False,
) -> _t.Coroutine[_t.Any, _t.Any, _t.List[_U]]: ...
@_t.overload
def async_map(
    async_func: _t.Callable[[_T1, _T2], _t.Awaitable[_U]],
    iter1: _t.Iterable[_T1],
    iter2: _t.Iterable[_T2],
    /,
    *,
    strict: bool = False,
) -> _t.Coroutine[_t.Any, _t.Any, _t.List[_U]]: ...
@_t.overload
def async_map(
    async_func: _t.Callable[[_T1, _T2, _T3], _t.Awaitable[_U]],
    iter1: _t.Iterable[_T1],
    iter2: _t.Iterable[_T2],
    iter3: _t.Iterable[_T3],
    /,
    *,
    strict: bool = False,
) -> _t.Coroutine[_t.Any, _t.Any, _t.List[_U]]: ...
@_t.overload
def async_map(
    async_func: _t.Callable[..., _t.Awaitable[_U]],
    *iters: _Iterable,
    strict: bool = False,
) -> _t.Coroutine[_t.Any, _t.Any, _t.List[_U]]:
    """Map async_func over iters asynchronously using anyio."""
    ...


# (dict literals compile to _coconut_mk_dict(((k, v), ...)) and dict comprehensions to
#  _coconut_mk_dict(_coconut.iter(((k, v) for ...))) when compiling for Python 3.8 or earlier, which this types
#  as type checkers type dict displays, e.g. {"a": 1} as dict[str, int], rather than as the dict(...) call that
#  it is at runtime, which Pyright types as dict[Literal['a'], Literal[1]]; asynchronous dict comprehensions,
#  and ones that use super() or locals(), compile to _coconut_mk_dict({k: v async for ...}) there instead)
@_t.overload
def _coconut_mk_dict(items: _t.Dict[_T, _U], /) -> _t.Dict[_T, _U]: ...
@_t.overload
def _coconut_mk_dict(items: _t.Tuple[_t.Tuple[_T, _U], ...], /) -> _t.Dict[_T, _U]: ...
@_t.overload
def _coconut_mk_dict(items: _t.Iterable[_t.Tuple[_T, _U]], /) -> _t.Dict[_T, _U]: ...

# the compiler passes the class that type checkers should see an anonymous namedtuple as (a generic NamedTuple class
#  with its fields; see anon_namedtuple_types_code in the compiler) as _coconut_type, which gets its type parameters
#  from the types of the values of the fields
_coconut_anon_namedtuple_ts = _TypeVarTuple("_coconut_anon_namedtuple_ts")
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text],
    types: _t.Tuple[_t.Type[_T]],
) -> _t.Callable[[_T], _t.Tuple[_T]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, _t.Text],
    types: _t.Tuple[_t.Type[_T], _t.Type[_U]],
) -> _t.Callable[[_T, _U], _t.Tuple[_T, _U]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, _t.Text, _t.Text],
    types: _t.Tuple[_t.Type[_T], _t.Type[_U], _t.Type[_V]],
) -> _t.Callable[[_T, _U, _V], _t.Tuple[_T, _U, _V]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, ...],
    types: _t.Tuple[_t.Type[_T], ...],
) -> _t.Callable[..., _t.Tuple[_T, ...]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text],
    types: None = None,
) -> _t.Callable[[_T], _t.Tuple[_T]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, _t.Text],
    types: None = None,
) -> _t.Callable[[_T, _U], _t.Tuple[_T, _U]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, _t.Text, _t.Text],
    types: None = None,
) -> _t.Callable[[_T, _U, _V], _t.Tuple[_T, _U, _V]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, ...],
    types: _t.Optional[_t.Tuple[_t.Any, ...]] = None,
) -> _t.Callable[..., _t.Tuple[_t.Any, ...]]: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, ...],
    types: _t.Optional[_t.Tuple[_t.Any, ...]] = None,
    *,
    of_args: _t.Tuple[_Unpack[_coconut_anon_namedtuple_ts]],
    _coconut_type: _t.Optional[_t.Callable[[_Unpack[_coconut_anon_namedtuple_ts]], _T]],
) -> _T: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, ...],
    types: _t.Optional[_t.Tuple[_t.Any, ...]],
    of_args: _T,
) -> _T: ...
@_t.overload
def _coconut_mk_anon_namedtuple(
    fields: _t.Tuple[_t.Text, ...],
    *,
    of_args: _T,
) -> _T: ...


class _coconut_array(_t.Protocol):  # (such as a numpy array, but not a numpy scalar, which has no len)
    @property
    def ndim(self) -> int: ...
    def __len__(self) -> int: ...

@_t.overload
def _coconut_arr_concat_op(  # (this gives an array, but often not of the same type, which can include its number of dimensions)
    dim: int,
    arr: _coconut_array,
    /,
    *arrs: _t.Any,
) -> _t.Any: ...
@_t.overload
def _coconut_arr_concat_op(  # (as in [scalar ; array])
    dim: int,
    item: _t.Any,
    arr: _coconut_array,
    /,
    *arrs: _t.Any,
) -> _t.Any: ...

@_t.overload
def _coconut_arr_concat_op(
    dim: _t.Literal[1],
    *arrs: _t.Sequence[_T],
) -> _t.Sequence[_T]: ...
@_t.overload
def _coconut_arr_concat_op(
    dim: _t.Literal[1],
    *arrs: _T,
) -> _t.Sequence[_T]: ...

@_t.overload
def _coconut_arr_concat_op(
    dim: _t.Literal[2],
    *arrs: _t.Sequence[_t.Sequence[_T]],
) -> _t.Sequence[_t.Sequence[_T]]: ...
@_t.overload
def _coconut_arr_concat_op(
    dim: _t.Literal[2],
    *arrs: _t.Sequence[_T],
) -> _t.Sequence[_t.Sequence[_T]]: ...
@_t.overload
def _coconut_arr_concat_op(
    dim: _t.Literal[2],
    *arrs: _T,
) -> _t.Sequence[_t.Sequence[_T]]: ...

@_t.overload
def _coconut_arr_concat_op(dim: int, *arrs: _t.Any) -> _Sequence: ...



@_t.runtime_checkable
class _coconut_StdlibProtocol(_t.Protocol): ...

@_t.runtime_checkable
class _coconut_SupportsAdd(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (+) Protocol. Equivalent to:

        class SupportsAdd[T, U, V](Protocol):
            def __add__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __add__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsMinus(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (-) Protocol. Equivalent to:

        class SupportsMinus[T, U, V](Protocol):
            def __sub__(self: T, other: U) -> V:
                raise NotImplementedError
            def __neg__(self: T) -> V:
                raise NotImplementedError
    """
    def __sub__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError
    def __neg__(self: _Tco) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsMul(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (*) Protocol. Equivalent to:

        class SupportsMul[T, U, V](Protocol):
            def __mul__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __mul__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsPow(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (**) Protocol. Equivalent to:

        class SupportsPow[T, U, V](Protocol):
            def __pow__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __pow__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsTruediv(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (/) Protocol. Equivalent to:

        class SupportsTruediv[T, U, V](Protocol):
            def __truediv__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __truediv__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsFloordiv(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (//) Protocol. Equivalent to:

        class SupportsFloordiv[T, U, V](Protocol):
            def __floordiv__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __floordiv__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsMod(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (%) Protocol. Equivalent to:

        class SupportsMod[T, U, V](Protocol):
            def __mod__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __mod__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsAnd(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (&) Protocol. Equivalent to:

        class SupportsAnd[T, U, V](Protocol):
            def __and__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __and__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsXor(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (^) Protocol. Equivalent to:

        class SupportsXor[T, U, V](Protocol):
            def __xor__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __xor__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsOr(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (|) Protocol. Equivalent to:

        class SupportsOr[T, U, V](Protocol):
            def __or__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __or__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsLshift(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (<<) Protocol. Equivalent to:

        class SupportsLshift[T, U, V](Protocol):
            def __lshift__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __lshift__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsRshift(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (>>) Protocol. Equivalent to:

        class SupportsRshift[T, U, V](Protocol):
            def __rshift__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __rshift__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsMatmul(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (@) Protocol. Equivalent to:

        class SupportsMatmul[T, U, V](Protocol):
            def __matmul__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __matmul__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

@_t.runtime_checkable
class _coconut_SupportsInv(_t.Protocol, _t.Generic[_Tco, _Vco]):
    """Coconut (~) Protocol. Equivalent to:

        class SupportsInv[T, V](Protocol):
            def __invert__(self: T) -> V:
                raise NotImplementedError(...)
    """
    def __invert__(self: _Tco) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

class _coconut_SupportsLt(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (<) Protocol. Equivalent to:

        class SupportsLt[T, U, V](Protocol):
            def __lt__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __lt__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

class _coconut_SupportsLe(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (<=) Protocol. Equivalent to:

        class SupportsLe[T, U, V](Protocol):
            def __le__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __le__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

class _coconut_SupportsGt(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (>) Protocol. Equivalent to:

        class SupportsGt[T, U, V](Protocol):
            def __gt__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __gt__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError

class _coconut_SupportsGe(_t.Protocol, _t.Generic[_Tco, _Ucontra, _Vco]):
    """Coconut (>=) Protocol. Equivalent to:

        class SupportsGe[T, U, V](Protocol):
            def __ge__(self: T, other: U) -> V:
                raise NotImplementedError(...)
    """
    def __ge__(self: _Tco, other: _Ucontra, /) -> _Vco:  # pyright: ignore[reportGeneralTypeIssues]
        raise NotImplementedError
