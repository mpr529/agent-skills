import fs from "node:fs";

for (const file of [
  process.env.MARY_REPLY_FILE,
  process.env.MARY_NONCE_FILE,
  process.env.MARY_MESSAGE_FILE,
  process.env.MARY_SESSION_FILE,
  process.env.MARY_DELIVERY_FILE,
]) {
  if (file) fs.rmSync(file, { force: true });
}
