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

// A gate path is the slash-separated name GitHub stores. A backslash stays a
// character in that name. "." and ".." are not rewritten into a different path,
// because CODEOWNERS matches the raw name and a rewritten path would not.
export function normalizeRepoPath(filePath) {
  if (typeof filePath !== "string") return null;
  if (filePath === "" || filePath.startsWith("/") || filePath.includes("\0") || filePath.includes("\\")) return null;
  const parts = filePath.split("/");
  if (parts.some((segment) => segment === "" || segment === "." || segment === "..")) return null;
  return parts.join("/");
}

export function isCodeownersFile(filePath) {
  const norm = normalizeRepoPath(filePath);
  if (norm === null) return false;
  return CODEOWNERS_PATHS.has(norm);
}

export function isGateFile(filePath) {
  const norm = normalizeRepoPath(filePath);
  if (norm === null) return false;
  if (norm === ".github/workflows" || norm.startsWith(".github/workflows/")) return true;
  if (norm === ".github/mary-pre-check" || norm.startsWith(".github/mary-pre-check/")) return true;
  if (CODEOWNERS_PATHS.has(norm)) return true;
  const base = norm.split("/").pop() ?? "";
  if (ANY_DEPTH_FILES.has(base)) return true;
  if (ROOT_OR_DOTGITHUB_FILES.has(base)) {
    if (norm === base || norm.startsWith(".github/")) return true;
  }
  return false;
}
