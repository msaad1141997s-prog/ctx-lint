# ctx-lint

Zero-dependency Python CLI for linting AI instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `SKILL.md`).

## Development
- Core CLI lives in `ctx_lint/cli.py`.
- Unit tests live in `tests/test_cli.py`.
- Run tests with `pytest -v`.
- Self-audit with `python -m ctx_lint --root .`.
