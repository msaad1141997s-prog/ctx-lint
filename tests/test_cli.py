"""Unit tests for ctx-lint."""

import json
from pathlib import Path

from ctx_lint.cli import audit_file, discover_instruction_files, main


def test_discover_and_dead_reference(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text(
        "Run `src/app.py` and check `src/missing_file.py`.\n",
        encoding="utf-8",
    )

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


def test_token_bloat_and_json_output(tmp_path: Path, capsys) -> None:
    agents_md = tmp_path / "AGENTS.md"
    agents_md.write_text("word " * 500, encoding="utf-8")

    code = main(["--root", str(tmp_path), "--max-tokens", "100", "--format", "json"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["total_tokens"] > 100
    assert "context_200k_pct" in out
    assert any("Token bloat" in i["message"] for i in out["files"][0]["issues"])


def test_github_annotations_format(tmp_path: Path, capsys) -> None:
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("Line 1\nBroken `src/ghost.py`\n", encoding="utf-8")
    code = main(["--root", str(tmp_path), "--format", "github"])
    assert code == 1
    out = capsys.readouterr().out
    assert "::error file=CLAUDE.md,line=2::" in out
