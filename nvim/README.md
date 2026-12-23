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
`:checkhealth ian.nvim` checks the tools it expects.
