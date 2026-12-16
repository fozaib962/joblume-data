# Joblume data

The daily job feed behind the **Joblume** browser extension.

Every day a GitHub Action reads the public job boards of 25,000+ companies
(Greenhouse, Lever, Ashby, Workable, Workday, BambooHR, iCIMS, Paylocity, JOIN)
and open job feeds (Remotive, Himalayas, RemoteOK, We Work Remotely, Jobicy,
Arbeitnow), and publishes compact files on the `feed` branch:

| File | What it holds |
|---|---|
| `manifest.json` | build time, job counts, the health of every source |
| `shards/<region>.json.gz` | the jobs of one region: us, ca, gb, eu, apac, world, anywhere, unknown |
| `config.json` | settings the extension reads daily (board links, notices) — edit `config/config.json` |
| `seen.json.gz` | first day each posting was seen |

The extension reads them from `https://raw.githubusercontent.com/fozaib962/joblume-data/feed/`.

**Safety net:** a source that returns far fewer jobs than the day before keeps
yesterday's jobs and shows as *Partial* in the extension, so a blocked or
changed site never empties the results.

**Fixing a source:** each source is one function in `scripts/joblume_run.py`,
`scripts/jl_boards.py` or the upstream `scripts/scraper.py`.

Credits: the platform collectors and company lists come from
[job-board-aggregator](https://github.com/Riley-Dorrington/job-board-aggregator) (MIT).
