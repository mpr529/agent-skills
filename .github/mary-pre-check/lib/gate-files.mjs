const ANY_DEPTH_FILES = new Set([
  ".npmrc",
  ".pnpmfile.cjs",
  "pnpm-lock.yaml",
  "package-lock.json",
  "yarn.lock",
  "npm-shrinkwrap.json",
  "bun.lock",
  "bun.lockb",
  "pubspec.yaml",
  "pubspec.lock",
]);

const ROOT_OR_DOTGITHUB_FILES = new Set([
  "package.json",
  "pnpm-workspace.yaml",
]);

const CODEOWNERS_PATHS = new Set([
  "CODEOWNERS",
  ".github/CODEOWNERS",
  "docs/CODEOWNERS",
]);

export function normalizeRepoPath(filePath) {
  const raw = String(filePath ?? "").replaceAll("\\", "/");
  if (raw === "" || raw.startsWith("/") || raw.includes("\0")) return null;
  const parts = [];
  for (const segment of raw.split("/")) {
    if (segment === "" || segment === ".") continue;
    if (segment === "..") {
      if (parts.length === 0) return null;
      parts.pop();
    } else {
      parts.push(segment);
    }
  }
  if (parts.length === 0) return null;
  return parts.join("/");
}

export function isCodeownersFile(filePath) {
  const norm = normalizeRepoPath(filePath);
  if (norm === null) return false;
  return CODEOWNERS_PATHS.has(norm);
}

export function isGateFile(filePath) {
  const norm = normalizeRepoPath(filePath);
  if (norm === null) return true;
  if (norm === ".github/workflows" || norm.startsWith(".github/workflows/")) return true;
  if (norm === ".github/merge-gate" || norm.startsWith(".github/merge-gate/")) return true;
  if (norm === ".github/mary-pre-check" || norm.startsWith(".github/mary-pre-check/")) return true;
  if (CODEOWNERS_PATHS.has(norm)) return true;
  const base = norm.split("/").pop() ?? "";
  if (ANY_DEPTH_FILES.has(base)) return true;
  if (ROOT_OR_DOTGITHUB_FILES.has(base)) {
    if (norm === base || norm.startsWith(".github/")) return true;
  }
  return false;
}
