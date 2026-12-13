# Changelog

## [0.26.0](https://github.com/xyzxyz442/x442-skills/compare/v0.25.0...v0.26.0) (2026-12-13)

### 🚀 Features

- **feature:** activate antigravity hooks in setup-graph-hooks ([1d39787](https://github.com/xyzxyz442/x442-skills/commit/1d397875004984bf8296627f4ce5d4119847b59c))
- **feature:** add a repo-owned commit-msg hook point to the husky dispatcher ([1db5f66](https://github.com/xyzxyz442/x442-skills/commit/1db5f663421ebbd8bef5a1e163aecd81d8af742a))
- **feature:** add the check-skill emoji, link and destructive-command rules ([38d60cb](https://github.com/xyzxyz442/x442-skills/commit/38d60cb1c85c9a6b8c5ccf790a56dd2e6ead86f2))
- **feature:** add the check-skill sentence-length and banned-word rules ([242015c](https://github.com/xyzxyz442/x442-skills/commit/242015c99a9376f9650d81d3e82e184286a31750))
- **feature:** add the check-skill skill and its verifier ([23ef113](https://github.com/xyzxyz442/x442-skills/commit/23ef113133bde1d2e4e1a03ba14ff8e5ce14283f))
- **feature:** add the check-skill tier 0 core with a two-way baseline ([887694f](https://github.com/xyzxyz442/x442-skills/commit/887694f69e5cfb42c135f463c0281039010ceefc))
- **feature:** add the governance block splice and installer ([3efdb53](https://github.com/xyzxyz442/x442-skills/commit/3efdb537cbfb8464ebbc24ec3f55141330532759))
- **feature:** add the initial-project governance payload ([7d6af17](https://github.com/xyzxyz442/x442-skills/commit/7d6af178cdba6b2d977abcf8ead15072bcf81e5a))
- **feature:** install and verify antigravity in setup-handoff ([ff19d34](https://github.com/xyzxyz442/x442-skills/commit/ff19d346a51b6c7c82757b3c92ca49a7a3fb5714))
- **feature:** install the governance block from initial-project ([af07e21](https://github.com/xyzxyz442/x442-skills/commit/af07e21251b2f2cc3bf6266b9dc5495c31803ea6))
- **feature:** make the handoff hook speak antigravity ([093a0cb](https://github.com/xyzxyz442/x442-skills/commit/093a0cbe497ff87a74fc8c3030121af9ba509ec1))
- **feature:** read and write the antigravity hook protocol in graph-hooks ([30a5334](https://github.com/xyzxyz442/x442-skills/commit/30a5334c8278b023a9ffce05078a82e69f7bd0f5))
- **feature:** warn that gemini cli is legacy ([a6820f3](https://github.com/xyzxyz442/x442-skills/commit/a6820f3aebf0cd7b8e1cd8e4e35f27cab7fe8205))
- **feature:** wire antigravity in the handoff hook config ([aa7d2ed](https://github.com/xyzxyz442/x442-skills/commit/aa7d2ed265faee8cfbeb242591d84b617194684c))

### 🐞 Bug Fixes

- **bug:** close two antigravity edit-gate fail-opens ([c0fa187](https://github.com/xyzxyz442/x442-skills/commit/c0fa18719933e6d057672a837551f28fd7e90dc9))
- **bug:** compare post-commit paths physically in the graph verifier ([89ea55c](https://github.com/xyzxyz442/x442-skills/commit/89ea55ca01fb3ab40eb8a5f105748a6328c3a485))
- **bug:** give each tracker selftest board its own root commit ([289a032](https://github.com/xyzxyz442/x442-skills/commit/289a032107575a49634a7f25f7d19be7a60a9568))
- **bug:** harden the governance installer, splice and verifier ([2cd2301](https://github.com/xyzxyz442/x442-skills/commit/2cd23014f446d0e6256c55d545f9a6b7b3735074))
- **bug:** keep sibling blocks and fences when replacing the old section ([a59bbd1](https://github.com/xyzxyz442/x442-skills/commit/a59bbd14da702f3163c6821361bd8f590d0bfe19))
- **bug:** make the copilot edit gate match copilot's own tool names ([c902cd3](https://github.com/xyzxyz442/x442-skills/commit/c902cd36bc3c28951a5968a03ba6920934c9342c))
- **bug:** make the gemini edit gate match gemini's own tool names ([6b4b28d](https://github.com/xyzxyz442/x442-skills/commit/6b4b28d6ea4e76442c4a6f731baabdd9fd75336b))
- **bug:** match the handoff edit gate on the physical path of a doc ([bb4a33e](https://github.com/xyzxyz442/x442-skills/commit/bb4a33e9187d6859fc6ebe3d1f16b60077be2377))
- **bug:** move a renamed file's baseline with the rename ([5ccc0d6](https://github.com/xyzxyz442/x442-skills/commit/5ccc0d6dee5f716dc00fda5130bb70a8c550b25f))
- **bug:** print the update command, flag accepted rises and moved files in check-skill ([2518ff2](https://github.com/xyzxyz442/x442-skills/commit/2518ff2c76b6ebb3b8a5001bf198cb3096e611c9))
- **bug:** raise the secret guard hook timeout to 30 s ([5cc69b9](https://github.com/xyzxyz442/x442-skills/commit/5cc69b948db9f0a3033c63703180d5fd632a5f4e))
- **bug:** record the antigravity conversation id when a claim runs in agy's shell ([114a14b](https://github.com/xyzxyz442/x442-skills/commit/114a14b0ec04a0926b5b8064845730f67ef7c6cd))
- **bug:** refuse a repo-relative board path in the antigravity fail-safe ([73ec603](https://github.com/xyzxyz442/x442-skills/commit/73ec603f54dd0262e92a6b3a53cc3d37e6686ce3)), references [#12](https://github.com/xyzxyz442/x442-skills/issues/12)
- **bug:** resolve the six deferred antigravity review findings ([119cb7c](https://github.com/xyzxyz442/x442-skills/commit/119cb7c79163b9b712e6b0beb806afe9d3644911))
- **bug:** set the check-skill prefix before the first baseline ([eb624f0](https://github.com/xyzxyz442/x442-skills/commit/eb624f0a4df6f86f9020958ad7d75b8c015b6843))

### 📚 Documentation

- **docs:** add the antigravity tool and gemini legacy design ([ada4504](https://github.com/xyzxyz442/x442-skills/commit/ada45044723cc98e38a4370e9cc2a3555abd2fd8))
- **docs:** add the antigravity tool implementation plan ([29a68d9](https://github.com/xyzxyz442/x442-skills/commit/29a68d92bfd46c9bba3bebc6111bb11aba80e2e8))
- **docs:** add the governance block and check-skill implementation plan ([0d63a35](https://github.com/xyzxyz442/x442-skills/commit/0d63a35eb70a790e4dc4612c228554945df6e338))
- **docs:** add the governance block and check-skill tier 0 design ([3c882f3](https://github.com/xyzxyz442/x442-skills/commit/3c882f33269a7e64c7425adbe88f68cbdd3fbcb0))
- **docs:** add the sdlc skills comparison research ([2d765f7](https://github.com/xyzxyz442/x442-skills/commit/2d765f74f0566893a9311ab5732974303d7c16b7))
- **docs:** count twelve engineering skills and list check-skill and its workspace ([2033de2](https://github.com/xyzxyz442/x442-skills/commit/2033de2a9b7884987eb9f50c942102e9f935af47))
- **docs:** install the governance block here and record the ratchet decision ([892ff39](https://github.com/xyzxyz442/x442-skills/commit/892ff3943392037beccc18bab4fda64dc80617d6))
- **docs:** point the changelog commit links at the rewritten history ([2196e43](https://github.com/xyzxyz442/x442-skills/commit/2196e43166a7fe54dc2f2e179167ef5f50b808b9))
- **docs:** preview the old-section replacement with both flags ([8718102](https://github.com/xyzxyz442/x442-skills/commit/8718102132e236d7b2c019b0b5176c874b018269))
- **docs:** record antigravity as the supported third tool ([af3ddce](https://github.com/xyzxyz442/x442-skills/commit/af3ddcea3454be848ee1939849aed560e34e878e))
- **docs:** rewrite the governance payload text and ship the upstream licence ([7454a8c](https://github.com/xyzxyz442/x442-skills/commit/7454a8c8fc364be3d70453a728be87b07dc0fa26))
- **docs:** state what the antigravity stop nag and probe did not reach ([ebc8396](https://github.com/xyzxyz442/x442-skills/commit/ebc83965bcc4ab072d9a6dc5a60247cb01324894))

### 🧪 Tests

- **test:** add the check-skill harness workspace ([f774a8a](https://github.com/xyzxyz442/x442-skills/commit/f774a8a6180d39518bb616dac7c66218d921ed3d))
- **test:** grade the governance block in the initial-project and blocks harnesses ([fb0c26e](https://github.com/xyzxyz442/x442-skills/commit/fb0c26e224a00a07bdd3da213a68bd1282585ddb))
- **test:** move the unknown-key allow check out of a command substitution ([8fb13c1](https://github.com/xyzxyz442/x442-skills/commit/8fb13c117dc4803ec79db51af709d99681d19ccf))
- **test:** pin the agy lease owner in the gate, release and session order ([29dc353](https://github.com/xyzxyz442/x442-skills/commit/29dc3539f0a06fcb145a4af5a23d7f4a7ae748b5)), references [#14](https://github.com/xyzxyz442/x442-skills/issues/14)
- **test:** refresh the scaffolded tooling fixtures to setup-project-tooling 21 ([4e68c5b](https://github.com/xyzxyz442/x442-skills/commit/4e68c5b76cbdb7a5483d795b6ed9e6a7284441d9))
- **test:** send a cwd outside the board in the unknown-key allow case ([9ea9d0b](https://github.com/xyzxyz442/x442-skills/commit/9ea9d0b3801d25949530fe23fe77576e34c0c6ba))

### 🔁 CI/CD

- **ci:** check machine paths and commit messages, and keep the denylist out of the repo ([65cfe1e](https://github.com/xyzxyz442/x442-skills/commit/65cfe1e1bd082c159584015465af83a8486996d0))
- **ci:** run check-skill at pre-commit and in ci ([b7b3976](https://github.com/xyzxyz442/x442-skills/commit/b7b397686eea328320f261c95cbcf1453d0eaa19))
- **ci:** run the hook config python selftests ([346f91e](https://github.com/xyzxyz442/x442-skills/commit/346f91e77d1d737686c41e45ba0c991f798163da))

### 🧹 Miscellaneous Chores

- **build:** lift the graph-hooks payload to 11 ([2701dbb](https://github.com/xyzxyz442/x442-skills/commit/2701dbbdffc1ceb21aefbb710e0d2fbd7d1b4af7))

## [0.25.0](https://github.com/xyzxyz442/x442-skills/compare/v0.24.0...v0.25.0) (2026-12-07)

### 🚀 Features

- **feature:** add handoff approve to sign an approval ([1fc6e1b](https://github.com/xyzxyz442/x442-skills/commit/1fc6e1b61ff799f8a4e7d65d262205df3371cfb4))
- **feature:** add handoff verify-approval with a presence check ([8668a12](https://github.com/xyzxyz442/x442-skills/commit/8668a12850c6b13c34b8fae9330a613c69ccbeb7))
- **feature:** ask before an agent session runs handoff approve ([b52898c](https://github.com/xyzxyz442/x442-skills/commit/b52898c1da135ec5e7cff74400707bee03b931d0))
- **feature:** check the signers file and document approvals ([dc8ce60](https://github.com/xyzxyz442/x442-skills/commit/dc8ce60c0528b646624b23593e9fa987c702f35f))
- **feature:** show approval status in list and the session banner ([43d5494](https://github.com/xyzxyz442/x442-skills/commit/43d5494c704650468f024602bba8a79ae0666ebd))
- **feature:** wire the approve advice hook for claude and copilot ([1f00ad1](https://github.com/xyzxyz442/x442-skills/commit/1f00ad1c7188a48913d5e715928bd7bc2616298b))

### 🐞 Bug Fixes

- **bug:** ask on a quoted handoff approve command ([28518a4](https://github.com/xyzxyz442/x442-skills/commit/28518a4671f6c9f72df7edfce4fab0bca55620f5))
- **bug:** carry older unpushed board commits onto the remote's tip ([b9a84d5](https://github.com/xyzxyz442/x442-skills/commit/b9a84d502825df5cc0f5c5ffc931da41956daeba))
- **bug:** close four approval holes found in branch review ([c89870b](https://github.com/xyzxyz442/x442-skills/commit/c89870bee22d1f83edd59be8d069522e69830f70))
- **bug:** close the review findings on signed approvals ([6d0d14f](https://github.com/xyzxyz442/x442-skills/commit/6d0d14f4ed523154d6dd379ccadf84e1b4b1ddc7))
- **bug:** restore the setup-handoff prefix on the payload stamp ([b8143d3](https://github.com/xyzxyz442/x442-skills/commit/b8143d3f399ebb56bd9f8ca8c580e8960cb84ff0))
- **bug:** run shipped python3 one-liners in isolated mode ([0d8db82](https://github.com/xyzxyz442/x442-skills/commit/0d8db823a7cc828c7f8d97cb8108e2462d033497))
- **bug:** stop handoff hooks failing when the shared board is not cloned ([afb9822](https://github.com/xyzxyz442/x442-skills/commit/afb98225cae51c042d3a0262e519e336032d25dc))

### 📚 Documentation

- **docs:** accept adr 0031 for signed approvals on the handoff board ([ceba96b](https://github.com/xyzxyz442/x442-skills/commit/ceba96ba3d93da6a430cf8d83af164ff7ef8dce3))
- **docs:** add the implementation plan for signed approvals ([fa0d88a](https://github.com/xyzxyz442/x442-skills/commit/fa0d88a081e14d0742e044c502d9fe23a0dedf76))
- **docs:** design the approval advice hook ([60c893d](https://github.com/xyzxyz442/x442-skills/commit/60c893d1845ecf18312357365e4e97d1203f10ea))
- **docs:** document the approve advice hook ([4d572c4](https://github.com/xyzxyz442/x442-skills/commit/4d572c4c805fca532835c958b5dba841d0391a56))
- **docs:** drop machine paths and a team name from two plans ([37189f6](https://github.com/xyzxyz442/x442-skills/commit/37189f662d1d2232d07f58713d5b6b1831b98185))
- **docs:** plan the approval advice hook ([fd91c6b](https://github.com/xyzxyz442/x442-skills/commit/fd91c6b39b2e3b48398a5ba0a94915c117527f1b))
- **docs:** point changelog commit links at the rewritten history ([d7df314](https://github.com/xyzxyz442/x442-skills/commit/d7df31455c33a1e169bf0c5aaa0c7800c6519b30))
- **docs:** use neutral paths in a plan and a resolver comment ([d4fd6fa](https://github.com/xyzxyz442/x442-skills/commit/d4fd6fa188ad469f3ba43c38fc33a11f3f924230))

### 🧪 Tests

- **test:** add security-key approval fixtures and presence cases ([bef93bc](https://github.com/xyzxyz442/x442-skills/commit/bef93bce3dabc30b45d4f0c11498a873e073ef44))

### 🔁 CI/CD

- **ci:** refuse python3 one-liners that run without -I ([e67aff6](https://github.com/xyzxyz442/x442-skills/commit/e67aff6c0a8819fd0d5a3cbdea14cde0e2870e6e))

## [0.24.0](https://github.com/xyzxyz442/x442-skills/compare/v0.23.1...v0.24.0) (2026-12-03)

### 🚀 Features

- **feature:** run a repo-owned pre-commit hook before lint-staged ([38f6070](https://github.com/xyzxyz442/x442-skills/commit/38f60700100cb445b0bc169024fc360cb767a01c))

### 🐞 Bug Fixes

- **bug:** keep ci:linux from exhausting the Docker VM ([8c5f7a0](https://github.com/xyzxyz442/x442-skills/commit/8c5f7a0a9d2f9ae5f05e3b6ce9b349214b6227b2))
- **bug:** make initialize.sh usage text match its header ([cd86502](https://github.com/xyzxyz442/x442-skills/commit/cd86502d06b094f8d55d0968c86a3cb48068869c))
- **bug:** stop the delegate grader depending on the grading machine ([c19cdd1](https://github.com/xyzxyz442/x442-skills/commit/c19cdd132aa6d639c27f3b24c2000f90dd61fbe9))

### 📚 Documentation

- **docs:** move setup-project-tooling module detail into references ([3854503](https://github.com/xyzxyz442/x442-skills/commit/3854503ad798ca4750663f41accf8453e7dcd960))
- **docs:** point custom pre-commit gates at the local hook ([bf876bc](https://github.com/xyzxyz442/x442-skills/commit/bf876bcb21953b53120ee6f4c9def5a15cf5ab17))
- **docs:** record why the tool resolvers stay self-contained ([c26aa28](https://github.com/xyzxyz442/x442-skills/commit/c26aa28ee6df6dd16ddc5123291db2027b94c0db))

### 🧪 Tests

- **test:** skip the read-only write case when the suite runs as root ([6a6b967](https://github.com/xyzxyz442/x442-skills/commit/6a6b967b02d4da467db43c986d197f7af20aa601))

### 🏗️ Build System

- **build:** re-sync this repo's initialize.sh with the tooling asset ([13dd262](https://github.com/xyzxyz442/x442-skills/commit/13dd262ea8ca03a274cc99e5ba2d702ac2679249))
- **build:** run this repo's pre-commit gates from the local hook ([bc7f152](https://github.com/xyzxyz442/x442-skills/commit/bc7f152c451f385708457711dd59e74e51365e2e))

### 🔁 CI/CD

- **ci:** give the macOS handoff CLI job room to finish ([49cda10](https://github.com/xyzxyz442/x442-skills/commit/49cda1095293b3439dc30bc0e453cbbbab344332))
- **ci:** grade every scripted harness eval in CI ([7c40fd2](https://github.com/xyzxyz442/x442-skills/commit/7c40fd2a2897b084d0ec8ed8a2e33b7f49be9fcb))
- **ci:** install what the harness graders need ([c51bbd6](https://github.com/xyzxyz442/x442-skills/commit/c51bbd6363d30cf1f785aa77b41d3880ff4f5373))
- **ci:** run workflows on main only and verify branches locally ([a9db1eb](https://github.com/xyzxyz442/x442-skills/commit/a9db1eb3363e61dfa003088a4bb9b5cba7d322b2))

## [0.23.1](https://github.com/xyzxyz442/x442-skills/compare/v0.23.0...v0.23.1) (2026-12-03)

### 🐞 Bug Fixes

- **bug:** keep a literal ampersand in handoff titles and notes on bash 5.2 ([72d540f](https://github.com/xyzxyz442/x442-skills/commit/72d540f1b1f108a679bcd3966f9c0e423d562d12))
- **bug:** keep rust edition and non-json lint-staged checks honest in setup-project-tooling ([8e13434](https://github.com/xyzxyz442/x442-skills/commit/8e13434dab215b96594bb9e708165fd8c693db3e))
- **bug:** refuse a shadowed code-review-graph in the setup-embeddings local provider ([6d36f92](https://github.com/xyzxyz442/x442-skills/commit/6d36f92fe3a67cbefcffc349e76c3d897e62dce4))

### 🧪 Tests

- **test:** cover a literal ampersand in a handoff title and note ([2618dad](https://github.com/xyzxyz442/x442-skills/commit/2618dad5e696acf1fa68e2d1843efeff460b0b4f))

## [0.23.0](https://github.com/xyzxyz442/x442-skills/compare/v0.22.1...v0.23.0) (2026-11-30)

### 🚀 Features

- **feature:** add the go tool resolver and assets to setup-project-tooling ([c791535](https://github.com/xyzxyz442/x442-skills/commit/c79153599ca28e8c9ccc8803757c92dea9404ff8))
- **feature:** add the rust tool resolver and assets to setup-project-tooling ([559f93f](https://github.com/xyzxyz442/x442-skills/commit/559f93faf9a1065d3d3c8620bd39bc4dc36dad34))
- **feature:** bootstrap the rust and go toolchains in initialize.sh ([2578efe](https://github.com/xyzxyz442/x442-skills/commit/2578efe45f74c3db4457fd8e8400bef3ad6ac306))
- **feature:** verify the rust and go modules and add their fixtures ([d6d79ea](https://github.com/xyzxyz442/x442-skills/commit/d6d79ea2b432d6457b8e4a4b2fda8fb0dab480fa))

### 🐞 Bug Fixes

- **bug:** resolve the deferred review minors for the rust and go modules ([8bedce9](https://github.com/xyzxyz442/x442-skills/commit/8bedce9fb3caf396d030b94bafa6b24b273f7465))
- **bug:** resolve the final review findings for the rust and go modules ([d7c10d0](https://github.com/xyzxyz442/x442-skills/commit/d7c10d0c28bd46e46d1941b9d07814a22034486a))
- **bug:** resolve the pr review findings for the rust and go modules ([65f7f5d](https://github.com/xyzxyz442/x442-skills/commit/65f7f5d3a269f138a225696424ef554087735b4f))
- **bug:** ship rs-tool.sh executable in setup-project-tooling ([19f1c1b](https://github.com/xyzxyz442/x442-skills/commit/19f1c1bf38ad49a495f91d11b26ec10945c6993b))

### 📚 Documentation

- **docs:** add the native language tooling design for setup-project-tooling ([a25f174](https://github.com/xyzxyz442/x442-skills/commit/a25f174c4938fa62b85a153dfc31dca8b6d709b1))
- **docs:** add the native language tooling implementation plan ([e6fd0b8](https://github.com/xyzxyz442/x442-skills/commit/e6fd0b8f10e7d2bab936853e8f0c384612d9c2fd))
- **docs:** bump the rust version with cargo set-version instead of the bumper plugin ([56c8057](https://github.com/xyzxyz442/x442-skills/commit/56c805725725bde7662f837414743ce145db0ceb))
- **docs:** document the rust and go modules of setup-project-tooling ([769db5e](https://github.com/xyzxyz442/x442-skills/commit/769db5eaa828ec11c51048c608feac465e8f79e7))

## [0.22.1](https://github.com/xyzxyz442/x442-skills/compare/v0.22.0...v0.22.1) (2026-11-30)

### 🐞 Bug Fixes

- **bug:** tighten the uv migration checks and ask about uv before the embedding install ([50d429e](https://github.com/xyzxyz442/x442-skills/commit/50d429e39f6ac480acf471d9b807cf70c89a8a92))

## [0.22.0](https://github.com/xyzxyz442/x442-skills/compare/v0.21.0...v0.22.0) (2026-11-30)

### ⚠ BREAKING CHANGES

- **feature:** a machine without uv can no longer run the Python lint and format tools through
  pipx or a pip-built .venv. Install uv. scripts/py-tool.sh --spec is removed.
- **feature:** setup-embeddings.sh no longer adds sentence-transformers to a pipx install of
  code-review-graph. Install the graph tools with uv tool install.

### 🚀 Features

- **build:** enforce the shipped-tooling rm exception with verify-no-rm ([0c53068](https://github.com/xyzxyz442/x442-skills/commit/0c53068394c6d20d83e5a60e3a9629134c7268f7))
- **feature:** draft the unity module for setup-project-tooling ([e77c556](https://github.com/xyzxyz442/x442-skills/commit/e77c556f74d6a054cce88b4cf987fa64ad48a214))
- **feature:** install and manage the graph tools through uv instead of pipx ([234bbb0](https://github.com/xyzxyz442/x442-skills/commit/234bbb0e73c4b703cf167abd21ad3a335129bb2c))
- **feature:** offer a uv migration for python projects in setup-project-tooling ([206f54e](https://github.com/xyzxyz442/x442-skills/commit/206f54e1986170549658b90f4f56bd085ca1e451))
- **feature:** promote the unity module out of draft in setup-project-tooling ([d2a79eb](https://github.com/xyzxyz442/x442-skills/commit/d2a79eb2d8d8ae9a452b727d6683ffc2050e7264))
- **feature:** run python tools through uv only in setup-project-tooling ([e655405](https://github.com/xyzxyz442/x442-skills/commit/e655405b50f22f4e134f713d1bf7c174433b788d))

### 🐞 Bug Fixes

- **bug:** append a unity block to the graph ignore files on a unity project ([47922f2](https://github.com/xyzxyz442/x442-skills/commit/47922f288c3b951b1d1a32a1a6e7af3c3739ed6a))
- **bug:** clean up the delegate-run scan directory on every exit ([a0ee740](https://github.com/xyzxyz442/x442-skills/commit/a0ee740bd1ef94cd29f4b345512ce3f7c8f0f84c))
- **bug:** close verified bundles on their last child and rebuild the root index in ci ([f896f93](https://github.com/xyzxyz442/x442-skills/commit/f896f93ec62d963b6bdda539e7bce740fe44c585))
- **bug:** detect packagemanager, sync uv projects, and accept jsonc in vscode files ([99041f9](https://github.com/xyzxyz442/x442-skills/commit/99041f97db76d56c5247cd2681b122d47fcc74f8))
- **bug:** drop the closure's verified stamps when release reopens a done handoff ([f670dde](https://github.com/xyzxyz442/x442-skills/commit/f670ddeb55b0c9da2b0c44bbe0b733a397e4f6e7))
- **bug:** file a cross-repo member under its audience, not its folder name ([59f85ef](https://github.com/xyzxyz442/x442-skills/commit/59f85ef59297b655597a3588fbefe46c664a46fa))
- **bug:** install the graph post-commit hook where git will run it ([0319075](https://github.com/xyzxyz442/x442-skills/commit/0319075e95359de341345db44944972d1a704214))
- **bug:** keep a repo id recorded only in the legacy handoff.config.json ([3c3251c](https://github.com/xyzxyz442/x442-skills/commit/3c3251c9bd1c7af181dcc18436e05017aa900a18))
- **bug:** keep mirror labels within github's 50-character limit ([d4cc256](https://github.com/xyzxyz442/x442-skills/commit/d4cc25636f6be5752021c047ee9e55cd77355885))
- **bug:** let the edit gate read a lease from the section its doc lives in ([d179500](https://github.com/xyzxyz442/x442-skills/commit/d179500b6a86bca5c343cbfb4cdf616bfe67e7ae))
- **bug:** make handoff release honour the lease and claim take over expired ones ([ce8ee1e](https://github.com/xyzxyz442/x442-skills/commit/ce8ee1ededa60a8156ba0a6cea1977139eb31282))
- **bug:** parse vscode settings as jsonc and format the unity template once ([548109f](https://github.com/xyzxyz442/x442-skills/commit/548109f0f420143ad2f382cece3cbd916f988426))
- **bug:** print usage for handoff new --help instead of filing a help doc ([b982c57](https://github.com/xyzxyz442/x442-skills/commit/b982c57b54f9f5590068285fbf3531ea3d19d1d3))
- **bug:** renew a lease held in the edited doc's own section ([aa16633](https://github.com/xyzxyz442/x442-skills/commit/aa166338a04b9857a361568466d5964602cd25de))
- **bug:** take lint tool versions from uv.lock in py-tool.sh ([7a37814](https://github.com/xyzxyz442/x442-skills/commit/7a37814410eb9031faf6b111e8b4cf636a0bf9b7))
- **test:** give the cross-section gate fixture a cli rung and make the suite hermetic ([d5c213a](https://github.com/xyzxyz442/x442-skills/commit/d5c213a97501ee2c3809824ea91e4374cccf3d15))

### 📚 Documentation

- **docs:** record merging the unity draft ahead of promotion ([17ce660](https://github.com/xyzxyz442/x442-skills/commit/17ce6605ed80a848982e86f5312cf6630e3ab186))
- **docs:** say member repository in the edit-gate sentence ([7e3de30](https://github.com/xyzxyz442/x442-skills/commit/7e3de309a7d273cc80da3f7160752b91e17c1305))
- **docs:** say member repository, never member repo ([ae9db4e](https://github.com/xyzxyz442/x442-skills/commit/ae9db4e76e5cf2b7373df3698429c2ec7de0c98d))

### 🧼 Code Refactoring

- **refactor:** leave temp trees for the os instead of deleting them recursively ([7cf0698](https://github.com/xyzxyz442/x442-skills/commit/7cf0698c1db7b8f91a0aa3c614bad5c1c34d3f7b))

### 🧪 Tests

- **test:** drive the member banner end to end and move the help case out of the big suite ([4087490](https://github.com/xyzxyz442/x442-skills/commit/40874900bcecfb47b6a98186f11a86d5f53d07c9))
- **test:** grade the bundle closing itself in the script-behavior case ([9b538d1](https://github.com/xyzxyz442/x442-skills/commit/9b538d1e1cf7d8a85b65565d21122b7a38daba34))
- **test:** grade the draft unity module with a unity-scaffolded eval ([7557e31](https://github.com/xyzxyz442/x442-skills/commit/7557e314810b7b895e94c53c9cc285be0b735be8))

### 🧹 Miscellaneous Chores

- **deps:** override vulnerable undici, fast-uri, basic-ftp and ip-address ([a6000c1](https://github.com/xyzxyz442/x442-skills/commit/a6000c1ab88445fddf7ca1dc2d5745e51b939e18))

## [0.21.0](https://github.com/xyzxyz442/x442-skills/compare/v0.20.2...v0.21.0) (2026-10-15)

### 🚀 Features

- **feature:** warn when user-level predecessor graph hooks are still live ([1a6e4ad](https://github.com/xyzxyz442/x442-skills/commit/1a6e4adb5b6896aebf29d051eac33d4780011681))

### 🐞 Bug Fixes

- **bug:** match predecessor graph hooks by their wired scripts path ([228f5ea](https://github.com/xyzxyz442/x442-skills/commit/228f5eacc787680b12674022542f1014298d08d2))
- **bug:** quote the link path in link-claude-skills kept messages ([61cd452](https://github.com/xyzxyz442/x442-skills/commit/61cd452c1d8dd569da10746fe6bc39a617c07493))
- **bug:** resolve chain, marker, status and prerequisite inconsistencies ([477a9b9](https://github.com/xyzxyz442/x442-skills/commit/477a9b95a8ac76c32bd8cd6c709f144cc9549b0a))
- **bug:** say the secret guard needs --adopt only over an existing copy ([8bd1383](https://github.com/xyzxyz442/x442-skills/commit/8bd1383d1b409394144a3911893d16a62b950615))
- **deps:** update prettier to version 3.9.10 ([b0fdc6c](https://github.com/xyzxyz442/x442-skills/commit/b0fdc6cd972544446616a5a3610bb05d67950120))

### 📚 Documentation

- **docs:** add onboarding, platform, best-practice and daily-prompt guides ([5062a09](https://github.com/xyzxyz442/x442-skills/commit/5062a09078d7b69207a9eafff713744b304f432e))

### 🧹 Miscellaneous Chores

- **setup:** ship the commitlint relaxations in the project-tooling payload ([d343e77](https://github.com/xyzxyz442/x442-skills/commit/d343e77e7e71903ae24745c0a934a5c90e54fce5))
- update pnpm lockfile ([56cc871](https://github.com/xyzxyz442/x442-skills/commit/56cc871bf3adc2208ce223f74d9328665ca15e2f))

## [0.20.2](https://github.com/xyzxyz442/x442-skills/compare/v0.20.1...v0.20.2) (2026-10-09)

### 🐞 Bug Fixes

- **bug:** clear the CodeQL quality findings in the secret-guard payload ([6fe4acd](https://github.com/xyzxyz442/x442-skills/commit/6fe4acdee2ee2b09b16a23c7bf1f7c4ce632ec49))
- **bug:** close the files the portable-mcp selftest reads ([e72869e](https://github.com/xyzxyz442/x442-skills/commit/e72869e3a4fff3219c86afa42669212911c63742))
- **bug:** drop the backtracking anchor from the ts-library fixture's slugify ([c6f8f95](https://github.com/xyzxyz442/x442-skills/commit/c6f8f9596f505511b1386b79e8ba2fd849827637))
- **bug:** name the mirror loop's label once and accept a commented fetch-depth ([a7ecce3](https://github.com/xyzxyz442/x442-skills/commit/a7ecce38dd81c828bb189c12031969e7b682e700))

### 🧪 Tests

- **test:** give the sweep case's scratch board a git identity ([e8c3847](https://github.com/xyzxyz442/x442-skills/commit/e8c3847d7bfad256cfc92c65a962522906a3d9ec))

## [0.20.1](https://github.com/xyzxyz442/x442-skills/compare/v0.20.0...v0.20.1) (2026-10-09)

### 🐞 Bug Fixes

- **bug:** commit only the installer's own files to the board ([54e621b](https://github.com/xyzxyz442/x442-skills/commit/54e621b0d91447690d40d8045cf033de6ec21e3c))
- **bug:** keep an installed mirror workflow in step with the template ([3a96221](https://github.com/xyzxyz442/x442-skills/commit/3a9622111332a385922418387f5f0883d0a48d17))
- **bug:** mirror a flat board once and check the board out with plain git ([a6602d9](https://github.com/xyzxyz442/x442-skills/commit/a6602d92dab10637913e6a96fc43a0792c632985))
- **deps:** patch the basic-ftp and fast-uri advisories ([fdf2e1f](https://github.com/xyzxyz442/x442-skills/commit/fdf2e1f89e7f5786a506610f71b595b3bcd26eca))

### 📚 Documentation

- **docs:** record the kyaml round and its cadence exception in ADR 0026 ([3d664e7](https://github.com/xyzxyz442/x442-skills/commit/3d664e718c360dc6840692ef21a4faa8e2b0b6ca))
- **docs:** rewrite the secret-guard usage guide for cluster reads and the guard's limits ([75b1e2c](https://github.com/xyzxyz442/x442-skills/commit/75b1e2c16bc55e7323d1f8dfe984f7c0278a16e5))
- **docs:** say that a re-run keeps an installed mirror workflow in step ([97b4039](https://github.com/xyzxyz442/x442-skills/commit/97b4039f6616c5409cb78a6025aa5838fc71e730))

### 🧪 Tests

- **test:** read redact-view output through one _view helper ([ad42b0e](https://github.com/xyzxyz442/x442-skills/commit/ad42b0ea4276a535b462b6cfd3c2865215dd95e2))

## [0.20.0](https://github.com/xyzxyz442/x442-skills/compare/v0.19.4...v0.20.0) (2026-10-08)

### 🚀 Features

- **feature:** teach redact-view kyaml and route -o kyaml like yaml ([c3c5156](https://github.com/xyzxyz442/x442-skills/commit/c3c51568e014802c41e6a9c8516d4db1cd14eb7a))

### 🐞 Bug Fixes

- **bug:** find kyaml behind stderr noise and CRLF line endings ([93df3a7](https://github.com/xyzxyz442/x442-skills/commit/93df3a7d75a8e468b2ad66bdedeb651953f59403))
- **bug:** find kyaml documents anywhere, not only at byte 0 ([5a83aaf](https://github.com/xyzxyz442/x442-skills/commit/5a83aaf1477d612f5abd5546c593472a2fc1799b))
- **bug:** never let the kyaml fail-closed path redact less than before ([7aec587](https://github.com/xyzxyz442/x442-skills/commit/7aec5875a44056d1f2ce710fca7f8a169562ef81))

### 📚 Documentation

- **docs:** say where the viewer and scanner now find kyaml ([fad6a45](https://github.com/xyzxyz442/x442-skills/commit/fad6a45e6d977e415ce3be843e9b676300cdb75b))

## [0.19.4](https://github.com/xyzxyz442/x442-skills/compare/v0.19.3...v0.19.4) (2026-10-08)

### 🐞 Bug Fixes

- **bug:** fold and supersede the legacy shell config on a board-only lift ([3d7460d](https://github.com/xyzxyz442/x442-skills/commit/3d7460d3b08f140bb6430fa21d24eee52d70803a))
- **bug:** read kubectl output flags the way kubectl parses them ([204863a](https://github.com/xyzxyz442/x442-skills/commit/204863ac6e9af41b8fefbee92d5a18807b3c83f3))

## [0.19.3](https://github.com/xyzxyz442/x442-skills/compare/v0.19.2...v0.19.3) (2026-10-07)

### 🐞 Bug Fixes

- **bug:** close the honest-shape gaps from the v0.19.2 security reviews ([54fd77c](https://github.com/xyzxyz442/x442-skills/commit/54fd77caa98dd6fe4e44604c85355c2bec8d7305))

### 📚 Documentation

- **docs:** record the guard threat model in ADR 0026 and amend ADRs 0009 and 0025 ([26450c2](https://github.com/xyzxyz442/x442-skills/commit/26450c23ec8989d6dc12ed5e03f6f333403d6814))

## [0.19.2](https://github.com/xyzxyz442/x442-skills/compare/v0.19.1...v0.19.2) (2026-10-07)

### 🐞 Bug Fixes

- **bug:** route cluster-API reads through the secret guard viewer ([7b39dee](https://github.com/xyzxyz442/x442-skills/commit/7b39dee64e6f4915dd50b022a9f7b883509ba0f2))

### 📚 Documentation

- **docs:** link the team-member guide and the projection diagram ([71fbab9](https://github.com/xyzxyz442/x442-skills/commit/71fbab9edee0fd47eec897a9469a55d35892e15a))
- **docs:** record cluster-API routing in ADR 0025 and the glossary ([121940b](https://github.com/xyzxyz442/x442-skills/commit/121940b5ce4a3c38c7c7d15385c8c2dc0b3e9611))

## [0.19.1](https://github.com/xyzxyz442/x442-skills/compare/v0.19.0...v0.19.1) (2026-10-02)

### 🐞 Bug Fixes

- **bug:** write board commits as Conventional Commits ([0a275da](https://github.com/xyzxyz442/x442-skills/commit/0a275daf35dd64d11fe61baeb498b5963b0845bc))

## [0.19.0](https://github.com/xyzxyz442/x442-skills/compare/v0.18.1...v0.19.0) (2026-10-02)

### 🚀 Features

- **feature:** commit claude graph hooks to settings.json ([9a1b00b](https://github.com/xyzxyz442/x442-skills/commit/9a1b00bbef5e59e54bf9234663a953bed821c069))
- **feature:** point vs code chat at the committed claude-format hooks ([9e910c9](https://github.com/xyzxyz442/x442-skills/commit/9e910c977b4ff6e707c8bb313dcdd2100543bc1b))

### 🐞 Bug Fixes

- **bug:** let reads and terminal calls through the handoff edit gate in vs code ([4eaf5c3](https://github.com/xyzxyz442/x442-skills/commit/4eaf5c33a61b9f10fc34057659fa8e37f1da3720))
- **bug:** match read-only tool names in any naming style ([3bec144](https://github.com/xyzxyz442/x442-skills/commit/3bec14420f50cd67215a400f96813b400ea72458))
- **bug:** resolve claude handoff hook commands without CLAUDE_PROJECT_DIR ([240187e](https://github.com/xyzxyz442/x442-skills/commit/240187ed0b4b5e1c3aa80f861b180e40261da78f))
- **bug:** spell the claude grep-gate deny as deny ([7d363b7](https://github.com/xyzxyz442/x442-skills/commit/7d363b72abac71c814623219fa73b0652e4d8123))

### 📚 Documentation

- **docs:** document where vs code and copilot run each skill's hooks ([c048d92](https://github.com/xyzxyz442/x442-skills/commit/c048d92fe8e5a3fa84e8dd7eb44bdbfe63d35988))
- **docs:** record that vs code runs the claude-format hooks when a repo wires claude ([0ff5ff8](https://github.com/xyzxyz442/x442-skills/commit/0ff5ff88552722e7f8f77a85e56e1bb1189c1de7))

### 🧹 Miscellaneous Chores

- **setup:** re-run the graph and handoff installers on this repo ([7527c7c](https://github.com/xyzxyz442/x442-skills/commit/7527c7c460b3b6fd5e66984977d730f4ae585cb4))

## [0.18.1](https://github.com/xyzxyz442/x442-skills/compare/v0.18.0...v0.18.1) (2026-10-01)

### 🐞 Bug Fixes

- **bug:** resolve a defaulted handoff home to its registry alias ([afd548f](https://github.com/xyzxyz442/x442-skills/commit/afd548fdce0d5a61de00f9d2df030454bb6b6b27))

### 📚 Documentation

- **docs:** add a team-member guide to team and personal boards ([aa16fa2](https://github.com/xyzxyz442/x442-skills/commit/aa16fa20e326285f40e4b3aaad442bbd0bbf8c9f))
- **docs:** add the delegate usage guide and its diagrams ([c1153f5](https://github.com/xyzxyz442/x442-skills/commit/c1153f5ae2cdb72a95d9eddca5aee37fb2f42436))
- **docs:** add the handoff issue-projection diagram ([6e6fe93](https://github.com/xyzxyz442/x442-skills/commit/6e6fe931a378486bfaefbeec792df27d58ccc8fb))

## [0.18.0](https://github.com/xyzxyz442/x442-skills/compare/v0.17.1...v0.18.0) (2026-10-01)

### 🚀 Features

- **feature:** migrate setup-project-tooling off commitizen and standard-version ([bb9db28](https://github.com/xyzxyz442/x442-skills/commit/bb9db28b587fa3ecaa900fc1ec7ed9683fe532f1))
- **feature:** promote setup-project-tooling to beta ([04e8fed](https://github.com/xyzxyz442/x442-skills/commit/04e8fed4361b5f1f071cb57e3d69f1e3188cc229))

## [0.17.1](https://github.com/xyzxyz442/x442-skills/compare/v0.17.0...v0.17.1) (2026-09-29)

### 🧹 Miscellaneous Chores

- **deps:** bump dev deps and pin undici and ip-address past advisories ([b322d51](https://github.com/xyzxyz442/x442-skills/commit/b322d51f54eb6f7da26d6e2ce847920149fa5f55))

## [0.17.0](https://github.com/xyzxyz442/x442-skills/compare/v0.16.0...v0.17.0) (2026-09-29)

### 🚀 Features

- **feature:** let depends_on name another group as group/id ([3971210](https://github.com/xyzxyz442/x442-skills/commit/39712101302cb5d9680723c8694408df5e0b01fb))
- **feature:** warn before --local-board takes a checkout off the team board ([dca07ae](https://github.com/xyzxyz442/x442-skills/commit/dca07ae88d7b212a66f25f3410b5dc31a5e049f2))
- **feature:** warn when a developer's handle is not their host account ([bc57b97](https://github.com/xyzxyz442/x442-skills/commit/bc57b977c048f0d61ba2ab11c6786407bfed66cd))

### 🐞 Bug Fixes

- **bug:** close the remaining group/id folds and prefix-layout labels ([49527d8](https://github.com/xyzxyz442/x442-skills/commit/49527d8fcc8e8c6811c8b424351d5a6e60c58c08))
- **bug:** match the CLI's board key and tolerate symlinks and login case ([b32d6c2](https://github.com/xyzxyz442/x442-skills/commit/b32d6c2eb7c45ad74aee387be86efe9d876f0ff5))
- **bug:** pass yarn 1 hook arguments through to the binary ([7dc688d](https://github.com/xyzxyz442/x442-skills/commit/7dc688de9047712e450c793c547cf51e66f18cc6))
- **bug:** print the boards-map key as host/owner/repo, never the raw remote ([8544157](https://github.com/xyzxyz442/x442-skills/commit/854415732c80f0ecd7b9082bd6d40eda2c4fb46c))
- **bug:** strip the machine-local cwd code-review-graph install writes ([63139c3](https://github.com/xyzxyz442/x442-skills/commit/63139c3d098199e064a91018671b131217bb5717))

### 📚 Documentation

- **docs:** correct the older-CLI claim and tighten three messages ([38a3eac](https://github.com/xyzxyz442/x442-skills/commit/38a3eacb57ebb662acc5b3a36b345fc68b90f9ca))
- **docs:** record team-scale board decisions ([245f277](https://github.com/xyzxyz442/x442-skills/commit/245f277b6024b18e3431c4c307143efb8b712238))
- **docs:** state only what the local-board guard and depends_on actually surface ([6abaefd](https://github.com/xyzxyz442/x442-skills/commit/6abaefde74474e0dc5a98d17a8521230abbac35a))

## [0.16.0](https://github.com/xyzxyz442/x442-skills/compare/v0.15.0...v0.16.0) (2026-09-26)

### 🚀 Features

- **feature:** let a manifest register a repository without wiring it ([0d61a27](https://github.com/xyzxyz442/x442-skills/commit/0d61a2756fd364db004ec02b1a8a00ad36c77928))

### 🐞 Bug Fixes

- **bug:** let a manifest declare a flat board and never re-lay one out ([9662b34](https://github.com/xyzxyz442/x442-skills/commit/9662b34c4943c455d7dfd9ec3a43ba508fbe4cbd))
- **bug:** stop re-writing the cross-repo block a member's prettier re-padded ([fa691eb](https://github.com/xyzxyz442/x442-skills/commit/fa691eb546ada137842e955e7c6aec3ae7756e80))

### 📚 Documentation

- **docs:** promote secret-guard, handoff suite, and release-announcement to beta ([fe03786](https://github.com/xyzxyz442/x442-skills/commit/fe03786f13f64a20cd87e0cdea83939a22ed9ad7))

## [0.15.0](https://github.com/xyzxyz442/x442-skills/compare/v0.14.0...v0.15.0) (2026-09-25)

### 🚀 Features

- **feature:** add child boards to the move trust check ([1095cbf](https://github.com/xyzxyz442/x442-skills/commit/1095cbfaf2f9e4722c28c5ef1ec343f7120ed0b6))
- **feature:** add the complete projection for private trackers ([29a6dfb](https://github.com/xyzxyz442/x442-skills/commit/29a6dfb6a137202b72dbf318e32507e9555e0704))
- **feature:** check child-board links and per-developer keys offline ([87bb3cf](https://github.com/xyzxyz442/x442-skills/commit/87bb3cf4dfae784b0b86a8110ae959b58b1655c0))
- **feature:** declare trackers for a whole group with a tracker rule ([c0c636b](https://github.com/xyzxyz442/x442-skills/commit/c0c636b4761180f7f95e1bfb7755396f11cfbc50))
- **feature:** refuse a dedicated board whose own remote is public ([b957d2e](https://github.com/xyzxyz442/x442-skills/commit/b957d2e2c955d6b6e449dd6c430916fdda6b7bae))
- **feature:** refuse to mirror or export under the wrong host account ([3e42f56](https://github.com/xyzxyz442/x442-skills/commit/3e42f56a4d82271f5c1e4332c8485a6fe303639c))
- **feature:** rewrite machine references before they leave the machine ([84b52f2](https://github.com/xyzxyz442/x442-skills/commit/84b52f2f53bc67e088c430aa8441a5da298dbf70))
- **feature:** route each handoff to its home repository's tracker ([775a045](https://github.com/xyzxyz442/x442-skills/commit/775a045148f15c03b7c3e012374cb42aadb04e43))
- **feature:** scope lease commits to their group and retry a lost race ([88a5c09](https://github.com/xyzxyz442/x442-skills/commit/88a5c09d60b8b7bb8f5fa38f2daf715ff1e5ca59))
- **feature:** show a cross-board wait's status in list ([606271e](https://github.com/xyzxyz442/x442-skills/commit/606271ef2fd8ff52920e55b6425e8870c705cc9d))
- **feature:** verify trackers and homes offline ([78e2735](https://github.com/xyzxyz442/x442-skills/commit/78e2735f1eae2dba98c7dcf459bec1179e769c47))
- **setup:** keep per-repository trackers across a re-install ([8b0ba79](https://github.com/xyzxyz442/x442-skills/commit/8b0ba7989e18173c29774821eeb95ae34e839655))

### 🐞 Bug Fixes

- **bug:** name a handoff by its id in mirror output ([d6f4716](https://github.com/xyzxyz442/x442-skills/commit/d6f4716e78d9ad07ba29beb9ae4bcd66c80b6b2b))
- **bug:** name the tracker a refused reference belongs to ([e51c9e2](https://github.com/xyzxyz442/x442-skills/commit/e51c9e2e9e23dac2e7b4508b1982ee5d0dff7b69))
- **bug:** never let a derived home refuse a write ([96b8599](https://github.com/xyzxyz442/x442-skills/commit/96b8599ae5f2fd1f8f0f324ddd5735d25ae9edb3))
- **bug:** refuse a board identity a shallow clone cannot support ([92e826b](https://github.com/xyzxyz442/x442-skills/commit/92e826b98fb7648c17b536d7b5e13c041fa8d8e6))
- **bug:** stop flagging a .local filename as a local hostname ([7bc6cf5](https://github.com/xyzxyz442/x442-skills/commit/7bc6cf5907af40ec7106405185d8323d7b68a4a1))
- **config:** update args for code-review-graph to include sentence-transformers ([aaecd0d](https://github.com/xyzxyz442/x442-skills/commit/aaecd0daf4ecab24c71718a568b4821b0526eba6))

### 📚 Documentation

- **docs:** design per-repository trackers for a shared board ([c7306cb](https://github.com/xyzxyz442/x442-skills/commit/c7306cb99d3a0c3a3bd79aa551a922cb86f0f82f))
- **docs:** document board kinds, tracker rules and machine references ([d0e1207](https://github.com/xyzxyz442/x442-skills/commit/d0e120759148b4a25126215e6ef3ce9ef4064282))
- **docs:** plan per-repository trackers and correct the design ([fd79fdf](https://github.com/xyzxyz442/x442-skills/commit/fd79fdfac9d1844cc327fa2376c1c8023d5a0c14))
- **docs:** record board kinds, lease-commit scoping, and tracker rules ([a1d629f](https://github.com/xyzxyz442/x442-skills/commit/a1d629f2c25ac1eba0660e898027726469225ebb))
- **docs:** record per-repository trackers in ADR 0017 and the glossary ([76a79c5](https://github.com/xyzxyz442/x442-skills/commit/76a79c52c15d621e4597e258c253f18863687a6f))
- **docs:** refresh the handoff usage guide and diagrams ([afef3d3](https://github.com/xyzxyz442/x442-skills/commit/afef3d355d8759edf2597b543304ccbba2f69fc3))
- **docs:** stop claiming the verifier checks child-board links ([d8530cf](https://github.com/xyzxyz442/x442-skills/commit/d8530cfcc98da9c143517f08a97b46f53a264c13))

### 🧼 Code Refactoring

- **refactor:** share the tracker-rule helpers across the CLI ([19620ec](https://github.com/xyzxyz442/x442-skills/commit/19620ecf8e54322fda6484db0470ac10a77a049d))
- **refactor:** use the glossary's board terms in new code ([e1b9099](https://github.com/xyzxyz442/x442-skills/commit/e1b9099fabf61b00c5030a34d5d5d75cf2680ca5))

## [0.14.0](https://github.com/xyzxyz442/x442-skills/compare/v0.13.0...v0.14.0) (2026-09-20)

### 🚀 Features

- **feature:** delegate a bundle as a parent issue with child briefs (ADR 0015) ([81f16a2](https://github.com/xyzxyz442/x442-skills/commit/81f16a211cda111c3859496d30ad501c252976ad))
- **feature:** hand work back for review without closing it (ADR 0015) ([a175dc5](https://github.com/xyzxyz442/x442-skills/commit/a175dc56f92f4869fe835cb76db916c5005982cd))
- **feature:** name a reviewer and project it as a tracker assignee, schema 3 ([27d00dc](https://github.com/xyzxyz442/x442-skills/commit/27d00dc01a632fe729b4361ecc0f5ff17394ace6))
- **feature:** re-cut executed_by as human-in-the-loop, not who acted (ADR 0015) ([9f9e71e](https://github.com/xyzxyz442/x442-skills/commit/9f9e71e3a249bd95f38a27f827a6a6bd1cdb4356))

### 🐞 Bug Fixes

- **bug:** bump hooks.sh to schema 3 so the banner stops crying drift ([066155c](https://github.com/xyzxyz442/x442-skills/commit/066155c674ab0ac0f0fc9813628de52430bd69d9))
- **bug:** say why an ownership check refused when no session id exists ([69d7334](https://github.com/xyzxyz442/x442-skills/commit/69d7334be7860663a85aa624a8d51cc233e260a1))
- **bug:** survive an empty --tools on bash 3.2 in both installers ([ce82da1](https://github.com/xyzxyz442/x442-skills/commit/ce82da19bd30d128c88b1a8c16838aec1feaed20))
- **docs:** escape the pipe that split the delegate-handoff table row ([2cc6356](https://github.com/xyzxyz442/x442-skills/commit/2cc6356c87f70fe0022551c79b6e162eb83ea547))
- **test:** pin the selftest's session id so lease ownership is hermetic ([b09bdc8](https://github.com/xyzxyz442/x442-skills/commit/b09bdc8a42f0c2be88fa1981f1b3df28146f8f15))

### 📚 Documentation

- **docs:** add usage guides for the handoff and secret-guard suites ([756eea0](https://github.com/xyzxyz442/x442-skills/commit/756eea07cf41812b057b82db483b0da719f165a4))
- **docs:** correct the migration count in ADR 0016 and record the outcome ([6ddae62](https://github.com/xyzxyz442/x442-skills/commit/6ddae621140660ca364d4dd642b7b854c9982547))
- **docs:** re-cut ADR 0015's executed_by onto the human-in-the-loop axis ([c9d577a](https://github.com/xyzxyz442/x442-skills/commit/c9d577a53a69ac4e7e29a4b4afa2982e29adb800))
- **docs:** record ADR 0015 for the review gate, bundle export, and HITL evidence ([80bfdc2](https://github.com/xyzxyz442/x442-skills/commit/80bfdc2adec8887ddd0bc37d253280e543b8269d))
- **feature:** document the senior/junior loop and accept ADR 0015 ([c4ab3fa](https://github.com/xyzxyz442/x442-skills/commit/c4ab3fae88b864a8932d4c26157a89e401a5ae52))

### 🧪 Tests

- **feature:** cover the sub-index sweep and the mirror-workflow installer ([97039e9](https://github.com/xyzxyz442/x442-skills/commit/97039e9d42f8a05dc04ec9788d8d3fc5e799d902))
- **test:** guard the brief against leaking the reviewer handle ([a3e0c78](https://github.com/xyzxyz442/x442-skills/commit/a3e0c78a5f9ca99373f089748b1e80ff03a0ed10))

### 🔁 CI/CD

- **ci:** refuse a payload edit that does not move its payload.version ([eb31b41](https://github.com/xyzxyz442/x442-skills/commit/eb31b41e0dd136ccc28db7a462707477ccda3982))
- **ci:** run both selftests on bash 5 and bash 3.2 ([b5e0431](https://github.com/xyzxyz442/x442-skills/commit/b5e0431e8a01f0e8d2302d9870c770a8dc7c163a))

### 🧹 Miscellaneous Chores

- **release:** bump the payload to 50 for the advisory-mode refusal fix ([77c88f2](https://github.com/xyzxyz442/x442-skills/commit/77c88f26e245225117b7e5e8739767cbeeef1aae))

## [0.13.0](https://github.com/xyzxyz442/x442-skills/compare/v0.12.8...v0.13.0) (2026-09-18)

### 🚀 Features

- **feature:** add an optional Ruled out section and release --ruled-out (ADR 0012) ([2919853](https://github.com/xyzxyz442/x442-skills/commit/2919853b6de6a5ec86593f52e0f41384d17afbc3))
- **feature:** add handoff checkpoint to publish progress without releasing ([fefacb8](https://github.com/xyzxyz442/x442-skills/commit/fefacb8a0e81a267eccf319dbbd314bff66c36c7))
- **feature:** add handoff show to read a doc by id, never by path (ADR 0012) ([cf2e366](https://github.com/xyzxyz442/x442-skills/commit/cf2e36697d605c8f3ba9e99757f8a60aeb259d30))
- **feature:** attach an external tracker per board by reference, schema 2 ([1b4ed87](https://github.com/xyzxyz442/x442-skills/commit/1b4ed87461adebacac883f67558ab7144f24c9de))
- **feature:** delegate through an issue and mirror open work into a tracker ([f1eb27d](https://github.com/xyzxyz442/x442-skills/commit/f1eb27d7200c8704e2d8fe0dc5cd17b392231598))
- **feature:** detect boards two parent levels up and stop on ambiguity ([812316a](https://github.com/xyzxyz442/x442-skills/commit/812316abf375341ed4faeff54523c11f8e20bcaa))
- **feature:** detect what needs ignoring in setup and verify, and suggest only ([4ac73b9](https://github.com/xyzxyz442/x442-skills/commit/4ac73b933c6473f27b825121f52cadecebdb63bc))
- **feature:** install a mirror workflow on request (ADR 0011) ([c7b0c31](https://github.com/xyzxyz442/x442-skills/commit/c7b0c317e06f349bbaa9dbf14d46a87e80e863b5)), references [#11](https://github.com/xyzxyz442/x442-skills/issues/11)
- **feature:** move a handoff between boards with a remote-based trust check ([e1cedb2](https://github.com/xyzxyz442/x442-skills/commit/e1cedb244cbfb500bf582efad1f2c8eab3adf1bf))
- **feature:** project a bundle as native sub-issues (ADR 0014) ([dc9c264](https://github.com/xyzxyz442/x442-skills/commit/dc9c264d163d52cfd8fff8a7b75b38c4bdc22d10))
- **feature:** publish to a public tracker only by double opt-in (ADR 0013) ([8c2704a](https://github.com/xyzxyz442/x442-skills/commit/8c2704ab9c29f12a82e262105a934dcd0de5f886))
- **feature:** record a developer's own board in handoff.local.json ([0a86072](https://github.com/xyzxyz442/x442-skills/commit/0a860728f64fa376ac66f4a9ae04dcbe39fd6d45))
- **feature:** report tracker drift instead of reconciling it (ADR 0014) ([9018f71](https://github.com/xyzxyz442/x442-skills/commit/9018f7186d80e5ea2d3fd33a1aadbe1f3e203d9c))
- **feature:** restore held-lease context after compaction on Claude Code (ADR 0012) ([d1a56bb](https://github.com/xyzxyz442/x442-skills/commit/d1a56bb49791dd6f719ac91040a126d998e3c752))

### 🐞 Bug Fixes

- **bug:** apply the code-review decisions on board resolution and move ([34a23b5](https://github.com/xyzxyz442/x442-skills/commit/34a23b56288572a1e1cb781c7265b55f3dde6fa4))
- **bug:** apply the code-review findings on the tracker mirror and public-repo guard ([10ed918](https://github.com/xyzxyz442/x442-skills/commit/10ed918f4596e562469073d8102067a0222f9725))
- **bug:** classify a split-payload board as current and count sectioned docs ([7594446](https://github.com/xyzxyz442/x442-skills/commit/7594446954d5bc621b08f6593fb926f1839edf0b))
- **bug:** close four code-review findings on board resolution and move ([01d75b6](https://github.com/xyzxyz442/x442-skills/commit/01d75b6c339aa726464b8cc5ec27b67050ae5047))
- **bug:** fix three defects found running the mirror against real GitHub ([c7edb12](https://github.com/xyzxyz442/x442-skills/commit/c7edb12676ad1c969fdb8ea0dfac516a4d655bf5))
- **bug:** keep a multi-id depends_on as separate ids ([e6c8397](https://github.com/xyzxyz442/x442-skills/commit/e6c83975af3742f8b26c418cc56ec1d6dce96932))
- **bug:** keep board resolution inside the repo and move the location cache into the board ([2bdaf67](https://github.com/xyzxyz442/x442-skills/commit/2bdaf67748c5dfc728670cc4bd62b63703732746))
- **bug:** keep compound-command rewrites and detect credentials in jsonl strings ([b2c6984](https://github.com/xyzxyz442/x442-skills/commit/b2c6984059cb4ab835ab7042fef044e4c8250c34))
- **bug:** let the fleet verifier accept a member wired with --local-wiring ([05e70ff](https://github.com/xyzxyz442/x442-skills/commit/05e70ffb015d35e008f42fc469e572d599556bf4))

### 📚 Documentation

- **docs:** accept ADR 0011 ([01a27a5](https://github.com/xyzxyz442/x442-skills/commit/01a27a548a6b8fd1ebd7e1e6df72229486fc0e46))
- **docs:** keep solo session continuity off the handoff board ([979f7ec](https://github.com/xyzxyz442/x442-skills/commit/979f7ec023a163f0f249585e20c6961bd0348282))
- **docs:** move the repo-location cache out of the user layer in ADR 0010 ([bc9064a](https://github.com/xyzxyz442/x442-skills/commit/bc9064a8ecc17344a509376c2f84cbb75e2e84b9))
- **docs:** record ADR 0014 for bundles as native sub-issues ([315e77e](https://github.com/xyzxyz442/x442-skills/commit/315e77e273ce2b61e0cf2ff7dbd2cd63557c3ba6))
- **docs:** record board resolution and tracker attachment as ADRs 0010 and 0011 ([5e2bdb3](https://github.com/xyzxyz442/x442-skills/commit/5e2bdb361ac3a2c47edf5ded9007b4a3c2fd107e))
- **docs:** record post-compaction context and the Ruled out section as ADR 0012 ([ad70fd0](https://github.com/xyzxyz442/x442-skills/commit/ad70fd069a6801cacd62ad6bbeb0d52d46b554ed))
- **docs:** size bundle children as slices and confirm them before filing ([65824db](https://github.com/xyzxyz442/x442-skills/commit/65824db1f76af7c64f45f3110b5f846eb8bc2756))
- **docs:** sync the catalog, README, and skill index with ADR 0012 ([4c3497a](https://github.com/xyzxyz442/x442-skills/commit/4c3497a0e84ab8e53dc0c8b5754caa274bd0e660))
- **docs:** sync the handoff suite summaries with ADRs 0010 and 0011 ([34f9695](https://github.com/xyzxyz442/x442-skills/commit/34f96957d1c2108a71480ed312010a4cc7f20299))

### 🧼 Code Refactoring

- **refactor:** split cmd_move into steps and share one board reader ([4bc836e](https://github.com/xyzxyz442/x442-skills/commit/4bc836eabf618736243a4bd7737f6779413c8eeb))

## [0.12.8](https://github.com/xyzxyz442/x442-skills/compare/v0.12.7...v0.12.8) (2026-09-16)

### 🐞 Bug Fixes

- **bug:** bound a flag value at shell separators in the read guard ([712c8a7](https://github.com/xyzxyz442/x442-skills/commit/712c8a7fa0cb4b969bc6e2badbccd6a904697067))

### 📚 Documentation

- **docs:** record the read-guard backstop as ADR 0009 and wire its tests ([8bca94e](https://github.com/xyzxyz442/x442-skills/commit/8bca94e5af29d53a865373da3d3016b447ca60d5))

## [0.12.7](https://github.com/xyzxyz442/x442-skills/compare/v0.12.6...v0.12.7) (2026-09-13)

### 🐞 Bug Fixes

- **bug:** document full-path invocation and route unresolved backup reads ([9e4e0cd](https://github.com/xyzxyz442/x442-skills/commit/9e4e0cdecc7c9fc75148ab7a62afb0fb8d7c2fb3))
- **bug:** redact credential files whose names carry a backup suffix ([439c5fd](https://github.com/xyzxyz442/x442-skills/commit/439c5fd81a62e18182fed5acdf711a47cea0a17b))

## [0.12.6](https://github.com/xyzxyz442/x442-skills/compare/v0.12.5...v0.12.6) (2026-09-13)

### 🐞 Bug Fixes

- **bug:** redact helm and kubernetes yaml and guard the read tool ([880ba10](https://github.com/xyzxyz442/x442-skills/commit/880ba1023ea0c495e32457fcfd2c8384bcfe8fe7))
- **docs:** say setup-handoff writes the user-level cli only under --no-vendor-cli ([59aea46](https://github.com/xyzxyz442/x442-skills/commit/59aea4626c5b2c766994bcbf95254f53c59bc903))

## [0.12.5](https://github.com/xyzxyz442/x442-skills/compare/v0.12.4...v0.12.5) (2026-09-08)

### 🐞 Bug Fixes

- **test:** give the empty-$HANDOFF_BIN regression a rung to fall through to ([961d6f8](https://github.com/xyzxyz442/x442-skills/commit/961d6f8b968b3173ea6008f321d3801d0a5b86d1))

## [0.12.4](https://github.com/xyzxyz442/x442-skills/compare/v0.12.3...v0.12.4) (2026-09-08)

### 🐞 Bug Fixes

- **bug:** ask instead of rewriting a read inside an embedded shell ([ac0e452](https://github.com/xyzxyz442/x442-skills/commit/ac0e4523b31e126f33612b83c9adfb374e0c17ac))
- **bug:** recognise compose and VM shells as embedded shells ([573bfc1](https://github.com/xyzxyz442/x442-skills/commit/573bfc1107c2bb844b3b2b322487a4fb9292135d))

### 🧪 Tests

- **test:** pin the embedded-shell decision table as permanent cases ([9b06822](https://github.com/xyzxyz442/x442-skills/commit/9b068225c4dea41e1052c335464e99e7073b55bd))
- **test:** stop the grader installing a CLI into the real home ([134afc4](https://github.com/xyzxyz442/x442-skills/commit/134afc40db598b8d73cadae169e3e8d895ac2a15))

## [0.12.3](https://github.com/xyzxyz442/x442-skills/compare/v0.12.2...v0.12.3) (2026-09-07)

### 🐞 Bug Fixes

- **test:** refresh the handoff fixture boards to payload 30 ([91174c4](https://github.com/xyzxyz442/x442-skills/commit/91174c4e2787349726ebc3506bae7420f3f16e2c))
- **test:** sync the legacy-config fixture mirrors to payload 30 ([90a4043](https://github.com/xyzxyz442/x442-skills/commit/90a40433f14bbe045f29727870ae395ebfaf2a06))

### 🔁 CI/CD

- **ci:** refuse a payload bump that leaves the fixture boards behind ([db843c1](https://github.com/xyzxyz442/x442-skills/commit/db843c1a51bcdc010b7c9c1650430f8fb3c564d6))

## [0.12.2](https://github.com/xyzxyz442/x442-skills/compare/v0.12.1...v0.12.2) (2026-09-07)

### 🐞 Bug Fixes

- **bug:** let a board run the CLI it was installed with ([eb1beeb](https://github.com/xyzxyz442/x442-skills/commit/eb1beeb91e96f386912c0f96b85d45efa84a51d2))

## [0.12.1](https://github.com/xyzxyz442/x442-skills/compare/v0.12.0...v0.12.1) (2026-09-05)

### 🐞 Bug Fixes

- **bug:** stop pipefail discarding grep -q results on large docs ([a638e35](https://github.com/xyzxyz442/x442-skills/commit/a638e350b031944f6302c72dda650dfc015567ed))
- **setup:** stop requiring a husky dependency nothing invokes ([5357029](https://github.com/xyzxyz442/x442-skills/commit/5357029c52468f1bce4c7a2acd7306a32d0ebe21))

## [0.12.0](https://github.com/xyzxyz442/x442-skills/compare/v0.11.4...v0.12.0) (2026-09-05)

### 🚀 Features

- **feature:** add the credential detection and redaction engine ([4c0e3ca](https://github.com/xyzxyz442/x442-skills/commit/4c0e3cab9060d0809c67147c8d36c402a1d66c13))
- **feature:** add the secret-guard AGENTS.md block and its splice ([4b7eeaf](https://github.com/xyzxyz442/x442-skills/commit/4b7eeafd8928533e1751bad6486f8d6235d3fcd6))
- **feature:** add the secret-guard verifier ([6472702](https://github.com/xyzxyz442/x442-skills/commit/6472702d80b799a0a6fb4093986d1effe47e3522))
- **feature:** add the setup-secret-guard installer and its settings merge ([76f9ff6](https://github.com/xyzxyz442/x442-skills/commit/76f9ff60046ce6b2de59225d729335b08ef5ff9f))
- **feature:** converge the consent gate onto the shared credential engine ([53dc72d](https://github.com/xyzxyz442/x442-skills/commit/53dc72d09f753225e256e56d4f983bb48a5bfdb3))

### 🐞 Bug Fixes

- **bug:** degrade the consent gate to a bash reader instead of exiting open ([18b4b11](https://github.com/xyzxyz442/x442-skills/commit/18b4b117316310bde0079bc615d4ed3e69f2d509))
- **bug:** let --dry-run show the whole plan and stop claiming it wired anything ([d2440a7](https://github.com/xyzxyz442/x442-skills/commit/d2440a7b96125225f7070a3058215eabf947c092))
- **bug:** make the secret-guard installer executable ([a6ea39d](https://github.com/xyzxyz442/x442-skills/commit/a6ea39dbbe6c6a1fc556b355395faaf988710d4b))
- **bug:** ship the absolute-path deny anchors that were missing ([a1a0ddd](https://github.com/xyzxyz442/x442-skills/commit/a1a0dddd1f32f05a1d53943ac03f4b1e7a426012))
- **bug:** tell a command from an argument that merely looks like one ([1d7a8df](https://github.com/xyzxyz442/x442-skills/commit/1d7a8dfe276326810512f5a5ca5fcd2645520646))
- **graph-hooks:** stop inferring a cloud embedding provider from an ambient key ([5f54a4e](https://github.com/xyzxyz442/x442-skills/commit/5f54a4e4f7e7ecef0ba8b0a4a128783b55d01db2))
- **setup:** track the git hooks so worktrees actually run them ([626c555](https://github.com/xyzxyz442/x442-skills/commit/626c555a81ef6ffacf604e47757f4490fb81cca1))
- **test:** refresh the stale graph-hooks payload in every fixture ([87476f6](https://github.com/xyzxyz442/x442-skills/commit/87476f6c00a25733dcb4bd064a346c2457cd6b8e))

### 📚 Documentation

- **adr:** record the upstream embedding-provider boundary as ADR 0007 ([d71819a](https://github.com/xyzxyz442/x442-skills/commit/d71819a668cbdaa15616591cd8f098f82ea6f738))
- **docs:** add secret guard, detection and redaction to the glossary ([017be1a](https://github.com/xyzxyz442/x442-skills/commit/017be1acfa4d5ed41fe1d84380cf7df941aec3e5))
- **docs:** index the setup-secret-guard skill ([34010ff](https://github.com/xyzxyz442/x442-skills/commit/34010ffbbdd9bb64d1c8873e208a76a53201e8ab))
- **docs:** normalise masking and scrubbing onto redaction ([fa329f5](https://github.com/xyzxyz442/x442-skills/commit/fa329f58a6dce33f6aadb90739e0cd4639523a40))
- **docs:** record one credential engine resolved through a cascade ([73e6070](https://github.com/xyzxyz442/x442-skills/commit/73e607042d75092eef1d168d8aed79e812f3e9d7))
- **docs:** settle outbound export as refuse, and say to rotate ([11b83f7](https://github.com/xyzxyz442/x442-skills/commit/11b83f77f8db01db683815cc9963820b1b976537))
- **graph-hooks:** document the providers this skill recognises but does not drive ([a7d233c](https://github.com/xyzxyz442/x442-skills/commit/a7d233c27638b56b7818def903af5422e698e4ec))

### 💅 Styles

- **other:** apply the formatting the worktree commits skipped ([fb43e5b](https://github.com/xyzxyz442/x442-skills/commit/fb43e5b27ce97a54046d1d00281cce9a2d5b5e09))

### 🧪 Tests

- **graph-hooks:** guard the embedding-provider defects with an offline eval ([f1bab64](https://github.com/xyzxyz442/x442-skills/commit/f1bab642c31eea899ca38205065de6a43bc28c9f))
- **test:** add the setup-secret-guard harness with leak cases ([43ad0ef](https://github.com/xyzxyz442/x442-skills/commit/43ad0ef66fe71ad534789f8082515d1dc6b76f92))
- **test:** assert the rewritten command actually runs and masks ([9efc5e5](https://github.com/xyzxyz442/x442-skills/commit/9efc5e58db1b38704cbb80670fb8df4552a2f1e7))
- **test:** grade the over-firing half, not only the leaks ([4a664b4](https://github.com/xyzxyz442/x442-skills/commit/4a664b475a0ac920ed8670f1a5bf6a030abd9f7d))
- **test:** pin the credential-read probe instead of inheriting the machine's guard ([e2a0490](https://github.com/xyzxyz442/x442-skills/commit/e2a04905f8af7912065e73eaf51c1d315529a205))

### 🧹 Miscellaneous Chores

- **graph-hooks:** lift this repo's own install to payload 3 ([a44cd94](https://github.com/xyzxyz442/x442-skills/commit/a44cd94488e074f97fbbce1b3dcb5935da7f5ba0))

## [0.11.4](https://github.com/xyzxyz442/x442-skills/compare/v0.11.3...v0.11.4) (2026-09-04)

### 🐞 Bug Fixes

- **config:** lint-staged skipped JavaScript too ([631c6ae](https://github.com/xyzxyz442/x442-skills/commit/631c6aea713503416255c20a948fd4e60a8e7710))
- **config:** stop commitlint warning about footers on ordinary prose ([023b8c1](https://github.com/xyzxyz442/x442-skills/commit/023b8c13a7ace694130a51fda7318d2f7973153d))

## [0.11.3](https://github.com/xyzxyz442/x442-skills/compare/v0.11.2...v0.11.3) (2026-09-04)

### 🐞 Bug Fixes

- **config:** lint-staged never checked shell, the language this repo is written in ([da50085](https://github.com/xyzxyz442/x442-skills/commit/da500859dd42aeffab57c16cc76fd230dbdb9a26))

## [0.11.2](https://github.com/xyzxyz442/x442-skills/compare/v0.11.1...v0.11.2) (2026-09-04)

### 🐞 Bug Fixes

- **bug:** close the unknown-flag class at its fifth site, cmd_list ([a758c42](https://github.com/xyzxyz442/x442-skills/commit/a758c42cc3993d1c17e2d42acfe00cf9cda62be8))

## [0.11.1](https://github.com/xyzxyz442/x442-skills/compare/v0.11.0...v0.11.1) (2026-09-04)

### 🐞 Bug Fixes

- **bug:** refuse an unknown flag instead of swallowing it ([6ebbdab](https://github.com/xyzxyz442/x442-skills/commit/6ebbdab48fe0d33574047424356c4d8e734bf074))
- **test:** freeze the payload once per selftest run ([082c204](https://github.com/xyzxyz442/x442-skills/commit/082c2042c15e60ecf1d8476d7bdc9562e86ebfd0))

### 📚 Documentation

- **docs:** correct manifest naming and harness-count drift after v0.11.0 ([6896022](https://github.com/xyzxyz442/x442-skills/commit/6896022632a663a15cc162c1dddbf16653a0f84c))

## [0.11.0](https://github.com/xyzxyz442/x442-skills/compare/v0.10.0...v0.11.0) (2026-09-04)

### 🚀 Features

- **build:** add --personal opt-in to the skill link scripts ([00fc494](https://github.com/xyzxyz442/x442-skills/commit/00fc494c23a6f261b6eb2e61c14de4f7ecb5eb0f))
- **ci:** enforce the standalone rule on pre-commit and in CI ([03b25b7](https://github.com/xyzxyz442/x442-skills/commit/03b25b7db5ad3e4dba6659600cfef442342e7e63))
- **feature:** --local-wiring, for a member of a board it does not own ([e675117](https://github.com/xyzxyz442/x442-skills/commit/e675117afbb9bb300e60d465d3b29c89d4657a65))
- **feature:** add a ranked agent ladder, delegation modes, and kind-based routing ([fb90f43](https://github.com/xyzxyz442/x442-skills/commit/fb90f434cee70215a8bcdbc73b0da78989390ac2))
- **feature:** add handoff export for offline execution briefs ([958eca6](https://github.com/xyzxyz442/x442-skills/commit/958eca649d86af8706b02c9151e0dac522ac537b))
- **feature:** add per-vendor adapters for delegated dispatch ([e6cddbf](https://github.com/xyzxyz442/x442-skills/commit/e6cddbfc36d57912fdd917ce53040f72d762c910))
- **feature:** add repair-handoff ([25501d9](https://github.com/xyzxyz442/x442-skills/commit/25501d96a4b3b6aab500b5032b80e4823de29077))
- **feature:** add repo identity helpers and a sourceable guard to the handoff CLI ([da05c4d](https://github.com/xyzxyz442/x442-skills/commit/da05c4da5e28f6b7116b74beceffa67460bc04c1))
- **feature:** add run-delegate-agent skill ([d5f7204](https://github.com/xyzxyz442/x442-skills/commit/d5f72042d7703f46f2413659d56a59d4523fee3e))
- **feature:** add setup-delegate-agent skill ([b629f57](https://github.com/xyzxyz442/x442-skills/commit/b629f57a1cb04b64eb710932ea6b2fc8e5b3088f))
- **feature:** add the handoff brief template and section extraction ([a2ddb65](https://github.com/xyzxyz442/x442-skills/commit/a2ddb65090b0534ca542fc7039039d29063e74af))
- **feature:** adopt a CLAUDE_CONFIG_DIR as a delegation backend profile ([e047832](https://github.com/xyzxyz442/x442-skills/commit/e047832a31c6e5d3d32d6948dd88c8d9bdcd272a))
- **feature:** document schema — typed edges, environment, role, and queryable evidence ([22da9e9](https://github.com/xyzxyz442/x442-skills/commit/22da9e99f7a6c89c1ff82e76b351a0e22a9164c2))
- **feature:** enforce the no-secret rule at both dispatch boundaries ([35f3649](https://github.com/xyzxyz442/x442-skills/commit/35f36492d8193fa5c0007ea4e38d504046bac294))
- **feature:** gate credential exposure asymmetrically in the consent hook ([fd941cc](https://github.com/xyzxyz442/x442-skills/commit/fd941ccf3c0b40168461f67cd1f0bf22a5d61580))
- **feature:** generate the orchestrator children table from child frontmatter ([676a69e](https://github.com/xyzxyz442/x442-skills/commit/676a69ea79705ff2c92d0a87a33e1db377e59c38))
- **feature:** install machinery and render the roster from the resolved cascade ([32f7c62](https://github.com/xyzxyz442/x442-skills/commit/32f7c6274e1ffe30da172616e9f63fb8f8e741be))
- **feature:** make the handoff board shareable — remote, root-commit identity, push-CAS leases ([f8b9dc4](https://github.com/xyzxyz442/x442-skills/commit/f8b9dc45c67b1658c93763ae266850d43f87f19e))
- **feature:** reach local models through copilot BYOK, and name silent tool-call failures ([70d0017](https://github.com/xyzxyz442/x442-skills/commit/70d00170bdffeb3d96ccb131699162867aec64ac))
- **feature:** read a returned brief back onto the board without trusting its status ([e7f99c4](https://github.com/xyzxyz442/x442-skills/commit/e7f99c4080633722064b1cf72704075b3bf62915))
- **feature:** render the schema — environment ladder, spec links, advisory backlinks ([da12566](https://github.com/xyzxyz442/x442-skills/commit/da125666dcfc44ef03bcda0feb1fab0b9181f102))
- **feature:** resolve cross-repo brief identity from the group manifest ([89f99b7](https://github.com/xyzxyz442/x442-skills/commit/89f99b7d4484a57fc5c15d4f52b2416555d697f2))
- **feature:** schema versioning and gated migration ([38ac7d6](https://github.com/xyzxyz442/x442-skills/commit/38ac7d6969df16b5944ab9dc6aa55109de547243))
- **feature:** security model — sensitivity, write-path scanning, outbound redaction ([f64f355](https://github.com/xyzxyz442/x442-skills/commit/f64f355c6b63261204ce03c362d4e0ce0331cd92))
- **feature:** separate board from binary — dispatcher, CLI ladder, board override ([17a602f](https://github.com/xyzxyz442/x442-skills/commit/17a602f78fddaa4cadd16198e0efef5245e0afa6))
- **feature:** show a repo provider in the brief instead of a bare host ([e04e86d](https://github.com/xyzxyz442/x442-skills/commit/e04e86d9824f891f5aabaef69aa09556918d54ef))
- **feature:** split the roster into register-delegate-agents ([612f49d](https://github.com/xyzxyz442/x442-skills/commit/612f49d69e3aa1a9af277c9ecf083c5d36cbcd38))
- **feature:** surface delegated and review-pending handoffs in list and release ([f4fe230](https://github.com/xyzxyz442/x442-skills/commit/f4fe23003e8cf79d1e01d66c011be1653b0ac314))
- **feature:** verify --json — stable findings for the advisory half of the board ([9e73b51](https://github.com/xyzxyz442/x442-skills/commit/9e73b51fbf702620eb634037f5cad01935bf8a9b))
- **setup:** add a payload-version stamp to setup-delegate-agent ([f22063b](https://github.com/xyzxyz442/x442-skills/commit/f22063bbdccde345b7da21460c5eb9d20e4dfb0a))
- **setup:** add the handoff config precedence resolver ([eb5c38d](https://github.com/xyzxyz442/x442-skills/commit/eb5c38d2ef4745e3fee769a69b6dc8e543f871b2))
- **setup:** install the brief template and bump the handoff payload to 3 ([0153a50](https://github.com/xyzxyz442/x442-skills/commit/0153a501928cef336e7f05e7a8e59a8687538872))
- **setup:** migrate hook-command env into a repo config ([acca4e9](https://github.com/xyzxyz442/x442-skills/commit/acca4e991ef1414e83163ad52a82ca8da1226d32))
- **setup:** notice unhealthy board state at session start ([4cb3bd0](https://github.com/xyzxyz442/x442-skills/commit/4cb3bd09cd89a24d73fd759f9a638738a74c0f28))
- **setup:** report payload drift from the verifiers ([42f4778](https://github.com/xyzxyz442/x442-skills/commit/42f4778b627569e0fd0c52141d5ef36d3c37ec66))
- **setup:** report the effective handoff config from the verifier ([8587b8e](https://github.com/xyzxyz442/x442-skills/commit/8587b8e48cdbe7fa4765e360ad18c6d94f24fbd7))
- **setup:** resolve hook identity from repo config, not the command line ([46fe8fb](https://github.com/xyzxyz442/x442-skills/commit/46fe8fb2a2e1ea02ca4bc8400b49b9f9d1d95357))
- **setup:** stamp installed payloads with a version ([3a0fdff](https://github.com/xyzxyz442/x442-skills/commit/3a0fdff3c76c1de68e06da68d4bfb51a8080777a))
- **test:** finish the --json rollout — all 7 verifiers now emit findings ([7fb248c](https://github.com/xyzxyz442/x442-skills/commit/7fb248c26b25d4920f4eff5894ef6d67c1030c6b))
- **test:** give three more verifiers a --json findings channel ([3932295](https://github.com/xyzxyz442/x442-skills/commit/39322956a037ed5cdf754355bda5693fcfcea487))

### 🐞 Bug Fixes

- **bug:** a continue in a case arm exempted archived docs from the schema count ([0c22ee4](https://github.com/xyzxyz442/x442-skills/commit/0c22ee4bc75e7d553d29b26723c947f09ee5baeb))
- **bug:** claim before stamping in handoff export, guard pipe and empty REPO_DIR ([ca61e30](https://github.com/xyzxyz442/x442-skills/commit/ca61e305d8cdbcc4034c1734672ba7315bf980ec))
- **bug:** clear the lease on every handoff release path ([bf4f99b](https://github.com/xyzxyz442/x442-skills/commit/bf4f99b2687510bf52ef2c610e76ddc1cdf21f5e))
- **bug:** close frontmatter injection and delegation gaps found in whole-branch review ([789a692](https://github.com/xyzxyz442/x442-skills/commit/789a6929ed615d4e341c1fdd8c4d2c3fe959820a))
- **bug:** close import --result's colon-fold, secret-scan, and awk-escaping gaps ([5378a3e](https://github.com/xyzxyz442/x442-skills/commit/5378a3e503296c35b014b6d171051e73da2bce45))
- **bug:** detect hook command drift, and resolve verifier helpers absolutely ([19902ef](https://github.com/xyzxyz442/x442-skills/commit/19902ef575a4f3359f3298388ac9dd584685205a))
- **bug:** doc.schema.behind counted an archive that migrate cannot reach ([756f2ef](https://github.com/xyzxyz442/x442-skills/commit/756f2efb75fec3048f607c602c722f9d62a10e67))
- **bug:** fail loudly when a done handoff cannot be archived ([e1b8c94](https://github.com/xyzxyz442/x442-skills/commit/e1b8c94b12b077b5da3e95bc25fb4c8dc13cf805))
- **bug:** honor board config for the lease TTL ([ab6268e](https://github.com/xyzxyz442/x442-skills/commit/ab6268e9afc82d34a29574f7f860b4262abebb16))
- **bug:** hook merges own their groups — stop deleting each other's ([9efbf93](https://github.com/xyzxyz442/x442-skills/commit/9efbf93147fabee65255180f17e17158f730b4dc))
- **bug:** let a same-account delegate authenticate, and stop gating delegates ([e99b94c](https://github.com/xyzxyz442/x442-skills/commit/e99b94cafd1e9f8d89197dd96270c613746d2403))
- **bug:** make a real dispatch reach the agent on a stock macOS ([4f96637](https://github.com/xyzxyz442/x442-skills/commit/4f9663726349b9e17412ca69e8369121ff836331))
- **bug:** map copilot dispatches onto permission kinds, not tool names ([7937a73](https://github.com/xyzxyz442/x442-skills/commit/7937a730007c3f8fbc7fc97933ad7a9f3e8bdd38))
- **bug:** read board config through the resolver, not by grepping a filename ([c21f46f](https://github.com/xyzxyz442/x442-skills/commit/c21f46fd942efcf3a0f034be431ca3164a36fcd0))
- **bug:** reject a trailing or flag-shaped value in setup-handoff's arg loop ([2dc7e90](https://github.com/xyzxyz442/x442-skills/commit/2dc7e908b3d655f4102954fab56979e863405746))
- **bug:** report provider unknown when a repo has no origin remote ([e87b00b](https://github.com/xyzxyz442/x442-skills/commit/e87b00b85ac2bbd7d66d38f80b2b815e065d1cd1))
- **bug:** rewrite the AGENTS.md handoff block instead of only injecting it ([1c80868](https://github.com/xyzxyz442/x442-skills/commit/1c808680e3ce6885862c4a96f162219009e9395d))
- **bug:** say when a grouped handoff board has no section in scope ([6a02814](https://github.com/xyzxyz442/x442-skills/commit/6a028148a7ece9314e855f3d31ed12e4bcd0597c))
- **bug:** split handoff --children on commas only and resolve legacy ids ([1ce204c](https://github.com/xyzxyz442/x442-skills/commit/1ce204cdf6b7db6750d7fd3fd5c0c30e7617c2b1))
- **bug:** stop eval-of-config from masking handoff_config_load failures ([11c16ec](https://github.com/xyzxyz442/x442-skills/commit/11c16ec606b0275a0f909faf4626b043cb12d279))
- **bug:** stop export refusing on a lease the acting session already holds ([a107fa4](https://github.com/xyzxyz442/x442-skills/commit/a107fa4c300747d3d90338680708d421c90d2be4))
- **bug:** stop the installer rewriting tool configs that did not change ([a7658c8](https://github.com/xyzxyz442/x442-skills/commit/a7658c870e0c3b10cf5a4d948e78ee57e8e0ad36))
- **bug:** the graph verifier spent the operator's grep allowance on itself ([b47f101](https://github.com/xyzxyz442/x442-skills/commit/b47f101ed2916905c85dec23819e31d69e62893a))
- **bug:** the legacy boardPath alias silently beat the canonical board key ([db477f4](https://github.com/xyzxyz442/x442-skills/commit/db477f4480cd78cb5ff440638e5ec5fa8f6a264c))
- **bug:** the verifier only found a board whose directory was named handoff ([23bb73d](https://github.com/xyzxyz442/x442-skills/commit/23bb73d743e3e8d5564c9772b4f110b71ff72d8f))
- **config:** pin fast-uri past the 4.x advisories ([84636f1](https://github.com/xyzxyz442/x442-skills/commit/84636f1838838238a60293ca16fc84e38cef2704))
- **config:** point this repo's handoff board at itself ([97d06b4](https://github.com/xyzxyz442/x442-skills/commit/97d06b4a644c484230e414a61c3f253822e72a11))
- **docs:** make the orphaned-delegation check discoverable in repair-handoff ([7900e7d](https://github.com/xyzxyz442/x442-skills/commit/7900e7dc73177b95afd8c5c12544f2f28fb830b6))
- **docs:** remove colons from skill frontmatter values ([4027003](https://github.com/xyzxyz442/x442-skills/commit/4027003c827b94afa8e1bc45c725a353d90ab4d9))
- **docs:** replace foreign project names leaked into the config-scopes docs ([f61f1ef](https://github.com/xyzxyz442/x442-skills/commit/f61f1eff212e60527ecacfdbbd7788e7294b422a))
- **docs:** update generation timestamp in handoff index ([3fe2211](https://github.com/xyzxyz442/x442-skills/commit/3fe221166bfa84741ba4245173c0437be8aec766))
- **feature:** a write on a board that is behind offers the migration ([82c5fc8](https://github.com/xyzxyz442/x442-skills/commit/82c5fc8365444db3cd324e8358ce124fb24a82d0))
- **feature:** idempotent AGENTS.md splice, claim exits 0, graders on current filenames ([49e8921](https://github.com/xyzxyz442/x442-skills/commit/49e8921e1c0cf09a4f0f5a6770fbb7dcbfd7cdc9))
- **feature:** refuse silent downgrades — install gate and board schema gate ([9b2e267](https://github.com/xyzxyz442/x442-skills/commit/9b2e267edcf5abdcf8f99a98de47a9dcb88d8df1))
- **feature:** the other three AGENTS.md splices, and the assertion class that hid them ([cb31e7d](https://github.com/xyzxyz442/x442-skills/commit/cb31e7d4db1068e1425dbb9ddcf0bbd8d0a5202d))
- **setup:** fail closed loudly when a board has no config.sh ([f1a39f1](https://github.com/xyzxyz442/x442-skills/commit/f1a39f1ba2f76df88a3218154a6f7d1837eed652))
- **setup:** fall back to the resolved group when HANDOFF_GROUP is unset ([08a33b9](https://github.com/xyzxyz442/x442-skills/commit/08a33b94a82871c055e7136482dc67f080a6a195))
- **setup:** guard nulls and forbid silent repo-config drop without python3 ([14faf55](https://github.com/xyzxyz442/x442-skills/commit/14faf55c69d312e4690d08ddbfe40afc068bdfdb))
- **setup:** make the prefix-migration refusal all-or-nothing per file ([5f5944a](https://github.com/xyzxyz442/x442-skills/commit/5f5944accf572f98d5eb5e3cba2b203e3660b8a3))
- **setup:** merge board config.json instead of overwriting it ([7b7afbe](https://github.com/xyzxyz442/x442-skills/commit/7b7afbe2c3806690d1eba9ca7033928a75ea0dbc))
- **setup:** name the actual cause in the config-missing notice ([a096ce3](https://github.com/xyzxyz442/x442-skills/commit/a096ce38a5818ca5761ceda03ca5fafd24168beb))
- **setup:** propagate the frontmatter-injection fix to every installed handoff board ([2c2dc41](https://github.com/xyzxyz442/x442-skills/commit/2c2dc4162547336e2ddb62f123468e24b267256d))
- **setup:** propagate the provider frontmatter and bump the payload to 5 ([d71d9ef](https://github.com/xyzxyz442/x442-skills/commit/d71d9efae3c7d674384e3645c7dc70aad9658ec1))
- **setup:** propagate the provider-unknown fix and bump the payload to 6 ([2dbae00](https://github.com/xyzxyz442/x442-skills/commit/2dbae00c986a86da0047603e59baaabdfc663eda))
- **setup:** refresh this repo's stale handoff wiring by re-running the installer ([c29b358](https://github.com/xyzxyz442/x442-skills/commit/c29b358c4d530cebcd7a4267f1c4c9d27dffe825))
- **setup:** report a malformed config.json as one FAIL, not two ([fdc00ca](https://github.com/xyzxyz442/x442-skills/commit/fdc00ca92b3797bb017f122bbdd5f7cafb62104a))
- **setup:** stop a --kind value from swallowing the next flag in hooks.sh ([48131cc](https://github.com/xyzxyz442/x442-skills/commit/48131ccc4b72f126f813c857b66e1257c223d118))
- **setup:** stop the unknown-key check from PASSing on unparseable config.json ([32afe70](https://github.com/xyzxyz442/x442-skills/commit/32afe704e32fef1aa8aa95aacdfc841b4c516dfc))
- **setup:** stop write_board_config wiping a shared board's section config ([3386e66](https://github.com/xyzxyz442/x442-skills/commit/3386e66407ba9d6b6623f8490384ea249ce05d92))
- **setup:** write repo config from live env on fresh cross-repo installs ([da73cde](https://github.com/xyzxyz442/x442-skills/commit/da73cde100d769cf0c903b7f9dcc5220f74c915e))
- **test:** keep case out of command substitution so prettier cannot break the selftest ([2ad87ac](https://github.com/xyzxyz442/x442-skills/commit/2ad87ac85ccda4777c67dbe24b15869537ef0c15))
- **test:** stop the .gitignore swallowing a harness fixture ([f07f8da](https://github.com/xyzxyz442/x442-skills/commit/f07f8da0f364b52b71c81c0bf76a2fb07449783e))
- **test:** stop the verified_at check failing on a run that crosses midnight ([efd3ef0](https://github.com/xyzxyz442/x442-skills/commit/efd3ef0af58cd96a216f7a3fcebe80be290cb526))

### 📚 Documentation

- **docs:** add an AGENTS.md block-drift probe to repair-handoff step 2 ([dd78900](https://github.com/xyzxyz442/x442-skills/commit/dd7890021fc82e199e58d16645f8ea0d088306b2))
- **docs:** add compaction-brief guidance to run-handoff ([230b89f](https://github.com/xyzxyz442/x442-skills/commit/230b89f646229ee87fe6e80064de15bcecf942f2))
- **docs:** add the delegate-handoff skill and document the delegation loop ([05a251d](https://github.com/xyzxyz442/x442-skills/commit/05a251d22e50c43fb8381efda3289688ffa8d4a3))
- **docs:** archive the agents-block-drift handoff as done ([e27ae5f](https://github.com/xyzxyz442/x442-skills/commit/e27ae5f115c38927ebd5485d9d753afdcc13b541))
- **docs:** archive the hook-command-drift handoff as done ([cf0a9b4](https://github.com/xyzxyz442/x442-skills/commit/cf0a9b472d502272606cfc7642a04cb6a7457369))
- **docs:** archive the installer-write-churn handoff as done ([b770ed3](https://github.com/xyzxyz442/x442-skills/commit/b770ed37bd7b4bd712b733c66272468b182a02ba))
- **docs:** catalog register-delegate-agents and restate the pair's scope ([99c7c51](https://github.com/xyzxyz442/x442-skills/commit/99c7c5104a8d868e816ba791a96f5199381688b8))
- **docs:** catalog the delegate-agent skills under personal/ ([31fd3ef](https://github.com/xyzxyz442/x442-skills/commit/31fd3efacaae639efcc1679ffbe1aa8ee5e2b785))
- **docs:** commit the ADR-0001 companion documents ([75ef862](https://github.com/xyzxyz442/x442-skills/commit/75ef862b9e5b28eac246ccd2213c6502597f6acd))
- **docs:** design offline handoff delegation via export and import ([534779b](https://github.com/xyzxyz442/x442-skills/commit/534779b5ac32eca317bb4f4d40600d31b070b23a))
- **docs:** design the handoff configuration scopes ([abe0841](https://github.com/xyzxyz442/x442-skills/commit/abe0841abbafecf1ae562c0afcd3bf24348025dc))
- **docs:** document the handoff configuration scopes ([8fb370d](https://github.com/xyzxyz442/x442-skills/commit/8fb370d5e3c4bbd557ea7c43d0970776e0b29bad))
- **docs:** file handoffs for the board version guard, env naming, and deprecations ([126bc6c](https://github.com/xyzxyz442/x442-skills/commit/126bc6c1f886ea2a9848dd3dc6fd6db2107d09cd))
- **docs:** file the two handoffs deferred from the delegation review ([f2c8313](https://github.com/xyzxyz442/x442-skills/commit/f2c83130e805f59c29cd40fa5eafd5af89794669))
- **docs:** fix stale handoff index and example claims found in the doc sweep ([c7e36e7](https://github.com/xyzxyz442/x442-skills/commit/c7e36e76390e9d7d1c5bd34b9807780870f6c94d))
- **docs:** pass HANDOFF_GROUP in the cross-repo board commands ([7b699af](https://github.com/xyzxyz442/x442-skills/commit/7b699af7e8d379e99aaf3647f493ae99956fbba1))
- **docs:** plan the handoff config scopes implementation ([2951725](https://github.com/xyzxyz442/x442-skills/commit/2951725e397f0c646b8b02340f94103dcb999ac9))
- **docs:** plan the offline handoff delegation implementation ([9377429](https://github.com/xyzxyz442/x442-skills/commit/9377429621c1e71e84f94eb7ee8667953ebd1859))
- **docs:** record the handoff suite redesign decisions and the domain glossary ([7c3233c](https://github.com/xyzxyz442/x442-skills/commit/7c3233ca942d4e6b9506dde1fb58125bf004163d))
- **docs:** record when a setup skill owes a repair sibling or a version stamp ([2e0c77e](https://github.com/xyzxyz442/x442-skills/commit/2e0c77e209a578e72adb6c8902e8b44be2f7f771))
- **docs:** settle repo vs repoName — config keys name from their own layer ([652457b](https://github.com/xyzxyz442/x442-skills/commit/652457b5b7c585dcf33e990dbba3d3a1b4c0c8ed))
- **docs:** switch the handoff config design to JSON ([fdac7e9](https://github.com/xyzxyz442/x442-skills/commit/fdac7e9a8c97a31c090e2fe15769fb90820ad46c))

### 💅 Styles

- **docs:** format the last unformatted archive doc ([d6c2b6c](https://github.com/xyzxyz442/x442-skills/commit/d6c2b6cca5f37e8389caef47f835ea2219e3e25b))
- **docs:** normalise markdown and settings formatting ([307f1cc](https://github.com/xyzxyz442/x442-skills/commit/307f1cc314d54e66a40338f27f7a1d7b34501e0c))
- **style:** apply black and clear the one ruff finding ([9dcbca9](https://github.com/xyzxyz442/x442-skills/commit/9dcbca900c173b9d77eac414cff427aa12546783))
- **style:** format the last four files prettier flagged ([8533af2](https://github.com/xyzxyz442/x442-skills/commit/8533af2f2c15fb9bca32030d5ccc995801e1d159))

### 🧼 Code Refactoring

- **config:** one handoff.json at every layer, replacing five config filenames ([f15eb67](https://github.com/xyzxyz442/x442-skills/commit/f15eb67046d4e273035884bd4c48d55cdede2638))
- **config:** the board path is an argument, not an env var ([a818d06](https://github.com/xyzxyz442/x442-skills/commit/a818d067b14c20343ad050c9f9c7bab18f13dbb7))
- **feature:** resolve delegation agents from an .agents/delegate.json cascade ([88049f3](https://github.com/xyzxyz442/x442-skills/commit/88049f38edf6f23bcccbd250c1f06ed69be23f11))

### 🧪 Tests

- **test:** add setup-delegate-agent harness workspace ([ea87931](https://github.com/xyzxyz442/x442-skills/commit/ea87931b04f08198cd4302e72e823c794bfc2ff6))
- **test:** add the delegate-handoff eval workspace ([51f0cc0](https://github.com/xyzxyz442/x442-skills/commit/51f0cc0da47f93153d5ddc2cca5eca02efbbf4bf))
- **test:** add the legacy-config migration eval and repair the suite ([5efc995](https://github.com/xyzxyz442/x442-skills/commit/5efc99519a2793fd0f460fa4aa611b5bd936fe3e))
- **test:** add the repair-handoff eval workspace ([188a978](https://github.com/xyzxyz442/x442-skills/commit/188a9788596cb4b88f7a28db41c6d7b2e4022323))
- **test:** bring the handoff fixtures to the shipped payload version ([5920ef4](https://github.com/xyzxyz442/x442-skills/commit/5920ef4c76f4ce1546105f4b766756b0a6ab10c0))
- **test:** convert handoff fixtures to JSON config and resync mirrors ([9c3b017](https://github.com/xyzxyz442/x442-skills/commit/9c3b0177949c8d57bc3681fe8dff7491aa888ad4))
- **test:** give the last four shipped modules a --selftest ([4a4f75c](https://github.com/xyzxyz442/x442-skills/commit/4a4f75cb25e780cc338482405c2999bc9c4192e0))
- **test:** grade the advisory half — evals for the checks that never fail ([a506a29](https://github.com/xyzxyz442/x442-skills/commit/a506a2964aa1c5bcaa01e29d33bfbbeaff61876e))
- **test:** grade the schema count that under-reported for two payload versions ([054e64b](https://github.com/xyzxyz442/x442-skills/commit/054e64bafe67d7f3240b754f4d559d623801da7d))
- **test:** rebuild the harness for the cascade and credential rules ([a8c739e](https://github.com/xyzxyz442/x442-skills/commit/a8c739e22f286a585ece2dcfaafb9ecec2966442))
- **test:** refresh setup-handoff fixtures with the repo-level handoff.json ([39078f2](https://github.com/xyzxyz442/x442-skills/commit/39078f2d6a01ea98208fe4a4b381bf20ce2a5598))
- **test:** selftest the three cascade resolvers, and the containment bug they shared ([3b59387](https://github.com/xyzxyz442/x442-skills/commit/3b5938747a3b0b46f3602b38d0c70a26802b0a36))
- **test:** stamp wired fixtures and resync the hooks.sh mirrors ([2249df0](https://github.com/xyzxyz442/x442-skills/commit/2249df0ddc802cae5ef36cf2b91ee534c103b60b))
- **test:** the two blocked eval cases, and the ladder defect they exposed ([bf7dd8a](https://github.com/xyzxyz442/x442-skills/commit/bf7dd8ad221969cf58d10b61773b5a831edac108))
- **test:** update fixture briefs to the provider frontmatter format ([1e865d5](https://github.com/xyzxyz442/x442-skills/commit/1e865d5286ebfa100b41578cd7c5cea9c437f916))

### 🏗️ Build System

- **config:** lint python with a pinned toolchain, not a uv project ([8c0d535](https://github.com/xyzxyz442/x442-skills/commit/8c0d5351a7e2139c1b7dbbedf53d63e50878d737))

### 🧹 Miscellaneous Chores

- **config:** bring this repo's own board onto the JSON config ([7fe4560](https://github.com/xyzxyz442/x442-skills/commit/7fe456099d595606f45fa72f4101d14e13a30261))
- **config:** exclude repair-handoff fixtures from prettier ([a161af1](https://github.com/xyzxyz442/x442-skills/commit/a161af171b801640e5f6a83cb0060703a3903bad))
- **config:** gitignore the per-machine handoff board wiring ([192b204](https://github.com/xyzxyz442/x442-skills/commit/192b20435671ce13b0314328e8f650e05490ad1d))
- **config:** gitignore the renamed per-machine board wiring ([589b884](https://github.com/xyzxyz442/x442-skills/commit/589b88427d46d1179e747b8683c9774d34fca897))
- **config:** re-sync the fixture READMEs after prettier reformatted the payload ([793d438](https://github.com/xyzxyz442/x442-skills/commit/793d438d7165d55287956a00dd934befd03ca664))
- **config:** remove this repo's own handoff board install ([a28c7d5](https://github.com/xyzxyz442/x442-skills/commit/a28c7d53d6124d8ce4cff833c3bb3348631ceffd))
- **config:** stamp this repo's own skill installs ([0bd55c1](https://github.com/xyzxyz442/x442-skills/commit/0bd55c145842a6a6390464093db9b697f7b1e91c))
- **feature:** re-sync the vendored fixture payloads to v15 ([3ae354a](https://github.com/xyzxyz442/x442-skills/commit/3ae354a6c8eb08754d5ab77719e0bac486292401))

## [0.10.0](https://github.com/xyzxyz442/x442-skills/compare/v0.9.0...v0.10.0) (2026-08-14)

### 🚀 Features

- **feature:** detect any OpenAI-compatible embedding backend ([ca518bd](https://github.com/xyzxyz442/x442-skills/commit/ca518bd09d93bd3b27dbb9e79241c60d4f5f1f98))
- **feature:** warn on embedding-config drift at session start ([b6971b9](https://github.com/xyzxyz442/x442-skills/commit/b6971b9faf4099bf10829ab7742e7bf033723cd6))

### 🐞 Bug Fixes

- **bug:** scope code-review-graph install to the wired tools ([6ee3be7](https://github.com/xyzxyz442/x442-skills/commit/6ee3be73bed4792d14a3e9f561a0e1059fec7a45))
- **bug:** scope MCP re-registration in repair-graph-hooks ([4de7acb](https://github.com/xyzxyz442/x442-skills/commit/4de7acb25a8943e3ea58ceb45770da03184fe1ed))

### 📚 Documentation

- **docs:** document backend choice, the health notice, and fix stale routing ([0f01bc3](https://github.com/xyzxyz442/x442-skills/commit/0f01bc390db17468c3bb0584c4cc22236809900a))
- **docs:** fix both duplicate-refresh-owner commands in the build guide ([28d0684](https://github.com/xyzxyz442/x442-skills/commit/28d0684575ad934b21594ca0697a868ae0ef5146))
- **docs:** sync the engineering-suite handoff for v0.10.0 ([1c3db80](https://github.com/xyzxyz442/x442-skills/commit/1c3db8076723275f9802d1577266d88ece244995))
- **docs:** sync the engineering-suite handoff for v0.9.0 ([fdb9af5](https://github.com/xyzxyz442/x442-skills/commit/fdb9af518087a14e3d9a43eda7b2999c6e46cf04))

### 🧪 Tests

- **test:** sync graph-hooks copies with the session-context notice ([be52eef](https://github.com/xyzxyz442/x442-skills/commit/be52eef125b6443404471c1e10f64c651676bbec))
- **test:** sync graph-hooks fixtures with the new core payload ([e1d0498](https://github.com/xyzxyz442/x442-skills/commit/e1d0498c16cdc76d49140b9bc6e3867f7d82960f))

### 🧹 Miscellaneous Chores

- **config:** point the graph MCP read path at lm-studio ([58919ed](https://github.com/xyzxyz442/x442-skills/commit/58919ed912d3663133655fbb9f725c81d3e7f112))
- **deps:** bump release-it to 21.0.2 ([9d0648e](https://github.com/xyzxyz442/x442-skills/commit/9d0648ec68179fd12691499b95f33a60ac0451c8))
- **deps:** update ip-address version constraints in workspace configuration ([4771f26](https://github.com/xyzxyz442/x442-skills/commit/4771f26ef5ee79c45175f77d89223ed832c51990))

## [0.9.0](https://github.com/xyzxyz442/x442-skills/compare/v0.8.0...v0.9.0) (2026-08-04)

### 🚀 Features

- **setup-graph-hooks:** route the graph by intent, assert one embedder owns the index ([9a291f9](https://github.com/xyzxyz442/x442-skills/commit/9a291f9632c3799f4339e9a78f93e8eea939778d))

### 📚 Documentation

- **docs:** sync routing docs and harness fixtures to the intent lanes ([e1ddb34](https://github.com/xyzxyz442/x442-skills/commit/e1ddb347cb2543331a4a72c19da3821c1da7211a))
- **docs:** sync the engineering-suite handoff for v0.8.0 ([bc69d8d](https://github.com/xyzxyz442/x442-skills/commit/bc69d8d94cfab2c4bf92d3ba47599ca6cdd2a357))

### 🧹 Miscellaneous Chores

- **config:** regenerate .gitignore from toptal with the shared AI tail ([daf5ba6](https://github.com/xyzxyz442/x442-skills/commit/daf5ba6d155f5fa0f62769bf7611949527ef6d26))

## [0.8.0](https://github.com/xyzxyz442/x442-skills/compare/v0.7.0...v0.8.0) (2026-08-04)

### 🐞 Bug Fixes

- **bug:** fold colons out of every free-text frontmatter value ([f59128b](https://github.com/xyzxyz442/x442-skills/commit/f59128bff568538d7a97f0da04b0cfd73ca2d7eb))
- **bug:** resolve --blocked-on inside the caller's board section ([d33867e](https://github.com/xyzxyz442/x442-skills/commit/d33867ec70d002bd10bc3dd5912820dacb2265bf))
- **bug:** stop graph status probes reporting live vectors as keyword mode ([a6ef781](https://github.com/xyzxyz442/x442-skills/commit/a6ef78171a308087fca0a27b7767a95face9b3ef))
- **bug:** strip one surrounding quote pair when reading frontmatter ([5ff9e99](https://github.com/xyzxyz442/x442-skills/commit/5ff9e99bba2a95897be259673fda7f7c91516165))
- **bug:** treat an empty or block-list repos: as this repo's own doc ([30e4e07](https://github.com/xyzxyz442/x442-skills/commit/30e4e07e3569445a9b9806ae27425cf03cc5ed15))
- **bug:** write the changelog to CHANGELOG.md, not CHANGELOG ([182dbc5](https://github.com/xyzxyz442/x442-skills/commit/182dbc50d68e3b4e70a9a715dbd447feeddb8c6f))

### 📚 Documentation

- **docs:** close the protocol bundle and retire the landed reference docs ([51c85eb](https://github.com/xyzxyz442/x442-skills/commit/51c85eb06d3f0e4723e6d13c9f38cf4952c3649d))
- **docs:** record the multi-group cross-repo handoff install ([2ffaaf7](https://github.com/xyzxyz442/x442-skills/commit/2ffaaf7ee8c4aa00522135959d2aeae9835b42e3))
- **docs:** sync the engineering-suite handoff for unreleased main ([ed46a62](https://github.com/xyzxyz442/x442-skills/commit/ed46a623d8447d76242cba78e8ac9132b306bd31))

### 🧹 Miscellaneous Chores

- **deps:** upgrade release-it and add advisory overrides ([cd1c898](https://github.com/xyzxyz442/x442-skills/commit/cd1c8981d2a79475d6ddb1e651f9b969a3aeec0a))
- **setup:** resync the cross-repo handoff block after a group split ([252c840](https://github.com/xyzxyz442/x442-skills/commit/252c84038a8867ac6ed67ad5a81a976882c60c25))
- **setup:** wire this repo into a shared cross-repo handoff board ([b6355f7](https://github.com/xyzxyz442/x442-skills/commit/b6355f7b1cce2c713239da311b7c1be401e63bd0))

## [0.7.0](https://github.com/xyzxyz442/x442-skills/compare/v0.6.0...v0.7.0) (2026-07-26)

### 🚀 Features

- **feature:** add register-cross-repo-handoff skill ([d230f14](https://github.com/xyzxyz442/x442-skills/commit/d230f147bcc700ef5b63eca55e39c426b46a5682))
- **feature:** give setup-project-tooling a .gitattributes baseline ([281a58e](https://github.com/xyzxyz442/x442-skills/commit/281a58ef1ec4f210885903463e7fc2e51c61c11b))
- **feature:** multi-group sub-indexed boards in handoff payload ([39772bc](https://github.com/xyzxyz442/x442-skills/commit/39772bc9086fd2aeb8d89f313db12ed3fcbd3c05))
- **feature:** scaffold standalone boards and thread group identity in setup-handoff ([1d76f72](https://github.com/xyzxyz442/x442-skills/commit/1d76f729259283b931bc1049d2b2b82e59765ba6))

### 🐞 Bug Fixes

- **bug:** hard-fail handoff claim/release on an unresolvable id ([42995a0](https://github.com/xyzxyz442/x442-skills/commit/42995a001e70dbcd04f1a358d53d5d69cb8fbbcf))
- **bug:** recognize handoff hooks on any board name in merge-hooks ([9c28fa8](https://github.com/xyzxyz442/x442-skills/commit/9c28fa84274ef6fd8fd12978bf82f9e67c7d0cd1))
- **bug:** require --kind in handoff hook discriminator to avoid stripping foreign groups ([97b43cb](https://github.com/xyzxyz442/x442-skills/commit/97b43cb53577db1e1223843e97252dda87a3bf6d))
- **bug:** stop initialize.sh bootstrapping python in base-only repos ([79d907b](https://github.com/xyzxyz442/x442-skills/commit/79d907ba1198eb2ca7c622918eac496a9df56ffd))
- **feature:** gather channel and language as multi-select in release-announcement ([55a383a](https://github.com/xyzxyz442/x442-skills/commit/55a383a70a3a659a7e4eeb7ca03f17c78df16e16))

### 📚 Documentation

- **docs:** index register-cross-repo-handoff in AGENTS.md and skills catalog ([8712ad0](https://github.com/xyzxyz442/x442-skills/commit/8712ad06929a1116dc12d8c9c2a750671d6b1cbc))
- **docs:** sync the engineering-suite handoff for v0.6.0 ([ec90a7d](https://github.com/xyzxyz442/x442-skills/commit/ec90a7d54cf739252b6b1b843e3adc32255c96a9))
- **docs:** sync the engineering-suite handoff for v0.7.0 ([c3258a2](https://github.com/xyzxyz442/x442-skills/commit/c3258a2620dbeaa7ced9e551de2c18ed2df3ac49))

### 🧪 Tests

- **test:** add register-cross-repo-handoff eval harness ([3c35b5b](https://github.com/xyzxyz442/x442-skills/commit/3c35b5b7ecc87cf6d59ed8bba6953488697e24bc))
- **test:** cover multi-group sub-indexed boards in setup-handoff harness ([0f55db4](https://github.com/xyzxyz442/x442-skills/commit/0f55db4985745ecaa9248743758caa012f067052))

### 🧹 Miscellaneous Chores

- **config:** adopt the setup-project-tooling gitattributes baseline ([47a7eb7](https://github.com/xyzxyz442/x442-skills/commit/47a7eb7933067b2f3ca5580334d32955477cef95))
- **setup:** adopt the workspace-bootstrap layer from setup-project-tooling ([de775a6](https://github.com/xyzxyz442/x442-skills/commit/de775a6e59e9e04a2420331303955f23fbc69d21))
- **setup:** re-sync this repo's handoff board onto the current payload ([175b923](https://github.com/xyzxyz442/x442-skills/commit/175b923be5873a357a64bbe84d4fce728435fed7))

## [0.6.0](https://github.com/xyzxyz442/x442-skills/compare/v0.5.0...v0.6.0) (2026-07-23)

### 🚀 Features

- **feature:** add the release-announcement skill and its text-output eval harness ([859875e](https://github.com/xyzxyz442/x442-skills/commit/859875e2fdca24d110098c34fabef7025ff6229b))
- **feature:** prefer vector search with per-search tier markers in graph hooks ([5f70270](https://github.com/xyzxyz442/x442-skills/commit/5f70270c5d7d49d4141cc7da5c8c0b57dd843c4b))
- **feature:** recheck and run the full setup chain from initial-project ([626b978](https://github.com/xyzxyz442/x442-skills/commit/626b978cbf164ec2b5143ca3702a01917b1a9fba))
- **feature:** replace the husky echo-fragment chain with script dispatchers ([74d782c](https://github.com/xyzxyz442/x442-skills/commit/74d782c651864b40d07f85edc5d86596a3b9be97))
- **feature:** restructure the board and add the orchestrator handoff type ([09d72e9](https://github.com/xyzxyz442/x442-skills/commit/09d72e9c81cdd994c7612cb775ee9cda3c853024))

### 🐞 Bug Fixes

- **bug:** enforce lowercase kebab-case handoff ids ([c064c19](https://github.com/xyzxyz442/x442-skills/commit/c064c194c5ac4fe097d80b622c10973590d31b74))
- **bug:** fold colons out of handoff titles to keep frontmatter parseable ([e07c745](https://github.com/xyzxyz442/x442-skills/commit/e07c74598a4f7cb9b222424d1edbd7e6dd62f0de))
- **bug:** re-sync the board README copies with the payload ([94f1cff](https://github.com/xyzxyz442/x442-skills/commit/94f1cff1ae129920e990dcd1b0902f910c8dc4a2))

### 📚 Documentation

- **docs:** close the release-announcement harness handoff as done ([9d39d4d](https://github.com/xyzxyz442/x442-skills/commit/9d39d4d05b6c1d0be63c9270e34955d031b0e9f4))
- **docs:** document the new layout, orchestrators, and the bug-filing rule ([82f2854](https://github.com/xyzxyz442/x442-skills/commit/82f28549c4f9b5006309565c49900bb7e9e7a90b))
- **docs:** re-audit the husky migration at full depth, 16 carriers ([c0d6d94](https://github.com/xyzxyz442/x442-skills/commit/c0d6d94b1da683413a2dc0bfbdf87b2ab4c71319))
- **docs:** record re-verification in the cross-repo eval report ([ddbbb9c](https://github.com/xyzxyz442/x442-skills/commit/ddbbb9c52dda9ac4520d9a1db75089b2308aa23f))
- **docs:** record the husky-migration audit results on the handoff ([5c00f95](https://github.com/xyzxyz442/x442-skills/commit/5c00f951531863d4beaabf6b24dfc6abd7044b36))
- **docs:** sync graph-search-tier docs — initial-project chain note + repo AGENTS.md tier ladder ([c40e6ef](https://github.com/xyzxyz442/x442-skills/commit/c40e6efa02387406139585933aa47705a473497e))

### 🧪 Tests

- **test:** cover ids, layout migration, orchestrators and release validation ([280022f](https://github.com/xyzxyz442/x442-skills/commit/280022f2d4132be2f748777cc6f8a77244112041))

### 🧹 Miscellaneous Chores

- **other:** bump prettier and lint-staged ([ca5bcca](https://github.com/xyzxyz442/x442-skills/commit/ca5bcca52a9af71dfa9b6572dbe00e7dafc901da))
- **other:** update the handoff board ([bfb9856](https://github.com/xyzxyz442/x442-skills/commit/bfb985689c818619ef156c23c4e7e3a97d64d134))

## [0.5.0](https://github.com/xyzxyz442/x442-skills/compare/v0.4.0...v0.5.0) (2026-07-20)

### 🚀 Features

- **setup:** name handoff docs <id>-handoff.md, use filename as id ([c2c40d8](https://github.com/xyzxyz442/x442-skills/commit/c2c40d81f1404a3b1b134ca841f6215dc2cb92ea))

### 🐞 Bug Fixes

- **setup:** cross-repo shared board — per-repo identity, path substitution, topology-aware gitignore ([c357892](https://github.com/xyzxyz442/x442-skills/commit/c3578929c059a562b34d392166e267a41c3978c1))

## [0.4.0](https://github.com/xyzxyz442/x442-skills/compare/v0.3.1...v0.4.0) (2026-07-20)

### 🚀 Features

- **setup:** add run-handoff discipline skill ([044f75d](https://github.com/xyzxyz442/x442-skills/commit/044f75d5c92261e6dae264c7b5c5a0c84fb4b1fa))
- **setup:** add setup-handoff coordination skill ([247a3bc](https://github.com/xyzxyz442/x442-skills/commit/247a3bc8382253f98bb68c9d15a32d7cec89c5e0))
- **setup:** add standalone handoff type (isolated, claim-exempt) + import ([4746d95](https://github.com/xyzxyz442/x442-skills/commit/4746d9570293279ab8a44e0dbcb1a500f5d2f457))

### 📚 Documentation

- **setup:** add handoff-types eval report and update the sync handoff ([3ac1707](https://github.com/xyzxyz442/x442-skills/commit/3ac1707ad90c953693adea8317caa4aa0b52526b))
- **setup:** index and document the handoff skills ([962db00](https://github.com/xyzxyz442/x442-skills/commit/962db006222a365cac06852111e26a6f79761e16))
- **setup:** redact secrets, suggest skills, link-don't-duplicate in handoff docs ([e62781d](https://github.com/xyzxyz442/x442-skills/commit/e62781d4d8fcb1d8eeabcd0a79e9d42fc7ba024d))

### 💅 Styles

- **setup:** apply prettier-sh formatting to handoff shell scripts ([510482c](https://github.com/xyzxyz442/x442-skills/commit/510482cde82ec1d8481688e7f0c4e6d59bc014d8))

### 🧹 Miscellaneous Chores

- **ci:** configure Dependabot for daily npm and pip updates ([7d6f684](https://github.com/xyzxyz442/x442-skills/commit/7d6f684f86fbea2a4738cfea1b1b503dc6a80efc))
- **setup:** install handoff board and wire enforcement hooks ([7509211](https://github.com/xyzxyz442/x442-skills/commit/7509211a3799791ea64d199bb677d4eacb6e8a7b))
- **setup:** migrate reference docs into the board as standalone handoffs ([8f35304](https://github.com/xyzxyz442/x442-skills/commit/8f353043fc8772485e441377d864cfd25eaa27a2))

## [0.3.1](https://github.com/xyzxyz442/x442-skills/compare/v0.3.0...v0.3.1) (2026-07-18)

### 🐞 Bug Fixes

- **setup:** make setup-graph-hooks surface the embeddings choice reliably ([503f6db](https://github.com/xyzxyz442/x442-skills/commit/503f6dbdbd0a5f8dce50d05cfb28e5994a0906f6))

### 🏗️ Build System

- **deps:** pin conventional-changelog to v8 for a correct release changelog ([ed0dac0](https://github.com/xyzxyz442/x442-skills/commit/ed0dac04291f9c11917d7c8d3d7dbba077366fc2))

## [0.3.0](https://github.com/xyzxyz442/x442-skills/compare/v0.2.1...v0.3.0) (2026-07-16)

### 🚀 Features

- **setup:** promote repair-graph-hooks and register-cross-repo-graph to stable ([5d04839](https://github.com/xyzxyz442/x442-skills/commit/5d04839986b71f9e8e1e549d3e190ba2d2d46fcf))
- **test:** add the first deterministic A/B eval iterations ([7003716](https://github.com/xyzxyz442/x442-skills/commit/700371698e11b6a94e2bb61ec48375c3c565e3cc))
- **test:** label evals pre-state/post-state and hint on raw pre-state grading ([25587f9](https://github.com/xyzxyz442/x442-skills/commit/25587f9073166c40b3c695a793fbd4196bf26760))
- **test:** add the setup-project-tooling eval workspace ([b5eeaaa](https://github.com/xyzxyz442/x442-skills/commit/b5eeaaab88163fa756fca53d5fd449c99d091023))
- **test:** add a skipped expectation state to the grading library ([ab937ed](https://github.com/xyzxyz442/x442-skills/commit/ab937edde53ff20ff93df246de5cbb47689f51b8))
- **test:** add the repair-graph-hooks eval workspace ([7ed36d3](https://github.com/xyzxyz442/x442-skills/commit/7ed36d303c0cf4dce4589225f92b419d55317a7c))
- **test:** add the register-cross-repo-graph eval workspace ([158aa12](https://github.com/xyzxyz442/x442-skills/commit/158aa125a1c41fcd8b10816621cccad52b987547))
- **test:** add the setup-graph-hooks eval workspace ([b3e1120](https://github.com/xyzxyz442/x442-skills/commit/b3e1120e7bd6e793525c6238655a39810e9c36e0))
- **test:** add the initial-project eval workspace ([0c1079b](https://github.com/xyzxyz442/x442-skills/commit/0c1079beda4e88e1b0f4ff1a82e2723ff6747ad2))
- **test:** add the shared skill-eval grading library ([f6b5317](https://github.com/xyzxyz442/x442-skills/commit/f6b53176e9152fd5c867ca76713ebfbe9279dcfe))

### 🐞 Bug Fixes

- **test:** keep prettier off generated benchmarks for byte-idempotent re-runs ([f1fa1c8](https://github.com/xyzxyz442/x442-skills/commit/f1fa1c8c264354346d5a58329e14175c13ebe4ec))
- **test:** isolate the initial-project grader from the outer repo ([a74f35d](https://github.com/xyzxyz442/x442-skills/commit/a74f35d5b2550b838df44155daa3fe160bf3f8a4))
- **test:** make the cross-repo grader's tool dependencies explicit ([1ccbee0](https://github.com/xyzxyz442/x442-skills/commit/1ccbee03caf311241593332ac48fea32a88c324e))
- **setup:** exit 0 when cross-repo access is not configured ([8a9686a](https://github.com/xyzxyz442/x442-skills/commit/8a9686af2d86b2f9aa119f62c6eeb9288cde4be3))
- **test:** grade fixtures in isolation from the outer repo ([0f0fbaa](https://github.com/xyzxyz442/x442-skills/commit/0f0fbaa78bbf88191be99390dac12807969bb21a))
- **setup:** close the sibling-refresh loop in cross-repo scope ([e4c4cba](https://github.com/xyzxyz442/x442-skills/commit/e4c4cba008049f0fc9c7777106ac07f4d646bc48))
- **test:** regenerate wired graph-hooks fixtures against the current skill ([f401a24](https://github.com/xyzxyz442/x442-skills/commit/f401a24612bc84397611c00725cab26e64e3396a))
- **setup:** freshness-gate cross-repo greps and answer with call sites ([3a1a082](https://github.com/xyzxyz442/x442-skills/commit/3a1a082d56e80a158c3f17183beed3c60f0ac3b8))
- **test:** regenerate the wired graph-hooks fixtures against the current skill ([e18cc11](https://github.com/xyzxyz442/x442-skills/commit/e18cc1175966188923772621b33828c659e3104b))
- **setup:** teach the graph hooks about in-scope sibling repos ([2092d55](https://github.com/xyzxyz442/x442-skills/commit/2092d558565696116523b76a6849fe7114c81a79))
- **setup:** repair the malformed cross-repo routing table template ([b0f4543](https://github.com/xyzxyz442/x442-skills/commit/b0f45431749320cafd3f9beeab6b1416e57eee5b))
- **docs:** drop the stale CI claim from commitlint enforcement ([1bc2729](https://github.com/xyzxyz442/x442-skills/commit/1bc2729bdb2737063fe9a65572341520efcf3f11))
- **setup:** mark the shipped commit-msg hook payload executable ([9d53e20](https://github.com/xyzxyz442/x442-skills/commit/9d53e203146ba03c74647aecc9c72798b77cbe9c))

### 📚 Documentation

- **docs:** resync roadmap and drop stale AGENTS.md TODOs ([6d03008](https://github.com/xyzxyz442/x442-skills/commit/6d030081ddeeb25967cf498291826966fe27a634))
- **docs:** record the first benchmark; contextualize gaps #1/#4/#5 ([ccb7151](https://github.com/xyzxyz442/x442-skills/commit/ccb7151a6698f5f12af8da9bd114483c73d8286c))
- **docs:** record the tooling workspace and skip state; close gaps #1 and #3 ([07a4e76](https://github.com/xyzxyz442/x442-skills/commit/07a4e76ec1636e3bd53819f342a6545e82dc4433))
- **docs:** record this repo's own open harness gaps ([b004420](https://github.com/xyzxyz442/x442-skills/commit/b004420de2f87308fe60d3346879ce4bc1425079))
- **docs:** record the cross-repo and repair eval workspaces ([aea2284](https://github.com/xyzxyz442/x442-skills/commit/aea22847371b57b90f6aa53fd0f120f26ce16b5e))
- **docs:** clarify the merged graph is not a cross-repo bridge ([4f822dc](https://github.com/xyzxyz442/x442-skills/commit/4f822dc5b006d01e462c7a83fbf5f55cb8cd8fe7))
- **docs:** mark the eval harness as built, not specced ([405205f](https://github.com/xyzxyz442/x442-skills/commit/405205fb92391c5335c0a80850196c73d15559df))
- **test:** document how to run and grade an eval ([b01e441](https://github.com/xyzxyz442/x442-skills/commit/b01e441b903909fc61c6adb4d9d14a18c31e4b44))
- **docs:** document the sibling tier in the grep-steer ladder ([3954a89](https://github.com/xyzxyz442/x442-skills/commit/3954a89f2f1c84e6ce8b345ba2fc8e49b67efd7a))
- **docs:** add a monorepo scenario for the subdir manifest layer ([6582d20](https://github.com/xyzxyz442/x442-skills/commit/6582d20deca88dcaed77aad0cc9ffa91d16c774e))
- **docs:** add an orienting diagram to each graph-tool skill ([c287cd8](https://github.com/xyzxyz442/x442-skills/commit/c287cd82d0092f628b0fe169d1822429452e3463))
- **docs:** illustrate cross-repo lookup with diagrams and scenarios ([4b6a6a9](https://github.com/xyzxyz442/x442-skills/commit/4b6a6a95f6f16654da25a3d671cf6e739a3163aa))
- **docs:** rewrite the cross-repo section for the manifest cascade ([e509a10](https://github.com/xyzxyz442/x442-skills/commit/e509a10d0c03256f181b574249b769946211301e))
- **docs:** restore the missing v0.2.1 changelog entries ([6f144dc](https://github.com/xyzxyz442/x442-skills/commit/6f144dc9284caf0514d116cbc565f42b2e2d8d4b))

### 💅 Styles

- **style:** format grep-steer.sh with prettier-plugin-sh ([95ac742](https://github.com/xyzxyz442/x442-skills/commit/95ac742b6f736cc405cce431d455e97aaa7c0819))

### 🧼 Code Refactoring

- **setup:** unify the verify-script contract across the four skills ([688450d](https://github.com/xyzxyz442/x442-skills/commit/688450dbffdfe5e79e9711176acfd0fef5a6764b))
- **setup:** emit only the resolver fields a consumer reads ([e8d78ca](https://github.com/xyzxyz442/x442-skills/commit/e8d78ca1dda18f277d2f7a1ce5c37bed6abbc81b))
- **config:** express the fixture exclusion as a glob, not a function ([b6df853](https://github.com/xyzxyz442/x442-skills/commit/b6df853efe9f587e8ace0ad113eeaaa01db41a59))

### 🧪 Tests

- **setup:** assert a cross-repo grep gets steered to the graph ([e317cb3](https://github.com/xyzxyz442/x442-skills/commit/e317cb3b828b0ee719dc31c1862c2cc6281613fd))

### 🧹 Miscellaneous Chores

- **config:** gitignore the .claude/handoff working folder ([217886a](https://github.com/xyzxyz442/x442-skills/commit/217886a2dc43e40bd7891a1615044f13084ec5d6))
- **config:** keep prettier off the invalid-JSON repair fixture ([627a3b0](https://github.com/xyzxyz442/x442-skills/commit/627a3b088d687fddddcc45dd3f60e1cb5457fb45))
- **config:** narrow lint-staged to prettier on json/md/yml ([7ec9448](https://github.com/xyzxyz442/x442-skills/commit/7ec9448f286a2ca62b3605994cbeb5d0a4cb0dd3))
- **config:** exclude harness fixtures from lint-staged ([6938aed](https://github.com/xyzxyz442/x442-skills/commit/6938aed60ee01ae00b9c3b675a2bf745af645fcd))
- **config:** keep eval-harness source out of the ignore rules ([7748884](https://github.com/xyzxyz442/x442-skills/commit/7748884012b11fff0a26f716c7177a1e74530b50))
- **setup:** drop seven dead pre-graph-hooks scripts ([507c124](https://github.com/xyzxyz442/x442-skills/commit/507c12413b4e6b76398a8e701c9f27daa6ec8b15))

## [0.2.1](https://github.com/xyzxyz442/x442-skills/compare/v0.2.0...v0.2.1) (2026-07-13)

### 🐞 Bug Fixes

- **config:** ensure body-max-line-length rule is set to always ([8eaccb5](https://github.com/xyzxyz442/x442-skills/commit/8eaccb5375d1b32eb983aac40986d712dab97678))

### 🧹 Miscellaneous Chores

- update dependencies for commitlint, prettier, and release-it ([85d1a7a](https://github.com/xyzxyz442/x442-skills/commit/85d1a7aec47c8d81f0f229a0a48bffcfb108ed92))

## 0.2.0 (2026-07-13)

### 🚀 Features

- add graph-hooks setup option to initial-project skill ([8771ff1](https://github.com/xyzxyz442/x442-skills/commit/8771ff1ca55ae782b388425d86f590f518aa856a))
- add graphignore template and enhance setup script for idempotent ignore file management ([8dab649](https://github.com/xyzxyz442/x442-skills/commit/8dab649b09d6145933a8fc9521b75fb79a160819))
- add Karpathy coding guidelines and setup hooks for automatic application ([2d6c372](https://github.com/xyzxyz442/x442-skills/commit/2d6c372a8f71ff2bf39a4c64b94622a9be7c2c51))
- add per-tool graph-hook config generator and Copilot wrappers ([8d4ccbe](https://github.com/xyzxyz442/x442-skills/commit/8d4ccbe31e61b35693495eef116acb784eb963e7))
- add Prettier configuration and ignore files ([8028e07](https://github.com/xyzxyz442/x442-skills/commit/8028e079dff2ab4abcec00fdeb2d20fcbd013108))
- add release-it configuration for automated releases ([f8ca74a](https://github.com/xyzxyz442/x442-skills/commit/f8ca74a227ac61ca9c64dca578465dd21c9fa6ce))
- add scripts to link and list skills in the repository ([11dd85a](https://github.com/xyzxyz442/x442-skills/commit/11dd85a6990203e57e54780da3f4aa075c020ccd))
- add setup-graph-hooks skill ([ce9616d](https://github.com/xyzxyz442/x442-skills/commit/ce9616dcc599f40976afb462703f82176d320436))
- add tool-neutral graph-hook cores and protocol dispatcher ([8320c1f](https://github.com/xyzxyz442/x442-skills/commit/8320c1f575ea458ed9cde2b40f0ad2b363a48b66))
- **config:** seed commit conventions into AGENTS.md via initial-project ([8e9bcc1](https://github.com/xyzxyz442/x442-skills/commit/8e9bcc1bc001a0fca73f840c0e5a5cec656c1b86))
- enhance link-claude-skills.sh with stale link pruning functionality ([4b24328](https://github.com/xyzxyz442/x442-skills/commit/4b24328be71a15d7af5e0159c5f85c3f0f6f8d18))
- make graph hooks dedup-safe via thin wrappers ([2982036](https://github.com/xyzxyz442/x442-skills/commit/2982036d9c270bf091943ad3471604638eed23ee))
- make graph-hooks installer and verifier tool-generic with primary-owner wiring ([2d256eb](https://github.com/xyzxyz442/x442-skills/commit/2d256ebf2ce878a35957042c6d6f32b51cccd6b9))
- restructure skills and guidelines, consolidate Karpathy guidelines and update linking scripts ([7c80ac5](https://github.com/xyzxyz442/x442-skills/commit/7c80ac524b44f9ae03e6d258dc3e2cbcfa4b96fb))
- **setup:** add commitlint scaffolding to initial-project skill ([658ef1c](https://github.com/xyzxyz442/x442-skills/commit/658ef1c3f0bd340b8517244cc79d42753bde12ea))
- **setup:** add embed-provider resolver and setup-embeddings installer ([c552103](https://github.com/xyzxyz442/x442-skills/commit/c5521032f18fa7641cc2754706a6b95d16eb5e36))
- **setup:** add initial project files including configuration, instructions, and README ([eceaa8e](https://github.com/xyzxyz442/x442-skills/commit/eceaa8eca3d2da4542cb90df55fa0241eb65b414))
- **setup:** add register-cross-repo-graph support skill ([1c955b0](https://github.com/xyzxyz442/x442-skills/commit/1c955b0061412e76110a0ff59e04a9071815edee))
- **setup:** add repair-graph-hooks support skill ([dfccd9b](https://github.com/xyzxyz442/x442-skills/commit/dfccd9bc3e81ffa5c17dc596dee6fc65de5d5f29))
- **setup:** add setup-project-tooling skill for project dev tooling ([499f4d4](https://github.com/xyzxyz442/x442-skills/commit/499f4d4d86f931bf122f4d37ff54498fe2906bd1))
- **setup:** redesign register-cross-repo-graph around a manifest cascade ([e201884](https://github.com/xyzxyz442/x442-skills/commit/e2018849a7f8c37d28285f61886f7ca403fc8995))
- **setup:** report the embedding tier in verify-graph-hooks ([5a8b541](https://github.com/xyzxyz442/x442-skills/commit/5a8b541e36a1c0a943d0d8fd978a5afa04cd69dc))
- **setup:** restructure setup-project-tooling into common base + per-language layers ([b71ef62](https://github.com/xyzxyz442/x442-skills/commit/b71ef62d38e906cbc9fc2c55cd1775e53d609b1e))
- update AGENTS.md and README.md for Antigravity integration; add ANTIGRAVITY.md with specific instructions ([081ba66](https://github.com/xyzxyz442/x442-skills/commit/081ba66175b4878491ee66e83aec6e8196c8ceb5))
- update AGENTS.md for clarity and add engineering README for software skills ([ccd09b5](https://github.com/xyzxyz442/x442-skills/commit/ccd09b5e110e985025f60e080e7ae08a10913823))
- update README for iteration 1 status and initial-project skill details ([6a96da7](https://github.com/xyzxyz442/x442-skills/commit/6a96da77f5b85df7f96ae3df6cbfc85688430d62))

### 🐞 Bug Fixes

- **config:** tag releases as v-prefixed and write CHANGELOG.md ([75b43cc](https://github.com/xyzxyz442/x442-skills/commit/75b43cca518f1cb73f6d7129c6024bfd6840f808))
- rename script references for clarity in README and link-claude-skills.sh ([12b9ff2](https://github.com/xyzxyz442/x442-skills/commit/12b9ff2ba8fc58a1c7b5b1ee836ef9f0377d210f))
- **setup:** drop invalid graphify init from graph-hooks build hints ([c4d6a0c](https://github.com/xyzxyz442/x442-skills/commit/c4d6a0ce624050120f40b76d6942811fe69d469a))
- **setup:** gate embed behind a configured provider in the refresh hooks ([021b40b](https://github.com/xyzxyz442/x442-skills/commit/021b40b707d94584e4cc8c92f56fc1c26fa92b13))
- **setup:** root-anchor MANIFEST so manifest/ dirs are not ignored ([0ca9826](https://github.com/xyzxyz442/x442-skills/commit/0ca98266cd0c8a90d6cdb5081642f86e7f186b70))

### 📚 Documentation

- add references section to README for external sources related to skills ([5668c6d](https://github.com/xyzxyz442/x442-skills/commit/5668c6d288aa05be4e2a05dfe609b9295849b10e))
- adjust table formatting in engineering README for clarity ([1d17cff](https://github.com/xyzxyz442/x442-skills/commit/1d17cffc315f3a9312be7f854d775c99a349269b))
- **docs:** add graph-tools runtime guide ([5cc3f46](https://github.com/xyzxyz442/x442-skills/commit/5cc3f461607dd31e2a9ab468393b3dec414b7fe1))
- **docs:** document embeddings as an opt-in tier across the graph skills ([7e4e9d4](https://github.com/xyzxyz442/x442-skills/commit/7e4e9d487fc10172c929ec8e6af23cac28003365))
- **docs:** refresh README and skill catalog for shipped skills ([4eab6f2](https://github.com/xyzxyz442/x442-skills/commit/4eab6f2bd465c47d81c58df33f342e524b13da42))
- **docs:** register and cross-link the graph-hooks support skills ([9015047](https://github.com/xyzxyz442/x442-skills/commit/9015047bbad33e16f63d6c6a06f506a6962519bb))
- **docs:** sync setup-project-tooling description in skill index ([1fec2cb](https://github.com/xyzxyz442/x442-skills/commit/1fec2cb88d5cdd90de08ef0b524c1c2d9db23574))
- **docs:** sync the skill index and catalog with what ships ([8a3d1d1](https://github.com/xyzxyz442/x442-skills/commit/8a3d1d1d09cd8c96adc004882bc0a2877c387ad2))
- enhance README for clarity on skill structure and installation instructions ([cd9a11b](https://github.com/xyzxyz442/x442-skills/commit/cd9a11b8896fdaffa7802c85ab75edd0fd3333a7))
- rewrite setup-graph-hooks SKILL.md as tool-generic with cited contracts ([469d5f5](https://github.com/xyzxyz442/x442-skills/commit/469d5f557082c174613df6566fe7f5e057e04e2f))
- **setup:** document cross-platform prerequisites for setup-graph-hooks ([4736aa2](https://github.com/xyzxyz442/x442-skills/commit/4736aa2476b231b99d010378c56c909500f4099c))
- update README and AGENTS.md for clarity on skill structure and status ([5574249](https://github.com/xyzxyz442/x442-skills/commit/5574249d84dec4b316f28f9ef4e202446d156273))

### 🏗️ Build System

- **config:** add gitattributes LF guard and expand ignore files ([95334ce](https://github.com/xyzxyz442/x442-skills/commit/95334ced68bbb9d7bee6a42884daddb840e10892))
- **config:** add lint-staged config for staged-file formatting ([21c01c2](https://github.com/xyzxyz442/x442-skills/commit/21c01c2cf32ee73b26911dc82908341aa611b656))

### 🧹 Miscellaneous Chores

- **ci:** remove commitlint workflow ([c51417a](https://github.com/xyzxyz442/x442-skills/commit/c51417a775823e4bcf0632deffaec6d35753967e))
- **config:** format shell scripts and ignore .venv ([6c8ef8f](https://github.com/xyzxyz442/x442-skills/commit/6c8ef8ff112d0ddc1085032e9951b5c615d5f032))
- **config:** point the CRG MCP server at local ollama embeddings ([a4f219d](https://github.com/xyzxyz442/x442-skills/commit/a4f219da2ab552dac1c73f0f3469200d15d0f465))
- **deps:** add prettier-plugin-sh for shell script formatting ([699b8cf](https://github.com/xyzxyz442/x442-skills/commit/699b8cf0055bee10a0add301c8ed6cade245335d))
- dogfood setup-graph-hooks in this repo ([00d0ba2](https://github.com/xyzxyz442/x442-skills/commit/00d0ba2197ab50a697fcf8cc9d59cb2b97622d9f))
- dogfood tool-generic graph-hooks in this repo ([1846871](https://github.com/xyzxyz442/x442-skills/commit/18468713ba5c78c679616cef9677f3d39e4f1e18))
- **setup:** adopt commitlint with husky hook and CI workflow ([740fdc0](https://github.com/xyzxyz442/x442-skills/commit/740fdc07cf947a8abcff30e22c2eb8da2384e97d))
- **style:** apply prettier across the repo ([9cae3bc](https://github.com/xyzxyz442/x442-skills/commit/9cae3bc3f8937d0e2fc04a39bae18eebca9b4aad))
- update .gitignore to include husky directory and remove commit-msg hook ([bc9ed1b](https://github.com/xyzxyz442/x442-skills/commit/bc9ed1bad5672682a8d72ffc2834638e643f2be7))
- update package.json for version bump and script enhancements ([d672e2a](https://github.com/xyzxyz442/x442-skills/commit/d672e2aa71d3d84361249b1bbc4b9c68d3249933))
