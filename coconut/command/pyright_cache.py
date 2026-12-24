#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Remembers what Pyright said about each file, so that --pyright only has to check files whose results could have changed.

Pyright's command line has no cache of its own. What it says about a file can depend on everything that the file imports,
directly or not, so each file's results are stored with a key: a hash of the file, of all of those files (see
ImportGraph.get_key), and of everything else that Pyright's results depend on (see PyrightCache.context). A file's results are
only used again while its key is still the same, so anything here that gets a dependency that isn't one only makes Pyright
check more than it has to, but missing one could hide an error.

Nothing that Pyright says about one file has the line numbers of another in it, so where things are in the files that a file
imports, and the comments in them that Pyright doesn't read, don't count (see get_tokens_hash).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import os
import re
import io
import ast
import json
import time
import uuid
import shutil
import hashlib
import tempfile
import tokenize
import subprocess
import warnings

from coconut.root import VERSION
from coconut.terminal import logger
from coconut.constants import (
    WINDOWS,
    default_encoding,
    pyright_cache_dir,
    pyright_cache_format,
    pyright_cache_days,
)
from coconut.util import (
    univ_open,
    ensure_dir,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# options that change where Pyright looks for imports in ways that ImportGraph doesn't know about
unsupported_config_options = (
    "extends",
    "executionEnvironments",
    "stubPath",
    "typeshedPath",
    "venv",
    "venvPath",
)

# environment variables that set the language of Pyright's messages
locale_env_vars = (
    "LC_ALL",
    "LC_MESSAGES",
    "LANG",
    "LANGUAGE",
    "VSCODE_NLS_CONFIG",
)

search_path_code = "import sys, json; json.dump([sys.prefix, sys.path], sys.stdout)"

# modules that Pyright looks up in every file, whether or not the file imports them
implicit_imports = (
    "__builtins__",
    "builtins",
    "collections",
    "types",
    "typing",
    "typing_extensions",
    "_typeshed._type_checker_internals",
)

source_exts = (".py", ".pyi")
other_module_exts = (".so", ".pyd", ".dylib", ".pyc")
module_exts = source_exts + other_module_exts
stub_package_suffix = "-stubs"

# how long after a file changes it could change again without a file system that only stores the time in seconds noticing
recent_seconds = 5

# (these find everything that could be an import in valid code for any version of Python, where statements can go on after a
#  backslash, and names can have non-ASCII characters in them, which have to be in the same set as the other characters, since
#  otherwise trying to match a long name in other ways could take forever)
import_keyword_regex = re.compile(r"\b(?:from|import)\b")
_space = r"(?:[ \t\f]|\\(?:\r\n|\r|\n))*"
_name_char = r"[^\x00-\x2f\x3a-\x40\x5b-\x5e\x60\x7b-\x7f]"
_dotted_name = _name_char + "+(?:" + _space + r"\." + _space + _name_char + "+)*"
name_regex = re.compile(_name_char + "+")
from_import_regex = re.compile(
    "from(?P<module>(?:" + _space + r"\.)*" + _space + "(?:" + _dotted_name + ")?)" + _space
    + "(?P<import>import)" + _space
    + r"(?:(?P<all>\*)|\((?P<group>(?:#[^\r\n]*|[^()#])*)|(?P<names>(?:" + _name_char + r"|[, \t\f]|\\(?:\r\n|\r|\n))*))"
)
import_regex = re.compile("import(?P<modules>(?:" + _name_char + r"|[., \t\f]|\\(?:\r\n|\r|\n))*)")
import_as_regex = re.compile(_space + "(?P<module>" + _dotted_name + ")")
not_in_module_regex = re.compile(r"[\s\\]+")
comment_regex = re.compile(r"#[^\r\n]*")

# matches a comment that Pyright could read (or that has something like one in it)
pyright_comment_regex = re.compile(r"(?:type|pyright)\s*:")
# matches the line number that Coconut puts at the end of a comment, if it couldn't be in a string in a type comment
comment_line_num_regex = re.compile(r"""^([^'"]*#)[0-9]+( \(line in Coconut source\))$""")


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

def get_hash(*args):
    """Get a hash of the given JSON-serializable objects."""
    return hashlib.sha256(json.dumps(args, sort_keys=True).encode(default_encoding)).hexdigest()


def get_contents_hash(contents):
    """Get a hash of what read_file got from a file."""
    return None if contents is None else hashlib.sha256(contents).hexdigest()


def starts_statement(code, ind):
    """Get whether a statement could start at the given index into the given Python code."""
    start = ind
    while start > 0 and code[start - 1] in " \t\f":
        start -= 1
    if start < ind and code.endswith("lazy", 0, start):
        return True
    return start == 0 or code[start - 1] in "\r\n;:\ufeff"


def find_possible_imports(code):
    """Get everything that the given valid Python code could import, including anything in a string that looks like it does. This
    works for any version of Python, and is much faster than parsing the code."""
    imports = set()
    import_of_from = None
    for keyword in import_keyword_regex.finditer(code):
        if keyword.start() == import_of_from or not starts_statement(code, keyword.start()):
            continue
        from_import = from_import_regex.match(code, keyword.start())
        if from_import:
            import_of_from = from_import.start("import")
            if from_import.group("all"):
                names = ["*"]
            else:
                names = name_regex.findall(comment_regex.sub("", from_import.group("group") or from_import.group("names") or ""))
            module = not_in_module_regex.sub("", from_import.group("module"))
            if module:
                imports.add(module + ":" + ",".join(sorted(set(names))))
            continue
        plain_import = import_regex.match(code, keyword.start())
        if plain_import:
            for import_as in plain_import.group("modules").split(","):
                module = import_as_regex.match(import_as)
                if module:
                    imports.add(not_in_module_regex.sub("", module.group("module")))
    return sorted(imports)


def get_imports(code):
    """Get everything that the given Python code imports, as "module" for import module, and "module:name1,name2" or "module:*"
    for from module import name1, name2 or *, or None if this version of Python can't parse the code."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            nodes = [ast.parse(code)]
    except Exception:
        return None
    # (Python changes some characters in names to others, but Pyright doesn't)
    imports = set(imported for imported in find_possible_imports(code) if any(ord(char) > 127 for char in imported))
    for node in nodes:
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add("." * node.level + (node.module or "") + ":" + ",".join(sorted(alias.name for alias in node.names)))
        else:
            nodes += [child for child in ast.iter_child_nodes(node) if not isinstance(child, ast.expr)]
    return sorted(imports)


def get_tokens_hash(code):
    """Get a hash of everything in the given Python code that what Pyright says about other files could depend on, which is its
    tokens, without where they are, and any comments that Pyright reads, or None if there's no way to be sure what that is. The
    code has to be valid in this version of Python, since otherwise something that looks like a comment might not be one."""
    # (Pyright counts a carriage return on its own as the end of a line, and so of a comment, but tokenize doesn't)
    if "\r" in code.replace("\r\n", "\n"):
        return None
    tokens = []
    # the comments and ends of lines that aren't the ends of statements since the last token
    skipped = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(code).readline):
            kind, text = token[:2]
            if kind == tokenize.COMMENT:
                skipped.append(comment_line_num_regex.sub(r"\1\2", text.rstrip()))
            elif kind == tokenize.NL:
                skipped.append("")
            else:
                # (Pyright only reads some comments when they're the first one after a token, so if it could read any of these,
                #  all of them count)
                if any(pyright_comment_regex.search(comment) for comment in skipped):
                    tokens.append(skipped)
                skipped = []
                tokens.append([kind, "" if kind == tokenize.NEWLINE else text])
    except Exception:
        return None
    return get_hash(tokens)


def get_search_paths(cwd):
    """Get the [sys.prefix, sys.path] of each Python that Pyright could get the environment to find imports in from."""
    search_paths = []
    seen = set()
    # (Pyright uses the first of these that works, or just python on Windows)
    for name in ("python",) if WINDOWS else ("python3", "python"):
        python = shutil.which(name)
        if python is None:
            continue
        # (what's in the environment depends on where Python is run from, as in a virtual environment)
        python_id = (os.path.dirname(python), os.path.realpath(python))
        if python_id in seen:
            continue
        seen.add(python_id)
        try:
            output = subprocess.check_output([python, "-c", search_path_code], cwd=cwd, stderr=subprocess.PIPE)
            prefix, sys_path = json.loads(output.decode(default_encoding))
        except (OSError, ValueError, subprocess.CalledProcessError):
            logger.log_exc()
        else:
            search_paths.append([prefix, [os.path.abspath(path) for path in sys_path if path]])
    return search_paths


def get_signature(path):
    """Get information about the given file that changes whenever its contents do (unless someone hides it on purpose, or it's
    changed twice in such a short time that the file system can't tell; see is_recent), or None if it isn't there."""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino]


def is_recent(signature):
    """Get whether a file with the given signature could still change again without its signature changing."""
    _, mtime, ctime, _ = signature
    return max(mtime, ctime) > (time.time() - recent_seconds) * 10**9


def read_file(path):
    """Get the contents of the given file, or None if it can't be read."""
    try:
        with open(path, "rb") as opened:
            return opened.read()
    except OSError:
        return None


def read_py_typed(folder):
    """Get the contents of the given folder's py.typed file, or None if it doesn't have one."""
    try:
        with univ_open(os.path.join(folder, "py.typed"), "r") as py_typed_file:
            return py_typed_file.read()
    except (OSError, ValueError):
        return None


def scan_folder(folder):
    """Get the names of everything in the given folder that could be a module or a package, separated by null characters, with a
    slash at the end of those that are folders."""
    try:
        with os.scandir(folder) as scanned:
            names = [entry.name + "/" if entry.is_dir() else entry.name for entry in scanned]
    except OSError:
        return ""
    return "\0".join(sorted(name for name in names if name.endswith(module_exts + ("/",))))


def get_modules(name):
    """Get the lowercase names of the modules that something with the given name (from scan_folder) could be."""
    # (lowercase since some file systems, and Pyright's check for native modules, ignore case)
    base, ext = os.path.splitext(name)
    if name.endswith("/"):
        modules = [name[:-1]]
        if name.endswith(stub_package_suffix + "/"):
            modules.append(name[:-len(stub_package_suffix + "/")])
    elif ext in source_exts:
        modules = [base]
    elif ext in other_module_exts:
        modules = [name.split(".")[0]]
    else:
        modules = []
    return [module.lower() for module in modules]


def get_folder_info(folder):
    """Get the signature of each file in the given folder, and the names of the other folders in it."""
    paths = [os.path.join(folder, name) for name in sorted(os.listdir(folder)) if name != "__pycache__"]
    return [[path, None if os.path.isdir(path) else get_signature(path)] for path in paths]


def get_pyright_install():
    """Get information that changes whenever the Python package for Pyright could run another version of Pyright than before, or
    None if there's no way to be sure, since that depends on what the latest version is."""
    import pyright
    if os.environ.get("PYRIGHT_PYTHON_FORCE_VERSION") == "latest" or os.environ.get("PYRIGHT_PYTHON_PYLANCE_VERSION"):
        return None
    return [
        # (this includes whether it comes with a version of Pyright)
        get_folder_info(os.path.dirname(os.path.abspath(pyright.__file__))),
        # what decides which version it uses, and where it keeps the versions that it doesn't come with
        sorted([var, val] for var, val in os.environ.items() if var.startswith("PYRIGHT_") or var == "XDG_CACHE_HOME"),
        os.path.expanduser("~"),
    ]


def get_pyright_script(result):
    """Get the path of the script that the given subprocess.CompletedProcess ran Pyright with, or None if there's no way to tell."""
    for arg in result.args if isinstance(result.args, (list, tuple)) else ():
        if os.path.basename(str(arg)) == "index.js":
            return os.path.abspath(str(arg))
    return None


def get_pyright_dist(script):
    """Get (the folder with the typeshed of the Pyright that the given script runs, information that changes whenever that Pyright
    does), or None if it's a version of Pyright that keeps it somewhere else."""
    dist_dir = os.path.join(os.path.dirname(script), "dist")
    typeshed_dir = os.path.join(dist_dir, "typeshed-fallback")
    if not os.path.isdir(os.path.join(typeshed_dir, "stdlib")):
        return None
    try:
        return typeshed_dir, [[script, get_signature(script)]] + get_folder_info(dist_dir)
    except OSError:
        logger.log_exc()
        return None


# -----------------------------------------------------------------------------------------------------------------------
# CLASSES:
# -----------------------------------------------------------------------------------------------------------------------

class ImportGraph(object):
    """Finds the files that what Pyright says about a file could depend on.

    Where several files could be what an import is for, such as a module in two of the folders that Pyright looks in, a stub
    file, or a package and a module with the same name, all of them count, along with where they are. So this doesn't have to
    pick between them the way that Pyright does, and a new file that Pyright would now use instead always counts too."""

    def __init__(self, roots, typeshed_dir, installed_dirs, file_infos, old_state=None, changed=()):
        # everything that this depends on other than what's in the files and folders that it looks at
        self.settings = [roots, typeshed_dir, list(installed_dirs)]
        # the folders that Pyright looks for every import in
        self.roots = roots
        # folders to only read files in when their signatures have changed, since there are too many files in them to always
        #  read, and they should only change when something is installed
        self.installed_dirs = installed_dirs
        # maps the path of each file that was read before to [its signature then, or None, hash, imports]
        self.old_file_infos = file_infos
        self.file_infos = {}
        # files that something else is writing to, so that there's no way to know which version of them Pyright saw
        self.changed = changed
        # the hash to use for those files, and for files that might import something that this doesn't know about, such as those
        #  with syntax errors, where Pyright skips over the errors in its own way; since it's always different, no results that
        #  depend on one of them are ever used again
        self.unknown = uuid.uuid4().hex
        # what every file and folder that this looked at was like when it did (see get_changed)
        self.signatures = {}
        self.scanned = {}
        self.py_typed = {}
        # which of the names in those folders this depends on: all of them in some, and in the rest, such as the ones that all
        #  imports are looked for in, only the modules with these names
        self.listed = set()
        self.looked_up = {"__init__"}
        self.listings = {}
        self.folder_facts = {}
        self.merged_folders = {}
        self.parents = {}
        self.resolved = {}
        self.folder_nodes = {}
        self.nodes = {}
        self.keys = {}
        # the keys of the installed files that only depend on other installed files
        self.installed_keys = {}
        if old_state is not None:
            self.use_old_keys(old_state)
        # maps the name of each top-level package that typeshed has third-party stubs for to where they are
        self.third_party_stubs = {}
        stubs_dir = os.path.join(typeshed_dir, "stubs")
        for distributions in self.list_folder(stubs_dir).values():
            for distribution, _ in distributions:
                for name in self.list_folder(distribution):
                    self.third_party_stubs.setdefault(name, []).append(distribution)
        # the names of the packages in the roots that have separate stub packages, which Pyright can merge the package with (and
        #  which get_used_names always counts)
        self.stub_packages = set(
            name[:-len(stub_package_suffix)]
            for root in roots
            for name in self.get_listing(root)
            if name.endswith(stub_package_suffix)
        )

    def get_signature(self, path):
        """Get the signature that the given file had when this first looked at it, or None if it wasn't there."""
        if path not in self.signatures:
            self.signatures[path] = get_signature(path)
        return self.signatures[path]

    def get_scanned(self, folder):
        """Get what scan_folder said when this first looked at the given folder."""
        if folder not in self.scanned:
            self.scanned[folder] = scan_folder(folder)
        return self.scanned[folder]

    def get_py_typed(self, folder):
        """Get what read_py_typed said when this first looked at the given folder."""
        if folder not in self.py_typed:
            self.py_typed[folder] = read_py_typed(folder)
        return self.py_typed[folder]

    def get_used_names(self, folder, names):
        """Get the part of what scan_folder says about the given folder that this depends on."""
        if folder in self.listed:
            return names
        return "\0".join(
            name for name in names.split("\0")
            if name.lower().endswith(stub_package_suffix + "/") or any(module in self.looked_up for module in get_modules(name))
        )

    def get_state(self):
        """Get what use_old_keys needs to be able to use the keys of installed files again."""
        used_names = dict((folder, self.get_used_names(folder, names)) for folder, names in self.scanned.items())
        return [self.settings, sorted(self.listed), sorted(self.looked_up), used_names, self.py_typed, self.installed_keys]

    def use_old_keys(self, old_state):
        """Use the keys of installed files from the last time, if everything that the graph that they're from looked at to get them
        is still the same. That's much faster than getting them again, since every file imports builtins, typing, and so on, which
        import most of what's installed."""
        settings, listed, looked_up, used_names, py_typed, installed_keys = old_state
        self.listed.update(listed)
        self.looked_up.update(looked_up)
        if (
            settings == self.settings
            # (the installed files that any of these depend on all have keys too)
            and all(self.is_old_signature(path) for path in installed_keys)
            # (these include all of the folders that something could be in that would be imported instead of what was)
            and all(self.get_used_names(folder, self.get_scanned(folder)) == names for folder, names in used_names.items())
            and all(self.get_py_typed(folder) == contents for folder, contents in py_typed.items())
        ):
            self.installed_keys.update(installed_keys)
            self.keys.update(installed_keys)
        else:
            # (so that get_state doesn't keep what doesn't matter anymore)
            self.signatures, self.scanned, self.py_typed = {}, {}, {}
            self.listed, self.looked_up = set(), {"__init__"}

    def is_old_signature(self, path):
        """Get whether the given installed file is the same as when its information was stored."""
        old_signature = self.old_file_infos.get(path, [None])[0]
        return old_signature is not None and self.get_signature(path) == old_signature

    def get_changed(self):
        """Get all of the files and folders that have changed since this looked at them, including files that something wrote the
        same contents to again, since they could have had something else in them in between. This can't tell if a new file was
        added and then removed again in between."""
        changed = set(path for path, signature in self.signatures.items() if get_signature(path) != signature)
        for folder, names in self.scanned.items():
            new_names = scan_folder(folder)
            if new_names != names and self.get_used_names(folder, new_names) != self.get_used_names(folder, names):
                changed.add(folder)
        changed.update(folder for folder, contents in self.py_typed.items() if read_py_typed(folder) != contents)
        for path, (signature, contents_hash, _, _) in self.file_infos.items():
            # (as in read_file_info, the signature isn't enough for these)
            if signature is None and path not in changed and get_contents_hash(read_file(path)) != contents_hash:
                changed.add(path)
        return changed

    def get_listing(self, folder):
        """Get a dictionary from the lowercase name of each module that could be in the given folder to the (path, whether it's a
        folder) of everything that could be it. Whatever uses this has to add to self.listed or self.looked_up."""
        listing = self.listings.get(folder)
        if listing is None:
            listing = self.listings[folder] = {}
            prefix = os.path.join(folder, "")
            for name in self.get_scanned(folder).split("\0"):
                for module in get_modules(name):
                    listing.setdefault(module, []).append((prefix + name.rstrip("/"), name.endswith("/")))
        return listing

    def list_folder(self, folder):
        """Get what get_listing says, for something that depends on everything in the given folder."""
        self.listed.add(folder)
        return self.get_listing(folder)

    def look_up(self, folder, module):
        """Get what get_listing says for just the module with the given name."""
        module = module.lower()
        if module not in self.looked_up:
            self.listed.add(folder)
        return self.get_listing(folder).get(module, ())

    def get_folder_facts(self, folder):
        """Get everything that Pyright's choice of what to import depends on about a folder that could be a package."""
        facts = self.folder_facts.get(folder)
        if facts is None:
            listing = self.list_folder(folder)
            has_modules = "__init__" in listing or any(
                not is_folder or self.look_up(path, "__init__")
                for entries in listing.values()
                for path, is_folder in entries
            )
            facts = self.folder_facts[folder] = json.dumps([folder, self.get_py_typed(folder), has_modules])
        return facts

    def find(self, folder, name, facts):
        """Get the source files and folders that the module with the given name in the given folder could be, adding what's there
        to facts."""
        files = []
        folders = []
        for path, is_folder in self.look_up(folder, name):
            if is_folder:
                folders.append(path)
                facts.add(self.get_folder_facts(path))
            else:
                facts.add(path)
                if path.endswith(source_exts):
                    files.append(path)
        # (Pyright never reads a source file with a stub file next to it)
        return [path for path in files if path + "i" not in files], folders

    def resolve(self, folder, parts, names):
        """Get (the files that importing the given names from the given module could read, what else the import depends on) if the
        module is looked for in the given folder. If names is None, it's import module."""
        deps = set()
        facts = set()
        folders = [folder]
        if not parts:
            deps.update(self.find(folder, "__init__", facts)[0])
        for i, part in enumerate(parts):
            files = []
            new_folders = []
            for parent in folders:
                found_files, found_folders = self.find(parent, part, facts)
                files += found_files
                new_folders += found_folders
            folders = new_folders
            for package in folders:
                files += self.find(package, "__init__", facts)[0]
            # (import a.b.c also imports a and a.b, but from a.b.c import d only needs to know where they are)
            if names is None or i == len(parts) - 1:
                deps.update(files)
        for package in folders if names is not None else ():
            for name in self.list_folder(package) if names == ["*"] else names:
                files, subfolders = self.find(package, name, facts)
                deps.update(files)
                for subfolder in subfolders:
                    deps.update(self.find(subfolder, "__init__", facts)[0])
        return deps, facts

    def resolve_all(self, folders, imported):
        """Same as resolve for an import from get_imports (that isn't a relative one), but looks in all of the given folders."""
        module, colon, names = imported.partition(":")
        parts = module.split(".")
        deps = set()
        facts = set()
        self.looked_up.add(parts[0].lower())
        for folder in folders:
            if self.look_up(folder, parts[0]):
                new_deps, new_facts = self.resolve(folder, parts, names.split(",") if colon else None)
                deps |= new_deps
                facts |= new_facts
        return deps, facts

    def resolve_in_roots(self, imported):
        """Same as resolve_all, but looks in all of the roots, and in typeshed."""
        if imported not in self.resolved:
            package = imported.partition(":")[0].split(".")[0].lower()
            self.resolved[imported] = self.resolve_all(self.roots + self.third_party_stubs.get(package, []), imported)
        return self.resolved[imported]

    def get_merged_folders(self, folder):
        """Get (the given folder and all of the folders that Pyright could merge it with, what else that depends on). Pyright acts
        like what's in a partial stub package is also in every folder in the roots with the name of the package it's for."""
        if folder not in self.merged_folders:
            folders = [folder]
            facts = set()
            for root in self.roots:
                if folder.startswith(os.path.join(root, "")):
                    parts = os.path.relpath(folder, root).split(os.sep)
                    package = parts[0]
                    if package.endswith(stub_package_suffix):
                        package = package[:-len(stub_package_suffix)]
                    if package.lower() in self.stub_packages:
                        self.looked_up.add(package.lower())
                        for other_root in self.roots:
                            for path, is_folder in self.look_up(other_root, package):
                                if is_folder:
                                    facts.add(self.get_folder_facts(path))
                                    folders.append(os.path.join(path, *parts[1:]))
            self.merged_folders[folder] = folders, facts
        return self.merged_folders[folder]

    def get_parents(self, folder):
        """Get (the given folder and the folders that it's in, other than the roots, along with everything that they could be merged
        with, the names of the modules that could be in them, which have to be in self.looked_up to use them, what else that depends
        on)."""
        if folder not in self.parents:
            parent = os.path.dirname(folder)
            parents, names, facts = ([], set(), set()) if parent == folder else self.get_parents(parent)
            if folder not in self.roots:
                folders, new_facts = self.get_merged_folders(folder)
                parents = folders + parents
                names = names.union(*[self.get_listing(merged) for merged in folders])
                facts = facts | new_facts
            self.parents[folder] = parents, names, facts
        return self.parents[folder]

    def resolve_relative(self, folder, imported):
        """Same as resolve_all for a relative import in a file in the given folder."""
        key = (folder, imported)
        if key not in self.resolved:
            module, _, names = imported.partition(":")
            parts = module.lstrip(".")
            for _ in range(len(module) - len(parts) - 1):
                folder = os.path.dirname(folder)
            parts = parts.split(".") if parts else []
            folders, merged_facts = self.get_merged_folders(folder)
            deps = set()
            facts = set(merged_facts)
            for merged in folders:
                new_deps, new_facts = self.resolve(merged, parts, names.split(","))
                deps |= new_deps
                facts |= new_facts
            self.resolved[key] = deps, facts
        return self.resolved[key]

    def get_file_info(self, path):
        """Get [the signature of the given file, if that's enough to tell whether it has changed, the hash of its contents, a hash
        of what files that import it could depend on, or None if there's no way to be sure what it imports, what it imports]."""
        info = self.file_infos.get(path)
        if info is None:
            info = self.file_infos[path] = self.read_file_info(path)
        return info

    def read_file_info(self, path):
        """Get what get_file_info does for a file that this hasn't looked at yet."""
        old_signature, old_hash, dep_hash, imports = self.old_file_infos.get(path) or (None, None, None, None)
        is_installed = path.startswith(self.installed_dirs)
        # (from before the file is read, so that get_changed notices if it changes in the meantime)
        signature = self.get_signature(path)
        if path in self.changed or signature is None:
            return [None, None, None, []]
        if is_installed and signature == old_signature:
            return [signature, old_hash, dep_hash, imports]
        if not is_installed or is_recent(signature):
            signature = None
        contents = read_file(path)
        contents_hash = get_contents_hash(contents)
        if contents_hash is None:
            return [None, None, None, []]
        if contents_hash != old_hash:
            code = contents.decode(default_encoding, "replace")
            if is_installed:
                # (parsing all of the installed files would take a while, and they don't change often enough for it to matter much
                #  if a few of the imports that this gets aren't really there, or if it was only a comment that changed)
                imports = find_possible_imports(code)
                dep_hash = contents_hash
            else:
                imports = get_imports(code)
                if imports is None:
                    imports = []
                    dep_hash = None
                else:
                    # (what's replaced when decoding isn't in the code that gets hashed)
                    dep_hash = (get_tokens_hash(code) if "\ufffd" not in code else None) or contents_hash
        return [signature, contents_hash, dep_hash, imports]

    def resolve_imports(self, folder, imports):
        """Same as resolve_all for all of the given imports in a file in the given folder."""
        parents, parent_names, parent_facts = self.get_parents(folder)
        deps = set()
        facts = set()
        for imported in imports:
            if imported.startswith("."):
                resolved = [self.resolve_relative(folder, imported)]
            else:
                resolved = [self.resolve_in_roots(imported)]
                # (Pyright tries the folders that the file is in when it can't find an import in the roots; resolve_all already
                #  added this to self.looked_up)
                if imported.partition(":")[0].split(".")[0].lower() in parent_names:
                    resolved += [self.resolve_all(parents, imported), (set(), parent_facts)]
            for new_deps, new_facts in resolved:
                deps |= new_deps
                facts |= new_facts
        return deps, facts

    def get_folder_node(self, folder):
        """Get what get_node does for what's the same for every file in the given folder."""
        node = self.folder_nodes.get(folder)
        if node is None:
            deps, facts = self.resolve_imports(folder, implicit_imports)
            # (whether the files are in a py.typed package)
            py_typed = [self.get_py_typed(folder)]
            parent = folder
            while os.path.dirname(parent) != parent:
                parent = os.path.dirname(parent)
                py_typed.append(self.get_py_typed(parent))
            node = self.folder_nodes[folder] = get_hash(py_typed, sorted(facts)), deps
        return node

    def get_node(self, path):
        """Get (what the given file is like without what it imports, the files that it could import)."""
        node = self.nodes.get(path)
        if node is None:
            _, _, dep_hash, imports = self.get_file_info(path)
            if dep_hash is None and path not in self.changed:
                logger.log("Pyright will always check everything that depends on {path!r}, since it couldn't be parsed.".format(path=path))
            folder = os.path.dirname(path)
            folder_hash, folder_deps = self.get_folder_node(folder)
            deps, facts = self.resolve_imports(folder, imports)
            node = self.nodes[path] = [path, dep_hash or self.unknown, folder_hash, sorted(facts)], sorted(deps | folder_deps)
        return node

    def get_key(self, path):
        """Get a hash of everything that the results for the given file could depend on."""
        return get_hash(self.get_file_info(path)[1], self.get_dep_key(path))

    def get_dep_key(self, start):
        """Get a hash of the given file and everything that it could import, directly or not, other than anything that only the
        results for the file that it's in depend on, such as its line numbers."""
        # (this is Tarjan's algorithm, since files that import each other all need the same key)
        if start not in self.keys:
            order = {start: 0}
            lowest = {start: 0}
            pending = [start]
            visiting = [(start, iter(self.get_node(start)[1]))]
            while visiting:
                path, deps = visiting[-1]
                for dep in deps:
                    if dep in self.keys:
                        continue
                    if dep not in order:
                        order[dep] = lowest[dep] = len(order)
                        pending.append(dep)
                        visiting.append((dep, iter(self.get_node(dep)[1])))
                        break
                    lowest[path] = min(lowest[path], order[dep])
                else:
                    visiting.pop()
                    if visiting:
                        parent = visiting[-1][0]
                        lowest[parent] = min(lowest[parent], lowest[path])
                    if lowest[path] == order[path]:
                        first = pending.index(path)
                        cycle = sorted(pending[first:])
                        del pending[first:]
                        nodes = [self.get_node(member) for member in cycle]
                        cycle_deps = set(dep for _, deps in nodes for dep in deps if dep in self.keys)
                        key = get_hash([node for node, _ in nodes], sorted(set(self.keys[dep] for dep in cycle_deps)))
                        new_keys = dict((member, key) for member in cycle)
                        self.keys.update(new_keys)
                        if (
                            all(member.startswith(self.installed_dirs) and self.get_file_info(member)[2] is not None for member in cycle)
                            and all(dep in self.installed_keys for dep in cycle_deps)
                        ):
                            self.installed_keys.update(new_keys)
        return self.keys[start]

    def get_distances(self, starts):
        """Get a dictionary from the path of each file that this has looked at the imports of, and that depends on one of the given
        files, to how many imports there are between them."""
        importers = {}
        for path, (_, deps) in self.nodes.items():
            for dep in deps:
                importers.setdefault(dep, []).append(path)
        distances = dict((path, 0) for path in starts)
        paths = list(distances)
        while paths:
            new_paths = []
            for path in paths:
                for importer in importers.get(path, ()):
                    if importer not in distances:
                        distances[importer] = distances[path] + 1
                        new_paths.append(importer)
            paths = new_paths
        return distances


class PyrightCache(object):
    """What Pyright said about each of the files that it was run on with some configuration."""

    def __init__(self, config_dir, config, python_version, run_pyright):
        # (what's in it can depend on the version of Python that read the files)
        self.path = os.path.join(pyright_cache_dir, get_hash(config_dir, config, python_version, sys.version_info[:2]) + ".json")
        # what get_pyright_install says, and the script that it ran Pyright with
        self.pyright = [None, None]
        # maps the path of each file to what ImportGraph knows about it
        self.file_infos = {}
        # what ImportGraph needs to be able to use the keys of installed files again
        self.graph_state = None
        # maps the path of each file to [the key for its results, its results]
        self.results = {}
        # whether any of this is different from what was saved
        self.has_changed = False
        self.load()
        self.pyright_dist = self.get_pyright_dist(run_pyright)
        # (None if this is a version of Pyright that this doesn't know enough about to be able to tell what its results depend on)
        if self.pyright_dist is not None:
            self.set_context(config_dir, config, python_version, *self.pyright_dist)

    def get_pyright_dist(self, run_pyright):
        """Get what get_pyright_dist says about the Pyright that would be run now. Since asking Pyright takes a while, only does that
        if it could be another one than the last time (and check makes sure that it wasn't)."""
        install, script = self.pyright
        new_install = get_pyright_install()
        if new_install is None or new_install != install or not os.path.isfile(script):
            # (with --outputjson, since otherwise the Python package for Pyright checks online for a new version)
            result = run_pyright(["--version", "--outputjson"])
            script = get_pyright_script(result)
            if script is None or result.returncode != 0:
                return None
            if self.pyright != [new_install, script]:
                self.pyright = [new_install, script]
                self.has_changed = True
        return get_pyright_dist(script)

    def set_context(self, config_dir, config, python_version, typeshed_dir, pyright_info):
        """Get everything that the results for all of the files depend on."""
        search_paths = get_search_paths(config_dir)
        python_dirs = [path for _, sys_path in search_paths for path in sys_path]
        # everything that the results depend on other than files that could be imported
        self.context = [
            VERSION,
            sys.platform,
            pyright_info,
            config_dir,
            config,
            python_version,
            search_paths,
            [os.environ.get(var) for var in locale_env_vars],
        ]
        self.typeshed_dir = typeshed_dir
        # (Pyright also looks for the user's own stubs in typings)
        self.roots = [os.path.abspath(path) for path in (
            [config_dir, os.path.join(config_dir, "typings")]
            + config["extraPaths"]
            + [os.path.join(typeshed_dir, "stdlib")]
            + python_dirs
        )]
        self.installed_dirs = tuple(os.path.join(path, "") for path in [typeshed_dir] + python_dirs if (
            path == typeshed_dir
            or os.path.basename(path) in ("site-packages", "dist-packages")
            # (the standard library)
            or os.path.isfile(os.path.join(path, "os.py"))
        ))

    def load(self):
        """Load the results from the last time, if there are any."""
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "rb") as cache_file:
                contents_hash, _, contents = cache_file.read().partition(b"\n")
            # (so that a file that's been damaged is always ignored)
            if contents_hash == hashlib.sha256(contents).hexdigest().encode(default_encoding):
                contents = json.loads(contents.decode(default_encoding))
                if contents[0] == [VERSION, pyright_cache_format]:
                    _, self.pyright, self.file_infos, self.graph_state, self.results = contents
        except (OSError, ValueError):
            logger.log_exc()

    def save(self):
        """Save the results for the next time."""
        contents = [[VERSION, pyright_cache_format], self.pyright, self.file_infos, self.graph_state, self.results]
        contents = json.dumps(contents).encode(default_encoding)
        ensure_dir(pyright_cache_dir, logger=logger)
        try:
            # (written to another file first, so that there's never half of a cache there, even if something else is writing it too)
            fd, temp_path = tempfile.mkstemp(prefix=".tmp_", dir=pyright_cache_dir)
            try:
                with os.fdopen(fd, "wb") as cache_file:
                    cache_file.write(hashlib.sha256(contents).hexdigest().encode(default_encoding) + b"\n" + contents)
                os.replace(temp_path, self.path)
            except BaseException:
                os.remove(temp_path)
                raise
            # remove the caches of projects that haven't been checked in a while
            for name in os.listdir(pyright_cache_dir):
                path = os.path.join(pyright_cache_dir, name)
                if time.time() - os.path.getmtime(path) > pyright_cache_days * 24 * 60 * 60:
                    os.remove(path)
        except OSError:
            logger.log_exc()

    def remove(self):
        """Remove everything that was saved."""
        try:
            if os.path.exists(self.path):
                os.remove(self.path)
        except OSError:
            logger.log_exc()

    def get_graph(self, changed=()):
        """Get an ImportGraph for what's there now."""
        return ImportGraph(self.roots, self.typeshed_dir, self.installed_dirs, self.file_infos, self.graph_state, changed)

    def get_keys(self, graph, paths):
        """Get a dictionary from each of the given paths to the key that its results have in the given ImportGraph."""
        return dict((path, get_hash(self.context, graph.get_key(path))) for path in paths)

    def get_stored_keys(self, paths):
        """Get a dictionary from each of the given compiled files to the key of the results that there are for it, or None."""
        paths = [os.path.abspath(path) for path in paths]
        return dict((path, self.results.get(path, [None])[0]) for path in paths)

    def get_keys_by_distance(self, paths, changed_paths):
        """Get a list of (path, key) for each of the given compiled files, where the key is what the key of its results would be now,
        with the files that depend the most directly on one of changed_paths first."""
        graph = self.get_graph()
        keys = self.get_keys(graph, [os.path.abspath(path) for path in paths])
        distances = graph.get_distances(os.path.abspath(path) for path in changed_paths)
        return sorted(keys.items(), key=lambda item: (distances.get(item[0], len(graph.nodes)), item[0]))

    def check(self, paths, run_pyright, force=False):
        """Get Pyright's diagnostics for the given compiled files. If force, checks every file, and otherwise only those whose
        results could have changed. run_pyright runs Pyright on just the files that it's given, and gets (the
        subprocess.CompletedProcess, the diagnostics, or None if it fails, in which case so does this)."""
        paths = [os.path.abspath(path) for path in paths]
        graph = self.get_graph()
        keys = self.get_keys(graph, paths)
        to_check = [path for path in paths if force or self.results.get(path, [None])[0] != keys[path]]
        logger.log("Running Pyright on {num} of {total} files (the results for the rest can't have changed).".format(num=len(to_check), total=len(paths)))
        diagnostics, results, new_keys = [], {}, {}
        if to_check:
            result, diagnostics = run_pyright(to_check)
            if diagnostics is None:
                return None
            script = get_pyright_script(result)
            if script is None or get_pyright_dist(script) != self.pyright_dist:
                # (this should only happen if something changed which Pyright gets run while it was running)
                logger.log("Not using the cache for Pyright, since it wasn't the version that was expected:", script)
                self.remove()
                return diagnostics if to_check == paths else run_pyright(paths)[1]
            results = self.get_results(to_check, diagnostics)
            # (if something changed while Pyright was running, there's no way to know which version it saw)
            changed = graph.get_changed()
            new_keys = self.get_keys(self.get_graph(changed), to_check) if changed else keys
        for path in set(paths) - set(to_check):
            diagnostics += self.results[path][1]
        for path in to_check:
            if path in results and new_keys[path] == keys[path]:
                self.results[path] = [keys[path], results[path]]
            else:
                self.results.pop(path, None)
        graph_state = graph.get_state()
        if to_check or graph_state != self.graph_state or any(self.file_infos.get(path) != info for path, info in graph.file_infos.items()):
            self.has_changed = True
        if self.has_changed:
            self.file_infos.update(graph.file_infos)
            self.graph_state = graph_state
            for contents in (self.file_infos, self.results):
                for path in [path for path in contents if graph.signatures.get(path) is None and not os.path.exists(path)]:
                    del contents[path]
            self.save()
        else:
            try:
                os.utime(self.path, None)
            except OSError:
                logger.log_exc()
        return diagnostics

    def get_results(self, paths, diagnostics):
        """Get a dictionary from each of the given paths to its diagnostics, leaving out those that have to be checked again next
        time whatever happens."""
        results = dict((os.path.normcase(path), []) for path in paths)
        failed = set()
        for diagnostic in diagnostics:
            path = os.path.normcase(os.path.normpath(diagnostic.get("file", "")))
            if path not in results:
                logger.log("Not saving Pyright's results due to a diagnostic for an unexpected file:", diagnostic)
                return {}
            results[path].append(diagnostic)
            # (an error that isn't anywhere in the file means that Pyright couldn't check it)
            if "range" not in diagnostic:
                failed.add(path)
        return dict((path, results[os.path.normcase(path)]) for path in paths if os.path.normcase(path) not in failed)


def get_pyright_cache(paths, config_dir, config, python_version, run_pyright):
    """Get a PyrightCache for running Pyright on the given paths with the given configuration, or None if it isn't possible to
    tell what the results would depend on. run_pyright runs Pyright with the given arguments."""
    if any(option in config for option in unsupported_config_options) or not all(os.path.isfile(path) for path in paths):
        return None
    try:
        cache = PyrightCache(config_dir, config, python_version, run_pyright)
        return None if cache.pyright_dist is None else cache
    except OSError:
        logger.log_exc()
        return None
