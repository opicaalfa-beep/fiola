import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.policy import execute_scoped


class ScopedExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        (self.root/"web").mkdir()
        (self.root/"backend").mkdir()
        (self.root/"web"/"index.html").write_text("<h1>Old UI</h1>\n",encoding="utf-8")
        (self.root/"backend"/"api.py").write_text("def list_items(): return []\n",encoding="utf-8")
        (self.root/".env").write_text("TOKEN=must-not-enter-agent-copy\n",encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_frontend_scope_rejects_backend_changes_without_promoting_either_file(self):
        before_front=(self.root/"web"/"index.html").read_bytes()
        before_api=(self.root/"backend"/"api.py").read_bytes()
        def fake_run(agent,task,root,provider,writable,timeout,**kwargs):
            self.assertTrue(writable)
            self.assertTrue((root/"web"/"index.html").is_file())
            self.assertFalse((root/".env").exists())
            (root/"web"/"index.html").write_text("<h1>New UI</h1>\n",encoding="utf-8")
            (root/"backend"/"api.py").write_text("def list_items(): return {'changed': True}\n",encoding="utf-8")
            return {"agent":agent.id,"status":"completed","output":"Fixture implementation finished.","execution_log":{"command":["codex","exec"],"exit_code":0}}
        with patch("fiola.policy.run_agent",side_effect=fake_run):
            result=execute_scoped(self.root,"Redesign only the web interface","fiola_frontend_architect","frontend-only",["web"])
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["promotion"]["status"],"scope_violation")
        self.assertEqual(result["promotion"]["rejected_paths"],["backend/api.py"])
        self.assertEqual((self.root/"web"/"index.html").read_bytes(),before_front)
        self.assertEqual((self.root/"backend"/"api.py").read_bytes(),before_api)

    def test_frontend_scope_promotes_only_allowlisted_changes(self):
        before_api=(self.root/"backend"/"api.py").read_bytes()
        def fake_run(agent,task,root,provider,writable,timeout,**kwargs):
            (root/"web"/"index.html").write_text("<h1>Accepted UI</h1>\n",encoding="utf-8")
            return {"agent":agent.id,"status":"completed","output":"Updated the UI.","execution_log":{"command":["codex","exec"],"exit_code":0}}
        with patch("fiola.policy.run_agent",side_effect=fake_run):
            result=execute_scoped(self.root,"Redesign the UI","fiola_frontend_architect","frontend-only",["web"])
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["promotion"]["status"],"promoted")
        self.assertEqual(result["promotion"]["promoted_paths"],["web/index.html"])
        self.assertIn("Accepted UI",(self.root/"web"/"index.html").read_text(encoding="utf-8"))
        self.assertEqual((self.root/"backend"/"api.py").read_bytes(),before_api)

    def test_concurrent_source_edit_is_preserved_and_blocks_promotion(self):
        def fake_run(agent,task,root,provider,writable,timeout,**kwargs):
            (root/"web"/"index.html").write_text("<h1>Agent UI</h1>\n",encoding="utf-8")
            (self.root/"web"/"index.html").write_text("<h1>User edit</h1>\n",encoding="utf-8")
            return {"agent":agent.id,"status":"completed","output":"Done.","execution_log":{}}
        with patch("fiola.policy.run_agent",side_effect=fake_run):
            result=execute_scoped(self.root,"Update the interface","fiola_frontend_architect","frontend-only",["web"])
        self.assertEqual(result["promotion"]["status"],"source_changed_during_run")
        self.assertEqual((self.root/"web"/"index.html").read_text(encoding="utf-8"),"<h1>User edit</h1>\n")

    def test_path_traversal_is_rejected_before_agent_execution(self):
        with patch("fiola.policy.run_agent") as runner:
            with self.assertRaisesRegex(ValueError,"Invalid project-relative"):
                execute_scoped(self.root,"Do work","fiola_frontend_architect","frontend-only",["../backend"])
        runner.assert_not_called()


if __name__=="__main__":unittest.main()
