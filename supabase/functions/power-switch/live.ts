// live.ts: visitors' chats, live, in #twin-live (sql/14). Runs inside power-switch, on Supabase.
//
//   * Each visitor gets a HEADER message in #twin-live ("Visitor 3 · live chat") with a thread on it.
//     The thread's id is the header's id. The header shows whether the owner has taken over, and
//     carries the buttons: Take over / Reply... / Hand back.
//   * A database trigger calls drawLive() for every new chat line; it posts the visitor's unposted
//     lines into the thread in order (live_claim lets only one call post at a time).
//   * Buttons and the Reply form come back here: handleLiveComponent() / handleLiveModal().
//
// The visitor's words are untrusted (M2.2): shown inert in a code block; nothing here may ping.
import { type Deps, inert } from "./desk.ts";

export type LiveInfo = {
  session_id: string;
  day: string;
  visitor_no: number | null;
  thread_id: string | null;
  taken_over: boolean;
  is_today: boolean;
  live_channel_id: string | null;
};
type Line = { id: number; role: "visitor" | "bot" | "owner" | "system"; text: string };

const LIVE_NO_PINGS = { parse: [] as string[] };
const LIVE_SESSION_RE = /^[A-Za-z0-9-]{8,64}$/;
const LIVE_DAY_RE = /^\d{4}-\d{2}-\d{2}$/;

export function liveId(action: string, info: Pick<LiveInfo, "session_id" | "day">): string {
  return `vl:${action}:${info.session_id}:${info.day}`;
}

export function parseLiveId(id: string): { prefix: string; action: string; session: string; day: string } | null {
  const parts = String(id ?? "").split(":");
  if (parts.length !== 4 || (parts[0] !== "vl" && parts[0] !== "vlm")) return null;
  const [prefix, action, session, day] = parts;
  if (!LIVE_SESSION_RE.test(session) || !LIVE_DAY_RE.test(day)) return null;
  return { prefix, action, session, day };
}

export function headerContent(info: LiveInfo): string {
  const who = `👀 **Visitor ${info.visitor_no ?? "?"}** · live chat · ${info.day}`;
  if (!info.is_today) return `${who}\n⌛ This day is over.`;
  return info.taken_over
    ? `${who}\n🙋 **You have taken over.** The bot isn't answering; your replies go to the visitor. ` +
      "It hands back by itself after 10 quiet minutes."
    : `${who}\n🤖 The bot is answering. Press **Take over** to answer yourself.`;
}

export function headerComponents(info: LiveInfo): unknown[] {
  if (!info.is_today) return [];
  const b = (label: string, action: string, style: number) =>
    ({ type: 2, style, label, custom_id: liveId(action, info) });
  const row = info.taken_over
    ? [b("Reply…", "reply", 1), b("Hand back to the bot", "back", 2)]
    : [b("Take over", "take", 3), b("Reply…", "reply", 1)];
  return [{ type: 1, components: row }];
}

export function lineContent(line: Line): string {
  const text = String(line.text ?? "");
  if (line.role === "visitor") return "🧑 **Visitor:**\n```text\n" + inert(text, 500) + "\n```";
  if (line.role === "bot") return ("🤖 **Bot:** " + text).slice(0, 2000);
  if (line.role === "owner") return ("🙋 **You:** " + text).slice(0, 2000);
  return "ℹ️ " + text.slice(0, 500);
}

export function replyModal(info: Pick<LiveInfo, "session_id" | "day">) {
  return {
    type: 9,
    data: {
      custom_id: liveId("send", info).replace(/^vl:/, "vlm:"),
      title: "Reply to the visitor",
      components: [{
        type: 1,
        components: [{
          type: 4, custom_id: "message", style: 2, min_length: 1, max_length: 1500, required: true,
          label: "Your reply (the visitor sees it as Gui)", placeholder: "Hi! Gui here…",
        }],
      }],
    },
  };
}

function liveEphemeral(content: string) {
  return { type: 4, data: { content, flags: 64, allowed_mentions: LIVE_NO_PINGS } };
}

async function info(deps: Deps, session: string, day: string): Promise<LiveInfo | null> {
  return (await deps.rpc("live_info", { p_session: session, p_day: day })) as LiveInfo | null;
}

function threadReady(id: string | null): boolean {
  return !!id && !id.startsWith("making:");
}

/** Make sure the visitor has a header + thread. Returns the thread id, or null. */
async function ensureThread(deps: Deps, li: LiveInfo): Promise<string | null> {
  if (threadReady(li.thread_id)) return li.thread_id;
  const claimed = await deps.rpc("live_claim_thread", { p_session: li.session_id, p_day: li.day });
  if (!claimed) { // another call is making it: wait for it
    for (let i = 0; i < 4; i++) {
      await (deps.sleep ?? ((ms: number) => new Promise((r) => setTimeout(r, ms))))(1500);
      const again = await info(deps, li.session_id, li.day);
      if (again && threadReady(again.thread_id)) return again.thread_id;
    }
    return null;
  }
  const header = await deps.discord("POST", `/channels/${li.live_channel_id}/messages`, {
    content: headerContent(li), components: headerComponents(li), allowed_mentions: LIVE_NO_PINGS,
  });
  if (header.status >= 300) {
    await deps.rpc("live_set_thread", { p_session: li.session_id, p_day: li.day, p_thread: "" });
    return null;
  }
  const thread = await deps.discord("POST", `/channels/${li.live_channel_id}/messages/${header.data.id}/threads`, {
    name: `Visitor ${li.visitor_no ?? "?"} · ${li.day}`, auto_archive_duration: 1440,
  });
  if (thread.status >= 300) {
    await deps.rpc("live_set_thread", { p_session: li.session_id, p_day: li.day, p_thread: "" });
    return null;
  }
  await deps.rpc("live_set_thread", { p_session: li.session_id, p_day: li.day, p_thread: header.data.id });
  return header.data.id;
}

/** A trigger event: redraw the header and post the visitor's new lines into their thread. */
export async function drawLive(deps: Deps, ev: { session_id?: string | null; day: string }): Promise<string> {
  const session = String(ev.session_id ?? "");
  if (!LIVE_SESSION_RE.test(session) || !LIVE_DAY_RE.test(String(ev.day))) return "bad event";
  const li = await info(deps, session, ev.day);
  if (!li || !li.live_channel_id) return "no live channel";
  const thread = await ensureThread(deps, li);
  if (!thread) return "no thread";
  const fresh = (await info(deps, session, ev.day)) ?? li; // the takeover state may have changed
  await deps.discord("PATCH", `/channels/${li.live_channel_id}/messages/${thread}`, {
    content: headerContent(fresh), components: headerComponents(fresh), allowed_mentions: LIVE_NO_PINGS,
  });
  let posted = 0;
  for (let round = 0; round < 5; round++) {
    const lines = (await deps.rpc("live_claim", { p_session: session, p_day: ev.day })) as Line[] | null;
    if (!lines || !lines.length) break;
    for (const line of lines) {
      const sent = await deps.discord("POST", `/channels/${thread}/messages`, {
        content: lineContent(line), allowed_mentions: LIVE_NO_PINGS,
      });
      await deps.rpc("live_posted", { p_ids: [line.id], p_message: sent.status < 300 ? sent.data.id : "failed" });
      posted++;
    }
  }
  return `posted ${posted}`;
}

function liveUser(interaction: any): string {
  return interaction?.member?.user?.id ?? interaction?.user?.id ?? "";
}

async function redrawResponse(deps: Deps, session: string, day: string, note: string) {
  const li = await info(deps, session, day);
  if (!li) return liveEphemeral("That chat no longer exists.");
  return { type: 7, data: { content: headerContent(li), components: headerComponents(li), allowed_mentions: LIVE_NO_PINGS }, note };
}

/** Take over / Reply... / Hand back on a header (interaction type 3). */
export async function handleLiveComponent(deps: Deps, interaction: any) {
  if (!deps.ownerId || liveUser(interaction) !== deps.ownerId) return liveEphemeral("Only the owner can use these buttons.");
  const p = parseLiveId(interaction?.data?.custom_id);
  if (!p || p.prefix !== "vl") return liveEphemeral("This button is from an older version.");
  if (p.action === "reply") return replyModal({ session_id: p.session, day: p.day });
  if (p.action !== "take" && p.action !== "back") return liveEphemeral("Unknown choice.");
  const result = await deps.rpc("live_owner", { p_session: p.session, p_day: p.day, p_action: p.action, p_text: null });
  if (result === "expired") return liveEphemeral("⌛ That day is over.");
  if (result !== "ok") return liveEphemeral("That didn't work. Try again.");
  return await redrawResponse(deps, p.session, p.day, p.action === "take"
    ? "✅ You've taken over: the bot stops answering this visitor. Use Reply… to write to them."
    : "✅ Handed back: the bot answers this visitor again.");
}

/** The Reply form (interaction type 5): send the owner's message to the visitor. */
export async function handleLiveModal(deps: Deps, interaction: any) {
  if (!deps.ownerId || liveUser(interaction) !== deps.ownerId) return liveEphemeral("Only the owner can use this.");
  const p = parseLiveId(interaction?.data?.custom_id);
  if (!p || p.prefix !== "vlm" || p.action !== "send") return liveEphemeral("This form is from an older version.");
  let text = "";
  for (const row of interaction?.data?.components ?? []) {
    for (const input of row?.components ?? (row?.component ? [row.component] : [])) {
      if (input?.custom_id === "message") text = String(input.value ?? "");
    }
  }
  if (!text.trim()) return liveEphemeral("The reply was empty.");
  const result = await deps.rpc("live_owner", { p_session: p.session, p_day: p.day, p_action: "reply", p_text: text.trim() });
  if (result === "expired") return liveEphemeral("⌛ That day is over, so the visitor can't get it.");
  if (result !== "ok") return liveEphemeral("That didn't work. Try again.");
  return await redrawResponse(deps, p.session, p.day, "✅ Sent. The visitor sees it on the site within a few seconds.");
}
