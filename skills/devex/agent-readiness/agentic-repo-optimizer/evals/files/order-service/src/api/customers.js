const { toDollars } = require("../utils/money");

function createCustomer(input) {
  if (typeof input.name !== "string" || input.name.length === 0) {
    return { status: 400, body: { error: "name is required" } };
  }
  if (input.creditLimitCents !== undefined && typeof input.creditLimitCents !== "number") {
    return { status: 400, body: { error: "creditLimitCents must be a number" } };
  }
  return {
    status: 201,
    body: { name: input.name, creditLimit: toDollars(input.creditLimitCents || 0) },
  };
}

module.exports = {
  createCustomer,
  handlers: [{ method: "POST", path: "/customers", handler: createCustomer }],
};
