import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { escapeAnnotation } from "./escape.mjs";
import { detectCodeownersReductions } from "./lib/codeowners-diff.mjs";
import {
  BASE_BRANCH,
  DEBOUNCE_MS,
  MAX_CALLS_PER_PR_PER_UTC_DAY,
  MAX_CALLS_PER_REPO_PER_UTC_DAY,
  MAX_DIFF_FILES,
  MAX_PATCH_BYTES,
  MAX_TOTAL_PATCH_BYTES,
  REPO,
  VERIFY_ANNOTATION_TITLE,
  WORKER_ACTOR,
  WORKER_RUN_NAME_RE,
  WORKER_WORKFLOW_FILE,
  WORKFLOW_PATH,
} from "./lib/config.mjs";
import { codeownersPatternsSupported, ownedByAiEnablement } from "./lib/codeowners-match.mjs";
import { isCodeownersFile, isGateFile } from "./lib/gate-files.mjs";
import { writeCollectOutputs } from "./lib/outputs.mjs";
import { scanChannels } from "./tripwire.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SHA_RE = /^[0-9a-f]{40}$/;
const ZERO_SHA = "0".repeat(40);
const REQUIRED_SCRIPTS = [
  "collect.mjs",
  "tripwire.mjs",
  "ask-mary.mjs",
  "verdict.mjs",
  "escape.mjs",
  "report.mjs",
  "dispatch-worker.mjs",
  "bind-tree.mjs",
  "verify-tarballs.mjs",
  "check-sdk.mjs",
];

function fail(reason, fields = {}) {
  return {
    callMary: false,
    reason,
    prNumber: fields.prNumber ?? "",
    baseSha: fields.baseSha ?? "",
    headSha: fields.headSha ?? "",
    gateFilesChanged: false,
    channel: fields.channel ?? "",
    kind: fields.kind ?? "",
    file: fields.file ?? "",
    collectNotes: fields.collectNotes ?? [],
  };
}

function ready(fields, gateFilesChanged, collectNotes = []) {
  return {
    callMary: true,
    reason: gateFilesChanged ? "ready_gate_files" : "ready",
    prNumber: fields.prNumber ?? "",
    baseSha: fields.baseSha,
    headSha: fields.headSha,
    gateFilesChanged,
    channel: "",
    kind: "",
    file: "",
    collectNotes,
  };
}

function loadCodeowners(deps, root) {
  if (Object.hasOwn(deps, "codeownersText")) return deps.codeownersText;
  try {
    return fs.readFileSync(path.resolve(root, "../CODEOWNERS"), "utf8");
  } catch {
    return null;
  }
}

function changedPaths(file) {
  const paths = [];
  if (typeof file?.filename === "string" && file.filename !== "") paths.push(file.filename);
  const previous = file?.previous_filename;
  if (typeof previous === "string" && previous !== "" && previous !== file?.filename) paths.push(previous);
  return paths;
}

function formatTripwireNote(trip) {
  const rule = escapeAnnotation(trip.kind, 64);
  if (trip.file) {
    return `tripwire rule=${rule} file=${escapeAnnotation(trip.file, 160)}`;
  }
  return `tripwire rule=${rule} channel=${escapeAnnotation(trip.channel, 64)}`;
}

export function scriptsMissing(root) {
  return REQUIRED_SCRIPTS.filter((name) => !fs.existsSync(path.join(root, name)));
}

function sha(value) {
  return typeof value === "string" && SHA_RE.test(value) ? value : null;
}

function diffProblem(files) {
  if (!Array.isArray(files)) return "incomplete_diff";
  if (files.length > MAX_DIFF_FILES) return "incomplete_diff";
  let total = 0;
  for (const file of files) {
    const changes = Number(file?.additions ?? 0) + Number(file?.deletions ?? 0);
    const patch = file?.patch;
    if (changes > 0 && typeof patch !== "string") return "incomplete_diff";
    if (typeof patch === "string") {
      const bytes = Buffer.byteLength(patch);
      if (bytes > MAX_PATCH_BYTES) return "incomplete_diff";
      total += bytes;
      if (total > MAX_TOTAL_PATCH_BYTES) return "incomplete_diff";
    }
  }
  return null;
}

export function askJobCountsTowardCap(ask) {
  if (!ask || ask.conclusion === "skipped" || ask.status === "skipped") return false;
  if (ask.conclusion === "cancelled") {
    if (
      Array.isArray(ask.steps) &&
      ask.steps.length === 0 &&
      ask.runner_id === null &&
      ask.runner_name === null
    ) {
      return false;
    }
    if (Array.isArray(ask.steps) && ask.steps.length > 0) {
      const askStep = ask.steps.find((step) => step?.name === "Ask Mary");
      if (
        askStep &&
        askStep.started_at == null &&
        (askStep.conclusion === "skipped" || askStep.status === "queued")
      ) {
        return false;
      }
    }
  }
  return true;
}

async function countCalls(github, { pr, now, runId }) {
  const clock = typeof now === "function" ? now() : now;
  const day = clock.toISOString().slice(0, 10);
  const listed = await github.listWorkflowRuns({ created: `>=${day}T00:00:00Z`, workflow: WORKER_WORKFLOW_FILE });
  if (!listed?.complete || !Array.isArray(listed.runs)) return { error: "cap_unreadable" };
  let repoCount = 0;
  let prCount = 0;
  let prUnreadable = false;
  for (const run of listed.runs) {
    if (String(run.id) === String(runId)) continue;
    const jobs = await github.listJobs(run.id);
    if (!jobs?.complete || !Array.isArray(jobs.jobs)) return { error: "cap_unreadable" };
    const ask = jobs.jobs.find((job) => job.name === "ask");
    if (!askJobCountsTowardCap(ask)) continue;
    repoCount += 1;
    if (pr == null) continue;
    const named = WORKER_RUN_NAME_RE.exec(String(run.display_title ?? ""));
    if (!named) {
      prUnreadable = true;
    } else if (named[1] === String(pr)) {
      prCount += 1;
    }
  }
  if (pr != null && prUnreadable) return { error: "cap_unreadable" };
  if (repoCount >= MAX_CALLS_PER_REPO_PER_UTC_DAY) return { error: "cap_reached" };
  if (pr != null && prCount >= MAX_CALLS_PER_PR_PER_UTC_DAY) return { error: "cap_reached" };
  return { repoCount, prCount };
}

export async function evaluateCollect(input, deps) {
  const root = deps.root ?? HERE;
  if (scriptsMissing(root).length > 0) return fail("missing_scripts");
  const eventName = input.eventName;
  const payload = input.payload ?? {};
  const repository = input.repository;
  if (repository !== REPO) return fail("wrong_repo");

  if (eventName === "pull_request_target") {
    const pull = payload.pull_request ?? {};
    const headRepo = pull.head?.repo?.full_name ?? "";
    if (!headRepo || headRepo !== repository) return fail("fork_pr");
    const login = String(pull.user?.login ?? "");
    if (login === "dependabot[bot]" || login.startsWith("dependabot")) return fail("dependabot");
    const number = pull.number;
    if (typeof number !== "number" || !Number.isInteger(number) || number <= 0) return fail("invalid_pr");
    const headSha = sha(pull.head?.sha);
    const baseSha = sha(pull.base?.sha);
    if (!headSha || !baseSha) return fail("invalid_sha");
    const ctx = { prNumber: String(number), baseSha, headSha };
    if (pull.base?.ref !== BASE_BRANCH) return fail("base_not_master", ctx);
    if (pull.draft === true) {
      return fail("draft", ctx);
    }
    const mode = input.mode;
    if (mode !== "shadow" && mode !== "enforce") return fail("unknown_mode", ctx);
    let files;
    let commits;
    try {
      files = await deps.github.listPullFiles(number);
      commits = await deps.github.listPullCommits(number);
    } catch {
      return fail("api_error", ctx);
    }
    if (!files?.complete || !commits?.complete) return fail("incomplete_diff", ctx);
    if (diffProblem(files.files)) return fail("incomplete_diff", ctx);
    const names = files.files.flatMap((file) => changedPaths(file));
    const gateHits = names.filter((name) => isGateFile(name));
    let gateFilesChanged = false;
    const collectNotes = [];
    if (gateHits.length > 0) {
      const everyPathIsGate = names.every((name) => isGateFile(name));
      const touchesCodeowners = names.some((name) => isCodeownersFile(name));
      if (everyPathIsGate && !touchesCodeowners) {
        // Neutral only when every changed path, including a rename's previous
        // name, is an owned gate file and none of them is a CODEOWNERS file.
        // A non-gate path, or any CODEOWNERS path, falls through so the
        // tripwire runs and Mary is called.
        const text = loadCodeowners(deps, root);
        if (
          typeof text !== "string" ||
          !codeownersPatternsSupported(text) ||
          !names.every((name) => ownedByAiEnablement(text, name))
        ) {
          return fail("invalid_path", ctx);
        }
        return fail("gate_files", ctx);
      }
      gateFilesChanged = true;
      for (const file of files.files) {
        if (changedPaths(file).some((name) => isCodeownersFile(name))) {
          collectNotes.push(...detectCodeownersReductions(file.patch ?? ""));
        }
      }
    }
    const trip = scanChannels({
      files: files.files,
      title: pull.title ?? "",
      body: pull.body ?? "",
      commits: commits.commits.map((commit) => commit.message ?? ""),
      filenames: names,
    });
    if (trip.hit) {
      return fail("tripwire", {
        ...ctx,
        channel: trip.channel,
        kind: trip.kind,
        file: trip.file,
        collectNotes: [formatTripwireNote(trip)],
      });
    }
    await deps.sleep(deps.debounceMs ?? DEBOUNCE_MS);
    let fresh;
    try {
      fresh = await deps.github.getPull(number);
    } catch {
      return fail("api_error", ctx);
    }
    if (fresh.headSha !== headSha || fresh.baseRef !== BASE_BRANCH || fresh.state !== "open") {
      return fail("superseded", ctx);
    }
    try {
      const caps = await countCalls(deps.github, {
        pr: number,
        now: deps.now ?? new Date(),
        runId: input.runId,
      });
      if (caps.error) return fail(caps.error, ctx);
    } catch {
      return fail("cap_unreadable", ctx);
    }
    return ready(ctx, gateFilesChanged, collectNotes);
  }

  if (eventName === "push") {
    if (payload.ref !== "refs/heads/master") return fail("base_not_master");
    const headSha = sha(input.sha) ?? sha(payload.after);
    if (!headSha) return fail("invalid_sha");
    if (payload.before == null || payload.before === "") return fail("push_missing_before", { headSha });
    if (!sha(payload.before) && payload.before !== ZERO_SHA) return fail("invalid_sha", { headSha });
    if (payload.before === ZERO_SHA) return fail("push_zero_before", { headSha });
    const ctx = { prNumber: "", baseSha: payload.before, headSha };
    if (payload.forced === true) return fail("push_forced", ctx);
    const mode = input.mode;
    if (mode !== "shadow" && mode !== "enforce") return fail("unknown_mode", ctx);
    let compared;
    try {
      compared = await deps.github.compare(payload.before, headSha);
    } catch {
      return fail("api_error", ctx);
    }
    if (!compared?.complete) return fail("incomplete_diff", ctx);
    if (compared.status !== "ahead" && compared.status !== "identical") return fail("push_non_ancestor", ctx);
    if (diffProblem(compared.files)) return fail("incomplete_diff", ctx);
    const names = (compared.files ?? []).flatMap((file) => changedPaths(file));
    const gateFilesChanged = names.some((name) => isGateFile(name));
    const collectNotes = [];
    for (const file of compared.files ?? []) {
      if (changedPaths(file).some((name) => isCodeownersFile(name))) {
        collectNotes.push(...detectCodeownersReductions(file.patch ?? ""));
      }
    }
    const trip = scanChannels({
      files: compared.files ?? [],
      title: "",
      body: "",
      commits: (compared.commits ?? []).map((commit) => commit.message ?? ""),
      filenames: names,
    });
    if (trip.hit) {
      return fail("tripwire", {
        ...ctx,
        channel: trip.channel,
        kind: trip.kind,
        file: trip.file,
        collectNotes: [formatTripwireNote(trip)],
      });
    }
    await deps.sleep(deps.debounceMs ?? DEBOUNCE_MS);
    let ref;
    try {
      ref = await deps.github.getRef("heads/master");
    } catch {
      return fail("api_error", ctx);
    }
    if (ref.sha !== headSha) return fail("superseded", ctx);
    try {
      const caps = await countCalls(deps.github, { pr: null, now: deps.now ?? new Date(), runId: input.runId });
      if (caps.error) return fail(caps.error, ctx);
    } catch {
      return fail("cap_unreadable", ctx);
    }
    return ready(ctx, gateFilesChanged, collectNotes);
  }

  return fail("wrong_repo");
}

export async function evaluateDispatch(input, deps) {
  const prNumber = String(input.prNumber ?? "");
  const ctx = { prNumber, baseSha: sha(input.baseSha) ?? "", headSha: sha(input.headSha) ?? "" };
  if (input.actor !== WORKER_ACTOR || input.ref !== `refs/heads/${BASE_BRANCH}`) return fail("dispatch_mismatch", ctx);
  if (input.repository !== REPO) return fail("wrong_repo", ctx);
  if (!ctx.baseSha || !ctx.headSha) return fail("invalid_sha", ctx);
  if (!/^[0-9]+$/.test(String(input.entryRunId ?? ""))) return fail("dispatch_mismatch", ctx);
  let entry;
  try {
    entry = await deps.github.getWorkflowRun(input.entryRunId);
  } catch {
    return fail("api_error", ctx);
  }
  if (
    entry?.path !== WORKFLOW_PATH ||
    entry.event !== input.entryEvent ||
    entry.status === "completed" ||
    entry.head_sha !== ctx.headSha
  ) {
    return fail("dispatch_mismatch", ctx);
  }
  const collectDeps = { ...deps, debounceMs: 0 };
  let result;
  if (input.entryEvent === "pull_request_target") {
    if (!/^[1-9][0-9]*$/.test(prNumber)) return fail("invalid_pr", ctx);
    let pull;
    try {
      pull = await deps.github.getPullPayload(Number(prNumber));
    } catch {
      return fail("api_error", ctx);
    }
    if (pull?.state !== "open") return fail("superseded", ctx);
    result = await evaluateCollect(
      { eventName: "pull_request_target", repository: input.repository, payload: { pull_request: pull }, sha: "", runId: input.runId, mode: input.mode },
      collectDeps,
    );
  } else if (input.entryEvent === "push") {
    if (prNumber !== "") return fail("dispatch_mismatch", ctx);
    result = await evaluateCollect(
      {
        eventName: "push",
        repository: input.repository,
        payload: { ref: `refs/heads/${BASE_BRANCH}`, before: ctx.baseSha, after: ctx.headSha, forced: false },
        sha: ctx.headSha,
        runId: input.runId,
        mode: input.mode,
      },
      collectDeps,
    );
  } else {
    return fail("dispatch_mismatch", ctx);
  }
  if (!result.callMary) return result;
  const gateFiles = input.gateFiles === "true";
  if (
    result.prNumber !== prNumber ||
    result.baseSha !== ctx.baseSha ||
    result.headSha !== ctx.headSha ||
    (result.reason === "ready_gate_files") !== gateFiles
  ) {
    return fail("dispatch_mismatch", ctx);
  }
  return result;
}

function encodeCollectNotes(notes) {
  if (!Array.isArray(notes) || notes.length === 0) return "";
  const capped = [];
  for (const item of notes) {
    const clean = escapeAnnotation(item, 200);
    const next = JSON.stringify([...capped, clean]);
    if (next.length > 2048) break;
    capped.push(clean);
  }
  return capped.length > 0 ? JSON.stringify(capped) : "";
}

function toOutputs(result) {
  return {
    call_mary: result.callMary ? "true" : "false",
    reason: result.reason,
    pr_number: result.prNumber,
    base_sha: result.baseSha,
    head_sha: result.headSha,
    collect_notes: encodeCollectNotes(result.collectNotes),
  };
}

// The review job reads the annotation back from the worker's verify job.
// The reason is printed only after writeCollectOutputs has allow-listed it.
export function decisionLines(outputs, { annotate = false } = {}) {
  const lines = [`Mary gate: call_mary=${outputs.call_mary} reason=${outputs.reason}`];
  if (annotate && outputs.call_mary !== "true") lines.push(`::error title=${VERIFY_ANNOTATION_TITLE}::${outputs.reason}`);
  return lines;
}

export function buildDeps({ github } = {}) {
  return {
    github,
    root: HERE,
    sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  };
}

async function mainDispatch(repository) {
  const { githubFetch } = await import("./lib/github.mjs");
  const result = await evaluateDispatch(
    {
      actor: process.env.GITHUB_ACTOR ?? "",
      ref: process.env.GITHUB_REF ?? "",
      repository,
      runId: process.env.GITHUB_RUN_ID ?? "",
      mode: process.env.MARY_REVIEW_MODE ?? "",
      entryRunId: process.env.MARY_ENTRY_RUN_ID ?? "",
      entryEvent: process.env.MARY_ENTRY_EVENT ?? "",
      prNumber: process.env.MARY_PR ?? "",
      baseSha: process.env.MARY_BASE_SHA ?? "",
      headSha: process.env.MARY_HEAD_SHA ?? "",
      gateFiles: process.env.MARY_GATE_FILES ?? "",
    },
    buildDeps({ github: githubFetch({ token: process.env.GITHUB_TOKEN ?? "", repo: repository }) }),
  );
  const outputs = writeCollectOutputs(toOutputs(result));
  for (const line of decisionLines(outputs, { annotate: true })) console.log(line);
  if (!result.callMary) process.exitCode = 1;
}

async function main() {
  const eventName = process.env.GITHUB_EVENT_NAME ?? "";
  const repository = process.env.GITHUB_REPOSITORY ?? "";
  if (eventName === "workflow_dispatch") {
    await mainDispatch(repository);
    return;
  }
  const eventPath = process.env.GITHUB_EVENT_PATH;
  if (!eventPath) {
    writeCollectOutputs(toOutputs(fail("api_error")));
    process.exitCode = 1;
    return;
  }
  const payload = JSON.parse(fs.readFileSync(eventPath, "utf8"));
  const { githubFetch } = await import("./lib/github.mjs");
  const result = await evaluateCollect(
    {
      eventName,
      repository,
      payload,
      sha: process.env.GITHUB_SHA ?? "",
      runId: process.env.GITHUB_RUN_ID ?? "",
      mode: process.env.MARY_PRE_CHECK_MODE ?? "",
    },
    buildDeps({ github: githubFetch({ token: process.env.GITHUB_TOKEN ?? "", repo: repository }) }),
  );
  const outputs = writeCollectOutputs(toOutputs(result));
  for (const line of decisionLines(outputs)) console.log(line);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    const name = error instanceof Error ? error.name : "Error";
    const message = error instanceof Error ? error.message : "collect failed";
    console.error(`::error::${escapeAnnotation(name, 64)}: ${escapeAnnotation(message, 200)}`);
    try {
      writeCollectOutputs(toOutputs(fail("api_error")));
    } catch {
      // Output file may be unavailable; exitCode still fails closed.
    }
    process.exitCode = 1;
  });
}
