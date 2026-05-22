# AST-Based Structural Vector — Design Addendum

> Date: 2026-04-15
> Status: Replacing Section 3.3 (content_struct) of the original design

---

## 背景

原设计使用固定模板字符串作为 `content_struct`：

```
content_struct = "规范 | 模块:VocationShift | 功能:VocationShiftMgr.checkPromotion | 参考模板"
```

graphify 项目使用 **tree-sitter AST** 进行代码结构化。我们从 graphify 的实现中获取灵感，但我们需要自己的实现。

---

## 核心差异

| 维度 | 原方案（固定模板） | AST 方案 |
|------|------------------|---------|
| content_struct 来源 | 手工编写的模板字符串 | tree-sitter 解析代码的真实 AST 后归一化 |
| 结构向量精度 | 所有代码用同一模板，无法区分结构差异 | 每个代码片段有独特 AST 形状 |
| 控制流捕捉 | 无法捕捉 | 可以捕捉 if/while/for 嵌套深度和模式 |
| 非代码内容 | 用模板 fallback | 仍然用模板 fallback |
| 依赖 graphify | 否 | 否——我们实现自己的归一化逻辑 |

---

## 我们从哪里获取（vs 跳过）

| graphify 组件 | 我们是否使用 | 原因 |
|---|---|---|
| `tree-sitter` + `tree-sitter-languages` | ✅ 使用 | 标准工具链，支持 Lua 等 20+ 语言 |
| `LanguageConfig` dataclass 定义 | ✅ 参考 | 我们需要类似的语言配置定义 |
| `_LUA_CONFIG` 等语言配置 | ✅ 参考 | 直接复制 ts_module、node type 等定义 |
| `extract()` 函数（nodes+edges 输出） | ❌ 不使用 | 那是图提取，输出格式不对 |
| `_extract_generic()` AST 遍历 | ✅ 参考，自己实现 | 我们需要自己的归一化算法 |
| AST 归一化算法 | ✅ 自己实现 | 我们的需求与 graphify 不同 |

---

## 核心设计

### 1. 归一化 AST 字符串（content_struct）

**目标：** 将代码 AST 转化为一个只保留结构的字符串，用于生成 `vector_structural`。

**原始 Lua 代码：**
```lua
function VocationShiftMgr:checkPromotion(roleId, curLevel)
    if curLevel < 1 then
        return false, "等级不足"
    end
    if not self:_checkVocationTable(roleId) then
        return false, "职业表配置错误"
    end
    return true
end
```

**归一化后的结构字符串（content_struct）：**
```
func[2]{if[cmp]{ret[_STR]}if[call]{ret[_STR]}ret[_BOOL]}
```

**归一化规则：**
1. 函数名 → `func[N]`（参数数量），去掉具体名称
2. 变量名/标识符 → `_VAR`（统一替换）
3. 字符串字面量 → `_STR`
4. 数字字面量 → `_NUM`
5. 布尔字面量 → `_BOOL`
6. 保留控制流节点类型：`if`, `while`, `for`, `return`, `call`
7. 保留嵌套结构：用 `{}` 包裹语句块
8. 去掉所有注释

### 2. 我们自己的 AST 归一化实现

我们不能直接用 graphify 的 `extract()`（它输出 nodes+edges 图），需要自己实现归一化。

**语言配置（从 graphify 复制/参考）：**

```python
# server/core/ast_struct/normalizer.py

from dataclasses import dataclass
from pathlib import Path

import tree_sitter
from tree_sitter_languages import get_language, get_parser


@dataclass
class LanguageConfig:
    ts_language: str          # e.g. "lua", "python"
    function_types: frozenset  # AST node types for function definitions
    class_types: frozenset    # AST node types for class definitions
    call_types: frozenset     # AST node types for function calls
    name_field: str = "name"  # field name for name node
    body_field: str = "body"  # field name for body node


LUA_CONFIG = LanguageConfig(
    ts_language="lua",
    function_types=frozenset({"function_declaration"}),
    class_types=frozenset(),
    call_types=frozenset({"function_call"}),
    name_field="name",
    body_field="body",
)

PYTHON_CONFIG = LanguageConfig(
    ts_language="python",
    function_types=frozenset({"function_definition"}),
    class_types=frozenset({"class_definition"}),
    call_types=frozenset({"call"}),
    name_field="name",
    body_field="body",
)


def normalize_node(node) -> str:
    """
    Recursively normalize a tree-sitter node to a structural string.
    - Leaf nodes (identifiers, literals) → markers
    - Control flow nodes → preserved with structure
    - Function bodies → nested {}
    """
    t = node.type
    
    # Leaf: identifier → _VAR
    if t == "identifier":
        return "_VAR"
    
    # Leaf: string literal → _STR
    if t in ("string", "comment"):
        return "_STR"
    
    # Leaf: number → _NUM
    if t in ("integer", "float", "decimal_integer"):
        return "_NUM"
    
    # Leaf: boolean → _BOOL
    if t in ("true", "false", "boolean"):
        return "_BOOL"
    
    # Leaf: nil/null → _NIL
    if t in ("nil", "null", "none"):
        return "_NIL"
    
    # Control flow: if → if[cond]{then}else{else}
    if t == "if_statement":
        parts = ["if"]
        for child in node.children:
            ct = child.type
            if ct == "block":
                stmts = [normalize_node(c) for c in child.children if normalize_node(c)]
                parts.append("{" + ",".join(stmts) + "}")
            elif ct not in ("then", "else", "end"):
                parts.append(normalize_node(child))
        return "[" + ",".join(parts) + "]"
    
    # While loop
    if t == "while_statement":
        parts = ["while"]
        for child in node.children:
            if child.type == "block":
                stmts = [normalize_node(c) for c in child.children if normalize_node(c)]
                parts.append("{" + ",".join(stmts) + "}")
            else:
                parts.append(normalize_node(child))
        return "[" + ",".join(parts) + "]"
    
    # For loop
    if t == "for_statement":
        parts = ["for"]
        for child in node.children:
            if child.type == "block":
                stmts = [normalize_node(c) for c in child.children if normalize_node(c)]
                parts.append("{" + ",".join(stmts) + "}")
            else:
                parts.append(normalize_node(child))
        return "[" + ",".join(parts) + "]"
    
    # Return statement
    if t == "return_statement":
        return "return"
    
    # Function call
    if t == "function_call":
        return "call"
    
    # Binary expression (conditions)
    if t == "binary_expression":
        return "cmp"
    
    # Table/index access
    if t in ("index_expression", "field_expression"):
        return "access"
    
    # Assignment
    if t in ("assignment", "variable_assignment"):
        return "assign"
    
    # Recurse into children
    parts = []
    for child in node.children:
        normalized = normalize_node(child)
        if normalized:
            parts.append(normalized)
    
    # If node has children, wrap as block (function body, class body, etc.)
    if parts:
        return "{" + ",".join(parts) + "}"
    return ""


def extract_struct(
    code: str,
    language: str = "lua",
) -> str:
    """
    Given raw code text, parse with tree-sitter and return a normalized
    structural string for use as content_struct in MemoryRecord.
    
    The output is suitable for embedding with sentence-transformers.
    """
    try:
        parser = get_parser(language)
    except Exception:
        return ""
    
    try:
        tree = parser.parse(bytes(code, "utf8"))
    except Exception:
        return ""
    
    def walk(node) -> str:
        t = node.type
        
        # Top-level: function definitions → extract function signature + body structure
        if t in ("function_declaration", "function_definition"):
            # Count parameters from parameters node
            params_count = 0
            body_str = ""
            for child in node.children:
                if child.type == "parameters":
                    params_count = len([c for c in child.children if c.type == "identifier"])
                elif child.type == "block":
                    stmts = [normalize_node(c) for c in child.children if normalize_node(c)]
                    body_str = "{" + ",".join(stmts) + "}"
            return f"func[{params_count}]{body_str}"
        
        # Top-level: class definitions → class name + body structure
        if t in ("class_definition", "class_declaration"):
            body_str = ""
            for child in node.children:
                if child.type == "block":
                    stmts = [normalize_node(c) for c in child.children if normalize_node(c)]
                    body_str = "{" + ",".join(stmts) + "}"
            return f"class{body_str}"
        
        # Default: walk children
        parts = []
        for child in node.children:
            normalized = walk(child)
            if normalized:
                parts.append(normalized)
        return ",".join(parts)
    
    return walk(tree.root_node)
```

### 3. 判断内容类型并生成 content_struct

```python
def compute_content_struct(
    content_raw: str,
    language_hint: str | None = None,
) -> tuple[str, str | None]:
    """
    Compute content_struct from raw content.
    
    Returns:
        content_struct: the normalized structural string
        code_language: the detected/confirmed language, or None if non-code
    """
    # Step 1: 判断是否为代码
    is_code, detected_lang = _detect_code_language(content_raw, language_hint)
    
    if not is_code or detected_lang is None:
        # 非代码：用固定模板
        return _generate_template_struct(), None
    
    # Step 2: 是代码，用 AST 归一化
    struct = extract_struct(content_raw, detected_lang)
    if not struct:
        # AST 解析失败，fallback 模板
        return _generate_template_struct(), None
    
    return struct, detected_lang


def _detect_code_language(
    content: str,
    hint: str | None = None,
) -> tuple[bool, str | None]:
    """
    Determine if content is code and detect its language.
    
    Returns:
        (is_code: bool, language: str | None)
    """
    if hint:
        if hint in SUPPORTED_LANGUAGES:
            return True, hint
    
    # 代码量 heuristic
    code_indicators = [
        "function ", "def ", "class ", "fn ", "func ",
        "if ", "for ", "while ", "return ",
        "==", "!=", "<=", ">=", "->", "=>",
        "local ", "require", "import ", "package ",
    ]
    
    lines = content.split("\n")
    code_lines = sum(
        1 for line in lines
        if any(ind in line for ind in code_indicators)
    )
    
    if code_lines >= max(1, len(lines) * 0.3):
        # 猜语言（简单 heuristic）
        if any("function " in c for c in lines): return True, "lua"
        if any("def " in c for c in lines): return True, "python"
        if any("fn " in c for c in lines): return True, "rust"
        if any("func " in c for c in lines): return True, "go"
        if any("function(" in c for c in lines): return True, "javascript"
        if any("public " in c and "class " in c for c in lines): return True, "java"
        return True, "lua"  # default for our project
    return False, None


SUPPORTED_LANGUAGES = {
    "lua", "python", "javascript", "typescript",
    "go", "rust", "java", "cpp", "c",
    "ruby", "php", "swift", "kotlin", "csharp",
}


def _generate_template_struct(record: MemoryRecord) -> str:
    """Fallback for non-code content."""
    type_label_map = {
        "spec": "规范",
        "pitfall": "踩坑",
        "method": "方法",
        "architecture": "架构",
        "error_case": "错误案例",
        "exception_handling": "异常处理",
        "workflow_rule": "工作流规则",
    }
    type_label = type_label_map.get(record.memory_type, "其他")
    parts = [
        type_label,
        f"模块:{record.module_path or 'N/A'}",
        f"功能:{record.function_name or 'N/A'}",
        "参考模板",
    ]
    return " | ".join(parts)
```

### 4. 处理混合内容（代码片段 + 文本）

踩坑记录和规范文档经常包含**内联代码片段**：

```markdown
# 转职条件检测踩坑

转职条件检测失败，因为职业表配置缺失。

代码片段：
function VocationShiftMgr:_checkVocationTable(roleId)
    if not self.vocationData[roleId] then  -- 这里会报错
        return false
    end
end
```

**处理策略：**
1. 检测代码片段（用 fence block ```` ``` ```` 或缩进检测）
2. 对每个代码片段单独做 AST 归一化
3. 将归一化结果拼接

```python
def extract_struct_from_mixed(
    content: str,
    language_hint: str | None = None,
) -> str:
    """
    Handle mixed content (markdown with code blocks) by:
    1. Extracting code blocks (``` fenced or indented)
    2. Normalizing each code block
    3. Concatenating structural representations
    """
    parts = []
    
    # 代码片段检测正则
    code_block_re = re.compile(r"```(\w*)\n(.*?)```", re.DOTALL)
    indented_re = re.compile(r"^\s{4,}(.*)$", re.MULTILINE)
    
    last_end = 0
    for match in code_block_re.finditer(content):
        # 先处理匹配之前的非代码文本
        if match.start() > last_end:
            text_part = content[last_end:match.start()].strip()
            if text_part:
                parts.append(f"doc[{len(text_part)}]")
        
        lang = match.group(1) or language_hint or "lua"
        code = match.group(2).strip()
        if code:
            struct = extract_struct(code, lang)
            parts.append(f"code[{struct}]")
        last_end = match.end()
    
    # 处理末尾非代码文本
    if last_end < len(content):
        text_part = content[last_end:].strip()
        if text_part:
            parts.append(f"doc[{len(text_part)}]")
    
    return "|".join(parts) if parts else _generate_template_struct()
```

### 5. MemoryRecord Schema 更新

```python
class MemoryRecord(BaseModel):
    # ... existing fields ...
    
    content_struct: Optional[str] = None
    # 对于代码内容：归一化 AST 字符串 (e.g. "func[2]{if[cmp]{ret}}")
    # 对于非代码内容：固定模板字符串 (e.g. "规范 | 模块:Test | 功能:N/A | 参考模板")
    # None 表示尚未计算或不适用
    
    code_language: Optional[str] = None
    # tree-sitter 语言标识符: "lua", "python", "typescript" 等
    # 如果为 None，表示 content_struct 使用模板生成（非代码）
```

### 6. 向量生成流程

```
 Upsert
   │
   ▼
┌──────────────────────────┐
│ compute_content_struct() │
│  1. 检测是否为代码        │
│  2. 如是 → AST 归一化    │
│  3. 如否 → 模板生成       │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│ content_struct 字段写入    │
│ code_language 字段写入    │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│ sentence-transformers    │
│  embedding               │
│  ├─ content_norm  → vector_semantic  │
│  └─ content_struct → vector_structural │
└──────────┬───────────────┘
           │
           ▼
    Qdrant named vectors
    (semantic, structural)
```

### 7. 关联推荐增强

```python
def recommend_associations(project_id, new_record, existing_records):
    suggestions = []
    
    if new_record.code_language and new_record.vector_structural:
        # 代码记录：用 AST 结构相似度推荐
        for existing in existing_records:
            if existing.code_language == new_record.code_language:
                if existing.vector_structural:
                    ast_sim = cosine_sim(
                        new_record.vector_structural,
                        existing.vector_structural,
                    )
                    if ast_sim > ASSOCIATION_AST_THRESHOLD:  # 0.75
                        suggestions.append({
                            "type": "STRUCTURE_SAME",
                            "reason": f"AST结构相似度 {ast_sim:.2f}",
                            "confidence": ast_sim,
                        })
    else:
        # 非代码记录：用 module_path + tags 推荐
        for existing in existing_records:
            if existing.module_path == new_record.module_path:
                suggestions.append({
                    "type": "STRUCTURE_SAME",
                    "confidence": 0.8,
                })
    
    return suggestions[:10]
```

### 8. 依赖

```python
# requirements.txt (新增)
tree-sitter>=0.23.0
tree-sitter-languages>=1.10.0
sentence-transformers>=3.0.0
torch>=2.3.0
qdrant-client>=1.9.0
fastapi>=0.111.0
uvicorn>=0.30.0
pydantic>=2.7.0
httpx>=0.27.0
```

### 9. 新文件结构

```
<memorydb-root>/
├── server/core/ast_struct/
│   ├── __init__.py
│   ├── normalizer.py      # AST 归一化核心实现
│   ├── detector.py        # 语言检测、混合内容处理
│   └── config.py          # LanguageConfig 定义（参考自 graphify）
```

### 10. Task 修改清单

| Task | 修改内容 |
|------|---------|
| Task 1 | MemoryRecord 新增 `code_language: Optional[str]` 字段 |
| Task 3 | QdrantRepo 不变（双向量存储不变） |
| Task 4 | `MemoryService.upsert()` 中 `content_struct` 生成改为调用 `compute_content_struct()`，支持 AST 归一化和混合内容 |
| Task 7 | `AssociationService.recommend_associations()` 优先使用 `vector_structural` 做 AST 相似度匹配 |

---

## 设计决策

| 决策点 | 选择 | 理由 |
|--------|------|------|
| AST 归一化 | 自己实现 | 不是直接用 graphify.extract()，我们只需要结构字符串 |
| 归一化输出 | 紧凑字符串 `func[2]{if[cmp]{ret}}` | 更适合 embedding，保留控制流形状 |
| 非代码 fallback | 固定模板 | 规范/踩坑文档没有 AST |
| 混合内容 | 检测代码片段单独归一化后拼接 | 踩坑记录常含内联代码 |
| 语言检测 | heuristic + language_hint | 自动检测不够准时用 hint |
