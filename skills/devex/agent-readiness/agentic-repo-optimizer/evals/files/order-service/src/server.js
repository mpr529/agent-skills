const http = require("node:http");

const orders = require("./routes/orders");
const invoices = require("./routes/invoices");
const customers = require("./api/customers");

const routes = [...orders.routes, ...invoices.routes, ...customers.handlers];

function handle(req, res) {
  const route = routes.find((r) => r.method === req.method && r.path === req.url);
  if (!route) {
    res.writeHead(404).end();
    return;
  }
  let body = "";
  req.on("data", (chunk) => (body += chunk));
  req.on("end", () => {
    const result = route.handler(body ? JSON.parse(body) : {});
    res.writeHead(result.status, { "content-type": "application/json" });
    res.end(JSON.stringify(result.body));
  });
}

if (require.main === module) {
  http.createServer(handle).listen(process.env.PORT || 3000);
}

module.exports = { handle, routes };
