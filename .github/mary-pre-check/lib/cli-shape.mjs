function errorOf(value) {
  if (!value || typeof value !== "object") return null;
  const error = value.error;
  if (!error || typeof error !== "object") return null;
  return error;
}

function parseJson(stdout) {
  try {
    return JSON.parse(String(stdout ?? ""));
  } catch {
    return null;
  }
}

export function readCliErrorCode(stdout) {
  const error = errorOf(parseJson(stdout));
  const code = error?.code;
  return typeof code === "string" ? code : "";
}

export const DELIVERY_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
export const SESSION_ID_RE = /^ses_[A-Za-z0-9_-]{1,128}$/;
const DELIVERY_MESSAGE_RE = /^Delivery (\S+) (?:was \w+; it reached no session|has no session yet)\.$/;

// The CLI names the delivery in error.details.deliveryId on a pending wait,
// and only in error.message when the delivery was skipped or failed.
export function readCliErrorDetail(stdout) {
  const error = errorOf(parseJson(stdout));
  const message = typeof error?.message === "string" ? error.message : "";
  const fromDetails = error?.details?.deliveryId;
  const fromMessage = DELIVERY_MESSAGE_RE.exec(message)?.[1];
  const candidate = typeof fromDetails === "string" ? fromDetails : fromMessage ?? "";
  return { message, deliveryId: DELIVERY_ID_RE.test(candidate) ? candidate : "" };
}

export function classifyCliError(stdout, exitCode) {
  const error = errorOf(parseJson(stdout));
  const message = String(error?.message ?? "");
  const code = String(error?.code ?? "");
  if (code === "rate_limited" || /\(429\)/.test(message)) return "http_429";
  if (/\(402\)/.test(message)) return "http_402";
  if (/was skipped\b/.test(message)) return "delivery_skipped";
  if (/was failed\b/.test(message)) return "delivery_failed";
  if (code === "pending" || exitCode === 3) return "timeout";
  if (exitCode !== 0) return "cli_exit";
  return "unrecognised_cli_shape";
}

export function readCreateResult(stdout, exitCode) {
  if (exitCode !== 0) return { ok: false, reason: classifyCliError(stdout, exitCode) };
  let parsed;
  try {
    parsed = JSON.parse(String(stdout ?? ""));
  } catch {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  if (parsed.error) return { ok: false, reason: classifyCliError(stdout, exitCode) };
  if (typeof parsed.deliveryId !== "string" || parsed.deliveryId === "") {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  if (parsed.sessionMode !== "event" && parsed.sessionMode !== "continuation") {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  const deliveryId = DELIVERY_ID_RE.test(parsed.deliveryId) ? parsed.deliveryId : "";
  if (typeof parsed.sessionId !== "string" || parsed.sessionId === "") {
    return deliveryId === ""
      ? { ok: false, reason: "no_final_message" }
      : { ok: false, reason: "no_final_message", deliveryId };
  }
  const result = { ok: true, sessionId: parsed.sessionId, message: null };
  if (deliveryId !== "") result.deliveryId = deliveryId;
  return result;
}

export function readEventsResult(stdout, exitCode) {
  if (exitCode !== 0) return { ok: false, reason: classifyCliError(stdout, exitCode) };
  let parsed;
  try {
    parsed = JSON.parse(String(stdout ?? ""));
  } catch {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  if (typeof parsed.sessionId !== "string" || !Array.isArray(parsed.events)) {
    return { ok: false, reason: "unrecognised_cli_shape" };
  }
  let message = null;
  let failed = false;
  for (const event of parsed.events) {
    if (!event || typeof event !== "object" || Array.isArray(event)) {
      return { ok: false, reason: "unrecognised_cli_shape" };
    }
    if (event.type === "turn.completed") {
      const data = event.data;
      if (!data || typeof data !== "object" || typeof data.result !== "string") {
        return { ok: false, reason: "unrecognised_cli_shape" };
      }
      message = data.result;
      failed = false;
    } else if (event.type === "turn.failed") {
      failed = true;
    }
  }
  if (message === null) {
    return { ok: false, reason: failed ? "delivery_failed" : "no_final_message" };
  }
  return { ok: true, message };
}
