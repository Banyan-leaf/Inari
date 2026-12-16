#!/usr/bin/env bash
# Inari · M4 备份脚本（PostgreSQL + Neo4j + .env 快照）
# 文件：system/scripts/backup.sh
# 版本：随 Inari 仓库统一管理
# 依赖：bash, docker compose, pg_dump, neo4j-admin, python3
# 联动：由 backup_cron.sh 或手动调用
# 层级：L4 — 辅助脚本
# 备份输出到 docker/data/backups/<timestamp>/（D 盘，gitignore）。
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

BASE="${BACKUP_ROOT:-$ROOT/docker/data/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
DEST="$BASE/$STAMP"
mkdir -p "$DEST"
chmod 700 "$DEST" 2>/dev/null || true
umask 077

echo "[1/4] PostgreSQL dump"
docker compose exec -T postgres sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-privileges' \
  > "$DEST/postgres.dump"
test -s "$DEST/postgres.dump"

echo "[2/4] .env snapshot"
cp .env "$DEST/env.backup"
chmod 600 "$DEST/env.backup" 2>/dev/null || true

echo "[3/4] Neo4j offline dump (brief maintenance window)"
start_neo4j() {
  docker compose start neo4j >/dev/null 2>&1 || true
}
docker compose stop neo4j >/dev/null
trap start_neo4j EXIT
docker compose run --rm --no-deps neo4j \
  neo4j-admin database dump neo4j \
  --to-path=/backups --overwrite-destination=true
cp "$ROOT/docker/data/neo4j/backups/neo4j.dump" "$DEST/neo4j.dump"
test -s "$DEST/neo4j.dump"
docker compose start neo4j >/dev/null
trap - EXIT

echo "[4/4] checksums and waiting for Neo4j"
python3 - "$DEST" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

dest = Path(sys.argv[1])
lines = []
for name in ("postgres.dump", "neo4j.dump", "env.backup"):
    target = dest / name
    lines.append(f"{sha256(target.read_bytes()).hexdigest()}  {name}")
(dest / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
PY

for _ in $(seq 1 30); do
  status="$(docker inspect inari-neo4j --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || true)"
  [ "$status" = "healthy" ] && break
  sleep 3
done

# Retention: newest 7 backups plus one snapshot per ISO week for 4 weeks.
python3 - "$BASE" <<'PY'
from datetime import datetime
from pathlib import Path
import shutil
import sys

base = Path(sys.argv[1])
dirs = sorted(
    (p for p in base.iterdir() if p.is_dir() and p.name != "restore"),
    key=lambda p: p.name,
    reverse=True,
)
keep = {p.name for p in dirs[:7]}
weeks: list[str] = []
for path in dirs:
    try:
        stamp = datetime.strptime(path.name, "%Y%m%d-%H%M%S")
    except ValueError:
        continue
    iso = stamp.isocalendar()
    week = f"{iso.year}-{iso.week:02d}"
    if week in weeks:
        continue
    weeks.append(week)
    if len(weeks) <= 4:
        keep.add(path.name)
for path in dirs:
    if path.name not in keep:
        shutil.rmtree(path, ignore_errors=True)
PY

echo "Backup complete: $DEST"
