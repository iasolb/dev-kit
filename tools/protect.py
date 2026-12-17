"""Protect a repo's default branch with the dev-kit baseline.

    python tools/protect.py iasolb/<repo> [--checks "lint / lint" "test / test"]
    python tools/protect.py iasolb/<repo> --direct-push

Default (project repos): changes reach the default branch only through a pull
request whose required checks pass; admins included; no force-push, no
deletion. No approving review is required (one-person repos).

--direct-push (repos that tools push to directly, such as the memory bank and
the public kits): only blocks force-push and deletion. Lint still runs on
every push and reports there.

Prints the protection GitHub holds afterwards, read back from the API.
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
    args = parser.parse_args()

    info = gh("repo", "view", args.repo, "--json", "defaultBranchRef")
    if info.returncode:
        print(info.stderr.strip(), file=sys.stderr)
        return 2
    branch = json.loads(info.stdout)["defaultBranchRef"]["name"]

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
