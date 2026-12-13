import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { checkSync } from "recheck";

import { LOCKFILE_LIST_FIELDS, bracketList, fieldPattern } from "../lib/lockfile.mjs";

describe("lockfile list patterns", () => {
  it("recheck reports every bracketList pattern safe", () => {
    assert.deepEqual(LOCKFILE_LIST_FIELDS, ["os", "cpu"]);
    for (const field of LOCKFILE_LIST_FIELDS) {
      const pattern = fieldPattern(field);
      const result = checkSync(pattern.source, pattern.flags);
      assert.equal(result.status, "safe", `${field} ${pattern.source}`);
    }
  });

  it("bracketList throws on a field it does not build a pattern for", () => {
    assert.throws(() => bracketList("    libc: [glibc]", "libc"), /known literal/);
    assert.throws(() => fieldPattern("engines"), /known literal/);
  });
});
