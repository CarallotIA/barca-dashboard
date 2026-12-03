#!/usr/bin/env python3
"""Prova d'API-Football: pla, límits, accés a la temporada 2026 i forma de les dades. No imprimeix mai la clau ni dades personals del compte."""
import json, os, sys, urllib.parse, urllib.request

KEY = os.environ.get("APIFOOTBALL_KEY", "")
BASE = "https://v3.football.api-sports.io"
TEAM, LEAGUE, SEASON = 529, 140, 2026


def get(path, **q):
    url = f"{BASE}/{path}" + ("?" + urllib.parse.urlencode(q) if q else "")
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"x-apisports-key": KEY, "Accept": "application/json"}), timeout=40)
    left = r.headers.get("x-ratelimit-requests-remaining")
    return json.loads(r.read()), left


def main():
    if not KEY:
        sys.exit("Falta el secret APIFOOTBALL_KEY")
    d, left = get("status")
    resp = d.get("response") or {}
    sub = resp.get("subscription") or {}
    req = resp.get("requests") or {}
    print("PLA:", sub.get("plan"), "· actiu:", sub.get("active"), "· peticions avui:", req.get("current"), "/", req.get("limit_day"), "· errors:", d.get("errors"))
    d, left = get("fixtures", team=TEAM, season=SEASON)
    print("FIXTURES temporada", SEASON, "· errors:", d.get("errors"), "· resultats:", d.get("results"), "· queden avui:", left)
    done = [x for x in d.get("response", []) if x["fixture"]["status"]["short"] == "FT"]
    if not done:
        print("  (cap partit acabat visible)")
        return
    last = max(done, key=lambda x: x["fixture"]["timestamp"])
    fid = last["fixture"]["id"]
    print("  últim partit acabat:", last["teams"]["home"]["name"], last["goals"]["home"], "-", last["goals"]["away"], last["teams"]["away"]["name"], "· id", fid, "· lliga", last["league"]["name"])
    d, _ = get("fixtures/lineups", fixture=fid)
    for t in d.get("response", []):
        if t["team"]["id"] == TEAM:
            print("  ALINEACIÓ:", t.get("formation"), "· titulars:", [(p["player"]["number"], p["player"]["name"], p["player"]["pos"], p["player"].get("grid")) for p in t["startXI"]])
    d, _ = get("fixtures/players", fixture=fid)
    for t in d.get("response", []):
        if t["team"]["id"] == TEAM and t["players"]:
            p0 = t["players"][0]
            print("  ESTADÍSTIQUES per jugador:", len(t["players"]), "jugadors · camps del primer:", {k: list(v.keys()) if isinstance(v, dict) else v for k, v in p0["statistics"][0].items()})
    d, _ = get("fixtures/events", fixture=fid)
    print("  ESDEVENIMENTS:", [(e["time"]["elapsed"], e["type"], e["detail"], e["player"]["name"]) for e in d.get("response", [])][:12])
    d, left = get("players", team=TEAM, season=SEASON, page=1)
    print("  JUGADORS (temporada) pàg 1:", d.get("paging"), "· errors:", d.get("errors"), "· queden avui:", left)


if __name__ == "__main__":
    main()
