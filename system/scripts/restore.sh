#!/usr/bin/env bash
# Inari · M4 恢复脚本（PostgreSQL + Neo4j）
# 文件：system/scripts/restore.sh
# 版本：随 Inari 仓库统一管理
# 依赖：bash, docker compose, pg_restore, neo4j-admin, cypher-shell
# 联动：被 README/运维文档引用；--drill 使用临时 PG 库与临时 Neo4j volume
# 层级：L4 — 辅助脚本
#   system/scripts/restore.sh <backup_dir> --drill     # 安全演练：临时 PG DB + 临时 Neo4j volume
#   system/scripts/restore.sh <backup_dir> --yes       # 破坏性恢复：覆盖运行中的生产数据库
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <backup_dir> --drill | --yes" >&2
  exit 2
fi
BACKUP_DIR="$(cd -- "$1" && pwd)"
MODE="$2"
if [ "$MODE" != "--drill" ] && [ "$MODE" != "--yes" ]; then
  echo "Unknown mode: $MODE" >&2
  exit 2
fi
for f in postgres.dump neo4j.dump; do
  test -s "$BACKUP_DIR/$f" || { echo "Missing backup file: $BACKUP_DIR/$f" >&2; exit 1; }
done

if [ -f "$BACKUP_DIR/SHA256SUMS" ]; then
  (cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS)
fi

if [ "$MODE" = "--drill" ]; then
  echo "[drill] PostgreSQL restore to temporary database"
  TEMP_DB="inari_restore_drill_$$"
  cleanup_pg() {
    docker compose exec -T -e TEMP_DB="$TEMP_DB" postgres sh -c \
      'dropdb -U "$POSTGRES_USER" --if-exists --force "$TEMP_DB"' \
      >/dev/null 2>&1 || true
  }
  trap cleanup_pg EXIT
  docker compose exec -T -e TEMP_DB="$TEMP_DB" postgres sh -c \
    'dropdb -U "$POSTGRES_USER" --if-exists --force "$TEMP_DB" && createdb -U "$POSTGRES_USER" "$TEMP_DB"'
  docker compose exec -T -e TEMP_DB="$TEMP_DB" postgres sh -c \
    'pg_restore -U "$POSTGRES_USER" -d "$TEMP_DB" --no-owner --no-privileges --clean --if-exists' \
    < "$BACKUP_DIR/postgres.dump"
  MIGRATION_COUNT="$(docker compose exec -T -e TEMP_DB="$TEMP_DB" postgres sh -c \
    'psql -U "$POSTGRES_USER" -d "$TEMP_DB" -At -c "SELECT count(*) FROM schema_migrations;"')"
  echo "[drill] PG restored; schema_migrations=$MIGRATION_COUNT"
  cleanup_pg
  trap - EXIT

  echo "[drill] Neo4j restore to temporary volume"
  NAME="inari-neo4j-restore-drill-$$"
  VOL="inari_neo4j_restore_drill_$$"
  NEO4J_STAGE="$ROOT/docker/data/neo4j/backups/restore-drill-$$"
  NEO4J_OUT="$ROOT/logs/restore-drill-neo4j.out"
  cleanup_neo4j() {
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    docker volume rm -f "$VOL" >/dev/null 2>&1 || true
    rm -rf "$NEO4J_STAGE"
  }
  trap cleanup_neo4j EXIT
  mkdir -p "$NEO4J_STAGE"
  cp "$BACKUP_DIR/neo4j.dump" "$NEO4J_STAGE/neo4j.dump"
  docker volume create "$VOL" >/dev/null
  docker run --rm \
    -v "$VOL:/data" \
    -v "$NEO4J_STAGE:/backups:ro" \
    inari-neo4j:local \
    neo4j-admin database load neo4j --from-path=/backups --overwrite-destination=true
  docker run -d --name "$NAME" --network qqbot \
    -e NEO4J_AUTH=none \
    -e NEO4J_server_memory_heap_max__size=256m \
    -v "$VOL:/data" \
    inari-neo4j:local >/dev/null
  NEO4J_OK=0
  for _ in $(seq 1 40); do
    if docker exec "$NAME" cypher-shell "MATCH (n) RETURN count(n);" >"$NEO4J_OUT" 2>/dev/null; then
      NEO4J_OK=1
      break
    fi
    if docker exec "$NAME" cypher-shell -u neo4j -p "" "MATCH (n) RETURN count(n);" >"$NEO4J_OUT" 2>/dev/null; then
      NEO4J_OK=1
      break
    fi
    sleep 3
  done
  if [ "$NEO4J_OK" -ne 1 ]; then
    docker logs "$NAME" 2>&1 | tail -40 >&2 || true
    echo "[drill] Neo4j restore failed to start" >&2
    exit 1
  fi
  echo "[drill] Neo4j restored: $(tail -1 "$NEO4J_OUT")"
  cleanup_neo4j
  trap - EXIT
  echo "[drill] OK"
  exit 0
fi

echo "WARNING: production restore will stop nonebot and overwrite PostgreSQL/Neo4j data."
echo "Confirm with: $0 $BACKUP_DIR --yes"
if [ "${RESTORE_CONFIRM:-}" != "YES" ]; then
  echo "Set RESTORE_CONFIRM=YES to run the destructive production restore." >&2
  exit 3
fi

docker compose stop nonebot
docker compose stop neo4j
start_services() {
  docker compose start neo4j nonebot >/dev/null 2>&1 || true
}
trap start_services EXIT

docker compose exec -T postgres sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges' \
  < "$BACKUP_DIR/postgres.dump"

RESTORE_DIR="$ROOT/docker/data/neo4j/backups/restore"
rm -rf "$RESTORE_DIR"
mkdir -p "$RESTORE_DIR"
cp "$BACKUP_DIR/neo4j.dump" "$RESTORE_DIR/neo4j.dump"
docker compose run --rm --no-deps neo4j \
  neo4j-admin database load neo4j --from-path=/backups/restore --overwrite-destination=true

docker compose start neo4j >/dev/null
trap - EXIT
docker compose start nonebot >/dev/null
echo "Restore complete. .env was not overwritten; use $BACKUP_DIR/env.backup manually if needed."
