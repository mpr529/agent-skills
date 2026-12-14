import { listEntries } from "./tar.mjs";

export function scanBytes(buf, home = "") {
  const text = Buffer.from(buf).toString("latin1");
  if (text.includes("_authToken")) return "tar_credentials";
  if (text.includes("ARTIFACTORY")) return "tar_credentials";
  if (home && text.includes(home)) return "tar_credentials";
  return null;
}

export function scanTarArchive(buf, home = "") {
  const hit = scanBytes(buf, home);
  if (hit) return hit;
  let entries;
  try {
    entries = listEntries(buf);
  } catch {
    return "bad_tar";
  }
  for (const entry of entries) {
    const name = String(entry.name).replaceAll("\\", "/");
    if (name === ".npmrc" || name.endsWith("/.npmrc") || name.split("/").includes(".npmrc")) {
      return "tar_credentials";
    }
    const inner = scanBytes(entry.data, home);
    if (inner) return inner;
  }
  return null;
}
