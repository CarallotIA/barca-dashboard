// Comptador de visites propi i anònim: no desa IP ni galetes. Només sumes per dia, pestanya, ciutat, país i tipus de dispositiu.
// Els visitants únics es compten amb un hash diari d'IP+navegador+sal que es descarta (HyperLogLog): no es pot desfer.
const crypto = require("crypto");
const { createClient } = require("redis");
let cli;
async function db() {
  if (!cli) { cli = createClient({ url: process.env.REDIS_URL }); cli.on("error", () => {}); await cli.connect(); }
  return cli;
}
module.exports = async (req, res) => {
  if (req.method !== "POST") { res.statusCode = 405; return res.end(); }
  const ua = req.headers["user-agent"] || "";
  if (!process.env.REDIS_URL || /bot|crawl|spider|preview|headless|lighthouse|monitor|slurp/i.test(ua)) { res.statusCode = 204; return res.end(); }
  let b = req.body;
  if (typeof b === "string") { try { b = JSON.parse(b); } catch (_) { b = {}; } }
  b = b || {};
  const tab = /^[a-z:]{1,30}$/.test(b.t || "") ? b.t : "altres";
  const day = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" });
  const ip = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim();
  const h = crypto.createHash("sha256").update(ip + ua + day + (process.env.STATS_KEY || "")).digest("hex").slice(0, 16);
  let city = ""; try { city = decodeURIComponent(req.headers["x-vercel-ip-city"] || ""); } catch (_) {}
  const country = String(req.headers["x-vercel-ip-country"] || "").slice(0, 2) || "?";
  const dev = /iPad|Tablet/i.test(ua) ? "tauleta" : /Mobi|Android|iPhone/i.test(ua) ? "mòbil" : "ordinador";
  try {
    const c = await db(), p = "w:" + day + ":", m = c.multi();
    m.incr(p + "v").pfAdd(p + "u", h).hIncrBy(p + "tab", tab, 1);
    if (b.k === "load") {
      m.hIncrBy(p + "city", (city || "?").slice(0, 60) + ", " + country, 1).hIncrBy(p + "country", country, 1)
       .hIncrBy(p + "device", dev, 1).hIncrBy(p + "mode", b.s ? "app instal·lada" : "navegador", 1);
    }
    for (const k of ["v", "u", "tab", "city", "country", "device", "mode"]) m.expire(p + k, 400 * 86400);
    await m.exec();
  } catch (_) {}
  res.statusCode = 204; res.end();
};
