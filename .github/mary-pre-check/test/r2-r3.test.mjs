import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";

import { MAX_CALLS_PER_PR_PER_UTC_DAY, MAX_CALLS_PER_REPO_PER_UTC_DAY } from "../lib/config.mjs";
import { integrityManifest } from "../lib/lockfile.mjs";
import { evaluateRelease, failureExit, releaseExit } from "../release-block.mjs";
import { selectTrustedRun } from "../lib/release-rules.mjs";
import { checkRunWorkflowRunId, isTrustedReviewRun, sameCheckSuite, sameNameChecks } from "../lib/report-plan.mjs";
import { scanTarArchive } from "../lib/credential-scan.mjs";
import { extractTar, packFiles } from "../lib/tar.mjs";
import { checkTarballDir } from "../verify-tarballs.mjs";
import { readCreateResult, readEventsResult } from "../lib/cli-shape.mjs";
import { judgeReply } from "../verdict.mjs";
import { expected, gateText, goodVerdict, HEAD, tempDir } from "./helpers.mjs";

const SHA = "a".repeat(40);

describe("R2", () => {
  it("a changed, extra, or missing tarball fails before the key step", () => {
    const dir = tempDir();
    const bytes = Buffer.from("package-bytes");
    const integrity = `sha512-${createHash("sha512").update(bytes).digest("base64")}`;
    const lock = `packages:\n\n  demo@1.0.0:\n    resolution: {integrity: ${integrity}}\n\nsnapshots:\n`;
    fs.writeFileSync(path.join(dir, "0000.tgz"), bytes);
    assert.equal(checkTarballDir(dir, lock).count, 1);
    fs.writeFileSync(path.join(dir, "0000.tgz"), Buffer.from("changed"));
    assert.throws(() => checkTarballDir(dir, lock), /not in the lockfile/);
    fs.writeFileSync(path.join(dir, "0000.tgz"), bytes);
    fs.writeFileSync(path.join(dir, "0001.tgz"), Buffer.from("extra"));
    assert.throws(() => checkTarballDir(dir, lock), /not in the lockfile/);
    fs.rmSync(path.join(dir, "0000.tgz"));
    fs.rmSync(path.join(dir, "0001.tgz"));
    assert.throws(() => checkTarballDir(dir, lock), /missing/);
  });

  it("a job URL does not identify a same-name check; the check suite does", () => {
    const actions = { slug: "github-actions" };
    const runs = [
      { id: 10, name: "Mary Infosec Review", app: actions, details_url: "https://github.com/Workiva/agent-skills/actions/runs/999/job/5" },
      { id: 11, name: "Mary Infosec Review", app: { slug: "someone-else" }, details_url: "https://github.com/Workiva/agent-skills/actions/runs/1/job/1" },
      { id: 12, name: "Mary Infosec Review", app: actions, details_url: "https://github.com/Other/repo/actions/runs/3/job/1" },
      { id: 13, name: "CI", app: actions, details_url: "https://github.com/Workiva/agent-skills/actions/runs/4/job/1" },
    ];
    const named = sameNameChecks(runs);
    assert.deepEqual(named.map((run) => run.id), [10, 11, 12]);
    assert.deepEqual(named.map(checkRunWorkflowRunId), ["999", null, null]);
    const jobUrl = "https://github.com/Workiva/agent-skills/actions/runs/999/job/5";
    assert.equal(sameCheckSuite({ details_url: jobUrl, check_suite: { id: 5 } }, 5), true);
    assert.equal(sameCheckSuite({ details_url: jobUrl, check_suite: { id: 8 } }, 5), false);
    assert.equal(sameCheckSuite({ details_url: jobUrl, check_suite: { id: "5" } }, "5"), true);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "pull_request_target" }), true);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "pull_request_target", head_branch: "topic" }), true);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master" }), true);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "push" }), false);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "" }), false);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "topic" }), false);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/mary-pre-check.yml", event: "pull_request", head_branch: "master" }), false);
    assert.equal(isTrustedReviewRun({ path: ".github/workflows/other.yml", event: "push", head_branch: "master" }), false);
  });

  it("release block fails closed for every untrusted run shape", async () => {
    const cases = [
      { name: "no trusted run", runs: [], verdict: null, reason: "no_trusted_run" },
      { name: "another workflow path", runs: [{ path: ".github/workflows/ci.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "2", id: "1" }] },
      { name: "pull_request event", runs: [{ path: ".github/workflows/mary-pre-check.yml", event: "pull_request", head_branch: "master", head_sha: SHA, status: "completed", created_at: "2", id: "1" }] },
      { name: "another branch", runs: [{ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "topic", head_sha: SHA, status: "completed", created_at: "2", id: "1" }] },
    ];
    for (const item of cases) {
      const result = await evaluateRelease({
        sha: SHA,
        runs: item.runs,
        readVerdict: async () => item.verdict,
      });
      assert.equal(result.ok, false, item.name);
    }
    const missing = await evaluateRelease({
      sha: SHA,
      runs: [{ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "2", id: "9" }],
      readVerdict: async () => null,
    });
    assert.equal(missing.reason, "missing_artifact");
    const otherSha = await evaluateRelease({
      sha: SHA,
      runs: [{ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "2", id: "9" }],
      readVerdict: async () => ({ outcome: "pass", head_sha: "b".repeat(40) }),
    });
    assert.equal(otherSha.reason, "verdict_not_pass");
    const notPass = await evaluateRelease({
      sha: SHA,
      runs: [{ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "2", id: "9" }],
      readVerdict: async () => ({ outcome: "fail", head_sha: SHA }),
    });
    assert.equal(notPass.reason, "verdict_not_pass");
    const forged = await evaluateRelease({
      sha: SHA,
      runs: [{ path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "2", id: "9", conclusion: "success" }],
      readVerdict: async () => ({ outcome: "fail", head_sha: SHA }),
      checkRuns: [{ name: "Mary Infosec Review", conclusion: "success", external_id: "forged" }],
    });
    assert.equal(forged.reason, "verdict_not_pass");
    assert.equal(releaseExit({ ok: false, mode: "shadow" }).exitCode, 0);
    assert.equal(releaseExit({ ok: false, mode: "enforce" }).exitCode, 1);
    const newest = selectTrustedRun([
      { path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "1", id: "1" },
      { path: ".github/workflows/mary-pre-check.yml", event: "push", head_branch: "master", head_sha: SHA, status: "completed", created_at: "9", id: "2" },
    ], SHA);
    assert.equal(newest.id, "2");
  });

  it("PR closed, head moved, or base changed fails", async () => {
    const reply = gateText(goodVerdict());
    const closed = await judgeReply(reply, expected(), { async getPull() { return { state: "closed", headSha: HEAD, baseRef: "master" }; } });
    assert.equal(closed.reason, "pr_not_open");
    const moved = await judgeReply(reply, expected(), { async getPull() { return { state: "open", headSha: "c".repeat(40), baseRef: "master" }; } });
    assert.equal(moved.reason, "head_moved");
    const base = await judgeReply(reply, expected(), { async getPull() { return { state: "open", headSha: HEAD, baseRef: "develop" }; } });
    assert.equal(base.reason, "base_changed");
  });

  it("a secret pattern in the JSON is withheld", () => {
    const result = judgeSyncSecret();
    assert.equal(result.reason, "secret_pattern");
    assert.equal(result.withhold, true);
  });

  it("unrecognised CLI output, delivery failure, 402, 429, and timeout fail closed", () => {
    assert.equal(readCreateResult("not-json", 1).reason, "cli_exit");
    assert.equal(readCreateResult(JSON.stringify({ error: { code: "rate_limited", message: "Rate limited" } }), 1).reason, "http_429");
    assert.equal(readCreateResult(JSON.stringify({ error: { code: "failed", message: "The start session request failed (402): no" } }), 1).reason, "http_402");
    assert.equal(readCreateResult(JSON.stringify({ error: { code: "failed", message: "Delivery del was skipped; it reached no session." } }), 1).reason, "delivery_skipped");
    assert.equal(readCreateResult(JSON.stringify({ error: { code: "failed", message: "Delivery del was failed; it reached no session." } }), 1).reason, "delivery_failed");
    assert.equal(readCreateResult(JSON.stringify({ error: { code: "pending", message: "slow" } }), 3).reason, "timeout");
    assert.equal(readCreateResult("{", 0).reason, "unrecognised_cli_shape");
    assert.equal(readEventsResult(JSON.stringify({ sessionId: "ses_1", events: [] }), 0).reason, "no_final_message");
    assert.equal(readEventsResult(JSON.stringify({ sessionId: "ses_1", events: [{ type: "turn.failed", data: { message: "x" } }] }), 0).reason, "delivery_failed");
  });
});

function judgeSyncSecret() {
  const verdict = goodVerdict({
    findings: [{ id: "F1", severity: "low", title: "token ghp_abcdefghijklmnopqrstuvwxyz" }],
  });
  return evaluateReplySecret(verdict);
}

import { evaluateReply } from "../lib/verdict-rules.mjs";

function evaluateReplySecret(verdict) {
  return evaluateReply(gateText(verdict), expected());
}

describe("R3", () => {
  it("a release-block failure warns and exits 0 in shadow, and exits 1 in enforce", () => {
    assert.equal(failureExit("shadow").exitCode, 0);
    assert.equal(failureExit("shadow").warn, true);
    assert.equal(failureExit("enforce").exitCode, 1);
    assert.equal(failureExit("enforce").warn, false);
    assert.equal(failureExit("").exitCode, 1);
  });

  it("caps come from config and default to 6 and 60", () => {
    assert.equal(MAX_CALLS_PER_PR_PER_UTC_DAY, 6);
    assert.equal(MAX_CALLS_PER_REPO_PER_UTC_DAY, 60);
  });

  it("the integrity manifest changes when the lockfile changes", () => {
    const lock = "packages:\n\n  demo@1.0.0:\n    resolution: {integrity: sha512-aaaa}\n\nsnapshots:\n";
    const changed = lock.replace("aaaa", "bbbb");
    assert.notEqual(integrityManifest(lock), integrityManifest(changed));
  });

  it("rejects a symlink target that contains ..", () => {
    const src = tempDir();
    const linkDir = path.join(src, "node_modules", ".pnpm", "left@1.0.0", "node_modules");
    fs.mkdirSync(linkDir, { recursive: true });
    const target = `../../right@1.0.0/node_modules/${"r".repeat(90)}`;
    assert.ok(target.length > 100);
    fs.symlinkSync(target, path.join(linkDir, "right"));
    const archive = path.join(src, "tree.tar");
    execFileSync("tar", ["--format=posix", "-cf", archive, "-C", src, "node_modules"]);
    const out = tempDir();
    assert.throws(() => extractTar(fs.readFileSync(archive), out), /symlink/);
  });

  it("extraction rejects an absolute path, a parent path, an escaping symlink, a hard link, and a device", () => {
    const dest = tempDir();
    assert.throws(() => extractTar(packFiles([{ name: "/etc/passwd", data: Buffer.from("x") }]), dest), /absolute/);
    assert.throws(() => extractTar(packFiles([{ name: "../outside", data: Buffer.from("x") }]), dest), /\.\./);
    assert.throws(() => extractTar(packFiles([{ name: "link", typeflag: "2", linkname: "../outside" }]), dest), /symlink/);
    assert.throws(() => extractTar(packFiles([{ name: "hard", typeflag: "1", linkname: "file" }]), dest), /hard link/);
    assert.throws(() => extractTar(packFiles([{ name: "dev", typeflag: "3" }]), dest), /device/);
  });

  it("credential material in a tar fails", () => {
    const home = os.homedir();
    const secrets = { values: ["artifactory-test-secret-value-12345"], hasArtifactoryPass: true, hasUserconfigAuth: true };
    const cases = [
      { entry: "config/file.txt", sample: "_authToken=abc", rule: "auth_token" },
      { entry: "config/file.txt", sample: "ARTIFACTORY=1", rule: "artifactory" },
      { entry: "node_modules/pkg/file.txt", sample: `${home}/.npmrc`, rule: "home_path" },
    ];
    for (const { entry, sample, rule } of cases) {
      const archive = packFiles([{ name: entry, data: Buffer.from(sample) }]);
      assert.deepEqual(scanTarArchive(archive, home, secrets), {
        code: "tar_credentials",
        rule,
        entry,
      });
    }
    const named = packFiles([{ name: "node_modules/.npmrc", data: Buffer.from("x") }]);
    assert.deepEqual(scanTarArchive(named, home, secrets), {
      code: "tar_credentials",
      rule: "npmrc_entry",
      entry: "node_modules/.npmrc",
    });
  });
});
