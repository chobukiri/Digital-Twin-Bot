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
// Secrets (Supabase > Edge Functions > Secrets): DISCORD_PUBLIC_KEY, OWNER_DISCORD_ID.
// SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are provided by Supabase automatically.
// Deploy with JWT verification OFF (Discord does not send a Supabase JWT); every request is
// verified with Discord's Ed25519 signature instead.

import nacl from "npm:tweetnacl@1.0.3";
import { createClient } from "npm:@supabase/supabase-js@2";

const PUBLIC_KEY = Deno.env.get("DISCORD_PUBLIC_KEY") ?? "";
const OWNER_ID = Deno.env.get("OWNER_DISCORD_ID") ?? "";
const FRESH_SEC = 60;
const MAX_REQUEST_AGE_SEC = 300; // a signed request older than this is refused (no replays)
const EPHEMERAL = 64;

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

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return new Response("Method not allowed", { status: 405 });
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
    return await handle(sub === "start" ? "start" : "status");
  }
  return reply("Unknown command.");
});
