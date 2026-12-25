---
name: coconut
description: Write, read, debug, and verify code in Coconut, the functional superset of Python that compiles to Python (.coco files).
when_to_use: Use when creating or editing .coco/.coc/.coconut files, when a project uses the Coconut compiler, or when asked about Coconut syntax.
---

# Coconut

Before writing or changing Coconut code, run `coconut --ai-docs` and read its output: it's Coconut's own guide to writing idiomatic Coconut, kept up to date with the installed version (online at https://coconut.readthedocs.io/en/latest/llms.txt). Follow it, including its "Style standard" and "Common pitfalls" sections.

Write code that passes `--strict`, in the functional style the guide describes. `--pure` (no reassignment or mutation) is optional: hold code to it when the project enables it (e.g. `pure = true` under `[tool.coconut]` in `pyproject.toml`) or the user asks. Fix what these checks report by restructuring the code, not by adding `# NOQA`.

To check your work:
- The Coconut language server reports errors and warnings, including `--strict` style warnings, after each edit to a `.coco` file.
- Use the `coconut_check` MCP tool with `strict` set, or run `python -m coconut.lsp check --strict <files or dirs>`, to check files, notebooks, or a whole project (add `pure`/`--pure` if the project uses it, and `pyright`/`--pyright` to type check, if Pyright is installed, or `mypy`/`--mypy` for MyPy).
- Use `coconut_compile` (or `python -m coconut.lsp compile <file>`) to see the Python a construct compiles to, and `coconut_docs` (or `python -m coconut.lsp docs <name>`) to look up a built-in, keyword, or operator such as `fmap`, `match`, or `|>`.
- After adding a variant to a `union` (or a member to an enum), use `coconut_missing_cases` (or `python -m coconut.lsp missing-cases <files or dirs>`) to find the matches that don't handle it, with the cases to add.
- To format Coconut files, use `coconut_format` (or `python -m coconut.formatter <files or dirs>`); never run Python formatters like Black on `.coco` files. Only format files the user wants formatted, e.g. ones you wrote, or when the project's other files are already formatted.
- Always edit `.coco` source files, never the `.py` files compiled from them.
