# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Evan Hubinger
License: Apache 2.0
Description: MyPy stub file for __coconut__._coconut.operator, which is the operator module, but with types
for the functions in it that typeshed leaves untyped (e.g. truediv) or types as returning Any (the comparisons),
since Coconut's operator functions (e.g. (/) and (<)) and implicit partials (e.g. (.[0])) use them.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

import sys
import typing as _t

from operator import (
    abs as abs,
    attrgetter as attrgetter,
    concat as concat,
    contains as contains,
    countOf as countOf,
    delitem as delitem,
    getitem as getitem,
    iadd as iadd,
    iand as iand,
    iconcat as iconcat,
    ifloordiv as ifloordiv,
    ilshift as ilshift,
    imatmul as imatmul,
    imod as imod,
    imul as imul,
    index as index,
    indexOf as indexOf,
    inv as inv,
    invert as invert,
    ior as ior,
    ipow as ipow,
    irshift as irshift,
    is_ as is_,
    isub as isub,
    itruediv as itruediv,
    ixor as ixor,
    length_hint as length_hint,
    methodcaller as methodcaller,
    neg as neg,
    not_ as not_,
    pos as pos,
    setitem as setitem,
    sub as sub,
    truth as truth,
)

if sys.version_info >= (3, 11):
    from operator import call as call

# -----------------------------------------------------------------------------------------------------------------------
# PROTOCOLS:
# -----------------------------------------------------------------------------------------------------------------------

_T_contra = _t.TypeVar("_T_contra", contravariant=True)
_T_co = _t.TypeVar("_T_co", covariant=True)

class _SupportsAdd(_t.Protocol[_T_contra, _T_co]):
    def __add__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRAdd(_t.Protocol[_T_contra, _T_co]):
    def __radd__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsSub(_t.Protocol[_T_contra, _T_co]):
    def __sub__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRSub(_t.Protocol[_T_contra, _T_co]):
    def __rsub__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsNeg(_t.Protocol[_T_co]):
    def __neg__(self) -> _T_co: ...

class _SupportsMul(_t.Protocol[_T_contra, _T_co]):
    def __mul__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRMul(_t.Protocol[_T_contra, _T_co]):
    def __rmul__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsMod(_t.Protocol[_T_contra, _T_co]):
    def __mod__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRMod(_t.Protocol[_T_contra, _T_co]):
    def __rmod__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsTruediv(_t.Protocol[_T_contra, _T_co]):
    def __truediv__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRTruediv(_t.Protocol[_T_contra, _T_co]):
    def __rtruediv__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsFloordiv(_t.Protocol[_T_contra, _T_co]):
    def __floordiv__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRFloordiv(_t.Protocol[_T_contra, _T_co]):
    def __rfloordiv__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsPow(_t.Protocol[_T_contra, _T_co]):
    def __pow__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRPow(_t.Protocol[_T_contra, _T_co]):
    def __rpow__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsMatmul(_t.Protocol[_T_contra, _T_co]):
    def __matmul__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRMatmul(_t.Protocol[_T_contra, _T_co]):
    def __rmatmul__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsAnd(_t.Protocol[_T_contra, _T_co]):
    def __and__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRAnd(_t.Protocol[_T_contra, _T_co]):
    def __rand__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsOr(_t.Protocol[_T_contra, _T_co]):
    def __or__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsROr(_t.Protocol[_T_contra, _T_co]):
    def __ror__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsXor(_t.Protocol[_T_contra, _T_co]):
    def __xor__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRXor(_t.Protocol[_T_contra, _T_co]):
    def __rxor__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsLshift(_t.Protocol[_T_contra, _T_co]):
    def __lshift__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRLshift(_t.Protocol[_T_contra, _T_co]):
    def __rlshift__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRshift(_t.Protocol[_T_contra, _T_co]):
    def __rshift__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsRRshift(_t.Protocol[_T_contra, _T_co]):
    def __rrshift__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsLt(_t.Protocol[_T_contra, _T_co]):
    def __lt__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsGt(_t.Protocol[_T_contra, _T_co]):
    def __gt__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsLe(_t.Protocol[_T_contra, _T_co]):
    def __le__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsGe(_t.Protocol[_T_contra, _T_co]):
    def __ge__(self, other: _T_contra, /) -> _T_co: ...

class _SupportsEq(_t.Protocol[_T_contra, _T_co]):
    def __eq__(self, other: _T_contra, /) -> _T_co: ...  # type: ignore[override]

class _SupportsNe(_t.Protocol[_T_contra, _T_co]):
    def __ne__(self, other: _T_contra, /) -> _T_co: ...  # type: ignore[override]

class _SupportsGetItem(_t.Protocol[_T_contra, _T_co]):
    def __getitem__(self, key: _T_contra, /) -> _T_co: ...

# -----------------------------------------------------------------------------------------------------------------------
# ITEMGETTER:
# -----------------------------------------------------------------------------------------------------------------------

from typing_extensions import TypeVarTuple as _TypeVarTuple, Unpack as _Unpack

_K = _t.TypeVar("_K")
_V = _t.TypeVar("_V")
_Ts = _TypeVarTuple("_Ts")

# Coconut's implicit itemgetter partials (e.g. (.[0])) compile to itemgetter(<index>), so calling one returns whatever
#  indexing its argument with that index returns. For a tuple, type checkers only know the type of each of its items
#  when indexing it with a literal, but the index's type would lose its literal type (e.g. itemgetter(1) would be an
#  itemgetter[int]), so itemgetters with the indices 0, 1, 2, 3, and -1 get their own types, which give the type of a
#  tuple's item at that index, while ones with other indices give Any for tuples (rather than, e.g., int | str for
#  (.[4])((1, 2, 3, 4, "a"))). (Only Coconut's compiled code uses this module, which is why itemgetter can be a function,
#  and the literal overloads are meant to take precedence over the last one, despite their different return types.)
@_t.overload
def itemgetter(item: _t.Literal[0], /) -> _coconut_itemgetter_0: ...  # type: ignore[overload-overlap]
@_t.overload
def itemgetter(item: _t.Literal[1], /) -> _coconut_itemgetter_1: ...  # type: ignore[overload-overlap]
@_t.overload
def itemgetter(item: _t.Literal[2], /) -> _coconut_itemgetter_2: ...  # type: ignore[overload-overlap]
@_t.overload
def itemgetter(item: _t.Literal[3], /) -> _coconut_itemgetter_3: ...  # type: ignore[overload-overlap]
@_t.overload
def itemgetter(item: _t.Literal[-1], /) -> _coconut_itemgetter_neg_1: ...  # type: ignore[overload-overlap]
@_t.overload
def itemgetter(item: _K, /) -> _coconut_itemgetter[_K]: ...

class _coconut_itemgetter(_t.Generic[_K]):
    @_t.overload
    def __call__(self, obj: _t.Tuple[_t.Any, ...], /) -> _t.Any: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_K, _V], /) -> _V: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_t.Any, _t.Any], /) -> _t.Any: ...

# (these don't fall back to Any, since Pyright would otherwise use that fallback to make, e.g.,
#  xs: List[int] = pairs |> map$(.[1]) |> list check even when the pairs' second items aren't ints)
class _coconut_itemgetter_0:
    @_t.overload
    def __call__(self, obj: _t.Tuple[_V, _Unpack[_Ts]], /) -> _V: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_t.Any, _V], /) -> _V: ...
class _coconut_itemgetter_1:
    @_t.overload
    def __call__(self, obj: _t.Tuple[_t.Any, _V, _Unpack[_Ts]], /) -> _V: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_t.Any, _V], /) -> _V: ...
class _coconut_itemgetter_2:
    @_t.overload
    def __call__(self, obj: _t.Tuple[_t.Any, _t.Any, _V, _Unpack[_Ts]], /) -> _V: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_t.Any, _V], /) -> _V: ...
class _coconut_itemgetter_3:
    @_t.overload
    def __call__(self, obj: _t.Tuple[_t.Any, _t.Any, _t.Any, _V, _Unpack[_Ts]], /) -> _V: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_t.Any, _V], /) -> _V: ...
class _coconut_itemgetter_neg_1:
    @_t.overload
    def __call__(self, obj: _t.Tuple[_Unpack[_Ts], _V], /) -> _V: ...
    @_t.overload
    def __call__(self, obj: _SupportsGetItem[_t.Any, _V], /) -> _V: ...

# -----------------------------------------------------------------------------------------------------------------------
# OPERATOR FUNCTIONS:
# -----------------------------------------------------------------------------------------------------------------------

# each of these returns whatever the first argument's method for the operator returns, or else whatever
#  the second argument's reflected method for it returns, or else Any (rather than giving an error, since
#  methods with complex overloads, e.g. numpy's, might not match these protocols); they're instances of
#  their own classes so that the right operator sections of them (e.g. (.+1)) can get the same types

class _coconut_add_func:
    @_t.overload
    def __call__(self, a: _SupportsAdd[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRAdd[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
add: _coconut_add_func

class _coconut_mul_func:
    @_t.overload
    def __call__(self, a: _SupportsMul[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRMul[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
mul: _coconut_mul_func

class _coconut_mod_func:
    @_t.overload
    def __call__(self, a: _SupportsMod[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRMod[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
mod: _coconut_mod_func

class _coconut_truediv_func:
    @_t.overload
    def __call__(self, a: _SupportsTruediv[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRTruediv[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
truediv: _coconut_truediv_func

class _coconut_floordiv_func:
    @_t.overload
    def __call__(self, a: _SupportsFloordiv[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRFloordiv[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
floordiv: _coconut_floordiv_func

class _coconut_pow_func:
    @_t.overload
    def __call__(self, a: _SupportsPow[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRPow[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
pow: _coconut_pow_func

class _coconut_matmul_func:
    @_t.overload
    def __call__(self, a: _SupportsMatmul[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRMatmul[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
matmul: _coconut_matmul_func

class _coconut_and_func:
    @_t.overload
    def __call__(self, a: _SupportsAnd[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRAnd[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
and_: _coconut_and_func

class _coconut_or_func:
    @_t.overload
    def __call__(self, a: _SupportsOr[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsROr[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
or_: _coconut_or_func

class _coconut_xor_func:
    @_t.overload
    def __call__(self, a: _SupportsXor[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRXor[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
xor: _coconut_xor_func

class _coconut_lshift_func:
    @_t.overload
    def __call__(self, a: _SupportsLshift[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRLshift[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
lshift: _coconut_lshift_func

class _coconut_rshift_func:
    @_t.overload
    def __call__(self, a: _SupportsRshift[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsRRshift[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
rshift: _coconut_rshift_func

# (this only has a class so that (. is not None) can have a more precise type)
class _coconut_is_not_func:
    def __call__(self, a: object, b: object, /) -> bool: ...
is_not: _coconut_is_not_func

class _coconut_lt_func:
    @_t.overload
    def __call__(self, a: _SupportsLt[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsGt[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
lt: _coconut_lt_func

class _coconut_le_func:
    @_t.overload
    def __call__(self, a: _SupportsLe[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsGe[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
le: _coconut_le_func

class _coconut_gt_func:
    @_t.overload
    def __call__(self, a: _SupportsGt[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsLt[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
gt: _coconut_gt_func

class _coconut_ge_func:
    @_t.overload
    def __call__(self, a: _SupportsGe[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _T_contra, b: _SupportsLe[_T_contra, _T_co], /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
ge: _coconut_ge_func

class _coconut_eq_func:
    @_t.overload
    def __call__(self, a: _SupportsEq[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
eq: _coconut_eq_func

class _coconut_ne_func:
    @_t.overload
    def __call__(self, a: _SupportsNe[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
    @_t.overload
    def __call__(self, a: _t.Any, b: _t.Any, /) -> _t.Any: ...
ne: _coconut_ne_func
