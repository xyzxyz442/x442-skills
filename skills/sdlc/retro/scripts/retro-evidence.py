#!/usr/bin/env python3
"""retro-evidence.py - turn one handoff-board section plus git history into a retro digest.

Run it as `python3 -I retro-evidence.py --section DIR [--since YYYY-MM-DD] [--today YYYY-MM-DD]
[--bundle ID] [--repo DIR]... [--audit DIR] [--exclude ID]... [--json]`. Standard library only, Python 3.9 or later.

Each item of evidence has a stable key, so a retro record can cite it:
    ruled-out:DOC:N  verdict:DOC:N  reopened:DOC:N  takeover:DOC:N  re-review:DOC
    commit:REPO:SHA7  audit:FOLDER
The digest also lists each open prediction of an earlier AFK retro, with the word that it has today.
The script reads the board and git history only. It writes nothing.

Exit codes: 0 success (also with no items), 2 bad argument, missing section folder, or a section
folder with no `*-handoff.md` doc.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from typing import Dict, List, Optional, Set, Tuple

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MARKER_RE = re.compile(r"^retro-(\d{4}-\d{2}-\d{2})(?:-(\d+))?$")
ACTIVITY_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) — (.*)$")
VERDICT_RE = re.compile(
    r"Review verdict — (ship|fix|rework|reject) — (\d{4}-\d{2}-\d{2})"
)
FIX_RE = re.compile(r"^fix(\(([^)]*)\))?!?:")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
# A watch line ends its carry with this token. A bare "expired" also appears in takeover text.
EXPIRED_RE = re.compile(r"\[expired\]", re.IGNORECASE)

# Keys the marker may cite. A key never ends in a dot, a dash or an underscore.
_ID = r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
KEY_RE = re.compile(
    r"(?<![A-Za-z0-9._:-])(?:"
    r"(?:ruled-out|verdict|reopened|takeover):" + _ID + r":\d+"
    r"|re-review:" + _ID + r"|commit:" + _ID + r":[0-9a-f]{7}"
    r"|audit:\d{4}-\d{2}-\d{2}"
    r")(?![A-Za-z0-9])"
)

# One line under `## Predictions` and one under `## Scores`. retro_record.py writes both.
LEVELS = ("structure", "check", "hook", "test", "text")
PREDICTION_RE = re.compile(
    r"^- prediction:(retro-[0-9-]+):([1-9]\d*) — by (\d{4}-\d{2}-\d{2}) — fix (\S+)"
    r" — level (" + "|".join(LEVELS) + r") — keys (.+?) — (.+?) — (.+)$"
)
SCORE_RE = re.compile(
    r"^- (prediction:retro-[0-9-]+:[1-9]\d*) — (held|failed|too early|not merged) — "
)


class Doc:
    def __init__(
        self, path: str, rel: str, fm: Dict[str, str], sections: Dict[str, List[str]]
    ):
        self.path = path
        self.rel = rel
        self.fm = fm
        self.sections = sections
        fid = fm.get("id") or os.path.basename(path)[: -len(".md")]
        self.doc = fid[: -len("-handoff")] if fid.endswith("-handoff") else fid
        self.title = fm.get("title", "") or self.doc

    def children(self) -> List[str]:
        raw = self.fm.get("children", "").strip()
        if raw.startswith("[") and raw.endswith("]"):
            raw = raw[1:-1]
        out = []
        for part in raw.split(","):
            part = part.strip().strip("'\"")
            if part:
                out.append(
                    part[: -len("-handoff")] if part.endswith("-handoff") else part
                )
        return out


def one_line(text: str) -> str:
    return " ".join(text.split())


def parse_doc(path: str, rel: str) -> Doc:
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    fm: Dict[str, str] = {}
    body_start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                body_start = i + 1
                break
            if ":" in lines[i] and not lines[i].startswith((" ", "\t")):
                key, _, val = lines[i].partition(":")
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                    val = val[1:-1]
                fm[key.strip()] = val
    body = COMMENT_RE.sub("", "\n".join(lines[body_start:]))
    sections: Dict[str, List[str]] = {}
    current: Optional[str] = None
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return Doc(path, rel, fm, sections)


def read_docs(section: str) -> List[Doc]:
    docs: List[Doc] = []
    for sub in ("", "archive"):
        folder = os.path.join(section, sub) if sub else section
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            full = os.path.join(folder, name)
            if name.endswith("-handoff.md") and os.path.isfile(full):
                rel = sub + "/" + name if sub else name
                docs.append(parse_doc(full, rel))
    docs.sort(key=lambda d: (d.doc, d.rel))
    return docs


def find_marker(docs: List[Doc]) -> Optional[Doc]:
    best: Optional[Tuple[Tuple[str, int], Doc]] = None
    for d in docs:
        m = MARKER_RE.match(d.doc)
        if not m or d.fm.get("type") != "standalone":
            continue
        rank = (m.group(1), int(m.group(2)) if m.group(2) else 1)
        if best is None or rank > best[0]:
            best = (rank, d)
    return best[1] if best else None


def marker_keys(marker: Doc) -> Tuple[Set[str], Set[str]]:
    classes: Set[str] = set()
    watch: Set[str] = set()
    for line in marker.sections.get("Classes", []):
        classes.update(KEY_RE.findall(line))
    for line in marker.sections.get("Watch", []):
        if EXPIRED_RE.search(line):
            continue
        watch.update(KEY_RE.findall(line))
    return classes, watch


def short_id(value: str) -> str:
    return value[: -len("-handoff")] if value.endswith("-handoff") else value


def parse_prediction(line: str, record: str) -> Optional[Dict[str, object]]:
    m = PREDICTION_RE.match(line.rstrip())
    if not m or m.group(1) != record:
        return None
    keys = m.group(6).split(", ")
    if not all(KEY_RE.fullmatch(k) for k in keys):
        return None
    made = MARKER_RE.match(record).group(1)  # type: ignore[union-attr]
    if not is_date(made) or not is_date(m.group(3)) or m.group(3) < made:
        return None
    return {
        "id": "prediction:%s:%s" % (record, m.group(2)),
        "record": record,
        "by": m.group(3),
        "fix": short_id(m.group(4)),
        "fix_status": "missing",
        "fix_done": None,
        "due": None,
        "level": m.group(5),
        "keys": keys,
        "class": m.group(7),
        "what": m.group(8),
        "word": "not merged",
    }


def settle(p: Dict[str, object], fix: Optional[Doc], today: str) -> None:
    """Fill in the state of the fix and the word of the prediction. The word failed is a judgment."""
    if fix is None or fix.fm.get("type") != "coordination" or fix.fm.get("moved_to"):
        return  # a moved doc leaves a pointer that says done, and the work is on another board
    status = fix.fm.get("status", "")
    if status in ("open", "blocked"):
        p["fix_status"] = status
    if status != "done":
        return
    p["fix_status"], p["word"] = "done", "too early"
    done = next(
        (v for v in (fix.fm.get("verified_at"), fix.fm.get("updated")) if v), ""
    )[:10]
    if not is_date(done):
        return
    # The clock starts when the fix is done, so a fix that waited for a merge gets its full time.
    day = datetime.date.fromisoformat
    made = MARKER_RE.match(str(p["record"])).group(1)  # type: ignore[union-attr]
    due = (day(done) + (day(str(p["by"])) - day(made))).isoformat()
    p["fix_done"], p["due"] = done, due
    if today >= due:
        p["word"] = "held"


def read_predictions(
    docs: List[Doc], today: str
) -> Tuple[List[Dict[str, object]], List[str]]:
    """Return the open predictions in record order, and the record of each line that did not parse."""
    records: List[Tuple[Tuple[str, int], Doc]] = []
    by_id: Dict[str, Doc] = {}
    for d in docs:
        if d.doc not in by_id or not d.rel.startswith("archive/"):
            by_id[d.doc] = d
        m = MARKER_RE.match(d.doc)
        if m and d.fm.get("type") == "standalone":
            records.append(((m.group(1), int(m.group(2) or 1)), d))
    records.sort(key=lambda r: r[0])

    found: Dict[str, Dict[str, object]] = {}
    broken: List[str] = []
    closed: Set[str] = set()
    for _, d in records:
        for line in d.sections.get("Predictions", []):
            if not line.startswith("- "):
                continue
            p = parse_prediction(line, d.doc)
            if p is None or p["id"] in found:
                broken.append(d.doc)
                continue
            found[str(p["id"])] = p
        for line in d.sections.get("Scores", []):
            score = SCORE_RE.match(line)
            if score and score.group(2) in ("held", "failed"):
                closed.add(score.group(1))
    for p in found.values():
        settle(p, by_id.get(str(p["fix"])), today)
    return [p for key, p in found.items() if key not in closed], broken


def new_item(
    key: str, kind: str, date: str, source: str, text: str
) -> Dict[str, object]:
    return {
        "key": key,
        "kind": kind,
        "date": date,
        "source": source,
        "text": one_line(text),
        "flags": [],
    }


def doc_items(d: Doc) -> List[Dict[str, object]]:
    items: List[Dict[str, object]] = []
    updated = d.fm.get("updated") or d.fm.get("created") or ""

    for n, line in enumerate(
        (x[2:].strip() for x in d.sections.get("Ruled out", []) if x.startswith("- ")),
        1,
    ):
        if line:
            items.append(
                new_item(
                    "ruled-out:%s:%d" % (d.doc, n),
                    "ruled-out",
                    updated,
                    d.rel,
                    "%s — %s" % (d.title, line),
                )
            )

    # review-handoff writes the newest verdict first. Count from the bottom, so the oldest is 1 and
    # a new verdict never takes a key that an older record already cites.
    n = 0
    for line in reversed(d.sections.get("Current state", [])):
        m = VERDICT_RE.search(line)
        if m and m.group(1) != "ship":
            n += 1
            items.append(
                new_item(
                    "verdict:%s:%d" % (d.doc, n),
                    "verdict",
                    m.group(2),
                    d.rel,
                    "%s — %s" % (d.title, line.strip()),
                )
            )

    counts = {"reopened": 0, "takeover": 0}
    handbacks: List[Tuple[str, str]] = []
    for line in d.sections.get("Activity", []):
        m = ACTIVITY_RE.match(line)
        if not m:
            continue
        date, text = m.group(1), m.group(2)
        kind = None
        if "reopened from archive by" in text:
            kind = "reopened"
        elif "lease taken over from" in text:
            kind = "takeover"
        if kind:
            counts[kind] += 1
            items.append(
                new_item(
                    "%s:%s:%d" % (kind, d.doc, counts[kind]),
                    kind,
                    date,
                    d.rel,
                    "%s — %s" % (d.title, text),
                )
            )
        if "handed back for review" in text:
            handbacks.append((date, text))
    if len(handbacks) >= 2:
        date, text = handbacks[-1]
        items.append(
            new_item(
                "re-review:%s" % d.doc,
                "re-review",
                date,
                d.rel,
                "%s — handed back for review %d times, last: %s"
                % (d.title, len(handbacks), text),
            )
        )
    return items


def git(repo: str, args: List[str]) -> Optional[str]:
    try:
        res = subprocess.run(
            ["git", "-C", repo] + args,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    return res.stdout if res.returncode == 0 else None


def top_folders(repo: str, sha: str) -> str:
    out = git(repo, ["show", "--name-only", "--no-renames", "--format=", sha]) or ""
    folders: Set[str] = set()
    for f in out.splitlines():
        if not f.strip():
            continue
        parts = os.path.dirname(f).split("/")
        folders.add("/".join(parts[:2]) if parts != [""] else ".")
    return ",".join(sorted(folders))


def commit_items(
    repo: str, start: str, watch: Set[str]
) -> Optional[List[Dict[str, object]]]:
    # The name goes into the key, so it keeps only what KEY_RE can read back from a record.
    name = os.path.basename(os.path.abspath(repo))
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("._-") or "repo"
    if git(repo, ["rev-parse", "--git-dir"]) is None:
        return None
    if git(repo, ["rev-parse", "--verify", "-q", "HEAD"]) is None:
        return []  # a repo with no commits has no evidence
    # The whole log, filtered here by date: git's --since stops early on a history whose committer
    # dates are out of order, such as a rebased one.
    out = git(repo, ["log", "HEAD", "--no-merges", "--format=%H%x1f%cs%x1f%s"])
    if out is None:
        return None
    items: List[Dict[str, object]] = []
    for line in out.splitlines():
        sha, _, rest = line.partition("\x1f")
        date, _, subject = rest.partition("\x1f")
        key = "commit:%s:%s" % (name, sha[:7])
        if date < start and key not in watch:
            continue
        if re.match(r"^[Rr]evert", subject):
            kind, scope = "revert", "-"
        else:
            m = FIX_RE.match(subject)
            if not m:
                continue
            kind, scope = "fix", (m.group(2) or "-")
        text = "%s | scope=%s | folders=%s" % (subject, scope, top_folders(repo, sha))
        items.append(new_item(key, kind, date, name, text))
    return items


def audit_items(audit: str) -> List[Dict[str, object]]:
    if not os.path.isdir(audit):
        return []
    dated = sorted(
        n
        for n in os.listdir(audit)
        if is_date(n) and os.path.isfile(os.path.join(audit, n, "diff.md"))
    )
    if not dated:
        return []
    newest = dated[-1]
    path = os.path.join(audit, newest, "diff.md")
    return [new_item("audit:%s" % newest, "audit", newest, path, path)]


def is_date(value: str) -> bool:
    if not DATE_RE.match(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def valid_date(value: str) -> str:
    if not DATE_RE.match(value):
        raise argparse.ArgumentTypeError("not a YYYY-MM-DD date: %s" % value)
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("not a real date: %s" % value)
    return value


def render_markdown(
    window: Dict[str, object],
    items: List[Dict[str, object]],
    predictions: List[Dict[str, object]],
    skipped: List[str],
) -> str:
    out = [
        "# retro evidence",
        "window start %s (rule %s, marker %s, bundle %s), %d items"
        % (
            window["start"],
            window["rule"],
            window["marker"] or "none",
            window["bundle"] or "none",
            len(items),
        ),
    ]
    for it in items:
        text = str(it["text"])
        if len(text) > 200:
            text = text[:197] + "..."
        flags = "".join(" [%s]" % f for f in it["flags"])  # type: ignore[union-attr]
        out.append(
            "%s  %s  %s  %s%s" % (it["key"], it["date"], it["source"], text, flags)
        )
    for p in predictions:
        out.append("open prediction %s  %s  %s" % (p["id"], p["word"], p["class"]))
    for s in skipped:
        out.append("skipped bundle child (another section): %s" % s)
    return "\n".join(out) + "\n"


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="retro-evidence.py", description=__doc__.split("\n")[0]
    )
    ap.add_argument("--section", required=True, help="one board section folder")
    ap.add_argument("--since", type=valid_date, help="window start, beats the marker")
    ap.add_argument("--today", type=valid_date, help="the date to take as today")
    ap.add_argument("--bundle", help="keep only this bundle and its children")
    ap.add_argument("--repo", action="append", help="a git repo to read, repeatable")
    ap.add_argument("--audit", default="~/.agents/audit", help="the audit folder")
    ap.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="leave out the items of this doc, repeatable",
    )
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.section):
        sys.stderr.write(
            "retro-evidence: no section folder %s. A retro needs a board; see x442-setup-handoff.\n"
            % args.section
        )
        return 2
    docs = read_docs(args.section)
    if not docs:
        sys.stderr.write(
            "retro-evidence: no *-handoff.md doc in %s. A retro needs a board; see x442-setup-handoff.\n"
            % args.section
        )
        return 2

    today = args.today or datetime.date.today().isoformat()
    marker = find_marker(docs)
    classes: Set[str] = set()
    watch: Set[str] = set()
    marker_day: Optional[str] = None
    if marker:
        classes, watch = marker_keys(marker)
        mdate = MARKER_RE.match(marker.doc).group(1)  # type: ignore[union-attr]
        marker_day = marker.fm.get("created") or mdate
    if args.since:
        start, rule = args.since, "since"
    elif marker:
        start, rule = marker_day, "marker"  # type: ignore[assignment]
    else:
        start = (
            datetime.date.fromisoformat(today) - datetime.timedelta(days=30)
        ).isoformat()
        rule = "default"

    predictions, broken = read_predictions(docs, today)
    for record in broken:
        sys.stderr.write(
            "retro-evidence: %s has a prediction line that does not parse; it is left out\n"
            % record
        )
    # The fix of these never landed, so the class is open again although a record handled it.
    returned: Set[str] = set()
    for p in predictions:
        if p["word"] == "not merged":
            returned.update(p["keys"])  # type: ignore[arg-type]

    skipped: List[str] = []
    if args.bundle:
        root = next((d for d in docs if d.doc == args.bundle), None)
        if root is None:
            sys.stderr.write(
                "retro-evidence: no bundle %s in %s\n" % (args.bundle, args.section)
            )
            return 2
        keep = {root.doc}
        for child in root.children():
            if "/" in child:
                skipped.append(child)
            else:
                keep.add(child)
        docs = [d for d in docs if d.doc in keep]

    items: List[Dict[str, object]] = []
    exclude = {short_id(x) for x in args.exclude}
    for d in docs:
        if d.doc not in exclude:
            items.extend(doc_items(d))

    repos = args.repo or ["."]
    for repo in repos:
        got = commit_items(repo, start, watch | returned)
        if got is None:
            if args.repo:
                sys.stderr.write(
                    "retro-evidence: cannot read git history of %s\n" % repo
                )
                return 2
            continue
        items.extend(got)
    items.extend(audit_items(os.path.expanduser(args.audit)))

    kept: List[Dict[str, object]] = []
    undated: Set[str] = set()
    for it in items:
        key = str(it["key"])
        if key in classes and key not in returned:
            continue
        flags: List[str] = it["flags"]  # type: ignore[assignment]
        if key in returned:
            flags.append("returned")
        if key in watch:
            flags.append("watch")
        elif key in returned:
            pass
        elif not it["date"]:
            undated.add(key.split(":")[1])
            continue
        elif str(it["date"]) < start:
            continue
        if rule == "marker" and it["date"] == marker_day:
            flags.append("marker-day")
        flags.sort()
        kept.append(it)

    for doc in sorted(undated):
        sys.stderr.write(
            "retro-evidence: %s has no updated or created date; its items are left out\n"
            % doc
        )
    kept.sort(key=lambda it: (str(it["date"]), str(it["key"])))

    window = {
        "start": start,
        "rule": rule,
        "marker": marker.doc if marker else None,
        "bundle": args.bundle,
    }
    if args.json:
        print(
            json.dumps(
                {
                    "window": window,
                    "items": kept,
                    "predictions": predictions,
                    "skipped": skipped,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        sys.stdout.write(render_markdown(window, kept, predictions, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
