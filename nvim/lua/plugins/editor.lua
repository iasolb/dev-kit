-- Small editing plugins that need no configuration of their own.

---@module 'lazy'
---@type LazySpec
return {
  -- Match the indentation a file already uses.
  { 'NMAC427/guess-indent.nvim', opts = {} },

  -- Highlight TODO, FIXME and friends in comments.
  {
    'folke/todo-comments.nvim',
    event = 'VimEnter',
    dependencies = { 'nvim-lua/plenary.nvim' },
    ---@module 'todo-comments'
    ---@type TodoOptions
    ---@diagnostic disable-next-line: missing-fields
    opts = { signs = false },
  },

  -- Indentation guides, including on blank lines. See `:help ibl`.
  {
    'lukas-reineke/indent-blankline.nvim',
    main = 'ibl',
    ---@module 'ibl'
    ---@type ibl.config
    opts = {},
  },

  -- mini.ai textobjects (va), yinq, ci'), mini.surround (saiw), sd', sr)')
  -- and a statusline.
  {
    'nvim-mini/mini.nvim',
    config = function()
      require('mini.ai').setup { n_lines = 500 }
      require('mini.surround').setup()

      local statusline = require 'mini.statusline'
      statusline.setup { use_icons = vim.g.have_nerd_font }

      ---@diagnostic disable-next-line: duplicate-set-field
      statusline.section_location = function() return '%2l:%-2v' end
    end,
  },
}
