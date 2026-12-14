const http = require("node:http");

const orders = require("./routes/orders");
const invoices = require("./routes/invoices");
const customers = require("./api/customers");

const routes = [...orders.routes, ...invoices.routes, ...customers.handlers];

const MAX_BODY_BYTES = 1024 * 1024;

function sendJson(res, status, body) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(body));
}

function handle(req, res) {
  const route = routes.find((r) => r.method === req.method && r.path === req.url);
  if (!route) {
    res.writeHead(404).end();
    return;
  }
  const chunks = [];
  let size = 0;
  let rejected = false;
  req.on("data", (chunk) => {
    if (rejected) return;
    size += chunk.length;
    if (size > MAX_BODY_BYTES) {
      rejected = true;
      sendJson(res, 413, { error: "request body too large" });
      req.destroy();
      return;
    }
    chunks.push(chunk);
  });
  req.on("end", () => {
    if (rejected) return;
    const body = Buffer.concat(chunks).toString("utf8");
    let input;
    try {
      input = body ? JSON.parse(body) : {};
    } catch {
      sendJson(res, 400, { error: "invalid JSON body" });
      return;
    }
    const result = route.handler(input);
    sendJson(res, result.status, result.body);
  });
}

if (require.main === module) {
  http.createServer(handle).listen(process.env.PORT || 3000, "127.0.0.1");
}

module.exports = { handle, routes };
