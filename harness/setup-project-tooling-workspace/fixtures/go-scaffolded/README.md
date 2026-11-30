# go-scaffolded (setup-project-tooling post-state fixture)

Fully wired Go module (go-tool.sh, golangci-lint.mod, .golangci.yml). No .go sources on purpose: this repo's own lint-staged discovers the nested config, and a staged .go file would need go at commit time. The grader verifies it scores 0 failed and is idempotent.
