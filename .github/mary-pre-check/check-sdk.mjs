import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { EXPECTED_SDK_VERSION } from "./lib/config.mjs";

const root = path.dirname(fileURLToPath(import.meta.url));
const pkg = JSON.parse(fs.readFileSync(path.join(root, "node_modules", "@grok", "agent-sdk", "package.json"), "utf8"));
if (pkg.version !== EXPECTED_SDK_VERSION) {
  process.stderr.write("cli_version\n");
  process.exitCode = 1;
}
