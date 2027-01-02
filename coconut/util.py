#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Base Coconut utilities.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import os
import re
import errno
import codecs
import shutil
import stat
import json
import traceback
import time
import gc
import unicodedata
from zlib import crc32
from warnings import warn
from types import MethodType
from contextlib import contextmanager
from collections import defaultdict
from functools import partial

if sys.version_info >= (3, 2):
    from functools import lru_cache
else:
    try:
        from backports.functools_lru_cache import lru_cache
    except ImportError:
        lru_cache = None
if sys.version_info >= (3,):
    import pickle  # NOQA
else:
    import cPickle as pickle  # NOQA

from coconut.root import _get_target_info
from coconut.constants import (
    fixpath,
    header_code_filename,
    default_encoding,
    icoconut_custom_kernel_dir,
    icoconut_custom_kernel_install_loc,
    icoconut_custom_kernel_file_loc,
    python_module_launch_code_template,
    WINDOWS,
    CPYTHON,
    PY37,
    non_syntactic_newline,
    strwrapper,
    open_chars,
    close_chars,
    setuptools_distribution_names,
    ai_docs_file,
    ai_docs_newest_python_marker,
    newest_py3_ver_str,
    coconut_cache_dir,
    user_cache_subdirs,
    max_windows_file_tries,
    windows_file_retry_interval,
)


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def is_closed_pipe_error(err):
    """Determine whether err is what writing to a pipe that nothing is reading anymore raises."""
    return isinstance(err, EnvironmentError) and (err.errno == errno.EPIPE or WINDOWS and err.errno == errno.EINVAL)


def discard_output():
    """Discard anything else that gets written to standard output or standard error, for when what was reading them has gone away
    (or else Python would complain about what's left to write when it exits)."""
    devnull = os.open(os.devnull, os.O_WRONLY)
    for stream in (sys.stdout, sys.stderr):
        try:
            os.dup2(devnull, stream.fileno())
        except (AttributeError, EnvironmentError, ValueError):  # it isn't a file
            pass
    os.close(devnull)


@contextmanager
def exiting_on_closed_output():
    """Exit without saying anything, with an exit code of 1, if what's reading our output goes away in the block, as when 'head' in
    'python -m coconut.lsp ... | head' has read enough."""
    try:
        try:
            yield
        finally:
            # (so that it happens here rather than when Python exits)
            if not getattr(sys.stdout, "closed", True):
                sys.stdout.flush()
    except EnvironmentError as err:
        if not is_closed_pipe_error(err):
            raise
        discard_output()
        sys.exit(1)


def to_text(s):
    """Convert a native string (bytes on Python 2) to text."""
    if isinstance(s, py_bytes):
        return s.decode("utf-8", "replace")
    return s


def retry_if_in_use(func, could_be_in_use=lambda: True):
    """Call the given function, which does something to a file. On Windows, it's an error to replace a file while anything has it open,
    or to open one while it's being replaced, so try again if that could be why it failed, since that usually only lasts for a moment."""
    for tries_left in reversed(range(max_windows_file_tries if WINDOWS else 1)):
        try:
            return func()
        except OSError as err:
            if not tries_left or err.errno != errno.EACCES or not could_be_in_use():
                raise
            time.sleep(windows_file_retry_interval)


def univ_open(filename, opentype="r+", encoding=None, **kwargs):
    """Open a file using default_encoding."""
    if encoding is None:
        encoding = default_encoding
    if "b" not in opentype:
        kwargs["encoding"] = encoding
    # we use io.open from coconut.root here
    if opentype != "r":
        return open(filename, opentype, **kwargs)
    return retry_if_in_use(lambda: open(filename, opentype, **kwargs), lambda: os.path.isfile(filename))


# the lines at the start of a file that can have a coding line (see PEP 263): one of the first two, after nothing but a comment
coding_line_regex = re.compile(br"[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")
comment_or_blank_line_regex = re.compile(br"[ \t\f]*(?:#|\Z)")
line_end_regex = re.compile(br"\r\n?|\n")


def get_source_encoding(contents):
    """Get (the encoding that a file with the given contents, which are bytes, is in, the number of the line that says so or None),
    as Python does for its source files. The encoding might not exist, in which case decoding with it raises a LookupError."""
    # (which Python takes to mean that it's in UTF-8)
    if contents.startswith(codecs.BOM_UTF8):
        return default_encoding, None
    for i, line in enumerate(line_end_regex.split(contents, 2)[:2]):
        coding_match = coding_line_regex.match(line)
        if coding_match:
            encoding = coding_match.group(1).decode("ascii", "replace")
            # (these also have names that only Emacs knows, such as latin-1-unix)
            normalized = encoding.lower().replace("_", "-")
            if re.match(r"utf-8(?:-|\Z)", normalized):
                encoding = default_encoding
            elif re.match(r"(?:latin-1|iso-8859-1|iso-latin-1)(?:-|\Z)", normalized):
                encoding = "latin-1"
            # (Coconut's own encoding, for Coconut code in a Python file, compiles what's in it)
            elif normalized.startswith("coconut"):
                encoding = default_encoding
            return encoding, i + 1
        elif not comment_or_blank_line_regex.match(line):
            break
    return default_encoding, None


def get_ai_docs():
    """Get Coconut's guide for AI coding assistants (what coconut --ai-docs prints and the documentation serves as llms.txt),
    which says which version of Python is the newest whose syntax this version of Coconut supports."""
    with univ_open(ai_docs_file, "r") as ai_docs:
        return ai_docs.read().replace(ai_docs_newest_python_marker, newest_py3_ver_str)


def checksum(data):
    """Compute a checksum of the given data.
    Used for computing __coconut_hash__."""
    return crc32(data) & 0xffffffff  # necessary for cross-compatibility


def get_clock_time():
    """Get a time to use for performance metrics."""
    if PY2:
        return time.clock()
    else:
        return time.process_time()


first_import_time = get_clock_time()


class pickleable_obj(object):
    """Version of object that binds __reduce_ex__ to __reduce__."""
    __slots__ = ()

    def __reduce_ex__(self, _):
        return self.__reduce__()


class const(pickleable_obj):
    """Implementaiton of Coconut's const for use within Coconut."""
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value

    def __reduce__(self):
        return (self.__class__, (self.value,))

    def __call__(self, *args, **kwargs):
        return self.value


def create_method(func, obj, objtype):
    """Universally create a new method object."""
    if PY2:
        return MethodType(func, obj, objtype)
    else:
        return MethodType(func, obj)


class override(pickleable_obj):
    """Implementation of Coconut's @override for use within Coconut."""
    __slots__ = ("func",)

    def __eq__(self, other):
        return self.__class__ is other.__class__ and self.__reduce__() == other.__reduce__()

    def __hash__(self):
        return hash(self.__reduce__())

    # from override
    def __init__(self, func):
        self.func = func

    def __get__(self, obj, objtype=None):
        if hasattr(self.func, "__get__"):
            if objtype is None:
                return self.func.__get__(obj)
            else:
                return self.func.__get__(obj, objtype)
        if obj is None:
            return self.func
        return create_method(self.func, obj, objtype)

    def __set_name__(self, obj, name):
        if not hasattr(super(obj, obj), name):
            raise RuntimeError(obj.__name__ + "." + name + " marked with @override but not overriding anything")
        # (now that it's been checked, looking up the method itself is much faster than going through __get__ every time)
        setattr(obj, name, self.func)

    def __reduce__(self):
        return (self.__class__, (self.func,))


compiled_regex_type = type(re.compile(""))


class lazy_regex(pickleable_obj):
    """A regex that's compiled (as by re.compile(pattern, flags)) the first time it's used, for the regexes that are
    defined when Coconut's compiler is imported, since compiling all of them then would take a good part of the import
    time, and most of them are only needed for some code (or only for errors). It has the methods and attributes of
    the compiled regex, but isn't one, so it can't be passed to re's functions."""

    def __init__(self, pattern, flags=0):
        # (the compiled regex's pattern is the one it was given, so getting it doesn't need to compile anything)
        self.pattern = pattern
        self.lazy_regex_flags = flags

    def __reduce__(self):
        return (self.__class__, (self.pattern, self.lazy_regex_flags))

    def __repr__(self):
        return "lazy_regex(" + repr(self.pattern) + ", " + repr(self.lazy_regex_flags) + ")"

    def __getattr__(self, attr):
        # (only called for what isn't set on this yet: each attribute of the compiled regex is set on this the first
        #  time it's used, with setdefault, so that threads that compile it at the same time all use the same one)
        if attr.startswith("__") or not hasattr(compiled_regex_type, attr):
            raise AttributeError("'lazy_regex' object has no attribute '" + attr + "'")
        compiled = self.__dict__.get("lazy_regex_compiled")
        if compiled is None:
            compiled = self.__dict__.setdefault("lazy_regex_compiled", re.compile(self.pattern, self.lazy_regex_flags))
        return self.__dict__.setdefault(attr, getattr(compiled, attr))


# characters that names can have in them that \w doesn't match, besides those in the Unicode categories below (Other_ID_Start
#  and Other_ID_Continue in Unicode's identifier syntax, which is what Python uses, and the zero-width (non-)joiners)
other_nonword_name_chars = frozenset("\xb7\u0387\u200c\u200d\u2118\u212e\u30fb\uff65")
# those of the characters that names can have in them that \w doesn't match that names can start with
nonword_name_start_chars = "\u1885\u1886\u2118\u212e"


def is_nonword_name_char(c):
    """Whether c is a character that names can have in them but that \\w doesn't match, such as the vowel signs of Hindi and
    Thai or a combining accent."""
    return c > "\x7f" and (unicodedata.category(c) in ("Mn", "Mc", "Pc") or c in other_nonword_name_chars)


def is_non_ascii_name_char(c):
    """Whether c is a character that names can have in them on Python 3 but not on Python 2."""
    return is_nonword_name_char(c) or c > "\x7f" and unicodedata.category(c) in ("Lu", "Ll", "Lt", "Lm", "Lo", "Nl", "Nd")


class OperatorImportFinder(object):
    """Finds each 'operator <op>' in the names of the from imports in lines of code that are given to it in order,
    without their comments (and with any strings in them replaced), including those that go over multiple lines."""
    # the start of a from import statement, up to the names it imports (with the module as group 1)
    from_import_start_regex = lazy_regex(r"(?<![\w.\\])(?:lazy[ \t]+)?from[ \t]+([\w.\\][\w.\\ \t]*?)(?:(?<=\.)|[ \t])[ \t]*import\b(?=[ \t(\\])", re.U)
    # 'operator <op>' (with <op> as group 1) where it can't be the name 'operator' in a list of names to import,
    #  which can only be followed by 'as', a delimiter, a comment, or a line continuation (so, as in a declaration, an
    #  operator can have a '\' in it, as in '<\>', but not at its end)
    imported_operator_regex = lazy_regex(r"(?<![\w.]):?operator[ \t]+(?!as\b)((?:[^\s,;()\\#]|\\(?=[^\s,;()#]))+)", re.U)
    # what can come after a variable named operator, as in 'operator (x)', 'operator .add(x, y)', 'operator :int', or 'operator =x',
    #  and can't be a custom operator, since those can't have any brackets or colons in them, or, for assignments, would be Python
    after_name_regex = lazy_regex(
        r"(?:\.[^\W\d]\w*)*(?:\(\)|[(\[](?:[*~.-]*[\w(\[{\"" + strwrapper + r"]|\Z)"
        + r"|(?:[-+%@&|^]|\*\*?|//?|<<|>>)?=[-+~]*[\w(\[{\"" + strwrapper + r"])|:\w",
        re.U,
    )
    # what else can, as in 'operator >x', where there can't be a declaration of a custom operator, since it's not at the top level
    operand_after_regex = lazy_regex(r"(?:\.|[<>=!]=|[-+%@&|^<>]|\*\*?|//?|<<|>>)[-+~]*[\w\"" + strwrapper + r"]", re.U)

    def __init__(self):
        # the from import statement whose parentheses the next line is in, if any, as
        #  (the module it imports from, whether it starts a top-level line)
        self.in_parens_of = None
        # the same for the one that the last line, which isn't in its parentheses, continues with a backslash, if any
        self.continued_import = None
        # how many brackets are open, and whether they, or a backslash continuation, make the next line go on with a statement
        self.num_open = 0
        self.in_stmt = False

    def comes_after_name(self, op, at_top_level):
        """Whether what comes after 'operator ' at the start of a statement means that operator is just a name."""
        return (
            self.after_name_regex.match(op) is not None
            or not at_top_level and self.operand_after_regex.match(op) is not None
        )

    def find(self, line):
        """Get [(module imported from, whether the import starts a top-level line, match of imported_operator_regex)]
        for each custom operator imported on the given line."""
        self.num_open = max(0, self.num_open + sum(line.count(c) for c in open_chars) - sum(line.count(c) for c in close_chars))
        self.in_stmt = self.num_open > 0 or line.rstrip().endswith("\\")
        # (an unindented line means the parentheses of the last line's import weren't closed, which is its own error)
        if line.strip() and not line[0].isspace() and not line.startswith(")"):
            self.in_parens_of = None
        # [(from import statement, where its names start in line, whether they're in parentheses)]
        imports = [(self.in_parens_of, 0, True)] if self.in_parens_of is not None else []
        if self.continued_import is not None:
            imports.append((self.continued_import, 0, line.lstrip().startswith("(")))
        for start_match in self.from_import_start_regex.finditer(line) if "import" in line else ():
            names_start = start_match.end()
            imports.append(((start_match.group(1), start_match.start() == 0), names_start, line[names_start:].lstrip().startswith("(")))
        self.in_parens_of = self.continued_import = None
        found = []
        for from_import, names_start, in_parens in imports:
            names_end = len(line)
            for end_char in (";", ")"):
                if end_char in line[names_start:names_end]:
                    names_end = line.index(end_char, names_start)
            found += [from_import + (op_match,) for op_match in self.imported_operator_regex.finditer(line, names_start, names_end)]
            # (the names continue on the next line if their parentheses aren't closed on this one, or if it ends with a backslash)
            if names_end == len(line):
                if in_parens:
                    self.in_parens_of = from_import
                elif line.rstrip().endswith("\\"):
                    self.continued_import = from_import
        return found


def clip(num, min=None, max=None):
    """Clip num to live in [min, max]."""
    return (
        min if min is not None and num < min else
        max if max is not None and num > max else
        num
    )


@contextmanager
def disabled_gc():
    """Temporarily disable the cyclic garbage collector.

    Only does anything on CPython, since other implementations (e.g. PyPy)
    don't use reference counting and so rely on the garbage collector to
    free everything, not just cyclic garbage."""
    if not CPYTHON:
        yield
        return
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def literal_lines(text, keep_newlines=False, yield_next_line_is_real=False):
    """Iterate over the literal code lines in text."""
    prev_content = None
    for line in text.splitlines(True):
        real_line = line.endswith(("\n", "\r"))
        if real_line:
            if not keep_newlines:
                line = line[:-2] if line.endswith("\r\n") else line[:-1]
        elif not yield_next_line_is_real:
            if prev_content is None:
                prev_content = ""
            prev_content += line
        if yield_next_line_is_real:
            yield real_line, line
        elif real_line:
            if prev_content is not None:
                line = prev_content + line
                prev_content = None
            yield line
    if prev_content is not None:
        yield prev_content


def normalize_newlines(text):
    """Normalize all newlines in text to \\n."""
    norm_text = text.replace(non_syntactic_newline, "\n").replace("\r", "\n")
    assert len(norm_text) == len(text), "failed to normalize newlines"
    return norm_text


def split_lines(text, keep_newlines=False):
    """Version of text.splitlines that only splits lines where Python (and thus Coconut's line numbers) does, and so not at
    the other characters that str.splitlines splits lines at, such as form feeds and the separators U+2028 and U+0085."""
    if keep_newlines:
        return re.findall(r"[^\r\n]*(?:\r\n?|\n)|[^\r\n]+", text)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines[-1]:
        lines.pop()
    return lines


def native_filename(filename):
    """Convert the given filename to a native string (bytes on Python 2), as code objects and sys.path need."""
    if PY2 and not isinstance(filename, py_bytes):
        return filename.encode(sys.getfilesystemencoding() or "utf-8")
    return filename


def get_encoding(fileobj):
    """Get encoding of a file."""
    # sometimes fileobj.encoding is undefined, but sometimes it is None; we need to handle both cases
    obj_encoding = getattr(fileobj, "encoding", None)
    return obj_encoding if obj_encoding is not None else default_encoding


def clean(inputline, rstrip=True, encoding_errors="replace"):
    """Clean and strip trailing newlines."""
    stdout_encoding = get_encoding(sys.stdout)
    inputline = str(inputline)
    if rstrip:
        inputline = inputline.rstrip("\n\r")
    return inputline.encode(stdout_encoding, encoding_errors).decode(stdout_encoding)


def displayable(inputstr, strip=True):
    """Make a string displayable with minimal loss of information."""
    out = clean(str(inputstr), False, encoding_errors="backslashreplace")
    if strip:
        out = out.strip()
    return out


def get_name(expr):
    """Get the name of an expression for displaying."""
    name = expr if isinstance(expr, str) else None
    if name is None:
        name = getattr(expr, "name", None)
    if name is None:
        name = displayable(expr)
    return name


@contextmanager
def noop_ctx():
    """A context manager that does nothing."""
    yield


def memoize(maxsize=None, *args, **kwargs):
    """Decorator that memoizes a function, preventing it from being recomputed
    if it is called multiple times with the same arguments."""
    assert maxsize is None or isinstance(maxsize, int), maxsize
    if lru_cache is None:
        return lambda func: func
    else:
        return lru_cache(maxsize, *args, **kwargs)


def memoize_with_exceptions(*memo_args, **memo_kwargs):
    """Decorator that works like memoize but also memoizes exceptions."""
    def memoizer(func):
        @memoize(*memo_args, **memo_kwargs)
        def memoized_safe_func(*args, **kwargs):
            res = exc = None
            try:
                res = func(*args, **kwargs)
            except Exception as exc:
                return res, exc
            else:
                return res, exc

        def memoized_func(*args, **kwargs):
            res, exc = memoized_safe_func(*args, **kwargs)
            if exc is not None:
                raise exc
            return res
        return memoized_func
    return memoizer


class keydefaultdict(defaultdict, object):
    """Version of defaultdict that calls the factory with the key."""
    __slots__ = ()

    def __missing__(self, key):
        self[key] = self.default_factory(key)
        return self[key]


class dictset(dict, object):
    """A set implemented using a dictionary to get ordering benefits."""
    __slots__ = ()

    def __init__(self, items=()):
        super(dictset, self).__init__((x, True) for x in items)

    def __bool__(self):
        return len(self) > 0  # fixes py2 issue

    def add(self, item):
        self[item] = True


class staledict(dict, pickleable_obj):
    """A dictionary that keeps track of staleness.

    Initial elements are always marked as stale and pickling always prunes stale elements."""

    def __init__(self, *args, **kwargs):
        super(staledict, self).__init__(*args, **kwargs)
        self.alive = set()

    def __getitem__(self, key):
        self.alive.add(key)
        return super(staledict, self).__getitem__(key)

    def __setitem__(self, key, value):
        self.alive.add(key)
        super(staledict, self).__setitem__(key, value)

    def prune_stale(self):
        """Remove all stale keys."""
        for key in set(self.keys()) - self.alive:
            del self[key]

    def __reduce__(self):
        self.prune_stale()
        return (self.__class__, (dict(self),))

    def update(self, other):
        """Update with a dict or staledict."""
        if isinstance(other, staledict):
            new_alive = self.alive | other.alive
            super(staledict, self).update(other)
            self.alive = new_alive
        else:
            super(staledict, self).update(other)


def assert_remove_prefix(inputstr, prefix, allow_no_prefix=False):
    """Remove prefix asserting that inputstr starts with it."""
    if not allow_no_prefix:
        assert inputstr.startswith(prefix), inputstr
    elif not inputstr.startswith(prefix):
        return inputstr
    return inputstr[len(prefix):]


remove_prefix = partial(assert_remove_prefix, allow_no_prefix=True)


def assert_remove_suffix(inputstr, suffix, allow_no_suffix=False):
    """Remove prefix asserting that inputstr starts with it."""
    assert suffix, suffix
    if not allow_no_suffix:
        assert inputstr.endswith(suffix), inputstr
    elif not inputstr.endswith(suffix):
        return inputstr
    return inputstr[:-len(suffix)]


remove_suffix = partial(assert_remove_suffix, allow_no_suffix=True)


def relative_path(path, start=os.curdir):
    """Get the path to path from the directory start, or path's absolute path if there isn't one (on Windows, there's no relative
    path from one drive to another)."""
    try:
        rel_path = os.path.relpath(path, start)
    except ValueError:
        rel_path = None
    if rel_path is None or rel_path.split(os.path.sep)[0] == os.path.pardir:
        # (path could still be in start if one of them goes through a link or, on Windows, another name for the same directory,
        #  such as RUNNER~1, which is what os.getcwd() gives if that's what it was changed to)
        try:
            real_rel_path = os.path.relpath(os.path.realpath(path), os.path.realpath(start))
        except ValueError:
            pass
        else:
            if real_rel_path.split(os.path.sep)[0] != os.path.pardir:
                return real_rel_path
    return os.path.abspath(path) if rel_path is None else rel_path


def ensure_dir(dirpath, logger=None, required=False):
    """Ensure that a directory exists, raising an error if it can't be made only if it's required."""
    if not os.path.exists(dirpath):
        try:
            os.makedirs(dirpath)
        except OSError:
            # (another process could have made it at the same time)
            if required and not os.path.isdir(dirpath):
                raise
            if logger is not None:
                logger.log_exc()
            return False
        ignore_cache_dir_of(dirpath)
    return True


def ignore_cache_dir_of(dirpath):
    """If the given directory is __coconut_cache__ or in one, have Git (and what follows its .gitignore files, such as Ruff) ignore it,
    as MyPy and pytest do for their caches."""
    while os.path.basename(dirpath) != coconut_cache_dir:
        parent = os.path.dirname(dirpath)
        if parent == dirpath:
            return
        dirpath = parent
    gitignore_path = os.path.join(dirpath, ".gitignore")
    if not os.path.lexists(gitignore_path):
        try:
            with open(gitignore_path, "w") as gitignore_file:
                gitignore_file.write("*\n")
        except (OSError, IOError):
            # (it's only a convenience)
            pass


def get_file_size(path):
    """Get the size of the given file in bytes, or 0 if there's no such file."""
    try:
        return os.path.getsize(path)
    except (OSError, IOError):
        return 0


def can_write_to(dirpath):
    """Whether we can write files to the given directory, which doesn't have to exist yet."""
    while not os.path.isdir(dirpath):
        parent = os.path.dirname(dirpath)
        if parent == dirpath or os.path.lexists(dirpath):
            return False
        dirpath = parent
    if not os.access(dirpath, os.W_OK):
        return False
    if WINDOWS:
        # (where os.access doesn't know about permissions)
        import tempfile
        try:
            with tempfile.TemporaryFile(dir=dirpath):
                pass
        except (OSError, IOError):
            return False
    return True


def is_private_dir(dirpath, other_owners=()):
    """Whether the given path is a directory, rather than a link to one, that only we (or other_owners, as user IDs) can write to."""
    try:
        dir_stat = os.lstat(dirpath)
    except OSError:
        return False
    if not stat.S_ISDIR(dir_stat.st_mode):
        return False
    # (on Windows, what's in a user's own folders is private to begin with)
    return not hasattr(os, "getuid") or (dir_stat.st_uid == os.getuid() or dir_stat.st_uid in other_owners) and not dir_stat.st_mode & 0o022


def remove_dir_at_exit(dirpath):
    """Delete the given directory when this process (rather than one forked from it) exits."""
    import atexit
    pid = os.getpid()

    def remove_dir():
        if os.getpid() == pid:
            shutil.rmtree(dirpath, ignore_errors=True)
    atexit.register(remove_dir)


user_cache_dir = None  # (see get_user_cache_dir)


def get_user_cache_dir():
    """Get the directory for the compiled code that can't go next to its source, which nobody else can write to, since we run
    what's in it. If there can't be one that lasts, it's a temporary one for just this process."""
    global user_cache_dir
    if user_cache_dir is None:
        home = os.path.expanduser("~")
        if WINDOWS:
            caches_dir = os.getenv("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        elif sys.platform == "darwin":
            caches_dir = os.path.join(home, "Library", "Caches")
        else:
            caches_dir = os.getenv("XDG_CACHE_HOME") or os.path.join(home, ".cache")
        dirpath = os.path.join(caches_dir, *user_cache_subdirs)
        is_private = False
        # (it isn't if there's no home directory)
        if os.path.isabs(dirpath):
            try:
                for subdir in (os.path.dirname(dirpath), dirpath):
                    if not os.path.isdir(subdir):
                        os.makedirs(subdir, 0o700)
            except OSError:
                # (another process could have made it at the same time)
                pass
            is_private = is_private_dir(dirpath) and is_private_dir(os.path.dirname(dirpath)) and can_write_to(dirpath)
        if not is_private:
            import tempfile
            dirpath = tempfile.mkdtemp(prefix="coconut-")
            remove_dir_at_exit(dirpath)
        user_cache_dir = fixpath(dirpath)
    return user_cache_dir


# maps the directories that are used in place of ones that we can't write to to those (see get_cache_dir)
user_cache_sources = {}


def can_use_cache_in(source_dir):
    """Whether __coconut_cache__ in the given directory can be used to put compiled code in."""
    cache_dir = os.path.join(source_dir, coconut_cache_dir)
    if not can_write_to(cache_dir):
        return False
    # (in directories like /tmp, others can't change our code, but they could have made this)
    is_shared = os.path.isdir(source_dir) and os.stat(source_dir).st_mode & stat.S_ISVTX
    return not is_shared or not os.path.lexists(cache_dir) or is_private_dir(cache_dir)


def get_cache_dir(source_dir):
    """Get the directory to put compiled code from the given directory in, which is __coconut_cache__ in it if that can be used
    (see can_use_cache_in), or else __coconut_cache__ in a directory for it in the user's cache (see get_user_cache_dir)."""
    source_dir = fixpath(source_dir)
    if can_use_cache_in(source_dir):
        return os.path.join(source_dir, coconut_cache_dir)
    import hashlib
    path_hash = hashlib.sha256(native_filename(source_dir) if PY2 else os.fsencode(source_dir)).hexdigest()[:32]
    try:
        cache_parent = get_user_cache_dir()
    except (OSError, IOError):
        # (if there's nowhere that we can write to, whatever needs to can give the error for it)
        return os.path.join(source_dir, coconut_cache_dir)
    stand_in_dir = os.path.join(cache_parent, os.path.basename(source_dir)[:50] + "-" + path_hash)
    user_cache_sources[stand_in_dir] = source_dir
    return os.path.join(stand_in_dir, coconut_cache_dir)


def without_cache_dir(path):
    """Get where something in __coconut_cache__ would be if it weren't in there (as compiled code does for __file__)."""
    path = os.path.sep.join(component for component in path.split(os.path.sep) if component != coconut_cache_dir)
    for stand_in_dir, source_dir in user_cache_sources.items():
        if path == stand_in_dir or path.startswith(stand_in_dir + os.path.sep):
            return os.path.normpath(source_dir + path[len(stand_in_dir):])
    return path


def write_atomically(path, contents):
    """Write the given contents to the given text file such that anything else that opens it, such as another process that's
    importing it, always gets either all of the old contents or all of the new ones. Its line endings are always \\n, so that what
    gets compiled is the same on every platform."""
    import threading
    # (if it's a link, what it links to is what gets written to)
    real_path = os.path.realpath(path)
    # (json.dumps gives bytes on Python 2)
    contents = str(contents)
    if not os.path.exists(real_path) or os.path.isfile(real_path):
        temp_path = real_path + "." + str(os.getpid()) + "." + str(threading.current_thread().ident) + ".tmp"
        try:
            try:
                with univ_open(temp_path, "w", newline="\n") as opened:
                    opened.write(contents)
                if os.path.exists(real_path):
                    shutil.copymode(real_path, temp_path)
                # (Python 2 doesn't have os.replace, and its os.rename doesn't replace files on Windows)
                retry_if_in_use(lambda: getattr(os, "replace", os.rename)(temp_path, real_path), lambda: hasattr(os, "replace"))
            except BaseException:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise
        except (OSError, IOError):
            # (the directory might not be writable or, on Windows, something might still have the file open)
            pass
        else:
            return
    with univ_open(path, "w", newline="\n") as opened:
        opened.write(contents)


def compile_cached(source, filename, cache_path, dont_inherit=False):
    """Compile the given Python source (bytes or text) with the given filename, caching its bytecode at cache_path
    as Python does for the modules it imports (but checking the cache against the source's hash rather than a file's
    modification time, since Coconut can rewrite a file within the same second), so that big pieces of code (like
    Coconut's header) aren't compiled every time they're run. Requires Python 3.7+ (for hash-based .pyc files)."""
    import marshal
    import threading
    import importlib.util
    from coconut.terminal import logger  # hide to remove circular deps
    try:
        source_hash = importlib.util.source_hash(source if isinstance(source, bytes) else source.encode("utf-8"))
    except Exception:
        logger.log_exc()
        cache_path = source_hash = None
    if cache_path is not None:
        try:
            with open(cache_path, "rb") as opened:
                cached = opened.read()
        except (IOError, OSError):
            pass
        else:
            # hash-based .pyc files (PEP 552) are the magic number, then flags (with bit 0 set),
            #  then the source hash, then the marshaled code
            if (
                cached[:4] == importlib.util.MAGIC_NUMBER
                and int.from_bytes(cached[4:8], "little") & 0b1
                and cached[8:16] == source_hash
            ):
                try:
                    code = marshal.loads(cached[16:])
                    # (which is what tracebacks show, and which the hash doesn't cover)
                    if code.co_filename == filename:
                        return code
                except Exception:
                    logger.log_exc()
    code = compile(source, filename, "exec", dont_inherit=dont_inherit)
    if cache_path is not None and not sys.dont_write_bytecode:
        # (a temporary file unique to this thread, so that concurrent writers can't see each other's partial files)
        temp_path = cache_path + "." + str(os.getpid()) + "." + str(threading.get_ident()) + ".tmp"
        try:
            ensure_dir(os.path.dirname(cache_path))
            with open(temp_path, "wb") as opened:
                # flags 0b11 are hash-based (0b1) and checked against the source (0b10)
                opened.write(importlib.util.MAGIC_NUMBER + (0b11).to_bytes(4, "little") + source_hash + marshal.dumps(code))
            os.replace(temp_path, cache_path)
        except Exception:  # (not just OSError, in case the interpreter can't marshal code objects)
            logger.log_exc()
            try:
                os.remove(temp_path)
            except OSError:
                pass
    return code


def compile_string_cached(code, cache_name):
    """Compile the given code as compile(code, header_code_filename, "exec") would in any of Coconut's own modules
    (which all have the same __future__ imports as this one), but on Python 3.7+ caching its bytecode in Coconut's
    __pycache__ under cache_name (see compile_cached), for big pieces of code that are run over and over, like the
    headers the interpreter and coconut.__coconut__ run (which take about as long to compile as everything else that
    has to happen before the interpreter's first prompt)."""
    if PY37:
        import importlib.util
        try:
            cache_path = importlib.util.cache_from_source(os.path.join(os.path.dirname(os.path.abspath(__file__)), cache_name))
        except Exception:
            from coconut.terminal import logger  # hide to remove circular deps
            logger.log_exc()
            cache_path = None
        return compile_cached(code, header_code_filename, cache_path)
    return compile(code, header_code_filename, "exec")


def split_trailing_whitespace(inputstr):
    """Split trailing whitespace."""
    basestr = inputstr.rstrip()
    whitespace = inputstr[len(basestr):]
    assert basestr + whitespace == inputstr, "invalid whitespace split: " + repr(inputstr)
    return basestr, whitespace


def replace_all(inputstr, all_to_replace, replace_to):
    """Replace everything in all_to_replace with replace_to in inputstr."""
    for to_replace in all_to_replace:
        inputstr = inputstr.replace(to_replace, replace_to)
    return inputstr


def highlight(code, force=False):
    """Attempt to highlight Coconut code for the terminal."""
    from coconut.terminal import logger  # hide to remove circular deps
    if force or logger.enable_colors(sys.stdout) and logger.enable_colors(sys.stderr):
        try:
            from coconut.highlighter import highlight_coconut_for_terminal
        except ImportError:
            logger.log_exc()
        else:
            code_base, code_white = split_trailing_whitespace(code)
            return highlight_coconut_for_terminal(code_base).rstrip() + code_white
    return code


# -----------------------------------------------------------------------------------------------------------------------
# VERSIONING:
# -----------------------------------------------------------------------------------------------------------------------


get_target_info = _get_target_info


def ver_tuple_to_str(req_ver):
    """Converts a requirement version tuple into a version string."""
    return ".".join(str(x) for x in req_ver)


def ver_str_to_tuple(ver_str):
    """Convert a version string into a version tuple."""
    out = []
    for x in ver_str.split("."):
        try:
            x = int(x)
        except ValueError:
            pass
        out.append(x)
    return tuple(out)


def get_next_version(req_ver, point_to_increment=-1):
    """Get the next version after the given version."""
    return req_ver[:point_to_increment] + (req_ver[point_to_increment] + 1,)


def get_displayable_target(target):
    """Get a displayable version of the target."""
    try:
        return ver_tuple_to_str(get_target_info(target))
    except ValueError:
        return target


# -----------------------------------------------------------------------------------------------------------------------
# JUPYTER KERNEL INSTALL:
# -----------------------------------------------------------------------------------------------------------------------


def get_kernel_data_files(argv):
    """Given sys.argv, write the custom kernel file and return data_files."""
    if any(arg.startswith(setuptools_distribution_names) for arg in argv):
        executable = "python"
    else:
        executable = sys.executable
    install_custom_kernel(executable)
    return [
        (
            icoconut_custom_kernel_install_loc,
            [icoconut_custom_kernel_file_loc],
        ),
    ]


def install_custom_kernel(executable=None, logger=None):
    """Force install the custom kernel."""
    kernel_source = os.path.join(icoconut_custom_kernel_dir, "kernel.json")
    kernel_dest = fixpath(os.path.join(sys.exec_prefix, icoconut_custom_kernel_install_loc))
    try:
        make_custom_kernel(executable)
        ensure_dir(kernel_dest)
        shutil.copy(kernel_source, kernel_dest)
    except OSError:
        existing_kernel = os.path.join(kernel_dest, "kernel.json")
        if os.path.exists(existing_kernel):
            if logger is not None:
                logger.log_exc()
            errmsg = "Failed to update Coconut Jupyter kernel installation; the 'coconut' kernel might not work properly as a result"
        else:
            if logger is None:
                traceback.print_exc()
            else:
                logger.print_exc()
            errmsg = "Coconut Jupyter kernel installation failed due to above error"
        if WINDOWS:
            errmsg += " (try again from a shell that is run as administrator)"
        else:
            errmsg += " (try again with 'sudo')"
        errmsg += "."
        if logger is None:
            warn(errmsg)
        else:
            logger.warn(errmsg)
        return None
    else:
        return kernel_dest


def python_module_argv(python, module, python_args=()):
    """Get the argv that runs the given module with the given Python like "python -m <module>" would,
    except without putting the current directory on sys.path, so that a module in the current
    directory can't be imported instead of the right one."""
    return [python] + list(python_args) + ["-c", python_module_launch_code_template.format(module=module)]


def get_kernel_argv(executable):
    """Get the argv that launches the Coconut Jupyter kernel with the given Python executable
    (which Jupyter runs in the notebook's directory, so it must not be on sys.path)."""
    return python_module_argv(executable, "coconut.icoconut") + ["-f", "{connection_file}"]


def can_debug_kernel(executable):
    """Get whether the Coconut Jupyter kernel should have a debugger with the given Python executable, which it does if ipykernel
    does: ipykernel 6+ has one that uses debugpy."""
    if executable != sys.executable:
        # (there's no telling what that will be, but everything that ipykernel 6+ supports should have debugpy, since it requires it)
        return executable != "python2"
    if not CPYTHON:
        return False
    try:
        import debugpy  # NOQA
        from ipykernel import version_info
    except Exception:  # (older versions of debugpy can fail to be imported on newer versions of Python)
        return False
    return version_info[0] >= 6


def get_kernel_dict(executable, display_name):
    """Get the contents of the kernel.json that launches the Coconut Jupyter kernel with the given Python executable."""
    return {
        "argv": get_kernel_argv(executable),
        "display_name": display_name,
        "language": "coconut",
        # JupyterLab only shows its debugger for kernels with this
        "metadata": {"debugger": can_debug_kernel(executable)},
        # debugpy would otherwise warn that it can't debug the parts of the standard library that are built into Python
        "env": {"PYDEVD_DISABLE_FILE_VALIDATION": "1"},
    }


def update_old_kernel_file(kernel_file):
    """If the given kernel.json is for the Coconut kernel, but launches it with "python -m coconut.icoconut"
    (which lets a coconut package in the notebook's directory run instead) or doesn't say whether it has a debugger,
    rewrite it to be like get_kernel_dict instead. Returns whether it was rewritten."""
    try:
        with univ_open(kernel_file, "r") as opened:
            kernel_dict = json.load(opened)
        argv = kernel_dict["argv"]
    except (IOError, OSError, ValueError, KeyError, TypeError):
        return False
    if not isinstance(argv, list) or len(argv) < 3:
        return False
    new_kernel_dict = get_kernel_dict(argv[0], kernel_dict.get("display_name"))
    new_launch_args = new_kernel_dict["argv"][1:3]
    if argv[1:3] not in (["-m", "coconut.icoconut"], new_launch_args):
        return False
    old_kernel_dict = kernel_dict.copy()
    kernel_dict["argv"] = argv[:1] + new_launch_args + argv[3:]
    for key in ("metadata", "env"):
        kernel_dict[key] = dict(new_kernel_dict[key], **(kernel_dict.get(key) or {}))
    if kernel_dict == old_kernel_dict:
        return False
    with univ_open(kernel_file, "wb") as opened:
        opened.write(json.dumps(kernel_dict, indent=1).encode(encoding=default_encoding))
    return True


def make_custom_kernel(executable=None):
    """Write custom kernel file and return its directory."""
    if executable is None:
        executable = sys.executable
    kernel_dict = get_kernel_dict(executable, "Coconut")
    if os.path.exists(icoconut_custom_kernel_dir):
        shutil.rmtree(icoconut_custom_kernel_dir)
    os.mkdir(icoconut_custom_kernel_dir)
    with univ_open(os.path.join(icoconut_custom_kernel_dir, "kernel.json"), "wb") as kernel_file:
        raw_json = json.dumps(kernel_dict, indent=1)
        kernel_file.write(raw_json.encode(encoding=default_encoding))
    return icoconut_custom_kernel_dir
