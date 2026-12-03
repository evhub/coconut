# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Evan Hubinger
License: Apache 2.0
Description: MyPy stub file for __coconut__._coconut.operator, which is the operator module, but with types
for the functions in it that typeshed leaves untyped (e.g. truediv) or types as returning Any (the comparisons),
since Coconut's operator functions (e.g. (/) and (<)) use them.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

import sys
import typing as _t

from operator import (
    abs as abs,
    add as add,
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
    is_not as is_not,
    isub as isub,
    itemgetter as itemgetter,
    itruediv as itruediv,
    ixor as ixor,
    length_hint as length_hint,
    methodcaller as methodcaller,
    mod as mod,
    mul as mul,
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

# -----------------------------------------------------------------------------------------------------------------------
# OPERATOR FUNCTIONS:
# -----------------------------------------------------------------------------------------------------------------------

# each of these returns whatever the first argument's method for the operator returns, or else whatever
#  the second argument's reflected method for it returns, or else Any (rather than giving an error, since
#  methods with complex overloads, e.g. numpy's, might not match these protocols)

@_t.overload
def truediv(a: _SupportsTruediv[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def truediv(a: _T_contra, b: _SupportsRTruediv[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def truediv(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def floordiv(a: _SupportsFloordiv[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def floordiv(a: _T_contra, b: _SupportsRFloordiv[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def floordiv(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def pow(a: _SupportsPow[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def pow(a: _T_contra, b: _SupportsRPow[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def pow(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def matmul(a: _SupportsMatmul[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def matmul(a: _T_contra, b: _SupportsRMatmul[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def matmul(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def and_(a: _SupportsAnd[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def and_(a: _T_contra, b: _SupportsRAnd[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def and_(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def or_(a: _SupportsOr[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def or_(a: _T_contra, b: _SupportsROr[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def or_(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def xor(a: _SupportsXor[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def xor(a: _T_contra, b: _SupportsRXor[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def xor(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def lshift(a: _SupportsLshift[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def lshift(a: _T_contra, b: _SupportsRLshift[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def lshift(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def rshift(a: _SupportsRshift[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def rshift(a: _T_contra, b: _SupportsRRshift[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def rshift(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def lt(a: _SupportsLt[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def lt(a: _T_contra, b: _SupportsGt[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def lt(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def le(a: _SupportsLe[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def le(a: _T_contra, b: _SupportsGe[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def le(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def gt(a: _SupportsGt[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def gt(a: _T_contra, b: _SupportsLt[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def gt(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def ge(a: _SupportsGe[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def ge(a: _T_contra, b: _SupportsLe[_T_contra, _T_co], /) -> _T_co: ...
@_t.overload
def ge(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def eq(a: _SupportsEq[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def eq(a: _t.Any, b: _t.Any, /) -> _t.Any: ...

@_t.overload
def ne(a: _SupportsNe[_T_contra, _T_co], b: _T_contra, /) -> _T_co: ...
@_t.overload
def ne(a: _t.Any, b: _t.Any, /) -> _t.Any: ...
