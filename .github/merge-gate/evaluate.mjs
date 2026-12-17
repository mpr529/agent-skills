// Decides the merge-gate check from the default-branch copy of this script.
// The workflow passes pull request fields in the environment. This file does not read the event payload.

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
const CELL_MAX = 300;
const MARY_CHECK = "Mary Infosec Review";
const MARY_WORKFLOW = ".github/workflows/mary-pre-check.yml";
const MARY_EVENT = "pull_request_target";
const DETAILS_RE = /^https:\/\/github\.com\/Workiva\/agent-skills\/actions\/runs\/([0-9]+)\/job\/[0-9]+$/;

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
  return { ok: true, checks: list, allowNeutral: false, allowSkipped: false };
}

const ALLOWED_EXTRA = new Set(["neutral", "skipped"]);

function finishAllow(allow) {
  if (!Array.isArray(allow)) return reject("REQUIRED_CHECKS allow may list only neutral or skipped.");
  const seen = new Set();
  for (const item of allow) {
    if (!ALLOWED_EXTRA.has(item) || seen.has(item)) {
      return reject("REQUIRED_CHECKS allow may list only neutral or skipped.");
    }
    seen.add(item);
  }
  return { ok: true, allowNeutral: seen.has("neutral"), allowSkipped: seen.has("skipped") };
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
    return { ok: true, checks: names.checks, allowNeutral: allow.allowNeutral, allowSkipped: allow.allowSkipped };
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

function runsUrl(sha) {
  return `${API}/repos/${REPO}/actions/runs?head_sha=${sha}&per_page=100`;
}

function apiReason(code) {
  if (code === "short_page") return "A check, status, or workflow-run page was short of total_count.";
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
  if (parsed.origin !== API || parsed.username || parsed.password || !allowedNext(parsed, sha)) {
    throw problem("api_error");
  }
  return parsed.href;
}

function allowedNext(parsed, sha) {
  if (parsed.pathname.startsWith(`/repos/${REPO}/commits/${sha}/`)) return true;
  const runsPath = parsed.pathname === `/repos/${REPO}/actions/runs`
    || /^\/repositories\/\d+\/actions\/runs$/.test(parsed.pathname);
  return runsPath && parsed.searchParams.get("head_sha") === sha;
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
    const workflowRuns = await listCollection(runsUrl(sha), "workflow_runs", sha, token, fetchImpl);
    return { checkRuns, statuses, workflowRuns };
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

// filter=latest keeps the newest attempt inside one check suite. A later workflow
// run on the same SHA gets its own suite, so an older failure stays in the list.
// For each path and event, only the newest workflow run counts. Mary Infosec
// Review counts only from mary-pre-check.yml on pull_request_target. Any other
// completed check of that name fails the gate. A success commit status does not
// satisfy a name. Any other concluded status fails, and pending keeps waiting.
function indexWorkflows(workflowRuns, headSha) {
  const byId = new Map();
  const runs = [];
  for (const run of workflowRuns) {
    if (!run || typeof run !== "object" || Array.isArray(run)) continue;
    if (run.head_sha !== headSha) continue;
    if (!Number.isInteger(run.id) || run.id <= 0) continue;
    if (!Number.isInteger(run.check_suite_id) || run.check_suite_id <= 0) continue;
    if (typeof run.path !== "string" || run.path === "") continue;
    if (typeof run.event !== "string" || run.event === "") continue;
    if (typeof run.status !== "string" || run.status === "") continue;
    if (byId.has(run.id)) continue;
    byId.set(run.id, run);
    runs.push(run);
  }
  return { byId, runs };
}

function bindRun(run, byId, headSha) {
  if (typeof run?.head_sha === "string" && run.head_sha !== "" && run.head_sha !== headSha) return null;
  if (run?.app?.slug !== "github-actions") return null;
  const details = typeof run?.details_url === "string" ? run.details_url : "";
  const match = DETAILS_RE.exec(details);
  if (!match) return null;
  const workflow = byId.get(Number(match[1]));
  if (!workflow) return null;
  const suiteId = run?.check_suite?.id;
  if (!Number.isInteger(suiteId) || suiteId !== workflow.check_suite_id) return null;
  return workflow;
}

function newestWorkflow(runs) {
  let newest = null;
  for (const run of runs) {
    if (!newest || run.id > newest.id) newest = run;
  }
  return newest;
}

function withAllowed(observed, allow) {
  return { ...observed, allowed: observed.finished && allow.has(observed.conclusion) };
}

function judgeSuite(checkRuns, allow) {
  if (checkRuns.length === 0) return { state: "unfinished", observations: [] };
  const observations = [];
  let unfinished = false;
  let disallowed = false;
  for (const run of checkRuns) {
    const observed = observeRun(run);
    observations.push(withAllowed(observed, allow));
    if (!observed.finished) unfinished = true;
    else if (!allow.has(observed.conclusion)) disallowed = true;
  }
  if (unfinished) return { state: "unfinished", observations };
  if (disallowed) return { state: "disallowed", observations };
  return { state: "ok", observations };
}

function decideProducer(workflows, boundRuns, allow) {
  const newest = newestWorkflow(workflows);
  if (!newest) return { state: "missing", observations: [] };
  const onNewest = boundRuns.filter((run) => run?.check_suite?.id === newest.check_suite_id);
  if (newest.status !== "completed") {
    const observations = onNewest.length > 0
      ? onNewest.map((run) => ({ ...observeRun(run), allowed: false }))
      : [{ status: newest.status, conclusion: "", link: "", finished: false, allowed: false }];
    return { state: "unfinished", observations };
  }
  return judgeSuite(onNewest, allow);
}

function judgeUnboundApps(runs, allow) {
  const bySlug = new Map();
  const lone = [];
  for (const run of runs) {
    const slug = run?.app?.slug;
    const id = run?.id;
    if (typeof slug !== "string" || slug === "" || !Number.isInteger(id)) {
      lone.push(run);
      continue;
    }
    const current = bySlug.get(slug);
    if (!current || id > current.id) bySlug.set(slug, run);
  }
  return judgeSuite([...bySlug.values(), ...lone], allow);
}

function judgeMaryForeign(runs) {
  const observations = [];
  let unfinished = false;
  let blocked = false;
  for (const run of runs) {
    const observed = observeRun(run);
    observations.push({ ...observed, allowed: false });
    if (!observed.finished) unfinished = true;
    else blocked = true;
  }
  return { unfinished, blocked, observations };
}

function partitionRuns(namedRuns, byId, headSha) {
  const bound = [];
  const unbound = [];
  for (const run of namedRuns) {
    const workflow = bindRun(run, byId, headSha);
    if (workflow) bound.push({ run, workflow });
    else unbound.push(run);
  }
  return { bound, unbound };
}

function applyStatus(name, statuses, verdict) {
  for (const item of statuses) {
    if (item?.context !== name) continue;
    const observed = observeStatus(item);
    verdict.observations.push({
      status: observed.status,
      conclusion: observed.conclusion,
      link: observed.link,
      finished: observed.finished,
      allowed: observed.finished && observed.statusOk,
    });
    if (!observed.finished) verdict.unfinished = true;
    else if (!observed.statusOk) verdict.disallowed = true;
  }
}

function judgeName(name, allow, checkRuns, statuses, indexed) {
  const named = checkRuns.filter((run) => run?.name === name);
  const { bound, unbound } = partitionRuns(named, indexed.byId, indexed.headSha);
  const verdict = { missing: false, unfinished: false, disallowed: false, blocked: false, observations: [] };
  if (name === MARY_CHECK) {
    const trustedWorkflows = indexed.runs.filter((run) => run.path === MARY_WORKFLOW && run.event === MARY_EVENT);
    const trustedRuns = bound
      .filter((item) => item.workflow.path === MARY_WORKFLOW && item.workflow.event === MARY_EVENT)
      .map((item) => item.run);
    const trusted = decideProducer(trustedWorkflows, trustedRuns, allow);
    if (trusted.state === "missing") verdict.missing = true;
    if (trusted.state === "unfinished") verdict.unfinished = true;
    if (trusted.state === "disallowed") verdict.disallowed = true;
    verdict.observations.push(...trusted.observations);
    const foreignRuns = [
      ...bound
        .filter((item) => item.workflow.path !== MARY_WORKFLOW || item.workflow.event !== MARY_EVENT)
        .map((item) => item.run),
      ...unbound,
    ];
    const foreign = judgeMaryForeign(foreignRuns);
    if (foreign.unfinished) verdict.unfinished = true;
    if (foreign.blocked) verdict.blocked = true;
    verdict.observations.push(...foreign.observations);
  } else {
    const groups = new Map();
    for (const item of bound) {
      const key = `${item.workflow.path}\0${item.workflow.event}`;
      const list = groups.get(key) ?? [];
      list.push(item.run);
      groups.set(key, list);
    }
    if (groups.size === 0 && unbound.length === 0) verdict.missing = true;
    for (const [key, runs] of groups) {
      const split = key.indexOf("\0");
      const workflowPath = key.slice(0, split);
      const event = key.slice(split + 1);
      const related = indexed.runs.filter((run) => run.path === workflowPath && run.event === event);
      const decision = decideProducer(related, runs, allow);
      if (decision.state === "missing" || decision.state === "unfinished") verdict.unfinished = true;
      if (decision.state === "disallowed") verdict.disallowed = true;
      verdict.observations.push(...decision.observations);
    }
    if (unbound.length > 0) {
      const decision = judgeUnboundApps(unbound, allow);
      if (decision.state === "unfinished") verdict.unfinished = true;
      if (decision.state === "disallowed") verdict.disallowed = true;
      verdict.observations.push(...decision.observations);
    }
  }
  applyStatus(name, statuses, verdict);
  const display = verdict.missing
    ? [{ status: "missing", conclusion: "", link: "" }, ...verdict.observations]
    : verdict.observations;
  return { ...verdict, line: row(name, display) };
}

function judge(checks, allow, checkRuns, statuses, workflowRuns, headSha) {
  const indexed = { ...indexWorkflows(workflowRuns, headSha), headSha };
  const rows = [];
  let missing = false;
  let unfinished = false;
  let disallowed = false;
  let blocked = false;
  for (const name of checks) {
    const verdict = judgeName(name, allow, checkRuns, statuses, indexed);
    if (verdict.missing) missing = true;
    if (verdict.unfinished) unfinished = true;
    if (verdict.disallowed) disallowed = true;
    if (verdict.blocked) blocked = true;
    rows.push(verdict.line);
  }
  return { missing, unfinished, disallowed, blocked, rows };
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
  if (parsed.allowSkipped) allow.add("skipped");

  const started = now();
  const maxPolls = Math.ceil(DEADLINE_MS / POLL_MS) + 2;
  for (let poll = 1; poll <= maxPolls; poll += 1) {
    const loaded = await loadWithAttempts(input.headSha, token, fetchImpl);
    if (!loaded.ok) {
      return report(false, apiReason(loaded.code), placeholderRows(parsed.checks, loaded.code), writeSummary);
    }
    const judgment = judge(
      parsed.checks,
      allow,
      loaded.value.checkRuns,
      loaded.value.statuses,
      loaded.value.workflowRuns,
      input.headSha,
    );
    if (judgment.blocked) {
      return report(false, "A required name was also reported by a check this gate does not accept.", judgment.rows, writeSummary);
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
