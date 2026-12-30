-- Format on save. Python goes through ruff, Go through goimports and gofumpt
-- (installed by lua/plugins/lsp.lua); there is deliberately no stylua
-- entry, so nothing reformats Lua on write.

---@module 'lazy'
---@type LazySpec
return {
  'stevearc/conform.nvim',
  event = { 'BufWritePre' },
  cmd = { 'ConformInfo' },
  keys = {
    {
      '<leader>f',
      function() require('conform').format { async = true, lsp_format = 'fallback' } end,
      mode = '',
      desc = '[F]ormat buffer',
    },
  },
  ---@module 'conform'
  ---@type conform.setupOpts
  opts = {
    notify_on_error = false,
    format_on_save = function(bufnr)
      -- Languages with no well standardised style are left alone.
      local disable_filetypes = { c = true, cpp = true }
      if disable_filetypes[vim.bo[bufnr].filetype] then
        return nil
      else
        return {
          -- goimports searches every installed module for a missing import.
          timeout_ms = vim.bo[bufnr].filetype == 'go' and 3000 or 500,
          lsp_format = 'fallback',
        }
      end
    end,
    formatters_by_ft = {
      python = { 'ruff_format' },
      -- goimports adds and removes imports, then gofumpt formats.
      go = { 'goimports', 'gofumpt' },
    },
  },
}
