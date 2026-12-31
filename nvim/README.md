# nvim

The Neovim config: lazy.nvim, LSP through mason, telescope, treesitter,
conform for formatting, tokyonight. Entry point `init.lua`; options, keymaps
and autocmds in `lua/config/`, one plugin spec per file in `lua/plugins/`.

## Use it on a machine

Neovim reads `~/.config/nvim`. Move any old config aside, then link this
folder there:

```bash
mv ~/.config/nvim ~/.config/nvim.bak
```

```bash
ln -s ~/dev/dev-kit/nvim ~/.config/nvim
```

First launch installs the plugins at the versions in `lazy-lock.json`.
`:checkhealth config` checks the tools it expects.

File icons need the terminal on Comic Mono Nerd Font: run the script for the
machine in [`theme/`](../theme/README.md). To give another file type an icon,
add a line to `lua/plugins/icons.lua`.

## Go

Only `go` itself has to be installed (`brew install go`, or in WSL
[go.dev/doc/install](https://go.dev/doc/install), since apt's is often too old
to build the tools). The first launch after that installs the language server
and formatters.

A script is one file with `package main`; it needs no `go.mod` until it
imports something outside the standard library.

| key | does |
|---|---|
| save (`:w`) | adds and removes imports, then formats |
| `<space>r` | runs this file in a split below; any key closes it when done |
| `<space>R` | runs the whole package, for a program split over several files |
| `grd` / `grr` / `grn` | go to definition / references / rename |
| `<space>th` | shows or hides inferred types and parameter names |

`go install` in a folder with a `go.mod` turns the script into a command.
