# scripts/ops — durability for data/polybolt/

The polybolt recorder (`scripts/poc/polyboltrecorder`) writes Chainlink TWAP
and same-source spot prices to `data/polybolt/`. That data cannot be
re-collected. These two scripts keep a verified copy on an independent
volume, and raise an alert when the recorder or its disk looks unhealthy.

Both scripts are **read-only towards the recorder**. They never write,
rename or delete anything under `data/`, and never stop, restart or signal
the recorder process.

| Script | Purpose | Suggested schedule |
|---|---|---|
| `polybolt-backup.sh` | Incremental rsync of `data/polybolt/` to an independent volume, with a sha256 manifest | every 6 hours |
| `polybolt-watch.sh` | Alert if the recorder is gone, data has stopped arriving, or disk is low | every 5 minutes |

## Configuration

The backup target is machine-specific and stays out of git. Create
`scripts/ops/backup.local.env`, which is git-ignored:

```bash
BACKUP_DEST="<EXTERNAL_VOLUME>/polymarket-backup/polybolt"
```

You can also export `BACKUP_DEST` in the environment.

**A destination on the same device as `data/` is refused.** A same-volume
copy is not a backup. This check also catches an unplugged external disk,
because its empty mount-point directory sits on the internal disk.

| Variable | Default | Used by |
|---|---|---|
| `BACKUP_DEST` | (required) | backup |
| `FINAL_QUIET_SEC` | `600` | backup: a past-day file counts as final only after this many seconds without a write |
| `WATCH_MIN_FREE_GB` | `5` | watch: minimum free space on the data volume |
| `WATCH_MAX_AGE_SEC` | `300` | watch: maximum age of the last write to today's `<YYYYMMDD>_ticks.csv` |
| `WATCH_PROC_PATTERN` | `(^\|/)polyboltrecorder( \|$)` | watch: `pgrep -f` regex for the recorder |
| `WATCH_NOTIFY` | `1` | watch: set `0` to log without a macOS notification |

## Backup: how it classifies and verifies files

- **final:** a `YYYYMMDD_*` file from a past UTC day that has not been
  written for `FINAL_QUIET_SEC`. It is hashed at the source and at the
  destination, and the two hashes must match. It is copied with
  `--ignore-times`, so a backup copy corrupted in place with the same size
  and mtime is still replaced.
- **partial:** today's UTC files, a past-day file that is still being
  written, and undated files (`stdout.log`). Each is copied as a snapshot.
  The hash recorded is of the snapshot actually backed up, and the row is
  labelled `partial`, never `final`.

On every run, each final file is checked again at both ends. If the backup
copy has drifted, it is re-copied from the unchanged source and the run
records `repaired`. If a source file changes after it was recorded final,
the good backup is **not** overwritten. The run records `SOURCE_CHANGED`
and exits 2. The script never runs `rsync --delete`.

The script is idempotent. Running it again with nothing new copies nothing
and appends nothing. A lock directory in `$TMPDIR` prevents overlapping
runs.

### Manifest

`<BACKUP_DEST>/manifest.tsv` is append-only and tab-separated:

```
run_utc  status  file  bytes  sha256  data_first_utc  data_last_utc
```

- `status`: `final` | `partial` | `repaired` | `SOURCE_CHANGED` | `DEST_MISMATCH`.
- `data_first_utc` / `data_last_utc`: for `*_ticks.csv`, the first and last
  `recv_ms` value, with a trailing half-written line ignored. For logs, the
  first and last `[ISO]` stamp. For an empty file, `-`.
- A `final` row is written once per (file, sha256). A `partial` row is
  written only when that file's bytes or hash changed since its last
  partial row.

The manifest holds only file names, sizes, hashes and timestamps, never
file contents. Note that `*_events.log` and `stdout.log` contain credential
prefix fragments. The backup copies them unchanged to the private external
volume. Never publish the backup directory.

Exit codes: `0` ok, `1` error (unset or same-volume target, a run already
in progress), `2` integrity alert.

## Watchdog

The watchdog checks three things:

1. a process matching `WATCH_PROC_PATTERN` is alive;
2. today's `data/polybolt/<YYYYMMDD>_ticks.csv` was written within
   `WATCH_MAX_AGE_SEC`. In the first `WATCH_MAX_AGE_SEC` after 00:00 UTC,
   the newest `*_ticks.csv` is checked instead;
3. the data volume has at least `WATCH_MIN_FREE_GB` free.

For each failure it shows a macOS notification (`osascript`), appends one
line to `scripts/ops/watch.log` (git-ignored) and exits 1. **It only
alerts.** Restarting the recorder is a human decision.

## launchd: suggested configuration (NOT loaded)

> These agents have **not** been loaded. Review the paths, then load them
> yourself when you decide to.

Replace `<REPO>` with the absolute repo path. Save the two files to
`~/Library/LaunchAgents/`. Use a per-user LaunchAgent, not a system daemon:
the notification needs your GUI session, and the external volume is
mounted under your home directory.

`~/Library/LaunchAgents/lab.polymarket.polybolt-backup.plist`, every 6 hours:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>lab.polymarket.polybolt-backup</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string><REPO>/scripts/ops/polybolt-backup.sh</string>
  </array>
  <key>StartInterval</key><integer>21600</integer>
  <key>RunAtLoad</key><true/>
  <key>LowPriorityIO</key><true/>
  <key>Nice</key><integer>10</integer>
  <key>StandardOutPath</key><string><REPO>/scripts/ops/backup.launchd.log</string>
  <key>StandardErrorPath</key><string><REPO>/scripts/ops/backup.launchd.log</string>
</dict>
</plist>
```

`~/Library/LaunchAgents/lab.polymarket.polybolt-watch.plist`, every 5 minutes:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>lab.polymarket.polybolt-watch</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string><REPO>/scripts/ops/polybolt-watch.sh</string>
  </array>
  <key>StartInterval</key><integer>300</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string><REPO>/scripts/ops/watch.launchd.log</string>
</dict>
</plist>
```

To load them once you have decided to:

```bash
plutil -lint ~/Library/LaunchAgents/lab.polymarket.polybolt-*.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/lab.polymarket.polybolt-backup.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/lab.polymarket.polybolt-watch.plist
launchctl print gui/$(id -u)/lab.polymarket.polybolt-watch | grep -E 'state|last exit'
# to stop:  launchctl bootout gui/$(id -u)/lab.polymarket.polybolt-watch
```

Notes:

- `StartInterval` does not run while the Mac sleeps; the missed run fires on
  wake. Six-hourly backups therefore protect at most about six hours of
  data. Shorten the interval if that is too much to lose.
- When the external disk is not mounted, the backup fails fast with exit 1
  and writes to `backup.launchd.log`. The watchdog does **not** check backup
  freshness today. One possible addition is an alert when the newest
  manifest row is older than about 7 hours.
- If launchd runs are denied access to the external volume or the repo
  (TCC), grant `/bin/bash` the access it needs under System Settings →
  Privacy & Security.
- While the alert condition lasts, the watchdog notifies every 5 minutes.
  This is intentional: nothing restarts the recorder automatically.

## Measured on 2026-12-03 (Mac mini, USB NTFS volume via macFUSE)

| Run | Copied | Time |
|---|---|---|
| First full backup (6 final + 3 partial files) | ≈206 MB | 16 s, ≈13 MB/s including hashing at both ends |
| Re-run with only today's files grown | 21 MB | 11.5 s, most of it re-verifying the final files' hashes on the USB disk |
| Re-run with nothing new | 0 | ≈2 s |
