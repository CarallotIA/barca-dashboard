#!/usr/bin/env python3
"""Estadístiques d'equip i de jugador del Barça per temporada i competició (font: FotMob) → stats.json.

FotMob publica per cada competició i temporada un rànquing complet de cada estadística (data.fotmob.com/stats/<lliga>/season/<temporada>/<estadística>.json).
Aquí es queda només el que és del Barça (valor + posició al rànquing). La puntuació «FotMob rating» NO es recull.
Les temporades passades no canvien: es reutilitzen de l'execució anterior. La temporada en curs es refà cada 5 h.

Ús: DATA_DIR=<carpeta> python scripts/estadistiques.py
"""
import gzip, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR") or Path(__file__).parent.parent)
OUT = DATA / "stats.json"
UA = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"}
TEAM = 8634
COMPS = {"87": ("liga", "LaLiga"), "42": ("ucl", "Champions"), "138": ("copa", "Copa del Rei"), "139": ("super", "Supercopa")}
N_SEASONS = 11         # totes les temporades que FotMob té (des de 2016/17): la carrera sencera al Barça
N_RECENT = 3           # de les temporades més antigues només es guarden els jugadors de la plantilla actual
BUDGET_S = 420         # si el primer cop triga massa, es para i la propera execució (15 min) continua
T0 = time.time()
REFRESH_H = 5

PLAYER_STATS = ["mins_played"]   # només per saber qui ha jugat amb el Barça a cada competició-temporada
TEAM_STATS = ["goals_team_match", "goals_conceded_team_match", "possession_percentage_team", "clean_sheet_team", "expected_goals_team",
              "_xg_diff_team", "ontarget_scoring_att_team", "big_chance_team", "big_chance_missed_team", "accurate_pass_team",
              "accurate_long_balls_team", "accurate_cross_team", "penalty_won_team", "touches_in_opp_box_team", "corner_taken_team",
              "_set_piece_goals_team", "expected_goals_conceded_team", "interception_team", "total_tackle_team", "effective_clearance_team",
              "poss_won_att_3rd_team", "_set_piece_goals_conceded_team", "saves_team", "fk_foul_lost_team", "total_yel_card_team", "total_red_card_team"]


def get(url):
    for i in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40)
            b = r.read()
            if b[:2] == b"\x1f\x8b":
                b = gzip.decompress(b)
            return b
        except Exception as ex:
            err = ex
    raise err


def jget(url):
    return json.loads(get(url))


def fetch_stat(league, sid, stat):
    try:
        j = jget(f"https://data.fotmob.com/stats/{league}/season/{sid}/{stat}.json")
        return stat, (j.get("TopLists") or [{}])[0].get("StatList") or []
    except Exception:
        return stat, None


def season_block(league, sid):
    """Equip (valor, subvalor, posició, n equips, partits) i identificadors dels jugadors que hi han jugat."""
    with ThreadPoolExecutor(8) as ex:
        pl = dict(ex.map(lambda s: fetch_stat(league, sid, s), PLAYER_STATS))
        tm = dict(ex.map(lambda s: fetch_stat(league, sid, s), TEAM_STATS))
    team = {}
    for k, lst in tm.items():
        if not lst:
            continue
        row = next((x for x in lst if x.get("TeamId") == TEAM), None)
        if row:
            team[k] = [row["StatValue"], row.get("SubStatValue"), row["Rank"], len(lst), row.get("MatchesPlayed")]
    ids = sorted({str(x["ParticiantId"]) for x in pl.get("mins_played") or [] if x.get("TeamId") == TEAM})
    if not team and not ids:
        return None
    return {"team": team, "ids": ids}


def fnum(x):
    try:
        return float(str(x).replace(",", "."))
    except Exception:
        return None


def pos_group(pd):
    """G / D / M / F a partir de la posició principal de FotMob."""
    try:
        ps = pd["positions"]
        main = next((p for p in ps if p.get("isMainPosition")), ps[0])["strPos"]["key"]
    except Exception:
        return None
    if "keeper" in main:
        return "G"
    if "back" in main or "centre" in main and "mid" not in main:
        return "D"
    if "midfield" in main:
        return "M"
    return "F"


def parse_player(j):
    """Seccions de playerStats → {mp, st, min, v:{id:[valor, per90]}}. La puntuació (rating) NO es recull."""
    o = {"v": {}}
    for it in (j.get("topStatCard") or {}).get("items") or []:
        k = it.get("localizedTitleId")
        if k == "matches_uppercase":
            o["mp"] = int(fnum(it.get("statValue")) or 0)
        elif k == "player_started_matches":
            o["st"] = int(fnum(it.get("statValue")) or 0)
        elif k == "minutes_played":
            o["min"] = int(fnum(it.get("statValue")) or 0)
    for sec in (j.get("statsSection") or {}).get("items") or []:
        for it in sec.get("items") or []:
            k = it.get("localizedTitleId")
            v = fnum(it.get("statValue"))
            if not k or v is None or "rating" in k:
                continue
            p90 = it.get("per90")
            o["v"][k] = [round(v, 2), round(p90, 2) if isinstance(p90, (int, float)) else None]
    if not o.get("min"):   # els porters no porten els minuts a la targeta: s'estimen amb les estadístiques «per 90»
        est = []
        for sec in (j.get("statsSection") or {}).get("items") or []:
            for it in sec.get("items") or []:
                v, p90 = fnum(it.get("statValue")), it.get("per90")
                if v and v >= 5 and isinstance(p90, (int, float)) and p90 > 0 and "percent" not in str(it.get("statFormat")):
                    est.append(v / p90 * 90)
        if est:
            est.sort()
            o["min"] = int(round(est[len(est) // 2]))
    cells = {}
    for pt in ((j.get("heatmap") or {}).get("coordinates")) or []:
        i = min(13, int(pt["y"] // 5)) * 21 + min(20, int(pt["x"] // 5))   # quadrícula 21×14 (cel·les de 5 m) sobre un camp de 105×68
        cells[i] = cells.get(i, 0) + 1
    if cells:
        o["hm"] = [x for i, c in sorted(cells.items()) for x in (i, c)]
    return o if o["v"] or o.get("mp") else None


def parse_meta(pd):
    """Trajectòria, trofeus, valor de mercat i traspassos d'un jugador (playerData)."""
    car = []
    for e in (((pd.get("careerHistory") or {}).get("careerItems") or {}).get("senior") or {}).get("teamEntries") or []:
        car.append([e.get("team"), e.get("teamId"), (e.get("startDate") or "")[:7], (e.get("endDate") or "")[:7] or None,
                    fnum(e.get("appearances")), fnum(e.get("goals")), fnum(e.get("assists"))])
    tro = []
    for tm in (pd.get("trophies") or {}).get("playerTrophies") or []:
        for tn in tm.get("tournaments") or []:
            tro.append([tm.get("teamName"), tn.get("leagueName"), tn.get("seasonsWon") or [], tn.get("seasonsRunnerUp") or []])
    mv = [[(x.get("date") or "")[:7], x.get("value")] for x in (pd.get("marketValues") or {}).get("values") or [] if x.get("value")]
    tr = [[x.get("fromClub"), x.get("toClub"), x.get("transferDate"), (x.get("fee") or {}).get("value"), bool(x.get("onLoan"))] for x in pd.get("transfers") or []]
    return {"car": car, "tro": tro, "mv": mv, "tr": tr}


def players_block(old_pl, blocks, seasons, squad):
    """Per cada jugador del Barça: estadístiques completes per temporada i competició (playerStats)."""
    ids = {}   # pid -> {season: {code}}
    recent = set(seasons[:N_RECENT])
    for season, comps in blocks.items():
        for code, blk in comps.items():
            for pid, p in blk["players"].items():
                if season not in recent and pid not in squad:
                    continue
                ids.setdefault(pid, {}).setdefault(season, set()).add(code)
    cur = seasons[0]
    out = {}

    def one(pid):
        o = old_pl.get(pid) or {"n": None, "pos": None, "s": {}}
        try:
            pd = jget(f"https://www.fotmob.com/api/data/playerData?id={pid}")
        except Exception:
            return pid, (o if o["s"] else None)
        o["n"] = pd.get("name") or o["n"]
        o.update(parse_meta(pd))
        o["pp"] = [[x["strPosShort"]["label"], x.get("occurences", 0), bool(x.get("isMainPosition"))]
                   for x in (pd.get("positionDescription") or {}).get("positions") or []]   # posició principal i altres posicions
        o["pos"] = squad.get(pid) or pos_group(pd.get("positionDescription")) or o["pos"]
        tmap = {}
        for ss in pd.get("statSeasons") or []:
            for tr in ss.get("tournaments") or []:
                tmap[(ss["seasonName"], str(tr["tournamentId"]))] = tr["entryId"]
        for season, codes in ids[pid].items():
            for code in codes:
                have = o["s"].get(season, {}).get(code)
                if have and "hm" in have and "min" in have and season != cur and "force" not in sys.argv:
                    continue
                if time.time() - T0 > BUDGET_S:
                    continue
                tid = next(k for k, v in COMPS.items() if v[0] == code)
                eid = tmap.get((season.replace("/", "/"), tid))
                if not eid:
                    continue
                try:
                    j = jget(f"https://www.fotmob.com/api/data/playerStats?playerId={pid}&seasonId={eid}")
                except Exception:
                    continue
                try:
                    r = parse_player(j) if j else None
                except Exception:
                    r = None
                if r:
                    o["s"].setdefault(season, {})[code] = r
        return pid, (o if o["s"] else None)

    with ThreadPoolExecutor(6) as ex:
        for pid, o in ex.map(one, list(ids)):
            if o:
                out[pid] = o
    return out


def espn_records():
    """Resultats (PJ, V, E, D, GF, GC) per temporada i competició (ESPN)."""
    names = {"Spanish LALIGA": "liga", "UEFA Champions League": "ucl", "Spanish Copa del Rey": "copa", "Spanish Supercopa": "super"}
    now = datetime.now(timezone.utc)
    cur = now.year if now.month >= 7 else now.year - 1
    rec = {}
    for s in range(cur - N_SEASONS + 1, cur + 1):
        try:
            d = jget(f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/83/schedule?season={s}")
        except Exception:
            continue
        lab = f"{s}/{s + 1}"
        for e in d.get("events", []):
            c = e["competitions"][0]
            code = names.get((e.get("league") or {}).get("name") or e.get("seasonType", {}).get("name"))
            if not code or not c["status"]["type"].get("completed"):
                continue
            me = next(x for x in c["competitors"] if x["team"]["id"] == "83")
            op = next(x for x in c["competitors"] if x["team"]["id"] != "83")
            sc = lambda x: int(float(x["score"]["displayValue"] if isinstance(x["score"], dict) else x["score"]))
            gf, gc = sc(me), sc(op)
            r = rec.setdefault(lab, {}).setdefault(code, {"pj": 0, "v": 0, "e": 0, "d": 0, "gf": 0, "gc": 0})
            r["pj"] += 1
            r["v" if gf > gc else "d" if gf < gc else "e"] += 1
            r["gf"] += gf
            r["gc"] += gc
    return rec


def espn_roles():
    """On ha jugat cada titular aquesta temporada (alineacions oficials d'ESPN, sense amistosos): {id ESPN: {n, st, s:{lloc: partits}}}."""
    now = datetime.now(timezone.utc)
    cur = now.year if now.month >= 7 else now.year - 1
    d = jget(f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/83/schedule?season={cur}")
    place433 = {1: "G", 2: "RB", 3: "LB", 4: "DM", 5: "CB", 6: "CB", 7: "CM", 8: "CM", 9: "ST", 10: "RW", 11: "LW"}
    abbr = {"G": "G", "RB": "RB", "LB": "LB", "CD": "CB", "CD-L": "CB", "CD-R": "CB", "DM": "DM", "CM": "CM", "CM-L": "CM", "CM-R": "CM", "AM": "CM",
            "AM-L": "LW", "AM-R": "RW", "LM": "CM", "RM": "CM", "LF": "LW", "RF": "RW", "F": "ST", "CF": "ST"}
    out = {}
    for e in sorted(d.get("events", []), key=lambda e: e["date"]):
        slug = (e.get("league") or {}).get("slug") or ""
        if not slug or slug.startswith("club.friendly") or not e["competitions"][0]["status"]["type"].get("completed"):
            continue
        try:
            s = jget(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/summary?event={e['id']}")
        except Exception:
            continue
        r = next((x for x in s.get("rosters", []) if x["team"]["id"] == "83"), None)
        if not r:
            continue
        f433 = r.get("formation") == "4-3-3"
        for p in r["roster"]:
            if not p.get("starter"):
                continue
            try:
                slot = place433.get(int(p.get("formationPlace"))) if f433 else abbr.get(p["position"]["abbreviation"])
            except Exception:
                slot = None
            if not slot:
                continue
            o = out.setdefault(str(p["athlete"]["id"]), {"n": p["athlete"]["displayName"], "st": 0, "s": {}})
            o["st"] += 1
            o["s"][slot] = o["s"].get(slot, 0) + 1
    return out


def venues(team):
    """Estadi i aforament dels propers partits (FotMob), amb la data UTC del partit com a clau."""
    out = {}
    fx = [f for f in team["fixtures"]["allFixtures"]["fixtures"] if not (f.get("status") or {}).get("finished")][:8]
    for f in fx:
        try:
            m = jget(f"https://www.fotmob.com/api/data/matchDetails?matchId={f['id']}")
            sd = ((m.get("content") or {}).get("matchFacts") or {}).get("infoBox", {}).get("Stadium") or {}
            if sd.get("capacity"):
                out[f["status"]["utcTime"][:10]] = {"n": sd.get("name"), "cap": sd["capacity"]}
        except Exception:
            continue
    return out


def fotmob_xi(team):
    """Onze titular del proper partit segons FotMob, només si ja és el confirmat (no el «predicted»)."""
    fx = [f for f in team["fixtures"]["allFixtures"]["fixtures"] if not (f.get("status") or {}).get("finished") and not (f.get("status") or {}).get("cancelled")]
    if not fx:
        return {}
    f = fx[0]
    lu = ((jget(f"https://www.fotmob.com/api/data/matchDetails?matchId={f['id']}").get("content") or {}).get("lineup")) or {}
    if not lu or str(lu.get("lineupType", "")).lower() == "predicted":
        return {}
    tm = next((x for x in (lu.get("homeTeam") or {}, lu.get("awayTeam") or {}) if x.get("id") == TEAM), None)
    st = (tm or {}).get("starters") or []
    if len(st) != 11:
        return {}
    return {"date": f["status"]["utcTime"][:10], "formation": tm.get("formation") or "", "type": lu.get("lineupType"),
            "jerseys": [str(p.get("shirtNumber")) for p in st if p.get("shirtNumber") is not None]}


def main():
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    if old.get("v") != 2:
        old = {}
    age_h = 1e9
    if old.get("generated"):
        age_h = (datetime.now(timezone.utc) - datetime.fromisoformat(old["generated"].replace("Z", "+00:00"))).total_seconds() / 3600
    try:
        team = jget("https://www.fotmob.com/api/data/teams?id=8634&ccode3=ESP")
    except Exception as ex:   # FotMob ha passat a exigir autenticació (401): es conserven les dades de l'última execució bona
        print(f"  ✗ FotMob no respon ({ex}): es deixa stats.json com està")
        return
    ts = [x for x in team["stats"]["tournamentSeasons"] if x["parentLeagueId"] in COMPS]
    seasons = sorted({x["season"] for x in ts}, reverse=True)[:N_SEASONS]
    squad = {}
    for grp in team["squad"]["squad"]:
        for m in grp["members"]:
            g = {"keepers": "G", "defenders": "D", "midfielders": "M", "attackers": "F"}.get(grp["title"])
            if g:
                squad[str(m["id"])] = g
    data = {s: {c: {"team": tm, "ids": old.get("ids", {}).get(s, {}).get(c, [])} for c, tm in cs.items()} for s, cs in old.get("team", {}).items()}
    force = "force" in sys.argv
    added = False
    for season in seasons:
        for x in ts:
            if x["season"] != season:
                continue
            code = COMPS[x["parentLeagueId"]][0]
            have = data.get(season, {}).get(code)
            current = season == seasons[0]
            if have and not (current and age_h >= REFRESH_H) and not force:
                continue
            if time.time() - T0 > BUDGET_S:
                continue
            print(f"  · {COMPS[x['parentLeagueId']][1]} {season}…", end=" ", flush=True)
            blk = season_block(x["parentLeagueId"], x["tournamentId"])
            print("sense dades" if not blk else f"{len(blk['ids'])} jugadors, {len(blk['team'])} estadístiques d'equip")
            if blk:
                data.setdefault(season, {})[code] = blk
                added = True
    # només cal refer jugadors si hi ha dades noves (temporada en curs vella) o falta alguna cosa
    refresh = age_h >= REFRESH_H or force or added or time.time() - T0 > BUDGET_S or not old.get("players") or any("car" not in p or "pp" not in p or any("min" not in e for cs in p["s"].values() for e in cs.values()) for p in old["players"].values())   # format antic: refer
    players = old.get("players", {})
    if refresh:
        print("  · jugadors (playerStats)…", end=" ", flush=True)
        blocks = {s: {c: {"players": {i: 1 for i in b["ids"]}} for c, b in cs.items()} for s, cs in data.items() if s in seasons}
        players = players_block(players, blocks, seasons, squad)
        print(f"{len(players)} jugadors")
    try:
        roles = espn_roles()
    except Exception as ex:
        print("  (posicions reals no disponibles:", ex, ")")
        roles = old.get("roles", {})
    try:
        ven = venues(team)
    except Exception as ex:
        print("  (aforaments no disponibles:", ex, ")")
        ven = {}
    try:
        xi = fotmob_xi(team)
        if xi:
            print("  ✓ onze confirmat (FotMob):", xi["formation"], xi["jerseys"])
    except Exception as ex:
        print("  (onze de FotMob no disponible:", ex, ")")
        xi = {}
    out = {"v": 2, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if refresh else old.get("generated"), "seasons": [s for s in seasons if s in data],
           "comps": [{"code": c, "name": n} for c, n in COMPS.values()],
           "team": {s: {c: b["team"] for c, b in cs.items()} for s, cs in data.items() if s in seasons},
           "ids": {s: {c: b["ids"] for c, b in cs.items()} for s, cs in data.items() if s in seasons},
           "players": players, "rec": espn_records(), "roles": roles, "venues": ven, "xi": xi}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK: {OUT.name} {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
