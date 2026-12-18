import { DELIVERY_ID_RE, SESSION_ID_RE } from "./cli-shape.mjs";
import { BASE_BRANCH, CHECK_NAME, DETERMINATION_REASONS, GREEN_SEVERITIES, REPO, SEVERITIES, SLUG, TEAM, WORKFLOW_PATH } from "./config.mjs";
import { describeReason } from "./reason-text.mjs";
import { capSummary, escapeAnnotation, presentField, presentReason, presentTitle, wrapStopCommands } from "../escape.mjs";

const JOB_DETAILS_RE = new RegExp(`^https://github\\.com/${REPO}/actions/runs/([0-9]+)/job/[0-9]+$`);

export const DEFERRED_GATE_SUMMARY = "Deferred: changes Mary's own gate, needs code-owner review";

export const LOOKUP_DELIVERY_REASONS = new Set(["timeout", "delivery_failed", "no_final_message"]);

export function allowlistedSessionId(value) {
  return typeof value === "string" && SESSION_ID_RE.test(value) ? value : "";
}

export function allowlistedDeliveryId(value) {
  return typeof value === "string" && DELIVERY_ID_RE.test(value) ? value : "";
}

export function sessionLookupCommand(sessionId) {
  return `agent-sdk session get ${sessionId} --prod --slug ${SLUG} --team ${TEAM} --view events`;
}

// Same lines in the Validate step log and, when this verdict is the one shown,
// immediately after Mary's report. Delivery is only for a wait that produced no reply.
export function sessionLookupLines({ sessionId = "", deliveryId = "", reason = "" } = {}) {
  const lines = [];
  const session = allowlistedSessionId(sessionId);
  if (session !== "") {
    lines.push(`Mary session: ${session}`);
    lines.push(`Mary session lookup: ${sessionLookupCommand(session)}`);
  }
  if (LOOKUP_DELIVERY_REASONS.has(reason)) {
    const delivery = allowlistedDeliveryId(deliveryId);
    if (delivery !== "") lines.push(`Delivery: ${delivery}`);
  }
  return lines;
}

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
  const deferred = mode === "enforce" && !spoof && effective === "gate_files";
  const green = mode === "enforce" && !spoof && determined && effective === "pass" && GREEN_SEVERITIES.has(maxSeverity);
  const safeReason = escapeAnnotation(effective, 64);
  let title;
  let conclusion = "failure";
  let exitCode = 1;
  if (deferred) {
    title = DEFERRED_GATE_SUMMARY;
    conclusion = "skipped";
  } else if (green) {
    title = maxSeverity === "none" ? "Green: no findings" : `Green: max severity ${maxSeverity}`;
    conclusion = "success";
    exitCode = 0;
  } else if (effective === "draft") {
    title = "Red: Draft: not reviewed";
  } else {
    title = `Red (${safeReason})`;
  }
  return {
    conclusion,
    exitCode,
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
  verifyReason = "",
  sessionId = "",
  deliveryId = "",
  lookupReason = "",
}) {
  if (plan?.conclusion === "skipped") return DEFERRED_GATE_SUMMARY;
  const lines = [
    plan.title,
    `${CHECK_NAME}: ${plan.green ? "green" : "red"}`,
    `Mary's determination: ${plan.determined ? "made" : "not made"}`,
    `Max severity: ${plan.determined ? escapeAnnotation(plan.maxSeverity, 16) : "not determined"}`,
    `Reason: ${escapeAnnotation(plan.reason, 64)}`,
    escapeAnnotation(describeReason(plan.reason), 300),
  ];
  if (verifyReason) {
    lines.push(`Verify reason: ${escapeAnnotation(verifyReason, 64)}`, escapeAnnotation(describeReason(verifyReason), 300));
  }
  lines.push(reportUrl ? `Mary's report: ${reportUrl}` : "Mary's report: none. Mary was not called, or no worker run was started.");
  lines.push(...sessionLookupLines({ sessionId, deliveryId, reason: lookupReason }));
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
  if (spoof) lines.push(`Another check named ${CHECK_NAME} on this commit did not come from a pull_request_target run of this workflow, or from a push run of this workflow on ${BASE_BRANCH}.`);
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

// Parses a job URL. Spoof detection does not use this: the caller chooses details_url.
export function checkRunWorkflowRunId(check) {
  if (check?.app?.slug !== "github-actions") return null;
  const match = JOB_DETAILS_RE.exec(String(check.details_url ?? ""));
  return match ? match[1] : null;
}

export function checkSuiteId(value) {
  const raw = value && typeof value === "object" ? value.id : value;
  if (typeof raw === "number" && Number.isInteger(raw) && raw > 0) return String(raw);
  if (typeof raw === "string" && /^[1-9][0-9]*$/.test(raw)) return raw;
  return null;
}

export function sameCheckSuite(check, suiteId) {
  const want = checkSuiteId(suiteId);
  const got = checkSuiteId(check?.check_suite);
  return want !== null && got === want;
}

// pull_request_target runs the default-branch workflow for any head branch.
// A push runs the workflow file in the pushed commit, so only master is trusted.
export function isTrustedReviewRun(run) {
  if (run?.path !== WORKFLOW_PATH) return false;
  if (run.event === "pull_request_target") return true;
  return run.event === "push" && run.head_branch === BASE_BRANCH;
}
