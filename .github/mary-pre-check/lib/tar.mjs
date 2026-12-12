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
    entries.push({ name, typeflag: header.typeflag, size, linkname, data: Buffer.from(data) });
    pax = {};
    longName = "";
    longLink = "";
  }
  return entries;
}

export function assertSafeEntry(entry) {
  const name = safeRelative(entry.name);
  const type = entry.typeflag;
  if (type === "1") {
    const failure = new Error(`tar entry is a hard link: ${name}`);
    failure.code = "bad_tar";
    throw failure;
  }
  if (type === "3" || type === "4" || type === "6") {
    const failure = new Error(`tar entry is a device or fifo: ${name}`);
    failure.code = "bad_tar";
    throw failure;
  }
  if (type === "2") {
    const link = String(entry.linkname ?? "");
    if (link.startsWith("/") || link.includes("\0")) {
      const failure = new Error(`tar symlink escapes the archive: ${name}`);
      failure.code = "bad_tar";
      throw failure;
    }
  }
  return name;
}

export function extractTar(buf, dest) {
  fs.mkdirSync(dest, { recursive: true });
  const entries = listEntries(buf);
  for (const entry of entries) {
    const name = assertSafeEntry(entry);
    const target = path.resolve(dest, name);
    if (!staysInside(dest, target)) {
      const failure = new Error(`tar entry resolves outside the destination: ${name}`);
      failure.code = "bad_tar";
      throw failure;
    }
    if (entry.typeflag === "5") {
      fs.mkdirSync(target, { recursive: true });
      continue;
    }
    if (entry.typeflag === "2") {
      const link = entry.linkname;
      const resolved = path.resolve(path.dirname(target), link);
      if (!staysInside(dest, resolved)) {
        const failure = new Error(`tar symlink escapes the archive: ${name}`);
        failure.code = "bad_tar";
        throw failure;
      }
      fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.symlinkSync(link, target);
      continue;
    }
    if (entry.typeflag !== "0" && entry.typeflag !== "\0") {
      const failure = new Error(`unsupported tar entry type ${entry.typeflag}: ${name}`);
      failure.code = "bad_tar";
      throw failure;
    }
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, entry.data);
  }
  return entries.map((entry) => entry.name);
}

function headerFor({ name, typeflag, size, linkname }) {
  const buf = Buffer.alloc(BLOCK, 0);
  const [prefix, base] = name.length <= 100 ? ["", name] : [name.slice(0, name.length - 100), name.slice(-100)];
  buf.write(base, 0, 100);
  buf.write(octal(0o644, 8), 100, 8);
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
