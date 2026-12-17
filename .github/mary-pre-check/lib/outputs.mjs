import fs from "node:fs";

import { COLLECT_OUTPUT_KEYS } from "./config.mjs";

const REASONS = new Set([
  "ready",
  "ready_gate_files",
  "draft",
  "fork_pr",
  "dependabot",
  "invalid_sha",
  "invalid_pr",
  "wrong_repo",
  "base_not_master",
  "push_missing_before",
  "push_zero_before",
  "push_forced",
  "push_non_ancestor",
  "gate_files",
  "invalid_path",
  "tripwire",
  "api_error",
  "incomplete_diff",
  "cap_reached",
  "cap_unreadable",
  "superseded",
  "unknown_mode",
  "missing_scripts",
  "dispatch_mismatch",
]);

export function isRejectionReason(value) {
  return REASONS.has(value) && value !== "ready" && value !== "ready_gate_files";
}

export function validateCollectOutputs(values) {
  const keys = Object.keys(values);
  for (const key of keys) {
    if (!COLLECT_OUTPUT_KEYS.includes(key)) {
      throw new Error(`refusing output ${key}`);
    }
  }
  for (const key of COLLECT_OUTPUT_KEYS) {
    if (!Object.hasOwn(values, key)) throw new Error(`missing output ${key}`);
    if (/[\r\n]/.test(String(values[key]))) throw new Error(`multiline output ${key}`);
  }
  if (values.call_mary !== "true" && values.call_mary !== "false") {
    throw new Error("call_mary must be true or false");
  }
  if (!REASONS.has(values.reason)) throw new Error(`reason is not an allow-listed code: ${values.reason}`);
  if (values.pr_number !== "" && !/^[0-9]+$/.test(values.pr_number)) {
    throw new Error("pr_number is not numeric");
  }
  for (const key of ["base_sha", "head_sha"]) {
    if (values[key] !== "" && !/^[0-9a-f]{40}$/.test(values[key])) {
      throw new Error(`${key} is not 40-hex`);
    }
  }
  if (typeof values.collect_notes !== "string" || values.collect_notes.length > 2048) {
    throw new Error("collect_notes must be a string up to 2048 chars");
  }
  return values;
}

export function writeCollectOutputs(values, file = process.env.GITHUB_OUTPUT) {
  const checked = validateCollectOutputs(values);
  if (!file) return checked;
  const lines = COLLECT_OUTPUT_KEYS.map((key) => `${key}=${checked[key]}`);
  fs.appendFileSync(file, `${lines.join("\n")}\n`);
  return checked;
}
