#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Project configuration from the [tool.coconut] table of pyproject.toml.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
import json

from coconut.util import univ_open
from coconut.exceptions import CoconutException
from coconut.terminal import logger

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

project_config_file = "pyproject.toml"

project_config_table = ("tool", "coconut")

# directories that the search for a project configuration file never goes above
project_config_boundaries = ("site-packages", "dist-packages")

# key (with dashes, as in the command-line flags) -> expected type
project_config_keys = {
    "target": str,
    "strict": bool,
    "pure": bool,
    "no-tco": bool,
    "no-wrap-types": bool,
    "use-mypy-types": bool,
    "line-length": int,
}

# deprecated keys still allowed, mapped to the keys that replace them
deprecated_project_config_keys = {
    "no-infer-variance": "use-mypy-types",
}

# -----------------------------------------------------------------------------------------------------------------------
# PARSING:
# -----------------------------------------------------------------------------------------------------------------------

_key_regex_str = r"""(?:[A-Za-z0-9_-]+|"[^"]*"|'[^']*')"""
_dotted_key_regex_str = _key_regex_str + r"(?:\s*\.\s*" + _key_regex_str + r")*"

# (group 1 is only there for an array of tables, such as [[tool.mypy.overrides]])
_table_header_regex = re.compile(r"^\s*(\[)?\[\s*(" + _dotted_key_regex_str + r")\s*\](?(1)\])\s*(?:#.*)?$")
_key_value_regex = re.compile(r"\s*(" + _dotted_key_regex_str + r")\s*=\s*")
_simple_value_regex = re.compile(r"""(?:true|false|[+-]?\d+|"(?:[^"\\]|\\.)*"|'[^']*')(?![\w.+\-"'])""")
_line_end_regex = re.compile(r"\s*(?:#.*)?$")


def _parse_simple_value(value):
    """Parse a TOML boolean, integer, or single-line string (or raise a ValueError)."""
    if value == "true":
        return True
    if value == "false":
        return False
    if value.startswith('"'):
        return json.loads(value)
    if value.startswith("'"):
        return value[1:-1]
    return int(value)


def _split_dotted_key(key):
    """Split a TOML key at the dots that aren't in quotes."""
    return tuple(part.strip("\"'") for part in re.findall(_key_regex_str, key))


def _parse_value(line, pos):
    """Parse the TOML value that starts at the given position in the given line, which has to be simple (see _simple_value_regex) or an
    inline table of simple values (which becomes a dict). Returns (value, where it ends), or raises a ValueError."""
    if not line.startswith("{", pos):
        match = _simple_value_regex.match(line, pos)
        if match is None:
            raise ValueError("unsupported value")
        return _parse_simple_value(match.group(0)), match.end()
    result = {}
    sep_regex = re.compile(r"\s*([,}])\s*")
    if re.compile(r"\{\s*\}").match(line, pos):
        return result, line.index("}", pos) + 1
    pos += 1
    while True:
        key_match = _key_value_regex.match(line, pos)
        if key_match is None:
            raise ValueError("expected a key")
        value, pos = _parse_value(line, key_match.end())
        _add_value(result, _split_dotted_key(key_match.group(1)), value)
        sep_match = sep_regex.match(line, pos)
        if sep_match is None:
            raise ValueError("expected a comma")
        if sep_match.group(1) == "}":
            return result, sep_match.start(1) + 1
        pos = sep_match.end()


def _add_value(table, keys, value):
    """Set what's at the given path of keys in the given table to the given value (or raise a ValueError if something already is)."""
    for key in keys[:-1]:
        table = table.setdefault(key, {})
        if not isinstance(table, dict):
            raise ValueError("not a table")
    if keys[-1] in table:
        raise ValueError("duplicate key")
    table[keys[-1]] = value


def _fallback_parse_table(text, table, filepath):
    """Parse simple key = value pairs in the given table without a TOML library, wherever they are: after the table's header, or, as
    dotted keys or inline tables, in the tables that it's in."""
    result = {}
    current_table = ()
    in_string = None  # the quotes of the multi-line string that the line starts in, if any
    for line in text.splitlines():
        started_in_string = in_string is not None
        for quotes in re.findall("\"\"\"|'''", line):
            if in_string is None:
                in_string = quotes
            elif in_string == quotes:
                in_string = None
        if started_in_string:
            continue
        header_match = _table_header_regex.match(line)
        if header_match:
            # (nothing in an array of tables can be in the table)
            current_table = None if header_match.group(1) else _split_dotted_key(header_match.group(2))
            continue
        if current_table is None or not line.strip() or line.strip().startswith("#"):
            continue
        in_table = current_table == table
        kv_match = _key_value_regex.match(line)
        keys = current_table if kv_match is None else current_table + _split_dotted_key(kv_match.group(1))
        # (this is either in the table, or is something that the table is in, or isn't the start of a key)
        if kv_match is None and not in_table or keys[:len(table)] != table[:len(keys)]:
            continue
        try:
            if kv_match is None:
                raise ValueError("expected a key")
            value, end = _parse_value(line, kv_match.end())
            if not _line_end_regex.match(line, end):
                raise ValueError("expected the end of the line")
            for key in table[len(keys):]:
                if not isinstance(value, dict):
                    raise ValueError("not a table")
                value = value.get(key, {})
            if len(keys) > len(table):
                _add_value(result, keys[len(table):], value)
            elif isinstance(value, dict):
                for key, val in value.items():
                    _add_value(result, (key,), val)
            else:
                raise ValueError("not a table")
        except ValueError:
            # (what the table could be in can have anything else in it)
            if len(keys) < len(table) and table[-1] not in line:
                continue
            raise CoconutException(
                "could not parse line in [" + ".".join(table) + "] of " + repr(filepath) + ": " + repr(line.strip()),
                extra="install 'tomli' for full TOML support",
            )
    return result


def parse_table(text, table, filepath="<string>"):
    """Get the given TOML table (as a tuple of keys) from the given TOML text."""
    try:
        import tomllib
    except ImportError:
        try:
            import tomli as tomllib
        except ImportError:
            tomllib = None
    if tomllib is None:
        return _fallback_parse_table(text, table, filepath)
    try:
        data = tomllib.loads(text)
    except Exception as err:
        raise CoconutException("invalid TOML in " + repr(filepath), extra=str(err))
    for key in table:
        data = data.get(key, {}) if isinstance(data, dict) else {}
    if not isinstance(data, dict):
        raise CoconutException("[" + ".".join(table) + "] in " + repr(filepath) + " must be a table")
    return data


# -----------------------------------------------------------------------------------------------------------------------
# LOADING:
# -----------------------------------------------------------------------------------------------------------------------

_config_cache = {}


def load_project_config(filepath):
    """Load and validate the [tool.coconut] table of the given pyproject.toml.

    Returns a dict mapping option names (with underscores, as in the argparse namespace) to values."""
    try:
        mtime = os.path.getmtime(filepath)
    except OSError:
        mtime = None
    cached = _config_cache.get(filepath)
    if cached is not None and cached[0] == mtime:
        return dict(cached[1])

    with univ_open(filepath, "r") as config_file:
        text = config_file.read()
    raw_config = parse_table(text, project_config_table, filepath)

    config = {}
    for raw_key, value in raw_config.items():
        key = raw_key.replace("_", "-")
        if key in deprecated_project_config_keys:
            new_key = deprecated_project_config_keys[key]
            logger.warn("option " + repr(raw_key) + " in [tool.coconut] of " + repr(filepath) + " is deprecated; use " + repr(new_key) + " instead")
            key = new_key
        if key not in project_config_keys:
            # warn rather than error so that configs written for newer Coconut versions still work
            logger.warn(
                "ignoring unknown option " + repr(raw_key) + " in [tool.coconut] of " + repr(filepath),
                extra="valid options are: " + ", ".join(sorted(project_config_keys)),
            )
            continue
        if project_config_keys[key] is bool:
            if not isinstance(value, bool):
                raise CoconutException("option " + repr(raw_key) + " in [tool.coconut] of " + repr(filepath) + " must be true or false")
        elif project_config_keys[key] is int:
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise CoconutException(
                    "option " + repr(raw_key) + " in [tool.coconut] of " + repr(filepath) + " must be a positive integer",
                    extra="e.g. " + key + " = 100",
                )
        elif not isinstance(value, (str, py_str)):
            raise CoconutException(
                "option " + repr(raw_key) + " in [tool.coconut] of " + repr(filepath) + " must be a string",
                extra='e.g. target = "3.10"',
            )
        config[key.replace("-", "_")] = value

    _config_cache[filepath] = (mtime, config)
    return dict(config)


def find_project_config_file(path):
    """Find the pyproject.toml that applies to the given file or directory, if any.

    As with other tools, the nearest pyproject.toml (searching upwards) marks the project
    root, even if it has no [tool.coconut] table."""
    dirpath = os.path.abspath(path)
    if not os.path.isdir(dirpath):
        dirpath = os.path.dirname(dirpath)
    while True:
        filepath = os.path.join(dirpath, project_config_file)
        if os.path.isfile(filepath):
            return filepath
        parent = os.path.dirname(dirpath)
        # installed packages (e.g. in a virtualenv inside a project) aren't part of the enclosing project
        if parent == dirpath or os.path.basename(dirpath) in project_config_boundaries:
            return None
        dirpath = parent


def find_project_import_dirs(path):
    """Get the directories that Pyright looks for modules in when it checks the project that the given file or directory is in, if it's
    in one and isn't told where to look: the project's own, and any src folder in it."""
    filepath = find_project_config_file(path)
    if filepath is None:
        return []
    project_dir = os.path.dirname(filepath)
    src_dir = os.path.join(project_dir, "src")
    return [project_dir] + ([src_dir] if os.path.isdir(src_dir) else [])


def project_config_turn_off(key):
    """What to do to turn off the given option when the project configuration turned it on, for error messages."""
    return "remove '" + key + "' from [tool.coconut] in " + project_config_file


def find_project_config(path):
    """Get the [tool.coconut] configuration that applies to the given file or directory."""
    filepath = find_project_config_file(path)
    if filepath is None:
        return {}
    return load_project_config(filepath)
