# Inari M4 控制台与运维

> [!warning] 历史里程碑文档
> 本页记录 M4 控制台阶段设计。当前六组 Admin routes、领域服务与 repository 结构见 [[current-architecture|Inari 当前生产架构]]。

## 目标

- 在容器内部提供受 Token 保护的轻量 Web 控制台，减少终端操作。
- 提供可重复的 PostgreSQL/Neo4j 备份与恢复演练。
- 将环境检查、记忆评测和回归测试汇总为可查询的验收报告。

## 管理台与 Admin API

- 页面：`GET /admin`（静态资源 `GET /admin/app.js`、`/admin/styles.css`）；宿主机仅回环映射 `http://127.0.0.1:18080/admin`（容器内仍为 8080）
- 鉴权：`Authorization: Bearer <ADMIN_API_TOKEN>`；Token 只从根级 `.env` 读取，不在页面/日志/接口返回中输出。
- 关闭开关：`ADMIN_UI_ENABLED=false` 时不注册管理路由。
- 部署边界：宿主 18080 仅绑定 `127.0.0.1`；远程访问通过 SSH 隧道或带 TLS 的反向代理。

只读接口：

| 接口 | 内容 |
|---|---|
| `GET /admin/api/overview` | 表计数、队列状态、模型与工具运行信息（无密钥） |
| `GET /admin/api/memories` | scope / 用户过滤、是否含失效、limit |
| `GET /admin/api/tools` | 工具清单、风险、权限、启停状态、MCP server 列表 |
| `GET /admin/api/tool-approvals` | 审批列表，可按 status 过滤 |
| `GET /admin/api/tool-audit` | 最近工具调用审计 |
| `GET /admin/api/jobs` | turn_jobs / graph_extract_jobs / graph_outbox 最近记录 |
| `GET /admin/api/usage` | 最近 N 天按 day/stage 汇总的 LLM 用量 |
| `GET /admin/api/admin-audit` | 管理操作审计 |
| `GET /admin/api/config` | 当前非敏感配置与 prompt 摘要 |
| `GET /admin/api/config-versions` | 配置快照列表 |
| `GET /admin/api/evaluation` | 记忆评测报告与 M4 验收报告 |

写操作：

| 接口 | 行为 |
|---|---|
| `POST /admin/api/memories/deactivate` | 软删除指定 scope 下的记忆并触发图谱 outbox |
| `POST /admin/api/memories/reindex` | 按当前 embedding 模型重建缺失/过期向量（支持 scope、dry_run、force、limit） |
| `POST /admin/api/tools/toggle` | 修改工具启停状态并持久化到 `tool_settings` |
| `POST /admin/api/tool-approvals/approve` | 批准审批、自动续跑原始请求并尝试通过 OneBot 投递 |
| `POST /admin/api/tool-approvals/deny` | 拒绝审批 |
| `POST /admin/api/config/snapshot` | 保存一份当前非敏感配置快照 |
| `GET /admin/api/config/diff?id=` | 比较快照与当前配置 |
| `POST /admin/api/config/rollback` | 回滚快照中的工具开关与策略 |
| `GET /admin/api/mcp/servers` | MCP server 列表（密钥脱敏） |
| `POST /admin/api/mcp/servers` | 新增或更新数据库 MCP server 并刷新工具 |
| `POST /admin/api/mcp/servers/toggle` | 启停数据库 MCP server 并重载 |
| `POST /admin/api/mcp/servers/delete` | 删除数据库 MCP server 并卸下工具 |
| `POST /admin/api/mcp/refresh` | 关闭现有外部客户端并重新发现全部 MCP server |
| `GET /admin/api/graph/pending` | 列出低置信度待审核图关系 |
| `POST /admin/api/graph/review` | 批准/拒绝图关系并排队重投影 |
| `GET/POST /admin/api/tool-policies` | 列出/保存 scope 级工具策略 |
| `POST /admin/api/tool-policies/delete` | 删除工具策略 |

每次写操作写入 `admin_audit_logs`，包括 actor=`web-admin`、动作、目标与结果；approve/deny 的底层工具审计仍写入 `tool_audit_logs`。

## 数据模型（迁移 0012/0013）

- `admin_audit_logs`：actor、action、target、status、detail JSONB、created_at。
- `tool_settings`：tool_name 主键、enabled、updated_by、updated_at；启动时由运行时加载并应用到 `McpManager`。
- `config_snapshots`：version_hash、payload JSONB、created_by、created_at；payload 包含脱敏 MCP 配置、环境来源 MCP 版本 `mcp_env_servers`、数据库 MCP server 配置、工具开关与策略，不包含原始密钥。
- `tool_approvals.confirmation_code`（迁移 0019）：危险工具审批的一次性 6 位确认码。
- 数据库 MCP 配置加密：迁移 `0018_pgcrypto` 启用 pgcrypto；`mcp_servers.config` 以 `{"enc":"<base64>"}` 存储，运行时用 `MCP_SECRET_KEY` 解密。
- `mcp_servers`（迁移 0014）：name 主键、config JSONB、enabled、updated_by、updated_at；config 保存完整 server 配置，其中 env/headers 可能含密钥，API 只返回键名与脱敏 URL。
- `mcp_server_status` / `mcp_tools`（迁移 0015）：服务健康状态与工具 schema 缓存。
- `tool_policies`（迁移 0016）：global/group/private/user 工具策略、deny 优先、强制审批与限流。
- `graph_relations`（迁移 0017）：新增 review_status/reviewed_by/reviewed_at，低置信度关系进入 pending 审核队列。

工具开关支持在运行时隐藏不可用工具并在执行入口再次拒绝；重启后由 `tool_settings` 恢复。

## 备份与恢复

- 备份脚本：`system/scripts/backup.sh`
  - PostgreSQL：`pg_dump -Fc --no-owner --no-privileges`
  - Neo4j：停止 Neo4j 容器后执行 `neo4j-admin database dump neo4j`，再启动并等待 healthy
  - 环境：复制 `.env` 为 `env.backup`（含密钥，必须限制访问）
  - 产物：`docker/data/backups/<timestamp>/`，含 `postgres.dump`、`neo4j.dump`、`env.backup`、`SHA256SUMS`
  - 轮转：保留最新 7 份 + 4 个 ISO 周快照
- 恢复脚本：`system/scripts/restore.sh`
  - `--drill`：PostgreSQL 恢复到临时库并核对 `schema_migrations`；Neo4j 先 load 到临时卷，再启动临时实例并执行查询；结束后清理临时库/容器/卷。
  - `--yes`：需要 `RESTORE_CONFIRM=YES`；停止 astrbot 与 Neo4j，恢复数据库，再启动服务。不会自动覆盖当前 `.env`。

## 结构化日志

- 启动时 `configure_event_logging()` 配置 `/shared/inari-events.jsonl`（可由 `EVENT_LOG_PATH` 覆盖），JSON Lines + 10MB 轮转，保留 5 个归档。
- ChatService 产生 `chat.start / chat.retrieval / chat.llm / chat.persisted / chat.enqueued`，ToolManager 产生 `tool.call`，ExternalMcpTool 产生 `mcp.call`，记忆抽取产生 `memory.extract`；所有事件携带 `request_id`。
- 日志字段自动脱敏 `password/token/secret/api_key/authorization/cookie` 等键；`prompt_tokens/completion_tokens/total_tokens` 等指标保留。

- 框架 JSON 日志另写入 `/shared/inari-framework.jsonl`（`FRAMEWORK_LOG_PATH`），每条 JSON 含 logger/level/message/source_* 与当前 request_id。

## 验收评测

`system/scripts/eval_m4.py`：

- PostgreSQL：迁移列表、必需表、HNSW 索引、`pg_stat_statements` 及行数。
- Neo4j：连接、APOC 版本、必需 scope/唯一索引、约束。
- 可选 `--run-tests`：先确保独立 `inari_test` 数据库，再运行 unit 与 integration 测试。
- 读取 `/shared/memory_eval_report.json` 的质量/token 摘要。
- 默认输出 `/shared/m4_acceptance_report.json`，管理台“评测”页通过 `/admin/api/evaluation` 展示。

## 当前边界

- MCP server 支持控制台数据库 CRUD/启停/刷新；`.env` 中的 server 仍为只读来源。当前已接入 Composio/SEEDGAR/Context7（环境来源），后台 worker 会按 `MCP_RECONNECT_INTERVAL_SECONDS` 自动重连失败/熔断 server。
- 数据库 MCP server 的敏感 env/headers 只接受 `env:VARIABLE` 引用；真实外部 MCP 密钥目前只放在根级 `.env`。API 与配置快照已脱敏，数据库访问权限仍需保护。
- 配置快照支持 diff 与回滚，回滚范围包含数据库工具开关、工具策略、数据库 MCP server 配置；环境来源 MCP、模型、提示词不随快照回滚。数据库 MCP server 的 URL 不允许携带凭据或查询参数，敏感 env/header 必须使用 `env:VARIABLE`。
- 备份入口 `system/scripts/backup.sh` 为手动执行；`system/scripts/backup_cron.sh` 提供互斥锁与日志，适合加入 crontab/systemd timer（仓库不自动修改宿主机调度器）。
- 生产恢复脚本已提供，但自动化验收只执行 `--drill`；生产 `--yes` 需要维护窗口。
- 当前 MCP 工具已支持策略、健康状态、缓存、重试、熔断与后台自动重连。


## 阶段 1–6 架构收口（2026-12-16）

- 清理未使用的占位目录与 `.gitkeep`。
- 管理台：`ports/admin.py` + `units/AdminUnit/service.py`；HTTP 适配器通过服务提供者调用。
- MCP：连接、重连、健康、发现、配置与快照统一在 `units/McpUnit/service.py`；runtime 不再保留 MCP 实现。
- 权限/审计：`units/PermissionUnit/service.py`、`units/AuditUnit/service.py` 接入 `ToolUnit/manager.py`。
- 工具循环：`core/tool_calling/runner.py`；ChatUnit 保留薄委托。
- 发送：`ports/messaging.py` + `adapters/driven/messaging/onebot.py`。
- runtime 从约 1437 行降至约 440 行；新增架构守卫测试。
