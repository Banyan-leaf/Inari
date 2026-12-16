# 群聊身份隔离阶段 1：按 QQ 过滤记忆

## 行为

- 群聊自动检索（向量 / 关键词 / 混合）传入当前发送者 QQ，只召回：
  - `subject_user_id = 当前 QQ` 的私有记忆
  - `subject_user_id IS NULL` 的群共享记忆
- 精确重复记忆查询 `find_exact_memory` 支持 `subject_user_id` 与 `include_shared`，不再把其他群成员的相同内容当成当前用户的旧记忆。
- 记忆抽取候选（supersedes 候选）同样按当前 QQ 过滤。
- 群聊记忆上下文块增加归属标签：`self` / `shared` / `other`；过滤后正常只会出现前两种。
- 私聊 scope 保持原有行为；未传 `subject_user_id` 的旧调用保持兼容。

## 代码

- `system/ports/db/memory.py`
- `system/adapters/driven/persistence/postgres_memory.py`
- `system/units/MemoryUnit/retrieval.py`
- `system/core/context/pipeline.py`
- `system/core/context/memory_builder.py`
- `system/units/ChatUnit/service.py`

## 测试

- 单元测试：83 项通过
- 集成测试：26 项通过（新增同群 A/B 记忆隔离、共享记忆、精确查重测试）
- `eval_m4`：`overall_ok=True`
- 生产重启与私聊冒烟通过

## 下一步

阶段 2：将当前发言人 QQ / 显示名和历史消息发送者身份注入 DialogBuilder 的 LLM 上下文。


## 阶段 2：身份进入对话上下文

- 新增 `ports.chat.ActorIdentity`；`InboundRoute` 和 `ChatRequest` 携带 QQ 身份与 display_name。
- OneBot `sender.card` 优先于 `sender.nickname`，群聊与私聊分别解析 display_name。
- `DialogBuilder` system prompt 增加 `<current_speaker>`；群聊历史 user 消息带 `[QQ:<id>]`，当前消息带 `[QQ:<id> | display_name]`。
- display_name 做 HTML 转义与长度限制，不参与身份匹配。
- 新增阶段 2 单测；单元测试达到 86 项。


## 阶段 3：用户档案与 /whoami（已完成）

- 迁移 `0020_user_profiles.sql`：新增 `user_profiles`、`group_member_profiles`。
- 新增 `ports/profile.py`、`adapters/driven/persistence/postgres_profiles.py`、`units/ProfileUnit/service.py`。
- OneBot 每条入站消息更新 QQ 昵称与群名片；群名片清空时清空数据库中的 card，昵称回退展示。
- 新增 `/whoami`：输出 QQ、会话/群号、群名片、QQ 昵称、显示名、记忆归属。
- 群聊 display_name 优先级：群名片 > QQ 昵称 > QQ号；昵称/群名片只用于展示，不作为身份键。
- 实测私聊/群聊 `/whoami` 通过，档案表已落库并清理探测数据。
- 单元测试达到 88 项；集成测试新增档案仓储用例。


## 阶段 4：图谱按 QQ 隔离（已完成）

- 迁移 `0021_graph_ownership.sql`：`graph_entities` / `graph_relations` 增加 `subject_user_id`；实体唯一键改为包含归属（`NULLS NOT DISTINCT`），旧数据按 memory_entities / graph_relation_evidence 的唯一主体回填，无法判定归属的保留为空（群共享）。
- `GraphService` 从记忆主体写图谱归属；同群不同 QQ 不再合并私有实体/关系；共享记忆（subject NULL）生成共享图谱。
- PostgreSQL 图谱种子检索和 Neo4j 邻居检索增加当前 QQ/共享过滤；Neo4j 实体、关系同步 `subject_user_id`。
- 新增同群不同 QQ 图谱隔离测试与共享图谱可见测试；图谱集成测试通过。
- 单元测试 88 项、集成测试 28 项；迁移 `0021_graph_ownership`；`eval_m4` 通过。


## 阶段 5：最终验收与双用户群聊回归（已完成）

- 全量测试：单元测试 88 项、集成测试 28 项通过；`eval_m4` 为 `overall_ok=True`。
- 架构与布局：8 项架构测试通过；空目录 0、`.gitkeep` 0；最新迁移 `0021_graph_ownership`。
- 双用户群聊 QQ 冒烟：
  - 同群 QQ A `/whoami` 返回 A 的 QQ 与群名片 A；
  - 同群 QQ B `/whoami` 返回 B 的 QQ 与群名片 B；
  - A `/memory` 只显示 A 私有记忆；
  - B `/memory` 只显示 B 私有记忆；
  - 群聊普通对话通过 ChatModule/Scheduler 正常回复；
  - 探测记忆、消息、图谱、任务和用户档案已全部清理。
- 生产 nonebot 重启后 healthy，日志无错误；最终图谱归属查询与共享/私有测试通过。
