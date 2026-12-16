# 2026-12-16 — 启用 BAAI/bge-m3 Embedding 与混合检索

## 配置

- 提供方：SiliconFlow OpenAI 兼容端点 `https://api.siliconflow.cn/v1`
- 模型：`BAAI/bge-m3`
- 维度：`1024`
- `EMBEDDING_*` 已写入根级 `.env`；`.env.example` 使用占位 Key 并包含同模型配置。

## 验证

- 实测 `/embeddings`：HTTP 200，2 条输入返回 2 个 1024 维向量，模型为 `BAAI/bge-m3`。
- NoneBot 重新部署后启动日志：`chat_model=deepseek-flash utility_model=deepseek-flash embedding=BAAI/bge-m3/1024d`；真实 Bot 已重连。
- 真实混合检索烟雾测试：
  - 记忆以 `BAAI/bge-m3` 写入 1024 维向量。
  - 第二轮检索日志同时包含 `vector` 与 `keyword` 来源。
  - 回复正确识别“美式咖啡”；测试 scope 已清理。

## 说明

- Embedding 调用失败时仍自动降级到关键词单路，不阻断对话。
- 向量检索按 `embedding_model + embedding_dim` 过滤；更换模型后旧向量不会混检。
- Embedding 密钥曾在聊天中出现，建议验证完成后到提供方控制台轮换并同步更新根级 `.env`。
