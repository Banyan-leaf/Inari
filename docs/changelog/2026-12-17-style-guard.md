# 去 AI 味：文风契约与 StyleGuard

## 背景

公开的“去 AI 味”规则强调：

- 禁止模板化对比句（不是……而是……、并非……而是……）
- 禁止“首先/其次/最后”、三连排比、套话和服务式结尾
- 回复末尾不要主动追问或邀请继续对话
- 句子长短自然变化，默认用自然段，少用标题、列表和加粗
- 保持人物语气，只去掉机械模板

参考：
- https://cdn.jsdelivr.net/npm/pi-unslop-rules@0.1.1/src/unslop.md
- https://eu.36kr.com/zh/p/3824601267196037
- https://cdn.technews.tw/2026/04/07/five-prompt-tips-to-eliminate-standard-syntax/

## 实现

- `system/config/prompts/chat_system.txt`：新增文风契约，覆盖结论先行、禁止模板化对比、套话、结构堆砌、结尾追问等。
- `system/config/personas/SOC-A002.json`：把“句尾必带礼貌收尾语”等硬性规则改为按场景自然使用，保留月汐人格。
- `system/core/dialog/style_guard.py`：新增 `StyleGuard`，检测：
  - `contrast_pattern`
  - `filler_phrase`
  - `first_second_last`
  - `markdown_formatting`
  - `trailing_follow_up` / `generic_ending`
- 确定性清理：
  - 移除末尾追问（保留单独的合法问句）
  - 移除末尾“希望对你有帮助”等泛化收尾
  - 移除行首“值得一提的是/总而言之/综上所述”套话
- 可选改写：命中高风险模板句式时调用 utility 模型做一次文风编辑；只改表达，不新增事实；新增 `style_rewrite` 用量阶段。
- ChatService 在工具审批提示追加之前执行文风处理，并写 `style.guard` 结构化事件。
- 新增开关：`STYLE_GUARD_ENABLED=true`、`STYLE_REWRITE_ENABLED=true`。

## 验证

- 单元测试：100 项通过
- 集成测试：29 项通过（新增 ChatService 尾部追问清理测试）
- `eval_m4`：`overall_ok=True`
- 生产聊天冒烟：回复未以追问结尾
- 冒烟探测数据已清理
