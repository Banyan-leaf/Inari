#!/usr/bin/env bash
# Inari · 备份定时入口（cron/systemd）
# 文件：system/scripts/backup_cron.sh
# 版本：随 Inari 仓库统一管理
# 依赖：bash, flock, backup.sh
# 联动：调用 system/scripts/backup.sh；写入 docker/data/backups/backup-cron.log
# 层级：L4 — 辅助脚本
# 示例 crontab（Asia/Shanghai 每日 03:30）：
#   30 3 * * * /mnt/d/Projects/projects/Inari/system/scripts/backup_cron.sh
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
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
"$SCRIPT_DIR/backup.sh" >> "$LOG" 2>&1
rc=$?
set -e
if [ "$rc" -eq 0 ]; then
  echo "$(date -Is) backup finished rc=0" >> "$LOG"
else
  echo "$(date -Is) backup failed rc=$rc" >> "$LOG"
fi
exit "$rc"
