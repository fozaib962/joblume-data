"""Joblume text helpers: read experience years, salary and seniority from job text.

Pure functions with no network access, so they are easy to test (see tests/).
"""
import html
import re

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def strip_html(text):
    """HTML (sometimes escaped twice, as Greenhouse sends it) -> plain text."""
    if not text:
        return ""
    t = html.unescape(html.unescape(text))
    t = _TAG_RE.sub(" ", t)
    return _WS_RE.sub(" ", t).strip()


# ---------------------------------------------------------------- experience
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15}
_N = r"(?<![\d.])(\d{1,2}(?:\.\d)?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen)"
# "3+ years of experience", "3-5 years experience", "minimum of 2 years' professional experience"
_EXP_AFTER = re.compile(
    _N + r"\s*(?:\+|plus)?\s*(?:(?:-|–|to|or)\s*" + _N + r"\s*\+?\s*)?(?:years?|yrs?)['’]?"
    r"(?:\s+of)?[^.;\n]{0,45}?\bexperience", re.I)
# "experience: 2+ years", "experience of at least 4 years"
_EXP_BEFORE = re.compile(
    r"\bexperience\b[^.;\n]{0,30}?(?:at least|minimum(?: of)?|min\.?)?\s*" + _N +
    r"\s*\+?\s*(?:years?|yrs?)", re.I)
_NO_EXP = re.compile(r"\bno (?:prior |previous |work )?experience (?:is )?(?:required|necessary|needed)\b"
                     r"|\b0\s*(?:-|–|to)\s*[12]\s*years?\b", re.I)


def _num(s):
    s = s.lower()
    if s in _NUM_WORDS:
        return _NUM_WORDS[s]
    try:
        return int(float(s))
    except ValueError:
        return None


def extract_years(text):
    """Smallest 'years of experience' the posting asks for, or None.

    The smallest number is used because postings often list 'X years required,
    Y years preferred'; for a junior search the requirement is what matters."""
    if not text:
        return None
    if _NO_EXP.search(text):
        return 0
    found = []
    for m in _EXP_AFTER.finditer(text):
        n = _num(m.group(1))
        if n is not None:
            found.append(n)
    for m in _EXP_BEFORE.finditer(text):
        n = _num(m.group(1))
        if n is not None:
            found.append(n)
    found = [n for n in found if 0 <= n <= 25]
    return min(found) if found else None


# -------------------------------------------------------------------- salary
INTERVAL_MULT = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}
_CUR = r"(?P<cur>US\$|CA\$|C\$|A\$|\$|£|€|USD|CAD|GBP|EUR|AUD)"
_AMT = r"(?P<{n}>\d{{1,3}}(?:[,.\s]\d{{3}})+|\d+(?:\.\d+)?)\s*(?P<{n}k>[kK])?"
_SAL_RE = re.compile(
    _CUR + r"\s*" + _AMT.format(n="lo") +
    r"(?:\s*(?:-|–|—|to)\s*(?:US\$|CA\$|C\$|A\$|\$|£|€|USD|CAD|GBP|EUR|AUD)?\s*" + _AMT.format(n="hi") + r")?"
    r"(?P<tail>[^.;\n]{0,25})", re.I)
_CUR_CODE = {"$": "USD", "us$": "USD", "usd": "USD", "ca$": "CAD", "c$": "CAD", "cad": "CAD",
             "a$": "AUD", "aud": "AUD", "£": "GBP", "gbp": "GBP", "€": "EUR", "eur": "EUR"}


def _amount(num, k):
    num = re.sub(r"[,\s]", "", num)
    if num.count(".") == 1 and len(num.split(".")[1]) == 3:  # European "85.000"
        num = num.replace(".", "")
    v = float(num)
    return v * 1000 if k else v


def _interval(tail, value):
    t = tail.lower()
    if re.search(r"hour|/\s*hr|\bhr\b|hourly", t):
        return "hour"
    if re.search(r"\bday\b|daily", t):
        return "day"
    if re.search(r"week", t):
        return "week"
    if re.search(r"month|/\s*mo\b", t):
        return "month"
    if re.search(r"year|annual|/\s*yr|\bpa\b|per annum", t):
        return "year"
    return "year" if value >= 1000 else "hour"


def extract_salary(text):
    """First believable pay range in the text -> (lo, hi, interval, currency) or None.

    Only amounts written with a currency sign or code count, so '401k' or
    '10,000 employees' are never read as pay."""
    if not text:
        return None
    for m in _SAL_RE.finditer(text):
        try:
            lo = _amount(m.group("lo"), m.group("lok"))
            hi = _amount(m.group("hi"), m.group("hik")) if m.group("hi") else None
        except ValueError:
            continue
        tail = m.group("tail") or ""
        explicit = re.search(r"hour|/\s*hr|\bhr\b|hourly|\bday\b|daily|week|month|/\s*mo\b|year|annual|/\s*yr|\bpa\b|per annum|salary|base", tail.lower())
        top = max(lo, hi or 0)
        if not explicit and top < 1000 and not m.group("lok"):   # "$600 stipend", "$500 for your home office"
            continue
        iv = _interval(tail, top)
        if iv == "hour" and top > 300:
            continue
        annual_lo = lo * INTERVAL_MULT[iv]
        if not 15_000 <= annual_lo <= 1_500_000:   # not pay: a bonus, a fee, a fund size
            continue
        if hi is not None and not lo <= hi <= lo * 4:
            hi = None
        cur = _CUR_CODE.get(m.group("cur").lower(), "USD")
        code = re.search(r"\b(CAD|AUD|GBP|EUR|USD)\b", m.group("tail") or "")
        if code and m.group("cur") == "$":
            cur = code.group(1)
        return lo, hi, iv, cur
    return None


def salary_text(lo, hi, iv, cur):
    sym = {"USD": "$", "CAD": "CA$", "AUD": "A$", "GBP": "£", "EUR": "€"}.get(cur, cur + " ")
    per = {"hour": "/hr", "day": "/day", "week": "/wk", "month": "/mo", "year": "/yr"}[iv]

    def f(v):
        return f"{v / 1000:.0f}K" if v >= 10_000 else (f"{v:,.0f}" if v >= 100 else f"{v:g}")
    return f"{sym}{f(lo)}" + (f" – {sym}{f(hi)}" if hi else "") + per


def annual_usd(lo, hi, iv, cur):
    """Yearly value of the top of the range, in rough USD (for a min-salary filter)."""
    rate = {"USD": 1, "CAD": 0.73, "AUD": 0.66, "GBP": 1.27, "EUR": 1.08}.get(cur, 1)
    return round((hi or lo) * INTERVAL_MULT[iv] * rate)


# --------------------------------------------------------------------- level
_LEVEL_PATTERNS = [
    (re.compile(r"\b(?:chief|cto|ceo|cfo|coo|vp|svp|evp|vice president|director|head of)\b"), 50),
    (re.compile(r"\b(?:principal|distinguished|fellow)\b"), 40),
    (re.compile(r"\bstaff (?:software|engineer|machine|ml|data|product|designer|scientist|research|security|developer|"
                r"backend|frontend|full|platform|infrastructure|site reliability|sre|ux|technical)\b|\b(?:lead|supervisor)\b"), 30),
    (re.compile(r"\b(?:senior|sr\.?|snr)\b"), 25),
    (re.compile(r"\barchitect\b"), 15),
    (re.compile(r"\b(?:manager|mgr)\b"), 10),
    (re.compile(r"\b(?:engineering|general|regional|plant|store) manager\b"), 10),
    (re.compile(r"\b(?:iii|iv|v|vi)\b|\blevel\s*[3-9]\b|\b(?:l|e|p)[4-9]\b"), 15),
    (re.compile(r"\b(?:ii|2)\b"), 5),
    (re.compile(r"\bassociate\b"), -10),
    (re.compile(r"\bassociate (?:product|project|program) manager\b"), -20),
    (re.compile(r"\b(?:junior|jr\.?)\b"), -25),
    (re.compile(r"\bentry[\s-]?level\b|\bearly[\s-]career\b"), -30),
    (re.compile(r"\b(?:i|1)\b(?!\s*-|\d)"), -15),
    (re.compile(r"\b(?:trainee|apprentice|graduate|new\s*grad|recent grad)\b"), -30),
    (re.compile(r"\bintern(?:ship)?\b|\bco-?op\b|\bworking student\b|\bwerkstudent\b"), -100),
]


def level(title, years=None):
    """'i' intern, 'e' entry/junior, 'm' mid, 's' senior. Years asked for in the
    posting break ties when the title says nothing either way."""
    t = (title or "").lower()
    score = sum(w for p, w in _LEVEL_PATTERNS if p.search(t))
    if score <= -60:
        return "i"
    if score >= 15:
        return "s"
    if score <= -5:
        return "e"
    if years is not None:
        if years <= 2:
            return "e"
        if years >= 6:
            return "s"
    return "m"


# ---------------------------------------------------------------- work mode
def work_mode(*texts, remote_flag=False):
    blob = " ".join(t for t in texts if t).lower()
    if "hybrid" in blob:
        return "h"
    if remote_flag or re.search(r"\bremote\b|work from home|\bwfh\b|anywhere|telecommute|distributed", blob):
        return "r"
    if re.search(r"on-?site|in[- ]office|onsite|in person", blob):
        return "o"
    return ""


# ----------------------------------------------------------------- job type
def job_type(*texts):
    blob = " ".join(t for t in texts if t).lower()
    if re.search(r"\bintern(ship)?\b|\bco-?op\b|working student", blob):
        return "in"
    if re.search(r"\bcontract(or)?\b|\bfreelance\b|\btemporary\b|\btemp\b|\bfixed[- ]term\b", blob):
        return "ct"
    if re.search(r"part[- ]?time", blob):
        return "pt"
    if re.search(r"full[- ]?time|permanent", blob):
        return "ft"
    return ""


def visa_flag(text):
    """'y' sponsors, 'n' will not sponsor, '' unknown."""
    if not text:
        return ""
    t = text.lower()
    if re.search(r"(?:not|unable to|cannot|can't|won't|will not|does not|do not)\s+(?:be able to\s+)?(?:provide\s+|offer\s+)?(?:visa\s+)?sponsor"
                 r"|without (?:the need for )?(?:visa )?sponsorship|no (?:visa )?sponsorship", t):
        return "n"
    if re.search(r"(?:visa|h-?1b)\s+sponsorship (?:is )?(?:available|provided|offered)|will sponsor|we sponsor|sponsorship available", t):
        return "y"
    return ""


# -------------------------------------------------------------------- skills
# The skill list lives in config/skills.json and is shared with the extension,
# which reads the same file to find skills in a resume.
import json as _json
import os as _os

_SKILLS = None


def _skill_table():
    global _SKILLS
    if _SKILLS is None:
        path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "config", "skills.json")
        data = _json.load(open(path, encoding="utf-8"))
        alias = {}
        for i, entry in enumerate(data["skills"]):
            for a in entry[1:]:
                alias.setdefault(a.lower(), i)
        names = sorted(alias, key=len, reverse=True)
        rx = re.compile(r"(?<![a-z0-9+#])(" + "|".join(re.escape(a) for a in names) + r")(?![a-z0-9+#])")
        _SKILLS = (rx, alias, [e[0] for e in data["skills"]])
    return _SKILLS


# Sentences about benefits, equal opportunity and legal notices are left out, so "dental insurance",
# "legally authorized" or "privacy notice" are never read as skills the job asks for.
_BOILERPLATE = re.compile(
    r"insurance|dental|vision|401\(?k|pto\b|paid time off|parental leave|wellness|stipend|equity|stock option|"
    r"equal (?:employment )?opportunit|\beeo\b|affirmative action|without regard to|race, color|veteran status|"
    r"disabilit|accommodation|privacy (?:notice|policy)|applicant privacy|e-verify|background check|drug test|"
    r"authorized to work|sponsorship|pay transparency|salary range|compensation range|benefits include|we offer", re.I)
_SENTENCE = re.compile(r"(?<=[.!?;•·])\s+|\n+")


def _requirements_only(text):
    return " ".join(s for s in _SENTENCE.split(text) if not _BOILERPLATE.search(s))


def extract_skills(text, limit=40):
    """Skill numbers (positions in config/skills.json) found in the text."""
    if not text:
        return []
    rx, alias, _ = _skill_table()
    found = []
    for m in rx.finditer(_requirements_only(text).lower()):
        i = alias[m.group(1)]
        if i not in found:
            found.append(i)
            if len(found) >= limit:
                break
    return sorted(found)


def skill_names():
    return _skill_table()[2]
