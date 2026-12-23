-- Shows pending keybinds, and documents the key chains this config defines.
-- The '<leader>h' group is only non-empty because the gitsigns spec attaches
-- that whole keymap set: see lua/plugins/git.lua.

---@module 'lazy'
---@type LazySpec
return {
  'folke/which-key.nvim',
  event = 'VimEnter',
  ---@module 'which-key'
  ---@type wk.Opts
  ---@diagnostic disable-next-line: missing-fields
  opts = {
    delay = 0,
    icons = { mappings = vim.g.have_nerd_font },

    spec = {
      { '<leader>s', group = '[S]earch',    mode = { 'n', 'v' } },
      { '<leader>t', group = '[T]oggle' },
      { '<leader>u', group = 'Toggle [U]I' },
      { '<leader>h', group = 'Git [H]unk',  mode = { 'n', 'v' } },
      { 'gr',        group = 'LSP Actions', mode = { 'n' } },
    },
  },
}
