#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Conversion between file paths and file:// URIs, and which encoding a file is in.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import io
import os
import re
import sys
import tokenize

try:
    from urllib.parse import quote, unquote, urlparse
except ImportError:  # pragma: no cover
    from urllib import quote, unquote
    from urlparse import urlparse

IS_WINDOWS = sys.platform == "win32"


def source_encoding(path):
    """What encoding the source file at the given path is in, which is UTF-8 unless a comment on one of its first two lines says
    something else, as in Python (see PEP 263). Raises an OSError if it can't be read."""
    with open(path, "rb") as f:
        try:
            encoding = tokenize.detect_encoding(f.readline)[0]
            io.TextIOWrapper(f, encoding=encoding)
        except (SyntaxError, LookupError):  # (if it doesn't exist or isn't for text, which is an error once it's compiled)
            return "utf-8"
    # (Coconut's own encoding, for Coconut code in a Python file, compiles what's in it)
    return "utf-8" if encoding.startswith("coconut") else encoding


def uri_to_path(uri):
    """Convert a file:// URI to a local path; returns None for other schemes."""
    if not uri or not uri.startswith("file:"):
        return None
    parsed = urlparse(uri)
    path = unquote(parsed.path)
    if parsed.netloc:
        # UNC path
        path = "//" + parsed.netloc + path
    if re.match(r"^/[A-Za-z]:", path):
        path = path[1:]
    if IS_WINDOWS:
        path = path.replace("/", "\\")
    return os.path.normpath(path) if path else None


def path_to_uri(path):
    path = os.path.abspath(path)
    if IS_WINDOWS:
        path = path.replace("\\", "/")
    if re.match(r"^[A-Za-z]:", path):
        path = "/" + path
    if path.startswith("//"):
        return "file:" + quote(path)
    return "file://" + quote(path)
