// Tests for the visitor desk cards (supabase/functions/power-switch/desk.ts).
// Run:  npx --yes deno@2 test tests/deno/
// No network: the database and Discord are fakes.
import {
  type Card, cardComponents, cardContent, customId, type Deps, drawCard, handleComponent, handleModal,
  inert, parseId,
} from "../../supabase/functions/power-switch/desk.ts";

function assert(cond: unknown, msg = "assertion failed"): asserts cond {
  if (!cond) throw new Error(msg);
}
function eq(a: unknown, b: unknown) {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`);
}

const OWNER = "111111";
const SESSION = "0b6c5a4e-1f2d-4c3b-9a8e-7d6c5b4a3f2e";
const TODAY = "2026-11-29";

function baseCard(over: Partial<Card> = {}): Card {
  return {
    kind: "session", session_id: SESSION, day: TODAY, is_today: true, visitor_no: 3, used: 5, allowed: 20,
    recent: ["What is FPS-Mutation?"], request: "none", card_message_id: null, ping_message_id: null,
    month_used: 40, monthly_budget: 3000, ...over,
  };
}

/** A fake world: one card row, the grants it received, and every Discord call. */
function world(card: Card) {
  const calls: { method: string; path: string; body?: any }[] = [];
  const grants: unknown[] = [];
  let nextId = 1000;
  const deps: Deps = {
    ownerId: OWNER,
    channelId: "333",
    sleep: async () => {},
    rpc: async (name, p: any) => {
      if (name === "desk_card") return structuredClone(card);
      if (name === "desk_claim_card") {
        if (card.card_message_id) return false;
        card.card_message_id = "posting:1";
        return true;
      }
      if (name === "desk_set_messages") {
        if (p.p_card) card.card_message_id = p.p_card;
        if (p.p_ping !== null && p.p_ping !== undefined) card.ping_message_id = p.p_ping || null;
        return null;
      }
      if (name === "desk_grant") {
        grants.push([p.p_action, p.p_amount]);
        if (p.p_action === "add") card.allowed = (card.allowed ?? 0) + p.p_amount;
        if (p.p_action === "unlimited") card.allowed = null;
        card.request = p.p_action === "deny" ? "denied" : "none";
        return "ok";
      }
      throw new Error(`unexpected rpc ${name}`);
    },
    discord: async (method, path, body) => {
      calls.push({ method, path, body });
      return { status: method === "DELETE" ? 204 : 200, data: { id: String(nextId++) } };
    },
  };
  return { deps, calls, grants, card };
}

function press(id: string, user = OWNER) {
  return { type: 3, member: { user: { id: user } }, data: { custom_id: id } };
}

// --- rendering ------------------------------------------------------------------------------------
Deno.test("visitor text is inert: no backticks, hidden characters or newlines, capped", () => {
  eq(inert("hi `@everyone`‮​\nthere"), "hi ˋ@everyoneˋ there");
  assert(inert("x".repeat(500)).length === 200);
  eq(inert(""), "(empty)");
});

Deno.test("a card shows the count, the questions in one code block and the budget", () => {
  const text = cardContent(baseCard({ recent: ["```break``` @everyone", "second"] }));
  assert(text.includes("**Visitor 3** is chatting · 5 of 20 messages used today"));
  assert(text.includes("This month: 40 of 3,000"));
  assert(text.split("```").length === 3, "exactly one code block");
  const outside = text.split("```text\n")[0] + text.split("\n```").slice(-1)[0];
  assert(!outside.includes("@everyone"));
});

Deno.test("buttons: +10 +25 +50 Unlimited Custom, and No only when they asked", () => {
  const labels = (c: Card) => (cardComponents(c) as any[]).flatMap((r) => r.components.map((b: any) => b.label));
  eq(labels(baseCard()), ["+10", "+25", "+50", "Unlimited today", "Custom…"]);
  eq(labels(baseCard({ request: "pending" })), ["+10", "+25", "+50", "Unlimited today", "Custom…", "No"]);
  eq(labels(baseCard({ allowed: null })), ["Back to normal limit"]);
  eq(labels(baseCard({ is_today: false, request: "pending" })), []);
  eq(labels(baseCard({ kind: "global", session_id: null, request: "pending" })), ["Yes, +50", "Yes, +100", "Custom…", "No"]);
});

Deno.test("button ids round-trip and stay under Discord's 100 characters", () => {
  const id = customId("a10", baseCard({ session_id: "a".repeat(64) }));
  assert(id.length <= 100);
  eq(parseId(id), { prefix: "vd", action: "a10", kind: "session", session: "a".repeat(64), day: TODAY });
  eq(parseId("vd:a10:s:bad id!:2026-11-29"), null);
  eq(parseId("vd:a10:g:" + SESSION + ":2026-11-29"), null);
});

// --- drawing cards (the trigger) --------------------------------------------------------------------
Deno.test("the first event posts the card with no pings allowed", async () => {
  const w = world(baseCard());
  eq(await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY }), "posted");
  eq(w.calls.map((c) => c.method), ["POST"]);
  eq(w.calls[0].body.allowed_mentions, { parse: [] });
  eq(w.card.card_message_id, "1000");
});

Deno.test("later events edit the same card", async () => {
  const w = world(baseCard({ card_message_id: "77" }));
  await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY });
  eq(w.calls.map((c) => [c.method, c.path]), [["PATCH", "/channels/333/messages/77"]]);
});

Deno.test("a request pings the owner once, as a reply that may mention only the owner", async () => {
  const w = world(baseCard({ card_message_id: "77", request: "pending" }));
  await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY, ping: true });
  await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY, ping: true });
  const pings = w.calls.filter((c) => c.method === "POST");
  eq(pings.length, 1);
  assert(pings[0].body.content.startsWith(`<@${OWNER}> 🙋 Visitor 3 wants more messages`));
  eq(pings[0].body.allowed_mentions, { users: [OWNER] });
  eq(pings[0].body.message_reference.message_id, "77");
});

Deno.test("after a decision the ping message is deleted", async () => {
  const w = world(baseCard({ card_message_id: "77", ping_message_id: "88", request: "none" }));
  await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY });
  assert(w.calls.some((c) => c.method === "DELETE" && c.path.endsWith("/88")));
  eq(w.card.ping_message_id, null);
});

Deno.test("a card deleted by hand is posted again", async () => {
  const w = world(baseCard({ card_message_id: "77" }));
  const discord = w.deps.discord;
  w.deps.discord = async (m, p, b) => (m === "PATCH" ? { status: 404, data: null } : discord(m, p, b));
  eq(await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY }), "reposted");
});

Deno.test("while another call is posting, the ping still goes out afterwards", async () => {
  const w = world(baseCard({ card_message_id: "posting:1", request: "pending" }));
  let waits = 0;
  w.deps.sleep = async () => { if (++waits === 2) w.card.card_message_id = "77"; };
  const out = await drawCard(w.deps, { desk: "session", session_id: SESSION, day: TODAY, ping: true });
  assert(out.startsWith("updated after waiting"), out);
  assert(w.calls.some((c) => c.method === "POST" && c.body.allowed_mentions?.users), "pinged");
});

Deno.test("bad events are refused", async () => {
  const w = world(baseCard());
  eq(await drawCard(w.deps, { desk: "session", session_id: "bad id", day: TODAY }), "bad session");
  eq(await drawCard(w.deps, { desk: "session", session_id: SESSION, day: "today" }), "bad day");
  eq(w.calls.length, 0);
});

// --- the owner's buttons --------------------------------------------------------------------------------
Deno.test("+25 grants 25 and updates the card in place", async () => {
  const w = world(baseCard({ card_message_id: "77", request: "pending" }));
  const res: any = await handleComponent(w.deps, press(customId("a25", w.card)));
  eq(w.grants, [["add", 25]]);
  eq(res.type, 7);
  assert(res.data.content.includes("5 of 45"));
  eq(res.data.allowed_mentions, { parse: [] });
});

Deno.test("Unlimited today and No", async () => {
  let w = world(baseCard());
  await handleComponent(w.deps, press(customId("unl", w.card)));
  eq(w.grants, [["unlimited", null]]);
  w = world(baseCard({ request: "pending" }));
  const res: any = await handleComponent(w.deps, press(customId("no", w.card)));
  eq(w.grants, [["deny", null]]);
  assert(res.data.content.includes("You said no"));
});

Deno.test("only the owner can press", async () => {
  const w = world(baseCard());
  const res: any = await handleComponent(w.deps, press(customId("a50", w.card), "999"));
  eq(w.grants, []);
  eq(res.data.flags, 64);
});

Deno.test("Custom opens a form; the form grants the typed number", async () => {
  const w = world(baseCard());
  const modal: any = await handleComponent(w.deps, press(customId("cus", w.card)));
  eq(modal.type, 9);
  const formId = modal.data.custom_id;
  assert(formId.startsWith("vdm:"));
  const submit = (value: string) => ({
    type: 5, member: { user: { id: OWNER } },
    data: { custom_id: formId, components: [{ type: 1, components: [{ type: 4, custom_id: "amount", value }] }] },
  });
  const res: any = await handleModal(w.deps, submit("15"));
  eq(w.grants, [["add", 15]]);
  eq(res.type, 7);
  for (const bad of ["0", "1001", "abc", "2.5", ""]) {
    const r: any = await handleModal(w.deps, submit(bad));
    eq(r.data.flags, 64);
  }
  eq(w.grants.length, 1);
});

Deno.test("the newer form layout (label component) is read too", async () => {
  const w = world(baseCard());
  const id = customId("amt", w.card).replace(/^vd:/, "vdm:");
  await handleModal(w.deps, {
    type: 5, member: { user: { id: OWNER } },
    data: { custom_id: id, components: [{ type: 18, component: { type: 4, custom_id: "amount", value: "7" } }] },
  });
  eq(w.grants, [["add", 7]]);
});

Deno.test("site-wide card: +100 and its buttons", async () => {
  const w = world(baseCard({ kind: "global", session_id: null, used: 200, allowed: 200, request: "pending" }));
  assert(cardContent(w.card).includes("all visitors"));
  await handleComponent(w.deps, press(customId("a100", w.card)));
  eq(w.grants, [["add", 100]]);
  const bad: any = await handleComponent(w.deps, press(customId("unl", w.card)));
  eq(bad.data.flags, 64);
});

Deno.test("an unlimited visitor can be put back on the normal limit", async () => {
  const w = world(baseCard({ allowed: null }));
  const grant = w.deps.rpc;
  w.deps.rpc = async (name, p: any) => {
    if (name === "desk_grant" && p.p_action === "limit") { w.grants.push(["limit", null]); w.card.allowed = 20; return "ok"; }
    return grant(name, p);
  };
  const res: any = await handleComponent(w.deps, press(customId("lim", w.card)));
  eq(w.grants, [["limit", null]]);
  const labels = res.data.components.flatMap((r: any) => r.components.map((b: any) => b.label));
  eq(labels, ["+10", "+25", "+50", "Unlimited today", "Custom…"]);
});

Deno.test("every decision carries a private confirmation", async () => {
  const w = world(baseCard({ request: "pending" }));
  const res: any = await handleComponent(w.deps, press(customId("a25", w.card)));
  eq(res.note, "✅ Allowed 25 more messages today for Visitor 3.");
});
