const test = require("node:test");
const assert = require("node:assert");

const { formatMoney } = require("../src/lib/currency");

test("formatMoney formats cents as dollars", () => {
  assert.strictEqual(formatMoney(5), "$0.05");
  assert.strictEqual(formatMoney(100000), "$1000.00");
});
