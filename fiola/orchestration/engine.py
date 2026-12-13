"""Plan and execute independent specialist sessions with bounded concurrency."""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .registry import get_agent, load_agents
from .runtime import RunnerError, run_agent
from ..core import ensure_project
from ..memory import scrub
from ..configuration import get_config
from ..context import prepare_task_context, resolve_context_budgets, _configured_budget_strategy
from ..expertise import select_skills
from ..quality import assess_execution

ROUTES = {
    "new": ["fiola_product_researcher", "fiola_market_researcher", "fiola_ux_researcher"],
    "research": ["fiola_market_researcher", "fiola_backend_researcher", "fiola_ux_researcher"],
    "audit": ["fiola_independent_reviewer", "fiola_security_reviewer", "fiola_qa_engineer"],
    "redesign": ["fiola_ux_researcher", "fiola_ux_designer", "fiola_ui_designer", "fiola_independent_reviewer"],
    "backend": ["fiola_backend_researcher", "fiola_backend_architect", "fiola_security_reviewer"],
    "frontend": ["fiola_ux_designer", "fiola_frontend_architect", "fiola_qa_engineer"],
    "feature": ["fiola_backend_researcher", "fiola_frontend_architect", "fiola_qa_engineer"],
}


def select_agents(task: str, mode: str, project_scale: str = "large") -> tuple[list[str], str]:
    """Choose the smallest specialist set justified by scope and project complexity."""
    text = task.casefold()
    backend_terms = ("backend", "api", "database", "database", "schema", "migration", "server", "endpoint", "auth", "permission", "payment", "integration")
    frontend_terms = ("frontend", "front-end", "ui", "ux", "page", "screen", "responsive", "design", "accessibility", "browser")
    risky_terms = ("auth", "security", "permission", "payment", "personal data", "tenant", "credential")
    asks_for_tests = any(word in text for word in ("test", "verify", "verification", "acceptance", "qa", "regression"))
    if mode == "new":
        selected = ["fiola_product_researcher"]
        if any(word in text for word in ("interface", "ux", "user journey", "website", "app")):
            selected.append("fiola_ux_researcher")
        if any(word in text for word in backend_terms):
            selected.append("fiola_backend_researcher")
        if any(word in text for word in frontend_terms):
            selected.append("fiola_frontend_architect")
        if asks_for_tests:
            selected.append("fiola_qa_engineer")
        if any(word in text for word in risky_terms):
            selected.append("fiola_security_reviewer")
        if any(word in text for word in ("compare technology", "latest", "market research", "external service")):
            selected.append("fiola_market_researcher")
    elif mode == "research":
        selected = ["fiola_backend_researcher"]
        if any(word in text for word in frontend_terms): selected.append("fiola_ux_researcher")
        if any(word in text for word in ("market", "latest", "compare", "pricing")): selected.append("fiola_market_researcher")
    elif mode == "audit":
        selected = ["fiola_independent_reviewer"]
        if any(word in text for word in risky_terms): selected.append("fiola_security_reviewer")
        if asks_for_tests: selected.append("fiola_qa_engineer")
    elif mode == "redesign":
        selected = ["fiola_ux_designer", "fiola_frontend_architect"]
        if project_scale in {"medium", "large", "enterprise"} and any(word in text for word in ("design system", "visual system", "brand")):
            selected.insert(1, "fiola_ui_designer")
        if any(word in text for word in ("research", "interview", "usability", "user needs")):
            selected.insert(0, "fiola_ux_researcher")
        if asks_for_tests:
            selected.append("fiola_qa_engineer")
    elif mode == "backend":
        selected = ["fiola_backend_architect"]
        if project_scale == "medium": selected.insert(0, "fiola_backend_researcher")
        if any(word in text for word in risky_terms): selected.append("fiola_security_reviewer")
        if asks_for_tests: selected.append("fiola_qa_engineer")
    elif mode == "frontend":
        selected = ["fiola_frontend_architect"]
        if any(word in text for word in ("journey", "ux", "user flow", "usability")): selected.insert(0, "fiola_ux_designer")
        if asks_for_tests or project_scale == "medium": selected.append("fiola_qa_engineer")
    elif mode == "feature":
        backend = any(word in text for word in backend_terms)
        frontend = any(word in text for word in frontend_terms)
        selected = []
        if backend: selected.append("fiola_backend_architect")
        if frontend: selected.append("fiola_frontend_architect")
        if not selected: selected = ["fiola_integration_engineer"]
        if project_scale == "medium" and backend and frontend: selected.insert(0, "fiola_backend_researcher")
        if asks_for_tests or project_scale == "medium": selected.append("fiola_qa_engineer")
        if any(word in text for word in risky_terms): selected.append("fiola_security_reviewer")
    else:
        selected = ["fiola_independent_reviewer"]
    # Stable order and no duplicate roles, including overlapping risk signals.
    selected = list(dict.fromkeys(selected))
    reason = f"{project_scale} project; selected {len(selected)} task-relevant specialist(s) by scope and verification/security signals; runtime cost and historical agent quality are not yet measured"
    return selected, reason


def plan(task: str, mode: str = "new", agents: list[str] | None = None,
         root: Path | None = None, project_scale: str | None = None) -> list[dict[str, str]]:
    selection_reason = "explicitly selected by user" if agents else "standard route"
    if agents is not None:
        if not agents:
            raise ValueError("At least one specialist agent must be selected")
        selected = agents
    elif project_scale or root:
        if project_scale is None and root:
            from ..context import build_project_context
            project_scale = build_project_context(root, task)["project_scale"]
        selected, selection_reason = select_agents(task, mode, project_scale or "small")
    else:
        selected = ROUTES.get(mode, ["fiola_product_researcher", "fiola_independent_reviewer"])
    available = {agent.id: agent for agent in load_agents()}
    results = []
    for agent_id in selected:
        if agent_id not in available:
            raise ValueError(f"Unknown agent '{agent_id}'. Run `fiola agents list` for valid IDs.")
        agent = available[agent_id]
        skill_plan = select_skills(task, agent.skills, project_scale or "small", mode)
        selected_skills = [{"id":item["id"],"score":item["score"],"reason":item["reason"],
                            "estimated_tokens_utf8_div4_not_actual":item["estimated_tokens_utf8_div4_not_actual"]}
                           for item in skill_plan["selected"]]
        results.append({"agent": agent.id, "role": agent.name, "task": scrub(task), "write_access": "none",
                        "selection_reason": selection_reason, "project_scale": project_scale or "unspecified",
                        "selected_skills": selected_skills,
                        "skill_selection_reason": "task relevance and role affinity; quality and historical performance are unmeasured",
                        "handoff_contract": {"focus": agent.description, "deliver": ["evidence paths", "decisions", "risks", "checks actually run", "open items"],
                                             "exclude": "full repository inventory and unrelated agent conversation"}})
    return results


def _report_excerpt(output: str, limit: int = 1800) -> str:
    """Keep human reports compact; full text remains in the result artifact."""
    lines = [line.rstrip() for line in output.splitlines() if line.strip()]
    evidence = [line for line in lines if re.search(r"(?:\.py|\.ts|\.tsx|\.js|\.md|:line|line\s+\d+)", line, re.I)]
    excerpt = "\n".join(list(dict.fromkeys(lines[:8] + evidence[:8])))
    if len(excerpt) <= limit:
        return excerpt or "No textual output. See the result artifact."
    return excerpt[:limit].rstrip() + "\n… [excerpt truncated; complete output is in the result JSON]"


def run_team(root: Path, task: str, provider: str = "codex", mode: str = "new",
             agents: list[str] | None = None, max_parallel: int = 1, timeout: int = 900,
             writable: bool = False,retries:int=0,
             codex_windows_sandbox: str | None = None,
             context_token_budget: int | None = None,
             agent_context_token_budget: int | None = None) -> dict[str, Any]:
    root = root.resolve()
    if max_parallel<1 or max_parallel>8:raise ValueError("max_parallel must be between 1 and 8")
    if timeout<1 or timeout>3600:raise ValueError("timeout must be between 1 and 3600 seconds")
    if retries<0 or retries>2:raise ValueError("retries must be between 0 and 2")
    if context_token_budget is not None and not 100 <= context_token_budget <= 50000:raise ValueError("context_token_budget must be between 100 and 50000")
    if agent_context_token_budget is not None and not 100 <= agent_context_token_budget <= 100000:raise ValueError("agent_context_token_budget must be between 100 and 100000")
    root = root.resolve()
    ensure_project(root)
    config=get_config("project",root);context_config=config.get("context",{})
    shared_context=prepare_task_context(root,task,context_token_budget=context_token_budget)
    project_scale=shared_context["project"]["project_scale"]
    budget_plan=resolve_context_budgets(project_scale,task,
        base_shared=int(context_config.get("context_token_budget",2400)),
        base_agent=int(context_config.get("agent_context_token_budget",8000)))
    if agent_context_token_budget is None:
        agent_context_token_budget=(int(context_config.get("agent_context_token_budget",8000))
            if _configured_budget_strategy(root)=="fixed" else budget_plan["agent_context_token_budget_estimate"])
    if writable and len(agents if agents is not None else select_agents(task,mode,project_scale)[0]) > 1:
        raise ValueError("Parallel write access is disabled. Run read-only research with multiple agents, then delegate implementation to one agent at a time.")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_id = f"team-{stamp}"
    run_dir = root / ".fiola" / "runs" / run_id
    results_dir = run_dir / "results"
    results_dir.mkdir(parents=True)
    assignments = plan(task, mode, agents, project_scale=project_scale)
    state = {"id": run_id, "kind": "agent-team", "provider": provider, "mode": mode,
             "status": "running", "task": scrub(task), "task_id":run_id,"created_at": datetime.now(timezone.utc).isoformat(),
             "assignments": assignments, "results": [],
             "project_context": {key: shared_context["project"][key] for key in ("project_scale","complexity_score","selected_files","changed_files","cache","estimated_context_tokens")},
             "context_budget": {"shared_tokens_estimated": shared_context.get("estimated_tokens"),
                                "context_token_budget":shared_context.get("shared_context_budget",{}).get("budget_tokens"),
                                "agent_context_token_budget":agent_context_token_budget,
                                "strategy":shared_context.get("context_budget_plan")}}
    _save_state(run_dir,state)
    outcomes = []
    cancel_event=threading.Event(); interrupted=False;processed=set()
    def record(future,item):
        if future in processed:return
        processed.add(future)
        try:result=future.result()
        except CancelledError:result={"agent":item["agent"],"provider":provider,"status":"cancelled","error":"Cancelled before start"}
        except RunnerError as exc:result={"agent":item["agent"],"provider":provider,"status":"blocked","error":scrub(str(exc))}
        except Exception as exc:result={"agent":item["agent"],"provider":provider,"status":"failed","error":scrub(f"{type(exc).__name__}: {exc}")}
        attempts=1
        while attempts<=retries and result.get("status") in {"failed","timeout"} and not cancel_event.is_set():
            attempts+=1
            try:result=run_agent(get_agent(item["agent"]),item["task"],root,provider,writable,timeout,cancel_event=cancel_event,task_id=f"{run_id}:{item['agent']}",codex_windows_sandbox=codex_windows_sandbox,context_packet=shared_context,agent_context_token_budget=agent_context_token_budget,selected_skill_ids=[row["id"] for row in item.get("selected_skills",[])],stage=mode)
            except Exception as exc:result={"agent":item["agent"],"provider":provider,"status":"failed","error":scrub(f"{type(exc).__name__}: {exc}")}
        if result.get("status") not in {"completed","blocked","failed","timeout","cancelled"}:
            result={"status":"failed","error":"Agent returned an invalid lifecycle status"}
        result["agent"]=item["agent"];result["provider"]=provider
        if not isinstance(result.get("output",""),str):result["output"]=json.dumps(result["output"],ensure_ascii=False,default=str)
        if not isinstance(result.get("error",""),str):result["error"]=str(result["error"])
        result["output"]=scrub(result.get("output", ""))[-2_000_000:]
        result["error"]=scrub(result.get("error", ""))[-200_000:]
        if result["status"]=="completed" and not result["output"].strip():
            result["status"]="failed";result["error"]="Agent reported completion without a usable output"
        result["quality_verification"]=assess_execution(result)
        result["attempts"]=attempts
        path=results_dir/f"{item['agent']}.json";_save_json(path,result)
        outcomes.append(result);state["results"]=[{"agent":row["agent"],"status":row["status"],"attempts":row.get("attempts",1),
            "token_usage":row.get("execution_log",{}).get("token_usage"),
            "quality_verification":row.get("quality_verification",{}).get("status","NOT_VERIFIED"),
            "skills_loaded":[skill.get("id") for skill in row.get("execution_log",{}).get("token_usage",{}).get("context_manifest",{}).get("skills_loaded",[])]} for row in outcomes];_save_state(run_dir,state)
    with ThreadPoolExecutor(max_workers=min(max_parallel,len(assignments))) as pool:
        futures={pool.submit(run_agent,get_agent(item["agent"]),item["task"],root,provider,writable,timeout,cancel_event=cancel_event,task_id=f"{run_id}:{item['agent']}",codex_windows_sandbox=codex_windows_sandbox,context_packet=shared_context,agent_context_token_budget=agent_context_token_budget,selected_skill_ids=[row["id"] for row in item.get("selected_skills",[])],stage=mode):item for item in assignments}
        try:
            for future in as_completed(futures):record(future,futures[future])
        except KeyboardInterrupt:
            interrupted=True;cancel_event.set()
            for future in futures:future.cancel()
            state["status"]="cancelling";_save_state(run_dir,state)
            for future,item in futures.items():
                if future.done():record(future,item)
            known={row["agent"] for row in outcomes}
            for item in assignments:
                if item["agent"] not in known:
                    outcomes.append({"agent":item["agent"],"provider":provider,"status":"cancelled","error":"Cancelled by user"})
            state["results"]=[{"agent":row["agent"],"status":row["status"],"attempts":row.get("attempts",1),
                "token_usage":row.get("execution_log",{}).get("token_usage"),
                "quality_verification":row.get("quality_verification",{}).get("status","NOT_VERIFIED"),
                "skills_loaded":[skill.get("id") for skill in row.get("execution_log",{}).get("token_usage",{}).get("context_manifest",{}).get("skills_loaded",[])]} for row in outcomes]
            _save_state(run_dir,state)
    final_status = "cancelled" if interrupted else "completed" if outcomes and all(row["status"] == "completed" for row in outcomes) else "partial"
    state["status"] = final_status
    state["completed_at"] = datetime.now(timezone.utc).isoformat()
    _save_state(run_dir,state)
    report = [f"# Fiola team run {run_id}", "", f"Task: {scrub(task)}", f"Provider: {provider}", f"Status: {final_status}", ""]
    for outcome in outcomes:
        usage = outcome.get("execution_log", {}).get("token_usage", {})
        quality = outcome.get("quality_verification", {})
        report.extend([f"## {outcome['agent']} — {outcome['status']}", "",
                       f"Evidence quality: {quality.get('status', 'NOT_VERIFIED')}; tests: {quality.get('tests', 'NOT_OBSERVED')}", "",
                       f"Prompt estimate: {usage.get('estimated_prompt_tokens', 'unknown')} tokens; provider usage: {usage.get('actual_provider_tokens') or 'not reported by CLI'}",
                       "", _report_excerpt(outcome.get("output", outcome.get("error", "No output"))), "",
                       f"Full raw result: `results/{outcome['agent']}.json`", ""])
    report_path = run_dir / "report.md"
    report_path.write_text("\n".join(report), encoding="utf-8")
    state["report"] = str(report_path)
    _save_state(run_dir,state)
    return state


def _save_json(path:Path,data:dict[str,Any])->None:
    temporary=path.with_name(path.name+".tmp");temporary.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8");temporary.replace(path)


def _save_state(run_dir:Path,state:dict[str,Any])->None:_save_json(run_dir/"state.json",state)


def resume_team(root:Path,run_id:str,provider:str|None=None,max_parallel:int=1,timeout:int=900,retries:int=0)->dict[str,Any]:
    root=root.resolve()
    if not re.fullmatch(r"team-[A-Za-z0-9_-]{1,100}",run_id):raise ValueError("Invalid team run ID")
    state_path=(root/".fiola"/"runs"/run_id/"state.json").resolve()
    if state_path.parent.parent!=(root/".fiola"/"runs").resolve() or not state_path.exists():raise ValueError("Team run not found in this project")
    prior=json.loads(state_path.read_text(encoding="utf-8"))
    if prior.get("kind")!="agent-team":raise ValueError("Run is not a Fiola agent team run")
    if prior.get("status")=="completed":raise ValueError("A completed team run cannot be resumed")
    previous={row.get("agent"):row.get("status") for row in prior.get("results",[])}
    pending=[item["agent"] for item in prior.get("assignments",[]) if previous.get(item["agent"])!="completed"]
    if not pending:raise ValueError("No unfinished agents remain to resume")
    state=run_team(root,prior["task"],provider or prior.get("provider","codex"),prior.get("mode","new"),pending,max_parallel,timeout,False,retries)
    state["resumed_from"]=run_id;_save_state(Path(state["report"]).parent,state)
    report=Path(state["report"]);report.write_text(report.read_text(encoding="utf-8")+f"\nResumed unfinished agents from `{run_id}`.\n",encoding="utf-8")
    return state
