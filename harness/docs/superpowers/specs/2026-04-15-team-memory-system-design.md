# Team Memory System - 统一记忆系统设计

> 日期：2026-04-15
> 状态：草稿，待实现

---

## 一、系统定位

统一记忆系统是一个**混合检索记忆仓库**，服务于 AI Agent 和开发者。

**双重用途**：
1. **Agent 上下文注入**：任务执行时自动检索相关记忆，注入上下文
2. **项目规范知识库**：开发者主动查询编码规范、踩坑记录、开发方法

**核心能力**：
- 语义 + 结构 + 关键字 混合检索
- 关联关系导航
- 自动整理（查重、合并、关联发现）
- 多租户隔离（按项目隔离数据）

---

## 二、整体架构

```
┌─────────────────────────────────────────────────────────┐
│  Client Layer                                           │
│  memctl CLI / Agent Skill / MCP Server                  │
└────────────┬──────────────────────────────────────────┘
              │ HTTP JSON
              ▼
┌─────────────────────────────────────────────────────────┐
│  mem-api (FastAPI)                  端口: 8000         │
│                                                          │
│  ┌─────────────────────────────────────────────────┐   │
│  │ QueueRouter                                       │   │
│  │  ├── UpsertQueue   → FIFO 串行                   │   │
│  │  │   保证写入顺序，关联分析按序执行                 │   │
│  │  └── QueryPool     → WorkerPool 并行             │   │
│  │       读取不阻塞写入                              │   │
│  └─────────────────────────────────────────────────┘   │
│                                                          │
│  ┌─────────────────────────────────────────────────┐   │
│  │ MemoryService                                      │   │
│  │  upsert()      写入 + 自动关联推荐                │   │
│  │  query()       混合打分排序检索                   │   │
│  │  query_struct() 纯结构化查询（无向量）            │   │
│  │  organize()     查重/合并/关联重建（后台定时）     │   │
│  └─────────────────────────────────────────────────┘   │
│                                                          │
│  ┌─────────────────────────────────────────────────┐   │
│  │ EmbeddingStub                                     │   │
│  │  本地 sentence-transformers (all-MiniLM-L6-v2)    │   │
│  │  支持配置 CUDA/CPU 策略                          │   │
│  └─────────────────────────────────────────────────┘   │
└────────────┬──────────────────────┬──────────────────────┘
             │                      │
      ┌──────▼──────┐     ┌──────▼──────┐
      │ Qdrant        │     │ Redis        │
      │ 向量存储       │     │ 队列持久化   │
      │ 端口: 6333   │     │ (可选)       │
      └─────────────┘     └─────────────┘
```

### 队列分离设计

- **Upsert 串行**：写入顺序一致，关联分析按序执行不乱序
- **Query 并行**：读取不阻塞写入，Worker Pool 并发处理

---

## 三、数据模型

### 3.1 记忆记录

```python
class MemoryRecord(BaseModel):
    # 身份
    record_id: str              # UUID
    project_id: str             # 项目隔离（多租户）

    # 分类体系（固定分类 + 灵活标签）
    memory_type: MemoryType    # 枚举: spec | pitfall | method | architecture | ...
    tags: list[str]            # 灵活标签: ["VocationShift", "转职条件检测"]

    # 结构化元数据
    module_path: str           # 所属模块: "VocationShift"
    function_name: str          # 所属功能: "VocationShiftMgr.checkPromotion"

    # 内容
    title: str                 # 简短标题
    content_raw: str            # 原始内容（开发者编写）
    content_norm: str          # 规范化内容（见 3.2）
    content_struct: str         # 结构模板描述（见 3.3）

    # 双向量（自动生成）
    vector_semantic: list[float]    # 384维，content_norm 生成
    vector_structural: list[float]  # 384维，content_struct 生成

    # 关联关系
    references: list[str]       # 本记忆参考了哪些 record_id
                                 # 例: ["4f0d2a71..."] 表示"这条记忆用了那一条作为参考"

    # 可见性
    visibility: Visibility      # PRIVATE | SHARED | PUBLIC
    # PRIVATE: 仅创建者可见
    # SHARED: 同一 project_id 团队共享
    # PUBLIC: 跨项目共享模板

    # 审计字段
    source: str                # "user" | "agent" | "task"
    created_by: str             # 用户标识
    created_at: datetime
    updated_at: datetime
    effective_from: datetime
    effective_to: datetime | None  # None 表示永久有效
    version: int
```

### 3.2 content_norm 生成规则（规范化描述文本）

**模板**：
```
类型:{memory_type} | 模块:{module_path} | 功能:{function_name} | 标题:{title} | 摘要:{summary} | 标签:{tags}
```

**生成函数**：
```python
def normalize_content(record: MemoryRecord) -> str:
    parts = [
        f"类型:{record.memory_type.value}",
        f"模块:{record.module_path}",
        f"功能:{record.function_name or 'N/A'}",
        f"标题:{record.title}",
        f"摘要:{record.summary or ''}",
        f"标签:{','.join(record.tags)}",
    ]
    return " | ".join(parts)
```

**为什么用模板**：
- 统一格式保证同一类内容在向量空间中接近
- 避免代码路径/注释等噪声干扰
- Agent 存入时生成 `summary` 比原始内容更重要

**示例**：
```
# 转职踩坑记录
输入: content_raw = "转职条件检测失败，因为表里没有配置职业阶段..."
输出:
"类型:pitfall | 模块:VocationShift | 功能:VocationShiftMgr.checkPromotion | 标题:转职条件检测踩坑 | 摘要:职业阶段配置缺失导致检测失败 | 标签:转职,条件检测"
```

### 3.3 content_struct 生成规则（结构模板描述）

结构向量表达的是"这份记忆作为参考模板值不值得借鉴"，使用固定的模板描述：

**模板**：
```
{tags} | {memory_type} | 模板
```

**生成函数**：
```python
def generate_structural_template(record: MemoryRecord) -> str:
    """
    生成结构模板描述，用于结构向量计算

    结构向量表达"参考价值"而非"语义相似"
    使用固定格式，忽略具体内容
    """
    parts = [
        "规范" if record.memory_type == MemoryType.SPEC else (
            "踩坑" if record.memory_type == MemoryType.PITFALL else (
                "方法" if record.memory_type == MemoryType.METHOD else "其他"
            )
        ),
        f"模块:{record.module_path}",
        f"功能:{record.function_name or 'N/A'}",
        "参考模板"
    ]
    return " | ".join(parts)
```

**示例**：
```
输入: memory_type=pitfall, module_path=VocationShift, function_name=VocationShiftMgr.checkPromotion
输出: "踩坑 | 模块:VocationShift | 功能:VocationShiftMgr.checkPromotion | 参考模板"
```

---

## 四、关联系统

### 4.1 关联类型

```python
class AssociationType(str, Enum):
    # 同一模块同一功能，结构可参考
    STRUCTURE_SAME = "structure_same"
    # 不同模块但处理相似问题，思路可迁移
    PROBLEM_SIMILAR = "problem_similar"
    # 新版规范替代旧版
    OBSOLETES = "obsoletes"
    # 同一个大功能的子模块
    SUB_MODULE = "sub_module"
    # 自定义
    CUSTOM = "custom"
```

### 4.2 关联记录

```python
class MemoryAssociation(BaseModel):
    association_id: str        # UUID
    from_record_id: str        # 关联起点（本记忆）
    to_record_id: str          # 关联终点（被参考的记忆）
    association_type: AssociationType
    reason: str                # 为什么关联（简短说明）
    confidence: float           # 置信度 0-1
    created_by: str
    created_at: datetime
```

**关联方向**：`from → to` 表示"from 引用了 to"

**倒排索引**：
```python
# references_index 用于快速查询"哪些记忆参考了我"
references_index: {
    "被参考的record_id": [association_id, ...]
}
```

### 4.3 关联建立方式

**方式一：Agent 主动建立**（Upsert 时指定）
```
Upsert 新记忆 Y 时，Agent 可指定 references = [X1, X2, ...]
系统同时写入 references_index
```

**方式二：系统自动推荐**（Upsert 时触发 Hook）
```python
# 存入新记忆 Y 时，系统自动推荐关联：
# 1. 同 module_path + 同 memory_type → STRUCTURE_SAME 推荐
# 2. 同 tags + 不同 module_path → PROBLEM_SIMILAR 推荐
# 3. 语义相似度 top-3 → PROBLEM_SIMILAR 推荐

# 返回推荐给 Agent/用户，可接受/拒绝/修改
推荐结果: list[AssociationSuggestion]
```

**关联类型判断规则**：
```
if module_path相同 AND function_name相同:
    type = STRUCTURE_SAME
elif tags有交集 AND module_path不同:
    type = PROBLEM_SIMILAR
elif 语义相似 > 0.85:
    type = PROBLEM_SIMILAR
```

---

## 五、检索系统

### 5.1 查询流程（混合打分）

```python
def query(
    project_id: str,
    query_text: str,
    query_struct_text: str | None = None,   # 可选的结构查询文本
    filters: QueryFilters | None = None,       # module_path, memory_type, tags 等
    topk: int = 5,
) -> QueryResult:
    """
    混合打分检索：
    1. 结构化过滤（缩小候选集）
    2. 双向量搜索（语义 + 结构）
    3. 综合打分排序
    4. 返回结果 + 关联建议
    """
    # Step 1: 过滤候选集
    candidates = qdrant.filter(
        project_id=project_id,
        module_path=filters.module_path,
        memory_type=filters.memory_type,
        tags=filters.tags,
    )

    # Step 2: 计算向量
    query_semantic = embed(query_text)
    query_structural = embed(query_struct_text or query_text)

    # Step 3: Qdrant 双命名向量搜索
    semantic_hits = qdrant.search_named(
        vector_name="semantic",
        query_vector=query_semantic,
        topk=topk * 2,  # 多取一些候选
    )
    structural_hits = qdrant.search_named(
        vector_name="structural",
        query_vector=query_structural,
        topk=topk * 2,
    )

    # Step 4: 候选集合并 + 综合打分
    candidate_ids = union(
        {h.record_id for h in semantic_hits},
        {h.record_id for h in structural_hits}
    )

    scored = []
    for record_id in candidate_ids:
        sem_score = semantic_hits.get(record_id, 0)
        struct_score = structural_hits.get(record_id, 0)
        meta_score = compute_meta_score(record_id, filters)

        final_score = (
            WEIGHT_SEMANTIC * sem_score +      # 0.55
            WEIGHT_STRUCTURAL * struct_score +   # 0.30
            WEIGHT_META * meta_score            # 0.15
        )
        scored.append((record_id, final_score))

    # Step 5: 排序返回
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:topk]
```

### 5.2 综合打分权重

```python
WEIGHT_SEMANTIC = 0.55    # 语义相似是主信号
WEIGHT_STRUCTURAL = 0.30   # 结构相似是次信号
WEIGHT_META = 0.15         # 元数据匹配是加分项

def compute_meta_score(record: MemoryRecord, filters: QueryFilters) -> float:
    score = 0.0
    if filters.module_path and record.module_path == filters.module_path:
        score += 0.10
    if filters.memory_type and record.memory_type == filters.memory_type:
        score += 0.03
    if filters.tags:
        overlap = len(set(record.tags) & set(filters.tags))
        score += min(overlap / len(filters.tags), 1.0) * 0.02
    return score
```

### 5.3 纯结构化查询

```python
def query_structured(
    project_id: str,
    module_path: str | None = None,
    memory_type: MemoryType | None = None,
    tags: list[str] | None = None,
    function_name: str | None = None,
    topk: int = 20,
) -> list[MemoryRecord]:
    """
    不经过向量搜索，纯结构化过滤
    用于快速筛选（如"列出某模块所有规范"）
    """
    return qdrant.filter(
        project_id=project_id,
        module_path=module_path,
        memory_type=memory_type,
        tags=tags,
        function_name=function_name,
        limit=topk,
    )
```

---

## 六、整理系统（organize）

### 6.1 查重

```python
DUPLICATE_SIMILARITY_THRESHOLD = 0.88  # 可配置
```

**Upsert 时的行为**：
```
存入新记忆 Y 前：
1. 计算与同 module_path 已有记忆的语义相似度
2. 若 max_similarity > 0.88 → 返回警告：
   "检测到可能重复的记忆 X，相似度 {score}，是否继续？"
3. Agent/用户选择：
   a. 继续写入（创建新记录）
   b. 追加到已有记录（内容合并）
   c. 取消
```

### 6.2 冲突处理

```python
CONFLICT_RESOLUTION_STRATEGY = "newer_wins"  # 可配置
# newer_wins:    保留时间更新的，旧记录标记 effective_to
# agent_decides: 提交 Agent 仲裁
# keep_both:    保留两条，Agent 人工选择
```

### 6.3 自动关联重建

**触发方式**：后台定时任务（如每日凌晨）

```python
def organize_project(project_id: str):
    """
    整理项目记忆：
    1. 查重检测（见 6.1）
    2. 冲突处理（见 6.2）
    3. 关联重建
       - STRUCTURE_SAME: 同 module_path + 同 memory_type
       - PROBLEM_SIMILAR: 同 tags + 语义相似 top-3
       - OBSOLETES: 同一 module_path 的较新规范替代较旧规范
    4. 返回整理报告
    """
    report = {
        "duplicates_found": [],
        "conflicts_resolved": [],
        "associations_created": [],
        "associations_removed": [],
    }
    return report
```

---

## 七、API 接口

### 7.1 核心接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/v1/memories/upsert` | 存入记忆 |
| POST | `/v1/memories/query` | 混合打分检索 |
| POST | `/v1/memories/query_struct` | 纯结构化查询 |
| POST | `/v1/memories/associate` | 建立关联 |
| GET | `/v1/memories/{record_id}` | 获取单条记忆 |
| PUT | `/v1/memories/{record_id}` | 更新记忆 |
| DELETE | `/v1/memories/{record_id}` | 删除记忆 |
| GET | `/v1/memories/{record_id}/chain` | 关联链导航 |
| POST | `/v1/memories/organize` | 整理项目记忆（后台） |
| GET | `/v1/memories/queue/status` | 队列状态 |
| GET | `/v1/health` | 健康检查 |

### 7.2 请求/响应模型

```python
# Upsert 请求
class MemoryUpsertRequest(BaseModel):
    project_id: str
    memory_type: MemoryType
    module_path: str
    function_name: str | None = None
    title: str
    content_raw: str
    content_norm: str | None = None   # 若不提供，系统自动生成
    content_struct: str | None = None  # 若不提供，系统自动生成
    tags: list[str] = []
    visibility: Visibility = Visibility.SHARED
    references: list[str] = []         # 可选，指定参考的记忆
    source: str = "user"
    created_by: str

# Query 请求
class MemoryQueryRequest(BaseModel):
    project_id: str
    query: str                          # 语义查询文本
    query_struct: str | None = None     # 结构查询文本（可选）
    filters: QueryFilters | None = None
    topk: int = Field(default=5, ge=1, le=100)
    include_associations: bool = False   # 是否返回关联推荐

# Query 响应
class MemoryQueryResponse(BaseModel):
    hit_count: int
    items: list[MemoryHit]
    embed_path: str                      # "local_cuda" | "local_cpu"

class MemoryHit(BaseModel):
    record: MemoryRecord
    score: float                          # 综合相关性分数
    semantic_score: float
    structural_score: float
    association_suggestions: list[AssociationSuggestion] | None = None
```

---

## 八、存储设计

### 8.1 Qdrant Schema

```python
# Collection 命名: memdb_{project_id}
# 每个项目一个 Collection

collection_schema = {
    "vectors": {
        "semantic": {
            "size": 384,
            "distance": "Cosine"
        },
        "structural": {
            "size": 384,
            "distance": "Cosine"
        }
    },
    "payload": [
        {"name": "record_id", "type": "keyword"},
        {"name": "project_id", "type": "keyword"},
        {"name": "memory_type", "type": "keyword"},
        {"name": "module_path", "type": "keyword"},
        {"name": "function_name", "type": "keyword"},
        {"name": "tags", "type": "array[keyword]"},
        {"name": "visibility", "type": "keyword"},
        {"name": "created_by", "type": "keyword"},
        {"name": "created_at", "type": "datetime"},
        {"name": "updated_at", "type": "datetime"},
        {"name": "effective_to", "type": "datetime"},
    ]
}
```

### 8.2 关联存储（Redis 或 SQLite）

```python
# Association 表
associations: {
    association_id: {
        "from_record_id": "xxx",
        "to_record_id": "yyy",
        "association_type": "structure_same",
        "reason": "同模块同功能的规范模板",
        "confidence": 0.9,
        "created_by": "agent",
        "created_at": "2026-04-15T10:00:00Z",
    }
}

# 倒排索引
references_index: {
    "被参考的record_id": [association_id, ...]
}
```

---

## 九、可配置项

```python
# 检索权重
WEIGHT_SEMANTIC = 0.55
WEIGHT_STRUCTURAL = 0.30
WEIGHT_META = 0.15

# 查重阈值
DUPLICATE_SIMILARITY_THRESHOLD = 0.88

# 冲突处理
CONFLICT_RESOLUTION_STRATEGY = "newer_wins"  # newer_wins | agent_decides | keep_both

# 向量维度
VECTOR_SIZE = 384

# Embedding 模型
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# 关联推荐阈值
ASSOCIATION_SIMILARITY_THRESHOLD = 0.85
```

---

## 十、部署架构

```
┌─────────────────────────────────────────────────────────┐
│  Server (你本地机器 或 云服务器)                          │
│                                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐   │
│  │ mem-api      │  │ Qdrant      │  │ Redis        │   │
│  │ :8000        │  │ :6333       │  │ :6379        │   │
│  │ (FastAPI)    │  │ (向量存储)    │  │ (可选:队列)   │   │
│  └──────────────┘  └──────────────┘  └──────────────┘   │
│                                                          │
│  ┌──────────────┐                                       │
│  │ Embedding    │  sentence-transformers               │
│  │ (本地模型)   │  all-MiniLM-L6-v2 (384维)           │
│  └──────────────┘                                       │
└─────────────────────────────────────────────────────────┘
         │ HTTP
         ▼
┌─────────────────────────────────────────────────────────┐
│  Client (ny-harness skill / Agent)                       │
│                                                          │
│  memctl CLI → HTTP API                                   │
│  或                                                      │
│  Agent Skill → memctl query / upsert                     │
└─────────────────────────────────────────────────────────┘
```

**启动顺序**：
1. Qdrant (`docker run -p 6333:6333 qdrant/qdrant`)
2. Redis (`docker run -p 6379:6379 redis:alpine`) 可选
3. mem-api (`python -m server.apps.mem_api.main`)

---

## 十一、启动入口

### 11.1 Server 启动脚本（bat）

位置：`<memorydb-root>/scripts/start_memory_server.bat`

```bat
@echo off
chcp 65001 >nul
echo ========================================
echo   Team Memory System - Server 启动脚本
echo ========================================
echo.

:: 检测 Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 未找到 Python，请先安装 Python 3.11+
    pause
    exit /b 1
)

:: 检测 Docker
docker --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 未找到 Docker，请先安装 Docker Desktop
    pause
    exit /b 1
)

:: 启动 Qdrant
echo [1/3] 启动 Qdrant 向量数据库...
docker run -d --name qdrant ^
    -p 6333:6333 ^
    -p 6334:6334 ^
    qdrant/qdrant
if errorlevel 1 (
    echo [WARN] Qdrant 已在运行或启动失败，继续...
)

:: 等待 Qdrant 就绪
echo 等待 Qdrant 就绪...
timeout /t 3 /nobreak >nul

:: 安装依赖
echo [2/3] 检查依赖...
cd /d %~dp0..
python -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo [ERROR] 依赖安装失败
    pause
    exit /b 1
)

:: 启动 mem-api
echo [3/3] 启动 mem-api...
start "mem-api" cmd /k "python -m server.apps.mem_api.main"

echo.
echo ========================================
echo   启动完成
echo   mem-api:  http://localhost:8000
echo   Qdrant:   http://localhost:6333
echo   Swagger:  http://localhost:8000/docs
echo ========================================
echo.
echo 关闭此窗口不会停止服务
pause
```

**功能**：
- 一键启动 Qdrant + mem-api
- 检查 Python / Docker 环境
- 自动安装依赖
- 新窗口运行 API Server，不阻塞

---

### 11.2 Client Skill 入口（ECC Skill）

位置：`ny-harness/skills/memory-memorydb/`

```
skills/
└── memory-memorydb/
    ├── SKILL.md                    # Skill 定义（核心入口）
    ├── src/
    │   ├── client.py              # mem-api HTTP 客户端
    │   ├── config.py              # 配置（API 地址、默认项目等）
    │   └── adapters/
    │       └── memory_skill_adapter.py  # 适配 ny-harness skill 接口
    └── scripts/
        └── init_project.ps1       # 项目初始化（可选）
```

**SKILL.md 核心内容**：

```markdown
# memory-memorydb Skill

## 功能
统一记忆系统的 Client 入口，提供记忆存取和检索能力。

## 核心操作

### 存入记忆
```
memctl upsert \
  --project NuoYaIdle \
  --type pitfall \
  --module VocationShift \
  --title "转职条件检测踩坑" \
  --content "职业阶段配置缺失导致检测失败" \
  --tags 转职,条件检测 \
  --references <可选:参考的record_id>
```

### 检索记忆
```
memctl query \
  --project NuoYaIdle \
  --query "转职模块文件结构规范" \
  --topk 5 \
  --include-associations
```

### 关联导航
```
memctl chain \
  --project NuoYaIdle \
  --record <record_id> \
  --direction both  # forward | backward | both
```

## Agent 使用方式

在 ECC Agent 执行任务时：
1. 任务开始 → 自动调用 `memctl query` 获取相关记忆
2. 任务完成 → 自动调用 `memctl upsert` 存入新记忆
3. 存入时系统自动推荐关联

## 配置
- `MEMORY_API_URL`: API 地址，默认 http://localhost:8000
- `MEMORY_PROJECT_ID`: 默认项目 ID
```

---

### 11.3 Agent Skill 命令规范

```bash
# 存入记忆
memctl upsert \
  --project <project_id> \
  --type <spec|pitfall|method|architecture|...> \
  --module <module_path> \
  [--function <function_name>] \
  --title <title> \
  --content <content_raw> \
  [--tags <tag1,tag2,...>] \
  [--references <record_id1,record_id2,...>] \
  [--visibility <private|shared|public>]

# 检索记忆
memctl query \
  --project <project_id> \
  --query <query_text> \
  [--query-struct <struct_text>] \
  [--module <module_path>] \
  [--type <memory_type>] \
  [--tags <tag1,tag2,...>] \
  [--topk <5>] \
  [--include-associations]

# 结构查询
memctl query-struct \
  --project <project_id> \
  [--module <module_path>] \
  [--type <memory_type>] \
  [--tags <tag1,tag2,...>]

# 关联导航
memctl chain \
  --project <project_id> \
  --record <record_id> \
  --direction <forward|backward|both>

# 建立关联
memctl associate \
  --from <record_id> \
  --to <record_id> \
  --type <structure_same|problem_similar|obsoletes|sub_module|custom> \
  [--reason <reason>]

# 整理项目（后台）
memctl organize \
  --project <project_id>
```

---

## 十二、实现优先级

### Phase 1: 最小可用
- [ ] 数据模型（MemoryRecord, Association）
- [ ] 双向量存储（Qdrant 多命名向量）
- [ ] Upsert + Query API
- [ ] 综合打分排序
- [ ] 基础关联（references 字段写入）

### Phase 2: 关联系统
- [ ] 关联类型分类
- [ ] 倒排索引
- [ ] 关联推荐 Hook
- [ ] 关联链导航 API

### Phase 3: 整理系统
- [ ] 查重检测
- [ ] 冲突处理
- [ ] 后台 organize 定时任务

### Phase 4: 队列和优化
- [ ] Upsert 串行队列
- [ ] Query 并行 Worker Pool
- [ ] Redis 队列持久化（可选）
