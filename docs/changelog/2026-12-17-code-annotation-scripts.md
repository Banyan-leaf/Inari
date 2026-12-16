# 代码注释化与脚本目录收口

## 目的

把 Inari 的 Python 源码统一成 DawnSys 风格，便于后续维护和代码审查；同时把备份/恢复脚本从仓库根目录收拢到 `system/scripts/`。

## 注释化

- 覆盖范围：`system/` 下 155 个 Python 文件 + 根入口 `start_clean.py`，共 156 个文件。
- 统一文件头：
  - shebang
  - `# Inari · <模块标题>`
  - `# 文件：<相对路径>`
  - `# 版本：随 Inari 仓库统一管理`
  - `# 依赖：<导入模块>`
  - `# 联动：<反向导入方>`
  - `# 层级：L0/L1/L2/L3/Adapter/Composition/Shared/L4/Test`
- 为缺失的模块补充模块 docstring。
- 为顶层类、业务类、方法和函数补充 docstring；包含参数类型和返回值类型说明。
- 为主要实现增加 DawnSys 风格的分段标记：

```python
# ============================================================================
# 1. 主要实现
# ============================================================================
```

- 保留已有模块说明、函数说明和代码逻辑，不改变运行时行为。
- 单行协议方法、嵌套函数和函数内闭包不强行扩写，避免生成无意义注释。
- 前端 `frontend/console/app.js` 增加同风格的 JS 文件头。

当前覆盖率：

- 系统模块 docstring：155 / 155
- 类与函数 docstring：939 / 1120
- 未补全项主要是单行协议方法、嵌套函数和函数内闭包

## 脚本目录收口

根目录 `scripts/` 已删除，全部脚本迁移到 `system/scripts/`：

- `system/scripts/backup.sh`
- `system/scripts/backup_cron.sh`
- `system/scripts/restore.sh`

同时处理：

- 脚本 `ROOT` 从上一级修正为项目根目录的 `../..`
- `backup_cron.sh` 使用自身目录定位 `backup.sh`
- README、架构文档、变更文档中的引用全部改为 `system/scripts/...`
- shell 脚本增加与 Python 相同的文件头说明
- `bash -n` 语法检查通过

## 验证

- Python AST 全量语法校验通过
- 单元测试：100 项通过
- 集成测试：29 项通过
- `eval_m4`：`overall_ok=True`
- 根目录 `scripts/` 已不存在
- 未发现遗漏的根级 `scripts/backup*` 或 `scripts/restore*` 引用
