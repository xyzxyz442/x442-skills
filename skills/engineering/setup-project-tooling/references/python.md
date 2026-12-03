# Python

Part of [setup-project-tooling](../SKILL.md). Read it when Step 1 detects Python, or `*.sql` files sit beside Python (the stream add-on).

- **Tool resolver** → copy [`assets/py-tool.sh`](../assets/py-tool.sh) to `scripts/py-tool.sh` and mark
  it executable. ruff and black (and, for stream, sqlfluff) are **not** npm packages, and how they
  are installed varies per machine, so every Python command goes through this one resolver. It runs
  tools through uv only:

  | Order | Runner        | Notes                                  |
  | ----- | ------------- | -------------------------------------- |
  | 1     | `uvx`         | ephemeral, cached, exact version       |
  | 2     | `uv tool run` | when only the `uv` binary is on `PATH` |

  Without either, it fails with the uv install command rather than a confusing "command not found"
  inside a git hook. Payload 9 and earlier also tried `pipx run` and a pip-built `.venv`. Payload
  10 removed both, and the `--spec` option that only fed that `.venv`. **Each tool's
  version has one source.** A uv project can list ruff or black in
  a dependency group, for the `.venv` and the editor, and `uv.lock` then locks it. In that case
  `py-tool.sh` takes the locked version. The hooks and the `.venv` then run the same version, and
  Renovate's lockfile maintenance moves both together. Otherwise the pins in `py-tool.sh` apply.
  `package.json` and `.lintstagedrc.json` name the tool only, so neither source is repeated in a
  config file that could silently disagree. A `py-tool.sh` from payload 8 or earlier
  ignores `uv.lock`; `verify-project-tooling.sh` fails `python.lint_pins_follow_lock` on such a
  repo when its lock holds a lint tool.

- **lint + format scripts** → ruff lints, black formats, and prettier still owns everything that is
  not Python:

  ```json
  {
    "scripts": {
      "lint": "scripts/py-tool.sh ruff check .",
      "lint:fix": "scripts/py-tool.sh ruff check --fix .",
      "format": "prettier --check . && scripts/py-tool.sh black --check .",
      "format:fix": "prettier --write --list-different . && scripts/py-tool.sh black ."
    }
  }
  ```

- **lint-staged** → merge [`assets/lintstaged/python.json`](../assets/lintstaged/python.json):
  `"*.{py,ipynb}": ["scripts/py-tool.sh ruff check --fix", "scripts/py-tool.sh black"]`. lint-staged
  appends the staged paths to each command and re-stages what they rewrite, so neither command names
  a path of its own — a whole-repo `black .` here would reformat files you never staged.
- **editorconfig** → append [`assets/editorconfig/python`](../assets/editorconfig/python) (`*.py`,
  `*.ipynb` → 4-space).
- **vscode** → merge [`assets/vscode/python.json`](../assets/vscode/python.json) (Pylance analysis,
  `[python]` → black-formatter). It deliberately sets **no** tool paths: with uvx there is no
  stable executable path to point at, so the extensions resolve from the interpreter the user selects.
- **extensions** → `ms-python.python`, `ms-python.black-formatter`.

## Python (stream)

Python plus a Flink-SQL add-on. It is an **add-on, not a flavour of Python**: apply it in addition to
the Python module only when `*.sql` files are present. A Flink project with no SQL files is plain
Python and gets nothing from this section.

- **lint-staged** → merge
  [`assets/lintstaged/python-stream.json`](../assets/lintstaged/python-stream.json): `sqlfluff fix` then
  `sqlfluff lint` on `*.sql`, through `scripts/py-tool.sh`.
- **format scripts** → append the SQL pass to the Python module's scripts:
  `format` gains `&& scripts/py-tool.sh sqlfluff lint . --config .sqlfluff`, `format:fix` gains
  `&& scripts/py-tool.sh sqlfluff fix . --config .sqlfluff`. Both take an explicit `.` — `sqlfluff
lint` with no path has nothing to lint.
- **config** → copy [`assets/sqlfluff`](../assets/sqlfluff) to `.sqlfluff` (dialect `flink`). `.sqlfluff`
  is the **single source** of the dialect and no command passes `--dialect`, so switching engine
  (flink / ansi / bigquery / …) is a one-file edit that cannot drift out of sync with the scripts.
- **vscode** → merge
  [`assets/vscode/python-stream.json`](../assets/vscode/python-stream.json) (config path only; the
  executable path is omitted for the same reason as the Python module).
- **extensions** → `sqlfluff.sqlfluff`.
