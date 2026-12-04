"""Export a shareable letter-request list from the tracker.

  python3 scripts/export_letter_list.py

Reads the Tracker sheet of every tracker (academic and, if set up, industry), keeps rows with Letters? = Yes or Me (skipping Withdrawn and Rejected; with config
"letter_share_keep_rejected": true a Rejected row stays when you had applied, i.e. Submitted is filled), sorts them by deadline, and writes a
separate, read-only-style workbook to config["letter_share_file"] (e.g. a file in OneDrive or
Google Drive). Share that file's link once with your letter writers; re-running this script
overwrites the same file, so the link keeps working and always shows the latest list.
Only the columns writers need are copied (type of job, the fields the ad asks for, link, how to send the letter (Letters To), deadline, your
status, the date you applied, and when letters are due), plus one column per writer; notes stay private.
Letters To is the tracker's Letters To column (older trackers: Letters Via); when empty it is the
request email of an academic system in Apply Via (Interfolio, JOE, EJM, AJO), else 'Not known yet'.
Letters Due comes from the tracker's Letters Due column (blank until known); Deadline is the
application deadline.

After those come the hand-filled columns: each writer's status (Sent / Waiting / Received, or Me =
you send that letter yourself, e.g. through Interfolio), then the comments,
"<your first name> Comments" and "<writer> Comments" for each writer, filled in by hand in the
shared Google Sheet. Each refresh reads
these cells back first and keeps them, matching positions by link (or employer and position; a link
that several tracker rows share is not used); without a Google Sheet they are kept from the previous
Excel file. Entries for a position that leaves the list (e.g. Letters? set to No) are kept aside in
letter_share_state.json and come back if it returns. (The tracker's own writer
columns are separate: the mail check marks Received there; Me there shows as Me on the list.)
Optional config["letter_share_auto"]: "received_via" ({system: [writers]}) shows those writers as
Received on rows whose Letters To or Apply Via names the system (their letter already sits there);
"email_comment" (true) copies Letters To into your Comments on rows where it starts with "Email to"
(skipped when your comment already gives those addresses); "comment_phrases" (a list) copies each
phrase that Letters To contains into your Comments (once).

If config["letter_share_gsheet"] is set, the list is written into that Google Sheet (see
scripts/gsheet.py for the one-time setup); the Excel file is still saved as a backup.
"""
import datetime as dt
import glob
import json
import os
import re
import sys
import time

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles import Protection
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation

from common import default_letters_to, jm_path, load_config, trackers, undated_first
from gsheet import WRITER_CHOICES, add_keys, row_keys

# colors for the Status column, same as the tracker
STATUS_COLORS = [("Not started", "EDEDED", "595959"), ("In progress", "FFEB9C", "9C5700"),
                 ("Submitted", "C6EFCE", "006100"), ("Interview", "BDD7EE", "1F3864"),
                 ("Flyout", "9BC2E6", "1F3864"), ("Offer", "70AD47", "FFFFFF"),
                 ("Rejected", "EDEDED", "7F7F7F")]


def frozen_cols(cfg):
    """Columns that stay in view while scrolling right: config["letter_share_frozen_cols"], by default
    4 (#, Employer, Position, Type)."""
    return int(cfg.get("letter_share_frozen_cols") or 4)


def _lines(text, char_width, width):
    """Rough number of wrapped lines for text in a box `width` characters wide."""
    return -(-len(text or "") * char_width // width) or 1


def hand_columns(cfg):
    """[(header, width, kind, writer)] for the columns people fill in by hand; writer None = you."""
    me, ws = cfg["name"].split()[0], cfg["letter_writers"]
    return ([(w, 13, "status", w) for w in ws] + [(f"{me} Comments", 30, "comment", None)]
            + [(f"{w} Comments", 30, "comment", w) for w in ws])


def read_xlsx_status(path, headers):
    """{row key: {header: value}} for the given headers, from the previous Excel export."""
    if not os.path.exists(path):
        return {}
    out, shared = {}, set()
    for sh in load_workbook(path).worksheets:       # the main page and, if any, the archive page
        col = {sh.cell(row=4, column=c).value: c for c in range(1, sh.max_column + 1)}
        if "Employer" not in col:
            continue
        for r in range(5, sh.max_row + 1):
            got = {h: str(sh.cell(row=r, column=col[h]).value).strip() for h in headers
                   if h in col and sh.cell(row=r, column=col[h]).value}
            if got:
                add_keys(out, row_keys(sh.cell(row=r, column=col["Link"]).value if "Link" in col else None,
                                       sh.cell(row=r, column=col["Employer"]).value,
                                       sh.cell(row=r, column=col["Position"]).value if "Position" in col else None),
                         got, shared)
    return out


def _state_path(cfg):
    return os.path.join(os.path.dirname(jm_path(cfg, cfg["tracker_file"])), "letter_share_state.json")


def recently_edited(cfg, dst, minutes=10):
    """True if someone other than this script saved the shared file in the last few minutes."""
    if not os.path.exists(dst):
        return False
    mtime = os.path.getmtime(dst)
    try:
        ours = json.load(open(_state_path(cfg))).get("mtime")
    except (OSError, ValueError):
        ours = None
    return (ours is None or abs(mtime - ours) > 0.001) and time.time() - mtime < minutes * 60


def _state(cfg):
    try:
        return json.load(open(_state_path(cfg)))
    except (OSError, ValueError):
        return {}


def remember_write(cfg, dst, **more):
    if os.path.exists(dst):
        json.dump({**_state(cfg), "mtime": os.path.getmtime(dst), **more}, open(_state_path(cfg), "w"))


def conflicted_copies(dst):
    stem, ext = os.path.splitext(os.path.basename(dst))
    return [p for p in glob.glob(os.path.join(os.path.dirname(dst), glob.escape(stem) + "*" + ext))
            if p != dst and ("conflict" in p.lower() or "冲突" in p)]


def export():
    cfg = load_config()
    src = jm_path(cfg, cfg["tracker_file"])
    dst = os.path.expanduser(cfg["letter_share_file"])
    hand = [h for h, *_ in hand_columns(cfg)]   # the hand-filled headers to keep
    use_gsheet = bool(cfg.get("letter_share_gsheet"))
    prev, gsheet_ok = None, False
    if use_gsheet:
        try:
            from gsheet import read_writer_status
            prev, gsheet_ok = read_writer_status(cfg, hand), True
        except Exception as e:
            # never overwrite the sheet without having read what the writers entered
            print(f"WARNING: could not read the Google Sheet ({type(e).__name__}: {e}); it is left as is.")
    if prev is None:
        if recently_edited(cfg, dst) and "--force" not in sys.argv:
            print("Skipped: the shared list was edited in the last 10 minutes (someone may still be typing). "
                  "It will refresh on the next run; use --force to refresh now.")
            return
        prev = read_xlsx_status(dst, hand)
        for copy in conflicted_copies(dst):
            # Dropbox keeps both versions when two people save at once; take what was typed there too
            for k, got in read_xlsx_status(copy, hand).items():
                prev[k] = {**got, **prev.get(k, {})}
            print(f"NOTE: found {os.path.basename(copy)}; its entries were merged in. You can delete it.")
    # what was typed for a position while it was off the list (e.g. Letters? set to No for a while)
    for item in _state(cfg).get("parked", []):
        if not any(k in prev for k in item["keys"]):
            prev.update({k: item["got"] for k in item["keys"]})
    _write(cfg, trackers(cfg) or [("academic", src)], dst, hand, prev, gsheet_ok)
    remember_write(cfg, dst)


def _write(cfg, srcs, dst, hand, prev, gsheet_ok):
    rows = []
    shared = _shared_links(srcs)
    for kind, src in srcs:
        rows += _tracker_rows(cfg, src, hand, prev, kind, shared)
    blank = dt.date(2000, 1, 1) if undated_first(cfg) else dt.date(2099, 12, 31)
    rows.sort(key=lambda x: x["Deadline"] or blank)
    pages = _pages(cfg, rows, hand, prev)
    rows = [x for _, page in pages for x in page]
    # what was typed for a position that no longer needs letters (Letters? changed, or the row was
    # removed) leaves the list; say so, so it can be copied back if that was a mistake
    used = {k for x in rows for k in row_keys(x["Link"], x["Employer"], x["Position"])}
    seen, parked = set(), []
    for k, got in (prev or {}).items():
        if id(got) in seen or not k.startswith("E:"):
            continue
        seen.add(id(got))
        keys = [j for j, g in prev.items() if g is got]
        if not any(j in used for j in keys):
            # kept aside, and put back if the position returns to the list (Letters? back to Yes / Me)
            parked.append({"keys": keys, "got": got})
            print(f"NOTE: no longer on the list; kept aside until it returns: {k[2:]} -> {got}")
    remember_write(cfg, dst, parked=parked)
    _save(cfg, pages, dst, hand, gsheet_ok)


def _shared_links(srcs):
    """Links that more than one tracker row uses (one ad listing several jobs): such a link does not
    say which position an entry on the list belongs to, so those rows are matched by employer + position."""
    seen, shared = set(), set()
    for _, src in srcs:
        ws = load_workbook(src, read_only=True)["Tracker"]
        rows = ws.iter_rows(min_row=4, values_only=True)
        head = list(next(rows))
        if "Link" not in head:
            continue
        for row in rows:
            link = str(row[head.index("Link")] or "").strip()
            if link:
                (shared if link in seen else seen).add(link)
    return shared


def _tracker_rows(cfg, src, hand, prev, kind="academic", shared=()):
    """Rows needing letters from one tracker, with what writers typed on the shared list (prev)."""
    ws = load_workbook(src, data_only=False)["Tracker"]
    hdr = {ws.cell(row=4, column=c).value: c for c in range(1, ws.max_column + 1) if ws.cell(row=4, column=c).value}
    need = ["Employer", "Position", "Link", "Deadline", "Status", "Letters?"]  # Apply Via is optional; Type (or Category) too
    missing = [h for h in need if h not in hdr]
    if missing:
        raise SystemExit(f"{os.path.basename(src)} is missing columns: {missing}")

    rows = []
    for r in range(5, ws.max_row + 1):
        get = lambda h: ws.cell(row=r, column=hdr[h]).value
        emp = get("Employer")
        if not emp or str(emp).startswith("EXAMPLE"):
            continue
        if str(get("Letters?")).strip() not in ("Yes", "Me"):
            to = next((str(get(c) or "").strip() for c in ("Letters To", "Letters Via") if c in hdr), "")
            if str(get("Letters?") or "").strip() in ("No", "None", "") and to.lower().startswith("email to") \
                    and str(get("Status") or "").strip() not in ("Withdrawn", "Rejected"):
                print(f"NOTE: {emp} | {get('Position')}: Letters To says '{to[:40]}' but Letters? is "
                      f"{get('Letters?') or 'empty'}, so it is not on the list (set Yes or Me if it needs letters)")
            continue
        status = str(get("Status") or "").strip() or "Not started"
        link = get("Link") if str(get("Link") or "").strip() not in shared else None
        got = dict(next((prev[k] for k in row_keys(link, emp, get("Position")) if k in prev), {}))
        if status == "Withdrawn":
            continue
        if status == "Rejected":
            # config "letter_share_keep_rejected": keep a rejected position on the list when you had applied
            # (Submitted filled; Letters? is already Yes or Me here), so the writers can see what happened to it
            applied = "Submitted" in hdr and get("Submitted") not in (None, "")
            if not (cfg.get("letter_share_keep_rejected") and applied):
                continue
        d = get("Deadline")
        if isinstance(d, dt.datetime):
            d = d.date()
        due = get("Letters Due") if "Letters Due" in hdr else None
        if isinstance(due, dt.datetime):
            due = due.date()
        field = get("Field") if "Field" in hdr else None
        # "Letters Via" is the older name of the same optional tracker column
        letters_to = next((str(get(c) or "").strip() for c in ("Letters To", "Letters Via")
                           if c in hdr and str(get(c) or "").strip()), "") \
            or default_letters_to(get("Apply Via") if "Apply Via" in hdr else None) or "Not known yet"
        sub = get("Submitted") if "Submitted" in hdr else None
        if isinstance(sub, dt.datetime):
            sub = sub.date()
        for w in cfg["letter_writers"]:       # the mail check confirmed this letter: show it to everyone
            v = str(get(w) or "").strip() if w in hdr else ""
            if v in ("Received", "Uploaded"):
                got[w] = "Received"
            elif v == "Me":                   # you send this letter yourself (e.g. through Interfolio)
                got[w] = "Me"
        auto = cfg.get("letter_share_auto") or {}
        via = f"{letters_to} {get('Apply Via') if 'Apply Via' in hdr else ''}".lower()
        for system, writers in (auto.get("received_via") or {}).items():
            if system.lower() in via:         # these writers keep their letter in that system
                got.update({w: "Received" for w in writers if w in cfg["letter_writers"]})
        mine = next(h for h, _, kind, who in hand_columns(cfg) if kind == "comment" and who is None)
        if auto.get("email_comment") and letters_to.lower().startswith("email to"):
            have = (got.get(mine) or "").lower()
            emails = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", letters_to)
            # copy Letters To, unless the comment already gives every address (typed by hand earlier)
            if not (emails and all(e.lower() in have for e in emails)) and letters_to.lower() not in have:
                got[mine] = f"{got[mine]}\n{letters_to}" if got.get(mine) else letters_to
        for phrase in auto.get("comment_phrases") or []:
            if phrase.lower() in letters_to.lower() and phrase.lower() not in (got.get(mine) or "").lower():
                got[mine] = f"{got[mine]}\n{phrase}" if got.get(mine) else phrase
        rows.append({"Deadline": d, "Letters Due": due, "Submitted": sub, "Employer": emp, "Position": get("Position"),
                     "Type": next((get(c) for c in ("Type", "Category") if c in hdr), None),
                     "Field": field,
                     "Letters To": letters_to, "Link": get("Link"), "Status": status,
                     "Kind": kind, "Me": str(get("Letters?")).strip() == "Me", "Letter": (cfg.get("letter_share_letters") or {}).get(kind, ""),
                     **{h: got.get(h, "") for h in hand}})
    return rows


def _pages(cfg, rows, hand, prev):
    """[(sheet title, rows)]: the main page (Letters? = Yes), and with config["letter_share_archive"] a
    second page for Letters? = Me (letters the writers upload once, e.g. to Interfolio, and the user
    sends on); its summary rows go at the top of the main page (optional "status" and "submitted",
    an ISO date, fill their Status and I Applied On)."""
    arch = cfg.get("letter_share_archive") or {}
    if not arch.get("sheet"):
        return [("Letter Requests", rows)]
    moved = [x for x in rows if x["Me"]]
    stay = [x for x in rows if not x["Me"]]
    names, today = cfg.get("letter_share_letters") or {}, dt.date.today()
    top = []
    for s in arch.get("summary", []):
        label = names.get(s["letter"], s["letter"])
        pos = s.get("position") or f"One {label.lower()} letter for every {label.lower()} position on the second page"   # not the tab name: it is the row's key
        got = dict(next((prev[k] for k in row_keys(None, s["name"], pos) if k in prev), {}))
        got.update({w: "Received" for w in s.get("received", []) if w in cfg["letter_writers"]})
        due = [x["Deadline"] for x in moved if x["Kind"] == s["letter"] and x["Deadline"] and x["Deadline"] >= today]
        sent = s.get("submitted")      # when the letter was set up to go to every position, e.g. "2026-11-01"
        top.append({"Deadline": min(due, default=None), "Letters Due": None, "Employer": s["name"],
                    "Submitted": dt.date.fromisoformat(sent) if sent else None,
                    "Position": pos, "Type": None, "Field": None, "Link": None, "Status": s.get("status", ""), "Pinned": True,
                    "Letters To": s.get("letters_to") or "Upload once; I send it to each position",
                    "Kind": s["letter"], "Letter": label, **{h: got.get(h, "") for h in hand}})
    return [("Letter Requests", top + stay), (arch["sheet"], moved)]


def _note(cfg, title):
    if title == "Letter Requests":
        return (f"Positions that need a letter, soonest deadline first. Once I submit (Status = Submitted, "
                f"'I Applied On' filled), the application system sends each of you the upload request. "
                f"Letters Due is when your letter should be in. "
                f"Please mark your own column Sent / Waiting; it changes to Received when the system confirms your letter. "
                f"Me means I send your letter myself (e.g. through Interfolio), so there is nothing to do. "
                f"Comments are welcome in your Comments column; everything else is locked. Last updated "
                f"{dt.date.today().strftime('%B %-d, %Y')}. Thank you for your support!")
    return ((cfg.get("letter_share_archive") or {}).get("note") or
            "Positions whose letters you do not send one by one: you upload a letter once and I send it on. "
            "Please mark the summary rows at the top of the first page instead.") + \
        f" Last updated {dt.date.today().strftime('%B %-d, %Y')}."


def _save(cfg, pages, dst, hand, gsheet_ok):
    wb = Workbook()
    pushes = []
    for i, (title, rows) in enumerate(pages):
        sh = wb.active if i == 0 else wb.create_sheet()
        pushes.append(_fill(cfg, sh, title, rows, hand))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    wb.save(dst)
    for (title, rows), _ in zip(pages, pushes):
        print(f"{len(rows)} position(s) -> {dst} [{title}]")

    if gsheet_ok:
        # a Google failure (offline, bad key) must not stop the mail check / tracker update that called us
        try:
            from gsheet import push_letter_list
            memory = _state(cfg).get("sheets", {})
            for (title, rows), (sh, cols, table, LINK, DATES, STATUS, HAND) in zip(pages, pushes):
                url = push_letter_list(cfg, sh["A1"].value, sh["A2"].value, cols, table, link_col=LINK, date_cols=DATES,
                                       status_col=STATUS, status_colors=STATUS_COLORS, hand_cols=HAND,
                                       frozen_cols=frozen_cols(cfg), hide=cfg.get("letter_share_hide", []),
                                       sheet=None if title == "Letter Requests" else title,
                                       pinned=sum(1 for x in rows if x.get("Pinned")),
                                       memory=memory.setdefault(title, {}))
                print(f"{len(rows)} position(s) -> Google Sheet {url} [{title}]")
            remember_write(cfg, dst, sheets=memory)
        except Exception as e:
            print(f"WARNING: Google Sheet not updated ({type(e).__name__}: {e}); the Excel file was saved.")


def _fill(cfg, sh, title, rows, hand):
    """Write one page of the list into worksheet sh; returns what the Google Sheet push needs."""
    FONT = "Arial"
    accent = cfg.get("accent_color", "0021A5")
    fb = Font(name=FONT, size=10)
    fh = Font(name=FONT, size=10, bold=True, color="FFFFFF")
    side = Side(style="thin", color="D0D0D0")
    bd = Border(left=side, right=side, top=side, bottom=side)
    wrap = Alignment(wrap_text=True, vertical="top")
    ctr = Alignment(horizontal="center", vertical="top", wrap_text=True)

    sh.title = title
    sh["A1"] = f"Recommendation Letter Requests · {cfg['name']} · {cfg.get('season', '').replace('-', '–')}"
    if title != "Letter Requests":
        sh["A1"] = f"{title} · {cfg['name']}"
    sh["A1"].font = Font(name=FONT, size=15, bold=True, color=accent)
    sh["A2"] = _note(cfg, title)
    sh["A2"].font = Font(name=FONT, size=10, italic=True, color="555555")
    # text cannot overflow past the frozen columns, so the title and note wrap inside them
    for r in (1, 2):
        sh.merge_cells(start_row=r, start_column=1, end_row=r, end_column=frozen_cols(cfg))
        sh.cell(row=r, column=1).alignment = Alignment(wrap_text=True, vertical="top")
    # no formulas: the file is mostly viewed in a browser preview (Dropbox/OneDrive), which does not
    # recalculate them, so a "Days Left" formula would show up blank
    cols = [("#", 5), ("Employer", 30), ("Position", 32), ("Type", 16), ("Field", 20),
            ("Link", 30), ("Letters To", 26), ("Deadline", 13), ("Status", 13), ("I Applied On", 13), ("Letters Due", 13)]
    letters = bool(cfg.get("letter_share_letters"))     # which of the writer's letters (e.g. academic / consulting)
    if letters:
        cols.append(("Letter", 16))
    LINK, STATUS, DATES = 6, 9, (8, 10, 11)
    frozen_width = sum(w for _, w in cols[:frozen_cols(cfg)])
    sh.row_dimensions[1].height = 20 * _lines(sh["A1"].value, 1.6, frozen_width)
    sh.row_dimensions[2].height = 13 * _lines(sh["A2"].value, 1.0, frozen_width)
    HAND = [(len(cols) + 1 + i, kind, who) for i, (_, _, kind, who) in enumerate(hand_columns(cfg))]
    cols += [(h, w) for h, w, *_ in hand_columns(cfg)]
    WCOLS = [c for c, kind, _ in HAND if kind == "status"]
    for i, (h, w) in enumerate(cols, start=1):
        c = sh.cell(row=4, column=i, value=h)
        c.font = fh; c.fill = PatternFill("solid", fgColor=accent); c.alignment = ctr; c.border = bd
        sh.column_dimensions[L(i)].width = w
    num = iter(range(1, len(rows) + 1))       # pinned summary rows carry no number
    table = [["" if x.get("Pinned") else next(num), x["Employer"], x["Position"], x["Type"], x["Field"], x["Link"],
              x["Letters To"], x["Deadline"], x["Status"], x["Submitted"], x["Letters Due"]]
             + ([x.get("Letter", "")] if letters else []) + [x[h] for h in hand] for x in rows]
    for k, (x, vals) in enumerate(zip(rows, table), start=1):
        r = 4 + k
        for i, v in enumerate(vals, start=1):
            c = sh.cell(row=r, column=i, value=v)
            c.font = fb; c.border = bd
            c.alignment = ctr if i in (1, STATUS, *DATES, *WCOLS) else wrap
        for i in DATES:
            sh.cell(row=r, column=i).number_format = "mmm d, yyyy"
        if x["Link"]:
            sh.cell(row=r, column=LINK).hyperlink = x["Link"]
            sh.cell(row=r, column=LINK).font = Font(name=FONT, size=10, color="0563C1", underline="single")
    if not rows:
        sh["A5"] = "No positions need letters yet."
        sh["A5"].font = fb
    last = 4 + max(len(rows), 1)
    for c0, c1, choices in [(STATUS, STATUS, STATUS_COLORS)] + [(c, c, WRITER_CHOICES) for c in WCOLS]:
        a, b = L(c0), L(c1)
        for text, bg, fg in choices:
            sh.conditional_formatting.add(f"{a}5:{b}{last}", FormulaRule(
                formula=[f'{a}5="{text}"'], fill=PatternFill("solid", fgColor=bg), font=Font(name=FONT, color=fg)))
    sh.freeze_panes = sh.cell(row=5, column=frozen_cols(cfg) + 1)
    sh.sheet_view.showGridLines = False
    # locked except the hand-filled columns (writer status and comments), which anyone with the link can edit
    for c, kind, _ in HAND:
        for r in range(5, max(last, 5) + 1):
            sh.cell(row=r, column=c).protection = Protection(locked=False)
    if rows:
        dv = DataValidation(type="list", formula1='"' + ",".join(t for t, *_ in WRITER_CHOICES) + '"', allow_blank=True)
        sh.add_data_validation(dv)
        for c in WCOLS:
            dv.add(f"{L(c)}5:{L(c)}{last}")
    sh.protection.sheet = True          # no password, so you can still unprotect locally
    # ...but still let viewers hide/resize columns and rows, sort and filter (False = allowed)
    for opt in ("formatColumns", "formatRows", "sort", "autoFilter"):
        setattr(sh.protection, opt, False)
    # columns to hide on every export (headers, e.g. ["Letters To"]); set in config.json
    for i, (h, _) in enumerate(cols, start=1):
        if h in cfg.get("letter_share_hide", []):
            sh.column_dimensions[L(i)].hidden = True
    return sh, cols, table, LINK, DATES, STATUS, HAND


if __name__ == "__main__":
    export()
