const { validate } = require("../lib/validate");
const { formatMoney } = require("../lib/currency");

const invoiceSchema = { orderId: "string", amountCents: "number" };

function createInvoice(input) {
  const errors = validate(input, invoiceSchema);
  if (errors.length > 0) {
    return { status: 400, body: { errors } };
  }
  return {
    status: 201,
    body: { orderId: input.orderId, amountDue: formatMoney(input.amountCents) },
  };
}

module.exports = {
  createInvoice,
  routes: [{ method: "POST", path: "/invoices", handler: createInvoice }],
};
