# Coconut FAQ

## Frequently Asked Questions

```{contents}
---
local:
---
```

### Can I use Python modules from Coconut and Coconut modules from Python?

Yes and yes! Coconut compiles to Python, so Coconut modules are accessible from Python and Python modules are accessible from Coconut, including the entire Python standard library. See the tutorial's section on [using Coconut in a project](./HELP.md#using-coconut-in-a-project) for how to set that up.

### Do people who use my code need to have Coconut installed?

No. The compiled code is ordinary Python that comes with everything it needs from Coconut, either in the file itself or, for a package, in the `__coconut__.py` file that Coconut puts in it. Only code that uses newer Python features on older Python versions needs anything else, namely the [backports](./DOCS.md#backports) for them.

### Do my editor and my other Python tools work with Coconut?

Yes. There are Coconut [plugins or a language server](./DOCS.md#language-server) for most editors, with errors as you type, completions, and go to definition. Coconut also works with [Pyright and MyPy](./DOCS.md#type-checking), [pytest](./DOCS.md#pytest-support), [`coverage.py`](./DOCS.md#coverage-support), and [Jupyter](./DOCS.md#ipythonjupyter-support), and comes with a [formatter](./DOCS.md#formatting) and a [debugger](./DOCS.md#debugging).

### What versions of Python does Coconut support?

Coconut supports Python 2.6, 2.7, and every version from 3.2 on. In fact, by default, Coconut code is compiled to run the same on every one of those versions! See [compatible Python versions](./DOCS.md#compatible-python-versions) for more information.

### Can Coconut be used to convert Python from one version to another?

Yes! But only in the backporting direction: Coconut can turn Python 3 code into code that runs on any supported Python version (2.6, 2.7, and 3.2 on), but it can't turn Python 2 code into Python 3 code. That covers Python 3's syntax, its built-ins, and its imports of standard library modules that were renamed.

There are a couple of caveats to this, however: Coconut can't make your third-party packages work on other versions, and some constructs require a particular `--target` (for a full list, see [compatible Python versions](./DOCS.md#compatible-python-versions)).

### How do I release a Coconut package on PyPI?

The same way as a Python package, with an extra compilation step. The documentation on [publishing a library](./DOCS.md#publishing-a-library) goes through how, using [`coconut.build_meta`](./DOCS.md#coconutbuild_meta) as the build backend in your `pyproject.toml`, which compiles your Coconut code whenever the package is built. You can also run `coconut` on the source code yourself, and then build and upload the compiled code as you would any other Python. Either way, the people who install your package don't need Coconut. You can mix Python and Coconut code, since the compiler only touches `.coco` files. For an example of a PyPI package written in Coconut, including a [Makefile with the exact compiler commands being used](https://github.com/evhub/bbopt/blob/master/Makefile), check out [bbopt](https://github.com/evhub/bbopt).

### I saw that Coconut was recently updated. Where is the change log?

Information on every Coconut release is chronicled on the [GitHub releases page](https://github.com/evhub/coconut/releases). There you can find all of the new features and breaking changes introduced in each release.

### Does Coconut support static type checking?

Yes! You can use the [newest](https://peps.python.org/pep-0695/) [type annotation syntax](https://peps.python.org/pep-0484/), along with Coconut's own [shorter syntax for types](./DOCS.md#enhanced-type-annotation), whatever Python version you compile for (where the `--target` doesn't support annotations, they become type comments). All of Coconut's built-ins have precise types.

To [type check](./DOCS.md#type-checking) your code, pass `--pyright` to run [Pyright](./DOCS.md#pyright-integration) (the recommended type checker) or `--mypy` to run [MyPy](./DOCS.md#mypy-integration). Errors are reported at the lines of your Coconut code.

### Help! I tried to write a recursive generator and my Python segfaulted!

No problem—just use Coconut's [`recursive_generator`](./DOCS.md#recursive_generator) decorator and you should be fine. This is a [known Python issue](https://bugs.python.org/issue14010) but `recursive_generator` will fix it for you.

### How do I split an expression across multiple lines in Coconut?

Since Coconut syntax is a superset of Python 3 syntax, Coconut supports the same line continuation syntax as Python. That means both backslash line continuation and implied line continuation inside of parentheses, brackets, or braces will all work. Parenthetical continuation is the recommended method, and Coconut even supports an [enhanced version of it](./DOCS.md#enhanced-parenthetical-continuation).

### I want to use Coconut in a production environment; how do I achieve maximum performance?

There are two simple things that you can do to make the compiled code faster:
- Compile with a [`--target`](./DOCS.md#allowable-targets) for the version of Python that you'll run your code on, which lets Coconut optimize the compiled code for that version.
- Compile with `--no-tco`, which turns off [tail call optimization](./DOCS.md#tail-call-optimization). It's what keeps functions that call each other from running out of stack space, but it makes each tail call slower, so code that makes a lot of them is often much faster without it. A function that's just tail recursive (one that calls itself) is still turned into a loop.

To make compiling faster, make sure that you're using [`cPyparsing`](https://github.com/evhub/cpyparsing), which `coconut --version` tells you. Installing Coconut also installs it wherever it's supported.

### How do I use a runtime type checker like [`beartype`](https://pypi.org/project/beartype) when Coconut seems to compile all my type annotations to strings/comments?

First, to get actual type annotations rather than type comments, compile with a `--target` that supports the sorts of type annotations you'll be using (`--target 3.6` or above supports all of them). Second, Coconut [evaluates annotations lazily](./DOCS.md#enhanced-type-annotation), as Python 3.14 does, so anything that reads `__annotations__` after a function or class has been defined (e.g. `typing.get_type_hints`) gets the evaluated annotations. Decorators that look at annotations while they're decorating (as `beartype` does) see the annotations as strings, as they would with `from __future__ import annotations`, which most runtime type checkers (including `beartype`) support. If yours doesn't, pass `--no-wrap-types`, which makes Coconut evaluate annotations eagerly when they're defined.

### When I try to use Coconut on the command line, I get weird unprintable characters and numbers; how do I get rid of them?

You're probably seeing color codes while using a terminal that doesn't support them (e.g. Windows `cmd`). Try setting the `COCONUT_USE_COLOR` environment variable to `FALSE` to get rid of them.

### How will I be able to debug my Python if I'm not the one writing it?

You debug your Coconut, not the Python that it compiles to:
- [Tracebacks](./DOCS.md#tracebacks) show, under each line of compiled code, where in your Coconut source it came from and that line of Coconut. That works whenever Coconut is in use, such as when you run code with the `coconut` command, use [automatic compilation](./DOCS.md#automatic-compilation), or have run `coconut --site-install`.
- `python -m coconut.debugger file.coco` runs your code in Python's [debugger](./DOCS.md#debugging), `pdb`, but by the lines of your Coconut source.
- If you do look at the compiled code, every line of it ends in a comment giving the line of the source that it came from (unless you pass `--no-line-numbers`). To also put the source line itself in the comment, pass `--keep-lines` or `-k`.

### If I'm already perfectly happy with Python, why should I learn Coconut?

You're exactly the person Coconut was built for! Everything you know still works, since all valid Python is valid Coconut, so you can start with your existing code and use what Coconut adds wherever it helps:
- **Pipelines** read in the order that things happen in, as in `users |> filter$(.active) |> map$(.name) |> sorted`, where Python would nest the calls inside out.
- **[`union`s](./DOCS.md#union) and [`case def`s](./DOCS.md#case-functions)** let you say what kinds of values there are and what to do with each of them, and your type checker tells you about the ones that you forgot.
- **[Tail recursion](./DOCS.md#tail-call-optimization)** compiles to a loop, so it never hits the recursion limit.
- **[New Python syntax](./DOCS.md#compatible-python-versions)** works on old Python versions.

If you've ever used a functional programming language before, you'll know that functional code is often much simpler, cleaner, and more readable (but not always, which is why Coconut isn't purely functional). Python is a wonderful imperative language, but it wasn't designed for modern functional programming, and Coconut makes up for that.

### I don't like functional programming, should I still learn Coconut?

Definitely! A lot of what Coconut adds is useful in any style of programming, such as [pattern matching](./DOCS.md#match), [destructuring assignment](./DOCS.md#destructuring-assignment), [`None`-aware operators](./DOCS.md#none-coalescing), and compiling Python 3 code into universal Python code that runs the same on _any version_. That being said, I'd highly recommend you give functional programming a shot, and since Coconut isn't purely functional, it's a great introduction to the functional style.

### I don't know functional programming, should I still learn Coconut?

Yes, absolutely! Coconut's [tutorial](./HELP.md) assumes no prior knowledge of functional programming, only Python. And since all valid Python is valid Coconut, you can try out a functional style of programming one piece at a time, without having to abandon all the Python you already know and love.

### I don't know Python very well, should I still learn Coconut?

Maybe. If you know the very basics of Python, and are also very familiar with functional programming, then definitely: Coconut will let you use all your favorite tools of functional programming while you make your way through learning Python. If you're not very familiar with either, then you're better off going through a Python tutorial before you try learning Coconut.

### Why isn't Coconut purely functional?

The short answer is that Python isn't purely functional, and all valid Python is valid Coconut. The long answer is that different problems demand different approaches. Coconut is built to be _useful_, and that means not imposing constraints about what style the programmer is allowed to use. That being said, if you do want to write your code purely functionally, [`--pure` mode](./DOCS.md#pure-mode) will check that you do.

### Won't a transpiled language like Coconut be bad for the Python community?

I certainly hope not! Unlike most transpiled languages, all valid Python is valid Coconut. Coconut's goal isn't to replace Python, but to _extend_ it. Someone who learns Coconut won't have a harder time learning Python: they'll _already know_ Python, and the newest version of it. And since Coconut works together with Python and uses all the same libraries, it can't split the Python community, because the Coconut community _is_ the Python community.

### I want to contribute to Coconut, how do I get started?

That's great! Coconut is completely open-source, and new contributors are always welcome. Check out Coconut's [contributing guidelines](./CONTRIBUTING.md) for more information.

### Why the name Coconut?

![](https://i.imgur.com/PoFot.jpg)

If you don't get the reference, the image above is from [Monty Python and the Holy Grail](https://en.wikipedia.org/wiki/Monty_Python_and_the_Holy_Grail), in which the Knights of the Round Table bang Coconuts together to mimic the sound of riding a horse. The name was chosen to reference the fact that [Python is named after Monty Python](https://www.python.org/doc/essays/foreword/) as well.

### Who developed Coconut?

[Evan Hubinger](https://github.com/evhub) is an [AI safety research scientist](https://www.alignmentforum.org/users/evhub) at [Anthropic](https://www.anthropic.com/). He can be reached by asking a question on [Coconut's Gitter chat room](https://gitter.im/evhub/coconut), through email at <evanjhub@gmail.com>, or on [LinkedIn](https://www.linkedin.com/in/ehubinger).
