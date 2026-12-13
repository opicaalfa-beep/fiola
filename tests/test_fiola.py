import json
import tempfile
import unittest
from pathlib import Path

from fiola.core import create_work, inspect_project, status
from fiola.memory import add, export, import_file, search, update, versions


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_memory_search_dedup_and_secret_scrub(self):
        first_id, _ = add(self.root, "Use Postgres; API_KEY=secret123", "architecture", "user")
        second_id, _ = add(self.root, "Use Postgres; API_KEY=secret123", "architecture", "user")
        rows = search(self.root, "Postgres")
        self.assertEqual(len(rows), 1)
        self.assertEqual(first_id, second_id)
        self.assertIn("[REDACTED]", rows[0]["content"])
        self.assertNotIn("secret123", rows[0]["content"])

    def test_memory_json_round_trip(self):
        add(self.root, "User prefers compact reports", "preference", "user", "confirmed")
        path = self.root / "backup.json"
        self.assertEqual(export(self.root, path), 1)
        other = self.root / "other"
        self.assertEqual(import_file(other, path), 1)
        self.assertEqual(search(other, "compact")[0]["category"], "preference")

    def test_memory_updates_keep_prior_version(self):
        memory_id,_=add(self.root,"Use a compact dashboard","design")
        self.assertTrue(update(self.root,memory_id,"Use a spacious dashboard","design","user","confirmed"))
        self.assertEqual(search(self.root,"spacious")[0]["id"],memory_id)
        self.assertEqual(versions(self.root,memory_id)[0]["content"],"Use a compact dashboard")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_analysis_and_saved_run_evidence(self):
        (self.root / "app.py").write_text("print('hello')", encoding="utf-8")
        (self.root / "package.json").write_text("{}", encoding="utf-8")
        data = inspect_project(self.root)
        self.assertEqual(data["languages"]["Python"], 1)
        self.assertIn("package.json", data["manifests"])
        run_id, run_dir, brief = create_work(self.root, "feature", "Add a profile page")
        self.assertTrue(brief.exists())
        self.assertIn("Add a profile page", brief.read_text(encoding="utf-8"))
        state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["id"], run_id)
        self.assertEqual(state["status"], "ready_for_agent")
        config = json.loads((self.root / ".fiola" / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["analysis"]["max_files"], 20000)
        self.assertEqual(len(status(self.root)), 1)


if __name__ == "__main__":
    unittest.main()
