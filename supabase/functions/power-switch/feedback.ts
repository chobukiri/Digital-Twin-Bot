// feedback.ts: feedback about the bot (sql/26). Runs inside power-switch, on Supabase, so it works with the PC off.
//
//   * A database trigger calls drawFeedback() for each report or idea a visitor sends. One card is posted
//     in #twin-review, pinging the OWNER, with the text in an embed.
//   * Buttons (owner only): Done / Reopen are the owner's own notes, nothing is sent to the visitor.
//     Delete… asks once, then removes the row (it may hold contact details) and the card.
//
// Everything on the card was typed by a visitor: shown inert (code blocks, plain labels), and no
// message here may ping anyone except the owner's own ping.

import { type Deps, inert, inertBlock, whoLabel } from "./desk.ts";

export type BotFeedback = {
  id: number;
  session_id: string;
  day: string;
  kind: "problem" | "idea";
  text: string;
  contact: string | null;
  status: "new" | "done";
  message_id: string | null;
  visitor_no: number | null;
  name?: string | null;
};

const FEEDBACK_NO_PINGS = { parse: [] as string[] };
const FEEDBACK_STATUS: Record<string, string> = { new: "🆕 New", done: "✅ **Done.**" };

export function feedbackId(action: string, id: number): string {
  return `vf:${action}:${id}`;
}

export function parseFeedbackId(customId: string): { action: string; id: number } | null {
  const m = /^vf:([a-z]{2,6}):([1-9]\d{0,14})$/.exec(String(customId ?? ""));
  return m ? { action: m[1], id: Number(m[2]) } : null;
}

/** The card: one message; the text is in the embed. */
export function feedbackCard(f: BotFeedback, ownerId = ""): Record<string, unknown> {
  const ping = ownerId ? `<@${ownerId}> ` : "";
  const what = f.kind === "idea" ? "💡 **" + whoLabel({ visitor_no: f.visitor_no, name: f.name }) + " suggested an idea for the bot**"
    : "🛠️ **" + whoLabel({ visitor_no: f.visitor_no, name: f.name }) + " reported a problem with the bot**";
  const fence = "`".repeat(3);
  const fields = f.contact
    ? [{ name: "How to reach them (only for a reply)", value: `${fence}text\n${inert(f.contact, 200)}\n${fence}` }] : [];
  const b = (label: string, action: string, style: number) =>
    ({ type: 2, style, label, custom_id: feedbackId(action, f.id) });
  return {
    content: [`${ping}${what} (#${f.id}) · ${f.day}`, FEEDBACK_STATUS[f.status] ?? "",
      "Nothing is sent to them unless you write in their thread in #twin-live. Everything here was typed by them, unchecked."]
      .filter(Boolean).join("\n").slice(0, 2000),
    embeds: [{ description: `${fence}text\n${inertBlock(f.text, 2000)}\n${fence}`, fields,
      color: f.kind === "idea" ? 0xf59e0b : 0x6d4aff }],
    components: [{
      type: 1,
      components: [
        f.status === "done" ? b("Reopen", "open", 2) : b("Done", "done", 3),
        b("Delete…", "del", 4),
      ],
    }],
    allowed_mentions: ownerId ? { parse: [] as string[], users: [ownerId] } : FEEDBACK_NO_PINGS,
  };
}

/** A trigger event: post the card, pinging the owner. */
export async function drawFeedback(deps: Deps, ev: { id?: unknown }): Promise<string> {
  const id = Number(ev.id);
  if (!Number.isInteger(id) || id < 1) return "bad feedback";
  const item = (await deps.rpc("feedback_claim", { p_id: id })) as BotFeedback | null;
  if (!item) return "already posted";
  const sent = await deps.discord("POST", `/channels/${deps.channelId}/messages`, feedbackCard(item, deps.ownerId));
  await deps.rpc("feedback_posted", { p_id: id, p_message: sent.status < 300 ? sent.data.id : "" });
  return sent.status < 300 ? "posted" : `post failed (${sent.status})`;
}

function feedbackEphemeral(content: string, components: unknown[] = []) {
  return { type: 4, data: { content, flags: 64, components, allowed_mentions: FEEDBACK_NO_PINGS } };
}

function feedbackUpdate(data: Record<string, unknown>) {
  return { type: 7, data: { ...data, allowed_mentions: FEEDBACK_NO_PINGS } };
}

/** Done / Reopen / Delete… on a card, and the private "are you sure?" (interaction type 3). */
export async function handleFeedbackComponent(deps: Deps, interaction: any) {
  const user = interaction?.member?.user?.id ?? interaction?.user?.id ?? "";
  if (!deps.ownerId || user !== deps.ownerId) return feedbackEphemeral("Only the owner can use these buttons.");
  const p = parseFeedbackId(interaction?.data?.custom_id);
  if (!p) return feedbackEphemeral("This button is from an older version.");
  if (p.action === "done" || p.action === "open") {
    const item = (await deps.rpc("feedback_set", {
      p_id: p.id, p_status: p.action === "done" ? "done" : "new",
    })) as BotFeedback | null;
    if (!item) return feedbackEphemeral("That feedback no longer exists.");
    return feedbackUpdate(feedbackCard(item));
  }
  if (p.action === "del") {
    return feedbackEphemeral(
      `🗑️ **Delete feedback #${p.id}?** It is removed from the database and from here. This can't be undone.`,
      [{
        type: 1,
        components: [
          { type: 2, style: 4, label: "Yes, delete it", custom_id: feedbackId("delok", p.id) },
          { type: 2, style: 2, label: "Keep it", custom_id: feedbackId("keep", p.id) },
        ],
      }],
    );
  }
  if (p.action === "keep") return feedbackUpdate({ content: "👍 Kept. Nothing was deleted.", components: [] });
  if (p.action === "delok") {
    const message = (await deps.rpc("feedback_delete", { p_id: p.id })) as string | null;
    if (message === null) return feedbackUpdate({ content: "That feedback no longer exists.", components: [] });
    let removed = true;
    if (message && !message.startsWith("posting:")) {
      const res = await deps.discord("DELETE", `/channels/${deps.channelId}/messages/${message}`);
      removed = res.status < 300 || res.status === 404;
    }
    return feedbackUpdate({
      content: removed ? "🗑️ Deleted (database and Discord)."
        : "🗑️ Deleted from the database, but Discord refused to remove the card: delete that message by hand.",
      components: [],
    });
  }
  return feedbackEphemeral("Unknown choice.");
}
