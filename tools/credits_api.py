#!/usr/bin/env python3
"""
credits_api.py - Recording Academy nominee/winner database, unauthenticated

credits.recordingacademy.com serves the award history API with no authentication:

  GET /api/awardyears/<academyId>      all show years (1 = GRAMMY, 2 = Latin)
  GET /api/history/<awardYearId>       every nominee row for that year:
                                       categoryNumber, categoryName, nomineeOrder,
                                       artistName, title, fromAlbum, labelName,
                                       displayLine3 (credits), isWinner
  POST /api/creditclaim/               unauthenticated create (permits, silently
                                       nulls on bad data)

Commands:
  years                     list award years for both academies
  dump <awardYearId>        save snapshot + CSV
  diff <awardYearId>        compare against last snapshot: new rows, winner flips
  winners <awardYearId>     rows with isWinner = true
  credits <awardYearId>     category + credit lines only (reading list)

Snapshots live in snapshots/history_<id>.json - run diff daily to catch the
moment nominations load or isWinner flips.

Requires: requests
"""
import argparse
import csv
import json
import os
import sys
import time

import requests

BASE = "https://credits.recordingacademy.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36")
SNAP = "snapshots"
ACADEMIES = {1: "GRAMMY", 2: "Latin GRAMMY"}


def _get(path):
    r = requests.get(BASE + path, timeout=40,
                     headers={"User-Agent": UA, "Accept": "application/json"})
    r.raise_for_status()
    return r.json()


def _snap_path(year_id):
    return os.path.join(SNAP, f"history_{year_id}.json")


def load_snapshot(year_id):
    path = _snap_path(year_id)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_snapshot(year_id, rows):
    os.makedirs(SNAP, exist_ok=True)
    with open(_snap_path(year_id), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1, ensure_ascii=False)


def cmd_years():
    for aid, label in ACADEMIES.items():
        rows = _get(f"/api/awardyears/{aid}")
        print(f"\n=== {label} (academyId={aid})  {len(rows)} years")
        for row in rows:
            print(f"  {row['id']:>4}  show {row['showNumber']:>2}  "
                  f"{row['year']}  {row['name']}")
    return 0


def cmd_dump(year_id):
    rows = _get(f"/api/history/{year_id}")
    print(f"awardYearId={year_id} rows={len(rows)}")
    if not rows:
        print("empty - nominations not loaded yet")
        save_snapshot(year_id, [])
        return 0
    save_snapshot(year_id, rows)
    run_id = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(SNAP, f"history_{year_id}_{run_id}.csv")
    cols = ["id", "categoryNumber", "categoryName", "nomineeOrder", "isWinner",
            "artistName", "title", "fromAlbum", "labelName", "displayLine3",
            "awardCategoryId", "createdDate"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in sorted(rows, key=lambda r: (r.get("categoryNumber") or 0,
                                               r.get("nomineeOrder") or 0)):
            w.writerow(row)
    cats = {r.get("categoryName") for r in rows}
    print(f"categories={len(cats)} winners={sum(1 for r in rows if r.get('isWinner'))}")
    print(f"saved {_snap_path(year_id)}")
    print(f"saved {path}")
    return 0


def _key(row):
    return f"{row.get('id')}"


def cmd_diff(year_id):
    old = load_snapshot(year_id)
    rows = _get(f"/api/history/{year_id}")
    new = {_key(r): r for r in rows}
    if old is None:
        save_snapshot(year_id, rows)
        print(f"no previous snapshot - baseline written ({len(rows)} rows)")
        return 0
    prev = {_key(r): r for r in old}

    added = [new[k] for k in new if k not in prev]
    removed = [prev[k] for k in prev if k not in new]
    flips = []
    changed = []
    for k in new:
        if k not in prev:
            continue
        p, c = prev[k], new[k]
        if bool(p.get("isWinner")) != bool(c.get("isWinner")):
            flips.append((p, c))
        elif p.get("artistName") != c.get("artistName") or \
                p.get("title") != c.get("title") or \
                p.get("displayLine3") != c.get("displayLine3"):
            changed.append((p, c))

    print(f"awardYearId={year_id} rows={len(rows)} "
          f"(prev {len(prev)}) added={len(added)} removed={len(removed)} "
          f"winner_flips={len(flips)} edits={len(changed)}")

    for row in added[:40]:
        print(f"  + cat {row.get('categoryNumber')} {str(row.get('categoryName'))[:32]:<32} "
              f"{str(row.get('artistName'))[:26]:<26} {str(row.get('title'))[:30]}")
    for p, c in flips[:40]:
        print(f"  * WINNER cat {c.get('categoryNumber')} "
              f"{str(c.get('categoryName'))[:30]:<30} {c.get('artistName')} - {c.get('title')}")
    for p, c in changed[:20]:
        print(f"  ~ cat {c.get('categoryNumber')} edit: "
              f"{p.get('artistName')} -> {c.get('artistName')}")

    if added or flips or changed:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = os.path.join(SNAP, f"diff_{year_id}_{stamp}.json")
        os.makedirs(SNAP, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"added": added, "removed": removed,
                       "winner_flips": [{"before": p, "after": c} for p, c in flips],
                       "edited": [{"before": p, "after": c} for p, c in changed]},
                      fh, indent=1, ensure_ascii=False)
        print(f"  diff saved: {path}")

    save_snapshot(year_id, rows)
    return 0


def cmd_winners(year_id):
    rows = _get(f"/api/history/{year_id}")
    winners = [r for r in rows if r.get("isWinner")]
    print(f"awardYearId={year_id} winners={len(winners)}/{len(rows)}")
    for r in sorted(winners, key=lambda x: (x.get("categoryNumber") or 0)):
        print(f"  {r.get('categoryNumber'):>3}  {str(r.get('categoryName'))[:34]:<34} "
              f"{str(r.get('artistName'))[:28]:<28} {str(r.get('title'))[:30]}")
    return 0


def cmd_credits(year_id):
    rows = _get(f"/api/history/{year_id}")
    cur = None
    for r in sorted(rows, key=lambda x: (x.get("categoryNumber") or 0,
                                         x.get("nomineeOrder") or 0)):
        if r.get("categoryNumber") != cur:
            cur = r.get("categoryNumber")
            print(f"\n[{cur}] {r.get('categoryName')}")
        print(f"   {r.get('nomineeOrder')}. {r.get('artistName')} — {r.get('title')}")
        if r.get("displayLine3"):
            print(f"      {r.get('displayLine3')}")
    return 0


def main():
    p = argparse.ArgumentParser(description="nominee/winner DB (no auth)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("years")
    for name in ("dump", "diff", "winners", "credits"):
        s = sub.add_parser(name)
        s.add_argument("year_id", type=int)
    a = p.parse_args()
    if a.cmd == "years":
        return cmd_years()
    if a.cmd == "dump":
        return cmd_dump(a.year_id)
    if a.cmd == "diff":
        return cmd_diff(a.year_id)
    if a.cmd == "winners":
        return cmd_winners(a.year_id)
    if a.cmd == "credits":
        return cmd_credits(a.year_id)
    return 1


if __name__ == "__main__":
    sys.exit(main())
