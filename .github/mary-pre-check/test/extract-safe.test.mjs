import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { archivedFileMode, extractTar, packFiles } from "../lib/tar.mjs";
import { tempDir } from "./helpers.mjs";

function sentinel(dest) {
  const file = path.join(path.dirname(dest), `trusted-${path.basename(dest)}`);
  fs.writeFileSync(file, "trusted-script\n");
  return file;
}

function chain() {
  return packFiles([
    { name: "node_modules/x", typeflag: "2", linkname: ".." },
    { name: "node_modules/x/y", typeflag: "2", linkname: ".." },
    { name: "node_modules/x/y/z", typeflag: "2", linkname: ".." },
    { name: "node_modules/x/y/z/pwned", data: Buffer.from("no\n") },
  ]);
}

for (const [archive, planted] of [
  ["tree", "ask-mary.mjs"],
  ["tarballs", "bind-tree.mjs"],
]) {
  describe(`${archive} archive extraction`, () => {
    it("rejects a non-node_modules entry and leaves the trusted file unchanged", () => {
      const dest = tempDir();
      const trusted = sentinel(dest);
      assert.throws(() => extractTar(packFiles([{ name: planted, data: Buffer.from("pwn\n") }]), dest), /outside node_modules/);
      assert.equal(fs.readFileSync(trusted, "utf8"), "trusted-script\n");
      assert.equal(fs.existsSync(path.join(dest, planted)), false);
    });

    it("rejects a .. symlink chain and writes nothing outside the destination", () => {
      const dest = tempDir();
      const trusted = sentinel(dest);
      const outside = path.join(path.dirname(dest), "pwned");
      assert.throws(() => extractTar(chain(), dest), /symlink/);
      assert.equal(fs.readFileSync(trusted, "utf8"), "trusted-script\n");
      assert.equal(fs.existsSync(outside), false);
      assert.equal(fs.existsSync(path.join(dest, "node_modules", "x")), false);
    });

    it("rejects an absolute symlink target and a .. symlink target", () => {
      const dest = tempDir();
      assert.throws(
        () => extractTar(packFiles([{ name: "node_modules/link", typeflag: "2", linkname: "/tmp/outside" }]), dest),
        /symlink/,
      );
      const again = tempDir();
      assert.throws(
        () => extractTar(packFiles([{ name: "node_modules/link", typeflag: "2", linkname: ".." }]), again),
        /symlink/,
      );
    });

    it("rejects an entry whose intermediate directory is a symlink", () => {
      const dest = tempDir();
      const archive = packFiles([
        { name: "node_modules/real/ok.js", data: Buffer.from("ok\n") },
        { name: "node_modules/link", typeflag: "2", linkname: "real" },
        { name: "node_modules/link/planted.js", data: Buffer.from("no\n") },
      ]);
      assert.throws(() => extractTar(archive, dest), /symlink/);
      assert.equal(fs.existsSync(path.join(dest, "node_modules", "link", "planted.js")), false);
    });
  });
}

describe("archive file modes", () => {
  it("keeps the executable bit and drops setuid, setgid, and sticky", () => {
    assert.equal(archivedFileMode(0o4755), 0o755);
    assert.equal(archivedFileMode(0o2644), 0o644);
    assert.equal(archivedFileMode(0o1755), 0o755);
    const dest = tempDir();
    extractTar(packFiles([
      { name: "node_modules/pkg/tool", data: Buffer.from("#!/bin/sh\n"), mode: 0o4755 },
      { name: "node_modules/pkg/plain.js", data: Buffer.from("ok\n"), mode: 0o644 },
    ]), dest);
    const tool = fs.statSync(path.join(dest, "node_modules", "pkg", "tool")).mode;
    const plain = fs.statSync(path.join(dest, "node_modules", "pkg", "plain.js")).mode;
    assert.equal(tool & 0o777, 0o755);
    assert.equal(tool & 0o7000, 0);
    assert.equal(plain & 0o777, 0o644);
  });
});
