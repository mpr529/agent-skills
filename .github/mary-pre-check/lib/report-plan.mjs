import { CHECK_NAME, DETERMINATION_REASONS, GREEN_SEVERITIES, REPO, SEVERITIES, WORKFLOW_PATH } from "./config.mjs";
import { describeReason } from "./reason-text.mjs";
import { capSummary, escapeAnnotation, presentField, presentReason, presentTitle, wrapStopCommands } from "../escape.mjs";

const JOB_DETAILS_RE = new RegExp(`^https://github\\.com/${REPO}/actions/runs/([0-9]+)/job/[0-9]+$`);

export function determination(verdict) {
  if (!verdict || verdict.withheld !== false) return { determined: false, maxSeverity: "" };
  if (!DETERMINATION_REASONS.has(verdict.reason)) return { determined: false, maxSeverity: "" };
  if (verdict.status !== "complete" || !SEVERITIES.includes(verdict.max_severity)) {
    return { determined: false, maxSeverity: "" };
  }
  return { determined: true, maxSeverity: verdict.max_severity };
}

export function planReview({ mode, reason, determined = false, maxSeverity = "", spoof = false }) {
  let effective = reason || "api_error";
  if (mode !== "enforce") effective = "unknown_mode";
  else if (spoof) effective = "spoofed_check";
  else if (determined && effective === "pass" && !GREEN_SEVERITIES.has(maxSeverity)) effective = "severity_moderate";
  const green = mode === "enforce" && !spoof && determined && effective === "pass" && GREEN_SEVERITIES.has(maxSeverity);
  const safeReason = escapeAnnotation(effective, 64);
  let title;
  if (green) title = maxSeverity === "none" ? "Green: no findings" : `Green: max severity ${maxSeverity}`;
  else if (effective === "draft") title = "Red: Draft: not reviewed";
  else title = `Red (${safeReason})`;
  return {
    conclusion: green ? "success" : "failure",
    exitCode: green ? 0 : 1,
    green,
    determined: determined === true && effective !== "unknown_mode" && effective !== "spoofed_check",
    maxSeverity: determined ? maxSeverity : "",
    title,
    reason: safeReason,
  };
}

export function releaseAnnotation(sha, shadow) {
  const safeSha = escapeAnnotation(sha, 64);
  const text = shadow
    ? `Mary pre-check: release of ${safeSha} would be blocked`
    : `Mary pre-check: release of ${safeSha} is blocked`;
  return `::error::${text}`;
}

export function summaryText({
  plan,
  findings = [],
  statusReason = "",
  reportUrl = "",
  gateFilesChanged = false,
  spoof = false,
  pushAlert = "",
  collectNotes = [],
}) {
  const lines = [
    plan.title,
    `${CHECK_NAME}: ${plan.green ? "green" : "red"}`,
    `Mary's determination: ${plan.determined ? "made" : "not made"}`,
    `Max severity: ${plan.determined ? escapeAnnotation(plan.maxSeverity, 16) : "not determined"}`,
    `Reason: ${escapeAnnotation(plan.reason, 64)}`,
    escapeAnnotation(describeReason(plan.reason), 300),
    reportUrl ? `Mary's report: ${reportUrl}` : "Mary's report: none. Mary was not called, or no worker run was started.",
  ];
  if (gateFilesChanged) lines.push("Gate files changed. Mary was still called.");
  for (const note of collectNotes ?? []) {
    if (typeof note === "string" && note !== "") {
      lines.push(presentField(escapeAnnotation(note, 200), 220));
    }
  }
  if (statusReason) lines.push(`Status reason: ${presentReason(statusReason)}`);
  for (const finding of findings) {
    lines.push(`${presentTitle(finding.severity)}: ${presentTitle(finding.title)}`);
  }
  if (spoof) lines.push(`Another check named ${CHECK_NAME} on this commit did not come from this workflow.`);
  if (pushAlert) lines.push(pushAlert);
  lines.push("Automated pre-check, not a security review.");
  return capSummary(lines.join("\n\n"));
}

export function logBlock(value) {
  return wrapStopCommands(value);
}

export function sameNameChecks(runs, name = CHECK_NAME) {
  return (runs ?? []).filter((run) => run?.name === name);
}

export function checkRunWorkflowRunId(check) {
  if (check?.app?.slug !== "github-actions") return null;
  const match = JOB_DETAILS_RE.exec(String(check.details_url ?? ""));
  return match ? match[1] : null;
}

export function isTrustedReviewRun(run) {
  return run?.path === WORKFLOW_PATH && (run.event === "pull_request_target" || run.event === "push");
}
