import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { CHECK_NAME, SPOOF_RELIST_MS, WORKFLOW_PATH } from "./lib/config.mjs";
import { logBlock, planReport, releaseAnnotation, sameNameSpoofs, summaryText } from "./lib/report-plan.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

function failureReason(input) {
  const needs = input.needs ?? {};
  if (input.cancelled || needs.ask === "cancelled" || needs.collect === "cancelled") return "cancelled";
  if (!input.verdict && needs.install === "failure") return "install_error";
  if (!input.verdict && needs.callMary === true && needs.install === "skipped") return "unexpected_skip";
  if (!input.verdict && needs.callMary === true && needs.ask === "skipped" && needs.install === "success") {
    return "unexpected_skip";
  }
  if (!input.verdict && needs.ask === "failure") return "cli_exit";
  return null;
}

export async function buildReport(input, deps) {
  const mode = input.mode ?? "";
  const forced = failureReason(input);
  let reason = forced ?? input.reason ?? "api_error";
  let outcome = "fail";
  let headSha = input.headSha ?? "";
  let findings = [];
  let statusReason = "";
  let maxSeverity = "";
  let gateFilesChanged = input.gateFilesChanged === true;
  let draft = reason === "draft";
  if (input.verdict && !forced) {
    outcome = input.verdict.outcome === "pass" ? "pass" : "fail";
    reason = input.verdict.reason ?? reason;
    headSha = input.verdict.head_sha || headSha;
    findings = input.verdict.withheld ? [] : input.verdict.findings ?? [];
    statusReason = input.verdict.withheld ? "" : input.verdict.status_reason ?? "";
    maxSeverity = input.verdict.max_severity ?? "";
    gateFilesChanged = input.verdict.gate_files_changed === true || gateFilesChanged;
    draft = false;
  }
  if (reason === "cancelled" || reason === "unexpected_skip" || reason === "install_error" || reason === "cli_exit") {
    outcome = "fail";
  }
  const writeSummary = (plan, spoof) => {
    if (!deps.summaryFile) return;
    fs.appendFileSync(deps.summaryFile, `${summaryText({ plan, findings, statusReason, spoof })}\n`);
  };
  if (draft) {
    const plan = planReport({ mode, reason: "draft", outcome: "fail", draft: true, spoof: false, gateFilesChanged });
    writeSummary(plan, false);
    return { exitCode: plan.exitCode, reason: "draft", posted: false };
  }
  if (!/^[0-9a-f]{40}$/.test(headSha)) {
    const plan = planReport({ mode, reason, outcome: "fail", draft: false, spoof: false, gateFilesChanged });
    writeSummary(plan, false);
    return { exitCode: plan.exitCode, reason: plan.reason, posted: false };
  }
  const before = await deps.github.listCheckRuns(headSha);
  if (!before.complete) return { exitCode: 1, reason: "api_error" };
  let preExisting;
  try {
    preExisting = await foreignSameNameChecks(before.check_runs, { ourId: "", github: deps.github });
  } catch {
    return { exitCode: 1, reason: "api_error" };
  }
  const plan = planReport({
    mode,
    reason,
    outcome,
    draft,
    spoof: preExisting.length > 0,
    gateFilesChanged,
  });
  const summary = summaryText({ plan, findings, statusReason, spoof: preExisting.length > 0 });
  const created = await deps.github.createCheckRun({
    name: CHECK_NAME,
    head_sha: headSha,
    status: "completed",
    conclusion: plan.conclusion,
    external_id: String(input.runId),
    details_url: `https://github.com/Workiva/agent-skills/actions/runs/${input.runId}`,
    output: { title: plan.title.slice(0, 255), summary },
  });
  await deps.sleep(0);
  const immediate = await deps.github.listCheckRuns(headSha);
  await deps.sleep(deps.relistMs ?? SPOOF_RELIST_MS);
  const later = await deps.github.listCheckRuns(headSha);
  if (!immediate.complete || !later.complete) return { exitCode: 1, reason: "api_error" };
  let spoofs;
  try {
    spoofs = [
      ...await foreignSameNameChecks(immediate.check_runs, { ourId: created.id, github: deps.github }),
      ...await foreignSameNameChecks(later.check_runs, { ourId: created.id, github: deps.github }),
    ];
  } catch {
    return { exitCode: 1, reason: "api_error" };
  }
  const spoof = preExisting.length > 0 || spoofs.length > 0;
  const finalPlan = spoof
    ? planReport({ mode, reason: "spoofed_check", outcome: "fail", draft: false, spoof: true, gateFilesChanged })
    : plan;
  if (spoof) {
    const spoofSummary = summaryText({
      plan: finalPlan,
      findings,
      statusReason,
      spoof: true,
    });
    await deps.github.updateCheckRun(created.id, {
      conclusion: finalPlan.conclusion,
      output: { title: finalPlan.title.slice(0, 255), summary: spoofSummary },
    });
  }
  const shadow = finalPlan.shadow;
  const blocking = maxSeverity === "high" || maxSeverity === "critical";
  if (input.eventName === "push" && blocking && /^[0-9a-f]{40}$/.test(headSha)) {
    deps.writeStdout(`${releaseAnnotation(headSha, shadow)}\n`);
  }
  const alert = input.eventName === "push" && blocking
    ? (shadow ? "Release of this commit would be blocked." : "Release of this commit is blocked.")
    : "";
  if (deps.summaryFile) {
    fs.appendFileSync(deps.summaryFile, `${summaryText({ plan: finalPlan, findings, statusReason, spoof, pushAlert: alert })}\n`);
  }
  if (statusReason || findings.length > 0) {
    deps.writeStdout(`${logBlock(summaryText({ plan: finalPlan, findings, statusReason, spoof }))}\n`);
  }
  return { exitCode: finalPlan.exitCode, reason: finalPlan.reason, checkId: created.id, posted: true };
}

export async function foreignSameNameChecks(runs, { ourId, github }) {
  const spoofs = [];
  for (const run of sameNameSpoofs(runs, { ourId })) {
    const slug = run.app?.slug ?? "";
    const external = String(run.external_id ?? "");
    if (slug === "github-actions" && /^\d+$/.test(external)) {
      const info = await github.getWorkflowRun(external);
      if (info?.path === WORKFLOW_PATH) continue;
    }
    spoofs.push(run);
  }
  return spoofs;
}

async function main() {
  const verdictPath = process.env.MARY_VERDICT_PATH ?? "";
  let verdict = null;
  if (verdictPath && fs.existsSync(verdictPath)) verdict = JSON.parse(fs.readFileSync(verdictPath, "utf8"));
  const { githubFetch } = await import("./lib/github.mjs");
  const result = await buildReport(
    {
      mode: process.env.MARY_PRE_CHECK_MODE ?? "",
      reason: process.env.MARY_COLLECT_REASON ?? "",
      headSha: process.env.MARY_HEAD_SHA ?? verdict?.head_sha ?? "",
      runId: process.env.GITHUB_RUN_ID ?? "",
      eventName: process.env.GITHUB_EVENT_NAME ?? "",
      cancelled: process.env.MARY_CANCELLED === "true",
      gateFilesChanged: process.env.MARY_GATE_FILES === "true",
      verdict,
      needs: {
        callMary: process.env.MARY_CALL_MARY === "true",
        install: process.env.MARY_INSTALL_RESULT ?? "",
        ask: process.env.MARY_ASK_RESULT ?? "",
      },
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
