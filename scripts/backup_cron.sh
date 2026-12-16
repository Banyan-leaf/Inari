#!/usr/bin/env bash
# Cron/systemd entry point for Inari backups.
# Example crontab (daily 03:30 Asia/Shanghai):
#   30 3 * * * /mnt/d/Projects/projects/Inari/scripts/backup_cron.sh
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
LOG_DIR="$ROOT/docker/data/backups"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/backup-cron.log"
LOCK="$LOG_DIR/.backup.lock"

exec 9>"$LOCK"
if command -v flock >/dev/null 2>&1; then
  if ! flock -n 9; then
    echo "$(date -Is) backup skipped: another backup is running" >> "$LOG"
    exit 0
  fi
fi

echo "$(date -Is) backup starting" >> "$LOG"
set +e
./scripts/backup.sh >> "$LOG" 2>&1
rc=$?
set -e
if [ "$rc" -eq 0 ]; then
  echo "$(date -Is) backup finished rc=0" >> "$LOG"
else
  echo "$(date -Is) backup failed rc=$rc" >> "$LOG"
fi
exit "$rc"
