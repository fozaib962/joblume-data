"""Joblume daily collector.

Runs the collectors of the upstream job-board-aggregator (scraper.py, MIT,
see UPSTREAM_LICENSE) with richer versions of four of them, which also read
the posting text so Joblume can show salary, years of experience, visa
sponsorship and the real posting date:

  Greenhouse  boards-api ...?content=true   (company name, first published date, text)
  Lever       api.lever.co/v0/postings     (salary range, workplace type, commitment, text)
  Ashby       posting-api (falls back to the upstream GraphQL call)
  Workable    the public XML feed, now keeping each posting's description

Every fetcher returns the upstream job dict plus a few extra keys
('jl_years', 'jl_salary', 'jl_mode', 'jl_type', 'jl_visa', 'jl_company',
'jl_posted'), which joblume_build.py turns into the published files.
The text itself is never stored or published.
"""
import os
import random
import sys
import time
import xml.etree.ElementTree as ET

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scraper as up  # noqa: E402  (upstream, vendored)
from jl_text import (extract_salary, extract_skills, extract_years, job_type,  # noqa: E402
                     strip_html, visa_flag, work_mode)

UA = up.USER_AGENTS


def _extras(text, *, title="", location="", workplace="", commitment="", salary=None, posted=None, company=None):
    plain = strip_html(text)
    sal = salary or extract_salary(plain)
    return {
        "jl_years": extract_years(plain),
        "jl_skills": extract_skills(title + " " + plain[:15000]),
        "jl_salary": list(sal) if sal else None,
        "jl_mode": work_mode(workplace, title, location),
        "jl_type": job_type(commitment, title),
        "jl_visa": visa_flag(plain),
        "jl_company": company,
        "jl_posted": posted,
    }


def _get(url, *, method="GET", tries=3, **kw):
    """HTTP with polite retries on 429/5xx. Returns the last response or None."""
    r = None
    for attempt in range(tries):
        try:
            kw.setdefault("timeout", 40)
            kw.setdefault("headers", {"User-Agent": random.choice(UA), "Accept": "application/json"})
            r = requests.request(method, url, **kw)
        except requests.RequestException:
            r = None
        if r is not None and r.status_code not in (429, 500, 502, 503, 504):
            return r
        time.sleep((2 ** attempt) + random.uniform(0.5, 1.5))
    return r


# ------------------------------------------------------------------ Greenhouse
def fetch_greenhouse(slug):
    r = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
    if r is None:
        return slug, [], None
    if r.status_code != 200:
        return slug, [], r.status_code
    try:
        jobs = r.json().get("jobs", [])
    except ValueError:
        return slug, [], 200
    out = []
    for j in jobs:
        loc = (j.get("location") or {}).get("name") or "Not specified"
        title = j.get("title") or ""
        remote, coords = up.enrich_location(loc)
        out.append({
            "company": j.get("company_name") or slug, "company_slug": slug, "title": title,
            "location": loc[:80], "remote": remote, "coords": coords, "url": j.get("absolute_url"),
            "updated_at": j.get("updated_at"), "is_recruiter": up.is_recruiter_company(slug),
            "ats": "Greenhouse", "skill_level": up.job_tier_classification(title), **up.get_job_metadata(),
            **_extras(j.get("content"), title=title, location=loc, company=j.get("company_name"),
                      posted=j.get("first_published") or j.get("updated_at")),
        })
    return slug, out, r.status_code


# ----------------------------------------------------------------------- Lever
def fetch_lever(slug):
    r = _get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    if r is None:
        return slug, [], None
    if r.status_code != 200:
        return slug, [], r.status_code
    try:
        jobs = r.json()
    except ValueError:
        return slug, [], 200
    if not isinstance(jobs, list):
        return slug, [], 404
    out = []
    for j in jobs:
        cat = j.get("categories") or {}
        loc = cat.get("location") or ", ".join(cat.get("allLocations") or []) or "Not specified"
        title = j.get("text") or ""
        text = " ".join([j.get("descriptionPlain") or "", j.get("additionalPlain") or ""] +
                        [(x.get("text") or "") + " " + (x.get("content") or "") for x in j.get("lists") or []])
        sr = j.get("salaryRange") or {}
        sal = None
        if sr.get("min"):
            iv = {"per-year-salary": "year", "per-month-salary": "month", "per-hour-wage": "hour",
                  "per-day-wage": "day", "per-week-salary": "week"}.get(sr.get("interval"), "year")
            sal = (float(sr["min"]), float(sr["max"]) if sr.get("max") else None, iv, sr.get("currency") or "USD")
        posted = None
        if j.get("createdAt"):
            posted = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(j["createdAt"] / 1000))
        remote, coords = up.enrich_location(loc)
        out.append({
            "company": slug, "company_slug": slug, "title": title, "location": loc[:80], "remote": remote,
            "coords": coords, "url": j.get("hostedUrl"), "updated_at": posted,
            "is_recruiter": up.is_recruiter_company(slug), "ats": "Lever",
            "skill_level": up.job_tier_classification(title), **up.get_job_metadata(),
            **_extras(text, title=title, location=loc, workplace=j.get("workplaceType") or "",
                      commitment=cat.get("commitment") or "", salary=sal, posted=posted),
        })
    return slug, out, r.status_code


# ----------------------------------------------------------------------- Ashby
_ASHBY_UPSTREAM = up.fetch_company_jobs_ashby   # GraphQL route, captured before patching


def fetch_ashby(slug):
    time.sleep(random.uniform(0.3, 1.2))
    r = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"})
    if r is None or r.status_code != 200:
        return _ASHBY_UPSTREAM(slug)
    try:
        jobs = r.json().get("jobs", [])
    except ValueError:
        return _ASHBY_UPSTREAM(slug)
    out = []
    for j in jobs:
        if j.get("isListed") is False:
            continue
        title = j.get("title") or ""
        locs = [j.get("location") or ""] + [x.get("location", "") for x in (j.get("secondaryLocations") or [])]
        loc = " / ".join(x for x in locs if x) or "Not specified"
        comp = j.get("compensation") or {}
        summary = (comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary") or "")
        sal = extract_salary(summary)
        workplace = j.get("workplaceType") or ("Remote" if j.get("isRemote") else "")
        remote, coords = up.enrich_location(loc)
        out.append({
            "company": slug, "company_slug": slug, "title": title, "location": loc[:80],
            "remote": remote or workplace == "Remote", "coords": coords,
            "url": j.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{j.get('id')}",
            "updated_at": j.get("publishedAt"), "is_recruiter": up.is_recruiter_company(slug), "ats": "Ashby",
            "skill_level": up.job_tier_classification(title), **up.get_job_metadata(),
            **_extras(j.get("descriptionPlain") or j.get("descriptionHtml") or "", title=title, location=loc,
                      workplace=workplace, commitment=j.get("employmentType") or "", salary=sal,
                      posted=j.get("publishedAt")),
        })
    return slug, out, r.status_code


# -------------------------------------------------------------------- Workable
def parse_workable_feed(stream):
    """Upstream's streaming parser, also reading each posting's description,
    job type and remote flag. One job per URL (a posting with several
    locations has one <job> per location)."""
    rows_by_url = {}
    root = None
    for event, elem in ET.iterparse(stream, events=("start", "end")):
        if event == "start":
            if root is None:
                if elem.tag != "source":
                    raise ET.ParseError(f"unexpected root element <{elem.tag}>")
                root = elem
            continue
        if elem.tag != "job":
            continue
        f = {child.tag: (child.text or "").strip() for child in elem}
        elem.clear()
        root.remove(elem)
        url, title, company = f.get("url", ""), f.get("title"), f.get("company")
        if not url.startswith("https://") or not title or not company:
            continue
        is_first = url not in rows_by_url
        rows_by_url.setdefault(url, []).append({
            "title": title, "company": company, "date": up._workable_parse_date(f.get("date")),
            "city": f.get("city", ""), "state": f.get("state", ""), "country": f.get("country", "").upper(),
            "remote": f.get("remote", "").lower() == "true",
            "desc": f.get("description", "")[:20000] if is_first else "",
            "jobtype": f.get("jobtype", "") or f.get("job_type", ""),
        })
    active, jobs = {}, []
    for url, rows in rows_by_url.items():
        rows.sort(key=lambda r: r["date"] or "9999")
        first = rows[0]
        desc = next((r["desc"] for r in rows if r["desc"]), "")
        location = up._workable_location(first)
        if len(rows) > 1:
            more = f" (+{len(rows) - 1} more)"
            location = location[: 80 - len(more)] + more
        remote = any(r["remote"] for r in rows)
        company = first["company"]
        jobs.append({
            "company": company, "company_slug": company, "title": first["title"], "location": location[:80],
            "remote": remote, "coords": up._workable_coords(first["city"], first["state"], first["country"]),
            "url": url, "updated_at": first["date"], "is_recruiter": up.is_recruiter_company(company),
            "ats": "Workable", "skill_level": up.job_tier_classification(first["title"]), **up.get_job_metadata(),
            "jl_country": first["country"],
            **_extras(desc, title=first["title"], location=location, workplace="Remote" if remote else "",
                      commitment=first["jobtype"], posted=first["date"], company=company),
        })
        active[company] = active.get(company, 0) + 1
    return active, jobs


def fetch_workable_resumable():
    """Workable's feed is one file of several hundred MB, and its server ends each
    connection after a minute or two. Keep the bytes already received and ask for
    the rest (HTTP Range) until the whole file is here, then parse it."""
    import gzip, tempfile
    url = up.WORKABLE_FEED_URL
    print("=" * 80 + f"\nFETCHING JOBS FROM PLATFORM: WORKABLE (resumable)\n" + "=" * 80)
    started = time.monotonic()
    with tempfile.TemporaryFile() as feed:
        got, total, encoding, validator = 0, None, None, None
        for part in range(60):
            if time.monotonic() - started > 45 * 60:
                print("  Workable: gave up after 45 minutes"); return {}, []
            headers = {"User-Agent": random.choice(up.USER_AGENTS), "Accept-Encoding": "gzip"}
            if got:
                headers["Range"] = f"bytes={got}-"
                if validator: headers["If-Range"] = validator
            try:
                with requests.get(url, headers=headers, stream=True, timeout=(30, 120), allow_redirects=False) as r:
                    if got and r.status_code == 200:
                        print("  Workable: server does not resume downloads"); return {}, []
                    if r.status_code not in (200, 206):
                        print(f"  Workable: HTTP {r.status_code}"); return {}, []
                    if not got:
                        encoding = (r.headers.get("Content-Encoding") or "").lower()
                        validator = r.headers.get("ETag") or r.headers.get("Last-Modified")
                        total = int(r.headers["Content-Length"]) if r.headers.get("Content-Length", "").isdigit() else None
                    for chunk in r.raw.stream(1 << 20, decode_content=False):
                        feed.write(chunk); got += len(chunk)
                if total is None or got >= total:
                    break
            except Exception as e:  # noqa: BLE001 - a dropped connection: ask for the rest
                print(f"  Workable part {part + 1} stopped at {got / 1e6:,.0f} MB: {type(e).__name__}")
            time.sleep(2)
        else:
            print("  Workable: too many parts"); return {}, []
        print(f"  Workable: downloaded {got / 1e6:,.0f} MB in {time.monotonic() - started:,.0f}s")
        feed.seek(0)
        try:
            stream = gzip.GzipFile(fileobj=feed) if "gzip" in (encoding or "") else feed
            active, jobs = parse_workable_feed(stream)
        except Exception as e:  # noqa: BLE001
            print(f"  Workable: could not read the feed: {e}"); return {}, []
    print(f"  Workable: {len(jobs):,} jobs from {len(active):,} companies")
    return active, jobs


def main():
    # main() looks these names up in the upstream module when it starts.
    up.fetch_company_jobs_greenhouse = fetch_greenhouse
    up.fetch_company_jobs_lever = fetch_lever
    up.fetch_company_jobs_ashby = fetch_ashby
    up.parse_workable_feed = parse_workable_feed
    up.SOURCE_TYPE = "automated"
    # Joblume's free public boards run alongside the upstream platforms.
    def workable_and_boards():
        a1, j1 = {}, []
        try:
            import jl_boards
            a1, j1 = jl_boards.workable_search()
        except Exception as e:  # noqa: BLE001
            print(f"  Workable failed: {e}")
        import jl_boards
        a2, j2 = jl_boards.fetch_all()
        return {**a1, **a2}, j1 + j2
    up.fetch_workable_jobs = workable_and_boards
    up.main()


if __name__ == "__main__":
    main()
