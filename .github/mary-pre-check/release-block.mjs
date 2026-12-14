import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { escapeAnnotation } from "./escape.mjs";
import { readMode, selectTrustedRun, verdictAllowsRelease } from "./lib/release-rules.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SHA_RE = /^[0-9a-f]{40}$/;

export async function evaluateRelease({ sha, runs, readVerdict, mode }) {
  if (!SHA_RE.test(sha)) return { ok: false, reason: "invalid_sha" };
  const run = selectTrustedRun(runs, sha);
  if (!run) return { ok: false, reason: "no_trusted_run" };
  let verdict;
  try {
    verdict = await readVerdict(run);
  } catch {
    return { ok: false, reason: "missing_artifact" };
  }
  if (!verdict) return { ok: false, reason: "missing_artifact" };
  if (!verdictAllowsRelease(verdict, sha)) return { ok: false, reason: "verdict_not_pass" };
  return { ok: true, reason: "pass" };
}

export function releaseExit({ ok, mode }) {
  if (ok) return { exitCode: 0, warn: false };
  if (mode === "shadow") return { exitCode: 0, warn: true };
  return { exitCode: 1, warn: false };
}

export function failureExit(mode) {
  return releaseExit({ ok: false, mode });
}

async function main() {
  const sha = process.env.TAGGED_SHA ?? "";
  const workflowText = fs.readFileSync(path.join(HERE, "../workflows/mary-pre-check.yml"), "utf8");
  const mode = readMode(workflowText);
  const effective = mode === "shadow" || mode === "enforce" ? mode : "enforce";
  const { githubFetch } = await import("./lib/github.mjs");
  const github = githubFetch({
    token: process.env.GITHUB_TOKEN ?? "",
    repo: "Workiva/agent-skills",
  });
  const listed = await github.listPushRuns(sha);
  const result = await evaluateRelease({
    sha,
    runs: listed.runs,
    mode: effective,
    readVerdict: async (run) => {
      const artifacts = await github.listArtifacts(run.id);
      const artifact = (artifacts.artifacts ?? []).find((item) => item.name === "mary-pre-check-verdict");
      if (!artifact) return null;
      const zip = await github.downloadArtifact(artifact.id);
      const { readZipNamed } = await import("./lib/zip.mjs");
      const entry = readZipNamed(zip, "verdict.json");
      if (!entry) return null;
      return JSON.parse(entry.toString("utf8"));
    },
  });
  const decision = releaseExit({ ok: result.ok, mode: effective });
  if (decision.warn) {
    process.stdout.write(`::warning::Mary pre-check release block would fail (${escapeAnnotation(result.reason, 64)}) for ${escapeAnnotation(sha, 64)}\n`);
  }
  if (!result.ok && !decision.warn) {
    process.stderr.write(`${escapeAnnotation(result.reason, 64)}\n`);
  }
  process.exitCode = decision.exitCode;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(() => {
    let mode = "enforce";
    try {
      const read = readMode(fs.readFileSync(path.join(HERE, "../workflows/mary-pre-check.yml"), "utf8"));
      mode = read === "shadow" ? "shadow" : "enforce";
    } catch {
      mode = "enforce";
    }
    const decision = failureExit(mode);
    if (decision.warn) {
      process.stdout.write("::warning::Mary pre-check release block would fail (api_error)\n");
    }
    process.exitCode = decision.exitCode;
  });
}
