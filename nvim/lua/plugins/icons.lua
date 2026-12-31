-- File icons nvim-web-devicons does not ship, for the files these repos hold.
-- One table feeds neo-tree, telescope and the statusline.
--
-- To add one: find the glyph at https://www.nerdfonts.com/cheat-sheet, then add
-- `name = { glyph, palette color, 'HighlightName' }`. Names are lowercase; the
-- lookup ignores case. The terminal needs a Nerd Font: see theme/README.md.

-- Colors come from theme/palette.json. This folder is usually a link into
-- dev-kit, so resolve it first; a plain copy falls back to the text color.
local function palette()
  local config = vim.uv.fs_realpath(vim.fn.stdpath 'config') or ''
  local ok, lines = pcall(vim.fn.readfile, vim.fs.dirname(config) .. '/theme/palette.json')
  return ok and vim.json.decode(table.concat(lines, '\n')).terminal or {}
end

local map = { '\u{f034d}', 'green', 'MapData' } -- md-map
local xcode = { '\u{e8e8}', 'blue', 'XcodeProject' } -- dev-xcode
local stata = { '\u{f0c50}', 'brightBlue', 'Stata' } -- md-chart_bell_curve; the Stata logo is unreadable this small
local pickle = { '\u{f120e}', 'yellow', 'Pickle' } -- md-archive_outline
local grid = { '\u{f0c7e}', 'green', 'DataTable' } -- md-file_table
local db = { '\u{f01bc}', 'purple', 'DatabaseFile' } -- md-database
local env = { '\u{f1184}', 'yellow', 'EnvExample' } -- md-file_key
local template = { '\u{f102b}', 'brightBlack', 'TemplateFile' } -- md-file_code_outline
local agent = { '\u{f06a9}', 'brightPurple', 'AgentNotes' } -- md-robot
local git = { '\u{f02a2}', 'red', 'GitMeta' } -- md-git
local workspace = { '\u{f0675}', 'blue', 'Workspace' } -- md-application_cog

local by_extension = {
  -- Maps
  shp = map,
  shx = map,
  dbf = map,
  prj = map,
  cpg = map,
  qpj = map,
  sbn = map,
  sbx = map,
  lyr = map,
  geojson = map,
  pbf = map,

  -- Data
  pkl = pickle,
  pkz = pickle,
  parquet = grid,
  tsv = grid,
  tab = grid,
  accdb = db,
  ['db-shm'] = db,
  ['db-wal'] = db,
  dta = stata,
  ['do'] = stata,
  stpr = stata,
  toon = { '\u{f0169}', 'cyan', 'Toon' }, -- md-code_braces

  -- Music
  mid = { '\u{f067d}', 'purple', 'Midi' }, -- md-piano
  asd = { '\u{f147d}', 'brightBlack', 'AbletonAnalysis' }, -- md-waveform

  -- Xcode and editor projects
  pbxproj = xcode,
  xcworkspacedata = xcode,
  xcuserstate = xcode,
  xcbkptlist = xcode,
  entitlements = xcode,
  plist = { '\u{f0035}', 'white', 'Plist' }, -- md-apple
  iml = workspace,
  ['code-workspace'] = workspace,
  ['jupyterlab-workspace'] = workspace,
  bmpr = { '\u{f0f49}', 'red', 'Wireframe' }, -- md-draw

  -- Everything else
  rtf = { '\u{f0219}', 'blue', 'RichText' }, -- md-file_document
  gpg = { '\u{f0221}', 'yellow', 'Encrypted' }, -- md-file_lock
  map = template,
  template = template,
  example = template,
  ['in'] = template,
  rule = { '\u{f0756}', 'cyan', 'RuleList' }, -- md-format_list_checks
  verdict = { '\u{f029b}', 'purple', 'Verdict' }, -- md-gavel
  timing = { '\u{f051b}', 'cyan', 'Timing' }, -- md-timer_outline
}

local by_filename = {
  ['.env.example'] = env,
  ['.env.sample'] = env,
  ['.env.template'] = env,
  ['.env.local'] = env,
  ['.env-example'] = env,
  ['.env-sample'] = env,
  ['env.example'] = env,

  ['claude.md'] = agent,
  ['agents.md'] = agent,

  ['.gitkeep'] = git,
  gitattributes = git,
  codeowners = { '\u{f0849}', 'red', 'CodeOwners' }, -- md-account_group

  ['.python-version'] = { '\u{e73c}', 'yellow', 'PythonVersion' }, -- dev-python
  crontab = { '\u{f00f0}', 'cyan', 'Crontab' }, -- md-calendar_clock
  caddyfile = { '\u{f048b}', 'green', 'Caddyfile' }, -- md-server
  cname = { '\u{f059f}', 'blue', 'Cname' }, -- md-web
  ['.nojekyll'] = { '\u{f059f}', 'brightBlack', 'NoJekyll' }, -- md-web
}

---@module 'lazy'
---@type LazySpec
return {
  'nvim-tree/nvim-web-devicons',
  enabled = vim.g.have_nerd_font,
  lazy = true,
  opts = function()
    local colors = palette()
    local function build(entries)
      return vim.tbl_map(
        function(e) return { icon = e[1], color = colors[e[2]] or colors.foreground or '#EFE8FA', name = e[3] } end,
        entries
      )
    end
    return {
      override_by_extension = build(by_extension),
      override_by_filename = build(by_filename),
    }
  end,
}
