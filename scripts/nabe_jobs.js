// Read every job on NABE's EconJobs board (https://econjobs.nabe.com/jobs/) in the built-in browser.
// NABE's site blocks scripts, so econ-industry-scan runs this with the browser's javascript tool
// on that page, saves the result as nabe_jobs.json, and passes it to industry_scan.py --board-file.
// Read-only: it reads the listing, then fetches the next listing pages (the "str=" links) as HTML.
// Markup as of 2026-11: #jobs-list .job-card[data-job-id], with .job-title, .company-name, .meta-location.
async function nabeJobs(maxPages = 10) {
  const slug = s => s.toLowerCase().replace(/&/g, ' ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  const text = (el, sel) => ((el.querySelector(sel) || {}).textContent || '').replace(/\s+/g, ' ').trim();
  const grab = doc => [...doc.querySelectorAll('#jobs-list .job-card[data-job-id]')].map(c => {
    const id = c.getAttribute('data-job-id');
    const title = text(c, '.job-title');
    if (!id || !title) return null;
    return {id: 'NABE-' + id, url: `https://econjobs.nabe.com/job/${slug(title)}/${id}/`, title,
            employer: text(c, '.company-name'), location: text(c, '.meta-location'),
            posted: text(c, '.meta-posted, .meta-date'), source: 'NABE'};
  }).filter(Boolean);
  const out = grab(document);
  const seen = new Set(out.map(x => x.id));
  const offset = u => +(new URL(u).searchParams.get('str') || 1);
  let doc = document, at = offset(location.href);
  for (let p = 2; p <= maxPages; p++) {
    // The pager links to other pages by str= offset; the next page is the smallest offset past this one.
    const next = [...doc.querySelectorAll('a.pg-btn[href*="str="]')].map(a => new URL(a.getAttribute('href'), location.href).href)
      .filter(h => offset(h) > at).sort((a, b) => offset(a) - offset(b))[0];
    if (!next) break;
    at = offset(next);
    const r = await fetch(next, {credentials: 'same-origin'});
    if (!r.ok) break;
    doc = new DOMParser().parseFromString(await r.text(), 'text/html');
    const fresh = grab(doc).filter(x => !seen.has(x.id));
    if (!fresh.length) break;
    fresh.forEach(x => { seen.add(x.id); out.push(x); });
  }
  return out;
}
await nabeJobs();
