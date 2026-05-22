"""HTML rendering facade for task-plan."""

from __future__ import annotations

from plan_writer import PlanWriter


class HTMLWriter:
    def render(self, plan) -> str:
        return PlanWriter()._build_html(plan)
