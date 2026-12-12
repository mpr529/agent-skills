import path from "node:path";

const FORBIDDEN_EXTENSIONS = new Set([".js", ".mjs", ".cjs", ".node"]);

/**
 * Reject an exclusion that can run or steer Node's module loader.
 * Returns an error string, or null when the path is allowed metadata.
 */
export function exclusionError(entry) {
  const raw = String(entry ?? "").trim();
  if (raw === "" || raw.startsWith("#")) return null;
  const rel = raw.split("\t")[0].trim().replaceAll("\\", "/");
  if (rel === "" || rel.startsWith("#")) return null;
  if (rel.startsWith("/") || rel.includes("\0")) {
    return `exclusion is absolute: ${rel}`;
  }
  const parts = rel.split("/");
  if (parts.some((part) => part === ".." || part === "")) {
    return `exclusion has an empty or parent segment: ${rel}`;
  }
  if (!rel.startsWith("node_modules/")) {
    return `exclusion is outside node_modules: ${rel}`;
  }
  if (parts.includes(".bin")) {
    return `exclusion is under .bin: ${rel}`;
  }
  const base = parts[parts.length - 1];
  if (base === "package.json") {
    return `exclusion names package.json: ${rel}`;
  }
  const ext = path.extname(base);
  if (FORBIDDEN_EXTENSIONS.has(ext)) {
    return `exclusion has a loadable extension ${ext}: ${rel}`;
  }
  return null;
}

export function parseExclusionFile(text) {
  const paths = [];
  const reasons = [];
  for (const line of String(text).split("\n")) {
    const trimmed = line.trim();
    if (trimmed === "" || trimmed.startsWith("#")) continue;
    const error = exclusionError(trimmed);
    if (error) {
      const failure = new Error(error);
      failure.code = "bad_exclusion";
      throw failure;
    }
    const tab = trimmed.indexOf("\t");
    const rel = (tab === -1 ? trimmed : trimmed.slice(0, tab)).trim();
    const reason = tab === -1 ? "" : trimmed.slice(tab + 1).trim();
    if (reason === "") {
      const failure = new Error(`exclusion has no reason: ${rel}`);
      failure.code = "bad_exclusion";
      throw failure;
    }
    paths.push(rel);
    reasons.push(reason);
  }
  return { paths: new Set(paths), reasons };
}
