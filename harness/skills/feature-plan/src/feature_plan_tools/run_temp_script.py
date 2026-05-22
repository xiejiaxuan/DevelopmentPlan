from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a long generated Python script through a temporary file instead of an oversized shell command."
    )
    parser.add_argument("script_file", type=Path, help="Path to a UTF-8 Python script to execute.")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments passed to the script.")
    args = parser.parse_args(argv)

    source = args.script_file.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="feature-plan-") as temp_dir:
        temp_script = Path(temp_dir) / args.script_file.name
        temp_script.write_text(source, encoding="utf-8")
        completed = subprocess.run([sys.executable, str(temp_script), *args.args], check=False)
        return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
