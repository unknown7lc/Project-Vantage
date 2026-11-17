// WP-12: Project Vantage scheduler. Once a minute (Mon-Fri 08:55-16:00 IST) it POSTs a signed
// request to the bot's /api/v1/tick. The bot decides everything (calendar, window, halt); the
// HOLIDAYS list here only avoids waking Railway on days the exchange is closed.

const IST_OFFSET_MS = 330 * 60 * 1000;
const RETRY_STATUSES = new Set([0, 429, 502, 503, 504]); // no answer from the bot itself
const MAX_ATTEMPTS = 3;
const RETRY_DELAY_MS = 5000;
const ATTEMPT_TIMEOUT_MS = 20000;
const SETTLE_MS = 40000; // Upstox publishes a 1-minute bar 17-32 s after its minute closes (measured 16 Nov)
const MINUTE_MS = 60000;

const istDate = (ms) => new Date(ms + IST_OFFSET_MS).toISOString().slice(0, 10);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function isHoliday(env, ms) {
  const days = (env.HOLIDAYS || "").split(",").map((d) => d.trim()).filter(Boolean);
  return days.includes(istDate(ms));
}

// Hex HMAC-SHA256 of "<timestamp>.<body>"; must match bot/app/tick_auth.py.
async function sign(secret, timestamp, body) {
  const key = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]
  );
  const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(`${timestamp}.${body}`));
  return [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// First wall-clock instant at or after `ms` that is SETTLE_MS past a minute boundary (hh:mm:40).
// Cloudflare fires these crons at about :48 past the minute (17 Nov: scheduledTime 06:44:47.689Z),
// so waiting 40 s from the scheduled time landed at about :28, inside Upstox's 17-32 s publishing range.
function settleTime(ms) {
  const t = Math.floor(ms / MINUTE_MS) * MINUTE_MS + SETTLE_MS;
  return t < ms ? t + MINUTE_MS : t;
}

async function post(env, scheduledTime) {
  const body = JSON.stringify({ scheduled_for: new Date(scheduledTime).toISOString() });
  const timestamp = Math.floor(Date.now() / 1000); // fresh on every attempt
  const signature = await sign(env.TICK_HMAC_SECRET, timestamp, body);
  const t0 = Date.now();
  try {
    const res = await fetch(env.TARGET_URL + "/api/v1/tick", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-tick-timestamp": String(timestamp),
        "x-tick-signature": signature,
      },
      body,
      signal: AbortSignal.timeout(ATTEMPT_TIMEOUT_MS),
    });
    return { status: res.status, ms: Date.now() - t0, text: (await res.text()).slice(0, 300) };
  } catch (e) {
    return { status: 0, ms: Date.now() - t0, text: String(e).slice(0, 300) };
  }
}

async function tick(env, scheduledTime) {
  const scheduled = new Date(scheduledTime).toISOString();
  if (isHoliday(env, scheduledTime)) {
    console.log(JSON.stringify({ event: "skip_holiday", scheduled }));
    return;
  }
  if (!env.TICK_HMAC_SECRET || !env.TARGET_URL) {
    console.error(JSON.stringify({ event: "misconfigured", scheduled }));
    return;
  }
  // Settle delay: wait until the next hh:mm:40 on the wall clock (see settleTime) so the bar that
  // just closed is published before the bot asks for it, whatever phase the cron has. A late
  // start waits less. This is wall time (a timer), not CPU time, so it costs nothing on Workers Free.
  const waitedMs = Math.max(settleTime(scheduledTime) - Date.now(), 0);
  if (waitedMs > 0) await sleep(waitedMs);
  let last;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    last = await post(env, scheduledTime);
    const done = !RETRY_STATUSES.has(last.status);
    const level = last.status === 200 ? "log" : "error";
    console[level](JSON.stringify({ event: done ? "tick" : "tick_retry", scheduled, attempt, waited_ms: waitedMs, ...last }));
    if (done) return;
    if (attempt < MAX_ATTEMPTS) await sleep(RETRY_DELAY_MS);
  }
  console.error(JSON.stringify({ event: "tick_gave_up", scheduled, waited_ms: waitedMs, ...last }));
}

export default {
  async scheduled(event, env) {
    // Await the tick: the invocation must stay alive through the settle wait (cron wall limit
    // is 15 min); ctx.waitUntil would only extend it by about 30 s after the handler returns.
    await tick(env, event.scheduledTime);
  },
  async fetch() {
    return new Response("not found", { status: 404 }); // no public surface
  },
};