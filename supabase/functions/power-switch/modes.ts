// modes.ts: usage warnings and the site's mode (sql/15). Runs inside power-switch, on Supabase.
//
//   * A database trigger calls drawAlert() for each new warning (20% left, used up, Gemini out of
//     quota, a visitor's message while the site isn't in normal mode). It is posted in #twin-review
//     and mentions the owner (only the owner).
//   * `/bot site` shows today's and this month's usage and the mode; `/bot site mode:<normal|low|off>`
//     switches it. Works from the phone with the PC off.
import type { Deps } from "./desk.ts";

export type Summary = {
  mode: "normal" | "low" | "off";
  set_by: "owner" | "auto";
  until: string | null;
  reason: string | null;
  today_used: number;
  today_cap: number;
  month_used: number;
  month_budget: number;
  per_visitor: number;
  visitors_today: number;
  open_requests: number;
};

export const MODES = ["normal", "low", "off"] as const;
const MODE_WORDS: Record<string, string> = {
  normal: "🟢 **Normal**: the AI answers visitors.",
  low: "🔋 **Low usage**: no AI. Visitors get your notes as written, and their messages reach you in #twin-live.",
  off: "⏸ **Off**: no answers. Visitors see that you switched the assistant off, and can still leave you a message.",
};

function pct(used: number, cap: number): string {
  return cap > 0 ? `${Math.round((used / cap) * 100)}%` : "-";
}

function unix(iso: string | null): string {
  return iso ? `<t:${Math.floor(new Date(iso).getTime() / 1000)}:f>` : "";
}

export function summaryText(s: Summary, changed = false): string {
  const lines = [
    (changed ? "✅ Switched. " : "") + "**Site chat**",
    MODE_WORDS[s.mode] ?? s.mode,
  ];
  if (s.mode !== "normal" && s.set_by === "auto") {
    lines.push(`(Switched by itself because ${s.reason ?? "a limit was reached"}; back to normal ${unix(s.until) || "later"}.)`);
  }
  lines.push(
    `Today: **${s.today_used}** of ${s.today_cap} messages (${pct(s.today_used, s.today_cap)}) · ${s.visitors_today} visitor(s) · ${s.open_requests} open request(s)`,
    `This month: **${s.month_used}** of ${s.month_budget} (${pct(s.month_used, s.month_budget)}) · ${s.per_visitor} per visitor per day`,
    "Switch with `/bot site mode:normal`, `mode:low` or `mode:off`. Change the caps with `!limits` in #twin-console.",
  );
  return lines.join("\n");
}

/** A trigger event: post one warning, mentioning the owner. */
export async function drawAlert(deps: Deps, ev: { id?: unknown }): Promise<string> {
  const id = Number(ev.id);
  if (!Number.isInteger(id) || id < 1) return "bad alert";
  const text = await deps.rpc("desk_alert_claim", { p_id: id });
  if (typeof text !== "string" || !text) return "already posted";
  const sent = await deps.discord("POST", `/channels/${deps.channelId}/messages`, {
    content: `<@${deps.ownerId}> ${text}`.slice(0, 2000),
    allowed_mentions: { users: [deps.ownerId] },
  });
  await deps.rpc("desk_alert_posted", { p_id: id, p_message: sent.status < 300 ? sent.data.id : "" });
  return sent.status < 300 ? "posted" : `post failed (${sent.status})`;
}

/** `/bot site [mode]`: returns the text of the (private) reply. */
export async function siteCommand(deps: Deps, mode: string | null): Promise<string> {
  if (mode && !(MODES as readonly string[]).includes(mode)) return "Unknown mode. Use normal, low or off.";
  const summary = (mode
    ? await deps.rpc("desk_set_mode", { p_mode: mode })
    : await deps.rpc("desk_usage_summary", {})) as Summary;
  return summaryText(summary, !!mode);
}
