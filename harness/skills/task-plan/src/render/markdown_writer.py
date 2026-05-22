"""Markdown rendering facade for task-plan."""

from __future__ import annotations


class MarkdownWriter:
    def render(self, plan) -> str:
        return plan.to_markdown()
