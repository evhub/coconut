#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Basic Coconut constants and compatibility handling.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

import sys as _coconut_sys

# -----------------------------------------------------------------------------------------------------------------------
# VERSION:
# -----------------------------------------------------------------------------------------------------------------------

VERSION = "3.4.0"
VERSION_NAME = None
# False for release, int >= 1 for develop
DEVELOP = 62
ALPHA = False  # for pre releases rather than post releases

assert DEVELOP is False or DEVELOP >= 1, "DEVELOP must be False or an int >= 1"
assert DEVELOP or not ALPHA, "alpha releases are only for develop"

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def _indent(code, by=1, tabsize=4, strip=False, newline=False, initial_newline=False):
    """Indents every nonempty line of the given code."""
    return ("\n" if initial_newline else "") + "".join(
        (" " * (tabsize * by) if line.strip() else "") + line
        for line in (code.strip() if strip else code).splitlines(True)
    ) + ("\n" if newline else "")


def _get_target_info(target):
    """Return target information as a version tuple."""
    if not target or target == "universal":
        return ()
    elif len(target) == 1:
        return (int(target),)
    else:
        return (int(target[0]), int(target[1:]))


# -----------------------------------------------------------------------------------------------------------------------
# HEADER:
# -----------------------------------------------------------------------------------------------------------------------

_base_header = r'''
import functools as _coconut_functools
_coconut_getattr = getattr
def _coconut_wraps(base_func):
    def wrap(new_func):
        new_func_module = _coconut_getattr(new_func, "__module__")
        _coconut_functools.update_wrapper(new_func, base_func)
        if new_func_module is not None:
            new_func.__module__ = new_func_module
        return new_func
    return wrap
'''

# only the built-ins that the header reassigns (on some Python 3 version) are imported, so that reloading a module
#  starts from the original built-ins rather than wrapping Coconut's versions again (#400), while all the other
#  built-ins stay looked up in builtins, so that patching them there (e.g. mock.patch("builtins.open")) works (#402);
#  so if a new reassignment of a built-in is added to the header, it should be added here too
_base_py3_header = r'''from builtins import dict, map, super, zip, filter, reversed, enumerate, min, max
py_bytes, py_chr, py_dict, py_hex, py_input, py_int, py_map, py_object, py_oct, py_open, py_print, py_range, py_str, py_super, py_zip, py_filter, py_reversed, py_enumerate, py_repr, py_min, py_max = bytes, chr, dict, hex, input, int, map, object, oct, open, print, range, str, super, zip, filter, reversed, enumerate, repr, min, max
_coconut_py_str, _coconut_py_super, _coconut_py_dict, _coconut_py_min, _coconut_py_max, _coconut_type = str, super, dict, min, max, type
exec("_coconut_exec = exec")
class _coconut_partial(_coconut_functools.partial):
    if "__init__" in _coconut_functools.partial.__dict__:  # PyPy's has to be called
        def __new__(_coconut_cls, *args, **kwargs):
            self = _coconut_functools.partial.__new__(_coconut_cls, *args, **kwargs)
            self.__name__ = _coconut.getattr(args[0] if args else self.func, "__name__", None)
            return self
    else:  # much faster than overriding __new__
        def __init__(_coconut_self, *args, **kwargs):
            _coconut_self.__name__ = _coconut.getattr(args[0], "__name__", None)
    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return _coconut.types.MethodType(self, obj)
    @property
    def __signature__(self):
        return _coconut.inspect.signature(_coconut_functools.partial(self.func, *self.args, **self.keywords))
    def __repr__(self):
        return "functools.partial({0})".format(", ".join([_coconut.repr(self.func)] + [_coconut.repr(a) for a in self.args] + ["{0}={1}".format(k, _coconut.repr(v)) for k, v in self.keywords.items()]))
'''

# if a new assignment is added below, a new builtins import should be added alongside it
_base_py2_header = r'''from __builtin__ import chr, dict, hex, input, int, map, object, oct, open, print, range, str, super, zip, filter, reversed, enumerate, raw_input, xrange, repr, long, min, max, type
py_bytes, py_chr, py_dict, py_hex, py_input, py_int, py_map, py_object, py_oct, py_open, py_print, py_range, py_str, py_super, py_zip, py_filter, py_reversed, py_enumerate, py_raw_input, py_xrange, py_repr, py_min, py_max = bytes, chr, dict, hex, input, int, map, object, oct, open, print, range, str, super, zip, filter, reversed, enumerate, raw_input, xrange, repr, min, max
_coconut_py_raw_input, _coconut_py_xrange, _coconut_py_int, _coconut_py_long, _coconut_py_print, _coconut_py_str, _coconut_py_super, _coconut_py_unicode, _coconut_py_repr, _coconut_py_dict, _coconut_py_bytes, _coconut_py_min, _coconut_py_max, _coconut_type = raw_input, xrange, int, long, print, str, super, unicode, repr, dict, bytes, min, max, type
from collections import Sequence as _coconut_Sequence
from future_builtins import *
chr, str = unichr, unicode
from io import open
class _coconut_partial(_coconut_functools.partial):
    if "__init__" in _coconut_functools.partial.__dict__:  # PyPy's has to be called
        def __new__(_coconut_cls, *args, **kwargs):
            self = _coconut_functools.partial.__new__(_coconut_cls, *args, **kwargs)
            self.__name__ = _coconut.getattr(args[0] if args else self.func, "__name__", None)
            return self
    else:  # much faster than overriding __new__
        def __init__(_coconut_self, *args, **kwargs):
            _coconut_self.__name__ = _coconut.getattr(args[0], "__name__", None)
    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return _coconut.types.MethodType(self, obj, objtype)
    def __repr__(self):
        return "functools.partial({0})".format(", ".join([_coconut.repr(self.func)] + [_coconut.repr(a) for a in self.args] + ["{0}={1}".format(k, _coconut.repr(v)) for k, v in self.keywords.items()]))
    def __ne__(self, other):
        eq = self == other
        return _coconut.NotImplemented if eq is _coconut.NotImplemented else not eq
class object(object):
    __slots__ = ()
    def __ne__(self, other):
        eq = self == other
        return _coconut.NotImplemented if eq is _coconut.NotImplemented else not eq
    def __nonzero__(self):
        if _coconut.hasattr(self, "__bool__"):
            got = self.__bool__()
            if not _coconut.isinstance(got, _coconut.bool):
                raise _coconut.TypeError("__bool__ should return bool, returned " + _coconut_type(got).__name__)
            return got
        if _coconut.hasattr(_coconut_type(self), "__len__"):
            return _coconut.len(self) != 0
        return True
class int(_coconut_py_int):
    __slots__ = ()
    _coconut_is_int = True
    __doc__ = getattr(_coconut_py_int, "__doc__", "<see help(py_int)>")
    class __metaclass__(type):
        def __instancecheck__(cls, inst):
            return _coconut.isinstance(inst, (_coconut_py_int, _coconut_py_long))
        def __subclasscheck__(cls, subcls):
            return _coconut.issubclass(subcls, (_coconut_py_int, _coconut_py_long))
        def __eq__(cls, other):
            if other is _coconut_py_int or other is _coconut_py_long:
                return True
            # (the one that another file compiled with --standalone defines)
            if _coconut.isinstance(other, _coconut_type) and "_coconut_is_int" in cls.__dict__ and "_coconut_is_int" in other.__dict__:
                return True
            return _coconut_type.__eq__(cls, other)
        def __hash__(cls):
            return _coconut.hash(_coconut_py_int)
class bytes(_coconut_py_bytes):
    __slots__ = ()
    _coconut_is_bytes = True
    __doc__ = getattr(_coconut_py_bytes, "__doc__", "<see help(py_bytes)>")
    class __metaclass__(type):
        def __instancecheck__(cls, inst):
            return _coconut.isinstance(inst, _coconut_py_bytes)
        def __subclasscheck__(cls, subcls):
            return _coconut.issubclass(subcls, _coconut_py_bytes)
        def __eq__(cls, other):
            if other is _coconut_py_bytes:
                return True
            # (the one that another file compiled with --standalone defines)
            if _coconut.isinstance(other, _coconut_type) and "_coconut_is_bytes" in cls.__dict__ and "_coconut_is_bytes" in other.__dict__:
                return True
            return _coconut_type.__eq__(cls, other)
        def __hash__(cls):
            return _coconut.hash(_coconut_py_bytes)
    def __new__(self, *args):
        if not args:
            return b""
        elif _coconut.len(args) == 1:
            if _coconut.isinstance(args[0], _coconut.int):
                return b"\x00" * args[0]
            elif _coconut.isinstance(args[0], _coconut.bytes):
                return _coconut_py_bytes(args[0])
            else:
                return _coconut_py_bytes(_coconut.bytearray(args[0]))
        else:
            return args[0].encode(*args[1:])
class range(object):
    __slots__ = ("_xrange",)
    __doc__ = getattr(_coconut_py_xrange, "__doc__", "<see help(py_xrange)>")
    def __init__(self, *args):
        self._xrange = _coconut_py_xrange(*args)
    def __iter__(self):
        return _coconut.iter(self._xrange)
    def __reversed__(self):
        return _coconut.reversed(self._xrange)
    def __len__(self):
        return _coconut.len(self._xrange)
    def __bool__(self):
        return _coconut.bool(self._xrange)
    def __contains__(self, elem):
        return elem in self._xrange
    def __getitem__(self, index):
        if _coconut.isinstance(index, _coconut.slice):
            start, stop, step = self._args
            index_start, index_stop, index_step = index.indices(_coconut.len(self._xrange))
            return self.__class__(start + step * index_start, start + step * index_stop, step * index_step)
        else:
            return self._xrange[index]
    def count(self, elem):
        """Count the number of times elem appears in the range."""
        return _coconut_py_int(elem in self._xrange)
    def index(self, elem):
        """Find the index of elem in the range."""
        if elem not in self._xrange: raise _coconut.ValueError(_coconut.repr(elem) + " is not in range")
        start, _, step = self._xrange.__reduce_ex__(2)[1]
        return (elem - start) // step
    def __repr__(self):
        return _coconut.repr(self._xrange)[1:]
    @property
    def _args(self):
        return self._xrange.__reduce__()[1]
    @property
    def start(self):
        return self._args[0]
    @property
    def stop(self):
        return self._args[1]
    @property
    def step(self):
        return self._args[2]
    def __reduce_ex__(self, protocol):
        return (self.__class__, self._xrange.__reduce_ex__(protocol)[1])
    def __reduce__(self):
        return self.__reduce_ex__(_coconut.pickle.DEFAULT_PROTOCOL)
    def __hash__(self):
        return _coconut.hash(self._args)
    def __copy__(self):
        return self.__class__(*self._args)
    def __eq__(self, other):
        return self.__class__ is other.__class__ and self._args == other._args
_coconut_Sequence.register(range)
@_coconut_wraps(_coconut_py_print)
def print(*args, **kwargs):
    file = kwargs.get("file", _coconut_sys.stdout)
    if "flush" in kwargs:
        flush = kwargs["flush"]
        del kwargs["flush"]
    else:
        flush = False
    if _coconut.getattr(file, "encoding", None) is not None:
        _coconut_py_print(*(_coconut_py_unicode(x).encode(file.encoding) for x in args), **kwargs)
    else:
        _coconut_py_print(*args, **kwargs)
    if flush:
        file.flush()
@_coconut_wraps(_coconut_py_raw_input)
def input(*args, **kwargs):
    if _coconut.getattr(_coconut_sys.stdout, "encoding", None) is not None:
        return _coconut_py_raw_input(*args, **kwargs).decode(_coconut_sys.stdout.encoding)
    return _coconut_py_raw_input(*args, **kwargs).decode()
@_coconut_wraps(_coconut_py_repr)
def repr(obj):
    import __builtin__
    try:
        __builtin__.repr = _coconut_repr
        if _coconut.isinstance(obj, _coconut_py_unicode):
            return _coconut_py_unicode(_coconut_py_repr(obj)[1:])
        if _coconut.isinstance(obj, _coconut_py_str):
            return "b" + _coconut_py_unicode(_coconut_py_repr(obj))
        return _coconut_py_unicode(_coconut_py_repr(obj))
    finally:
        __builtin__.repr = _coconut_py_repr
ascii = _coconut_repr = repr
def raw_input(*args):
    """Coconut uses Python 3 'input' instead of Python 2 'raw_input'."""
    raise _coconut.NameError("Coconut uses Python 3 'input' instead of Python 2 'raw_input'")
def xrange(*args):
    """Coconut uses Python 3 'range' instead of Python 2 'xrange'."""
    raise _coconut.NameError("Coconut uses Python 3 'range' instead of Python 2 'xrange'")
def _coconut_exec(obj, globals=None, locals=None):
    """Execute the given source in the context of globals and locals."""
    if locals is None:
        locals = _coconut_sys._getframe(1).f_locals if globals is None else globals
    if globals is None:
        globals = _coconut_sys._getframe(1).f_globals
    if _coconut.isinstance(obj, _coconut_py_unicode) and "coding" in obj:
        lines = obj.split("\n", 2)
        for i in (0, 1):
            if i < _coconut.len(lines) and "coding" in lines[i] and lines[i].lstrip().startswith("#"):
                lines[i] = "#"  # Python 2 doesn't allow encoding declarations in unicode source, which Python 3 ignores
        obj = "\n".join(lines)
    exec(obj, globals, locals)
import operator as _coconut_operator
class _coconut_attrgetter(object):
    __slots__ = ("attrs",)
    def __init__(self, *attrs):
        self.attrs = attrs
    def __reduce_ex__(self, _):
        return self.__reduce__()
    def __reduce__(self):
        return (self.__class__, self.attrs)
    @staticmethod
    def _getattr(obj, attr):
        for name in attr.split("."):
            obj = _coconut.getattr(obj, name)
        return obj
    def __call__(self, obj):
        if _coconut.len(self.attrs) == 1:
            return self._getattr(obj, self.attrs[0])
        return _coconut.tuple(self._getattr(obj, attr) for attr in self.attrs)
_coconut_operator.attrgetter = _coconut_attrgetter
class _coconut_itemgetter(object):
    __slots__ = ("items",)
    def __init__(self, *items):
        self.items = items
    def __reduce_ex__(self, _):
        return self.__reduce__()
    def __reduce__(self):
        return (self.__class__, self.items)
    def __call__(self, obj):
        if _coconut.len(self.items) == 1:
            return obj[self.items[0]]
        return _coconut.tuple(obj[item] for item in self.items)
_coconut_operator.itemgetter = _coconut_itemgetter
class _coconut_methodcaller(object):
    __slots__ = ("name", "args", "kwargs")
    def __init__(self, name, *args, **kwargs):
        self.name = name
        self.args = args
        self.kwargs = kwargs
    def __reduce_ex__(self, _):
        return self.__reduce__()
    def __reduce__(self):
        return (self.__class__, (self.name,) + self.args, {"kwargs": self.kwargs})
    def __setstate__(self, setvars):
        for k, v in setvars.items():
            _coconut.setattr(self, k, v)
    def __call__(self, obj):
        return _coconut.getattr(obj, self.name)(*self.args, **self.kwargs)
_coconut_operator.methodcaller = _coconut_methodcaller
'''

_below_py34_extras = '''def min(*args, **kwargs):
    if _coconut.len(args) == 1 and "default" in kwargs:
        obj = _coconut.tuple(args[0])
        default = kwargs.pop("default")
        if _coconut.len(obj):
            return _coconut_py_min(obj, **kwargs)
        else:
            return default
    else:
        return _coconut_py_min(*args, **kwargs)
def max(*args, **kwargs):
    if _coconut.len(args) == 1 and "default" in kwargs:
        obj = _coconut.tuple(args[0])
        default = kwargs.pop("default")
        if _coconut.len(obj):
            return _coconut_py_max(obj, **kwargs)
        else:
            return default
    else:
        return _coconut_py_max(*args, **kwargs)
'''

# (like the built-in dict's on Python 3.9+, copy and | give a dict, not a subclass, and | only takes dicts)
_finish_dict_def = '''
    def copy(self):
        return _coconut_backport_dict(self)
    def __or__(self, other):
        if not _coconut.isinstance(other, _coconut_py_dict):
            return _coconut.NotImplemented
        out = _coconut_backport_dict(self)
        out.update(other)
        return out
    def __ror__(self, other):
        if not _coconut.isinstance(other, _coconut_py_dict):
            return _coconut.NotImplemented
        out = _coconut_backport_dict(other)
        out.update(self)
        return out
    def __ior__(self, other):
        self.update(other)
        return self
class _coconut_dict_meta(type):
    def __instancecheck__(cls, inst):
        return _coconut.isinstance(inst, _coconut_py_dict)
    def __subclasscheck__(cls, subcls):
        return _coconut.issubclass(subcls, _coconut_py_dict)
dict = _coconut_backport_dict = _coconut_dict_meta(py_str("dict"), _coconut_dict_base.__bases__, _coconut_dict_base.__dict__.copy())
'''

_below_py37_extras = '''from collections import OrderedDict as _coconut_OrderedDict
def _coconut_default_breakpointhook(*args, **kwargs):
    hookname = _coconut.os.getenv("PYTHONBREAKPOINT")
    if hookname != "0":
        if not hookname:
            hookname = "pdb.set_trace"
        modname, dot, funcname = hookname.rpartition(".")
        if not dot:
            modname = "builtins" if _coconut_sys.version_info >= (3,) else "__builtin__"
        if _coconut_sys.version_info >= (2, 7):
            import importlib
            module = importlib.import_module(modname)
        else:
            import imp
            module = imp.load_module(modname, *imp.find_module(modname))
        hook = _coconut.getattr(module, funcname)
        return hook(*args, **kwargs)
if not hasattr(_coconut_sys, "__breakpointhook__"):
    _coconut_sys.__breakpointhook__ = _coconut_default_breakpointhook
def breakpoint(*args, **kwargs):
    return _coconut.getattr(_coconut_sys, "breakpointhook", _coconut_default_breakpointhook)(*args, **kwargs)
class _coconut_dict_base(_coconut_OrderedDict):
    __slots__ = ()
    __doc__ = getattr(_coconut_OrderedDict, "__doc__", "<see help(py_dict)>")
    __eq__ = _coconut_py_dict.__eq__
    def __repr__(self):
        return "{" + ", ".join("{k!r}: {v!r}".format(k=k, v=v) for k, v in self.items()) + "}"''' + _finish_dict_def

_py37_py38_extras = '''class _coconut_dict_base(_coconut_py_dict):
    __slots__ = ()
    __doc__ = getattr(_coconut_py_dict, "__doc__", "<see help(py_dict)>")''' + _finish_dict_def

_py26_extras = '''if _coconut_sys.version_info < (2, 7):
    import copy_reg as _coconut_copy_reg
    def _coconut_new_partial(func, args, keywords):
        return _coconut_functools.partial(func, *(args if args is not None else ()), **(keywords if keywords is not None else {}))
    _coconut_copy_reg.constructor(_coconut_new_partial)
    def _coconut_reduce_partial(self):
        return (_coconut_new_partial, (self.func, self.args, self.keywords))
    _coconut_copy_reg.pickle(_coconut_functools.partial, _coconut_reduce_partial)
'''

# CPython 3.13.0-3.14.7 register operator.methodcaller's tp_clear with the wrong C signature, which is a fatal
#  error on WebAssembly (e.g. in Pyodide) when the garbage collector clears one in a reference cycle, so there
#  (.method(args)) uses this instead (which only replaces the built-in one, not another pure-Python one)
_wasm_methodcaller_extras = '''if _coconut_sys.platform in ("emscripten", "wasi") and (3, 13) <= _coconut_sys.version_info < (3, 14, 8):
    import operator as _coconut_operator
    if _coconut_getattr(_coconut_operator.methodcaller.__call__, "__code__", None) is None:
        class _coconut_methodcaller(object):
            __slots__ = ("_name", "_args", "_kwargs")
            __doc__ = _coconut_operator.methodcaller.__doc__
            def __init__(*args, **kwargs):
                if _coconut.len(args) < 2:
                    raise _coconut.TypeError("methodcaller needs at least one argument, the method name")
                self = args[0]
                if not _coconut.isinstance(args[1], _coconut.str):
                    raise _coconut.TypeError("method name must be a string")
                self._name = args[1]
                self._args = args[2:]
                self._kwargs = kwargs
            def __call__(self, obj):
                return _coconut.getattr(obj, self._name)(*self._args, **self._kwargs)
            def __repr__(self):
                return "operator.methodcaller(" + ", ".join([_coconut.repr(self._name)] + [_coconut.repr(arg) for arg in self._args] + [k + "=" + _coconut.repr(v) for k, v in self._kwargs.items()]) + ")"
            def __reduce__(self):
                if not self._kwargs:
                    return (self.__class__, (self._name,) + self._args)
                return (_coconut_functools.partial(self.__class__, self._name, **self._kwargs), self._args)
        _coconut_methodcaller.__module__ = "operator"
        _coconut_methodcaller.__name__ = _coconut_methodcaller.__qualname__ = "methodcaller"
        _coconut_operator.methodcaller = _coconut_methodcaller
'''

# exception classes added since Python 2, as aliases of their base classes on Pythons that don't have them,
#  in order of the Python version that added them (the base classes of the OSError subclasses are
#  EnvironmentError because before Python 3.3, OSError and IOError were separate subclasses of it)
_new_exceptions = (
    ((3, 2), '''ResourceWarning = Warning
'''),
    ((3, 3), '''BlockingIOError = ChildProcessError = ConnectionError = FileExistsError = FileNotFoundError = InterruptedError = IsADirectoryError = NotADirectoryError = PermissionError = ProcessLookupError = TimeoutError = EnvironmentError
BrokenPipeError = ConnectionAbortedError = ConnectionRefusedError = ConnectionResetError = ConnectionError
'''),
    ((3, 5), '''RecursionError = RuntimeError
class StopAsyncIteration(Exception):
    pass
'''),
    ((3, 6), '''ModuleNotFoundError = ImportError
'''),
    ((3, 10), '''EncodingWarning = Warning
'''),
    ((3, 13), '''PythonFinalizationError = RuntimeError
'''),
)


def _new_exceptions_header(version_info):
    """Define the exception classes that a Python of at least version_info might be missing."""
    header = ""
    for added, definitions in _new_exceptions:
        if version_info < (3,):
            header += definitions
        elif version_info < added:
            header += "if _coconut_sys.version_info < " + repr(added) + ":\n" + _indent(definitions)
    return header


# whenever new versions are added here, header.py must be updated to use them
ROOT_HEADER_VERSIONS = (
    "universal",
    "2",
    "27",
    "3",
    "37",
    "39",
    "311",
)


def _get_root_header(version="universal"):
    assert version in ROOT_HEADER_VERSIONS, version

    if version == "universal":
        return r'''if _coconut_sys.version_info < (3,):
''' + _indent(_get_root_header("2")) + '''else:
''' + _indent(_get_root_header("3"))

    version_info = _get_target_info(version)
    header = _base_header

    if version.startswith("3"):
        header += _base_py3_header
    else:
        assert version.startswith("2"), version
        # if a new assignment is added below, a new builtins import should be added alongside it
        header += _base_py2_header

    if version_info >= (3, 7):
        header += r'''py_breakpoint = breakpoint
'''
    elif version == "3":
        header += r'''if _coconut_sys.version_info >= (3, 7):
    py_breakpoint = breakpoint
'''
    elif version == "2":
        header += _py26_extras

    if version.startswith("2"):
        header += _below_py34_extras
    elif version_info < (3, 4):
        header += r'''if _coconut_sys.version_info < (3, 4):
''' + _indent(_below_py34_extras)

    if version == "3":
        header += r'''if _coconut_sys.version_info < (3, 7):
''' + _indent(_below_py37_extras) + r'''elif _coconut_sys.version_info < (3, 9):
''' + _indent(_py37_py38_extras)
    elif (3, 7) <= version_info < (3, 9):
        header += r'''if _coconut_sys.version_info < (3, 9):
''' + _indent(_py37_py38_extras)
    elif version.startswith("2"):
        header += _below_py37_extras + '''dict.keys = _coconut_OrderedDict.viewkeys
dict.values = _coconut_OrderedDict.viewvalues
dict.items = _coconut_OrderedDict.viewitems
'''
    else:
        assert version_info >= (3, 9), version

    if (3,) <= version_info < (3, 15):
        header += _wasm_methodcaller_extras

    header += _new_exceptions_header(version_info)

    return header


# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

if DEVELOP:
    VERSION += "-" + ("a" if ALPHA else "post") + "_dev" + str(int(DEVELOP))
VERSION_STR = VERSION + (" [" + VERSION_NAME + "]" if VERSION_NAME else "")

PY2 = _coconut_sys.version_info < (3,)

# -----------------------------------------------------------------------------------------------------------------------
# SETUP:
# -----------------------------------------------------------------------------------------------------------------------

if PY2:
    import __builtin__ as _coconut  # NOQA
else:
    import builtins as _coconut  # NOQA

import pickle as _pickle
_coconut.pickle = _pickle

import os as _os
_coconut.os = _os

import types as _types
_coconut.types = _types

import inspect as _inspect
_coconut.inspect = _inspect

# only the parts of the root header for the running Python are needed here
#  (on Python 2 and 3.0-3.6, those are just the corresponding halves of the universal header)
exec(_get_root_header(
    "311" if _coconut_sys.version_info >= (3, 11)
    else "39" if _coconut_sys.version_info >= (3, 9)
    else "37" if _coconut_sys.version_info >= (3, 7)
    else "3" if not PY2
    else "2"
))

# (compiled code instead gets these from its header, which only imports them once they're used; see exc_group_proc in the compiler)
if (3,) <= _coconut_sys.version_info < (3, 11):
    try:
        from exceptiongroup import ExceptionGroup, BaseExceptionGroup
    except ImportError:
        class you_need_to_install_exceptiongroup(object):
            __slots__ = ()
        ExceptionGroup = BaseExceptionGroup = you_need_to_install_exceptiongroup()
