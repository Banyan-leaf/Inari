# Inari M3 工具调用架构

> [!warning] 历史里程碑文档
> 本页记录 M3 工具阶段设计。当前 Tool/MCP、审批策略和 adapter→port 门禁见 [[current-architecture|Inari 当前生产架构]]。

## 目标

- 自建 MCP Manager，统一注册、发现、权限过滤、参数校验、执行、审批与审计。
- 在 Chat 中支持函数调用循环，严格控制轮次、单工具与整体超时。
- 工具结果作为不可信数据回填模型，不执行其中的指令。

## 数据模型（迁移 0008/0009/0010）

- `tool_approvals`：
  - id、request_id、scope、user_id、tool_name、arguments_hash、arguments_preview。
  - status：pending / approved / denied / consumed / expired。
  - decided_by_user_id、decided_at、expires_at。
  - request_text、request_is_admin（审批通过后自动续跑原始请求）。
- `tool_audit_logs`：
  - request_id、scope、user_id、tool_name、arguments_hash、arguments_preview。
  - status、approval_id、error_type、latency_ms、result_summary；审批批准/拒绝也会写入审计。
- 迁移 0010：`tool_approvals` 增加原始请求文本与管理员标记。

## 工具模型

- `ToolManifest`：
  - name、description、JSON Schema parameters。
  - risk：`read` / `write` / `dangerous`。
  - admin_only、allowed_scopes、requires_approval、timeout_seconds、enabled。
- `McpManager.list_tool_specs` 按 scope、管理员身份和 enabled 过滤；
  不可见工具不会进入模型工具列表。
- 内置工具：
  - `get_current_time`：北京时间。
  - `echo_text`：回显文本，用于工具链路验证。
  - `count_my_memories`：统计当前 scope 中当前用户相关活跃记忆数。
- 外部 MCP server：支持 stdio（newline JSON-RPC）和 HTTP（JSON/SSE）传输，执行 `initialize`、`tools/list`、`tools/call`；名称加 `mcp_<server>_<tool>` 前缀；按 annotations 映射风险，未知工具默认 `write` 需要审批。
- 外部 MCP 配置来自 `MCP_SERVERS_FILE` 或 `MCP_SERVERS_JSON`；控制台数据库 MCP server 配置也会被加载；启动发现失败仅告警，不影响主聊天。
- 当前 `.env` 已配置 Composio（3 个元工具，admin_only）、SEEDGAR（16）、Context7（16）；真实密钥只在 `.env`。
- MCP 服务发现会写入 `mcp_server_status` 与 `mcp_tools` 缓存；只读外部工具失败重试一次，server 连续 3 次失败熔断 60 秒。
- stdio 子进程只继承 `PATH/HOME/LANG/TZ/PYTHON*` 等最小环境，默认 cwd=`/tmp`，不继承 DB/LLM/Admin Token。
- 数据库 MCP server 的敏感 env/header 只接受 `env:VARIABLE` 引用，运行时从环境解析；原始密钥不进入数据库配置。
- 后台 worker 按 `MCP_RECONNECT_INTERVAL_SECONDS` 检查失败/熔断 server 并自动重连。

## 执行流程

```text
LLM 返回 tool_calls
  → McpManager 解析 JSON 参数并校验 JSON Schema
  → 检查 enabled / scope / admin_only / allowed_tools
  → 检查 tool_policies（deny 优先）与写工具管理员限制
  → 幂等缓存/限流检查
  → MCP 熔断检查
  → 需要审批时：
       已有有效批准 → 消费审批
       否则创建 pending 审批并返回审批编号
  → asyncio.wait_for(tool.execute, min(工具超时, TOOL_TIMEOUT_SECONDS))
  → 写入 tool_audit_logs
  → 结果包进 <tool_result note="..."> 回填模型
```

- Chat 工具循环最多 `TOOL_MAX_ROUNDS` 轮；用完工具轮次后强制进行一次不带工具的最终模型调用。
- 整体工具循环由 `TOOL_TOTAL_TIMEOUT_SECONDS` 包裹；超时返回 fallback，阻断后续调用。
- `write` / `dangerous` 风险仅管理员可见/可执行，并默认强制审批；`dangerous` 仅管理员私聊可用，审批默认 60 秒过期；`read` 可在没有显式 `requires_approval` 时自动执行。
- 审批超时自动标记 expired；批准后相同 scope+user+tool+arguments_hash 的下一次调用执行一次并标记 consumed。
- 审批命令：`/approve <UUID>`、`/deny <UUID>`、`/approvals` 仅超管可用（`/approvals` 全局列出待审批及 scope）；`/approve` 会保存原始请求上下文并自动续跑，把最终回复通过 OneBot API 发回原 scope。
- 幂等：同一 request_id + 工具名 + 参数 hash 的成功结果在同一请求内复用；取消、超时、失败不缓存。
- 策略：`tool_policies` 支持 global/group/private/user，deny 优先，可覆盖强制审批和每分钟限流。
- 配额：全局 `TOOL_TOTAL_MAX_CALLS`、每 scope+用户+工具每分钟 `TOOL_RATE_LIMIT_PER_MINUTE`、全局 `TOOL_ALLOWED_TOOLS` 白名单；超限调用写审计。
- 审计写入失败不阻断工具调用；参数错误、工具不存在、权限拒绝、审批等待/批准/拒绝、幂等复用、限流、超时、取消、成功、失败均分别记录。
- 结构化事件日志：工具调用、MCP 调用等以 JSON Lines 写入 `EVENT_LOG_PATH`（默认 `/shared/inari-events.jsonl`），携带 request_id，敏感字段脱敏。

## LLM 适配

- DeepSeek 请求支持 `tools`、`tool_choice="auto"`、assistant `tool_calls` 与本地 `role=tool` 消息。
- 保持现有 thinking enabled / reasoning_effort low，不设置 max_tokens。
- 中间工具调用响应以 stage=`chat_tool` 记入 `llm_usage_logs`；最终回答记 stage=`chat`。

## 配置

```dotenv
TOOL_ENABLED=true
TOOL_MAX_ROUNDS=3
TOOL_MAX_CALLS_PER_ROUND=8
TOOL_TIMEOUT_SECONDS=20
TOOL_TOTAL_TIMEOUT_SECONDS=60
TOOL_APPROVAL_TIMEOUT_SECONDS=300
TOOL_MAX_RESULT_CHARS=4000
TOOL_TOTAL_MAX_CALLS=12
TOOL_RATE_LIMIT_PER_MINUTE=30
TOOL_ALLOWED_TOOLS=
MCP_ENABLED=true
MCP_SERVERS_FILE=
MCP_SERVERS_JSON=
```

## 验证

- 单元测试覆盖：工具可见性过滤、JSON Schema 校验、权限拒绝、审批创建/批准/消费、审批续跑请求、幂等复用、限流、超时/取消审计、结果边界净化、DeepSeek tools 协议、MCP 配置解析。
- 集成测试覆盖：PG 审批/审计/过期与拒绝、ChatService 真实工具循环与 `<tool_result>` 注入、MCP stdio 发现调用、HTTP JSON/SSE 与 session header、外部工具风险映射。
- 生产真实验证：
  - 模型真实调用 `get_current_time`，`tool_audit_logs` 写入 succeeded 与 request_id。
  - `llm_usage_logs` 出现 `chat_tool` 与最终 `chat` 两阶段。
  - 超管 `/approve`、`/deny` 命令实际更新审批状态并记录决策人。
