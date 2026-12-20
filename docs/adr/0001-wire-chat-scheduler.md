# ADR-0001：将 ChatModule 与 ChatScheduler 接入生产消息链

- 状态：Accepted
- 日期：2026-12-20

## 背景

仓库已存在 `ChatScenario`、`ChatModule` 与 `ChatScheduler`，但生产消息分发仍直接调用 `ChatResponder`。这使 debounce、cooldown 和单群串行配置成为死配置，也令对象图与架构文档不一致。

原 Scheduler 入口为 fire-and-forget `submit()`，而 `MessageDispatcher.handle()` 必须等待并返回回复列表，两者无法形成可靠的请求/响应契约。

## 决策

采用可等待的场景契约：

```python
class ChatScenario(Protocol):
    async def respond(
        self, request: ChatRequest, *, is_group: bool
    ) -> str | None: ...
```

Scheduler 提供泛型 `run()`：

- 被更新消息 debounce 替换时返回 `None`；
- cooldown 命中时返回 `None`；
- 正常执行时返回业务结果；
- 业务异常继续向调用方传播，不伪装成节流；
- `close()` 取消并回收 Scheduler 自己创建的任务。

生产组合根读取 `InteractionSettings`，构造一个 `ChatScheduler` 与一个 `ChatModule`。`MessageDispatcher` 的 chat 分支优先调用 `ChatScenario`；兼容期保留 responder 直连回退，以便独立测试和渐进迁移。

## 后果

正面影响：

- `CHAT_DEBOUNCE_SECONDS`、`CHAT_COOLDOWN_SECONDS`、`CHAT_GROUP_SERIALIZE` 进入真实生产路径；
- 消息适配器仍保持框架无关；
- 调度丢弃与业务失败语义可区分；
- 组合根测试可防止以后再次出现假接线。

代价与后续：

- 同用户 cooldown 目前仍是跨 scope 的全局语义，保持旧实现兼容；
- 兼容 `submit()` 暂时保留，后续确认无调用方后删除；
- QQ 真实并发事件仍需补生产冒烟自动化。
