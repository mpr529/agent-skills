import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { planReport, summaryText } from "../lib/report-plan.mjs";
import { describeReason, REASON_TEXT } from "../lib/reason-text.mjs";

const ROOT = path.resolve(import.meta.dirname, "..");

function sourceFiles(dir) {
  const found = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "test" || entry.name === "vendor" || entry.name === "node_modules") continue;
      found.push(...sourceFiles(full));
    } else if (entry.name.endsWith(".mjs") && entry.name !== "reason-text.mjs") {
      found.push(full);
    }
  }
  return found;
}

function reasonCodes(source) {
  const codes = new Set();
  const re = /(?:\bfail\(\s*|\breturn\s+|(?:reason|error):\s*|\|\|\s*)"([a-z][a-z0-9_]*)"/g;
  for (const match of source.matchAll(re)) codes.add(match[1]);
  return codes;
}

describe("reason descriptions", () => {
  it("puts a reviewer sentence under the reason code", () => {
    const plan = planReport({ mode: "shadow", reason: "tripwire", outcome: "fail" });
    const summary = summaryText({ plan });
    assert.match(summary, /SHADOW: would FAIL \(tripwire\)\nReason: tripwire\nThe diff, title, body/);
    assert.match(summary, /Mary was not called\./);
    assert.match(summary, /Automated pre-check, not a security review\./);
  });

  it("describes a pass and a high verdict", () => {
    const pass = summaryText({ plan: planReport({ mode: "shadow", reason: "pass", outcome: "pass" }) });
    assert.match(pass, /Reason: pass\nMary returned a verdict/);
    const high = summaryText({ plan: planReport({ mode: "enforce", reason: "severity_high", outcome: "fail" }) });
    assert.match(high, /Reason: severity_high\nMary reported a high finding/);
  });

  it("still describes a reason that has no entry", () => {
    const plan = planReport({ mode: "shadow", reason: "brand_new", outcome: "fail" });
    assert.match(summaryText({ plan }), /Reason: brand_new\nNo description is defined for this reason/);
    assert.match(describeReason("brand_new"), /failed closed/);
  });

  it("keeps every description on one plain line", () => {
    for (const [reason, text] of Object.entries(REASON_TEXT)) {
      assert.equal(text.includes("\n"), false, reason);
      assert.equal(text.includes("::"), false, reason);
      assert.equal(text.includes("<"), false, reason);
      assert.equal(text.includes(">"), false, reason);
      assert.ok(text.endsWith("."), reason);
      assert.equal(describeReason(reason), text);
    }
  });

  it("has a description for every reason the gate can report", () => {
    const ternary = ["pass", "severity_critical", "severity_high", "ready", "ready_gate_files", "unknown_mode"];
    const missing = [];
    for (const code of ternary) {
      if (!REASON_TEXT[code]) missing.push(`ternary:${code}`);
    }
    for (const file of sourceFiles(ROOT)) {
      if (file.endsWith(`${path.sep}credential-scan.mjs`) || file.endsWith(`${path.sep}release-block.mjs`)) continue;
      const source = fs.readFileSync(file, "utf8");
      for (const code of reasonCodes(source)) {
        if (!REASON_TEXT[code]) missing.push(`${path.relative(ROOT, file)}:${code}`);
      }
    }
    assert.deepEqual(missing, []);
  });
});
