#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Claude
License: Apache 2.0
Description: The keys that edit input with several lines in the Coconut interpreter.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

# (coconut.command.util only imports this module once the prompt needs it, since prompt_toolkit is slow to import, and only
#  uses it with prompt_toolkit 2 and above, since these don't exist before that)
from prompt_toolkit.application.current import get_app
from prompt_toolkit.document import Document
from prompt_toolkit.enums import DEFAULT_BUFFER
from prompt_toolkit.filters import Condition, emacs_insert_mode, has_focus, vi_insert_mode
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout.processors import TabsProcessor

from coconut.command.util import clean_pasted_code
from coconut.constants import (
    more_prompt,
    tabideal,
)

# -----------------------------------------------------------------------------------------------------------------------
# KEYS:
# -----------------------------------------------------------------------------------------------------------------------


def submit(buffer):
    """Submit the input in the given buffer, without the indentation of a blank line that ended it."""
    if "\n" in buffer.text:
        code = buffer.text.rstrip()
        if "\n" in buffer.text[len(code):]:
            # (the blank line stays, so that Enter runs the code again after it's been recalled from the history)
            code += "\n"
        buffer.document = Document(code, len(code))
    buffer.validate_and_handle()


def has_more_typed_input(event):
    """Whether what's been read from the terminal goes on after the key of the given event, as when code is pasted into a
    terminal without bracketed paste, or was typed before the prompt came up."""
    return any(key_press.key != Keys.CPRResponse and key_press.data != "_Flush" for key_press in event.key_processor.input_queue)


def get_key_bindings(needs_more_input, get_next_indent):
    """Get the key bindings that let one input have several lines, where needs_more_input(code, pasted) is whether Enter at
    the end of code should start another line rather than run it, and get_next_indent(code) is the indentation that a line
    after code should start with."""
    bindings = KeyBindings()
    inserting = has_focus(DEFAULT_BUFFER) & (emacs_insert_mode | vi_insert_mode)
    # what the whole input was right after the last paste
    last_paste = [None]

    @Condition
    def in_indentation():
        document = get_app().current_buffer.document
        line_before = document.current_line_before_cursor
        return document.cursor_position_row > 0 and bool(line_before) and not line_before.strip(" ")

    @bindings.add("enter", filter=inserting)
    def enter(event):
        buffer = event.current_buffer
        # (as in Python's own prompt, Enter always starts a new line in the middle of the input)
        if buffer.document.on_last_line and not needs_more_input(buffer.text, pasted=buffer.text == last_paste[0]):
            submit(buffer)
        else:
            # (code that comes with its own indentation shouldn't be indented twice)
            indent = "" if has_more_typed_input(event) else get_next_indent(buffer.document.text_before_cursor)
            buffer.insert_text("\n" + indent)

    @bindings.add("backspace", filter=inserting & in_indentation)
    def backspace(event):
        buffer = event.current_buffer
        buffer.delete_before_cursor((len(buffer.document.current_line_before_cursor) - 1) % tabideal + 1)

    @bindings.add(Keys.BracketedPaste, filter=has_focus(DEFAULT_BUFFER))
    def paste(event):
        buffer = event.current_buffer
        # (Windows' line endings are also what some terminals paste)
        code = event.data.replace("\r\n", "\n").replace("\r", "\n")
        line_before = buffer.document.current_line_before_cursor
        if not line_before.strip():
            code = clean_pasted_code(code, line_before)
        buffer.insert_text(code)
        last_paste[0] = buffer.text

    return bindings


def get_editing_options(needs_more_input, get_next_indent):
    """Get what to pass to prompt_toolkit to let one input have several lines (see get_key_bindings)."""
    return {
        # (prompt_toolkit's own multiline option isn't needed for this, and would show searches of the history at the bottom of
        #  the screen, rather than in the prompt)
        str("key_bindings"): get_key_bindings(needs_more_input, get_next_indent),
        str("prompt_continuation"): more_prompt,
        # (which shows tabs as spaces, rather than as ^I)
        str("input_processors"): [TabsProcessor(char1=" ", char2=" ")],
    }
