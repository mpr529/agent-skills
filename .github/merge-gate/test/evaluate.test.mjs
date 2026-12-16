import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";

import { DEADLINE_MS, POLL_MS, TRUSTED_PRODUCERS, evaluate, isMergeGateDiffPath, isTrustedWorkflowPath, parseRequiredChecks } from "../evaluate.mjs";
import { isGateFile } from "../../mary-pre-check/lib/gate-files.mjs";

const SHA = "0123456789abcdef0123456789abcdef01234567";
const MARY = "Mary Infosec Review";
const MARY_URL = "https://github.com/Workiva/agent-skills/runs/1";
const MARY_WORKFLOW = ".github/workflows/mary-pre-check.yml";
const PR = "7";

function input(overrides = {}) {
  return {
    repository: "Workiva/agent-skills",
    eventName: "pull_request_target",
    baseRef: "master",
    headSha: SHA,
    headRepository: "Workiva/agent-skills",
    pullNumber: PR,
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
  const runId = overrides.runId ?? "100";
  const jobId = overrides.jobId ?? "200";
  return {
    name: overrides.name ?? MARY,
    status,
    conclusion: Object.hasOwn(overrides, "conclusion") ? overrides.conclusion : status === "completed" ? conclusion : null,
    html_url: overrides.html_url ?? MARY_URL,
    details_url: Object.hasOwn(overrides, "details_url")
      ? overrides.details_url
      : `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/${jobId}`,
    app: Object.hasOwn(overrides, "app") ? overrides.app : { slug: "github-actions" },
  };
}

function pullBody(overrides = {}) {
  return {
    number: Number(PR),
    base: { ref: "master" },
    head: { sha: SHA, repo: { full_name: "Workiva/agent-skills" } },
    ...overrides,
  };
}

function trustedRun(overrides = {}) {
  return {
    path: MARY_WORKFLOW,
    event: "pull_request_target",
    head_sha: SHA,
    ...overrides,
  };
}

function routes(handler) {
  return async (url, init) => {
    const href = String(url);
    if (href.includes(`/pulls/${PR}/files`)) {
      return handler.files ? handler.files(href, init) : jsonResponse([{ filename: "README.md" }]);
    }
    if (href.includes(`/pulls/${PR}`)) {
      return handler.pull ? handler.pull(href, init) : jsonResponse(pullBody());
    }
    if (href.includes("/actions/runs/")) {
      if (handler.run) return handler.run(href, init);
      const id = /\/actions\/runs\/([0-9]+)/.exec(href)?.[1] ?? "";
      const extra = handler.runFor ? handler.runFor(id) : null;
      return jsonResponse(trustedRun(extra ?? {}));
    }
    if (href.includes("/check-runs")) return handler.checkRuns(href, init);
    if (href.includes("/status")) return handler.statuses(href, init);
    throw new Error(`unexpected ${href}`);
  };
}

function snapshot({ checkRuns = [checkRun("success")], statuses = [], checkTotal, statusTotal, checkHeaders, runFor, files } = {}) {
  return routes({
    checkRuns: () => jsonResponse(
      { total_count: checkTotal ?? checkRuns.length, check_runs: checkRuns },
      { headers: checkHeaders },
    ),
    statuses: () => jsonResponse({ total_count: statusTotal ?? statuses.length, statuses, state: "pending" }),
    runFor,
    files,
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
        calls.push({ url: new URL(String(url)), authorization: init.headers.Authorization, redirect: init.redirect });
        return snapshot()(url, init);
      },
    });
    assert.equal(result.ok, true);
    const checks = calls.find((call) => call.url.pathname.includes("/check-runs"));
    assert.equal(checks.authorization, "Bearer test-token");
    assert.equal(checks.url.searchParams.get("filter"), "latest");
    assert.equal(checks.url.searchParams.get("per_page"), "100");
    assert.ok(checks.url.pathname.includes(`/${SHA}/check-runs`));
    const runCall = calls.find((call) => call.url.pathname.includes("/actions/runs/"));
    assert.ok(runCall);
    assert.equal(runCall.authorization, "Bearer test-token");
    assert.match(runCall.url.pathname, /\/actions\/runs\/100$/);
    assert.equal(calls.every((call) => call.authorization === "Bearer test-token" && call.redirect === "error"), true);
    assert.match(rowFor(result.summary, MARY), /success/);
    assert.equal(rowFor(result.summary, MARY).includes("untrusted"), false);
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
        if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename: "README.md" }]);
        if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
        if (href.includes("/actions/runs/")) return jsonResponse(trustedRun());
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
        if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename: "README.md" }]);
        if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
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
    assert.equal(seen.filter((href) => href.includes("/check-runs")).length, 3);
    assert.equal(seen.some((href) => href.includes("evil.example")), false);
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
        if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename: "README.md" }]);
        if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
        if (href.includes("/actions/runs/")) return jsonResponse(trustedRun());
        if (href.includes("/check-runs")) {
          attempts += 1;
          if (attempts < 3) return new Response("no", { status: 502 });
          return jsonResponse({ total_count: 1, check_runs: [checkRun("success")] });
        }
        if (href.includes("/status")) return jsonResponse({ total_count: 0, statuses: [], state: "success" });
        throw new Error(`unexpected ${href}`);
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
      { pullNumber: "", summary: /positive integer/ },
      { pullNumber: "0", summary: /positive integer/ },
      { pullNumber: "01", summary: /positive integer/ },
      { pullNumber: "7 ", summary: /positive integer/ },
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

  it("does not let a lone pull_request job satisfy Mary while the trusted run is missing", async () => {
    const cases = [
      { path: ".github/workflows/evil.yml", event: "pull_request" },
      { path: MARY_WORKFLOW, event: "pull_request" },
      { path: MARY_WORKFLOW, event: "push" },
      { path: `${MARY_WORKFLOW}@refs/heads/feature`, event: "pull_request_target" },
      { path: MARY_WORKFLOW, event: "pull_request_target", head_sha: "b".repeat(40) },
    ];
    for (const workflow of cases) {
      let nowMs = 0;
      const sleeps = [];
      const result = await decide({}, {
        now: () => nowMs,
        sleep: async (ms) => {
          sleeps.push(ms);
          nowMs = DEADLINE_MS;
        },
        fetchImpl: snapshot({
          checkRuns: [checkRun("success", { runId: "9", html_url: "https://github.com/Workiva/agent-skills/runs/9" })],
          runFor: () => workflow,
        }),
      });
      assert.equal(result.ok, false, JSON.stringify(workflow));
      assert.deepEqual(sleeps, [POLL_MS]);
      assert.match(result.summary, /deadline/);
      assert.match(rowFor(result.summary, MARY), /missing/);
      assert.match(rowFor(result.summary, MARY), /success/);
      assert.match(rowFor(result.summary, MARY), /untrusted/);
      assert.equal(result.summary.includes("Every required check passed."), false);
    }
  });

  it("passes once the trusted Mary run appears after an untrusted success", async () => {
    let nowMs = 0;
    let polls = 0;
    const sleeps = [];
    const result = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        sleeps.push(ms);
        nowMs += ms;
      },
      fetchImpl: async (url) => {
        const href = String(url);
        if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename: "README.md" }]);
        if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
        if (href.includes("/status")) return jsonResponse({ total_count: 0, statuses: [] });
        if (href.includes("/actions/runs/9")) return jsonResponse(trustedRun({ path: ".github/workflows/evil.yml", event: "pull_request" }));
        if (href.includes("/actions/runs/100")) return jsonResponse(trustedRun());
        if (href.includes("/check-runs")) {
          polls += 1;
          const runs = [checkRun("success", { runId: "9", html_url: "https://github.com/Workiva/agent-skills/runs/9" })];
          if (polls >= 2) runs.push(checkRun("success", { runId: "100" }));
          return jsonResponse({ total_count: runs.length, check_runs: runs });
        }
        throw new Error(`unexpected ${href}`);
      },
    });
    assert.equal(result.ok, true);
    assert.equal(polls, 2);
    assert.deepEqual(sleeps, [POLL_MS]);
    assert.match(rowFor(result.summary, MARY), /success/);
  });

  it("keeps waiting while the trusted Mary run is in progress even if another job succeeded", async () => {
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
          checkRun(null, { status: "in_progress", runId: "100", html_url: "https://github.com/Workiva/agent-skills/runs/100" }),
          checkRun("success", { runId: "9", html_url: "https://github.com/Workiva/agent-skills/runs/9" }),
        ],
        runFor: (id) => (id === "100" ? {} : { path: ".github/workflows/evil.yml", event: "pull_request" }),
      }),
    });
    assert.equal(result.ok, false);
    assert.deepEqual(sleeps, [POLL_MS]);
    assert.match(result.summary, /deadline/);
    assert.equal(result.summary.includes("Every required check passed."), false);
  });

  it("accepts the master ref suffixes on Mary's workflow path and rejects a job URL it did not build", async () => {
    for (const path of [
      MARY_WORKFLOW,
      `${MARY_WORKFLOW}@master`,
      `${MARY_WORKFLOW}@refs/heads/master`,
      `Workiva/agent-skills/${MARY_WORKFLOW}@refs/heads/master`,
    ]) {
      const result = await decide({}, {
        fetchImpl: snapshot({ runFor: () => ({ path }) }),
      });
      assert.equal(result.ok, true, path);
    }

    const seen = [];
    let nowMs = 0;
    const foreign = await decide({}, {
      now: () => nowMs,
      sleep: async (ms) => {
        nowMs = DEADLINE_MS;
        return ms;
      },
      fetchImpl: async (url) => {
        const href = String(url);
        seen.push(href);
        assert.equal(href.includes("evil.example"), false);
        if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename: "README.md" }]);
        if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
        if (href.includes("/status")) return jsonResponse({ total_count: 0, statuses: [] });
        if (href.includes("/check-runs")) {
          return jsonResponse({
            total_count: 1,
            check_runs: [checkRun("success", {
              details_url: "https://evil.example/actions/runs/9/job/1",
              app: { slug: "github-actions" },
            })],
          });
        }
        throw new Error(`unexpected ${href}`);
      },
    });
    assert.equal(foreign.ok, false);
    assert.equal(seen.some((href) => href.includes("/actions/runs/")), false);
    assert.match(foreign.summary, /deadline/);

    let otherNow = 0;
    const otherApp = await decide({}, {
      now: () => otherNow,
      sleep: async () => {
        otherNow = DEADLINE_MS;
      },
      fetchImpl: snapshot({
        checkRuns: [checkRun("success", { app: { slug: "someone-else" } })],
      }),
    });
    assert.equal(otherApp.ok, false);
    assert.match(otherApp.summary, /deadline/);
  });

  it("fails when the workflow run lookup still errors after 3 attempts", async () => {
    let runs = 0;
    const result = await decide({}, {
      fetchImpl: async (url) => {
        const href = String(url);
        if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename: "README.md" }]);
        if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
        if (href.includes("/check-runs")) return jsonResponse({ total_count: 1, check_runs: [checkRun("success")] });
        if (href.includes("/status")) return jsonResponse({ total_count: 0, statuses: [] });
        if (href.includes("/actions/runs/")) {
          runs += 1;
          return new Response("no", { status: 502 });
        }
        throw new Error(`unexpected ${href}`);
      },
    });
    assert.equal(result.ok, false);
    assert.equal(runs, 3);
    assert.match(result.summary, /3 attempts/);
  });

  it("fails a red extra run of Mary's name and still fails closed on a gate-file diff", async () => {
    const extraRed = await decide({}, {
      fetchImpl: snapshot({
        checkRuns: [
          checkRun("success", { runId: "100" }),
          checkRun("failure", { runId: "9", html_url: "https://github.com/Workiva/agent-skills/runs/9" }),
        ],
        runFor: (id) => (id === "100" ? {} : { path: ".github/workflows/evil.yml", event: "pull_request" }),
      }),
    });
    assert.equal(extraRed.ok, false);
    assert.match(extraRed.summary, /does not allow/);
    const line = rowFor(extraRed.summary, MARY);
    assert.match(line, /success/);
    assert.match(line, /failure/);

    for (const filename of [
      ".github/merge-gate/evaluate.mjs",
      ".github/workflows/merge-gate.yml",
      "foo/../.github/merge-gate/evaluate.mjs",
      "../outside",
    ]) {
      const seen = [];
      const result = await decide({}, {
        fetchImpl: async (url) => {
          const href = String(url);
          seen.push(href);
          if (href.includes(`/pulls/${PR}/files`)) return jsonResponse([{ filename }]);
          if (href.includes(`/pulls/${PR}`)) return jsonResponse(pullBody());
          throw new Error(`unexpected ${href}`);
        },
      });
      assert.equal(result.ok, false, filename);
      assert.match(result.summary, /merge-gate/);
      assert.equal(seen.some((href) => href.includes("/check-runs")), false);
    }

    const renamed = await decide({}, {
      fetchImpl: snapshot({
        files: () => jsonResponse([{
          filename: "skills/moved.mjs",
          previous_filename: ".github/merge-gate/evaluate.mjs",
        }]),
      }),
    });
    assert.equal(renamed.ok, false);
    assert.match(renamed.summary, /\.github\/merge-gate\/evaluate\.mjs/);
  });

  it("fails closed when the pull request API disagrees with the event", async () => {
    const cases = [
      { pull: pullBody({ head: { sha: "b".repeat(40), repo: { full_name: "Workiva/agent-skills" } } }), summary: /does not match the head SHA/ },
      { pull: pullBody({ base: { ref: "develop" } }), summary: /not master/ },
      { pull: pullBody({ head: { sha: SHA, repo: { full_name: "other/agent-skills" } } }), summary: /fork/ },
    ];
    for (const { pull, summary } of cases) {
      const seen = [];
      const result = await decide({}, {
        fetchImpl: async (url) => {
          const href = String(url);
          seen.push(href);
          if (href.includes(`/pulls/${PR}`) && !href.includes("/files")) return jsonResponse(pull);
          throw new Error(`unexpected ${href}`);
        },
      });
      assert.equal(result.ok, false);
      assert.match(result.summary, summary);
      assert.equal(seen.some((href) => href.includes("/check-runs")), false);
    }
  });

  it("pins Mary to mary-pre-check on pull_request_target and treats merge-gate paths as gate files", () => {
    assert.deepEqual(TRUSTED_PRODUCERS[MARY], { path: MARY_WORKFLOW, event: "pull_request_target" });
    for (const path of [
      MARY_WORKFLOW,
      `${MARY_WORKFLOW}@master`,
      `${MARY_WORKFLOW}@refs/heads/master`,
      `Workiva/agent-skills/${MARY_WORKFLOW}`,
    ]) {
      assert.equal(isTrustedWorkflowPath(path, MARY_WORKFLOW), true, path);
    }
    for (const path of [
      ".github/workflows/evil.yml",
      `${MARY_WORKFLOW}@refs/heads/feature`,
      `${MARY_WORKFLOW}@`,
      `other/agent-skills/${MARY_WORKFLOW}`,
      `${MARY_WORKFLOW}@master@evil`,
    ]) {
      assert.equal(isTrustedWorkflowPath(path, MARY_WORKFLOW), false, path);
    }
    for (const file of [".github/merge-gate/evaluate.mjs", "foo/../.github/merge-gate/evaluate.mjs", ".github/workflows/merge-gate.yml"]) {
      assert.equal(isMergeGateDiffPath(file), true, file);
      assert.equal(isGateFile(file), true, file);
    }
    assert.equal(isMergeGateDiffPath(".github/workflows/ci.yml"), false);
    assert.equal(isGateFile(".github/workflows/ci.yml"), true);
    assert.equal(isMergeGateDiffPath("skills/example/SKILL.md"), false);
    assert.equal(isGateFile("skills/example/SKILL.md"), false);
  });
});
