import { listEntries } from "./tar.mjs";

export function scanBytes(buf, home = "") {
  const text = Buffer.from(buf).toString("latin1");
  if (text.includes("_authToken")) return "auth_token";
  if (text.includes("ARTIFACTORY")) return "artifactory";
  if (home && text.includes(home)) return "home_path";
  return null;
}

export function scanTarArchive(buf, home = "") {
  let entries;
  try {
    entries = listEntries(buf);
  } catch {
    const rawHit = scanBytes(buf, home);
    if (rawHit) return { code: "tar_credentials", rule: rawHit, entry: "<archive>" };
    return { code: "bad_tar" };
  }
  for (const entry of entries) {
    const name = String(entry.name).replaceAll("\\", "/");
    if (name === ".npmrc" || name.endsWith("/.npmrc") || name.split("/").includes(".npmrc")) {
      return { code: "tar_credentials", rule: "npmrc_entry", entry: name };
    }
    const nameHit = scanBytes(Buffer.from(name, "utf8"), home);
    if (nameHit) return { code: "tar_credentials", rule: nameHit, entry: name };
    const inner = scanBytes(entry.data, home);
    if (inner) return { code: "tar_credentials", rule: inner, entry: name };
  }
  const rawHit = scanBytes(buf, home);
  if (rawHit) return { code: "tar_credentials", rule: rawHit, entry: "<archive>" };
  return null;
}
