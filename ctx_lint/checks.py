"""Core audit checks, config loading, and cross-file analyzers for ctx-lint."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

INSTRUCTION_FILENAMES = (
    "CLAUDE.md",
    "AGENTS.md",
    "GEMINI.md",
    "CODEX.md",
    "WINDSURF.md",
    ".cursorrules",
    ".windsurfrules",
    ".clinerules",
)
EXTRA_INSTRUCTION_PATHS = (".github/copilot-instructions.md",)

PATH_REF_RE = re.compile(r"`([A-Za-z0-9_.\-*]+/[A-Za-z0-9_.\-/*]+)`")
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#\s]+)(?:#[^)]*)?\)")
AT_IMPORT_RE = re.compile(r"(?:^|\s)@([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+)")

SECRET_PATTERNS = [
    ("API key (sk-)", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("JWT token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
]

IGNORED_PREFIXES = (
    "http://",
    "https://",
    "mailto:",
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

JS_MANAGERS = ("pnpm", "yarn", "bun", "npm")
PY_MANAGERS = ("uv", "poetry", "pipenv", "pip")

DEFAULT_CONFIG_TOML = """# ctx-lint configuration
max_tokens = 4000
strict = false
ignore = [
  "dist/*",
  "build/*",
]
"""


@dataclass
class Issue:
    level: str  # "ERROR" | "WARN"
    file: str
    message: str
    line: int = 1
    rule: str = "general"


@dataclass
class FileAudit:
    path: Path
    tokens: int
    effective_tokens: int = 0
    issues: list[Issue] = field(default_factory=list)


def estimate_tokens(text: str) -> int:
    """Rough, zero-dependency token estimate (~4 chars per token)."""
    return max(1, len(text) // 4) if text.strip() else 0


def load_config(root: Path) -> dict[str, Any]:
    """Load optional .ctx-lint.toml from root using stdlib tomllib (3.11+) or simple fallback."""
    cfg_path = root / ".ctx-lint.toml"
    if not cfg_path.is_file():
        return {}
    raw = cfg_path.read_text(encoding="utf-8", errors="replace")
    try:
        import tomllib  # type: ignore[import-not-found]

        return tomllib.loads(raw)
    except Exception:
        parsed: dict[str, Any] = {}
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = [p.strip() for p in line.split("=", 1)]
            if v.isdigit():
                parsed[k] = int(v)
            elif v.lower() in ("true", "false"):
                parsed[k] = v.lower() == "true"
        return parsed


def _is_ignored_path(rel: str, patterns: list[str]) -> bool:
    norm = rel.replace("\\", "/")
    return any(fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(Path(norm).name, pat) for pat in patterns)


def discover_instruction_files(root: Path, ignore_patterns: list[str] | None = None) -> list[Path]:
    """Find AI instruction files, rules, and SKILL.md files under root."""
    ignores = ignore_patterns or []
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
    result = []
    for p in sorted(set(found)):
        rel = str(p.relative_to(root)) if p.is_relative_to(root) else str(p)
        if not _is_ignored_path(rel, ignores):
            result.append(p)
    return result


def _is_ignored_ref(ref: str) -> bool:
    lower = ref.lower()
    if lower.startswith(IGNORED_PREFIXES):
        return True
    if any(ch in ref for ch in ("<", ">", "{", "}", "$")):
        return True
    if ref.startswith("@") or ref.startswith("/"):
        return True
    return False


def _ref_exists(ref: str, file_path: Path, root: Path) -> bool:
    if "*" in ref:
        return bool(list(file_path.parent.glob(ref)) or list(root.glob(ref)))
    return (file_path.parent / ref).exists() or (root / ref).exists()


def _check_frontmatter(file_path: Path, rel: str, text: str, issues: list[Issue]) -> None:
    if file_path.name != "SKILL.md" and file_path.suffix != ".mdc":
        return
    if not text.startswith("---"):
        issues.append(Issue("WARN", rel, "Missing YAML frontmatter block (`---`).", line=1, rule="frontmatter"))
        return
    parts = text.split("---", 2)
    if len(parts) < 3:
        issues.append(Issue("ERROR", rel, "Unclosed YAML frontmatter block.", line=1, rule="frontmatter"))
        return
    fm = parts[1]
    if file_path.name == "SKILL.md":
        if "name:" not in fm or "description:" not in fm:
            issues.append(
                Issue("WARN", rel, "SKILL.md frontmatter should define `name:` and `description:`.", line=2, rule="frontmatter")
            )


def _resolve_at_imports(
    file_path: Path,
    root: Path,
    rel: str,
    text: str,
    issues: list[Issue],
    visited: set[Path] | None = None,
) -> int:
    """Resolve @path/to/file.md imports recursively, detecting cycles & dead imports."""
    seen = visited if visited is not None else {file_path.resolve()}
    extra_tokens = 0
    in_code = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        for match in AT_IMPORT_RE.finditer(line):
            ref = match.group(1)
            target = (file_path.parent / ref) if (file_path.parent / ref).exists() else (root / ref)
            if not target.is_file():
                issues.append(Issue("ERROR", rel, f"Dead @import target: `@{ref}` does not exist.", line=line_no, rule="dead-import"))
                continue
            resolved = target.resolve()
            if resolved in seen:
                issues.append(Issue("WARN", rel, f"Circular @import detected: `@{ref}`.", line=line_no, rule="import-cycle"))
                continue
            seen.add(resolved)
            imported_text = target.read_text(encoding="utf-8", errors="replace")
            extra_tokens += estimate_tokens(imported_text)
            extra_tokens += _resolve_at_imports(target, root, rel, imported_text, issues, seen)
    return extra_tokens


def audit_file(
    file_path: Path,
    root: Path,
    max_tokens: int = 4000,
    ignore_patterns: list[str] | None = None,
) -> FileAudit:
    """Audit a single instruction file for token bloat, secrets, frontmatter, imports, and dead paths."""
    text = file_path.read_text(encoding="utf-8", errors="replace")
    tokens = estimate_tokens(text)
    rel = str(file_path.relative_to(root)) if file_path.is_relative_to(root) else str(file_path)
    issues: list[Issue] = []
    ignores = ignore_patterns or []

    if tokens == 0:
        issues.append(Issue("WARN", rel, "Instruction file is empty.", line=1, rule="empty-file"))

    _check_frontmatter(file_path, rel, text, issues)
    imported_tokens = _resolve_at_imports(file_path, root, rel, text, issues)
    effective_tokens = tokens + imported_tokens

    if effective_tokens > max_tokens:
        detail = f" (including ~{imported_tokens} imported)" if imported_tokens else ""
        issues.append(
            Issue(
                "WARN",
                rel,
                f"Token bloat: ~{effective_tokens} tokens{detail} exceeds limit ({max_tokens}).",
                line=1,
                rule="token-bloat",
            )
        )

    in_code_block = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue

        # Secret scan runs even inside code blocks
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                issues.append(
                    Issue("ERROR", rel, f"Potential hardcoded {label} detected.", line=line_no, rule="secret-leak")
                )

        if in_code_block:
            continue

        for match in PATH_REF_RE.finditer(line):
            ref = match.group(1)
            if _is_ignored_ref(ref) or _is_ignored_path(ref, ignores):
                continue
            if not _ref_exists(ref, file_path, root):
                issues.append(
                    Issue("ERROR", rel, f"Dead path reference: `{ref}` does not exist.", line=line_no, rule="dead-path")
                )

        for match in MD_LINK_RE.finditer(line):
            target = match.group(1)
            if _is_ignored_ref(target) or _is_ignored_path(target, ignores):
                continue
            if "/" in target or target.endswith((".md", ".py", ".ts", ".js", ".json", ".yml", ".yaml")):
                if not _ref_exists(target, file_path, root):
                    issues.append(
                        Issue("ERROR", rel, f"Dead Markdown link: `({target})` does not exist.", line=line_no, rule="dead-link")
                    )

    return FileAudit(path=file_path, tokens=tokens, effective_tokens=effective_tokens, issues=issues)


def audit_cross_file(audits: list[FileAudit], root: Path) -> list[Issue]:
    """Detect package-manager drift and duplicated long paragraphs across instruction files."""
    if len(audits) < 2:
        return []
    issues: list[Issue] = []
    js_seen: dict[str, list[str]] = {}
    py_seen: dict[str, list[str]] = {}
    para_seen: dict[str, str] = {}

    for audit in audits:
        rel = str(audit.path.relative_to(root)) if audit.path.is_relative_to(root) else str(audit.path)
        text = audit.path.read_text(encoding="utf-8", errors="replace")
        lower = text.lower()

        for mgr in JS_MANAGERS:
            if re.search(rf"\b{mgr}\s+(install|run|test|exec)\b", lower):
                js_seen.setdefault(mgr, []).append(rel)
        for mgr in PY_MANAGERS:
            if re.search(rf"\b{mgr}\s+(install|run|add|sync)\b", lower):
                py_seen.setdefault(mgr, []).append(rel)

        for para in re.split(r"\n\s*\n", text):
            norm = " ".join(para.split())
            if len(norm) >= 120:
                if norm in para_seen and para_seen[norm] != rel:
                    issues.append(
                        Issue(
                            "WARN",
                            rel,
                            f"Duplicated instruction block also present in `{para_seen[norm]}`.",
                            line=1,
                            rule="duplicate-block",
                        )
                    )
                else:
                    para_seen[norm] = rel

    if len(js_seen) > 1:
        summary = ", ".join(f"{k} ({', '.join(v)})" for k, v in js_seen.items())
        issues.append(Issue("WARN", "-", f"JS package manager drift across instruction files: {summary}.", line=1, rule="tool-drift"))
    if len(py_seen) > 1:
        summary = ", ".join(f"{k} ({', '.join(v)})" for k, v in py_seen.items())
        issues.append(Issue("WARN", "-", f"Python package manager drift across instruction files: {summary}.", line=1, rule="tool-drift"))

    return issues
