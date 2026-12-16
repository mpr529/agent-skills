import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const root = path.resolve(import.meta.dirname, "../../..");
const contributing = fs.readFileSync(path.join(root, "CONTRIBUTING.md"), "utf8");
const readme = fs.readFileSync(path.join(root, "README.md"), "utf8");
const example = fs.readFileSync(path.join(root, ".github/merge-gate/REQUIRED_CHECKS.example"), "utf8").trim();

describe("merge-gate docs", () => {
  it("documents the variable, the example file, the repository admin steps, and the bypass", () => {
    assert.ok(contributing.includes("REQUIRED_CHECKS"));
    assert.ok(contributing.includes(".github/merge-gate/REQUIRED_CHECKS.example"));
    assert.ok(contributing.includes("repository admin"));
    assert.ok(contributing.includes("bypass"));
    assert.ok(contributing.includes(example));
    assert.ok(contributing.includes('{"checks": ["Mary Infosec Review"], "allow": ["neutral"]}'));
    assert.ok(contributing.includes("newline"));
    assert.ok(contributing.includes("pull_request_target"));
    assert.ok(contributing.includes("github.sha"));
    assert.ok(contributing.includes("audit log"));
    assert.ok(contributing.includes(".github/workflows/merge-gate.yml"));
    assert.ok(contributing.includes(".github/workflows/mary-pre-check.yml"));
    assert.ok(contributing.includes("refs/heads/master"));
    assert.ok(contributing.includes("repository ruleset"));
    assert.ok(contributing.includes("workflows rule"));
    assert.ok(contributing.includes("actions: read"));
    assert.ok(contributing.includes("GitHub App"));
    assert.ok(contributing.includes(".github/merge-gate/"));
    assert.equal(
      contributing.includes("Require the status check named `merge-gate` on `master`, and leave it the only repository-level required check."),
      false,
    );
    assert.equal(contributing.includes("organization ruleset"), false);
    assert.equal(contributing.includes("organization owner"), false);
  });

  it("points README at CONTRIBUTING and mentions merge-gate", () => {
    assert.match(readme, /CONTRIBUTING\.md#merge-gate/);
    assert.ok(readme.includes("merge-gate"));
    assert.ok(readme.includes("repository ruleset"));
    assert.ok(readme.includes(".github/workflows/merge-gate.yml"));
    assert.equal(readme.includes("status check named `merge-gate`"), false);
    assert.equal(readme.includes("organization ruleset"), false);
  });
});
