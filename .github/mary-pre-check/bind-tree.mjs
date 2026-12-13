import fs from "node:fs";

import { bindInstalledTree, loadTarballIndex, stripUntrustedMetadata } from "./lib/bind-tree.mjs";

const root = process.env.MARY_TREE_ROOT ?? "";
if (!root) {
  process.stderr.write("missing tree root\n");
  process.exitCode = 1;
} else if (process.argv.includes("--strip")) {
  stripUntrustedMetadata(root);
} else {
  try {
    const lockPath = process.env.MARY_LOCKFILE ?? "";
    const tarballDir = process.env.MARY_TARBALL_DIR ?? "";
    bindInstalledTree(root, fs.readFileSync(lockPath, "utf8"), loadTarballIndex(tarballDir));
  } catch (error) {
    process.stderr.write(`${error instanceof Error ? error.message : "tree mismatch"}\n`);
    process.exitCode = 1;
  }
}
