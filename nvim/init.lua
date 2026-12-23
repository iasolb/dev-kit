-- Entry point. Leader must be set before lazy.nvim loads anything.

vim.g.mapleader = ' '
vim.g.maplocalleader = ' '
vim.g.have_nerd_font = true

-- Python provider. The old config hardcoded the RELATIVE '.venv/bin/python',
-- which resolves against the current directory and so failed silently whenever
-- neovim started outside a folder holding a .venv. Setting nothing is better
-- than setting a path that does not resolve.
local venv = vim.env.VIRTUAL_ENV
if venv and vim.fn.executable(venv .. '/bin/python') == 1 then
  vim.g.python3_host_prog = venv .. '/bin/python'
else
  local python3 = vim.fn.exepath 'python3'
  if python3 ~= '' then vim.g.python3_host_prog = python3 end
end

require 'config.options'
require 'config.keymaps'
require 'config.autocmds'
require 'config.lazy'

-- vim: ts=2 sts=2 sw=2 et
