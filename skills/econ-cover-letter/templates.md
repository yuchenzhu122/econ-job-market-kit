# Cover letter templates

Distilled from economics job market guides and university career centers (sources at the end).
The letter is built from the candidate's own paragraphs in `config.json`; these templates decide
the order, length, and what the per-school paragraph must do. They never supply facts.

## A. Research-oriented (research universities, policy schools, central banks)

Economics norm: one page, plain, research first. Many committees read it in under a minute;
most letters need little tailoring (Cawley's job market guide: state the job, your fields and
JMP topic, and that you would welcome an interview), with real tailoring only for close matches.
Do not go on at length about research (Sims, Notre Dame job market slides): the detail lives in
the JMP, research statement and letters, so "more research" means a sharper research identity
and a visible pipeline, not a longer letter. Outside top departments committees do read the
letter, so make the field and teaching match explicit, and the geographic or institutional match
where it is true (Winkler, CSWEP News, Fall 2014). Close by saying you would welcome a meeting
with the search committee.

| # | Paragraph | Content |
|---|-----------|---------|
| 1 | `intro` | Position applied for, Ph.D. program and completion date, fields. |
| 1b | match (`--match`) | Per ad, 1 to 2 sentences: the fields and courses the ad names that your work covers, in its words. |
| 2 | `jmp` | Question, data and method, main findings, why it matters. |
| 3 | `other_research` | One or two other papers, coauthors named, one result each. |
| 3b | `agenda` (optional) | Research plans, when they do not fit in `other_research`: the next step of the JMP and of other projects. Tenure committees ask where the research goes next; one line at the end of `other_research` is often enough. |
| 4 | `teaching` | Short credibility signal: instructor of record, evaluations, courses you can teach. |
| 5 | fit | 2 to 3 sentences (under ~60 words, to stay on one page) built from the requirement map (SKILL.md step 2a): the strongest real match first (a field the ad names or "particularly" wants, a group or center on the department site), then the duties or criteria the ad stresses that the other paragraphs do not cover. Skip a point rather than write a generic sentence. |
| 6 | `closing` | Enclosures, letter writers, thanks. |

## B. Teaching-focused (`lac`: small classes, e.g. liberal arts colleges; `teaching`: large sections)

Committees here read the letter closely and often read it first: they look for evidence that you
want a teaching job and *their* institution, not a back-up (Holmes and Colander on liberal arts
college hiring; UNC Writing Center; Binghamton career center; Inside Higher Ed; M. McCoy Dowdy's
job market advice). Write the letter as the highlights of the other documents, as if the committee
decided from it alone: one memorable teaching "brand" (a common thread a committee can note in one
line) and the key points of the teaching statement, stated briefly; the detailed classroom examples
and evaluations stay in the teaching statement and evaluations. Teaching comes first; research is
condensed and tied to students. One page unless the user wants more.

| # | Paragraph | Content |
|---|-----------|---------|
| 1 | `intro_teaching` | Position, degree and date, teaching experience in one or two lines. |
| 2 | match (`--match`) | Per ad, 2 to 3 sentences: the fields, courses and duties the ad names that you can really cover, in its words (its course titles). |
| 3 | `teaching_approach` | The brand and the teaching statement's key points, briefly; at most one short example; why you teach this way. |
| 4 | `research_brief` | Research in one to three plain sentences, connected to students (how they can join it). |
| 5 | fit | Per school, 2 to 4 sentences: why this school, in its own words (students, mission, load or format, named programs such as undergraduate research or short terms); large teaching universities: how you would run large sections. |
| 6 | `closing_teaching` | Enclosures, letter writers, thanks. |

`lac` uses the same order and takes `<key>_lac` paragraphs where the knowledge base has them.
Choose by class size: small-class schools stress close teaching and undergraduate research;
large-section schools stress how you run large courses and, where there are graduate programs,
graduate teaching.

`teaching_evidence` (evaluations, what you changed) is optional in the knowledge base and no
longer part of the default order; put one evaluation sentence in `intro_teaching` if you want it
in the letter.

## C. Research-first (`research_first`: the ad asks for no research statement)

When the application has a paper but no research statement, the letter is the only place that
states the research identity, so it opens the way the research statement does, at any kind of
school. One page; each paragraph opens by linking to the one before.

| # | Paragraph | Content |
|---|-----------|---------|
| 1 | `intro_research` | Position, degree and date, then the research statement's opening: who you are as a researcher and the two or three questions your work asks. Reword the questions toward the ad's fields with `--para intro_research=...` only where true. |
| 2 | `jmp_q` (or `jmp`) | The JMP, introduced once, tied to the questions above ("takes up the first two questions"). |
| 3 | `other_research_q` (or `other_research`) | The other projects, tied to the remaining question. |
| 4 | `teaching_bridge` | "The same questions in the classroom": teaching record, the teaching approach, mapped onto the school's own course sequence where possible. |
| 5 | match / fit | Only what the paragraphs above leave out: named courses, programs, centers, load. |
| 6 | diversity / mission | When the ad asks for them (below). |
| 7 | interest | Why this position. |
| 8 | `closing` | Enclosures in the ad's words, letter writers, meeting line. |

## Paragraphs an ad can call for (any template)

- **Interest** (`--interest`): one or two sentences, "I am drawn to <school> because ...", naming
  what the school says about itself (teaching and research together, a program, its students). A
  teaching-focused school should never read the letter as a back-up plan.
- **Diversity** (`--diversity`): its own paragraph when the ad asks the letter to address students
  of different identities or backgrounds. Build it from the candidate's own record: background
  (e.g. teaching as an international student), concrete course practices, research that bears on
  the question, outreach, plans tied to the school's programs. Answer the list of identities in the
  ad with one umbrella sentence about how every student is heard and judged by the same standard;
  never claim experience the materials do not show, and never present the record as a weakness.
- **Mission** (`--mission`): link one idea of the school's stated mission to how the candidate
  teaches (e.g. care for the whole student and teaching each student where they are). Claim no
  personal faith or affiliation the materials do not state.
- **Resources the department offers**: not a list of benefits. Choose the two or three that match
  real evidence and say what the candidate would do with them (a core course taught in two
  sections, a summer research-assistant program, a master's program); leave out the rest.

## Rules for the fit paragraph (all templates)

- Facts about the school come only from the ad and the school's own pages; facts about the
  candidate come only from `config.json`, the CV, and the statements. Never invent courses taught,
  mentoring, service, awards, collaborations, or ties to faculty.
- Name specific things (a course title, a center, the load, a program) instead of praise
  ("prestigious", "vibrant"). One faculty name at most, only as shared interest, only from the
  department's site.
- Read the whole job description (including the employer's HR page and position
  description) and build the requirement map before writing; every sentence in the fit
  paragraph should answer a specific line of the ad.
- Use the ad's own key words where they are true of the candidate (e.g. "applied learning",
  "large-enrollment courses", "data analytics"), without copying whole phrases.
- If the ad asks the letter to address something (inclusive teaching, a specific field, start
  date, degree timing), answer it in the fit paragraph using only true statements; if it cannot
  be answered truthfully, tell the user.
- Avoid: "I am excited to", "ideal candidate", "not only ... but also", em dashes, long
  clause-stacked sentences.

## Sources

- J. Cawley, *A Guide and Advice for Economists on the U.S. Junior Academic Job Market* (AEA/JOE), as quoted in Iowa State economics, "Preparing Materials for the Job Market" (2015).
- J. Holmes and D. Colander, on what liberal arts colleges look for when hiring economists (Middlebury experience), as cited in the same guide.
- UNC Writing Center, "Academic Cover Letters": research-first vs teaching-first structures.
- Binghamton University Career Center, "Cover Letters (for Faculty roles)": teaching-intensive vs research-intensive structures.
- K. Kelsky, "The Professor Is In: Research First or Teaching?", The Chronicle of Higher Education; Inside Higher Ed advice essay on academic cover letters (2013).
- UC Irvine Economics sample cover letter (teaching-oriented application to a regional university).
