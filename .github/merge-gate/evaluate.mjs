// Decides the merge-gate check from the default-branch copy of this script.
// The workflow passes pull request fields in the environment. This file does not read the event payload.
// A pull request that changes this file is still judged by the copy on master.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const REPO = "Workiva/agent-skills";
export const POLL_MS = 30_000;
export const DEADLINE_MS = 98 * 60 * 1000;
export const ATTEMPTS = 3;

const API = "https://api.github.com";
const MAX_CHECKS = 20;
const MAX_PAGES = 20;
const SHA_RE = /^[0-9a-f]{40}$/;
const PR_RE = /^[1-9][0-9]{0,9}$/;
const CELL_MAX = 300;
const JOB_URL_RE = /^https:\/\/github\.com\/Workiva\/agent-skills\/actions\/runs\/([0-9]{1,20})\/job\/[0-9]{1,20}$/;
const MARY_WORKFLOW = ".github/workflows/mary-pre-check.yml";
const TRUSTED_REFS = new Set(["master", "refs/heads/master"]);

// Mary is the only name pinned to a workflow. The variable can still name other checks.
// Those stay matched by check name, which a pull_request workflow can redefine.
export const TRUSTED_PRODUCERS = Object.freeze({
  "Mary Infosec Review": Object.freeze({
    path: MARY_WORKFLOW,
    event: "pull_request_target",
  }),
});

export function sanitizeSummary(value) {
  const text = String(value ?? "")
    .replace(/[\r\n\u2028\u2029]+/g, " ")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .replaceAll("|", "/")
    .replaceAll("::", ":\u200b:");
  if (text.length <= CELL_MAX) return text;
  return `${text.slice(0, CELL_MAX)}...`;
}

function reject(reason) {
  return { ok: false, reason };
}

function finishNames(list) {
  if (!Array.isArray(list) || list.length < 1 || list.length > MAX_CHECKS) {
    return reject("REQUIRED_CHECKS must list 1 to 20 distinct non-empty check names.");
  }
  const seen = new Set();
  for (const name of list) {
    if (typeof name !== "string" || name.trim() === "") return reject("REQUIRED_CHECKS is malformed.");
    if (name === "merge-gate") return reject("REQUIRED_CHECKS includes the name merge-gate.");
    if (seen.has(name)) return reject("REQUIRED_CHECKS lists a check name more than once.");
    seen.add(name);
  }
  return { ok: true, checks: list, allowNeutral: false };
}

function finishAllow(allow) {
  if (!Array.isArray(allow)) return reject("REQUIRED_CHECKS allow may list only neutral.");
  const seen = new Set();
  for (const item of allow) {
    if (item !== "neutral" || seen.has(item)) return reject("REQUIRED_CHECKS allow may list only neutral.");
    seen.add(item);
  }
  return { ok: true, allowNeutral: seen.has("neutral") };
}

function parseJson(text) {
  try {
    return { ok: true, value: JSON.parse(text) };
  } catch {
    return reject("REQUIRED_CHECKS is malformed.");
  }
}

export function parseRequiredChecks(raw) {
  if (raw == null) return reject("REQUIRED_CHECKS is unset.");
  if (typeof raw !== "string") return reject("REQUIRED_CHECKS is malformed.");
  const trimmed = raw.trim();
  if (trimmed === "") return reject("REQUIRED_CHECKS is empty.");
  if (trimmed.startsWith("[")) {
    const parsed = parseJson(trimmed);
    if (!parsed.ok) return parsed;
    return finishNames(parsed.value);
  }
  if (trimmed.startsWith("{")) {
    const parsed = parseJson(trimmed);
    if (!parsed.ok) return parsed;
    const value = parsed.value;
    if (!value || typeof value !== "object" || Array.isArray(value)) return reject("REQUIRED_CHECKS is malformed.");
    for (const key of Object.keys(value)) {
      if (key !== "checks" && key !== "allow") return reject("REQUIRED_CHECKS is malformed.");
    }
    if (!Object.hasOwn(value, "checks")) return reject("REQUIRED_CHECKS is malformed.");
    const names = finishNames(value.checks);
    if (!names.ok) return names;
    if (!Object.hasOwn(value, "allow")) return names;
    const allow = finishAllow(value.allow);
    if (!allow.ok) return allow;
    return { ok: true, checks: names.checks, allowNeutral: allow.allowNeutral };
  }
  const lines = trimmed.split(/\r?\n/).map((line) => line.trim()).filter((line) => line !== "");
  return finishNames(lines);
}

function normalizeRepoPath(filePath) {
  const raw = String(filePath ?? "").replaceAll("\\", "/");
  if (raw === "" || raw.startsWith("/") || raw.includes("\0")) return null;
  const parts = [];
  for (const segment of raw.split("/")) {
    if (segment === "" || segment === ".") continue;
    if (segment === "..") {
      if (parts.length === 0) return null;
      parts.pop();
    } else {
      parts.push(segment);
    }
  }
  if (parts.length === 0) return null;
  return parts.join("/");
}

// Fail closed for the master copy of the gate. A path that cannot be normalized
// is treated as a hit so a traversal cannot hide an edit.
export function isMergeGateDiffPath(filePath) {
  const norm = normalizeRepoPath(filePath);
  if (norm === null) return true;
  if (norm === ".github/workflows/merge-gate.yml") return true;
  if (norm === ".github/merge-gate" || norm.startsWith(".github/merge-gate/")) return true;
  return false;
}

// API version 2022-11-28 returns the workflow file alone. The documented example
// also appends @<branch>. Only master refs of this file count. Any other ref fails.
export function isTrustedWorkflowPath(pathValue, filePath) {
  if (typeof pathValue !== "string" || typeof filePath !== "string") return false;
  if (pathValue.length > 300 || pathValue.includes("\\") || pathValue.includes("..") || /\s/.test(pathValue)) return false;
  let rest = pathValue;
  const prefix = `${REPO}/`;
  if (rest.startsWith(prefix)) rest = rest.slice(prefix.length);
  const at = rest.indexOf("@");
  const file = at === -1 ? rest : rest.slice(0, at);
  const ref = at === -1 ? "" : rest.slice(at + 1);
  if (file !== filePath || ref.includes("@")) return false;
  if (at === -1) return true;
  return TRUSTED_REFS.has(ref);
}

function guardInput(input) {
  if (input.repository !== REPO) return reject("The workflow repository is not Workiva/agent-skills.");
  if (input.eventName !== "pull_request_target") return reject("The event is not pull_request_target.");
  if (input.baseRef !== "master") return reject("The pull request base ref is not master.");
  if (!SHA_RE.test(input.headSha ?? "")) return reject("The head SHA is not 40 lowercase hex characters.");
  if (input.headRepository !== REPO) return reject("The pull request is from a fork.");
  if (typeof input.pullNumber !== "string" || !PR_RE.test(input.pullNumber)) {
    return reject("The pull request number is not a positive integer.");
  }
  return { ok: true };
}

function problem(code) {
  const error = new Error(code);
  error.code = code;
  return error;
}

function checksUrl(sha) {
  return `${API}/repos/${REPO}/commits/${sha}/check-runs?filter=latest&per_page=100`;
}

function statusUrl(sha) {
  return `${API}/repos/${REPO}/commits/${sha}/status?per_page=100`;
}

function apiReason(code) {
  if (code === "short_page") return "A check or status page was short of total_count.";
  return "The GitHub API still returned an error after 3 attempts.";
}

async function request(url, token, fetchImpl) {
  let response;
  try {
    response = await fetchImpl(url, {
      redirect: "error",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "merge-gate",
      },
    });
  } catch {
    throw problem("api_error");
  }
  if (!response?.ok) throw problem("api_error");
  return response;
}

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    throw problem("api_error");
  }
}

function nextLink(response, prefix) {
  const header = response.headers.get("link") ?? "";
  const match = /<([^>]+)>;\s*rel="next"/.exec(header);
  if (!match) return "";
  let parsed;
  try {
    parsed = new URL(match[1]);
  } catch {
    throw problem("api_error");
  }
  if (parsed.origin !== API || parsed.username || parsed.password || !parsed.pathname.startsWith(prefix)) {
    throw problem("api_error");
  }
  return parsed.href;
}

async function listCollection(firstUrl, key, sha, token, fetchImpl) {
  const items = [];
  let next = firstUrl;
  let total = null;
  const prefix = `/repos/${REPO}/commits/${sha}/`;
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const response = await request(next, token, fetchImpl);
    const body = await readJson(response);
    if (!body || typeof body !== "object" || Array.isArray(body) || !Number.isInteger(body.total_count) || body.total_count < 0) {
      throw problem("short_page");
    }
    if (total === null) total = body.total_count;
    else if (body.total_count !== total) throw problem("short_page");
    const chunk = body[key];
    if (!Array.isArray(chunk)) throw problem("short_page");
    items.push(...chunk);
    if (items.length > total) throw problem("short_page");
    if (items.length === total) return items;
    if (chunk.length === 0) throw problem("short_page");
    const link = nextLink(response, prefix);
    if (!link) throw problem("short_page");
    next = link;
  }
  throw problem("short_page");
}

function protectedDiffPaths(files) {
  const hits = [];
  const seen = new Set();
  for (const file of files) {
    if (!file || typeof file !== "object" || Array.isArray(file)) throw problem("api_error");
    if (typeof file.filename !== "string" || file.filename === "") throw problem("api_error");
    for (const value of [file.filename, file.previous_filename]) {
      if (value == null || value === "") continue;
      if (typeof value !== "string") throw problem("api_error");
      if (!isMergeGateDiffPath(value) || seen.has(value)) continue;
      seen.add(value);
      hits.push(value);
    }
  }
  return hits;
}

async function listPullFiles(number, token, fetchImpl) {
  const items = [];
  let next = `${API}/repos/${REPO}/pulls/${number}/files?per_page=100`;
  const prefix = `/repos/${REPO}/pulls/${number}/files`;
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const response = await request(next, token, fetchImpl);
    const body = await readJson(response);
    if (!Array.isArray(body)) throw problem("api_error");
    items.push(...body);
    const link = nextLink(response, prefix);
    if (!link) return items;
    if (body.length === 0) throw problem("api_error");
    next = link;
  }
  throw problem("api_error");
}

async function loadPullContext(number, headSha, token, fetchImpl) {
  const response = await request(`${API}/repos/${REPO}/pulls/${number}`, token, fetchImpl);
  const body = await readJson(response);
  if (!body || typeof body !== "object" || Array.isArray(body)) throw problem("api_error");
  const fullName = body.head?.repo?.full_name;
  const baseRef = body.base?.ref;
  const apiHead = body.head?.sha;
  if (typeof fullName !== "string" || typeof baseRef !== "string" || typeof apiHead !== "string") throw problem("api_error");
  if (String(body.number) !== number) throw problem("api_error");
  const pull = { fullName, baseRef, headSha: apiHead };
  if (fullName !== REPO || baseRef !== "master" || apiHead !== headSha) return { pull, protectedPaths: null };
  const files = await listPullFiles(number, token, fetchImpl);
  return { pull, protectedPaths: protectedDiffPaths(files) };
}

function workflowRunId(run) {
  if (run?.app?.slug !== "github-actions") return null;
  const details = typeof run?.details_url === "string" ? run.details_url : "";
  const match = JOB_URL_RE.exec(details);
  return match ? match[1] : null;
}

async function attachWorkflows(checkRuns, names, token, fetchImpl) {
  const pinned = new Set(names.filter((name) => Object.hasOwn(TRUSTED_PRODUCERS, name)));
  const ids = new Set();
  for (const run of checkRuns) {
    if (!pinned.has(run?.name)) continue;
    const id = workflowRunId(run);
    if (id) ids.add(id);
  }
  const workflows = new Map();
  for (const id of ids) {
    const response = await request(`${API}/repos/${REPO}/actions/runs/${id}`, token, fetchImpl);
    const body = await readJson(response);
    if (!body || typeof body !== "object" || Array.isArray(body)) throw problem("api_error");
    if (typeof body.path !== "string" || typeof body.event !== "string" || typeof body.head_sha !== "string") {
      throw problem("api_error");
    }
    workflows.set(id, { path: body.path, event: body.event, headSha: body.head_sha });
  }
  return checkRuns.map((run) => {
    const id = pinned.has(run?.name) ? workflowRunId(run) : null;
    return { ...run, workflow: id ? workflows.get(id) ?? null : null };
  });
}

async function withAttempts(fn) {
  let code = "api_error";
  for (let attempt = 1; attempt <= ATTEMPTS; attempt += 1) {
    try {
      return { ok: true, value: await fn() };
    } catch (error) {
      code = error?.code === "short_page" ? "short_page" : "api_error";
    }
  }
  return { ok: false, code };
}

async function loadWithAttempts(sha, names, token, fetchImpl) {
  return withAttempts(async () => {
    const checkRuns = await listCollection(checksUrl(sha), "check_runs", sha, token, fetchImpl);
    const statuses = await listCollection(statusUrl(sha), "statuses", sha, token, fetchImpl);
    return { checkRuns: await attachWorkflows(checkRuns, names, token, fetchImpl), statuses };
  });
}

function cell(value) {
  return sanitizeSummary(value);
}

function joinCells(values) {
  return values.map((value) => cell(value)).filter((value) => value !== "").join("; ");
}

function row(name, observations) {
  if (observations.length === 0) return `| ${cell(name)} | missing |  |  |`;
  const status = joinCells(observations.map((item) => item.status));
  const conclusion = joinCells(observations.map((item) => item.conclusion));
  const link = joinCells(observations.map((item) => item.link));
  return `| ${cell(name)} | ${status} | ${conclusion} | ${link} |`;
}

function observeRun(run) {
  const status = typeof run?.status === "string" ? run.status : "";
  const conclusion = typeof run?.conclusion === "string" ? run.conclusion : "";
  return {
    status,
    conclusion,
    link: typeof run?.html_url === "string" ? run.html_url : "",
    finished: status === "completed",
  };
}

function observeStatus(item) {
  const state = typeof item?.state === "string" ? item.state : "";
  return {
    status: "status",
    conclusion: state,
    link: typeof item?.target_url === "string" ? item.target_url : "",
    // pending is the only unfinished commit state. Anything else has concluded.
    finished: state !== "pending",
    statusOk: state === "success",
  };
}

function producerMatches(run, producer, headSha) {
  if (!producer) return true;
  const workflow = run?.workflow;
  if (!workflow) return false;
  return workflow.event === producer.event
    && workflow.headSha === headSha
    && isTrustedWorkflowPath(workflow.path, producer.path);
}

// Every latest run of a name still counts toward a red result. A pinned name is
// present only for the trusted workflow and event. filter=latest already drops
// older attempts of one workflow, and a green run must not hide a red one.
// A commit status cannot satisfy the name. A success status is only a companion
// to check runs. Any other concluded state fails, and pending keeps waiting.
function judge(checks, allow, checkRuns, statuses, headSha) {
  const rows = [];
  let missing = false;
  let unfinished = false;
  let disallowed = false;
  for (const name of checks) {
    const producer = Object.hasOwn(TRUSTED_PRODUCERS, name) ? TRUSTED_PRODUCERS[name] : null;
    const observations = [];
    let sawTrusted = false;
    for (const run of checkRuns) {
      if (run?.name !== name) continue;
      const observed = observeRun(run);
      const trusted = producerMatches(run, producer, headSha);
      if (trusted) sawTrusted = true;
      const detail = producer && !trusted
        ? ` untrusted ${run?.workflow ? `${run.workflow.path} ${run.workflow.event}` : "unknown workflow"}`
        : "";
      observations.push({
        status: `${observed.status}${detail}`,
        conclusion: observed.conclusion,
        link: observed.link,
        finished: observed.finished,
        allowed: observed.finished && allow.has(observed.conclusion),
      });
    }
    for (const item of statuses) {
      if (item?.context !== name) continue;
      const observed = observeStatus(item);
      observations.push({
        status: observed.status,
        conclusion: observed.conclusion,
        link: observed.link,
        finished: observed.finished,
        allowed: observed.finished && observed.statusOk,
      });
    }
    if (!sawTrusted) missing = true;
    if (observations.some((item) => !item.finished)) unfinished = true;
    if (observations.some((item) => item.finished && !item.allowed)) disallowed = true;
    const display = !sawTrusted ? [{ status: "missing", conclusion: "", link: "" }, ...observations] : observations;
    rows.push(row(name, display));
  }
  return { missing, unfinished, disallowed, rows };
}

function render(ok, reason, rows) {
  const lines = ["## Merge gate", "", ok ? "Passed." : "Failed closed.", "", sanitizeSummary(reason), ""];
  if (rows.length > 0) {
    lines.push("| Check | Status | Conclusion | Link |", "| --- | --- | --- | --- |", ...rows);
  }
  lines.push("");
  return `${lines.join("\n")}\n`;
}

function report(ok, reason, rows, writeSummary) {
  const summary = render(ok, reason, rows);
  writeSummary(summary);
  return { ok, reason, summary };
}

function placeholderRows(checks, status) {
  return checks.map((name) => row(name, [{ status, conclusion: status, link: "" }]));
}

function gateRows(paths) {
  return paths.map((filePath) => row(filePath, [{ status: "gate file", conclusion: "", link: "" }]));
}

export async function evaluate(input, deps = {}) {
  const now = deps.now ?? Date.now;
  const sleep = deps.sleep ?? ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  const fetchImpl = deps.fetchImpl ?? globalThis.fetch;
  const writeSummary = deps.writeSummary ?? ((text) => {
    if (input.summaryPath) fs.appendFileSync(input.summaryPath, text);
  });

  const guard = guardInput(input);
  if (!guard.ok) return report(false, guard.reason, [], writeSummary);

  const parsed = parseRequiredChecks(input.requiredChecks);
  if (!parsed.ok) return report(false, parsed.reason, [], writeSummary);

  const token = input.token ?? "";
  if (token === "") return report(false, "The GitHub token is missing.", placeholderRows(parsed.checks, "missing"), writeSummary);

  const context = await withAttempts(() => loadPullContext(input.pullNumber, input.headSha, token, fetchImpl));
  if (!context.ok) return report(false, apiReason(context.code), placeholderRows(parsed.checks, context.code), writeSummary);
  const pull = context.value.pull;
  if (pull.fullName !== REPO) return report(false, "The pull request is from a fork.", placeholderRows(parsed.checks, "fork"), writeSummary);
  if (pull.baseRef !== "master") return report(false, "The pull request base ref is not master.", placeholderRows(parsed.checks, "base"), writeSummary);
  if (pull.headSha !== input.headSha) {
    return report(false, "The pull request head does not match the head SHA.", placeholderRows(parsed.checks, "head"), writeSummary);
  }
  if (context.value.protectedPaths.length > 0) {
    return report(
      false,
      "The pull request changes .github/merge-gate or .github/workflows/merge-gate.yml.",
      gateRows(context.value.protectedPaths),
      writeSummary,
    );
  }

  const allow = new Set(["success"]);
  if (parsed.allowNeutral) allow.add("neutral");

  const started = now();
  const maxPolls = Math.ceil(DEADLINE_MS / POLL_MS) + 2;
  for (let poll = 1; poll <= maxPolls; poll += 1) {
    const loaded = await loadWithAttempts(input.headSha, parsed.checks, token, fetchImpl);
    if (!loaded.ok) {
      return report(false, apiReason(loaded.code), placeholderRows(parsed.checks, loaded.code), writeSummary);
    }
    const judgment = judge(parsed.checks, allow, loaded.value.checkRuns, loaded.value.statuses, input.headSha);
    if (!judgment.unfinished && judgment.disallowed) {
      return report(false, "A required check finished with a conclusion the gate does not allow.", judgment.rows, writeSummary);
    }
    if (!judgment.missing && !judgment.unfinished) {
      return report(true, "Every required check passed.", judgment.rows, writeSummary);
    }
    if (now() - started >= DEADLINE_MS || poll === maxPolls) {
      return report(false, "A required check was missing or still running when the deadline passed.", judgment.rows, writeSummary);
    }
    const remaining = DEADLINE_MS - (now() - started);
    await sleep(Math.min(POLL_MS, remaining));
  }
  return report(false, "A required check was missing or still running when the deadline passed.", [], writeSummary);
}

async function main() {
  const result = await evaluate({
    repository: process.env.GITHUB_REPOSITORY,
    eventName: process.env.MERGE_GATE_EVENT_NAME,
    baseRef: process.env.MERGE_GATE_BASE_REF,
    headSha: process.env.MERGE_GATE_HEAD_SHA,
    headRepository: process.env.MERGE_GATE_HEAD_REPOSITORY,
    pullNumber: process.env.MERGE_GATE_PULL_NUMBER,
    requiredChecks: process.env.REQUIRED_CHECKS,
    token: process.env.GITHUB_TOKEN,
    summaryPath: process.env.GITHUB_STEP_SUMMARY,
  });
  process.stderr.write(`merge-gate: ${result.ok ? "pass" : "fail"}\n`);
  process.exitCode = result.ok ? 0 : 1;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    process.stderr.write("merge-gate: fail\n");
    process.exitCode = 1;
  });
}
