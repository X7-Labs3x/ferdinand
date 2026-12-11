#!/usr/bin/env python3
"""
grammy_recon.py - attack-surface mapping for the Recording Academy estate

Commands:
  subs  <domain>                 crt.sh certificate transparency -> live hosts
  finger <host>                  server / framework / Salesforce org markers
  paths <host>                   Salesforce Community path sweep
  map   <domain>                 subs -> finger -> paths, writes recon_report.json

Passive-first: nothing here touches a login or writes data.
Requires: requests
"""
import argparse
import json
import re
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36")

# Paths that matter on a Salesforce Experience Cloud / LWR community.
SF_PATHS = [
    "/", "/s/", "/login", "/s/login", "/set-password", "/ForgotPassword",
    "/s/ForgotPassword", "/webruntime/", "/webruntime/api/",
    "/services/data/", "/services/data/v68.0/", "/services/data/v59.0/",
    "/services/oauth2/token", "/secur/frontdoor.jsp", "/sitemap.xml",
    "/robots.txt", "/s/sitemap.xml", "/aura", "/sfsites/", "/customercommunity",
    "/partners/", "/site/", "/gateway", "/vforcesite", "/_sitemap",
    "/s/account", "/s/profile", "/s/members", "/s/voting", "/s/vote",
    "/s/ballot", "/s/awards", "/s/membership", "/s/benefits",
    "/s/contact-support", "/s/events", "/s/news", "/s/community",
]

INTERESTING = re.compile(
    r"(vote|ballot|admin|internal|staff|employee|dev|stage|test|uat|qa|"
    r"api|graphql|upload|files|sso|auth|idp|login|portal)", re.I)


def _sess():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "*/*"})
    return s


def resolve(host: str) -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except socket.gaierror:
        return False


def crt_sh(domain: str) -> set:
    names = set()
    url = f"https://crt.sh/?q=%25.{domain}&output=json"
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=60,
                             headers={"User-Agent": UA})
            if r.status_code != 200:
                time.sleep(3)
                continue
            for row in r.json():
                for name in str(row.get("name_value", "")).splitlines():
                    name = name.strip().lower().lstrip("*.")
                    if name.endswith(domain) and "@" not in name:
                        names.add(name)
            break
        except Exception:
            time.sleep(3)
    return names


def cmd_subs(domain: str, resolve_only: bool):
    names = crt_sh(domain)
    if not names:
        print("crt.sh returned nothing (rate limit?)")
        return 1
    print(f"certificate names: {len(names)}")
    live = []
    with ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(resolve, n): n for n in sorted(names)}
        for fut in as_completed(futs):
            n = futs[fut]
            if fut.result():
                live.append(n)
    live.sort()
    for n in live:
        tag = "  <-- INTERESTING" if INTERESTING.search(n) else ""
        print(f"  {n}{tag}")
    print(f"\nlive: {len(live)}/{len(names)}")
    return 0


def finger(host: str) -> dict:
    url = f"https://{host}/"
    out = {"host": host}
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": UA},
                         allow_redirects=True)
    except Exception as exc:
        out["error"] = type(exc).__name__
        return out
    out["status"] = r.status_code
    out["final_url"] = r.url
    out["server"] = r.headers.get("server")
    out["powered_by"] = r.headers.get("x-powered-by")
    out["content_type"] = r.headers.get("content-type")
    out["sfdc"] = bool(r.headers.get("x-sfdc-request-id")
                       or r.headers.get("x-sfdc-page")
                       or "salesforce" in (r.text or "").lower()[:200000])
    body = (r.text or "")[:200000]
    m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
    out["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:160] if m else None
    m = re.search(r'name="generator"\s+content="([^"]+)"', body, re.I)
    out["generator"] = m.group(1) if m else None
    m = re.search(r"(https?://[a-z0-9.-]+\.(?:force|salesforce)\.com)", body, re.I)
    out["sf_instance"] = m.group(1) if m else None
    m = re.search(r'"orgId"\s*:\s*"([^"]+)"', body)
    out["org_id"] = m.group(1) if m else None
    m = re.search(r'"siteId"\s*:\s*"([^"]+)"', body)
    out["site_id"] = m.group(1) if m else None
    return out


def cmd_finger(host: str):
    info = finger(host)
    print(json.dumps(info, indent=2))
    return 0


def probe_path(host: str, path: str) -> dict:
    url = f"https://{host}{path}"
    row = {"path": path, "url": url}
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": UA},
                         allow_redirects=False)
    except Exception as exc:
        row["error"] = type(exc).__name__
        return row
    row["status"] = r.status_code
    row["len"] = len(r.content or b"")
    row["type"] = (r.headers.get("content-type") or "").split(";")[0]
    row["location"] = r.headers.get("location")
    if row["type"] == "application/json":
        try:
            row["json_keys"] = list(r.json().keys())[:8]
        except Exception:
            pass
    return row


def cmd_paths(host: str):
    rows = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(probe_path, host, p) for p in SF_PATHS]
        for fut in as_completed(futs):
            rows.append(fut.result())
    rows.sort(key=lambda r: r["path"])
    for r in rows:
        if "error" in r:
            print(f"  ERR  {r['path']:<28} {r['error']}")
            continue
        loc = f" -> {r['location']}" if r.get("location") else ""
        print(f"  {r['status']:<4} {r['path']:<28} {r.get('len', 0):>8}  "
              f"{r.get('type', ''):<24}{loc}")
    interesting = [r for r in rows if r.get("status") in (200, 201, 401, 403, 500)]
    print(f"\nresponsive: {len(interesting)}/{len(rows)}")
    return 0


def cmd_map(domain: str):
    names = crt_sh(domain)
    live = [n for n in names if resolve(n)]
    report = {"domain": domain, "cert_names": sorted(names),
              "live": sorted(live), "hosts": {}}
    print(f"cert={len(names)} live={len(live)}")
    for host in sorted(live):
        if not INTERESTING.search(host) and host != domain:
            continue
        print(f"\n=== {host}")
        info = finger(host)
        report["hosts"][host] = {"finger": info, "paths": []}
        print(json.dumps({k: v for k, v in info.items() if k != "host"}, indent=2))
        if info.get("sfdc"):
            rows = []
            with ThreadPoolExecutor(max_workers=8) as ex:
                futs = [ex.submit(probe_path, host, p) for p in SF_PATHS]
                for fut in as_completed(futs):
                    rows.append(fut.result())
            rows.sort(key=lambda r: r["path"])
            report["hosts"][host]["paths"] = rows
            for r in rows:
                if r.get("status") in (200, 201, 401, 403, 500):
                    print(f"  {r['status']} {r['path']}")
        time.sleep(1)
    with open("recon_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print("\nreport: recon_report.json")
    return 0


def main():
    p = argparse.ArgumentParser(description="Recording Academy estate recon")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("subs")
    s.add_argument("domain")
    f = sub.add_parser("finger")
    f.add_argument("host")
    pa = sub.add_parser("paths")
    pa.add_argument("host")
    m = sub.add_parser("map")
    m.add_argument("domain")
    a = p.parse_args()

    if a.cmd == "subs":
        return cmd_subs(a.domain, False)
    if a.cmd == "finger":
        return cmd_finger(a.host)
    if a.cmd == "paths":
        return cmd_paths(a.host)
    if a.cmd == "map":
        return cmd_map(a.domain)
    return 1


if __name__ == "__main__":
    sys.exit(main())
