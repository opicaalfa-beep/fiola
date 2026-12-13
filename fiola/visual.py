"""Optional Playwright capture and responsive layout checks; no visual AI claims."""
from __future__ import annotations

import json
import ipaddress
import re
import socket
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from typing import Any

DEFAULT_VIEWPORTS = [320, 360, 390, 768, 1024, 1280, 1440]


def _validate_url(url: str, allow_remote: bool) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Visual capture accepts only http/https URLs")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))}
    except OSError as exc:
        raise ValueError(f"Could not resolve the target host: {exc}") from exc
    loopback_host=parsed.hostname.casefold() in {"localhost","127.0.0.1","::1"}
    parsed_addresses=[ipaddress.ip_address(address.split("%",1)[0]) for address in addresses]
    if loopback_host and all(address.is_loopback for address in parsed_addresses):return parsed.netloc
    if not allow_remote:
        raise ValueError("Remote visual capture is disabled by default. Pass --allow-remote only for a public site you are authorized to inspect.")
    if any(address.is_private or address.is_loopback or address.is_link_local or address.is_multicast or address.is_reserved or address.is_unspecified for address in parsed_addresses):
        raise ValueError("Visual capture blocks private or reserved network addresses to prevent SSRF, including after redirects.")
    return parsed.netloc


def capture(root: Path, url: str, viewports: list[int] | None = None, allow_remote: bool = False,
            browser: str = "chromium", timeout_ms: int = 30000, max_pages: int = 20) -> dict[str, Any]:
    _validate_url(url, allow_remote)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status":"BLOCKED","reason":"Playwright is not installed. Install with `python -m pip install -e '.[visual]'`, then run `playwright install chromium` (or use installed Edge)."}
    widths = viewports or DEFAULT_VIEWPORTS
    if not widths or any(width < 240 or width > 5000 for width in widths):
        raise ValueError("Viewport widths must be between 240 and 5000 pixels")
    if max_pages<1 or max_pages>100:raise ValueError("max_pages must be between 1 and 100")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    outdir = root / ".fiola" / "visual" / stamp
    outdir.mkdir(parents=True, exist_ok=True)
    results=[]; console_errors=[]; page_errors=[]; failed_requests=[]
    with sync_playwright() as p:
        if browser == "msedge":
            launch=p.chromium.launch(channel="msedge",headless=True)
        elif browser == "chrome":
            launch=p.chromium.launch(channel="chrome",headless=True)
        else:
            launch=p.chromium.launch(headless=True)
        context=launch.new_context(ignore_https_errors=False)
        page=context.new_page()
        page.on("console",lambda msg:console_errors.append({"type":msg.type,"text":msg.text[:500]}) if msg.type=="error" else None)
        page.on("pageerror",lambda exc:page_errors.append(str(exc)[:500]))
        page.on("requestfailed",lambda req:failed_requests.append({"url":req.url[:400],"failure":str(req.failure)[:200]}))
        def guard_request(route):
            try:_validate_url(route.request.url,allow_remote)
            except ValueError:
                route.abort(); return
            route.continue_()
        page.route("**/*",guard_request)
        origin=f"{urlparse(url).scheme}://{urlparse(url).netloc}"
        queue=[url]; seen=set(); navigation_errors=[]
        while queue and len(seen)<max_pages:
            current=queue.pop(0)
            if current in seen:continue
            try:response=page.goto(current,wait_until="networkidle",timeout=timeout_ms)
            except Exception as exc:navigation_errors.append({"url":current,"error":str(exc)[:500]});seen.add(current);continue
            final=page.url
            if final in seen:continue
            seen.add(final)
            links=page.locator("a[href]").evaluate_all("els => els.map(a => a.href)")
            for link in links:
                parsed=urlparse(link)
                if f"{parsed.scheme}://{parsed.netloc}"==origin and parsed.scheme in {"http","https"} and link not in seen and link not in queue and not parsed.fragment:
                    queue.append(link)
            for width in widths:
                page.set_viewport_size({"width":width,"height":900})
                page.wait_for_timeout(150)
                slug=re.sub(r"[^a-zA-Z0-9_-]+","-",urlparse(final).path.strip("/") or "home")[:60]
                screenshot=outdir/f"{slug}-{width}.png"
                page.screenshot(path=str(screenshot),full_page=True,animations="disabled")
                metrics=page.evaluate("""() => {
              const visible = el => { const r=el.getBoundingClientRect(), s=getComputedStyle(el); return r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none'; };
              const controls=[...document.querySelectorAll('a[href],button,input,select,textarea,[role=button]')].filter(visible);
              const rects=controls.map(el=>el.getBoundingClientRect()); let overlaps=0;
              for(let i=0;i<rects.length;i++) for(let j=i+1;j<rects.length;j++) {
                const w=Math.min(rects[i].right,rects[j].right)-Math.max(rects[i].left,rects[j].left);
                const h=Math.min(rects[i].bottom,rects[j].bottom)-Math.max(rects[i].top,rects[j].top);
                if(w>4 && h>4 && w*h>Math.min(rects[i].width*rects[i].height,rects[j].width*rects[j].height)*.2) overlaps++;
              }
              const forms=[...document.forms].map(form=>{
                const copy=form.cloneNode(true);
                for(const field of copy.elements){
                  if(!field.required || field.disabled)continue;
                  if(field.type==='checkbox'||field.type==='radio'){field.checked=true;continue;}
                  if(field.tagName==='SELECT'){const option=[...field.options].find(o=>!o.disabled&&o.value);if(option)field.value=option.value;continue;}
                  if(field.type==='email')field.value='fiola@example.test';
                  else if(field.type==='url')field.value='https://example.test/';
                  else if(field.type==='number'||field.type==='range')field.value='1';
                  else if(field.type==='date')field.value='2026-01-01';
                  else if(field.type==='time')field.value='12:00';
                  else if(field.type==='file')continue;
                  else field.value='Fiola validation sample';
                }
                return {method:(form.method||'get').toLowerCase(),action:form.action,fieldCount:form.elements.length,
                  requiredFieldCount:[...form.elements].filter(f=>f.required&&!f.disabled).length,
                  initialNativeValidity:form.checkValidity(),sampledNativeValidity:copy.checkValidity(),noSubmitPerformed:true};
              });
              const buttonDetails=[...document.querySelectorAll('button,[role=button]')].map(b=>({type:b.getAttribute('type')||'button',disabled:!!b.disabled,
                name:(b.innerText||b.getAttribute('aria-label')||b.title||'').trim().slice(0,120)}));
              return {title:document.title, viewportWidth:innerWidth, documentWidth:document.documentElement.scrollWidth,
                bodyWidth:document.body.scrollWidth, horizontalOverflow:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)>innerWidth+1,
                visibleInteractiveElements:controls.length, missingAccessibleNames:controls.filter(e=>!(e.innerText||e.getAttribute('aria-label')||e.getAttribute('title')||e.value||e.labels?.length)).length,
                overlappingInteractivePairs:overlaps,forms:forms,buttons:buttonDetails,
                anchorCount:document.querySelectorAll('a[href]').length, imageCount:document.images.length,
                brokenImageSources:[...document.images].filter(i=>i.complete && i.naturalWidth===0).map(i=>i.currentSrc).slice(0,30)};
            }""")
                metrics["screenshot"]=str(screenshot.relative_to(root)).replace("\\","/")
                metrics["url"]=final;metrics["httpStatus"]=response.status if response else None
                results.append(metrics)
        context.close(); launch.close()
    report={"status":"FAIL" if navigation_errors or any(row["horizontalOverflow"] or row["brokenImageSources"] or row["overlappingInteractivePairs"] for row in results) else "PASS",
            "checks_run":"same-origin anchor discovery/navigation; browser-rendered responsive metrics and screenshots","interaction_checks":"same-origin links visited; native form validity sampled on cloned DOM without submission; buttons inventoried but not activated","visual_ai_review":"NOT_PERFORMED",
            "navigation_errors":navigation_errors,"pages_visited":len({row["url"] for row in results}),"max_pages":max_pages,
            "url":url,"viewports":results,"console_errors":console_errors[:100],"page_errors":page_errors[:100],"failed_requests":failed_requests[:100],"artifact_directory":str(outdir)}
    (outdir/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return report
