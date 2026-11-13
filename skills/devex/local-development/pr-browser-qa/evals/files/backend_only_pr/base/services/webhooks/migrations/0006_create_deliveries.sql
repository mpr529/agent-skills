CREATE TABLE webhook_deliveries (
  id UUID PRIMARY KEY,
  url TEXT NOT NULL,
  status TEXT NOT NULL
);
