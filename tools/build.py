"""Build the two pages of the site into dist/.

    python3 tools/build.py

dist/index.html     ground transport and airport access: 高鐵, 臺鐵, the five metro systems and light rails, departing flights
dist/air.html       the flight map of air-live, with links back to the ground page
dist/artifact.html  index.html's body only, for hosts that add their own document skeleton
"""
import collections, datetime, json, pathlib
import air_schedule

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
load = lambda p: json.loads(p.read_text(encoding="utf-8"))
compact = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
TW = ("TPE", "TSA", "RMQ", "KHH")


def page(body, description):
    """title, fonts and styles come before the app markup; they belong in <head>"""
    split = body.index('<div class="app">')
    return ('<!doctype html>\n<html lang="zh-Hant">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'<meta name="description" content="{description}">\n'
            + body[:split] + "</head>\n<body>\n" + body[split:] + "\n</body>\n</html>\n")


def fill(src, marks):
    for mark, value in marks.items():
        assert mark in src, mark
        src = src.replace(mark, compact(value))
    return src


def patch(src, old, new):
    assert src.count(old) == 1, f"air page changed, cannot find {old[:60]!r}"
    return src.replace(old, new)


# ── flights ──
segs = air_schedule.parse()
airports = load(DATA / "air" / "airports.json"); airports.pop("_fields", None)
audit = load(DATA / "air" / "audit-notes.json")
missing = {c for s in segs for c in (s["o"], s["d"])} - set(airports["airports"])
assert not missing, f"airports missing from data/air/airports.json: {sorted(missing)}"

# ── ground page: the two railways, the metros and light rails, and the flights leaving Taiwan ──
regular = sorted(DATA.glob("thsr-timetable-*.json"))[-1]
reg_from = regular.stem.removeprefix("thsr-timetable-")
hsr = {"regular": {"name": f"{int(reg_from[:4])}/{int(reg_from[5:7])}/{int(reg_from[8:])} 起適用時刻表", "from": reg_from, "trains": load(regular)},
       "special": [load(p) for p in sorted(DATA.glob("thsr-special-*.json"))]}
# extra trains announced on their own (11/27 紅眼班次, the same file as thsr-live's
# data/special-2026-11-27-redeye.json) join the special period they run in, tagged, with a note
THSR_EXTRAS = [{"file": "thsr-extra-2026-11-27-redeye.json", "tag": "紅眼",
                "note": "11/27 深夜紅眼班次，標準車廂對號座全面 77 折",
                "addedStops": ["1577", "1579"], "addedStopsNote": "本班次 11/27 新增停靠站",
                "url": "https://www.thsrc.com.tw/ArticleContent/25425adb-288e-4a11-95ea-71e45184c4be"},
               {"file": "thsr-extra-2026-12-26-extra.json", "tag": "增班",
                "note": "12/26 增開 1563、12/27 增開 1575（南港—台中），時刻與高鐵官網時刻查詢一致",
                "addedStops": [], "addedStopsNote": "",
                "url": "https://www.thsrc.com.tw/ArticleContent/f340f7b9-9560-4004-a2ca-07f5122d1c40"},
               {"file": "thsr-extra-2027-01-02-extra.json", "tag": "增班",
                "note": "1/2 增開 1518、1526（台中—南港），時刻與高鐵官網時刻查詢一致",
                "addedStops": [], "addedStopsNote": "",
                "url": "https://www.thsrc.com.tw/ArticleContent/beab34ce-8fd8-44b9-95f2-3ee6d51eb670"}]
for ex in THSR_EXTRAS:
    for t in load(DATA / ex["file"])["trains"]:
        sp = next(s for s in hsr["special"] if all(s["from"] <= d <= s["to"] for d in t["dates"]))
        note = ex["note"] + ("；" + ex["addedStopsNote"] if t["no"] in ex["addedStops"] else "")
        sp["trains"].append({**t, "tag": ex["tag"], "note": f'{note}（<a href="{ex["url"]}" target="_blank" rel="noopener">高鐵公告</a>）'})
for s in hsr["special"]:
    for d in {d for t in s["trains"] for d in (t["dates"] or [s["from"]])}:
        nos = [t["no"] for t in s["trains"] if t["dates"] is None or d in t["dates"]]
        assert len(nos) == len(set(nos)), f"duplicate 高鐵 train numbers on {d}"
# extra trains on top of the weekly timetable, each on its own dates (2026 年底週末增班); the file is
# made from thsr-live's data by transit-watch/tools/thsr_added_export.py, notes and replacements included
hsr["added"] = [load(p) for p in sorted(DATA.glob("thsr-added-*.json"))]
for a in hsr["added"]:
    for d in sorted({d for t in a["trains"] for d in t["dates"]}):
        assert not any(s["from"] <= d <= s["to"] for s in hsr["special"]), f'{a["name"]}: {d} falls in a 疏運 period'
        wd = datetime.date.fromisoformat(d).weekday()
        nos = [t["no"] for t in a["trains"] if d in t["dates"]] + [t["no"] for t in hsr["regular"]["trains"] if t["days"][wd]]
        assert len(nos) == len(set(nos)), f"duplicate 高鐵 train numbers on {d}"
# official arrival times (高鐵官網時刻查詢), as thsr-live shows them: "a" (usual days) and "ab" (the
# weekdays or dates whose arrivals differ) beside each train's "t"; the file is made from thsr-live's
# data/arrivals.json by transit-watch/tools/thsr_arrivals_export.py
arrivals = load(DATA / "thsr-arrivals.json")
searched = set(arrivals["dates"])
def period_days(s):
    d0, d1 = datetime.date.fromisoformat(s["from"]), datetime.date.fromisoformat(s["to"])
    return {(d0 + datetime.timedelta(k)).isoformat() for k in range((d1 - d0).days + 1)}
def with_arr(trains, table, days=None):
    n = 0
    for t in trains:
        x, run = table.get(t["no"]), t.get("dates") or days   # a period train without dates runs every day of it
        if not x or (run is not None and not searched & set(run)):
            continue   # never searched (e.g. a past date): the page estimates its arrivals
        for a in [x["base"], *x.get("by", {}).values()]:
            assert all(v is None or t["t"][i] not in (None, "─") for i, v in enumerate(a)), f"高鐵 {t['no']}: arrival at a station it does not stop at"
        t["a"] = x["base"]
        if "by" in x:
            t["ab"] = x["by"]
        n += 1
    return n
n_arr = with_arr(hsr["regular"]["trains"], arrivals["regular"])
for s in hsr["special"]:
    n_arr += with_arr(s["trains"], arrivals["special"].get(s["from"], {}), period_days(s))
for a in hsr["added"]:
    n_arr += with_arr(a["trains"], arrivals["added"].get(a["from"], {}))
tra = load(DATA / "tra-trains.json")
metro = load(DATA / "metro.json")
keep = ("no", "o", "d", "dep", "arr", "plus", "ac", "air", "days", "kind", "op", "from", "to", "skip", "only")
out = [{k: s[k] for k in keep if k in s} for s in segs if s["o"] in TW]
air = {"season": "NW26", "valid": list(air_schedule.SEASON), "updated": audit["checked"],
       "airports": {c: airports["airports"][c][:5] for c in sorted({s["d"] for s in out})}, "segs": out}
body = fill((ROOT / "src" / "app.html").read_text(encoding="utf-8"),
            {"__HSR_JSON__": hsr, "__TRA_JSON__": tra, "__MAP_JSON__": load(DATA / "map.json"), "__METRO_JSON__": metro, "__AIR_JSON__": air, "__BUS_JSON__": load(DATA / "rmq-bus.json")})

# ── flight map: air-live's page plus the way back ──
NAV_CSS = """
.sitenav{display:flex;gap:2px;padding:3px;border:1px solid var(--rule);border-radius:10px;background:var(--surface-2);align-self:center}
.sitenav a{padding:4px 11px;border-radius:7px;font-size:13px;font-weight:500;color:var(--muted);text-decoration:none;white-space:nowrap}
.sitenav a:hover{color:var(--ink)}
.sitenav a[aria-current]{background:var(--ink);color:var(--surface);font-weight:700}
a.btn{text-decoration:none;color:inherit}
</style>"""
a = (ROOT / "src" / "air.html").read_text(encoding="utf-8")
a = patch(a, "</style>", NAV_CSS)
a = patch(a, '    <div class="clock">\n      <time id="clock"',
          '    <nav class="sitenav" aria-label="系統切換"><a href="./">地面交通・到機場</a><a href="air.html" aria-current="page">航班世界地圖</a></nav>\n'
          '    <div class="clock">\n      <time id="clock"')
a = patch(a, "<title>台灣航空動態</title>", "<title>航班世界地圖 · 台灣交通動態系統</title>")
# a flight leaving Taiwan gets a link to the ground page, which finds the trains that reach the airport in time
a = patch(a, '`<button class="btn icon" data-act="locate"',
          '(TW.has(s.o) ? `<a class="btn" href="./#fly=${s.no}&ap=${s.o}${x ? \'&date=\' + dkey(x.D) : \'\'}" title="查詢到機場的高鐵、臺鐵與捷運">到機場交通</a>` : \'\') + `<button class="btn icon" data-act="locate"')
# air.html#flight=BR6 opens that flight (the link the ground page uses)
a = patch(a, "styleRoutes(); syncControls(); syncDate(); drawNight();\nrequestAnimationFrame(frame);",
          "styleRoutes(); syncControls(); syncDate(); drawNight();\n"
          "{ const no = new URLSearchParams(location.hash.slice(1)).get('flight'), s = no && (SEGS.find(s => s.no === no && TW.has(s.o)) || SEGS.find(s => s.no === no)); if (s) selectSeg(s); }\n"
          "requestAnimationFrame(frame);")
air_body = fill(a, {"__FLIGHTS_JSON__": {"season": "NW26", "valid": list(air_schedule.SEASON), "updated": audit["checked"], "segs": segs},
                    "__AIRPORTS_JSON__": airports, "__MAP_JSON__": load(DATA / "air" / "map.json"), "__AUDIT_JSON__": audit})

dist = ROOT / "dist"
dist.mkdir(exist_ok=True)
(dist / "index.html").write_text(page(body, "台灣交通動態系統：長榮、華航、星宇的航班，加上高鐵、臺鐵，以及台北、新北、桃園機場、臺中、高雄捷運與淡海、安坑、高雄環狀輕軌。選一個航班，依「起飛前 2 小時到機場」找出來得及的車次；同一張台灣地圖上推算各列車的位置。非官方展示。"), encoding="utf-8")
(dist / "artifact.html").write_text(body, encoding="utf-8")
(dist / "air.html").write_text(page(air_body, "長榮、華航、星宇三家航空的國際線航班動態：依 2026/27 冬季班表在世界地圖上推算各航班位置。台灣交通動態系統的航班地圖。非官方展示。"), encoding="utf-8")
kb = lambda t: f"{len(t.encode('utf-8')) / 1024:.0f} KB"
print(f"dist/index.html {kb(body)} · 高鐵 {len(hsr['regular']['trains'])} + 增班 {sum(len(a['trains']) for a in hsr['added'])}（到站時刻 {n_arr} 班）· 臺鐵 {len(tra['trains'])} schedules {tra['dates'][0]}–{tra['dates'][1]} · "
      f"捷運 {len(metro['trips'])} runs · 出發航班 {len(out)} lines", dict(collections.Counter(s['o'] for s in out)))
print(f"dist/air.html {kb(air_body)} · {len(segs)} lines")
