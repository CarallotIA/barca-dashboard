#!/usr/bin/env python3
"""Mercat de fitxatges del Barça → mercat.json (branca «data»).

Dues fonts, sense saltar-se cap bloqueig:
  1. Rumour Mill de FotMob (dades estructurades: jugador, origen, destí, preu, probabilitat). Es prova amb una sola petició normal
     per execució; mentre FotMob respongui 401/403 es deixa estar i es continua amb la font 2. Quan torni a respondre,
     l'script passa sol a les dades de FotMob.
  2. Titulars de mercat de la premsa (Google Notícies + Mundo Deportivo), classificats per paraules clau.
Ús: DATA_DIR=<carpeta> python scripts/mercat.py
"""
import html, json, os, re, sys, unicodedata, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT = Path(os.environ.get("DATA_DIR") or ROOT) / "mercat.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; dashboard-barca/1.0)"}
BARCA_ID = 8634
MAX_DAYS = 7
MAX_NEWS = 40


def get(url, timeout=25):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def gn(q):
    return "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=es&gl=ES&ceid=ES:es"


def plain(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode())


# ---------- 1. FotMob (només si respon amb normalitat) ----------
def fotmob():
    rows = []
    for page in range(1, 9):
        raw = get(f"https://www.fotmob.com/api/data/rumours?orderBy=lastModified&page={page}&minFeeCurrency=EUR", 20)
        t = json.loads(raw).get("transfers") or []
        if not t:
            break
        for r in t:
            if BARCA_ID not in (r.get("fromClubId"), r.get("toClubId")):
                continue
            fee = r.get("fee") or {}
            rows.append({"p": r["name"], "pos": (r.get("position") or {}).get("label", ""), "from": r.get("fromClub", ""), "to": r.get("toClub", ""),
                         "src": r.get("sourceName", ""), "date": (r.get("transferDate") or "")[:10], "prob": r.get("probability") or "",
                         "fee": fee.get("value"), "loan": bool(r.get("onLoan")), "url": r.get("sourceUrl") or "",
                         "pid": r.get("playerId"), "fid": r.get("fromClubId"), "tid": r.get("toClubId")})
    return rows


# ---------- 2. Titulars de la premsa ----------
QUERIES = [
    "FC Barcelona fichaje OR fichajes OR traspaso OR cesión when:3d",
    "Barça fitxatge OR fitxatges OR traspàs when:3d",
    "Barcelona transfer target OR \"transfer news\" OR \"summer window\" OR \"January window\" when:3d",
]
MKT = re.compile(r"ficha|fichar|fichaje|fitxa|fitxatge|traspas|traspàs|cesi[oó]n|cedid|cedir|cessi[oó]|renov|interesa|sondea|oferta|objetivo|objectiu|"
                 r"transfer|signing|target|bid for|loan|salida|sortida|vender|vendre|mercado|mercat|clausula|cl[aà]usula", re.I)
REN = re.compile(r"renov|amplia contrato|ampliar contrato|ampliaci[oó]n de contrato", re.I)
OUT_ = re.compile(r"salida|sortida|sale\b|se marcha|se va\b|vender|vendre|venta\b|traspaso de|cesi[oó]n de|cedido|cedir|oferta por|quiere llevarse|interesa al|interesa a|bid for|loan|dejar[aá]? el (barça|barcelona)|abandon", re.I)


EXCL = re.compile(r"basket|baloncesto|b[aà]squet|femeni|femenin|femenino|barcelona sc|ecuador|quito|guayaquil|balonmano|handbol|hockey|futsal|waterpolo|"
                  r"meam|caballerizas|neymar explica|wnba|betsuites|v[oô]lei|klara|b[uü]hl|sekulic|punter|messi croata", re.I)
EXCL_SRC = {"Ecuavisa", "Ecuagol", "Betsuites", "Primicias", "El Universo", "Crónica Global"}


def roster_surnames():
    try:
        src = (ROOT / "index.html").read_text(encoding="utf-8")
        fcb = json.loads(re.search(r"/\*FCB_START\*/const FCB=(.*?);/\*FCB_END\*/", src, re.S).group(1))
        return {norm(p["name"]).split()[-1]: p["name"] for p in fcb["players"].values() if len(norm(p["name"]).split()[-1]) > 3}
    except Exception:
        return {}


def classify(title, names):
    n = norm(title)
    mine = [full for s, full in names.items() if re.search(r"\b" + s + r"\b", n)]
    if REN.search(title):
        return "renovacio", mine
    if mine:   # parla d'un jugador de la plantilla: sortida si ho diu clarament, si no «plantilla» (rumor sobre algú que ja hi és)
        return ("sortida" if OUT_.search(title) else "plantilla"), mine
    return "arribada", mine


def press():
    names = roster_surnames()
    items, seen = [], set()
    srcs = [(q, None) for q in QUERIES] + [("https://www.mundodeportivo.com/rss/futbol/fc-barcelona.xml", "Mundo Deportivo")]
    cut = datetime.now(timezone.utc) - timedelta(days=MAX_DAYS)
    for q, fixed in srcs:
        try:
            root = ET.fromstring(get(q if fixed else gn(q)))
        except Exception as ex:
            print("  ✗", (fixed or q)[:50], ex)
            continue
        n = 0
        for it in root.iter("item"):
            title, link = plain(it.findtext("title")), (it.findtext("link") or "").strip()
            try:
                d = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
            except Exception:
                continue
            src = fixed or ""
            if not fixed:
                k = title.rfind(" - ")
                if k > 10:
                    src, title = title[k + 3:].strip(), title[:k]
            if d < cut or not title or not link or not MKT.search(title) or EXCL.search(title) or src in EXCL_SRC:
                continue
            if not re.search(r"bar[cç]a|barcelona|culers?", norm(title) + " " + (fixed or ""), re.I) and not fixed:
                continue
            key = norm(title)[:60]
            if key in seen:
                continue
            seen.add(key)
            tipus, mine = classify(title, names)
            items.append({"title": title, "url": link, "src": src, "date": d.strftime("%Y-%m-%dT%H:%M:%SZ"), "tipus": tipus, "jugadors": mine})
            n += 1
        print(f"  ✓ {(fixed or q)[:40]}: {n}")
    items.sort(key=lambda x: x["date"], reverse=True)
    return items[:MAX_NEWS]


def main():
    out = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "press", "news": press()}
    try:
        rows = fotmob()
        if rows:
            out["source"], out["rumours"] = "fotmob", rows
            print(f"  ✓ FotMob: {len(rows)} rumors del Barça")
    except Exception as ex:
        print("  (FotMob no disponible:", ex, ")")
    if not out["news"] and "rumours" not in out:
        print("Res trobat: es manté el fitxer anterior")
        return
    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {len(out['news'])} titulars, font principal: {out['source']}")


if __name__ == "__main__":
    main()
