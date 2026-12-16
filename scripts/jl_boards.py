"""Free job boards that publish an official public feed for reuse.

Each one asks for a link back to the original posting, which Joblume always
gives (every result opens the board's own page), and to be read only a few
times a day; the daily run reads each feed once.

  Remotive         https://remotive.com/api/remote-jobs
  Himalayas        https://himalayas.app/jobs/api
  RemoteOK         https://remoteok.com/api
  We Work Remotely https://weworkremotely.com/remote-jobs.rss
  Jobicy           https://jobicy.com/api/v2/remote-jobs
  Arbeitnow        https://www.arbeitnow.com/api/job-board-api

Every fetcher returns (active_companies, jobs) like the upstream platforms,
with the same job dict keys, so joblume_build.py treats them all alike.
A failing board returns no jobs and the build keeps its previous jobs.
"""
import random
import time
import xml.etree.ElementTree as ET

import requests

from jl_text import extract_salary, extract_skills, extract_years, job_type, strip_html, visa_flag, work_mode

UA = "Mozilla/5.0 (compatible; JoblumeBot/1.0; +https://github.com/fozaib962/joblume-data)"


def _get(url, **kw):
    for attempt in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=60, **kw)
            if r.status_code == 200:
                return r
            if r.status_code not in (429, 500, 502, 503, 504):
                return None
        except requests.RequestException:
            pass
        time.sleep(3 * (attempt + 1) + random.random())
    return None


def _job(ats, title, company, location, url, posted, text="", *, remote=True, salary=None, commitment="", country=""):
    plain = strip_html(text)
    sal = salary or extract_salary(plain)
    return {
        "company": company, "company_slug": company, "title": title, "location": (location or "Remote")[:80],
        "remote": remote, "url": url, "updated_at": posted, "ats": ats, "is_recruiter": False,
        "jl_years": extract_years(plain), "jl_skills": extract_skills((title or "") + " " + plain[:15000]),
        "jl_salary": list(sal) if sal else None,
        "jl_mode": "r" if remote else work_mode(title, location), "jl_type": job_type(commitment, title),
        "jl_visa": visa_flag(plain), "jl_company": company, "jl_posted": posted,
        **({"jl_country": country} if country else {}),
    }


def _done(name, jobs):
    active = {}
    for j in jobs:
        active[j["company"]] = active.get(j["company"], 0) + 1
    print(f"  {name}: {len(jobs):,} jobs")
    return active, jobs


def remotive():
    r = _get("https://remotive.com/api/remote-jobs")
    jobs = []
    for j in (r.json().get("jobs", []) if r else []):
        jobs.append(_job("Remotive", j.get("title"), j.get("company_name"), j.get("candidate_required_location"),
                         j.get("url"), j.get("publication_date"), j.get("description"),
                         salary=extract_salary(j.get("salary") or ""), commitment=j.get("job_type") or ""))
    return _done("Remotive", jobs)


def himalayas():
    jobs, offset = [], 0
    while offset < 20000:
        r = _get("https://himalayas.app/jobs/api", params={"limit": 100, "offset": offset})
        items = r.json().get("jobs", []) if r else []
        if not items:
            break
        for j in items:
            sal = None
            if j.get("minSalary"):
                sal = (float(j["minSalary"]), float(j["maxSalary"]) if j.get("maxSalary") else None, "year",
                       j.get("currency") or "USD")
            loc = ", ".join(j.get("locationRestrictions") or []) or "Remote"
            posted = j.get("pubDate")
            if isinstance(posted, (int, float)):
                posted = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(posted if posted < 1e11 else posted / 1000))
            jobs.append(_job("Himalayas", j.get("title"), j.get("companyName"), loc,
                             j.get("applicationLink") or j.get("guid"), posted, j.get("description") or j.get("excerpt"),
                             salary=sal, commitment=j.get("employmentType") or ""))
        offset += len(items)
        time.sleep(1.0)
    return _done("Himalayas", jobs)


def remoteok():
    r = _get("https://remoteok.com/api")
    jobs = []
    for j in (r.json()[1:] if r else []):   # first item is the API notice
        if not isinstance(j, dict) or not j.get("position"):
            continue
        sal = None
        if j.get("salary_min"):
            sal = (float(j["salary_min"]), float(j["salary_max"]) if j.get("salary_max") else None, "year", "USD")
        jobs.append(_job("RemoteOK", j.get("position"), j.get("company"), j.get("location") or "Remote",
                         j.get("url"), j.get("date"), j.get("description"), salary=sal))
    return _done("RemoteOK", jobs)


def weworkremotely():
    r = _get("https://weworkremotely.com/remote-jobs.rss")
    jobs = []
    if r:
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            root = None
        for it in (root.iter("item") if root is not None else []):
            f = {c.tag: (c.text or "") for c in it}
            title = f.get("title", "")
            company, _, role = title.partition(":")
            if not role:
                company, role = "", title
            from email.utils import parsedate_to_datetime
            try:
                posted = parsedate_to_datetime(f.get("pubDate")).isoformat()
            except (TypeError, ValueError):
                posted = None
            jobs.append(_job("WeWorkRemotely", role.strip(), company.strip() or "Unknown", f.get("region") or "Remote",
                             f.get("link") or f.get("guid"), posted, f.get("description"),
                             commitment=f.get("type") or ""))
    return _done("We Work Remotely", jobs)


def jobicy():
    r = _get("https://jobicy.com/api/v2/remote-jobs", params={"count": 100})
    jobs = []
    for j in (r.json().get("jobs", []) if r else []):
        sal = None
        if j.get("annualSalaryMin"):
            sal = (float(j["annualSalaryMin"]), float(j["annualSalaryMax"]) if j.get("annualSalaryMax") else None,
                   "year", j.get("salaryCurrency") or "USD")
        jt = j.get("jobType")
        jobs.append(_job("Jobicy", j.get("jobTitle"), j.get("companyName"), j.get("jobGeo") or "Remote",
                         j.get("url"), j.get("pubDate"), j.get("jobDescription") or j.get("jobExcerpt"),
                         salary=sal, commitment=" ".join(jt) if isinstance(jt, list) else (jt or "")))
    return _done("Jobicy", jobs)


def arbeitnow():
    jobs, page = [], 1
    while page <= 40:
        r = _get("https://www.arbeitnow.com/api/job-board-api", params={"page": page})
        items = r.json().get("data", []) if r else []
        if not items:
            break
        for j in items:
            posted = j.get("created_at")
            if isinstance(posted, (int, float)):
                posted = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(posted))
            jobs.append(_job("Arbeitnow", j.get("title"), j.get("company_name"), j.get("location"), j.get("url"),
                             posted, j.get("description"), remote=bool(j.get("remote")),
                             commitment=" ".join(j.get("job_types") or []), country="" if j.get("remote") else "DE"))
        page += 1
        time.sleep(1.0)
    return _done("Arbeitnow", jobs)


def workable_search(days=30, max_minutes=38):
    """Workable's public job search (jobs.workable.com), newest first, 20 a page.
    Replaces the single huge Workable feed, whose server ends every download
    after a minute or two. Stops after max_minutes and keeps what it has."""
    base = "https://jobs.workable.com/api/v1/jobs"
    params = {"query": "", "location": "", "limit": 20, "day_range": days}
    jobs, seen, token, start, pages = [], set(), None, time.monotonic(), 0
    modes = {"remote": "r", "hybrid": "h", "on_site": "o"}
    while time.monotonic() - start < max_minutes * 60:
        if token:
            params["pageToken"] = token
        r = _get(base, params=params)
        if not r:
            break
        data = r.json()
        for j in data.get("jobs") or []:
            if j.get("id") in seen or j.get("state", "published") != "published":
                continue
            seen.add(j.get("id"))
            loc = (j.get("locations") or [""])[0]
            if not loc:
                l = j.get("location") or {}
                loc = ", ".join(x for x in (l.get("city"), l.get("subregion"), l.get("countryName")) if x)
            wp = j.get("workplace") or ""
            text = (j.get("description") or "") + " " + (j.get("requirementsSection") or "")
            job = _job("Workable", j.get("title"), (j.get("company") or {}).get("title") or "", loc or "Not specified",
                       j.get("url"), j.get("created"), text, remote=(wp == "remote"), commitment=j.get("employmentType") or "")
            if wp in modes:
                job["jl_mode"] = modes[wp]
            jobs.append(job)
        pages += 1
        token = data.get("nextPageToken")
        if not token or not data.get("jobs"):
            break
        time.sleep(0.2)
    print(f"  Workable search: {pages:,} pages in {(time.monotonic() - start) / 60:.0f} min")
    return _done("Workable", jobs)


ALL = [remotive, himalayas, remoteok, weworkremotely, jobicy, arbeitnow]


def fetch_all():
    jobs, active = [], {}
    for fn in ALL:
        try:
            a, j = fn()
        except Exception as e:  # one board failing never stops the run
            print(f"  {fn.__name__} failed: {e}")
            continue
        jobs.extend(j)
        active.update(a)
    return active, jobs
