# dev-kit: notes for coding agents

How every agent works (scope, verifying, git, the PR body) is dev-kit's
agents/conduct.md, loaded on every run. This file adds only what is specific
to this repo; keep it short and true.

## Checks to run before opening a pull request

- `ruff check .` and `ruff format --check .`

## Layout

- `agents/`
- `bench/`
- `dotfiles/`
- `nvim/`: the Neovim config (Lua)
- `scripts/`
- `theme/`: every look-and-feel file; colors come from `theme/palette.json`
- `tmux/`: the tmux config and the fireplace screensaver (C, built on first run)
- `tools/`
