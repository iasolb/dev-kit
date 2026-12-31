"""Tests for the settings loaders, dotfiles/env.sh and dotfiles/env.ps1.

Each case writes a fixture config and env.example into tmp_path and points the
loader at them with WORKBENCH_CONF and WORKBENCH_EXAMPLE. The sh case runs
`sh -c '. dotfiles/env.sh; env'` from the repo root. The ps1 case dot-sources
env.ps1 under pwsh and is skipped when pwsh is not on PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PS1_SKIP = pytest.mark.skipif(
    shutil.which("pwsh") is None, reason="pwsh is not on PATH"
)

EXAMPLE = """\
# fixture env.example
REPO_PATH=<path>
MACHINE_BRANCH=<branch>
TAILSCALE_API_KEY_REF=keychain:<item>
"""


def _write_pair(
    tmp_path: Path, conf_text: str, example_text: str = EXAMPLE
) -> tuple[Path, Path]:
    example = tmp_path / "env.example"
    example.write_text(example_text, encoding="utf-8")
    conf = tmp_path / "workbench.conf"
    conf.write_text(conf_text, encoding="utf-8")
    return conf, example


def _clean_env(tmp_path: Path, conf: Path, example: Path) -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "WORKBENCH_CONF": str(conf),
        "WORKBENCH_EXAMPLE": str(example),
    }


def _run_sh(
    tmp_path: Path, conf: Path, example: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", "-c", ". dotfiles/env.sh; env"],
        cwd=REPO,
        env=_clean_env(tmp_path, conf, example),
        capture_output=True,
        text=True,
        check=False,
    )


def _run_ps1(
    tmp_path: Path, conf: Path, example: Path
) -> subprocess.CompletedProcess[str]:
    script = REPO / "dotfiles" / "env.ps1"
    command = (
        f". '{script}'; "
        'Get-ChildItem Env: | ForEach-Object { "$($_.Name)=$($_.Value)" }'
    )
    return subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command", command],
        env=_clean_env(tmp_path, conf, example),
        capture_output=True,
        text=True,
        check=False,
    )


RUNNERS = {"sh": _run_sh, "ps1": _run_ps1}
LOADERS = [
    pytest.param("sh", id="sh"),
    pytest.param("ps1", id="ps1", marks=PS1_SKIP),
]


def _exported(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    assert result.returncode == 0, result.stderr
    pairs = (line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    return dict(pairs)


@pytest.mark.parametrize("loader", LOADERS)
def test_listed_names_exported_with_quotes_stripped(
    loader: str, tmp_path: Path
) -> None:
    conf, example = _write_pair(
        tmp_path,
        "REPO_PATH=\"/fixture/repo\"\nMACHINE_BRANCH='main'\n",
    )
    result = RUNNERS[loader](tmp_path, conf, example)
    env = _exported(result)
    assert env["REPO_PATH"] == "/fixture/repo"
    assert env["MACHINE_BRANCH"] == "main"


@pytest.mark.parametrize("loader", LOADERS)
def test_ref_line_not_exported(loader: str, tmp_path: Path) -> None:
    conf, example = _write_pair(
        tmp_path,
        "REPO_PATH=/fixture/repo\nMACHINE_BRANCH=main\nTAILSCALE_API_KEY_REF=keychain:fixture-item\n",
    )
    result = RUNNERS[loader](tmp_path, conf, example)
    env = _exported(result)
    assert "TAILSCALE_API_KEY_REF" not in env
    assert "fixture-item" not in result.stdout
    assert result.stderr.strip() == ""


@pytest.mark.parametrize("loader", LOADERS)
def test_unlisted_name_warned_and_not_exported(loader: str, tmp_path: Path) -> None:
    conf, example = _write_pair(
        tmp_path,
        "REPO_PATH=/fixture/repo\nMACHINE_BRANCH=main\nUNLISTED_SETTING=value\n",
    )
    result = RUNNERS[loader](tmp_path, conf, example)
    env = _exported(result)
    assert "UNLISTED_SETTING" not in env
    assert f"UNLISTED_SETTING in {conf} is not in {example}" in result.stderr


@pytest.mark.parametrize("loader", LOADERS)
def test_missing_name_warned(loader: str, tmp_path: Path) -> None:
    conf, example = _write_pair(tmp_path, "REPO_PATH=/fixture/repo\n")
    result = RUNNERS[loader](tmp_path, conf, example)
    assert f"MACHINE_BRANCH is not set in {conf}" in result.stderr
    assert "TAILSCALE_API_KEY_REF" not in result.stderr


@pytest.mark.parametrize("loader", LOADERS)
def test_command_substitution_exported_literally(loader: str, tmp_path: Path) -> None:
    pwned = tmp_path / "pwned"
    backtick_pwned = tmp_path / "backtick-pwned"
    dollar_value = f"$(touch {pwned})"
    backtick_value = f"`touch {backtick_pwned}`"
    conf, example = _write_pair(
        tmp_path,
        f"REPO_PATH={dollar_value}\nMACHINE_BRANCH={backtick_value}\n",
    )
    result = RUNNERS[loader](tmp_path, conf, example)
    env = _exported(result)
    assert env["REPO_PATH"] == dollar_value
    assert env["MACHINE_BRANCH"] == backtick_value
    assert not pwned.exists()
    assert not backtick_pwned.exists()


@pytest.mark.parametrize("loader", LOADERS)
def test_matching_pair_prints_nothing(loader: str, tmp_path: Path) -> None:
    conf, example = _write_pair(
        tmp_path,
        "# machine config\nREPO_PATH=/fixture/repo\nMACHINE_BRANCH=main\n"
        "TAILSCALE_API_KEY_REF=keychain:fixture-item\n",
    )
    result = RUNNERS[loader](tmp_path, conf, example)
    assert _exported(result)["MACHINE_BRANCH"] == "main"
    assert result.stderr == ""


@pytest.mark.parametrize("has_go", [True, False])
def test_go_bin_is_on_path_once_and_only_with_go(tmp_path: Path, has_go: bool) -> None:
    conf, example = _write_pair(tmp_path, "", "")
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    if has_go:
        (fake_bin / "go").write_text("#!/bin/sh\n", encoding="utf-8")
        (fake_bin / "go").chmod(0o755)
    # Only fake_bin: CI has a real go in /usr/bin. env.sh needs only builtins.
    env = _clean_env(tmp_path, conf, example) | {"PATH": str(fake_bin)}
    result = subprocess.run(
        ["/bin/sh", "-c", '. dotfiles/env.sh; . dotfiles/env.sh; echo "$PATH"'],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    added = result.stdout.strip().split(":").count(str(tmp_path / "go" / "bin"))
    assert added == (1 if has_go else 0)


@pytest.mark.parametrize("loader", LOADERS)
def test_missing_config_file_warns_once_and_does_not_fail(
    loader: str, tmp_path: Path
) -> None:
    _, example = _write_pair(tmp_path, "")
    conf = tmp_path / "absent.conf"
    result = RUNNERS[loader](tmp_path, conf, example)
    assert result.returncode == 0
    assert result.stderr.strip().splitlines() == [
        f"{'env.ps1' if loader == 'ps1' else 'env.sh'}: {conf} not found, no settings loaded"
    ]
