#!/usr/bin/env python3
"""Carrera de cada jugador al Barça → carrera.json (branca «data»).

Surt de ESPN, partit a partit: LaLiga, Champions, Europa League, Copa del Rei i Supercopa (competicions oficials, sense amistosos
ni Joan Gamper). Comparat amb Wikipedia dona les mateixes xifres (p. ex. Raphinha: 10 + 10 + 34 + 21 + 25 = 100 gols),
mentre que la fila de «carrera» de FotMob s'endarrereix i li falten gols de Supercopa.

És incremental: els partits ja acabats es guarden a carrera.json i no es tornen a demanar; cada execució només llegeix els nous.
Ús: DATA_DIR=<carpeta> python scripts/carrera.py
"""
import json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT = Path(os.environ.get("DATA_DIR") or ROOT) / "carrera.json"                # només jugadors (el que llegeix la web)
CACHE = Path(os.environ.get("DATA_DIR") or ROOT) / "carrera_partits.json"      # un registre per partit acabat (no es torna a demanar)
API = "https://site.api.espn.com/apis/site/v2/sports/soccer"
TEAM = "83"
COMPS = ["esp.1", "uefa.champions", "uefa.europa", "esp.copa_del_rey", "esp.super_cup"]
MAX_NEW = 220                     # màxim de partits nous per execució (perquè la feina no s'allargui)
FIRST = 2013                      # primera temporada (any d'inici) que es llegeix
UA = {"User-Agent": "Mozilla/5.0 (compatible; dashboard-barca/1.0)"}


def get(url, tries=3):
    for k in range(tries):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25))
        except Exception:
            if k == tries - 1:
                return None
            time.sleep(1.5 * (k + 1))


def season_now():
    n = datetime.now(timezone.utc)
    return n.year if n.month >= 7 else n.year - 1


def read_match(slug, ev_id):
    d = get(f"{API}/{slug}/summary?event={ev_id}")
    if not d:
        return None
    g, a, names = {}, {}, {}
    pf, pc, seen = [0, 0, 0], [0, 0, 0], set()      # penals a favor / en contra: [marcats, fallats, aturats] (les tandes finals no hi compten)
    for k in d.get("keyEvents") or []:
        tx = (k.get("type") or {}).get("text") or ""
        mp = tx.startswith("Penalty - ") and "shootout" not in tx.lower()
        if mp:
            ps0 = k.get("participants") or []
            key = (tx, str((k.get("team") or {}).get("id")), (k.get("clock") or {}).get("displayValue"), ((ps0[0].get("athlete") or {}).get("id") if ps0 else None))
            if key not in seen:
                seen.add(key)
                v = pf if str((k.get("team") or {}).get("id")) == TEAM else pc
                v[0 if "Scored" in tx else 2 if "Saved" in tx else 1] += 1
        if str((k.get("team") or {}).get("id")) != TEAM or not k.get("scoringPlay"):
            continue
        if "own" in tx.lower() or "shootout" in tx.lower():
            continue
        ps = k.get("participants") or []
        at = (ps[0].get("athlete") if ps else None) or {}
        if at.get("id"):
            g[at["id"]] = g.get(at["id"], 0) + 1
            names[at["id"]] = at.get("displayName") or ""
        if len(ps) > 1 and "penalty" not in tx.lower():
            asst = ps[1].get("athlete") or {}
            if asst.get("id"):
                a[asst["id"]] = a.get(asst["id"], 0) + 1
                names[asst["id"]] = asst.get("displayName") or names.get(asst["id"], "")
    apps = []
    for r in d.get("rosters") or []:
        if str((r.get("team") or {}).get("id")) != TEAM:
            continue
        for x in r.get("roster") or []:
            at = x.get("athlete") or {}
            if at.get("id") and (x.get("starter") or x.get("subbedIn")):
                apps.append(at["id"])
                names[at["id"]] = at.get("displayName") or names.get(at["id"], "")
    fc = fo = -1       # faltes comeses pel Barça i pel rival (boxscore); -1 si el partit no en porta
    for t in (d.get("boxscore") or {}).get("teams") or []:
        for st in t.get("statistics") or []:
            if st.get("name") == "foulsCommitted":
                try:
                    v = int(float(st.get("displayValue")))
                except Exception:
                    continue
                if str((t.get("team") or {}).get("id")) == TEAM:
                    fc = v
                else:
                    fo = v
    if fc < 0 or fo < 0:
        fc = fo = -1
    return {"g": g, "a": a, "p": apps, "n": names, "pf": pf, "pc": pc, "fc": fc, "fo": fo}


def main():
    cache = {}
    if CACHE.exists():
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    todo = []
    full = bool(cache.get("_full"))      # quan ja s'han llegit totes les temporades passades només cal mirar l'actual
    for season in ([season_now()] if full else range(FIRST, season_now() + 1)):
        for slug in COMPS:
            j = get(f"{API}/{slug}/teams/{TEAM}/schedule?season={season}")
            for e in (j or {}).get("events") or []:
                st = ((e.get("competitions") or [{}])[0].get("status") or {}).get("type", {}).get("state")
                if st == "post" and e["id"] not in cache:
                    todo.append((slug, e["id"], season, (e.get("date") or "")[:10]))
    print(f"{len(cache)} partits desats · {len(todo)} de nous")
    old = [(m.get("c"), k, m.get("s"), m.get("d")) for k, m in cache.items() if not k.startswith("_") and (len(m.get("pc") or []) < 3 or "fc" not in m) and m.get("c")]   # desats abans de llegir els penals
    pending = max(0, len(todo) - MAX_NEW)      # la primera vegada hi ha molts partits: es fan per tandes i carrera.json no es publica fins que n'hi ha cap de pendent
    todo = (todo + old)[:MAX_NEW]       # primer els nous; després, els antics que encara no tenen els penals
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda t: read_match(t[0], t[1]), todo))
    for (slug, eid, season, date), m in zip(todo, res):
        if m is not None:
            m.update({"c": slug, "s": season, "d": date})
            cache[eid] = m
    old_left = sum(1 for k, m in cache.items() if not k.startswith("_") and (len(m.get("pc") or []) < 3 or "fc" not in m))
    if not pending and not full:
        cache["_full"] = True
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if pending:
        print(f"Falten {pending} partits: carrera.json encara no es publica")
        return
    players = {}
    for k, m in cache.items():
        if k.startswith("_"):
            continue
        for pid in set(m["p"]) | set(m["g"]) | set(m["a"]):
            q = players.setdefault(pid, {"n": "", "g": 0, "a": 0, "as": 0, "s": {}})
            q["n"] = m["n"].get(pid) or q["n"]
            s = q["s"].setdefault(str(m["s"]), {"g": 0, "a": 0, "as": 0})
            s["a"] += 1 if pid in m["p"] else 0
            s["g"] += m["g"].get(pid, 0)
            s["as"] += m["a"].get(pid, 0)
    pens = {}
    for k, m in cache.items():
        if k.startswith("_") or len(m.get("pc") or []) < 3 or "fc" not in m:
            continue
        q = pens.setdefault(str(m["s"]), {"s": 0, "m": 0, "sv": 0, "cs": 0, "cm": 0, "cv": 0, "fc": 0, "fo": 0, "nf": 0, "c": {}})
        w = q["c"].setdefault(m["c"], {"s": 0, "m": 0, "sv": 0, "cs": 0, "cm": 0, "cv": 0, "fc": 0, "fo": 0, "nf": 0})
        for o in (q, w):      # total de la temporada i desglossat per competició (s/m/sv = a favor; cs/cm/cv = en contra: marcats, fallats, aturats)
            o["s"] += m["pf"][0]; o["m"] += m["pf"][1]; o["sv"] += m["pf"][2]; o["cs"] += m["pc"][0]; o["cm"] += m["pc"][1]; o["cv"] += m["pc"][2]
            if m["fc"] >= 0:      # faltes: comeses pel Barça (en contra) i pels rivals (a favor), amb el nombre de partits amb dada
                o["fc"] += m["fc"]; o["fo"] += m["fo"]; o["nf"] += 1
    for q in players.values():
        for s in q["s"].values():
            q["g"] += s["g"]; q["a"] += s["a"]; q["as"] += s["as"]
    out = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "first": FIRST, "pens": pens, "pens_full": old_left == 0, "players": players}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(players)} jugadors · {len(cache)} partits")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("carrera.py:", e, file=sys.stderr)
        sys.exit(0)
