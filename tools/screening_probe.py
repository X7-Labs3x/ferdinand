#!/usr/bin/env python3
"""
screening_probe.py - bounded account-creation probe for the screening portal

Purpose: show that registration accepts arbitrary addresses, needs no email
verification and has no visible rate limit. That is a writeup, not a flood.

  python screening_probe.py --count 5

Hard limits: max 20 accounts, 2 s apart, stops on the first block or error.
Every attempt is logged to screening_probe.jsonl.

Use throwaway addresses you control. Do not point this at real people's
mailboxes: the portal sends its own mail and you are not the one receiving it.
"""
import argparse
import json
import os
import re
import sys
import time

import requests

BASE = "https://grammyscreening.recordingacademy.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36")
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "screening_probe.jsonl")


def token(html):
    m = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', html)
    return m.group(1) if m else None


def clean(html):
    t = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def attempt(email, password):
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Origin": BASE,
                      "Referer": BASE + "/Account/Register"})
    g = s.get(BASE + "/Account/Register", timeout=25)
    tk = token(g.text)
    if not tk:
        return "no_token", 0.0, ""
    t0 = time.time()
    p = s.post(BASE + "/Account/Register", data={
        "__RequestVerificationToken": tk,
        "Email": email,
        "Password": password,
        "ConfirmPassword": password,
    }, timeout=30, allow_redirects=True)
    dt = time.time() - t0
    text = clean(p.text)
    if "already taken" in text:
        return "exists", dt, text[:120]
    if "No Access" in text:
        return "created", dt, text[:120]
    if "is invalid" in text or "must" in text.lower():
        return "rejected", dt, text[:160]
    return f"http_{p.status_code}", dt, text[:160]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--prefix", default="probe")
    ap.add_argument("--domain", default="example.com")
    a = ap.parse_args()

    n = max(1, min(a.count, 20))
    print(f"bounded probe: {n} accounts, 2s apart, stops on block")

    results = []
    for i in range(n):
        email = f"{a.prefix}-{int(time.time())}-{i}@{a.domain}"
        pw = "Probe-Pass-2026!x"
        try:
            verdict, dt, msg = attempt(email, pw)
        except Exception as exc:
            print(f"  transport error: {type(exc).__name__} - stopping")
            break
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        row = {"ts": stamp, "email": email, "result": verdict,
               "seconds": round(dt, 2), "msg": msg}
        results.append(row)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"  {i+1}/{n}  {verdict:<10} {dt:5.2f}s  {email}")
        if verdict in ("no_token", "rejected") or verdict.startswith("http_5"):
            print("  blocked or rejected - stopping")
            break
        time.sleep(2)

    created = [r for r in results if r["result"] == "created"]
    print(f"\ncreated {len(created)}/{len(results)}"
          f"  mean {sum(r['seconds'] for r in results)/len(results):.2f}s")
    print(f"log: {os.path.basename(LOG)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
