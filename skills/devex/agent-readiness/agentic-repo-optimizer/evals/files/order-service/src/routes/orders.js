const { validate } = require("../lib/validate");
const { formatMoney } = require("../lib/currency");

const orderSchema = { customerId: "string", amountCents: "number" };

function createOrder(input) {
  const errors = validate(input, orderSchema);
  if (errors.length > 0) {
    return { status: 400, body: { errors } };
  }
  return {
    status: 201,
    body: { customerId: input.customerId, total: formatMoney(input.amountCents) },
  };
}

module.exports = {
  createOrder,
  routes: [{ method: "POST", path: "/orders", handler: createOrder }],
};
