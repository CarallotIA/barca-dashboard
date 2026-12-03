#!/usr/bin/env python3
"""Estadístiques per jugador i xuts del partit del Barça en curs (o acabat fa menys de 6 h) → directe.json.

Font: FotMob (matchDetails). La puntuació («FotMob rating») NO es recull.
Es refà a cada execució del workflow; si no hi ha cap partit recent, el fitxer queda buit.
Ús: DATA_DIR=<carpeta> python scripts/directe.py   (per provar: MATCH_ID=<id de FotMob> per forçar un partit)
"""
import gzip, json, os, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR") or Path(__file__).parent.parent)
OUT = DATA / "directe.json"
UA = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"}
TEAM = 8634
SKIP = {"rating_title", "Shotmap"}          # la puntuació de FotMob no es mostra mai


def jget(url):
    for _ in range(3):
        try:
            b = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read()
            return json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        except Exception as ex:
            err = ex
    raise err


def pick_match():
    forced = os.environ.get("MATCH_ID")
    if forced:
        return int(forced)
    team = jget("https://www.fotmob.com/api/data/teams?id=8634&ccode3=ESP")
    now = datetime.now(timezone.utc)
    best = None
    for f in team["fixtures"]["allFixtures"]["fixtures"]:
        st = f.get("status") or {}
        if not st.get("started") or st.get("cancelled"):
            continue
        kick = datetime.fromisoformat(st["utcTime"].replace("Z", "+00:00"))
        if now - kick > timedelta(hours=6):
            continue
        if not best or kick > best[0]:
            best = (kick, f["id"])
    return best[1] if best else None


def main():
    try:
        mid = pick_match()
    except Exception as ex:   # FotMob exigeix autenticació (401): sense dades de partit, la web ho tracta com a «no disponible»
        print(f"  ✗ FotMob no respon ({ex})")
        return
    if not mid:
        OUT.write_text("{}", encoding="utf-8")
        print("  (cap partit en curs ni recent)")
        return
    m = jget(f"https://www.fotmob.com/api/data/matchDetails?matchId={mid}")
    gen = m.get("general") or {}
    players = {}
    for p in ((m.get("content") or {}).get("playerStats") or {}).values():
        if p.get("teamId") != TEAM or p.get("shirtNumber") is None:
            continue
        s = {}
        for grp in p.get("stats") or []:
            for title, v in (grp.get("stats") or {}).items():
                key = v.get("key")
                st = v.get("stat") or {}
                if key in SKIP or st.get("value") is None or key in s:
                    continue
                s[key] = [title, st.get("value"), st.get("total")]
        players[str(p["shirtNumber"])] = {"id": p.get("id"), "n": p.get("name"), "gk": bool(p.get("isGoalkeeper")), "s": s}
    ids = {v["id"]: k for k, v in players.items()}
    shots = []
    for sh in (((m.get("content") or {}).get("shotmap") or {}).get("shots")) or []:
        if sh.get("teamId") != TEAM:
            continue
        shots.append([ids.get(sh.get("playerId")), round(sh["x"], 1), round(sh["y"], 1), round(sh.get("expectedGoals") or 0, 2), sh.get("eventType"), sh.get("min"), bool(sh.get("isOnTarget"))])
    out = {"match": {"id": mid, "kick": gen.get("matchTimeUTCDate"), "started": bool(gen.get("started")), "finished": bool(gen.get("finished"))},
           "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "players": players, "shots": shots}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK: directe.json · partit {mid} · {len(players)} jugadors · {len(shots)} xuts · {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
