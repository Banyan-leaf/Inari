# 2026-12-16 — 启用 PostgreSQL 与 Neo4j 插件

## PostgreSQL

- Compose 为 postgres 增加启动参数：`shared_preload_libraries=pg_stat_statements`、`pg_stat_statements.track=all`。
- 新增迁移 `0011_pg_stat_statements.sql` 创建 `pg_stat_statements` 扩展。
- 当前镜像已内置该扩展，无需额外下载。

## Neo4j

- 新增 `docker/neo4j/Dockerfile`：基于 `neo4j:5.26`，将 labs 自带 `apoc-5.26.30-core.jar` 复制到 `plugins` 并修正属主。
- Compose 的 neo4j 服务改为构建 `inari-neo4j:local`。
- 当前未安装 GDS、pg_cron、pg_partman 等后续评估插件。

## 验证

- PostgreSQL `shared_preload_libraries` 与 `pg_stat_statements` 视图可查询。
- Neo4j `apoc.version()` 可调用。
- 迁移应用到 `0011_pg_stat_statements`，Bot 重连正常。
