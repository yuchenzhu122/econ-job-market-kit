"""Rebuild academic cover letters from their saved specs (CL_<Employer>.json, written by
make_letter.py --save-spec), so a change to the shared paragraphs in 10-cover-letter-kb.md reaches
every letter while each letter keeps the paragraphs written for its own posting.

  python3 scripts/rebuild_letters.py [--only "Employer"] [--dry-run]

Letters whose tracker row is already Submitted (or further: Interview, Flyout, Offer, Rejected,
Withdrawn) are skipped: a sent letter is never changed. Before rebuilding, the old .tex and .pdf are
copied to _old/ in the letter's folder. Prints each letter's page count; a letter that is still
longer than one page needs its text cut by hand.
"""
import argparse
import datetime as dt
import glob
import json
import os
import shutil
import subprocess
import sys

import openpyxl

from common import jm_path, load_config, tracker_headers, tracker_path

HERE = os.path.dirname(os.path.abspath(__file__))
DONE = {"Submitted", "Interview", "Flyout", "Offer", "Rejected", "Withdrawn"}


def statuses(cfg):
    """{employer: status} from the academic tracker (several rows: the furthest-along wins)."""
    path = tracker_path(cfg, "academic")
    if not os.path.exists(path):
        return {}
    ws = openpyxl.load_workbook(path)["Tracker"]
    H = tracker_headers(ws)
    out = {}
    for r in range(5, ws.max_row + 1):
        emp = ws.cell(row=r, column=H["Employer"]).value
        st = str(ws.cell(row=r, column=H["Status"]).value or "").strip()
        if emp and (st in DONE or str(emp).strip() not in out):
            out[str(emp).strip()] = st
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="rebuild only this employer's letter(s)")
    ap.add_argument("--dry-run", action="store_true", help="list what would be rebuilt or skipped")
    a = ap.parse_args()
    cfg = load_config()
    base = jm_path(cfg, cfg["cover_letter_dir"])
    specs = sorted(glob.glob(os.path.join(base, "CL_*.json")) + glob.glob(os.path.join(base, "*", "CL_*.json")))
    st = statuses(cfg)
    today = dt.date.today().isoformat()
    for path in specs:
        spec = json.load(open(path, encoding="utf-8"))
        emp = spec.get("employer", "")
        if a.only and a.only not in (emp, spec.get("folder", "")):
            continue
        status = st.get(emp) or st.get(spec.get("folder", ""), "")
        if status in DONE:
            print(f"skip ({status}): {emp}")
            continue
        if a.dry_run:
            print(f"would rebuild: {emp}  ({os.path.relpath(path, base)})")
            continue
        folder, stem = os.path.dirname(path), os.path.basename(path)[:-5]
        old = os.path.join(folder, "_old")
        for ext in (".tex", ".pdf"):
            src = os.path.join(folder, stem + ext)
            if os.path.exists(src):
                os.makedirs(old, exist_ok=True)
                shutil.copy2(src, os.path.join(old, f"{stem}_before_{today}{ext}"))
        r = subprocess.run([sys.executable, os.path.join(HERE, "make_letter.py"), "--spec", path, "--save-spec"]
                           + (["--out-dir", folder] if cfg.get("cover_letter_per_employer") else []),
                           capture_output=True, text=True)
        msg = (r.stdout + r.stderr).strip().splitlines()
        flag = next((m for m in msg if m.startswith("STILL") or "Error" in m or "missing" in m), "")
        print(f"rebuilt: {emp}" + (f"  !! {flag}" if flag else ""))


if __name__ == "__main__":
    main()
