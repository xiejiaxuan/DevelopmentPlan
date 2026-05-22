"""
test_unity 单元测试
"""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path
import tempfile, textwrap

from test_unity.models import (
    FlowStatus,
    StepStatus,
    FlowDef,
    FlowStep,
    create_flow_result,
)
from test_unity.flow_engine import (
    parse_flow,
    load_flow,
    discover_flows,
    FlowRunner,
    FlowNotFoundError,
    FlowParseError,
)
from test_unity.mcp_client import MCPTimeoutError


FLOWS_DIR = Path(__file__).parent.parent / "flows"


class TestParseFlow:
    def test_minimal(self):
        data = {"name": "demo", "steps": [{"id": "s1", "action": "play"}]}
        flow = parse_flow(data)
        assert flow.name == "demo"
        assert len(flow.steps) == 1
        assert flow.steps[0].action == "play"

    def test_defaults(self):
        data = {
            "name": "demo",
            "steps": [{"action": "sleep", "params": {"seconds": 1}}],
        }
        flow = parse_flow(data)
        assert flow.timeout == 120.0
        assert flow.steps[0].timeout == 30.0
        assert flow.steps[0].on_fail == "abort"

    def test_missing_name_raises(self):
        with pytest.raises(FlowParseError):
            parse_flow({"steps": [{"action": "play"}]})

    def test_missing_steps_raises(self):
        with pytest.raises(FlowParseError):
            parse_flow({"name": "x"})

    def test_step_missing_action_raises(self):
        with pytest.raises(FlowParseError):
            parse_flow({"name": "x", "steps": [{"id": "s1"}]})


class TestDiscoverAndLoad:
    def test_discover_login(self):
        flows = discover_flows(FLOWS_DIR)
        assert "login" in flows

    def test_load_login(self):
        flow = load_flow("login", FLOWS_DIR)
        assert flow.name == "login"
        assert len(flow.steps) >= 4

    def test_load_nonexistent(self):
        with pytest.raises(FlowNotFoundError):
            load_flow("nonexistent_xyz", FLOWS_DIR)

    def test_load_from_temp(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "demo.yaml"
            p.write_text(
                textwrap.dedent("""
                name: demo
                steps:
                  - action: sleep
                    params:
                      seconds: 0
            """),
                encoding="utf-8",
            )
            flow = load_flow("demo", Path(d))
            assert flow.name == "demo"


class TestFlowRunner:
    def _make_uc(self):
        uc = MagicMock()
        uc.play = AsyncMock()
        uc.stop = AsyncMock()
        uc.wait_for_ui = AsyncMock()
        uc.wait_for_scene = AsyncMock()
        uc.wait_for_play_mode = AsyncMock()
        uc.click_ui = AsyncMock()
        uc.set_input = AsyncMock()
        uc.execute_code = AsyncMock(return_value="OK")
        return uc

    def _make_flow(self, steps):
        return FlowDef(
            name="test",
            steps=[
                FlowStep(
                    id=s["id"],
                    action=s["action"],
                    params=s.get("params", {}),
                    timeout=s.get("timeout", 5.0),
                )
                for s in steps
            ],
        )

    def test_all_pass(self):
        uc = self._make_uc()
        flow = self._make_flow(
            [
                {"id": "s1", "action": "play"},
                {"id": "s2", "action": "sleep", "params": {"seconds": 0}},
            ]
        )
        result = asyncio.run(FlowRunner(uc).run(flow))
        assert result.status == FlowStatus.PASSED
        assert result.passed == 2

    def test_abort_on_fail(self):
        uc = self._make_uc()
        uc.click_ui.side_effect = Exception("not found")
        flow = self._make_flow(
            [
                {"id": "s1", "action": "click_ui", "params": {"target": "Btn"}},
                {"id": "s2", "action": "sleep", "params": {"seconds": 0}},
            ]
        )
        result = asyncio.run(FlowRunner(uc).run(flow))
        assert result.status == FlowStatus.FAILED
        assert result.total == 1

    def test_timeout_step(self):
        uc = self._make_uc()

        async def slow(*a, **kw):
            await asyncio.sleep(10)

        uc.wait_for_ui.side_effect = slow
        flow = self._make_flow(
            [
                {
                    "id": "s1",
                    "action": "wait_for_ui",
                    "params": {"query": "Panel"},
                    "timeout": 0.05,
                },
            ]
        )
        result = asyncio.run(FlowRunner(uc).run(flow))
        assert result.steps[0].status == StepStatus.TIMEOUT

    def test_continue_on_fail(self):
        uc = self._make_uc()
        uc.play.side_effect = Exception("editor error")
        steps = [
            FlowStep(id="s1", action="play", timeout=5.0, on_fail="continue"),
            FlowStep(id="s2", action="stop", timeout=5.0),
        ]
        flow = FlowDef(name="test", steps=steps)
        result = asyncio.run(FlowRunner(uc).run(flow))
        assert result.total == 2
        assert result.steps[0].status == StepStatus.FAILED
        assert result.steps[1].status == StepStatus.PASSED

    def test_unknown_action(self):
        uc = self._make_uc()
        flow = self._make_flow([{"id": "s1", "action": "invalid_xyz"}])
        result = asyncio.run(FlowRunner(uc).run(flow))
        assert result.steps[0].status == StepStatus.FAILED
        assert "未知" in result.steps[0].error
