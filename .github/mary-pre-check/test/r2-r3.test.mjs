import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";

import { exclusionError } from "../lib/exclusions.mjs";
import { MAX_CALLS_PER_PR_PER_UTC_DAY, MAX_CALLS_PER_REPO_PER_UTC_DAY } from "../lib/config.mjs";
import { integrityManifest } from "../lib/lockfile.mjs";
import { evaluateRelease, releaseExit } from "../release-block.mjs";
import { selectTrustedRun } from "../lib/release-rules.mjs";
import { sameNameSpoofs } from "../lib/report-plan.mjs";
import { scanTarArchive } from "../lib/credential-scan.mjs";
import { extractTar, packFiles } from "../lib/tar.mjs";
import { checkManifest, manifestFor } from "../tree-digest.mjs";
import { checkTarballDir } from "../verify-tarballs.mjs";
import { readCreateResult, readEventsResult } from "../lib/cli-shape.mjs";
import { judgeReply } from "../verdict.mjs";
import { expected, gateText, goodVerdict, HEAD, tempDir } from "./helpers.mjs";

const SHA = "a".repeat(40);

function tree(root) {
  const modules = path.join(root, "node_modules", "pkg");
  fs.mkdirSync(modules, { recursive: true });
  fs.writeFileSync(path.join(modules, "index.js"), "console.log(1)\n");
  fs.mkdirSync(path.join(root, "node_modules", ".bin"), { recursive: true });
  fs.writeFileSync(path.join(root, "node_modules", ".bin", "tool"), "#!/bin/sh\n");
  fs.symlinkSync("../pkg/index.js", path.join(modules, "link.js"));
  fs.writeFileSync(path.join(root, "tree-digest-exclude.txt"), "node_modules/.modules.yaml\tpnpm metadata not executed\n");
  fs.writeFileSync(path.join(root, "node_modules", ".modules.yaml"), `store: ${root}\n`);
}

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

  it("duplicate and spoofed checks are found on re-list", () => {
    const runs = [
      { id: 10, name: "Mary pre-check (automated, not a security review)", external_id: "999" },
      { id: 11, name: "Mary pre-check (automated, not a security review)", external_id: "1" },
      { id: 12, name: "CI", external_id: "1" },
    ];
    const spoofs = sameNameSpoofs(runs, { ourId: 11 });
    assert.deepEqual(spoofs.map((run) => run.id), [10]);
    assert.equal(spoofs[0].external_id, "999");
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
      checkRuns: [{ name: "Mary pre-check (automated, not a security review)", conclusion: "success", external_id: "forged" }],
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
  it("the tree digest is identical across two roots", () => {
    const left = tempDir();
    const right = tempDir();
    tree(left);
    tree(right);
    assert.equal(manifestFor(left), manifestFor(right));
    assert.equal(manifestFor(left).includes(left), false);
  });

  it("rejects exclusions under .bin, loadable extensions, and package.json", () => {
    assert.match(exclusionError("node_modules/.bin/tool\tshim"), /under \.bin/);
    assert.match(exclusionError("node_modules/pkg/index.js\tcode"), /\.js/);
    assert.match(exclusionError("node_modules/pkg/index.mjs\tcode"), /\.mjs/);
    assert.match(exclusionError("node_modules/pkg/index.cjs\tcode"), /\.cjs/);
    assert.match(exclusionError("node_modules/pkg/addon.node\tnative"), /\.node/);
    assert.match(exclusionError("node_modules/pkg/package.json\tmanifest"), /package\.json/);
  });

  it("an extra file under .bin fails the digest", () => {
    const root = tempDir();
    tree(root);
    const expectedText = manifestFor(root);
    fs.writeFileSync(path.join(root, "node_modules", ".bin", "extra"), "#!/bin/sh\n");
    assert.throws(() => checkManifest(root, expectedText), /does not match/);
  });

  it("caps come from config and default to 6 and 30", () => {
    assert.equal(MAX_CALLS_PER_PR_PER_UTC_DAY, 6);
    assert.equal(MAX_CALLS_PER_REPO_PER_UTC_DAY, 30);
  });

  it("the integrity manifest changes when the lockfile changes", () => {
    const lock = "packages:\n\n  demo@1.0.0:\n    resolution: {integrity: sha512-aaaa}\n\nsnapshots:\n";
    const changed = lock.replace("aaaa", "bbbb");
    assert.notEqual(integrityManifest(lock), integrityManifest(changed));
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
    for (const sample of ["_authToken=abc", "ARTIFACTORY=1", `${home}/.npmrc`]) {
      const archive = packFiles([{ name: "node_modules/pkg/file.txt", data: Buffer.from(sample) }]);
      assert.equal(scanTarArchive(archive, home), "tar_credentials");
    }
    const named = packFiles([{ name: "node_modules/.npmrc", data: Buffer.from("x") }]);
    assert.equal(scanTarArchive(named, home), "tar_credentials");
  });
});
