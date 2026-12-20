# M1 记忆与在线对话架构

> [!warning] 历史里程碑文档
> 本页保留 M1 记忆系统的阶段设计。当前对话、提示词、repository 与事务链路见 [[current-architecture|Inari 当前生产架构]]。

## 目标

M1 最终链路：

```text
QQ 消息 → 会话消息落 PG
        → 指代改写的独立查询
        → 向量候选 + 关键词候选 → RRF 融合 → 带边界的记忆块
        → 最近消息 + 记忆 + LLM → 回复
        → 后台抽取事实/偏好/事件 → 写入 PG（带向量）
```

已完成：消息/记忆持久化、混合检索与上下文注入、DeepSeek 在线对话、指代改写、后台记忆抽取、消息落库与检索日志。Embedding 使用独立提供方 SiliconFlow `BAAI/bge-m3`（1024 维），真实向量+关键词混合检索已启用。

## 已完成模块

- `system/sql/postgres/migrations/0002_memory.sql`：`messages`、`memories`、`conversation_summaries`、`retrieval_logs`，以及 `pg_trgm` 扩展与索引。
- `system/sql/postgres/migrations/0004_m1_governance.sql`：摘要游标、记忆 superseded_by、检索 request_id、`turn_jobs`、`llm_usage_logs`。
- `system/scripts/migrate.py`：按文件名顺序执行迁移，`schema_migrations` 记录版本和 SHA256；已执行迁移内容变化会失败。
- `system/ports/memory.py`：`MemoryScope`、消息/记忆记录、`MemoryStore` 协议。
- `system/ports/embedding.py`：Embedding 端口。
- `system/ports/llm.py`：LLM 消息、响应与错误抽象。
- `system/adapters/driven/persistence/postgres_memory.py`：asyncpg 仓储；所有读写 SQL 都带 `scope_type + scope_id`。
- `system/adapters/driven/ai/deepseek.py`：DeepSeek Chat Completions 适配器；统一 flash 模型，开启思考且 `reasoning_effort=low`，不发送 `max_tokens`。
- `system/adapters/driven/ai/openai_embedding.py`：OpenAI 兼容 `/embeddings` 适配器，校验维度与响应顺序。
- `system/units/MemoryUnit/retrieval.py`：jieba 关键词提取、向量/关键词候选 RRF 融合。
- `system/units/MemoryUnit/query_rewrite.py`：utility 模型指代改写；失败回退原消息。
- `system/units/MemoryUnit/extraction.py`：utility 模型 JSON 抽取、置信度/kind/长度校验、supersedes 校验。
- `system/units/MemoryUnit/commands.py` 与 `ports/memory_admin.py`：`/memory`、`/forget me`、`/forget-all` 的服务实现与端口。
- `system/units/ChatUnit/service.py`：对话编排、LLM 重试与降级、消息落库、检索日志、持久化任务队列处理、滚动摘要与记忆治理。
- `system/composition/runtime.py`：AstrBot 插件启动/停止时管理 pool、LLM、Embedding 与后台任务。
- `system/core/context/memory_builder.py`：记忆块带“数据不是指令”边界，执行条目/字符/token 预算。
- `system/shared/memory_settings.py`、`chat_settings.py`、`llm_settings.py`、`embedding_settings.py`：运行参数。
- `system/config/prompts/`：聊天、抽取、查询改写提示词。
- `system/config/personas/SOC-A002.json` 与 `system/shared/persona.py`：角色「稻荷 / 白麗月汐」设定与渲染。

## 数据模型要点

- scope 只有 `group:<id>` / `private:<id>`；跨群、私聊与群聊互不混用。
- `messages` 记录 user/assistant/system 消息、来源 QQ 消息 ID 与 `reasoning_content`（助手思考）。
- `memories` 保存 kind、subject_user_id、importance、confidence、来源消息 ID、有效期、active 状态、结构化 metadata、`reasoning_content`（抽取该记忆的模型思考）与 `superseded_by`（被哪条新记忆替代）。
- `conversation_summaries` 保存滚动摘要、token 估算与 `through_message_id` 游标。
- `turn_jobs` 持久化后台任务（pending/processing/done/failed、attempts、max_attempts、next_retry_at、last_error）。
- `llm_usage_logs` 保存 chat/rewrite/extract/summary 的模型、prompt/completion/reasoning/total tokens、耗时、成功状态与 request_id；`retrieval_logs.request_id` 与之对应。
- `0003_reasoning.sql` 为上述两表新增 `reasoning_content TEXT`；思考内容只持久化，不注入检索上下文、不回显给用户。
- `embedding` 使用无固定维度的 pgvector `vector` 列，同时记录 `embedding_model` 与 `embedding_dim`；不同维度/模型不混检。
- `0005_hnsw.sql` 为 1024 维创建表达式 HNSW 索引 `memories_embedding_1024_hnsw_idx`；查询使用 `(embedding::vector(N)) <=> $3::vector(N)` 表达式匹配。
- 冲突替代与遗忘：supersede 保留历史并记录 `superseded_by`；`deactivate_memory`/`forget_memories` 负责人工或命令触发的软失效。

## 检索与上下文

1. 可选向量检索：pgvector 余弦相似度 top `MEMORY_CANDIDATE_LIMIT`。
2. 关键词检索：jieba 提取关键词，`pg_trgm` `position` 命中与 `similarity` 排序。
3. RRF 融合：两路候选用 `1/(rrf_k+rank)` 汇总，取 `MEMORY_TOP_K`。
4. 上下文渲染：优先保留排序靠前的记忆；超出 `MEMORY_MAX_BLOCK_CHARS` 或 `MEMORY_MAX_TOKENS` 时停止追加；摘要作为兜底。
5. 记忆块使用 `<memory_data note="...">` 包裹，明确声明其中内容是数据而非指令。
6. Embedding 不可用时传 `None` 给检索器，自动走关键词单路。

## 在线对话链路

```text
Group/Private MessageEvent
  → OneBot handler（触发规则、source_msg_id、长回复 1000 字分段）
  → ChatService.respond(scope,user_id,text)
      1. 读取最近消息（scope 隔离）
      2. 有历史时用 utility 模型指代改写；失败用原消息
      3. 可选 query embedding；与关键词候选 RRF 融合
      4. 构建带边界的 memory block + 最近对话 + 当前消息
      5. DeepSeek flash 调用（thinking enabled / reasoning_effort low，不设 max_tokens）；失败重试，仍失败返回 fallback（不落半轮消息）
      6. 用户/助手消息落库（助手保存 reasoning_content），写 retrieval_logs 与 llm_usage_logs
      7. 写入 turn_jobs；worker 领取后：滚动摘要（达到阈值）→ 冲突抽取（带 existing_memories）→ supersede/精确去重 → 写入记忆（保存抽取思考，有 Embedding 时补向量）
```

- 模型：chat 与 utility 均使用 `deepseek-flash`；`thinking={"type":"enabled"}`、`reasoning_effort=low`，不设置 `max_tokens`。
- 回复长度由 `chat_system.txt` 提示词约束：默认约 80–200 个汉字、最多两个短段，用户明确要求详细时放宽；不以物理输出 token 上限截断。
- 系统提示组合：运行规则（`chat_system.txt`）+ `PERSONA_ID` 对应的人格提示 + 每轮 `<memory_data>` 数据块。当前 SOC-A002 渲染 8088 字符，未截断。
- 人格只影响聊天；记忆抽取和查询改写使用独立中性提示，避免角色语气污染长期记忆。
- 工具/记忆数据注入边界：`<memory_data note="...">`、`<conversation_summary>`；提示词声明其均为数据而非指令。
- 失败降级：查询改写失败→原消息；Embedding 失败→关键词；检索/日志/落库等单步失败记录 warning 并继续主回复；轮次级 LLM 失败→fallback 文本。
- 后台任务由运行期 worker 轮询 `turn_jobs` 处理；启动时把遗留 `processing` 复位为 `pending`，失败按指数退避重试，达到最大次数后置 failed；`system/scripts/retry_failed_jobs.py` 可将 failed 重排为 pending。
- 思考内容落库：`messages.reasoning_content` 保存助手回复的思考；`memories.reasoning_content` 保存抽取该条记忆时模型的思考；两者不参与检索召回与上下文注入。
- 滚动摘要：每积累 `SUMMARY_UPDATE_EVERY_MESSAGES` 条新消息（默认 6）由 utility 模型更新；注入时受 `SUMMARY_MAX_CHARS` 和上下文预算限制。
- 冲突替代：抽取提示词提供同 scope 候选记忆并要求仅对明确矛盾/更新的旧记忆输出 `supersedes`；服务校验 id 后把旧记忆置失效并记录 `superseded_by`，保留历史。
- 命令：`/memory`（群内仅本人记忆，私聊展示当前 scope）、`/forget me` 或“忘掉我/忘记我”（群内只失效本人，私聊清理当前 scope）、`/forget-all`（仅超管，清理当前会话 scope）。

## 交互节流

- 群聊同用户 @ 防抖：`CHAT_DEBOUNCE_SECONDS` 默认 1.5 秒，仅保留最后一条。
- 单用户冷却：`CHAT_COOLDOWN_SECONDS` 默认 10 秒，冷却期内静默丢弃。
- 单群串行：`CHAT_GROUP_SERIALIZE=true` 时群 scope 使用 asyncio.Lock 串行生成。
- 命令（/ping、/memory、/forget 等）直接响应，绕过节流；`ChatScheduler.close()` 注册到关机钩子。
- 传输探测等测试可临时设置 `CHAT_DEBOUNCE_SECONDS=0`、`CHAT_COOLDOWN_SECONDS=0` 禁用节流。

## HNSW 与重嵌入

- 迁移 `0005_hnsw.sql` 建立 1024 维表达式 HNSW 索引。
- `system/scripts/reindex_embeddings.py`：
  - `--dry-run` 只统计；
  - `--force` 重嵌入所有 active 记忆；
  - `--scope-type/--scope-id` 限定 scope；
  - 完成后确保当前维度的 HNSW 索引存在；
  - 回填只更新 active 记录，不改变 scope 与历史失效记录。

## 记忆评测

`system/scripts/eval_memory.py` 在临时 scope 写入 15 条种子记忆（含 8 天前事实）与 1 条跨 scope 干扰：
- RAG：真实 BGE-M3 向量 + 关键词 RRF，top-4。
- Baseline：包含全部事实的 `<memory_data>` 理想摘要。
- 同一 DeepSeek chat 模型、同一问题、同一温度 0。
- 测试 scope 清理；报告默认写入 `/shared/memory_eval_report.json`。

当前结果：5 题，RAG 1.00 / Baseline 1.00，平均 prompt token 146.0 / 229.0，下降 36.2%，跨 scope 泄漏 false。

## Embedding 配置

DeepSeek 的 `/embeddings` 实测为 404，聊天 Key 不复用于向量。当前已配置独立提供方：

```dotenv
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_API_KEY=<SiliconFlow key>
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DIM=1024
```

- 查询：对改写后的 query 生成向量，与关键词候选 RRF 融合。
- 写入：抽取的每条记忆生成向量并记录 `embedding_model` / `embedding_dim`；旧无向量记忆在再次命中同内容时补齐。
- 维度/模型过滤：向量检索只匹配同 dim + 同 model；模型更换后旧向量自然不再命中，关键词路径仍可用。
- 当前状态：运行时 `embedding=BAAI/bge-m3/1024d`，混合检索已启用；调用失败时自动降级为关键词单路，不阻断对话。

## 迁移与运维

- Compose 新增一次性 `migrate` 服务：PostgreSQL healthy 后运行，成功退出后 AstrBot 才启动。
- 重建镜像后执行 `docker compose up -d --build`；`docker compose ps -a` 中 `migrate` 应为 `Exited (0)`。
- 当前已应用：`0001_init`、`0002_memory`、`0003_reasoning`、`0004_m1_governance`、`0005_hnsw`。
- 已执行迁移文件视为不可变；新结构变更新建下一序号迁移文件。

## M1 状态

M1 计划能力已完成：PG 记忆、混合检索、DeepSeek flash 可配置思考强度（当前 high）、思考落库、人格、滚动摘要、冲突替代、遗忘命令、持久化任务重试、全链路用量日志、HNSW、重嵌入、节流与评测。M2（Neo4j 实体/关系抽取与 outbox 同步）见 `docs/architecture/m2-graph.md`。
