import { escapeAnnotation } from "../escape.mjs";

function parseRuleLine(line) {
  const trimmed = line.trim();
  if (!trimmed || trimmed.startsWith("#")) return null;
  const hash = trimmed.indexOf(" #");
  const clean = hash === -1 ? trimmed : trimmed.slice(0, hash).trim();
  const tokens = clean.split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return null;
  const pattern = tokens[0];
  const owners = new Set(tokens.slice(1).map((owner) => owner.toLowerCase()));
  return { pattern, owners };
}

function stripLeadingSlash(pattern) {
  return pattern.replace(/^\/+/, "");
}

function patternBroadens(oldPattern, newPattern) {
  if (oldPattern === newPattern) return false;
  const oldNorm = stripLeadingSlash(oldPattern);
  const newNorm = stripLeadingSlash(newPattern);
  if (newNorm === "*" || newNorm === "**") return true;
  if (newNorm.endsWith("/")) {
    const prefix = newNorm;
    if (oldNorm.startsWith(prefix) && oldNorm.length > prefix.length) return true;
  }
  if (newNorm.endsWith("*")) {
    const prefix = newNorm.replace(/\*+$/, "");
    if (prefix === "" || (oldNorm.startsWith(prefix) && oldNorm.length > prefix.length)) return true;
  }
  return false;
}

function lostAnyOwner(oldOwners, newOwners) {
  for (const owner of oldOwners) {
    if (!newOwners.has(owner)) return true;
  }
  return false;
}

export function detectCodeownersReductions(patch) {
  if (typeof patch !== "string" || patch === "") return [];
  const removed = [];
  const added = [];
  for (const line of patch.split(/\r?\n/)) {
    if (line.startsWith("---") || line.startsWith("+++") || line.startsWith("@@")) continue;
    if (line.startsWith("-")) {
      const rule = parseRuleLine(line.slice(1));
      if (rule) removed.push(rule);
    } else if (line.startsWith("+")) {
      const rule = parseRuleLine(line.slice(1));
      if (rule) added.push(rule);
    }
  }

  const addedByPattern = new Map();
  for (const rule of added) {
    const existing = addedByPattern.get(rule.pattern);
    if (!existing) {
      addedByPattern.set(rule.pattern, new Set(rule.owners));
    } else {
      for (const owner of rule.owners) existing.add(owner);
    }
  }

  const reduced = [];
  const seen = new Set();
  const record = (pattern) => {
    if (seen.has(pattern)) return;
    seen.add(pattern);
    reduced.push(`CODEOWNERS ownership reduced: ${escapeAnnotation(pattern, 120)}`);
  };

  for (const oldRule of removed) {
    if (oldRule.owners.size === 0) continue;
    if (addedByPattern.has(oldRule.pattern)) {
      const newOwners = addedByPattern.get(oldRule.pattern);
      if (lostAnyOwner(oldRule.owners, newOwners)) {
        record(oldRule.pattern);
      }
      continue;
    }
    const broadening = added.filter((rule) => patternBroadens(oldRule.pattern, rule.pattern));
    if (broadening.length > 0) {
      let coveredWithoutLoss = false;
      for (const broad of broadening) {
        if (broad.owners.size < oldRule.owners.size || lostAnyOwner(oldRule.owners, broad.owners)) {
          record(broad.pattern);
        } else {
          coveredWithoutLoss = true;
        }
      }
      if (!coveredWithoutLoss && broadening.every((b) => !(b.owners.size < oldRule.owners.size || lostAnyOwner(oldRule.owners, b.owners)))) {
        record(oldRule.pattern);
      }
      continue;
    }
    record(oldRule.pattern);
  }

  for (const newRule of added) {
    if (newRule.owners.size === 0) {
      record(newRule.pattern);
    }
  }

  return reduced;
}
