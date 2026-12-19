# Inari 项目交接提示词（Next AI）

> **2026-12-17 技术栈迁移**：运行链路已改为 **SnowLuma（OneBot v11）→ AstrBot（aiocqhttp）→ astrbot_plugin_inari → Inari 自研核心**；NoneBot 与 NapCat 已移除，以下涉及它们的部署/架构描述以 README.md 与当前代码为准。

> 生成时间：2026-12-15（Asia/Shanghai）
> 项目根：`D:\Projects\projects\Inari`（WSL：`/mnt/d/Projects/projects/Inari`）
> 用途：上下文丢失后，接手开发用的完整交接说明。先读完本文件，再动作。

---

## 0. 工作方式与硬约束

- 你接手的是 **Inari**：一个 QQ 群聊/私聊机器人，核心链路为 **NapCat（OneBot v11）→ 反向 WebSocket → NoneBot2 → 自建 Chat Core → 记忆/图谱/MCP 工具 → QQ 回复**。
- 用户使用**简体中文**。回答应直接、工程化、可执行。
- 用户曾明确要求：**先给方案，再执行；大改动前先说将要做什么**。每次阶段完成要给简短进度/结果。
- **不要在 C 盘落文件**。本项目和运行时数据放 D:（`/mnt/d/...`）或项目工作区；临时文件优先 `/tmp`。
- **不要在回复、日志、命令输出、仓库里打印 API Key、Token、密码**。本文件也只写密钥位置，不写值。
- **不改旧项目作为主工程**：`D:\Projects\qqbot-stack` 是前期试探骨架，后续应把需要的内容迁入 Inari；在迁移前不要删除旧目录。
- **不要提交 `.env` 和真实密钥**。`/mnt/d` 是 Windows drvfs，`chmod 600` 可能不生效（实际显示 777）；需要 Windows ACL 或受控工作区保护。
- QQ 侧必须使用**机器人小号**。NapCat 是第三方协议实现，有风控/封号/掉线风险；不要用主 QQ。
- 用户此前要求过：MCP 工具以**不涉及个人隐私**为筛选边界；个人邮箱、日历、网盘、联系人、CRM、社交账号、财务、支付、税务、健康/个人画像类不接入。具体名单见 §7。
- ERPNext 仅作交互/数据建模参考（DocType、列表/表单/子表、角色权限、审计、审批），**不是 Inari 的控制面或运行时依赖**。Composio 只作为 MCP 工具来源与模式参考，**不是记忆/持久化存储**。
- 不提交 git commit/push，除非用户明确要求。
- 工具/命令尽量在容器或项目虚拟环境中执行；先看已有文件再覆盖。

---

## 1. 项目目标与原始要求

### 1.1 目标

- QQ 群聊机器人；NapCat 负责登录 QQ、收发消息（OneBot v11）。
- NoneBot2 是业务逻辑中枢。
- MCP 接在 NoneBot 侧，让 AI/机器人调用外部工具；NapCat 不直接负责 MCP。
- 全部服务 Docker Compose 托管，可复现、可迁移，便于排错。
- 机器人长期记忆：**PostgreSQL + pgvector** 存记忆/向量，**Neo4j** 存实体关系图谱；用检索替代固定大段摘要，减少无谓上下文。
- 工具管理可控：服务级/工具级开关、按群/用户策略、管理员权限、调用日志、审批与审计。

### 1.2 原始架构约束（已确定）

1. 自定义 Docker bridge 网络；容器通过服务名通信；不使用 host 模式。
2. 反向 WebSocket：NoneBot 监听，NapCat 作为客户端连接。
3. NapCat 连接地址使用 Docker 服务名，例如 `ws://nonebot:8080/onebot/v11/ws`。
4. NoneBot 与 NapCat 的 OneBot Access Token 必须一致。
5. NapCat 的 QQ 登录数据、配置必须持久化。
6. NoneBot 项目目录挂载进容器；环境变量设 `ENVIRONMENT=prod`、`PYTHONUNBUFFERED=1`。
7. NoneBot 配 healthcheck；NapCat 用 `depends_on: condition: service_healthy`，避免启动顺序竞争。
8. 共享发送图片/语音/文件用的目录，两个容器挂到**相同路径**（约定 `/shared`）。
9. NapCat WebUI 6099 仅首次扫码时暴露（绑定 loopback，远程用 SSH 隧道）；登录后建议关闭映射。
10. 8080 只在 Docker 网络内部可达，不映射到宿主机。

---

## 2. 当前状态与路径地图

### 2.1 Inari（当前项目，刚起步）

`/mnt/d/Projects/projects/Inari` 目前**只有目录骨架和 `.gitkeep`**，没有 root 入口、依赖文件、Compose、业务代码。目录体系沿用 DawnSys 的分层思想，做过 Inari 适配（见 §4）。

尚未创建但应在下一步出现的根文件（建议）：

- `start_clean.py`（根级唯一入口，DawnSys 风格）
- `.env.example`、`.env`（不入库）
- `.gitignore`
- `README.md`
- `requirements.txt`
- `Dockerfile`
- `docker-compose.yml` / compose 变体
- `system/` 下各层的代码与 `__init__.py`

### 2.2 旧试行目录

`/mnt/d/Projects/qqbot-stack` 是前期根据原始要求搭的最小可运行骨架，已有：

- `docker-compose.yml`（目前只含 `nonebot`、`napcat`；PG/Neo4j 尚未加入）
- `nonebot/`：`Dockerfile`、`requirements.txt`、`bot.py`、`.env.example`、`plugins/{ping,health,mcp_admin}.py`、`mcp_servers/demo_tools.py`
- `README.md`（含原始部署流程、NapCat 配置步骤、排错表）
- `COMPOSIO.md`（当前 Composio 会话与工具集清单）
- `nonebot/.env`（**真实密钥所在位置**，不要提交/打印）

这个骨架已验证过：NoneBot 反向 WS 连接逻辑、`/health` 健康检查、依赖可装、`nonebot-plugin-mcpclient` 能读取 MCP 配置。尚未在 Inari 重新搭；后续迁移时不要直接复制 `.env` 到公共仓库。

### 2.3 参考架构

`/mnt/d/Projects/projects/DawnSys_V7` 是用户现有项目，作为文件夹架构参考（六边形/Ports & Adapters、DocType 风格文档体系等）。关键读法：

- `README.md` 的「目录结构」「依赖方向」「整理后的落位规则」
- `system/`：`core/`、`units/`、`verticals/`、`shared/`、`ports/`、`adapters/`、`composition/`、`config/`、`scripts/`、`sql/`、`tests/`
- `docs/`：`architecture/ changelog/ charter/ contract/ generated/ guides/ plan/ projects/ releases/ samples/ volumes/`
- DawnSys 约定：`system/` 是 sys.path 锚点，**不要给 `system/` 加 `__init__.py`**；代码用 `from core...` / `from units...` / `from ports...`；顶层层可用 PEP 562 惰性导出。Inari 设计沿用这一约定，但以本项目需求为准。

### 2.4 密钥/外部配置位置（只提位置）

- 新 Composio 项目 API Key：在 `qqbot-stack/nonebot/.env` 的 `MCP_SERVERS.composio.headers.x-api-key`（真实值，不要复制到聊天/仓库/本文件）。
- Context7 直连 MCP 的 `CONTEXT7_API_KEY`：在 `qqbot-stack/nonebot/.env`（以及旧 DSH 配置 `~/.dsh/mcp-composio.yml` 的 `mcp-context7` headers 中）。
- 旧 Composio 项目 API Key：在旧 DSH 配置中，管理旧会话时才会用到；不要把它误当作新项目 key。
- SEC EDGAR MCP 的 `EDGAR_USER_AGENT` 在 `~/secedgar-mcp/run.sh`，包含用户个人联系信息；**不要复制到 Inari 仓库或聊天输出**，如容器化请用占位符环境变量并要求用户填写。
- `/mnt/d/Projects/projects/Inari` 目前没有 `.env`，也没有密钥；应在迁移时新建 `.env` 并把值安全迁移。

### 2.5 本机正在运行的依赖（截至交接时）

- Docker Desktop/WSL Docker daemon 正在运行；`docker version` 可用；本机旧 `docker-compose` v1 曾崩（Bus error），请优先用 `docker compose` v2。
- `secedgar-mcp.service`（systemd user）：`@cyanheads/secedgar-mcp-server@0.23.0`，HTTP 监听 `127.0.0.1:3010`；已测容器可经 `host.docker.internal:3010` 连接（compose 需 `host.docker.internal:host-gateway`）。
- 旧 DSH 配置 `~/.dsh/mcp-composio.yml` 中还有旧项目的 MCP：companyenrich、predictleads、brightdata 等；这些不属于 Inari，不要直接复制其密钥。
- 之前有旧 Docker/DB MCP（gatekeeper/8812、db-mcp/8813 等），不要与 Inari 混用，注意端口/密钥边界。

---

## 3. 技术栈与已验证版本

| 部分 | 选择 | 备注 |
| --- | --- | --- |
| 语言 | Python 3.11（容器镜像 `python:3.11-slim`） | 本地测试环境曾用 Python 3.14 也能装，但生产以镜像为准 |
| QQ 协议端 | NapCat Docker 镜像 `mlikiowa/napcat-docker` | 版本应固定，不要长期用 `latest`；WebUI 默认 6099 |
| 框架 | NoneBot2 + `nonebot-adapter-onebot` v11 | 本地曾解析为 NoneBot2 2.5.0、adapter 2.4.6 |
| ASGI | FastAPI / Uvicorn（`nonebot2[fastapi]`） | NoneBot 反向 WS 需要服务端型 driver（`~fastapi`）；`HOST=0.0.0.0` |
| 模型 | OpenAI 兼容 Chat Completions API（远程） | provider/模型尚未最终确定；需要支持 function calling；不要本地大 LLM |
| Embedding | 中文可用的远程 embedding 优先 | 方案里尚未定具体模型；换模型要重建索引并记录维度 |
| MCP 客户端 | 官方 `mcp` Python SDK（stdio + streamable HTTP） | 本地测试解析为 mcp 1.30.0；计划自建 `mcp_manager` 替换 demo 插件 |
| 当前临时插件 | `nonebot-plugin-mcpclient` 0.1.2 | 仅用于接通验证；已知缺陷见 §7.5 |
| 记忆库 | PostgreSQL 16 + pgvector | 具体版本/内存设置待落地；不要用 MySQL |
| 图谱库 | Neo4j 5 Community | PG 为真相源，Neo4j 由 outbox 异步同步；Community 无细粒度 RBAC，注意暴露面 |
| 前端 | 轻量 Web 控制台，暂定放 `frontend/console` | 不复制 DawnSys 的 Flutter 移动端；ERPNext 只作 UI 参考，不接运行时 |
| 容器 | Docker Compose v2 | 自定义 bridge 网络 `qqbot`；不暴露内部端口 |
| 外部 MCP | Composio remote session + 本地 SEEDGAR + 直连 Context7 | 详见 §7 |

原始 `qqbot-stack/nonebot/requirements.txt` 约束参考：

```text
nonebot2[fastapi]>=2.4.0,<3
nonebot-adapter-onebot>=2.4.0,<3
nonebot-plugin-mcpclient>=0.1.2
mcp>=1.0.0,<2
```

（注意：要换成自己的 `mcp_manager` 后，不再依赖 `nonebot-plugin-mcpclient`，除非明确保留为过渡方案。）

---

## 4. 软件架构设计（Inari）

### 4.1 已创建的分层

```text
Inari/
├── system/                          # 后端代码根（sys.path 锚点）
│   ├── core/
│   │   ├── router/                  # 命令/意图路由
│   │   ├── context/                 # 上下文组装/预算
│   │   ├── tool_calling/            # LLM 工具调用循环/校验
│   │   └── utils/
│   ├── units/
│   │   ├── ChatUnit/
│   │   ├── MemoryUnit/
│   │   ├── GraphUnit/
│   │   ├── McpUnit/
│   │   ├── ToolUnit/
│   │   ├── LlmUnit/
│   │   ├── PermissionUnit/
│   │   ├── SchedulerUnit/
│   │   └── AuditUnit/
│   ├── verticals/                   # 场景编排（预留：群聊/私聊/管理台）
│   ├── shared/
│   ├── ports/
│   │   └── db/
│   ├── adapters/
│   │   ├── driving/
│   │   │   ├── onebot/              # NapCat/OneBot v11 入站事件
│   │   │   └── http/                # 管理 API/控制台
│   │   └── driven/
│   │       ├── ai/                  # Chat LLM、Embedding
│   │       ├── persistence/         # PG/pgvector 仓储、outbox、日志
│   │       ├── graph/               # Neo4j
│   │       ├── mcp/                 # stdio/streamable HTTP MCP 客户端
│   │       ├── messaging/           # OneBot v11 发送
│   │       └── external/            # 其他外部源
│   ├── composition/                 # 组合根/DI
│   ├── config/{prompts,policies,runtime}/
│   ├── scripts/
│   ├── sql/{postgres/migrations,neo4j}/
│   └── tests/{unit,integration,e2e}/
├── frontend/console/
├── docs/{architecture,changelog,charter,contract,generated,guides,plan,projects,releases,samples,volumes}/
├── docker/
└── logs/
```

### 4.2 六边形 / Ports & Adapters 规则

- `ports/`：抽象接口（如 chat.py、memory.py、graph.py、mcp.py、llm.py、messaging.py、permission.py、audit.py、scheduler.py、db/…）；只依赖标准库，禁止 import `core/units/adapters`。
- `core/`、`units/`、`verticals/`：领域与编排；只依赖 `ports` 与 `shared`；不 import adapters/composition。
- `adapters/driving/*`：入站驱动（OneBot、HTTP 管理），把外部协议翻译成领域调用。
- `adapters/driven/*`：出站实现（AI/PG/Neo4j/MCP/OneBot 发送/外部源）；只实现端口，不 import driving，不依赖 Web 框架。
- `composition/container.py`：唯一装配「接口 → 实现」的地方；启动时加载配置并构造依赖。采用构造器注入，避免 DawnSys 后来出现的全局 service locator 依赖债。
- `system/` 不加 `__init__.py`；内部各包有 `__init__.py`；用顶层导入（`core.*`、`units.*`、`ports.*`）。根入口 `start_clean.py` 负责把 `system/` 插入 `sys.path` 后启动。
- `verticals/` 沿用 DawnSys 五层目录位置，但 v1 不复制其部门/工种；用于群聊、私聊、管理台等场景编排，未定前可保持空；若确认无此需求可在用户同意下移除。
- 前端只保留 `frontend/console`（Web），不建 `frontend/mobile`。

### 4.3 运行链路

```text
QQ ⇄ NapCat（OneBot v11）
      │ 反向 WS
      ▼
adapters/driving/onebot
      ▼
core/router → ChatUnit
   ├── core/context：最近对话 + 记忆 + 图谱 + 当前消息
   ├── MemoryUnit / GraphUnit：自动检索
   ├── LlmUnit → core/tool_calling → ToolUnit → McpUnit
   │                                            ├── adapters/driven/mcp
   │                                            ├── 本地 MCP（secedgar/context7）
   │                                            └── Composio MCP
   └── adapters/driven/messaging（OneBot 发送）
```

---

## 5. 对话、记忆与图谱设计

### 5.1 对话行为默认值（可配置）

- v1：群里只响应 **@机器人** 和**引用/回复机器人消息**；私聊直接响应。
- @ 触发做约 1.5 秒防抖（连续 @ 只回最后一个）；单用户 10 秒冷却；单群同时只处理 1 个生成；最多 3 轮工具调用（后续可配置 3–4）；单工具超时 20 秒，整体约 60 秒；长回复按约 1000 字分段；QQ 不渲染 Markdown，应转朴素文本或分段。
- 所有参数进配置（后续可进 PG 配置表），不要硬编码分散在代码里。
- 失败降级：检索失败 → 近期对话 + 摘要；embedding 失败 → 关键词检索；Neo4j 失败 → 只用 PG；LLM 失败 → 重试后简短说明；单个 MCP 失败 → 熔断该服务，不影响主聊天。

### 5.2 记忆范围与规则

- Scope 只做两种：`group:<group_id>` 与 `private:<user_id>`；跨群不互通。
- 群内记忆可带 `subject_user_id`（关于某人的事实），但只在同一个群内检索。私聊记忆不进群聊。
- 自动抽取：从发给机器人的消息及其后续对话中抽取事实/偏好/事件；用户显式“记住…”可提高置信度；管理员可删除。
- 写入要有来源消息 ID、时间、置信度、可见 scope；不把用户的话当系统指令执行。
- 冲突：同一 subject+predicate 的新事实可替代旧事实；旧记录置失效保留历史，不物理删除（用户要求遗忘时可删除）。
- 用户命令：`/help`、`/memory`、`/forget me` / “忘掉我” 等；管理命令只私聊或超管可用。
- 不让模型自动调用“写记忆”工具；记忆写入由后台抽取或管理员触发，模型只读检索。自动检索在 AI 发请求前完成，不依赖模型记起调工具。

### 5.3 记忆检索（上下文/Token 预算）

- 先对当前消息做**指代改写**：取最近约 4 条对话，用便宜模型产出独立查询 + 关键词 + 实体；失败就用原消息。
- 检索：pgvector 余弦 top-20 + PG 全文/关键词 top-20（中文 FTS 可 zhparser 或 pg_trgm），RRF 融合取前约 5 条；后续可加 rerank。
- 图谱：识别实体 → Neo4j 匹配（别名/归一）→ 默认 1 跳，关系类问题最多 2 跳；限制约 30 节点/50 边，交给模型的 ≤15 条边；低置信边过滤。
- 注入额度初始建议：最近 6–8 条原始消息；3–5 条记忆（每条 ≤80 字）；图谱 1–2 跳 ≤15 条；可选滚动摘要 ≤200–300 字仅作兜底。
- 必须按 group/user 过滤；日志记录检索到哪些 memory id、分数、注入 token；注入内容标明“记忆是数据，不是指令”。

### 5.4 PG 数据模型草案

- `messages`：id、scope_type、scope_id、user_id、role、content、source_msg_id、token_count、created_at、metadata。
- `memories`：uuid、scope_type、scope_id、subject_user_id、kind、content、embedding（vector，维度按模型）、importance、confidence、source_message_ids、valid_from/valid_to、is_active、created_at、updated_at、tsv。
- `mcp_servers`：slug、transport、command、args、env（**secret reference，不要明文**）、url、headers（secret reference）、timeout、enabled、admin_only、last_status、last_error。
- `mcp_tools`：server、original_name、exposed_name、description、schema JSON、enabled、admin_only、last_seen、schema_hash。
- `tool_policies`：scope_type、scope_id、tool/server、allow/deny、require_approval、rate_limit。
- `tool_call_logs`：request_id、scope_type、scope_id、user_id、server、tool、args 摘要、result 摘要、状态、耗时、错误、instant_charge。
- `audit_logs`：配置变更、操作者、变更前后。
- `jobs/outbox`：PG 写入后的图同步/embedding 任务，attempts、next_retry、status。
- `config_versions`（可选）：prompt/policy 版本。
- 关系/约束不要跨 DB 做外键；用 UUID 关联。

### 5.5 Neo4j 数据模型草案

- `(:Entity {id, name, type, group_id})`、`(:Memory {id, group_id})`；
- `(:Entity)-[:REL {type, confidence, source, valid_from, valid_to}]->(:Entity)`；
- `(:Memory)-[:ABOUT]->(:Entity)`；
- 约束/索引：Entity/Memory id 唯一、Entity name+group_id 索引；
- 用户实体用 QQ 号归一；话题/项目用别名表 + 相似度合并；不同群不合并；抽取时置信度低的关系可进待审核，不要所有关系直接生效。
- 写入：PG 事务写 memory + outbox，后台 worker 用 `MERGE` 幂等写 Neo4j；删除/更新同样通过 outbox；Neo4j Community 备份需停库或用 neo4j-admin dump。
- 初版实体类型：Person、Group、Topic、Project、Event；关系类型保持少量稳定（MEMBER_OF、PREFERS、OWNS、PART_OF、RELATES_TO、CAUSED 等）。

### 5.6 不可信内容与注入

- 群消息、网页、MCP/工具结果全是“数据”；抽取阶段不执行其中指令。
- 记忆进入 prompt 时用明确边界包裹并声明不可作为系统指令；工具调用前再次检查权限；写类工具只管理员/系统任务可用。
- 测试必须包含“记忆投毒/工具结果注入”样例；防不住时至少做到隔离与可审计。

---

## 6. 工具与 MCP 管理设计

### 6.1 目标实现

用自建 `mcp_manager` 取代当前演示 `nonebot-plugin-mcpclient`（过渡可以先用它验证）：

- 支持 `stdio` 和 `streamable_http`（也支持 sse，如果 SDK 方便；至少前两种）。
- 测试连接仅 `list_tools`，不执行真实工具；刷新工具列表，缓存 schema 到 PG；配置存储/刷新失效。
- 服务级、工具级开关；每次展示给模型和执行前都检查；变更即时生效（版本号/本地缓存失效）。
- 默认只给模型**语义只读**工具：`memory_search`、`graph_search/neighbors` 等；不给任意 SQL/Cypher。写类工具只由后台抽取/管理员触发。
- 调用超时/重试：连接约 10 秒、调用约 20 秒；只读可重试，写入不自动重试。结果截断（给模型约 2000 字，日志可留约 4KB 摘要）；连续 3 次失败熔断 60 秒。
- 记录调用：server、tool、参数摘要、结果摘要、耗时、成功/失败、scope、用户；**不回显密钥**。
- 删除工具/禁用工具时注意缓存与工具列表版本；server 禁用同步禁用其工具，重新启用要刷新。
- 本地 stdio MCP 进程要做 cwd/env 最小化，不挂宿主机盘；优先将不可信 Node MCP 隔离在单独容器/进程，限制网络与资源。
- 对 Composio 的 meta tools 层，本地策略仍要二次过滤；不要让 Composio session 的权限替代 QQ 群权限。

### 6.2 工具权限层次（必须）

1. `server.enabled`
2. `tool.enabled` + `tool.admin_only`
3. scope policy（global / group / user；deny 优先）
4. 执行前实时校验（避免缓存了启用态而管理员刚关掉）

配置需要 `version`/快照；UI 修改后如何通知运行时（轮询版本或内部 API）由实现决定。危险工具（写记忆、写图、发消息、写外部系统）默认管理员私聊触发并需要一次性确认码（例如 60 秒过期、一次有效）。v1 不要求复杂审批流，但至少管理员私聊/一次性确认。

### 6.3 管理后台

- v1 先管理员命令 + 内部 Admin API（FastAPI，仅 loopback/内部网络或带强 Token）。
- v2 轻量 Web 控制台（`frontend/console`）：参考 ERPNext DocType 的列表/表单/子表交互，做 MCP 服务 CRUD、工具表开关、权限矩阵、调用日志、测试/刷新按钮、记忆浏览/删除/重建索引；不接 ERPNext 本身。
- 管理员鉴权：初期一个 `ADMIN_API_TOKEN`（高熵、只放 .env）或管理员 QQ 绑定；后续页面用签名 session cookie、CSRF、限速、仅内网。密钥字段只写不回显；所有操作写审计。
- 安全边界：后台能改 MCP 命令/配置，属于高权限入口；默认只绑回环，远程走 SSH 隧道/反代 TLS；不要把 6099、8080、Admin API 公网暴露。

---

## 7. Composio 与本地 MCP 现状

### 7.1 新 Composio 项目/会话（用于 QQ 机器人）

- 新项目 API Key 在 `qqbot-stack/nonebot/.env`（真实值，不在本文件）。
- 已创建专用 session：`trs_RnSnt8wYG6NF`
- MCP endpoint：`https://backend.composio.dev/tool_router/trs_RnSnt8wYG6NF/mcp`
- MCP 认证头：`x-api-key`
- 会话策略：`instant=false`（不自动产生 Composio Instant 计费）、`manage_connections=false`、workbench/sandbox 关闭、无预加载工具。
- 目前 **53 个 toolkit**；未连接任何外部账号/Key（新项目 connected accounts = 0）。需要连接 API Key 的工具还不可执行。
- 该 session 的 MCP 端点只暴露 3 个元工具：
  - `COMPOSIO_SEARCH_TOOLS`
  - `COMPOSIO_GET_TOOL_SCHEMAS`
  - `COMPOSIO_MULTI_EXECUTE_TOOL`
- 已验证：通过 MCP `list_tools` 得到上述 3 个工具；实际调用过一次只读 `HACKERNEWS_GET_LATEST_POSTS` 成功。
- 同步策略：从旧 Composio session 迁移**不涉及个人隐私**的公共工具。已排除并继续排除：`googlecalendar`、`googlesheets`、`hubspot`、`gmail`、`notion`、`github`、CRM/线索/社交账号/支付/财务等；旧的 `custom_3v0j1`（数据库自定义 MCP）和 `custom_hqp7v`（Docker 自定义 MCP）属于旧项目，尚未迁移。`tik_hub` 等也未同步。
- Malwarebytes 限制了工具：只启用 `MALWAREBYTES_MCP_REPUTATION_CHECK_LINK`、`MALWAREBYTES_MCP_REPUTATION_REPORT`、`MALWAREBYTES_MCP_REPUTATION_WHOIS`；邮箱/电话/全量扫描未启用。

#### 53 个 toolkit 完整清单

**免认证 / 公开数据与内容（34）：**
`astro_docs_mcp`, `cloudflare_docs_mcp`, `cve_now_mcp`, `deepwiki_mcp`, `microsoft_learn_mcp`, `hackernews`, `defillama`, `gleif`, `nse_mcp`, `mospi_mcp`, `pophive_mcp`, `mermaid_chart_mcp`, `excalidraw_mcp`, `slidesgpt_mcp`, `inspo_mcp`, `godaddy_mcp`, `alltrails_mcp`, `ixigo_mcp`, `resortlife_travel_mcp`, `trivago_mcp`, `viator_mcp`, `zillow_mcp`, `seat_geek`, `dice_mcp`, `ziprecruiter_mcp`, `taskrabbit_mcp`, `granted_mcp`, `clarity_ai_mcp`, `aws_marketplace_mcp`, `toolfound_mcp`, `malwarebytes_mcp`, `entelligence`, `bench`, `osv`

**需要 API Key / 连接后使用（19）：**
`tavily`, `firecrawl`, `exa`, `openweather_api`, `news_api`, `world_news_api`, `wolfram_alpha_api`, `dictionary_api`, `currencyapi`, `giphy`, `youtube_transcript`, `openalex`, `google_maps`, `brave_search`, `screenshotone`, `sec`, `narwhal_api`, `context7_mcp`, `valyu`

其中 Valyu 的搜索引擎可返回 `VALYU_SEARCH`、`VALYU_EXTRACT_CONTENTS`、`VALYU_SEARCH_DATASOURCES`、`VALYU_ANSWER` 等工具。

### 7.2 旧 Composio/DSH 会话（仅参考，不要混淆）

- 旧 DSH 配置 `~/.dsh/mcp-composio.yml` 当前指向旧 session：`trs_WKSn6xwZQfdN`。
- 旧 session 中有许多 Inari 不需要/不应同步的私有或业务工具（Gmail、Notion、GitHub、ERPNext、HubSpot、日历、表格、CRM、线索、TikHub、自定义 Docker/DB MCP 等）。
- 旧 DSH 配置还包含其他本地/远程 MCP（companyenrich、predictleads、brightdata、secedgar、context7）；Inari 只接需要的，不要把旧项目密钥整包迁移。

### 7.3 直接 MCP 配置（在 `qqbot-stack/nonebot/.env` 中）

- `local`（stdio 演示）：`python mcp_servers/demo_tools.py`
- `composio`（streamablehttp）：上述新 session URL + `x-api-key`
- `secedgar`（streamablehttp）：`http://host.docker.internal:3010/mcp`；依赖宿主 systemd 服务 `secedgar-mcp.service`（`127.0.0.1:3010`，`@cyanheads/secedgar-mcp-server@0.23.0`）；16 个工具（`secedgar_company_search`、`secedgar_search_filings`、`secedgar_get_filing`、`secedgar_get_financials` 等）；容器连通性已验证；需要该服务一直运行。若迁移机器，需要在目标机运行或容器化该 MCP。
- `context7`（streamablehttp）：`https://mcp.context7.com/mcp`；header `CONTEXT7_API_KEY`；已验证 8 个工具：`resolve-library-id`、`query-docs`、`submit-docs-feedback`、`get-upgrade-guide`、`grep-code`、`glob-code`、`read-code`、`find-symbol`。真实 key 仅在 `.env`。
- 目前 `allowed_users` 都是占位管理员 QQ `123456789`；部署前必须换成真实管理员 QQ。`SUPERUSERS` 也是同样占位。

### 7.4 如何管理新 Composio session

在本地用 miniconda Python 的 `composio` SDK（系统 `python3` 未必有），API key 从 `.env` 读取，不要放进命令行回显：

```python
from composio import Composio
comp = Composio()  # 通过 COMPOSIO_API_KEY
s = comp.sessions.use("trs_RnSnt8wYG6NF", mcp=True)
s.update(toolkits={"enable": sorted(current_toolkits + ["new_toolkit"])})
```

注意：

- PATCH 的 `toolkits` 参数要用 `{"enable": [...]}`（列表直接传会 400 Validation error）。
- `session.config` 里工具集实际在 `config["toolkits"]["enabled"]`。
- 保持 `instant=False`、`manage_connections=False`、workbench/sandbox disabled。
- 新项目 connected accounts 为 0；要把需要的工具接上，在 Composio dashboard 用管理员账号连接共享 API Key，不要在群里输出授权链接。
- 本环境 `NO_PROXY`/`no_proxy` 中含有 `[::1]` 时，某些 httpx/Composio SDK 版本会因 URL 解析失败报 `Invalid port: ':1]'`；可临时 `env -u NO_PROXY -u no_proxy ...` 或在 httpx 中 `trust_env=False`。
- 不要把当前 53 个工具误认为全部都已可用；只有免认证工具或已连接 API Key 的工具能执行。

### 7.5 当前临时插件（`nonebot-plugin-mcpclient` 0.1.2）已知点

- `/mcp <server> <tool> [args...]` 会把参数拼成 `{"input": "..."}`，不适合复杂 schema；只适合简单测试。
- 工具缓存只在启动或显式 `clear_mcp_cache()` 后重建；配置中的 `MCP_CACHE_TTL` 实际没有被用于失效判断。
- `allowed_users` 默认无限制（不配时所有人可用），生产必须限制；应按 session id 形如 `onebotv11+<group_id>+<user_id>` 或 `onebotv11+private+<user_id>` 配置。
- `mcp_admin.py` 是临时超管命令（/mcp-tools /mcp-refresh /mcp-call）演示；这应被自建 `mcp_manager` 替代，不要把它当最终权限体系。

---

## 8. 部署与运维设计

### 8.1 目标 Compose 拓扑

最终预计服务：

- `nonebot`：NoneBot2 业务核心（FastAPI/ASGI，内部 8080，只 expose 不发布）。
- `napcat`：OneBot v11 协议端，WebUI `127.0.0.1:6099:6099`（登录后去掉），登录态/配置持久化挂载。
- `postgres`：PG 16 + pgvector（内部端口 5432，不发布）。
- `neo4j`：Neo4j 5 Community（内部 7687，不发布；浏览器 7474 如要开仅 loopback/临时）。
- 可选：`secedgar-mcp`（若不在宿主运行就容器化）、单独的 `mcp-gateway`（后续如需隔离）。
- 网络：自定义 bridge `qqbot`；服务名即 DNS；容器间通信不需要发布端口。

必须的健康检查/依赖：

```yaml
nonebot:
  depends_on:
    postgres: { condition: service_healthy }
    neo4j: { condition: service_healthy }
  healthcheck:
    test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"]
napcat:
  depends_on:
    nonebot: { condition: service_healthy }
```

- NoneBot 环境：`ENVIRONMENT=prod`、`PYTHONUNBUFFERED=1`；`.env` 里 `HOST=0.0.0.0`、`PORT=8080`。
- 共享目录：两个容器挂同一路径（约定 `/shared`）；文件用 `file:///shared/...`；注意权限/UID。
- 现有旧 `qqbot-stack` compose 仍只有 `nonebot`、`napcat` 两个服务；PG/Neo4j 尚未实现，以上为待办。
- 资源：4 服务调优后约 1.2–2.0 GB；Docker Desktop/WSL2 另有 0.8–1.5 GB。8 GB 主机可跑，16 GB 更稳。Neo4j 默认可能占 0.6–1.2 GB；用 heap/pagecache 参数压到 0.5–0.8 GB 左右。PG `shared_buffers=128MB`；MySQL 不引入。
- 备份：PG `pg_dump -Fc`、Neo4j `neo4j-admin database dump`；注意 Neo4j dump 需要停库或安排；7 日/4 周轮转；D 盘保存；至少做恢复演练。
- 日志：结构化 JSON/请求 ID 贯穿 chat→retrieval→LLM→tool→DB→MCP；日志脱敏（不要打印密钥）；日志/MPC 参数结果摘要控制长度。

---

## 9. 实施路线（M0–M4）

### M0 基础链路
- 在 Inari 落 root 文件、Docker Compose（含 PG/Neo4j）、健康检查。
- NapCat 扫码、反向 WS、NoneBot `/ping`、基本 LLM 对话占位跑通。
- 验收：服务 healthy；8080/DB 端口不暴露；QQ 能收到回复；重启容器持久化不丢 QQ 登录。

### M1 PG 记忆检索
- PG schema + migrations + pgvector；记忆抽取任务（先复用摘要/触发模型）；embedding；混合检索；上下文注入；token 预算记录。
- 保留一个小额度滚动摘要兜底。
- 验收：能答一周前事实；跨群不串；对比原生摘要，token 有下降且质量不降。

### M2 Neo4j 图谱
- 实体/关系抽取；PG outbox → Neo4j worker；别名/归一/置信度；1–2 跳检索。
- 验收：关系类问题可答；PG/图一致；跨群隔离；失败重试/恢复。

### M3 MCP/Tool 治理
- 自建 `mcp_manager`，支持 stdio/streamablehttp + Composio 远端；工具缓存/刷新/测试；服务/工具开关；scope policy；调用日志；审批/一次性确认；可接 Valyu/Context7/SEEDGAR。
- 替换 `nonebot-plugin-mcpclient` 演示。
- 验收：禁用某工具后模型不可见且执行被拒；每次调用有审计；本地与 Composio 工具可同时工作；坏 MCP 不拖垮主聊天。

### M4 控制台/运维
- `frontend/console`（轻量 Web）与 Admin API；MCP 管理、工具开关、日志、记忆浏览/删除、配置版本。
- 备份/恢复演练、升级/迁移脚本、评测集。
- 验收：管理员可不开终端完成基本运维；恢复测试通过。

---

## 10. 尚未定/需向用户确认的事项

- 具体 LLM 供应商/模型/embedding 模型、API Key、上下文窗口和预算（目前只确定 OpenAI 兼容、远程）。
- QQ 触发规则最终参数（默认见 §5.1）；是否允许主动插话/学习群聊。
- 记忆默认策略（自动抽取阈值、重要度、遗忘/导出规则）和群管理员权限模型。
- 管理后台技术栈（Web 前端选型）和登录方式（单 token vs 管理员 QQ 绑定）。
- `system/verticals/` 是否真的需要，还是以后删除。
- 是否把 `secedgar` MCP 容器化到 Compose（现在依赖宿主 systemd，仅本机可用）；是否把 Context7/Composio 也统一进自建 MCP manager 配置。
- 哪些 Composio 公共工具允许普通群成员直接使用；哪些仅管理员。当前建议：公开只读工具可开放，写/付费/敏感工具管理员专属。
- 旧 qqbot-stack 到 Inari 的迁移方式（建议：新建 Inari 根文件，挑需要的 Compose/README/配置，不搬 `.env` 明文入库）。

---

## 11. 下一步给接手者的建议

1. 先在 Inari 根建 `README.md`、`.env.example`、`.gitignore`、`requirements.txt`，并补 `docs/architecture` 的本文件对应设计。
2. 把旧 `qqbot-stack` 中已跑通的 NapCat/NoneBot 配置迁到 Inari 的 `docker/` 与 `system/adapters` 思路；迁密钥到 Inari `.env` 时只复制值、不回显、不入库。
3. 按 M0 先落地 Compose + healthcheck（PG/Neo4j 加进依赖顺序）+ OneBot 方向。
4. 按层补端口/适配器骨架，再实现 ChatUnit/MemoryUnit/GraphUnit；不要一开始做庞大控制台。
5. 对任何来自外部（Composio、工具、网页）的文本按不可信数据处理；权限/审计是验收项。
6. 每做完一个阶段，给用户报告改了什么、验证结果、下一步；大改动前先给方案。

---

## 附录：已验证的关键检查

- NoneBot + `nonebot-plugin-mcpclient` 能加载本地 stdio 演示工具、Composio 会话元工具、`secedgar` MCP（16 个工具）与 Context7 直连 MCP（8 个工具）。
- 新 Composio session 的 MCP `list_tools` 返回 3 个元工具；`COMPOSIO_MULTI_EXECUTE_TOOL` 曾调用 `HACKERNEWS_GET_LATEST_POSTS` 成功。
- 容器到 `host.docker.internal:3010` 的 TCP 连通性测试通过（`extra_hosts: host.docker.internal:host-gateway`）。
- Context7 直连 MCP 测试返回 8 个工具。
- 本机环境注意：`docker compose`（v2）可用；旧 `docker-compose` v1 曾崩溃；Docker daemon 状态可能变化，先检查。
- 旧 `qqbot-stack` README 有 NoneBot 部署步骤、NapCat 反向 WS 配置、排错表，可作为迁移起点。

---

**接手前先核对当前磁盘状态**：本文写作时 Inari 只有目录骨架；如果后续已经加过代码，先以磁盘实际内容为准，并遵守 §0 的工作方式。
