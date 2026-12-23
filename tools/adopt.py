"""Bring a Python repo onto the shared dev-kit lint setup.

    python tools/adopt.py <repo-path>            adopt (writes files)
    python tools/adopt.py <repo-path> --check    report only, exit 1 if not adopted
    python tools/adopt.py <repo-path> --pr       adopt on a branch, open a PR, and
                                                 turn on auto-merge (clean tree only)

Adopting does, in order:
  1. copies dev-kit's ruff.toml into the repo (byte-identical);
  2. drops [tool.ruff*], [tool.black] and [tool.isort] sections from the
     repo's pyproject.toml, which ruff.toml makes dead config;
  3. writes .github/workflows/lint.yml, a caller of dev-kit's lint workflow;
  4. ruff check --fix, ruff format;
  5. ruff check --add-noqa for what is left, so the legacy code passes and new
     code is held to the rules. Each `# noqa` added is debt, and is counted;
  6. copies dev-kit's gitattributes in as .gitattributes when the repo has
     none, so GitHub detects every language and line endings stay LF (Ian,
     2026-12-22: every repo, every environment, at initial setup). A repo's
     own .gitattributes is kept, and --check reports only when there is none;
  7. writes .github/workflows/security-review.yml, a caller of dev-kit's
     security review, which comments once on every new pull request
     (needs the OPENCODE_API_KEY repository secret).

It ends by running the same two checks CI runs; the exit code is theirs.
Exit codes: 0 adopted and clean, 1 not clean (or --check found drift),
2 bad arguments.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
SHARED_CONFIG = KIT / "ruff.toml"
SHARED_ATTRIBUTES = KIT / "gitattributes"
DEAD_SECTIONS = re.compile(r"^\[tool\.(ruff|black|isort)(\.[^\]]*)?\]\s*$")

CALLER = """\
name: Lint

on:
  push:
    branches: [{branch}]
  pull_request:

jobs:
  lint:
    uses: iasolb/dev-kit/.github/workflows/lint.yml@main
"""

SECURITY_CALLER = """\
name: Security review

on:
  pull_request:
    types: [opened, reopened, ready_for_review]

jobs:
  review:
    uses: iasolb/dev-kit/.github/workflows/security-review.yml@main
    permissions:
      contents: read
      pull-requests: read
      issues: write
    secrets: inherit
"""


def ruff_cmd() -> list[str]:
    exe = shutil.which("ruff")
    return [exe] if exe else [sys.executable, "-m", "ruff"]


def ruff(repo: Path, *args: str, show: bool = True) -> int:
    out = None if show else subprocess.DEVNULL
    return subprocess.run(
        [*ruff_cmd(), *args], cwd=repo, stdout=out, stderr=out
    ).returncode


def default_branch(repo: Path) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True,
        text=True,
    )
    if out.returncode == 0 and out.stdout.strip():
        return out.stdout.strip().split("/", 1)[1]
    return "main"


def strip_dead_sections(pyproject: Path) -> bool:
    if not pyproject.exists():
        return False
    kept: list[str] = []
    skipping = False
    changed = False
    for line in pyproject.read_text(encoding="utf-8").splitlines(keepends=True):
        if line.startswith("["):
            skipping = bool(DEAD_SECTIONS.match(line))
            changed |= skipping
        if not skipping:
            kept.append(line)
    if changed:
        text = re.sub(r"\n{3,}", "\n\n", "".join(kept)).lstrip("\n")
        pyproject.write_text(text, encoding="utf-8")
    return changed


def noqa_count(repo: Path) -> int:
    files = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "*.py"], capture_output=True, text=True
    ).stdout.split()
    return sum(
        (repo / f).read_text(encoding="utf-8", errors="replace").count("# noqa")
        for f in files
        if (repo / f).exists()
    )


def check(repo: Path) -> int:
    problems = []
    config = repo / "ruff.toml"
    if not config.exists():
        problems.append("no ruff.toml")
    elif config.read_bytes() != SHARED_CONFIG.read_bytes():
        problems.append("ruff.toml differs from dev-kit's")
    if not (repo / ".github" / "workflows" / "lint.yml").exists():
        problems.append("no .github/workflows/lint.yml")
    if not (repo / ".github" / "workflows" / "security-review.yml").exists():
        problems.append("no .github/workflows/security-review.yml")
    if not (repo / ".gitattributes").exists():
        problems.append("no .gitattributes (adopt copies dev-kit's gitattributes)")
    if ruff(repo, "check", ".", show=False) != 0:
        problems.append("ruff check fails (run: ruff check .)")
    if ruff(repo, "format", "--check", ".", show=False) != 0:
        problems.append("ruff format --check fails (run: ruff format --check .)")
    for p in problems:
        print(f"{repo.name}: {p}")
    if not problems:
        print(f"{repo.name}: adopted and clean")
    return 1 if problems else 0


def adopt(repo: Path) -> int:
    before = noqa_count(repo)
    if repo != KIT:
        shutil.copyfile(SHARED_CONFIG, repo / "ruff.toml")
    if strip_dead_sections(repo / "pyproject.toml"):
        print(f"{repo.name}: removed ruff/black/isort sections from pyproject.toml")
    caller = repo / ".github" / "workflows" / "lint.yml"
    if not caller.exists():
        caller.parent.mkdir(parents=True, exist_ok=True)
        caller.write_text(CALLER.format(branch=default_branch(repo)), encoding="utf-8")
    security = caller.parent / "security-review.yml"
    if not security.exists():
        security.write_text(SECURITY_CALLER, encoding="utf-8")
        print(f"{repo.name}: wrote the security review caller")
    attributes = repo / ".gitattributes"
    if not attributes.exists():
        shutil.copyfile(SHARED_ATTRIBUTES, attributes)
        print(f"{repo.name}: wrote .gitattributes from dev-kit")
    # F401 is never auto-fixed: an import unused in its own module is often a
    # re-export another module imports from there (EdgewaterDB, 2026-12-17:
    # removing one broke every integration test). It gets a noqa instead.
    ruff(repo, "check", "--fix", "--unfixable", "F401", "--exit-zero", ".", show=False)
    ruff(repo, "format", "--quiet", ".")
    # A noqa comment can push a line over the limit; formatting then reflows the
    # statement and strands the comment on the wrong line. So mark, and if the
    # marks broke formatting, format and mark again until both hold.
    for _ in range(3):
        ruff(repo, "check", "--add-noqa", ".", show=False)
        if ruff(repo, "format", "--check", ".", show=False) == 0:
            break
        ruff(repo, "format", "--quiet", ".")
    added = noqa_count(repo) - before
    print(f"{repo.name}: {added} noqa comment(s) added for legacy violations")
    return check(repo)


PR_BRANCH = "ruff-lint"
TRAILER = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
PR_TITLE = "Lint and format with ruff (shared dev-kit config)"
PR_BODY = """\
Puts this repo on the shared lint setup from iasolb/dev-kit:

- `ruff.toml`, a byte-identical copy of dev-kit's
- `.github/workflows/lint.yml`, calling dev-kit's reusable lint workflow \
(check: `lint / lint`)
- `.gitattributes` from dev-kit when the repo had none: LF line endings, and \
SQL, TOML, YAML, JSON and Markdown counted in GitHub's language bar
- `.github/workflows/security-review.yml`, calling dev-kit's security review, \
which comments once on each new pull request
- `ruff check --fix` and `ruff format` applied across the code
- {noqa} `# noqa` comment(s) on legacy violations ruff cannot fix safely, so \
new code is held to the rules from today

Written by `dev-kit/tools/adopt.py --pr`.
"""


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True
    )


def gh(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True)


def adopt_with_pr(repo: Path) -> int:
    if git(repo, "status", "--porcelain").stdout.strip():
        print(f"{repo.name}: working tree not clean, refusing --pr", file=sys.stderr)
        return 2
    base = default_branch(repo)
    before = noqa_count(repo)
    if git(repo, "checkout", "-B", PR_BRANCH).returncode:
        print(f"{repo.name}: could not create branch {PR_BRANCH}", file=sys.stderr)
        return 1
    clean = adopt(repo)
    if clean:
        print(f"{repo.name}: not clean after adopting; no PR opened")
        return clean
    git(repo, "add", "-A")
    if git(repo, "diff", "--cached", "--quiet").returncode == 0:
        print(f"{repo.name}: already adopted, nothing to open")
        return 0
    noqa = noqa_count(repo) - before
    steps = [
        ("commit", git(repo, "commit", "-m", PR_TITLE, "-m", TRAILER)),
        ("push", git(repo, "push", "-u", "origin", PR_BRANCH)),
        (
            "pr create",
            gh(repo, "pr", "create", "--base", base, "--head", PR_BRANCH,
               "--title", PR_TITLE, "--body", PR_BODY.format(noqa=noqa)),
        ),
    ]  # fmt: skip
    for name, result in steps:
        if result.returncode:
            print(f"{repo.name}: {name} FAILED: {result.stderr.strip()}")
            return 1
    print(f"{repo.name}: {steps[-1][1].stdout.strip()}")
    auto = gh(repo, "pr", "merge", PR_BRANCH, "--auto", "--squash", "--delete-branch")
    if auto.returncode:
        print(f"{repo.name}: auto-merge NOT enabled: {auto.stderr.strip()}")
        return 1
    print(f"{repo.name}: auto-merge on, merges when its checks pass")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--pr", action="store_true")
    args = parser.parse_args()
    repo = args.repo.resolve()
    if not (repo / ".git").exists():
        print(f"{repo}: not a git repository", file=sys.stderr)
        return 2
    if args.check:
        return check(repo)
    return adopt_with_pr(repo) if args.pr else adopt(repo)


if __name__ == "__main__":
    sys.exit(main())
