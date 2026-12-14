import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { bracketList, fieldPattern, parseLockfileIntegrities } from "../lib/lockfile.mjs";

const LOCKFILE = fs.readFileSync(path.resolve(import.meta.dirname, "../pnpm-lock.yaml"), "utf8");

const PREVIOUS = {
  os: /(?:^|\n)    os: \[([^\]]*)\]/,
  cpu: /(?:^|\n)    cpu: \[([^\]]*)\]/,
};

function previousList(block, field) {
  const match = PREVIOUS[field].exec(block);
  if (!match) return null;
  return match[1].split(",").map((item) => item.trim()).filter(Boolean);
}

describe("lockfile list patterns", () => {
  it("pins the os and cpu patterns and rejects any other field", () => {
    assert.equal(fieldPattern("os").source, String.raw`^    os: \[([^\]]*)\]`);
    assert.equal(fieldPattern("os").flags, "");
    assert.equal(fieldPattern("cpu").source, String.raw`^    cpu: \[([^\]]*)\]`);
    assert.equal(fieldPattern("cpu").flags, "");
    assert.throws(() => bracketList("    libc: [glibc]", "libc"), /known literal/);
    assert.throws(() => fieldPattern("engines"), /known literal/);
  });

  it("parses os and cpu from the committed lockfile the same way as before", () => {
    const lines = LOCKFILE.split("\n");
    let section = false;
    let current = null;
    let block = [];
    let compared = 0;
    const flush = () => {
      if (!current) return;
      const body = block.join("\n");
      for (const field of ["os", "cpu"]) {
        assert.deepEqual(bracketList(body, field), previousList(body, field), `${current} ${field}`);
        compared += 1;
      }
    };
    for (const line of lines) {
      if (line === "packages:") {
        section = true;
        continue;
      }
      if (section && line.length > 0 && !line.startsWith(" ") && line.endsWith(":")) break;
      if (!section) continue;
      if (line.startsWith("  ") && !line.startsWith("   ") && line.trimEnd().endsWith(":")) {
        flush();
        current = line.trim().slice(0, -1);
        block = [];
        continue;
      }
      if (current) block.push(line);
    }
    flush();
    assert.ok(compared > 0);
    assert.ok(parseLockfileIntegrities(LOCKFILE).entries.length > 0);
  });
});
