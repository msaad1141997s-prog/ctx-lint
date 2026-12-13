# ctx-lint

A fast, zero-dependency Python 3.9+ CLI tool to lint, audit token budgets, detect secrets, and catch dead references across AI coding agent instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `CODEX.md`, `WINDSURF.md`, `.cursorrules`, `.windsurfrules`, `.clinerules`, `.cursor/rules/*.mdc`, `.claude/rules/*.md`, `.github/copilot-instructions.md`, and `SKILL.md`).

## Features (`v0.3.0`)
- **Recursive `@import` Resolution:** Follows Claude Code `@path/to/file.md` imports, detects missing targets & cycles, and calculates true effective token budgets.
- **Cross-File Drift & Duplicate Detection:** Flags conflicting package managers (`pnpm` vs `npm`, `uv` vs `pip`) and duplicated instruction blocks across files.
- **Secret Leak Audit:** Flags hardcoded API keys/tokens (`sk-`, `ghp_`, `AIza`, JWTs) even inside fenced code blocks.
- **Smart Dead-Path & Glob Checking:** Validates backticked paths, globs (`tests/*.py`), and Markdown links (`[guide](docs/guide.md)`) with exact line numbers while ignoring fenced code blocks, Git branch names (`origin/main`, `feature/...`), URLs, and MIME types.
- **YAML Frontmatter Validation:** Checks `SKILL.md` and `.cursor/rules/*.mdc` frontmatter structure.
- **Config & Ignore Support:** Supports `.ctx-lint.toml` (`--init` to generate), repeatable `--ignore`, `--strict`, and `--version`.
- **CI/CD & Security Outputs:** `--format text`, `--format json`, `--format github` (PR annotations), and `--format sarif` (GitHub Code Scanning), plus `.pre-commit-hooks.yaml` and composite `action.yml`.

## Quick Start

```bash
pip install ctx-lint

# Run audit
ctx-lint --root .

# Generate .ctx-lint.toml
ctx-lint --init

# Strict CI & SARIF / GitHub outputs
ctx-lint --root . --strict --format github
ctx-lint --root . --format sarif > ctx-lint.sarif
```

## License
MIT
