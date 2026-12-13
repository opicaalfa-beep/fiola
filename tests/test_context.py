import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.context import build_project_context, classify_project, fit_context_packet, prepare_task_context, resolve_context_budgets
from fiola.orchestration.engine import select_agents, _report_excerpt
from fiola.orchestration.registry import get_agent
from fiola.orchestration.runtime import _build_prompt, _provider_usage
from fiola.expertise import select_skills


class ProjectContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "pyproject.toml").write_text('[project]\nname="sample"\ndependencies=[]\n', encoding="utf-8")
        (self.root / "src" / "billing").mkdir(parents=True)
        (self.root / "src" / "billing" / "service.py").write_text("def charge():\n    return True\n", encoding="utf-8")
        (self.root / "src" / "users").mkdir(parents=True)
        (self.root / "src" / "users" / "api.py").write_text("def list_users():\n    return []\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_scale_uses_architecture_signals_not_file_count(self):
        profile = classify_project(domain_count=2, integration_count=0, dependency_count=0, deployment_count=0)
        self.assertEqual(profile["scale"], "small")
        self.assertEqual(classify_project(domain_count=0, integration_count=0, dependency_count=0,
                                          deployment_count=0, component_count=8)["scale"], "medium")
        self.assertEqual(classify_project(domain_count=0, integration_count=0, dependency_count=0,
                                          deployment_count=0, component_count=5)["scale"], "small")
        self.assertEqual(classify_project(domain_count=8, integration_count=3, dependency_count=20,
                                          deployment_count=2)["scale"], "enterprise")
        task_profile = build_project_context(self.root, "Plan a microservice migration")
        self.assertNotIn("microservice", task_profile["functional_domains"])

    def test_project_inventory_omits_secret_files_but_keeps_safe_env_examples(self):
        from fiola.core import walk_files
        for name in (".env", ".env.local", "credentials.json", "secrets.json", "service.key", ".env.example", "main.py"):
            (self.root/name).write_text("fixture",encoding="utf-8")
        visible={path.name for path in walk_files(self.root)}
        self.assertNotIn(".env",visible); self.assertNotIn(".env.local",visible)
        self.assertNotIn("credentials.json",visible); self.assertNotIn("secrets.json",visible)
        self.assertNotIn("service.key",visible); self.assertIn(".env.example",visible); self.assertIn("main.py",visible)

    def test_project_classification_uses_source_components_and_integrations(self):
        path=self.root/"src"/"billing"/"mcp_adapter.py"
        path.write_text("import mcp\ndef check_permissions():\n    return True\n",encoding="utf-8")
        context=build_project_context(self.root,"inspect billing module")
        self.assertGreater(context["source_module_count"],0)
        self.assertIn("mcp",context["external_integration_hints"])
        self.assertGreaterEqual(context["security_component_count"],1)

    def test_incremental_cache_selects_task_related_paths(self):
        first = build_project_context(self.root, "billing service", max_selected_files=4)
        self.assertIn("src/billing/service.py", first["selected_files"])
        self.assertIn("pyproject.toml", first["selected_files"])
        second = build_project_context(self.root, "billing service", max_selected_files=4)
        self.assertEqual(second["cache"]["files_hashed"], 0)
        self.assertEqual(second["cache"]["status"], "hit")

    def test_python_ast_dependencies_and_manifest_evidence_are_retained(self):
        package = self.root / "src" / "billing"
        (package / "service.py").write_text("def create_invoice():\n    return True\n", encoding="utf-8")
        (package / "api.py").write_text("from .service import create_invoice\n", encoding="utf-8")
        context = build_project_context(self.root, "invoice service", max_selected_files=3)
        self.assertIn("src/billing/service.py", context["selected_files"])
        self.assertIn("src/billing/api.py", context["selected_files"])
        rows = {row["path"]: row for row in context["selection_manifest"]}
        self.assertEqual(rows["src/billing/service.py"]["ast_status"], "parsed")
        self.assertEqual(len(rows["src/billing/api.py"]["sha256"]), 64)
        self.assertGreaterEqual(rows["src/billing/api.py"]["estimated_tokens_utf8_div4_not_actual"], 1)

    def test_dynamic_context_budgets_scale_up_for_larger_and_sensitive_work(self):
        small = resolve_context_budgets("small", "list files")
        medium = resolve_context_budgets("medium", "list files")
        enterprise = resolve_context_budgets("enterprise", "payment compliance review")
        self.assertGreater(medium["shared_context_token_budget_estimate"], small["shared_context_token_budget_estimate"])
        self.assertGreater(enterprise["agent_context_token_budget_estimate"], medium["agent_context_token_budget_estimate"])
        self.assertTrue(enterprise["sensitive_task"])

    def test_large_project_agent_selection_is_task_scoped_not_full_static_route(self):
        selected, _ = select_agents("Review payment API permissions and run regression tests", "backend", "enterprise")
        self.assertIn("fiola_backend_architect", selected)
        self.assertIn("fiola_security_reviewer", selected)
        self.assertIn("fiola_qa_engineer", selected)
        self.assertLess(len(selected), len(__import__("fiola.orchestration.engine", fromlist=["ROUTES"]).ROUTES["backend"]) + 1)

    def test_budget_trimming_removes_optional_context_and_reports_estimate(self):
        packet = {"project": {"selected_files": [f"src/file_{i}.py" for i in range(20)], "note": "x" * 100},
                  "project_memory": [{"content": "memory" * 100}], "policy": ["retain"]}
        trimmed, metrics = fit_context_packet(packet, 100)
        self.assertLess(len(trimmed["project"]["selected_files"]), 20)
        self.assertTrue(metrics["method"].endswith("estimate"))
        self.assertIn("policy", trimmed)

    def test_shared_task_budget_is_applied_before_team_dispatch(self):
        with patch("fiola.memory.search", return_value=[{"category": "project", "content": "memory " * 500,
                                                           "source": "test", "confidence": "confirmed"}]):
            packet = prepare_task_context(self.root, "review billing", context_token_budget=100)
        self.assertEqual(packet["shared_context_budget"]["budget_tokens"], 100)
        self.assertEqual(packet["project_memory"], [])

    def test_design_knowledge_is_injected_only_into_design_task_context(self):
        design_packet = prepare_task_context(self.root, "Design a responsive RTL dashboard", include_memory=False)
        implementation_packet = prepare_task_context(self.root, "Fix the SQL connection timeout", include_memory=False)
        self.assertIn("design_knowledge", design_packet)
        self.assertTrue(design_packet["design_knowledge"]["knowledge"])
        self.assertNotIn("design_knowledge", implementation_packet)

    def test_small_project_routing_scales_down_and_asks_for_qa_when_needed(self):
        selected, _ = select_agents("Implement a focused UI page", "feature", "small")
        self.assertEqual(selected, ["fiola_frontend_architect"])
        selected, _ = select_agents("Test the backend API", "feature", "small")
        self.assertIn("fiola_qa_engineer", selected)

    def test_report_excerpt_is_bounded_and_directs_to_raw_result(self):
        excerpt = _report_excerpt("finding detail " + "x" * 1000, limit=100)
        self.assertLessEqual(len(excerpt), 200)
        self.assertIn("truncated", excerpt)

    def test_prompt_keeps_task_and_marks_estimates_as_non_provider_usage(self):
        packet = {"project": {"selected_files": ["src/billing/service.py"], "project_scale": "small"},
                  "project_memory": [], "global_preferences": [], "reusable_research": [], "policy": ["keep focused"]}
        prompt, metrics = _build_prompt(get_agent("fiola_independent_reviewer"), "retain this exact task", self.root,
                                        context_packet=packet, agent_context_token_budget=100)
        self.assertIn("retain this exact task", prompt)
        self.assertEqual(metrics["actual_provider_tokens"], None)
        self.assertIn("estimated_prompt_tokens", metrics)

    def test_explicit_empty_skill_set_is_a_real_baseline_not_a_silent_fallback(self):
        packet = {"project": {"selected_files": [], "project_scale": "small"}, "project_memory": [],
                  "global_preferences": [], "reusable_research": [], "policy": []}
        _, metrics = _build_prompt(get_agent("fiola_independent_reviewer"), "Review this module", self.root,
                                   context_packet=packet, selected_skill_ids=[])
        self.assertEqual(metrics["context_manifest"]["skills_loaded"], [])

    def test_provider_usage_requires_explicit_json_usage_counters(self):
        self.assertIsNone(_provider_usage('agent output without counters'))
        usage = _provider_usage('{"type":"turn.completed","usage":{"input_tokens":12,"output_tokens":4}}')
        self.assertEqual(usage["input_tokens"], 12)
        self.assertTrue(usage["provider_reported"])
        detailed = _provider_usage('{"type":"turn.completed","usage":{"input_tokens":12,"cached_input_tokens":7,"output_tokens":4,"cost_usd":0.25}}')
        self.assertEqual(detailed["cached_input_tokens"], 7)
        self.assertEqual(detailed["cost_usd"], 0.25)

    def test_skill_selection_loads_backend_and_testing_but_not_design(self):
        agent = get_agent("fiola_backend_architect")
        plan = select_skills("Add a database endpoint and test it with pytest", agent.skills, "small", "backend")
        selected = {row["id"] for row in plan["selected"]}
        self.assertIn("database-architecture", selected)
        self.assertIn("testing-qa", selected)
        self.assertFalse(selected & {"professional-ui-design", "ux-design", "design-system"})
        self.assertTrue(all("instructions" in row for row in plan["selected"]))

