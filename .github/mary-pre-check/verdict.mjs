import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { evaluateReply } from "./lib/verdict-rules.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

export async function judgeReply(reply, expected, github) {
  const judged = evaluateReply(reply, expected);
  if (!judged.verdict && judged.reason !== "pass") {
    return { ...judged, outcome: "fail" };
  }
  if (expected.pr !== null && expected.pr !== undefined && github) {
    let fresh;
    try {
      fresh = await github.getPull(expected.pr);
    } catch {
      return { ok: false, reason: "api_error", outcome: "fail", verdict: null, withhold: false };
    }
    if (fresh.state !== "open") return { ok: false, reason: "pr_not_open", outcome: "fail", verdict: judged.verdict, withhold: false };
    if (fresh.headSha !== expected.headSha) {
      return { ok: false, reason: "head_moved", outcome: "fail", verdict: judged.verdict, withhold: false };
    }
    if (fresh.baseRef !== "master") {
      return { ok: false, reason: "base_changed", outcome: "fail", verdict: judged.verdict, withhold: false };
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

export function verdictDocument(judged, gateFilesChanged) {
  if (judged.withhold || !judged.verdict) {
    return {
      outcome: "fail",
      reason: judged.reason,
      head_sha: judged.verdict?.head_sha ?? "",
      gate_files_changed: gateFilesChanged === true,
      withheld: true,
    };
  }
  return {
    ...judged.verdict,
    outcome: judged.outcome,
    reason: judged.reason,
    gate_files_changed: gateFilesChanged === true,
    withheld: false,
  };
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
    fs.writeFileSync(outPath, `${JSON.stringify(document)}\n`, { mode: 0o600 });
    process.stdout.write(`${JSON.stringify({ reason: document.reason })}\n`);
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
  const document = verdictDocument(judged, process.env.MARY_GATE_FILES === "true");
  fs.writeFileSync(process.env.MARY_VERDICT_OUT ?? path.join(HERE, "verdict.json"), `${JSON.stringify(document)}\n`, { mode: 0o600 });
  process.stdout.write(`${verdictLog(judged)}\n`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    process.exitCode = 1;
  });
}
