# Node / TypeScript (strict)

Part of [setup-project-tooling](../SKILL.md). Read it when Step 1 detects Node/TypeScript.

- **lint-staged** → merge [`assets/lintstaged/nodejs.json`](../assets/lintstaged/nodejs.json):
  `"*.{js,jsx,ts,tsx}": ["prettier --write", "eslint --fix", "eslint"]` (format, autofix, then a
  final lint that fails on anything unfixable).
- **lint scripts** → add a check-only `lint` and a mutating `lint:fix`, scoped to the code
  directories that actually exist among `src`, `apps`, `libs`, `test`, `tests`, `__tests__`:

  ```json
  {
    "scripts": {
      "lint": "eslint \"{src,apps,libs,test}/**/*.ts\" --no-error-on-unmatched-pattern",
      "lint:fix": "eslint \"{src,apps,libs,test}/**/*.ts\" --fix --no-error-on-unmatched-pattern"
    }
  }
  ```

  With one directory the brace glob collapses to `eslint "src/**/*.ts"`. Keep `--fix` out of `lint`:
  a CI job running a self-fixing lint repairs the violation in the runner and reports a pass, so the
  error never reaches anyone. Both are manual and CI entry points, not hook steps — lint-staged
  already runs `eslint --fix` then `eslint` on staged files, so a whole-repo pass on commit would
  only fail you for pre-existing errors in files you did not touch.

  Unlike prettier, eslint keeps an explicit glob: `.prettierignore` has no eslint equivalent that
  this skill owns, and the skill reuses whatever eslint config the repo already has rather than
  imposing one.

- **editorconfig** → append [`assets/editorconfig/nodejs`](../assets/editorconfig/nodejs).
- **vscode** → merge [`assets/vscode/nodejs.json`](../assets/vscode/nodejs.json) (workspace TS SDK,
  semicolons, eslint fix-on-save).
- **TypeScript strict** → ensure `compilerOptions.strict` is `true` in `tsconfig.json`. Greenfield:
  create a minimal `tsconfig.json` with `"strict": true`. **Existing** project: set the flag, then
  **report** that enabling strict may surface pre-existing type errors, and offer to relax individual
  flags (`strictNullChecks`, `noImplicitAny`, …) rather than forcing a clean compile in one step.
- **extensions** → `dbaeumer.vscode-eslint`, `esbenp.prettier-vscode`; add
  `bradlc.vscode-tailwindcss` only if Tailwind is detected.
- **Frameworks:** NestJS and Next.js are framework touches on this module, not separate modules — the
  eslint/prettier config and extensions above cover both. Reuse the project's existing eslint setup
  if present rather than imposing one; TS projects also need `eslint` and its config as devDeps.
