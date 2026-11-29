// Tests for "Chat with Gui" (supabase/functions/power-switch/live.ts, sql/19).
// Run:  npx --yes deno@2 test tests/deno/
import type { Deps } from "../../supabase/functions/power-switch/desk.ts";
import {
  type CallInfo, callComponents, callContent, drawCall, handleLiveComponent, liveId, parseLiveId,
} from "../../supabase/functions/power-switch/live.ts";

function assert(cond: unknown, msg = "assertion failed"): asserts cond {
  if (!cond) throw new Error(msg);
}
function eq(a: unknown, b: unknown) {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`);
}

const OWNER = "111111";
const S = "0b6c5a4e-1f2d-4c3b-9a8e-7d6c5b4a3f2e";
const DAY = "2026-11-29";

function world(over: Partial<CallInfo> = {}, answer = "ok") {
  const ci: CallInfo = {
    session_id: S, day: DAY, visitor_no: 4, last_question: "Can we talk? `@everyone`", call_state: "pending",
    is_today: true, live_channel_id: "555", ...over,
  };
  const calls: { method: string; path: string; body?: any }[] = [];
  const answers: unknown[] = [];
  const deps: Deps = {
    ownerId: OWNER, channelId: "333", sleep: async () => {},
    rpc: async (name, p: any) => {
      if (name === "call_info") return structuredClone(ci);
      if (name === "call_answer") { answers.push(p.p_action); return answer; }
      throw new Error(`unexpected rpc ${name}`);
    },
    discord: async (method, path, body) => {
      calls.push({ method, path, body });
      return { status: 200, data: { id: "9000" } };
    },
  };
  return { deps, calls, answers, ci };
}

const press = (id: string, user = OWNER) => ({ type: 3, member: { user: { id: user } }, data: { custom_id: id } });

Deno.test("a request posts one ping in #twin-live that mentions only the owner", async () => {
  const w = world();
  eq(await drawCall(w.deps, { session_id: S, day: DAY }), "pinged");
  eq(w.calls.length, 1);
  eq([w.calls[0].method, w.calls[0].path], ["POST", "/channels/555/messages"]);
  const body = w.calls[0].body;
  assert(body.content.startsWith(`<@${OWNER}> `) && body.content.includes("Visitor 4 wants to chat"));
  eq(body.allowed_mentions, { parse: [], users: [OWNER] });
  // the visitor's words are inert: no backticks, so no way out of the code block, and no @ ping
  assert(body.content.includes("ˋ@everyoneˋ") && !body.content.includes("`@everyone`"));
});

Deno.test("the ping has Accept and Not now, and their ids come back through parseLiveId", () => {
  const row = (callComponents({ session_id: S, day: DAY }) as any[])[0].components;
  eq(row.map((b: any) => b.label), ["Accept", "Not now"]);
  eq(row.map((b: any) => parseLiveId(b.custom_id)?.action), ["accept", "decline"]);
  assert(row.every((b: any) => b.custom_id.length <= 100));
  eq(row[0].custom_id, liveId("accept", { session_id: S, day: DAY }));
});

Deno.test("no ping when the request is not pending, the day is over, or there is no live channel", async () => {
  for (const over of [{ call_state: "accepted" }, { call_state: null }, { is_today: false }, { live_channel_id: null }]) {
    const w = world(over as Partial<CallInfo>);
    await drawCall(w.deps, { session_id: S, day: DAY });
    eq(w.calls.length, 0);
  }
});

Deno.test("a bad event is ignored", async () => {
  const w = world();
  eq(await drawCall(w.deps, { session_id: "x", day: DAY }), "bad event");
  eq(await drawCall(w.deps, { session_id: S, day: "not-a-day" }), "bad event");
  eq(w.calls.length, 0);
});

Deno.test("no owner id configured: the message is sent without a ping", async () => {
  const w = world();
  w.deps.ownerId = "";
  await drawCall(w.deps, { session_id: S, day: DAY });
  eq(w.calls[0].body.allowed_mentions, { parse: [] });
  assert(!w.calls[0].body.content.includes("<@"));
});

Deno.test("a visitor with no question yet still gets a ping", () => {
  const text = callContent({ visitor_no: 2, last_question: null }, OWNER);
  assert(text.includes("Visitor 2") && !text.includes("latest question"));
});

Deno.test("Accept takes over, removes the buttons and says what to do next", async () => {
  const w = world();
  const r: any = await handleLiveComponent(w.deps, press(liveId("accept", { session_id: S, day: DAY })));
  eq(w.answers, ["accept"]);
  eq(r.type, 7);
  eq(r.data.components, []);
  assert(r.data.content.includes("accepted Visitor 4") && r.data.content.includes("Reply"));
  eq(r.data.allowed_mentions, { parse: [] });
});

Deno.test("Not now declines and tells the owner the visitor was told", async () => {
  const w = world();
  const r: any = await handleLiveComponent(w.deps, press(liveId("decline", { session_id: S, day: DAY })));
  eq(w.answers, ["decline"]);
  eq(r.data.components, []);
  assert(r.data.content.includes("Not now") && r.data.content.includes("Visitor 4"));
});

Deno.test("a second press, or a press after the day ended, changes nothing and says so", async () => {
  const again: any = await handleLiveComponent(world({}, "already").deps, press(liveId("accept", { session_id: S, day: DAY })));
  assert(again.data.content.includes("already answered") && again.data.components.length === 0);
  const late: any = await handleLiveComponent(world({}, "expired").deps, press(liveId("decline", { session_id: S, day: DAY })));
  assert(late.data.content.includes("That day is over"));
});

Deno.test("a failed answer asks to try again and keeps the buttons", async () => {
  const r: any = await handleLiveComponent(world({}, "bad").deps, press(liveId("accept", { session_id: S, day: DAY })));
  eq(r.type, 4);
  assert(r.data.content.includes("didn't work"));
});

Deno.test("only the owner can answer a request", async () => {
  const w = world();
  const r: any = await handleLiveComponent(w.deps, press(liveId("accept", { session_id: S, day: DAY }), "999999"));
  eq(w.answers, []);
  assert(r.data.content.includes("Only the owner"));
});
