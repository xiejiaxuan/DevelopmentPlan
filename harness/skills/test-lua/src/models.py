"""Data models for the headless Lua test runner."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
import uuid


SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"


@dataclass
class Diagnostic:
    """Agent-readable failure or warning emitted by the Lua runner."""

    code: str
    severity: str
    message: str
    path: str | None = None
    line: int | None = None
    api: str | None = None
    module: str | None = None
    expected: Any = None
    actual: Any = None
    suggestion: str | None = None
    call_path: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        optional = {
            "path": self.path,
            "line": self.line,
            "api": self.api,
            "module": self.module,
            "expected": self.expected,
            "actual": self.actual,
            "suggestion": self.suggestion,
            "call_path": self.call_path or None,
        }
        data.update({key: value for key, value in optional.items() if value not in (None, [], {})})
        return data


@dataclass
class ApiArgument:
    """Single C# API argument contract."""

    name: str
    type: str = "any"

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "type": self.type}


@dataclass
class ApiMember:
    """Callable or readable C# member exposed to Lua."""

    path: str
    owner: str
    name: str
    kind: str = "method"
    call_kind: str = "static"
    args: list[ApiArgument] = field(default_factory=list)
    returns: str = "void"
    source: str | None = None
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "path": self.path,
            "owner": self.owner,
            "name": self.name,
            "kind": self.kind,
            "call_kind": self.call_kind,
            "args": [arg.to_dict() for arg in self.args],
            "return": self.returns,
        }
        if self.source:
            data["source"] = self.source
        if self.line:
            data["line"] = self.line
        return data

    @classmethod
    def from_dict(cls, path: str, data: dict[str, Any]) -> "ApiMember":
        owner = data.get("owner") or ".".join(path.split(".")[:-1])
        name = data.get("name") or path.split(".")[-1]
        raw_args = data.get("args") or []
        args = [
            item
            if isinstance(item, ApiArgument)
            else ApiArgument(name=item.get("name", f"arg{index + 1}"), type=item.get("type", "any"))
            for index, item in enumerate(raw_args)
        ]
        call_kind = data.get("call_kind")
        if call_kind is None:
            call_kind = "static" if data.get("static", True) else "instance"
        return cls(
            path=path,
            owner=owner,
            name=name,
            kind=data.get("kind", "method"),
            call_kind=call_kind,
            args=args,
            returns=data.get("return", data.get("returns", "void")),
            source=data.get("source"),
            line=data.get("line"),
        )


@dataclass
class ApiContract:
    """C# metadata used by the dynamic CS mock."""

    members: dict[str, ApiMember] = field(default_factory=dict)
    types: set[str] = field(default_factory=set)
    generated_from: list[str] = field(default_factory=list)

    def add_type(self, type_path: str):
        self.types.add(normalize_api_path(type_path))

    def add_member(self, member: ApiMember):
        member.path = normalize_api_path(member.path)
        member.owner = normalize_api_path(member.owner)
        self.types.add(member.owner)
        self.members[member.path] = member

    def get_member(self, path: str) -> ApiMember | None:
        normalized = normalize_api_path(path)
        member = self.members.get(normalized)
        if member:
            return member
        if ".Instance." in normalized:
            return self.members.get(normalized.replace(".Instance.", "."))
        return None

    def has_type(self, path: str) -> bool:
        return normalize_api_path(path) in self.types

    def has_path(self, path: str) -> bool:
        normalized = normalize_api_path(path)
        if normalized in self.members or normalized in self.types:
            return True
        if ".Instance." in normalized:
            instance_member = normalized.replace(".Instance.", ".")
            if instance_member in self.members or instance_member in self.types:
                return True
        return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "generated_from": list(self.generated_from),
            "types": sorted(self.types),
            "apis": {path: member.to_dict() for path, member in sorted(self.members.items())},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ApiContract":
        contract = cls()
        for type_path in data.get("types", []):
            contract.add_type(type_path)
        raw_members = data.get("apis", data.get("members", data))
        if isinstance(raw_members, dict):
            for path, member_data in raw_members.items():
                if not isinstance(member_data, dict):
                    continue
                if path in {"version", "generated_at", "generated_from", "types"}:
                    continue
                contract.add_member(ApiMember.from_dict(path, member_data))
        contract.generated_from = list(data.get("generated_from", []))
        return contract


@dataclass
class LuaModuleRef:
    """A Lua module reference found during static scanning."""

    module: str
    path: str
    line: int

    def to_dict(self) -> dict[str, Any]:
        return {"module": self.module, "path": self.path, "line": self.line}


@dataclass
class CSharpRef:
    """A CS.* reference found during static scanning."""

    api: str
    path: str
    line: int

    def to_dict(self) -> dict[str, Any]:
        return {"api": self.api, "path": self.path, "line": self.line}


@dataclass
class StaticScanResult:
    """Static dependency scan output for one or more Lua modules."""

    target: str
    modules: list[str] = field(default_factory=list)
    requires: list[LuaModuleRef] = field(default_factory=list)
    csharp_refs: list[CSharpRef] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    max_depth: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "modules": self.modules,
            "requires": [item.to_dict() for item in self.requires],
            "csharp_refs": [item.to_dict() for item in self.csharp_refs],
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "max_depth": self.max_depth,
        }


@dataclass
class TestResult:
    """Single target execution result."""

    test_id: str
    name: str
    status: str
    duration: float = 0.0
    message: str = ""
    trace: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "name": self.name,
            "status": self.status,
            "duration": self.duration,
            "message": self.message,
            "trace": self.trace,
        }


@dataclass
class TestSuite:
    """Aggregated headless Lua test result plus runner metadata."""

    suite_id: str
    path: str
    name: str
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    duration: float = 0.0
    tests: list[TestResult] = field(default_factory=list)
    created_at: str = ""
    execution_mode: str = "headless-lupa"
    coverage_level: str = "contract"
    unsupported: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    runner: str = "lupa"
    diagnostics: list[Diagnostic] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    scan: dict[str, Any] | None = None
    report_path: str | None = None

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat()
        self.tests = [item if isinstance(item, TestResult) else TestResult(**item) for item in self.tests]
        self.diagnostics = [
            item if isinstance(item, Diagnostic) else Diagnostic(**item) for item in self.diagnostics
        ]

    def add_result(self, result: TestResult):
        self.tests.append(result)
        self.total += 1
        if result.status == "passed":
            self.passed += 1
        elif result.status == "failed":
            self.failed += 1
        elif result.status == "error":
            self.errors += 1

    def add_diagnostic(self, diagnostic: Diagnostic):
        self.diagnostics.append(diagnostic)

    @property
    def all_passed(self) -> bool:
        return self.total > 0 and self.passed == self.total and self.failed == 0 and self.errors == 0

    def to_dict(self) -> dict[str, Any]:
        data = {
            "suite_id": self.suite_id,
            "path": self.path,
            "name": self.name,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "errors": self.errors,
            "duration": self.duration,
            "created_at": self.created_at,
            "tests": [item.to_dict() for item in self.tests],
            "execution_mode": self.execution_mode,
            "coverage_level": self.coverage_level,
            "unsupported": list(self.unsupported),
            "notes": list(self.notes),
            "runner": self.runner,
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "calls": list(self.calls),
        }
        if self.scan is not None:
            data["scan"] = self.scan
        if self.report_path:
            data["report_path"] = self.report_path
        return data


def normalize_api_path(path: str) -> str:
    """Normalize C# paths to the Lua-facing CS.* form."""

    cleaned = str(path).strip().replace("::", ".").replace("+", ".")
    if cleaned.startswith("global::"):
        cleaned = cleaned[len("global::") :]
    if not cleaned.startswith("CS."):
        cleaned = f"CS.{cleaned}"
    return cleaned


def create_suite(
    path: str,
    name: str = "",
    execution_mode: str = "headless-lupa",
    coverage_level: str = "contract",
    unsupported: list[str] | None = None,
    notes: list[str] | None = None,
    runner: str = "lupa",
) -> TestSuite:
    """Create a new test suite with runner metadata."""

    return TestSuite(
        suite_id=str(uuid.uuid4()),
        path=path,
        name=name or Path(path).name or path,
        execution_mode=execution_mode,
        coverage_level=coverage_level,
        unsupported=list(unsupported or []),
        notes=list(notes or []),
        runner=runner,
    )
