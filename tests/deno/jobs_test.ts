// Tests for the job offers cards (supabase/functions/power-switch/jobs.ts).
// Run:  npx --yes deno@2 test tests/deno/
import { type Deps, inertBlock } from "../../supabase/functions/power-switch/desk.ts";
import { lineContent } from "../../supabase/functions/power-switch/live.ts";
import {
  drawJob, handleJobComponent, jobCard, jobId, type JobOffer, parseJobId,
} from "../../supabase/functions/power-switch/jobs.ts";

function assert(cond: unknown, msg = "assertion failed"): asserts cond {
  if (!cond) throw new Error(msg);
}
function eq(a: unknown, b: unknown) {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`);
}

const OWNER = "111111";
function offer(over: Partial<JobOffer> = {}): JobOffer {
  return {
    id: 7, session_id: "0b6c5a4e-1f2d-4c3b-9a8e-7d6c5b4a3f2e", day: "2026-11-30", scope: "Unity intern.\nC# needed.",
    company: "ABC Games", role: "Unity intern", kind: "internship", contact: "hr@example.com", status: "new",
    message_id: null, visitor_no: 12, name: "Sarah", ...over,
  };
}

function world(start: JobOffer | null, discordStatus = 200) {
  let job = start;
  const calls: { method: string; path: string; body?: any }[] = [];
  const deps: Deps = {
    ownerId: OWNER, channelId: "333", sleep: async () => {},
    rpc: async (name, p: any) => {
      if (name === "job_claim") {
        if (!job || job.message_id) return null;
        job.message_id = "posting:1";
        return structuredClone(job);
      }
      if (name === "job_posted") { job!.message_id = p.p_message || null; return null; }
      if (name === "job_decide") { if (job) job.status = p.p_status; return structuredClone(job); }
      if (name === "job_delete") { const m = job ? job.message_id ?? "" : null; job = null; return m; }
      throw new Error(`unexpected rpc ${name}`);
    },
    discord: async (method, path, body) => {
      calls.push({ method, path, body });
      return { status: discordStatus, data: { id: "9000" } };
    },
  };
  return { deps, calls, get job() { return job; } };
}
const press = (action: string, user = OWNER, id = 7) =>
  ({ type: 3, member: { user: { id: user } }, data: { custom_id: jobId(action, id) } });

Deno.test("a new offer posts one card that pings only the owner, once", async () => {
  const w = world(offer());
  eq(await drawJob(w.deps, { id: 7 }), "posted");
  eq(await drawJob(w.deps, { id: 7 }), "already posted");
  eq(w.calls.map((c) => [c.method, c.path]), [["POST", "/channels/333/messages"]]);
  eq(w.calls[0].body.allowed_mentions, { parse: [], users: [OWNER] });
  assert(w.calls[0].body.content.startsWith(`<@${OWNER}> 💼 **Visitor 12 (Sarah) sent you an internship**`));
  eq(w.job!.message_id, "9000");
});

Deno.test("a failed post is let go, so a later event can post it", async () => {
  const w = world(offer(), 500);
  eq(await drawJob(w.deps, { id: 7 }), "post failed (500)");
  eq(w.job!.message_id, null);
});

Deno.test("bad events do nothing", async () => {
  const w = world(offer());
  for (const id of [0, -1, "x", null, 1.5]) eq(await drawJob(w.deps, { id }), "bad job");
  eq(w.calls.length, 0);
});

Deno.test("everything typed is inert: one code block each, no pings, no links", () => {
  const evil = "```js\n@everyone <@1> [x](http://evil.example)```";
  const card = jobCard(offer({ scope: evil, contact: evil, company: evil, role: evil, name: evil }), OWNER) as any;
  eq(card.embeds[0].description.split("```").length, 3);
  eq(card.embeds[0].fields[0].value.split("```").length, 3);
  assert(!card.content.includes("@everyone") && !card.content.includes("<@1>") && !card.content.includes("](") && !card.content.includes("://"));
});

Deno.test("the longest offer fits Discord's limits", () => {
  const x = (n: number) => "x".repeat(n);
  const card = jobCard(offer({ scope: x(4000), contact: x(200), company: x(100), role: x(100), name: x(60) }), OWNER) as any;
  const e = card.embeds[0];
  assert(card.content.length <= 2000 && e.description.length <= 4096 && e.fields[0].value.length <= 1024);
  assert(e.description.length + e.fields[0].value.length + e.fields[0].name.length <= 6000);
  assert(jobId("delok", 999999999999999).length <= 100);
});

Deno.test("line breaks of a scope stay, hidden characters go", () => {
  eq(inertBlock("a\r\nb​\n\n\n\nc`", 100), "a\nb\n\ncˋ");
  eq(inertBlock("x".repeat(10), 5), "xxxx…");
});

Deno.test("a long job match line fits in one thread message", () => {
  assert(lineContent({ id: 1, role: "visitor", text: "y".repeat(1800) } as any).length <= 2000);
});

Deno.test("Interested / Not now change only the card, and ping nobody", async () => {
  const w = world(offer({ message_id: "9000" }));
  const r = await handleJobComponent(w.deps, press("int")) as any;
  eq(r.type, 7);
  assert(r.data.content.includes("You are interested") && !r.data.content.includes(`<@${OWNER}>`));
  eq(r.data.allowed_mentions, { parse: [] });
  eq(r.data.embeds.length, 1);
  eq(r.data.components[0].components.map((b: any) => b.disabled), [true, false, false]);
  await handleJobComponent(w.deps, press("not"));
  eq(w.job!.status, "not_now");
  eq(w.calls.length, 0);
});

Deno.test("Delete asks first, then removes the row and the card", async () => {
  const w = world(offer({ message_id: "9000" }));
  const ask = await handleJobComponent(w.deps, press("del")) as any;
  eq([ask.type, ask.data.flags], [4, 64]);
  eq((await handleJobComponent(w.deps, press("keep")) as any).data.content.startsWith("👍"), true);
  assert(w.job !== null);
  const done = await handleJobComponent(w.deps, press("delok")) as any;
  assert(w.job === null && done.data.content.includes("Deleted"));
  eq(w.calls.map((c) => [c.method, c.path]), [["DELETE", "/channels/333/messages/9000"]]);
  assert((await handleJobComponent(w.deps, press("delok")) as any).data.content.includes("no longer exists"));
  assert((await handleJobComponent(w.deps, press("int")) as any).data.content.includes("no longer exists"));
});

Deno.test("a card Discord won't remove is said so", async () => {
  const w = world(offer({ message_id: "9000" }), 403);
  assert((await handleJobComponent(w.deps, press("delok")) as any).data.content.includes("by hand"));
});

Deno.test("only the owner, and only real buttons", async () => {
  const w = world(offer({ message_id: "9000" }));
  for (const a of ["int", "not", "del", "delok", "keep"]) {
    assert((await handleJobComponent(w.deps, press(a, "999")) as any).data.content.startsWith("Only the owner"));
  }
  eq(w.job!.status, "new");
  for (const bad of ["vj:int:0", "vj:int:abc", "vj:int:1:2", "vd:int:1", "", "vj::1"]) eq(parseJobId(bad), null);
});
