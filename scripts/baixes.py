"""Detecta automàticament lesions, sancions i recuperacions dels jugadors a partir de les notícies.

No cal validar res: cada vegada que s'executa actualitza_feeds.py es llegeixen les notícies noves,
es classifica què diu cada frase de cada jugador (baixa / dubte / torna) i es manté un estat
a baixes_estat.json. L'estat caduca sol: quan el jugador torna a jugar (ESPN suma un partit),
quan passa el temps previst o quan una notícia més recent diu que ha tornat.
"""
import json, re, unicodedata, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import os
HERE = Path(os.environ.get("DATA_DIR") or Path(__file__).parent.parent)
STATE = HERE / "baixes_estat.json"
RET_FILE = HERE / "retorns.json"      # jugadors que tornen d'una lesió (Flick no els fa titulars el primer partit); la web ho aixeca quan ja han jugat
LAST_RETORNS = {}
# Retorns coneguts que el detector no pot reconstruir (la baixa ja havia caducat): dorsal -> (data del retorn, motiu)
SEED_RETORNS = {"16": ("2026-11-28T10:47:54+00:00", "Rodri: torna de lesió (alta confirmada per Flick)"),
                "15": ("2026-11-28T10:47:54+00:00", "Christensen: torna de lesió (alta confirmada per Flick)")}
INJURY = re.compile(r"lesion|esguince|rotura|fractura|contractura|distension|tendinitis|cirugia|operad|sindesm|molestias|fisura")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/teams/83/roster"
UA = {"User-Agent": "Mozilla/5.0"}
COMMON = {"lopez", "garcia", "martin", "rodriguez", "gonzalez", "hernandez", "alonso", "perez"}  # cognoms que confonen amb altra gent
NUM = {"un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}

RETURN = re.compile(r"vuelve|vuelta|regresa|reaparece|recupera|recuperad|recibe el alta|alta medica|convocad|disponible|listo para|supera la lesion|superada|ya esta bien|ya entrena|entrena con el grupo")
DOUBT = re.compile(r"duda|dudos|optimismo|pendiente de evolucion|molestias|podria volver|posibles? retornos?|en el aire|llega justo|se llega|evolucion")
OUT = re.compile(r"lesion|lesionad|baja\b|bajas\b|causa baja|esguince|rotura|fractura|sancion|sancionad|no jugara|se pierde|se perdera|descartad|operad|contractura|distension|tendinitis|cirugia|sindesmosis")
PAST = re.compile(r"fruto de|tras las lesiones|pese a las lesiones|ausencias de|con las bajas|debido a las lesiones")  # mencions de fons, no notícia


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", unicodedata.normalize("NFD", (s or "").lower()).encode("ascii", "ignore").decode())).strip()


def roster():
    d = json.loads(urllib.request.urlopen(urllib.request.Request(ESPN, headers=UA), timeout=30).read())
    out = []
    for a in d["athletes"]:
        if not a.get("jersey"):
            continue
        g = {s["name"]: s["value"] for c in a.get("statistics", {}).get("splits", {}).get("categories", []) for s in c["stats"]}
        out.append({"j": str(a["jersey"]), "name": a["displayName"], "apps": int(g.get("appearances", 0))})
    return out


def aliases(players):
    toks = {}
    for p in players:
        for t in norm(p["name"]).split():
            toks.setdefault(t, set()).add(p["j"])
    al = {}
    for p in players:
        a = {norm(p["name"])}
        for t in norm(p["name"]).split():
            if len(t) >= 4 and len(toks[t]) == 1 and t not in COMMON:
                a.add(t)
        al[p["j"]] = a
    return al


def classify(window):
    if PAST.search(window):
        return None
    if RETURN.search(window):
        return "return"
    if DOUBT.search(window):
        return "doubt"
    if OUT.search(window):
        return "out"
    return None


def detect(news, players):
    """Retorna {dorsal: (data, tipus, motiu, fins)} amb la notícia més recent de cada jugador."""
    al = aliases(players)
    flat = [(a, j) for j, s in al.items() for a in s]
    flat.sort(key=lambda x: -len(x[0]))
    found = {}
    for n in news:
        try:
            date = datetime.fromisoformat(n["date"].replace("Z", "+00:00"))
        except Exception:
            continue
        for part in (n["title"], n.get("desc", "")):
            text = norm(part)
            if not text:
                continue
            hits = []  # (inici, final, dorsal)
            for a, j in flat:
                for m in re.finditer(r"\b" + re.escape(a) + r"\b", text):
                    if not any(s <= m.start() < e for s, e, _ in hits):
                        hits.append((m.start(), m.end(), j))
            hits.sort()
            if not hits or PAST.search(text):
                continue
            # cada paraula clau s'assigna només al jugador més proper (màx. 55 caràcters)
            per = {}
            for kind, rx in (("return", RETURN), ("doubt", DOUBT), ("out", OUT)):
                for m in rx.finditer(text):
                    def dist(h):
                        return 0 if h[0] <= m.start() < h[1] else (m.start() - h[1] if m.start() >= h[1] else h[0] - m.end())
                    h = min(hits, key=dist)
                    if dist(h) <= 55:
                        per.setdefault(h[2], set()).add(kind)
            # llistes tipus «Rodri y Christensen»: el que val per a un val per als enllaçats amb «y/e»
            for _ in range(3):
                for x in range(len(hits) - 1):
                    gap = text[hits[x][1]:hits[x + 1][0]]
                    if re.fullmatch(r" (y|e) ", gap) or gap == " ":
                        l, r = hits[x][2], hits[x + 1][2]
                        if l in per and r not in per:
                            per[r] = set(per[l])
                        elif r in per and l not in per:
                            per[l] = set(per[r])
            for j, kinds in per.items():
                kind = "return" if "return" in kinds else "doubt" if "doubt" in kinds else "out"
                until = None
                if kind == "out" and "sancion" in text:
                    m = re.search(r"(\d+|un|dos|tres|cuatro|cinco) partidos?", text)
                    k = (int(m.group(1)) if m.group(1).isdigit() else NUM.get(m.group(1), 1)) if m else 1
                    until = (date + timedelta(days=7 * k + 1)).isoformat()
                cur = found.get(j)
                pri = {"out": 2, "doubt": 1, "return": 0}
                if not cur or date > cur[0] or (date == cur[0] and pri[kind] > pri[cur[1]]):
                    found[j] = (date, kind, n["title"][:110], until)
    return found


# ---------------------------------------------------------------------------------------------------------
# Font fiable: la secció de notícies del primer equip a fcbarcelona.cat (comunicats mèdics, convocatòries,
# entrenaments). Les notícies de mitjans només es fan servir per a les sancions.
# ---------------------------------------------------------------------------------------------------------
import html as _html
FCB = "https://www.fcbarcelona.cat"
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
              "Accept": "text/html,*/*", "Accept-Language": "ca,es;q=0.8"}
MESOS = {"gen": 1, "febr": 2, "març": 3, "abr": 4, "maig": 5, "juny": 6, "jul": 7, "ag": 8, "set": 9, "oct": 10, "nov": 11, "des": 12}
RELEVANT = re.compile(r"comunicat m[eè]dic|convocat|llista per|treball|tornada|retorn|torna\b|alta\b|lesi|sanci|recuper", re.I)
LAST_CALL = {}
EXTRA_ALIAS = {"rodrigo": "rodri"}


def _get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=BROWSER_UA), timeout=30).read().decode("utf-8", "ignore")


def _plain(s):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>|<[^>]+>", " ", s or ""))).strip()


def _ca_date(s):
    now = datetime.now(timezone.utc)
    m = re.search(r"Fa\s+(\d+)\s*(min|h|d)", s)
    if m:
        n, u = int(m.group(1)), m.group(2)
        return now - (timedelta(minutes=n) if u == "min" else timedelta(hours=n) if u == "h" else timedelta(days=n))
    m = re.search(r"(\d{1,2})\s+d[e’']\s*([a-zç]+)\.?\s+(\d{2})", s.replace("’", "’"))
    if m and m.group(2) in MESOS:
        return datetime(2000 + int(m.group(3)), MESOS[m.group(2)], int(m.group(1)), 12, 0, tzinfo=timezone.utc)
    return now


def fcb_items():
    page = _get(FCB + "/ca/futbol/primer-equip/noticies/")
    out, seen = [], set()
    for p in re.split(r'(?=<a href="/ca/futbol/primer-equip/noticies/\d+/)', page)[1:]:
        href = re.match(r'<a href="([^"?]+)', p).group(1)
        mt = re.search(r'class="(?:thumbnail__title|news-hero__title)[^"]*">\s*([\s\S]*?)\s*</', p)
        if href in seen or not mt:
            continue
        seen.add(href)
        mtm = re.search(r'<time class="(?:thumbnail__time|content-time)">([\s\S]*?)</time>', p)
        md = re.search(r'class="thumbnail__desc">([\s\S]*?)</div>', p)
        out.append({"url": FCB + href, "title": _plain(mt.group(1)), "desc": _plain(md.group(1)) if md else "", "date": _ca_date(_plain(mtm.group(1)) if mtm else "")})
    return out


def fcb_body(url, title):
    """Resum + cos de l'article (sense capçalera ni peu)."""
    raw = _get(url)
    ms = re.search(r'class="article__summary">([\s\S]*?)</div>', raw)
    summary = _plain(ms.group(1)) if ms else ""
    i = raw.find('class="article__content-container"')
    i = raw.find(">", i) + 1 if i >= 0 else 0
    body = ""
    for m in re.finditer("Comparteix aquest article", raw[i:]):
        cand = _plain(raw[i:i + m.start()])
        cand = re.sub(r"^Comparteix.*?(Copia l.enlla[cç]|Messenger)\s*", "", cand)
        if len(cand) > 60:
            body = cand
            break
    out = (summary + ". " + body) if summary else body
    return re.sub(r"\s+", " ", re.sub(r"label\.aria\.\w+|Copia l.enlla[cç]", " ", out))[:3500]


def names_in(text, al):
    """Dorsals dels jugadors esmentats (per àlies únics), en ordre d'aparició."""
    text = norm(text)
    flat = sorted(((a, j) for j, s in al.items() for a in s), key=lambda x: -len(x[0]))
    hits = []
    for a, j in flat:
        for m in re.finditer(r"\b" + re.escape(a) + r"\b", text):
            if not any(s <= m.start() < e for s, e, _ in hits):
                hits.append((m.start(), m.end(), j))
    return [j for _, _, j in sorted(hits)]


def first_sentences(body, n=2, limit=150):
    s = " ".join(re.split(r"(?<=[.!?]) ", body)[:n])
    return (s[:limit - 1] + "…") if len(s) > limit else s


def official_events(players):
    """Esdeveniments {j, kind, date, motiu, causa, fins} llegits a fcbarcelona.cat, i la darrera convocatòria."""
    al = aliases(players)
    for p in players:
        for k, v in EXTRA_ALIAS.items():
            if v in norm(p["name"]).split():
                al[p["j"]].add(k)
    ev, call = [], {}
    now = datetime.now(timezone.utc)
    for it in fcb_items():
        conf = bool(re.search(r"altes i baixes|baixes|disponibles|roda de premsa", it.get("desc", ""), re.I)) and now - it["date"] < timedelta(days=3)
        if not (RELEVANT.search(it["title"]) or conf) or now - it["date"] > timedelta(days=21):
            continue
        try:
            body = fcb_body(it["url"], it["title"])
        except Exception as ex:
            print("  (FCB: no es llegeix", it["url"][-40:], ex, ")")
            continue
        title, d = it["title"], it["date"]
        ntitle = norm(title)
        m = re.search(r"([^\"“”.:]{0,120}?)\s+no estaran amb nosaltres", body)
        if conf and m:   # roda de premsa de l'entrenador: «X i Y no estaran amb nosaltres»
            for j in names_in(m.group(1), al):
                ev.append({"j": j, "kind": "out", "date": d, "motiu": "Baixa per al proper partit (roda de premsa de Flick)", "causa": "lesio",
                           "fins": (d + timedelta(days=4)).isoformat()})
        if "comunicat medic" in ntitle:
            js = names_in(title, al)
            nb = norm(body)
            if re.search(r"rep l alta|alta medica|torna a estar disponible|ja esta recuperat", nb):
                ev += [{"j": j, "kind": "return", "date": d, "motiu": title} for j in js]
                continue
            kind = "doubt" if re.search(r"no esta descartat|depen de la seva evolucio|dubtos", nb) else "out"
            causa = "precaucio" if ("per precaucio" in nb and "molesties" in nb) else "lesio"
            fins = (d + timedelta(days=4)).isoformat() if kind == "out" and causa == "precaucio" else None
            for j in js:
                ev.append({"j": j, "kind": kind, "date": d, "motiu": first_sentences(body), "causa": causa, "fins": fins})
        elif "convocat" in ntitle or "convocat" in it["url"] or ntitle.startswith("la llista per"):
            m = re.search(r"(?:la convocat[oò]ria la formen|la llista (?:és|es) la seg[üu]ent|llista de convocats|aquesta és la convocat[oò]ria[^:.]{0,80}:|convocat[oò]ria (?:amb|de) \d+ (?:jugadors|futbolistes|blaugranes)[^:.]{0,40}:)[:]?\s*(.+?)\.(?:\s|$)", re.sub(r"\b([A-ZÀ-Ý])\. ", r"\1 ", body))
            if m:
                lst = re.split(r",\s*|\s+i\s+", m.group(1))
                js = [j for x in lst for j in names_in(x, al)[:1]]
                if len(js) >= 11 and (not call or d > call["date"]):
                    call = {"date": d, "url": it["url"], "jerseys": sorted(set(js)), "total": len(lst)}
            m = re.search(r"no podr[àa] comptar amb (.+?)\.\s", body)
            if m:
                for j in names_in(m.group(1), al):
                    ev.append({"j": j, "kind": "out", "date": d, "motiu": "No convocat (baixa): " + first_sentences(m.group(0), 1, 90), "causa": "lesio", "fins": None})
            m = re.search(r"[Tt]ampoc amb (.+?)(?:\.\s|$)", body)
            if m:
                prec = "molèsties" in m.group(1)
                for j in names_in(m.group(1).split(", que")[0], al):
                    ev.append({"j": j, "kind": "out", "date": d, "motiu": "No convocat: " + first_sentences(m.group(0), 1, 110),
                               "causa": "precaucio" if prec else "lesio", "fins": (d + timedelta(days=4)).isoformat() if prec else None})
        elif re.search(r"treball|tornada|retorn|torna\b|recuper", ntitle):
            sents = [s for s in re.split(r"(?<=[.!?]) ", body) if re.search(r"retorn de|ha tornat|treball(a|at|ar)? amb el grup|activitat grupal|part (del|de la) (treball|sessi)", s, re.I)]
            js = []
            for s in sents:
                js += names_in(s, al)
            js += names_in(title, al)
            for j in dict.fromkeys(js):
                ev.append({"j": j, "kind": "return", "date": d, "motiu": title})
    return sorted(ev, key=lambda e: e["date"]), call


def update(news):
    """Estat de baixes: comunicats i entrenaments de fcbarcelona.cat + sancions de la premsa. Retorna {dorsal: motiu}."""
    global LAST_RETORNS, LAST_CALL
    now = datetime.now(timezone.utc)
    try:
        players = roster()
    except Exception as ex:
        print("  (baixes: sense roster d'ESPN:", ex, ")")
        return {}
    apps = {p["j"]: p["apps"] for p in players}
    names = {p["j"]: p["name"] for p in players}
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    # es descarta l'estat antic de la premsa: només es conserven les sancions i el que ve del club
    state = {j: s for j, s in state.items() if s.get("src") == "fcb" or "sancion" in norm(s.get("motiu", ""))}
    try:
        retorns = json.loads(RET_FILE.read_text(encoding="utf-8")) if RET_FILE.exists() else {}
    except Exception:
        retorns = {}
    try:
        events, call = official_events(players)
    except Exception as ex:
        print("  (fcbarcelona.cat no disponible:", ex, ")")
        events, call = [], {}
    # sancions: de la premsa (només això)
    for j, (date, kind, title, until) in detect(news, players).items():
        if kind == "out" and "sancion" in norm(title):
            events.append({"j": j, "kind": "out", "date": date, "motiu": title, "causa": "sancio", "fins": until, "src": "press"})
    events.sort(key=lambda e: e["date"])
    for e in events:
        j, date = e["j"], e["date"]
        old = state.get(j)
        if old and datetime.fromisoformat(old["data"]) >= date:
            continue
        if e["kind"] == "return":
            if old and old.get("causa") == "lesio":
                retorns[j] = {"data": date.isoformat(), "motiu": names.get(j, j) + ": torna de lesió"}
            state.pop(j, None)
        else:
            state[j] = {"data": date.isoformat(), "tipus": e["kind"], "motiu": e["motiu"], "apps": apps.get(j, 0), "fins": e.get("fins"),
                        "causa": e.get("causa", "lesio"), "src": e.get("src", "fcb")}
    result = {}
    for j in list(state):
        s = state[j]
        age = now - datetime.fromisoformat(s["data"])
        limit = timedelta(days=5) if s["tipus"] == "doubt" else timedelta(days=60)
        if j not in apps or age > limit or (s.get("fins") and now > datetime.fromisoformat(s["fins"])) or apps[j] > s.get("apps", 0) and age > timedelta(hours=30):
            if s.get("causa") == "lesio" and s["tipus"] == "out" and j in apps:
                retorns.setdefault(j, {"data": now.isoformat(), "motiu": names.get(j, j) + ": torna de lesió"})
            del state[j]
            continue
        result[j] = ("Dubtós" if s["tipus"] == "doubt" else "Baixa") + " · " + s["motiu"]
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    for j, (d0, m0) in SEED_RETORNS.items():
        retorns.setdefault(j, {"data": d0, "motiu": m0})
    retorns = {j: r for j, r in retorns.items() if now - datetime.fromisoformat(r["data"]) < timedelta(days=14) and j not in result}
    RET_FILE.write_text(json.dumps(retorns, ensure_ascii=False, indent=1), encoding="utf-8")
    LAST_RETORNS = retorns
    LAST_CALL = ({"data": call["date"].isoformat(), "url": call["url"], "jerseys": call["jerseys"], "total": call.get("total", len(call["jerseys"]))} if call else {})
    for j, m in result.items():
        print(f"  ⚕ {names.get(j, j)}: {m}")
    if call:
        print(f"  ✓ convocatòria oficial ({len(call['jerseys'])} jugadors, {call['date'].date()})")
    return result
