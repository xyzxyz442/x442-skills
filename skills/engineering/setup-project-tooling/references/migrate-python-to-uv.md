# Migrating a Python project to uv

Part of [setup-project-tooling](../SKILL.md). Read it when a Python project is managed by pip, pip-tools, Pipenv or Poetry, its CI installs with pip or pipx, or `scripts/py-tool.sh` is from payload 9 or earlier.

Every Python tool this skill wires runs through uv ([Python → Toolchain](python.md)). A project whose
own dependencies are still managed by pip, pip-tools, Pipenv or Poetry keeps a second installer
beside it, and its CI usually installs with pip. Detect it, then **always prompt** to migrate —
never migrate silently.

**Detect** — any one of these is enough:

| Signal              | Where                                                                                                                                                                                                                                                  |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| pip                 | `setup.py`, or `requirements*.txt` / `setup.cfg` in a repo with Python code, and no `uv.lock`                                                                                                                                                          |
| pip-tools           | `requirements*.in`, and no `uv.lock`                                                                                                                                                                                                                   |
| Pipenv              | `Pipfile` or `Pipfile.lock`, and no `uv.lock`                                                                                                                                                                                                          |
| Poetry              | `poetry.lock`, or a `[tool.poetry]` table in `pyproject.toml`, and no `uv.lock`                                                                                                                                                                        |
| CI                  | a `.github/workflows/*.yml` that runs `pip install`, `python -m pip`, `pipx`, `poetry install` or `pipenv install` (even beside `astral-sh/setup-uv`), or `actions/setup-python` without `astral-sh/setup-uv`. Comment lines and `uv pip` do not count |
| Old tooling payload | `scripts/py-tool.sh` from payload 9 or earlier, which still falls back to pipx and a pip-built `.venv`; the verifier warns `python.uv_runner`                                                                                                          |

A `uv.lock` means the project is already on uv. A `requirements.txt` beside it is usually a
`uv export` for a container image, so leave it. PDM (`pdm.lock`), Hatch environments and conda
(`environment.yml`) are outside what the converter handles: name them in the question and leave them
alone. The old tooling payload needs no converter — applying the [Python](python.md) module again
replaces `scripts/py-tool.sh` and `initialize.sh`.

**Prompt.** In Claude Code use `AskUserQuestion`, listing what was found:

- **Migrate to uv (Recommended)** — convert the project, switch CI to uv, and remove the old
  manager's files.
- **Keep the current setup** — leave it untouched; the rest of the skill still runs, and the
  verifier keeps warning `python.uv_project`, `python.uv_runner` or `ci.python_uv`.

State the behaviour changes in the question: the old manager's files go (`requirements*.txt`,
`requirements*.in`, `Pipfile*`, `poetry.lock`, the `[tool.poetry]` tables), `pip install -r
requirements.txt` stops working, and every developer and CI runner then needs uv.

**Migrate.** Start from a clean working tree, so `git restore .` undoes a bad run. The converter is
[migrate-to-uv](https://github.com/mkniewallner/migrate-to-uv), run through `uvx` at a pinned
version:

1. **pip with no `pyproject.toml`** — write a stub first, with a name and a version only:

   ```toml
   [project]
   name = "REPO_NAME"
   version = "0.1.0"
   ```

   Without a `pyproject.toml` the converter writes an empty project name and aborts. Do **not** use
   `uv init --bare` for the stub: it writes `dependencies = []`, the converter keeps existing
   `[project]` fields, and the `requirements.txt` dependencies are dropped while the file is
   deleted.

2. **Preview** — `uvx migrate-to-uv@0.12.0 --dry-run`. It prints the `pyproject.toml` it would write
   and changes nothing. Check that every package in the old files is in `dependencies` or a
   dependency group. When one is missing, stop and report it; do not convert.
3. **Convert** — `uvx migrate-to-uv@0.12.0`. It writes `[project]`, the dependency groups (dev
   requirements become the `dev` group) and `uv.lock`, keeps the locked versions, and removes the
   old manager's files. When more than one manager is detected, name the one to convert with
   `--package-manager pip|pip-tools|pipenv|poetry`.
4. **Check** — `uv sync --locked`, then the project's tests through `uv run` (for example
   `uv run pytest`). A failure here is a reason to `git restore .` and report, not to patch around.
5. **CI** — in each flagged workflow, replace `actions/setup-python` and `pip install …` with
   `astral-sh/setup-uv` pinned to a release tag, then `uv sync --locked`; run commands through
   `uv run`, and `pipx run TOOL` through `uvx TOOL`. uv fetches the interpreter that
   `requires-python` asks for, so no separate Python setup step is needed. See uv's
   [GitHub Actions guide](https://docs.astral.sh/uv/guides/integration/github/).
6. **Elsewhere** — a `Dockerfile`, `Makefile` or README that still runs pip: name it in the summary
   and offer the change; do not rewrite it unasked.
7. **Commit** the migration on its own, for example `build(deps): migrate the project to uv`, then
   run `./initialize.sh full` so the new environment is built.
