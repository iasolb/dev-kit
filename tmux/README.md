# tmux

The tmux config, and the fireplace screensaver it runs.

## Setup, once per machine

1. `~/.tmux.conf` holds one line: `source-file <dev-kit>/tmux/tmux.conf`
2. The machine's settings file sets `FIREPLACE_FPS` to the display's refresh
   rate (see `dotfiles/env.example`); unset means 60.
3. A C compiler (`cc`) is on the PATH: there on a Mac with the command line
   tools; in WSL, `sudo apt install build-essential`.
4. Restart tmux (`tmux kill-server`) so it reads the config.

## The fireplace

- After 60 seconds with no keys, tmux locks the screen and the fireplace
  fills the whole window. Any key puts everything back; that key goes
  nowhere else. Panes keep running underneath.
- If any pane is running something other than a shell, it does not light,
  so a long job keeps the screen live. Commands that should still count as
  idle: `set -g @fireplace-idle-commands "nvim"`.
- `prefix + F` lights it now, running jobs or not.
- `fireplace` runs it by hand. `--seconds 10 --stats` prints the frame rate
  the terminal actually kept up with.

How it stays smooth: the fire is simulated at a fixed rate scaled to the
window height and drawn at `FIREPLACE_FPS` with interpolation in between;
sparks move in real time; only changed cells are re-sent, so a full-width
window costs about 30 to 40 KB a frame. The launcher compiles
`fireplace.c` into `~/.cache/dev-kit/` the first time and after every
change to it.

Tuning the look: the `#define`s at the top of `fireplace.c`; render a test
frame with `fireplace --ppm out.ppm --size 200x50`.

## Without tmux

A plain terminal can light it after 60 idle seconds at the prompt too. Copy
the example for the machine's shell into its startup file and set `FIREPLACE`
to this checkout. Both switch themselves off inside tmux.

- zsh (the Mac): `zshrc.example` into `~/.zshrc`
- bash (WSL on the PC): `bashrc.example` into `~/.bashrc`
