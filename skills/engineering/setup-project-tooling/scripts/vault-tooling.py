#!/usr/bin/env python3
"""vault-tooling.py -- the vault mode of setup-project-tooling.

    vault-tooling.py VAULT            # print the plan, and write nothing
    vault-tooling.py VAULT --apply    # write the plan

A vault is a git repo of notes. It gets commit linting in a hidden `.tooling/` folder, because
Obsidian indexes every other folder, plus ignore rules, line-ending rules and three Obsidian
settings. Nothing formats a note. The script adds and never removes, and a second run changes
nothing.

Each line of the plan is `create|update|keep|extra|stop PATH: REASON`. One `stop` refuses the whole
plan before the first write. Exit code 0 is done, 1 is a refusal, 2 is a usage error, and 3 means
that the folder is not a vault. verify-project-tooling.sh reads this plan too.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"
AGENT_FILES = ("AGENTS.md", "ANTIGRAVITY.md", "CLAUDE.md", "GEMINI.md")
# A project file of a language. With one of these, `.obsidian/` alone does not make a vault.
CODE = ("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "tsconfig.json")
# Tools for code. A vault has no use for them, and Obsidian indexes the folders.
EXTRA = (
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "node_modules",
    "commitlint.config.mjs",
    ".lintstagedrc.json",
    ".prettierrc",
    ".prettierignore",
    ".editorconfig",
    ".release-it.json",
    "initialize.sh",
    "scripts/husky.sh",
    ".vscode/tasks.json",
    ".husky/pre-commit",
    ".husky/post-commit",
    ".graph-hooks",
    ".code-review-graph",
    "graphify-out",
    ".agents/handoff",
)
SNIPPET = "hide-project-files"
BACKUP = "chore: vault backup {{date}}"
HEADER = re.compile(
    r"(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([a-z]+\))?!?: [^A-Z\s]"
)
AUTHOR = re.compile(r"author(?!iz)", re.I)
STAMP = re.compile(r"^# x442-payload-version: .*\n", re.M)


class Stop(Exception):
    """A reason to write nothing."""


def asset(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def is_vault(root: Path) -> bool:
    try:
        config = json.loads(
            (root / ".claude-obsidian.json").read_text(encoding="utf-8")
        )
        # A code repo can hold this file too. It then points to a vault in another folder.
        return isinstance(config, dict) and config.get("vault") in (".", "./")
    except (OSError, ValueError):
        pass
    return (root / ".obsidian").is_dir() and not any((root / f).exists() for f in CODE)


def texts(data):
    """The settings that can hold a key: text that is not empty.

    The scanner judges a name by its parts, so it also flags `allowPinchZoom`, a number of tokens,
    an empty `apiKey` and the display of an author. So "author" goes out of a name, and the rest of
    the name still counts.
    """
    if isinstance(data, dict):
        kept = {}
        for k, v in data.items():
            name = AUTHOR.sub("", k)
            kept[k if name in data or name in kept else name] = texts(v)
        return {k: v for k, v in kept.items() if v}
    if isinstance(data, list):
        return [v for v in map(texts, data) if v]
    return data if isinstance(data, str) else ""


class Vault:
    def __init__(self, root: Path):
        self.root = root
        self.plan: list[tuple[str, str, str]] = []
        self.writes: list[tuple[Path, str, int | None]] = []
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        top = self.git("rev-parse", "--show-toplevel") if root.is_dir() else None
        self.top = Path(top.strip()).resolve() if top else None

    def git(self, *args: str) -> str | None:
        """The output of git, or None when git says no."""
        r = subprocess.run(
            ["git", "-C", str(self.root), *args],
            env=self.env,
            capture_output=True,
            text=True,
        )
        return r.stdout if r.returncode == 0 else None

    def say(self, verb: str, rel: str, why: str) -> None:
        self.plan.append((verb, rel, why))

    def text(self, rel: str) -> str | None:
        try:
            # `newline=""` keeps Windows line ends, so an unchanged file stays byte-identical.
            with open(self.root / rel, encoding="utf-8", newline="") as f:
                return f.read()
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            raise Stop(f"cannot read it as text ({type(e).__name__})") from None

    def put(self, rel: str, text: str, why: str, mode: int | None = None) -> None:
        old = self.text(rel)
        path = self.root / rel
        if old == text and (mode is None or os.access(path, os.X_OK)):
            return
        if self.root not in path.resolve().parents:
            raise Stop("this path leads out of the vault")
        self.say("create" if old is None else "update", rel, why)
        self.writes.append((path, text, mode))

    def json(self, rel: str) -> dict:
        text = self.text(rel)
        try:
            data = json.loads(text) if text is not None and text.strip() else {}
        except ValueError:
            raise Stop("it is not valid JSON, so correct it first") from None
        if not isinstance(data, dict):
            raise Stop("it is not a JSON object")
        return data

    def put_json(self, rel: str, data: dict, why: str) -> None:
        if data == self.json(rel) and self.text(rel) is not None:
            return
        self.put(rel, json.dumps(data, indent=2, ensure_ascii=False) + "\n", why)

    # The parts of the plan. Each one names its file, so that a stop names it as well.

    def package(self, rel: str) -> None:
        want, data = json.loads(asset("vault/package.json")), self.json(rel)
        if not data:
            data = want
        for key in ("scripts", "devDependencies"):
            have = data.setdefault(key, {})
            if not isinstance(have, dict):
                raise Stop(f"`{key}` is not a JSON object")
            for name, value in want[key].items():
                have.setdefault(name, value)
        self.put_json(rel, data, "commitlint and its install command")

    def rules(self, rel: str) -> None:
        old, new = self.text(rel), asset("commitlint.config.mjs")
        if old is None:
            self.put(rel, new, "the commit message rules")
        elif old != new:
            self.say("keep", rel, "this vault has its own commit message rules")

    def hook(self, rel: str) -> None:
        old, new = self.text(rel), asset("vault/commit-msg")
        ours = (
            old is None
            or STAMP.search(old)
            or old == STAMP.sub("", new)
            or "scripts/husky.sh commit-msg" in old
        )
        if ours:
            self.put(rel, new, "check each commit message", 0o755)
        else:
            self.say("keep", rel, "this hook is not ours, so commitlint may not run")

    def ignored(self, path: str) -> bool:
        """Does a .gitignore of the vault cover this path? A rule in the user's own config does not count."""
        if self.top is None:
            return False
        said = self.git("check-ignore", "--no-index", "-v", "--", path)
        if not said:
            return False
        source, _, pattern = said.split("\t")[0].split(":", 2)
        # Git names a file of the vault by a relative path, and `~/.gitignore` by a full one.
        own = source.endswith(".gitignore") and not os.path.isabs(source)
        return own and not pattern.startswith("!")

    def ignore_lines(self) -> list[str]:
        """The rules that .gitignore lacks."""
        have = (self.text(".gitignore") or "").splitlines()
        want = [
            x for x in asset("vault/gitignore").splitlines() if x and x[0] not in "# "
        ]
        return [
            x
            for x in want
            if x not in have and not self.ignored(x + "x" if x.endswith("/") else x)
        ]

    def add_lines(
        self, rel: str, shipped: str, missing: set[str], start: str, why: str
    ) -> None:
        """Add the missing lines of `shipped`, each block with its comment."""
        blocks = []
        for block in shipped.strip().split("\n\n"):
            lines = block.split("\n")
            rules = [x for x in lines if x in missing]
            if rules:
                blocks.append("\n".join([x for x in lines if x[0] == "#"] + rules))
        if not blocks:
            return
        old = self.text(rel)
        if old is None:
            old = start
        if old and not old.endswith("\n"):
            old += "\n"
        self.put(
            rel, "\n".join([*([old] if old else []), "\n\n".join(blocks)]) + "\n", why
        )

    def ignores(self, rel: str) -> None:
        missing = set(self.ignore_lines())
        why = "keep keys, runtime state and installed packages out of git"
        self.add_lines(rel, asset("vault/gitignore"), missing, "", why)

    def attributes(self, rel: str) -> None:
        shipped = asset("vault/gitattributes")
        have = (self.text(rel) or "").splitlines()
        missing = {x for x in shipped.splitlines() if x and x[0] != "#"} - set(have)
        why = "LF for text, and no change to sources"
        self.add_lines(rel, shipped, missing, asset("gitattributes"), why)

    def names(self) -> list[str]:
        return [f for f in AGENT_FILES if (self.root / f).is_file()]

    @staticmethod
    def _add(data: dict, key: str, items: list[str]) -> dict:
        have = data.get(key, [])
        if not isinstance(have, list):
            raise Stop(f"`{key}` is not a list")
        return {**data, key: [*have, *(x for x in items if x not in have)]}

    def filters(self, rel: str) -> None:
        data = self._add(self.json(rel), "userIgnoreFilters", self.names())
        self.put_json(rel, data, "keep the agent files out of search and links")

    def snippet(self, rel: str) -> None:
        paths = ",\n".join(f'  [data-path="{name}"]' for name in self.names())
        self.put(
            rel,
            "/* Hide project configuration in the file explorer. Keep this list the same as "
            "userIgnoreFilters in app.json. */\n"
            f".nav-file:has(> .nav-file-title:is(\n{paths}\n)) {{\n  display: none;\n}}\n",
            "hide the agent files in the file explorer",
        )

    def appearance(self, rel: str) -> None:
        data = self._add(self.json(rel), "enabledCssSnippets", [SNIPPET])
        self.put_json(rel, data, "turn that snippet on")

    def backups(self, rel: str) -> None:
        if self.text(rel) is None:
            return
        data = self.json(rel)
        for key in ("commitMessage", "autoCommitMessage"):
            # Without a value, the plugin writes `vault backup: DATE`, which commitlint refuses.
            if not HEADER.match(str(data.get(key, ""))):
                data = {**data, key: BACKUP}
        self.put_json(rel, data, "a backup message that commitlint accepts")

    def keys(self) -> None:
        """Stop when git would commit the settings of a plugin that hold a credential."""
        adding = set(self.ignore_lines())
        for f in sorted(self.root.glob(".obsidian/plugins/*/data.json")):
            rel = f.relative_to(self.root).as_posix()
            tracked = bool(self.top and self.git("ls-files", "--", rel))
            if not tracked and (rel in adding or self.ignored(rel)):
                continue
            finding = self.scan(f)
            if finding is None:
                continue
            if tracked:
                finding += (
                    ". Git already tracks this file, so the key is in the history: stop tracking "
                    "it, and replace the key"
                )
            else:
                finding += ". Add this path to .gitignore first"
            self.say("stop", rel, finding)

    def scan(self, file: Path) -> str | None:
        # Only the scanner in the home folder. One inside a shared vault is code of someone else.
        scanner = Path(os.path.expanduser("~/.claude/bin/secret-scan"))
        if not scanner.is_file():
            return "no secret scanner is installed to check it, so run setup-secret-guard first"
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
            text = json.dumps(texts(json.loads(text)), indent=1)
            code = subprocess.run(
                [str(scanner), "--quiet", "-"], input=text.encode(), capture_output=True
            ).returncode
        except ValueError:
            return "it is not valid JSON, so it cannot be checked for a credential"
        except OSError:
            code = 2
        # Never print what the scanner says: it can quote its argument.
        return {0: "it holds a credential", 1: None}.get(
            code, "the secret scanner failed on it"
        )

    def build(self) -> None:
        parts = [
            (self.package, ".tooling/package.json"),
            (self.rules, ".tooling/commitlint.config.mjs"),
            (self.hook, ".husky/commit-msg"),
            (self.ignores, ".gitignore"),
            (self.attributes, ".gitattributes"),
        ]
        if self.names():
            parts += [
                (self.filters, ".obsidian/app.json"),
                (self.snippet, f".obsidian/snippets/{SNIPPET}.css"),
                (self.appearance, ".obsidian/appearance.json"),
            ]
        parts.append((self.backups, ".obsidian/plugins/obsidian-git/data.json"))
        for part, rel in parts:
            try:
                part(rel)
            except Stop as e:
                self.say("stop", rel, str(e))
        try:
            self.keys()
        except Stop:
            pass  # .gitignore cannot be read, and the plan says so
        for rel in EXTRA:
            if os.path.lexists(self.root / rel):
                self.say("extra", rel, "a tool for code, which a vault does not need")


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--apply"]
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__.strip(), file=sys.stderr)
        return 0 if args in (["-h"], ["--help"]) else 2
    apply = "--apply" in argv
    root = Path(os.path.expanduser(args[0])).resolve()
    vault = Vault(root)
    new = not root.exists() or (root.is_dir() and not any(root.iterdir()))
    if vault.top and vault.top != root:
        print(
            f"{root} is inside the repo {vault.top}. The tooling of that repo applies there.",
            file=sys.stderr,
        )
        return 3
    if not is_vault(root) and (apply or not new):
        print(
            f"{root} is not a vault: it has no .claude-obsidian.json of its own, and no .obsidian "
            "folder without a code project beside it. Create or adopt the vault first.",
            file=sys.stderr,
        )
        return 3
    vault.build()
    for verb, rel, why in vault.plan:
        print(f"{verb:<6} {rel}: {why}")
    if any(verb == "stop" for verb, _, _ in vault.plan):
        print("Nothing is written.", file=sys.stderr)
        return 1
    if not vault.writes:
        print("The vault has all of its tooling.")
    elif not apply:
        print("This is a plan. Nothing is written.")
    else:
        for path, text, mode in vault.writes:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            if mode:
                path.chmod(mode)
        print("Written.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
