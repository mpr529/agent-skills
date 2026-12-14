const PACKAGE_KEY = /^  (?! )(?:'([^']+)'|([^:'\n]+)):\s*$/;
const INTEGRITY = /integrity:\s*(sha512-[A-Za-z0-9+/]+=*)/;

function splitNameVersion(key) {
  const base = key.split("(")[0];
  const at = base.lastIndexOf("@");
  if (at <= 0) return null;
  return { name: base.slice(0, at), version: base.slice(at + 1) };
}

export const LOCKFILE_LIST_FIELDS = ["os", "cpu"];

const FIELD_LINE = {
  os: /^    os: \[([^\]]*)\]/,
  cpu: /^    cpu: \[([^\]]*)\]/,
};

export function fieldPattern(field) {
  if (!Object.hasOwn(FIELD_LINE, field)) {
    const error = new Error(`lockfile field is not a known literal: ${field}`);
    error.code = "lockfile";
    throw error;
  }
  return FIELD_LINE[field];
}

export function bracketList(block, field) {
  const pattern = fieldPattern(field);
  for (const line of String(block).split("\n")) {
    const match = pattern.exec(line);
    if (!match) continue;
    return match[1].split(",").map((item) => item.trim()).filter(Boolean);
  }
  return null;
}

export function matchesPlatform(entry, platform = process.platform, arch = process.arch) {
  if (entry.os && !entry.os.includes(platform)) return false;
  if (entry.cpu && !entry.cpu.includes(arch)) return false;
  return true;
}

export function parseLockfileIntegrities(text) {
  const lines = String(text).split("\n");
  let section = "";
  const entries = [];
  let current = null;
  let block = [];
  const flush = () => {
    if (!current) return;
    const body = block.join("\n");
    const integrity = INTEGRITY.exec(body);
    if (!integrity) {
      const failure = new Error(`lockfile package has no sha512 integrity: ${current}`);
      failure.code = "lockfile";
      throw failure;
    }
    const identity = splitNameVersion(current);
    if (!identity || identity.version === "" || identity.name === "") {
      const failure = new Error(`lockfile package key is not name@version: ${current}`);
      failure.code = "lockfile";
      throw failure;
    }
    entries.push({
      key: current,
      ...identity,
      integrity: integrity[1],
      os: bracketList(body, "os"),
      cpu: bracketList(body, "cpu"),
    });
    current = null;
    block = [];
  };
  for (const line of lines) {
    if (line === "packages:") {
      section = "packages";
      continue;
    }
    if (section === "packages" && line.length > 0 && !line.startsWith(" ") && line.endsWith(":")) {
      flush();
      section = "after";
      continue;
    }
    if (section !== "packages") continue;
    const keyMatch = PACKAGE_KEY.exec(line);
    if (keyMatch) {
      flush();
      current = keyMatch[1] ?? keyMatch[2];
      block = [];
      continue;
    }
    if (current) block.push(line);
  }
  if (section === "packages") flush();
  if (entries.length === 0) {
    const failure = new Error("lockfile has no package integrities");
    failure.code = "lockfile";
    throw failure;
  }
  const byIdentity = new Map();
  for (const entry of entries) {
    const id = `${entry.name}@${entry.version}`;
    const prev = byIdentity.get(id);
    if (prev && prev.integrity !== entry.integrity) {
      const failure = new Error(`lockfile integrity conflict for ${id}`);
      failure.code = "lockfile";
      throw failure;
    }
    byIdentity.set(id, {
      name: entry.name,
      version: entry.version,
      integrity: entry.integrity,
      os: prev?.os ?? entry.os,
      cpu: prev?.cpu ?? entry.cpu,
    });
  }
  return { entries, unique: [...byIdentity.values()] };
}

export function integrityManifest(text) {
  const { unique } = parseLockfileIntegrities(text);
  const lines = unique
    .map((item) => `${item.name}\t${item.version}\t${item.integrity}`)
    .sort();
  return `${lines.join("\n")}\n`;
}
