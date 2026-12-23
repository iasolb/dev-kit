"""Report hard-coded machine-specific absolute paths in a repo.

    python tools/path-literals.py [--root <dir>]
    python tools/path-literals.py --self-test

Scans the repo's tracked text files (``git ls-files``). ``--root`` picks
the repo; by default the repo containing the current directory is scanned,
falling back to the repo containing this script when the current directory
is in no repo.

Home-directory spellings are matched generically, with any user name:
macOS ``/Users/<name>/``, Linux ``/home/<name>/``, Windows
``C:\\Users\\<name>\\`` (either separator), Git-Bash ``/c/Users/<name>/``
and WSL ``/mnt/c/Users/<name>/``. A user name must start with a letter or
digit, so placeholder spellings such as ``/Users/<name>/`` do not match,
and neither do relative paths, plain ``/usr/bin`` style paths, environment
variable forms, or matches inside a URL token (``https://...``).

Each hit prints as ``file:line: <path>``, plus ``-> <NAME>`` when a
setting in ``dotfiles/env.example`` covers it. Suggestions match on
distinctive words from a path setting's placeholder and comment (for
example an ``ai-memory-bank`` tail suggests ``REPO_PATH``), preferring
the scanned repo's ``dotfiles/env.example`` and falling back to this
script's own copy. The scan ends with a count. The scanner does not scan
itself, because its pattern definitions and self-test cases contain the
very spellings it looks for.

Exit codes: 0 no hits (or every self-test case passed), 1 hits found (or
a self-test case failed), 2 could not scan.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent

_USER = r"[A-Za-z0-9][A-Za-z0-9._-]*"
# Drive forms first, so /c/Users/<name>/ and /mnt/c/Users/<name>/ win over
# the plain /Users/<name>/ they contain.
_HOME = (
    rf"/(?:mnt/)?[A-Za-z]/Users/{_USER}"
    rf"|/(?:Users|home)/{_USER}"
    rf"|[A-Za-z]:[\\/]+Users[\\/]+{_USER}"
)
PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])(?:" + _HOME + r")(?=$|[\s\"'`,;)\]}<>/\\|])"
)
_DELIMS = set(" \t\r\n\"'`<>),;]}|")

_STOPWORDS = {
    "a",
    "an",
    "and",
    "both",
    "checkout",
    "directory",
    "file",
    "for",
    "from",
    "home",
    "in",
    "itself",
    "keychain",
    "location",
    "mac",
    "machine",
    "machines",
    "name",
    "names",
    "never",
    "of",
    "on",
    "only",
    "path",
    "paths",
    "pc",
    "place",
    "setting",
    "settings",
    "that",
    "the",
    "this",
    "to",
    "value",
    "values",
    "with",
}
# Always suggested for these names when the setting exists, even if a
# copied env.example words its placeholder differently.
KNOWN_TAILS = {
    "PYTHON_PATH": ("python",),
    "REPO_PATH": ("ai-memory-bank",),
}


def parse_env_hints(text: str) -> dict[str, tuple[str, ...]]:
    """Map path setting names to distinctive placeholder/comment words."""
    hints: dict[str, tuple[str, ...]] = {}
    group: str | None = None
    comments: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            comment = line.lstrip("#").strip()
            heading = re.match(r"(paths|urls|secrets|settings)\b", comment.lower())
            if heading:
                group = heading.group(1)
            comments.append(comment)
            continue
        match = re.match(r"([A-Z][A-Z0-9_]*)=(.*)", line)
        if match:
            name, value = match.group(1), match.group(2)
            if group == "paths" or name.endswith("_PATH"):
                words = " ".join([*comments, value]).lower()
                tails = [
                    token
                    for token in re.findall(
                        r"[a-z0-9]+(?:[-_][a-z0-9]+)+|[a-z0-9]+", words
                    )
                    if len(token) >= 4 and token not in _STOPWORDS
                ]
                merged = [*KNOWN_TAILS.get(name, ())]
                for token in tails:
                    if token not in merged:
                        merged.append(token)
                if merged:
                    hints[name] = tuple(merged)
            comments = []
        elif not line:
            comments = []
    return hints


def suggestion_for(path: str, hints: dict[str, tuple[str, ...]]) -> str | None:
    """First setting whose tail words appear in the path, longest first."""
    lowered = path.lower().replace("\\", "/")
    ordered = sorted(
        hints.items(),
        key=lambda item: (
            -max((len(tail) for tail in item[1]), default=0),
            item[0],
        ),
    )
    for name, tails in ordered:
        for tail in tails:
            if (
                tail in lowered
                or tail.replace("-", "_") in lowered
                or tail.replace("_", "-") in lowered
            ):
                return name
    return None


def _inside_url(line: str, start: int) -> bool:
    """True when a scheme:// precedes the match in the same token."""
    token_start = max(line.rfind(" ", 0, start), line.rfind("\t", 0, start)) + 1
    prefix = line[token_start:start]
    if "://" not in prefix:
        return False
    scheme = prefix.split("://", 1)[0].strip("\"'([<`")
    return scheme.lower() != "file"


def find_paths(
    line: str, hints: dict[str, tuple[str, ...]]
) -> list[tuple[str, str | None]]:
    """All hard-coded home paths on one line, with optional suggestions."""
    found: list[tuple[str, str | None]] = []
    seen: set[str] = set()
    for match in PATH_RE.finditer(line):
        if _inside_url(line, match.start()):
            continue
        end = match.start()
        while end < len(line) and line[end] not in _DELIMS:
            end += 1
        path = line[match.start() : end].rstrip(".,;:!?")
        if path and path not in seen:
            seen.add(path)
            found.append((path, suggestion_for(path, hints)))
    return found


def _git_text(*args: str, cwd: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(cwd), *args], capture_output=True, text=True
        )
    except OSError:
        return None
    return out.stdout if out.returncode == 0 else None


def repo_top(start: Path) -> Path | None:
    out = _git_text("rev-parse", "--show-toplevel", cwd=start)
    if out is None or not out.strip():
        return None
    return Path(out.strip()).resolve()


def load_hints(root: Path) -> dict[str, tuple[str, ...]]:
    for candidate in (
        root / "dotfiles" / "env.example",
        KIT / "dotfiles" / "env.example",
    ):
        if candidate.is_file():
            try:
                return parse_env_hints(candidate.read_text(encoding="utf-8"))
            except OSError:
                return {}
    return {}


def scan(root: Path) -> int:
    top = repo_top(root)
    if top is None:
        print(f"{root}: could not scan (not a git repository)", file=sys.stderr)
        return 2
    listed = _git_text("ls-files", "-z", cwd=top)
    if listed is None:
        print(f"{top}: could not scan (git ls-files failed)", file=sys.stderr)
        return 2
    hints = load_hints(top)
    self_path = Path(__file__).resolve()
    hits = 0
    for rel in listed.split("\x00"):
        if not rel:
            continue
        path = top / rel
        if not path.is_file() or path.resolve() == self_path:
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for found, name in find_paths(line, hints):
                hits += 1
                suffix = f" -> {name}" if name else ""
                print(f"{rel}:{lineno}: {found}{suffix}")
    print(f"{hits} hard-coded path(s) found")
    return 1 if hits else 0


SELF_TEST_ENV = """\
# Paths
# Path to the ai-memory-bank checkout on this machine (both).
REPO_PATH=<path to the ai-memory-bank checkout>
# Path to the Python interpreter on this machine (both).
PYTHON_PATH=<path to the Python interpreter>
"""

# (name, fixture line, expected path or None, expected suggestion or None)
# An expected suggestion of None means "not asserted" for plain hits.
SELF_TEST_CASES = [
    (
        "macos home suggests REPO_PATH",
        'path = "/Users/alice/dev/ai-kit/ai-memory-bank/check.py"',
        "/Users/alice/dev/ai-kit/ai-memory-bank/check.py",
        "REPO_PATH",
    ),
    (
        "linux home",
        'path = "/home/bob/work/notes.txt"',
        "/home/bob/work/notes.txt",
        None,
    ),
    (
        "windows backslash path suggests REPO_PATH",
        r'path = "C:\Users\carol\dev\ai-kit\ai-memory-bank\check.py"',
        r"C:\Users\carol\dev\ai-kit\ai-memory-bank\check.py",
        "REPO_PATH",
    ),
    (
        "windows forward-slash path",
        'path = "D:/Users/dave/work/check.py"',
        "D:/Users/dave/work/check.py",
        None,
    ),
    (
        "git-bash home",
        'path = "/c/Users/erin/work/check.py"',
        "/c/Users/erin/work/check.py",
        None,
    ),
    (
        "wsl home",
        'path = "/mnt/c/Users/frank/work/check.py"',
        "/mnt/c/Users/frank/work/check.py",
        None,
    ),
    (
        "url with home segment",
        'page = "https://example.com/home/alice/report"',
        None,
        None,
    ),
    ("plain url", 'repo = "https://example.com/example/dev-kit"', None, None),
    ("relative path", 'path = "docs/home/alice/notes.txt"', None, None),
    ("dot-relative path", 'path = "./home/alice/notes.txt"', None, None),
    ("placeholder", 'path = "<path to the ai-memory-bank checkout>"', None, None),
    ("placeholder user name", 'path = "/Users/<name>/dev/check.py"', None, None),
    ("system path", 'python = "/usr/bin/python3"', None, None),
    ("environment variable form", 'path = "$HOME/dev/check.py"', None, None),
]


def self_test() -> int:
    hints = parse_env_hints(SELF_TEST_ENV)
    failures = 0
    for name, line, expected_path, expected_name in SELF_TEST_CASES:
        found = find_paths(line, hints)
        if expected_path is None:
            ok = not found
        else:
            ok = bool(found) and found[0][0] == expected_path
            if ok and expected_name is not None:
                ok = found[0][1] == expected_name
        if ok:
            print(f"PASS: {name}")
        else:
            failures += 1
            print(f"FAIL: {name}: expected path={expected_path!r}, got {found!r}")
    print(f"{len(SELF_TEST_CASES) - failures}/{len(SELF_TEST_CASES)} cases passed")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", type=Path, help="repo to scan (default: current repo)"
    )
    parser.add_argument("--self-test", action="store_true", help="run fixture cases")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.root is not None:
        root = args.root.expanduser().resolve()
        if not root.is_dir():
            print(f"{root}: could not scan (not a directory)", file=sys.stderr)
            return 2
        return scan(root)
    cwd = Path.cwd().resolve()
    if repo_top(cwd) is not None:
        return scan(cwd)
    return scan(KIT)


if __name__ == "__main__":
    sys.exit(main())
