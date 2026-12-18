import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { askMary, claimNonce, createArgs, eventsArgs, generateNonce, resolveAgentSdkEntry } from "../ask-mary.mjs";
import { capSummary, presentReason, presentTitle, wrapStopCommands } from "../escape.mjs";
import { logBlock, summaryText, planReview } from "../lib/report-plan.mjs";
import { tempDir } from "./helpers.mjs";

const payloads = [
  "::error::",
  "::add-mask::",
  "::stop-commands::",
  "::set-output",
  "<img src=x onerror=alert(1)>",
  "<script>",
  "[x](http://example.invalid)",
  "| a | b |",
  "back`tick",
  "line\nbreak",
];

function inert(value) {
  assert.equal(value.includes("::"), false);
  assert.equal(value.includes("<"), false);
  assert.equal(value.includes(">"), false);
  assert.equal(value.includes("\n"), false);
  assert.equal(value.includes("http://example.invalid)"), false);
}

describe("escaping", () => {
  for (const payload of payloads) {
    it(`title stays inert: ${payload.slice(0, 24)}`, () => {
      inert(presentTitle(payload));
    });
    it(`status_reason stays inert: ${payload.slice(0, 24)}`, () => {
      inert(presentReason(payload));
    });
  }

  it("a 10 KB status_reason is capped", () => {
    const presented = presentReason("x".repeat(10_000));
    assert.ok(presented.length <= 200);
  });

  it("summary and check output stay inert and within 4 KB", () => {
    const plan = planReview({ mode: "enforce", reason: "severity_high", determined: true, maxSeverity: "high" });
    const summary = summaryText({
      plan,
      findings: payloads.map((title) => ({ severity: "high", title })),
      statusReason: "::error::\n<script>",
    });
    inert(summary.replaceAll("\n", " "));
    assert.ok(Buffer.byteLength(summary) <= 4096);
    const logged = logBlock(summary);
    assert.match(logged, /^::stop-commands::[0-9a-f]+\n/);
    assert.equal(logged.slice(logged.indexOf("\n") + 1, logged.lastIndexOf("\n")).includes("::error::"), false);
  });

  it("stop-commands wrapper uses a fresh token", () => {
    const first = wrapStopCommands("::error::");
    const second = wrapStopCommands("::error::");
    assert.notEqual(first, second);
  });
});

describe("nonce", () => {
  it("is 64 hex characters and different on every call", () => {
    const first = generateNonce();
    const second = generateNonce();
    assert.match(first, /^[0-9a-f]{64}$/);
    assert.notEqual(first, second);
  });

  it("reuse is rejected", () => {
    const dir = tempDir();
    const file = path.join(dir, "nonce");
    const nonce = generateNonce();
    assert.equal(claimNonce(nonce, file), true);
    assert.equal(claimNonce(nonce, file), false);
  });

  it("is absent from stdout and argv before the verdict", async () => {
    const dir = tempDir();
    const nonce = generateNonce();
    const printed = [];
    const seen = [];
    const result = await withStdout(printed, () => askMary({
      apiKey: "test-key",
      nonce,
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      sessionFile: path.join(dir, "session"),
      pr: 7,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      turnTimeoutMs: 0,
      clock: { now: () => 0 },
      sleep: async () => {},
      spawnImpl(_exe, args) {
        seen.push(args);
        const command = args[2];
        if (command === "create") {
          return fakeChild(JSON.stringify({
            deliveryId: "del_1",
            workflowId: "wf_1",
            sessionMode: "event",
            sessionId: "ses_1",
          }));
        }
        return fakeChild(JSON.stringify({
          sessionId: "ses_1",
          events: [{ type: "turn.completed", data: { result: "reply without the secret field name" } }],
        }));
      },
    }));
    assert.equal(result.ok, true);
    const argv = JSON.stringify(seen);
    const logged = printed.join("");
    assert.equal(argv.includes(nonce), false);
    assert.equal(logged.includes(nonce), false);
    assert.equal(seen.find((args) => args[2] === "get")[3], "ses_1");
    assert.equal(logged.includes("ses_1"), false);
    assert.equal(fs.readFileSync(path.join(dir, "reply.txt"), "utf8").includes(nonce), false);
    assert.equal(fs.existsSync(path.join(dir, "message.json")), false);
  });

  it("keeps a skipped session id on session get and out of stdout", async () => {
    const dir = tempDir();
    const nonce = generateNonce();
    const sessionId = "bc-cloud-agent";
    const printed = [];
    const seen = [];
    const sessionFile = path.join(dir, "session");
    const result = await withStdout(printed, () => askMary({
      apiKey: "test-key",
      nonce,
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      sessionFile,
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      turnTimeoutMs: 0,
      clock: { now: () => 0 },
      sleep: async () => {},
      spawnImpl(_exe, args) {
        seen.push(args);
        if (args[2] === "create") {
          return fakeChild(JSON.stringify({
            deliveryId: "del_1",
            workflowId: "wf_1",
            sessionMode: "event",
            sessionId,
          }));
        }
        return fakeChild(JSON.stringify({
          sessionId,
          events: [{ type: "turn.completed", data: { result: "fixture reply" } }],
        }));
      },
    }));
    assert.equal(result.ok, true);
    assert.equal(seen.find((args) => args[2] === "get")[3], sessionId);
    assert.equal(fs.existsSync(sessionFile), false);
    const logged = printed.join("");
    assert.equal(logged.includes(sessionId), false);
    assert.equal(logged.includes(nonce), false);
    assert.equal(JSON.stringify(seen).includes(nonce), false);
  });
});

async function withStdout(printed, fn) {
  const original = process.stdout.write;
  process.stdout.write = (chunk) => {
    printed.push(Buffer.isBuffer(chunk) ? chunk.toString("utf8") : String(chunk));
    return true;
  };
  try {
    return await fn();
  } finally {
    process.stdout.write = original;
  }
}

function fakeChild(stdout) {
  return {
    stdout: { on(event, fn) { if (event === "data") fn(Buffer.from(stdout)); } },
    stderr: { on() {} },
    on(event, fn) { if (event === "close") fn(0); },
  };
}

describe("ask invocation", () => {
  it("resolves node and the package.json bin entry and never a bin shim path", async () => {
    const sourceRoot = path.resolve(import.meta.dirname, "..");
    const source = fs.readFileSync(path.join(sourceRoot, "ask-mary.mjs"), "utf8");
    assert.equal(source.includes(".bin"), false);
    const root = tempDir();
    const sdk = path.join(root, "node_modules", "@grok", "agent-sdk");
    const binFile = path.join(sdk, "dist", "bin", "agent-serve.js");
    fs.mkdirSync(path.dirname(binFile), { recursive: true });
    fs.writeFileSync(binFile, "export {};\n");
    fs.writeFileSync(path.join(sdk, "package.json"), `${JSON.stringify({ bin: { "agent-sdk": "./dist/bin/agent-serve.js" } })}\n`);
    const entry = resolveAgentSdkEntry(root);
    assert.equal(entry, binFile);
    assert.equal(entry.endsWith(`${path.sep}dist${path.sep}bin${path.sep}agent-serve.js`), true);
    assert.equal(entry.includes(`${path.sep}.bin${path.sep}`), false);
    const args = createArgs(entry, "message.json");
    assert.equal(args[0], entry);
    assert.ok(args.includes("--prod"));
    assert.ok(args.includes("--messages-file"));
    assert.equal(args.includes("--message"), false);
    assert.deepEqual(eventsArgs(entry, "ses_1").slice(0, 4), [entry, "session", "get", "ses_1"]);
    assert.ok(eventsArgs(entry, "ses_1").includes("--view"));
    assert.equal(eventsArgs(entry, "ses_1").includes("--json"), false);
    let seenExe;
    let seenArgs;
    const result = await askMary({
      apiKey: "test-key",
      root,
      nonceFile: path.join(root, "nonce"),
      messageFile: path.join(root, "message.json"),
      replyFile: path.join(root, "reply.txt"),
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      turnTimeoutMs: 0,
      clock: { now: () => 0 },
      sleep: async () => {},
      spawnImpl(exe, argv) {
        seenExe = exe;
        seenArgs = argv;
        if (argv[2] === "create") {
          return fakeChild(JSON.stringify({
            deliveryId: "del_1",
            workflowId: "wf_1",
            sessionMode: "event",
            sessionId: "ses_1",
          }));
        }
        return fakeChild(JSON.stringify({
          sessionId: "ses_1",
          events: [{ type: "turn.completed", data: { result: "fixture reply" } }],
        }));
      },
    });
    assert.equal(result.ok, true);
    assert.equal(seenExe, process.execPath);
    assert.equal(seenArgs[0], entry);
  });

  it("fails before calling when the key is missing", async () => {
    const result = await askMary({ apiKey: "", messageFile: "message.json", replyFile: "reply.txt" });
    assert.equal(result.reason, "missing_key");
  });
});
