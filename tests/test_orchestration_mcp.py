import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.mcp_server import call_tool, serve
from fiola.verification import create_probe_session, read_probe_result
from fiola.orchestration.engine import plan
from fiola.orchestration.runtime import _classify_result, command_for
from fiola.visual import _validate_url


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)

    def tearDown(self):self.tmp.cleanup()

    def test_stdio_handshake_tool_discovery_and_workflow_persistence(self):
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","clientInfo":{"name":"Codex Desktop","version":"test"}}},
                  {"jsonrpc":"2.0","method":"notifications/initialized"},
                  {"jsonrpc":"2.0","id":2,"method":"tools/list"},
                  {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"workflow_start","arguments":{"kind":"feature","request":"Add local time export"}}}]
        out=io.StringIO()
        with patch("sys.stdin",io.StringIO("\n".join(json.dumps(x) for x in requests)+"\n")),patch("sys.stdout",out),patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            serve()
        messages=[json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(messages),3)
        self.assertEqual(messages[0]["result"]["serverInfo"]["name"],"fiola-mcp")
        names={tool["name"] for tool in messages[1]["result"]["tools"]}
        self.assertIn("memory_write",names); self.assertIn("agent_delegate",names); self.assertIn("workflow_resume",names)
        self.assertIn("agent_collect_results",names); self.assertIn("visual_check",names); self.assertIn("visual_review",names); self.assertIn("responsive_check",names); self.assertIn("fiola_integration_probe",names)
        self.assertIn("research_cache_search",names); self.assertIn("research_cache_store",names)
        self.assertIn("skill_catalog",names); self.assertIn("skill_resource_read",names); self.assertIn("skill_select",names)
        self.assertIn("execution_toolkit",names); self.assertIn("quality_assess_result",names)
        self.assertIn("team_run",names); self.assertIn("reference_image_discover",names); self.assertIn("reference_image_handoff",names); self.assertIn("reference_analysis_submit",names)
        self.assertTrue({"long_task_start","long_task_status","long_task_progress","long_task_result","long_task_resume","long_task_cancel"}<=names)
        result=json.loads(messages[2]["result"]["content"][0]["text"])
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):state=call_tool("workflow_status",{})
        self.assertEqual(state[0]["id"],result["run_id"])
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            call_tool("workflow_complete",{"run_id":result["run_id"],"evidence":"Commands and results were captured in the workflow report."})
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):state=call_tool("workflow_status",{})
        self.assertEqual(state[0]["status"],"completed")

    def test_real_mcp_process_valid_invalid_shutdown_and_reconnect(self):
        import os,subprocess,sys
        project=Path(__file__).resolve().parents[1];env=os.environ.copy();env["PYTHONPATH"]=str(project);env["FIOLA_PROJECT_ROOT"]=str(self.root)
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","clientInfo":{"name":"Codex Desktop","version":"test"}}},
                  {"jsonrpc":"2.0","method":"notifications/initialized"},
                  {"jsonrpc":"2.0","id":2,"method":"tools/list"},
                  {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"memory_write","arguments":{"content":"Fiola MCP acceptance probe","category":"test","source":"acceptance","confidence":"confirmed"}}},
                  {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"memory_search","arguments":{"query":"Fiola MCP acceptance probe","limit":5}}},
                  {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"memory_read","arguments":{"id":"not-an-integer"}}},
                  {"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"made_up_tool","arguments":{}}},
                  {"jsonrpc":"2.0","id":7,"method":"shutdown"},
                  {"jsonrpc":"2.0","method":"exit"}]
        first=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,input="\n".join(map(json.dumps,requests))+"\n",capture_output=True,text=True,timeout=10)
        self.assertEqual(first.returncode,0,first.stderr)
        rows=[json.loads(line) for line in first.stdout.splitlines() if line.strip()];by_id={row["id"]:row for row in rows}
        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"],"fiola-mcp")
        names={item["name"] for item in by_id[2]["result"]["tools"]};self.assertIn("visual_review",names);self.assertIn("fiola_integration_probe",names)
        self.assertFalse(by_id[3]["result"].get("isError",False))
        found=json.loads(by_id[4]["result"]["content"][0]["text"]);self.assertEqual(found[0]["content"],"Fiola MCP acceptance probe")
        self.assertTrue(by_id[5]["result"]["isError"]);self.assertTrue(by_id[6]["result"]["isError"])
        self.assertEqual(by_id[7]["result"],{})
        second=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,input='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n{"jsonrpc":"2.0","method":"exit"}\n',capture_output=True,text=True,timeout=10)
        self.assertEqual(second.returncode,0,second.stderr);self.assertEqual(json.loads(second.stdout.splitlines()[0])["id"],1)

    def test_adaptive_expertise_tools_initialize_discover_and_invoke_over_real_stdio(self):
        import os,subprocess,sys
        project=Path(__file__).resolve().parents[1];env=os.environ.copy();env["PYTHONPATH"]=str(project);env["FIOLA_PROJECT_ROOT"]=str(self.root)
        requests=[
            {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","clientInfo":{"name":"Codex Desktop","version":"test"}}},
            {"jsonrpc":"2.0","method":"notifications/initialized"},
            {"jsonrpc":"2.0","id":2,"method":"tools/list"},
            {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"skill_catalog","arguments":{}}},
            {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"skill_select","arguments":{"task":"Add database endpoint and test with pytest","agent_id":"fiola_backend_architect","stage":"backend"}}},
            {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"execution_toolkit","arguments":{}}},
            {"jsonrpc":"2.0","id":6,"method":"shutdown"},
            {"jsonrpc":"2.0","method":"exit"},
        ]
        run=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,input="\n".join(map(json.dumps,requests))+"\n",capture_output=True,text=True,timeout=20)
        self.assertEqual(run.returncode,0,run.stderr)
        rows={row["id"]:row for row in (json.loads(line) for line in run.stdout.splitlines() if line.strip())}
        self.assertEqual(rows[1]["result"]["serverInfo"]["name"],"fiola-mcp")
        names={tool["name"] for tool in rows[2]["result"]["tools"]}
        self.assertTrue({"skill_catalog","skill_resource_read","skill_select","execution_toolkit","quality_assess_result"}.issubset(names))
        catalog=json.loads(rows[3]["result"]["content"][0]["text"])
        selection=json.loads(rows[4]["result"]["content"][0]["text"])
        toolkit=json.loads(rows[5]["result"]["content"][0]["text"])
        self.assertEqual(len(catalog),30)
        self.assertIn("database-architecture",{row["id"] for row in selection["selected"]})
        self.assertIn("testing-qa",{row["id"] for row in selection["selected"]})
        self.assertFalse(toolkit["external_skill_scripts_executed"])
        self.assertEqual(rows[6]["result"],{})

    def test_design_knowledge_tools_initialize_discover_and_invoke_over_real_stdio(self):
        import os,subprocess,sys
        project=Path(__file__).resolve().parents[1];env=os.environ.copy();env["PYTHONPATH"]=str(project);env["FIOLA_PROJECT_ROOT"]=str(self.root)
        requests=[
            {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","clientInfo":{"name":"Codex Desktop","version":"test"}}},
            {"jsonrpc":"2.0","method":"notifications/initialized"},
            {"jsonrpc":"2.0","id":2,"method":"tools/list"},
            {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"design_classify","arguments":{"brief":"Restaurant operations dashboard with a calendar and sidebar"}}},
            {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"design_evaluate","arguments":{"assessment":{"evaluator":"test","method":"human","scores":[]}}}},
            {"jsonrpc":"2.0","id":5,"method":"shutdown"},
            {"jsonrpc":"2.0","method":"exit"},
        ]
        run=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,input="\n".join(map(json.dumps,requests))+"\n",capture_output=True,text=True,timeout=20)
        self.assertEqual(run.returncode,0,run.stderr)
        rows={row["id"]:row for row in (json.loads(line) for line in run.stdout.splitlines() if line.strip())}
        names={item["name"] for item in rows[2]["result"]["tools"]}
        self.assertTrue({"design_knowledge","design_classify","design_direction","design_curriculum","design_evaluate"} <= names)
        classification=json.loads(rows[3]["result"]["content"][0]["text"])
        scorecard=json.loads(rows[4]["result"]["content"][0]["text"])
        self.assertIn("restaurant_operations",{row["id"] for row in classification["axes"]["product_types"]})
        self.assertEqual(scorecard["status"],"PARTIAL")
        self.assertEqual(rows[5]["result"],{})

    def test_agent_collect_results_reads_only_saved_run_results(self):
        run=self.root/".fiola"/"runs"/"team-test"; (run/"results").mkdir(parents=True)
        (run/"state.json").write_text(json.dumps({"status":"partial"}),encoding="utf-8")
        (run/"results"/"reviewer.json").write_text(json.dumps({"agent":"reviewer","status":"blocked","output":"No files were inspected."}),encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):result=call_tool("agent_collect_results",{"run_id":"team-test"})
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["results"][0]["status"],"blocked")

    def test_adaptive_expertise_mcp_tools_are_live_and_label_evidence(self):
        skill_root=self.root/"catalog";skill=skill_root/"sample-skill";skill.mkdir(parents=True)
        (skill/"SKILL.md").write_text("---\nname: sample-skill\ndescription: sample guidance\n---\nInstructions",encoding="utf-8")
        (skill/"references").mkdir();(skill/"references"/"detail.md").write_text("On-demand reference.",encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root),patch("fiola.expertise._skill_root",return_value=skill_root):
            catalog=call_tool("skill_catalog",{})
            resource=call_tool("skill_resource_read",{"skill_id":"sample-skill","resource_path":"references/detail.md"})
            toolkit=call_tool("execution_toolkit",{})
        self.assertEqual(catalog[0]["id"],"sample-skill")
        self.assertEqual(resource["content"],"On-demand reference.")
        self.assertFalse(resource["executed"])
        self.assertEqual(toolkit["external_skill_scripts_executed"],False)
        run=self.root/".fiola"/"runs"/"team-quality";(run/"results").mkdir(parents=True)
        (run/"state.json").write_text(json.dumps({"status":"completed","kind":"agent-team"}),encoding="utf-8")
        (run/"results"/"fiola_qa_engineer.json").write_text(json.dumps({"status":"completed","output":"All tests passed.","execution_log":{"exit_code":0},"provider_events":[]}),encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            assessment=call_tool("quality_assess_result",{"run_id":"team-quality","agent_id":"fiola_qa_engineer"})
        self.assertEqual(assessment["tests"],"CLAIM_UNVERIFIED")
        self.assertEqual(assessment["recommended_next_action"],"run_tests_under_provider_policy")

    def test_source_backed_research_cache_mcp_tools(self):
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            stored=call_tool("research_cache_store",{"query":"sqlite durability","summary":"SQLite stores rows durably.","sources":["https://sqlite.org/"],"ttl_days":10})
            found=call_tool("research_cache_search",{"query":"sqlite durability","limit":3})
        self.assertEqual(stored["status"],"stored")
        self.assertEqual(found[0]["summary"],"SQLite stores rows durably.")
        self.assertEqual(found[0]["sources"],["https://sqlite.org/"])

    def test_nonce_probe_uses_temporary_memory_and_rejects_replay(self):
        from fiola.integrations import connect
        connect("codex","project",self.root)
        challenge=create_probe_session(self.root,"codex",30)
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root), patch("fiola.mcp_server.MCP_CLIENT_INFO",{"name":"Codex Desktop","version":"test"}):
            result=call_tool("fiola_integration_probe",{"session_id":challenge["session_id"],"nonce":challenge["nonce"],"platform":"codex"})
            self.assertEqual(result["status"],"PASS",result)
            self.assertTrue(result["nonce_verified"])
            self.assertTrue(result["memory_workspace_removed"])
            from fiola.memory import search as memory_search
            self.assertEqual(memory_search(self.root,challenge["nonce"]),[])
            self.assertEqual(read_probe_result(self.root,challenge["session_id"],challenge["nonce"])["status"],"PASS")
            with self.assertRaisesRegex(ValueError,"already been used"):
                call_tool("fiola_integration_probe",{"session_id":challenge["session_id"],"nonce":challenge["nonce"],"platform":"codex"})

    def test_nonce_probe_over_real_stdio_mcp_with_initialize_identity(self):
        import os,subprocess,sys
        from fiola.integrations import connect
        connect("codex","project",self.root)
        challenge=create_probe_session(self.root,"codex",30)
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","clientInfo":{"name":"Codex Desktop","version":"test"}}},
                  {"jsonrpc":"2.0","method":"notifications/initialized"},
                  {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"fiola_integration_probe","arguments":{"session_id":challenge["session_id"],"nonce":challenge["nonce"],"platform":"codex"}}},
                  {"jsonrpc":"2.0","id":3,"method":"shutdown"},{"jsonrpc":"2.0","method":"exit"}]
        project=Path(__file__).resolve().parents[1];env=os.environ.copy();env["PYTHONPATH"]=str(project);env["FIOLA_PROJECT_ROOT"]=str(self.root)
        run=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,input="\n".join(map(json.dumps,requests))+"\n",capture_output=True,text=True,timeout=10)
        self.assertEqual(run.returncode,0,run.stderr)
        rows={row["id"]:row for row in (json.loads(line) for line in run.stdout.splitlines() if line.strip())}
        result=json.loads(rows[2]["result"]["content"][0]["text"])
        self.assertEqual(result["status"],"PASS",result)
        self.assertTrue(result["memory_workspace_removed"])
        self.assertEqual(rows[1]["result"]["serverInfo"]["name"],"fiola-mcp")

    def test_interactive_verify_cli_waits_for_nonce_mcp_call(self):
        import os,re,subprocess,sys
        from fiola.integrations import connect
        connect("codex","project",self.root)
        env=os.environ.copy();env["PYTHONPATH"]=str(Path(__file__).resolve().parents[1])
        cli=subprocess.Popen([sys.executable,"-u","-m","fiola.cli","verify","--interactive","--timeout","30"],cwd=self.root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8")
        lines=[]
        while len(lines)<20:
            line=cli.stdout.readline();lines.append(line)
            if "Waiting up to" in line:break
        challenge_text="".join(lines)
        session_id=re.search(r'"session_id":\s*"([a-f0-9]{32})"',challenge_text).group(1)
        nonce=re.search(r'"nonce":\s*"([^"]{24,100})"',challenge_text).group(1)
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","clientInfo":{"name":"Codex Desktop","version":"test harness"}}},
                  {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"fiola_integration_probe","arguments":{"session_id":session_id,"nonce":nonce,"platform":"codex"}}},
                  {"jsonrpc":"2.0","id":3,"method":"shutdown"},{"jsonrpc":"2.0","method":"exit"}]
        server=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],cwd=self.root,env=env,input="\n".join(map(json.dumps,requests))+"\n",capture_output=True,text=True,timeout=15)
        self.assertEqual(server.returncode,0,server.stderr)
        tail,stderr=cli.communicate(timeout=10)
        self.assertEqual(cli.returncode,0,stderr)
        self.assertIn('"status": "PASS"',tail)
        self.assertIn('"memory_workspace_removed": true',tail)

    def test_nonce_probe_rejects_wrong_nonce_and_blocks_unknown_host_identity(self):
        challenge=create_probe_session(self.root,"codex",30)
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            with self.assertRaisesRegex(ValueError,"did not match"):
                call_tool("fiola_integration_probe",{"session_id":challenge["session_id"],"nonce":"A"*32,"platform":"codex"})
        from fiola.verification import _client_identity
        self.assertEqual(_client_identity("codex",{"name":"Unknown Host"})["status"],"BLOCKED")

    def test_visual_handoff_returns_real_image_content_and_creates_repair_task(self):
        visual=self.root/".fiola"/"visual"/"run";visual.mkdir(parents=True)
        screenshot=visual/"desktop.png";screenshot.write_bytes(b"\x89PNG\r\n\x1a\nfixture-image-bytes")
        report=visual/"report.json";report.write_text(json.dumps({"viewports":[{"screenshot":".fiola/visual/run/desktop.png","width":1280,"height":800,"metrics":{"horizontal_overflow":True}}]}),encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            handoff=call_tool("visual_review_handoff",{"report_path":".fiola/visual/run/report.json"})
            content=handoff["_mcp_content"]
            self.assertEqual(content[-1]["type"],"image")
            self.assertTrue(content[-1]["data"])
            metadata=json.loads(content[0]["text"]); review_id=metadata["review_id"]; shot_id=metadata["screenshots"][0]["id"]
            result=call_tool("visual_review_submit",{"review_id":review_id,"findings":[{"screenshot_id":shot_id,"issue":"Primary action is clipped at a 1280px viewport.","severity":"high","recommendation":"Constrain the content width and recheck alignment."}]})
            comparison=call_tool("visual_review_handoff",{"report_path":".fiola/visual/run/report.json","baseline_report_path":".fiola/visual/run/report.json"})
        self.assertEqual(result["finding_count"],1)
        self.assertTrue((self.root/result["fix_tasks"][0]).is_file())
        compare_meta=json.loads(comparison["_mcp_content"][0]["text"])
        self.assertEqual([row["label"] for row in compare_meta["screenshots"]],["baseline","current"])
        self.assertEqual(sum(item["type"]=="image" for item in comparison["_mcp_content"]),2)

    def test_workflow_traversal_is_rejected(self):
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            with self.assertRaises(ValueError):call_tool("workflow_resume",{"run_id":"..\\outside"})

    def test_visual_review_rejects_paths_outside_saved_visual_runs(self):
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            with self.assertRaisesRegex(ValueError,"under .fiola/visual"):
                call_tool("visual_review",{"report_path":"README.md","provider":"codex"})

    def test_visual_review_marks_provider_without_image_access_as_blocked(self):
        from fiola.mcp_server import call_tool
        visual=self.root/".fiola"/"visual"/"run1";visual.mkdir(parents=True)
        (visual/"shot.png").write_bytes(b"test fixture")
        (visual/"report.json").write_text(json.dumps({"viewports":[{"screenshot":".fiola/visual/run1/shot.png"}]}),encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root),patch("fiola.mcp_server.run_agent",return_value={"status":"completed","output":"I cannot view the screenshot image in this CLI."}):
            result=call_tool("visual_review",{"report_path":".fiola/visual/run1/report.json","provider":"codex"})
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["visual_ai_review"],"BLOCKED")

    def test_visual_review_blocks_contracted_screenshot_access_failure(self):
        visual=self.root/".fiola"/"visual"/"run2";visual.mkdir(parents=True)
        (visual/"shot.png").write_bytes(b"test fixture")
        (visual/"report.json").write_text(json.dumps({"viewports":[{"screenshot":".fiola/visual/run2/shot.png"}]}),encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root),patch("fiola.mcp_server.run_agent",return_value={"status":"completed","output":"I couldn’t open the screenshots to inspect them."}):
            result=call_tool("visual_review",{"report_path":".fiola/visual/run2/report.json","provider":"codex"})
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["visual_ai_review"],"BLOCKED")

    def test_visual_review_attaches_current_and_baseline_images(self):
        from unittest.mock import patch
        import hashlib
        visual=self.root/".fiola"/"visual"
        baseline=visual/"baseline";current=visual/"current";baseline.mkdir(parents=True);current.mkdir(parents=True)
        shots=[]
        for folder,name,width in [(baseline,"mobile.png",390),(current,"mobile.png",390)]:
            shot=folder/name;shot.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            shots.append((shot,width))
            (folder/"report.json").write_text(json.dumps({"viewports":[{"screenshot":str(shot.relative_to(self.root)).replace("\\\\","/"),"width":width,"height":844,"metrics":{}}]}),encoding="utf-8")
        output=json.dumps({"status":"PASS","image_observations":[
            {"screenshot_path":"baseline/mobile.png","viewport":"390x844","visible_observations":["Older version has no visible mobile menu."]},
            {"screenshot_path":"current/mobile.png","viewport":"390x844","visible_observations":["Revised version shows a labeled menu control."]}],"findings":[]})
        evidence=[{"path":str(shot.relative_to(self.root)).replace("\\\\","/"),"sha256":hashlib.sha256(shot.read_bytes()).hexdigest(),"size_bytes":shot.stat().st_size} for shot,_ in shots]
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root),patch("fiola.mcp_server.run_agent",return_value={"status":"completed","output":output,"execution_log":{"image_evidence":evidence}}) as runner:
            result=call_tool("visual_review",{"report_path":".fiola/visual/current/report.json","baseline_report_path":".fiola/visual/baseline/report.json","provider":"codex","max_images":2})
        self.assertEqual(result["visual_ai_review"],"COMPLETED_WITH_IMAGE_ATTACHMENTS")
        self.assertEqual(len(runner.call_args.kwargs["image_paths"]),2)
        self.assertEqual(len(result["baseline_screenshots"]),1)
        self.assertEqual(result["baseline_report_path"],".fiola/visual/baseline/report.json")

    def test_security_scan_never_returns_secret_value(self):
        (self.root/"source.py").write_text('TOKEN="supersecretvalue123"\n',encoding="utf-8")
        (self.root/".env").write_text("TOKEN=should_not_be_read\n",encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            result=call_tool("security_check",{})
        self.assertIn("[REDACTED]",json.dumps(result)); self.assertNotIn("supersecretvalue123",json.dumps(result)); self.assertNotIn("should_not_be_read",json.dumps(result))

    def test_global_memory_read_does_not_create_database_when_missing(self):
        global_root=self.root/"global-home"
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root), patch("fiola.mcp_server.Path.home",return_value=global_root):
            result=call_tool("memory_read",{"id":1,"scope":"global"})
        self.assertEqual(result,{"status":"not_found"})
        self.assertFalse((global_root/".fiola"/"memory.sqlite3").exists())

    def test_global_memory_context_respects_project_setting(self):
        from fiola.configuration import set_config
        set_config("memory.global_enabled",False,root=self.root)
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):result=call_tool("memory_get_project_context",{})
        self.assertFalse(result["global_memory_enabled"])
        self.assertEqual(result["global_preferences"],[])


    def test_reference_handoff_returns_source_image_bytes_and_grounded_direction(self):
        image_dir=self.root/"design-references";image_dir.mkdir()
        import struct,zlib
        def chunk(kind,data):return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
        raw=(bytes.fromhex("89504e470d0a1a0a")+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,6,0,0,0))+
             chunk(b"IDAT",zlib.compress(b"\0\x22\x55\x88\xff"))+chunk(b"IEND",b""))
        image_path=image_dir/"reference.png";image_path.write_bytes(raw)
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            handoff=call_tool("reference_image_handoff",{"image_paths":["design-references/reference.png"]})
        blocks=handoff["_mcp_content"];metadata=json.loads(blocks[0]["text"])
        image_block=next(block for block in blocks if block["type"]=="image")
        import base64,hashlib
        attached=base64.b64decode(image_block["data"])
        self.assertEqual(attached,raw);self.assertEqual(hashlib.sha256(attached).hexdigest(),metadata["images"][0]["sha256"])
        finding={"image_id":metadata["images"][0]["id"],"observations":"A compact editorial layout uses muted cream and deep green.",
                 "palette":["#F1EBDD","#183D35"],"typography":"Serif display heading with neutral sans body.",
                 "layout_and_hierarchy":"Large heading anchors a narrow content column.",
                 "spacing_and_components":"Generous vertical spacing; low emphasis borders.",
                 "distinctive_elements":["Oversized serif title"],"applicable_patterns":["Use a calm editorial header"]}
        args={"review_id":metadata["review_id"],"image_findings":[finding],"synthesis":
              {"shared_direction":"Quiet editorial hierarchy with a restrained natural palette.",
               "distinct_differences":"Only one reference was provided.","project_adaptation":"Use the palette as a guide and retain the project's existing navigation behavior.",
               "originality_guard":"Do not copy the source composition or marks.","color_priority":"high","overall_direction_priority":"medium"}}
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            accepted=call_tool("reference_analysis_submit",args)
            direction=call_tool("design_direction",{"brief":"Redesign the local information site","reference_analysis_id":metadata["review_id"]})
        self.assertEqual(accepted["status"],"HOST_ANALYSIS_REPORTED")
        self.assertIn("NOT_AVAILABLE",accepted["provider_attestation"])
        self.assertEqual(direction["status"],"REFERENCE_GROUNDED_SCAFFOLD_REQUIRES_DESIGN_DECISIONS")
        self.assertEqual(direction["creative_direction"]["color_priority"],"high")
        self.assertEqual(direction["creative_direction"]["reference_color_evidence"],["#F1EBDD","#183D35"])
        report=self.root/".fiola"/"references"/"reviews"/metadata["review_id"]/"REFERENCE_ANALYSIS_REPORT.md"
        self.assertIn("SHA-256",report.read_text(encoding="utf-8"))
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            with self.assertRaises(ValueError):call_tool("reference_analysis_submit",args)

    def test_reference_image_discovery_is_bounded_and_skips_hidden_and_dependency_state(self):
        references=self.root/"design-references";references.mkdir()
        (references/"b.PNG").write_bytes(b"x"*20)
        (references/"a.webp").write_bytes(b"y"*10)
        (references/"vector.svg").write_text("<svg/>",encoding="utf-8")
        (references/".private.png").write_bytes(b"q"*20)
        for relative in (".fiola/hidden.png",".git/old.jpg","node_modules/pkg/asset.png"):
            path=self.root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b"z"*20)
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            result=call_tool("reference_image_discover",{"max_results":1})
        self.assertEqual(result["status"],"DISCOVERY_ONLY")
        self.assertEqual(result["total_images"],2)
        self.assertTrue(result["results_truncated"])
        self.assertEqual(result["images"][0]["path"],"design-references/a.webp")
        self.assertFalse(result["images"][0]["size_within_handoff_limits"])
        self.assertNotIn("vector.svg",json.dumps(result))
        self.assertNotIn(".fiola",json.dumps(result))
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            full=call_tool("reference_image_discover",{})
        self.assertEqual([row["path"] for row in full["images"]],
                         ["design-references/a.webp","design-references/b.PNG"])

    def test_feature_discovery_includes_legacy_html_pages_beyond_named_route_folders(self):
        (self.root/"index.html").write_text("<main>Home</main>",encoding="utf-8")
        (self.root/"about.htm").write_text("<main>About</main>",encoding="utf-8")
        (self.root/"docs").mkdir();(self.root/"docs"/"guide.html").write_text("Docs",encoding="utf-8")
        (self.root/"tests").mkdir();(self.root/"tests"/"fixture.html").write_text("Test",encoding="utf-8")
        (self.root/"pages").mkdir();(self.root/"pages"/"home.tsx").write_text("export default 1",encoding="utf-8")
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root):
            result=call_tool("project_get_features",{})
        self.assertEqual(result["status"],"inferred_from_paths_only")
        self.assertEqual(set(result["page_candidates"]),{"index.html","about.htm","pages/home.tsx"})

    def test_desktop_team_tool_routes_restricted_writer_through_scoped_execution(self):
        state={"id":"scoped-fixture","status":"completed","promotion":{"status":"promoted"}}
        args={"task":"Update the frontend","mode":"redesign","agent_ids":["fiola_frontend_architect"],
              "provider":"codex","writable":True,"max_parallel":1,"write_scope":"frontend-only","write_paths":["web"]}
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root),patch("fiola.policy.execute_scoped",return_value=state) as scoped:
            result=call_tool("team_run",args)
        self.assertEqual(result["promotion"]["status"],"promoted")
        self.assertEqual(scoped.call_args.args[1:],("Update the frontend","fiola_frontend_architect","frontend-only",["web"],"codex",900,None))

    def test_team_writer_receives_completed_reference_analysis_evidence(self):
        review_id="a"*32;image_id="b"*64;review_dir=self.root/".fiola"/"references"/"reviews"/review_id
        review_dir.mkdir(parents=True)
        (review_dir/"REFERENCE_ANALYSIS_REPORT.json").write_text(json.dumps({"status":"HOST_ANALYSIS_REPORTED","review_id":review_id,
          "images":[{"id":image_id,"path":"design-references/ref.png","sha256":image_id,"width":1200,"height":800}],
          "image_findings":[{"image_id":image_id,"observations":"Sparse editorial layout with sage card.","palette":["#DBE3D4"]}],
          "synthesis":{"shared_direction":"Editorial and calm.","color_priority":"high","overall_direction_priority":"high"},
          "provider_attestation":"NOT_AVAILABLE"}),encoding="utf-8")
        args={"task":"Redesign frontend","agent_ids":["fiola_frontend_architect"],"writable":True,"max_parallel":1,
              "write_scope":"frontend-only","write_paths":["web"],"reference_analysis_id":review_id}
        with patch("fiola.mcp_server.Path.cwd",return_value=self.root),patch("fiola.policy.execute_scoped",return_value={"status":"completed","promotion":{"status":"promoted"}}) as scoped:
            call_tool("team_run",args)
        dispatched=scoped.call_args.args[1]
        self.assertIn("Sparse editorial layout with sage card",dispatched)
        self.assertIn('"color_priority": "high"',dispatched)


class OrchestrationTests(unittest.TestCase):
    def test_route_has_real_specialist_assignments(self):
        assignments=plan("Build a marketplace","new")
        self.assertGreaterEqual(len(assignments),2)
        self.assertTrue(all(item["write_access"]=="none" for item in assignments))
        with self.assertRaises(ValueError):plan("Build a marketplace","new",["made-up-agent"])

    def test_cli_success_with_blocked_review_is_not_completed(self):
        self.assertEqual(_classify_result("codex",0,"Review blocked before inspecting the repository. No files were inspected."),"blocked")
        self.assertEqual(_classify_result("codex",0,"I couldn’t read README.md because the app runtime provisioning service was unavailable."),"blocked")
        self.assertEqual(_classify_result("codex",0,"Unable to determine the function’s behavior because the workspace runtime failed before I could read the files."),"blocked")
        self.assertEqual(_classify_result("codex",0,"I couldn’t inspect the files because the app runtime was unavailable."),"blocked")
        self.assertEqual(_classify_result("codex",0,"I could not verify the requested contents or values because the app runtime provisioning service was unavailable."),"blocked")
        self.assertEqual(_classify_result("codex",0,"I couldn't complete the review; shell and Node file-reading runtimes failed to start."),"blocked")
        self.assertEqual(_classify_result("codex",0,"I inspected three files and found two issues."),"completed")

    def test_antigravity_status_and_headless_command_are_explicit(self):
        self.assertEqual(_classify_result("antigravity",0,'{"status":"SUCCESS"}'),"completed")
        self.assertEqual(_classify_result("antigravity",1,'{"status":"SUCCESS"}'),"failed")
        self.assertEqual(_classify_result("antigravity",0,'{"status":"WAITING"}'),"blocked")
        with patch("fiola.orchestration.runtime.runners",return_value={"antigravity":{"installed":True,"command":"agy"}}):
            cmd=command_for("antigravity",Path.cwd(),"prompt",agent_id="qa-testing-agent",timeout=45)
        self.assertEqual(cmd[:3],["agy","-p","prompt"])
        self.assertIn("--output-format",cmd);self.assertIn("json",cmd)
        self.assertIn("qa-testing-agent",cmd);self.assertIn("45s",cmd)

    def test_codex_mxc_override_is_invocation_scoped_and_keeps_sandbox_mode(self):
        from fiola.orchestration.runtime import command_for, RunnerError
        root=Path("C:/fiola-test")
        with patch("fiola.orchestration.runtime.runners",return_value={"codex":{"installed":True,"command":"codex.CMD"},"claude":{"installed":True,"command":"claude"}}):
            read=command_for("codex",root,"prompt",codex_windows_sandbox="mxc")
            write=command_for("codex",root,"prompt",writable=True,codex_windows_sandbox="mxc")
            self.assertEqual(read[:4],["codex.CMD","-c","windows.sandbox=mxc","exec"])
            self.assertEqual(read[read.index("--sandbox")+1],"read-only")
            self.assertEqual(write[write.index("--sandbox")+1],"workspace-write")
            self.assertEqual(read[-1],"-")
            with self.assertRaisesRegex(ValueError,"only by the Codex"):
                command_for("claude",root,"prompt",codex_windows_sandbox="mxc")
            with self.assertRaisesRegex(ValueError,"Unsupported temporary Codex"):
                command_for("codex",root,"prompt",codex_windows_sandbox="disabled")

    def test_codex_command_events_keep_metadata_but_not_file_contents(self):
        from fiola.orchestration.runtime import _codex_execution_events
        raw=json.dumps({"type":"item.completed","item":{"id":"item_7","type":"command_execution","command":"Get-Content pyproject.toml","aggregated_output":"name = 'fiola-studio'\nversion = '2.1.2'","exit_code":0,"status":"completed"}})
        events=_codex_execution_events(raw)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]["command"],"Get-Content pyproject.toml")
        self.assertEqual(events[0]["exit_code"],0)
        self.assertEqual(events[0]["output_chars"],len("name = 'fiola-studio'\nversion = '2.1.2'"))
        self.assertNotIn("fiola-studio",json.dumps(events))

    def test_team_retries_failed_agent_and_persists_result(self):
        from fiola.orchestration.engine import run_team
        import tempfile
        root=Path(tempfile.mkdtemp())
        fake={"status":"completed","output":"verified","returncode":0}
        with patch("fiola.orchestration.engine.run_agent",side_effect=[RuntimeError("transient provider failure"),fake]):
            state=run_team(root,"audit",provider="codex",agents=["fiola_independent_reviewer"],retries=1)
        self.assertEqual(state["status"],"completed")
        saved=json.loads((Path(state["report"]).parent/"results"/"fiola_independent_reviewer.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["attempts"],2)

    def test_resume_runs_only_unfinished_agents(self):
        from fiola.orchestration.engine import resume_team
        import tempfile
        root=Path(tempfile.mkdtemp()); prior=root/".fiola"/"runs"/"team-before"; (prior/"results").mkdir(parents=True)
        state={"kind":"agent-team","status":"partial","task":"audit","provider":"codex","mode":"audit","assignments":[{"agent":"fiola_independent_reviewer","task":"audit"},{"agent":"fiola_security_reviewer","task":"audit"}],"results":[{"agent":"fiola_independent_reviewer","status":"completed"},{"agent":"fiola_security_reviewer","status":"failed"}]}
        (prior/"state.json").write_text(json.dumps(state),encoding="utf-8")
        with patch("fiola.orchestration.engine.run_agent",return_value={"status":"completed","output":"done","returncode":0}) as runner:
            resumed=resume_team(root,"team-before")
        self.assertEqual(runner.call_count,1)
        self.assertEqual(resumed["resumed_from"],"team-before")
        self.assertEqual(resumed["status"],"completed")

    def test_parallel_runs_obey_concurrency_limit_and_writes_are_single_agent(self):
        from fiola.orchestration.engine import run_team
        import tempfile
        root=Path(tempfile.mkdtemp()); lock=threading.Lock(); active=0; peak=0
        def fake(agent,task,*args,**kwargs):
            nonlocal active,peak
            with lock:active+=1;peak=max(peak,active)
            time.sleep(.04)
            with lock:active-=1
            return {"status":"completed","output":"done"}
        selected=["fiola_independent_reviewer","fiola_security_reviewer","fiola_qa_engineer"]
        with patch("fiola.orchestration.engine.run_agent",side_effect=fake):
            state=run_team(root,"parallel audit",agents=selected,max_parallel=2)
        self.assertEqual(state["status"],"completed");self.assertEqual(peak,2)
        with self.assertRaisesRegex(ValueError,"Parallel write"):
            run_team(root,"unsafe",agents=selected,writable=True)

    def test_agent_subprocess_cancellation_terminates_local_process(self):
        from fiola.orchestration.runtime import run_agent
        from fiola.orchestration.registry import get_agent
        import tempfile
        root=Path(tempfile.mkdtemp()); cancel=threading.Event()
        timer=threading.Timer(.2,cancel.set);timer.start()
        try:
            code="import subprocess,sys,time;subprocess.Popen([sys.executable,'-c','import time;time.sleep(20)']);time.sleep(20)"
            with patch("fiola.orchestration.runtime.command_for",return_value=[__import__("sys").executable,"-c",code]):
                result=run_agent(get_agent("fiola_independent_reviewer"),"Cancel test",root,timeout=5,cancel_event=cancel,task_id="cancel-test")
        finally:timer.cancel()
        self.assertEqual(result["status"],"cancelled")
        self.assertEqual(result["execution_log"]["task_id"],"cancel-test")
        self.assertEqual(result["execution_log"]["cancellation_status"],"cancelled")
        self.assertIn("exit_code",result["execution_log"])

    def test_agent_timeout_kills_child_process_and_records_timeout(self):
        from fiola.orchestration.runtime import run_agent
        from fiola.orchestration.registry import get_agent
        import tempfile,sys
        root=Path(tempfile.mkdtemp());marker=root/"child-survived.txt"
        child=f"import time,pathlib;time.sleep(4);pathlib.Path({str(marker)!r}).write_text('survived')"
        code=f"import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',{child!r}]);print('child-started',flush=True);time.sleep(20)"
        with patch("fiola.orchestration.runtime.command_for",return_value=[sys.executable,"-u","-c",code]):
            result=run_agent(get_agent("fiola_independent_reviewer"),"Timeout test",root,provider="claude",timeout=1,task_id="timeout-test")
        time.sleep(4.5)
        log=result["execution_log"]
        self.assertEqual(result["status"],"timeout")
        self.assertTrue(log["timeout"]);self.assertEqual(log["task_id"],"timeout-test")
        self.assertIsNotNone(log["first_output_time"]);self.assertIsNotNone(log["last_output_time"])
        self.assertIsNotNone(log["exit_code"]);self.assertEqual(log["process_state"],"terminated")
        self.assertFalse(marker.exists(),f"the subprocess tree should be terminated with the timed-out agent; termination={log.get('process_tree_termination')}")

    def test_agent_execution_log_captures_output_times_and_exit(self):
        from fiola.orchestration.runtime import run_agent
        from fiola.orchestration.registry import get_agent
        import tempfile,sys
        root=Path(tempfile.mkdtemp())
        progress=[];process=[]
        with patch("fiola.orchestration.runtime.command_for",return_value=[sys.executable,"-c","import sys;print('ready');print('diagnostic',file=sys.stderr)"]):
            result=run_agent(get_agent("fiola_independent_reviewer"),"Log test",root,provider="claude",timeout=5,task_id="log-test",
                             progress_callback=progress.append,process_callback=process.append)
        log=result["execution_log"]
        self.assertEqual(result["status"],"completed")
        self.assertEqual(log["task_id"],"log-test");self.assertEqual(log["agent_id"],"fiola_independent_reviewer")
        self.assertIsNotNone(log["first_output_time"]);self.assertIsNotNone(log["last_output_time"])
        self.assertEqual(log["exit_code"],0);self.assertEqual(log["process_state"],"exited")
        self.assertIn("diagnostic",log["error_output"]);self.assertFalse(log["timeout"])
        self.assertEqual(process[0]["state"],"running");self.assertEqual(process[-1]["state"],"exited")
        self.assertTrue(any(row["channel"]=="stdout" for row in progress))


class VisualGuardTests(unittest.TestCase):
    def test_local_target_allowed_and_non_http_rejected(self):
        self.assertEqual(_validate_url("http://127.0.0.1:3000",False),"127.0.0.1:3000")
        with self.assertRaises(ValueError):_validate_url("file:///C:/secret",True)

    def test_remote_hostname_resolving_to_private_address_is_rejected(self):
        with patch("fiola.visual.socket.getaddrinfo",return_value=[(2,1,6,"",("10.1.2.3",443))]):
            with self.assertRaisesRegex(ValueError,"private or reserved"):_validate_url("https://public.example",True)
