import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.expertise import discover_local_skills, inspect_github_skill_source, read_local_skill_resource, select_skills
from fiola.execution import discover_toolkit
from fiola.orchestration.registry import get_agent
from fiola.quality import assess_execution


class ExpertiseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_catalog_discovers_metadata_hashes_and_resources_without_loading_body(self):
        rows = discover_local_skills(self.root)
        self.assertEqual(len(rows), 30)
        self.assertTrue(all(row["revision"] and row["description"] for row in rows))
        self.assertTrue((self.root / ".fiola" / "cache" / "skills-index.json").is_file())
        self.assertTrue(all("instructions" not in row for row in rows))

    def test_selection_is_task_specific_and_keeps_expensive_domains_if_needed(self):
        agent = get_agent("fiola_backend_architect")
        plan = select_skills("Add database endpoint and test with pytest", agent.skills, "small", "backend")
        selected = {row["id"] for row in plan["selected"]}
        self.assertIn("database-architecture", selected)
        self.assertIn("testing-qa", selected)
        self.assertFalse(selected & {"professional-ui-design", "ux-design", "design-system"})
        self.assertGreater(len(plan["selected"]), 1)

    def test_reviewer_role_affinity_does_not_load_security_and_testing_without_relevance(self):
        agent=get_agent("fiola_independent_reviewer")
        plan=select_skills("Read pyproject.toml and analyze context module responsibilities",agent.skills,"small","audit")
        selected={row["id"] for row in plan["selected"]}
        self.assertIn("existing-project-analysis",selected)
        self.assertNotIn("security-audit",selected)
        self.assertNotIn("testing-qa",selected)

    def test_negative_test_instruction_does_not_trigger_testing_skill(self):
        agent=get_agent("fiola_independent_reviewer")
        plan=select_skills("Analyze the project structure. Do not run project tests.",agent.skills,"small","audit")
        self.assertNotIn("testing",plan["task_tags"])
        self.assertNotIn("testing-qa",{row["id"] for row in plan["selected"]})

    def test_external_github_inspection_is_bounded_non_installing_and_never_executes_script(self):
        class FakeResponse:
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def read(self, size=-1): return self.payload[:size]
        payloads = [
            json.dumps({"default_branch":"main","full_name":"example/skills","pushed_at":"2026-12-10T00:00:00Z","license":{"spdx_id":"MIT"}}).encode(),
            json.dumps({"sha":"abc123","tree":[{"type":"blob","path":"skills/test-driven-development/SKILL.md"},{"type":"blob","path":"skills/test-driven-development/scripts/check.py"},{"type":"blob","path":"skills/test-driven-development/LICENSE"},{"type":"blob","path":"skills/test-driven-development/references/checks.md"}]}).encode(),
            b"---\nname: test-driven-development\ndescription: Test-driven development. Use when testing.\nlicense: MIT\n---\nWrite test first. See [checks](references/checks.md).",
            b"print('inspection only')",
            b"MIT License",
        ]
        with patch("fiola.expertise.urllib.request.urlopen", side_effect=[FakeResponse(x) for x in payloads]) as fetch:
            result = inspect_github_skill_source("https://github.com/example/skills", "testing", self.root, 3)
        self.assertEqual(result["status"], "DISCOVERED")
        self.assertFalse(result["install_performed"])
        self.assertFalse(result["scripts_executed"])
        self.assertFalse(result["candidates"][0]["script_review"][0]["executed"])
        self.assertEqual(fetch.call_count, 5)
        self.assertEqual(result["candidates"][0]["references"], ["skills/test-driven-development/references/checks.md"])
        with self.assertRaises(ValueError):
            inspect_github_skill_source("https://evil.example/example/skills", "testing")

    def test_toolkit_only_discovers_checks_and_does_not_run_scripts(self):
        (self.root / "tests").mkdir()
        (self.root / "pyproject.toml").write_text("[project]\nname='fixture'\n", encoding="utf-8")
        (self.root / "package.json").write_text(json.dumps({"scripts":{"test":"echo token=example-secret-value"}}),encoding="utf-8")
        toolkit = discover_toolkit(self.root)
        self.assertIn("Python AST import/symbol extraction", toolkit["deterministic_capabilities"])
        self.assertTrue(all(row["executed"] is False for row in toolkit["candidate_checks"]))
        self.assertEqual(toolkit["external_skill_scripts_executed"], False)
        self.assertNotIn("example-secret-value",json.dumps(toolkit))

    def test_local_skill_resource_is_loaded_only_on_request_and_never_executed(self):
        skill_root = self.root / "skills"
        skill = skill_root / "sample-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: sample-skill\ndescription: sample\n---\nInstructions", encoding="utf-8")
        (skill / "references").mkdir()
        (skill / "references" / "note.md").write_text("Reference detail.", encoding="utf-8")
        (skill / "references" / "helper.py").write_text("print('not run')", encoding="utf-8")
        with patch("fiola.expertise._skill_root", return_value=skill_root):
            result = read_local_skill_resource("sample-skill", "references/note.md")
            script = read_local_skill_resource("sample-skill", "references/helper.py")
            with self.assertRaises(ValueError): read_local_skill_resource("sample-skill", "../outside.txt")
        self.assertEqual(result["content"], "Reference detail.")
        self.assertEqual(result["resource_kind"], "reference")
        self.assertEqual(script["resource_kind"], "script_source_inspection_only")
        self.assertFalse(script["executed"])

    def test_quality_assessor_marks_agent_only_test_claim_unverified(self):
        report = assess_execution({"status":"completed","output":"All tests passed.","execution_log":{"exit_code":0},"provider_events":[]})
        self.assertEqual(report["tests"], "CLAIM_UNVERIFIED")
        self.assertEqual(report["functional_correctness"], "NOT_AUTOMATICALLY_VERIFIED")

    def test_quality_assessor_does_not_count_powershell_test_path_as_test_runner(self):
        report=assess_execution({"status":"completed","output":"Read the files.","execution_log":{"exit_code":0},
            "provider_events":[{"type":"command_execution","command":"Test-Path README.md","exit_code":0}]})
        self.assertEqual(report["tests"],"NOT_OBSERVED")
        report=assess_execution({"status":"completed","output":"Tests passed.","execution_log":{"exit_code":0},
            "provider_events":[{"type":"command_execution","command":"python -m pytest -q","exit_code":0}]})
        self.assertEqual(report["tests"],"PASS")

