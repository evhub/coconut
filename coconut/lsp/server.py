#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: The Coconut language server.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import copy
import gc
import os
import re
import sys
import difflib
import threading
import time
import traceback
from collections import OrderedDict, deque

from coconut.util import split_lines
from coconut.lsp import docs, read_ahead
from coconut.lsp.compiler import (
    DEFAULT_SETTINGS,
    SEVERITY_ERROR,
    coconut_install_info,
    first_error_line,
    make_range,
    project_settings,
    repair_source,
    undefined_name_regex,
)
from coconut.lsp.folding import folding_ranges, merged_folds, selection_range
from coconut.lsp.hints import HintFinder
from coconut.lsp.imports import remove_import
from coconut.lsp.intel import ANALYSIS_LOCK, Analyzer, coconut_source_for, forget_parsed, jedi_available
from coconut.lsp.notebook import Cell, Layout, cell_diagnostics, combine, compile_cells, notebook_diagnostics, shifted
from coconut.lsp.protocol import (
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    REQUEST_CANCELLED,
    REQUEST_FAILED,
    SERVER_NOT_INITIALIZED,
    LOG_FILE,
    ResponseError,
    log,
    stdio_connection,
)
from coconut.lsp.pyright_server import PyrightServers
from coconut.lsp.refactor import EXTRACT, INLINE, REWRITE, Refactorer
from coconut.lsp.resolve import Cancelled, Files
from coconut.lsp.semantic import TOKEN_MODIFIERS, TOKEN_TYPES, Highlighter, encode_tokens, merged_marks, token_edits
from coconut.lsp.sourcemap import CompiledDocument, LineDiff, word_at
from coconut.lsp.symbols import WorkspaceIndex, document_symbols, fit_to_source, flatten_symbols
from coconut.lsp.overlay import Overlay
from coconut.lsp.uris import path_to_uri, uri_to_path
from coconut.lsp.worker import CompileCancelled, CompileTimeout, WorkerClient, collect_garbage, prepare_to_exit, release_memory

TEXT_SYNC_FULL = 1
ASTRAL_RE = re.compile(u"[\U00010000-\U0010FFFF]")
# how long to wait for more changes before compiling, which is less for what compiles quickly
CHANGE_DEBOUNCE = 0.35
MIN_CHANGE_DEBOUNCE = 0.2
# how much longer a compile that a newer change has made pointless has to be going to take to be stopped, since what stops it is starting the
#  worker again (which takes about 0.3 seconds, and the next compile takes a bit longer)
MIN_TIME_SAVED = 1.0
# how long looking for the errors after the first one has to have been going on to be stopped by a change, since the first one of the changed
#  document has to wait for it, and the longer it's taken, the longer it probably will
MAX_FINDING_OTHERS_TIME = 0.5
# how old the last result of compiling a document can be (or how many times as long as compiling it takes, if that's more) for one to be
#  stopped, so that what's known about it doesn't get too old while someone keeps typing
MAX_RESULT_AGE = 5.0
MAX_RESULT_AGE_FACTOR = 3
MAX_REPAIRS = 3
FIRST_COMPILE_WAIT = 5.0
FORMAT_TIMEOUT = 120.0
REPAIR_TIME_BUDGET = 4.0
PREPARE_RENAME_TIME = 2.0
ASK_AGAIN_AFTER = 0.2
KEEP_FOUND_FOR = 2.0
MAX_ASK_AGAIN = 3
# how long there have to have been no messages for before doing what no one's waiting for
IDLE_TIME = 0.3
LONG_IDLE_TIME = 2.0  # (for what would hold up anything that's asked for while it's being done)
READ_AHEAD_POLL = 0.1
# how often to give back memory, and how long what's been read from files has to not have been used for to be forgotten then
FORGET_EVERY = 120
FORGET_AFTER = 300
# how often to look for garbage everywhere, so that Python doesn't have to do it while someone's typing
COLLECT_EVERY = 60
MESSAGE_ERROR = 1
MESSAGE_WARNING = 2
MESSAGE_INFO = 3


def type_checking(settings):
    """Whether the given settings enable type checking (with Pyright or mypy)."""
    return bool(settings.get("pyright") or settings.get("mypy"))


def flatten_settings(settings):
    """Accept {coconut: {target, strict, languageServer: {lint}}} or already-flat dicts."""
    if not isinstance(settings, dict):
        return {}
    if isinstance(settings.get("coconut"), dict):
        settings = settings["coconut"]
    flat = {}
    for key, value in settings.items():
        if key == "languageServer" and isinstance(value, dict):
            flat.update(flatten_settings(value))
        else:
            flat[key] = value
    return flat


class Document(object):

    def __init__(self, uri, path, text, version):
        self.uri = uri
        self.path = path
        self.text = text
        self.version = version
        self.good = None  # last successful CompiledDocument
        self.good_version = None
        self.compiled_version = None  # version of the last compile attempt
        self.diagnostics = []
        self.all_errors = None  # (the last text that more than one syntax error was found in, those errors)
        self.needs_compile = True
        self.compile_after = 0.0
        self.changed_at = 0.0
        self.compile_time = CHANGE_DEBOUNCE  # how long the last compile took
        self.good_compile_time = 0.0  # how long the last one that succeeded took
        self.finding_others = False  # whether the errors after the first one are being looked for (see show_all_errors)
        self.compiled_at = 0.0  # when the last one was done
        self.is_read_ahead = False  # whether what completing a name in it needs has been read (see read_ahead)
        self.compiled_event = threading.Event()
        self.mypy_diagnostics = []
        self.mypy_source = None  # the text mypy_diagnostics were computed for
        self.good_marks = {}  # for semanticTokens, inlayHint, and foldingRange, the last text that compiled that they were found for, and what they were
        self.sent_tokens = ("", ())  # the id of the last semantic tokens that were sent, and what they were
        self.outdated_marks = set()  # which of them would be different if the text compiles
        self.partial_marks = {}  # for each of them, the last text that there wasn't enough time to find everything in, and how often

    def checkable(self):
        """Whether there's compiled code for the current text that a type checker could check."""
        return self.good is not None and self.good_version == self.version


class NotebookDocument(Document):
    """The cells of a notebook, put together into one document (see notebook.py)."""

    def __init__(self, uri, path, cells):
        # (it has a path of its own, since what's in the file at the notebook's isn't Coconut code)
        super(NotebookDocument, self).__init__(path_to_uri(path), path, "", 0)
        self.notebook_uri = uri
        self.repaired_version = None  # the last version that compiled without the cells that don't
        self.errors = {}  # index of a cell -> the error in it, as of compiled_version
        self.known_errors = {}  # what compile_cells has found out about cells that don't compile
        self.shown = {}  # the URI of each cell -> the diagnostics that are shown in it
        self.found = {}  # what's been found for all of the cells, for a method that's asked for about each one
        self.set_cells(cells)

    def set_cells(self, cells):
        self.layout = Layout(cells)
        self.text = combine([cell.lines for cell in cells])
        self.version += 1

    def checkable(self):
        return self.good is not None and self.repaired_version == self.version


class CoconutLanguageServer(object):

    def __init__(self, conn, compiler=None, default_settings=None):
        self.conn = conn
        self.compiler = compiler or WorkerClient()
        self.docs = {}
        self.notebooks = {}  # the NotebookDocument for each open notebook's URI
        self.cells = {}  # the NotebookDocument that the cell with each URI is in
        self.cond = threading.Condition()
        self.default_settings = dict(DEFAULT_SETTINGS, **(default_settings or {}))
        self.settings = dict(self.default_settings)
        self.python = None
        # settings set on the command line (which are what clearing them in the editor goes back to) or by the editor, which take
        #  precedence over the project configuration
        self.default_explicit_settings = set(default_settings or ())
        self.explicit_settings = set(self.default_explicit_settings)
        self.roots = []
        self.initialized = False
        self.shutting_down = False
        self.exit_code = None
        self.index = WorkspaceIndex()
        self.overlay = Overlay(self.compile_for_overlay, get_settings=lambda: self.settings)
        self.files = Files(coconut_source_for)
        self.info = None
        self.reported_fatal = False
        self.shows_status = False  # whether the client says itself what's wrong with the Coconut installation, going by coconut/status
        self.compile_thread = threading.Thread(target=self.compile_loop, name="coconut-compile")
        self.compile_thread.daemon = True
        self.is_compiling = False
        self.has_garbage = False  # whether anything has been compiled since the last time that the worker gave back memory
        self.to_prepare = OrderedDict()  # the URI of each document whose imports haven't been looked at since it was last compiled -> its text
        self.prepare_cond = threading.Condition()
        self.reading_ahead = None  # the process that's reading ahead, if that's ever been done
        self.prepare_thread = threading.Thread(target=self.prepare_loop, name="coconut-imports")
        self.prepare_thread.daemon = True
        self.mypy_queue = []
        self.mypy_cond = threading.Condition()
        self.mypy_thread = threading.Thread(target=self.mypy_loop, name="coconut-mypy")
        self.mypy_thread.daemon = True
        self.pyright_servers = PyrightServers()  # (which only starts any once there's something to check)
        self.dropped = None  # the URI of the document whose check was dropped, if that was the last one
        self.reported_no_mypy = set()  # the type checkers we've told the user aren't installed
        self.utf32 = False  # whether the client accepted UTF-32 (code point) positions
        self.refreshes = set()  # which of semanticTokens, inlayHint, and foldingRange the client can be told to ask for again
        self.token_cache = {}  # what's been found out about other files for semantic tokens
        self.initialized_event = threading.Event()
        self.handlers = {
            "initialize": self.on_initialize,
            "initialized": self.on_initialized,
            "shutdown": self.on_shutdown,
            "exit": self.on_exit,
            "$/cancelRequest": lambda params: None,  # (see read_loop)
            "$/setTrace": lambda params: None,
            "workspace/didChangeConfiguration": self.on_did_change_configuration,
            "workspace/didChangeWorkspaceFolders": self.on_did_change_workspace_folders,
            "workspace/didChangeWatchedFiles": lambda params: None,
            "workspace/symbol": self.on_workspace_symbol,
            "textDocument/didOpen": self.on_did_open,
            "textDocument/didChange": self.on_did_change,
            "textDocument/didSave": self.on_did_save,
            "textDocument/didClose": self.on_did_close,
            "notebookDocument/didOpen": self.on_did_open_notebook,
            "notebookDocument/didChange": self.on_did_change_notebook,
            "notebookDocument/didSave": self.on_did_save_notebook,
            "notebookDocument/didClose": self.on_did_close_notebook,
            "textDocument/hover": self.on_hover,
            "textDocument/completion": self.on_completion,
            "textDocument/signatureHelp": self.on_signature_help,
            "textDocument/definition": self.on_definition,
            "textDocument/declaration": self.on_definition,
            "textDocument/typeDefinition": self.on_type_definition,
            "textDocument/implementation": self.on_implementation,
            "textDocument/references": self.on_references,
            "textDocument/documentHighlight": self.on_document_highlight,
            "textDocument/documentSymbol": self.on_document_symbol,
            "textDocument/prepareRename": self.on_prepare_rename,
            "textDocument/rename": self.on_rename,
            "textDocument/codeAction": self.on_code_action,
            "textDocument/foldingRange": self.on_folding_range,
            "textDocument/selectionRange": self.on_selection_range,
            "textDocument/inlayHint": self.on_inlay_hint,
            "textDocument/semanticTokens/full": self.on_semantic_tokens,
            "textDocument/semanticTokens/full/delta": self.on_semantic_tokens,
            "textDocument/formatting": self.on_formatting,
            "textDocument/rangeFormatting": self.on_range_formatting,
            "textDocument/rangesFormatting": self.on_ranges_formatting,
            "coconut/compiled": self.on_compiled,
            "coconut/info": self.on_info,
        }
        # requests that look through the whole workspace, which are handled in threads of their own, as they can take a while
        self.slow_methods = ("textDocument/references", "textDocument/implementation", "textDocument/prepareRename", "textDocument/rename")
        self.running = set()  # the ids of the ones being handled that haven't been cancelled
        self.messages = deque()  # the messages that have been read but not handled yet
        self.messages_cond = threading.Condition()
        self.cancelled = set()  # the ids of the requests in there that have been cancelled
        self.last_message_at = 0.0

    # ------------------------------------------------------------------ main loop

    def run(self):
        self.compile_thread.start()
        self.prepare_thread.start()
        self.mypy_thread.start()
        reader = threading.Thread(target=self.read_loop, name="coconut-messages")
        reader.daemon = True
        reader.start()
        while self.exit_code is None:
            with self.messages_cond:
                while not self.messages:
                    self.messages_cond.wait()
                message = self.messages.popleft()
                is_cancelled = message is not None and "method" in message and "id" in message and message["id"] in self.cancelled
                if is_cancelled:
                    self.cancelled.discard(message["id"])
            if message is None:
                break
            if is_cancelled:
                self.conn.respond(message["id"], error={"code": REQUEST_CANCELLED, "message": "cancelled"})
            else:
                self.dispatch(message)
        self.pyright_servers.close()
        from coconut.lsp.typecheck import kill_running
        kill_running()
        self.stop_reading_ahead()
        self.compiler.close()
        return self.exit_code if self.exit_code is not None else (0 if self.shutting_down else 1)

    def read_loop(self):
        """Read messages while others are being handled, so that requests that are cancelled before their turn comes aren't handled."""
        is_done = False
        while not is_done:
            try:
                message = self.conn.read_message()
            except Exception:
                log("failed to read message:", traceback.format_exc())
                continue
            # (nothing comes after an exit, and a thread that's still reading when Python exits can keep it from doing so)
            is_done = message is None or message.get("method") == "exit"
            self.last_message_at = time.time()
            with self.messages_cond:
                if message is not None and message.get("method") == "$/cancelRequest":
                    self.cancel((message.get("params") or {}).get("id"))
                else:
                    self.messages.append(message)
                    self.messages_cond.notify_all()

    def cancel(self, msg_id):
        """Cancel a request, whether or not it's being handled yet."""
        self.running.discard(msg_id)
        if any(message is not None and "method" in message and "id" in message and message["id"] == msg_id for message in self.messages):
            self.cancelled.add(msg_id)

    def dispatch(self, message):
        if LOG_FILE:
            log("<-", message.get("method", "response"), message.get("id", ""))
        if "method" not in message:
            self.conn.handle_response(message)
            return
        method = message["method"]
        msg_id = message.get("id")
        params = message.get("params") or {}
        handler = self.handlers.get(method)
        is_request = "id" in message
        if handler is None:
            if is_request:
                self.conn.respond(msg_id, error={"code": METHOD_NOT_FOUND, "message": "unknown method " + method})
            return
        if is_request and not self.initialized and method not in ("initialize", "shutdown"):
            self.conn.respond(msg_id, error={"code": SERVER_NOT_INITIALIZED, "message": "server not initialized"})
            return
        if is_request and method in self.slow_methods:
            self.running.add(msg_id)
            thread = threading.Thread(
                target=self.handle, args=(method, lambda params: handler(params, lambda: msg_id not in self.running), params, msg_id, True), name=method,
            )
            thread.daemon = True
            thread.start()
        else:
            with ANALYSIS_LOCK:
                self.handle(method, handler, params, msg_id, is_request)

    def handle(self, method, handler, params, msg_id, is_request):
        """Call the handler for a message, and respond with its result."""
        try:
            uri = (params.get("textDocument") or {}).get("uri")
            notebook = self.cells.get(uri)
            if notebook is not None:
                result = self.handle_cell(method, handler, params, notebook, uri)
            else:
                result = handler(params)
                if result is not None and not method.startswith(("initialize", "coconut/")):
                    result = self.to_cells(self.encode_positions(result, uri))
            if is_request:
                self.conn.respond(msg_id, result)
        except ResponseError as err:
            if is_request:
                self.conn.respond(msg_id, error={"code": err.code, "message": self.describe_cells(err.message)})
        except Cancelled:
            self.conn.respond(msg_id, error={"code": REQUEST_CANCELLED, "message": "cancelled"})
        except Exception as err:
            log("error handling {m}:".format(m=method), traceback.format_exc())
            if is_request:
                self.conn.respond(msg_id, error={"code": REQUEST_FAILED, "message": "{t}: {e}".format(t=type(err).__name__, e=err)})
        finally:
            self.running.discard(msg_id)

    # ------------------------------------------------------------------ lifecycle

    def on_initialize(self, params):
        self.initialized = True
        roots = []
        for folder in params.get("workspaceFolders") or []:
            path = uri_to_path(folder.get("uri", ""))
            if path:
                roots.append(path)
        if not roots:
            if params.get("rootUri"):
                roots.append(uri_to_path(params["rootUri"]))
            elif params.get("rootPath"):
                roots.append(params["rootPath"])
        self.roots = [r for r in roots if r]
        self.update_settings(params.get("initializationOptions"))
        self.shows_status = flatten_settings(params.get("initializationOptions")).get("showsStatus") is True
        capabilities = params.get("capabilities") or {}
        encodings = (capabilities.get("general") or {}).get("positionEncodings") or []
        self.utf32 = "utf-32" in encodings
        self.refreshes = set(
            name for name in ("semanticTokens", "inlayHint", "foldingRange")
            if ((capabilities.get("workspace") or {}).get(name) or {}).get("refreshSupport")
        )
        return {
            "capabilities": {
                "positionEncoding": "utf-32" if self.utf32 else "utf-16",
                "textDocumentSync": {"openClose": True, "change": TEXT_SYNC_FULL, "save": {"includeText": False}},
                "notebookDocumentSync": {"notebookSelector": [{"notebook": "*", "cells": [{"language": "coconut"}]}], "save": True},
                "hoverProvider": True,
                "completionProvider": {"triggerCharacters": ["."], "resolveProvider": False},
                "signatureHelpProvider": {"triggerCharacters": ["(", ","], "retriggerCharacters": [","]},
                "definitionProvider": True,
                "declarationProvider": True,
                "typeDefinitionProvider": True,
                "implementationProvider": True,
                "referencesProvider": True,
                "documentHighlightProvider": True,
                "documentSymbolProvider": True,
                "workspaceSymbolProvider": True,
                "renameProvider": {"prepareProvider": True},
                "codeActionProvider": {"codeActionKinds": ["quickfix", "refactor.extract", "refactor.inline", "refactor.rewrite", "source.fixAll"]},
                "foldingRangeProvider": True,
                "selectionRangeProvider": True,
                "inlayHintProvider": True,
                "semanticTokensProvider": {
                    "legend": {"tokenTypes": list(TOKEN_TYPES), "tokenModifiers": list(TOKEN_MODIFIERS)},
                    "full": {"delta": True},
                },
                "documentFormattingProvider": True,
                "documentRangeFormattingProvider": {"rangesSupport": True},
                "workspace": {"workspaceFolders": {"supported": True, "changeNotifications": True}},
            },
            "serverInfo": {"name": "coconut-lsp", "version": VERSION_STR},
        }

    def on_initialized(self, params):
        self.initialized_event.set()
        with self.cond:
            self.cond.notify_all()

    def on_shutdown(self, params):
        self.shutting_down = True
        with self.cond:
            self.cond.notify_all()
        with self.mypy_cond:
            self.mypy_cond.notify_all()
        with self.prepare_cond:
            self.prepare_cond.notify_all()
        return None

    def on_exit(self, params):
        self.exit_code = 0 if self.shutting_down else 1

    def update_settings(self, raw):
        flat = flatten_settings(raw)
        new = dict(self.settings)
        explicit = set(self.explicit_settings)
        for key in DEFAULT_SETTINGS:
            if key in flat and flat[key] is not None and flat[key] != "":
                new[key] = flat[key]
                explicit.add(key)
            elif key in flat:  # (it's been cleared in the editor)
                new[key] = self.default_settings[key]
                if key not in self.default_explicit_settings:
                    explicit.discard(key)
        # (what error messages say to do about them)
        new.pop("how_to_turn_off", None)
        set_in_editor = [key for key in ("strict", "pure") if new[key] and not self.default_settings[key]]
        if set_in_editor:
            new["how_to_turn_off"] = {key: "turn off '" + key + "' in your editor's settings" for key in set_in_editor}
        if "compileTimeout" in flat:
            try:
                self.compiler.timeout = float(flat["compileTimeout"])
            except (TypeError, ValueError):
                pass
        changed = new != self.settings or explicit != self.explicit_settings
        self.settings = new
        self.explicit_settings = explicit
        # (the interpreter or environment whose packages the code uses, if not found automatically; it isn't a
        #  compiler setting, so it's kept separately, and it can't be set by a project's configuration)
        if "python" in flat and (isinstance(flat["python"], str) or flat["python"] is None):
            python = flat["python"] or None
            if python != self.python:
                self.python = python
                changed = True
        return changed

    def on_did_change_configuration(self, params):
        if self.update_settings(params.get("settings")):
            with self.cond:
                docs = list(self.docs.values())
                for doc in docs:
                    doc.needs_compile = True
                    doc.compile_after = 0
                    if not type_checking(self.settings):
                        doc.mypy_diagnostics = []
                    if isinstance(doc, NotebookDocument):
                        doc.known_errors = {}
                self.cond.notify_all()
            for doc in docs:
                self.request_mypy(doc)

    def on_did_change_workspace_folders(self, params):
        event = params.get("event") or {}
        removed = set(uri_to_path(f["uri"]) for f in event.get("removed", []))
        self.roots = [r for r in self.roots if r not in removed]
        for f in event.get("added", []):
            self.roots.append(uri_to_path(f["uri"]))

    # ------------------------------------------------------------------ document sync

    def doc_path(self, uri):
        path = uri_to_path(uri)
        if path:
            return path
        base = self.roots[0] if self.roots else os.getcwd()
        name = re.sub(r"\W+", "_", uri.split(":", 1)[-1]) or "untitled"
        return os.path.join(base, name + ".coco")

    def schedule(self, doc, delay):
        doc.needs_compile = True
        doc.compile_after = time.time() + delay
        doc.compiled_event.clear()
        self.cond.notify_all()

    def schedule_change(self, doc):
        """Schedule compiling a document that was changed."""
        doc.changed_at = time.time()
        self.schedule(doc, min(MIN_CHANGE_DEBOUNCE + doc.compile_time, CHANGE_DEBOUNCE))
        # (stop compiling an earlier version of it, if that would hold this up)
        spent = self.compiler.time_spent(doc)
        if spent is not None and doc.finding_others and spent > MAX_FINDING_OTHERS_TIME:
            self.compiler.cancel(doc)
        elif spent is not None and doc.good_compile_time - spent > MIN_TIME_SAVED:
            max_age = max(MAX_RESULT_AGE, MAX_RESULT_AGE_FACTOR * doc.good_compile_time)
            if time.time() - doc.compiled_at < max_age:
                self.compiler.cancel(doc)

    def on_did_open(self, params):
        td = params["textDocument"]
        with self.cond:
            doc = Document(td["uri"], self.doc_path(td["uri"]), td.get("text", ""), td.get("version"))
            self.docs[td["uri"]] = doc
            self.schedule(doc, 0)
        self.request_mypy(doc)

    def on_did_change(self, params):
        td = params["textDocument"]
        with self.cond:
            doc = self.docs.get(td["uri"])
            if doc is None:
                return
            for change in params.get("contentChanges", []):
                if "range" in change:
                    doc.text = apply_edit(doc.text, change["range"], change["text"], self.utf32)
                else:
                    doc.text = change["text"]
            doc.version = td.get("version")
            self.schedule_change(doc)

    def on_did_save(self, params):
        with self.cond:
            doc = self.docs.get(params["textDocument"]["uri"])
            if doc is not None and doc.compiled_version != doc.version:
                self.schedule(doc, 0)
        if doc is not None:
            self.request_mypy(doc)

    def on_did_close(self, params):
        uri = params["textDocument"]["uri"]
        with self.cond:
            doc = self.docs.pop(uri, None)
            if doc is not None:
                doc.compiled_event.set()  # unblock anything waiting on this document
            self.conn.notify("textDocument/publishDiagnostics", {"uri": uri, "diagnostics": []})

    # ------------------------------------------------------------------ notebooks

    def on_did_open_notebook(self, params):
        notebook = params["notebookDocument"]
        texts = dict((td["uri"], td) for td in params.get("cellTextDocuments", []))
        path = self.doc_path(notebook["uri"])
        doc = NotebookDocument(
            notebook["uri"],
            path if path.endswith(".coco") else path + ".coco",
            [new_cell(texts[cell["document"]]) for cell in notebook.get("cells", []) if cell["document"] in texts],
        )
        with self.cond:
            self.docs[doc.uri] = self.notebooks[notebook["uri"]] = doc
            self.cells.update((cell.uri, doc) for cell in doc.layout.cells)
            self.schedule(doc, 0)
        self.request_mypy(doc)

    def on_did_change_notebook(self, params):
        changes = (params.get("change") or {}).get("cells") or {}
        with self.cond:
            doc = self.notebooks.get(params["notebookDocument"]["uri"])
            if doc is None or not (changes.get("structure") or changes.get("textContent")):
                return
            cells = list(doc.layout.cells)
            structure = changes.get("structure")
            if structure:
                # (cells that are only moved stay as they are)
                known = dict((cell.uri, cell) for cell in cells)
                known.update((td["uri"], new_cell(td)) for td in structure.get("didOpen") or [])
                array = structure["array"]
                cells[array["start"]:array["start"] + array["deleteCount"]] = [
                    known[cell["document"]] for cell in array.get("cells") or [] if cell["document"] in known
                ]
            for changed in changes.get("textContent") or []:
                td = changed["document"]
                for i, cell in enumerate(cells):
                    if cell.uri == td["uri"]:
                        text = cell.text
                        for change in changed["changes"]:
                            text = apply_edit(text, change["range"], change["text"], self.utf32) if "range" in change else change["text"]
                        cells[i] = Cell(cell.uri, cell.language, text, td.get("version"))
            if cells == doc.layout.cells:
                # (such as when a cell has only been run)
                return
            removed = set(cell.uri for cell in doc.layout.cells) - set(cell.uri for cell in cells)
            doc.set_cells(cells)
            for uri in removed:
                self.cells.pop(uri, None)
                self.show_in_cell(doc, uri, None, [])
            self.cells.update((cell.uri, doc) for cell in cells)
            self.schedule_change(doc)

    def on_did_save_notebook(self, params):
        doc = self.notebooks.get(params["notebookDocument"]["uri"])
        if doc is not None:
            self.on_did_save({"textDocument": {"uri": doc.uri}})

    def on_did_close_notebook(self, params):
        with self.cond:
            doc = self.notebooks.pop(params["notebookDocument"]["uri"], None)
            if doc is None:
                return
            self.docs.pop(doc.uri, None)
            doc.compiled_event.set()  # unblock anything waiting on this document
            for cell in doc.layout.cells:
                self.cells.pop(cell.uri, None)
                self.show_in_cell(doc, cell.uri, None, [])

    def show_in_cell(self, doc, uri, version, diagnostics):
        """Publish the diagnostics for a cell, if they aren't what's already shown in it."""
        if doc.shown.get(uri) != diagnostics:
            doc.shown[uri] = diagnostics
            self.conn.notify("textDocument/publishDiagnostics", dict({"uri": uri, "diagnostics": diagnostics}, **({"version": version} if version is not None else {})))

    def handle_cell(self, method, handler, params, doc, uri):
        """Call the handler for a message about a cell, with the positions in it and in its result being the ones in the document that the
        cells are put together into."""
        layout = doc.layout
        i = layout.index_of(uri)
        if i is None:
            raise ResponseError(INVALID_PARAMS, "cell not open: " + uri)
        cell, first = layout.cells[i], layout.firsts[i]
        if method.startswith("coconut/"):
            result = handler(dict(params, textDocument={"uri": doc.uri}))
            result["errors"] = [dict(error, range=rng) for error in result["errors"] for rng in [layout.range_in(i, error["range"])] if rng is not None]
            # (the compiled code is that of all of the cells, so this is what its line comments are about)
            result["cellStarts"] = dict((cell.uri, start) for cell, start in zip(layout.cells, layout.firsts))
            return result
        if method.endswith("ormatting"):
            return self.format_cell(method, params, doc, layout, i)
        position = params.get("position")
        if cell.start is None or position is not None and cell.is_masked(position["line"], position["character"]):
            return None
        params = dict(shifted(params, first), textDocument={"uri": doc.uri}, cellLines=(first + cell.start, layout.last(i)))
        if method.startswith("textDocument/semanticTokens"):
            tokens = self.for_all_cells(doc, "semanticTokens", lambda: self.semantic_tokens(doc))
            tokens = [
                (token[0] - first,) + tuple(token[1:]) for token in tokens
                if first <= token[0] <= layout.last(i) and not cell.is_masked(token[0] - first, token[1])
            ]
            return {"data": encode_tokens(tokens, "\n".join(cell.source_lines), not self.utf32)}
        if method in ("textDocument/documentSymbol", "textDocument/foldingRange", "textDocument/inlayHint"):
            wanted = params.get("range")
            all_params = dict(params, range=make_range(0, 0, len(doc.text), 0))
            result = self.for_all_cells(doc, method.split("/")[-1], lambda: self.encode_positions(handler(all_params), doc.uri))
            if method == "textDocument/documentSymbol":
                return layout.symbols(i, result)
            if method == "textDocument/foldingRange":
                return [
                    dict(fold, startLine=fold["startLine"] - first, endLine=min(fold["endLine"], layout.last(i)) - first)
                    for fold in result if first <= fold["startLine"] < min(fold["endLine"], layout.last(i))
                ]
            return shifted([
                hint for hint in result
                if max(first, wanted["start"]["line"]) <= hint["position"]["line"] <= min(layout.last(i), wanted["end"]["line"])
            ], -first)
        result = handler(params)
        if result is None or method in ("textDocument/completion", "textDocument/signatureHelp"):
            return result
        result = self.encode_positions(result, doc.uri)
        if method == "textDocument/documentHighlight":
            return layout.ranges_in(i, result)
        if method == "textDocument/selectionRange":
            return [layout.selection_in(i, selection) for selection in result]
        if method == "textDocument/codeAction":
            actions = self.to_cells(result)
            return [dict(action, diagnostics=shifted(action["diagnostics"], -first)) if "diagnostics" in action else action for action in actions]
        if "range" in result and "uri" not in result:
            return next(iter(layout.ranges_in(i, [result])), None)
        return self.to_cells(result)

    def for_all_cells(self, doc, name, find):
        """Get what find finds for all of the cells of a notebook at once, for editors that then ask for the same about each cell."""
        text, good = doc.text, doc.good
        found_text, found_good, when, found = doc.found.get(name, (None, None, 0, None))
        if found_text == text and found_good is good and time.time() - when < KEEP_FOUND_FOR:
            return found
        found = find()
        # (if there wasn't enough time to find everything, the editor is told to ask again)
        if doc.partial_marks.get(name, (None, 0))[0] != text:
            doc.found[name] = text, good, time.time(), found
        return found

    def to_cells(self, obj):
        """Replace the locations and edits in a result that are in what the cells of a notebook are put together into with ones in those
        cells (leaving out what's in none of them)."""
        if not self.notebooks:
            return obj
        if isinstance(obj, list):
            return [new for new in (self.to_cells(item) for item in obj) if new is not None]
        if not isinstance(obj, dict):
            return obj
        doc = self.docs.get(obj.get("uri"))
        if isinstance(doc, NotebookDocument) and "range" in obj:
            return doc.layout.location(obj)
        for key in ("location", "edit"):
            if isinstance(obj.get(key), dict):
                new = self.to_cells(obj[key])
                return dict(obj, **{key: new}) if new is not None else None
        if isinstance(obj.get("changes"), dict):
            changes = OrderedDict()
            for uri, edits in obj["changes"].items():
                doc = self.docs.get(uri)
                cell_edits = doc.layout.edits(edits) if isinstance(doc, NotebookDocument) else {uri: edits}
                if cell_edits is None:
                    return None
                changes.update(cell_edits)
            return dict(obj, changes=changes)
        return obj

    def describe_cells(self, message):
        """Replace the lines of what the cells of a notebook are put together into, which don't mean anything to the user, in a message."""

        def describe(match):
            for doc in list(self.notebooks.values()):
                lines = doc.text.split("\n")
                if os.path.basename(doc.path) == match.group(1) + ".coco" and int(match.group(2)) <= len(lines):
                    return match.group(1) + " (in '" + lines[int(match.group(2)) - 1].strip() + "')"
            return match.group(0)

        return re.sub(r"([^\s/\\]+\.ipynb)\.coco:(\d+)", describe, message)

    def format_cell(self, method, params, doc, layout, i):
        """Format a cell, or only the statements in the given ranges of it."""
        cell = layout.cells[i]
        if cell.start is None:
            return None
        operators = [op for other in layout.cells[:i] for op in other.operators()]
        ranges = params.get("ranges") or ([params["range"]] if "range" in params else None)
        edits = self.format_text(
            cell.text, doc.path, [range_lines(rng) for rng in ranges] if ranges is not None else None,
            cell={"start": cell.start, "operators": list(OrderedDict.fromkeys(operators))},
        )
        return self.encode_positions(edits, cell.uri, {cell.uri: cell.source_lines if ASTRAL_RE.search(cell.text) else None})

    # ------------------------------------------------------------------ compilation

    def compile_loop(self):
        try:
            self.info = self.compiler.call("info", timeout=60)
        except Exception as err:
            # (the worker runs with this interpreter, so where Coconut is installed is the same here)
            self.info = dict(
                coconut_install_info(),
                coconut_version=None,
                coconut_error="{t}: {e}".format(t=type(err).__name__, e=err),
                python_executable=sys.executable,
            )
        # clients may only listen for notifications once initialization is complete
        self.initialized_event.wait(30)
        self.send_status()
        if self.info.get("coconut_version"):
            self.warm_up()
        while True:
            with self.cond:
                if self.shutting_down or self.exit_code is not None:
                    return
                now = time.time()
                due = None
                wait = None
                for doc in self.docs.values():
                    if doc.needs_compile:
                        remaining = doc.compile_after - now
                        # (starting with what's being worked on)
                        if remaining > 0:
                            wait = remaining if wait is None else min(wait, remaining)
                        elif due is None or doc.changed_at > due.changed_at:
                            due = doc
                if due is None:
                    self.cond.wait(wait if wait is not None else 1.0)
                    continue
                doc = due
                text, version = doc.text, doc.version
                layout = doc.layout if isinstance(doc, NotebookDocument) else None
                doc.needs_compile = False
                settings = dict(self.settings)
                self.is_compiling = True
            try:
                self.compile_document(doc, text, version, settings, layout)
            except CompileCancelled:
                # (so that it's ready once there haven't been any more changes for long enough)
                self.warm_up()
            finally:
                with self.cond:
                    self.is_compiling = False
                    self.has_garbage = True
                    self.cond.notify_all()

    def warm_up(self):
        """Get the compile worker ready, starting it if it isn't running."""
        try:
            self.compiler.call("warm_up", {"settings": self.settings}, timeout=120)
        except Exception:
            log("warm up failed:", traceback.format_exc())

    def compile_document(self, doc, text, version, settings, layout=None):
        """Compile a document (or, given the Layout of its cells, a notebook)."""
        started = time.time()
        good_text = text
        errors = {}
        known_errors = []
        config_diagnostics = []
        is_shown = False
        try:
            if layout is None:
                settings, config_diagnostics = project_settings(settings, doc.path, self.explicit_settings)
                # (so that looking for the rest of the errors doesn't hold up showing the first one)
                result = self.compile_text(doc, text, dict(settings, other_errors=False))
            else:
                # (as in the Coconut kernel, the project's configuration doesn't apply)
                known_errors = list(doc.known_errors)
                result, good_text, errors = compile_cells(
                    layout, lambda code: self.compile_text(doc, code, dict(settings, other_errors=False)), doc.known_errors, REPAIR_TIME_BUDGET,
                    lambda i, error: self.show_error(doc, layout, i, error),
                )
        except CompileCancelled:
            raise
        except CompileTimeout as err:
            result = {"compiled": None, "diagnostics": [{
                "range": make_range(0, 0, 0, 0), "severity": SEVERITY_ERROR, "source": "coconut",
                "message": "Coconut " + str(err) + " (see the coconut.languageServer.compileTimeout setting)",
            }]}
        except Exception as err:
            log("compile failed:", err)
            result = {"compiled": None, "diagnostics": []}
        good_compiled = result.get("compiled")
        if good_compiled is not None:
            doc.all_errors = None
        diagnostics = notebook_diagnostics(layout, result, errors) if layout is not None else result.get("diagnostics", [])
        doc.compile_time = time.time() - started
        slow = doc.compile_time > REPAIR_TIME_BUDGET / 2
        all_diagnostics = None
        if layout is None and good_compiled is None and not result.get("fatal") and not (slow and doc.good is not None):
            # (which can take a while longer)
            with self.cond:
                is_shown = self.docs.get(doc.uri) is doc and doc.version == version
                if is_shown:
                    doc.diagnostics = config_diagnostics + diagnostics + self.last_errors(doc, text, diagnostics)
                    self.publish(doc)
            good_text, good_compiled, all_diagnostics = self.repaired_compile(doc, text, version, result, settings, config_diagnostics)
        if result.get("fatal"):
            if not self.reported_fatal:
                self.reported_fatal = True
                if not self.shows_status:
                    self.conn.notify("window/showMessage", {"type": MESSAGE_WARNING, "message": result["fatal"]})
            self.send_status()
        with self.cond:
            if self.docs.get(doc.uri) is not doc:
                return
            if good_compiled is not None:
                try:
                    doc.good = CompiledDocument(good_text, good_compiled)
                    doc.good_version = version if good_text is text or layout is not None and not errors else None
                    if layout is not None:
                        doc.repaired_version = version
                except Exception:
                    log("failed to process compiled code:", traceback.format_exc())
            doc.compiled_version = version
            doc.compiled_at = time.time()
            current = doc.version == version
            if all_diagnostics is not None:
                diagnostics = all_diagnostics
            # (if it compiles once one line is replaced, there aren't any errors other than the first one)
            has_others = layout is None and all_diagnostics is None and good_compiled is None and result.get("could_be_others")
            if current:
                old_diagnostics = doc.diagnostics
                doc.diagnostics = config_diagnostics + diagnostics + (self.last_errors(doc, text, diagnostics) if has_others else [])
                if doc.diagnostics != old_diagnostics:
                    is_shown = False
                if layout is not None:
                    doc.errors = errors
                    if good_compiled is None and list(doc.known_errors) != known_errors:
                        # (it took too long to find everything that doesn't compile, but now some of that is known)
                        self.schedule(doc, 0)
                if not doc.needs_compile:
                    doc.compiled_event.set()
        if current:
            if not is_shown:
                self.publish(doc)
            self.conn.notify("coconut/compiled", {
                "uri": doc.uri if layout is None else doc.notebook_uri,
                "version": version,
                "success": result.get("compiled") is not None and not errors,
            })
            if doc.good_version == version:
                for name in sorted(self.refreshes & doc.outdated_marks):
                    self.conn.request("workspace/" + name + "/refresh")
                doc.outdated_marks = set()
        if jedi_available() and good_compiled is not None:
            with self.prepare_cond:
                self.to_prepare.pop(doc.uri, None)
                self.to_prepare[doc.uri] = text
                self.prepare_cond.notify_all()
        if current and has_others:
            self.show_all_errors(doc, text, version, settings, config_diagnostics)

    def show_all_errors(self, doc, text, version, settings, config_diagnostics):
        """Look for all of the syntax errors in a document whose first one is already shown, and show the rest too. Returns its
        diagnostics, or None if they weren't found."""
        if self.is_outdated(doc, version):
            return None
        doc.finding_others = True
        try:
            result = self.compile_text(doc, text, dict(settings, lint=False))
        except CompileCancelled:
            raise
        except Exception as err:
            log("looking for more errors failed:", err)
            return None
        finally:
            doc.finding_others = False
        diagnostics = result.get("diagnostics", [])
        with self.cond:
            if self.docs.get(doc.uri) is not doc:
                return None
            errors = [diag for diag in diagnostics if diag.get("severity") == SEVERITY_ERROR]
            doc.all_errors = (text, errors) if len(errors) > 1 else None
            if doc.version == version and doc.diagnostics != config_diagnostics + diagnostics:
                doc.diagnostics = config_diagnostics + diagnostics
                self.publish(doc)
        return diagnostics

    def last_errors(self, doc, text, diagnostics):
        """Get the errors to keep showing while looking for the rest of the errors after the first one (which the given diagnostics have), so
        that they don't disappear and come back every time that something else in the document is changed: those that were found the last
        time, if they're on lines that haven't changed since."""
        if doc.all_errors is None or not diagnostics:
            return []
        old_text, errors = doc.all_errors
        diff = LineDiff(split_lines(old_text), split_lines(text))
        found = set(diag["range"]["start"]["line"] for diag in diagnostics if diag.get("severity") == SEVERITY_ERROR)
        kept = []
        for diag in errors:
            rng = diag["range"]
            start, end = [diff.old_to_new(rng[key]["line"]) for key in ("start", "end")]
            if start is not None and end is not None and start not in found:
                kept.append(dict(diag, range=make_range(start, rng["start"]["character"], end, rng["end"]["character"]), data={}))
        return kept

    def is_outdated(self, doc, version):
        """Whether the given version of a document has been changed since, or is going to be compiled again anyway."""
        with self.cond:
            return self.docs.get(doc.uri) is not doc or doc.version != version or doc.needs_compile

    def compile_text(self, doc, text, settings):
        """Compile a version of the text of a document, raising CompileCancelled if a change to it makes that pointless."""
        started = time.time()
        result = self.compiler.call("compile", {"code": text, "settings": settings}, job=doc)
        if result.get("compiled") is not None:
            doc.good_compile_time = time.time() - started
        return result

    def show_error(self, doc, layout, i, error):
        """Show an error that's been found in a cell, while the rest of the notebook is still being compiled."""
        with self.cond:
            if self.docs.get(doc.uri) is doc and doc.layout is layout:
                error = shifted(self.encode_positions(copy.deepcopy(error), doc.uri), -layout.firsts[i])
                self.show_in_cell(doc, layout.cells[i].uri, layout.cells[i].version, [error])

    # ------------------------------------------------------------------ imports

    def prepare_loop(self):
        """Make what documents import available to jedi (starting with the ones that were compiled last), and then do what there's only time
        for while nothing else is happening."""
        to_read_ahead = OrderedDict()  # the URI of each document that jedi hasn't read what it uses for -> its text
        is_cleaned = False
        forget_at = collect_at = 0
        while not self.shutting_down and self.exit_code is None:
            with self.prepare_cond:
                if not self.to_prepare and not to_read_ahead:
                    self.prepare_cond.wait(max(min(forget_at, collect_at) - time.time(), LONG_IDLE_TIME))
                uri, text = self.to_prepare.popitem() if self.to_prepare else (None, None)
            try:
                doc = self.docs.get(uri)
                if doc is not None:
                    self.overlay.prepare(doc.path, text, self.roots)
                    if not doc.is_read_ahead:
                        to_read_ahead.pop(uri, None)
                        to_read_ahead[uri] = text
                elif to_read_ahead:
                    uri, text = to_read_ahead.popitem()
                    doc = self.docs.get(uri)
                    if doc is not None and not self.read_ahead(doc, text):
                        to_read_ahead[uri] = text
                elif time.time() >= min(forget_at, collect_at) and self.is_idle(LONG_IDLE_TIME):
                    if time.time() >= forget_at:
                        forget_at = time.time() + FORGET_EVERY
                        if not is_cleaned:
                            is_cleaned = True
                            self.overlay.clean_up(lambda: self.shutting_down or self.exit_code is not None)
                        self.forget_unused()
                    if self.last_message_at > collect_at - COLLECT_EVERY:  # (or else there's nothing new)
                        collect_garbage(freeze=True)
                    collect_at = time.time() + COLLECT_EVERY
            except Exception:
                log("failed to prepare imports:", traceback.format_exc())

    def is_idle(self, idle_time=IDLE_TIME):
        """Whether nothing has been asked for just now, and nothing needs to be compiled."""
        with self.cond:
            is_busy = not self.initialized_event.is_set() or self.is_compiling or any(doc.needs_compile for doc in self.docs.values())
        return not is_busy and not self.messages and time.time() - self.last_message_at > idle_time

    def read_ahead(self, doc, text):
        """Have jedi read what a document uses while nothing else is happening, since otherwise the first hover or completion in it can take
        seconds. Returns False if it has to be done again, since there's something else to do first."""
        self.reading_ahead = read_ahead.start(doc.path, text, self.roots, self.overlay, self.python)
        parts = None
        while True:
            while self.reading_ahead.poll() is None or not self.is_idle():
                is_closed = self.shutting_down or self.exit_code is not None or self.docs.get(doc.uri) is not doc
                if is_closed or self.to_prepare:
                    self.stop_reading_ahead()
                    return is_closed
                time.sleep(READ_AHEAD_POLL)
            with ANALYSIS_LOCK:
                if parts is None:
                    parts = self.analyzer(doc).read_ahead()
                if next(parts, self) is self:
                    break
        doc.is_read_ahead = True
        return True

    def stop_reading_ahead(self):
        if self.reading_ahead is not None and self.reading_ahead.poll() is None:
            self.reading_ahead.kill()
            self.reading_ahead.wait()

    def forget_unused(self):
        """Give back the memory that's used for files that nothing has needed for a while."""
        paths = [self.overlay.script_path(doc.path, self.roots) for doc in list(self.docs.values())]
        with ANALYSIS_LOCK:
            has_parsed, has_files = forget_parsed(FORGET_AFTER, paths), self.files.forget(FORGET_AFTER)
            if has_parsed or has_files:
                release_memory()
        if self.has_garbage:
            self.has_garbage = False
            self.compiler.call("release_memory")

    def publish(self, doc):
        """Publish the compiler/lint diagnostics plus any (line-adjusted) mypy diagnostics."""
        with self.cond:
            diagnostics = list(doc.diagnostics)
            version = doc.version
            if doc.mypy_diagnostics and doc.mypy_source is not None:
                diff = LineDiff(split_lines(doc.mypy_source), split_lines(doc.text))
                for diag in doc.mypy_diagnostics:
                    line = diff.old_to_new(diag["range"]["start"]["line"])
                    if line is None:
                        continue
                    moved = dict(diag)
                    moved["range"] = make_range(line, diag["range"]["start"]["character"], line, diag["range"]["end"]["character"])
                    diagnostics.append(moved)
            # send while holding the lock, so that diagnostics can't arrive out of order or after didClose
            if self.docs.get(doc.uri) is not doc:
                return
            diagnostics = self.encode_positions(copy.deepcopy(diagnostics), doc.uri)
            if isinstance(doc, NotebookDocument):
                layout = doc.layout
                for i, cell in enumerate(layout.cells):
                    shown = [diag for diag in diagnostics if layout.find(diag["range"]["start"]["line"]) == i]
                    self.show_in_cell(doc, cell.uri, cell.version, shifted(shown, -layout.firsts[i]))
                return
            self.conn.notify("textDocument/publishDiagnostics", {"uri": doc.uri, "version": version, "diagnostics": diagnostics})

    # ------------------------------------------------------------------ mypy

    def request_mypy(self, doc):
        """Queue the given document to be type checked (with whichever of Pyright and mypy are enabled)."""
        if not type_checking(self.settings):
            return
        with self.mypy_cond:
            if doc.uri not in self.mypy_queue:
                self.mypy_queue.append(doc.uri)
            self.mypy_cond.notify_all()

    def mypy_loop(self):
        """Type check queued documents (with whichever of Pyright and mypy are enabled)."""
        from coconut.lsp.pyright_server import CheckDropped
        from coconut.lsp.typecheck import CheckerFailed, pyright_available, run_pyright, mypy_available, run_mypy
        while True:
            uri = None
            with self.mypy_cond:
                if not self.mypy_queue and not self.shutting_down:
                    self.mypy_cond.wait(1.0)
                if self.shutting_down:
                    return
                if self.mypy_queue:
                    uri = self.mypy_queue.pop(0)
            if uri is None:
                self.pyright_servers.close_unused(*(() if self.settings.get("pyright") else (0,)))
                continue
            doc = self.docs.get(uri)
            if doc is None:
                continue
            checkers = []
            for checker, available, run in (("pyright", pyright_available, run_pyright), ("mypy", mypy_available, run_mypy)):
                setting = self.settings.get(checker)
                # ("auto" means to type check whenever the checker is installed)
                if not setting or setting == "auto" and not available():
                    continue
                if not available():
                    if checker not in self.reported_no_mypy:
                        self.reported_no_mypy.add(checker)
                        self.conn.notify("window/showMessage", {
                            "type": MESSAGE_WARNING,
                            "message": "Coconut: type checking with {checker} is enabled but {checker} isn't installed for {exe} (install it with: {exe} -m pip install {checker})".format(checker=checker, exe=sys.executable),
                        })
                    continue
                checkers.append((checker, run))
            if not checkers:
                continue
            # type-check the version that was just saved/opened, once it has compiled
            doc.compiled_event.wait(self.compiler.timeout)
            with self.cond:
                if self.docs.get(uri) is not doc or not doc.checkable():
                    log("skipping type checking for", uri, "(closed, changed, or doesn't compile)")
                    continue
                source, compiled = doc.good.source, doc.good.compiled
                layout, errors = (doc.layout, doc.errors) if isinstance(doc, NotebookDocument) else (None, None)
            diagnostics = []
            is_dropped = False
            for checker, run in checkers:
                if self.shutting_down:
                    return
                kwargs = {}
                if checker == "pyright":
                    # (never dropping two checks of a document in a row, or saving it often would keep its errors from ever being shown)
                    kwargs = {"servers": self.pyright_servers}
                    if self.dropped != uri:
                        kwargs["is_outdated"] = lambda uri=uri, doc=doc: uri in self.mypy_queue or self.docs.get(uri) is not doc
                try:
                    diagnostics += run(doc.path, source, compiled, self.overlay, self.roots, python=self.python, **kwargs)
                except CheckDropped:
                    is_dropped = True
                    break
                except CheckerFailed as err:
                    log(err)
                except Exception:
                    log(checker, "failed:", traceback.format_exc())
            self.dropped = uri if is_dropped else None
            if is_dropped:
                log("dropped type checking for", uri, "(closed or saved again)")
                continue
            if layout is not None:
                diagnostics = cell_diagnostics(layout, diagnostics, errors)
            with self.cond:
                if self.docs.get(uri) is not doc:
                    continue
                doc.mypy_diagnostics = diagnostics
                doc.mypy_source = source
            self.publish(doc)

    def compile_for_overlay(self, text):
        # (documents that are being edited go first)
        with self.cond:
            while not self.shutting_down and self.exit_code is None:
                now = time.time()
                if not self.is_compiling and not any(doc.needs_compile and doc.compile_after <= now for doc in self.docs.values()):
                    break
                self.cond.wait(1.0)
        self.has_garbage = True
        result = self.compiler.call("compile", {"code": text, "settings": dict(self.settings, lint=False, other_errors=False)})
        return result.get("compiled")

    def repaired_compile(self, doc, text, version, result, settings, config_diagnostics):
        """After a failed compile, compile a version with the broken line(s) neutralized, so
        that hover/completion/etc. keep working for the rest of the file. Returns the text of that version, the compiled code
        (both None if it doesn't compile either), and all of the diagnostics for the original text, if replacing one line wasn't
        enough, so that there was a reason to look for more of them (see show_all_errors), or else None."""
        start = time.time()
        original_text, diagnostics, all_diagnostics = text, result.get("diagnostics", []), None
        repair_settings = dict(settings, lint=False, other_errors=False)
        for i in range(MAX_REPAIRS):
            lines = [first_error_line(diagnostics)]
            if lines[0] is None or time.time() - start > REPAIR_TIME_BUDGET or doc.version != version:
                break
            if i == 1 and result.get("could_be_others"):
                all_diagnostics = self.show_all_errors(doc, original_text, version, settings, config_diagnostics)
                if all_diagnostics is not None:
                    lines += [d["range"]["start"]["line"] for d in all_diagnostics if d.get("severity") == SEVERITY_ERROR]
            repaired = text
            for line in lines:
                repaired = repair_source(repaired, line) or repaired
            if repaired == text:
                break
            try:
                result_of_repair = self.compile_text(doc, repaired, repair_settings)
            except CompileCancelled:
                raise
            except Exception:
                break
            text, diagnostics = repaired, result_of_repair.get("diagnostics", [])
            if result_of_repair.get("compiled") is not None:
                return text, result_of_repair["compiled"], all_diagnostics
        return None, None, all_diagnostics

    def send_status(self):
        info = dict(self.info or {})
        info["jedi"] = jedi_available()
        info["server_version"] = VERSION_STR
        self.conn.notify("coconut/status", info)

    # ------------------------------------------------------------------ helpers

    def get_doc(self, params):
        uri = params["textDocument"]["uri"]
        doc = self.docs.get(uri)
        if doc is None:
            raise ResponseError(INVALID_PARAMS, "document not open: " + uri)
        return doc

    def wait_for_compile(self, doc):
        """Get the document's compiled code, giving its first compile a moment to finish if it's still running."""
        if doc.good is None and doc.compiled_version is None:
            doc.compiled_event.wait(FIRST_COMPILE_WAIT)
        return doc.good

    def analyzer(self, doc, wait=True):
        """An Analyzer for a document, waiting for its first compile (or only once it needs the compiled code, if not wait)."""
        if wait:
            self.wait_for_compile(doc)
        with self.cond:
            text, good = doc.text, doc.good
            self.files.set_open_texts(OrderedDict((other.path, other.text) for other in self.docs.values()))
        return Analyzer(
            doc.path, text, good, self.roots, self.overlay, python=self.python, files=self.files, wait_for_compile=lambda: self.wait_for_compile(doc),
        )

    def position(self, params):
        """The request's position as (line, code point index)."""
        pos = params["position"]
        line, char = pos["line"], pos["character"]
        if not self.utf32:
            doc = self.docs.get((params.get("textDocument") or {}).get("uri"))
            if doc is not None:
                lines = doc.text.split("\n")
                if 0 <= line < len(lines) and ASTRAL_RE.search(lines[line]):
                    char = utf16_to_index(lines[line], char)
        return line, char

    def _lines_for(self, uri, cache):
        if uri not in cache:
            doc = self.docs.get(uri)
            if doc is not None:
                text = doc.text
            else:
                path = uri_to_path(uri) if uri else None
                try:
                    with open(path, encoding="utf-8") as f:
                        text = f.read()
                except (OSError, TypeError, UnicodeDecodeError, ValueError):
                    text = ""
            cache[uri] = text.split("\n") if ASTRAL_RE.search(text) else None
        return cache[uri]

    def encode_positions(self, obj, uri, cache=None):
        """Convert the code point columns in a result to UTF-16 (LSP's default), in place.

        Positions are converted relative to the document named by the nearest enclosing 'uri'
        (or the request's document). 'diagnostics' echoed back from the client are skipped."""
        if self.utf32:
            return obj
        cache = {} if cache is None else cache
        if isinstance(obj, list):
            for item in obj:
                self.encode_positions(item, uri, cache)
        elif isinstance(obj, dict):
            if set(obj) == {"line", "character"}:
                lines = self._lines_for(uri, cache)
                if lines is not None and 0 <= obj["line"] < len(lines):
                    text = lines[obj["line"]]
                    obj["character"] += len(ASTRAL_RE.findall(text[:obj["character"]]))
                return obj
            own_uri = obj.get("uri", obj.get("targetUri"))
            if isinstance(own_uri, str):
                uri = own_uri
            for key, value in obj.items():
                if key == "diagnostics":
                    continue
                if key == "changes" and isinstance(value, dict):
                    for edit_uri, edits in value.items():
                        self.encode_positions(edits, edit_uri, cache)
                elif isinstance(value, (dict, list)):
                    self.encode_positions(value, uri, cache)
        return obj

    def location(self, loc):
        path, line, start, end = loc
        return {"uri": path_to_uri(path), "range": make_range(line, start, line, end)}

    def doc_uri_for_path(self, path, default_doc):
        if path == default_doc.path:
            return default_doc.uri
        for doc in list(self.docs.values()):
            if doc.path == path:
                return doc.uri
        return path_to_uri(path)

    # ------------------------------------------------------------------ language features

    def on_hover(self, params):
        doc = self.get_doc(params)
        line, col = self.position(params)
        result = self.analyzer(doc).hover(line, col)
        if result is None:
            return None
        markdown, (l, s, e) = result
        return {"contents": {"kind": "markdown", "value": markdown}, "range": make_range(l, s, l, e)}

    def on_completion(self, params):
        doc = self.get_doc(params)
        line, col = self.position(params)
        items = self.analyzer(doc).completions(line, col)
        return {"isIncomplete": False, "items": items}

    def on_signature_help(self, params):
        doc = self.get_doc(params)
        line, col = self.position(params)
        return self.analyzer(doc).signature_help(line, col)

    def locations_for(self, doc, locs):
        result = []
        for path, line, start, end in locs:
            result.append({"uri": self.doc_uri_for_path(path, doc), "range": make_range(line, start, line, end)})
        return result

    def on_definition(self, params):
        doc = self.get_doc(params)
        line, col = self.position(params)
        return self.locations_for(doc, self.analyzer(doc, wait=False).definitions(line, col))

    def on_type_definition(self, params):
        doc = self.get_doc(params)
        line, col = self.position(params)
        return self.locations_for(doc, self.analyzer(doc, wait=False).type_definitions(line, col))

    def on_implementation(self, params, cancelled=None):
        doc = self.get_doc(params)
        line, col = self.position(params)
        return self.locations_for(doc, self.analyzer(doc, wait=False).implementations(line, col, cancelled))

    def on_references(self, params, cancelled=None):
        doc = self.get_doc(params)
        line, col = self.position(params)
        include_decl = (params.get("context") or {}).get("includeDeclaration", True)
        return self.locations_for(doc, self.analyzer(doc, wait=False).references(line, col, include_decl, everywhere=True, cancelled=cancelled))

    def on_document_highlight(self, params):
        doc = self.get_doc(params)
        line, col = self.position(params)
        refs = self.analyzer(doc, wait=False).references(line, col)
        return [{"range": make_range(l, s, l, e), "kind": 1} for path, l, s, e in refs if path == doc.path]

    def current_symbols(self, doc):
        with self.cond:
            text, good = doc.text, doc.good
        if good is None:
            return []
        cell_of = doc.layout.find if isinstance(doc, NotebookDocument) else None
        return document_symbols(good, LineDiff(good.source_lines, split_lines(text)).old_to_new, self.reader(doc), cell_of)

    def on_document_symbol(self, params):
        doc = self.get_doc(params)
        if doc.good is None and doc.compiled_version is None:
            doc.compiled_event.wait(FIRST_COMPILE_WAIT)
        symbols = self.current_symbols(doc)
        if not symbols:
            # fall back to a quick regex scan (e.g. the file has never compiled), nested by indentation
            from coconut.lsp.symbols import scan_symbols
            lines = split_lines(doc.text)
            stack = []  # (indent, symbol)
            for name, kind, line, col, indent in scan_symbols(doc.text):
                rng = make_range(line, col, line, len(lines[line]) if line < len(lines) else col)
                sym = {"name": name, "kind": kind, "range": rng,
                       "selectionRange": make_range(line, col, line, col + len(name)), "children": []}
                while stack and stack[-1][0] >= indent:
                    stack.pop()
                if stack:
                    stack[-1][1]["children"].append(sym)
                else:
                    symbols.append(sym)
                if kind != 13 and kind != 14:  # variables can't contain anything
                    stack.append((indent, sym))
            symbols = fit_to_source(symbols, self.reader(doc))
        return symbols

    def on_workspace_symbol(self, params):
        query = params.get("query", "")
        open_docs = {}
        for doc in list(self.docs.values()):
            syms = []
            for sym, container in flatten_symbols(self.current_symbols(doc)):
                start = sym["selectionRange"]["start"]
                syms.append((sym["name"], sym["kind"], start["line"], start["character"], container))
            if syms:
                open_docs[doc.path] = syms
        results = []
        for name, kind, path, line, col, container in self.index.search(self.roots, query, open_docs):
            info = {
                "name": name,
                "kind": kind,
                "location": {"uri": path_to_uri(path), "range": make_range(line, col, line, col + len(name))},
            }
            if container:
                info["containerName"] = container
            results.append(info)
        return results

    def stable_marks(self, doc, name, found, is_partial=False, merge=merged_marks):
        """What to show on the lines of a document (as tuples that start with their line), given what was found for its current text.
        If that doesn't compile (or hasn't yet), it's what was there when it last did for the lines that haven't changed since."""
        marks = found
        if doc.good is not None and doc.good.source == doc.text:
            doc.good_marks[name] = doc.text, found
        elif name in doc.good_marks:
            marks = merge(doc.good_marks[name][0], doc.good_marks[name][1], doc.text, found)
        if marks != found or is_partial:
            doc.outdated_marks.add(name)
        else:
            doc.outdated_marks.discard(name)
        if is_partial:
            self.ask_again(doc, name)
        return marks

    def ask_again(self, doc, name):
        """Have the client soon ask again for something that there wasn't enough time to find everything for, which is mostly because
        of reading other files, so it's faster once they've been read. (That's only done a few times, in case it never is enough.)"""
        text, count = doc.partial_marks.get(name, (None, 0))
        count = count + 1 if text == doc.text else 1
        doc.partial_marks[name] = doc.text, count
        if name in self.refreshes and count <= MAX_ASK_AGAIN:
            timer = threading.Timer(ASK_AGAIN_AFTER, self.conn.request, ["workspace/" + name + "/refresh"])
            timer.daemon = True
            timer.start()

    def reader(self, doc):
        """The Reader for a document's current text."""
        files = self.analyzer(doc, wait=False).files
        files.statements(doc.path)
        return files.reader(doc.text)

    def on_folding_range(self, params):
        doc = self.get_doc(params)
        folds = self.stable_marks(doc, "foldingRange", folding_ranges(self.reader(doc)), merge=merged_folds)
        return [
            dict({"startLine": first, "endLine": last}, **({"kind": kind} if kind is not None else {}))
            for first, last, kind in folds
        ]

    def on_selection_range(self, params):
        doc = self.get_doc(params)
        reader = self.reader(doc)
        results = []
        for position in params["positions"]:
            result = None
            for start, end in reversed(selection_range(reader, position["line"], position["character"])):
                result = dict({"range": make_range(*start + end)}, **({"parent": result} if result is not None else {}))
            results.append(result)
        return results

    def on_inlay_hint(self, params):
        doc = self.get_doc(params)
        first, last = params["range"]["start"]["line"], params["range"]["end"]["line"]
        resolver = self.analyzer(doc, wait=False).resolver()
        hints = self.stable_marks(doc, "inlayHint", HintFinder(resolver, doc.path).hints(), resolver.out_of_time())
        return [
            {"position": {"line": line, "character": col}, "label": text, "kind": 1}
            for line, col, text in hints if first <= line <= last
        ]

    def semantic_tokens(self, doc):
        highlighter = Highlighter(self.analyzer(doc, wait=False).resolver(), doc.path, self.token_cache)
        return self.stable_marks(doc, "semanticTokens", highlighter.tokens(), highlighter.is_partial)

    def on_semantic_tokens(self, params):
        doc = self.get_doc(params)
        data = encode_tokens(self.semantic_tokens(doc), doc.text, not self.utf32)
        last_id, last_data = doc.sent_tokens
        result_id = str(int(last_id or 0) + 1)
        doc.sent_tokens = result_id, data
        if last_id and params.get("previousResultId") == last_id:
            return {"resultId": result_id, "edits": token_edits(last_data, data)}
        return {"resultId": result_id, "data": data}

    def check_rename_safe(self, doc, line, col):
        """Raise an error if the document's current text hasn't compiled, after giving it a moment to if it's still compiling."""
        stop_time = time.time() + FIRST_COMPILE_WAIT
        while doc.compiled_version != doc.version and time.time() < stop_time:
            time.sleep(0.05)
        if isinstance(doc, NotebookDocument) and doc.checkable():
            found = word_at(doc.text.split("\n")[line], col)
            if found is not None:
                self.check_rename_safe_in_cells(doc, found[0])
            return
        with self.cond:
            safe = doc.good is not None and doc.good_version == doc.version and doc.good.source == doc.text
        if not safe:
            raise ResponseError(REQUEST_FAILED, "Coconut: can't rename until the file compiles without errors (fix them and try again in a moment)")

    def check_rename_safe_in_cells(self, doc, name):
        """Raise an error if there's a cell in a notebook that could be using a name but where that can't be found."""
        for i, cell in enumerate(doc.layout.cells):
            if i in doc.errors and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", cell.text, re.U):
                raise ResponseError(REQUEST_FAILED, "Coconut: can't rename '" + name + "' until every cell that it's in compiles without errors (fix them and try again in a moment)")
            if cell.start and "%%coconut" in cell.masked_text():
                raise ResponseError(REQUEST_FAILED, "Coconut: can't rename '" + name + "', since the notebook's Python cells could also be using it")
            if cell.may_use(name):
                raise ResponseError(REQUEST_FAILED, "Coconut: can't rename '" + name + "', since a magic or shell command in this notebook could also be using it")

    def on_prepare_rename(self, params, cancelled=None):
        doc = self.get_doc(params)
        line, col = self.position(params)
        self.check_rename_safe(doc, line, col)
        analyzer = self.analyzer(doc)
        found = word_at(analyzer.line(line), col)
        if found is None or docs.is_keyword(found[0]):
            return None
        stop_time = time.time() + PREPARE_RENAME_TIME
        try:
            analyzer.rename_locations(line, col, lambda: cancelled is not None and cancelled() or time.time() > stop_time)
        except ValueError as err:
            raise ResponseError(REQUEST_FAILED, str(err))
        except Cancelled:
            # (if it takes longer than that, whether it can be renamed is only checked once there's a new name)
            if cancelled is not None and cancelled():
                raise
        return {"range": make_range(line, found[1], line, found[2]), "placeholder": found[0]}

    def on_rename(self, params, cancelled=None):
        doc = self.get_doc(params)
        line, col = self.position(params)
        self.check_rename_safe(doc, line, col)
        new_name = params.get("newName", "")
        if not re.match(r"^[A-Za-z_]\w*$", new_name):
            raise ResponseError(REQUEST_FAILED, "invalid identifier: " + repr(new_name))
        try:
            name, refs = self.analyzer(doc).rename_locations(line, col, cancelled)
        except ValueError as err:
            raise ResponseError(REQUEST_FAILED, str(err))
        changes = OrderedDict()
        for path, l, s, e in refs:
            changes.setdefault(self.doc_uri_for_path(path, doc), []).append({"range": make_range(l, s, l, e), "newText": new_name})
        return {"changes": changes}

    def on_code_action(self, params):
        doc = self.get_doc(params)
        lines = split_lines(doc.text)
        context = params.get("context") or {}
        only = context.get("only")
        actions = []
        # (all the replacements that the compiler suggests, e.g. on save with VS Code's "source.fixAll")
        if only is None or any(kind in ("source", "source.fixAll") for kind in only):
            action = self.fix_all_action(doc, explicit=only is not None, lines=params.get("cellLines"))
            if action is not None:
                actions.append(action)
        diagnostics = context.get("diagnostics", [])
        actions += self.missing_case_actions(doc, params, diagnostics, only)
        refactorings = self.refactorings(doc, params, only)
        if only is not None and "quickfix" not in only:
            return actions + refactorings
        actions += self.import_actions(doc, diagnostics, params.get("cellLines"))
        for diag in diagnostics:
            line = diag["range"]["start"]["line"]
            text = lines[line] if 0 <= line < len(lines) else ""
            message = diag.get("message", "")
            unused = unused_import_regex.search(message)
            if unused:
                action = self.remove_import_action(doc, lines, diag, next(group for group in unused.groups() if group), "custom operator" in message)
                if action is not None:
                    actions.append(action)
            if message.startswith("unnecessary from __future__ import") and future_import_line_regex.match(text):
                actions.append({
                    "title": "Remove unnecessary from __future__ import",
                    "kind": "quickfix",
                    "diagnostics": [diag],
                    "isPreferred": True,
                    "edit": {"changes": {doc.uri: [{"range": make_range(line, 0, line + 1, 0), "newText": ""}]}},
                })
            # (the replacement that the compiler suggests)
            fix = (diag.get("data") or {}).get("fix")
            if fix:
                actions.append({
                    "title": fix["title"],
                    "kind": "quickfix",
                    "diagnostics": [diag],
                    "isPreferred": True,
                    # (positions from the client are re-encoded with the response)
                    "edit": {"changes": {doc.uri: [{"range": self.decode_range(fix["range"], lines), "newText": fix["newText"]}]}},
                })
            if (diag.get("data") or {}).get("noqa") or "NOQA" in message:
                if "NOQA" not in text:
                    end = len(text)
                    actions.append({
                        "title": "Suppress with # NOQA",
                        "kind": "quickfix",
                        "diagnostics": [diag],
                        "edit": {"changes": {doc.uri: [{"range": make_range(line, end, line, end), "newText": "  # NOQA"}]}},
                    })
        return actions + refactorings

    def refactorings(self, doc, params, only=None):
        """Actions that change how the code in the request's range is written, but not what it does."""

        def is_wanted(kind):
            return only is None or any(kind == other or kind.startswith(other + ".") for other in only)

        if not any(is_wanted(kind) for kind in (EXTRACT, INLINE, REWRITE)):
            return []
        masked_lines = []
        with self.cond:
            text = doc.text
            # (without knowing what code means, there's no telling what wouldn't change it)
            if isinstance(doc, NotebookDocument):
                # (what's wrong in the other cells doesn't matter)
                cell = doc.layout.find(params["range"]["start"]["line"])
                is_broken = cell is None or cell in doc.errors
                if not is_broken:
                    masked_lines = [doc.layout.firsts[cell] + line for line in doc.layout.cells[cell].masked]
            else:
                is_broken = doc.compiled_version == doc.version != doc.good_version
        if is_broken:
            return []
        rng = self.decode_range(params["range"], text.split("\n"))
        start, end = ((rng[key]["line"], rng[key]["character"]) for key in ("start", "end"))
        try:
            files = self.analyzer(doc, wait=False).files
            refactorer = Refactorer(files.reader(text), lambda: files.get(doc.path), params.get("cellLines"), masked_lines)
            found = refactorer.actions(start, end, is_wanted)
        except Exception:
            log("finding refactorings failed:", traceback.format_exc())
            return []
        return [{"title": title, "kind": kind, "edit": {"changes": {doc.uri: to_text_edits(edits)}}} for title, kind, edits in found]

    def missing_case_actions(self, doc, params, diagnostics, only=None):
        """Actions that add the cases that are missing from what the request's range is on (which are quick fixes if a type checker
        has said that they're missing)."""
        is_wanted = dict((kind, only is None or any(kind == other or kind.startswith(other + ".") for other in only)) for kind in ("quickfix", "refactor.rewrite"))
        if not any(is_wanted.values()) or "case" not in doc.text:
            return []
        first, last = params["range"]["start"]["line"], params["range"]["end"]["line"]
        actions = []
        try:
            found = self.analyzer(doc, wait=False).missing_cases(first, last, params.get("cellLines"))
        except Exception:
            log("finding missing cases failed:", traceback.format_exc())
            return []
        for title, lines, edits in found:
            reported = [
                diag for diag in diagnostics
                if missing_case_regex.search(diag.get("message", "")) and any(start <= diag["range"]["start"]["line"] <= end for start, end in lines)
            ]
            kind = "quickfix" if reported else "refactor.rewrite"
            if is_wanted[kind]:
                action = {"title": title, "kind": kind, "edit": {"changes": {doc.uri: to_text_edits(edits)}}}
                if reported:
                    action.update(diagnostics=reported, isPreferred=True)
                actions.append(action)
        return actions

    def import_actions(self, doc, diagnostics, cell_lines=None):
        """Actions that import the names that diagnostics say aren't defined (in the cell that's on the given lines, if it's a notebook)."""
        lines = doc.text.split("\n")
        actions = []
        names = set()
        for diag in diagnostics:
            undefined = undefined_name_regex.search(diag.get("message", ""))
            name = next((group for group in undefined.groups() if group), None) if undefined is not None else None
            if name is None or name in names:
                continue
            names.add(name)
            start = self.decode_range(diag["range"], lines)["start"]
            try:
                found = self.analyzer(doc, wait=False).imports_for(start["line"], start["character"], name, cell_lines)
            except Exception:
                log("finding what to import failed:", traceback.format_exc())
                continue
            for title, edits in found:
                actions.append({
                    "title": title,
                    "kind": "quickfix",
                    "diagnostics": [diag],
                    "isPreferred": len(found) == 1,
                    "edit": {"changes": {doc.uri: to_text_edits(edits)}},
                })
        return actions

    def remove_import_action(self, doc, lines, diag, name, is_operator):
        """An action that removes the import of something that a diagnostic says isn't used."""
        start = self.decode_range(diag["range"], lines)["start"]
        edit = remove_import(doc.text, self.reader(doc).statements(), start["line"], start["character"], name)
        if edit is None:
            return None
        return {
            "title": "Remove unused import " + ("of operator '" + name if is_operator else "'" + name.split(".")[-1]) + "'",
            "kind": "quickfix",
            "diagnostics": [diag],
            "isPreferred": True,
            "edit": {"changes": {doc.uri: to_text_edits([edit])}},
        }

    def fix_all_action(self, doc, explicit=False, lines=None):
        """An action that makes all the replacements that the compiler suggests in doc, or on the given (first, last) lines of it (if
        there are any, or, unless explicitly asked for, if there are at least two), leaving out any that overlap or that are only guesses (such as what an undefined name, which could
        just be one that isn't completely typed yet, is similar to)."""
        with self.cond:
            fixes = [diag["data"].get("fix") for diag in doc.diagnostics if diag.get("data") and not diag["data"].get("guess")]
        fixes = sorted(
            (fix for fix in fixes if fix and (lines is None or lines[0] <= fix["range"]["start"]["line"] <= lines[1])),
            key=lambda fix: (fix["range"]["start"]["line"], fix["range"]["start"]["character"]),
        )
        edits = []
        last_end = None
        for fix in fixes:
            start, end = fix["range"]["start"], fix["range"]["end"]
            if last_end is not None and (start["line"], start["character"]) < last_end:
                continue
            edits.append({"range": fix["range"], "newText": fix["newText"]})
            last_end = (end["line"], end["character"])
        if not edits or not explicit and len(edits) < 2:
            return None
        return {
            "title": "Make all the changes Coconut suggests",
            "kind": "source.fixAll",
            "edit": {"changes": {doc.uri: edits}},
        }

    def decode_range(self, rng, lines):
        """Convert a range from the client in UTF-16 columns (LSP's default) to code point columns."""
        if self.utf32:
            return rng

        def decode(pos):
            line = pos["line"]
            if 0 <= line < len(lines) and ASTRAL_RE.search(lines[line]):
                return {"line": line, "character": utf16_to_index(lines[line], pos["character"])}
            return dict(pos)

        return {"start": decode(rng["start"]), "end": decode(rng["end"])}

    def on_formatting(self, params):
        """Format the whole document with Coconut's formatter (coconut --format)."""
        return self.format_edits(params)

    def on_range_formatting(self, params):
        """Format the statements in a range of the document (e.g. VS Code's Format Selection)."""
        return self.format_edits(params, [range_lines(params["range"])])

    def on_ranges_formatting(self, params):
        """Format the statements in several ranges of the document (e.g. the lines changed since the last save)."""
        return self.format_edits(params, [range_lines(rng) for rng in params["ranges"]])

    def format_edits(self, params, line_ranges=None):
        """Format the document (or only the statements on line_ranges, (first, last) pairs of line numbers counting
        from 1), and get the edits that do it."""
        doc = self.get_doc(params)
        with self.cond:
            text = doc.text
        return self.format_text(text, doc.path, line_ranges)

    def format_text(self, text, path, line_ranges=None, cell=None):
        """Format the text of a file or a cell (see format_document), and get the edits that do it."""
        request = {"code": text, "path": path}
        if line_ranges is not None:
            request["line_ranges"] = line_ranges
        if cell is not None:
            request["cell"] = cell
        try:
            result = self.compiler.call("format", request, timeout=FORMAT_TIMEOUT)
        except CompileTimeout:
            raise ResponseError(REQUEST_FAILED, "Coconut: formatting took too long")
        if "error" in result:
            raise ResponseError(REQUEST_FAILED, "Coconut: can't format this " + ("file" if cell is None else "cell") + ": " + result["error"])
        for warning in result.get("warnings", ()):
            log("formatting warning:", warning)
        return line_edits(text, result["formatted"])

    # ------------------------------------------------------------------ custom requests

    def on_compiled(self, params):
        """Return the compiled Python for a document (waiting briefly for an in-progress compile)."""
        doc = self.get_doc(params)
        timeout = min(float(params.get("timeout", 2)), 10)
        with self.cond:
            if doc.compiled_version != doc.version:
                doc.compile_after = min(doc.compile_after, time.time())
                self.cond.notify_all()
        doc.compiled_event.wait(timeout)
        with self.cond:
            errors = [d for d in doc.diagnostics if d.get("severity") == SEVERITY_ERROR]
            return {
                "compiled": doc.good.compiled if doc.good is not None else None,
                "upToDate": doc.good is not None and doc.good_version == doc.version,
                "errors": errors,
                "version": doc.good_version,
            }

    def on_info(self, params):
        info = dict(self.info or {})
        info["jedi"] = jedi_available()
        info["server_version"] = VERSION_STR
        info["settings"] = dict(self.settings, python=self.python)
        return info


def new_cell(td):
    """The Cell for a text document that a client opens as part of a notebook."""
    return Cell(td["uri"], td.get("languageId"), td.get("text", ""), td.get("version"))


def apply_edit(text, rng, new_text, utf32=False):
    """Apply an LSP range edit (used for the cells of notebooks, and if a client sends incremental changes anyway)."""
    lines = text.split("\n")

    def offset(pos):
        line = min(pos["line"], len(lines))
        off = sum(len(ln) + 1 for ln in lines[:line])
        if line < len(lines):
            off += min(pos["character"], len(lines[line])) if utf32 else utf16_to_index(lines[line], pos["character"])
        return min(off, len(text))

    start, end = offset(rng["start"]), offset(rng["end"])
    return text[:start] + new_text + text[end:]


def to_text_edits(edits):
    """Convert (start line, start column, end line, end column, new text)s to LSP edits."""
    return [{"range": make_range(*edit[:4]), "newText": edit[4]} for edit in edits]


def range_lines(rng):
    """The (first, last) line numbers (counting from 1) of the lines an LSP range is on (not counting the line a range
    that ends at the start of a line ends on, as when whole lines are selected)."""
    first, last = rng["start"]["line"], rng["end"]["line"]
    if last > first and rng["end"]["character"] == 0:
        last -= 1
    return [first + 1, max(first, last) + 1]


def line_units(text):
    """Split text into its lines, each with the newline at its end (if it has one)."""
    return re.findall(r"[^\n]*\n|[^\n]+\Z", text)


def line_edits(old, new):
    """Get the LSP edits that turn old text into new, replacing only the lines that change (so that editors leave
    the cursor, bookmarks, and folded regions in the rest as they are)."""
    if old == new:
        return []
    old_lines, new_lines = line_units(old), line_units(new)

    def position(i):
        if i < len(old_lines) or not old_lines or old_lines[-1].endswith("\n"):
            return i, 0
        # (the end of a last line without a newline at its end)
        return i - 1, len(old_lines[-1])

    edits = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes():
        if tag != "equal":
            (start_line, start_col), (end_line, end_col) = position(i1), position(i2)
            edits.append({"range": make_range(start_line, start_col, end_line, end_col), "newText": "".join(new_lines[j1:j2])})
    return edits


def utf16_to_index(line, char):
    idx = 0
    units = 0
    for ch in line:
        if units >= char:
            break
        units += 2 if ord(ch) > 0xFFFF else 1
        idx += 1
    return idx


# what diagnostics about imports that aren't used say (Coconut's, for names and custom operators, and pyflakes's)
unused_import_regex = re.compile(r"unused import (?:of custom operator )?'(\S+)'|'(?:\S+ as )?([^' ]+)' imported but unused", re.U)


# what type checkers say (see typecheck_messages.py) when there are missing cases
missing_case_regex = re.compile(r"\bnot every (?:union variant|case data variant|possible value) is handled\b")


# a whole line of just a from __future__ import (and maybe a comment)
future_import_line_regex = re.compile(r"\s*from\s+__future__\s+import\s+(?:\w+(?:\s*,\s*\w+)*|\(\s*\w+(?:\s*,\s*\w+)*\s*,?\s*\))\s*(?:#.*)?$")


def serve_stdio(default_settings=None):
    # (reading all of the files in a large workspace makes millions of objects, which takes twice as long when they're checked for
    #  garbage as often as they are by default)
    if hasattr(gc, "set_threshold"):  # (which PyPy doesn't have)
        gc.set_threshold(10000, 10, 10)
    conn = stdio_connection()
    server = CoconutLanguageServer(conn, default_settings=default_settings)
    exit_code = server.run()
    prepare_to_exit()
    return exit_code


def main(args=None, default_settings=None):
    """Start the Coconut language server over stdio (the entry point for 'coconut --lsp').

    default_settings (e.g. from 'coconut --lsp --strict --pure --target 3.10') are used unless
    the client overrides them with its initialization options or configuration."""
    return serve_stdio(default_settings)
