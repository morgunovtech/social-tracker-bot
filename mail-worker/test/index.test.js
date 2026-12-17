import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { htmlToText, recipientIn, senderAllowed } from "../src/index.js";

class MemoryKV {
  constructor() {
    this.store = new Map();
    this.ttl = new Map();
  }
  async put(key, value, options = {}) {
    this.store.set(key, value);
    this.ttl.set(key, options.expirationTtl);
  }
  async get(key) {
    return this.store.get(key) ?? null;
  }
  async delete(key) {
    this.store.delete(key);
  }
  async list({ prefix, limit }) {
    const keys = [...this.store.keys()].filter((k) => k.startsWith(prefix)).sort().slice(0, limit);
    return { keys: keys.map((name) => ({ name })) };
  }
}

function envWith(extra = {}) {
  return { EVENTS: new MemoryKV(), TOKEN: "s3cret", ALLOWED_SENDERS: "me@gmail.com", ...extra };
}

const RAW = [
  "From: Google <no-reply@accounts.google.com>",
  "To: me@gmail.com",
  "Subject: =?UTF-8?B?0J7Qv9C+0LLQtdGJ0LXQvdC40LUg0YHQuNGB0YLQtdC80Ysg0LHQtdC30L7Qv9Cw0YHQvdC+0YHRgtC4?=",
  "Content-Type: text/html; charset=utf-8",
  "",
  "<p>Выполнен вход в аккаунт</p><style>p{}</style><p>с нового устройства &amp; браузера</p>",
].join("\r\n");

function emailMessage(raw, envelopeFrom = "me+caf_=bot=example.com@gmail.com", envelopeTo = "bot@example.com") {
  const rejected = [];
  return {
    from: envelopeFrom,
    to: envelopeTo,
    raw: new Response(raw).body,
    setReject: (reason) => rejected.push(reason),
    rejected,
  };
}

function request(method, path, { token = "s3cret", body } = {}) {
  return new Request(`https://mail.example${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

test("stores a parsed mail and serves it oldest first", async () => {
  const env = envWith();
  await worker.email(emailMessage(RAW), env);
  await new Promise((resolve) => setTimeout(resolve, 5)); // keys order by millisecond
  await worker.email(emailMessage(RAW.replace("accounts.google.com", "linkedin.com")), env);

  const res = await worker.fetch(request("GET", "/events"), env);
  assert.equal(res.status, 200);
  const { events } = await res.json();
  assert.equal(events.length, 2);
  assert.equal(events[0].from, "no-reply@accounts.google.com");
  assert.equal(events[0].subject, "Оповещение системы безопасности");
  assert.match(events[0].text, /Выполнен вход в аккаунт\s+с нового устройства & браузера/);
  assert.ok(events[0].id < events[1].id);
  assert.equal([...env.EVENTS.ttl.values()][0], 14 * 24 * 3600);
});

test("a failed KV write leaves the handler, so the sender delivers the mail again", async () => {
  // Cloudflare turns an error that leaves email() into a temporary 4xx for the
  // sending server. A handler that swallowed it would accept the mail and lose it.
  class FullKV extends MemoryKV {
    async put() {
      throw new Error("KV put() limit exceeded for the day.");
    }
  }
  const env = envWith({ EVENTS: new FullKV() });
  const message = emailMessage(RAW);
  await assert.rejects(() => worker.email(message, env), /limit exceeded/);
  // Not a permanent rejection either: setReject() would make the sender give up.
  assert.deepEqual(message.rejected, []);

  // The same mail, delivered again once writes work, is stored as usual.
  env.EVENTS = new MemoryKV();
  await worker.email(emailMessage(RAW), env);
  const { events } = await (await worker.fetch(request("GET", "/events"), env)).json();
  assert.equal(events.length, 1);
});

test("ack deletes only event keys", async () => {
  const env = envWith();
  await worker.email(emailMessage(RAW), env);
  await env.EVENTS.put("other", "keep");
  const { events } = await (await worker.fetch(request("GET", "/events"), env)).json();

  const res = await worker.fetch(request("POST", "/events/ack", { body: { ids: [events[0].id, "other"] } }), env);
  assert.deepEqual(await res.json(), { deleted: 1 });
  assert.deepEqual([...env.EVENTS.store.keys()], ["other"]);
});

test("requests without the token are refused", async () => {
  const env = envWith();
  assert.equal((await worker.fetch(request("GET", "/events", { token: "wrong" }), env)).status, 401);
  const noSecret = envWith({ TOKEN: "" });
  assert.equal((await worker.fetch(request("GET", "/events", { token: "" }), noSecret)).status, 401);
  assert.equal((await worker.fetch(request("GET", "/nope"), env)).status, 404);
});

test("allowlist matches the forwarding mailbox without its +tag", async () => {
  assert.ok(senderAllowed("me+caf_=bot=example.com@gmail.com", "me@gmail.com"));
  assert.ok(!senderAllowed("anyone@example.com", ""));          // an empty list fails closed
  assert.ok(!senderAllowed("", "me@gmail.com"));
  assert.ok(!senderAllowed("attacker@evil.example", "me@gmail.com, you@proton.me"));

  const env = envWith({ ALLOWED_SENDERS: "me@gmail.com" });
  const message = emailMessage(RAW, "attacker@evil.example");
  await worker.email(message, env);
  assert.deepEqual(message.rejected, ["Sender not allowed"]);
  assert.equal(env.EVENTS.store.size, 0);
});

test("Gmail's forwarding confirmation passes the allowlist, a lookalike doesn't", async () => {
  const confirmation = RAW.replace("Google <no-reply@accounts.google.com>", "forwarding-noreply@google.com");
  const env = envWith({ ALLOWED_SENDERS: "me@gmail.com" });

  await worker.email(emailMessage(confirmation, "bounce-123@bounces.google.com"), env);
  assert.equal(env.EVENTS.store.size, 1);

  const spoofed = emailMessage(confirmation, "forwarding-noreply@google.com.evil.example");
  await worker.email(spoofed, env);
  assert.deepEqual(spoofed.rejected, ["Sender not allowed"]);
});

test("html is reduced to text", () => {
  assert.equal(htmlToText("<div>a<br>b</div><script>x()</script>&lt;c&gt;"), "a\nb\n <c>");
  // A tag ends at the next "<" or ">": a run of unclosed "<" costs linear time.
  assert.equal(htmlToText("1 <<b>2</b>"), "1 < 2");
  assert.equal(htmlToText("<".repeat(200000)), "<".repeat(200000));
});

test("style and script blocks are cut in one pass", () => {
  assert.equal(htmlToText("a<STYLE type=x>p{}</style>b<script>1</Script>c"), "a b c");
  // The first closing tag ends the block; a block of the other kind inside it goes too.
  assert.equal(htmlToText("a<style><script></style>b</script>c"), "a b c");
  // An opener without its closing tag stays as text, and a later closed block of the other kind is still cut.
  assert.equal(htmlToText("a<style b<script>x</script>c"), "a<style b c");
  assert.equal(htmlToText("a</style><style>b"), "a b");
  // Thousands of unclosed openers: the old pattern rescanned the mail from each one (minutes at this size).
  const unclosed = "<style<script".repeat(100000);
  const started = performance.now();
  assert.equal(htmlToText(unclosed), unclosed);
  assert.ok(performance.now() - started < 2000, "htmlToText is not linear on unclosed <style / <script");
});

test("mail to the inbox address is marked for 📥 Входящие, with whom to answer", async () => {
  const env = envWith({ INBOX_TO: "Inbox@example.com, other@example.com" });
  const raw = RAW.replace("Content-Type", "Reply-To: Anna <anna@example.org>\r\nContent-Type");
  await worker.email(emailMessage(raw, "me@gmail.com", "inbox@example.com"), env);
  await new Promise((resolve) => setTimeout(resolve, 5));
  await worker.email(emailMessage(RAW, "me@gmail.com", "bot@example.com"), env);

  const { events } = await (await worker.fetch(request("GET", "/events"), env)).json();
  assert.equal(events[0].kind, "inbox");
  assert.equal(events[0].reply_to, "anna@example.org");
  assert.equal(events[1].kind, undefined);
  assert.equal(events[1].reply_to, undefined);
});

test("recipientIn: case and spaces do not matter, an empty list matches nothing", () => {
  assert.ok(recipientIn("INBOX@example.com", " inbox@example.com ,x@y.z"));
  assert.ok(!recipientIn("inbox@example.com", ""));
  assert.ok(!recipientIn("", "inbox@example.com"));
  assert.ok(!recipientIn(undefined, undefined));
});
