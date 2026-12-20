<p align="center">
  <img src="docs/assets/inari-header.jpg" alt="Inari" width="360">
</p>

<h1 align="center">Inari</h1>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/QQ-OneBot%20v11-12B7F5?logo=tencentqq&logoColor=white" alt="OneBot v11">
  <img src="https://img.shields.io/badge/SnowLuma-v2.4.2-2F74C0" alt="SnowLuma">
  <img src="https://img.shields.io/badge/AstrBot-plugin-FF6B6B" alt="AstrBot">
  <img src="https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Neo4j-5.26-008CC1?logo=neo4j&logoColor=white" alt="Neo4j">
  <img src="https://img.shields.io/badge/DeepSeek-LLM-4D6BFE" alt="DeepSeek">
  <img src="https://img.shields.io/badge/MCP-Tools-6B7280" alt="MCP">
  <img src="https://img.shields.io/badge/Composio-53%20Toolkits-111827" alt="Composio">
  <img src="https://img.shields.io/badge/License-Apache--2.0-D22128?logo=apache&logoColor=white" alt="Apache-2.0">
</p>

Inari 是一个面向 QQ 群聊和私聊的长期记忆型 AI 机器人。它以 **SnowLuma + AstrBot** 作为 QQ 接入层，以 Inari 自研核心负责对话、记忆、知识图谱、工具调用、权限审批和管理台。

当前默认人格是「白麗月汐」（代号：稻荷）。Inari 使用 PostgreSQL + pgvector 保存消息和长期记忆，使用 Neo4j 保存可重建的知识图谱投影，通过 MCP / Composio 接入外部工具，并提供 Run-Studio 专属文件分发能力。

> 一句话概括：这不是一个只负责聊天的机器人，而是一个带有人格、跨会话长期记忆、知识图谱、工具调用、权限治理和本地管理台的 QQ AI 助手。

## 核心特性

- **长期对话记忆**：自动抽取事实、偏好、身份、关系和事件；支持语义向量 + 关键词混合检索、会话摘要、记忆替代与失效。
- **群聊／私聊统一记忆**：当前用户的个人记忆可跨私聊和群聊召回；群共享记忆、群内黑话和群友定义可在授权范围内使用。
- **身份与别名解析**：支持群名片、QQ 昵称、手工别名（`user_aliases`）、称呼解析、查询扩展和 `<known_identities>` 身份提示。
- **知识图谱**：从记忆抽取实体与关系，PostgreSQL 保存图真相源，Neo4j 保存投影；支持低置信度关系审核与重建。
- **两级工具目录**：模型先看到 MCP server / Composio 工具包目录，再按需展开小工具 schema，最后执行具体工具调用。
- **权限与审批**：按 scope、管理员身份、工具风险等级、速率限制和审批状态控制工具调用，并记录工具审计。
- **Run-Studio 分发**：通过 QQ 命令生成带 QQ 水印的专属副本 zip，并根据邀请码签发 `license.json`。
- **本地管理台**：记忆编辑、别名管理、工具开关、审批、图谱审核、任务队列、审计和评测报告。
- **可观测与可恢复**：检索日志、管理审计、后台任务队列、备份恢复脚本、Embedding 重建和图谱重建。
- **可验证的分层架构**：`core` 保留纯规则，`units` 编排用例，`ports` 显式声明能力，`adapters` 负责 I/O；51 个 Protocol 均有唯一生产实现、组合根装配和自动门禁。
- **本地优先和最小暴露**：数据库、管理台、SnowLuma 和远程桌面默认只绑定本机回环地址。

## 系统架构

```text
QQ
 │
 ▼
SnowLuma（OneBot v11）──反向 WebSocket──▶ AstrBot（aiocqhttp）
                                              │
                                              ▼
                                   astrbot_plugin_inari
                                              │
                 ┌────────────────────┴────────────────────┐
                 ▼                                         ▼
      MessageDispatcher                            Admin HTTP / Delivery
                 │                                         │
                 ▼                                         ▼
  ChatModule / CommandScenario                 AdminUnit / RunStudioScenario
                 └────────────────────┬────────────────────┘
                                      ▼
                         Inari Core（system/）
       Driving Adapters → Verticals → Units → Core / Ports → Driven Adapters
                                      │
              ┌───────────────────────┼────────────────────────┐
              ▼                       ▼                        ▼
       DeepSeek / Embedding   PostgreSQL + pgvector   Neo4j 图投影 / 外部 MCP

管理台：Quart /admin/api/*（Inari Core 进程内）
Run-Studio：独立工作区 + provision_recipient.py + SQLite 水印记录
```

### 组件职责

当前分层、生产对象图、提示词链路与持久化事务边界见 [当前生产架构](docs/architecture/current-architecture.md)。该文档中的 Mermaid 图可直接在 Obsidian 查看。

| 组件 | 职责 |
|---|---|
| **SnowLuma** | QQ 协议端，负责 QQ 登录、收发消息、远程桌面和 OneBot v11 WebSocket 客户端能力 |
| **AstrBot** | 平台框架，负责 aiocqhttp 平台适配、插件生命周期和 Dashboard |
| **astrbot_plugin_inari** | 把 QQ 事件翻译成 Inari `InboundRoute`，并承载 Inari 管理台 HTTP 服务 |
| **Driving Adapters** | 把 QQ 事件、HTTP 请求和 Run-Studio 调用翻译为端口输入，不承载业务规则 |
| **Vertical Scenarios** | `ChatModule`、`CommandScenario`、`RunStudioScenario` 分别编排聊天、命令和文件分发用例 |
| **Application Units** | `ChatUnit`、`MemoryUnit`、`GraphUnit`、`ToolUnit`、`AdminUnit` 等负责用例编排、后台处理与恢复，不直接持有数据库连接 |
| **Core / Ports** | `core` 承担路由、上下文、对话构建、记忆写入策略和工具执行策略；`ports` 定义跨层 Protocol |
| **Composition** | `bootstrap`、`runtime` 与 `production_bindings` 构造对象图、启动 worker，并由测试验证全部 Protocol 绑定 |
| **PostgreSQL** | 业务事实源：消息、记忆、向量、摘要、档案、别名、图谱投影、任务和审计 |
| **Neo4j** | 从 PostgreSQL 图真相源投影出来的实体关系图，用于图检索 |
| **Run-Studio 分发器** | 调用外部 `provision_recipient.py` 生成用户专属 zip 和授权文件 |

### 架构门禁

- **两层类型门禁**：全部生产代码通过 Pyright basic；`ports`、`core`、`composition`、全部 `units`、`adapters` 与生产 vertical 全量通过 Pyright strict，当前均为 0 errors / 0 warnings。
- **契约实现闭环**：51 个 Protocol 都有唯一生产实现映射，由组合根构造并自动验证；driving adapter 的端口调用必须由 Protocol 显式声明。
- **边界守卫**：`units` 禁止导入 asyncpg、持有 pool 或直接 acquire 连接；`core` 禁止用 `getattr` 探测协议外能力；架构测试阻止反向跨层依赖。
- **HTTP 契约快照**：管理 API 与 `/health` 使用金色响应快照，冻结路由清单、状态码、响应头、JSON 包络、输入校验和服务调用参数。
- **隔离的集成测试**：测试自动使用独立 `inari_test` 数据库，不依赖也不干扰生产 worker 的回合、图谱抽取与 outbox 队列。
- **复杂度观测**：`python system/scripts/architecture_metrics.py` 输出复杂度与超长函数 advisory，不以机械阈值阻断构建。

### 数据流

1. QQ 消息进入 SnowLuma，经 OneBot v11 反向 WebSocket 送到 AstrBot。
2. `astrbot_plugin_inari` 识别私聊、群聊、@、引用和命令，构造 `InboundRoute` 并交给 `MessageDispatcher`。
3. Inari Router 生成 `RouteDecision`，由 `ChatModule`、`CommandScenario` 或 `RunStudioScenario` 执行对应场景。
4. 普通聊天执行：最近消息 → 查询改写 → 记忆检索 → 图谱检索 → 身份解析 → 系统提示组装 → DeepSeek 回复。
5. 回复落库后，后台 worker 异步执行会话摘要和长期记忆抽取；抽取功能可由 `MEMORY_EXTRACTION_ENABLED` 独立关闭。
6. 新记忆写入后，图谱抽取任务异步生成实体/关系，再投影到 Neo4j。
7. 管理台和数据库客户端可查询这些数据，并进行审核、修正和重建。

## 核心能力

### 1. 对话与角色

- 默认人格 `SOC-A002`，角色「稻荷 / 白麗月汐」。
- 人格仅注入聊天系统提示；记忆抽取、查询改写和摘要使用中性提示。
- 聊天、指代改写和记忆抽取使用 DeepSeek 在线模型；当前默认 `deepseek-flash`，支持思考模式。
- 支持群聊上下文中的 QQ 号、群名片和显示名识别；群聊历史消息会带发送者和群昵称。
- 回复会经过文风守卫，减少模板句、套话、Markdown 格式和机械式追问。
- 支持 QQ 工具调用的审批和自动续跑。

### 2. 长期记忆

记忆系统由三部分组成：

- **消息历史**：`messages` 表保存私聊/群聊对话。
- **长期记忆**：`memories` 表保存事实、偏好、事件和关系，支持向量和置信度。
- **会话摘要**：`conversation_summaries` 表保存滚动摘要，作为长上下文兜底。

记忆检索使用：

- pgvector 语义向量检索（当前 `BAAI/bge-m3`，1024 维）
- jieba + pg_trgm 关键词检索
- RRF 融合排序
- 作用域、主题用户和共享记忆过滤
- 预算控制的 `<memory_data>` 注入

#### 跨私聊和群聊

- 记忆按 `group:<群号>` 和 `private:<QQ号>` 存储。
- `MEMORY_UNIFY_USER_SCOPES=true` 时，群聊会召回当前用户在其他会话的个人记忆，私聊会召回当前用户所在群的个人记忆。
- 群共享记忆（`subject_user_id IS NULL`）可由群成员在群聊和相应私聊中检索。
- 跨会话近期消息会按预算带入，并标注 `[私聊]` 或 `[群聊:<群号>]`，防止模型把不同会话的上下文混淆。

#### 别名和身份解析

- `user_aliases` 保存手工别名，例如“小纸 → QQ 2781401562”。
- 群名片和 QQ 昵称在档案更新时自动同步到别名表。
- 检索前会解析当前消息中的称呼，扩展查询词，并向模型注入 `<known_identities>` 候选身份。
- 同一称呼对应多个 QQ 时，会作为候选身份提示，不直接武断绑定。

#### 记忆写入与纠错

- 抽取器只保存稳定、跨会话有用的信息；寒暄、一次性请求、敏感凭据不保存。
- 支持 `supersedes` 替代被否定的旧记忆；写入前会做内容精确查重和标点/空白归一化查重。
- 抽取器会拒绝把“比如叫别人纸阁下”这类第三人称举例误判成用户自称。
- 群内通用定义可标记为 `shared: true`，存为群共享记忆。
- `/correct` 或管理台编辑会重新生成向量、清除旧图证据并重排图谱抽取。
- 可选择停用、遗忘或修正单条记忆。

> Inari 有“持续积累、可检索、可纠正的长期记忆能力”，但没有在线更新 LLM 权重的自学习/微调能力。它属于外部记忆增强型系统，不是模型自我训练系统。

### 3. 知识图谱

- 实体类型：`Person / Group / Topic / Project / Event`
- 常见关系：`PREFERS / OWNS / LIVES_IN / WORKS_AS / MEMBER_OF / PART_OF / RELATES_TO / CAUSED / KNOWS / LOCATED_IN`
- PostgreSQL 中的 `graph_entities`、`graph_relations`、`memory_entities`、`graph_relation_evidence` 是图数据真相源。
- Neo4j 保存 `:Entity`、`:Memory`、`:REL`、`:ABOUT` 投影，可随时重建。
- 图谱抽取通过独立 `graph_extract_jobs` 队列执行；Neo4j 同步通过 `graph_outbox` 重试和恢复。
- 检索时从当前用户或关键词实体出发查询邻居关系，注入 `<graph_data>` 数据边界。
- 低置信度关系进入 `pending`，由管理台审核后激活。
- 记忆内容修改后，可重置该记忆的图关联、重新抽取并同步 Neo4j。

### 4. 工具系统

工具由 `McpManager` 统一管理：

- 原生 MCP server：当前包含 `companyenrich`、`predictleads`、`brightdata`、`secedgar`、`context7`、`valyu`。
- Composio：当前约 53 个公共安全工具包，入口为 `composio`。
- 个人敏感工具包（Gmail、Calendar、Drive、HubSpot、Notion 等）不迁移到 Inari。
- 两级工具目录：
  - 第一步：系统提示中的 `<tool_catalog>` 告诉模型有哪些大工具/工具包。
  - 第二步：模型调用 `inari_select_tools` 展开小工具 schema。
  - 第三步：模型调用 `inari_call_tool` 执行具体工具。
- 工具风险分为 `read`、`write`、`dangerous`；写工具和危险工具受管理员、审批、确认码、速率限制约束。
- 工具调用、审批、超时、拒绝和失败会进入审计日志。

在本次架构整编的最终运行验收中，7 个唯一 MCP server 均为 `ok`，共注册 118 个工具：`composio` 3、`secedgar` 16、`context7` 9、`companyenrich` 7、`predictleads` 49、`brightdata` 22、`valyu` 12。工具数量随远端服务更新而变化。

当前默认：

```env
TOOL_TWO_LEVEL_ENABLED=true
TOOL_ROUTER_ENABLED=false
TOOL_MAX_ROUNDS=8
TOOL_TIMEOUT_SECONDS=45
TOOL_TOTAL_TIMEOUT_SECONDS=180
```

### 5. Run-Studio 分发

Inari 支持通过 QQ 命令交付用户专属的 Run-Studio 文件：

- `/Run-Studio-Help`：返回规则说明。
- `/Run-Studio-Get`：
  1. `@用户` 回复“好的”
  2. 以发送者 QQ 作为水印
  3. 生成目录 `Run-Studio-<群昵称>-<QQ号>`
  4. 打包为 zip，`@用户` 发送
- `/Run-Studio-Check <邀请码/请求码>`：
  1. `@用户` 回复“好的”
  2. 读取邀请码
  3. 调用分发脚本生成 `license.json`
  4. `@用户` 发送授权文件

部署要求：

- Run-Studio 工作区挂到 `RUN_STUDIO_HOST_DIR`（容器内 `/opt/run-studio`）
- 授权私钥只读挂到 `RUN_STUDIO_PRIVATE_KEY_HOST`（容器内 `/run/secrets/run_studio_private.txt`）
- 生成文件输出到 `/shared/run-studio`
- 分发脚本 `provision_recipient.py` 在注入水印后自动写入 Run-Studio 根目录的 `run-studio-recipients.sqlite3`，记录水印值、QQ、群昵称、目录和时间

Run-Studio SQLite 只保存分发记录，不参与聊天记忆检索。

### 6. 管理台

管理台运行在 Inari 插件进程内，通过 `http://127.0.0.1:18080/admin` 访问，使用 `.env` 中的 `ADMIN_API_TOKEN` Bearer Token 鉴权。

功能包括：

- 概览统计与运行时配置
- 记忆浏览、编辑、软删除、向量重建
- 别名注册表查看、保存、停用
- 工具清单、启停、权限策略
- MCP server 管理和刷新
- 工具审批列表、批准、拒绝
- 任务队列
- 图谱待审核关系
- 管理审计、工具审计、用量日志
- 配置快照、回滚
- 记忆评测与 M4 验收报告

管理 API 的兼容契约由 `system/tests/contracts/admin_http_v1.json` 金色快照回归测试保护。

管理台支持 URL 自动登录：

```text
http://127.0.0.1:18080/admin?token=<ADMIN_API_TOKEN>
```

前端读入 Token 后会保存到 `sessionStorage` 并从地址栏移除。本地自动登录快捷方式只应放在被 gitignore 的 `docker/shared/` 或本机桌面。

## 项目结构

```text
Inari/
├── Dockerfile
├── docker-compose.yml
├── README.md
├── requirements.txt
├── .env.example
├── pyrightconfig.json              # 全架构 strict 门禁
├── pyrightconfig.production.json   # 全生产代码 basic 门禁
├── typings/                        # asyncpg / quart / jieba 的第三方类型桩
├── integrations/
│   └── astrbot_plugin_inari/       # AstrBot 插件（QQ 桥接、HTTP 服务）
├── system/
│   ├── verticals/                  # ChatModule / CommandScenario / RunStudioScenario
│   ├── units/
│   │   ├── ChatUnit/               # 对话编排
│   │   ├── MemoryUnit/             # 记忆检索、抽取、写入策略接入、命令
│   │   ├── GraphUnit/              # 图谱抽取、同步、检索
│   │   ├── ToolUnit/               # MCP、Composio、执行策略与审批协调
│   │   ├── AdminUnit/              # 管理台应用服务与兼容 façade
│   │   ├── AuditUnit/
│   │   ├── LlmUnit/
│   │   ├── McpUnit/
│   │   ├── PermissionUnit/
│   │   └── ProfileUnit/
│   ├── core/                       # 路由、上下文、对话构建、记忆策略、工具执行策略
│   ├── ports/                      # 入站/出站 Protocol 与能力仓储契约
│   ├── adapters/
│   │   ├── driving/                # MessageDispatcher、拆分后的 Admin HTTP routes、触发规则
│   │   └── driven/                 # PostgreSQL 分责 repository、Neo4j、模型、MCP、Run-Studio
│   ├── composition/                # bootstrap、runtime、production_bindings
│   ├── shared/                     # 配置、提示词加载和观测设施
│   ├── config/                     # 提示词、人格、工具元数据、Composio 清单
│   ├── sql/                        # PostgreSQL 迁移与 Neo4j 脚本
│   ├── scripts/                    # 迁移、备份、恢复、重建、评测
│   └── tests/
│       ├── unit/                   # 单元、架构与契约测试
│       ├── integration/            # 独立测试库上的 PostgreSQL / 图 / MCP 集成测试
│       └── contracts/              # Admin HTTP 金色响应快照
├── frontend/console/               # 管理台前端
├── docker/
│   ├── astrbot/                    # AstrBot 首次启动配置
│   ├── snowluma/                   # QQ 登录态和配置持久化
│   ├── data/                       # 数据库备份与日志
│   └── shared/                     # 运行期 JSONL、报告、生成物和本地快捷方式
├── docs/
│   ├── adr/                        # 架构决策记录
│   └── architecture/               # 当前架构与历史里程碑文档
└── logs/
```

## 快速开始

### 1. 环境要求

- Windows + WSL2 或 Linux
- Docker / Docker Compose
- 可用的 QQ 小号
- DeepSeek API Key
- 如需语义检索，使用 OpenAI 兼容 Embedding 服务（当前使用 SiliconFlow `BAAI/bge-m3`）
- 可使用公网的模型/工具接口

### 2. 准备 `.env`

```bash
cp .env.example .env
```

至少检查并配置：

```text
SNOWLUMA_VNC_PASSWD
ONEBOT_ACCESS_TOKEN
ASTRBOT_DASHBOARD_PASSWORD
ADMIN_API_TOKEN
POSTGRES_PASSWORD
NEO4J_PASSWORD
DEEPSEEK_API_KEY
SUPERUSERS
```

其他常用配置：

```text
PERSONA_ID=SOC-A002
EMBEDDING_BASE_URL
EMBEDDING_API_KEY
EMBEDDING_MODEL
EMBEDDING_DIM
GRAPH_*
MEMORY_*
TOOL_*
MCP_*
```

Run-Studio 还需要：

```text
RUN_STUDIO_HOST_DIR
RUN_STUDIO_PRIVATE_KEY_HOST
RUN_STUDIO_OUT_DIR
RUN_STUDIO_PRIVATE_KEY
RUN_STUDIO_SCRIPT
```

真实 `.env` 不进入 git。

### 3. 准备 SnowLuma 镜像

项目使用固定版本 `v2.4.2`，通过归档镜像脚本下载和校验：

```bash
python3 system/scripts/fetch_snowluma_image.py
```

本地镜像名为：

```text
docker.m.daocloud.io/motricseven7/snowluma:v2.4.2
```

### 4. 启动服务

```bash
docker compose up -d --build
docker compose ps
```

`migrate` 是一次性服务，执行 PostgreSQL 迁移后退出。期望状态：

```text
inari-astrbot      healthy
inari-postgres     healthy
inari-neo4j        healthy
inari-snowluma     运行中
inari-migrate      Exited (0)
```

### 5. 登录 QQ

1. 打开 `http://127.0.0.1:6081`（noVNC）。
2. 使用 `.env` 中的 `SNOWLUMA_VNC_PASSWD` 登录，或在 noVNC 页面中输入密码。
3. 在远程桌面中扫描机器人小号的 QQ 登录二维码。
4. 打开 `http://127.0.0.1:5099` 进入 SnowLuma WebUI。
5. 为机器人小号配置 OneBot v11 WebSocket 客户端：

```text
URL: ws://astrbot:6199/ws
Access Token: 与 ONEBOT_ACCESS_TOKEN 相同
消息格式: Array
```

6. 保存并启用，确认 AstrBot 日志出现 `aiocqhttp` 已连接。

VNC 支持自动连接参数：

```text
http://127.0.0.1:6081/vnc.html?autoconnect=true&resize=scale&reconnect=true&password=<SNOWLUMA_VNC_PASSWD>
```

自动登录 `.url` 文件只保存在本机，不提交到仓库。

### 6. AstrBot 与 Inari 入口

- AstrBot Dashboard：`http://127.0.0.1:6185`
- Inari 健康检查：`http://127.0.0.1:18080/health`
- Inari 管理台：`http://127.0.0.1:18080/admin`
- 数据库：见下文“数据库与桌面访问”
- 插件运行目录：`/app/system` 与宿主机 `system/` 绑定
- 修改代码后重启 AstrBot：

```bash
docker compose restart astrbot
```

## 配置说明

主要配置都放在 `.env`，`.env.example` 中有完整模板。

### 必填/核心配置

| 配置 | 说明 |
|---|---|
| `SUPERUSERS` | 管理员 QQ 列表 JSON，不要填机器人 QQ |
| `SNOWLUMA_VNC_PASSWD` | SnowLuma noVNC 密码 |
| `ONEBOT_ACCESS_TOKEN` | SnowLuma ↔ AstrBot OneBot Token |
| `ASTRBOT_DASHBOARD_PASSWORD` | AstrBot Dashboard 密码 |
| `ADMIN_API_TOKEN` | Inari 管理台 Bearer Token |
| `POSTGRES_PASSWORD` | PostgreSQL 密码 |
| `NEO4J_PASSWORD` | Neo4j 密码 |
| `DEEPSEEK_API_KEY` | DeepSeek API Key |
| `EMBEDDING_API_KEY` | Embedding 服务 Key |

### 记忆相关

```text
MEMORY_TOP_K
MEMORY_CANDIDATE_LIMIT
MEMORY_RECENT_MESSAGES
MEMORY_MAX_BLOCK_CHARS
MEMORY_MAX_TOKENS
SUMMARY_ENABLED
SUMMARY_UPDATE_EVERY_MESSAGES
MEMORY_UNIFY_USER_SCOPES
MEMORY_CROSS_SCOPE_RECENT_MESSAGES
MEMORY_CROSS_SCOPE_GROUP_RECENT_MESSAGES
MEMORY_CROSS_SCOPE_HISTORY_MAX_CHARS
EXTRACTION_MAX_ATTEMPTS
```

### 图谱相关

```text
GRAPH_ENABLED
GRAPH_MAX_HOPS
GRAPH_MAX_EDGES
GRAPH_MAX_SEED_ENTITIES
GRAPH_MIN_RELATION_CONFIDENCE
GRAPH_QUERY_TIMEOUT_SECONDS
GRAPH_OUTBOX_MAX_ATTEMPTS
GRAPH_EXTRACT_MAX_ATTEMPTS
NEO4J_URI
NEO4J_USER
NEO4J_PASSWORD
```

### 工具相关

```text
TOOL_ENABLED
TOOL_TWO_LEVEL_ENABLED
TOOL_ROUTER_ENABLED
TOOL_MAX_ROUNDS
TOOL_TIMEOUT_SECONDS
TOOL_TOTAL_TIMEOUT_SECONDS
TOOL_RATE_LIMIT_PER_MINUTE
TOOL_ALLOWED_TOOLS
MCP_SERVERS_FILE
MCP_SERVERS_JSON
```

`MCP_*` 的配置以 `.env.example` 和 `system/config/mcp_servers.example.json` 为准。

## QQ 触发规则和命令

### 触发规则

- 私聊：直接发送消息即可。
- 群聊必须满足以下之一：
  - 真实 `@机器人`
  - 引用机器人消息
  - 纯文本前缀 `@稻荷`
  - 纯文本前缀 `@白麗月汐`
- 群聊有节流：同用户防抖、单用户冷却、单群串行；命令不受冷却影响。
- `/help`、`/memory`、`/forget`、`/correct`、Run-Studio 等命令均由 Inari 自己处理；AstrBot 不会抢答。

### 常用命令

| 命令 | 作用 |
|---|---|
| `/ping` | 连通性测试 |
| `/help` | 查看帮助 |
| `/whoami` | 查看当前 QQ、群名片、显示名和记忆归属 |
| `/memory` | 查看当前用户长期记忆及 8 位 ID |
| `/remember <内容>` | 直接写入一条长期记忆 |
| `/correct <记忆ID前8位> <新内容>` | 更正记忆并重算向量、重建图谱 |
| `/forget <记忆ID前8位或关键词>` | 精确遗忘匹配记忆 |
| `/forget me` | 清空当前用户/私聊记忆 |
| `/forget-all` | 管理员清理当前会话全部记忆 |
| `/approvals` | 查看待审批工具调用 |
| `/approve <编号> [确认码]` | 批准工具调用 |
| `/deny <编号>` | 拒绝工具调用 |
| `/Run-Studio-Help` | Run-Studio 规则说明 |
| `/Run-Studio-Get` | 生成并发送专属 Run-Studio zip |
| `/Run-Studio-Check <邀请码>` | 生成并发送 `license.json` |

直接说“忘掉我”或“忘记我”也可触发遗忘流程。

## 数据库与桌面访问

### PostgreSQL

- 主机：`127.0.0.1`
- 端口：`15432`
- 数据库：`inari`
- 用户：`inari`
- 密码：`.env` 中 `POSTGRES_PASSWORD`
- 推荐客户端：DBeaver、pgAdmin4、DataGrip

DBeaver / pgAdmin4 连接时要注意：

- 不要连本机 `5432`，那是另一个 PostgreSQL。
- 数据库必须选择 `inari`，不是 `postgres`。
- 连接后确认：

```sql
SELECT current_database(), current_user, count(*)
FROM pg_tables
WHERE schemaname = 'public';
```

应得到数据库 `inari`、用户 `inari`、当前约 24 张公开表。

### Neo4j

- Browser：`http://127.0.0.1:7474`
- Bolt：`bolt://127.0.0.1:7687`
- 用户名：`neo4j`
- 密码：`.env` 中 `NEO4J_PASSWORD`

Neo4j Desktop 使用：

```text
Add → Remote connection
Connection URL: bolt://127.0.0.1:7687
Username: neo4j
Password: NEO4J_PASSWORD
```

不要用 `http://127.0.0.1:7474` 连接 Neo4j Desktop 的远程连接；7474 是 HTTP Browser 地址。

### 常用数据表

- `messages`：私聊/群聊消息
- `memories`：长期记忆、向量、置信度
- `conversation_summaries`：会话摘要
- `user_profiles`：QQ 昵称
- `group_member_profiles`：群名片/群昵称
- `user_aliases`：别名注册表
- `graph_entities` / `graph_relations` / `memory_entities`：图谱数据
- `graph_outbox` / `graph_extract_jobs`：图同步任务
- `turn_jobs`：对话后处理任务
- `retrieval_logs`：检索日志
- `tool_audit_logs` / `admin_audit_logs`：审计日志

## 运维与验证

### 备份和恢复

```bash
# 真实备份（Neo4j 离线 dump 期间会短暂停止 Neo4j）
./system/scripts/backup.sh

# 非破坏恢复演练
./system/scripts/restore.sh docker/data/backups/<timestamp> --drill

# 生产恢复（高风险，会停服务并覆盖数据库）
RESTORE_CONFIRM=YES ./system/scripts/restore.sh docker/data/backups/<timestamp> --yes
```

备份目录包含 PostgreSQL dump、Neo4j dump、`.env` 快照和 SHA256 校验；`.env` 备份含真实密钥，必须限制访问。

### Embedding 重建

```bash
docker compose exec -T astrbot python /app/system/scripts/reindex_embeddings.py --dry-run
docker compose exec -T astrbot python /app/system/scripts/reindex_embeddings.py --batch-size 32
```

### 图谱重建

```bash
docker compose exec -T astrbot python /app/system/scripts/rebuild_graph_projection.py --dry-run
docker compose exec -T astrbot python /app/system/scripts/rebuild_graph_projection.py
docker compose exec -T astrbot python /app/system/scripts/rebuild_graph_projection.py --re-extract
```

### 单元测试与契约快照

```bash
docker compose exec -T -w /app -e PYTHONPATH=/app/system astrbot \
  python -m unittest discover -s system/tests/unit -p "test_*.py"
```

当前 173 项单元测试通过，包含架构守卫、Protocol 绑定、adapter 契约和 Admin HTTP 金色快照。快照文件为 `system/tests/contracts/admin_http_v1.json`，覆盖全部 33 条 `/admin/api/*` 路由、49 个成功/错误场景以及 `/health`。

### 集成测试

```bash
docker compose exec -T -w /app -e PYTHONPATH=/app/system astrbot \
  python -m unittest discover -s system/tests/integration -p "test_*.py"
```

当前 32 项集成测试通过。测试连接辅助模块默认使用 `TEST_POSTGRES_DB=inari_test`，缺失时自动创建测试库，并在迁移后运行 PostgreSQL、图谱、MCP transport、审批生命周期和后台恢复用例。即使生产 AstrBot worker 正在轮询业务库 `inari`，测试任务也不会被生产 worker 抢占。

### 静态检查与架构度量

在仓库根目录执行：

```bash
# 全生产代码 basic：0 errors / 0 warnings
npx --yes pyright -p pyrightconfig.production.json

# 全架构路径 strict：ports/core/composition/units/adapters/生产 vertical
npx --yes pyright -p pyrightconfig.json

# 复杂度与超长函数 advisory
python system/scripts/architecture_metrics.py
```

### 常用检查

```bash
docker compose ps
docker compose logs --tail 100 inari-astrbot
docker compose logs --tail 100 inari-snowluma
curl http://127.0.0.1:18080/health
```

## 安全与数据边界

- PostgreSQL `15432`、Neo4j `7474/7687`、管理台 `18080`、SnowLuma/noVNC `5099/6081` 默认只绑定宿主机回环地址，不面向局域网。
- 数据库和工具密码只放在根目录 `.env`，不提交、不打印、不写入日志。
- 日志中的 Token/密码/Authorization 等字段会自动脱敏。
- 自动登录的 `.url` 快捷方式包含密码或 Token，只能保存在被 gitignore 的 `docker/shared/` 或本机桌面。
- 长期记忆按 scope 隔离；群聊共享记忆和用户个人记忆按权限边界检索。
- Composio 的个人敏感工具包没有迁移到当前 Inari 实例。
- Run-Studio 私钥只读挂载，SQLite 仅记录水印分发信息，不参与聊天记忆。

## 当前状态与后续

当前已完成：

- **架构整编 Phase 0–8**：生产对象图、场景接线、端口契约、胖 Service 拆分、持久化分责、静态门禁与文档收口全部完成
- **可验证契约**：51 个 Protocol 生产绑定、driving adapter AST 守卫、双层 Pyright 门禁与 Admin HTTP 金色响应快照
- SnowLuma + AstrBot 技术栈迁移
- Inari 对话、长期记忆、会话摘要、图谱投影与工具调用
- 跨私聊/群聊记忆、群共享记忆和近期跨会话上下文
- 别名注册表、身份解析、别名管理台
- `/remember`、`/correct`、`/forget` 统一记忆命令
- 记忆修改后的自动重嵌入和图谱重建
- 两级 MCP / Composio 工具目录
- 文件分发和接收者水印记录
- 本地管理台、审计、备份和评测脚本
- 独立 `inari_test` 集成测试库与无竞争的后台任务验证链路

后续方向：

- 更完整的事实冲突裁决和记忆衰减策略
- 实体消歧、孤儿实体清理和图检索排序
- MCP 密钥应用层加密
- 更完整的备份定时运维和生产恢复演练
- 更多公共 MCP 接入和工具批量审批

更多架构细节见 [docs/architecture](docs/architecture)，配置模板见 [.env.example](.env.example)。

## 许可证

本项目采用 [Apache License 2.0](LICENSE)。
