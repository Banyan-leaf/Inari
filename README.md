# Inari

QQ 群聊/私聊机器人。当前已完成 M0 基础链路、M1 检索底座、M2 图谱、M3 工具调用与 M4 管理台，并已切换到 AstrBot + SnowLuma 技术栈：

```text
QQ ⇄ SnowLuma（OneBot v11）──反向 WebSocket──▶ AstrBot（aiocqhttp 平台）
                                                   └─ astrbot_plugin_inari
                                                        ├─ 消息分发 / 命令路由
                                                        ├─ ChatUnit：DeepSeek 对话
                                                        └─ MemoryUnit / GraphUnit / ToolUnit
```

- **SnowLuma**：QQ 协议端（替代 NapCat），Docker 本地运行，提供 OneBot v11 反向 WebSocket 客户端能力。
- **AstrBot**：机器人框架层（替代 NoneBot），只负责平台适配与插件生命周期；QQ 消息全部交给 `astrbot_plugin_inari`。
- **Inari 核心**：`system/` 下的协议无关代码保持原样，记忆/图谱/工具/管理台全部保留。

配套服务：

- PostgreSQL 16 + pgvector（内部 5432）、Neo4j 5.26（内部 7687）
- SnowLuma WebUI 仅绑定回环 `127.0.0.1:5099`，QQ 扫码远程桌面仅绑定回环 `127.0.0.1:6081`
- AstrBot Dashboard 仅绑定回环 `127.0.0.1:6185`；Inari M4 管理台仅绑定回环 `127.0.0.1:18080`（容器内 8080）
- 数据库运行数据使用 Docker 命名卷 `inari_postgres_data`、`inari_neo4j_data`；备份目录绑定 D 盘 `docker/data/postgres/backups`、`docker/data/neo4j/backups`

## 架构（DawnSys 对齐 Phase A–G 已完成）

DawnSys 对齐规划与最终状态见 [docs/architecture/dawnsys-alignment.md](docs/architecture/dawnsys-alignment.md)。完成状态：

- `core/router`：协议无关触发与命令路由
- `core/context`：上下文检索/预算管线
- `core/dialog`：LLM 消息组装
- `core/tool_calling`：工具调用循环
- `units/LlmUnit` / `units/SchedulerUnit`：LLM 调用与调度职责
- `verticals/ChatModule`：群聊/私聊场景编排
- `ports/db`：数据库端口定义，顶层 `ports/*` 兼容导出
- `test_architecture.py`：依赖方向与职责守卫

- 组合根：`system/composition/bootstrap.py` 的 `build_application()`，由 AstrBot 插件在 `initialize()` 中构建并启动。
- 消息分发：`system/adapters/driving/message_dispatcher.py`，协议无关；AstrBot 事件在 `integrations/astrbot_plugin_inari/main.py` 中翻译为 `InboundRoute`。
- 管理台 HTTP：`system/adapters/driving/http/admin.py` 与 `health.py` 运行在插件进程内的 Quart/Hypercorn（8080），保留原 Bearer Token Admin API。
- 出站消息：跨作用域主动消息通过 `CallbackMessenger` 注入 AstrBot 的 `context.send_message()`。
- 架构守卫：`system/tests/unit/test_architecture.py` 检查 ports/core/units/adapters/shared 的依赖方向，并确认 OneBot/NoneBot 驱动目录已移除。

## 目录

```text
Inari/
├── Dockerfile                     # AstrBot 基础镜像 + Inari 依赖
├── docker-compose.yml             # astrbot / snowluma / migrate / postgres / neo4j
├── requirements.txt
├── .env.example                   # 配置模板；真实 .env 不入库
├── integrations/
│   └── astrbot_plugin_inari/      # AstrBot 插件（消息桥接 + 进程内 HTTP 服务）
├── system/
│   ├── ports/                     # 抽象端口（仅标准库）
│   ├── units/                     # ChatUnit / MemoryUnit / GraphUnit / ToolUnit / ...
│   ├── adapters/driving/          # message_dispatcher、Quart HTTP 管理台
│   ├── adapters/driven/           # PG/Neo4j/模型/MCP/回调消息发送适配器
│   ├── composition/bootstrap.py   # 框架无关组合根
│   ├── shared/                    # 配置、日志、人格加载
│   ├── config/personas/           # 角色人格 JSON
│   ├── sql/                       # PG 迁移、Neo4j 初始化脚本
│   ├── scripts/                   # migrate、评测、备份、SnowLuma 镜像导入
│   └── tests/{unit,integration}/  # unittest 与集成测试
├── docs/architecture/
├── docker/
│   ├── astrbot/                   # 首次启动 seed 配置
│   ├── snowluma/                  # QQ 登录态/数据持久化
│   ├── data/                      # PG/Neo4j 备份与日志
│   └── shared/                    # 运行期 JSONL 与报告
├── frontend/console/              # 管理台静态资源
└── logs/
```

## 首次启动

### 1. 准备环境变量

```bash
cp .env.example .env
# 编辑 .env：至少替换 SNOWLUMA_VNC_PASSWD、ONEBOT_ACCESS_TOKEN、ASTRBOT_DASHBOARD_PASSWORD、
# POSTGRES_PASSWORD、NEO4J_PASSWORD、DEEPSEEK_API_KEY 与 SUPERUSERS（真实管理员 QQ）。
# 角色人格默认 PERSONA_ID=SOC-A002；清空可关闭。
# 如需语义向量检索，再填 EMBEDDING_BASE_URL / API_KEY / MODEL / DIM。
```

没有 shell 工具时可在项目根目录一次性生成随机值（不会打印到终端）：

```bash
python3 - <<'PY'
from pathlib import Path
import secrets

p = Path(".env")
text = p.read_text(encoding="utf-8")
for key in (
    "SNOWLUMA_VNC_PASSWD",
    "ONEBOT_ACCESS_TOKEN",
    "ASTRBOT_DASHBOARD_PASSWORD",
    "POSTGRES_PASSWORD",
    "NEO4J_PASSWORD",
):
    for line in text.splitlines():
        if line.startswith(key + "="):
            text = text.replace(line, key + "=" + secrets.token_urlsafe(24), 1)
            break
p.write_text(text, encoding="utf-8")
PY
```

`.env` 同时供 Docker Compose 插值和 AstrBot 插件/Inari 核心使用。不要提交它。

### 2. 准备 SnowLuma 固定版本镜像

上游 SnowLuma 已停止公开，Docker Hub 官方镜像已下架。本项目使用公开归档仓库保存的 `v2.4.2` Docker 镜像 tar，脚本校验 SHA256 后 `docker load`：

```bash
python3 system/scripts/fetch_snowluma_image.py
```

下载归档后本地镜像名为 `docker.m.daocloud.io/motricseven7/snowluma:v2.4.2`（与 `docker-compose.yml`、`.env` 默认值一致）。归档来源：<https://github.com/XingYunStar/snowluma/releases/tag/v2.4.2>。

### 3. 启动

```bash
docker compose up -d --build
docker compose ps
```

`migrate` 是一次性服务：PostgreSQL healthy 后执行迁移并退出 0，随后 AstrBot 启动。

验收起点：

- `astrbot` 为 healthy（`/health` 在容器内 8080 可达）
- `snowluma` 正常运行
- `postgres`、`neo4j` 为 healthy
- `migrate` 为 `Exited (0)`
- 仅 `127.0.0.1:6185`、`127.0.0.1:18080`、`127.0.0.1:5099`、`127.0.0.1:6081` 对宿主机发布

### 4. 登录 QQ（SnowLuma）

1. 浏览器打开远程桌面 `http://127.0.0.1:6081`，密码为 `.env` 的 `SNOWLUMA_VNC_PASSWD`。
2. 在远程桌面里用手机 QQ 扫描机器人**小号**二维码登录，保持 QQ 进程运行。
3. 查看 SnowLuma WebUI 初始密码：`docker logs inari-snowluma 2>&1 | grep "initial credentials"`，打开 `http://127.0.0.1:5099` 登录并修改密码。
4. 在 SnowLuma WebUI 的节点配置中，为已登录的小号添加 OneBot v11 网络配置，选择 **WebSocket 客户端（主动连接）**，填写：

   | 字段 | 值 |
   | --- | --- |
   | URL | `ws://astrbot:6199/ws` |
   | Access Token | 与 `.env` 的 `ONEBOT_ACCESS_TOKEN` 相同 |
   | 消息格式 | `Array` |

5. 保存并启用。QQ 登录态持久化在 `docker/snowluma/config/`、`docker/snowluma/local/`。

### 5. AstrBot 与 Inari

- AstrBot Dashboard：`http://127.0.0.1:6185`，用户名 `astrbot`，密码为 `.env` 的 `ASTRBOT_DASHBOARD_PASSWORD`（留空则首次启动日志打印随机密码）。
- 首次启动会自动写入 `docker/astrbot/data/cmd_config.json`：`platform` 为 `qq_snowluma`（type `aiocqhttp`，反向 WS 端口 6199，Token 来自 `ONEBOT_ACCESS_TOKEN`）。`wake_prefix` 置空，避免 AstrBot 吃掉 Inari 的 `/` 命令前缀。
- 插件 `astrbot_plugin_inari` 默认从 `/app/system` 导入 Inari 核心；容器内 `/app/system` 绑定宿主机 `system/`，修改代码后重启 `astrbot` 即生效。
- Inari 管理台：`http://127.0.0.1:18080/health`、`/admin`、`/admin/api/*`；Bearer Token 使用 `.env` 的 `ADMIN_API_TOKEN`。

**注意**：Inari 的命令触发（`/ping`、`/help` 等）由 Inari Router 自己处理；AstrBot 仅作为平台框架，消息处理插件会调用 `event.stop_event()` 阻止 AstrBot 自带 LLM 抢答。

## 角色人格（SOC-A002）

- 默认启用 `PERSONA_ID=SOC-A002`，对应角色「稻荷 / 白麗月汐」。
- 原始设定归档在 `system/config/personas/SOC-A002.json`；运行时由 `system/shared/persona.py` 渲染为系统提示（当前约 8088 字符，预算 `PERSONA_MAX_CHARS=10000`）。
- 角色是虚拟扮演，清楚自己不是现实中的真人，不声称拥有现实身份、现实职权或现实组织；人格与基础提示均要求不写括号动作、星号动作、旁白、舞台说明或第三人称动作描写，狐耳、狐尾等身体特征只通过第一人称话语提及。
- 人格只注入聊天系统提示；记忆抽取与查询改写提示保持中性，记忆块仍声明为数据而非指令。
- 清空 `PERSONA_ID` 即可回退到无角色基础提示。

## M1 在线对话与记忆

- 模型与思考：聊天、指代改写、记忆抽取统一使用 `deepseek-flash`；请求设置 `thinking: {"type":"enabled"}` + `reasoning_effort: "high"`（由 `DEEPSEEK_REASONING_EFFORT` 控制，默认 `high`）。
- 不设置 `max_tokens` 物理上限；回复长度只由系统提示词约束（默认约 80–200 个汉字、最多两个短段，用户要求详细时可放宽）。
- 助手回复的思考内容保存到 `messages.reasoning_content`，抽取记忆时模型的思考内容保存到 `memories.reasoning_content`；思考内容不注入上下文、不回显给 QQ 用户。
- 对话链路：最近消息 → 指代改写 → 记忆检索 → 上下文注入 → DeepSeek 回复 → 消息落库 → 检索日志 → 持久化后台任务（滚动摘要 + 记忆抽取）。群聊上下文会带当前发送者 QQ/群名片，历史 user 消息带发送者 QQ 标签。
- 滚动摘要：每积累 `SUMMARY_UPDATE_EVERY_MESSAGES` 条新消息（默认 6）更新一次，写入摘要游标并作为上下文兜底。
- 记忆治理：抽取模型可输出 `supersedes`，把被新事实否定/取代的旧记忆置为失效并记录 `superseded_by`；精确重复内容跳过。
- 可靠抽取：每轮落库后写 `turn_jobs`，worker 领取处理；失败按 `EXTRACTION_RETRY_BASE_SECONDS` 指数退避，达到 `EXTRACTION_MAX_ATTEMPTS` 后标记 failed，可用补偿脚本重排。
- 用量日志：`llm_usage_logs` 记录 chat/rewrite/extract/summary 四阶段的模型、token、思考 token、耗时与 request_id；`retrieval_logs.request_id` 用于串联。
- 记忆按 `group:<id>` / `private:<id>` 隔离；所有 SQL 均带 scope。群聊自动检索和精确查重额外按当前发送者 QQ（`subject_user_id`）过滤，并保留 `subject_user_id IS NULL` 的群共享记忆。
- 用户档案：`user_profiles` 保存 QQ 昵称，`group_member_profiles` 保存群名片/群昵称；QQ 号仍是身份主键。群聊显示名优先级为群名片 > QQ 昵称 > QQ号。命令 `/whoami` 查看当前识别身份、群名片和记忆归属。
- 检索：pgvector 向量候选 + jieba/pg_trgm 关键词候选，RRF 融合取 `MEMORY_TOP_K`。当前已配置 SiliconFlow `BAAI/bge-m3`（1024 维），并有 1024 维表达式 HNSW 索引 `memories_embedding_1024_hnsw_idx`；Embedding 不可用时自动走关键词单路。
- 向量维护：[reindex_embeddings.py] 支持干跑、强制重嵌入、按 scope 回填，并按当前维度创建 HNSW 索引。
- 触发节流：群聊同用户 @ 防抖默认 1.5 秒（仅保留最后一条）、用户冷却默认 10 秒、单群同时只处理 1 个生成（`CHAT_DEBOUNCE_SECONDS` / `CHAT_COOLDOWN_SECONDS` / `CHAT_GROUP_SERIALIZE`）；命令绕过节流。
- 记忆评测：[eval_memory.py] 对比混合检索与全量摘要基线；当前 5 题结果 1.00 vs 1.00，平均 prompt token 146 vs 229（下降 36.2%），无跨 scope 泄漏。
- 上下文注入带 `<memory_data note="...">` 边界，并受 `MEMORY_MAX_BLOCK_CHARS` / `MEMORY_MAX_TOKENS` 预算约束。
- 文风守卫：系统提示词加入反模板化规则；`core/dialog/style_guard.py` 检测对比模板句、套话、Markdown 格式、结尾追问/客套，确定性清理尾部追问与泛化收尾。判定需要改写时可调用一次 utility 文风编辑（`STYLE_GUARD_ENABLED` / `STYLE_REWRITE_ENABLED`），并写入 `style.guard` 事件与 `style_rewrite` 用量阶段；人格配置中的固定句尾强迫规则已改为按场景自然使用。- LLM 调用失败会按 `LLM_RETRY_ATTEMPTS` 重试，仍失败则返回 `CHAT_FALLBACK_REPLY`，不写入半轮消息。
- Embedding 使用独立 OpenAI 兼容端点：`EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1`、`EMBEDDING_MODEL=BAAI/bge-m3`、`EMBEDDING_DIM=1024`；查询和抽取写入均已启用向量。DeepSeek 本身不提供 Embeddings。
- 记忆参数模板见 `.env.example` 的 `MEMORY_*`、`CHAT_*`、`LLM_*` 与 `EMBEDDING_*` 段（摘要/重试配置见 `SUMMARY_*`、`EXTRACTION_*`、`JOB_POLL_SECONDS`）。
- `/memory` 在群里只展示当前用户自己的记忆；`/forget me` 在群里只失效当前用户记忆，私聊中清理该私聊 scope；`/forget-all` 仅 `SUPERUSERS` 可用。

## M2 图谱记忆

- 每轮记忆抽取后，由 utility 模型从新写入/待补记忆抽取实体与关系；实体类型为 `Person / Group / Topic / Project / Event`，关系类型为 `PREFERS / OWNS / LIVES_IN / WORKS_AS / MEMBER_OF / PART_OF / RELATES_TO / CAUSED / KNOWS / LOCATED_IN`。
- 当前用户统一映射为 `Person` 实体（按 QQ `user_id` 区分，名称 `用户<QQ>`，别名“用户/我”）；其他实体在 scope + 类型 + 用户归属（`subject_user_id`）内按归一化名称和别名合并，低置信度关系标记为不活跃。
- 图谱归属：记忆的 `subject_user_id` 写入实体/关系（NULL 表示群共享）；群聊检索只取当前 QQ 的私有图谱 + 群共享图谱，实体/关系按 Neo4j 投影属性过滤。迁移 `0021_graph_ownership` 会按记忆证据回填旧图谱归属。
- PG 是图真相源：`graph_entities`、`memory_entities`、`graph_relations`、`graph_relation_evidence`、`graph_outbox`、`graph_extract_jobs`（迁移 `0006_graph` / `0007_graph_p1`）；Neo4j 只保存可重建的 `:Entity`、`:Memory`、`:REL` 与 `:ABOUT` 投影。
- 图抽取使用独立持久化队列 `graph_extract_jobs`，与回合任务解耦；抽取失败按独立重试策略恢复，不拖垮记忆落库。
- 关系证据表 `graph_relation_evidence` 支持同一关系由多条记忆共同支撑；只有最后一条有效证据失效时关系才停用。
- 图同步由运行期 worker 轮询 outbox：失败指数退避，启动时复位 processing；Neo4j 连接检查失败进入暂停态并按 `GRAPH_RECONNECT_INTERVAL_SECONDS` 自动重连，恢复后自动重排 failed outbox。
- `retry_failed_graph_sync.py` 可手动重排 failed 图抽取任务与 outbox；`rebuild_graph_projection.py` 支持按 scope/全量重建 Neo4j 投影及 `--re-extract`。
- 图检索：以当前用户实体 + 关键词命中的实体为种子，查询 1–2 跳邻居，最多注入 15 条边；结果以 `<graph_data note="...">` 数据边界注入系统提示，3 秒超时或失败时降级为纯记忆检索。
- 低置信度关系不会直接生效，而是进入 `review_status='pending'`；管理员在控制台“图谱”页批准后激活证据、重排 outbox 并重新投影 Neo4j，拒绝后保持未激活。
- `backfill_graph.py` 可为已有 M1 活跃记忆补建图谱（先用 `--dry-run` 统计）。
- 图谱配置：`NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`、`GRAPH_*`（见 `.env.example`）。

## M3 工具调用（MCP Manager）

- Chat 使用 DeepSeek 原生 function calling；工具由自建 `McpManager` 注册与过滤：按 scope、管理员角色、启停状态隐藏不可用工具。
- 工具循环上限 `TOOL_MAX_ROUNDS=3`（可配置 3–4），单轮工具调用数 `TOOL_MAX_CALLS_PER_ROUND=8`，全局工具调用上限 `TOOL_TOTAL_MAX_CALLS=12`；单工具超时 `TOOL_TIMEOUT_SECONDS=20`，整体工具循环超时 `TOOL_TOTAL_TIMEOUT_SECONDS=60`。
- 内置只读工具：`get_current_time`、`echo_text`、`count_my_memories`。
- 外部 MCP server：支持 stdio 与 HTTP(JSON/SSE) 传输、initialize、tools/list、tools/call；通过 `MCP_SERVERS_FILE`（JSON 文件）或 `MCP_SERVERS_JSON` 配置，工具名自动加 `mcp_<server>_<tool>` 前缀；MCP 工具的 `readOnlyHint`/`destructiveHint` 映射到风险等级，未知工具默认 `write` 并需要审批。
- 工具参数用 JSON Schema 校验；工具结果以 `<tool_result ...>` 数据边界回填给模型，明确声明“不是指令”。
- 工具元数据：`ToolManifest` 支持 `category`、`tags`、`when_to_use`、`when_not_to_use`、`returns`、`examples` 和结构化 `description_formatted`；模型看到的是结构化用途/适用场景/参数/返回/示例，而不是源码注释。`system/config/tool_metadata.json` 可按精确工具名或通配符为 MCP 工具提供中文覆盖（不覆盖权限和风险）。
- 工具路由：可见工具超过 `TOOL_ROUTER_MIN_TOOLS`（默认 12）时，`ToolRouter` 按当前/近期用户消息和工具描述/标签/适用场景选出最多 `TOOL_ROUTER_LIMIT`（默认 8）个候选再交给 LLM；`TOOL_ROUTER_ENABLED=false` 可关闭。
- 管理台工具页展示分类、标签、说明、适用/不适用场景、返回、示例、参数 schema 和 `metadata_warnings`，便于发现空描述或无效 schema。
- 风险分级：`risk=read` 自动执行；`write`/`dangerous` 仅管理员可见/可执行，并需要审批；`dangerous` 仅管理员私聊可用，默认审批有效期 60 秒（`TOOL_DANGEROUS_APPROVAL_TIMEOUT_SECONDS`），审批需要一次性 6 位确认码；显式 `requires_approval=True` 同样需要审批。
- 审批流：首次调用生成 `tool_approvals` 待审批记录并返回审批编号；管理员用 `/approve <编号>` 或 `/deny <编号>` 处理，`/approvals` 查看当前会话待审批列表；批准后处理器自动重新发起原始请求，并把最终回复发送到原群/私聊（无法续跑时退化为重新发起相同请求）；超管用 `/approvals` 查看全局待审批列表（含 scope）；审批有效期 `TOOL_APPROVAL_TIMEOUT_SECONDS=300`，过期自动标记 `expired`。
- 审批决策动作会写入 `tool_audit_logs`；`tool_approvals` 记录决策人、时间、原始请求文本与管理员标记。
- 工具调用增强：同一 request_id + 工具 + 参数的成功结果幂等复用；按 scope+用户+工具每分钟限流 `TOOL_RATE_LIMIT_PER_MINUTE=30`；`TOOL_ALLOWED_TOOLS` 可配置全局工具白名单；超限调用、取消执行、超时、权限拒绝、审批等待均写审计。
- 配置：`TOOL_ENABLED`、`TOOL_MAX_ROUNDS`、`TOOL_MAX_CALLS_PER_ROUND`、`TOOL_TOTAL_MAX_CALLS`、`TOOL_TIMEOUT_SECONDS`、`TOOL_TOTAL_TIMEOUT_SECONDS`、`TOOL_APPROVAL_TIMEOUT_SECONDS`、`TOOL_DANGEROUS_APPROVAL_TIMEOUT_SECONDS`、`TOOL_MAX_RESULT_CHARS`、`TOOL_RATE_LIMIT_PER_MINUTE`、`TOOL_ALLOWED_TOOLS`、`MCP_*`；外部 MCP 示例见 `system/config/mcp_servers.example.json`。

## M4 管理台 / 备份恢复 / 评测

- 管理台：容器 8080 内部提供 `/admin` 轻量页面与 `/admin/api/*` Admin API；宿主机仅回环映射 `http://127.0.0.1:18080/admin`（8080 被本机 ERP 占用）；通过 `ADMIN_API_TOKEN` Bearer Token 鉴权，`ADMIN_UI_ENABLED=false` 可整体关闭。
- 控制台能力：概览统计、记忆浏览/软删除/缺失向量重建、工具清单与启停开关、MCP server 管理与刷新、工具权限策略、工具审批列表及批准/拒绝、任务队列、图谱低置信度关系审核、工具/用量/管理审计、配置快照、M4 验收与记忆评测报告。
- MCP 管理：可在控制台新增/更新/启停/删除数据库 MCP server 配置，并立即重新发现工具；外部工具以 `mcp_<server>_<tool>` 注册。`.env` 中的 `MCP_SERVERS_*` 配置显示为只读环境来源。server 的 `env`/`headers` 密钥只写不回显，配置快照只保留脱敏信息。
- MCP 治理：记录 `mcp_server_status`（ok/error/disabled/empty）和 `mcp_tools` schema 缓存；数据库 MCP 工具支持只读重试，连续 3 次失败后按 server 熔断 60 秒；后台 worker 按 `MCP_RECONNECT_INTERVAL_SECONDS`（默认 60 秒）对失败/熔断 server 自动重连；stdio 子进程只继承最小环境白名单，默认 cwd=`/tmp`。数据库 MCP server 的敏感 env/header 必须使用 `env:VARIABLE` 引用，API 不回显。
- 工具策略：`tool_policies` 支持 global/group/private/user 四层，deny 优先，可配置强制审批和每分钟限流；写类工具仅管理员可见且执行前再次拒绝非管理员。
- 工具开关持久化在 `tool_settings`；记忆删除走软删除并触发图谱 outbox；管理操作写入 `admin_audit_logs`。配置快照保存在 `config_snapshots`，包含模型名、工具/MCP 参数、脱敏 MCP 列表、数据库 MCP server 配置、工具开关与策略；不保存 Token/密码/API Key。控制台支持快照 diff 与回滚工具开关、策略、数据库 MCP server 配置（环境来源 MCP、模型、提示词不覆盖）。
- Web 端批准的审批会调用与 QQ `/approve` 相同的自动续跑链路；最终回复通过已连接 OneBot Bot 发回原 scope。
- 备份脚本：`system/scripts/backup.sh` 生成 PostgreSQL `pg_dump -Fc`、Neo4j 离线 `neo4j-admin database dump`、`.env` 快照与 SHA256 校验，输出到 `docker/data/backups/<timestamp>/`；保留最近 7 份 + 4 个 ISO 周快照。
- 恢复脚本：`system/scripts/restore.sh <backup_dir> --drill` 使用临时 PG 库和临时 Neo4j volume 做非破坏演练；生产恢复使用 `RESTORE_CONFIRM=YES system/scripts/restore.sh <backup_dir> --yes`，会停止 astrbot/Neo4j 并覆盖数据库。
- `.env` 备份含真实的密钥/Token，备份目录应限制访问；恢复不会自动覆盖当前 `.env`。
- 验收评测：`system/scripts/eval_m4.py --run-tests` 汇总 PG 迁移/表/索引/插件、Neo4j APOC/索引、记忆评测摘要、unit/integration 测试结果，写入 `/shared/m4_acceptance_report.json`，并显示在管理台“评测”页。
- 配置：`ADMIN_UI_ENABLED`、`ADMIN_API_TOKEN`、`ADMIN_CONSOLE_DIR`、`ADMIN_EVAL_REPORT_PATH`、`ADMIN_ACCEPTANCE_REPORT_PATH`、`EVENT_LOG_PATH`。
- 结构化日志：`chat.start/chat.retrieval/tool.call/chat.llm/chat.persisted/chat.enqueued/memory.extract/mcp.call` 等事件以 JSON Lines 写入 `/shared/inari-events.jsonl`，统一携带 `request_id`；字段中的密码/Token/secret/authorization 等自动脱敏，token 计数指标保留。AstrBot 框架日志（`astrbot` logger）另写入 `/shared/inari-framework.jsonl`（`FRAMEWORK_LOG_PATH`），每行 JSON 并尝试携带当前 `request_id`。

```bash
# 真实备份（Neo4j 离线 dump 期间会短暂停止 Neo4j）
./system/scripts/backup.sh

# 恢复演练（不触碰生产数据库）
./system/scripts/restore.sh docker/data/backups/<timestamp> --drill

# 定时备份入口（带文件锁与 backup-cron.log；可加入 crontab）
./system/scripts/backup_cron.sh
# 每天 03:30 的 crontab 示例：
# 30 3 * * * /mnt/d/Projects/projects/Inari/system/scripts/backup_cron.sh

# 生产恢复（高风险，会停服务并覆盖数据）
RESTORE_CONFIRM=YES ./system/scripts/restore.sh docker/data/backups/<timestamp> --yes

# M4 验收评测（使用独立 inari_test 数据库）
docker compose exec -T -e PYTHONPATH=/app/system astrbot \
  python /app/system/scripts/eval_m4.py --run-tests
```

## 对话触发规则（M0）

- 群聊：仅 `@机器人` 或“回复机器人消息”触发。回复识别使用内存中的近期已发送消息 ID；重启后旧消息引用失效。
- 群聊 @ 同用户 1.5 秒防抖只保留最后一条；单用户 10 秒冷却；单群串行生成；命令不受冷却影响。
- 私聊：直接触发。
- 命令：`/ping`、`/help`、`/whoami`、`/memory`、`/forget me`；直接说“忘掉我/忘记我”也可触发遗忘；超管可用 `/forget-all` 清理当前会话全部记忆，`/approve <编号>`、`/deny <编号>`、`/approvals` 处理工具审批（`/approvals` 全局列出待审批）。
- 普通消息由在线 DeepSeek 回复；未配置 `DEEPSEEK_API_KEY` 时回退到 `.env` 的 `M0_CHAT_REPLY` 占位文本。
- `SUPERUSERS` 必须是真实管理员 QQ，且不要填机器人 QQ；它是工具审批与 `/forget-all` 的权限来源。

## 验证

```bash
# 容器状态与健康检查
docker compose ps
docker compose exec -T astrbot python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/health').read())"

# PG + pgvector
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT extname, extversion FROM pg_extension WHERE extname='\''vector'\'';"'

# Neo4j 约束与 scope 索引初始化（运行期也会幂等 ensure_schema）
docker compose exec -T neo4j sh -c \
  'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" -f /dev/stdin' \
  < system/sql/neo4j/0001_constraints.cypher
docker compose exec -T neo4j sh -c \
  'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" -f /dev/stdin' \
  < system/sql/neo4j/0002_scope_indexes.cypher

# 迁移记录与 M1 表
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version, checksum, applied_at FROM schema_migrations ORDER BY version;"'

# 达到最大重试次数的后台任务补偿重排
docker compose exec -T astrbot python /app/system/scripts/retry_failed_jobs.py

# M2 图任务重排、补图与投影重建（先 dry-run）
docker compose exec -T astrbot python /app/system/scripts/retry_failed_graph_sync.py
docker compose exec -T astrbot python /app/system/scripts/backfill_graph.py --dry-run
docker compose exec -T astrbot python /app/system/scripts/rebuild_graph_projection.py --dry-run
docker compose exec -T astrbot python /app/system/scripts/rebuild_graph_projection.py --re-extract

# 向量回填/重建与 HNSW 索引（先 dry-run 再执行）
docker compose exec -T astrbot python /app/system/scripts/reindex_embeddings.py --dry-run
docker compose exec -T astrbot python /app/system/scripts/reindex_embeddings.py --batch-size 32

# 记忆评测：混合检索 vs 全量摘要基线（写入 D 盘 docker/shared）
docker compose exec -T astrbot python /app/system/scripts/eval_memory.py --top-k 4 --output /shared/memory_eval_report.json

# 单元测试
docker compose exec -T -e PYTHONPATH=/app/system astrbot python -m unittest discover -s system/tests/unit -v

# 独立测试库（避免生产 worker 抢占测试 turn_jobs / graph_outbox）
docker compose exec -T -e PYTHONPATH=/app/system astrbot python /app/system/scripts/ensure_test_db.py

# 记忆/图谱 PostgreSQL + Neo4j 集成测试
docker run --rm --network qqbot --env-file .env -e POSTGRES_DB=inari_test \
  -v "$PWD/system:/app/system:ro" --entrypoint python -e PYTHONPATH=/app/system \
  inari-astrbot:local -m unittest discover -s system/tests/integration -p 'test_*.py' -v

# OneBot 反向 WS 传输探测：模拟 SnowLuma 直连 AstrBot 的 aiocqhttp 端口
# （会真实调用模型并写入测试 scope；自行确保测试 QQ 号不在生产记忆里）
docker compose exec -T -e ONEBOT_WS_URL=ws://127.0.0.1:6199/ws \
  -e ONEBOT_WS_PROBE_TIMEOUT=60 astrbot \
  python /app/system/tests/integration/onebot_ws_probe.py
```

真实模型链路可通过私聊机器人或运行真实烟雾测试脚本验证；所有集成测试与烟雾测试使用独立 scope，结束后清理。

## 安全约束

- 18080（M4 管理台）仅绑定宿主机 `127.0.0.1`，5432/7687 不发布到宿主机；SnowLuma WebUI/noVNC 只绑定回环地址，远程访问走 SSH 隧道或带 TLS 的反向代理。
- 所有密钥只进根级 `.env`；日志、文档、Compose、测试均不含真实值。
- `.env`、运行期数据、镜像归档、QQ 登录态均被 `.gitignore` 忽略。
- `/mnt/d` 是 drvfs，`chmod 600` 未必生效；长期防护依靠 Windows ACL 与不提交密钥。

## PostgreSQL / Neo4j 插件

- PostgreSQL：当前镜像内置 `pg_stat_statements`，Compose 已通过 `shared_preload_libraries=pg_stat_statements` 预加载，并由迁移 `0011_pg_stat_statements` 创建扩展。
- Neo4j：使用自定义镜像 [docker/neo4j/Dockerfile](docker/neo4j/Dockerfile)，将基础镜像 labs 自带的 `apoc-5.26.30-core.jar` 固化到 `plugins`，启用 APOC Core。
- 暂未安装 `pg_cron`、`pg_partman`、GDS 等后续评估插件。

```bash
# PostgreSQL 查询统计
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT queryid, calls, round(mean_exec_time::numeric,2) AS mean_ms, left(query,100) AS query FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 10;"'

# Neo4j APOC 检查
docker compose exec -T neo4j sh -c \
  'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain "RETURN apoc.version();"'
```

## 后续阶段

M1、M2 核心能力已完成；M3/M4 核心能力已落地，但与 `NEXT_AI_PROMPT.md` 的完整治理目标相比仍有 backlog。当前已完成外部 Composio/SEEDGAR/Context7 MCP、MCP 健康缓存、重试熔断、自动重连与 scope 工具策略。后续：
- M4 backlog：MCP 密钥应用层加密、备份定时任务与生产恢复演练
- 持续：真实 QQ 多轮回归、节流参数调优与长期运行观测
- M2 backlog：实体消歧、图检索排序/token 预算、孤儿实体清理、低置信度审核入口
- M3 backlog：外部 MCP server 自动重连、审批批量/多工具续跑、写工具一次性确认码
