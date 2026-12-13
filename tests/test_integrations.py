import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.integrations import connect, disconnect, repair


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)

    def tearDown(self):self.tmp.cleanup()

    def test_codex_project_connect_is_idempotent_and_removes_only_owned_files(self):
        from fiola.integrations import _canonical
        existing=self.root/".agents"/"skills"/"product-discovery"/"SKILL.md"
        existing.parent.mkdir(parents=True); existing.write_bytes((_canonical("skills")/"product-discovery"/"SKILL.md").read_bytes())
        first=connect("codex","project",self.root)
        self.assertEqual(first["status"],"configured_not_runtime_verified")
        config=(self.root/".codex"/"config.toml").read_text(encoding="utf-8")
        self.assertIn("[mcp_servers.fiola]",config)
        self.assertIn(f"cwd = {json.dumps(str(self.root.resolve()))}",config)
        self.assertIn("tool_timeout_sec = 1900",config)
        second=connect("codex","project",self.root)
        self.assertEqual(second["status"],"already_connected")
        result=disconnect("codex","project",self.root)
        self.assertEqual(result["status"],"disconnected")
        self.assertTrue(existing.exists(),"pre-existing identical skill must remain")
        self.assertFalse((self.root/".codex"/"config.toml").exists())

    def test_project_scoped_mcp_starts_in_fixture_workspace_without_root_environment_override(self):
        import os,subprocess,sys
        import json
        connect("codex","project",self.root,skills=[],agents=[])
        config=(self.root/".codex"/"config.toml").read_text(encoding="utf-8")
        self.assertIn(f"cwd = {json.dumps(str(self.root.resolve()))}",config)
        project=Path(__file__).resolve().parents[1]
        env=os.environ.copy();env["PYTHONPATH"]=str(project);env.pop("FIOLA_PROJECT_ROOT",None)
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"clientInfo":{"name":"Codex Desktop","version":"fixture"}}},
                  {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"project_analyze","arguments":{}}},
                  {"jsonrpc":"2.0","id":3,"method":"shutdown"},{"jsonrpc":"2.0","method":"exit"}]
        proc=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,
                            input="\n".join(json.dumps(row) for row in requests)+"\n",capture_output=True,text=True,timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)
        rows=[json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        initialized=next(row for row in rows if row.get("id")==1)["result"]
        project_result=json.loads(next(row for row in rows if row.get("id")==2)["result"]["content"][0]["text"])
        self.assertEqual(project_result["root"],str(self.root.resolve()))
        self.assertNotEqual(project_result["root"],str(project))
        self.assertIn("working directory",initialized["instructions"])

    def test_codex_disconnect_restores_untouched_config_bytes_exactly(self):
        config=self.root/".codex"/"config.toml";config.parent.mkdir(parents=True)
        original=b"\xef\xbb\xbf[mcp_servers.local_user_server]\r\ncommand = \"python\"\r\nargs = [\"-c\", \"print('preserved')\"]\r\n"
        config.write_bytes(original)
        connect("codex","project",self.root,skills=[],agents=[])
        result=disconnect("codex","project",self.root)
        self.assertEqual(result["status"],"disconnected")
        self.assertEqual(config.read_bytes(),original)

    def test_repair_preserves_edits_then_restores_generated_copy_when_forced(self):
        connect("codex","project",self.root,skills=[],agents=["fiola_product_researcher"],mcp=False)
        target=self.root/".codex"/"agents"/"fiola_product_researcher.toml";generated=target.read_bytes()
        target.write_bytes(generated+b"\n# local change\n")
        blocked=repair("codex","project",self.root)
        self.assertEqual(blocked["status"],"BLOCKED_USER_EDITS")
        self.assertIn(b"local change",target.read_bytes())
        result=repair("codex","project",self.root,force=True)
        self.assertEqual(result["status"],"repaired")
        self.assertEqual(target.read_bytes(),generated)
        self.assertTrue(result["backups"])

    def test_antigravity_preserves_other_mcp_and_disconnects_fiola(self):
        config=self.root/".agents"/"mcp_config.json"; config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"mcpServers":{"analytics":{"command":"node","args":["safe.js"]}}}),encoding="utf-8")
        connect("antigravity","project",self.root)
        data=json.loads(config.read_text(encoding="utf-8"))
        self.assertIn("analytics",data["mcpServers"]); self.assertIn("fiola",data["mcpServers"])
        result=disconnect("antigravity","project",self.root)
        self.assertEqual(result["status"],"disconnected")
        self.assertIn("analytics",json.loads(config.read_text(encoding="utf-8"))["mcpServers"])
        self.assertNotIn("fiola",json.loads(config.read_text(encoding="utf-8"))["mcpServers"])

    def test_claude_project_connection_registers_only_fiola_mcp(self):
        config=self.root/".mcp.json"; config.write_text(json.dumps({"mcpServers":{"other":{"command":"node","args":["mcp.js"]}}}),encoding="utf-8")
        result=connect("claude","project",self.root)
        self.assertEqual(result["status"],"configured_not_runtime_verified")
        data=json.loads(config.read_text(encoding="utf-8"))
        self.assertEqual(set(data["mcpServers"]),{"other","fiola"})
        self.assertTrue((self.root/".claude"/"agents").exists())

    def test_conflicting_mcp_server_fails_before_catalog_copy(self):
        path=self.root/".mcp.json"; path.write_text(json.dumps({"mcpServers":{"fiola":{"command":"custom"}}}),encoding="utf-8")
        with self.assertRaises(FileExistsError):connect("claude","project",self.root)
        self.assertFalse((self.root/".claude"/"skills").exists())

    def test_disconnect_preserves_modified_fiola_files(self):
        connect("claude","project",self.root)
        manifest=json.loads((self.root/".fiola"/"integrations"/"claude.json").read_text(encoding="utf-8"))
        owned=Path(next(iter(manifest["owned_files"])))
        with owned.open("a",encoding="utf-8") as f:f.write("\n# user edit\n")
        result=disconnect("claude","project",self.root)
        self.assertEqual(result["status"],"partial"); self.assertTrue(owned.exists())
        result=disconnect("claude","project",self.root,force=True)
        self.assertEqual(result["status"],"disconnected"); self.assertFalse(owned.exists())

    def test_selected_agents_are_installed_and_removed_on_reselection(self):
        from fiola.orchestration.registry import load_agents
        agents=load_agents(); first=agents[0].id; second=agents[1].id
        connect("claude","project",self.root,skills=[],agents=[first],mcp=False)
        target=self.root/".claude"/"agents"/f"{agents[0].source}.md"
        self.assertTrue(target.exists())
        connect("claude","project",self.root,skills=[],agents=[second],mcp=False)
        self.assertFalse(target.exists())
        self.assertTrue((self.root/".claude"/"agents"/f"{agents[1].source}.md").exists())

    def test_reselection_refuses_to_remove_user_edited_owned_file(self):
        from fiola.orchestration.registry import load_agents
        agents=load_agents(); connect("claude","project",self.root,skills=[],agents=[agents[0].id],mcp=False)
        target=self.root/".claude"/"agents"/f"{agents[0].source}.md"
        target.write_text(target.read_text(encoding="utf-8")+"\nUser note\n",encoding="utf-8")
        from fiola.integrations import preview
        plan=preview("claude","project",self.root,skills=[],agents=[agents[1].id],mcp=False)
        self.assertEqual(plan["status"],"BLOCKED_CONFLICT")
        self.assertTrue(target.exists())

    def test_codex_global_paths_respect_codex_home_for_disconnect(self):
        home=self.root/"home"; codex_home=self.root/"codex-home"
        with patch("fiola.integrations.Path.home",return_value=home),patch.dict("os.environ",{"CODEX_HOME":str(codex_home)}):
            connect("codex","global",self.root,skills=[],agents=[],mcp=False)
            agent_files=list((codex_home/"agents").glob("*.toml"))
            self.assertFalse(agent_files)
            connect("codex","global",self.root,skills=[],agents=["fiola_product_researcher"],mcp=False)
            self.assertEqual(len(list((codex_home/"agents").glob("*.toml"))),1)
            result=disconnect("codex","global",self.root)
            self.assertEqual(result["status"],"disconnected")
            self.assertFalse((codex_home/"agents"/"fiola_product_researcher.toml").exists())

    def test_codex_global_mcp_does_not_pin_one_workspace_root(self):
        home=self.root/"home"
        with patch("fiola.integrations.Path.home",return_value=home),patch.dict("os.environ",{"CODEX_HOME":str(self.root/"codex-home")}):
            connect("codex","global",self.root,skills=[],agents=[],mcp=True)
        config=(self.root/"codex-home"/"config.toml").read_text(encoding="utf-8")
        self.assertIn("[mcp_servers.fiola]",config)
        self.assertNotIn("cwd =",config)

    def test_wheel_data_has_native_claude_and_antigravity_agents(self):
        data=Path(__file__).resolve().parents[1]/"fiola"/"data"
        design_json={path.name for path in (data/"design").glob("*.json")}
        self.assertTrue({"benchmarks.json","curriculum.json","principles.json","references.json","taxonomy.json","visual_styles.json","global_visual_sources.json"} <= design_json)
        for host,markers in [("claude-agents",["tools:","permissionMode:","## Responsibilities","## Success criteria"]),
                             ("antigravity-agents",["tools:","subagent: true","mainAgent: false","commandExecutionPolicy:","## Responsibilities","## Success criteria"] )]:
            files=list((data/host).glob("*.md"))
            self.assertEqual(len(files),13)
            self.assertTrue(all(all(marker in path.read_text(encoding="utf-8") for marker in markers) for path in files))
