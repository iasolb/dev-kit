-- Linting. markdownlint is installed by lua/plugins/lsp.lua's ensure_installed
-- list; without that this whole spec is a no-op, which is what it was.

---@module 'lazy'
---@type LazySpec
return {
  'mfussenegger/nvim-lint',
  event = { 'BufReadPre', 'BufNewFile' },
  config = function()
    local lint = require 'lint'
    lint.linters_by_ft = {
      markdown = { 'markdownlint' },
    }

    local lint_augroup = vim.api.nvim_create_augroup('lint', { clear = true })
    vim.api.nvim_create_autocmd({ 'BufEnter', 'BufWritePost', 'InsertLeave' }, {
      group = lint_augroup,
      callback = function()
        -- Only lint buffers that can be modified, so LSP hover popups (which
        -- are markdown) do not get linted.
        if vim.bo.modifiable then lint.try_lint() end
      end,
    })
  end,
}
