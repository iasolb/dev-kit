"""Protect a repo's default branch with the dev-kit baseline.

    python tools/protect.py iasolb/<repo> [--checks "lint / lint" "test / test"]
    python tools/protect.py iasolb/<repo> --direct-push

Default (project repos): changes reach the default branch only through a pull
request whose required checks pass; admins included; no force-push, no
deletion. No approving review is required (one-person repos).

Every required check must already have reported on the default branch's
latest commit, because a name that never reports blocks every PR forever and
the names differ by workflow ("test / test" from dev-kit's python-ci, but
"test (3.12)" from a matrix). An unseen name is refused before anything
changes; --allow-unseen overrides, for a check whose workflow is still in
an open PR.

--direct-push (repos that tools push to directly, such as the memory bank and
the public kits): only blocks force-push and deletion. Lint still runs on
every push and reports there.

Prints the protection GitHub holds afterwards, read back from the API.
Exit codes: 0 applied, 1 refused or failed, 2 repo not readable.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys


def gh(*args: str, payload: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["gh", *args],
        input=json.dumps(payload) if payload is not None else None,
        capture_output=True,
        text=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("--checks", nargs="*", default=["lint / lint"])
    parser.add_argument("--direct-push", action="store_true")
    parser.add_argument("--allow-unseen", action="store_true")
    args = parser.parse_args()

    info = gh("repo", "view", args.repo, "--json", "defaultBranchRef")
    if info.returncode:
        print(info.stderr.strip(), file=sys.stderr)
        return 2
    branch = json.loads(info.stdout)["defaultBranchRef"]["name"]

    if not args.direct_push:
        seen = gh(
            "api", f"repos/{args.repo}/commits/{branch}/check-runs",
            "--jq", ".check_runs[].name",
        )  # fmt: skip
        if seen.returncode:
            print(
                f"{args.repo}: could NOT read check names on {branch}; nothing changed"
            )
            return 1
        names = {n for n in seen.stdout.splitlines() if n}
        unseen = [c for c in args.checks if c not in names]
        if unseen and not args.allow_unseen:
            print(
                f"{args.repo}: REFUSED, never reported on {branch}: {unseen}. "
                f"Reported: {sorted(names)}. Nothing changed."
            )
            return 1

    if args.direct_push:
        payload = {
            "required_status_checks": None,
            "enforce_admins": False,
            "required_pull_request_reviews": None,
            "restrictions": None,
        }
    else:
        payload = {
            "required_status_checks": {"strict": False, "contexts": args.checks},
            "enforce_admins": True,
            "required_pull_request_reviews": {"required_approving_review_count": 0},
            "restrictions": None,
        }
    payload |= {"allow_force_pushes": False, "allow_deletions": False}

    url = f"repos/{args.repo}/branches/{branch}/protection"
    put = gh("api", "-X", "PUT", url, "--input", "-", payload=payload)
    if put.returncode:
        print(f"{args.repo}: FAILED {put.stdout.strip() or put.stderr.strip()}")
        return 1
    got = json.loads(put.stdout)
    checks = (got.get("required_status_checks") or {}).get("contexts", [])
    pr = "required_pull_request_reviews" in got
    print(
        f"{args.repo}@{branch}: pull request {'required' if pr else 'not required'}, "
        f"checks {checks or 'none'}, admins enforced "
        f"{got['enforce_admins']['enabled']}, force-push "
        f"{got['allow_force_pushes']['enabled']}, deletion {got['allow_deletions']['enabled']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
