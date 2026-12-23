"""Tests for the path-check opt-in step in adopt.py."""

from __future__ import annotations

import subprocess
from pathlib import Path

import adopt


def make_repo(parent: Path, files: dict[str, str]) -> Path:
    repo = parent / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    return repo


def test_clean_repo_gets_declaration(tmp_path: Path, capsys) -> None:
    repo = make_repo(tmp_path, {"code.py": "x = 1\n"})
    assert adopt.opt_in_path_check(repo) == 0
    declaration = repo / ".path-literals.toml"
    assert declaration.read_text(encoding="utf-8") == adopt.DECLARATION_TEXT
    assert "wrote .path-literals.toml" in capsys.readouterr().out


def test_repo_with_hit_gets_no_file_and_names_count(tmp_path: Path, capsys) -> None:
    repo = make_repo(tmp_path, {"code.py": 'path = "/home/alice/x.txt"\n'})
    assert adopt.opt_in_path_check(repo) == 0
    assert not (repo / ".path-literals.toml").exists()
    out = capsys.readouterr().out
    assert "1 hard-coded path(s), not opting in to the path check" in out


def test_existing_declaration_is_left_byte_identical(tmp_path: Path) -> None:
    declared = '[skip]\npaths = ["logs/*.txt"]\n'
    repo = make_repo(
        tmp_path,
        {
            "code.py": 'path = "/home/bob/x.txt"\n',
            ".path-literals.toml": declared,
        },
    )
    before = (repo / ".path-literals.toml").read_bytes()
    assert adopt.opt_in_path_check(repo) == 0
    assert (repo / ".path-literals.toml").read_bytes() == before
