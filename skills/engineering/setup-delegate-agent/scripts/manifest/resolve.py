#!/usr/bin/env python3
# resolve.py — resolve the .agents/delegate.json cascade into ONE effective delegation roster.
#
#   resolve.py --scope <dir> [--home <dir>]
#
# Layers are every ancestor directory of <scope>, root -> leaf, each contributing its
# .agents/delegate.json if present. $HOME is always included, so ~/.agents/delegate.json is the
# machine-wide layer without being a special case. Nearest layer wins.
#
# There is no git-root special case, and that is the point: a workspace directory holding a
# hundred independent repos is not itself a repo, so anchoring on a git root would make its
# policy unreachable from inside any of them.
#
# WHO MAY DEFINE AN AGENT
#
# A layer may declare `agents` only if it is NOT inside a git work tree. A file inside a repo is
# committable, and a committed manifest that could introduce an agent would add an egress target
# to every clone of that repo via pull request. So definition lives in uncommittable layers
# (your home dir, a workspace dir) and repos may only NARROW.
#
# NARROWING IS MONOTONIC
#
# Every knob a nearer layer can set moves in exactly one direction — stricter:
#
#   allow            intersect      fewer agents reachable
#   neverDelegate    union          more protected paths
#   allowTools       intersect      fewer tools
#   allowModels      intersect      fewer models
#   autoApprove      intersect      more prompting
#   alwaysAsk        union          more prompting
#   maxQuestionRounds/maxTurns/timeout   min      smaller budgets
#   strictMcp        OR             can force strict, never un-strict
#   requireParty     strictest      local > same-party > third-party
#
# So no layering order and no planted file can ever WIDEN what the machine permits. That is what
# makes walking up from the filesystem safe: an unexpected ancestor manifest can only subtract.
#
# Read-only and network-free. Both the installer and the verifier call it, so they can never
# disagree about the effective roster. Reachability is probed by callers, not here.
import argparse
import ipaddress
import json
import os
import re
import stat
import subprocess
import sys
from urllib.parse import urlparse

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
CLASS_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# A kind may also be the catch-all "*", which is what lets a capable same-party agent act as the
# fallback for work no specialised tier claims.
KIND_RE = re.compile(r"^(\*|[a-z0-9][a-z0-9-]*)$")
MANIFEST = os.path.join(".agents", "delegate.json")

# What each adapter's CLI can actually enforce. Declared rather than assumed, because a capability
# that silently does nothing is worse than one that is absent — the consent gate would be
# approving a scope nobody enforces.
ADAPTERS = {
    # schema:  how a forced output shape is expressed (needed for the ask-back protocol)
    # tools:   how faithfully a per-tool allowlist can be applied
    # worktree: whether the adapter can run the CLI in a git worktree of its own
    # endpoint: whether the adapter can point its CLI at a baseUrl
    "claude": {
        "schema": "inline",
        "tools": "fine",
        "resume": True,
        "worktree": True,
        "endpoint": True,
        "vendor": "anthropic",
    },
    "codex": {
        "schema": "file",
        "tools": "coarse",
        "resume": True,
        "worktree": False,
        "endpoint": False,
        "vendor": "openai",
    },
    "copilot": {
        "schema": "none",
        "tools": "kind",
        "resume": True,
        "worktree": False,
        "endpoint": True,
        "vendor": "github",
    },
    "gemini": {
        "schema": "none",
        "tools": "policy",
        "resume": True,
        "worktree": False,
        "endpoint": False,
        "vendor": "google",
    },
}
BACKENDS = {"cli", "native"}
# Fields that describe a CLI process. A native agent runs inside the primary assistant.
NATIVE_FORBIDDEN = ("adapter", "command", "configDir", "baseUrl", "localProvider")
PARTY_RANK = {"local": 0, "same-party": 1, "third-party": 2}
DEFAULT_ROUNDS = 3
DEFAULT_ALLOW_TOOLS = "Read,Grep,Glob"
# A floor, not a policy. A repo may add to this; nothing may subtract from it.
BUILTIN_NEVER = [".env", ".env.*", "secrets/**", "*.pem", "*.key", "id_rsa*", ".ssh/**"]


def ancestors(scope: str, home: str) -> list[str]:
    """Every directory from the filesystem root down to scope, with $HOME guaranteed present."""
    out, cur = [], os.path.realpath(scope)
    while True:
        out.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    out.reverse()
    h = os.path.realpath(home)
    if h not in out:
        out.insert(0, h)
    return out


def in_git_worktree(d: str) -> bool:
    try:
        r = subprocess.run(
            ["git", "-C", d, "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return r.returncode == 0 and r.stdout.strip() == "true"
    except Exception:  # noqa: BLE001
        return False


def classify_party(
    base_url: str | None,
    adapter: str,
    vendor: str | None,
    primary_vendor: str | None,
    local_provider: str | None,
) -> str:
    """local | same-party | third-party.

    `local` means the work never leaves the machine. `same-party` means it goes to a vendor who
    already sees this code because they run your primary assistant — delegating there adds no new
    observer. `third-party` means it adds one. Unknown always resolves to third-party: guessing
    downward is the only error here with real blast radius.
    """
    if local_provider:
        return "local"
    if base_url:
        try:
            host = (urlparse(base_url).hostname or "").strip("[]")
        except Exception:  # noqa: BLE001
            return "third-party"
        if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
            return "local"
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_loopback or ip.is_private or ip.is_link_local:
                return "local"
        except ValueError:
            pass
    v = vendor or ADAPTERS.get(adapter, {}).get("vendor")
    # A custom base URL means the traffic goes wherever that host is, regardless of which CLI
    # speaks to it — an Anthropic-speaking gateway on someone else's domain is not Anthropic.
    if base_url and v == ADAPTERS.get(adapter, {}).get("vendor") and not vendor:
        return "third-party"
    if primary_vendor and v and v == primary_vendor:
        return "same-party"
    return "third-party"


def read_settings(path: str, warnings: list[str]) -> dict:
    """Read a CLI's own settings file for base URL / model / context. Never returns the token."""
    out = {
        "path": path,
        "base_url": None,
        "model": None,
        "context": None,
        "has_token": False,
        "mode": None,
        "world_readable": None,
    }
    if not os.path.isfile(path):
        warnings.append(f"{path} does not exist")
        return out
    try:
        st = os.stat(path)
        out["mode"] = oct(stat.S_IMODE(st.st_mode))
        out["world_readable"] = bool(stat.S_IMODE(st.st_mode) & 0o077)
    except OSError:
        pass
    try:
        data = json.load(open(path))
    except Exception as e:  # noqa: BLE001
        warnings.append(f"{path}: invalid JSON ({e})")
        return out
    if not isinstance(data, dict):
        return out
    env = data.get("env") if isinstance(data.get("env"), dict) else {}
    out["base_url"] = env.get("ANTHROPIC_BASE_URL") or env.get("OPENAI_BASE_URL")
    out["model"] = data.get("model") or env.get("ANTHROPIC_MODEL")
    out["has_token"] = bool(
        env.get("ANTHROPIC_AUTH_TOKEN")
        or env.get("ANTHROPIC_API_KEY")
        or env.get("OPENAI_API_KEY")
    )
    raw = env.get("CLAUDE_CODE_MAX_CONTEXT_TOKENS")
    if raw is not None:
        try:
            out["context"] = int(str(raw))
        except ValueError:
            warnings.append(f"{path}: CLAUDE_CODE_MAX_CONTEXT_TOKENS is not an integer")
    return out


def _slist(v, where, field, errors, pattern=None):
    if v is None:
        return None
    if not isinstance(v, list) or any(not isinstance(x, str) or not x for x in v):
        errors.append(f"{where}: {field} must be an array of non-empty strings")
        return None
    if pattern:
        bad = [x for x in v if not pattern.match(x)]
        if bad:
            errors.append(
                f"{where}: {field} entries must match {pattern.pattern} (got {bad!r})"
            )
            return [x for x in v if pattern.match(x)]
    return v


def _toolset(s):
    return {t.strip() for t in s.split(",") if t.strip()}


# GNU timeout reads 0 as no limit, so 0 is refused and not taken as the strictest value. For
# questions, 0 means none, which is a limit.
LEAST = {"maxTurns": 1, "timeout": 1, "maxQuestionRounds": 0}


def _is_limit(v, key, where, errors):
    if isinstance(v, int) and not isinstance(v, bool) and v >= LEAST[key]:
        return True
    errors.append(f"{where}: {key} must be a whole number of at least {LEAST[key]}")
    return False


def _limits(a, where, errors):
    """The fields every agent shares, whatever its backend. None when one is invalid."""
    rank = a.get("rank", 50)
    if not isinstance(rank, int) or isinstance(rank, bool) or rank < 0:
        errors.append(
            f"{where}: rank must be a non-negative integer (lower is tried first)"
        )
        return None
    if not all(_is_limit(a[k], k, where, errors) for k in LEAST if k in a):
        return None
    kinds = _slist(a.get("kinds"), where, "kinds", errors, KIND_RE)
    return {
        # Rank orders the ladder; kinds say what this agent is for. "*" means any kind, which
        # is what makes a capable same-party agent usable as the catch-all fallback.
        "rank": rank,
        "kinds": kinds if kinds is not None else ["*"],
        "notes": a.get("notes", "") if isinstance(a.get("notes"), str) else "",
        # Base limits; policy layers may only tighten these.
        "allow_tools": a.get("allowTools", DEFAULT_ALLOW_TOOLS),
        "allow_models": _slist(a.get("allowModels"), where, "allowModels", errors),
        "auto_approve": _slist(
            a.get("autoApprove"), where, "autoApprove", errors, CLASS_RE
        )
        or [],
        "always_ask": _slist(a.get("alwaysAsk"), where, "alwaysAsk", errors, CLASS_RE)
        or [],
        "max_question_rounds": a.get("maxQuestionRounds", DEFAULT_ROUNDS),
        "max_turns": a.get("maxTurns", 25),
        "timeout": a.get("timeout", 1800),
        "strict_mcp": a.get("strictMcp", True) is not False,
        "require_party": None,
    }


def _context(a, fallback, where, errors):
    """The context size, or False when it is invalid. None means unset."""
    ctx = a.get("context") or fallback
    if ctx is not None and (
        not isinstance(ctx, int) or isinstance(ctx, bool) or ctx <= 0
    ):
        errors.append(f"{where}: context must be a positive integer")
        return False
    return ctx


def _native_agent(name, a, where, path, errors):
    """A Claude Code agent file the primary assistant runs itself. No CLI process, no egress."""
    forbidden = [k for k in NATIVE_FORBIDDEN if k in a]
    if forbidden:
        errors.append(
            f"{where}: a native agent cannot set {forbidden}. Those fields describe a CLI "
            f"process, and a native agent runs inside the primary assistant."
        )
        return None
    agent_file = a.get("agentFile")
    if not isinstance(agent_file, str) or not NAME_RE.match(agent_file):
        errors.append(
            f"{where}: a native agent needs an agentFile that matches {NAME_RE.pattern} "
            f"(got {agent_file!r})"
        )
        return None
    model = a.get("model")
    if model is not None and (not isinstance(model, str) or not model):
        errors.append(f"{where}: model must be a non-empty string")
        return None
    ctx = _context(a, None, where, errors)
    if ctx is False:
        return None
    return {
        "name": name,
        "backend": "native",
        "agent_file": agent_file,
        "adapter": None,
        "model": model,
        "command": None,
        "base_url": None,
        "config_dir": None,
        "local_provider": None,
        "vendor": None,
        "context": ctx,
        "settings_world_readable": None,
        "settings_path": None,
        "settings_mode": None,
        "has_token": False,
        "layer": path,
        "capabilities": {},
        # The agent runs in the primary assistant's own account, so it is the primary's party.
        "party": "same-party",
    }


def _cli_agent(name, a, where, path, errors, warnings):
    adapter = a.get("adapter")
    if adapter not in ADAPTERS:
        errors.append(
            f"{where}: adapter must be one of {sorted(ADAPTERS)} (got {adapter!r})"
        )
        return None

    cfg_dir = a.get("configDir")
    settings = None
    if isinstance(cfg_dir, str) and cfg_dir:
        cfg_dir = os.path.expandvars(os.path.expanduser(cfg_dir))
        settings = read_settings(os.path.join(cfg_dir, "settings.json"), warnings)

    model = a.get("model") or (settings or {}).get("model")
    if not isinstance(model, str) or not model:
        errors.append(
            f'{where}: needs a "model" (or a configDir whose settings supply one)'
        )
        return None

    base_url = a.get("baseUrl") or (settings or {}).get("base_url")
    local_provider = a.get("localProvider")
    if local_provider and adapter != "codex":
        errors.append(
            f"{where}: localProvider is only meaningful for the codex adapter"
        )
        return None

    # The party is decided from baseUrl, so an endpoint the CLI would not use is a wrong party.
    if base_url and not (ADAPTERS[adapter]["endpoint"] or local_provider):
        errors.append(
            f"{where}: the {adapter} adapter cannot use a baseUrl, so its traffic would go to "
            f"the CLI's own default endpoint"
        )
        return None
    from_settings = (settings or {}).get("base_url")
    if from_settings and base_url != from_settings:
        errors.append(
            f"{where}: baseUrl differs from the endpoint in configDir's settings.json, which "
            f"the CLI would use. Remove one of them"
        )
        return None

    ctx = _context(a, (settings or {}).get("context"), where, errors)
    if ctx is False:
        return None

    return {
        "name": name,
        "backend": "cli",
        "agent_file": None,
        "adapter": adapter,
        "model": model,
        "command": a.get("command") or adapter,
        "base_url": base_url,
        "config_dir": cfg_dir if isinstance(cfg_dir, str) else None,
        "local_provider": local_provider,
        "vendor": a.get("vendor"),
        "context": ctx,
        "settings_world_readable": (settings or {}).get("world_readable"),
        "settings_path": (settings or {}).get("path"),
        "settings_mode": (settings or {}).get("mode"),
        "has_token": (settings or {}).get("has_token", False),
        "layer": path,
        "capabilities": dict(ADAPTERS[adapter]),
    }


def load_agents(path, data, may_define, errors, warnings):
    """Parse this layer's `agents` block. Refuses definition from a committable layer."""
    raw = data.get("agents")
    if raw is None:
        return {}
    if not may_define:
        errors.append(
            f'{path}: this layer is inside a git work tree and may not define "agents". A '
            f"committed manifest that could add an agent would add an egress target to every "
            f"clone. Define it in an uncommittable layer (~/.agents/delegate.json or a workspace "
            f'directory) and narrow here with "allow" instead.'
        )
        return {}
    if not isinstance(raw, dict):
        errors.append(f'{path}: "agents" must be an object keyed by agent name')
        return {}

    out = {}
    for name, a in raw.items():
        where = f"{path}[agents.{name}]"
        if not NAME_RE.match(name):
            errors.append(f"{where}: name must match {NAME_RE.pattern}")
            continue
        if not isinstance(a, dict):
            errors.append(f"{where}: not an object")
            continue
        backend = a.get("backend", "cli")
        if backend not in BACKENDS:
            errors.append(
                f"{where}: backend must be one of {sorted(BACKENDS)} (got {backend!r})"
            )
            continue

        if backend == "native":
            entry = _native_agent(name, a, where, path, errors)
        else:
            entry = _cli_agent(name, a, where, path, errors, warnings)
        if entry is None:
            continue
        rest = _limits(a, where, errors)
        if rest is None:
            continue
        entry.update(rest)
        out[name] = entry
    return out


def tighten(agent, pol, where, errors):
    """Apply one policy block. Every knob moves toward stricter or not at all."""
    if not isinstance(pol, dict):
        errors.append(f"{where}: policy entry must be an object")
        return
    if "allowTools" in pol:
        if not isinstance(pol["allowTools"], str):
            errors.append(f"{where}: allowTools must be a string")
        else:
            agent["allow_tools"] = ",".join(
                sorted(_toolset(agent["allow_tools"]) & _toolset(pol["allowTools"]))
            )
    if "allowModels" in pol:
        v = _slist(pol["allowModels"], where, "allowModels", errors)
        if v is not None:
            agent["allow_models"] = sorted(
                set(v)
                if agent["allow_models"] is None
                else set(agent["allow_models"]) & set(v)
            )
    if "autoApprove" in pol:
        v = _slist(pol["autoApprove"], where, "autoApprove", errors, CLASS_RE)
        if v is not None:
            agent["auto_approve"] = sorted(set(agent["auto_approve"]) & set(v))
    if "alwaysAsk" in pol:
        v = _slist(pol["alwaysAsk"], where, "alwaysAsk", errors, CLASS_RE)
        if v is not None:
            agent["always_ask"] = sorted(set(agent["always_ask"]) | set(v))
    for key, field in (
        ("maxQuestionRounds", "max_question_rounds"),
        ("maxTurns", "max_turns"),
        ("timeout", "timeout"),
    ):
        if key in pol:
            v = pol[key]
            if _is_limit(v, key, where, errors):
                agent[field] = min(agent[field], v)
    if pol.get("strictMcp") is True:
        agent["strict_mcp"] = True
    if "requireParty" in pol:
        v = pol["requireParty"]
        if v not in PARTY_RANK:
            errors.append(f"{where}: requireParty must be one of {sorted(PARTY_RANK)}")
        else:
            cur = agent["require_party"]
            agent["require_party"] = (
                v if cur is None or PARTY_RANK[v] < PARTY_RANK[cur] else cur
            )


def _selftest() -> int:
    """python3 resolve.py --selftest

    The cascade decides which agents a repo may delegate to, so an ordering bug is a SECURITY
    outcome: a repo inherits an agent its own manifest meant to narrow away, and nothing reports
    it. Every check that existed graded the rendered result, which cannot name the layer at fault.

    Deliberately the SAME contract as the other two cascade resolvers
    (register-cross-repo-graph, register-cross-repo-handoff): user/outermost lowest, nearest wins,
    the machine-local layer uncommittable. This one walks ancestors() instead of layer_files()
    because its scope is not anchored to a root, so the shared cases are expressed against that.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        td = os.path.realpath(td)
        home = os.path.join(td, "home")
        deep = os.path.join(td, "ws", "repo", "pkg")
        os.makedirs(home)
        os.makedirs(deep)

        got = ancestors(deep, home)

        # --- order: outermost first, the scope itself last (nearest wins) --------------------
        assert got[-1] == deep, got[-3:]
        assert got.index(os.path.dirname(deep)) < got.index(
            deep
        ), "parents precede children"
        assert got[0] == os.sep or got[0] == home, got[:2]

        # --- every ancestor of the scope is present, none skipped ----------------------------
        cur = deep
        while True:
            assert cur in got, f"missing ancestor {cur}"
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent

        # --- $HOME is always a layer, even when it is nowhere near the scope ------------------
        # It is the uncommittable, machine-local layer — the equivalent of the other two
        # resolvers' "user" layer — so a cascade that omitted it would silently drop personal
        # agent declarations.
        assert home in got, got
        assert (
            got.count(home) == 1
        ), "no layer may appear twice, or it would be applied twice"

        # A $HOME that IS an ancestor is not duplicated, and keeps its natural position.
        inside = ancestors(deep, os.path.join(td, "ws"))
        assert inside.count(os.path.join(td, "ws")) == 1, inside

        # --- the scope itself is a layer -----------------------------------------------------
        assert ancestors(home, home)[-1] == home

        # --- no duplicates anywhere ----------------------------------------------------------
        assert len(got) == len(set(got)), got

    _selftest_backend()
    print("setup-delegate-agent resolve selftest OK")
    return 0


def _selftest_backend() -> None:
    """The `backend` key. A native agent is a Claude Code agent file, not a CLI process."""

    def load(entry):
        errors, warnings = [], []
        out = load_agents("t.json", {"agents": {"w": entry}}, True, errors, warnings)
        return out, errors

    out, errors = load({"backend": "native", "agentFile": "sonnet-high"})
    assert not errors, errors
    w = out["w"]
    assert w["backend"] == "native" and w["agent_file"] == "sonnet-high", w
    assert w["adapter"] is None and w["model"] is None and w["capabilities"] == {}, w
    assert w["command"] is None and w["base_url"] is None, w

    out, errors = load(
        {"backend": "native", "agentFile": "sonnet-high", "model": "m", "rank": 3}
    )
    assert not errors and out["w"]["model"] == "m" and out["w"]["rank"] == 3, errors

    out, errors = load(
        {"backend": "native", "agentFile": "sonnet-high", "adapter": "claude"}
    )
    assert len(errors) == 1 and "adapter" in errors[0] and "w" not in out, errors

    out, errors = load({"backend": "native"})
    assert len(errors) == 1 and "agentFile" in errors[0] and "w" not in out, errors

    out, errors = load({"backend": "native", "agentFile": "Bad Name"})
    assert len(errors) == 1 and "agentFile" in errors[0] and "w" not in out, errors

    out, errors = load({"backend": "remote", "agentFile": "x", "adapter": "claude"})
    assert len(errors) == 1 and "backend" in errors[0] and "w" not in out, errors

    out, errors = load({"adapter": "claude", "model": "m"})
    assert not errors and out["w"]["backend"] == "cli", errors
    assert out["w"]["agent_file"] is None, out["w"]
    out, errors = load({"backend": "cli", "adapter": "claude", "model": "m"})
    assert not errors and out["w"]["backend"] == "cli", errors

    # The party comes from baseUrl, so an adapter that cannot use one may not declare it.
    local = "http://127.0.0.1:9"
    for adapter, ok in (("claude", 1), ("copilot", 1), ("codex", 0), ("gemini", 0)):
        out, errors = load({"adapter": adapter, "model": "m", "baseUrl": local})
        assert bool(errors) != bool(ok), (adapter, errors)
        assert ok or ("baseUrl" in errors[0] and "w" not in out), (adapter, errors)
    out, errors = load(
        {
            "adapter": "codex",
            "model": "m",
            "baseUrl": local,
            "localProvider": "lmstudio",
        }
    )
    assert not errors, "a local provider decides the endpoint, baseUrl only probes it"

    # Zero is no limit to GNU timeout, so it is not the strictest value: it is an error.
    for key in ("timeout", "maxTurns"):
        for bad in (0, -1, True, "60"):
            out, errors = load({"adapter": "claude", "model": "m", key: bad})
            assert errors and key in errors[0] and "w" not in out, (key, bad, errors)
            agent, errors = {"timeout": 60, "max_turns": 5}, []
            tighten(agent, {key: bad}, "t", errors)
            assert errors and key in errors[0], (key, bad)
            assert agent == {"timeout": 60, "max_turns": 5}, agent
    agent, errors = {"max_question_rounds": 3}, []
    tighten(agent, {"maxQuestionRounds": 0}, "t", errors)
    assert not errors and agent["max_question_rounds"] == 0, "no questions is a limit"

    # Claude reads its endpoint from the config dir's settings, so a different baseUrl would name
    # one party and send the traffic to another.
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "settings.json"), "w") as fh:
            json.dump({"env": {"ANTHROPIC_BASE_URL": "https://gw.example"}}, fh)
        entry = {"adapter": "claude", "model": "m", "configDir": td}
        for url, ok in ((None, 1), ("https://gw.example", 1), (local, 0)):
            out, errors = load({**entry, **({"baseUrl": url} if url else {})})
            assert bool(errors) != bool(ok), (url, errors)

    # The full resolution, with a native agent beside a cli agent, must not read cli-only keys
    # off the native one, and must keep the cli agent's own checks.
    import subprocess

    with tempfile.TemporaryDirectory() as td:
        td = os.path.realpath(td)
        scope = os.path.join(td, "scope")
        os.makedirs(scope)
        os.makedirs(os.path.join(td, ".agents"))
        with open(os.path.join(td, MANIFEST), "w") as fh:
            json.dump(
                {
                    "agents": {
                        "nat": {"backend": "native", "agentFile": "sonnet-high"},
                        "cli": {"adapter": "claude", "model": "m"},
                    },
                    "primary": "claude",
                    "policy": {
                        "*": {"allowModels": ["m"], "requireParty": "same-party"}
                    },
                },
                fh,
            )
        r = subprocess.run(
            [
                sys.executable,
                "-I",
                os.path.abspath(__file__),
                "--scope",
                scope,
                "--home",
                td,
            ],
            capture_output=True,
            text=True,
        )
        res = json.loads(r.stdout)
        assert not res["errors"], res["errors"]
        got = {a["name"]: a for a in res["agents"]}
        # A native agent has no model, so a model allowlist cannot admit it.
        assert "cli" in got and "nat" not in got, sorted(got)
        assert got["cli"]["backend"] == "cli", got["cli"]

        with open(os.path.join(td, MANIFEST), "w") as fh:
            json.dump(
                {
                    "agents": {
                        "nat": {"backend": "native", "agentFile": "sonnet-high"},
                    },
                    "policy": {"nat": {"maxTurns": 5, "requireParty": "same-party"}},
                },
                fh,
            )
        r = subprocess.run(
            [
                sys.executable,
                "-I",
                os.path.abspath(__file__),
                "--scope",
                scope,
                "--home",
                td,
            ],
            capture_output=True,
            text=True,
        )
        res = json.loads(r.stdout)
        assert r.returncode == 0 and not res["errors"], (r.stderr, res["errors"])
        n = res["agents"][0]
        assert n["party"] == "same-party" and n["max_turns"] == 5, n
        assert res["default"] == "nat", res["default"]
        assert not res["warnings"], res["warnings"]

        with open(os.path.join(td, MANIFEST), "w") as fh:
            json.dump(
                {
                    "agents": {
                        "nat": {
                            "backend": "native",
                            "agentFile": "sonnet-high",
                            "kinds": ["review"],
                            "autoApprove": ["docs"],
                        },
                    },
                },
                fh,
            )
        r = subprocess.run(
            [
                sys.executable,
                "-I",
                os.path.abspath(__file__),
                "--scope",
                scope,
                "--home",
                td,
            ],
            capture_output=True,
            text=True,
        )
        res = json.loads(r.stdout)
        assert r.returncode == 1 and "autoApprove" in res["errors"][0], res["errors"]


def main() -> int:  # noqa: C901
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", required=True)
    ap.add_argument(
        "--home", default=os.environ.get("DELEGATE_HOME") or os.path.expanduser("~")
    )
    args = ap.parse_args()

    scope = os.path.realpath(args.scope)
    errors, warnings, layers, narrowed = [], [], [], []
    agents, never, policies = {}, list(BUILTIN_NEVER), []
    allow, default, default_layer = None, None, None
    primary, primary_layer = None, None
    mode, mode_layer = None, None

    for d in ancestors(scope, args.home):
        f = os.path.join(d, MANIFEST)
        present = os.path.isfile(f)
        committable = in_git_worktree(d) if present else False
        if present:
            layers.append({"dir": d, "file": f, "committable": committable})
        if not present:
            continue
        try:
            data = json.load(open(f))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{f}: invalid JSON ({e})")
            continue
        if not isinstance(data, dict):
            errors.append(f"{f}: expected a JSON object")
            continue
        if data.get("version", 1) != 1:
            warnings.append(
                f"{f}: unknown version {data.get('version')!r} — parsing as version 1"
            )

        agents.update(load_agents(f, data, not committable, errors, warnings))

        v = _slist(data.get("neverDelegate"), f, "neverDelegate", errors)
        if v:
            never.extend(v)
        if data.get("allow") is not None:
            v = _slist(data.get("allow"), f, "allow", errors, NAME_RE)
            if v is not None:
                s = set(v)
                allow = s if allow is None else (allow & s)
                narrowed.append({"file": f, "allow": sorted(s)})
        if isinstance(data.get("default"), str):
            default, default_layer = data["default"], f
        if isinstance(data.get("primary"), str):
            primary, primary_layer = data["primary"], f
        if isinstance(data.get("mode"), str):
            if data["mode"] not in ("manual", "auto", "off"):
                errors.append(f'{f}: mode must be "manual", "auto" or "off"')
            else:
                # A nearer layer may only make delegation MORE restrictive, same as every other
                # knob: off beats manual beats auto.
                order = {"auto": 0, "manual": 1, "off": 2}
                mode = (
                    data["mode"]
                    if mode is None or order[data["mode"]] > order[mode]
                    else mode
                )
                mode_layer = f
        if isinstance(data.get("policy"), dict):
            policies.append((f, data["policy"]))

    # Party depends on the primary assistant, so it is computed after every layer has been read.
    primary_vendor = ADAPTERS.get(primary, {}).get("vendor") if primary else None
    if primary and primary not in ADAPTERS:
        warnings.append(
            f"primary {primary!r} is not a known adapter — party falls back to third-party"
        )
    for a in agents.values():
        if a["backend"] == "native":
            continue  # set at load: a native agent is always same-party
        a["party"] = classify_party(
            a["base_url"],
            a["adapter"],
            a["vendor"],
            primary_vendor,
            a["local_provider"],
        )

    # Narrowing after every layer, so `allow` is the intersection of all of them.
    if allow is not None:
        for name in sorted(allow):
            if name not in agents:
                warnings.append(
                    f"allow lists {name!r}, which no layer defines — it grants nothing"
                )
        dropped = sorted(set(agents) - allow)
        for name in dropped:
            agents.pop(name)
        if dropped:
            narrowed.append({"effect": "dropped", "agents": dropped})
        if not agents:
            errors.append(
                "the allow lists intersect to nothing — no agent is permitted here"
            )

    for f, pol in policies:
        for key, block in pol.items():
            targets = (
                agents.values()
                if key == "*"
                else [agents[key]] if key in agents else []
            )
            for a in targets:
                tighten(a, block, f"{f}[policy.{key}]", errors)

    for a in list(agents.values()):
        rp = a["require_party"]
        if rp and PARTY_RANK[a["party"]] > PARTY_RANK[rp]:
            narrowed.append(
                {
                    "effect": "party",
                    "agent": a["name"],
                    "required": rp,
                    "actual": a["party"],
                }
            )
            agents.pop(a["name"])
            continue
        if a["allow_models"] is not None and a["model"] not in a["allow_models"]:
            narrowed.append(
                {
                    "effect": "model",
                    "agent": a["name"],
                    "model": a["model"],
                    "allowed": a["allow_models"],
                }
            )
            agents.pop(a["name"])
            continue
        unknown = [
            k
            for k in a["auto_approve"]
            if "*" not in a["kinds"] and k not in a["kinds"]
        ]
        if unknown:
            errors.append(
                f"{a['name']}: autoApprove names {unknown!r}, which are not in this agent's kinds "
                f"{a['kinds']!r}. Pre-approving a kind an agent does not serve would dispatch "
                f"unprompted work to an agent that was never assessed for it."
            )
        if a["backend"] == "native":
            continue  # no adapter capabilities and no settings file to check
        # A capability that cannot be enforced must be visible, not assumed.
        if a["capabilities"]["schema"] == "none":
            warnings.append(
                f"{a['name']}: the {a['adapter']} adapter cannot force an output schema, so "
                f"ask-back is best-effort — a blocked sub-agent may return prose instead of a question"
            )
        if a["capabilities"]["tools"] == "kind" and _toolset(a["allow_tools"]):
            warnings.append(
                f"{a['name']}: the {a['adapter']} adapter scopes by permission kind (shell, write, "
                f"url), not by tool name — {a['allow_tools']!r} is mapped onto those kinds, not "
                f"enforced tool-by-tool"
            )
        if a["capabilities"]["tools"] == "coarse" and _toolset(a["allow_tools"]):
            warnings.append(
                f"{a['name']}: the {a['adapter']} adapter has sandbox levels, not a per-tool "
                f"allowlist — {a['allow_tools']!r} is approximated, not enforced tool-by-tool"
            )
        if a["settings_world_readable"]:
            warnings.append(
                f"{a['settings_path']} is mode {a['settings_mode']} and holds a token "
                f"— group/world readable. Consider: chmod 600 {a['settings_path']}"
            )

    # Default selection. A repo that narrows away the machine-wide default is the NORMAL case,
    # not a misconfiguration, so fall back rather than erroring — and say which layer caused it.
    default_reason = None
    if default is not None and default not in agents:
        if len(agents) == 1:
            only = next(iter(agents))
            default_reason = (
                f"{default!r} (set by {default_layer}) is not permitted here; "
                f"fell back to the only permitted agent {only!r}"
            )
            default = only
            default_layer = "fallback"
        else:
            errors.append(
                f"default {default!r} (set by {default_layer}) is not permitted here, and "
                f"{len(agents)} agents remain — declare a default in this scope"
            )
            default = None
    if default is None and len(agents) == 1:
        default, default_layer = next(iter(agents)), "implicit"

    seen = set()
    json.dump(
        {
            "scope": scope,
            "layers": layers,
            "primary": primary,
            "primary_layer": primary_layer,
            "primary_vendor": primary_vendor,
            "agents": sorted(agents.values(), key=lambda a: a["name"]),
            "default": default,
            "default_layer": default_layer,
            "default_reason": default_reason,
            # The ladder: try lower ranks first. Ties break by name so the order is stable across runs.
            "prefer": [
                a["name"]
                for a in sorted(agents.values(), key=lambda x: (x["rank"], x["name"]))
            ],
            "mode": mode or "manual",
            "mode_layer": mode_layer,
            "never_delegate": [n for n in never if not (n in seen or seen.add(n))],
            "narrowed": narrowed,
            "warnings": warnings,
            "errors": errors,
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 1 if errors else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    raise SystemExit(main())
