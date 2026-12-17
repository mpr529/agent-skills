import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const root = path.resolve(import.meta.dirname, "../../..");
const FILES = ["README.md", "CONTRIBUTING.md", ".github/mary-pre-check/README.md"];
const DEFERRED = "Deferred: changes Mary's own gate, needs code-owner review";

function text(file) {
  return fs.readFileSync(path.join(root, file), "utf8");
}

describe("policy docs", () => {
  for (const file of FILES) {
    it(`${file} describes the blocking rule, the gate-file path, and the bypass`, () => {
      const body = text(file);
      assert.equal(body.includes(DEFERRED), true, file);
      assert.match(body, /only when every changed path is a gate file/, file);
      assert.match(body, /none of those paths is an honored `CODEOWNERS` file/, file);
      assert.match(body, /previous_filename/, file);
      assert.match(body, /pattern this check cannot evaluate/, file);
      assert.match(body, /a mixed pull request cannot skip Mary/, file);
      assert.match(body, /dismisses stale pull request approvals when new commits are pushed/, file);
      assert.match(body, /requires approval of the most recent reviewable push/, file);
      assert.match(body, /60 Mary calls per UTC day/, file);
      assert.match(body, /6 Mary calls per pull request per UTC day/, file);
      assert.match(body, /`merge-gate` accepts `success` and `skipped` for `Mary Infosec Review`/, file);
      assert.match(body, /`merge-gate` accepts a same-named check from `\.github\/workflows\/mary-pre-check\.yml` on `pull_request_target` for any head branch, and accepts a `push` check only when that run's branch is `master`/, file);
      assert.match(body, /PTAI-1939's format/, file);
      assert.equal(body.includes("newest completed"), false, file);
      assert.equal(body.includes("An earlier workflow run is a different check suite"), false, file);
      assert.match(body, /required code-owner review on `master`/, file);
      assert.match(body, /repository Admin role/, file);
      assert.match(body, /bypass mode `pull_request`/, file);
      assert.match(body, /merge-gate ruleset/, file);
      assert.match(body, /pull request timeline/, file);
      assert.match(body, /audit log/, file);
      assert.equal(/never neutral/i.test(body), false, file);
      assert.equal(body.includes("Dustin has not confirmed"), false, file);
      assert.equal(/CODEOWNERS` is advisory/.test(body), false, file);
      assert.equal(/no GitHub ruleset appears to enforce/.test(body), false, file);
    });
  }
});
