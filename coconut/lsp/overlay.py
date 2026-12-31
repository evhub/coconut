#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: A compiled mirror of the workspace, so that jedi can follow imports of other Coconut modules.

jedi only understands Python files, so an `import helpers` of a `helpers.coco` that hasn't been
compiled to `helpers.py` would be invisible to it. For each document, the modules it imports
(transitively, up to a limit) are compiled into a mirror directory tree, next to copies of the
real `.py` files in the same directories, and jedi analyzes the document as if it lived in the
mirror. Locations jedi reports inside the mirror are mapped back to the real files.

What's in the mirror is kept for the next time that the server is started, and what's in it for files and
workspaces that are gone, or that haven't been used for a while, is removed. Several servers can use it at once.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import atexit
import filecmp
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time

from coconut.constants import WINDOWS
from coconut.lsp.compiler import compile_options
from coconut.lsp.symbols import COCONUT_EXTENSIONS
from coconut.lsp.uris import source_encoding

MAX_MODULES = 40
MAX_DEPTH = 2

# in each workspace's directory in the mirror, what says where that workspace is, whose modification time is when it was last used
ROOT_FILE = ".coconut-workspace"
# how long to keep the directories of workspaces that aren't used, and how often to note that one is (in seconds)
MAX_UNUSED_TIME = 30 * 24 * 60 * 60
NOTE_USE_EVERY = 24 * 60 * 60
# files that are being written are only left over from a server that was stopped after this long
MAX_WRITE_TIME = 60 * 60
# files are only taken for ones that nothing needs after this long, since what isn't saved, such as a new notebook, can also be there
#  while a type checker is checking it
MAX_MISSING_TIME = 24 * 60 * 60

# (of the mirror's directory, if there's nowhere to keep it)
TEMP_DIR_PREFIX = "coconut-ls-"
MIRROR_DIR_RE = re.compile(r".*-[0-9a-f]{12}$", re.S)
TEMP_SUFFIX = ".tmp"
# (on the last line of what's compiled into the mirror)
KEY_PREFIX = "# coconut-language-server: "

IMPORT_RE = re.compile(r"^[ \t]*import[ \t]+([^\n#;]+)", re.MULTILINE)
FROM_IMPORT_RE = re.compile(r"^[ \t]*from[ \t]+(\.*[\w.]*)[ \t]+import[ \t]+\(?([^\n#;)]+)", re.MULTILINE)


def _private_dir_ok(path):
    """Whether path is a real (non-symlink) directory owned by us and not writable by others."""
    try:
        if os.path.islink(path) or not os.path.isdir(path):
            return False
        if hasattr(os, "getuid"):
            st = os.stat(path)
            if st.st_uid != os.getuid() or st.st_mode & 0o022:
                return False
        return True
    except OSError:
        return False


def default_base_dir():
    """A private per-user cache directory for the mirror (never a predictable shared /tmp path)."""
    home = os.path.expanduser("~")
    if os.name == "nt":
        cache = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    elif sys.platform == "darwin":
        cache = os.path.join(home, "Library", "Caches")
    else:
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
    parent = os.path.join(cache, "coconut-language-server")
    path = os.path.join(parent, "mirror")
    try:
        if os.path.isabs(path):  # (it isn't if there's no home directory)
            # (the mode only applies to the last directory, and without it, the usual umask of some systems makes the parent writable by the group)
            os.makedirs(parent, mode=0o700, exist_ok=True)
            if hasattr(os, "getuid") and not os.path.islink(parent) and os.stat(parent).st_uid == os.getuid():
                os.chmod(parent, 0o700)
            os.makedirs(path, mode=0o700, exist_ok=True)
            if _private_dir_ok(path) and _private_dir_ok(parent):
                return path
    except OSError:
        pass
    return tempfile.mkdtemp(prefix=TEMP_DIR_PREFIX)


def compiler_key():
    """What compiled code depends on other than the source and the settings."""
    # (without importing the compiler, which takes a lot of memory)
    directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    changed = 0
    # (the version stays the same while Coconut itself is being worked on)
    for part in (directory, os.path.join(directory, "compiler"), os.path.join(directory, "compiler", "templates")):
        try:
            changed = max([changed] + [os.stat(os.path.join(part, name)).st_mtime for name in os.listdir(part) if name.endswith((".py", ".py_template"))])
        except OSError:
            pass
    return [VERSION_STR, sys.version, directory, changed]


def imported_modules(text):
    """Yield (module, names) for each import statement in Coconut/Python source."""
    for m in IMPORT_RE.finditer(text):
        for part in m.group(1).split(","):
            name = part.strip().split(" as ")[0].strip()
            if re.match(r"^[\w.]+$", name):
                yield name, ()
    for m in FROM_IMPORT_RE.finditer(text):
        names = tuple(p.strip().split(" as ")[0].strip() for p in m.group(2).split(",") if p.strip())
        yield m.group(1), names


def import_dirs(path, roots):
    """The directories in the workspace that the file at path can import from, other than its own: the workspace's folders, and the folder
    of the project that the file is in, each with any src folder in it."""
    # (not at the top, since the server has to be able to say why Coconut couldn't be imported)
    from coconut.project_config import find_project_import_dirs
    dirs = []
    for root in roots:
        root = os.path.abspath(root)
        src_dir = os.path.join(root, "src")
        in_root = [found for found in find_project_import_dirs(path) if found.startswith(root.rstrip(os.sep) + os.sep)]
        for found in [root] + ([src_dir] if os.path.isdir(src_dir) else []) + in_root:
            if found not in dirs:
                dirs.append(found)
    return dirs


def resolve_module(module, from_path, dirs):
    """Find the source file (.coco or .py) for an import like '.mod' or 'pkg.mod' from from_path.

    Returns a path or None. Only searches the importing file's directory (for relative or
    script-local imports) and the given directories (see import_dirs)."""
    dots = len(module) - len(module.lstrip("."))
    parts = [p for p in module.lstrip(".").split(".") if p]
    if dots:
        base = os.path.dirname(os.path.abspath(from_path))
        for _ in range(dots - 1):
            base = os.path.dirname(base)
        bases = [base]
    else:
        bases = [os.path.dirname(os.path.abspath(from_path))] + list(dirs)
    for base in bases:
        target = os.path.join(base, *parts) if parts else base
        for ext in COCONUT_EXTENSIONS + (".py",):
            if parts and os.path.isfile(target + ext):
                return target + ext
        for ext in COCONUT_EXTENSIONS + (".py",):
            init = os.path.join(target, "__init__" + ext)
            if os.path.isfile(init):
                return init
    return None


class Overlay(object):

    def __init__(self, compile_func, base_dir=None, get_settings=None):
        """compile_func(text) -> compiled Python (with line-number comments) or None. get_settings() -> the settings that it uses, if
        what it compiled when the server last ran can be used again."""
        self.compile_func = compile_func
        self.get_settings = get_settings
        self.base_dir = base_dir or default_base_dir()
        if base_dir is None and os.path.basename(self.base_dir).startswith(TEMP_DIR_PREFIX):
            atexit.register(shutil.rmtree, self.base_dir, ignore_errors=True)
        self.compiler_key = None
        self.noted = {}  # directory of a workspace in the mirror -> when it was last noted that it's being used
        self.lock = threading.RLock()
        self.compiled = {}  # mirror .py path -> (real .coco path, source mtime)
        self.copied = {}  # mirror .py path -> (real .py path, mtime)

    # ------------------------------------------------------------------ paths

    @staticmethod
    def root_for(path, roots):
        apath = os.path.abspath(path)
        best = None
        for root in roots:
            aroot = os.path.abspath(root)
            if apath == aroot or apath.startswith(aroot.rstrip(os.sep) + os.sep):
                if best is None or len(aroot) > len(best):
                    best = aroot
        return best or os.path.dirname(apath)

    def mirror_root(self, root):
        digest = hashlib.sha1(os.path.abspath(root).encode("utf-8")).hexdigest()[:12]
        return os.path.join(self.base_dir, os.path.basename(root.rstrip(os.sep)) + "-" + digest)

    def mirror_path(self, real_path, roots):
        """The mirror location of a real file (Coconut files map to .py)."""
        root = self.root_for(real_path, roots)
        rel = os.path.relpath(os.path.abspath(real_path), root)
        base, ext = os.path.splitext(rel)
        if ext in COCONUT_EXTENSIONS:
            rel = base + ".py"
        if WINDOWS:
            # (code that isn't in any file, such as <code>.coco, still needs a name that a file can have)
            rel = re.sub(r'[<>:"|?*]', "_", rel)
        return os.path.join(self.mirror_root(root), rel)

    def script_path(self, doc_path, roots):
        return self.mirror_path(doc_path, roots)

    def import_dirs(self, path, roots):
        """Get (the directories in the mirror, the directories that those are for) that the file at path can import from in its own
        workspace folder (see import_dirs)."""
        root = self.root_for(path, roots)
        dirs = import_dirs(path, [root])
        return [os.path.normpath(os.path.join(self.mirror_root(root), os.path.relpath(directory, root))) for directory in dirs], dirs

    def to_real(self, path):
        """Map a path in the mirror back to (real_path, from_coconut); (path, False) if not mirrored.

        Deliberately lock-free (single dict lookups are atomic), so requests never wait on prepare()."""
        apath = os.path.abspath(path)
        compiled = self.compiled.get(apath)
        if compiled is not None:
            return compiled[0], True
        copied = self.copied.get(apath)
        if copied is not None:
            return copied[0], False
        return path, False

    def is_mirror_path(self, path):
        return os.path.abspath(path).startswith(os.path.abspath(self.base_dir) + os.sep)

    # ------------------------------------------------------------------ building

    def prepare(self, doc_path, doc_text, roots):
        """Make the modules imported by a document (transitively) available in the mirror."""
        with self.lock:
            self.note_use(self.root_for(doc_path, roots))
            seen = set()
            queue = [(doc_path, doc_text, 0)]
            dirs = {os.path.dirname(os.path.abspath(doc_path))}
            while queue and len(seen) < MAX_MODULES:
                path, text, depth = queue.pop(0)
                bases = import_dirs(path, roots)
                for module, names in imported_modules(text):
                    candidates = [module] + [
                        (module + "." if module.strip(".") else module) + n for n in names if re.match(r"^\w+$", n)
                    ]
                    for cand in candidates:
                        target = resolve_module(cand, path, bases)
                        if target is None or target in seen or os.path.abspath(target) == os.path.abspath(doc_path):
                            continue
                        seen.add(target)
                        dirs.update(self._package_dirs(target, roots))
                        if target.endswith(COCONUT_EXTENSIONS):
                            self._compile_into_mirror(target, roots)
                            if depth + 1 < MAX_DEPTH:
                                try:
                                    with open(target, encoding=source_encoding(target)) as f:
                                        queue.append((target, f.read(), depth + 1))
                                except (OSError, UnicodeDecodeError):
                                    pass
            for d in dirs:
                self._mirror_directory(d, roots)

    def _package_dirs(self, target, roots):
        """The directory of target and its parent package directories within its root."""
        root = self.root_for(target, roots)
        d = os.path.dirname(os.path.abspath(target))
        out = []
        while True:
            out.append(d)
            if d == root or len(d) <= len(root):
                break
            d = os.path.dirname(d)
        return out

    def _compile_into_mirror(self, real, roots):
        mirror = self.mirror_path(real, roots)
        try:
            mtime = os.path.getmtime(real)
        except OSError:
            return
        cached = self.compiled.get(mirror)
        if cached is not None and cached[1] == mtime and os.path.exists(mirror):
            return
        try:
            with open(real, encoding=source_encoding(real)) as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            return
        key = self._key(text)
        if key is None or self._last_line(mirror) != KEY_PREFIX + key:
            try:
                compiled = self.compile_func(text)
            except Exception:
                compiled = None
            if compiled is not None and key is not None:
                compiled += ("" if compiled.endswith("\n") else "\n") + KEY_PREFIX + key + "\n"
            # keep a stale version rather than nothing; otherwise expose at least the definitions
            if compiled is not None or not os.path.exists(mirror):
                try:
                    self._write(mirror, compiled or "")
                except OSError:
                    # (another process could be reading it on Windows, so the next time that it's needed, this tries again)
                    return
        self.compiled[mirror] = (real, mtime)

    def _key(self, text):
        """What says which source, settings, and version of Coconut something in the mirror was compiled with (or None)."""
        if self.get_settings is None:
            return None
        if self.compiler_key is None:
            self.compiler_key = compiler_key()
        return hashlib.sha1(json.dumps([self.compiler_key, compile_options(self.get_settings()), text]).encode("utf-8")).hexdigest()

    @staticmethod
    def _last_line(path):
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 200))
                return f.read().decode("utf-8", "replace").rstrip("\r\n").split("\n")[-1]
        except OSError:
            return None

    def _mirror_directory(self, real_dir, roots):
        """Copy the real .py files of a directory into the mirror (skipping compiled outputs of .coco files)."""
        try:
            names = os.listdir(real_dir)
        except OSError:
            return
        for name in names:
            base, ext = os.path.splitext(name)
            if ext != ".py":
                continue
            if any(os.path.exists(os.path.join(real_dir, base + e)) for e in COCONUT_EXTENSIONS):
                continue  # compiled from a .coco file; the mirror holds a fresh compile instead
            real = os.path.join(real_dir, name)
            mirror = self.mirror_path(real, roots)
            try:
                mtime = os.path.getmtime(real)
            except OSError:
                continue
            cached = self.copied.get(mirror)
            if cached is not None and cached[1] == mtime and os.path.exists(mirror):
                continue
            try:
                # (leaving what's the same alone, since jedi parses files again whenever they're written)
                if not os.path.isfile(mirror) or not filecmp.cmp(real, mirror, shallow=False):
                    os.makedirs(os.path.dirname(mirror), exist_ok=True)
                    tmp = self._temp_path(mirror)
                    shutil.copyfile(real, tmp)
                    self._move(tmp, mirror)
            except OSError:
                continue
            self.copied[mirror] = (real, mtime)

    @staticmethod
    def _temp_path(path):
        # (other servers can be writing the same file)
        return path + "." + str(os.getpid()) + TEMP_SUFFIX

    def _write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = self._temp_path(path)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        self._move(tmp, path)

    @staticmethod
    def _move(tmp, path):
        """Move a temporary file to path, or delete it if that's not possible, as when another process is reading path on Windows."""
        try:
            os.replace(tmp, path)
        except OSError:
            os.remove(tmp)
            raise

    # ------------------------------------------------------------------ cleaning up

    def note_use(self, root):
        """Note where the workspace that a directory in the mirror is for is, and that it's being used."""
        directory = self.mirror_root(root)
        now = time.time()
        if now - self.noted.get(directory, 0) < NOTE_USE_EVERY and os.path.isdir(directory):
            return
        try:
            self._write(os.path.join(directory, ROOT_FILE), root)
        except (OSError, UnicodeError):
            return
        self.noted[directory] = now

    def clean_up(self, should_stop=lambda: False):
        """Remove what's in the mirror for workspaces that are gone or haven't been used for a while, and for files that are gone from the
        others. Whatever another server turns out to still need is just made again."""
        try:
            names = sorted(os.listdir(self.base_dir))
        except OSError:
            return
        for name in names:
            directory = os.path.join(self.base_dir, name)
            if should_stop():
                return
            # (nothing else in there, such as MyPy's cache, is for a single workspace)
            if not MIRROR_DIR_RE.match(name) or os.path.islink(directory) or not os.path.isdir(directory):
                continue
            root, used = self._workspace_of(directory)
            if time.time() - used > MAX_UNUSED_TIME or root is not None and not os.path.isdir(root):
                shutil.rmtree(directory, ignore_errors=True)
            elif root is not None:
                self._clean_directory(directory, root, should_stop)

    def _workspace_of(self, directory):
        """Get (the workspace that a directory in the mirror is for, or None if that isn't known, when it was last used)."""
        root_file = os.path.join(directory, ROOT_FILE)
        try:
            with open(root_file, encoding="utf-8") as f:
                root = f.read()
            # (it's also in the name of the directory, so nothing else that ends up in there is taken for one)
            if os.path.isabs(root) and self.mirror_root(root) == directory:
                return root, os.stat(root_file).st_mtime
        except (OSError, UnicodeError):
            pass
        try:
            return None, os.stat(directory).st_mtime
        except OSError:
            return None, time.time()

    @staticmethod
    def _clean_directory(directory, root, should_stop):
        """Remove the files in the mirror of a workspace that there's nothing in the workspace for anymore."""
        for dirpath, _, names in os.walk(directory, topdown=False):
            if should_stop():
                return
            real_dir = os.path.normpath(os.path.join(root, os.path.relpath(dirpath, directory)))
            for name in names:
                path = os.path.join(dirpath, name)
                base, ext = os.path.splitext(name)
                try:
                    age = time.time() - os.stat(path).st_mtime
                    if ext == TEMP_SUFFIX and age > MAX_WRITE_TIME or ext == ".py" and age > MAX_MISSING_TIME and not any(
                        os.path.exists(os.path.join(real_dir, base + real_ext)) for real_ext in COCONUT_EXTENSIONS + (".py",)
                    ):
                        os.remove(path)
                except OSError:
                    pass
            if dirpath != directory and not os.path.isdir(real_dir):
                try:
                    os.rmdir(dirpath)  # (which only removes it if there's nothing left in it)
                except OSError:
                    pass
