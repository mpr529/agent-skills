import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

// Tarball sha512-NiSupZ4OeuGwr68lGIeym/ksIZMJodUGOSCZ/FSnTxcrekbvqrgdUxlJOMpijaKZVjAJrWrGs/6Jy8OMuyj9ow==
const root = path.resolve(import.meta.dirname, "../vendor/escape-html");

function sha256(name) {
  return createHash("sha256").update(fs.readFileSync(path.join(root, name))).digest("hex");
}

describe("vendored escape-html", () => {
  it("matches the verified tarball bytes", () => {
    assert.equal(sha256("index.js"), "42a7f91883d0c5ce9292dda4e017e1f8664d34b09276d89fb6f3859c29d1ca9b");
    assert.equal(sha256("LICENSE"), "255aa557a1f55224ce522f311629c0bf20854740a67955cefd798fbd1d3d1ded");
  });
});
