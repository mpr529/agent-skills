import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { DELIVERY_TIMEOUT_MS, REPO, SLUG, TEAM, TURN_POLL_MS, TURN_TIMEOUT_MS } from "./lib/config.mjs";
import { DELIVERY_ID_RE, SESSION_ID_RE, readCliErrorCode, readCliErrorDetail, readCreateResult, readEventsResult } from "./lib/cli-shape.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const usedNonces = new Set();
const MAX_DETAIL_LENGTH = 300;
const MAX_PRE_SANITIZE_LENGTH = 2048;
const ANSI_ESCAPE = /\x1b\[[0-9;]*[A-Za-z]/g;
const URL_CREDENTIALS = /(\b[a-z][a-z0-9+.-]*:\/\/)([^/\s@:]+:[^/\s@]+)@/gi;
const BEARER_OR_BASIC = /\b(Bearer|Basic)\s+[^\s"',;]+/gi;

function truncateFailClosed(text) {
  if (text.length <= MAX_PRE_SANITIZE_LENGTH) return text;
  const cut = text.slice(0, MAX_PRE_SANITIZE_LENGTH);
  let end = cut.length;
  while (end > 0 && !/\s/.test(cut[end - 1])) end -= 1;
  return cut.slice(0, end).trimEnd();
}

function redactBareUrlCredentials(text) {
  let out = "";
  let pos = 0;
  let prevAt = -1;
  for (;;) {
    const at = text.indexOf("@", prevAt + 1);
    if (at === -1) {
      out += text.slice(pos);
      break;
    }
    const nextChar = text[at + 1] ?? "";
    if (!/[A-Za-z0-9.-]/.test(nextChar)) {
      prevAt = at;
      continue;
    }
    let start = at;
    while (start > prevAt + 1) {
      const ch = text[start - 1];
      if (/[\s/"']/.test(ch)) break;
      start -= 1;
    }
    const segment = text.slice(start, at);
    const colon = segment.indexOf(":");
    if (colon > 0 && colon < segment.length - 1) {
      const beforeColon = segment.slice(0, colon);
      const delim = Math.max(beforeColon.lastIndexOf("="), beforeColon.lastIndexOf("("));
      const userStart = delim === -1 ? 0 : delim + 1;
      if (userStart < colon) {
        const replaceStart = start + userStart;
        out += text.slice(pos, replaceStart);
        out += "[REDACTED]@";
        pos = at + 1;
      }
    }
    prevAt = at;
  }
  return out;
}
const KEY_VALUE_TOKEN = /(?<![A-Za-z0-9_.-])([A-Za-z0-9_.-]+)(["']?\s*(?:=|:(?!\/\/))\s*)("[^"\r\n]*"?|'[^'\r\n]*'?|[^\s,;}"'&#]+)/g;
const SECRET_KEY_RE = /(?:token|secret|password|passwd|api[_-]?key|apikey|auth(?:orization)?|credential|cookie|private[_-]?key|signature|jwt)|(?:^|[.-])(?:key|sig|code)$/i;

function redactKeyValueSecrets(text) {
  let out = "";
  let pos = 0;
  KEY_VALUE_TOKEN.lastIndex = 0;
  for (;;) {
    const match = KEY_VALUE_TOKEN.exec(text);
    if (!match) {
      out += text.slice(pos);
      break;
    }
    const [full, key, sep] = match;
    if (!SECRET_KEY_RE.test(key)) {
      const nextPos = match.index + key.length + sep.length;
      out += text.slice(pos, nextPos);
      pos = nextPos;
      KEY_VALUE_TOKEN.lastIndex = nextPos;
      continue;
    }
    out += text.slice(pos, match.index);
    out += `${key}${sep.trimEnd()}[REDACTED]`;
    pos = match.index + full.length;
  }
  return out;
}
const JWT_TOKEN = /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/g;
const PREFIXED_TOKEN = /\b(?:ghp|gho|ghu|ghs|ghr|github_pat|xox[abp]|sk|pk|rk|cur|AKIA|ASIA|AKCp)[_-]?[A-Za-z0-9_-]{16,}\b/g;
const LONG_TOKEN_CANDIDATE = /(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/_-]{24,}={0,2}(?![A-Za-z0-9+/=_-])/g;

function firstNonEmptyLine(text) {
  const raw = String(text ?? "");
  let start = 0;
  while (start < raw.length) {
    let end = raw.indexOf("\n", start);
    if (end === -1) end = raw.length;
    const line = raw.slice(start, end).trim();
    if (line !== "") return truncateFailClosed(line);
    start = end + 1;
  }
  return "";
}

function isTokenFragment(value) {
  if (value.length < 8) return false;
  const hasDigit = /[0-9]/.test(value);
  const hasUpper = /[A-Z]/.test(value);
  const hasLower = /[a-z]/.test(value);
  return hasDigit || (hasUpper && hasLower);
}

function secretFragments(secret) {
  const out = new Set();
  if (typeof secret !== "string" || secret.length === 0) return [];
  out.add(secret);
  if (secret.length >= 12) {
    const half = Math.min(12, Math.floor(secret.length / 2));
    for (const len of [half, 8]) {
      if (len >= 8 && len < secret.length) {
        const prefix = secret.slice(0, len);
        const suffix = secret.slice(-len);
        if (isTokenFragment(prefix)) out.add(prefix);
        if (isTokenFragment(suffix)) out.add(suffix);
      }
    }
    for (const part of secret.split(/[_.:-]+/)) {
      if (isTokenFragment(part)) out.add(part);
    }
  }
  return [...out].sort((a, b) => b.length - a.length);
}

function redactLongToken(match) {
  const body = match.startsWith("/") ? match.slice(1) : match;
  if (/^[0-9a-fA-F]{24,}$/.test(body)) return "[REDACTED]";
  if (body.includes("/")) {
    const hasUpper = /[A-Z]/.test(body);
    const hasLower = /[a-z]/.test(body);
    const hasDigit = /[0-9]/.test(body);
    const hasBase64Punct = /[+=]/.test(body);
    if ((hasUpper && hasLower && hasDigit) || (hasBase64Punct && (hasUpper || hasDigit))) {
      return "[REDACTED]";
    }
    return match;
  }
  const hasLetter = /[A-Za-z]/.test(body);
  const hasDigit = /[0-9]/.test(body);
  const hasUpper = /[A-Z]/.test(body);
  const hasLower = /[a-z]/.test(body);
  if ((hasLetter && hasDigit) || (hasUpper && hasLower && body.length >= 28) || body.endsWith("=")) {
    return "[REDACTED]";
  }
  return match;
}

function sanitizeText(value, secrets) {
  let out = truncateFailClosed(String(value ?? ""));
  out = out
    .replace(ANSI_ESCAPE, "")
    .replace(/[\r\n\t]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  for (const secret of secrets) {
    for (const fragment of secretFragments(secret)) {
      out = out.replaceAll(fragment, "[REDACTED]");
    }
  }
  if (out.includes("@")) {
    out = out.replace(URL_CREDENTIALS, "$1[REDACTED]@");
    out = redactBareUrlCredentials(out);
  }
  out = out.replace(BEARER_OR_BASIC, "$1 [REDACTED]");
  out = redactKeyValueSecrets(out);
  out = out.replace(JWT_TOKEN, "[REDACTED]");
  out = out.replace(PREFIXED_TOKEN, "[REDACTED]");
  out = out.replace(LONG_TOKEN_CANDIDATE, redactLongToken);
  out = out.replaceAll("::", ":\u200b:");
  return out;
}

// A delivery id is printed whole so it can be looked up on the agent platform,
// so the long-token rules that would redact it are not applied. It is dropped
// unless it is a plain id that holds no fragment of a key.
function apiKeySecrets(apiKey) {
  const secrets = [];
  if (typeof apiKey === "string" && apiKey.length > 0) secrets.push(apiKey);
  const envKey = process.env.CURSOR_API_KEY;
  if (typeof envKey === "string" && envKey.length > 0 && envKey !== apiKey) secrets.push(envKey);
  return secrets;
}

function holdsSecretFragment(value, secrets) {
  for (const secret of secrets) {
    if (secretFragments(secret).some((fragment) => value.includes(fragment))) return true;
  }
  return false;
}

function safeDeliveryId(value, secrets) {
  if (typeof value !== "string" || !DELIVERY_ID_RE.test(value)) return "";
  if (holdsSecretFragment(value, secrets)) return "";
  return value;
}

// Same fragment rule as a delivery id. Validate prints this file after the
// nonce check; session get still uses the in-memory id when the file is skipped.
function safeSessionId(value, secrets) {
  if (typeof value !== "string" || !SESSION_ID_RE.test(value)) return "";
  if (holdsSecretFragment(value, secrets)) return "";
  return value;
}

function writePrivateLine(file, value) {
  if (!file || value === "") return;
  fs.writeFileSync(file, `${value}\n`, { mode: 0o600 });
}

export function sanitizeCliDetail({ call, exitCode, errorCode = "", deliveryId = "", message = "", stderr = "", apiKey = "" }) {
  const secrets = apiKeySecrets(apiKey);

  const label = call === "session get poll" ? "session get poll" : "session create";
  const codeText = sanitizeText(errorCode, secrets);
  const deliveryText = safeDeliveryId(deliveryId, secrets);
  const messageText = sanitizeText(firstNonEmptyLine(message), secrets);
  const stderrLine = sanitizeText(firstNonEmptyLine(stderr), secrets);
  const parts = [`call=${label}`, `exit=${exitCode}`];
  if (codeText !== "") parts.push(`error_code=${codeText}`);
  if (deliveryText !== "") parts.push(`delivery=${deliveryText}`);
  if (messageText !== "") parts.push(`message=${messageText}`);
  if (stderrLine !== "") parts.push(`stderr=${stderrLine}`);
  const line = `detail: ${parts.join(" ")}`;
  if (line.length > MAX_DETAIL_LENGTH) {
    return `${line.slice(0, MAX_DETAIL_LENGTH - 3)}...`;
  }
  return line;
}

export function generateNonce() {
  return randomBytes(32).toString("hex");
}

export function claimNonce(nonce, file) {
  if (!/^[0-9a-f]{64}$/.test(nonce) || usedNonces.has(nonce)) return false;
  if (file && fs.existsSync(file)) {
    const previous = fs.readFileSync(file, "utf8").trim().split("\n")[0];
    if (previous === nonce) return false;
  }
  usedNonces.add(nonce);
  if (file) fs.writeFileSync(file, `${nonce}\n`, { mode: 0o600 });
  return true;
}

export function resolveAgentSdkEntry(root) {
  const pkgPath = path.join(root, "node_modules", "@grok", "agent-sdk", "package.json");
  const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf8"));
  const command = pkg["bin"];
  const relative = typeof command === "string" ? command : command?.["agent-sdk"];
  if (typeof relative !== "string" || path.isAbsolute(relative) || relative.split(/[\\/]/).includes("..")) {
    throw new Error("agent-sdk bin field is not a relative entry file");
  }
  return path.resolve(path.dirname(pkgPath), relative);
}

export function gateMessage({ nonce, repo, pr, baseSha, headSha }) {
  const prText = pr === null || pr === undefined || pr === "" ? "none" : String(pr);
  return [
    "Gate review:",
    `nonce: ${nonce}`,
    `repo: ${repo}`,
    `pr: ${prText}`,
    `base_sha: ${baseSha}`,
    `head_sha: ${headSha}`,
    "",
  ].join("\n");
}

export function createArgs(entry, messageFile) {
  return [
    entry,
    "session",
    "create",
    "--prod",
    "--slug",
    SLUG,
    "--team",
    TEAM,
    "--messages-file",
    messageFile,
    "--wait",
    "--timeout-ms",
    String(DELIVERY_TIMEOUT_MS),
    "--json",
  ];
}

export function eventsArgs(entry, sessionId) {
  return [entry, "session", "get", sessionId, "--prod", "--slug", SLUG, "--team", TEAM, "--view", "events"];
}

function runProcess(spawnImpl, args, env) {
  return new Promise((resolve) => {
    const child = spawnImpl(process.execPath, args, {
      env,
      stdio: ["ignore", "pipe", "pipe"],
    });
    const stdout = [];
    const stderr = [];
    child.stdout?.on("data", (chunk) => stdout.push(chunk));
    child.stderr?.on("data", (chunk) => stderr.push(chunk));
    child.on("error", (err) => resolve({
      exitCode: 1,
      stdout: "",
      stderr: typeof err?.message === "string" ? err.message : "",
      errorCode: typeof err?.code === "string" ? err.code : "",
    }));
    child.on("close", (code) => {
      resolve({
        exitCode: code ?? 1,
        stdout: Buffer.concat(stdout).toString("utf8"),
        stderr: Buffer.concat(stderr).toString("utf8"),
        errorCode: "",
      });
    });
  });
}

export async function askMary(options) {
  const key = options.apiKey ?? "";
  if (key === "") return { ok: false, reason: "missing_key" };
  const nonce = options.nonce ?? generateNonce();
  if (!claimNonce(nonce, options.nonceFile)) return { ok: false, reason: "nonce_reused" };
  const message = gateMessage({
    nonce,
    repo: options.repo ?? REPO,
    pr: options.pr ?? null,
    baseSha: options.baseSha,
    headSha: options.headSha,
  });
  const messageFile = options.messageFile;
  fs.writeFileSync(messageFile, JSON.stringify([message]), { mode: 0o600 });
  const entry = options.entry ?? resolveAgentSdkEntry(options.root ?? HERE);
  const spawnImpl = options.spawnImpl ?? spawn;
  const env = { ...process.env, CURSOR_API_KEY: key };
  delete env.NODE_OPTIONS;
  const created = await runProcess(spawnImpl, createArgs(entry, messageFile), env);
  fs.rmSync(messageFile, { force: true });
  const create = readCreateResult(created.stdout, created.exitCode);
  const secrets = apiKeySecrets(key);
  const cliError = readCliErrorDetail(created.stdout);
  if (!create.ok) {
    writePrivateLine(options.deliveryFile, safeDeliveryId(create.deliveryId || cliError.deliveryId, secrets));
    return {
      ok: false,
      reason: create.reason,
      detail: sanitizeCliDetail({
        call: "session create",
        exitCode: created.exitCode,
        errorCode: readCliErrorCode(created.stdout) || created.errorCode,
        message: cliError.message,
        deliveryId: cliError.deliveryId,
        stderr: created.stderr,
        apiKey: key,
      }),
    };
  }
  writePrivateLine(options.deliveryFile, safeDeliveryId(create.deliveryId, secrets));
  writePrivateLine(options.sessionFile, safeSessionId(create.sessionId, secrets));
  const clock = options.clock ?? { now: () => Date.now() };
  const deadline = clock.now() + (options.turnTimeoutMs ?? TURN_TIMEOUT_MS);
  const sleep = options.sleep ?? ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  let saw = null;
  for (;;) {
    const events = await runProcess(spawnImpl, eventsArgs(entry, create.sessionId), env);
    saw = readEventsResult(events.stdout, events.exitCode);
    if (saw.ok) break;
    if (saw.reason !== "no_final_message") {
      return {
        ok: false,
        reason: saw.reason,
        detail: sanitizeCliDetail({
          call: "session get poll",
          exitCode: events.exitCode,
          errorCode: readCliErrorCode(events.stdout) || events.errorCode,
          message: readCliErrorDetail(events.stdout).message,
          stderr: events.stderr,
          apiKey: key,
        }),
      };
    }
    if (clock.now() >= deadline) return { ok: false, reason: "timeout" };
    await sleep(options.pollMs ?? TURN_POLL_MS);
  }
  fs.writeFileSync(options.replyFile, saw.message, { mode: 0o600 });
  return { ok: true, reason: "ready", sessionId: create.sessionId };
}

async function main() {
  const result = await askMary({
    apiKey: process.env.CURSOR_API_KEY ?? "",
    nonceFile: process.env.MARY_NONCE_FILE,
    messageFile: process.env.MARY_MESSAGE_FILE,
    replyFile: process.env.MARY_REPLY_FILE,
    sessionFile: process.env.MARY_SESSION_FILE,
    deliveryFile: process.env.MARY_DELIVERY_FILE,
    pr: process.env.MARY_PR === "none" || process.env.MARY_PR === "" ? null : Number(process.env.MARY_PR),
    baseSha: process.env.MARY_BASE_SHA,
    headSha: process.env.MARY_HEAD_SHA,
    root: process.env.MARY_PACKAGE_ROOT || HERE,
  });
  if (!result.ok) {
    if (process.env.MARY_STATUS_FILE) fs.writeFileSync(process.env.MARY_STATUS_FILE, `${result.reason}\n`, { mode: 0o600 });
    process.stdout.write(`${result.reason}\n`);
    if (result.detail) process.stdout.write(`${result.detail}\n`);
    process.exitCode = 1;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    process.exitCode = 1;
  });
}
