// Pàgina d'enllaç d'un jugador: dona la previsualització (títol, descripció i caràtula amb foto) als xats i xarxes,
// i porta qui hi entra directament a la fitxa del jugador de la web. No desa res.
export const config = { runtime: "edge" };

const POS = { G: "Porter", D: "Defensa", M: "Migcampista", F: "Davanter" };
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export default async function handler(req) {
  const u = new URL(req.url);
  const n = (u.searchParams.get("n") || "").replace(/\D/g, "").slice(0, 3);
  const base = u.origin;
  let title = "FC Barcelona · Primer equip";
  let desc = "Plantilla, partits, classificació i estadístiques del primer equip.";
  if (n) {
    try {
      const r = await fetch("https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/teams/83/roster");
      const j = await r.json();
      const a = (j.athletes || []).find((x) => String(x.jersey) === n);
      if (a) {
        const st = {};
        (a.statistics?.splits?.categories || []).forEach((c) => c.stats.forEach((s) => (st[s.name] = Number(s.value))));
        title = `${a.displayName} · #${n} · FC Barcelona`;
        const bits = [POS[a.position?.abbreviation] || "", a.age ? `${a.age} anys` : ""].filter(Boolean);
        if (st.appearances != null) bits.push(`LaLiga: ${st.totalGoals ?? 0} gols, ${st.goalAssists ?? 0} ass., ${st.appearances} PJ`);
        desc = bits.join(" · ");
      }
    } catch (_) {}
  }
  const dest = `${base}/#jugador=${n}`;
  const img = n ? `${base}/fotos/og/${n}.jpg` : `${base}/og-image.png`;
  const html = `<!doctype html><html lang="ca"><head><meta charset="utf-8"><title>${esc(title)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta property="og:type" content="website"><meta property="og:title" content="${esc(title)}"><meta property="og:description" content="${esc(desc)}">
<meta property="og:image" content="${esc(img)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta property="og:url" content="${esc(u.href)}"><meta name="twitter:card" content="summary_large_image">
<meta http-equiv="refresh" content="0;url=${esc(dest)}"><script>location.replace(${JSON.stringify(dest)})</script></head>
<body><a href="${esc(dest)}">${esc(title)}</a></body></html>`;
  return new Response(html, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "public, s-maxage=3600, stale-while-revalidate=86400" } });
}
