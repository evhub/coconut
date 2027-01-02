# Coconut Contributing Guidelines

_By contributing to Coconut, you agree to your contribution being released under [Coconut's Apache 2.0 license](https://github.com/evhub/coconut/blob/develop/LICENSE.txt)._

**Anyone is welcome to submit an issue or pull request!** This document explains the contribution process, how Coconut works internally, how to test changes, and how releases are made.

Contributions are made against the [`develop` branch](https://github.com/evhub/coconut/tree/develop), so make sure you're reading [the `develop` version of these guidelines](https://coconut.readthedocs.io/en/develop/CONTRIBUTING.html).

## Getting Started

### Asking Questions

The best place to ask a question, including about contributing, understanding the source code, or figuring out how to implement something, is to [open a GitHub issue](https://github.com/evhub/coconut/issues/new). Questions are always welcome there. (Coconut's old Gitter chat room is no longer used.)

### Good First Issues

Want to help out but don't know what to work on? Look through the [issues labeled "good first issue"](https://github.com/evhub/coconut/labels/good%20first%20issue). They need less knowledge of Coconut's internals, so new contributors can take them on.

### Contribution Process

1. Fork Coconut on [GitHub](https://github.com/evhub/coconut) and make a branch off of `develop`.
2. Make your changes, including tests (see [Testing](#testing)) and, for any user-facing change, documentation in [`DOCS.md`](./DOCS.md).
3. Open a pull request against `develop`.

_Note: Don't forget to add yourself to the `Author:`/`Authors:` line in the module docstring of any file you modify!_

### Using AI Coding Assistants

If you use an AI coding assistant, these resources help it work on Coconut:

- [`.claude/CLAUDE.md`](https://github.com/evhub/coconut/blob/develop/.claude/CLAUDE.md) has project instructions that Claude Code loads automatically: Coconut's design principles, ideas that were decided against, and the testing pitfalls that most often break CI. Point other assistants at it. Its design principles and "Decided Against" list are worth reading before proposing a new feature yourself.
- `coconut --ai-docs` prints Coconut's condensed guide to writing idiomatic Coconut ([`coconut/command/resources/llms.txt`](https://github.com/evhub/coconut/blob/develop/coconut/command/resources/llms.txt), also served at [coconut.readthedocs.io/en/latest/llms.txt](https://coconut.readthedocs.io/en/latest/llms.txt)). It's useful when writing `.coco` tests. `test_ai_docs` runs its code examples, so keep them working when you change syntax.
- This repository is also a Claude Code plugin marketplace (`.claude-plugin/`, `editors/claude-code/`) that gives Claude the Coconut language server and MCP tools; see [AI Coding Assistant Support](./DOCS.md#ai-coding-assistant-support).
- On GitHub, `.github/workflows/claude.yml` runs Claude Code when `@claude` is mentioned in an issue or PR comment, and `.github/workflows/claude-code-review.yml` posts an automated Claude code review on pull requests.

## Development Setup

Use a Python 3 virtual environment (`.venv` is gitignored), then run `make dev`:

```bash
git clone https://github.com/<your-username>/coconut.git
cd coconut
git checkout develop
python -m venv .venv && . .venv/bin/activate
make dev
```

`make dev` does the following:

1. `make clean`: deletes build and docs output, `coconut/tests/dest`, and all `__coconut_cache__` directories.
2. `make setup`: runs `ensurepip` and upgrades `setuptools`, `wheel`, `pip`, and `cython`.
3. `pip install --upgrade -e .[dev]`: an editable install of `coconut-develop` with every optional dependency (Jupyter, MyPy, Pyright, the language server, xonsh, numpy/pandas/xarray, watchdog, Sphinx, pytest, ...), plus pure-Python `pyparsing` and the dev tools `pre-commit`, `requests`, `vprof`, and `py-spy`. If a release `coconut` is installed in the same environment, `pip uninstall coconut` first.
4. `pre-commit install -f --install-hooks`: runs autopep8, flake8, and the [pre-commit](https://pre-commit.com/) hooks in `.pre-commit-config.yaml` on every `git commit`.
5. `coconut --site-install`: adds `zcoconut.pth` and `zcoconut.start` (which replaces it on Python 3.15 and above) to `site-packages` so that `coconut.api` is imported at startup, which makes `.coco` files importable. Undo it with `coconut --site-uninstall`.

Other setup targets:

- `make install`: `pip install -e .[tests]`, which installs only the dependencies the test suite needs on the current Python. This is what CI runs. `install-py2`, `install-py3`, `install-pypy`, and `install-pypy3` do the same with `python2`, `python3`, `pypy`, and `pypy3`. `make install-purepy` installs with `--no-deps` plus `pyparsing<3`.
- `make dev-py2` and `make dev-py3` are `make dev` for `python2` and `python3`.
- `make format`: runs `make dev`, then `pre-commit autoupdate` and every hook on every file.
- `make docs`: builds the documentation into `docs/` with Sphinx and MyST (needs the `docs` extra, which `.[dev]` includes).
- `make check-reqs`: checks PyPI for newer versions of Coconut's dependencies.
- `make clean` removes test and build output. `make wipe` also removes `*.egg-info`, `__pycache__`, and `.pyc` files, runs `--site-uninstall`, and `pip uninstall`s `coconut` and `coconut-develop` (it asks for confirmation).
- Profiling: `make profile`, `make pyspy` (plus `pyspy-purepy`, `pyspy-native`, `pyspy-runtime`), `make vprof-time`, and `make vprof-memory`.

Once you're set up, `python -m coconut -c "<code>"` compiles and runs a snippet, and `coconut` gives you the interpreter.

## Architecture

### Compilation Pipeline

Compilation happens in `Compiler.parse` in `coconut/compiler/compiler.py`:

1. **Pre-processing** (`Compiler.preprocs`): `str_proc` replaces every string and comment with a marker that refers to its stored contents, so the grammar never sees what's inside them. `passthrough_proc` does the same for `\(...)` code passthroughs, `operator_proc` handles custom `operator` declarations, and `ind_proc` turns indentation into explicit open/close indentation marker characters.
2. **Parsing**: a single pass of the PyParsing grammar in `coconut/compiler/grammar.py`. Handlers that transform Coconut into Python are attached to grammar elements with `attach` from `coconut/compiler/util.py`. Handlers that depend on compiler options such as `--target` are bound in `Compiler.bind`. A handler doesn't run as soon as its element matches: it creates a node in a **computation graph**, and the graph is only evaluated once the parse is certain (`final`/`evaluate_tokens`). That way backtracking doesn't repeat handler work, and parse results can be cached. Parsing uses [cPyparsing](https://github.com/evhub/cpyparsing) when it's available, or pure-Python `pyparsing` otherwise (`coconut/_pyparsing.py`). On CPython 3.8+ with cPyparsing, parse results are also saved to `__coconut_cache__/*.pkl` next to the source file, so recompiling a slightly changed file is faster.
3. **Post-processing** (`Compiler.postprocs`): inserts deferred code, puts back passthroughs, indentation, strings, and comments, adds the line-number comments that point back to the Coconut source, prepends the header (`coconut/compiler/header.py`, which fills in `templates/header.py_template`), and polishes the result. `run_final_checks` then reports any remaining errors and warnings.

### File Layout

Top level:

- `DOCS.md`: documentation for every Coconut feature. Document new features here. `test_docs_examples` checks its examples.
- `HELP.md`: the tutorial. `test_tutorial` checks its examples.
- `FAQ.md`: frequently asked questions. If you had a question you wish had been answered earlier when learning Coconut, add it here.
- `README.rst`: the PyPI description. `conf.py` also turns it into the documentation's `index.rst`.
- `Makefile`: targets for setup, testing, docs, releases, and profiling.
- `setup.py`, `setup.cfg`, `pyproject.toml`, `MANIFEST.in`: packaging. Requirements are defined in `coconut/constants.py`.
- `conf.py`, `.readthedocs.yaml`: the Sphinx/MyST configuration for [readthedocs](https://coconut.readthedocs.io). The docs also serve `coconut/command/resources/llms.txt` and an interactive version of the tutorial.
- `interactive_tutorial.py`: generates the interactive tutorial, which runs every example in the browser with Pyodide.
- `website/`: the source of [coconut-lang.org](https://coconut-lang.org), including its in-browser playground (see `website/README.md`). Its feature examples in `website/examples/` are compiled with `--strict` and run every time the site is built, so keep them working and idiomatic.
- `.pre-commit-config.yaml` holds Coconut's own pre-commit hooks. `.pre-commit-hooks.yaml` defines the `coconut-format` and `coconut-format-check` hooks that other projects use to run Coconut's formatter.
- `.gitattributes`: tells git and GitHub to treat `.coco` and `.py_template` files as Python (`diff=python`, `linguist-language=python`). If you add a new file extension containing Python-like code, add the same rules for it here.
- `__coconut__/`, `_coconut/`: type stubs for the compiled header. `__coconut__/__init__.pyi` must match every built-in the header defines, and `_coconut/__init__.pyi` declares the `_coconut` namespace that compiled code uses. The `.pyi` files in `coconut/` are stubs for the `coconut` package itself. Among them, `coconut/__coconut__.pyi` must re-export (as `name as name`) every name that the compiled header imports from it. `header_test.py` checks this, and that those names are declared in `__coconut__/__init__.pyi`. `--mypy` and `--pyright` link these directories, along with the `coconut` package, into `$COCONUT_HOME/.coconut_stubs`.
- `xontrib/coconut.py`: the xonsh xontrib.
- `editors/claude-code/`, `.claude-plugin/marketplace.json`: the Claude Code plugin.
- `.claude/CLAUDE.md`: instructions for AI coding assistants.
- `.github/workflows/`: CI (see [What CI Covers](#what-ci-covers)).

`coconut/`:

- `root.py`: version constants (`VERSION`, `VERSION_NAME`, `DEVELOP`, `ALPHA`) and the header code that makes Python 2 and 3 built-ins behave alike. Every module starts with `from coconut.root import *`.
- `constants.py`: every global constant, including platform flags (`PY39`, `PYPY`, `WINDOWS`, `MYPY`, ...), dependencies and version bounds, supported targets, built-in lists, and environment variables.
- `requirements.py`: turns the requirements in `constants.py` into `setup.py` requirements and extras, and implements `make check-reqs`.
- `api.py`: the external API (`cmd`, `parse`, `setup`, `auto_compilation`, the import hook, ...). `convenience.py` is a deprecated alias for it.
- `compiler_settings.py`: the targets and the settings the compiler is set up with. It's quick to import, so that, e.g., whether a file is already compiled can be checked without importing the compiler.
- `builtins.py`: Coconut's built-ins for use from Python (an alias of `coconut.__coconut__`).
- `build_meta.py`: the PEP 517 build backend (`coconut.build_meta`), which compiles a project's Coconut code and then builds it with setuptools.
- `formatter.py`: the formatter (`coconut --format`, `python -m coconut.formatter`, and the pre-commit hooks above). `doctest.py`: doctests written in Coconut.
- `notebooks.py`: finds the Coconut code in Jupyter notebooks, for the formatter and the language server.
- `typecheck_messages.py`: rewrites type checkers' messages about compiled code in terms of the Coconut code (e.g. `(. + int)` rather than Coconut's internal names). It uses only the standard library so that sublime-coconut can keep a copy, which sublime-coconut's `test_typecheck_messages_match_coconut` checks; port changes to it there.
- `main.py`: the entry points for `coconut` and `coconut-run`.
- `__init__.py` and `integrations.py`: `embed`, the `%coconut` IPython extension, and the xonsh integration.
- `__coconut__.py`: does what a compiled `__coconut__.py` header module would do (used by the interpreter).
- `_pyparsing.py`: chooses between cPyparsing and pyparsing and sets up packrat/incremental parsing and the computation graph (which is always on with the supported versions of cPyparsing and pyparsing; `COCONUT_USE_COMPUTATION_GRAPH=FALSE` turns it off for debugging, but isn't supported, and some features don't work without it, since handlers then also run for parse attempts that fail).
- `exceptions.py`, `terminal.py` (`logger`, used for all console output), `util.py`, and `highlighter.py` (Pygments lexers).
- `project_config.py`: the `[tool.coconut]` table in `pyproject.toml`.
- `papermill_engine.py`: the entry point that lets [Papermill](https://papermill.readthedocs.io/en/latest/) pass parameters to Coconut notebooks.
- `pytest_plugin.py`: the opt-in `pytest -p coconut.pytest_plugin` plugin.
- `tracebacks.py`: shows the Coconut source line under each frame of compiled code in tracebacks and warnings (turned on when `coconut.api` is imported). `match_explainer.py`: finds what `tracebacks.py` (and the `pytest` plugin and IPython) shows about why a pattern didn't match for a `MatchError`, by going through the checks in the compiled code with the variables that they left in the error's frame, so it has to know every kind of check that `compiler/matching.py` makes (it doesn't say anything if there's one that it doesn't know). `coverage_plugin.py`: the opt-in `coverage.py` plugin that reports coverage in terms of Coconut source lines, using the same line mapping. `debugger.py`: the debugger (`python -m coconut.debugger`), which gives the compiled code's syntax tree the line numbers of the Coconut source before Python compiles it, so that `pdb`, `debugpy`, and anything else that goes by code objects' filenames and line numbers uses the Coconut source. The Jupyter kernel compiles cells the same way while JupyterLab's debugger is on.
- `command/`: the command-line tool. `command.py` holds `Command`, whose `start` method is the CLI entry point. `cli.py` defines the arguments. `util.py` has `Prompt`, `Runner`, stub installation, and subprocess helpers. `mypy.py` and `watch.py` implement `--mypy` and `--watch`, `pyright_cache.py` works out which files `--pyright` has to check again, `resources/zcoconut.pth` is used by `--site-install`, and `resources/llms.txt` is the AI guide that `coconut --ai-docs` prints (`{newest_python}` in it stands for the newest version of Python whose syntax Coconut supports, which `coconut.util.get_ai_docs` fills in from `supported_py3_vers` in `constants.py`).
- `compiler/`: `compiler.py` (`Compiler`, which inherits the grammar from `Grammar` in `grammar.py`), `matching.py` (`Matcher`, which compiles all pattern matching), `match_iterators.py` (works out which patterns of a match look at the same iterator, so that all of them see all of its items), `parse_errors.py` (works out why parsing failed for the messages of `CoconutParseError`s, since the one-pass parser only knows how far it got, and which bracket or line is likely wrong when they don't match up), `error_recovery.py` (looks for a change to a single token that makes a statement with a syntax error parse, to say what's wrong when `parse_errors.py` can't, and replaces the statements that have syntax errors in them with something valid, so that the compiler can parse the code again to find the rest of its errors; whenever an error might only be there because of an earlier one, it should be left out), `exhaustiveness.py` (exhaustiveness checks of pattern matching that only type checkers see), `expression_lines.py` (splits the compiled code of statements that span several lines of source inside of their brackets, when adding line numbers, so that each part has the right one; it works out which line each part came from by aligning the compiled code with the source, so a wrong guess can only give a wrong line number), `scoping.py` (works out what each name in the compiled code of a `where` statement or `case def` refers to, to rename the variables of the `where` statement's block or of the `case def`'s cases), `loop_functions.py` (finds the functions that a loop keeps that all use the last value of one of its variables, for the warning about them, from the compiled code of the loop's body; whatever it can't tell, it has to leave out), `nested_calls.py` (splits nested calls of built-ins, like what pipelines compile to, into several statements or generator expressions that only type checkers see, where they'd take exponentially long to check otherwise), `header.py` and `templates/header.py_template` (the header), and `util.py` (PyParsing utilities and the computation graph).
  - One program can load several copies of the header, compiled by different versions of Coconut (see "Using Separately Compiled Code Together" in `DOCS.md`). So `MatchError` and `CoconutWarning`, which every copy shares (via `_coconut_shared_class`), must keep working with code compiled by older versions; if you change one of them, increase its `_coconut_shared_version`. If you change what an `Expected`, `multiset`, `frozendict`, or `sentinel` has or does, increase the version in its `_coconut_shared_as`, so that other copies stop treating it as theirs, unless the old and new ones still work together in every way (including being equal and having the same hash), and if you change how `_coconut_function_match_error_ns` (also shared through `sys`) is used, rename it.
  - `Expected` is a data type that's written by hand in the header, so whenever you change what the compiler makes for every data type (`make_datadef` in `compiler.py`), change `Expected` in `header.py_template` in the same way. Likewise, whenever you change what an `Expected` does, change its definition in `DOCS.md`, its docstring, and its type stub. `header_test.py`'s `test_expected` compiles the definition from `DOCS.md` and fails if anything that it has or does is different from the built-in's, other than a few things that are different on purpose, which are listed in the test.
- `icoconut/`: the Jupyter kernel (`root.py`, `embed.py`, `__main__.py`, and the kernel specs).
- `lsp/`: the language server (`coconut --lsp`), its command line (`python -m coconut.lsp`), and the MCP server (`coconut --mcp`). Go to definition and the features like it read the source of Coconut files with `scopes.py` (what each name in a file refers to, which has to be updated for new syntax that binds names) and `resolve.py` (following names to other files). So do the features that have to work on every edit or in code that doesn't compile: adding missing cases (`cases.py`) and imports (`imports.py`), semantic tokens (`semantic.py`), inlay hints (`hints.py`), folding (`folding.py`), and refactorings (`refactor.py`, which has to be updated for new kinds of expressions, and never changes what code does: it works out in what order everything in an expression is evaluated, and doesn't offer anything that it can't show is safe; the formatter uses it too, so it and `scopes.py` can't import anything that needs more than the standard library). The cells of a notebook are put together into one document, whose results are mapped back to the cells (`notebook.py`). Everything else about a file's code comes from its compiled code, which jedi analyzes next to the compiled code of what it imports (`overlay.py`, which keeps that in the user's cache directory), after having read what's imported in another process (`read_ahead.py`). Pyright and MyPy check the same files (`typecheck.py`), and Pyright keeps running between checks (`pyright_server.py`). The hover documentation in `data/docs.json` is generated from `DOCS.md` by `python -m coconut.lsp.generate_docs`, and `lsp_test.py` fails if it's out of date. [sublime-coconut](https://github.com/evhub/sublime-coconut) bundles its own copy of this server for versions of Coconut without `coconut --lsp`, so port fixes made here to it (see its `AGENTS.md`).
- `tests/`: the test suite (see [Testing](#testing)).

## Testing

### Writing Tests

Most of Coconut's tests are written in Coconut, as `assert` statements in `.coco` files under `coconut/tests/src/`. `make test` compiles them with `--strict` (except `non_strict/`), so test code has to pass strict mode.

The suite is also type checked, with Pyright by `make test` and with MyPy by `make test-mypy` (CI does both). A type error in the test sources fails the run, except in `tutorial.coco`. Where a test does something odd on purpose that a type checker rejects, put a `# type: ignore` (for both) or `# pyright: ignore[<rule>]` comment on that line. Keep test functions to a few hundred lines, since Pyright doesn't check functions that are too complex for it to analyze.

- `cocotest/agnostic/` is compiled with whichever target the run uses:
  - `primary_1.coco`, `primary_2.coco`: most simple tests of syntax and built-ins.
  - `util.coco` and `suite.coco`: larger definitions go in `util.coco`, and the tests that use them go in `suite.coco`.
  - `specific.coco`: tests that depend on the Python version running them rather than on `--target`.
  - `tutorial.coco`: examples from the website and the tutorial.
  - `main.coco`: the entry point. `run_main` decides which sub-suites run on which Python version.
  - Feature-specific files:
    - `shadowed_builtins_test.coco` shadows every builtin and Coconut built-in with an object that fails when used, so it catches compiled code that looks one up by name rather than through `_coconut`.
    - `shadowed_tail_calls_test.coco` defines its own functions with the names of built-ins, to test that tail call optimization and tail recursion elimination don't take them for the built-ins.
    - `same_as_python_test.coco` tests that Python code that looks at how it's run (such as its stack frames, its functions' attributes, or its classes' namespaces) sees what it would in Python.
    - `thread_safety_test.coco` has many threads use the same built-in objects at once. It really runs them in parallel on free-threaded Python, and it doesn't run on WebAssembly.
    - `newer_syntax_test.coco` tests that syntax that only newer Pythons have is backported to every target.
    - `match_iterators_test.coco` tests that every pattern of a match sees all of the items of an iterator that can only be iterated over once, without taking or keeping any more of them than it needs.
    - `combinations_test.coco` tests syntax that works on its own inside of other syntax, such as a statement lambda in a `with` statement, or `::=` in a class or a loop.
    - `matches_test.coco`, `not_pattern_test.coco`, `except_guard_test.coco`, `frozendict_test.coco`, `sentinel_test.coco`, `lazy_type_alias_test.coco`, `type_expr_test.coco`, and `isinstance_test.coco`.
- `cocotest/target_<N>/` (`target_2`, `target_3`, `target_35`, `target_36`, `target_38`, `target_311`, `target_314`) is compiled with `--target <N>` and only run on Python versions that support it. Use these folders for syntax that needs a specific target.
- `cocotest/target_sys/` is compiled with `--target sys`. `builtins_typing_test.coco` checks that the built-in type stubs are precise, so update it along with `__coconut__/__init__.pyi` when you add or change a built-in. `target_sys_test.coco` and `lazy_annotations_test.coco` hold other tests that need `--target sys`.
- `cocotest/non_strict/` is compiled without `--strict`, for code that strict mode disallows.
- `extras.coco` uses Coconut's API directly. It holds tests of compile errors and warnings (e.g. `assert_raises(=> parse("..."), CoconutSyntaxError)`), `parse`/`setup`/`cmd`, incremental parsing, the Jupyter kernel, and numpy/pandas/xarray support.
- `runner.coco` runs the compiled `cocotest` package. `runnable.coco` and `importable.coco` are used for the `coconut-run`, import hook, and `--and` tests. `test_no_site_packages` runs `no_site_packages.coco` with `python -S`, to check that compiled code needs none of Coconut's dependencies (other than documented backports).
- `coconut/tests/run_without_packages.py` runs a program as if none of the packages in `external_packages` in `constants.py` (everything outside the standard library that compiled code can need, such as the backports) were installed. `test_normal` also runs `runner.py` that way: everything has to keep working, other than what needs one of them, which has to say so (see `assert_needs_package` in `util.coco`). To have compiled code use another package, add it to that table and to `all_reqs`, and import it only once it's needed, with an error made by `_coconut.missing_package` if it isn't there.
- `coconut/tests/main_test.py` holds the Python-level pytest tests. `TestShell` covers command-line behavior and integrations such as MyPy/Pyright output, Jupyter, xonsh, the pytest plugin, the tutorial, and the examples in `DOCS.md` (which `docs_examples.py` checks). `TestCompilation` compiles and runs the whole suite with different flags. `TestExternal` compiles other projects written in Coconut, and compiles the newest Python's own tests of its syntax as Coconut (`test_cpython`). CLI-level tests go here.
- `coconut/tests/lsp_test.py` tests the language server, its CLI, and the MCP server. `coconut/tests/constants_test.py` checks `constants.py`. `coconut/tests/header_test.py` checks the header generated for every target, e.g. that it never looks up public names that user code could shadow, that no list comprehension in the header or in Coconut's own source changes a variable that gets used after it (which it does on Python 2), and that `Expected` is the same as its definition in `DOCS.md` compiled as a data type. `coconut/tests/debugger_test.py` runs the debugger with scripted `pdb` commands, and with a client for `debugpy` (`test_kernel_debugger` in `main_test.py` does the same with the Jupyter kernel's debugger).

All the folders under `cocotest/` are compiled into a single `coconut/tests/dest/cocotest` package. To add a new `target_<N>` folder, add a `comp_<N>` function to `main_test.py`, call it from both `run()` and `comp_all()`, and import the new tests in `run_main` in `main.coco`.

When you change `DOCS.md`, run `python -m coconut.lsp.generate_docs`. When you change syntax, keep the examples in `HELP.md` and `coconut/command/resources/llms.txt` working, since tests run both. `test_docs_examples` compiles every example in `DOCS.md` with `--strict` and runs it on its own, checking that it prints what the comments after its `print`s say, raises the errors that its comments say it does, and does the same as the code under **Python:** after it. (It also compiles the ones in `HELP.md` with `--strict`.) New examples are checked without having to do anything, as long as their code block is marked as `coconut`, `coconut_pycon`, or `coconut_python`. To check them by hand, run `python coconut/tests/docs_examples.py`, which takes about 5 seconds, and whose docstring says how to check an example that uses names it doesn't define, such as `input_list`, without changing the example. `DOCS.md` is the specification, so if it disagrees with what Coconut does, ask the maintainer which one is right rather than changing the example. `test_ai_docs` runs the guide's examples on every supported version of Python, so start a code block that can't run on all of them with a `# requires Python X.Y+` line (at most one block may be skipped that way). It also fails if the guide doesn't mention every Coconut built-in. `make test` checks none of `docs.json`, the guide, and the examples in `DOCS.md` (`lsp_test.py`, `test_ai_docs`, and `test_docs_examples` do), so run those three after changing docs or adding a built-in.

Keep in mind that the compiler, the header, and the agnostic tests all run on Python 2.7, PyPy, and every Python 3 from 3.7 in CI. Code that only works on recent Pythons, such as Python-3-only standard library features (`ast.Starred`, `str.isidentifier`, `os.makedirs(exist_ok=...)`) or tests that assume Python 3's reprs, dict order, or pickling details, breaks CI even when `make test` passes.

Don't skip, weaken, or remove a test to make a run pass. If a test fails only on some Python versions, find out why: a skipped `test_pickle_main` once hid a real Python 2 pickling bug. If the test itself is wrong, fix it and explain why in the commit message.

### Makefile Test Targets

Most targets first run `make clean`, then compile the test sources with `python ./coconut/tests <flags>` (which only compiles; see `coconut/tests/__main__.py`), and then run `coconut/tests/dest/runner.py` and `coconut/tests/dest/extras.py`. **These targets never run `main_test.py`, `lsp_test.py`, `debugger_test.py`, or `constants_test.py`. Only `make test-all` (pytest) does.** (`make test` does also start by running `header_test.py`, which takes about a second and checks the header generated for every target.) Times are rough: `make test` takes about 5 minutes on a 4-core Linux machine, and a CI job running `make test-all` takes from about 45 minutes (CPython 3.10) to over 2 hours (PyPy).

| Target | What it does |
| --- | --- |
| `make test` | The default while developing. Same as `make test-pyright`: `header_test.py`, then `--target sys`, `--strict --keep-lines --force --no-cache`, and `--pyright`. Use it to test any compiler change. |
| `make test-tests` | `make test` without `make clean` or `--force`, so only test files that changed are recompiled. Use it only when you've changed nothing but the tests: unchanged test files aren't recompiled with your modified compiler. |
| `make test-all` | `make clean`, then `pytest --strict-markers -s ./coconut/tests`. Runs all five test files, and is what CI runs. |
| `make test-univ` | Universal target, no MyPy. `make test-univ-tests` skips `--force`, like `test-tests`. |
| `make test-mypy-univ` | Universal target with `--mypy`. |
| `make test-mypy` | `make test`, but type checking with `--mypy` (plus `--follow-imports silent --ignore-missing-imports --allow-redefinition`) instead of `--pyright`. `make test-mypy-tests` skips `--force`, like `test-tests`. |
| `make test-mypy-all` | `make test-mypy` plus `--check-untyped-defs`. |
| `make test-py2`, `test-py3`, `test-pypy`, `test-pypy3` | `make test-univ` with `python2`, `python3 ... --target 3`, `pypy`, or `pypy3`. |
| `make test-easter-eggs` | `make test-univ` with `runner.py --test-easter-eggs`. |
| `make test-minify`, `make test-no-wrap` | `make test-univ` with `--minify` or `--no-wrap`. |
| `make test-purepy` | `make test-univ` with `COCONUT_PURE_PYTHON=TRUE`: pure-Python `pyparsing` instead of cPyparsing. Several times slower. |
| `make test-graalpy` | Compiles the suite with `python` (universal target) and runs `runner.py` with `graalpy`, which has to implement the same Python version. CI's GraalPy job. |
| `make test-pyodide` | Builds Coconut's wheel, compiles the suite with `python` (`--target sys`), then runs `coconut/tests/pyodide_test.mjs` on Node 22+: it installs the wheel into [Pyodide](https://pyodide.org) (Python in the browser, as WebAssembly) with `micropip`, tries out the compiler there (once with cPyparsing installed first, and once with the pure-Python pyparsing that Coconut's requirements install there), and runs `runner.py`. `python` has to be the Python version of the Pyodide in `PYODIDE_VERSION` (which `npm install`s into `./node_modules`), and cPyparsing has to have a wheel for that Pyodide. CI's Pyodide job. |
| `make test-any-of` | `make test-univ` with `COCONUT_ADAPTIVE_ANY_OF=TRUE` and `COCONUT_REVERSE_ANY_OF=TRUE`, which reverses the alternatives in every `any_of` grammar element (their order shouldn't matter). |
| `make test-univ-debug` | `make test-univ` with `COCONUT_TEST_DEBUG_PYTHON=TRUE`, which compiles under `python -X dev`. |
| `make test-verbose` | `make test-univ` with `--verbose`. Variants: `-cache` (reuses the parsing cache), `-no-cache`, `-sync` (`--jobs 0`), and `test-mypy-verbose`. |
| `make test-watch` | Runs only the tests in `TestShell` whose names start with `test_watch` (which `make test-all` also runs). `test_watch` starts `coconut --watch` on a small temporary tree, edits a file in place, saves one by renaming a temporary file over it, adds a new one, waits for each to be recompiled, deletes and renames some, waits for what they were compiled to to be deleted, and then stops the watcher with SIGINT, as Ctrl-C would. `test_watch_deletes_only_compiled` checks what it shouldn't delete. `test_watch_pyright` checks that with `--pyright`, saving or deleting a file also shows the new errors in the files that depend on it. To try `--watch` by hand, `make just-watch` watches `cocotest/agnostic` until you press Ctrl-C. It compiles with `--strict`, so `non_strict_test` fails until you compile the tests again. |
| `make test-mini` | Only compiles `cocotest/agnostic` with `coconut` and runs nothing. The fastest check that the compiler can handle the suite. Variants: `-verbose`, `-cache` (doesn't save to the cache), `-sync` (`--jobs 0 --fail-fast`), `-debug` (`python -X dev`, `--jobs 0`), and `-debug-purepy`. |
| `make debug-test-crash` | Runs the already-compiled `runner.py` under `python -X dev`. |

After any of these, `python coconut/tests/dest/runner.py` reruns the compiled suite without recompiling.

### Running Individual Tests

Run pytest tests from the repository root by file and node ID:

```bash
pytest --strict-markers -s "coconut/tests/main_test.py::TestCompilation::test_no_wrap"
pytest --strict-markers -s coconut/tests/main_test.py -k pyright
pytest --strict-markers -s coconut/tests/lsp_test.py
```

Each `TestCompilation` test compiles and runs the entire suite, so each one takes minutes. Set `COCONUT_KEEP_TEST_FILES=TRUE` to keep `coconut/tests/dest` and the cloned external projects afterwards so you can inspect them.

Pitfalls:

- **Run one suite at a time per checkout.** Every target and pytest test uses the same `coconut/tests/dest`, the same `__coconut_cache__` directories in `coconut/tests/src`, and the same clone directories in the repository root (`coconut-prelude/`, `cpython/`, ...), and they delete these when they start. To run suites in parallel, use separate checkouts (e.g. `git worktree add`).
- **Don't edit a checkout while a suite is running from it.** The suite starts a new compiler process for each folder it compiles, so a later step can use your half-made changes.
- **Use a separate `COCONUT_HOME` for each checkout you type-check from at the same time.** `--mypy` and `--pyright` link the current checkout's stubs into `$COCONUT_HOME/.coconut_stubs`, and `--pyright` writes `$COCONUT_HOME/.coconut_pyrightconfig.json`. `COCONUT_HOME` defaults to your home directory. The language server also links its Coconut's stubs there when its Pyright or MyPy checking is on. Edit stubs in the checkout, never through `.coconut_stubs`, whose symlinks point into whichever checkout last type-checked something.
- **`--mypy` passes every argument after it to MyPy,** so put Coconut's own flags (e.g. `--force`) before it. `--pyright` takes no arguments.
- **The current directory comes first on `sys.path`.** `python -m coconut` run from the root of another Coconut checkout uses that checkout's `coconut` package, whatever `PYTHONPATH` says.
- **Don't compile different `--target`s into one directory.** In package mode, every compile rewrites the `__coconut__.py` header in its destination directory, and compiled code depends on the internals of its header, so the last compile breaks any files compiled there earlier with another target.
- **Don't point pytest at `coconut/tests` while `coconut/tests/dest` exists.** The compiled suite contains files such as `py314_test.py` that match pytest's `*_test.py` pattern, so collection fails with syntax errors. Pass the test file paths, or run `make clean` first (`make test-all` does).
- **The gates check the interpreter, not what's installed.** For example, the MyPy tests exist on every CPython 3.10+, whether or not MyPy is installed. Install `.[tests]` (whose contents follow the same conditions) with the Python you're testing.
- **Caching.** Without `--force`, Coconut skips files whose source and compiler options haven't changed. That's why the `*-tests` targets miss compiler changes. The parsing cache in `__coconut_cache__` is used unless you pass `--no-cache`, even with `--force`, and `make clean` deletes it. That cache is only thrown away when the Coconut or pyparsing version changes or, on development builds, when the grammar's elements change, not when a handler does. So when you try out a compiler change by hand, pass `--force --no-cache` (as `make test` does). `--pyright` also has a cache, in `$COCONUT_HOME/.coconut_pyright_cache` (see `coconut/command/pyright_cache.py`), which either flag skips.
- **`make test-all` touches the network and your environment.** `TestExternal` clones projects from GitHub, and on CPython 3.10+ `test_prelude` runs coconut-prelude's `make base-install`, which `pip install`s pytest and coconut-prelude into the active environment. Only run it in a virtual environment.
- `constants_test.py::test_imports` needs a complete standard library (e.g. `tkinter` and `dbm.gnu` on CPython), so it fails on minimal Python builds.

### Running Every Test Configuration

To save time, many tests only run on some Python versions, platforms, or settings, and some configurations are only reachable through a Makefile target or a constant. `make test` on one Python version misses a lot. For example, `make test` only runs the suite with `--target sys` and Pyright, so it never runs the suite compiled for the universal target, with `--no-wrap`, or with `--standalone` (which `make test-all` does).

These are the conditions that decide which tests run, with the flag definitions in `coconut/constants.py`:

| Condition | Tests | How to enable | Run by CI? |
| --- | --- | --- | --- |
| `COCONUT_TEST_ALL` (on by default) | `test_strict_keep_lines`, `test_and`, `test_run_arg`, `test_run_dir`, `test_any_of` (CPython only), `test_jobs_zero` and `test_incremental` (not PyPy), and all of `TestExternal` | `COCONUT_TEST_ALL=TRUE` (or `FALSE` to skip them) | Yes |
| Python 3.5+ | `test_no_wrap` (`test_standalone` runs everywhere) | `make test-all`, or `make test-no-wrap` | Every job except Python 2.7 and PyPy 2.7 |
| Python 3.12+ | `TestExternal.test_bbopt` (compile only, with `COCONUT_TEST_ALL`) | Python 3.12+ | CPython 3.12 to 3.15 |
| CPython 3.10+ | `TestExternal.test_pyprover` (with `COCONUT_TEST_ALL`), which compiles [pyprover](https://github.com/evhub/pyprover) with `--strict` and runs its tests | CPython 3.10+ | CPython 3.10 to 3.15 |
| CPython 3, and whether it's the newest Python (`supported_py3_vers[-1]`) | `TestExternal.test_cpython` (with `COCONUT_TEST_ALL`), which tests that Coconut supports the newest Python's syntax. It always sparse-clones the newest Python's tests from CPython (the tag for the running version on the newest Python, otherwise that version's branch, falling back to `main`) and compiles the ones listed in `cpython_test_modules` as Coconut with `--target sys`. On the newest Python, it then runs them with `unittest`, skipping the tests listed in `cpython_tests_not_run` (by test id prefix), which test things Coconut intentionally does differently. On older versions of Python, it instead checks that the only compilation errors are `CoconutTargetError`s (for syntax that requires a newer target) and that everything else compiles to valid Python for that version (other than code that hits bugs in older versions of CPython's compiler, listed in `cpython_compiler_bugs`). A new Python version can break it by adding tests of new syntax, which is the point. | CPython 3, including the newest Python | CPython 3.7 to 3.15 (3.15 runs the tests) |
| Python 2 or 3 | Python 2 compiles `target_2` and uses `--target 2` in `test_target`. Python 3 compiles `target_3` and runs `test_pickle_main`, `test_target_3_snip`, and `test_pytest_plugin` (which also needs pytest 7+). | Both a Python 2 and a Python 3 interpreter | 2.7, PyPy 2.7, and 3.x |
| Python 3.5, 3.6, 3.8, 3.11, or 3.14+ | The matching `target_<N>` folder, plus `specific.coco` tests gated on the version. `make test` compiles every folder but only runs those the current Python supports. `target_314` is only MyPy-checked on 3.14+, and `target_2` never is. `test_zipapp` needs 3.5+, and `test_tutorial`, `test_docs_examples`, and `test_expected` need 3.7+ (the examples in `DOCS.md` that need a newer Python than the one running them are skipped). | The newest Python, plus older ones | 2.7 and 3.7 to 3.15 |
| `always_sys_versions` (the newest Python 2 and the two newest Python 3 versions: currently 2.7, 3.14, and 3.15) | `test_always_sys` (every folder compiled with `--target sys`) | One of those versions | Yes |
| Python at least the oldest version the PSF still supports (currently 3.11; set by the dates in `py_vers_with_eols`) | `test_simple_psf` | 3.11+ | 3.11+, including PyPy 3.11 |
| `MYPY` and `PYRIGHT`: CPython 3.10+ | The MyPy and Pyright snippet tests in `TestShell` (`test_*_mypy_snip`, `test_mypy_source_lines`, `test_exhaustiveness`, `test_addpattern_redefinition`, `test_pyright`), `test_mypy_sys` and `test_pyright_sys` (the whole suite type checked with each), and running coconut-prelude's tests in `test_prelude`. The `tests` extra only installs MyPy and Pyright when these hold. | CPython 3.10+ | CPython 3.10 to 3.15 |
| `LSP`: Python 3.9+ | `test_lsp`. `lsp_test.py` skips itself below 3.8. Some of its checks also need `pyflakes`, `pyright`, or `mypy` installed. | 3.9+ with `.[tests]` | `lsp_test.py`: 3.8+; `test_lsp`: 3.9+ |
| `IPY`: 3.6+, but not 3.7, not PyPy below 3.11, and not PyPy on Windows | `test_ipython_extension`, `test_kernel_run_cell_kwargs`, `test_kernel_installation`, `test_jupyter_console` (not on Windows or PyPy), and the kernel tests in `extras.coco` | CPython 3.8+ | CPython 3.8 to 3.15, PyPy 3.11 |
| `XONSH`: 3.5 or 3.8+, excluding PyPy 3.9+ | `test_xontrib` (not on Windows) and `test_xontrib_scripts` | CPython 3.8+ | CPython 3.8 to 3.15 |
| `NUMPY`: CPython 2.7 or 3.4+ | The numpy tests in `extras.coco`, plus pandas (3.6+) and xarray (3.10+) | CPython | CPython |
| `CPYTHON` or `PYPY` | cPyparsing is only installed on CPython, so PyPy uses pure-Python `pyparsing` and never uses incremental parsing or the parse cache. PyPy also compiles with `--jobs 2` and takes different branches in the `.coco` tests. | PyPy 2 and 3 | Yes |
| Free-threaded Python with the GIL disabled | `thread_safety_test.coco` runs everywhere, but only runs its threads truly in parallel here. CI also checks that importing the compiler (and so cPyparsing) doesn't turn the GIL back on. | A free-threaded build, e.g. `python3.14t` | Yes: the free-threaded jobs run `make test-univ` on 3.14t and 3.15t |
| `WINDOWS` | Turns off the tests of what Windows doesn't have: the ones that need a pseudo-terminal (`test_xontrib`, `test_jupyter_console`, and the tests of the interactive interpreter that use `spawn_interpreter`), `fork` or signals (`test_kill_children`), or Unix permissions (`test_unwritable_cache`). `test_output_encoding` and `test_windows_command_line` check some of what's different on Windows on every platform. | Windows, or [Wine](https://www.winehq.org/) with Python for Windows, which finds most of what's different (but can't make symlinks) | The `windows-latest` job |
| `coverage` installed with its C tracer (`coverage.tracer.CTracer` importable, which needs CPython) | `test_coverage_plugin` (`coverage.py` only supports plugins with its C tracer) | `.[tests]` on CPython 3.11+ | CPython 3.11 to 3.15 |
| `debugpy` importable on CPython | The `debugpy` tests in `debugger_test.py` (the rest of it runs everywhere) | `.[tests]` on CPython 3.8+, since `ipykernel` requires `debugpy` | CPython 3.8 to 3.15 |
| `markdown_it` importable | The interactive tutorial part of `test_tutorial` (otherwise silently skipped) | `pip install markdown-it-py` (included in `.[docs]` and `.[dev]`) | **No**: `.[tests]` doesn't include it |
| Running from a source checkout | `test_tutorial` needs `HELP.md`, `test_docs_examples` needs it and `DOCS.md`, and `test_expected` needs `DOCS.md`. `lsp_test.py`'s plugin and docs checks need `.claude-plugin/` and `DOCS.md`. | A git checkout | Yes |
| `COCONUT_TEST_VERBOSE` or `COCONUT_TEST_TRACE` | `test_verbose` (`--verbose`) or `test_trace` (`--trace`) | Set the variable to `TRUE` | **No** |
| `--test-easter-eggs` | `easter_egg_test` in `main.coco` | `make test-easter-eggs` | **No** |
| Makefile-only compiler settings | The full suite with `--check-untyped-defs` or `--minify`, or with pure-Python pyparsing (`test-mypy-all`'s `--check-untyped-defs` also checks the suite's own untyped test code, which isn't written to pass it, so it's expected to report errors there; it's for catching type errors in Coconut's generated code) | `make test-mypy-all`, `test-minify`, `test-purepy` | **No**, except that PyPy jobs use pure-Python pyparsing |
| `test_computation_graph_pickling` in `constants.py` | Checks that every computation graph action can be pickled, for every handler the suite exercises | Temporarily set it to `True` and run `make test`. `constants_test.py` fails until you set it back. | **No** |

The `.coco` tests also branch on `sys.version_info`, PyPy, and the platform internally, so every extra interpreter tests more code paths. External projects come from GitHub: `test_prelude` and `test_imp_issue` run everywhere `TestExternal` does (except that `test_prelude` doesn't run on PyPy 3), and `test_pyprover` and `test_bbopt` run on the versions in the table above.

#### Testing on Multiple Python Versions

The simplest approach is one virtual environment per interpreter, each with Coconut's test dependencies installed, and then `PYTHONPATH` pointed at the checkout you want to test. That way you can reuse the same environments for any checkout or worktree. With [uv](https://docs.astral.sh/uv/):

```bash
cd /path/to/coconut
for v in 3.11 3.13 3.15 pypy@3.11; do
    uv venv -p "$v" "$HOME/.venvs/coconut-$v"
    uv pip install -p "$HOME/.venvs/coconut-$v/bin/python" ".[tests]" markdown-it-py
done
```

uv can't create Python 2 environments (and may not have Python 3.7 builds). For those, use pyenv, conda, or a system interpreter with `virtualenv`, and `pip install ".[tests]"`.

To run the suite with one of those environments, put its `bin` directory first on `PATH`. The tests run `coconut`, `coconut-run`, `pytest`, `jupyter`, `ipython`, and `xonsh` from `PATH`. Then set `PYTHONPATH` to the checkout:

```bash
cd /path/to/coconut
PATH="$HOME/.venvs/coconut-3.11/bin:$PATH" PYTHONPATH="$PWD" COCONUT_TEST_ALL=TRUE make test-all
```

To run several versions in a row (one at a time, since they share `coconut/tests/dest`):

```bash
for v in 3.11 3.13 3.15 pypy@3.11; do
    PATH="$HOME/.venvs/coconut-$v/bin:$PATH" PYTHONPATH="$PWD" COCONUT_TEST_ALL=TRUE \
        make test-all > "test-all-$v.log" 2>&1 || echo "FAILED on $v"
done
```

To run versions in parallel, give each one its own worktree and `COCONUT_HOME`. If you only have one checkout, `uv pip install -e ".[tests]"` works too and doesn't need `PYTHONPATH`.

#### Full Test Checklist

CI covers every Python version on Linux (and one on Windows and macOS), so passing CI covers everything above except the rows marked **No**. Before a release, or after a change that could affect one of those configurations, also run:

1. `make test-all` on CI, or locally on Python 3.11 *and* the newest Python, and on PyPy and Python 2.7 if you touched compatibility code. This covers both sides of the version gates above.
2. `make test-mypy`, `make test-easter-eggs`, `make test-purepy`, `make test-minify`, and `make test-no-wrap`.
3. `pytest --strict-markers -s "coconut/tests/main_test.py::TestShell::test_tutorial"` with `markdown-it-py` installed.
4. Set `test_computation_graph_pickling = True` in `coconut/constants.py`, run `make test`, and set it back.
5. On Windows with a Python version other than the one that CI uses there, if your change could behave differently there.

### What CI Covers

- **`.github/workflows/run-tests.yml`** runs on every push to `evhub/coconut` (it has no `pull_request` trigger, so for a pull request from a fork, enable Actions on your fork to run it there). Superseded runs on the same branch are cancelled. It runs on Linux with CPython 2.7 and 3.7 to 3.15 and PyPy 2.7, 3.9, 3.10, and 3.11. Each job runs `make install` (`pip install -e .[tests]`), `make test-all` with the default environment (so `COCONUT_TEST_ALL` is on), and `make build`. On `master` and `develop`, it then uploads to PyPI ("Publish to PyPI", `continue-on-error`). Jobs time out after 210 minutes (a normal run takes from 45 minutes to over 2 hours, PyPy being the slowest). The same workflow has more jobs: free-threaded Python 3.14t and 3.15t (`make test-univ`), Pyodide (`make test-pyodide`), and GraalPy (`make test-graalpy`). The `windows-latest` and `macos-latest` jobs run what `make test-all` does with Python 3.13, but as separate steps that each run even if one before them failed, and without publishing anything.
- **`.github/workflows/release.yml`** creates the `vX.Y.Z` tag and GitHub release when `master` gets a release version that isn't tagged yet (see [Release Process](#release-process)).
- **`.github/workflows/website.yml`** builds the website from `website/` and publishes it to the `gh-pages` branch (which GitHub Pages serves at coconut-lang.org) on each push to `master`, or by hand.
- **`.github/workflows/codeql-analysis.yml`** runs CodeQL on pushes and pull requests to `master` and `gh-pages`, and weekly.
- **`.github/workflows/claude.yml`** and **`claude-code-review.yml`** run Claude Code on `@claude` mentions and review pull requests.
- **readthedocs** builds the documentation from `.readthedocs.yaml` (Python 3.11, `.[docs]`).

To read CI logs from the command line, use the GitHub API (`gh run view --log-failed` doesn't work until the whole run has finished):

```bash
gh api "repos/evhub/coconut/actions/runs?head_sha=<sha>"             # the run for a commit
gh api "repos/evhub/coconut/actions/runs/<run_id>/jobs?per_page=100"  # its jobs and their conclusions
gh api repos/evhub/coconut/actions/jobs/<job_id>/logs                 # a job's log
```

A push to a branch cancels that branch's run in progress, so avoid pushing minor commits while you're waiting for a run. The compiled suite stops at its first failed `assert`, so after fixing one failure, check the job again for the next. Jobs for end-of-life Pythons occasionally fail while setting up Python (network timeouts, apt errors); re-run those rather than changing code.

CI doesn't catch: anything specific to Windows or macOS on a Python other than 3.13; Python 2.6 and 3.2 to 3.6, which are supported targets but have no CI interpreter; the configurations marked **No** above; and anything that only shows up with a dirty `__coconut_cache__` or `coconut/tests/dest`, since CI always starts clean.

## Release Process

`DEVELOP = N` in `coconut/root.py` makes the version `VERSION-post_devN`. Every push to `develop` that passes CI publishes that version as [`coconut-develop`](https://pypi.org/project/coconut-develop/), so bump `DEVELOP` whenever you want to publish a new development build (PyPI won't accept the same version twice).

_Steps marked **(confirm)** couldn't be verified from the repository; the maintainer should confirm whether they're still done._

1. Preparation:
    1. Run `make check-reqs` (it needs network access to PyPI) and use it to update Coconut's dependencies. It prints four groups:
        1. **Not installable on every Python their environment markers allow**: requirements that users can install (everything but the `docs`, `tests`, and `dev` extras) with no release that supports some Python version that CI tests and the requirement's environment marker allows. On those Pythons, pip silently installs an old version of Coconut whose requirements it can install instead (e.g. requiring MyPy 2.4 everywhere made `pip install coconut[mypy]` install Coconut 3.2.0 on Python 3.9), so this group must be empty before a release. Fix each by splitting the requirement into version-specific entries, like `mypy[python2]`'s.
        2. **Updates to make**: requirements in `unpinned_min_versions` in `coconut/constants.py` that have newer releases, each with a suggested new minimum (at the current minimum's precision) and the Python versions that the oldest release allowed by that minimum supports. Update each of these in `unpinned_min_versions`, unless that release doesn't support every Python the requirement's environment marker allows (e.g. `("jedi", "py>=39")` can't require a version that needs Python 3.10, since Coconut supports 3.9). In that case, leave it, or split the requirement into version-specific entries (in both `unpinned_min_versions` and the groups in `all_reqs` that use it). If `typing_extensions` is updated, add anything it newly backports to `new_to_old_stdlib`.
        3. **Pinned**: requirements in `pinned_min_versions`, which are deliberately held back (see the comment on each). Only update one of these if its reason no longer applies.
        4. **Up to date**: requirements whose newer releases are already allowed by their current minimums. Nothing needs to change for these.
        Each new version of Coconut raises the minimums of all its requirements this way, cPyparsing's included (it's in `unpinned_min_versions` too). Raise a minimum only to a version that's already on PyPI, though: Coconut refuses to import with a cPyparsing older than its minimum. Then reinstall (`make dev`) and run the tests, since the new minimums change what gets installed.
    2. Run `make format`.
    3. If a new Python version has come out or one has reached end of life, update `supported_py3_vers`, `py_vers_with_eols`, and `specific_targets` in `coconut/constants.py`, the list of targets in `DOCS.md`, and the CI matrix in `.github/workflows/run-tests.yml`.
    4. Go through the [full test checklist](#full-test-checklist). The `test-purepy`, `test-minify`, `test-no-wrap`, interactive tutorial, and Windows checks are new to this list **(confirm they pass today)**.
    5. Run `make docs` and make sure the local documentation looks good (`docs/index.html`). If `DOCS.md` changed, make sure `python -m coconut.lsp.generate_docs` was run.
    6. Check all the tooling:
        1. Make sure the [`coconut-develop`](https://pypi.org/project/coconut-develop/) package looks good.
        2. Check changes in [`compiled-cocotest`](https://github.com/evhub/compiled-cocotest), [`pyprover`](https://github.com/evhub/pyprover), and [`coconut-prelude`](https://github.com/evhub/coconut-prelude).
        3. Make sure [`sublime-coconut`](https://github.com/evhub/sublime-coconut) (the Sublime Text package and VS Code extension) supports everything new in the release:
            1. Its syntax highlighting (`sublime_coconut/specification.py`, rebuilt into `langs/Coconut.tmLanguage` by `python build.py`) should highlight every new keyword, built-in, operator, and string prefix, and any other new syntax. Its `server/tests/test_grammar.py` checks the built-ins, keywords, and string prefixes against the installed Coconut (its CI runs it against `coconut-develop`), but check other new syntax by hand.
            2. Its bundled language server (used with versions of Coconut older than its `COCONUT_VERSION`, which says what version of `coconut/lsp/` it's the same as) should have any fixes made to `coconut/lsp/` since the last release, and up-to-date hover docs: run `python scripts/generate_docs.py path/to/coconut/DOCS.md`.
    7. Make sure the [GitHub Actions](https://github.com/evhub/coconut/actions) and [readthedocs](https://readthedocs.org/projects/coconut/builds/) builds are passing.
    8. Make sure the [develop documentation](https://coconut.readthedocs.io/en/develop/) looks good.
    9. In `coconut/root.py`, set `VERSION` to the new version and `DEVELOP = False` (`ALPHA` must be `False` too). Most releases only bump the patch version, even when they add features (v3.0.3, v3.0.4, v3.1.1, and v3.1.2 all did), so ask the maintainer before bumping the minor or major version. Optionally set `VERSION_NAME` for a major release (v2.0.0 had one; v3.0.0 didn't). With `DEVELOP = False` the package is `coconut` rather than `coconut-develop`, but CI's PyPI token only covers `coconut-develop`, so CI's "Publish to PyPI" step fails harmlessly (it's allowed to fail) and nothing is published until step 3.5.

2. Pull Request:
    1. Move unresolved issues to the next [milestone](https://github.com/evhub/coconut/milestones).
    2. Create a pull request to merge `develop` into `master`, titled "Release vX.Y.Z", with the `release` label and the release's milestone. Put the release notes, linking every resolved issue, in its description.
    3. Link contributors on the pull request.
    4. Wait until everything is passing.

3. Release:
    1. If `sublime-coconut` changed, release it: bump `version` in its [`package.json`](https://github.com/evhub/sublime-coconut/blob/master/package.json) and add a `CHANGELOG.md` entry. Once that reaches its `master`, its Release workflow tags the version, creates the GitHub release, and publishes to the VS Code Marketplace and Open VSX, and Package Control picks up the tag for Sublime Text.
    2. Merge the pull request (with a merge commit) and label it `resolved`.
    3. Check that the [Release workflow](https://github.com/evhub/coconut/actions/workflows/release.yml) made the [GitHub release](https://github.com/evhub/coconut/releases): when `master` gets a release version (`DEVELOP = False`) with no tag yet, it creates the `vX.Y.Z` tag and the "Coconut vX.Y.Z" release, with the pull request's description as the release notes. If it didn't, [release `master` on GitHub](https://github.com/evhub/coconut/releases/new) by hand with that tag, title, and notes.
    4. `git fetch`, `git checkout master`, and `git pull`.
    5. Run `make upload`, which runs `make wipe` and `make dev`, then builds and uploads to PyPI with `twine` (it asks for a PyPI token) **(confirm)**. This is the only way `coconut` itself gets published: CI's PyPI token only covers `coconut-develop`, so CI's "Publish to PyPI" step fails harmlessly for releases.
    6. `git checkout develop`, `git rebase master` (a fast-forward, since `master` is now `develop` plus the merge commit), and `git push`. `make fix-develop` (`git merge master -s ours`) records a merge of `master` into `develop` without changing `develop`'s files, for when the two have diverged.
    7. Set `DEVELOP = 1` in `coconut/root.py`.
    8. Run `make dev`.
    9. Push to `develop`.
    10. Wipe all updated versions on [readthedocs](https://readthedocs.org/projects/coconut/versions/) **(confirm)**.
    11. Build all updated versions on [readthedocs](https://readthedocs.org/projects/coconut/builds/). Read the Docs activates (and builds) the new release's tag automatically only if it's greater than the version `stable` currently points to. Otherwise, activate it by hand (its settings are at `https://app.readthedocs.org/dashboard/coconut/version/vX.Y.Z/edit/`), and check that `stable` then points to it.
    12. Copy the [PyPI](https://pypi.org/project/coconut/) keywords to the [readthedocs tags](https://readthedocs.org/dashboard/coconut/edit/) **(confirm)**.
    13. Update the recipe (`recipe/meta.yaml`) of [Coconut's `conda-forge` feedstock](https://github.com/conda-forge/coconut-feedstock), on a branch of the [fork](https://github.com/evhub/coconut-feedstock) made from conda-forge's `main` (the fork's `master` is out of date): set the version and the SHA-256 hash of the `.tar.gz` file from [PyPI](https://pypi.org/project/coconut/#files), and make its run requirements match Coconut's for the Python versions conda-forge supports (`python -c "from coconut.requirements import extras; print(extras)"` prints them; they come from [`constants.py`](https://github.com/evhub/coconut/blob/master/coconut/constants.py)). The recipe is `noarch: python`, so it can't select requirements by Python version; requirements only needed on older Pythons (like `exceptiongroup`) are always included. Use `pyparsing` until `cpyparsing` is on conda-forge.
    14. Open a pull request from that branch to `conda-forge/coconut-feedstock`, or push to the one conda-forge's bot opens for the new PyPI release. If the build configuration changed (e.g. the Python versions), comment `@conda-forge-admin, please rerender` on it.
    15. Check that the [Website workflow](https://github.com/evhub/coconut/actions/workflows/website.yml) published the [website](https://coconut-lang.org), which it rebuilds from `website/` (running every example on the page, and checking the in-browser playground) whenever `master` changes. If the new release has features worth showing off, add examples for them to `website/examples/` (see `website/README.md`).
    16. Wait until the feedstock pull request is passing, then merge it.
    17. Close the release [milestone](https://github.com/evhub/coconut/milestones?direction=asc&sort=due_date).
