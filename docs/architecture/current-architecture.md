---
title: Inari 当前生产架构
aliases:
  - 稻荷当前架构
tags:
  - Inari
  - Architecture
  - Mermaid
  - Obsidian
status: current
updated: 2026-12-20
---

# Inari 当前生产架构

> [!info] 文档范围
> 本页描述生产对象图、请求链路和持久化边界。历史阶段文档用于解释演进过程，不再作为当前实现的权威结构图。

## 一、分层与依赖方向

```mermaid
flowchart TB
    QQ["QQ 用户"] --> SNOW["SnowLuma<br/>OneBot v11"]
    SNOW --> PLUGIN["AstrBot Plugin<br/>协议翻译 / 生命周期 / HTTP 托管"]

    subgraph DRIVING["Driving Adapters"]
        DISPATCH["MessageDispatcher"]
        ADMINHTTP["Admin HTTP Routes"]
        DELIVERY["Run Studio Delivery"]
    end

    subgraph SCENARIOS["Vertical Scenarios"]
        CHATSC["ChatModule"]
        CMDSC["CommandScenario"]
        RUNSC["RunStudioScenario"]
    end

    subgraph UNITS["Application Units"]
        CHAT["ChatUnit"]
        MEMORY["MemoryUnit"]
        GRAPH["GraphUnit"]
        TOOL["ToolUnit / McpUnit"]
        ADMIN["AdminUnit"]
        AUDIT["AuditUnit"]
    end

    subgraph CORE["Core Rules"]
        ROUTER["Router"]
        CONTEXT["Context Pipeline"]
        DIALOG["Dialog Builder"]
        TOOLPOLICY["Tool Execution Policy"]
        MEMPOLICY["Memory Write Policy"]
    end

    subgraph PORTS["Ports / Protocols"]
        INPORT["Inbound Ports"]
        OUTPORT["Repository / AI / MCP Ports"]
    end

    subgraph DRIVEN["Driven Adapters"]
        PGADAPTER["PostgreSQL Repositories"]
        NEOADAPTER["Neo4j Projection"]
        AIADAPTER["DeepSeek / Embedding"]
        MCPADAPTER["HTTP / stdio MCP Clients"]
        RUNADAPTER["Run Studio Provisioner"]
    end

    PLUGIN --> DISPATCH
    PLUGIN --> ADMINHTTP
    PLUGIN --> DELIVERY
    DISPATCH --> ROUTER
    DISPATCH --> CHATSC
    DISPATCH --> CMDSC
    DELIVERY --> RUNSC
    CHATSC --> CHAT
    CMDSC --> MEMORY
    CMDSC --> TOOL
    RUNSC --> RUNADAPTER
    ADMINHTTP --> ADMIN
    CHAT --> CONTEXT
    CHAT --> DIALOG
    CHAT --> TOOLPOLICY
    MEMORY --> MEMPOLICY
    UNITS --> INPORT
    UNITS --> OUTPORT
    OUTPORT --> PGADAPTER
    OUTPORT --> NEOADAPTER
    OUTPORT --> AIADAPTER
    OUTPORT --> MCPADAPTER

    classDef core fill:#fef3c7,stroke:#d97706,color:#111;
    classDef unit fill:#dbeafe,stroke:#2563eb,color:#111;
    classDef port fill:#f3e8ff,stroke:#9333ea,color:#111;
    classDef adapter fill:#dcfce7,stroke:#16a34a,color:#111;
    class ROUTER,CONTEXT,DIALOG,TOOLPOLICY,MEMPOLICY core;
    class CHAT,MEMORY,GRAPH,TOOL,ADMIN,AUDIT,CHATSC,CMDSC,RUNSC unit;
    class INPORT,OUTPORT port;
    class DISPATCH,ADMINHTTP,DELIVERY,PGADAPTER,NEOADAPTER,AIADAPTER,MCPADAPTER,RUNADAPTER adapter;
```

依赖只允许指向内层抽象：adapter 不向 core 泄漏框架类型，unit 不持有数据库连接，core 不通过 `getattr` 探测可选能力。

## 二、对话与提示词工程链路

```mermaid
sequenceDiagram
    autonumber
    participant QQ as QQ / OneBot
    participant AD as AstrBot Adapter
    participant RT as Router + Scenario
    participant CP as ContextPipeline
    participant PG as PostgreSQL Memory
    participant KG as GraphService / Neo4j
    participant DB as DialogBuilder
    participant LL as LlmUnit / DeepSeek
    participant TL as Tool Loop
    participant BG as Background Worker

    QQ->>AD: 原始群聊或私聊事件
    AD->>RT: InboundRoute<br/>scope / user / @ / reply / identity
    RT->>CP: ChatRequest
    par 上下文读取
        CP->>PG: recent messages / summary
        CP->>PG: exact + vector + keyword retrieval
        CP->>PG: aliases / cross-scope context
        CP->>KG: graph neighbors
    end
    CP-->>DB: PreparedContext
    Note over DB: persona + system rules<br/>known identities<br/>memory_data + graph_data<br/>history + current message
    DB->>LL: LlmMessage[] + tool schema
    alt 模型请求工具
        LL->>TL: tool calls
        TL->>TL: policy / approval / rate / timeout / audit
        TL->>LL: tool result data boundary
    else 直接回复
        LL-->>RT: assistant response
    end
    RT-->>AD: 文风处理后的回复
    AD-->>QQ: OneBot 消息
    RT->>PG: user + assistant messages
    RT->>BG: enqueue turn job
    BG->>PG: summary / memory extraction
    BG->>KG: graph extraction + outbox projection
```

提示词数据边界：

- 人格只进入聊天 system prompt。
- query rewrite、summary、memory extraction、graph extraction 使用各自的中性提示。
- 记忆、图谱和工具结果按数据块注入，不被视为可执行指令。
- 后台写回不占用在线回复主链路。

## 三、持久化职责

```mermaid
flowchart LR
    CALLER["Units / Admin / Workers"] --> MF["PostgresMemoryStore<br/>compatibility façade"]
    CALLER --> GF["PostgresGraphRepository<br/>compatibility façade"]
    CALLER --> AF["PostgresAdminRepository<br/>compatibility façade"]

    MF --> MC["Conversation"]
    MF --> MI["Identity"]
    MF --> MQ["Memory Query"]
    MF --> MM["Memory Mutation"]
    MF --> MJ["Turn Jobs"]
    MF --> MU["Usage"]

    GF --> GQ["Graph Query"]
    GF --> GW["Graph Write"]
    GF --> GE["Extract Jobs"]
    GF --> GO["Projection Outbox"]

    AF --> AO["Observability"]
    AF --> AM["Admin Memory"]
    AF --> AR["MCP Registry"]
    AF --> AC["Config / Audit"]

    MC --> PG[(PostgreSQL)]
    MI --> PG
    MQ --> PG
    MM --> PG
    MJ --> PG
    MU --> PG
    GQ --> PG
    GW --> PG
    GE --> PG
    GO --> PG
    AO --> PG
    AM --> PG
    AR --> PG
    AC --> PG
    GO --> NEO[(Neo4j Projection)]

    classDef facade fill:#dbeafe,stroke:#2563eb,color:#111;
    classDef repo fill:#dcfce7,stroke:#16a34a,color:#111;
    class MF,GF,AF facade;
    class MC,MI,MQ,MM,MJ,MU,GQ,GW,GE,GO,AO,AM,AR,AC repo;
```

Memory supersession/deactivation/forget 与 relation refresh、graph outbox 重投保留在同一 mutation transaction。Graph save/reset/review 同样不跨 repository 切割事务。

## 四、可执行架构门禁

| 门禁 | 当前要求 |
|---|---|
| Production Pyright | 全部 `system` 生产代码 basic 0/0 |
| Architecture Pyright | ports/core/composition/全部 units 与 adapters/生产 vertical strict 0/0 |
| Protocol bindings | 51 个 Protocol 均映射到生产实现并由组合根构造 |
| Adapter calls | driving adapter 的端口调用必须在 Protocol 中声明 |
| Layer imports | 禁止反向跨层 import |
| Database boundary | units 禁止导入 asyncpg、持有 pool 或 acquire 连接 |
| Core capabilities | core 禁止用 `getattr` 偷渡协议外能力 |
| HTTP contract | Admin API 金色快照覆盖路由、状态码、响应头、包络、输入校验和服务调用参数 |
| Test isolation | 集成测试自动使用独立 `inari_test` 数据库，不接触生产 worker 队列 |
| Complexity | 超过 80 行或复杂度 18 的函数仅产生 advisory，不机械失败 |

常用检查：

```powershell
npx --yes pyright --project pyrightconfig.production.json
npx --yes pyright --project pyrightconfig.json
python system/scripts/architecture_metrics.py
docker exec inari-astrbot sh -lc 'cd /app && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/system python -m unittest discover -s system/tests/unit -p "test_*.py"'
docker exec inari-astrbot sh -lc 'cd /app && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/system python -m unittest discover -s system/tests/integration -p "test_*.py"'
```
