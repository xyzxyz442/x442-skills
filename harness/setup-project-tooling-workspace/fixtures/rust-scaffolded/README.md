# rust-scaffolded (setup-project-tooling post-state fixture)

Fully wired Rust module (rs-tool.sh, rust-toolchain.toml). No .rs sources on purpose: this repo's own lint-staged discovers the nested config, and a staged .rs file would need cargo at commit time. The grader verifies it scores 0 failed and is idempotent.
