# Server job lister: plan (not started)

Noted on December 25, 2026. Work starts only when the owner asks for it.

## What it is

- A separate project from the Joblume extension. It is not attached to the extension.
- It runs on a server and adds new jobs to Google Sheets while the user's computer is off.
- It builds on this repository, which already collects jobs from company career sites every day.

## Where the jobs come from

Only sources that need no login:

| Source | How |
| --- | --- |
| Company career sites | The daily data of this repository |
| Open job boards, such as Himalayas and Workable | Their public pages and feeds |
| Google Jobs | A search service with an official API, such as JSearch or SerpApi |

**Not here:** LinkedIn, Indeed, Glassdoor and any other site that needs a login or a real person. Those stay in the extension, in the user's own browser.

## Rules

- No faked browser identity, and no way around "are you human" checks. A site that refuses is left out.
- API keys and Google keys stay on the server or in GitHub Secrets. This repository is public, so they never go in a file here. The same goes for client names, searches and sheet links.
- A job that is already in a sheet is not added again.

## To decide before starting

- [ ] Where it runs: GitHub Actions or the team's own Ubuntu server
- [ ] Which Google Jobs service, and how many searches a day
- [ ] How it gets permission to write in each Google Sheet
- [ ] How often it runs, and for which clients

## Known problem

- The iCIMS part of the daily collection has failed since December 18, 2026.
