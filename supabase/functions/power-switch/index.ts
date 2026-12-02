// power-switch: the `/bot start` and `/bot status` commands. Runs on Supabase, NOT on the PC,
// so it can answer even when the PC is off.
//
// It belongs to a SECOND, tiny Discord application ("Twin Power") whose Interactions Endpoint URL
// points here. (The main bot can't use an endpoint URL: that would move all its buttons off the
// gateway.) Setup steps: PLAN.md, "Bot panel" section.
//
// How it decides:
//   * The PC bot writes bot_status.last_seen every 15 s (status_store.py).
//   * Seen in the last 60 s and not quit -> the program is running. `/bot start` sets
//     start_requested_at; the bot sees it within ~15 s and turns on.
//   * Otherwise -> "The PC is not on" (or the bot was quit / stopped), so it can't be started.
//
// It also runs the "visitor desk" (desk.ts, sql/12): live cards per site visitor in #twin-review,
// posted through the Twin Power bot, with buttons that work while the PC is off; and the live chat
// view (live.ts, sql/14): a thread per visitor in #twin-live, with Take over / Reply / Hand back, and the
// "Chat with Gui" requests (sql/19): a ping with Accept / Not now; the job scopes they send (jobs.ts, sql/23);
// and their feedback about the bot (feedback.ts, sql/26).
//
// Secrets (Supabase > Edge Functions > Secrets): DISCORD_PUBLIC_KEY, OWNER_DISCORD_ID, and for the
// visitor desk POWER_BOT_TOKEN (the Twin Power bot's token).
// SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are provided by Supabase automatically.
// Deploy with JWT verification OFF (Discord does not send a Supabase JWT); every request is
// verified with Discord's Ed25519 signature instead.

import nacl from "npm:tweetnacl@1.0.3";
import { createClient } from "npm:@supabase/supabase-js@2";
import { type Deps, drawCard, handleComponent, handleModal, withRetry } from "./desk.ts";
import { drawCall, drawLive, handleLiveComponent, handleLiveModal } from "./live.ts";
import { drawJob, handleJobComponent } from "./jobs.ts";
import { drawFeedback, handleFeedbackComponent } from "./feedback.ts";
import { drawAlert, siteCommand } from "./modes.ts";

const PUBLIC_KEY = Deno.env.get("DISCORD_PUBLIC_KEY") ?? "";
const OWNER_ID = Deno.env.get("OWNER_DISCORD_ID") ?? "";
const FRESH_SEC = 60;
const MAX_REQUEST_AGE_SEC = 300; // a signed request older than this is refused (no replays)
const EPHEMERAL = 64;
const POWER_BOT_TOKEN = Deno.env.get("POWER_BOT_TOKEN") ?? "";

const db = createClient(
  Deno.env.get("SUPABASE_URL") ?? "",
  Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "",
);

function hexToBytes(hex: string): Uint8Array {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function reply(content: string): Response {
  return json({ type: 4, data: { content, flags: EPHEMERAL, allowed_mentions: { parse: [] } } });
}

function when(iso: string | null): string {
  return iso ? `<t:${Math.floor(new Date(iso).getTime() / 1000)}:R>` : "never";
}

async function handle(sub: string): Promise<Response> {
  const { data: row, error } = await db.from("bot_status").select("*").eq("id", 1).maybeSingle();
  if (error) return reply(`❌ Couldn't read the bot's status (${error.message}). Did you run sql/07_bot_status.sql?`);

  const lastSeen: string | null = row?.last_seen ?? null;
  const ageSec = lastSeen ? (Date.now() - new Date(lastSeen).getTime()) / 1000 : Infinity;
  const state: string = row?.state ?? "quit";
  const running = ageSec < FRESH_SEC && state !== "quit";

  if (!running) {
    const why = state === "quit" && row?.note
      ? `The bot program was stopped on the PC (${row.note}), last seen ${when(lastSeen)}.`
      : `The PC is not on (or the bot program stopped). Last seen ${when(lastSeen)}.`;
    if (sub === "status") return reply(`🔌 ${why}`);
    return reply(`🔌 **The PC is not on, so I'm unable to start the bot.**\n${why}\nTurn the PC on and start the bot there (start_bot.bat).`);
  }

  if (sub === "status") {
    const word = { on: "on", sleep: "asleep", off: "turned off" }[state] ?? state;
    return reply(`🟢 The PC is on and the bot program is running. The bot is **${word}** (last seen ${when(lastSeen)}).`);
  }
  if (state === "on") return reply("🟢 The bot is already on.");

  const { error: werr } = await db.from("bot_status")
    .update({ start_requested_at: new Date().toISOString() }).eq("id", 1);
  if (werr) return reply(`❌ Couldn't ask the bot to start (${werr.message}).`);
  return reply("⏳ The PC is on. Turning the bot on: it will say **Bot is on** in #twin-console within about 15 seconds.");
}

// --- answering Discord within its 3 seconds ------------------------------------------------------
// Discord shows "interaction failed" if the answer takes longer than 3 seconds, which a cold start
// plus a few database calls can. So buttons and forms are acknowledged at once (type 6 / 5), the
// work runs afterwards (EdgeRuntime.waitUntil), and the result is delivered through the
// interaction's webhook: the card or header is updated, and a private confirmation is sent.
declare const EdgeRuntime: { waitUntil(p: Promise<unknown>): void } | undefined;

function later(task: () => Promise<void>): void {
  const run = task().catch((e) => console.error("deferred task failed", e));
  if (typeof EdgeRuntime !== "undefined") EdgeRuntime.waitUntil(run);
}

async function webhook(interaction: any, method: string, path: string, body: unknown): Promise<void> {
  const res = await fetch(`https://discord.com/api/v10/webhooks/${interaction.application_id}/${interaction.token}${path}`, {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (res.status >= 300) console.warn(`interaction webhook ${method} ${path}: ${res.status}`);
}

/** Deliver a handler's result after a deferred acknowledgement. */
async function deliver(interaction: any, result: any): Promise<void> {
  if (result?.type === 7) {
    await webhook(interaction, "PATCH", "/messages/@original", result.data);
    if (result.note) {
      await webhook(interaction, "POST", "", { content: result.note, flags: EPHEMERAL, allowed_mentions: { parse: [] } });
    }
  } else if (result?.data) {
    await webhook(interaction, "POST", "", { ...result.data, flags: EPHEMERAL });
  }
}

/** Run a button/form handler: forms open at once; everything else is acknowledged, then done. */
function respondLater(interaction: any, opensForm: boolean, run: () => Promise<any>): Promise<Response> | Response {
  if (opensForm) return run().then((r) => json(r)); // opening a form needs no database: fast
  later(async () => {
    try {
      await deliver(interaction, await run());
    } catch (e) {
      console.error("button failed", e);
      await webhook(interaction, "POST", "", { content: "❌ Something went wrong. Try again in a moment.", flags: EPHEMERAL });
    }
  });
  return json({ type: 6 });
}

// --- the visitor desk --------------------------------------------------------------------------
let config: { secret: string; channel_id: string; at: number } | null = null;

async function deskConfig() {
  if (config && Date.now() - config.at < 60_000) return config;
  const { data } = await db.from("desk_config").select("secret, channel_id").eq("id", 1).maybeSingle();
  config = data ? { secret: data.secret ?? "", channel_id: data.channel_id ?? "", at: Date.now() } : null;
  return config;
}

function sameText(a: string, b: string): boolean {
  if (!a || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function deskDeps(): Promise<Deps | null> {
  const c = await deskConfig();
  if (!c?.channel_id || !POWER_BOT_TOKEN) return null;
  return {
    ownerId: OWNER_ID,
    channelId: c.channel_id,
    rpc: async (name, params) => {
      const { data, error } = await db.rpc(name, params);
      if (error) throw new Error(`${name}: ${error.message}`);
      return data;
    },
    discord: (method, path, body) => withRetry(method, async () => {
      const res = await fetch(`https://discord.com/api/v10${path}`, {
        method,
        headers: { Authorization: `Bot ${POWER_BOT_TOKEN}`, "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const text = await res.text();
      let data: unknown = null;
      try { data = text ? JSON.parse(text) : null; } catch { data = text; }
      if (res.status >= 300 && res.status !== 404) console.warn(`Discord ${method} ${path}: ${res.status}`);
      return { status: res.status, data };
    }, (ms) => new Promise((r) => setTimeout(r, ms))),
  };
}

async function deskEvent(req: Request): Promise<Response> {
  const c = await deskConfig();
  if (!c || !sameText(c.secret, req.headers.get("x-desk-secret") ?? "")) {
    return new Response("forbidden", { status: 403 });
  }
  const deps = await deskDeps();
  if (!deps) return new Response("desk not set up (channel or POWER_BOT_TOKEN missing)", { status: 503 });
  try {
    const ev = await req.json();
    const work = ev?.desk === "live" ? drawLive(deps, ev)
      : ev?.desk === "call" ? drawCall(deps, ev)
      : ev?.desk === "alert" ? drawAlert(deps, ev)
      : ev?.desk === "job" ? drawJob(deps, ev)
      : ev?.desk === "feedback" ? drawFeedback(deps, ev)
      : drawCard(deps, ev);
    // The database stops waiting after 8 s; a retry may take longer, so the work goes on without it.
    if (typeof EdgeRuntime !== "undefined") EdgeRuntime.waitUntil(work.catch(() => {}));
    const outcome = await work;
    return new Response(outcome, { status: 200 });
  } catch (e) {
    console.error("desk event failed", e);
    return new Response("desk event failed", { status: 500 });
  }
}

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return new Response("Method not allowed", { status: 405 });
  // The database trigger (sql/12) calls with its shared secret instead of a Discord signature.
  if (req.headers.has("x-desk-secret")) return await deskEvent(req);
  const signature = req.headers.get("X-Signature-Ed25519") ?? "";
  const timestamp = req.headers.get("X-Signature-Timestamp") ?? "";
  const body = await req.text();

  let valid = false;
  try {
    valid = PUBLIC_KEY.length === 64 && signature.length === 128 && nacl.sign.detached.verify(
      new TextEncoder().encode(timestamp + body), hexToBytes(signature), hexToBytes(PUBLIC_KEY),
    );
  } catch {
    valid = false;
  }
  if (!valid) return new Response("invalid request signature", { status: 401 });
  // The signature covers the timestamp, so a captured request can't be re-dated, only replayed.
  // Refusing old ones makes a replay useless.
  const sentAt = Number(timestamp);
  if (!Number.isFinite(sentAt) || Math.abs(Date.now() / 1000 - sentAt) > MAX_REQUEST_AGE_SEC) {
    return new Response("stale request", { status: 401 });
  }

  const interaction = JSON.parse(body);
  if (interaction.type === 1) return json({ type: 1 }); // Discord's PING when the URL is saved

  if (interaction.type === 2 && interaction.data?.name === "bot") {
    const userId = interaction.member?.user?.id ?? interaction.user?.id;
    if (!OWNER_ID || userId !== OWNER_ID) return reply("Only the owner can use this.");
    const sub = interaction.data.options?.[0]?.name ?? "status";
    if (sub === "site") { // usage and the site's mode (sql/15)
      const deps = await deskDeps();
      if (!deps) return reply("The visitor desk isn't set up yet (see PLAN.md).");
      const mode = interaction.data.options?.[0]?.options?.find((o: any) => o.name === "mode")?.value ?? null;
      later(async () => {
        let text: string;
        try {
          text = await siteCommand(deps, mode);
        } catch (e) {
          console.error("/bot site failed", e);
          text = "❌ Couldn't read or change the site's mode. Did you run sql/15_site_modes.sql?";
        }
        await webhook(interaction, "PATCH", "/messages/@original", { content: text, allowed_mentions: { parse: [] } });
      });
      return json({ type: 5, data: { flags: EPHEMERAL } }); // "thinking…", privately
    }
    return await handle(sub === "start" ? "start" : "status");
  }
  // Take over / Reply / Hand back on a visitor's live chat (#twin-live), and the Reply form.
  const liveCustomId: string = interaction.data?.custom_id ?? "";
  if ((interaction.type === 3 && liveCustomId.startsWith("vl:")) || (interaction.type === 5 && liveCustomId.startsWith("vlm:"))) {
    const deps = await deskDeps();
    if (!deps) return reply("The visitor desk isn't set up yet (see PLAN.md).");
    const opensForm = interaction.type === 3 && liveCustomId.startsWith("vl:reply:");
    return await respondLater(interaction, opensForm, () =>
      interaction.type === 3 ? handleLiveComponent(deps, interaction) : handleLiveModal(deps, interaction));
  }
  // Interested / Not now / Delete on a job scope a visitor sent (sql/23).
  if (interaction.type === 3 && liveCustomId.startsWith("vj:")) {
    const deps = await deskDeps();
    if (!deps) return reply("The visitor desk isn't set up yet (see PLAN.md).");
    return await respondLater(interaction, false, () => handleJobComponent(deps, interaction));
  }
  // Done / Reopen / Delete on feedback about the bot a visitor sent (sql/26).
  if (interaction.type === 3 && liveCustomId.startsWith("vf:")) {
    const deps = await deskDeps();
    if (!deps) return reply("The visitor desk isn't set up yet (see PLAN.md).");
    return await respondLater(interaction, false, () => handleFeedbackComponent(deps, interaction));
  }
  // Buttons and the "Custom..." form on visitor desk cards.
  const customId: string = interaction.data?.custom_id ?? "";
  if ((interaction.type === 3 && customId.startsWith("vd:")) || (interaction.type === 5 && customId.startsWith("vdm:"))) {
    const deps = await deskDeps();
    if (!deps) return reply("The visitor desk isn't set up yet (see PLAN.md).");
    const opensForm = interaction.type === 3 && customId.startsWith("vd:cus:");
    return await respondLater(interaction, opensForm, () =>
      interaction.type === 3 ? handleComponent(deps, interaction) : handleModal(deps, interaction));
  }
  return reply("Unknown command.");
});
