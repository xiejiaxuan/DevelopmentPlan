"""
CLI 入口

用法：
    python -m test_unity.cli list
    python -m test_unity.cli run login
    python -m test_unity.cli show login
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .flow_engine import (
    discover_flows,
    load_flow,
    run_flow,
    FlowNotFoundError,
    FlowParseError,
)
from .models import FlowStatus, StepStatus


def _fmt_status(s: str) -> str:
    icons = {
        FlowStatus.PASSED.value: "✓",
        FlowStatus.FAILED.value: "✗",
        FlowStatus.TIMEOUT.value: "⏱",
        FlowStatus.RUNNING.value: "⟳",
        FlowStatus.PENDING.value: "·",
        StepStatus.PASSED.value: "✓",
        StepStatus.FAILED.value: "✗",
        StepStatus.TIMEOUT.value: "⏱",
        StepStatus.SKIPPED.value: "—",
        StepStatus.PENDING.value: "·",
        StepStatus.RUNNING.value: "⟳",
    }
    return f"{icons.get(s, '?')} {s}"


def cmd_list(args):
    flows = discover_flows()
    if not flows:
        print("（无可用流程）")
        return
    for name in flows:
        try:
            flow = load_flow(name)
            print(f"  {name:20s}  {flow.description or ''}")
        except Exception as e:
            print(f"  {name:20s}  [解析失败: {e}]")


def cmd_show(args):
    try:
        flow = load_flow(args.name)
    except (FlowNotFoundError, FlowParseError) as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(1)

    print(f"流程：{flow.name}")
    print(f"描述：{flow.description or '（无）'}")
    print(f"总超时：{flow.timeout}s")
    print(f"步骤数：{len(flow.steps)}")
    print()
    for i, s in enumerate(flow.steps, 1):
        desc = f"  ({s.description})" if s.description else ""
        print(f"  {i:2d}. [{s.id}]  action={s.action}  timeout={s.timeout}s{desc}")
        if s.params:
            for k, v in s.params.items():
                print(f"          {k}: {v}")


def cmd_run(args):
    try:
        result = asyncio.run(
            run_flow(
                args.name,
                unity_url=args.url,
                connect_timeout=args.connect_timeout,
            )
        )
    except (FlowNotFoundError, FlowParseError) as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"执行失败：{e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        sys.exit(0 if result.all_passed else 1)

    print(f"\n流程：{result.flow_name}")
    print(f"状态：{_fmt_status(result.status.value)}")
    print(f"耗时：{result.duration:.2f}s")
    print(f"步骤：{result.passed}/{result.total} 通过\n")

    for s in result.steps:
        icon = _fmt_status(s.status.value)
        print(f"  {icon}  [{s.step_id}]  {s.action}  ({s.duration:.2f}s)")
        if s.error:
            print(f"       错误：{s.error}")

    if result.error:
        print(f"\n中止原因：{result.error}")

    print()
    sys.exit(0 if result.all_passed else 1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m test_unity.cli",
        description="Unity 自动化测试流程运行器",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="列出所有可用流程")

    p_show = sub.add_parser("show", help="查看流程定义")
    p_show.add_argument("name", help="流程名称")

    p_run = sub.add_parser("run", help="执行流程")
    p_run.add_argument("name", help="流程名称")
    p_run.add_argument(
        "--url",
        default=None,
        help="HTTP 模式 MCP 地址，如 http://127.0.0.1:8080（不指定则使用 stdio）",
    )
    p_run.add_argument(
        "--connect-timeout",
        type=float,
        default=15.0,
        help="连接 Unity MCP 超时秒数（默认 15）",
    )
    p_run.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    {"list": cmd_list, "show": cmd_show, "run": cmd_run}[args.command](args)


if __name__ == "__main__":
    main()
