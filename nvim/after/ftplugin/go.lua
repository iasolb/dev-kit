-- Go buffers: tabs that look like indentation, and keys to run the code.

-- gofumpt indents with tabs, so show them as plain space instead of `»`.
vim.bo.expandtab = false
vim.bo.tabstop = 4
vim.bo.shiftwidth = 4
vim.opt_local.listchars = { tab = '  ', trail = '·', nbsp = '␣' }

-- Save, then run in a split below. The split takes input, so a script can
-- prompt; once it has finished, any key closes it.
local function run(target)
  if vim.fn.executable 'go' == 0 then
    vim.notify('go is not on PATH: see nvim/README.md', vim.log.levels.ERROR)
    return
  end
  local file = vim.api.nvim_buf_get_name(0)
  if file == '' then
    vim.notify('Save the file with a name first, then run it', vim.log.levels.WARN)
    return
  end
  vim.cmd.update()
  local cmd = { 'go', 'run', target or vim.fs.basename(file) }
  vim.cmd 'botright 12new'
  vim.fn.jobstart(cmd, { term = true, cwd = vim.fs.dirname(file) })
  vim.cmd.startinsert()
end

vim.keymap.set('n', '<leader>r', function() run() end, { buffer = true, desc = '[R]un this Go file' })
vim.keymap.set('n', '<leader>R', function() run '.' end, { buffer = true, desc = '[R]un the whole Go package' })

-- vim: ts=2 sts=2 sw=2 et
