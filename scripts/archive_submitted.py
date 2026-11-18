"""Move the materials of submitted applications into a _Submitted folder, so the working folders
hold only jobs still in progress.

  python3 scripts/archive_submitted.py [--dry-run] [--only academic|industry] [--map map.json]

Academic: <job_market_dir>/<cover_letter_dir>/<Employer>/ moves to <cover_letter_dir>/_Submitted/,
once every tracker row of that employer is Submitted or further along (Interview, Flyout, Offer,
Rejected). Only when config "cover_letter_per_employer" is true (otherwise there are no per-job folders).

Industry: the job's folder (<industry.dir>/<industry.jobs_dir>/<Employer> - <Role>/) moves to
<jobs_dir>/_Submitted/ when its row is Submitted or further along. The folder is found by its
standard name, else by a folder name quoted in the row's Notes (e.g. Materials ... in "Uber - Economist").
Rows whose folder cannot be found are listed, never guessed; --map gives them by hand:
{"industry": {"<row>": "<folder name>"}, "academic": {"<Employer>": "<folder name>"}}.

If the _Submitted folder already holds a folder of that name, the files are merged into it (a file
that already exists there is kept under a dated name, never overwritten). Each industry move is
recorded in <jobs_dir>/_Submitted/_archived.json ("Employer | Position": folder), so later runs skip
those rows. Tracker cells are not changed.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil

import openpyxl

from common import (ARCHIVE, industry_path, letter_dir, load_config, tracker_headers, tracker_path,
                    trackers)

DONE = {"submitted", "interview", "flyout", "offer", "rejected"}


def rows(path):
    ws = openpyxl.load_workbook(path, read_only=True)["Tracker"]
    h = tracker_headers(ws)
    get = lambda r, k: ws.cell(row=r, column=h[k]).value if k in h else None
    out = []
    for r in range(5, ws.max_row + 1):
        emp = get(r, "Employer")
        if emp:
            out.append({"row": r, "employer": str(emp).strip(), "position": str(get(r, "Position") or "").strip(),
                        "status": str(get(r, "Status") or "").strip(), "notes": str(get(r, "Notes") or "")})
    return out


def move(src, dest_parent, dry):
    """Move folder src into dest_parent, merging into an existing folder of the same name."""
    dest = os.path.join(dest_parent, os.path.basename(src))
    if dry:
        return dest
    os.makedirs(dest_parent, exist_ok=True)
    if not os.path.exists(dest):
        shutil.move(src, dest)
        return dest
    stamp = dt.date.today().isoformat()
    for name in os.listdir(src):
        s, d = os.path.join(src, name), os.path.join(dest, name)
        if os.path.isdir(s) and os.path.isdir(d):
            move(s, dest, dry)          # merge subfolders such as _old/
            continue
        if os.path.exists(d):
            base, ext = os.path.splitext(name)
            d = os.path.join(dest, f"{base}_{stamp}{ext}")
        shutil.move(s, d)
    if not os.listdir(src):
        os.rmdir(src)
    return dest


def academic(cfg, manual, dry):
    if not cfg.get("cover_letter_per_employer"):
        print("academic: letters are not kept in per-employer folders; nothing to move.")
        return
    by = {}
    for x in rows(tracker_path(cfg)):
        by.setdefault(x["employer"], []).append(x["status"].lower())
    base = os.path.dirname(letter_dir(cfg, "x"))
    moved, waiting = [], []
    for emp, sts in by.items():
        if not all(s in DONE for s in sts):
            if any(s in DONE for s in sts):
                waiting.append(emp)
            continue
        src = os.path.join(base, manual.get(emp)) if manual.get(emp) else letter_dir(cfg, emp)
        if os.path.isdir(src):
            move(src, os.path.join(base, ARCHIVE), dry)
            moved.append(os.path.basename(src))
    print(f"academic: {'would move' if dry else 'moved'} {len(moved)} folder(s) to {ARCHIVE}/")
    for m in moved:
        print("  ", m)
    if waiting:
        print("  kept (another position at the same employer is not submitted yet):", "; ".join(waiting))


def industry(cfg, manual, dry):
    ind = cfg.get("industry") or {}
    if not ind.get("dir"):
        return
    base = industry_path(cfg, ind.get("jobs_dir", ""))
    folders = {f for f in os.listdir(base) if os.path.isdir(os.path.join(base, f)) and not f.startswith((".", "_"))}
    rec_path = os.path.join(base, ARCHIVE, "_archived.json")
    record = json.load(open(rec_path)) if os.path.exists(rec_path) else {}
    moved, missing = [], []
    for x in rows(tracker_path(cfg, "industry")):
        key = f'{x["employer"]} | {x["position"]}'
        if x["status"].lower() not in DONE or (key in record and str(x["row"]) not in manual):
            continue
        std = re.sub(r'[/\\:*?"<>|]+', "-", f'{x["employer"]} - {x["position"]}').strip()
        quoted = [q for q in re.findall(r'"([^"]+)"', x["notes"]) if q in folders]
        name = manual.get(str(x["row"])) or (std if std in folders else (quoted[-1] if quoted else None))
        if name and name in folders:
            move(os.path.join(base, name), os.path.join(base, ARCHIVE), dry)
            folders.discard(name)
            record[key] = name
            moved.append(f'row {x["row"]}: {name}')
        elif os.path.isdir(os.path.join(base, ARCHIVE, name or std)):
            record[key] = name or std
        else:
            missing.append(f'row {x["row"]}: {key}')
    if not dry and record:
        os.makedirs(os.path.dirname(rec_path), exist_ok=True)
        json.dump(record, open(rec_path, "w"), ensure_ascii=False, indent=1, sort_keys=True)
    print(f"industry: {'would move' if dry else 'moved'} {len(moved)} folder(s) to {ARCHIVE}/")
    for m in moved:
        print("  ", m)
    if missing:
        print("  no folder found (give it with --map, or there is none):")
        for m in missing:
            print("    ", m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", choices=["academic", "industry"])
    ap.add_argument("--map", default="")
    a = ap.parse_args()
    cfg = load_config()
    manual = json.load(open(a.map)) if a.map else {}
    kinds = [k for k, _ in trackers(cfg)]
    if "academic" in kinds and a.only in (None, "academic"):
        academic(cfg, manual.get("academic", {}), a.dry_run)
    if "industry" in kinds and a.only in (None, "industry"):
        industry(cfg, manual.get("industry", {}), a.dry_run)


if __name__ == "__main__":
    main()
