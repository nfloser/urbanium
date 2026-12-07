# Claude Code in Urbanium

Read [AGENTS.md](AGENTS.md) first: it holds the architecture rules every contributor follows.

## Skills in this repository

`.claude/skills/` carries vendored skills ([provenance and licences](.claude/skills/THIRD_PARTY.md)):

- **Design work on the Twin Explorer** (`demo/explorer/`): `impeccable` (`audit`, `critique`, `polish`, …) and `ui-ux-pro-max` (searchable guidelines). Both read [PRODUCT.md](PRODUCT.md) and [DESIGN.md](DESIGN.md).
- **Engineering**: Matt Pocock's skills, among them `improve-codebase-architecture`, `codebase-design`, `domain-modeling`, `tdd`, `diagnosing-bugs`, `code-review` and `pr`. The domain vocabulary lives in [docs/concepts](docs/concepts/), decisions in [docs/adr](docs/adr/).
- **gstack** (`/review`, `/qa`, `/plan-design-review`) is installed per machine, not vendored; see the note in THIRD_PARTY.md.

## Working agreement

Issue → branch → tests → pull request → CI → review → squash merge. Commits and PR texts are plain English and describe what changed and why.
