# ctx-lint

A fast, zero-dependency CLI tool to lint, audit token budgets, and catch dead file references across AI coding agent instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, and `SKILL.md`).

## Why `ctx-lint`?
Modern repositories accumulate instruction files for Claude Code, Gemini, Cursor, and Codex. Over time, these files silently burn 15k–30k tokens upfront and reference deleted scripts or renamed paths. `ctx-lint` catches broken references and token bloat in milliseconds.

## Features
- **Auto-Discovery:** Finds `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, and nested `SKILL.md` files.
- **Token Budget Audit (`--max-tokens`):** Estimates per-file and total token footprint and flags bloated instruction files.
- **Dead Reference Check:** Verifies that backticked relative file paths (e.g. `` `src/main.py` ``) actually exist in the repository.
- **CI/CD Ready:** Supports `--format json` and clean exit codes (`0` clean, `1` errors found).

## Quick Start

```bash
python -m ctx_lint --root .
python -m ctx_lint --root . --format json
```

## License
MIT
