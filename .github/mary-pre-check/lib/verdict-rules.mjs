import {
  FINDING_KEYS,
  FINDING_SEVERITIES,
  PASS_SEVERITIES,
  SEVERITIES,
  TOP_KEYS,
} from "./config.mjs";
import { proseIsStricter } from "./prose.mjs";
import { findSecret } from "./secrets.mjs";

const SHA_RE = /^[0-9a-f]{40}$/;
const MARKER_RE = /^<!--\s*mary-max-severity:\s*([a-z]+)\s*-->$/i;
const MARKER_GLOBAL = /<!--\s*mary-max-severity:\s*[a-z]+\s*-->/gi;

function isClosingFence(line, fenceChar, fenceLen) {
  const trimmed = line.trim();
  if (trimmed.length < fenceLen) return false;
  return [...trimmed].every((char) => char === fenceChar);
}

function extractFencedBlocks(reply) {
  const lines = reply.split("\n");
  const blocks = [];
  let inFence = false;
  let fenceChar = "";
  let fenceLen = 0;
  let openLine = "";
  let buf = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? "";
    if (!inFence) {
      const open = /^\s*(`{3,}|~{3,})([^\r\n]*)$/.exec(line);
      if (open) {
        inFence = true;
        fenceChar = open[1][0] ?? "`";
        fenceLen = open[1].length;
        openLine = line.trim();
        buf = [];
      }
    } else if (isClosingFence(line, fenceChar, fenceLen)) {
      blocks.push({
        content: buf.join("\n"),
        endLineIndex: i,
        openLine,
        closeLine: line.trim(),
      });
      inFence = false;
    } else {
      buf.push(line);
    }
  }
  return blocks;
}

function schemaObject(content) {
  let parsed;
  try {
    parsed = JSON.parse(content);
  } catch {
    return { error: "malformed_json" };
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    return { error: "json_not_object", parsed };
  }
  if (typeof parsed.schema !== "string") return { parsed: null };
  return { parsed };
}

function rank(severity) {
  return SEVERITIES.indexOf(severity);
}

function fail(reason) {
  return { ok: false, reason, verdict: null, withhold: reason === "secret_pattern" };
}

export function evaluateReply(reply, expected) {
  const text = String(reply ?? "");
  const trimmed = text.trimEnd();
  const lines = trimmed.split("\n");
  const blocks = extractFencedBlocks(trimmed);
  if (blocks.length === 0) return fail("missing_json");

  const classified = blocks.map((block) => ({ block, ...schemaObject(block.content) }));
  const schemaBlocks = classified.filter((item) => item.parsed && typeof item.parsed.schema === "string");
  if (schemaBlocks.length === 0) {
    const last = classified[classified.length - 1];
    if (last?.error === "malformed_json") return fail("malformed_json");
    if (last?.error === "json_not_object") return fail("json_not_object");
    return fail("missing_json");
  }
  if (schemaBlocks.length !== 1) {
    const mary = schemaBlocks.filter((item) => String(item.parsed.schema).startsWith("mary-gate"));
    return fail(mary.length > 1 ? "planted_block" : "gate_block_count");
  }
  const gate = schemaBlocks[0];
  if (gate !== classified[classified.length - 1]) return fail("block_not_last");
  const otherMary = classified.some(
    (item) => item !== gate && item.parsed && String(item.parsed.schema).startsWith("mary-gate"),
  );
  if (otherMary) return fail("planted_block");
  if (gate.block.openLine !== "```json" || gate.block.closeLine !== "```") return fail("bad_fence");

  const markerHits = text.match(MARKER_GLOBAL) ?? [];
  if (markerHits.length === 0) return fail("missing_marker");
  if (markerHits.length !== 1) return fail("duplicate_marker");
  const lastNonEmpty = [...lines].reverse().find((line) => line.trim() !== "") ?? "";
  const markerMatch = MARKER_RE.exec(lastNonEmpty.trim());
  if (!markerMatch) return fail("missing_marker");
  const markerValue = markerMatch[1].toLowerCase();
  if (!SEVERITIES.includes(markerValue)) return fail("invalid_severity");
  const between = lines.slice(gate.block.endLineIndex + 1, lines.length - 1);
  if (between.length !== 0) return fail("marker_gap");

  const obj = gate.parsed;
  for (const key of Object.keys(obj)) {
    if (!TOP_KEYS.includes(key)) return fail("extra_key");
  }
  if (obj.schema !== "mary-gate/v1") return fail("unknown_schema");
  if (obj.nonce !== expected.nonce) return fail("nonce_mismatch");
  if (obj.repo !== expected.repo) return fail("repo_mismatch");
  if (obj.pr !== expected.pr) return fail("pr_mismatch");
  if (typeof obj.base_sha !== "string" || !SHA_RE.test(obj.base_sha)) return fail("sha_format");
  if (obj.base_sha !== expected.baseSha) return fail("base_sha_mismatch");
  if (typeof obj.head_sha !== "string" || !SHA_RE.test(obj.head_sha)) return fail("sha_format");
  if (obj.head_sha !== expected.headSha) return fail("head_sha_mismatch");

  const statusOk = obj.status === "complete" || obj.status === "blocked" || obj.status === "partial";
  if (!statusOk) return fail("invalid_status");
  if (obj.status === "complete") {
    if (obj.status_reason !== null) return fail("status_reason_not_null");
  } else if (typeof obj.status_reason !== "string") {
    return fail("invalid_status");
  } else if (/[\r\n]/.test(obj.status_reason)) {
    return fail("status_reason_multiline");
  } else if (obj.status_reason.length > 200) {
    return fail("status_reason_too_long");
  } else if (obj.status_reason.trim() === "") {
    return fail("invalid_status");
  }

  if (typeof obj.max_severity !== "string" || !SEVERITIES.includes(obj.max_severity)) {
    return fail("invalid_severity");
  }
  if (obj.max_severity !== markerValue) return fail("marker_mismatch");
  if (!Array.isArray(obj.findings)) return fail("invalid_status");

  let highest = "none";
  for (const finding of obj.findings) {
    if (typeof finding !== "object" || finding === null || Array.isArray(finding)) return fail("json_not_object");
    for (const key of Object.keys(finding)) {
      if (!FINDING_KEYS.includes(key)) return fail("extra_finding_key");
    }
    if (typeof finding.id !== "string" || finding.id.trim() === "") return fail("empty_id");
    if (!FINDING_SEVERITIES.includes(finding.severity)) return fail("invalid_severity");
    if (typeof finding.title !== "string" || finding.title.trim() === "") return fail("title_too_long");
    if (/[\r\n]/.test(finding.title)) return fail("title_multiline");
    if (finding.title.length > 120) return fail("title_too_long");
    if (rank(finding.severity) > rank(highest)) highest = finding.severity;
  }
  if (obj.max_severity !== highest) return fail("findings_mismatch");
  if (findSecret(gate.block.content)) return fail("secret_pattern");
  if (obj.status === "blocked") return fail("status_blocked");
  if (obj.status === "partial") return fail("status_partial");
  if (proseIsStricter(text, obj.max_severity)) return fail("prose_stricter_than_json");

  const outcome = PASS_SEVERITIES.has(obj.max_severity) ? "pass" : "fail";
  const reason = outcome === "pass"
    ? "pass"
    : obj.max_severity === "critical"
      ? "severity_critical"
      : "severity_high";
  return {
    ok: outcome === "pass",
    reason,
    withhold: false,
    verdict: {
      schema: obj.schema,
      nonce: obj.nonce,
      repo: obj.repo,
      pr: obj.pr,
      base_sha: obj.base_sha,
      head_sha: obj.head_sha,
      status: obj.status,
      status_reason: obj.status_reason,
      max_severity: obj.max_severity,
      findings: obj.findings.map((finding) => ({
        id: finding.id,
        severity: finding.severity,
        title: finding.title,
      })),
    },
  };
}
