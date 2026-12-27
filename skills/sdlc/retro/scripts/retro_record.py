#!/usr/bin/env python3
"""retro_record.py - the answer of an AFK retro: its schema, its check and its record.

An AFK retro has no person who picks. The session returns one JSON answer, and this script decides
if the answer can be used. Run it as `python3 -I`, standard library only, Python 3.9 or later:
    retro_record.py schema
    retro_record.py check --digest FILE --answer FILE --slots N
    retro_record.py render --digest FILE --answer FILE --record ID --run RUN

The digest is the `--json` output of retro-evidence.py. `check` prints one defect per line.
`render` prints the body of the retro record for an answer that `check` accepted. The script writes
no file, starts no session and touches no board.

Exit codes: 0 good, 1 a defect, 2 a bad argument or a file that is not the expected JSON.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import sys
from typing import Dict, List

sys.dont_write_bytecode = True

# The file name has a dash, so a plain import cannot load it.
_SPEC = importlib.util.spec_from_file_location(
    "retro_evidence",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "retro-evidence.py"),
)
evidence = importlib.util.module_from_spec(_SPEC)  # type: ignore[arg-type]
_SPEC.loader.exec_module(evidence)  # type: ignore[union-attr]

LEVELS = evidence.LEVELS  # the highest first
WORDS = ("held", "failed", "too early", "not merged")
PICKS = ("build", "file", "none")
KEBAB_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _object(**properties: object) -> Dict[str, object]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def _list(items: object) -> Dict[str, object]:
    return {"type": "array", "items": items}


def _enum(values: object) -> Dict[str, object]:
    return {"type": "string", "enum": list(values)}  # type: ignore[call-overload]


def _or_null(schema: object) -> Dict[str, object]:
    return {"anyOf": [schema, {"type": "null"}]}


_TEXT = {"type": "string"}

SCHEMA = _object(
    scores=_list(
        _object(prediction=_TEXT, word=_enum(WORDS), evidence=_TEXT, reason=_TEXT)
    ),
    classes=_list(
        _object(
            name=_TEXT,
            keys=_list(_TEXT),
            level=_enum(LEVELS),
            skipped=_TEXT,
            proposal=_TEXT,
            fails_on=_TEXT,
            pick=_enum(PICKS),
            why_not=_TEXT,
            handoff=_or_null(
                _object(
                    id=_TEXT,
                    title=_TEXT,
                    context=_TEXT,
                    where=_list(_object(path=_TEXT, what=_TEXT)),
                    verify=_list(_object(name=_TEXT, how=_TEXT)),
                )
            ),
            prediction=_or_null(
                _object(
                    what=_TEXT, days={"type": "integer", "minimum": 7, "maximum": 180}
                )
            ),
        )
    ),
    watch=_list(_object(key=_TEXT, reason=_TEXT)),
)


def is_unicode(text: str) -> bool:
    """Tell if the text can be written. JSON and the shell can both give half of a pair."""
    return not any("\ud800" <= ch <= "\udfff" for ch in text)


def shape(value: object, schema: dict, path: str = "") -> List[str]:
    """Compare a value with the part of JSON Schema that SCHEMA uses."""
    where = path or "answer"
    if "anyOf" in schema:
        return [] if value is None else shape(value, schema["anyOf"][0], path)
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            return ["%s is not an object" % where]
        fields = schema["properties"]
        out = ["%s: %s is missing" % (where, f) for f in fields if f not in value]
        out += [
            "%s: extra field %s" % (where, f if is_unicode(f) else ascii(f))
            for f in value
            if f not in fields
        ]
        for f in fields:
            if f in value:
                out += shape(value[f], fields[f], "%s.%s" % (path, f) if path else f)
        return out
    if kind == "array":
        if not isinstance(value, list):
            return ["%s is not a list" % where]
        return [
            d
            for i, v in enumerate(value)
            for d in shape(v, schema["items"], "%s[%d]" % (path, i))
        ]
    if kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return ["%s is not an integer" % where]
        low, high = schema["minimum"], schema["maximum"]
        if not low <= value <= high:
            return ["%s is not from %d to %d" % (where, low, high)]
        return []
    if not isinstance(value, str):
        return ["%s is not a string" % where]
    if not is_unicode(value):
        return ["%s holds text that is not Unicode" % where]
    if "enum" in schema and value not in schema["enum"]:
        return ["%s is not one of %s" % (where, ", ".join(schema["enum"]))]
    return []


def case_of(key: str) -> str:
    """One commit, one audit or one doc is one case, however many keys it has."""
    kind, _, rest = key.partition(":")
    return key if kind in ("commit", "audit") else "doc:" + rest.split(":")[0]


def blank(value: str) -> bool:
    return not value.strip()


def check_scores(digest: dict, answer: dict, dates: Dict[str, str]) -> List[str]:
    out: List[str] = []
    wanted = {p["id"]: p for p in digest["predictions"]}
    given = [s["prediction"] for s in answer["scores"]]
    for pid in wanted:
        if given.count(pid) != 1:
            word = "two scores or more" if pid in given else "no score"
            out.append("%s has %s" % (pid, word))
    for pid in sorted(set(given) - set(wanted)):
        out.append("%s is not an open prediction of the digest" % pid)

    cited = {k for c in answer["classes"] for k in c["keys"]}
    for s in answer["scores"]:
        p = wanted.get(s["prediction"])
        if p is None or given.count(p["id"]) != 1:
            continue
        pid, key = p["id"], s["evidence"]
        if s["word"] != "failed":
            if s["word"] != p["word"]:
                out.append(
                    "%s is %s in the digest, not %s" % (pid, p["word"], s["word"])
                )
            elif key:
                out.append("%s has evidence, which is only for the word failed" % pid)
        elif p["fix_status"] != "done":
            out.append("%s cannot be failed, its fix %s is not done" % (pid, p["fix"]))
        elif key not in dates:
            out.append("%s failed on %s, which is not in the digest" % (pid, key))
        elif not p["fix_done"] or dates[key][:10] <= p["fix_done"]:
            out.append(
                "%s failed on %s, which is not after the fix of %s"
                % (pid, key, p["fix_done"] or "an unknown date")
            )
        elif key not in cited:
            out.append("%s failed on %s, which is in no class" % (pid, key))
        else:
            out += check_climb(p, key, answer["classes"])
    return out


def check_climb(p: dict, key: str, classes: List[dict]) -> List[str]:
    """A fix that did not hold is not repeated at the same level or a lower one."""
    before = LEVELS.index(p["level"])
    return [
        "class %s has the level %s, and %s failed at %s, so the level must be higher"
        % (c["name"], c["level"], p["id"], p["level"])
        for c in classes
        if key in c["keys"] and LEVELS.index(c["level"]) >= max(before, 1)
    ]


def check_keys(answer: dict, dates: Dict[str, str]) -> List[str]:
    cited = [k for c in answer["classes"] for k in c["keys"]]
    cited += [w["key"] for w in answer["watch"]]
    out = []
    for key in dict.fromkeys(cited):
        if key not in dates:
            out.append("%s is not in the digest" % key)
        elif not evidence.KEY_RE.fullmatch(key):
            out.append("%s cannot be cited in a record" % key)
        elif cited.count(key) > 1:
            out.append("%s stands in two places or more" % key)
    return out


def check_handoff(label: str, h: dict) -> List[str]:
    out = []
    for field in ("title", "context"):
        if blank(h[field]):
            out.append("%s has a handoff with an empty %s" % (label, field))
    for field, text in (("where", "what"), ("verify", "how")):
        if not h[field] or any(blank(entry[text]) for entry in h[field]):
            out.append("%s has a handoff with an empty %s" % (label, field))
    if h["id"].endswith("-handoff"):
        out.append(
            "%s has the handoff id %s, which ends in -handoff" % (label, h["id"])
        )
    elif not KEBAB_RE.fullmatch(h["id"]):
        out.append("%s has the handoff id %s, not kebab-case" % (label, h["id"]))
    for path in (w["path"] for w in h["where"]):
        if blank(path) or path[0] in "/~" or ".." in path:
            out.append("%s has the path %s, not inside the repository" % (label, path))
    names = [v["name"] for v in h["verify"]]
    for name in dict.fromkeys(names):
        if not KEBAB_RE.fullmatch(name):
            out.append("%s has the box name %s, not kebab-case" % (label, name))
        elif names.count(name) > 1:
            out.append("%s has two boxes with the name %s" % (label, name))
    return out


def check_class(label: str, c: dict, in_flight: Dict[str, str]) -> List[str]:
    out = []
    if blank(c["name"]):
        out.append("%s has no name" % label)
    if blank(c["proposal"]):
        out.append("%s has an empty proposal" % label)
    if len({case_of(k) for k in c["keys"]}) < 2:
        out.append("%s has fewer than two cases" % label)
    if c["fails_on"] not in c["keys"]:
        if c["fails_on"] or c["level"] in ("check", "hook", "test"):
            out.append("%s has a fails_on that is not one of its keys" % label)
    if c["pick"] == "none":
        if blank(c["why_not"]):
            out.append("%s has the pick none and an empty why_not" % label)
        if c["handoff"] or c["prediction"]:
            out.append("%s is not picked, but has a handoff or a prediction" % label)
        return out
    if c["prediction"] is None:
        out.append("%s is picked and has no prediction" % label)
    elif blank(c["prediction"]["what"]):
        out.append("%s has a prediction with an empty what" % label)
    if c["handoff"] is None:
        out.append("%s is picked and has no handoff" % label)
    else:
        out += check_handoff(label, c["handoff"])
    for fix in sorted({in_flight[k] for k in c["keys"] if k in in_flight}):
        out.append("%s is picked, but the fix %s is still on the board" % (label, fix))
    return out


def check(digest: dict, answer: dict, slots: int) -> List[str]:
    """Return one string for each defect. An empty list means that the answer is good.

    A digest key that the answer does not name is no defect. The record puts it on the watch list.
    """
    out = shape(answer, SCHEMA)
    if out:
        return out
    dates = {i["key"]: str(i["date"]) for i in digest["items"]}
    in_flight = {
        k: p["fix"]
        for p in digest["predictions"]
        if p["fix_status"] in ("open", "blocked")
        for k in p["keys"]
    }
    out = check_scores(digest, answer, dates) + check_keys(answer, dates)
    for i, c in enumerate(answer["classes"]):
        label = "classes[%d]" % i if blank(c["name"]) else "class %s" % c["name"]
        out += check_class(label, c, in_flight)
    picks = [c for c in answer["classes"] if c["pick"] != "none"]
    if len(picks) > slots:
        out.append("%d picks, but %d free slots" % (len(picks), slots))
    ids = [c["handoff"]["id"] for c in picks if c["handoff"]]
    for hid in dict.fromkeys(ids):
        if ids.count(hid) > 1:
            out.append("the handoff id %s is in two picks" % hid)
    return out


def plain(text: str) -> str:
    """Make one line of free text that cannot act as a part of the record.

    The next retro reads the record back. Free text must not give it a key, a heading, a separator,
    a comment or the token that ends a carry. One replacement can uncover the next case, such as
    `re-review:verdict:a:1` or `[[expired]]`, so the steps run until the text is stable.
    """
    before = None
    while text != before:
        before = text
        text = " ".join(text.split()).replace(" — ", ", ").replace("—", ", ")
        text = evidence.EXPIRED_RE.sub("expired", text.replace("<!--", "<!"))
        text = evidence.KEY_RE.sub(lambda m: m.group(0).replace(":", " "), text)
    return text


def pick_text(c: dict) -> str:
    if c["pick"] == "none":
        return "not picked, " + plain(c["why_not"])
    return "afk, %s %s" % (c["pick"], c["handoff"]["id"])


def render(digest: dict, answer: dict, record: str, run: str) -> str:
    """Return the body of the record, from `## Window` on. `check` accepted the answer before."""
    classes, items = answer["classes"], digest["items"]
    picks = [c for c in classes if c["pick"] != "none"]
    reasons = {w["key"]: w["reason"] for w in answer["watch"]}
    judged = set(reasons) | {k for c in classes for k in c["keys"]}
    forgotten = [i["key"] for i in items if i["key"] not in judged]
    reasons.update((k, "not judged by the AFK session") for k in forgotten)
    made = datetime.date.fromisoformat(evidence.MARKER_RE.match(record).group(1))
    window = digest["window"]

    sections: Dict[str, List[str]] = {}
    sections["Window"] = [
        "Start %s, rule %s, %d items." % (window["start"], window["rule"], len(items)),
        "AFK run %s. No person picked." % plain(run),
    ]
    if forgotten:
        sections["Window"].append(
            "%d items were not judged. They are on the watch list." % len(forgotten)
        )
    if answer["scores"]:
        sections["Scores"] = [
            "- %s — %s — %s"
            % (
                s["prediction"],
                s["word"],
                (s["evidence"] + ", " if s["evidence"] else "")
                + (plain(s["reason"]) or "no reason given"),
            )
            for s in answer["scores"]
        ]
    sections["Classes"] = [
        "- %s — level %s — %s — keys %s — %s"
        % (
            plain(c["name"]),
            c["level"],
            pick_text(c),
            ", ".join(c["keys"]),
            plain(c["proposal"]),
        )
        for c in classes
    ] or ["No class — no item repeated."]
    # A carried item that is still alone does not carry a second time.
    sections["Watch"] = [
        "- %s — %s%s"
        % (
            i["key"],
            plain(reasons[i["key"]]) or "no reason given",
            " [expired]" if "watch" in i["flags"] else "",
        )
        for i in items
        if i["key"] in reasons
    ] or ["Nothing."]
    sections["Filed"] = [
        "- %s — %s" % (c["handoff"]["id"], plain(c["name"])) for c in picks
    ] or ["Nothing."]
    sections["Applied"] = ["Nothing. An AFK retro applies no change."]
    if picks:
        sections["Predictions"] = [
            "- prediction:%s:%d — by %s — fix %s — level %s — keys %s — %s — %s"
            % (
                record,
                n,
                (made + datetime.timedelta(days=c["prediction"]["days"])).isoformat(),
                c["handoff"]["id"],
                c["level"],
                ", ".join(c["keys"]),
                plain(c["name"]),
                plain(c["prediction"]["what"]),
            )
            for n, c in enumerate(picks, 1)
        ]
    return "\n".join(
        "## %s\n\n%s\n" % (name, "\n".join(lines)) for name, lines in sections.items()
    )


def load(path: str) -> object:
    """Read one JSON file. A file that cannot be read is an error of the caller, so exit 2."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as err:
        sys.stderr.write("retro-record: cannot read %s: %s\n" % (path, err))
        sys.exit(2)


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="retro_record.py", description=__doc__.split("\n")[0]
    )
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("schema", help="print the JSON schema of the answer")
    one = sub.add_parser("check", help="print each defect of an answer")
    two = sub.add_parser("render", help="print the body of the retro record")
    for command in (one, two):
        command.add_argument("--digest", required=True, help="retro-evidence.py --json")
        command.add_argument("--answer", required=True, help="the JSON of the session")
    one.add_argument("--slots", required=True, type=int, help="handoffs left to file")
    two.add_argument("--record", required=True, help="the id, such as retro-2026-12-28")
    two.add_argument("--run", required=True, help="the id of the AFK run")
    args = ap.parse_args(argv)

    if args.command == "schema":
        print(json.dumps(SCHEMA, indent=2))
        return 0
    digest, answer = load(args.digest), load(args.answer)
    if not isinstance(digest, dict) or not {"window", "items", "predictions"} <= set(
        digest
    ):
        sys.stderr.write("retro-record: %s is not a retro digest\n" % args.digest)
        return 2
    if args.command == "render":
        m = evidence.MARKER_RE.fullmatch(args.record)
        if not m or not evidence.is_date(m.group(1)):
            sys.stderr.write("retro-record: %s is not a record id\n" % args.record)
            return 2
        if not is_unicode(args.run):
            sys.stderr.write("retro-record: the run id is not Unicode text\n")
            return 2
        if shape(answer, SCHEMA):
            sys.stderr.write(
                "retro-record: %s is not an answer; run check first\n" % args.answer
            )
            return 2
        sys.stdout.write(render(digest, answer, args.record, args.run))
        return 0
    defects = check(digest, answer, args.slots)
    for defect in defects:
        print(" ".join(defect.split()))
    return 1 if defects else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
