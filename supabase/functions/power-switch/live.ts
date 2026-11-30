// live.ts: visitors' chats, live, in #twin-live (sql/14). Runs inside power-switch, on Supabase.
//
//   * Each visitor gets a HEADER message in #twin-live ("Visitor 3 · live chat") with a thread on it.
//     The thread's id is the header's id. The header shows whether the owner has taken over, and
//     carries the buttons: Take over / Reply... / Hand back.
//   * A database trigger calls drawLive() for every new chat line; it posts the visitor's unposted
//     lines into the thread in order (live_claim lets only one call post at a time).
//   * Buttons and the Reply form come back here: handleLiveComponent() / handleLiveModal().
//   * A chat that went quiet (10 minutes by default, sql/17) or whose tab closed ENDS: the header says so,
//     everything stays saved, and "Delete chat…" (asked twice) removes the lines, thread and header.
//
//   * "Chat with Gui" (sql/19): while the owner is online a visitor can ask to chat. drawCall() posts one
//     message in #twin-live that pings the OWNER, with Accept (= Take over) / Not now buttons.
//
// The visitor's words are untrusted (M2.2): shown inert in a code block; nothing here may ping
// anyone except the owner's own ping on a "Chat with Gui" request.
import { type Deps, inert, inertBlock, whoLabel } from "./desk.ts";

export type LiveInfo = {
  session_id: string;
  day: string;
  visitor_no: number | null;
  thread_id: string | null;
  taken_over: boolean;
  is_today: boolean;
  live_channel_id: string | null;
  name?: string | null; // typed by the visitor (sql/22)
  company?: string | null;
  visits?: number;
  ended?: boolean;
  idle_minutes?: number; // quiet minutes that end a takeover and the chat (sql/17; 10 by default)
};
type Line = { id: number; role: "visitor" | "bot" | "owner" | "system" | "note"; text: string };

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
  const back = (info.visits ?? 1) > 1 ? ` · 🔁 visit ${info.visits}` : "";
  const who = `👀 **${whoLabel(info)}** · live chat · ${info.day}${back}`;
  if (!info.is_today) return `${who}\n📁 This day is over. The chat stays saved below until you delete it.`;
  if (info.ended) {
    return `${who}\n📁 **Chat ended.** Everything is saved below; nothing is deleted unless you press ` +
      "**Delete chat…**. If the visitor writes again today, the chat opens again.";
  }
  return info.taken_over
    ? `${who}\n🙋 **You have taken over.** The bot isn't answering; type in the thread (PC bot on) or use ` +
      `**Reply…**. It hands back by itself after ${info.idle_minutes ?? 10} quiet minutes.`
    : `${who}\n🤖 The bot is answering. Press **Take over** to answer yourself.`;
}

export function headerComponents(info: LiveInfo): unknown[] {
  const b = (label: string, action: string, style: number) =>
    ({ type: 2, style, label, custom_id: liveId(action, info) });
  const del = b("Delete chat…", "del", 4);
  if (!info.is_today) return [{ type: 1, components: [del] }];
  const row = info.ended ? [b("Reply…", "reply", 1)]
    : info.taken_over ? [b("Reply…", "reply", 1), b("Hand back to the bot", "back", 2)]
    : [b("Take over", "take", 3), b("Reply…", "reply", 1)];
  return [{ type: 1, components: [...row, del] }];
}

/** The private "are you sure?" for Delete chat. */
export function deleteConfirm(info: Pick<LiveInfo, "session_id" | "day">) {
  return {
    type: 4,
    data: {
      content: "🗑️ **Delete this chat?** Its messages are removed from the database, and its thread and header " +
        "from Discord. This can't be undone. (The visitor's message count stays.)",
      flags: 64,
      allowed_mentions: LIVE_NO_PINGS,
      components: [{
        type: 1,
        components: [
          { type: 2, style: 4, label: "Yes, delete this chat", custom_id: liveId("delok", info) },
          { type: 2, style: 2, label: "Keep it", custom_id: liveId("keep", info) },
        ],
      }],
    },
  };
}

export function lineContent(line: Line): string {
  const text = String(line.text ?? "");
  if (line.role === "visitor") return "🧑 **Visitor:**\n```text\n" + inertBlock(text, 1900) + "\n```";
  if (line.role === "bot") return ("🤖 **Bot:** " + text).slice(0, 2000);
  if (line.role === "owner") return ("🙋 **You:** " + text).slice(0, 2000);
  if (line.role === "note") return "🗒️ " + text.slice(0, 500); // the owner's eyes only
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

function threadName(li: LiveInfo): string {
  return `${whoLabel(li)} · ${li.day}`.slice(0, 100);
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
    name: threadName(li), auto_archive_duration: 1440,
  });
  if (thread.status >= 300) {
    await deps.rpc("live_set_thread", { p_session: li.session_id, p_day: li.day, p_thread: "" });
    return null;
  }
  await deps.rpc("live_set_thread", { p_session: li.session_id, p_day: li.day, p_thread: header.data.id });
  return header.data.id;
}

/** A trigger event: redraw the header and post the visitor's new lines into their thread. */
export async function drawLive(
  deps: Deps, ev: { session_id?: string | null; day: string; rename?: boolean },
): Promise<string> {
  const session = String(ev.session_id ?? "");
  if (!LIVE_SESSION_RE.test(session) || !LIVE_DAY_RE.test(String(ev.day))) return "bad event";
  const li = await info(deps, session, ev.day);
  if (!li || !li.live_channel_id) return "no live channel";
  // A header + thread is only ever made for a line to post. A state change alone (ended, takeover,
  // or the chat just being deleted) must never create one: that left an empty "Visitor 3" thread.
  let pending: Line[] | null = null;
  if (!threadReady(li.thread_id)) {
    pending = (await deps.rpc("live_claim", { p_session: session, p_day: ev.day })) as Line[] | null;
    if (!pending || !pending.length) return "nothing to post";
  }
  const thread = await ensureThread(deps, li);
  if (!thread) return "no thread"; // claimed lines are picked up again after 60 s
  const fresh = (await info(deps, session, ev.day)) ?? li; // the takeover state may have changed
  await deps.discord("PATCH", `/channels/${li.live_channel_id}/messages/${thread}`, {
    content: headerContent(fresh), components: headerComponents(fresh), allowed_mentions: LIVE_NO_PINGS,
  });
  if (ev.rename) await deps.discord("PATCH", `/channels/${thread}`, { name: threadName(fresh) }); // they typed a name
  let posted = 0;
  for (let round = 0; round < 5; round++) {
    const lines = pending ?? (await deps.rpc("live_claim", { p_session: session, p_day: ev.day })) as Line[] | null;
    pending = null;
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

// --- "Chat with Gui" (sql/19) ----------------------------------------------------------------------
export type CallInfo = {
  session_id: string;
  day: string;
  visitor_no: number | null;
  name?: string | null;
  company?: string | null;
  last_question: string | null;
  call_state: "pending" | "accepted" | "declined" | null;
  is_today: boolean;
  live_channel_id: string | null;
};

export function callContent(info: Pick<CallInfo, "visitor_no" | "last_question" | "name" | "company">, ownerId: string): string {
  const ping = ownerId ? `<@${ownerId}> ` : "";
  const fence = "`".repeat(3);
  const lines = [`${ping}📞 **${whoLabel(info)} wants to chat with you.**`];
  if (info.last_question) {
    lines.push("Their latest question:", `${fence}text`, inert(info.last_question, 300), fence);
  }
  lines.push("**Accept** takes over their chat (the bot stops answering them). " +
    "**Not now** tells them you can't chat right now.");
  return lines.join("\n");
}

export function callComponents(info: Pick<CallInfo, "session_id" | "day">): unknown[] {
  return [{
    type: 1,
    components: [
      { type: 2, style: 3, label: "Accept", custom_id: liveId("accept", info) },
      { type: 2, style: 2, label: "Not now", custom_id: liveId("decline", info) },
    ],
  }];
}

/** A trigger event: a visitor pressed "Chat with Gui". Post the ping with Accept / Not now. */
export async function drawCall(deps: Deps, ev: { session_id?: string | null; day: string }): Promise<string> {
  const session = String(ev.session_id ?? "");
  if (!LIVE_SESSION_RE.test(session) || !LIVE_DAY_RE.test(String(ev.day))) return "bad event";
  const ci = (await deps.rpc("call_info", { p_session: session, p_day: ev.day })) as CallInfo | null;
  if (!ci || !ci.live_channel_id) return "no live channel";
  if (ci.call_state !== "pending" || !ci.is_today) return "nothing to ask";
  const sent = await deps.discord("POST", `/channels/${ci.live_channel_id}/messages`, {
    content: callContent(ci, deps.ownerId), components: callComponents(ci),
    // Only the owner can be pinged, and only here.
    allowed_mentions: deps.ownerId ? { parse: [] as string[], users: [deps.ownerId] } : LIVE_NO_PINGS,
  });
  return sent.status < 300 ? "pinged" : "ping failed";
}

async function answerCall(deps: Deps, session: string, day: string, action: "accept" | "decline") {
  const result = await deps.rpc("call_answer", { p_session: session, p_day: day, p_action: action });
  const ci = (await deps.rpc("call_info", { p_session: session, p_day: day })) as CallInfo | null;
  const who = whoLabel(ci ?? {});
  const done = (content: string) => ({ type: 7, data: { content, components: [], allowed_mentions: LIVE_NO_PINGS } });
  if (result === "expired") return done("⌛ That day is over, so nothing changed.");
  if (result === "already") return done(`ℹ️ ${who}'s request was already answered.`);
  if (result !== "ok") return liveEphemeral("That didn't work. Try again.");
  return action === "accept"
    ? done(`🙋 **You accepted ${who}'s request.** The bot stopped answering them. Reply in their thread in this channel ` +
      "(type there with the PC bot on, or press **Reply…** on their header).")
    : done(`👍 **Not now.** ${who} was told you can't chat right now, and the assistant keeps helping.`);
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
  if (p.action === "del") return deleteConfirm({ session_id: p.session, day: p.day });
  if (p.action === "keep") {
    return { type: 7, data: { content: "👍 Kept. Nothing was deleted.", components: [], allowed_mentions: LIVE_NO_PINGS } };
  }
  if (p.action === "delok") return await deleteChat(deps, p.session, p.day);
  if (p.action === "accept" || p.action === "decline") return await answerCall(deps, p.session, p.day, p.action);
  if (p.action !== "take" && p.action !== "back") return liveEphemeral("Unknown choice.");
  const result = await deps.rpc("live_owner", { p_session: p.session, p_day: p.day, p_action: p.action, p_text: null });
  if (result === "expired") return liveEphemeral("⌛ That day is over.");
  if (result !== "ok") return liveEphemeral("That didn't work. Try again.");
  return await redrawResponse(deps, p.session, p.day, p.action === "take"
    ? "✅ You've taken over: the bot stops answering this visitor. Use Reply… to write to them."
    : "✅ Handed back: the bot answers this visitor again.");
}

/** Delete a chat for good: its lines (database), its thread and its header (Discord). */
async function deleteChat(deps: Deps, session: string, day: string) {
  const li = await info(deps, session, day);
  const thread = await deps.rpc("live_delete", { p_session: session, p_day: day });
  if (thread === null) return { type: 7, data: { content: "That chat no longer exists.", components: [], allowed_mentions: LIVE_NO_PINGS } };
  let discordOk = true;
  if (typeof thread === "string" && thread && !thread.startsWith("making:")) {
    const t = await deps.discord("DELETE", `/channels/${thread}`); // the thread
    const h = li?.live_channel_id
      ? await deps.discord("DELETE", `/channels/${li.live_channel_id}/messages/${thread}`) // its header
      : { status: 204 };
    discordOk = (t.status < 300 || t.status === 404) && (h.status < 300 || h.status === 404);
  }
  const content = discordOk ? "🗑️ Chat deleted (database and Discord)."
    : "🗑️ Chat deleted from the database, but Discord refused to remove the thread: give Twin Power " +
      "**Manage Threads** in #twin-live, or delete the thread by hand.";
  return { type: 7, data: { content, components: [], allowed_mentions: LIVE_NO_PINGS } };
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
