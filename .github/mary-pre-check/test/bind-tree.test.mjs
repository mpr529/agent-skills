import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import zlib from "node:zlib";

import { bindInstalledTree, stripUntrustedMetadata } from "../lib/bind-tree.mjs";
import { packFiles } from "../lib/tar.mjs";
import { tempDir } from "./helpers.mjs";

function tgz(files) {
  const tar = packFiles(files.map((file) => ({
    name: `package/${file.name}`,
    data: Buffer.from(file.data),
  })));
  return zlib.gzipSync(tar);
}

function integrity(buf) {
  return `sha512-${createHash("sha512").update(buf).digest("base64")}`;
}

function lockfile(left, right) {
  return `
importers:

  .:
    dependencies:
      left:
        specifier: 1.0.0
        version: 1.0.0

packages:

  left@1.0.0:
    resolution: {integrity: ${left}}

  right@1.0.0:
    resolution: {integrity: ${right}}

snapshots:

  left@1.0.0:
    dependencies:
      right: 1.0.0

  right@1.0.0: {}
`;
}

function link(from, to) {
  fs.mkdirSync(path.dirname(from), { recursive: true });
  fs.symlinkSync(to, from);
}

function tree(root, leftBody = "left\n") {
  const leftDir = path.join(root, ".pnpm", "left@1.0.0", "node_modules", "left");
  const rightDir = path.join(root, ".pnpm", "right@1.0.0", "node_modules", "right");
  fs.mkdirSync(leftDir, { recursive: true });
  fs.mkdirSync(rightDir, { recursive: true });
  fs.writeFileSync(path.join(leftDir, "index.js"), leftBody);
  fs.writeFileSync(path.join(rightDir, "index.js"), "right\n");
  link(
    path.join(root, ".pnpm", "left@1.0.0", "node_modules", "right"),
    "../../right@1.0.0/node_modules/right",
  );
  link(path.join(root, "left"), ".pnpm/left@1.0.0/node_modules/left");
}

function fixture(mutate) {
  const left = tgz([{ name: "index.js", data: "left\n" }]);
  const right = tgz([{ name: "index.js", data: "right\n" }]);
  const root = tempDir();
  tree(root);
  const index = new Map([
    [integrity(left), left],
    [integrity(right), right],
  ]);
  if (mutate) mutate(root);
  return { root, text: lockfile(integrity(left), integrity(right)), index };
}

describe("installed tree bound to verified tarballs", () => {
  it("accepts a tree that matches the tarballs and the lockfile graph", () => {
    const { root, text, index } = fixture();
    assert.doesNotThrow(() => bindInstalledTree(root, text, index));
  });

  it("recreates a dependency link the archive cannot carry because its target contains ..", () => {
    const { root, text, index } = fixture();
    stripUntrustedMetadata(root);
    assert.equal(fs.existsSync(path.join(root, ".pnpm", "left@1.0.0", "node_modules", "right")), false);
    assert.doesNotThrow(() => bindInstalledTree(root, text, index));
    assert.equal(
      fs.readlinkSync(path.join(root, ".pnpm", "left@1.0.0", "node_modules", "right")),
      "../../right@1.0.0/node_modules/right",
    );
  });

  it("fails closed when a package file is modified", () => {
    const { root, text, index } = fixture((dir) => {
      fs.writeFileSync(path.join(dir, ".pnpm", "left@1.0.0", "node_modules", "left", "index.js"), "changed\n");
    });
    assert.throws(() => bindInstalledTree(root, text, index), /modified file/);
  });

  it("fails closed when a package has an extra file", () => {
    const { root, text, index } = fixture((dir) => {
      fs.writeFileSync(path.join(dir, ".pnpm", "left@1.0.0", "node_modules", "left", "extra.js"), "x\n");
    });
    assert.throws(() => bindInstalledTree(root, text, index), /extra file/);
  });

  it("fails closed when there is an extra package dir", () => {
    const { root, text, index } = fixture((dir) => {
      const extra = path.join(dir, ".pnpm", "evil@9.9.9", "node_modules", "evil");
      fs.mkdirSync(extra, { recursive: true });
      fs.writeFileSync(path.join(extra, "index.js"), "nope\n");
    });
    assert.throws(() => bindInstalledTree(root, text, index), /extra package/);
  });

  it("fails closed when a tarball file is missing", () => {
    const { root, text, index } = fixture((dir) => {
      fs.rmSync(path.join(dir, ".pnpm", "right@1.0.0", "node_modules", "right", "index.js"));
    });
    assert.throws(() => bindInstalledTree(root, text, index), /missing file/);
  });

  it("fails closed when the executable bit does not match the tarball", () => {
    const { root, text, index } = fixture((dir) => {
      fs.chmodSync(path.join(dir, ".pnpm", "left@1.0.0", "node_modules", "left", "index.js"), 0o755);
    });
    assert.throws(() => bindInstalledTree(root, text, index), /executable bit/);
  });

  it("fails closed when a bin shim is planted", () => {
    const { root, text, index } = fixture((dir) => {
      const bin = path.join(dir, ".pnpm", "left@1.0.0", "node_modules", "left", "node_modules", ".bin");
      fs.mkdirSync(bin, { recursive: true });
      fs.writeFileSync(path.join(bin, "left"), "#!/bin/sh\n");
    });
    assert.throws(() => bindInstalledTree(root, text, index), /bin shim/);
  });

  it("fails closed when a dependency symlink is retargeted", () => {
    const { root, text, index } = fixture((dir) => {
      const linkPath = path.join(dir, ".pnpm", "left@1.0.0", "node_modules", "right");
      fs.rmSync(linkPath);
      fs.symlinkSync("../../left@1.0.0/node_modules/left", linkPath);
    });
    assert.throws(() => bindInstalledTree(root, text, index), /retargeted symlink/);
  });
});
