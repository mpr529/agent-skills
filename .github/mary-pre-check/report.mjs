import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { CHECK_NAME, DETERMINATION_REASONS, SPOOF_RELIST_MS } from "./lib/config.mjs";
import {
  checkSuiteId,
  DEFERRED_GATE_SUMMARY,
  determination,
  isTrustedReviewRun,
  logBlock,
  planReview,
  releaseAnnotation,
  reviewJobDetailsUrl,
  sameNameChecks,
  summaryText,
} from "./lib/report-plan.mjs";

const SHA_RE = /^[0-9a-f]{40}$/;
const CONCLUSIONS = new Set(["success", "failure", "neutral"]);

export function failureReason(input) {
  if (input.cancelled) return "cancelled";
  if (!input.callMary) return null;
  const worker = input.worker;
  if (!worker) return "dispatch_error";
  if (worker.reason) return worker.reason;
  if (input.verdict) return null;
  if (worker.verify !== "success") return "worker_rejected";
  if (worker.install === "failure") return "install_error";
  if (worker.install !== "success") return "unexpected_skip";
  if (worker.ask === "failure") return "cli_exit";
  if (worker.ask === "cancelled") return "cancelled";
  if (worker.ask !== "success") return "unexpected_skip";
  return "missing_verdict";
}

// Suite ids come from this workflow's runs for the head SHA. details_url is ignored.
function trustedSuiteIds(runs, headSha) {
  const suites = new Set();
  for (const run of runs) {
    if (!isTrustedReviewRun(run)) continue;
    if (run.head_sha !== headSha) return null;
    const id = checkSuiteId(run.check_suite_id ?? run.check_suite);
    if (id === null) return null;
    suites.add(id);
  }
  return suites;
}

async function loadTrustedSuites(github, headSha) {
  const listed = await github.listRunsForHead(headSha);
  if (!listed?.complete || !Array.isArray(listed.runs)) return null;
  return trustedSuiteIds(listed.runs, headSha);
}

async function loadNamedChecks(github, headSha) {
  const listed = await github.listCheckRuns(headSha, CHECK_NAME);
  if (!listed?.complete || !Array.isArray(listed.check_runs)) return null;
  return sameNameChecks(listed.check_runs);
}

export async function findSpoofs(github, headSha, { sleep, relistMs = SPOOF_RELIST_MS }) {
  try {
    const firstSuites = await loadTrustedSuites(github, headSha);
    if (firstSuites === null) return { error: "api_error" };
    const firstChecks = await loadNamedChecks(github, headSha);
    if (firstChecks === null) return { error: "api_error" };
    await sleep(relistMs);
    const laterSuites = await loadTrustedSuites(github, headSha);
    if (laterSuites === null) return { error: "api_error" };
    const laterChecks = await loadNamedChecks(github, headSha);
    if (laterChecks === null) return { error: "api_error" };
    const trusted = new Set([...firstSuites, ...laterSuites]);
    for (const check of [...firstChecks, ...laterChecks]) {
      const suite = checkSuiteId(check?.check_suite);
      if (suite === null) return { error: "api_error" };
      if (!trusted.has(suite)) return { spoof: true };
    }
    return { spoof: false };
  } catch {
    return { error: "api_error" };
  }
}

async function postReviewCheck(github, { headSha, runId, plan, summary }) {
  if (!github || typeof github.listJobs !== "function" || typeof github.createCheckRun !== "function") return false;
  if (!CONCLUSIONS.has(plan.conclusion)) return false;
  let listed;
  try {
    listed = await github.listJobs(runId);
  } catch {
    return false;
  }
  if (!listed?.complete || !Array.isArray(listed.jobs)) return false;
  const detailsUrl = reviewJobDetailsUrl(listed.jobs, runId);
  if (!detailsUrl) return false;
  const deferred = plan.conclusion === "neutral";
  try {
    await github.createCheckRun({
      sha: headSha,
      conclusion: plan.conclusion,
      detailsUrl,
      output: {
        title: deferred ? DEFERRED_GATE_SUMMARY : plan.title,
        summary: deferred ? DEFERRED_GATE_SUMMARY : summary,
      },
    });
  } catch {
    return false;
  }
  return true;
}

export async function buildReport(input, deps) {
  const forced = failureReason(input);
  let reason = forced ?? input.reason ?? "";
  if (!forced && !input.verdict && (reason === "ready" || reason === "ready_gate_files")) reason = "api_error";
  const headSha = input.headSha ?? "";
  const worker = input.worker ?? null;
  const verdict = forced ? null : input.verdict ?? null;
  let findings = [];
  let statusReason = "";
  let gateFilesChanged = input.gateFilesChanged === true;
  let judged = { determined: false, maxSeverity: "" };
  if (verdict) {
    reason = typeof verdict.reason === "string" ? verdict.reason : "missing_verdict";
    findings = verdict.withheld === false && Array.isArray(verdict.findings) ? verdict.findings : [];
    statusReason = verdict.withheld === false ? verdict.status_reason ?? "" : "";
    gateFilesChanged = verdict.gate_files_changed === true || gateFilesChanged;
    judged = determination(verdict);
    if (!judged.determined && DETERMINATION_REASONS.has(reason)) reason = "invalid_status";
  }
  let spoof = false;
  if (SHA_RE.test(headSha) && deps.github) {
    const found = await findSpoofs(deps.github, headSha, { sleep: deps.sleep, relistMs: deps.relistMs });
    if (found.error) {
      reason = found.error;
      judged = { determined: false, maxSeverity: "" };
    } else {
      spoof = found.spoof;
    }
  }
  const plan = planReview({ mode: input.mode, reason, determined: judged.determined, maxSeverity: judged.maxSeverity, spoof });
  const blocking = verdict?.withheld === false && (verdict.max_severity === "high" || verdict.max_severity === "critical");
  const releaseShadow = input.releaseMode !== "enforce";
  let pushAlert = "";
  if (input.eventName === "push" && blocking && SHA_RE.test(headSha)) {
    deps.writeStdout(`${releaseAnnotation(headSha, releaseShadow)}\n`);
    pushAlert = releaseShadow ? "Release of this commit would be blocked." : "Release of this commit is blocked.";
  }
  const summary = summaryText({
    plan,
    findings,
    statusReason,
    reportUrl: worker?.runUrl ?? "",
    gateFilesChanged,
    spoof,
    pushAlert,
    collectNotes: Array.isArray(input.collectNotes) ? input.collectNotes : [],
  });
  if (deps.summaryFile) fs.appendFileSync(deps.summaryFile, `${summary}\n`);
  deps.writeStdout(`${logBlock(summary)}\n`);
  let exitCode = plan.exitCode;
  if (!SHA_RE.test(headSha)) {
    exitCode = 1;
  } else {
    const posted = await postReviewCheck(deps.github, { headSha, runId: input.runId, plan, summary });
    if (!posted) exitCode = 1;
  }
  return { exitCode, reason: plan.reason, green: plan.green, summary };
}

function parseCollectNotes(raw) {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((item) => typeof item === "string") : [];
  } catch {
    return [];
  }
}

function readJson(file) {
  if (!file || !fs.existsSync(file)) return null;
  try {
    const parsed = JSON.parse(fs.readFileSync(file, "utf8"));
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

async function main() {
  const { githubFetch } = await import("./lib/github.mjs");
  const result = await buildReport(
    {
      mode: process.env.MARY_REVIEW_MODE ?? "",
      releaseMode: process.env.MARY_PRE_CHECK_MODE ?? "",
      reason: process.env.MARY_COLLECT_REASON ?? "",
      headSha: process.env.MARY_HEAD_SHA ?? "",
      runId: process.env.GITHUB_RUN_ID ?? "",
      eventName: process.env.GITHUB_EVENT_NAME ?? "",
      cancelled: process.env.MARY_CANCELLED === "true",
      callMary: process.env.MARY_CALL_MARY === "true",
      gateFilesChanged: process.env.MARY_GATE_FILES === "true",
      collectNotes: parseCollectNotes(process.env.MARY_COLLECT_NOTES ?? ""),
      worker: readJson(process.env.MARY_WORKER_OUT),
      verdict: readJson(process.env.MARY_VERDICT_PATH),
    },
    {
      github: githubFetch({
        token: process.env.GITHUB_TOKEN ?? "",
        repo: process.env.GITHUB_REPOSITORY ?? "Workiva/agent-skills",
      }),
      sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
      writeStdout: (text) => process.stdout.write(text),
      summaryFile: process.env.GITHUB_STEP_SUMMARY,
    },
  );
  process.exitCode = result.exitCode;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    process.exitCode = 1;
  });
}
