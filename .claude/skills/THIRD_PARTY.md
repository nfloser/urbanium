# Vendored agent skills

These skills are copied unchanged from their upstream repositories so that every Claude Code session in this repository can use them. Update them by copying a newer upstream version over the folder; do not edit them here.

| Skill folders | Upstream | Commit | Licence |
|---|---|---|---|
| `impeccable/` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) (`.claude/skills/impeccable`) | `d94baf8` | Apache 2.0, see `LICENSES/impeccable-Apache-2.0.txt` and `LICENSES/impeccable-NOTICE.md` |
| `ui-ux-pro-max/` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (`.claude/skills/ui-ux-pro-max`) | `c07c6f5` | MIT, see `LICENSES/ui-ux-pro-max-MIT.txt` |
| `ask-matt/`, `code-review/`, `codebase-design/`, `diagnosing-bugs/`, `domain-modeling/`, `grill-with-docs/`, `implement/`, `implement-spec/`, `improve-codebase-architecture/`, `pr/`, `prototype/`, `research/`, `retro/`, `setup-matt-pocock-skills/`, `tdd/`, `to-spec/`, `to-tickets/`, `triage/`, `wayfinder/`, `wizard/` | [mattpocock/skills](https://github.com/mattpocock/skills) (`skills/engineering`) | `3744ea9` | MIT, see `LICENSES/mattpocock-skills-MIT.txt` |

## Notes

- **Impeccable** runs a platform binary through `impeccable/scripts/impeccable`. It is downloaded on first use and checked against `engine-checksums.txt`. The binary is git-ignored. Where the launcher cannot run, the skill reads `PRODUCT.md` and `DESIGN.md` at the repository root directly; both describe the Twin Explorer.
- **gstack** ([garrytan/gstack](https://github.com/garrytan/gstack), MIT) is not vendored. Its skills call compiled tools under `~/.claude/skills/gstack/bin`, and its setup registers hooks in the user's Claude Code settings. Install it per machine with the one-liner in its README; `/review`, `/qa` and `/plan-design-review` then work in this repository.
