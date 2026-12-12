import fs from "node:fs";
import path from "node:path";

const BLOCK = 512;

function octal(value, width) {
  const text = value.toString(8).padStart(width - 1, "0");
  return text.slice(-(width - 1));
}

function parseOctal(bytes) {
  const text = Buffer.from(bytes).toString("utf8").replace(/\0.*/, "").trim();
  if (text === "") return 0;
  const value = Number.parseInt(text, 8);
  if (!Number.isFinite(value)) {
    const failure = new Error("tar header has a bad size");
    failure.code = "bad_tar";
    throw failure;
  }
  return value;
}

function checksum(header) {
  let sum = 0;
  for (let i = 0; i < BLOCK; i++) sum += i >= 148 && i < 156 ? 32 : header[i];
  return sum;
}

function readString(buf, start, len) {
  return buf.subarray(start, start + len).toString("utf8").replace(/\0.*/, "");
}

function parseHeader(buf) {
  if (buf.length < BLOCK) return null;
  if (buf.every((byte) => byte === 0)) return { zero: true };
  const stored = parseOctal(buf.subarray(148, 156));
  if (stored !== checksum(buf)) {
    const failure = new Error("tar checksum mismatch");
    failure.code = "bad_tar";
    throw failure;
  }
  const typeflag = String.fromCharCode(buf[156] || 0x30);
  return {
    name: readString(buf, 0, 100),
    prefix: readString(buf, 345, 155),
    typeflag,
    mode: parseOctal(buf.subarray(100, 108)),
    size: parseOctal(buf.subarray(124, 136)),
    linkname: readString(buf, 157, 100),
  };
}

function applyPax(body) {
  const text = body.toString("utf8");
  const values = {};
  let offset = 0;
  while (offset < text.length) {
    const slice = text.slice(offset);
    const space = slice.indexOf(" ");
    if (space <= 0) break;
    const len = Number.parseInt(slice.slice(0, space), 10);
    if (!Number.isFinite(len) || len <= 0) break;
    const record = text.slice(offset, offset + len);
    const eq = record.indexOf("=");
    if (eq !== -1) values[record.slice(space + 1, eq)] = record.slice(eq + 1).replace(/\n$/, "");
    offset += len;
  }
  return values;
}

function safeRelative(name) {
  const norm = String(name).replaceAll("\\", "/");
  if (norm === "" || norm.startsWith("/") || norm.includes("\0")) {
    const failure = new Error(`tar entry path is absolute or empty: ${norm}`);
    failure.code = "bad_tar";
    throw failure;
  }
  const parts = norm.split("/");
  if (parts.some((part) => part === "..")) {
    const failure = new Error(`tar entry path contains ..: ${norm}`);
    failure.code = "bad_tar";
    throw failure;
  }
  return parts.filter((part) => part !== "" && part !== ".").join("/");
}

function staysInside(root, target) {
  const resolvedRoot = path.resolve(root);
  const resolved = path.resolve(target);
  return resolved === resolvedRoot || resolved.startsWith(resolvedRoot + path.sep);
}

export function listEntries(buf) {
  const entries = [];
  let offset = 0;
  let pax = {};
  let longName = "";
  let longLink = "";
  while (offset + BLOCK <= buf.length) {
    const header = parseHeader(buf.subarray(offset, offset + BLOCK));
    offset += BLOCK;
    if (!header || header.zero) break;
    const size = header.size;
    const data = buf.subarray(offset, offset + size);
    const blocks = Math.ceil(size / BLOCK);
    offset += blocks * BLOCK;
    if (header.typeflag === "x" || header.typeflag === "g") {
      if (header.typeflag === "x") pax = { ...pax, ...applyPax(data) };
      continue;
    }
    if (header.typeflag === "L") {
      longName = data.toString("utf8").replace(/\0.*/, "");
      continue;
    }
    if (header.typeflag === "K") {
      longLink = data.toString("utf8").replace(/\0.*/, "");
      continue;
    }
    const name = pax.path || longName || (header.prefix ? `${header.prefix}/${header.name}` : header.name);
    const linkname = pax.linkpath || longLink || header.linkname;
    entries.push({
      name,
      typeflag: header.typeflag,
      mode: header.mode,
      size,
      linkname,
      data: Buffer.from(data),
    });
    pax = {};
    longName = "";
    longLink = "";
  }
  return entries;
}

function tarFail(message) {
  const failure = new Error(message);
  failure.code = "bad_tar";
  throw failure;
}

export function archivedFileMode(mode) {
  const bits = Number(mode) & 0o777;
  return (bits & 0o111) !== 0 ? 0o755 : 0o644;
}

export function assertSafeEntry(entry) {
  const name = safeRelative(entry.name);
  const type = entry.typeflag;
  if (type === "1") tarFail(`tar entry is a hard link: ${name}`);
  if (type === "3" || type === "4" || type === "6") tarFail(`tar entry is a device or fifo: ${name}`);
  if (type === "2") {
    const link = String(entry.linkname ?? "");
    if (link.startsWith("/") || link.includes("\0") || link.split("/").includes("..")) {
      tarFail(`tar symlink escapes the archive: ${name}`);
    }
  }
  if (name !== "node_modules" && !name.startsWith("node_modules/")) {
    tarFail(`tar entry is outside node_modules: ${name}`);
  }
  return name;
}

function assertRealParents(dest, name) {
  const parts = name.split("/");
  let cursor = path.resolve(dest);
  for (let i = 0; i < parts.length - 1; i += 1) {
    cursor = path.join(cursor, parts[i]);
    let stat;
    try {
      stat = fs.lstatSync(cursor);
    } catch {
      continue;
    }
    if (stat.isSymbolicLink()) tarFail(`tar entry parent is a symlink: ${name}`);
  }
}

function assertFreshPath(target, name) {
  try {
    fs.lstatSync(target);
  } catch {
    return;
  }
  tarFail(`tar entry overwrites an existing path: ${name}`);
}

function writeEntry(dest, entry, symlinkNames) {
  const name = entry.name;
  const parts = name.split("/");
  let ancestor = "";
  for (let i = 0; i < parts.length - 1; i += 1) {
    ancestor = ancestor ? `${ancestor}/${parts[i]}` : parts[i];
    if (symlinkNames.has(ancestor)) tarFail(`tar entry parent is a symlink: ${name}`);
  }
  const target = path.resolve(dest, name);
  if (!staysInside(dest, target)) tarFail(`tar entry resolves outside the destination: ${name}`);
  assertRealParents(dest, name);
  if (entry.typeflag === "5") {
    try {
      const stat = fs.lstatSync(target);
      if (stat.isSymbolicLink() || !stat.isDirectory()) tarFail(`tar entry overwrites an existing path: ${name}`);
      return;
    } catch {
      fs.mkdirSync(target, { recursive: true });
      return;
    }
  }
  assertFreshPath(target, name);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  if (entry.typeflag === "2") {
    const resolved = path.resolve(path.dirname(target), entry.linkname);
    if (!staysInside(dest, resolved)) tarFail(`tar symlink escapes the archive: ${name}`);
    fs.symlinkSync(entry.linkname, target);
    return;
  }
  if (entry.typeflag !== "0" && entry.typeflag !== "\0") {
    tarFail(`unsupported tar entry type ${entry.typeflag}: ${name}`);
  }
  fs.writeFileSync(target, entry.data);
  fs.chmodSync(target, archivedFileMode(entry.mode));
}

export function extractTar(buf, dest) {
  if (fs.existsSync(dest) && fs.readdirSync(dest).length > 0) {
    tarFail("tar destination is not empty");
  }
  fs.mkdirSync(dest, { recursive: true });
  const entries = listEntries(buf);
  const regular = [];
  const links = [];
  for (const entry of entries) {
    const name = assertSafeEntry(entry);
    const stored = { ...entry, name };
    if (entry.typeflag === "2") links.push(stored);
    else regular.push(stored);
  }
  const symlinkNames = new Set(links.map((entry) => entry.name));
  for (const entry of regular) writeEntry(dest, entry, symlinkNames);
  for (const entry of links) writeEntry(dest, entry, symlinkNames);
  return entries.map((entry) => entry.name);
}

function headerFor({ name, typeflag, size, linkname, mode = 0o644 }) {
  const buf = Buffer.alloc(BLOCK, 0);
  const [prefix, base] = name.length <= 100 ? ["", name] : [name.slice(0, name.length - 100), name.slice(-100)];
  buf.write(base, 0, 100);
  buf.write(octal(mode & 0o7777, 8), 100, 8);
  buf.write(octal(0, 8), 108, 8);
  buf.write(octal(0, 8), 116, 8);
  buf.write(octal(size, 12), 124, 12);
  buf.write(octal(0, 12), 136, 12);
  buf.write("        ", 148, 8);
  buf.write(typeflag, 156, 1);
  if (linkname) buf.write(linkname, 157, Math.min(100, linkname.length));
  buf.write("ustar\0", 257, 6);
  buf.write("00", 263, 2);
  if (prefix) buf.write(prefix, 345, Math.min(155, prefix.length));
  const sum = checksum(buf);
  buf.write(octal(sum, 7) + "\0", 148, 8);
  return buf;
}

export function packFiles(files) {
  const parts = [];
  for (const file of files) {
    const data = file.data ?? Buffer.alloc(0);
    parts.push(headerFor({
      name: file.name,
      typeflag: file.typeflag ?? "0",
      size: file.typeflag === "2" || file.typeflag === "1" || file.typeflag === "5" ? 0 : data.length,
      linkname: file.linkname ?? "",
      mode: file.mode ?? 0o644,
    }));
    if (data.length > 0 && (file.typeflag ?? "0") === "0") {
      parts.push(data);
      const pad = (BLOCK - (data.length % BLOCK)) % BLOCK;
      if (pad) parts.push(Buffer.alloc(pad));
    }
  }
  parts.push(Buffer.alloc(BLOCK * 2));
  return Buffer.concat(parts);
}
