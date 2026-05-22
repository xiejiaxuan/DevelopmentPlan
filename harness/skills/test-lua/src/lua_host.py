"""Headless Lua execution with guarded require and dynamic C# mocks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import json
import time

from .models import (
    ApiContract,
    ApiMember,
    Diagnostic,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    TestResult,
    create_suite,
    normalize_api_path,
)
from .project import LuaProject, dependency_scan, read_text_best_effort, resolve_target_module
from .project import DEFAULT_MOCK_MODULES, LUA_STDLIB_MODULES
from .project import normalize_module_name


class LuaTestFailure(RuntimeError):
    """Raised when a guarded Lua operation must fail the test."""


@dataclass
class LuaTestOptions:
    """Execution options for one headless Lua target."""

    mode: str = "smoke"
    max_depth: int = 8
    max_lua_modules: int = 120
    max_external_apis: int = 300
    run_static_scan: bool = True
    mock_modules: set[str] = field(default_factory=lambda: set(DEFAULT_MOCK_MODULES))
    preload_modules: tuple[str, ...] = ("FrameworkGlobal",)


@dataclass
class LuaTestFixture:
    """Fixture input and mock returns."""

    target: str | None = None
    self_value: Any = None
    args: list[Any] = field(default_factory=list)
    mocks: dict[str, Any] = field(default_factory=dict)
    globals: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_path(cls, path: str | Path | None) -> "LuaTestFixture":
        if not path:
            return cls()
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LuaTestFixture":
        raw_input = data.get("input", {})
        args = raw_input.get("args")
        if args is None and "params" in raw_input:
            args = [raw_input["params"]]
        if args is None and "params" in data:
            args = [data["params"]]
        return cls(
            target=data.get("target"),
            self_value=data.get("self"),
            args=list(args or []),
            mocks=data.get("mocks", {}),
            globals=data.get("globals", {}),
        )


def lua_bootstrap_script() -> str:
    """Lua code installed into each isolated runtime."""

    return r"""
logdebug = logdebug or function(...) end
logwarning = logwarning or function(...) end
logerror = logerror or function(...)
  error(table.concat({...}, " "), 2)
end
logassert = logassert or function(condition, ...)
  if not condition then
    error(table.concat({...}, " "), 2)
  end
end
logtype = logtype or function(...) end
loglevel = loglevel or function(...) end
disableStackTrace = disableStackTrace or function(...) end

local function make_cs_proxy(path)
  local proxy = {
    __mock_path = path,
    __mock_type = path,
  }
  return setmetatable(proxy, {
    __index = function(_, key)
      if key == "__mock_path" then return path end
      if key == "__mock_type" then return path end
      return make_cs_proxy(path .. "." .. tostring(key))
    end,
    __newindex = function(_, key, value)
      return __py_cs_set(path .. "." .. tostring(key), value)
    end,
    __call = function(_, ...)
      return __py_cs_call(path, ...)
    end,
    __tostring = function()
      return "<CSMock " .. path .. ">"
    end,
  })
end

CS = make_cs_proxy("CS")

__ny_make_module_proxy = function(path)
  local proxy = {
    __mock_path = path,
    __mock_type = "LuaModule",
  }
  return setmetatable(proxy, {
    __index = function(_, key)
      if key == "__mock_path" then return path end
      if key == "__mock_type" then return "LuaModule" end
      if key == "Extends" then
        return function(_, name)
          return __ny_make_module_proxy(path .. "." .. tostring(name or "Anonymous"))
        end
      end
      if key == "New" then
        return function()
          return __ny_make_module_proxy(path .. ".Instance")
        end
      end
      return __ny_make_module_proxy(path .. "." .. tostring(key))
    end,
    __newindex = function(_, _, _) end,
    __call = function()
      return __ny_make_module_proxy(path .. ".Result")
    end,
    __tostring = function()
      return "<LuaModuleMock " .. path .. ">"
    end,
  })
end

__ny_wrap_target = function(moduleName, methodName, fn)
  return function(...)
    __py_target_hit(moduleName, methodName, ...)
    return fn(...)
  end
end

typeof = function(value)
  local value_type = type(value)
  if value_type == "table" and value.__mock_path then
    return { __mock_type = "System.Type", __type_of = value.__mock_path }
  end
  return { __mock_type = "System.Type", __type_of = tostring(value) }
end

package.loaded = package.loaded or {}

require = function(name)
  if package.loaded[name] ~= nil then
    return package.loaded[name]
  end
  local source = __py_load_module(name)
  local chunk, err = load(source, "@" .. name .. ".lua")
  if not chunk then
    error(err, 2)
  end
  local result = chunk()
  if result == nil then
    result = true
  end
  local replacement = __py_after_module_loaded(name, result)
  if replacement ~= nil then
    result = replacement
  end
  package.loaded[name] = result
  return result
end
"""


class LuaTestHost:
    """Run one Lua target inside an isolated lupa runtime."""

    def __init__(
        self,
        project: LuaProject,
        contract: ApiContract,
        fixture: LuaTestFixture | None = None,
        options: LuaTestOptions | None = None,
    ):
        self.project = project
        self.contract = contract
        self.fixture = fixture or LuaTestFixture()
        self.options = options or LuaTestOptions()
        self.diagnostics: list[Diagnostic] = []
        self.calls: list[dict[str, Any]] = []
        self.loaded_modules: list[str] = []
        self.target_hits: list[dict[str, Any]] = []
        self.path_target: str | None = None
        self.path_target_module: str | None = None
        self.path_target_method: str | None = None
        self._lua = None

    def add_diagnostic(self, diagnostic: Diagnostic):
        self.diagnostics.append(diagnostic)

    def run(self, target: str):
        """Run a target and return a populated TestSuite."""

        started = time.perf_counter()
        suite = create_suite(str(self.project.root), name=target)
        scan_result = None

        if self.options.run_static_scan:
            scan_result = dependency_scan(
                self.project,
                target,
                contract=self.contract,
                mode=self.options.mode,
                max_depth=self.options.max_depth,
                max_lua_modules=self.options.max_lua_modules,
                max_external_apis=self.options.max_external_apis,
                mock_modules=self.options.mock_modules,
            )
            suite.scan = scan_result.to_dict()
            for diagnostic in scan_result.diagnostics:
                self.add_diagnostic(diagnostic)

        preflight_errors = [item for item in self.diagnostics if item.severity == SEVERITY_ERROR]
        if preflight_errors:
            suite.diagnostics = list(self.diagnostics)
            suite.calls = list(self.calls)
            suite.add_result(
                TestResult(
                    test_id=f"{suite.suite_id}_0",
                    name=target,
                    status="failed",
                    message="Static preflight failed",
                )
            )
            suite.duration = time.perf_counter() - started
            return suite

        try:
            self._init_lua()
            result = self._invoke_target(target)
            suite.notes.append("C# calls were mocked and never executed in Unity.")
            suite.notes.append(f"Loaded Lua modules: {len(self.loaded_modules)}")
            suite.add_result(
                TestResult(
                    test_id=f"{suite.suite_id}_0",
                    name=target,
                    status="passed",
                    message=json.dumps(to_plain_data(result), ensure_ascii=False),
                )
            )
        except Exception as exc:
            if not any(item.code == "LuaRuntimeError" and item.message == str(exc) for item in self.diagnostics):
                self.add_diagnostic(
                    Diagnostic(
                        code="LuaRuntimeError",
                        severity=SEVERITY_ERROR,
                        message=str(exc),
                    )
                )
            suite.add_result(
                TestResult(
                    test_id=f"{suite.suite_id}_0",
                    name=target,
                    status="failed",
                    message=str(exc),
                )
            )
        finally:
            suite.duration = time.perf_counter() - started
            suite.diagnostics = list(self.diagnostics)
            suite.calls = list(self.calls)
            self._lua = None
        return suite

    def run_path(self, entry: str, target: str, plan: dict[str, Any] | None = None):
        """Run an outer entry and verify that the target function is naturally reached."""

        started = time.perf_counter()
        suite = create_suite(str(self.project.root), name=f"{entry} -> {target}", coverage_level="path-replay")
        self._set_path_target(target)

        if self.options.run_static_scan:
            scan_result = dependency_scan(
                self.project,
                entry,
                contract=self.contract,
                mode=self.options.mode,
                max_depth=self.options.max_depth,
                max_lua_modules=self.options.max_lua_modules,
                max_external_apis=self.options.max_external_apis,
                mock_modules=self.options.mock_modules,
            )
            suite.scan = scan_result.to_dict()
            for diagnostic in scan_result.diagnostics:
                self.add_diagnostic(diagnostic)

        preflight_errors = [item for item in self.diagnostics if item.severity == SEVERITY_ERROR]
        if preflight_errors:
            suite.diagnostics = list(self.diagnostics)
            suite.calls = list(self.calls)
            suite.add_result(
                TestResult(
                    test_id=f"{suite.suite_id}_0",
                    name=f"{entry} -> {target}",
                    status="failed",
                    message="Static preflight failed",
                )
            )
            suite.duration = time.perf_counter() - started
            return suite

        try:
            self._init_lua()
            result = self._invoke_target(entry)
            if not self.target_hits:
                diagnostic = Diagnostic(
                    code="TargetNotReached",
                    severity=SEVERITY_ERROR,
                    message=f"Entry executed but target was not reached: {target}",
                    module=self.path_target_module,
                    suggestion="Check the planned entry, branch fixture data, and preload globals.",
                )
                self.add_diagnostic(diagnostic)
                suite.add_result(
                    TestResult(
                        test_id=f"{suite.suite_id}_0",
                        name=f"{entry} -> {target}",
                        status="failed",
                        message=diagnostic.message,
                    )
                )
            else:
                suite.notes.append("C# calls were mocked and never executed in Unity.")
                suite.notes.append(f"Loaded Lua modules: {len(self.loaded_modules)}")
                suite.notes.append(f"Target hits: {len(self.target_hits)}")
                suite.add_result(
                    TestResult(
                        test_id=f"{suite.suite_id}_0",
                        name=f"{entry} -> {target}",
                        status="passed",
                        message=json.dumps(to_plain_data(result), ensure_ascii=False),
                    )
                )
        except Exception as exc:
            if not any(item.code == "LuaRuntimeError" and item.message == str(exc) for item in self.diagnostics):
                self.add_diagnostic(
                    Diagnostic(
                        code="LuaRuntimeError",
                        severity=SEVERITY_ERROR,
                        message=str(exc),
                    )
                )
            suite.add_result(
                TestResult(
                    test_id=f"{suite.suite_id}_0",
                    name=f"{entry} -> {target}",
                    status="failed",
                    message=str(exc),
                )
            )
        finally:
            suite.duration = time.perf_counter() - started
            suite.diagnostics = list(self.diagnostics)
            suite.calls = list(self.calls)
            path_replay = {
                "entry": entry,
                "target": target,
                "target_hits": list(self.target_hits),
                "runtime_load_order": list(self.loaded_modules),
            }
            if plan:
                path_replay["plan"] = plan
            if suite.scan is None:
                suite.scan = {}
            suite.scan["path_replay"] = path_replay
            self._lua = None
        return suite

    def _init_lua(self):
        try:
            from lupa import LuaRuntime
        except ImportError as exc:
            raise LuaTestFailure("Python package 'lupa' is required for test-lua") from exc

        self._lua = LuaRuntime(unpack_returned_tuples=True)
        self._lua.globals()["__py_load_module"] = self._load_module
        self._lua.globals()["__py_cs_call"] = self._cs_call
        self._lua.globals()["__py_cs_set"] = self._cs_set
        self._lua.globals()["__py_after_module_loaded"] = self._after_module_loaded
        self._lua.globals()["__py_target_hit"] = self._target_hit
        self._lua.execute(lua_bootstrap_script())
        for module in self.options.preload_modules:
            if self.project.resolve_module(module):
                self._lua.globals().require(module)
        self._install_fixture_globals()

    def _install_fixture_globals(self):
        assert self._lua is not None
        for name, value in self.fixture.globals.items():
            self._lua.globals()[name] = self._to_lua_fixture_global(f"LuaGlobal.{name}", value)

    def _to_lua_fixture_global(self, api: str, value: Any):
        assert self._lua is not None
        if is_fixture_function_spec(value):
            return self._make_lua_fixture_function(api, value, drop_self=False)

        if isinstance(value, dict):
            table = self._lua.table()
            table["__fixture_global_api"] = api
            for key, item in value.items():
                if key == "__mock_methods":
                    continue
                table[key] = self._to_lua(item)
            for method_name, rules in (value.get("__mock_methods") or {}).items():
                table[method_name] = self._make_lua_fixture_function(
                    f"{api}.{method_name}", rules, drop_self=True, owner=table
                )
            return table

        return self._to_lua(value)

    def _make_lua_fixture_function(self, api: str, rules: Any, drop_self: bool, owner: Any = None):
        def call(*args: Any):
            actual_args = list(args)
            if drop_self and actual_args and is_fixture_owner(actual_args[0], api.rsplit(".", 1)[0]):
                actual_args = actual_args[1:]
            return_value = fixture_rule_return(rules, actual_args)
            self.calls.append(
                {
                    "api": api,
                    "operation": "lua_mock_call",
                    "args": [to_plain_data(item) for item in actual_args],
                    "return": to_plain_data(return_value),
                    "return_source": "fixture",
                }
            )
            return self._to_lua(return_value)

        return call

    def _load_module(self, module: str) -> str:
        normalized = module.replace("/", ".")
        path = self.project.resolve_module(normalized)
        if path is None:
            if normalized in LUA_STDLIB_MODULES:
                return f"return {normalized}"
            if normalized in self.options.mock_modules:
                if normalized not in self.loaded_modules:
                    self.loaded_modules.append(normalized)
                return f'return __ny_make_module_proxy("{normalized}")'
            diagnostic = Diagnostic(
                code="RequireNotFound",
                severity=SEVERITY_ERROR,
                message=f"Required Lua module not found at runtime: {normalized}",
                module=normalized,
                suggestion="Check the require path or configure an explicit mock boundary.",
            )
            self.add_diagnostic(diagnostic)
            raise LuaTestFailure(diagnostic.message)

        if normalized not in self.loaded_modules:
            self.loaded_modules.append(normalized)
        if len(self.loaded_modules) > self.options.max_lua_modules:
            diagnostic = Diagnostic(
                code="RequireBudgetExceeded",
                severity=SEVERITY_ERROR,
                message=f"Runtime require budget exceeded: {len(self.loaded_modules)} > {self.options.max_lua_modules}",
                module=normalized,
            )
            self.add_diagnostic(diagnostic)
            raise LuaTestFailure(diagnostic.message)

        return read_text_best_effort(path)

    def _set_path_target(self, target: str):
        self.path_target = target
        module = target
        method = None
        if ":" in target:
            module, method = target.split(":", 1)
        elif "#" in target:
            module, method = target.split("#", 1)
        self.path_target_module = normalize_module_name(module)
        self.path_target_method = method

    def _after_module_loaded(self, module: str, result: Any):
        normalized = normalize_module_name(module)
        if normalized not in self.loaded_modules:
            self.loaded_modules.append(normalized)
        if (
            not self.path_target_module
            or not self.path_target_method
            or normalized != self.path_target_module
        ):
            return None

        try:
            original = result[self.path_target_method]
        except Exception:
            diagnostic = Diagnostic(
                code="TargetFunctionNotFound",
                severity=SEVERITY_ERROR,
                message=f"Target function not found after module load: {self.path_target}",
                module=normalized,
            )
            self.add_diagnostic(diagnostic)
            return None

        if original is None:
            diagnostic = Diagnostic(
                code="TargetFunctionNotFound",
                severity=SEVERITY_ERROR,
                message=f"Target function not found after module load: {self.path_target}",
                module=normalized,
            )
            self.add_diagnostic(diagnostic)
            return None

        wrapper_factory = self._lua.globals()["__ny_wrap_target"]
        result[self.path_target_method] = wrapper_factory(normalized, self.path_target_method, original)
        return result

    def _target_hit(self, module: str, method: str, *args: Any):
        normalized = normalize_module_name(module)
        hit = {
            "target": self.path_target or f"{normalized}:{method}",
            "module": normalized,
            "method": method,
            "arg_count": len(args),
            "args_preview": [to_plain_preview(arg) for arg in args],
            "load_index": self.loaded_modules.index(normalized) if normalized in self.loaded_modules else None,
        }
        self.target_hits.append(hit)
        return None

    def _cs_set(self, path: str, value: Any):
        self.calls.append({"api": normalize_api_path(path), "operation": "set", "value": to_plain_data(value)})
        return None

    def _cs_call(self, path: str, *args: Any):
        api = normalize_api_path(path)
        member, normalized_api = self._resolve_member(api)
        actual_args = list(args)
        if actual_args and is_lua_mock_proxy(actual_args[0]):
            actual_args = actual_args[1:]

        if member is None:
            diagnostic = Diagnostic(
                code="CSharpApiNotFound",
                severity=SEVERITY_WARNING if self.options.mode == "learning" else SEVERITY_ERROR,
                message=f"C# API is not present in metadata: {api}",
                api=api,
                suggestion=self._nearest_api_suggestion(api),
            )
            self.add_diagnostic(diagnostic)
            if diagnostic.severity == SEVERITY_ERROR:
                raise LuaTestFailure(diagnostic.message)
            return self._default_return(None, api)

        self._validate_args(member, actual_args)
        return_value, source = self._fixture_or_default_return(member, actual_args)
        self._validate_return(member, return_value, api)

        call = {
            "api": normalized_api,
            "operation": "call",
            "args": [to_plain_data(item) for item in actual_args],
            "return": to_plain_data(return_value),
            "return_source": source,
        }
        self.calls.append(call)
        return self._to_lua(return_value)

    def _resolve_member(self, api: str) -> tuple[ApiMember | None, str]:
        exact = self.contract.get_member(api)
        if exact:
            return exact, exact.path

        if self.contract.has_type(api):
            return (
                ApiMember(
                    path=api,
                    owner=api,
                    name="__ctor",
                    kind="constructor",
                    call_kind="static",
                    args=[],
                    returns=api.removeprefix("CS."),
                ),
                api,
            )

        if ".Instance." in api:
            instance_path = api.replace(".Instance.", ".")
            member = self.contract.get_member(instance_path)
            if member:
                return member, instance_path

        return None, api

    def _validate_args(self, member: ApiMember, args: list[Any]):
        if member.kind == "constructor":
            return
        expected = member.args
        if len(args) != len(expected):
            diagnostic = Diagnostic(
                code="ArgumentMismatch",
                severity=SEVERITY_ERROR,
                message=f"Argument count mismatch for {member.path}",
                api=member.path,
                expected=[arg.to_dict() for arg in expected],
                actual=[describe_value(arg) for arg in args],
                suggestion="Check whether a parameter was omitted or passed in the wrong order.",
            )
            self.add_diagnostic(diagnostic)
            raise LuaTestFailure(diagnostic.message)

        mismatches = []
        for index, (arg_contract, actual) in enumerate(zip(expected, args), start=1):
            if not value_matches_type(actual, arg_contract.type):
                mismatches.append(
                    {
                        "index": index,
                        "expected": arg_contract.type,
                        "actual": describe_value(actual),
                    }
                )
        if mismatches:
            diagnostic = Diagnostic(
                code="ArgumentMismatch",
                severity=SEVERITY_ERROR,
                message=f"Argument type mismatch for {member.path}",
                api=member.path,
                expected=[arg.to_dict() for arg in expected],
                actual=mismatches,
                suggestion="Check parameter order and pass typed fixture objects for Unity objects.",
            )
            self.add_diagnostic(diagnostic)
            raise LuaTestFailure(diagnostic.message)

    def _fixture_or_default_return(self, member: ApiMember, args: list[Any]) -> tuple[Any, str]:
        fixture = self._find_fixture_return(member.path, args)
        if fixture is not _NO_FIXTURE:
            return fixture, "fixture"
        return self._default_return(member, member.path), "default"

    def _find_fixture_return(self, api: str, args: list[Any]) -> Any:
        candidates = [api]
        if ".Instance." in api:
            candidates.append(api.replace(".Instance.", "."))
        for key in candidates:
            if key not in self.fixture.mocks:
                continue
            rules = self.fixture.mocks[key]
            if not isinstance(rules, list):
                rules = [rules]
            for rule in rules:
                if not isinstance(rule, dict):
                    return rule
                if "when" not in rule or normalize_args(rule["when"]) == normalize_args(args):
                    return rule.get("return")
        return _NO_FIXTURE

    def _validate_return(self, member: ApiMember, value: Any, api: str):
        if member.returns == "void":
            return
        if not value_matches_type(value, member.returns):
            diagnostic = Diagnostic(
                code="ReturnTypeMismatch",
                severity=SEVERITY_ERROR,
                message=f"Mock return type mismatch for {api}",
                api=api,
                expected=member.returns,
                actual=describe_value(value),
                suggestion="Fix the fixture return value or override the API return contract.",
            )
            self.add_diagnostic(diagnostic)
            raise LuaTestFailure(diagnostic.message)

    def _default_return(self, member: ApiMember | None, api: str):
        return_type = member.returns if member else "object"
        if return_type in ("void", "System.Void"):
            return None
        if return_type in ("bool", "System.Boolean"):
            return False
        if return_type in ("int", "long", "short", "byte", "System.Int32", "System.Int64"):
            return 0
        if return_type in ("float", "double", "number", "System.Single", "System.Double"):
            return 0.0
        if return_type in ("string", "System.String"):
            return ""
        if return_type in ("table", "list", "array"):
            return {}
        return {"__mock_type": return_type if return_type != "object" else api, "__name": api}

    def _invoke_target(self, target: str):
        assert self._lua is not None
        module, path = resolve_target_module(self.project, target)
        if path is None:
            raise LuaTestFailure(f"Target Lua module not found: {module}")

        if ":" in target:
            module_name, method = target.split(":", 1)
            module_name = module_name.replace("/", ".").removesuffix(".lua")
            table = self._lua.globals().require(module_name)
            func = table[method]
            self_value = self.fixture.self_value if self.fixture.self_value is not None else table
            return func(self._to_lua(self_value), *[self._to_lua(arg) for arg in self.fixture.args])

        if "#" in target:
            module_name, method = target.split("#", 1)
            module_name = module_name.replace("/", ".").removesuffix(".lua")
            table = self._lua.globals().require(module_name)
            return table[method](*[self._to_lua(arg) for arg in self.fixture.args])

        return self._lua.globals().require(module)

    def _to_lua(self, value: Any):
        assert self._lua is not None
        if value is None:
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, list):
            table = self._lua.table()
            for index, item in enumerate(value, start=1):
                table[index] = self._to_lua(item)
            return table
        if isinstance(value, dict):
            table = self._lua.table()
            for key, item in value.items():
                table[key] = self._to_lua(item)
            return table
        return value

    def _nearest_api_suggestion(self, api: str) -> str | None:
        suffix = api.split(".")[-1].lower()
        owner = ".".join(api.split(".")[:-1])
        owner_prefix = owner.rsplit(".", 1)[0] if "." in owner else owner
        candidates = [
            path
            for path in self.contract.members
            if path.lower().endswith("." + suffix) or path.startswith(owner_prefix)
        ]
        if not candidates:
            return None
        return "Did you mean one of: " + ", ".join(sorted(candidates)[:5])


_NO_FIXTURE = object()


def is_fixture_function_spec(value: Any) -> bool:
    return isinstance(value, dict) and (
        "__mock_return" in value or "__mock_rules" in value or "return" in value or "when" in value
    )


def fixture_rule_return(rules: Any, args: list[Any]) -> Any:
    if isinstance(rules, dict) and "__mock_return" in rules:
        return rules["__mock_return"]
    if isinstance(rules, dict) and "__mock_rules" in rules:
        rules = rules["__mock_rules"]

    if not isinstance(rules, list):
        rules = [rules]

    for rule in rules:
        if not isinstance(rule, dict):
            return rule
        if "when" not in rule or normalize_args(rule["when"]) == normalize_args(args):
            return rule.get("return")
    return None


def normalize_args(args: Any) -> list[Any]:
    if not isinstance(args, list):
        return [to_plain_data(args)]
    return [to_plain_data(item) for item in args]


def is_lua_mock_proxy(value: Any) -> bool:
    try:
        return value["__mock_path"] is not None
    except Exception:
        return False


def is_fixture_owner(value: Any, api: str) -> bool:
    try:
        return value["__fixture_global_api"] == api
    except Exception:
        return False


def get_lua_field(value: Any, key: str) -> Any:
    try:
        return value[key]
    except Exception:
        return None


def describe_value(value: Any) -> dict[str, Any]:
    plain = to_plain_data(value)
    mock_type = None
    if isinstance(plain, dict):
        mock_type = plain.get("__mock_type") or plain.get("__mock_path")
    if mock_type:
        return {"type": str(mock_type), "value": plain}
    if value is None:
        return {"type": "nil", "value": None}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int) and not isinstance(value, bool):
        return {"type": "int", "value": value}
    if isinstance(value, float):
        return {"type": "number", "value": value}
    if isinstance(value, str):
        return {"type": "string", "value": value}
    if isinstance(plain, list):
        return {"type": "table", "value": plain}
    if isinstance(plain, dict):
        return {"type": "table", "value": plain}
    return {"type": type(value).__name__, "value": str(value)}


def value_matches_type(value: Any, expected: str) -> bool:
    if expected in ("any", "object", "System.Object"):
        return True
    expected_parts = {part.strip() for part in expected.split("|")}
    actual = describe_value(value)
    actual_type = actual["type"]
    actual_value = actual["value"]

    for expected_type in expected_parts:
        if expected_type in ("any", "object", "System.Object"):
            return True
        if expected_type in ("nil", "void"):
            if value is None:
                return True
        elif expected_type in ("bool", "System.Boolean"):
            if isinstance(value, bool):
                return True
        elif expected_type in ("int", "long", "short", "byte", "System.Int32", "System.Int64"):
            if isinstance(value, int) and not isinstance(value, bool):
                return True
        elif expected_type in ("float", "double", "number", "System.Single", "System.Double"):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return True
        elif expected_type in ("string", "System.String"):
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                return True
        elif expected_type in ("table", "list", "array"):
            if isinstance(actual_value, (dict, list)):
                return True
        elif isinstance(actual_value, dict):
            mock_type = actual_value.get("__mock_type") or actual_value.get("__mock_path")
            if mock_type == expected_type or str(mock_type).endswith("." + expected_type):
                return True
        elif actual_type == expected_type:
            return True
    return False


def to_plain_data(value: Any) -> Any:
    """Convert Lua tables and Python values into JSON-compatible data."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, dict):
        return {str(key): to_plain_data(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [to_plain_data(item) for item in value]

    if hasattr(value, "items"):
        try:
            items = list(value.items())
        except Exception:
            items = []
        if items:
            keys = [key for key, _ in items]
            if all(isinstance(key, int) for key in keys):
                ordered = sorted(items, key=lambda pair: pair[0])
                if [key for key, _ in ordered] == list(range(1, len(ordered) + 1)):
                    return [to_plain_data(item) for _, item in ordered]
            return {str(key): to_plain_data(item) for key, item in items}

    return str(value)


def to_plain_preview(value: Any, max_depth: int = 1, max_items: int = 12, _seen: set[int] | None = None) -> Any:
    """Convert a value into a bounded JSON-compatible preview.

    Target hit records often include the module table as `self`. Real project
    module tables can be large or cyclic, so reports should show enough context
    to validate the call without recursively expanding the whole runtime graph.
    """

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if _seen is None:
        _seen = set()
    marker = id(value)
    if marker in _seen:
        return {"__preview": "recursive"}
    _seen.add(marker)

    if isinstance(value, dict):
        return _preview_mapping(value.items(), max_depth, max_items, _seen)

    if isinstance(value, (list, tuple)):
        items = list(value[:max_items])
        payload = [to_plain_preview(item, max_depth - 1, max_items, _seen) for item in items]
        if len(value) > max_items:
            payload.append({"__preview": "truncated", "remaining": len(value) - max_items})
        return payload

    if hasattr(value, "items"):
        try:
            return _preview_mapping(value.items(), max_depth, max_items, _seen)
        except Exception:
            return str(value)

    return str(value)


def _preview_mapping(items: Any, max_depth: int, max_items: int, seen: set[int]) -> Any:
    captured = []
    truncated = False
    iterator = iter(items)
    for index, pair in enumerate(iterator):
        if index >= max_items:
            truncated = True
            break
        captured.append(pair)

    if max_depth <= 0:
        return {
            "__preview": "table",
            "keys": [str(key) for key, _ in captured],
            "truncated": truncated,
        }

    keys = [key for key, _ in captured]
    if keys and all(isinstance(key, int) for key in keys):
        ordered = sorted(captured, key=lambda pair: pair[0])
        if [key for key, _ in ordered] == list(range(1, len(ordered) + 1)):
            payload = [to_plain_preview(item, max_depth - 1, max_items, seen) for _, item in ordered]
            if truncated:
                payload.append({"__preview": "truncated"})
            return payload

    payload = {
        str(key): to_plain_preview(item, max_depth - 1, max_items, seen)
        for key, item in captured
    }
    if truncated:
        payload["__preview_truncated"] = True
    return payload
