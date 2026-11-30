// jobs.ts: the job offers log (sql/23). Runs inside power-switch, on Supabase, so it works with the PC off.
//
//   * A database trigger calls drawJob() for each job scope a visitor sends. One card is posted in
//     #twin-review, pinging the OWNER, with the scope in an embed.
//   * Buttons (owner only): Interested / Not now are the owner's own notes, nothing is sent to the visitor.
//     Delete… asks once, then removes the row (it may hold contact details) and the card.
//
// Everything on the card was typed by a visitor: shown inert (code blocks, plain labels), and no
// message here may ping anyone except the owner's own ping.

import { type Deps, inert, inertBlock, plainName, whoLabel } from "./desk.ts";

export type JobOffer = {
  id: number;
  session_id: string;
  day: string;
  scope: string;
  company: string | null;
  role: string | null;
  kind: "internship" | "job" | null;
  contact: string | null;
  status: "new" | "interested" | "not_now";
  message_id: string | null;
  visitor_no: number | null;
  name?: string | null;
};

const JOB_NO_PINGS = { parse: [] as string[] };
const JOB_STATUS: Record<string, string> = {
  new: "🆕 New", interested: "⭐ **You are interested.**", not_now: "💤 **Not now.**",
};

export function jobId(action: string, id: number): string {
  return `vj:${action}:${id}`;
}

export function parseJobId(customId: string): { action: string; id: number } | null {
  const m = /^vj:([a-z]{2,6}):([1-9]\d{0,14})$/.exec(String(customId ?? ""));
  return m ? { action: m[1], id: Number(m[2]) } : null;
}

/** The card: one message; the scope is in the embed, whose description holds up to 4,096 characters. */
export function jobCard(j: JobOffer, ownerId = ""): Record<string, unknown> {
  const ping = ownerId ? `<@${ownerId}> ` : "";
  const kind = j.kind === "internship" ? "an internship" : j.kind === "job" ? "a job" : "a job scope";
  const details = [
    j.role ? `Role: **${plainName(j.role, 100) || "?"}**` : "",
    j.company ? `Company: **${plainName(j.company, 100) || "?"}**` : "",
  ].filter(Boolean).join(" · ");
  const fence = "`".repeat(3);
  const fields = j.contact
    ? [{ name: "How to reach them (only for a reply)", value: `${fence}text\n${inert(j.contact, 200)}\n${fence}` }] : [];
  const b = (label: string, action: string, style: number, disabled = false) =>
    ({ type: 2, style, label, custom_id: jobId(action, j.id), disabled });
  return {
    content: [`${ping}💼 **${whoLabel({ visitor_no: j.visitor_no, name: j.name })} sent you ${kind}** (#${j.id}) · ${j.day}`, details, JOB_STATUS[j.status] ?? "",
      "Nothing is sent to them unless you write in their thread in #twin-live. Everything here was typed by them, unchecked."]
      .filter(Boolean).join("\n").slice(0, 2000),
    embeds: [{ description: `${fence}text\n${inertBlock(j.scope, 4000)}\n${fence}`, fields, color: 0x6d4aff }],
    components: [{
      type: 1,
      components: [
        b("Interested", "int", 3, j.status === "interested"),
        b("Not now", "not", 2, j.status === "not_now"),
        b("Delete…", "del", 4),
      ],
    }],
    allowed_mentions: ownerId ? { parse: [] as string[], users: [ownerId] } : JOB_NO_PINGS,
  };
}

/** A trigger event: post the card, pinging the owner. */
export async function drawJob(deps: Deps, ev: { id?: unknown }): Promise<string> {
  const id = Number(ev.id);
  if (!Number.isInteger(id) || id < 1) return "bad job";
  const job = (await deps.rpc("job_claim", { p_id: id })) as JobOffer | null;
  if (!job) return "already posted";
  const sent = await deps.discord("POST", `/channels/${deps.channelId}/messages`, jobCard(job, deps.ownerId));
  await deps.rpc("job_posted", { p_id: id, p_message: sent.status < 300 ? sent.data.id : "" });
  return sent.status < 300 ? "posted" : `post failed (${sent.status})`; // !jobs still lists it
}

function jobEphemeral(content: string, components: unknown[] = []) {
  return { type: 4, data: { content, flags: 64, components, allowed_mentions: JOB_NO_PINGS } };
}

function jobUpdate(data: Record<string, unknown>) {
  return { type: 7, data: { ...data, allowed_mentions: JOB_NO_PINGS } };
}

/** Interested / Not now / Delete… on a card, and the private "are you sure?" (interaction type 3). */
export async function handleJobComponent(deps: Deps, interaction: any) {
  const user = interaction?.member?.user?.id ?? interaction?.user?.id ?? "";
  if (!deps.ownerId || user !== deps.ownerId) return jobEphemeral("Only the owner can use these buttons.");
  const p = parseJobId(interaction?.data?.custom_id);
  if (!p) return jobEphemeral("This button is from an older version.");
  if (p.action === "int" || p.action === "not") {
    const job = (await deps.rpc("job_decide", {
      p_id: p.id, p_status: p.action === "int" ? "interested" : "not_now",
    })) as JobOffer | null;
    if (!job) return jobEphemeral("That job scope no longer exists.");
    return jobUpdate(jobCard(job));
  }
  if (p.action === "del") {
    return jobEphemeral(
      `🗑️ **Delete job scope #${p.id}?** It is removed from the database and from here. This can't be undone.`,
      [{
        type: 1,
        components: [
          { type: 2, style: 4, label: "Yes, delete it", custom_id: jobId("delok", p.id) },
          { type: 2, style: 2, label: "Keep it", custom_id: jobId("keep", p.id) },
        ],
      }],
    );
  }
  if (p.action === "keep") return jobUpdate({ content: "👍 Kept. Nothing was deleted.", components: [] });
  if (p.action === "delok") {
    const message = (await deps.rpc("job_delete", { p_id: p.id })) as string | null;
    if (message === null) return jobUpdate({ content: "That job scope no longer exists.", components: [] });
    let removed = true;
    if (message && !message.startsWith("posting:")) {
      const res = await deps.discord("DELETE", `/channels/${deps.channelId}/messages/${message}`);
      removed = res.status < 300 || res.status === 404;
    }
    return jobUpdate({
      content: removed ? "🗑️ Deleted (database and Discord)."
        : "🗑️ Deleted from the database, but Discord refused to remove the card: delete that message by hand.",
      components: [],
    });
  }
  return jobEphemeral("Unknown choice.");
}
