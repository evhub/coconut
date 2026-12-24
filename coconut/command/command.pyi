#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Fred Buchanan, Claude
License: Apache 2.0
Description: MyPy stub file for command.py.
"""

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------

from typing import Any, Callable


class Command:
    """Coconut command-line interface."""
    cmd: Callable
    cmd_sys: Callable
    setup: Callable
    parse_block: Callable[[str], str]
    handle_input: Callable[[str], Any]
    should_indent: Callable[[str], bool]
    may_be_complete: Callable[[str], bool]
    execute: Callable[..., None]
    check_runner: Callable[..., None]
    comp: Any
    runner: Any
