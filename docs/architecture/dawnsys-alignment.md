# DawnSys 对齐规划（Inari）

> [!warning] 历史演进文档
> 本页记录 DawnSys 对齐阶段的决策与当时验收数字。当前生产对象图、测试门禁和 Mermaid 链路以 [[current-architecture|Inari 当前生产架构]] 为准。

## 目标

参考 DawnSys 的分层与内核职责，重新规划 Inari：

- `core/` 是协议无关的内核，承载路由、上下文、对话构建、工具调用循环和纯函数工具。
- `units/` 是领域能力单元，承载对话编排、LLM、记忆、图谱、工具、MCP、权限、调度、审计和管理服务。
- `verticals/` 是 Inari 场景编排层，只保留实际需要的 `ChatModule`。
- `ports/` 定义抽象边界；`adapters/` 负责协议和基础设施；`composition/` 只负责依赖装配与生命周期。

参考原则，不复制 DawnSys 的 Flask 单体 `core/engine.py`、企业业务 units、全局 service locator `composition/container.py`。Inari 使用 AstrBot 插件层 + 框架无关核心与构造器注入（管理台 HTTP 使用 Quart）。

## 当前差距

| 规划位置 | Phase A 前实际位置 |
|---|---|
| `core/router` | `adapters/driving/onebot/handlers.py` |
| `core/context` 完整上下文管线 | `units/ChatUnit/service.py` |
| `core/dialog` | 未建，在 ChatUnit 中拼 prompt |
| `units/LlmUnit` | `ChatUnit._complete_with_retry` + `adapters/driven/ai` |
| `units/SchedulerUnit` | `adapters/driving/onebot/scheduler.py` |
| `verticals` | 上一轮清理被删除 |
| `ports/db` | 端口分散在 `ports/` 顶层 |

## 目标目录

```text
system/
├── core/
│   ├── router/          # 协议无关入站路由、命令解析、路由结果
│   ├── context/         # 最近消息、摘要、记忆、图谱、token 预算
│   ├── dialog/          # system prompt、context、当前消息、回复格式
│   ├── tool_calling/    # 工具调用循环与执行
│   └── utils/           # 纯文本、token、清洗工具
├── units/
│   ├── ChatUnit/        # 只做对话编排
│   ├── LlmUnit/         # 模型调用、重试、usage、降级
│   ├── MemoryUnit/
│   ├── GraphUnit/
│   ├── ToolUnit/
│   ├── McpUnit/
│   ├── PermissionUnit/
│   ├── SchedulerUnit/   # debounce、cooldown、串行、并发限制
│   ├── AuditUnit/
│   └── AdminUnit/
├── verticals/
│   └── ChatModule/      # Inari 群聊/私聊场景编排
├── ports/
│   └── db/              # 兼容入口，逐步承接数据库端口
└── composition/         # 构造器装配与生命周期
```

## 目录处理决定

### 恢复

- `system/core/router/`
- `system/core/utils/`
- `system/units/LlmUnit/`
- `system/units/SchedulerUnit/`
- `system/verticals/ChatModule/`
- `system/ports/db/`（先兼容 re-export）

### 不恢复

- `system/tests/e2e/`：等有真实 E2E 用例再建
- `system/adapters/driven/external/`：MCP 已在 `adapters/driven/mcp/`
- `system/config/policies/`、`system/config/runtime/`：当前策略与运行时配置由数据库/shared settings 承担

## 分阶段计划

### Phase A：架构契约与恢复目录（本阶段）

- 建立本文件
- 恢复目标包，添加明确责任说明
- 新增 `core/router` 的协议无关契约模型
- 恢复 `ports/db` 兼容导出
- 扩展架构守卫：import 边界、目录存在性、core 协议独立性

### Phase B：`core/router`（已完成）

已实现 `core/router` 的 `InboundRoute`、`RouteDecision`、`Router` 与命令解析；OneBot handler 只翻译事件并执行路由结果，不再注册 `on_command` 业务处理器。

把 OneBot handler 中的：

- 私聊/群聊触发判断
- @ / 引用判断
- 命令识别与参数拆分
- `/ping`、`/help`、`/memory`、`/forget`、`/approve`、`/deny`
- ignore 判定

迁入 `core/router`。OneBot handler 只负责将事件翻译为 `InboundRoute`，并执行 `RouteDecision`。

### Phase C：`core/context` + `core/dialog`（已完成）

已新增 `ContextPipeline`、`PreparedContext`、`DialogBuilder`、`ports/context.py`；ChatService 已移除 `_safe_recent_messages`、`_rewrite_query`、`_embed_query`、`_safe_retrieve`、`_candidate_memories`、`_safe_summary`、`_safe_graph_context`、`_build_llm_messages`，改为调用上下文管线与对话构建器。

从 `ChatUnit` 迁出：

- 最近消息、摘要、记忆、图谱检索
- query rewrite / embedding
- token 预算
- system prompt 与消息组装

`ChatUnit` 只接收构建好的上下文，再调用 LlmUnit。

### Phase D：`units/LlmUnit`（已完成）

已新增 `LlmService`：`complete_chat`（重试、工具 schema、温度）、`complete_utility`、`log_usage`；runtime 注入 ChatService，ChatService 不再直接调用 `self._llm.chat`。

从 `ChatUnit` 迁出：

- `_complete_with_retry`
- usage 记录
- 模型选择、工具 schema 传递
- 重试、错误分类、降级提示

具体 HTTP 客户端仍留在 `adapters/driven/ai`。

### Phase E：`units/SchedulerUnit`（已完成）

已新增 `ports/scheduler.py` 与 `units/SchedulerUnit/service.py`；composition 构造并注入调度器，`adapters/driving/onebot/scheduler.py` 已移除。

从 OneBot adapter 迁出：

- 群聊 debounce
- 用户 cooldown
- 单群串行
- 并发限制

OneBot scheduler 变为协议监听器。

### Phase F：场景层与端口收口（已完成）

- `verticals/ChatModule` 已实现群聊/私聊场景编排：通过 `ports.chat_module.ChatScenario` 接收请求，调用 ChatResponder 并经 Scheduler 投递回复。
- `ports/db/` 已承接记忆/图谱/工具/管理端口定义；顶层 `ports/*.py` 保持兼容 re-export。
- `core/utils/` 已承接 `split_reply_text` 与 `estimate_tokens`；OneBot handler、OneBotMessenger、memory_builder 已改用。
- 不为了目录完整而创建无职责模块

### Phase G：验收（已完成）

- [x] 现有 81 项单元测试通过
- [x] 25 项集成测试通过
- [x] 架构守卫 8 项通过
- [x] `eval_m4`：`overall_ok=True`
- [x] 空目录 0、`.gitkeep` 0
- [x] QQ 私聊 `/ping` → `pong`
- [x] QQ 私聊工具调用对话
- [x] QQ 群聊 @ `/ping` → `pong`
- [x] pending 探测数据已清理
- [x] `ChatUnit/service.py` 约 821 → 650 行，上下文、对话构建、LLM、调度职责已分层

## 验收标准

1. `core` 具备真实路由、上下文、对话构建和工具调用职责，而不是纯工具集合。
2. `ChatUnit` 不再直接拼完整上下文、不直接做 LLM 重试。
3. OneBot handler 不再解析业务命令和触发规则。
4. Scheduler 不依赖 OneBot 类型。
5. 架构测试能阻止反向依赖和协议类型泄漏到 `core`。
6. 恢复的目录都有责任归属，不保留无说明的空壳。

## Phase A 完成状态

- [x] 对齐规划文档
- [x] 恢复目标目录与包
- [x] `core/router` 契约模型
- [x] `ports/db` 兼容导出
- [x] 扩展架构守卫
- [x] Phase B：`core/router` 实现，OneBot handler 改为协议适配/单入口路由
- [x] Phase C：`core/context/pipeline.py` 与 `core/dialog/builder.py` 接入 ChatService
- [x] Phase D：`units/LlmUnit/service.py` 接管聊天重试/工具 schema/utility/usage
- [x] Phase E：`units/SchedulerUnit/service.py` 接管 debounce/cooldown/串行；OneBot adapter 只依赖 Scheduler 端口
- [x] Phase F：`verticals/ChatModule`、`core/utils`、`ports/db` 迁移完成
- [x] Phase G：全量测试、QQ 冒烟与文档收口完成


## 最终状态（Phase A–G 完成）

### 职责分布

| 层 | 主要职责 |
|---|---|
| `core/router` | 协议无关路由、触发判断、命令解析 |
| `core/context` | 最近消息、query rewrite、embedding、记忆/图谱检索与预算 |
| `core/dialog` | system prompt、上下文块、历史与当前消息组装 |
| `core/tool_calling` | LLM 工具循环 |
| `core/utils` | 回复切段、token 估算 |
| `units/LlmUnit` | chat/utility 调用、重试、工具 schema、usage |
| `units/SchedulerUnit` | debounce、cooldown、单群串行、任务关闭 |
| `units/ChatUnit` | 对话编排、持久化、后台任务、记忆提取 |
| `verticals/ChatModule` | 群聊/私聊场景提交与回复投递 |
| `adapters/driving/onebot` | 只做协议翻译与路由/场景调用 |
| `ports/db` | 数据库端口定义；顶层 ports 保持兼容 |
| `composition` | 依赖装配、启动/停止、生命周期 |

### 验证记录

- 单元测试：81 项通过
- 集成测试：25 项通过
- M4 验收：`overall_ok=True`
- 生产服务：astrbot/postgres/neo4j/snowluma healthy
- QQ 私聊与群聊冒烟：通过
- 最新数据库迁移：`0019_tool_approval_code`

### 后续非阻塞事项

- DawnSys 的企业业务模块、Flask 单体 engine、全局 service locator 不迁入 Inari。
- `tests/e2e` 与 `adapters/driven/external` 不在当前 v1 需要范围，未恢复。
- 后续如增加真实端到端用例，再建立 `tests/e2e` 并纳入验收。
