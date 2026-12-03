#!/usr/bin/env python3
"""Vídeos de Barça Play que fcbarcelona.es mostra a la fitxa de cada jugador.

Llegeix la pàgina pública de cada jugador (renderitzada al servidor, sense login ni claus) i desa
{dorsal: [{t: títol, u: enllaç, i: miniatura, d: durada, p: 1 si és de pagament}]} a jugadors_videos.json
(branca «data»). Els ids de jugador surten de l'objecte FCB de l'index.html. Només es refà cada 6 h.
"""
import html, json, os, re, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT = Path(os.environ.get("DATA_DIR", ROOT)) / "jugadors_videos.json"
BASE = "https://www.fcbarcelona.es"
UA = {"User-Agent": "Mozilla/5.0"}
MAX_AGE = 6 * 3600
VERSIO = 2   # puja-la si canvia el format: força un refresc encara que el fitxer sigui recent


def get(url):
    for espera in (0, 20, 60):   # el club limita les peticions (429): pausa i un parell de reintents
        time.sleep(espera)
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as ex:
            if ex.code != 429 or espera == 60:
                raise


def players():
    src = (ROOT / "index.html").read_text(encoding="utf-8")
    m = re.search(r"/\*FCB_START\*/const FCB=(.*?);/\*FCB_END\*/", src, re.S)
    fcb = json.loads(m.group(1))
    out = {}
    for jersey, p in fcb["players"].items():
        mm = re.search(r"/players/(\d+)/([^/?#]+)", p["url"])
        if mm:
            out[jersey] = (mm.group(1), mm.group(2))
    return out


def plain(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()


def videos(page):
    res = []
    for blk in page.split('<a\n        href="/es/barca-play/videos/')[1:]:
        href = re.match(r'([^"]+)"', blk)
        # el títol ve dins la targeta (data-title talla els títols amb cometes dins)
        title = re.search(r'video-thumbnail__title">\s*<div>(.*?)</div>', blk, re.S) or re.search(r'data-title="([^"]*)"', blk)
        if not (href and title):
            continue
        img = re.search(r'data-img-src="([^"]+)"', blk)
        dur = re.search(r'Iniciar v[^<]*</span>\s*(\d{1,2}:\d{2}(?::\d{2})?)', blk)
        res.append({"t": html.unescape(plain(title.group(1))), "u": BASE + "/es/barca-play/videos/" + href.group(1),
                    "i": (img.group(1) + ("" if "?" in img.group(1) else "?width=480&height=270")) if img else "", "d": dur.group(1) if dur else "",
                    "p": 1 if "entitlement-type-premium" in blk[:900] else 0})
    return res


def main():
    try:   # la data va dins el fitxer: l'mtime no serveix, el checkout de la branca data el renova sempre
        old = json.loads(OUT.read_text(encoding="utf-8"))
        if old.get("v") != VERSIO:
            raise ValueError("format antic")
        gen = datetime.strptime(old["generated"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - gen).total_seconds() < MAX_AGE:
            print("jugadors_videos.json recent: no es refà")
            return
    except Exception:
        pass
    try:   # el que ja hi havia es manté si un jugador falla ara
        out = json.loads(OUT.read_text(encoding="utf-8"))["players"]
    except Exception:
        out = {}
    fails = 0
    for jersey, (pid, slug) in players().items():
        try:
            v = videos(get(f"{BASE}/es/futbol/primer-equipo/jugadores/{pid}/{slug}"))
            if v:
                out[jersey] = v
            time.sleep(2)
        except Exception as ex:
            fails += 1
            print(f"  dorsal {jersey}: {ex}")
    if not out:
        print("Cap vídeo trobat: es manté el fitxer anterior")
        return
    OUT.write_text(json.dumps({"v": VERSIO, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "players": out}, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {sum(map(len, out.values()))} vídeos de {len(out)} jugadors ({fails} errors)")


if __name__ == "__main__":
    main()
