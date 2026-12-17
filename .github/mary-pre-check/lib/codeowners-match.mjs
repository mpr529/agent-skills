const AI_ENABLEMENT = "@workiva/ai-enablement";
const GLOB = /[*?\[]/;

// Neutral deferral is allowed only for the three shapes matches() implements.
// A glob, or a pattern that contains a slash and does not start with one, is
// refused so an earlier AI-Enablement line cannot keep the deferral.
export function patternSupported(pattern) {
  if (typeof pattern !== "string" || pattern === "" || GLOB.test(pattern)) return false;
  if (pattern.startsWith("/") && pattern.endsWith("/")) return true;
  if (pattern.startsWith("/") && !pattern.endsWith("/")) return true;
  return !pattern.includes("/");
}

export function codeownersPatternsSupported(text) {
  if (typeof text !== "string") return false;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (line === "" || line.startsWith("#")) continue;
    const hash = line.indexOf(" #");
    const clean = hash === -1 ? line : line.slice(0, hash).trim();
    const pattern = clean.split(/\s+/)[0] ?? "";
    if (!patternSupported(pattern)) return false;
  }
  return true;
}

function matches(pattern, filePath) {
  if (!patternSupported(pattern)) return false;
  if (pattern.startsWith("/") && pattern.endsWith("/")) {
    const prefix = pattern.slice(1);
    return filePath.startsWith(prefix) || filePath === pattern.slice(1, -1);
  }
  if (pattern.startsWith("/") && !pattern.endsWith("/")) return filePath === pattern.slice(1);
  if (!pattern.includes("/")) return filePath.split("/").pop() === pattern;
  return false;
}

export function lastOwners(text, filePath) {
  if (typeof filePath !== "string" || filePath === "") return "";
  let owners = "";
  for (const raw of String(text ?? "").split("\n")) {
    const line = raw.trim();
    if (line === "" || line.startsWith("#")) continue;
    const parts = line.split(/\s+/);
    if (matches(parts[0], filePath)) owners = parts.slice(1).join(" ");
  }
  return owners;
}

export function ownedByAiEnablement(text, filePath) {
  return lastOwners(text, filePath).toLowerCase() === AI_ENABLEMENT;
}
