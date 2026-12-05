<p align="center"><img src="assets/icon.svg" width="128" alt="herdr-live-sessions icon"></p>

<h1 align="center">herdr-live-sessions</h1>

**Every busy agent session, one click away.**

<p align="center"><img src="assets/demo-v0.6.gif" alt="The LIVE workspace: a list of busy and waiting agent sessions on the left, a live view of the selected one on the right; pressing the go-to-tab button switches to that session's workspace and tab"></p>

You run many AI agent sessions (Claude Code, Codex, Muse…) across Herdr workspaces. This
[Herdr](https://herdr.dev) plugin adds a workspace labelled `LIVE` that shows
which of them are working right now and lets you watch any one of them without
leaving it:

- **Left pane (~35 %):** first the sessions **waiting for you** (marked `?`),
  then the agent panes whose screen changed in the last few minutes, newest
  first, across all workspaces. Each session is a card: the agent (Claude,
  Codex, Muse, Gemini… in its own colour), the workspace and tab, the time since the
  last change, and the title on the second line. Click a card to show it.
- **Right pane (~65 %):** a live, read-only view of the selected pane, refreshed
  twice a second. The `[ go to tab ]` button on the second row of its top bar switches Herdr to
  that session's workspace and tab.

It only reads other panes (`herdr pane list`, `herdr pane read`); it never sends
input to, resizes or moves them, and it changes focus only when you ask it to.
Python 3.11+ standard library only.

## Keys

| Where       | Key / mouse              | Action                                      |
|-------------|--------------------------|---------------------------------------------|
| List        | click, `↑` `↓` + `Enter` | Show the session in the viewer              |
| List        | `g`                      | Go to the highlighted session's tab         |
| Viewer      | click `[ go to tab ]`, `g` | Go to the shown session's tab             |
| Both        | `q`                      | Quit that pane (`open` starts it again)     |

Going to a session runs `herdr workspace focus` and then `herdr tab focus`.
Herdr has no command to focus one particular pane, so in a tab with several
panes the one that was focused there last stays focused.

## Install

From GitHub (recommended):

```sh
herdr plugin install orkono/herdr-live-sessions
```

Herdr clones the repository, shows a preview and registers the plugin. Update it
later with `herdr plugin update orkono.herdr-live-sessions` (Herdr 0.9.5 and
newer; on older versions run `herdr plugin uninstall orkono.herdr-live-sessions`
and install again).

For development, link a local clone instead. `link` does not copy anything:
Herdr runs the code straight from that directory, so edits take effect on the
next start, and the directory must stay where it is.

```sh
git clone https://github.com/orkono/herdr-live-sessions.git
herdr plugin link ./herdr-live-sessions
```

Use one or the other, not both: they register the same plugin id.

Requirements: Herdr 0.9.1 or newer, Python 3.11 or newer, macOS or Linux.

The `[[startup]]` command creates the `LIVE` workspace the next time Herdr
starts. To create it right away, run the action:

```sh
herdr plugin action invoke open --plugin orkono.herdr-live-sessions
```

`LIVE: open active sessions` (`open`) creates the workspace if needed and
switches to it. Startup is idempotent: if `LIVE` exists it is reused, a missing
split is recreated, and only list/viewer processes that are not running are
restarted.

## Waiting for you

A session counts as waiting while its screen shows a choice dialog: an
`AskUserQuestion` prompt, a permission prompt or a usage-limit choice. These end
in a numbered option under the `❯` cursor and an `Enter to select` /
`Esc to cancel` footer; only the bottom 12 lines of the screen are checked, so
the same words quoted in a conversation do not count. Waiting sessions stay at
the top of the list until the dialog is answered, however long that takes.
Panes that Herdr itself reports as `blocked` count as waiting too.

The dialog is read from the screen because Herdr cannot classify Claude Code
panes that run inside an inner pty such as `atuin pty-proxy`: it only sees the
wrapper process.

## Configuration

Optional `config.toml` in the plugin config directory
(`herdr plugin config-dir orkono.herdr-live-sessions`):

| Key               | Default                | Meaning                                         |
|-------------------|------------------------|-------------------------------------------------|
| `scan_interval`   | `2.0`                  | Seconds between scans of all agent panes        |
| `active_window`   | `180`                  | Seconds since the last screen change to count as active |
| `viewer_interval` | `0.5`                  | Seconds between viewer redraws                  |
| `agents`          | `[]` (all)             | Agent kinds to watch, e.g. `["claude", "muse"]`; empty watches every kind Herdr recognises |

## How it works

`run.py` dispatches `list`, `viewer` and `startup [--focus]`. Herdr runs plugin
commands from the plugin directory, so the manifest uses `run.py` relative;
`run.py` also adds its own directory to `sys.path`, so it works from any cwd.

The two LIVE panes are ordinary Herdr panes started with `herdr pane run`
(absolute `python3` and `run.py` paths). Pane shells do not inherit the plugin
environment, so startup passes `HERDR_PLUGIN_STATE_DIR`,
`HERDR_PLUGIN_CONFIG_DIR` and `HERDR_BIN_PATH` explicitly via `env`.

State lives in `HERDR_PLUGIN_STATE_DIR`:

- `selected` — the selected pane id (written atomically by the list pane)
- `live_workspace`, `live_panes.json` — LIVE's own workspace and pane ids,
  excluded from the list
- `list.pid.json`, `viewer.pid.json` — pid and pane of each running role

The agent on each card comes from the pane's process tree: the plugin asks
Herdr for the pane's shell pid once (`herdr pane process-info`) and finds the
first known agent executable below it in one `ps` listing per scan. Herdr's own
label is only a fallback, because it can be stale (a pane that ran Codex and now
runs Claude keeps the Codex session) and misses agents behind an inner pty such
as `atuin pty-proxy`, which this way are listed too.

Whether a LIVE pane is already running its role is decided by `herdr pane
process-info`; when the shell runs inside an inner pty (for example
`atuin pty-proxy`) that only shows the wrapper, so the pid files are checked
against `ps` as a fallback.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The demo GIF is drawn by the plugin's own rendering code with made-up sessions:

```sh
python3 scripts/make_demo.py /tmp/demo.cast
agg --font-size 16 --last-frame-duration 3 /tmp/demo.cast assets/demo-v0.6.gif
```
