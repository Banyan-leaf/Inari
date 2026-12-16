# 2026-12-16 — M1 治理与验收补齐

## 新增

- 迁移 `0004_m1_governance.sql`：摘要游标、`memories.superseded_by`、`retrieval_logs.request_id`、`turn_jobs`、`llm_usage_logs`。
- 滚动摘要：`summary_update.txt` + `ChatService._maybe_update_summary`，按消息游标增量更新，并注入上下文兜底。
- 记忆冲突替代：抽取提示词传入同 scope 候选记忆，模型输出 `supersedes`；仓储校验/置失效并记录 `superseded_by`；精确内容重复跳过。
- 命令：`/memory`、`/forget me`、文字“忘掉我/忘记我”、超管 `/forget-all`。
- 持久化后台任务 `turn_jobs` + 运行期 worker：启动复位 processing、失败指数退避、最大尝试次数 failed；`retry_failed_jobs.py` 用于补偿重排。
- LLM 用量日志 `llm_usage_logs`：chat/rewrite/extract/summary 的模型、token、思考 token、耗时、成功状态与 request_id。
- 新增配置：`SUMMARY_ENABLED`、`SUMMARY_UPDATE_EVERY_MESSAGES`、`EXTRACTION_MAX_ATTEMPTS`、`EXTRACTION_RETRY_BASE_SECONDS`、`JOB_POLL_SECONDS`。

## 验证

- 单元测试 27 项、集成测试 10 项通过。
- 集成覆盖：摘要生成与注入、supersede、队列重试、四阶段 usage、`/memory` 隐私过滤、`/forget`、8 天前记忆仍可检索。
- 生产链路：模拟 NapCat 三轮真实对话后 3 个任务 done，6 条消息、3 条记忆、滚动摘要生成、usage 阶段齐全且 retrieval request_id 正常。
- 生产命令链路：`/memory` 只展示本人记忆；`/forget me` 与“忘掉我”均软删除成功。
- 真实 DeepSeek 冲突提示词验证：从“住北京”更新为“住上海”时正确返回旧记忆 supersedes。
- 迁移 `0004` 已应用；测试 scope 已清理。

## 仍待补齐（P1）

- 向量 HNSW 索引与模型切换回填脚本。
- 触发防抖/冷却/单群串行控制。
- 完整评测集与纯摘要方案 token/质量对比。
