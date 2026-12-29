#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Finding where the names in Coconut code are defined and used, across the files of a workspace.

This works on Coconut source (see scopes.py), so it always leads to Coconut source, doesn't need anything
to have been compiled, and works while a file has errors in it. It follows imports between the workspace's
Coconut and Python files, and works out enough types to find attributes. What isn't in any of those files
(such as the standard library) is given as an External, which intel.py asks jedi about.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import copy
import functools
import gc
import importlib.machinery
import os
import re
import sys
import threading
import time
from collections import OrderedDict, namedtuple

from coconut.constants import CPYTHON
from coconut.lsp.scopes import (
    ATTR,
    BIND,
    CLASS_KINDS,
    CUSTOM_OP,
    DEF,
    FIELD,
    GROUP,
    IMPORT,
    IMPORTED,
    KEYWORD_ARG,
    MODULE,
    NAME,
    NUMBER,
    OP,
    PARAM,
    REF,
    STRING,
    TYPE,
    TYPE_PARAM,
    VARIABLE,
    FileScopes,
    Reader,
    Token,
    enclosing_class,
    find_name,
    find_op,
    is_update_section,
    offset_tokens,
    reaching,
    split_at,
)
from coconut.lsp.symbols import COCONUT_EXTENSIONS, SKIP_DIRS
from coconut.lsp.uris import source_encoding

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

SOURCE_EXTENSIONS = COCONUT_EXTENSIONS + (".py",)

MAX_FILES = 10000  # in a workspace
MAX_CACHED_FILES = 1200  # whose FileScopes are kept
MAX_CACHED_SIZE = 12 * 1000 * 1000  # characters in those files, each of which takes about 40 bytes
MAX_TEXT_CACHED = 100 * 1000 * 1000  # characters
MAX_DEPTH = 24  # of following names to other names
MAX_GUESSES = 3  # how many classes with an attribute of the right name there can be when what it's an attribute of isn't known
MAX_IMPORTED_FILES = 80  # to look for an attribute in
MAX_ITEMS = 50  # of a tuple or list, whose values are worked out

# (seconds)
INFER_TIME = 1.5
GUESS_TIME = 0.6
LIST_FILES_EVERY = 30

# types that are given as their (first) argument
_TRANSPARENT_TYPES = frozenset(("Optional", "Annotated", "Final", "ClassVar", "Required", "NotRequired", "ReadOnly"))
_ITERATED_TYPES = frozenset((
    "list", "tuple", "set", "frozenset", "deque", "dict", "defaultdict", "OrderedDict", "Counter",
    "List", "Tuple", "Set", "FrozenSet", "Deque", "Dict", "DefaultDict", "AbstractSet", "MutableSet",
    "Sequence", "MutableSequence", "Iterable", "Iterator", "Collection", "Container", "Reversible", "Mapping", "MutableMapping",
    "Generator", "AsyncIterable", "AsyncIterator", "AsyncGenerator", "KeysView", "ItemsView", "ValuesView",
))
# those whose items fmap applies a function to one at a time, giving another of the same type
_FMAPPED_TYPES = frozenset((
    "list", "tuple", "set", "frozenset", "List", "Tuple", "Set", "FrozenSet", "AbstractSet", "MutableSet", "Sequence", "MutableSequence",
))
# built-ins that take a function and then an iterable, and ones that just take an iterable and make something with the same items
_FUNCTION_AND_ITERABLE_BUILTINS = frozenset(("map", "fmap", "filter", "takewhile", "dropwhile"))
_ITERABLE_BUILTINS = {"list": "list", "sorted": "list", "tuple": "Sequence", "set": "set"}
_MAPPING_TYPES = frozenset(("dict", "defaultdict", "OrderedDict", "Dict", "DefaultDict", "Mapping", "MutableMapping"))

# methods of built-in types, which are far more likely to be what an attribute with one of these names is than one of the
#  same name in some class elsewhere in the workspace
_COMMON_ATTRIBUTES = frozenset(
    name for tp in (str, bytes, bytearray, list, tuple, dict, set, frozenset, int, float, type(iter([])), BaseException, type(re.compile("")))
    for name in dir(tp)
) | frozenset(("read", "write", "close", "readline", "readlines", "flush", "seek", "tell", "send", "throw", "group", "groups", "start", "end"))

# the types that something with an attribute whose type isn't known is most likely to have
_LIKELY_TYPES = (str, list, dict, set)

# (and the ones that everything can have, which looking for by name wouldn't help with)
_SPECIAL_ATTRIBUTES = frozenset(name for name in _COMMON_ATTRIBUTES if name.startswith("__")) | frozenset((
    "__call__", "__name__", "__qualname__", "__module__", "__dict__", "__class__", "__bases__", "__mro__", "__file__", "__annotations__",
    "__wrapped__", "__enter__", "__exit__", "__aenter__", "__aexit__", "__await__", "__aiter__", "__anext__", "__next__", "__iter__", "__get__",
    "__set__", "__delete__", "__args__", "__origin__", "__slots__", "__defaults__", "__code__", "__path__", "__spec__", "__version__",
    "__cause__", "__context__", "__traceback__", "__matmul__", "__truediv__", "__floordiv__", "__copy__", "__deepcopy__",
))

# the attributes that functions have but most other things don't (other than __name__ and those next to it, which classes also have)
FUNCTION_ATTRIBUTES = (
    "__name__", "__qualname__", "__module__", "__annotations__",
    "__code__", "__defaults__", "__kwdefaults__", "__closure__", "__globals__",
)

# what takes any keyword arguments, but doesn't use them as the parameters of something else
_NAMING_FUNCTIONS = ("_replace", "format", "dict", "frozendict", "OrderedDict", "Counter")


# -----------------------------------------------------------------------------------------------------------------------
# VALUES:
# -----------------------------------------------------------------------------------------------------------------------

# somewhere that a name is defined: a Binding in a file, or the file itself if binding is None
Found = namedtuple("Found", ("path", "binding"))

# something that isn't in any of the workspace's files: what expr evaluates to after running setup, with the name of its type
#  and the type's arguments (as functions that get the values with each type) if they're known
External = namedtuple("External", ("setup", "expr", "type", "args"))

# what a value can be, other than an External:
Module = namedtuple("Module", ("path",))
Class = namedtuple("Class", ("path", "binding", "env"))
Instance = namedtuple("Instance", ("path", "binding", "env"))
Function = namedtuple("Function", ("path", "binding", "env"))
Callable = namedtuple("Callable", ("result",))  # (result is a function that gets the values it returns)

External.__new__.__defaults__ = (None, ())

# any function
_FUNCTION = External("def _m(): pass", "_m", "function")

_KEYWORD_ARG = r"[(,](?:\s|\\|\#[^\n]*\n)*{name}\s*=(?![=>])"

_star_import_regex = re.compile(r"\bimport\s*\(?\s*\*")
_alias_regex = re.compile(r"(?<=\s)as\s+(\w+)", re.U)
_import_pattern = r"(?:from[ \t]+(?P<module>\.*[ \t]*[\w.]*)[ \t]+import[ \t]*(?:\((?P<group>[^)]*)\)|(?P<names>[^\n(]*))|import[ \t]+(?P<modules>[^\n]*))"
# imports at the start of a line
_import_regex = re.compile(r"^" + _import_pattern, re.M | re.U)
_indented_import_regex = re.compile(r"^[ \t]*" + _import_pattern, re.M | re.U)
_imported_regex = re.compile(r"([\w.]+)(?:\s+as\s+(\w+))?\s*\Z", re.U)
# (including names like \fmap, and custom operators, as in operator <>)
_any_imported_regex = re.compile(r":?(?:operator\s+)?\\?([\w.]+|[^\w\s\\()]+)(?:\s+as\s+\\?(\w+))?\s*\Z", re.U)
_comment_regex = re.compile(r"#[^\n]*")
_word_regex = re.compile(r"\w+", re.U)
_from_package_regex = re.compile(r"\b(?:from|import)\s+\.+\s*(?:import|as)\b")
# imports anywhere that a statement can start (or that a line of a string or of a statement on several lines can)
_any_import_regex = re.compile(r"(?:^|[:;])[ \t]*(?:from\b[^\n]*?\bimport\b|import\b)", re.M)
# everything that the header of a class can be in, and what a name could be another name for
_class_header_regex = re.compile(
    r"\b(?:class|data|union)[ \t]+\\?\w+[ \t]*(?:[(\[:\\]|from\b).*?(?::[ \t]*(?:#[^\n]*)?$|\Z)|^[ \t]*\w+[ \t]*=[ \t]*[\w.]+[ \t]*(?:[\[#]|$)",
    re.M | re.S | re.U,
)
# (another name for a class, and what it's another name for)
_class_alias_regex = re.compile(r"^[ \t]*(\w+)[ \t]*=[ \t]*(?:\w+\.)*(\w+)[ \t]*(?:[\[#]|$)", re.M | re.U)


def read_text(path):
    """The text of a file, or None if it can't be read."""
    try:
        with open(path, "r", encoding=source_encoding(path)) as f:
            return f.read()
    except (OSError, IOError, UnicodeDecodeError):
        return None


def imports_in(text):
    """What's imported at the start of a line in some code, as (module, name, alias)s."""
    found = []
    for m in _import_regex.finditer(_comment_regex.sub("", text)):
        names = m.group("group") or m.group("names") or m.group("modules") or ""
        for part in names.split(";")[0].split(","):
            imported = _imported_regex.match(part.strip())
            if imported is not None:
                name, alias = imported.groups()
                found.append((name, None, alias) if m.group("module") is None else (m.group("module").replace(" ", ""), name, alias))
    return found


def possible_imports(text):
    """Everything that's imported in some code, as (module, name (or *), alias)s, along with what looks like it (such as in docstrings),
    or None if finding that takes more than a quick look."""
    text = _comment_regex.sub("", text)
    matches = list(_indented_import_regex.finditer(text))
    if len(matches) != len(_any_import_regex.findall(text)):
        return None
    found = []
    for m in matches:
        module = m.group("module")
        for part in (m.group("group") or m.group("names") or m.group("modules") or "").split(","):
            if not part.strip():
                continue
            imported = _any_imported_regex.match(part.strip())
            if imported is None:
                return None
            name, alias = imported.groups()
            found.append((name, None, alias) if module is None else (module.replace(" ", "").replace("\t", ""), name, alias))
    return found


# -----------------------------------------------------------------------------------------------------------------------
# FILES:
# -----------------------------------------------------------------------------------------------------------------------


def without_gc(func):
    """Have a function that reads a lot of files, which makes millions of objects that are kept, not have to look for ones that aren't
    needed anymore while it does that."""

    @functools.wraps(func)
    def wrapped(*args, **kwargs):
        # (without reference counting, everything that isn't needed anymore would have to wait)
        was_enabled = CPYTHON and gc.isenabled()
        if was_enabled:
            gc.disable()
        try:
            return func(*args, **kwargs)
        finally:
            if was_enabled:
                gc.enable()

    return wrapped


class Cancelled(Exception):
    """Raised when looking through a workspace takes too long, or isn't needed anymore."""


class Files(object):
    """The source files of a workspace, with what's in them cached until they change."""

    def __init__(self, coconut_source_for, infer_time=None):
        self.coconut_source_for = coconut_source_for
        self.infer_time = infer_time  # seconds to use rather than INFER_TIME, for what no one is waiting for in an editor
        self.open_texts = {}  # key -> the text of each open document
        self.open_paths = []  # (which might not have been saved yet)
        self.texts = OrderedDict()  # path -> (stamp, text)
        self.texts_size = 0
        self.scopes = OrderedDict()  # path -> (stamp or text, FileScopes, the size of the text, when it was last used), starting with the ones last used the longest ago
        self.scopes_size = 0
        self.garbage_size = 0  # of the texts of the ones that have been forgotten but might still take memory
        self.listed = None  # (when, the roots that they're in, the workspace's files)
        self.has_all = True  # whether that's all of them, rather than only MAX_FILES
        self.compiled = {}  # path -> (stamp, whether it's Python that was compiled by Coconut)
        self.aliases = {}  # path -> (text, the pairs of names in it that have an as between them)
        self.imports = {}  # path -> (text, what it imports)
        self.last_read = None  # the Reader of the last open document that was read
        self.lock = threading.RLock()

    @staticmethod
    def key(path):
        return os.path.normcase(os.path.abspath(path))

    def set_open_texts(self, texts):
        """Use the given texts (by path) for open documents, rather than what's saved."""
        self.open_texts = dict((self.key(path), text) for path, text in texts.items())
        self.open_paths = list(texts)

    @staticmethod
    def stamp(path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        return st.st_mtime, st.st_size

    def text(self, path):
        """The text of a file (or None)."""
        with self.lock:
            return self.cached_text(path)

    def cached_text(self, path):
        opened = self.open_texts.get(self.key(path))
        if opened is not None:
            return opened
        stamp = self.stamp(path)
        cached = self.texts.get(path)
        if cached is not None:
            if cached[0] == stamp:
                return cached[1]
            self.forget_text(path)
        text = read_text(path) if stamp is not None else None
        self.texts[path] = (stamp, text)
        self.texts_size += len(text or "")
        while self.texts_size > MAX_TEXT_CACHED and len(self.texts) > 1:
            self.forget_text(next(iter(self.texts)))
        return text

    def forget_text(self, path):
        _, text = self.texts.pop(path)
        self.texts_size -= len(text or "")
        for cache in (self.aliases, self.imports):
            cache.pop(path, None)

    def forget(self, max_age):
        """Forget what hasn't been used for max_age seconds and takes a lot of memory, and get whether there was anything."""
        with self.lock:
            oldest = time.time() - max_age
            size = len(self.scopes)
            while self.scopes and next(iter(self.scopes.values()))[3] < oldest:
                self.forget_oldest_scopes()
            if self.listed is not None and self.listed[0] < oldest:
                self.listed = None
            return len(self.scopes) < size

    def forget_oldest_scopes(self):
        _, (_, _, size, _) = self.scopes.popitem(last=False)
        self.scopes_size -= size
        self.garbage_size += size
        if self.garbage_size > MAX_CACHED_SIZE // 2:
            # (without_gc might have turned off what would do this)
            self.garbage_size = 0
            gc.collect()

    def get(self, path):
        """The FileScopes of a file (or None)."""
        with self.lock:
            return self.cached_scopes(path)

    def cached_scopes(self, path):
        opened = self.open_texts.get(self.key(path))
        stamp = opened if opened is not None else self.stamp(path)
        cached = self.scopes.pop(path, None)
        if cached is not None:
            self.scopes_size -= cached[2]
        if cached is None or cached[0] != stamp:
            text = self.text(path)
            if text is None:
                return None
            cached = (stamp, FileScopes(text, self.reader(text) if opened is not None else None), len(text))
        self.scopes[path] = cached[:3] + (time.time(),)
        self.scopes_size += cached[2]
        while len(self.scopes) > 1 and (len(self.scopes) > MAX_CACHED_FILES or self.scopes_size > MAX_CACHED_SIZE):
            self.forget_oldest_scopes()
        return cached[1]

    def reader(self, text):
        """A Reader of the text of an open document."""
        with self.lock:
            if self.last_read is None or self.last_read.text != text:
                self.last_read = Reader(text, self.last_read)
            return self.last_read

    def statements(self, path):
        """The Statements in an open document."""
        with self.lock:
            return self.reader(self.text(path) or "").statements()

    def with_text(self, path, text):
        """The same files, but with the file at path having the given text."""
        files = copy.copy(self)
        files.open_texts = dict(self.open_texts)
        files.open_texts[self.key(path)] = text
        files.scopes = OrderedDict(self.scopes)
        return files

    def aliases_in(self, path):
        """The pairs of names in a file that have an as between them."""
        text = self.text(path)
        cached = self.aliases.get(path)
        if cached is None or cached[0] is not text:
            pairs = set()
            for m in _alias_regex.finditer(text or ""):
                before = _word_regex.findall(text, max(0, m.start() - 100), m.start())
                if before and before[-1] != m.group(1):
                    pairs.add((before[-1], m.group(1)))
            cached = self.aliases[path] = (text, sorted(pairs))
        return cached[1]

    def imports_in(self, path):
        """What a file imports at the start of a line, as (module, name, alias)s."""
        text = self.text(path)
        cached = self.imports.get(path)
        if cached is None or cached[0] is not text:
            cached = self.imports[path] = (text, imports_in(text or ""))
        return cached[1]

    def is_compiled(self, path):
        """Whether a Python file was compiled by Coconut."""
        stamp = self.stamp(path)
        cached = self.compiled.get(path)
        if cached is None or cached[0] != stamp:
            try:
                with open(path, "r", encoding=source_encoding(path)) as f:
                    head = f.read(1000)
            except (OSError, IOError, UnicodeDecodeError):
                head = ""
            cached = self.compiled[path] = (stamp, "__coconut_hash__ = " in head or "# Compiled with Coconut version " in head)
        return cached[1]

    def workspace_files(self, roots, check):
        """All of the Coconut files in the given directories, and the Python files that weren't compiled from Coconut. check is
        called while looking for them, and can raise an exception to stop."""
        roots = tuple(roots)
        now = time.time()
        if self.listed is None or self.listed[1] != roots or now - self.listed[0] > LIST_FILES_EVERY:
            found = OrderedDict()
            self.has_all = True
            for root in roots:
                count = 0
                for path in iter_source_files(root, check):
                    count += 1
                    if count >= MAX_FILES:
                        self.has_all = False
                        break
                    if path not in found and (not path.endswith(".py") or not self.is_compiled(path)):
                        found[path] = None
            self.listed = (time.time(), roots, list(found))
        return self.listed[2]


def iter_source_files(root, check=None):
    """Get the Coconut and Python files under root, calling check for each directory."""
    for dirpath, dirnames, filenames in os.walk(root):
        if check is not None:
            check()
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        if "pyvenv.cfg" in filenames:
            dirnames[:] = []
            continue
        for name in sorted(filenames):
            if name.endswith(SOURCE_EXTENSIONS):
                yield os.path.join(dirpath, name)


class Modules(object):
    """Finds the source files of modules."""

    def __init__(self, files, roots, package_dirs=()):
        self.files = files
        self.roots = [os.path.abspath(root) for root in roots if root]
        self.package_dirs = list(package_dirs)  # where installed packages are
        self.found = {}
        self.sources = {}

    def root_of(self, path):
        """The workspace folder that path is in (or None)."""
        best = None
        for root in self.roots:
            if path.startswith(root.rstrip(os.sep) + os.sep) and (best is None or len(root) > len(best)):
                best = root
        return best

    def ancestors(self, path):
        """The directories that path is in, up to its workspace folder (or, if it isn't in one, the directory of its package)."""
        directory = os.path.dirname(os.path.abspath(path))
        root = self.root_of(os.path.abspath(path))
        found = [directory]
        while directory != root:
            parent = os.path.dirname(directory)
            if parent == directory or root is None and not self.is_package(directory):
                break
            directory = parent
            found.append(directory)
        return found

    def in_workspace(self, path):
        """Whether a file is one of the workspace's own, rather than e.g. in a virtual environment in one of its folders."""
        root = self.root_of(path)
        if root is None:
            return False
        directories = os.path.relpath(path, root).split(os.sep)[:-1]
        return not any(directory in SKIP_DIRS or directory.startswith(".") for directory in directories)

    def package_files(self, path):
        """The source files in the same package as path (or, if it isn't in one, in the same directory)."""
        package = None
        directory = os.path.dirname(os.path.abspath(path))
        while self.is_package(directory):
            package = directory
            directory = os.path.dirname(directory)
        if package is not None:
            return list(iter_source_files(package))
        return [os.path.join(directory, name) for name in sorted(listdir(directory)) if name.endswith(SOURCE_EXTENSIONS)]

    def name_of(self, path):
        """What a file is called by what imports it, or None if that isn't known."""
        directory, name = os.path.split(path)
        name = os.path.splitext(name)[0]
        if name != "__init__":
            return name
        # (what a package is compiled to can have another name)
        parent, name = os.path.split(directory)
        return name if self.is_package(parent) else None

    @staticmethod
    def is_package(directory):
        return any(os.path.isfile(os.path.join(directory, "__init__" + ext)) for ext in SOURCE_EXTENSIONS)

    def source_at(self, base, parts, only_coconut=False):
        """The source file of the module at parts in the directory base (or None)."""
        target = os.path.join(base, *parts)
        candidates = [os.path.join(target, "__init__")]
        if parts:
            candidates.append(target)
        for candidate in candidates:
            for ext in SOURCE_EXTENSIONS:
                path = candidate + ext
                if os.path.isfile(path):
                    if ext == ".py":
                        source = self.source_of(path)
                        if source is not None:
                            return source
                        if only_coconut:
                            continue
                    return path
        return None

    def source_of(self, path):
        """The Coconut source of a compiled file (or None)."""
        if path not in self.sources:
            source = self.files.coconut_source_for(path)
            self.sources[path] = os.path.abspath(source) if source is not None else None
        return self.sources[path]

    def find(self, module, from_path):
        """Find the source file of a module (such as "a.b" or "..a") that a file imports, or None if it isn't in the workspace."""
        key = (module, os.path.dirname(from_path))
        if key not in self.found:
            self.found[key] = self.find_uncached(module, from_path)
        return self.found[key]

    def find_uncached(self, module, from_path):
        name = module.lstrip(".")
        dots = len(module) - len(name)
        parts = [part for part in name.split(".") if part]
        if dots:
            base = os.path.dirname(os.path.abspath(from_path))
            for _ in range(dots - 1):
                base = os.path.dirname(base)
            return self.source_at(base, parts)
        if not parts:
            return None
        ancestors = self.ancestors(from_path)
        bases = list(ancestors)
        for root in self.roots:
            for base in (root, os.path.join(root, "src")):
                if base not in bases:
                    bases.append(base)
        for base in bases:
            found = self.source_at(base, parts)
            # (a script called e.g. random.coco isn't what import random is in the files of a package around it)
            if found is not None and (base != ancestors[0] or not is_standard_module(parts[0])):
                return found
        for base in self.package_dirs:
            found = self.source_at(base, parts, only_coconut=True)
            if found is not None:
                return found
        # a package can be compiled from a directory with another name, and not have been compiled yet
        if is_standard_module(parts[0]) or any(has_module(base, parts[0]) for base in self.package_dirs):
            return None
        for base in reversed(ancestors):
            # (for an import of only a package, there's nothing but its name to say that it isn't one that isn't installed)
            if len(parts) > 1 or self.is_package(base) and could_be_compiled_to(base, parts[0]):
                found = self.source_at(base, parts[1:], only_coconut=True)
                if found is not None:
                    return found
        for root in self.roots:
            for name in sorted(listdir(root)):
                base = os.path.join(root, name)
                if name not in SKIP_DIRS and not name.startswith(".") and os.path.isdir(base) and self.is_package(base):
                    found = self.source_at(base, parts[1:], only_coconut=True)
                    if found is not None and (len(parts) > 1 or parts[0].replace("_", "-") in name.replace("_", "-")):
                        return found
        return None


def listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def has_module(directory, name):
    """Whether a directory has a module or package called name."""
    path = os.path.join(directory, name)
    return os.path.isdir(path) or any(os.path.isfile(path + ext) for ext in importlib.machinery.all_suffixes())


def is_standard_module(name):
    if name in sys.builtin_module_names:
        return True
    if hasattr(sys, "stdlib_module_names"):  # Python 3.10+
        return name in sys.stdlib_module_names
    stdlib_dir = os.path.dirname(os.__file__)
    # (the last two are where the modules written in C are, on Windows for the second)
    stdlib_dirs = (stdlib_dir, os.path.join(stdlib_dir, "lib-dynload"), os.path.join(sys.base_prefix, "DLLs"))
    return name != "test" and any(has_module(base, name) for base in stdlib_dirs)


def could_be_compiled_to(directory, name):
    """Whether the package in a directory could be compiled to one called name, going by whether they have a word in common, or name
    has one in common with the directory that it's in (such as for the src of a project)."""
    parent, directory = os.path.split(directory)
    words = set(re.findall(r"[^\W_]+", (directory + " " + os.path.basename(parent)).lower()))
    return not words.isdisjoint(name.lower().split("_"))


# -----------------------------------------------------------------------------------------------------------------------
# RESOLVER:
# -----------------------------------------------------------------------------------------------------------------------


class Resolver(object):
    """Finds definitions. Make one for each request, with the same Files."""

    def __init__(self, files, roots=(), package_dirs=(), builtins_path=None, time_limit=None, cancelled=None):
        self.files = files
        self.stop_time = time.time() + time_limit if time_limit is not None else None  # when to give up
        self.cancelled = cancelled  # a function that says whether to give up
        self.builtins_path = builtins_path  # the type stub that has Coconut's built-ins in it
        self.modules = Modules(files, roots, package_dirs)
        self.stop_at = set()  # imports not to follow, as (path, line, column)
        self.find_external = None  # a function that says whether an External can be found
        self.has_parameter = None  # a function that says whether an External has a parameter with a name
        self.externals = {}  # what those have said
        self.aliases = None  # name -> what it's imported as anywhere
        self.every_case = False  # whether to find the parameters of each case of a case def, rather than just the ones in its type
        self.depth = 0
        self.active = set()
        self.memo = {}
        self.more_time()

    # ------------------------------------------------------------------ definitions of names

    def out_of_time(self):
        return time.time() > self.deadline

    def definitions(self, path, use):
        """Find what a Use in the file at path refers to, as a list of Founds and Externals."""
        found = unique(self.definitions_of(path, use))
        if len(found) > 1 and all(isinstance(result, Found) and result.binding is not None and result.binding.is_overload for result in found):
            # (in a stub, which only has the overloads)
            found = found[:1]
        return found

    def definitions_of(self, path, use):
        scopes = self.files.get(path)
        if use.kind in (REF, BIND):
            if use.kind == BIND and use.info.kind != IMPORT:
                return [Found(path, binding) for binding in scopes.definitions(use)]
            return self.named(path, use.name, use.scope, (use.line, use.col), use.suite)
        if use.kind == MODULE:
            return self.module(use.info, path)
        if use.kind == IMPORTED:
            return self.follow(Found(path, use.info))
        if use.kind == ATTR:
            if use.info is None:
                return []
            return self.members(self.infer(use.info, path, use.scope, use.suite), use.name)
        if use.kind == KEYWORD_ARG:
            if use.info is None:
                return []
            values = self.infer(use.info, path, use.scope, use.suite)
            # (without an attribute in the workspace, a parameter of the class is the best guess for one in a pattern)
            attributes = [found for found in self.members(values, use.name) if isinstance(found, Found)] if use.in_pattern else []
            return attributes or self.parameters(values, use.name)
        return []

    def named(self, path, name, scope, position=None, suite=None, builtins=True):
        """Find what a name refers to in a scope (or else among Coconut's built-ins)."""
        scopes = self.files.get(path)
        found = scopes.find(name, scope, position, suite)
        results = []
        for binding in found:
            results += self.follow(Found(path, binding))
        if len(results) > 1:
            # (such as in except ImportError: x = None)
            important = [result for result in results if not is_none_variable(result)]
            results = important or results
        if not results:
            results = self.starred(path, scope, name)
        if not results and builtins and self.builtins_path is not None:
            results = [
                found for found in self.exported(self.builtins_path, name)
                if isinstance(found, Found) and found.path == self.builtins_path
                # (what the stub has in an if is only for Python versions that don't have it themselves, such as str for Python 2)
                and not (name in _python_builtins and found.binding is not None and found.binding.suite is not found.binding.scope.suite)
            ]
        return results

    def starred(self, path, scope, name):
        """Find a name that's imported with a *."""
        while scope is not None:
            for module in reversed(scope.stars):
                source = self.modules.find(module, path)
                if source is not None:
                    found = self.exported(source, name)
                    if found:
                        return found
            scope = scope.parent
        return []

    def star_externals(self, path, scope, name):
        """What a name could be from modules outside of the workspace that everything is imported from."""
        results = []
        while scope is not None:
            for module in reversed(scope.stars):
                if self.modules.find(module, path) is None:
                    results.append(external_import(module, name))
            scope = scope.parent
        return results

    def exported(self, path, name):
        """Find a name in the module at path."""
        key = ("exported", path, name)
        if key in self.active:
            return []
        self.active.add(key)
        try:
            scopes = self.files.get(path)
            if scopes is None:
                return []
            return self.named(path, name, scopes.module, builtins=False)
        finally:
            self.active.discard(key)

    def module(self, module, from_path):
        """Find a module that's imported."""
        source = self.modules.find(module, from_path)
        if source is not None:
            return [Found(source, None)]
        if module.startswith("."):
            return []
        return [external_module(module)]

    def follow(self, found):
        """If found is an import, find what it imports."""
        path, binding = found
        if binding is None or binding.kind != IMPORT or (path, binding.line, binding.col) in self.stop_at:
            return [found]
        key = ("follow", path, binding.line, binding.col)
        if key in self.active:
            return []
        self.active.add(key)
        try:
            if binding.imported is None:
                return self.module(binding.module, path) or [found]
            source = self.modules.find(binding.module, path)
            if source is not None:
                results = self.exported(source, binding.imported)
                if results:
                    return results
            separator = "" if binding.module.endswith(".") else "."
            submodule = self.modules.find(binding.module + separator + binding.imported, path)
            if submodule is not None:
                return [Found(submodule, None)]
            if source is None and not binding.module.startswith("."):
                return [external_import(binding.module, binding.imported)]
            return [found]
        finally:
            self.active.discard(key)

    # ------------------------------------------------------------------ attributes

    def members(self, values, name):
        """Find an attribute of the given values."""
        results = []
        for value in values:
            results += self.member(value, name)
        return results

    def member(self, value, name):
        """Find an attribute of a value, as Founds and Externals."""
        if isinstance(value, Module):
            results = self.exported(value.path, name)
            if not results:
                submodule = self.modules.source_at(os.path.dirname(value.path), [name]) if is_init(value.path) else None
                if submodule is not None:
                    results = [Found(submodule, None)]
            return results
        if isinstance(value, (Class, Instance)):
            return [found for found, _ in self.class_member(value, name)]
        if isinstance(value, External):
            if name == "path" and value.setup == "import os as _m" and value.expr == "_m":
                return [external_module("os.path")]
            return [External(value.setup, value.expr + "." + name)]
        if isinstance(value, (Function, Callable)) and name in FUNCTION_ATTRIBUTES:
            return [function_attribute(name)]
        return []

    def attributes(self, values):
        """The attributes that values have, as name -> Binding, and the Externals that they also have the attributes of."""
        found, externals = OrderedDict(), []
        for value in values:
            if isinstance(value, (Class, Instance)):
                for base in [value] + self.superclasses(value):
                    if isinstance(base, External):
                        externals.append(External(base.setup, base.expr + "()") if isinstance(value, Instance) else base)
                    else:
                        # (a union's variants usually have the fields that its methods use)
                        variants = [binding for binding in self.files.get(base.path).classes if base is value and base.binding in binding.bases]
                        for binding in [base.binding] + variants:
                            for name, bindings in binding.inner.bindings.items():
                                found.setdefault(name.lstrip("."), bindings[0])
            elif isinstance(value, Module):
                for name, binding in self.module_attributes(value.path).items():
                    found.setdefault(name, binding)
            elif isinstance(value, External):
                externals.append(value)
            elif isinstance(value, (Function, Callable)):
                externals.append(_FUNCTION)
        return found, externals

    def module_attributes(self, path, seen=()):
        """The names that the module at path defines (or, for a package, also imports, since that's how packages have what's in their
        modules), as name -> Binding."""
        found = OrderedDict()
        scopes = self.files.get(path)
        if scopes is None or path in seen:
            return found
        for name, bindings in scopes.module.bindings.items():
            for binding in bindings:
                if (binding.kind != IMPORT or is_init(path)) and re.match(r"\w+$", name, re.U):
                    found.setdefault(name, binding)
        for module in scopes.module.stars if is_init(path) else ():
            source = self.modules.find(module, path)
            if source is not None:
                for name, binding in self.module_attributes(source, seen + (path,)).items():
                    if not name.startswith("_"):
                        found.setdefault(name, binding)
        return found

    def class_member(self, value, name, seen=None):
        """Find an attribute of a class, or an instance of one, as pairs of a Found or External and the types of the type
        parameters of the class that it's in."""
        seen = set() if seen is None else seen
        key = (value.path, value.binding.position())
        if key in seen or self.out_of_time():
            return []
        seen.add(key)
        inner = value.binding.inner
        found = inner.bindings.get(name)
        if found:
            return [(Found(value.path, binding), value.env) for binding in reaching(found)]
        found = inner.bindings.get("." + name)
        if found:
            # (attributes are often assigned to in many places, but __init__ is what's meant to be where they're defined)
            initial = [binding for binding in found if binding.function in ("__init__", "__new__", "__post_init__")]
            return [(Found(value.path, (initial or found)[0]), value.env)]
        externals = []
        for base in self.bases(value):
            if isinstance(base, Class):
                found = self.class_member(base, name, seen)
                if found and not isinstance(found[0][0], External):
                    return found
                externals += found
            elif isinstance(base, External):
                externals.append((External(base.setup, base.expr + "." + name), {}))
        return externals

    def bases(self, value):
        """The base classes of a class, as Classes and Externals."""
        key = ("bases", value.path, value.binding.position())
        if key not in self.memo:
            self.memo[key] = []
            results = []
            for base in value.binding.bases:
                if hasattr(base, "inner"):
                    results.append(Class(value.path, base, value.env))
                else:
                    items, scope = base
                    env = None
                    if items and items[-1].is_group("[") and len(items) > 1:
                        env = [self.thunk(part, value.path, scope, value.env, types=True) for part in split_at(items[-1].items, ",")]
                        items = items[:-1]
                    for base_value in self.infer(items, value.path, scope, value.binding.suite):
                        if isinstance(base_value, Class):
                            if env is not None:
                                base_value = base_value._replace(env=type_param_env(base_value.binding, env))
                            results.append(base_value)
                        elif isinstance(base_value, External):
                            results.append(base_value)
            self.memo[key] = results
        return self.memo[key]

    def parameters(self, values, name):
        """Find a parameter of what's called, by its name."""
        results = []
        for value in values:
            if isinstance(value, Function):
                params = [param for param in value.binding.params or () if param.name == name]
                if not params or self.every_case:
                    params += [param for param in value.binding.case_params if param.name == name]
                results += [Found(value.path, param) for param in params]
            elif isinstance(value, Class):
                results += self.constructor_parameters(value, name)
            elif isinstance(value, Instance):
                results += self.parameters(self.member_values(value, "__call__"), name)
        return results

    def constructor_parameters(self, value, name):
        for method in ("__new__", "__init__"):
            for found, _ in self.class_member(value, method):
                if isinstance(found, Found) and found.binding.kind == DEF:
                    params = [Found(found.path, param) for param in found.binding.params or () if param.name == name]
                    if params:
                        return params
        # (the fields of data types and dataclasses)
        return [found for found, _ in self.class_member(value, name) if isinstance(found, Found) and found.binding.kind in (FIELD, VARIABLE)]

    def guesses(self, path, name):
        """Find the attributes with a name, for when what it's an attribute of isn't known: the ones in the same file, else in
        the files that it imports from, else anywhere in the workspace, as long as there are only a few."""
        if name in _SPECIAL_ATTRIBUTES:
            return []
        found = self.attributes_in([path], name)
        if not found and name not in _COMMON_ATTRIBUTES:
            found = self.attributes_in(self.imported_files(path), name)
            if not found:
                stop_time, self.stop_time = self.stop_time, time.time() + GUESS_TIME
                try:
                    for other in self.files_with(name, path):
                        found += self.attributes_in([other], name)
                        if len(found) > MAX_GUESSES:
                            break
                except Cancelled:
                    return []
                finally:
                    self.stop_time = stop_time
        return found if len(found) <= MAX_GUESSES else []

    def guessed_parameters(self, path, use):
        """Find what a keyword argument is for, when what's called is an attribute of something that isn't known."""
        items = use.info
        if use.kind != KEYWORD_ARG or items is None or len(items) < 3 or items[-1].kind != NAME or not items[-2].is_op("."):
            return []
        name = items[-1].text
        if name == "_replace":
            return [found for found in self.guesses(path, use.name) if found.binding.kind in (FIELD, VARIABLE)]
        found = [self.parameters(self.values(function), use.name) for function in self.guesses(path, name)]
        return unique(param for params in found for param in params)

    def attributes_in(self, paths, name):
        found = []
        for path in paths:
            scopes = self.files.get(path)
            if scopes is not None:
                found += [Found(path, binding) for binding in scopes.members().get(name, ())]
        return found

    def imported_files(self, path):
        """The workspace's files that a file imports from."""
        found = []
        scopes = self.files.get(path)
        for use in scopes.all_uses():
            if use.kind == MODULE and len(found) < MAX_IMPORTED_FILES:
                source = self.modules.find(use.info, path)
                if source is not None and source not in found and source != path:
                    found.append(source)
        return found

    # ------------------------------------------------------------------ uses

    def files_with(self, name, path, pattern=None):
        """Get the workspace's files that have a name in them (or something that matches a regular expression that includes it),
        starting with the one at path."""
        yield path
        if pattern is None:
            pattern = name_regex(name)
        for other in self.files_around(path):
            if other != path:
                text = self.files.text(other)
                if text is not None and name in text and pattern.search(text):
                    yield other

    def files_around(self, path):
        """The source files to look through for something in the file at path."""
        paths = self.files.workspace_files(self.modules.roots, self.check) + self.files.open_paths
        if not self.modules.in_workspace(path):
            paths = self.modules.package_files(path) + paths
        for other in OrderedDict.fromkeys(paths):
            self.check()
            yield other

    def importing_files(self, name, path):
        """Get the files that can use a global variable of the file at path, starting with that file, along with each name that it's
        imported as there. They're the ones that import it, or import another module that imports it."""
        yielded = {(path, name)}
        yield path, name
        unrelated = {}  # name -> [(path, text, whether the name is in it)] for the files that haven't been found to use any of the modules
        importers = {}  # (path, name) -> [(path, whether the name is in it, what it's called there, whether it's a global variable there)]
        words = {}  # path -> the words in it
        queue = [(path, name)]  # the modules that it can be imported from
        sources = set(queue)
        for source, name in queue:
            if name not in unrelated:
                pattern = name_regex(name)
                unrelated[name] = []
                for other in self.files_around(path):
                    text = self.files.text(other)
                    if text is not None:
                        has_name = name in text and pattern.search(text) is not None
                        if has_name or _star_import_regex.search(text):
                            unrelated[name].append((other, text, has_name))
            module_names = self.module_names(source)
            package = os.path.dirname(source) + os.sep if is_init(source) else None
            remaining = []
            for candidate in unrelated[name]:
                other, text, has_name = candidate
                self.check()
                if other == source:
                    remaining.append(candidate)
                    continue
                if module_names is not None and not (package is not None and other.startswith(package) and _from_package_regex.search(text)):
                    if other not in words:
                        if not any(module_name in text for module_name in module_names):
                            remaining.append(candidate)
                            continue
                        words[other] = frozenset(_word_regex.findall(text))
                    if module_names.isdisjoint(words[other]):
                        remaining.append(candidate)
                        continue
                if has_name and (other, name) not in yielded:
                    yielded.add((other, name))
                    yield other, name
                for imported_from, new_name, is_global in self.imports_of(other, name):
                    importers.setdefault((imported_from, name), []).append((other, has_name, new_name, is_global))
            unrelated[name] = remaining
            for other, has_name, new_name, is_global in importers.get((source, name), ()):
                item = (other, new_name)
                if has_name and item not in yielded:
                    yielded.add(item)
                    yield item
                if is_global and item not in sources:
                    sources.add(item)
                    queue.append(item)

    def imports_of(self, path, name):
        """The imports of a name that the file at path can have, as the files that it's imported from, what it's called there, and whether
        it can be a global variable."""
        imports = possible_imports(self.files.text(path) or "")
        if imports is not None:
            # (which doesn't need going through everything else in the file)
            found = [
                (self.modules.find(module, path), name if imported == "*" else alias or name, True)
                for module, imported, alias in sorted(imports, key=lambda imported: imported[1] != "*")
                if imported in ("*", name)
            ]
        else:
            scopes = self.files.get(path)
            found = [(self.modules.find(module, path), name, True) for module in scopes.module.stars]
            found += [
                (self.modules.find(use.info.module, path), use.info.name, use.info.scope is scopes.module)
                for use in scopes.all_uses() if use.kind == IMPORTED and use.name == name
            ]
        return list(OrderedDict.fromkeys(item for item in found if item[0] is not None))

    def module_names(self, path):
        """What a file can be called by the files that use it, or None if it could be anything."""
        name = self.modules.name_of(path)
        if name is None:
            return None
        if self.aliases is None:
            self.aliases = {}
            for other in self.files_around(path):
                for original, alias in self.files.aliases_in(other):
                    self.aliases.setdefault(original, set()).add(alias)
        names = [name]
        for name in names:
            names += sorted(self.aliases.get(name, set()) - set(names))
        return frozenset(names)

    def check(self):
        """Stop if this is taking too long, or isn't needed anymore."""
        if self.cancelled is not None and self.cancelled():
            raise Cancelled("cancelled")
        if self.stop_time is not None and time.time() > self.stop_time:
            raise Cancelled("took too long")

    @staticmethod
    def variable(found):
        """A key for the variable (or attribute) that something is a definition of, since a variable can have several."""
        if isinstance(found, External):
            return external_name(found)
        path, binding = found
        if binding is None:
            return path
        bindings = binding.scope.bindings.get(binding.name, []) + binding.scope.bindings.get("." + binding.name, [])
        first = min(bindings, key=lambda other: other.position()) if binding in bindings else binding
        return (path, binding.name, first.line, first.col)

    @staticmethod
    def is_attribute(found):
        return isinstance(found, Found) and found.binding is not None and found.binding.scope.kind == "class"

    def is_local(self, found):
        """Whether something can only be used in the file that it's in."""
        binding = found.binding
        if binding is None or self.is_attribute(found):
            return False
        if binding.kind == PARAM:
            # (a parameter can be used by name wherever its function is)
            binding = binding.scope.owner
            if binding is None:
                return True
            if binding.scope.kind == "class":
                return False
        scope = binding.scope
        while scope is not None:
            if scope.kind != "module":
                return True
            scope = scope.parent
        return False

    def subclasses(self, value):
        """All of the classes in the workspace that inherit from a Class, directly or not."""
        found = []
        seen = {self.variable(Found(value.path, value.binding))}
        queue = [value]
        while queue:
            current = queue.pop(0)
            key = self.variable(Found(current.path, current.binding))
            names = OrderedDict()  # path -> what the class can be called there
            aliases = [(current.path, current.binding.name)]  # the global variables that can be the class, starting with itself
            for source, source_name in aliases:
                for path, name in self.importing_files(source_name, source):
                    names.setdefault(path, set()).update((source_name, name))
                    # (this doesn't have to be right, since it's only for which files to look in)
                    for match in _class_alias_regex.finditer(self.files.text(path) or ""):
                        if match.group(2) == name and (path, match.group(1)) not in aliases:
                            aliases.append((path, match.group(1)))
            for path in names:
                # (going through everything in every file that uses a class would take a long time)
                if path != current.path and not any(
                    not names[path].isdisjoint(_word_regex.findall(m.group(0))) for m in _class_header_regex.finditer(self.files.text(path) or "")
                ):
                    continue
                self.more_time()
                for binding in self.files.get(path).classes:
                    other = Class(path, binding, {})
                    other_key = self.variable(Found(path, binding))
                    if other_key not in seen and any(
                        isinstance(base, Class) and self.variable(Found(base.path, base.binding)) == key for base in self.bases(other)
                    ):
                        seen.add(other_key)
                        found.append(other)
                        queue.append(other)
        return found

    def superclasses(self, value):
        """All of the classes that a Class inherits from, as Classes and Externals."""
        found = []
        queue = [value]
        while queue:
            for base in self.bases(queue.pop(0)):
                if base not in found:
                    found.append(base)
                    if isinstance(base, Class):
                        queue.append(base)
        return found

    @staticmethod
    def own_attribute(value, name):
        """The definition of an attribute in a Class itself (or None)."""
        bindings = value.binding.inner.bindings
        found = bindings.get(name) or bindings.get("." + name)
        return Found(value.path, found[0]) if found else None

    def related(self, found):
        """The definitions of an attribute in every class that inherits it, overrides it, or that it overrides it from, along with
        the Externals that it could override attributes of."""
        name = found.binding.name
        owner = Class(found.path, found.binding.scope.owner, {})
        superclasses = self.superclasses(owner)
        externals = [base for base in superclasses if isinstance(base, External)]
        tops = [owner] + [base for base in superclasses if isinstance(base, Class) and self.own_attribute(base, name) is not None]
        results = [found]
        if name in _SPECIAL_ATTRIBUTES:
            return results, externals
        for value in tops + [value for top in tops for value in self.subclasses(top)]:
            attribute = self.own_attribute(value, name)
            if attribute is not None and self.variable(attribute) not in [self.variable(result) for result in results]:
                results.append(attribute)
        return results, externals

    def more_time(self):
        """Allow the usual time for the next thing to work out (when there are many)."""
        self.deadline = time.time() + (INFER_TIME if self.files.infer_time is None else self.files.infer_time)

    def import_bindings(self, path, use):
        """The imports in the file at path that bind the name that's used."""
        if use.kind == IMPORTED and use.name == use.info.name:
            bindings = [use.info]
        elif use.kind in (REF, BIND):
            bindings = self.files.get(path).definitions(use)
        else:
            bindings = []
        return [binding for binding in bindings if binding.kind == IMPORT]

    @without_gc
    def references(self, path, use, everywhere=True, rename=False):
        """Find what a Use refers to and all of the uses of it, in the workspace if everywhere or else only in the same file.

        Returns the definitions, the uses, as pairs of a path and a Use, the uses that could be of it but that there's no way
        to tell for, and the uses that are of it and something else as well."""
        self.files.listed = None
        targets, everywhere = self.reference_targets(path, use, everywhere, rename)
        attributes = [target for target in targets if self.is_attribute(target)]
        if everywhere:
            for target in attributes:
                targets += self.related(target)[0]
        keys = set(self.variable(target) for target in targets)
        is_param = any(isinstance(target, Found) and target.binding is not None and target.binding.kind == PARAM for target in targets)
        modules = set(target.path for target in targets if isinstance(target, Found) and target.binding is not None and not attributes and not is_param)
        found, unsure, mixed = [], [], []
        other_attributes = False
        if everywhere:
            files = self.files_for(targets, use.name, path)
        else:
            files = [(path, target_name(target, use.name)) for target in targets[:1]]
        for other, name in files:
            scopes = self.files.get(other)
            if scopes is None:
                continue
            if attributes and any(self.variable(Found(other, binding)) not in keys for binding in scopes.members().get(name, ())):
                other_attributes = True
            for other_use in scopes.all_uses():
                if other_use.name != name:
                    continue
                self.more_time()
                other_results = self.definitions_of(other, other_use)
                if attributes and other_results and all(isinstance(result, External) for result in other_results):
                    # (such as an attribute of what a function whose type isn't known returns)
                    other_results = [result for result in other_results if self.external_exists(result)]
                other_keys = set(self.variable(result) for result in other_results)
                if other_keys & keys:
                    found.append((other, other_use))
                    if other_keys - keys:
                        mixed.append((other, other_use))
                elif not other_keys and (
                    other_use.kind == ATTR and (attributes or rename and self.uses_module_as_value(other, modules))
                    or other_use.kind == KEYWORD_ARG and (is_param or any(target.binding.kind in (FIELD, VARIABLE) for target in attributes))
                    and not self.is_other_parameter(other, other_use, is_param)
                ):
                    unsure.append((other, other_use))
        if rename:
            # (in f(x=), x is the name of both the argument and a variable)
            places = set((other, other_use.line, other_use.col) for other, other_use in found)
            certain = set((other, other_use.line, other_use.col, other_use.kind) for other, other_use in found)
            mixed += [
                (other, other_use) for other in OrderedDict.fromkeys(other for other, _ in found) for other_use in self.files.get(other).all_uses()
                if (other, other_use.line, other_use.col) in places and (other, other_use.line, other_use.col, other_use.kind) not in certain
            ]
        elif attributes and not other_attributes and use.name not in _COMMON_ATTRIBUTES:
            # (nothing else has an attribute with this name, so go to definition goes here from these too)
            found += [(other, other_use) for other, other_use in unsure if other_use.kind == ATTR]
        return targets, found, unsure, mixed

    def uses_module_as_value(self, path, modules):
        """Whether the file at path does anything with one of some modules other than get attributes of it, since something that isn't
        known could then be that module, as in [module.f() for module in (module1, module2)]."""
        scopes = self.files.get(path)
        bases = set((use.info[0].line, use.info[0].col) for use in scopes.all_uses() if use.kind == ATTR and use.info and len(use.info) == 1)
        for use in scopes.all_uses():
            if use.kind == REF and (use.line, use.col) not in bases and any(binding.kind == IMPORT for binding in scopes.definitions(use)):
                self.more_time()
                if any(isinstance(found, Found) and found.binding is None and found.path in modules for found in self.definitions_of(path, use)):
                    return True
        return False

    def reference_targets(self, path, use, everywhere=True, rename=False):
        """Find what a Use refers to that uses of can be looked for, and whether they can be in other files (if everywhere)."""
        self.every_case = True
        targets = self.definitions(path, use)
        imports = self.import_bindings(path, use)
        if rename:
            only_here = bool(imports) and all(binding.name != (binding.imported or binding.module.split(".")[-1]) for binding in imports)
        else:
            only_here = bool(imports) and all(isinstance(target, External) or target.binding is None for target in targets)
        if only_here:
            # what's imported is called something else here (or isn't in the workspace), so look for uses of the import instead
            self.stop_at = set((path, binding.line, binding.col) for binding in imports)
            targets = [Found(path, binding) for binding in imports]
        if any(isinstance(target, External) or target.path == self.builtins_path for target in targets):
            everywhere = False
        elif all(self.is_local(target) for target in targets):
            everywhere = False
        return targets, everywhere

    def files_for(self, targets, name, path):
        """Get the files that can use what's defined at any of targets, as pairs of a path and what it's called there."""
        yielded = {(path, name)}
        yield path, name
        for target in targets:
            target_binding = target.binding
            if target_binding is None:
                files = self.files_with_module(name, path)
            elif target_binding.kind == PARAM:
                pattern = re.compile(_KEYWORD_ARG.format(name=re.escape(target_binding.name)), re.U)
                files = ((other, target_binding.name) for other in self.files_with(target_binding.name, target.path, pattern))
            elif self.is_attribute(target):
                files = ((other, target_binding.name) for other in self.files_with(target_binding.name, target.path))
            else:
                files = self.importing_files(target_binding.name, target.path)
            for item in files:
                if item not in yielded:
                    yielded.add(item)
                    yield item

    def files_with_module(self, name, path):
        """Get the files that can use a module that's called name in the file at path, along with what it's called there."""
        names = [name]
        for name in names:  # (it can be imported as something else, which can then be imported too)
            for other in self.files_with(name, path):
                yield other, name
                names += OrderedDict.fromkeys(
                    use.info.name for use in self.files.get(other).all_uses()
                    if use.kind == IMPORTED and use.name == name and use.info.name not in names
                )

    def is_other_parameter(self, path, use, is_param):
        """Whether a keyword argument that isn't for a parameter that was found certainly isn't passed on to anything either."""
        if use.info is None:
            return False
        values = self.infer(use.info, path, use.scope, use.suite)
        if use.info[-1].is_name(*_NAMING_FUNCTIONS) and all(isinstance(value, External) or value.path == self.builtins_path for value in values):
            return is_param
        for value in values:
            if isinstance(value, External):
                key = (value, use.name)
                if key not in self.externals:
                    self.externals[key] = self.has_parameter is not None and self.has_parameter(value, use.name)
                if not self.externals[key]:
                    return False
                continue
            if isinstance(value, Class):
                functions = [found for method in ("__new__", "__init__") for found, _ in self.class_member(value, method)]
                if any(isinstance(base, External) for base in self.superclasses(value)) and not functions and value.binding.params is None:
                    return False
            else:
                functions = [value]
            for function in functions:
                if (
                    isinstance(function, (External, Module, Instance, Callable))
                    or function.binding.decorators or any(param.stars == "**" for param in function.binding.params or ())
                ):
                    return False
        return bool(values)

    def external_exists(self, external):
        """Whether an External is anything that jedi can find."""
        if external not in self.externals:
            self.externals[external] = self.find_external is None or self.find_external(external)
        return self.externals[external]

    def implementations(self, path, use):
        """Find the classes that inherit from a class, or the definitions that override an attribute of one."""
        self.files.listed = None
        targets = self.definitions(path, use)
        results = []
        for target in targets:
            if isinstance(target, External) or target.binding is None:
                continue
            if target.binding.kind in CLASS_KINDS:
                results += [Found(value.path, value.binding) for value in self.subclasses(Class(target.path, target.binding, {}))]
            elif self.is_attribute(target):
                for value in self.subclasses(Class(target.path, target.binding.scope.owner, {})):
                    attribute = self.own_attribute(value, target.binding.name)
                    if attribute is not None:
                        results.append(attribute)
        return unique(results) or targets

    def type_definitions(self, path, use, guess=False):
        """Find the classes that what's at a Use is an instance of, or, if guess, that the attributes with its name are."""
        if guess:
            values = [value for found in self.guesses(path, use.name) for value in self.values(found)]
        elif use.kind == ATTR:
            values = [value for base in self.infer(use.info, path, use.scope, use.suite) for value in self.member_values(base, use.name)] if use.info else []
        elif use.kind == REF:
            values = self.infer([Token(NAME, use.name, use.line, use.col, escaped=True)], path, use.scope, use.suite)
        else:
            values = [value for found in self.definitions(path, use) for value in self.values(found)]
        results = []
        for value in values:
            if isinstance(value, (Class, Instance, Function)):
                results.append(Found(value.path, value.binding))
            elif isinstance(value, Module):
                results.append(Found(value.path, None))
            elif isinstance(value, External):
                results.append(value)
        if not results:
            # (names that are types themselves)
            results = [
                found for found in self.definitions(path, use)
                if isinstance(found, Found) and found.binding is not None and found.binding.kind in (TYPE, TYPE_PARAM)
            ]
        return unique(results)

    # ------------------------------------------------------------------ types

    def thunk(self, items, path, scope, env=None, suite=None, types=False):
        """Work out the values of an expression or type later."""
        if types:
            return lambda: self.typed(items, path, scope, env)
        return lambda: self.infer(items, path, scope, suite, env)

    def values(self, found, env=None):
        """What the value of a name can be, given where it's defined."""
        if isinstance(found, External):
            return [found]
        path, binding = found
        if binding is None:
            return [Module(path)]
        if binding.kind in CLASS_KINDS:
            return [Class(path, binding, env or {})]
        if binding.kind == DEF:
            return [Function(path, binding, env or {})]
        if binding.kind == IMPORT:
            return [value for other in self.follow(found) if other != found for value in self.values(other)]
        if binding.kind in (TYPE, TYPE_PARAM):
            return []
        key = ("values", path, binding.line, binding.col)
        if key in self.active or self.depth > MAX_DEPTH or self.out_of_time():
            return []
        # (the types of type parameters depend on what the value is an attribute of)
        if not env and key in self.memo:
            return self.memo[key]
        self.active.add(key)
        self.depth += 1
        try:
            results = self.variable_values(path, binding, env)
            for index in binding.index:
                results = [item for value in results for item in self.item(value, index)]
        finally:
            self.active.discard(key)
            self.depth -= 1
        if not env:
            self.memo[key] = results
        return results

    def variable_values(self, path, binding, env):
        if binding.stars == "*":
            return [External("", "()", "Sequence", (self.thunk(binding.annotation[0], path, binding.annotation[1], env, types=True),) if binding.annotation else ())]
        if binding.stars == "**":
            return [External("", "{}", "dict")]
        if binding.annotation is not None:
            items, scope = binding.annotation
            return self.typed(items, path, scope, env)
        if binding.declared:
            return unique([value for items, scope in binding.declared for value in self.typed(items, path, scope, env)])
        if binding.pattern_class is not None:
            return self.instances_of(binding.pattern_class[0], path, binding.pattern_class[1], binding.suite)
        if binding.field_of is not None:
            items, scope, field = binding.field_of
            results = []
            for value in self.infer(items, path, scope, binding.suite):
                if not isinstance(value, Class):
                    continue
                value = Instance(*value)
                if isinstance(field, int):
                    fields = value.binding.params or ()
                    if field < len(fields):
                        results += self.values(Found(value.path, fields[field]))
                else:
                    results += self.member_values(value, field)
            return results
        if binding.is_first_param:
            owner = enclosing_class(binding.scope)
            function = binding.scope.owner
            if any(decorator and decorator[-1].is_name("staticmethod") for decorator in function.decorators):
                return []
            is_class = function.name in ("__new__", "__init_subclass__", "__class_getitem__") or any(
                decorator and decorator[-1].is_name("classmethod") for decorator in function.decorators
            )
            return [(Class if is_class else Instance)(path, owner, {})]
        if binding.value is not None:
            items, scope = binding.value
            results = self.infer(items, path, scope, binding.suite, env)
            if binding.iterates:
                results = [item for value in results for item in self.item(value)]
            elif binding.is_context:
                results = [item for value in results for item in self.entered(value)]
            return results
        return []

    def instances_of(self, items, path, scope, suite=None):
        """What instances of a class (or any of a tuple or union of them) can be."""
        if len(items) == 1 and items[0].is_group("("):
            parts = split_at(items[0].items, ",")
        else:
            parts = split_at(items, "|")
        return [
            Instance(value.path, value.binding, {}) if isinstance(value, Class) else External(value.setup, value.expr + "()", last_name(value))
            for part in parts for value in self.infer(part, path, scope, suite)
            if isinstance(value, (Class, External))
        ]

    @staticmethod
    def narrowed(name, scope, suite):
        """What a condition around it says that a variable is an instance of, as (items, scope) (or None)."""
        while scope is not None:
            for outer in suite.chain() if suite is not None else ():
                if name in outer.narrowed:
                    return outer.narrowed[name]
            if name in scope.bindings:
                break
            suite, scope = scope.def_suite, scope.parent
        return None

    def member_values(self, value, name):
        """What the value of an attribute can be."""
        if isinstance(value, (Class, Instance)):
            results = []
            for found, env in self.class_member(value, name):
                if isinstance(found, External):
                    results.append(found)
                    continue
                binding = found.binding
                if binding.kind == DEF and any(is_property(decorator) for decorator in binding.decorators):
                    results += self.returned(Function(found.path, binding, env))
                elif binding.kind == VARIABLE and isinstance(value, Class) and binding.annotation is None and self.is_enum(value):
                    results.append(Instance(value.path, value.binding, {}))
                else:
                    results += self.values(found, env)
            return results
        return [result for found in self.member(value, name) for result in self.values(found)]

    def is_enum(self, value):
        return any(isinstance(base, External) and ("enum" in base.setup or "Enum" in base.expr) for base in self.bases(value))

    def called(self, value, args=None, path=None, scope=None, suite=None):
        """What calling a value can return."""
        if isinstance(value, Class):
            return [Instance(*value)]
        if isinstance(value, Function):
            env = value.env
            if args is not None and value.binding.params:
                env = self.argument_env(value, args, path, scope, suite)
            return self.returned(value._replace(env=env))
        if isinstance(value, Callable):
            return value.result()
        if isinstance(value, Instance):
            return [result for method in self.member_values(value, "__call__") if isinstance(method, Function) for result in self.called(method)]
        if isinstance(value, External):
            return [External(value.setup, value.expr + "()", last_name(value))]
        return []

    def argument_env(self, value, args, path, scope, suite):
        """The types of a function's type parameters, from the arguments whose types are just one of them."""
        env = dict(value.env)
        params = [param for param in value.binding.params if not param.is_first_param]
        for i, arg in enumerate(split_at(args, ",")):
            if i >= len(params) or not arg or find_op(arg, ("=",)) is not None:
                break
            annotation = params[i].annotation
            if annotation is not None and len(annotation[0]) == 1 and annotation[0][0].kind == NAME:
                env.setdefault(annotation[0][0].text, self.thunk(arg, path, scope, None, suite))
        return env

    def returned(self, value):
        """What a function returns."""
        path, binding, env = value
        key = ("returned", path, binding.line, binding.col)
        if key in self.active or self.depth > MAX_DEPTH or self.out_of_time():
            return []
        self.active.add(key)
        self.depth += 1
        try:
            if binding.annotation is not None:
                items, scope = binding.annotation
                return self.typed(items, path, scope, env)
            if binding.value is not None:
                items, scope = binding.value
                return self.infer(items, path, scope, None, env)
            return []
        finally:
            self.active.discard(key)
            self.depth -= 1

    def item(self, value, index=None):
        """What an item of a value can be: each of them or, if given, the one at index."""
        if isinstance(value, External):
            if value.type in ("tuple", "Tuple") and index is not None:
                return value.args[index]() if index < len(value.args) else []
            if value.type in ("tuple", "Tuple", "list"):
                return unique(result for arg in value.args for result in arg())
            if value.args and value.type in _ITERATED_TYPES:
                return value.args[0]()
            return []
        if isinstance(value, Instance):
            if index is not None and value.binding.params:
                fields = value.binding.params
                return self.values(Found(value.path, fields[index]), value.env) if index < len(fields) else []
            results = []
            for method in self.member_values(value, "__iter__"):
                if isinstance(method, Function):
                    results += [item for iterator in self.called(method) for item in self.item(iterator)]
            return results
        return []

    def entered(self, value):
        """What with <value> as x gives x."""
        if isinstance(value, Instance):
            results = []
            for name in ("__enter__", "__aenter__"):
                for method in self.member_values(value, name):
                    if isinstance(method, Function):
                        results += self.called(method)
            return results or [value]
        if isinstance(value, External) and value.args and value.type in _ITERATED_TYPES:
            # (what a function with @contextmanager yields)
            return value.args[0]()
        return [value]

    def awaited(self, value):
        """What await <value> can be."""
        if isinstance(value, Instance):
            params = type_params_of(value.binding)
            if params:
                # (Awaitable[A], Task[A], and monads like IO[A] all have the type of the result last)
                result = value.env.get(params[-1])
                return result() if result is not None else []
        elif isinstance(value, External) and value.args and value.type in ("Awaitable", "Coroutine", "Future", "Task"):
            return value.args[-1]()
        return [value]

    # ------------------------------------------------------------------ expressions

    def infer(self, items, path, scope, suite=None, env=None):
        """What the value of an expression can be."""
        if not items or self.depth > MAX_DEPTH or self.out_of_time():
            return []
        self.depth += 1
        try:
            return unique(self.expression(items, path, scope, suite, env))
        finally:
            self.depth -= 1

    def expression(self, items, path, scope, suite, env):
        first = items[0]
        if first.is_name("return", "yield") and len(items) > 1:
            items = items[1:]
            first = items[0]
        if len(items) > 2 and items[1].is_op(":="):
            return self.infer(items[2:], path, scope, suite, env)
        if any(item.kind == OP and item.text in ("=>", "->", "\u21d2", "\u2192") or item.is_name("def", "lambda", "\u03bb", "for") for item in items):
            return []
        if find_op(items, (",",)) is not None:
            return [self.tuple_of(items, path, scope, suite, env)]
        else_index = find_name(items, ("else",))
        if_index = find_name(items, ("if",))
        if if_index is not None and else_index is not None and if_index > 0:
            return self.infer(items[:if_index], path, scope, suite, env) + self.infer(items[else_index + 1:], path, scope, suite, env)
        for texts in (("or",), ("and",)):
            index = find_name(items, texts)
            if index is not None:
                right = self.infer(items[index + 1:], path, scope, suite, env)
                return right if texts == ("and",) else self.infer(items[:index], path, scope, suite, env) + right
        if any(item.is_name("not", "in", "is", "matches") for item in items):
            return [External("", "True", "bool")]
        # pipes
        for i in range(len(items) - 1, 0, -1):
            if items[i].kind == OP and items[i].text in ("|>", "|*>", "|**>", "|?>", "|?*>"):
                left, right = items[:i], items[i + 1:]
                if right and right[0].is_op("."):
                    return self.trailers(self.infer(left, path, scope, suite, env), right, path, scope, suite, env)
                if len(right) == 1 and right[0].is_group("(") and right[0].items and right[0].items[0].is_op("."):
                    section = right[0].items
                    values = self.infer(left, path, scope, suite, env)
                    # (updating something gives another one)
                    return values if is_update_section(section) else self.trailers(values, section, path, scope, suite, env)
                args = left if items[i].text == "|>" else None
                if args is not None:
                    is_partial = len(right) == 3 and right[1].is_op("$") and right[2].is_group("(")
                    if is_partial or len(right) == 1:
                        results = self.builtin_over(right[0], right[2].items if is_partial else [], left, path, scope, suite, env)
                        if results:
                            return results
                return [result for value in self.infer(right, path, scope, suite, env) for result in self.called(value, args, path, scope, suite)]
            if items[i].kind == OP and items[i].text in ("<|", "<*|", "<**|"):
                index = find_op(items, ("<|", "<*|", "<**|"))
                return [result for value in self.infer(items[:index], path, scope, suite, env) for result in self.called(value)]
        index = find_op(items, ("??",))
        if index is not None:
            return self.infer(items[:index], path, scope, suite, env) + self.infer(items[index + 1:], path, scope, suite, env)
        ticks = [i for i, item in enumerate(items) if item.is_op("`")]
        if len(ticks) >= 2:
            function = items[ticks[-2] + 1:ticks[-1]]
            return [result for value in self.infer(function, path, scope, suite, env) for result in self.called(value)]
        if first.is_name("await"):
            return [result for value in self.infer(items[1:], path, scope, suite, env) for result in self.awaited(value)]
        # an operator, whose result is usually whatever type its method returns
        for i, item in enumerate(items):
            if i and (item.kind == CUSTOM_OP or item.kind == OP and item.text not in (".", "$", "?")):
                if item.kind == CUSTOM_OP:
                    functions = [value for found in self.named(path, item.text, scope, (item.line, item.col), suite) for value in self.values(found)]
                    return [result for value in functions for result in self.called(value)]
                method = _OPERATOR_METHODS.get(item.text)
                if method is None:
                    return []
                results = []
                for value in self.infer(items[:i], path, scope, suite, env):
                    if isinstance(value, Instance):
                        for function in self.member_values(value, method):
                            results += self.called(function)
                return results
        if len(items) > 1 and items[1].is_group("(") and items[1].items:
            # (what a built-in goes through comes after its function, if it takes one)
            args = split_at(items[1].items, ",")
            count = 1 if first.text in _ITERABLE_BUILTINS else 2
            if len(args) >= count and all(args[:count]):
                values = self.builtin_over(first, args[0] if count > 1 else [], args[count - 1], path, scope, suite, env, args[count:])
                if values:
                    return self.trailers(values, items[2:], path, scope, suite, env)
        values = self.atom(first, items, path, scope, suite, env)
        return self.trailers(values, items[1:], path, scope, suite, env)

    def builtin_over(self, name, args, iterable, path, scope, suite, env, other_args=()):
        """What a call of the built-in that name refers to (map, fmap, filter, list, ...) with the given arguments (those before the
        iterable) gives, if the type of its items is known (for map and fmap, only if the function is a section like .attr), or []."""
        takes_function = name.text in _FUNCTION_AND_ITERABLE_BUILTINS
        if name.kind != NAME or not takes_function and name.text not in _ITERABLE_BUILTINS:
            return []
        parts = [part for part in split_at(args, ",") if part]
        function = parts.pop(0) if takes_function and parts else None
        # (other than those, it can only have keyword arguments, as in sorted$(key=.name))
        if (
            takes_function and (function is None or function[0].is_op("*") or find_op(function, ("=",)) is not None)
            or any(part and find_op(part, ("=",)) is None for part in parts + list(other_args))
            or iterable[0].is_op("*") or find_op(iterable, ("=",)) is not None
        ):
            return []
        found = self.named(path, name.text, scope, (name.line, name.col), suite)
        if any(isinstance(other, External) or other.path != self.builtins_path for other in found) or not found and name.text not in _python_builtins:
            return []
        is_section = function is not None and function[0].is_op(".") and not is_update_section(function)
        if name.text in ("map", "fmap") and not is_section:
            return []

        def applied(get_values):
            """What the function gives for what get_values does."""
            return lambda: unique(self.trailers(get_values(), function, path, scope, suite, env))

        values = self.infer(iterable, path, scope, suite, env)
        results = []
        for value in values:
            def get_items(value=value):
                """What each item of value can be."""
                return self.item(value)
            if name.text not in ("map", "fmap"):
                get_results = get_items
            else:
                get_results = applied(get_items)
            if not get_results():
                return []
            if name.text == "fmap" and isinstance(value, External):
                if value.type not in _FMAPPED_TYPES:
                    return []
                results.append(value._replace(args=tuple(applied(arg) for arg in value.args)))
            elif name.text == "fmap" and not (value.path == self.builtins_path and value.binding.name in _FUNCTION_AND_ITERABLE_BUILTINS):
                return []
            elif takes_function:
                result = "map" if name.text == "fmap" else name.text
                results += [
                    Instance(other.path, other.binding, {"_T": get_results}) for other in self.exported(self.builtins_path, result)
                    if isinstance(other, Found) and other.path == self.builtins_path
                ]
            else:
                results.append(External("", name.text + "()", _ITERABLE_BUILTINS[name.text], (get_results,)))
        return results

    def tuple_of(self, items, path, scope, suite, env):
        """The tuple that the items of a tuple make."""
        parts = [part for part in split_at(items, ",") if part]
        starred = next((i for i, part in enumerate(parts) if part[0].is_op("*")), None)
        # (there's no telling at which index what's after a * is)
        parts = parts[:starred]
        return External("", "()", "tuple", tuple(self.thunk(part, path, scope, env, suite) for part in parts[:MAX_ITEMS]))

    def atom(self, item, items, path, scope, suite, env):
        if item.kind == NAME:
            if not item.escaped and item.text in ("True", "False", "None"):
                return [External("", item.text, "bool")] if item.text != "None" else []
            if item.text == "super" and len(items) > 1 and items[1].is_group("("):
                owner = self.enclosing_class_of(scope)
                return [Callable(lambda: [base._replace(env={}) if isinstance(base, Class) else base for base in self.bases(Class(path, owner, {}))])] if owner else []
            narrowed = self.narrowed(item.text, scope, suite)
            if narrowed is not None:
                results = self.instances_of(narrowed[0], path, narrowed[1])
                if results:
                    return results
            found = self.named(path, item.text, scope, (item.line, item.col), suite)
            if not found:
                if item.text in _python_builtins or item.text in _BACKPORTED_BUILTINS:
                    return [external_builtin(item.text)]
                return self.star_externals(path, scope, item.text)[:1]
            return [value for each in found for value in self.values(each, env)]
        if item.kind == STRING:
            prefix = item.text[:len(item.text) - len(item.text.lstrip("rRbBuUdD"))].lower()
            return [External("", "b''", "bytes") if "b" in prefix else External("", "''", "str")]
        if item.kind == NUMBER:
            is_float = re.match(r"[\d_]*\.|\d[\d_]*[eE]", item.text)
            return [External("", "0.0", "float") if is_float else External("", "0", "int")]
        if item.kind == GROUP:
            if item.text == "(":
                if find_op(item.items, (",",)) is None and find_name(item.items, ("for",)) is None:
                    return self.infer(item.items, path, scope, suite, env)
                return [self.tuple_of(item.items, path, scope, suite, env)]
            if item.text == "[":
                parts = [part for part in split_at(item.items, ",") if part]
                if find_name(item.items, ("for",)) is not None:
                    # (the names in a comprehension are in its own scope, which isn't known here)
                    parts = []
                return [External("", "[]", "list", tuple(self.thunk(part, path, scope, env, suite) for part in parts[:MAX_ITEMS]))]
            if item.text == "f":
                return [External("", "''", "str")]
            if item.text == "{":
                is_dict = not item.items or find_op(item.items, (":",)) is not None
                return [External("", "{}", "dict") if is_dict else External("", "{0}", "set")]
        return []

    @staticmethod
    def enclosing_class_of(scope):
        while scope is not None:
            if scope.kind == "class":
                return scope.owner
            scope = scope.parent
        return None

    def trailers(self, values, items, path, scope, suite, env):
        """What values become with the given attributes, calls, and subscripts after them."""
        i = 0
        while i < len(items) and values:
            item = items[i]
            if item.is_op(".") and i + 1 < len(items) and items[i + 1].kind == NAME:
                values = [result for value in values for result in self.member_values(value, items[i + 1].text)]
                i += 2
                continue
            if item.is_op(".") and i + 1 < len(items) and items[i + 1].is_group("["):
                # (a section like .[0])
                i += 1
                continue
            if item.is_group("("):
                results = []
                for value in values:
                    if isinstance(value, External) and last_name(value) == "cast":
                        parts = split_at(item.items, ",")
                        results += self.typed(parts[0], path, scope, env)
                    elif isinstance(value, External) and value == External("", "type"):
                        results += [Class(*v) for v in self.infer(item.items, path, scope, suite, env) if isinstance(v, Instance)]
                    else:
                        results += self.called(value, item.items, path, scope, suite)
                values = results
            elif item.is_group("["):
                results = []
                is_slice = find_op(item.items, (":",)) is not None
                for value in values:
                    if isinstance(value, Class):
                        args = [self.thunk(part, path, scope, env, types=True) for part in split_at(item.items, ",")]
                        results.append(value._replace(env=type_param_env(value.binding, args)))
                    elif is_slice:
                        results.append(value)
                    elif isinstance(value, External):
                        if value.type in _MAPPING_TYPES and len(value.args) > 1:
                            results += value.args[1]()
                        elif len(item.items) == 1 and item.items[0].kind == NUMBER and item.items[0].text.isdigit():
                            results += self.item(value, int(item.items[0].text))
                        else:
                            results += self.item(value)
                    elif isinstance(value, Instance):
                        methods = [
                            method for method in self.member_values(value, "__getitem__") if isinstance(method, Function)
                            # (not the overload of it for slices)
                            and not any(param.annotation is not None and param.annotation[0][-1].is_name("slice") for param in method.binding.params or ())
                        ]
                        if methods:
                            results += [result for method in methods for result in self.called(method)]
                        elif len(item.items) == 1 and item.items[0].kind == NUMBER and item.items[0].text.isdigit():
                            results += self.item(value, int(item.items[0].text))
                values = results
            elif item.is_op("$"):
                # (a partial application, or an iterator slice)
                if i + 1 < len(items) and items[i + 1].is_group("("):
                    i += 1
            elif not item.is_op("?"):
                return []
            i += 1
        return values

    # ------------------------------------------------------------------ type annotations

    def typed(self, items, path, scope, env=None):
        """What values that have a type can be."""
        if not items or self.depth > MAX_DEPTH or self.out_of_time():
            return []
        self.depth += 1
        try:
            return unique(self.type_values(items, path, scope, env or {}))
        finally:
            self.depth -= 1

    def type_values(self, items, path, scope, env):
        arrow = next((i for i in range(len(items)) if items[i].is_op("->", "\u2192")), None)
        if arrow is not None:
            return [Callable(self.thunk(items[arrow + 1:], path, scope, env, types=True))]
        parts = split_at(items, "|")
        if len(parts) > 1:
            return [value for part in parts for value in self.typed(part, path, scope, env)]
        while items and items[-1].is_op("?"):
            items = items[:-1]
        if not items:
            return []
        last = items[-1]
        if last.is_group("[") and not last.items and len(items) > 1:
            # T[] and T$[]
            is_iterable = items[-2].is_op("$")
            element = items[:-2] if is_iterable else items[:-1]
            return [self.external_instance(typing_name("Iterable" if is_iterable else "Sequence"), (self.thunk(element, path, scope, env, types=True),))]
        first = items[0]
        if len(items) == 1:
            if first.is_group("("):
                if find_op(first.items, (",", ";")) is not None:
                    parts = split_at(first.items, ",", ";")
                    return [self.external_instance(typing_name("Tuple"), tuple(self.thunk(part, path, scope, env, types=True) for part in parts if part))]
                return self.typed(first.items, path, scope, env)
            if first.kind == STRING:
                m = re.match(r"(['\"])(.*)\1\Z", first.text)
                if m is None:
                    return []
                tokens = Reader(m.group(2)).read_items(None)
                offset_tokens(tokens, first.line, first.col + 1)
                return self.typed(tokens, path, scope, env)
        if first.kind != NAME:
            return []
        args = []
        base = items
        if last.is_group("[") and len(items) > 1:
            base = items[:-1]
            args = [part for part in split_at(last.items, ",") if part]
        thunks = [self.thunk(arg, path, scope, env, types=True) for arg in args]
        position = (first.line, first.col)
        if len(base) == 1:
            found = self.named(path, first.text, scope, position)
            if not found:
                if first.text in _python_builtins or first.text in _BACKPORTED_BUILTINS:
                    found = [external_builtin(first.text)]
                else:
                    found = self.star_externals(path, scope, first.text)[:1]
        else:
            found = self.members(self.infer(base[:-2], path, scope), base[-1].text)
        results = []
        for each in found:
            results += self.values_of_type(each, args, thunks, path, scope, env)
        return results

    @staticmethod
    def external_instance(found, args=()):
        """A value whose type is the given External."""
        if "_x" in found.setup:
            return found._replace(expr=found.expr + "()", type=last_name(found), args=tuple(args))
        return External((found.setup + "\n" if found.setup else "") + "_x: " + found.expr, "_x", last_name(found), tuple(args))

    def values_of_type(self, found, args, thunks, path, scope, env):
        """What values that have the type that's defined at found (with the given arguments) can be."""
        if isinstance(found, External):
            name = last_name(found)
            if name in _TRANSPARENT_TYPES:
                return thunks[0]() if thunks else []
            if name == "Union":
                return [value for thunk in thunks for value in thunk()]
            if name in ("Type", "type"):
                return [Class(*value) for thunk in thunks for value in thunk() if isinstance(value, Instance)]
            if name == "Callable":
                return [Callable(thunks[-1] if thunks else lambda: [])]
            if name == "Self":
                owner = self.enclosing_class_of(scope)
                return [Instance(path, owner, {})] if owner is not None else []
            if name in ("Any", "None", "Literal", "TypeVar", "Generic", "NoReturn", "Never"):
                return []
            return [self.external_instance(found, thunks)]
        binding = found.binding
        if binding is None:
            return []
        if binding.kind in CLASS_KINDS:
            return [Instance(found.path, binding, type_param_env(binding, thunks))]
        if binding.kind == TYPE:
            items, type_scope = binding.annotation
            names = [name for name, bindings in type_scope.bindings.items() if bindings[0].kind == TYPE_PARAM]
            names.sort(key=lambda name: type_scope.bindings[name][0].position())
            return self.typed(items, found.path, type_scope, dict(zip(names, thunks)))
        if binding.kind == TYPE_PARAM:
            value = env.get(binding.name)
            return value() if value is not None else []
        if binding.kind == VARIABLE and binding.value is not None and not binding.index:
            # (an alias, or a TypeVar)
            items, value_scope = binding.value
            if any(item.kind == GROUP and item.text == "(" for item in items):
                value = env.get(binding.name)
                return value() if value is not None else []
            key = ("alias", found.path, binding.line, binding.col)
            if key in self.active:
                return []
            self.active.add(key)
            try:
                return self.typed(items, found.path, value_scope)
            finally:
                self.active.discard(key)
        return []


_OPERATOR_METHODS = {
    "+": "__add__", "-": "__sub__", "*": "__mul__", "/": "__truediv__", "//": "__floordiv__", "%": "__mod__", "**": "__pow__",
    "@": "__matmul__", "|": "__or__", "&": "__and__", "^": "__xor__", "<<": "__lshift__", ">>": "__rshift__",
}

try:
    import builtins as _builtins
except ImportError:  # pragma: no cover
    import __builtin__ as _builtins
_python_builtins = frozenset(name for name in dir(_builtins) if not name.startswith("_"))

# where the built-ins that Coconut backports come from on Pythons that don't have them
_BACKPORTED_BUILTINS = {"ExceptionGroup": "exceptiongroup", "BaseExceptionGroup": "exceptiongroup"}


def is_builtin_type(name):
    """Whether a name is that of one of Python's built-in types."""
    return isinstance(getattr(_builtins, name, None), type)


def is_property(decorator):
    return bool(decorator) and decorator[-1].kind == NAME and decorator[-1].text in ("property", "cached_property", "abstractproperty")


def name_regex(name):
    """A regular expression that finds a name (or operator)."""
    return re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)" if name.isidentifier() else re.escape(name), re.U)


def target_name(target, default):
    """What a Found or External is called where it's defined."""
    return target.binding.name if isinstance(target, Found) and target.binding is not None else default


def is_init(path):
    return os.path.splitext(os.path.basename(path))[0] == "__init__"


def is_none_variable(result):
    """Whether something is a variable that's just set to None."""
    if not isinstance(result, Found) or result.binding is None or result.binding.kind != VARIABLE or result.binding.value is None:
        return False
    items = result.binding.value[0]
    return len(items) == 1 and items[0].is_name("None")


def type_params_of(class_binding):
    """The names of a class's type parameters, in order."""
    scope = class_binding.inner.parent
    if scope is None or scope.kind != "type params":
        return []
    bindings = [bindings[0] for bindings in scope.bindings.values() if bindings[0].kind == TYPE_PARAM]
    return [binding.name for binding in sorted(bindings, key=lambda binding: binding.position())]


def type_param_env(class_binding, args):
    return dict(zip(type_params_of(class_binding), args))


def last_name(external):
    """The name that an External was imported or accessed as."""
    if external.expr == "_m":
        words = external.setup.split()
        return words[-3].rsplit(".", 1)[-1]
    return external.expr.rsplit(".", 1)[-1]


def typing_name(name):
    return External("import typing as _m", "_m." + name)


def function_attribute(name):
    """One of FUNCTION_ATTRIBUTES, as an External."""
    return External(_FUNCTION.setup, _FUNCTION.expr + "." + name)


def likely_attributes(name):
    """The attributes with a name of the built-in types that something is most likely to have, as Externals."""
    if name in FUNCTION_ATTRIBUTES:
        return [function_attribute(name)]
    if name in _SPECIAL_ATTRIBUTES:
        return []
    if name in ("_replace", "_asdict", "_make", "_fields"):
        return [External("import typing", "typing.NamedTuple." + name)]
    types = [tp for tp in _LIKELY_TYPES if hasattr(tp, name)] or [tp for tp in (bytes, tuple, int, float) if hasattr(tp, name)]
    return [External("", tp.__name__ + "." + name) for tp in types]


def external_name(external):
    """What an External is called, however it's imported (if it is)."""
    names = {}

    def full(expr):
        return re.sub(r"^_[mx]\b", lambda m: names.get(m.group(0), m.group(0)), expr)

    for line in external.setup.split("\n") if external.setup else ():
        words = line.split()
        if words[0] == "import":
            names["_m"] = words[1]
        elif words[0] == "from":
            names["_m"] = words[1] + "." + words[3]
        elif words[0] == "def":
            names["_m"] = "function"
        else:  # _x: <type>
            names["_x"] = full(line.split(None, 1)[1])
    return full(external.expr)


def external_builtin(name):
    """One of Python's built-ins, as an External."""
    if name in _BACKPORTED_BUILTINS and name not in _python_builtins:
        return external_import(_BACKPORTED_BUILTINS[name], name)
    return External("", name)


def external_module(module):
    # (jedi gives the Windows version of os.path)
    return External("import {m} as _m".format(m=os.path.__name__ if module == "os.path" else module), "_m")


def external_import(module, name):
    if module == "os" and name == "path":
        return external_module("os.path")
    return External("from {m} import {n} as _m".format(m=os.path.__name__ if module == "os.path" else module, n=name), "_m")


def unique(results):
    """Remove duplicates, keeping the order."""
    found = []
    seen = set()
    for result in results:
        if isinstance(result, Found):
            key = (result.path, result.binding.position() if result.binding is not None else None)
        elif isinstance(result, External):
            key = (result.setup, result.expr)
        elif isinstance(result, Module):
            key = result.path
        elif isinstance(result, (Class, Instance, Function)):
            key = (type(result).__name__, result.path, result.binding.position())
        else:
            key = id(result)
        if key not in seen:
            seen.add(key)
            found.append(result)
    return found
