const AI_ENABLEMENT = "@workiva/ai-enablement";

function matches(pattern, filePath) {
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
