# theme

Every look-and-feel setting, in one place: Comic Mono, a plum background,
lavender text, a purple cursor, on both machines and in the Claude app.

| file | what it does |
|---|---|
| `palette.json` | THE palette and font names. Both terminal scripts read it. |
| `fonts/comic-mono-nerd/` | the font both scripts install: Comic Mono plus the Nerd Fonts icons nvim draws |
| `fonts/comic-mono/` | plain Comic Mono (MIT), the source for the one above |
| `fonts/build-nerd.py` | rebuilds it from a newer Nerd Fonts release |
| `terminal-mac.sh` | Mac Terminal: installs the font, applies the palette to the default profile |
| `terminal-windows.ps1` | Windows Terminal: same, plus WSL as the default profile and WSL2 as the default version |
| `claude/` | the `comic-sans` plugin, the Claude desktop app's matching look |
| `vscode.json` | the two font lines to merge into VS Code's user settings |

## Apply it, once per machine

```bash
dev-kit/theme/terminal-mac.sh
```

```powershell
powershell -ExecutionPolicy Bypass -File <dev-kit>\theme\terminal-windows.ps1
```

Icons in nvim showing as boxes means the terminal is still on plain Comic
Mono: run the script again, then open a new window.

The Claude plugin: shared Claude settings enable it on every machine; by hand,

```
/plugin install comic-sans --marketplace iasolb/dev-kit
```

## Changing a color

Edit `palette.json`, rerun the terminal script. The plugin keeps its own copy
of the dark background, text and accent in `claude/hooks/register.ts`, because
an installed plugin is copied without the rest of this folder: change those
three there too.
