"""Report hard-coded machine-specific absolute paths in a repo.

    python tools/path-literals.py [--root <dir>] [--verbose] [--github] [--prune]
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
script's own copy. The scanner scans its own file like any other: its
self-test fixtures are made-up home paths, so dev-kit's .path-literals.toml
skips it. (Skipping itself by ``__file__`` gave different answers run in
place and run from a downloaded copy, as CI does.)

A repo may declare legitimate hits in ``.path-literals.toml`` at its
root. ``[skip] paths`` are ``fnmatch`` globs matched against the whole
repo-relative path with forward slashes; skipped files are never scanned
(for example logs and data files that record paths). Each ``[[allow]]``
entry names one ``file`` and one exact ``path`` plus a non-empty
``reason``; a hit is allowed only when both match exactly. A missing or
empty reason, an unknown key, a wrong type, or unparseable TOML prints
what is wrong and exits 2. An allow entry that matched no hit, or a skip
glob that matched no tracked file, prints ``unused allow`` or ``unused
skip`` and exits 1, so the list cannot rot. The declaration file itself
is never scanned, because its allow entries contain the paths they allow.
Allowed hits are counted but not printed one by one unless ``--verbose``.
The scan ends with ``<N> hard-coded path(s) found, <A> allowed, <S>
file(s) skipped by .path-literals.toml``, or with ``no
.path-literals.toml`` in place of the last part when that file is absent,
so "nothing was skipped" reads differently from "everything was skipped".
With ``--prune``, the unused ``[[allow]]`` entries are deleted from the
declaration file, the count is printed, and the repo is scanned again;
unused ``[skip]`` globs are left in place and still reported.

With ``--github`` each hit and each unused entry prints as a GitHub
annotation, ``::error file=<rel>,line=<n>::hard-coded path <path>`` plus
`` (setting: <NAME>)`` when a suggestion exists. The level is ``::error``
when the repo has a declaration file and ``::warning`` when it does not;
the exit code and the summary line are the same either way.

Exit codes: 0 no hits (or every self-test case passed), 1 hits found or
stale declaration entries (or a self-test case failed), 2 could not scan
or a bad declaration.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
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

DECLARATION_NAME = ".path-literals.toml"


class DeclarationError(ValueError):
    """The declaration file is present but invalid."""


@dataclass(frozen=True)
class AllowEntry:
    file: str
    path: str
    reason: str


@dataclass(frozen=True)
class Declaration:
    skip_paths: tuple[str, ...] = ()
    allows: tuple[AllowEntry, ...] = ()


def _declaration_from_data(data: dict) -> Declaration:
    unknown_top = sorted(set(data) - {"skip", "allow"})
    if unknown_top:
        keys = ", ".join(repr(key) for key in unknown_top)
        raise DeclarationError(f"unknown key {keys} at top level")
    skip_paths: list[str] = []
    if "skip" in data:
        skip = data["skip"]
        if not isinstance(skip, dict):
            raise DeclarationError("skip must be a table")
        unknown_skip = sorted(set(skip) - {"paths"})
        if unknown_skip:
            keys = ", ".join(repr(key) for key in unknown_skip)
            raise DeclarationError(f"skip: unknown key {keys}")
        if "paths" in skip:
            paths = skip["paths"]
            if not isinstance(paths, list):
                raise DeclarationError("skip.paths must be an array of strings")
            for index, entry in enumerate(paths, start=1):
                if not isinstance(entry, str) or not entry:
                    raise DeclarationError(
                        f"skip.paths[{index}] must be a non-empty string"
                    )
                skip_paths.append(entry)
    allows: list[AllowEntry] = []
    if "allow" in data:
        raw_allows = data["allow"]
        if not isinstance(raw_allows, list):
            raise DeclarationError("allow must be an array of tables")
        for index, entry in enumerate(raw_allows, start=1):
            where = f"allow[{index}]"
            if not isinstance(entry, dict):
                raise DeclarationError(f"{where} must be a table")
            unknown = sorted(set(entry) - {"file", "path", "reason"})
            if unknown:
                keys = ", ".join(repr(key) for key in unknown)
                raise DeclarationError(f"{where}: unknown key {keys}")
            for key in ("file", "path", "reason"):
                if key not in entry:
                    raise DeclarationError(f"{where}: missing {key!r}")
                value = entry[key]
                if not isinstance(value, str) or not value.strip():
                    raise DeclarationError(
                        f"{where}: {key!r} must be a non-empty string"
                    )
            allows.append(
                AllowEntry(
                    file=entry["file"], path=entry["path"], reason=entry["reason"]
                )
            )
    return Declaration(skip_paths=tuple(skip_paths), allows=tuple(allows))


def load_declaration(path: Path) -> Declaration:
    """Parse and validate the declaration file at ``path``."""
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise DeclarationError(f"invalid TOML: {exc}") from exc
    return _declaration_from_data(data)


def prune_declaration(text: str, unused: set[tuple[str, str]]) -> str:
    """Return ``text`` without the ``[[allow]]`` blocks named in ``unused``.

    Each pair is a ``(file, path)`` value matched as parsed by ``tomllib``,
    so backslashes in a path compare by value rather than by raw spelling.
    A removed block takes the one blank line after it with it (when there
    is one). A comment line of the form ``# <token>`` that, after the
    removals, is no longer followed by an ``[[allow]]`` line is removed as
    well, together with the one blank line after it (when there is one).
    Every other line is kept byte for byte.
    """
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    index = 0
    while index < len(lines):
        if lines[index].strip() != "[[allow]]":
            kept.append(lines[index])
            index += 1
            continue
        end = index + 1
        while end < len(lines):
            stripped = lines[end].strip()
            if not stripped or stripped.startswith("[") or stripped.startswith("#"):
                break
            end += 1
        pair: tuple[str, str] | None = None
        try:
            data = tomllib.loads("".join(lines[index:end]))
        except tomllib.TOMLDecodeError:
            data = {}
        allow = data.get("allow") if isinstance(data, dict) else None
        if isinstance(allow, list) and allow and isinstance(allow[0], dict):
            file_value = allow[0].get("file")
            path_value = allow[0].get("path")
            if isinstance(file_value, str) and isinstance(path_value, str):
                pair = (file_value, path_value)
        if pair is None or pair not in unused:
            kept.extend(lines[index:end])
            index = end
            continue
        index = end
        if index < len(lines) and not lines[index].strip():
            index += 1
    result: list[str] = []
    index = 0
    while index < len(kept):
        if re.fullmatch(r"# \S+", kept[index].strip()):
            following = index + 1
            while following < len(kept) and not kept[following].strip():
                following += 1
            if following >= len(kept) or kept[following].strip() != "[[allow]]":
                index += 1
                if index < len(kept) and not kept[index].strip():
                    index += 1
                continue
        result.append(kept[index])
        index += 1
    return "".join(result)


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


def scan(
    root: Path, *, github: bool = False, verbose: bool = False, prune: bool = False
) -> int:
    top = repo_top(root)
    if top is None:
        print(f"{root}: could not scan (not a git repository)", file=sys.stderr)
        return 2
    listed = _git_text("ls-files", "-z", cwd=top)
    if listed is None:
        print(f"{top}: could not scan (git ls-files failed)", file=sys.stderr)
        return 2
    declaration_path = top / DECLARATION_NAME
    has_declaration = declaration_path.is_file()
    declaration = Declaration()
    if has_declaration:
        try:
            declaration = load_declaration(declaration_path)
        except DeclarationError as exc:
            print(f"{DECLARATION_NAME}: {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            print(f"{DECLARATION_NAME}: could not read: {exc}", file=sys.stderr)
            return 2
    level = "error" if has_declaration else "warning"
    hints = load_hints(top)
    hits = 0
    allowed = 0
    skipped = 0
    skip_used = [False] * len(declaration.skip_paths)
    allow_used = [False] * len(declaration.allows)
    for rel in listed.split("\x00"):
        if not rel:
            continue
        rel_posix = Path(rel).as_posix()
        if rel_posix == DECLARATION_NAME:
            continue
        path = top / rel
        matched_skips = [
            index
            for index, glob in enumerate(declaration.skip_paths)
            if fnmatch.fnmatchcase(rel_posix, glob)
        ]
        if matched_skips:
            skipped += 1
            for index in matched_skips:
                skip_used[index] = True
            continue
        if not path.is_file():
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
                matched_allows = [
                    index
                    for index, entry in enumerate(declaration.allows)
                    if entry.file == rel_posix and entry.path == found
                ]
                if matched_allows:
                    allowed += 1
                    for index in matched_allows:
                        allow_used[index] = True
                    if verbose:
                        suffix = f" -> {name}" if name else ""
                        reason = declaration.allows[matched_allows[0]].reason
                        if github:
                            print(
                                f"::notice file={rel_posix},line={lineno}::"
                                f"allowed hard-coded path {found} ({reason})"
                            )
                        else:
                            print(
                                f"{rel}:{lineno}: {found}{suffix} (allowed: {reason})"
                            )
                    continue
                hits += 1
                if github:
                    suffix = f" (setting: {name})" if name else ""
                    print(
                        f"::{level} file={rel_posix},line={lineno}::"
                        f"hard-coded path {found}{suffix}"
                    )
                else:
                    suffix = f" -> {name}" if name else ""
                    print(f"{rel}:{lineno}: {found}{suffix}")
    unused_allows = [
        entry for index, entry in enumerate(declaration.allows) if not allow_used[index]
    ]
    unused_skips = [
        glob
        for index, glob in enumerate(declaration.skip_paths)
        if not skip_used[index]
    ]
    for entry in unused_allows:
        if github:
            print(
                f"::{level} file={DECLARATION_NAME}::"
                f"unused allow {entry.file} {entry.path}"
            )
        else:
            print(f"{DECLARATION_NAME}: unused allow {entry.file} {entry.path}")
    for glob in unused_skips:
        if github:
            print(f"::{level} file={DECLARATION_NAME}::unused skip {glob}")
        else:
            print(f"{DECLARATION_NAME}: unused skip {glob}")
    if has_declaration:
        tail = f"{skipped} file(s) skipped by {DECLARATION_NAME}"
    else:
        tail = f"no {DECLARATION_NAME}"
    print(f"{hits} hard-coded path(s) found, {allowed} allowed, {tail}")
    if prune and unused_allows:
        text = declaration_path.read_text(encoding="utf-8")
        pruned = prune_declaration(
            text, {(entry.file, entry.path) for entry in unused_allows}
        )
        tomllib.loads(pruned)
        declaration_path.write_text(pruned, encoding="utf-8")
        print(
            f"pruned {len(unused_allows)} unused allow entries from {DECLARATION_NAME}"
        )
        return scan(root, github=github, verbose=False)
    return 1 if hits or unused_allows or unused_skips else 0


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


def _tracked_repo(parent: Path, name: str, files: dict[str, str]) -> Path:
    repo = parent / name
    repo.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-q", str(repo)],
        check=True,
        capture_output=True,
        text=True,
    )
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(repo), "add", "-A"],
        check=True,
        capture_output=True,
        text=True,
    )
    return repo


def _cli_scan(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--root", str(root), *extra],
        capture_output=True,
        text=True,
    )


def _integration_cases() -> list[tuple[str, bool, str]]:
    cases: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        cases.append((name, ok, detail))

    try:
        with tempfile.TemporaryDirectory(prefix="path-literals-self-test-") as tmp:
            parent = Path(tmp)

            repo = _tracked_repo(
                parent,
                "skip",
                {
                    "timelog/run.csv": '"/home/alice/old/run.csv"\n',
                    "notes.py": "x = 1\n",
                    DECLARATION_NAME: '[skip]\npaths = ["timelog/*.csv"]\n',
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "skip glob hides data file hits and summary counts it",
                result.returncode == 0
                and (
                    "0 hard-coded path(s) found, 0 allowed, "
                    "1 file(s) skipped by .path-literals.toml"
                )
                in out
                and "/home/alice/old/run.csv" not in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "allow",
                {
                    "tools/example.py": 'fixture = "/home/bob/fixture/notes.txt"\n',
                    "other.py": 'other = "/home/bob/fixture/notes.txt"\n',
                    DECLARATION_NAME: (
                        "[[allow]]\n"
                        'file = "tools/example.py"\n'
                        'path = "/home/bob/fixture/notes.txt"\n'
                        'reason = "self-test fixture"\n'
                    ),
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "allow hides exactly its path in its file only",
                result.returncode == 1
                and (
                    "1 hard-coded path(s) found, 1 allowed, "
                    "0 file(s) skipped by .path-literals.toml"
                )
                in out
                and "other.py:1: /home/bob/fixture/notes.txt" in out
                and "tools/example.py:1:" not in out,
                f"exit={result.returncode} output={out!r}",
            )
            result = _cli_scan(repo, "--verbose")
            out = result.stdout + result.stderr
            record(
                "verbose prints allowed hits",
                result.returncode == 1
                and "tools/example.py:1: /home/bob/fixture/notes.txt" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "unused-allow",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: (
                        "[[allow]]\n"
                        'file = "code.py"\n'
                        'path = "/home/bob/fixture/notes.txt"\n'
                        'reason = "self-test fixture"\n'
                    ),
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "unused allow entry fails",
                result.returncode == 1
                and (
                    ".path-literals.toml: unused allow "
                    "code.py /home/bob/fixture/notes.txt"
                )
                in out,
                f"exit={result.returncode} output={out!r}",
            )
            result = _cli_scan(repo, "--github")
            out = result.stdout + result.stderr
            record(
                "github unused allow entry is an annotation",
                result.returncode == 1
                and (
                    "::error file=.path-literals.toml::unused allow "
                    "code.py /home/bob/fixture/notes.txt"
                )
                in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "unused-skip",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: '[skip]\npaths = ["data/*.csv"]\n',
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "unused skip glob fails",
                result.returncode == 1
                and ".path-literals.toml: unused skip data/*.csv" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "missing-reason",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: (
                        "[[allow]]\n"
                        'file = "code.py"\n'
                        'path = "/home/bob/fixture/notes.txt"\n'
                    ),
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "missing allow reason exits 2",
                result.returncode == 2
                and ".path-literals.toml" in out
                and "reason" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "unknown-key",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: (
                        "[[allow]]\n"
                        'file = "code.py"\n'
                        'path = "/home/bob/fixture/notes.txt"\n'
                        'reason = "self-test fixture"\n'
                        'note = "extra"\n'
                    ),
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "unknown allow key exits 2",
                result.returncode == 2
                and ".path-literals.toml" in out
                and "unknown key" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "wrong-type",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: '[skip]\npaths = "timelog/*.csv"\n',
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "wrong type in declaration exits 2",
                result.returncode == 2
                and ".path-literals.toml" in out
                and "skip.paths" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "unparseable",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: "[[allow]\nfile = \n",
                },
            )
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "unparseable TOML exits 2",
                result.returncode == 2 and ".path-literals.toml" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(parent, "no-declaration", {"code.py": "x = 1\n"})
            result = _cli_scan(repo)
            out = result.stdout + result.stderr
            record(
                "no declaration file summary says so",
                result.returncode == 0
                and ("0 hard-coded path(s) found, 0 allowed, no .path-literals.toml")
                in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "github-warning",
                {"code.py": 'path = "/home/bob/work/notes.txt"\n'},
            )
            result = _cli_scan(repo, "--github")
            out = result.stdout + result.stderr
            record(
                "github without declaration file prints ::warning",
                result.returncode == 1
                and (
                    "::warning file=code.py,line=1::"
                    "hard-coded path /home/bob/work/notes.txt"
                )
                in out
                and "no .path-literals.toml" in out,
                f"exit={result.returncode} output={out!r}",
            )

            repo = _tracked_repo(
                parent,
                "github-error",
                {
                    "code.py": (
                        'path = "/Users/alice/dev/ai-kit/ai-memory-bank/check.py"\n'
                    ),
                    "dotfiles/env.example": SELF_TEST_ENV,
                    DECLARATION_NAME: "",
                },
            )
            result = _cli_scan(repo, "--github")
            out = result.stdout + result.stderr
            record(
                "github with declaration file prints ::error with setting",
                result.returncode == 1
                and (
                    "::error file=code.py,line=1::hard-coded path "
                    "/Users/alice/dev/ai-kit/ai-memory-bank/check.py "
                    "(setting: REPO_PATH)"
                )
                in out
                and (
                    "1 hard-coded path(s) found, 0 allowed, "
                    "0 file(s) skipped by .path-literals.toml"
                )
                in out,
                f"exit={result.returncode} output={out!r}",
            )

            prune_text = (
                "# a comment with spaces stays\n"
                "[skip]\n"
                'paths = ["data/*.csv"]\n'
                "\n"
                "# tools/x.py\n"
                "[[allow]]\n"
                'file = "tools/x.py"\n'
                'path = "/home/bob/fixture/notes.txt"\n'
                'reason = "self-test fixture"\n'
                "\n"
                "# tools/y.py\n"
                "[[allow]]\n"
                'file = "tools/y.py"\n'
                'path = "/home/bob/fixture/kept.txt"\n'
                'reason = "self-test fixture"\n'
            )
            pruned = prune_declaration(
                prune_text, {("tools/x.py", "/home/bob/fixture/notes.txt")}
            )
            record(
                "prune_declaration removes a block named in unused "
                "and keeps a block that is not",
                "/home/bob/fixture/notes.txt" not in pruned
                and 'file = "tools/x.py"' not in pruned
                and 'file = "tools/y.py"' in pruned
                and "/home/bob/fixture/kept.txt" in pruned
                and "[skip]" in pruned,
                f"pruned={pruned!r}",
            )
            record(
                "prune_declaration removes a # tools/x.py comment line "
                "whose only block was removed, and keeps a # tools/y.py "
                "comment line that still has a block under it",
                "# tools/x.py" not in pruned and "# tools/y.py" in pruned,
                f"pruned={pruned!r}",
            )

            backslash_text = (
                "[[allow]]\n"
                'file = "tools/z.py"\n'
                'path = "C:\\\\Users\\\\bob\\\\x"\n'
                'reason = "self-test fixture"\n'
            )
            backslash_pruned = prune_declaration(
                backslash_text, {("tools/z.py", r"C:\Users\bob\x")}
            )
            record(
                "prune_declaration matches a path containing backslashes "
                "by its parsed value",
                "tools/z.py" not in backslash_pruned
                and "Users" not in backslash_pruned,
                f"pruned={backslash_pruned!r}",
            )

            try:
                tomllib.loads(pruned)
                tomllib.loads(backslash_pruned)
                parses = True
            except tomllib.TOMLDecodeError:
                parses = False
            record(
                "prune_declaration output parses with tomllib.loads",
                parses,
                f"pruned={pruned!r} backslash_pruned={backslash_pruned!r}",
            )

            repo = _tracked_repo(
                parent,
                "unused-allow-prune",
                {
                    "code.py": "x = 1\n",
                    DECLARATION_NAME: (
                        "[[allow]]\n"
                        'file = "code.py"\n'
                        'path = "/home/bob/fixture/notes.txt"\n'
                        'reason = "self-test fixture"\n'
                    ),
                },
            )
            result = _cli_scan(repo, "--prune")
            out = result.stdout + result.stderr
            declaration_after = (repo / DECLARATION_NAME).read_text(encoding="utf-8")
            record(
                "--prune exits 0 and removes the unused allow entry",
                result.returncode == 0
                and "/home/bob/fixture/notes.txt" not in declaration_after
                and ("pruned 1 unused allow entries from .path-literals.toml" in out),
                f"exit={result.returncode} output={out!r} "
                f"declaration={declaration_after!r}",
            )
    except (OSError, subprocess.CalledProcessError) as exc:
        record("throwaway git repo cases run", False, f"{type(exc).__name__}: {exc}")
    return cases


def self_test() -> int:
    hints = parse_env_hints(SELF_TEST_ENV)
    failures = 0
    total = 0
    for name, line, expected_path, expected_name in SELF_TEST_CASES:
        found = find_paths(line, hints)
        if expected_path is None:
            ok = not found
        else:
            ok = bool(found) and found[0][0] == expected_path
            if ok and expected_name is not None:
                ok = found[0][1] == expected_name
        total += 1
        if ok:
            print(f"PASS: {name}")
        else:
            failures += 1
            print(f"FAIL: {name}: expected path={expected_path!r}, got {found!r}")
    for name, ok, detail in _integration_cases():
        total += 1
        if ok:
            print(f"PASS: {name}")
        else:
            failures += 1
            print(f"FAIL: {name}: {detail}")
    print(f"{total - failures}/{total} cases passed")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", type=Path, help="repo to scan (default: current repo)"
    )
    parser.add_argument("--self-test", action="store_true", help="run fixture cases")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="also print allowed hits",
    )
    parser.add_argument(
        "--github",
        action="store_true",
        help="print hits and unused entries as GitHub annotations",
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="delete unused [[allow]] entries from the declaration, then rescan",
    )
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.root is not None:
        root = args.root.expanduser().resolve()
        if not root.is_dir():
            print(f"{root}: could not scan (not a directory)", file=sys.stderr)
            return 2
        return scan(root, github=args.github, verbose=args.verbose, prune=args.prune)
    cwd = Path.cwd().resolve()
    if repo_top(cwd) is not None:
        return scan(cwd, github=args.github, verbose=args.verbose, prune=args.prune)
    return scan(KIT, github=args.github, verbose=args.verbose, prune=args.prune)


if __name__ == "__main__":
    sys.exit(main())
