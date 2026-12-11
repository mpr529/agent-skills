const test = require("node:test");
const assert = require("node:assert");

const { createOrder } = require("../src/routes/orders");

test("createOrder returns 201 with a formatted total", () => {
  const result = createOrder({ customerId: "c1", amountCents: 1250 });
  assert.strictEqual(result.status, 201);
  assert.strictEqual(result.body.total, "$12.50");
});

test("createOrder rejects a missing customerId", () => {
  const result = createOrder({ amountCents: 1250 });
  assert.strictEqual(result.status, 400);
  assert.deepStrictEqual(result.body.errors, ["customerId must be a string"]);
});
