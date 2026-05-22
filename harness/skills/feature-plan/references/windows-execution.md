# Windows Execution Rules

## 固定工作目录

执行 `feature-plan` 工具时，PowerShell 工作目录必须是 ny-harness 根目录：

```powershell
Set-Location C:\NuoYaIdle\Client\AI\skills\ny-harness
```

如果 ny-harness 是符号链接，也仍以项目内挂载路径为准。

## Python 工具入口

固定设置：

```powershell
$env:PYTHONPATH = "skills/feature-plan/src"
```

然后只通过模块入口执行工具：

```powershell
python -m feature_plan_tools.extract_requirements <source-doc> <output-dir>
python -m feature_plan_tools.planner_state init <output-dir> --max-active-blocks 3
python -m feature_plan_tools.split_site <output-dir>
python -m feature_plan_tools.comments install-assets <output-dir>
python -m feature_plan_tools.validator <output-dir>
```

## PowerShell 边界

PowerShell 只负责：

- 设置工作目录。
- 设置 `PYTHONPATH`。
- 调用固定 Python 模块。
- 使用 `rg` 搜索文本。
- 使用 `Get-ChildItem` 查看文件列表。

PowerShell 不得负责：

- 解析大型 JSON。
- 用 `ConvertFrom-Json` 处理中文、多行或大型产物。
- 拼接长 Python inline 脚本。
- 用复杂管道修改 feature point JSON。

## 长脚本规则

长 Python 逻辑必须保存为 UTF-8 `.py` 文件，再执行：

```powershell
$env:PYTHONPATH = "skills/feature-plan/src"
python -m feature_plan_tools.run_temp_script <script.py> -- <args>
```

不要把长脚本直接塞进 PowerShell 命令行。不要在 PowerShell here-string 里承载大段中文 JSON 或 Python 代码。

## JSON 读写规则

所有正式产物 JSON 读写必须使用 Python `json` 模块和 `Path(...).read_text/write_text(encoding="utf-8")`。

脚本只能做结构化读写、状态推进、hash、依赖完整性检查和 HTML 渲染。脚本不得写入 `implementation_steps`、`implementation_sections`、`file_changes.planned_change` 等语义实现内容。

## 控制台编码规则

PowerShell 控制台经常把 UTF-8 中文内容显示成乱码。`Get-Content`、`Select-String` 或命令输出中的乱码只能视为显示层现象，不能直接判定文件内容损坏。

验证中文内容时必须使用 Python 按 UTF-8 读取文件，例如：

```powershell
python -c "from pathlib import Path; print(Path('<file>').read_text(encoding='utf-8')[:500])"
```

如果 Python UTF-8 读取正常，但 PowerShell 输出乱码，不得修改产物或重新生成语义内容；只记录为控制台编码问题。只有 Python UTF-8 读取也出现乱码，才允许追查抽取、合并或写入链路。

## 报错重试规则

同一命令失败后最多重试一次。重试必须改变策略，例如：

- 从 PowerShell JSON 管道改为 Python 脚本。
- 从 inline 命令改为落盘脚本。
- 从全文读取改为 `rg` 后局部读取。

禁止同一种 PowerShell 语法错误或路径错误反复重试。失败原因应记录到 `reviews/execution-log.md` 或当前会话说明中，不得污染最终 HTML。
