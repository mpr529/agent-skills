import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { SLUG, TEAM } from "../lib/config.mjs";
import { evaluateReply } from "../lib/verdict-rules.mjs";
import { judgeReply, verdictDocument } from "../verdict.mjs";
import { BASE, HEAD, NONCE, expected, gateText, goodVerdict, tempDir } from "./helpers.mjs";

const SCRIPT = path.resolve(import.meta.dirname, "../verdict.mjs");
const README = path.resolve(import.meta.dirname, "../README.md");

function lookup(sessionId) {
  return `agent-sdk session get ${sessionId} --prod --slug ${SLUG} --team ${TEAM} --view events`;
}

function runVerdict(dir, env = {}) {
  const summary = path.join(dir, "summary.md");
  fs.writeFileSync(summary, "");
  const stdout = execFileSync(process.execPath, [SCRIPT], {
    env: {
      ...process.env,
      MARY_VERDICT_OUT: path.join(dir, "verdict.json"),
      MARY_PR: "none",
      MARY_BASE_SHA: BASE,
      MARY_HEAD_SHA: HEAD,
      MARY_GATE_FILES: "false",
      GITHUB_STEP_SUMMARY: summary,
      ...env,
    },
    encoding: "utf8",
  });
  return {
    stdout,
    summary: fs.readFileSync(summary, "utf8"),
    verdict: JSON.parse(fs.readFileSync(path.join(dir, "verdict.json"), "utf8")),
  };
}

function writeReply(dir, verdict, options) {
  fs.writeFileSync(path.join(dir, "reply.txt"), gateText(verdict, options));
  fs.writeFileSync(path.join(dir, "nonce"), `${NONCE}\n`);
}

describe("session lookup lines", () => {
  it("a nonce-matching reply writes the session id and prints the lookup command", () => {
    const dir = tempDir();
    const sessionId = "ses_match_1";
    writeReply(dir, goodVerdict({ pr: null }));
    fs.writeFileSync(path.join(dir, "session"), `${sessionId}\n`);
    const result = runVerdict(dir, {
      MARY_REPLY_FILE: path.join(dir, "reply.txt"),
      MARY_NONCE_FILE: path.join(dir, "nonce"),
      MARY_SESSION_FILE: path.join(dir, "session"),
    });
    const command = lookup(sessionId);
    const lines = `Mary session: ${sessionId}\nMary session lookup: ${command}\n`;
    assert.equal(result.verdict.session_id, sessionId);
    assert.equal(result.verdict.nonce, NONCE);
    assert.equal(result.stdout, `${JSON.stringify({ outcome: "pass", reason: "pass", max_severity: "low" })}\n${lines}`);
    assert.equal(result.summary, lines);
    assert.equal(result.stdout.includes(NONCE), false);
    assert.equal(result.summary.includes(NONCE), false);
    assert.equal(result.stdout.includes("Delivery:"), false);
  });

  it("a nonce mismatch prints no session id", () => {
    const dir = tempDir();
    const sessionId = "ses_hidden_mismatch";
    writeReply(dir, goodVerdict({ pr: null, nonce: "d".repeat(64) }));
    fs.writeFileSync(path.join(dir, "session"), `${sessionId}\n`);
    const result = runVerdict(dir, {
      MARY_REPLY_FILE: path.join(dir, "reply.txt"),
      MARY_NONCE_FILE: path.join(dir, "nonce"),
      MARY_SESSION_FILE: path.join(dir, "session"),
    });
    assert.equal(result.verdict.reason, "nonce_mismatch");
    assert.equal(Object.hasOwn(result.verdict, "session_id"), false);
    assert.equal(result.stdout, `${JSON.stringify({ reason: "nonce_mismatch" })}\n`);
    assert.equal(result.summary, "");
    assert.equal(result.stdout.includes(sessionId), false);
    assert.equal(result.stdout.includes(NONCE), false);
  });

  it("a withheld secret pattern prints no session id", () => {
    const dir = tempDir();
    const sessionId = "ses_hidden_secret";
    writeReply(dir, goodVerdict({
      pr: null,
      findings: [{ id: "F1", severity: "low", title: "token ghp_abcdefghijklmnopqrstuvwxyz" }],
    }));
    fs.writeFileSync(path.join(dir, "session"), `${sessionId}\n`);
    const result = runVerdict(dir, {
      MARY_REPLY_FILE: path.join(dir, "reply.txt"),
      MARY_NONCE_FILE: path.join(dir, "nonce"),
      MARY_SESSION_FILE: path.join(dir, "session"),
    });
    assert.equal(result.verdict.reason, "secret_pattern");
    assert.equal(result.verdict.withheld, true);
    assert.equal(Object.hasOwn(result.verdict, "session_id"), false);
    assert.equal(result.stdout, `${JSON.stringify({ reason: "secret_pattern" })}\n`);
    assert.equal(result.summary, "");
    assert.equal(result.stdout.includes(sessionId), false);
    assert.equal(result.stdout.includes(NONCE), false);
    assert.equal(result.stdout.includes("ghp_"), false);
  });

  for (const reason of ["timeout", "delivery_failed", "no_final_message"]) {
    it(`a missing reply with ${reason} prints the delivery id and the session id`, () => {
      const dir = tempDir();
      const sessionId = "ses_wait_1";
      const deliveryId = "del_wait_1";
      fs.writeFileSync(path.join(dir, "status"), `${reason}\n`);
      fs.writeFileSync(path.join(dir, "session"), `${sessionId}\n`);
      fs.writeFileSync(path.join(dir, "delivery"), `${deliveryId}\n`);
      const result = runVerdict(dir, {
        MARY_REPLY_FILE: path.join(dir, "missing-reply.txt"),
        MARY_STATUS_FILE: path.join(dir, "status"),
        MARY_SESSION_FILE: path.join(dir, "session"),
        MARY_DELIVERY_FILE: path.join(dir, "delivery"),
      });
      const lines = `Mary session: ${sessionId}\nMary session lookup: ${lookup(sessionId)}\nDelivery: ${deliveryId}\n`;
      assert.equal(result.verdict.reason, reason);
      assert.equal(result.verdict.session_id, sessionId);
      assert.equal(result.verdict.delivery_id, deliveryId);
      assert.equal(result.stdout, `${JSON.stringify({ reason })}\n${lines}`);
      assert.equal(result.summary, lines);
      assert.equal(result.stdout.includes(NONCE), false);
    });
  }

  it("a missing reply omits a missing session id", () => {
    const dir = tempDir();
    fs.writeFileSync(path.join(dir, "status"), "timeout\n");
    fs.writeFileSync(path.join(dir, "delivery"), "del_only\n");
    const result = runVerdict(dir, {
      MARY_REPLY_FILE: path.join(dir, "missing-reply.txt"),
      MARY_STATUS_FILE: path.join(dir, "status"),
      MARY_SESSION_FILE: path.join(dir, "missing-session"),
      MARY_DELIVERY_FILE: path.join(dir, "delivery"),
    });
    assert.equal(Object.hasOwn(result.verdict, "session_id"), false);
    assert.equal(result.verdict.delivery_id, "del_only");
    assert.equal(result.stdout, `${JSON.stringify({ reason: "timeout" })}\nDelivery: del_only\n`);
    assert.equal(result.summary, "Delivery: del_only\n");
    assert.equal(result.stdout.includes("Mary session"), false);
  });

  it("other missing-reply reasons do not publish the ids", () => {
    const dir = tempDir();
    fs.writeFileSync(path.join(dir, "status"), "cli_exit\n");
    fs.writeFileSync(path.join(dir, "session"), "ses_not_for_cli\n");
    fs.writeFileSync(path.join(dir, "delivery"), "del_not_for_cli\n");
    const result = runVerdict(dir, {
      MARY_REPLY_FILE: path.join(dir, "missing-reply.txt"),
      MARY_STATUS_FILE: path.join(dir, "status"),
      MARY_SESSION_FILE: path.join(dir, "session"),
      MARY_DELIVERY_FILE: path.join(dir, "delivery"),
    });
    assert.equal(result.verdict.reason, "cli_exit");
    assert.equal(Object.hasOwn(result.verdict, "session_id"), false);
    assert.equal(Object.hasOwn(result.verdict, "delivery_id"), false);
    assert.equal(result.stdout, `${JSON.stringify({ reason: "cli_exit" })}\n`);
    assert.equal(result.summary, "");
    assert.equal(result.stdout.includes("ses_not_for_cli"), false);
  });

  it("an id containing a workflow-command marker or a newline is dropped", () => {
    const marked = tempDir();
    fs.writeFileSync(path.join(marked, "status"), "delivery_failed\n");
    fs.writeFileSync(path.join(marked, "session"), "ses_bad::set-output\n");
    fs.writeFileSync(path.join(marked, "delivery"), "del_bad::set-output\n");
    const marker = runVerdict(marked, {
      MARY_REPLY_FILE: path.join(marked, "missing-reply.txt"),
      MARY_STATUS_FILE: path.join(marked, "status"),
      MARY_SESSION_FILE: path.join(marked, "session"),
      MARY_DELIVERY_FILE: path.join(marked, "delivery"),
    });
    assert.equal(marker.stdout, `${JSON.stringify({ reason: "delivery_failed" })}\n`);
    assert.equal(marker.summary, "");
    assert.equal(marker.stdout.includes("::"), false);
    assert.equal(Object.hasOwn(marker.verdict, "session_id"), false);
    assert.equal(Object.hasOwn(marker.verdict, "delivery_id"), false);

    const broken = tempDir();
    fs.writeFileSync(path.join(broken, "status"), "no_final_message\n");
    fs.writeFileSync(path.join(broken, "session"), "ses_ab\ncd\n");
    fs.writeFileSync(path.join(broken, "delivery"), "del_ab\ncd\n");
    const newline = runVerdict(broken, {
      MARY_REPLY_FILE: path.join(broken, "missing-reply.txt"),
      MARY_STATUS_FILE: path.join(broken, "status"),
      MARY_SESSION_FILE: path.join(broken, "session"),
      MARY_DELIVERY_FILE: path.join(broken, "delivery"),
    });
    assert.equal(newline.stdout, `${JSON.stringify({ reason: "no_final_message" })}\n`);
    assert.equal(newline.summary, "");
    assert.equal(newline.stdout.includes("ses_ab"), false);
    assert.equal(newline.stdout.includes("del_ab"), false);

    const mixed = tempDir();
    fs.writeFileSync(path.join(mixed, "status"), "timeout\n");
    fs.writeFileSync(path.join(mixed, "session"), "ses_keep\n");
    fs.writeFileSync(path.join(mixed, "delivery"), "del_bad::set-output\n");
    const kept = runVerdict(mixed, {
      MARY_REPLY_FILE: path.join(mixed, "missing-reply.txt"),
      MARY_STATUS_FILE: path.join(mixed, "status"),
      MARY_SESSION_FILE: path.join(mixed, "session"),
      MARY_DELIVERY_FILE: path.join(mixed, "delivery"),
    });
    assert.equal(kept.verdict.session_id, "ses_keep");
    assert.equal(Object.hasOwn(kept.verdict, "delivery_id"), false);
    assert.equal(kept.stdout.includes("Mary session: ses_keep"), true);
    assert.equal(kept.stdout.includes("Delivery:"), false);
    assert.equal(kept.stdout.includes("::"), false);
  });

  it("carries nonceMatched through later failures and withholds the session id", async () => {
    const reply = gateText(goodVerdict());
    const closed = await judgeReply(reply, expected(), {
      async getPull() {
        return { state: "closed", headSha: HEAD, baseRef: "master" };
      },
    });
    assert.equal(closed.reason, "pr_not_open");
    assert.equal(closed.nonceMatched, true);
    assert.equal(verdictDocument(closed, false, { sessionId: "ses_closed" }).session_id, "ses_closed");

    const moved = await judgeReply(reply, expected(), {
      async getPull() {
        return { state: "open", headSha: "c".repeat(40), baseRef: "master" };
      },
    });
    assert.equal(moved.reason, "head_moved");
    assert.equal(moved.nonceMatched, true);

    const base = await judgeReply(reply, expected(), {
      async getPull() {
        return { state: "open", headSha: HEAD, baseRef: "develop" };
      },
    });
    assert.equal(base.reason, "base_changed");
    assert.equal(base.nonceMatched, true);

    const api = await judgeReply(reply, expected(), {
      async getPull() {
        throw new Error("down");
      },
    });
    assert.equal(api.reason, "api_error");
    assert.equal(api.nonceMatched, true);
    assert.equal(verdictDocument(api, false, { sessionId: "ses_api" }).session_id, "ses_api");

    const mismatch = evaluateReply(gateText(goodVerdict({ nonce: "d".repeat(64) })), expected());
    assert.equal(mismatch.reason, "nonce_mismatch");
    assert.equal(mismatch.nonceMatched, false);
    assert.equal(Object.hasOwn(verdictDocument({ ...mismatch, outcome: "fail" }, false, { sessionId: "ses_no" }), "session_id"), false);

    const early = evaluateReply("no fence", expected());
    assert.equal(early.nonceMatched, false);

    const repo = evaluateReply(gateText(goodVerdict({ repo: "other/repo" })), expected());
    assert.equal(repo.reason, "repo_mismatch");
    assert.equal(repo.nonceMatched, true);

    const secret = evaluateReply(gateText(goodVerdict({
      findings: [{ id: "F1", severity: "low", title: "token ghp_abcdefghijklmnopqrstuvwxyz" }],
    })), expected());
    assert.equal(secret.nonceMatched, true);
    assert.equal(secret.withhold, true);
    assert.equal(Object.hasOwn(verdictDocument(secret, false, { sessionId: "ses_secret" }), "session_id"), false);

    const passed = evaluateReply(gateText(goodVerdict({ pr: null })), expected({ pr: null }));
    assert.equal(passed.nonceMatched, true);
    assert.equal(Object.hasOwn(verdictDocument(passed, false, { sessionId: "ses_bad::set-output" }), "session_id"), false);
  });

  it("the README states the lookup command and these failure lines", () => {
    const readme = fs.readFileSync(README, "utf8").replace(/\s+/g, " ");
    assert.match(readme, new RegExp(`agent-sdk session get <id> --prod --slug ${SLUG} --team ${TEAM} --view events`));
    assert.match(readme, /A hosted `ses_` session has no `cursor\.com\/agents` URL/);
    assert.match(readme, /The Validate step prints the session id after the nonce check passes/);
    assert.match(readme, /For `timeout`, `delivery_failed`, and `no_final_message`, that step/);
    assert.match(readme, /also prints the delivery id, and the session id and the same lookup command/);
    assert.match(readme, /when a session was allocated/);
  });
});
