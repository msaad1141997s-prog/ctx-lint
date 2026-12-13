"""CLI and core auditing logic for ctx-lint."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

INSTRUCTION_FILENAMES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".cursorrules")
EXTRA_INSTRUCTION_PATHS = (".github/copilot-instructions.md",)
PATH_REF_RE = re.compile(r"`([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-/]+)`")

IGNORED_PREFIXES = (
    "http://",
    "https://",
    "origin/",
    "upstream/",
    "feature/",
    "feat/",
    "fix/",
    "hotfix/",
    "release/",
    "path/to/",
    "application/",
    "text/",
    "image/",
    "audio/",
    "video/",
    "multipart/",
    "api/",
)


@dataclass
class Issue:
    level: str  # "ERROR" | "WARN"
    file: str
    message: str
    line: int = 1


@dataclass
class FileAudit:
    path: Path
    tokens: int
    issues: list[Issue] = field(default_factory=list)


def estimate_tokens(text: str) -> int:
    """Rough, zero-dependency token estimate (~4 chars per token)."""
    return max(1, len(text) // 4) if text.strip() else 0


def discover_instruction_files(root: Path) -> list[Path]:
    """Find AI instruction files, rules, and SKILL.md files under root."""
    found: list[Path] = []
    for name in INSTRUCTION_FILENAMES:
        candidate = root / name
        if candidate.is_file():
            found.append(candidate)
    for rel in EXTRA_INSTRUCTION_PATHS:
        candidate = root / rel
        if candidate.is_file():
            found.append(candidate)
    for pattern in ("SKILL.md", ".cursor/rules/*.mdc", ".claude/rules/*.md"):
        for match in root.rglob(pattern):
            if match.is_file() and ".git" not in match.parts and "node_modules" not in match.parts:
                found.append(match)
    return sorted(set(found))


def _is_ignored_ref(ref: str) -> bool:
    lower = ref.lower()
    if lower.startswith(IGNORED_PREFIXES):
        return True
    if any(ch in ref for ch in ("*", "<", ">", "{", "}", "$")):
        return True
    if ref.startswith("@") or ref.startswith("/"):
        return True
    return False


def audit_file(file_path: Path, root: Path, max_tokens: int = 4000) -> FileAudit:
    """Audit a single instruction file for token bloat and dead path references."""
    text = file_path.read_text(encoding="utf-8", errors="replace")
    tokens = estimate_tokens(text)
    rel = str(file_path.relative_to(root)) if file_path.is_relative_to(root) else str(file_path)
    issues: list[Issue] = []

    if tokens == 0:
        issues.append(Issue("WARN", rel, "Instruction file is empty.", line=1))
    elif tokens > max_tokens:
        issues.append(Issue("WARN", rel, f"Token bloat: ~{tokens} tokens exceeds limit ({max_tokens}).", line=1))

    in_code_block = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        for match in PATH_REF_RE.finditer(line):
            ref = match.group(1)
            if _is_ignored_ref(ref):
                continue
            if not (file_path.parent / ref).exists() and not (root / ref).exists():
                issues.append(Issue("ERROR", rel, f"Dead path reference: `{ref}` does not exist.", line=line_no))

    return FileAudit(path=file_path, tokens=tokens, issues=issues)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctx-lint",
        description="Lint and audit token budgets for AI agent instruction files.",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root directory.")
    parser.add_argument("--max-tokens", type=int, default=4000, help="Warn if a file exceeds this token count.")
    parser.add_argument(
        "--format",
        choices=("text", "json", "github"),
        default="text",
        help="Output format (text, json, or github annotations).",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    files = discover_instruction_files(root)
    if not files:
        if args.format == "json":
            print(json.dumps({"root": str(root), "total_tokens": 0, "files": []}, indent=2))
        else:
            print(f"No AI instruction files found under {root}.", file=sys.stderr)
        return 0

    audits = [audit_file(f, root, max_tokens=args.max_tokens) for f in files]
    total_tokens = sum(a.tokens for a in audits)
    has_errors = any(i.level == "ERROR" for a in audits for i in a.issues)

    if args.format == "json":
        payload = {
            "root": str(root),
            "total_tokens": total_tokens,
            "context_200k_pct": round((total_tokens / 200_000) * 100, 2),
            "files": [
                {
                    "file": str(a.path.relative_to(root)),
                    "tokens": a.tokens,
                    "issues": [
                        {"level": i.level, "line": i.line, "message": i.message}
                        for i in a.issues
                    ],
                }
                for a in audits
            ],
        }
        print(json.dumps(payload, indent=2))
        return 1 if has_errors else 0

    if args.format == "github":
        for a in audits:
            for i in a.issues:
                gh_level = "error" if i.level == "ERROR" else "warning"
                print(f"::{gh_level} file={i.file},line={i.line}::{i.message}")
        return 1 if has_errors else 0

    pct = (total_tokens / 200_000) * 100
    print(f"ctx-lint: scanned {len(audits)} file(s), total ~{total_tokens} tokens ({pct:.2f}% of 200k window)")
    for a in audits:
        rel = a.path.relative_to(root)
        print(f"  {rel} (~{a.tokens} tokens)")
        for i in a.issues:
            print(f"    [{i.level}] line {i.line}: {i.message}")

    return 1 if has_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
