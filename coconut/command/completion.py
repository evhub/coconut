#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Claude
License: Apache 2.0
Description: Completes names and attributes in the Coconut interpreter.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import pkgutil
import re
import sys
import types
from collections import namedtuple
if PY2:
    import __builtin__ as builtins
else:
    import builtins
    from importlib.machinery import PathFinder

# (coconut.command.util only imports this module once the prompt needs it, since prompt_toolkit is slow to import)
from prompt_toolkit.completion import Completer, Completion
try:
    from prompt_toolkit.completion import FuzzyCompleter
except ImportError:  # (before prompt_toolkit 2.0.10)
    FuzzyCompleter = None

from coconut.util import lazy_regex
from coconut.constants import (
    all_keywords,
    code_exts,
    tabideal,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# an attribute being completed, after what it's an attribute of, when that's a name or an attribute of one, as in
#  'x.y.attr' or 'x?.attr' (but not in 'f(x).y.attr', where that's not all of it)
attr_of_name_re = lazy_regex(r"(?:(?<![\w.)\]}'\"`])|(?<=\.\.))([^\W\d]\w*(?:\??\.[^\W\d]\w*)*)\??\.\w*\Z", re.U)
# an attribute being completed, whatever it's an attribute of (but not a name after an operator like '..')
any_attr_re = lazy_regex(r"(?<!\.)\.\w*\Z", re.U)
# the module being completed in an import statement, up to the last part of its name
module_import_re = lazy_regex(r"^\s*(?:lazy\s+)?(?:from\s+|import\s+(?:[^()]*,\s*)?)((?:\w+\.)*)\w*\Z", re.U)
# the name being completed after 'from ... import', and what it's being imported from
from_import_re = lazy_regex(r"^\s*(?:lazy\s+)?from\s+(\w+(?:\.\w+)*)\s+import\b(?:[^#]*[\s,(])\w*\Z", re.U)
# the name being completed
partial_name_re = lazy_regex(r"\w*\Z", re.U)
# any name
name_re = lazy_regex(r"[^\W\d]\w*", re.U)
# anything that can't be in a name (names that aren't ASCII are left to Python)
non_name_re = lazy_regex(r"^\d|[\x00-/:-@\[-^`{-\x7f]")

# the types of the attributes of classes that get what's stored on an object, or make a method, without running any of
#  the user's code, unlike a property
safe_descriptor_types = (
    types.FunctionType,
    classmethod,
    staticmethod,
    types.BuiltinFunctionType,
    # attributes in __slots__, and those of built-in types and their methods, like complex.real and str.join
    types.MemberDescriptorType,
    types.GetSetDescriptorType,
    type(py_str.join),
    type(py_object.__str__),
    type(py_dict.__dict__["fromkeys"]),
)
# the fields of namedtuples, and so of data types (before Python 3.8, these are properties)
if not isinstance(namedtuple(py_str("fields"), py_str("field")).field, property):
    safe_descriptor_types += (type(namedtuple(py_str("fields"), py_str("field")).field),)

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def without_lazy_import(obj):
    """Get what obj was imported as if it's a lazy import, or else obj, or raise an AttributeError if it's a lazy import
    that hasn't been loaded yet."""
    lazy_import_type = getattr(types, "LazyImportType", None)
    lazy_state = type(obj).__dict__.get("_coconut_lazy_state")
    if lazy_state is not None and lazy_state[0] is not None:
        return type(obj)._coconut_lazy_load(obj)
    if lazy_state is not None or lazy_import_type is not None and type(obj) is lazy_import_type:
        raise AttributeError("lazy import hasn't been loaded yet")
    return obj


def get_static_attr(obj, name):
    """Get obj.name if that doesn't run any of the user's code, like a property or __getattr__, or else raise an
    AttributeError."""
    cls = type(obj)
    is_class = issubclass(cls, type)
    getattribute = type.__getattribute__ if is_class else py_object.__getattribute__
    for base in obj.__mro__ if is_class else cls.__mro__:
        if name in base.__dict__:
            class_attr = base.__dict__[name]
            if not hasattr(type(class_attr), "__get__") or isinstance(class_attr, safe_descriptor_types):
                return getattribute(obj, name)
            break
    else:
        if not is_class:
            return getattribute(obj, "__dict__")[name]
    raise AttributeError(name)


def static_dir(obj):
    """What dir(obj) gives for an object that isn't a class or module and that has no __dir__, without looking up any of its
    attributes in a way that could run any of the user's code."""
    names = set()
    try:
        names.update(get_static_attr(obj, "__dict__"))
    except AttributeError:  # (no __dict__)
        pass
    for base in type(obj).__mro__:
        names.update(base.__dict__)
    return sorted(names)


def safe_dir(obj):
    """Get dir(obj) without running any of the user's code other than __dir__."""
    # (on Python 2, dir also looks up __members__ and __methods__ on the object, which runs its __getattr__)
    if (
        PY2
        and not isinstance(obj, (type, types.ModuleType, types.ClassType, types.InstanceType))
        and not hasattr(type(obj), "__dir__")
    ):
        return static_dir(obj)
    return dir(obj)


def attr_names(obj_code, namespace):
    """The names of the attributes of obj_code, a name or attributes of one, as in 'x.y', in the given namespace, or none
    if finding them would run any of the user's code (other than what Python's own dir runs)."""
    name_and_attrs = [part.rstrip("?") for part in obj_code.split(".")]
    try:
        try:
            obj = namespace[name_and_attrs[0]]
        except KeyError:
            obj = getattr(builtins, name_and_attrs[0])
        obj = without_lazy_import(obj)
        for attr in name_and_attrs[1:]:
            obj = without_lazy_import(get_static_attr(obj, attr))
        return safe_dir(obj)
    # (including any error from the object's own __dir__)
    except Exception:
        return []


def package_path(package):
    """The directories that the modules in the given package are in (or None for top-level modules, if package is empty), without
    importing it, or an empty list if it isn't a package that can be found."""
    path = None
    parts = package.split(".") if package else []
    for i in range(len(parts)):
        module = sys.modules.get(".".join(parts[:i + 1]))
        if module is not None:
            path = getattr(module, "__path__", None)
        elif PY2:
            path = None
        else:
            spec = PathFinder.find_spec(".".join(parts[:i + 1]), path)
            path = None if spec is None else spec.submodule_search_locations
        path = list(path or ())
        if not path:
            break
    return path


def module_names(package):
    """The names of the modules in the given package, or of the top-level modules, if package is empty."""
    try:
        path = package_path(package)
        names = set(sys.builtin_module_names) if path is None else set()
        names.update(module[1] for module in pkgutil.iter_modules(path))
        # (which can be modules that aren't in any file there, like os.path)
        prefix = package + "." if package else ""
        names.update(name[len(prefix):].split(".")[0] for name in list(sys.modules) if name.startswith(prefix))
        # (the interpreter can import Coconut files without them having been compiled first)
        for directory in sys.path if path is None else path:
            if os.path.isdir(directory or os.curdir):
                names.update(os.path.splitext(name)[0] for name in os.listdir(directory or os.curdir) if name.endswith(code_exts))
        return names
    except Exception:
        return set()


def completions_for(code, namespace, other_names=()):
    """The names that could complete the end of code, a line of input up to the cursor, in the given namespace or from other_names."""
    module_match = module_import_re.search(code)
    from_match = from_import_re.search(code)
    attr_match = attr_of_name_re.search(code)
    if module_match:
        names = module_names(module_match.group(1)[:-1])
    elif from_match:
        module_name = from_match.group(1)
        names = module_names(module_name)
        if module_name in sys.modules:
            names.update(safe_dir(sys.modules[module_name]))
    elif attr_match:
        names = attr_names(attr_match.group(1), namespace)
    # (the attributes of anything else aren't known without running it)
    elif any_attr_re.search(code):
        names = []
    else:
        names = set(namespace)
        names.update(dir(builtins))
        names.update(all_keywords)
        names.update(other_names)

    # private names, and Coconut's own, only complete input that starts like them
    partial_name = partial_name_re.search(code).group(0)
    hidden_prefix = None if partial_name.startswith("_c") else "_coconut" if partial_name.startswith("_") else "_"
    return sorted(
        str(name) for name in names
        if isinstance(name, (str, py_str))
        and not non_name_re.search(name)
        and (hidden_prefix is None or not name.startswith(hidden_prefix))
    )


# -----------------------------------------------------------------------------------------------------------------------
# COMPLETER:
# -----------------------------------------------------------------------------------------------------------------------


class NamesCompleter(Completer):
    """Completes the given names, whatever the input, for FuzzyCompleter to choose between."""

    def __init__(self, names):
        self.names = names

    def get_completions(self, document, complete_event):
        """Get prompt_toolkit's completions for the given document."""
        return [Completion(name) for name in self.names]


class CoconutCompleter(Completer):
    """Completes the names in namespace, a mapping (which can change), and their attributes, along with built-ins, keywords,
    the other names in the same input, and, in import statements, modules. At the start of a line, completes indentation instead
    if it isn't the first line of the input or in_block."""

    def __init__(self, namespace, in_block=False):
        self.namespace = namespace
        self.in_block = in_block

    def get_completions(self, document, complete_event):
        """Get prompt_toolkit's completions for the given document."""
        line = document.current_line_before_cursor
        if (self.in_block or document.cursor_position_row > 0) and not line.strip():
            return [Completion(" " * (tabideal - len(line) % tabideal))]
        other_names = name_re.findall(partial_name_re.sub("", document.text_before_cursor) + "\n" + document.text_after_cursor)
        names = completions_for(line, self.namespace, other_names)
        if FuzzyCompleter is None:
            partial_name = partial_name_re.search(line).group(0)
            return [Completion(name, start_position=-len(partial_name)) for name in names if name.startswith(partial_name)]
        # (which matches the pattern to what's before the cursor in reverse)
        return FuzzyCompleter(NamesCompleter(names), pattern=r"^(?u)\w*" if PY2 else r"^\w*").get_completions(document, complete_event)
