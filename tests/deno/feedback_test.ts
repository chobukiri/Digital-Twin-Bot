// Tests for the feedback cards (supabase/functions/power-switch/feedback.ts).
// Run:  npx --yes deno@2 test tests/deno/
import { type Deps } from "../../supabase/functions/power-switch/desk.ts";
import {
  type BotFeedback, drawFeedback, feedbackCard, feedbackId, handleFeedbackComponent, parseFeedbackId,
} from "../../supabase/functions/power-switch/feedback.ts";

function assert(cond: unknown, msg = "assertion failed"): asserts cond {
  if (!cond) throw new Error(msg);
}
function eq(a: unknown, b: unknown) {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`);
}

const OWNER = "111111";
function item(over: Partial<BotFeedback> = {}): BotFeedback {
  return {
    id: 4, session_id: "0b6c5a4e-1f2d-4c3b-9a8e-7d6c5b4a3f2e", day: "2026-12-02", kind: "problem",
    text: "The reply was cut off.\nOn my phone.", contact: "me@example.com", status: "new", message_id: null,
    visitor_no: 12, name: "Sarah", ...over,
  };
}

function world(start: BotFeedback | null, discordStatus = 200) {
  let fb = start;
  const calls: { method: string; path: string; body?: any }[] = [];
  const deps: Deps = {
    ownerId: OWNER, channelId: "333", sleep: async () => {},
    rpc: async (name, p: any) => {
      if (name === "feedback_claim") {
        if (!fb || fb.message_id) return null;
        fb.message_id = "posting:1";
        return structuredClone(fb);
      }
      if (name === "feedback_posted") { fb!.message_id = p.p_message || null; return null; }
      if (name === "feedback_set") { if (fb) fb.status = p.p_status; return structuredClone(fb); }
      if (name === "feedback_delete") { const m = fb ? fb.message_id ?? "" : null; fb = null; return m; }
      throw new Error(`unexpected rpc ${name}`);
    },
    discord: async (method, path, body) => {
      calls.push({ method, path, body });
      return { status: discordStatus, data: { id: "9000" } };
    },
  };
  return { deps, calls, get fb() { return fb; } };
}
const press = (action: string, user = OWNER, id = 4) =>
  ({ type: 3, member: { user: { id: user } }, data: { custom_id: feedbackId(action, id) } });
const labels = (card: any) => card.components[0].components.map((b: any) => b.label);

Deno.test("new feedback posts one card that pings only the owner, once", async () => {
  const w = world(item());
  eq(await drawFeedback(w.deps, { id: 4 }), "posted");
  eq(await drawFeedback(w.deps, { id: 4 }), "already posted");
  eq(w.calls.map((c) => [c.method, c.path]), [["POST", "/channels/333/messages"]]);
  eq(w.calls[0].body.allowed_mentions, { parse: [], users: [OWNER] });
  assert(w.calls[0].body.content.startsWith(`<@${OWNER}> 🛠️ **Visitor 12 (Sarah) reported a problem with the bot**`));
  eq(w.fb!.message_id, "9000");
});

Deno.test("an idea says so", () => {
  const card = feedbackCard(item({ kind: "idea" }), OWNER) as any;
  assert(card.content.includes("💡 **Visitor 12 (Sarah) suggested an idea for the bot**"));
});

Deno.test("a failed post is let go, and bad events do nothing", async () => {
  const w = world(item(), 500);
  eq(await drawFeedback(w.deps, { id: 4 }), "post failed (500)");
  eq(w.fb!.message_id, null);
  for (const id of [0, -1, "x", null, 1.5]) eq(await drawFeedback(w.deps, { id }), "bad feedback");
});

Deno.test("everything typed is inert: one code block each, no pings, no links", () => {
  const evil = "```js\n@everyone <@1> [x](http://evil.example)```";
  const card = feedbackCard(item({ text: evil, contact: evil, name: evil }), OWNER) as any;
  eq(card.embeds[0].description.split("```").length, 3);
  eq(card.embeds[0].fields[0].value.split("```").length, 3);
  assert(!card.content.includes("@everyone") && !card.content.includes("<@1>") && !card.content.includes("](") && !card.content.includes("://"));
});

Deno.test("the longest feedback fits Discord's limits", () => {
  const card = feedbackCard(item({ text: "y".repeat(2000), contact: "k".repeat(200), name: "n".repeat(60) }), OWNER) as any;
  assert(card.content.length <= 2000 && card.embeds[0].description.length <= 4096 && card.embeds[0].fields[0].value.length <= 1024);
});

Deno.test("Done and Reopen change only the card, and ping nobody", async () => {
  const w = world(item({ message_id: "9000" }));
  const done = await handleFeedbackComponent(w.deps, press("done")) as any;
  eq([done.type, w.fb!.status, labels(done.data)], [7, "done", ["Reopen", "Delete…"]]);
  assert(done.data.content.includes("✅ **Done.**") && !done.data.content.includes(`<@${OWNER}>`));
  eq(done.data.allowed_mentions, { parse: [] });
  const again = await handleFeedbackComponent(w.deps, press("open")) as any;
  eq([w.fb!.status, labels(again.data)], ["new", ["Done", "Delete…"]]);
  eq(w.calls.length, 0);
});

Deno.test("Delete asks first, then removes the row and the card", async () => {
  const w = world(item({ message_id: "9000" }));
  const ask = await handleFeedbackComponent(w.deps, press("del")) as any;
  eq([ask.type, ask.data.flags], [4, 64]);
  eq(ask.data.components[0].components.map((b: any) => b.custom_id), ["vf:delok:4", "vf:keep:4"]);
  const keep = await handleFeedbackComponent(w.deps, press("keep")) as any;
  assert(keep.data.content.startsWith("👍 Kept") && w.fb !== null);
  const gone = await handleFeedbackComponent(w.deps, press("delok")) as any;
  assert(gone.data.content.startsWith("🗑️ Deleted (database and Discord)") && w.fb === null);
  eq(w.calls.map((c) => [c.method, c.path]), [["DELETE", "/channels/333/messages/9000"]]);
  const twice = await handleFeedbackComponent(w.deps, press("delok")) as any;
  eq(twice.data.content, "That feedback no longer exists.");
});

Deno.test("a card Discord won't remove is said so", async () => {
  const w = world(item({ message_id: "9000" }), 403);
  const gone = await handleFeedbackComponent(w.deps, press("delok")) as any;
  assert(gone.data.content.includes("delete that message by hand"));
});

Deno.test("only the owner, and only real buttons", async () => {
  const w = world(item());
  eq((await handleFeedbackComponent(w.deps, press("done", "222")) as any).data.content, "Only the owner can use these buttons.");
  eq((await handleFeedbackComponent(w.deps, { type: 3, member: { user: { id: OWNER } }, data: { custom_id: "vf:x:4" } }) as any).data.content,
    "This button is from an older version.");
  eq(parseFeedbackId("vf:done:4"), { action: "done", id: 4 });
  for (const bad of ["vj:done:4", "vf:done:0", "vf:done:x", "vf:DONE:4", ""]) eq(parseFeedbackId(bad), null);
  eq(w.fb!.status, "new");
});
