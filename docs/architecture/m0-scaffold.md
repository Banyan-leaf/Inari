# M0 基础链路架构

> [!warning] 历史里程碑文档
> 本页记录 M0 阶段的 OneBot 接入设计，所述 `adapters/driving/onebot` 已由 AstrBot plugin + `MessageDispatcher` 取代。当前结构见 [[current-architecture|Inari 当前生产架构]]。

## 目标

在 Inari 内落地可重复启动的 QQ 机器人基础链路：

- SnowLuma（OneBot v11）通过自定义 bridge 网络的反向 WebSocket 连接 AstrBot。
- AstrBot 插件 `astrbot_plugin_inari` 把消息转给 Inari Router，并提供 `/health`、`/ping`、`/help` 与 ChatUnit 占位回复。
- PostgreSQL + pgvector、Neo4j 作为内部依赖服务纳入 Compose 健康检查顺序。
- 密钥集中在根级 `.env`，不进仓库、不打印。

## 依赖方向

```text
adapters/driving/onebot ─┐
adapters/driving/http   ─┼─▶ ports ◀─ units/ChatUnit
composition/bootstrap   ─┘
```

- `ports/` 只依赖标准库。
- `units/` 通过端口接口工作，不导入 AstrBot/OneBot。
- `adapters/` 把外部协议翻译为领域调用，或实现出站端口。
- `composition/bootstrap.py` 是唯一知道具体实现并完成装配的位置。
- `system/` 本身不加 `__init__.py`；`start_clean.py` 把 `system/` 插入 `sys.path`。

## M0 请求链路

```text
Group/Private MessageEvent
  → adapters.driving.onebot.addressing.is_addressed()
      ├─ 私聊：直接通过
      ├─ 群聊 @：event.is_tome()
      └─ 群聊回复：事件 reply 详情或近期已发送 message_id 缓存
  → handlers
      ├─ /ping、/help
      └─ ChatRequest → ports.chat.ChatResponder
                         → units.ChatUnit.service.PlaceholderChatService
  → OneBot v11 Bot.send → QQ
```

## 故障与边界

- `DRIVER` 必须为 ASGI 驱动（`~fastapi`），否则启动期报错。
- `M0` 占位回复不访问网络，也不伪装为 LLM 已完成接入。
- 回复消息 ID 缓存只存在进程内存，重启后清空；OneBot adapter 自身会调用 `get_msg` 解析引用并设置 `to_me`。
- Neo4j 约束脚本位于 `system/sql/neo4j/0001_constraints.cypher`，M0 已初始化，M2 接入图同步时复用。
- PG 表结构与扩展迁移在 M1 改由 `migrate` 一次性服务执行；迁移记录与校验和见 `schema_migrations`。
- 数据库运行数据使用 Docker 命名卷（PG：`inari_postgres_data`，Neo4j：`inari_neo4j_data`）。原因是 `/mnt/d` drvfs 目录在容器内表现为 777 且 chmod 无效，PostgreSQL `initdb` 会失败。日志/备份等需要落在 D 盘的文件继续用 bind mount。
