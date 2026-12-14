import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { DELIVERY_TIMEOUT_MS, REPO, SLUG, TEAM, TURN_POLL_MS, TURN_TIMEOUT_MS } from "./lib/config.mjs";
import { readCreateResult, readEventsResult } from "./lib/cli-shape.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const usedNonces = new Set();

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
    child.on("error", () => resolve({ exitCode: 1, stdout: "", stderr: "" }));
    child.on("close", (code) => {
      resolve({
        exitCode: code ?? 1,
        stdout: Buffer.concat(stdout).toString("utf8"),
        stderr: Buffer.concat(stderr).toString("utf8"),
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
  if (!create.ok) return { ok: false, reason: create.reason };
  if (options.sessionFile) fs.writeFileSync(options.sessionFile, `${create.sessionId}\n`, { mode: 0o600 });
  const clock = options.clock ?? { now: () => Date.now() };
  const deadline = clock.now() + (options.turnTimeoutMs ?? TURN_TIMEOUT_MS);
  const sleep = options.sleep ?? ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  let saw = null;
  for (;;) {
    const events = await runProcess(spawnImpl, eventsArgs(entry, create.sessionId), env);
    saw = readEventsResult(events.stdout, events.exitCode);
    if (saw.ok) break;
    if (saw.reason !== "no_final_message") return { ok: false, reason: saw.reason };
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
    pr: process.env.MARY_PR === "none" || process.env.MARY_PR === "" ? null : Number(process.env.MARY_PR),
    baseSha: process.env.MARY_BASE_SHA,
    headSha: process.env.MARY_HEAD_SHA,
    root: process.env.MARY_PACKAGE_ROOT || HERE,
  });
  if (!result.ok) {
    if (process.env.MARY_STATUS_FILE) fs.writeFileSync(process.env.MARY_STATUS_FILE, `${result.reason}\n`, { mode: 0o600 });
    process.stdout.write(`${result.reason}\n`);
    process.exitCode = 1;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    process.exitCode = 1;
  });
}
