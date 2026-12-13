#!/usr/bin/env python3
"""check-skill.py - a no-LLM lint for agent skills and docs, with a two-way baseline ratchet.

Run it as `python3 -I check-skill.py [--root DIR] [--staged | --range A..B | --all]
[--update-baseline] [--all-findings] [--json]`. Standard library only, Python 3.9 or later.

Exit codes: 0 pass, 1 a (file, rule) count differs from the baseline, 2 a usage or config error.
The check never writes in any mode except `--update-baseline`. That mode rewrites `.check-skill.json`:
it keeps every other key, replaces the `baseline` key, and writes the file with two-space indent.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

CONFIG_NAME = ".check-skill.json"
DESCRIPTION_HARD_CAP = 1536
BODY_LINE_MAX = 500

DEFAULT_CONFIG: Dict[str, object] = {
    "prefix": "",
    "description_max": 600,
    "include": [
        "skills/**/*.md",
        "docs/**/*.md",
        "AGENTS.md",
        "CONTEXT.md",
        "README.md",
    ],
    "exclude": ["**/assets/**", "**/fixtures/**"],
    "baseline": {},
}

Finding = Tuple[int, str]  # (1-based line number, message)

GIT_MISSING = "git was not found on PATH; install git or fix PATH"


class UsageError(Exception):
    """A usage or configuration error: the caller prints it and exits 2."""


# --------------------------------------------------------------------------------------------
# The repo view: one reader for the working tree, the index, or a commit.
# --------------------------------------------------------------------------------------------


def run_git(root: str, args: List[str]) -> Optional[bytes]:
    """Run git in ROOT and return stdout, or None when git exits non-zero.

    `--literal-pathspecs` makes a path with a glob character name only itself, so a link target
    such as `a*.md` resolves the same way in every mode.
    """
    try:
        proc = subprocess.run(
            ["git", "--literal-pathspecs", "-C", root] + args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError:
        raise UsageError(GIT_MISSING)
    if proc.returncode != 0:
        return None
    return proc.stdout


def decode(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    return text


class RepoView:
    """Reads a path's content in the active mode.

    Mode `all` reads the working tree, `staged` the index (`git show :path`), and `range` the
    commit B (`git show B:path`).
    """

    def __init__(self, root: str, mode: str, rev: Optional[str] = None) -> None:
        self.root = root
        self.mode = mode
        self.rev = rev
        self._files: Optional[List[str]] = None
        self.skill_names: Optional[set] = None  # filled by the L3 rule

    def read(self, path: str) -> Optional[str]:
        """The text of PATH in this view, or None when it is absent."""
        if self.mode == "all":
            full = os.path.join(self.root, path)
            if not os.path.isfile(full):
                return None
            with open(full, "rb") as handle:
                return decode(handle.read())
        spec = (":" if self.mode == "staged" else "%s:" % self.rev) + path
        data = run_git(self.root, ["show", spec])
        if data is None:
            return None
        return decode(data)

    def files(self) -> List[str]:
        """Every file path in this view, in git order. Cached for the life of the view."""
        if self._files is None:
            if self.mode == "all":
                self._files = all_paths(self.root)
            elif self.mode == "staged":
                self._files = split_z(run_git(self.root, ["ls-files", "-z"]))
            else:
                self._files = split_z(
                    run_git(
                        self.root,
                        ["ls-tree", "-r", "--name-only", "-z", self.rev or ""],
                    )
                )
        return self._files

    def exists(self, path: str) -> bool:
        """True when PATH is a file, or a folder holding a file, in this view."""
        path = path.rstrip("/")
        if self.mode == "all":
            return os.path.exists(os.path.join(self.root, path))
        if self.mode == "staged":
            data = run_git(self.root, ["ls-files", "-z", "--", path])
        else:
            data = run_git(
                self.root,
                ["ls-tree", "-r", "--name-only", "-z", self.rev or "", "--", path],
            )
        return bool(data)


# --------------------------------------------------------------------------------------------
# Frontmatter
# --------------------------------------------------------------------------------------------

KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):(.*)$")
BLOCK_INDICATOR_RE = re.compile(r"^[>|][+-]?[0-9]?[+-]?$")


@dataclass
class FmEntry:
    key: str
    key_line: int  # 1-based
    values: List[Tuple[int, str]] = field(
        default_factory=list
    )  # (1-based line, value text)


def split_frontmatter(lines: List[str]) -> Tuple[Optional[List[FmEntry]], int]:
    """Return (entries, fm_end). entries is None when the file has no frontmatter.

    The frontmatter is the text between a first-line `---` and the next `---`. fm_end is the line
    index after the closing `---`, so lines[fm_end:] is the body.
    """
    if not lines or lines[0].rstrip() != "---":
        return None, 0
    close = None
    for index in range(1, len(lines)):
        if lines[index].rstrip() == "---":
            close = index
            break
    if close is None:
        return None, 0
    entries: List[FmEntry] = []
    current: Optional[FmEntry] = None
    for index in range(1, close):
        line = lines[index]
        match = KEY_RE.match(line)
        if match:
            current = FmEntry(key=match.group(1), key_line=index + 1)
            entries.append(current)
            rest = match.group(2).strip()
            if rest and not BLOCK_INDICATOR_RE.match(rest):
                current.values.append((index + 1, rest))
        elif current is not None and line.strip() and not line.lstrip().startswith("#"):
            current.values.append((index + 1, line.strip()))
    return entries, close + 1


def entries_to_dict(entries: List[FmEntry]) -> Dict[str, str]:
    return {entry.key: " ".join(text for _, text in entry.values) for entry in entries}


# --------------------------------------------------------------------------------------------
# File context and rules
# --------------------------------------------------------------------------------------------


@dataclass
class FileCtx:
    path: str
    text: str
    lines: List[str]
    frontmatter: Optional[Dict[str, str]]
    fm_end: int
    is_skill: bool
    config: dict
    repo: RepoView
    fm_entries: Optional[List[FmEntry]] = (
        None  # the keyed frontmatter lines, for line numbers
    )
    cache: Dict[str, object] = field(default_factory=dict)  # per-file memo for helpers


def make_ctx(path: str, text: str, config: dict, repo: RepoView) -> FileCtx:
    lines = text.splitlines()
    entries, fm_end = split_frontmatter(lines)
    return FileCtx(
        path=path,
        text=text,
        lines=lines,
        frontmatter=entries_to_dict(entries) if entries is not None else None,
        fm_end=fm_end,
        is_skill=os.path.basename(path) == "SKILL.md",
        config=config,
        repo=repo,
        fm_entries=entries,
    )


def find_entry(ctx: FileCtx, key: str) -> Optional[FmEntry]:
    for entry in ctx.fm_entries or []:
        if entry.key == key:
            return entry
    return None


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def rule_f1(ctx: FileCtx) -> List[Finding]:
    """The skill's `name` is the configured prefix plus the folder name."""
    if not ctx.is_skill:
        return []
    if ctx.frontmatter is None:
        return [(1, "SKILL.md has no frontmatter")]
    folder = os.path.basename(os.path.dirname(ctx.path))
    expected = str(ctx.config.get("prefix", "")) + folder
    entry = find_entry(ctx, "name")
    if entry is None:
        return [(1, 'frontmatter has no "name"; expected "%s"' % expected)]
    actual = unquote(ctx.frontmatter.get("name", ""))
    if actual != expected:
        return [(entry.key_line, 'name "%s" should be "%s"' % (actual, expected))]
    return []


def rule_f2(ctx: FileCtx) -> List[Finding]:
    """No `:` in any frontmatter value."""
    if not ctx.is_skill or not ctx.fm_entries:
        return []
    found: List[Finding] = []
    for entry in ctx.fm_entries:
        for line_no, text in entry.values:
            if ":" in text:
                found.append((line_no, 'colon in the value of "%s"' % entry.key))
                break
    return found


def description_limit(config: dict) -> int:
    try:
        limit = int(config.get("description_max", 600))
    except (TypeError, ValueError):
        limit = 600
    return min(limit, DESCRIPTION_HARD_CAP)


def rule_f3(ctx: FileCtx) -> List[Finding]:
    """The joined description is at most `description_max` chars, and never above 1,536."""
    if not ctx.is_skill or ctx.frontmatter is None:
        return []
    entry = find_entry(ctx, "description")
    if entry is None:
        return []
    length = len(ctx.frontmatter.get("description", ""))
    limit = description_limit(ctx.config)
    if length > limit:
        return [(entry.key_line, "description is %d chars, over %d" % (length, limit))]
    return []


def rule_f4(ctx: FileCtx) -> List[Finding]:
    """The SKILL.md body is at most 500 lines."""
    if not ctx.is_skill:
        return []
    body = len(ctx.lines) - ctx.fm_end
    if body > BODY_LINE_MAX:
        return [
            (
                ctx.fm_end + BODY_LINE_MAX + 1,
                "body is %d lines, over %d" % (body, BODY_LINE_MAX),
            )
        ]
    return []


# --------------------------------------------------------------------------------------------
# Code blocks and inline code
# --------------------------------------------------------------------------------------------

FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")


def code_spans(ctx: FileCtx) -> List[Tuple[int, int]]:
    """The code blocks of the body as (first, last) 1-based inclusive line ranges.

    A fence opens on a line whose stripped text starts with three or more backticks or tildes. It
    closes on a later line that holds only the same character, at least as many times. An unclosed
    fence runs to the end of the file. The fence lines belong to the range.
    """
    cached = ctx.cache.get("code_spans")
    if cached is not None:
        return cached  # type: ignore[return-value]
    spans: List[Tuple[int, int]] = []
    index = ctx.fm_end
    total = len(ctx.lines)
    while index < total:
        stripped = ctx.lines[index].strip()
        match = FENCE_RE.match(stripped)
        # A backtick fence cannot hold a backtick in its info string: that is inline code.
        if match and not (match.group(1)[0] == "`" and "`" in match.group(2)):
            char, size = match.group(1)[0], len(match.group(1))
            end = total - 1
            for later in range(index + 1, total):
                close = ctx.lines[later].strip()
                if len(close) >= size and close == char * len(close):
                    end = later
                    break
            spans.append((index + 1, end + 1))
            index = end + 1
        else:
            index += 1
    ctx.cache["code_spans"] = spans
    return spans


def code_lines(ctx: FileCtx) -> set:
    """The set of 1-based line numbers inside a code block."""
    cached = ctx.cache.get("code_lines")
    if cached is None:
        cached = {n for first, last in code_spans(ctx) for n in range(first, last + 1)}
        ctx.cache["code_lines"] = cached
    return cached  # type: ignore[return-value]


def strip_inline_code(line: str) -> str:
    """LINE with every inline code span, backticks included, replaced by spaces of equal length."""
    return INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), line)


def prose_lines(ctx: FileCtx, start: int = 0) -> List[Tuple[int, str]]:
    """(1-based line, text with inline code blanked) for each line from START outside code blocks."""
    inside = code_lines(ctx)
    return [
        (index + 1, strip_inline_code(ctx.lines[index]))
        for index in range(start, len(ctx.lines))
        if (index + 1) not in inside
    ]


# --------------------------------------------------------------------------------------------
# E1, L1, L2, L3, S1
# --------------------------------------------------------------------------------------------

EMOJI_RE = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\ufe0f]")


def rule_e1(ctx: FileCtx) -> List[Finding]:
    """No emoji outside inline code and code blocks."""
    found: List[Finding] = []
    for line_no, text in prose_lines(ctx):
        chars = EMOJI_RE.findall(text)
        if chars:
            codes = sorted({"U+%04X" % ord(c) for c in chars})
            found.append((line_no, "emoji %s in prose" % " ".join(codes)))
    return found


LINK_RE = re.compile(r"\[[^\]]*\]\((<[^>]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\)")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$")
ANCHOR_TAG_RE = re.compile(
    r"<a\s[^>]*?\b(?:name|id)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE
)
MD_LINK_TEXT_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def split_target(raw: str) -> Optional[Tuple[str, str]]:
    """(path, fragment) of a link target, or None for a target the rules skip."""
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    if not target or SCHEME_RE.match(target) or target.startswith("//"):
        return None
    path, _, fragment = target.partition("#")
    path = path.split("?", 1)[0]
    return urllib.parse.unquote(path), urllib.parse.unquote(fragment)


def links(ctx: FileCtx) -> List[Tuple[int, str, str]]:
    """(line, path, fragment) for each inline link outside code that the rules check."""
    cached = ctx.cache.get("links")
    if cached is None:
        cached = []
        for line_no, text in prose_lines(ctx, ctx.fm_end):
            for match in LINK_RE.finditer(text):
                parts = split_target(match.group(1))
                if parts is not None:
                    cached.append((line_no, parts[0], parts[1]))
        ctx.cache["links"] = cached
    return cached  # type: ignore[return-value]


def github_slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lowercase, markup and punctuation dropped, spaces to hyphens."""
    text = MD_LINK_TEXT_RE.sub(r"\1", heading)
    text = text.replace("`", "").replace("*", "").strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(ctx: FileCtx) -> set:
    """Every anchor the file defines, lowercased: heading slugs and explicit a name or id."""
    cached = ctx.cache.get("anchors")
    if cached is None:
        cached = set()
        seen: Dict[str, int] = {}
        for line_no, _ in prose_lines(ctx, ctx.fm_end):
            raw = ctx.lines[line_no - 1]
            match = HEADING_RE.match(raw)
            if match:
                slug = github_slug(match.group(1))
                count = seen.get(slug, 0)
                seen[slug] = count + 1
                cached.add(slug if count == 0 else "%s-%d" % (slug, count))
            for tag in ANCHOR_TAG_RE.finditer(raw):
                cached.add(tag.group(1).lower())
        ctx.cache["anchors"] = cached
    return cached  # type: ignore[return-value]


def resolve_link(ctx: FileCtx, path: str) -> Optional[str]:
    """The repo-relative path a link names, or None when it climbs out of the repo."""
    if path.startswith("/"):
        joined = path.lstrip("/")
    else:
        joined = posixpath.join(posixpath.dirname(ctx.path), path)
    normal = posixpath.normpath(joined)
    if normal == ".." or normal.startswith("../"):
        return None
    return normal


def rule_l1(ctx: FileCtx) -> List[Finding]:
    """A relative link resolves to a file or folder in the active view."""
    found: List[Finding] = []
    for line_no, path, _ in links(ctx):
        if not path:
            continue
        target = resolve_link(ctx, path)
        if target is None or not ctx.repo.exists(target):
            found.append((line_no, "link target %s does not exist" % path))
    return found


def rule_l2(ctx: FileCtx) -> List[Finding]:
    """A `#anchor` resolves to a heading or an explicit anchor in the target file."""
    found: List[Finding] = []
    others: Dict[str, Optional[set]] = {}
    for line_no, path, fragment in links(ctx):
        if not fragment:
            continue
        if not path:
            known: Optional[set] = anchors(ctx)
        else:
            target = resolve_link(ctx, path)
            if target is None or not target.lower().endswith((".md", ".markdown")):
                continue
            if target not in others:
                text = ctx.repo.read(target)
                others[target] = (
                    anchors(make_ctx(target, text, ctx.config, ctx.repo))
                    if text is not None
                    else None
                )
            known = others[target]
        # A missing file is L1's finding, not a second one here.
        if known is not None and fragment.lower() not in known:
            found.append(
                (line_no, "no anchor #%s in %s" % (fragment, path or ctx.path))
            )
    return found


def skill_names(ctx: FileCtx) -> set:
    """The frontmatter `name` of every skills/**/SKILL.md in the view, memoized on the view."""
    repo = ctx.repo
    if repo.skill_names is None:
        names = set()
        pattern = glob_to_regex("skills/**/SKILL.md")
        for path in repo.files():
            if not pattern.match(path):
                continue
            text = repo.read(path)
            if text is None:
                continue
            entries, _ = split_frontmatter(text.splitlines())
            if entries is not None:
                name = unquote(entries_to_dict(entries).get("name", ""))
                if name:
                    names.add(name)
        repo.skill_names = names
    return repo.skill_names


def rule_l3(ctx: FileCtx) -> List[Finding]:
    """A skill named in the slash form `/<prefix>name` exists in the repo."""
    prefix = str(ctx.config.get("prefix", ""))
    if not prefix:
        return []
    pattern = re.compile("(?:^|[\\s(`'\"])/(%s[a-z0-9-]+)" % re.escape(prefix))
    found: List[Finding] = []
    inside = code_lines(ctx)
    for index in range(ctx.fm_end, len(ctx.lines)):
        if (index + 1) in inside:
            continue
        for match in pattern.finditer(ctx.lines[index]):
            name = match.group(1).rstrip("-")
            if name not in skill_names(ctx):
                found.append((index + 1, "no skill named %s" % name))
    return found


S1_PATTERNS = [
    re.compile(r"\brm\s+-[a-zA-Z]*[rR]"),
    re.compile(r"\bgit\s+push\b.*\s(--force|-f)(\s|$)"),
    re.compile(r"\bgit\s+reset\s+--hard\b"),
]


def rule_s1(ctx: FileCtx) -> List[Finding]:
    """No destructive shell command in a code block."""
    found: List[Finding] = []
    for first, last in code_spans(ctx):
        for line_no in range(first, last + 1):
            line = ctx.lines[line_no - 1]
            if any(p.search(line) for p in S1_PATTERNS):
                found.append((line_no, "destructive command in a code block"))
    return found


# --------------------------------------------------------------------------------------------
# W1, W2: the writing rules
# --------------------------------------------------------------------------------------------

LIST_ITEM_RE = re.compile(r"^\s*([-*+]|\d+\.)\s+(.*)$")
RULE_LINE_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
CHECKBOX_RE = re.compile(r"^\[[ xX]\]\s+")
LINK_TEXT_RE = re.compile(
    r"!?\[([^\]]*)\]\((?:<[^>]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\)"
)
URL_RE = re.compile(r"https?://\S+")

SENTENCE_LIMIT = 25
ORDERED_STEP_LIMIT = 20


def strip_html_comments(line: str, in_comment: bool) -> Tuple[str, bool]:
    """LINE without its HTML comments, and whether a comment is still open at its end."""
    kept: List[str] = []
    pos = 0
    while pos < len(line):
        if in_comment:
            end = line.find("-->", pos)
            if end < 0:
                pos = len(line)
            else:
                pos = end + 3
                in_comment = False
        else:
            start = line.find("<!--", pos)
            if start < 0:
                kept.append(line[pos:])
                break
            kept.append(line[pos:start])
            pos = start + 4
            in_comment = True
    return "".join(kept), in_comment


def plain_text(joined: str) -> str:
    """A unit's text with each inline code span as the word CODE and each link as its text."""
    text = INLINE_CODE_RE.sub("CODE", joined)
    return " ".join(LINK_TEXT_RE.sub(r"\1", text).split())


def prose_units(ctx: FileCtx) -> List[Tuple[int, str, bool]]:
    """The prose of the body as (first line, joined text, is_ordered_step) units.

    A unit is a paragraph or a list item, with its wrapped lines joined by spaces. Frontmatter,
    code blocks, tables, headings, block quotes and HTML comments are skipped, and each one ends a
    unit, as does a blank line. A list marker starts a new unit. The cached list is read-only.
    """
    cached = ctx.cache.get("prose_units")
    if cached is not None:
        return cached  # type: ignore[return-value]
    inside = code_lines(ctx)
    units: List[Tuple[int, str, bool]] = []
    first = 0
    parts: List[str] = []
    ordered = False

    def flush() -> None:
        nonlocal first, parts, ordered
        if parts:
            units.append((first, plain_text(" ".join(parts)), ordered))
        first, parts, ordered = 0, [], False

    in_comment = False
    for index in range(ctx.fm_end, len(ctx.lines)):
        line_no = index + 1
        if line_no in inside:
            flush()
            continue
        line, in_comment = strip_html_comments(ctx.lines[index], in_comment)
        stripped = line.strip()
        if not stripped or stripped[0] in "|#>" or RULE_LINE_RE.match(line):
            flush()
            continue
        item = LIST_ITEM_RE.match(line)
        if item:
            flush()
            first, ordered = line_no, item.group(1)[-1] == "."
            parts = [CHECKBOX_RE.sub("", item.group(2).strip())]
        elif parts:
            parts.append(stripped)
        else:
            first, parts = line_no, [stripped]
    flush()
    ctx.cache["prose_units"] = units
    return units


SENTENCE_END_RE = re.compile(r"([.!?]+)([\"'”’)\]*]*)(\s+)(?=[A-Z`\"'“‘*(])")
ABBREVIATIONS = {"e.g", "i.e", "etc", "vs", "cf"}


def split_sentences(text: str) -> List[str]:
    """TEXT split after `.`, `!` or `?` that is followed by white space and a capital letter.

    The next sentence may also open with a backtick, a quote mark, `*` or `(`. The abbreviations
    e.g., i.e., etc., vs. and cf. never end a sentence. A dot inside a version number, a URL or a
    code span has no white space after it, so it never splits.
    """
    sentences: List[str] = []
    start = 0
    for match in SENTENCE_END_RE.finditer(text):
        if match.group(1) == ".":
            before = re.search(r"(\S+)$", text[: match.start(1)])
            word = before.group(1).lstrip("\"'([*`").lower() if before else ""
            if word in ABBREVIATIONS:
                continue
        sentences.append(text[start : match.end(2)])
        start = match.end(3)
    sentences.append(text[start:])
    return [s for s in sentences if s.strip()]


def rule_w1(ctx: FileCtx) -> List[Finding]:
    """A sentence has at most 25 words, and a step of an ordered list at most 20."""
    found: List[Finding] = []
    for line_no, text, ordered in prose_units(ctx):
        limit = ORDERED_STEP_LIMIT if ordered else SENTENCE_LIMIT
        for sentence in split_sentences(text):
            words = len(sentence.split())
            if words > limit:
                found.append(
                    (line_no, "sentence of %d words (limit %d)" % (words, limit))
                )
    return found


# Word or phrase -> replacement. Add an entry here and it is a W2 rule at once.
# The entries after "a number of" come from the pstack `unslop` skill, rules 5, 7, 8, 23, 26
# and 31 (cursor/plugins at commit eb55343ae3a4756eb49fee9367d1e870992414b4, pstack 0.15.50,
# MIT). Only the rules that a whole-word match can check are here.
BANNED: Dict[str, str] = {
    "utilize": "use",
    "leverage": "use",
    "in order to": "to",
    "seamless": "(delete)",
    "robust": "(name the property)",
    "facilitate": "help",
    "commence": "start",
    "prior to": "before",
    "a number of": "(give the number)",
    "additionally": "(delete)",
    "crucial": "(state the reason)",
    "pivotal": "(state the reason)",
    "delve": "look",
    "testament": "(delete)",
    "vibrant": "(delete)",
    "foster": "help",
    "boast": "has",
    "serves as": "is",
    "stands as": "is",
    "it is important to note that": "(delete)",
    "experts believe": "(name the source)",
    "flywheel": "(use the concrete word)",
    "north star": "(use the concrete word)",
}


def banned_regex(entry: str) -> "re.Pattern[str]":
    """A whole-word pattern for ENTRY, any case, with an s, d, ed or ing ending.

    A last word that ends in e also matches its drop-the-e form, so leverage matches leveraging.
    """
    words = entry.split()
    head = "".join(re.escape(word) + r"\s+" for word in words[:-1])
    last = words[-1]
    ending = re.escape(last) + r"(?:s|d|ed|ing)?"
    if last.endswith("e"):
        ending = "(?:" + ending + "|" + re.escape(last[:-1]) + "ing)"
    return re.compile(r"(?<!\w)" + head + ending + r"(?!\w)", re.IGNORECASE)


def rule_w2(ctx: FileCtx) -> List[Finding]:
    """No word or phrase from BANNED, whole words and any case, with an s, d, ed or ing ending."""
    found: List[Finding] = []
    patterns = [(entry, banned_regex(entry)) for entry in BANNED]
    for line_no, text, _ in prose_units(ctx):
        text = URL_RE.sub("URL", text)
        for entry, pattern in patterns:
            for _ in pattern.finditer(text):
                found.append((line_no, "banned %s → %s" % (entry, BANNED[entry])))
    return found


# A registry keyed by rule ID.
RULES: Dict[str, Callable[[FileCtx], List[Finding]]] = {
    "F1": rule_f1,
    "F2": rule_f2,
    "F3": rule_f3,
    "F4": rule_f4,
    "E1": rule_e1,
    "L1": rule_l1,
    "L2": rule_l2,
    "L3": rule_l3,
    "S1": rule_s1,
    "W1": rule_w1,
    "W2": rule_w2,
}


# --------------------------------------------------------------------------------------------
# The allow marker: the one place every finding passes through
# --------------------------------------------------------------------------------------------

HTML_ALLOW_RE = re.compile(r"<!--\s*check-skill:\s*allow\s+([A-Z][0-9]+)\s*-->")
HASH_ALLOW_RE = re.compile(r"#\s*check-skill:\s*allow\s+([A-Z][0-9]+)(?![A-Za-z0-9])")


def allowed_ids(ctx: FileCtx, line_no: int) -> set:
    """The rule IDs a marker on line LINE_NO allows.

    In prose the marker sits in an HTML comment. In a code block, or in the frontmatter, it sits
    after a `#`. A marker names one rule ID, and a bare marker allows nothing.
    """
    if line_no < 1 or line_no > len(ctx.lines):
        return set()
    text = ctx.lines[line_no - 1]
    if line_no in code_lines(ctx) or line_no <= ctx.fm_end:
        return set(HASH_ALLOW_RE.findall(text))
    return set(HTML_ALLOW_RE.findall(text))


def is_allowed(ctx: FileCtx, rule_id: str, line_no: int) -> bool:
    """True when a marker on the finding's line or the line before names RULE_ID."""
    return rule_id in allowed_ids(ctx, line_no) or rule_id in allowed_ids(
        ctx, line_no - 1
    )


def run_rules(
    ctx: FileCtx, only: Optional[Tuple[str, ...]] = None
) -> Dict[str, List[Finding]]:
    results: Dict[str, List[Finding]] = {}
    for rule_id, rule in RULES.items():
        if only is not None and rule_id not in only:
            continue
        found = sorted(f for f in rule(ctx) if not is_allowed(ctx, rule_id, f[0]))
        if found:
            results[rule_id] = found
    return results


# --------------------------------------------------------------------------------------------
# Config and file selection
# --------------------------------------------------------------------------------------------


def glob_to_regex(glob: str) -> "re.Pattern[str]":
    """Translate a POSIX glob. `**/` matches zero or more folders, `*` stays inside one folder."""
    out = []
    index = 0
    while index < len(glob):
        char = glob[index]
        if glob.startswith("**/", index):
            out.append("(?:.*/)?")
            index += 3
        elif glob.startswith("**", index):
            out.append(".*")
            index += 2
        elif char == "*":
            out.append("[^/]*")
            index += 1
        elif char == "?":
            out.append("[^/]")
            index += 1
        elif char == "[":
            end = glob.find("]", index + 2)
            if end == -1:
                out.append(re.escape(char))
                index += 1
            else:
                body = glob[index + 1 : end]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append("[" + body.replace("\\", "\\\\") + "]")
                index = end + 1
        else:
            out.append(re.escape(char))
            index += 1
    return re.compile("^" + "".join(out) + "$")


def in_scope(path: str, config: dict) -> bool:
    """A path is in scope when it matches an include glob and no exclude entry still holds it out.

    Exclude entries apply in order. An entry that starts with `!` takes matching paths back in.
    """
    if not any(glob_to_regex(g).match(path) for g in config.get("include", [])):
        return False
    included = True
    for entry in config.get("exclude", []):
        if entry.startswith("!"):
            if glob_to_regex(entry[1:]).match(path):
                included = True
        elif glob_to_regex(entry).match(path):
            included = False
    return included


def parse_config(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as err:
        raise UsageError("%s is not valid JSON: %s" % (CONFIG_NAME, err))
    if not isinstance(data, dict):
        raise UsageError("%s must hold a JSON object" % CONFIG_NAME)
    config = dict(DEFAULT_CONFIG)
    config.update(data)
    for key in ("include", "exclude"):
        value = config[key]
        if not isinstance(value, list) or not all(
            isinstance(item, str) for item in value
        ):
            raise UsageError('%s: "%s" must be a list of globs' % (CONFIG_NAME, key))
    if not isinstance(config["prefix"], str):
        raise UsageError('%s: "prefix" must be a string' % CONFIG_NAME)
    baseline = config["baseline"]
    if not isinstance(baseline, dict):
        raise UsageError('%s: "baseline" must be an object' % CONFIG_NAME)
    for path, rules in baseline.items():
        if not isinstance(rules, dict) or not all(
            isinstance(count, int) and not isinstance(count, bool)
            for count in rules.values()
        ):
            raise UsageError(
                '%s: baseline for "%s" must map rule IDs to counts'
                % (CONFIG_NAME, path)
            )
    return config


@dataclass
class Item:
    """One path to compare with the baseline."""

    path: str
    base_path: str  # where the baseline entry is looked up; the old path of a rename
    check: bool  # False for a deleted path: zero findings
    renamed_from: Optional[str] = None  # the old path of a staged or ranged rename
    rules: Optional[Tuple[str, ...]] = (
        None  # run only these rules; None runs every rule
    )


def split_z(data: Optional[bytes]) -> List[str]:
    if not data:
        return []
    return [
        part.decode("utf-8", errors="replace") for part in data.split(b"\0") if part
    ]


def all_paths(root: str) -> List[str]:
    """Every tracked path, once. An untracked scratch file is not checked: CI never sees one."""
    seen = set()
    ordered: List[str] = []
    for path in split_z(run_git(root, ["ls-files", "-z"])):
        if path not in seen:
            seen.add(path)
            ordered.append(path)
    return ordered


def diff_entries(root: str, args: List[str]) -> List[Tuple[str, str, Optional[str]]]:
    """Parse `git diff --name-status -M -z` into (status letter, path, old path or None)."""
    data = run_git(root, ["diff", "--name-status", "-M", "-z"] + args)
    if data is None:
        raise UsageError("git diff failed in %s" % root)
    parts = split_z(data)
    entries: List[Tuple[str, str, Optional[str]]] = []
    index = 0
    while index < len(parts):
        status = parts[index]
        letter = status[:1]
        if letter in ("R", "C"):
            entries.append((letter, parts[index + 2], parts[index + 1]))
            index += 3
        else:
            entries.append((letter, parts[index + 1], None))
            index += 2
    return entries


RENAME_NOTE = "note: a rename or delete can break links in other files — %s"
RECHECKED = "re-checked the links in every file"
RUN_ALL = "run --all before you push"  # --update-baseline does not re-check them
LINK_RULES = ("L1", "L2", "L3")


def moves_a_file(items: List[Item], config: dict) -> bool:
    """True when the diff deletes or renames an in-scope file (its links may break elsewhere)."""
    for item in items:
        if item.renamed_from is not None:
            return True
        if not item.check and in_scope(item.path, config):
            return True
    return False


def link_items(items: List[Item], view: RepoView, config: dict) -> List[Item]:
    """Every other in-scope file in the view, to re-check its links (L1-L3) after a move."""
    taken = {item.path for item in items}
    return [
        Item(path, path, True, rules=LINK_RULES)
        for path in view.files()
        if path not in taken and in_scope(path, config)
    ]


def build_items(
    root: str, mode: str, rev_range: Optional[Tuple[str, str]], config: dict
) -> List[Item]:
    items: List[Item] = []
    if mode == "all":
        seen = set()
        for path in all_paths(root):
            if in_scope(path, config) and os.path.isfile(os.path.join(root, path)):
                items.append(Item(path, path, True))
                seen.add(path)
        # A baseline entry for a file that is gone, or no longer in scope, counts zero findings.
        for path in sorted(config["baseline"]):
            if path not in seen:
                items.append(Item(path, path, False))
        return items
    if mode == "staged":
        entries = diff_entries(root, ["--cached"])
    else:
        assert rev_range is not None
        entries = diff_entries(root, [rev_range[0], rev_range[1]])
    for letter, path, old in entries:
        if letter == "D":
            items.append(Item(path, path, False))
        elif letter == "R" and old is not None:
            if in_scope(path, config):
                items.append(Item(path, old, True, renamed_from=old))
            else:
                items.append(Item(old, old, False))
        elif in_scope(path, config):
            items.append(Item(path, path, True))
    return items


# --------------------------------------------------------------------------------------------
# Comparing with the baseline
# --------------------------------------------------------------------------------------------


@dataclass
class RuleResult:
    count: int
    baseline: int
    status: str  # ok | rose | fell
    findings: List[Finding]


@dataclass
class FileResult:
    path: str
    rules: Dict[str, RuleResult]
    checked: bool

    @property
    def failing(self) -> bool:
        return any(r.status != "ok" for r in self.rules.values())


def rule_order(rule_id: str) -> Tuple[int, str]:
    ids = list(RULES)
    return (ids.index(rule_id), rule_id) if rule_id in ids else (len(ids), rule_id)


def evaluate(items: List[Item], view: RepoView, config: dict) -> List[FileResult]:
    results: List[FileResult] = []
    baseline = config["baseline"]
    for item in items:
        found: Dict[str, List[Finding]] = {}
        if item.check:
            text = view.read(item.path)
            if text is not None:
                found = run_rules(make_ctx(item.path, text, config, view), item.rules)
        base = baseline.get(item.base_path)
        if base is None:
            # A rename whose baseline entry already moved to the new path.
            base = baseline.get(item.path, {}) if item.renamed_from else {}
        if item.rules is not None:
            # A rule this item did not run cannot have risen or fallen.
            base = {k: v for k, v in base.items() if k in item.rules}
        rules: Dict[str, RuleResult] = {}
        for rule_id in sorted(set(found) | set(base), key=rule_order):
            count = len(found.get(rule_id, []))
            allowed = int(base.get(rule_id, 0))
            if count > allowed:
                status = "rose"
            elif count < allowed:
                status = "fell"
            else:
                status = "ok"
            rules[rule_id] = RuleResult(count, allowed, status, found.get(rule_id, []))
        results.append(FileResult(item.path, rules, item.check))
    results.sort(key=lambda r: r.path)
    return results


def stale_renames(items: List[Item], config: dict) -> List[Dict[str, str]]:
    """Renames whose old path still has a baseline entry: the entry must move with the rename."""
    baseline = config["baseline"]
    return [
        {"old": item.renamed_from, "new": item.path}
        for item in items
        if item.renamed_from is not None and item.renamed_from in baseline
    ]


# --------------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------------


def update_command(root: str, mode: str) -> str:
    """The exact command that rewrites the baseline for MODE, with the script path from ROOT.

    `--range` cannot update a baseline, so it names `--all`.
    """
    script = os.path.realpath(__file__)
    try:
        relative = os.path.relpath(script, os.path.realpath(root))
    except ValueError:
        relative = script
    if relative.startswith(".."):
        relative = script
    flag = "--staged" if mode == "staged" else "--all"
    return "python3 -I %s %s --update-baseline" % (relative, flag)


HUNK_RE = re.compile(r"^@@ -[0-9,]+ \+([0-9]+)(?:,([0-9]+))? @@")
CHANGED_MARK = " (changed line)"


def changed_lines(
    root: str, mode: str, rev_range: Optional[Tuple[str, str]]
) -> Dict[str, Set[int]]:
    """Map each path in the diff of MODE to the line numbers it added or changed.

    The base is HEAD for `all` and `staged`, and A for `range` A..B. One `git diff -M` over the
    whole diff, with no pathspec, so a rename pairs the old path with the new one. A `+++` line
    is a path only in a file header, before the first hunk; inside a hunk it is content.
    """
    if mode == "staged":
        spec = ["--cached"]
    elif mode == "range":
        assert rev_range is not None
        spec = [rev_range[0], rev_range[1]]
    else:
        spec = ["HEAD"]
    data = run_git(
        root,
        ["-c", "core.quotePath=false", "diff", "-U0", "-M", "--no-color"]
        + ["--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/"]
        + spec,
    )
    changed: Dict[str, Set[int]] = {}
    lines: Optional[Set[int]] = None
    in_header = False
    for text in decode(data or b"").splitlines():
        if text.startswith("diff --git "):
            in_header, lines = True, None
        elif in_header and text.startswith("+++ "):
            target = text[4:]
            # /dev/null for a delete; a quoted path is left unmarked.
            if target.startswith("b/"):
                lines = changed.setdefault(target[2:], set())
        else:
            match = HUNK_RE.match(text)
            if match:
                in_header = False
                if lines is not None:
                    start = int(match.group(1))
                    length = int(match.group(2)) if match.group(2) is not None else 1
                    lines.update(range(start, start + length))
    return changed


def print_text(
    results: List[FileResult],
    all_findings: bool,
    stale: List[Dict[str, str]],
    command: str,
    changed: Dict[str, Set[int]],
) -> None:
    stale_new = {entry["new"] for entry in stale}
    failing_files = len(stale_new - {r.path for r in results if r.failing})
    for entry in stale:
        print(
            "baseline names the old path %s — run %s and stage %s"
            % (entry["old"], command, CONFIG_NAME)
        )
    for result in results:
        if result.failing:
            failing_files += 1
        for rule_id, rr in result.rules.items():
            failing = rr.status != "ok"
            if failing or (all_findings and rr.findings):
                marked = (
                    changed.get(result.path, set()) if rr.status == "rose" else set()
                )
                for line_no, message in rr.findings:
                    mark = CHANGED_MARK if line_no in marked else ""
                    print(
                        "%s:%d %s %s%s" % (result.path, line_no, rule_id, message, mark)
                    )
            if failing:
                print(
                    "%s %s count %d, baseline %d — %s"
                    % (result.path, rule_id, rr.count, rr.baseline, rr.status)
                )
                if rr.status == "fell":
                    print(
                        "  lower the baseline — run %s and stage %s"
                        % (command, CONFIG_NAME)
                    )
    print("check-skill: %d files, %d failing" % (len(results), failing_files))


def print_json(results: List[FileResult], stale: List[Dict[str, str]]) -> None:
    files: Dict[str, dict] = {}
    for result in results:
        if not result.rules:
            continue
        files[result.path] = {
            rule_id: {
                "count": rr.count,
                "baseline": rr.baseline,
                "status": rr.status,
                "findings": [{"line": ln, "message": msg} for ln, msg in rr.findings],
            }
            for rule_id, rr in result.rules.items()
        }
    failing = bool(stale) or any(r.failing for r in results)
    print(
        json.dumps(
            {
                "result": "fail" if failing else "pass",
                "files": files,
                "stale_renames": stale,
            },
            indent=2,
            sort_keys=True,
        )
    )


# --------------------------------------------------------------------------------------------
# --update-baseline
# --------------------------------------------------------------------------------------------


def accepted_rises(
    items: List[Item], results: List[FileResult], existing: dict
) -> List[Tuple[str, str, int, int]]:
    """(path, rule, old count, new count) for each (file, rule) the new baseline lets grow."""
    base_of = {item.path: item for item in items}
    rises: List[Tuple[str, str, int, int]] = []
    for result in results:
        item = base_of.get(result.path)
        old_rules = existing.get(item.base_path) if item else existing.get(result.path)
        if old_rules is None and item is not None and item.renamed_from:
            old_rules = existing.get(item.path)
        if not isinstance(old_rules, dict):
            old_rules = {}
        for rule_id, rr in result.rules.items():
            old = old_rules.get(rule_id, 0)
            old = old if isinstance(old, int) else 0
            if rr.count > old:
                rises.append((result.path, rule_id, old, rr.count))
    return rises


def update_baseline(
    root: str,
    mode: str,
    items: List[Item],
    results: List[FileResult],
    view_config: dict,
) -> int:
    """Rewrite the `baseline` key of the working-tree config and return the entry count.

    Every other key is kept. A rise over the old baseline is accepted and printed.
    """
    config_path = os.path.join(root, CONFIG_NAME)
    document: Dict[str, object]
    if os.path.isfile(config_path):
        with open(config_path, "rb") as handle:
            try:
                document = json.loads(decode(handle.read()))
            except ValueError as err:
                raise UsageError("%s is not valid JSON: %s" % (CONFIG_NAME, err))
        if not isinstance(document, dict):
            raise UsageError("%s must hold a JSON object" % CONFIG_NAME)
    else:
        document = {k: v for k, v in DEFAULT_CONFIG.items() if k != "baseline"}
    existing = document.get("baseline", {})
    if not isinstance(existing, dict):
        existing = {}
    rises = accepted_rises(items, results, existing)
    for path, rule_id, old, new in rises:
        print("accepted rise: %s %s %d -> %d" % (path, rule_id, old, new))
    if rises:
        print("check-skill: accepted %d rise(s) over the old baseline" % len(rises))
    counts = {
        r.path: {rid: rr.count for rid, rr in r.rules.items() if rr.count > 0}
        for r in results
    }
    if mode == "all":
        new_baseline: Dict[str, Dict[str, int]] = {}
    else:
        new_baseline = {k: v for k, v in existing.items() if isinstance(v, dict)}
        for item in items:
            new_baseline.pop(item.base_path, None)
            new_baseline.pop(item.path, None)
    for path, rules in counts.items():
        if rules:
            new_baseline[path] = rules
    document["baseline"] = {
        p: dict(sorted(new_baseline[p].items())) for p in sorted(new_baseline)
    }
    with open(config_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    return len(new_baseline)


# --------------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check-skill.py",
        description="A no-LLM lint for agent skills and docs, with a two-way baseline ratchet.",
    )
    parser.add_argument(
        "--root", help="repo root (default: git rev-parse --show-toplevel)"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--staged",
        action="store_true",
        help="check the staged version of the staged files",
    )
    modes.add_argument(
        "--range",
        dest="rev_range",
        metavar="A..B",
        help="check the files the range changed, at B",
    )
    modes.add_argument(
        "--all", action="store_true", help="check every included file (default)"
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="rewrite the baseline key of %s" % CONFIG_NAME,
    )
    parser.add_argument(
        "--all-findings",
        action="store_true",
        help="also print findings of passing files",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def resolve_root(arg: Optional[str]) -> str:
    """The git top level of --root (or of the current folder), so path bases never mix."""
    if arg and not os.path.isdir(arg):
        raise UsageError("--root %s is not a folder" % arg)
    command = ["git", "rev-parse", "--show-toplevel"]
    if arg:
        command = ["git", "-C", arg, "rev-parse", "--show-toplevel"]
    try:
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise UsageError(GIT_MISSING)
    top = decode(proc.stdout).strip()
    if proc.returncode != 0 or not top:
        if arg:
            raise UsageError("--root %s is not a git work tree" % arg)
        raise UsageError("not inside a git repo; pass --root")
    return top


def parse_range(spec: str) -> Tuple[str, str]:
    parts = spec.split("..")
    if len(parts) != 2 or not parts[0] or not parts[1] or "." in parts[1][:1]:
        raise UsageError("--range expects A..B, got %s" % spec)
    return parts[0], parts[1]


def run(args: argparse.Namespace) -> int:
    root = resolve_root(args.root)
    rev_range: Optional[Tuple[str, str]] = None
    if args.staged:
        mode = "staged"
    elif args.rev_range:
        mode = "range"
        rev_range = parse_range(args.rev_range)
    else:
        mode = "all"
    if args.update_baseline and mode == "range":
        raise UsageError(
            "--update-baseline does not work with --range; use --all or --staged"
        )
    view = RepoView(root, mode, rev_range[1] if rev_range else None)

    config_text = view.read(CONFIG_NAME)
    if config_text is None:
        if not args.update_baseline:
            raise UsageError(
                "no %s — create it with your prefix first, for example "
                '{"prefix": "x442-"}, then run: '
                "%s" % (CONFIG_NAME, update_command(root, "all"))
            )
        config = parse_config(json.dumps(DEFAULT_CONFIG))
    else:
        config = parse_config(config_text)

    items = build_items(root, mode, rev_range, config)
    command = update_command(root, mode)
    moved = mode != "all" and moves_a_file(items, config)

    if args.update_baseline:
        if moved:
            print(RENAME_NOTE % RUN_ALL, file=sys.stderr)
        results = evaluate(items, view, config)
        total = update_baseline(root, mode, items, results, config)
        print("check-skill: wrote %s, %d files with findings" % (CONFIG_NAME, total))
        return 0

    if moved:
        print(RENAME_NOTE % RECHECKED, file=sys.stderr)
        items = items + link_items(items, view, config)
    results = evaluate(items, view, config)

    stale = stale_renames(items, config)
    if args.json:
        print_json(results, stale)
    else:
        rose = any(rr.status == "rose" for r in results for rr in r.rules.values())
        changed = changed_lines(root, mode, rev_range) if rose else {}
        print_text(results, args.all_findings, stale, command, changed)
    return 1 if stale or any(r.failing for r in results) else 0


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")
    try:
        return run(build_parser().parse_args(argv))
    except UsageError as err:
        print("check-skill: %s" % err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
