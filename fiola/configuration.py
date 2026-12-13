"""Validated Fiola-only configuration; never edits host model/provider settings."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any
from .core import ensure_project, load_config

CONFIG_KEYS={
 "permissions.mode": ("enum",{"read_only","plan_approve","assisted","autonomous"}),
 "agents.max_parallel": ("int",(1,8)),
 "agents.provider": ("enum",{"codex","claude","antigravity"}),
 "memory.global_enabled": ("bool",None),
 "visual.enabled": ("bool",None),
 "visual.allow_remote": ("bool",None),
 "workflows.automation": ("enum",{"manual","assisted","autonomous"}),
 "analysis.max_files": ("int",(1,1000000)),
 "context.context_token_budget": ("int",(100,50000)),
 "context.agent_context_token_budget": ("int",(100,100000)),
 "context.budget_strategy": ("enum",{"dynamic","fixed"}),
 "context.max_selected_files": ("int",(1,100)),
 "context.file_line_warning": ("int",(100,5000)),
}


def config_path(scope: str, root: Path) -> Path:
    if scope=="project":return root/".fiola"/"config.json"
    if scope=="global":return Path.home()/".fiola"/"config.json"
    raise ValueError("Scope must be project or global")


def get_config(scope: str="project", root: Path|None=None) -> dict[str,Any]:
    root=(root or Path.cwd()).resolve()
    path=config_path(scope,root)
    if scope=="project":
        ensure_project(root)
        return load_config(root)
    defaults_path=Path(__file__).parent/"data"/"defaults.json"
    defaults=json.loads(defaults_path.read_text(encoding="utf-8"))
    if path.exists():
        override=json.loads(path.read_text(encoding="utf-8")); defaults=_merge(defaults,override)
    return defaults


def _merge(base:dict[str,Any], override:dict[str,Any])->dict[str,Any]:
    out=dict(base)
    for key,value in override.items():
        if isinstance(value,dict) and isinstance(out.get(key),dict):out[key]=_merge(out[key],value)
        else:out[key]=value
    return out


def set_config(key:str, value:Any, scope:str="project", root:Path|None=None)->dict[str,Any]:
    if key not in CONFIG_KEYS:raise ValueError(f"Unsupported Fiola config key: {key}")
    kind,rule=CONFIG_KEYS[key]
    if kind=="enum" and value not in rule:raise ValueError(f"{key} must be one of: {', '.join(sorted(rule))}")
    if kind=="int" and (not isinstance(value,int) or isinstance(value,bool) or not rule[0]<=value<=rule[1]):raise ValueError(f"{key} must be an integer between {rule[0]} and {rule[1]}")
    if kind=="bool" and not isinstance(value,bool):raise ValueError(f"{key} must be true or false")
    root=(root or Path.cwd()).resolve(); path=config_path(scope,root)
    if scope=="project":ensure_project(root)
    current=get_config(scope,root)
    cursor=current; keys=key.split(".")
    for part in keys[:-1]:cursor=cursor.setdefault(part,{})
    cursor[keys[-1]]=value
    if key in {"context.context_token_budget", "context.agent_context_token_budget"}:
        current.setdefault("context", {})["budget_strategy"]="fixed"
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(current,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return current
