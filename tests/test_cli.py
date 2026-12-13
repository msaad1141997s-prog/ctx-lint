"""Comprehensive unit tests for ctx-lint v0.3.0."""

import json
from pathlib import Path

from ctx_lint.checks import audit_cross_file, audit_file, discover_instruction_files
from ctx_lint.cli import main


def test_discover_and_dead_reference(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("Run `src/app.py` and check `src/missing_file.py`.\n", encoding="utf-8")

    files = discover_instruction_files(tmp_path)
    assert claude_md in files

    res = audit_file(claude_md, tmp_path)
    assert any("missing_file.py" in i.message and i.line == 1 for i in res.issues)
    assert not any("app.py" in i.message for i in res.issues)
    assert main(["--root", str(tmp_path)]) == 1


def test_ignores_code_blocks_branches_and_mimes(tmp_path: Path) -> None:
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text(
        "Branch `origin/main`, `feature/auth`, MIME `application/json`, placeholder `path/to/file.py`.\n"
        "```bash\n"
        "python `fake/in_code_block.py`\n"
        "```\n",
        encoding="utf-8",
    )
    res = audit_file(claude_md, tmp_path)
    assert res.issues == []
    assert main(["--root", str(tmp_path)]) == 0


def test_at_imports_recursive_and_missing(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("word " * 100, encoding="utf-8")
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("See @docs/guide.md and @docs/missing.md\n", encoding="utf-8")

    res = audit_file(claude_md, tmp_path)
    assert res.effective_tokens > res.tokens
    assert any(i.rule == "dead-import" and "missing.md" in i.message for i in res.issues)


def test_cross_file_drift_and_duplicates(tmp_path: Path) -> None:
    shared_para = "Always write comprehensive unit tests and run full regression checks before merging any pull request into the main branch."
    (tmp_path / "CLAUDE.md").write_text(f"Use pnpm install and uv sync.\n\n{shared_para}\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text(f"Use npm install and pip install.\n\n{shared_para}\n", encoding="utf-8")

    audits = [audit_file(p, tmp_path) for p in discover_instruction_files(tmp_path)]
    cross = audit_cross_file(audits, tmp_path)
    rules = {i.rule for i in cross}
    assert "tool-drift" in rules
    assert "duplicate-block" in rules


def test_secret_leak_detection(tmp_path: Path) -> None:
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("API_KEY=sk-1234567890abcdef1234\n", encoding="utf-8")
    res = audit_file(claude_md, tmp_path)
    assert any(i.rule == "secret-leak" for i in res.issues)


def test_skill_frontmatter_and_markdown_links(tmp_path: Path) -> None:
    skill = tmp_path / "SKILL.md"
    skill.write_text("No frontmatter and [broken](docs/nope.md)\n", encoding="utf-8")
    res = audit_file(skill, tmp_path)
    rules = {i.rule for i in res.issues}
    assert "frontmatter" in rules
    assert "dead-link" in rules


def test_glob_path_references(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("pass\n", encoding="utf-8")
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("Good glob `tests/*.py` and bad glob `missing/*.py`.\n", encoding="utf-8")
    res = audit_file(claude_md, tmp_path)
    assert any("missing/*.py" in i.message for i in res.issues)
    assert not any("tests/*.py" in i.message for i in res.issues)


def test_config_init_ignore_strict_and_formats(tmp_path: Path, capsys) -> None:
    assert main(["--root", str(tmp_path), "--init"]) == 0
    assert (tmp_path / ".ctx-lint.toml").is_file()

    (tmp_path / "AGENTS.md").write_text("word " * 500, encoding="utf-8")
    # Strict fails on token bloat warning
    assert main(["--root", str(tmp_path), "--max-tokens", "50", "--strict"]) == 1
    # Ignore skips AGENTS.md
    assert main(["--root", str(tmp_path), "--ignore", "AGENTS.md", "--strict"]) == 0

    # SARIF & GitHub outputs
    capsys.readouterr()
    assert main(["--root", str(tmp_path), "--max-tokens", "50", "--format", "sarif"]) == 0
    sarif_out = json.loads(capsys.readouterr().out)
    assert sarif_out["version"] == "2.1.0"
    assert sarif_out["runs"][0]["tool"]["driver"]["name"] == "ctx-lint"

    main(["--root", str(tmp_path), "--max-tokens", "50", "--format", "github"])
    gh_out = capsys.readouterr().out
    assert "::warning file=AGENTS.md,line=1::" in gh_out
