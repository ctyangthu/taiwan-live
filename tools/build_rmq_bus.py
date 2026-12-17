"""Extract the city buses that serve 臺中國際機場 (RMQ) from taichung-bus-live into data/rmq-bus.json.

    python3 tools/build_rmq_bus.py      (tools/sync.py runs it)

taichung-bus-live (next to this project) holds every Taichung city bus route from TDX: the stop sequence,
the official first-stop departures (wk = weekdays, we = Saturday and Sunday), the headways of routes that only
publish headways (hw), and per-stop running times (t, seconds by formula) with per-route ratios (k) calibrated
against TDX's own arrival estimates for four times of day.

Kept here: each route direction that calls at an airport stop, reduced to the airport stops and the stops within
WALK_M of a 臺鐵 station, the 高鐵台中 station or a 臺中捷運 station, which are where a traveller changes. A direction
with no such stop besides the airport is dropped. Only the first stop's departure is official; the times at the
other stops are computed (TDX publishes none), so the page shows them as 約. A direction with no departures but
headways gets runs every max-headway minutes, flagged est; one with neither is dropped, never guessed.
"""
import json, math, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUS = ROOT.parent / "taichung-bus-live" / "data" / "bus.json"
OUT = ROOT / "data" / "rmq-bus.json"
WALK_M = 350             # a stop this close to a station is a place to change
AIRPORT = "臺中國際機場"
HSR_TAICHUNG = (24.1122, 120.6158)   # as in src/app.html


def dist_m(a, b):
    (la1, lo1), (la2, lo2) = a, b
    dx = (lo2 - lo1) * 111320 * math.cos(math.radians((la1 + la2) / 2))
    dy = (la2 - la1) * 110540
    return math.hypot(dx, dy)


def walk_min(m):
    return max(3, round(m / 70) + 2)     # ~4 km/h, plus finding the stop


def main():
    bus = json.loads(BUS.read_text(encoding="utf-8"))
    S = bus["stops"]
    tra = json.loads((ROOT / "data" / "tra-stations.json").read_text(encoding="utf-8"))
    metro = json.loads((ROOT / "data" / "metro.json").read_text(encoding="utf-8"))
    stations = [(("T", s["name"]), tuple(map(float, s["gps"].split()))) for s in tra]
    stations.append((("H", 6), HSR_TAICHUNG))
    for li, code, zh, en, lat, lon in metro["stations"]:
        L = metro["lines"][li]
        if L["op"] == "TMRT":
            stations.append((("M", L["op"], L["id"], zh), (lat, lon)))

    def near(si):
        name, lon, lat = S[si]
        if name.startswith(AIRPORT):
            return [["X", 3, 3]]
        out = []
        for key, at in stations:
            m = dist_m((lat, lon), at)
            if m <= WALK_M:
                out.append([*key, walk_min(m)])
        return out

    stops, stop_of, routes, trips = [], {}, [], []
    for r in bus["routes"]:
        for d in r["dirs"]:
            if not any(S[s][0].startswith(AIRPORT) for s in d["s"]):
                continue
            # of the stops near one station, a direction keeps only the closest (豐原轉運中心, not 豐原老人會館)
            best = {}
            for j, s in enumerate(d["s"]):
                for *key, m in near(s):
                    k_ = tuple(key)
                    if k_ not in best or m < best[k_][0]:
                        best[k_] = (m, j)
            keep = sorted({j for m, j in best.values()})
            if len(keep) < 2 or all(S[d["s"][j]][0].startswith(AIRPORT) for j in keep):
                continue
            runs = [(t0, 31, 0) for t0 in d["wk"]] + [(t0, 96, 0) for t0 in d["we"]]
            if not runs:
                for wkf, wef, lo, hi, _hmin, hmax in d.get("hw", []):
                    mask = (31 if wkf else 0) | (96 if wef else 0)
                    runs += [(t0, mask, 1) for t0 in range(lo, hi + 1, hmax)]
            if not runs:
                continue
            # a departure that runs on both day types is stored once
            merged = {}
            for t0, mask, est in runs:
                merged[(t0, est)] = merged.get((t0, est), 0) | mask
            ids = []
            for j in keep:
                s = d["s"][j]
                if s not in stop_of:
                    name, lon, lat = S[s]
                    stop_of[s] = len(stops)
                    stops.append([name, lat, lon, near(s)])
                ids.append(stop_of[s])
            # minutes from the first stop, one list per time of day (the ratio k depends on the departure)
            k = d.get("k") or [1] * len(bus["bands"])
            off = [[round(d["t"][j] * kb / 60, 1) for j in keep] for kb in k]
            ri = len(routes)
            routes.append({"n": r["n"], "from": r["from"], "to": r["to"], "ops": r.get("ops", []),
                           "head": S[d["s"][-1]][0], "s": ids, "o": off})
            trips += [[ri, t0, mask, est] for (t0, est), mask in sorted(merged.items())]
    data = {"updated": bus["built"], "bands": [b[:2] for b in bus["bands"]], "stops": stops,
            "routes": routes, "trips": trips}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(routes)} route directions, {len(stops)} stops, {len(trips)} runs"
          f" ({sum(t[3] for t in trips)} from headways), TDX data of {bus['built']}")
    for x in routes:
        print(f"  {x['n']:>6} → {x['head']}: " + " · ".join(stops[i][0] for i in x["s"]))


if __name__ == "__main__":
    main()
