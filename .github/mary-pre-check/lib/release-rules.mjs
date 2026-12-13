import { WORKFLOW_PATH } from "./config.mjs";

export function readMode(workflowText) {
  const lines = String(workflowText).split("\n");
  let inJobs = false;
  for (const line of lines) {
    if (/^jobs:/.test(line)) inJobs = true;
    if (inJobs) continue;
    const match = /^MARY_PRE_CHECK_MODE:\s*(\S+)\s*$/.exec(line.trim());
    if (match) return match[1];
  }
  return "";
}

export function selectTrustedRun(runs, sha) {
  const eligible = (runs ?? []).filter((run) =>
    run.path === WORKFLOW_PATH &&
    run.event === "push" &&
    run.head_branch === "master" &&
    run.head_sha === sha &&
    run.status === "completed",
  );
  eligible.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || String(b.id).localeCompare(String(a.id)));
  return eligible[0] ?? null;
}

export function verdictAllowsRelease(verdict, sha) {
  return verdict?.outcome === "pass" && verdict?.head_sha === sha;
}
