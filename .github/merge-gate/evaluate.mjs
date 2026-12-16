// Decides the merge-gate check from the default-branch copy of this script.
// The workflow passes pull request fields in the environment. This file does not read the event payload.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const REPO = "Workiva/agent-skills";
export const POLL_MS = 30_000;
export const DEADLINE_MS = 98 * 60 * 1000;
export const ATTEMPTS = 3;
const WORKFLOW_PATH = ".github/workflows/merge-gate.yml";
const TRUSTED_EVENT = "pull_request_target";
const SPOOF_REASON = "Another check run named merge-gate on this commit did not come from .github/workflows/merge-gate.yml on pull_request_target.";
const STATUS_SPOOF_REASON = "A commit status uses the context merge-gate. That context cannot satisfy this gate.";

const API = "https://api.github.com";
const MAX_CHECKS = 20;
const MAX_PAGES = 20;
const SHA_RE = /^[0-9a-f]{40}$/;
const CELL_MAX = 300;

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

function guardInput(input) {
  if (input.repository !== REPO) return reject("The workflow repository is not Workiva/agent-skills.");
  if (input.eventName !== "pull_request_target") return reject("The event is not pull_request_target.");
  if (input.baseRef !== "master") return reject("The pull request base ref is not master.");
  if (!SHA_RE.test(input.headSha ?? "")) return reject("The head SHA is not 40 lowercase hex characters.");
  if (input.headRepository !== REPO) return reject("The pull request is from a fork.");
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

function runsUrl(suite) {
  return `${API}/repos/${REPO}/actions/runs?check_suite_id=${suite}&per_page=100`;
}

function apiReason(code) {
  if (code === "short_page") return "A check or status page was short of total_count.";
  return "The GitHub API still returned an error after 3 attempts.";
}

async function request(url, token, fetchImpl) {
  let response;
  try {
    response = await fetchImpl(url, {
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

function nextLink(response, sha) {
  const header = response.headers.get("link") ?? "";
  const match = /<([^>]+)>;\s*rel="next"/.exec(header);
  if (!match) return "";
  let parsed;
  try {
    parsed = new URL(match[1]);
  } catch {
    throw problem("api_error");
  }
  const prefix = `/repos/${REPO}/commits/${sha}/`;
  if (parsed.origin !== API || parsed.username || parsed.password || !parsed.pathname.startsWith(prefix)) {
    throw problem("api_error");
  }
  return parsed.href;
}

async function listCollection(firstUrl, key, sha, token, fetchImpl) {
  const items = [];
  let next = firstUrl;
  let total = null;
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
    const link = nextLink(response, sha);
    if (!link) throw problem("short_page");
    next = link;
  }
  throw problem("short_page");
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

async function loadWithAttempts(sha, token, fetchImpl) {
  return withAttempts(async () => {
    const checkRuns = await listCollection(checksUrl(sha), "check_runs", sha, token, fetchImpl);
    const statuses = await listCollection(statusUrl(sha), "statuses", sha, token, fetchImpl);
    return { checkRuns, statuses };
  });
}

function suiteId(run) {
  const id = run?.check_suite?.id;
  if (typeof id !== "number" || !Number.isSafeInteger(id) || id <= 0) return "";
  return String(id);
}

function workflowIdentity(run) {
  const path = typeof run?.path === "string" ? run.path : "";
  const event = typeof run?.event === "string" ? run.event : "";
  return { trusted: path === WORKFLOW_PATH && event === TRUSTED_EVENT, path, event };
}

async function readWorkflowRun(suite, token, fetchImpl) {
  const response = await request(runsUrl(suite), token, fetchImpl);
  const body = await readJson(response);
  if (!body || typeof body !== "object" || Array.isArray(body) || !Number.isInteger(body.total_count) || body.total_count < 0) {
    throw problem("short_page");
  }
  const runs = body.workflow_runs;
  if (!Array.isArray(runs)) throw problem("short_page");
  if (body.total_count === 0) {
    if (runs.length !== 0) throw problem("short_page");
    return { trusted: false, path: "", event: "" };
  }
  if (body.total_count !== 1 || runs.length !== 1) throw problem("short_page");
  return workflowIdentity(runs[0]);
}

function cell(value) {
  return sanitizeSummary(value);
}

function shownConclusion(item) {
  const parts = [item.conclusion, item.event, item.path].filter((part) => typeof part === "string" && part !== "");
  return parts.join(" ");
}

function joinCells(values) {
  return values.map((value) => cell(value)).filter((value) => value !== "").join("; ");
}

function row(name, observations) {
  if (observations.length === 0) return `| ${cell(name)} | missing |  |  |`;
  const status = joinCells(observations.map((item) => item.status));
  const conclusion = joinCells(observations.map((item) => shownConclusion(item)));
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

// Every latest run of a name counts. filter=latest already drops older attempts,
// and a green run must not hide a red one that is still in the latest set.
// A commit status cannot satisfy the name. A success status is only a companion
// to check runs. Any other concluded state fails, and pending keeps waiting.
function judge(checks, allow, checkRuns, statuses) {
  const rows = [];
  let missing = false;
  let unfinished = false;
  let disallowed = false;
  for (const name of checks) {
    const observations = [];
    let sawRun = false;
    for (const run of checkRuns) {
      if (run?.name !== name) continue;
      sawRun = true;
      const observed = observeRun(run);
      observations.push({
        ...observed,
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
    if (!sawRun) missing = true;
    if (observations.some((item) => !item.finished)) unfinished = true;
    if (observations.some((item) => item.finished && !item.allowed)) disallowed = true;
    const display = !sawRun ? [{ status: "missing", conclusion: "", link: "" }, ...observations] : observations;
    rows.push(row(name, display));
  }
  return { missing, unfinished, disallowed, rows };
}

// The check suite id is GitHub's link from a check run to its workflow run.
// Trust is that run's path and the pull_request_target event. Another job
// named merge-gate, or a commit status with that context, fails closed.
async function foreignGate(checkRuns, statuses, token, fetchImpl, cache) {
  const foreign = [];
  for (const run of checkRuns) {
    if (run?.name !== "merge-gate") continue;
    const suite = suiteId(run);
    if (suite === "") {
      foreign.push(observeRun(run));
      continue;
    }
    let known = cache.get(suite);
    if (!known) {
      const loaded = await withAttempts(() => readWorkflowRun(suite, token, fetchImpl));
      if (!loaded.ok) return { ok: false, code: loaded.code };
      known = loaded.value;
      cache.set(suite, known);
    }
    if (!known.trusted) {
      const observed = observeRun(run);
      observed.path = known.path;
      observed.event = known.event;
      foreign.push(observed);
    }
  }
  const statusForeign = [];
  for (const item of statuses) {
    if (item?.context !== "merge-gate") continue;
    statusForeign.push(observeStatus(item));
  }
  if (foreign.length === 0 && statusForeign.length === 0) return { ok: true, spoof: false, rows: [] };
  const reasons = [];
  if (foreign.length > 0) reasons.push(SPOOF_REASON);
  if (statusForeign.length > 0) reasons.push(STATUS_SPOOF_REASON);
  return {
    ok: true,
    spoof: true,
    reason: reasons.join(" "),
    rows: [row("merge-gate", [...foreign, ...statusForeign])],
  };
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

  const allow = new Set(["success"]);
  if (parsed.allowNeutral) allow.add("neutral");

  const started = now();
  const suiteCache = new Map();
  const maxPolls = Math.ceil(DEADLINE_MS / POLL_MS) + 2;
  for (let poll = 1; poll <= maxPolls; poll += 1) {
    const loaded = await loadWithAttempts(input.headSha, token, fetchImpl);
    if (!loaded.ok) {
      return report(false, apiReason(loaded.code), placeholderRows(parsed.checks, loaded.code), writeSummary);
    }
    const judgment = judge(parsed.checks, allow, loaded.value.checkRuns, loaded.value.statuses);
    const gate = await foreignGate(loaded.value.checkRuns, loaded.value.statuses, token, fetchImpl, suiteCache);
    if (!gate.ok) {
      return report(false, apiReason(gate.code), judgment.rows, writeSummary);
    }
    if (gate.spoof) {
      return report(false, gate.reason, [...judgment.rows, ...gate.rows], writeSummary);
    }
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
