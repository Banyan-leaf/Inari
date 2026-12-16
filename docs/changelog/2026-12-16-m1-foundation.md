# 2026-12-16 — M1 记忆检索底座

## 新增

- PG 迁移 `0002_memory.sql`：`messages`、`memories`、`conversation_summaries`、`retrieval_logs`，启用 `pg_trgm`。
- 迁移执行器 `system/scripts/migrate.py`，带 SHA256 校验的 `schema_migrations`。
- Compose 一次性 `migrate` 服务，NoneBot 等待迁移成功后启动。
- `ports/memory.py`、`ports/embedding.py`。
- asyncpg 仓储 `PostgresMemoryStore`，所有查询带 scope。
- `MemoryScope`、`HybridMemoryRetriever`、jieba 关键词提取与 RRF 融合。
- `MemoryContextBuilder`，带数据/指令边界与字符/token 预算。
- `MemorySettings` 与 `MEMORY_*` 配置。
- 单元测试 `test_memory_retrieval.py`、PostgreSQL 集成测试 `test_memory_postgres.py`。

## 验证

- 迁移：`0001_init`、`0002_memory` 已应用；PG 存在 vector 0.8.7、pg_trgm 1.6 与 5 张目标表。
- 单元测试 11 项通过。
- PostgreSQL 集成测试通过：消息最近窗口、向量/关键词检索、RRF、scope 隔离、摘要 upsert、检索日志、软停用。
- 重建 NoneBot 后真实 Bot `2160934055` 自动重连。

## 未完成

- 在线 LLM 与 Embedding 提供方/模型/Key 尚未确定。
- 真实对话、自动抽取、指代改写、滚动摘要与 token 预算日志尚未接入聊天链路。
