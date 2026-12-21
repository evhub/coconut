#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Coconut installation requirements.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from coconut.root import *  # NOQA

import re
import sys
import time
import traceback

from coconut.integrations import embed
from coconut.constants import (
    CPYTHON,
    WASM,
    PY34,
    NUMPY,
    IPY,
    MYPY,
    PYRIGHT,
    LSP,
    XONSH,
    WINDOWS,
    PURE_PYTHON,
    all_reqs,
    min_versions,
    max_versions,
    pinned_min_versions,
    supported_py3_vers,
    requests_sleep_times,
    embed_on_internal_exc,
)
from coconut.util import (
    ver_str_to_tuple,
    ver_tuple_to_str,
    get_next_version,
    assert_remove_prefix,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

try:
    import setuptools  # this import is expensive, so we keep it out of constants
    setuptools_version = tuple(int(x) for x in setuptools.__version__.split(".")[:2])
    using_modern_setuptools = setuptools_version >= (18,)
    supports_env_markers = setuptools_version >= (36, 2)
except Exception:
    using_modern_setuptools = False
    supports_env_markers = False

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def get_base_req(req, include_extras=True):
    """Get the name of the required package for the given requirement."""
    if isinstance(req, tuple):
        req = req[0]
    if not include_extras:
        req = req.split("[", 1)[0]
    return req


# C extensions can't be installed on WebAssembly (e.g. with Pyodide's micropip in the browser), which is CPython
not_wasm_check_str = "sys_platform!='emscripten' and sys_platform!='wasi'"
wasm_check_str = "sys_platform=='emscripten' or sys_platform=='wasi'"


def process_mark(mark):
    """Get the check string and whether it currently applies for the given mark."""
    assert not mark.startswith("py2"), "confusing mark; should be changed: " + mark
    if mark.startswith("py=="):
        ver = assert_remove_prefix(mark, "py==")
        if len(ver) == 1:
            ver_tuple = (int(ver),)
        else:
            ver_tuple = (int(ver[0]), int(ver[1:]))
        next_ver_tuple = get_next_version(ver_tuple)
        check_str = (
            "python_version>='" + ver_tuple_to_str(ver_tuple) + "'"
            + " and python_version<'" + ver_tuple_to_str(next_ver_tuple) + "'"
        )
        holds_now = (
            sys.version_info >= ver_tuple
            and sys.version_info < next_ver_tuple
        )
    elif mark in ("py3", "py>=3"):
        check_str = "python_version>='3'"
        holds_now = not PY2
    elif mark == "py<3":
        check_str = "python_version<'3'"
        holds_now = PY2
    elif mark.startswith("py<"):
        full_ver = assert_remove_prefix(mark, "py<")
        main_ver, sub_ver = full_ver[0], full_ver[1:]
        check_str = "python_version<'{main}.{sub}'".format(main=main_ver, sub=sub_ver)
        holds_now = sys.version_info < (int(main_ver), int(sub_ver))
    elif mark.startswith("py") or mark.startswith("py>="):
        full_ver = assert_remove_prefix(mark, "py")
        if full_ver.startswith(">="):
            full_ver = assert_remove_prefix(full_ver, ">=")
        main_ver, sub_ver = full_ver[0], full_ver[1:]
        check_str = "python_version>='{main}.{sub}'".format(main=main_ver, sub=sub_ver)
        holds_now = sys.version_info >= (int(main_ver), int(sub_ver))
    elif mark == "cpy":
        check_str = "platform_python_implementation=='CPython'"
        holds_now = CPYTHON
    elif mark == "windows":
        check_str = "os_name=='nt'"
        holds_now = WINDOWS
    elif mark == "notwasm":
        check_str = not_wasm_check_str
        holds_now = not WASM
    elif mark.startswith("mark"):
        check_str = None
        holds_now = True
    else:
        raise ValueError("unknown env marker " + repr(mark))
    return check_str, holds_now


def get_req_str(req):
    """Get the str that properly versions the given req."""
    req_str = get_base_req(req) + ">=" + ver_tuple_to_str(min_versions[req])
    if req in max_versions:
        max_ver = max_versions[req]
        if max_ver is None:
            max_ver = get_next_version(min_versions[req])
        if None in max_ver:
            assert all(v is None for v in max_ver), "invalid max version " + repr(max_ver)
            max_ver = get_next_version(
                min_versions[req],
                point_to_increment=len(max_ver) - 1,
            )
        req_str += ",<" + ver_tuple_to_str(max_ver)
    return req_str


def get_env_markers(req):
    """Get the environment markers for the given req."""
    if isinstance(req, tuple):
        return req[1].split(";")
    else:
        return ()


def get_reqs(which):
    """Gets requirements from all_reqs with versions."""
    reqs = []
    for req in all_reqs[which]:
        req_str = get_req_str(req)
        use_req = True
        markers = []
        for mark in get_env_markers(req):
            check_str, holds_now = process_mark(mark)
            if supports_env_markers:
                if check_str is not None:
                    markers.append(check_str)
            else:
                if not holds_now:
                    use_req = False
                    break
        if markers:
            req_str += ";" + " and ".join(markers)
        if use_req:
            reqs.append(req_str)
    return reqs


def get_main_reqs(main_reqs_name):
    """Get the main requirements and extras."""
    requirements = []
    extras = {}
    if using_modern_setuptools:
        for req in all_reqs[main_reqs_name]:
            req_str = get_req_str(req)
            markers = []
            for mark in get_env_markers(req):
                check_str, _ = process_mark(mark)
                if check_str is not None:
                    markers.append(check_str)
            if markers:
                extras.setdefault(":" + " and ".join(markers), []).append(req_str)
            else:
                requirements.append(req_str)
    else:
        requirements += get_reqs(main_reqs_name)
    return requirements, extras


def uniqueify(reqs):
    """Make a list of requirements unique."""
    return list(set(reqs))


def uniqueify_all(init_reqs, *other_reqs):
    """Find the union of all the given requirements."""
    union = set(init_reqs)
    for reqs in other_reqs:
        union.update(reqs)
    return list(union)


def unique_wrt(reqs, main_reqs):
    """Ensures reqs doesn't contain anything in main_reqs."""
    return list(set(reqs) - set(main_reqs))


def everything_in(req_dict):
    """Gets all requirements in a requirements dict."""
    return uniqueify(req for req_list in req_dict.values() for req in req_list)


# -----------------------------------------------------------------------------------------------------------------------
# SETUP:
# -----------------------------------------------------------------------------------------------------------------------

requirements, reqs_extras = get_main_reqs("main")

extras = {
    "kernel": get_reqs("kernel"),
    "watch": get_reqs("watch"),
    "mypy": get_reqs("mypy"),
    "pyright": get_reqs("pyright"),
    "lsp": get_reqs("lsp"),
    "xonsh": get_reqs("xonsh"),
    "numpy": get_reqs("numpy"),
}

extras["jupyter"] = uniqueify_all(
    extras["kernel"],
    get_reqs("jupyter"),
)

extras["jupyterlab"] = uniqueify_all(
    extras["jupyter"],
    get_reqs("jupyterlab"),
)
extras["jupytext"] = uniqueify_all(
    extras["jupyter"],
    get_reqs("jupytext"),
)

extras["all"] = everything_in(extras)

extras.update({
    "ipython": extras["jupyter"],
    "docs": unique_wrt(get_reqs("docs"), requirements),
    "tests": uniqueify_all(
        get_reqs("tests"),
        extras["watch"],
        extras["numpy"] + get_reqs("numpy_tests") if NUMPY else [],
        extras["jupyter"] if IPY else [],
        extras["mypy"] if MYPY else [],
        extras["pyright"] if PYRIGHT else [],
        extras["lsp"] if LSP else [],
        extras["xonsh"] if XONSH else [],
    ),
})

extras["dev"] = uniqueify_all(
    everything_in(extras),
    get_reqs("purepython"),
    get_reqs("dev"),
)

if not PY34:
    extras["dev"] = unique_wrt(extras["dev"], extras["mypy"])

# has to come after dev so they don't get included in it
extras.update(reqs_extras)

if PURE_PYTHON:
    # override necessary for readthedocs
    requirements += get_reqs("purepython")
elif supports_env_markers:
    # modern method
    extras[":platform_python_implementation=='CPython' and " + not_wasm_check_str] = get_reqs("cpython")
    extras[":platform_python_implementation!='CPython' or " + wasm_check_str] = get_reqs("purepython")
else:
    # old method
    if CPYTHON and not WASM:
        requirements += get_reqs("cpython")
    else:
        requirements += get_reqs("purepython")

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


_pypi_info_cache = {}


def all_versions(req):
    """Get all versions of req from PyPI."""
    return tuple(pypi_releases(req).keys())


def requires_python(req, ver_str):
    """Get the Python versions that the given version of req supports, according to PyPI (or None if it doesn't say)."""
    for release_file in pypi_releases(req).get(ver_str, ()):
        if release_file.get("requires_python"):
            return release_file["requires_python"]
    return None


def pypi_releases(req):
    """Get the releases of req from PyPI (cached)."""
    base_req = get_base_req(req, include_extras=False)
    if base_req not in _pypi_info_cache:
        _pypi_info_cache[base_req] = fetch_pypi_releases(base_req)
    return _pypi_info_cache[base_req]


def fetch_pypi_releases(base_req):
    """Fetch the releases of the given requirement from PyPI."""
    import requests  # expensive
    url = "https://pypi.python.org/pypi/" + base_req + "/json"
    for i, sleep_time in enumerate(requests_sleep_times):
        time.sleep(sleep_time)
        try:
            result = requests.get(url)
        except Exception:
            if i == len(requests_sleep_times) - 1:
                print("Error accessing:", url)
                raise
            elif i > 0:
                print("Error accessing:", url, "(retrying)")
        else:
            break
    try:
        return result.json()["releases"]
    except Exception:
        if embed_on_internal_exc:
            traceback.print_exc()
            embed()
        raise


def newer(new_ver, old_ver, strict=False):
    """Determines if the first version tuple is newer than the second.
    True if newer; False if older."""
    if old_ver == new_ver or old_ver + (0,) == new_ver:
        return False
    for n, o in zip(new_ver, old_ver):
        if not isinstance(n, int):
            o = str(o)
        if o < n:
            return True
        elif o > n:
            return False
    return not strict


def pretty_req(req):
    """Get a string representation of the given requirement."""
    if isinstance(req, tuple):
        base_req, env_marker = req
    else:
        base_req, env_marker = req, None
    return base_req + (" (" + env_marker + ")" if env_marker else "")


def is_stable_version(ver_str):
    """Determine whether the given version string is for a stable release (not e.g. a pre-release)."""
    return re.match(r"^[0-9]+(\.[0-9]+)*$", ver_str) is not None


def print_new_versions(strict=False):
    """Prints new requirement versions."""
    new_updates = []
    same_updates = []
    pinned_updates = []
    for req in sorted(everything_in(all_reqs), key=pretty_req):
        min_ver = min_versions[req]
        new_versions = []
        same_versions = []
        # (only stable releases count, since those are the only ones worth requiring)
        for ver_str in sorted(filter(is_stable_version, all_versions(req)), key=ver_str_to_tuple):
            if newer(ver_str_to_tuple(ver_str), min_ver, strict=True):
                new_versions.append(ver_str)
            elif not strict and newer(ver_str_to_tuple(ver_str), min_ver):
                same_versions.append(ver_str)
        if new_versions:
            # suggest the newest version, at the same precision as the current minimum, and show what Python the oldest
            #  release that minimum allows needs, since that's what decides whether it still supports the same Pythons
            new_min = ver_str_to_tuple(new_versions[-1])[:len(min_ver)]
            oldest_allowed = next(ver for ver in new_versions if ver_str_to_tuple(ver)[:len(min_ver)] == new_min)
            oldest_requires_python = requires_python(req, oldest_allowed)
            update_str = (
                pretty_req(req)
                + ": " + ver_tuple_to_str(min_ver)
                + " -> " + ver_tuple_to_str(new_min)
                + " (" + (oldest_allowed + " requires Python " + oldest_requires_python + "; " if oldest_requires_python else "")
                + "latest: " + new_versions[-1] + ")"
            )
        else:
            update_str = pretty_req(req) + ": " + ver_tuple_to_str(min_ver) + " (already allows up to " + same_versions[-1] + ")" if same_versions else ""
        if req in pinned_min_versions:
            if new_versions:
                pinned_updates.append(update_str)
        elif new_versions:
            new_updates.append(update_str)
        elif same_versions:
            same_updates.append(update_str)
    print_update_section(
        "Updates to make (in unpinned_min_versions in coconut/constants.py; only make one if the version it requires supports every Python that the requirement's environment marker allows):",
        new_updates,
    )
    print_update_section(
        "Pinned (in pinned_min_versions in coconut/constants.py; see the comments there before updating these):",
        pinned_updates,
    )
    print_update_section(
        "Up to date (newer releases only differ past the precision of the current minimum, so they're already allowed):",
        same_updates,
    )


def print_update_section(header, updates):
    """Print a labeled section of requirement updates."""
    print(header)
    print("\n".join("    " + update for update in updates) if updates else "    (none)")
    print()


# (the Python versions that CI tests, which every requirement that users can install has to support)
installable_py_vers = ((2, 7),) + tuple(ver for ver in supported_py3_vers if ver >= (3, 7))

# (extras that only Coconut's developers install, on a recent Python)
developer_only_extras = ("docs", "tests", "dev")


def user_req_strs():
    """Get (requirement string, where it's from) for every requirement that users can install."""
    for req_str in requirements:
        yield req_str, "base"
    for extra, req_strs in extras.items():
        if extra.startswith(":"):
            for req_str in req_strs:
                yield req_str + ";" + extra[1:], "base"
        elif extra not in developer_only_extras:
            for req_str in req_strs:
                yield req_str, extra


def uninstallable_py_vers(req_str):
    """Get the Python versions that the given requirement's environment marker applies to, but that no
    stable release of it allowed by its version specifier supports, according to PyPI."""
    from packaging.requirements import Requirement  # expensive
    from packaging.specifiers import SpecifierSet
    from packaging.version import Version, InvalidVersion

    req = Requirement(req_str)
    release_requires_pythons = []
    for ver_str, release_files in pypi_releases(req.name).items():
        try:
            ver = Version(ver_str)
        except InvalidVersion:
            continue
        release_files = [f for f in release_files if not f.get("yanked")]
        if release_files and not ver.is_prerelease and req.specifier.contains(ver):
            release_requires_pythons.append(set(f.get("requires_python") or "" for f in release_files))

    def supports(requires_pythons, py_ver_str):
        for requires_python in requires_pythons:
            try:
                if not requires_python or SpecifierSet(requires_python).contains(py_ver_str):
                    return True
            except Exception:
                return True
        return False

    bad_py_vers = []
    for py_ver in installable_py_vers:
        py_ver_str = ver_tuple_to_str(py_ver)
        env = {
            "python_version": py_ver_str,
            "python_full_version": py_ver_str + ".0",
            "platform_python_implementation": "CPython",
            "implementation_name": "cpython",
            "os_name": "posix",
            "sys_platform": "linux",
            "platform_system": "Linux",
            "extra": "",
        }
        if req.marker is not None and not req.marker.evaluate(env):
            continue
        if not any(supports(requires_pythons, py_ver_str) for requires_pythons in release_requires_pythons):
            bad_py_vers.append(py_ver_str)
    return bad_py_vers


def print_uninstallable_reqs():
    """Print the requirements that users can't install on some Python their environment marker allows, on which
    pip would silently install an old version of Coconut (whose requirements it can install) instead."""
    where_from = {}
    for req_str, extra in user_req_strs():
        where_from.setdefault(req_str, []).append(extra)
    problems = []
    for req_str in sorted(where_from):
        bad_py_vers = uninstallable_py_vers(req_str)
        if bad_py_vers:
            problems.append(
                req_str + " (in " + ", ".join(sorted(set(where_from[req_str]))) + "): no release supports Python " + ", ".join(bad_py_vers),
            )
    print_update_section(
        "Not installable on every Python their environment markers allow (pip would silently install an old version of Coconut there instead; give these version-specific minimums in coconut/constants.py):",
        problems,
    )


if __name__ == "__main__":
    print_uninstallable_reqs()
    print_new_versions()
