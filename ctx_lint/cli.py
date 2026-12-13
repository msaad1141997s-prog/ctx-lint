"""CLI entry point and output formatters for ctx-lint."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ctx_lint import __version__
from ctx_lint.checks import (
    DEFAULT_CONFIG_TOML,
    FileAudit,
    Issue,
    audit_cross_file,
    audit_file,
    discover_instruction_files,
    load_config,
)


def _to_sarif(audits: list[FileAudit], cross_issues: list[Issue], root: Path) -> dict:
    results = []
    for a in audits:
        for i in a.issues:
            results.append(
                {
                    "ruleId": i.rule,
                    "level": "error" if i.level == "ERROR" else "warning",
                    "message": {"text": i.message},
                    "locations": [
                        {
                            "physicalLocation": {
                                "artifactLocation": {"uri": i.file.replace("\\", "/")},
                                "region": {"startLine": i.line},
                            }
                        }
                    ],
                }
            )
    for i in cross_issues:
        results.append(
            {
                "ruleId": i.rule,
                "level": "error" if i.level == "ERROR" else "warning",
                "message": {"text": i.message},
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ctx-lint",
                        "version": __version__,
                        "informationUri": "https://github.com/msaad1141997s-prog/ctx-lint",
                    }
                },
                "results": results,
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctx-lint",
        description="Lint and audit token budgets for AI agent instruction files.",
    )
    parser.add_argument("--version", action="version", version=f"ctx-lint {__version__}")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root directory.")
    parser.add_argument("--max-tokens", type=int, default=None, help="Warn if a file exceeds this token count.")
    parser.add_argument("--ignore", action="append", default=[], help="Glob pattern to ignore (repeatable).")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors (exit 1).")
    parser.add_argument("--init", action="store_true", help="Create a default .ctx-lint.toml in --root and exit.")
    parser.add_argument(
        "--format",
        choices=("text", "json", "github", "sarif"),
        default="text",
        help="Output format (text, json, github, or sarif).",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if args.init:
        cfg_file = root / ".ctx-lint.toml"
        if cfg_file.exists():
            print(f"{cfg_file} already exists.", file=sys.stderr)
            return 1
        cfg_file.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")
        print(f"Created {cfg_file}")
        return 0

    file_cfg = load_config(root)
    max_tokens = args.max_tokens if args.max_tokens is not None else int(file_cfg.get("max_tokens", 4000))
    strict = args.strict or bool(file_cfg.get("strict", False))
    ignore_patterns = list(file_cfg.get("ignore", [])) + list(args.ignore)

    files = discover_instruction_files(root, ignore_patterns=ignore_patterns)
    if not files:
        if args.format == "json":
            print(json.dumps({"root": str(root), "total_tokens": 0, "files": [], "cross_file_issues": []}, indent=2))
        elif args.format == "sarif":
            print(json.dumps(_to_sarif([], [], root), indent=2))
        else:
            print(f"No AI instruction files found under {root}.", file=sys.stderr)
        return 0

    audits = [audit_file(f, root, max_tokens=max_tokens, ignore_patterns=ignore_patterns) for f in files]
    cross_issues = audit_cross_file(audits, root)

    all_issues = [i for a in audits for i in a.issues] + cross_issues
    error_count = sum(1 for i in all_issues if i.level == "ERROR")
    warn_count = sum(1 for i in all_issues if i.level == "WARN")
    total_tokens = sum(a.effective_tokens for a in audits)
    failed = error_count > 0 or (strict and warn_count > 0)

    if args.format == "json":
        payload = {
            "version": __version__,
            "root": str(root),
            "total_tokens": total_tokens,
            "context_200k_pct": round((total_tokens / 200_000) * 100, 2),
            "errors": error_count,
            "warnings": warn_count,
            "files": [
                {
                    "file": str(a.path.relative_to(root)),
                    "tokens": a.tokens,
                    "effective_tokens": a.effective_tokens,
                    "issues": [
                        {"level": i.level, "line": i.line, "rule": i.rule, "message": i.message}
                        for i in a.issues
                    ],
                }
                for a in audits
            ],
            "cross_file_issues": [
                {"level": i.level, "file": i.file, "rule": i.rule, "message": i.message}
                for i in cross_issues
            ],
        }
        print(json.dumps(payload, indent=2))
        return 1 if failed else 0

    if args.format == "sarif":
        print(json.dumps(_to_sarif(audits, cross_issues, root), indent=2))
        return 1 if failed else 0

    if args.format == "github":
        for i in all_issues:
            gh_level = "error" if i.level == "ERROR" else "warning"
            loc = f" file={i.file},line={i.line}" if i.file != "-" else ""
            print(f"::{gh_level}{loc}::[{i.rule}] {i.message}")
        return 1 if failed else 0

    pct = (total_tokens / 200_000) * 100
    print(
        f"ctx-lint v{__version__}: scanned {len(audits)} file(s), "
        f"total ~{total_tokens} tokens ({pct:.2f}% of 200k window) | "
        f"{error_count} error(s), {warn_count} warning(s)"
    )
    for a in audits:
        rel = a.path.relative_to(root)
        tok_str = f"~{a.effective_tokens} tokens" if a.effective_tokens == a.tokens else f"~{a.tokens} (+{a.effective_tokens - a.tokens} imported)"
        print(f"  {rel} ({tok_str})")
        for i in a.issues:
            print(f"    [{i.level}] line {i.line} ({i.rule}): {i.message}")
    for i in cross_issues:
        print(f"  [{i.level}] ({i.rule}): {i.message}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
