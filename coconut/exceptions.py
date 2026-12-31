#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Exceptions for use in the compiler.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import traceback

from coconut._pyparsing import (
    lineno,
    col as getcol,
)

from coconut.constants import (
    PY310,
    taberrfmt,
    report_this_text,
    min_squiggles_in_err_msg,
    default_max_err_msg_lines,
    max_err_msg_line_len,
)
from coconut.util import (
    pickleable_obj,
    clip,
    literal_lines,
    clean,
    get_displayable_target,
    normalize_newlines,
    highlight,
    to_text,
)

# -----------------------------------------------------------------------------------------------------------------------
# EXCEPTIONS:
# ----------------------------------------------------------------------------------------------------------------------


if PY2:
    class CoconutPy2SyntaxError(SyntaxError):
        """A SyntaxError whose message can contain non-ASCII characters on Python 2.

        Python 2's unicode() of a SyntaxError calls its __str__, which only handles ASCII, so tracebacks
        of SyntaxErrors with non-ASCII messages would show '<unprintable SyntaxError object>'."""

        def __unicode__(self):
            """Get the message, with the file and line as in Python 2's SyntaxError.__str__."""
            msg = str(self.msg)
            filename = self.filename if isinstance(self.filename, (py_str, str)) else None
            lineno = self.lineno if isinstance(self.lineno, int) else None
            if filename is not None and lineno is not None:
                return msg + " (" + str(os.path.basename(filename)) + ", line " + str(lineno) + ")"
            if filename is not None:
                return msg + " (" + str(os.path.basename(filename)) + ")"
            if lineno is not None:
                return msg + " (line " + str(lineno) + ")"
            return msg

        def __str__(self):
            """Get the message with non-ASCII characters escaped, as Python 2's traceback module does."""
            return self.__unicode__().encode("ascii", "backslashreplace")

    # (so tracebacks still say SyntaxError, and pickling gives a plain SyntaxError)
    CoconutPy2SyntaxError.__name__ = SyntaxError.__name__
    CoconutPy2SyntaxError.__module__ = SyntaxError.__module__

    _SyntaxError = CoconutPy2SyntaxError
else:
    _SyntaxError = SyntaxError


def shorten_line(line, point, endpoint, show_endpoint=False):
    """Get (line, point, endpoint) with only the part of line around point (or endpoint, if show_endpoint) if it's too long to
    show all of in an error message."""
    if len(line) <= max_err_msg_line_len:
        return line, point, endpoint
    # (starting at least a third of what's shown before the error, and showing all of the error if possible)
    context_len = max_err_msg_line_len // 3
    if show_endpoint:
        start = max(point - context_len, endpoint - 2 * context_len)
    else:
        start = point - context_len
    start = clip(start, 0, len(line) - max_err_msg_line_len)
    end = start + max_err_msg_line_len
    before = "..." if start > 0 else ""
    after = "..." if end < len(line) else ""
    point, endpoint = (
        len(before) + ind - start if start <= ind <= end else 0 if ind < start else len(before) + max_err_msg_line_len
        for ind in (point, endpoint)
    )
    return before + line[start:end] + after, point, endpoint


class BaseCoconutException(BaseException, pickleable_obj):
    """Coconut BaseException."""

    def __init__(self, message, item=None, extra=None):
        """Creates the Coconut exception."""
        self.args = (message, item, extra)

    def message(self, message, item, extra):
        """Uses arguments to create the message."""
        if item is not None:
            message += ": " + ascii(item)
        if extra is not None:
            message += " (" + str(extra) + ")"
        return message

    def syntax_err(self):
        """Converts to a SyntaxError."""
        return _SyntaxError(str(self))

    def __str__(self):
        """Get the exception message."""
        try:
            return self.message(*self.args)
        except BaseException:
            # (without the exceptions being handled when this was called, which, if this is one of them, would show
            #  this message again inside itself, and so on)
            return "error printing " + self.__class__.__name__ + ":\n" + (traceback.format_exc() if PY2 else traceback.format_exc(chain=False))

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, self.args)

    def __repr__(self):
        """Get a representation of the exception."""
        return self.__class__.__name__ + "(" + ", ".join(
            repr(arg) for arg in self.args if arg is not None
        ) + ")"


class CoconutException(BaseCoconutException, Exception):
    """Coconut Exception."""


class CoconutSyntaxError(CoconutException):
    """Coconut SyntaxError."""
    argnames = ("message", "source", "point", "ln", "extra", "endpoint", "filename")

    def __init__(self, message, source=None, point=None, ln=None, extra=None, endpoint=None, filename=None):
        """Creates the Coconut SyntaxError."""
        self.args = (message, source, point, ln, extra, endpoint, filename)

    @property
    def kwargs(self):
        """Get the arguments as keyword arguments."""
        return dict(zip(self.argnames, self.args))

    # (line, col, end_line, end_col), all 0-based, of the error in the original source;
    #  set by the compiler when known (see Compiler.get_err_location)
    location = None

    @property
    def line(self):
        """The 0-based line of the start of the error in the original source, or None if unknown."""
        return None if self.location is None else self.location[0]

    @property
    def col(self):
        """The 0-based column of the start of the error in the original source, or None if unknown."""
        return None if self.location is None else self.location[1]

    @property
    def end_line(self):
        """The 0-based line of the end of the error in the original source, or None if unknown."""
        return None if self.location is None else self.location[2]

    @property
    def end_col(self):
        """The 0-based column of the end of the error in the original source, or None if unknown."""
        return None if self.location is None else self.location[3]

    # (old, new): a replacement that fixes the error, of the text old at or near its location with new,
    #  set by the compiler when it knows one (see Compiler.make_err); editors offer these as quick fixes
    suggestion = None
    # whether making that replacement can't change what the code does, in which case the formatter makes it
    keeps_meaning = False
    # whether it's only what was probably meant, in which case editors only make it when asked for that one
    is_guess = False

    # whether the error is at the end of the code, for a parse error (whose last line is as far as parsing got) or an unclosed
    #  string, such that more code after it could fix it (see Compiler.check_complete)
    at_end = False
    # whether it's a parse error that just says what the parser didn't expect, since the compiler couldn't tell what's wrong (see
    #  Compiler.explain_with_fix)
    is_unexplained = False
    # for an error in a format string's expression, (where in the source it starts, the expression, on one line), until the compiler has
    #  tried to say more about it (see Compiler.explain_f_str_expr_err)
    f_str_expr = None

    # the other errors to show along with this one: the rest of the syntax errors and --strict errors in the same code, since
    #  only the first one that's found gets raised (see Compiler.parse)
    other_errors = ()

    def set_other_errors(self, errs):
        """Set the other errors to show along with this one."""
        self.other_errors = tuple(errs)
        # (which tracebacks show, from Python 3.11 on, as does format_error on every version)
        self.__notes__ = [err.__class__.__name__ + ": " + str(err) for err in self.other_errors]
        return self

    def format_all(self):
        """Get what to show for this error and its other errors, in the order that they come in in the code."""
        errs = (self,) + self.other_errors
        if self.location is not None:
            errs = sorted(errs, key=lambda err: (0, 0) if err.location is None else err.location[:2])
        return "\n".join(err.__class__.__name__ + ": " + str(err) for err in errs)

    @property
    def bare_message(self):
        """The error message without its line number or source snippet."""
        kwargs = self.kwargs
        for argname in ("source", "point", "ln", "endpoint", "filename"):
            if argname in kwargs:
                kwargs[argname] = None
        return self.message(**kwargs)

    def __reduce__(self):
        """Get pickling information, including the error location, suggested fix, and other errors."""
        state = {}
        if self.location is not None:
            state["location"] = self.location
        if self.suggestion is not None:
            state["suggestion"] = self.suggestion
            state["keeps_meaning"] = self.keeps_meaning
            state["is_guess"] = self.is_guess
        if self.other_errors:
            state["other_errors"] = self.other_errors
            state["__notes__"] = self.__notes__
        if not state:
            return (self.__class__, self.args)
        return (self.__class__, self.args, state)

    point_to_endpoint = False
    max_err_msg_lines = default_max_err_msg_lines

    def set_formatting(self, point_to_endpoint=None, max_err_msg_lines=None):
        """Sets formatting values."""
        if point_to_endpoint is not None:
            self.point_to_endpoint = point_to_endpoint
        if max_err_msg_lines is not None:
            self.max_err_msg_lines = max_err_msg_lines
        return self

    def message(self, message, source, point, ln, extra=None, endpoint=None, filename=None):
        """Creates a SyntaxError-like message."""
        message_parts = ["parsing failed" if message is None else message]
        if extra is not None:
            message_parts += [" (", str(extra), ")"]
        if ln is not None:
            message_parts += [" (line ", str(ln)]
            if filename is not None:
                message_parts += [" in '", to_text(filename), "'"]
            message_parts += [")"]
        if source:
            if point is None:
                for line in source.splitlines():
                    line, _, _ = shorten_line(clean(line), 0, 0)
                    message_parts += ["\n", " " * taberrfmt, line]
            else:
                source = normalize_newlines(source)
                point = clip(point, 0, len(source))

                if endpoint is None:
                    endpoint = 0
                endpoint = clip(endpoint, point, len(source))

                point_ln = lineno(point, source)
                endpoint_ln = lineno(endpoint, source)

                point_ind = getcol(point, source) - 1
                endpoint_ind = getcol(endpoint, source) - 1

                source_lines = tuple(literal_lines(source, keep_newlines=True))

                # (a point at the very end of source, after a final linebreak, is on a line of its own that
                #  source_lines doesn't have, so it points at the end of the line before)
                if source_lines and point_ln > len(source_lines):
                    point_ln = len(source_lines)
                    point_ind = len(source_lines[-1])
                if source_lines and endpoint_ln > len(source_lines):
                    endpoint_ln = len(source_lines)
                    endpoint_ind = len(source_lines[-1])

                # walk the endpoint line back until it points to real text
                while endpoint_ln > point_ln and not "".join(source_lines[endpoint_ln - 1:endpoint_ln]).strip():
                    endpoint_ln -= 1
                    endpoint_ind = len(source_lines[endpoint_ln - 1])

                # single-line error message
                if point_ln == endpoint_ln:
                    part = source_lines[point_ln - 1]
                    part_len = len(part)

                    part = part.lstrip()

                    # adjust all cols based on lstrip
                    point_ind -= part_len - len(part)
                    endpoint_ind -= part_len - len(part)

                    part = clean(part)

                    # adjust only cols that are too large based on clean/rstrip
                    point_ind = clip(point_ind, 0, len(part))
                    endpoint_ind = clip(endpoint_ind, point_ind, len(part))
                    part, point_ind, endpoint_ind = shorten_line(part, point_ind, endpoint_ind, show_endpoint=self.point_to_endpoint)

                    # add code to message, highlighting part only at end so as not to change len(part)
                    message_parts += ["\n", " " * taberrfmt, highlight(part)]

                    # add squiggles to message
                    err_len = endpoint_ind - point_ind
                    if (point_ind > 0 or endpoint_ind > 0) and err_len < len(part):
                        message_parts += ["\n", " " * (taberrfmt + point_ind)]
                        if err_len <= min_squiggles_in_err_msg:
                            if not self.point_to_endpoint:
                                message_parts += ["^"]
                            message_parts += ["~" * err_len]  # err_len ~'s when there's only an extra char in one spot
                            if self.point_to_endpoint:
                                message_parts += ["^"]
                        else:
                            message_parts += [
                                ("^" if not self.point_to_endpoint else "\\"),
                                "~" * (err_len - 1),  # err_len-1 ~'s when there's an extra char at the start and end
                                ("^" if self.point_to_endpoint else "/" if endpoint_ind < len(part) else "|"),
                            ]

                # multi-line error message
                else:
                    lines = []
                    for line in source_lines[point_ln - 1:endpoint_ln]:
                        lines.append(clean(line))

                    point_ind = clip(point_ind, 0, len(lines[0]))
                    endpoint_ind = clip(endpoint_ind, 0, len(lines[-1]))
                    lines[0], point_ind, _ = shorten_line(lines[0], point_ind, point_ind)
                    lines[-1], _, endpoint_ind = shorten_line(lines[-1], endpoint_ind, endpoint_ind)
                    lines[1:-1] = [shorten_line(line, 0, 0)[0] for line in lines[1:-1]]

                    max_line_len = max(len(line) for line in lines)

                    # add top squiggles
                    message_parts += ["\n", " " * (taberrfmt + point_ind)]
                    if point_ind >= len(lines[0]):
                        message_parts += ["|"]
                    else:
                        message_parts += ["/", "~" * (len(lines[0]) - point_ind - 1)]
                    message_parts += ["~" * (max_line_len - len(lines[0]) + 1), "\n"]

                    # add code, highlighting all of it together
                    code_parts = []
                    if len(lines) > self.max_err_msg_lines:
                        for i in range(self.max_err_msg_lines // 2):
                            code_parts += ["\n", " " * taberrfmt, lines[i]]
                        code_parts += ["\n", " " * (taberrfmt // 2), "..."]
                        for i in range(len(lines) - self.max_err_msg_lines // 2, len(lines)):
                            code_parts += ["\n", " " * taberrfmt, lines[i]]
                    else:
                        for line in lines:
                            code_parts += ["\n", " " * taberrfmt, line]
                    message_parts += highlight("".join(code_parts))

                    # add bottom squiggles
                    message_parts += [
                        "\n\n",
                        " " * taberrfmt + "~" * endpoint_ind,
                        ("^" if self.point_to_endpoint else "/" if 0 < endpoint_ind < len(lines[-1]) else "|"),
                    ]

        return "".join(message_parts)

    def syntax_err(self):
        """Creates a SyntaxError."""
        kwargs = self.kwargs
        if self.point_to_endpoint and "endpoint" in kwargs:
            point = kwargs["endpoint"]
        else:
            point = kwargs.get("point")
        ln = kwargs.get("ln")
        filename = kwargs.get("filename")
        kwargs["point"] = kwargs["endpoint"] = kwargs["ln"] = kwargs["filename"] = None

        err = _SyntaxError(self.message(**kwargs))
        if point is not None:
            err.offset = point
        if ln is not None:
            err.lineno = ln
        if filename is not None:
            err.filename = filename
        if self.other_errors:
            err.__notes__ = self.__notes__
        return err

    def python_syntax_err(self, filename, source):
        """Creates a SyntaxError like Python's own, for the file with the given name and source: rather than having the code in
        its message, it says where it is, such that tracebacks show that line of the file."""
        if self.location is None:
            err = self.syntax_err()
            err.filename = filename
            return err
        line, col, end_line, end_col = self.location
        if self.point_to_endpoint:
            line, col = end_line, max(end_col - 1, 0)
        source_lines = normalize_newlines(source).split("\n")
        err = _SyntaxError(self.bare_message)
        err.filename = filename
        err.lineno = line + 1
        err.offset = col + 1
        err.text = source_lines[line] + "\n" if line < len(source_lines) else ""
        if PY2:
            err.text = err.text.encode("utf-8")
        if PY310:
            err.end_lineno = err.lineno
            err.end_offset = (end_col if line == end_line else len(err.text.rstrip())) + 1
        if self.other_errors:
            err.__notes__ = self.__notes__
        return err

    # the attributes of what python_syntax_err returns, other than its filename, that say what the error is
    python_syntax_err_attrs = ("msg", "lineno", "offset", "text", "end_lineno", "end_offset", "__notes__")


class CoconutStyleError(CoconutSyntaxError):
    """Coconut --strict error."""

    def __init__(self, message, source=None, point=None, ln=None, extra="remove --strict to dismiss", endpoint=None, filename=None):
        """Creates the --strict Coconut error."""
        self.args = (message, source, point, ln, extra, endpoint, filename)


class CoconutTargetError(CoconutSyntaxError):
    """Coconut --target error."""
    argnames = ("message", "source", "point", "ln", "target", "endpoint", "filename")

    def __init__(self, message, source=None, point=None, ln=None, target=None, endpoint=None, filename=None):
        """Creates the --target Coconut error."""
        self.args = (message, source, point, ln, target, endpoint, filename)

    def message(self, message, source, point, ln, target, endpoint, filename):
        """Creates the --target Coconut error message."""
        if target is None:
            extra = None
        else:
            extra = "pass --target " + get_displayable_target(target) + " to fix"
        return super(CoconutTargetError, self).message(message, source, point, ln, extra, endpoint, filename)


class CoconutParseError(CoconutSyntaxError):
    """Coconut ParseError."""
    point_to_endpoint = True


class CoconutWarning(CoconutException):
    """Base Coconut warning."""

    # for a warning that could be repeated many times, what to show after the first few of them instead of the rest, with
    #  '{num}' for how many more there are, '{s}' for an 's' if that's not 1, and '{in_file}' for ' in' and the file that they're
    #  in, if that's known (see Logger.limiting_repeated_warnings)
    more_message = None


class CoconutSyntaxWarning(CoconutSyntaxError, CoconutWarning):
    """CoconutWarning with CoconutSyntaxError semantics."""


class CoconutInternalException(CoconutException):
    """Internal Coconut exception."""

    def message(self, *args, **kwargs):
        """Creates the Coconut internal exception message."""
        base_msg = super(CoconutInternalException, self).message(*args, **kwargs)
        if "\n" in base_msg:
            return base_msg + "\n" + report_this_text
        else:
            return base_msg + " " + report_this_text


class CoconutInternalSyntaxError(CoconutInternalException, CoconutSyntaxError):
    """Internal Coconut SyntaxError."""


class CoconutDeferredSyntaxError(CoconutException):
    """Deferred Coconut SyntaxError."""

    def __init__(self, message, loc, span_regex=None, suggestion=None):
        """Creates the Coconut exception.

        If given, span_regex is a regex for what the error is about, which the error points at the first
        match of (or of its first group, if it has one) on the rest of the line from loc, and suggestion
        is (old, new), a replacement of the text old at or near the error with new that fixes it."""
        self.args = (message, loc, span_regex, suggestion)

    def message(self, message, loc, span_regex=None, suggestion=None):
        """Uses arguments to create the message."""
        return message + " (loc " + str(loc) + ")"
