```{eval-rst}
:tocdepth: 2
```

# Coconut Documentation

```{contents}
---
local:
depth: 2
---
```


## Overview

This documentation covers all the features of the [Coconut Programming Language](http://coconut-lang.org/), and is intended as a reference/specification, not a tutorialized introduction. For an introduction to and tutorial of Coconut, see [the tutorial](./HELP.md). After how to install and compile Coconut, the sections from [Operators](#operators) to [Built-Ins](#built-ins) cover the language itself, and the ones after that cover using it with [other tools](#integrations), in [your projects](#working-on-projects), and [from Python code](#coconut-api).

Coconut is a **functional programming language** that **compiles to [Python](https://www.python.org/)**. Since **all valid Python is valid Coconut**, Coconut is a strict extension of Python meant to bring modern functional programming features to Python.

**Coconut code runs the same on any Python version**, meaning that even if you just use Coconut to write pure Python, you no longer have to worry about any core Python version differences: Coconut can backport almost all modern Python features as far back as Python 2.6.

Coconut was first released in 2015 and continues to be maintained over 10 years later. In the age of [Claude Code](https://claude.ai/code), Coconut's design philosophy is to ensure that, when Claude writes Coconut, it is beautiful and elegant, with features such as [`--pure` mode](#pure-mode) to enforce strong functional programming norms on AI-written Coconut.

The Coconut compiler turns Coconut code into Python code. The primary method of accessing the Coconut compiler is through the Coconut command-line utility, which also features an interpreter for real-time compilation. In addition to the command-line utility, Coconut also supports the use of IPython/Jupyter notebooks.

Though Coconut syntax is primarily based on that of Python, other languages that inspired Coconut include [Haskell](https://www.haskell.org/), [CoffeeScript](https://coffeescript.org/), [F#](https://fsharp.org/), and [Julia](https://julialang.org/).

#### Try It Out

If you want to try Coconut in your browser, use the playground on [Coconut's website](http://coconut-lang.org/#playground), which runs the latest released version of Coconut (see [In the Browser](#in-the-browser) for how to do the same on your own page).

#### Coming from Another Functional Language

If you already know a language like Haskell, F#, OCaml, Scala, Rust, or Elixir, here's how what you're used to is written in Coconut:

| Elsewhere | In Coconut |
| --- | --- |
| algebraic data types (`data T = A Int \| B`, `type T = A of int \| B`, `enum`, `sealed trait`) | [`union Shape:`](#union) with a `data Circle(r: float)` or `data Empty()` line for each variant (`Empty()` needs its parentheses in patterns too) |
| records, structs, and case classes | [`data Point(x: int, y: int)`](#data), and `p \|> (.x = 3)` for a [copy with a field changed](#update-sections) |
| functions with several cases or guards | [`case def fact:`](#case-functions) with a line like `case(0) = 1` or `case(n if n > 0) = n * fact(n - 1)` for each case |
| `case x of`, `match x with`, `match x { ... }` | a [`match` expression](#match-expressions): `match x:` with a line like `case [y] = y` for each case |
| `x:xs`, `x :: xs`, and `[h \| t]` in a pattern | `[x, *xs]` or `[x] + xs` for sequences, `[x] :: xs` for any iterable |
| `n@p` and `n @ p` in a pattern | `p as n` |
| `let x = ... in ...`, `... where x = ...` | [`... where:`](#where) with the assignments in an indented block after it |
| `f $ x`, `f <\| x`, `f @@ x` | [`f <\| x`](#pipes), which is left-associative, so for more than one, use `f <\| (g <\| x)` or `x \|> g \|> f` |
| `x & f`, `x \|> f`, `x.pipe(f)` | [`x \|> f`](#pipes), `x \|> f$(1)` for `f(1, x)`, `x \|> f$(?, 1)` for `f(x, 1)`, and `x \|> .f(1)` for `x.f(1)` |
| `g . f`, `f >> g`, `f andThen g` | [`f ..> g` or `g <.. f`](#function-composition) |
| currying, as in `add 1` | [`add$(1)`](#partial-application), or `add$(?, 1)` to leave out the first argument |
| `(+ 1)`, `_ + 1`, `&(&1 + 1)` | [`(.+1)`](#implicit-partial-application) |
| `\x -> x + 1`, `fun x -> x + 1`, `\|x\| x + 1` | [`x => x + 1`](#lambdas), and [`def ((a, b)) => a + b`](#statement-lambdas) to destructure a tuple |
| `xs ++ ys`, `xs @ ys`, `s <> t`, `s ^ t` | `xs + ys`, or [`xs :: ys`](#iterator-chaining) for any iterables |
| `Maybe a`, `'a option`, `Option<A>` | [`A?`](#enhanced-type-annotation) and `None`, with [`x ?? default`](#none-coalescing), `x \|?> f`, and `x?.attr` |
| `Either e a`, `Result<A, E>`, `{:ok, a}` | [`Expected[A, E]`](#expected) if the error is an exception, with `safe_call(f, x)`, `r.and_then(f)`, `r \|> fmap$(f)`, and `r.result_or(default)`, or a `union Result[T, E]` of your own if it isn't |
| `do` for lists, `for ... yield`, `for x <- xs, do: ...` | a comprehension: `[a + b for a in xs for b in ys if a != b]` |
| `[1..10]`, `1 to 10`, `1..=10`, `[1..]` | `range(1, 11)`, and [`count(1)`](#count) for an infinite one |
| `foldl`, `scanl`, `concatMap`, `zipWith` | [`reduce(f, xs, init)`](#reduce), [`scan(f, xs, init)`](#scan), `xs \|> map$(f) \|> flatten`, and `map(f, xs, ys)` |
| `groupBy`, `chunksOf` | [`collectby(f, xs)`](#collectby-and-mapreduce) (a `dict`), [`groupsof(n, xs)`](#groupsof) |
| the types `Int -> Int`, `(Int, String)`, `[Int]`, and `()` | [`int -> int`, `(int; str)`, `int[]` (or `int$[]` for any iterable), and `(;)`](#enhanced-type-annotation) |
| type classes, traits, protocols, and interfaces | `class HasArea(Protocol):`, using `Protocol` from `typing` |
| defining operators | [`operator <+>`](#custom-operators), then `def (<+>)(x, y) = ...`, and `from <module> import operator <+>` to use it in another file |

Some things that work differently from most of those languages:
- `map`, `filter`, and the other iterator built-ins are lazy, so use `|> list` where you need a `list`, such as to match the result against `[x, *xs]` or to return an `int[]`.
- A plain name in a pattern, even a capitalized one, matches anything and gets assigned to it. To compare to a value, use `==name`, and to match a variant, use `Variant()`.
- A function's return type comes after `->`, as in `def f(x: int) -> str = ...`.
- Functions defined with `def f(x):` need a `return`. Those defined with [`def f(x) =`](#assignment-functions) return their last expression.
- All [custom operators](#precedence) have the same precedence, so chains that mix them may need parentheses.
- `f >> g` shifts bits and `f . g` looks up an attribute, so neither composes functions.
- Tail calls [don't use up the stack](#tail-call-optimization). In an `async` function, that's only the function's calls of itself (as in `return await loop(...)`), not its calls of other `async` functions.


## Installation

```{contents}
---
local:
depth: 2
---
```

#### Using Pip

Since Coconut is hosted on the [Python Package Index](https://pypi.org/project/coconut/), it can be installed easily using `pip`. Simply [install Python](https://www.python.org/downloads/), open up a command-line prompt, and enter
```
pip install coconut
```
which will install Coconut and its required dependencies.

_Note: If you have an old version of Coconut installed and you want to upgrade, run `pip install --upgrade coconut` instead._

If you are encountering errors running `pip install coconut`, try adding `--user` or running
```
pip install --no-deps --upgrade coconut "pyparsing<3"
```
which will force Coconut to use the pure-Python [`pyparsing`](https://github.com/pyparsing/pyparsing) module instead of the faster [`cPyparsing`](https://github.com/evhub/cpyparsing) module. If you are still getting errors, you may want to try [using conda](#using-conda) instead.

If `pip install coconut` works, but you cannot access the `coconut` command, be sure that Coconut's installation location is in your `PATH` environment variable. On UNIX, that is `/usr/local/bin` (without `--user`) or `${HOME}/.local/bin/` (with `--user`).

#### Using Conda

If you prefer to use [`conda`](https://docs.conda.io/projects/conda/en/latest/) instead of `pip` to manage your Python packages, you can also install Coconut using `conda`. Just [install `conda`](https://docs.conda.io/en/latest/miniconda.html), open up a command-line prompt, and enter
```
conda config --add channels conda-forge
conda install coconut
```
which will properly create and build a `conda` recipe out of [Coconut's `conda-forge` feedstock](https://github.com/conda-forge/coconut-feedstock).

_Note: Coconut's `conda` recipe uses `pyparsing` rather than `cPyparsing`, which may lead to degraded performance relative to installing Coconut via `pip`._

#### Using Homebrew

If you prefer to use [Homebrew](https://brew.sh/), you can also install Coconut using `brew`:
```
brew install coconut
```

_Note: Coconut's Homebrew formula may not always be up-to-date with the latest version of Coconut._

#### Optional Dependencies

Coconut also has optional dependencies, which can be installed by entering
```
pip install "coconut[name_of_optional_dependency]"
```
or, to install multiple optional dependencies,
```
pip install "coconut[opt_dep_1,opt_dep_2]"
```

The full list of optional dependencies is:

- `all`: alias for everything below (this is the recommended way to install a feature-complete version of Coconut).
- `jupyter`/`ipython`: enables use of the `--jupyter` / `--ipython` flag.
- `kernel`: lightweight subset of `jupyter` that only includes the dependencies that are strictly necessary for Coconut's [Jupyter kernel](#kernel).
- `watch`: enables use of the `--watch` flag.
- `pyright`: enables use of the `--pyright` flag (for [type checking](#type-checking) with Pyright, which is recommended).
- `mypy`: enables use of the `--mypy` flag (for [type checking](#type-checking) with MyPy).
- `lsp`: enables use of the `--lsp` flag (the Coconut [language server](#language-server)).
- `xonsh`: enables use of Coconut's [`xonsh` support](#xonsh-support).
- `numpy`: installs everything necessary for making use of Coconut's [`numpy` integration](#numpy-integration).
- `jupyterlab`: installs everything necessary to use [JupyterLab](https://github.com/jupyterlab/jupyterlab) with Coconut.
- `jupytext`: installs everything necessary to use [Jupytext](https://github.com/mwouts/jupytext) with Coconut.

#### Develop Version

Alternatively, if you want to test out Coconut's latest and greatest, enter
```
pip install coconut-develop
```
which will install the most recent working version from Coconut's [`develop` branch](https://github.com/evhub/coconut/tree/develop). Optional dependency installation is supported in the same manner as above. For more information on the current development build, check out the [development version of this documentation](https://coconut.readthedocs.io/en/develop/DOCS.html). Be warned: `coconut-develop` is likely to be unstable—if you find a bug, please report it by [creating a new issue](https://github.com/evhub/coconut/issues/new).

_Note: if you have an existing release version of `coconut` installed, you'll need to `pip uninstall coconut` before installing `coconut-develop`._

#### In the Browser

Coconut runs in the browser using [Pyodide](https://pyodide.org/), where it can be installed with Pyodide's [`micropip`](https://micropip.pyodide.org/). Install Coconut's parser, [`cPyparsing`](https://github.com/evhub/cpyparsing), first where you can, since otherwise Coconut uses the pure-Python [`pyparsing`](https://github.com/pyparsing/pyparsing) version 2 instead, which compiles about three times slower:
```coconut_python
import micropip
try:
    await micropip.install("cpyparsing")
except ValueError:  # there's no cPyparsing wheel for this version of Pyodide
    pass
await micropip.install("coconut")
```
`cPyparsing` has WebAssembly wheels for Pyodide 0.29.4 and later 0.29 releases (Python 3.13), Pyodide 314 (Python 3.14), and the prereleases of Pyodide 315 (Python 3.15). Other versions of Pyodide can't install it (including Pyodide 0.28.0 through 0.29.3, whose `micropip` doesn't recognize those wheels), so there Coconut falls back to `pyparsing`.

Once Coconut is installed, [`coconut.api`](#coconut-api) works as usual, including [`coconut_exec`](#coconut_exec) and [`coconut_eval`](#coconut_eval) for running Coconut code, [`parse`](#parse) for compiling it, [`cmd`](#cmd) for compiling files in Pyodide's file system, and [automatic compilation](#automatic-compilation) for importing `.coco` files. Code that was compiled ahead of time runs there too, without needing Coconut to be installed.

Some things to be aware of:

- Coconut's requirements install `pyparsing` version 2 in the browser (even when `cPyparsing` is installed), which can't be installed alongside the newer `pyparsing` that some of Pyodide's packages (such as `matplotlib`) require: `micropip` refuses to install Coconut once a newer `pyparsing` has been loaded, and if Coconut is installed first, those packages fail to import. `cPyparsing` has a name of its own, so it doesn't conflict with them: with `cPyparsing` installed, you can install Coconut without its requirements instead, with `await micropip.install("coconut", deps=False)`, along with whichever of them your code needs (such as `anyio`, which [`async_map`](#async_map) uses). Without `cPyparsing`, to use such a package from Coconut code in the browser, compile the code ahead of time instead, since running compiled code doesn't need `pyparsing` (or Coconut).
- Browsers have no terminals or subprocesses, so the interpreter and anything that runs another program (such as [`--mypy` and `--pyright`](#type-checking)) aren't available, and `--jobs` is ignored.
- There are no processes or threads either, so [`process_map` and `thread_map`](#process_map-and-thread_map) (and everything based on them, such as `collectby.using_threads`) call the function in the calling thread instead, one item at a time.


## Compilation

```{contents}
---
local:
depth: 1
---
```

#### Usage

```
coconut [-h] [--and source [dest ...]] [-v] [-t version] [-i] [-p] [-a] [-l]
        [--no-line-numbers] [-k] [-w] [-r] [-m module] [-n] [-d] [-q] [-s]
        [--silence-warnings regex] [--pure] [--no-tco]
        [--no-wrap-types] [--use-mypy-types] [-c code] [-j processes] [-f] [--minify] [--jupyter ...]
        [--mypy ...] [--pyright] [--pyright-threads N] [--argv ...] [--tutorial] [--docs] [--lsp] [--mcp]
        [--format] [--format-check] [--line-length N] [--ai-docs]
        [--style name] [--vi-mode]
        [--recursion-limit limit] [--stack-size kbs] [--fail-fast] [--no-cache]
        [--site-install] [--site-uninstall] [--verbose] [--trace] [--profile]
        [source] [dest]
```

##### Positional Arguments

```
source              path to the Coconut file/folder to compile
dest                destination directory for compiled files (defaults to
                    the source directory)
```

##### Optional Arguments

```
-h, --help            show this help message and exit
--and source [dest ...]
                      add an additional source/dest pair to compile (dest is optional)
-v, -V, --version     print Coconut and Python version information
-t, --target version  specify target Python version (defaults to universal)
-i, --interact        force the interpreter to start (otherwise starts if no other command is
                      given) (implies --run)
-p, --package         compile source as part of a package (defaults to only if source is a
                      directory)
-a, --standalone, --stand-alone
                      compile source as standalone files (defaults to only if source is a single
                      file)
-l, --line-numbers, --linenumbers
                      force enable line number comments (--line-numbers are enabled by default
                      unless --minify is passed)
--no-line-numbers, --nolinenumbers
                      disable line number comments (opposite of --line-numbers)
-k, --keep-lines, --keeplines
                      include source code in comments for ease of debugging
-w, --watch           watch a directory and recompile on changes (and delete what was compiled from files
                      that are deleted)
-r, --run             execute compiled Python
-m, --module module   compile the given module (found like an import) along with the rest of its
                      package, then run it with 'python -m' (pass arguments to it with --argv)
-n, --no-write, --nowrite
                      disable writing compiled Python
-d, --display         print compiled Python
-q, --quiet           suppress all informational output (combine with --display to write runnable
                      code to stdout)
-s, --strict          enforce code cleanliness standards
--silence-warnings regex
                      don't show warnings whose message matches the given
                      regex (can be passed multiple times)
--pure                enforce functional programming norms
--no-tco, --notco     disable tail call optimization
--no-wrap-types, --nowraptypes
                      evaluate type annotations eagerly when they're defined (rather than lazily, as in
                      Python 3.14) and don't wrap type parameter bounds in strings
--use-mypy-types, --usemypytypes
                      compile types in a form that MyPy can check (implied by --mypy): type
                      parameters compile to TypeVars without infer_variance=True on targets below
                      3.12, classes with keyword arguments get base classes that MyPy can check on
                      Python 2 targets, and MyPy is shown the types of the names that patterns
                      capture on targets 3.10 and up
-c, --code code       run Coconut passed in as a string (can also be piped into stdin)
-j, --jobs processes  number of additional processes to use (defaults to 'sys') (0 is no additional
                      processes; 'sys' uses machine default)
-f, --force           force re-compilation (and, with --pyright, re-checking) even when source code
                      and compilation parameters haven't changed
--minify              reduce size of compiled Python
--jupyter, --ipython ...
                      run Jupyter/IPython with Coconut as the kernel (remaining args passed to
                      Jupyter)
--mypy ...            run MyPy on compiled Python (remaining args passed to MyPy) (implies
                      --package --line-numbers)
--pyright             run Pyright on compiled Python (implies --package)
--pyright-threads N   with --pyright, have Pyright check files in up to N processes at once
                      (by default, up to 4, depending on how many files, processors, and
                      how much memory there are)
--argv, --args ...    set sys.argv to the compiled file plus remaining args for use in the Coconut script
                      being run
--tutorial            open Coconut's tutorial in the default web browser
--docs, --documentation
                      open Coconut's documentation in the default web browser
--lsp                 start the Coconut language server (communicates over stdio; install coconut[lsp]
                      for completions, hover, go to definition, and linting)
--mcp                 start a Model Context Protocol server with tools for AI coding assistants to
                      check and compile Coconut code and look up its documentation (communicates over
                      stdio)
--format              format the Coconut files, and the Coconut code in the Jupyter notebooks, in the
                      given source file/folder in place before compiling them (only changing layout
                      and deprecated syntax, and only in ways that don't change what the code does)
--format-check        check that the Coconut files and notebooks in the given source file/folder are
                      formatted before compiling them, showing what --format would change and exiting
                      with an error if anything would
--line-length N       with --format or --format-check, split lines that are N characters or longer
                      (default: the line-length in the [tool.coconut] table of the project's
                      pyproject.toml, or else 90)
--ai-docs             print a condensed guide to writing idiomatic Coconut (intended for AI coding
                      assistants)
--style name          set Pygments syntax highlighting style (or 'list' to list styles) (defaults
                      to COCONUT_STYLE environment variable if it exists, otherwise 'default')
--vi-mode, --vimode   enable vi mode in the interpreter (currently set to False) (can be modified
                      by setting COCONUT_VI_MODE environment variable)
--recursion-limit, --recursionlimit limit
                      set maximum recursion depth in compiler (defaults to 1920) (when increasing
                      --recursion-limit, you may also need to increase --stack-size; setting them
                      to approximately equal values is recommended)
--stack-size, --stacksize kbs
                      run the compiler in a separate thread with the given stack size in kilobytes
--fail-fast           causes the compiler to fail immediately upon encountering a compilation error
                      rather than attempting to continue compiling other files
--no-cache            disables use of Coconut's parsing cache (caches information about previous
                      parses in __coconut_cache__ directories) and of its cache of Pyright's
                      results for --pyright
--site-install, --siteinstall
                      set up coconut.api to be imported on Python start
--site-uninstall, --siteuninstall
                      revert the effects of --site-install
--verbose             print verbose debug output
--trace               print verbose parsing data (only available in coconut-develop)
--profile             collect and print timing info (only available in coconut-develop)
```

In the interpreter, Enter runs what you've entered once it's complete, and otherwise starts another line with the indentation that it probably needs. As in Python's own interpreter, a blank line ends a block, but strings and brackets have to be closed. Until then, you can go back up to earlier lines and change them, and Enter anywhere but on the last line always starts a new one, while Alt-Enter runs everything as it is. Up and Down go through everything you've entered (each block at once), or, if you've already started typing, what starts the same way, and Ctrl-R searches it. Pasted code can have blank lines in it, can be indented, and can have been copied from an interpreter along with its `>>>` prompts and output, and Enter then runs all of it. `exit`, `quit`, `help`, and `clear` (which clears the screen) work without parentheses, unless you've redefined them. Without `prompt_toolkit` 2 or above (which Python 2 doesn't have), in terminals that can't move the cursor (with `TERM=dumb`), and with `--style none`, the interpreter instead reads one line at a time.

The interpreter, `-c`, and code that's piped into `coconut` are compiled for the version of Python that they're running on (`--target sys`), since nothing else will run them, unless you pass a `--target`, `--display`, `--mypy`, or `--pyright`, or `-c` along with files to compile (in which case everything uses the same target).

In the interpreter, `await`, `async for`, and `async with` can be used outside of a function, as in a notebook or with `python -m asyncio` (on Python 3.8 and above). Everything you enter shares one event loop, which runs only while something you've entered is being awaited, so functions like `asyncio.run` still work, but `asyncio.create_task` has to be called from an `async` function.

As in Python's interpreter, `_` is the value of the last expression you entered, and Tab completes the name before the cursor: a variable you've defined, a name in what you're entering (such as a function's parameters), a built-in, a keyword, a module in an `import` statement, or an attribute, as in `xs.app` for `xs.append`. Attributes are only completed when finding them doesn't run any of your code, so not for what a function call or a property returns, or for a [lazy import](#lazy-import) that hasn't been used yet. At the start of a line in an indented block, Tab indents instead.

What you enter gets the same warnings as it would in a file (and errors, with `--strict`), taking into account what you've entered before, except for the ones about names that aren't used yet or that you haven't defined yet (since using an undefined name raises a `NameError` anyway) and about redefining things. (Code that's passed with `-c` or piped in is all there is, so it gets the ones about undefined names too.) The same goes for [Jupyter notebooks](#ipythonjupyter-support).

#### Coconut Scripts

To run a Coconut file as a script, Coconut provides the command
```
coconut-run <source> <args>
```
as an alias for
```
coconut --target sys --keep-lines --run <source> --argv <args>
```
which will compile and run `<source>`, passing any additional arguments to the script, mimicking how the `python` command works. Unless `--verbose` is passed, it only shows what `python` would: errors and, when `<source>` has to be compiled because it's changed since it was last run, warnings about its code, on stderr (pass `--quiet` to hide the warnings, too). To instead pass additional compilation arguments to Coconut itself (e.g. `--no-tco`), put them before the `<source>` file.

`coconut-run` can be used to compile and run directories rather than files, again mimicking how the `python` command works. Specifically, Coconut will compile the directory and then run the `__main__.coco` in that directory, which must exist.

As with `python`, the directory of the file being run (or the directory being run) is put first on `sys.path`, such that a script can import the files next to it no matter which directory it is run from. The same is true of `coconut --run`.

`sys.argv[0]` is the path to the compiled Python, so programs that run themselves again with `[sys.executable] + sys.argv` work, but that runs what's already been compiled, without [automatic compilation](#automatic-compilation). If a program does that to reload code that's changed, as Django's development server does, make the file that you run a Python file that starts with `import coconut.api`, which turns on automatic compilation for everything that it imports each time.

`coconut-run` can be used in a Unix shebang line to create a Coconut script by adding the following line to the start of your script:
```bash
#!/usr/bin/env coconut-run
```

`coconut-run` will always enable [automatic compilation](#automatic-compilation), such that Coconut source files can be directly imported from any Coconut files run via `coconut-run`. Additionally, compilation parameters (e.g. `--no-tco`) used in `coconut-run` will be passed along and used for any auto compilation.

On Python 3.4+, `coconut-run` will use a `__coconut_cache__` directory to cache the compiled Python (or [your own cache directory](#automatic-compilation) if it can't write there). Note that `__coconut_cache__` will always be removed from `__file__`. On Python 3.7+, `coconut-run` and `coconut --run` also cache the bytecode of the compiled Python they run (in a `__pycache__` directory, as Python does for the modules it imports, unless writing bytecode is disabled, e.g. with `PYTHONDONTWRITEBYTECODE`), so that a file that hasn't changed since it was last run doesn't need to be compiled again at all.

Tracebacks from code that Coconut runs without writing it to a file still show each line of the compiled Python that raised, as they would if the compiled Python had been written to a file. That includes a source file run with `--run --no-write`, code passed with `-c` or piped in, and code entered at the interpreter, whose lines are shown under the filenames `<compiled from <source>>`, `<coconut -c>`, `<stdin>`, and `<coconut-input-N>`, respectively. As for all [compiled Coconut code](#tracebacks), unless `--no-line-numbers` is passed, the line of the Coconut source that each of those lines came from is shown under it. For code passed with `-c`, piped in, or entered at the interpreter, if the two lines are the same (other than spaces), or the compiled one only raises a `MatchError`, only the line and its number in the Coconut source are shown, as Python would. As with `python -c`, an uncaught exception in code passed with `-c` or piped in also makes Coconut's exit status 1 (after running the interpreter, if `--interact` is passed).

#### Naming Source Files

Coconut source files should, so the compiler can recognize them, use the extension `.coco`.

When Coconut compiles a `.coco` file, it will compile to another file with the same name, except with `.py` instead of `.coco`, which will hold the compiled code.

If an extension other than `.py` is desired for the compiled files, then that extension can be put before `.coco` in the source file name, and it will be used instead of `.py` for the compiled files. For example, `name.coco` will compile to `name.py`, whereas `name.abc.coco` will compile to `name.abc`.

As in Python, source files are in UTF-8 unless one of their first two lines is a comment that [says otherwise](https://peps.python.org/pep-0263/), such as `# -*- coding: latin-1 -*-`, and so is code that's piped into `coconut`. Compiled files are always in UTF-8 and always have `\n` line endings, even on Windows, so that what a file compiles to doesn't depend on where it's compiled, and [`--format`](#formatting) keeps files in the encoding and with the line endings that they have.

On Windows, Python by default gives a program whose output goes to a file or another program an encoding that doesn't have most characters, such as `→`. Coconut then writes `\u2192` instead when it's showing code, but as in Python, your own programs get a `UnicodeEncodeError` for printing one, unless you set the `PYTHONUTF8` environment variable to `1` (which is what Python 3.15 does by default).

#### Compilation Modes

Files compiled by the `coconut` command-line utility will vary based on compilation parameters. If an entire directory of files is compiled (which the compiler will search recursively for any folders containing `.coco` files, other than hidden folders and virtual environments), a `__coconut__.py` file will be created to house necessary functions (package mode), whereas if only a single file is compiled, that information will be stored within a header inside the file (standalone mode). Standalone mode is better for single files because it gets rid of the overhead involved in importing `__coconut__.py`, but package mode is better for large packages because it gets rid of the need to run the same Coconut header code again in every file, since it can just be imported from `__coconut__.py`.

There's one `__coconut__.py` for each package, in its base directory: the outermost directory with an `__init__.coco` that a file is in. The directories in between don't need an `__init__.coco` (Python treats those that don't have one as [namespace packages](https://packaging.python.org/en/latest/guides/packaging-namespace-packages/)), though [`--strict`](#strict-mode) warns about any that `.coco` files are directly in, since it's easy to forget.

By default, if the `source` argument to the command-line utility is a file, it will perform standalone compilation on it, whereas if it is a directory, it will recursively search for all `.coco` files and perform package compilation on them. Thus, in most cases, the mode chosen by Coconut automatically will be the right one. But if it is very important that no additional files like `__coconut__.py` be created, for example, then the command-line utility can also be forced to use a specific mode with the `--package` (`-p`) and `--standalone` (`-a`) flags.

#### Compatible Python Versions

While Coconut syntax is based off of the latest Python 3, Coconut code compiled in universal mode (the default `--target`)—and the Coconut compiler itself—should run on any Python version `>= 2.6` on the `2.x` branch or `>= 3.2` on the `3.x` branch (and on [CPython](https://www.python.org/), [PyPy](https://pypy.org/), or [GraalPy](https://www.graalvm.org/python/)).

To make Coconut built-ins universal across Python versions, Coconut makes available on any Python version built-ins that only exist in later versions, including **automatically overwriting Python 2 built-ins with their Python 3 counterparts.** Additionally, Coconut also [overwrites some Python 3 built-ins for optimization and enhancement purposes](#enhanced-built-ins). If access to the original Python versions of any overwritten built-ins is desired, the old built-ins can be retrieved by prefixing them with `py_`. Specifically, the overwritten built-ins are:

- `py_bytes`
- `py_chr`
- `py_dict`
- `py_hex`
- `py_input`
- `py_int`
- `py_map`
- `py_object`
- `py_oct`
- `py_open`
- `py_print`
- `py_range`
- `py_str`
- `py_super`
- `py_zip`
- `py_filter`
- `py_reversed`
- `py_enumerate`
- `py_raw_input`
- `py_xrange`
- `py_repr`
- `py_breakpoint`
- `py_min`
- `py_max`
- `py_sum`
- `py_pow`
- `py_round`
- `py_isinstance`
- `py_issubclass`

_Note: Coconut's `repr` can be somewhat tricky, as it will attempt to remove the `u` before reprs of unicode strings on Python 2, but will not always be able to do so if the unicode string is nested. `!r`, `!a`, and `=` in f-strings use Coconut's `repr` on Python 2 as well._

For standard library compatibility, **Coconut automatically maps imports under Python 3 names to imports under Python 2 names**. Thus, Coconut will automatically take care of any standard library modules that were renamed from Python 2 to Python 3 if just the Python 3 name is used. For modules or packages that only exist in Python 3, however, Coconut has no way of maintaining compatibility.

Coconut also compiles newer Python syntax to something that works on every Python version that the [target](#allowable-targets) includes wherever it can, so new syntax usually works even on very old Python versions. Where it can't, using that syntax is an error that says which target it needs. See [backported Python features](#backported-python-features) for the details, and [backports](#backports) for the packages that Coconut uses for some of them.

Coconut also checks the code it compiles with Python's own compiler, so that the errors that only Python's compiler finds, such as a `return` outside of a function or a function with two arguments of the same name, are reported at the line of Coconut source they come from when compiling, rather than at the compiled Python when it's run. Likewise, the warnings Python's compiler gives, e.g. for `x is 1` or an invalid escape sequence like `"\d"`, are shown as Coconut warnings at the line of Coconut source they're about (and, like Coconut's own warnings, are errors with [`--strict`](#strict-mode) and can be suppressed with a `# NOQA` comment), and Python doesn't give them again when Coconut runs the code it compiled (e.g. with `--run --no-write`).

That's done whenever the version of Python running Coconut can run code compiled for the given target, for whole files, `coconut -c`, the Coconut interpreter, and the Jupyter kernel. It isn't done for, e.g., [`coconut.api.parse`](#parse) in `"block"` mode, whose code can be part of a larger module, or for code with [passthroughs](#code-passthrough), which can be code for something other than Python, like Cython.

#### Allowable Targets

If the version of Python that the compiled code will be running on is known ahead of time, a target should be specified with `--target`. The given target will only affect the compiled code and whether or not [syntax that needs a newer Python](#backported-python-features) is allowed. Where Python syntax differs across versions, Coconut syntax will always follow the latest Python 3 across all targets. The supported targets are:

- `universal`, `univ` (the default, other than [in the interpreter and for `-c`](#usage)): will work on _any_ of the below
- `2`, `2.6`: will work on any Python `>= 2.6` but `< 3`
- `2.7`: will work on any Python `>= 2.7` but `< 3`
- `3`, `3.2`: will work on any Python `>= 3.2`
- `3.3`: will work on any Python `>= 3.3`
- `3.4`: will work on any Python `>= 3.4`
- `3.5`: will work on any Python `>= 3.5`
- `3.6`: will work on any Python `>= 3.6`
- `3.7`: will work on any Python `>= 3.7`
- `3.8`: will work on any Python `>= 3.8`
- `3.9`: will work on any Python `>= 3.9`
- `3.10`: will work on any Python `>= 3.10`
- `3.11`: will work on any Python `>= 3.11`
- `3.12`: will work on any Python `>= 3.12`
- `3.13`: will work on any Python `>= 3.13`
- `3.14`: will work on any Python `>= 3.14`
- `3.15`: will work on any Python `>= 3.15`
- `sys`: chooses the target corresponding to the current Python version
- `psf`: will work on any Python not considered [end-of-life](https://devguide.python.org/versions/) by the PSF (Python Software Foundation)

_Note: Periods are optional in target specifications, such that the target `27` is equivalent to the target `2.7`._

#### `strict` Mode

If the `--strict` (`-s` for short) flag is enabled, Coconut will perform additional checks on the code being compiled. It is recommended that you use the `--strict` flag if you are starting a new Coconut project, as it will help you write cleaner code. Most of these checks can be disabled on a line-by-line basis by adding `# NOQA` or `# noqa` comments (the error message will say whether `NOQA` is supported). Specifically, the extra checks done by `--strict` are:

- disabling deprecated features (making them entirely unavailable to code compiled with `--strict`),
- errors instead of warnings on undefined names (unless a backslash is used to escape the name, they have a `# NOQA` or `# noqa` comment, or a [code passthrough](#code-passthrough) could define them),
- errors instead of warnings on unused imports (unless they have a `# NOQA` or `# noqa` comment; imports of names that are in `__all__`, ones like `from a import b as b`, and relative ones like `from .a import b` in a package's `__init__` file are exports, so they're never unused),
- errors instead of warnings on redefining previously imported names (unless a backslash is used to escape the imported name; an assignment in a branch that can't run after the import, such as a fallback in `except ImportError:` or `else:` for an import in `try:` or `if`, or outside the function or class the import is in, doesn't redefine it),
- errors instead of warnings when overwriting built-ins (unless a backslash is used to escape the built-in name),
- errors instead of warnings for the warnings that [Python's own compiler gives](#compatible-python-versions) (e.g. for `x is 1`; unless they have a `# NOQA` or `# noqa` comment),
- warning on `import *` (which keeps Coconut from finding undefined names; unless it has a `# NOQA` or `# noqa` comment),
- warning on semicolons at the ends of lines,
- warning on missing `__init__.coco` files when compiling in `--package` mode (other than in folders of tests for `pytest`),
- throwing errors on various style problems (see list below).

The issues which will cause `--strict` to throw an error are below. Coconut also warns about the ones that are mistakes, or that there's always a better way to write, without `--strict`, but not about the ones that are just style conventions:

- mixing of tabs and spaces
- use of `"hello" "world"` implicit string concatenation (use explicit `+` instead)
- [implicit function application or coefficient syntax](#implicit-function-application-and-coefficients) between items on separate lines in brackets (which is likely a missing `,`)
- lines of a [statement lambda](#statement-lambdas) that start with a `(` or `[` but continue the line before them (which is likely missing a `;`)
- use of `from __future__` imports (Coconut does these automatically), other than `from __future__ import annotations`, which [keeps annotations as strings](#enhanced-type-annotation)
- inheriting from `object` in classes (Coconut does this automatically)
- use of `u` to denote Unicode strings (all Coconut strings are Unicode strings)
- `f`-strings with no format expressions in them
- [iterator chains](#iterator-chaining) in `f`-strings that aren't in parentheses, as in `f"{xs :: ys}"`, where the first `:` starts the format specification, as in Python (use `f"{(xs :: ys)}"`)
- commas after unparenthesized [statement lambdas](#statement-lambdas), including ones that end up inside of a statement lambda but look like they separate it from something else, as in `f(def (x) => x, y)`, `[f ..> def (x) => x, y]`, or `(def (x) => x, y)` (not recommended as it can be unclear whether the comma is inside or outside the lambda)
- missing new line at end of file
- trailing whitespace at end of lines
- use of the Python-style `lambda` statement (use [Coconut's lambda syntax](#lambdas) instead)
- [lambdas](#lambdas) that could be an [implicit partial or operator section](#implicit-partial-application) that's faster, such as `sorted(xs, key=x => x[1])` (use `key=.[1]`), `map$(x => x.name)` (use `map$(.name)`), and `map$(x => x + 1)` (use `map$(. + 1)`). This is only for lambdas that are arguments or are piped into, have a single parameter, use it once, and otherwise only have literals in them, as in `x => x.attr`, `x => x.method(1)`, `x => x[0]`, and `x => 2 * x`. Since sections with their operand on the right, like `(. + 1)`, are only faster than a lambda when `map` is what calls them (or they're piped into), it doesn't suggest them for anything else, nor an implicit partial with more than one method call or index
- calls of `str.format` that could be an `f`-string that's shorter and faster, such as `"{} is {:>5}".format(name, x.value)` (use `f"{name} is {x.value:>5}"`). This is only for a string literal whose fields use each argument once, in the order that they're given, where the arguments are just names, attributes, indices, or a single call (and none of them could change what an earlier one shows), so not for `"{0} {0}".format(x)`, `"{x}".format(**kwargs)`, or `template.format(x)`, nor if the `f`-string wouldn't fit on one line
- use of backslash continuation (use [parenthetical continuation](#enhanced-parenthetical-continuation) instead)
- Python-3.10/PEP-634-style dotted names in pattern-matching (Coconut style is to preface these with `==`), except for ones like `x.y` in a pattern that also binds `x`, where [`==x.y` can mean something else](#match)
- use of `:` instead of `<:` to specify upper bounds in [Coconut's type parameter syntax](#type-parameter-syntax)
- use of the forms of `typing` that [Coconut's type syntax](#enhanced-type-annotation) replaces (`Callable`, `Optional`, `Union`, fixed-length `Tuple`, `Sequence`, and `Iterable`) in type annotations, `type` statements, and [type expressions](#type-expressions), as in `Optional[int]` rather than `int?` (the error says what to write instead)
- calls of the built-in `type` that look like [type expressions](#type-expressions), such as `type (+)` or `type (int)[]` (use `:type (+)` for the type, or `type(+)`, without the space, for the call), and ones after a `:` that starts a slice, as in `Box[:type (int)]` (use `Box[(:type (int))]` for the type, or `Box[:type(int)]` for the slice)
- [operator functions](#operator-functions) in an [`&:`](#protocol-intersection) that's outside of a type, as in `isinstance(x, (+) &: (*))` or `Arith = (+) &: (*)`, where they mean operator `Protocol`s (use a [type expression](#type-expressions), as in `isinstance(x, :type (+) &: (*))`, or a `type` statement, as in `type Arith = (+) &: (*)`)
- comparisons of a [type expression](#type-expressions), such as `type x == int` or `type x is int`, which is never equal to anything else (use `type(x)`, with parentheses, for the type that a value has)
- code that looks like it uses the keyword `matches` or `match`, but [uses a variable with that name instead](#handling-keywordvariable-name-overlap), since it's valid Python: `:matches` where the `:` is that of a dict, slice, type annotation, `if`, or `while`, as in `{x :matches (1, 2)}` (use `{(x matches (1, 2))}` for the test, or `{x: matches(1, 2)}` for the dict), or where it starts the format specification of an `f`-string, as in `f"{x :matches (1, 2)}"`, and `match [a, b] = xs` (use `:match [a, b] = xs` for the [destructuring assignment](#destructuring-assignment), or `match[a, b] = xs`, without the space, for the assignment to an item)
- lambdas that look like function types outside of a type annotation, as in `cast(int -> str, f)` or `class T(Box[int -> str])`, [implicit partials](#implicit-partial-application) that look like sequence types in the subscripts of base classes, as in `class T(Box[int[]])`, and implicit partials that index built-in types, or types that the same file defines, anywhere else outside of a type annotation, as in `Ints = int[]` or `cast(Item[], xs)` (use a [type expression](#type-expressions), as in `class T(Box[type int -> str])` or `cast(type Item[], xs)`)
- lambdas with `=>` inside of a type annotation that look like function types, as in `x: list[int => str]` (use `->` for the type of a function, as in `x: list[int -> str]`)
- ambiguous [operator implicit partials](#implicit-partial-application) whose operand binds less tightly than their operator, as in `(.%2==0)` (which means `x => x % (2==0)`; these will be a syntax error in Coconut v4)
- unreachable code after a `return`, `raise`, `break`, or `continue` statement in the same block (other than a bare `yield`, or a `yield` of an empty value like `None` or `b""`, the standard way to make a function that returns or raises a generator)
- `return`, `break`, or `continue` statements that exit a `finally` block, which silently swallow any exception being raised (Python 3.14 warns about these, per [PEP 765](https://peps.python.org/pep-0765/); Coconut warns about them on every target)
- iterating again over a variable that's set to a call of the built-in `map`, `zip`, `filter`, `reversed`, or `enumerate` after `next`, `itertools.islice`, or a `for` loop with a `break` in it, takes some items from it, or doing that in a loop, as in `while chunk := list(islice(items, 10)):`, which [starts over in Coconut but carries on in Python](#enhanced-built-ins) (use `iter(enumerate(xs))` to carry on, `reiterable(enumerate(xs))` to start over, or [`groupsof(10, items)`](#groupsof) for groups of items)
- zipping such a variable with itself, as in `zip(items, items)`, `zip(*[items] * 2)`, or `zip_longest(*[items] * 2)`, which gives the items that are next to each other in Python, but each item together with itself in Coconut (use [`groupsof(2, items)`](#groupsof) for groups of the items that are next to each other, which gives a shorter group at the end for any that are left over unless you set _fillvalue_, or `list(map(f, xs))` for each item together with itself)
- `next(reversed(range(n)))`, or `next` of a variable that's set to `reversed(range(n))`, which raises a `TypeError`, since [what `reversed` gives for a `range` is another `range`](#enhanced-built-ins) (use `iter(reversed(range(n)))`)
- giving a lambda that needs several arguments to a built-in that calls it with one item at a time, as in `d.items() |> map$((k, v) => ...)` or `sorted(d.items(), key=(k, v) => ...)`, which raises a `TypeError` (use [`starmap`](#starmap), or `def ((k, v)) => ...` to unpack each item)
- `??` directly after a call of [`safe_call`](#safe_call) or [`Expected`](#expected), as in `safe_call(int, s) ?? 0`, whose default is never used, since an `Expected` is never `None` (use `safe_call(int, s).result_or(0)`)
- an `__all__` made of all of the names in the module that don't start with `_`, as in `__all__ = [name for name in dir() if not name.startswith("_")]`, since those include Coconut's built-ins, unlike in Python (use a list of the names to export)
- calls of built-in exception classes after `except`, as in `except OSError(errno=2):`, which [can't catch anything](#except-statements) (use a [guard](#except-guards) instead)
- type aliases and unions after `except`, as in `except Errs:` after `type Errs = ValueError | KeyError`, which [can't catch anything](#except-statements) either (use a guard with `matches` instead, as in `except Exception as err if err matches Errs():`)
- [`data`](#data) types and [`union`](#union)s of them after `except`, as in `except NotFound:` after `data NotFound(key)`, which [can't catch anything](#except-statements) either, since they're `tuple`s, which can't be raised (use an ordinary class that inherits from `Exception` instead)
- a [`data`](#data) type or [`union`](#union) variant that inherits from a built-in exception, as in `data NotFound(key) from Exception`, which raises a `TypeError`, since `data` types are `tuple`s (use an ordinary class instead)
- a [`data`](#data) type with no fields and no base classes that has type annotations without values in its body, as in `data Point:` followed by `x: int`, since a `data` type's fields go in parentheses after its name (as in `data Point(x: int)`)
- a [`data`](#data) type with no fields and no base classes that has nothing but other `data` types in its body, as in `data Shape:` followed by `data Circle(r)` and `data Square(s)`, which aren't kinds of `Shape` (use [`union Shape:`](#union) for that)
- `case`s that can never match because an earlier unguarded `case` has an irrefutable pattern such as `_` or a bare variable (Python makes these a syntax error in its `match` statement) or a pattern that matches everything that theirs do (e.g. `case {}` before `case {"a": a}`, since `{}` matches any mapping, `case int()` before `case bool()`, or `case str()` before `case "a"`)
- `case`s for strings after one with a sequence pattern that matches some of the same strings, as in `case [x, y]:` before `case str():`, since [that doesn't happen in Python, and won't in Coconut v4](#deprecated-sequence-matching-behavior), and likewise `case`s for dictionaries or sets after one with a sequence pattern with a star in it or no brackets, as in `case [x, *xs]:` before `case {"a": a}:` (put the `case` for the string, dictionary, or set first, or use a [lazy list](#match) pattern, as in `case (| x, *xs |):`, for the sequence pattern to match it)
- `case`s of a [`case def`](#case-functions) that take a different number of arguments (or different keyword arguments) than any call that its `type(...)` signatures allow, as in `case(0)` under `type(x: int, y: int) -> int`
- unparenthesized [`??`](#none-coalescing) expressions next to an operator that binds less tightly than `??` does now but more tightly than it will in Coconut v4 (comparisons, pipes, `not`, `and`, and `or`; see [PEP 824](https://peps.python.org/pep-0824/)), which `coconut --format` adds the parentheses to (unless they look like they were meant as a default for the result of a pipe, as in `d |> .get("port") ?? 80`, which has to be `(d |> .get("port")) ?? 80`)
- use of `->` rather than `=>` for [lambdas](#lambdas) and [statement lambdas](#statement-lambdas), which is deprecated (`->` is for types and [view patterns](#match)) and which `coconut --format` rewrites
- [`case data`](#case-data-deprecated), which will be removed in Coconut v4 (use [`union`](#union) instead, which `coconut --format` rewrites it to)
- a `:` after a case's pattern in a [`match` expression](#match-expressions) (`case <pattern>: <result>`) and an `else` inside one, [which will be removed in Coconut v4](#old-match-expression-syntax-deprecated) (use `case <pattern> = <result>` and a final `case _ = <result>` instead, which `coconut --format` rewrites them to)
- binding a [`final`](#final) variable in a loop, as in `for final i in items` or a `final y = ...` in the body of a `for` or `while` loop, which rebinds it on every iteration ([which will be an error in Coconut v4](#loops); bind it outside of the loop, or use a comprehension, recursion, or a built-in like `map`, `reduce`, `scan`, `iterate`, or `unfold` instead of the loop)
- lambdas stored by a comprehension that use one of its variables, as in `[(() => x) for x in xs]`, since a lambda only looks up its variables when it's called, so they all get the last `x` (use a [statement lambda](#statement-lambdas), as in `[(def () => x) for x in xs]`, or [partial application](#partial-application), as in `[f$(x) for x in xs]`, which capture its current value), including ones that are only arguments of a class that the comprehension makes instances of (or of what looks like one by its name), as in `[Thread(target=(=> f(x))) for x in xs]`, and ones in a composition, a partial, or a lazy built-in like `map` that a list, set, or dictionary comprehension stores, as in `[xs |> map$(x => x * i) for i in range(3)]` (which `[xs |> map$(x => x * i) |> list for i in range(3)]` also fixes)
- functions that a `for` or `while` loop keeps in a collection and that use a variable that the loop gives a new value on every iteration, as in `for x in xs: funcs.append(() => x)` (with a lambda, a statement lambda, or a function defined in the loop), since they too all get the last `x` (use [`copyclosure`](#copyclosure-functions), as in `funcs.append(copyclosure def () => x)`, since a [statement lambda](#statement-lambdas) only captures the variables of the expression that it's in). This is only for functions that certainly aren't called until a later iteration, so not if the loop does anything else with the collection, or ends right after adding the function to it
- using a variable that only some of the alternatives of an or pattern bind, as in `match def f(A() or B() as x) = x` or a `case A() or B() as x:` with `return x` in it, which is an error when another alternative matches (use `(A() or B()) as x`, or bind the variable in every alternative). This checks [pattern-matching functions](#pattern-matching-functions), [`case def`s](#case-functions), pattern-matching lambdas, [`match` statements](#match) and [expressions](#match-expressions), [`match for`](#match-for) loops and [comprehensions](#match-comprehensions), [`match with`](#match-with), and [`match data`](#match-data). Only uses that don't depend on anything else count, in the guard if there is one and otherwise in the body, and, in a statement, only if nothing could have given the variable a value before (as `x = None` above the `match` or anything else in a loop that it's in could have)
- using a variable in a [pattern](#match) before the part of the pattern that binds it, when nothing could have given it a value before the match, as in `case (==n, n):` or `case ((. + k) -> y, k):`, which is an error when the pattern gets that far (put the part that binds the variable first, as in `case (n, ==n):`, or only use it after the pattern, as in `case (x, k) if x + k > 0:`). In a function, that includes a variable from outside of it that the pattern of a statement in the function binds, since binding it there makes it a variable of the function
- statements that are just an expression that does nothing, such as `[x]`, whose value is thrown away: a literal (other than a string, `None`, or `...`), a name, a lambda, a list, tuple, set, or dict of just those, or a `+`, `-`, `*`, or `~` of literals. This is usually a missing `return`, or an expression that was supposed to go on in the next line, as in `[x]` with `+ f(x)` below it, which needs parentheses around it (so a line starting with a `+` or `-` and a space, as in `x = y` or `g(x)` with `+ z` below it, is reported too if its value is thrown away). A line that's just `.strip()` or the like is an expression that does nothing too, since it only makes a [function](#implicit-partial-application). Statements outside of any function whose value something might use, such as in the interpreter or a notebook, and those in a `try` or `with` block aren't
- an expression at the end of a function that just computes something from the function's parameters, such as `x + 1`, `x == 1`, or an `f`-string, as in `def f(x): x + 1`, whose value is thrown away, rather than returned as it would be in many other languages (use `return`, or an [assignment function](#assignment-functions), as in `def f(x) = x + 1`). This includes the end of each branch of an `if` or `match` that the function ends with, and of each case of a [`case def`](#case-functions), but not what's in a `try` or `with` block, which could be there to see whether it raises an error
- statements that are just a [backtick call](#infix-functions) or [custom operator](#custom-operators) with an unparenthesized `await` as its left operand, as in ``await a `f` b``, which is ``(await a) `f` b`` and throws away what `f` returns (use ``await (a `f` b)`` to await that, or put parentheses around the `await` if it's right as it is)
- code that means something else in Coconut than it does in other languages: `x <- 5` (which is `x < -5`; use `x = 5`), `f $ x` and `f . g` with spaces around them (use `f <| x` and `f .. g`), `xs ++ ys` (use `xs + ys`), `map$(+ 1)` (which passes the number `1`; use the section `(. + 1)`), `(.matches <pattern>)`, without a space after the `.`, and `(. matches)`, without a pattern, which both access an attribute called `matches` (use `(. matches <pattern>)`), ``x `f`= y``, which is a [destructuring assignment](#destructuring-assignment) with an [infix check](#match) rather than an in-place backtick call (use ``x = x `f` y``, or put a space before the `=` if you do want the destructuring assignment), a lambda as a condition, as in `if x => 2:` (use `>=`), and `def f(x): int = x`, whose body assigns to `int` (use `def f(x) -> int = x`)
- names in patterns that look like a misspelled `None`, `True`, or `False` (or another language's word for one, such as `null`) and that nothing uses, as in `case Noen:` or `case Some(true):`, since a name in a pattern matches anything
- names in a `case` that are those of a built-in type, or of a class, [`data`](#data) type, [`union`](#union), or [type alias](#enhanced-type-annotation) from the same file that the rest of the `case` doesn't use, as in `case int:` or `case Circle as c:`, which match anything too (use `case int():` or `case Circle() as c:`, or `class Circle()` for a `data` type with fields)
- small slips that give valid code that does something else: `self,x = x` in a method (use `self.x = x`), `x =- 1` (use `x -= 1`), `++x` (use `x += 1`), `x in ("abc-def")` (use `x in ("abc-def",)`), a `,` missing between two of the words in a list, as in `["a", "b" "c", "d"]`, and, in a call of `print` or a `raise` of a built-in exception, a string that's missing its `f`, as in `print("got {x}")`, or a `,` in place of a `%`, as in `raise ValueError("bad value: %s", x)`
- [implicit partials](#implicit-partial-application) that `not`, `and`, `or`, `matches`, or a comparison uses as they are, as in `filter$(.x and .y)`, which checks the function `(.x)` rather than what it returns (use an [implicit lambda](#implicit-lambdas), as in `filter$(=> _.x and _.y)`)
- piping a list (a list display or comprehension, or what `list` or `sorted` returns) into its methods `.sort()` and `.reverse()`, which return `None` (use `sorted` or `reversed`)
- `super()` with no arguments in a lambda or other function inside of a method, as in `xs |> map$(x => super().f(x))`, since it uses that function's own first argument (here `x`), or in a generator expression, directly in the body of a class, or in the default of a field of a [`data`](#data) type, where it always fails (use `super(Child, self).f(x)`, `map$(super().f)`, or a list comprehension). This is only for ones that can't be right, so not for a function whose first parameter could be the object, such as `lambda self: super().x`
- piping into a [chain](#iterator-chaining), as in `xs |> f :: ys`, which is `xs |> (f :: ys)` and raises a `TypeError` (use `(xs |> f) :: ys`)
- names that don't start with `_` bound by the pattern of a [`matches`](#matches) test or inside of a [`not` pattern](#match), as in `x matches [a, b]` or `case not [a, b]:`, since they can't be used outside of it (use `[_, _]`, or, for a name that the same pattern uses again, one like `_a`)
- [`not` patterns](#match) that never match, since what's after the `not` always does, as in `case not x:` (use `case not ==x:` or `case not x():`)
- alternatives of an or pattern after one that matches anything, as in `case x | [1]:`, and data patterns that can never match, since they [leave out a field that has no default](#match), as in `Const()` for `data Const(x)`, as well as patterns with positional arguments for a [`union`](#union) without a `__match_args__`, which raise a `TypeError`, as in `Shape(r)` for `union Shape` (match its variants instead)
- class patterns for a [type alias](#enhanced-type-annotation) from the same file that always raise a `TypeError`, since [`isinstance` can't check](#isinstance-and-issubclass) for what it stands for, as in `case Ints():` with `type Ints = list[int]` (use `type Ints = list`)
- calls of [`isinstance` or `issubclass`](#isinstance-and-issubclass) with a [type alias](#enhanced-type-annotation) from the same file that stands for something with type arguments, which can't be checked, as in `isinstance(x, Json)` with `type Json = None | int | list[Json]`, since they raise a `TypeError` for anything that isn't one of the types before it (use `list` in the type alias)
- a [`data`](#data) type that defines `__eq__` but not `__hash__`, or some, but not all, of the [ordering comparisons or sequence methods](#data), and a `functools.cached_property` in one, which [has nowhere to store its result](#data)
- defaults in the `type(...)` signatures of a [`case def`](#case-functions), as in `type(x: int = 5) -> int`, which only type checkers see (use `= ...` there, and put the default in the `case`)

Note that [`coconut --format`](#formatting) fixes many of the above issues for you, wherever the fix is clear and can't change what the code does.

Coconut shows all of the `--strict` errors in a file at once, so that they can all be fixed together. If the file also has [syntax errors](#syntax-errors), those are shown along with the `--strict` errors that come before the first one that Coconut finds.

To hide particular warnings without adding `# NOQA` comments, pass `--silence-warnings <regex>` (which can be passed multiple times). It hides any warning whose first line matches the regex (via `re.search`). That line holds the warning type, message, and location, as in `CoconutSyntaxWarning: <message> (line <n> in '<file>')`, so you can silence warnings either by message or by file. `--silence-warnings` only affects warnings: in `--strict` mode, style issues are still errors.

#### `pure` Mode

If the `--pure` flag is enabled, Coconut will enforce functional programming norms on the code being compiled. These checks are compatible with `--strict` mode—when both are enabled, violations become errors instead of warnings (except for the guesses about mutating methods described below). Like `--strict`, these checks can usually be disabled on a line-by-line basis by adding `# NOQA` or `# noqa` comments.

The following are disallowed in `--pure` mode:
- variable reassignment (all variables are implicitly [`final`](#final)), including defining a function or class with the name of a variable or import, or assigning to the name of a function or class, or defining it again, except that:
  - a later `def` can add to a `def` of the same name: an [`addpattern def`](#addpattern-functions) or a `def` decorated with `@addpattern(<name>)`, which add a pattern to the function, a `def` decorated with `@overload` (or `@typing.overload`) or the `def` that implements the overloads right after the last of them, or a `def` decorated with a property's `@<name>.setter`, `.getter`, or `.deleter` (any other `def`, `class`, `data`, `union`, or `type` of the same name is a reassignment)
  - the patterns of the different `case`s of one [`match`](#match) block (or of one [`match` expression](#match-expressions)), and the different patterns of one `|`/`or` pattern, can bind the same names, as can the different `except` clauses of one `try` statement in their `as <name>`, since only one of them ends up binding them (assigning to such a name anywhere else, including in the body of a `case`, is still a reassignment)
- binding a name in a loop, which rebinds it on every iteration: the variables of a `for` loop (including `async for` and [`match for`](#match-for)), and any name bound in the body of a `for` or `while` loop or in a `while` loop's condition (by an assignment, augmented assignment, or assignment expression, a `def`, `class`, or `data` statement, an import, `with ... as`, `except ... as`, pattern-matching, etc.), in the loop's own scope, rather than in a function, class, or lambda defined in the loop (though the name of a function or class defined in the loop is bound in the loop's scope) or as a comprehension's variable (use a comprehension, recursion, or a built-in like `map`, `filter`, [`reduce`](#reduce), [`scan`](#scan), [`iterate`](#iterate), or [`unfold`](#unfold) instead, or [`consume(map(f, xs))`](#consume) for side effects)
- reading `_`, which, as the name for what goes unused, can be bound any number of times (`_` is exempt from the checks above), other than as the parameter of an [implicit lambda](#implicit-lambdas) (as in `=> _ + 1`), which is bound anew every time the lambda is called (patterns like `case _:` or `[_, x]` don't read `_`, so they're fine; to use a value, give it a name of its own)
- `global` and `nonlocal` statements
- mutating attributes or items, e.g. `obj.attr = x`, `xs[i] = x`, `xs[i] += x`, or `del d[k]` (except for initializing attributes of `self`/`cls` in constructors such as `__init__`, `__new__`, and `__post_init__`)
- mutable default arguments, e.g. `def f(xs=[])`

`--pure` mode also warns about calls to methods that mutate built-in types in place when used as statements, e.g. `xs.append(x)`, `xs.sort()`, or `d.update(other)`. Since Coconut can only guess from the method's name whether a call mutates anything, this is always a warning, even with `--strict` (add `# NOQA` to the line to hide it). Using the result of such a call, as with persistent data structures whose methods return new objects, is fine, as is calling a function of a module imported with `import`, as in `import vec as V; V.update(v, x)`.

Additionally, in `--pure` mode, every `match` block with `case`s (even just one, and including every [`match` expression](#match-expressions)) and every [`case def`](#case-functions) must be total: Coconut generates [exhaustiveness checks](#exhaustiveness-checking) that make it a type error for any value to get through a `match` block (or to match a `case def`'s `type(...)` signature) without being handled by one of its cases. Note that cases with guards (`if <cond>`) never count as handling anything, so a match whose cases all have guards needs a final unguarded case (like Haskell's `otherwise`). Since these are type errors, they're only reported when the code is type-checked (e.g. with `--mypy` or `--pyright`), and since they're only seen by type checkers, they never change what the code does. One-line `match <pattern> in <value>:` statements and destructuring assignments are exempt, since they're partial by design.

Instead of mutating objects, `--pure` code should build new ones: use [data types](#data) and [update sections](#update-sections) (e.g. `obj |> (.attr = x)` instead of `obj.attr = x`) instead of mutable classes, and comprehensions, [pipelines](#pipes), [`fmap`](#fmap), and recursion instead of loops.


## Operators

```{contents}
---
local:
depth: 1
---
```

### Precedence

In order of precedence, highest first, the operators supported in Coconut are:
```
====================== ==========================
Symbol(s)              Associativity
====================== ==========================
await x                n/a
**                     right (allows unary)
f x                    n/a
+, -, ~                unary
*, /, //, %, @         left
+, -                   left
<<, >>                 left
&                      left
&:                     both
^                      left
|                      left
::                     both (lazy)
..                     both
a `b` c,               left (captures lambda)
  all custom operators
??                     left (short-circuits)
..>, <.., ..*>, <*..,  n/a (captures lambda)
  ..**>, <**.., etc.
|>, <|, |*>, <*|,      left (captures lambda)
  |**>, <**|, etc.
==, !=, <, >,
  <=, >=,
  in, not in,
  is, is not           n/a
not                    unary
and                    left (short-circuits)
or                     left (short-circuits)
x if c else y,         ternary (short-circuits)
  if c then x else y
=>                     right
====================== ==========================
```

For example, since addition has a higher precedence than piping, expressions of the form `x |> y + z` are equivalent to `x |> (y + z)`.

In Coconut v4, `??` will move down to just below `or`, as it is in Python 3.16; see [`None` coalescing](#none-coalescing).

### Lambdas

Coconut provides the simple, clean `=>` operator as an alternative to Python's `lambda` statements. The syntax for the `=>` operator is `(parameters) => expression` (or `parameter => expression` for one-argument lambdas). The operator has the same precedence as the old statement, which means it will often be necessary to surround the lambda in parentheses, and is right-associative. Since a function is always true, Coconut warns when a condition is just a lambda, as in `if x => 2:`, suggesting `>=`.

Additionally, Coconut also supports an implicit usage of the `=>` operator of the form `(=> expression)`, which is equivalent to `((_=None) => expression)`, which allows an implicit lambda to be used both when no arguments are required, and when one argument (assigned to `_`) is required.

_Note: If normal lambda syntax is insufficient, Coconut also supports an extended lambda syntax in the form of [statement lambdas](#statement-lambdas). Statement lambdas support full statements rather than just expressions and allow for the use of [pattern-matching function definition](#pattern-matching-functions)._

_Deprecated: `->` can be used as an alternative to `=>`, though `->`-based lambdas are disabled inside type annotations to avoid conflicting with Coconut's [enhanced type annotation syntax](#enhanced-type-annotation) (use `=>` in brackets there, as in `Annotated[int, (x => x > 0)]`). Coconut warns about each one (an error with [`--strict`](#strict-mode)), though after the first three in a file, it only shows how many more there are, and [`coconut --format`](#formatting) turns them into `=>` lambdas, except for ones like `(x) -> Foo => x`, which is a lambda that returns the lambda `Foo => x`, though it was most likely meant to have a return type, which only a [statement lambda](#type-annotations) can have (as in `def (x) -> Foo => x`)._

##### Rationale

In Python, lambdas are ugly and bulky, requiring the entire word `lambda` to be written out every time one is constructed. This is fine if in-line functions are very rarely needed, but in functional programming in-line functions are an essential tool.

##### Python Docs

Lambda forms (lambda expressions) have the same syntactic position as expressions. They are a shorthand to create anonymous functions; the expression `(arguments) => expression` yields a function object. The unnamed object behaves like a function object defined with:
```coconut
def <lambda>(arguments):
    return expression
```
Note that functions created with lambda forms cannot contain statements or annotations.

##### Example

**Coconut:**
```coconut
dubsums = map((x, y) => 2*(x+y), range(0, 10), range(10, 20))
dubsums |> list |> print
```

**Python:**
```coconut_python
dubsums = map(lambda x, y: 2*(x+y), range(0, 10), range(10, 20))
print(list(dubsums))
```

#### Implicit Lambdas

Coconut also supports implicit lambdas, which allow a lambda to take either no arguments or a single argument. Implicit lambdas are formed with the usual Coconut lambda operator `=>`, in the form `(=> expression)`. This is equivalent to `((_=None) => expression)`. When an argument is passed to an implicit lambda, it will be assigned to `_`, replacing the default value `None`.

Below are two examples of implicit lambdas. The first uses the implicit argument `_`, while the second does not.

**Single Argument Example:**
```coconut
square = (=> _**2)
```

**No-Argument Example:**
```coconut
import random

get_random_number = (=> random.random())
```

Since an implicit lambda's `_` is its parameter, it shadows any `_` from an enclosing scope: `(=> _)` always refers to its own argument (or `None`), never to an outer `_`. To write a lambda that takes no arguments and uses an outer `_`, use an explicit empty parameter list, as in `(() => _)`.

Type checkers see an implicit lambda that uses `_` as taking exactly one argument, so `_` gets its type from where the lambda is used (e.g. in `[1, 2] |> map$(=> _ + 1)`, `_` is an `int`), and an implicit lambda that doesn't use `_` as taking any arguments. To call an implicit lambda that uses `_` without an argument in type-checked code, give it its parameter explicitly, as in `((_=None) => _)`.

_Note: Nesting implicit lambdas can lead to problems with the scope of the `_` parameter to each lambda. It is recommended that nesting implicit lambdas be avoided._

### Partial Application

Coconut uses a `$` sign right after a function's name but before the open parenthesis used to call the function to denote partial application.

Coconut's partial application also supports the use of a `?` to skip partially applying an argument, deferring filling in that argument until the partially-applied function is called. This is useful if you want to partially apply arguments that aren't first in the argument order.

Additionally, `?` can even be used as the value of keyword arguments to convert them into positional arguments. For example, `f$(x=?)` is effectively equivalent to
```coconut_python
def new_f(x, *args, **kwargs):
    kwargs["x"] = x
    return f(*args, **kwargs)
```

Unlike `functools.partial`, Coconut's partial application will preserve the `__name__` of the wrapped function.

Like every function that Coconut makes for you ([implicit partials](#implicit-partial-application), [update sections](#update-sections), [compositions](#function-composition), and the results of built-ins such as `const`, `flip`, and `lift`), partials can be hashed and compared:

- **They can always be hashed**, whatever they were given, so they can always be used as dictionary keys, put in sets, and passed to [memoized](#memoize) functions.
- **If two of them are equal, they always behave the same.** They're equal when they were made the same way from the same things, as in `f$(1) == f$(1)`, `(1 + .) == (1 + .)`, and `(. + 1) == (. + 1)`, so that a memoized function that's given `f$(1)` twice only computes its result once. Two things only count as the same if they are:
  - the same object,
  - `int`s, `float`s, `complex`es, `str`s, or `bytes` of exactly the same type and with exactly the same value,
  - `tuple`s, `frozenset`s, `slice`s, `range`s, or `frozendict`s with the same things in them in the same order,
  - the same method of the same thing, or
  - functions that Coconut made that are equal.
- **Whenever that isn't certain, they aren't equal**, even if they do behave the same. So `f$(1) != f$(True)`, `f$(0.0) != f$(-0.0)`, `f$(a=1, b=2) != f$(b=2, a=1)` (since `f` can see the order of its keyword arguments), and anything not listed above, such as a list or an instance of a class or [`data`](#data) type, is only ever the same as itself. That is, with `xs = [1, 2]`, `(. in xs) == (. in xs)` and `(. in (1, 2)) == (. in (1, 2))`, but `(. in [1, 2]) != (. in [1, 2])`.
- **Comparing them always works, and never changes.** Two of these functions that are equal stay equal, their hashes never change, and comparing or hashing them never uses the `__eq__` or `__hash__` of what they were given, so it never raises an error, even for what can't be compared, such as `numpy` arrays (for which `==` doesn't give a `bool`).
- **The exceptions are the [implicit partials](#implicit-partial-application) that are Python's own `operator.attrgetter`, `operator.methodcaller`, and `operator.itemgetter` objects**, so that calling them is as fast as it can be, and that therefore, as in Python, only ever equal themselves. Those are the ones that are just attribute accesses, a method call, or a single index, like `.x`, `.x.y`, `.method()`, and `.[0]`, and the chains that are compositions of them, namely those with a method call or with an attribute access after an index, like `.x.method()` and `.[0].x`.

##### Rationale

Partial application, or currying, is a mainstay of functional programming, and for good reason: it allows the dynamic customization of functions to fit the needs of where they are being used. Partial application allows a new function to be created out of an old function with some of its arguments pre-specified.

##### Python Docs

Return a new `partial` object which when called will behave like _func_ called with the positional arguments _args_ and keyword arguments _keywords_. If more arguments are supplied to the call, they are appended to _args_. If additional keyword arguments are supplied, they extend and override _keywords_. Roughly equivalent to:
```coconut_python
def partial(func, *args, **keywords):
    def newfunc(*fargs, **fkeywords):
        newkeywords = keywords.copy()
        newkeywords.update(fkeywords)
        return func(*(args + fargs), **newkeywords)
    newfunc.func = func
    newfunc.args = args
    newfunc.keywords = keywords
    return newfunc
```
The `partial` object is used for partial function application which “freezes” some portion of a function's arguments and/or keywords resulting in a new object with a simplified signature.

##### Example

**Coconut:**
```coconut
expnums = range(5) |> map$(pow$(?, 2))
expnums |> list |> print
```

**Python:**
```coconut_python
# unlike this simple lambda, $ produces a pickleable object
expnums = map(lambda x: pow(x, 2), range(5))
print(list(expnums))
```

### Pipes

Coconut uses pipe operators for pipeline-style function application. All the operators have a precedence directly below [function composition pipes](#function-composition) and above comparisons (see the [precedence table](#precedence)), and are left-associative. All operators also support in-place versions (e.g. `|>=`). The different operators are:
```coconut
(|>)    => pipe forward
(|*>)   => multiple-argument pipe forward
(|**>)  => keyword argument pipe forward
(<|)    => pipe backward
(<*|)   => multiple-argument pipe backward
(<**|)  => keyword argument pipe backward
(|?>)   => None-aware pipe forward
(|?*>)  => None-aware multi-arg pipe forward
(|?**>) => None-aware keyword arg pipe forward
(<?|)   => None-aware pipe backward
(<*?|)  => None-aware multi-arg pipe backward
(<**?|) => None-aware keyword arg pipe backward
```

Each pipe operator also has an in-place version formed by adding `=` at the end (`|>=`, `|*>=`, `|**>=`, `<|=`, `<*|=`, `<**|=`, `|?>=`, `|?*>=`, `|?**>=`, `<?|=`, `<*?|=`, `<**?|=`). As with all in-place operators in Python, `a <op>= b` is equivalent to `a = a <op> b`, and is a statement rather than an expression, so in-place pipes can't be used in the middle of a pipeline. Thus, forward in-place pipes reassign the piped object (`x |>= f` is `x = f(x)`), while backward in-place pipes reassign the function (`f <|= x` is `f = f(x)`), which is mostly useful for successively applying functions that return functions:
```coconut
x = "1"
x |>= int  # x = int(x)
x |>= (.+1)  # x = x + 1
assert x == 2

f = (a => b => c => a + b + c)
f <|= 1  # f = f(1)
f <|= 2  # f = f(2)
assert f(3) == 6
```

The None-aware pipe operators here are equivalent to a [monadic bind](https://en.wikipedia.org/wiki/Monad_(functional_programming)) treating the object as a `Maybe` monad composed of either `None` or the given object. Thus, `x |?> f` is equivalent to `None if x is None else f(x)`. Note that only the object being piped, not the function being piped into, may be `None` for `None`-aware pipes.

Additionally, some special syntax constructs are only available in pipes to enable doing as many operations as possible via pipes if so desired:
* For working with `async` functions in pipes, all non-starred pipes support piping into `await` to await the awaitable piped into them, such that `x |> await` is equivalent to `await x`.
* All non-starred pipes support piping into `(<name> := .)` (mirroring the syntax for [operator implicit partials](#implicit-partial-application)) to assign the piped in item to `<name>`.
* All pipe operators support a lambda as the last argument, despite lambdas having a lower precedence. Thus, `a |> x => b |> c` is equivalent to `a |> (x => b |> c)`, not `a |> (x => b) |> c`.

_Note: Since backward pipes are left-associative too, `f <| g <| x` is `(f <| g) <| x`, which calls `f` with `g` (as in `mod$ <| 5 <| 3`), unlike Haskell's `$`. To call `f` with the result of `g(x)`, use `f <| (g <| x)`, `f <.. g <| x`, or `x |> g |> f`. Coconut's `$` is for [partial application](#partial-application), so Coconut warns on Haskell's `f $ x`, with spaces around the `$`, suggesting `<|`._

_Note: To visually spread operations across several lines, just use [parenthetical continuation](#enhanced-parenthetical-continuation)._

_Note: Piping into a call, as in `xs |> map(f)`, calls what the call returns (here `map(f)`, which raises a `TypeError`) with what's piped in, rather than passing what's piped in to `map` as its last argument; for that, use [partial application](#partial-application), as in `xs |> map$(f)`. Since that's an easy mistake to make, Coconut shows a warning (or an error with [`--strict`](#strict-mode)) for pipes into calls of built-ins like `map`, `filter`, `reduce`, `sorted`, `list`, `int`, and `print` that have too few arguments to be what's meant (like `xs |> map(f)` or `xs |> list()`), for pipes into calls of methods of string literals that leave out the argument they need (like `xs |> ", ".join()`, which should be `xs |> ", ".join`), and for [function compositions](#function-composition) of such calls (like `map(f) ..> list`), unless the file assigns or imports that name itself._

##### Optimizations

It is common in Coconut to write code that uses pipes to pass an object through a series of [partials](#partial-application) and/or [implicit partials](#implicit-partial-application), as in
```coconut
obj |> .attribute |> .method(args) |> func$(args) |> .[index]
```
which is often much more readable, as it allows the operations to be written in the order in which they are performed, instead of as in
```coconut_python
func(args, obj.attribute.method(args))[index]
```
where `func` has to go at the beginning. (An implicit partial can also do several such steps at once, as in `obj |> .attribute.method(args) |> func$(args) |> .[index]`.)

If Coconut compiled each of the partials in the pipe syntax as an actual partial application object, it would make the Coconut-style syntax significantly slower than the Python-style syntax. Thus, Coconut does not do that. If any of the above styles of partials or implicit partials are used in pipes (including parenthesized implicit partials, such that `obj |> (.attribute)` is the same as `obj |> .attribute`), they will whenever possible be compiled to the Python-style syntax, producing no intermediate partial application objects (and letting type checkers see exactly what each step returns).

That includes partials with one positional `?`, such that `obj |> func$(?, arg)` is just `func(obj, arg)`. Since a partial's arguments are evaluated before what's piped into it, that's only done when evaluating `obj` before what comes after the `?` can't make a difference: when one of them is just names and literals, or neither of them calls anything. Thus, `f(x) |> func$(?, arg)` and `x + 1 |> func$(?, arg + 1)` are just calls, but `f(x) |> func$(?, g(arg))` still makes a partial.

The same is true of [update sections](#update-sections), and consecutive update sections in a pipe are additionally merged into a single update, such that `obj |> (.a.x = 1) |> (.b += 1)` copies `obj` only once. (Consecutive update sections in a [function composition](#function-composition), as in `(.a.x = 1) ..> (.b += 1)`, are merged the same way.)

This applies even to in-place pipes such as `|>=`, and to partials, operator sections, implicit partials, and [function compositions](#function-composition) that are called where they're written in any other way, such that `func$(arg)(obj)` is just `func(arg, obj)`, `(. + 1)(x)` is just `x + 1`, and `x |> (f ..> g)` is just `g(f(x))`.

Pipelines that end by using up a `map` or `filter`, as in
```coconut
xs |> filter$(x => x > 0) |> map$(. * 2) |> list
```
are compiled to comprehensions, here `[x * 2 for x in xs if x > 0]`, which don't have to call a function for each item. That's done for `list`, `tuple`, `set`, `frozenset`, `dict`, `sorted`, `sum`, `min`, `max`, `any`, `all`, and the `.join` of a string literal, whether they're piped into or called, when the functions are lambdas with one parameter, implicit lambdas, [implicit partials](#implicit-partial-application), or operator sections with just a name or literal in them, and there's nothing in them that would do something else in a comprehension, such as an assignment expression, `next`, or a lambda that uses the parameter. The one difference that this can make is that a `StopIteration` from a function that one of the lambdas calls is raised, as it is in any other comprehension, rather than just ending the `map` or `filter`. A generator expression that's given to `list`, `set`, or the `.join` of a string literal, as in `list(f(x) for x in xs)`, is compiled to a comprehension as well, since that's faster for those (but not enough for the others to be worth it).

##### Examples

**Coconut:**
```coconut
def sq(x) = x**2
(1, 2) |*> (+) |> sq |> print
```

```coconut
async def do_stuff(some_data) = (
    some_data
    |> async_func
    |> await
    |> post_proc
)
```

**Python:**
```coconut_python
import operator
def sq(x): return x**2
print(sq(operator.add(1, 2)))
```

```coconut_python
async def do_stuff(some_data):
    return post_proc(await async_func(some_data))
```

### Function Composition

Coconut has three basic function composition operators: `..`, `..>`, and `<..`. Both `..` and `<..` use math-style "backwards" function composition, where the first function is called last, while `..>` uses "forwards" function composition, where the first function is called first. Forwards and backwards function composition pipes cannot be used together in the same expression (unlike normal pipes) and have a precedence directly below [the `None`-coalescing operator `??`](#none-coalescing) and above normal [pipes](#pipes) (see the [precedence table](#precedence)).

Note that a single `.`, as in Haskell's `f . g`, is attribute access (`f . g` is `f.g`), so Coconut warns on a `.` with spaces around it, suggesting `..` instead (and likewise on Haskell's `++`, which is `+` followed by unary `+`, suggesting `+`, and on the `<-` of Haskell's `[x * 2 | x <- xs]`, which is `<` followed by unary `-`, suggesting `[x * 2 for x in xs]`, or, at the start of a statement, `=`).

The `..>` and `<..` function composition pipe operators also have multi-arg, keyword, and None variants as with [normal pipes](#pipes). The full list of function composition pipe operators is:
```
..>    => forwards function composition pipe
<..    => backwards function composition pipe
..*>   => forwards multi-arg function composition pipe
<*..   => backwards multi-arg function composition pipe
..**>  => forwards keyword arg function composition pipe
<**..  => backwards keyword arg function composition pipe
..?>   => forwards None-aware function composition pipe
<?..   => backwards None-aware function composition pipe
..?*>  => forwards None-aware multi-arg function composition pipe
<*?..  => backwards None-aware multi-arg function composition pipe
..?**> => forwards None-aware keyword arg function composition pipe
<**?.. => backwards None-aware keyword arg function composition pipe
```

Note that `None`-aware function composition pipes don't allow either function to be `None`—rather, they allow the return of the first evaluated function to be `None`, in which case `None` is returned immediately rather than calling the next function.

The `..` operator has lower precedence than `::` but higher precedence than infix functions while the `..>` pipe operators have a precedence directly higher than normal pipes.

All function composition operators also have in-place versions (e.g. `..=`).

Since all forms of function composition always call the first function in the composition (`f` in `f ..> g` and `g` in `f <.. g`) with exactly the arguments passed into the composition, all forms of function composition will preserve all metadata attached to the first function in the composition, including the function's [signature](https://docs.python.org/3/library/inspect.html#inspect.signature) and any of that function's attributes.

_Note: for composing `async` functions, see [`and_then` and `and_then_await`](#and_then-and-and_then_await)._

_Note: as with [pipes](#pipes), compose [partials](#partial-application), not calls: `map(f) ..> list` composes what `map(f)` returns (which raises a `TypeError`), so write `map$(f) ..> list`. Coconut shows a warning (or an error with [`--strict`](#strict-mode)) for compositions of calls of built-ins like `map` with too few arguments._

##### Example

**Coconut:**
```coconut
fog = f..g
f_into_g = f ..> g
```

**Python:**
```coconut_python
# unlike these simple lambdas, Coconut produces pickleable objects
fog = lambda *args, **kwargs: f(g(*args, **kwargs))
f_into_g = lambda *args, **kwargs: g(f(*args, **kwargs))
```

### Iterator Slicing

Coconut uses a `$` sign right after an iterator before a slice to perform iterator slicing, as in `it$[:5]`. Coconut's iterator slicing works much the same as Python's sequence slicing, and looks much the same as Coconut's partial application, but with brackets instead of parentheses.

Iterator slicing works just like sequence slicing, including support for negative indices and slices, and support for `slice` objects in the same way as can be done with normal slicing. Iterator slicing makes no guarantee, however, that the original iterator passed to it be preserved (to preserve the iterator, use Coconut's [`reiterable`](#reiterable) built-in). Slicing anything that can be iterated over multiple times (anything that isn't its own iterator, like a list, a set, or any of Coconut's [iterator built-ins](#features-of-iterator-built-ins) over such things) gives something that can also be iterated over multiple times, and that supports `in`, `.count()`, `.index()`, further iterator slicing, `repr`, and pickling.

Coconut's iterator slicing is very similar to Python's `itertools.islice`, but unlike `itertools.islice`, Coconut's iterator slicing supports negative indices, and will preferentially call an object's `__iter_getitem__` (always used if available) or `__getitem__` (only used if the object is a `collections.abc.Sequence`). Coconut's iterator slicing is also optimized to work well with all of Coconut's built-in objects, only computing the elements of each that are actually necessary to extract the desired slice.

##### Example

**Coconut:**
```coconut
map((. * 2), range(10**100))$[-1] |> print
```

**Python:**
_Can't be done without a complicated iterator slicing function and inspection of custom objects. The necessary definitions in Python can be found in the Coconut header._

### Iterator Chaining

Coconut uses the `::` operator for iterator chaining, as in `[1, 2] :: count(3)`, which goes through the first iterable and then the second. The in-place operator is `::=`. Its precedence is in-between bitwise or and infix calls.

- **Chains are lazy.** The arguments are not evaluated until they are needed. The exception is arguments that are just variable names that are already defined, which are looked up immediately, since there's nothing to gain from delaying them and doing so would make e.g. `x = x :: y` refer to itself rather than to the previous value of `x`. In a comprehension, a chain also keeps the values that the comprehension's variables have when it's created, just like a [lazy list](#lazy-lists).
- **Chains are reiterable** (can be iterated over multiple times and get the same result) only when the iterators passed in are reiterable.
- **The operator function** `(::)` chains the iterables passed to it in the same way (giving a reiterable chain, unlike `itertools.chain`), except that its arguments are evaluated before it's called.
- **In an f-string**, a chain has to be in parentheses, as in `f"{(xs :: ys) |> list}"`, since the first `:` there starts the format specification, as in Python.

_Note that [lazy lists](#lazy-lists) and [flatten](#flatten) are used under the hood to implement chaining such that `a :: b` is equivalent to `flatten((| a, b |))`._

##### Rationale

A useful tool to make working with iterators as easy as working with sequences is the ability to lazily combine multiple iterators together. This operation is called chain, and is equivalent to addition with sequences, except that nothing gets evaluated until it is needed.

##### Python Docs

Make an iterator that returns elements from the first iterable until it is exhausted, then proceeds to the next iterable, until all of the iterables are exhausted. Used for treating consecutive sequences as a single sequence. Chained inputs are evaluated lazily. Roughly equivalent to:
```coconut_python
def chain(*iterables):
    # chain('ABC', 'DEF') --> A B C D E F
    for it in iterables:
        for element in it:
            yield element
```

##### Example

**Coconut:**
```coconut
def N(n=0) = (n,) :: N(n+1)  # no infinite loop because :: is lazy

(range(-10, 0) :: N())$[5:15] |> list |> print
```

**Python:**
_Can't be done without a complicated iterator comprehension in place of the lazy chaining. See the compiled code for the Python syntax._

### Infix Functions

Coconut allows for infix function calling, where an expression that evaluates to a function is surrounded by backticks and then can have arguments placed in front of or behind it. Infix calling has a precedence in-between chaining and `None`-coalescing, and is left-associative.

The allowable notations for infix calls are:
```coconut
x `f` y  =>  f(x, y)
`f` x    =>  f(x)
x `f`    =>  f(x)
`f`      =>  f()
```
Additionally, infix notation supports a lambda as the last argument, despite lambdas having a lower precedence. Thus, ``a `func` b => c`` is equivalent to `func(a, b => c)`. The backticks also work as the parentheses that [operator functions](#operator-functions) and sections otherwise need, so ``x `>` y`` is the same as ``x `(>)` y``, and ``x `. + 1` `` the same as ``x `(. + 1)` `` (this is mostly useful for [infix checks](#match) in patterns). Only a section that has an infix call in it, as in ``x `(. `f` y)` ``, needs its own parentheses there.

Unlike [custom operators](#custom-operators), infix calls have no in-place version, so use ``x = x `f` y`` (``x `f` = y`` is a [destructuring assignment](#destructuring-assignment) that checks what it assigns to `x` with `f`; without the space before the `=`, Coconut warns about it, or, with [`--strict`](#strict-mode), raises an error).

Coconut also supports infix function definition to make defining functions that are intended for infix usage simpler. The syntax for infix function definition is
```coconut
def <arg> `<name>` <arg>:
    <body>
```
where `<name>` is the name of the function, the `<arg>`s are the function arguments, and `<body>` is the body of the function. If an `<arg>` includes a default, the `<arg>` must be surrounded in parentheses (which can have a trailing comma before the closing parenthesis, as in any other list of parameters).

_Note: Infix function definition can be combined with assignment and/or pattern-matching function definition._

##### Rationale

A common idiom in functional programming is to write functions that are intended to behave somewhat like operators, and to call and define them by placing them between their arguments. Coconut's infix syntax makes this possible.

##### Example

**Coconut:**
```coconut
def a `mod` b = a % b
(x `mod` 2) `print`
```

**Python:**
```coconut_python
def mod(a, b): return a % b
print(mod(x, 2))
```

### Custom Operators

Coconut allows you to declare your own custom operators with the syntax
```
operator <op>
```
where `<op>` is whatever sequence of Unicode characters you want to use as a custom operator (except for a few that can't be in one; see below). The `operator` statement must appear at the top level and only affects code that comes after it.

Once declared, you can use your custom operator anywhere where you would be able to use an [infix function](#infix-functions) as well as refer to the actual operator itself with the same `(<op>)` syntax as in other [operator functions](#operator-functions). Since custom operators work like infix functions, they always have the same precedence as infix functions and are always left-associative. Custom operators can be used as binary, unary, or none-ary operators, and both prefix and postfix notation for unary operators is supported.

Some example syntaxes for defining custom operators once declared:
```
def x <op> y: ...
def <op> x = ...
match def (x) <op> (y): ...
def (<op>)(x, y): ...
(<op>) = ...
from module import name as (<op>)
```

The `def (<op>)(<params>)` form defines the operator's function like any other function, with the [operator function](#operator-functions) `(<op>)` for its name. It takes everything that a function definition with a normal name takes: an ordinary parameter list (with defaults, `*args`, `**kwargs`, and type annotations), a return type, [type parameters](#type-parameter-syntax) (as in `def (<op>)[T](x: T, y: T) -> T:`), decorators, an `=` for an [assignment function](#assignment-functions), and the `match`, `addpattern`, `async`, `yield`, `copyclosure`, and [`recursive`](#recursive-functions) keywords, as well as `case def (<op>):` for a [`case` function](#case-functions). Only a custom operator that has already been declared can be defined this way (and, in a class body, [Python's own operators](#defining-python-operators)); Coconut's other operator functions, such as `(|>)`, can't be redefined.

And some example syntaxes for using custom operators:
```
x <op> y
x <op> y <op> z
<op> x
x <op>
x = (<op>)
f(<op>)
(x <op> .)
(. <op> y)
x <op>= y
match x <op> in ...: ...
match x <op> y in ...: ...
```

As with Python's built-in operators, a custom operator can be used in an augmented assignment, such that `x <op>= y` is equivalent to `x = x <op> y`, where `x` can be anything that can go on the left of an augmented assignment, such as `obj.attr` or `xs[i]` (and is evaluated twice, as in `xs[i] = xs[i] <op> y`). There can't be any whitespace between `<op>` and `=` (with whitespace, `x <op> = y` is instead a [destructuring assignment](#destructuring-assignment) with the pattern `x <op>`), and `x <op>= y` isn't available if `<op>=` is already an operator, either one of Coconut's (e.g. for `operator !`, `x != y` is still the not-equal comparison) or another declared custom operator.

Additionally, to import custom operators from other modules, Coconut supports the special syntax:
```
from <module> import operator <op>
```
which both declares `<op>` in the importing module and imports its definition. Any number of operators can be imported along with any other names, including in parentheses (e.g. `from <module> import name, operator <op>, operator <other op>`). Like an `operator` statement, the import must be at the start of a top-level line, and operators can't be imported with `as`. As with any other import, Coconut warns if the imported operator is never used (unless the line has a `# NOQA` comment).

A custom operator's function is stored in its module under a name that Coconut generates from the operator, which is what `from <module> import *` has to find in `__all__` to import the operator's definition. To get that name, use `(<op>).__name__`, which Coconut compiles to the name as a string literal (so type checkers can read an `__all__` written with it):
```coconut
operator <+>
def x <+> y = ...

__all__ = ["some_function", (<+>).__name__]
```
Since it names the operator rather than whatever function it is defined as, it gives the same name for an operator defined as an existing function (e.g. `(<+>) = some_function`), and doesn't need the operator to be defined at all. Only exactly `(<op>).__name__` is that name; anywhere else, including as the target of an assignment, `__name__` is the normal attribute of the function.

Custom operators will often need to be surrounded by whitespace (or parentheses when used as an operator function) to be parsed correctly.

A custom operator can't contain a bracket, a quote, a backtick, `:`, `,`, `;`, or `#`, can't end with a `\`, which continues the line, and can't start a [code passthrough](#code-passthrough) (with `\\` or `\(`). Since custom operators are found before the code that they're in is parsed, these always have to mean what they normally do: if `:-` could be a custom operator, for example, `xs[:-1]` could no longer be a slice.

If a custom operator that is also a valid name is desired, you can use a backslash before the name to get back the name instead using Coconut's [keyword/variable disambiguation syntax](#handling-keywordvariable-name-overlap).

_Note: redefining existing Coconut operators using custom operator definition syntax is forbidden, including Coconut's built-in [Unicode operator alternatives](#unicode-alternatives)._

##### Examples

**Coconut:**
```coconut
import math

operator %%
(%%) = math.remainder
10 %% 3 |> print

operator !!
(!!) = bool
!! 0 |> print

operator log10
from math import \log10 as (log10)
100 log10 |> print
```

**Python:**
```coconut_python
import math

print(math.remainder(10, 3))

print(bool(0))

print(math.log10(100))
```

#### Defining Python Operators

The same operator definition syntax can also be used for Python's own operators, directly in a class body, to define the operator's magic method:
```coconut
class Vec:
    def self + other = ...      # def __add__(self, other)
    def -self = ...             # def __neg__(self)
```
The left operand is always the first parameter (normally `self`), so `def self + other` defines `__add__`, and unary operators are written prefix, as in `def -self` (`__neg__`), `def +self` (`__pos__`), and `def ~self` (`__invert__`). The binary operators that can be defined this way are `+`, `-`, `*`, `@`, `/`, `//`, `%`, `**`, `<<`, `>>`, `&`, `^`, `|`, `<`, `<=`, `>`, `>=`, `==`, and `!=` (and their [Unicode alternatives](#unicode-alternatives)). Since these are normal method definitions, all the usual forms work, including [assignment functions](#assignment-functions), type annotations (as in `def self @ (other: Vec) -> float:`), and [pattern-matching functions](#pattern-matching-functions) with `match def` and `addpattern def`. To define reflected (`__radd__`) or in-place (`__iadd__`) methods, or methods for other operators, use their normal names.

As with [custom operators](#custom-operators), such a method can also be written as a definition of the operator function, with an ordinary parameter list:
```coconut
class Vec:
    def (+)(self, other) = ...  # def __add__(self, other)
    def (-)(self) = ...         # def __neg__(self)
    def (-)(self, other) = ...  # def __sub__(self, other)
```
There, the number of parameters that arguments can be passed to positionally is what determines the magic method: one for a unary operator and two for a binary operator (so `*args` isn't allowed, but parameters with defaults and keyword-only parameters are). `def (**)(self, other, mod=None)`, with a third parameter for the modulus of the three-argument `pow`, defines `__pow__` too. Everything else that a method definition can have works as usual, except that `case def` isn't supported (use `match def` and `addpattern def`).

##### Example

**Coconut:**
```coconut
data Vec(x, y):
    def self + other = Vec(self.x + other.x, self.y + other.y)
    def -self = Vec(-self.x, -self.y)
    def self * k = Vec(self.x * k, self.y * k)
    def self @ (other: Vec) -> float = self.x * other.x + self.y * other.y

Vec(1, 2) + -Vec(3, 4) |> print
```

**Python:**
```coconut_python
import collections

class Vec(collections.namedtuple("Vec", "x y")):
    def __add__(self, other):
        return Vec(self.x + other.x, self.y + other.y)
    def __neg__(self):
        return Vec(-self.x, -self.y)
    def __mul__(self, k):
        return Vec(self.x * k, self.y * k)
    def __matmul__(self, other: Vec) -> float:
        return self.x * other.x + self.y * other.y

print(Vec(1, 2) + -Vec(3, 4))
```

### None Coalescing

Coconut provides `??` as a `None`-coalescing operator, similar to the `??` null-coalescing operator in C# and Swift. Additionally, Coconut implements all of the `None`-aware operators proposed in [PEP 505](https://peps.python.org/pep-0505/).

Coconut's `??` operator evaluates to its left operand if that operand is not `None`, otherwise its right operand. The expression `foo ?? bar` evaluates to `foo` as long as it isn't `None`, and to `bar` if it is. The `None`-coalescing operator is short-circuiting, such that if the left operand is not `None`, the right operand won't be evaluated. This allows the right operand to be a potentially expensive operation without incurring any unnecessary cost.

The `None`-coalescing operator has a precedence directly below [infix function calls](#infix-functions) and above [composition pipes](#function-composition) (see the [precedence table](#precedence)), and is left-associative.

_Note: Python 3.16 is adding `??` ([PEP 824](https://peps.python.org/pep-0824/)) with a much lower precedence: below `or` (and above `x if c else y`). Coconut v4 will follow Python, so code that mixes an unparenthesized `??` with function composition pipes, pipes, comparisons, `not`, `and`, or `or` will group differently then (e.g. `a ?? b == c` will mean `a ?? (b == c)` rather than `(a ?? b) == c`). Coconut warns about such code (and `--strict` makes it an error), so that you can add parentheses, e.g. `(a ?? b) == c`, which mean the same thing either way, or have [`coconut --format`](#formatting) add them for you._

##### Example

**Coconut:**
```coconut
could_be_none() ?? calculate_default_value()
```

**Python:**
```coconut_python
result if (result := could_be_none()) is not None else calculate_default_value()
```

#### Coalescing Assignment Operator

The in-place assignment operator is `??=`, which allows conditionally setting a variable if it is currently `None`. If the variable isn't `None`, nothing is assigned. Assigning to an attribute or item with `??=` evaluates the object (and the index) only once, so `get_obj().attr ??= x` calls `get_obj()` once.

```coconut
foo = 1
bar = None
foo ??= 10  # foo is still 1
bar ??= 10  # bar is now 10
```

As described with the standard `??` operator, the `None`-coalescing assignment operator will not evaluate the right hand side unless the left hand side is `None`.

```coconut
baz = 0
baz ??= expensive_task()  # right hand side isn't evaluated
```

_Note: Python 3.16 is only adding `??`, not `??=`, which the Python Steering Council left out of [PEP 824](https://peps.python.org/pep-0824/)._

#### Other None-Aware Operators

Coconut also allows a single `?` before attribute access, function calling, partial application, and (iterator) indexing to short-circuit the rest of the evaluation if everything so far evaluates to `None`. This is sometimes known as a "safe navigation" operator.

When using a `None`-aware operator for member access, either for a method or an attribute, the syntax is `obj?.method()` or `obj?.attr` respectively. `obj?.attr` is equivalent to `obj.attr if obj is not None else obj`. This does not prevent an `AttributeError` if `attr` is not an attribute or method of `obj`.

The `None`-aware indexing operator is used identically to normal indexing, using `?[]` instead of `[]`. `seq?[index]` is equivalent to the expression `seq[index] if seq is not None else seq`. Using this operator will not prevent an `IndexError` if `index` is outside the bounds of `seq`.

Coconut also supports None-aware [pipe operators](#pipes) and [function composition pipes](#function-composition).

As in [PEP 823](https://peps.python.org/pep-0823/), an expression with a `None`-aware `?` in it can't be assigned to or deleted (so `obj?.attr = x` is a syntax error).

Coconut evaluates everything before a `None`-aware operator only once. Where it can, it does this without a new scope: on `--target 3.8` and higher, using an assignment expression with a temporary variable, so the rest of the expression can use class-level names (e.g. in a class body) and contain `await`, `yield`, and `:=`, and type checkers see precise types. In places Python doesn't allow assignment expressions (comprehension iterables, comprehensions directly in class bodies, and type annotations), a `None`-aware operator on anything other than a plain name is compiled to a lambda instead, so the rest of the expression can't use class-level names, and Coconut gives a syntax error if it contains `await`, `yield`, or `:=`. On lower targets, that's also true in any lambda or comprehension. Elsewhere on lower targets, the rest of the expression can still use anything other than `:=` (which needs `--target 3.8` anyway), but where that isn't possible in a lambda (in class bodies, and with `await`, `yield`, or `super()`), type checkers don't see the type of what's before the operator.

##### Example

**Coconut:**
```coconut
could_be_none?.attr     # attribute access
could_be_none?(arg)     # function calling
could_be_none?.method() # method calling
could_be_none?$(arg)    # partial application
could_be_none()?[0]     # indexing
could_be_none()?.attr[index].method()
```

**Python:**
```coconut_python
import functools
None if could_be_none is None else could_be_none.attr
None if could_be_none is None else could_be_none(arg)
None if could_be_none is None else could_be_none.method()
None if could_be_none is None else functools.partial(could_be_none, arg)
None if (result := could_be_none()) is None else result[0]
None if (result := could_be_none()) is None else result.attr[index].method()
```

### Protocol Intersection

Coconut uses the `&:` operator to indicate protocol intersection. That is, for two [`typing.Protocol`s](https://docs.python.org/3/library/typing.html#typing.Protocol) `Protocol1` and `Protocol2`, `Protocol1 &: Protocol2` is equivalent to a `Protocol` that combines the requirements of both `Protocol1` and `Protocol2`.

The recommended way to use Coconut's protocol intersection operator is in combination with Coconut's [operator `Protocol`s](#supported-protocols). Note, however, that while `&:` will work anywhere, operator `Protocol`s on their own will only work inside type annotations, [`type` statements](#enhanced-type-annotation), and [type expressions](#type-expressions) (which means, for example, you'll need to do `type HasAdd = (+)` instead of just `HasAdd = (+)`). As part of an `&:`, they work anywhere too, as in `isinstance(x, (+) &: (*))`, but Coconut will warn about that (or, with [`--strict`](#strict-mode), raise an error) and suggest a type expression (`isinstance(x, :type (+) &: (*))`) or a `type` statement (`type Arith = (+) &: (*)`) instead, except for an entire base class, as in `class Vec((+) &: (*))`, which can't be either of those.

As with anything else in a type annotation or `type` statement, the protocols can be defined after it or only be imported for type checkers, in an `if TYPE_CHECKING:` block (in which cases what it evaluates to is a type alias for the intersection rather than the intersection itself), but Pyright will still report using one with `&:` before it's defined as an error.

Though Python doesn't let a class inherit from a type alias, which is what `&:` needs, a name defined in a `type` statement can be used with `&:` too, as in `type HasAdd = (+)` followed by `HasAdd &: X`, but only if the `type` statement is before it, at the top level of the same file, and doesn't have any type parameters.

Each `&:` makes a `Protocol` of its own, which usually makes no difference, since type checkers compare protocols by what's in them. Pyright does need the types of mutable attributes to be exactly the same, however, so for an attribute of a `Protocol` and of a class that implements it, define the type once in a `type` statement (e.g. `type CanAddAndSub = (+) &: (-)`) and use that for both.

If all of the protocols are [`@runtime_checkable`](https://docs.python.org/3/library/typing.html#typing.runtime_checkable), so is their intersection, as in `isinstance(obj, Protocol1 &: Protocol2)`. That includes [most of Coconut's operator `Protocol`s](#supported-protocols), as in `isinstance(obj, :type (+) &: (*))`. Type checkers always let you use an intersection with `isinstance`, but if any of the protocols isn't runtime-checkable, that can raise a `TypeError`.

See Coconut's [enhanced type annotation](#enhanced-type-annotation) for more information on how Coconut handles type annotations more generally.

##### Example

**Coconut:**
```coconut
from typing import Protocol

class X(Protocol):
    x: str

class Y(Protocol):
    y: str

def foo(xy: X &: Y) -> None:
    print(xy.x, xy.y)

type CanAddAndSub = (+) &: (-)
```

**Python:**
```coconut_python
from typing import Protocol, TypeVar, Generic

class X(Protocol):
    x: str

class Y(Protocol):
    y: str

class XY(X, Y, Protocol):
    pass

def foo(xy: XY) -> None:
    print(xy.x, xy.y)

T = TypeVar("T", infer_variance=True)
U = TypeVar("U", infer_variance=True)
V = TypeVar("V", infer_variance=True)

class CanAddAndSub(Protocol, Generic[T, U, V]):
    def __add__(self: T, other: U) -> V:
        raise NotImplementedError
    def __sub__(self: T, other: U) -> V:
        raise NotImplementedError
    def __neg__(self: T) -> V:
        raise NotImplementedError
```

### Unicode Alternatives

Coconut supports Unicode alternatives to many different operator symbols. The Unicode alternatives are relatively straightforward, and chosen to reflect the look and/or meaning of the original symbol.

_Note: these are only the default, built-in unicode operators. Coconut supports [custom operator definition](#custom-operators) to define your own._

##### Full List

```
⇒ (\u21d2)                 => "=>"
→ (\u2192)                  => "->"
× (\xd7)                    => "*" (only multiplication)
↑ (\u2191)                  => "**" (only exponentiation)
÷ (\xf7)                    => "/" (only division)
÷/ (\xf7/)                  => "//"
⁻ (\u207b)                  => "-" (only negation)
≠ (\u2260) or ¬= (\xac=)    => "!="
≤ (\u2264) or ⊆ (\u2286)    => "<="
≥ (\u2265) or ⊇ (\u2287)    => ">="
⊊ (\u228a)                  => "<"
⊋ (\u228b)                  => ">"
∩ (\u2229)                  => "&"
∪ (\u222a)                  => "|"
« (\xab)                    => "<<"
» (\xbb)                    => ">>"
… (\u2026)                  => "..."
λ (\u03bb)                  => "lambda"
↦ (\u21a6)                 => "|>"
↤ (\u21a4)                 => "<|"
*↦ (*\u21a6)               => "|*>"
↤* (\u21a4*)               => "<*|"
**↦ (**\u21a6)             => "|**>"
↤** (\u21a4**)             => "<**|"
?↦ (?\u21a6)               => "|?>"
↤? (\u21a4?)               => "<?|"
?*↦ (?*\u21a6)             => "|?*>"
↤*? (\u21a4*?)             => "<*?|"
?**↦ (?**\u21a6)           => "|?**>"
↤**? (\u21a4**?)           => "<**?|"
∘ (\u2218)                  => ".."
∘> (\u2218>)                => "..>"
<∘ (<\u2218)                => "<.."
∘*> (\u2218*>)              => "..*>"
<*∘ (<*\u2218)              => "<*.."
∘**> (\u2218**>)            => "..**>"
<**∘ (<**\u2218)            => "<**.."
∘?> (\u2218?>)              => "..?>"
<?∘ (<?\u2218)              => "<?.."
∘?*> (\u2218?*>)            => "..?*>"
<*?∘ (<*?\u2218)            => "<*?.."
∘?**> (\u2218?**>)          => "..?**>"
<**?∘ (<**?\u2218)          => "<**?.."
⏨ (\u23e8)                  => "e" (in scientific notation)
```


## Keywords

```{contents}
---
local:
depth: 1
---
```

### `match`

Coconut provides fully-featured, functional pattern-matching through its `match` statements. Coconut `match` syntax is a strict superset of [Python's `match` syntax](https://peps.python.org/pep-0636/).

_Note: In describing Coconut's pattern-matching syntax, this section focuses on `match` statements, but Coconut's pattern-matching can also be used in many other places, such as [pattern-matching function definition](#pattern-matching-functions), [`case` statements](#case), [destructuring assignment](#destructuring-assignment), [`match data`](#match-data), [`match for`](#match-for), [`match with`](#match-with), [match comprehensions](#match-comprehensions), and [`matches` tests](#matches) (`x matches <pattern>`, which just checks whether `x` matches the pattern)._

##### Overview

Match statements follow the basic syntax `match <pattern> in <value>`. The match statement will attempt to match the value against the pattern, and if successful, bind any variables in the pattern to whatever is in the same position in the value, and execute the code below the match statement.

Match statements also support, in their basic syntax, an `if <cond>` that will check the condition after executing the match before executing the code below, and an `else` statement afterwards that will only be executed if the `match` statement is not.

All pattern-matching in Coconut is atomic, such that no assignments will be executed unless the whole match succeeds. An `if <cond>` guard isn't part of the match, though, so if the pattern matches and only the guard fails, the names in the pattern stay assigned, as in Python. (The one exception is that, unless the [target](#allowable-targets) is a version of Python 3, a name that didn't exist before a match that fails might exist after it if an expression in the pattern uses it.)

##### Syntax Specification

Coconut match statement syntax is
```coconut
match <pattern> [not] in <value> [if <cond>]:
    <body>
[else:
    <body>]
```
where `<value>` is the item to match against, `<cond>` is an optional additional check, and `<body>` is simply code that is executed if the header above it succeeds. `<pattern>` follows its own, special syntax, defined roughly as below. In the syntax specification below, brackets denote optional syntax and parentheses followed by a `*` denote that the syntax may appear zero or more times.

```coconut
pattern ::= and_pattern ("or" and_pattern)*  # match any

and_pattern ::= as_pattern ("and" as_pattern)*  # match all

as_pattern ::= not_pattern ("as" name)*  # explicit binding

not_pattern ::= "not"* infix_pattern  # match if the pattern doesn't

infix_pattern ::= bar_or_pattern ("`" EXPR "`" [EXPR])*  # infix check

bar_or_pattern ::= pattern ("|" pattern)*  # match any

capture ::= NAME | "(" pattern ")"  # matches a part of a sequence, iterable, or string (only
                                    #  NAMEs are allowed if there's more than one search split)

key ::= (                        # a key of a dictionary or an item of a set
    "None" | "True" | "False"        # constants
    | NUMBER                         # numbers
    | STRING                         # strings
    | "==" EXPR                      # equality check
    | DOTTED_NAME                    # implicit equality check (disabled in destructuring assignment)
    | "(" key ")"                    # parentheses
    | "(" [key "," [keys]] ")"       # tuples
)

base_pattern ::= (
    "(" pattern ")"                  # parentheses
    | "None" | "True" | "False"      # constants
    | NUMBER                         # numbers
    | STRING                         # strings
    | ["as"] NAME                    # variable binding
    | "==" EXPR                      # equality check
    | "is" EXPR                      # identity check
    | DOTTED_NAME                    # implicit equality check (disabled in destructuring assignment)
    | NAME "(" patterns ")"          # classes or data types
    | "data" NAME "(" patterns ")"   # data types
    | "class" NAME "(" patterns ")"  # classes
    | "(" name "=" pattern ... ")"   # anonymous named tuples
    | "{" [key ":" pattern ...]      # dictionaries
        ["," "**" (NAME | "{}")] "}"
    | ["s" | "f" | "m"] "{"
        keys
        ["," ("*_" | "*()")]
      "}"                            # sets
    | "`" EXPR "`" [EXPR]            # infix check with nothing before it
    | (EXPR) -> pattern              # view patterns
    | "(" patterns ")"               # sequences can be in tuple form
    | "[" patterns "]"               #  or in list form
    | "(|" patterns "|)"             # lazy lists
    | ("(" | "[" | "(|")             # star splits
        [patterns ","]
        "*" pattern
        ("," patterns "," "*" pattern)*  # search splits
        ["," patterns]
      (")" | "]" | "|)")
    | [(                             # sequence splits
        "(" patterns ")"
        | "[" patterns "]"
      ) "+"] capture ("+" (          # search splits
        "(" patterns ")"                 # all of these must be the
        | "[" patterns "]"               #  same construct
      ) "+" capture)* ["+" (
        "(" patterns ")"
        | "[" patterns "]"
      )]
    | [(                             # iterable splits
        "(" patterns ")"
        | "[" patterns "]"
        | "(|" patterns "|)"
      ) "::"] capture ("::" (        # search splits
        "(" patterns ")"
        | "[" patterns "]"
        | "(|" patterns "|)"
      ) "::" capture)* ["::" (
        "(" patterns ")"
        | "[" patterns "]"
        | "(|" patterns "|)"
      )]
    | [STRING "+"] capture           # complex string matching
        ("+" STRING "+" capture)*    # search splits
        ["+" STRING]
)
```
Anything that's a pattern, a key, or (in a sequence, iterable, or string split) a sequence, lazy list, or string can have parentheses around it.

##### Semantics Specification

`match` statements will take their pattern and attempt to "match" against it, performing the checks and deconstructions on the arguments as specified by the pattern. The different constructs that can be specified in a pattern, and their function, are:
- Variable Bindings:
  - Implicit Bindings (`<var>`): will match to anything, and will be bound to whatever they match to, with some exceptions:
    * If the same variable is used multiple times, a check will be performed that each use matches to the same value.
    * If the variable name `_` is used, nothing will be bound and everything will always match to it (`_` is Coconut's "wildcard").
  - Explicit Bindings (`<pattern> as <var>`): will bind `<var>` to `<pattern>`. Since `as` binds more tightly than `or`, `A() or B() as x` only binds `x` if `B()` is what matches; to bind it either way, use `(A() or B()) as x`.
  - Or patterns (`<pattern> or <pattern>` and `<pattern> | <pattern>`) only bind the variables of the alternative that matches, so every alternative should bind any variables that are used afterwards. Coconut warns about guards and bodies that always use a variable that some alternatives don't bind (or, with `--strict`, raises an error), unless it could already have a value from before the match (see [`--strict`](#strict-mode)).
  - `not` patterns don't bind anything outside of themselves (see below).
  - Expressions in patterns (such as in equality checks, infix checks, and view patterns) can use any variables that the pattern has already bound. For example, `(x, ==x)` will match any two equal items, and `(x, y, ==(x + y))` will match any two items followed by their sum. As in Python, however, class names and dotted names that aren't in an expression (e.g. `x.y` rather than `==x.y`) refer to what they did before the match. So does any name that the pattern only binds later: in `match def f(==n, n)`, for example, `==n` checks for the `n` from outside of the function (and Coconut [warns](#strict-mode) if there isn't one).
- Basic Checks:
  - Constants, Numbers, and Strings: will only match to the same constant, number, or string in the same position in the arguments.
  - Equality Checks (`==<expr>`): will check that whatever is in that position is `==` to the expression `<expr>`.
  - Identity Checks (`is <expr>`): will check that whatever is in that position `is` the expression `<expr>`.
- Arbitrary Function Patterns:
  - Infix Checks (`` <pattern> `<op>` <expr> ``): will check that the operator `<op>$(?, <expr>)` returns a truthy value when called on whatever is in that position, then matches `<pattern>`. For example, `` x `isinstance` int `` will check that whatever is in that position `isinstance$(?, int)` and bind it to `x`. If `<expr>` is not given, will simply check `<op>` directly rather than `<op>$(<expr>)`, where `<op>` can be an [operator function or section](#operator-functions), which doesn't need parentheses in the backticks, as in `` n `>` 0 `` or `` n `. > 0` ``. If `<pattern>` is not given, only the check is done, as in `` `. > 0` ``, `` `>` 0 ``, or `` `isinstance` int ``. Unlike a guard, an infix check is part of the pattern, so a search split looks for something that it's true for: `` [*_, x `. > 2`, *_] `` matches any sequence with an item greater than `2`, and binds `x` to the first one. Additionally, `` `<op>` `` can instead be a [custom operator](#custom-operators) (in that case, no backticks should be used).
  - View Patterns (`(<expression>) -> <pattern>`): calls `<expression>` on the item being matched and matches the result to `<pattern>`. The match fails if a [`MatchError`](#matcherror) is raised, but any other exception is raised as usual. For the match to fail for those too, use [`safe_call`](#safe_call), as in `(safe_call$(int) -> Expected(n)) + "px"`, which matches `"12px"` with `n = 12`, but doesn't match `"1em"` or `"apx"` (while `(int -> n) + "px"` raises a `ValueError` for `"apx"`). `<expression>` may be unparenthesized only when it is a single atom.
- Not Patterns (`not <pattern>`): will match whatever `<pattern>` doesn't match, as in `case not None:`, `[_, not 0, *_]`, or `Config(port=not None as port)`.
  - The precedence is the same as in expressions, so `not A() | B()` is `not (A() | B())`, `not A() or B()` is `(not A()) or B()`, and `not A() as x` is `(not A()) as x`, which binds `x` to whatever isn't an `A`.
  - What `<pattern>` binds can be used inside of it, but not outside of it, since there's nothing to bind when a `not` pattern matches. So, as in the pattern of a [`matches`](#matches) test, the names that it binds have to start with `_`: `not [_, _]` matches anything but a pair, and `not [_a, ==_a]` matches anything but a pair of equal items. Coconut warns about any other names (or, with [`--strict`](#strict-mode), raises an error). A name that the rest of the pattern has already bound isn't bound by the `not` pattern, so it can have any name: `(n, not n)` matches any two items that aren't equal, the opposite of `(n, n)`.
  - Since a bare name matches anything, `not x` and `not _` never match, which Coconut warns about too (use `not ==x` to check that something isn't equal to `x`, or `not x()` to check that it isn't an instance of it).
  - Where the `not` is makes a big difference in a search split: `[*_, not 0, *_]` matches any sequence with an item that isn't `0`, while `not [*_, 0, *_]` matches anything that isn't a sequence with a `0` in it (so also anything that isn't a sequence at all).
- Class and Data Type Matching:
  - Classes or Data Types (`<name>(<args>)`): will match as a data type if given [a Coconut `data` type](#data) (or a tuple of Coconut data types) and a class otherwise. Since a data type pattern matches the data type's fields, an empty pattern like `Const()` never matches a `Const` data type with required fields; Coconut warns about that (or, with `--strict`, raises an error), since `class Const()` or `Const(*_)` is what checks only the type. Likewise, since the fields that a data pattern leaves out have to have their defaults (see `data <name>(<args>)` below), Coconut warns about a pattern like `Pair(a=x)` that leaves out a required field of `data Pair(a, b)`, which never matches; `class Pair(a=x)` (which, as below, only looks at the fields it names), `Pair(a=x, **_)`, and `Pair(a=x, b=_)` match any value of `b`. If all of the fields have defaults, as in `data State(a=1)`, `State()` does match, but only a `State` with the defaults, so Coconut warns about that too: use `class State()` or `State(*_)` to check only the type, or `data State()` to match only the defaults without the warning. It also warns about a pattern that has more positional patterns than the data type has fields, or names a field that it doesn't have, as in `Pair(1, 2, 3)` or `Pair(1, 2, c=3)`, which never match either, unless something in the file could give a `Pair` more fields or attributes, such as a subclass. Coconut can only tell these for `Expected` and data types defined in the same file, but [type checkers](#type-checking) also report patterns with only positional or only keyword arguments (or none) that never match data types from other files, and at runtime, a pattern that leaves out a required field of a data type from another file, or has more positional patterns than it has fields, gives a `CoconutWarning` the first time that it's tried on a value of exactly that type.
  - Data Types (`data <name>(<args>)`): will check that whatever is in that position is of data type `<name>` and will match the attributes to `<args>`. Generally, `data <name>(<args>)` will match any data type that could have been constructed with `makedata(<name>, <args>)`. Includes support for positional arguments, named arguments, default arguments, starred arguments, and double-starred arguments (e.g. `data MyData(x=<some_pattern>, **rest)`, which matches `rest` against a `dict` of all the remaining attributes not matched by the other arguments, allowing those attributes to have any value). Also supports strict attributes by prepending a dot to the attribute name that raises `AttributeError` if the attribute is not present rather than failing the match (e.g. `data MyData(.my_attr=<some_pattern>)`).
  - Classes (`class <name>(<args>)`): does [PEP-634-style class matching](https://peps.python.org/pep-0634/#class-patterns). Thus, positional arguments match the attributes that the class lists in `__match_args__`, and matching an instance of a class that doesn't list enough of them raises a `TypeError`, so match the attributes of a class without a `__match_args__` by name instead (`date(year=2026)`, not `date(2026)`). Also supports strict attribute matching and double-starred arguments (which match against a `dict` of the remaining attributes in `__match_args__`) as above.
  - In all three of these, `<name>` can also be a [type alias](#enhanced-type-annotation), which is the same as using what it stands for. For example, with `type Num = int | float`, `class Num()` matches any `int` or `float` (see [`isinstance`](#isinstance-and-issubclass)).
  - Anonymous Named Tuples (`(<name>=<pattern>, ...)`): checks that the object is a `tuple` of the given length with the given attributes. For matching [anonymous `namedtuple`s](#anonymous-namedtuples).
- Dict Destructuring:
  - Dicts (`{<key>: <value>, ...}`): will match any mapping (`collections.abc.Mapping`) with the given keys and values that match the value patterns, whatever other keys it has, so `{}` matches any mapping. Keys must be constants, equality checks, or tuples of those, as in `{(0, 1): x}` or `{("size", ==n): x}`.
  - Dicts With Rest (`{<pairs>, **<rest>}`): will match a mapping (`collections.abc.Mapping`) containing all the `<pairs>`, and will put a `dict` of everything else into `<rest>`. If `<rest>` is `{}`, will enforce that the mapping is exactly the same length as `<pairs>` (so `{**{}}` only matches an empty mapping).
- Set Destructuring:
  - Sets (`s{<constants>, *_}`): will match a set (`collections.abc.Set`) that contains the given `<constants>`, though it may also contain other items. The `s` prefix and the `*_` are optional. As with the keys of a dictionary, each of the `<constants>` must be a constant, an equality check, or a tuple of those, as in `s{(0, 1), *_}`.
  - Fixed-length Sets (`s{<constants>, *()}`): will match a `set` (`collections.abc.Set`) that contains the given `<constants>`, and nothing else.
  - Frozensets (`f{<constants>}`): will match a `frozenset` (`frozenset`) that contains the given `<constants>`. May use either normal or fixed-length syntax.
  - Multisets (`m{<constants>}`): will match a [`multiset`](#multiset) (`collections.Counter`) that contains at least the given `<constants>`. May use either normal or fixed-length syntax.
- Sequence Destructuring:
  - Lists (`[<patterns>]`), Tuples (`(<patterns>)`): will only match a sequence (`collections.abc.Sequence`) of the same length, and will check the contents against `<patterns>` (Coconut automatically registers `numpy` arrays, `pandas` `Series`, `xarray` `DataArray`s, and `collections.deque` objects as sequences). As in Python, strings (`str`, `bytes`, `bytearray`) are not intended to be matched by sequence patterns ([currently deprecated](#deprecated-sequence-matching-behavior) rather than disallowed).
  - Lazy lists (`(| <patterns> |)`): same as list or tuple matching, but checks for an Iterable (`collections.abc.Iterable`) instead of a Sequence, so it will also match strings, sets, iterators, and other iterables. Lazy lists also support all the star splits below (e.g. `(| <patterns>, *<var> |)`), which bind the starred variables to `list`s.
  - Head-Tail Splits (`<list/tuple> + <capture>` or `(<patterns>, *<var>)`): will match the beginning of the sequence against the `<list/tuple>`/`<patterns>`, then bind the rest to `<capture>`, and make it the type of the construct used (except that, as in Python, a starred `<var>` is always bound to a `list`, even in `(<patterns>, *<var>)`). `<capture>` can be a variable name or a parenthesized match pattern (e.g. `(int -> x)`).
  - Init-Last Splits (`<capture> + <list/tuple>` or `(*<var>, <patterns>)`): exactly the same as head-tail splits, but on the end instead of the beginning of the sequence.
  - Head-Last Splits (`<list/tuple> + <capture> + <list/tuple>` or `(<patterns>, *<var>, <patterns>)`): the combination of a head-tail and an init-last split.
  - Search Splits (`<capture1> + <list/tuple> + <capture2>` or `(*<var1>, <patterns>, *<var2>)`): searches the sequence for a separator (the `<list/tuple>`/`<patterns>`), then matches everything before it against `<capture1>` and everything after it against `<capture2>`.
    * If the separator is in the sequence multiple times, the first place where the whole pattern matches is used. So `_ + [0] + ([x])` matches `[0, 1, 0, 2]` with `x = 2`, `[*x, 0, *x]` matches `[1, 0, 2, 0, 1, 0, 2]` with `x = [1, 0, 2]`, and `([*_, x, *_], ==x)` matches `([1, 2, 3], 2)`. Trying multiple places can take quadratic time, but if the captures are all just different names that aren't used anywhere else in the pattern, the first place always matches, and so finding it only takes linear time.
    * If a search split depends on where another one finds its separator, because they use the same names, as in `([*_, x, *_], [*_, x, *_])` (which matches any two sequences with an item in common), or because it's inside of one of the other one's captures, every combination of places is tried. It's an error if that would need every combination of the places for more than two of them, since that could take much longer.
    * There can also be multiple separators, each with a capture on both sides of it (e.g. `<capture1> + <list/tuple> + <capture2> + <list/tuple> + <capture3>` or `(*<var1>, <patterns>, *<var2>, <patterns>, *<var3>)`). Then, each separator is found at its first occurrence after the one before it, which only takes linear time. So that there can't be a match that this doesn't find, all of the captures have to be just names, and neither they nor any names that the separators bind can be used anywhere else in the pattern. To use other patterns or repeated names, search for one separator at a time instead, which tries every place: for example, `x + "," + (y + "," + x)` matches `"a,b,c,a"` with `x = "a"` and `y = "b,c"`.
    * Guards are only checked once everything else has matched, as in Python, so if a guard fails, no other places are tried (to only find some items, use an infix check, as in `` [*_, x `. > 2`, *_] ``).
  - Head-Last Search Splits (`<list/tuple> + <capture> + <list/tuple> + <capture> + <list/tuple>` or `(<patterns>, *<var>, <patterns>, *<var>, <patterns>)`): the combination of a head-last split and a search split, which searches what's in between the head and the last part.
  - Iterable Splits (`<list/tuple/lazy list> :: <capture> :: <list/tuple/lazy list> :: <capture> :: <list/tuple/lazy list>`): same as other sequence destructuring, but works on any iterable (`collections.abc.Iterable`), including infinite iterators (see [matching iterators](#matching-iterators) for what happens to an iterator that's matched against). Search splits only go through the iterable until they've found a match, and the last `<capture>` is matched against an iterator over the rest of it, while any others are matched against `list`s. If there's a `<list/tuple/lazy list>` at the end, however, the whole iterable has to be gone through, and every `<capture>` is matched against a `tuple`.
  - Complex String Matching (`<string> + <capture> + <string> + <capture> + <string>`): string matching supports the same destructuring options as above, including search splits (e.g. `year + "-" + month + "-" + day`) and parenthesized captures (e.g. `(int -> n) + "px"`). F-strings in a string pattern can use names that were bound before the string pattern, but not ones that are bound by it.

The parts of a pattern are matched from left to right, and code in a pattern (a view pattern's function, an infix check, or an equality or identity check for more than just a name) only runs once what's before it has matched. For example, `[int(n), ==(n + 1)]` never tries to add `1` to something that isn't an `int`. Or patterns and search splits, however, can be matched after the parts that come after them, and in a different order than they're written in. For [pattern-matching functions](#pattern-matching-functions), whether there are any unexpected keyword arguments is only checked at the end.

If there's any way for a whole pattern to match, one is always found. If there are several, each or pattern uses its first alternative, and each search split its first place, that the whole pattern matches with, unless that depends on what another or pattern or search split in it uses, in which case it's unspecified which way for the whole pattern to match is used.

###### Matching Iterators

Lazy lists and iterable splits take the items that they look at from what they're matched against, which something that can only be iterated over once, such as a generator (or a `map` or `::` chain with a generator in it), then no longer has. Within a match, that never makes a difference: every case, every side of an `or` or `and` pattern, and every guard sees all of the items of each iterator, including any that's inside of what's being matched, no matter what the patterns before it looked at. So, for example, it doesn't matter which case comes first in
```coconut
case def total:
    case ((||), acc) = acc
    case ([x] :: rest, acc) = total(rest, acc + x)
```
No items are ever taken that the patterns don't need, and once a case has matched, nothing keeps any of them other than the names that it binds, so `total` can go through an iterator of any length.

A name that a pattern binds to an iterator, as in `case [x] :: _ as xs`, also gets all of its items, or, after a `::`, all that are left. Everything else that has the iterator doesn't get back any items that the patterns took, so:
- To use what was matched after the match, or in the `else` of a `match` statement, use Coconut's [`reiterable`](#reiterable) built-in (as in `xs = reiterable(xs)` before the match), or a name that the pattern binds.
- If a name gets bound to something that an iterator is in, like `pair` in `case (([x] :: _, y) as pair)`, the iterator that's in it won't have those items anymore.
- What a guard takes from an iterator, as in `case [x] :: rest if sum(rest) > x`, is gone if the guard is true, but not for the cases after it if it's false.
- What a guard or the function of a [view pattern](#match) takes from an iterator is only given back if something in the match is a lazy list or an iterable split that's matched against the same iterator (otherwise, the match does what it would in Python), and what the function of an infix check takes never is.
- The patterns of an [`addpattern def`](#addpattern-functions) function, unlike the cases of a `case def`, are matched separately. All of them still see all of the items of any argument that's an iterator, but they don't get back what an earlier pattern took from an iterator that's inside of an argument, or what one without any lazy lists or iterable splits took in its guard.

###### Deprecated Sequence Matching Behavior

For consistency with [Python's pattern-matching](https://peps.python.org/pep-0634/#sequence-patterns), sequence patterns are intended to only match non-string sequences. For backwards compatibility, however, Coconut currently still accepts some matches that Python would reject:
- list and tuple patterns (`[<patterns>]`, `(<patterns>)`, and `+` sequence splits) also match strings (`str`, `bytes`, and `bytearray`), and
- star splits (`[<patterns>, *<var>]`, `(<patterns>, *<var>)`) and unparenthesized tuple patterns (`match a, b in ...`, `case a, *b:`) match any iterable, not just sequences.

Whenever a match succeeds only because of this behavior, Coconut will issue a [`CoconutWarning`](#coconutwarning) naming the pattern. In Coconut v4, these matches will instead fail, as they do in Python. To keep the current behavior, rewrite such patterns as:
- **any iterable:** lazy list patterns, such as `(| x, y |)` or `(| x, *xs |)`, or iterable splits, such as `[x] :: xs` (which consume only as much of the iterable as they need);
- **strings:** string patterns, such as `"prefix" + rest` or `a + "," + b`, or a view pattern that converts the string first, such as `(tuple) -> (a, b)`.

Type checkers (e.g. with `--pyright` or `--mypy`) report list and tuple patterns for a value whose type only allows strings (e.g. `str`, `bytes`, or `Literal["a", "b"]`, but not `Any` or `str | list[str]`), since such a pattern will never match in v4, and until then the `rest` of a string matched by `[c] + rest` is a list rather than a string, so it won't match `""`. To take a string apart one character at a time, use `s[0]` and `s[1:]` after a `case "":` instead. Patterns inside of another pattern, such as in `Token([c] + rest)`, are only checked if the whole pattern captures any names and it's being compiled for Python 3.10 or later. Not everything that such a pattern could be matched against is checked: for example, a [`case def`](#case-functions) with several `type(...)` signatures or a pattern in a comprehension isn't.

Coconut also shows a warning (an error with [`--strict`](#strict-mode)) when compiling a `case` for strings, dictionaries, or sets that comes after one whose sequence pattern takes some of them, as in
```coconut
match value:
    case [first, *rest]:  # also matches "abc" and {"a": 1} until Coconut v4
        ...
    case str() | {"a": _}:
        ...
```
where putting the second `case` first means the same thing in Python and every version of Coconut.

To find every such match in your code, turn the warnings shown when it runs into errors with `warnings.simplefilter("error", CoconutWarning)`. Plain Python unpacking assignment, like `a, *b = "abc"`, is not affected, since [normal assignment takes precedence over destructuring assignment](#destructuring-assignment).

When checking whether or not an object can be matched against in a particular fashion, Coconut makes use of Python's abstract base classes. Therefore, to ensure proper matching for a custom object, it's recommended to register it with the proper abstract base classes.

##### Examples

**Coconut:**
```coconut
def factorial(value):
    match 0 in value:
        return 1
    else: match n `isinstance` int in value if n > 0:  # Coconut allows nesting of statements on the same line
        return n * factorial(n-1)
    else:
        raise TypeError("invalid argument to factorial of: "+repr(value))

3 |> factorial |> print
```
_Showcases `else` statements, which work much like `else` statements in Python: the code under an `else` statement is only executed if the corresponding match fails._

```coconut
data point(x, y):
    def transform(self, other):
        match point(x, y) in other:
            return point(self.x + x, self.y + y)
        else:
            raise TypeError("arg to transform must be a point")

point(1,2) |> point(3,4).transform |> print
point(1,2) |> (==)$(point(1,2)) |> print
```
_Showcases matching to data types and the default equality operator. Values defined by the user with the `data` statement can be matched against and their contents accessed by specifically referencing arguments to the data type's constructor._

```coconut
data Tree
data Empty() from Tree
data Leaf(n) from Tree
data Node(l, r) from Tree

case def depth:
    case(Tree()) = 0
    case(Tree(n)) = 1
    case(Tree(l, r)) = 1 + max(depth(l), depth(r))

Empty() |> depth |> print
Leaf(5) |> depth |> print
Node(Leaf(2), Node(Empty(), Leaf(3))) |> depth |> print
```
_Showcases how the combination of data types and match statements can be used to powerful effect to replicate the usage of algebraic data types in other functional programming languages. Note that for `Tree` to be used for each case rather than `Empty`/`Leaf`/`Node`, `Tree` needs to be a `data` type to ensure that [`data` matching rather than `class` matching](#semantics-specification) is performed. For a version that type checkers understand, see [`union`](#union)._

```coconut
def duplicate_first([x] + xs as l) =
    [x] + l

[1,2,3] |> duplicate_first |> print
```
_Showcases head-tail splitting, one of the most common uses of pattern-matching, where a `+ <var>` (or `:: <var>` for any iterable) at the end of a list or tuple literal can be used to match the rest of the sequence._

```coconut
case def sieve:
    case((||)) = []
    case([head] :: tail) =
        [head] :: sieve(n for n in tail if n % head)
```
_Showcases how to match against iterators. Checking for the empty iterator (`(||)`) first is fine, since every case sees [all of the iterator's items](#matching-iterators)._

```coconut
def odd_primes(p=3) =
    (p,) :: filter(=> _ % p != 0, odd_primes(p + 2))

def primes() =
    (2,) :: odd_primes()

case def twin_primes:
    case(_ :: [p, (.-2) -> p] :: ps) =
        [(p, p+2)] :: twin_primes([p + 2] :: ps)
    case() =
        twin_primes(primes())

twin_primes()$[:5] |> list |> print
```
_Showcases the use of an iterable search pattern and a view pattern to construct an iterator of all twin primes._

```coconut
case def parse_date:
    case(year + "-" + month + "-" + day) = (int(year), int(month), int(day))
    case(month + "/" + day + "/" + year) = (int(year), int(month), int(day))

"2026-12-22" |> parse_date |> print
"12/22/2026" |> parse_date |> print

def first_in_common([*_, x, *_], [*_, x, *_]) = x

first_in_common([1, 2, 3, 4], [6, 4, 3]) |> print

def split_at_first_over(limit, [*before, x `. > limit`, *after]) = (before, x, after)

split_at_first_over(2, [1, 2, 5, 3]) |> print
```
_Showcases the use of search patterns with multiple separators to split up strings, of search patterns with a repeated name to find an item that's in two lists, and of a search pattern with an infix check to find the first item that something is true for._

```coconut
has_nonzero = (. matches [*_, not 0, *_])
has_no_zeros = (. matches not [*_, 0, *_])

[[0, 0], [0, 5], [3, 4], []] |> map$(has_nonzero) |> list |> print   # [False, True, True, False]
[[0, 0], [0, 5], [3, 4], []] |> map$(has_no_zeros) |> list |> print  # [False, False, True, True]

def first_nonzero([*_, not 0 as n, *_]) = n

first_nonzero([0, 5, 3]) |> print
```
_Showcases the difference between `[*_, not 0, *_]`, which matches a sequence with some item that isn't `0`, and `not [*_, 0, *_]`, which matches anything without a `0` in it._

**Python:**
_Can't be done without a long series of checks for each `match` statement. See the compiled code for the Python syntax._

### `case`

A `case` block matches one value against several patterns, and runs the body of the first one that matches. The patterns are tried in order, so more general patterns should be put below more specific ones.

Coconut's `case` blocks are Python 3.10's [`match` statements](https://peps.python.org/pep-0634/), extended to support everything that Coconut adds to [patterns](#match), and made to work on all Python versions, not just 3.10+.

The syntax for case blocks is
```coconut
match <value>:
    case <pattern> [if <cond>]:
        <body>
    case <pattern> [if <cond>]:
        <body>
    ...
[else:
    <body>]
```
where `<pattern>` is any [`match` pattern](#match), `<value>` is the item to match against, `<cond>` is an optional additional check, and `<body>` is simply code that is executed if the header above it succeeds. Unlike in a [`match` statement](#match) with only one pattern, there's no `in <value>` after each pattern, since `match <value>:` gives the value for all of them. If no `else` is present and no pattern matches, then the block is simply skipped over, as with [`match` statements](#match) (though unlike [destructuring assignments](#destructuring-assignment) and [`match` expressions](#match-expressions)). A final `case _:`, as in Python, does exactly what an `else` does (the two compile to the same code), and a final case that just binds a name, such as `case other:` (or `case _ as other:`), compiles to an `else` that first binds that name to `<value>`.

To compute a value by pattern-matching (e.g. to assign or return it), use a [`match` expression](#match-expressions) instead. To just check whether a value matches a pattern, use [`matches`](#matches).

_Deprecated: Additionally, `cases` or `case` can be used as the top-level keyword instead of `match`, and in such a block `match` is used for each case rather than `case`._

##### Exhaustiveness Checking

Coconut can't know the types of the values being matched against, but type checkers can, so for each `match` block (including each [`match` expression](#match-expressions)), Coconut also generates code that only type checkers ever see, checking that the cases handle everything they need to. Nothing about this changes what the code does at runtime: the checks only produce type errors, which are reported by [MyPy](#mypy-integration) or Pyright (e.g. through `--mypy`, `--pyright`, or the [language server](#language-server)), pointing at the line of the `match`.

Coconut checks for one of two things, depending on the match:
- **Every match on a [`union`](#union) must handle all of its variants.** If some variant could get through a `match` block (or a [`case def`](#case-functions), for each of its `type(...)` signatures) without being handled by any case, that's a type error, e.g. `not every union variant is handled (unhandled: Square)` for a match on a `Shape` that's missing a `Square` case. (A case that handles a nested `union`, as in `case Op():`, handles all of its variants.) Matches on any other type (e.g. a match on an `int | str` that only handles `int`) are unaffected, since Python allows partial matches.
- **Some matches must be total, meaning they must handle every possible value of the type being matched**, such that anything that gets through unhandled is a type error. That applies to:
  - `match` blocks whose last case is `case _: assert_never(<value>)` or `case <name>: assert_never(<name>)` (`case _ = assert_never(<value>)` or `case <name> = assert_never(<name>)` in a [`match` expression](#match-expressions)), or whose `else` is just `assert_never(<value>)`, which is Python's standard way of asking for a total match (`from typing import assert_never` works on every target, since Coconut imports it from `typing_extensions` before Python 3.11); and
  - in [`--pure`](#pure-mode) mode, every `match` block and every `case def` (but not one-line `match <pattern> in <value>:` statements or destructuring assignments, which are partial by design).

A value (or a field of one) whose type is `Any` never counts as unhandled, since a type checker can't tell what it could be. Neither does an instance of a class that inherits from something that type checkers don't know anything about, such as a class from a library without type annotations (and if it's generic, Pyright might not report other variants of the same `union` that are left unhandled either). For MyPy, an [`Expected`](#expected) with a result of `None` never counts as unhandled either.

A case only counts as handling a value when its pattern is guaranteed to match it, so:
- cases with an `if <cond>` guard don't count as handling anything, since the guard might fail;
- data patterns that leave out some of a `data` type's fields (such as `case Rect(w):` for `data Rect(w, h=1)`) don't count as handling that type, since they only match when the fields they leave out have their defaults, unless they end with `*_` or `**_` (for a `data` type defined in another file, this only applies to patterns with nothing but positional arguments, and at most five of them);
- cases that bind the same name more than once (such as `case Node(x, x):`, which only matches when the two values are equal) don't count as handling anything either, for the same reason;
- a `not` pattern handles everything that the pattern after the `not` never matches, so `case not None:` and `case None:` together handle everything, but `case not Point(0, _):` doesn't count as handling any `Point`;
- capture patterns (e.g. `x` or `_`), class and data patterns (including through `|` and `as`), `isinstance` checks, and `None`, `True`, `False`, string, number, and dotted-name constants (e.g. enum members) are all understood, including nested inside of class and data patterns (e.g. `Node(Leaf(_), r)`), wherever the classes are defined;
- patterns nested inside of a class or data pattern are only checked against the types of its class's fields if it's a `data` type without a starred field, while the fields of anything else (e.g. other classes, `NamedTuple`s, dataclasses, or tuples of classes) are seen as `Any`, so no value of theirs counts as unhandled;
- if several class or data patterns each only handle some instances of their class (e.g. `Animal(name="Rex")` and `Dog(age=5)`), then anything that's an instance of more than one of those classes is assumed to be handled (unless they're `data` types defined in the same file, which are assumed not to be base classes of each other), since Coconut can't tell whether those from other files can be;
- sequence patterns that only match one length (e.g. `(a, b)`, `[]`, or `[Circle(_), _]`) are understood too, but only count as handling tuples, since type checkers don't know the length of other sequences; and
- if any case uses a pattern that can't be expressed to a type checker (such as mapping, string, view, iterator, or other sequence patterns, both sequence and class or data patterns for the same value, since data types are sequences too, or a positional pattern in one case and a keyword pattern in another for what could be the same field), Coconut skips the check for that match entirely rather than risk a spurious error (for a [`case def`](#case-functions), just for the calls that such a case could match).

To skip the check for a particular match, add a catch-all case such as `case _: pass`, or put a `# type: ignore` comment on its `match` (or `case def`) line.

The same type-checker-only code also lets type checkers follow what a `match` block does:

- **Code after the `match`.** Type checkers can tell that the code after a `match` block is unreachable when every case of a match that handles everything returns (or raises). So a function like `def f(x: int | str) -> int:` that returns from each of `case int(n):` and `case str(s):` doesn't need a `return` after its `match`.
- **Types of captured names.** The names that a pattern captures get the types that the pattern matches (e.g. `n` is an `int` in `case int(n):`, including in its guard). When compiling for Python 3.10 or later, that's since Coconut also shows type checkers an equivalent Python `match` statement for each pattern (with any parts that Python patterns can't express, such as view patterns, left as wildcards). That includes the names in patterns for strings (`url` is a `str` in `case "GET " + url:`), for the items of any iterable (`rest` is an `Iterator[int]` in `case [x] :: rest:` for an `int$[]`), and that search for something (as in `case [*_, 0, x, *_]:`). The same goes for the patterns in the arguments of [pattern-matching functions](#pattern-matching-functions).
- **When captured names are `Any` instead.** That's the case for the names that a class or data pattern captures when what it matches against isn't a single class (such as a tuple of classes, which `isinstance` accepts but Python's class patterns don't), is a `data` type with a starred field defined in another file (whose positional patterns Python's class patterns match differently), or is a subclass of `tuple` other than a `data` type (such as, for MyPy, a `NamedTuple`) that isn't a built-in type. When compiling for a Python before 3.10, which has no `match` statement to show type checkers, it's also the case for all captured names with MyPy, and for the names bound to the attributes of an object that isn't a `data` type with Pyright. Where a pattern doesn't match, or matches with one of several alternatives that doesn't capture a name that the others do, the name could still be what it was before, so if it might have been bound to something else, its type is `Any` there.
- **MyPy.** MyPy gives a name the type of the first assignment it sees of it, so it also needs [`--use-mypy-types`](#mypy-integration) (which `--mypy` implies) for the types of captured names. With that flag, Coconut first binds the names that a `match` block's cases capture with one Python `match` statement of all of their patterns, as in the equivalent Python. So for MyPy, a name that a match captures with a type incompatible with what it was bound to before (e.g. by an earlier match) is an error, just as it is in Python's `match` statement, unless MyPy is passed `--allow-redefinition`. The names that double-star patterns capture, like `rest` in `{"k": v, **rest}`, are `Any`.
- **Return types.** Pyright can also tell what calls to pattern-matching functions return (e.g. that `def f((str(s), n)) = len(s)` returns an `int`) when compiling for Python 3.5 or later.

Type checkers also narrow the value being matched, just as they do for Python's own `match` statements. In both the guard and the body of `case Circle(r):`, a `shape: Shape` is known to be a `Circle`, and since that case handles every `Circle`, `shape` is known not to be one in the cases after it, in the `else`, and in the code after the match (which also takes into account which cases can get there, and what they assign to `shape`):
```coconut
def describe(shape: Circle | Rect | None) -> str:
    match shape:
        case None:
            return "nothing"
        case Circle(_) if shape.r > 100:   # shape is a Circle
            return "big circle"
        case Rect(_, _):
            shape = Circle(shape.w / 2)    # shape is a Rect
    return f"circle of radius {shape.r}"   # shape is a Circle
```
The same goes for [`match` expressions](#match-expressions), for `match <pattern> in <value>:` and `match <pattern> not in <value>:`, and for destructuring assignments (`shape` is a `Circle` after `Circle(r) = shape`). None of this evaluates the value again, or does anything at all at runtime. In detail:

- **What can be narrowed** is whatever type checkers can narrow: names, attributes (`match self.shape:`), and constant indexes (`match pair[0]:`), except for names that one of the match's patterns binds a new value to. In `match (x, y):`, each of `x` and `y` is narrowed by the patterns for it, which, after `case (None, None):`, includes that `y` can't be `None` in `case (None, _):`.
- **What the patterns narrow it to.** Class, [`data`](#data), `is`, `None`, `True`, `False`, and dotted name (e.g. enum member) patterns narrow the value to exactly what they match, while a literal, sequence, or mapping pattern only tells type checkers that the value isn't `None` (though a literal that an earlier case handled is ruled out in the cases after it). A `not` pattern rules out what the pattern after the `not` always matches, so in the body of `case not None as x:`, neither `x` nor the value being matched can be `None`.
- **Captured names.** Whatever is being matched, even if it's not something that type checkers can narrow (as in `match get_shape():`), what the earlier cases handle is also ruled out for the names that a later case captures, so after a `case None:`, the `other` of a `case other:` is known not to be `None` (and likewise for the items of a tuple, as in `match (get_x(), get_y()):`).
- **Assigned names.** A name that's assigned by every case that the code after the match can be reached from is known to have been assigned there.
- **Very long matches.** In matches with more than about 20 cases that don't return, type checkers may not know what later cases narrow the value to or which names every case assigns.

##### Examples

**Coconut:**
```coconut
def classify_sequence(value):
    out = ""        # unlike with normal matches, only one of the patterns
    match value:     #  will match, and out will only get appended to once
        case ():
            out += "empty"
        case (_,):
            out += "singleton"
        case (x,x):
            out += "duplicate pair of "+str(x)
        case (_,_):
            out += "pair"
        case _ `isinstance` (tuple, list):
            out += "sequence"
    else:
        raise TypeError()
    return out

[] |> classify_sequence |> print
() |> classify_sequence |> print
[1] |> classify_sequence |> print
(1,1) |> classify_sequence |> print
(1,2) |> classify_sequence |> print
(1,1,1) |> classify_sequence |> print
```
_Example of using Coconut's `case` syntax._
```coconut
cases {"a": 1, "b": 2}:
    match {"a": a}:
        pass
    match _:
        assert False
assert a == 1
```
_Example of the deprecated `cases` keyword instead._

**Python:**
_Can't be done without a long series of checks for each `match` statement. See the compiled code for the Python syntax._

### `match` Expressions

Coconut's `match` expressions are [`case` blocks](#case) that evaluate to a value: each case gives a result, and the `match` expression evaluates to the result of the first case that matches. The syntax for a `match` expression is
```coconut
match <value>:
    case <pattern> [if <cond>] = <expr>
    case <pattern> [if <cond>] =
        <stmts>
        <expr>
    case <pattern> [if <cond>] = <expr> where:
        <body>
    ...
[where:
    <body>]
```
where `<pattern>` is any [`match` pattern](#match), `<value>` is the item to match against, `<cond>` is an optional additional check, `<expr>` is the result of the `match` expression if that case is the first to match, and `<body>` defines variables for the case's `<expr>`, or for the whole `match` expression, to use. As with [assignment functions](#assignment-functions), a case's result comes after an `=`, and each case can also have a block body that executes `<stmts>` and then ends in its result `<expr>`. A final `case _ = <expr>` gives the result when no other case matches, and a final case that just binds a name, such as `case other = <expr>`, does the same after binding that name to `<value>`. If there's no such case and no case matches, a [`MatchError`](#matcherror) is raised.

Since its cases give values rather than run statements, only a `match` expression's cases are written with `=`: the cases of a [`match` statement](#case), whose value isn't used, are still written `case <pattern>:` followed by statements (and `case <pattern> = <expr>` in one is a syntax error).

`match` expressions can only be used as an entire value, specifically:
- as the right-hand side of an assignment (`<var> = match <value>:`, where `<var>` can be any assignment target, such as `a, b` or `obj.attr`),
- as the right-hand side of an assignment with a type annotation (`<var>: <type> = match <value>:`, which means the same as for any other value, except that type checkers check the result of each case against `<type>`),
- after `return` (`return match <value>:`),
- as the body of an [assignment function](#assignment-functions) (`def <name>(<args>) = match <value>:`, including [pattern-matching](#pattern-matching-functions) and [`case`](#case-functions) functions), or as the last thing in the block of one, in place of its final `<expr>`, which lets a docstring or other statements come first:
  ```coconut
  def <name>(<args>) =
      """<docstring>"""
      <stmts>
      match <value>:
          case <pattern> = <expr>
          ...
  ```
  (only a `match <value>:` block that is the last thing in the block is a `match` expression; anywhere else in the block, it is a `match` statement as usual), or
- as the result of a case of another `match` expression (`case <pattern> = match <value>:`), or, as in an assignment function, as the last thing in the block of one, in place of its final `<expr>`. Then, if none of the inner `match` expression's cases match, a `MatchError` is raised, rather than the outer one going on to its next case.

Thus, a `match` expression can't be used inside of a larger expression, in the arguments of a function call, or in a lambda (e.g. `1 + match x:` is a syntax error); assign its result to a variable first instead.

A `where:` after the `<expr>` of a case (including one at the end of a block body) means the same as [`where`](#where) after the `<expr>` of an [assignment function](#assignment-functions) or of a case of a [`case` function](#case-functions): once that case has matched, `<body>` is executed, where it can use what the pattern bound, and then `<expr>` is evaluated. Any new variables defined in `<body>` are available _only_ in that `<expr>`, not in the case's pattern or guard, in the `<stmts>` before it, or in the other cases, which can use the same names for something else.

A `where:` on a line of its own right after a `match` expression, at the same indentation as the line that its `match` is on (which, for the result of a case, is the line of that case), means the same as [`where`](#where) after any other statement: `<body>` is executed first, before `<value>` is evaluated, and any new variables defined in it are available _only_ in the `match` expression, including in its patterns, guards, and results. If a case's pattern binds the same name as `<body>` does, the name refers to what the pattern bound in that case, and to the variable from `<body>` in the others.

A `match` expression compiles to a normal `case` block that assigns (or returns) the result in each case, so it has no runtime overhead and type checkers infer its type from the types of the results of its cases, however deeply `match` expressions are nested (unless it's assigned to something with a type annotation, in which case they report each result that doesn't have that type). It also gets the same [exhaustiveness checking](#exhaustiveness-checking) as any other `case` block: a `match` expression on a [`union`](#union) that doesn't handle every variant is a type error, and in [`--pure`](#pure-mode) mode, every `match` expression must be total. A final unguarded catch-all case such as `case _ = <expr>` always makes a `match` expression total.

##### Example

**Coconut:**
```coconut
import math

union Shape:
    data Circle(r: float)
    data Square(side: float)
    data Rect(w: float, h: float)

def area(shape: Shape) -> float = match shape:
    case Circle(r) = math.pi * r**2
    case Square(s) = s**2
    case Rect(w, h) = w * h

def respond(command: str) -> str:
    reply: str = match command.split():
        case ["quit"] | ["exit"] = "Goodbye!"
        case ["say", *words] = " ".join(words)
        case _ = "Unknown command"
    return reply

def describe(x):
    return match x:
        case 0 = "zero"
        case int(n) if n > 0 =
            digits = len(str(n))
            f"a positive number with {digits} digits"
        case _ = "something else"

def shipping(weight, dest) = match dest:
    case "US" = weight * rate
    case ("EU", country) = match country:
        case "France" | "Germany" = weight * rate + near
        case _ = weight * rate + far
where:
    rate = 2
    near, far = 5, 10

def spread(xs) = match xs:
    case [] = 0
    case [*_] = sum(abs(x - mean) for x in xs) / len(xs) where:
        mean = sum(xs) / len(xs)

assert spread([1, 2, 6]) == 2
assert area(Rect(2, 3)) == 6
assert respond("say hello world") == "hello world"
assert describe(123) == "a positive number with 3 digits"
assert shipping(1, "US") == 2
assert shipping(1, ("EU", "France")) == 7
```

**Python:**
```coconut_python
import math

# (with Circle, Square, and Rect defined as classes, Shape as their Union, and MatchError as Coconut's MatchError)

def area(shape: Shape) -> float:
    match shape:
        case Circle(r):
            return math.pi * r**2
        case Square(s):
            return s**2
        case Rect(w, h):
            return w * h
    raise MatchError(shape)

def respond(command: str) -> str:
    reply: str
    match command.split():
        case ["quit"] | ["exit"]:
            reply = "Goodbye!"
        case ["say", *words]:
            reply = " ".join(words)
        case _:
            reply = "Unknown command"
    return reply

def describe(x):
    match x:
        case 0:
            return "zero"
        case int(n) if n > 0:
            digits = len(str(n))
            return f"a positive number with {digits} digits"
        case _:
            return "something else"

def shipping(weight, dest):
    rate = 2
    near, far = 5, 10
    match dest:
        case "US":
            return weight * rate
        case ("EU", country):
            match country:
                case "France" | "Germany":
                    return weight * rate + near
                case _:
                    return weight * rate + far
    raise MatchError(dest)

def spread(xs):
    match xs:
        case []:
            return 0
        case [*_]:
            mean = sum(xs) / len(xs)
            return sum(abs(x - mean) for x in xs) / len(xs)
    raise MatchError(xs)
```

#### Old `match` expression syntax (deprecated)

A `match` expression's cases used to be written like a `match` statement's, with a `:` after each case's pattern, and what it gave when no other case matched could be written as an `else` inside it, after its last case. Both still work, and compile to exactly what they're rewritten as, but Coconut now warns about them (an error with [`--strict`](#strict-mode)) and will remove them in Coconut v4. To update a `match` expression, which [`coconut --format`](#formatting) does for you:
- each `case <pattern>: <expr>` becomes `case <pattern> = <expr>` (and `case <pattern>:` before a block body becomes `case <pattern> =`), and
- `else: <expr>` becomes `case _ = <expr>`.

For example,
```coconut
def describe(x) = match x:
    case 0: "zero"
    else: "nonzero"
```
becomes
```coconut
def describe(x) = match x:
    case 0 = "zero"
    case _ = "nonzero"
```

### `matches`

Coconut's `matches` operator checks whether a value matches a [pattern](#match), evaluating to `True` or `False`. The syntax is
```coconut
<value> matches <pattern>
<value> not matches <pattern>
```
where `<value>` is the item to match against and `<pattern>` is any [`match` pattern](#match), and `<value> not matches <pattern>` is the same as `not (<value> matches <pattern>)`.

To make a function that tests a pattern, leave out the value: `(. matches <pattern>)` is `x => x matches <pattern>`, and `(. not matches <pattern>)` is `x => x not matches <pattern>`, as in `xs |> filter$(. matches Ok(_))`. As with other [operator sections](#implicit-partial-application):
- It needs its own parentheses, unless it's the only argument to a function call or in backticks (as in the [infix check](#match) `` x `. matches Ok(_)` ``). Everything up to the closing parenthesis is the pattern, which needs parentheses of its own if it uses `and`, `or`, or `as`, as in `(. matches (A() as a))` (or, directly in backticks, if it has an infix check at the end).
- It can be hashed and, if it isn't inside of a function or class, pickled, unlike the lambda.

Unlike with other operator sections, whose operand is only evaluated once, when the section is, any expressions in the pattern are evaluated each time that the function is called, as they are for the lambda (but the variables of any comprehension around the section are what they were when it was made). There has to be a space after the `.`, since `.matches` is an attribute access, and the pattern can't be what's left out (`(. matches)` is the same attribute access as `(.matches)`, so Coconut warns about it; with [`--strict`](#strict-mode), that's an error).

`matches` only tests the pattern: any names the pattern binds stay inside the test, so they can't be used afterwards (and don't overwrite variables with the same names). Thus, as in a [`not` pattern](#match), the names that it binds have to start with `_`: use just `_` for something that can be anything, as in `x matches [_, _]`, and a name that starts with `_` for something that the rest of the pattern uses, as in `x matches [_a, ==_a]` (Coconut warns about any other names; with [`--strict`](#strict-mode), that's an error). To use the values a pattern binds, use a [`match` statement](#match), [`case` statement](#case), or [`match` expression](#match-expressions) instead (Coconut warns about a use of a name that nothing but a `matches` pattern binds, as in `a if x matches P(a) else b`; with [`--strict`](#strict-mode), that's an error). A pattern can still use any variables in scope, e.g. in `==<expr>` checks, including the parameters of enclosing lambdas and the variables of enclosing comprehensions.

`matches` has the same precedence as `in`: everything to its left is the value, and the test as a whole goes inside `not`, `and`, `or`, and conditional expressions. Thus, `x matches A() and y` means `(x matches A()) and y`, so patterns using `and`, `or`, or `as` need parentheses, as in `x matches (A() as a)` (including after the `->` of a view pattern). Unlike `in`, `matches` doesn't chain with other comparisons, so `x matches 1 == y` is a syntax error, and anything that binds more tightly needs parentheses around the test, as in `(x matches 1) |> print`. `matches` is a [soft keyword](#handling-keywordvariable-name-overlap), so it can still be used as a variable name everywhere except right after a value (where `\matches` gives the variable).

Since a bare name in a pattern matches anything (and assigns to it), Coconut warns about (or, with [`--strict`](#strict-mode), disallows) a `matches` test whose pattern always matches, such as `x matches Point` when `x matches Point()` was meant. `x matches not <pattern>` is the same as `x not matches <pattern>`.

`matches` compiles to a call to a function, defined right before the statement, that does the match. That means the pattern is only evaluated when the test is, that it can't use `yield` or `await`, and that the test can be used anywhere an expression can. Note that, like lambdas and comprehensions, a `matches` pattern in a class body can't see variables defined in the class body.

Type checkers can narrow the type of the value with `matches`, except directly in a class body, just as they can with [`match`](#match). For example, if `shape: Shape` in the example below, then `shape.w` type checks in `shape.w if shape matches Rect(_, _) else 0`, and if `ports: dict[str, int]?`, then `ports` is known not to be `None` inside of `if ports matches {"http": _}:`. If the test is false, what the pattern always matches is only ruled out if it's `None` or all instances of built-in types and [`data`](#data) types defined in the same file. Thus, for `x: int | str`, `x` is an `int` inside of `if x matches int():` and a `str` inside of its `else:`. Likewise, type checkers know that `shapes |> filter$(. matches Rect(_, _))` only has `Rect`s in it (including where `Rect` is a `data` type that's imported from another file), as does `shapes |> takewhile$(. matches Rect(_, _))` (but not `dropwhile`, which only drops the items before the first one that doesn't match).

##### Example

**Coconut:**
```coconut
union Shape:
    data Circle(r: float)
    data Rect(w: float, h: float)

shapes = [Circle(1), Rect(2, 3), Rect(4, 4)]
squares = [s for s in shapes if s matches Rect(_w, _w)]
assert squares == [Rect(4, 4)] == shapes |> filter$(. matches Rect(_w, _w)) |> list

def is_command(words: list[str]) -> bool = words matches ["say", *_] | ["quit"]
assert is_command(["say", "hi"]) and not is_command(["hello"])
```

**Python:**
```coconut_python
# (with Circle and Rect defined as classes)

def is_square(s):
    match s:
        case Rect(w, h) if w == h:
            return True
    return False

shapes = [Circle(1), Rect(2, 3), Rect(4, 4)]
squares = [s for s in shapes if is_square(s)]
assert squares == [Rect(4, 4)] == list(filter(is_square, shapes))

def is_command(words: list[str]) -> bool:
    match words:
        case ["say", *_] | ["quit"]:
            return True
    return False
assert is_command(["say", "hi"]) and not is_command(["hello"])
```

### `data`

Coconut's `data` keyword is used to create immutable, algebraic data types, including built-in support for destructuring [pattern-matching](#match) and [`fmap`](#fmap).

The syntax for `data` blocks is a cross between the syntax for functions and the syntax for classes. The first line looks like a function definition, but the rest of the body looks like a class, usually containing method definitions. This is because while `data` blocks actually end up as classes in Python, Coconut automatically creates a special, immutable constructor based on the given arguments.

Coconut data statement syntax looks like:
```coconut
data <name>(<args>) [from <inherits>]:
    <body>
```
`<name>` is the name of the new data type, `<args>` are the arguments to its constructor as well as the names of its attributes, `<body>` contains the data type's methods, and `<inherits>` optionally contains any desired base classes.

Coconut allows data fields in `<args>` to have defaults and/or [type annotations](#enhanced-type-annotation) attached to them, and type parameters to be specified in brackets after `<name>` using Coconut's [type parameter syntax](#type-parameter-syntax). As with functions, defaults are evaluated once, where the `data` type is defined, so in `data Circle(r, color=color)`, the default is whatever `color` is there.

A starred parameter at the end collects extra arguments. A `data` type with one is the tuple of its other fields followed by all of the extra arguments, so `len`, indexing, and iteration include them (e.g. `sum(Vec(1.0, 2.0))` is `3.0` for `data Vec(*coords: float)`). As with functions, a type annotation on the starred parameter gives the type of each extra argument, such that the attribute itself (`coords`) has type `tuple[float, ...]`. Type checkers also see the `data` type as the tuple that it is (e.g. as a `tuple[str, *tuple[float, ...]]` for `data Named(name: str, *coords: float)`, except that MyPy, which rejects indexing such a tuple past its first fields, sees a `tuple[str | float, ...]` instead).

Since the fields of a `data` type can't be assigned to, type checkers infer the variance of its type parameters from how they are used, on every target: a type parameter that only appears in the types of the fields and in what the methods return is covariant (so, for `data Box[T](x: T)`, a `Box[bool]` is a `Box[int]`, and a function that returns a `Box[int]` can return a `Box[Never]`), while one that a method takes as an argument (e.g. `def has(self, y: T) -> bool`) is invariant if it is also the type of a field and contravariant if it isn't. [Pyright](#pyright-integration) supports this, but MyPy doesn't, so with MyPy the type parameters of `data` types are always invariant. In Pyright, a type parameter is also invariant if a method takes another one of the same type (`def merge(self, other: Box[T]) -> Box[T]`), or if the type of a method that has a second name (`__or__ = merge`) refers to it, since something could assign to that name. To keep it covariant, leave out the type of `other`, and define the second name as a method of its own (`def __or__(self, other) = self.merge(other)`).

Writing constructors for `data` types must be done using the `__new__` method instead of the `__init__` method. For helping to easily write `__new__` methods, Coconut provides the [makedata](#makedata) built-in. Copying and pickling `data` objects reconstructs them from their fields, as `makedata` does, rather than by calling their `__new__` again, so they work even when `__new__` doesn't take the fields as arguments (as with [pattern-matching `data`](#match-data) like `data Pair([a, b])`) or changes them (unless the `data` type defines its own `__reduce__`, `__reduce_ex__`, or `__getnewargs__`).

Subclassing `data` types can be done easily by inheriting from them either in another `data` statement or a normal Python `class`. If a normal `class` statement is used, making the new subclass immutable will require adding the line
```coconut
__slots__ = ()
```
which will need to be put in the subclass body before any method or attribute definitions. If you need to inherit magic methods from a base class in your `data` type, such subclassing is the recommended method: in `data ... from ...`, the `data` type's own `__eq__`, `__ne__`, `__repr__`, `__reversed__`, and pickling methods and the methods that it gets from `tuple` (`__len__`, `__iter__`, `__getitem__`, `__contains__`, `__hash__`, `count`, `index`, and `<` and the other ordering comparisons) are used instead of any that the base class defines. Other methods, such as `__add__`, `__mul__`, `__bool__`, and `__str__`, are inherited as usual.

Type checkers, however, reject a `data` type that inherits from another `data` type with a different number of fields (e.g. `data Leaf(n) from Tree` where `Tree` is a `data` type with no fields), since the two `tuple` types they derive from conflict (`tuple[Any]` and `tuple[()]`). Inheriting from a normal `class` doesn't have this problem, and for an algebraic data type that type checkers understand, including [checking that matches handle every variant](#exhaustiveness-checking), use [`union`](#union).

Compared to [`namedtuple`s](#anonymous-namedtuples), from which `data` types are derived, `data` types:

- use typed equality,
- don't support tuple addition or multiplication (`+`, `*`, and a reversed `*` raise a `TypeError` unless the `data` body, or a class that the `data` type inherits from, defines `__add__`, `__mul__`, or `__rmul__`, which can take and return anything, since they don't override `tuple`'s, though MyPy, unlike [Pyright](#pyright-integration), still compares typed ones with `tuple`'s if the `data` type inherits from another class),
- support starred, typed, and [pattern-matching](#match-data) arguments, and
- have special [pattern-matching](#match) behavior.

Like [`namedtuple`s](https://docs.python.org/3/library/collections.html#namedtuple-factory-function-for-tuples-with-named-fields), `data` types also support a variety of extra methods, such as [`._asdict()`](https://docs.python.org/3/library/collections.html#collections.somenamedtuple._asdict) and [`._replace(**kwargs)`](https://docs.python.org/3/library/collections.html#collections.somenamedtuple._replace) (which, for [pattern-matching data types](#match-data), checks the new values just like the constructor does). To make updated copies of `data` types, including of `data` types nested inside other `data` types, [update sections](#update-sections) such as `obj |> (.pos.x += 1)` are often more convenient than calling `._replace` directly.

Since a `data` type is a tuple of its fields, the methods it gets from `tuple` all work with those fields: iterating over it, indexing it, `len`, `in`, `.count`, `.index`, `<` and the other ordering comparisons, and hashing. A `data` body can define its own versions of these, in which `super()` is the plain tuple of its fields, without what Coconut changes about it: `super().__eq__(other)` isn't typed equality (so check the type of `other` as well), and `super().__add__(other)` adds the tuples. Coconut never adds methods depending on which ones the body defines. Instead, some of them always go through others (`!=` through `__eq__`, for example), and Coconut warns (or, with `--strict`, raises an error) when a body defines only some of a group of methods that have to agree. To fill in the rest of a group from the ones that the body defines, decorate the `data` type with [`derive_data_methods`](#derive_data_methods).

- **Sequence methods.** A body that defines any of `__iter__`, `__getitem__`, `__len__`, `__reversed__`, and `__iter_getitem__` but not all of `__iter__`, `__getitem__`, `__len__`, `__contains__`, `count`, and `index` (other than those that are the names of fields) leaves the missing ones using the tuple of its fields, so it warns, saying which ones it's missing. ([`derive_data_methods`](#derive_data_methods) derives all of them from `__getitem__` and `__len__`. A body that only defines `__contains__`, as a `data Interval(lo, hi)` might, doesn't warn.)
  - `reversed` goes through the `data` type's `__len__` and `__getitem__` (unless the body defines `__reversed__`), and [iterator slicing](#iterator-slicing) goes through its `__getitem__` (unless the body defines `__iter_getitem__`), but its `in`, `.count`, and `.index` are `tuple`'s, which search its fields.
  - Whatever the sequence methods do, everything about the fields still uses the fields: accessing them by name, equality, hashing, `repr`, pickling and copying, [`fmap`](#fmap), [`makedata`](#makedata), `._make`, `._replace`, `._asdict`, [update sections](#update-sections), and data patterns, which read the fields directly, so that the pattern `Pair(x, y)` matches every `Pair` and binds `x` and `y` to its two fields, whatever its `__iter__`, `__getitem__`, and `__len__` do.
  - Type checkers use the types that the body gives these methods, which don't have to match `tuple`'s, as in `def __contains__(self, item: str) -> bool` or `def __getitem__(self, key: str) -> int` (though `__len__` still has to return an `int`, and `__iter__` an iterator). For whatever goes by what the `data` type is as an iterable or a sequence, such as `list`, `sum`, `map`, or something that takes a `T[]`, they need the type that `__iter__` returns to be written as `Iterator[<type>]` (or as another type that starts with what it gives, such as `Generator[<type>, None, None]`); without a type, or with an alias for one, that's `Any`. Since they don't know how many items its `__iter__` or `__getitem__` gives, they let such a `data` type be indexed with any number and unpacked into any number of variables. Data patterns still give each field its own type.
- **Ordering.** A `data` type that defines some but not all of `__lt__`, `__le__`, `__gt__`, and `__ge__` still compares the tuples of its fields for the rest, so it warns, saying which ones it's missing. [`functools.total_ordering`](https://docs.python.org/3/library/functools.html#functools.total_ordering) can't fill them in, since `tuple` already defines all four, but [`derive_data_methods`](#derive_data_methods) can. As with the sequence methods, type checkers use the types that the body gives them, as in `def __lt__(self, other: Version) -> bool`, which makes comparing a `Version` with anything else an error.
- **Hashing.** A `data` type that defines `__eq__` but not `__hash__` still hashes its fields, which breaks sets and dicts whenever instances that are equal have different fields, so it warns; define a `__hash__` that goes with `__eq__` (or set `__hash__ = None` to make it unhashable).

For a [`union`](#union), the same goes for the methods that its `with:` block defines.

If a `data` type inherits from another class, MyPy, unlike [Pyright](#pyright-integration), still compares the types that its body gives these methods (other than `__iter__`) with `tuple`'s, so to use it there, leave out the types that don't match those (such as the type of `other` in `__lt__`), or define the methods in the `with:` block of a `union`.

A class that a `data` type inherits from comes after the tuple of its fields, so, other than `+`, `*`, and a reversed `*`, it can't replace any of the methods above, `==`, `!=`, or `repr`. To share those, define them in the body, in the `with:` block of a `union`, or in a class that goes before the `data` type, as in `class Num(SharedMethods, _Num)`, where `_Num` is the `data` type.

To keep them small and immutable, `data` types don't have a `__dict__`, so [`functools.cached_property`](https://docs.python.org/3/library/functools.html#functools.cached_property), which stores its result there, raises a `TypeError` when it's used on one. Coconut warns (or, with `--strict`, raises an error) about methods decorated with `cached_property` in the body of a `data` type or the `with:` block of a `union`, unless it inherits from something that might have a `__dict__`. To use `cached_property`, inherit from an ordinary class:
```coconut
import functools

class Cached

data Report(rows) from Cached:
    @functools.cached_property
    def total(self) = sum(self.rows)
```
The catch is that new attributes can then be assigned on a `Report` (such as `report.note = "draft"`), though its fields still can't be.

##### Rationale

A mainstay of functional programming that Coconut improves in Python is the use of values, or immutable data types. Immutable data can be very useful because it guarantees that once you have some data it won't change, but in Python creating custom immutable data types is difficult. Coconut makes it very easy by providing `data` blocks.

##### Examples

**Coconut:**
```coconut
data vector2(x:int=0, y:int=0):
    def __abs__(self):
        return (self.x**2 + self.y**2)**.5

v = vector2(3, 4)
v |> print  # all data types come with a built-in __repr__
v |> abs |> print
v.x = 2  # this will fail because data objects are immutable
vector2() |> print
```
_Showcases the syntax, features, and immutable nature of `data` types, as well as the use of default arguments and type annotations._

```coconut
data Empty()
data Leaf(n)
data Node(l, r)

case def size:
    case(Empty()) = 0
    case(Leaf(n)) = 1
    case(Node(l, r)) = size(l) + size(r)

size(Node(Empty(), Leaf(10))) == 1
```
_Showcases the use of pattern-matching to deconstruct `data` types._

```coconut
data vector(*pts):
    """Immutable arbitrary-length vector."""

    def __abs__(self) =
        self.pts |> map$(pow$(?, 2)) |> sum |> pow$(?, 0.5)

    def __add__(self, other) =
        vector(*other_pts) = other
        assert len(other_pts) == len(self.pts)
        map((+), self.pts, other_pts) |*> vector

    def __neg__(self) =
        self.pts |> map$((-)) |*> vector

    def __sub__(self, other) =
        self + -other
```
_Showcases starred `data` declaration._

**Python:**
_Can't be done without a series of method definitions for each data type. See the compiled code for the Python syntax._

#### `match data`

In addition to normal `data` statements, Coconut also supports pattern-matching data statements that enable the use of Coconut's pattern-matching syntax to define the data type's constructor. Pattern-matching data types look like
```
[match] data <name>(<patterns>) [from <base class>]:
    <body>
```
where `<patterns>` are exactly as in [pattern-matching functions](#pattern-matching-functions). Since patterns can't have type annotations, pattern-matching data types can't have [type parameters](#type-parameter-syntax) either.

It is important to keep in mind that pattern-matching data types vary from normal data types in a variety of ways. First, like pattern-matching functions, they raise [`MatchError`](#matcherror) instead of `TypeError` when passed the wrong arguments. Second, pattern-matching data types will not do any special handling of starred arguments. Thus,
```coconut
data vec(*xs)
```
when iterated over will iterate over all the elements of `xs`, but
```coconut
match data vec(*xs)
```
when iterated over will only give the single element `xs`.

Third, the `._replace` method of pattern-matching data types (which [update sections](#update-sections) use) reruns the constructor's pattern-matching on the new values, raising the same `MatchError` the constructor would if they don't match, such that `._replace` can never produce a value the constructor wouldn't. This requires every argument's pattern to bind a field to the whole argument (as in `x`, `int() as x`, or ``x `isinstance` int``); for data types with arguments that are only destructured (e.g. `data Pair((x, y))`), there's no way to rebuild the constructor's arguments from the fields, so `._replace` can't check the new values.

For type checkers, a field that an argument's pattern binds to the whole argument has the type that the pattern checks for, if it checks for a built-in type or a `data` type (e.g. `x` is an `int` in both `data Point(int(x), int(y))` and ``data Point(x `isinstance` int, y `isinstance` int)``), and star and double star arguments' fields are tuples and dicts. Other fields are `Any`.

Pattern-matching data types can also be the variants of a [`union`](#union).

##### Example

**Coconut:**
```coconut
data namedpt(name `isinstance` str, x `isinstance` int, y `isinstance` int):
    def mag(self) = (self.x**2 + self.y**2)**0.5
```

**Python:**
_Can't be done without a series of method definitions for each data type. See the compiled code for the Python syntax._

### `union`

`union` defines a sum type (also called a tagged union or sealed class): a class whose values are exactly the values of a fixed set of other types, called its variants, each of which is a [`data`](#data) type (including a [pattern-matching `data`](#match-data) type), a class, or another `union`. The syntax is
```
[<decorators>]
union <name>[<type params>] [from <base class>]:
    [<docstring>]
    <variant>
    <variant>
    ...
    [with:
        <body>]
```
where each `<variant>` is a `data` (or [`match data`](#match-data)), `class`, or `union` statement (with any decorators before it), and the optional `with:` block is the body of `<name>` itself. The docstring, if any, comes first, the `with:` block, if any, comes last, and anything else in a `union` (such as a method definition outside of `with:`) is a syntax error, which keeps what's a variant and what's a member of `<name>` apart.

Each variant is defined exactly as its statement would define it on its own, except that it also inherits from `<name>`, which comes before any base classes of its own.

- **`data` variants** support everything data types do, including pattern matching, `._replace`, and [`fmap`](#fmap), and `match data` variants check their arguments against their patterns just as they would on their own, raising a [`MatchError`](#matcherror) from both their constructors and `._replace`.
- **`class` variants** are ordinary classes, whose instances are only equal to themselves unless they define `__eq__`. So for a variant without any fields whose values should all be equal, use a `data` type with no fields, as in `data Empty()`.
- **The variants' names** are bound in the scope that the `union` is in, just as if their statements were there (so `Circle(1)`, not `Shape.Circle(1)`), while `<name>` has only what its `with:` block defines.
- **`<name>` itself** can't be instantiated, since its values are exactly the values of its variants: calling it raises a `TypeError` that lists its variants (though a class outside of the `union` that inherits from `<name>` can be).

**The `with:` block.** Everything that the `with:` block defines (methods, class attributes, and so on) is part of `<name>`, which every variant inherits from. It applies to each variant as if it were in the variant's body, unless the variant's own body defines the same name. That includes special methods such as `__eq__`, `__hash__`, `__add__`, `__iter__`, `__len__`, `__getitem__`, or `__repr__`: a definition in `with:` replaces the version that a `data` variant would otherwise generate or get from `tuple`, just as it would in the body of a `data` statement. So, as for a `data` type with an `__eq__` in its body, a `data` variant whose union defines `__eq__` but not `__hash__` keeps its usual `__hash__` and stays hashable (while a `class` variant, which is an ordinary class rather than a data type, follows Python's rule and isn't hashable then), and a `__new__` in `with:` replaces the constructor that checks a `match data` variant's patterns, as one in its body would, though its `._replace` still checks them. Base classes given with `from` come after the variants' fields, as for a `data ... from ...` statement, so their methods don't replace the ones the variants get from their fields. (Coconut warns about a `with:` block that defines only some of a group of methods that have to agree, as it does for a [`data`](#data) body.)

**Nested unions.** A `union` inside a `union` is a variant whose own variants are variants of both: in the example below, `Add` is both an `Op` and an `Expr`, and a match on an `Expr` that handles `Op()` handles `Add` and `Mul`. A nested `union` can have a `with:` block of its own, whose definitions take precedence over the outer one's for its variants. It can have base classes of its own too, which, like those of any other variant, come before the outer one's, except that any that it shares with the outer one have to be listed in the same order in both.

**Type checking.** At runtime, `<name>` is a base class of all of its variants, such that e.g. `isinstance(x, <name>)` and the class pattern `<name>()` check for any variant. For type checkers, however, `<name>` is the `Union` of its variants, which is what allows them to narrow a `<name>` down to the variants a pattern-match hasn't yet handled.

That's what lets Coconut [check that matches on a `union` handle every variant](#exhaustiveness-checking): if a `match` block or [`case def`](#case-functions) can let some variant through unhandled, your type checker will report it as a type error (e.g. `not every union variant is handled (unhandled: Rect)`), such that adding a new variant to a `union` will point out everywhere that needs to handle it.

Type parameters given to the `union` (e.g. `union Tree[T]:`) are shared by all the variants, including those of nested unions, which can use them in their fields and can refer to the union itself recursively (e.g. `data Node(left: Tree[T], right: Tree[T])`). Variants can't have type parameters of their own.

Note that, since type checkers see `<name>` as a `Union` rather than a class, they will reject class-specific uses of it such as `<name>.__name__`, including getting a static method, class method, or class attribute that its `with:` block defines: get those from one of the variants instead (e.g. `Circle.unit()` rather than `Shape.unit()` for a static method `unit`), as the type checker's error will suggest. They also reject `isinstance(x, <name>)` for unions with type parameters, which some type checkers don't support.

Inside the methods of the `with:` block, however, type checkers see `self` as a `<name>`, since it's always one of the variants. So those methods can use `self` wherever a `<name>` is expected and match on it exhaustively (as can the cases of a `case def` with `type(self) -> ...`, which must then handle every variant). Coconut does that by annotating `self` in methods that aren't static or class methods, including in the `type(...)` signatures of a [`case def`](#case-functions), unless it's already annotated as something else. (The exception is code compiled for MyPy for a target below Python 3, where MyPy doesn't allow ignoring its error about the annotation, so `self` keeps the type of the base class there.)

**Listing the variants.** At runtime, `<name>.__union_variants__` is a tuple of the classes whose instances are the values of `<name>`: its variants, in the order that it lists them, with each nested `union` replaced by its own variants (the same classes that the `TypeError` from calling `<name>` lists), as bound to their names after any decorators. Every variant inherits it, so `type(x).__union_variants__` gives the variants of the innermost `union` that `x` is a value of (a nested `union` has its own, which its variants get instead of the outer one's), and `"__union_variants__" in vars(cls)` tells whether `cls` is a `union` itself rather than a variant. Since Coconut sets it, defining `__union_variants__` in a `with:` block or in the body of a variant is a syntax error. Type checkers know what it holds (e.g. a tuple of `type[Circle] | type[Square] | type[Rect]`, or, for a `union` with type parameters, a tuple of subclasses of the `union` with `Any` for its type parameters) when it's gotten from a variant or from the type of a value, as in `Circle.__union_variants__` or `type(x).__union_variants__`, but, as for the other class-specific uses of `<name>` above, they reject `<name>.__union_variants__`, so use one of those instead, or add a `# type: ignore`.

**Getting the union.** At runtime, `<name>.__union__` is `<name>` itself, as bound to its name after any decorators. Every variant inherits it too, so `type(x).__union__` (or `Circle.__union__`) gives the innermost `union` that `x` is a value of (the variants of a nested `union` get that `union`, not the outer one), and `type(x).__union__.__union_variants__` gives that `union`'s variants. Coconut sets it along with `__union_variants__`, once the variants exist (so neither is there yet when the decorators of a variant are called), and defining `__union__` in a `with:` block or in the body of a variant is a syntax error too. Type checkers see it as the class that the variants inherit from (with `Any` for its type parameters, for a `union` with type parameters), which has everything that the `with:` block defines, along with `__union_variants__`, rather than as the `Union` of the variants. As for `__union_variants__`, they know its type when it's gotten from a variant or from the type of a value, as in `Circle.__union__` or `type(x).__union__`, but reject `<name>.__union__`.

**Decorators.** Decorators before the `union` line apply to `<name>`, exactly as decorators on a `class` statement do: they are called on `<name>` once it has been created (with its `with:` block), the last decorator first, and `<name>` is bound to whatever they return. As with any decorated class that other classes later inherit from, this happens _before_ the variants are defined, which means that the variants inherit from the decorated class (a decorator that returns something that isn't a class makes defining them fail), and the decorators can't see the variants (`cls.__subclasses__()` is still empty when they're called; to do something with all of the variants, call a function on `<name>` after the `union` instead). For type checkers, the decorators apply to the base class that the variants inherit from, not to the `Union` that `<name>` is. To decorate a variant, put the decorators before its line, as for any `data` or `class` statement (e.g. [`@derive_data_methods`](#derive_data_methods)).

`union` is only a keyword at the start of a `union` statement, so it still works as a name everywhere else (e.g. `union = a | b` or `xs.union(ys)`; see [Handling Keyword/Variable Name Overlap](#handling-keywordvariable-name-overlap)).

##### Example

**Coconut:**
```coconut
import math

union Shape:
    """A shape in the plane."""
    data Circle(r: float)
    data Square(side: float)
    data Rect(w: float, h: float):
        def is_square(self) -> bool = self.w == self.h
    with:
        def kind(self) -> str = type(self).__name__.lower()

case def area:
    type(shape: Shape) -> float
    case(Circle(r)) = math.pi * r**2
    case(Square(s)) = s**2
    case(Rect(w, h)) = w * h

union Expr:
    data Num(n: int)
    union Op:
        data Add(left: Expr, right: Expr)
        data Mul(left: Expr, right: Expr)
        with:
            def operands(self) -> tuple[Expr, Expr] = (self.left, self.right)
    class Hole

case def size:
    type(expr: Expr) -> int
    case(Op() as op) = 1 + sum(size(x) for x in op.operands())
    case(Num(_) or Hole()) = 1

union Tree[T]:
    data Leaf(value: T)
    data Node(left: Tree[T], right: Tree[T])

case def tree_sum:
    type(tree: Tree[int]) -> int
    case(Leaf(v)) = v
    case(Node(l, r)) = tree_sum(l) + tree_sum(r)

assert Rect(2, 2).is_square() and Circle(1).kind() == "circle"
assert area(Rect(2, 3)) == 6
assert size(Add(Num(1), Mul(Num(2), Hole()))) == 5
assert tree_sum(Node(Leaf(1), Node(Leaf(2), Leaf(3)))) == 6
```

**Python:**
_Can't be done without defining a base class, a class for each variant, and a separate `Union` type alias for type checkers. See the compiled code for the Python syntax._

#### `case data` (deprecated)

`case data` is the earlier spelling of [`union`](#union), which Coconut now warns about (an error with [`--strict`](#strict-mode)) and will remove in Coconut v4. It still works as it did, and compiles to exactly what the `union` it corresponds to does. To change a `case data` into a `union`, which [`coconut --format`](#formatting) does for you:
- `case data <name>:` becomes `union <name>:`,
- each `case <variant>(<args>)` becomes `data <variant>(<args>)`, and
- the shared statements (everything else in the block, other than a docstring at its start) move into a `with:` block at the end.

For example,
```coconut
case data Shape:
    case Circle(r: float)
    case Square(side: float)
    def kind(self) -> str = type(self).__name__.lower()
```
becomes
```coconut
union Shape:
    data Circle(r: float)
    data Square(side: float)
    with:
        def kind(self) -> str = type(self).__name__.lower()
```

### `match for`

Coconut supports pattern-matching in for loops, where the pattern is matched against each item in the iterable. The syntax is
```coconut
[match] for <pattern> in <iterable>:
    <body>
```
which is equivalent to the [destructuring assignment](#destructuring-assignment)
```coconut
for elem in <iterable>:
    match <pattern> = elem
    <body>
```

Pattern-matching can also be used in `async for` loops, with both `async match for` and `match async for` allowed as explicit syntaxes.

##### Example

**Coconut:**
```coconut
for {"user": uid, **_} in get_data():
    print(uid)
```

**Python:**
```coconut_python
for user_data in get_data():
    uid = user_data["user"]
    print(uid)
```

### `match with`

Coconut supports pattern-matching in `with` statements, where the pattern is matched against what the context manager gives. The syntax is
```coconut
[match] with <context manager> as <pattern>:
    <body>
```
which is equivalent to the [destructuring assignment](#destructuring-assignment)
```coconut
with <context manager> as elem:
    match <pattern> = elem
    <body>
```
so if the pattern doesn't match, the `MatchError` is raised inside of the `with`, where the context manager can clean up after it.

A `with` statement can have any mix of patterns and ordinary targets in it (with or without parentheses around them), as in `with open_db() as Db(conn, _), conn.cursor() as cur:`. The pattern of each context manager is matched before the ones after it are evaluated, so they can use the names that it binds.

The `match` is optional, and only makes a difference for what's also valid in an ordinary Python `with` statement, such as `as x.y` (which is always a pattern after `match with`, so it checks for equality with `x.y`, but without the `match`, it assigns to `x.y`) and `as (x, y)` (which binds the same names either way, but without the `match`, it's ordinary unpacking, which raises a `ValueError` or `TypeError` rather than a `MatchError` if it fails).

Pattern-matching can also be used in `async with` statements, with both `async match with` and `match async with` allowed as explicit syntaxes, and in [`async with for`](#async-with-for) loops.

##### Example

**Coconut:**
```coconut
with open_connection() as {"host": host, "port": int(port), **_}:
    print(f"connected to {host}:{port}")
```

**Python:**
```coconut_python
with open_connection() as info:
    host, port = info["host"], info["port"]
    if not isinstance(port, int):
        raise TypeError("invalid port")
    print(f"connected to {host}:{port}")
```

### `where`

Coconut's `where` statement is fairly straightforward. The syntax for a `where` statement is just
```
<stmt> where:
    <body>
```
which executes `<body>` followed by `<stmt>`, with the exception that any new variables defined in `<body>` are available _only_ in `<stmt>` (though they are only mangled, not deleted, such that e.g. lambdas can still capture them). Since it's for the whole statement, `where:` always goes at the end of it, never inside brackets.

Coconut also supports an alternative block form of `where` for assignments, which puts the result at the end:
```
<var> = where:
    <body>
    <expr>
```
which is equivalent to
```
<var> = <expr> where:
    <body>
```
such that the last statement in the block must be an expression, which is assigned to `<var>`.

The variables defined in `<body>` are the ones that its own statements assign to, import, or define, other than any that it declares `global` or `nonlocal`. As usual in Python, the parameters and local variables of functions defined in `<body>` are separate variables, even if they have the same names. Since the variables of `<body>` are new variables, they never change ones with the same names outside of the `where` statement. If `<stmt>` is an assignment to such a name, it assigns to the variable outside, though it uses the one from `<body>` everywhere else, so `x = x + 1 where:` with `x = 2` as its `<body>` sets `x` to `3`. As they're only available in the `where` statement itself, Coconut warns about using one anywhere else as an undefined name.

The `where:` for a [`match` expression](#match-expressions) goes on a line of its own after the `match` block instead, at the same indentation as the statement, while one for just one of its cases goes after the case's result:
```coconut
<var> = match <value>:
    case <pattern> = <expr>
    case <pattern> = <expr> where:
        <body>
    ...
where:
    <body>
```

##### Example

**Coconut:**
```coconut
result = a + b where:
    a = 1
    b = 2

# or equivalently
result = where:
    a = 1
    b = 2
    a + b
```

**Python:**
```coconut_python
_a = 1
_b = 2
result = _a + _b
```

### `final`

Coconut supports `final` declarations to mark variables as constant, preventing reassignment within the same scope. `final` is supported anywhere a variable can be declared, such as:
```coconut
final x = 1
final x: int = 1
def f(final x): ...
from math import final pi
```

Once a variable is declared `final`, it cannot be reassigned within that scope. Attempting to reassign a final variable will result in a compile-time error. In [`--pure`](#pure-mode) mode, all variables are implicitly `final`.

`final` is only a compile-time check: `final x = 1` compiles to just `x = 1`.

#### Definitions

`final` also works on the names of definitions, where it goes right before the name:
```coconut
def final f(x) = x + 1
match def final g(int(x)) = x
class final C: ...
data final Point(x, y)
union final Shape:
    data Circle(r)
    data Square(side)
type final IntOrStr = int | str
```

Since [`--pure`](#pure-mode) makes every name final, a final definition follows the same rules as a definition in `--pure` mode: a later `def` of the same name can add to it, but not replace it. That is, it can be an [`addpattern def`](#addpattern-functions) (or a `def` decorated with `@addpattern(<name>)`), which adds a pattern to the function, a `def` decorated with `@overload` (or `@typing.overload`), or the `def` right after the last of the overloads that implements them, or a `def` decorated with a property's `@<name>.setter`, `.getter`, or `.deleter`. Any other `def`, `class`, `data`, `union`, or `type` of the same name is an error, as is anything else that binds the name again, or defining a function or class with the name of a final variable.

Note that `class final C` only keeps the name of the class from being reassigned, and is checked only at compile time: unlike [`typing.final`](https://docs.python.org/3/library/typing.html#typing.final), it doesn't mean that the class can't be subclassed (nor, on a method, that it can't be overridden). For that, use the `@typing.final` decorator, which type checkers enforce.

#### Loops

A `for` loop binds its variables again on every iteration, as does anything that binds a name in the body of a `for` or `while` loop (in the loop's own scope), so binding a final variable in a loop, as in `for final i in items: ...` or a `final y = ...` (or `def final g(...)`) in a loop's body, rebinds it every time. Coconut warns about these (an error with [`--strict`](#strict-mode)), and they will be an error in Coconut v4. Instead, bind the variable outside of the loop, or replace the loop with a comprehension, recursion, or a built-in like `map`, [`reduce`](#reduce), [`scan`](#scan), [`iterate`](#iterate), or [`unfold`](#unfold) (or [`consume(map(f, xs))`](#consume) for side effects). The variables of comprehensions, and what functions, classes, or lambdas defined in a loop bind inside of themselves, are new bindings every time, so they're fine.

#### Shadowing

Inner scopes can freely shadow final variables from outer scopes, creating new bindings:
```coconut
final x = 1
def f():
    x = 2  # OK - creates new binding in f's scope, doesn't modify outer x
    x = 3  # OK - x is not final in this scope
    return x
```

You can also explicitly make the inner binding final:
```coconut
final x = 1
def f():
    final x = 2  # OK - new final binding that shadows outer x
    return x
```

#### Escape Hatch

To bypass final checking, prefix the variable name with a backslash:
```coconut
final x = 1
\x = 2  # OK - bypasses final check
```

##### Example

**Coconut:**
```coconut
final PI = 3.14159
final GREETING = "Hello"

def calculate_area(final radius):
    return PI * radius ** 2

# PI = 3.14  # ERROR - cannot reassign final variable 'PI'
```

**Python:**
```python
PI = 3.14159
GREETING = "Hello"

def calculate_area(radius):
    return PI * radius ** 2

PI = 3.14 # No compile-time enforcement - reassignment is allowed
```

### `async with for`

In modern Python `async` code, such as when using [`contextlib.aclosing`](https://docs.python.org/3/library/contextlib.html#contextlib.aclosing), it is often recommended to use a pattern like
```coconut_python
async with aclosing(my_generator()) as values:
    async for value in values:
        ...
```
since it is substantially safer than the more syntactically straightforward
```coconut_python
async for value in my_generator():
    ...
```

This is especially true when using [`trio`](https://github.com/python-trio/trio), which [completely disallows iterating over `async` generators with `async for`](https://discuss.python.org/t/preventing-yield-inside-certain-context-managers/1091), instead requiring the above `async with ... async for` pattern using utilities such as [`trio_util.trio_async_generator`](https://trio-util.readthedocs.io/en/latest/#trio_util.trio_async_generator).

Since this pattern can often be quite syntactically cumbersome, Coconut provides the shortcut syntax
```coconut
async with for value in aclosing(my_generator()):
    ...
```
which compiles to exactly the pattern above.

`async with for` also [supports pattern-matching, just like normal Coconut `for` loops](#match-for), as in `async with for Point(x, y) in aclosing(my_generator()):`, with `async match with for`, `match async with for`, and `async with match for` all allowed as explicit syntaxes.

##### Example

**Coconut:**
```coconut
from trio_util import trio_async_generator

@trio_async_generator
async def my_generator():
    # yield values, possibly from a nursery or cancel scope
    ...

async with for value in my_generator():
    print(value)
```

**Python:**
```coconut_python
from trio_util import trio_async_generator

@trio_async_generator
async def my_generator():
    # yield values, possibly from a nursery or cancel scope
    ...

async with my_generator() as agen:
    async for value in agen:
        print(value)
```

### `lazy import`

Coconut supports [PEP 810](https://peps.python.org/pep-0810/) lazy import syntax on all Python versions. Lazy imports defer module loading until the imported name is first used, rather than executing the import immediately. This can improve startup time and reduce memory usage, especially in modules with large dependency graphs.

Coconut supports all standard lazy import forms:
```coconut
lazy import module_name
lazy import module_name as alias
lazy from module import name
lazy from module import name as alias
lazy from module import name1, name2
lazy from .sibling_module import name
```

When a lazy import is encountered, Coconut creates a proxy object instead of immediately loading the module. The actual import only occurs when the name is first used.

- **`lazy from module import name`.** Every use of `name` is compiled to resolve the real object at that point, such that `name` behaves exactly like the imported object (e.g. `name is module.name`), matching the semantics of native lazy imports. As with normal imports, relative imports are resolved against the importing module's package, and `lazy from package import name` imports the submodule `package.name` if `package` has no attribute `name`.
- **`lazy import package.submodule`.** Like `import package.submodule`, this binds `package`, here to a lazy module that also imports `package.submodule` when it's loaded (without changing the module `package` if it's already been imported).
- **Import errors** are also deferred: if the module doesn't exist, the `ImportError` will be raised at the point of first use, not at the import statement.
- **Type checkers** always see a normal import.

When targeting Python 3.15+, Coconut compiles top-level lazy imports to native Python lazy imports. Since Python only allows lazy imports at the top level of a module (not inside functions, classes, or `try` statements), Coconut supports lazy imports in those places by compiling them to the same proxy objects used on older targets.

##### Example

**Coconut:**
```coconut
lazy import json
lazy from collections import OrderedDict

# json is not loaded yet
data = json.dumps({"key": "value"})  # json is loaded here
od = OrderedDict()  # collections is loaded here
```

**Python:**
_Only supported on Python 3.15+._

### Handling Keyword/Variable Name Overlap

In Coconut, the following keywords are also valid variable names:
- `data`
- `union`
- `match`
- `case`
- `cases`
- `addpattern`
- `where`
- `matches`
- `operator`
- `then`
- `type`
- `λ` (a [Unicode alternative](#unicode-alternatives) for `lambda`)

While Coconut can usually disambiguate these two use cases, special syntax is available for disambiguating them if necessary. Note that, if what you're writing can be interpreted as valid Python 3, Coconut will always prefer that interpretation by default.

To specify that you want a _variable_, prefix the name with a backslash as in `\data`, and to specify that you want a _keyword_, prefix the name with a colon as in `:match`.

A colon can only specify that where it isn't already valid Python that means something else. In particular, `{x :matches (1, 2)}` is the dict `{x: matches(1, 2)}`, `xs[x :matches (1, 2)]` is a slice, as is `Box[:type (int)]`, and `if x :match [a, b] = y` assigns to an item of a variable named `match` if `x` is true. To use the keyword there, put parentheses around the [test](#matches) or [type expression](#type-expressions), as in `{(x matches (1, 2))}` and `Box[(:type (int))]`, or add another colon, as in `if x: :match [a, b] = y`. Coconut warns (with [`--strict`](#strict-mode), it's an error) about code that looks like it uses the keyword, but uses a variable instead.

Additionally, backslash syntax for escaping variable names can also be used to distinguish between variable names and [custom operators](#custom-operators) as well as explicitly signify that an assignment to a built-in is desirable to dismiss [`--strict` warnings](#strict-mode).

Finally, such disambiguation syntax can also be helpful for letting syntax highlighters know what you're doing.

##### Examples

**Coconut:**
```coconut
\data = 5
print(\data)
```

```coconut
# without the colon, Coconut will interpret this as the valid Python match[x, y] = input_list
:match [x, y] = input_list
```

**Python:**
```coconut_python
data = 5
print(data)
```

```coconut_python
x, y = input_list
```


## Expressions

```{contents}
---
local:
depth: 1
---
```

### Statement Lambdas

The statement lambda syntax is an extension of the [normal lambda syntax](#lambdas) to support statements, not just expressions.

The syntax for a statement lambda is
```
[async|match|copyclosure] def (arguments) => statement; statement; ...
```
where `arguments` can be standard function arguments or [pattern-matching function definition](#pattern-matching-functions) arguments and `statement` can be any non-compound statement—that is, any statement that doesn't open a code block below it (so `def x => assert x` is fine but `def x => if x: True` is not). Note that the `async`, `match`, and [`copyclosure`](#copyclosure-functions) keywords can be combined and can be in any order.

If the last `statement` (not followed by a semicolon) in a statement lambda is an `expression`, it will automatically be returned.

The statements can be on separate lines if the statement lambda is in brackets, but, since a new line there doesn't end a statement, they still need the `;` between them. Without it, a statement that starts with a `(` or `[` calls or subscripts what the line before it ends with, so Coconut will warn about a line that starts with one and has the same indentation as the statement before it, as in
```
f = (def (x) =>
    y = g(x)  # this should end with a ;
    [y, 1])
```

Statement lambdas also support implicit lambda syntax such that `def => _` is equivalent to `def (_=None) => _` as well as explicitly marking them as pattern-matching such that `match def (x) => x` will be a pattern-matching function.

**Scoping.** When a statement lambda is inside of an expression with an expression-local variable, such as a normal lambda or comprehension, it captures the value that the variable has when the statement lambda is defined, where a normal lambda would only look the variable up when it's called. As a result, while `[=> y for y in range(2)] |> map$(call) |> list` is `[1, 1]` (which Coconut warns about, or, with [`--strict`](#strict-mode), raises an error for), `[def => y for y in range(2)] |> map$(call) |> list` is `[0, 1]`. This applies to the variables of all the lambdas and comprehensions that the statement lambda is inside of, though since it only captures the values that they have when it is defined, a statement lambda can't use a comprehension variable that is only bound later (e.g. by a subsequent `for` clause). Note that this only works for expression-local variables: to copy the entire namespace at the time of function definition, use [`copyclosure`](#copyclosure-functions) (which can be used with statement lambdas).

**Precedence.** Statement lambdas should always be wrapped in their own set of parentheses, as in `f((def (x) => x), y)`, and so should any tuple that they return, as in `f(def (x) => (x, y))`. That's because they have a lower precedence than normal lambdas and thus capture things like trailing commas: `f(def (x) => x, y)` calls `f` with one argument, a function that returns the tuple `(x, y)`, where `f(x => x, y)` calls `f` with two.
- Coconut will warn about a comma like that when it looks like it separates the arguments of a call, the items of a list, tuple, or dictionary, or anything else that the statement lambda is in, including when it comes after an operator, as in `f(g ..> def (x) => x, y)`, or when it makes what's in parentheses look like a tuple, as in `t = (def (x) => x, y)` (unless they're called or piped into right there, as in `(def (x) => x, y)(1)`, so that what's in them has to be a function).
- A keyword argument after a statement lambda, as in `sorted(xs, def (x) => -x, reverse=True)`, is a syntax error.

**Type checking.** When a statement lambda is passed to a call and just returns an expression, type checkers see the equivalent normal lambda, which lets them give its parameters types from where it's used (which they can't do for the function definition that a statement lambda is compiled to). Thus, with [Pyright](#type-checking), `pairs |> map$(def ((i, x)) => i * x)` gets `i` and `x` the types of the items in `pairs`, just like `pairs |> starmap$((i, x) => i * x)` does. That requires its parameters to be plain names (with no type annotations) or [patterns](#pattern-matching-functions) that just destructure sequences into names (like `(i, x)` or `[a, *_]`, but not `[a, *rest]`).

Type checkers also see the equivalent lambda, when there is one, for a statement lambda directly in a class body, which would otherwise be a method to them (making its first parameter `self`), whereas, at runtime, a statement lambda in a class body behaves just like a lambda in a class body would: `f = def (x) => x * 2` in a class `C` can be called as `C.f(2)`.

_Deprecated: Statement lambdas also support `->` instead of `=>`, with the same warning as for [other lambdas](#lambdas). Note that when using `->`, any lambdas in the body of the statement lambda must also use `->` rather than `=>`._

##### Example

**Coconut:**
```coconut
L |> map$(def (x) =>
    y = 1/x;
    y*(1 - y))
```

**Python:**
```coconut_python
def _lambda(x):
    y = 1/x
    return y*(1 - y)
map(_lambda, L)
```

#### Type annotations

Another case where statement lambdas would be used over standard lambdas is when the parameters to the lambda are typed with type annotations. Statement lambdas use the standard Python syntax for adding type annotations to their parameters:

```coconut
f = def (c: str) -> None => print(c)

g = def (a: int, b: int) -> int => a ** b
```

_Deprecated: if the deprecated `->` is used in place of `=>`, then return type annotations will not be available._

### Implicit Partial Application

Coconut supports a number of different syntactical aliases for common partial application use cases. These are:
```coconut
# attribute access and method calling
.attr1.attr2        =>  operator.attrgetter("attr1.attr2")
.method(args)       =>  operator.methodcaller("method", args)
.attr.method(args)  =>  .attr ..> .method(args)

# indexing
.[a:b:c]            =>  operator.itemgetter(slice(a, b, c))
.[x][y]             => .[x] ..> .[y]
.method[x]          => .method ..> .[x]
seq[]               =>  operator.getitem$(seq)

# iterator indexing
.$[a:b:c]           =>  # the equivalent of .[a:b:c] for iterators
.$[x]$[y]           => .$[x] ..> .$[y]
iter$[]             =>  # the equivalent of seq[] for iterators

# any chain of attributes, method calls, indexes, and iterator indexes
.attr[x].method(args)        => .attr[x] ..> .method(args)
.method1(args)[x].method2()  => .method1(args) ..> .[x] ..> .method2()

# currying
func$               =>  ($)$(func)
```

In addition, for every Coconut [operator function](#operator-functions), Coconut supports syntax for implicitly partially applying that operator function as
```
(. <op> <arg>)
(<arg> <op> .)
```
where `<op>` is the operator function and `<arg>` is any expression. Note that, as with operator functions themselves, the parentheses are necessary for this type of implicit partial application. This syntax is slightly different for multidimensional array concatenation operator functions, which use brackets instead of parentheses.

That includes Coconut's own operators: `(x |> .)` is a function that calls whatever it's given on `x`, for example, and `(f ..> .)` is a function that composes `f` with whatever it's given.

Unlike Haskell's operator sections, these need the `.` standing in for the missing operand: `(+ 1)` is unary `+` applied to `1` and `(* 2)` unpacks `2` into a tuple, so Coconut warns on them where a function would go (as in `map((+ 1), xs)`), suggesting `(. + 1)` and `(. * 2)`.

Since `<arg>` can be any expression, it extends all the way to the closing parenthesis, which means that it's evaluated before the operator is applied. Thus, `(.%2==0)` is `x => x % (2==0)`, not `x => x % 2 == 0`, and `(.*2+1)` is `x => x * 3`. Because such partials don't mean what they look like, they're deprecated: whenever `<arg>` contains an operator that binds less tightly than `<op>` (such that reading the partial as normal code would group it differently), Coconut will show a warning (or an error with [`--strict`](#strict-mode)), and in Coconut v4 they'll be a syntax error. To keep the current meaning, put parentheses around `<arg>` (`(. % (2==0))`); to apply both operators in order, use function composition (`(.%2) ..> (.==0)`) or a lambda (`x => x % 2 == 0`) instead. Chains of an associative operator, as in `(. ..> f ..> g)` or `(. and a and b)`, mean the same thing either way, so they're allowed.

Furthermore, Coconut also supports implicit operator function partials for arbitrary functions as
```
(. `<name>` <arg>)
(<arg> `<name>` .)
```
based on Coconut's [infix notation](#infix-functions), and functions that test a pattern as
```
(. matches <pattern>)
(. not matches <pattern>)
```
which are for the [`matches`](#matches) operator. For infix functions, `<name>` is the name of the function. Additionally, `` `<name>` `` can instead be a [custom operator](#custom-operators) (in that case, no backticks should be used).

Attribute accesses, method calls, indexes, and iterator indexes can be chained in any order and any number, as in `.name.strip().lower()`, `.items[0].price`, or `.get("xs")$[0]`: the implicit partial applies each of them to its argument in turn, such that `(.a[0].b(x))(obj)` is `obj.a[0].b(x)`. As with a single method call or index, the method arguments and indexes are evaluated when the implicit partial is created, not each time it's called.

In a class, [private names](https://docs.python.org/3/reference/expressions.html#private-name-mangling) work the same way in implicit partials (and in [update sections](#update-sections)) as in any other attribute access: inside `class A`, `(.__x)(obj)` is `obj.__x`, which Python makes `obj._A__x`.

Note that only a method named in the chain can be called: a call right after another call or after an index, as in `.method(x)(y)` or `.[0](x)`, is a syntax error, since it would look like calling the implicit partial itself (which is what `(.method(x))(y)` does). To call what a method call or an index returns, use an [implicit lambda](#implicit-lambdas) instead, as in `(=> _.method(x)(y))`. Likewise, nothing else that can come after an expression, such as [partial application](#partial-application) with `$` or a [`None`-aware operator](#other-none-aware-operators) like `?.`, can go in an implicit partial.

Since an attribute access or indexing implicit partial is a function, an operator applied to one applies to the function itself, not to what it returns:
- `.x == 1` is just `False`, so `filter(.x == 1, xs)` doesn't keep the items whose `x` is `1`.
- Any operator that isn't a comparison, as in `map(.x + 1, xs)`, raises a `TypeError`.
- With `not`, `and`, and `or`, a function is always true, so `filter(.x and .y, xs)` is just `filter(.y, xs)`.
- `.x matches P()` checks whether the function itself is a `P`.
- `(.x + .)`, where the implicit partial is the operand of an operator implicit partial, is `y => (.x) + y`, not a function of an object and what to add to its `x` (use a lambda, `(a, b) => a.x + b`, for that).

All of these (other than an implicit partial on the right of `and` or `or`, as in `key or .x`) show a warning, or an error with [`--strict`](#strict-mode), and all but the ones with `not`, `and`, `or`, or `matches` will be a syntax error in Coconut v4. Use function composition (`(.x) ..> (. == 1)`) or an [implicit lambda](#implicit-lambdas) (`(=> _.x == 1)`) instead (or, to really compare the function itself, put it in parentheses, as in `(.x) == f`).

Type checkers treat these implicit partials like the equivalent lambdas, so a misspelled attribute is an error:

- **Attribute accesses and method calls** are seen that way so long as any method arguments are literals or classes, e.g. `.split(",")` or `.expect_error(ValueError)`. [Pyright](#type-checking) gives them their types from where they're used: in `points |> map$(.x) |> list`, for example, the result is a list of whatever type the points' `x` attribute has (MyPy, which also sees the `attrgetter`, makes it a list of `Any`).
- **Chains** (e.g. `.items[0].name.upper()`), and any other indexing implicit partial with an attribute, more than one index, or iterator indexing (e.g. `.x[0]`, `.[0][1:]`, or `.$[0]`), are seen that way so long as their indices are literals or classes.
- **A single index**, like `.[0]`, gets the type of indexing with that index. On a tuple, that's the type of the item at that index if it's `0`, `1`, `2`, `3`, or `-1`, so `pairs |> map$(.[1])` gets the second items' type, and otherwise `Any`.

At runtime, they're still `operator.attrgetter`, `operator.methodcaller`, or similar objects (or, for a chain that needs more than one of them, their [composition](#function-composition)), which, unlike a lambda, can be pickled (e.g. to send them to another process with [`process_map`](#process_map-and-thread_map)).

_Deprecated: Coconut also supports `obj.` as an implicit partial for `getattr$(obj)`, but its usage is deprecated and will show a warning to switch to `getattr$(obj)` instead._

For a similar syntax for making updated copies of objects, see [update sections](#update-sections).

##### Example

**Coconut:**
```coconut
1 |> "123"[]
mod$ <| 5 <| 3
3 |> (.*2) |> (.+1)
```

**Python:**
```coconut_python
"123"[1]
mod(5, 3)
(3 * 2) + 1
```

### Operator Functions

Coconut uses a simple operator function short-hand: surround an operator with parentheses to retrieve its function. Similarly to iterator comprehensions, if the operator function is the only argument to a function, the parentheses of the function call can also serve as the parentheses for the operator function.

All operator functions also support [implicit partial application](#implicit-partial-application), e.g. `(. + 1)` is equivalent to `(=> _ + 1)`.

##### Rationale

A very common thing to do in functional programming is to make use of function versions of built-in operators: currying them, composing them, and piping them. To make this easy, Coconut provides a short-hand syntax to access operator functions.

##### Full List

```coconut
(::)        => (*its) => flatten(its)  # like a :: b, but not lazy
($)         => (functools.partial)
(.)         => (getattr)
(,)         => (*args) => args  # (but pickleable)
(+)         => (operator.add)
(-)         => # 1 arg: operator.neg, 2 args: operator.sub
(*)         => (operator.mul)
(**)        => (operator.pow)
(/)         => (operator.truediv)
(//)        => (operator.floordiv)
(%)         => (operator.mod)
(&)         => (operator.and_)
(^)         => (operator.xor)
(|)         => (operator.or_)
(<<)        => (operator.lshift)
(>>)        => (operator.rshift)
(<)         => (operator.lt)
(>)         => (operator.gt)
(==)        => (operator.eq)
(<=)        => (operator.le)
(>=)        => (operator.ge)
(!=)        => (operator.ne)
(~)         => (operator.inv)
(@)         => (operator.matmul)
(|>)        => # pipe forward
(|*>)       => # multi-arg pipe forward
(|**>)      => # keyword arg pipe forward
(<|)        => # pipe backward
(<*|)       => # multi-arg pipe backward
(<**|)      => # keyword arg pipe backward
(|?>)       => # None-aware pipe forward
(|?*>)      => # None-aware multi-arg pipe forward
(|?**>)     => # None-aware keyword arg pipe forward
(<?|)       => # None-aware pipe backward
(<*?|)      => # None-aware multi-arg pipe backward
(<**?|)     => # None-aware keyword arg pipe backward
(..), (<..) => # backward function composition
(..>)       => # forward function composition
(<*..)      => # multi-arg backward function composition
(..*>)      => # multi-arg forward function composition
(<**..)     => # keyword arg backward function composition
(..**>)     => # keyword arg forward function composition
(not)       => (operator.not_)
(and)       => # boolean and
(or)        => # boolean or
(is)        => (operator.is_)
(is not)    => (operator.is_not)
(in)        => (x, xs) => x in xs
(not in)    => (x, xs) => x not in xs
(assert)    => def (cond, msg=None) => assert cond, msg  # (but a better msg if msg is None)
(raise)     => def (exc=None, from_exc=None) => raise exc from from_exc  # or just raise if exc is None
# operator functions for multidimensional array concatenation use brackets:
[;]         => def (x, y) => [x; y]
[;;]        => def (x, y) => [x;; y]
...  # and so on for any number of semicolons
# there are two operator functions that don't require parentheses:
.[]         => (operator.getitem)
.$[]        => # iterator slicing operator
```

For an operator function for function application, see [`call`](#call).

Since `(raise)` and `(assert)` are functions, they let you raise an exception or make an assertion anywhere an expression can go. For example,
```coconut
port = config.port ?? (raise)(ConfigError("no port set"))
```
raises `ConfigError` if `config.port` is `None` (and `(raise)(ConfigError("no port set"), err)` does the same as `raise ConfigError("no port set") from err`), and since type checkers know that `(raise)` never returns, they see `port` as an `int`, not an `int | None`.

Though no operator function is available for `await`, an equivalent syntax is available for [pipes](#pipes) in the form of `awaitable |> await`.

##### Example

**Coconut:**
```coconut
(range(0, 5), range(5, 10)) |*> map$(+) |> list |> print
```

**Python:**
```coconut_python
import operator
print(list(map(operator.add, range(0, 5), range(5, 10))))
```

### Update Sections

Coconut supports _update sections_, functions that return an updated copy of an object without mutating it, using the syntax
```
(.<path> <op> <value>)
```
where
- `<path>` is any chain of attribute accesses and/or indexes starting with `.attr` or `.[index]`, such as `.items[0].tags` or `.["scores"][-1]` (as in the `.attr` and `.[index]` [implicit partials](#implicit-partial-application), except that a path can't contain method calls or iterator indexes with `$[...]`, since an updated copy has no way to replace what those return),
- `<op>` is either `=` or any augmented assignment operator (e.g. `+=`, `-=`, `*=`, `??=`, `::=`, `|>=`, or `..>=`), and
- `<value>` is any expression.

For example, `(.pos.x += 1)` is the function that takes `obj` and returns a copy of `obj` whose `pos` is a copy of `obj.pos` whose `x` is `obj.pos.x + 1`. Augmented updates are always relative to the old value and never use in-place operators, such that `(.items += [x])` sets `items` to `old.items + [x]` rather than extending `old.items`.

As with [operator implicit partials](#implicit-partial-application) such as `(.+1)`, update sections require their own parentheses (which is what makes the `=` unambiguous), except that, as with [operator functions](#operator-functions), if an update section is the only argument to a function call or [partial](#partial-application), the parentheses of the call can also serve as the parentheses for the update section, as in `map$(.hp -= 1)`. Also like operator implicit partials, `<value>` is evaluated when the update section is created, not each time it's called.

How each object along the path gets copied depends on its type:
- the attributes of [`data` types](#data) and [`namedtuple`s](https://docs.python.org/3/library/collections.html#collections.namedtuple) are replaced using `._replace` (which also lets their fields be updated by their integer indexes), those of [dataclasses](https://docs.python.org/3/library/dataclasses.html) using `dataclasses.replace`, and those of any object that supports Python 3.13's [`copy.replace`](https://docs.python.org/3/library/copy.html#copy.replace) protocol by defining `__replace__` (on any Python version) using `__replace__`;
- the items of `tuple`s and [`frozendict`s](#frozendict) are updated by making a new tuple or frozendict, and those of `list`s and `dict`s by making a copy of the list or dict (which, for a `dict` or `frozendict`, adds the key if it isn't already there), including slices of `tuple`s and `list`s; and
- any other object is copied with [`copy.copy`](https://docs.python.org/3/library/copy.html#copy.copy), and then the new values are set on that shallow copy, using `setattr` for attributes (which can also add new attributes) and item assignment for items (and, if that sets any of the items of an [array](#numpy-integration) from a library where a shallow copy shares its items with the original, such as an `xarray.DataArray` or a `pytorch` tensor, then the copy is one that doesn't). The exception is that what the `.loc`, `.iloc`, `.at`, and `.iat` of a [`pandas` or `xarray`](#numpy-integration) object give isn't copied, since setting their items is how those of the object itself are set, so `df |> (.loc[0, "a"] = 5)` sets that item of a copy of `df`.

At each step of the path, the object there is copied the way its own type is, such that, if `obj` is a `data` type but `obj.a` is an instance of a normal class, `obj |> (.a.x = 1)` uses `._replace` for `obj` and `copy.copy` for `obj.a`.

- **Nothing is mutated.** Since every object along the path is copied, the original object is never mutated (so update sections are allowed in [`--pure` mode](#pure-mode)), but, as with any shallow copy, the copy shares everything not along the path with the original. Objects that `copy.copy` returns unchanged, such as strings, functions, and classes, can't be updated without mutating them, so trying to update them raises a `TypeError`.
- **Type checking.** Type checkers see the result as having the same type as the object passed in, and check that each attribute along the path exists and that each new value has the type of what it replaces, so `player |> (.hp = "full")` is an error if `hp` is an `int`. An update section that isn't applied to an object right away is only checked when it's the only argument to a call, as in `players |> map$(.hp -= dmg)`, where type checkers get the type of what it updates from the call, and its value doesn't contain `await`, `yield`, or `:=` (or, directly in a class body, is a literal). Otherwise, as in `heal = (.hp += 10)`, type checkers just see a function that returns an object of the same type as its argument.

**Merging updates.** When update sections are used in [pipes](#pipes), Coconut [compiles them inline](#optimizations) rather than creating function objects, and merges consecutive update sections on the same object into a single update, such that `player |> (.pos.x += 1) |> (.hp -= 10)` makes one copy of `player` and one copy of `player.pos`. Consecutive update sections in a [function composition](#function-composition) (composed without stars or `None`-awareness) are merged the same way, at compile time, such that `(.pos.x += 1) ..> (.hp -= 10)` compiles to a single update section.

Merging updates always does exactly what applying them one at a time would, including raising the same error if an update fails, so objects are only copied fewer times where that can't change anything:
- For objects where making a copy might do more than substitute in the new values, the updates are still applied one at a time, such that every intermediate value is still checked. Those are [`match data`](#match-data) types (whose `._replace` checks the new values), namedtuples that define their own `_make`, `__new__`, or `__init__` (which `._replace` goes through on some Pythons), dataclasses (which might define `__post_init__`), and objects defining `__replace__`.
- Consecutive updates under the same attribute or item, as in `player |> (.pos.x += 1) |> (.pos.y += 1)`, only copy it once when getting it gives back exactly what it was set to (which isn't the case for, e.g., properties and slices).
- Since merged updates copy each object only once, a custom `__copy__` method on an updated object is called once per merged pipe or composition rather than once per update section.

##### Rationale

Immutable data types make code much easier to reason about, but they make changing a value nested inside another value painful: `._replace` only works one level deep, so even just incrementing `player.pos.x` requires `player._replace(pos=player.pos._replace(x=player.pos.x + 1))`. Update sections make such updates as easy to write as the mutating assignments they replace, while still producing new objects that are compatible with pipes, partial application, and function composition.

##### Example

**Coconut:**
```coconut
data Point(x: int, y: int)
data Player(name: str, pos: Point, hp: int)

player = Player("Alice", Point(0, 0), 100)
moved = player |> (.pos.x += 1) |> (.hp -= 10)
assert moved == Player("Alice", Point(1, 0), 90)
assert player == Player("Alice", Point(0, 0), 100)  # player is unchanged

heal = (.hp += 10)
assert heal(moved).hp == 100
assert [player, moved] |> map$(.hp -= 1) |> map$(.hp) |> list == [99, 89]

assert (1, 2, 3) |> (.[0] += 10) == (11, 2, 3)
assert {"board": ["", "", ""]} |> (.["board"][2] = "X") == {"board": ["", "", "X"]}

class Config:
    def __init__(self, debug):
        self.debug = debug
config = Config(False)
debug_config = config |> (.debug = True)
assert debug_config.debug and not config.debug  # config is unchanged
```

**Python:**
```coconut_python
import copy

moved = player._replace(pos=player.pos._replace(x=player.pos.x + 1), hp=player.hp - 10)
heal = lambda p: p._replace(hp=p.hp + 10)
damaged = [p._replace(hp=p.hp - 1) for p in [player, moved]]
t = (1, 2, 3)
bumped = (t[0] + 10,) + t[1:]
game = {"board": ["", "", ""]}
fixed = {**game, "board": game["board"][:2] + ["X"] + game["board"][3:]}
debug_config = copy.copy(config)
debug_config.debug = True
```

### Multidimensional Array Literal/Concatenation Syntax

Coconut supports multidimensional array literal and array [concatenation](https://numpy.org/doc/stable/reference/generated/numpy.concatenate.html)/[stack](https://numpy.org/doc/stable/reference/generated/numpy.stack.html) syntax.

By default, all multidimensional array syntax will simply operate on Python lists of lists (or any non-`str` `Sequence`). However, if [`numpy`](#numpy-integration) objects are used, the appropriate `numpy` calls will be made instead. Arrays that implement the [Python array API standard](#numpy-integration) are supported automatically. To give other custom objects multidimensional array concatenation support, define `type(obj).__matconcat__` (should behave as `np.concat`), `obj.ndim` (should behave as `np.ndarray.ndim`), and `obj.reshape` (should behave as `np.ndarray.reshape`).

As a simple example, 2D matrices can be constructed by separating the rows with `;;` inside of a list literal:
```coconut_pycon
>>> [1, 2 ;;
     3, 4]

[[1, 2], [3, 4]]
>>> import numpy as np
>>> np.array([1, 2 ;; 3, 4])
array([[1, 2],
       [3, 4]])
```
As can be seen, `np.array` (or equivalent) can be used to turn the resulting list of lists into an actual array. This syntax works because `;;` inside of a list literal functions as a concatenation/stack along the `-2` axis (with the inner arrays being broadcast to `(1, 2)` arrays before concatenation). Note that this concatenation is done entirely in Python lists of lists here, since the `np.array` call comes only at the end.

In general, the number of semicolons indicates the dimension from the end on which to concatenate. Thus, `;` indicates concatenation along the `-1` axis, `;;` along the `-2` axis, and so on. Before concatenation, arrays are always broadcast to a shape which is large enough to allow the concatenation. Thus, if `a` is a two-dimensional array, `[a ; 0]` adds a column of zeros to it, and `[a ;; 0]` a row of them: whatever has a length of 1 along an axis (or doesn't have that axis) is repeated along it to match the others, except along the axis of the concatenation. As in `a + 0`, Python numbers take on the type of the arrays that they're next to, as long as they fit in it, so `[a ; 0]` is an array of `float32`s if `a` is.

Thus, if `a` is a `numpy` array, `[a; a]` is equivalent to `np.concatenate((a, a), axis=-1)`, while `[a ;; a]` would be equivalent to a version of `np.concatenate((a, a), axis=-2)` that also ensures that `a` is at least two dimensional. For normal lists of lists, the behavior is the same for arrays whose rows all have the same length, but is implemented without any `numpy` calls, and uneven rows are fine too, as in `[1, 2 ;; 3] == [[1, 2], [3]]`, where `numpy` would raise an error. That's why lists are only repeated along the axes before the one of the concatenation: `[[[1, 2], [3, 4]] ; 0] == [[1, 2, 0], [3, 4, 0]]`, but `[[[1, 2], [3, 4]] ;; 0] == [[1, 2], [3, 4], [0]]`.

If multiple different concatenation operators are used, the operators with the least number of semicolons will bind most tightly. Thus, you can write a 3D array literal as:
```coconut_pycon
>>> [1, 2 ;;
     3, 4
     ;;;
     5, 6 ;;
     7, 8]

[[[1, 2], [3, 4]], [[5, 6], [7, 8]]]
```

_Note: the [operator functions](#operator-functions) for multidimensional array concatenation are spelled `[;]`, `[;;]`, etc. (with any number of semicolons). The [implicit partials](#implicit-partial-application) are similarly spelled `[. ; x]`, `[x ; .]`, etc._

##### Comparison to Julia

Coconut's multidimensional array syntax is based on that of [Julia](https://docs.julialang.org/en/v1/manual/arrays/#man-array-literals). The primary difference between Coconut's syntax and Julia's syntax is that multidimensional arrays are row-first in Coconut (following `numpy`), but column-first in Julia. Thus, `;` is vertical concatenation in Julia but **horizontal concatenation** in Coconut and `;;` is horizontal concatenation in Julia but **vertical concatenation** in Coconut.

##### Examples

**Coconut:**
```coconut_pycon
>>> [[1;;2] ; [3;;4]]
[[1, 3], [2, 4]]
```
_Array literals can be written in column-first order if the columns are first created via vertical concatenation (`;;`) and then joined via horizontal concatenation (`;`)._

```coconut_pycon
>>> [range(3) |> list ;; x+1 for x in range(3)]
[[0, 1, 2], [1, 2, 3]]
```
_Arbitrary expressions, including comprehensions, are allowed in multidimensional array literals._

```coconut_pycon
>>> import numpy as np
>>> a = np.array([1, 2 ;; 3, 4])
>>> [a ; a]
array([[1, 2, 1, 2],
       [3, 4, 3, 4]])
>>> [a ;; a]
array([[1, 2],
       [3, 4],
       [1, 2],
       [3, 4]])
>>> [a ;;; a]
array([[[1, 2],
        [3, 4]],

       [[1, 2],
        [3, 4]]])
>>> [a ; 0]
array([[1, 2, 0],
       [3, 4, 0]])
```
_General showcase of how the different concatenation operators work using `numpy` arrays._

**Python:** _The equivalent Python array literals can be seen in the printed representations in each example._

### Lazy Lists

Coconut supports the creation of lazy lists, where the contents in the list will be treated as an iterator and not evaluated until they are needed. Unlike normal iterators, however, lazy lists can be iterated over multiple times and still return the same result. Lazy lists can be created in Coconut simply by surrounding a comma-separated list of items with `(|` and `|)` (so-called "banana brackets") instead of `[` and `]` for a list or `(` and `)` for a tuple.

Lazy lists use [reiterable](#reiterable) under the hood to enable them to be iterated over multiple times. Lazy lists will even continue to be reiterable when combined with [lazy chaining](#iterator-chaining).

Like normal lists, lazy lists can have starred items, as in `(| 0, *xs, 3 |)`. `xs` isn't evaluated until its first item is needed, and is only iterated over as far as needed, as with [`::`](#iterator-chaining), so it can be infinite or refer to the lazy list itself. Unlike with `::`, that's also the case if it's just a variable name, so `xs = (| 0, *xs |)` refers to itself rather than to the previous value of `xs`.

Lazy lists can also be created with comprehensions, as in `(| f(x) for x in xs |)`, which can use everything that other comprehensions can, including several `for` and `if` clauses, [pattern-matching `for` clauses](#match-comprehensions), and [unpacking](https://peps.python.org/pep-0798/) (`(| *xs for xs in xss |)`). `(| f(x) for x in xs |)` is similar to `reiterable(f(x) for x in xs)`, except that nothing in a lazy list comprehension is evaluated until its first item is needed, including `xs`, which a generator expression would evaluate immediately. Since they're only evaluated once they're needed, lazy lists (and [lazy chains](#iterator-chaining)) can't use `await`, `async for`, or `yield`.

As with lambdas, the expressions in a lazy list look up the names in them when they're evaluated, rather than when the lazy list is created, and, in a class body, can't see variables defined in the class body.

The exception is that, like a [statement lambda](#statement-lambdas), a lazy list (or [lazy chain](#iterator-chaining)) in a comprehension keeps the values that the comprehension's variables have when the lazy list is created. Thus, each list in `[(| x, x * 10 |) for x in xs]` and `[[x] :: [x * 10] for x in xs]` has its own `x`, no matter when it's evaluated, and so do any lambdas in a lazy list, as in `[(| () => x |) for x in xs]`, whereas the lambdas in `[(() => x) for x in xs]` all use the last `x` (which Coconut warns about, or, with [`--strict`](#strict-mode), raises an error for). This only applies to the variables that a comprehension's `for` clauses bind, not to ordinary variables, such as those of a `for` loop and those that an assignment expression assigns to.

##### Rationale

Lazy lists, where sequences are only evaluated when their contents are requested, are a mainstay of functional programming, allowing for dynamic evaluation of the list's contents.

##### Example

**Coconut:**
```coconut
(| print("hello,"), print("world!") |) |> consume

squares = (| x**2 for x in count() |)
squares$[:4] |> list |> print
squares$[:4] |> list |> print  # the same squares, which are only computed once

fibs = (| 0, 1, *map((+), fibs, fibs$[1:]) |)
fibs$[:10] |> list |> print
```

**Python:**
_Can't be done without a complicated iterator comprehension in place of the lazy list. See the compiled code for the Python syntax._

### Match Comprehensions

Coconut supports [pattern-matching](#match) in comprehensions, where the pattern is matched against each item in the iterable. The syntax is
```coconut
[<expr> [match] for <pattern> in <iterable>]
```
which is equivalent to
```coconut
[(def (<pattern>) => <expr>)(item) for item in <iterable>]
```

The `match` keyword is optional, just as in [`match for`](#match-for) loops. Match comprehensions work with all comprehension types: list, set, dict, generator, and [lazy list](#lazy-lists) comprehensions, as well as their [unpacking](https://peps.python.org/pep-0798/) forms (e.g. `[*xs for Pair(_, xs) in pairs]`). If the pattern does not match an element, a [`MatchError`](#matcherror) is raised.

Pattern-matching `for` clauses can also be freely mixed with normal `for` and `if` clauses in any order, as in `[a + i for Pair(a, b) in pairs if a > 0 for i in range(b)]`, with the variables bound by the pattern available in the result expression and in all subsequent clauses. Expressions in the pattern can use any variables that are available where the comprehension is, such as the parameters of a lambda around it, as well as those bound by earlier clauses in the same comprehension, as in `[(x, y) for x in xs for (==x, y) in pairs]`. Note that a `for` clause is only treated as a pattern-matching `for` clause if it uses the `match` keyword (`match for <pattern> in <iterable>`) or its target isn't a valid Python assignment target.

Pattern-matching can also be used in the `async for` clauses of asynchronous comprehensions, as in `[a + b async for Pair(a, b) in aiter_pairs()]`, with both `async match for` and `match async for` allowed as explicit syntaxes, just as in [`async for` loops](#match-for).

##### Example

**Coconut:**
```coconut
data Pair(a, b)
pairs = [Pair(1, 2), Pair(3, 4)]
result = [a + b for Pair(a, b) in pairs]
```

**Python:**
```python
# using coconut's Pair data type
result = []
for p in pairs:
    match p:
        case Pair(a, b):
            result.append(a + b)
        case _:
            raise MatchError(...)
```

### Enhanced Type Annotation

Since Coconut syntax is a superset of the latest Python 3 syntax, it supports [Python 3 function type annotation syntax](https://peps.python.org/pep-0484/) and [Python 3.6 variable type annotation syntax](https://peps.python.org/pep-0526/). By default, Coconut compiles all type annotations into Python-2-compatible type comments. If you want to keep the type annotations instead, simply pass a `--target` that supports them.

Since not all supported Python versions support the [`typing`](https://docs.python.org/3/library/typing.html) module, Coconut provides the [`TYPE_CHECKING`](#type_checking) built-in for hiding your `typing` imports and `TypeVar` definitions from being executed at runtime. Coconut will also automatically use [`typing_extensions`](https://pypi.org/project/typing-extensions/) over `typing` objects at runtime when importing them from `typing`, even when they aren't natively supported on the current Python version (this works even if you just do `import typing` and then `typing.<Object>`).

Furthermore, Coconut backports Python 3.14's [lazy evaluation of annotations](https://peps.python.org/pep-0649/): annotations aren't evaluated when a function, class, or module is defined, which lets them refer to names that are only defined later, such as a class defined further down.

- **When they're evaluated.** That's the first time something accesses `__annotations__` (e.g. [`typing.get_type_hints`](https://docs.python.org/3/library/typing.html#typing.get_type_hints), [`inspect.signature`](https://docs.python.org/3/library/inspect.html#inspect.signature), or [`dataclasses`](https://docs.python.org/3/library/dataclasses.html)). They're evaluated in the scope where they were written (including names defined in enclosing functions and in class bodies). As in Python 3.14, an annotation that's just a string, as in `x: "T"`, stays that string. A decorator that looks at the annotations of the function that it's decorating (e.g. [`functools.singledispatch`](https://docs.python.org/3/library/functools.html#functools.singledispatch)'s `register`) gets the same thing.
- **Annotations that can't be evaluated yet.** The one difference from Python 3.14 is that an annotation that can't be evaluated yet (e.g. because it refers to a name that hasn't been defined yet) is left as a string, as it would be with [`from __future__ import annotations`](https://peps.python.org/pep-0563/), rather than raising an error, and evaluated again the next time `__annotations__` is accessed. That way, code that accesses annotations early (e.g. `dataclasses` on a class that refers to itself) still works on older versions of Python, which don't have Python 3.14's tools for handling such annotations.
- **Targets.** This works on every target that keeps annotations: for functions, that's any Python 3 target; for classes and modules, it's every target.

If you'd rather have your annotations stay strings, use `from __future__ import annotations`, which Coconut respects on every target. If you'd rather have them evaluated eagerly when they're defined, as Python 3.13 and earlier do by default, pass `--no-wrap-types` (which leaves only the types of a [`data`](#data) type's fields that refer to the `data` type itself, or to a later variant of the [`union`](#union) that it's in, as strings, as neither exists yet). On `--target 3.14` and above, Python's own lazy annotations are used, so `--no-wrap-types` does nothing.

Additionally, Coconut adds special syntax for making type annotations easier and simpler to write. When inside of a type annotation, a `type` statement (see below), or a [type expression](#type-expressions), Coconut treats certain syntax constructs differently, compiling them to type annotations instead of what they would normally represent. Specifically, Coconut applies the following transformations:
```coconut
A | B
    => typing.Union[A, B]
(A; B)
    => typing.Tuple[A, B]
(A;)
    => typing.Tuple[A]
(;)
    => typing.Tuple[()]
A?
    => typing.Optional[A]
A[]
    => typing.Sequence[A]
A$[]
    => typing.Iterable[A]
() -> <ret>
    => typing.Callable[[], <ret>]
<arg> -> <ret>
    => typing.Callable[[<arg>], <ret>]
(<args>) -> <ret>
    => typing.Callable[[<args>], <ret>]
-> <ret>
    => typing.Callable[..., <ret>]
(<args>, **<ParamSpec>) -> <ret>
    => typing.Callable[typing.Concatenate[<args>, <ParamSpec>], <ret>]
async (<args>) -> <ret>
    => typing.Callable[[<args>], typing.Awaitable[<ret>]]
```
where `typing` is Python's [`typing` module](https://docs.python.org/3/library/typing.html). For more information on the Callable syntax, see [PEP 677](https://peps.python.org/pep-0677), which Coconut fully supports.

The parameters of a function type are only types, so they can't have names or defaults: `(x: int) -> str` and `(x: int = 1) -> str` are errors, and so is `(*args: int) -> str`. To require that a function can be called with particular names, or without some of its arguments, use a [`typing.Protocol`](https://docs.python.org/3/library/typing.html#callback-protocols) with a `__call__` method instead. (The `type(...) -> <type>` signatures of [`case def`](#case-functions) are different: their parameters are written like a function's.)

`async A -> B` is the type of anything that can be called to get something to await, including functions that return e.g. a `Future`, so it's the type to use for a function that only awaits what it gets. `asyncio.run`, `asyncio.create_task`, and `TaskGroup.create_task` need a coroutine, which is what calling an `async def` function gives, so to pass what a function returns to one of those, use `A -> Coroutine[Any, Any, B]` (with `Coroutine` from `collections.abc`) instead.

`A$[]` is also the type to give what's lazy but isn't an iterator, such as a [lazy list](#lazy-lists), a [chain](#iterator-chaining), an [iterator slice](#iterator-slicing), or what most of Coconut's [built-ins for working with iterators](#built-ins-for-working-with-iterators) give. Everything that takes an iterable takes these, but `next` needs an `iter` around them, so type checkers don't accept `Iterator[A]` as their type.

`(;)` is the type of an empty tuple, as in `def f(x: str) -> (;)`, `int | (;)`, `dict[str, (;)]`, or `() -> (;)`, a function that takes no arguments and returns an empty tuple (while `(;) -> int` and `((;)) -> int` take an empty tuple as their one argument). As in Python, `()` in a type annotation is just the value `()`, which isn't a type, so Coconut warns about it (or raises an error with [`--strict`](#strict-mode)) if it's part of a type in Coconut's syntax, as in `()?` or `() -> ()`, if it's in a `|`, or if it's an annotation in a function signature that also has type annotations. Add a `# NOQA` comment to dismiss the warning.

Since Coconut's syntax is the idiomatic way to write these types, [`--strict`](#strict-mode) disallows writing the `typing` forms that these compile to in type annotations, `type` statements, and [type expressions](#type-expressions) (wherever they're imported from, including `typing_extensions` and, for `Callable`, `Sequence`, and `Iterable`, `collections.abc`), and the error says what to write instead, as in `int?` for `Optional[int]` or `(int -> str)?` for `Optional[Callable[[int], str]]`. Variadic tuples like `Tuple[int, ...]`, which have no such syntax, and uses outside of them, as in `cast(Optional[int], x)`, are fine, as is any annotation with a `# NOQA` comment.

Additionally, many of Coconut's [operator functions](#operator-functions) will compile into equivalent [`Protocol`s](https://docs.python.org/3/library/typing.html#typing.Protocol) instead when inside a type annotation, `type` statement, or type expression. See below for the full list and specification.

_Note: The transformation to `Union` is not done on `--target 3.10` and above, as Python 3.10 has native [PEP 604](https://peps.python.org/pep-0604/) support._

Outside of type annotations, `type` statements, [type expressions](#type-expressions), and type parameters, `|` is Python's own operator, since Coconut can't tell whether it's between types or between, e.g., ints or sets. The exceptions are the type in a call of `isinstance`, `issubclass`, or `typing.cast`, and the value of a variable annotated as a `typing.TypeAlias`, where `A | B` works on every target, as in `isinstance(x, A | B)`, ``x `isinstance` (A | B)``, `xs |> filter$(isinstance$(?, A | B))`, `cast(A | B, x)`, or `AB: TypeAlias = A | B`. Anywhere else, `A | B` needs Python 3.10+ at runtime. On targets below 3.10, use a [type alias or type expression](#type-expressions) instead, as in `class ABox(Box[type A | B])`, which [`isinstance` and `issubclass`](#isinstance-and-issubclass) accept too.

In a type annotation, `|` is still Python's own operator where it might not be between types, namely inside a call, a subscript, or the metadata of an `Annotated`, as in `Annotated[int, re.I | re.M]` (or `Annotated[str, Field(flags=re.I | re.M)]`). `|` between types works there too, on every target.

Coconut also supports special syntax for annotating variadic arguments with [`typing.Unpack`](https://docs.python.org/3/library/typing.html#typing.Unpack):
```coconut
def f(*args: *<TypeVarTuple>)
    => def f(*args: typing.Unpack[<TypeVarTuple>])
def f(**kwargs: **<TypedDict>)
    => def f(**kwargs: typing.Unpack[<TypedDict>])
```
The first form is [PEP 646](https://peps.python.org/pep-0646/) syntax, which Coconut supports on all targets (and compiles to native syntax on `--target 3.11` and above), while the second is used to type `**kwargs` with a `TypedDict` as in [PEP 692](https://peps.python.org/pep-0692/). Similarly, starred `TypeVarTuple`s in subscripts inside of type annotations or class bases (e.g. `class Array(Generic[*Shape])` or `def f(x: tuple[int, *Shape])`) are compiled to `typing.Unpack[Shape]` on targets below 3.11, as are those in Coconut's tuple and `Callable` syntax (e.g. `(int; *Shape)` or `(int, *Shape) -> str`), which compiles to such subscripts.

To use these transformations in a [type alias](https://peps.python.org/pep-0484/#type-aliases), use the syntax
```
type <name> = <type>
```
which will allow `<type>` to include Coconut's special type annotation syntax and type `<name>` as a [`typing.TypeAlias`](https://docs.python.org/3/library/typing.html#typing.TypeAlias). If you try to instead just do a naked `<name> = <type>` type alias, Coconut won't be able to tell you're attempting a type alias and thus won't apply any of the above transformations (though `<name> = type <type>`, using a [type expression](#type-expressions), works).

Such type alias statements—as well as all `class`, `data`, and function definitions in Coconut—also support Coconut's [type parameter syntax](#type-parameter-syntax), allowing you to do things like `type OrStr[T] = T | str`.

As with Python 3.12's `type` statement, the value of a type alias is only evaluated when it's first accessed, so type aliases can refer to themselves or to things that are defined later (e.g. `type Tree = int | list[Tree]`).

- **At runtime**, a type alias is a [`typing.TypeAliasType`](https://docs.python.org/3/library/typing.html#typing.TypeAliasType) on Python 3.12+ and, before that, an object that works the same way: its value is `.__value__` (evaluated the first time it's accessed), its type parameters are `.__type_params__`, and it can be subscripted (if it has type parameters), combined with `|`, and pickled.
- **For type checkers**, it's a `type` statement or, on targets below 3.12, a [`typing_extensions.TypeAliasType`](https://typing-extensions.readthedocs.io/en/latest/#typing_extensions.TypeAliasType), which they treat the same way.
- **With `--no-wrap-types`**, the value is instead evaluated right away, as with any other assignment. So on targets below 3.12 the type alias is just its value, with no `.__value__`, and type checkers see a plain [`typing.TypeAlias`](https://docs.python.org/3/library/typing.html#typing.TypeAlias), whose type parameters are only the ones that its value uses, in the order that it uses them in.

To use Coconut's type syntax outside of type annotations, you can use a type alias or, without having to name the type, a [type expression](#type-expressions):

- **To check whether something is of that type**, pass the type alias itself to [`isinstance`](#isinstance-and-issubclass), or use it in a [class pattern](#match), as long as the type is one that `isinstance` accepts.
- **Where a type is expected**, pass the type alias itself, as in `cast(P, x)` for `type P = (int; str)`, which type checkers understand (at runtime, `typing.cast` ignores its first argument), rather than `P.__value__`, which type checkers reject there.
- **To write a function that takes any type like that**, annotate the parameter with [`TypeForm`](https://peps.python.org/pep-0747/) (in `typing` on Python 3.15+ and in `typing_extensions` on Python 3.9+), as in `def decode[A](tp: TypeForm[A], x: object) -> A`, since type checkers only accept classes, not type aliases, for `type[A]`.
- **For the `typing` form itself at runtime** (e.g. to inspect it or to check values against it), use `.__value__`: `P.__value__` is `typing.Tuple[int, str]`. Since Coconut can't provide all of `typing` at runtime below Python 3.5, that only works on Python 3.5 and above.

##### Supported Protocols

Using Coconut's [operator function](#operator-functions) syntax inside of a type annotation, `type` statement, or [type expression](#type-expressions) will instead produce a [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol) corresponding to that operator (or raise a syntax error if no such `Protocol` is available). All available `Protocol`s are listed below.

For the operator functions
```
(+)
(*)
(**)
(/)
(//)
(%)
(&)
(^)
(|)
(<<)
(>>)
(@)
(<)
(<=)
(>)
(>=)
```
the resulting `Protocol` is
```coconut
class SupportsOp[T, U, V](Protocol):
    def __op__(self: T, other: U) -> V:
        raise NotImplementedError(...)
```
where `__op__` is the magic method corresponding to that operator.

For the operator function `(-)`, the resulting `Protocol` is:
```coconut
class SupportsMinus[T, U, V](Protocol):
    def __sub__(self: T, other: U) -> V:
        raise NotImplementedError
    def __neg__(self: T) -> V:
        raise NotImplementedError
```

For the operator function `(~)`, the resulting `Protocol` is:
```coconut
class SupportsInv[T, V](Protocol):
    def __invert__(self: T) -> V:
        raise NotImplementedError(...)
```

For anything that can be sorted, use `(<)`, which is all that `sorted` needs (type checkers accept it for `min` and `max` too), as in
```coconut
def smallest[T <: (<)](xs: T[]) -> T = min(xs)
def sort_on[T, K <: (<)](xs: T$[], key: T -> K) -> list[T] = sorted(xs, key=key)
```
where `smallest([2, 1])` and `smallest(["b", "a"])` are fine, but `smallest([1, None])` is a type error.

##### `List` vs. `Sequence`

Importantly, note that `T[]` does not map onto `typing.List[T]` but onto `typing.Sequence[T]`. This allows the resulting type to be covariant, such that if `U` is a subtype of `T`, then `U[]` is a subtype of `T[]`. Additionally, `Sequence[T]` allows for tuples, and when writing in an idiomatic functional style, assignment should be rare and tuples should be common. Using `Sequence` covers both cases, accommodating tuples and lists and preventing indexed assignment. When an indexed assignment is attempted into a variable typed with `Sequence`, type checkers will report an error, e.g. for MyPy:

```coconut
foo: int[] = [0, 1, 2, 3, 4, 5]
foo[0] = 1   # MyPy error: "Unsupported target for indexed assignment"
```

If you want a list instead (e.g. if you want to support indexed assignment), use Python's own syntax for it: `foo: list[<type>]`.

_Note: To easily view your defined types, see [`reveal_type` and `reveal_locals`](#reveal_type-and-reveal_locals)._

##### Example

**Coconut:**
```coconut
def int_map(
    f: int -> int,
    xs: int[],
) -> int[] =
    xs |> map$(f) |> list

type CanAddAndSub = (+) &: (-)
```

**Python:**
```coconut_python
import typing  # unlike this typing import, Coconut produces universal code

def int_map(
    f,  # type: typing.Callable[[int], int]
    xs,  # type: typing.Sequence[int]
):
    # type: (...) -> typing.Sequence[int]
    return list(map(f, xs))

T = typing.TypeVar("T", infer_variance=True)
U = typing.TypeVar("U", infer_variance=True)
V = typing.TypeVar("V", infer_variance=True)
class CanAddAndSub(typing.Protocol, typing.Generic[T, U, V]):
    def __add__(self: T, other: U) -> V:
        raise NotImplementedError
    def __sub__(self: T, other: U) -> V:
        raise NotImplementedError
    def __neg__(self: T) -> V:
        raise NotImplementedError
```

All of these except for `(<)`, `(<=)`, `(>)`, and `(>=)` are [`@runtime_checkable`](https://docs.python.org/3/library/typing.html#typing.runtime_checkable), so they can be used with [`isinstance`](#isinstance-and-issubclass) and in [class patterns](#match), as can any [intersections](#protocol-intersection) of them, as in `isinstance(x, :type (+) &: (*))`. As with any other `Protocol`, that only checks whether the methods exist, not what they accept or return. So `"a"` passes the check for `(*)`, since `"a" * 2` works, and `{1}` doesn't pass the one for `(-)`, since sets don't have a `__neg__`. Every object in Python has the methods for `(<)`, `(<=)`, `(>)`, and `(>=)`, even if all they do is say that they don't support what they're given, so checking for one of those would always pass, and raises a `TypeError` instead.

### Type Expressions

Coconut lets you use a type anywhere that you can use a value with the syntax
```
type <type>
```
where `<type>` can use Coconut's [enhanced type annotation syntax](#enhanced-type-annotation), as in `cast(type int?, x)`. To type checkers, a type expression is just `<type>` itself, so it can go wherever they expect a type outside of a type annotation, such as in a call of `cast`, `assert_type`, or `TypeVar`, or in the type arguments of a base class (one exception is that Pyright doesn't allow anything but a class in a call of `NewType`).

At runtime, a type expression is a type alias, the same thing that a `type <name> = <type>` statement makes, just without needing a name. Thus, as with any [type alias](#enhanced-type-annotation), the type is only evaluated when it's needed: the first time its `.__value__` is accessed. That means a type expression can use things that are only defined later, including the very class that it's a part of, as in `class Node(Box[type Node?])`, that types only imported for type checkers inside of an `if TYPE_CHECKING:` are fine as long as nothing accesses `.__value__`, and that any variables used will have whatever values they have by then (though the variables of lambdas and comprehensions stay the same, as in `[type t? for t in types]`). Unlike with a `type` statement, that's even true when passing `--no-wrap-types`.

The type goes on for as long as it would in a type annotation, so `type A | B` is the type `A | B`, and anything after that is ordinary code, as in `type int? if is_optional else type int`. In a type annotation, a `type` statement, or another type expression, `type` isn't needed, and is an error. It's also an error for an entire base class to be a type expression, as in `class T(type Box[T])`, since Python needs to know what `Box` is right away. Only use `type` in its type arguments instead, as in `class T(Box[type T?])`. Note that, without `type`, Coconut's type syntax means something else there, just as it would in any other expression: in `class T(Box[() -> int])`, for example, `() -> int` is a lambda (which Coconut warns about).

Since all valid Python is valid Coconut, `type` is still the built-in wherever what's after it could also come after any other name. In particular, `type (x)` calls `type`, `type [x]` subscripts it, and `type -x` subtracts from it, though what comes after the parentheses can still make it a type expression, as in `type (int; str)` or `type (int) -> str`. For a type that starts that way, use `:type` instead, as in `:type (+)` or `:type (int -> str)[]`. Coconut warns about `type (+)`, `type (<type>)[]`, and `type (<type>)$[]`, which call the built-in. In a subscript, where `[:` starts a slice, `:type` needs parentheses around it, as in `Box[(:type (+))]` (Coconut warns about `Box[:type (int)]`, too).

##### Example

**Coconut:**
```coconut
from typing import Any, cast

class Parser[T]:
    def __init__(self, parse: str -> T):
        self.parse = parse

# the type of what's parsed uses the class that's being defined
class TreeParser(Parser[type (int; TreeParser[])])

def get_port(config: dict[str, Any]) -> int? =
    cast(type int?, config.get("port"))
```

**Python:**
```coconut_python
from typing import Any, Callable, Optional, Sequence, Tuple, cast

class Parser[T]:
    def __init__(self, parse: Callable[[str], T]):
        self.parse = parse

# the type of what's parsed uses the class that's being defined
type TreeParserType = Tuple[int, Sequence[TreeParser]]
class TreeParser(Parser[TreeParserType]):
    pass

def get_port(config: dict[str, Any]) -> Optional[int]:
    return cast("Optional[int]", config.get("port"))
```

### Keyword Argument Name Elision

When passing in long variable names as keyword arguments of the same name, Coconut supports the syntax
```coconut
f(long_variable_name=)
```
as a shorthand for
```coconut
f(long_variable_name=long_variable_name)
```

Such syntax is also supported in [partial application](#partial-application), [anonymous `namedtuple`s](#anonymous-namedtuples), and [`class`/`data`/anonymous `namedtuple` patterns](#match).

_Deprecated: Coconut also supports `f(...=long_variable_name)` as an alternative shorthand syntax._

##### Example

**Coconut:**
```coconut
really_long_variable_name_1 = get_1()
really_long_variable_name_2 = get_2()
main_func(
    really_long_variable_name_1=,
    really_long_variable_name_2=,
)
```

**Python:**
```coconut_python
really_long_variable_name_1 = get_1()
really_long_variable_name_2 = get_2()
main_func(
    really_long_variable_name_1=really_long_variable_name_1,
    really_long_variable_name_2=really_long_variable_name_2,
)
```

### Anonymous Namedtuples

Coconut supports anonymous [`namedtuple`](https://docs.python.org/3/library/collections.html#collections.namedtuple) literals, such that `(a=1, b=2)` can be used just as `(1, 2)`, but with added names. Anonymous `namedtuple`s are always pickleable and support [`__match_args__`](https://peps.python.org/pep-0622/) on all Python versions.

The syntax for anonymous namedtuple literals is:
```coconut
(<name> [: <type>] = <value>, ...)
```
where, if `<type>` is given for any field, [`typing.NamedTuple`](https://docs.python.org/3/library/typing.html#typing.NamedTuple) is used instead of `collections.namedtuple`. As with any other `namedtuple`, the names of the fields can't start with an underscore, and each one has to be different.

When compiling for Python 3.6 and higher (e.g. with `--target sys`), type checkers see the fields of anonymous `namedtuple`s, with the types of their values, so `(a=1, b="x").b` is a `str` (and `(a=1).c` is an error); on lower targets, type checkers see a plain `tuple`.

Anonymous `namedtuple`s also support [keyword argument name elision](#keyword-argument-name-elision).

##### `_namedtuple_of`

On Python versions `>=3.6`, `_namedtuple_of` is provided as a built-in that can mimic the behavior of anonymous namedtuple literals such that `_namedtuple_of(a=1, b=2)` is equivalent to `(a=1, b=2)`. Since `_namedtuple_of` is only available on Python 3.6 and above, however, it is generally recommended to use anonymous namedtuple literals instead, as they work on any Python version.

_`_namedtuple_of` is just provided to give namedtuple literals a representation that corresponds to an expression that can be used to recreate them._

##### Example

**Coconut:**
```coconut
users = [
    (id=1, name="Alice"),
    (id=2, name="Bob"),
]
```

**Python:**
```coconut_python
from collections import namedtuple

users = [
    namedtuple("_", "id, name")(1, "Alice"),
    namedtuple("_", "id, name")(2, "Bob"),
]
```

### Implicit Function Application and Coefficients

Coconut supports implicit function application of the form `f x y`, which is compiled to `f(x, y)` (note: **not** `f(x)(y)` as is common in many languages with automatic currying).

Additionally, if the first argument is not callable, and is instead an `int`, `float`, `complex`, or [`numpy`](#numpy-integration) object, then the result is multiplication rather than function application, such that `2 x` is equivalent to `2*x`.

Though the first item may be any atom, following arguments are highly restricted, and must be:
- variables/attributes (e.g. `a.b`),
- literal constants (e.g. `True`),
- number literals (e.g. `1.5`) (and no binary, hex, or octal), or
- one of the above followed by an exponent (e.g. `a**-5`).

For example, `(f .. g) x 1` will work, but `f x [1]`, `f x (1+2)`, and `f "abc"` will not.

Implicit function application and coefficient syntax is only intended for simple use cases. For more complex cases, use the standard multiplication operator `*`, standard function application, or [pipes](#pipes).

Implicit function application and coefficient syntax has a lower precedence than `**` but a higher precedence than unary operators. As a result, `2 x**2 + 3 x` is equivalent to `2 * x**2 + 3 * x`.

Due to potential confusion, some syntactic constructs are explicitly disallowed in implicit function application and coefficient syntax. Specifically:
- Strings are disallowed as arguments in implicit function application / coefficient syntax (so `f "abc"` will not work) due to conflicting with [Python's implicit string concatenation](https://stackoverflow.com/questions/18842779/string-concatenation-without-operator), though the first item can start with one, as in `"abc".find x`.
- Multiplying two or more numeric literals with implicit coefficient syntax is prohibited, so `10 20` is not allowed.
- `await` is not allowed in front of implicit function application and coefficient syntax. To use `await`, simply parenthesize the expression, as in `await (f x)`.
- Implicit function application and coefficient syntax between items on separate lines in brackets gives a warning (an error with [`--strict`](#strict-mode)), since it's much more likely to be a missing `,` (as in a list with `a` and `b` on separate lines, but no `,` after `a`, which would otherwise be `[a(b)]`). To call a function that way, put the function and its arguments on the same line.

_Note: implicit function application and coefficient syntax is disabled when [using Coconut in `xonsh`](#xonsh-support) due to conflicting with console commands._

##### Examples

**Coconut:**
```coconut
def f(x, y) = (x, y)
print(f 5 10)
```

```coconut
def p1(x) = x + 1
print <| p1 5
```

```coconut
quad = 5 x**2 + 3 x + 1
```

**Python:**
```coconut_python
def f(x, y): return (x, y)
print(f(5, 10))
```

```coconut_python
def p1(x): return x + 1
print(p1(5))
```

```coconut_python
quad = 5 * x**2 + 3 * x + 1
```

### Alternative Ternary Operator

Python supports the ternary operator syntax
```coconut_python
result = if_true if condition else if_false
```
which, since Coconut is a superset of Python, Coconut also supports.

However, Coconut also provides an alternative syntax that uses the more conventional argument ordering as
```
result = if condition then if_true else if_false
```
making use of the Coconut-specific `then` keyword ([though Coconut still allows `then` as a variable name](#handling-keywordvariable-name-overlap)).

##### Example

**Coconut:**
```coconut
value = (
    if should_use_a() then a
    else if should_use_b() then b
    else if should_use_c() then c
    else fallback
)
```

**Python:**
```coconut_python
value = (
    a if should_use_a() else
    b if should_use_b() else
    c if should_use_c() else
    fallback
)
```

### Set Literals

Coconut allows an optional `s` to be prepended in front of Python set literals. While in most cases this does nothing, in the case of the empty set it lets Coconut know that it is an empty set and not an empty dictionary. Set literals also support unpacking syntax (e.g. `s{*xs}`).

Additionally, Coconut also supports replacing the `s` with `fs` (or `sf`) to generate a `frozenset` or an `m` to generate a Coconut [`multiset`](#multiset). Just `f` also generates a `frozenset` when given set items (e.g. `f{1, 2}`), but since `f{k: v}` is a [`frozendict`](#dict-literals), `f{}` as an empty `frozenset` is deprecated (Coconut warns about it, or, with [`--strict`](#strict-mode), disallows it), so use `fs{}` instead. Like the other letters in Coconut's collection literals, these letters aren't case-sensitive, and they must come right before the `{`.

The same letters also work in [set patterns](#match), e.g. `fs{1, *_}` to match a `frozenset` that contains `1`.

##### Example

**Coconut:**
```coconut
empty_frozen_set = fs{}
```

**Python:**
```coconut_python
empty_frozen_set = frozenset()
```

### Dict Literals

Mirroring [set literals](#set-literals), Coconut allows an optional `d` to be prepended in front of Python dictionary literals and dictionary comprehensions (e.g. `d{}` or `d{k: v for k, v in items}`), which just makes it explicit that they're dictionaries.

Replacing the `d` with `fd` (or `df`) instead generates a [`frozendict`](#frozendict), which Coconut provides on all Python versions, e.g. `fd{"a": 1}` or `fd{}`. Since a set literal can't contain `k: v` items, just `f` also generates a `frozendict` when given dictionary items (e.g. `f{"a": 1, **rest}`), though `f{}` is still an empty `frozenset` (for now; see [set literals](#set-literals)).

Combining letters for different kinds of collections (e.g. `ds{}`) is a syntax error.

##### Example

**Coconut:**
```coconut
config = fd{"debug": False, "level": 1}
by_name = fd{p.name: p for p in people}
empty = fd{}
```

**Python:**
```coconut_python
# (on Python 3.15+)
config = frozendict({"debug": False, "level": 1})
by_name = frozendict({p.name: p for p in people})
empty = frozendict()
```

### Dedented Strings

Coconut supports [PEP 822](https://peps.python.org/pep-0822/) dedented strings (d-strings), which automatically remove common leading indentation from triple-quoted strings at compile time. D-strings use the `d` prefix before a triple-quoted string. The `d` prefix can be combined with other string prefixes (`rbft`) in any order.

##### Example

**Coconut:**
```coconut
msg = d"""
    Hello,
    World!
    """

name = "World"
greeting = df"""
    Hello, {name}!
    """
```

**Python:**
```coconut_python
msg = "Hello,\nWorld!\n"

name = "World"
greeting = f"Hello, {name}!\n"
```

### Imaginary Literals

In addition to Python's `<num>j` or `<num>J` notation for imaginary literals, Coconut also supports `<num>i` or `<num>I`, to make imaginary literals more readable if used in a mathematical context.

##### Python Docs

Imaginary literals are described by the following lexical definitions:
```coconut
imagnumber ::= (floatnumber | intpart) ("j" | "J" | "i" | "I")
```
An imaginary literal yields a complex number with a real part of 0.0. Complex numbers are represented as a pair of floating point numbers and have the same restrictions on their range. To create a complex number with a nonzero real part, add a floating point number to it, e.g., `(3+4i)`. Some examples of imaginary literals:
```coconut
3.14i   10.i    10i     .001i   1e100i  3.14e-10i
```

##### Example

**Coconut:**
```coconut
3 + 4i |> abs |> print
```

**Python:**
```coconut_python
print(abs(3 + 4j))
```


## Function Definition

```{contents}
---
local:
depth: 1
---
```

### Tail Call Optimization

Coconut will perform automatic [tail call](https://en.wikipedia.org/wiki/Tail_call) optimization and tail recursion elimination on any function that meets the following criteria:

1. it must directly return (using either `return` or [assignment function notation](#assignment-functions)) a call to itself (tail recursion elimination, the most powerful optimization) or another function (tail call optimization), a conditional expression with such a call as any of its values (as in `def count_down(n) = n if n <= 0 else count_down(n - 1)`), an `and`, `or`, or [`??`](#none-coalescing) with such a call as its last operand (as in `def all_even(xs) = not xs or xs[0] % 2 == 0 and all_even(xs[1:])`), or any combination of these,
2. it must not be a generator (uses `yield`), and if it's an asynchronous function (uses `async`), only tail recursion elimination is done, on calls of itself that are awaited (see below).

The call can also be written as a [pipe](#pipes) or an [infix call](#infix-functions), as in `return n - 1 |> count_down` or `return n - 1 |> sum_to$(?, acc + n)`, and can have a [`where`](#where) block, as in `return count_down(m) where: m = n - 1`.

Tail call optimization (though not tail recursion elimination) will work even for 1) mutual recursion, 2) pattern-matching functions split across multiple definitions using [`addpattern`](#addpattern), and 3) [partial applications](#partial-application) of and [compositions](#function-composition) that end with a tail call optimized function, so continuations like the `loop$(k)` in `def loop(k, n) = step(loop$(k), n)` don't use up the stack. Since only tail call optimized functions can pass a tail call on, a tail call of anything else, such as a built-in, a class, a function compiled with `--no-tco`, or a lambda (other than a [statement lambda](#statement-lambdas)), is just called, as it would be without tail call optimization.

Tail recursion elimination also works for methods that return a call of themselves on their first argument, as in `return self.method(...)`, in classes that aren't defined inside of a function. When `self.method` is still the method being run (rather than, for example, being overridden in a subclass), the call becomes another iteration of a loop, and otherwise it's just a tail call. For a [pattern-matching](#pattern-matching-functions) or [`case`](#case-functions) method, the first argument is called whatever its patterns name it (as `self` in `match def method(self, n)` or `case(self, n)`), which has to be the same name in every case of a `case def`. Tail recursion elimination isn't done on decorated functions or methods.

In an `async` function or method, tail recursion elimination is done on calls of itself that it returns the awaited result of, as in `return await loop(...)`, `return await self.loop(...)`, or `return state |> loop |> await`, so a function that handles messages forever can be written that way. Awaiting a call of any other `async` function (including for mutual recursion or [`addpattern`](#addpattern)) does use up the stack, since the function that awaits it has to wait for it to finish, and `return loop(...)` without an `await` returns a coroutine, as it does in Python.

##### Example

**Coconut:**
```coconut
# unlike in Python, this function will never hit a maximum recursion depth error
def factorial(n, acc=1):
    match n:
        case 0:
            return acc
        case int() if n > 0:
            return factorial(n-1, acc*n)
```
_Showcases tail recursion elimination._

```coconut
# unlike in Python, neither of these functions will ever hit a maximum recursion depth error
case def is_even:
    case(0) = True
    case(n `isinstance` int if n > 0) = is_odd(n-1)

case def is_odd:
    case(0) = False
    case(n `isinstance` int if n > 0) = is_even(n-1)
```
_Showcases tail call optimization._

**Python:**
_Can't be done without rewriting the function(s)._

#### `--no-tco` flag

Tail call optimization will be turned off if you pass the `--no-tco` command-line option, which is useful if you are having trouble reading your tracebacks and/or need maximum performance.

`--no-tco` does not disable tail recursion elimination.
This is because tail recursion elimination is usually faster than doing nothing, while other types of tail call optimization are usually slower than doing nothing.
Tail recursion elimination results in a big performance win because Python has a fairly large function call overhead. By unwinding a recursive function, far fewer function calls need to be made.
When the `--no-tco` flag is disabled, Coconut will attempt to do all types of tail call optimizations, handling non-recursive tail calls, split pattern-matching functions, mutual recursion, and tail recursion. When the `--no-tco` flag is enabled, Coconut will no longer perform any tail call optimizations other than tail recursion elimination.

To have the compiler check that tail recursion elimination turns _all_ of a function's recursion into a loop, define it with [`recursive def`](#recursive-functions).

##### Code that inspects functions or the stack

A tail call optimized function is called by a loop, which is a function of its own (with the same name, docstring, annotations, defaults, etc., and the original function as its `__wrapped__`). That doesn't change what any of the functions return or raise, but code that looks at functions themselves or at the stack can see it:
- `__code__` (and so `inspect.getfullargspec`) and `inspect.signature(..., follow_wrapped=False)` are those of the loop, which takes `*args` and `**kwargs` (plain `inspect.signature` gives the original function's signature), and assigning to `__code__`, `__defaults__`, or `__kwdefaults__` doesn't change the original function. Don't call the function in `__wrapped__` (or what `inspect.unwrap` returns), since it returns its tail calls rather than making them.
- The stack has the frame of the loop in it as well, but not those of functions that have already made their tail calls. So that functions that look at what called them work, functions that call `sys._getframe`, `inspect.currentframe`, `inspect.stack`, or the functions in `traceback` that get the stack, or that pass a `stacklevel` to `warnings.warn` or a logger, aren't tail call optimized, but a function that calls another one that does so to look further up the stack can still be.
- Recursion that isn't in a tail call uses two frames for each call rather than one if the function also makes a tail call that's optimized, so it reaches Python's recursion limit sooner.

For code that this matters to, use `--no-tco`, which can also be turned on for just one file with a [`# coconut: --no-tco` comment](#file-directives).

#### Tail Recursion Elimination and Python lambdas

Coconut does not perform tail recursion elimination on tail calls that come after a lambda, generator expression, inner function, [type expression](#type-expressions), or `type` statement in the same function (or on the same line as one, or in the statement of a [`where`](#where) block with one in it). Tail calls that come before the first of those are still eliminated, and list, set, and dictionary comprehensions and [`matches`](#matches) tests, which are evaluated right away, don't get in the way unless one of those (e.g. a lambda) is inside of them. This is because of the way that Python handles lambdas, and everything else that's only evaluated later.

Each lambda stores a pointer to the namespace enclosing it, rather than a copy of the namespace. Thus, if the Coconut compiler tries to recycle anything in the namespace that produced the lambda, which needs to be done for TRE, the lambda can be changed retroactively.

A simple example demonstrating this behavior in Python:

```python
x = 1
foo = lambda: x
print(foo())  # 1
x = 2         # Directly alter the values in the namespace enclosing foo
print(foo())  # 2 (!)
```

Because this could have unintended and potentially damaging consequences, Coconut opts to not perform TRE on anything that comes after a lambda, generator expression, inner function, type expression, or `type` statement.

### Assignment Functions

Coconut allows for assignment function definition that automatically returns the last line of the function body. An assignment function is constructed by substituting `=` for `:` after the function definition line. Thus, the syntax for assignment function definition is either
```coconut
[async] def <name>(<args>) = <expr>
```
for one-liners or
```coconut
[async] def <name>(<args>) =
    <stmts>
    <expr>
```
for full functions, where `<name>` is the name of the function, `<args>` are the functions arguments, `<stmts>` are any statements that the function should execute, and `<expr>` is the value that the function should return.

_Note: Assignment function definition can be combined with infix and/or pattern-matching function definition. Additionally, the body of an assignment function can be a [`match` expression](#match-expressions) (`def <name>(<args>) = match <value>:`), and the block of one can end with a `match` expression (a `match <value>:` block of `case`s) in place of its final `<expr>`._

##### Rationale

Coconut's Assignment function definition is as easy to write as assignment to a lambda, but will appear named in tracebacks, as it compiles to normal Python function definition.

##### Example

**Coconut:**
```coconut
def binexp(x) = 2**x
5 |> binexp |> print
```

**Python:**
```coconut_python
def binexp(x): return 2**x
print(binexp(5))
```

### Pattern-Matching Functions

Coconut pattern-matching functions are just normal functions, except where the arguments are patterns to be matched against instead of variables to be assigned to. The syntax for pattern-matching function definition is
```coconut
[match] def <name>(<arg>, <arg>, ... [if <cond>]) [-> <return_type>]:
    <body>
```
where `<arg>` is defined as
```coconut
[*|**] <pattern> [= <default>]
```
where `<name>` is the name of the function, `<cond>` is an optional additional check (a guard, which applies to all of the arguments together, so it goes after the last one, as in `def f(n, xs if len(xs) > n)`, and can use the variables of any of them), `<body>` is the body of the function, `<pattern>` is defined by Coconut's [`match` statement](#match), `<default>` is the optional default if no argument is passed, and `<return_type>` is the optional return type annotation (note that argument type annotations are not supported for pattern-matching functions). The `match` keyword at the beginning is optional, but is sometimes necessary to disambiguate pattern-matching function definition from normal function definition, since Python function definition will always take precedence. Note that the `async` and `match` keywords can be in any order.

If `<pattern>` has a variable name (via any variable binding that binds the entire pattern, e.g. `x` in `int(x)` or `[a, b] as x`), the resulting pattern-matching function will support keyword arguments using that variable name. An argument whose pattern has more than one variable name can be passed by any one of them, so `match def f([x] as xs as ys) = x` can be called as `f(xs=[1])` or `f(ys=[1])`. If more than one argument has the same variable name, which means that their values have to be equal, that name only ever passes the first of them, or the first keyword-only one if there is one. So `match def f(x, *, x) = x` can be called as `f(1, x=1)`, and `match def f(a as b, b as c) = a` can be called as `f(a=1, c=1)` or `f(b=1, c=1)`, but not as `f(a=1, b=1)`, since both of those names pass the first argument.

Type checkers see the signature that a pattern-matching function's patterns give it. So, for example, Pyright reports calling `match def f(int(x)) = x` as `f("a")`, which would raise a `MatchError`.

- **The signature.** Each argument can be passed by keyword using its variable name (as above), or else only positionally. Its type is the class that everything its pattern matches is an instance of, if that's a built-in type or a [`data` type](#data) (e.g. `int` for `int(x)`, `Point` for `Point(x, y)`, or `int | float` for `int(x) or float(x)`), and `Any` otherwise. To give the function a different signature, such as one that says what types its arguments have when its patterns don't, use a [`case def`](#case-functions) with a `type(...)` line.
- **When a function is seen as taking anything.** That's the case for methods, decorated pattern-matching functions, pattern-matching functions that an [`addpattern def`](#addpattern-functions) adds patterns to (in the same file), and the function that `addpattern def` makes. It's also the case for every pattern-matching function on targets below Python 3.5, and when compiling for MyPy (with [`--mypy` or `--use-mypy-types`](#mypy-integration)), since MyPy doesn't allow redefining a function with a different signature, which is how type checkers are shown the signature.
- **View patterns.** Applying a pattern-matching function to something its patterns don't match in a [view pattern](#match), as in `match f -> n in "a"`, isn't an error, since there that just means the view pattern doesn't match.

At runtime, [`inspect.signature`](https://docs.python.org/3/library/inspect.html#inspect.signature) (and so `help`) shows the arguments that a pattern-matching function (including a method, a statement lambda, the constructor of a [`match data`](#match-data) type, or what [`addpattern def`](#addpattern-functions) makes) can be called with. Since that's how many libraries find out what to pass to a function, pattern-matching functions work as [pytest](https://docs.pytest.org/) tests and fixtures, with [Hypothesis](https://hypothesis.readthedocs.io/)'s `@given`, as [FastAPI](https://fastapi.tiangolo.com/) endpoints, or as [Typer](https://typer.tiangolo.com/) commands. In the signature:
- An argument whose pattern has a variable name has that name, and any other has a name that starts with `_coconut` and is positional-only, as are the arguments before it.
- A default that's an immutable literal (such as `1`, `"a"`, or `None`) is shown as it is. Any other default is only evaluated when the function is called, so it's shown as `...`, for which the signature has a special object (not Python's `...`) that, when passed to the function, makes it use its default. Libraries that convert defaults to another type, as Typer does, thus need a literal default.
- For a function with several cases (from `case def` or `addpattern def`), the arguments that all of the cases start with are shown, followed by `*args` and `**kwargs` parameters for whatever else some of them take. A `case def` with exactly one `type(...)` signature shows that signature instead, with the defaults that its cases have.
- With a target of Python 3.5 or later, arguments whose types type checkers can see have those types as their annotations (as do the function's `__annotations__`), which also means that the arguments of methods and of what `addpattern def` makes only have annotations if they come from a `type(...)` signature.

If a pattern-matching function's arguments can't be written as a signature (e.g. if one has two variable names, as in `[a, *_] as x as y`), it's shown as taking anything. The signature is only made once something asks for it, so having it costs almost nothing, and a `__signature__` that you set yourself takes precedence over it.

In addition to supporting pattern-matching in their arguments, pattern-matching function definitions also have a couple of notable differences compared to Python functions. Specifically:
- If pattern-matching function definition fails, it will raise a [`MatchError`](#matcherror) (just like [destructuring assignment](#destructuring-assignment)) instead of a `TypeError`.
- All defaults in pattern-matching function definition are late-bound rather than early-bound. Thus, `match def f(xs=[]) = xs` will instantiate a new list for each call where `xs` is not given, unlike `def f(xs=[]) = xs`, which will use the same list for all calls where `xs` is unspecified. This also allows defaults for later arguments to be specified in terms of matched values from earlier arguments, as in `match def f(x, y=x) = (x, y)`. Any other names in a default are what they are outside of the function, as for any function's defaults (e.g. the `n` of a function that it's in, even in `match def f(x, n=n)`), and have the values that they do when the default is evaluated, except for names from a class body that the function is directly in, which have the values that they did when the function was defined. A default can't use `yield` or `await`.

Pattern-matching function definition can also be combined with `async` functions, [`copyclosure` functions](#copyclosure-functions), [`recursive` functions](#recursive-functions), [`yield` functions](#explicit-generators), [infix function definition](#infix-functions), and [assignment function syntax](#assignment-functions). The various keywords in front of the `def` can be put in any order.

##### Example

**Coconut:**
```coconut
def last_two(_ + [a, b]):
    return a, b
def xydict_to_xytuple({"x": x `isinstance` int, "y": y `isinstance` int}):
    return x, y

range(5) |> last_two |> print
{"x":1, "y":2} |> xydict_to_xytuple |> print
```

**Python:**
_Can't be done without a long series of checks at the top of the function. See the compiled code for the Python syntax._

### `case` Functions

For easily defining a pattern-matching function with many different cases, Coconut provides the `case def` syntax based on Coconut's [`case`](#case) syntax. The basic syntax is
```
case def <name>:
    case(<arg>, <arg>, ... [if <cond>]):
        <body>
    case(<arg>, <arg>, ... [if <cond>]):
        <body>
    ...
```
where the patterns in each `case` are checked in sequence until a match is found and the body under that match is executed, or a [`MatchError`](#matcherror) is raised. A case's `if <cond>` guard applies to the whole case, so it goes after the last argument, and can use the variables of all of its arguments (as in `case(x, y if x <= y)`). Each `case(...)` statement is effectively treated as a separate pattern-matching function signature that is checked independently, as if they had each been defined separately and then combined with [`addpattern`](#addpattern), except that a `case def` compiles to a single function that checks each case in turn, which makes it several times faster to call than the equivalent series of `addpattern def` functions (and lets every case see [all of the items of any iterator](#matching-iterators)). In particular, the variables that a case binds, in its patterns or in its body, are only available in that case: in any other case, the same name is whatever it is outside of the `case def`.

Any individual body can also be defined with [assignment function syntax](#assignment-functions) such that
```
case def <name>:
    case(<arg>, <arg>, ... [if <cond>]) = <body>
```
is equivalent to
```
case def <name>:
    case(<arg>, <arg>, ... [if <cond>]): return <body>
```

`case` function definition can also be combined with `async` functions, [`copyclosure` functions](#copyclosure-functions), [`recursive` functions](#recursive-functions), and [`yield` functions](#explicit-generators). The various keywords in front of the `def` can be put in any order, as in `async case def`, `case yield def`, or `recursive case def`, in functions and methods alike. A `case def` method gets [tail recursion elimination](#tail-call-optimization) on its calls of itself on its first argument (as in `return self.method(...)`), as other methods do, when its cases give that argument the same name (as in `case(self, ...)` in every case that names it), so it can be a `recursive case def` too.

`case def` also allows for easily providing type annotations for pattern-matching functions. To add type annotations, inside the body of the `case def`, instead of just `case(...)` statements, include some `type(...)` statements as well, which will compile into [`typing.overload`](https://docs.python.org/3/library/typing.html#overload) declarations. The syntax is
```
case def <name>[<type vars>]:
    type(<arg>: <type>, <arg>: <type>, ...) -> <type>
    type(<arg>: <type>, <arg>: <type>, ...) -> <type>
    ...
```
which can be interspersed with the `case(...)` statements.

Type checkers see a `case def` as having its `type(...)` signatures, and check the calls of it against them, that its cases [handle everything that each signature allows](#exhaustiveness-checking), that the functions of its [view patterns](#match) can be called (with something of any type, since one that doesn't take what it's called with might just mean that the pattern doesn't match), and the code in its cases, as they would check a function with the same signature that does what its cases do. A case's variables have the types that its patterns give them, going by the types of the signature's parameters and what's left of those after the cases before it, and what it returns (or yields) has to match the signature's return type, so
```coconut
case def total:
    type(tree: Leaf | Node, scale: int) -> int
    case(Leaf(n), scale) = n * scale
    case(node, scale) = node.l
```
gets an error if `Node`'s field `l` isn't an `int`, but none for `Leaf` not having an `l`. As on any other line, a `# type: ignore` comment in a case ignores the errors on its line. If a `case def` has several `type(...)` signatures, each case is checked for all of those that it could be for, which depends on how many arguments it takes and on what its patterns (or an `isinstance` check that its guard starts with) need each argument to be an instance of, or equal to: with both `type(x: int) -> str` and `type(xs: list[int]) -> int`, `case(int(x))` has to return a `str`, `case([x] + xs)` an `int`, and any `case(x)` after those has to do something that's right for whatever's left of either.

So that you don't get errors for code that's right, type checkers see a variable as `Any`, or don't check a case at all, when they couldn't tell what's going on. That includes:
- the variables that a pattern without an equivalent in Python's `match` statement binds, such as a [view pattern](#match), or that are bound to what one checks (like `x` in ``case(x `is_leaf`)`` or `case(== other as x)`), unless that's an argument of a type like `int` or `list[str]`, or an item or field of one whose type says that it has such a type (like `n` in ``case([n `is_even`, *_])`` for a `list[int]`), and, when compiling for a Python before 3.10, which has no `match` statement, some others (such as those bound to an attribute of an object that isn't a `data` type defined in the same file);
- a variable for part of a value, or for one of several arguments, some of whose values an earlier case has already handled, like `rest` in `case(Cons(x, rest))` after a `case(Cons(x, None))`, or `y` in `case(None, y)` after a `case(None, None)`, since type checkers would think that it could still be `None`, a variable for a value that what a case checks about part of it says more about, like `pair` in `case((_, None) as pair)` if some of the types that it could be have no `None` there, and any variable that an earlier case calls a function on in its guard or an infix pattern (or on something that it's part of), as in `case(x if is_missing(x))`, unless it's of a type like `int` or `list[str]`;
- with MyPy, a case that checks for a whole [`union`](#union) that has type parameters, as in `case(Maybe() as m)`, and those after it; and
- with several signatures, a case that tells which one a call is for by something other than what an argument is an instance of, or equal to, and any case after it that takes the same argument without saying what it has to be, or saying something that it could be with more than one of them (as in `case(list(xs))` if both `list[int]` and `list[str]` are left): a case that calls a function on an argument that has a different type in each of them (as in ``case(x `is_number`)``) or compares one to a variable (as in `case(== default)`), that uses one in a condition in its body, or that checks what's in one (as in `case([int(x)])` with both `type(xs: list[int]) -> int` and `type(xs: list[str]) -> str`; with `type(x: str) -> str` instead of the latter, it is checked), and also, with MyPy, any case for a signature that doesn't use all of the `case def`'s type parameters (and, when compiling for a Python before 3.10, Pyright doesn't check a case that several signatures could reach if it has a loop, a function, or a lambda in it).

The cases of a `case def` without any `type(...)` signatures are checked too, but as taking and returning anything, except that a [`match` expression](#match-expressions) in a function with type annotations, as in `def area(shape: Shape) -> float = match shape:`, is checked against those.

Since `type(...)` signatures are only for type checkers (and for [`inspect.signature`](#pattern-matching-functions), if there's exactly one), a default in one never applies when the function is called. So a parameter with a default is written `<arg>: <type> = ...` in its `type(...)` signature, and its actual default goes in the `case(...)` patterns, as in
```coconut
case def greet:
    type(name: str, greeting: str = ...) -> str
    case(name, greeting="Hello") = f"{greeting}, {name}!"
```
(Coconut shows a warning, or an error with [`--strict`](#strict-mode), for any other default in a `type(...)` signature.)

Coconut also shows a warning (or an error with [`--strict`](#strict-mode)) for a case that no call that the `type(...)` signatures allow could match because of how many arguments it takes, or which ones by keyword, as in `case(0)` (or `case(_)` for `case(_, _)`) in a `case def` whose only signature is `type(x: int, y: int) -> int`.

A `type(...)` signature means what the same annotations would on the `def` that the `case def` is, so for an `async case def`, the return type is what awaiting the coroutine that it returns gives, and for a generator (a `yield case def`, or any `case def` with `yield` in its cases), the return type is the type of the generator itself, as in
```coconut
import asyncio
from typing import Iterator, AsyncIterator

async case def delayed:
    type(x: int) -> int                       # await delayed(x) is an int
    case(x):
        await asyncio.sleep(0)
        return x

yield case def countdown:
    type(n: int) -> Iterator[int]             # not -> int
    case(n):
        yield from range(n, 0, -1)

async yield case def ticks:
    type(n: int) -> AsyncIterator[int]
    case(n):
        for i in range(n):
            await asyncio.sleep(0)
            yield i
```
Type checkers then report a generator's signature that doesn't return an iterator (such as `type(n: int) -> int` in a `yield case def`) on the `case def`, just as they would on a generator function's annotation. (Below Python 3.5, which has no `async def`, an `async case def`'s signatures are seen as returning `Any`, as other `async` functions are there.)

Coconut also generates [exhaustiveness checks](#exhaustiveness-checking) for type checkers from each `type(...)` signature, checking that some case handles every call that the signature allows. For example, a `case def` with `type(shape: Shape) -> float` for a [`union`](#union) `Shape` must handle every variant of `Shape`, and in [`--pure`](#pure-mode) mode, a `case def` with `type(x: int | str) -> int` but only a `case(int(n))` case will produce a type error saying `str` is unhandled.

- **Optional arguments.** Since a case only matches a call that passes the arguments it takes (or that it has defaults for), each way of calling the signature is checked separately, against the cases that match such calls: with each number of positional arguments that it allows, with or without each of its optional keyword-only arguments, and, if it has a `**kwargs` parameter, with or without extra keyword arguments. So with `type(shape: Shape, scale: float = ...) -> float`, a `case(Circle(r), scale=1.0)` handles the calls with a `Circle` whether or not they pass `scale`, but a `case(Circle(r), scale)` only handles those that pass it, and a `case(Circle(r))` only those that don't. The checks assume that the arguments for positional parameters are passed positionally, and a signature that allows more than 32 of these ways of calling it isn't checked.
- **Cases that can't be analyzed.** The checks skip the calls that such a case could match. Those are:
  - a case with a pattern that can't be expressed to a type checker (such as a mapping pattern),
  - a case with a `*args` or `**kwargs` pattern that doesn't match everything (as `*rest` does),
  - a case with a pattern that doesn't match everything (such as a class pattern) for an argument that the call omits (since that pattern is matched against the case's default), and,
  - for calls that pass extra keyword arguments, a case with a pattern that can be passed as a keyword argument whose name isn't that of one of the signature's parameters (since an extra keyword argument could have that name).

##### Example

**Coconut:**
```coconut
case def my_min[T <: (<=)]:
    type(x: T, y: T) -> T
    case(x, y if x <= y) = x
    case(x, y) = y

    type(xs: T[]) -> T
    case([x]) = x
    case([x] + xs) = my_min(x, my_min(xs))
```

**Python:**
_Can't be done without a long series of checks for each pattern-matching. See the compiled code for the Python syntax._

### `addpattern` Functions

Coconut provides the `addpattern def` syntax as a shortcut for the full
```coconut
@addpattern(func)
match def func(...):
  ...
```
syntax using the [`addpattern`](#addpattern) decorator.

If you want to put a decorator on an `addpattern def` function, make sure to put it on the _last_ pattern function.

`addpattern def` doesn't change the function it adds patterns to: it defines a new function of the same name, which tries the old function's patterns first. So `addpattern def` of an imported function, as in `from mymodule import f` followed by `addpattern def f(...)`, shadows the import (only code that uses the new `f` gets its patterns), and Coconut warns about it, as it does for anything else that shadows an import, suggesting that all of `f`'s patterns go in one [`case def`](#case-functions) where it's defined, or, for someone else's function, in a new `case def` whose last case calls it. To do it on purpose, use `addpattern def \f(...)`. In [`--pure`](#pure-mode) mode, `addpattern def` of an imported function, or of one assigned to its name (as in `g = f` followed by `addpattern def g(...)`), is a disallowed reassignment.

`addpattern def` also works for async functions, generator functions, and async generator functions (as in `async match def` followed by `async addpattern def`). Those don't run any of their code—including checking their arguments against their pattern—until what they return is first awaited or iterated over, so that is when the next pattern is tried, and when a [`MatchError`](#matcherror) is raised if none of the patterns match. All of a function's patterns should be the same kind of function: calling a function with both async and normal patterns, for example, gives a coroutine to await whenever an async pattern is the first one that could match. _Note: for async functions and async generator functions, this requires running on Python 3.6+._

A plain `def` replaces a function rather than adding a pattern to it, so Coconut warns when a `def` comes right after a pattern-matching function of the same name, as in `def fact(0) = 1` followed by `def fact(n) = n * fact(n - 1)` (and when a function's name is used as a pattern without `def`, as in `fact(n) = n * fact(n - 1)`, which is a [destructuring assignment](#destructuring-assignment) that matches against a class named `fact`), suggesting `addpattern def` instead.

Type checkers (e.g. via [`--mypy`](#mypy-integration) or [`--pyright`](#pyright-integration)) accept `addpattern def` as an intentional redefinition, without needing options like `--allow-redefinition`. Note that MyPy gives the combined function the type of its first definition, so if you annotate return types, the first definition's return type should cover what every case returns.

For complex multi-pattern functions, it is generally recommended to use [`case def`](#case-functions) over `addpattern def` in most situations, both for readability and because a `case def` is faster to call.

_Deprecated: `addpattern def` will act just like a normal [`match def`](#pattern-matching-functions) if the function has not previously been defined. This will show a [`CoconutWarning`](#coconutwarning) (and type checkers will report the missing function) and is not recommended._

##### Example

**Coconut:**
```coconut
match def factorial(0) = 1
addpattern def factorial(n) = n * factorial(n - 1)
```

**Python:**
_Can't be done without a complicated decorator definition and a long series of checks for each pattern-matching. See the compiled code for the Python syntax._

### `recursive` Functions

Coconut supports the syntax
```
recursive def <name>(<args>):
    <body>
```
to define a function that the compiler checks [tail recursion elimination](#tail-call-optimization) turns _all_ of the recursion of into a loop, so that it can never hit Python's maximum recursion depth. A `recursive def` function only compiles if

1. tail recursion elimination is done on it at all: it isn't a generator, has no decorators (including `@staticmethod` and `@classmethod`), isn't an [`addpattern def`](#addpattern-functions) function or extended by one (put all of its patterns in one [`case def`](#case-functions) instead), isn't defined with a dotted name or as a method of a class that's defined inside of a function, and, if it's a method, has a first argument to call itself on (for a pattern-matching method, one that its patterns give a name, the same name in every case of a `case def`),
2. it calls itself at least once, and
3. every use that it makes of itself is a tail call that is turned into a loop iteration: not a call whose result is used for something else (as in `1 + f(n - 1)`), not one that isn't awaited in an `async` function (where it has to be `return await f(n - 1)`), not passing the function itself somewhere (as in `map(f, xs)`), not in a lambda or inner function, not in a `try`, `with`, `for`, or `while` block, and not after a lambda, generator expression, inner function, [type expression](#type-expressions), or `type` statement in the same function, including one in the [`where`](#where) block of the tail call (see [Tail Recursion Elimination and Python lambdas](#tail-recursion-elimination-and-python-lambdas)).

Otherwise, compilation fails with an error that points at the use of the function that isn't turned into a loop (or at the reason tail recursion elimination isn't done) and says what to do instead. For a method, its recursion is calling itself on its first argument, as in `return self.method(...)`. Looking up an attribute of the function, as in `f.calls += 1`, doesn't count as a use of it.

- **Other keywords.** `recursive` can be combined with [pattern-matching functions](#pattern-matching-functions), [`case` functions](#case-functions), [`copyclosure` functions](#copyclosure-functions), `async` functions, [infix function definition](#infix-functions), [operator function definition](#custom-operators), and [assignment function syntax](#assignment-functions), with the keywords in front of the `def` in any order, as in `recursive match def`, `case recursive def`, or `recursive async def` (but not with `yield` or `addpattern`, since tail recursion elimination isn't done on those).
- **Cost.** A function that passes the check compiles to the same code as it would without `recursive`, so it has no runtime cost. Since tail recursion elimination is also done with [`--no-tco`](#--no-tco-flag), so is the check.
- **Rebinding the name.** As with all tail recursion elimination, a tail call is only turned into a loop iteration while the function's name (or `self.method`) still refers to the function being run, so rebinding the name afterwards (as in `f = memoize()(f)`) or overriding the method in a subclass makes those calls ordinary calls again.

`recursive` is only a keyword right before `def` (or before another of the keywords that come before `def`), so it can still be used as a name, as in `def walk(path, recursive=False)`.

##### Example

**Coconut:**
```coconut
recursive def sum_to(n, acc=0) = acc if n <= 0 else sum_to(n - 1, acc + n)
assert sum_to(10000) == 50005000

# recursive def sum_to(n) = 0 if n <= 0 else n + sum_to(n - 1)
# would be a compile error, since the call of sum_to isn't a tail call
```

**Python:**
_Can't be done without rewriting the function as a loop by hand._

### Explicit Generators

Coconut supports the syntax
```
yield def <name>(<args>):
    <body>
```
to denote that you are explicitly defining a generator function. This is useful to ensure that, even if all the `yield`s in your function are removed, it'll always be a generator function.

Explicit generator functions can also be combined with `async` functions, [`copyclosure` functions](#copyclosure-functions), [pattern-matching functions](#pattern-matching-functions), [infix function definition](#infix-functions), and [assignment function syntax](#assignment-functions) (though note that assignment function syntax here creates a generator return). The various keywords in front of the `def` can be put in any order.

##### Example

**Coconut:**
```coconut
yield def empty_it(): pass
```

**Python:**
```coconut_python
def empty_it():
    if False:
        yield
```

### `copyclosure` Functions

Coconut supports the syntax
```
copyclosure def <name>(<args>):
    <body>
```
to define a function that uses as its closure a shallow copy of its enclosing scopes at the time that the function is defined, rather than a reference to those scopes (as with normal Python functions).

For example, in
```coconut
def outer_func():
    funcs = []
    for x in range(10):
        copyclosure def inner_func():
            return x
        funcs.append(inner_func)
    return funcs
```
the resulting `inner_func`s will each return a _different_ `x` value rather than all the same `x` value, since they look at what `x` was bound to at function definition time rather than during function execution.

`copyclosure` functions can also be combined with `async` functions, [`recursive` functions](#recursive-functions), [`yield` functions](#explicit-generators), [pattern-matching functions](#pattern-matching-functions), [infix function definition](#infix-functions), and [assignment function syntax](#assignment-functions). The various keywords in front of the `def` can be put in any order.

If `global` or `nonlocal` are used in a `copyclosure` function, they will not be able to modify variables in enclosing scopes. However, they will allow state to be preserved across multiple calls to the `copyclosure` function.

##### Example

**Coconut:**
```coconut
def outer_func():
    funcs = []
    for x in range(10):
        copyclosure def inner_func():
            return x
        funcs.append(inner_func)
    return funcs
```

**Python:**
```coconut_python
from functools import partial

def outer_func():
    funcs = []
    for x in range(10):
        def inner_func(_x):
            return _x
        funcs.append(partial(inner_func, x))
    return funcs
```

### Dotted Function Definition

Coconut allows for function definition using a dotted name to assign a function as a method of an object as specified in [PEP 542](https://peps.python.org/pep-0542/). Dotted function definition can be combined with all other types of function definition above.

##### Example

**Coconut:**
```coconut
def MyClass.my_method(self):
    ...
```

**Python:**
```coconut_python
def my_method(self):
    ...
MyClass.my_method = my_method
```


## Statements

```{contents}
---
local:
depth: 1
---
```

### Destructuring Assignment

Coconut supports significantly enhanced destructuring assignment, similar to Python's tuple/list destructuring, but much more powerful. The syntax for Coconut's destructuring assignment is
```coconut
[match] <pattern> = <value>
```
where `<value>` is any expression and `<pattern>` is defined by Coconut's [`match` statement](#match). The `match` keyword at the beginning is optional, but is sometimes necessary to disambiguate destructuring assignment from normal assignment, which will always take precedence. (As a result, `match [a, b] = xs` is normal assignment to an item of a variable named `match`; write `:match [a, b] = xs` instead, where the [colon makes `match` the keyword](#handling-keywordvariable-name-overlap).) Coconut's destructuring assignment is equivalent to a match statement that follows the syntax:
```coconut
match <pattern> in <value>:
    pass
else:
    err = MatchError(<error message>)
    err.pattern = "<pattern>"
    err.value = <value>
    raise err
```
If a destructuring assignment statement fails, then instead of continuing on as if a `match` block had failed, a [`MatchError`](#matcherror) object will be raised describing the failure.

##### Example

**Coconut:**
```coconut
_ + [a, b] = [0, 1, 2, 3]
print(a, b)
```

**Python:**
_Can't be done without a long series of checks in place of the destructuring assignment statement. See the compiled code for the Python syntax._

### Type Parameter Syntax

Coconut fully supports [Python 3.12 PEP 695](https://peps.python.org/pep-0695/) type parameter syntax on all Python versions.

That includes type parameters for classes, [`data` types](#data), and [all types of function definition](#function-definition). For different types of function definition, the type parameters always come in brackets right after the function name. Coconut's [enhanced type annotation syntax](#enhanced-type-annotation) is supported for all type parameter bounds.

Compiled type parameters need nothing but Python's standard library to run: where the current Python's `typing` module is missing something they use, Coconut falls back to [`typing_extensions`](https://pypi.org/project/typing-extensions/) if it's installed (as it always is alongside Coconut itself) and to simple runtime stand-ins if it isn't. Those stand-ins can't do everything, though, so without `typing_extensions`, defining a class with a variadic type parameter (`class Shape[*Ts]`) fails with an [error that says to install it](#backports) below Python 3.11, as does evaluating a type that unpacks one (such as `(int; *Ts)`, which uses `typing.Unpack` there, so such an annotation stays a string and a type alias's `__value__` raises), and giving a class's parameter specification a list of types (`Runner[[int, str]]` for a `class Runner[**P]`) fails on Python 3.5 through 3.9.

Coconut also supports [Python 3.13 PEP 696](https://peps.python.org/pep-0696/) type parameter defaults (e.g. `class Box[T = int]`, `class Shape[*Ts = *tuple[int, ...]]`, or `def f[**P = [int]]`), which compile to native syntax on `--target 3.13` and above and to `TypeVar(..., default=...)` (which requires `typing_extensions` to have any effect at runtime) on targets below 3.13. (Since Python 3.12 has type parameter syntax but not defaults, a file with any type parameter defaults has all its type parameters compiled the way they are on lower targets on `--target 3.12`.)

As with Python 3.12's type parameter syntax, a function's type parameters can be used in its body as well as in its signature, including in the body of a method (e.g. `def get[T](self, x) -> T = cast(T, x)`), as can a class's type parameters in the bodies of its methods. On targets below 3.12, where type parameters compile to `TypeVar` assignments, that's done by putting those assignments before the class that the method is in (or before the outermost class, for a class in another class's body), since methods can't see what's defined in their class's body; the exception is a type parameter whose bound, constraints, or default use a name that the class body defines (e.g. `def get[T <: Inner](self, x: T) -> T` after a `class Inner` in the same class body), whose `TypeVar` stays in the class body, where only the method's signature can use it.

On targets below 3.12, type parameters compile to `TypeVar(..., infer_variance=True)`, so that type checkers infer their variance (whether e.g. `Box[int]` counts as a `Box[object]`) just as they do for Python 3.12's type parameter syntax. [Pyright](#pyright-integration) supports this, but MyPy doesn't yet, so `--use-mypy-types` leaves out `infer_variance=True`. [`--mypy`](#mypy-integration) implies `--use-mypy-types`, so with MyPy, type parameters below 3.12 (and those of [`data` types](#data) on any target) are always invariant; if you run MyPy on Coconut's compiled code yourself, compile with `--use-mypy-types`. At runtime, functions and classes don't have a `__type_params__` with their type parameters in it on those targets (though type aliases do), and the names of the type parameters show up as, e.g., `_coconut_typevar_T_0`.

Additionally, Coconut supports the alternative bounds syntax of `type NewType[T <: bound] = ...` rather than `type NewType[T: bound] = ...`, to make it more clear that it is an upper bound rather than a type. In `--strict` mode, `<:` is required over `:` for all type parameter bounds. _Deprecated: `<=` can also be used as an alternative to `<:`._

Note that the `<:` syntax should only be used for [type bounds](https://peps.python.org/pep-0695/#upper-bound-specification), not [type constraints](https://peps.python.org/pep-0695/#constrained-type-specification)—for type constraints, Coconut style prefers the vanilla Python `:` syntax, which helps to disambiguate between the two cases, as they are functionally different but otherwise hard to tell apart at a glance. This is enforced in `--strict` mode.

_Note that, by default, on targets below 3.12 (where type parameters compile to `TypeVar` calls), the bounds, constraints, and defaults of type parameters are wrapped in strings to enable forward references (much like Python 3.12 evaluates them lazily). If you don't want that, simply pass the `--no-wrap-types` flag._

##### PEP 695 Docs

Defining a generic class prior to this PEP looks something like this.

```coconut_python
from typing import Generic, TypeVar

_T_co = TypeVar("_T_co", covariant=True, bound=str)

class ClassA(Generic[_T_co]):
    def method1(self) -> _T_co:
        ...
```

With the new syntax, it looks like this.

```coconut
class ClassA[T <: str]:
    def method1(self) -> T:
        ...
```

Here is an example of a generic function today.

```coconut_python
from typing import TypeVar

_T = TypeVar("_T")

def func(a: _T, b: _T) -> _T:
    ...
```

And the new syntax.

```coconut
def func[T](a: T, b: T) -> T:
    ...
```

Here is an example of a generic type alias today.

```coconut_python
from typing import TypeAlias

_T = TypeVar("_T")

ListOrSet: TypeAlias = list[_T] | set[_T]
```

And with the new syntax.

```coconut
type ListOrSet[T] = list[T] | set[T]
```

##### Example

**Coconut:**
```coconut
data D[T](x: T, y: T)

def my_ident[T](x: T) -> T = x
```

**Python:**
_Can't be done without a complex definition for the data type. See the compiled code for the Python syntax._

### Implicit `pass`

Coconut supports the simple `class name(base)` and `data name(args)` as aliases for `class name(base): pass` and `data name(args): pass`.

##### Example

**Coconut:**
```coconut
class Tree
data Empty from Tree
data Leaf(item) from Tree
data Node(left, right) from Tree
```

**Python:**
_Can't be done without a series of method definitions for each data type. See the compiled code for the Python syntax._

### Statement Nesting

Coconut supports the nesting of compound statements on the same line. This allows the mixing of `match` and `if` statements together, as well as compound `try` statements.

##### Example

**Coconut:**
```coconut
if invalid(input_list):
    raise Exception()
else: match [head] + tail in input_list:
    print(head, tail)
else:
    print(input_list)
```

**Python:**
```coconut_python
from collections.abc import Sequence
if invalid(input_list):
    raise Exception()
elif isinstance(input_list, Sequence) and len(input_list) >= 1:
    head, tail = input_list[0], input_list[1:]
    print(head, tail)
else:
    print(input_list)
```

### `except` Statements

Python 3 requires that if multiple exceptions are to be caught, they must be placed inside of parentheses, so as to disallow Python 2's use of a comma instead of `as`. Coconut allows commas in except statements to translate to catching multiple exceptions without the need for parentheses, since, as in Python 3, `as` is always required to bind the exception to a name. (So Python 2's `except ValueError, err:` catches either `ValueError` or `err`, and if `err` isn't defined, Coconut warns about it and suggests `except ValueError as err:` instead.)

What follows `except` is a type of exception (or several), rather than an exception, a [pattern](#match), or anything else to compare the exception to. In particular, `except OSError(errno=2):` can't catch anything, but raises a `TypeError` once there's an exception to catch, so Coconut warns about calls of built-in exception classes there (unless the name has been redefined, or the line has a `# NOQA` comment). To only catch some of the exceptions of a type, use a [guard](#except-guards), as in `except OSError as err if err.errno == 2:`.

The same goes for a type alias or a union, even one whose types are all exceptions. Coconut warns about them wherever it's certain that that's what something is, since it's defined in the same file and nothing else has its name. To catch what's in one, match the exception against it in a guard:
```coconut
type Errs = ValueError | KeyError

def get_age(person):
    try:
        return int(person["age"])
    except Exception as err if err matches Errs():
        return None

print(get_age({"age": "old"}))  # None
```
For a union that's only needed there, just use a tuple, as in `except (ValueError, KeyError) as err:` (which is also what to use for `except*` clauses, since they can't have guards).

Nor can a [`data`](#data) type or a [`union`](#union) of them go after `except`, and since `data` types are `tuple`s, they can't be raised in the first place. Coconut warns about them in the same way. For an exception, use an ordinary class, as in `class NotFound(Exception)`.

##### Example

**Coconut:**
```coconut
try:
    unsafe_func(arg)
except SyntaxError, ValueError as err:
    handle(err)
```

**Python:**
```coconut_python
try:
    unsafe_func(arg)
except (SyntaxError, ValueError) as err:
    handle(err)
```

#### `except` Guards

An `except` clause can have a guard, which is a condition that has to be true for the clause to handle the exception, just like the guard of a [`case`](#case). The syntax is
```coconut
except <types> [as <name>] if <guard>:
    <body>
```
where `<types>` is whatever could normally follow `except`, and `<guard>` can use `<name>` as well as any variables in scope. If the exception isn't one of `<types>`, or if it is but `<guard>` is false, the next clause is tried. If no clause handles the exception, it propagates as if it had never been caught. By contrast, an `if` statement inside of the clause needs an `else: raise` to not silently ignore the exceptions that don't match, and even then, the clauses after it aren't tried. To check the exception against a [pattern](#match), use [`matches`](#matches) in the guard, as in the example below.

What follows `except` keeps its Python meaning, even if it has an `if` in it: `except A if x else B:` is a clause without a guard whose type is a [conditional expression](https://docs.python.org/3/reference/expressions.html#conditional-expressions), and `except A if x else B if y:` adds a guard to it. As in Python, `<types>` is only evaluated if the clause is reached, `<name>` is only bound if the clause handles the exception, and an error raised by the guard replaces the original exception, which becomes the error's `__context__`.

Type checkers know the type of `<name>` in both the guard and the body, use the guard to narrow types in the body (e.g. for `if e.errno is not None`), and know that the exceptions the guard rejects still get to the clauses after it.

The guard is checked before Python enters the clause, which is what lets the exception go on unchanged, but also means that:
- `except*` clauses can't have guards, since they handle groups of exceptions (and since a guard doesn't say what should happen to the rest of the group).
- A guard can't contain `yield`, and can't assign to `<name>` with `:=`. It can assign to other names, which can then be used in the body (with `--target 3.8` or higher), and can use `await` (with `--target 3.6` or higher).
- As with lambdas, comprehensions, and `matches`, the guard of an `except` clause that's directly in a class body can't see variables defined in the class body (or use `:=`).

##### Example

**Coconut:**
```coconut
def read_config(path):
    try:
        with open(path) as f:
            return parse(f.read())
    except OSError as err if err.errno == errno.ENOENT:
        return default_config
    except ParseError as err if err.args matches (_, {"recoverable": True, **_}):
        return err.args[1]["partial"]
```

**Python:**
```coconut_python
def read_config(path):
    try:
        with open(path) as f:
            return parse(f.read())
    except OSError as err:
        if err.errno == errno.ENOENT:
            return default_config
        else:
            raise  # (without trying the clauses below)
    except ParseError as err:
        if (
            len(err.args) == 2
            and isinstance(err.args[1], Mapping)
            and err.args[1].get("recoverable") == True
        ):
            return err.args[1]["partial"]
        else:
            raise
```

### Informative `assert` Messages

When an `assert` statement with no error message checks a single comparison (`==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`, `is`, or `is not`) of simple operands (optionally in parentheses, as in `assert (result == expected)`), Coconut adds an error message showing the values of the operands, so that `assert result == expected` fails with `AssertionError: assert result == expected failed (result = 2, expected = 3)` rather than a bare `AssertionError`. Simple operands are names, attribute accesses, and subscripts by names or constants (e.g. `xs[0]` or `obj.attr`), which are shown, and literals, which aren't. Coconut only does this for simple operands since the operands are evaluated again to build the message, which only happens if the assertion fails. The condition itself is left unchanged, so type checkers can still narrow types based on it (e.g. with `assert x is not None`), and running with `python -O` still removes the whole statement.

##### Example

**Coconut:**
```coconut
assert result == expected
```

**Python:**
```coconut_python
assert result == expected, "assert result == expected failed (result = {!r}, expected = {!r})".format(result, expected)
```

### In-line `global` And `nonlocal` Assignment

Coconut allows for `global` or `nonlocal` to precede assignment to a list of variables or (augmented) assignment to a variable to make that assignment `global` or `nonlocal`, respectively.

##### Example

**Coconut:**
```coconut
global state_a, state_b = 10, 100
global state_c += 1
```

**Python:**
```coconut_python
global state_a, state_b; state_a, state_b = 10, 100
global state_c; state_c += 1
```

### Code Passthrough

Coconut supports the ability to pass arbitrary code through the compiler without being touched, for compatibility with other variants of Python, such as [Cython](https://cython.org/) or [Mython](https://mython.org/). When using Coconut to compile to another variant of Python, make sure you [name your source file properly](#naming-source-files) to ensure the resulting compiled code has the right file extension for the intended usage.

Anything placed between `\(` and the corresponding close parenthesis will be passed through, as well as any line starting with `\\`, which will have the additional effect of allowing indentation under it.

##### Example

**Coconut:**
```coconut
\\cdef f(x):
    return x |> g
```

**Python:**
```coconut_python
cdef f(x):
    return g(x)
```

### Enhanced Parenthetical Continuation

Since Coconut syntax is a superset of the latest Python 3 syntax, Coconut supports the same line continuation syntax as Python. That means both backslash line continuation and implied line continuation inside of parentheses, brackets, or braces will all work.

In Python, however, there are some cases (such as `global` statements, and, before Python 3.10, `with` statements with multiple context managers) where only backslash continuation, and not parenthetical continuation, is supported. Coconut adds support for parenthetical continuation in these cases, on every target. This also includes support as per [PEP 679](https://peps.python.org/pep-0679) for parenthesized `assert` statements.

Supporting parenthetical continuation everywhere allows the [PEP 8](https://peps.python.org/pep-0008/) convention, which avoids backslash continuation in favor of implied parenthetical continuation, to always be possible to follow. From PEP 8:

> The preferred way of wrapping long lines is by using Python's implied line continuation inside parentheses, brackets and braces. Long lines can be broken over multiple lines by wrapping expressions in parentheses. These should be used in preference to using a backslash for line continuation.

_Note: Passing `--strict` will enforce the PEP 8 convention by disallowing backslash continuations._

##### Example

**Coconut:**
```coconut
with (open('/path/to/some/file/you/want/to/read') as file_1,
      open('/path/to/some/file/being/written', 'w') as file_2):
    file_2.write(file_1.read())
```

**Python:**
```coconut_python
# split into two with statements for Python 2.6 compatibility
with open('/path/to/some/file/you/want/to/read') as file_1:
    with open('/path/to/some/file/being/written', 'w') as file_2:
        file_2.write(file_1.read())
```

### Assignment Expression Chaining

Unlike Python, Coconut allows assignment expressions to be chained, as in `a := b := c`. Note, however, that assignment expressions in general are currently only supported on `--target 3.8` or higher.

##### Example

**Coconut:**
```coconut
(a := b := 1)
```

**Python:**
```coconut_python
(a := (b := 1))
```


## Built-Ins

```{contents}
---
local:
depth: 2
---
```

### Built-In Function Decorators

```{contents}
---
local:
depth: 1
---
```

#### `addpattern`

**addpattern**(_base\_func_, *_add\_funcs_, _allow\_any\_func_=`False`)

Takes one argument that is a [pattern-matching function](#pattern-matching-functions), and returns a decorator that adds the patterns in the existing function to the new function being decorated, where the existing patterns are checked first, then the new. `addpattern` also supports a shortcut syntax where the new patterns can be passed in directly.

Roughly equivalent to:
```coconut_python
def _add_pattern(base_func, add_func):
    def add_pattern_func(*args, **kwargs):
        try:
            return base_func(*args, **kwargs)
        except MatchError:
            return add_func(*args, **kwargs)
    return add_pattern_func
def addpattern(base_func, *add_funcs, allow_any_func=False):
    """Decorator to add a new case to a pattern-matching function (where the new case is checked last).

    Pass allow_any_func=True to allow any object as the base_func rather than just pattern-matching functions.
    If add_func is passed, addpattern(base_func, add_func) is equivalent to addpattern(base_func)(add_func).
    """
    if not add_funcs:
        return partial(addpattern, base_func)
    for add_func in add_funcs:
        base_func = _add_pattern(base_func, add_func)
    return base_func
```

If you want to give an `addpattern` function a docstring, make sure to put it on the _last_ function.

Note that the function taken by `addpattern` must be a pattern-matching function. If `addpattern` receives a non pattern-matching function, the function will not raise `MatchError`, and `addpattern` won't be able to detect the failed match. Thus, if a later function was meant to be called, `addpattern` will not know that the first match failed and the correct path will never be reached.

For example, the following code raises a `TypeError`:
```coconut
def print_type():
    print("Received no arguments.")

@addpattern(print_type)
def print_type(int()):
    print("Received an int.")

print_type()  # appears to work
print_type(1) # TypeError: print_type() takes 0 positional arguments but 1 was given
```

This can be fixed by using the `match` keyword. For example:
```coconut
match def print_type():
    print("Received no arguments.")

addpattern def print_type(int()):
    print("Received an int.")

print_type(1)  # Works as expected
print_type("This is a string.") # Raises MatchError
```

To make a pattern-matching function with several cases inside of an expression, pass a [statement lambda](#statement-lambdas) for each case to `addpattern` (each in its own parentheses, since a statement lambda captures any commas after it). For example:
```coconut
areas = shapes |> map$(addpattern(
    (def (Circle(r)) => math.pi * r**2),
    (def (Rectangle(w, h)) => w * h),
))
```

The last case in an `addpattern` function, however, doesn't have to be a pattern-matching function if it is intended to catch all remaining cases.

To catch this mistake, `addpattern` will emit a warning if passed what it believes to be a non-pattern-matching function. However, this warning can sometimes be erroneous if the original pattern-matching function has been wrapped in some way, in which case you can pass `allow_any_func=True` to dismiss the warning.

##### Example

**Coconut:**
```coconut
def factorial(0) = 1

@addpattern(factorial)
def factorial(n) = n * factorial(n - 1)
```
_Simple example of adding a new pattern to a pattern-matching function._

```coconut
"[A], [B]" |> windowsof$(3) |> map$(addpattern(
    (def (("[","A","]")) => "A"),
    (def (("[","B","]")) => "B"),
    (def ((_,_,_)) => None),
)) |> filter$((.is None) ..> (not)) |> list |> print
```
_An example of a case where using the `addpattern` function is necessary over the [`addpattern` keyword](#addpattern-functions) due to the use of in-line pattern-matching [statement lambdas](#statement-lambdas)._

**Python:**
_Can't be done without a complicated decorator definition and a long series of checks for each pattern-matching. See the compiled code for the Python syntax._

##### `prepattern`

**DEPRECATED:** Coconut also has a `prepattern` built-in, which adds patterns in the opposite order of `addpattern`; `prepattern` is defined as:

```coconut_python
def prepattern(base_func):
    """Decorator to add a new case to a pattern-matching function,
    where the new case is checked first."""
    def pattern_prepender(func):
        return addpattern(func)(base_func)
    return pattern_prepender
```
_Note: Passing `--strict` disables deprecated features._

#### `memoize`

**memoize**(_maxsize_=`None`, _typed_=`False`)

**memoize**(_user\_function_)

Coconut provides `functools.lru_cache` as a built-in under the name `memoize` with the modification that the _maxsize_ parameter is set to `None` by default. `memoize` makes the use case of optimizing recursive functions easier, as a _maxsize_ of `None` is usually what is desired in that case.

`memoize` also supports a special `maxsize=memoize.RECURSIVE` argument, which will allow the cache to grow without bound within a single call to the top-level function, but clear the cache after the top-level call returns. Each thread gets its own `memoize.RECURSIVE` cache, so top-level calls made from different threads at the same time never see or clear each other's caches. (Normal `memoize` caches, which come from `functools.lru_cache`, are shared between threads, and are thread-safe.)

Use of `memoize` requires `functools.lru_cache`, which exists in the Python 3 standard library, but under Python 2 will require `pip install backports.functools_lru_cache` to function. Additionally, if on Python 2 and `backports.functools_lru_cache` is present, Coconut will patch `functools` such that `functools.lru_cache = backports.functools_lru_cache.lru_cache`.

Note that, if the function to be memoized is a generator or otherwise returns an iterator, [`recursive_generator`](#recursive_generator) can also be used to achieve a similar effect, the use of which is required for recursive generators.

##### Python Docs

@**memoize**(_user\_function_)

@**memoize**(_maxsize=None, typed=False_)

Decorator to wrap a function with a memoizing callable that saves up to the _maxsize_ most recent calls. It can save time when an expensive or I/O bound function is periodically called with the same arguments.

Since a dictionary is used to cache results, the positional and keyword arguments to the function must be hashable.

Distinct argument patterns may be considered to be distinct calls with separate cache entries. For example, `f(a=1, b=2)` and `f(b=2, a=1)` differ in their keyword argument order and may have two separate cache entries.

If _user\_function_ is specified, it must be a callable. This allows the _memoize_ decorator to be applied directly to a user function, leaving the maxsize at its default value of `None`:
```coconut_python
@memoize
def count_vowels(sentence):
    return sum(sentence.count(vowel) for vowel in 'AEIOUaeiou')
```

If _maxsize_ is set to `None`, the LRU feature is disabled and the cache can grow without bound.

If _typed_ is set to true, function arguments of different types will be cached separately. If typed is false, the implementation will usually regard them as equivalent calls and only cache a single result. (Some types such as str and int may be cached separately even when typed is false.)

Note, type specificity applies only to the function’s immediate arguments rather than their contents. The scalar arguments, `Decimal(42)` and `Fraction(42)` are treated as distinct calls with distinct results. In contrast, the tuple arguments `('answer', Decimal(42))` and `('answer', Fraction(42))` are treated as equivalent.

The decorator also provides a `cache_clear()` function for clearing or invalidating the cache.

The original underlying function is accessible through the `__wrapped__` attribute. This is useful for introspection, for bypassing the cache, or for rewrapping the function with a different cache.

The cache keeps references to the arguments and return values until they age out of the cache or until the cache is cleared.

If a method is cached, the `self` instance argument is included in the cache. See [How do I cache method calls?](https://docs.python.org/3/faq/programming.html#faq-cache-method-calls)

An [LRU (least recently used) cache](https://en.wikipedia.org/wiki/Cache_replacement_policies#Least_recently_used_(LRU)) works best when the most recent calls are the best predictors of upcoming calls (for example, the most popular articles on a news server tend to change each day). The cache’s size limit assures that the cache does not grow without bound on long-running processes such as web servers.

In general, the LRU cache should only be used when you want to reuse previously computed values. Accordingly, it doesn’t make sense to cache functions with side-effects, functions that need to create distinct mutable objects on each call, or impure functions such as time() or random().

Example of efficiently computing Fibonacci numbers using a cache to implement a dynamic programming technique:
```coconut_pycon
>>> @memoize
    def fib(n):
        if n < 2:
            return n
        return fib(n-1) + fib(n-2)

>>> [fib(n) for n in range(16)]
[0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233, 377, 610]

>>> fib.cache_info()
CacheInfo(hits=28, misses=16, maxsize=None, currsize=16)
```

##### Example

**Coconut:**
```coconut
def fib(n if n < 2) = n

@memoize
@addpattern(fib)
def fib(n) = fib(n-1) + fib(n-2)
```

**Python:**
```coconut_python
try:
    from functools import lru_cache
except ImportError:
    from backports.functools_lru_cache import lru_cache
@lru_cache(maxsize=None)
def fib(n):
    if n < 2:
        return n
    return fib(n-1) + fib(n-2)
```

#### `override`

**override**(_func_)

Coconut provides the `@override` decorator to allow declaring a method definition in a subclass as an override of some parent class method. When `@override` is used on a method, if a method of the same name does not exist on some parent class, the class definition will raise a `RuntimeError`. `@override` works with other decorators such as `@classmethod` and `@staticmethod`, but only if `@override` is the outer-most decorator.

Additionally, `override` will present to type checkers as [`typing_extensions.override`](https://pypi.org/project/typing-extensions/).

##### Example

**Coconut:**
```coconut
class A:
    x = 1
    def f(self, y) = self.x + y

class B(A):
    @override
    def f(self, y) = self.x + y + 1
```

**Python:**
_Can't be done without a long decorator definition. The full definition of the decorator in Python can be found in the Coconut header._

#### `recursive_generator`

**recursive\_generator**(_func_)

Coconut provides a `recursive_generator` decorator that memoizes and makes [`reiterable`](#reiterable) any generator or other stateless function that returns an iterator. The `reiterable`s that `recursive_generator` returns always cache their items, so each item is only computed once, and, like all `reiterable`s, they're thread-safe. To use `recursive_generator` on a function, it must meet the following criteria:

1. your function either always `return`s an iterator or generates an iterator using `yield`,
2. when called multiple times with arguments that are equal, your function produces the same iterator (your function is stateless), and
3. your function gets called (usually calls itself) multiple times with the same arguments.

Like a function decorated with `functools.wraps`, a `recursive_generator` function has the `__name__`, `__qualname__`, `__doc__`, and `__module__` of the function it wraps (which is available as `__wrapped__`), and it can be pickled by name.

Importantly, `recursive_generator` also allows the resolution of a [nasty segmentation fault in Python's iterator logic that has never been fixed](https://bugs.python.org/issue14010). Specifically, instead of writing
```coconut
seq = get_elem() :: seq
```
which will crash due to the aforementioned Python issue, write
```coconut
@recursive_generator
def seq() = get_elem() :: seq()
```
which will work just fine.

One pitfall to keep in mind working with `recursive_generator` is that it shouldn't be used in contexts where the function can potentially be called multiple times with the same iterator object as an input, but with that object not actually corresponding to the same items (e.g. because the first time the object hasn't been iterated over yet and the second time it has been).

_Deprecated: `recursive_iterator` is available as a deprecated alias for `recursive_generator`. Note that deprecated features are disabled in `--strict` mode._

##### Example

**Coconut:**
```coconut
@recursive_generator
def fib() = (1, 1) :: map((+), fib(), fib()$[1:])
```

**Python:**
_Can't be done without a long decorator definition. The full definition of the decorator in Python can be found in the Coconut header._

### Built-In Types

```{contents}
---
local:
depth: 1
---
```

#### `multiset`

**multiset**(_iterable_=`None`, /, **kwds)

Coconut provides `multiset` as a built-in subclass of [`collections.Counter`](https://docs.python.org/3/library/collections.html#collections.Counter) that additionally implements the full [Set and MutableSet interfaces](https://docs.python.org/3/library/collections.abc.html).

For easily constructing multisets, Coconut also provides [multiset literals](#set-literals).

The new methods provided by `multiset` on top of `collections.Counter` are:
- multiset.**add**(_item_): Add an element to a multiset.
- multiset.**discard**(_item_): Remove an element from a multiset if it is a member.
- multiset.**remove**(_item_): Remove an element from a multiset; it must be a member.
- multiset.**pop**(): Remove and return one occurrence of some element of a multiset, raising a `KeyError` if it's empty. With arguments, `multiset.pop(item[, default])` is the same as `Counter.pop`.
- multiset.**isdisjoint**(_other_): Return True if a multiset has no elements in common with another iterable.
- multiset.**\_\_xor\_\_**(_other_): Return the symmetric difference of two multisets as a new multiset. Specifically: `a ^ b = (a - b) | (b - a)`
- multiset.**count**(_item_): Return the number of times an element occurs in a multiset. Equivalent to `multiset[item]`, but additionally verifies the count is non-negative.
- multiset.**\_\_fmap\_\_**(_func_): Apply a function to the contents of the multiset, preserving counts; magic method for [`fmap`](#fmap).

The operators `&`, `|`, `-`, and `^` (and `&=`, `|=`, `-=`, and `^=`), `<=`, `<`, `>=`, and `>` also work between a `multiset` and any other set, such as a `set`, a `frozenset`, or a dictionary's `.keys()`, which is treated as having each of its items once, e.g. `m{1, 1, 2} - {1} == m{1, 2}`. The result is a `multiset` even if the `multiset` is on the right, as in `{1, 3} | m{1, 1}`, unless the set on the left handles any iterable itself, as a dictionary's `.keys()` does.

Coconut also ensures that `multiset` supports [rich comparisons and `Counter.total()`](https://docs.python.org/3/library/collections.html#collections.Counter) on all Python versions.

##### Example

**Coconut:**
```coconut
my_multiset = m{1, 1, 2}
my_multiset.add(3)
my_multiset.remove(2)
print(my_multiset)
```

**Python:**
```coconut_python
from collections import Counter
my_counter = Counter((1, 1, 2))
my_counter[3] += 1
my_counter[2] -= 1
if my_counter[2] <= 0:
    del my_counter[2]
print(my_counter)
```

#### `frozendict`

**frozendict**(_mapping_=`()`, /, **kwargs)

Coconut provides Python 3.15's built-in [`frozendict`](https://docs.python.org/3.15/library/stdtypes.html#frozendict) ([PEP 814](https://peps.python.org/pep-0814/)) on all Python versions. On Python 3.15+, `frozendict` is Python's built-in, and on earlier versions, Coconut provides a backport that behaves the same way: a `frozendict` is an immutable mapping that's hashable (if its values are), and that keeps insertion order, but whose equality and hash don't depend on that order. Like `frozenset` for `set`, `frozendict` isn't a subclass of `dict` (though it equals a `dict` with the same items), and it doesn't support any of `dict`'s methods that would change it. `frozendict | mapping` makes a new `frozendict` (while `dict | frozendict` makes a new `dict`), and `fd |= mapping` rebinds `fd` to a new `frozendict`. [`fmap`](#fmap) of a `frozendict` is also a `frozendict`.

For easily constructing frozendicts, Coconut also provides [frozendict literals](#dict-literals).

Since immutable values can be shared between threads without any synchronization, `frozendict` is especially useful for passing data between threads (e.g. with [`thread_map`](#process_map-and-thread_map)), particularly on [free-threaded Python](#thread-safety-and-free-threaded-python).

##### Example

**Coconut:**
```coconut
defaults = fd{"color": "red", "size": 1}
settings = defaults | {"size": 2}
assert settings == {"color": "red", "size": 2} and defaults["size"] == 1
cache = {settings: "cached"}  # frozendicts can be dict keys
```

**Python:**
```coconut_python
from types import MappingProxyType
defaults = MappingProxyType({"color": "red", "size": 1})
settings = MappingProxyType({**defaults, "size": 2})
assert settings == {"color": "red", "size": 2} and defaults["size"] == 1
cache = {tuple(settings.items()): "cached"}  # MappingProxyType isn't hashable
```

#### `Expected`

**Expected**(_result_=`None`, _error_=`None`)

Coconut's `Expected` built-in is a Coconut [`data` type](#data) that represents a value that may or may not be an error, similar to Haskell's [`Either`](https://hackage.haskell.org/package/base-4.17.0.0/docs/Data-Either.html).

`Expected` is effectively equivalent to the following:
```coconut
NOT_GIVEN = sentinel("NOT_GIVEN")

data Expected[T, E <: BaseException = BaseException](result: T? = None, error: E? = None):
    def __new__(cls, result: T? | NOT_GIVEN = NOT_GIVEN, error: E? = None):
        if result is NOT_GIVEN and error is None:
            raise TypeError("Expected must have either a result or an error")
        if result is not NOT_GIVEN and error is not None:
            raise TypeError("Expected cannot have both a result and an error")
        return makedata(cls, None if result is NOT_GIVEN else result, error)
    def __repr__(self) -> str:
        if self.result is None and self.error is not None:
            return f"{self.__class__.__name__}(error={self.error!r})"
        return super().__repr__()
    def __bool__(self) -> bool:
        return self.error is None
    def __fmap__[U](self, func: T -> U) -> Expected[U, E]:
        """Maps func over the result if it exists.

        __fmap__ should be used directly only when fmap is not available (e.g. when consuming an Expected in vanilla Python).
        """
        return self.__class__(func(self.result)) if self else self
    def and_then[U, F <: BaseException](self, func: T -> Expected[U, F]) -> Expected[U, E | F]:
        """Maps a T -> Expected[U] over an Expected[T] to produce an Expected[U].
        Implements a monadic bind. Equivalent to fmap ..> .join()."""
        return self |> fmap$(func) |> .join()
    def join[F <: BaseException](self: Expected[Expected[T, F], E]) -> Expected[T, E | F]:
        """Monadic join. Converts Expected[Expected[T]] to Expected[T]."""
        if not self:
            return self
        if not self.result `isinstance` Expected:
            raise TypeError("Expected.join() requires an Expected[Expected[_]]")
        return self.result
    def map_error[F <: BaseException](self, func: E -> F) -> Expected[T, F]:
        """Maps func over the error if it exists."""
        return self if self else self.__class__(error=func(self.error))
    def handle[U, F <: BaseException](self, err_type: type[F], handler: F -> U) -> Expected[T | U, E]:
        """Recover from the given err_type by calling handler on the error to determine the result."""
        if not self and isinstance(self.error, err_type):
            return self.__class__(handler(self.error))
        return self
    def expect_error[F <: BaseException](self, *err_types: type[F]) -> Expected[T, F]:
        """Raise any errors that do not match the given error types."""
        if not self and not isinstance(self.error, err_types):
            raise self.error
        return self
    def unwrap(self) -> T:
        """Unwrap the result or raise the error."""
        if not self:
            raise self.error
        return self.result
    def or_else[U, F <: BaseException](self, func: E -> Expected[U, F]) -> Expected[T | U, F]:
        """Return self if no error, otherwise return the result of evaluating func on the error."""
        if self:
            return self
        got = func(self.error)
        if not got `isinstance` Expected:
            raise TypeError("Expected.or_else() requires a function that returns an Expected")
        return got
    def result_or_else[U](self, func: E -> U) -> T | U:
        """Return the result if it exists, otherwise return the result of evaluating func on the error."""
        return self.result if self else func(self.error)
    def result_or[U](self, default: U) -> T | U:
        """Return the result if it exists, otherwise return the default.

        Since .result_or() completely silences errors, it is highly recommended that you
        call .expect_error() first to explicitly declare what errors you are okay silencing.
        """
        return self.result if self else default
```

`Expected` is primarily used as the return type for [`safe_call`](#safe_call).

Generally, the best way to use `Expected` is with [`fmap`](#fmap), which will apply a function to the result if it exists, or otherwise retain the error. If you want to sequence multiple `Expected`-returning operations, `.and_then` should be used instead of `fmap`. To handle specific errors, the following patterns are equivalent:
```coconut
safe_call(might_raise_IOError).handle(IOError, const 10).unwrap()
safe_call(might_raise_IOError).expect_error(IOError).result_or(10)
```

To match against an `Expected`, just:
```coconut
match some_expected:
    case Expected(res):
        print("result:", res)
    case Expected(error=err):
        print("error:", err)
```
Put the case for the result first, since `Expected(error=err)` also matches a result of `None`. (Likewise, `Expected(error=None)` only matches a result of `None`, which Coconut warns about, so use `Expected(_)` to match any result, or `Expected(None)` for just `None`.)

To say what kind of error an `Expected` can have, give its type a second argument, which type checkers use as the type of `err` above (`Expected[T]` by itself means `Expected[T, BaseException]`):
```coconut
class ParseError(Exception):
    def __init__(self, line: int) -> None:
        super().__init__(f"syntax error on line {line}")
        self.line = line

def parse(text: str) -> Expected[str[], ParseError]:
    lines = text.splitlines()
    for i, line in enumerate(lines, start=1):
        if line.endswith("\\"):
            return Expected(error=ParseError(i))
    return Expected(lines)

def add_up(lines: str[]) -> Expected[int, ValueError] =
    safe_call(=> sum(map(int, lines))).expect_error(ValueError)

def describe(text: str) -> str:
    match parse(text).and_then(add_up):  # an Expected[int, ParseError | ValueError]
        case Expected(total):
            return f"adds up to {total}"
        case Expected(error=ParseError() as err):
            return f"line {err.line} never ends"
        case Expected(error=ValueError()):
            return "has something that isn't a number"
```
Since it could catch any `Exception`, `safe_call` gives an `Expected[T, Exception]`, which `.expect_error` then narrows down to the errors that it's given (raising any others). `and_then` and `join` can give either of the two errors, and `or_else` and `map_error` only the new one. An `Expected` that's made with a result can be used as one with any type of error, so for type checkers to check the errors of a variable that starts out as one, annotate it, as in `total: Expected[int, ParseError] = Expected(0)`.

An `Expected`'s error has to be an exception. If the errors in your code are data instead, use a [`union`](#union) of your own:
```coconut
union Result[T, E]:
    data Ok(value: T)
    data Err(error: E)
```

##### Example

**Coconut:**
```coconut
def try_divide(x: float, y: float) -> Expected[float]:
    try:
        return Expected(x / y)
    except Exception as err:
        return Expected(error=err)

try_divide(1, 2) |> fmap$(.+1) |> print
try_divide(1, 0) |> fmap$(.+1) |> print
```

**Python:**
_Can't be done without a complex `Expected` definition. See the compiled code for the Python syntax._

#### `sentinel`

**sentinel**(_name_, /, \*, _repr_=`None`)

Coconut provides Python 3.15's built-in [`sentinel`](https://docs.python.org/3.15/library/functions.html#sentinel) ([PEP 661](https://peps.python.org/pep-0661/)) on all Python versions. On Python 3.15+, `sentinel` is Python's built-in, and on earlier versions, Coconut provides a backport that behaves the same way. `sentinel("NAME")` makes a unique object for representing a special value, such as a missing argument, that can't be confused with any value that a user might pass (as `None` can). It should be assigned to a variable of the same name.

Compared to the usual `object()`, a `sentinel`:

- shows up as its name (or _repr_, if it's given), e.g. in the signatures that `help` shows,
- stays the same object when it's copied, or when it's pickled if it was assigned to its name at the top level of a module (so it can be passed to [`process_map`](#process_map-and-thread_map)), and
- can be used as its own type, e.g. `int | MISSING`, which type checkers narrow when it's compared using `is` or matched against an [`is` pattern](#match).

_Note: MyPy supports sentinels as types as of MyPy 2.5, and Pyright doesn't accept the `repr` argument yet._

##### Example

**Coconut:**
```coconut
MISSING = sentinel("MISSING")

def first(xs, default=MISSING):
    match [x] :: _ in xs:
        return x
    if default is MISSING:
        raise ValueError("first() of an empty iterable")
    return default
```

**Python:**
```coconut_python
class Missing:
    def __repr__(self):
        return "MISSING"
    def __reduce__(self):
        return "MISSING"

MISSING = Missing()

def first(xs, default=MISSING):
    for x in xs:
        return x
    if default is MISSING:
        raise ValueError("first() of an empty iterable")
    return default
```

#### `MatchError`

A `MatchError` is raised when a [destructuring assignment](#destructuring-assignment) or [pattern-matching function](#pattern-matching-functions) fails, and thus `MatchError` is provided as a built-in for catching those errors. `MatchError` objects support three attributes:
- `pattern`: a string with the source code of the failed pattern, shortened if it's very long. For a pattern-matching function or [`data`](#data) type, that's its definition up to the end of its parameters, and for anything else, it's the line that the pattern is on. In either case, it's as it'd be written on one line if it's on several, without any comments between them (but only what's on the first line of what comes after the pattern, with `...` for the rest of any brackets that go on after it).
- `value`: the object that failed to match that pattern. For a pattern-matching function, that's the tuple of the positional arguments that it was called with.
- `message`: the full error message. For a pattern-matching function, it also names any keyword arguments that were left unmatched. If a [data](#data) pattern didn't match because of the fields that it leaves out, which have to have their defaults, it says which those are (and that `class <name>(...)` or adding `**_` would ignore them). To avoid unnecessary `repr` calls, `MatchError` only computes the `message` once it is actually requested.

[Tracebacks](#tracebacks) also say which part of the pattern didn't match which part of the value, e.g. `items[1].price is None, but the pattern needs an int`.

Additionally, if you are using [view patterns](#match), you might need to raise your own `MatchError` (though you can also just use a destructuring assignment or pattern-matching function definition to do so). To raise your own `MatchError`, just `raise MatchError(pattern, value)` (both arguments are optional).

When Coconut code that was compiled separately is used together (for example, several installed Coconut packages, or a compiled package imported in the interpreter), every copy of Coconut's built-ins uses the same `MatchError` class, so a `MatchError` raised by any of that code can be caught by `except MatchError` in any other. See [Using Separately Compiled Code Together](#using-separately-compiled-code-together) for what else is shared, and for the limits when some of the code was compiled by an older version of Coconut.

#### `CoconutWarning`

`CoconutWarning` is the [`Warning`](https://docs.python.org/3/library/exceptions.html#Warning) subclass used for all runtime Coconut warnings; see [`warnings`](https://docs.python.org/3/library/warnings.html). As with [`MatchError`](#matcherror), all Coconut code in the same program uses the same `CoconutWarning` class, even when it was [compiled separately](#using-separately-compiled-code-together).

### Generic Built-In Functions

```{contents}
---
local:
depth: 1
---
```

#### `fmap`

**fmap**(_func_, _obj_)

In Haskell, `fmap(func, obj)` takes a data type `obj` and returns a new data type with `func` mapped over the contents. Coconut's `fmap` function does the exact same thing for Coconut's [data types](#data).

`fmap` can also be used on the built-in objects `str`, `dict`, `list`, `tuple`, `set`, `frozenset`, `bytes`, and `bytearray`, as well as `collections.deque`, `collections.UserList`, and `array.array`, as a variant of `map` that returns back an object of the same type (keeping the `maxlen` of a `deque` and the `typecode` of an `array`, which has to be able to hold what the function returns).

Since the result is put back together into the same type, `fmap` over a `str` requires the function to return `str`s, and `fmap` over a `bytes` or `bytearray` requires it to return `int`s (anything else is a `TypeError`; use `map` instead for other results). That includes subclasses of these types: `fmap` over a subclass of `str`, `bytes`, or `bytearray` puts the results together into a `str`, `bytes`, or `bytearray` and then calls the subclass on that, so it gives back an object of the subclass (and if calling the subclass raises an error, so does `fmap`; to make `fmap` work for a subclass whose constructor takes something else, define `__fmap__`, as below).

For `dict`, or any other `collections.abc.Mapping`, `fmap` will map over the mapping's `.items()` instead of the default iteration through its `.keys()`, with the new mapping reconstructed from the mapped over items (keeping the `default_factory` of a `collections.defaultdict`). That includes `collections.OrderedDict`, `collections.Counter`, `collections.UserDict`, `types.MappingProxyType`, and `collections.ChainMap`, whose separate maps become one new map with all of the mapped over items in it (since its `.items()` are those of all of its maps together). _Deprecated: `fmap$(starmap_over_mappings=True)` will `starmap` over the `.items()` instead of `map` over them._

For iterators, `range`s, and `collections.abc.MappingView`s (such as what a `dict`'s `.keys()`, `.values()`, and `.items()` return), which can't be put back together from what the function returns, `fmap` returns a lazy [`map`](#enhanced-built-ins).

For asynchronous iterables, `fmap` is equivalent to
```coconut_python
async def fmap_over_async_iters(func, async_iter):
    async for item in async_iter:
        yield func(item)
```
which allows mapping a synchronous function over an asynchronous iterable, except that closing what `fmap` returns with `aclose` also closes `async_iter`, if it has an `aclose`, so `aclosing(fmap(func, async_gen()))` cleans up `async_gen` right away (see [`async with for`](#async-with-for)). To map an asynchronous function over an asynchronous iterable, use an asynchronous generator expression, as in `(await async_func(item) async for item in async_iter)`. To map one over a synchronous iterable, see [`async_map`](#async_map).

Some objects from external libraries are also given special support:
* For [`numpy`](#numpy-integration) objects, `fmap` will call the function once for each element, as [`np.vectorize`](https://numpy.org/doc/stable/reference/generated/numpy.vectorize.html) does, but gives the new array a type that fits all of the results, rather than that of the first one (`object` if there's no better one). That's much slower than `numpy`'s own operators and functions, so, when there's a way to write it without `fmap`, as in `arr * 2` rather than `arr |> fmap$(. * 2)`, prefer that.
* For [`pandas`](https://pandas.pydata.org/) objects, `fmap` will use [`.apply`](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.apply.html) along the last axis (so row-wise for `DataFrame`'s, element-wise for `Series`'s).
* For [`xarray`](https://docs.xarray.dev/en/stable/) objects, `fmap` will first convert them into `pandas` objects, apply `fmap`, then convert them back (a `DataArray` keeps its name, dimensions, coordinates, and attributes).
* For other arrays that implement the [Python array API standard](#numpy-integration), `fmap` will call the function on each element (as a zero-dimensional array) and put the results in an array of the same shape.

The behavior of `fmap` for a given object can be overridden by defining an `__fmap__(self, func)` magic method that will be called whenever `fmap` is invoked on that object. Note that `__fmap__` implementations should always satisfy the [Functor Laws](https://wiki.haskell.org/Functor).

_Deprecated: `fmap(func, obj, fallback_to_init=True)` will fall back to `obj.__class__(map(func, obj))` if no `fmap` implementation is available rather than raise `TypeError`._

##### Example

**Coconut:**
```coconut
[1, 2, 3] |> fmap$(x => x+1) == [2, 3, 4]

class Maybe
data Nothing() from Maybe
data Just(n) from Maybe

Just(3) |> fmap$(x => x*2) == Just(6)
Nothing() |> fmap$(x => x*2) == Nothing()
```

**Python:**
_Can't be done without a series of method definitions for each data type. See the compiled code for the Python syntax._

#### `call`

**call**(_func_, /, *_args_, \*\*_kwargs_)

Coconut's `call` simply implements function application. Thus, `call` is effectively equivalent to
```coconut
def call(f, /, *args, **kwargs) = f(*args, **kwargs)
```

`call` is primarily useful as an [operator function](#operator-functions) for function application when writing in a point-free style.

_Deprecated: `of` is available as a deprecated alias for `call`. Note that deprecated features are disabled in `--strict` mode._

#### `safe_call`

**safe_call**(_func_, /, *_args_, \*\*_kwargs_)

Coconut's `safe_call` is a version of [`call`](#call) that catches any `Exception`s and returns an [`Expected`](#expected) (an `Expected[T, Exception]`, for type checkers) containing either the result or the error.

`safe_call` is effectively equivalent to:
```coconut
def safe_call(f, /, *args, **kwargs):
    try:
        return Expected(f(*args, **kwargs))
    except Exception as err:
        return Expected(error=err)
```

To define a function that always returns an `Expected` rather than raising any `Exception`s, simply decorate it with `@safe_call$`.

Calling an `async` function only creates a coroutine, so `safe_call(async_func, x)` is an `Expected` with that coroutine in it, and doesn't catch what's raised when it's awaited. To do that, use a function like
```coconut
async def async_safe_call(f, /, *args, **kwargs):
    try:
        return Expected(await f(*args, **kwargs))
    except Exception as err:
        return Expected(error=err)
```
as in `await async_safe_call(async_func, x)`. (Since `asyncio.CancelledError` isn't an `Exception` on Python 3.8 and above, that lets it be cancelled.)

##### Example

**Coconut:**
```coconut
res, err = safe_call(=> 1 / 0) |> fmap$(.+1)
```

**Python:**
_Can't be done without a complex `Expected` definition. See the compiled code for the Python syntax._

#### `ident`

**ident**(_x_, *, _side\_effect_=`None`)

Coconut's `ident` is the identity function, generally equivalent to `x => x`.

`ident` also accepts one keyword-only argument, `side_effect`, which specifies a function to call on the argument before it is returned. Thus, `ident` is effectively equivalent to:
```coconut
def ident(x, *, side_effect=None):
    if side_effect is not None:
        side_effect(x)
    return x
```

`ident` is primarily useful when writing in a point-free style (e.g. in combination with [`lift`](#lift-and-lift_apart)) or for debugging [pipes](#pipes), where `ident$(side_effect=print)` (what other languages call `tap`, `peek`, or `dbg`) lets you see what is being piped without changing it. To print each item of an iterator as it's consumed, rather than the iterator itself, map it over the iterator instead.

##### Example

**Coconut:**
```coconut
dbg = ident$(side_effect=print)
total = [1, 2, 3] |> map$(. * 2) |> list |> dbg |> sum  # prints [2, 4, 6]
labeled = range(3) |> map$(ident$(side_effect=print$("item:"))) |> list  # prints item: 0, item: 1, item: 2
```

**Python:**
```coconut_python
doubled = [x * 2 for x in [1, 2, 3]]
print(doubled)
total = sum(doubled)
labeled = []
for x in range(3):
    print("item:", x)
    labeled.append(x)
```

#### `const`

**const**(_value_)

Coconut's `const` simply constructs a function that, whatever its arguments, just returns the given value. Thus, `const` is equivalent to a pickleable version of
```coconut
def const(value) = (*args, **kwargs) => value
```

`const` is primarily useful when writing in a point-free style (e.g. in combination with [`lift`](#lift-and-lift_apart)).

#### `flip`

**flip**(_func_, _nargs_=`None`)

Coconut's `flip(f, nargs=None)` is a higher-order function that, given a function `f`, returns a new function with reversed argument order. If `nargs` is passed, only the first `nargs` arguments are reversed.

For the binary case, `flip` works as
```coconut
flip(f, 2)(x, y) == f(y, x)
```
such that `flip$(?, 2)` implements the `C` combinator (`flip` in Haskell).

In the general case, `flip` (which raises a `ValueError` if `nargs` is negative) is equivalent to a pickleable version of
```coconut
def flip(f, nargs=None) =
    (*args, **kwargs) => (
        f(*args[::-1], **kwargs) if nargs is None
        else f(*(args[:nargs][::-1] + args[nargs:]), **kwargs)
    )
```

#### `lift` and `lift_apart`

##### **lift**(_func_)

##### **lift**(_func_, *_func\_args_, **_func\_kwargs_)

Coconut's `lift` built-in is a higher-order function that takes in a function and “lifts” it up so that all of its arguments are functions.

As a simple example, for a binary function `f(x, y)` and two unary functions `g(z)` and `h(z)`, `lift` works as
```coconut
lift(f)(g, h)(z) == f(g(z), h(z))
```
such that in this case `lift` implements the `S'` combinator (`liftA2` or `liftM2` in Haskell).

In the general case, `lift` is equivalent to a pickleable version of
```coconut
def lift(f) = (
    (*func_args, **func_kwargs) =>
        (*args, **kwargs) =>
            f(
                *(g(*args, **kwargs) for g in func_args),
                **{k: h(*args, **kwargs) for k, h in func_kwargs.items()}
            )
)
```

`lift` also supports a shortcut form such that `lift(f, *func_args, **func_kwargs)` is equivalent to `lift(f)(*func_args, **func_kwargs)`.

##### **lift\_apart**(_func_)

##### **lift\_apart**(_func_, *_func\_args_, **_func\_kwargs_)

Coconut's `lift_apart` built-in is very similar to `lift`, except instead of duplicating the final arguments to each function, it separates them out.

For a binary function `f(x, y)` and two unary functions `g(z)` and `h(z)`, `lift_apart` works as
```coconut
lift_apart(f)(g, h)(z, w) == f(g(z), h(w))
```
such that in this case `lift_apart` implements the `D2` combinator.

In the general case, `lift_apart` is equivalent to a pickleable version of
```coconut
def lift_apart(f) = (
    (*func_args, **func_kwargs) =>
        (*args, **kwargs) =>
            f(
                *(f(x) for f, x in zip(func_args, args, strict=True)),
                **{k: func_kwargs[k](kwargs[k]) for k in func_kwargs.keys() | kwargs.keys()},
            )
)
```

`lift_apart` supports the same shortcut form as `lift`.

##### Examples

**Coconut:**
```coconut
xs_and_xsp1 = ident `lift(zip)` map$(=>_+1)
min_and_max = lift(,)(min, max)
plus_and_times = (+) `lift(,)` (*)
```

**Python:**
```coconut_python
def xs_and_xsp1(xs):
    return zip(xs, map(lambda x: x + 1, xs))
def min_and_max(xs):
    return min(xs), max(xs)
def plus_and_times(x, y):
    return x + y, x * y
```

**Coconut:**
```coconut
first_false_and_last_true = (
    lift(,)(ident, reversed)
    ..*> lift_apart(,)(dropwhile$(bool), dropwhile$(not))
    ..*> lift_apart(,)(.$[0], .$[0])
)
```

**Python:**
```coconut_python
from itertools import dropwhile

def first_false_and_last_true(xs):
    rev_xs = reversed(xs)
    return (
        next(dropwhile(bool, xs)),
        next(dropwhile(lambda x: not x, rev_xs)),
    )
```

#### `and_then` and `and_then_await`

**and\_then**(_first\_async\_func_, _second\_func_)

**and\_then\_await**(_first\_async\_func_, _second\_async\_func_)

Coconut provides the `and_then` and `and_then_await` built-ins for composing `async` functions. Specifically:
* To forwards compose an async function `async_f` with a normal function `g` (such that `g` is called on the result of `await`ing `async_f`), write ``async_f `and_then` g``.
* To forwards compose an async function `async_f` with another async function `async_g` (such that `async_g` is called on the result of `await`ing `async_f`, and then `async_g` is itself awaited), write ``async_f `and_then_await` async_g``.
* To forwards compose a normal function `f` with an async function `async_g` (such that `async_g` is called on the result of `f`), just write `f ..> async_g`.

Note that all of the above will always result in the resulting composition being an `async` function.

The built-ins are effectively equivalent to:
```coconut
def and_then[**T, U, V](
    first_async_func: async (**T) -> U,
    second_func: U -> V,
) -> async (**T) -> V =
    async def (*args, **kwargs) => (
        first_async_func(*args, **kwargs)
        |> await
        |> second_func
    )

def and_then_await[**T, U, V](
    first_async_func: async (**T) -> U,
    second_async_func: async U -> V,
) -> async (**T) -> V =
    async def (*args, **kwargs) => (
        first_async_func(*args, **kwargs)
        |> await
        |> second_async_func
        |> await
    )
```

Like normal [function composition](#function-composition), `and_then` and `and_then_await` will preserve all metadata attached to the first function in the composition.

##### Example

**Coconut:**
```coconut
load_and_send_data = (
    load_data_async
    `and_then` proc_data
    `and_then_await` send_data
)
```

**Python:**
```coconut_python
async def load_and_send_data():
    return await send_data(proc_data(await load_data_async()))
```

#### `makedata`

**makedata**(_data\_type_, *_args_)

Coconut provides the `makedata` function to construct a container given the desired type and contents. This is particularly useful when writing alternative constructors for [`data`](#data) types by overwriting `__new__`, since it allows direct access to the base constructor of the data type created with the Coconut `data` statement.

`makedata` takes the data type to construct as the first argument, and the objects to put in that container as the rest of the arguments.

`makedata` can also be used to extract the underlying constructor for [`match data`](#match-data) types that bypasses the normal pattern-matching constructor.

Additionally, `makedata` can also be called with non-`data` type as the first argument, in which case it will do its best to construct the given type of object with the given arguments. This functionality is used internally by `fmap`.

##### `datamaker`

**DEPRECATED:** Coconut also has a `datamaker` built-in, which partially applies `makedata`; `datamaker` is defined as:
```coconut
def datamaker(data_type):
    """Get the original constructor of the given data type or class."""
    return makedata$(data_type)
```
_Note: Passing `--strict` disables deprecated features._

##### Example

**Coconut:**
```coconut
data Tuple(elems):
    def __new__(cls, *elems):
        return elems |> makedata$(cls)
```

**Python:**
_Can't be done without a series of method definitions for each data type. See the compiled code for the Python syntax._

#### `derive_data_methods`

**derive\_data\_methods**(_cls_)

Coconut provides the `derive_data_methods` class decorator to derive the comparison and sequence methods that a [`data`](#data) type doesn't define from the ones that it does, so that all of them agree, rather than the ones that it doesn't define still using the tuple of its fields. Without it, Coconut warns about a `data` type that defines only some of these methods (see [`data`](#data)).

- **Ordering.** From any of `__lt__`, `__le__`, `__gt__`, and `__ge__` (and `__eq__`, which is the `data` type's own unless it defines one), `derive_data_methods` derives the rest, as [`functools.total_ordering`](https://docs.python.org/3/library/functools.html#functools.total_ordering) does for other classes (but can't for `data` types, since `tuple` defines all four).
- **Sequence methods.** From `__getitem__` and `__len__`, `derive_data_methods` derives `__iter__`, and from `__iter__` (the derived one, or the `data` type's own), it derives `__contains__`, `count`, and `index`, as [`collections.abc.Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence) does. `reversed` and [iterator slicing](#iterator-slicing) already go through `__getitem__` and `__len__`. A `data` type that defines any of `__iter__`, `__reversed__`, and `__iter_getitem__` without both `__getitem__` and `__len__` makes `derive_data_methods` raise a `TypeError` saying which of them to define, since they would otherwise still use the tuple of its fields.

`derive_data_methods` keeps whatever methods the `data` type defines itself, including ones that it inherits, and never derives `__hash__`, so a `data` type that defines `__eq__` should still define a `__hash__` to go with it. Everything about the fields themselves, such as accessing them by name, equality, pickling, [`fmap`](#fmap), and data patterns, still uses the fields, as it does for any other `data` type.

For a [`union`](#union), put `@derive_data_methods` before each of its `data` variants, rather than before the `union` line (which raises a `TypeError`); it then derives each variant's methods from the ones that the variant and the `with:` block of its union define.

`derive_data_methods` only works on `data` types: for other classes, use `functools.total_ordering` for comparisons, or inherit from [`collections.abc.Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence) for sequence methods.

Type checkers see what a `data` type decorated with `derive_data_methods` gives when it's iterated over as whatever its `__getitem__` returns (or, if it defines its own `__iter__`, what that gives; see [`data`](#data)). They don't see the other methods that it derives, but see `tuple`'s versions of them instead, which can do the same things but take more types: they accept anything in `in`, `count`, and `index`, and any `tuple` in the comparisons that the `data` type doesn't define itself.

##### Example

**Coconut:**
```coconut
@derive_data_methods
data Version(major, minor):
    def __lt__(self, other) = (self.major, -self.minor) < (other.major, -other.minor)

assert Version(1, 3) <= Version(1, 2) and Version(2, 0) > Version(1, 9)

@derive_data_methods
data Span(lo, hi):
    def __getitem__(self, i) = range(self.lo, self.hi)[i]
    def __len__(self) = self.hi - self.lo

assert list(Span(3, 6)) == [3, 4, 5] and 4 in Span(3, 6)
```

**Python:**
_Can't be done without a series of method definitions for each data type. See the compiled code for the Python syntax._

### Built-Ins for Working with Iterators

```{contents}
---
local:
depth: 1
---
```

#### Features of Iterator Built-Ins

Coconut's lazy iterator built-ins (`map`, `zip`, `filter`, `reversed`, `enumerate`, `starmap`, `zip_longest`, `takewhile`, `dropwhile`, `flatten`, `scan`, `count`, `cycle`, `iterate`, `unfold`, `cartesian_product`, `multi_enumerate`, `groupsof`, `windowsof`, `process_map`, and `thread_map`) all return objects, rather than one-shot iterators, that support:

- Iterating over them multiple times. Iterating over one of these objects never changes it, so it gives the same results every time, as long as the iterables it was given can also be iterated over multiple times. (Built-ins that aren't given any iterables, like `count`, `iterate`, and `unfold`, can always be iterated over again. Similarly, unlike Python's `reversed`, Coconut's `reversed` of something like a `dict` can be iterated over again.) To make any other iterator reiterable, use [`reiterable`](#reiterable).
- `in`, `.count()`, and `.index()` (with the same semantics as for lists), none of which use up the object or the iterators it was given.
- `copy.copy`, which makes the iterators the object was given reiterable, so that both the copy and the original can be iterated over.
- `repr`, pickling, and `==` and `hash` by the arguments they were given. As for Python's versions of them, neither `==` nor `hash` ever raises an error, and two objects that are equal stay equal: an argument that can't be hashed, such as a list, could change later, so it only ever counts as equal to itself. That is, `map(f, xs) == map(f, xs)` for the same list `xs` and `map(f, (1, 2)) == map(f, (1, 2))`, but `map(f, [1, 2]) != map(f, [1, 2])`.
- [`fmap`](#fmap) and [iterator slicing](#iterator-slicing), where iterator slicing gives a result that can also be iterated over multiple times.
- `bool`, which is always `True` (even when the object is empty, since knowing that would require iterating over it).
- Raising a `TypeError` as soon as they're made, rather than once they're iterated over, if what they're given to iterate over isn't iterable (or if the function given to `scan`, `takewhile`, `dropwhile`, `iterate`, or `unfold` isn't callable).

To get the length of one of these objects only if it's known without iterating over it, use Python's `operator.length_hint(xs, -1)`, which is `-1` if it isn't (as in `operator.length_hint(map(f, iter(xs)), -1)`). An `isinstance` check can't tell, since most of their classes define `__len__`, which raises a `TypeError` if the length isn't known.

Additionally, when the iterables they're given support `len` and indexing (e.g. lists, tuples, and ranges), these built-ins support `len`, indexing, slicing, and `reversed` without iterating over everything:

- `map`, `zip`, `zip_longest`, `starmap`, `enumerate`, `reversed`, `cartesian_product`, `groupsof`, and `windowsof`: all of `len`, indexing, slicing, and `reversed` (and Coconut's `map`, `zip`, `zip_longest`, `starmap`, and `enumerate` support indexing even into iterators, by indexing into each underlying iterable),
- `iterate` and `cycle`: indexing and slicing always, and `len` and `reversed` when _times_ is passed,
- `count`: indexing and slicing,
- `multi_enumerate`: indexing, and `len` for [`numpy`](#numpy-integration) arrays (and other arrays),
- `scan`: `len`,
- `flatten`: `reversed`,
- `filter`, `takewhile`, `dropwhile`, and `unfold`: none of these, since their lengths aren't known without iterating over them (use [iterator slicing](#iterator-slicing) instead).

#### Enhanced Built-Ins

Coconut's `map`, `zip`, `filter`, `reversed`, and `enumerate` objects are enhanced versions of their Python equivalents that support all of the [features of iterator built-ins](#features-of-iterator-built-ins) above, including:

- The ability to be iterated over multiple times if the underlying iterators can be iterated over multiple times.
  - _Note: This is the main way in which Coconut can do something different for what's valid Python: code that takes some items from one of these objects (with `next`, `itertools.islice`, or a `for` loop that it leaves with `break`) and then iterates over the same object again, expecting only the items that are left, gets all of them again instead. To get an iterator that remembers where it is, as Python's versions are, use `iter`, as in `items = iter(enumerate(xs))`, or the `py_` versions. Coconut warns (with [`--strict`](#strict-mode), it's an error) where it can tell that code does this, which is when a variable's only value is a call of one of these built-ins, as in `items = enumerate(xs)`, and the same function then partly iterates over it and iterates over it again, partly iterates over it in a loop, or zips it with itself (as in `zip(items, items)`, which gives pairs of items that are next to each other in Python). If starting over is what you want, say so with `items = reiterable(enumerate(xs))` or, for `next`, `next(iter(items))`._
- `in`, `.count()`, and `.index()`
- `reversed`
- `repr`
- `next()`, as with Python's versions (e.g. `next(reversed(d))` gives the last key of a `dict` `d`), which takes items from a separate iterator, so it doesn't change what iterating over the object gives when the iterables it was given can be iterated over multiple times. `next` is supported so that Python code that calls it on these objects keeps working, but Coconut code should iterate over them instead. Pickling one of these objects (other than a `reversed`) doesn't keep where `next` was up to: like iterating over it, calling `next` on the unpickled object starts again from the first item.
  - _Note: `reversed` of a `range` is another `range`, as in `reversed(range(3)) == range(2, -1, -1)`, and `next` raises a `TypeError` for a `range`, so use `next(iter(reversed(range(3))))`, which Coconut warns about too._
- Optimized normal (and iterator) indexing/slicing (`map`, `zip`, `reversed`, and `enumerate` but not `filter`).
  - _Note: Coconut's `reversed` can be given an iterator, which can't be reversed, such as a generator: then `reversed(it)[0]` gives the last item of `it`, and `reversed(it)[:3]` its last three items in reverse order, but iterating over `reversed(it)` (or calling `next` on it) raises a `TypeError`. To iterate over an iterator in reverse, use `reversed(list(it))`._
- `len` (all but `filter`) (though `bool` will still always yield `True`).
- [PEP 618](https://peps.python.org/pep-0618/) `zip(..., strict=True)` support on all Python versions.
- Added `strict=True` support to `map` as well (enforces that iterables are the same length in the multi-iterable case; uses `zip` under the hood such that errors will show up as `zip(..., strict=True)` errors).
- Added attributes which subclasses can make use of to get at the original arguments to the object:
  * `map`: `func`, `iters`
  * `zip`: `iters`
  * `filter`: `func`, `iter`
  * `reversed`: `iter`
  * `enumerate`: `iter`, `start`

##### Indexing into other built-ins

Though Coconut provides random access indexing/slicing to `range`, `map`, `zip`, `reversed`, and `enumerate`, Coconut cannot index into built-ins like `filter`, `takewhile`, or `dropwhile` directly, as there is no efficient way to do so.

```coconut
range(10) |> filter$(i => i>3) |> .[0]  # doesn't work
```

In order to make this work, you can explicitly use iterator slicing, which is less efficient in the general case:

```coconut
range(10) |> filter$(i => i>3) |> .$[0]  # works
```

For more information on Coconut's iterator slicing, see [here](#iterator-slicing).

##### Examples

**Coconut:**
```coconut
map((+), range(5), range(6)) |> len |> print
range(10) |> filter$((x) => x < 5) |> reversed |> tuple |> print
```

**Python:**
_Can't be done without defining a custom `map` type. The full definition of `map` can be found in the Coconut header._

**Coconut:**
```coconut
range(0, 12, 2)[4]  # 8

map((. * 2), range(10))[2]  # 4
```

**Python:**
_Can’t be done quickly without Coconut’s iterable indexing, which requires many complicated pieces. The necessary definitions in Python can be found in the Coconut header._

#### `reduce`

**reduce**(_function_, _iterable_[, _initial_])

Coconut re-introduces Python 2's `reduce` built-in, using the `functools.reduce` version. Additionally, unlike `functools.reduce`, Coconut's `reduce` always supports keyword arguments.

##### Python Docs

**reduce**(_function, iterable_**[**_, initial_**]**)

Apply _function_ of two arguments cumulatively to the items of _sequence_, from left to right, so as to reduce the sequence to a single value. For example, `reduce((x, y) => x+y, [1, 2, 3, 4, 5])` calculates `((((1+2)+3)+4)+5)`. The left argument, _x_, is the accumulated value and the right argument, _y_, is the update value from the _sequence_. If the optional _initial_ is present, it is placed before the items of the sequence in the calculation, and serves as a default when the sequence is empty. If _initial_ is not given and _sequence_ contains only one item, the first item is returned.

##### Example

**Coconut:**
```coconut
product = reduce$(*)
range(1, 10) |> product |> print
```

**Python:**
```coconut_python
import operator
import functools
product = functools.partial(functools.reduce, operator.mul)
print(product(range(1, 10)))
```

#### `reiterable`

**reiterable**(_iterable_)

`reiterable` wraps the given iterable to ensure that every time the `reiterable` is iterated over, it produces the same results. Note that the result need not be a `reiterable` object if the given iterable is already reiterable.

`reiterable` caches the items of the given iterator as they're computed, so each item is only computed once. (If the given iterable can be copied, though, as Coconut's lazy built-ins like [`map`](#enhanced-built-ins) can, `reiterable` iterates over copies of it instead, so e.g. a [`map`](#enhanced-built-ins)'s or an [`unfold`](#unfold)'s function is called again each time. To only compute each item once even then, as when the function isn't pure, give `reiterable` an ordinary iterator: `reiterable(iter(unfold(func, seed)))`.) `reiterable` objects also support indexing, such that `reiterable(it)[n]` only computes the first `n + 1` items of `it`, and only the first time, as well as `in`, `reversed`, `.count`, `.index`, and `len` (when the given iterable supports it).

If getting an item raises an error, getting that item (or any after it) again raises the same error again, so `xs = (| 1, 1 // 0, 3 |)` always raises a `ZeroDivisionError` when it's iterated over, rather than ever looking like it only has one item. (If it was a `KeyboardInterrupt`, `SystemExit`, or anything else that isn't an `Exception`, that is a `RuntimeError` that says what it was instead.) This goes for everything that is `reiterable`, including [lazy lists](#lazy-lists) and [`recursive_generator`](#recursive_generator) iterators, as well as [`process_map` and `thread_map`](#process_map-and-thread_map) over iterators.

`reiterable` objects are thread-safe: they can be iterated over and indexed into from multiple threads at once, and the underlying iterator is only ever advanced by one thread at a time. That makes `reiterable` the way to share an iterator between threads, and it's also why [lazy lists](#lazy-lists) and [`recursive_generator`](#recursive_generator) iterators, which are `reiterable`, are thread-safe. [`tee`](#tee) can be used in place of `reiterable` when the iterator is only used from one thread, though `reiterable` is generally recommended over `tee`.

##### Example

**Coconut:**
```coconut
def percentages(xs):
    xs = reiterable(xs)
    total = sum(xs)
    return (100 * x / total for x in xs)
```

**Python:**
```coconut_python
from itertools import tee

def percentages(xs):
    xs, xs_again = tee(xs)
    total = sum(xs_again)
    return (100 * x / total for x in xs)
```

#### `starmap`

**starmap**(_function_, _iterable_, \*, _map\_using_=`None`)

**starmap.using_processes**(_function_, _iterable_, \*, _chunksize_=`1`, _stream_=`False`, _ordered_=`True`)

**starmap.using_threads**(_function_, _iterable_, \*, _chunksize_=`1`, _stream_=`False`, _ordered_=`True`)

Coconut provides a modified version of `itertools.starmap` that supports `reversed`, `repr`, optimized normal (and iterator) slicing, `len`, and `func`/`iter` attributes.

If _map\_using_ is passed, `starmap` instead returns `map_using(args => function(*args), iterable)`, using a version of `args => function(*args)` that, unlike a lambda, can be pickled whenever _function_ can be. That makes it possible to use [`process_map`](#process_map-and-thread_map) or [`thread_map`](#process_map-and-thread_map) as _map\_using_ to compute a `starmap` in parallel.

`starmap.using_processes` and `starmap.using_threads` are shortcuts for doing so: `starmap.using_processes(function, iterable, **kwargs)` is equivalent to `starmap(function, iterable, map_using=process_map$(**kwargs))`, which returns a `process_map` object (and similarly for `starmap.using_threads` and `thread_map`). As a result, they take the same keyword arguments as, and work the same way as, [`process_map`/`thread_map`](#process_map-and-thread_map): to make multiple sequential calls share one pool (and to set its _max\_workers_), make them inside a `with process_map.multiple_sequential_calls():` (or `thread_map.multiple_sequential_calls()`) block, which is also required to use _stream_=`True`. Similarly, [`map.using_processes`](#process_map-and-thread_map) and `map.using_threads` are just `process_map` and `thread_map`.

Note that, as with `process_map`, `starmap.using_processes` requires _function_ to be pickleable, so it should be defined at the top level of a module rather than as a lambda.

##### Python Docs

**starmap**(_function, iterable_)

Make an iterator that computes the function using arguments obtained from the iterable. Used instead of `map()` when argument parameters are already grouped in tuples from a single iterable (the data has been "pre-zipped"). The difference between `map()` and `starmap()` parallels the distinction between `function(a,b)` and `function(*c)`. Roughly equivalent to:

```coconut_python
def starmap(function, iterable):
    # starmap(pow, [(2,5), (3,2), (10,3)]) --> 32 9 1000
    for args in iterable:
        yield function(*args)
```

##### Example

**Coconut:**
```coconut
range(1, 5) |> map$(range) |> starmap$(print) |> consume
```

**Python:**
```coconut_python
import itertools, collections
collections.deque(itertools.starmap(print, map(range, range(1, 5))), maxlen=0)
```

**Coconut:**
```coconut
def simulate(seed, steps) = ...  # some expensive computation

results = [(1, 1000), (2, 2000)] |> starmap.using_processes$(simulate) |> list
```

**Python:**
```coconut_python
from multiprocessing import Pool
def simulate(seed, steps): ...  # some expensive computation

with Pool() as pool:
    results = pool.starmap(simulate, [(1, 1000), (2, 2000)])
```

#### `zip_longest`

**zip\_longest**(*_iterables_, _fillvalue_=`None`)

Coconut provides an enhanced version of `itertools.zip_longest` as a built-in under the name `zip_longest`. `zip_longest` supports all the same features as Coconut's [enhanced zip](#enhanced-built-ins) as well as the additional attribute `fillvalue`.

##### Python Docs

**zip\_longest**(_\*iterables, fillvalue=None_)

Make an iterator that aggregates elements from each of the iterables. If the iterables are of uneven length, missing values are filled-in with _fillvalue_. Iteration continues until the longest iterable is exhausted. Roughly equivalent to:

```coconut_python
def zip_longest(*args, fillvalue=None):
    # zip_longest('ABCD', 'xy', fillvalue='-') --> Ax By C- D-
    iterators = [iter(it) for it in args]
    num_active = len(iterators)
    if not num_active:
        return
    while True:
        values = []
        for i, it in enumerate(iterators):
            try:
                value = next(it)
            except StopIteration:
                num_active -= 1
                if not num_active:
                    return
                iterators[i] = repeat(fillvalue)
                value = fillvalue
            values.append(value)
        yield tuple(values)
```

If one of the iterables is potentially infinite, then the `zip_longest()` function should be wrapped with something that limits the number of calls (for example iterator slicing or `takewhile`). If not specified, _fillvalue_ defaults to `None`.

##### Example

**Coconut:**
```coconut
result = zip_longest(range(5), range(10))
```

**Python:**
```coconut_python
import itertools
result = itertools.zip_longest(range(5), range(10))
```

#### `takewhile`

**takewhile**(_predicate_, _iterable_)

Coconut provides an enhanced version of `itertools.takewhile` as a built-in under the name `takewhile`. Unlike `itertools.takewhile`, Coconut's `takewhile` can be iterated over multiple times (when _iterable_ can be), always supports keyword arguments, and supports all the other [features of iterator built-ins](#features-of-iterator-built-ins), including `in`, `.count()`, `.index()`, `repr`, pickling, and the `func`/`iter` attributes. As with `itertools.takewhile`, `next` can be called on it directly, which, as with Coconut's [`map`](#enhanced-built-ins), takes items from a separate iterator, so it doesn't change what iterating over it gives.

##### Python Docs

**takewhile**(_predicate, iterable_)

Make an iterator that returns elements from the _iterable_ as long as the _predicate_ is true. Equivalent to:
```coconut_python
def takewhile(predicate, iterable):
    # takewhile(lambda x: x<5, [1,4,6,4,1]) --> 1 4
    for x in iterable:
        if predicate(x):
            yield x
        else:
            break
```

##### Example

**Coconut:**
```coconut
negatives = numiter |> takewhile$(x => x < 0)
```

**Python:**
```coconut_python
import itertools
negatives = itertools.takewhile(lambda x: x < 0, numiter)
```

#### `dropwhile`

**dropwhile**(_predicate_, _iterable_)

Coconut provides an enhanced version of `itertools.dropwhile` as a built-in under the name `dropwhile`. Unlike `itertools.dropwhile`, Coconut's `dropwhile` can be iterated over multiple times (when _iterable_ can be), always supports keyword arguments, and supports all the other [features of iterator built-ins](#features-of-iterator-built-ins), including `in`, `.count()`, `.index()`, `repr`, pickling, and the `func`/`iter` attributes. As with `itertools.dropwhile`, `next` can be called on it directly, which, as with Coconut's [`map`](#enhanced-built-ins), takes items from a separate iterator, so it doesn't change what iterating over it gives.

##### Python Docs

**dropwhile**(_predicate, iterable_)

Make an iterator that drops elements from the _iterable_ as long as the _predicate_ is true; afterwards, returns every element. Note: the iterator does not produce any output until the predicate first becomes false, so it may have a lengthy start-up time. Equivalent to:
```coconut_python
def dropwhile(predicate, iterable):
    # dropwhile(lambda x: x<5, [1,4,6,4,1]) --> 6 4 1
    iterable = iter(iterable)
    for x in iterable:
        if not predicate(x):
            yield x
            break
    for x in iterable:
        yield x
```

##### Example

**Coconut:**
```coconut
positives = numiter |> dropwhile$(x => x < 0)
```

**Python:**
```coconut_python
import itertools
positives = itertools.dropwhile(lambda x: x < 0, numiter)
```

#### `flatten`

**flatten**(_iterable_, _levels_=`1`, *, _flatten\_strings_=`False`)

Coconut provides an enhanced version of `itertools.chain.from_iterable` as a built-in under the name `flatten` with added support for `reversed`, `repr`, `in`, `.count()`, `.index()`, and `fmap`.

By default, `flatten` only flattens the top level of the given iterable/array. If _levels_ is passed, however, it can be used to control the number of levels flattened, with `0` meaning no flattening and `None` flattening as many iterables as are found (except that strings and bytes are treated as single items, unless _flatten\_strings_ is `True`, in which case strings are flattened into their characters and bytes into `int`s). Note that if _levels_ is set to any non-`None` value, the first _levels_ levels must be iterables, or else an error will be raised, and strings in them are always flattened, whatever _flatten\_strings_ is.

##### Python Docs

chain.**from_iterable**(_iterable_)

Alternate constructor for `chain()`. Gets chained inputs from a single iterable argument that is evaluated lazily. Roughly equivalent to:

```coconut_python
def flatten(iterables):
    # flatten(['ABC', 'DEF']) --> A B C D E F
    for it in iterables:
        for element in it:
            yield element
```

##### Example

**Coconut:**
```coconut
iter_of_iters = [[1, 2], [3, 4]]
flat_it = iter_of_iters |> flatten |> list
```

**Python:**
```coconut_python
from itertools import chain
iter_of_iters = [[1, 2], [3, 4]]
flat_it = list(chain.from_iterable(iter_of_iters))
```

#### `scan`

**scan**(_function_, _iterable_[, _initial_])

Coconut provides a modified version of `itertools.accumulate` with opposite argument order as `scan` that also supports `repr`, `len`, `in`, `.count()`, `.index()`, and `func`/`iter`/`initial` attributes (along with the other [features of iterator built-ins](#features-of-iterator-built-ins)). `scan` works exactly like [`reduce`](#reduce), except that instead of only returning the last accumulated value, it returns an iterator of all the intermediate values.

##### Python Docs

**scan**(_function, iterable_**[**_, initial_**]**)

Make an iterator that returns accumulated results of some function of two arguments. Elements of the input iterable may be any type that can be accepted as arguments to _function_. (For example, with the operation of addition, elements may be any addable type including Decimal or Fraction.) If the input iterable is empty, the output iterable will also be empty.

If no _initial_ is given, roughly equivalent to:
```coconut_python
def scan(function, iterable):
    'Return running totals'
    # scan(operator.add, [1,2,3,4,5]) --> 1 3 6 10 15
    # scan(operator.mul, [1,2,3,4,5]) --> 1 2 6 24 120
    it = iter(iterable)
    try:
        total = next(it)
    except StopIteration:
        return
    yield total
    for element in it:
        total = function(total, element)
        yield total
```

##### Example

**Coconut:**
```coconut
input_data = [3, 4, 6, 2, 1, 9, 0, 7, 5, 8]
running_max = input_data |> scan$(max) |> list
```

**Python:**
```coconut_python
input_data = [3, 4, 6, 2, 1, 9, 0, 7, 5, 8]
running_max = []
max_so_far = input_data[0]
for x in input_data:
    if x > max_so_far:
        max_so_far = x
    running_max.append(max_so_far)
```

#### `count`

**count**(_start_=`0`, _step_=`1`)

Coconut provides a modified version of `itertools.count` that supports `in`, normal slicing, optimized iterator slicing, the standard `count` and `index` sequence methods, `repr`, and `start`/`step` attributes as a built-in under the name `count`. If the _step_ parameter is set to `None`, `count` will behave like `itertools.repeat` instead.

Unlike an `itertools.count` iterator, a `count` object is never changed by iterating over it, so every iteration over the same `count` object starts over from _start_ (like a `range`). Use `iter(count(...))` to get a one-shot iterator that remembers where it stopped.

Since `count` supports slicing, `count()[...]` can be used as a version of `range` that can in some cases be more readable. In particular, it is easy to accidentally write `range(10, 2)` when you meant `range(0, 10, 2)`, but it is hard to accidentally write `count()[10:2]` when you mean `count()[:10:2]`.

##### Python Docs

**count**(_start=0, step=1_)

Make an iterator that returns evenly spaced values starting with number _start_. Often used as an argument to `map()` to generate consecutive data points. Also, used with `zip()` to add sequence numbers. Roughly equivalent to:
```coconut_python
def count(start=0, step=1):
    # count(10) --> 10 11 12 13 14 ...
    # count(2.5, 0.5) -> 2.5 3.0 3.5 ...
    n = start
    while True:
        yield n
        if step:
          n += step
```

##### Example

**Coconut:**
```coconut
count()$[10**100] |> print
```

**Python:**
_Can't be done quickly without Coconut's iterator slicing, which requires many complicated pieces. The necessary definitions in Python can be found in the Coconut header._

#### `cycle`

**cycle**(_iterable_, _times_=`None`)

Coconut's `cycle` is a modified version of `itertools.cycle` with a `times` parameter that controls the number of times to cycle through _iterable_ before stopping. `cycle` also supports `in`, slicing, `len`, `reversed`, `.count()`, `.index()`, and `repr`.

##### Python Docs

**cycle**(_iterable_)

Make an iterator returning elements from the iterable and saving a copy of each. When the iterable is exhausted, return elements from the saved copy. Repeats indefinitely. Roughly equivalent to:

```coconut_python
def cycle(iterable):
    # cycle('ABCD') --> A B C D A B C D A B C D ...
    saved = []
    for element in iterable:
        yield element
        saved.append(element)
    while saved:
        for element in saved:
              yield element
```

Note, this member of the toolkit may require significant auxiliary storage (depending on the length of the iterable).

##### Example

**Coconut:**
```coconut
cycle(range(2), 2) |> list |> print
```

**Python:**
```coconut_python
from itertools import cycle, islice
print(list(islice(cycle(range(2)), 4)))
```

#### `iterate`

**iterate**(_func_, _seed_=`None`, _times_=`None`)

Coconut's `iterate` built-in (like Haskell's `iterate`) produces the infinite iterator `seed, func(seed), func(func(seed)), ...`, starting from `None` if no _seed_ is passed. If _times_ is passed, `iterate` instead stops after its first _times_ elements, such that `func` is called `times - 1` times.

`iterate` is the idiomatic way to write a loop that repeatedly updates some state without reassigning any variables: write the update as a function from one state to the next, then take what you need from `iterate` with [iterator slicing](#iterator-slicing), [`takewhile`](#takewhile)/[`dropwhile`](#dropwhile), or Coconut's other iterator built-ins (see the examples below). Since `iterate` is infinite unless _times_ is passed, make sure to only consume as much of it as you need (e.g. `iterate(func, seed)$[:n] |> list`, not `iterate(func, seed) |> list`).

`iterate` objects are lazy, computing each element only once it's needed, and support:
- iterating over them multiple times, with each iteration starting over from _seed_ (so _func_ should be pure, since it will be called again each time),
- efficient indexing and slicing, including [iterator slicing](#iterator-slicing): `iterate(func, seed)$[n]` just applies `func` to `seed` `n` times without storing anything, and slices are lazy and can be iterated over multiple times,
- [`fmap`](#fmap), `repr`, pickling, `copy`, `in`, `.index()`, and `func`/`seed`/`times` attributes,
- if _times_ is passed, `len`, `.count()`, `reversed` (which, like slicing with a negative step, has to store the elements it reverses), and negative indices.

Additionally, since they can be iterated over multiple times, [`reiterable`](#reiterable) and [`tee`](#tee) return `iterate` objects unchanged.

Iterating over `iterate(func, seed)` takes time proportional to the number of elements produced. Note that this is not true of the naive recursive definition `def iterate(func, seed) = (seed,) :: iterate(func, func(seed))`, which builds up a chain of nested iterators that makes reaching the _n_th element take time proportional to _n_², such that, for example, it takes seconds just to get to the 20,000th element.

##### Example

**Coconut:**
```coconut
# the first power of 2 above 1000, with no loop variables
assert iterate((.*2), 1) |> dropwhile$(.<=1000) |> .$[0] == 1024

# Newton's method for the square root of 2
def newton_step(x) = (x + 2/x) / 2
assert abs(iterate(newton_step, 1.0)$[5] - 2**0.5) < 1e-12

assert iterate((.+3), 0, times=4) |> reversed |> list == [9, 6, 3, 0]
```

**Python:**
```coconut_python
x = 1
while x <= 1000:
    x *= 2
assert x == 1024

def newton_step(x):
    return (x + 2/x) / 2
x = 1.0
for _ in range(5):
    x = newton_step(x)
assert abs(x - 2**0.5) < 1e-12

assert list(reversed([3*i for i in range(4)])) == [9, 6, 3, 0]
```

#### `unfold`

**unfold**(_func_, _seed_=`None`)

Coconut's `unfold` built-in (like Haskell's `unfoldr`) builds up an iterator from a state, starting from _seed_. At each step, `func(state)` should return either a `(value, next_state)` tuple, in which case `unfold` yields `value` and continues from `next_state`, or `None`, in which case `unfold` stops. If no _seed_ is passed, the first call is `func(None)`, letting _func_ produce the initial state itself.

Where [`iterate`](#iterate) always continues forever (or for a fixed number of steps), `unfold` lets the state decide when to stop, and lets the values produced be different from the state that produces them. Like `iterate`, `unfold` is a way to write loops without reassigning variables.

`unfold` objects are lazy, calling _func_ only when the next element is needed, and support:
- iterating over them multiple times, with each iteration starting over from _seed_ (so _func_ should be pure, since it will be called again each time),
- [iterator slicing](#iterator-slicing), with slices that are lazy and can be iterated over multiple times (though, since the length of an `unfold` isn't known in advance, negative indices and steps work as they do for any other iterator, by going through the whole thing),
- [`fmap`](#fmap), `repr`, pickling, `copy`, `in`, `.count()`, `.index()`, and `func`/`seed` attributes (though, if the `unfold` never stops, `.count()` never returns, and nor do `in` and `.index()` for elements it never produces).

Since an `unfold` object's length isn't known until it has been iterated over, `unfold` doesn't support `len`, `reversed`, or normal indexing; use iterator slicing instead (e.g. `$[::-1]` to reverse). Additionally, since they can be iterated over multiple times, [`reiterable`](#reiterable) and [`tee`](#tee) return `unfold` objects unchanged.

##### Example

**Coconut:**
```coconut
# the digits of a number, from the right
digits = unfold$(n => None if n == 0 else (n % 10, n // 10))
assert digits(1234) |> list == [4, 3, 2, 1]

# the Fibonacci numbers
fibs = unfold((def ((a, b)) => (a, (b, a + b))), (0, 1))
assert fibs$[:8] |> list == [0, 1, 1, 2, 3, 5, 8, 13]
```

**Python:**
```coconut_python
def digits(n):
    while n != 0:
        yield n % 10
        n //= 10
assert list(digits(1234)) == [4, 3, 2, 1]

import itertools
def fib_gen():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b
assert list(itertools.islice(fib_gen(), 8)) == [0, 1, 1, 2, 3, 5, 8, 13]
```

#### `cartesian_product`

**cartesian\_product**(*_iterables_, _repeat_=`1`)

Coconut provides an enhanced version of `itertools.product` as a built-in under the name `cartesian_product` with added support for `len`, indexing, slicing, `reversed`, `repr`, `in`, `.count()`, `.index()`, and `fmap` (`len`, efficient indexing and slicing, and `reversed` require the given iterables to support `len`).

Additionally, `cartesian_product` includes special support for [`numpy`](#numpy-integration) objects, in which case a multidimensional array is returned instead of an iterator.

##### Python Docs

**cartesian\_product**(_\*iterables, repeat=1_)

Cartesian product of input iterables.

Roughly equivalent to nested for-loops in a generator expression. For example, `cartesian_product(A, B)` returns the same as `((x,y) for x in A for y in B)`.

The nested loops cycle like an odometer with the rightmost element advancing on every iteration. This pattern creates a lexicographic ordering so that if the input’s iterables are sorted, the product tuples are emitted in sorted order.

To compute the product of an iterable with itself, specify the number of repetitions with the optional repeat keyword argument. For example, `cartesian_product(A, repeat=4)` means the same as `cartesian_product(A, A, A, A)`.

This function is roughly equivalent to the following code, except that the actual implementation does not build up intermediate results in memory:

```coconut_python
def cartesian_product(*args, repeat=1):
    # cartesian_product('ABCD', 'xy') --> Ax Ay Bx By Cx Cy Dx Dy
    # cartesian_product(range(2), repeat=3) --> 000 001 010 011 100 101 110 111
    if repeat < 0:
        raise ValueError("repeat cannot be negative")
    pools = [tuple(pool) for pool in args] * repeat
    result = [[]]
    for pool in pools:
        result = [x+[y] for x in result for y in pool]
    for prod in result:
        yield tuple(prod)
```

Before `cartesian_product()` runs, it completely consumes the input iterables, keeping pools of values in memory to generate the products. Accordingly, it is only useful with finite inputs.

##### Example

**Coconut:**
```coconut
v = [1, 2]
assert cartesian_product(v, v) |> list == [(1, 1), (1, 2), (2, 1), (2, 2)]
```

**Python:**
```coconut_python
from itertools import product
v = [1, 2]
assert list(product(v, v)) == [(1, 1), (1, 2), (2, 1), (2, 2)]
```

#### `multi_enumerate`

**multi\_enumerate**(_iterable_)

Coconut's `multi_enumerate` enumerates through an iterable of iterables. `multi_enumerate` works like enumerate, but indexes through inner iterables and produces a tuple index representing the index in each inner iterable. Strings and bytes are treated as single items rather than iterated through. Supports indexing, `in`, `.count()`, `.index()`, and the other [features of iterator built-ins](#features-of-iterator-built-ins).

For [`numpy`](#numpy-integration) objects, uses [`np.nditer`](https://numpy.org/doc/stable/reference/generated/numpy.nditer.html) under the hood. Also supports `len` for [`numpy`](#numpy-integration) arrays.

##### Example

**Coconut:**
```coconut_pycon
>>> [1, 2;; 3, 4] |> multi_enumerate |> list
[((0, 0), 1), ((0, 1), 2), ((1, 0), 3), ((1, 1), 4)]
```

**Python:**
```coconut_python
array = [[1, 2], [3, 4]]
enumerated_array = []
for i in range(len(array)):
    for j in range(len(array[i])):
        enumerated_array.append(((i, j), array[i][j]))
```

#### `groupsof`

**groupsof**(_size_, _iterable_, _fillvalue_=`...`)

Coconut provides the `groupsof` built-in to split an iterable into groups of a specific length. Specifically, `groupsof(size, iterable)` will split _iterable_ into tuples of length _size_, with only the last tuple potentially shorter than _size_ if the length of _iterable_ is not divisible by _size_. If that is not the desired behavior, _fillvalue_ can be passed and will be used to pad the end of the last tuple to length _size_.

Additionally, `groupsof` supports `len`, indexing, slicing, and `reversed` when `iterable` supports `len`, and `in`, `.count()`, `.index()`, and the other [features of iterator built-ins](#features-of-iterator-built-ins) always.

##### Example

**Coconut:**
```coconut
pairs = range(1, 11) |> groupsof$(2)
```

**Python:**
```coconut_python
pairs = []
group = []
for item in range(1, 11):
    group.append(item)
    if len(group) == 2:
        pairs.append(tuple(group))
        group = []
if group:
    pairs.append(tuple(group))
```

#### `windowsof`

**windowsof**(_size_, _iterable_, _fillvalue_=`...`, _step_=`1`)

`windowsof` produces an iterable that effectively mimics a sliding window over _iterable_ of size _size_. _step_ determines the spacing between windows.

If _size_ is larger than _iterable_, `windowsof` will produce an empty iterable. If that is not the desired behavior, _fillvalue_ can be passed and will be used in place of missing values. Also, if _fillvalue_ is passed and the length of the _iterable_ is not divisible by _step_, _fillvalue_ will be used in that case to pad the last window as well. Note that _fillvalue_ will only ever appear in the last window.

If _step_ is larger than _size_, the items between windows are skipped.

Additionally, `windowsof` supports `len`, indexing, slicing, and `reversed` when `iterable` supports `len`, and `in`, `.count()`, `.index()`, and the other [features of iterator built-ins](#features-of-iterator-built-ins) always.

##### Example

**Coconut:**
```coconut
assert "12345" |> windowsof$(3) |> list == [("1", "2", "3"), ("2", "3", "4"), ("3", "4", "5")]
```

**Python:**
_Can't be done without the definition of `windowsof`; see the compiled header for the full definition._

#### `all_equal`

**all\_equal**(_iterable_, _to_=`...`)

Coconut's `all_equal` built-in takes in an iterable and determines whether all of its elements are equal to each other.

If _to_ is passed, `all_equal` will check that all the elements are specifically equal to that value, rather than just equal to each other.

Note that `all_equal` assumes transitivity of equality, that `!=` is the negation of `==`, and that empty arrays always have all their elements equal.

Special support is provided for [`numpy`](#numpy-integration) objects.

##### Example

**Coconut:**
```coconut
all_equal([1, 1, 1])
all_equal([1, 1, 2])
```

**Python:**
```coconut_python
sentinel = object()
def all_equal(iterable):
    first_item = sentinel
    for item in iterable:
        if first_item is sentinel:
            first_item = item
        elif first_item != item:
            return False
    return True
all_equal([1, 1, 1])
all_equal([1, 1, 2])
```

#### `tee`

**tee**(_iterable_, _n_=`2`)

Coconut provides an optimized version of `itertools.tee` as a built-in under the name `tee`.

Though `tee` is not deprecated, [`reiterable`](#reiterable) is generally recommended over `tee`. In particular, just like those of `itertools.tee`, the iterators that `tee` returns can't be used from multiple threads at once, whereas `reiterable` objects can, and if the given iterator raises an error, only the first of them to get there raises it, whereas `reiterable` objects raise it every time.

Custom `tee`/`reiterable` implementations for custom [Containers/Collections](https://docs.python.org/3/library/collections.abc.html) should be put in the `__copy__` method. Note that all [Sequences/Mappings/Sets](https://docs.python.org/3/library/collections.abc.html), as well as [`iterate`](#iterate) and [`unfold`](#unfold) objects, are always assumed to be reiterable even without calling `__copy__`.

##### Python Docs

**tee**(_iterable, n=2_)

Return _n_ independent iterators from a single iterable. Equivalent to:
```coconut_python
def tee(iterable, n=2):
    it = iter(iterable)
    deques = [collections.deque() for i in range(n)]
    def gen(mydeque):
        while True:
            if not mydeque:             # when the local deque is empty
                try:
                    newval = next(it)   # fetch a new value and
                except StopIteration:
                    return
                for d in deques:        # load it to all the deques
                    d.append(newval)
            yield mydeque.popleft()
    return tuple(gen(d) for d in deques)
```
Once `tee()` has made a split, the original _iterable_ should not be used anywhere else; otherwise, the _iterable_ could get advanced without the tee objects being informed.

This itertool may require significant auxiliary storage (depending on how much temporary data needs to be stored). In general, if one iterator uses most or all of the data before another iterator starts, it is faster to use `list()` instead of `tee()`.

##### Example

**Coconut:**
```coconut
original, temp = tee(original)
sliced = temp$[5:]
```

**Python:**
```coconut_python
import itertools
original, temp = itertools.tee(original)
sliced = itertools.islice(temp, 5, None)
```

#### `consume`

**consume**(_iterable_, _keep\_last_=`0`)

Coconut provides the `consume` function to efficiently exhaust an iterator and thus perform any lazy evaluation contained within it. `consume` takes one optional argument, `keep_last`, that defaults to 0 and specifies how many, if any, items from the end to return as a sequence (`None` will keep all elements).

Equivalent to:
```coconut
def consume(iterable, keep_last=0):
    """Fully exhaust iterable and return the last keep_last elements."""
    return collections.deque(iterable, maxlen=keep_last)  # fastest way to exhaust an iterator
```

##### Rationale

In the process of lazily applying operations to iterators, eventually a point is reached where evaluation of the iterator is necessary. To do this efficiently, Coconut provides the `consume` function, which will fully exhaust the iterator given to it.

##### Example

**Coconut:**
```coconut
range(10) |> map$(. ** 2) |> map$(print) |> consume
```

**Python:**
```coconut_python
import collections
collections.deque(map(print, map(lambda x: x**2, range(10))), maxlen=0)
```

### Built-Ins for Parallelization

#### Thread Safety and Free-Threaded Python

Coconut supports [free-threaded Python](https://docs.python.org/3/howto/free-threading-python.html) (e.g. `python3.14t`), on which multiple threads can run Python code at the same time. Compiled Coconut code doesn't need the Global Interpreter Lock (GIL), and Coconut's built-ins are thread-safe, such that:
- [`reiterable`](#reiterable) objects, [lazy lists](#lazy-lists), and [`recursive_generator`](#recursive_generator) iterators can be iterated over and indexed into from multiple threads at once, and each of their items is still only computed once,
- copying Coconut's lazy built-ins (e.g. `copy(map(f, it))`, which makes `it` reiterable) is safe to do from multiple threads at once,
- [`memoize.RECURSIVE`](#memoize) caches are per-thread, while normal [`memoize`](#memoize) caches are shared between threads,
- [`process_map` and `thread_map`](#process_map-and-thread_map) objects are only ever computed once, even if multiple threads iterate over them at once, and
- [lazily-evaluated annotations](#enhanced-type-annotation) are only ever evaluated by one thread.

As in Python, though, a plain iterator (e.g. a generator, or a [`map`](#enhanced-built-ins) object over a generator) can't be iterated over from multiple threads at once, nor can the iterators that [`tee`](#tee) returns. To share an iterator between threads, wrap it in [`reiterable`](#reiterable) first.

Code that doesn't mutate shared state is the easiest to make thread-safe. [`data` types](#data) and [`frozendict`s](#frozendict) (as well as tuples and `frozenset`s) are immutable, and [`--pure`](#pure-mode) disallows variable reassignments, so both help with that. Then, to run such code in parallel, use [`thread_map`](#process_map-and-thread_map), which, on free-threaded Python, runs CPU-bound code in parallel without needing to pickle anything.

On free-threaded Python, Python re-enables the GIL when it imports a C extension that doesn't declare that it can run without the GIL. The Coconut compiler uses [cPyparsing](https://github.com/evhub/cpyparsing), which declares that it can (in every version Coconut supports, i.e. 2.4.7.2.6.0 and later), so importing the compiler (e.g. by `coconut-run`, `coconut.api`, or `coconut.__coconut__`) keeps the GIL disabled.

#### `process_map` and `thread_map`

##### **process\_map**(_function_, *_iterables_, *, _chunksize_=`1`, _strict_=`False`, _stream_=`False`, _ordered_=`True`, _timeout_=`None`)

Coconut provides a `multiprocessing`-based version of `map` under the name `process_map`. `process_map` makes use of multiple processes, and is therefore much faster than `map` for CPU-bound tasks. If any exceptions are raised inside of `process_map`, a traceback will be printed as soon as they are encountered. Results will be in the same order as the input unless _ordered_=`False`.

`process_map` never loads the entire input iterator into memory, though by default it does consume the entire input iterator as soon as a single output is requested. Results can be streamed one at a time when iterating by passing _stream_=`True`, however note that _stream_=`True` requires that the resulting iterator only be iterated over inside of a `process_map.multiple_sequential_calls` block (see below).

As with Coconut's [`map`](#enhanced-built-ins), `next` can be called directly on a `process_map` object, which takes results one at a time from a separate iteration over it, with the same order and options as any other iteration. Without _stream_=`True`, the first `next` call runs the whole map (which is still only ever run once, no matter how the results are then accessed). With _stream_=`True`, the first `next` call inside of a `process_map.multiple_sequential_calls` block starts a stream, and each `next` call gives that stream's next result as soon as it is available (so with _ordered_=`False`, `next` gives whichever result finishes first). Such a stream ends with its block: after that, `next` starts a new stream if called inside of another `process_map.multiple_sequential_calls` block, and raises a `RuntimeError` otherwise.

Because `process_map` uses multiple processes for its execution, it is necessary that all of its arguments be pickleable. Only objects defined at the module level, and not lambdas, objects defined inside of a function, or objects defined inside of the interpreter, are pickleable. Furthermore, except on Linux before Python 3.14, each process first runs the file that you're running again (with a `__name__` other than `"__main__"`), so anything that should only happen once, such as printing or calling `process_map` itself, should be inside of an `if __name__ == "__main__"` guard. On Windows, `process_map` can't use functions that are defined in the interpreter, in a notebook, or in code passed to `coconut -c`.

`process_map` supports a `chunksize` argument, which determines how many items are passed to each process at a time. Larger values of _chunksize_ are recommended when dealing with very long iterables. Additionally, in the multi-iterable case, _strict_ can be set to `True` to ensure that all iterables are the same length.

So that a call that never returns can't make a program wait forever, `process_map` also supports a _timeout_ argument: a number of seconds within which every result has to be available, as with the _timeout_ of [`concurrent.futures.Executor.map`](https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.Executor.map). Since a `process_map` doesn't do anything until it's used, those seconds count from when it starts running (that is, from when iterating over it starts, or, inside of a `process_map.multiple_sequential_calls` block and without _stream_=`True`, from when it's called), and they're for all of its results together, not each one. If a result isn't available by then, asking for it (by iterating over the `process_map`, calling `next` on it, or anything else that needs its results) raises a `TimeoutError`. That works the same with _ordered_=`False` and with _stream_=`True`, where the time it takes to use each streamed result counts too. A call that's taking too long isn't stopped right away, but once its `process_map.multiple_sequential_calls` block ends (which, outside of such a block, is as soon as the `TimeoutError` is raised), its pool is terminated rather than waited for, which stops `process_map`'s worker processes. (`thread_map` can't stop its threads, so a call stuck in one keeps running in the background, though it doesn't keep the program from exiting.)

Copying, slicing, reversing, or [`fmap`](#fmap)ping a `process_map` object gives another `process_map` object with the same _chunksize_, _strict_, _stream_, _ordered_, and _timeout_ (or, inside of a `process_map.multiple_sequential_calls` block and without _stream_=`True`, a tuple, just as calling `process_map` there does).

`process_map` is also available as `map.using_processes` (and `thread_map` as `map.using_threads`). For a parallel version of [`starmap`](#starmap), which is useful when the arguments are already grouped into tuples (since `process_map(t => f(*t), pairs)` doesn't work, as lambdas can't be pickled), use `starmap.using_processes` (or `starmap.using_threads`).

_Deprecated: `parallel_map` is available as a deprecated alias for `process_map`. Note that deprecated features are disabled in `--strict` mode._

##### **process\_map\.multiple\_sequential\_calls**(_max\_workers_=`None`)

If multiple sequential calls to `process_map` need to be made, it is highly recommended that they be done inside of a `with process_map.multiple_sequential_calls():` block, which will cause the different calls to use the same process pool and result in `process_map` immediately returning a tuple rather than a `process_map` object (unless `stream=True` is passed). If multiple sequential calls are necessary and the laziness of process_map is required, then the `process_map` objects should be constructed before the `multiple_sequential_calls` block and then only iterated over once inside the block.

`process_map.multiple_sequential_calls` also supports a  _max\_workers_ argument to set the number of processes. If `max_workers=None`, Coconut will pick a suitable _max\_workers_, including reusing worker pools from higher up in the call stack.

Once all of a process pool's work is done, its worker processes are left to exit on their own, so that they can clean up first (e.g. so that [`coverage.py`](#coverage-support) can save which lines they ran), but if a `multiple_sequential_calls` block raises an exception, streamed results that might not all have been used, or had a map [time out](#process_map-and-thread_map), its pool's workers are terminated instead.

##### **thread\_map**(_function_, *_iterables_, *, _chunksize_=`1`, _strict_=`False`, _stream_=`False`, _ordered_=`True`, _timeout_=`None`)

##### **thread\_map\.multiple\_sequential\_calls**(_max\_workers_=`None`)

Coconut provides a version of [`process_map`](#process_map-and-thread_map) that uses threads instead of processes, under the name `thread_map`. `thread_map` and `thread_map.multiple_sequential_calls` otherwise behave identically to `process_map`. As a result, on [free-threaded Python](#thread-safety-and-free-threaded-python), `thread_map` is the best way to parallelize CPU-bound tasks, since, unlike `process_map`, it doesn't need to pickle its arguments or start new processes. With the Global Interpreter Lock, however, only one thread can run Python code at a time, so there `thread_map` is primarily useful only for IO-bound tasks.

`process_map` and `thread_map` objects are thread-safe: if multiple threads iterate over the same one at once, the map is still only computed once.

On platforms that have no processes or threads, namely WebAssembly builds of Python such as [Pyodide](#in-the-browser), `process_map` and `thread_map` call the function in the calling thread instead, one item at a time, so that code that uses them still works there (in which case `process_map`'s arguments don't have to be pickleable). A call there can't be interrupted, so with a _timeout_, a call that never returns still never returns: the `TimeoutError` is raised only once a call finishes after the time is up, or when a result is asked for after it, in which case the function isn't called again.

_Deprecated: `concurrent_map` is available as a deprecated alias for `thread_map`. Note that deprecated features are disabled in `--strict` mode._

##### Python Docs

**process_map**(_func, \*iterables_, _chunksize_=`1`)

Equivalent to `map(func, *iterables)` except _func_ is executed asynchronously and several calls to _func_ may be made concurrently. If a call raises an exception, then that exception will be raised when its value is retrieved from the iterator.

`process_map` chops the iterable into a number of chunks which it submits to the process pool as separate tasks. The (approximate) size of these chunks can be specified by setting _chunksize_ to a positive integer. For very long iterables using a large value for _chunksize_ can make the job complete **much** faster than using the default value of `1`.

**thread_map**(_func, \*iterables_, _chunksize_=`1`)

Equivalent to `map(func, *iterables)` except _func_ is executed asynchronously and several calls to _func_ may be made concurrently. If a call raises an exception, then that exception will be raised when its value is retrieved from the iterator.

`thread_map` chops the iterable into a number of chunks which it submits to the thread pool as separate tasks. The (approximate) size of these chunks can be specified by setting _chunksize_ to a positive integer. For very long iterables using a large value for _chunksize_ can make the job complete **much** faster than using the default value of `1`.

##### Examples

**Coconut:**
```coconut
process_map(pow$(2), range(100)) |> list |> print
```

**Python:**
```coconut_python
import functools
from multiprocessing import Pool
with Pool() as pool:
    print(list(pool.imap(functools.partial(pow, 2), range(100))))
```

**Coconut:**
```coconut
thread_map(get_data_for_user, get_all_users()) |> list |> print
```

**Python:**
```coconut_python
import functools
import concurrent.futures
with concurrent.futures.ThreadPoolExecutor() as executor:
    print(list(executor.map(get_data_for_user, get_all_users())))
```

#### `collectby` and `mapreduce`

##### **collectby**(_key\_func_, _iterable_, _value\_func_=`None`, \*, _reduce\_func_=`None`, _collect\_in_=`None`, _reduce\_func\_init_=`...`, _map\_using_=`None`)

`collectby(key_func, iterable)` collects the items in `iterable` into a dictionary of lists keyed by `key_func(item)`.

If _value\_func_ is passed, instead collects `value_func(item)` into each list instead of `item`.

If _reduce\_func_ is passed, instead of collecting the items into lists, [`reduce`](#reduce) over the items of each key with _reduce\_func_, effectively implementing a MapReduce operation. If keys are intended to be unique, set `reduce_func=False` (`reduce_func=False` is also the default if _collect\_in_ is passed). If _reduce\_func_ is passed, then _reduce\_func\_init_ may also be passed, and will determine the initial value when reducing with _reduce\_func_.

If _collect\_in_ is passed, initializes the collection from _collect\_in_ rather than as a `collections.defaultdict` (if `reduce_func=None`) or an empty `dict` (otherwise). Additionally, _reduce\_func_ defaults to `False` rather than `None` when _collect\_in_ is passed. Useful when you want to collect the results into a `pandas.DataFrame`.

If _map_using_ is passed, calculates `key_func` and `value_func` by mapping them over the iterable using `map_using` as `map`. Useful with [`process_map`/`thread_map`](#process_map-and-thread_map). See `.using_threads` and `.using_processes` methods below for simple shortcut methods that make use of `map_using` internally.

`collectby` is similar to [`itertools.groupby`](https://docs.python.org/3/library/itertools.html#itertools.groupby) except that `collectby` aggregates common elements regardless of their order in the input iterable, whereas `groupby` only aggregates common elements that are adjacent in the input iterable.

##### **mapreduce**(_key\_value\_func_, _iterable_, \*, _reduce\_func_=`None`, _collect\_in_=`None`, _reduce\_func\_init_=`...`, _map\_using_=`None`)

`mapreduce(key_value_func, iterable)` functions the same as `collectby`, but allows calculating the keys and values together in one function. _key\_value\_func_ must return a 2-tuple of `(key, value)`.

##### **collectby.using_threads**(_key\_func_, _iterable_, _value\_func_=`None`, \*, _reduce\_func_=`None`, _collect\_in_=`None`, _reduce\_func\_init_=`...`, _ordered_=`False`, _chunksize_=`1`, _max\_workers_=`None`, _timeout_=`None`)

##### **collectby.using_processes**(_key\_func_, _iterable_, _value\_func_=`None`, \*, _reduce\_func_=`None`, _collect\_in_=`None`, _reduce\_func\_init_=`...`, _ordered_=`False`, _chunksize_=`1`, _max\_workers_=`None`, _timeout_=`None`)

##### **mapreduce.using_threads**(_key\_value\_func_, _iterable_, \*, _reduce\_func_=`None`, _collect\_in_=`None`, _reduce\_func\_init_=`...`, _ordered_=`False`, _chunksize_=`1`, _max\_workers_=`None`, _timeout_=`None`)

##### **mapreduce.using_processes**(_key\_value\_func_, _iterable_, \*, _reduce\_func_=`None`, _collect\_in_=`None`, _reduce\_func\_init_=`...`, _ordered_=`False`, _chunksize_=`1`, _max\_workers_=`None`, _timeout_=`None`)

These shortcut methods call `collectby`/`mapreduce` with `map_using` set to [`process_map`/`thread_map`](#process_map-and-thread_map), properly managed using the `.multiple_sequential_calls` method and the `stream=True` argument of [`process_map`/`thread_map`](#process_map-and-thread_map). `reduce_func` will be called as soon as results arrive, and by default in whatever order they arrive in (to enforce the original order, pass _ordered_=`True`).

To make multiple sequential calls to `collectby.using_threads()`/`mapreduce.using_threads()`, manage them using `thread_map.multiple_sequential_calls()`. Similarly, use `process_map.multiple_sequential_calls()` to manage `.using_processes()`.

Note that, for very long iterables, it is highly recommended to pass a value other than the default `1` for _chunksize_.

As an example, `mapreduce.using_processes` is effectively equivalent to:
```coconut
def mapreduce.using_processes(key_value_func, iterable, *, reduce_func=None, ordered=False, chunksize=1, max_workers=None, timeout=None):
    with process_map.multiple_sequential_calls(max_workers=max_workers):
        return mapreduce(
            key_value_func,
            iterable,
            reduce_func=reduce_func,
            map_using=process_map$(
                stream=True,
                ordered=ordered,
                chunksize=chunksize,
                timeout=timeout,
            ),
        )
```

##### Example

**Coconut:**
```coconut
user_balances = (
    balance_data
    |> collectby$(.user, value_func=.balance, reduce_func=(+))
)
```

**Python:**
```coconut_python
from collections import defaultdict

user_balances = defaultdict(int)
for item in balance_data:
    user_balances[item.user] += item.balance
```

#### `async_map`

**async\_map**(_async\_func_, *_iters_, _strict_=`False`)

`async_map` maps _async\_func_ over _iters_ asynchronously using [`anyio`](https://anyio.readthedocs.io/en/stable/), which must be installed for `async_map` to work. _strict_ functions as in [`map`/`zip`](#enhanced-built-ins), enforcing that all the _iters_ must have the same length.

The _iters_ are gone through before any calls to _async\_func_ are made. The calls then all run at the same time, so to limit how many do, have _async\_func_ wait for a semaphore that all of the calls share. If a call raises an exception, the others are cancelled, and `async_map` raises an [`ExceptionGroup`](https://docs.python.org/3/library/exceptions.html#ExceptionGroup) with the exceptions of all of the calls that raised one, as `asyncio.TaskGroup` does, so use `except*` to handle them (or have _async\_func_ return an [`Expected`](#expected), to get every call's result or error).

Equivalent to:
```coconut
async def async_map[T, U](
    async_func: async T -> U,
    *iters: T$[],
    strict: bool = False
) -> U[]:
    """Map async_func over iters asynchronously using anyio."""
    import anyio
    all_args = list(zip(*iters, strict=strict))
    results = [None] * len(all_args)
    async def store_func_in_of(i, args):
        results[i] = await async_func(*args)
    async with anyio.create_task_group() as nursery:
        for i, args in enumerate(all_args):
            nursery.start_soon(store_func_in_of, i, args)
    return results
```

##### Example

**Coconut:**
```coconut
async def load_pages(urls) = (
    urls
    |> async_map$(load_page)
    |> await
)
```

**Python:**
```coconut_python
import anyio

async def load_pages(urls):
    results = [None] * len(urls)
    async def proc_url(i, url):
        results[i] = await load_page(url)
    async with anyio.create_task_group() as nursery:
        for i, url in enumerate(urls):
          nursery.start_soon(proc_url, i, url)
    return results
```

### Typing-Specific Built-Ins

```{contents}
---
local:
depth: 1
---
```

#### `TYPE_CHECKING`

The `TYPE_CHECKING` variable is set to `False` at runtime and `True` during type checking, allowing you to prevent your `typing` imports and `TypeVar` definitions from being executed at runtime. By wrapping your `typing` imports in an `if TYPE_CHECKING:` block, you can even use the [`typing`](https://docs.python.org/3/library/typing.html) module on Python versions that don't natively support it. Furthermore, `TYPE_CHECKING` can also be used to hide code that is mistyped by default. Since Coconut's compiled code also relies on `TYPE_CHECKING` being `False` at runtime, it can't be redefined, other than by importing it, setting it to `typing.TYPE_CHECKING`, or setting it to `False`, which aren't necessary, but are allowed since they're common in Python code (unless you use explicit `\TYPE_CHECKING` syntax). Importing it from a module other than `typing` raises an `ImportError` if it's true there at runtime (and isn't allowed directly in the body of a class), and `del TYPE_CHECKING` does nothing.

##### Python Docs

A special constant that is assumed to be `True` by 3rd party static type checkers. It is `False` at runtime. Usage:
```coconut_python
if TYPE_CHECKING:
    import expensive_mod

def fun(arg: expensive_mod.SomeType) -> None:
    local_var: expensive_mod.AnotherType = other_fun()
```

##### Examples

**Coconut:**
```coconut
if TYPE_CHECKING:
    from typing import List
x: List[str] = ["a", "b"]
```

```coconut
if TYPE_CHECKING:
    def factorial(n: int) -> int: ...
else:
    case def factorial:
        case(0) = 1
        case(n) = n * factorial(n-1)
```

**Python:**
```coconut_python
try:
    from typing import TYPE_CHECKING
except ImportError:
    TYPE_CHECKING = False

if TYPE_CHECKING:
    from typing import List
x: List[str] = ["a", "b"]
```

```coconut_python
try:
    from typing import TYPE_CHECKING
except ImportError:
    TYPE_CHECKING = False

if TYPE_CHECKING:
    def factorial(n: int) -> int: ...
else:
    def factorial(n):
        if n == 0:
            return 1
        else:
            return n * factorial(n-1)
```

#### `isinstance` and `issubclass`

**isinstance**(_obj_, _class\_or\_tuple_)

**issubclass**(_cls_, _class\_or\_tuple_)

Coconut's `isinstance` and `issubclass` do the same thing as Python's, except that anywhere that Python's accept a class, including in a tuple or a union, they also accept a type alias, from a [`type` statement](#enhanced-type-annotation) or a [type expression](#type-expressions), and check for what it stands for. [Class and data patterns](#match) and the `handle` and `expect_error` methods of [`Expected`](#expected) accept type aliases in the same way. For Python's versions, use `py_isinstance` and `py_issubclass`.

What a type alias stands for still has to be something that Python's `isinstance` accepts, such as a class, a union of classes, or a [`Protocol`](#supported-protocols) that's [`@runtime_checkable`](https://docs.python.org/3/library/typing.html#typing.runtime_checkable). A type like `int[]` isn't (since it's a `Sequence[int]`, and checking that would need to look at all of the items), and raises the same `TypeError` as it does in Python, with what in the type alias it's about added to its message. To only check what something itself is, use the class without its type arguments in the type alias, such as `list` rather than `list[int]`. Type aliases are only evaluated when they're needed, so `isinstance(1, (int, Alias))` doesn't evaluate `Alias`.

Type checkers use these checks to narrow types, just as they do for classes, when the type alias is from the same file. They don't know what a type alias from another file stands for here, so they accept it, but they don't narrow anything to it, and MyPy takes it to match nothing, so it doesn't check code that only runs when it does.

##### Example

**Coconut:**
```coconut
type Number = int | float
type Arithmetic = (+) &: (*)

assert isinstance(1.5, Number)
assert not isinstance("1.5", Number)
assert issubclass(bool, (str, Number))
assert isinstance(1.5, Arithmetic)
assert not isinstance({1}, Arithmetic)

case def describe:
    case(Number()) = "a number"
    case(_) = "something else"

assert describe(2) == "a number"
```

**Python:**
```coconut_python
from typing import Protocol, runtime_checkable

Number = (int, float)

@runtime_checkable
class Arithmetic(Protocol):
    def __add__(self, other): ...
    def __mul__(self, other): ...

assert isinstance(1.5, Number)
assert not isinstance("1.5", Number)
assert issubclass(bool, (str, Number))
assert isinstance(1.5, Arithmetic)
assert not isinstance({1}, Arithmetic)

def describe(x):
    if isinstance(x, Number):
        return "a number"
    return "something else"

assert describe(2) == "a number"
```

#### `reveal_type` and `reveal_locals`

When using static type analysis tools integrated with Coconut such as [Pyright](#pyright-integration) or [MyPy](#mypy-integration), `reveal_type(<expr>)` will cause the type checker to print the type of `<expr>` and `reveal_locals()` will cause it to print the types of the current `locals()`. At runtime, `reveal_type(x)` is always the identity function and `reveal_locals()` always returns `None`. See [the MyPy documentation](https://mypy.readthedocs.io/en/stable/common_issues.html#reveal-type) for more information.

##### Example

**Coconut:**
```coconut_pycon
> coconut --mypy
Coconut Interpreter vX.X.X (Python X.X):
(enter 'exit()' or press Ctrl-D to end)
>>> reveal_type([1, 2, 3] |> fmap$(.+1))
[2, 3, 4]
<string>:77: note: Revealed type is "list[int]"
>>>
```

**Python**
```coconut_python
try:
    from typing import TYPE_CHECKING
except ImportError:
    TYPE_CHECKING = False

if not TYPE_CHECKING:
    def reveal_type(x):
        return x

from coconut.builtins import fmap
reveal_type(fmap)
```


## Integrations

```{contents}
---
local:
depth: 2
---
```

#### Syntax Highlighting

Text editors with support for Coconut syntax highlighting are:

- **VSCode**: Install [Coconut (Official)](https://marketplace.visualstudio.com/items?itemName=evhub.coconut) (for **VSCodium**, install from Open VSX [here](https://open-vsx.org/extension/evhub/coconut) instead).
- **SublimeText**: See SublimeText section below.
- **Spyder** (or any other editor that supports **Pygments**): See Pygments section below.
- **Vim**: See [`coconut.vim`](https://github.com/manicmaniac/coconut.vim).
- **Emacs**: See [`emacs-coconut`](https://codeberg.org/kobarity/emacs-coconut)/[`emacs-ob-coconut`](https://codeberg.org/kobarity/emacs-ob-coconut).
- **Atom**: See [`language-coconut`](https://github.com/enilsen16/language-coconut).
- **JetBrains IDEs** (IntelliJ IDEA, PyCharm, etc.): Install the community [Xonsh, xoxo, Coconut](https://plugins.jetbrains.com/plugin/31595-xonsh-xoxo-coconut) plugin (which also runs Coconut's [language server](#language-server)).

Alternatively, if none of the above work for you, you can just treat Coconut as Python. Simply set up your editor so it interprets all `.coco` files as Python and that should highlight most of your code well enough (e.g. for IntelliJ IDEA see [registering file types](https://www.jetbrains.com/help/idea/creating-and-registering-file-types.html)).

##### SublimeText

Coconut syntax highlighting for SublimeText requires that [Package Control](https://packagecontrol.io/installation), the standard package manager for SublimeText, be installed. Once that is done, simply:

1. open the SublimeText command palette by pressing `Ctrl+Shift+P` (or `Cmd+Shift+P` on Mac),
2. type and enter `Package Control: Install Package`, and
3. finally type and enter `Coconut`.

To make sure everything is working properly, open a `.coco` file, and make sure `Coconut` appears in the bottom right-hand corner. If something else appears, like `Plain Text`, click on it, select `Open all with current extension as...` at the top of the resulting menu, and then select `Coconut`.

_Note: Coconut syntax highlighting for SublimeText is provided by the [sublime-coconut](https://github.com/evhub/sublime-coconut) package._

##### Pygments

The same `pip install coconut` command that installs the Coconut command-line utility will also install the `coconut` Pygments lexer. How to use this lexer depends on the Pygments-enabled application being used, but in general simply use the `.coco` file extension (should be all you need to do for Spyder) and/or enter `coconut` as the language being highlighted and Pygments should be able to figure it out.

For example, this documentation is generated with [Sphinx](https://www.sphinx-doc.org/en/master/), with the syntax highlighting you see created by adding the line
```coconut_python
highlight_language = "coconut"
```
to Coconut's `conf.py`.

#### Language Server

Coconut includes a [language server](https://microsoft.github.io/language-server-protocol/) that provides editor support for Coconut code, including:
- live error and warning diagnostics as you type (using the actual Coconut compiler, with [all of the syntax errors](#syntax-errors) that it can find in a file), plus linting of the compiled code with [`pyflakes`](https://github.com/PyCQA/pyflakes) (undefined names, unused imports and variables, ...) and type checking with [Pyright](#pyright-integration) (or [MyPy](#mypy-integration)), all mapped back to the Coconut source;
- hover information (types, signatures, and docstrings, plus Coconut's own documentation for built-ins, keywords, and operators like `fmap`, `match`, and `|>`);
- completions (including while the line being typed doesn't compile yet) and signature help;
- go to definition, declaration, type definition, and implementations (the classes that inherit from a class, such as the variants of a [`union`](#union), or the methods that override a method), find references, highlighting of other uses of the name under the cursor, and rename, in all of the Coconut (and Python) files in the workspace, including ones that haven't been compiled or that are compiled into another directory;
- document outlines and workspace symbol search, folding (of blocks, cases, brackets, docstrings, comments, and imports), and expanding the selection to what's around it;
- semantic highlighting, which colors each name as what it is (such as a parameter, field, [`union`](#union), type parameter, or built-in), and words like `data`, `match`, and `type` as keywords only where they are;
- inlay hints that show the types of names and functions that don't have type annotations, where the source says what they are;
- quick fixes for undefined names that import them, from the standard library or from other files in the workspace;
- adding the cases that a [`match`](#match) block or [`case def`](#case-functions) is missing, as a quick fix for [exhaustiveness errors](#exhaustiveness-checking), or, even without type checking, as a refactoring wherever there are any;
- refactorings, such as rewriting nested calls as a pipeline (and back), extracting a variable or function, and inlining a variable (see below);
- quick fixes for removing unused imports and unnecessary `from __future__` imports, suppressing warnings with `# NOQA`, and making the changes that Coconut's errors and warnings suggest (e.g. `map(f)` to `map$(f)` in `xs |> map(f)`, `elsif` to `elif`, `"\d"` to `"\\d"`, a misspelled name to the one that it's closest to, or removing the `(object)` in `class A(object):`), which, other than for misspelled names, can also all be made at once (e.g. on save in VS Code, with `"editor.codeActionsOnSave": {"source.fixAll": "explicit"}`); and
- [formatting](#formatting).

To use it, install `coconut[lsp]` (the server itself runs on Python 3.8+; the extra installs [`jedi`](https://github.com/davidhalter/jedi) and `pyflakes` on Python 3.9+), then configure your editor to run `coconut --lsp` (or `python -m coconut.lsp`) as the language server for `.coco` files; the server communicates over stdio. The [VS Code extension](https://marketplace.visualstudio.com/items?itemName=evhub.coconut) and [Sublime Text package](https://packagecontrol.io/packages/Coconut) use it automatically. In Neovim:
```lua
vim.lsp.config("coconut", {cmd = {"coconut", "--lsp"}, filetypes = {"coconut"}})
vim.lsp.enable("coconut")
```
In [Helix](https://helix-editor.com/), add this to your `languages.toml` (the language server also [formats](#formatting) Coconut code, with `:format`, or whenever you save if you add `auto-format = true`):
```toml
[language-server.coconut]
command = "coconut"
args = ["--lsp"]

[[language]]
name = "coconut"
scope = "source.coconut"
file-types = ["coco"]
grammar = "python"  # (to highlight the Python parts of Coconut code)
comment-tokens = "#"
indent = { tab-width = 4, unit = "    " }
language-servers = ["coconut"]
```
In Emacs, with [`emacs-coconut`](https://codeberg.org/kobarity/emacs-coconut) installed, run `M-x eglot` in a Coconut buffer after adding this to your configuration:
```elisp
(with-eval-after-load 'eglot
  (add-to-list 'eglot-server-programs '(coconut-mode "coconut" "--lsp")))
```
In JetBrains IDEs (IntelliJ IDEA, PyCharm, etc.), the community [Xonsh, xoxo, Coconut](https://plugins.jetbrains.com/plugin/31595-xonsh-xoxo-coconut) plugin runs `coconut --lsp` for you (the one on your `PATH`, or otherwise through `uvx` or `pipx`).

The server also applies each file's [project configuration](#project-configuration). Flags passed along with `--lsp` set the server's defaults, so e.g. `coconut --lsp --strict --pure --target 3.10` checks code with [`--strict`](#strict-mode) and [`--pure`](#pure-mode) for Python 3.10 unless the editor overrides those settings. Passing `--pyright` or `--mypy` along with `--lsp` turns the corresponding type checking on by default. Editors can set these initialization options (also accepted through `workspace/didChangeConfiguration`):
- `target`: the Python version to target, defaulting to `"sys"`,
- `strict`: enable [`--strict`](#strict-mode) checks,
- `pure`: enable [`--pure`](#pure-mode) checks,
- `lint`: pyflakes linting, on by default,
- `pyright`: type checking with [Pyright](#pyright-integration) on open and save, off by default (requires `pyright`, and is recommended over `mypy`; `"auto"` turns it on only if Pyright is installed; so that later checks take less time, Pyright keeps running, usually taking up to about 1 GB of memory for each of up to two workspace folders, until it hasn't been needed for 10 minutes),
- `mypy`: the same with [MyPy](#mypy-integration) (requires `mypy`),
- `python`: the Python environment your code uses, as described below,
- `compileTimeout`: in seconds, default `60`, and
- `showsStatus`: for editors that show by themselves that the server can't load Coconut, going by the server's `coconut/status` notifications, so that the server doesn't send a message about it too.

The server analyzes code using the packages installed in your project's Python environment, even if that isn't the environment Coconut is installed in (as when Coconut is installed as a tool, with e.g. `uv tool install "coconut[lsp]"` or `pipx install "coconut[lsp]"`). It uses the first of these that there is:
- the environment given by the `python` initialization option (an interpreter or an environment directory, relative to the workspace folder, e.g. `".venv/bin/python"`, or the directory that `poetry env info --path` prints),
- the activated virtual environment (from the `VIRTUAL_ENV` environment variable), or
- the nearest virtual environment named `.venv` or `venv` in the file's directory or one of its parents (where uv and `python -m venv` usually put them).

It finds the packages in that environment from the directories they're installed in, without running anything there, except when type checking with MyPy, which runs the environment's interpreter to find them (unless MyPy's own configuration sets `python_executable`). Code is still compiled for the version of Python that the server runs on, unless you set `target` (e.g. to your project's version of Python).

How the server finds what it shows:
- **Go to definition, find references, rename, and the features like them** work by analyzing the source of the Coconut and Python files in the workspace, so they work in files that have errors in them or have never been compiled. Only what's defined outside of the workspace, such as in Python packages, is found with `jedi`. If there's no way to tell what something is an attribute of (such as a parameter without a type annotation), go to definition shows everything in the workspace with an attribute of that name, as long as there are only a few.
- **Renaming doesn't guess:** if there's a use that may or may not be of what's being renamed, the server says where it is instead of only changing the others. (It can't know about names in strings, such as in `getattr(x, "name")`, except for the ones in `__all__`, which it does change.)
- **Adding the missing cases** also works from the source, and is only offered if there's definitely something that the cases don't handle: a variant of a [`union`](#union), a member of an enum, a value of a `Literal` type, `True`, `False`, or `None`. The server has to be able to tell what's being matched, either from its type or from the other cases, and never offers anything for a match that has a case for everything else. The bodies of the new cases are placeholders for you to replace: `raise NotImplementedError`, or [`(raise)(NotImplementedError())`](#operator-functions) in cases that use `=`.
- **Refactorings** never change what the code does, so they're only offered where the server can tell that from the source. For example, nothing's extracted from the middle of an expression if that would call something earlier than what comes before it, or if it might not be evaluated at all, as on the right of an `and`. These are offered for what's selected or, for those other than extracting, what the cursor is on:
    - **Rewrite as a pipeline** turns nested calls into a [pipeline](#pipes), as in `sum(map((.*2), xs))` to `xs |> map$((.*2)) |> sum`, and **Rewrite as nested calls** does the reverse.
    - **Extract variable** assigns the selected expression to a variable just before the statement that it's in.
    - **Extract function** moves the selected expression or statements to a new function, which gets the variables that they use as its parameters and returns the ones they assign to that are used afterwards. For an expression, it's an [assignment function](#assignment-functions), as in `def new_function(xs) = max(xs) + 1`.
    - **Inline variable** replaces a local variable that's only assigned to once with its value.
    - **Rewrite as an operator section or partial** turns lambdas like `x => x + 1`, `x => f(1, x)`, and `x => x.name` into `(. + 1)`, `f$(1)`, and `.name`, and **Rewrite as a lambda** turns [ones like `(. + 1)` and `.name`](#implicit-partial-application) back into lambdas.
    - **Rewrite as a comprehension** turns a `for` loop that only appends to a new list into a list comprehension.
    - **Rewrite as an assignment function** turns `def f(x): return x + 1` into `def f(x) = x + 1`, and an `if` and `else` that both return something into a conditional expression.

    New variables and functions get names that aren't used anywhere in the file (like `new_function`), for you to rename.
- **Inlay hints** only show types that are written in the source: those of the [`data`](#data) fields and tuple items that patterns match, and of what functions that say what they return give. They never run a type checker, and show nothing where they can't tell.
- **While a file has an error in it,** highlighting, folding, and inlay hints stay as they were on the lines that haven't changed since it last compiled.
- **Hover, completions, and the other code intelligence features** work by analyzing the compiled Python with `jedi` and mapping the results back to the Coconut source. Compilation happens in a background process that reuses parsing work between edits, and when the current version of a file doesn't compile, the server analyzes it with the broken lines neutralized, so the rest of the file stays analyzable.

The language server also supports [Jupyter notebooks](#ipythonjupyter-support), in editors that send them to language servers (which is part of [version 3.17 of the protocol](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/#notebookDocument_synchronization)), such as VS Code with the [Coconut extension](https://marketplace.visualstudio.com/items?itemName=evhub.coconut). Everything above works in the cells whose language is Coconut, which are analyzed together, in the order that they're in in the notebook:
- Names, imports, and [custom operators](#custom-operators) from one cell are known in the others, and going to a definition, finding references, and renaming work across cells and from and to the files in the workspace. (Only the notebooks that are open are searched.)
- An error in one cell is only shown in that cell, and everything keeps working in the others.
- `%magics`, `!commands`, and `obj?` aren't errors, and neither is what's only normal in notebooks: `await` outside of a function, imports that aren't used yet, names that IPython defines (such as `display` and `Out`), and defining a name again in another cell. An undefined name is only shown as one if no cell defines it, since cells can be run in any order.
- If a magic or shell command, a Python cell, or a cell with an error in it could be using a name, the server doesn't rename it, and says why.
- Quick fixes put imports in the cell that needs them, refactorings only change the cell that they're used in, and formatting formats one cell at a time.
- As in the [Coconut kernel](#kernel), the [project configuration](#project-configuration) of a notebook's folder isn't used, except for `line-length`.
- In Python notebooks, that's only for cells that start with `%%coconut`, if their language has been set to Coconut in the editor.

The same analysis is also available from the command line, for scripts, CI, and AI agents:
- `python -m coconut.lsp check <files or dirs>` reports errors and warnings (exiting with code 1 on errors; add `--pyright` or `--mypy` to type check),
- `python -m coconut.lsp compile <file>` prints the compiled Python,
- `python -m coconut.lsp hover`, `definition`, `references`, and `implementations` query code intelligence at a (1-based) position (looking for uses in all of the Coconut and Python files under the current directory),
- `python -m coconut.lsp symbols <file>` lists what's defined in a file,
- `python -m coconut.lsp missing-cases <files or dirs>` finds the `match` blocks and `case def`s that don't handle everything, and what to add to them,
- `python -m coconut.lsp format <files or dirs>` [formats](#formatting) files in place (or, with `--check`, lists the files that would change), and
- `python -m coconut.lsp docs <name>` looks up Coconut's documentation for a built-in, keyword, operator, or other feature (such as `docs "update sections"`).

The commands that take files also work on [Jupyter notebooks](#ipythonjupyter-support) (`.ipynb` files, including the ones in directories), in the same way as in an editor (see above), including type checking. In a Python notebook, that's only for its `%%coconut` cells. Positions in a notebook are in a cell, written as in [Ruff](https://docs.astral.sh/ruff/): `notebook.ipynb:cell 3:2:5` is line 2, column 5 of the third cell, counting all of the cells, including the ones with text. In the JSON, that's `"cell": 3, "line": 2, "column": 5`, and for the commands that take a position, it's `python -m coconut.lsp definition notebook.ipynb 2 5 --cell 3`.

Add `--json` for machine-readable output, and run `python -m coconut.lsp --help` for details. `coconut --mcp` serves the same tools over the [Model Context Protocol](https://modelcontextprotocol.io) for AI coding assistants (see [below](#ai-coding-assistant-support)).

#### Type Checking

Coconut supports static type checking, including precise types for all of Coconut's built-ins, with either [Pyright](https://github.com/microsoft/pyright) (the recommended type checker, and the one Coconut itself is tested against first) or [MyPy](https://mypy-lang.org/). To use them, install `coconut[pyright]` or `coconut[mypy]` (or both), then pass `--pyright` or `--mypy`. You can also pass both at once, as in `--pyright --mypy` (in that order, since `--mypy` passes everything after it to MyPy). Your code then only gets compiled once, for MyPy (see [`--use-mypy-types`](#mypy-integration)), which Pyright checks just as well, except that it sees type parameters as invariant on targets below 3.12 and doesn't check calls to [pattern-matching functions](#pattern-matching-functions) against their patterns.

With either, Coconut also rewrites the type checker's errors to talk about your Coconut code rather than the code it compiles to: for example, the type of `(.+1)` is shown as `(. + int)`, that of `(a=1, b="x")` as `(a: int, b: str)`, and that of `add$(?, 1)` as `partial[int]`, rather than as the internal classes they compile to, and a match that doesn't handle every variant of a [`union`](#union) gets an error saying which variants it doesn't handle (see [exhaustiveness checking](#exhaustiveness-checking)). The same goes for the type-checking diagnostics from [Coconut's language server](#language-server).

When type checking, compile for the Python version your code will run on (e.g. with `--target sys`, which the [language server](#language-server) uses by default), since type checkers see the most precise types there. On targets below 3.6 (including the default universal target), variable annotations compile to [type comments](https://peps.python.org/pep-0484/#type-comments), which type checkers don't count as the fields of a `@dataclass`, `NamedTuple`, or `TypedDict` (so, e.g., `Point(1, 2)` for a `@dataclass` `Point` is an error, though [`data` types](#data), whose fields aren't variable annotations, are checked the same on every target), and [anonymous `namedtuple`s](#anonymous-namedtuples) are plain tuples to type checkers.

Whichever target you use, type checkers check your code as the newest Python version that the target allows, so they won't report using something that only newer Pythons have (e.g. `itertools.batched`, which is new in 3.12, with `--target 3.10`). To have MyPy check it as another version, use e.g. `--mypy --python-version 3.10`.

##### Pyright Integration

Simply pass `--pyright` to `coconut` to automatically run Pyright on all compiled code. Pyright errors are reported with the file name and line number of the original Coconut source (along with the offending line of Coconut code) rather than the compiled Python. To adjust Pyright options, rather than pass them at the command-line, add your settings to the file `~/.coconut_pyrightconfig.json` (automatically generated the first time `coconut --pyright` is run). As with MyPy, the root of the package each compiled file is in (or its directory, if it isn't in a package) is added to Pyright's import search path, so packages can import their own modules, and so are the project folder that it's in (the one with the `pyproject.toml`) and any `src` folder in that, so a project's tests can import its package even if it isn't installed. Since Pyright doesn't support Python 2, `--pyright` is skipped (with a warning) when compiling for a Python 2 target.

Coconut remembers what Pyright said about each file (in `~/.coconut_pyright_cache`), so that running `coconut --pyright` again only checks the files whose errors could be different now, which are the ones that have changed and the ones that import something that has (other than in its comments), directly or not, including any stub files and installed packages (or every file, if Pyright itself or its configuration has changed). The errors in the rest of the files are still shown. To have Pyright check every file anyway, pass `--force`, or pass `--no-cache` to also not use or save any results. Some Pyright options that change where it looks for imports (`extends`, `executionEnvironments`, `stubPath`, `typeshedPath`, `venv`, and `venvPath`) turn this off, so that every file is always checked.

On large projects, Coconut has Pyright check files in several processes at once (with Pyright's `--threads`). That can take half as long, but takes more memory, since each process has to know about most of the project: on a project with about 1,800 files, two processes took up to 12 GB in total, rather than 7 GB for just one. By default, there's one for every 50 files that have to be checked, up to 4 (more than that rarely helps much), and never more than there are processors, than [`--jobs`](#usage) allows, or than there's probably enough memory for. To set how many there are yourself, pass `--pyright-threads N` (e.g. `--pyright-threads 1` if checking your project takes too much memory). This doesn't change what Pyright finds, except where that depends on the order that it checks files in (see below).

With `--watch`, each file that you save is checked right after it's compiled (with a `Checked` line if the errors that it had are gone), and then so are the rest of the files being watched whose errors could be different now, such as those that import the one you saved (or deleted). For those, only errors that weren't there before are shown. If you save something else while they're being checked, it's compiled and checked first. If the results of checking each file aren't being remembered (such as with `--no-cache`), only the files that you save are checked (and with `--mypy`, only those and what they import).

Where modules infer types from each other (such as two modules that import each other, with functions that don't have return types), Pyright's own answers can depend on which files it checks and in what order. In that case, a file that isn't checked again can show the results of an earlier check, which can be different from what checking every file would show. To be sure, pass `--force`, or add type annotations to the functions that the modules use from each other.

Pyright is recommended over MyPy since it supports more of the typing features that Coconut compiles to, such as inferring the variance of [type parameters](#type-parameter-syntax) on targets below 3.12.

You can also run `pyright`—or any other static type checker—directly on the compiled Coconut. If it's unable to find the necessary stub files, however, then you may need to:

1. run `coconut --mypy install` (which installs Coconut's stub files, whether or not you use MyPy) and
2. tell your static type checker of choice to look in `~/.coconut_stubs` for stub files (for Pyright, by adding it to [`extraPaths`](https://microsoft.github.io/pyright/#/configuration?id=main-configuration-options); for MyPy, by adding it to your [`MYPYPATH`](https://mypy.readthedocs.io/en/latest/running_mypy.html#how-imports-are-found)).

To [distribute your code](#publishing-a-library) with checkable type annotations, include a [`py.typed`](https://peps.python.org/pep-0561/) file. For type checkers to also see the types of things that come from Coconut, such as the fields of [`data`](#data) types, whoever uses your code needs Coconut's stub files, which installing `coconut` makes available (`pip install coconut --no-deps` is enough).

##### MyPy Integration

Coconut also has built-in MyPy support. Simply pass `--mypy` to `coconut` to enable MyPy integration, though be careful to pass it only as the last argument, since all arguments after `--mypy` are passed to `mypy`, not Coconut. When compiling files, MyPy errors are reported with the file name and line number of the original Coconut source, followed by the location in the compiled Python in parentheses (and, with MyPy's `--pretty`, which Coconut passes by default, the offending line of Coconut code).

If you run MyPy on compiled code yourself, compile with `--use-mypy-types` (which `--mypy` implies, and which was called `--no-infer-variance` before), since MyPy doesn't support the `TypeVar(..., infer_variance=True)` that [type parameters](#type-parameter-syntax) compile to on targets below 3.12, or the conditional base classes that classes with keyword arguments (e.g. `class A(B, metaclass=M)`) compile to on Python 2 targets (including the default universal target). On targets 3.10 and up, it also shows MyPy the types of the names that [patterns capture](#exhaustiveness-checking), which MyPy otherwise sees as `Any` wherever more than one assignment could have bound them.

Checking a [`union`](#union) whose variants have fields that refer to it takes MyPy a lot longer the more variants it has. So in a union with at least 10 variants, or 6 if it has type parameters, MyPy only knows the types of what's in such a variant when it's used as a tuple, as in `name, body = lam` or `lam[0]`, if all of its fields have the same type, and otherwise sees those as `Any`. Its fields, its constructor, and patterns still have all of their types.

##### Syntax

To explicitly annotate your code with types to be checked, Coconut supports (on all Python versions):
* [Python 3 function type annotations](https://peps.python.org/pep-0484/),
* [Python 3.6 variable type annotations](https://peps.python.org/pep-0526/),
* [Python 3.12 type parameter syntax](#type-parameter-syntax) for easily adding type parameters to classes, functions, [`data` types](#data), and type aliases,
* Coconut's own [enhanced type annotation syntax](#enhanced-type-annotation),
* Coconut's [type expressions](#type-expressions) for using types outside of type annotations, and
* Coconut's [protocol intersection operator](#protocol-intersection).

By default, all type annotations are compiled to Python-2-compatible type comments, which means they should all work on any Python version.

Sometimes, a type checker will not know how to handle certain Coconut constructs. In that case, either hide the offending code using [`TYPE_CHECKING`](#type_checking) or put a `# type: ignore` comment (or, for Pyright, a `# pyright: ignore[<rule>]` comment) on the Coconut line which is generating the line the type checker is complaining about (or, if that's part of a statement that spans multiple lines, on any of them), and the comment will be added to every generated line.

##### Interpreter

Coconut even supports `--mypy` (though not `--pyright`) in the interpreter, which will intelligently scan each new line of code, in the context of previous lines, for newly-introduced MyPy errors. For example:
```coconut_pycon
>>> a: str = count()[0]
<string>:77: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
>>> reveal_type(a)
0
<string>:84: note: Revealed type is "str"
```
_For more information on `reveal_type`, see [`reveal_type` and `reveal_locals`](#reveal_type-and-reveal_locals)._

#### Formatting

Passing `--format` when compiling formats the Coconut files in place before compiling them: `coconut src dest --format` formats the files in `src` (a file, or a folder and its subfolders) and then compiles them into `dest` as usual. `--format-check` instead shows the changes `--format` would make as a diff, without changing anything, and then compiles the files as usual, exiting with an error at the end if any file would be reformatted (for CI).

To just format files, run `python -m coconut.formatter <files or folders>`, which formats any number of files and folders in place, without writing any compiled Python. Add `--check` to only show what it would change, as a diff, exiting with an error if it would change anything. To use the formatter from an editor, pass `-` instead of files: `python -m coconut.formatter -` formats the code on standard input and writes it to standard output (writing nothing there if the code doesn't compile), and `--stdin-filename <path>` says which file the code is from, so that the project configuration for that file applies.

All of these also format the Coconut code in [Jupyter notebooks](#ipythonjupyter-support) (`.ipynb` files, including the ones in folders): every code cell of a notebook that uses the [Coconut kernel](#kernel), and the [`%%coconut`](#extension) cells of any other notebook. They leave everything else in the file exactly as it was, including the outputs, the metadata, and the cells and notebooks without any Coconut in them, as well as what isn't Coconut in a cell that is (`%magic` and `!shell` commands, and help lines like `obj?`). A cell that doesn't compile is left as it was too, with a message that says which one it is, and the rest of the notebook still gets formatted. Notebooks can only be formatted, not compiled.

The formatter splits lines that are 90 characters or longer, so that every line it can split is shorter than that. To use a different line length, set `line-length` in your project's [`[tool.coconut]` configuration](#project-configuration) (e.g. `line-length = 88` for Black's), which `coconut --format`, `python -m coconut.formatter`, the pre-commit hooks below, and the [language server](#language-server) all use, or pass `--line-length N` to `coconut --format` or `python -m coconut.formatter` (or add `args: [--line-length=N]` to a pre-commit hook).

To format your Coconut files with [pre-commit](https://pre-commit.com/), add this to your `.pre-commit-config.yaml` (with `rev` set to v3.4.0 or a later release of Coconut, which `pre-commit autoupdate` can do for you), or use the `coconut-format-check` hook (`python -m coconut.formatter --check`) instead to have pre-commit only show what needs formatting:
```yaml
repos:
-   repo: https://github.com/evhub/coconut
    rev: vX.Y.Z  # the version of Coconut to use
    hooks:
    -   id: coconut-format
```

Other than replacing deprecated and discouraged syntax and writing nested calls as pipelines (see below), the formatter only changes whitespace (and adds parentheses and trailing commas when it splits lines), following [Black](https://black.readthedocs.io/)'s conventions wherever they apply:
- indentation is four spaces per level, and inside a bracket that ends its line, the contents are indented one more level than that line (or two, as in [PEP 8](https://peps.python.org/pep-0008/#indentation), in a line that opens a block, like a `def`'s parameters, unless the closing bracket is on a line of its own), with a closing bracket that starts a line back at that line's indentation (other lines that continue a statement, like ones lined up with what comes after a bracket, stay lined up);
- spaces go around binary operators (including Coconut's, like `|>` and `=>`) and after commas and colons, but not inside brackets (other than those of [lazy lists](#lazy-lists), as in `(| x, y |)`), with the same exceptions as in Black for keyword arguments (`f(x=1)`), simple powers (`x**2`), and slices (`xs[1:2]`, but `xs[i + 1 :]`), while Coconut-specific syntax like [operator functions](#operator-functions) and sections (`(+)`, `(.+1)`), [partial application](#partial-application) (`f$(x)`), and equality patterns (`case ==x:`) keeps its usual spacing, [custom operators](#custom-operators) (which are single operators from the line after the one that declares or imports them, as they are to the compiler) get a space on each side when they're between two operands (`x <op> y`, and likewise `x <op>= y`) and otherwise keep the spacing they have (`<op> x`, `x <op>`), and comments get two spaces before them (when they follow code) and a space after the `#` (except for comments like `#!` and `#:`);
- trailing whitespace is removed, as are blank lines at the start of the file and right after a block opener or decorator, and runs of blank lines are capped at two at the top level and one inside blocks;
- definitions that take up more than one line get two blank lines around them at the top level and one inside blocks (single-line definitions, like `def f(x) = x + 1` or `data Point(x, y)`, can stay grouped together); and
- a [pipeline](#pipes) with two or more pipes gets each step on its own line, in parentheses, if it's on a line of its own and is a whole statement, the value of an assignment or an [assignment function](#assignment-functions), what's returned, yielded, or asserted, or the only argument of a call, as in:
  ```coconut
  ys = (
      xs
      |> map$(.+1)
      |> filter$(.>0)
      |> list
  )
  ```
  and
- lines that are 90 characters or longer (or as long as the [configured](#formatting) line length, not counting a comment at the end) are split the way Black splits them:
  - The body of a compound statement that's on the same line as the statement, as in `case <pattern>: return <value>`, goes on a line of its own, if the line is too long.
  - What's inside a pair of brackets goes on its own lines: all on one line if it fits (unless it's the items of a list, dict, set, or tuple), or else with each item on its own line and a trailing comma (except after a [statement lambda](#statement-lambdas), which would have the comma in it).
  - A case of a [`match` expression](#match-expressions) or [`case def`](#case-functions), like `case <pattern> = <value>`, is split in its value if everything up to and including the `=` fits on a line, so that the patterns of the cases stay easy to compare. The value goes in parentheses on a line of its own if it fits on one and is anything more than a call of a name or something in brackets:
    ```coconut
    def next_state(state: State, event: Event) -> State = match state, event:
        case Loading(url, tries), Failed(error) if tries >= max_tries = GaveUp(
            url, tries, error
        )
        case Loading(url, tries), Failed(_) if url in mirrors = (
            state |> (.url = mirrors[url])
        )
        case _ = state
    ```
  - The parameters of a function definition, a `case` or `type` line of a [`case def`](#case-functions), or a [`data`](#data) type, unlike in Black, always each go on their own line (unless the value after them is what's split), with a trailing comma unless the last one ends with a statement lambda. A guard after them, as in `case(x, y if x > y) = ...`, goes on its own line too, after that comma. The items of a tuple type like `(int; str)`, or the rows of an [array](#multidimensional-array-literalconcatenation-syntax) with semicolons, always each go on their own line too.
  - The items in the brackets of a pattern (in a `case`, a `match` statement, a [destructuring assignment](#destructuring-assignment), or after the `for` or `as` of a loop, comprehension, or `with` statement) also each go on their own line, and a pattern made of others with an operator, as in `case <pattern> or <pattern>:`, gets parentheses around it, with each of them on its own line.
  - The value of an assignment, `return`, `yield`, or `assert`, an expression on its own (like the last one in an [assignment function](#assignment-functions)), the condition of an `if`, `elif`, `while`, or `for`, what a `match` matches, the guard of a `case` or `except`, and what a comprehension loops over get parentheses around them if that's needed to split them (each split at its loosest operators if it doesn't fit on one line).
  - A [pipeline](#pipes) with two or more pipes that's one of several items in brackets, the value of a dict's key or a keyword argument next to others, or what a lambda there returns gets parentheses around it too.
  - A line with [lambdas](#lambdas) inside of lambdas inside of lambdas is split in the same way even if it's shorter than that, until each line has at most two levels of them (where curried lambdas, like `x => y => z`, only count as one), as in:
    ```coconut
    with_connection(
        conn => rows(conn) |> map$(
            row => updates |> filter$(update => update.id == row.id)
        )
    )
    ```
  - Parentheses around all of the body of an [assignment function](#assignment-functions) (or of a case like `case(x) = ...`) that are on lines of their own start on the line that ends with the `=` instead, as in `def f(x) = (`.

  For example:
  ```coconut
  def process(
      first_argument,
      second_argument,
      third_argument,
      fourth_argument,
      fifth_argument,
  ):
      if (
          first_argument in some_collection
          and second_argument is not None
          or third_argument
          and fourth_argument is not None
      ):
          result = some_function(
              first_argument,
              some_other_function(second_argument, third_argument),
              fourth_argument=fourth_argument,
              fifth=fifth_argument,
          )
          match result:
              case {
                  "status": "done",
                  "value": {"items": [first_item, *other_items], "count": int(num_items)},
                  **other_fields,
              }:
                  return first_item
  ```
  Only lines that are a whole statement, or that are inside brackets and have no unclosed brackets, are split. The [errors](#matcherror) for a pattern show it as if it were on one line, along with what's on the same lines as it.

When the parameters of a definition are already on lines of their own (rather than on the same line as either bracket), each one gets its own line and a trailing comma too, however long those lines are. Likewise, if any of the lines that the names in an `import` are on is too long, each name gets its own line. The formatter doesn't otherwise wrap or join lines (and it can't split lines that have no brackets or operators to split them at), and it leaves the contents of strings, comments (after the space after the `#`), and [passthroughs](#code-passthrough) alone (other than indenting the later lines of a passthrough along with the line that it starts on). Since whitespace can matter in Coconut, before writing anything, the formatter checks that the formatted code compiles to the same Python as the original (with the same strings and comments). If changing the spacing of a line would change what the code does, it leaves that line as it was and warns about it. Files that don't compile can't be formatted.

The formatter also replaces deprecated syntax that has a direct replacement: `f{}` becomes `fs{}`, `...=x` becomes `x=`, equality patterns like `=x` become `==x`, `<=` and `:` for [type parameter](#type-parameter-syntax) bounds become `<:` (`:` stays for constraints), `case x:` blocks with `match` clauses become `match x:` blocks with `case` clauses, the cases of [`match` expressions](#match-expressions) [written with `:`](#old-match-expression-syntax-deprecated) become `case <pattern> = <result>` (and their `else`, a final `case _ = <result>`), and [`case data`](#case-data-deprecated) blocks become [`union`](#union)s (with `data` rather than `case` before each variant, and the other statements in a `with:` block at the end, keeping comments and decorators with what they're on). 

Likewise, where Coconut gives a warning (or an [error with `--strict`](#strict-mode)) about code that there's a clearer way to write, and it can't be about a mistake that rewriting the code would hide, the formatter rewrites the code:
- a [`??`](#none-coalescing) expression next to an operator that will group it differently in Coconut v4 gets parentheses that keep what it means now, as in `(d ?? 1) == 1` for `d ?? 1 == 1` (but not one that was probably meant as a default for the result of a pipe, as in `d |> .get("port") ?? 80`);
- Python-style lambdas and ones with the deprecated `->` become [`=>` lambdas](#lambdas), as in `x => x + 1` for `lambda x: x + 1` or `x -> x + 1`;
- backslash continuations become [parentheses](#enhanced-parenthetical-continuation) around the value they continue, with the same line breaks (or no line break, for a backslash right before a value that fits on the line, as in `x = \`), except in statements that can't have parentheses there;
- `from __future__` imports are removed (except for `annotations`, which keeps [annotations](#enhanced-type-annotation) as strings, and ones with comments that could be about them), as are the `(object)` of a class that only inherits from `object`, the `u` of strings like `u"abc"`, and semicolons at the ends of lines (except at the very end of the code, where a semicolon hides the value of a notebook's cell);
- dotted names in patterns get the `==` that shows that they aren't bound, as in `case ==a.b:` for `case a.b:`;
- strings with invalid escape sequences and no valid ones become raw strings, as in `r"\d+"` for `"\d+"`;
- a message that's split at spaces or newlines into several strings on lines of their own gets a `+` between them, if it's a keyword argument, a value in a dictionary, or the only string among the items in its brackets (otherwise, there could be a missing comma between the strings), and none of the strings are `f`-strings (which Python would only add together once the code runs); and
- the old names of built-ins that have been renamed become their current ones, as in `call` for `of`.

It leaves all other warnings for you to look at, such as the one for `(.%2==0)`, which is probably a mistake, and the ones for lambdas and calls of `str.format` that [could be faster](#strict-mode), since the formatter never changes what code compiles to in any way that matters when it runs. It also leaves any code with a `# NOQA` comment that turns off the warning as it is.

The formatter also makes one of the [language server's refactorings](#language-server), but only in the cases where the result is clearer nearly every time: nested calls that put some items through [`map`](#enhanced-built-ins), `filter`, `filterfalse`, `takewhile`, `dropwhile`, `starmap`, `reduce`, [`scan`](#scan), [`thread_map`, or `process_map`](#process_map-and-thread_map) and at least two other functions (or one, if the innermost call is on several lines, such as because it's too long for one) become a [pipeline](#pipes), if they're all of a statement or its value, as in `xs |> map$(f) |> set |> sorted` for `sorted(set(map(f, xs)))`, with each step on its own line as above. It leaves lines with comments for other tools on them (such as `# NOQA` or `# type: ignore`) alone here as well, and only does this when it runs on Python 3.

The formatter only makes each of these replacements if the result does exactly the same thing as before. Pipelines have to compile to the same Python as the calls that they replace, and so does everything else, apart from what isn't any different once the code runs: classes that no longer say that they inherit from `object`, the new names of renamed built-ins, string literals with a `+` between them (which Python adds together when it compiles them), and messages that show the changed line.

To leave code exactly as you wrote it (a hand-aligned table, say), put it between a `# fmt: off` comment and a `# fmt: on` comment, each on a line of its own (without a `# fmt: on`, the rest of the file is left alone), or end a line with `# fmt: skip` (after any other comment, as in `# NOQA  # fmt: skip`) to leave the whole statement that line is part of alone, as in Black. The formatter then changes nothing in those lines, including deprecated syntax, except that a statement moves along with the block it's in when that block's indentation changes, so that the code still lines up:
```coconut
# fmt: off
rotation = [
    0, -1,
    1,  0,
]
# fmt: on
identity = [1,0,0,1]  # fmt: skip
```

The [language server](#language-server) formats Coconut files with the same formatter (e.g. on save, if your editor is set to do that), and can also format just the statements you've selected (e.g. VS Code's **Format Selection**, or only the lines you've changed, with VS Code's `"editor.formatOnSaveMode": "modifications"`). The formatter is also available from Python as [`coconut.api.format_code`](#format_code).

#### IPython/Jupyter Support

If you use [IPython](https://ipython.org/) (the Python kernel for the [Jupyter](https://jupyter.org/) framework) notebooks or console, Coconut can be used as a Jupyter kernel or IPython extension.

##### Kernel

If Coconut is used as a kernel, all code in the console or notebook will be sent directly to Coconut instead of Python to be evaluated. Otherwise, the Coconut kernel behaves exactly like the IPython kernel, including support for `%magic` commands. Magics that run code, such as `%time`, `%timeit`, `%prun`, and `%debug`, take Coconut code, and `%run` can also run `.coco` files.

Simply installing Coconut should add a `Coconut` kernel to your Jupyter/IPython notebooks. If you are having issues accessing the Coconut kernel, however, the special command `coconut --jupyter install` will re-install the `Coconut` kernel to ensure it is using the current Python as well as add the additional kernels `Coconut (Default Python)`, `Coconut (Default Python 2)`, and `Coconut (Default Python 3)` which will use, respectively, the Python accessible as `python`, `python2`, and `python3` (these kernels are accessible in the console as `coconut_py`, `coconut_py2`, and `coconut_py3`). Coconut also supports `coconut --jupyter install --user` for user installation. Furthermore, the Coconut kernel fully supports [`nb_conda_kernels`](https://github.com/Anaconda-Platform/nb_conda_kernels) to enable accessing the Coconut kernel in one Conda environment from another Conda environment.

The Coconut kernel will always compile using the parameters: `--target sys --line-numbers`, so [annotations are evaluated lazily](#enhanced-type-annotation), as they are in compiled code. Errors, tracebacks, and `<object>??` show the Coconut code in your cells, and in any Coconut files that they import, rather than the Python that it was compiled to. `%run` can also run Coconut files, and `%autoreload` also reloads the Coconut files that you import when they change.

[JupyterLab's debugger](https://jupyterlab.readthedocs.io/en/stable/user/debugger.html) works in notebooks that use the Coconut kernel. Once it's been turned on, with the bug icon at the top of the notebook, breakpoints in cells, stepping, the call stack, and the variables all go by your Coconut code, as when [debugging](#debugging) a Coconut file, and conditions of breakpoints and expressions to evaluate can be written in Coconut. The same goes for any Coconut files that you import after turning the debugger on. For ones that were already imported, it shows the compiled Python, so to debug those, restart the kernel first. Keep in mind that:
- It needs CPython 3.8 or later and `ipykernel` 6 or later (which comes with [`debugpy`](https://github.com/microsoft/debugpy)). If the bug icon is missing, the kernel was probably installed by an older version of Coconut, which `coconut --jupyter install` fixes.
- Breakpoints don't work in `%%coconut` cells in Python notebooks.
- VS Code only offers to debug the cells of Python notebooks, so it can't debug Coconut ones.

Coconut also provides the following commands:

- `coconut --jupyter notebook` will ensure that the Coconut kernel is available and launch a Jupyter/IPython notebook.
- `coconut --jupyter console` will launch a Jupyter/IPython console using the Coconut kernel.
- `coconut --jupyter lab` will ensure that the Coconut kernel is available and launch [JupyterLab](https://github.com/jupyterlab/jupyterlab).

Coconut's [formatter](#formatting) also formats the Coconut code in notebooks, as in `coconut notebook.ipynb --format`, and its [language server](#language-server) supports notebooks in editors such as VS Code, with errors, completions, go to definition, and so on in their cells. To check a notebook for errors from the command line, as for CI, use `python -m coconut.lsp check notebook.ipynb` (with `--pyright` or `--mypy` to type check it).

Additionally, [Jupytext](https://github.com/mwouts/jupytext) contains special support for the Coconut kernel and Coconut contains special support for [Papermill](https://papermill.readthedocs.io/en/latest/), such that it can pass parameters to Coconut notebooks.

##### Extension

If Coconut is used as an extension, a special magic command will send snippets of code to be evaluated using Coconut instead of IPython, but IPython will still be used as the default.

The line magic `%load_ext coconut` will load Coconut as an extension, providing the `%coconut` and `%%coconut` magics and adding Coconut built-ins. The `%coconut` line magic will run a line of Coconut with default parameters, and the `%%coconut` block magic will take command-line arguments on the first line, and run any Coconut code provided in the rest of the cell with those parameters (which only apply to that cell). If the code doesn't compile or raises an error, the cell fails, as with any other cell. As with the [kernel](#kernel), tracebacks and `<object>??` show the Coconut code in your `%%coconut` cells and in any Coconut files that you import, rather than the Python that it was compiled to.

_Note: Unlike the normal Coconut command-line, `%%coconut` defaults to the `sys` target rather than the `universal` target._

#### `numpy` Integration

To allow for better use of [`numpy`](https://numpy.org/) objects in Coconut, all compiled Coconut code will do a number of special things to better integrate with `numpy` (if `numpy` is available to import when the code is run). Specifically:

- Coconut's [multidimensional array literal and array concatenation syntax](#multidimensional-array-literalconcatenation-syntax) supports `numpy` objects, including using fast `numpy` concatenation methods if given `numpy` arrays rather than Coconut's default much slower implementation built for Python lists of lists.
- Many of Coconut's built-ins include special `numpy` support, specifically:
  * [`fmap`](#fmap) maps over the elements of `numpy` arrays, giving an array with a type that fits all of the results.
  * [`multi_enumerate`](#multi_enumerate) allows for easily looping over all the multidimensional indices in a `numpy` array.
  * [`cartesian_product`](#cartesian_product) can compute the Cartesian product of given `numpy` arrays as a `numpy` array.
  * [`all_equal`](#all_equal) allows for easily checking if all the elements in a `numpy` array are the same.
- [`numpy.ndarray`](https://numpy.org/doc/stable/reference/generated/numpy.ndarray.html) is registered as a [`collections.abc.Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence), enabling it to be used in [sequence patterns](#semantics-specification) (which zero-dimensional arrays never match, nor do they match patterns for iterables, since they don't have any items).
- `numpy` objects are allowed seamlessly in Coconut's [implicit coefficient syntax](#implicit-function-application-and-coefficients), allowing the use of e.g. `A B**2` shorthand for `A * B**2` when `A` and `B` are `numpy` arrays (note: **not** `A @ B**2`).
- Coconut supports `@` for matrix multiplication of `numpy` arrays on all Python versions, as well as supplying the `(@)` [operator function](#operator-functions).

Additionally, Coconut provides the exact same support for [`pandas`](https://pandas.pydata.org/), [`xarray`](https://docs.xarray.dev/en/stable/), [`pytorch`](https://pytorch.org/), and [`jax.numpy`](https://docs.jax.dev/en/latest/jax.numpy.html) objects. Since the dimensions of `xarray` objects have names, concatenating `xarray.DataArray`s uses [`xarray.concat`](https://docs.xarray.dev/en/stable/generated/xarray.concat.html) along the dimension that `numpy` would concatenate along, so they have to have the same dimensions and the same coordinates along all the others, or else it's an error (anything else in the literal, such as a `numpy` array or a list, is taken to have the same dimensions in the same order, and gets broadcast if it needs to be). The rows of a `Dataset` go along its first dimension, so `[ds1 ;; ds2]` concatenates along that one. `pandas` objects can only be concatenated with other `pandas` objects, which [`pandas.concat`](https://pandas.pydata.org/docs/reference/api/pandas.concat.html) lines up by their labels rather than broadcasting them.

`pandas.Series` and `xarray.DataArray` are registered as `Sequence`s too, so that sequence patterns match them (but not a `DataFrame` or a `Dataset`, which aren't sequences of their rows). Patterns always go by the order of the items, whatever the labels in the index of a `Series` are.

Arrays from any other library that implements the [Python array API standard](https://data-apis.org/array-api/latest/) (that is, arrays with an `__array_namespace__` method, such as [CuPy](https://cupy.dev/) arrays) also work with Coconut's multidimensional array literal and concatenation syntax, `fmap`, `multi_enumerate`, `cartesian_product`, `all_equal`, and implicit coefficients, which use the functions in the array's namespace (e.g. `concat`, `reshape`, and `meshgrid`). That also makes the array API standard the way to give your own array types this support.

#### `pytest` Support

Coconut includes a [`pytest`](https://docs.pytest.org/) plugin that lets you write your tests in Coconut. The plugin is opt-in; to enable it, either run `pytest -p coconut.pytest_plugin`, or add
```coconut_python
pytest_plugins = ["coconut.pytest_plugin"]
```
to your top-level `conftest.py`. With the plugin enabled, `pytest` will collect Coconut test files matching its normal [`python_files`](https://docs.pytest.org/en/stable/reference/reference.html#confval-python_files) patterns (e.g. `test_*.coco` and `*_test.coco`), and any Coconut modules imported during the test session will be compiled automatically. Coconut test files (and any Coconut modules they import) are compiled in-place, such that `pytest` (including its assertion introspection) works on them exactly as it does on Python files, including for running only some of the tests, as in `pytest test_example.coco::test_name`. Failures show the Coconut source and its line numbers rather than the compiled Python, without any of Coconut's own functions, unless you pass `--full-trace` (or `--tb=native`, which shows both). `pytest`'s [`--doctest-modules`](https://docs.pytest.org/en/stable/how-to/doctest.html) option also runs the doctests in Coconut files, with their examples in Coconut (see [`coconut.doctest`](#coconutdoctest)). Files in a folder that you've already compiled with the `coconut` command are recompiled with the same `--target` and `--strict` setting when they change. Coconut's warnings about files that have to be compiled are in `pytest`'s warnings summary (or are errors, if `pytest`'s `filterwarnings` option makes `SyntaxWarning`s errors). The plugin requires `pytest` 7 or later.

#### `coverage` Support

Coconut includes a [`coverage.py`](https://coverage.readthedocs.io/) plugin that measures and reports the coverage of compiled Coconut code in terms of the Coconut source it was compiled from. To enable it, add it to the plugins in your `coverage.py` configuration, e.g. in `.coveragerc`:
```ini
[run]
plugins = coconut.coverage_plugin
```
or in `pyproject.toml`:
```toml
[tool.coverage.run]
plugins = ["coconut.coverage_plugin"]
```
Then run `coverage run` on your (compiled) code as usual, or `pytest --cov` with [`pytest-cov`](https://pytest-cov.readthedocs.io/), which reads the same configuration. `coverage report`, `coverage html`, and the rest then report on your Coconut source files, with the lines of each that ran. HTML reports highlight the Coconut source as Coconut.

- **Which files are reported.** Coconut source files that never ran in the source directories or packages (given by `source`, `source_pkgs`, or `source_dirs`) are reported too, while the compiled files themselves and Coconut's `__coconut__.py` header module aren't. Comments like `# pragma: no cover` exclude lines of Coconut code as they do lines of Python.
- **Where the compiled files are.** The plugin works whether the compiled files are next to their Coconut source (as the [`pytest` plugin](#pytest-support) compiles them), compiled elsewhere, or compiled by [automatic compilation](#automatic-compilation) (as `coconut-run` compiles them). It doesn't work for code that's run without being written to a file (with `--no-write`, `-c`, or in the interpreter), which `coverage.py` can't measure.
- **Line numbers.** As for [tracebacks](#tracebacks), the lines come from the `#N (line in Coconut source)` comments and the source paths in the headers of compiled files, so files compiled with `--no-line-numbers` are measured and reported as Python instead, with a warning that `disable_warnings = coconut-no-line-numbers` turns off.
- **Multiprocessing.** As for any code that uses `multiprocessing`, counting the lines that [`process_map`](#process_map-and-thread_map) runs in its worker processes requires `concurrency = multiprocessing` and `parallel = True` in the `[run]` section, and running `coverage combine` before reporting.

With `branch = True` in the `[run]` section, the plugin also measures branch coverage in terms of the Coconut source. A line of Coconut code counts as a branch when the Coconut code itself can go more than one way from it, as from an `if`, a loop, or a `case` (which goes to its body if it matches and to the next case if it doesn't). The code that Coconut generates for pattern-matching, [tail recursion elimination](#tail-call-optimization), `data` types, and the like doesn't add branches of its own. As with the exceptions that Python's own statements can raise, the `MatchError`s raised when a destructuring assignment's pattern doesn't match aren't counted as branches either. Comments like `# pragma: no branch` mark lines whose branches don't all need to be taken, as they do in Python.

`coverage.py` only supports plugins with its C tracer, which only CPython has, so the plugin makes `coverage.py` use it (on Python 3.14+, `coverage.py` uses `sys.monitoring` by default) unless the `core` option, or the `COVERAGE_CORE` environment variable, says otherwise.

#### AI Coding Assistant Support

Coconut ships with a condensed guide to writing idiomatic Coconut that's designed to be given to AI coding assistants, available by running `coconut --ai-docs` or online at [`llms.txt`](https://coconut.readthedocs.io/en/master/llms.txt). To make sure that AI assistants that come across compiled Coconut code know what it is, every compiled file starts with a comment noting the Coconut source file it was compiled from (which should be edited instead of the compiled file) and pointing to that guide.

If you're using an AI coding assistant on a Coconut project, it's recommended to point it at that guide, e.g. by adding a line like "This project is written in Coconut; run `coconut --ai-docs` to learn how to write idiomatic Coconut code, and always edit `.coco` files rather than compiled `.py` files." to your project's `CLAUDE.md`/`AGENTS.md`.

To hold AI-written code to a consistent style, it's also recommended to turn on [`strict`](#strict-mode) checks in your [project configuration](#project-configuration), so that every compile (and the language server) reports style problems no matter how the assistant invokes Coconut. If you want to enforce functional purity as well, you can also turn on [`pure`](#pure-mode) checks there.

AI coding assistants can also use Coconut's [language server](#language-server) tools directly. For [Claude Code](https://code.claude.com), this repository is a plugin marketplace with a Coconut plugin that gives Claude the language server (so it sees Coconut errors right after each edit and can navigate Coconut code), MCP tools for checking and compiling Coconut and looking up its documentation, and a skill pointing it to the guide above. To install it (after installing `coconut[lsp]`, so that `coconut` is on the `PATH` that Claude Code runs with), run
```
/plugin install coconut --marketplace evhub/coconut
```
in Claude Code (or, before Claude Code 2.1.275, `/plugin marketplace add evhub/coconut` and then `/plugin install coconut@coconut`). The plugin's language server and the `coconut_check` tool also type check with [Pyright](#pyright-integration) whenever it's installed. For other MCP-capable assistants, configure `coconut --mcp` as a stdio MCP server, which provides the tools `coconut_check`, `coconut_compile`, `coconut_format`, `coconut_docs`, `coconut_hover`, `coconut_definition`, `coconut_references`, `coconut_symbols`, and `coconut_missing_cases`.

#### Serialization and Validation Libraries

Since [`data`](#data) types are [`namedtuple`s](https://docs.python.org/3/library/collections.html#namedtuple-factory-function-for-tuples-with-named-fields) with the same names, types, and defaults for their fields that a [`typing.NamedTuple`](https://docs.python.org/3/library/typing.html#typing.NamedTuple) would have, libraries that support `typing.NamedTuple`, such as [`pydantic`](https://docs.pydantic.dev/), [`msgspec`](https://msgspec.dev/), and [`cattrs`](https://catt.rs/), support `data` types in the same way, usually as arrays with the values of the fields (except for starred fields, which `namedtuple`s don't have). `json.dumps` always writes them that way, which doesn't say which variant of a [`union`](#union) a value is.

To keep track of that, use one of those libraries to convert each variant to and from a dictionary that includes the variant's name. At runtime, a `union` is just the base class of its variants, so tell the library what they are with [`__union_variants__`](#union), which `typing.Union` can turn into a type that these libraries understand. For example, using `cattrs`:
```coconut
import json
import typing
from cattrs import Converter
from cattrs.cols import is_namedtuple, namedtuple_dict_structure_factory, namedtuple_dict_unstructure_factory
from cattrs.strategies import configure_tagged_union

converter = Converter()

# use dictionaries rather than arrays for data types
converter.register_structure_hook_factory(is_namedtuple, namedtuple_dict_structure_factory)
converter.register_unstructure_hook_factory(is_namedtuple, namedtuple_dict_unstructure_factory)

def register_union(union_type):
    """Make converter put the name of the variant in the dictionaries for the variants of the given union."""
    variants: typing.Any = typing.Union[union_type.__union_variants__]
    converter.register_structure_hook_func((. is union_type), (value, _) => converter.structure(value, variants))
    converter.register_unstructure_hook_func((. is union_type), converter.unstructure$(unstructure_as=variants))
    configure_tagged_union(variants, converter, tag_name="type")

data Point(x: float, y: float = 0.0)

union Shape:
    data Circle(center: Point, radius: float)
    data Square(side: float)
    data Group(shapes: tuple[Shape, ...])

register_union(Shape)

def to_json(shape: Shape) -> str =
    shape |> converter.unstructure$(unstructure_as=Shape) |> json.dumps
def from_json(text: str) -> Shape =
    text |> json.loads |> converter.structure$(?, Shape)

shape = Group((Circle(Point(1.0), 2.0), Square(3.0)))
shape |> to_json |> print
# {"shapes": [{"center": {"x": 1.0, "y": 0.0}, "radius": 2.0, "type": "Circle"}, {"side": 3.0, "type": "Square"}], "type": "Group"}
assert shape |> to_json |> from_json == shape
```

The same goes for other libraries that create values from their types. For example, to have [`hypothesis`](https://hypothesis.readthedocs.io/) generate values of a `union` in your tests, use `st.register_type_strategy(Shape, st.one_of(map(st.from_type, Shape.__union_variants__)))`.

#### `xonsh` Support

Coconut integrates with [`xonsh`](https://xon.sh/) to allow the use of Coconut code directly from your command line. To use Coconut in `xonsh`, simply `pip install coconut` should be all you need to enable the use of Coconut syntax in the `xonsh` shell. In some circumstances, in particular depending on the installed `xonsh` version, adding `xontrib load coconut` to your [`xonshrc`](https://xon.sh/xonshrc.html) file might be necessary.

For an example of using Coconut from `xonsh`:
```
user@computer ~ @ xontrib load coconut
user@computer ~ @ cd ./files
user@computer ~ @ $(ls -la) |> .splitlines() |> len
30
```

Compilation always uses the same parameters as in the [Coconut Jupyter kernel](#kernel).

Coconut code also works inside the `@(<code>)` Python substitutions of subprocess-mode commands, e.g.
```
user@computer ~ @ ls @(Path(".").glob("*.py") |> map$(.name) |> sorted)
```

By default, Coconut only compiles the commands you enter at the prompt—it doesn't touch your `.xonshrc` or any other `.xsh` files, and `execx` only runs Python code. To use Coconut in those too, set `$COCONUT_XONSH_EXEC` to `True`. Then Coconut also compiles `.xsh` scripts, files run with `source`, rc files run after Coconut's xontrib is loaded, and code run with `execx`.

`xonsh` compiles each file in full before running any of it, so Coconut only compiles a file if, when the file starts running, Coconut's xontrib is already loaded and `$COCONUT_XONSH_EXEC` is already set. That means the file that loads Coconut and sets `$COCONUT_XONSH_EXEC` can't use Coconut itself, and neither can rc files that run before it. (`xonsh` only loads xontribs automatically after all the rc files have run.) So to use Coconut in your rc files, load Coconut and set `$COCONUT_XONSH_EXEC` in your main rc file (e.g. `~/.config/xonsh/rc.xsh`):
```
xontrib load coconut
$COCONUT_XONSH_EXEC = True
```
and put your Coconut code in another file that runs after it: either a file in your rc directory (e.g. `~/.config/xonsh/rc.d/coconut.xsh`), since those run after the main rc files, or a file that you `source` at the end of your main rc file.

For scripts (which some versions of `xonsh` run without loading rc files), you can instead set `COCONUT_XONSH_EXEC` in the environment of the command that runs `xonsh`:
```
COCONUT_XONSH_EXEC=1 xonsh script.xsh
```

Those files then go through Coconut's compiler before `xonsh` runs them, but `xonsh` caches compiled scripts and rc files (unless `$XONSH_CACHE_SCRIPTS` is off), so each one is only compiled again when it changes, or when you change `$COCONUT_XONSH_EXEC` or upgrade Coconut. Code run with `execx` or `source` isn't cached, though. (`evalx` still only works with Python code.)

#### Quarto Support

[Quarto](https://quarto.org/) (the successor to R Markdown, which RStudio and Positron also support) runs the code in a document with a Jupyter kernel, so it can run Coconut code using the [Coconut kernel](#kernel). Set `jupyter: coconut` in the document's front matter and write Coconut code in `{coconut}` code cells. Cells run in order in the same session, so later cells can use what earlier ones define. For example, `quarto render fib.qmd` runs the cells in

````markdown
---
title: "Fibonacci"
jupyter: coconut
---

```{coconut}
def fib(n) = n if n < 2 else fib(n-1) + fib(n-2)
range(10) |> map$(fib) |> list
```
````

and puts `[0, 1, 1, 2, 3, 5, 8, 13, 21, 34]` after the code in the rendered document.


## Working on Projects

```{contents}
---
local:
depth: 1
---
```

#### Project Configuration

Coconut reads project-wide defaults from the `[tool.coconut]` table of a project's `pyproject.toml`:
```toml
[tool.coconut]
target = "3.10"
strict = true
pure = true
line-length = 100
```
The supported options are `target`, `strict`, `pure`, `no-tco`, `no-wrap-types`, `use-mypy-types` (formerly `no-infer-variance`, which still works but is deprecated), and `line-length` (the [formatter](#formatting) splits lines that are this many characters or longer), which work like the [command-line flags](#usage) of the same names. As with other Python tools, the nearest `pyproject.toml` above the files being compiled (searching upwards) is the one that applies, even if it has no `[tool.coconut]` table, and the search never goes above a `site-packages` directory, so installed packages aren't affected by the configuration of a project they happen to be installed inside.

Project configuration applies whenever Coconut compiles (or, for `line-length`, [formats](#formatting)) files, whether from the command line (including `coconut-run`), through [`coconut.api`](#coconut-api) (including [automatic compilation](#automatic-compilation)), or in the [language server](#language-server). A `--target` or `--line-length` passed on the command line (or a `target` set by your editor) takes precedence over the configured one (and `coconut-run` and automatic compilation always target the Python they're running on), and `strict`, `pure`, `no-tco`, `no-wrap-types`, and `use-mypy-types` can only turn those options on. The configuration doesn't apply to `coconut -c` or the interpreter.

#### File Directives

To turn options on for just one file, put a `# coconut:` comment listing them at the top of that file (anywhere before its first line of code, such as right after a shebang line):
```coconut
#!/usr/bin/env coconut-run
# coconut: --strict --pure
```
The supported flags are `--strict`, `--pure`, `--no-tco`, `--no-wrap-types`, and `--use-mypy-types` (formerly `--no-infer-variance`, which still works but is deprecated), which work like the [command-line flags](#usage) of the same names. As with [project configuration](#project-configuration), file directives can only turn those options on, never off, and they apply however the file is compiled (from the command line, through [`coconut.api`](#coconut-api), in the [language server](#language-server), or by `coconut -c`).

A `# coconut:` comment that isn't entirely made of flags (e.g. `# coconut: a functional language`) isn't a directive, but an unsupported flag in a directive is a syntax error.

Note that in [`--package`](#usage) mode (the default when compiling a directory), the `__coconut__.py` header that all of a package's files share isn't affected by any one file's directives, so e.g. a `--strict` directive doesn't remove the deprecated built-ins that `--strict` removes from that header (as it does from the header of a file compiled on its own, which is part of the compiled file).

#### Moving a Python Project to Coconut

Since all valid Python is valid Coconut, and Coconut and Python files can import each other, you can move a Python project to Coconut one file at a time. First, set the project up for it:

- In the `pyproject.toml`, set the build backend, the `[tool.coconut]` options, and the [`pytest` plugin](#pytest-support) as in [publishing a library](#publishing-a-library) (even for an application), and add the [`coverage` plugin](#coverage-support) if you use it. Without the build backend, what you build is missing any files that haven't been compiled, and without a `target`, type checkers can't see the fields of [`dataclasses`](https://docs.python.org/3/library/dataclasses.html).
- Add `__coconut__.py` to the `.gitignore`.
- Have type checkers skip the `__coconut_cache__` directories that [automatic compilation](#automatic-compilation) makes, with `exclude = "__coconut_cache__"` for MyPy or `ignore = ["**/__coconut_cache__"]` for Pyright.

Then, for each file that you want to move, such as `src/my_app/stats.py`, rename it, ignore what it compiles to, compile the folder, and check that everything still works:
```
git mv src/my_app/stats.py src/my_app/stats.coco
echo "/src/my_app/stats.py" >> .gitignore
coconut src
pytest
git add .gitignore
git commit -m "Move stats to Coconut"
```
Once that's committed (on its own, so that `git` can tell that it's the same file), start using Coconut's features in it.

Some things to keep in mind:
- **Where to compile to.** Compile next to the source, as above, rather than to another directory, which would only get the Coconut files and not the Python ones that they import. While you're working, `coconut src --watch` keeps the compiled files up to date, and anyone who checks out the project has to run `coconut src` (or `pip install -e .`, which also does) before running it.
- **Type checking.** `coconut src --pyright` and `coconut src --mypy` only check the Coconut files. To check the Python files too, including how they use the Coconut ones, run `pyright` or `mypy` as you did before, after compiling. To check tests that are in Coconut without compiling them to files, use `python -m coconut.lsp check src tests --pyright` (or `--mypy`).
- **Warnings.** Most of what Coconut warns about in Python code is worth fixing, but the code works the same if you don't. `from functools import reduce` and `from itertools import count`, for example, import what's already [built in](#built-ins), so you can remove them. (Coconut's versions of the `itertools` functions start over each time they're iterated over, so to use `next` on one, call `iter` on it first, as in `ids = iter(count())`.)
- **What's different.** Python code means the same thing in Coconut, except that:
  - Coconut's `map`, `zip`, `filter`, `reversed`, and `enumerate` objects [start over each time that they're iterated over](#enhanced-built-ins), and can be used in some places where Python's raise an error, such as in `len`;
  - until Coconut v4, sequence patterns in `match` statements [also match strings, and sometimes other iterables](#deprecated-sequence-matching-behavior);
  - [annotations are evaluated lazily](#enhanced-type-annotation), as they are in Python 3.14;
  - functions that end in a call of another function [aren't on the stack anymore](#tail-call-optimization) while that one runs, and those that end in a call of themselves can't raise a `RecursionError`; and
  - the names in a module (as in `dir()`, `globals()`, `inspect.getmembers`, and `import *` in Python code) include Coconut's built-ins.

  Coconut warns about the first two wherever it can tell that the code depends on them.
- **Files to leave in Python.** Leave a file in Python if something reads or runs it without compiling the project first, such as `setup.py`, `conftest.py`, or a `_version.py` that `setup.py` runs with `exec`.
- **Other tools.** Linters and formatters for Python that follow the `.gitignore`, such as Ruff and Black, skip the compiled files. Use [`coconut --format`](#formatting) and [`--strict`](#strict-mode) for the Coconut ones.
- **Going back.** While a file is still valid Python, `git mv -f src/my_app/stats.coco src/my_app/stats.py` (`-f` since the compiled file is there) and removing it from the `.gitignore` undoes the move. After that, you can keep the Python that it compiles to instead: compile it with `coconut src/my_app/stats.coco --package --no-line-numbers`, delete the `.coco` file and the comment at the top of the `.py` file that says what it was compiled from, and commit the `.py` file and the `__coconut__.py` that it imports (using `git add -f` for that, since it's in the `.gitignore`).

#### Running Modules

The usual way to run Coconut code is to compile it and then run the compiled Python just like any other Python code, e.g. with
```
coconut my_package
python -m my_package.my_module
```
or to enable [automatic compilation](#automatic-compilation) (e.g. by running `coconut --site-install` once), after which
```
python -m my_package.my_module
```
will compile `my_package/my_module.coco` (and anything else in `my_package` that it imports) on the fly before running it. If you can, using automatic compilation like that is the recommended way to run Coconut modules.

As a convenience, Coconut also provides
```
coconut -m <module> --argv <args>
```
which looks up `<module>` the same way `python -m` would (in the current directory, then the rest of `sys.path`), compiles it along with the rest of the top-level package it's in (in place, exactly as `coconut <package directory>` would, such that the package's relative imports work), and then runs it with `python -m <module> <args>`. If `<module>` isn't in a package, only `<module>` itself is compiled. All the usual compilation options (e.g. `--target`, `--strict`, `--force`, `--mypy`) can be combined with `-m`, but not `--run`, `--interact`, `--watch`, `--no-write`, or a source path, since `-m` determines what to compile and always runs it.

`-m` also works with [`coconut-run`](#coconut-scripts): `coconut-run -m <module> <args>` is equivalent to `coconut --target sys --keep-lines -m <module> --argv <args>`, passing any arguments after the module name to the module, except that it only shows errors and warnings about the code being compiled. Unlike `coconut-run <source>`, `coconut-run -m <module>` doesn't use a `__coconut_cache__` directory for the package that `<module>` is in, since `python -m` has to be able to import the compiled package (unless it can't write there, in which case the package is compiled automatically as it's imported). As with `coconut-run <source>`, [automatic compilation](#automatic-compilation) is enabled while `<module>` runs, with the same compilation options, so it can import any other Coconut code. (With `coconut -m`, that's only the case if automatic compilation is always enabled, with `coconut --site-install`.)

#### Syntax Errors

If a file has several syntax errors, Coconut shows all of the ones that it can find (up to 20) at once, in the order that they come in, so that they can all be fixed together:
```
CoconutParseError: expected an expression after '+' (line 1 in 'shapes.coco')
  def double(x) = x +
                    ~^
CoconutParseError: expected ':' (line 4 in 'shapes.coco')
  if side > 0
            ^
CoconutSyntaxError: unclosed open '(' (line 10 in 'shapes.coco')
  print(area(3)
       ^
```

Since one error can change what the code around it means, Coconut only shows an error if it's still there without the ones before it. Thus, there can be more errors once the ones that it did show are fixed. In particular, it only looks for one error in each statement, for none that come after a triple-quoted string that isn't closed, and for none in what uses a [custom operator](#custom-operators) that a statement with an error might have declared.

#### Tracebacks

Whenever [`coconut.api`](#coconut-api) has been imported, which includes running code with the `coconut` command or `coconut-run`, using [automatic compilation](#automatic-compilation), and anything run after `coconut --site-install`, tracebacks show where in the Coconut source each line of compiled Coconut code in them came from, and that line of the Coconut source, under the usual file, line number, and line of the compiled Python. For example:
```
Traceback (most recent call last):
  File "/path/to/demo.py", line 4488, in <module>
    (print)((list)((starmap)(safe_div, pairs)))
    compiled from "/path/to/demo.coco", line 5:
      pairs |> starmap$(safe_div) |> list |> print
  File "/path/to/demo.py", line 4483, in safe_div
    return a / b
    compiled from "/path/to/demo.coco", line 1:
      def safe_div(a, b) = a / b
ZeroDivisionError: division by zero
```

When a statement spans multiple lines of Coconut code, its compiled code is split inside of its brackets (where newlines don't mean anything in Python) such that each of those lines that does something, such as call a function, gets a line of its own there too. So, an error points to the line of the statement that it came from, rather than just to the start of it. For example, if the pipeline above were instead
```coconut
(
    pairs
    |> starmap$(safe_div)
    |> list
    |> print
)
```
then the first frame would be the `|> list`, since going through the `starmap` is what called `safe_div`:
```
  File "/path/to/demo.py", line 4490, in <module>
    (list)(
    compiled from "/path/to/demo.coco", line 8:
      |> list
```
Likewise, when a call to a [pattern-matching function](#pattern-matching-functions) whose parameters are on several lines raises a [`MatchError`](#matcherror) because one of them didn't match its pattern (or because of the function's `if <cond>` guard), the error points to the line of that parameter (or of the guard).

The exceptions are statements with a comment on them that says something about all of the line that it's on, like `# type: ignore`, `# noqa`, or `# pragma: no cover`, which are always compiled to one line, so that the comment still applies to all of the statement. Below Python 3.8, Python doesn't keep track of what line each part of an expression is on as precisely, so an error can point to another line of the same statement instead.

As with Python's own built-ins, the functions that Coconut's built-ins and operators are implemented with, which are in the header of the compiled code, aren't shown, unless there's nothing else in the traceback. Neither is the compiled code that raises a [`MatchError`](#matcherror), since the error itself says what it does. Since [tail calls](#tail-call-optimization) are only run once the function that made them has returned, functions that ended in one aren't in tracebacks either, so there's a line in their place that says so:
```
  [Functions that had already made a tail call aren't shown here; compile with --no-tco to show them]
```

When a [`MatchError`](#matcherror) is what was raised, the traceback also says which part of the pattern didn't match which part of the value, under what the error itself says:
```
Traceback (most recent call last):
  File "/path/to/demo.py", line 4508, in <module>
    total(Order(3, [Item("pen", 2), Item("ink", None)]))
    compiled from "/path/to/demo.coco", line 5:
      total(Order(3, [Item("pen", 2), Item("ink", None)]))
  File "/path/to/demo.py", line 4498, in total
    compiled from "/path/to/demo.coco", line 4:
      def total(Order(num, [Item(_, int(a)), Item(_, int(b))])) = a + b
MatchError: pattern-matching failed for 'def total(Order(num, [Item(_, int(a)), Item(_, int(b))]))' in (Order(num=3, items=[Item(name='pen', price=2), Item(name='ink', price=None)]),)
  items[1].price is None, but the pattern needs an int
```
If there are several cases, it says that for each of them (or, if there are a lot, only for the one that got the furthest). Coconut works this out from what the compiled code left in its variables only once the traceback is shown, so it doesn't make matching any slower, and it doesn't run any of your code again or take anything more from an iterator. If it can't be sure why the pattern didn't match (e.g. since only an object's own `__eq__` could say whether it's equal to something), or if the compiled code can't be read, it doesn't say anything. It never does in Python 2, for just the error without its traceback (as in `str(err)` and doctests), or for compiled code that's run without `coconut.api` ever being imported.

Warnings issued by compiled Coconut code show where in the Coconut source they came from the same way, e.g.:
```
/path/to/demo.py:4920: UserWarning: careful
  warnings.warn("careful")
    compiled from "/path/to/demo.coco", line 3:
      warnings.warn("careful")
```

To find where each line came from, Coconut uses the `#N (line in Coconut source)` comments that it adds to compiled code unless `--no-line-numbers` is passed, along with the path to the Coconut source that the header of each compiled file gives. That path is relative to the compiled file, so it still works if the Coconut source and the compiled code are moved together. If the Coconut source can't be found, the line from the comment that `--keep-lines` adds is shown instead, if there is one. Those comments aren't shown in the traceback themselves, since they'd only repeat what's under them, except for one that `--keep-lines` added with a line that isn't what's there in the Coconut source now (e.g. since the source was changed after compiling it).

Below Python 3.13, where Python's own `sys.excepthook` and `threading.excepthook` don't use the `traceback` module, importing `coconut.api` also replaces them, unless something else already has. To turn all of this off, call [`coconut.api.use_coconut_tracebacks(False)`](#use_coconut_tracebacks).

#### Debugging

To debug Coconut code by the lines of its Coconut source rather than those of the compiled Python, run it with
```
python -m coconut.debugger <source> <args>
```
where `<source>` is a Coconut file, a directory with a `__main__.coco` in it, or a Python file that Coconut compiled (`-m <module>` works too). As with [`coconut-run`](#coconut-scripts), any Coconut arguments (e.g. `--no-tco`) go before the `<source>`. This opens Python's debugger, [`pdb`](https://docs.python.org/3/library/pdb.html), with all of its usual commands, e.g.:
```
$ python -m coconut.debugger demo.coco
> /path/to/demo.coco(1)<module>()
-> def safe_div(a, b) = a / b
(Pdb) break 8
Breakpoint 1 at /path/to/demo.coco:8
(Pdb) continue
> /path/to/demo.coco(8)<module>()
-> |> list
(Pdb) p pairs |> map$(.[1]) |> list
[2, 0]
(Pdb) continue
Traceback (most recent call last):
  ...
ZeroDivisionError: division by zero
Uncaught exception. Entering post mortem debugging
Running 'cont' or 'step' will restart the program
> /path/to/demo.coco(1)safe_div()
-> def safe_div(a, b) = a / b
(Pdb) p a, b
(3, 0)
```

In the debugger:
- Each Coconut statement is one step, however much Python it compiles to, except that when a statement spans multiple lines of Coconut code, each of them that does something, such as call a function, is a step of its own, in the order that they're run in (so a pipeline goes from top to bottom). Breakpoints can be put on any of those lines too, including in lambdas, while one on any other line of a statement is put on the last line before it that does something. (Below Python 3.8, or on implementations of Python other than CPython, all of a statement is one step, on its first line.)
- `break <function>` sets a breakpoint in every definition of a function that has more than one (with [`addpattern`](#addpattern)), and `args` shows the arguments that a pattern-matching function was called with.
- Expressions, statements, and the conditions of breakpoints can be written in Coconut or Python (if something is valid as both, it's Python, except on Python 2). Something that starts with the name of a `pdb` command needs a `!` in front of it (e.g. `!n = 5`), unless what follows is a Coconut operator (e.g. `n |> f`).
- Code that Coconut generates, such as the header, isn't shown or stepped into.
- `breakpoint()` stops in the debugger, rather than calling [`coconut.embed`](#coconutembed).
- Coconut modules that the program imports can be debugged the same way, whether they've been compiled already or are compiled when they're imported.

Since [tail calls](#tail-call-optimization) are only run once the function that made them has returned, a function that ended in a tail call isn't in the stack (which `where` shows) while what it called is running. To see the full stack, pass `--no-tco`.

`coconut.debugger` also has versions of [`pdb`'s functions](https://docs.python.org/3/library/pdb.html#pdb.set_trace) for use from Coconut code, whether or not it's being run in the debugger: `set_trace()` starts debugging where it's called, `post_mortem()` debugs the exception that's being handled (or the one that it's passed), and `pm()`, for use in the interpreter, debugs the last uncaught exception. If the code wasn't run in the debugger, they show the lines of the compiled Python along with the Coconut lines that they came from.

To debug Coconut code in VS Code, open a Coconut file and use **Debug Coconut File** from the [Coconut extension](https://marketplace.visualstudio.com/items?itemName=evhub.coconut). Any other editor that can use [`debugpy`](https://github.com/microsoft/debugpy) can also debug Coconut code, by having `debugpy` run the module `coconut.debugger` with the arguments `--run <source> <args>`. `--run` runs the program without `pdb`, such that whichever debugger is in use sees the Coconut source rather than the compiled Python, so breakpoints, stepping, the call stack, variables, and expressions and conditions written in Coconut all work (though, for the same reason that they aren't in the stack, stepping over a tail call goes into what it calls unless you pass `--no-tco`). For example, in Neovim with [`nvim-dap`](https://github.com/mfussenegger/nvim-dap) and [`nvim-dap-python`](https://github.com/mfussenegger/nvim-dap-python):
```lua
require("dap").configurations.coconut = {{
  type = "python", request = "launch", name = "Debug Coconut file",
  module = "coconut.debugger", args = { "--run", "${file}" },
}}
```

In JupyterLab, notebooks that use the Coconut kernel can be debugged with [JupyterLab's own debugger](#kernel).

Files compiled with `--no-line-numbers` or `--minify` can only be debugged by the lines of the compiled Python.

#### Profiling

Python's profilers work on compiled Coconut code, e.g. `python -m cProfile -s cumtime demo.py` after compiling `demo.coco`. Functions are listed by the names they have in the Coconut code, but with their line numbers in the compiled Python. To find out where those are in the Coconut code, look at the `#N (line in Coconut source)` comments at the ends of those lines. Anything in `__coconut__.py` (or in the header, if the code was compiled in [standalone mode](#compilation-modes)) is one of Coconut's built-ins. As when [debugging](#debugging), since [tail calls](#tail-call-optimization) are only run once the function that made them has returned, that function's cumulative time doesn't include them, and they're shown as called by `tail_call_optimized_func`. To have them counted as part of the function that made them, compile with `--no-tco`.

#### Publishing a Library

People who install a library that's written in Coconut don't need to have Coconut: what's published is the Python that it compiles to, along with a `__coconut__.py` in each top-level package that has the built-ins the code uses. So, publishing one works the same way as for any Python library, except that [`coconut.build_meta`](#coconutbuild_meta), which compiles the code and then builds the library with [setuptools](https://setuptools.pypa.io/), is what builds it. For example, for a library with these files (Coconut and Python files can be mixed):
```
pyproject.toml
src/my_library/__init__.coco
src/my_library/shapes.coco
src/my_library/helpers.py
src/my_library/py.typed
tests/test_shapes.coco
```
the `pyproject.toml` could be:
```toml
[build-system]
requires = ["setuptools>=61", "coconut"]
build-backend = "coconut.build_meta"

[project]
name = "my-library"
version = "0.1.0"
requires-python = ">=3.10"

[tool.coconut]
target = "3.10"  # the oldest Python in requires-python
use-mypy-types = true  # so that MyPy can check code that uses the library

[tool.pytest.ini_options]
addopts = "-p coconut.pytest_plugin"
```

To work on the library, install it and what it takes to test it in a virtual environment, then check its types and run its tests (see [type checking](#type-checking), [`pytest`](#pytest-support), and [`coverage`](#coverage-support)):
```
pip install -e . "coconut[pyright]" pytest
coconut src --pyright
pytest
```

To publish it, run `python -m build` (from the [`build`](https://build.pypa.io/) package) or `uv build`, and upload what that puts in `dist` as you would for any other library, such as with [`twine`](https://twine.readthedocs.io/). The source distribution has the Coconut code as well as the Python that it compiles to, and the wheel only has the Python.

Some things to keep in mind:
- **The target.** Code compiled for a target only runs on that version of Python and up, so use the oldest version that the library supports. The default [target](#allowable-targets), `universal`, works everywhere, but on targets below `3`, `help()`, `inspect.signature`, and documentation generators can't see type annotations.
- **Dependencies.** If the library uses any newer features that need [backports](#backports) on some of the Pythons that it supports, add those backports to its `dependencies`, e.g. `"exceptiongroup; python_version < '3.11'"`.
- **Public names.** Since Coconut's built-ins are imported into every module, set `__all__` in any module that Python code might use `from my_library import *` with. (In Coconut code, a `*` import at the top level of a module leaves out the built-ins of the module that it imports from.)
- **Types.** The empty [`py.typed`](https://peps.python.org/pep-0561/) file tells type checkers to use the library's type annotations. They work for ordinary functions and classes without Coconut, but anything whose type comes from Coconut, such as [`data`](#data) types and partial application, is only checked for people who also have Coconut's stub files, which `pip install coconut --no-deps` is enough for.
- **Compiled files.** They go next to the Coconut code, so you'll probably want to add them (including each `__coconut__.py`) to your `.gitignore`. (The `__coconut_cache__` directories ignore themselves.) If you rename or delete a Coconut file, delete what it was compiled to as well, since it can still be imported (Coconut warns about any such files whenever it compiles the folder that the Coconut file was in). `--watch` deletes it for you, and says so, if the Coconut file is deleted or renamed while it's being watched and is still gone after a second. It only ever deletes exactly what the Coconut file that's gone compiles to. If you've edited the compiled file, even before `--watch` started, or if `--watch` never saw the Coconut file, it warns about the compiled file instead.
- **Checking what was built.** To make sure that nothing's missing, install the wheel in a new virtual environment without Coconut and try it there, e.g. with `uv run --isolated --no-project --with dist/my_library-0.1.0-py3-none-any.whl python -c "import my_library"`.
- **Documentation.** Generators that import the library, like [Sphinx's `autodoc`](https://www.sphinx-doc.org/en/master/usage/extensions/autodoc.html), work on it as they do on any other once it's installed.

To do all of this in GitHub Actions on each push, for each version of Python that the library supports, add a `.github/workflows/test.yml`:
```yaml
name: Test
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.10", "3.14"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - run: pip install -e . "coconut[pyright]" pytest build
      - run: coconut src --pyright
      - run: pytest
      - run: python -m build
```

Other build backends work if they can run code before they look for files. With [Hatch](https://hatch.pypa.io/), for example, use `requires = ["hatchling", "coconut"]` and `build-backend = "hatchling.build"`, add
```toml
[tool.hatch.build]
artifacts = ["*.py"]  # include compiled files even if they're in .gitignore

[tool.hatch.build.hooks.custom]
```
to the `pyproject.toml`, and put this in a `hatch_build.py` next to it:
```coconut_python
from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CoconutBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        from coconut.api import cmd
        cmd(["src", "--jobs", "0"])
```
`uv_build` can't do that, but `uv` can use any of the other build backends, including `coconut.build_meta`.

#### Using Separately Compiled Code Together

When Coconut code that was compiled separately is used in the same program (for example, a library that was compiled before it was published and the program that imports it), there can be more than one copy of the header, and so more than one copy of each of Coconut's built-ins:

- Packages compiled in package mode by the same version of Coconut, with the same `--target` and the same `--strict` setting, all use the `__coconut__.py` of whichever of them is imported first, and so share all of their built-ins. (Coconut's output is always the same for the same version and options, so their `__coconut__.py` files are identical anyway.)
- Packages compiled by different versions of Coconut, or with a different `--target` or `--strict` setting, each use their own `__coconut__.py`, since compiled code depends on the internals of the header it was compiled with. Every file compiled in standalone mode also has its own copy (which includes files run by [`coconut-run`](#coconut-scripts) or `coconut --run` and modules that aren't in a package that are compiled by [automatic compilation](#automatic-compilation)), as does code run in the interpreter (whose built-ins are those in `coconut.__coconut__`).

Coconut makes the built-in types that are passed between such pieces of code work with every copy of the header:

- There is only one [`MatchError`](#matcherror) class and only one [`CoconutWarning`](#coconutwarning) class, so a `MatchError` raised by any of them can be caught by `except MatchError` in any other, and a warning filter for `CoconutWarning` set up by any of them applies to the warnings of all of them. That's the class of whichever copy of the header was loaded first, whatever order the code is imported in, and it keeps the module it's from (and so is pickled as) when other copies are loaded. Since all of the code uses that one class, each version of these classes works with code compiled by any version of Coconut, and they're numbered so that a copy of the header with a newer version of one of them than the one in use updates it, while one with an older version leaves it alone.
- An [`Expected`](#expected), [`multiset`](#multiset), [`frozendict`](#frozendict), or [`sentinel`](#sentinel) made by one of them is also an instance of the others' `Expected`, `multiset`, `frozendict`, or `sentinel`, so `isinstance` checks and class patterns such as `Expected(result)` accept it, as do `Expected`'s own methods (e.g. `.join()`). `Expected`s, `frozendict`s, and `multiset`s made by different copies are equal whenever their contents are (and such `Expected`s and `frozendict`s also hash the same).

These are instances of each other's classes only when they're the same version of that type (which a version of Coconut that changes what one of them has or does increases). Each object is still an object of the class that made it, which is the class it is pickled and copied as (so that, for example, unpickling an `Expected` made by a library doesn't need a different package that happened to be imported first), and all of this only applies to the classes themselves, not to subclasses of them: an object of a subclass of one copy's `Expected` is an instance of every copy's `Expected`, but an `Expected` is only an instance of that subclass if it was made by it. Coconut's other built-in types (such as `map`, `count`, or `reiterable`) are different classes in each copy of the header, so an `isinstance` check against one of them only accepts objects made by code that uses the same copy, though such objects can otherwise be used by any Coconut (or Python) code as usual.

The above requires all of the code involved to have been compiled by Coconut 3.4.0 or later. Code compiled by Coconut 3.3.1 or older only shares `MatchError` (not `CoconutWarning`), and not from a file compiled in standalone mode, whose `MatchError` other copies of the header can't find; its `Expected`s, `multiset`s, and `frozendict`s are only instances of their own copy's classes. [`addpattern`](#addpattern) can't add to its pattern-matching functions either, as they'd raise the `MatchError` instead of trying the new pattern. Each such copy of the header also changes the module that the shared `MatchError` says it's from to its own when it's loaded.

#### Backported Python Features

Coconut supports newer Python syntax on older targets wherever it can, including Python 3.15's [unpacking in comprehensions](https://peps.python.org/pep-0798/): `[*xs for xs in xss]` flattens one level of nesting, `{*xs for xs in xss}` collects the items into a set, `(*xs for xs in xss)` lazily iterates over them, and `{**d for d in ds}` merges dictionaries (later keys winning). These compile to nested comprehensions on targets below `3.15` and to native syntax on `--target 3.15` and above (which Pyright doesn't support yet, so with [`--pyright`](#pyright-integration), use a lower target).

Python 3's starred assignment also works on every target, as in `a, *b = xs`, `for x, *ys in xss:`, or `with ctx as (a, *b):` (on Python 2 targets, including the universal target, a function that does what Python 3 would do unpacks the value being assigned).

`|` between types as the second argument of `isinstance` or `issubclass`, as in `isinstance(x, int | str | None)`, works on every target too, including in partials, pipes, and [infix calls](#infix-functions): below `--target 3.10`, a function that gives the first type a `|` operator where Python doesn't is called on it, which does the same thing as Python 3.10's operator does.

So do keyword-only and positional-only parameters, as in `def f(a, /, b, *, c=1)`, including in methods and lambdas: on targets without them (keyword-only parameters below `3`, and positional-only ones below `3.8`), a decorator makes a function that just has normal parameters take its arguments as Python would, with the same errors for the wrong ones. In CPython 3.8 and above, that changes the function itself, so calling it is just as fast as if the target were higher; elsewhere, it wraps the function in another one that checks its arguments. Type checkers see a signature that's as close as the target's syntax allows, which means that, on Python 2 targets, they don't report a call that leaves out a required keyword-only argument, or any wrong keyword arguments for a function that also has `*args`.

`super()` with no arguments works in list, set, and dict comprehensions on every target, as in `[super().f(x) for x in xs]`, just as it does natively from Python 3.12 on (and, as there, it [doesn't in generator expressions or lambdas](#strict-mode)), and in everything that Coconut adds, such as [lazy lists](#lazy-lists), [chains](#iterator-chaining), and [patterns](#match).

A `global` or `nonlocal` statement in an `except` clause can be for a name that the `else` clause uses, as from Python 3.13 on: it compiles to one before the `try`.

[`except*` clauses](https://peps.python.org/pep-0654/) work on the universal target and on `--target 3` and above: below `3.11`, they compile to a single `except` clause that goes through them, which does the same thing as they do on Python 3.13 and above. Since what they catch is an [`ExceptionGroup`](#backports), an exception that one of them would handle raises an `ImportError` instead where nothing provides that (below Python 3.7, or without the `exceptiongroup` package below Python 3.11), while any other exception still goes through them.

Likewise, Coconut supports Python 3.16's [`yield from` and `return` in `async` generators](https://peps.python.org/pep-0828/) on every target that supports `async` generators (`--target 3.5` and above, where `3.5` uses the [`async_generator` backport](#backports)). In an `async` generator, `yield from` delegates to an asynchronous iterable, forwarding values sent in with `asend`, exceptions thrown in with `athrow`, and closing with `aclose`, and evaluates to the value that iterable returns, while `return value` ends the generator with a `StopAsyncIteration` whose `value` attribute is the returned value (on `--target 3.5`, the value is only the exception's first argument). Below Python 3.16, `yield from` in an `async` generator compiles to an explicit delegation loop, and an `async` generator that returns a value is wrapped in an object that forwards everything to the underlying generator (so `inspect.isasyncgen` doesn't recognize it).

Wherever `yield from` compiles to a loop (below `--target 3.3`, including on the universal target, and in `async` generators), that loop goes before the statement that the `yield from` is in, so the `yield from` has to be somewhere that's always evaluated exactly once. Anywhere else, as in `x and (yield from xs)`, the condition of a `while` loop, or a lambda, it's an error, and has to go in a statement of its own instead, as in `if x: y = yield from xs`.

Similarly, generators can return values (with `return value`, which `yield from` then evaluates to) on every target, including the universal target: below `--target 3.3`, where Python itself can't return values from generators, `return value` compiles to raising a `StopIteration`, and since that's an error on Python 3.7 and above ([PEP 479](https://peps.python.org/pep-0479/)), generator functions that return values are wrapped so that they still do there (any other `StopIteration` raised in a generator is still an error).

Classes can also take keyword arguments on every target, as in `class A(B, metaclass=M, flag=True)`: on Python 2 targets (including the universal target), the class's metaclass creates it with them, once, as in Python 3 (so on Python 3.6 and above, they also go to the `__init_subclass__` of its base classes). On Python 3.2 through 3.6, though, the base classes after the first can't have a more derived metaclass than the first base class (or the given `metaclass`) does. Starred base classes, as in `class A(B, *mixins)`, likewise work on every target, though on Python 3.6 and below (including Python 2) they're combined into one intermediate base class, which their metaclass creates first, without the class's keyword arguments.

Finally, while Coconut will try to compile newer Python syntax to an equivalent that every version of Python that the target includes has, the following constructs don't have one, and are errors that say which target they need without the specification of a target of at least `3` (or higher where given):

- the `nonlocal` keyword,
- names with characters in them that aren't ASCII (which are only an error on Python 2 targets, such as `--target 2` or `--target 2.7`; the universal target leaves them as they are, so code that uses them only runs on Python 3),
- a `del` of a variable that a function (or anything else with a scope of its own) in the same function uses,
- `exec` as the name of a variable, module, keyword argument, or data field, or of an attribute that's assigned to (though getting or calling one, as in `app.exec()`, works on every target),
- more than 255 parameters, or arguments that aren't positional (requires `--target 3.7`),
- `continue` in a `finally` block (requires `--target 3.8`), unless it's for a loop in the same block,
- `async` and `await` statements (requires a specific target; Coconut will attempt different [backports](#backports) based on the targeted version), and `async for` and `await` in comprehensions (requires `--target 3.6`, except that `await` in a list comprehension also works on `--target 2` and `2.7`; as on Python 3.11 and above, the comprehensions can be nested in ordinary ones),
- `except*` clauses (which are only an error on Python 2 targets, such as `--target 2` or `--target 2.7`), and
- `:=` assignment expressions (requires `--target 3.8`; parentheses are added where they're needed below Python 3.10, as in `xs[i := 1]`).

The built-in functions, and arguments of them, that Coconut makes available on Python versions that don't have them are:
- `aiter` and `anext` (added in Python 3.10), including `anext`'s default;
- the `stop_value` and `stop_exception` arguments of `iter` and `aiter` (Python 3.16), which make an iterator that gets each item by calling a function until it returns `stop_value` or raises `stop_exception`, as in `iter(queue.get_nowait, stop_exception=Empty)` or `queue.get_nowait |> iter$(stop_exception=Empty)` (for `iter`, this only works where `iter` itself is given them, as in a call or partial application of it, not where it's called through another name, such as after `f = iter`);
- `breakpoint` (Python 3.7) and `ascii` (Python 3);
- the `strict` argument of `zip` (Python 3.10) and `map` (Python 3.14);
- `start` as a keyword argument of `sum`, `base`, `exp`, and `mod` as keyword arguments of `pow`, inverses modulo something, as in `pow(38, -1, 97)`, `key=None` for `min` and `max`, and `reversed` of a `dict` or one of its views (Python 3.8);
- the `default` argument of `min` and `max` (Python 3.4); and
- on Python 2, the `flush` argument of `print`, the `encoding` and `errors` arguments of `bytes` (and objects with a `__bytes__` method), and Python 3's `round`, which gives an `int` unless it's given a number of digits, rounds halves to the closest even number, and calls `__round__`.

[`frozendict`](#frozendict) and [`sentinel`](#sentinel) (Python 3.15) are Coconut built-ins as well. Methods that later versions added to the built-in types, such as `str.removeprefix`, aren't backported, and neither are `closure` in `exec`, `opener` in `open`, or the arguments that later versions let `eval` and `exec` take as keywords.

Similarly, exception classes added in later Python versions are available on every Python version, as aliases of the class they subclass on Pythons that don't have them:
- on Python 2 and Python 3.2, `FileNotFoundError`, `PermissionError`, `TimeoutError`, and the other `OSError` subclasses added in Python 3.3 are `EnvironmentError` (and the `ConnectionError` subclasses are `ConnectionError`);
- before Python 3.5, `RecursionError` is `RuntimeError`;
- before Python 3.6, `ModuleNotFoundError` is `ImportError`;
- before Python 3.13, `PythonFinalizationError` is `RuntimeError`;
- before Python 3.15, `ImportCycleError` is `ImportError`; and
- so on, except for `StopAsyncIteration`, which is a new subclass of `Exception` before Python 3.5 (since aliasing `Exception` would make `except StopAsyncIteration` catch everything), and `ExceptionGroup` and `BaseExceptionGroup`, which are [backported](#backports) separately.

Since these aliases are their base classes, an `except` clause for one also catches other exceptions of its base class on Pythons that don't have it (on Python 2, `except FileNotFoundError` catches any `IOError` or `OSError`).

_Note: Coconut universalizes many magic methods, including making `__bool__` and [`__set_name__`](https://docs.python.org/3/reference/datamodel.html#object.__set_name__) work on any Python version._

_Note: below Python 3.5, Python evaluates the keyword arguments of a call before what's unpacked with a `*` in it, even if they come after it. Coconut doesn't change that, so there, `f(*xs(), last=y())` calls `y` first. Otherwise, Coconut evaluates and unpacks what's in a call or display with `*` or `**` in it in the same order as the newest Python does._

_Note: on Python 2, Coconut's `object` is a subclass of Python 2's `object` that gives classes inheriting from it Python 3's `__ne__` and `__bool__` (while `__next__` works in any class compiled with Coconut). Thus, on Python 2, `isinstance(x, object)` (and the class pattern `object()`) is only true for instances of classes that inherit from Coconut's `object`, not for built-in values like `5` or `"abc"`. To check for any object on every Python version, use `py_object` instead._

_Note: Coconut's string literals are unicode strings on Python 2, while the names of classes and functions have to be native strings there, so code that needs to run on Python 2 should wrap a name that it gives to `type` or assigns to `__name__` in `py_str`, as in `type(py_str("Name"), (Base,), {})`._

#### Backports

In addition to the newer Python features that Coconut can backport automatically itself to older Python versions, Coconut will also automatically compile code to make use of a variety of external backports as well. These backports are automatically installed with Coconut if needed and Coconut will automatically use them instead of the standard library if the standard library is not available. These backports are:
- [`typing`](https://pypi.org/project/typing/) for backporting [`typing`](https://docs.python.org/3/library/typing.html).
- [`typing_extensions`](https://pypi.org/project/typing-extensions/) for backporting individual `typing` objects.
- [`backports.functools-lru-cache`](https://pypi.org/project/backports.functools-lru-cache/) for backporting [`functools.lru_cache`](https://docs.python.org/3/library/functools.html#functools.lru_cache).
- [`exceptiongroup`](https://pypi.org/project/exceptiongroup/) for backporting [`ExceptionGroup` and `BaseExceptionGroup`](https://docs.python.org/3/library/exceptions.html#ExceptionGroup).
- [`dataclasses`](https://pypi.org/project/dataclasses/) for backporting [`dataclasses`](https://docs.python.org/3/library/dataclasses.html).
- [`aenum`](https://pypi.org/project/aenum) for backporting [`enum`](https://docs.python.org/3/library/enum.html).
- [`async_generator`](https://github.com/python-trio/async_generator) for backporting [`async` generators](https://peps.python.org/pep-0525/) and [`asynccontextmanager`](https://docs.python.org/3/library/contextlib.html#contextlib.asynccontextmanager).
- [`trollius`](https://pypi.org/project/trollius/) for backporting [`async`/`await`](https://docs.python.org/3/library/asyncio-task.html) and [`asyncio`](https://docs.python.org/3/library/asyncio.html) (only when running on Python 3.4 or below, since on Python 3.5 and above, `async` functions compiled for targets below `3.5` run as native coroutines).
- [`tstr`](https://github.com/ilotoki0804/tstr) for backporting [template strings (`t"..."`)](https://peps.python.org/pep-0750/) and [`string.templatelib`](https://docs.python.org/3/library/string.templatelib.html) on Python < 3.14 (`tstr` itself needs Python 3.10).
- [`futures`](https://pypi.org/project/futures/) for backporting [`concurrent.futures`](https://docs.python.org/3/library/concurrent.futures.html) on Python 2.

Coconut also installs [`anyio`](https://pypi.org/project/anyio/), which [`async_map`](#async_map) needs.

Compiled code only imports one of these packages once it uses something that needs it (except that, below Python 3.8, it always uses `typing` and `typing_extensions` if they're installed), so code that never does so runs just as well without it. If a package that's needed isn't installed, the `ImportError` says what needs it and how to install it, as in `template strings (t"...") need the tstr package below Python 3.14 (run 'pip install tstr' to fix)`. Without `exceptiongroup`, that only happens when an `ExceptionGroup` has to be created: until then, nothing can be one, so `except ExceptionGroup:` and `isinstance(err, ExceptionGroup)` just don't match.

As in Python, the `.expression` of each interpolation in a template string is the source of what's in it, without any whitespace or comments at the end, as in `t"{x+1}".interpolations[0].expression == "x+1"`. Where that uses anything Python doesn't have, it's the Python that Coconut compiles it to instead, as in `(x) + 1` or the like for `t"{x |> (.+1)}"`, so that `eval` can still evaluate it. That Python depends on the target and the version of Coconut, and can use names that start with `_coconut`. The exception is what doesn't compile to a single Python expression, such as anything with a [statement lambda](#statement-lambdas), a [`matches` test](#matches), or a [type expression](#type-expressions) in it, for which `.expression` is the Coconut source.

Note that, when [distributing compiled Coconut code](#publishing-a-library), if you use any of these packages, you'll need to make sure that the requisite package is included as a dependency.

#### Environment Variables

Coconut reads these environment variables when it starts. The ones that turn something on or off accept `true`/`false`, `yes`/`no`, `on`/`off`, and `1`/`0`.

- `COCONUT_HOME`: the directory where Coconut keeps the interpreter's history, the type stubs that `--mypy` and `--pyright` use, and what `--pyright` remembers between runs. Defaults to your home directory. If you type-check with different versions of Coconut at the same time, give each its own, since they'd otherwise replace each other's stubs.
- `COCONUT_HISTORY_FILE`: the file for the interpreter's history. Defaults to `.coconut_history` in `COCONUT_HOME`.
- `COCONUT_STYLE`: the default for [`--style`](#usage), the Pygments style that the interpreter highlights code with.
- `COCONUT_VI_MODE`: whether the interpreter uses vi mode by default, as with [`--vi-mode`](#usage).
- `COCONUT_USE_COLOR`: whether messages are colored. By default, they are when they're shown in a terminal, unless `PYTHON_COLORS`, `NO_COLOR`, or `FORCE_COLOR` says otherwise.
- `COCONUT_USE_CACHE_DIR`: whether [automatic compilation](#automatic-compilation) puts compiled files in `__coconut_cache__` directories (the default) or next to their source files.
- `COCONUT_XONSH_EXEC`: whether to compile `xonsh`'s scripts and rc files too (see [`xonsh` Support](#xonsh-support)).
- `COCONUT_INCREMENTAL_PARSING`: whether to parse files incrementally, which is off by default since it's usually slower (see [`use_incremental_parsing`](#use_incremental_parsing)).
- `COCONUT_LS_LOG`: a file for the [language server](#language-server) to log to, along with stderr.
- `COCONUT_PURE_PYTHON`: whether to use the pure-Python `pyparsing` even if the much faster [`cPyparsing`](https://github.com/evhub/cpyparsing) is installed. Off by default.


## Coconut API

```{contents}
---
local:
depth: 2
---
```

### `coconut.embed`

**coconut.embed**(_kernel_=`False`, _depth_=`0`, \*\*_kwargs_)

If _kernel_=`False` (default), embeds a Coconut Jupyter console initialized from the current local namespace. If _kernel_=`True`, launches a Coconut Jupyter kernel initialized from the local namespace that can then be attached to. The _depth_ indicates how many additional call frames to ignore. _kwargs_ are as in [IPython.embed](https://ipython.readthedocs.io/en/stable/api/generated/IPython.terminal.embed.html#IPython.terminal.embed.embed) or [IPython.embed_kernel](https://ipython.readthedocs.io/en/stable/api/generated/IPython.html#IPython.embed_kernel) based on _kernel_.

Recommended usage is as a debugging tool, where the code `from coconut import embed; embed()` can be inserted to launch an interactive Coconut shell initialized from that point. To step through code instead, see [Debugging](#debugging).

### Automatic Compilation

Automatic compilation lets you simply import Coconut files directly without having to go through a compilation step first. Automatic compilation can be enabled either by importing [`coconut.api`](#coconut-api) before you import anything else, or by running `coconut --site-install`.

Once automatic compilation is enabled, Coconut will check each of your imports to see if you are attempting to import a `.coco` file and, if so, automatically compile it for you. Note that, for Coconut to know what file you are trying to import, it will need to be accessible via `sys.path`, just like a normal import (and, just like a normal import, whichever comes first on `sys.path` is what gets imported, whether it's a Coconut or a Python module). If the file doesn't compile, importing it raises a `SyntaxError` that says where in the Coconut source the error is, just like importing a Python file with a syntax error in it (while the rest of the package that it's in can still be imported).

The modules of a package can be any mix of Coconut and Python files, which can import each other and use the package's data files as usual (other than with `importlib.resources.files` on Python 3.9, which only looks in `__coconut_cache__`).

If automatic compilation is enabled whenever Python starts (by running `coconut --site-install`), it also applies to `python -m`, such that `python -m my_package.my_module` will compile and run `my_package/my_module.coco`, along with anything it imports from `my_package` (including through relative imports). That makes it the recommended way to [run Coconut modules](#running-modules).

Coconut code that's installed as part of a package that also includes the Python it was compiled to (see [publishing a library](#publishing-a-library)) isn't compiled again. Importing it just imports that Python.

Automatic compilation always compiles with `--target sys --line-numbers --keep-lines` by default. On Python 3.4+, automatic compilation will use a `__coconut_cache__` directory to cache the compiled Python. Note that `__coconut_cache__` will always be removed from `__file__`, and, as with Python's `__pycache__`, nothing in it can be imported once its source is gone. A file that doesn't compile isn't compiled again until it (or the compilation options) changes. As with [`coconut-run`](#coconut-scripts), warnings about a module's code show up on stderr when it's compiled, but not when it's imported again without having changed.

If Coconut can't write to the directory that the source is in (e.g. since it's installed somewhere that's read-only), it will put the compiled Python in your own cache directory instead: `~/.cache/coconut/compiled` (or `$XDG_CACHE_HOME/coconut/compiled`) on Linux, `~/Library/Caches/coconut/compiled` on macOS, and `%LOCALAPPDATA%\coconut\compiled` on Windows. `__file__` is still the path next to the source. You can delete that directory at any time. Since Python runs the code in it, Coconut makes sure that only you can write to it, and for the same reason Coconut also uses it for code in a directory where anyone can create files, such as `/tmp`, if there's already a `__coconut_cache__` there that somebody else could have written to.

Processes that `multiprocessing` starts, with any start method, also use automatic compilation (with the same compilation options) if the process that starts them does.

Automatic compilation is always available in the Coconut interpreter or when using [`coconut-run`](#coconut-scripts). When using auto compilation through the Coconut interpreter, any compilation options passed in will also be used for auto compilation (so without a `--target`, it's `--target sys` there too). Additionally, the interpreter always allows importing from the current working directory, letting you easily compile and play around with a `.coco` file simply by running the Coconut interpreter and importing it.

If using the Coconut interpreter, a `reload` built-in is always provided to easily reload (and thus recompile) imported modules.

### Coconut Encoding

While automatic compilation is the preferred method for dynamically compiling Coconut files, as it caches the compiled code as a `.py` file to prevent recompilation, Coconut also supports a special
```coconut
# coding: coconut
```
declaration which can be added to `.py` files to have them treated as Coconut files instead. To use such a coding declaration, you'll need to either run `coconut --site-install` or `import coconut.api` at some point before you first attempt to import a file with a `# coding: coconut` declaration. Like automatic compilation, the Coconut encoding is always available from the Coconut interpreter. Compilation always uses the same parameters as in the [Coconut Jupyter kernel](#kernel).

### `coconut.api`

In addition to enabling automatic compilation, `coconut.api` can also be used to call the Coconut compiler from code instead of from the command line. See below for specifications of the different API functions.

_Deprecated: `coconut.convenience` is a deprecated alias for `coconut.api`._

#### `get_state`

**coconut.api.get\_state**(_state_=`True`)

Gets a state object which stores the current compilation parameters. State objects can be configured with [**setup**](#setup) or [**cmd**](#cmd) and then used in [**parse**](#parse) or other endpoints.

If _state_ is `True`, gets a new state object, whereas if _state_ is `False`, the global state object is returned.

#### `parse`

**coconut.api.parse**(_code_=`""`, _mode_=`"sys"`, _state_=`False`, _keep\_internal\_state_=`None`)

Likely the most useful of the API functions, `parse` takes Coconut code as input and outputs the equivalent compiled Python code. _mode_ is used to indicate the context for the parsing and _state_ is the state object storing the compilation parameters to use as obtained from [**get_state**](#get_state) (if `False`, uses the global state object). _keep\_internal\_state_ determines whether the state object will keep internal state (such as what [custom operators](#custom-operators) have been declared)—if `None`, internal state will be kept iff you are not using the global _state_.

If _code_ is not passed, `parse` will output just the given _mode_'s header, which can be executed to set up an execution environment in which future code can be parsed and executed without a header.

Each _mode_ has two components: what parser it uses, and what header it prepends. The parser determines what Coconut code is allowed as input, and the header determines how the compiled Python can be used. Possible values of _mode_ are:

- `"sys"`: (the default)
    + parser: file
        * The file parser can parse any Coconut code.
    + header: sys
        * This header imports [`coconut.__coconut__`](#coconutbuiltins) (the same module as `coconut.builtins`) to access the necessary Coconut objects.
- `"exec"`:
    + parser: file
    + header: exec
        * When passed to `exec` at the global level, this header will create all the necessary Coconut objects itself instead of importing them.
- `"file"`:
    + parser: file
    + header: file
        * This header is meant to be written to a `--standalone` file and should not be passed to `exec`.
- `"package"`:
    + parser: file
    + header: package
        * This header is meant to be written to a `--package` file and should not be passed to `exec`.
- `"block"`:
    + parser: file
    + header: none
        * No header is included, thus this can only be passed to `exec` if code with a header has already been executed at the global level.
- `"single"`:
    + parser: single
        * Can only parse one line of Coconut code.
    + header: none
- `"eval"`:
    + parser: eval
        * Can only parse a Coconut expression, not a statement.
    + header: none
- `"lenient"`:
    + parser: lenient
        * Can parse any Coconut code, allows leading whitespace, and has no trailing newline.
    + header: none
- `"xonsh"`:
    + parser: xonsh
        * Parses Coconut [`xonsh`](https://xon.sh) code for use in [Coconut's `xonsh` support](#xonsh-support).
    + header: none

##### Example

```coconut_python
from coconut.api import parse
exec(parse())
while True:
    exec(parse(input(), mode="block"))
```

#### `setup`

**coconut.api.setup**(_target_=`None`, _strict_=`False`, _minify_=`False`, _line\_numbers_=`True`, _keep\_lines_=`False`, _no\_tco_=`False`, _no\_wrap_=`False`, _pure_=`False`, _use\_mypy\_types_=`False`, *, _state_=`False`)

`setup` can be used to set up the given state object with the given compilation parameters, each corresponding to the command-line flag of the same name. _target_ should be either `None` for the default target or a string of any [allowable target](#allowable-targets).

If _state_ is `False`, the global state object is used.

#### `warm_up`

**coconut.api.warm_up**(_streamline_=`True`, _enable\_incremental\_mode_=`False`, *, _state_=`False`)

Can optionally be called to warm up the compiler and get it ready for parsing. Passing _streamline_ will cause the warm up to take longer but will substantially reduce parsing times (by default, this level of warm up is only done when the compiler encounters a large file). Passing _enable\_incremental\_mode_ will enable the compiler's incremental mode, where parsing some string, then later parsing a continuation of that string, reuses parts of the first parse (see [`use_incremental_parsing`](#use_incremental_parsing)).

#### `use_incremental_parsing`

**coconut.api.use_incremental_parsing**(_on_=`True`)

Turns the compiler's incremental parsing mode (see [`warm_up`](#warm_up)) on or off, returning whether it is now on (incremental parsing requires [`cPyparsing`](https://github.com/evhub/cpyparsing) on Python 3.8+). Incremental parsing reuses parts of the parses of previously compiled code when compiling a slightly modified version of it, but it uses several times as much memory, takes about twice as long to compile code for the first time, and usually doesn't make recompiling it after an edit any faster, so Coconut doesn't use it for files unless the `COCONUT_INCREMENTAL_PARSING` environment variable is set to `TRUE`, which makes it use incremental parsing for files under 40 KB. Turning it off clears its cache.

#### `collect_warnings`

**coconut.api.collect_warnings**(_strict\_errors_=`False`)

Context manager that, instead of showing the warnings issued while its block runs, collects them into the list it yields. Warnings from the compiler are instances of `CoconutSyntaxWarning`, which have the same [location attributes](#coconutexception) as `CoconutSyntaxError`. If _strict\_errors_, the errors that [`--strict`](#strict-mode) gives (instances of `CoconutStyleError`) are also collected instead of being raised, so code that has them still gets compiled. For example:
```coconut_python
from coconut.api import parse, collect_warnings
with collect_warnings() as warnings:
    parse("x = y")
for warning in warnings:
    print(warning.line, warning.col, warning.bare_message)
```

#### `format_code`

**coconut.api.format_code**(_code_, _line\_length_=`None`, _line\_ranges_=`None`)

Returns _code_ [formatted](#formatting) as `coconut --format` would format it, splitting lines that are _line\_length_ characters or longer (`90` if it's `None`, regardless of any [project configuration](#project-configuration)), and raising a `CoconutSyntaxError` if _code_ doesn't compile. For example:
```coconut_python
from coconut.api import format_code
assert format_code("xs|>map$(x=>x+1)") == "xs |> map$(x => x + 1)\n"
```

If _line\_ranges_ is given, as `(first, last)` pairs of line numbers (counting from 1), only the statements on those lines (and the blank lines before them) are formatted. Everything else is left exactly as it is, and the formatted statements keep their indentation so that they still line up with the code around them:
```coconut_python
assert format_code("x=1\ny=2\n", line_ranges=[(2, 2)]) == "x=1\ny = 2\n"
```

#### `cmd`

**coconut.api.cmd**(_args_=`None`, *, _argv_=`None`, _interact_=`False`, _default\_target_=`None`, _default\_jobs_=`None`, _state_=`False`)

Executes the given _args_ as if they were fed to `coconut` on the command-line, with the exception that unless _interact_ is true or `-i` is passed, the interpreter will not be started. Additionally, _argv_ can be used to pass in arguments as in `--argv` and _default\_target_ can be used to set the default `--target`.

Has the same effect of setting the command-line flags on the given _state_ object as `setup` (with the global `state` object used when _state_ is `False`).

#### `cmd_sys`

**coconut.api.cmd_sys**(_args_=`None`, *, _argv_=`None`, _interact_=`False`, _default\_target_=`"sys"`, _default\_jobs_=`"0"`, _state_=`False`)

Same as `coconut.api.cmd` but _default\_target_ is `"sys"` rather than `None` (universal) and _default\_jobs_=`"0"` rather than `None` (`"sys"`). Since `cmd_sys` defaults to not using `multiprocessing`, it is preferred whenever that might be a problem, e.g. [if you're not inside an `if __name__ == "__main__"` block on Windows](https://stackoverflow.com/questions/20360686/compulsory-usage-of-if-name-main-in-windows-while-using-multiprocessi).

#### `coconut_exec`

**coconut.api.coconut_exec**(_expression_, _globals_=`None`, _locals_=`None`, _state_=`False`, _keep\_internal\_state_=`None`)

Version of [`exec`](https://docs.python.org/3/library/functions.html#exec) which can execute Coconut code. Coconut's [built-ins](#built-ins) are added to _globals_, except for any names that are already in it, which take precedence over them.

#### `coconut_eval`

**coconut.api.coconut_eval**(_expression_, _globals_=`None`, _locals_=`None`, _state_=`False`, _keep\_internal\_state_=`None`)

Version of [`eval`](https://docs.python.org/3/library/functions.html#eval) which can evaluate Coconut code, with _globals_ as in [`coconut_exec`](#coconut_exec).

#### `auto_compilation`

**coconut.api.auto_compilation**(_on_=`True`, _args_=`None`, _use\_cache\_dir_=`None`)

Turns [automatic compilation](#automatic-compilation) on or off. This function is called automatically when `coconut.api` is imported.

If _args_ is passed, it will set the Coconut command-line arguments to use for automatic compilation. Arguments will be processed the same way as with [`coconut-run`](#coconut-scripts) such that `--target sys --keep-lines` will be set by default, and only errors and warnings about the code being compiled will be shown (or just errors with `--quiet`). On Python 2 and PyPy below 3.10, where it could wait forever for the import that started it, `--jobs` is ignored.

If _use\_cache\_dir_ is passed, it will turn on or off the usage of a `__coconut_cache__` directory (or [your own cache directory](#automatic-compilation) if it can't write there) to put compile files in rather than compiling them in-place. Note that `__coconut_cache__` will always be removed from `__file__`.

#### `use_coconut_breakpoint`

**coconut.api.use_coconut_breakpoint**(_on_=`True`)

Switches the [`breakpoint` built-in](https://peps.python.org/pep-0553/) which Coconut makes universally available to use [`coconut.embed`](#coconutembed) instead of [`pdb.set_trace`](https://docs.python.org/3/library/pdb.html#pdb.set_trace) (or undoes that switch if `on=False`). This function is called automatically when `coconut.api` is imported, unless something else, such as a [debugger](#debugging), has already changed what `breakpoint` does.

#### `use_coconut_tracebacks`

**coconut.api.use_coconut_tracebacks**(_on_=`True`)

Makes tracebacks show, under each line of compiled Coconut code in them, where in the Coconut source it came from, and why the pattern didn't match under each [`MatchError`](#matcherror) (or undoes that if `on=False`), as described in [Tracebacks](#tracebacks). This works by patching the [`traceback`](https://docs.python.org/3/library/traceback.html) module and how the [`warnings`](https://docs.python.org/3/library/warnings.html) module formats warnings, and below Python 3.13 also `sys.excepthook` and `threading.excepthook` if nothing else has replaced them. This function is called automatically when `coconut.api` is imported.

#### `find_packages` and `find_and_compile_packages`

**coconut.api.find_packages**(_where_=`"."`, _exclude_=`()`, _include_=`("*",)`)

**coconut.api.find_and_compile_packages**(_where_=`"."`, _exclude_=`()`, _include_=`("*",)`)

Both functions behave identically to [`setuptools.find_packages`](https://setuptools.pypa.io/en/latest/userguide/quickstart.html#package-discovery), except that they find Coconut packages rather than Python packages. `find_and_compile_packages` additionally compiles any Coconut packages that it finds in-place.

These functions are for use in a `setup.py`. Using [`coconut.build_meta`](#coconutbuild_meta) as the project's build backend instead is recommended, including for projects with a `setup.py` (where `packages` can then be `setuptools.find_packages()`), since it also finds Coconut code in Python packages and Python packages inside of Coconut ones.

`find_and_compile_packages` compiles for the Python that it's running on unless the project [configures](#project-configuration) a `target`, so to publish what it compiles, set `target` to the oldest Python that the project supports.

Note that if you want to use either of these functions in your `setup.py`, you'll need to include `coconut` as a [build-time dependency in your `pyproject.toml`](https://pip.pypa.io/en/stable/reference/build-system/#build-time-dependencies). If you want `setuptools` to package your Coconut files, you'll also need to add `global-include *.coco` to your [`MANIFEST.in`](https://setuptools.pypa.io/en/latest/userguide/miscellaneous.html) and [pass `include_package_data=True` to `setuptools.setup`](https://setuptools.pypa.io/en/latest/userguide/datafiles.html).

##### Example

```coconut_python
# if you put this in your setup.py, your Coconut package will be compiled in-place whenever it is installed

from setuptools import setup
from coconut.api import find_and_compile_packages

setup(
    name=...,
    version=...,
    packages=find_and_compile_packages(),
)
```

#### `version`

**coconut.api.version**(**[**_which_**]**)

Retrieves a string containing information about the Coconut version. The optional argument _which_ is the type of version information desired. Possible values of _which_ are:

- `"num"`: the numerical version (the default)
- `"name"`: the version codename
- `"spec"`: the numerical version with the codename attached
- `"tag"`: the version tag used in GitHub and documentation URLs
- `"-v"`: the full string printed by `coconut -v`

#### `CoconutException`

If an error is encountered in an API function, a `CoconutException` instance may be raised. `coconut.api.CoconutException` is provided to allow catching such errors.

Errors in the code being compiled raise a `CoconutSyntaxError` (a subclass of `CoconutException`, importable from `coconut.exceptions`), which has the following attributes describing where in the compiled source the error is:
- `line`, `col`: the 0-based line and column of the start of the error,
- `end_line`, `end_col`: the 0-based line and column of the end of the error,
- `location`: all four of the above, as a tuple `(line, col, end_line, end_col)`,
- `bare_message`: the error message, without the line number and source snippet that `str(err)` includes,
- `other_errors`: a tuple of the rest of the [syntax errors](#syntax-errors) and [`--strict`](#strict-mode) errors in the code, in the order that they come in, since only one error is raised, which is the first one that Coconut finds, or, if there is one, the first syntax error that it finds (tracebacks also show them on Python 3.11+), and
- `suggestion`: if the error suggests replacing something, as in `use 'elif' instead of 'elsif'`, the replacement as a tuple `(old, new)` of the text `old` at or near the error (as a whole word or operator) and the text `new` to replace it with (e.g. `("elsif", "elif")`), or else `None`.

The location attributes are `None` if the location is unknown. Warnings (`CoconutSyntaxWarning`, a subclass of `CoconutSyntaxError`, as collected by [`collect_warnings`](#collect_warnings)) have the same attributes.

### `coconut.build_meta`

`coconut.build_meta` is a [build backend](https://peps.python.org/pep-0517/) for packaging Coconut projects (see [publishing a library](#publishing-a-library) for an example of a whole project): it compiles the project's Coconut code and then builds the project with [setuptools](https://setuptools.pypa.io/en/latest/build_meta.html), exactly as setuptools' own `setuptools.build_meta` backend would. To use it, put this in your `pyproject.toml`:
```toml
[build-system]
requires = ["setuptools>=61", "coconut"]
build-backend = "coconut.build_meta"

[project]
name = "my-project"
version = "0.1.0"
```

Then building the project (as `pip install .` and `python -m build` do) first compiles your Coconut code and then builds the project with `setuptools.build_meta`, which finds the compiled packages and modules (as given in the project's `setup.py`, if it has one, or [configured in `[tool.setuptools]`](https://setuptools.pypa.io/en/latest/userguide/pyproject_config.html), or else by [automatic discovery](https://setuptools.pypa.io/en/latest/userguide/package_discovery.html#automatic-discovery)) the same way it finds any others.

- **What's compiled** is all the Coconut code in the packages that are directly in the project's folder or in its `src` folder, and each Coconut file that's directly in one of those folders. Packages can have an `__init__.coco` or an `__init__.py`, and in `src`, can also be [namespace packages](https://packaging.python.org/en/latest/guides/packaging-namespace-packages/), which don't have either. In the project's folder, folders that setuptools doesn't look for packages in, such as `tests`, are only compiled if they have an `__init__.coco`. If `[tool.setuptools]` lists packages, or says to look for them somewhere else, those are compiled too. The compiled code goes next to its source. As with the `coconut` command, files whose source and compilation options haven't changed since they were last compiled aren't compiled again.
- **How it's compiled** is up to the project's [`[tool.coconut]` configuration](#project-configuration). The target is `universal` unless that sets a different `target`.
- **What it warns about** is compiled code whose Coconut source doesn't exist anymore (which would otherwise still be published after its source was renamed or deleted), not finding any Coconut code to compile in a project that has some, and a `target` that's newer than the oldest Python that the project's `requires-python` allows.
- **What the built package needs.** Since packages are compiled in [package mode](#usage), each one gets its own `__coconut__.py` header, so the built package doesn't need Coconut to be installed to run (though, as with any compiled Coconut code, it does need any [backports](#backports) it uses).

Source distributions include both the compiled code and all of the project's Coconut code (including tests, but not what's in hidden folders or virtual environments, or what running your code leaves in `__coconut_cache__`), and building a wheel from one only compiles it again if that's done with a different version of Coconut. Wheels only include the compiled code. To change either, use your project's [`MANIFEST.in`](https://setuptools.pypa.io/en/latest/userguide/miscellaneous.html), as with any other files: `global-exclude *.coco` leaves the Coconut code out of source distributions too, and `global-include *.coco` adds it to wheels too. Editable installs (`pip install -e .`) compile the code when they're installed, so after editing it, recompile it (e.g. with `coconut src/my_package`, or `coconut src/my_package --watch` to recompile it whenever it changes) to see the changes.

### `coconut.builtins`

It is sometimes useful to be able to access Coconut built-ins from pure Python. To accomplish this, Coconut provides `coconut.builtins`, which behaves exactly like the `__coconut__.py` header file included when Coconut is compiled in package mode.

All Coconut built-ins are accessible from `coconut.builtins`. The recommended way to import them is to use `from coconut.builtins import` and import whatever built-ins you'll be using. Type checkers see their full types.

`coconut.builtins` is an alias for `coconut.__coconut__`, its original name, which still works: both names refer to the same module.

##### Example

```coconut_python
from coconut.builtins import process_map
```

### `coconut.doctest`

[Doctests](https://docs.python.org/3/library/doctest.html) in Coconut code can be written in Coconut. Python's own `doctest` would run their examples as Python, so instead, run them with `coconut.doctest`, which works the same way as `doctest` but compiles each example as Coconut first (as if it had been typed into the [Coconut interpreter](#usage), such that e.g. a [custom operator](#custom-operators) declared in one example can be used in the examples after it in the same docstring, along with those that the module defines or imports).

`coconut.doctest` provides the same functions as `doctest` for running doctests: `testmod`, `testfile`, `DocTestSuite`, and `DocFileSuite` (for running doctests with `unittest`, e.g. through a [`load_tests` function](https://docs.python.org/3/library/unittest.html#load-tests-protocol)), along with the `DocTestParser` and `DocTestFinder` they use. They can be used on modules compiled from Coconut whether they were compiled in package mode or not (in which case they skip the doctests of the Coconut built-ins that each such module defines), and the examples always have access to all of Coconut's built-ins.

From the command line, `python -m coconut.doctest [-v] <files>` runs the doctests in the given files, like `python -m doctest`: it imports `.coco` and `.py` files as modules (compiling `.coco` files with [automatic compilation](#automatic-compilation)) and runs their doctests, and runs any other file as a doctest file. Files in a package are imported as part of it, so that their relative imports work. To run them with `pytest`, use the [`pytest` plugin](#pytest-support).

##### Example

**Coconut:**
```coconut
def double(x):
    """Double x.

    >>> 3 |> double
    6
    >>> range(3) |> map$(double) |> list
    [0, 2, 4]
    """
    return x * 2

if __name__ == "__main__":
    from coconut.doctest import testmod
    testmod()
```

**Python:**
_Can't be done without compiling each example as Coconut._
