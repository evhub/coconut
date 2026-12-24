#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Fred Buchanan, Claude
License: Apache 2.0
Description: Handles interfacing with watchdog to make --watch work.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import sys

from functools import partial

from coconut.terminal import logger
from coconut.exceptions import CoconutException
from coconut.constants import package_name, code_exts

try:
    from watchdog.events import FileSystemEventHandler
    # import Observer to provide it for others to import
    from watchdog.observers import Observer  # NOQA
except ImportError:
    raise CoconutException(
        "--watch flag requires watchdog library",
        extra="run '{python} -m pip install {package}[watch]' to fix".format(python=sys.executable, package=package_name),
    )

# -----------------------------------------------------------------------------------------------------------------------
# CLASSES:
# -----------------------------------------------------------------------------------------------------------------------


class RecompilationWatcher(FileSystemEventHandler):
    """Watcher that recompiles modified files, and calls note_removed when any are deleted or renamed."""

    def __init__(self, recompile, note_removed, *args, **kwargs):
        super(RecompilationWatcher, self).__init__()
        self.recompile = recompile
        self.note_removed = note_removed
        self.args = args
        self.kwargs = kwargs
        self.saw = set()
        self.saw_twice = set()

    def on_modified(self, event):
        """Handle a file modified event."""
        self.handle(event.src_path)

    def on_created(self, event):
        """Handle a file created event."""
        self.handle(event.src_path)

    def on_moved(self, event):
        """Handle a file moved event (as when an editor saves a file by writing a temporary file and then renaming it
        to the file's name, or when a file is renamed to have a source file extension)."""
        self.handle_removed(event)
        self.handle(event.dest_path)

    def on_deleted(self, event):
        """Handle a file deleted event."""
        self.handle_removed(event)

    def handle_removed(self, event):
        """Handle there no longer being anything at the path that the given event is for."""
        if event.is_directory or os.path.splitext(event.src_path)[1] in code_exts:
            self.note_removed()

    def handle(self, path):
        """Handle a potential recompilation event for the given path."""
        if path in self.saw:
            logger.log("Skipping watch event for: " + repr(path) + "\n\t(currently compiling: " + repr(self.saw) + ")")
            self.saw_twice.add(path)
        else:
            logger.log("Handling watch event for: " + repr(path) + "\n\t(currently compiling: " + repr(self.saw) + ")")
            self.saw.add(path)
            self.saw_twice.discard(path)
            self.recompile(path, callback=partial(self.callback, path), *self.args, **self.kwargs)

    def callback(self, path):
        """Callback for after recompiling the given path."""
        self.saw.discard(path)
        if path in self.saw_twice:
            logger.log("Submitting deferred watch event for: " + repr(path) + "\n\t(currently deferred: " + repr(self.saw_twice) + ")")
            self.saw_twice.discard(path)
            self.handle(path)
