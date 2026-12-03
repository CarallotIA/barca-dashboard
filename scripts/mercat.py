#!/usr/bin/env python3
"""Mercat de fitxatges del Barça → mercat.json (branca «data»).

Rumour Mill de FotMob (jugador, origen, destí, import, probabilitat). Es prova amb una sola petició normal per execució;
mentre FotMob respongui 401/403 no es fa res (el dashboard mostra la foto de rumors.json) i, quan torni a respondre, es
renova sol. No es fa cap intent de saltar-se el bloqueig.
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


def main():
    try:
        rows = fotmob()
    except Exception as ex:   # FotMob encara no respon: es manté el fitxer anterior i el dashboard fa servir rumors.json
        print("  (FotMob no disponible:", ex, ")")
        return
    if not rows:
        print("Cap rumor del Barça: es manté el fitxer anterior")
        return
    OUT.write_text(json.dumps({"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "fotmob", "rumours": rows}, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {len(rows)} rumors del Barça de FotMob")


if __name__ == "__main__":
    main()
