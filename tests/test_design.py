import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.design import (
    add_design_preference, build_creative_direction_brief, classify_design_request,
    design_catalog_summary, design_context_for_task, record_exercise_evaluation,
    retrieve_design_knowledge, run_design_taxonomy_benchmark, start_exercise,
    submit_exercise_text, validate_design_evaluation, validate_visual_critic_output,
)
from fiola.mcp_server import TOOLS, call_tool


class DesignIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_catalog_is_structured_and_covers_required_domains(self):
        catalog = design_catalog_summary()
        self.assertGreaterEqual(catalog["product_families"], 9)
        self.assertGreaterEqual(catalog["product_types"], 50)
        self.assertGreaterEqual(catalog["layouts"], 18)
        self.assertGreaterEqual(catalog["navigation_patterns"], 10)
        self.assertGreaterEqual(catalog["components"], 30)
        self.assertGreaterEqual(catalog["visual_styles"], 20)
        self.assertGreaterEqual(catalog["modules"], 8)
        self.assertGreaterEqual(catalog["exercises"], 18)
        self.assertEqual(catalog["image_assets_bundled"], 0)
        self.assertIn("no model-weight training", catalog["training_type"])

    def test_classification_keeps_axes_separate_and_unknown_style_unknown(self):
        result = classify_design_request("Restaurant operations SaaS admin dashboard using a sidebar and table layout")
        axes = result["axes"]
        self.assertIn("restaurant_operations", {row["id"] for row in axes["product_types"]})
        self.assertIn("dashboard", {row["id"] for row in axes["interface_types"]})
        self.assertIn("sidebar", {row["id"] for row in axes["layouts"]})
        self.assertEqual(axes["visual_styles"], [])
        self.assertIn("visual_style", result["taxonomy_axes"])

    def test_knowledge_and_creative_direction_are_evidence_aware(self):
        result = retrieve_design_knowledge("Arabic responsive dashboard accessibility and research", 8)
        ids = {row["id"] for row in result["knowledge"]}
        self.assertTrue({"accessibility", "localization_rtl", "responsive_design"} & ids)
        scaffold = build_creative_direction_brief("A CRM dashboard for field sales", 2)
        self.assertEqual(scaffold["status"], "SCAFFOLD_REQUIRES_DESIGN_DECISIONS")
        self.assertEqual(scaffold["user_evidence"]["facts"], [])
        self.assertEqual(scaffold["creative_direction"]["visual_style"], None)
        self.assertEqual(scaffold["creative_direction"]["alternatives_requested"], 2)

    def test_design_context_is_only_injected_for_design_tasks(self):
        self.assertIsNotNone(design_context_for_task("Design a responsive RTL dashboard"))
        self.assertIsNone(design_context_for_task("Fix an SQL connection timeout"))

    def test_creative_direction_does_not_mislabel_implementation_code_as_visual_inspiration(self):
        from fiola.visual_library import add_source, import_asset, initialize
        library = self.root / "visual-library"
        initialize(library, seed=False)
        add_source(library, {"id": "implementation-only", "name": "Implementation only",
                    "category": "implementation_reference", "url": "https://example.test/ui",
                    "source_license": "MIT", "rights_status": "verified", "status": "link_only"})
        css = self.root / "button.css"
        css.write_text(".button { display: inline-flex; }\n", encoding="utf-8")
        import_asset(library, css, {"source_id": "implementation-only", "title": "Button component CSS",
                    "description": "Button component implementation", "license": "MIT", "rights_status": "verified",
                    "attribution": "Example contributors", "evidence_url": "https://example.test/ui/license",
                    "permitted_uses": ["local_reference"], "tags": ["component:button"]})
        with patch.dict("os.environ", {"FIOLA_VISUAL_LIBRARY_DIR": str(library)}):
            direction = build_creative_direction_brief("Build a dashboard with a button")
        self.assertEqual(direction["rights_verified_visual_references"], [])

    def test_benchmark_is_isolated_and_explicitly_limited(self):
        result = run_design_taxonomy_benchmark()
        self.assertEqual(result["dataset_id"], "design-taxonomy-holdout-2026-12")
        self.assertEqual(result["case_count"], 12)
        self.assertEqual(len(result["cases"]), 12)
        self.assertIn("does not assess visual analysis", result["scope"])
        self.assertIn("f1", result["metrics"]["product_types"])
        self.assertIn("f1", result["metrics"]["components"])

    def test_design_gym_submission_and_assessment_require_evidence(self):
        attempt = start_exercise(self.root, "recognize-restaurant-ops")
        self.assertTrue(Path(attempt["brief_path"]).is_file())
        submission = submit_exercise_text(self.root, attempt["attempt_id"], "Product type: restaurant operations. Unknown layout.")
        self.assertEqual(submission["status"], "SUBMITTED")
        self.assertEqual(submission["training_type"], "practice_not_weight_training")
        partial = record_exercise_evaluation(self.root, attempt["attempt_id"], {
            "evaluator": "test", "method": "human",
            "criteria": [{"criterion": "axis separation", "score": 4, "evidence": []}],
        })
        self.assertEqual(partial["status"], "PARTIAL")
        self.assertIsNone(partial["mean_score_0_to_5"])
        self.assertEqual(len(partial["not_assessed"]), 3)

    def test_project_preference_is_explicit_and_local(self):
        result = add_design_preference(self.root, "unspecified", "The user rejected the concept", None)
        preference = self.root / ".fiola" / "design-knowledge" / "preferences.jsonl"
        row = json.loads(preference.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(result["scope"], "project")
        self.assertEqual(row["source"], "explicit_user_entry")
        self.assertEqual(row["reason"], "unspecified")
        self.assertTrue(str(preference).startswith(str(self.root)))

    def test_scorecards_need_complete_explained_evidence(self):
        partial = validate_design_evaluation({"evaluator": "human", "method": "human", "scores": [
            {"dimension": "visual_quality", "score": 4, "evidence": ["shot.png#hero"], "explanation": "Hierarchy is clear."}
        ]})
        self.assertEqual(partial["status"], "PARTIAL")
        self.assertIsNone(partial["overall_score_0_to_5"])
        self.assertEqual(len(partial["not_assessed"]), 9)

    def test_visual_review_requires_image_specific_structured_output(self):
        self.assertFalse(validate_visual_critic_output("Looks good.", 1)["valid"])
        valid = validate_visual_critic_output(json.dumps({
            "status": "PASS", "image_observations": [{"screenshot_path": "desktop.png", "viewport": "1280x800",
                "visible_observations": ["The orange square is at the top right."]}], "findings": []
        }), 1)
        self.assertTrue(valid["valid"])
        provider_shape = validate_visual_critic_output(json.dumps({
            "status": "PASS", "image_observations": [{"screenshot": "mobile.png", "viewport": "390 × 844",
                "observations": ["The green summary card spans the content width."]}], "findings": []
        }), 1)
        self.assertTrue(provider_shape["valid"])
        singular_provider_shape = validate_visual_critic_output(json.dumps({
            "status": "PASS", "image_observations": [{"screenshot_path": "mobile.png", "viewport": "390px wide",
                "visible_observation": "The table hint is visible and the table has a narrower first viewport."}], "findings": []
        }), 1)
        self.assertTrue(singular_provider_shape["valid"])

    def test_design_mcp_catalog_knowledge_and_evaluation_tools_are_registered(self):
        names = {tool["name"] for tool in TOOLS}
        self.assertTrue({"design_knowledge", "design_classify", "design_direction", "design_curriculum", "design_evaluate"} <= names)
        with patch("fiola.mcp_server.Path.cwd", return_value=self.root):
            result = call_tool("design_classify", {"brief": "Build an AI agent workspace"})
        self.assertIn("agent_workspace", {row["id"] for row in result["axes"]["product_types"]})


if __name__ == "__main__":
    unittest.main()
