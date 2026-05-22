"""Split requirement IR into meaningful feature blocks."""

from __future__ import annotations

from plan_models import FeatureBlock, RequirementIR


class BlockSplitter:
    """Split requirements by real sub-features instead of generic buckets."""

    META_SECTION_CATEGORIES = {"design-goal", "overview", "impact", "qa", "meta"}
    META_SECTION_KEYWORDS = {
        "设计目的",
        "设计目标",
        "核心需求",
        "功能简介",
        "功能概述",
        "功能脑图",
        "关联影响",
        "修改记录",
        "文档信息",
        "核心功能",
    }

    META_REQUIREMENTS = {
        "岗位",
        "名称",
        "备注",
        "作者",
        "文档作者",
        "修改者",
        "修改日期",
        "版本",
        "编号",
    }

    def split(self, ir: RequirementIR) -> list[FeatureBlock]:
        blocks = self._split_from_sections(ir) if ir.sections else []
        if blocks:
            self._link_dependencies(blocks)
            return blocks
        return self._fallback_block(ir)

    def _split_from_sections(self, ir: RequirementIR) -> list[FeatureBlock]:
        atomic_map = {item.req_id: item for item in ir.atomic_requirements}
        blocks: list[FeatureBlock] = []

        for section in ir.sections:
            title = (section.get("title") or "").strip()
            refs = [item for item in section.get("requirement_refs", []) if item in atomic_map]
            if not refs or self._is_meta_section(section):
                continue

            scope = [
                atomic_map[ref].text
                for ref in refs
                if not self._is_meta_requirement(atomic_map[ref].text)
            ]
            if len(scope) < 2:
                continue

            blocks.append(
                FeatureBlock(
                    block_id=f"feature-{len(blocks) + 1:03d}",
                    name=self._normalize_block_name(title),
                    goal=scope[0],
                    summary=self._summary(scope),
                    scope=scope,
                    out_of_scope=["不要扩展到需求文档未明确提出的兄弟能力。"],
                    requirement_refs=refs,
                    source_node_ids=list(section.get("node_ids", [])),
                    section_titles=[title] if title else [],
                    affected_existing_behavior=[],
                    user_visible=section.get("category") != "config",
                )
            )

        return blocks

    def _fallback_block(self, ir: RequirementIR) -> list[FeatureBlock]:
        scope = [item.text for item in ir.atomic_requirements if not self._is_meta_requirement(item.text)]
        if not scope:
            scope = [ir.raw_text[:200] or ir.metadata.get("title", "核心需求")]
        return [
            FeatureBlock(
                block_id="feature-001",
                name=ir.metadata.get("title") or "核心需求",
                goal=scope[0],
                summary=self._summary(scope),
                scope=scope,
                out_of_scope=["不要超出当前需求文档边界。"],
                requirement_refs=[item.req_id for item in ir.atomic_requirements],
                source_node_ids=[node.node_id for node in ir.outline_nodes[:12]],
            )
        ]

    def _is_meta_section(self, section: dict) -> bool:
        title = (section.get("title") or "").strip()
        category = section.get("category", "")
        if category in self.META_SECTION_CATEGORIES:
            return True
        return any(keyword in title for keyword in self.META_SECTION_KEYWORDS)

    def _is_meta_requirement(self, text: str) -> bool:
        value = text.strip()
        if not value:
            return True
        if value in self.META_REQUIREMENTS:
            return True
        return any(keyword in value for keyword in self.META_SECTION_KEYWORDS)

    def _normalize_block_name(self, title: str) -> str:
        value = title.strip()
        for suffix in ("逻辑", "内容", "方案", "设计", "规则"):
            if value.endswith(suffix) and len(value) > len(suffix) + 1:
                value = value[: -len(suffix)].strip()
        return value or "功能块"

    def _summary(self, scope: list[str]) -> str:
        return "；".join(scope[:4])[:240]

    def _link_dependencies(self, blocks: list[FeatureBlock]) -> None:
        previous_id = ""
        for block in blocks:
            if previous_id and previous_id not in block.dependencies:
                block.dependencies.append(previous_id)
            previous_id = block.block_id
