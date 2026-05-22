# NY Harness

> 企业辅助开发 Harness — 轻量级开发工具集

## 项目结构

```
ny-harness/
├── skills/                    # 所有 Skill
│   ├── task-manager/         # 任务状态管理（第一期）
│   ├── task-plan/            # 任务规划
│   ├── task-executor/        # 执行单元驱动
│   └── ...
│
├── tools/                     # 公共组件
│   ├── sqlite_client.py      # SQLite 操作封装
│   ├── task_state.py         # 任务状态机
│   └── config.py             # 配置管理
│
└── docs/                      # 设计文档
```

## 第一期：task-manager

## 新需求开发流程

新需求从文档导入到开发执行的推荐链路见：

- [docs/ny-harness-usage.md](docs/ny-harness-usage.md)：面向用户的开始方式、确认节点和推进指令
- [docs/requirement-development-flow.md](docs/requirement-development-flow.md)

当前默认流程是 `requirement-map` 做粗粒度/细粒度需求分析，用户确认候选 subTask 后写入 `task-manager`，再由 `task-manager` 调起 `task-executor` 使用 `package-develop-then-review` 执行开发包。

### 安装

```bash
cd ny-harness
pip install -e .
```

### 使用

```bash
# 创建任务
python -m skills.task-manager.src.cli create "修复登录bug" --project game-server

# 查看任务
python -m skills.task-manager.src.cli get <task_id>

# 搜索任务
python -m skills.task-manager.src.cli search "登录"

# 添加子任务
python -m skills.task-manager.src.cli add-subtask <task_id> "定位根因" --acceptance "输出报告"

# 领取子任务
python -m skills.task-manager.src.cli poll --task-id <task_id>

# 更新子任务
python -m skills.task-manager.src.cli update-subtask <subtask_id> --status done

# 完成任务
python -m skills.task-manager.src.cli close <task_id>
```

### 测试

```bash
pytest skills/task-manager/tests/
```

## 状态

**第一期开发中**
