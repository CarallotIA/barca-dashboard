// Dades del panell privat de visites: només responen amb la clau STATS_KEY.
const crypto = require("crypto");
const { createClient } = require("redis");
let cli;
async function db() {
  if (!cli) { cli = createClient({ url: process.env.REDIS_URL }); cli.on("error", () => {}); await cli.connect(); }
  return cli;
}
const num = o => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, +v]));
module.exports = async (req, res) => {
  res.setHeader("cache-control", "no-store");
  const key = process.env.STATS_KEY || "", got = String(req.headers["x-key"] || "");
  const a = Buffer.from(crypto.createHash("sha256").update(got).digest("hex")), z = Buffer.from(crypto.createHash("sha256").update(key).digest("hex"));
  if (!key || !crypto.timingSafeEqual(a, z)) { res.statusCode = 401; return res.end("Clau incorrecta"); }
  const n = Math.min(90, Math.max(1, +new URL(req.url, "http://x").searchParams.get("d") || 30));
  const c = await db(), out = [];
  for (let i = n - 1; i >= 0; i--) {
    const d = new Date(Date.now() - i * 864e5).toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" }), p = "w:" + d + ":";
    const [v, u, tab, city, country, device, mode] = await Promise.all([c.get(p + "v"), c.pfCount(p + "u"), c.hGetAll(p + "tab"), c.hGetAll(p + "city"), c.hGetAll(p + "country"), c.hGetAll(p + "device"), c.hGetAll(p + "mode")]);
    out.push({ d, v: +v || 0, u, tab: num(tab), city: num(city), country: num(country), device: num(device), mode: num(mode) });
  }
  res.setHeader("content-type", "application/json"); res.end(JSON.stringify(out));
};
