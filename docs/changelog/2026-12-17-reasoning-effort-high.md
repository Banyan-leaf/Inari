# DeepSeek 思考强度切换为 high

## 变更

- `DeepSeekSettings` 新增 `reasoning_effort` 字段，默认 `high`，允许 `low` / `medium` / `high`。
- 通过环境变量 `DEEPSEEK_REASONING_EFFORT` 配置；非法值启动时报错。
- `DeepSeekClient` 不再硬编码 `reasoning_effort: "low"`，改用配置值。
- 生产 `.env` 和 `.env.example` 增加 `DEEPSEEK_REASONING_EFFORT=high`。
- 更新 README 与 M1 架构说明。

## 验证

- 单元测试：`DeepSeekClientTest.test_payload_enables_high_thinking_and_selects_model` 通过
- 全量单元测试：100 项通过
- nonebot 容器重建后：`DEEPSEEK_REASONING_EFFORT=high`、`DeepSeekSettings.reasoning_effort=high`
- 直接调用生产 DeepSeek API 成功；计算题测试返回 `reasoning_tokens=34`
- 注意：验证期间 NapCat 的 QQ 账号处于离线等待扫码状态，需要重新登录后才能验证 QQ 聊天；该状态与思考强度配置无关
