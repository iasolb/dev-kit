"""Bring a Python repo onto the shared dev-kit lint setup.

    python tools/adopt.py <repo-path>            adopt (writes files)
    python tools/adopt.py <repo-path> --check    report only, exit 1 if not adopted
    python tools/adopt.py <repo-path> --pr       adopt on a branch, open a PR, and
                                                 turn on auto-merge (clean tree only)
    python tools/adopt.py --resync-all           re-sync every iasolb repo carrying
                                                 the shared config (no repo path)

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
     (needs the OPENCODE_API_KEY repository secret);
  8. writes .path-literals.toml, which opts the repo in to the hard-coded
     path check, only when tools/path-literals.py finds no hits. A repo with
     hits is left as it is and told how many; --check reports the missing
     declaration.

It ends by running the same two checks CI runs; the exit code is theirs.

    python tools/adopt.py <repo-path> --full     the whole project setup

--full is the way a project repo is run here: work arrives as an issue, an
opencode agent answers with a PR, CI and the security review check it, and it
auto-merges into a protected default branch. Idempotent; run it again after
the setup PR merges. Each run does whatever is still missing:
  a. everything adopt does, plus the opencode agent caller (/oc, /oc-go), the
     tests caller when the repo has tests and requirements files, and a
     starter AGENTS.md; all of it on a `dev-kit-setup` branch and one PR;
  b. once those files are on the default branch: protects it with the checks
     that have reported (protect.py), and turns on auto-merge and
     delete-branch-on-merge for the repo;
  c. every run: says whether the OPENCODE_API_KEY secret is set, since the
     agent and the review need it and only the owner can add it.

Exit codes: 0 adopted and clean (or --full finished its phase), 1 not clean
(or --check found drift, or a step failed), 2 bad arguments.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
SHARED_CONFIG = KIT / "ruff.toml"
SHARED_ATTRIBUTES = KIT / "gitattributes"
DEAD_SECTIONS = re.compile(r"^\[tool\.(ruff|black|isort)(\.[^\]]*)?\]\s*$")
PATH_SCANNER = KIT / "tools" / "path-literals.py"
DECLARATION = ".path-literals.toml"
DECLARATION_TEXT = """\
# Hard-coded home-folder paths fail this repo's lint (dev-kit
# tools/path-literals.py). Declare a legitimate one below, with its
# reason; logs and data files that record paths go under [skip].
[skip]
paths = []
"""
PATH_HITS = re.compile(r"(\d+) hard-coded path\(s\) found")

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
      pull-requests: write
      issues: write
    secrets: inherit
"""

AGENT_CALLER = """\
name: opencode

on:
  issue_comment:
    types: [created]
  pull_request_review_comment:
    types: [created]

jobs:
  agent:
    uses: iasolb/dev-kit/.github/workflows/opencode-agent.yml@main
    permissions:
      id-token: write
      contents: read
    secrets: inherit
"""

TESTS_CALLER = """\
name: Tests

on:
  push:
    branches: [{branch}]
  pull_request:

jobs:
  test:
    uses: iasolb/dev-kit/.github/workflows/python-ci.yml@main
    with:
      requirements: {requirements}
"""

# Written only where the repo has .github/dependabot.yml. The workflow names
# are the Lint and Tests callers above; the file name is fixed because the
# dispatch job runs `gh workflow run dependabot-fix.yml`.
DEPENDABOT_CALLER = """\
name: Dependabot fix

on:
  pull_request:
    types: [opened, reopened]
  workflow_run:
    workflows: [Lint, Tests]
    types: [completed]
  workflow_dispatch:
    inputs:
      branch: {type: string, required: true}
      pr: {type: string, required: true}
      run: {type: string, required: true}

jobs:
  fix:
    uses: iasolb/dev-kit/.github/workflows/dependabot-fix.yml@main
    permissions:
      actions: write
      contents: write
      issues: write
      pull-requests: write
      id-token: write
    secrets: inherit
"""
DEPENDABOT_FIX = Path(".github/workflows/dependabot-fix.yml")

AGENTS_TEMPLATE = """\
# {name}: notes for coding agents

How every agent works (scope, verifying, git, the PR body) is dev-kit's
agents/conduct.md, loaded on every run. This file adds only what is specific
to this repo; keep it short and true.

## Checks to run before opening a pull request

{checks}

## Layout

{layout}
"""

FULL_FILES = {
    "lint": Path(".github/workflows/lint.yml"),
    "security review": Path(".github/workflows/security-review.yml"),
    "opencode agent": Path(".github/workflows/opencode.yml"),
    "agent notes": Path("AGENTS.md"),
}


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


def opt_in_path_check(repo: Path) -> int:
    """Write the path-check declaration when the scan is clean.

    Returns 0 when nothing failed (written, already present, or hits left
    for the owner to declare), 2 when the scanner could not run.
    """
    declaration = repo / DECLARATION
    if declaration.exists():
        return 0
    if not PATH_SCANNER.is_file():
        print(f"{repo.name}: path check could not run: {PATH_SCANNER} missing")
        return 2
    scan = subprocess.run(
        [sys.executable, str(PATH_SCANNER), "--root", str(repo)],
        capture_output=True,
        text=True,
    )
    if scan.returncode == 0:
        declaration.write_text(DECLARATION_TEXT, encoding="utf-8")
        print(f"{repo.name}: wrote {DECLARATION}")
        return 0
    if scan.returncode == 1:
        found = PATH_HITS.search(scan.stdout)
        count = found.group(1) if found else "some"
        print(
            f"{repo.name}: {count} hard-coded path(s), not opting in to the "
            "path check; declare them first"
        )
        return 0
    why = (scan.stderr.strip().splitlines() or [f"exit {scan.returncode}"])[0]
    print(f"{repo.name}: path check could not run: {why}")
    return 2


def check(repo: Path, path_check: bool = True) -> int:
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
    if path_check and not (repo / DECLARATION).exists():
        problems.append(
            "no .path-literals.toml (adopt writes it only where the path scan is clean)"
        )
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
    path_status = opt_in_path_check(repo)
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
    # The path declaration is not a lint failure: a repo with hits keeps its
    # lint green and is reported only by --check.
    clean = check(repo, path_check=False)
    return 1 if clean or path_status else 0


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


def adopt_with_pr(
    repo: Path,
    branch: str = PR_BRANCH,
    title: str = PR_TITLE,
    body: str = PR_BODY,
    work: Callable[[Path], int] | None = None,
    outcome: dict[str, str] | None = None,
) -> int:
    if git(repo, "status", "--porcelain").stdout.strip():
        print(f"{repo.name}: working tree not clean, refusing", file=sys.stderr)
        if outcome is not None:
            outcome["status"] = "failed: status: working tree not clean"
        return 2
    base = default_branch(repo)
    before = noqa_count(repo)
    checkout = git(repo, "checkout", "-B", branch)
    if checkout.returncode:
        print(f"{repo.name}: could not create branch {branch}", file=sys.stderr)
        if outcome is not None:
            outcome["status"] = f"failed: checkout {branch}: {checkout.stderr.strip()}"
        return 1
    clean = (work or adopt)(repo)
    if clean:
        print(f"{repo.name}: not clean after adopting; no PR opened")
        if outcome is not None:
            outcome["status"] = "failed: adopt: not clean after adopting"
        return clean
    git(repo, "add", "-A")
    if git(repo, "diff", "--cached", "--quiet").returncode == 0:
        print(f"{repo.name}: already adopted, nothing to open")
        if outcome is not None:
            outcome["status"] = "in sync"
        git(repo, "checkout", base)
        return 0
    noqa = noqa_count(repo) - before
    steps = [
        ("commit", git(repo, "commit", "-m", title, "-m", TRAILER)),
        ("push", git(repo, "push", "-u", "origin", branch)),
        (
            "pr create",
            gh(repo, "pr", "create", "--base", base, "--head", branch,
               "--title", title, "--body", body.format(noqa=noqa)),
        ),
    ]  # fmt: skip
    for name, result in steps:
        if result.returncode:
            print(f"{repo.name}: {name} FAILED: {result.stderr.strip()}")
            if outcome is not None:
                outcome["status"] = f"failed: {name}: {result.stderr.strip()}"
            return 1
    if outcome is not None:
        outcome["status"] = "opened"
        outcome["pr"] = steps[-1][1].stdout.strip()
    print(f"{repo.name}: {steps[-1][1].stdout.strip()}")
    auto = gh(repo, "pr", "merge", branch, "--auto", "--squash", "--delete-branch")
    if auto.returncode:
        print(
            f"{repo.name}: auto-merge NOT on yet (the branch is not protected "
            "until this PR lands). Merge it from the GitHub app, then run "
            "--full again to protect the branch."
        )
        return 0 if work else 1
    print(f"{repo.name}: auto-merge on, merges when its checks pass")
    return 0


FULL_BRANCH = "dev-kit-setup"
FULL_TITLE = "Project setup from dev-kit: lint, tests, agent, security review"
FULL_BODY = """\
Puts this repo on the shared project setup from iasolb/dev-kit, so work runs
issue, agent PR, checks, auto-merge:

- `ruff.toml` and `.github/workflows/lint.yml` (check: `lint / lint`)
- `.github/workflows/tests.yml` when the repo has tests (check: `test / test`)
- `.github/workflows/opencode.yml`: `/oc` and `/oc-go` comments run the agent
- `.github/workflows/security-review.yml`: one security comment per new PR
- `AGENTS.md`: this repo's checks and layout for the agents
- `.gitattributes` when the repo had none
- {noqa} `# noqa` comment(s) on legacy violations ruff cannot fix safely

After this merges, `adopt.py --full` again protects the default branch.

Written by `dev-kit/tools/adopt.py --full`.
"""


def has_tests(repo: Path) -> bool:
    files = git(repo, "ls-files", "*test_*.py", "*_test.py").stdout.split()
    return bool(files)


def requirement_files(repo: Path) -> list[str]:
    names = git(repo, "ls-files", "requirements*.txt").stdout.split()
    return sorted(names, key=lambda n: (n != "requirements.txt", n))


def layout(repo: Path) -> str:
    tracked = git(repo, "ls-files").stdout.splitlines()
    tops = sorted({t.split("/", 1)[0] + "/" for t in tracked if "/" in t})
    tops = [t for t in tops if not t.startswith(".")]
    return "\n".join(f"- `{t}`" for t in tops) or "- (single-directory repo)"


def write_once(path: Path, text: str, repo: Path, name: str | None = None) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"{name or repo.name}: wrote {path.relative_to(repo)}")


def full_setup(repo: Path) -> int:
    clean = adopt(repo)
    github_name = slug(repo)
    name = github_name.split("/", 1)[-1] if github_name else repo.name
    workflows = repo / ".github" / "workflows"
    agent = workflows / "opencode.yml"
    # An inlined copy of the upstream action installs the newest CLI, and the
    # 2.x CLI has no `github` subcommand, so it fails every run. Replace it
    # with the caller of dev-kit's pinned workflow.
    if agent.exists() and "anomalyco/opencode/github" in agent.read_text("utf-8"):
        agent.write_text(AGENT_CALLER, encoding="utf-8")
        print(f"{name}: replaced the inlined opencode action with dev-kit's")
    write_once(agent, AGENT_CALLER, repo, name)
    checks = ["- `ruff check .` and `ruff format --check .`"]
    reqs = requirement_files(repo)
    if has_tests(repo) and reqs:
        tests = TESTS_CALLER.format(
            branch=default_branch(repo), requirements=" ".join(reqs)
        )
        write_once(workflows / "tests.yml", tests, repo, name)
        checks.append("- `pytest -q`")
    elif has_tests(repo):
        print(f"{name}: has tests but no requirements*.txt; no tests caller")
    if uses_dependabot(repo):
        write_once(repo / DEPENDABOT_FIX, DEPENDABOT_CALLER, repo, name)
    notes = AGENTS_TEMPLATE.format(
        name=name, checks="\n".join(checks), layout=layout(repo)
    )
    write_once(repo / "AGENTS.md", notes, repo, name)
    return clean


def uses_dependabot(repo: Path) -> bool:
    return (repo / ".github" / "dependabot.yml").exists()


def slug(repo: Path) -> str | None:
    out = gh(repo, "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    return out.stdout.strip() if out.returncode == 0 else None


def on_default(repo: Path, name: str, path: Path) -> bool:
    out = gh(repo, "api", f"repos/{name}/contents/{path.as_posix()}", "--silent")
    return out.returncode == 0


def test_checks(text: str) -> list[str]:
    """Check names a tests workflow's jobs report.

    The shared caller reports one check, `test / test`. A repo's own
    workflow reports one check per job, named by the job's `name:` when
    it has one, else by the job id. Parsed from the text only: job ids
    sit one indent level under `jobs:`, a job's own `name:` one level
    deeper than its id.
    """
    if "iasolb/dev-kit/.github/workflows/python-ci.yml" in text:
        return ["test / test"]
    names: list[str] = []
    jobs_indent: int | None = None
    job_indent: int | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if jobs_indent is None:
            if stripped == "jobs:":
                jobs_indent = indent
            continue
        if indent <= jobs_indent:
            break
        if job_indent is None:
            job_indent = indent
        if indent == job_indent and stripped.endswith(":"):
            names.append(stripped[:-1].strip().strip("'\""))
        elif (
            names
            and indent == job_indent + (job_indent - jobs_indent)
            and stripped.startswith("name:")
        ):
            value = stripped[len("name:") :].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            elif " #" in value:
                value = value.split(" #", 1)[0].strip()
            if value:
                names[-1] = value
    return names


def full(repo: Path, secrets_check: bool = True) -> int:
    name = slug(repo)
    if not name:
        print(f"{repo.name}: no GitHub remote gh can read", file=sys.stderr)
        return 2
    if not secrets_check:
        print(f"{repo.name}: OPENCODE_API_KEY secret NOT CHECKED (--no-secrets)")
    elif (
        secrets := gh(repo, "secret", "list", "--json", "name", "--jq", ".[].name")
    ).returncode:
        print(f"{repo.name}: could NOT read repository secrets")
    elif "OPENCODE_API_KEY" not in secrets.stdout.split():
        print(
            f"{repo.name}: OPENCODE_API_KEY secret MISSING; the agent and the "
            "security review cannot run until the owner adds it"
        )
    else:
        print(f"{repo.name}: OPENCODE_API_KEY secret set")

    missing = [k for k, p in FULL_FILES.items() if not on_default(repo, name, p)]
    agent = repo / FULL_FILES["opencode agent"]
    if agent.exists() and "anomalyco/opencode/github" in agent.read_text("utf-8"):
        missing.append("pinned opencode agent")
    if uses_dependabot(repo) and not on_default(repo, name, DEPENDABOT_FIX):
        missing.append("dependabot fixer")
    if missing:
        print(f"{repo.name}: not on the default branch yet: {', '.join(missing)}")
        return adopt_with_pr(repo, FULL_BRANCH, FULL_TITLE, FULL_BODY, full_setup)

    wanted = ["lint / lint"]
    tests_workflow = Path(".github/workflows/tests.yml")
    if on_default(repo, name, tests_workflow):
        wanted.extend(test_checks((repo / tests_workflow).read_text(encoding="utf-8")))
    protect = subprocess.run(
        [sys.executable, str(KIT / "tools" / "protect.py"), name, "--checks", *wanted]
    )
    if protect.returncode:
        return 1
    edit = gh(
        repo, "repo", "edit", name, "--enable-auto-merge", "--delete-branch-on-merge"
    )
    if edit.returncode:
        print(f"{repo.name}: repo settings FAILED: {edit.stderr.strip()}")
        return 1
    print(f"{repo.name}: auto-merge and delete-branch-on-merge on. Setup complete.")
    return 0


def resync_all() -> int:
    listed = gh(
        KIT,
        "repo",
        "list",
        "iasolb",
        "--limit",
        "200",
        "--no-archived",
        "--json",
        "name",
    )
    if listed.returncode:
        why = listed.stderr.strip() or f"gh exited {listed.returncode}"
        print(f"could not list iasolb repos: {why}", file=sys.stderr)
        return 1
    try:
        entries = json.loads(listed.stdout or "[]")
        names = [entry["name"] for entry in entries]
    except (AttributeError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"could not parse repo list: {exc}", file=sys.stderr)
        return 1
    hashed = subprocess.run(
        ["git", "hash-object", str(SHARED_CONFIG)],
        cwd=KIT,
        capture_output=True,
        text=True,
    )
    local_sha = hashed.stdout.strip() if hashed.returncode == 0 else ""
    results: list[tuple[str, str]] = []
    failed = False
    for name in names:
        if name == "dev-kit":
            continue
        contents = gh(KIT, "api", f"repos/iasolb/{name}/contents/ruff.toml")
        if contents.returncode:
            if "HTTP 404" in contents.stderr:
                continue
            lines = [
                line.strip() for line in contents.stderr.splitlines() if line.strip()
            ]
            why = lines[0] if lines else f"gh exited {contents.returncode}"
            results.append((name, f"FAILED: could not read ruff.toml: {why}"))
            failed = True
            continue
        try:
            data = json.loads(contents.stdout)
            decoded = base64.b64decode(data.get("content", "")).decode(
                "utf-8", errors="replace"
            )
        except (AttributeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            text = str(exc).strip()
            why = text.splitlines()[0] if text else "unparseable response"
            results.append((name, f"FAILED: could not read ruff.toml: {why}"))
            failed = True
            continue
        if "Canonical copy: iasolb/dev-kit" not in decoded:
            continue
        if local_sha and data.get("sha") == local_sha:
            probe = gh(KIT, "api", f"repos/iasolb/{name}/contents/{DECLARATION}")
            if probe.returncode == 0:
                results.append((name, "in sync"))
                continue
            if "HTTP 404" not in probe.stderr:
                lines = [
                    line.strip() for line in probe.stderr.splitlines() if line.strip()
                ]
                why = lines[0] if lines else f"gh exited {probe.returncode}"
                results.append((name, f"FAILED: could not read {DECLARATION}: {why}"))
                failed = True
                continue
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / name
            cloned = gh(Path(tmp), "repo", "clone", f"iasolb/{name}", str(clone))
            if cloned.returncode:
                lines = [
                    line.strip() for line in cloned.stderr.splitlines() if line.strip()
                ]
                why = lines[0] if lines else f"clone exited {cloned.returncode}"
                results.append((name, f"FAILED: clone failed: {why}"))
                failed = True
                continue
            outcome: dict[str, str] = {}
            code = adopt_with_pr(clone, outcome=outcome)
            status = outcome.get("status", "")
            if status == "opened":
                results.append((name, outcome.get("pr") or "opened"))
                continue
            if status == "in sync":
                results.append((name, "in sync"))
                continue
            failed = True
            why = status.removeprefix("failed:").strip()
            if not why:
                why = f"adopt_with_pr exited {code}"
            results.append((name, f"FAILED: {why}"))
    for name, status in results:
        print(f"{name}: {status}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--pr", action="store_true")
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--resync-all", action="store_true")
    # For a caller that may not run `gh secret` (a permission rule denies it).
    parser.add_argument("--no-secrets", action="store_true")
    args = parser.parse_args()
    if args.resync_all:  # --resync-all
        return resync_all()
    if args.repo is None:
        parser.error("repo is required unless --resync-all is given")
    repo = args.repo.resolve()
    if not (repo / ".git").exists():
        print(f"{repo}: not a git repository", file=sys.stderr)
        return 2
    if args.check:
        return check(repo)
    if args.full:
        return full(repo, secrets_check=not args.no_secrets)
    return adopt_with_pr(repo) if args.pr else adopt(repo)


if __name__ == "__main__":
    sys.exit(main())
