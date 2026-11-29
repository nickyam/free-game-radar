#!/bin/bash
# Daily free-game fetch, meant to be run by launchd (see launchd/*.plist).
#
# Exit code is always 0 unless the script itself cannot run: a network failure is
# reported through the alert, not through exit status, because launchd would
# otherwise show a scary "job failed" for a source that simply timed out.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1

LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"
STAMP="$(date +%Y-%m-%d)"
LOG="$LOG_DIR/fetch-$STAMP.log"

export PYTHONUNBUFFERED=1
{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') fetch start ==="
  /usr/bin/env python3 fetch_sources.py --alert 2>&1
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') fetch end ==="
  # Player numbers and capsule art. Covers are skipped when already on disk, so
  # this is one SteamSpy call per game — roughly 20s, no writes to games.json.
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') enrich start ==="
  /usr/bin/env python3 enrich.py --quiet 2>&1
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') enrich end (run build.py to publish) ==="
} >>"$LOG"

# Keep the last 30 daily logs; a year of them is noise nobody reads.
ls -1t "$LOG_DIR"/fetch-*.log 2>/dev/null | tail -n +31 | while read -r old; do rm -f "$old"; done

NOTE="$(grep '^ALERT  ' "$LOG" | tail -1 | sed 's/^ALERT  //')"
if [ -z "$NOTE" ]; then
  exit 0
fi

# 1. macOS notification — no credentials needed, survives a reboot.
ESCAPED="$(printf '%s' "$NOTE" | sed 's/\\/\\\\/g; s/"/\\"/g')"
/usr/bin/osascript -e "display notification \"$ESCAPED\" with title \"免费游戏雷达\" subtitle \"有东西等你审\" sound name \"Ping\"" >/dev/null 2>&1 || true

# 2. Optional webhook (Telegram bot, Slack, Feishu, anything that takes text).
#    Set FGR_WEBHOOK in launchd's EnvironmentVariables or in your shell profile.
if [ -n "${FGR_WEBHOOK:-}" ]; then
  /usr/bin/curl -sS -m 15 -X POST -H 'Content-Type: application/json' \
    --data "$(printf '{"text":"免费游戏雷达 · %s"}' "$ESCAPED")" \
    "$FGR_WEBHOOK" >/dev/null 2>&1 || true
fi

exit 0
