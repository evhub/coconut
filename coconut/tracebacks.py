#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Show the Coconut source code that compiled code came from in tracebacks.

Each line of compiled Coconut code ends in a comment giving the line of the Coconut source that it came from
(e.g. #5 (line in Coconut source)), and the header of a compiled file gives the path to its source (relative
to the compiled file), so under each frame of compiled Coconut code, tracebacks show where in the Coconut source
it came from, and that line of the Coconut source, instead of the comment, e.g.:

  File "/path/to/demo.py", line 4487, in main
    (print)((list)((starmap)(safe_div, pairs)))
    compiled from "/path/to/demo.coco", line 5:
      pairs |> starmap$(safe_div) |> list |> print

Functions in the header of a compiled file, such as Coconut's built-ins, are left out, as Python's own built-ins are.

Warnings issued by compiled Coconut code show where in the Coconut source they came from the same way.

Importing coconut.api turns this on (see use_coconut_tracebacks).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import io
import re
import sys
import dis
import linecache
import traceback
import threading
import warnings

from coconut.util import get_source_encoding
from coconut.constants import header_code_filename

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# how many lines at the start of a compiled file to look through for its header comments
header_comment_lines = 10

compiled_with_coconut_regex = re.compile(r"^# Compiled with Coconut version ")
compiled_from_source_regex = re.compile(r"^# This file was compiled from (.+?) by the Coconut compiler;")

# the comment at the end of a line of compiled code giving the line of the Coconut source it came from,
#  which comes after any other comments on the line, and with --keep-lines also gives that line itself
line_number_comment_regex = re.compile(r"#(\d+) \(line in Coconut source\)\s*$")
shown_line_number_comment_regex = re.compile(r"\s*" + line_number_comment_regex.pattern)
keep_lines_comment_regex = re.compile(r"\s#(\d+): (.*?)\s*$")
# a line of compiled code that raises the error for a pattern that didn't match, which says nothing that the error itself doesn't
raise_match_error_regex = re.compile(r"\s*raise _coconut_(Function)?MatchError\(")

# the comment that starts the compiled code (after the header) in compiled Coconut files
#  (with another # at the start with --minify)
compiled_code_section_regex = re.compile(r"^##? Compiled Coconut: -+[ \t]*$", re.MULTILINE)

# the name of the function in the header that makes the tail calls of a tail call optimized function (see _coconut_tco)
tail_call_optimized_func_name = "tail_call_optimized_func"
missing_tail_calls_note = "  [Functions that had already made a tail call aren't shown here; compile with --no-tco to show them]\n"

# the name that a statement lambda is compiled to a function with
lambda_name_regex = re.compile(r"\b_coconut_lambda_\d+\b")
# what marks where in a line the error is, if colors have been removed from it with ansi_color_regex
marker_line_regex = re.compile(r"\s*[~^][~^ ]*$")
ansi_color_regex = re.compile(r"\x1b\[[\d;]*m")

frame_line_regex = re.compile(r'^  File "(.*)", line (\d+)(?:, in (.*))?')

source_indent = " " * 4

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def to_text(s):
    """Convert a native string (bytes on Python 2) to text."""
    if isinstance(s, py_bytes):
        return s.decode("utf-8", "replace")
    return s


def to_native(s):
    """Convert text to a native string (bytes on Python 2), as the traceback module uses."""
    if PY2:
        return s.encode("utf-8")
    return s


def getline(filename, lineno):
    """Get the given line of the given file (as text, or "" if there isn't one)."""
    return to_text(linecache.getline(filename, lineno))

# -----------------------------------------------------------------------------------------------------------------------
# SOURCES:
# -----------------------------------------------------------------------------------------------------------------------


# filename that compiled code was run under (that isn't a file, e.g. "<coconut -c>") -> (name to show for its source, its source's lines)
unwritten_sources = {}


def register_coconut_source(compiled_filename, source=None, source_path=None):
    """Register the Coconut source that the compiled code run under compiled_filename (which isn't a compiled file,
    e.g. "<coconut -c>", which should also have its compiled code registered with linecache) was compiled from:
    either the source code itself, or the path to the file it's in (or both)."""
    if source is None:
        source_lines = None
    else:
        source_lines = to_text(source).splitlines()
    unwritten_sources[to_text(compiled_filename)] = (to_text(compiled_filename if source_path is None else source_path), source_lines)


# filename that compiled code was run under with the line numbers of its Coconut source (by the Jupyter kernel or the debugger) ->
#  [(its compiled code, its source), ...], with the last ones last, for the code that can raise a MatchError (see coconut.match_explainer)
remapped_code = {}
max_remapped_per_file = 5


def register_remapped_code(filename, compiled_code, source):
    """Register the compiled code that's about to be run under filename with the line numbers of the given Coconut source."""
    if raise_match_error_regex.search(compiled_code):
        versions = remapped_code.setdefault(filename, [])
        if (compiled_code, source) in versions:
            versions.remove((compiled_code, source))
        versions.append((compiled_code, source))
        del versions[:-max_remapped_per_file]


def get_source_lines(filename, source_name):
    """Get the lines of the Coconut source with the given name (see get_coconut_source_line) of what was compiled to the given file."""
    _, source_lines = unwritten_sources.get(filename, (None, None))
    if source_lines is None:
        source_lines = [to_text(line).rstrip("\r\n") for line in linecache.getlines(source_name)]
    return source_lines


def get_compiled_file_source(filename, header_lines=None):
    """Get the path to the Coconut source of the given compiled file, "" if it's a compiled file whose source isn't known,
    or None if it isn't a compiled Coconut file. If header_lines is given, it should be the first lines of the file
    (at least header_comment_lines of them, if it has that many), which are otherwise read with linecache."""
    is_compiled = False
    for ln in range(1, header_comment_lines + 1):
        if header_lines is None:
            line = getline(filename, ln)
        elif ln <= len(header_lines):
            line = to_text(header_lines[ln - 1])
        else:
            break
        if compiled_with_coconut_regex.match(line):
            is_compiled = True
            continue
        match = compiled_from_source_regex.match(line)
        if match:
            # (which is absolute if it's on a different drive on Windows)
            return os.path.normpath(os.path.join(os.path.dirname(filename), match.group(1).replace("/", os.sep)))
    return "" if is_compiled else None


def get_header_end(filename):
    """Get the last line of the given file that's part of the header that Coconut puts at the start of compiled files, or 0 if it doesn't
    have one."""
    if get_compiled_file_source(filename) is None:
        return 0
    lines = linecache.getlines(filename)
    for ln, line in enumerate(lines, 1):
        if compiled_code_section_regex.match(to_text(line)):
            return ln - 1
    return len(lines)


def is_in_coconut_header(filename, lineno):
    """Whether the given line of the given file is part of the header that Coconut puts at the start of compiled files."""
    return lineno <= get_header_end(filename)


def get_line_number_comment(compiled_line):
    """Get the line of the Coconut source that the comment at the end of the given line of compiled code says that it came from, or
    None if it doesn't have one."""
    match = line_number_comment_regex.search(compiled_line)
    if match is None:
        match = keep_lines_comment_regex.search(compiled_line)
    return None if match is None else int(match.group(1))


def get_source_line_before(compiled_lines, source_lines, ln, end_ln, source_ln):
    """Get the line of the Coconut source that line ln of the given lines of compiled code came from, where it's part of a statement
    that ends on line end_ln, whose comment says that it came from source_ln."""
    # Coconut's line number for the statement is the line the string ends on, unless the statement is in parentheses
    end_of_string = re.match(r'.*?("""|\'\'\')', compiled_lines[end_ln - 1])
    if (
        end_of_string is None
        or not 1 <= source_ln <= len(source_lines)
        or not source_lines[source_ln - 1].startswith(end_of_string.group(0))
    ):
        return source_ln
    start_ln = max(1, source_ln - (end_ln - ln))
    # (the expressions in an f-string can be on more lines in the source than in the compiled code)
    for i in range(start_ln, 0, -1):
        if '"""' in source_lines[i - 1] or "'''" in source_lines[i - 1]:
            return i
    return start_ln


def get_uncommented_source_line(compiled_lines, source_lines, ln):
    """Get the line of the Coconut source that line ln of the given lines of compiled code, which doesn't have a comment giving it, came
    from. Since only the last line of a statement with a multi-line string in it can have a comment, that depends on the next one that
    does. Returns None if there isn't one or ln is in the header."""
    for end_ln in range(ln + 1, len(compiled_lines) + 1):
        compiled_line = compiled_lines[end_ln - 1]
        if compiled_code_section_regex.match(compiled_line):
            return None
        source_ln = get_line_number_comment(compiled_line)
        if source_ln is not None:
            return get_source_line_before(compiled_lines, source_lines, ln, end_ln, source_ln)
    return None


def get_coconut_source_line(filename, lineno):
    """Get (path or name of the Coconut source, line number in it, that line of it or None) for where the given line of
    compiled code came from in the Coconut source, or None if it isn't a line of compiled Coconut code."""
    compiled_line = getline(filename, lineno)
    if not compiled_line:
        return None
    source_ln = get_line_number_comment(compiled_line)
    kept_line = None
    if line_number_comment_regex.search(compiled_line) is None:
        match = keep_lines_comment_regex.search(compiled_line)
        if match is not None:
            kept_line = match.group(2).strip() or None

    source_lines = None
    if filename in unwritten_sources:
        source_name, source_lines = unwritten_sources[filename]
    else:
        source_name = get_compiled_file_source(filename)
        if source_name is None:
            return None

    if source_ln is None:
        source_ln = get_uncommented_source_line(
            [to_text(line).rstrip("\r\n") for line in linecache.getlines(filename)],
            [to_text(line).rstrip("\r\n") for line in linecache.getlines(source_name)] if source_lines is None else source_lines,
            lineno,
        )
        if source_ln is None:
            return None

    source_line = None
    if source_lines is not None:
        if 1 <= source_ln <= len(source_lines):
            source_line = source_lines[source_ln - 1]
    elif source_name:
        source_line = getline(source_name, source_ln)
    if source_line is not None:
        source_line = source_line.strip() or None
    if source_line is None:
        source_line = kept_line
    return source_name, source_ln, source_line


def get_coconut_source_context(filename, lineno, shown_linenos, max_distance=5):
    """Get (path or name of the Coconut source, line number in it, [each line of it to show, ...], number of the first one) for something
    that shows more than one line of the code of each frame, and would show the given lines around the given line of the given compiled
    file, or None if it isn't a line of compiled Coconut code or its Coconut source can't be found."""
    source_info = get_coconut_source_line(filename, lineno)
    if source_info is None:
        return None
    source_name, source_ln, _ = source_info
    source_lines = get_source_lines(filename, source_name)
    if not 1 <= source_ln <= len(source_lines):
        return None
    first_ln = last_ln = source_ln
    for shown_lineno in shown_linenos:
        shown_info = get_coconut_source_line(filename, shown_lineno)
        if shown_info is not None and abs(shown_info[1] - source_ln) <= max_distance:
            first_ln, last_ln = min(first_ln, shown_info[1]), max(last_ln, shown_info[1])
    return source_name, source_ln, source_lines[first_ln - 1:last_ln], first_ln


def coconut_source_lines_for(filename, lineno):
    """Get the lines to show under the given frame of a traceback giving where in the Coconut source it came from
    (or "" if it isn't a frame of compiled Coconut code)."""
    try:
        filename = to_text(filename)
        source_info = get_coconut_source_line(filename, lineno)
        if source_info is None:
            return ""
        source_name, source_ln, source_line = source_info
        if source_name:
            out = source_indent + 'compiled from "' + source_name + '", line ' + str(source_ln)
        else:
            out = source_indent + "compiled from line " + str(source_ln) + " of the Coconut source"
        if source_line is not None:
            out += ":\n" + source_indent + "  " + to_text(source_line)
        return to_native(out + "\n")
    except Exception:
        # (showing a traceback should never fail because of this)
        return ""


def without_repeated_comment(shown, filename, lineno):
    """Get the given text (as text), which shows the given line of code and then has its coconut_source_lines_for, without the comment at
    the end of the line of code that says where in the Coconut source it came from, unless it has a different line than they do."""
    try:
        compiled_line = getline(to_text(filename), lineno).rstrip()
        source_info = get_coconut_source_line(to_text(filename), lineno)
        match = line_number_comment_regex.search(compiled_line)
        if match is None:
            match = keep_lines_comment_regex.search(compiled_line)
            if match is not None and (source_info is None or "".join((source_info[2] or "").split()) != "".join(match.group(2).split())):
                return shown
        if match is None or source_info is None:
            return shown
        comment = match.group(0).strip()
        return "\n".join(line.rstrip()[:-len(comment)].rstrip() if line.rstrip().endswith(comment) else line for line in shown.split("\n"))
    except Exception:
        # (showing a traceback should never fail because of this)
        return shown


# -----------------------------------------------------------------------------------------------------------------------
# COMPILED FILES:
# -----------------------------------------------------------------------------------------------------------------------


def read_text(path):
    """Read the given source file as text, in the encoding that it says it's in, if any."""
    with open(path, "rb") as opened:
        contents = opened.read()
    encoding, _ = get_source_encoding(contents)
    try:
        text = contents.decode(encoding, "replace")
    except LookupError:
        text = contents.decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_header_lines(path):
    """Read the lines at the start of the given file that might give where it was compiled from (or [] if it can't be read)."""
    lines = []
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as opened:
            for line in opened:
                lines.append(line)
                if len(lines) >= header_comment_lines:
                    break
    except (IOError, OSError):
        pass
    return lines


def same_path(path1, path2):
    """Whether the two given paths are to the same file."""
    return os.path.normcase(os.path.realpath(path1)) == os.path.normcase(os.path.realpath(path2))


def get_coconut_source_path(compiled_path):
    """Get the path to the Coconut source file that the given file was compiled from, or None if it isn't a compiled
    Coconut file whose Coconut source can be found."""
    if not compiled_path.endswith(".py"):
        return None
    source_path = get_compiled_file_source(compiled_path, read_header_lines(compiled_path))
    if source_path and os.path.isfile(source_path):
        return source_path
    return None


def get_compiled_line_map(compiled_code):
    """Map each line number of the given compiled Coconut code that ends in a comment giving the line of the Coconut
    source it came from to that line of the Coconut source."""
    line_map = {}
    # (not splitlines, which also splits lines on characters that Python doesn't, such as form feeds)
    for i, line in enumerate(compiled_code.split("\n")):
        source_ln = get_line_number_comment(line)
        if source_ln is not None:
            line_map[i + 1] = source_ln
    return line_map


# matches where the code that matches the parameters of a pattern-matching function starts, raises an error, or sets a variable, and the
#  line before where it starts for a case def, which only raises one error, after all of its cases
match_params_regex = re.compile(r"(_coconut_FunctionMatchError = )|(raise _coconut_FunctionMatchError\()|\w+ = _coconut_match_set_name_", re.U)
case_def_check_var_regex = re.compile(r"\s*_coconut_match_check_\d+ = False")


def join_param_lines(compiled_code, line_map, join_errors=True):
    """Change the given get_compiled_line_map such that the code that matches the parameters of a function is all on the line that its
    definition starts on (other than, unless join_errors, the errors for when they don't match), even if they're on lines of their own,
    as in Python, where calling a function doesn't run the lines that its parameters are on."""
    lines = compiled_code.split("\n")
    # [[its indentation, the first of its lines that isn't done, the line of its definition or None for a case def], ...] for the
    #  functions that a line is in
    funcs = []
    for i, line in enumerate(lines):
        code = line.lstrip()
        if not code or code.startswith("#"):
            continue
        indent = len(line) - len(code)
        while funcs and funcs[-1][0] > indent:
            funcs.pop()
        match = match_params_regex.match(code)
        if match is None:
            continue
        is_start, is_error = match.groups()
        if is_start:
            funcs.append([indent, i + 1, None if case_def_check_var_regex.match(lines[i - 1]) else line_map.get(i + 1)])
        elif funcs and funcs[-1][2] is not None and (is_error or funcs[-1][0] == indent):
            _, start, def_ln = funcs[-1]
            for ln in range(start, i + 2):
                if ln in line_map and (join_errors or not is_error or ln <= i):
                    line_map[ln] = def_ln
            funcs[-1][1] = i + 2
    return line_map


def has_code_without_line_numbers(compiled_code, line_map):
    """Whether the given compiled Coconut code (with the given line map) has code that doesn't say what line of the Coconut
    source it came from, i.e. whether it was compiled with --no-line-numbers (and without --keep-lines)."""
    if line_map:
        return False
    section_match = compiled_code_section_regex.search(compiled_code)
    if section_match is not None:
        compiled_code = compiled_code[section_match.end():]
    for line in compiled_code.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return True
    return False


def compile_coconut_source(source_code):
    """Compile the given Coconut source code (with the comments giving the line each line came from)."""
    from coconut.compiler import Compiler
    from coconut.terminal import logger
    with logger.collect_warnings():
        return Compiler(target="sys").parse_sys(source_code)


# -----------------------------------------------------------------------------------------------------------------------
# HOOKS:
# -----------------------------------------------------------------------------------------------------------------------

# the functions that use_coconut_tracebacks replaced (or None while it's off)
original_functions = None


def with_source_line_number(frame_str, filename, lineno):
    """Get the given frame of a traceback with the number of the line that it came from in the Coconut source instead of in the compiled
    code, if that's all that there is to show about where it came from, or else None. That's when nobody can look at either in a file
    (as for input to the interpreter), and either both lines have the same code (other than spaces) or the compiled one only raises the
    error for a pattern that didn't match."""
    try:
        filename = to_text(filename)
        if filename not in unwritten_sources:
            return None
        source_info = get_coconut_source_line(filename, lineno)
        if source_info is None:
            return None
        source_name, source_ln, source_line = source_info
        compiled_line, has_comment = line_number_comment_regex.subn("", getline(filename, lineno))
        if source_name != filename or not has_comment or source_line is None:
            return None
        raises_match_error = raise_match_error_regex.match(compiled_line) is not None
        if not raises_match_error and "".join(compiled_line.split()) != "".join(source_line.split()):
            return None
        frame_lines = to_text(frame_str).split("\n")
        old_location, new_location = (', line {n}'.format(n=n) for n in (lineno, source_ln))
        location, sep, name = frame_lines[0].rpartition(", in ")
        if not sep or not location.endswith(old_location):
            return None
        frame_lines[0] = location[:-len(old_location)] + new_location + sep + name
        if raises_match_error:
            frame_lines = [frame_lines[0], source_indent + to_text(source_line).strip(), ""]
        return to_native("\n".join(shown_line_number_comment_regex.sub("", line) for line in frame_lines))
    except Exception:
        # (showing a traceback should never fail because of this)
        return None


def makes_later_tail_call(filename, lineno, name):
    """Whether the given frame is of a tail call optimized function making a tail call that it was returned, rather than calling the
    function that it wraps, in which case the function that made that tail call (at least) isn't in the traceback."""
    if name != tail_call_optimized_func_name:
        return False
    if filename == header_code_filename:
        # (which isn't in any file, but is what coconut.__coconut__ runs, in which the wrapped function is called first)
        code = getattr(sys.modules.get("coconut.__coconut__"), "_coconut_tco_code", None)
        call_linenos = [] if code is None else [ln for _, ln in dis.findlinestarts(code) if ln is not None and ln > code.co_firstlineno]
        return bool(call_linenos) and lineno > min(call_linenos)
    return "call_func(*args" in getline(filename, lineno)


def without_header_frames(frames, get_frame_info):
    """Get the given list of the frames of a traceback without the ones of functions in Coconut's header, such as built-ins, other than
    any that makes_later_tail_call, or only without the ones in the header that the interpreter runs, which isn't in any file, if there
    would be none left. get_frame_info should get the (filename, line number, function name) of a frame."""
    header_ends = {}
    shown, in_files, any_left = [], [], False
    for frame in frames:
        filename, lineno, name = get_frame_info(frame)
        filename = to_text(filename)
        in_file = filename != header_code_filename
        if in_file:
            in_files.append(frame)
            if filename not in header_ends:
                header_ends[filename] = get_header_end(filename)
        # (an error while running the header itself, rather than a function in it, should show where)
        if in_file and (lineno is None or lineno > header_ends[filename] or name == "<module>"):
            shown.append(frame)
            any_left = True
        elif makes_later_tail_call(filename, lineno, name):
            shown.append(frame)
    return shown if any_left else in_files


def without_header_frame_summaries(stack_summary):
    """Get the given StackSummary without_header_frames."""
    try:
        shown = without_header_frames(stack_summary, lambda frame_summary: (frame_summary.filename, frame_summary.lineno, frame_summary.name))
    except Exception:
        # (showing a traceback should never fail because of this)
        return stack_summary
    return stack_summary if len(shown) == len(stack_summary) else traceback.StackSummary.from_list(shown)


def show_coconut_source(frame_str, filename, lineno, name, only_code=False):
    """Get the given frame formatted by the traceback module with where in the Coconut source it came from (or, for a frame in the header
    that makes_later_tail_call, just that there are functions missing). If only_code, there's nothing in the formatted frame but code (and
    what marks where in it the error is), which can be more than one line."""
    try:
        if makes_later_tail_call(to_text(filename), lineno, name):
            return to_native(missing_tail_calls_note)
        location, sep, code = to_text(frame_str).partition("\n")
        location = lambda_name_regex.sub("<lambda>", location)
        frame_str = to_native(location + sep + code)
        simplified = with_source_line_number(frame_str, filename, lineno)
        if simplified is not None:
            return simplified
        source_lines = to_text(coconut_source_lines_for(filename, lineno))
        if source_lines.count("\n") > 1:  # (if we have the line of the Coconut source)
            code_lines = code.split("\n")
            code_len = 2 if marker_line_regex.match(ansi_color_regex.sub("", code_lines[1])) else 1
            if raise_match_error_regex.match(getline(to_text(filename), lineno)):
                code_lines[:code_len] = []
            elif only_code:
                # (the rest of the compiled statement would come between the line that the error is on and the Coconut line it came from)
                code_lines[code_len:] = [""]
            code = "\n".join(code_lines)
        return to_native(location + sep + without_repeated_comment(code, filename, lineno) + source_lines)
    except Exception:
        # (showing a traceback should never fail because of this)
        return frame_str


def add_coconut_source_lines(formatted_frames):
    """Add where in the Coconut source each of the given frames formatted by the traceback module came from."""
    out = []
    for frame_str in formatted_frames:
        match = frame_line_regex.match(frame_str)
        if match is not None:
            frame_str = show_coconut_source(frame_str, match.group(1), int(match.group(2)), match.group(3))
        out.append(frame_str)
    return out


def is_match_error(exc_value):
    """Whether the given exception is one of Coconut's MatchErrors, without importing Coconut's header if nothing has used it."""
    MatchError = sys.__dict__.get("_coconut_MatchError")
    return MatchError is not None and isinstance(exc_value, MatchError)


# whether each thread is in explain_match_error
explaining = threading.local()


def explain_match_error(exc_value):
    """Get text that says which part of the pattern didn't match which part of the value for the given MatchError, or "" if there isn't
    anything (that's certain) to say."""
    if getattr(explaining, "is_explaining", False):
        # (this shows the values that didn't match, whose __repr__s could themselves get the traceback that's being shown)
        return ""
    explaining.is_explaining = True
    try:
        from coconut.match_explainer import get_explanation
        return "".join("  " + " ".join(line.split("\n")) + "\n" for line in get_explanation(exc_value))
    except Exception:
        # (showing a traceback should never fail because of this)
        return ""
    finally:
        explaining.is_explaining = False


def format_frame_summary(self, frame_summary, *args, **kwargs):
    """StackSummary.format_frame_summary that also shows where in the Coconut source the frame came from."""
    out = original_functions["format_frame_summary"](self, frame_summary, *args, **kwargs)
    if out is not None and frame_summary.lineno is not None:
        out = show_coconut_source(out, frame_summary.filename, frame_summary.lineno, frame_summary.name, only_code=not frame_summary.locals)
    return out


def format_stack_summary(self, *args, **kwargs):
    """StackSummary.format that leaves out frames in the header, for when format_frame_summary does the rest."""
    # (rather than having format_frame_summary return None for them, since formatting a traceback with one failed on PyPy 3.11)
    return original_functions["format"](without_header_frame_summaries(self), *args, **kwargs)


def format_stack_summary_with_source(self, *args, **kwargs):
    """StackSummary.format that also shows where in the Coconut source each frame came from."""
    return add_coconut_source_lines(original_functions["format"](without_header_frame_summaries(self), *args, **kwargs))


def format_list(extracted_list):
    """traceback.format_list that also shows where in the Coconut source each frame came from."""
    try:
        extracted_list = without_header_frames(extracted_list, lambda frame: frame[:3])
    except Exception:
        # (showing a traceback should never fail because of this)
        pass
    return add_coconut_source_lines(original_functions["format_list"](extracted_list))


def init_traceback_exception(self, exc_type, exc_value, exc_traceback, *args, **kwargs):
    """TracebackException.__init__ that also finds what to say about why a pattern didn't match if it raised a MatchError."""
    original_functions["init_traceback_exception"](self, exc_type, exc_value, exc_traceback, *args, **kwargs)
    # (this is also used for just what the exception says, without its traceback, which has to stay the same, e.g. for doctests)
    if exc_traceback is not None and is_match_error(exc_value):
        self.coconut_explanation = explain_match_error(exc_value)


def format_traceback_exception_only(self, *args, **kwargs):
    """TracebackException.format_exception_only that calls statement lambdas what Python calls lambdas, as in the TypeError for calling
    one with the wrong arguments, and says why a pattern didn't match after its MatchError."""
    explanation = getattr(self, "coconut_explanation", "")
    for line in original_functions["format_traceback_exception_only"](self, *args, **kwargs):
        yield lambda_name_regex.sub("<lambda>", line) + explanation
        explanation = ""


def format_exception_only(*args, **kwargs):
    """The same for traceback.format_exception_only on Python 2, which doesn't have TracebackException."""
    lines = original_functions["format_exception_only"](*args, **kwargs)
    return [to_native(lambda_name_regex.sub("<lambda>", to_text(line))) if lambda_name_regex.search(to_text(line)) else line for line in lines]


def print_tb(tb, limit=None, file=None):
    """traceback.print_tb that also shows where in the Coconut source each frame came from."""
    if file is None:
        file = sys.stderr
    for frame_str in traceback.format_tb(tb, limit):
        file.write(frame_str)


def coconut_excepthook(exc_type, exc_value, exc_tb):
    """sys.excepthook that prints tracebacks with the traceback module, so they show where in the Coconut source each frame came from
    (which Python's own sys.excepthook only does on Python 3.13+)."""
    traceback.print_exception(exc_type, exc_value, exc_tb)


def coconut_thread_excepthook(args):
    """threading.excepthook that prints tracebacks with the traceback module, so they show where in the Coconut source each frame came from
    (which Python's own threading.excepthook only does on Python 3.13+). Otherwise the same as Python's own."""
    if args.exc_type is SystemExit:
        return
    if sys.stderr is not None:
        stderr = sys.stderr
    elif args.thread is not None:
        stderr = getattr(args.thread, "_stderr", None)
        if stderr is None:
            return
    else:
        return
    if args.thread is not None:
        name = args.thread.name
    else:
        name = threading.get_ident()
    print("Exception in thread {name}:".format(name=name), file=stderr)
    stderr.flush()
    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback, file=stderr)
    stderr.flush()


def make_coconut_formatwarnmsg_impl(formatwarnmsg_impl):
    """Wrap the warnings module's _formatwarnmsg_impl (which formats every warning on Python 3.6+) so that it also shows where
    in the Coconut source the warning came from."""
    def coconut_formatwarnmsg_impl(msg):
        """Format a warning the standard way, then show where in the Coconut source it came from."""
        return without_repeated_comment(formatwarnmsg_impl(msg), msg.filename, msg.lineno) + coconut_source_lines_for(msg.filename, msg.lineno)
    coconut_formatwarnmsg_impl.coconut_wraps = formatwarnmsg_impl
    return coconut_formatwarnmsg_impl


def make_coconut_formatwarning(formatwarning):
    """Wrap warnings.formatwarning (which formats every warning below Python 3.6) so that it also shows where in the Coconut
    source the warning came from."""
    def coconut_formatwarning(message, category, filename, lineno, line=None):
        """warnings.formatwarning that also shows where in the Coconut source the warning came from."""
        out = formatwarning(message, category, filename, lineno, line)
        source_lines = coconut_source_lines_for(filename, lineno)
        if isinstance(out, py_bytes):
            out = to_native(without_repeated_comment(to_text(out), filename, lineno))
        else:  # (on Python 2, a warning with a unicode message is formatted as unicode)
            out = without_repeated_comment(out, filename, lineno)
            source_lines = to_text(source_lines)
        return out + source_lines
    coconut_formatwarning.coconut_wraps = formatwarning
    return coconut_formatwarning


def get_default_thread_excepthook():
    """Get Python's own threading.excepthook, or None if there isn't one."""
    default_hook = getattr(threading, "__excepthook__", None)  # Python 3.10+
    if default_hook is None:
        try:
            from _thread import _excepthook as default_hook  # Python 3.8-3.9
        except ImportError:
            return None
    return default_hook


def use_coconut_tracebacks(on=True):
    """Make tracebacks show, under each frame of compiled Coconut code, where in the Coconut source it came from (or stop doing so)."""
    global original_functions
    if on:
        if original_functions is not None:
            return
        original_functions = {}
        StackSummary = getattr(traceback, "StackSummary", None)
        if StackSummary is not None and hasattr(StackSummary, "format_frame_summary"):  # Python 3.11+
            original_functions["format_frame_summary"] = StackSummary.format_frame_summary
            StackSummary.format_frame_summary = format_frame_summary
            original_functions["format"] = StackSummary.format
            StackSummary.format = format_stack_summary
        elif StackSummary is not None:  # Python 3.5-3.10
            original_functions["format"] = StackSummary.format
            StackSummary.format = format_stack_summary_with_source
        else:  # Python 2 (where traceback.print_tb doesn't use traceback.format_list)
            original_functions["format_list"] = traceback.format_list
            traceback.format_list = format_list
            original_functions["print_tb"] = traceback.print_tb
            traceback.print_tb = print_tb
            original_functions["format_exception_only"] = traceback.format_exception_only
            traceback.format_exception_only = format_exception_only
        TracebackException = getattr(traceback, "TracebackException", None)
        if TracebackException is not None:
            original_functions["format_traceback_exception_only"] = TracebackException.format_exception_only
            TracebackException.format_exception_only = format_traceback_exception_only
            original_functions["init_traceback_exception"] = TracebackException.__init__
            TracebackException.__init__ = init_traceback_exception
        # (Python's own sys.excepthook and threading.excepthook only use the traceback module on Python 3.13+,
        #  so we replace them below that, unless something else has replaced them already)
        if sys.version_info < (3, 13) and sys.excepthook is sys.__excepthook__:
            original_functions["excepthook"] = sys.excepthook
            sys.excepthook = coconut_excepthook
        thread_excepthook = getattr(threading, "excepthook", None)  # Python 3.8+
        if sys.version_info < (3, 13) and thread_excepthook is not None and thread_excepthook is get_default_thread_excepthook():
            original_functions["thread_excepthook"] = thread_excepthook
            threading.excepthook = coconut_thread_excepthook
        # (on Python 3.6+, the warnings module formats every warning with warnings._formatwarnmsg_impl, which it looks up
        #  on the warnings module each time, so we wrap that rather than replacing warnings.formatwarning, since replacing
        #  warnings.formatwarning makes the warnings module leave out where objects in ResourceWarnings were allocated)
        formatwarnmsg_impl = getattr(warnings, "_formatwarnmsg_impl", None)
        if callable(formatwarnmsg_impl):
            original_functions["formatwarnmsg_impl"] = formatwarnmsg_impl
            setattr(warnings, "_formatwarnmsg_impl", make_coconut_formatwarnmsg_impl(formatwarnmsg_impl))
        elif getattr(warnings.formatwarning, "__module__", None) == "warnings":
            original_functions["formatwarning"] = warnings.formatwarning
            warnings.formatwarning = make_coconut_formatwarning(warnings.formatwarning)
    else:
        if original_functions is None:
            return
        StackSummary = getattr(traceback, "StackSummary", None)
        for name, func in original_functions.items():
            if name == "excepthook":
                if sys.excepthook is coconut_excepthook:
                    sys.excepthook = func
            elif name == "thread_excepthook":
                if threading.excepthook is coconut_thread_excepthook:
                    threading.excepthook = func
            elif name == "formatwarnmsg_impl":
                if getattr(getattr(warnings, "_formatwarnmsg_impl", None), "coconut_wraps", None) is func:
                    setattr(warnings, "_formatwarnmsg_impl", func)
            elif name == "formatwarning":
                if getattr(warnings.formatwarning, "coconut_wraps", None) is func:
                    warnings.formatwarning = func
            elif name in ("format_frame_summary", "format"):
                setattr(StackSummary, name, func)
            elif name == "format_traceback_exception_only":
                if traceback.TracebackException.format_exception_only is format_traceback_exception_only:
                    traceback.TracebackException.format_exception_only = func
            elif name == "init_traceback_exception":
                if traceback.TracebackException.__init__ is init_traceback_exception:
                    traceback.TracebackException.__init__ = func
            else:
                setattr(traceback, name, func)
        original_functions = None
