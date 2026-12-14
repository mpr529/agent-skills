const PATTERNS = [
  /AKIA[0-9A-Z]{16}/,
  /ASIA[0-9A-Z]{16}/,
  /ghp_[A-Za-z0-9]{20,}/,
  /github_pat_[A-Za-z0-9_]{20,}/,
  /gho_[A-Za-z0-9]{20,}/,
  /xox[abp]-[A-Za-z0-9-]{10,}/,
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/,
  /eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/,
  /\bsk-[A-Za-z0-9]{20,}\b/,
  /(?:api[_-]?key|apikey)['"\s:=]{1,8}[A-Za-z0-9_\-]{16,}/i,
];

export function findSecret(value) {
  const text = String(value ?? "");
  return PATTERNS.some((pattern) => pattern.test(text));
}
