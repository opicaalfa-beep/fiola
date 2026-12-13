import tempfile
import json
import unittest
from pathlib import Path
from fiola.configuration import get_config,set_config


class ConfigurationTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()

    def test_config_changes_are_fiola_scoped_and_validated(self):
        config=get_config("project",self.root)
        self.assertEqual(config["permissions"]["mode"],"plan_approve")
        config=set_config("agents.max_parallel",5,"project",self.root)
        self.assertEqual(config["agents"]["max_parallel"],5)
        config=set_config("context.context_token_budget",3000,"project",self.root)
        self.assertEqual(config["context"]["context_token_budget"],3000)
        self.assertEqual(config["context"]["budget_strategy"],"fixed")
        config=set_config("permissions.mode","read_only","project",self.root)
        self.assertEqual(config["permissions"]["mode"],"read_only")
        with self.assertRaises(ValueError):set_config("model.api_key","secret","project",self.root)
        with self.assertRaises(ValueError):set_config("agents.max_parallel",50,"project",self.root)

    def test_older_partial_config_keeps_new_defaults(self):
        path=self.root/".fiola"/"config.json"; path.parent.mkdir()
        path.write_text(json.dumps({"analysis":{"max_files":50}}),encoding="utf-8")
        config=get_config("project",self.root)
        self.assertEqual(config["analysis"]["max_files"],50)
        self.assertEqual(config["agents"]["max_parallel"],1)
        self.assertEqual(config["permissions"]["mode"],"plan_approve")
