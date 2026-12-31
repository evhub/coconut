#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Coconut documentation for built-ins, keywords, and operators (generated from Coconut's DOCS.md).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import json
import keyword
import os
import re

_DOCS = None
DOCS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "docs.json")

# Coconut keywords beyond Python's (soft keywords are only keywords in certain positions)
COCONUT_KEYWORDS = (
    "data", "union", "match", "matches", "case", "cases", "where", "addpattern", "copyclosure", "recursive", "operator", "then",
    "async", "await", "type", "λ",
)

# operator keys that are too ambiguous to explain on hover
UNHOVERABLE = {".", "`", "\\(", "(|", "|)", "?(", "?[", "def =", "if then else"}

OPERATOR_CHARS = set("|<>*?.$:=&-`\\[(")

# how much to show of an entry's description when it's one of several search results, and of its example when it gets cut off
MAX_RESULT_CHARS = 2500
MAX_EXAMPLE_LINES = 16


def all_docs():
    global _DOCS
    if _DOCS is None:
        try:
            with open(DOCS_PATH, encoding="utf-8") as f:
                _DOCS = json.load(f)
        except Exception:
            _DOCS = {}
    return _DOCS


def lookup(name):
    """Get the documentation entry for a name/operator, or None."""
    return all_docs().get(name)


def search(query, limit=10):
    """Search documentation entries by key and title (used by the CLI/MCP 'docs' tools)."""
    query_l = query.lower().strip()
    docs = all_docs()
    if query in docs:
        return [(query, docs[query])]
    if query_l in docs:
        return [(query_l, docs[query_l])]
    results = []
    seen_titles = set()
    for key, entry in sorted(docs.items(), key=lambda kv: (len(kv[0]), kv[0])):
        hay = (key + " " + entry["title"]).lower()
        if query_l in hay and entry["title"] not in seen_titles:
            seen_titles.add(entry["title"])
            results.append((key, entry))
    # (if nothing mentions the whole query, then what mentions all of the words in it)
    for phrases in ([query_l], [w for w in re.split(r"\W+", query_l) if w]):
        if results or not phrases:
            break
        # (a short one, like the 'd' in 'd-strings', is only looked for as a word of its own)
        phrase_res = [re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)" if len(phrase) < 3 else re.escape(phrase), re.U) for phrase in phrases]
        found = []
        for key, entry in sorted(docs.items()):
            # (without the backslashes in e.g. max\_workers)
            hay = (key + " " + entry["title"] + " " + entry["description"]).lower().replace("\\", "")
            # (the more an entry mentions the word that it mentions the least, the more it's about what's being searched for)
            mentions = min(len(phrase_re.findall(hay)) for phrase_re in phrase_res)
            if mentions and entry["title"] not in seen_titles:
                seen_titles.add(entry["title"])
                found.append((-mentions, key, entry))
        results = [(key, entry) for _, key, entry in sorted(found, key=lambda result: result[:2])]
    return results[:limit]


def signature(entry):
    """A plain signature like 'fmap(func, obj)' from an entry's '**fmap**(_func_, _obj_)' line."""
    m = re.match(r"^\*\*([\w.]+)\*\*\((.*)\)\s*$", entry["description"].split("\n", 1)[0])
    if not m:
        return None
    args = m.group(2).replace("\\", "").replace("`", "")
    args = re.sub(r"(?<!\w)_|_(?!\w)", "", args)
    return m.group(1) + "(" + args + ")"


def format_entry(entry, include_example=True, max_chars=None, cut_note="..."):
    """Render a documentation entry as Markdown, cutting off long descriptions and examples if max_chars is given."""
    description, example = entry["description"], entry.get("example")
    if max_chars is not None and len(description) > max_chars:
        cut = description.rfind("\n\n", 0, max_chars)
        description = description[:cut if cut > 0 else max_chars].rstrip()
        # (don't leave a code block open or end with a heading)
        if description.count("```") % 2:
            description += "\n```"
        description = re.sub(r"\n+#+ [^\n]*$", "", description) + "\n\n" + cut_note
    if max_chars is not None and example and example.count("\n") >= MAX_EXAMPLE_LINES:
        example_lines = example.split("\n")[:MAX_EXAMPLE_LINES]
        if "" in example_lines:
            example_lines = example_lines[:len(example_lines) - example_lines[::-1].index("")]
        example = "\n".join(example_lines + ["..."])
    parts = ["**Coconut: " + entry["title"] + "**", "", description]
    if include_example and example:
        parts += ["", "Example:", "```coconut", example, "```"]
    parts += ["", "[Coconut documentation](" + entry["url"] + ")"]
    return "\n".join(parts)


def format_results(results, max_results=3):
    """Render the results of a search as Markdown, with everything there is to show if there's only one."""
    if len(results) == 1:
        return format_entry(results[0][1])
    return "\n\n========\n\n".join(
        format_entry(entry, max_chars=MAX_RESULT_CHARS, cut_note='... (look up "' + key + '" to see the rest)')
        for key, entry in results[:max_results]
    )


def operator_at(line, col):
    """Find a documented operator spanning col in line; returns (key, start, end) or None."""
    best = None
    for key in all_docs():
        if key in UNHOVERABLE or not key or not all(c in OPERATOR_CHARS for c in key):
            continue
        start = max(0, col - len(key) + 1)
        while True:
            idx = line.find(key, start, col + len(key))
            if idx < 0 or idx > col:
                break
            if idx <= col < idx + len(key) or (idx + len(key) == col and col > 0):
                if best is None or len(key) > len(best[0]):
                    best = (key, idx, idx + len(key))
            start = idx + 1
    return best


# what's left of the rest of a line once strings, comments, and then brackets (from the innermost out) are removed
#  (a backslash is only ever the start of an escape, so that no part of a line can be matched more than one way,
#  which made lines like "\a\a\a... take exponentially long)
line_string_re = re.compile(r"""(['"])(?:\\.|(?!\1)[^\\\n])*\1""")
line_brackets_re = re.compile(r"\([^()\[\]{}]*\)|\[[^()\[\]{}]*\]|\{[^()\[\]{}]*\}")
# the '=' between the pattern (and guard) of a match expression's case and its result, as in 'case <pattern> = <result>'
case_result_equals_re = re.compile(r"(?<![=!<>:])=(?![=>])")


def is_match_expr_case(rest):
    """Whether rest, the rest of a line after a 'case' at its start, is the rest of a match expression's case, as in
    'case <pattern> = <result>', rather than of a match statement's or a 'case def' case (as in 'case(<patterns>) =')."""
    if rest.startswith("("):
        return False
    rest = line_string_re.sub("", rest).split("#", 1)[0]
    stripped = None
    while stripped != rest:
        stripped, rest = rest, line_brackets_re.sub("", rest)
    return bool(case_result_equals_re.search(rest))


# what's after a 'type' (that isn't at the start of a line) when it starts a type expression rather than being the built-in,
#  which it always is where what's after it could come after any other name
type_expr_rest_re = re.compile(
    r"\s*(?:\([^()]*\)\s*->|\([^()]*;[^()]*\)|['\"]|(?!(?:"
    + "|".join(kwd for kwd in keyword.kwlist + ["matches", "then", "where"] if kwd not in ("None", "True", "False", "async"))
    + r")\b)[^\W\d])"
)


def keyword_entry(line, start, end):
    """If the word at line[start:end] is used as a Coconut keyword here, return its docs key."""
    word = line[start:end]
    before = line[:start].strip()
    after = line[end:]
    next_word = re.match(r"\s*(\w+)", after)
    next_word = next_word.group(1) if next_word else None
    docs = all_docs()
    statement_start = before == "" or before.endswith(":") or re.match(r"^(@.*|async|match|case|addpattern|copyclosure|recursive)$", before)
    if word in ("match", "case", "addpattern", "copyclosure", "recursive", "yield") and next_word == "def":
        return word + " def"
    if word == "def":
        prev = re.search(r"(\w+)\s*$", before)
        if prev and (prev.group(1) + " def") in docs:
            return prev.group(1) + " def"
        return None
    if word == "match" and next_word in ("for", "data"):
        return "match " + next_word
    # (x = match y:, return match y:, def f(x) = match y:)
    if word == "match" and re.search(r"(?:(?:^|[\w\s)\]])=|\breturn)$", before) and after.strip().endswith(":"):
        return "match expression"
    if word == "case" and next_word == "data" and before == "":
        return "case data"
    if word == "data" and line[:start].strip() == "case":
        return "case data"
    # (case <pattern> = <result>)
    if word == "case" and before == "" and is_match_expr_case(after):
        return "match expression"
    if word in ("match", "case") and statement_start:
        return word
    if word == "data" and statement_start and next_word:
        return "data"
    if word == "union" and statement_start and next_word:
        return "union"
    # (a with: block without anything to enter is the with: block of a union)
    if word == "with" and before == "" and re.match(r"\s*:\s*(?:#.*)?$", after):
        return "union"
    if word == "where" and after.strip() == ":":
        return "where"
    if word == "operator" and before == "":
        return "operator"
    if word == "type" and before and not before.endswith(".") and (re.search(r"(?:[(=,]|\breturn)\s*:$", line[:start]) or type_expr_rest_re.match(after)):
        return "type"
    return None


def is_keyword(word):
    return keyword.iskeyword(word) or word in COCONUT_KEYWORDS
