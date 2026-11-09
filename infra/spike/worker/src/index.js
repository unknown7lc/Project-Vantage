// WP-01 spike: pings the hello service on a cron and records each result as KV
// key metadata (no per-record reads, so the free 50-subrequest limit is safe).
// GET /report?token=...&date=YYYY-MM-DD summarises fire rate and latency.

const minuteKey = (ms) => "p:" + new Date(ms).toISOString().slice(0, 16);

async function hit(url) {
  const t0 = Date.now();
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(30000) });
    return { status: r.status, ms: Date.now() - t0 };
  } catch (e) {
    return { status: 0, ms: Date.now() - t0 };
  }
}

async function ping(env, scheduledTime) {
  const t0 = Date.now();
  const seen = [];
  let res;
  for (let i = 0; i < 6; i++) {
    res = await hit(env.TARGET_URL + "/health");
    seen.push(res.status);
    if (res.status === 200) break;
    await new Promise((r) => setTimeout(r, 15000));
  }
  await env.PINGS.put(minuteKey(scheduledTime), "", {
    metadata: { s: res.status, ms: Date.now() - t0, a: seen.length, l: seen.join(",") },
    expirationTtl: 7 * 86400,
  });
}

async function report(env, prefix) {
  const rows = [];
  let cursor;
  do {
    const page = await env.PINGS.list({ prefix, cursor });
    rows.push(...page.keys);
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  if (!rows.length) return { count: 0 };
  const ok = rows.filter((k) => k.metadata?.s === 200);
  const lat = ok.map((k) => k.metadata.ms).sort((a, b) => a - b);
  const q = (p) => lat[Math.min(lat.length - 1, Math.floor(p * lat.length))] ?? null;
  const first = Date.parse(rows[0].name.slice(2) + ":00Z");
  const last = Date.parse(rows[rows.length - 1].name.slice(2) + ":00Z");
  const expected = Math.round((last - first) / 60000) + 1;
  return {
    first: rows[0].name, last: rows[rows.length - 1].name,
    expected_minutes: expected, recorded: rows.length,
    fire_rate_pct: +((rows.length / expected) * 100).toFixed(1),
    ok: ok.length, failed: rows.length - ok.length,
    retried: rows.filter((k) => k.metadata?.a > 1).length,
    latency_ms: { p50: q(0.5), p95: q(0.95), max: lat[lat.length - 1] ?? null },
  };
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(ping(env, event.scheduledTime));
  },
  async fetch(req, env) {
    const u = new URL(req.url);
    if (u.pathname !== "/report" || u.searchParams.get("token") !== env.REPORT_TOKEN) {
      return new Response("not found", { status: 404 });
    }
    const d = u.searchParams.get("date");
    const body = await report(env, d ? "p:" + d : "p:");
    return new Response(JSON.stringify(body, null, 2), {
      headers: { "content-type": "application/json" },
    });
  },
};