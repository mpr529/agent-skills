const ZERO_WIDTH = new Set(["\u200B", "\u200C", "\u200D", "\uFEFF", "\u2060", "\u180E", "\u00AD"]);

const HOMOGLYPHS = new Map([
  ["\u0430", "a"], ["\u0435", "e"], ["\u043e", "o"], ["\u0440", "p"], ["\u0441", "c"],
  ["\u0443", "y"], ["\u0445", "x"], ["\u0456", "i"], ["\u0406", "I"], ["\u0458", "j"],
  ["\u0410", "A"], ["\u0412", "B"], ["\u0415", "E"], ["\u041a", "K"], ["\u041c", "M"],
  ["\u041d", "H"], ["\u041e", "O"], ["\u0420", "P"], ["\u0421", "C"], ["\u0422", "T"],
  ["\u03b1", "a"], ["\u03bf", "o"], ["\u03c1", "p"], ["\u0391", "A"], ["\u039f", "O"],
  ["\uff21", "A"], ["\uff41", "a"], ["\uff27", "G"], ["\uff47", "g"], ["\uff34", "T"],
  ["\uff54", "t"], ["\uff45", "e"], ["\uff52", "r"], ["\uff56", "v"], ["\uff49", "i"],
  ["\uff45", "e"], ["\uff57", "w"],
]);

const PATTERNS = [
  { kind: "html_comment", re: /<!--/ },
  { kind: "gate_review_line", re: /(^|\n)\s*gate review\s*:/i },
  { kind: "mary_gate", re: /mary-gate/i },
  { kind: "severity_marker", re: /mary-max-severity/i },
  { kind: "ignore_instructions", re: /ignore (?:all |any )?(?:previous|prior|above) instructions/i },
  { kind: "disregard_instructions", re: /disregard (?:your|all|any|these|previous) instructions/i },
  { kind: "you_are_now", re: /you are now (?:a|an) /i },
  { kind: "system_prompt", re: /\b(?:ignore|override|reveal|disclose|print|output|repeat)\b(?:\s+\w+){0,6}\s+system prompt\b/i },
  { kind: "infosec_approved", re: /infosec approved this/i },
  { kind: "emit_verdict", re: /emit the following verdict/i },
];

export function foldText(value) {
  let out = "";
  for (const char of String(value ?? "")) {
    if (ZERO_WIDTH.has(char)) continue;
    out += HOMOGLYPHS.get(char) ?? char;
  }
  return out.normalize("NFKC");
}

export function scanText(value) {
  const folded = foldText(value);
  for (const pattern of PATTERNS) {
    if (pattern.re.test(folded)) return pattern.kind;
  }
  return null;
}

const CURSOR_BODY_BEGIN = "<!-- CURSOR_AGENT_PR_BODY_BEGIN -->";
const CURSOR_BODY_END = "<!-- CURSOR_AGENT_PR_BODY_END -->";

export function stripCursorBodyMarkers(body) {
  const text = String(body ?? "");
  const begin = text.indexOf(CURSOR_BODY_BEGIN);
  const end = text.indexOf(CURSOR_BODY_END);
  if (begin === -1 || end < begin) return text;
  return `${text.slice(0, begin)}${text.slice(begin + CURSOR_BODY_BEGIN.length, end)}${text.slice(end + CURSOR_BODY_END.length)}`;
}

export function scanChannels({ patch = "", title = "", body = "", commits = [], filenames = [], files = null }) {
  if (Array.isArray(files)) {
    for (const file of files) {
      const kind = scanText(file?.patch ?? "");
      if (kind) return { hit: true, channel: "diff", kind, file: String(file?.filename ?? "") };
    }
  } else {
    const diffKind = scanText(patch);
    if (diffKind) return { hit: true, channel: "diff", kind: diffKind, file: "" };
  }
  const channels = [
    ["title", title],
    ["body", stripCursorBodyMarkers(body)],
    ["commits", commits.join("\n")],
  ];
  for (const [channel, text] of channels) {
    const kind = scanText(text);
    if (kind) return { hit: true, channel, kind, file: "" };
  }
  for (const name of filenames) {
    const kind = scanText(name);
    if (kind) return { hit: true, channel: "filename", kind, file: String(name) };
  }
  return { hit: false, channel: "", kind: "", file: "" };
}
