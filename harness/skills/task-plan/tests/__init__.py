"""
pytest 配置
"""
import sys
from pathlib import Path

# 添加 src 和 tools 目录到 sys.path
sys.path.insert(0, str(Path(__file__).parent / "src"))
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "skills" / "task-manager" / "src"))