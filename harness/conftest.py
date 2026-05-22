"""
pytest 配置
"""

import sys
from pathlib import Path

root = Path(__file__).parent

SKILL_SRC_PATHS = [
    root / "skills" / "task-manager" / "src",
    root / "skills" / "task-executor" / "src",
    root / "skills" / "task-plan" / "src",
    root / "skills" / "test-lua" / "src",
    root / "skills" / "test-unity" / "src",
    root / "tools",
]

TESTS_DIRS = [
    root / "skills" / "task-manager" / "tests",
    root / "skills" / "task-executor" / "tests",
    root / "skills" / "task-plan" / "tests",
    root / "skills" / "test-lua" / "tests",
    root / "skills" / "test-unity" / "tests",
]

for p in TESTS_DIRS:
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

for p in SKILL_SRC_PATHS:
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
