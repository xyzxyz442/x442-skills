# Unity

Part of [setup-project-tooling](../SKILL.md). Read it when Step 1 detects Unity.

When Step 1 detects Unity, apply the common base with the guards below, then every fragment in this
section. Two base steps are **unsafe on a Unity repo** — never regenerate the `.gitignore` body from
the base templates, and never replace an existing `.gitattributes` (rules below). The verifier
grades a Unity repo in section 5b.

Targets a Unity 6 project (URP or otherwise). Unity imports only `Assets/` and `Packages/`, so the
Node-rooted base sits beside it without interference; the work is stopping the base from fighting
Unity's own conventions: 4-space C#, Editor-owned YAML, `*.meta` files that **must** be committed,
and generated folders that must not be.

- **Detect** → `ProjectSettings/ProjectVersion.txt` + `Assets/` (+ `Packages/manifest.json`), ahead
  of the C# row. See [Step 1](../SKILL.md#step-1--detect-the-language-recommend-the-category-confirm). Unity is
  a language, not a category: the category is usually **other**; confirm it as usual.
- **Stop on the two shapes this module does not cover** — say which one matched, apply the common
  base with the two Unity guards from the banner, and apply no Unity or other-language fragment:
  - **Mixed repo** — the Unity markers plus a second language's project file at the root
    (`pyproject.toml`, `tsconfig.json`, or a `package.json` the skill did not create). Their
    `.gitignore` templates over-match each other (listed under `.gitignore` below), so there is no
    safe union yet.
  - **UPM package repo** — a root `package.json` next to an `*.asmdef` (usually under `Runtime/` or
    `Editor/`) and no `ProjectSettings/`: the repo **is** a Unity package, and that `package.json`
    is its [package manifest](https://docs.unity.com/en-us/engine/current/manual/packages-list/cus-pkg-lp/cus-pkg-development/cus-pkg-manifest/upm-manifest-pkg), not npm's.
    Never merge dev dependencies or scripts into it.
- **`.gitignore`** → the body is the base **plus the `unity` template** — do not append `node,yarn`
  or `python,virtualenv` for the root `package.json` the skill creates:

  ```bash
  curl -sS "https://www.toptal.com/developers/gitignore/api/linux,macos,dotenv,windows,sonarqube,visualstudiocode,unity"
  ```

  Then append the constant tail and a single `node_modules/` line (the root `package.json` makes
  one appear; the `node` template that normally carries it is deliberately not added).
  Toptal's `unity` template trails the upstream
  [`Unity.gitignore`](https://github.com/github/gitignore/blob/main/Unity.gitignore) — it lacks
  `*.slnx`, `*.log`, `mono_crash.*`, and `*.DotSettings.user`, among others — so add at least those
  four lines after it. If the body ever moves to upstream's `Unity.gitignore`, drop this
  supplement.

  **If the existing `.gitignore` already carries Unity rules, do not regenerate.** Treat it as
  Unity-aware when it ignores both `Library` and `UserSettings` (any anchoring or case form, such as
  `/[Ll]ibrary/`), or opens with the upstream `Unity.gitignore` header. Then append only the missing
  lines of the constant tail plus `node_modules/`, line-merged as in the base rules above — never
  drop or reorder what is there. The base rule that replaces a `.husky` ignore with `.husky/_` still
  applies.

  Check the two base patches against Unity before re-applying them:

  - `[Ss]cripts` → `# [Ss]cripts` only ever applies when the `virtualenv` template is present, and
    a Unity repo does not add it, so there is nothing to patch. The check that matters is the
    result: `Assets/Scripts/` must not be ignored. The path check under **Verification** below
    prints nothing when it is not.
  - `MANIFEST` → `/MANIFEST` comes from the `python` template and is harmless here. Leave it
    anchored if it is present; `Packages/manifest.json` is not matched either way.

  **Templates a Unity repo must not receive**, each for a reason found in the generated body:
  `virtualenv` (unanchored `[Bb]in`, `[Ii]nclude`, `[Ll]ib`, `[Ll]ocal` swallow plugin folders),
  `python` (unanchored `lib/`, `build/`), and toptal's `csharp` / `visualstudio` (an unanchored
  `*.meta` — which silently drops Unity's meta files — plus unanchored `[Bb]in/`, `[Oo]bj/`,
  `[Ll]og/`). A mixed Unity-plus-Python repo is therefore an open question, not a union of the two.

- **`.gitattributes`** → [`assets/gitattributes-unity`](../assets/gitattributes-unity) is the upstream
  [`Unity.gitattributes`](https://github.com/gitattributes/gitattributes/blob/master/Unity.gitattributes)
  verbatim (MIT, header kept), wrapped in two marked x442 blocks. The **x442 prefix** comes first:
  `* text=auto eol=lf` and `*.bat text eol=crlf`, as in the base asset. The **x442 layer** comes
  after: `eol=lf` pins for `*.sh`, `*.bash`, `*.zsh`, and the hook names, plus
  `linguist-generated -diff` on the lockfiles. Upstream's body sits between the two markers.
  - **Greenfield:** copy the asset wholesale in place of the base `assets/gitattributes`.
  - **Existing Unity `.gitattributes`:** never replace it. Insert the prefix lines at the **top**
    when the file declares no `*` text rule, and append the layer lines it lacks. Skip any pattern
    it already declares.
  - **Existing non-Unity `.gitattributes` on a Unity repo:** keep it, then add the prefix at the top
    and append the upstream body for the patterns it lacks, and report the merge. The `[attr]`
    macros only work in a top-level file, so they must land in the root `.gitattributes`.

  **Every text file is LF, on every platform** — by decision, so a Windows clone never checks
  files out as CRLF. The prefix must stay **above** upstream's rules, because a later line overrides
  an earlier one for the same attribute. Placed after them, `* text=auto` turns upstream's `-text`
  on the LFS binaries and its explicit `text` on `*.cs` back into `text=auto` (verified with
  `git check-attr`). An existing `*` text rule without `eol=lf` is a deliberate team choice and
  the base rule applies: never rewrite it, report it instead. Adding the prefix to a repo that
  already holds CRLF content rewrites those files at the next checkout, so size it and offer
  `git add --renormalize .` as its own commit, exactly as under the base
  [`.gitattributes`](../SKILL.md#gitattributes) rules.

  **Git LFS is opt-in.** Upstream routes images, audio, models, video, and archives through LFS,
  and committing files through it cannot be undone without a history rewrite. Ask before applying
  the file, and say so in the question. Every LFS line goes through the one `[attr]lfs` macro, so
  the answer is a one-line edit and the upstream body otherwise stays verbatim:

  - **Declined (the default):** replace the macro line with `[attr]lfs -diff -merge -text`. Those
    files are then plain binaries — `git check-attr filter -- Assets/x.png` reports `unspecified`.
  - **Accepted:** keep the macro, confirm `git-lfs` is installed and the host has LFS storage, then
    run `git lfs install --local`. With `core.hooksPath` at `.husky/`, it writes its four hooks into
    `.husky/` (git-lfs 3.8.1, verified), where they are committed like the rest. If `.husky/post-commit`
    already exists — `setup-graph-hooks` writes one — it writes `pre-push` and `post-checkout`, then
    exits 2 **without** `post-commit` or `post-merge`. Do not pass `--force`; it overwrites the graph
    refresh. Append `git lfs post-commit "$@"` to the existing `post-commit`, write `post-merge` from
    `git lfs update --manual`, and check all four exist. A push without `pre-push` sends pointers
    with no objects.

- **lint-staged** → merge [`assets/lintstaged/unity.json`](../assets/lintstaged/unity.json):
  `"*.{uss,tss}": "prettier --write"` on top of the base glob. Prettier globs only — there is no C#
  step, by decision (see [Decided](#decided-unity)). `*.uss` and `*.tss` are CSS dialects that
  prettier cannot infer, so this fragment **requires** the `.prettierrc` override below; without it prettier fails on every
  staged `.uss` with "No parser could be inferred".
- **prettier** → write the base `.prettierrc`, then add one `overrides` entry so the UI Toolkit
  stylesheets parse as CSS:

  ```json
  {
    "files": ["*.uss", "*.tss"],
    "options": { "parser": "css" }
  }
  ```

  Concatenate [`assets/prettierignore-unity`](../assets/prettierignore-unity) onto the base
  `.prettierignore`. It adds the generated folders, `ProjectSettings/`, Unity's serialized YAML
  extensions, the Editor-written JSON (`*.inputactions`, `*.shadergraph`, `*.shadersubgraph`,
  `Packages/packages-lock.json`), `Assets/Plugins/`, and the root `.gitattributes`. Serialized YAML is ignored rather than
  formatted because the Editor emits custom `%TAG` lines and trailing spaces on empty values, and
  rewrites the file in its own style on the next save — a formatter and the Editor would take turns
  undoing each other. `*.meta` is on the same list. `.gitattributes` is there because the base
  `.prettierrc` loads `prettier-plugin-sh`, which claims the file and collapses upstream's column
  alignment, so `prettier --check .` fails on the verbatim file.

  A fresh project fails `prettier --check .` before anyone edits it: the URP template ships
  `.vscode/launch.json` and `Assets/TutorialInfo/StyleSheets/*.uss` unformatted. lint-staged
  formats `launch.json` when the tooling commit stages it. The stylesheets are not staged, so after
  the tooling commit run `<pm> run format:fix` once and commit the result as its own `style` commit.

  A Unity repo that already has a prettier config keeps it, with two adjustments. Line-merge the
  base asset's `pnpm-lock.yaml` and `.agents/handoff/**/*.md` entries into its `.prettierignore`
  (else lint-staged reformats the lockfile and the board docs), plus `.mcp.json` when the repo has
  one (`code-review-graph install` and `portable-mcp.py` rewrite it). Then format the copied
  `commitlint.config.mjs` with the repo's own prettier: the asset is formatted with this skill's
  single-quote config, so `prettier --check .` fails on it otherwise.

- **editorconfig** → append [`assets/editorconfig/unity`](../assets/editorconfig/unity) to the base:
  C# at 4 spaces, UTF-8 BOM, and Allman braces with Unity-friendly .NET rules; shaders at 4;
  serialized YAML left alone (no trailing-space trim, no final-newline); Editor-written JSON at 4;
  the generated MSBuild and solution files noted. The base's 2-space default, markdown, JSON/YAML,
  and shell rules stay.
- **vscode** → deep-merge [`assets/vscode/unity.json`](../assets/vscode/unity.json) over
  [`assets/vscode/base.json`](../assets/vscode/base.json) with **two base keys skipped**:
  `editor.defaultFormatter: esbenp.prettier-vscode` and `editor.tabSize: 2`. Both are global, so
  they would put prettier on `.cs` files and force 2-space indent on C#, fighting the C# extension
  and the `.editorconfig` above. The fragment sets formatters **per language** instead — `[csharp]`
  → `ms-dotnettools.csharp`; `json`, `jsonc`, `yaml`, `markdown`, and `css` → prettier — maps `*.uss`/`*.tss` to `css`, and hides `*.meta` and the generated folders in the
  explorer. `editor.formatOnSave` still comes from the base. If an existing `settings.json` already
  holds either skipped key, report it as a conflict and leave it; do not delete it silently.
  `dotnet.defaultSolution` names the solution file Unity generates, so it is project-specific and
  **not** in the fragment. When a `.sln` / `.slnx` exists, tell the user the key is available; do
  not write it. The URP template already ships `.vscode/settings.json` with this key and its own
  `files.exclude`. Keep the key, and union the fragment's `files.exclude` entries into the
  template's.
- **extensions** → `visualstudiotoolsforunity.vstuc`, `ms-dotnettools.csdevkit`,
  `ms-dotnettools.csharp`, `editorconfig.editorconfig`, `esbenp.prettier-vscode`.
- **Root `package.json` and `node_modules/`** → safe. Unity compiles and imports only `Assets/` and
  `Packages/`, so a root `package.json`, `node_modules/`, `scripts/`, and `.husky/` are invisible to
  it and need no `.meta` files. Keep them out of `Assets/`: anything under it is imported, and
  gets a `.meta`. `node_modules/` must be gitignored (the `.gitignore` rule above). **`Packages/manifest.json`
  is Unity's package manifest, not npm** — never merge dev dependencies into it, never detect a
  package manager from it, and never let the base's "create a minimal `package.json`" step touch
  `Packages/`. The same goes for `Packages/packages-lock.json`.
- **Verification** → `verify-project-tooling.sh` section **5b** detects Unity and fails when
  `Library/` or `UserSettings/` is not ignored, when `*.meta` or `Assets/Scripts/` is ignored, when
  `Packages/manifest.json` carries npm keys, or when binaries route through LFS with no
  `git lfs pre-push` hook. It warns when `*.cs` is not LF, when a `*` text rule placed after the
  Unity rules strips `-text` from the binaries, on a missing `unityyamlmerge`, on a missing LFS
  `post-checkout` / `post-commit` / `post-merge`, on a mixed repo, and on a UPM package repo.
  Spot-check what it does not cover: `git check-ignore --no-index -v` prints a match for `Temp/x`
  and `node_modules/x` and nothing for `Packages/manifest.json` or `scripts/husky.sh`, and
  `prettier --check .` passes without touching a `.prefab`, `.meta`, `.asset`, or `ProjectSettings/`
  file.

### Decided (Unity)

Settled 2026-11-05; do not reopen these without the user.

- **No C# formatter in the hooks.** The `.editorconfig` fragment and the C# extension format on
  save, and the hooks stay Node-only. `csharpier` was rejected because it adds a .NET SDK and
  overrides the Allman and brace rules the fragment encodes. `dotnet format` was rejected because
  it needs the `.sln`/`.slnx` that Unity generates on demand and gitignores, which is missing on a
  fresh clone and in CI.
- **Git LFS is opt-in**, applied as the one-line macro edit under `.gitattributes` above.
- **Every text file is LF** — `* text=auto eol=lf` in the x442 prefix, above upstream's rules, so
  a Windows clone never converts to CRLF. Reversed 2026-11-05 from "pin scripts and hooks only".
- **Supported since payload 8** (2026-11-19), after an end-to-end run on a fresh Unity 6000.6.8f1
  URP project: Editor open, scene save and close left every tooling file untouched. An install at
  payload 7 or earlier is told it is behind; re-running the skill changes nothing on a non-Unity
  repo.
- **Unity is a language, not a category.** Category only sets the release-it default, and Unity has
  no release shape of its own.
- **v1 covers a plain Unity project only.** Mixed repos and UPM package repos are detected and
  stopped (under **Detect** above); each needs its own design before it is supported.
- **No shell formatter in the VS Code fragment.** `[shellscript]` → prettier needs
  `prettier-plugin-sh`, which a Unity repo with its own `.prettierrc` does not have, so the
  fragment leaves shell files alone.
- **Graph ignore rules for Unity belong to `setup-graph-hooks`**, not to this module. It detects
  Unity itself and appends its own block, so the rules land whichever skill runs first, and in
  repos that never run this one.
