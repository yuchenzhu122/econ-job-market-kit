"""Build a one-page academic cover letter PDF.

  python3 scripts/make_letter.py --employer "State University" --dept "Department of Economics" \
      --position "Assistant Professor of Economics" --variant research \
      --fit "Two to four sentences on why this department."

--variant research   research first (research universities, policy schools): opening, --match, research,
                     short teaching, --fit, closing; adds an "agenda" paragraph when the knowledge base has one
--variant teaching   teaching first (teaching-focused jobs at universities, including those with graduate
                     programs): opening, --match (how you meet this ad), teaching, research, --fit (why this
                     school), closing
--variant lac        the same order for liberal arts colleges; uses "<key>_lac" paragraphs where the
                     knowledge base has them (e.g. teaching_approach_lac, research_brief_lac)
--variant research_first   for jobs that ask for no research statement, whatever the kind of school: the
                     research statement's opening (intro_research), research (jmp_q, other_research_q, or
                     jmp, other_research), teaching (teaching_bridge), then --match, --fit, --diversity,
                     --mission, --interest and the closing; empty paragraphs are left out
--variant industry   industry jobs: kb opener, --body (flagship project + matching experience), --fit
                     ("why them"), kb closer; one page, to <industry dir>/<Employer> - <position>/
See skills/econ-cover-letter/templates.md for what each paragraph does.

Shared paragraphs come from My Materials/00-knowledge-base/10-cover-letter-kb.md (one "## <key>"
section per paragraph, plain text: & and quotes are escaped for you), and otherwise from
config.json ("cover_letter", written in LaTeX). The paragraphs written for one posting:
  --match, --fit         how you meet this ad / why this school (all variants)
  --interest             why you want this position (an ad that asks the letter to describe interest)
  --diversity            working with students of every background (an ad that asks for it)
  --mission              the school's mission (e.g. a religious or civic mission the ad names)
  --para key=text        replace a shared paragraph for this letter only (e.g. an opening whose questions
                         follow the ad's fields), or add a new one; repeatable
  --order a,b,c          paragraph order (shared keys and the ones above); default: by variant, with
                         --interest / --diversity / --mission / new --para keys placed before the closing
--enclosures rewrites the closing's "I have enclosed ..." sentence to match what the posting asks for.
--short jmp,other_research,teaching   use the "<key>_short" version of those shared paragraphs, to make
                     room for a longer fit paragraph (close matches, ads that ask the letter to
                     address selection criteria)
--fit-first          put the fit paragraph right after the opening paragraph (strong matches)
--date               the letter's date (YYYY-MM-DD or as written), e.g. to keep a submitted letter's date
--spec PATH          read every option above from a JSON file; options on the command line win
--save-spec          write the options used to CL_<Employer>.json next to the letter, so a later rebuild
                     (scripts/rebuild_letters.py) keeps this letter's tailoring while picking up changes
                     to the shared paragraphs
The letter must fit on one page: when it runs over, the line and paragraph spacing are tightened step
by step (down to 1.02 and 6pt); if it still runs over, a message says so and the text must be cut.
Without --fit, a highlighted placeholder is inserted (except in research_first). Output:
<job_market_dir>/<cover_letter_dir>/CL_<Employer>.pdf, or <job_market_dir>/<cover_letter_dir>/<--folder>/CL_<Employer>.pdf
when config "cover_letter_per_employer" is true
"""
import argparse
import datetime as dt
import json
import os
import re

from common import job_dir, kb_sections, letter_dir, letterhead, load_config, run_pdflatex, tex_escape

ORDER = {
    "research": ["intro", "match", "jmp", "other_research", "agenda", "teaching", "fit", "closing"],
    "teaching": ["intro_teaching", "match", "teaching_approach", "research_brief", "fit", "closing_teaching"],
    "lac": ["intro_teaching", "match", "teaching_approach", "research_brief", "fit", "closing_teaching"],
    "research_first": ["intro_research", "jmp_q", "other_research_q", "teaching_bridge", "match", "fit",
                       "diversity", "mission", "interest", "closing"],
    "industry": ["industry_intro", "body", "fit", "industry_closing"],
}
SLOTS = ("match", "fit", "interest", "diversity", "mission", "body")   # written for one posting
LAYOUTS = [(1.05, 8), (1.03, 8), (1.03, 7), (1.02, 7), (1.02, 6)]       # (line spread, paragraph skip in pt)
FILL_KEYS = ("employer", "dept", "position", "letter_writers")


def pdf_pages(path):
    try:
        import pypdf
        return len(pypdf.PdfReader(path).pages)
    except ImportError:
        return len(re.findall(rb"/Type\s*/Page[^s]", open(path, "rb").read()))


def letter_date(s):
    if not s:
        return dt.date.today().strftime("%B %-d, %Y")
    try:
        return dt.date.fromisoformat(s).strftime("%B %-d, %Y")
    except ValueError:
        return s


def fill_in(text, fill):
    """Put in {employer}, {dept}, {position}, {letter_writers}; leave every other brace (LaTeX) alone."""
    return re.sub(r"\{(" + "|".join(FILL_KEYS) + r")\}", lambda m: fill[m.group(1)], text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default="")
    ap.add_argument("--save-spec", action="store_true")
    ap.add_argument("--employer")
    ap.add_argument("--dept")
    ap.add_argument("--position")
    ap.add_argument("--variant", choices=list(ORDER))
    for k in SLOTS:
        ap.add_argument("--" + k)
    ap.add_argument("--para", action="append", default=[], metavar="KEY=TEXT")
    ap.add_argument("--order")
    ap.add_argument("--out-dir", default="", help="where to write the letter (default: by variant)")
    ap.add_argument("--address")
    ap.add_argument("--folder", help="employer folder for the letter (default: --employer); "
                    "used when config cover_letter_per_employer is true")
    ap.add_argument("--tag", help="added to the file name when one employer has several letters")
    ap.add_argument("--enclosures",
                    help='what is actually attached, e.g. "CV, job market paper, and teaching evaluations"; '
                         'replaces the "I have enclosed ..." sentence of the closing')
    ap.add_argument("--short", help='comma-separated shared paragraphs to replace by their "<key>_short" version, '
                                    'e.g. "jmp,other_research,teaching"')
    ap.add_argument("--fit-first", action="store_true", default=None, help="put the fit paragraph right after the opening")
    ap.add_argument("--date")
    a = ap.parse_args()
    cfg = load_config()

    spec = json.load(open(a.spec, encoding="utf-8")) if a.spec else {}
    get = lambda k, default="": getattr(a, k) if getattr(a, k) is not None else spec.get(k, default)
    s = {k: get(k) for k in ("employer", "address", "folder", "tag", "enclosures", "date", "order")}
    s["dept"] = get("dept", "Department of Economics")
    s["position"] = get("position", "Assistant Professor")
    s["variant"] = get("variant", "research")
    s["fit_first"] = bool(get("fit_first", False))
    short = get("short", [])
    s["short"] = [k.strip() for k in (short.split(",") if isinstance(short, str) else short) if k.strip()]
    if isinstance(s["order"], str):
        s["order"] = [k.strip() for k in s["order"].split(",") if k.strip()]
    s["paras"] = dict(spec.get("paras") or {})
    for k in SLOTS:
        if getattr(a, k) is not None:
            s["paras"][k] = getattr(a, k)
    for kv in a.para:
        k, sep, v = kv.partition("=")
        if not sep:
            raise SystemExit(f"--para {kv!r}: use KEY=TEXT")
        s["paras"][k.strip()] = v
    s["layout"] = spec.get("layout")
    if not s["employer"]:
        raise SystemExit("--employer is required (or a --spec that has it)")
    variant = s["variant"]
    custom = {k: v.strip() for k, v in s["paras"].items() if v and v.strip()}

    fill = {"employer": tex_escape(s["employer"]), "dept": tex_escape(s["dept"]), "position": tex_escape(s["position"]),
            "letter_writers": cfg["letter_writers_sentence"]}
    paras = dict(cfg.get("cover_letter") or {})                                  # LaTeX already
    # plain text: escape it for LaTeX, but keep placeholders such as {letter_writers} intact
    paras.update({k: re.sub(r"\{([a-z\\_]+)\}", lambda m: "{" + m.group(1).replace("\\_", "_") + "}", tex_escape(v))
                  for k, v in kb_sections(cfg, "10-cover-letter-kb.md").items()})
    shared = set(paras)
    paras.update({k: tex_escape(v) for k, v in custom.items()})                  # this letter's own text wins

    if s["order"]:
        order = [k for k in s["order"] if k not in SLOTS or k in custom]
    else:
        order = list(ORDER[variant])
        if variant == "research_first":                   # jmp_q / other_research_q, else the plain ones
            order = [k if k in paras or not k.endswith("_q") else k[:-2] for k in order]
            order = [k for k in order if k not in SLOTS or k in custom]
        else:
            if "match" not in custom and "match" in order:
                order.remove("match")
            if "agenda" in order and "agenda" not in paras:      # optional research-agenda paragraph
                order.remove("agenda")
            if variant == "lac":                                # liberal arts colleges: "<key>_lac" when the kb has one
                order = [k + "_lac" if k + "_lac" in paras else k for k in order]
        if s["fit_first"] and "fit" in order:
            order.remove("fit")
            order.insert(1, "fit")
        for k in s["short"]:
            if k not in order:
                raise SystemExit(f"--short {k}: not a paragraph of --variant {variant} ({order})")
            order[order.index(k)] = k + "_short"
        # paragraphs this letter adds (not overrides of shared ones) go before the closing
        extra = [k for k in ("diversity", "mission", "interest") if k in custom and k not in order]
        extra += [k for k in custom if k not in order and k not in SLOTS and k not in shared]
        order[-1:-1] = extra
    missing = [k for k in order if k not in SLOTS and k not in paras]
    if missing:
        raise SystemExit(f"10-cover-letter-kb.md (or config.json cover_letter) is missing {missing} "
                         f"(needed for --variant {variant})")
    if variant == "industry" and "body" not in custom:
        raise SystemExit("--variant industry needs --body (the job-specific middle paragraph).")
    placeholder = r"\colorbox{yellow}{[FIT PARAGRAPH: see templates.md --- courses, students, load, why this school.]}"
    middle = "\n\n".join(tex_escape(p.strip()) for p in custom.get("body", "").split("\n\n") if p.strip())
    body = []
    for k in order:
        if k == "body":
            body.append(middle)
        elif k == "fit" and "fit" not in custom:
            body.append(placeholder)
        else:
            body.append(fill_in(paras[k], fill))
    if s["enclosures"].strip():
        body[-1], n = re.subn(r"^I have enclosed [^.]*\.", lambda m: "I have enclosed my " + tex_escape(s["enclosures"].strip()) + ".", body[-1])
        if not n:
            raise SystemExit("closing paragraph does not start with 'I have enclosed ...'; edit it by hand")
    ind = variant == "industry"
    name = re.sub(r"^the\s+", "", fill["employer"])     # "at the University of X" in the text, not in the address
    recipient = (("Hiring Team\\\\\n" + name) if ind
                 else "Search Committee\\\\\n" + fill["dept"] + "\\\\\n" + name)
    if s["address"]:
        recipient += "\\\\\n" + tex_escape(s["address"])

    email = ((cfg.get("industry") or {}).get("email") if ind else None) or cfg["email"]   # optional job-search address

    def tex_for(spread, skip):
        return letterhead(cfg) + r"""\setlength{\parskip}{""" + f"{skip:g}" + r"""pt}
\linespread{""" + f"{spread:g}" + r"""}
\begin{document}
{\LARGE\bfseries """ + cfg["name"] + r"""}\hfill \href{mailto:""" + email + "}{" + email + r"""}\\[2pt]
""" + tex_escape(cfg["department"]) + ", " + tex_escape(cfg["city"]) + r"""\hfill \href{https://""" + cfg["website"] + "}{" + cfg["website"] + r"""}\\[-4pt]
{\color{accent}\rule{\textwidth}{0.6pt}}

""" + letter_date(s["date"]) + "\n\n" + recipient + r"""

""" + ("Dear Hiring Team," if ind else "Dear Members of the Search Committee,") + r"""

""" + "\n\n".join(body) + r"""

Sincerely,\\[4pt]
""" + cfg["name"] + "\n\\end{document}\n"

    if a.out_dir:
        out_dir = os.path.expanduser(a.out_dir)
    elif ind:
        out_dir = job_dir(cfg, s["employer"], s["position"])
    else:
        out_dir = letter_dir(cfg, s["folder"] or s["employer"])
    os.makedirs(out_dir, exist_ok=True)
    stem = ("Cover_Letter_" if ind else "CL_") + re.sub(r"[^A-Za-z0-9]+", "_", s["employer"] + (" " + s["tag"] if s["tag"] else "")).strip("_")

    layouts = list(LAYOUTS)
    if s["layout"]:                                       # a saved layout: start there, tighten further if needed
        start = (float(s["layout"]["linespread"]), float(s["layout"]["parskip"]))
        layouts = [start] + [l for l in LAYOUTS if l[0] <= start[0] and l[1] <= start[1] and l != start]
    for spread, skip in layouts:
        with open(os.path.join(out_dir, stem + ".tex"), "w", encoding="utf-8") as f:
            f.write(tex_for(spread, skip))
        pdf = run_pdflatex(out_dir, stem)
        pages = pdf_pages(pdf)
        if pages <= 1:
            break
    print(pdf)
    if (spread, skip) != LAYOUTS[0]:
        print(f"spacing tightened to line spread {spread:g}, paragraph skip {skip:g}pt")
    if pages > 1:
        print(f"STILL {pages} PAGES at the tightest spacing: cut text (never a paragraph the ad asks for)")
    if a.save_spec:
        out = {k: s[k] for k in ("employer", "dept", "position", "variant", "address", "folder", "tag",
                                 "enclosures", "date", "fit_first", "short", "order") if s[k]}
        out["paras"] = custom
        out["layout"] = {"linespread": spread, "parskip": skip}
        with open(os.path.join(out_dir, stem + ".json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("spec:", os.path.join(out_dir, stem + ".json"))


if __name__ == "__main__":
    main()
