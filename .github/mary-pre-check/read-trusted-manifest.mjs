import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { integrityManifest } from "./lib/lockfile.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

const dest = process.env.TRUSTED_MANIFEST_DEST;
if (!dest) {
  process.stderr.write("missing manifest destination\n");
  process.exitCode = 1;
} else {
  fs.mkdirSync(dest, { recursive: true });
  const lockPath = path.join(HERE, "pnpm-lock.yaml");
  const lockText = fs.readFileSync(lockPath);
  fs.writeFileSync(path.join(dest, "pnpm-lock.yaml"), lockText, { mode: 0o600 });
  fs.writeFileSync(path.join(dest, "lockfile-integrity.txt"), integrityManifest(lockText.toString("utf8")), { mode: 0o600 });
  fs.copyFileSync(path.join(HERE, "tree-digest-exclude.txt"), path.join(dest, "tree-digest-exclude.txt"));
}
