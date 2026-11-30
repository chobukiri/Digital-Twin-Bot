// desk.ts: the "visitor desk" cards in #twin-review (M2.4 follow-up). Runs inside power-switch, on
// Supabase, so it works even when the PC is off.
//
//   * A database trigger (sql/12) calls this function whenever a visitor's count, grant or request
//     changes. drawCard() then posts or edits that visitor's card through the Twin Power bot, and
//     pings the owner when the visitor asks for more (or reaches the limit).
//   * The card's buttons come back here as Discord interactions: handleComponent() / handleModal().
//     Every decision goes through the database function desk_grant(); this file only draws.
//   * A card closes by itself (one line, no usage buttons) when the chat ends or the day is over, and
//     Ignore removes it; only a new request from that visitor brings it back (sql/21).
//   * Visitors have a permanent number and may type a name and company (sql/22, unverified). An hour
//     after they were last here the card asks "Delete this card?": Delete / Keep.
//
// Visitor text is untrusted (M2.2): inert() strips hidden characters and backticks and it is shown
// inside a code block, and no message here may ping anyone except the owner's own ping.
// Everything that touches the outside world comes in through `Deps`, so tests can fake it.

export type Card = {
  kind: "session" | "global";
  session_id: string | null;
  day: string;
  is_today: boolean;
  visitor_no: number | null;
  used: number;
  allowed: number | null; // null = unlimited today
  recent: string[];
  request: "pending" | "denied" | "none";
  name?: string | null; // typed by the visitor (sql/22)
  company?: string | null;
  visits?: number; // days this browser has chatted
  asked?: boolean; // nobody here for an hour: "Delete this card?" (sql/22)
  ended?: boolean; // the chat ended (sql/16)
  hidden?: boolean; // the owner pressed Ignore (sql/21)
  card_message_id: string | null;
  ping_message_id: string | null;
  month_used: number;
  monthly_budget: number;
};

export type Deps = {
  rpc: (name: string, params: Record<string, unknown>) => Promise<unknown>;
  discord: (method: string, path: string, body?: unknown) => Promise<{ status: number; data: any }>;
  ownerId: string;
  channelId: string;
  sleep?: (ms: number) => Promise<unknown>;
};

const DESK_EPHEMERAL = 64;
const NO_PINGS = { parse: [] as string[] };
const SESSION_RE = /^[A-Za-z0-9-]{8,64}$/;
const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
const INVISIBLE =
  /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb]/g;

export const SESSION_ACTIONS: Record<string, [string, number | null]> = {
  a10: ["add", 10], a25: ["add", 25], a50: ["add", 50], unl: ["unlimited", null], no: ["deny", null],
  lim: ["limit", null], // back to the normal limit after "Unlimited today" (sql/13)
};
export const GLOBAL_ACTIONS: Record<string, [string, number | null]> = {
  a50: ["add", 50], a100: ["add", 100], no: ["deny", null],
};

/** Visitor text made harmless for Discord: visible characters only, one line, no backticks, capped. */
export function inert(text: unknown, limit = 200): string {
  let t = String(text ?? "").replace(INVISIBLE, "").replace(/\s+/g, " ").trim().replaceAll("`", "ˋ");
  if (t.length > limit) t = t.slice(0, limit - 1).trimEnd() + "…";
  return t || "(empty)";
}

/** Longer visitor text for a code block: as inert(), but its line breaks stay. */
export function inertBlock(text: unknown, limit: number): string {
  let t = String(text ?? "").replace(/\r\n?/g, "\n").replace(INVISIBLE, "").replace(/\n{3,}/g, "\n\n").trim()
    .replaceAll("`", "ˋ");
  if (t.length > limit) t = t.slice(0, limit - 1).trimEnd() + "…";
  return t || "(empty)";
}

/** A typed name or company: inert, and without anything Discord could render as a link or markdown. */
export function plainName(text: unknown, limit = 60): string {
  const t = inert(String(text ?? "").replace(/[*_~|<>@#\[\]\\/:"`ˋ{}=()]/g, " "), limit);
  return t === "(empty)" ? "" : t;
}

/** "Visitor 12 (Sarah, ABC Games)": the number is ours, the rest is what they typed. */
export function whoLabel(v: { visitor_no?: number | null; name?: string | null; company?: string | null }): string {
  const typed = [plainName(v.name), plainName(v.company)].filter(Boolean).join(", ");
  return `Visitor ${v.visitor_no ?? "?"}` + (typed ? ` (${typed})` : "");
}

type Sent = { status: number; data: any };

/** Discord says "too many edits" (429) when several cards change at once: wait as told and try again.
 *  A server error is tried again only when repeating can't post something twice. */
export async function withRetry(
  method: string, send: () => Promise<Sent>, sleep: (ms: number) => Promise<unknown>, tries = 4,
): Promise<Sent> {
  let res = await send();
  for (let i = 1; i < tries; i++) {
    if (res.status === 429) {
      await sleep(Math.min(Math.max(Number(res.data?.retry_after) || 1, 0.3), 10) * 1000);
    } else if (res.status >= 500 && method !== "POST") {
      await sleep(1000);
    } else break;
    res = await send();
  }
  return res;
}

function fmt(n: number): string {
  return Number(n || 0).toLocaleString("en-US");
}

export function customId(action: string, card: Pick<Card, "kind" | "session_id" | "day">): string {
  const k = card.kind === "global" ? "g" : "s";
  return `vd:${action}:${k}:${card.session_id ?? "-"}:${card.day}`;
}

export function parseId(id: string): { prefix: string; action: string; kind: "session" | "global"; session: string | null; day: string } | null {
  const parts = String(id ?? "").split(":");
  if (parts.length !== 5 || (parts[0] !== "vd" && parts[0] !== "vdm")) return null;
  const [prefix, action, k, session, day] = parts;
  if (k !== "s" && k !== "g") return null;
  if (!DAY_RE.test(day)) return null;
  if (k === "s" && !SESSION_RE.test(session)) return null;
  if (k === "g" && session !== "-") return null;
  return { prefix, action, kind: k === "s" ? "session" : "global", session: k === "s" ? session : null, day };
}

/** Nothing left to decide: the day is over, or the chat ended with no request waiting. */
export function isClosed(c: Card): boolean {
  return !c.is_today || (!!c.ended && c.request !== "pending");
}

const ASK = "🕐 **Nobody has been here for an hour. Delete this card?** (The chat stays saved in #twin-live.)";

function isAsking(c: Card): boolean {
  return !!c.asked && c.is_today && c.kind === "session";
}

export function cardContent(c: Card): string {
  if (isClosed(c)) {
    const who = c.kind === "global" ? "Site-wide limit card" : whoLabel(c);
    const why = c.is_today ? "chat ended (opens again if they write today)" : "day over, the count has reset";
    return `📁 **${who}** · ${c.day} · ${fmt(c.used)} messages · ${why}` + (isAsking(c) ? "\n" + ASK : "");
  }
  const lines: string[] = [];
  const budget = `This month: ${fmt(c.month_used)} of ${fmt(c.monthly_budget)} messages (a hard cap).`;
  if (c.kind === "global") {
    lines.push(`🚦 **The site reached its daily limit for all visitors** (${fmt(c.used)} of ${fmt(c.allowed ?? 0)} messages today).`);
  } else {
    const limit = c.allowed === null ? "unlimited today" : `of ${fmt(c.allowed)}`;
    const back = (c.visits ?? 1) > 1 ? ` · 🔁 returning, visit ${c.visits}` : "";
    lines.push(`👀 **${whoLabel(c)}** is chatting · ${fmt(c.used)} ${limit} messages used today${back}`);
  }
  if (c.request === "pending") {
    lines.push(c.kind === "global" ? "🙋 **Allow more today?**" : "🙋 **They asked for more messages.**");
  } else if (c.request === "denied") {
    lines.push("🚫 You said no for today.");
  }
  if (c.kind === "session") {
    const recent = (Array.isArray(c.recent) ? c.recent : []).slice(0, 5).map((q) => `• ${inert(q)}`);
    if (recent.length) lines.push("Latest questions (newest first):\n```text\n" + recent.join("\n") + "\n```");
  }
  lines.push(budget);
  if (isAsking(c)) lines.push(ASK);
  return lines.join("\n").slice(0, 2000);
}

function button(label: string, action: string, card: Card, style = 2) {
  return { type: 2, style, label, custom_id: customId(action, card) };
}

export function cardComponents(c: Card): unknown[] {
  const asking = [button("Delete", "del", c, 4), button("Keep", "keep", c, 2)];
  if (isClosed(c)) return [{ type: 1, components: isAsking(c) ? asking : [button("Remove", "ign", c, 2)] }];
  const row: unknown[] = [];
  if (c.kind === "global") {
    row.push(button("Yes, +50", "a50", c, 3), button("Yes, +100", "a100", c, 3), button("Custom…", "cus", c, 1));
  } else if (c.allowed === null) { // unlimited today: the only change left is going back
    row.push(button("Back to normal limit", "lim", c, 2));
  } else {
    row.push(button("+10", "a10", c, 3), button("+25", "a25", c, 3), button("+50", "a50", c, 3),
      button("Unlimited today", "unl", c, 1), button("Custom…", "cus", c, 1));
  }
  const rows: unknown[] = [];
  if (row.length) rows.push({ type: 1, components: row });
  const last = c.request === "pending" ? [button("No", "no", c, 4)] : [];
  rows.push({ type: 1, components: [...last, ...(isAsking(c) ? asking : [button("Ignore", "ign", c, 2)])] });
  return rows;
}

export function pingContent(c: Card, ownerId: string): string {
  const who = c.kind === "global" ? "🚦 The site reached its daily limit for all visitors." :
    `🙋 ${whoLabel(c)} wants more messages (${fmt(c.used)} used today).`;
  return `<@${ownerId}> ${who} Answer on the card above. No answer means no.`;
}

export function customModal(c: Pick<Card, "kind" | "session_id" | "day">) {
  return {
    type: 9,
    data: {
      custom_id: customId("amt", c).replace(/^vd:/, "vdm:"),
      title: "Allow more messages",
      components: [{
        type: 1,
        components: [{
          type: 4, custom_id: "amount", style: 1, min_length: 1, max_length: 4, required: true,
          label: "How many more messages today? (1-1000)", placeholder: "e.g. 15",
        }],
      }],
    },
  };
}

function ephemeral(content: string) {
  return { type: 4, data: { content, flags: DESK_EPHEMERAL, allowed_mentions: NO_PINGS } };
}

async function loadCard(deps: Deps, kind: string, session: string | null, day: string): Promise<Card> {
  const card = await deps.rpc("desk_card", { p_kind: kind, p_session: session, p_day: day }) as Card;
  card.recent = (Array.isArray(card.recent) ? card.recent : []).map(String);
  return card;
}

function isPlaceholder(id: string | null): boolean {
  return !id || id.startsWith("posting:");
}

/** A trigger event: post or update the card, and ping the owner when asked to. */
export async function drawCard(deps: Deps, ev: { desk: string; session_id?: string | null; day: string; ping?: boolean }): Promise<string> {
  const kind = ev.desk === "global" ? "global" : "session";
  const session = kind === "session" ? String(ev.session_id ?? "") : null;
  if (kind === "session" && !SESSION_RE.test(session!)) return "bad session";
  if (!DAY_RE.test(String(ev.day))) return "bad day";
  let card = await loadCard(deps, kind, session, ev.day);
  const base = `/channels/${deps.channelId}/messages`;
  const body = (c: Card) => ({ content: cardContent(c), components: cardComponents(c), allowed_mentions: NO_PINGS });

  if (card.hidden) { // ignored: only a new request brings it back
    if (!(ev.ping && card.request === "pending" && card.is_today)) return "ignored by the owner";
    await deps.rpc("desk_unhide", { p_kind: kind, p_session: session, p_day: ev.day });
  }
  let outcome = "updated";
  if (isPlaceholder(card.card_message_id)) {
    if (isClosed(card)) return "nothing to close"; // never post a new card just to say it is closed
    const claimed = await deps.rpc("desk_claim_card", { p_kind: kind, p_session: session, p_day: ev.day });
    if (!claimed) {
      // Another call is posting this card right now. Wait for it, then update (and ping) as usual,
      // so a ping that arrives during the first post isn't lost.
      for (let i = 0; i < 4 && isPlaceholder(card.card_message_id); i++) {
        await (deps.sleep ?? ((ms: number) => new Promise((r) => setTimeout(r, ms))))(1500);
        card = await loadCard(deps, kind, session, ev.day);
      }
      if (isPlaceholder(card.card_message_id)) return "another call is still posting this card";
      return await finish(deps, card, kind, session, ev, "updated after waiting");
    }
    const sent = await deps.discord("POST", base, body(card));
    if (sent.status >= 300) return `post failed (${sent.status})`;
    await deps.rpc("desk_set_messages", { p_kind: kind, p_session: session, p_day: ev.day, p_card: sent.data.id, p_ping: null });
    const fresh = await loadCard(deps, kind, session, ev.day); // anything that changed while posting
    if (cardContent(fresh) !== cardContent(card)) await deps.discord("PATCH", `${base}/${sent.data.id}`, body(fresh));
    card = { ...fresh, card_message_id: sent.data.id };
    outcome = "posted";
    return await finish(deps, card, kind, session, ev, outcome);
  }
  return await finish(deps, card, kind, session, ev, outcome, true);
}

async function finish(
  deps: Deps, card: Card, kind: string, session: string | null,
  ev: { day: string; ping?: boolean }, outcome: string, patch = true,
): Promise<string> {
  const base = `/channels/${deps.channelId}/messages`;
  const body = (c: Card) => ({ content: cardContent(c), components: cardComponents(c), allowed_mentions: NO_PINGS });
  if (patch && outcome !== "posted") {
    const res = await deps.discord("PATCH", `${base}/${card.card_message_id}`, body(card));
    if (res.status >= 300 && res.status !== 404) outcome = `update failed (${res.status})`;
    if (res.status < 300 && isAsking(card)) {
      await deps.rpc("desk_ask_drawn", { p_session: session, p_day: ev.day });
    }
    if (!card.is_today && (res.status < 300 || res.status === 404)) {
      await deps.rpc("desk_card_closed", { p_kind: kind, p_session: session, p_day: ev.day });
      outcome = "closed";
    }
    if (res.status === 404 && !isClosed(card)) { // deleted by hand: post a new one
      const sent = await deps.discord("POST", base, body(card));
      if (sent.status < 300) {
        await deps.rpc("desk_set_messages", { p_kind: kind, p_session: session, p_day: ev.day, p_card: sent.data.id, p_ping: null });
        card.card_message_id = sent.data.id;
        outcome = "reposted";
      }
    }
  }

  if (card.request === "pending" && card.is_today && ev.ping && !card.ping_message_id) {
    const ping = await deps.discord("POST", base, {
      content: pingContent(card, deps.ownerId),
      allowed_mentions: { users: [deps.ownerId] },
      message_reference: { message_id: card.card_message_id, fail_if_not_exists: false },
    });
    if (ping.status < 300) {
      await deps.rpc("desk_set_messages", { p_kind: kind, p_session: session, p_day: ev.day, p_card: "", p_ping: ping.data.id });
      outcome += " + pinged";
    }
  } else if (card.request !== "pending" && card.ping_message_id) { // decided: the ping has done its job
    await deps.discord("DELETE", `${base}/${card.ping_message_id}`);
    await deps.rpc("desk_set_messages", { p_kind: kind, p_session: session, p_day: ev.day, p_card: "", p_ping: "" });
  }
  return outcome;
}

async function decide(deps: Deps, kind: "session" | "global", session: string | null, day: string, action: string, amount: number | null) {
  const result = await deps.rpc("desk_grant", {
    p_kind: kind, p_session: session, p_day: day, p_action: action, p_amount: amount,
  });
  if (result === "bad") return ephemeral("That choice doesn't fit this card.");
  const card = await loadCard(deps, kind, session, day);
  const who = kind === "global" ? "all visitors" : whoLabel(card);
  const note = result === "expired" ? "⌛ That day is over, so nothing changed."
    : action === "add" ? `✅ Allowed ${amount} more messages today for ${who}.`
    : action === "unlimited" ? `✅ ${who} can chat as much as they like today (the daily and monthly caps still apply).`
    : action === "limit" ? `✅ ${who} is back on the normal limit.`
    : `🚫 Said no for today to ${who}.`;
  // `note`: a private confirmation sent after the card is updated (index.ts).
  return { type: 7, data: { content: cardContent(card), components: cardComponents(card), allowed_mentions: NO_PINGS }, note };
}

/** Ignore / Remove / Delete: take the card (and its ping) out of the channel. The limits don't change.
 *  Delete (after the hour's question) also closes an unanswered request, so they may ask again. */
async function dismiss(
  deps: Deps, kind: "session" | "global", session: string | null, day: string, pressedOn?: string, closeRequest = false,
) {
  const gone = (closeRequest
    ? await deps.rpc("desk_delete", { p_session: session, p_day: day })
    : await deps.rpc("desk_dismiss", { p_kind: kind, p_session: session, p_day: day })) as
    { card: string | null; ping: string | null } | null;
  const base = `/channels/${deps.channelId}/messages`;
  let removed = true;
  for (const id of new Set([pressedOn, gone?.card, gone?.ping])) {
    if (!id || isPlaceholder(id)) continue;
    const res = await deps.discord("DELETE", `${base}/${id}`);
    if (res.status >= 300 && res.status !== 404) removed = false;
  }
  return removed
    ? ephemeral("🙈 Removed. The visitor's limit didn't change; a new request for more messages shows the card again.")
    : { type: 7, data: { content: "🙈 Ignored.", components: [], allowed_mentions: NO_PINGS } };
}

function userOf(interaction: any): string {
  return interaction?.member?.user?.id ?? interaction?.user?.id ?? "";
}

/** A button on a card (interaction type 3). Returns the response body for Discord. */
export async function handleComponent(deps: Deps, interaction: any) {
  if (!deps.ownerId || userOf(interaction) !== deps.ownerId) return ephemeral("Only the owner can use these buttons.");
  const p = parseId(interaction?.data?.custom_id);
  if (!p || p.prefix !== "vd") return ephemeral("This button is from an older version.");
  if (p.action === "cus") return customModal({ kind: p.kind, session_id: p.session, day: p.day });
  if (p.action === "del" && p.kind === "session") {
    return await dismiss(deps, p.kind, p.session, p.day, interaction?.message?.id, true);
  }
  if (p.action === "keep" && p.kind === "session") {
    await deps.rpc("desk_keep", { p_session: p.session, p_day: p.day });
    const card = await loadCard(deps, p.kind, p.session, p.day);
    return { type: 7, data: { content: cardContent(card), components: cardComponents(card), allowed_mentions: NO_PINGS } };
  }
  if (p.action === "ign") return await dismiss(deps, p.kind, p.session, p.day, interaction?.message?.id);
  const table = p.kind === "global" ? GLOBAL_ACTIONS : SESSION_ACTIONS;
  const choice = table[p.action];
  if (!choice) return ephemeral("Unknown choice.");
  return await decide(deps, p.kind, p.session, p.day, choice[0], choice[1]);
}

/** The "Custom…" form (interaction type 5). */
export async function handleModal(deps: Deps, interaction: any) {
  if (!deps.ownerId || userOf(interaction) !== deps.ownerId) return ephemeral("Only the owner can use this.");
  const p = parseId(interaction?.data?.custom_id);
  if (!p || p.prefix !== "vdm") return ephemeral("This form is from an older version.");
  let raw = "";
  for (const row of interaction?.data?.components ?? []) {
    for (const input of row?.components ?? (row?.component ? [row.component] : [])) {
      if (input?.custom_id === "amount") raw = String(input.value ?? "");
    }
  }
  const amount = Number(raw.trim());
  if (!Number.isInteger(amount) || amount < 1 || amount > 1000) {
    return ephemeral("Please type a whole number from 1 to 1000.");
  }
  return await decide(deps, p.kind, p.session, p.day, "add", amount);
}
