# dev-kit

Editor and tooling configuration, and the GitHub workflows every project
shares. One clone brings the whole setup onto a new machine.

## Layout

```
dev-kit/
├── nvim/                          # submodule -> iasolb/nvim (Neovim config)
├── StayinAlive.ps1
└── .github/workflows/
    ├── python-ci.yml              # reusable: install, audit, build, services, pytest, browser
    └── opencode-agent.yml         # reusable: /oc and /oc-go comments run the opencode agent
```

## Rules

- Each editor or tool is a **submodule** pointing at its own repo.
- **Shared workflows live here directly**, not in a submodule: GitHub only
  calls a reusable workflow from a repo's own `.github/workflows/`.
- A project never copies a shared workflow. It keeps a short caller that
  points here, so a fix lands everywhere at once.
- Machine-specific overrides stay out of git.

## Using the shared workflows

Tests, in a project's `.github/workflows/tests.yml`:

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
[`python-ci.yml`](.github/workflows/python-ci.yml). The check reports as
`test / test`, so a branch protection rule must require that name.

The opencode agent, in `.github/workflows/opencode.yml`: the caller is in the
header of [`opencode-agent.yml`](.github/workflows/opencode-agent.yml). It
needs an `OPENCODE_API_KEY` repository secret.
