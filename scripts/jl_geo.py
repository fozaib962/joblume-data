"""Location text -> (country code, state/province, remote?) for Joblume's filters.

Builds on geolocation.py (from the upstream job-board-aggregator, MIT) and adds
what a country filter needs: the country of 'Remote - US' style text, Canadian
provinces, and a city -> country table that only answers when the city name
belongs to one country (or a well-known default), so a small town that shares
a name with a big city never moves a job to the wrong country.
"""
import json
import os
import re
from collections import defaultdict

import geolocation as g

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CA_PROVINCES = {
    "ontario": "ON", "on": "ON", "british columbia": "BC", "bc": "BC", "alberta": "AB", "ab": "AB",
    "quebec": "QC", "québec": "QC", "qc": "QC", "manitoba": "MB", "mb": "MB", "saskatchewan": "SK",
    "sk": "SK", "nova scotia": "NS", "ns": "NS", "new brunswick": "NB", "nb": "NB",
    "newfoundland and labrador": "NL", "newfoundland": "NL", "nl": "NL", "prince edward island": "PE",
    "pei": "PE", "pe": "PE", "yukon": "YT", "northwest territories": "NT", "nunavut": "NU",
}
_CA_ONLY = {k for k in CA_PROVINCES if len(k) > 2} | {"bc", "qc", "pei"}

# Country words that geolocation.py's alias table may not have, plus regions.
EXTRA_COUNTRIES = {
    "uk": "GB", "u.k.": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "great britain": "GB", "britain": "GB", "deutschland": "DE", "the netherlands": "NL", "holland": "NL",
    "uae": "AE", "u.a.e.": "AE", "ksa": "SA", "south korea": "KR", "korea": "KR", "czechia": "CZ",
    "türkiye": "TR", "turkiye": "TR",
    "nederland": "NL", "españa": "ES", "espana": "ES", "österreich": "AT", "osterreich": "AT", "schweiz": "CH",
    "suisse": "CH", "italia": "IT", "polska": "PL", "belgië": "BE", "belgique": "BE", "sverige": "SE", "danmark": "DK",
    "norge": "NO", "suomi": "FI", "brasil": "BR", "méxico": "MX", "česko": "CZ", "magyarország": "HU",
    "new south wales": "AU", "nsw": "AU", "queensland": "AU", "western australia": "AU", "south australia": "AU",
    "tasmania": "AU", "victoria, australia": "AU", "new zealand": "NZ",
}
REGION_WORDS = {
    "emea": "EU*", "europe": "EU*", "eu": "EU*", "european union": "EU*", "latam": "LATAM*",
    "latin america": "LATAM*", "south america": "LATAM*", "central america": "LATAM*", "apac": "APAC*", "asia pacific": "APAC*", "north america": "NA*",
    "americas": "NA*", "worldwide": "", "global": "", "anywhere": "",
}

_aliases = dict(g.COUNTRY_ALIASES)
_aliases.update(EXTRA_COUNTRIES)
_country_names = sorted(_aliases, key=len, reverse=True)
_COUNTRY_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(n) for n in _country_names) + r")(?![a-z])")
_REGION_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(n) for n in sorted(REGION_WORDS, key=len, reverse=True)) + r")(?![a-z])")
_US_STATE_ABBR = {v for v in g.US_STATES.values()}
_US_STATE_RE = re.compile(r",\s*(" + "|".join(sorted(_US_STATE_ABBR)) + r")\b")
_CA_PROV_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(k) for k in sorted(CA_PROVINCES, key=len, reverse=True)) + r")(?![a-z])")

_city_country = None

# Big cities whose names are also used by small towns elsewhere (Prague, Oklahoma;
# Paris, Texas …). A job that names only the city means the big one.
WORLD_CITIES = {
    "prague": "CZ", "praha": "CZ", "warsaw": "PL", "krakow": "PL", "wroclaw": "PL", "kraków": "PL", "wrocław": "PL",
    "gdansk": "PL", "gdańsk": "PL", "poznan": "PL", "poznań": "PL", "lodz": "PL", "łódź": "PL", "katowice": "PL",
    "nottingham": "GB", "sheffield": "GB", "leicester": "GB", "southampton": "GB", "brighton": "GB", "reading, uk": "GB", "budapest": "HU", "vienna": "AT",
    "munich": "DE", "hamburg": "DE", "frankfurt": "DE", "cologne": "DE", "stuttgart": "DE", "dusseldorf": "DE",
    "amsterdam": "NL", "rotterdam": "NL", "utrecht": "NL", "eindhoven": "NL", "brussels": "BE", "antwerp": "BE",
    "copenhagen": "DK", "stockholm": "SE", "gothenburg": "SE", "oslo": "NO", "helsinki": "FI", "zurich": "CH",
    "geneva": "CH", "lausanne": "CH", "basel": "CH", "lisbon": "PT", "porto": "PT", "barcelona": "ES", "valencia": "ES",
    "milan": "IT", "turin": "IT", "naples": "IT", "lyon": "FR", "marseille": "FR", "toulouse": "FR", "bordeaux": "FR",
    "manchester": "GB", "birmingham": "GB", "edinburgh": "GB", "glasgow": "GB", "leeds": "GB", "bristol": "GB",
    "cambridge": "GB", "oxford": "GB", "belfast": "GB", "cardiff": "GB", "liverpool": "GB", "cork": "IE", "galway": "IE",
    "bucharest": "RO", "cluj-napoca": "RO", "sofia": "BG", "athens": "GR", "tallinn": "EE", "riga": "LV", "vilnius": "LT",
    "belgrade": "RS", "zagreb": "HR", "ljubljana": "SI", "bratislava": "SK", "kyiv": "UA", "kiev": "UA", "istanbul": "TR",
    "tel aviv": "IL", "dubai": "AE", "abu dhabi": "AE", "riyadh": "SA", "doha": "QA", "cairo": "EG", "lagos": "NG",
    "nairobi": "KE", "johannesburg": "ZA", "cape town": "ZA", "bangalore": "IN", "bengaluru": "IN", "mumbai": "IN",
    "pune": "IN", "hyderabad": "IN", "chennai": "IN", "gurgaon": "IN", "gurugram": "IN", "noida": "IN", "new delhi": "IN",
    "karachi": "PK", "lahore": "PK", "islamabad": "PK", "singapore": "SG", "tokyo": "JP", "osaka": "JP", "seoul": "KR",
    "shanghai": "CN", "beijing": "CN", "shenzhen": "CN", "hong kong": "HK", "taipei": "TW", "manila": "PH",
    "jakarta": "ID", "kuala lumpur": "MY", "bangkok": "TH", "ho chi minh city": "VN", "sydney": "AU", "melbourne": "AU",
    "brisbane": "AU", "perth": "AU", "auckland": "NZ", "wellington": "NZ", "sao paulo": "BR", "são paulo": "BR",
    "rio de janeiro": "BR", "buenos aires": "AR", "mexico city": "MX", "guadalajara": "MX", "monterrey": "MX",
    "bogota": "CO", "bogotá": "CO", "medellin": "CO", "santiago": "CL", "lima": "PE", "montevideo": "UY",
    "toronto": "CA", "vancouver": "CA", "montreal": "CA", "calgary": "CA", "ottawa": "CA", "waterloo": "CA",
    "new york": "US", "new york city": "US", "nyc": "US", "boston": "US", "seattle": "US", "chicago": "US",
    "austin": "US", "denver": "US", "atlanta": "US", "los angeles": "US", "san francisco": "US", "san jose": "US",
    "miami": "US", "dallas": "US", "houston": "US", "phoenix": "US", "philadelphia": "US", "washington dc": "US",
}


def _load_cities():
    global _city_country
    if _city_country is not None:
        return _city_country
    path = os.path.join(ROOT, "data", "locations.json")
    seen = defaultdict(set)
    try:
        data = json.load(open(path, encoding="utf-8"))
        for city, admin, cc, *_ in data["data"]:
            if city:
                seen[g.normalize(city)].add(cc)
    except Exception:
        pass
    table = {c: next(iter(ccs)) for c, ccs in seen.items() if len(ccs) == 1}
    table.update(getattr(g, "FAMOUS_CITY_DEFAULTS", {}))
    table.update(WORLD_CITIES)
    _city_country = table
    return table


def resolve(location):
    """-> (country, admin, remote). country is an ISO code, a region marker
    such as 'EU*', or '' when unknown; admin is a US state / CA province code."""
    if not location or location.strip().lower() in ("not specified", "n/a", "tbd", "various", "multiple locations"):
        return "", "", False
    raw = location.strip()
    low = " " + raw.lower() + " "
    remote = bool(re.search(r"\bremote\b|anywhere|worldwide|work from home|\bwfh\b|telecommute", low))

    # 1. the parser from geolocation.py handles 'City, ST' and 'City, Country'
    p = g.parse_job_location(raw)
    cc, admin = p.get("country") or "", (p.get("admin") or "")
    if cc == "US" and admin:
        admin = admin.upper() if len(admin) == 2 else g.US_STATES.get(admin.lower(), admin)[:2].upper()

    # 1b. when the parser says US without a state, but the text names another country or a region
    #     first ('Latin America / Brazil / Mexico'), believe the text
    if cc == "US" and not admin:
        t = low.replace("(", " ").replace(")", " ")
        cm, rm = _COUNTRY_RE.search(t), _REGION_RE.search(t)
        firsts = [x for x in (cm, rm) if x]
        if firsts:
            f = min(firsts, key=lambda x: (x.start(), x is cm))
            word = f.group(1)
            if f is rm and REGION_WORDS[word]:
                cc = REGION_WORDS[word]
            elif f is cm and _aliases[word] != "US" and not re.search(r"\bnew mexico\b", t):
                cc = _aliases[word]

    # 2. explicit country words anywhere in the text ('Remote - US', 'Toronto, Canada')
    if not cc:
        t = low.replace("(", " ").replace(")", " ")
        m, r = _COUNTRY_RE.search(t), _REGION_RE.search(t)
        if r and REGION_WORDS[r.group(1)] and (not m or r.start() <= m.start()):
            cc = REGION_WORDS[r.group(1)]      # 'Latin America / Brazil' -> LATAM, not 'America'
        elif m:
            cc = _aliases[m.group(1)]
    # 3. US state code ('Austin, TX') / Canadian province
    if not cc:
        m = _US_STATE_RE.search(raw)
        if m:
            cc, admin = "US", m.group(1)
    if not cc or cc == "CA":
        m = _CA_PROV_RE.search(low)
        if m and (cc == "CA" or m.group(1) in _CA_ONLY):
            cc, admin = "CA", CA_PROVINCES[m.group(1)]
    # 4. a city name that belongs to only one country
    if not cc:
        city = p.get("city")
        if not city:
            first = re.split(r"[,(/|;-]", raw)[0]
            city = g.normalize(first)
        if city:
            cc = _load_cities().get(city, "")
    # 5. regions ('Remote - EMEA')
    if not cc:
        m = _REGION_RE.search(low)
        if m:
            cc = REGION_WORDS[m.group(1)]
    if cc != "US" and cc != "CA":
        admin = ""
    return cc, (admin or "")[:3], remote


SHARD_OF = {
    "US": "us", "CA": "ca", "GB": "gb", "IE": "eu",
}
EUROPE = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IS IT LV LI LT LU MT NL NO PL PT RO SK SI ES SE CH "
             "AL BA ME MK RS UA MD BY XK".split())
APAC = set("AU NZ IN SG JP KR CN HK TW MY PH ID TH VN PK BD LK NP".split())


def shard(cc, remote):
    """Which download file a job goes in, so a user downloads only what they need."""
    if cc in SHARD_OF:
        return SHARD_OF[cc]
    if cc in EUROPE or cc == "EU*":
        return "eu"
    if cc in APAC or cc == "APAC*":
        return "apac"
    if cc == "":
        return "anywhere" if remote else "unknown"
    return "world"
