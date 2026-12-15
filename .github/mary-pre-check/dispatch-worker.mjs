import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  BASE_BRANCH,
  REPO,
  WORKER_ACTOR,
  WORKER_POLL_MS,
  WORKER_TIMEOUT_MS,
  WORKER_WORKFLOW_FILE,
  WORKER_WORKFLOW_PATH,
} from "./lib/config.mjs";
import { readZipNamed } from "./lib/zip.mjs";

const RUN_ID_RE = /^[0-9]+$/;

export function workerRunUrl(runId) {
  return `https://github.com/${REPO}/actions/runs/${runId}`;
}

export function isTrustedWorkerRun(run) {
  return run?.path === WORKER_WORKFLOW_PATH &&
    run.event === "workflow_dispatch" &&
    run.head_branch === BASE_BRANCH &&
    run.actor === WORKER_ACTOR;
}

function jobResult(jobs, name) {
  const job = jobs.find((item) => item?.name === name);
  return job?.conclusion ?? job?.status ?? null;
}

export async function runWorker(input, deps) {
  const outcome = { runId: "", runUrl: "", verify: "", install: "", ask: "", reason: "", verdict: null };
  let dispatched;
  try {
    dispatched = await deps.github.dispatchWorkflow(WORKER_WORKFLOW_FILE, {
      ref: BASE_BRANCH,
      inputs: {
        entry_run_id: String(input.entryRunId),
        event_name: input.eventName,
        pr_number: input.prNumber,
        base_sha: input.baseSha,
        head_sha: input.headSha,
        gate_files: input.gateFiles ? "true" : "false",
      },
    });
  } catch {
    return { ...outcome, reason: "dispatch_error" };
  }
  if (!RUN_ID_RE.test(String(dispatched?.runId ?? ""))) return { ...outcome, reason: "dispatch_error" };
  outcome.runId = String(dispatched.runId);
  outcome.runUrl = workerRunUrl(outcome.runId);
  deps.recordRunId?.(outcome.runId);

  const started = deps.now();
  let run = null;
  for (;;) {
    try {
      run = await deps.github.getWorkflowRun(outcome.runId);
    } catch {
      run = null;
    }
    if (run?.status === "completed") break;
    if (deps.now() - started >= (deps.timeoutMs ?? WORKER_TIMEOUT_MS)) {
      try {
        await deps.github.cancelRun(outcome.runId);
      } catch {
        // The worker stops at its own job timeouts if the cancel call fails.
      }
      return { ...outcome, reason: "worker_timeout" };
    }
    await deps.sleep(deps.pollMs ?? WORKER_POLL_MS);
  }
  if (!isTrustedWorkerRun(run)) return { ...outcome, reason: "worker_mismatch" };

  let jobs;
  try {
    jobs = await deps.github.listJobs(outcome.runId);
  } catch {
    return { ...outcome, reason: "api_error" };
  }
  if (!jobs?.complete || !Array.isArray(jobs.jobs)) return { ...outcome, reason: "api_error" };
  outcome.verify = jobResult(jobs.jobs, "verify");
  outcome.install = jobResult(jobs.jobs, "install");
  outcome.ask = jobResult(jobs.jobs, "ask");

  let artifacts;
  try {
    artifacts = await deps.github.listArtifacts(outcome.runId);
  } catch {
    return { ...outcome, reason: "api_error" };
  }
  const artifact = (artifacts?.artifacts ?? []).find((item) => item?.name === "mary-pre-check-verdict" && item.expired !== true);
  if (!artifact) return outcome;
  let verdict;
  try {
    const entry = readZipNamed(await deps.github.downloadArtifact(artifact.id), "verdict.json");
    verdict = entry ? JSON.parse(entry.toString("utf8")) : null;
  } catch {
    return { ...outcome, reason: "missing_verdict" };
  }
  if (!verdict || typeof verdict !== "object" || Array.isArray(verdict)) return { ...outcome, reason: "missing_verdict" };
  if (verdict.head_sha && verdict.head_sha !== input.headSha) return { ...outcome, reason: "worker_mismatch" };
  return { ...outcome, verdict };
}

export async function cancelWorker({ cancelled, runId }, github) {
  if (!cancelled || !RUN_ID_RE.test(String(runId ?? ""))) return false;
  await github.cancelRun(runId);
  return true;
}

function writeJson(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(value)}\n`, { mode: 0o600 });
}

async function main() {
  const { githubFetch } = await import("./lib/github.mjs");
  const github = githubFetch({ token: process.env.GITHUB_TOKEN ?? "", repo: process.env.GITHUB_REPOSITORY ?? REPO });
  const runFile = process.env.MARY_WORKER_RUN_FILE ?? "";
  if (process.argv.includes("--cancel")) {
    const runId = runFile && fs.existsSync(runFile) ? fs.readFileSync(runFile, "utf8").trim() : "";
    await cancelWorker({ cancelled: process.env.MARY_JOB_CANCELLED === "true", runId }, github);
    return;
  }
  const outcome = await runWorker(
    {
      entryRunId: process.env.GITHUB_RUN_ID ?? "",
      eventName: process.env.GITHUB_EVENT_NAME ?? "",
      prNumber: process.env.MARY_PR ?? "",
      baseSha: process.env.MARY_BASE_SHA ?? "",
      headSha: process.env.MARY_HEAD_SHA ?? "",
      gateFiles: process.env.MARY_GATE_FILES === "true",
    },
    {
      github,
      now: () => Date.now(),
      sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
      recordRunId: (runId) => {
        if (runFile) fs.writeFileSync(runFile, `${runId}\n`, { mode: 0o600 });
      },
    },
  );
  const { verdict, ...summary } = outcome;
  writeJson(process.env.MARY_WORKER_OUT, summary);
  if (verdict) writeJson(process.env.MARY_VERDICT_PATH, verdict);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    try {
      writeJson(process.env.MARY_WORKER_OUT, { runId: "", runUrl: "", verify: "", install: "", ask: "", reason: "dispatch_error" });
    } catch {
      // The report step treats a missing outcome file as a dispatch error.
    }
    process.exitCode = 1;
  });
}
