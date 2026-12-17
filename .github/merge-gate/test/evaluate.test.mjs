import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";

import { DEADLINE_MS, POLL_MS, evaluate, parseRequiredChecks } from "../evaluate.mjs";

const SHA = "0123456789abcdef0123456789abcdef01234567";
const MARY = "Mary Infosec Review";
const MARY_URL = "https://github.com/Workiva/agent-skills/runs/1";
const MARY_WORKFLOW = ".github/workflows/mary-pre-check.yml";
const RUN_ID = 50;
const SUITE_ID = 7;

function input(overrides = {}) {
  return {
    repository: "Workiva/agent-skills",
    eventName: "pull_request_target",
    baseRef: "master",
    headSha: SHA,
    headRepository: "Workiva/agent-skills",
    requiredChecks: `["${MARY}"]`,
    token: "test-token",
    ...overrides,
  };
}

function jsonResponse(body, options = {}) {
  return new Response(JSON.stringify(body), {
    status: options.status ?? 200,
    headers: options.headers,
  });
}

function checkRun(conclusion, overrides = {}) {
  const status = overrides.status ?? "completed";
  const id = overrides.id ?? 100;
  const runId = overrides.runId ?? RUN_ID;
  const suite = overrides.suite ?? SUITE_ID;
  const body = {
    id,
    name: overrides.name ?? MARY,
    status,
    conclusion: Object.hasOwn(overrides, "conclusion") ? overrides.conclusion : status === "completed" ? conclusion : null,
    html_url: overrides.html_url ?? MARY_URL,
    app: { slug: overrides.app ?? "github-actions" },
    check_suite: { id: suite },
  };
  if (overrides.details_url !== null) {
    body.details_url = overrides.details_url
      ?? `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/${id}`;
  }
  return body;
}

function workflowRun(overrides = {}) {
  return {
    id: overrides.id ?? RUN_ID,
    path: overrides.path ?? MARY_WORKFLOW,
    event: overrides.event ?? "pull_request_target",
    status: overrides.status ?? "completed",
    head_sha: overrides.head_sha ?? SHA,
    check_suite_id: overrides.check_suite_id ?? SUITE_ID,
  };
}

function routes(handler) {
  return async (url, init) => {
    const href = String(url);
    if (href.includes("/actions/runs")) {
      if (!handler.workflowRuns) throw new Error(`unexpected ${href}`);
      return handler.workflowRuns(href, init);
    }
    if (href.includes("/check-runs")) return handler.checkRuns(href, init);
    if (href.includes("/status")) return handler.statuses(href, init);
    throw new Error(`unexpected ${href}`);
  };
}

function snapshot({ checkRuns = [checkRun("success")], statuses = [], workflowRuns, checkTotal, statusTotal, runTotal, checkHeaders } = {}) {
  const runs = workflowRuns ?? (checkRuns.length > 0 ? [workflowRun()] : []);
  return routes({
    checkRuns: () => jsonResponse(
      { total_count: checkTotal ?? checkRuns.length, check_runs: checkRuns },
      { headers: checkHeaders },
    ),
    statuses: () => jsonResponse({ total_count: statusTotal ?? statuses.length, statuses, state: "pending" }),
    workflowRuns: () => jsonResponse({ total_count: runTotal ?? runs.length, workflow_runs: runs }),
  });
}

function noSleep() {
  return async () => {
    throw new Error("unexpected sleep");
  };
}

async function decide(overrides, deps) {
  return evaluate(input(overrides), {
    now: deps.now ?? (() => 0),
    sleep: deps.sleep ?? noSleep(),
    fetchImpl: deps.fetchImpl,
    writeSummary: deps.writeSummary,
  });
}

function rowFor(summary, name) {
  return summary.split("\n").find((line) => line.startsWith(`| ${name} `));
}

describe("parseRequiredChecks", () => {
  it("fails closed on unset, empty, and whitespace", () => {
    for (const raw of [undefined, null, "", " ", "\n\t"]) {
      assert.equal(parseRequiredChecks(raw).ok, false, JSON.stringify(raw));
    }
  });

  it("fails closed on bad JSON, an empty array, duplicates, more than 20 names, and merge-gate", () => {
    const tooMany = Array.from({ length: 21 }, (_, index) => `check-${index}`);
    for (const raw of [
      "[",
      "{",
      "[1]",
      "[]",
      JSON.stringify(["Mary", "Mary"]),
      JSON.stringify(tooMany),
      JSON.stringify(["merge-gate"]),
      JSON.stringify([MARY, "merge-gate"]),
      '{"checks":',
      JSON.stringify({ checks: [] }),
      JSON.stringify({ checks: MARY }),
      JSON.stringify({ allow: ["neutral"] }),
      JSON.stringify({ checks: [MARY], note: "x" }),
      JSON.stringify({ checks: [MARY], allow: ["failure"] }),
      JSON.stringify({ checks: [MARY], allow: ["skipped", "skipped"] }),
      JSON.stringify({ checks: [MARY], allow: ["neutral", "failure"] }),
      JSON.stringify({ checks: [MARY], allow: ["skipped", "failure"] }),
      JSON.stringify({ checks: [MARY], allow: ["success"] }),
      JSON.stringify({ checks: [MARY], allow: "neutral" }),
      JSON.stringify({ checks: [MARY], allow: "skipped" }),
      "merge-gate",
      `${MARY}\n${MARY}`,
      tooMany.join("\n"),
    ]) {
      assert.equal(parseRequiredChecks(raw).ok, false, raw);
    }
  });

  it("parses a JSON array, a newline list, and the object form", () => {
    assert.deepEqual(parseRequiredChecks(`["${MARY}"]`).checks, [MARY]);
    assert.equal(parseRequiredChecks(`["${MARY}"]`).allowNeutral, false);
    assert.deepEqual(parseRequiredChecks(`\n${MARY}\n\n`).checks, [MARY]);
    const objectForm = parseRequiredChecks(JSON.stringify({ checks: [MARY], allow: ["neutral"] }));
    assert.equal(objectForm.ok, true);
    assert.equal(objectForm.allowNeutral, true);
    assert.equal(objectForm.allowSkipped, false);
    const skippedForm = parseRequiredChecks(JSON.stringify({ checks: [MARY], allow: ["skipped"] }));
    assert.equal(skippedForm.ok, true);
    assert.equal(skippedForm.allowSkipped, true);
    assert.equal(skippedForm.allowNeutral, false);
    const bothForm = parseRequiredChecks(JSON.stringify({ checks: [MARY], allow: ["neutral", "skipped"] }));
    assert.equal(bothForm.ok, true);
    assert.equal(bothForm.allowNeutral, true);
    assert.equal(bothForm.allowSkipped, true);
    assert.equal(parseRequiredChecks(JSON.stringify({ checks: [MARY] })).allowNeutral, false);
    assert.equal(parseRequiredChecks(JSON.stringify({ checks: [MARY] })).allowSkipped, false);
    assert.equal(parseRequiredChecks(JSON.stringify({ checks: [MARY], allow: [] })).allowNeutral, false);
    assert.equal(parseRequiredChecks(JSON.stringify({ checks: [MARY], allow: [] })).allowSkipped, false);
    assert.deepEqual(parseRequiredChecks(JSON.stringify(Array.from({ length: 20 }, (_, index) => `check-${index}`))).checks.length, 20);
  });

  it("parses REQUIRED_CHECKS.example and includes Mary Infosec Review", () => {
    const example = fs.readFileSync(path.resolve(import.meta.dirname, "../REQUIRED_CHECKS.example"), "utf8");
    const parsed = parseRequiredChecks(example);
    assert.equal(parsed.ok, true);
    assert.equal(parsed.allowNeutral, false);
    assert.ok(parsed.checks.includes(MARY));
  });
});

describe("evaluate", () => {
  it("passes a newline list and a JSON array when Mary Infosec Review succeeded", async () => {
    const calls = [];
    const result = await decide({}, {
      fetchImpl: async (url, init) => {
        calls.push({ url: new URL(String(url)), authorization: init.headers.Authorization });
        return snapshot()(url, init);
      },
    });
    assert.equal(result.ok, true);
    assert.equal(calls[0].authorization, "Bearer test-token");
    assert.equal(calls[0].url.searchParams.get("filter"), "latest");
    assert.equal(calls[0].url.searchParams.get("per_page"), "100");
    assert.ok(calls[0].url.pathname.includes(`/${SHA}/check-runs`));
    const runsCall = calls.find((call) => call.url.pathname.endsWith("/actions/runs"));
    assert.ok(runsCall);
    assert.equal(runsCall.url.searchParams.get("head_sha"), SHA);
    assert.match(rowFor(result.summary, MARY), /success/);
    assert.ok(result.summary.includes(MARY_URL));

    const newline = await decide({ requiredChecks: `\n${MARY}\n\n` }, { fetchImpl: snapshot() });
    assert.equal(newline.ok, true);
    assert.match(rowFor(newline.summary, MARY), /success/);
  });

  it("passes the example value when Mary Infosec Review succeeded", async () => {
    const example = fs.readFileSync(path.resolve(import.meta.dirname, "../REQUIRED_CHECKS.example"), "utf8");
    const result = await decide({ requiredChecks: example }, { fetchImpl: snapshot() });
    assert.equal(result.ok, true);
    assert.match(result.summary, new RegExp(MARY));
    assert.match(rowFor(result.summary, MARY), /success/);
  });

  it("accepts neutral only from the object form and still rejects failure and skipped", async () => {
    const objectForm = JSON.stringify({ checks: [MARY], allow: ["neutral"] });
    const neutral = await decide({ requiredChecks: objectForm }, {
      fetchImpl: snapshot({ checkRuns: [checkRun("neutral")] }),
    });
    assert.equal(neutral.ok, true);
    assert.match(rowFor(neutral.summary, MARY), /neutral/);

    const success = await decide({ requiredChecks: objectForm }, { fetchImpl: snapshot() });
    assert.equal(success.ok, true);

    for (const conclusion of ["failure", "skipped", "cancelled", "timed_out", "action_required", "stale", "startup_failure"]) {
      const result = await decide({ requiredChecks: objectForm }, {
        fetchImpl: snapshot({ checkRuns: [checkRun(conclusion)] }),
      });
      assert.equal(result.ok, false, conclusion);
      assert.match(rowFor(result.summary, MARY), new RegExp(conclusion));
    }

    for (const requiredChecks of [`["${MARY}"]`, MARY]) {
      const result = await decide({ requiredChecks }, {
        fetchImpl: snapshot({ checkRuns: [checkRun("neutral")] }),
      });
      assert.equal(result.ok, false, requiredChecks);
    }
  });

  it("accepts a bound skipped Mary Infosec Review check only when allow includes skipped", async () => {
    const skippedForm = JSON.stringify({ checks: [MARY], allow: ["skipped"] });
    const passed = await decide({ requiredChecks: skippedForm }, {
      fetchImpl: snapshot({ checkRuns: [checkRun("skipped")] }),
    });
    assert.equal(passed.ok, true);
    assert.match(rowFor(passed.summary, MARY), /skipped/);

    const bothForm = JSON.stringify({ checks: [MARY], allow: ["neutral", "skipped"] });
    assert.equal(
      (await decide({ requiredChecks: bothForm }, { fetchImpl: snapshot({ checkRuns: [checkRun("skipped")] }) })).ok,
      true,
    );
    assert.equal(
      (await decide({ requiredChecks: bothForm }, { fetchImpl: snapshot({ checkRuns: [checkRun("neutral")] }) })).ok,
      true,
    );

    for (const conclusion of ["neutral", "failure", "cancelled", "timed_out", "action_required", "stale", "startup_failure"]) {
      const result = await decide({ requiredChecks: skippedForm }, {
        fetchImpl: snapshot({ checkRuns: [checkRun(conclusion)] }),
      });
      assert.equal(result.ok, false, conclusion);
      assert.match(rowFor(result.summary, MARY), new RegExp(conclusion));
    }

    for (const requiredChecks of [`["${MARY}"]`, MARY, JSON.stringify({ checks: [MARY], allow: ["neutral"] })]) {
      const result = await decide({ requiredChecks }, {
        fetchImpl: snapshot({ checkRuns: [checkRun("skipped")] }),
      });
      assert.equal(result.ok, false, requiredChecks);
    }
  });

  it("rejects forged skipped Mary checks even when allow includes skipped", async () => {
    const skippedForm = JSON.stringify({ checks: [MARY], allow: ["skipped"] });
    const cases = [
      [
        "other workflow on pull_request",
        {
          checkRuns: [checkRun("skipped", { id: 3, runId: 90, suite: 9, html_url: "https://github.com/Workiva/agent-skills/runs/90" })],
          workflowRuns: [
            workflowRun({ id: 90, check_suite_id: 9, path: ".github/workflows/fake.yml", event: "pull_request" }),
            workflowRun({ id: 80, check_suite_id: 8, status: "queued" }),
          ],
        },
      ],
      [
        "mary-pre-check on pull_request (PR-branch copy)",
        {
          checkRuns: [checkRun("skipped", { id: 4, runId: 91, suite: 10 })],
          workflowRuns: [workflowRun({ id: 91, check_suite_id: 10, event: "pull_request" })],
        },
      ],
      [
        "mary-pre-check on workflow_dispatch",
        {
          checkRuns: [checkRun("skipped", { id: 5, runId: 92, suite: 11 })],
          workflowRuns: [workflowRun({ id: 92, check_suite_id: 11, event: "workflow_dispatch" })],
        },
      ],
      [
        "non-Actions app",
        {
          checkRuns: [checkRun("skipped", { id: 6, app: "third-party-app" })],
          workflowRuns: [workflowRun()],
        },
      ],
      [
        "copied details_url with wrong check suite",
        {
          checkRuns: [checkRun("skipped", { id: 7, suite: 99, runId: RUN_ID })],
          workflowRuns: [workflowRun()],
        },
      ],
      [
        "wrong head_sha on check run",
        {
          checkRuns: [{ ...checkRun("skipped", { id: 8 }), head_sha: "b".repeat(40) }],
          workflowRuns: [workflowRun()],
        },
      ],
    ];
    for (const [label, data] of cases) {
      const result = await decide({ requiredChecks: skippedForm }, { fetchImpl: snapshot(data) });
      assert.equal(result.ok, false, label);
      assert.match(result.summary, /does not accept/, label);
    }
  });

  it("fails a missing check and an in-progress check once the deadline has passed", async () => {
    for (const checkRuns of [[], [checkRun(null, { status: "in_progress" })]]) {
      let nowMs = 0;
      const sleeps = [];
      const result = await decide({}, {
        now: () => nowMs,
        sleep: async (ms) => {
          sleeps.push(ms);
          nowMs = DEADLINE_MS;
        },
        fetchImpl: snapshot({ checkRuns }),
      });
      assert.equal(result.ok, false);
      assert.deepEqual(sleeps, [POLL_MS]);
      assert.match(result.summary, /deadline/);
      assert.match(result.summary, new RegExp(MARY));
    }
  });

  it("fails a completed failure immediately when nothing else is running", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({ checkRuns: [checkRun("failure")] }),
    });
    assert.equal(result.ok, false);
    assert.match(rowFor(result.summary, MARY), /failure/);
  });

  it("waits when one latest run of a name is still in progress after another has failed", async () => {
    let nowMs = 0;
    const sleeps = [];
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        sleeps.push(ms);
        nowMs = DEADLINE_MS;
      },
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("failure", { html_url: "https://github.com/Workiva/agent-skills/runs/2" }),
          checkRun(null, { status: "in_progress", html_url: "https://github.com/Workiva/agent-skills/runs/3" }),
        ],
      }),
    });
    assert.equal(result.ok, false);
    assert.deepEqual(sleeps, [POLL_MS]);
    const line = rowFor(result.summary, MARY);
    assert.match(line, /failure/);
    assert.match(line, /in_progress/);
  });

  it("fails when two latest runs share a name and either conclusion is disallowed", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("success", { html_url: "https://github.com/Workiva/agent-skills/runs/4" }),
          checkRun("failure", { html_url: "https://github.com/Workiva/agent-skills/runs/5" }),
        ],
      }),
    });
    assert.equal(result.ok, false);
    const line = rowFor(result.summary, MARY);
    assert.match(line, /success/);
    assert.match(line, /failure/);
  });

  it("does not let an unrelated red check fail a named green check", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("failure", { name: "tests", html_url: "https://github.com/Workiva/agent-skills/runs/9" }),
          checkRun("success"),
        ],
      }),
    });
    assert.equal(result.ok, true);
    assert.equal(result.summary.includes("| tests "), false);
  });

  it("does not let a success status satisfy a name that has no check run", async () => {
    let nowMs = 0;
    const sleeps = [];
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        sleeps.push(ms);
        nowMs = DEADLINE_MS;
      },
      fetchImpl: snapshot({
        checkRuns: [],
        statuses: [{ context: MARY, state: "success", target_url: "https://github.com/Workiva/agent-skills/status/1" }],
      }),
    });
    assert.equal(result.ok, false);
    assert.deepEqual(sleeps, [POLL_MS]);
    assert.match(result.summary, /deadline/);
    const line = rowFor(result.summary, MARY);
    assert.match(line, /missing/);
    assert.match(line, /success/);
    assert.equal(result.summary.includes("Every required check passed."), false);
  });

  it("fails a concluded status other than success and still passes when a check run succeeded", async () => {
    const withSuccessStatus = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success")],
        statuses: [{ context: MARY, state: "success", target_url: "https://github.com/Workiva/agent-skills/status/1" }],
      }),
    });
    assert.equal(withSuccessStatus.ok, true);
    assert.match(rowFor(withSuccessStatus.summary, MARY), /success/);

    for (const state of ["failure", "error", "expected"]) {
      const result = await decide({}, {
        fetchImpl: snapshot({
          checkRuns: [checkRun("success")],
          statuses: [{ context: MARY, state, target_url: "https://github.com/Workiva/agent-skills/status/2" }],
        }),
      });
      assert.equal(result.ok, false, state);
      const line = rowFor(result.summary, MARY);
      assert.match(line, /success/);
      assert.match(line, new RegExp(state));
    }
  });

  it("waits for a pending commit status", async () => {
    let nowMs = 0;
    const sleeps = [];
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        sleeps.push(ms);
        nowMs = DEADLINE_MS;
      },
      fetchImpl: snapshot({
        checkRuns: [checkRun("success")],
        statuses: [{ context: MARY, state: "pending", target_url: "https://github.com/Workiva/agent-skills/status/3" }],
      }),
    });
    assert.equal(result.ok, false);
    assert.deepEqual(sleeps, [POLL_MS]);
  });

  it("follows pages and fails a short page", async () => {
    const page2 = `https://api.github.com/repos/Workiva/agent-skills/commits/${SHA}/check-runs?filter=latest&per_page=100&page=2`;
    const seen = [];
    const passed = await decide({}, {
      fetchImpl: async (url) => {
        const href = String(url);
        seen.push(href);
        if (href.includes("/check-runs") && !href.includes("page=2")) {
          return jsonResponse(
            { total_count: 2, check_runs: [checkRun("failure", { name: "tests", html_url: "https://github.com/Workiva/agent-skills/runs/8" })] },
            { headers: { link: `<${page2}>; rel="next"` } },
          );
        }
        if (href === page2) return jsonResponse({ total_count: 2, check_runs: [checkRun("success")] });
        if (href.includes("/actions/runs")) return jsonResponse({ total_count: 1, workflow_runs: [workflowRun()] });
        if (href.includes("/status")) return jsonResponse({ total_count: 0, statuses: [], state: "success" });
        throw new Error(`unexpected ${href}`);
      },
    });
    assert.equal(passed.ok, true);
    assert.ok(seen.includes(page2));

    let shortCalls = 0;
    const short = await decide({}, {
      fetchImpl: routes({
        checkRuns: () => {
          shortCalls += 1;
          return jsonResponse({ total_count: 2, check_runs: [checkRun("success")] });
        },
        statuses: () => jsonResponse({ total_count: 0, statuses: [] }),
      }),
    });
    assert.equal(short.ok, false);
    assert.equal(shortCalls, 3);
    assert.match(short.summary, /total_count/);
    assert.match(short.summary, new RegExp(MARY));
  });

  it("does not send the token to a next link on another host", async () => {
    const seen = [];
    const result = await decide({}, {
      fetchImpl: async (url) => {
        const href = String(url);
        seen.push(href);
        assert.equal(href.includes("evil.example"), false);
        if (href.includes("/check-runs")) {
          return jsonResponse(
            { total_count: 2, check_runs: [checkRun("success")] },
            { headers: { link: '<https://evil.example/steal>; rel="next"' } },
          );
        }
        throw new Error(`unexpected ${href}`);
      },
    });
    assert.equal(result.ok, false);
    assert.equal(seen.length, 3);
    assert.match(result.summary, /3 attempts/);
  });

  it("fails when the API still errors after 3 attempts and retries a transient error", async () => {
    let errors = 0;
    const failed = await decide({}, {
      fetchImpl: async () => {
        errors += 1;
        return new Response("no", { status: 502 });
      },
    });
    assert.equal(failed.ok, false);
    assert.equal(errors, 3);
    assert.match(failed.summary, /3 attempts/);

    let attempts = 0;
    const passed = await decide({}, {
      fetchImpl: async (url) => {
        const href = String(url);
        if (href.includes("/check-runs")) {
          attempts += 1;
          if (attempts < 3) return new Response("no", { status: 502 });
          return jsonResponse({ total_count: 1, check_runs: [checkRun("success")] });
        }
        if (href.includes("/actions/runs")) return jsonResponse({ total_count: 1, workflow_runs: [workflowRun()] });
        return jsonResponse({ total_count: 0, statuses: [], state: "success" });
      },
    });
    assert.equal(passed.ok, true);
    assert.equal(attempts, 3);
  });

  it("fails closed for a fork, a bad SHA, a base other than master, and the wrong repository", async () => {
    const cases = [
      { headRepository: "other/agent-skills", summary: /fork/ },
      { headSha: "A".repeat(40), summary: /40 lowercase hex/ },
      { headSha: "abc", summary: /40 lowercase hex/ },
      { baseRef: "main", summary: /not master/ },
      { repository: "workiva/agent-skills", summary: /not Workiva\/agent-skills/ },
      { eventName: "pull_request", summary: /pull_request_target/ },
    ];
    for (const { summary, ...overrides } of cases) {
      let called = false;
      const result = await decide(overrides, {
        fetchImpl: async () => {
          called = true;
          throw new Error("api");
        },
      });
      assert.equal(result.ok, false);
      assert.equal(called, false);
      assert.match(result.summary, summary);
    }
  });

  it("strips newlines and breaks workflow commands in the summary", async () => {
    const name = "acq\r\n::error::pwn";
    const result = await decide({ requiredChecks: JSON.stringify([name]) }, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success", { name, html_url: "https://github.com/Workiva/agent-skills/runs/7" })],
      }),
    });
    assert.equal(result.ok, true);
    assert.equal(result.summary.includes("::"), false);
    const line = result.summary.split("\n").find((item) => item.includes("acq"));
    assert.ok(line);
    assert.equal(line.includes("::"), false);
    assert.match(line, /success/);
  });

  it("writes the step summary file", async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "merge-gate-"));
    try {
      const summaryPath = path.join(dir, "summary.md");
      const result = await evaluate(input({ summaryPath }), {
        now: () => 0,
        sleep: noSleep(),
        fetchImpl: snapshot(),
      });
      assert.equal(fs.readFileSync(summaryPath, "utf8"), result.summary);
      assert.match(result.summary, new RegExp(MARY));
      assert.match(result.summary, /success/);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it("fails a non-success status immediately when the check run is missing", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [],
        statuses: [{ context: MARY, state: "failure", target_url: "https://github.com/Workiva/agent-skills/status/4" }],
      }),
    });
    assert.equal(result.ok, false);
    const line = rowFor(result.summary, MARY);
    assert.match(line, /missing/);
    assert.match(line, /failure/);
    assert.match(result.summary, /does not allow/);
  });

  it("ignores a check run or commit status named merge-gate when that name is not required", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("success"),
          checkRun("failure", { name: "merge-gate", html_url: "https://github.com/Workiva/agent-skills/runs/9" }),
        ],
        statuses: [{ context: "merge-gate", state: "failure", target_url: "https://github.com/Workiva/agent-skills/status/9" }],
      }),
    });
    assert.equal(result.ok, true);
    assert.match(rowFor(result.summary, MARY), /success/);
    assert.equal(result.summary.includes("| merge-gate "), false);
  });

  it("lets a newer pull_request_target run replace an older Mary failure on the same SHA", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("failure", { id: 1, runId: 40, suite: 4, html_url: "https://github.com/Workiva/agent-skills/runs/40" }),
          checkRun("success", { id: 2, runId: 80, suite: 8, html_url: "https://github.com/Workiva/agent-skills/runs/80" }),
        ],
        workflowRuns: [
          workflowRun({ id: 40, check_suite_id: 4 }),
          workflowRun({ id: 80, check_suite_id: 8 }),
        ],
      }),
    });
    assert.equal(result.ok, true);
    const line = rowFor(result.summary, MARY);
    assert.match(line, /success/);
    assert.equal(line.includes("failure"), false);
    assert.equal(line.includes("/runs/40"), false);
  });

  it("waits for a newer Mary run that has not finished, and does not keep the older failure", async () => {
    let nowMs = 0;
    const sleeps = [];
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        sleeps.push(ms);
        nowMs = DEADLINE_MS;
      },
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("failure", { id: 1, runId: 40, suite: 4, html_url: "https://github.com/Workiva/agent-skills/runs/40" }),
        ],
        workflowRuns: [
          workflowRun({ id: 40, check_suite_id: 4, status: "completed" }),
          workflowRun({ id: 80, check_suite_id: 8, status: "queued" }),
        ],
      }),
    });
    assert.equal(result.ok, false);
    assert.deepEqual(sleeps, [POLL_MS]);
    assert.match(result.summary, /deadline/);
    const line = rowFor(result.summary, MARY);
    assert.match(line, /queued/);
    assert.equal(line.includes("failure"), false);
  });

  it("keeps waiting while Mary's workflow is queued and no check run exists", async () => {
    let nowMs = 0;
    const sleeps = [];
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        sleeps.push(ms);
        nowMs = DEADLINE_MS;
      },
      fetchImpl: snapshot({
        checkRuns: [],
        workflowRuns: [workflowRun({ status: "queued" })],
      }),
    });
    assert.equal(result.ok, false);
    assert.deepEqual(sleeps, [POLL_MS]);
    assert.match(result.summary, /deadline/);
    assert.equal(result.summary.includes("Every required check passed."), false);
  });

  it("fails immediately when a completed check named Mary comes from another workflow", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("success", { id: 3, runId: 90, suite: 9, html_url: "https://github.com/Workiva/agent-skills/runs/90" }),
        ],
        workflowRuns: [
          workflowRun({ id: 90, check_suite_id: 9, path: ".github/workflows/fake.yml", event: "pull_request" }),
          workflowRun({ id: 80, check_suite_id: 8, status: "queued" }),
        ],
      }),
    });
    assert.equal(result.ok, false);
    assert.match(result.summary, /does not accept/);
    assert.match(rowFor(result.summary, MARY), /success/);
    assert.equal(result.summary.includes("Every required check passed."), false);
  });

  it("does not accept a success that only copies Mary's details URL", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("success", {
            id: 5,
            suite: 99,
            runId: RUN_ID,
            html_url: "https://github.com/Workiva/agent-skills/runs/99",
          }),
        ],
        workflowRuns: [workflowRun()],
      }),
    });
    assert.equal(result.ok, false);
    assert.match(result.summary, /does not accept/);
  });

  it("lets a newer run of another required check replace an older failure from the same workflow", async () => {
    const result = await decide({ requiredChecks: '["tests"]' }, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("failure", { name: "tests", id: 1, runId: 40, suite: 4, html_url: "https://github.com/Workiva/agent-skills/runs/40" }),
          checkRun("success", { name: "tests", id: 2, runId: 80, suite: 8, html_url: "https://github.com/Workiva/agent-skills/runs/80" }),
        ],
        workflowRuns: [
          workflowRun({ id: 40, check_suite_id: 4, path: ".github/workflows/ci.yml", event: "pull_request" }),
          workflowRun({ id: 80, check_suite_id: 8, path: ".github/workflows/ci.yml", event: "pull_request" }),
        ],
      }),
    });
    assert.equal(result.ok, true);
    const line = rowFor(result.summary, "tests");
    assert.match(line, /success/);
    assert.equal(line.includes("failure"), false);
  });
});
