# ctx-lint

A fast, zero-dependency CLI tool to lint, audit token budgets, and catch dead file references across AI coding agent instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `.cursor/rules/*.mdc`, `.claude/rules/*.md`, `.github/copilot-instructions.md`, and `SKILL.md`).

## Why `ctx-lint`?
Modern repositories accumulate instruction files for Claude Code, Gemini, Cursor, and Codex. Over time, these files silently burn 15k–30k tokens upfront and reference deleted scripts or renamed paths. `ctx-lint` catches broken references and token bloat in milliseconds.

## Features
- **Auto-Discovery:** Finds `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `.cursor/rules/*.mdc`, `.claude/rules/*.md`, `.github/copilot-instructions.md`, and nested `SKILL.md` files.
- **Token Budget Audit (`--max-tokens`):** Estimates per-file and total token footprint (plus `% of 200k window`) and flags bloated instruction files.
- **Smart Dead Reference Check:** Verifies backticked relative file paths with line numbers while ignoring fenced code blocks, Git branch names (`origin/main`, `feature/...`), MIME types, URLs, and placeholders.
- **CI/CD Ready:** Supports `--format json`, `--format github` (inline PR annotations), `.pre-commit-hooks.yaml`, and a composite GitHub Action (`action.yml`).

## Quick Start

```bash
# Install from PyPI (or run directly with uvx)
pip install ctx-lint
ctx-lint --root .

# Output formats
ctx-lint --root . --format json
ctx-lint --root . --format github
```

## License
MIT
