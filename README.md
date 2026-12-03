# herdr-live

A [Herdr](https://herdr.dev) plugin that adds a workspace labelled `LIVE`:

- **Left pane (~35 %):** the claude/codex panes whose screen changed in the last
  few minutes, newest first, across all workspaces. Click a row (or use the
  arrow keys and Enter) to select it.
- **Right pane (~65 %):** a live, read-only view of the selected pane, refreshed
  twice a second.

It only reads other panes (`herdr pane list`, `herdr pane read`); it never sends
input to, focuses, resizes or moves them. Python 3.11+ standard library only.

## Install

```sh
herdr plugin link ~/Development/herdr-live
```

The `[[startup]]` command creates the `LIVE` workspace the next time Herdr
starts. To create it right away, run the action:

```sh
herdr plugin action invoke open --plugin orkono.herdr-live
```

`LIVE: open active sessions` (`open`) creates the workspace if needed and
switches to it. Startup is idempotent: if `LIVE` exists it is reused, a missing
split is recreated, and only list/viewer processes that are not running are
restarted.

## Configuration

Optional `config.toml` in the plugin config directory
(`herdr plugin config-dir orkono.herdr-live`):

| Key               | Default                | Meaning                                         |
|-------------------|------------------------|-------------------------------------------------|
| `scan_interval`   | `2.0`                  | Seconds between scans of all agent panes        |
| `active_window`   | `180`                  | Seconds since the last screen change to count as active |
| `viewer_interval` | `0.5`                  | Seconds between viewer redraws                  |
| `agents`          | `["claude", "codex"]`  | Agent kinds to watch                            |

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

Whether a LIVE pane is already running its role is decided by `herdr pane
process-info`; when the shell runs inside an inner pty (for example
`atuin pty-proxy`) that only shows the wrapper, so the pid files are checked
against `ps` as a fallback.

## Tests

```sh
python3 -m unittest discover -s tests -v
```
