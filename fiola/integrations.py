"""Platform discovery and reversible, additive workspace/user integrations."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import platform as platform_module
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .orchestration.registry import runners

PLATFORMS = {"codex", "claude", "antigravity"}


def _cli_version(path:str)->str|None:
    try:
        result=subprocess.run([path,"--version"],capture_output=True,text=True,timeout=5)
        value=(result.stdout or result.stderr).strip().splitlines()
        return value[0][:160] if result.returncode==0 and value else None
    except (OSError,subprocess.TimeoutExpired):return None


def _desktop_paths()->dict[str,list[Path]]:
    home=Path.home(); local=Path(os.environ.get("LOCALAPPDATA",""))
    if os.name=="nt":
        return {"codex_desktop":[local/"Programs"/"Codex"/"Codex.exe",local/"OpenAI"/"Codex"/"Codex.exe"],
                "claude_desktop":[local/"Programs"/"Claude"/"Claude.exe",local/"AnthropicClaude"/"Claude.exe",Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"Claude"/"Claude.exe"],
                "antigravity_desktop":[local/"Programs"/"Antigravity"/"Antigravity.exe",Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"Google"/"Antigravity"/"Antigravity.exe"]}
    if platform_module.system()=="Darwin":
        return {"codex_desktop":[Path("/Applications/Codex.app/Contents/MacOS/Codex"),home/"Applications"/"Codex.app"/"Contents"/"MacOS"/"Codex"],
                "claude_desktop":[Path("/Applications/Claude.app/Contents/MacOS/Claude"),home/"Applications"/"Claude.app"/"Contents"/"MacOS"/"Claude"],
                "antigravity_desktop":[Path("/Applications/Antigravity.app/Contents/MacOS/Antigravity"),home/"Applications"/"Antigravity.app"/"Contents"/"MacOS"/"Antigravity"]}
    return {"codex_desktop":[home/".local"/"share"/"applications"/"codex.desktop"],
            "claude_desktop":[home/".local"/"share"/"applications"/"claude.desktop",Path("/opt/Claude/claude")],
            "antigravity_desktop":[Path("/usr/bin/antigravity"),Path("/opt/google/antigravity/antigravity")]}


def _appx_desktops()->dict[str,dict[str,Any]]:
    if os.name!="nt":return {}
    shell=shutil.which("powershell.exe") or shutil.which("powershell")
    if not shell:return {}
    packages={"codex_desktop":"OpenAI.Codex"}
    found={}
    for app,package in packages.items():
        script=f"$p=Get-AppxPackage -Name '{package}' | Sort-Object Version -Descending | Select-Object -First 1; if($p){{$p | Select-Object Version,InstallLocation | ConvertTo-Json -Compress}}"
        try:
            result=subprocess.run([shell,"-NoProfile","-NonInteractive","-Command",script],capture_output=True,text=True,timeout=8)
            if result.returncode or not result.stdout.strip():continue
            data=json.loads(result.stdout.strip())
            location=Path(data.get("InstallLocation",""))
            version=data.get("Version")
            candidates=[location/"app"/"resources"/"codex.exe",location/"Codex.exe",location/"app"/"Codex.exe"]
            executable=next((p for p in candidates if p.is_file()),None)
            if executable:found[app]={"path":executable,"version":str(version) if version else None}
        except (OSError,subprocess.TimeoutExpired,json.JSONDecodeError,TypeError):continue
    return found


def _registry_versions()->dict[str,tuple[str,str]]:
    versions={}
    if os.name!="nt":return versions
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for base in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:key=winreg.OpenKey(hive,base)
                except OSError:continue
                with key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            sub=winreg.OpenKey(key,winreg.EnumKey(key,i))
                            with sub:
                                name=winreg.QueryValueEx(sub,"DisplayName")[0]
                                if not isinstance(name,str):continue
                                app=next((k for k,n in (("codex_desktop","Codex"),("claude_desktop","Claude"),("antigravity_desktop","Antigravity")) if n.casefold() in name.casefold()),None)
                                if app:
                                    location=winreg.QueryValueEx(sub,"InstallLocation")[0] if _has_value(sub,"InstallLocation") else ""
                                    version=winreg.QueryValueEx(sub,"DisplayVersion")[0] if _has_value(sub,"DisplayVersion") else ""
                                    versions.setdefault(app,(str(location),str(version)))
                        except OSError:continue
    except (ImportError,OSError):pass
    return versions


def _has_value(key,name):
    try:import winreg;winreg.QueryValueEx(key,name);return True
    except OSError:return False


def discover(root:Path|None=None) -> dict[str, Any]:
    cli=runners(); root=(root or Path.cwd()).resolve(); home=Path.home()
    for name,item in cli.items():
        item["version"]=_cli_version(str(item["command"])) if item["installed"] else None
    paths=_desktop_paths(); registry=_registry_versions(); appx=_appx_desktops(); desktops={}
    for name,candidates in paths.items():
        registry_path,registry_version=registry.get(name,("",None))
        if name in appx:candidates=[appx[name]["path"],*candidates];registry_version=registry_version or appx[name]["version"]
        found=next((p for p in candidates if p.exists()),None)
        if found is None and registry_path:
            candidate=Path(registry_path)
            if candidate.exists():found=candidate
        if found and found.suffix==".app":
            info=found/"Contents"/"Info.plist"
            try:
                with info.open("rb") as stream:registry_version=plistlib.load(stream).get("CFBundleShortVersionString")
            except (OSError,ValueError):pass
        desktops[name]={"installed":found is not None,"path":str(found) if found else None,"version":registry_version,"status":"DETECTED" if found else "NOT_DETECTED","version_status":"DETECTED" if registry_version else "NOT_AVAILABLE"}
    codehome=Path(os.environ.get("CODEX_HOME",home/".codex"));claudehome=Path(os.environ.get("CLAUDE_CONFIG_DIR",home/".claude"));gemini=home/".gemini"/"config"
    homes={"codex":codehome,"claude":claudehome,"antigravity":gemini}
    connections={}
    for name in PLATFORMS:
        project_manifest=root/".fiola"/"integrations"/f"{name}.json";global_manifest=home/".fiola"/"integrations"/f"{name}.json"
        global_config={"codex":codehome/"config.toml","claude":claudehome/".claude.json","antigravity":gemini/"mcp_config.json"}[name]
        connections[name]={"project":"CONNECTED" if project_manifest.exists() else "NOT_CONNECTED","global":"CONNECTED" if global_manifest.exists() else "NOT_CONNECTED",
                           "project_manifest":str(project_manifest) if project_manifest.exists() else None,"global_manifest":str(global_manifest) if global_manifest.exists() else None,
                           "project_configuration_exists":(root/({"codex":".codex/config.toml","claude":".mcp.json","antigravity":".agents/mcp_config.json"}[name])).exists(),"global_configuration_exists":global_config.exists()}
    matrix={name:{"skills":"SUPPORTED_BY_FORMAT","agents":"SUPPORTED_BY_FORMAT","mcp":"SUPPORTED_BY_FORMAT","hooks":"NOT_CONFIGURED",
                  "desktop_runtime":"BLOCKED" if not desktops[name+"_desktop"]["installed"] else "NOT_VERIFIED","cli_runtime":"AVAILABLE" if cli[name]["installed"] else "BLOCKED"}
            for name in PLATFORMS}
    return {"platforms":cli,"desktop_apps":desktops,"connections":connections,"capability_support":matrix,
            "tools":{"python":{"installed":True,"version":sys.version.split()[0]},"node":{"path":shutil.which("node")},"git":{"path":shutil.which("git")},
                     "playwright":{"installed":importlib.util.find_spec("playwright") is not None},"mcp_sdk":{"installed":importlib.util.find_spec("mcp") is not None}},
            "config_roots":{k:str(v) for k,v in homes.items()}}


def _canonical(source_kind: str) -> Path:
    source_root=Path(__file__).resolve().parents[1]
    candidates={"skills":[source_root/".agents"/"skills",Path(__file__).parent/"data"/"skills"],
                "claude_agents":[source_root/".claude"/"agents",source_root/"agents",Path(__file__).parent/"data"/"claude-agents",Path(__file__).parent/"data"/"agents"],
                "antigravity_agents":[source_root/".agents"/"agents",Path(__file__).parent/"data"/"antigravity-agents",Path(__file__).parent/"data"/"agents"],
                "codex_agents":[source_root/".codex"/"agents",Path(__file__).parent/"data"/"codex-agents"]}[source_kind]
    return next((p for p in candidates if p.exists()),candidates[-1])


def _copy_catalog(src: Path, dest: Path, write: bool=True, include: set[str] | None=None) -> list[str]:
    installed=[]
    if not src.exists(): raise FileNotFoundError(f"Fiola catalog not found: {src}")
    candidates=[]
    for item in sorted(src.rglob("*")):
        if not item.is_file():continue
        rel=item.relative_to(src); out=dest/rel
        if include is not None and (not rel.parts or (rel.parts[0] not in include and Path(rel.parts[0]).stem not in include)):continue
        data=item.read_bytes()
        if out.exists() and out.read_bytes()!=data:
            raise FileExistsError(f"Refusing to replace a different user file: {out}")
        candidates.append((out,data))
    if write:
        try:
            for out,data in candidates:
                if not out.exists():out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(data);installed.append(str(out))
        except Exception:
            for raw in installed:Path(raw).unlink(missing_ok=True)
            raise
    return installed


def _json_config(path: Path, server: dict[str, Any], write: bool=True) -> tuple[bool, str]:
    data=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    table=data.setdefault("mcpServers",{})
    if not isinstance(table,dict):raise ValueError(f"Invalid mcpServers object in {path}")
    if "fiola" in table:
        if table["fiola"]==server:return False,"already_connected"
        raise FileExistsError(f"An MCP server named 'fiola' already exists in {path}; refusing to overwrite it.")
    table["fiola"]=server
    if write:_atomic_text(path,json.dumps(data,indent=2,ensure_ascii=False)+"\n")
    return True,"configured_not_runtime_verified"


def _toml_config(path: Path, command: str, args: list[str], write: bool=True,
                 cwd: Path | None = None) -> tuple[bool,str]:
    original=path.read_text(encoding="utf-8") if path.exists() else ""
    lines=original.splitlines(); kept=[]; in_fiola=False; fiola_lines=[]
    for line in lines:
        if line.strip()=="[mcp_servers.fiola]": in_fiola=True; fiola_lines=[line]; continue
        if in_fiola and line.lstrip().startswith("["):
            in_fiola=False
        if in_fiola: fiola_lines.append(line)
        else: kept.append(line)
    block=f"[mcp_servers.fiola]\ncommand = {json.dumps(command)}\nargs = {json.dumps(args)}"
    if cwd is not None:
        block += f"\ncwd = {json.dumps(str(cwd.resolve()))}\ntool_timeout_sec = 1900"
    if fiola_lines:
        old="\n".join(fiola_lines).strip()
        if old==block:return False,"already_connected"
        raise FileExistsError(f"An MCP server named 'fiola' already exists in {path}; refusing to overwrite it.")
    merged="\n".join(kept).rstrip()+"\n\n"+block+"\n"
    if write:_atomic_text(path,merged)
    return True,"configured_not_runtime_verified"


def _atomic_text(path:Path,text:str)->None:
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=path.name+".fiola-",suffix=".tmp",dir=path.parent)
    temporary=Path(name)
    try:
        with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as stream:stream.write(text)
        temporary.replace(path)
    finally:temporary.unlink(missing_ok=True)


def _integration_plan(platform:str,scope:str,root:Path,skills:list[str]|None=None,agents:list[str]|None=None,mcp:bool=True):
    from .orchestration.registry import load_agents
    home=Path.home();codehome=Path(os.environ.get("CODEX_HOME",home/".codex"));claudehome=Path(os.environ.get("CLAUDE_CONFIG_DIR",home/".claude")); root=root.resolve()
    if platform not in PLATFORMS or scope not in {"project","global"}:raise ValueError("Invalid platform or scope")
    selected_skills=None if skills is None else set(skills)
    known_skills={p.name for p in _canonical("skills").iterdir() if p.is_dir()}
    if selected_skills is not None and selected_skills-known_skills:raise ValueError(f"Unknown skills: {', '.join(sorted(selected_skills-known_skills))}")
    known_agents={a.id:a for a in load_agents()}
    selected_ids=set(known_agents) if agents is None else set(agents)
    if selected_ids-set(known_agents):raise ValueError(f"Unknown agents: {', '.join(sorted(selected_ids-set(known_agents)))}")
    selected_agents=({a.source for agent_id,a in known_agents.items() if agent_id in selected_ids}
                     if platform in {"claude","antigravity"} else selected_ids)
    if platform=="codex":
        skill_dest=(root/".agents" if scope=="project" else home/".agents")/"skills"
        agent_dest=(root/".codex" if scope=="project" else codehome)/"agents"
        config=(root/".codex" if scope=="project" else codehome)/"config.toml"
        sources=[(_canonical("skills"),skill_dest,selected_skills),(_canonical("codex_agents"),agent_dest,selected_agents)]
    elif platform=="claude":
        skill_dest=(root/".claude" if scope=="project" else claudehome)/"skills"
        agent_dest=(root/".claude" if scope=="project" else claudehome)/"agents"
        config=root/".mcp.json" if scope=="project" else None
        sources=[(_canonical("skills"),skill_dest,selected_skills),(_canonical("claude_agents"),agent_dest,selected_agents)]
    else:
        base=root/".agents" if scope=="project" else home/".gemini"/"config"
        skill_dest=base/"skills"; agent_dest=base/"agents"; config=base/"mcp_config.json"
        sources=[(_canonical("skills"),skill_dest,selected_skills),(_canonical("antigravity_agents"),agent_dest,selected_agents)]
        if scope=="project":config=root/".agents"/"mcp_config.json"
    return sources,config,selected_skills,selected_ids


def preview(platform:str,scope:str,root:Path|None=None,skills:list[str]|None=None,agents:list[str]|None=None,mcp:bool=True)->dict[str,Any]:
    root=(root or Path.cwd()).resolve(); sources,config,selected_skills,selected_agents=_integration_plan(platform,scope,root,skills,agents,mcp)
    files=[]; conflicts=[]; desired=set()
    for src,dest,include in sources:
        try:_copy_catalog(src,dest,write=False,include=include)
        except (FileExistsError,FileNotFoundError) as exc:conflicts.append(str(exc))
        for item in src.rglob("*"):
            if item.is_file() and (include is None or item.relative_to(src).parts[0] in include or Path(item.relative_to(src).parts[0]).stem in include):
                target=dest/item.relative_to(src);files.append(str(target));desired.add(str(target))
    home=Path.home(); manifest=(root/".fiola"/"integrations"/f"{platform}.json") if scope=="project" else (home/".fiola"/"integrations"/f"{platform}.json")
    stale=[]
    if manifest.exists():
        try: prior=json.loads(manifest.read_text(encoding="utf-8"));owned=prior.get("owned_files",{})
        except (OSError,json.JSONDecodeError):owned={}
        if isinstance(owned,dict):
            for raw,digest in owned.items():
                if raw in desired:continue
                path=Path(raw)
                if path.exists() and path.is_file():
                    if digest and hashlib.sha256(path.read_bytes()).hexdigest()!=digest:conflicts.append(f"Previously managed file was edited and is no longer selected: {path}")
                    else:stale.append(raw)
    mcp_preview="disabled"
    if mcp:
        if config is None:mcp_preview="will_register_with_official_host_cli"
        elif config.suffix==".toml":
            try:_toml_config(config,sys.executable,["-m","fiola.cli","mcp-serve"],write=False,
                             cwd=root if scope=="project" else None);mcp_preview="already_configured" if config.exists() else "will_add_entry"
            except (ValueError,FileExistsError) as exc:conflicts.append(str(exc));mcp_preview="conflict"
        else:
            try:_json_config(config,{"command":sys.executable,"args":["-m","fiola.cli","mcp-serve"]},write=False);mcp_preview="already_configured" if config.exists() else "will_add_entry"
            except (ValueError,FileExistsError) as exc:conflicts.append(str(exc));mcp_preview="conflict"
    return {"platform":platform,"scope":scope,"files_to_install":files,"files_to_remove":stale,"selected_skills":sorted(selected_skills) if selected_skills is not None else "all","selected_agents":sorted(selected_agents),"configuration":str(config) if config else "registered_by_official_host_cli","mcp":mcp_preview,"conflicts":conflicts,"status":"BLOCKED_CONFLICT" if conflicts else "READY_TO_APPLY","host_discovery":"NOT_VERIFIED"}


def connect(platform: str, scope: str, root: Path | None = None, skills:list[str]|None=None,
            agents:list[str]|None=None, mcp:bool=True) -> dict[str, Any]:
    root=(root or Path.cwd()).resolve(); home=Path.home(); command=sys.executable; args=["-m","fiola.cli","mcp-serve"]
    plan=preview(platform,scope,root,skills,agents,mcp)
    if plan["conflicts"]:raise FileExistsError("; ".join(plan["conflicts"]))
    sources,config_path,selected_skills,selected_agents=_integration_plan(platform,scope,root,skills,agents,mcp)
    manifest_path=(root/".fiola"/"integrations"/f"{platform}.json") if scope=="project" else (home/".fiola"/"integrations"/f"{platform}.json")
    previous=json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    if not mcp and previous.get("owns_mcp",False):
        raise RuntimeError("This connection already owns an MCP registration. Run `fiola disconnect` before reconnecting with MCP disabled.")
    if platform=="claude" and scope=="global" and mcp and not shutil.which("claude"):
        raise RuntimeError("Global Claude MCP registration requires the official `claude mcp add` command, but Claude Code CLI is not installed.")
    config_exists=bool(mcp and config_path is not None and config_path.exists())
    config_before=config_path.read_bytes() if config_exists else None
    backup_path=None
    if config_exists:
        backup_dir=manifest_path.parent/"backups"; backup_dir.mkdir(parents=True,exist_ok=True)
        backup_path=backup_dir/f"{platform}-{scope}-before-{datetime_now()}.bak"
        backup_path.write_bytes(config_before)
    installed=[]; changed=False; status="configured_not_runtime_verified"; config_display=str(config_path) if config_path else "registered_by_claude_cli"; claude_mcp_added=False; removed_backups={}
    try:
        for src,dest,include in sources:installed+=_copy_catalog(src,dest,include=include)
        if mcp:
            if platform=="codex":changed,status=_toml_config(config_path,command,args,
                                                               cwd=root if scope=="project" else None)
            elif config_path is not None:changed,status=_json_config(config_path,{"command":command,"args":args})
            else:
                claude=shutil.which("claude")
                result=subprocess.run([claude,"mcp","add","--scope","user","--transport","stdio","fiola","--",command,*args],capture_output=True,text=True,timeout=30)
                if result.returncode:raise RuntimeError(f"Claude's official MCP registration failed: {result.stderr.strip()}")
                changed=True;claude_mcp_added=True
        prior=previous.get("owned_files",{}); owned=dict(prior) if isinstance(prior,dict) else {p:"" for p in prior}
        desired=set(plan["files_to_install"])
        for stale in plan["files_to_remove"]:
            path=Path(stale)
            if path.exists():removed_backups[stale]=path.read_bytes();path.unlink()
            owned.pop(stale,None)
        owned={path:digest for path,digest in owned.items() if path in desired}
        for item in installed:
            p=Path(item)
            if p.exists():owned[item]=hashlib.sha256(p.read_bytes()).hexdigest()
        manifest={"platform":platform,"scope":scope,"owned_files":owned,"owns_mcp":bool(changed or previous.get("owns_mcp",False)),
                  "config_path":str(config_path) if config_path else "claude-user-mcp","config_backup":str(backup_path) if backup_path else previous.get("config_backup"),
                  "skills":sorted(selected_skills) if selected_skills is not None else "all","agents":sorted(selected_agents),"mcp_enabled":mcp,"managed_server":"fiola"}
        manifest_path.parent.mkdir(parents=True,exist_ok=True); _atomic_text(manifest_path,json.dumps(manifest,indent=2,ensure_ascii=False)+"\n")
    except Exception:
        for raw,data in removed_backups.items():
            try:path=Path(raw);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            except OSError:pass
        for item in installed:
            try:Path(item).unlink(missing_ok=True)
            except OSError:pass
        if config_path is not None and mcp:
            try:
                if config_before is None:config_path.unlink(missing_ok=True)
                else:
                    config_path.parent.mkdir(parents=True,exist_ok=True);temp=config_path.with_name(config_path.name+".fiola-rollback");temp.write_bytes(config_before);temp.replace(config_path)
            except OSError:pass
        if claude_mcp_added:
            claude=shutil.which("claude")
            if claude:
                try:subprocess.run([claude,"mcp","remove","fiola","--scope","user"],capture_output=True,text=True,timeout=30)
                except (OSError,subprocess.TimeoutExpired):pass
        if backup_path:backup_path.unlink(missing_ok=True)
        raise
    return {"platform":platform,"scope":scope,"status":status,"changed":changed,"configuration":config_display,"installed_files":installed,
            "backup":str(backup_path) if backup_path else None,"preview":plan,"host_discovery":"NOT_VERIFIED","note":"Host files and config were prepared; verify Skills, Agents, MCP and tool invocation inside the host app."}


def datetime_now()->str:
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def repair(platform:str,scope:str,root:Path|None=None,force:bool=False)->dict[str,Any]:
    root=(root or Path.cwd()).resolve(); base=root if scope=="project" else Path.home()
    manifest_path=(root/".fiola"/"integrations"/f"{platform}.json") if scope=="project" else (Path.home()/".fiola"/"integrations"/f"{platform}.json")
    if not manifest_path.exists():return {"platform":platform,"scope":scope,"status":"not_connected","repaired_files":[],"backups":[]}
    manifest=json.loads(manifest_path.read_text(encoding="utf-8")); owned=manifest.get("owned_files",{})
    if not isinstance(owned,dict):raise ValueError("Unsupported ownership manifest; refusing repair")
    modified=[]
    for raw,expected in owned.items():
        path=Path(raw)
        if path.exists() and path.is_file() and expected and hashlib.sha256(path.read_bytes()).hexdigest()!=expected:modified.append(path)
    if modified and not force:
        return {"platform":platform,"scope":scope,"status":"BLOCKED_USER_EDITS","modified_files":[str(p) for p in modified],"repaired_files":[],"note":"Fiola preserved modified files. Review them and rerun with --force to back them up and restore the generated copy."}
    backups=[]; stamp=datetime_now()
    if modified:
        backup_dir=manifest_path.parent/"backups"/f"repair-{stamp}";backup_dir.mkdir(parents=True,exist_ok=True)
        for path in modified:
            backup=backup_dir/(hashlib.sha256(str(path).encode()).hexdigest()[:16]+path.suffix)
            backup.write_bytes(path.read_bytes());backups.append((path,backup));path.unlink()
    try:
        skills=manifest.get("skills","all"); agents=manifest.get("agents")
        result=connect(platform,scope,root,None if skills=="all" else skills,agents,manifest.get("mcp_enabled",True))
    except Exception:
        for original,backup in backups:
            original.parent.mkdir(parents=True,exist_ok=True);original.write_bytes(backup.read_bytes())
        raise
    result.update({"repaired_files":[str(path) for path in modified],"backups":[str(path) for _,path in backups],"status":"repaired" if modified else "already_healthy"})
    return result


def disconnect(platform: str, scope: str, root: Path | None = None, force: bool=False) -> dict[str,Any]:
    if platform not in PLATFORMS or scope not in {"project","global"}:raise ValueError("Invalid platform or scope")
    root=(root or Path.cwd()).resolve(); home=Path.home(); base=root if scope=="project" else home
    codehome=Path(os.environ.get("CODEX_HOME",home/".codex"))
    claudehome=Path(os.environ.get("CLAUDE_CONFIG_DIR",home/".claude"))
    manifest_path=(root/".fiola"/"integrations"/f"{platform}.json") if scope=="project" else (home/".fiola"/"integrations"/f"{platform}.json")
    if not manifest_path.exists():return {"platform":platform,"scope":scope,"status":"not_connected","removed_files":[],"preserved_user_files":[]}
    manifest=json.loads(manifest_path.read_text(encoding="utf-8")); owned=manifest.get("owned_files",{}); owned=dict(owned) if isinstance(owned,dict) else {p:"" for p in owned}
    if scope=="global" and platform=="claude" and manifest.get("owns_mcp",False):
        claude=shutil.which("claude")
        if not claude:raise RuntimeError("Run the official `claude mcp remove fiola --scope user` after installing Claude Code CLI.")
        result=subprocess.run([claude,"mcp","remove","fiola","--scope","user"],capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stderr.strip())
    files=[]; config=None
    if platform=="codex":
        files=([root/".agents"/"skills",root/".codex"/"agents"] if scope=="project" else [home/".agents"/"skills",codehome/"agents"]); config=(root/".codex"/"config.toml" if scope=="project" else codehome/"config.toml")
        if config.exists() and manifest.get("owns_mcp",False):
            lines=config.read_text(encoding="utf-8").splitlines(); kept=[]; skip=False; found=False
            for line in lines:
                if line.strip()=="[mcp_servers.fiola]":skip=True;found=True;continue
                if skip and line.lstrip().startswith("["):skip=False
                if not skip:kept.append(line)
            if found:
                start=lines.index("[mcp_servers.fiola]"); end=next((i for i in range(start+1,len(lines)) if lines[i].lstrip().startswith("[")),len(lines))
                block="\n".join(lines[start:end])
                expected_command=f"command = {json.dumps(sys.executable)}"; expected_args=f"args = {json.dumps(['-m','fiola.cli','mcp-serve'])}"
                if not force and (expected_command not in block or expected_args not in block):
                    raise RuntimeError(f"MCP entry in {config} was edited after installation; preserved it. Use --force only if you intend removal.")
                cleaned="\n".join(kept).rstrip()+"\n"
                backup_raw=manifest.get("config_backup")
                backup=Path(backup_raw) if backup_raw else None
                restored=False
                if backup and backup.is_file():
                    original_bytes=backup.read_bytes()
                    try: original_text=original_bytes.decode("utf-8-sig")
                    except UnicodeDecodeError: original_text=""
                    if original_text.splitlines()==cleaned.splitlines():
                        config.write_bytes(original_bytes);restored=True
                if not restored:
                    if cleaned.strip():config.write_text(cleaned,encoding="utf-8")
                    else:config.unlink()
    elif platform=="claude":
        files=([root/".claude"/"skills",root/".claude"/"agents"] if scope=="project" else [claudehome/"skills",claudehome/"agents"]); config=(root/".mcp.json" if scope=="project" else None)
    else:
        gemini=home/".gemini"/"config"
        files=([root/".agents"/"skills",root/".agents"/"agents"] if scope=="project" else [gemini/"skills",gemini/"agents"]); config=(root/".agents"/"mcp_config.json" if scope=="project" else gemini/"mcp_config.json")
    if config and config.exists() and manifest.get("owns_mcp",False) and platform in {"claude","antigravity"}:
        data=json.loads(config.read_text(encoding="utf-8")); servers=data.get("mcpServers",{}); current=servers.get("fiola")
        expected={"command":sys.executable,"args":["-m","fiola.cli","mcp-serve"]}
        if current==expected:
            del servers["fiola"]
            if servers:data["mcpServers"]=servers
            else:data.pop("mcpServers",None)
            if data:config.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
            else:config.unlink()
        elif current and not force:raise RuntimeError(f"MCP entry in {config} was changed after Fiola connected; preserved it. Inspect it and rerun with --force only if you intend removal.")
        elif current and force:
            del servers["fiola"]
            if servers:data["mcpServers"]=servers
            else:data.pop("mcpServers",None)
            if data:config.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
            else:config.unlink()
    removed=[]; conflicts=[]
    for raw,expected_hash in sorted(owned.items(),key=lambda row:len(row[0]),reverse=True):
        item=Path(raw)
        if not item.exists():continue
        if not item.is_file():conflicts.append(str(item));continue
        current_hash=hashlib.sha256(item.read_bytes()).hexdigest()
        if not force and expected_hash and current_hash!=expected_hash:conflicts.append(str(item));continue
        item.unlink();removed.append(str(item))
    for folder in files:
        if folder.exists():
            for parent in sorted((p for p in folder.rglob("*") if p.is_dir()),key=lambda p:len(p.parts),reverse=True):
                try:parent.rmdir()
                except OSError:pass
            try:folder.rmdir()
            except OSError:pass
    if not conflicts:manifest_path.unlink(missing_ok=True)
    else:manifest_path.write_text(json.dumps({**manifest,"owned_files":conflicts},indent=2)+"\n",encoding="utf-8")
    return {"platform":platform,"scope":scope,"removed_files":removed,"preserved_user_files":conflicts,"status":"disconnected" if not conflicts else "partial"}
