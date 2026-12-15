import { listEntries } from "./tar.mjs";

const MIN_SECRET_LENGTH = 8;

const EVERY_FILE_SHAPE_PATTERNS = [
  { rule: "npm_auth_line", re: /^[ \t]*(?:\/\/[^\s/]+\/[^\s]*:)?_(?:auth|authToken|password)[ \t]*=[ \t]*[^\s"'$]{8,}/m },
  { rule: "npm_auth_url", re: /\/\/[^\s/]+\/[^\s]*:_(?:auth|authToken|password)\s*=\s*[^\s"'$]{8,}/ },
  { rule: "jfrog_api_key", re: /\bAKCp[A-Za-z0-9]{16,}\b/ },
  { rule: "jfrog_ref_token", re: /\bcmVmdGtu[A-Za-z0-9+/=_-]{16,}\b/ },
];

const SCOPED_SHAPE_PATTERNS = [
  { rule: "auth_token", re: /_authToken\s*=/ },
  { rule: "auth_token", re: /\/\/[^\s/]+\/[^\s]*:_authToken/ },
  { rule: "npm_auth", re: /_auth\s*=/ },
  { rule: "npm_password", re: /_password\s*=/ },
  { rule: "jwt", re: /\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}(?:\.[A-Za-z0-9_-]{4,})?\b/ },
];

function unwrapSecrets(secretInput) {
  if (Array.isArray(secretInput)) {
    return { values: secretInput, enforceSources: false, hasArtifactoryPass: true, hasUserconfigAuth: true };
  }
  if (secretInput && typeof secretInput === "object") {
    return {
      values: secretInput.values,
      enforceSources: true,
      hasArtifactoryPass: secretInput.hasArtifactoryPass === true,
      hasUserconfigAuth: secretInput.hasUserconfigAuth === true,
    };
  }
  return { values: null, enforceSources: false, hasArtifactoryPass: false, hasUserconfigAuth: false };
}

export function validateSecretValues(secretInput) {
  const { values, enforceSources, hasArtifactoryPass, hasUserconfigAuth } = unwrapSecrets(secretInput);
  if (!Array.isArray(values) || values.length === 0) {
    return { code: "tar_credentials", rule: "empty_secret_set", entry: "<scanner>" };
  }
  for (const value of values) {
    if (typeof value !== "string" || value.length < MIN_SECRET_LENGTH) {
      return { code: "tar_credentials", rule: "short_secret_value", entry: "<scanner>" };
    }
  }
  if (enforceSources && (!hasArtifactoryPass || !hasUserconfigAuth)) {
    return { code: "tar_credentials", rule: "missing_required_secrets", entry: "<scanner>" };
  }
  return null;
}

export function buildSecretNeedles(secretValues) {
  const needles = new Set();
  for (const value of secretValues) {
    needles.add(value);
    const b64 = Buffer.from(value, "utf8").toString("base64");
    needles.add(b64);
    const b64NoPad = b64.replace(/=+$/, "");
    if (b64NoPad.length >= MIN_SECRET_LENGTH) needles.add(b64NoPad);
    needles.add(encodeURIComponent(value));
    needles.add(JSON.stringify(value).slice(1, -1));
  }
  return [...needles];
}

export function requiresBareArtifactoryScan(entryName) {
  const norm = String(entryName ?? "").replaceAll("\\", "/").replace(/^\.\//, "");
  if (!norm.startsWith("node_modules/")) return true;
  const base = norm.split("/").pop() ?? "";
  if (base === ".npmrc" || base === ".pnpmrc") return true;
  if (base.startsWith(".yarnrc")) return true;
  if (base === ".env" || base.endsWith(".env") || base.includes(".env.")) return true;
  return false;
}

export function scanBytes(buf, home = "", options = {}) {
  const needles = options.needles ?? [];
  const bareArtifactory = options.bareArtifactory !== false;
  const text = Buffer.from(buf).toString("latin1");
  for (const needle of needles) {
    if (text.includes(needle)) return "secret_value";
  }
  for (const { rule, re } of EVERY_FILE_SHAPE_PATTERNS) {
    if (re.test(text)) return rule;
  }
  if (bareArtifactory) {
    for (const { rule, re } of SCOPED_SHAPE_PATTERNS) {
      if (re.test(text)) return rule;
    }
    if (text.includes("ARTIFACTORY")) return "artifactory";
  }
  if (home && text.includes(home)) return "home_path";
  return null;
}

export function scanTarArchive(buf, home = "", secretInput = []) {
  const invalid = validateSecretValues(secretInput);
  if (invalid) return invalid;
  const { values } = unwrapSecrets(secretInput);
  const needles = buildSecretNeedles(values);

  let entries;
  try {
    entries = listEntries(buf);
  } catch {
    const rawHit = scanBytes(buf, home, { needles, bareArtifactory: true });
    if (rawHit) return { code: "tar_credentials", rule: rawHit, entry: "<archive>" };
    return { code: "bad_tar" };
  }
  for (const entry of entries) {
    const name = String(entry.name).replaceAll("\\", "/");
    if (name === ".npmrc" || name.endsWith("/.npmrc") || name.split("/").includes(".npmrc")) {
      return { code: "tar_credentials", rule: "npmrc_entry", entry: name };
    }
    const bareArtifactory = requiresBareArtifactoryScan(name);
    const nameHit = scanBytes(Buffer.from(name, "utf8"), home, { needles, bareArtifactory });
    if (nameHit) return { code: "tar_credentials", rule: nameHit, entry: name };
    const inner = scanBytes(entry.data, home, { needles, bareArtifactory });
    if (inner) return { code: "tar_credentials", rule: inner, entry: name };
  }
  const rawHit = scanBytes(buf, home, { needles, bareArtifactory: false });
  if (rawHit) return { code: "tar_credentials", rule: rawHit, entry: "<archive>" };
  return null;
}
