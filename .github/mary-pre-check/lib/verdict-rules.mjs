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

function parseJsonStrict(text) {
  const source = String(text);
  let index = 0;
  const failParse = (code) => {
    const error = new Error(code);
    error.code = code;
    throw error;
  };
  const skip = () => {
    while (index < source.length && /\s/.test(source[index])) index += 1;
  };
  const parseString = () => {
    if (source[index] !== "\"") failParse("malformed_json");
    index += 1;
    let out = "";
    while (index < source.length) {
      const char = source[index];
      if (char === "\"") {
        index += 1;
        return out;
      }
      if (char === "\\") {
        const next = source[index + 1];
        const simple = { "\"": "\"", "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t" };
        if (Object.hasOwn(simple, next)) {
          out += simple[next];
          index += 2;
          continue;
        }
        if (next === "u") {
          const hex = source.slice(index + 2, index + 6);
          if (!/^[0-9a-fA-F]{4}$/.test(hex)) failParse("malformed_json");
          out += String.fromCharCode(Number.parseInt(hex, 16));
          index += 6;
          continue;
        }
        failParse("malformed_json");
      }
      if (char < " ") failParse("malformed_json");
      out += char;
      index += 1;
    }
    failParse("malformed_json");
  };
  const parseValue = () => {
    skip();
    const char = source[index];
    if (char === "{") return parseObject();
    if (char === "[") return parseArray();
    if (char === "\"") return parseString();
    if (source.startsWith("true", index)) {
      index += 4;
      return true;
    }
    if (source.startsWith("false", index)) {
      index += 5;
      return false;
    }
    if (source.startsWith("null", index)) {
      index += 4;
      return null;
    }
    const match = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(source.slice(index));
    if (!match) failParse("malformed_json");
    index += match[0].length;
    return Number(match[0]);
  };
  const parseArray = () => {
    index += 1;
    const values = [];
    skip();
    if (source[index] === "]") {
      index += 1;
      return values;
    }
    while (index < source.length) {
      values.push(parseValue());
      skip();
      if (source[index] === ",") {
        index += 1;
        continue;
      }
      if (source[index] === "]") {
        index += 1;
        return values;
      }
      failParse("malformed_json");
    }
    failParse("malformed_json");
  };
  const parseObject = () => {
    index += 1;
    const obj = Object.create(null);
    const seen = new Set();
    skip();
    if (source[index] === "}") {
      index += 1;
      return obj;
    }
    while (index < source.length) {
      skip();
      const key = parseString();
      if (seen.has(key)) failParse("duplicate_key");
      seen.add(key);
      skip();
      if (source[index] !== ":") failParse("malformed_json");
      index += 1;
      obj[key] = parseValue();
      skip();
      if (source[index] === ",") {
        index += 1;
        continue;
      }
      if (source[index] === "}") {
        index += 1;
        return obj;
      }
      failParse("malformed_json");
    }
    failParse("malformed_json");
  };
  const value = parseValue();
  skip();
  if (index !== source.length) failParse("malformed_json");
  return value;
}

function schemaObject(content) {
  let parsed;
  try {
    parsed = parseJsonStrict(content);
  } catch (error) {
    if (error.code === "duplicate_key") return { error: "duplicate_key" };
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

function fail(reason, nonceMatched = false) {
  return { ok: false, reason, verdict: null, withhold: reason === "secret_pattern", nonceMatched };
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
    if (last?.error === "duplicate_key") return fail("duplicate_key");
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
  const reject = (reason) => fail(reason, true);
  if (obj.repo !== expected.repo) return reject("repo_mismatch");
  if (obj.pr !== expected.pr) return reject("pr_mismatch");
  if (typeof obj.base_sha !== "string" || !SHA_RE.test(obj.base_sha)) return reject("sha_format");
  if (obj.base_sha !== expected.baseSha) return reject("base_sha_mismatch");
  if (typeof obj.head_sha !== "string" || !SHA_RE.test(obj.head_sha)) return reject("sha_format");
  if (obj.head_sha !== expected.headSha) return reject("head_sha_mismatch");

  const statusOk = obj.status === "complete" || obj.status === "blocked" || obj.status === "partial";
  if (!statusOk) return reject("invalid_status");
  if (obj.status === "complete") {
    if (obj.status_reason !== null) return reject("status_reason_not_null");
  } else if (typeof obj.status_reason !== "string") {
    return reject("invalid_status");
  } else if (/[\r\n]/.test(obj.status_reason)) {
    return reject("status_reason_multiline");
  } else if (obj.status_reason.length > 200) {
    return reject("status_reason_too_long");
  } else if (obj.status_reason.trim() === "") {
    return reject("invalid_status");
  }

  if (typeof obj.max_severity !== "string" || !SEVERITIES.includes(obj.max_severity)) {
    return reject("invalid_severity");
  }
  if (obj.max_severity !== markerValue) return reject("marker_mismatch");
  if (!Array.isArray(obj.findings)) return reject("invalid_status");
  if (obj.findings.length > 20) return reject("too_many_findings");

  let highest = "none";
  for (const finding of obj.findings) {
    if (typeof finding !== "object" || finding === null || Array.isArray(finding)) return reject("json_not_object");
    for (const key of Object.keys(finding)) {
      if (!FINDING_KEYS.includes(key)) return reject("extra_finding_key");
    }
    if (typeof finding.id !== "string" || finding.id.trim() === "") return reject("empty_id");
    if (!FINDING_SEVERITIES.includes(finding.severity)) return reject("invalid_severity");
    if (typeof finding.title !== "string" || finding.title.trim() === "") return reject("title_too_long");
    if (/[\r\n]/.test(finding.title)) return reject("title_multiline");
    if (finding.title.length > 120) return reject("title_too_long");
    if (rank(finding.severity) > rank(highest)) highest = finding.severity;
  }
  if (obj.max_severity !== highest) return reject("findings_mismatch");
  if (findSecret(gate.block.content)) return reject("secret_pattern");
  if (obj.status === "blocked") return reject("status_blocked");
  if (obj.status === "partial") return reject("status_partial");
  if (proseIsStricter(text, obj.max_severity)) return reject("prose_stricter_than_json");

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
    nonceMatched: true,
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
