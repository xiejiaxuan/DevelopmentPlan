"""Bootstrap and resolve a project-local Lua test runtime."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys


SKILL_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_ROOT = SKILL_ROOT / ".runtime"
RUNTIME_BIN_DIR = RUNTIME_ROOT / "bin"
RUNTIME_MANIFEST = RUNTIME_ROOT / "runtime.json"
PYTHON_TOOL_ROOT = RUNTIME_ROOT / "python-tools"
HEREROCKS_TARGET = PYTHON_TOOL_ROOT / "hererocks"

DEFAULT_LUA_VERSION = "5.4.4"
DEFAULT_LUAROCKS_VERSION = "3.8.0"
DEFAULT_HEREROCKS_VERSION = "0.25.1"
DEFAULT_BUSTED_ROCK = "busted"


class BootstrapError(RuntimeError):
    """Raised when the local runtime cannot be prepared."""


def _script_extensions() -> tuple[str, ...]:
    if sys.platform.startswith("win"):
        return (".bat", ".cmd", ".exe", "")
    return ("", ".sh")


def _find_executable(base_dir: Path, name: str) -> Path | None:
    for suffix in _script_extensions():
        candidate = base_dir / f"{name}{suffix}"
        if candidate.exists():
            return candidate
    return None


def _ensure_runtime_dirs():
    RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)
    PYTHON_TOOL_ROOT.mkdir(parents=True, exist_ok=True)


def _run(command: list[str], cwd: Path | None = None):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
    )
    if result.returncode != 0:
        raise BootstrapError(result.stderr.strip() or result.stdout.strip() or "bootstrap command failed")
    return result


def _ensure_hererocks(force: bool = False) -> Path:
    _ensure_runtime_dirs()
    if force and HEREROCKS_TARGET.exists():
        shutil.rmtree(HEREROCKS_TARGET, ignore_errors=True)
    if not (HEREROCKS_TARGET / "hererocks.py").exists():
        _run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--target",
                str(HEREROCKS_TARGET),
                f"hererocks=={DEFAULT_HEREROCKS_VERSION}",
            ]
        )
    return HEREROCKS_TARGET


def detect_build_target() -> str | None:
    """Choose the best available native toolchain for hererocks."""

    if not sys.platform.startswith("win"):
        return None
    if shutil.which("cl"):
        return "vs"
    if shutil.which("gcc"):
        return "mingw"
    return None


def _run_hererocks(force: bool = False):
    hererocks_target = _ensure_hererocks(force=force)
    target = detect_build_target()
    if sys.platform.startswith("win") and not target:
        raise BootstrapError(
            "No supported compiler toolchain was found. Install Visual Studio Build Tools "
            "or GCC/MinGW, then run `python -m src.cli bootstrap` again."
        )

    argv = [
        "hererocks",
        str(RUNTIME_ROOT),
        "-l",
        DEFAULT_LUA_VERSION,
        "-r",
        DEFAULT_LUAROCKS_VERSION,
    ]
    if target:
        argv.extend(["--target", target])
    if force:
        argv.append("-i")
    script = (
        "import json, sys; "
        f"sys.path.insert(0, r'{hererocks_target}'); "
        "import hererocks; "
        f"sys.argv = json.loads(r'''{json.dumps(argv)}'''); "
        "hererocks.main()"
    )
    _run([sys.executable, "-c", script], cwd=SKILL_ROOT)


def _write_manifest(data: dict):
    _ensure_runtime_dirs()
    RUNTIME_MANIFEST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def read_runtime_manifest() -> dict | None:
    if not RUNTIME_MANIFEST.exists():
        return None
    return json.loads(RUNTIME_MANIFEST.read_text(encoding="utf-8"))


def get_local_luarocks_command() -> list[str] | None:
    executable = _find_executable(RUNTIME_BIN_DIR, "luarocks")
    if not executable:
        return None
    return [str(executable)]


def get_local_busted_command() -> list[str] | None:
    executable = _find_executable(RUNTIME_BIN_DIR, "busted")
    if not executable:
        return None
    return [str(executable)]


def get_global_busted_command() -> list[str] | None:
    executable = shutil.which("busted")
    if not executable:
        return None
    return [executable]


def get_busted_status() -> dict:
    local = get_local_busted_command()
    if local:
        manifest = read_runtime_manifest() or {}
        return {
            "installed": True,
            "source": "local-cache",
            "command": local,
            "runtime_root": str(RUNTIME_ROOT),
            "manifest": manifest,
        }

    global_command = get_global_busted_command()
    if global_command:
        return {
            "installed": True,
            "source": "global",
            "command": global_command,
            "runtime_root": str(RUNTIME_ROOT),
            "manifest": read_runtime_manifest(),
        }

    return {
        "installed": False,
        "source": None,
        "command": None,
        "runtime_root": str(RUNTIME_ROOT),
        "manifest": read_runtime_manifest(),
    }


def bootstrap_local_runtime(force: bool = False) -> dict:
    """Install a private Lua + LuaRocks + busted runtime under .runtime."""

    if not force:
        existing = get_local_busted_command()
        if existing:
            manifest = read_runtime_manifest() or {}
            return {
                "success": True,
                "source": "local-cache",
                "command": existing,
                "runtime_root": str(RUNTIME_ROOT),
                "manifest": manifest,
            }

    _run_hererocks(force=force)
    luarocks_command = get_local_luarocks_command()
    if not luarocks_command:
        raise BootstrapError("local luarocks executable was not created")

    _run(luarocks_command + ["install", DEFAULT_BUSTED_ROCK], cwd=SKILL_ROOT)
    busted_command = get_local_busted_command()
    if not busted_command:
        raise BootstrapError("busted install finished but no local executable was found")

    manifest = {
        "installed_at": datetime.utcnow().isoformat() + "Z",
        "lua_version": DEFAULT_LUA_VERSION,
        "luarocks_version": DEFAULT_LUAROCKS_VERSION,
        "hererocks_version": DEFAULT_HEREROCKS_VERSION,
        "busted_rock": DEFAULT_BUSTED_ROCK,
        "command": busted_command,
    }
    _write_manifest(manifest)
    return {
        "success": True,
        "source": "local-cache",
        "command": busted_command,
        "runtime_root": str(RUNTIME_ROOT),
        "manifest": manifest,
    }


def resolve_busted_command(auto_bootstrap: bool = False) -> list[str] | None:
    status = get_busted_status()
    if status["installed"]:
        return status["command"]
    if auto_bootstrap:
        return bootstrap_local_runtime()["command"]
    return None
