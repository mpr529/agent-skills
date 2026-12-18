import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { askMary, sanitizeCliDetail } from "../ask-mary.mjs";
import { readCliErrorCode, readCliErrorDetail, readCreateResult } from "../lib/cli-shape.mjs";
import { tempDir } from "./helpers.mjs";

function fakeChild({ stdout = "", stderr = "", exitCode = 0, error = null }) {
  return {
    stdout: { on(event, fn) { if (event === "data" && stdout) fn(Buffer.from(stdout)); } },
    stderr: { on(event, fn) { if (event === "data" && stderr) fn(Buffer.from(stderr)); } },
    on(event, fn) {
      if (error && event === "error") fn(error);
      if (!error && event === "close") fn(exitCode);
    },
  };
}

describe("ask-mary CLI diagnostics", () => {
  it("redacts Bearer values, key=value secrets, long base64/hex runs, and CURSOR_API_KEY", () => {
    const fakeEnvKey = "cursor-fake-env-key-987654";
    const fakeBearer = "fake_bearer_val_1234567890abcdef";
    const fakeBase64 = "c3VwZXItc2VjcmV0LXZhbHVlLTEyMzQ1Njc4OTA=";
    const fakeHex = "a1b2c3d4e5f60718293a4b5c6d7e8f90";
    const prev = process.env.CURSOR_API_KEY;
    process.env.CURSOR_API_KEY = fakeEnvKey;
    try {
      const detail = sanitizeCliDetail({
        call: "session create",
        exitCode: 1,
        errorCode: "failed",
        stderr: `\n\nError: Bearer ${fakeBearer} api_key=my_secret_val ${fakeBase64} ${fakeHex} ${fakeEnvKey}\nsecond line with stack trace`,
      });
      assert.match(detail, /^detail: call=session create exit=1 error_code=failed stderr=/);
      assert.equal(detail.includes(fakeEnvKey), false);
      assert.equal(detail.includes(fakeBearer), false);
      assert.equal(detail.includes("my_secret_val"), false);
      assert.equal(detail.includes(fakeBase64), false);
      assert.equal(detail.includes(fakeHex), false);
      assert.equal(detail.includes("second line"), false);
      assert.equal(detail.includes("[REDACTED]"), true);
    } finally {
      if (prev === undefined) delete process.env.CURSOR_API_KEY;
      else process.env.CURSOR_API_KEY = prev;
    }
  });

  it("redacts sig=, X-Amz-Signature=, code=, URL user:pass@, slash-led tokens, and short CURSOR_API_KEY fragments", () => {
    const fakeEnvKey = "cur_fake_9a8b7c6d5e4f3a2b1c0d";
    const keyPrefix = fakeEnvKey.slice(0, 12);
    const keySuffix = fakeEnvKey.slice(-8);
    const slashBase64 = "/AbCdEf0123456789GhIjKlMnOpQrStUvWxYz==";
    const slashHex = "/a1b2c3d4e5f60718293a4b5c6d7e8f90";
    const prev = process.env.CURSOR_API_KEY;
    process.env.CURSOR_API_KEY = fakeEnvKey;
    try {
      const queryDetail = sanitizeCliDetail({
        call: "session create",
        exitCode: 1,
        stderr: "GET https://alice:fakePass99@example.invalid/dl?sig=fakeSig123&X-Amz-Signature=fakeAmz456&code=fakeCode789&ok=1",
      });
      assert.equal(queryDetail.includes("alice:fakePass99"), false);
      assert.equal(queryDetail.includes("fakeSig123"), false);
      assert.equal(queryDetail.includes("fakeAmz456"), false);
      assert.equal(queryDetail.includes("fakeCode789"), false);
      assert.equal(queryDetail.includes("https://[REDACTED]@example.invalid/dl?sig=[REDACTED]&X-Amz-Signature=[REDACTED]&code=[REDACTED]&ok=1"), true);

      const slashDetail = sanitizeCliDetail({
        call: "session get poll",
        exitCode: 1,
        stderr: `tokens ${slashBase64} ${slashHex} path /tmp/mary-tree/node_modules/index.js`,
      });
      assert.equal(slashDetail.includes(slashBase64), false);
      assert.equal(slashDetail.includes(slashHex), false);
      assert.equal(slashDetail.includes("/tmp/mary-tree/node_modules/index.js"), true);

      const fragDetail = sanitizeCliDetail({
        call: "session create",
        exitCode: 1,
        stderr: `invalid key ${keyPrefix}... tail ${keySuffix} ordinary words stay intact`,
      });
      assert.equal(fragDetail.includes(keyPrefix), false);
      assert.equal(fragDetail.includes(keySuffix), false);
      assert.equal(fragDetail.includes("ordinary words stay intact"), true);
    } finally {
      if (prev === undefined) delete process.env.CURSOR_API_KEY;
      else process.env.CURSOR_API_KEY = prev;
    }
  });

  it("sanitizes a 50,000-character adversarial stderr line in well under a second", () => {
    const adversarialKv = "token.".repeat(8334); // > 50,000 chars
    const adversarialBare = "=a:b".repeat(12500) + "@host.invalid"; // > 50,000 chars
    assert.ok(adversarialKv.length >= 50_000);
    assert.ok(adversarialBare.length >= 50_000);

    const t0 = performance.now();
    const outKv = sanitizeCliDetail({ call: "session create", exitCode: 1, stderr: adversarialKv });
    const outBare = sanitizeCliDetail({ call: "session get poll", exitCode: 1, stderr: adversarialBare });
    const elapsedMs = performance.now() - t0;

    assert.ok(outKv.length <= 300);
    assert.ok(outBare.length <= 300);
    assert.ok(elapsedMs < 200, `expected < 200 ms, got ${elapsedMs.toFixed(1)} ms`);
  });

  it("redacts scheme-less user:pass@host when password contains = or (", () => {
    const padDetail = sanitizeCliDetail({
      call: "session create",
      exitCode: 1,
      stderr: "proxy user:abc==@host.invalid failed",
    });
    assert.equal(padDetail.includes("abc=="), false);
    assert.equal(padDetail.includes("user:"), false);
    assert.equal(padDetail.includes("proxy [REDACTED]@host.invalid failed"), true);

    const parenDetail = sanitizeCliDetail({
      call: "session get poll",
      exitCode: 1,
      stderr: "proxy user:p(ss@host.invalid failed",
    });
    assert.equal(parenDetail.includes("p(ss"), false);
    assert.equal(parenDetail.includes("user:"), false);
    assert.equal(parenDetail.includes("proxy [REDACTED]@host.invalid failed"), true);
  });

  it("drops a key-shaped secret straddling the 2048-character cut boundary with no surviving fragment", () => {
    const prefix = "err " + " ".repeat(2036);
    const straddlingSecret = "api_key=my_straddle_secret_value_987654321";
    const stderr = `${prefix}${straddlingSecret}`;
    assert.ok(prefix.length < 2048);
    assert.ok(stderr.length > 2048);
    const detail = sanitizeCliDetail({ call: "session create", exitCode: 1, stderr });
    assert.equal(detail.includes("my_straddle"), false);
    assert.equal(detail.includes("api_key="), false);
    assert.equal(detail.includes("stderr=err"), true);
  });

  it("redacts an unterminated quoted multi-word password value straddling the 2048-character cut", () => {
    const prefix = "err " + " ".repeat(2010);
    const straddling = '"password":"alphaSecret bravoSecret charlieSecret deltaSecret"';
    const stderr = `${prefix}${straddling}`;
    assert.ok(prefix.length < 2048);
    assert.ok(stderr.length > 2048);
    const detail = sanitizeCliDetail({ call: "session create", exitCode: 1, stderr });
    assert.equal(detail.includes("alphaSecret"), false);
    assert.equal(detail.includes("bravoSecret"), false);
    assert.equal(detail.includes("charlieSecret"), false);
    assert.equal(detail.includes("deltaSecret"), false);
    assert.equal(detail.includes("[REDACTED]"), true);
  });

  it("redacts secrets inside the first 2 KB even when stderr exceeds 2 KB", () => {
    const fakeKey = "cur_fake_9a8b7c6d5e4f3a2b1c0d";
    const fakeSig = "fakeSigValue123456";
    const stderr = `Error: api_key=${fakeKey} sig=${fakeSig} ${"z".repeat(4000)}`;
    const detail = sanitizeCliDetail({ call: "session create", exitCode: 1, stderr, apiKey: fakeKey });
    assert.equal(detail.includes(fakeKey), false);
    assert.equal(detail.includes(fakeSig), false);
    assert.equal(detail.includes("api_key=[REDACTED]"), true);
    assert.equal(detail.includes("sig=[REDACTED]"), true);
    assert.ok(detail.length <= 300);
  });

  it("caps the detail line at 300 characters and neutralizes workflow commands", () => {
    const longStderr = `::error:: ${"word ".repeat(120)}`;
    const detail = sanitizeCliDetail({
      call: "session get poll",
      exitCode: 2,
      stderr: longStderr,
    });
    assert.ok(detail.length <= 300, `expected <= 300, got ${detail.length}`);
    assert.equal(detail.endsWith("..."), true);
    assert.equal(detail.includes("::"), false);
  });

  it("identifies session create failure with error.code and first non-empty stderr line", async () => {
    const dir = tempDir();
    const fakeKey = "cur_secret_create_key_123456";
    const result = await askMary({
      apiKey: fakeKey,
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      pr: 287,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({
          exitCode: 1,
          stdout: JSON.stringify({ error: { code: "upstream_503", message: "Service unavailable" } }),
          stderr: `\n  HTTP 503 with key=${fakeKey}\nmore stderr that must not appear\n`,
        });
      },
    });
    assert.equal(result.ok, false);
    assert.equal(result.reason, "cli_exit");
    assert.ok(result.detail);
    assert.equal(result.detail.includes("call=session create"), true);
    assert.equal(result.detail.includes("exit=1"), true);
    assert.equal(result.detail.includes("error_code=upstream_503"), true);
    assert.equal(result.detail.includes(fakeKey), false);
    assert.equal(result.detail.includes("more stderr"), false);
  });

  it("identifies session get poll failure separately from session create", async () => {
    const dir = tempDir();
    const fakeToken = "ghp_1234567890abcdef1234567890abcdef";
    const result = await askMary({
      apiKey: "test-api-key-value",
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      pr: 287,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl(_exe, args) {
        if (args[2] === "create") {
          return fakeChild({
            exitCode: 0,
            stdout: JSON.stringify({
              deliveryId: "del_1",
              workflowId: "wf_1",
              sessionMode: "event",
              sessionId: "ses_1",
            }),
          });
        }
        return fakeChild({
          exitCode: 1,
          stdout: "",
          stderr: `Error: socket hang up token=${fakeToken}\nstack line 2`,
        });
      },
    });
    assert.equal(result.ok, false);
    assert.equal(result.reason, "cli_exit");
    assert.ok(result.detail);
    assert.equal(result.detail.includes("call=session get poll"), true);
    assert.equal(result.detail.includes("exit=1"), true);
    assert.equal(result.detail.includes(fakeToken), false);
    assert.equal(result.detail.includes("stack line 2"), false);
  });

  it("captures spawn error.code when process fails to start", async () => {
    const dir = tempDir();
    const err = Object.assign(new Error("spawn ENOENT"), { code: "ENOENT" });
    const result = await askMary({
      apiKey: "test-api-key-value",
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      pr: 7,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({ error: err });
      },
    });
    assert.equal(result.ok, false);
    assert.equal(result.reason, "cli_exit");
    assert.equal(result.detail.includes("call=session create"), true);
    assert.equal(result.detail.includes("error_code=ENOENT"), true);
  });

  it("reads error.code from CLI JSON stdout", () => {
    assert.equal(readCliErrorCode(JSON.stringify({ error: { code: "rate_limited" } })), "rate_limited");
    assert.equal(readCliErrorCode("not json"), "");
    assert.equal(readCliErrorCode(JSON.stringify({ ok: true })), "");
  });

  it("reads the delivery id from a failed delivery message or a pending wait's details", () => {
    const failed = readCliErrorDetail(JSON.stringify({
      error: { code: "failed", message: "Delivery del_8f3a2b1c9d0e4f5a6b7c8d9e was failed; it reached no session." },
    }));
    assert.equal(failed.deliveryId, "del_8f3a2b1c9d0e4f5a6b7c8d9e");
    assert.equal(failed.message, "Delivery del_8f3a2b1c9d0e4f5a6b7c8d9e was failed; it reached no session.");

    const pending = readCliErrorDetail(JSON.stringify({
      error: { code: "pending", message: "Delivery del_1 has no session yet.", details: { deliveryId: "del_1" } },
    }));
    assert.equal(pending.deliveryId, "del_1");

    assert.equal(readCliErrorDetail(JSON.stringify({ error: { code: "failed", message: "Delivery a b was failed; it reached no session." } })).deliveryId, "");
    assert.equal(readCliErrorDetail(JSON.stringify({ error: { details: { deliveryId: "del::x" } } })).deliveryId, "");
    assert.deepEqual(readCliErrorDetail("not json"), { message: "", deliveryId: "" });
  });

  it("prints the whole delivery id and the CLI message when a delivery fails", async () => {
    const dir = tempDir();
    const deliveryId = "del_8f3a2b1c9d0e4f5a6b7c8d9e";
    const result = await askMary({
      apiKey: "test-api-key-value",
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      pr: 307,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({
          exitCode: 1,
          stdout: JSON.stringify({ error: { code: "failed", message: `Delivery ${deliveryId} was failed; it reached no session.` } }),
        });
      },
    });
    assert.equal(result.reason, "delivery_failed");
    assert.match(result.detail, new RegExp(`^detail: call=session create exit=1 error_code=failed delivery=${deliveryId} message=Delivery `));
    assert.match(result.detail, /was failed; it reached no session\.$/);
  });

  it("prints the delivery id from a pending wait that timed out", async () => {
    const dir = tempDir();
    const result = await askMary({
      apiKey: "test-api-key-value",
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({
          exitCode: 3,
          stdout: JSON.stringify({ error: { code: "pending", message: "Delivery del_42 has no session yet.", details: { deliveryId: "del_42" } } }),
        });
      },
    });
    assert.equal(result.reason, "timeout");
    assert.equal(result.detail.includes("error_code=pending delivery=del_42 "), true);
  });

  it("drops a delivery id that is malformed or holds a fragment of the key", () => {
    const fakeKey = "cur_fake_9a8b7c6d5e4f3a2b1c0d";
    const leaky = sanitizeCliDetail({ call: "session create", exitCode: 1, deliveryId: `del_${fakeKey.slice(-8)}`, apiKey: fakeKey });
    assert.equal(leaky.includes("delivery="), false);
    assert.equal(leaky.includes(fakeKey.slice(-8)), false);
    const malformed = sanitizeCliDetail({ call: "session create", exitCode: 1, deliveryId: "del ::error::x" });
    assert.equal(malformed.includes("delivery="), false);
    assert.equal(malformed.includes("::"), false);
  });

  it("main prints reason then sanitized detail and keeps MARY_STATUS_FILE to reason only", () => {
    const dir = tempDir();
    const sdkDir = path.join(dir, "node_modules", "@grok", "agent-sdk");
    const binFile = path.join(sdkDir, "entry.mjs");
    fs.mkdirSync(sdkDir, { recursive: true });
    fs.writeFileSync(path.join(sdkDir, "package.json"), JSON.stringify({ bin: { "agent-sdk": "./entry.mjs" } }));
    fs.writeFileSync(
      binFile,
      [
        'process.stderr.write("\\nAuth failed for " + process.env.CURSOR_API_KEY + "\\nsecond line\\n");',
        'process.stdout.write(JSON.stringify({ error: { code: "e_fail", message: "bad" } }));',
        "process.exit(1);",
      ].join("\n"),
    );
    const statusFile = path.join(dir, "status");
    const apiKey = "super-secret-cursor-key-42";
    const script = path.resolve(import.meta.dirname, "../ask-mary.mjs");
    let stdout = "";
    let exitCode = 0;
    try {
      execFileSync(process.execPath, [script], {
        env: {
          ...process.env,
          CURSOR_API_KEY: apiKey,
          MARY_PACKAGE_ROOT: dir,
          MARY_NONCE_FILE: path.join(dir, "nonce"),
          MARY_MESSAGE_FILE: path.join(dir, "message.json"),
          MARY_REPLY_FILE: path.join(dir, "reply.txt"),
          MARY_SESSION_FILE: path.join(dir, "session"),
          MARY_STATUS_FILE: statusFile,
          MARY_PR: "287",
          MARY_BASE_SHA: "a".repeat(40),
          MARY_HEAD_SHA: "b".repeat(40),
        },
        encoding: "utf8",
      });
    } catch (err) {
      exitCode = err.status;
      stdout = String(err.stdout ?? "");
    }
    assert.equal(exitCode, 1);
    assert.equal(fs.readFileSync(statusFile, "utf8"), "cli_exit\n");
    const lines = stdout.trim().split("\n");
    assert.equal(lines.length, 2);
    assert.equal(lines[0], "cli_exit");
    assert.match(lines[1], /^detail: call=session create exit=1 error_code=e_fail message=bad stderr=Auth failed for \[REDACTED\]$/);
    assert.equal(stdout.includes(apiKey), false);
    assert.equal(stdout.includes("Gate review:"), false);
    assert.equal(stdout.includes("second line"), false);
  });

  it("returns a matching delivery id on create success and on an empty session", () => {
    const ok = readCreateResult(JSON.stringify({
      deliveryId: "del_ok",
      workflowId: "wf_1",
      sessionMode: "event",
      sessionId: "ses_ok",
    }), 0);
    assert.equal(ok.ok, true);
    assert.equal(ok.sessionId, "ses_ok");
    assert.equal(ok.deliveryId, "del_ok");
    const empty = readCreateResult(JSON.stringify({
      deliveryId: "del_empty",
      workflowId: "wf_1",
      sessionMode: "continuation",
      sessionId: "",
    }), 0);
    assert.equal(empty.ok, false);
    assert.equal(empty.reason, "no_final_message");
    assert.equal(empty.deliveryId, "del_empty");
    const unmatched = readCreateResult(JSON.stringify({
      deliveryId: "del bad",
      workflowId: "wf_1",
      sessionMode: "event",
      sessionId: "ses_ok",
    }), 0);
    assert.equal(unmatched.ok, true);
    assert.equal(unmatched.deliveryId, undefined);
    assert.equal(readCreateResult(JSON.stringify({ error: { code: "pending", message: "slow" } }), 3).deliveryId, undefined);
  });

  it("writes the delivery file on create success and skips a session id that is not ses_", async () => {
    const dir = tempDir();
    const sessionFile = path.join(dir, "session");
    const deliveryFile = path.join(dir, "delivery");
    const seen = [];
    const result = await askMary({
      apiKey: "test-api-key-value",
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      sessionFile,
      deliveryFile,
      pr: 7,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl(_exe, args) {
        seen.push(args);
        if (args[2] === "create") {
          return fakeChild({
            stdout: JSON.stringify({
              deliveryId: "del_1",
              workflowId: "wf_1",
              sessionMode: "event",
              sessionId: "bc-cloud-agent",
            }),
          });
        }
        return fakeChild({
          stdout: JSON.stringify({
            sessionId: "bc-cloud-agent",
            events: [{ type: "turn.completed", data: { result: "fixture reply" } }],
          }),
        });
      },
    });
    assert.equal(result.ok, true);
    assert.equal(seen.find((args) => args[2] === "get")[3], "bc-cloud-agent");
    assert.equal(fs.existsSync(sessionFile), false);
    assert.equal(fs.readFileSync(deliveryFile, "utf8"), "del_1\n");
    assert.equal(fs.statSync(deliveryFile).mode & 0o777, 0o600);
  });

  it("writes the delivery file on create failure and drops an id that holds a key fragment", async () => {
    const dir = tempDir();
    const apiKey = "cur_fake_9a8b7c6d5e4f3a2b1c0d";
    const deliveryFile = path.join(dir, "delivery");
    const leaked = `del_${apiKey.slice(-8)}`;
    const leakedResult = await askMary({
      apiKey,
      nonceFile: path.join(dir, "nonce-leaked"),
      messageFile: path.join(dir, "message-leaked.json"),
      replyFile: path.join(dir, "reply-leaked.txt"),
      deliveryFile,
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({
          exitCode: 1,
          stdout: JSON.stringify({ error: { code: "failed", message: `Delivery ${leaked} was failed; it reached no session.` } }),
        });
      },
    });
    assert.equal(leakedResult.reason, "delivery_failed");
    assert.equal(fs.existsSync(deliveryFile), false);
    assert.equal(leakedResult.detail.includes(apiKey.slice(-8)), false);

    const kept = path.join(dir, "delivery-kept");
    const keptResult = await askMary({
      apiKey,
      nonceFile: path.join(dir, "nonce-kept"),
      messageFile: path.join(dir, "message-kept.json"),
      replyFile: path.join(dir, "reply-kept.txt"),
      deliveryFile: kept,
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({
          exitCode: 1,
          stdout: JSON.stringify({ error: { code: "failed", message: "Delivery del_createfail was failed; it reached no session." } }),
        });
      },
    });
    assert.equal(keptResult.reason, "delivery_failed");
    assert.equal(fs.readFileSync(kept, "utf8"), "del_createfail\n");
    assert.equal(fs.statSync(kept).mode & 0o777, 0o600);
  });

  it("writes a delivery id when create returns an empty session", async () => {
    const dir = tempDir();
    const deliveryFile = path.join(dir, "delivery");
    const sessionFile = path.join(dir, "session");
    const result = await askMary({
      apiKey: "test-api-key-value",
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      sessionFile,
      deliveryFile,
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl() {
        return fakeChild({
          stdout: JSON.stringify({
            deliveryId: "del_empty",
            workflowId: "wf_1",
            sessionMode: "event",
            sessionId: "",
          }),
        });
      },
    });
    assert.equal(result.reason, "no_final_message");
    assert.equal(fs.readFileSync(deliveryFile, "utf8"), "del_empty\n");
    assert.equal(fs.existsSync(sessionFile), false);
    assert.equal(String(result.detail).includes("ses_"), false);
  });

  it("does not write a session id that contains a key fragment, and still polls with it", async () => {
    const dir = tempDir();
    const apiKey = "cur_fake_9a8b7c6d5e4f3a2b1c0d";
    const sessionId = `ses_${apiKey.slice(-8)}`;
    const sessionFile = path.join(dir, "session");
    const seen = [];
    const result = await askMary({
      apiKey,
      nonceFile: path.join(dir, "nonce"),
      messageFile: path.join(dir, "message.json"),
      replyFile: path.join(dir, "reply.txt"),
      sessionFile,
      pr: null,
      baseSha: "a".repeat(40),
      headSha: "b".repeat(40),
      entry: path.join(dir, "entry.js"),
      spawnImpl(_exe, args) {
        seen.push(args);
        if (args[2] === "create") {
          return fakeChild({
            stdout: JSON.stringify({
              deliveryId: "del_1",
              workflowId: "wf_1",
              sessionMode: "event",
              sessionId,
            }),
          });
        }
        return fakeChild({
          stdout: JSON.stringify({
            sessionId,
            events: [{ type: "turn.completed", data: { result: "fixture reply" } }],
          }),
        });
      },
    });
    assert.equal(result.ok, true);
    assert.equal(seen.find((args) => args[2] === "get")[3], sessionId);
    assert.equal(fs.existsSync(sessionFile), false);
  });

  it("Ask Mary stdout on success does not contain the session id", () => {
    const dir = tempDir();
    const sessionId = "ses_success_id";
    installSdk(dir, `
      if (process.argv[3] === "create") {
        process.stdout.write(JSON.stringify({
          deliveryId: "del_success",
          workflowId: "wf_1",
          sessionMode: "event",
          sessionId: ${JSON.stringify(sessionId)},
        }));
        process.exit(0);
      }
      process.stdout.write(JSON.stringify({
        sessionId: process.argv[4],
        events: [{ type: "turn.completed", data: { result: "fixture reply" } }],
      }));
    `);
    const ran = runAsk(dir);
    assert.equal(ran.exitCode, 0);
    assert.equal(ran.stdout, "");
    assert.equal(ran.stdout.includes(sessionId), false);
    assert.equal(fs.readFileSync(path.join(dir, "delivery"), "utf8"), "del_success\n");
    assert.equal(fs.readFileSync(path.join(dir, "session"), "utf8"), `${sessionId}\n`);
    assert.equal(fs.existsSync(path.join(dir, "status")), false);
    const nonce = fs.readFileSync(path.join(dir, "nonce"), "utf8").trim();
    assert.equal(ran.stdout.includes(nonce), false);
  });

  it("Ask Mary stdout on failure does not contain the session id and the status file stays reason-only", () => {
    const dir = tempDir();
    const sessionId = "ses_hidden_from_stdout";
    installSdk(dir, `
      if (process.argv[3] === "create") {
        process.stdout.write(JSON.stringify({
          deliveryId: "del_pollfail",
          workflowId: "wf_1",
          sessionMode: "event",
          sessionId: ${JSON.stringify(sessionId)},
        }));
        process.exit(0);
      }
      process.stderr.write("poll failed\\n");
      process.stdout.write(JSON.stringify({ error: { code: "e_poll", message: "nope" } }));
      process.exit(1);
    `);
    const ran = runAsk(dir);
    assert.equal(ran.exitCode, 1);
    assert.equal(fs.readFileSync(path.join(dir, "status"), "utf8"), "cli_exit\n");
    assert.equal(fs.readFileSync(path.join(dir, "session"), "utf8"), `${sessionId}\n`);
    assert.equal(fs.readFileSync(path.join(dir, "delivery"), "utf8"), "del_pollfail\n");
    assert.equal(ran.stdout.includes(sessionId), false);
    assert.match(ran.stdout, /^cli_exit\ndetail: call=session get poll /);
    const nonce = fs.readFileSync(path.join(dir, "nonce"), "utf8").trim();
    assert.equal(ran.stdout.includes(nonce), false);
  });
});

function installSdk(dir, source) {
  const sdkDir = path.join(dir, "node_modules", "@grok", "agent-sdk");
  fs.mkdirSync(sdkDir, { recursive: true });
  fs.writeFileSync(path.join(sdkDir, "package.json"), JSON.stringify({ bin: { "agent-sdk": "./entry.mjs" } }));
  fs.writeFileSync(path.join(sdkDir, "entry.mjs"), source);
}

function runAsk(dir) {
  const script = path.resolve(import.meta.dirname, "../ask-mary.mjs");
  let stdout = "";
  let exitCode = 0;
  try {
    stdout = execFileSync(process.execPath, [script], {
      env: {
        ...process.env,
        CURSOR_API_KEY: "test-api-key-value",
        MARY_PACKAGE_ROOT: dir,
        MARY_NONCE_FILE: path.join(dir, "nonce"),
        MARY_MESSAGE_FILE: path.join(dir, "message.json"),
        MARY_REPLY_FILE: path.join(dir, "reply.txt"),
        MARY_SESSION_FILE: path.join(dir, "session"),
        MARY_DELIVERY_FILE: path.join(dir, "delivery"),
        MARY_STATUS_FILE: path.join(dir, "status"),
        MARY_PR: "287",
        MARY_BASE_SHA: "a".repeat(40),
        MARY_HEAD_SHA: "b".repeat(40),
      },
      encoding: "utf8",
    });
  } catch (err) {
    exitCode = err.status ?? 1;
    stdout = String(err.stdout ?? "");
  }
  return { stdout, exitCode };
}
