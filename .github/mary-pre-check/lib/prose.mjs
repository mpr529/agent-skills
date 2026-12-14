import { SEVERITIES } from "./config.mjs";

const RANK = new Map(SEVERITIES.map((name, index) => [name, index]));

function isClosingFence(line, fenceChar, fenceLen) {
  const trimmed = line.trim();
  if (trimmed.length < fenceLen) return false;
  return trimmed.split("").every((char) => char === fenceChar);
}

function headerLines(reply) {
  const lines = String(reply).split("\n");
  const header = [];
  let inFence = false;
  let fenceChar = "";
  let fenceLen = 0;
  for (const line of lines) {
    if (!inFence) {
      const open = /^\s*(`{3,}|~{3,})/.exec(line);
      if (open) {
        inFence = true;
        fenceChar = open[1][0];
        fenceLen = open[1].length;
        continue;
      }
      const trimmed = line.trim();
      if (
        /^<details\b/i.test(trimmed) ||
        /^#{1,6}\s+Evidence\b/.test(trimmed) ||
        trimmed === "**Evidence**" ||
        trimmed.startsWith("<summary>Evidence")
      ) {
        break;
      }
      if (trimmed.startsWith(">")) continue;
      header.push(line);
    } else if (isClosingFence(line, fenceChar, fenceLen)) {
      inFence = false;
    }
  }
  return header;
}

export function headerSeverity(reply) {
  const header = headerLines(reply);
  const verdictLine = header.find((line) => line.trim().startsWith("**Verdict:"))
    ?? header.find((line) => line.trim() !== "")
    ?? "";
  const text = header.join("\n");
  let rank = 0;
  if (text.includes("Critical security risk")) rank = Math.max(rank, RANK.get("critical"));
  if (text.includes("High security risk")) rank = Math.max(rank, RANK.get("high"));
  if (verdictLine.includes("NOT OK")) rank = Math.max(rank, RANK.get("high"));
  if (/request changes/i.test(verdictLine)) rank = Math.max(rank, RANK.get("moderate"));
  return SEVERITIES[rank];
}

export function proseIsStricter(reply, maxSeverity) {
  const header = headerSeverity(reply);
  return RANK.get(header) > RANK.get(maxSeverity);
}
