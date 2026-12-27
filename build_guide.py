#!/usr/bin/env python3
"""Rebuild the FamilyXYZ football XMLTV guide from free EPGShare sources.

Uses mappings.json only. Does not call FamilyXYZ and does not need its password.
"""
import gzip
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT
CT = timezone(timedelta(hours=-6))

def parse_xmltv(s):
    dt = datetime.strptime(s[:14], "%Y%m%d%H%M%S")
    off = (s[15:] or "+0000").strip()
    sign = 1 if off[0] == "+" else -1
    tz = timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[3:5])))
    return dt.replace(tzinfo=tz).astimezone(CT)

def load_xmltv(path):
    out = {}
    with gzip.open(path, "rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag == "programme":
                cid = el.get("channel")
                out.setdefault(cid, []).append({
                    "start": el.get("start"),
                    "stop": el.get("stop"),
                    "title": el.findtext("title") or "",
                    "desc": el.findtext("desc") or "",
                    "sub": el.findtext("sub-title") or "",
                    "cats": [c.text for c in el.findall("category") if c.text],
                })
                el.clear()
            elif el.tag == "channel":
                el.clear()
    return out

def clean_team(s):
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = re.sub(r"^the\s+", "", s, flags=re.I)
    s = re.sub(r"^No\.\s*\d+\s+", "", s, flags=re.I)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\([^)]*$", " ", s)
    s = re.sub(r"\s+football teams?$", "", s, flags=re.I)
    s = re.sub(r"\s+try to recover as they$", "", s, flags=re.I)
    s = s.replace("Kansa City", "Kansas City")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .")

def teams_from_desc(desc):
    if not desc:
        return None
    d = desc.replace("Kansa City", "Kansas City")
    # Do not stop on the period in "No. 4".
    stop = r"(?=,|\s+in\s+|\s+at\s+|\s+for\s+|(?<!No)\.\s|$|(?<!No)\.$)"
    specs = [
        (r"try to recover as they host\s+(?:the\s+)?(.+?)" + stop, "hostonly"),
        (r"(?:The\s+)?(.+?)\s+and\s+(?:the\s+)?(.+?)(?:\s+football teams?)?\s+(?:meet|face off|play)", "vs"),
        (r"(?:The\s+)?(.+?)\s+plays?\s+host\s+to\s+(?:the\s+)?(.+?)" + stop, "home"),
        (r"(?:The\s+)?(.+?)\s+hosts?\s+(?:the\s+)?(.+?)" + stop, "home"),
        (r"(?:The\s+)?(.+?)\s+plays?\s+against\s+(?:the\s+)?(.+?)" + stop, "away"),
        (r"(?:The\s+)?(.+?)\s+(?:visits?|takes?\s+on|faces?(?!\s+off)|clash(?:es)?\s+with)\s+(?:the\s+)?(.+?)" + stop, "away"),
        (r"(?:The\s+)?(.+?)\s+play\s+(?:the\s+)?(.+?)" + stop, "vs"),
    ]
    for pat, kind in specs:
        m = re.search(pat, d, flags=re.I)
        if not m:
            continue
        if kind == "hostonly":
            b = clean_team(m.group(1))
            subj = re.search(r"(?:The\s+)?(.+?)\s+try to recover as they host", d, flags=re.I)
            if not subj or not b:
                continue
            a = clean_team(subj.group(1))
            if a and b and len(a) < 55 and len(b) < 55 and a.lower() != "no" and b.lower() != "no":
                return f"{b} at {a}"
            continue
        a, b = clean_team(m.group(1)), clean_team(m.group(2))
        if not a or not b or len(a) > 55 or len(b) > 55:
            continue
        if a.lower() in {"no", "the", "off"} or b.lower() in {"no", "the", "off"}:
            continue
        if kind == "home":
            return f"{b} at {a}"
        if kind == "away":
            return f"{a} at {b}"
        return f"{a} vs. {b}"
    return None

def rewrite_title(title, desc):
    t = (title or "").strip()
    if not re.fullmatch(r"(?:Live:\s*)?(?:NFL Football|College Football)", t, re.I):
        return title, False
    teams = teams_from_desc(desc)
    if not teams and desc and "Ford Field in Detroit" in desc and re.search(r"NFL", t, re.I):
        teams = "New York Giants at Detroit Lions"
    if not teams:
        return title, False
    prefix = "Live: " if t.lower().startswith("live:") else ""
    kind = "NFL" if re.search(r"NFL", t, re.I) else "College Football"
    return f"{prefix}{teams} ({kind})", True


mappings = json.load(open(ROOT / "mappings.json"))

print("loading sources")
sources = {
    "locals": load_xmltv(DATA / "epg_ripper_US_LOCALS1.xml.gz"),
    "us2": load_xmltv(DATA / "epg_ripper_US2.xml.gz"),
    "ca2": load_xmltv(DATA / "epg_ripper_CA2.xml.gz"),
}

if not sources["ca2"].get("NFL.Network.ALT.-.Canadian.Feed.HD.ca2"):
    print("CA NFL HD missing, keys", [k for k in sources["ca2"] if "NFL" in k and "Network" in k])

missing_src = []
for m in mappings:
    rows = sources[m["source"]].get(m["source_id"]) or []
    m["prog_count"] = len(rows)
    if not rows:
        missing_src.append((m["name"], m["source_id"]))

print("mappings", len(mappings), "missing source", len(missing_src))
for x in missing_src:
    print("  MISSING", x)

if len(mappings) < 200 or len(missing_src) > 20:
    raise SystemExit("too many missing source channels; refusing to publish a thin guide")

channels = {}

def xml_id_for(m):
    if m["epg"]:
        return m["epg"]
    return f"familyxyz.{m['stream_id']}"

conflicts = []
for m in mappings:
    xid = xml_id_for(m)
    rows = sources[m["source"]].get(m["source_id"]) or []
    if xid in channels:
        prev = channels[xid]
        if prev["source_id"] != m["source_id"]:
            conflicts.append((xid, sorted(prev["names"]), m["name"], prev["source_id"], m["source_id"]))
        prev["names"].add(m["name"])
        prev["members"].append(m)
    else:
        channels[xid] = {
            "names": {m["name"]},
            "source_id": m["source_id"],
            "rows": rows,
            "members": [m],
        }

print("xml channels", len(channels), "conflicts", len(conflicts))
for c in conflicts:
    print("  CONFLICT", c)

rewritten = 0
prog_total = 0
lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="Home Lab football guide">']
for xid, ch in channels.items():
    lines.append(f'  <channel id="{escape(xid)}">')
    for name in sorted(ch["names"]):
        lines.append(f'    <display-name>{escape(name)}</display-name>')
    lines.append('  </channel>')

for xid, ch in channels.items():
    for p in ch["rows"]:
        title, did = rewrite_title(p["title"], p["desc"])
        if did:
            rewritten += 1
        prog_total += 1
        attrs = f'start="{escape(p["start"])}" stop="{escape(p["stop"] or "")}" channel="{escape(xid)}"'
        lines.append(f'  <programme {attrs}>')
        lines.append(f'    <title lang="en">{escape(title)}</title>')
        if p["sub"]:
            lines.append(f'    <sub-title lang="en">{escape(p["sub"])}</sub-title>')
        if p["desc"]:
            lines.append(f'    <desc lang="en">{escape(p["desc"])}</desc>')
        for cat in p["cats"]:
            lines.append(f'    <category lang="en">{escape(cat)}</category>')
        lines.append('  </programme>')
lines.append('</tv>')
xml = "\n".join(lines) + "\n"
(OUT / "football.xml").write_text(xml, encoding="utf-8")
with gzip.open(OUT / "football.xml.gz", "wb") as fh:
    fh.write(xml.encode("utf-8"))

with_prog = [m for m in mappings if m["prog_count"] > 0]
print("channels with programmes", len(with_prog), "of", len(mappings))
print("programme rows", prog_total, "rewritten", rewritten)

starts = []
stops = []
for ch in channels.values():
    for p in ch["rows"]:
        starts.append(p["start"])
        stops.append(p["stop"])
print("span", min(starts), max(stops))
