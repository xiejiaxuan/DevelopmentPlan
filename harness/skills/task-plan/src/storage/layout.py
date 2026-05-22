"""Output layout helpers."""

from __future__ import annotations

import re
from pathlib import Path

from plan_models import Plan


class OutputLayout:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir

    def build_requirement_dir(self, plan: Plan) -> Path:
        if plan.requirement_input and plan.requirement_input.ticket:
            return self.base_dir / plan.requirement_input.ticket.replace("#", "")
        title = plan.requirement_input.title if plan.requirement_input else plan.objective
        slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "-", title).strip("-")
        if len(slug) > 96:
            slug = slug[:96].rstrip("-_")
        return self.base_dir / (slug or "task-plan")
