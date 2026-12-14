import { randomBytes } from "node:crypto";
import { createRequire } from "node:module";

import { STATUS_REASON_MAX, SUMMARY_MAX_BYTES, TITLE_MAX } from "./lib/config.mjs";

const require = createRequire(import.meta.url);
const escapeHtmlText = require("./vendor/escape-html/index.js");

const MARKDOWN = new Set("\\`*_{}[]()#+-.!|~>".split(""));

export function neutralizeCommands(value) {
  return String(value).replaceAll("::", ":\u200b:");
}

export function escapeAnnotation(value, max = 200) {
  const escaped = String(value ?? "")
    .replaceAll("%", "%25")
    .replaceAll("\r", "%0D")
    .replaceAll("\n", "%0A")
    .replaceAll("::", ":\u200b:");
  if (escaped.length <= max) return escaped;
  return `${escaped.slice(0, max)}...`;
}

export function escapeHtml(value) {
  return escapeHtmlText(String(value));
}

export function escapeMarkdown(value) {
  let out = "";
  for (const char of String(value)) out += MARKDOWN.has(char) ? `\\${char}` : char;
  return out;
}

export function stripNewlines(value) {
  return String(value).replace(/[\r\n]+/g, " ");
}

export function capText(value, max) {
  const text = String(value);
  return text.length > max ? text.slice(0, max) : text;
}

export function presentField(value, max) {
  const capped = capText(stripNewlines(value), max);
  return escapeMarkdown(escapeHtml(neutralizeCommands(capped)));
}

export function presentTitle(value) {
  return presentField(value, TITLE_MAX);
}

export function presentReason(value) {
  return presentField(value, STATUS_REASON_MAX);
}

export function capSummary(value) {
  const text = String(value);
  if (Buffer.byteLength(text) <= SUMMARY_MAX_BYTES) return text;
  let out = "";
  for (const char of text) {
    if (Buffer.byteLength(out + char) > SUMMARY_MAX_BYTES) break;
    out += char;
  }
  return out;
}

export function wrapStopCommands(value) {
  const token = randomBytes(16).toString("hex");
  const body = neutralizeCommands(String(value));
  return `::stop-commands::${token}\n${body}\n::${token}::`;
}
