import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const BASE = "a".repeat(40);
export const HEAD = "b".repeat(40);
export const NONCE = "c".repeat(64);
export const REPO = "Workiva/agent-skills";

export function goodVerdict(overrides = {}) {
  return {
    schema: "mary-gate/v1",
    nonce: NONCE,
    repo: REPO,
    pr: 7,
    base_sha: BASE,
    head_sha: HEAD,
    status: "complete",
    status_reason: null,
    max_severity: "low",
    findings: [{ id: "F1", severity: "low", title: "A note" }],
    ...overrides,
  };
}

export function gateText(verdict, options = {}) {
  const header = options.prose ?? "**Verdict: OK.**\n\nActions: none\n";
  const evidence = options.evidence ?? "<details><summary>Evidence</summary>\nok\n</details>";
  const before = options.before ?? "";
  const open = options.open ?? "```json";
  const close = options.close ?? "```";
  const gap = options.gap ? "\n" : "";
  const marker = options.marker === null
    ? ""
    : `\n<!-- mary-max-severity: ${options.marker ?? verdict.max_severity} -->`;
  const fenced = `${open}\n${typeof verdict === "string" ? verdict : JSON.stringify(verdict)}\n${close}`;
  return `${header}\n${before}${evidence}\n${fenced}${gap}${marker}\n`;
}

export function expected(overrides = {}) {
  return { nonce: NONCE, repo: REPO, pr: 7, baseSha: BASE, headSha: HEAD, ...overrides };
}

export function tempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "mary-"));
}
