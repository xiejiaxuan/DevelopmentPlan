"""C# API contract generation from XLua generated wrappers."""

from __future__ import annotations

from pathlib import Path
import json
import re

from .models import ApiArgument, ApiContract, ApiMember, normalize_api_path
from .project import read_text_best_effort


TYPEOF_RE = re.compile(r"System\.Type\s+type\s*=\s*typeof\(([^)]+)\)")
REGISTER_FUNC_RE = re.compile(
    r'Utils\.RegisterFunc\(L,\s*Utils\.(METHOD_IDX|CLS_IDX|GETTER_IDX|SETTER_IDX|CLS_GETTER_IDX|CLS_SETTER_IDX),\s*"([^"]+)",\s*([A-Za-z0-9_]+)\)'
)
REGISTER_OBJECT_RE = re.compile(r'Utils\.RegisterObject\(L,\s*translator,\s*Utils\.CLS_IDX,\s*"([^"]+)"')
STATIC_INT_RE_TEMPLATE = r"static\s+int\s+{handler}\s*\([^)]*\)"
ARG_INDEX_RE = re.compile(r"\bL\s*,\s*(\d+)")


def normalize_csharp_type(raw: str) -> str:
    """Normalize C# type text from wrappers into Lua-facing metadata."""

    text = raw.strip()
    text = re.sub(r"\s+", "", text)
    text = text.replace("global::", "")
    text = text.replace("+", ".")
    return text


def extract_function_body(source: str, handler: str) -> tuple[str, int] | None:
    """Extract a generated wrapper handler body by matching braces."""

    pattern = re.compile(STATIC_INT_RE_TEMPLATE.format(handler=re.escape(handler)))
    match = pattern.search(source)
    if not match:
        return None
    brace_start = source.find("{", match.end())
    if brace_start < 0:
        return None

    depth = 0
    for index in range(brace_start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                line = source[: match.start()].count("\n") + 1
                return source[brace_start + 1 : index], line
    return None


def infer_arg_type(statement: str) -> str:
    """Infer a Lua argument type from generated XLua conversion code."""

    clean = statement.strip()
    if "xlua_tointeger" in clean:
        return "int"
    if "lua_tonumber" in clean:
        if re.search(r"\bfloat\b|System\.Single", clean):
            return "float"
        if re.search(r"\bdouble\b|System\.Double", clean):
            return "double"
        return "number"
    if "lua_toboolean" in clean:
        return "bool"
    if "lua_tostring" in clean:
        return "string"
    delegate = re.search(r"GetDelegate<([^>]+)>", clean)
    if delegate:
        return normalize_csharp_type(delegate.group(1))
    obj = re.search(r"GetObject\(L,\s*\d+,\s*typeof\(([^)]+)\)\)", clean)
    if obj:
        return normalize_csharp_type(obj.group(1))
    generic = re.search(r"translator\.Get<([^>]+)>", clean)
    if generic:
        return normalize_csharp_type(generic.group(1))
    get_out = re.search(r"translator\.Get\(L,\s*\d+,\s*out\s+([^)\s]+)", clean)
    if get_out:
        return normalize_csharp_type(get_out.group(1))
    if "LuaTypes.LUA_TFUNCTION" in clean:
        return "function"
    if "LuaTypes.LUA_TTABLE" in clean:
        return "table"
    return "any"


def collect_args(body: str, call_kind: str) -> list[ApiArgument]:
    """Collect argument slots from a wrapper function body."""

    by_position: dict[int, set[str]] = {}
    for statement in body.splitlines():
        if "FastGetCSObj" in statement:
            continue
        if "lua_gettop" in statement:
            continue
        match = ARG_INDEX_RE.search(statement)
        if not match:
            continue
        stack_index = int(match.group(1))
        if call_kind == "instance" and stack_index == 1:
            continue
        arg_position = stack_index - 1 if call_kind == "instance" else stack_index
        if arg_position <= 0:
            continue
        by_position.setdefault(arg_position, set()).add(infer_arg_type(statement))

    args: list[ApiArgument] = []
    for position in sorted(by_position):
        types = sorted(item for item in by_position[position] if item != "any")
        arg_type = "|".join(types) if types else "any"
        args.append(ApiArgument(name=f"arg{position}", type=arg_type))
    return args


def infer_return_type(body: str) -> str:
    """Infer return type from generated wrapper push calls."""

    before_return = body
    if "xlua_pushinteger" in before_return:
        return "int"
    if "lua_pushboolean" in before_return:
        return "bool"
    if "lua_pushnumber" in before_return:
        return "number"
    if "lua_pushstring" in before_return:
        return "string"
    if re.search(r"\btranslator\.Push", before_return):
        return "object"
    if re.search(r"\btranslator\.Push[A-Za-z0-9_]+", before_return):
        return "object"
    if re.search(r"\breturn\s+[1-9]\d*\s*;", before_return):
        return "object"
    return "void"


def parse_xlua_wrapper(path: Path) -> ApiContract:
    """Parse one XLua generated wrapper file."""

    source = read_text_best_effort(path)
    contract = ApiContract(generated_from=[str(path)])
    type_match = TYPEOF_RE.search(source)
    if not type_match:
        return contract

    owner = normalize_api_path(normalize_csharp_type(type_match.group(1)))
    contract.add_type(owner)

    for enum_match in REGISTER_OBJECT_RE.finditer(source):
        name = enum_match.group(1)
        member_path = f"{owner}.{name}"
        contract.add_member(
            ApiMember(
                path=member_path,
                owner=owner,
                name=name,
                kind="enum_value",
                call_kind="property",
                returns="object",
                source=str(path),
                line=source[: enum_match.start()].count("\n") + 1,
            )
        )

    for match in REGISTER_FUNC_RE.finditer(source):
        bucket, name, handler = match.groups()
        call_kind = "instance" if bucket == "METHOD_IDX" else "static"
        kind = "method"
        returns = "void"
        args: list[ApiArgument] = []
        line = source[: match.start()].count("\n") + 1

        if bucket in ("GETTER_IDX", "CLS_GETTER_IDX"):
            call_kind = "property"
            kind = "getter"
            returns = "object"
            body = extract_function_body(source, handler)
            if body:
                body_text, body_line = body
                line = body_line
                returns = infer_return_type(body_text)
        elif bucket in ("SETTER_IDX", "CLS_SETTER_IDX"):
            call_kind = "property"
            kind = "setter"
            args = [ApiArgument("value", "any")]
        else:
            body = extract_function_body(source, handler)
            if body:
                body_text, body_line = body
                line = body_line
                args = collect_args(body_text, call_kind)
                returns = infer_return_type(body_text)

        contract.add_member(
            ApiMember(
                path=f"{owner}.{name}",
                owner=owner,
                name=name,
                kind=kind,
                call_kind=call_kind,
                args=args,
                returns=returns,
                source=str(path),
                line=line,
            )
        )

    return contract


def merge_contracts(*contracts: ApiContract) -> ApiContract:
    """Merge contracts in order, later members overriding earlier ones."""

    merged = ApiContract()
    for contract in contracts:
        merged.types.update(contract.types)
        merged.generated_from.extend(contract.generated_from)
        for member in contract.members.values():
            merged.add_member(member)
    return merged


def load_contract(path: str | Path) -> ApiContract:
    """Load a generated or override contract JSON file."""

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return ApiContract.from_dict(data)


def write_contract(contract: ApiContract, path: str | Path):
    """Write a contract JSON file."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(contract.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def generate_contract_from_project(project_root: str | Path) -> ApiContract:
    """Generate C# API metadata from the project's XLua generated wrappers."""

    root = Path(project_root)
    gen_dir = root / "Assets" / "XLua" / "Gen"
    contracts: list[ApiContract] = []
    if gen_dir.exists():
        for wrapper in sorted(gen_dir.glob("*Wrap.cs")):
            contracts.append(parse_xlua_wrapper(wrapper))
    return merge_contracts(*contracts)


def builtin_unity_contract() -> ApiContract:
    """Small hand-maintained contract for common Unity APIs used without wrappers."""

    contract = ApiContract(generated_from=["builtin_unity_contract"])
    for type_path in [
        "CS.UnityEngine.Application",
        "CS.UnityEngine.Input",
        "CS.UnityEngine.KeyCode",
        "CS.UnityEngine.Mathf",
        "CS.UnityEngine.Time",
        "CS.UnityEngine.TextureFormat",
        "CS.UnityEngine.TextureWrapMode",
        "CS.UnityEngine.FilterMode",
        "CS.UnityEngine.TouchPhase",
        "CS.UnityEngine.TextAnchor",
        "CS.UnityEngine.UI.LayoutRebuilder",
        "CS.System.Text.UTF8Encoding",
        "CS.TMPro.TMP_Custom",
        "CS.TMPro.VertexGradient",
    ]:
        contract.add_type(type_path)

    for member in [
        ApiMember(
            path="CS.UnityEngine.UI.LayoutRebuilder.ForceRebuildLayoutImmediate",
            owner="CS.UnityEngine.UI.LayoutRebuilder",
            name="ForceRebuildLayoutImmediate",
            call_kind="static",
            args=[ApiArgument("rect", "UnityEngine.RectTransform|object")],
            returns="void",
        ),
        ApiMember(
            path="CS.UnityEngine.Application.OpenURL",
            owner="CS.UnityEngine.Application",
            name="OpenURL",
            call_kind="static",
            args=[ApiArgument("url", "string")],
            returns="void",
        ),
        ApiMember(
            path="CS.UnityEngine.Application.dataPath",
            owner="CS.UnityEngine.Application",
            name="dataPath",
            kind="getter",
            call_kind="property",
            returns="string",
        ),
        ApiMember(
            path="CS.UnityEngine.Input.GetMouseButton",
            owner="CS.UnityEngine.Input",
            name="GetMouseButton",
            call_kind="static",
            args=[ApiArgument("button", "int")],
            returns="bool",
        ),
        ApiMember(
            path="CS.UnityEngine.Input.GetTouch",
            owner="CS.UnityEngine.Input",
            name="GetTouch",
            call_kind="static",
            args=[ApiArgument("index", "int")],
            returns="object",
        ),
        ApiMember(
            path="CS.UnityEngine.Input.touchCount",
            owner="CS.UnityEngine.Input",
            name="touchCount",
            kind="getter",
            call_kind="property",
            returns="int",
        ),
        ApiMember(
            path="CS.UnityEngine.Mathf.Pow",
            owner="CS.UnityEngine.Mathf",
            name="Pow",
            call_kind="static",
            args=[ApiArgument("f", "number"), ApiArgument("p", "number")],
            returns="number",
        ),
        ApiMember(
            path="CS.UnityEngine.Time.deltaTime",
            owner="CS.UnityEngine.Time",
            name="deltaTime",
            kind="getter",
            call_kind="property",
            returns="number",
        ),
        ApiMember(
            path="CS.UnityEngine.Time.realtimeSinceStartup",
            owner="CS.UnityEngine.Time",
            name="realtimeSinceStartup",
            kind="getter",
            call_kind="property",
            returns="number",
        ),
        ApiMember(
            path="CS.System.Text.UTF8Encoding",
            owner="CS.System.Text",
            name="UTF8Encoding",
            call_kind="static",
            args=[ApiArgument("encoderShouldEmitUTF8Identifier", "bool")],
            returns="object",
        ),
        ApiMember(
            path="CS.TMPro.TMP_Custom.ClearAllInstances",
            owner="CS.TMPro.TMP_Custom",
            name="ClearAllInstances",
            call_kind="static",
            args=[],
            returns="void",
        ),
    ]:
        contract.add_member(member)
    return contract


def load_project_contract(
    project_root: str | Path,
    generated_path: str | Path | None = None,
    override_paths: list[str | Path] | None = None,
    regenerate: bool = False,
) -> ApiContract:
    """Load or generate the merged project C# API contract."""

    root = Path(project_root)
    default_generated = root / ".lua-test-cache" / "api_contract.generated.json"
    generated_file = Path(generated_path) if generated_path else default_generated

    if regenerate or not generated_file.exists():
        generated = generate_contract_from_project(root)
        write_contract(generated, generated_file)
    else:
        generated = load_contract(generated_file)

    contracts = [builtin_unity_contract(), generated]
    for override in override_paths or []:
        override_path = Path(override)
        if override_path.exists():
            contracts.append(load_contract(override_path))
    return merge_contracts(*contracts)
