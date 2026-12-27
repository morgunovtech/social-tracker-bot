// update.sh against a fake wrangler: what it uploads, what it refuses, and
// that neither the KV id nor the senders reach the terminal or the checkout.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const WORKER = join(dirname(fileURLToPath(import.meta.url)), "..");
const KV_ID = "0123456789abcdef0123456789abcdef";
const SENDERS = "owner@example.com, second@example.com";
const INBOX = "inbox@example.com";
const NOTE = '{"key":"abc-def"}\nghi-jkl "mno-pqr"';

const version = ({ senders = SENDERS, events = KV_ID, token = true, extra = [] } = {}) =>
  JSON.stringify({
    resources: {
      bindings: [
        { name: "ALLOWED_SENDERS", type: "plain_text", text: senders },
        { name: "INBOX_TO", type: "plain_text", text: INBOX },
        { name: "EVENTS", type: "kv_namespace", namespace_id: events },
        ...extra,
        ...(token ? [{ name: "TOKEN", type: "secret_text" }] : []),
      ],
    },
  });

const status = (id) => JSON.stringify({ versions: [{ version_id: id, percentage: 100 }] });

// A fake npx / npm / curl first in PATH. `wrangler deploy` saves the config it
// was given and, like the real one, prints the binding with its id and, before
// an upload, the variables the config leaves out.
const NPX = `#!/bin/sh
[ "$1" = "--yes" ] && shift
[ "$1" = "wrangler" ] || exit 9
shift
echo "$*" >>"$FAKE/calls"
case "$1 $2" in
  "deployments status")
    if [ -f "$FAKE/deployed" ]; then cat "$FAKE/status-after.json"; else cat "$FAKE/status-before.json"; fi ;;
  "versions view") cat "$FAKE/version-$3.json" ;;
  "deploy --keep-vars")
    cp wrangler.toml "$FAKE/config.toml"
    echo "env.EVENTS ($(sed -n 's/^id = "\\(.*\\)"$/\\1/p' wrangler.toml))  KV Namespace"
    if [ "\${3:-}" != "--dry-run" ]; then
      echo "  -    ALLOWED_SENDERS: \\"${SENDERS}\\""
      echo "  -    INBOX_TO: \\"${INBOX}\\""
      echo "  -    first of them: ${SENDERS.split(",")[0]}"
      cat "$FAKE/variables"
      if [ -f "$FAKE/fails" ]; then exit 1; fi
      : >"$FAKE/deployed"
      echo "  https://socialbot-mail.example.workers.dev"
    fi ;;
  *) exit 9 ;;
esac
`;

function run(args, { before = version(), after = version(), http = "401", fails = false, variables = "" } = {}) {
  const fake = mkdtempSync(join(tmpdir(), "update-test-"));
  const put = (name, text, mode) => {
    writeFileSync(join(fake, name), text);
    if (mode) chmodSync(join(fake, name), mode);
  };
  put("npx", NPX, 0o755);
  put("npm", "#!/bin/sh\nexit 0\n", 0o755);
  put("curl", `#!/bin/sh\nprintf '%s' "${http}"\n`, 0o755);
  put("status-before.json", status("v-old"));
  put("status-after.json", status("v-new"));
  if (fails) put("fails", "");
  put("variables", variables);
  put("version-v-old.json", before);
  put("version-v-new.json", after);
  try {
    const result = spawnSync("sh", [join(WORKER, "update.sh"), ...args], {
      env: { ...process.env, PATH: `${fake}:${process.env.PATH}`, FAKE: fake, WORKER_NAME: "", WORKER_URL: "" },
      encoding: "utf8",
    });
    const read = (name) => (existsSync(join(fake, name)) ? readFileSync(join(fake, name), "utf8") : "");
    return {
      code: result.status,
      output: result.stdout + result.stderr,
      calls: read("calls").trim().split("\n"),
      config: read("config.toml"),
    };
  } finally {
    rmSync(fake, { recursive: true, force: true });
  }
}

const silent = (output) => {
  for (const value of [KV_ID, INBOX, ...SENDERS.split(", ")]) assert.ok(!output.includes(value), `${value} is in the output`);
};
const deploys = (calls) => calls.filter((c) => c.split(" ")[0] === "deploy");

test("a dry run builds from the deployed worker's id, without [vars], and uploads nothing", () => {
  const template = readFileSync(join(WORKER, "wrangler.toml"), "utf8");
  const { code, output, calls, config } = run([]);
  assert.equal(code, 0, output);
  assert.deepEqual(deploys(calls), ["deploy --keep-vars --dry-run"]);
  assert.match(config, new RegExp(`^id = "${KV_ID}"$`, "m"));
  assert.doesNotMatch(config, /\[vars\]|ALLOWED_SENDERS\s*=|REPLACE_WITH/);
  assert.match(config, /^name = "socialbot-mail"$/m);
  silent(output);
  assert.match(output, /<EVENTS id>/);
  assert.match(output, /Nothing was uploaded/);
  assert.equal(readFileSync(join(WORKER, "wrangler.toml"), "utf8"), template, "the checkout is untouched");
});

test("--deploy uploads after the dry run and verifies the settings and the 401", () => {
  const { code, output, calls } = run(["--deploy"]);
  assert.equal(code, 0, output);
  assert.deepEqual(deploys(calls), ["deploy --keep-vars --dry-run", "deploy --keep-vars"]);
  assert.match(output, /version v-old → v-new/);
  assert.match(output, /workers\.dev\/events answers 401/);
  silent(output);
  assert.match(output, /ALLOWED_SENDERS: "<ALLOWED_SENDERS>"/);
  assert.match(output, /INBOX_TO: "<INBOX_TO>"/);
});

test("a deploy that fails shows its output without the values", () => {
  const { code, output } = run(["--deploy"], { fails: true });
  assert.equal(code, 1);
  assert.match(output, /ALLOWED_SENDERS: "<ALLOWED_SENDERS>"[^]*The deploy failed/);
  silent(output);
});

test("a value with quotes and line breaks is hidden as wrangler prints it, and line by line", () => {
  const before = version({ extra: [{ name: "NOTE", type: "plain_text", text: NOTE }] });
  const variables = `  -    NOTE: ${JSON.stringify(NOTE)}\n${NOTE}\n${NOTE.split("\n")[1]}\n`;
  const { code, output } = run(["--deploy"], { before, after: before, variables });
  assert.equal(code, 0, output);
  assert.match(output, /NOTE: "<NOTE>"/);
  assert.doesNotMatch(output, /abc-def|ghi-jkl|mno-pqr/);
});

test("the comparison of the settings is cut out, a value the snapshot does not know included", () => {
  const variables = [
    "▲ [WARNING] The local configuration being used (generated from your local configuration file) differs from the remote configuration of your Worker set via the Cloudflare Dashboard:",
    '  -    ALLOWED_SENDERS: "changed-meanwhile@example.com"',
    "  Uploading the Worker will override the remote configuration with your local one.",
    "Worker Startup Time: 1 ms",
    "",
  ].join("\n");
  const { code, output } = run(["--deploy"], { variables });
  assert.equal(code, 0, output);
  assert.doesNotMatch(output, /changed-meanwhile/);
  assert.match(output, /compares the settings here; not shown/);
  assert.match(output, /Worker Startup Time: 1 ms/);
  assert.match(output, /workers\.dev\/events answers 401/);
});

test("a name put in place of a value is not searched again", () => {
  const extra = [0, 1, 2, 3, 4].map((n) => ({ name: `ALARM_A_${n}`, type: "plain_text", text: "A" }));
  const before = version({ extra });
  const { code, output } = run(["--deploy"], { before, after: before, variables: "value (A) [x] $&\n" });
  assert.equal(code, 0, output);
  assert.match(output, /value \(<ALARM_A_0>\) \[x\] \$&/);
  assert.ok(output.length < 5000, `${output.length} characters`);
});

test("with a JSON variable the output of wrangler is not shown, and the update goes on", () => {
  const before = version({ extra: [{ name: "LIMITS", type: "json", json: { door: "abc-def" } }] });
  const { code, output } = run(["--deploy"], { before, after: before, variables: '  -  "door": "abc-def"\n' });
  assert.equal(code, 0, output);
  assert.match(output, /output of wrangler is not shown/);
  assert.match(output, /version v-old → v-new/);
  assert.ok(!output.includes("abc-def"));
  silent(output);
});

test("a worker deployed with empty ALLOWED_SENDERS, or without TOKEN, is not touched", () => {
  for (const before of [version({ senders: "" }), version({ token: false })]) {
    const { code, output, calls } = run(["--deploy"], { before });
    assert.equal(code, 1);
    assert.match(output, /not set up completely/);
    assert.deepEqual(deploys(calls), []);
  }
});

test("settings that changed in the deploy fail loudly, with the way back", () => {
  for (const after of [version({ senders: "" }), version({ events: "f".repeat(32) })]) {
    const { code, output } = run(["--deploy"], { after });
    assert.equal(code, 1);
    assert.match(output, /settings differ/);
    assert.match(output, /wrangler rollback v-old --name socialbot-mail/);
    silent(output);
  }
});

test("an endpoint that answers without the token fails the update", () => {
  const { code, output } = run(["--deploy"], { http: "200" });
  assert.equal(code, 1);
  assert.match(output, /answered «200» without the token, expected 401/);
});

test("an unknown argument deploys nothing", () => {
  const { code, calls } = run(["--force"]);
  assert.equal(code, 1);
  assert.deepEqual(calls, [""]);
});
