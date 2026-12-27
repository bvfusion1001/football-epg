# Football EPG (XMLTV)

Custom XMLTV guide for **TiviMate** on the FamilyXYZ playlist. It covers NFL and selected college football channels, with team names rewritten into programme titles so matchups are easy to scan.

## Guide file

Use this URL in TiviMate as the EPG source:

```text
https://raw.githubusercontent.com/bvfusion1001/football-epg/main/football.xml.gz
```

Files in this repo:

- `football.xml.gz` — compressed guide (preferred for TiviMate)
- `football.xml` — same guide, uncompressed

## Daily refresh

A GitHub Actions workflow downloads free EPGShare listings, rebuilds the guide with `build_guide.py` + `mappings.json`, and commits updates when the guide changes. Schedule: daily at 11:15 UTC (workflow_dispatch is also available).

This repository does **not** store or use any FamilyXYZ password.
