import { CHECK_NAME } from "./config.mjs";
import { describeReason } from "./reason-text.mjs";
import { capSummary, escapeAnnotation, presentField, presentReason, presentTitle, wrapStopCommands } from "../escape.mjs";

export function resolveMode(value) {
  if (value === "shadow") return { mode: "shadow", known: true };
  if (value === "enforce") return { mode: "enforce", known: true };
  return { mode: "enforce", known: false };
}

export function planReport({ mode, reason, outcome, draft = false, spoof = false, gateFilesChanged = false }) {
  const resolved = resolveMode(mode);
  const rawReason = resolved.known ? reason : "unknown_mode";
  const effectiveReason = escapeAnnotation(rawReason, 64);
  const failing = !resolved.known || spoof || outcome !== "pass" || (rawReason && rawReason !== "pass" && rawReason !== "ready" && rawReason !== "ready_gate_files");
  if (draft && resolved.known && !spoof) {
    return {
      conclusion: "neutral",
      title: "Draft: not reviewed",
      exitCode: 0,
      reason: "draft",
      shadow: resolved.mode === "shadow",
    };
  }
  if (resolved.mode === "shadow" && resolved.known) {
    const title = failing ? `SHADOW: would FAIL (${effectiveReason})` : "SHADOW: would pass";
    return {
      conclusion: "neutral",
      title: spoof ? `${title}; duplicate check` : title,
      exitCode: 0,
      reason: effectiveReason,
      shadow: true,
      gateFilesChanged,
    };
  }
  const title = failing ? `FAIL (${effectiveReason})` : "pass";
  return {
    conclusion: failing ? "failure" : "success",
    title: spoof ? `${title}; duplicate check` : title,
    exitCode: failing ? 1 : 0,
    reason: effectiveReason,
    shadow: false,
    gateFilesChanged,
  };
}

export function releaseAnnotation(sha, shadow) {
  const safeSha = escapeAnnotation(sha, 64);
  const text = shadow
    ? `Mary pre-check: release of ${safeSha} would be blocked`
    : `Mary pre-check: release of ${safeSha} is blocked`;
  return `::error::${text}`;
}

export function summaryText({ plan, findings = [], statusReason = "", spoof = false, pushAlert = "", collectNotes = [] }) {
  const lines = [
    plan.title,
    `Reason: ${escapeAnnotation(plan.reason, 64)}`,
    escapeAnnotation(describeReason(plan.reason), 300),
    "Automated pre-check, not a security review.",
    "The posted check is forgeable until a non-forgeable identity exists.",
  ];
  if (plan.gateFilesChanged) lines.push("Gate files changed. Mary was still called.");
  for (const note of collectNotes ?? []) {
    if (typeof note === "string" && note !== "") {
      lines.push(presentField(escapeAnnotation(note, 200), 220));
    }
  }
  if (statusReason) lines.push(`Status reason: ${presentReason(statusReason)}`);
  for (const finding of findings) {
    lines.push(`${presentTitle(finding.severity)}: ${presentTitle(finding.title)}`);
  }
  if (spoof) lines.push("A same-name check run on this SHA was not posted by this job.");
  if (pushAlert) lines.push(pushAlert);
  return capSummary(lines.join("\n"));
}

export function logBlock(value) {
  return wrapStopCommands(value);
}

export function sameNameSpoofs(runs, { name = CHECK_NAME, ourId }) {
  return (runs ?? []).filter((run) => run.name === name && String(run.id) !== String(ourId));
}
