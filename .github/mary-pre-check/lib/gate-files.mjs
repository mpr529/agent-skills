const LOCKFILES = new Set([
  "pnpm-lock.yaml",
  "package-lock.json",
  "yarn.lock",
  "npm-shrinkwrap.json",
  "bun.lock",
  "bun.lockb",
]);

export function isGateFile(filePath) {
  const norm = String(filePath ?? "").replaceAll("\\", "/").replace(/^\.\//, "");
  if (norm === ".github/workflows" || norm.startsWith(".github/workflows/")) return true;
  if (norm === ".github/mary-pre-check" || norm.startsWith(".github/mary-pre-check/")) return true;
  const base = norm.split("/").pop() ?? "";
  if (base === "CODEOWNERS") return true;
  if (base === "package.json" || base === "pnpm-workspace.yaml" || base === ".npmrc") return true;
  if (LOCKFILES.has(base)) return true;
  return false;
}
