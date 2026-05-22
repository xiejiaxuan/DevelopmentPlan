"""Cloud document parsers used by task-plan input extraction."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


LARK_URL_RE = re.compile(
    r"^https?://(?:[^/]+\.)?(?:feishu|larksuite)\.(?:cn|com)/(?:wiki|docx|docs)/",
    re.IGNORECASE,
)


class CloudDocumentError(RuntimeError):
    """Raised when a cloud document cannot be fetched or parsed."""


@dataclass
class CloudDocumentContent:
    reference: str
    title: str
    raw_text: str
    document_format: str


def infer_cloud_document_format(reference: str) -> str | None:
    """Infer a stable document format string from a cloud document URL."""

    if not reference or not LARK_URL_RE.match(reference):
        return None
    lowered = reference.lower()
    if "/wiki/" in lowered:
        return "lark-wiki-markdown"
    if "/docx/" in lowered:
        return "lark-doc-markdown"
    if "/docs/" in lowered:
        return "lark-docs-markdown"
    return "cloud-document"


class CloudDocumentParser:
    """Fetch cloud-hosted requirement documents through local CLIs."""

    ADMIN_FIELDS = {
        "岗位",
        "名称",
        "完工日期",
        "撰写策划",
        "前端负责人",
        "后端负责人",
        "修改者",
        "修改日期",
        "修改内容",
        "备注",
        "文档作者",
        "作者",
    }

    def can_handle(self, reference: str) -> bool:
        return bool(infer_cloud_document_format(reference))

    def fetch(self, reference: str) -> CloudDocumentContent:
        if not self.can_handle(reference):
            raise CloudDocumentError(f"Unsupported cloud document reference: {reference}")
        return self._fetch_lark(reference)

    def _fetch_lark(self, reference: str) -> CloudDocumentContent:
        command = self._resolve_lark_command()
        process = subprocess.run(
            command + ["docs", "+fetch", "--doc", reference, "--format", "json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if process.returncode != 0:
            details = process.stderr.strip() or process.stdout.strip() or "unknown error"
            raise CloudDocumentError(f"lark-cli fetch failed: {details}")

        payload = self._parse_json_payload(process.stdout)
        if not payload.get("ok"):
            message = payload.get("message") or payload.get("error") or "unknown error"
            raise CloudDocumentError(f"lark-cli returned failure: {message}")

        data = payload.get("data", {})
        raw_text = self._normalize_lark_markdown(str(data.get("markdown") or ""))
        if not raw_text:
            raise CloudDocumentError("lark-cli returned an empty markdown payload")

        title = str(data.get("title") or "").strip()
        return CloudDocumentContent(
            reference=reference,
            title=title,
            raw_text=raw_text,
            document_format=infer_cloud_document_format(reference) or "cloud-document",
        )

    def _normalize_lark_markdown(self, markdown: str) -> str:
        content = markdown.replace("\r\n", "\n")
        replacements = [
            (r"<image\b[^>]*/>", ""),
            (r"<sheet\b[^>]*/>", ""),
            (r"</?lark-table\b[^>]*>", "\n"),
            (r"</?lark-tr\b[^>]*>", "\n"),
            (r"</?lark-td\b[^>]*>", "\n"),
            (r"</?text\b[^>]*>", ""),
            (r"\{align=\"[^\"]*\"\}", ""),
        ]
        for pattern, replacement in replacements:
            content = re.sub(pattern, replacement, content, flags=re.IGNORECASE)

        filtered_lines: list[str] = []
        seen_heading = False
        for line in content.splitlines():
            clean = line.strip()
            if not clean:
                filtered_lines.append("")
                continue

            normalized = clean.replace("**", "").strip()
            if normalized in self.ADMIN_FIELDS:
                continue
            if re.match(r"^https?://", normalized, re.IGNORECASE):
                continue
            if normalized.startswith("#"):
                seen_heading = True
            if not seen_heading and normalized in self.ADMIN_FIELDS:
                continue
            filtered_lines.append(clean)

        content = "\n".join(filtered_lines)
        content = re.sub(r"\n{3,}", "\n\n", content)
        return content.strip()

    def _resolve_lark_command(self) -> list[str]:
        explicit_script = os.getenv("LARK_CLI_NODE_SCRIPT")
        if explicit_script and Path(explicit_script).exists():
            return ["node", explicit_script]

        appdata = os.getenv("APPDATA", "")
        bundled_script = (
            Path(appdata) / "npm" / "node_modules" / "@larksuite" / "cli" / "scripts" / "run.js"
        )
        if bundled_script.exists():
            return ["node", str(bundled_script)]

        explicit_executable = os.getenv("LARK_CLI_EXECUTABLE")
        if explicit_executable:
            return [explicit_executable]

        raise CloudDocumentError(
            "lark-cli not found. Configure LARK_CLI_NODE_SCRIPT or install @larksuite/cli under %APPDATA%\\npm."
        )

    def _parse_json_payload(self, stdout: str) -> dict:
        content = stdout.strip()
        if not content:
            raise CloudDocumentError("lark-cli returned empty output")
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"(\{[\s\S]*\})\s*$", content)
            if not match:
                raise CloudDocumentError("Unable to parse lark-cli JSON output") from None
            return json.loads(match.group(1))
