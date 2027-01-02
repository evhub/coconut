# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository. `CONTRIBUTING.md` has the details on the architecture, every test target and configuration, CI, and releases.

## Project Overview
Coconut is a functional programming language that compiles to Python. It adds features like pattern matching, algebraic data types, partial application, pipeline operators, and lazy evaluation on top of Python syntax. The compiler performs one-pass compilation using PyParsing. `DOCS.md` is the specification: if you are ever uncertain about what the intended behavior should be, check it.

## Design Principles

These are the maintainer's standing decisions. Ask the maintainer before going against any of them.

- **All valid Python is valid Coconut, and means the same thing.** What Coconut promises is the newest Python's syntax (`supported_py3_vers[-1]` in `constants.py`), backported as far as possible, not every old Python's: e.g. `0777` is an error. The compiler handles every difference in syntax between Python versions, so nothing else should avoid newer syntax for an old Python's sake (e.g. the formatter puts trailing commas after `**kwargs`, and the compiler leaves them out). If the compiler can't backport something to the target, the only thing it may do is raise an error that says which target it needs, never pass the syntax through. Never change what valid Python means to make room for Coconut syntax: `match [a, b] = x` is a subscript assignment, so Coconut warns and suggests `:match` instead.
- **Backport the newest behavior rather than adding switches for it.** `from __future__` imports are unnecessary in Coconut, since it should backport everything itself. When the newest (or even planned) Python behavior can be backported, it should be.
- **`--strict` never changes behavior; it only adds warnings and errors.** Likewise, what only type checkers see (such as exhaustiveness checks) never changes what code does. Anything that changes the compiled output is its own explicit flag (e.g. `--use-mypy-types`, which `--mypy` implies), never a side effect of another flag.
- **An error with `--strict` and nothing without it is for pure style conventions** (such as `lambda` instead of `=>`). **A warning that's an error with `--strict` is for mistakes, and for code that's always suboptimal in some way.** Such a check shouldn't apply to valid code unless that code is very rare, and should only point at what's definitely wrong: of the lines `g(x)`, `.replace("a", "b")`, and `.upper()` at the end of an assignment function, only `.replace("a", "b")` does nothing. Before adding one, try it on the prelude and on real Python libraries.
- **Anything that means something different in Coconut than in Python, or in one version of Coconut than another, and that could trip people up, should be a warning (an error with `--strict`),** as for a `map` that's iterated over again after a `for` loop with a `break`, which starts over in Coconut but carries on in Python. Shadowing a built-in is always suboptimal, even as a parameter, so that stays a warning too.
- **Compiled output is deterministic** for a given Coconut version and set of options (`__coconut_hash__` and the sharing of `__coconut__.py` rely on it, and `header_test.py` checks it), so never let output depend on set or dict order or on the environment.
- **Changing what existing Coconut code means requires a migration**, as for dict patterns in v2 (#605) and set patterns in v3 (#714). Give both behaviors an explicit spelling, warn about affected code now (an error under `--strict`), and switch in the next major version. DOCS.md lists the changes already planned for v4, such as `??` precedence and sequence patterns (#911). Breaking existing command lines is not acceptable ("absolutely not, that breaks lots of prior commands"). Smaller breaks for the sake of consistency have been fine, such as renaming `groupsof`'s `n` argument to `size` (to match `windowsof`) with no alias for the old name.
- **Prefer simple, overridable defaults or warnings over magic.** For example, data types don't get methods generated based on which ones the user defined ("too magical"). Instead, a default method calls one the user can override (like `__ne__` calling `__eq__`), or Coconut warns about what else to define. Prefer a compile-time optimization over new syntax where one will do, and choose the safe, consistent behavior over saving a few nanoseconds.
- **Compiled code should depend on what something is named as little as possible.** For example, don't compile a `data` type differently because it uses a decorator called `cached_property`: the same thing under another name would then behave differently. Going by names is fine for warnings.
- **Type expressions (`type <type>`) defer evaluation by making the same object that a `type` statement does.** Whatever Python already lets come after a name keeps its meaning after `type` (`type (x)` is a call and `type [x]` a subscript).
- **The formatter produces clear code, but never changes the compiled code** (other than in ways that don't matter, such as extra parentheses). It avoids code that triggers warnings where possible, by rewriting it when that can't change what the code does (such as parenthesizing `??` ahead of v4), but not when the code is probably a mistake that the warning is there to catch, as in `(.%2==0)`. It also does refactorings that are clearly better and compile to the same thing, such as turning nested calls into pipelines, even when they fit on one line. Turning a lambda into an operator section changes the compiled code, so that's for `--strict` to suggest instead.
- **Encourage functional style.** Don't add features that mainly serve imperative code. `case def` is recommended over `addpattern def` (which isn't pure), but `addpattern def` should still work as well as it can. `--pure` is optional; don't push it on everyone. Discourage redefining names (`--pure` forbids it), but don't make type checkers accept redefinitions by default (no `--allow-redefinition` for MyPy). `--pure`'s errors never depend on `--strict`, and its checks that are only guesses (such as method names that probably mutate) are warnings, not errors.
- **A pattern never misses a match that exists.** If there's any way for a whole pattern to match, it has to be found, or else the pattern has to be a compile error. Guards aren't part of the pattern: they run once, after the whole pattern has matched, and never make a search pattern like `[*_, x, *_]` look for another match. Taking quadratic time is fine where a pattern clearly asks for it (as in `[*x, 0, *x]`), but it shouldn't be possible to write anything slower than that by accident. Expressions in a pattern use the names that the same pattern has already bound (`==n` in `(n, ==n)` is the `n` that was just matched), except for what's also valid Python (a class or an un-`==`'d dotted name), which means what it does there.
- **Built-ins are consistent with each other.** Iterator built-ins are reiterable and support the same operations. The functions Coconut makes (partials, implicit partials, update sections, compositions) can always be pickled and hashed, and two of them only compare equal if they're certain to always behave the same: everything in them has to be the same object, or the same plain immutable value of exactly the same type (`f$(1) != f$(True)`). Whatever is ambiguous compares unequal.
- **Type aliases work wherever Coconut checks for a type that the user gave it.** Coconut's own `isinstance` and `issubclass` accept them, and anything that checks against a user's type (class patterns, `Expected`'s methods, ...) uses `_coconut_isinstance`, while checks for Coconut's own or built-in types use `_coconut.isinstance`, which is Python's and faster. `py_isinstance` and `py_issubclass` are Python's.
- **Sequence patterns match what's like a one-dimensional sequence of its items:** `numpy` arrays, `pandas` `Series`, and `xarray` `DataArray`s (by position), but not `DataFrame`s or `Dataset`s, which iterate over their columns' names.
- **`except` doesn't take type aliases or unions, for now:** that's a bit magical, so it warns (an error with `--strict`) and suggests a guard with `matches` instead. Supporting them could be considered later.
- **Separately compiled packages share one set of built-in types.** A newer header may replace the built-ins an older header set up, which is accepted. Each compiled module still runs its own header, since pickling needs both.
- **User code can't touch names that start with `_coconut`.** Compiled code and the header reach builtins through `_coconut.<name>` or a `_coconut_` alias, never a bare name, so that user code like `len = 5` can't break them (`header_test.py` and `shadowed_builtins_test.coco` check this). `TYPE_CHECKING` stays bare for type checkers' sake, which is why user code can't redefine it.
- **New Coconut-specific keywords** work like the existing ones: list them in `reserved_vars` in `constants.py` so that they can be escaped with `\`.
- **Credit contributors** in the `Authors:` line of files built on their work and in the release notes, including when you reimplement a pull request instead of merging it.
- **Each release raises the minimum version of every requirement that isn't deliberately pinned** (see `make check-reqs` in CONTRIBUTING.md), but only to versions that are already on PyPI: Coconut refuses to import with a cPyparsing older than `min_versions["cPyparsing"]`.

### Decided Against

Don't propose these again:
- let-else (use `match <pattern> in <value>: ... else: ...`), raise as an expression (`(raise)(exc)` exists), `dbg`/`tap` (`ident$(side_effect=print)`), `curry`/`uncurry` (`f$(...)`), `partition` (`collectby`), `fgroupsof`/`fwindowsof` (#844), a slice operator function (#696), and unary `(+)` (#665).
- `for case <pattern> in xs`, for skipping the items that don't match (use `xs |> filter$(x => x matches <pattern>)` or `[... for x in xs if x matches <pattern>]`).
- Labeled `break`/`continue` (#659), built-ins for spawning tasks or futures, channels, an automatic parallel `map` (`thread_map` and `process_map` cover it), and monadic `do`/bind syntax. None of these fit functional Coconut.
- A comma form for several update sections (sequential update sections are merged at compile time instead).
- Making statement lambdas in call arguments stop capturing commas (`x, 3` is a valid statement; the warning stays).
- `--no-write` taking extra positional sources (use `--and`).
- Generating data-type methods based on which ones the user defined.
- New syntax for chained destructuring like `x = [a] + rest = xs` (an `and` pattern already does it).
- Making top-level `case` blocks `--strict` errors.
- A lambda with several cases (use `addpattern((def (0) => 1), (def (n) => n * 2))`).
- Making `=>` lambdas in comprehensions keep the values that the comprehension's variables have when they're made (they see the latest ones, as in Python; statement lambdas keep them, and `copyclosure` does so everywhere).
- Repeated `_` parameters in ordinary functions and lambdas, as in `(_, x, _) => x` (it conflicts with Python's lambdas, and `_` can be a real parameter; pattern-matching functions already allow it).
- Name elision in dictionary displays and patterns, as in `{name=}` (use `dict(name=)`).
- A way to register `fmap` implementations for types you don't own ("too magical"; add support for standard types that lack it instead).
- F-strings in patterns that bind the names in them, as in `case f"{user}@{host}"` (use `user + "@" + host`; f-strings in patterns check for equality, and warning about all of them until v4 isn't worth it).
- `match except` (use a guard on an ordinary `except` clause) and `data` types that inherit from `Exception` (`data` types are tuples; a separate kind of statement for exceptions is undecided).
- New syntax for updating every item in an update section (use `(.items |>= fmap$(.price *= 2))`).
- Making `inspect.signature` or `__name__` work on what `flip`, `const`, and `lift` return.
- Warning about a line that starts with a backtick call or custom operator and so doesn't continue the line before it (`` `f` x `` is valid code; the AI guide says to use parentheses instead).
- Showing only the Coconut line in tracebacks (they show both the compiled Python line and the Coconut line it came from).
- Operator functions and sections without their own parentheses next to other arguments, as in `map(. + 1, xs)` (use `map((. + 1), xs)` or `xs |> map$(. + 1)`).
- Having `--mypy` and `--pyright` check code as the target's own Python version (they check it as the newest version the target allows).
- Other designs for sum types than `union` (which replaced `case data`, now deprecated until v4): a `sealed class` with its variants defined at the top level (`data Circle(r) from Shape`), a `case class` with `case` variants inside it, `data class` or `union class` rather than `union`, `union Shape(Base):` rather than `from`, shared statements anywhere in the body rather than in a trailing `with:` block, and variants namespaced under their union (`Shape.Circle`).

## Common Commands

```bash
make dev                                  # install the development environment with all dependencies and pre-commit hooks
python -m coconut -c "your code here"     # compile and execute Coconut code passed as a string
python -m coconut file.coco --force --no-cache --strict --target sys   # compile a file the way the tests do
```

## Testing

Tests take a long time: give them a long timeout, or run them in the background.

- `make test` (about 5 minutes on 4 cores): runs `header_test.py`, then compiles the whole suite with `--strict --keep-lines --force --no-cache --target sys --pyright` and runs it. Use it for any change to the compiler or the header. Pyright errors in the test sources fail it.
- `make test-tests`: `make test` without cleaning or `--force`, for changes to the test files only (unchanged files aren't recompiled with your modified compiler).
- `make test-mypy`: `make test` with MyPy instead of Pyright. Run it too when you change type stubs or anything else type checkers see, since CI runs both type checkers.
- `make test` doesn't run `main_test.py` (CLI, integrations, the AI guide, Jupyter, ...), `lsp_test.py`, `debugger_test.py`, or `constants_test.py`. CI runs all of them (`make test-all`). Run the ones your change touches, e.g. `pytest --strict-markers -s coconut/tests/lsp_test.py` or `pytest --strict-markers -s coconut/tests/main_test.py -k test_ai_docs`.
- Tests are written in Coconut, as `assert`s in `.coco` files under `coconut/tests/src/`. CONTRIBUTING.md says which file each kind of test goes in.
- **Never skip, weaken, or quarantine a test to get a run green**, and don't add a `# type: ignore` to valid code without the maintainer's approval (approved ones work around a type checker's own bug, link its issue in a comment, and include `unused-ignore` among their codes, like the ones on `sum_evens` in `suite.coco`). A skipped test once hid a real Python 2 pickling bug. If a test itself is wrong, fix it and say why.

These have broken CI repeatedly after `make test` passed:
- **A stale `coconut/lsp/data/docs.json`.** After any change to DOCS.md, run `python -m coconut.lsp.generate_docs` (`lsp_test.py` checks it).
- **A new built-in that `coconut/command/resources/llms.txt` doesn't mention.** `test_ai_docs` checks that every built-in is mentioned and runs every example in the guide on every Python version.
- **Python 2.7, PyPy, and old Python 3 versions.** The compiler, the header, and the agnostic tests all run on them in CI. Don't use Python-3-only stdlib (e.g. `ast.Starred`, `str.isidentifier`, `os.makedirs(exist_ok=...)`), don't compare a type with `dict` (below Python 3.9, `coconut.root` replaces it, so `type({}) is dict` is false: use `py_dict`), and don't let tests depend on Python 3 reprs (`u''`), dict order, pickling details, or comparing unrelated types raising a `TypeError` (Python 2 orders them instead) without a guard. In messages, quote a name yourself (`"'" + cls.__name__ + "'"`) rather than with `_coconut.repr`, which shows Python 2's byte strings as `b'...'`.
- **Errors only MyPy reports.**

Keep these in sync with every feature change:
- `DOCS.md`, and then `docs.json` as above.
- `coconut/command/resources/llms.txt`, the AI guide that `coconut --ai-docs` prints, which must always describe Coconut as it is on `develop`: update it in the same change as anything that changes syntax, built-ins, warnings, or the recommended way to do something. For the most important features only, also `HELP.md`, the tutorial. Use current idioms in both (e.g. `case def` rather than `addpattern def`).
- **DOCS.md is the specification, so never change what it says to match what the code does.** Where the two disagree, either could be wrong: ask the maintainer which one to fix. When rewording or shortening it, keep every rule that it states, including the corner cases.
- **DOCS.md should read well from front to back.** Order sections by how much they matter to someone reading all of it, not by when they were added. The language comes before the tooling, and details that few people need (tracebacks, running modules, how each feature is backported) go in Integrations or Working on Projects, after the built-ins.
- **Deprecated features and behaviors (such as `case data`) appear only as deprecation notices in DOCS.md.** The tutorial and the AI guide teach only current Coconut: they never mention deprecated syntax or behavior, not even to warn against it.
- **Type stubs.** `__coconut__/__init__.pyi` declares every built-in (`target_sys/builtins_typing_test.coco` checks that the types are precise). `coconut/__coconut__.pyi` re-exports what the header imports. `_coconut/__init__.pyi` declares the `_coconut` namespace that compiled code uses. Fix the stubs rather than adding `# type: ignore`s.
- **New built-ins and keywords** go in `constants.py` and in sublime-coconut's syntax highlighting. Changes to `coconut/lsp/` and `coconut/typecheck_messages.py` get ported to sublime-coconut's bundled server.

Pitfalls:
- **Stale output from skipped compiles and the parse cache.** Coconut skips files whose source and options haven't changed. Its parse cache (`__coconut_cache__`) is only invalidated by a new Coconut or pyparsing version, or (on development builds) a changed grammar, not by changes to handlers. So when trying out a compiler change by hand, pass `--force --no-cache`.
- **`--mypy` passes all the arguments after it to MyPy,** so put Coconut's own flags before it.
- **Shared type-checking stubs.** `--mypy` and `--pyright` symlink the current checkout's stubs into `$COCONUT_HOME/.coconut_stubs` (`COCONUT_HOME` defaults to `~`). So does the language server (here and in sublime-coconut) when its type checking is on. Type-checked runs from different checkouts at the same time break each other. Give each checkout its own `COCONUT_HOME`. Never edit stubs through those symlinks, since they point into whichever checkout ran last.
- **One test run per checkout at a time.** Runs share `coconut/tests/dest` and the clone directories. Don't edit the checkout while a run is going either: each compile step starts the compiler afresh from the working tree.
- **The working directory comes first on `sys.path`.** `python -m coconut` run from the root of a different Coconut checkout uses that checkout's code, whatever `PYTHONPATH` says.
- **Each package-mode compile writes its destination's `__coconut__.py`.** Compiling with different `--target`s into the same directory therefore breaks the files compiled there earlier.
- **Grammar actions get pickled** into the computation graph and parse caches. Make them top-level functions or classes, not closures. To check, temporarily set `test_computation_graph_pickling = True` in `constants.py` and run `make test`.
- **Data types can define their own `__iter__`, `__len__`, and `__getitem__`,** so everything Coconut generates about their fields reads the tuple of their fields directly (`_coconut.tuple.__iter__(self)`, `_coconut_tuple_getitem`). namedtuple's own methods go through those methods on some runtimes (`_make`, `_replace`, and `_asdict` everywhere, the field properties below Python 3.8 and on PyPy and GraalPy, `__repr__` on PyPy 2), so data types replace them with the `_coconut.data_fields_*` helpers in the header.

## Debugging CI

Every push runs `.github/workflows/run-tests.yml`: `make test-all` on CPython 2.7 and 3.7 to 3.15 and on PyPy, plus free-threaded, Pyodide, and GraalPy jobs. A normal run takes from 45 minutes to over 2 hours. A new push to the same branch cancels the run in progress, so don't push minor commits while you're waiting on a run you need. Use the GitHub API directly:

```bash
gh api "repos/evhub/coconut/actions/runs?head_sha=<sha>"             # the run for a commit
gh api "repos/evhub/coconut/actions/runs/<run_id>/jobs?per_page=100"  # its jobs and their conclusions
gh api repos/evhub/coconut/actions/jobs/<job_id>/logs                 # a job's log
```

`gh run view {run_id} --log-failed` doesn't work while the run is still in progress, even if the job you want has finished; the API does. Keep in mind:
- **The compiled suite stops at its first failed `assert`,** so fixing one failure can uncover the next. Check the same job again after your fix.
- **Jobs for end-of-life Pythons sometimes fail while setting up Python** (network timeouts, apt errors). Re-run those jobs rather than changing code.

## Architecture

### Compilation Pipeline
1. **Pre-processing**: strings, comments and passthroughs are replaced by markers, and indentation by marker characters (`Compiler.preprocs` in `coconut/compiler/compiler.py`).
2. **One-pass compilation**: the PyParsing grammar in `coconut/compiler/grammar.py`, with attached handlers that transform Coconut to Python. Handlers only run once the parse is certain (the computation graph).
3. **Post-processing**: puts back strings, comments and indentation, adds line-number comments, and prepends the header (`coconut/compiler/header.py` and `templates/header.py_template`).

### Core Modules

- **`coconut/root.py`**: the Python 2/3 compatibility layer and version constants. Every module starts with `from coconut.root import *`.
- **`coconut/constants.py`**: global configuration: platform flags (`PY26`...`PY314`, `WINDOWS`, `PYPY`, `CPYTHON`, `MYPY`, ...), dependencies and minimum versions, built-in and keyword lists, environment variables.
- **`coconut/compiler/`**: `compiler.py` (`Compiler`, which inherits from `Grammar` in `grammar.py`), `matching.py` (`Matcher`, for all pattern matching), `parse_errors.py` (explains why parsing failed), `exhaustiveness.py`, `expression_lines.py` (gives each line of a multi-line statement its own line number), `scoping.py` (renames the variables of `where` statements and of the cases of `case def`s), `header.py`, and `util.py` (PyParsing utilities and the computation graph).
- **`coconut/command/`**: `command.py` (`Command`, whose `start` method is the CLI entry point), `cli.py` (the arguments), `util.py` (`Prompt`, `Runner`, stub installation).
- **`coconut/lsp/`**: the language server (`coconut --lsp`), the MCP server (`coconut --mcp`), and their CLI (`python -m coconut.lsp`).
- **`coconut/icoconut/`**: the Jupyter kernel. **`coconut/formatter.py`**: the formatter (`coconut --format`). **`coconut/debugger.py`**: the debugger (`python -m coconut.debugger`).
- **`coconut/api.py`**: the external API (`cmd()`, `parse()`, `setup()`, the import hook). `coconut/convenience.py` is a deprecated alias for it. `coconut/main.py` has the entry points for `coconut` and `coconut-run`.

## Code Conventions

- **Module imports**: Always include `from coconut.root import *` at the top for version compatibility.
- **Logging**: Use `logger` from `coconut.terminal` for console output.
- **Exceptions**: Custom hierarchy in `coconut/exceptions.py`.
- **Author attribution**: Add yourself to "Authors:" in module docstrings when modifying files.

## Branches and Releases
- `master` - Stable releases
- `develop` - Active development (default branch for contributions). It's the place to try things: landing something there that later gets rolled back is fine. When `DEVELOP` in `coconut/root.py` has been bumped, each CI job that passes on a push to `develop` publishes `coconut-develop` to PyPI (the first one to finish uploads it), so one failing job doesn't stop it from being published.
- Only start a release when the maintainer asks for one. CONTRIBUTING.md has the process.
