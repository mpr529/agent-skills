import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { LOOKUP_DELIVERY_REASONS, allowlistedDeliveryId, allowlistedSessionId, sessionLookupLines } from "./lib/report-plan.mjs";
import { evaluateReply } from "./lib/verdict-rules.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

export async function judgeReply(reply, expected, github) {
  const judged = evaluateReply(reply, expected);
  if (!judged.verdict && judged.reason !== "pass") {
    return { ...judged, outcome: "fail" };
  }
  const nonceMatched = judged.nonceMatched === true;
  if (expected.pr !== null && expected.pr !== undefined && github) {
    let fresh;
    try {
      fresh = await github.getPull(expected.pr);
    } catch {
      return { ok: false, reason: "api_error", outcome: "fail", verdict: null, withhold: false, nonceMatched };
    }
    if (fresh.state !== "open") {
      return { ok: false, reason: "pr_not_open", outcome: "fail", verdict: judged.verdict, withhold: false, nonceMatched };
    }
    if (fresh.headSha !== expected.headSha) {
      return { ok: false, reason: "head_moved", outcome: "fail", verdict: judged.verdict, withhold: false, nonceMatched };
    }
    if (fresh.baseRef !== "master") {
      return { ok: false, reason: "base_changed", outcome: "fail", verdict: judged.verdict, withhold: false, nonceMatched };
    }
  }
  return { ...judged, outcome: judged.ok ? "pass" : "fail" };
}

export function verdictLog(judged) {
  if (judged.verdict && !judged.withhold) {
    return JSON.stringify({
      outcome: judged.ok ? "pass" : "fail",
      reason: judged.reason,
      max_severity: judged.verdict.max_severity,
    });
  }
  return JSON.stringify({ reason: judged.reason });
}

function withSessionId(document, judged, sessionId) {
  if (judged.nonceMatched !== true || judged.withhold !== false) return document;
  const allowed = allowlistedSessionId(sessionId);
  if (allowed === "") return document;
  return { ...document, session_id: allowed };
}

export function verdictDocument(judged, gateFilesChanged, ids = {}) {
  const sessionId = ids.sessionId ?? "";
  if (judged.withhold || !judged.verdict) {
    return withSessionId({
      outcome: "fail",
      reason: judged.reason,
      head_sha: judged.verdict?.head_sha ?? "",
      gate_files_changed: gateFilesChanged === true,
      withheld: true,
    }, judged, sessionId);
  }
  return withSessionId({
    ...judged.verdict,
    outcome: judged.outcome,
    reason: judged.reason,
    gate_files_changed: gateFilesChanged === true,
    withheld: false,
  }, judged, sessionId);
}

function readIdFile(file, allow) {
  if (!file || !fs.existsSync(file)) return "";
  let raw;
  try {
    raw = fs.readFileSync(file, "utf8");
  } catch {
    return "";
  }
  if (raw.endsWith("\n")) raw = raw.slice(0, -1);
  if (raw.endsWith("\r")) raw = raw.slice(0, -1);
  return allow(raw);
}

function publishLookup(document) {
  const lines = sessionLookupLines({
    sessionId: document.session_id ?? "",
    deliveryId: document.delivery_id ?? "",
    reason: document.reason,
  });
  if (lines.length === 0) return;
  const text = `${lines.join("\n")}\n`;
  process.stdout.write(text);
  const summary = process.env.GITHUB_STEP_SUMMARY;
  if (summary) fs.appendFileSync(summary, text);
}

async function main() {
  const replyPath = process.env.MARY_REPLY_FILE;
  const outPath = process.env.MARY_VERDICT_OUT ?? path.join(HERE, "verdict.json");
  if (!replyPath || !fs.existsSync(replyPath)) {
    const statusPath = process.env.MARY_STATUS_FILE;
    const reason = statusPath && fs.existsSync(statusPath)
      ? fs.readFileSync(statusPath, "utf8").trim()
      : "cli_exit";
    const document = {
      outcome: "fail",
      reason: reason || "cli_exit",
      head_sha: process.env.MARY_HEAD_SHA ?? "",
      gate_files_changed: process.env.MARY_GATE_FILES === "true",
      withheld: true,
    };
    if (LOOKUP_DELIVERY_REASONS.has(document.reason)) {
      const deliveryId = readIdFile(process.env.MARY_DELIVERY_FILE, allowlistedDeliveryId);
      const sessionId = readIdFile(process.env.MARY_SESSION_FILE, allowlistedSessionId);
      if (deliveryId !== "") document.delivery_id = deliveryId;
      if (sessionId !== "") document.session_id = sessionId;
    }
    fs.writeFileSync(outPath, `${JSON.stringify(document)}\n`, { mode: 0o600 });
    process.stdout.write(`${JSON.stringify({ reason: document.reason })}\n`);
    publishLookup(document);
    return;
  }
  const reply = fs.readFileSync(replyPath, "utf8");
  const nonce = fs.readFileSync(process.env.MARY_NONCE_FILE, "utf8").trim().split("\n")[0];
  const pr = process.env.MARY_PR === "none" || process.env.MARY_PR === "" ? null : Number(process.env.MARY_PR);
  const expected = {
    nonce,
    repo: "Workiva/agent-skills",
    pr,
    baseSha: process.env.MARY_BASE_SHA,
    headSha: process.env.MARY_HEAD_SHA,
  };
  let github = null;
  if (pr !== null) {
    const { githubFetch } = await import("./lib/github.mjs");
    github = githubFetch({ token: process.env.GITHUB_TOKEN ?? "", repo: expected.repo });
  }
  const judged = await judgeReply(reply, expected, github);
  const sessionId = readIdFile(process.env.MARY_SESSION_FILE, allowlistedSessionId);
  const document = verdictDocument(judged, process.env.MARY_GATE_FILES === "true", { sessionId });
  fs.writeFileSync(process.env.MARY_VERDICT_OUT ?? path.join(HERE, "verdict.json"), `${JSON.stringify(document)}\n`, { mode: 0o600 });
  process.stdout.write(`${verdictLog(judged)}\n`);
  publishLookup(document);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    process.exitCode = 1;
  });
}
