// Tests for the live chat view (supabase/functions/power-switch/live.ts).
// Run:  npx --yes deno@2 test tests/deno/
import type { Deps } from "../../supabase/functions/power-switch/desk.ts";
import {
  drawLive, handleLiveComponent, handleLiveModal, headerComponents, headerContent, lineContent, type LiveInfo, liveId,
  parseLiveId,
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

function world(over: Partial<LiveInfo> = {}, lines: { id: number; role: string; text: string }[] = []) {
  const li: LiveInfo = {
    session_id: S, day: DAY, visitor_no: 4, thread_id: null, taken_over: false, is_today: true,
    live_channel_id: "555", ...over,
  };
  const queue = [...lines];
  const calls: { method: string; path: string; body?: any }[] = [];
  const owner: unknown[] = [];
  const posted: unknown[] = [];
  let next = 9000;
  const deps: Deps = {
    ownerId: OWNER, channelId: "333", sleep: async () => {},
    rpc: async (name, p: any) => {
      if (name === "live_info") return structuredClone(li);
      if (name === "live_claim_thread") {
        if (li.thread_id) return false;
        li.thread_id = "making:1";
        return true;
      }
      if (name === "live_set_thread") { li.thread_id = p.p_thread || null; return null; }
      if (name === "live_claim") return queue.splice(0, queue.length);
      if (name === "live_posted") { posted.push([p.p_ids, p.p_message]); return null; }
      if (name === "live_delete") { owner.push(["delete", null]); const tid = li.thread_id; li.thread_id = null; return tid ?? ""; }
      if (name === "live_owner") {
        owner.push([p.p_action, p.p_text]);
        if (p.p_action === "take" || p.p_action === "reply") li.taken_over = true;
        if (p.p_action === "back") li.taken_over = false;
        return "ok";
      }
      throw new Error(`unexpected rpc ${name}`);
    },
    discord: async (method, path, body) => {
      calls.push({ method, path, body });
      return { status: 200, data: { id: String(next++) } };
    },
  };
  return { deps, calls, owner, posted, li, queue };
}

const press = (id: string, user = OWNER) => ({ type: 3, member: { user: { id: user } }, data: { custom_id: id } });

Deno.test("the first line makes a header in #twin-live with a thread, then posts in order", async () => {
  const w = world({}, [{ id: 1, role: "visitor", text: "hi `@everyone`" }, { id: 2, role: "bot", text: "Hello!" }]);
  eq(await drawLive(w.deps, { session_id: S, day: DAY }), "posted 2");
  eq(w.calls.map((c) => [c.method, c.path]), [
    ["POST", "/channels/555/messages"],              // header
    ["POST", "/channels/555/messages/9000/threads"], // the thread on it
    ["PATCH", "/channels/555/messages/9000"],        // header redrawn
    ["POST", "/channels/9000/messages"],             // visitor line
    ["POST", "/channels/9000/messages"],             // bot line
  ]);
  eq(w.li.thread_id, "9000");
  assert(w.calls[3].body.content.includes("ˋ@everyoneˋ") && w.calls[3].body.content.includes("```text"));
  assert(w.calls.every((c) => !c.body?.allowed_mentions || c.body.allowed_mentions.parse.length === 0), "no pings");
  eq(w.posted.length, 2);
});

Deno.test("later lines go into the existing thread", async () => {
  const w = world({ thread_id: "777" }, [{ id: 5, role: "visitor", text: "next" }]);
  await drawLive(w.deps, { session_id: S, day: DAY });
  eq(w.calls.map((c) => c.path), ["/channels/555/messages/777", "/channels/777/messages"]);
});

Deno.test("header buttons follow the takeover state", () => {
  const labels = (li: Partial<LiveInfo>) => (headerComponents({
    session_id: S, day: DAY, visitor_no: 1, thread_id: "1", taken_over: false, is_today: true, live_channel_id: "5", ...li,
  }) as any[]).flatMap((r) => r.components.map((b: any) => b.label));
  eq(labels({}), ["Take over", "Reply…", "Delete chat…"]);
  eq(labels({ taken_over: true }), ["Reply…", "Hand back to the bot", "Delete chat…"]);
  eq(labels({ ended: true }), ["Reply…", "Delete chat…"]);
  eq(labels({ is_today: false }), ["Delete chat…"]);
});

Deno.test("line formats: the visitor's words are inert", () => {
  assert(lineContent({ id: 1, role: "visitor", text: "```x``` <@1>" } as any).split("```").length === 3);
  assert(lineContent({ id: 1, role: "owner", text: "Hi" } as any).startsWith("🙋 **You:**"));
  assert(lineContent({ id: 1, role: "system", text: "Gui has joined the chat." } as any).startsWith("ℹ️"));
});

Deno.test("ids round-trip and stay short", () => {
  const id = liveId("take", { session_id: "a".repeat(64), day: DAY });
  assert(id.length <= 100);
  eq(parseLiveId(id), { prefix: "vl", action: "take", session: "a".repeat(64), day: DAY });
  eq(parseLiveId("vl:take:bad id:2026-11-29"), null);
});

Deno.test("Take over and Hand back update the header in place", async () => {
  const w = world({ thread_id: "777" });
  let res: any = await handleLiveComponent(w.deps, press(liveId("take", w.li)));
  eq(w.owner, [["take", null]]);
  eq(res.type, 7);
  assert(res.data.content.includes("You have taken over"));
  res = await handleLiveComponent(w.deps, press(liveId("back", w.li)));
  assert(res.data.content.includes("The bot is answering"));
});

Deno.test("Reply opens a form; sending it reaches the visitor and takes over", async () => {
  const w = world({ thread_id: "777" });
  const modal: any = await handleLiveComponent(w.deps, press(liveId("reply", w.li)));
  eq(modal.type, 9);
  const res: any = await handleLiveModal(w.deps, {
    type: 5, member: { user: { id: OWNER } },
    data: { custom_id: modal.data.custom_id, components: [{ type: 1, components: [{ type: 4, custom_id: "message", value: "  Hi, Gui here!  " }] }] },
  });
  eq(w.owner, [["reply", "Hi, Gui here!"]]);
  eq(res.type, 7);
  const empty: any = await handleLiveModal(w.deps, {
    type: 5, member: { user: { id: OWNER } },
    data: { custom_id: modal.data.custom_id, components: [{ type: 1, components: [{ type: 4, custom_id: "message", value: "  " }] }] },
  });
  eq(empty.data.flags, 64);
  eq(w.owner.length, 1);
});

Deno.test("only the owner can take over or reply", async () => {
  const w = world({ thread_id: "777" });
  const res: any = await handleLiveComponent(w.deps, press(liveId("take", w.li), "999"));
  eq(res.data.flags, 64);
  eq(w.owner, []);
});

Deno.test("no live channel set: nothing is posted", async () => {
  const w = world({ live_channel_id: null }, [{ id: 1, role: "visitor", text: "hi" }]);
  eq(await drawLive(w.deps, { session_id: S, day: DAY }), "no live channel");
  eq(w.calls.length, 0);
});

Deno.test("take over and reply confirm privately", async () => {
  const w = world({ thread_id: "777" });
  const take: any = await handleLiveComponent(w.deps, press(liveId("take", w.li)));
  assert(take.note.startsWith("✅ You've taken over"));
  const modal: any = await handleLiveComponent(w.deps, press(liveId("reply", w.li)));
  const sent: any = await handleLiveModal(w.deps, {
    type: 5, member: { user: { id: OWNER } },
    data: { custom_id: modal.data.custom_id, components: [{ type: 1, components: [{ type: 4, custom_id: "message", value: "Hi" }] }] },
  });
  assert(sent.note.startsWith("✅ Sent."));
});

Deno.test("an ended chat says it is saved, and notes are the owner's", () => {
  const li: LiveInfo = { session_id: S, day: DAY, visitor_no: 2, thread_id: "1", taken_over: false, is_today: true,
    live_channel_id: "5", ended: true };
  const header = headerContent(li);
  assert(header.includes("Chat ended") && header.includes("nothing is deleted unless"));
  assert(lineContent({ id: 1, role: "note", text: "💤 No messages for 20 minutes" } as any).startsWith("🗒️"));
});

Deno.test("Delete chat asks first; Keep deletes nothing; Yes deletes the lines, thread and header", async () => {
  const w = world({ thread_id: "777" });
  const ask: any = await handleLiveComponent(w.deps, press(liveId("del", w.li)));
  eq(ask.data.flags, 64);
  const ids = ask.data.components[0].components.map((b: any) => b.custom_id);
  const keep: any = await handleLiveComponent(w.deps, press(ids[1]));
  assert(keep.data.content.startsWith("👍 Kept"));
  eq(w.owner, []);
  const done: any = await handleLiveComponent(w.deps, press(ids[0]));
  eq(w.owner, [["delete", null]]);
  eq(w.calls.filter((c) => c.method === "DELETE").map((c) => c.path), ["/channels/777", "/channels/555/messages/777"]);
  assert(done.data.content.startsWith("🗑️ Chat deleted"));
});

Deno.test("deleting needs the owner", async () => {
  const w = world({ thread_id: "777" });
  const res: any = await handleLiveComponent(w.deps, press(liveId("delok", w.li), "999"));
  eq(res.data.flags, 64);
  eq(w.owner, []);
});

Deno.test("the header shows the idle minutes", () => {
  const li: LiveInfo = { session_id: S, day: DAY, visitor_no: 2, thread_id: "1", taken_over: true, is_today: true,
    live_channel_id: "5" };
  assert(headerContent(li).includes("after 10 quiet minutes"));
  assert(headerContent({ ...li, idle_minutes: 15 }).includes("after 15 quiet minutes"));
});

Deno.test("a deleted or empty chat never gets a new header or thread", async () => {
  const w = world({ thread_id: null, ended: true }, []); // what Delete chat leaves behind
  eq(await drawLive(w.deps, { session_id: S, day: DAY }), "nothing to post");
  eq(w.calls.length, 0);
});

Deno.test("a typed name shows on the header and renames the thread once", async () => {
  const w = world({ thread_id: "777", name: "Sarah", company: "ABC Games", visits: 2 });
  await drawLive(w.deps, { session_id: S, day: DAY, rename: true });
  assert(w.calls[0].body.content.includes("**Visitor 4 (Sarah, ABC Games)**") && w.calls[0].body.content.includes("visit 2"));
  eq([w.calls[1].path, w.calls[1].body], ["/channels/777", { name: `Visitor 4 (Sarah, ABC Games) · ${DAY}` }]);
  await drawLive(w.deps, { session_id: S, day: DAY });
  eq(w.calls.filter((c) => c.path === "/channels/777").length, 1);
});

Deno.test("a name typed before the first line creates no thread", async () => {
  const w = world({ name: "Sarah" });
  eq(await drawLive(w.deps, { session_id: S, day: DAY, rename: true }), "nothing to post");
  eq(w.calls.length, 0);
});
