from __future__ import annotations

import argparse
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}

HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+(.+?)\s*$")
NUMBER_RE = re.compile(r"^\d+$")
HEADER_WORDS = {"编号", "名称", "具体逻辑"}
BRANCH_PREFIXES = ("如果", "若", "当", "达到")
BRANCH_SUFFIXES = ("时", "后", "前", "过程中")
RULE_PREFIXES = ("点击", "显示", "隐藏", "按钮", "界面", "默认", "开启", "关闭", "弹出", "提示")


@dataclass
class Fragment:
    id: str
    source: str
    source_path: list[str]
    paragraph_range: list[int]
    text: str
    structure_type: str
    previous_fragment_id: str | None = None
    next_fragment_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data = {
            "id": self.id,
            "source": self.source,
            "source_path": self.source_path,
            "paragraph_range": self.paragraph_range,
            "text": self.text,
            "structure_type": self.structure_type,
        }
        if self.previous_fragment_id:
            data["previous_fragment_id"] = self.previous_fragment_id
        if self.next_fragment_id:
            data["next_fragment_id"] = self.next_fragment_id
        return data


def paragraph_text(element: ET.Element) -> str:
    parts: list[str] = []
    for node in element.iter():
        if node.tag == f"{{{NS['w']}}}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{{{NS['w']}}}tab":
            parts.append("\t")
        elif node.tag == f"{{{NS['w']}}}br":
            parts.append("\n")
    return "".join(parts).strip()


def iter_docx_blocks(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml")
    root = ET.fromstring(xml)
    body = root.find("w:body", NS)
    if body is None:
        return []
    blocks: list[str] = []
    for child in body:
        if child.tag == f"{{{NS['w']}}}p":
            text = paragraph_text(child)
            if text:
                blocks.append(text)
        elif child.tag == f"{{{NS['w']}}}tbl":
            for row in child.findall("w:tr", NS):
                cells: list[str] = []
                for cell in row.findall("w:tc", NS):
                    cell_parts = [
                        paragraph_text(p)
                        for p in cell.findall(".//w:p", NS)
                        if paragraph_text(p)
                    ]
                    cells.append("\n".join(cell_parts).strip())
                non_empty = [cell for cell in cells if cell]
                for cell in non_empty:
                    blocks.extend(line.strip() for line in cell.splitlines() if line.strip())
    return blocks


def load_source_lines(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return iter_docx_blocks(path)
    if suffix in {".txt", ".md"}:
        return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("paras"), list):
            return [str(item).strip() for item in data["paras"] if str(item).strip()]
    raise ValueError(f"不支持的输入文件类型：{path.suffix}")


def split_title_text(line: str) -> tuple[str, str] | None:
    for sep in ("：", ":"):
        if sep in line:
            title, text = line.split(sep, 1)
            title = title.strip()
            text = text.strip()
            if title and text:
                return title, text
    return None


def is_branch_line(line: str) -> bool:
    if len(line) > 28:
        return False
    if any(mark in line for mark in "：:。，；"):
        return False
    return line.startswith(BRANCH_PREFIXES) or line.endswith(BRANCH_SUFFIXES)


def is_short_topic(line: str) -> bool:
    if line.startswith(RULE_PREFIXES):
        return False
    if len(line) > 18:
        return False
    if any(mark in line for mark in "：:。，；（）()【】"):
        return False
    return True


def update_heading_path(line: str, headings: list[str]) -> list[str] | None:
    match = HEADING_RE.match(line)
    if not match:
        return None
    number = match.group(1)
    title = match.group(2).strip()
    level = number.count(".") + 1
    entry = f"{number}. {title}"
    next_headings = headings[: max(level - 1, 0)]
    next_headings.append(entry)
    return next_headings


def find_table_rows(lines: list[str], start: int) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    i = start
    while i < len(lines):
        line = lines[i].strip()
        if update_heading_path(line, []):
            break
        if line in HEADER_WORDS:
            i += 1
            continue
        if NUMBER_RE.match(line) and i + 1 < len(lines):
            name = lines[i + 1].strip()
            if not name or NUMBER_RE.match(name) or name in HEADER_WORDS:
                i += 1
                continue
            logic_start = i + 2
            j = logic_start
            while j < len(lines):
                next_line = lines[j].strip()
                if update_heading_path(next_line, []):
                    break
                if NUMBER_RE.match(next_line) and j + 1 < len(lines):
                    break
                j += 1
            rows.append(
                {
                    "number": line,
                    "name": name,
                    "start_paragraph": i,
                    "end_paragraph": j - 1,
                    "logic": [
                        {"paragraph": k, "text": lines[k].strip()}
                        for k in range(logic_start, j)
                        if lines[k].strip() and lines[k].strip() not in HEADER_WORDS
                    ],
                }
            )
            i = j
            continue
        i += 1
    return rows, i


def classify_line(line: str) -> str:
    if split_title_text(line):
        return "key_value_rule"
    if is_branch_line(line):
        return "branch"
    if is_short_topic(line):
        return "topic"
    return "direct_rule"


def add_fragment(
    fragments: list[Fragment],
    source: str,
    source_path: list[str],
    paragraph: int,
    text: str,
    structure_type: str,
) -> None:
    fragment_id = f"sf-{len(fragments) + 1:04d}"
    fragments.append(
        Fragment(
            id=fragment_id,
            source=source,
            source_path=source_path,
            paragraph_range=[paragraph, paragraph],
            text=text,
            structure_type=structure_type,
        )
    )


def fragments_from_rows(rows: list[dict[str, Any]], base_path: list[str], source: str, fragments: list[Fragment]) -> None:
    for row in rows:
        row_path = base_path + [f"{row['number']}. {row['name']}"]
        current_branch: str | None = None
        current_topic: str | None = None
        for entry in row["logic"]:
            paragraph = int(entry["paragraph"])
            line = str(entry["text"]).strip()
            title_text = split_title_text(line)
            if title_text:
                title, text = title_text
                path = row_path + ([current_branch] if current_branch else []) + [title]
                add_fragment(fragments, source, path, paragraph, text, "key_value_rule")
                current_topic = title
                continue
            if is_branch_line(line):
                add_fragment(fragments, source, row_path + [line], paragraph, line, "branch")
                current_branch = line
                current_topic = None
                continue
            if is_short_topic(line):
                path = row_path + ([current_branch] if current_branch else []) + [line]
                add_fragment(fragments, source, path, paragraph, line, "topic")
                current_topic = line
                continue
            path = row_path
            structure_type = "direct_rule"
            if current_branch:
                path = path + [current_branch]
                structure_type = "branch_child_rule"
            if current_topic:
                path = path + [current_topic]
                structure_type = "child_rule" if structure_type == "direct_rule" else "branch_child_rule"
            add_fragment(fragments, source, path, paragraph, line, structure_type)


def extract_fragments(path: Path) -> tuple[list[Fragment], list[dict[str, Any]]]:
    source = str(path)
    lines = load_source_lines(path)
    fragments: list[Fragment] = []
    rows: list[dict[str, Any]] = []
    headings: list[str] = []
    document_title = lines[0].strip() if lines else path.stem
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        next_headings = update_heading_path(line, headings)
        if next_headings:
            headings = next_headings
            i += 1
            continue
        if line in HEADER_WORDS:
            table_rows, next_i = find_table_rows(lines, i)
            rows.extend({"section_path": [document_title] + headings, **row} for row in table_rows)
            fragments_from_rows(table_rows, [document_title] + headings, source, fragments)
            i = next_i
            continue
        if line and line not in HEADER_WORDS:
            structure = classify_line(line)
            title_text = split_title_text(line)
            if title_text:
                title, text = title_text
                add_fragment(fragments, source, [document_title] + headings + [title], i, text, structure)
            else:
                add_fragment(fragments, source, [document_title] + headings, i, line, structure)
        i += 1

    for index, fragment in enumerate(fragments):
        if index > 0:
            fragment.previous_fragment_id = fragments[index - 1].id
        if index + 1 < len(fragments):
            fragment.next_fragment_id = fragments[index + 1].id
    return fragments, rows


def is_requirement_fragment(fragment: Fragment) -> bool:
    if fragment.structure_type == "topic":
        return False
    if fragment.structure_type == "branch":
        return False
    if not fragment.text.strip():
        return False
    return True


def requirement_points(fragments: list[Fragment]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    points: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []
    for fragment in fragments:
        if not is_requirement_fragment(fragment):
            ignored.append(
                {
                    "source_fragment_id": fragment.id,
                    "reason": "结构节点，不单独作为需求点",
                    "text": fragment.text,
                }
            )
            continue
        points.append(
            {
                "id": f"rp-{len(points) + 1:04d}",
                "source": fragment.source,
                "source_fragment_ids": [fragment.id],
                "source_path": fragment.source_path,
                "paragraph_range": fragment.paragraph_range,
                "text": fragment.text,
                "structure_type": fragment.structure_type,
            }
        )
    return points, ignored


def write_outputs(source: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    fragments, rows = extract_fragments(source)
    points, ignored = requirement_points(fragments)
    (output_dir / "source_fragments.json").write_text(
        json.dumps(
            {
                "schema_version": "feature-plan.source-fragments.v1",
                "source": str(source),
                "fragments": [fragment.as_dict() for fragment in fragments],
                "tables": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (output_dir / "requirement_points.json").write_text(
        json.dumps(
            {
                "schema_version": "feature-plan.requirement-points.v1",
                "extracted_by": "feature_plan_tools.extract_requirements",
                "points": points,
                "ignored_fragments": ignored,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract source fragments and requirement points for feature-plan.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)
    write_outputs(args.source, args.output_dir)
    print(args.output_dir / "requirement_points.json")
    print(args.output_dir / "source_fragments.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
