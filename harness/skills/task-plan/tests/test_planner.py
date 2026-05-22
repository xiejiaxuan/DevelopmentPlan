"""Planner core tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_dir)))

sys.path.insert(0, os.path.join(project_root, "skills", "task-plan", "src"))
sys.path.insert(0, os.path.join(project_root, "tools"))
sys.path.insert(0, os.path.join(project_root, "skills", "task-manager", "src"))

from planner import Planner
from planning.llm_pipeline import AgentILRequiredError
from sample_agent_outputs import build_agent_outputs


class TestRequirementInput:
    def setup_method(self):
        self.planner = Planner(project_path=project_root)

    def test_build_agent_context_exposes_agent_only_il(self):
        context = self.planner.build_agent_context("Implement feature optimization")
        assert context["schema_version"] == "task-plan.agent-context.v4"
        assert "write-json" in context["workflow"]["script_steps"]
        assert context["workflow"]["il_input_output"] == "il-input.json"
        assert "requirement_ir" not in context
        assert context["requirement_input"]["raw_requirement"] is None
        assert context["il_input"]["schema_version"] == "task-plan.il-input.v1"
        def contains_key(value, key):
            if isinstance(value, dict):
                return key in value or any(contains_key(item, key) for item in value.values())
            if isinstance(value, list):
                return any(contains_key(item, key) for item in value)
            return False

        assert not contains_key(context["il_input"], "raw_requirement")
        assert "raw_text" not in context["il_input"]["structured_requirement"]
        assert context["il_layer"]["mode"] == "facts-extraction-plus-main-synthesis"
        assert context["il_layer"]["subagent_contract"]["role"] == "il-facts-extract"
        assert context["il_layer"]["subagent_contract"]["execution_order"] == [
            "extract_requirement_facts",
        ]
        assert context["il_layer"]["subagent_contract"]["inputs"]["extract_requirement_facts"] == "il-input.json"
        assert any(
            "main session must not read requirement documents" in rule
            for rule in context["il_layer"]["subagent_contract"]["rules"]
        )
        assert any(
            "must not stop this IL sub-agent" in rule
            for rule in context["il_layer"]["subagent_contract"]["rules"]
        )
        assert [step["id"] for step in context["il_layer"]["steps"]] == [
            "extract_requirement_facts",
        ]
        assert context["il_layer"]["subagent_contract"]["outputs"]["extract_requirement_facts"] == (
            "requirement.facts.json"
        )
        assert context["il_layer"]["main_session_synthesis"]["writes"] == "synthesized.json"
        assert context["il_layer"]["main_session_synthesis"]["reads"] == ["requirement.facts.json"]
        assert context["il_layer"]["template_catalog"]
        assert context["il_layer"]["project_profile"]["schema_version"] == "task-plan.project-profile.v1"
        assert context["il_layer"]["project_profile"]["trace_policy"]["ai_inference_prefix"] == "[AI推测]"
        merged_step = context["il_layer"]["steps"][0]
        assert "selected_templates" in merged_step["output_schema"]["top_level_fields"]
        assert "diagnostics" not in merged_step["output_schema"]["top_level_fields"]
        assert "template_catalog" in merged_step["output_schema"]
        assert "cleanup" not in merged_step["output_schema"]["top_level_fields"]
        assert any("UTF-8 without BOM" in rule for rule in merged_step["rules"])
        step3 = context["il_layer"]["main_session_synthesis"]
        assert any("must not read docx" in rule for rule in step3["rules"])
        assert any("write-json" in rule for rule in step3["rules"])
        assert context["il_layer"]["main_session_materialize"]["execution"] == "script-only"
        assert any(
            "Do not start a sub-agent for materialize" in rule
            for rule in context["il_layer"]["main_session_materialize"]["rules"]
        )
        assert any(
            "lightweight delivery plan" in rule
            for rule in context["il_layer"]["project_profile"]["synthesis_rules"]
        )
        assert "project_conventions" in context["il_layer"]["project_profile"]
        assert any(
            "pending-review" in rule
            for rule in context["il_layer"]["project_profile"]["synthesis_rules"]
        )
        block_schema = step3["output_schema"]["top_level_fields"]["block_plan"][0]
        assert "detail_sections" in block_schema
        assert "file_changes" in block_schema
        detail_item_schema = block_schema["detail_sections"][0]["items"][0]
        assert "delivery note" in detail_item_schema["text"]
        code_file_schema = step3["output_schema"]["top_level_fields"]["code_file_plan"][0]
        assert "planned_functions" in code_file_schema
        config_schema = step3["output_schema"]["top_level_fields"]["recommended_configs"][0]
        assert "fields" in config_schema
        protocol_schema = step3["output_schema"]["top_level_fields"]["recommended_protocols"][0]
        assert "request_fields" in protocol_schema
        assert any("Keep the output lightweight" in rule for rule in step3["output_schema"]["constraints"])
        assert any("Recommended configs, protocols" in rule for rule in step3["output_schema"]["constraints"])
        assert any("pending-review" in rule for rule in step3["output_schema"]["constraints"])
        assert any(
            "must not read the requirement document" in rule
            for rule in context["planner_rules"]
        )
        assert any(
            "must not cancel or ignore a running IL sub-agent" in rule
            for rule in context["planner_rules"]
        )
        assert any(
            "Step 2" in rule and "requirement_ir" in rule
            for rule in context["planner_rules"]
        )
        assert any("raw_requirement" in rule for rule in context["planner_rules"])
        assert any("IL JSON must stay marker-free" in rule for rule in context["planner_rules"])
        assert any("materialize are script-only" in rule for rule in context["planner_rules"])
        assert context["output_contract"]["materialize_method"] == "Planner.create_scope_plan_from_agent_outputs"
        assert context["output_contract"]["materialize_execution"] == "main-session-script-only"

    def test_default_output_root_is_project_output(self):
        assert self.planner.plan_writer.base_dir == Path(project_root) / "output"

    def test_create_scope_plan_requires_agent_il(self):
        try:
            self.planner.create_scope_plan("Implement ceremony feature")
            assert False, "expected AgentILRequiredError"
        except AgentILRequiredError as exc:
            assert "materialize" in str(exc)


class TestScopePlan:
    def setup_method(self):
        self.planner = Planner(project_path=project_root)
        self.cleanup, self.insights, self.synthesized = build_agent_outputs()

    def test_materialize_from_agent_outputs(self):
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry. Both players confirm before planning. The relationship becomes active after completion.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=self.synthesized,
        )

        assert plan.stage == "scope_planned"
        assert plan.blocks
        assert plan.document is not None
        assert plan.document.block_summaries
        assert plan.document.redpoint_cards
        assert plan.document.ui_plan
        assert plan.document.code_file_plan
        assert plan.document.protocol_recommendations
        assert plan.document.code_file_plan[0]["planned_functions"]
        assert plan.document.recommended_configs[0]["fields"]
        assert plan.document.protocol_recommendations[0].request_fields
        assert plan.blocks[0].file_changes[0].core_methods
        assert plan.document.project_profile["name"] == "game-client-default"
        assert plan.document.trace_report["missing_trace_count"] >= 0

    def test_html_renders_file_changes_as_uml_with_new_marker(self):
        synthesized = deepcopy(self.synthesized)
        synthesized["block_plan"][0]["file_changes"].append(
            {
                "path": "Assets/Lua/Ceremony/pending-review",
                "change_status": "pending-review",
                "responsibility": "新增仪式数据管理模块，维护关系状态并给界面提供查询入口。",
                "core_fields": ["relationshipState"],
                "core_field_details": {
                    "relationshipState": "当前关系生命周期状态。"
                },
                "core_methods": ["SyncCeremonyState", "RequestEngage"],
                "core_method_details": {
                    "SyncCeremonyState": "同步服务端关系状态。"
                },
                "dependencies": ["CeremonyEntryView.lua"],
                "requirement_refs": ["REQ-001"],
            }
        )
        synthesized["block_plan"][0]["file_changes"].append(
            {
                "path": "Assets/Lua/Social/ExistingEntry.lua",
                "change_status": "modify",
                "responsibility": "旧社交入口可能需要接入仪式入口，但暂未确认具体改动函数。",
                "core_fields": [],
                "core_methods": [],
                "dependencies": [],
                "requirement_refs": ["REQ-001"],
            }
        )
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=synthesized,
        )

        html = self.planner.plan_writer._build_html(plan)

        assert "uml-class" in html
        assert "新增 MarryDataMgr.lua" in html
        assert "修改 CeremonyEntryView.lua" in html
        assert "[新增]" not in html
        assert "+ relationshipState" in html
        assert "+ SyncCeremonyState()" in html
        assert "+ relationshipState 当前关系生命周期状态。" in html
        assert "+ RequestEngage() 婚礼定制请求" in html
        assert "变量 relationshipState" not in html
        assert "函数 SyncCeremonyState()" not in html
        assert "暂未确认具体变量或函数" in html
        assert "data-zoom-in" in html
        assert "pending-review 表示" not in html
        assert "Exact code landing points" not in html
        assert "具体代码落点仍需结合项目实际模块确认" in html

    def test_untraced_final_claims_are_reported_without_ai_guess_label(self):
        synthesized = dict(self.synthesized)
        synthesized["review_payload"] = dict(self.synthesized["review_payload"])
        synthesized["review_payload"]["structured_requirement"] = dict(
            self.synthesized["review_payload"]["structured_requirement"]
        )
        synthesized["review_payload"]["structured_requirement"]["explicit_requirements"] = [
            "This claim is not present in the requirement source."
        ]
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=synthesized,
        )

        assert plan.document is not None
        assert not plan.document.structured_requirement.explicit_requirements[0].startswith("[AI推测]")
        assert plan.document.trace_report["missing_trace_count"] > 0
        assert plan.document.trace_report["inferred_count"] == len(
            plan.document.structured_requirement.inferred_requirements
        ) + len(plan.document.structured_requirement.default_assumptions)

    def test_inferred_requirements_are_marked_ai_guess(self):
        synthesized = dict(self.synthesized)
        synthesized["review_payload"] = dict(self.synthesized["review_payload"])
        synthesized["review_payload"]["structured_requirement"] = dict(
            self.synthesized["review_payload"]["structured_requirement"]
        )
        synthesized["review_payload"]["structured_requirement"]["inferred_requirements"] = [
            "Variable may change when the missing branch completes."
        ]
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=synthesized,
        )

        assert plan.document is not None
        assert plan.document.structured_requirement.inferred_requirements[0].startswith("[AI推测]")

    def test_ai_guess_markers_are_normalized_in_review_payload(self):
        synthesized = deepcopy(self.synthesized)
        synthesized["review_payload"] = dict(self.synthesized["review_payload"])
        synthesized["review_payload"]["structured_requirement"] = dict(
            self.synthesized["review_payload"]["structured_requirement"]
        )
        synthesized["review_payload"]["structured_requirement"]["default_assumptions"] = [
            "pending-review: Need confirmation for the missing entry condition."
        ]
        synthesized["block_plan"][0]["detail_sections"] = [
            {
                "section_id": "risk",
                "title": "Risk",
                "section_type": "risk",
                "items": [{"text": "AI猜测: Extra compatibility branch may be needed.", "requirement_refs": []}],
            }
        ]
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=synthesized,
        )

        assert plan.document is not None
        assert plan.document.default_assumptions == [
            "[AI推测] Need confirmation for the missing entry condition."
        ]
        assert plan.document.block_summaries[0]["detail_sections"][0]["items"][0]["text"] == (
            "[AI推测] Extra compatibility branch may be needed."
        )

    def test_save_scope_plan_writes_ir_index_and_blocks(self):
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement login feature",
            title="Login Feature",
            raw_requirement="Players can open the login screen and complete login.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=self.synthesized,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            paths = self.planner.save_scope_plan(plan, output_dir=temp_dir)
            assert os.path.exists(paths["json_path"])
            assert os.path.exists(paths["index_json_path"])
            assert os.path.exists(paths["ir_path"])
            assert os.path.isdir(paths["blocks_dir"])
            html_text = Path(paths["html_path"]).read_text(encoding="utf-8")
            assert not Path(paths["html_path"]).read_bytes().startswith(b"\xef\xbb\xbf")
            assert not Path(paths["json_path"]).read_bytes().startswith(b"\xef\xbb\xbf")
            assert "??" not in html_text
            assert "追溯校验" not in html_text
            index_payload = json.loads(Path(paths["index_json_path"]).read_text(encoding="utf-8"))
            first_block = index_payload["artifacts"]["blocks"][0]
            assert os.path.exists(first_block["html"])
            assert os.path.exists(first_block["markdown"])
            block_html = Path(first_block["html"]).read_text(encoding="utf-8")
            assert "交付计划" in block_html
            assert "轻量交付计划" in html_text
            assert "图形化补充" not in html_text

    def test_block_detail_does_not_copy_unrelated_global_items(self):
        synthesized = json.loads(json.dumps(self.synthesized))
        synthesized["ui_plan"].append(
            {
                "name": "Unrelated Admin UI",
                "purpose": "Used by another block only.",
                "key_actions": ["Open admin panel"],
                "related_states": [],
                "entry_points": [],
                "related_blocks": ["feature-999"],
                "requirement_refs": ["REQ-999"],
            }
        )
        synthesized["recommended_configs"].append(
            {
                "name": "unrelated_admin_config",
                "purpose": "Config for another block.",
                "owner_blocks": ["feature-999"],
                "fields": [{"name": "adminOnly", "type": "bool", "purpose": "Other block flag"}],
                "requirement_refs": ["REQ-999"],
            }
        )
        synthesized["recommended_protocols"].append(
            {
                "name": "UnrelatedAdminSync",
                "purpose": "Protocol for another block.",
                "direction": "server_push",
                "trigger": "Admin changes.",
                "push_fields": [{"name": "adminOnly", "type": "bool", "purpose": "Other block flag"}],
                "handlers": ["AdminSyncHandler"],
                "error_states": [],
                "related_blocks": ["feature-999"],
                "requirement_refs": ["REQ-999"],
            }
        )
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=synthesized,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            paths = self.planner.save_scope_plan(plan, output_dir=temp_dir)
            index_payload = json.loads(Path(paths["index_json_path"]).read_text(encoding="utf-8"))
            first_block = index_payload["artifacts"]["blocks"][0]
            block_html = Path(first_block["html"]).read_text(encoding="utf-8")
            assert "Unrelated Admin UI" not in block_html
            assert "unrelated_admin_config" not in block_html
            assert "UnrelatedAdminSync" not in block_html

    def test_save_scope_plan_rejects_encoding_pollution(self):
        synthesized = dict(self.synthesized)
        synthesized["block_plan"] = [dict(item) for item in self.synthesized["block_plan"]]
        synthesized["block_plan"][0]["name"] = "????"
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement login feature",
            title="Login Feature",
            raw_requirement="Players can open the login screen and complete login.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=synthesized,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                self.planner.save_scope_plan(plan, output_dir=temp_dir)
                assert False, "expected encoding pollution guard to reject output"
            except ValueError as exc:
                assert "encoding pollution" in str(exc)

    def test_confirm_scope_plan_after_materialize(self):
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement ceremony feature",
            title="Ceremony Feature",
            raw_requirement="Eligible players can see the ceremony entry. Both players confirm before planning. The relationship becomes active after completion.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=self.synthesized,
        )
        decomposed = self.planner.decompose_scope_plan(plan, confirmed=True)
        assert decomposed.confirmed is True
        assert decomposed.subtasks


class TestCliArtifacts:
    def setup_method(self):
        self.planner = Planner(project_path=project_root)
        self.cleanup, self.insights, self.synthesized = build_agent_outputs()

    def test_render_roundtrip(self):
        plan = self.planner.create_scope_plan_from_agent_outputs(
            "Implement feature",
            title="Feature",
            raw_requirement="Eligible players can see the ceremony entry.",
            cleanup_output=self.cleanup,
            insights_output=self.insights,
            synthesized_output=self.synthesized,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            saved = self.planner.save_scope_plan(plan, output_dir=temp_dir)
            rendered = self.planner.render_plan(saved["json_path"], output_dir=os.path.join(temp_dir, "rendered"))
            assert os.path.exists(rendered["html_path"])
            index_payload = json.loads(Path(rendered["index_json_path"]).read_text(encoding="utf-8"))
            assert index_payload["artifacts"]["blocks"]

    def test_extract_writes_structured_il_input_without_raw_text(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            context_path = temp_path / "agent-context.json"
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [
                    sys.executable,
                    str(cli_path),
                    "extract",
                    "Implement feature",
                    "--raw-requirement",
                    "Eligible players can see the ceremony entry.",
                    "--output",
                    str(context_path),
                ],
                cwd=project_root,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            assert run.returncode == 0, run.stderr
            il_input_path = temp_path / "il-input.json"
            ir_path = temp_path / "requirement.ir.json"
            assert context_path.exists()
            assert il_input_path.exists()
            assert ir_path.exists()
            context = json.loads(context_path.read_text(encoding="utf-8"))
            il_input = json.loads(il_input_path.read_text(encoding="utf-8"))
            ir = json.loads(ir_path.read_text(encoding="utf-8"))
            assert context["requirement_input"]["raw_requirement"] is None
            assert "requirement_ir" not in context
            assert il_input["schema_version"] == "task-plan.il-input.v1"
            assert "raw_text" not in il_input["structured_requirement"]
            assert "raw_text" not in ir

            check = subprocess.run(
                [sys.executable, str(cli_path), "check-il", str(context_path), str(il_input_path)],
                cwd=project_root,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            assert check.returncode == 0, check.stdout + check.stderr

    def test_materialize_accepts_merged_il_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            il_path = temp_path / "requirement.il.json"
            synthesized_path = temp_path / "synthesized.json"
            output_dir = temp_path / "out"
            il_path.write_text(
                json.dumps({"cleanup": self.cleanup, "insights": self.insights}, ensure_ascii=False),
                encoding="utf-8",
            )
            synthesized_path.write_text(json.dumps(self.synthesized, ensure_ascii=False), encoding="utf-8")
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [
                    sys.executable,
                    str(cli_path),
                    "materialize",
                    "Implement feature",
                    "--raw-requirement",
                    "Eligible players can see the ceremony entry.",
                    "--il-json",
                    str(il_path),
                    "--synthesized-json",
                    str(synthesized_path),
                    "--output-dir",
                    str(output_dir),
                ],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert run.returncode == 0, run.stderr
            result = json.loads(run.stdout)
            assert Path(result["html_path"]).exists()
            assert Path(result["json_path"]).exists()

    def test_materialize_accepts_facts_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            facts_path = temp_path / "requirement.facts.json"
            synthesized_path = temp_path / "synthesized.json"
            output_dir = temp_path / "out"
            facts_path.write_text(
                json.dumps(
                    {
                        "schema_version": "task-plan.il.facts.v1",
                        "source_summary": {"title": "Ceremony Feature", "source_type": "document"},
                        "fact_index": {
                            "requirements": [
                                {
                                    "req_id": "REQ-001",
                                    "text": "Eligible players can see the ceremony entry.",
                                    "source_refs": ["REQ-001"],
                                }
                            ],
                            "states": [],
                            "variables": [],
                            "redpoints": [],
                            "legacy_touchpoints": [],
                            "ui_units": [],
                            "feature_units": [],
                            "protocols": [],
                            "configs": [],
                        },
                        "selected_templates": [
                            {
                                "template_id": "feature-001",
                                "template_type": "ui_flow",
                                "name": "Ceremony Entry",
                                "scope_refs": ["REQ-001"],
                                "required_file_roles": ["ui_view", "data_manager"],
                                "file_name_hints": ["UICeremonyEntryView.lua", "CeremonyDataMgr.lua"],
                                "risks": ["Entry visibility condition still needs project mapping."],
                                "questions": ["Confirm the exact social entry module."],
                                "acceptance_hints": ["Eligible players can open the entry."],
                            }
                        ],
                        "open_reference_gaps": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            synthesized_path.write_text(json.dumps(self.synthesized, ensure_ascii=False), encoding="utf-8")
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [
                    sys.executable,
                    str(cli_path),
                    "materialize",
                    "Implement feature",
                    "--raw-requirement",
                    "Eligible players can see the ceremony entry.",
                    "--facts-json",
                    str(facts_path),
                    "--synthesized-json",
                    str(synthesized_path),
                    "--output-dir",
                    str(output_dir),
                ],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert run.returncode == 0, run.stderr
            result = json.loads(run.stdout)
            assert Path(result["html_path"]).exists()
            assert Path(result["json_path"]).exists()

    def test_check_il_rejects_bom_and_encoding_pollution(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ok_path = Path(temp_dir) / "cleanup.json"
            ok_path.write_text(json.dumps({"ok": "中文"}, ensure_ascii=False), encoding="utf-8")
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            ok_run = subprocess.run(
                [sys.executable, str(cli_path), "check-il", str(ok_path)],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert ok_run.returncode == 0
            ok_result = json.loads(ok_run.stdout)
            assert ok_result["ok"] is True

            bom_path = Path(temp_dir) / "insights.json"
            bom_path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ok": True}).encode("utf-8"))
            polluted_path = Path(temp_dir) / "synthesized.json"
            polluted_path.write_text(json.dumps({"text": "????"}, ensure_ascii=False), encoding="utf-8")
            failed_run = subprocess.run(
                [sys.executable, str(cli_path), "check-il", str(bom_path), str(polluted_path)],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert failed_run.returncode == 2
            failed_result = json.loads(failed_run.stdout)
            assert failed_result["ok"] is False
            all_errors = [error for item in failed_result["results"] for error in item["errors"]]
            assert "utf8_bom" in all_errors
            assert "encoding_pollution" in all_errors

    def test_check_il_rejects_bad_merged_il_structure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            il_path = Path(temp_dir) / "requirement.il.json"
            il_path.write_text(
                json.dumps(
                    {
                        "cleanup": {
                            "noise_removed": ["metadata"],
                            "normalized_requirements": [{"req_id": "REQ-001", "raw_text": "Player can enter."}],
                        },
                        "insights": {"delivery_templates": []},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [sys.executable, str(cli_path), "check-il", str(il_path)],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert run.returncode == 2
            result = json.loads(run.stdout)
            errors = result["results"][0]["errors"]
            assert "schema_error:cleanup.noise_removed[0] must be object" in errors
            assert "schema_error:insights.delivery_templates must not be empty" in errors

    def test_check_il_rejects_facts_cleanup_and_ai_markers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            facts_path = Path(temp_dir) / "requirement.facts.json"
            facts_path.write_text(
                json.dumps(
                    {
                        "schema_version": "task-plan.il.facts.v1",
                        "source_summary": {},
                        "cleanup": {},
                        "fact_index": {
                            "requirements": [{"req_id": "REQ-001", "text": "Player can enter."}],
                        },
                        "selected_templates": [
                            {
                                "template_id": "feature-001",
                                "template_type": "ui_flow",
                                "name": "Entry",
                                "scope_refs": ["REQ-001"],
                                "required_file_roles": ["ui_view"],
                                "risks": ["[AI推测] Entry module needs confirmation."],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [sys.executable, str(cli_path), "check-il", str(facts_path)],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert run.returncode == 2
            result = json.loads(run.stdout)
            errors = result["results"][0]["errors"]
            assert "schema_error:cleanup is not allowed in facts IL" in errors
            assert "schema_error:facts IL must not contain AI/pending-review display markers" in errors

    def test_check_il_rejects_facts_diagnostics(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            facts_path = Path(temp_dir) / "requirement.facts.json"
            facts_path.write_text(
                json.dumps(
                    {
                        "schema_version": "task-plan.il.facts.v1",
                        "source_summary": {},
                        "diagnostics": {"unexpected": True},
                        "fact_index": {
                            "requirements": [{"req_id": "REQ-001", "text": "Player can enter."}],
                        },
                        "selected_templates": [
                            {
                                "template_id": "feature-001",
                                "template_type": "ui_flow",
                                "name": "Entry",
                                "scope_refs": ["REQ-001"],
                                "required_file_roles": ["ui_view"],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [sys.executable, str(cli_path), "check-il", str(facts_path)],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert run.returncode == 2
            result = json.loads(run.stdout)
            errors = result["results"][0]["errors"]
            assert "schema_error:diagnostics is not allowed in facts IL" in errors

    def test_write_json_normalizes_utf8_without_bom(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            source = temp_path / "input.json"
            output = temp_path / "output.json"
            source.write_bytes(b"\xef\xbb\xbf" + json.dumps({"text": "中文"}, ensure_ascii=False).encode("utf-8"))
            cli_path = Path(project_root) / "skills" / "task-plan" / "src" / "cli.py"
            run = subprocess.run(
                [
                    sys.executable,
                    str(cli_path),
                    "write-json",
                    "--input-json",
                    str(source),
                    "--output",
                    str(output),
                ],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )
            assert run.returncode == 0, run.stderr
            result = json.loads(run.stdout)
            assert result["ok"] is True
            assert not output.read_bytes().startswith(b"\xef\xbb\xbf")
            assert json.loads(output.read_text(encoding="utf-8")) == {"text": "中文"}
