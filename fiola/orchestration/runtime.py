"""Invoke genuine coding-agent CLIs. Never substitutes local scripts for an agent."""
from __future__ import annotations

import json
import hashlib
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import queue
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .registry import AgentSpec, runners
from ..memory import scrub
from ..configuration import get_config
from ..context import estimate_tokens, fit_context_packet, prepare_task_context
from ..expertise import select_skills


class RunnerError(RuntimeError):
    pass


def _validated_image_paths(root: Path, provider: str, image_paths: list[str | Path] | None) -> list[Path]:
    if not image_paths:
        return []
    if provider != "codex":
        raise RunnerError("Image attachments are currently supported by Codex CLI only; use the host MCP image handoff for other providers.")
    if len(image_paths) > 8:
        raise ValueError("At most 8 visual evidence images may be attached to one agent request")
    allowed = (root / ".fiola" / "visual").resolve()
    validated = []
    for raw in image_paths:
        path = Path(raw).resolve()
        try: path.relative_to(allowed)
        except ValueError as exc: raise ValueError("Attached visual evidence must be stored under .fiola/visual") from exc
        if path.suffix.casefold() != ".png" or not path.is_file():
            raise ValueError("Attached visual evidence must be an existing PNG screenshot")
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Each attached PNG screenshot must be 4 MiB or smaller")
        if not path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Attached visual evidence is not a valid PNG signature")
        validated.append(path)
    return validated


def _stop_process_tree(proc:subprocess.Popen[str])->dict[str,Any]:
    if os.name=="nt":
        if proc.poll() is None:
            try:
                result=subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],capture_output=True,text=True,timeout=5)
                return {"command":"taskkill /T /F","returncode":result.returncode,"stdout":result.stdout.strip(),"stderr":result.stderr.strip()}
            except (OSError,subprocess.TimeoutExpired) as exc:return {"command":"taskkill /T /F","error":str(exc)}
        return {"command":"taskkill /T /F","status":"parent_already_exited"}
    else:
        try:os.killpg(proc.pid,signal.SIGTERM);return {"command":"killpg SIGTERM","status":"sent"}
        except OSError as exc:
            if proc.poll() is None:proc.terminate()
            return {"command":"killpg SIGTERM","fallback":"terminate","error":str(exc)}
    try:proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        if os.name!="nt":
            try:os.killpg(proc.pid,signal.SIGKILL)
            except OSError:pass
        try:proc.kill()
        except OSError:pass
        proc.wait()


def _build_prompt(agent: AgentSpec, task: str, root: Path, include_memory: bool = True,
                  context_packet: dict[str, Any] | None = None,
                  agent_context_token_budget: int | None = None,
                  selected_skill_ids: list[str] | None = None,
                  stage: str = "implementation") -> tuple[str, dict[str, Any]]:
    if context_packet is None:
        context_packet = prepare_task_context(root, task, include_memory=include_memory)
    config = get_config("project", root).get("context", {})
    budget = agent_context_token_budget or int(config.get("agent_context_token_budget", 8_000))
    skill_selection = select_skills(task, agent.skills, context_packet.get("project", {}).get("project_scale", "small"), stage)
    selected = skill_selection["selected"]
    if selected_skill_ids is not None:
        requested = set(selected_skill_ids)
        selected = [row for row in selected if row["id"] in requested]
    role_instructions = re.sub(r"Apply these relevant Fiola skills:[^\n.]*\.?",
        "Apply only the task-selected Fiola skills supplied in the context packet.", agent.instructions, flags=re.I)
    packet_source = json.loads(json.dumps(context_packet, ensure_ascii=False))
    packet_source["selected_skills"] = [{"id":row["id"], "reason":row["reason"], "score":row["score"],
        "score_dimensions":row["score_dimensions"], "revision":row["revision"],
        "instruction_chars":row["size_chars"], "estimated_tokens_utf8_div4_not_actual":row["estimated_tokens_utf8_div4_not_actual"],
        "instructions":row["instructions"], "references_available_not_loaded":row["resources"]} for row in selected]
    packet, context_metrics = fit_context_packet(packet_source, budget)
    context_json = json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
    prompt = scrub(f"""You are {agent.name}, a real specialist agent in the Fiola engineering team.

ROLE INSTRUCTIONS
{role_instructions}

SKILL DISCOVERY AND SELECTION
Fiola selected the relevant local skills below using task fit, role fit, structural lint, estimated context cost, compatibility, reuse and security tags. Outcome quality, reliability and historical performance are explicitly unmeasured. Skill instruction bodies are in the context packet. Load a referenced resource only if the task needs it; do not load unrelated skills.
Assigned role skill catalog: {', '.join(agent.skills)}

PROJECT ROOT: {root}
SELECTIVE PROJECT CONTEXT (metadata snapshot; cache and budget are estimates):
{context_json}

CONTEXT BUDGET: approximately {context_metrics['estimated_tokens_after_trim']} tokens of shared context, budget {context_metrics['budget_tokens']}; estimator={context_metrics['method']}. This is not provider-reported usage. Read the selected files first; inspect other files only when required to trace the task. Context packets omit source contents and do not replace verification.
DETERMINISTIC TOOLKIT: the context packet lists detected local tools and candidate checks. Fiola did not execute those project commands. Run only relevant checks through this provider's existing sandbox and permission policy; if unavailable, report them unverified. Never execute an external skill script automatically.

ASSIGNED TASK
{task}

Return concise findings with evidence paths, assumptions, recommendations and any checks you actually ran. Do not repeat the full repository inventory or quote unrelated agent conversations. Carry forward only constraints, facts, file paths and findings required for this assignment. Do not claim a tool, test, browser review, or integration succeeded unless it actually did. In read-only mode, do not edit files.""")
    loaded_skills = [{"id":row.get("id"), "reason":row.get("reason"), "score":row.get("score"),
                      "revision":row.get("revision"), "instruction_chars":row.get("instruction_chars"),
                      "estimated_tokens_utf8_div4_not_actual":row.get("estimated_tokens_utf8_div4_not_actual")}
                     for row in packet.get("selected_skills", [])]
    selected_paths = set(packet.get("project", {}).get("selected_files", []))
    context_manifest = {"project_context_files": [row for row in packet.get("project", {}).get("selection_manifest", [])
                                                   if row.get("path") in selected_paths],
                        "project_context_paths_only_source_contents_not_embedded": True,
                        "file_selection_basis": "per-file reasons, SHA-256 fingerprint, and byte/estimated-size data in each manifest row",
                        "skills_loaded": loaded_skills,
                        "skill_references_available_not_loaded": {row["id"]:row.get("references_available_not_loaded", []) for row in packet.get("selected_skills", [])},
                        "toolkit": packet.get("execution_toolkit", {}),
                        "context_budget": {**context_metrics, "dynamic_budget_plan": packet.get("context_budget_plan")}}
    return prompt, {**context_metrics, "context_manifest": context_manifest,
                    "prompt_chars": len(prompt), "estimated_prompt_tokens": estimate_tokens(prompt),
                    "actual_provider_tokens": None, "actual_usage_source": None}


def build_prompt(agent: AgentSpec, task: str, root: Path, include_memory: bool = True,
                 context_packet: dict[str, Any] | None = None,
                 agent_context_token_budget: int | None = None,
                 selected_skill_ids: list[str] | None = None, stage: str = "implementation") -> str:
    """Build a selective prompt; token values remain explicitly estimates until provider-reported."""
    return _build_prompt(agent, task, root, include_memory, context_packet, agent_context_token_budget,
                         selected_skill_ids, stage)[0]


def _provider_usage(raw_output: str) -> dict[str, Any] | None:
    """Extract explicit provider usage counters only; never infer actual tokens from text size."""
    aliases = {"input_tokens": ("input_tokens", "prompt_tokens", "total_input_tokens"),
               "output_tokens": ("output_tokens", "completion_tokens", "total_output_tokens"),
               "cached_input_tokens": ("cached_input_tokens", "cache_read_input_tokens", "cached_prompt_tokens"),
               "reasoning_output_tokens": ("reasoning_output_tokens", "reasoning_tokens"),
               "total_tokens": ("total_tokens",)}
    for line in raw_output.splitlines():
        try: event = json.loads(line)
        except json.JSONDecodeError: continue
        stack = [(event, False)]
        while stack:
            node, in_usage = stack.pop()
            if isinstance(node, dict):
                usage = node.get("usage")
                if isinstance(usage, dict):
                    found = {}
                    for target, names in aliases.items():
                        value = next((usage.get(name) for name in names if isinstance(usage.get(name), int) and not isinstance(usage.get(name), bool)), None)
                        if value is not None: found[target] = value
                    cost = next((usage.get(name) for name in ("cost_usd", "total_cost_usd") if isinstance(usage.get(name), (int, float)) and not isinstance(usage.get(name), bool)), None)
                    if cost is not None: found["cost_usd"] = cost
                    if found:
                        return {"provider_reported": True, "source_event": event.get("type", "unknown"), **found}
                for key, value in node.items():
                    if key.casefold() in {"usage", "token_usage"} and isinstance(value, dict):
                        found = {}
                        for target, names in aliases.items():
                            amount = next((value.get(name) for name in names if isinstance(value.get(name), int) and not isinstance(value.get(name), bool)), None)
                            if amount is not None: found[target] = amount
                        cost = next((value.get(name) for name in ("cost_usd", "total_cost_usd") if isinstance(value.get(name), (int, float)) and not isinstance(value.get(name), bool)), None)
                        if cost is not None: found["cost_usd"] = cost
                        if found:return {"provider_reported": True, "source_event": event.get("type", "unknown"), **found}
                    elif isinstance(value, (dict, list)):
                        stack.append((value, in_usage))
            elif isinstance(node, list):
                stack.extend((value, in_usage) for value in node if isinstance(value, (dict, list)))
    return None


def command_for(provider: str, root: Path, prompt: str, writable: bool = False,
                agent_id: str | None = None, timeout: int = 900,
                codex_windows_sandbox: str | None = None,
                image_paths: list[str | Path] | None = None) -> list[str]:
    available = runners().get(provider)
    if not available or not available["installed"]:
        raise RunnerError(f"{provider} CLI is not installed. Install/sign in to it or choose a detected provider.")
    executable = str(available["command"])
    if provider == "codex":
        if codex_windows_sandbox not in {None, "mxc"}:
            raise ValueError("Unsupported temporary Codex Windows sandbox override")
        args = [executable, "exec", "--ephemeral", "--json", "--color", "never", "--skip-git-repo-check",
                "--sandbox", "workspace-write" if writable else "read-only", "--cd", str(root), "-"]
        images = _validated_image_paths(root, provider, image_paths)
        for image in reversed(images):
            args[2:2] = ["--image", str(image)]
        if codex_windows_sandbox == "mxc":
            args[1:1] = ["-c", "windows.sandbox=mxc"]
    elif codex_windows_sandbox is not None:
        raise ValueError("Temporary Windows sandbox override is supported only by the Codex provider")
    elif provider == "claude":
        if image_paths: raise RunnerError("Claude CLI image attachment is not configured for Fiola visual review")
        args = [executable, "-p", "--permission-mode", "acceptEdits" if writable else "plan", "--output-format", "text"]
        args.append(prompt)
    elif provider == "antigravity":
        if image_paths: raise RunnerError("Antigravity CLI image attachment is not configured for Fiola visual review")
        args = [executable,"-p",prompt,"--output-format","json","--print-timeout",f"{timeout}s","--agent",agent_id or "independent-reviewer"]
    else:
        raise RunnerError(f"Unsupported agent provider: {provider}")
    return args


def _classify_result(provider: str, returncode: int, output: str, provider_status: str | None = None) -> str:
    """A successful CLI turn is not a successful review if the agent was blocked."""
    output=output.replace("’","'").replace("‘","'")
    blocked_patterns = (
        r"review blocked before", r"could not inspect (?:the )?repository",
        r"unable to (?:read|access) (?:the )?(?:workspace|repository)",
        r"provisioning service unavailable", r"no files were inspected",
        r"provisioning service (?:is|was) unavailable",
        r"could not inspect (?:any )?files", r"unable to inspect (?:the )?(?:project|files)",
        r"(?:couldn't|could not|unable to) (?:read|access|open) (?:the )?(?:workspace|repository|project|requested files|readme(?:\.md)?)",
        r"(?:couldn't|could not|unable to) complete (?:the )?(?:review|task|analysis)",
        r"(?:shell|node|filesystem|workspace) (?:access |helper )?(?:failed|unavailable)",
        r"runtime (?:failed|was unavailable|unavailable) before",
        r"(?:app|execution|workspace) runtime (?:was )?unavailable",
        r"(?:couldn't|could not|cannot|can't|unable to) (?:inspect|read|access) (?:the )?(?:files|repository|workspace|requested files)",
        r"(?:couldn't|could not|cannot|can't|unable to) (?:verify|determine|inspect|read|access).{0,100}(?:files|workspace|repository|requested|runtime|function|result|contents|values)",
        r"unable to determine .{0,80}(?:behavior|result|value|output)",
        r"did not read (?:the )?(?:requested |specified )?files",
        r"(?:shell|file-reading|node repl).{0,100}failed to (?:start|work)",
    )
    if any(re.search(pattern, output, re.I) for pattern in blocked_patterns):
        return "blocked"
    if provider=="antigravity":
        try:status=provider_status or json.loads(output).get("status")
        except (json.JSONDecodeError,AttributeError):return "failed"
        if status=="SUCCESS":return "completed" if returncode==0 else "failed"
        return {"CANCELED":"cancelled","INTERRUPTED":"cancelled","WAITING":"blocked","RUNNING":"failed","ERROR":"failed","INVALID":"failed"}.get(status,"failed")
    return "completed" if returncode == 0 else "failed"


def _codex_execution_events(raw_output: str) -> list[dict[str, Any]]:
    """Retain command/tool event metadata without persisting provider file contents."""
    events=[]
    for line in raw_output.splitlines():
        try:event=json.loads(line)
        except json.JSONDecodeError:continue
        if event.get("type") not in {"item.started","item.completed"}:continue
        item=event.get("item",{})
        kind=item.get("type")
        if kind not in {"command_execution","mcp_tool_call"}:continue
        row={"event":event["type"],"item_id":item.get("id"),"type":kind,"status":item.get("status")}
        if isinstance(item.get("command"),str):row["command"]=scrub(item["command"][:4000])
        if isinstance(item.get("exit_code"),int):row["exit_code"]=item["exit_code"]
        if isinstance(item.get("aggregated_output"),str):
            output=item["aggregated_output"]
            row["output_chars"]=len(output)
            row["output_sha256"]=hashlib.sha256(output.encode("utf-8","replace")).hexdigest()
        if isinstance(item.get("error"),dict):row["error_type"]=item["error"].get("code") or item["error"].get("name") or "provider_error"
        events.append(row)
    return events


def run_agent(agent: AgentSpec, task: str, root: Path, provider: str = "codex", writable: bool = False,
              timeout: int = 900, env: dict[str, str] | None = None,
              cancel_event:threading.Event|None=None,task_id:str|None=None,
              codex_windows_sandbox: str | None = None,
              context_packet: dict[str, Any] | None = None,
              agent_context_token_budget: int | None = None,
              selected_skill_ids: list[str] | None = None,
              stage: str = "implementation",
              image_paths: list[str | Path] | None = None,
              progress_callback: Any | None = None,
              process_callback: Any | None = None) -> dict[str, Any]:
    if timeout<1 or timeout>3600:raise ValueError("Agent timeout must be between 1 and 3600 seconds")
    root = root.resolve()
    prompt, prompt_metrics = _build_prompt(agent, task, root, context_packet=context_packet,
                                           agent_context_token_budget=agent_context_token_budget,
                                           selected_skill_ids=selected_skill_ids, stage=stage)
    validated_images = _validated_image_paths(root, provider, image_paths)
    cmd = command_for(provider, root, prompt, writable, agent.source, timeout, codex_windows_sandbox, validated_images)
    started = time.time();started_at=datetime.now(timezone.utc).isoformat();task_id=task_id or f"task-{uuid.uuid4().hex[:12]}"
    display_command=["<prompt>" if arg==prompt else arg for arg in cmd]
    first_output_at=None;last_output_at=None;stdout_parts=[];stderr_parts=[];ended=set();timed_out=False;cancelled=False;process_state="starting";tree_termination=None;input_write_error=None
    try:
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE if provider=="codex" else subprocess.DEVNULL,
                              cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace",env=env,bufsize=1,
                              creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0,
                              start_new_session=os.name!="nt")
        process_state="running";events:queue.Queue[tuple[str,str|None]]=queue.Queue()
        if process_callback:
            try: process_callback({"pid":proc.pid,"state":"running","command":display_command,"cwd":str(root),"provider":provider,"sandbox":"workspace-write" if writable else "read-only","codex_windows_sandbox":codex_windows_sandbox})
            except Exception: pass
        def pump(channel,stream):
            try:
                for chunk in iter(stream.readline,""):events.put((channel,chunk))
            finally:
                try:stream.close()
                except (OSError,ValueError):pass
                events.put((channel,None))
        threads=[threading.Thread(target=pump,args=("stdout",proc.stdout),daemon=True),threading.Thread(target=pump,args=("stderr",proc.stderr),daemon=True)]
        for thread in threads:thread.start()
        if provider=="codex" and proc.stdin:
            def send_prompt():
                nonlocal input_write_error
                try:
                    proc.stdin.write(prompt)
                    proc.stdin.flush()
                except (OSError, BrokenPipeError, ValueError) as exc:
                    input_write_error=f"{type(exc).__name__}: {exc}"
                finally:
                    try:
                        proc.stdin.close()
                    except (OSError, ValueError):
                        # A broken pipe can make TextIOWrapper.close fail before it
                        # releases its raw handle. Detach it so finalization cannot
                        # retry the invalid handle; best-effort close the raw pipe.
                        try:
                            raw_input = proc.stdin.detach()
                        except (OSError, ValueError):
                            raw_input = None
                        if raw_input is not None:
                            try: raw_input.close()
                            except (OSError, ValueError): pass
            input_thread=threading.Thread(target=send_prompt,name=f"fiola-input-{task_id}",daemon=True)
            input_thread.start()
        deadline=time.monotonic()+timeout
        while True:
            if cancel_event and cancel_event.is_set() and not cancelled and (proc.poll() is None or len(ended)<2):
                cancelled=True;process_state="cancelling";tree_termination=_stop_process_tree(proc);process_state="terminated"
            elif time.monotonic()>=deadline and not timed_out and (proc.poll() is None or len(ended)<2):
                timed_out=True;process_state="timed_out";tree_termination=_stop_process_tree(proc);process_state="terminated"
            try:channel,chunk=events.get(timeout=.1)
            except queue.Empty:
                if len(ended)==2 and proc.poll() is not None:break
                continue
            if chunk is None:ended.add(channel);continue
            now=datetime.now(timezone.utc).isoformat();first_output_at=first_output_at or now;last_output_at=now
            (stdout_parts if channel=="stdout" else stderr_parts).append(chunk)
            if progress_callback:
                try:
                    line=chunk.strip()
                    payload={"channel":channel,"first_output":first_output_at==now,"snippet":scrub(line)[:400]}
                    if channel=="stdout":
                        try:
                            event=json.loads(line)
                            if isinstance(event,dict) and event.get("type"):
                                payload["provider_event_type"]=event.get("type")
                                item=event.get("item")
                                if isinstance(item,dict):payload["item_type"]=item.get("type")
                        except (json.JSONDecodeError,TypeError):pass
                    progress_callback(payload)
                except Exception:pass
            if len(ended)==2 and proc.poll() is not None:break
        for thread in threads:thread.join(timeout=1)
        if provider=="codex" and proc.stdin and input_thread:
            input_thread.join(timeout=1)
        if proc.poll() is None:proc.wait(timeout=2)
        if proc.poll() is not None and process_state=="running":process_state="exited"
        raw_output="".join(stdout_parts).strip()[-2_000_000:]
        output=raw_output
        stderr="".join(stderr_parts).strip()[-200_000:]
    except OSError as exc:
        raise RunnerError(f"Could not start {provider}: {exc}") from exc
    actual_usage = _provider_usage(raw_output)
    prompt_metrics["actual_provider_tokens"] = actual_usage
    prompt_metrics["actual_usage_source"] = actual_usage.get("source_event") if actual_usage else None
    prompt_metrics["provider_usage_status"] = "reported" if actual_usage else "not_available_from_cli_output"
    log={"agent_id":agent.id,"task_id":task_id,"process_id":proc.pid,"command":display_command,"working_directory":str(root),
         "sandbox":"workspace-write" if writable else "read-only","codex_windows_sandbox":codex_windows_sandbox,
         "start_time":started_at,"first_output_time":first_output_at,
         "last_output_time":last_output_at,"end_time":datetime.now(timezone.utc).isoformat(),
         "exit_code":proc.returncode,"timeout":timed_out,"process_state":process_state,"process_tree_termination":tree_termination,
         "error_output":scrub(stderr),"cancellation_status":"cancelled" if cancelled else "not_requested","duration_seconds":round(time.time()-started,2),
         "token_usage":prompt_metrics}
    if process_callback:
        try:process_callback({"pid":proc.pid,"state":process_state,"exit_code":proc.returncode})
        except Exception:pass
    if validated_images:
        log["image_evidence"] = [{"path":str(path.relative_to(root)).replace("\\", "/"), "sha256":hashlib.sha256(path.read_bytes()).hexdigest(), "size_bytes":path.stat().st_size} for path in validated_images]
    if input_write_error:log["input_write_error"]=scrub(input_write_error)
    if cancelled or timed_out:
        return {"agent":agent.id,"provider":provider,"status":"cancelled" if cancelled else "timeout","duration_seconds":log["duration_seconds"],
                "returncode":proc.returncode,"output":scrub(output),"stderr":scrub(stderr),"execution_log":log}
    output = output.strip()
    provider_status=None
    provider_events=_codex_execution_events(raw_output) if provider=="codex" else []
    if provider == "codex":
        messages = []
        for line in output.splitlines():
            try:
                event = json.loads(line)
                if event.get("type") == "item.completed":
                    item = event.get("item", {})
                    if item.get("type") in {"agent_message", "assistant_message"} and item.get("text"):
                        messages.append(item["text"])
                elif event.get("type") == "turn.failed":
                    messages.append(json.dumps(event.get("error", event), ensure_ascii=False))
            except json.JSONDecodeError:
                continue
        if messages: output = "\n\n".join(messages)
    elif provider=="antigravity":
        try:
            envelope=json.loads(output)
            provider_status=envelope.get("status")
            response=str(envelope.get("response", ""))
            if envelope.get("status")!="SUCCESS" and envelope.get("error"):
                response=(response+"\n\n"+str(envelope["error"])).strip()
            output=response or output
        except json.JSONDecodeError:pass
        if re.search(r"soft-denied|permission.*denied|requires approval",stderr,re.I):provider_status="WAITING"
    return {"agent": agent.id, "provider": provider, "status": _classify_result(provider, proc.returncode, output,provider_status),
            "duration_seconds": round(time.time()-started, 2), "returncode": proc.returncode,
            "output": scrub(output), "stderr": scrub(stderr),"execution_log":log,"provider_events":provider_events}
