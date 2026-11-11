"""Pull new academic/policy postings from JOE, EconJobMarket, Chronicle and Inside Higher Ed and pre-filter them.

  python3 scripts/scan_postings.py            # writes <job_market_dir>/08_Applications/scan_new.json
  python3 scripts/scan_postings.py --all      # ignore the 'already seen' list (for testing)
  python3 scripts/scan_postings.py show [start] [count]   # compact list of candidates for triage
  python3 scripts/scan_postings.py text <n> [<n> ...]     # full text of candidates by number

Sources (all public, machine-readable):
  JOE: the AEA's XML export of current listings
  EJM: EconJobMarket's public JSON feed of ads
  IMF: the IMF's Workday career site (public JSON API)
  WB: the World Bank Group's Cornerstone career site (public search API; economics/research titles)
  CHE / IHE: Chronicle of Higher Education Jobs and Inside Higher Ed Careers (RSS search
  feeds, newest first; strong on teaching-focused and regional colleges). Economics category,
  plus optional extra categories from config (scan.education_keywords, scan.extra_categories,
  e.g. Family & Consumer Sciences) whose ads must name one of the user's keywords.
  APSIA: the job board of the Association of Professional Schools of International Affairs
  (RSS; policy schools' faculty searches, often not on JOE). Only faculty ads that mention
  economics are kept.
  Alert emails (optional, config scan.alert_mail): job-alert emails from boards that block
  automated access, such as HigherEdJobs, read from the Mail app like the industry scan's
  LinkedIn / Indeed alerts. The board itself is never fetched and no email link is opened.

Rule-based pre-filter (settings in config.json "scan"): section / position type, rank
(drops senior-only and postdoc/visiting), field (JEL prefixes, categories, keywords),
deadline not passed, not already seen, not already in the tracker. JOE and EJM nonacademic
postings skip the section, rank and field rules: all of them reach Leads, Skip included
(industry firms go to the industry Leads, policy jobs to the academic Leads plus a copy there). What survives is
written to scan_new.json for Claude to read in full and judge fit (see skills/econ-job-scan).
Only postings the rules drop are remembered as seen here; candidates stay new until Claude has
judged them (leads.py add writes every judged posting, Skip included, to Leads and marks it seen),
so a run that is never finished does not lose them.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request

from openpyxl import load_workbook

from common import jm_path, load_config, norm_link, trackers

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/129 Safari/537.36 (econ-job-market-kit scanner)"}
JOE_LIST = "https://www.aeaweb.org/joe/listings"
EJM_JSON = "https://backend.econjobmarket.org/data/zz_public/json/Ads"
RSS_SITES = {"CHE": "https://jobs.chronicle.com/jobsrss/?PositionType=12",           # Economics category
             "IHE": "https://careers.insidehighered.com/jobsrss/?FacultyJobs=57"}  # Economics faculty
# Education categories: read only when config scan.education_keywords is set, and only ads whose
# title or teaser matches one of those keywords (schools of education hiring in education policy,
# economics of education, quantitative methods ...); the categories are large and mostly unrelated
EDU_RSS = {"CHE": "https://jobs.chronicle.com/jobsrss/?PositionType=24",
           "IHE": "https://careers.insidehighered.com/jobsrss/?FacultyJobs=12"}
# Other categories work the same way, from config scan.extra_categories: a list of
#   {"name": "Family & Consumer Sciences", "feeds": [<Chronicle / IHE jobsrss URLs>], "keywords": [...]}
# e.g. Chronicle PositionType=87 (Family & Consumer Sciences), 88 (Human Development);
# IHE FacultyJobs=63 (Other Social Sciences). Ads must name a keyword in the title or teaser.
BOARD_HOSTS = {"jobs.chronicle.com": "CHE", "careers.insidehighered.com": "IHE"}
APSIA_RSS = "https://apsia.org/job-and-internship-openings/feed/"      # WordPress feed, full text included
IMF_JOBS = "https://imf.wd5.myworkdayjobs.com/wday/cxs/imf/IMF"        # Workday public job API
WB_SITE = "https://worldbankgroup.csod.com/ux/ats/careersite/1/home?c=worldbankgroup"
WB_SEARCH = "https://us.api.csod.com/rec-job-search/external/jobs"      # Cornerstone public search
WB_TITLES = re.compile(r"econom|research|young professional|data scien|statistic", re.I)
RSS_DAYS = 120      # ignore RSS ads posted longer ago than this (boards keep old pooled ads)
RSS_PAGES = 20      # 20-25 ads per page

JUNIOR = re.compile(r"assistant prof|lecturer|instructor|teaching|tenure[- ]track|open rank|economist|"
                    r"researcher|research (?:associate|fellow|scientist)|fellow\b|scientist|official|"
                    r"policy|analyst|all ranks|any rank|job market", re.I)
EXCLUDE = re.compile(r"post-?doc|visiting|pre-?doc|research assistant|phd (?:student|position|fellowship)|"
                     r"doctoral (?:student|fellowship)|adjunct|part-time|dean|chair\b|director|head of|"
                     r"intern(?:ship)?\b|summer|stagiaire|unsolicited|spontan", re.I)
VISA = re.compile(r"[^.]*(?:sponsor|citizen|permanent resident|green card|work authori[sz]ation|"
                  r"authori[sz]ed to work|right to work|visa|security clearance)[^.]*\.", re.I)
OTHER_FIELD = re.compile(r"financ|marketing|accounting|management|philosoph|real estate|business law|"
                         r"information systems|entrepreneur|supply chain|operations", re.I)


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", errors="ignore")


def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def joe_postings():
    page = fetch(JOE_LIST)
    m = re.search(r'href="(/joe/resultset_output\.php\?mode=full_xml[^"]*)"', page)
    if not m:
        raise RuntimeError("JOE export link not found")
    xml = fetch("https://www.aeaweb.org" + html.unescape(m.group(1)))
    # positions sit inside <year joe_year_ID="2026"><issue joe_issue_ID="2">; the listing URL
    # is JOE_ID=<year>-<2-digit issue>_<jp_id>
    marks = [(m.start(), "year" if m.group(1) else "issue", m.group(2) or m.group(4)) for m in
             re.finditer(r'<(year) joe_year_ID="(\d+)"|<(issue) joe_issue_ID="(\d+)"', xml)]
    out = []
    for p in re.finditer(r"<position jp_id=\"(\d+)\">(.*?)</position>", xml, re.S):
        jid, body = p.group(1), p.group(2)
        year = next((v for pos, k, v in reversed(marks) if k == "year" and pos < p.start()), "")
        issue = next((v for pos, k, v in reversed(marks) if k == "issue" and pos < p.start()), "")
        g = lambda t: clean((re.search(rf"<{t}>(.*?)</{t}>", body, re.S) or [None, ""])[1])
        countries = re.findall(r"<country>(.*?)</country>", body)
        cities = re.findall(r"<city>(.*?)</city>", body)
        out.append({
            "source": "JOE", "id": "JOE-" + jid,
            "url": (f"https://www.aeaweb.org/joe/listing.php?JOE_ID={year}-{int(issue):02d}_{jid}"
                    if year and issue else "https://www.aeaweb.org/joe/listings"),
            "section": g("jp_section"), "title": g("jp_title"),
            "employer": g("jp_institution"),
            "department": " / ".join(x for x in (g("jp_division"), g("jp_department")) if x),
            "location": ", ".join(x for x in (clean(cities[0]) if cities else "",
                                              clean(countries[0]) if countries else "") if x),
            "deadline": g("jp_application_deadline")[:10],
            "fields": [c for c in re.findall(r"<jc_code>(.*?)</jc_code>", body)],
            "field_names": [clean(c) for c in re.findall(r"<jc_description>(.*?)</jc_description>", body)],
            "text": g("jp_full_text"),
        })
    return out


def ejm_postings():
    out = []
    for a in json.loads(fetch(EJM_JSON)):
        loc = (a.get("locations") or [{}])[0] or {}
        out.append({
            "source": "EJM", "id": "EJM-" + a["url"].rstrip("/").split("/")[-1], "url": a["url"],
            "section": "; ".join(t["name"] for t in a.get("position_types") or []),
            "title": clean(a.get("adtitle")), "employer": clean(a.get("name")),
            "department": clean(a.get("department")),
            "location": ", ".join(x for x in (loc.get("city"), loc.get("country_code")) if x),
            "deadline": (a.get("deadline_date") or a.get("enddate") or "")[:10],
            "end": (a.get("enddate") or "")[:10],
            "fields": [], "field_names": [c["name"] for c in a.get("categories") or []],
            "text": clean(a.get("adtext")),
        })
    return out


def post_json(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={**UA, "Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def imf_postings():
    """All open IMF jobs (usually a few dozen) from its Workday career site."""
    out, offset = [], 0
    while True:
        d = post_json(IMF_JOBS + "/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": ""})
        for j in d.get("jobPostings", []):
            info = json.loads(fetch(IMF_JOBS + j["externalPath"])).get("jobPostingInfo", {})
            m = re.search(r"(\d{2})/(\d{2})/(\d{4})", " ".join(j.get("bulletFields") or []) + " " +
                          str(info.get("jobPostingEndDateAsText") or ""))
            out.append({"source": "IMF", "id": "IMF-" + str(info.get("jobReqId") or j["externalPath"].split("_")[-1]),
                        "url": "https://imf.wd5.myworkdayjobs.com/en-US/IMF" + j["externalPath"],
                        "section": "Full-Time Nonacademic", "title": clean(j.get("title")), "employer": "IMF",
                        "department": "", "location": clean(j.get("locationsText")),
                        "deadline": f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else "",
                        "fields": [], "field_names": [], "text": clean(info.get("jobDescription"))})
        offset += 20
        if offset >= d.get("total", 0) or not d.get("jobPostings"):
            break
    return out


def wb_postings():
    """World Bank Group jobs (Cornerstone career site); keeps economics/research-type titles only."""
    page = fetch(WB_SITE)
    token = json.loads(re.search(r"csod\.context=(\{.*?\});", page, re.S).group(1))["token"]
    out, n = [], 1
    while True:
        body = {"careerSiteId": 1, "careerSitePageId": 1, "pageNumber": n, "pageSize": 100, "cultureId": 1,
                "searchText": "", "cultureName": "en-US", "states": [], "countryCodes": [], "cities": [],
                "placeID": "", "radius": None, "postingsWithinDays": None, "customFieldCheckboxKeys": [],
                "customFieldDropdowns": [], "customFieldRadios": []}
        reqs = post_json(WB_SEARCH, body, {"Authorization": "Bearer " + token})["data"]["requisitions"]
        for r in reqs:
            if not WB_TITLES.search(r.get("displayJobTitle") or ""):
                continue
            loc = (r.get("locations") or [{}])[0] or {}
            m = re.match(r"(\d+)/(\d+)/(\d{4})", r.get("postingExpirationDate") or "")
            out.append({"source": "WB", "id": f"WB-{r['requisitionId']}",
                        "url": f"https://worldbankgroup.csod.com/ux/ats/careersite/1/home/requisition/{r['requisitionId']}?c=worldbankgroup",
                        "section": "Full-Time Nonacademic", "title": clean(r.get("displayJobTitle")),
                        "employer": "World Bank Group", "department": "",
                        "location": ", ".join(x for x in (loc.get("city"), loc.get("country")) if x),
                        "deadline": f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else "",
                        "fields": [], "field_names": [], "text": clean(r.get("externalDescription"))})
        if len(reqs) < 100:
            break
        n += 1
    return out


def rss_postings(src, feed=None, label=None, keywords=None):
    """Ads in the Economics category of a Madgex job board's RSS feed, or in another category
    (feed, label) whose ads keep() passes only when they name one of `keywords`.
    Full text is fetched later (rss_details) only for ads that pass the filter, to keep requests few."""
    import email.utils
    out, seen = [], set()
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=RSS_DAYS)
    feed = feed or RSS_SITES[src]
    sep = "&" if "?" in feed else "?"
    for page in range(1, RSS_PAGES + 1):
        items = re.findall(r"<item>(.*?)</item>", fetch(f"{feed}{sep}page={page}"), re.S)
        if not items:
            break
        for it in items:
            g = lambda t: html.unescape((re.search(rf"<{t}>(.*?)</{t}>", it, re.S) or [None, ""])[1]).strip()
            link = g("link").split("?")[0]
            m = re.search(r"/job/(\d+)/", link)
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            try:
                if email.utils.parsedate_to_datetime(g("pubDate")) < cutoff:
                    continue
            except (TypeError, ValueError):
                pass
            emp, _, title = clean(g("title")).partition(": ")
            if not title:
                emp, title = "", emp
            x = {"source": src, "id": f"{src}-{m.group(1)}", "url": link,
                 "section": f"Academic ({label} category)" if label else "Academic",
                 "title": title, "employer": emp, "department": "", "location": "", "deadline": "",
                 "fields": [], "field_names": [], "text": clean(g("description"))}
            if keywords is not None:
                x["kw"] = list(keywords)
            out.append(x)
    return out


def extra_feeds(sc):
    """(name, function) for each extra board category in config: the Education category when
    scan.education_keywords is set, plus every scan.extra_categories entry."""
    cats = []
    if sc.get("education_keywords"):
        cats.append({"name": "Education", "feeds": list(EDU_RSS.values()), "keywords": sc["education_keywords"]})
    cats += [c for c in sc.get("extra_categories") or [] if c.get("feeds") and c.get("keywords")]
    out = []
    for c in cats:
        for url in c["feeds"]:
            src = BOARD_HOSTS.get(re.sub(r"^https?://([^/]+).*", r"\1", url))
            if not src:
                continue        # only Madgex boards (Chronicle, Inside Higher Ed) are read this way
            out.append((f"{src} {c['name']}",
                        lambda src=src, url=url, c=c: rss_postings(src, url, c["name"], c["keywords"])))
    return out


def apsia_postings():
    """Faculty ads on the APSIA job board (staff jobs and internships share the feed; keep() drops
    ads that never mention economics). The feed carries the full ad, so no page is fetched."""
    import email.utils
    out = []
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=RSS_DAYS)
    for it in re.findall(r"<item>(.*?)</item>", fetch(APSIA_RSS), re.S):
        g = lambda t: re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(rf"<{t}(?: [^>]*)?>(.*?)</{t}>", it, re.S)
                                                         or [None, ""])[1])
        m = re.search(r"[?&](?:#038;)?p=(\d+)", g("guid"))
        title = clean(g("title"))
        if not m or not re.search(r"professor|lecturer|faculty|instructor", title, re.I):
            continue
        try:
            if email.utils.parsedate_to_datetime(g("pubDate").strip()) < cutoff:
                continue
        except (TypeError, ValueError):
            pass
        poster = clean(g("dc:creator"))      # the school, or "APSIA" when APSIA staff posted it
        out.append({"source": "APSIA", "id": f"APSIA-{m.group(1)}", "url": clean(g("link")),
                    "section": "Academic (policy school)", "title": title,
                    "employer": "" if poster.upper() == "APSIA" else poster,
                    "department": "", "location": "", "deadline": "", "fields": [], "field_names": [],
                    "text": clean(g("description"))})     # content:encoded only holds "appeared first on"
    return out


def alert_postings(m, state):
    """Postings listed in job-alert emails (config scan.alert_mail, same layout as industry.alert_mail).
    Returns the postings and the ids of the emails read; the emails' links are never opened."""
    from industry_scan import alert_jobs, alert_messages
    msgs = alert_messages(m, set(state.get("mail_seen", [])))
    out = []
    for msg in msgs:
        for x in alert_jobs(msg):
            out.append({"source": x["source"], "id": x["id"], "url": x["url"] or x.get("email_link", ""),
                        "section": "Academic (email alert)", "title": x["title"], "employer": x["employer"],
                        "department": "", "location": x["location"], "deadline": "", "fields": [],
                        "field_names": [], "text": "EMAIL: " + x["context"], "alert": x["alert"]})
    return out, [msg["id"] for msg in msgs]


def rss_details(x):
    """Fill location and full text from the job page (Madgex layout)."""
    page = fetch(x["url"])
    dd = lambda k: clean((re.search(rf'<dt class="mds-list__key">{k}</dt>\s*<dd[^>]*>(.*?)</dd>', page, re.S)
                          or [None, ""])[1])
    x["location"] = dd("Location").replace(", United States", "")
    x["employer"] = x["employer"] or dd("Employer")
    body = re.search(r'<section class="mds-tabs__panel" id="job-description">(.*?)</section>', page, re.S)
    if body:
        x["text"] = clean(re.sub(r"<(script|style).*?</\1>", " ", body.group(1), flags=re.S))
    m = re.search(r"(?:deadline|review of applications|applications will be reviewed|priority consideration)"
                  r"[^.]{0,80}?((?:January|February|March|April|May|June|July|August|September|October|November|"
                  r"December) \d{1,2},? 20\d\d)", x["text"], re.I)
    if m:
        try:
            x["deadline"] = dt.datetime.strptime(m.group(1).replace(",", ""), "%B %d %Y").date().isoformat()
        except ValueError:
            pass


def keep(x, sc, today):
    why = []
    if x["source"] in ("JOE", "EJM") and "nonacademic" in x["section"].lower():
        # every JOE / EJM nonacademic posting (JOE: full-time and "Other Nonacademic"; EJM: "Other
        # nonacademic") reaches Leads, Skip included, so the user sees what was passed over;
        # only a passed deadline or listing end drops it here
        if (x["deadline"] and x["deadline"] < today) or (x.get("end") and x["end"] < today):
            return False, "deadline"
        return True, ""
    if x["source"] == "JOE":
        if x["section"] not in sc["joe_sections"]:
            return False, "section"
    elif x["source"] in ("IMF", "WB"):
        pass        # institutions' own career sites; Claude judges fit
    elif x["source"] in RSS_SITES or x.get("alert"):
        pass        # Economics category of academic boards / the user's own alerts; fields judged later
    elif x["source"] == "APSIA":
        if not re.search(r"econom", x["title"] + " " + x["text"], re.I):
            return False, "field"     # international relations, security, area studies ...
    else:
        types = [t.strip() for t in x["section"].split(";")]
        if not any(t in sc["ejm_position_types"] for t in types):
            return False, "type"
        if x.get("end") and x["end"] < today:
            return False, "expired"
    head = x["title"] + " " + x["section"]
    if EXCLUDE.search(x["title"]) and not re.search(r"assistant prof|lecturer", x["title"], re.I):
        return False, "rank"
    if re.search(r"adjunct|part\s*-?\s*time|\bPT\b", x["title"], re.I):
        return False, "rank"
    named = "kw" in x and any(k.lower() in x["title"].lower() for k in x["kw"])   # e.g. "Personal Financial Planning"
    if (x["source"] in RSS_SITES and OTHER_FIELD.search(x["title"])
            and not re.search(r"econ", x["title"], re.I) and not named):
        return False, "field"
    if "kw" in x:      # extra category (Education, Family & Consumer Sciences ...): must name a keyword
        head_text = (x["title"] + " " + x["text"]).lower()
        if not any(k.lower() in head_text for k in x["kw"]):
            return False, "field"
    board = x["source"] in RSS_SITES or x["source"] == "APSIA" or x.get("alert")
    generic = board and re.search(r"faculty|professor", x["title"], re.I)
    if not (JUNIOR.search(head) or generic) and "Assistant Professor" not in x["section"] and "Lecturer" not in x["section"]:
        return False, "rank"
    if x["deadline"] and x["deadline"] < today and x["source"] in ("JOE", "IMF", "WB"):
        return False, "deadline"
    if board:
        return True, ""
    if "nonacademic" in x["section"].lower():
        return True, ""     # policy jobs: field labels are broad; Claude judges fit from the full text
    text = (x["text"] + " " + " ".join(x["field_names"]) + " " + x["title"]).lower()
    open_field = x["field_names"] and all(n.lower().startswith("general") for n in x["field_names"])
    field_ok = (open_field      # JOE "General" only: often an open-field search; Claude reads the ad
                or any(f.startswith(tuple(sc["field_jel_prefixes"])) for f in x["fields"])
                or any(c in sc["ejm_categories"] for c in x["field_names"])
                or any(k in text for k in sc["field_keywords"]))
    if not field_ok:
        return False, "field"
    return True, ""


def main():
    cfg = load_config()
    sc = cfg["scan"]
    apps = jm_path(cfg, os.path.dirname(cfg["tracker_file"]))
    state_path = os.path.join(apps, "scan_state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {"seen": []}
    seen = set() if "--all" in sys.argv else set(state["seen"])

    tracked = set()      # links already in any tracker (academic or industry), Tracker or Leads sheet
    for _, tracker in trackers(cfg):
        wb = load_workbook(tracker, read_only=True)
        for name in ("Tracker", "Leads"):
            if name in wb.sheetnames:
                for row in wb[name].iter_rows(values_only=True):
                    for v in row:       # links anywhere in a cell, including "also posted at" in Flags
                        if isinstance(v, str):
                            tracked |= {norm_link(u) for u in re.findall(r"https?://[^\s,;]+", v)}

    today = dt.date.today().isoformat()
    posts, errors = [], []
    sources = [("JOE", joe_postings), ("EJM", ejm_postings),
               ("CHE", lambda: rss_postings("CHE")), ("IHE", lambda: rss_postings("IHE")),
               ("IMF", imf_postings), ("WB", wb_postings), ("APSIA", apsia_postings)]
    sources += extra_feeds(sc)
    for name, fn in sources:
        try:
            posts += fn()
        except Exception as e:  # keep going if one source is down
            errors.append(f"{name}: {e}")
    m = sc.get("alert_mail") or {}
    mail_read = []
    if m.get("account") and not m["account"].startswith("<") and "--no-mail" not in sys.argv:
        try:
            got, mail_read = alert_postings(m, state)
            posts += got
        except (Exception, SystemExit) as e:
            errors.append(f"alert mail: {e}")

    # an ad can sit in several categories of one board (Economics and Family & Consumer Sciences),
    # or one feed can serve two extra categories: judge it once. A copy from the Economics feed
    # (no keyword rule) wins; copies from extra categories pool their keywords, so one category's
    # keyword rule never drops an ad another category wants and marks it seen
    first = {}
    for x in posts:
        f = first.setdefault(x["id"], x)
        if f is not x and "kw" in f:
            if "kw" in x:
                f["kw"] = f["kw"] + [k for k in x["kw"] if k not in f["kw"]]
            else:
                first[x["id"]] = x
    posts = list(first.values())

    stats, new, dropped = {}, [], set()
    for x in posts:
        if x["id"] in seen or norm_link(x["url"]) in tracked:
            stats["seen"] = stats.get("seen", 0) + 1
            continue
        ok, reason = keep(x, sc, today)
        if ok and x["source"] in RSS_SITES:
            try:
                rss_details(x)
            except Exception as e:
                errors.append(f"{x['source']} page {x['url']}: {e}")
            if x["deadline"] and x["deadline"] < today:
                ok, reason = False, "deadline"
        if ok:
            # work-authorization sentences, kept even when the ad text is cut below
            x["visa_text"] = " ".join(dict.fromkeys(m.strip() for m in VISA.findall(x["text"])))[:800]
            x["text"] = x["text"][:5000]
            x.pop("end", None)
            new.append(x)
        else:
            stats[reason] = stats.get(reason, 0) + 1
            dropped.add(x["id"])

    # the same job is often posted on several boards: keep one (JOE > EJM > CHE > IHE), remember the other link
    def key(x):
        emp = re.sub(r"\(.*?\)", "", x["employer"].lower())
        emp = re.sub(r"[^a-z]", "", emp.replace("university", "").replace("the", ""))[:20]
        ttl = " ".join([w for w in re.findall(r"[a-z]+", x["title"].lower()) if w not in ("of", "in", "and", "the")][:3])
        return emp + "|" + ttl
    merged = {}
    order = {"JOE": 0, "EJM": 1, "IMF": 2, "WB": 3, "CHE": 4, "IHE": 5, "APSIA": 6}   # alert emails last
    for x in sorted(new, key=lambda x: order.get(x["source"], 9)):
        k = key(x)
        if k in merged:
            merged[k].setdefault("also_at", []).append(x["url"])
            stats["duplicate"] = stats.get("duplicate", 0) + 1
        else:
            merged[k] = x
    new = sorted(merged.values(), key=lambda x: x["deadline"] or "9999")
    for x in new:
        x["summary"] = x["text"][:1200]

    out_path = os.path.join(apps, "scan_new.json")
    json.dump({"date": today, "errors": errors, "filtered_out": stats, "candidates": new},
              open(out_path, "w"), indent=1, ensure_ascii=False)
    # remember what the rules dropped; candidates are marked seen by leads.py add once judged
    state["seen"] = sorted(set(state["seen"]) | dropped)
    state["mail_seen"] = sorted(set(state.get("mail_seen", [])) | set(mail_read))
    state["last_run"] = today
    json.dump(state, open(state_path, "w"))
    print(f"{len(posts)} postings fetched, {len(new)} new candidates -> {out_path}")
    print("filtered out:", stats, "| errors:", errors or "none")


def view():
    """Read scan_new.json in pieces, so Claude never needs ad-hoc scripts (each needs approval)."""
    cfg = load_config()
    path = os.path.join(jm_path(cfg, os.path.dirname(cfg["tracker_file"])), "scan_new.json")
    data = json.load(open(path, encoding="utf-8"))
    c = data["candidates"]
    if sys.argv[1] == "show":
        start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        count = int(sys.argv[3]) if len(sys.argv) > 3 else 40
        if start == 0:
            print(f"scan date {data['date']} | {len(c)} candidates | errors: {data['errors'] or 'none'} "
                  f"| filtered out: {data['filtered_out']}\n")
        for n in range(start, min(start + count, len(c))):
            x = c[n]
            print(f"#{n} [{x['source']}] {x['employer']} | {x['title']} | {x['section']} | {x['location']} | "
                  f"deadline {x['deadline'] or '?'} | fields: {', '.join(x['field_names'][:6]) or '-'}")
            if x.get("visa_text"):
                print(f"   VISA: {x['visa_text'][:300]}")
            print(f"   {x['summary'][:500]}\n")
        if start + count < len(c):
            print(f"... next: show {start + count} {count}")
    else:
        for n in sys.argv[2:]:
            x = c[int(n)]
            print(f"#{n} [{x['source']}] {x['employer']} | {x['title']} | {x['url']}")
            print(f"also at: {x.get('also_at') or '-'} | deadline {x['deadline'] or '?'} | {x['location']}")
            print(f"VISA: {x.get('visa_text') or '(nothing in ad)'}")
            print(x["text"] + "\n" + "-" * 60)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("show", "text"):
        view()
    else:
        main()
