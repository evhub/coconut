#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Adding imports to Coconut (and Python) files, and finding what to import for a name that isn't defined.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import ast
import importlib
import importlib.util
import inspect
import os
import re
import sys

from coconut.lsp.resolve import (
    Cancelled,
    has_module,
    is_init,
    is_standard_module,
    read_text,
)
from coconut.lsp.scopes import (
    CLASS_KINDS,
    CUSTOM_OP,
    DEF,
    NAME,
    STRING,
    TYPE,
    VARIABLE,
    Reader,
    find_name,
    find_op,
    last_line,
    split_at,
)

# -----------------------------------------------------------------------------------------------------------------------
# ADDING IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

# the groups that imports usually go in, in the order that they're usually in
FUTURE, STANDARD, INSTALLED, LOCAL = range(4)


class Import(object):
    """An import statement."""
    __slots__ = ("statement", "module", "names", "group", "is_from", "parens")

    def __init__(self, statement, module, names, group, is_from, parens=None):
        self.statement = statement
        self.module = module
        self.names = names  # the tokens of each of the things that a from import imports
        self.group = group
        self.is_from = is_from
        self.parens = parens  # the brackets around the names, if there are any

    def lines(self):
        return self.statement.items[0].line, last_line(self.statement)


def import_line(module, name=None, alias=None):
    return ("from " + module + " import " + name if name is not None else "import " + module) + (" as " + alias if alias is not None else "")


def parse_import(statement, group_of):
    """Get the Import that a statement is (or None), given a function that gets the group that a module goes in."""
    items = statement.items
    if statement.children or find_op(items, (";",)) is not None:
        return None
    if items[0].is_name("import"):
        path = split_at(items[1:], ",")[0]
        as_index = find_name(path, ("as",))
        module = "".join(item.text for item in path[:as_index])
        return Import(statement, module, [], group_of(module), False) if module else None
    if items[0].is_name("from"):
        import_index = next((i for i, item in enumerate(items) if item.is_name("import")), None)
        if import_index is None or import_index + 1 >= len(items):
            return None
        module = "".join(item.text for item in items[1:import_index])
        names = items[import_index + 1:]
        parens = None
        if len(names) == 1 and names[0].is_group("("):
            parens = names[0]
            names = parens.items
        return Import(statement, module, [part for part in split_at(names, ",") if part], group_of(module), True, parens)
    return None


def imported_name(part):
    """The name (rather than the alias) of one of the things that a from import imports."""
    return next((item.text for item in part if item.kind in (NAME, CUSTOM_OP) and not item.is_name("final")), "")


def bound_name(part):
    """What one of the things that an import imports is called in the file (the whole a.b for import a.b)."""
    as_index = find_name(part, ("as",))
    if as_index is None:
        # (operator or final can come before the name)
        return "".join(item.text for item in (part[1:] if len(part) > 1 and not part[1].is_op(".") else part))
    target = part[-1]
    return target.items[0].text if target.is_group("(") and target.items else target.text


def remove_import(text, statements, line, col, name):
    """Get the edit that removes an unused import, given what it's called and where it's reported, or None if it can't be found."""

    def find(statements, is_nested):
        for statement in statements:
            if statement.items[0].line <= line <= last_line(statement):
                items = statement.items
                if max(item.end_position() for item in items)[0] >= line:
                    return statement, is_nested and len(statements) == 1
                return find(statement.children, True)
        return None, False

    statement, is_alone = find(statements, False)
    if statement is None or statement.children or find_op(statement.items, (";",)) is not None:
        return None
    items = statement.items
    import_index = next((i for i, item in enumerate(items) if item.is_name("import")), None)
    if import_index is None or import_index and not items[0].is_name("from"):
        return None
    names = items[import_index + 1:]
    if len(names) == 1 and names[0].is_group("("):
        names = names[0].items
    parts = [part for part in ([item for item in part if not item.is_op(":")] for part in split_at(names, ",")) if part]
    # (if it's imported more than once, it's the one that the position is on)
    found = [
        i for i, part in enumerate(parts)
        if bound_name(part) == name or name.endswith("." + bound_name(part)) or not import_index and bound_name(part).split(".")[0] == name
    ]
    index = next((i for i in found if start_of(parts[i], text) <= (line, col) < parts[i][-1].end_position()), found[0] if found else None)
    if index is None:
        return None
    lines = text.split("\n")
    if len(parts) == 1:
        first, last = items[0].line, last_line(statement)
        return first, 0, last + 1, 0, lines[first][:items[0].col] + "pass\n" if is_alone else ""
    start, end = start_of(parts[index], text), parts[index][-1].end_position()
    before = parts[index - 1][-1].end_position() if index else None
    after = start_of(parts[index + 1], text) if index + 1 < len(parts) else None
    if after is not None and after[0] == end[0]:
        return start + after + ("",)
    if before is not None and before[0] == start[0]:
        return before + end + ("",)
    if not lines[start[0]][:start[1]].strip() and not lines[end[0]][end[1]:].partition("#")[0].strip(" \t\r,"):
        return start[0], 0, end[0] + 1, 0, ""
    return start + (after if after is not None else end) + ("",)


def start_of(items, text):
    """The position that items start at (including the backslash of an escaped name)."""
    line, col = items[0].line, items[0].col
    return line, col - 1 if items[0].escaped and text.split("\n")[line][col - 1:col] == "\\" else col


def is_sorted(keys):
    return all(keys[i] <= keys[i + 1] for i in range(len(keys) - 1))


def name_keys():
    """Ways that people sort the names in an import."""
    return (
        lambda name: name,
        lambda name: name.lower(),
        # (constants, then classes, then functions)
        lambda name: (0 if name.isupper() and len(name) > 1 else 1 if name[:1].isupper() else 2, name.lower()),
    )


def module_keys():
    """Ways that people sort imports."""
    return (
        lambda imported: (imported.is_from, imported.module.lower()),
        lambda imported: imported.module.lower(),
        lambda imported: (not imported.is_from, imported.module.lower()),
    )


class ImportAdder(object):
    """Adds imports to a file, in the same style as the ones that it has."""

    def __init__(self, text, statements, is_local, first_line=0):
        self.lines = text.split("\n")
        self.first_line = first_line  # the line of the file that the text starts on, if it isn't all of it
        self.statements = statements
        self.is_local = is_local  # a function that says whether a module is one of the workspace's
        self.imports = []
        self.start = 0  # (how many of the statements are the docstring and what comes before it)
        if statements and len(statements[0].items) == 1 and statements[0].items[0].kind == STRING:
            self.start = 1
        for statement in statements[self.start:]:
            imported = parse_import(statement, self.group_of)
            if imported is not None:
                self.imports.append(imported)
            elif not statement.items[0].is_name("try", "except", "else", "finally", "if", "elif"):
                break

    def group_of(self, module):
        if module == "__future__":
            return FUTURE
        if module.startswith(".") or self.is_local(module):
            return LOCAL
        return STANDARD if is_standard_module(module.split(".")[0]) else INSTALLED

    def add(self, module, name=None, alias=None):
        """Get the edits that import something, as (start line, start column, end line, end column, new text)s, or None if it's already
        imported."""
        if name is not None:
            edit = self.add_to(module, name, alias)
            if edit != ():
                return self.in_file([edit]) if edit is not None else None
        return self.in_file([self.add_line(module, name, alias)])

    def in_file(self, edits):
        """Move edits of the text to where it is in the file."""
        return [(line + self.first_line, col, end_line + self.first_line, end_col, text) for line, col, end_line, end_col, text in edits]

    def add_all(self, items):
        """Get the edits that import several (module, name)s."""
        edits = {}
        new_lines = {}
        for module, name in sorted(items, key=lambda item: (item[0], item[1].lower(), item[1])):
            edit = self.add_to(module, name)
            if edit == ():
                new_lines.setdefault(module, []).append(name)
            elif edit is not None:
                edits[edit[:4]] = edits.get(edit[:4], "") + edit[4]
        for module, names in new_lines.items():
            edit = self.add_line(module, ", ".join(names))
            before = edits.get(edit[:4], "")
            # (only the first of them needs a blank line before it)
            edits[edit[:4]] = before + (edit[4].lstrip("\n") if before.endswith("\n") else edit[4])
        return self.in_file(position + (edits[position],) for position in sorted(edits))

    def add_to(self, module, name, alias=None):
        """Get the edit that adds a name to an import from the same module, or () if there isn't one to add it to, or None if it's
        already imported."""
        edit = ()
        for imported in self.imports:
            if imported.is_from and imported.module == module and imported.names:
                for part in imported.names:
                    if imported_name(part) == name and (len(part) == 1 and alias is None or part[-1].text == alias):
                        return None
                if not edit and not any(part[0].is_op("*") for part in imported.names):
                    edit = self.add_name(imported, name + (" as " + alias if alias is not None else "")) or ()
        return edit

    def add_name(self, imported, name):
        """Add a name to a from import (or, if there's no good place in it, return None)."""
        parts = imported.names
        names = [imported_name(part) for part in parts]
        new_name = name.split(" ")[0]
        one_per_line = imported.parens is not None and len(set(part[0].line for part in parts)) == len(parts) and parts[0][0].line > imported.parens.line
        for key in name_keys():
            if len(parts) > 1 and is_sorted([key(other) for other in names]):
                after = next((part for part, other in zip(parts, names) if key(other) > key(new_name)), None)
                if after is not None:
                    line, col = after[0].line, after[0].col
                    if after[0].is_op(":"):
                        return None
                    separator = ",\n" + self.lines[line][:col] if one_per_line else ", "
                    return line, col, line, col, name + separator
                break
        line, col = parts[-1][-1].end_position()
        rest = self.lines[line][col:].strip()
        if one_per_line:
            indent = self.lines[line][:parts[-1][0].col]
            if "#" not in rest:
                return line, col, line, col, ",\n" + indent + name
            if rest.startswith(","):
                return line + 1, 0, line + 1, 0, indent + name + ",\n"
            return None
        if imported.parens is None and (rest.startswith("\\") or len(self.lines[line]) + len(name) > 118):
            return None
        return line, col, line, col, ", " + name

    def add_line(self, module, name=None, alias=None):
        """Add an import statement."""
        text = import_line(module, name, alias)
        new = Import(None, module, [], self.group_of(module), name is not None)
        same = [imported for imported in self.imports if imported.group == new.group]
        if same:
            for key in module_keys():
                if is_sorted([key(imported) for imported in same]):
                    after = next((imported for imported in same if key(imported) > key(new)), None)
                    if after is not None:
                        line = after.lines()[0]
                        # (going before any comments about it)
                        while line > 0 and self.lines[line - 1].startswith("#") and after is not same[0]:
                            line -= 1
                        return line, 0, line, 0, text + "\n"
                    break
            return self.after(same[-1].lines()[1], text)
        before = [imported for imported in self.imports if imported.group < new.group]
        after = [imported for imported in self.imports if imported.group > new.group]
        if before:
            return self.after(before[-1].lines()[1], "\n" + text)
        if after:
            line = after[0].lines()[0]
            return line, 0, line, 0, text + "\n\n"
        if self.start:
            line = last_line(self.statements[0])
            return self.after(line, "\n" + text, "\n" if self.has_code_after(line) else "")
        # (after the comments that a file starts with, but not those about what comes after them)
        line = 0
        while line < len(self.lines) and self.lines[line].startswith("#"):
            line += 1
        if line and line < len(self.lines) and self.lines[line].strip() and not self.lines[0].startswith("#!") and "coding" not in self.lines[0]:
            line = 0
        if line:
            return self.after(line - 1, "\n" + text, "\n" if self.has_code_after(line - 1) else "")
        return 0, 0, 0, 0, text + ("\n\n" if self.lines[0].strip() else "\n")

    def has_code_after(self, line):
        return line + 1 < len(self.lines) and bool(self.lines[line + 1].strip())

    def after(self, line, text, end=""):
        """Add text after a line."""
        if line + 1 < len(self.lines):
            return line + 1, 0, line + 1, 0, text + "\n" + end
        col = len(self.lines[line])
        return line, col, line, col, "\n" + text


# -----------------------------------------------------------------------------------------------------------------------
# FINDING IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

# the most imports to offer for a name
MAX_IMPORTS = 4

# the most files to read the definitions of, to find what's called something
MAX_DEFINING_FILES = 12

# names from the standard library that are well known enough that there's little else that they could be
WELL_KNOWN_NAMES = {
    "abc": "ABC ABCMeta abstractmethod",
    "argparse": "ArgumentParser Namespace",
    "collections": "ChainMap Counter OrderedDict UserDict UserList UserString defaultdict deque namedtuple",
    "collections.abc": (
        "AsyncGenerator AsyncIterable AsyncIterator Awaitable Callable Collection Container Coroutine Generator Hashable Iterable Iterator"
        " Mapping MutableMapping MutableSequence MutableSet Sequence Sized"
    ),
    "concurrent.futures": "Future ProcessPoolExecutor ThreadPoolExecutor as_completed",
    "contextlib": "asynccontextmanager contextmanager nullcontext redirect_stderr redirect_stdout",
    "copy": "deepcopy",
    "dataclasses": "asdict astuple dataclass is_dataclass",
    "datetime": "datetime timedelta timezone",
    "decimal": "Decimal",
    "enum": "Enum Flag IntEnum IntFlag StrEnum",
    "fractions": "Fraction",
    "functools": "cached_property cmp_to_key lru_cache partial partialmethod singledispatch singledispatchmethod total_ordering update_wrapper wraps",
    "glob": "iglob",
    "heapq": "heapify heappop heappush heappushpop nlargest nsmallest",
    "inspect": "getdoc getsource iscoroutinefunction signature",
    "io": "BytesIO StringIO",
    "itertools": (
        "accumulate chain combinations combinations_with_replacement compress cycle dropwhile filterfalse groupby islice pairwise permutations"
        " starmap takewhile tee zip_longest"
    ),
    "math": "acos asin atan atan2 ceil cos exp factorial floor gcd hypot isclose isfinite isinf isnan isqrt log10 log2 sin sqrt tan",
    "operator": "attrgetter itemgetter methodcaller",
    "pathlib": "Path PurePath PurePosixPath",
    "pprint": "pformat pprint",
    "queue": "PriorityQueue Queue SimpleQueue",
    "random": "randint randrange shuffle",
    "statistics": "mean median stdev",
    "subprocess": "CalledProcessError Popen check_call check_output",
    "tempfile": "NamedTemporaryFile TemporaryDirectory mkdtemp mkstemp",
    "textwrap": "dedent",
    "threading": "Condition Event Lock RLock Semaphore Thread",
    "time": "monotonic perf_counter sleep",
    "types": "MappingProxyType ModuleType SimpleNamespace TracebackType",
    "typing": (
        "Annotated Any AnyStr ClassVar Dict Final FrozenSet Generic List Literal NamedTuple NewType NoReturn Optional ParamSpec Protocol"
        " Self Set SupportsFloat SupportsInt TYPE_CHECKING Tuple Type TypeAlias TypeGuard TypeVar TypedDict Union assert_never cast get_type_hints"
        " overload runtime_checkable AsyncGenerator AsyncIterable AsyncIterator Awaitable Callable Generator Hashable Iterable Iterator Mapping"
        " MutableMapping Sequence"
    ),
    "unittest": "TestCase",
    "unittest.mock": "MagicMock",
    "urllib.parse": "parse_qs quote_plus urlencode urljoin urlparse urlsplit",
    "urllib.request": "urlopen",
    "uuid": "uuid4",
    "weakref": "WeakKeyDictionary WeakSet WeakValueDictionary",
}

_test_path_regex = re.compile(r"(?:^|[/\\])(?:tests?[/\\]|test_[^/\\]*\Z|[^/\\]*_test\.\w+\Z|conftest\.\w+\Z)")

_standard_kinds = {}  # standard library module -> the names in it, with what they are


def standard_kinds(module):
    """The names in a module of the standard library, with what each one is (as the type of a semantic token), without running it if it
    hasn't already been imported here."""
    if module not in _standard_kinds:
        kinds = {}
        try:
            loaded = sys.modules.get(module)
            spec = importlib.util.find_spec(module) if loaded is None else None
            if spec is not None and not (spec.origin or "").endswith(".py"):
                loaded = importlib.import_module(module)  # (it's written in C)
            if loaded is not None:
                kinds = dict((name, value_kind(getattr(loaded, name, None))) for name in dir(loaded))
            elif spec is not None:
                kinds = dict(names_in_python(read_text(spec.origin) or ""))
        except Exception:
            pass
        _standard_kinds[module] = kinds
    return _standard_kinds[module]


def value_kind(value):
    """What something is, as the type of a semantic token."""
    if inspect.isclass(value):
        return "class"
    if inspect.ismodule(value):
        return "namespace"
    return "function" if callable(value) and hasattr(value, "__name__") else "variable"


def names_in_python(code):
    """The names that some Python code defines at the top level, as (name, kind)s."""
    todo = list(ast.parse(code).body)
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node.name, "function"
            continue
        if isinstance(node, ast.ClassDef):
            yield node.name, "class"
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                yield alias.asname or alias.name.split(".")[0], "namespace" if isinstance(node, ast.Import) else None
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.id, "variable"
        todo += ast.iter_child_nodes(node)


def standard_module(name, attributes):
    """The module to import for something in the standard library that's used as name.attribute..., or None if it isn't there."""
    if not attributes or name.startswith("_") or name in ("this", "antigravity") or not is_standard_module(name):
        return None
    module = name
    for attribute in attributes:
        try:
            is_module = importlib.util.find_spec(module).submodule_search_locations is not None and importlib.util.find_spec(module + "." + attribute) is not None
        except Exception:
            is_module = False
        if not is_module:
            return module if attribute in standard_kinds(module) else None
        module += "." + attribute
    return module


class ImportFinder(object):
    """Finds what to import for names that aren't defined in a file."""

    def __init__(self, resolver, path):
        self.resolver = resolver
        self.files = resolver.files
        self.modules = resolver.modules
        self.path = path

    def is_local(self, module):
        """Whether a module is one of the workspace's own."""
        found = self.modules.find(module, self.path)
        return found is not None and self.modules.in_workspace(found)

    def adder(self, lines=None):
        """An ImportAdder for the file, or only for the given (first, last) lines of it."""
        text = self.files.text(self.path)
        if lines is None:
            return ImportAdder(text, self.files.statements(self.path), self.is_local)
        text = "\n".join(text.split("\n")[lines[0]:lines[1] + 1])
        return ImportAdder(text, Reader(text).statements(), self.is_local, first_line=lines[0])

    def find(self, name, attributes=()):
        """What could be imported for a name (used as name.attribute... for the given attributes), as (module, name, alias)s, with the
        likeliest first."""
        standard = [(module, name, None) for module in WELL_KNOWN_NAMES if name in WELL_KNOWN_NAMES[module].split()]
        module = standard_module(name, attributes)
        # (something that has the attributes is probably it)
        found = [(module, None, None)] if module is not None else []
        try:
            elsewhere = self.imported_elsewhere(name, attributes)
            found += elsewhere[:2] + standard + elsewhere[2:]
            found += self.defined_elsewhere(name, attributes)
        except Cancelled:
            found += standard
        if not found and attributes and not is_standard_module(name) and any(has_module(base, name) for base in self.modules.package_dirs):
            found.append((name, None, None))
        # (from a import b and import a.b as b are the same)
        unique = {}
        for module, imported, alias in found:
            unique.setdefault((module + "." + imported if imported is not None else module, alias or imported), (module, imported, alias))
        return list(unique.values())[:MAX_IMPORTS]

    # ------------------------------------------------------------------ the workspace

    def imported_elsewhere(self, name, attributes):
        """How the workspace's other files import a name, with the most common first."""
        counts = {}
        names = {}  # what others call a module -> what to call it here
        for other in self.files_with(name):
            for module, imported, alias in self.files.imports_in(other):
                if (alias or (imported if imported is not None else module.split(".")[0])) != name or module == "__future__":
                    continue
                if imported is None and alias is None and (is_standard_module(name) or module.split(".")[1:] != list(attributes[:module.count(".")])):
                    continue
                key = module, os.path.dirname(other) if module.startswith(".") else None
                if key not in names:
                    names[key] = module
                    if module.startswith(".") or not is_standard_module(module.split(".")[0]):
                        source = self.modules.find(module, other)
                        if source is not None and self.modules.in_workspace(source):
                            names[key] = self.module_name(source, module) if source != self.path else None
                        elif module.startswith("."):
                            names[key] = None
                module = names[key]
                if module is None:
                    continue
                item = module, imported, alias
                counts[item] = counts.get(item, 0) + (0.1 if is_test(other) and not is_test(self.path) else 1)
        # (what only one file calls something else is more likely to be a name of its own)
        found = [item for item in counts if counts[item] > 1 or (item[2] is None and len(name) > 2 if item[1] is not None else len(counts) == 1)]
        return sorted(found, key=lambda item: (-counts[item], item[0].count("."), [part or "" for part in item]))

    def files_with(self, name):
        """The workspace's other files with a name in them."""
        for other in self.resolver.files_with(name, self.path):
            if other != self.path:
                yield other

    def defined_elsewhere(self, name, attributes):
        """Where the workspace's other files define a name at the top level, with the closest first."""
        definition_regex = re.compile(r"^(?:[\w:]+[ \t]+)*" + re.escape(name) + r"\b[ \t]*(?:[(\[:=]|from\b|$)", re.M | re.U)
        paths = []
        modules = []
        for other in self.resolver.files_around(self.path):
            if other == self.path or is_test(other) and not is_test(self.path):
                continue
            if attributes and self.modules.name_of(other) == name:
                modules.append(other)
            text = self.files.text(other)
            if text is not None and name in text and definition_regex.search(text):
                paths.append(other)
        found = []
        for other in sorted(paths, key=self.distance)[:MAX_DEFINING_FILES]:
            kinds = (VARIABLE,) + CLASS_KINDS + (() if attributes else (DEF, TYPE))
            bindings = [binding for binding in self.files.get(other).module.bindings.get(name, ()) if binding.kind in kinds]
            if not bindings or name.startswith("_") and not self.is_near(other):
                continue
            # (a variable called e.g. i or x is probably just something else with the same name)
            if all(binding.kind == VARIABLE for binding in bindings) and (len(name) < 3 or not name.isupper() and not self.is_near(other)):
                continue
            module = self.module_name(other)
            if module is not None:
                found.append((module, name, None))
        for other in sorted(modules, key=self.distance):
            if self.has_attribute(other, attributes[0]):
                module = self.module_name(other)
                if module is not None:
                    package, _, last = module.rpartition(".")
                    if module.startswith(".") and not package.strip("."):
                        package = module[:-len(last)]
                    found.append((package, last, None) if package else (module, None, None))
        return found

    def has_attribute(self, path, attribute):
        """Whether a module has a name in it."""
        scopes = self.files.get(path)
        if scopes is None:
            return False
        return attribute in scopes.module.bindings or bool(scopes.module.stars) or is_init(path)

    def distance(self, path):
        """How far away a file is from the one that needs an import."""
        try:
            relative = os.path.relpath(path, os.path.dirname(self.path))
        except ValueError:
            # (nothing is further away than what's on a different drive on Windows, which there's no relative path to)
            return sys.maxsize, path.count(os.sep), path
        return relative.count(".." + os.sep), relative.count(os.sep), relative

    def is_near(self, path):
        return os.path.dirname(path) == os.path.dirname(self.path)

    def module_name(self, target, usual=None):
        """What to call the module in a file in an import, given what another file calls it if there's one, or None if that isn't
        known."""
        candidates = []
        own = [(module, self.modules.find(module, self.path)) for module, _, _ in self.files.imports_in(self.path)]
        # (as it's already called, or going by what others are)
        candidates += [module for module, source in own if source == target]
        for module, source in own:
            if source is not None and self.modules.in_workspace(source):
                candidates.append(self.relative_name(target) if module.startswith(".") else renamed_module(module, source, target))
        if usual is not None and not usual.startswith("."):
            candidates.append(usual)
        # (going by the directories that it's in, up to the one that isn't a package)
        base = os.path.dirname(target)
        while self.modules.is_package(base) and base != os.path.dirname(base):
            base = os.path.dirname(base)
        candidates.append(".".join(module_parts(target, base)))
        for module, _, _ in self.nearby_imports():
            if not module.startswith(".") and not is_standard_module(module.split(".")[0]):
                source = self.modules.find(module, self.path)
                if source is not None and self.modules.in_workspace(source):
                    candidates.append(renamed_module(module, source, target))
        if self.modules.is_package(os.path.dirname(self.path)):
            candidates.append(self.relative_name(target))
        for candidate in candidates:
            if candidate and self.modules.find(candidate, self.path) == target:
                return candidate
        return None

    def nearby_imports(self):
        """What a few of the other files in the same directory import."""
        found = []
        for name in sorted(os.listdir(os.path.dirname(self.path)))[:10]:
            if name.endswith((".coco", ".coc", ".coconut", ".py")):
                found += self.files.imports_in(os.path.join(os.path.dirname(self.path), name))
        return list(dict.fromkeys(found))

    def relative_name(self, target):
        """The name of a module for a relative import (or None)."""
        directory = os.path.dirname(self.path)
        dots = "."
        while not (os.path.dirname(target) + os.sep).startswith(directory + os.sep):
            if not self.modules.is_package(directory):
                return None
            directory = os.path.dirname(directory)
            dots += "."
        if not self.modules.is_package(directory):
            return None
        return dots + ".".join(module_parts(target, directory))


def module_parts(path, directory):
    """The parts of the name of the module at a path in a directory."""
    parts = os.path.splitext(os.path.relpath(path, directory))[0].split(os.sep)
    return parts[:-1] if parts[-1] == "__init__" else parts


def renamed_module(module, source, target):
    """What the module at target should be called, given that the one at source is called module."""
    parts = module.split(".")
    source_parts = module_parts(source, os.path.dirname(source))
    directory = os.path.dirname(source)
    if not source_parts:
        source_parts = [os.path.basename(directory)]
        directory = os.path.dirname(directory)
    # (up to where the names in the two are different, as a package can be compiled to one with another name)
    while parts and source_parts and parts[-1] == source_parts[-1]:
        parts.pop()
        source_parts = [os.path.basename(directory)]
        if (target + os.sep).startswith(directory + os.sep) and parts:
            return ".".join(parts + module_parts(target, directory))
        directory = os.path.dirname(directory)
    if not parts and (target + os.sep).startswith(directory + os.sep):
        return ".".join(module_parts(target, directory))
    if parts and is_init(source) and target.startswith(os.path.dirname(source) + os.sep):
        return ".".join(parts + module_parts(target, os.path.dirname(source)))
    return None


def is_test(path):
    """Whether a file has tests in it."""
    return _test_path_regex.search(path) is not None


def describe_import(module, name, alias):
    """What to call an action that adds an import."""
    if name is None:
        return "Import '" + module + "'" + (" as '" + alias + "'" if alias is not None else "")
    return "Import '" + name + "'" + (" as '" + alias + "'" if alias is not None else "") + " from '" + module + "'"


def attributes_after(lines, line, col):
    """The names in the .names after a position."""
    text = lines[line][col:] if line < len(lines) else ""
    return re.findall(r"\w+", re.match(r"(?:\s*\.\s*[^\W\d]\w*)*", text, re.U).group(0), re.U)
