# dev-kit

Editor and tooling configuration, and the GitHub workflows and lint settings
every project shares. One clone brings the whole setup onto a new machine.

## Layout

```
dev-kit/
├── ruff.toml                      # THE lint + format settings, copied into every Python repo
├── gitattributes                  # THE .gitattributes, copied into every repo that has none
├── tools/
│   ├── adopt.py                   # put a repo on the shared lint setup (or --check it)
│   └── protect.py                 # protect a repo's default branch with the baseline
├── bench/                         # fixtures and judge for model-bench.yml
├── agents/
│   ├── conduct.md                 # how every opencode agent works (loaded by opencode-agent.yml)
│   └── security-review.md         # the PR security reviewer's instructions
├── dotfiles/.vscode/settings.json # ruff formats and fixes on save
├── .claude-plugin/marketplace.json # makes this repo a Claude plugin marketplace
├── theme/                         # ALL look and feel: palette, font, terminal setup, Claude plugin
├── scripts/                       # small shell and PowerShell helpers
├── tmux/                          # the tmux config and its fireplace screensaver
├── nvim/                          # the Neovim config (link it to ~/.config/nvim)
└── .github/workflows/
    ├── lint.yml                   # reusable: ruff check + ruff format --check
    ├── python-ci.yml              # reusable: install, audit, build, services, pytest, browser
    ├── opencode-agent.yml         # reusable: /oc and /oc-go comments run the opencode agent
    ├── security-review.yml        # reusable: one security comment on each new PR
    └── model-bench.yml            # reusable: which cheap models can do our agent work
```

## Rules

- **ruff is the only linter and formatter.** No black, no isort, no flake8.
- **One folder per job, no submodules.** Each editor or tool is a plain
  folder here with its own README, never a separate repo.
- **Shared workflows live here directly**, not in a submodule: GitHub only
  calls a reusable workflow from a repo's own `.github/workflows/`.
- A project never copies a shared workflow. It keeps a short caller that
  points here, so a fix lands everywhere at once.
- Machine-specific overrides stay out of git.
- **Setting names:** `dotfiles/env.example` is the one home for every
  setting name (paths, URLs, secrets by keychain reference, and settings);
  each machine copies it to an untracked config and fills in real values.

## Loading settings

Each machine's values live in an untracked config (default
`~/.claude/workbench.conf`, or `$WORKBENCH_CONF`). Add one line to the shell
profile to export them as environment variables:

```sh
. <dev-kit>/dotfiles/env.sh        # ~/.zshrc or ~/.bashrc
```

```powershell
. <dev-kit>\dotfiles\env.ps1       # PowerShell profile
```

The loader exports only the names listed in `dotfiles/env.example`, prints one
warning line per mismatch, and never runs a value. Secrets are not exported:
`NAME_REF=keychain:<item>` lines are resolved on demand by a separate tool, so
they never sit in every shell's environment. `env.sh` also puts `~/go/bin` on
PATH when Go is installed, so a script you `go install` runs by name.

## Linting a repo

```
pip install ruff
python tools/adopt.py <path-to-repo>
```

`adopt.py` copies `ruff.toml` in, writes the lint caller workflow, copies
`gitattributes` in as `.gitattributes` when the repo has none (LF line endings,
and SQL, TOML, YAML, JSON and Markdown in GitHub's language bar), fixes and
formats the code, and marks what it cannot fix with `# noqa` so the repo
passes today and new code is held to the rules. `--check` reports without
writing. `--pr` adopts on a `ruff-lint` branch, opens the pull request and
turns on auto-merge. Changing a rule means editing `ruff.toml` here, then re-running
`adopt.py` on each repo; until then the lint check warns that the copy drifted.

### The whole project setup

```
python tools/adopt.py <path-to-repo> --full
```

The way a project repo runs here: work arrives as an issue, `/oc` or `/oc-go`
has an agent answer with a PR, lint, tests and the security review check it,
and it auto-merges into a protected default branch. The first run opens one
`dev-kit-setup` PR with everything missing (lint, tests when the repo has
them, the agent and security-review callers, a starter `AGENTS.md`). Run it
again after that PR merges: it protects the default branch with the checks
that reported and turns on auto-merge. Every run says whether the
`OPENCODE_API_KEY` secret is set.

Day to day: `ruff check --fix .` and `ruff format .`, or let the editor do it
on save (`dotfiles/.vscode/settings.json`, needs the Ruff extension).

## The terminal and Claude look

Everything lives in [`theme/`](theme/README.md), one run per machine.

## Protecting the default branch

```
python tools/protect.py iasolb/<repo> --checks "lint / lint" "test / test"
```

Pull request required, the named checks must pass, admins included, no
force-push or deletion. Each name must already have reported on the default
branch (names differ: a matrix reports `test (3.12)`, not `test / test`), or
the tool refuses and changes nothing. `--direct-push` is for repos that tools push to
directly (the memory bank, the public kits): it only blocks force-push and
deletion.

## Using the shared workflows

Lint, in a project's `.github/workflows/lint.yml` (`adopt.py` writes it):

```yaml
name: Lint
on:
  push:
    branches: [main]
  pull_request:
jobs:
  lint:
    uses: iasolb/dev-kit/.github/workflows/lint.yml@main
```

Reports as `lint / lint`.

Tests, in `.github/workflows/tests.yml`:

```yaml
name: Tests
on:
  push:
    branches: [main]
  pull_request:
jobs:
  test:
    uses: iasolb/dev-kit/.github/workflows/python-ci.yml@main
    with:
      requirements: requirements.txt requirements-dev.txt
```

Every input and its default is at the top of
[`python-ci.yml`](.github/workflows/python-ci.yml). Reports as `test / test`.

The opencode agent, in `.github/workflows/opencode.yml`: the caller is in the
header of [`opencode-agent.yml`](.github/workflows/opencode-agent.yml). It
needs an `OPENCODE_API_KEY` repository secret. Every run loads
[`agents/conduct.md`](agents/conduct.md) as opencode's global `AGENTS.md`
(scope, verifying, git, PR body, safety); a repo's own `AGENTS.md` adds to it.

The security review, in `.github/workflows/security-review.yml` (`adopt.py`
writes it; the caller is also in the header of
[`security-review.yml`](.github/workflows/security-review.yml)). On each new,
non-draft pull request it reads the diff against
[`agents/security-review.md`](agents/security-review.md) and posts one comment
whose first line is machine-readable: `security-review: clean` or
`security-review: findings critical=<n> high=<n> medium=<n>`. Advisory, not a
required check. Same `OPENCODE_API_KEY` secret; runs on the comprehension tier (Zen).
