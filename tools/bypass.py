"""Does this pull request bypass a gate? The rules live in bypass.toml.

    python tools/bypass.py --gate security-review --repo OWNER/NAME --pr N
    python tools/bypass.py --self-test

Prints the verdict and the rule's reason, and in a workflow writes
`bypass=true|false` and `rule=<name>` to $GITHUB_OUTPUT.

Exit 0 with a verdict either way; exit 2 when it cannot answer (rules
unreadable, unknown gate, changed files unreadable). A gate must treat exit 2
as "do not bypass": not knowing is never a pass.

The author comes from --author, else from $GITHUB_EVENT_PATH; changed files
from --files, else from `gh pr diff --name-only` (needs GH_TOKEN).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "bypass.toml"
GATES = {"security-review", "human-merge", "agent-fix"}
CANNOT_ANSWER = 2


def load(path: Path) -> list[dict]:
    rules = tomllib.loads(path.read_text("utf-8")).get("rule", [])
    for r in rules:
        bad = set(r.get("gates", [])) - GATES
        if not r.get("name") or not r.get("gates") or not r.get("why") or bad:
            raise ValueError(
                f"bad rule {r.get('name')!r}: needs name, gates, why; unknown gates {sorted(bad)}"
            )
    return rules


def path_matches(path: str, glob: str) -> bool:
    if "/" in glob:
        return fnmatch.fnmatchcase(path, glob)
    return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], glob)


def applies(rule: dict, gate: str, author: str, files: list[str]) -> bool:
    if gate not in rule["gates"]:
        return False
    if "authors" in rule and author not in rule["authors"]:
        return False
    if "paths" in rule:
        if not files:
            return False
        if not all(any(path_matches(f, g) for g in rule["paths"]) for f in files):
            return False
    return True


def first_match(
    rules: list[dict], gate: str, author: str, files: list[str]
) -> dict | None:
    return next((r for r in rules if applies(r, gate, author, files)), None)


def event_author() -> str | None:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        return None
    event = json.loads(Path(path).read_text("utf-8"))
    return (event.get("pull_request") or {}).get("user", {}).get("login")


def changed_files(repo: str, pr: str) -> list[str] | None:
    out = subprocess.run(
        ["gh", "pr", "diff", pr, "--repo", repo, "--name-only"],
        capture_output=True,
        text=True,
    )
    if out.returncode:
        print(
            f"bypass: could not read the changed files: {out.stderr.strip()}",
            file=sys.stderr,
        )
        return None
    return [line for line in out.stdout.splitlines() if line.strip()]


def emit(bypass: bool, rule: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(f"bypass={'true' if bypass else 'false'}\nrule={rule}\n")


def self_test() -> int:
    rules = load(RULES)
    bot = "dependabot[bot]"
    cases = [
        ("security-review", bot, ["pyproject.toml"], "dependabot-skips-review"),
        ("security-review", "iasolb", ["requirements.txt"], None),
        (
            "human-merge",
            bot,
            ["requirements.txt", "requirements-dev.txt"],
            "requirements-only-bumps-merge-themselves",
        ),
        (
            "human-merge",
            bot,
            ["api/requirements-test.txt"],
            "requirements-only-bumps-merge-themselves",
        ),
        ("human-merge", bot, ["requirements.txt", "app/main.py"], None),
        ("human-merge", bot, [], None),
        ("human-merge", "iasolb", ["requirements.txt"], None),
        ("human-merge", bot, ["Dockerfile"], None),
        ("human-merge", bot, [".github/workflows/tests.yml"], None),
        ("agent-fix", bot, ["Dockerfile"], "dependabot-failures-go-to-the-agent"),
        ("agent-fix", "iasolb", ["app/main.py"], None),
        ("agent-fix", "opencode-agent[bot]", ["app/main.py"], None),
    ]
    failed = 0
    for gate, author, files, want in cases:
        got = first_match(rules, gate, author, files)
        name = got["name"] if got else None
        ok = name == want
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {gate} {author} {files} -> {name}")
    try:
        load_text = '[[rule]]\nname = "x"\ngates = ["nope"]\nwhy = "y"\n'
        tomllib.loads(load_text)
        tmp = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "bypass-selftest.toml"
        tmp.write_text(load_text, "utf-8")
        load(tmp)
        print("FAIL an unknown gate is refused")
        failed += 1
    except ValueError:
        print("PASS an unknown gate is refused")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gate")
    ap.add_argument("--repo")
    ap.add_argument("--pr")
    ap.add_argument("--author")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--rules", type=Path, default=RULES)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    try:
        rules = load(args.rules)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        print(f"bypass: cannot read rules: {e}", file=sys.stderr)
        emit(False, "")
        return CANNOT_ANSWER
    if args.gate not in GATES:
        print(
            f"bypass: unknown gate {args.gate!r}; known: {sorted(GATES)}",
            file=sys.stderr,
        )
        emit(False, "")
        return CANNOT_ANSWER
    author = args.author or event_author()
    if not author:
        print(
            "bypass: no PR author (--author or a pull_request event)", file=sys.stderr
        )
        emit(False, "")
        return CANNOT_ANSWER
    files = args.files
    needs_files = any("paths" in r and args.gate in r["gates"] for r in rules)
    if files is None and needs_files:
        if not (args.repo and args.pr):
            print(
                "bypass: --repo and --pr are needed to read changed files",
                file=sys.stderr,
            )
            emit(False, "")
            return CANNOT_ANSWER
        files = changed_files(args.repo, args.pr)
        if files is None:
            emit(False, "")
            return CANNOT_ANSWER

    rule = first_match(rules, args.gate, author, files or [])
    if rule:
        print(f"bypass: {args.gate} BYPASSED by rule {rule['name']}: {rule['why']}")
        emit(True, rule["name"])
    else:
        print(
            f"bypass: {args.gate} applies (no rule matches {author}, {len(files or [])} file(s))"
        )
        emit(False, "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
