# Inari M2 图记忆架构

> [!warning] 历史里程碑文档
> 本页记录 M2 图谱阶段设计。当前 Graph query/write/job/outbox repository 与投影链路见 [[current-architecture|Inari 当前生产架构]]。

## 目标

- 从长期记忆抽取实体与关系，形成可查询的 1–2 跳知识图谱。
- PostgreSQL 为真相源，Neo4j 为可重建投影，通过 outbox 异步同步。
- group/private scope 隔离；别名合并；低置信度不活跃；失败可重试/恢复。

## PG 数据模型（迁移 0006）

- `graph_entities`：
  - `scope_type/scope_id`、`entity_type`、`name`、`normalized_key`、`aliases`、`alias_keys`、`properties`、`confidence`、`is_active`。
  - 唯一键 `(scope_type, scope_id, entity_type, normalized_key)`；`alias_keys` GIN 索引。
- `memory_entities`：记忆与实体的证据关联（memory_id + entity_id + confidence）。
- `graph_relations`：
  - source/target entity、`relation_type`、`confidence`、`source_memory_id`（兼容字段）、`is_active`、有效期。
  - 唯一键 `(scope_type, scope_id, source_entity_id, target_entity_id, relation_type)`。
- `graph_relation_evidence`：
  - `(relation_id, memory_id)` 唯一，保存每条记忆对关系的证据强度与 `is_active`。
  - 关系是否活跃由“是否存在有效证据 + 证据对应记忆仍 active”聚合决定；单条记忆失效不会误删仍被其他记忆支撑的关系。
- `graph_outbox`：
  - 每条 memory 至多一条（`memory_id` 唯一），`pending/processing/done/failed`、attempts、max_attempts、next_retry_at、last_error。
- `graph_extract_jobs`：
  - 图抽取独立队列，每条 memory 一条，`pending/processing/done/failed`、user_id、request_id、attempts、max_attempts。

## 抽取与过滤

- 记忆抽取成功后，回合任务只把目标记忆入队 `graph_extract_jobs`，不等待图模型；图抽取 worker 从队列领取后调用 `GraphExtractor`（utility 模型，JSON 模式）生成实体/关系。
- 实体类型：Person、Group、Topic、Project、Event。
- 关系类型：PREFERS、OWNS、LIVES_IN、WORKS_AS、MEMBER_OF、PART_OF、RELATES_TO、CAUSED、KNOWS、LOCATED_IN。
- 当前用户固定映射为 `Person`，规范名 `用户<QQ>`，属性 `user_id`，禁用别名合并到其他用户。
- 其他实体按 scope + type + 归一化名称/别名合并；名称归一化：NFKC + 小写 + 去空白/标点。
- 关系置信度低于 `GRAPH_MIN_RELATION_CONFIDENCE` 时写入但不活跃。
- 图抽取失败由 `graph_extract_jobs` 独立指数退避重试，不影响已落库记忆；成功后 PG 实体/关系/证据写入与 outbox 入队在同一个 PG 事务。

## 同步 Worker

- 运行期 worker 循环同时处理 `turn_jobs`、`graph_extract_jobs` 与 `graph_outbox`；三者互不阻塞重试。
- `GraphService.run_pending_outbox`：
  1. 领取 outbox（FOR UPDATE SKIP LOCKED）。
  2. 读取 memory 活跃状态、活跃实体、由该 memory 产生的活跃关系。
  3. 调用 `Neo4jGraphStore.sync_memory` 幂等重建/删除投影。
  4. 标记 done；异常按指数退避，达到 max_attempts 置 failed。
- 启动时把遗留 `processing`（outbox 与图抽取任务）复位为 pending；`retry_failed_graph_sync.py` 重置两类 failed。
- 记忆 supersede / deactivate / forget 在同一事务中按证据重算关系活跃度并写 outbox。
- 运行期对 Neo4j 做连接健康检查（`GRAPH_RECONNECT_INTERVAL_SECONDS`）；断线时暂停图投影，恢复后自动 re-ensure schema 并重排 failed outbox。

## Neo4j 投影

- 节点：`:Entity {id, scope, scope_type, scope_id, name, entity_type, aliases, confidence, user_id?}`、`:Memory {id, scope, is_active}`。
- 关系：`:ABOUT`（Memory→Entity）、`:REL {id, type/relation_type, confidence, source_memory_id, scope}`。
- 约束/索引：Entity.id、Memory.id 唯一；`(scope,name)`、`(scope,entity_type)`、`user_id`、`scope` 索引。
- 同步按 memory 重建：删除旧 Memory/ABOUT；按证据状态对每条关联关系执行 merge（活跃）或 delete（失效），不再按单一 `source_memory_id` 整批删除。
- 运行期 `ensure_schema` 幂等创建；`system/sql/neo4j/0002_scope_indexes.cypher` 可供手工初始化。

## 检索与注入

- 检索种子：当前 `user_id` 的 Person 实体 + 关键词/别名命中的实体。
- 从种子沿 `:REL` 遍历 1–2 跳（`GRAPH_MAX_HOPS`），最多返回 `GRAPH_MAX_EDGES`（默认 15）条边。
- `GraphContextBuilder` 输出 `<graph_data note="...">`，名称去除尖括号/换行并截断，防止边界注入。
- 图查询默认 3 秒超时；任何检索错误降级为无图记忆检索，不影响主回复。

## 运维命令

```bash
python /app/system/scripts/backfill_graph.py --dry-run
python /app/system/scripts/backfill_graph.py --batch-size 5
python /app/system/scripts/retry_failed_graph_sync.py
python /app/system/scripts/rebuild_graph_projection.py --dry-run
python /app/system/scripts/rebuild_graph_projection.py [--scope-type private --scope-id 123]
python /app/system/scripts/rebuild_graph_projection.py --re-extract
```

- `backfill_graph.py` 为没有 `graph_outbox` 的活跃记忆入队图抽取任务并 drain（按精确 subject_user_id 分组，支持 NULL）。
- `rebuild_graph_projection.py` 清空目标 scope 的 Neo4j 投影并重置 outbox；`--re-extract` 同时清空 PG 图数据并为所有活跃记忆重新抽取。
- 集成测试使用独立 `inari_test` 数据库与唯一 Neo4j scope，避免生产 worker 抢占任务。

## M4 补充：低置信度审核

- 低于 `GRAPH_MIN_RELATION_CONFIDENCE` 的关系写入 `graph_relations.review_status=pending` 且 `is_active=false`。
- 管理员在 `/admin` 的“图谱”页批准后，证据激活、关系激活、related memory 重新排入 `graph_outbox` 并同步 Neo4j；拒绝后保持未激活。
