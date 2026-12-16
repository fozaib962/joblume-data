"""First-run setup: copy the open-source collector (job-board-aggregator, MIT) into
this repository at a fixed version, so Joblume never depends on that project
staying online. Runs only when scripts/scraper.py is missing."""
import os, re, shutil, subprocess, sys, tempfile

UPSTREAM = "https://github.com/Riley-Dorrington/job-board-aggregator.git"
PINNED = "cbd53a67c661b51be441aa99db2569f472fb4a77"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.exists(os.path.join(ROOT, "scripts", "scraper.py")):
    sys.exit(0)
tmp = tempfile.mkdtemp()
for cmd in (["init", "-q"], ["remote", "add", "origin", UPSTREAM], ["fetch", "-q", "--depth", "1", "origin", PINNED],
            ["checkout", "-q", "FETCH_HEAD"]):
    subprocess.run(["git", "-C", tmp] + cmd, check=True)
for name in ("scraper.py", "geolocation.py"):
    shutil.copy(os.path.join(tmp, "scripts", name), os.path.join(ROOT, "scripts", name))
shutil.copy(os.path.join(tmp, "LICENSE"), os.path.join(ROOT, "UPSTREAM_LICENSE"))
os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
for f in os.listdir(os.path.join(tmp, "data")):
    src, dst = os.path.join(tmp, "data", f), os.path.join(ROOT, "data", f)
    if f.endswith(".json") and not os.path.exists(dst):
        shutil.copy(src, dst)
p = os.path.join(ROOT, "scripts", "scraper.py")
s = open(p, encoding="utf-8").read()
old = "LOCATION_MAPS = build_lookup(LOCATIONS_FILE)"
new = '''try:
    LOCATION_MAPS = build_lookup(LOCATIONS_FILE)
except (OSError, ValueError, KeyError):  # Joblume: run on without the place table rather than stop
    print("Location table not available; continuing without coordinates")
    LOCATION_MAPS = {"city_admin_country": {}, "city_country": {}, "city_admin": {}, "city": {}}'''
if old in s:
    s = s.replace(old, new, 1)
open(p, "w", encoding="utf-8").write(s)
shutil.rmtree(tmp, ignore_errors=True)
print("Copied the collector at", PINNED[:10])
