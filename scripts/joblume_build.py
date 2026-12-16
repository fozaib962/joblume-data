"""Turn the collector's output into the files the Joblume extension downloads.

  dist/manifest.json         what is in each file, when it was built, how each source did
  dist/shards/<region>.json.gz  the jobs of one region (us, ca, gb, eu, apac, world, anywhere, unknown)
  dist/config.json           settings the extension reads every day (links, filter words, notices)
  dist/seen.json.gz          first day each posting was seen (gives a date to postings without one)

Safety net: when a source brings back far fewer jobs than last time (a block,
an outage, a changed site), its jobs from the previous build are kept and the
source is marked 'degraded' in the manifest, so users never get an empty
result because one site had a bad day.

Usage: python joblume_build.py --jobs scripts/output/all_jobs.json --prev prev --out dist
"""
import argparse
import gzip
import html
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jl_geo import resolve, shard  # noqa: E402
from jl_text import annual_usd, extract_skills, level, salary_text, skill_names, work_mode, job_type  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLS = ["t", "c", "l", "cc", "st", "m", "lv", "y", "sal", "su", "d", "f", "u", "s", "jt", "v", "ag", "k"]
SOURCES = ["Greenhouse", "Lever", "Ashby", "Workable", "Workday", "BambooHR", "iCIMS", "Paylocity", "Join",
           "Remotive", "Himalayas", "RemoteOK", "WeWorkRemotely", "Jobicy", "Arbeitnow"]
SRC_INDEX = {s.lower(): i for i, s in enumerate(SOURCES)}
DEGRADED_RATIO = 0.4      # today < 40% of last build -> keep last build's jobs for that source
MAX_AGE_DAYS = 60         # postings older than this are dropped
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def today_num():
    return int(time.time() // 86400)


def day_of(value):
    """ISO date/time, epoch seconds/ms -> days since 1970, or None."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            v = value / 1000 if value > 1e11 else value
            return int(v // 86400)
        s = str(value).strip().replace("Z", "+00:00")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            s += "T00:00:00+00:00"
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return int((d - EPOCH).total_seconds() // 86400)
    except (ValueError, OverflowError):
        return None


def pretty_company(name, slug, ats):
    n = (name or slug or "").strip()
    if ats in ("Workday",) and "|" in n:
        n = n.split("|")[0]
    if n and (n.islower() or n.isupper()) and " " not in n:
        n = re.sub(r"[-_]+", " ", n)
        n = re.sub(r"\d{3,}$", "", n).strip() or n
        n = " ".join(w.capitalize() if len(w) > 3 else w.upper() if len(w) <= 3 and w.isalpha() and n.count(" ") == 0 and len(n) <= 4 else w.capitalize() for w in n.split())
    return html.unescape(html.unescape(n))[:80]


def url_key(url):
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def load_prev(prev_dir):
    """Previous build: manifest, seen map and rows grouped by source index."""
    man, seen, by_src = {}, {}, {}
    if not prev_dir or not os.path.isdir(prev_dir):
        return man, seen, by_src
    try:
        man = json.load(open(os.path.join(prev_dir, "manifest.json"), encoding="utf-8"))
    except Exception:
        return {}, {}, {}
    try:
        with gzip.open(os.path.join(prev_dir, "seen.json.gz"), "rt", encoding="utf-8") as f:
            seen = json.load(f)
    except Exception:
        seen = {}
    for name, info in (man.get("shards") or {}).items():
        path = os.path.join(prev_dir, info["file"])
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        comps, cols = data["companies"], data["cols"]
        si = cols.index("s")
        ci = cols.index("c")
        for row in data["rows"]:
            row = list(row)
            row[ci] = comps[row[ci]]
            r = dict(zip(cols, row))
            r.setdefault("k", extract_skills(r["t"]))
            by_src.setdefault(row[si], []).append(r)
    return man, seen, by_src


def convert(job, today, seen):
    """One collector job dict -> one Joblume row dict, or None to drop it."""
    title = html.unescape(html.unescape(job.get("title") or "")).strip()
    url = job.get("url") or job.get("absolute_url")
    if not title or not url or title.lower() in ("not specified", "n/a"):
        return None
    ats = job.get("ats") or ""
    src = SRC_INDEX.get(ats.lower())
    if src is None:
        return None
    loc = (job.get("location") or "").strip()
    if loc.lower() == "not specified":
        loc = ""
    cc, st, remote = resolve(loc)
    if not cc and job.get("jl_country"):
        cc = job["jl_country"]
    remote = remote or bool(job.get("remote"))
    mode = job.get("jl_mode") or work_mode(title, loc, remote_flag=remote)
    years = job.get("jl_years")
    sal, su = "", 0
    s = job.get("jl_salary")
    if s:
        lo, hi, iv, cur = s
        sal, su = salary_text(lo, hi, iv, cur), annual_usd(lo, hi, iv, cur)
    key = url_key(url)
    first = seen.get(key) or today
    posted = day_of(job.get("jl_posted") or job.get("updated_at")) or first
    posted = min(posted, today)
    if today - posted > MAX_AGE_DAYS:
        return None
    return {
        "t": title[:160], "c": pretty_company(job.get("jl_company") or job.get("company"), job.get("company_slug"), ats),
        "l": loc[:80], "cc": cc, "st": st, "m": mode, "lv": level(title, years),
        "y": years if years is not None else -1, "sal": sal, "su": su, "d": posted, "f": first,
        "u": url, "s": src, "jt": job.get("jl_type") or job_type(title), "v": job.get("jl_visa") or "",
        "ag": 1 if job.get("is_recruiter") else 0,
        # skills: from the posting text when the source gives it, else from the title
        "k": job.get("jl_skills") if job.get("jl_skills") is not None else extract_skills(title),
    }


def build(jobs_path, prev_dir, out_dir, config_path):
    today = today_num()
    prev_man, seen, prev_by_src = load_prev(prev_dir)
    prev_counts = {s["id"]: s.get("jobs", 0) for s in prev_man.get("sources", [])}

    with open(jobs_path, encoding="utf-8") as f:
        raw = json.load(f)
    rows, by_src = [], {}
    for job in raw:
        r = convert(job, today, seen)
        if r:
            by_src.setdefault(r["s"], []).append(r)

    sources = []
    for i, name in enumerate(SOURCES):
        sid = name.lower()
        got = by_src.get(i, [])
        prev = prev_counts.get(sid, 0)
        status, carried = "ok", False
        if prev and len(got) < prev * DEGRADED_RATIO:
            status = "degraded" if got else "down"
            old = [r for r in prev_by_src.get(i, []) if today - r["d"] <= MAX_AGE_DAYS]
            if old:
                have = {r["u"] for r in got}
                got = got + [r for r in old if r["u"] not in have]
                carried = True
        elif not got and not prev:
            status = "off"
        sources.append({"id": sid, "name": name, "jobs": len(got), "fresh": len(by_src.get(i, [])),
                        "prev": prev, "status": status, "carried": carried})
        rows.extend(got)

    # one row per URL, then one per (title, company, location)
    uniq, seen_u, seen_t = [], set(), set()
    for r in sorted(rows, key=lambda r: -r["d"]):
        k2 = (r["t"].lower(), r["c"].lower(), r["l"].lower())
        if r["u"] in seen_u or k2 in seen_t:
            continue
        seen_u.add(r["u"])
        seen_t.add(k2)
        uniq.append(r)

    new_seen = {url_key(r["u"]): r["f"] for r in uniq}

    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "shards"))
    groups = {}
    for r in uniq:
        groups.setdefault(shard(r["cc"], r["m"] == "r"), []).append(r)
    shards = {}
    for name, items in sorted(groups.items()):
        comps, cidx = [], {}
        out_rows = []
        for r in items:
            c = r["c"]
            if c not in cidx:
                cidx[c] = len(comps)
                comps.append(c)
            out_rows.append([cidx[c] if k == "c" else r[k] for k in COLS])
        payload = json.dumps({"cols": COLS, "companies": comps, "rows": out_rows},
                             ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        rel = f"shards/{name}.json.gz"
        gz = gzip.compress(payload, compresslevel=9, mtime=0)
        with open(os.path.join(out_dir, rel), "wb") as f:
            f.write(gz)
        shards[name] = {"file": rel, "jobs": len(items), "bytes": len(gz),
                        "hash": hashlib.sha1(gz).hexdigest()[:16]}

    with gzip.open(os.path.join(out_dir, "seen.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(new_seen, f, separators=(",", ":"))
    if config_path and os.path.exists(config_path):
        shutil.copy(config_path, os.path.join(out_dir, "config.json"))
    skills_path = os.path.join(ROOT, "config", "skills.json")
    if os.path.exists(skills_path):
        shutil.copy(skills_path, os.path.join(out_dir, "skills.json"))
    for extra in ("privacy.html", "index.html"):
        p = os.path.join(ROOT, "site", extra)
        if os.path.exists(p):
            shutil.copy(p, os.path.join(out_dir, extra))

    manifest = {
        "v": 1, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "day": today,
        "total": len(uniq), "companies": len({r["c"] for r in uniq}), "cols": COLS,
        "sources": sources, "shards": shards,
        "level": {"i": "Intern", "e": "Entry / Junior", "m": "Mid", "s": "Senior"},
        "skillsVersion": len(skill_names()),
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", default=os.path.join(ROOT, "scripts", "output", "all_jobs.json"))
    ap.add_argument("--prev", default=os.path.join(ROOT, "prev"))
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--config", default=os.path.join(ROOT, "config", "config.json"))
    a = ap.parse_args()
    m = build(a.jobs, a.prev, a.out, a.config)
    print(f"Built {m['total']:,} jobs from {m['companies']:,} companies")
    for s in m["sources"]:
        print(f"  {s['name']:<16} {s['jobs']:>8,}  fresh {s['fresh']:>8,}  prev {s['prev']:>8,}  {s['status']}")
    for k, v in m["shards"].items():
        print(f"  shard {k:<9} {v['jobs']:>8,} jobs  {v['bytes'] / 1e6:6.1f} MB")
    bad = [s for s in m["sources"] if s["status"] in ("degraded", "down")]
    if bad:
        print("::warning::Sources needing attention: " + ", ".join(s["name"] for s in bad))
