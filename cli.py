"""CLI and core auditing logic for ctx-lint."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

INSTRUCTION_FILENAMES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".cursorrules")
PATH_REF_RE = re.compile(r"`([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-/]+)`")


@dataclass
class Issue:
    level: str  # "ERROR" | "WARN"
    file: str
    message: str


@dataclass
class FileAudit:
    path: Path
    tokens: int
    issues: list[Issue] = field(default_factory=list)


def estimate_tokens(text: str) -> int:
    """Rough, zero-dependency token estimate (~4 chars per token)."""
    return max(1, len(text) // 4) if text.strip() else 0


def discover_instruction_files(root: Path) -> list[Path]:
    """Find AI instruction files and SKILL.md files under root."""
    found: list[Path] = []
    for name in INSTRUCTION_FILENAMES:
        candidate = root / name
        if candidate.is_file():
            found.append(candidate)
    for skill_md in root.rglob("SKILL.md"):
        if ".git" not in skill_md.parts and "node_modules" not in skill_md.parts:
            found.append(skill_md)
    return sorted(set(found))


def audit_file(file_path: Path, root: Path, max_tokens: int = 4000) -> FileAudit:
    """Audit a single instruction file for token bloat and dead path references."""
    text = file_path.read_text(encoding="utf-8", errors="replace")
    tokens = estimate_tokens(text)
    rel = str(file_path.relative_to(root)) if file_path.is_relative_to(root) else str(file_path)
    issues: list[Issue] = []

    if tokens == 0:
        issues.append(Issue("WARN", rel, "Instruction file is empty."))
    elif tokens > max_tokens:
        issues.append(Issue("WARN", rel, f"Token bloat: ~{tokens} tokens exceeds limit ({max_tokens})."))

    for match in PATH_REF_RE.finditer(text):
        ref = match.group(1)
        if ref.startswith(("http://", "https://")) or "*" in ref:
            continue
        if not (root / ref).exists() and not (file_path.parent / ref).exists():
            issues.append(Issue("ERROR", rel, f"Dead path reference: `{ref}` does not exist."))

    return FileAudit(path=file_path, tokens=tokens, issues=issues)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctx-lint",
        description="Lint and audit token budgets for AI agent instruction files.",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root directory.")
    parser.add_argument("--max-tokens", type=int, default=4000, help="Warn if a file exceeds this token count.")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    files = discover_instruction_files(root)
    if not files:
        print(f"No AI instruction files found under {root}.", file=sys.stderr)
        return 0

    audits = [audit_file(f, root, max_tokens=args.max_tokens) for f in files]
    total_tokens = sum(a.tokens for a in audits)
    has_errors = any(i.level == "ERROR" for a in audits for i in a.issues)

    if args.format == "json":
        payload = {
            "root": str(root),
            "total_tokens": total_tokens,
            "files": [
                {
                    "file": str(a.path.relative_to(root)),
                    "tokens": a.tokens,
                    "issues": [{"level": i.level, "message": i.message} for i in a.issues],
                }
                for a in audits
            ],
        }
        print(json.dumps(payload, indent=2))
        return 1 if has_errors else 0

    print(f"ctx-lint: scanned {len(audits)} file(s), total ~{total_tokens} tokens")
    for a in audits:
        rel = a.path.relative_to(root)
        print(f"  {rel} (~{a.tokens} tokens)")
        for i in a.issues:
            print(f"    [{i.level}] {i.message}")

    return 1 if has_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
