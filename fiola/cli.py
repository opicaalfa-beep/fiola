"""Command line interface for Fiola."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from . import __version__
from .core import create_work, ensure_project, inspect_project, status
from .memory import add as memory_add, connect as connect_memory, export as memory_export, import_file, search as memory_search
from .integrations import connect as connect_integration, disconnect as disconnect_integration, discover, preview as preview_integration, repair as repair_integration
from .orchestration.engine import plan as plan_team, run_team, resume_team
from .orchestration.registry import get_agent, load_agents
from .configuration import get_config, set_config
from .verification import create_probe_session, read_probe_result
from .expertise import discover_local_skills, select_skills

ROOT = Path.cwd()
SKILLS = Path(__file__).resolve().parent / "data" / "skills"


def _prompt_value(message:str,default:str="")->str:
    try:return input(message)
    except EOFError:return default


def _deep_doctor(root:Path)->dict:
    try:import tomllib
    except ImportError:import tomli as tomllib
    from .mcp_server import TOOLS
    from .orchestration.registry import load_agents
    skill_dirs=[p for p in SKILLS.iterdir() if p.is_dir()] if SKILLS.exists() else []
    skill_bad=[]
    for folder in skill_dirs:
        content=(folder/"SKILL.md").read_text(encoding="utf-8") if (folder/"SKILL.md").exists() else ""
        if not content.startswith("---\n") or "name:" not in content[:500] or "description:" not in content[:500]:skill_bad.append(folder.name)
    agent_rows=load_agents(); codex_root=Path(__file__).resolve().parent.parent/".codex"/"agents";codex_files=list(codex_root.glob("*.toml")) if codex_root.exists() else list((Path(__file__).parent/"data"/"codex-agents").glob("*.toml"))
    invalid_toml=[]
    for path in codex_files:
        try:
            with path.open("rb") as stream:tomllib.load(stream)
        except (OSError,tomllib.TOMLDecodeError):invalid_toml.append(path.name)
    native_bad={}; package_data=Path(__file__).resolve().parent/"data"
    native_dirs={"claude":Path(__file__).resolve().parents[1]/".claude"/"agents","antigravity":Path(__file__).resolve().parents[1]/".agents"/"agents"}
    native_rules={"claude":["tools:","permissionMode:","## Responsibilities","## Authority and boundaries","## Inputs","## Outputs","## Success criteria"],
                  "antigravity":["tools:","subagent: true","mainAgent: false","commandExecutionPolicy:","## Responsibilities","## Authority and boundaries","## Inputs","## Outputs","## Success criteria"]}
    for host,folder in native_dirs.items():
        if not folder.exists():folder=package_data/f"{host}-agents"
        files=list(folder.glob("*.md")) if folder.exists() else []
        invalid=[file.name for file in files if not all(token in file.read_text(encoding="utf-8") for token in native_rules[host])]
        if len(files)!=13:invalid.append(f"count:{len(files)}")
        native_bad[host]=invalid
    mcp_probe={"status":"FAIL","detail":"MCP server probe did not return valid responses"}
    with tempfile.TemporaryDirectory(prefix="fiola-doctor-") as temporary:
        probe_root=Path(temporary)
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}},
                  {"jsonrpc":"2.0","id":2,"method":"tools/list"},
                  {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"memory_write","arguments":{"content":"doctor probe","category":"test","source":"doctor","confidence":"confirmed"}}},
                  {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"memory_search","arguments":{"query":"doctor probe","limit":1}}}]
        env=os.environ.copy();env["FIOLA_PROJECT_ROOT"]=str(probe_root);env["PYTHONPATH"]=str(Path(__file__).resolve().parent.parent)
        try:
            result=subprocess.run([sys.executable,"-m","fiola.cli","mcp-serve"],input="\n".join(json.dumps(x) for x in requests)+"\n",cwd=probe_root,env=env,capture_output=True,text=True,timeout=10)
            messages=[json.loads(line) for line in result.stdout.splitlines() if line.strip()]
            expected={1,2,3,4};ids={m.get("id") for m in messages}
            tool_names={t["name"] for t in messages[1]["result"]["tools"]} if len(messages)>1 else set()
            result_text=json.loads(messages[3]["result"]["content"][0]["text"]) if len(messages)>3 else []
            round_trip=any(row.get("content")=="doctor probe" for row in result_text) if isinstance(result_text,list) else False
            if result.returncode==0 and expected<=ids and {"memory_write","memory_search"}<=tool_names and round_trip:
                mcp_probe={"status":"PASS","detail":"isolated stdio initialize/list + memory write/read round trip","tool_count":len(tool_names)}
            else:mcp_probe={"status":"FAIL","detail":result.stderr[-500:] or "MCP response validation failed"}
        except (OSError,subprocess.TimeoutExpired,ValueError,IndexError,KeyError,TypeError) as exc:mcp_probe={"status":"FAIL","detail":str(exc)}
    local=[{"name":"Python package","status":"PASS","detail":__version__},
           {"name":"Skills","status":"FAIL" if skill_bad else "PASS","detail":{"count":len(skill_dirs),"invalid":skill_bad}},
           {"name":"Agent catalog","status":"PASS" if len(agent_rows)==13 else "FAIL","detail":{"count":len(agent_rows)}},
           {"name":"Codex TOML agents","status":"FAIL" if invalid_toml else "PASS","detail":{"count":len(codex_files),"invalid":invalid_toml}},
           {"name":"Claude and Antigravity native agents","status":"FAIL" if any(native_bad.values()) else "PASS","detail":native_bad},
           {"name":"MCP + isolated memory","status":mcp_probe["status"],"detail":mcp_probe}]
    inventory=discover(root)
    hosts={name:{"desktop_detection":inventory["desktop_apps"][name+"_desktop"]["status"],"desktop_runtime":"NOT_VERIFIED","cli_installed":inventory["platforms"][name]["installed"],"cli_version":inventory["platforms"][name]["version"],"integration":inventory["connections"][name]} for name in ("codex","claude","antigravity")}
    return {"status":"PASS" if all(item["status"]=="PASS" for item in local) else "FAIL","local_checks":local,"platforms":hosts,"scope":"local-only-probes; desktop tool invocation remains unverified"}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fiola", description="Local-first product engineering workbench for AI coding agents")
    p.add_argument("--version", action="version", version=f"Fiola {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    n = sub.add_parser("new", help="Start a new product discovery and build workflow")
    n.add_argument("brief", nargs="?", default="New product; discover requirements with the user and record assumptions.")
    n.add_argument("--brief", dest="brief_option", help="Short product description")
    n.add_argument("--name", help="Project name")
    for name, helptext in [("analyze","Analyze an existing codebase"),("backend-only","Plan and build backend scope"),("frontend-only","Plan and build frontend scope"),("redesign","Plan and implement a UX/UI redesign"),("reference","Analyze a reference URL"),("feature","Plan and implement a feature"),("audit","Audit and fix quality issues")]:
        q = sub.add_parser(name, help=helptext)
        if name in {"analyze", "backend-only", "frontend-only", "audit"}:
            q.add_argument("request", nargs="?", default="Inspect this project and report evidence-backed findings.")
            q.add_argument("--target", default=".", help="Path to inspect (default: current directory)")
        else:
            q.add_argument("request", nargs="+", help="Short task description or URL plus context")
            q.add_argument("--target", default=".", help="Path to inspect (default: current directory)")
    mem = sub.add_parser("memory", help="Search, update, or move local project memory")
    mem.add_argument("--scope",choices=["project","global"],default="project",help="Choose project-local or user-wide memory")
    ms = mem.add_subparsers(dest="memory_command", required=True)
    a = ms.add_parser("add"); a.add_argument("content"); a.add_argument("--category", default="project"); a.add_argument("--source", default="user"); a.add_argument("--confidence", default="confirmed")
    q = ms.add_parser("search"); q.add_argument("query", nargs="?", default=""); q.add_argument("--category"); q.add_argument("--limit", type=int, default=50)
    u = ms.add_parser("update"); u.add_argument("id",type=int); u.add_argument("content"); u.add_argument("--category"); u.add_argument("--source"); u.add_argument("--confidence")
    e = ms.add_parser("export"); e.add_argument("path", nargs="?", default=".fiola/memory-export.json")
    i = ms.add_parser("import"); i.add_argument("path")
    rs = ms.add_parser("research-store", help="Cache verified research with sources and an expiry")
    rs.add_argument("query"); rs.add_argument("summary"); rs.add_argument("--source", action="append", required=True); rs.add_argument("--ttl-days", type=int, default=30)
    rq = ms.add_parser("research-search", help="Find non-expired source-backed research")
    rq.add_argument("query", nargs="?", default=""); rq.add_argument("--limit", type=int, default=3)
    sub.add_parser("status", help="Show saved workflows")
    sk = sub.add_parser("skills", help="Discover, inspect or select task-specific local skills"); sk.add_argument("action", choices=["list", "validate", "audit", "discover", "select"], nargs="?", default="list"); sk.add_argument("query", nargs="*"); sk.add_argument("--agent"); sk.add_argument("--mode",choices=["implementation","new","research","audit","redesign","backend","frontend","feature"],default="implementation"); sk.add_argument("--source",help="Inspect a public GitHub skill repository without installing it"); sk.add_argument("--max-candidates",type=int,default=8)
    doctor=sub.add_parser("doctor", help="Check local runtime and platform setup"); doctor.add_argument("--deep",action="store_true",help="Run local MCP, catalog, memory and config probes in an isolated temporary project")
    sub.add_parser("integrations", help="Detect installed platforms and available capabilities")
    verify=sub.add_parser("verify",help="Verify a live host integration with a one-time MCP challenge")
    verify.add_argument("--interactive",action="store_true",help="Print a nonce challenge for the host app and wait for its Fiola MCP call")
    verify.add_argument("--platform",choices=["codex","antigravity","claude"],default="codex")
    verify.add_argument("--timeout",type=int,default=600,help="Seconds to wait for the host tool call (30–900)")
    setup = sub.add_parser("setup", help="Interactive setup wizard for native integrations")
    setup.add_argument("--scope", choices=["project","global","both"])
    setup.add_argument("--platforms", nargs="+", choices=["codex","claude","antigravity"])
    setup.add_argument("--skills",nargs="*",help="Install all skills by default, or only these skill slugs")
    setup.add_argument("--agents",nargs="*",help="Install all agents by default, or only these Fiola agent IDs")
    setup.add_argument("--disable-mcp",action="store_true",help="Do not configure Fiola's MCP server")
    setup.add_argument("--memory-scope",choices=["none","project","global","both"],help="Initialize local SQLite memory at the selected scope (default: project)")
    setup.add_argument("--permissions",choices=["read_only","plan_approve","assisted","autonomous"])
    setup.add_argument("--install", action="store_true", help="Apply the selected integration changes")
    conn = sub.add_parser("connect", help="Connect Fiola to a native host")
    conn.add_argument("platform", choices=["codex","claude","antigravity"]); conn.add_argument("--scope", choices=["project","global"],default="project"); conn.add_argument("--skills",nargs="*",help="Select skill slugs; omitted means all"); conn.add_argument("--agents",nargs="*",help="Select Fiola agent IDs; omitted means all"); conn.add_argument("--disable-mcp",action="store_true"); conn.add_argument("--yes", action="store_true", help="Confirm writing platform configuration")
    disc = sub.add_parser("disconnect", help="Remove Fiola-owned native integration files")
    disc.add_argument("platform", choices=["codex","claude","antigravity"]); disc.add_argument("--scope", choices=["project","global"],default="project"); disc.add_argument("--yes", action="store_true"); disc.add_argument("--force", action="store_true")
    repair = sub.add_parser("repair", help="Recreate or restore Fiola-owned integration files")
    repair.add_argument("platform", choices=["codex","claude","antigravity"]); repair.add_argument("--scope", choices=["project","global"],default="project"); repair.add_argument("--yes", action="store_true"); repair.add_argument("--force",action="store_true",help="Back up changed Fiola-owned files, then restore generated versions")
    agents = sub.add_parser("agents", help="List and inspect specialist agent definitions")
    ags = agents.add_subparsers(dest="agents_command",required=True); ags.add_parser("list")
    ag = ags.add_parser("get"); ag.add_argument("agent_id")
    team = sub.add_parser("team", help="Plan or run real specialist coding-agent sessions")
    ts = team.add_subparsers(dest="team_command",required=True)
    tp = ts.add_parser("plan"); tp.add_argument("task"); tp.add_argument("--mode",choices=["new","research","audit","redesign","backend","frontend","feature"],default="new"); tp.add_argument("--agents",nargs="+")
    tr = ts.add_parser("run"); tr.add_argument("task"); tr.add_argument("--provider",choices=["codex","claude","antigravity"]); tr.add_argument("--mode",choices=["new","research","audit","redesign","backend","frontend","feature"],default="new"); tr.add_argument("--agents",nargs="+"); tr.add_argument("--max-parallel",type=int); tr.add_argument("--timeout",type=int,default=900); tr.add_argument("--write",action="store_true",help="Allow one selected agent to write inside the project workspace")
    tr.add_argument("--write-scope",choices=["frontend-only","backend-only","admin-only","full"],help="Record the intended change scope; restricted scopes require --write-path")
    tr.add_argument("--write-path",action="append",dest="write_paths",help="Allow promotion only from this project-relative path (repeatable). Agent runs in a disposable copy.")
    tr.add_argument("--context-token-budget",type=int,help="Approximate shared project-context budget (100–50000)"); tr.add_argument("--agent-context-token-budget",type=int,help="Approximate per-agent context budget (100–100000)")
    tr.add_argument("--retries",type=int,default=0,help="Retry failed/time-out agent sessions (0–2; retries can incur provider usage)"); tr.add_argument("--codex-windows-sandbox",choices=["mxc"],help="Temporarily set Codex windows.sandbox for this Agent run; does not edit config.toml")
    tre=ts.add_parser("resume",help="Start a continuation run for unfinished agents from a prior team run"); tre.add_argument("run_id"); tre.add_argument("--provider",choices=["codex","claude","antigravity"]); tre.add_argument("--max-parallel",type=int); tre.add_argument("--timeout",type=int,default=900); tre.add_argument("--retries",type=int,default=0)
    sub.add_parser("mcp-serve",help="Run the local Fiola MCP server over stdio")
    uninstall=sub.add_parser("uninstall",help="Disconnect Fiola integrations; optionally remove the Python package"); uninstall.add_argument("--scope",choices=["project","global","both"],default="both"); uninstall.add_argument("--platforms",nargs="+",choices=["codex","claude","antigravity"]); uninstall.add_argument("--package",action="store_true",help="Also remove the fiola-studio Python package after integrations disconnect cleanly"); uninstall.add_argument("--yes",action="store_true")
    cfg=sub.add_parser("config",help="View or update Fiola-only configuration")
    cgs=cfg.add_subparsers(dest="config_command",required=True); cg=cgs.add_parser("show"); cg.add_argument("--scope",choices=["project","global"],default="project")
    cs=cgs.add_parser("set"); cs.add_argument("key"); cs.add_argument("value"); cs.add_argument("--scope",choices=["project","global"],default="project")
    visual = sub.add_parser("visual",help="Capture browser screenshots and responsive layout checks")
    vs=visual.add_subparsers(dest="visual_command",required=True); vc=vs.add_parser("capture"); vc.add_argument("url"); vc.add_argument("--widths",nargs="+",type=int); vc.add_argument("--max-pages",type=int,default=20); vc.add_argument("--allow-remote",action="store_true"); vc.add_argument("--browser",choices=["chromium","chrome","msedge"],default="chromium")
    design=sub.add_parser("design",help="Retrieve design knowledge, plan creative direction and run Design Gym practice")
    ds=design.add_subparsers(dest="design_command",required=True)
    ds.add_parser("catalog",help="Show the registered design knowledge coverage")
    dk=ds.add_parser("knowledge",help="Retrieve compact, task-relevant design knowledge");dk.add_argument("query",nargs="+");dk.add_argument("--limit",type=int,default=5)
    dc=ds.add_parser("classify",help="Classify product, interface, layout, navigation and style axes separately");dc.add_argument("brief",nargs="+")
    dd=ds.add_parser("direction",help="Create an evidence-aware Creative Direction decision scaffold");dd.add_argument("brief",nargs="+");dd.add_argument("--alternatives",type=int,choices=[1,2,3],default=1)
    ds.add_parser("rubric",help="Show the evidence-backed design evaluation rubric")
    ds.add_parser("sources",help="List verified knowledge sources and their usage limits")
    db=ds.add_parser("benchmark",help="Run the isolated taxonomy holdout benchmark");db.add_argument("--save",action="store_true",help="Save results under .fiola/design-gym/benchmarks/")
    dr=ds.add_parser("reference-add",help="Register design reference metadata from a JSON file; assets require explicit rights")
    dr.add_argument("metadata_json")
    library=ds.add_parser("library",help="Initialize, inspect and search the local rights-aware global visual library")
    ls=library.add_subparsers(dest="library_command",required=True)
    ls.add_parser("init",help="Create the per-user library and seed reviewed source metadata")
    ls.add_parser("stats",help="Show indexed sources, assets, rights and storage use")
    lq=ls.add_parser("search",help="Search individually rights-verified assets");lq.add_argument("query",nargs="+");lq.add_argument("--category",choices=["visual_inspiration","implementation_reference","research_dataset"]);lq.add_argument("--limit",type=int,default=3)
    lsrc=ls.add_parser("sources",help="List registered sources and rights-review status");lsrc.add_argument("--category",choices=["visual_inspiration","implementation_reference","research_dataset"]);lsrc.add_argument("--status",choices=["approved","link_only","quarantined","restricted"])
    lsa=ls.add_parser("source-add",help="Register source metadata from a JSON file");lsa.add_argument("metadata_json")
    lia=ls.add_parser("asset-add",help="Import one local image or implementation file after per-asset rights verification");lia.add_argument("image_path");lia.add_argument("metadata_json")
    ld=ls.add_parser("download",help="Download one direct image only after item-level rights review and expected SHA-256 are supplied");ld.add_argument("source_id");ld.add_argument("url");ld.add_argument("expected_sha256");ld.add_argument("metadata_json");ld.add_argument("--retries",type=int,choices=[0,1,2],default=2)
    lj=ls.add_parser("queue",help="Queue a source URL for manual per-asset rights review");lj.add_argument("source_id");lj.add_argument("url")
    pref=ds.add_parser("preference-add",help="Save an explicitly supplied project-scoped design preference")
    pref.add_argument("category",choices=["typography","colors","layout","composition","density","visual_style","ux","originality","brand_identity","other","unspecified"])
    pref.add_argument("statement",nargs="+");pref.add_argument("--reason")
    gym=ds.add_parser("gym",help="Practice, submit and evaluate design challenges");gs=gym.add_subparsers(dest="gym_command",required=True)
    gl=gs.add_parser("list");gl.add_argument("--category",choices=["recognition","analysis","reinterpretation","original_creation","criticism","advanced_challenge"])
    gs.add_parser("curriculum")
    gs.add_parser("progress")
    gstart=gs.add_parser("start");gstart.add_argument("exercise_id")
    grun=gs.add_parser("run",help="Run one exercise through Fiola with one writable agent in its isolated attempt workspace")
    grun.add_argument("exercise_id");grun.add_argument("--provider",choices=["codex","claude","antigravity"]);grun.add_argument("--agent",default="fiola_ui_designer");grun.add_argument("--timeout",type=int,default=900);grun.add_argument("--codex-windows-sandbox",choices=["mxc"])
    gsubmit=gs.add_parser("submit");gsubmit.add_argument("attempt_id");gsubmit.add_argument("submission_file")
    geval=gs.add_parser("evaluate");geval.add_argument("attempt_id");geval.add_argument("assessment_json")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    root = Path.cwd().resolve()
    try:
        if args.command == "verify":
            if not args.interactive:
                raise ValueError("Use `fiola verify --interactive` to create a one-time live-host challenge.")
            challenge=create_probe_session(root,args.platform,args.timeout)
            print("Fiola live integration challenge created. In the selected desktop app, invoke the fiola_integration_probe MCP tool with exactly these arguments:")
            print(json.dumps({"session_id":challenge["session_id"],"nonce":challenge["nonce"],"platform":challenge["platform"]},indent=2))
            print("This probe writes only to a temporary Fiola verification workspace, which it removes after the check. Do not call memory_write for this verification.")
            print(f"Waiting up to {challenge['timeout_seconds']} seconds. Result: {challenge['result_path']}",flush=True)
            deadline=time.monotonic()+challenge["timeout_seconds"]
            while time.monotonic()<deadline:
                result=read_probe_result(root,challenge["session_id"],challenge["nonce"])
                if result is not None:
                    print(json.dumps(result,indent=2,ensure_ascii=False))
                    return 0 if result["status"]=="PASS" else 1
                time.sleep(1)
            print(json.dumps({"status":"BLOCKED","reason":"No matching MCP tool call arrived before the challenge expired.","session_id":challenge["session_id"],"platform":challenge["platform"],"result_path":challenge["result_path"]},indent=2))
            return 2
        if args.command == "new":
            ensure_project(root, args.name)
            request = args.brief_option or args.brief
            if args.name: request = f"Project name: {args.name}\n\n{request}"
            run_id, run_dir, artifact = create_work(root, "new", request)
            print(f"Fiola initialized: {root / '.fiola' / 'project.json'}")
            print(f"Discovery brief: {artifact}")
            print(f"Run: {run_id}. Ask your coding agent to read the brief and continue through implementation and verification.")
            return 0
        if args.command in {"analyze", "backend-only", "frontend-only", "audit", "redesign", "reference", "feature"}:
            request = args.request if isinstance(args.request, str) else " ".join(args.request)
            target = Path(args.target)
            run_id, run_dir, artifact = create_work(root, args.command, request, target)
            print(f"Fiola {args.command} run created: {run_id}")
            print(f"Read the task brief: {artifact}")
            print(f"Progress directory: {run_dir}")
            return 0
        if args.command == "memory":
            memroot=Path.home() if args.scope=="global" else root
            ensure_project(memroot)
            if args.memory_command == "research-store":
                from .research import store as research_store
                result=research_store(memroot,args.query,args.summary,args.source,args.ttl_days)
                print(json.dumps(result,indent=2,ensure_ascii=False))
            elif args.memory_command == "research-search":
                from .research import search as research_search
                print(json.dumps(research_search(memroot,args.query,args.limit),indent=2,ensure_ascii=False))
            elif args.memory_command == "add":
                row_id, changed = memory_add(memroot, args.content, args.category, args.source, args.confidence)
                print(f"Memory #{row_id} {'saved' if changed else 'already present'} (secrets scrubbed).")
            elif args.memory_command == "search":
                rows = memory_search(memroot, args.query, args.category, max(1, min(args.limit, 1000)))
                if not rows: print("No matching memories.")
                for row in rows: print(f"[{row['category']}] {row['content']} — {row['source']} / {row['confidence']} / {row['updated_at']}")
            elif args.memory_command == "update":
                from .memory import update as update_memory
                changed=update_memory(memroot,args.id,args.content,args.category,args.source,args.confidence)
                if not changed:raise ValueError(f"Memory #{args.id} not found")
                print(f"Memory #{args.id} updated; previous version retained.")
            elif args.memory_command == "export":
                count = memory_export(memroot, Path(args.path)); print(f"Exported {count} memories to {Path(args.path)}")
            else:
                count = import_file(memroot, Path(args.path)); print(f"Imported {count} memories from {args.path}")
            return 0
        if args.command == "status":
            ensure_project(root)
            runs = status(root)
            if not runs: print("No workflow runs yet.")
            for run in runs:
                print(f"{run['id']}  {run['kind']}  {run['status']}  {run.get('request','')[:100]}")
            return 0
        if args.command == "skills":
            if args.action in {"audit", "discover"}:
                if args.action=="discover" and args.source:
                    from .expertise import inspect_github_skill_source
                    task=" ".join(args.query).strip()
                    if not task:raise ValueError("External discovery requires a task query after the action")
                    result=inspect_github_skill_source(args.source,task,root,args.max_candidates)
                    print(json.dumps(result,indent=2,ensure_ascii=False));return 0
                rows=discover_local_skills(root)
                print(json.dumps({"count":len(rows),"index":str(root/".fiola"/"cache"/"skills-index.json"),"skills":rows},indent=2,ensure_ascii=False))
                return 0
            if args.action == "select":
                task=" ".join(args.query).strip()
                if not task:raise ValueError("`fiola skills select` requires a task description")
                agent=get_agent(args.agent) if args.agent else None
                context=__import__("fiola.context",fromlist=["build_project_context"]).build_project_context(root,task)
                result=select_skills(task,agent.skills if agent else (),context["project_scale"],args.mode,project_root=root)
                compact={"task_tags":result["task_tags"],"project_scale":result["project_scale"],"stage":result["stage"],
                         "selection_policy":result["selection_policy"],"selected_estimated_tokens_not_actual":result["selected_estimated_tokens_not_actual"],
                         "selected":[{k:v for k,v in row.items() if k!="instructions"} for row in result["selected"]]}
                print(json.dumps(compact,indent=2,ensure_ascii=False));return 0
            folders = sorted(p for p in SKILLS.iterdir() if p.is_dir()) if SKILLS.exists() else []
            invalid = []
            for folder in folders:
                skill = folder / "SKILL.md"
                valid = skill.exists() and skill.read_text(encoding="utf-8").startswith("---\n") and "name:" in skill.read_text(encoding="utf-8")[:500] and "description:" in skill.read_text(encoding="utf-8")[:500]
                print(f"{'OK' if valid else 'INVALID'}  {folder.name}")
                if not valid: invalid.append(folder.name)
            print(f"{len(folders)} skills found.")
            return 1 if args.action == "validate" and invalid else 0
        if args.command == "doctor":
            ensure_project(root)
            data = inspect_project(root)
            integrations = discover(root)
            print(f"Python: {sys.version.split()[0]} (requires >=3.10)")
            print(f"SQLite: available")
            print(f"Project metadata: {root / '.fiola' / 'project.json'}")
            print(f"Codex CLI: {'detected' if integrations['platforms']['codex']['installed'] else 'not detected'}")
            print(f"Claude Code CLI: {'detected' if integrations['platforms']['claude']['installed'] else 'not detected'}")
            print(f"Antigravity CLI: {'detected' if integrations['platforms']['antigravity']['installed'] else 'not detected'}")
            print(f"Files inventoried: {data['file_count']}")
            print(f"Playwright: {'installed' if integrations['tools']['playwright']['installed'] else 'not installed'}")
            print("No vendor API calls are made. Installed files are not proof of host discovery; use the host's own status UI/command.")
            if args.deep:
                report=_deep_doctor(root);print(json.dumps(report,indent=2,ensure_ascii=False));return 0 if report["status"]=="PASS" else 1
            return 0
        if args.command == "integrations":
            print(json.dumps(discover(root),indent=2,ensure_ascii=False)); return 0
        if args.command == "config":
            if args.config_command=="show":print(json.dumps(get_config(args.scope,root),indent=2,ensure_ascii=False))
            else:
                try:value=json.loads(args.value)
                except json.JSONDecodeError:value=args.value
                print(json.dumps(set_config(args.key,value,args.scope,root),indent=2,ensure_ascii=False))
            return 0
        if args.command == "setup":
            inventory=discover(root); print(json.dumps(inventory,indent=2,ensure_ascii=False))
            if not sys.stdin.isatty() and (not args.scope or not args.platforms):
                raise ValueError("Non-interactive setup requires --scope and --platforms; use --install to apply changes.")
            scope=args.scope or (_prompt_value("Install scope [project/global] (project): ","project").strip() or "project")
            platforms=args.platforms or _prompt_value("Platforms [codex claude antigravity] (space separated): ","").strip().split()
            if not platforms: platforms=[name for name in ["codex","claude","antigravity"] if inventory["platforms"][name]["installed"]]
            if not platforms: raise ValueError("No platforms selected; use --platforms to choose a target.")
            selected_skills=args.skills;selected_agents=args.agents
            if sys.stdin.isatty() and selected_skills is None:
                value=_prompt_value("Skills [all/none/comma-separated names] (all): ","all").strip()
                selected_skills=[] if value.casefold()=="none" else ([x.strip() for x in value.split(",") if x.strip()] if value and value.casefold()!="all" else None)
            if sys.stdin.isatty() and selected_agents is None:
                print("Agent IDs: "+", ".join(agent.id for agent in load_agents()))
                value=_prompt_value("Agents [all/none/comma-separated IDs] (all): ","all").strip()
                selected_agents=[] if value.casefold()=="none" else ([x.strip() for x in value.split(",") if x.strip()] if value and value.casefold()!="all" else None)
            memory_scope=args.memory_scope
            if memory_scope is None:
                memory_scope=(_prompt_value("Initialize SQLite memory [none/project/global/both] (project): ","project").strip().casefold() or "project") if sys.stdin.isatty() else "project"
            if memory_scope not in {"none","project","global","both"}:raise ValueError("Memory scope must be none, project, global or both")
            scopes=["project","global"] if scope=="both" else [scope]
            previews=[preview_integration(platform,selected_scope,root,selected_skills,selected_agents,not args.disable_mcp) for selected_scope in scopes for platform in platforms]
            memory_paths=[] if memory_scope=="none" else ([str(root/".fiola"/"memory.sqlite3")] if memory_scope in {"project","both"} else [])+([str(Path.home()/".fiola"/"memory.sqlite3")] if memory_scope in {"global","both"} else [])
            print(json.dumps({"phase":"preview","permissions":args.permissions or "plan_approve","memory":{"scope":memory_scope,"paths_to_initialize":memory_paths},"previews":previews},indent=2,ensure_ascii=False))
            if not args.install:
                print("Dry run only. No configuration was changed. Review the preview, then repeat with --install.")
                return 1 if any(item["status"]!="READY_TO_APPLY" for item in previews) else 0
            outcomes=[]
            for selected_scope in scopes:
                for platform in platforms:
                    try:outcomes.append(connect_integration(platform,selected_scope,root,selected_skills,selected_agents,not args.disable_mcp))
                    except (OSError,ValueError,RuntimeError) as exc:outcomes.append({"platform":platform,"scope":selected_scope,"status":"failed","error":str(exc)})
            if all(row.get("status")!="failed" for row in outcomes):
                if memory_scope in {"project","both"}:connect_memory(root).close()
                if memory_scope in {"global","both"}:connect_memory(Path.home()).close()
            if args.permissions and all(row.get("status")!="failed" for row in outcomes):
                for selected_scope in scopes:set_config("permissions.mode",args.permissions,selected_scope,root)
            connection_ok=all(row.get("status")!="failed" for row in outcomes)
            memory_status="not_requested" if memory_scope=="none" else "initialized" if connection_ok else "not_initialized_due_to_connection_failure"
            print(json.dumps({"connections":outcomes,"memory":{"scope":memory_scope,"status":memory_status},"permissions":args.permissions or "unchanged"},indent=2,ensure_ascii=False)); return 1 if not connection_ok else 0
        if args.command in {"connect","repair"}:
            if not args.yes: raise ValueError("This writes platform integration files. Review the target, then rerun with --yes.")
            if args.command=="repair":result=repair_integration(args.platform,args.scope,root,args.force)
            else:
                result=preview_integration(args.platform,args.scope,root,args.skills,args.agents,not args.disable_mcp)
                print(json.dumps({"phase":"preview","plan":result},indent=2,ensure_ascii=False))
                if result["status"]!="READY_TO_APPLY":raise ValueError("Integration preview has conflicts; resolve them before applying.")
                result=connect_integration(args.platform,args.scope,root,args.skills,args.agents,not args.disable_mcp)
            print(json.dumps(result,indent=2,ensure_ascii=False)); return 0
        if args.command == "disconnect":
            if not args.yes: raise ValueError("This removes Fiola-owned integration files. Rerun with --yes to confirm.")
            result=disconnect_integration(args.platform,args.scope,root,args.force)
            print(json.dumps(result,indent=2,ensure_ascii=False)); return 0 if result["status"] in {"disconnected","not_connected"} else 1
        if args.command == "agents":
            if args.agents_command=="list":
                for agent in load_agents():print(f"{agent.id}\t{agent.description}")
            else:
                agent=get_agent(args.agent_id); print(f"# {agent.name}\n\n{agent.description}\n\n{agent.instructions}")
            return 0
        if args.command == "team":
            if args.team_command=="plan":
                print(json.dumps(plan_team(args.task,args.mode,args.agents,root=root),indent=2,ensure_ascii=False)); return 0
            if args.team_command=="resume":
                cfg=get_config("project",root);state=resume_team(root,args.run_id,args.provider or cfg.get("agents",{}).get("provider","codex"),args.max_parallel if args.max_parallel is not None else cfg.get("agents",{}).get("max_parallel",1),args.timeout,args.retries)
                print(f"Team continuation {state['id']}: {state['status']} (from {state['resumed_from']})");print(f"Report: {state['report']}")
                return 0 if state["status"]=="completed" else 1
            if args.write and len(args.agents or [])!=1: raise ValueError("Write mode requires exactly one explicit --agents ID. Parallel research is read-only.")
            cfg=get_config("project",root)
            permission=cfg.get("permissions",{}).get("mode","plan_approve")
            if args.write and permission=="read_only":raise ValueError("Fiola is configured read_only. Change permissions.mode before requesting --write.")
            if args.codex_windows_sandbox and args.provider not in {None,"codex"}:raise ValueError("--codex-windows-sandbox can only be used with the Codex provider")
            if args.write_paths:
                if not args.write:raise ValueError("--write-path requires --write")
                if len(args.agents or [])!=1:raise ValueError("Scoped writes require exactly one explicit --agents ID")
                from .policy import execute_scoped
                result=execute_scoped(root,args.task,args.agents[0],args.write_scope or "full",args.write_paths,
                                      args.provider or cfg.get("agents",{}).get("provider","codex"),args.timeout,args.codex_windows_sandbox)
                print(json.dumps(result,indent=2,ensure_ascii=False,default=str))
                return 0 if result.get("status")=="completed" and result.get("promotion",{}).get("status")=="promoted" else 1
            if args.write_scope and args.write_scope!="full":raise ValueError("Restricted write scopes require one or more --write-path values")
            state=run_team(root,args.task,args.provider or cfg.get("agents",{}).get("provider","codex"),args.mode,args.agents,args.max_parallel if args.max_parallel is not None else cfg.get("agents",{}).get("max_parallel",1),args.timeout,args.write,args.retries,args.codex_windows_sandbox,args.context_token_budget,args.agent_context_token_budget)
            print(f"Team run {state['id']}: {state['status']}")
            print(f"Report: {state['report']}")
            for result in state["results"]:print(f"{result['agent']}: {result['status']}")
            return 0 if state["status"]=="completed" else 1
        if args.command == "mcp-serve":
            from .mcp_server import serve
            serve(); return 0
        if args.command == "visual":
            from .visual import capture
            report=capture(root,args.url,args.widths,args.allow_remote,args.browser,max_pages=args.max_pages)
            print(json.dumps(report,indent=2,ensure_ascii=False)); return 0 if report.get("status")=="PASS" else 1
        if args.command == "design":
            from .design import (add_design_preference, build_creative_direction_brief,
                design_catalog_summary, design_evaluation_rubric, design_gym_progress,
                list_curriculum, list_exercises, list_reference_sources, record_exercise_evaluation,
                record_exercise_result, register_design_reference, retrieve_design_knowledge,
                run_design_taxonomy_benchmark, start_exercise, submit_exercise_text)
            if args.design_command == "library":
                from .visual_library import add_source, download_asset, import_asset, initialize, list_sources, queue_source, search as search_visual_library, stats as visual_library_stats
                if args.library_command == "init": result=initialize()
                elif args.library_command == "stats": result=visual_library_stats()
                elif args.library_command == "search": result=search_visual_library(None," ".join(args.query),category=args.category,limit=args.limit)
                elif args.library_command == "sources": result=list_sources(None,category=args.category,status=args.status)
                elif args.library_command == "source-add": result=add_source(None,json.loads(Path(args.metadata_json).read_text(encoding="utf-8")))
                elif args.library_command == "asset-add": result=import_asset(None,Path(args.image_path),json.loads(Path(args.metadata_json).read_text(encoding="utf-8")))
                elif args.library_command == "download": result=download_asset(None,args.source_id,args.url,args.expected_sha256,json.loads(Path(args.metadata_json).read_text(encoding="utf-8")),retries=args.retries)
                else: result=queue_source(None,args.source_id,args.url)
            elif args.design_command == "catalog":
                result=design_catalog_summary()
            elif args.design_command == "knowledge":
                result=retrieve_design_knowledge(" ".join(args.query),args.limit)
            elif args.design_command == "classify":
                from .design import classify_design_request
                result=classify_design_request(" ".join(args.brief))
            elif args.design_command == "direction":
                result=build_creative_direction_brief(" ".join(args.brief),args.alternatives)
            elif args.design_command == "rubric":
                result=design_evaluation_rubric()
            elif args.design_command == "sources":
                result=list_reference_sources()
            elif args.design_command == "benchmark":
                result=run_design_taxonomy_benchmark()
                if args.save:
                    stamp=time.strftime("%Y%m%d-%H%M%S",time.gmtime())
                    destination=root/".fiola"/"design-gym"/"benchmarks"/f"{stamp}.json"
                    destination.parent.mkdir(parents=True,exist_ok=True)
                    destination.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
                    result["artifact"]=str(destination.relative_to(root)).replace("\\","/")
            elif args.design_command == "reference-add":
                metadata=json.loads(Path(args.metadata_json).read_text(encoding="utf-8"))
                result=register_design_reference(root,metadata)
            elif args.design_command == "preference-add":
                result=add_design_preference(root,args.category," ".join(args.statement),args.reason)
            elif args.design_command == "gym":
                if args.gym_command == "list":
                    result=list_exercises(args.category)
                elif args.gym_command == "curriculum":
                    result=list_curriculum()
                elif args.gym_command == "progress":
                    result=design_gym_progress(root)
                elif args.gym_command == "start":
                    result=start_exercise(root,args.exercise_id)
                elif args.gym_command == "submit":
                    submission=Path(args.submission_file).read_text(encoding="utf-8")
                    result=submit_exercise_text(root,args.attempt_id,submission)
                elif args.gym_command == "evaluate":
                    assessment=json.loads(Path(args.assessment_json).read_text(encoding="utf-8"))
                    result=record_exercise_evaluation(root,args.attempt_id,assessment)
                else:
                    cfg=get_config("project",root)
                    provider=args.provider or cfg.get("agents",{}).get("provider","codex")
                    if provider!="codex" and args.codex_windows_sandbox:
                        raise ValueError("--codex-windows-sandbox can only be used with the Codex provider")
                    agent=get_agent(args.agent)
                    from .design import _load
                    exercise=next((row for row in _load("curriculum")["exercises"] if row["id"]==args.exercise_id),None)
                    if exercise is None:raise ValueError(f"Unknown design exercise: {args.exercise_id}")
                    permission=cfg.get("permissions",{}).get("mode","plan_approve")
                    if permission=="read_only":raise ValueError("Fiola is configured read_only; Design Gym execution requires a writable isolated attempt workspace")
                    attempt=start_exercise(root,args.exercise_id)
                    task=(f"Complete the Design Gym challenge in this isolated attempt workspace. Read DESIGN_BRIEF.md, "
                          f"then create the requested runnable deliverable and any requested notes only inside this workspace. "
                          f"Do not modify files outside this workspace.\n\n{exercise['brief']}\n\n"
                          f"Acceptance rubric: {json.dumps(exercise['rubric'],ensure_ascii=False)}")
                    state=run_team(Path(attempt["workspace"]),task,provider,"redesign",[agent.id],1,args.timeout,True,0,args.codex_windows_sandbox)
                    raw_results=[]
                    for row in state.get("results",[]):
                        result_path=Path(attempt["workspace"])/".fiola"/"runs"/state["id"]/"results"/f"{row['agent']}.json"
                        if result_path.is_file():raw_results.append(json.loads(result_path.read_text(encoding="utf-8")))
                    if not raw_results:
                        raw_results=[{"agent":agent.id,"status":"failed","error":"Fiola team result artifact missing"}]
                    recorded=record_exercise_result(root,attempt["attempt_id"],{**state,"results":raw_results})
                    result={"attempt_id":attempt["attempt_id"],"status":recorded["status"],"training_type":recorded["training_type"],
                            "agent_id":agent.id,"provider":provider,"orchestration_run_id":state["id"],
                            "attempt_directory":attempt["attempt_directory"],"workspace":attempt["workspace"],
                            "submission_path":recorded.get("submission_path"),"agent_results":recorded.get("agent_results",[]),
                            "report_path":state.get("report"),"note":"Practice execution only; no model weights or user memory were updated."}
                # For run command, `result` already contains a concise execution receipt.
            print(json.dumps(result,indent=2,ensure_ascii=False)); return 0 if not isinstance(result,dict) or result.get("status") not in {"FAILED","failed","blocked"} else 1
        if args.command=="uninstall":
            if not args.yes:raise ValueError("This disconnects native platform integrations. Review the targets, then rerun with --yes.")
            scopes=["project","global"] if args.scope=="both" else [args.scope];platforms=args.platforms or ["codex","claude","antigravity"];outcomes=[]
            for selected_scope in scopes:
                for platform in platforms:
                    try:outcomes.append(disconnect_integration(platform,selected_scope,root))
                    except (OSError,ValueError,RuntimeError) as exc:outcomes.append({"platform":platform,"scope":selected_scope,"status":"failed","error":str(exc)})
            failed=any(row.get("status") not in {"disconnected","not_connected"} for row in outcomes)
            package="still_installed"
            if args.package and not failed:
                removal=subprocess.run([sys.executable,"-m","pip","uninstall","-y","fiola-studio"],capture_output=True,text=True)
                package="removed" if removal.returncode==0 else "failed"
                if removal.returncode:print(removal.stderr[-1000:],file=sys.stderr)
            print(json.dumps({"integrations":outcomes,"package":package,"project_memory":"preserved","global_memory":"preserved","backup_policy":"Fiola memory and history are retained; integration config backups remain under .fiola/integrations/backups."},indent=2,ensure_ascii=False))
            return 1 if failed or package=="failed" else 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"fiola: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
