# 2026-12-16 — flash 低强度思考、移除 max_tokens、保存思考内容

## 变更

- DeepSeek 模型统一为 `deepseek-flash`（chat 与 utility 均是）。
- 请求改为 `thinking: {"type": "enabled"}` + `reasoning_effort: "low"`。
- 移除所有 `max_tokens` 硬限制：
  - `LlmClient.chat` 与 `DeepSeekClient` 不再接受/发送 `max_tokens`。
  - `ChatService`、`QueryRewriter`、`MemoryExtractor` 不再传入 `max_tokens`。
  - 删除 `CHAT_MAX_TOKENS` 配置。
- 回复说话长度只由系统提示词约束：默认约 80–200 个汉字、最多两个短段，仅在用户明确要求详细展开时放宽。
- 新增迁移 `system/sql/postgres/migrations/0003_reasoning.sql`：
  - `messages.reasoning_content TEXT`
  - `memories.reasoning_content TEXT`
- `LlmResponse` 新增 `reasoning_content` 与 `reasoning_tokens`；解析 DeepSeek 响应中的 `message.reasoning_content` 和 `usage.completion_tokens_details.reasoning_tokens`。
- 助手消息保存回复思考；记忆抽取结果将抽取模型的思考内容保存到每条记忆。
- 思考内容只持久化，不注入检索上下文、不回显给 QQ 用户。

## 验证

- 单元测试 26 项、PostgreSQL/对话集成测试 4 项通过：
  - 断言请求体不含 `max_tokens`、`thinking.type == enabled`、`reasoning_effort == low`。
  - 断言助手消息与抽取记忆的 `reasoning_content` 落库。
- 真实 DeepSeek 烟雾测试：
  - flash + low thinking 正常返回正文与思考内容。
  - 助手消息两轮保存思考长度 34、146 字符，记录 reasoning_tokens 24、94。
  - 抽取记忆“用户喜欢喝美式咖啡。”“用户平时住在上海。”各保存 148 字符思考内容。
  - 测试 scope 已清理。
- 生产启动日志：`chat_model=deepseek-flash utility_model=deepseek-flash`，真实 Bot 已重连。
- `schema_migrations` 已记录 `0003_reasoning`，`messages` 与 `memories` 均存在 `reasoning_content` 列。
