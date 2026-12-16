import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";

import { DEADLINE_MS, POLL_MS, evaluate, parseRequiredChecks } from "../evaluate.mjs";

const SHA = "0123456789abcdef0123456789abcdef01234567";
const MARY = "Mary Infosec Review";
const MARY_URL = "https://github.com/Workiva/agent-skills/runs/1";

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
  return {
    name: overrides.name ?? MARY,
    status,
    conclusion: Object.hasOwn(overrides, "conclusion") ? overrides.conclusion : status === "completed" ? conclusion : null,
    html_url: overrides.html_url ?? MARY_URL,
  };
}

const GATE_WORKFLOW = ".github/workflows/merge-gate.yml";

function routes(handler) {
  return async (url, init) => {
    const href = String(url);
    if (href.includes("/check-runs")) return handler.checkRuns(href, init);
    if (href.includes("/actions/runs")) {
      if (!handler.workflowRuns) throw new Error(`unexpected ${href}`);
      return handler.workflowRuns(href, init);
    }
    if (href.includes("/status")) return handler.statuses(href, init);
    throw new Error(`unexpected ${href}`);
  };
}

function snapshot({ checkRuns = [checkRun("success")], statuses = [], checkTotal, statusTotal, checkHeaders, workflowRuns } = {}) {
  return routes({
    checkRuns: () => jsonResponse(
      { total_count: checkTotal ?? checkRuns.length, check_runs: checkRuns },
      { headers: checkHeaders },
    ),
    statuses: () => jsonResponse({ total_count: statusTotal ?? statuses.length, statuses, state: "pending" }),
    workflowRuns: workflowRuns
      ? (href) => {
          const id = new URL(String(href)).searchParams.get("check_suite_id");
          if (!Object.hasOwn(workflowRuns, id)) throw new Error(`unexpected suite ${id}`);
          const run = workflowRuns[id];
          const runs = Array.isArray(run) ? run : run == null ? [] : [run];
          return jsonResponse({ total_count: runs.length, workflow_runs: runs });
        }
      : undefined,
  });
}

function gateRun(suiteId, overrides = {}) {
  return {
    name: "merge-gate",
    status: overrides.status ?? "in_progress",
    conclusion: Object.hasOwn(overrides, "conclusion") ? overrides.conclusion : null,
    html_url: overrides.html_url ?? "https://github.com/Workiva/agent-skills/actions/runs/9/job/1",
    details_url: overrides.details_url,
    check_suite: Object.hasOwn(overrides, "check_suite") ? overrides.check_suite : { id: suiteId },
  };
}

function workflowRun(event = "pull_request_target", path = GATE_WORKFLOW) {
  return { path, event };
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
      JSON.stringify({ checks: [MARY], allow: ["skipped"] }),
      JSON.stringify({ checks: [MARY], allow: ["neutral", "failure"] }),
      JSON.stringify({ checks: [MARY], allow: ["success"] }),
      JSON.stringify({ checks: [MARY], allow: "neutral" }),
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
    assert.equal(parseRequiredChecks(JSON.stringify({ checks: [MARY] })).allowNeutral, false);
    assert.equal(parseRequiredChecks(JSON.stringify({ checks: [MARY], allow: [] })).allowNeutral, false);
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
    assert.equal(calls.some((call) => String(call.url).includes("/actions/runs")), false);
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

  it("does not treat this workflow's own merge-gate check as a spoof", async () => {
    let suiteCalls = 0;
    let nowMs = 0;
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async () => {
        nowMs = DEADLINE_MS;
      },
      fetchImpl: async (url, init) => {
        const href = String(url);
        if (href.includes("/actions/runs")) {
          suiteCalls += 1;
          assert.equal(init.headers.Authorization, "Bearer test-token");
          assert.equal(new URL(href).searchParams.get("check_suite_id"), "5");
        }
        return snapshot({
          checkRuns: [checkRun(null, { status: "in_progress" }), gateRun(5)],
          workflowRuns: { 5: workflowRun() },
        })(url, init);
      },
    });
    assert.equal(result.ok, false);
    assert.equal(suiteCalls, 1);
    assert.match(result.summary, /deadline/);
    assert.equal(result.summary.includes("did not come from"), false);

    const passed = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success"), gateRun(5, { status: "in_progress" })],
        workflowRuns: { 5: workflowRun() },
      }),
    });
    assert.equal(passed.ok, true);
    assert.match(rowFor(passed.summary, MARY), /success/);
    assert.equal(passed.summary.includes("did not come from"), false);
  });

  it("passes two trusted merge-gate runs and fails when either run is not this workflow", async () => {
    const trusted = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success"), gateRun(5), gateRun(6, { status: "completed", conclusion: "cancelled" })],
        workflowRuns: {
          5: workflowRun(),
          6: workflowRun(),
        },
      }),
    });
    assert.equal(trusted.ok, true);

    const branchCopy = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success"), gateRun(8, {
          details_url: "https://github.com/Workiva/agent-skills/actions/runs/1/job/1",
          html_url: "https://example.com/a::b\n::warning::x",
          status: "completed",
          conclusion: "success\n::error::",
        })],
        workflowRuns: { 8: workflowRun("pull_request", GATE_WORKFLOW) },
      }),
    });
    assert.equal(branchCopy.ok, false);
    assert.match(branchCopy.summary, /did not come from/);
    assert.match(branchCopy.summary, new RegExp(MARY));
    assert.match(rowFor(branchCopy.summary, MARY), /success/);
    const spoofLine = rowFor(branchCopy.summary, "merge-gate");
    assert.ok(spoofLine);
    assert.equal(spoofLine.includes("::"), false);
    assert.equal(spoofLine.includes("\n"), false);

    const otherFile = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success"), gateRun(9)],
        workflowRuns: { 9: workflowRun("pull_request_target", ".github/workflows/sneaky.yml") },
      }),
    });
    assert.equal(otherFile.ok, false);
    assert.match(otherFile.summary, /sneaky/);
  });

  it("fails a merge-gate check that is not a workflow run, or whose suite page is short", async () => {
    const calls = [];
    const created = await decide({}, {
      fetchImpl: async (url) => {
        calls.push(String(url));
        return snapshot({
          checkRuns: [checkRun("success"), gateRun(11, {
            check_suite: {},
            details_url: "https://github.com/Workiva/agent-skills/actions/runs/1/job/1",
          })],
        })(url);
      },
    });
    assert.equal(created.ok, false);
    assert.equal(calls.some((href) => href.includes("/actions/runs")), false);
    assert.match(created.summary, /did not come from/);

    const notAWorkflow = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success"), gateRun(12)],
        workflowRuns: { 12: null },
      }),
    });
    assert.equal(notAWorkflow.ok, false);
    assert.match(notAWorkflow.summary, /did not come from/);

    let suiteCalls = 0;
    const short = await decide({}, {
      fetchImpl: async (url) => {
        const href = String(url);
        if (href.includes("/actions/runs")) {
          suiteCalls += 1;
          return jsonResponse({
            total_count: 2,
            workflow_runs: [workflowRun(), workflowRun("pull_request")],
          }, { headers: { link: '<https://evil.example/steal>; rel="next"' } });
        }
        return snapshot({
          checkRuns: [checkRun("success"), gateRun(13)],
        })(url);
      },
    });
    assert.equal(short.ok, false);
    assert.equal(suiteCalls, 3);
    assert.match(short.summary, /total_count/);
    assert.match(short.summary, new RegExp(MARY));
  });

  it("fails when a commit status uses the merge-gate context", async () => {
    const result = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [checkRun("success")],
        statuses: [{ context: "merge-gate", state: "success", target_url: "https://github.com/Workiva/agent-skills/status/9" }],
      }),
    });
    assert.equal(result.ok, false);
    assert.match(result.summary, /cannot satisfy this gate/);
    assert.match(rowFor(result.summary, "merge-gate"), /success/);
    assert.match(rowFor(result.summary, MARY), /success/);
  });

  it("fails the suite lookup when the Actions API keeps returning an error", async () => {
    let suiteCalls = 0;
    const result = await decide({}, {
      fetchImpl: async (url) => {
        const href = String(url);
        if (href.includes("/actions/runs")) {
          suiteCalls += 1;
          return new Response("no", { status: 502 });
        }
        return snapshot({
          checkRuns: [checkRun("success"), gateRun(14)],
        })(url);
      },
    });
    assert.equal(result.ok, false);
    assert.equal(suiteCalls, 3);
    assert.match(result.summary, /3 attempts/);
    assert.match(result.summary, new RegExp(MARY));
  });
});
