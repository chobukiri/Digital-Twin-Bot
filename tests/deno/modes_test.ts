// Tests for usage warnings and /bot site (supabase/functions/power-switch/modes.ts).
// Run:  npx --yes deno@2 test tests/deno/
import type { Deps } from "../../supabase/functions/power-switch/desk.ts";
import { drawAlert, siteCommand, type Summary, summaryText } from "../../supabase/functions/power-switch/modes.ts";

function assert(cond: unknown, msg = "assertion failed"): asserts cond {
  if (!cond) throw new Error(msg);
}
function eq(a: unknown, b: unknown) {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`);
}

const OWNER = "111111";
const SUMMARY: Summary = {
  mode: "normal", set_by: "owner", until: null, reason: null, today_used: 160, today_cap: 200,
  month_used: 900, month_budget: 3000, per_visitor: 20, visitors_today: 7, open_requests: 1,
};

function world() {
  const alerts: Record<number, string | null> = { 1: "⚠️ **20% of today's chat cap is left**" };
  const calls: { method: string; path: string; body?: any }[] = [];
  const rpcs: unknown[] = [];
  let summary = { ...SUMMARY };
  const deps: Deps = {
    ownerId: OWNER, channelId: "333",
    rpc: async (name, p: any) => {
      rpcs.push([name, p]);
      if (name === "desk_alert_claim") { const t = alerts[p.p_id] ?? null; alerts[p.p_id] = null; return t; }
      if (name === "desk_alert_posted") return null;
      if (name === "desk_usage_summary") return summary;
      if (name === "desk_set_mode") { summary = { ...summary, mode: p.p_mode }; return summary; }
      throw new Error(`unexpected rpc ${name}`);
    },
    discord: async (method, path, body) => {
      calls.push({ method, path, body });
      return { status: 200, data: { id: "42" } };
    },
  };
  return { deps, calls, rpcs };
}

Deno.test("a warning is posted once, mentioning only the owner", async () => {
  const w = world();
  eq(await drawAlert(w.deps, { id: 1 }), "posted");
  eq(await drawAlert(w.deps, { id: 1 }), "already posted");
  eq(w.calls.length, 1);
  assert(w.calls[0].body.content.startsWith(`<@${OWNER}> ⚠️`));
  eq(w.calls[0].body.allowed_mentions, { users: [OWNER] });
  eq(w.calls[0].path, "/channels/333/messages");
});

Deno.test("bad alert events are refused", async () => {
  const w = world();
  eq(await drawAlert(w.deps, { id: "x" }), "bad alert");
  eq(w.calls.length, 0);
});

Deno.test("/bot site shows usage; with a mode it switches", async () => {
  const w = world();
  const look = await siteCommand(w.deps, null);
  assert(look.includes("Today: **160** of 200 messages (80%)") && look.includes("🟢 **Normal**"));
  const low = await siteCommand(w.deps, "low");
  assert(low.startsWith("✅ Switched.") && low.includes("🔋 **Low usage**"));
  eq(w.rpcs.filter((r: any) => r[0] === "desk_set_mode").length, 1);
  eq(await siteCommand(w.deps, "turbo"), "Unknown mode. Use normal, low or off.");
});

Deno.test("an automatic mode says why and until when", () => {
  const text = summaryText({ ...SUMMARY, mode: "low", set_by: "auto", reason: "Gemini is out of quota",
    until: "2026-11-29T09:00:00Z" });
  assert(text.includes("Switched by itself because Gemini is out of quota") && text.includes("<t:"));
});
