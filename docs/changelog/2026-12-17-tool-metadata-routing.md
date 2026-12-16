# 工具可发现性六点加强

## 1. 结构化工具描述

- `ToolManifest` 新增 `category`、`tags`、`when_to_use`、`when_not_to_use`、`returns`、`examples`（`ToolExample`）。
- `ToolManager.list_tool_specs` 通过 `format_tool_description` 把元数据渲染成 LLM 可见说明：用途、类别、标签、适用场景、不适用场景、参数说明、返回、示例。
- 内置工具 `get_current_time`、`echo_text`、`count_my_memories` 已完整填写结构化元数据。

## 2. MCP 本地覆盖/中文描述

- 新增 `system/config/tool_metadata.json`，支持精确工具名和 `mcp_<server>_*` 通配符覆盖。
- 覆盖字段仅限描述类元数据：`description`、`category`、`tags`、`when_to_use`、`when_not_to_use`、`returns`、`examples`；不覆盖权限和风险。
- `ExternalMcpTool` 接入覆盖，McpUnit 在连接/刷新时加载配置；当前为 secedgar、context7、composio 提供中文分类/标签与关键工具的中文说明。

## 3. 详细类别与标签体系

内置类别：

```text
time            时间/日期
memory          长期记忆
diagnostics     诊断/调试
finance         金融/SEC
documentation   文档/代码
integration     第三方集成
search          检索
productivity    办公/效率
general         通用
```

标签用于检索和路由，包含来源、服务器、风险、领域、动作和中文同义需求词，例如 `secedgar`、`mcp`、`read`、`finance`、`公司查询`、`股票代码`、`CIK`。

## 4. 工具路由

- 新增 `units/ToolUnit/router.py` 的 `ToolRouter`。
- 可见工具超过 `TOOL_ROUTER_MIN_TOOLS`（默认 12）时，按当前和最近用户消息 + 工具名称/描述/分类/标签/适用场景/示例进行词法评分，选出最多 `TOOL_ROUTER_LIMIT`（默认 8）个候选交给 LLM。
- `ChatService` 将当前消息和最近 user 消息文本作为路由查询。
- `TOOL_ROUTER_ENABLED=false` 可关闭；低于阈值时保持全量工具清单。

## 5. “何时使用”字段

- `when_to_use`、`when_not_to_use` 独立于 `description`，显式指导模型选择或不选择工具。
- 渲染进 `LlmToolSpec.description`，管理台也可查看。

## 6. 管理台 schema/警告检查

- `ToolManager.tool_inventory` 返回 `category`、`tags`、`when_to_use`、`when_not_to_use`、`returns`、`examples`、`parameters_schema`、`description_formatted`、`schema_valid`、`metadata_warnings`。
- 管理台“工具 / MCP”页以折叠详情展示结构化描述和 JSON Schema。
- 可检测 `missing_description`、`missing_when_to_use`、`invalid_parameters_schema`、`missing_parameter_description`、`missing_returns`。

## 验证

- 单元测试：94 项通过
- 集成测试：28 项通过
- `eval_m4`：`overall_ok=True`
- 生产工具：38 个，均包含描述/分类/适用场景/schema；1 个 MCP 工具因远端 schema 缺少 `sync_response_to_workbench` 字段说明显示元数据警告
- 真实私聊“现在几点了”路由并调用了 `get_current_time`，工具审计状态 `succeeded`
