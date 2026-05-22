"""Codebase structure analysis helpers."""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class FileInfo:
    path: str
    relative_path: str
    file_type: str
    category: str
    module_name: str
    is_test: bool
    is_new: bool


class CodebaseAnalyzer:
    SOURCE_EXTENSIONS = {
        ".py",
        ".lua",
        ".js",
        ".ts",
        ".go",
        ".rs",
        ".java",
        ".c",
        ".cpp",
        ".h",
        ".hpp",
        ".cs",
        ".rb",
        ".php",
    }
    TEST_PATTERNS = {
        "_test.py",
        "_tests.py",
        "test_*.py",
        "tests.py",
        ".spec.js",
        ".spec.ts",
        ".test.js",
        ".test.ts",
        "_test.go",
        "_test.rs",
    }
    CONFIG_EXTENSIONS = {".yaml", ".yml", ".json", ".toml", ".ini", ".cfg"}
    DOC_EXTENSIONS = {".md", ".txt", ".rst"}

    def __init__(self, root_path: str):
        self.root_path = Path(root_path)

    def analyze(self) -> Dict[str, List[str]]:
        result = {"source": [], "test": [], "config": [], "doc": []}
        if not self.root_path.exists():
            return result

        for root, dirs, files in os.walk(self.root_path):
            dirs[:] = [
                directory
                for directory in dirs
                if not directory.startswith(".")
                and directory not in {"__pycache__", "node_modules", "venv", ".git", "Library", "Temp"}
            ]

            for filename in files:
                full_path = os.path.join(root, filename)
                rel_path = os.path.relpath(full_path, self.root_path)
                ext = Path(filename).suffix

                if self._is_test_file(filename):
                    result["test"].append(rel_path)
                elif ext in self.SOURCE_EXTENSIONS:
                    result["source"].append(rel_path)
                elif ext in self.CONFIG_EXTENSIONS:
                    result["config"].append(rel_path)
                elif ext in self.DOC_EXTENSIONS:
                    result["doc"].append(rel_path)

        return result

    def _is_test_file(self, filename: str) -> bool:
        for pattern in self.TEST_PATTERNS:
            if "*" in pattern:
                if re.match(pattern.replace("*", ".*"), filename):
                    return True
            elif pattern in filename:
                return True
        return False

    def find_related_files(self, keywords: List[str]) -> List[str]:
        if not keywords:
            return []

        structure = self.analyze()
        all_files = structure["source"] + structure["test"] + structure["config"]
        related = []
        for path in all_files:
            lowered = path.lower()
            if any(keyword.lower() in lowered for keyword in keywords):
                related.append(path)
        return related

    def detect_language(self) -> Optional[str]:
        sources = self.analyze()["source"]
        if not sources:
            return None

        language_map = {
            ".py": "Python",
            ".lua": "Lua",
            ".js": "JavaScript",
            ".ts": "TypeScript",
            ".go": "Go",
            ".rs": "Rust",
            ".java": "Java",
            ".cs": "C#",
        }
        extension = Counter(Path(path).suffix for path in sources).most_common(1)[0][0]
        return language_map.get(extension, "Unknown")

    def get_module_name(self, file_path: str) -> str:
        rel = os.path.relpath(file_path, self.root_path)
        parts = Path(rel).parts
        if len(parts) > 1:
            return ".".join(parts[1:]).rsplit(".", 1)[0]
        return Path(rel).stem


def suggest_files_for_objective(objective: str, language: str) -> Dict[str, List[str]]:
    lowered = objective.lower()
    suggestions = {"create": [], "modify": []}

    if any(keyword in lowered for keyword in ["auth", "login", "register", "用户", "登录", "注册"]):
        if language == "Python":
            suggestions["create"] = ["src/auth.py", "tests/test_auth.py"]
            suggestions["modify"] = ["src/app.py"]
        elif language == "Lua":
            suggestions["create"] = ["src/auth.lua", "tests/test_auth.lua"]
            suggestions["modify"] = ["src/app.lua"]
        elif language == "C#":
            suggestions["create"] = ["Assets/Game/Scripts/Auth/AuthController.cs"]
            suggestions["modify"] = ["Assets/Game/Scripts/GameApp.cs"]
    elif any(keyword in lowered for keyword in ["api", "接口", "rest"]):
        if language == "Python":
            suggestions["create"] = ["src/api.py", "tests/test_api.py"]
        elif language == "Lua":
            suggestions["create"] = ["src/api.lua", "tests/test_api.lua"]
    elif any(keyword in lowered for keyword in ["bug", "fix", "修复", "错误"]):
        suggestions["modify"] = ["<相关文件>"]
    elif any(keyword in lowered for keyword in ["test", "测试"]):
        ext = get_ext(language)
        suggestions["create"] = [f"tests/test_new_feature.{ext}"]
    else:
        suggestions["create"] = [f"src/new_module.{get_ext(language)}"]

    return suggestions


def get_ext(language: str) -> str:
    extensions = {
        "Python": "py",
        "Lua": "lua",
        "JavaScript": "js",
        "TypeScript": "ts",
        "Go": "go",
        "Rust": "rs",
        "Java": "java",
        "C#": "cs",
    }
    return extensions.get(language, "py")
