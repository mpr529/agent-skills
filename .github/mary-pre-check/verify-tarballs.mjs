import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { escapeAnnotation } from "./escape.mjs";
import { ARTIFACTORY_REGISTRY } from "./lib/config.mjs";
import { scanTarArchive } from "./lib/credential-scan.mjs";
import { matchesPlatform, parseLockfileIntegrities } from "./lib/lockfile.mjs";
import { extractTar } from "./lib/tar.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

function readNpmAuth(configPath) {
  const text = fs.readFileSync(configPath, "utf8");
  let registry = "";
  let auth = "";
  for (const line of text.split("\n")) {
    const trimmed = line.trim();
    if (trimmed === "" || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
    const eq = trimmed.indexOf("=");
    const key = trimmed.slice(0, eq).trim();
    const value = trimmed.slice(eq + 1).trim().replace(/^['"]|['"]$/g, "");
    if (key === "registry") registry = value;
    if (key.endsWith(":_auth")) auth = value;
  }
  return { registry, auth };
}

function tarballUrl(registry, name, version) {
  const base = registry.endsWith("/") ? registry : `${registry}/`;
  const file = name.startsWith("@") ? name.slice(name.indexOf("/") + 1) : name;
  return `${base}${name}/-/${file}-${version}.tgz`;
}

function sha512(buf) {
  return `sha512-${createHash("sha512").update(buf).digest("base64")}`;
}

export function packagesForThisPlatform(lockText) {
  return parseLockfileIntegrities(lockText).unique.filter((item) => matchesPlatform(item));
}

export function expectedIntegritySet(lockText) {
  return new Set(packagesForThisPlatform(lockText).map((item) => item.integrity));
}

export async function fetchTarballs({ lockText, registry, auth, dest, fetchImpl = globalThis.fetch }) {
  if (!registry.startsWith(ARTIFACTORY_REGISTRY.replace(/\/$/, "")) && registry.replace(/\/$/, "") !== ARTIFACTORY_REGISTRY.replace(/\/$/, "")) {
    const failure = new Error("registry is not the Artifactory npm-prod registry");
    failure.code = "registry";
    throw failure;
  }
  if (registry.includes("registry.npmjs.org")) {
    const failure = new Error("public npm registry is not allowed");
    failure.code = "registry";
    throw failure;
  }
  const unique = packagesForThisPlatform(lockText);
  fs.mkdirSync(dest, { recursive: true });
  const seen = new Set();
  let index = 0;
  for (const item of unique) {
    if (seen.has(item.integrity)) continue;
    seen.add(item.integrity);
    const url = tarballUrl(registry, item.name, item.version);
    const response = await fetchImpl(url, {
      headers: auth ? { Authorization: `Basic ${auth}` } : {},
    });
    if (!response.ok) {
      const failure = new Error(`tarball download failed (${response.status}) for ${item.name}@${item.version}`);
      failure.code = "install_error";
      throw failure;
    }
    const bytes = Buffer.from(await response.arrayBuffer());
    const integrity = sha512(bytes);
    if (integrity !== item.integrity) {
      const failure = new Error(`integrity mismatch for ${item.name}@${item.version}`);
      failure.code = "tree_mismatch";
      throw failure;
    }
    const file = path.join(dest, `${String(index).padStart(4, "0")}.tgz`);
    fs.writeFileSync(file, bytes);
    index += 1;
  }
  return { count: index };
}

export function checkTarballDir(dir, lockText) {
  const expected = expectedIntegritySet(lockText);
  const files = fs.readdirSync(dir).filter((name) => name.endsWith(".tgz")).sort();
  const found = new Set();
  for (const name of files) {
    const integrity = sha512(fs.readFileSync(path.join(dir, name)));
    if (!expected.has(integrity)) {
      const failure = new Error(`tarball is not in the lockfile: ${name}`);
      failure.code = "tree_mismatch";
      throw failure;
    }
    if (found.has(integrity)) {
      const failure = new Error(`duplicate tarball integrity: ${name}`);
      failure.code = "tree_mismatch";
      throw failure;
    }
    found.add(integrity);
  }
  for (const integrity of expected) {
    if (!found.has(integrity)) {
      const failure = new Error("a lockfile tarball is missing");
      failure.code = "tree_mismatch";
      throw failure;
    }
  }
  return { count: found.size };
}

const MAX_ENTRY_NAME_LENGTH = 200;

export function sanitizeEntryName(name) {
  return escapeAnnotation(name, MAX_ENTRY_NAME_LENGTH);
}

export function formatScanFinding(finding) {
  if (!finding) return "";
  if (finding.code === "tar_credentials") {
    return `tar_credentials rule=${escapeAnnotation(finding.rule, 64)} entry=${sanitizeEntryName(finding.entry)}`;
  }
  return escapeAnnotation(finding.code ?? "bad_tar", 64);
}

export function collectScanSecretContext(env = process.env) {
  const values = [];
  const seen = new Set();
  const add = (val) => {
    if (typeof val !== "string" || val === "") return;
    if (seen.has(val)) return;
    seen.add(val);
    values.push(val);
  };

  const user = env.ARTIFACTORY_PRO_USER ?? "";
  const pass = env.ARTIFACTORY_PRO_PASS ?? "";
  const hasArtifactoryPass = typeof pass === "string" && pass.trim().length > 0;
  let hasUserconfigAuth = false;

  add(user);
  add(pass);
  if (user && pass) add(`${user}:${pass}`);
  add(env.ACTIONS_ID_TOKEN_REQUEST_TOKEN ?? "");
  add(env.GITHUB_TOKEN ?? "");

  const npmUserconfig = env.NPM_CONFIG_USERCONFIG;
  for (const configPath of [npmUserconfig, env.PNPM_CONFIG_USERCONFIG]) {
    if (!configPath || !fs.existsSync(configPath)) continue;
    const isNpmUserconfig = configPath === npmUserconfig;
    let text;
    try {
      text = fs.readFileSync(configPath, "utf8");
    } catch {
      continue;
    }
    for (const line of text.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (trimmed === "" || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
      const eq = trimmed.indexOf("=");
      const key = trimmed.slice(0, eq).trim();
      const val = trimmed.slice(eq + 1).trim().replace(/^['"]|['"]$/g, "");
      if (!val || val.includes("${")) continue;
      if (key.endsWith(":_auth") || key === "_auth") {
        if (isNpmUserconfig) hasUserconfigAuth = true;
        add(val);
        try {
          const decoded = Buffer.from(val, "base64").toString("utf8");
          const colon = decoded.indexOf(":");
          if (colon !== -1) {
            const decodedPass = decoded.slice(colon + 1);
            if (decodedPass) add(decodedPass);
          }
        } catch {
          // Raw _auth value is still scanned.
        }
      } else if (key.endsWith(":_authToken") || key === "_authToken") {
        if (isNpmUserconfig) hasUserconfigAuth = true;
        add(val);
      } else if (key.endsWith(":_password") || key === "_password") {
        add(val);
      }
    }
  }
  return { values, hasArtifactoryPass, hasUserconfigAuth };
}

export function collectScanSecrets(env = process.env) {
  return collectScanSecretContext(env).values;
}

async function main() {
  const args = process.argv.slice(2);
  const lockFlag = args.indexOf("--lockfile");
  const lockPath = lockFlag === -1 ? path.join(HERE, "pnpm-lock.yaml") : args[lockFlag + 1];
  const outFlag = args.indexOf("--out");
  const dest = outFlag === -1 ? path.join(HERE, "tarballs") : args[outFlag + 1];
  const lockText = fs.readFileSync(lockPath, "utf8");
  if (args.includes("--check")) {
    const result = checkTarballDir(dest, lockText);
    process.stdout.write(`verified ${result.count} tarballs\n`);
    return;
  }
  const scanFlag = args.indexOf("--scan-tar");
  if (scanFlag !== -1) {
    const secretContext = collectScanSecretContext(process.env);
    const finding = scanTarArchive(fs.readFileSync(args[scanFlag + 1]), process.env.HOME ?? "", secretContext);
    if (finding) {
      process.stderr.write(`${formatScanFinding(finding)}\n`);
      process.exitCode = 1;
    }
    return;
  }
  const extractOnly = args.indexOf("--extract-only");
  if (extractOnly !== -1) {
    extractTar(fs.readFileSync(args[extractOnly + 1]), dest);
    process.stdout.write("extracted\n");
    return;
  }
  const extractFlag = args.indexOf("--extract");
  if (extractFlag !== -1) {
    const archive = args[extractFlag + 1];
    const trusted = process.env.TRUSTED_MANIFEST_DEST;
    const trustedLock = fs.readFileSync(path.join(trusted, "pnpm-lock.yaml"), "utf8");
    extractTar(fs.readFileSync(archive), dest);
    const result = checkTarballDir(path.join(dest, "node_modules"), trustedLock);
    process.stdout.write(`verified ${result.count} tarballs\n`);
    return;
  }
  if (args.includes("--manifest")) {
    const lines = [...expectedIntegritySet(lockText)].sort();
    process.stdout.write(`${lines.join("\n")}\n`);
    return;
  }
  const configPath = process.env.NPM_CONFIG_USERCONFIG || process.env.PNPM_CONFIG_USERCONFIG;
  if (!configPath) {
    process.stderr.write("npm auth config is not set\n");
    process.exitCode = 1;
    return;
  }
  const { registry, auth } = readNpmAuth(configPath);
  const result = await fetchTarballs({ lockText, registry, auth, dest });
  process.stdout.write(`fetched ${result.count} tarballs\n`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    process.stderr.write(`${error.code ?? "install_error"} ${error.message}\n`);
    process.exitCode = 1;
  });
}
