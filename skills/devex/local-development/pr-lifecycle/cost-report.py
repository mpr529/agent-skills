#!/usr/bin/env python3
"""Build the pr-lifecycle `09-cost` artifact from Claude Code transcripts (stdlib only).

Usage:
  cost-report.py --session <session>.jsonl --rates <card>.json
                 [--subagents <session>/subagents] [--overrides overrides.json]
                 [--title QAF-1234] [--tier standard] [--cache-write auto|5m]
                 [--mixed split|dominant] [--json] [--verbose]
  cost-report.py --unknown-reason "no Claude Code transcript" [--title QAF-1234] [--json]
  cost-report.py --usage-source cursor --cursor-usage <usage>.json [--title QAF-1234] [--json]

Prints the 09-cost markdown on stdout (or per-group totals as JSON with --json).
--unknown-reason writes the stage for runs where cost cannot be computed (no
transcript, no rates, script error): Tokens / Cost `unknown` plus a `**Reason:**`
line, so 09-cost is always written and never silently skipped.
--verbose prints one TSV line per orchestrator API response to stderr
(timestamp, group, cost, output tokens, calls) so the attribution can be checked.

USAGE SOURCES (--usage-source)
  claude-transcript (default)  Everything below: Claude Code transcripts priced at list rates.
  cursor                       Usage already fetched from Cursor (see fetch-cursor-usage.py), read
                               from --cursor-usage. No network, no keys here. Accepted shapes:
                                 {"cloud": {"agentId": "bc-...", "totalUsage": {...}, "runs": [...]},
                                  "events": [<usageEvents items>], "window": {"since": ms, "until": ms}}
                               or a bare Get Agent Usage response (`totalUsage`/`runs`) or a bare
                               /teams/filtered-usage-events response (`usageEvents`).
                               Never mixed with list-price estimates: one row per source, each labeled
                               with its basis. Cloud Agent usage is tokens only. Local-session events
                               use Cursor's own `chargedCents` ("Cursor-reported") and are attributed
                               by time window only (hourly aggregation, may lag): "window-attributed,
                               approximate". No group split (no transcript to classify).

GROUPS
  core     Core work: dispatch analysis, ticket, plan drafting, implementation,
           CI, PR description.
  quality  Quality gates: plan review + verifiers, simplify, code-review rounds
           (agents and inline skeptic reviews), fixes for review findings, QA.
           These would exist without an audit trail.
  audit    Audit recording: artifact uploads to ai-sdlc-artifacts, README
           rewrites, usage/cost tracking (transcript reads, fetch-prices.py,
           cost-report.py, 09-cost generation). "Audit overhead" means this
           group only.
  skilldev Skill development: editing or syncing the skills themselves
           (~/.claude/skills, ~/.claude/commands, agent-skills, this script)
           and the agents that do it. Not work for the PR: excluded from the
           breakdown entirely; 09-cost shows only a one-line footnote total.
  Everything else done in the session for the PR counts in the PR total
  (core + quality + audit), including QA test PRs, consuming-repo checks,
  description syncs and memory notes.

UNITS AND DEDUPE
  A "turn" is one assistant API response. Transcript lines that share a
  message id (or requestId when the id is missing) are one response; its usage
  is counted once (the line with the largest output_tokens wins).

ATTRIBUTION (orchestrator session), evaluated per response:
  1. A response's prompt segment starts at the latest real user prompt (text,
     not a tool result). The segment's default group comes from PROMPT_RULES
     (first regex match on the prompt text). "inherit" keeps the previous
     segment's default; so does an unmatched prompt shorter than
     SHORT_PROMPT_INHERIT chars ("yes", "keep going"); empty prompts are skipped. Subagent hand-backs / task notifications
     (`agent-message from="<id>"`, `<task-id><id>`) take that subagent's group.
     No match -> PROMPT_DEFAULT.
  2. Each tool call is classified: Agent calls by AGENT_RULES on the
     description; every other call by CALL_RULES on "<Tool> <json input>"
     (first match wins). An unmatched call takes the segment default.
  3. A response with no tool calls takes the group of the previous response in
     the same segment (it reacts to that tool result), else the segment default.
  4. Mixed responses (calls in more than one group), --mixed:
       split    (default) cost and tokens are split across groups in
                proportion to the serialized size of each group's tool inputs
                (a proxy for the output tokens spent writing them).
       dominant the group with the largest tool-input size takes the whole
                response; a tie goes to the non-audit group.
  5. Overrides (JSON, --overrides) win over everything:
       {"prompt_overrides": [{"at": "<prompt timestamp prefix>", "group": g}],
        "turn_overrides":   [{"from": ts, "to": ts, "group": g}],   # inclusive
        "agent_overrides":  {"<agent id>": {"group": g, "note": "..."}},
        "stages":           [{"row": "03 — Plan", "from": ts, "to": ts,
                              "agents": ["<description regex>"]}],
                              # or "windows": [[from, to], ...] instead of from/to;
                              # "agents_in_window": true also counts subagents that started in a window
        "rules": {"PROMPT_RULES": [...], "CALL_RULES": [...], ...}}  # replace defaults
     Timestamps compare as ISO strings (UTC, `2026-10-01T14:25:32`).
  Subagents: group from agent_overrides, else AGENT_RULES on the
  `.meta.json` description, else AGENT_DEFAULT.

OUTPUT TOKENS
  Subagent transcripts log each response mid-stream (stop_reason null), so
  output_tokens is a stream-start value (often single digits). For those
  responses output = max(logged, visible chars x R), where R is the session's
  observed output-tokens-per-char over finalized responses (thinking included,
  since thinking text is redacted). --subagent-output recorded disables this.

PRICING
  Rates from the daily card (fetch-prices.py JSON): model looked up by longest
  slug prefix, tier --tier (default standard). Cache writes use the per-message
  `cache_creation` split (5m vs 1h rates) when present (--cache-write auto),
  or all at the 5m rate (--cache-write 5m). Unpriced models get tokens only.
  Figures are list-price estimates; they ignore discounts.
"""
import argparse, glob, json, os, re, sys

GROUPS = ["core", "quality", "audit", "skilldev"]
PR_GROUPS = ("core", "quality", "audit")
LABEL = {"core": "Core work", "quality": "Quality gates",
         "audit": "Audit recording", "skilldev": "Skill development (excluded)"}

PROMPT_RULES = [
    ["inherit", r"^This session is being continued|^\[Image"],
    ["quality", r"^Base directory for this skill: \S*/(pr-prepare|pr-qa|simplify)\b"],
    ["core", r"^Base directory for this skill: \S*/(pr-lifecycle|pr-description-sync|jira-ticket)\b|^<command-message>pr-description-sync|^The user wants to create a Jira ticket"],
    ["quality", r"^Review ONLY the changes|skeptic-review|external (code )?review|plan reviews?\b.*(keep going|another round)"],
    ["skilldev", r"\b(update|fix|edit|change|sync|add)\b[^\n]{0,80}(/pr-[a-z-]+ skill|\bskills?\b|agent-skills?)|agent-skills? PR|make it so the skill|skills? (all )?updated|\bpr for /[a-z-]+"],
    ["audit", r"\breadme\b|(?:07|09)-cost|ai-sdlc-artifacts|\bcosts?\b|pricing|rate card"],
    ["core", r"\bPR #?\d+\b"],
]
PROMPT_DEFAULT = "core"
SHORT_PROMPT_INHERIT = 60  # an unmatched prompt shorter than this ("yes", "keep going") keeps the previous default

AGENT_RULES = [
    ["skilldev", r"\bskills?\b|cost tracking"],
    ["audit", r"artifact|README|audit trail"],
    ["quality", r"review|verif|critique|simplify|skeptic|\bQA\b"],
    ["core", r"implement"],
]
AGENT_DEFAULT = "core"

CALL_RULES = [
    ["skilldev", r"^(Edit|Write|NotebookEdit) .*\"file_path\": \"[^\"]*/\.claude/(skills|commands)/|cd (~|/Users/[^/\s]+)/\.claude/skills\b"],
    ["audit", r"curl[^\n]*(/s/ai-sdlc-artifacts|\$\{?(B|U|BASE|BASE_URL)\b)|post_artifact|\bpost\s*\(\)\s*\{"],
    ["skilldev", r"agent-skills"],
    ["audit", r"python3?\s+\S*(fetch-prices|cost-report)\.py"],
    ["audit", r"\.claude/projects/[^\s\"']*(\.jsonl|/subagents)"],
    ["quality", r"^Skill .*\"skill\": \"(skeptic-review(-deep)?|code-review|simplify|pr-prepare|pr-qa)\""],
    ["core", r"^Skill .*\"skill\": \"(jira-ticket|pr-lifecycle|pr-description-sync)\""],
    ["quality", r"^AskUserQuestion .*Plan (gate|review)"],
]


def first_match(rules, text, default=None):
    for g, rx in rules:
        if re.search(rx, text, re.I | re.S):
            return g
    return default


def load_jsonl(path):
    out = []
    with open(path) as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    return out


def user_texts(d):
    c = d.get("message", {}).get("content")
    if isinstance(c, str):
        return [c]
    return [b.get("text", "") for b in (c or []) if isinstance(b, dict) and b.get("type") == "text"]


def responses(entries):
    """Ordered events: ('prompt', ts, text) and deduped ('resp', rec)."""
    seen, events = {}, []
    for d in entries:
        t = d.get("type")
        if t == "user":
            for txt in user_texts(d):
                events.append(("prompt", d.get("timestamp", ""), txt))
        elif t == "assistant":
            m = d.get("message", {})
            key = m.get("id") or d.get("requestId") or id(d)
            u = m.get("usage") or {}
            rec = seen.get(key)
            if rec is None:
                rec = seen[key] = {"id": key, "ts": d.get("timestamp", ""), "model": m.get("model", ""),
                                   "usage": u, "calls": [], "call_ids": set(), "block_keys": set(), "final": False, "chars": 0}
                events.append(("resp", rec))
            elif (u.get("output_tokens") or 0) > (rec["usage"].get("output_tokens") or 0):
                rec["usage"] = u
            rec["final"] = rec["final"] or m.get("stop_reason") is not None
            for b in m.get("content") or []:
                if isinstance(b, dict):
                    # a replayed/duplicated line must not count its content twice
                    bk = ("id", b.get("id")) if b.get("type") == "tool_use" else (
                        b.get("type"), b.get("text") or b.get("thinking") or "")
                    if bk in rec["block_keys"]:
                        continue
                    rec["block_keys"].add(bk)
                    rec["chars"] += len(b.get("text") or b.get("thinking") or "") + (
                        len(json.dumps(b.get("input"), ensure_ascii=False)) if b.get("type") == "tool_use" else 0)
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") not in rec["call_ids"]:
                    rec["call_ids"].add(b.get("id"))
                    rec["calls"].append((b.get("name", ""), b.get("input") or {}))
    return events


OUT_PER_CHAR = {"ratio": 0.3}  # replaced at runtime by the session's observed ratio


def tokens(rec, cache_mode, estimate_output=True):
    """Token split for one response. Responses logged mid-stream (no stop_reason; subagent
    transcripts do this) carry a stream-start output_tokens value, so their output is
    estimated from visible content size x the session's observed output-tokens-per-char."""
    u = rec["usage"]
    out = u.get("output_tokens") or 0
    if estimate_output and not rec.get("final") and rec.get("chars"):
        out = max(out, int(round(rec["chars"] * OUT_PER_CHAR["ratio"])))
    cc = u.get("cache_creation") or {}
    cw = u.get("cache_creation_input_tokens") or 0
    w1 = (cc.get("ephemeral_1h_input_tokens") or 0) if cache_mode == "auto" else 0
    return {"input": u.get("input_tokens") or 0, "output": out,
            "cache_read": u.get("cache_read_input_tokens") or 0,
            "cache_write_5m": cw - w1, "cache_write_1h": w1}


TK = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"]
MAX_RATE = 1000.0  # USD per 1M tokens; anything above (or <= 0, or non-numeric) is not a plausible list price


def card_problems(card):
    """Return a list of problems with a rate card; empty means usable.

    The shared `_shared/0/{date}` slot is writable by anyone with the artifacts API key, so a
    card is checked before use: every rate must be a number with 0 < rate <= MAX_RATE.
    One bad value rejects the whole card (callers then try the next newest card, else tokens only).
    """
    if not isinstance(card, dict) or not isinstance(card.get("models"), dict) or not card["models"]:
        return ["no models"]
    out = []
    for m, tiers in card["models"].items():
        if not isinstance(tiers, dict) or not tiers:
            out.append("%s: no tiers" % m)
            continue
        for tier, rates in tiers.items():
            if not isinstance(rates, dict):
                out.append("%s/%s: not an object" % (m, tier))
                continue
            for k, v in rates.items():
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 < v <= MAX_RATE):
                    out.append("%s/%s/%s: implausible rate %r" % (m, tier, k, v))
    return out


def apply_model_prices(card, mp, tier):
    """Overlay user-configured per-model prices onto a card (a copy). A model entry that is
    incomplete or out of bounds is skipped with a warning, never half-used."""
    card = json.loads(json.dumps(card))
    card.setdefault("models", {})
    for m, r in (mp or {}).items():
        keys = ("input", "output", "cache_read", "cache_write")
        if not isinstance(r, dict) or any(isinstance(r.get(k), bool) or not isinstance(r.get(k), (int, float))
                                           or not (0 < r[k] <= MAX_RATE) for k in keys):
            sys.stderr.write("model_prices[%s] ignored: need numeric input, output, cache_read, cache_write in (0, %g]\n" % (m, MAX_RATE))
            continue
        card["models"][m] = {tier: {"input": r["input"], "output": r["output"], "cache_read": r["cache_read"],
                                    "cache_write_5m": r["cache_write"], "cache_write_1h": r["cache_write"]}}
    return card


class Pricer:
    def __init__(self, card, tier):
        self.card, self.tier = card or {}, tier

    def rates(self, model):
        models = self.card.get("models", {})
        best = max((k for k in models if model.startswith(k)), key=len, default=None)
        r = models.get(best, {}).get(self.tier) if best else None
        return r if r and all(k in r for k in ("input", "output", "cache_read", "cache_write_5m")) else None

    def cost(self, model, t):
        r = self.rates(model)
        if r is None:
            return None
        return (t["input"] * r["input"] + t["output"] * r["output"] + t["cache_read"] * r["cache_read"]
                + t["cache_write_5m"] * r["cache_write_5m"]
                + t["cache_write_1h"] * r.get("cache_write_1h", r["cache_write_5m"])) / 1e6


def acc_new():
    return {"turns": 0.0, **{k: 0.0 for k in TK}, "cost": 0.0, "unpriced": 0}


def acc_add(a, t, cost, frac=1.0, turns=1.0):
    a["turns"] += turns * frac
    for k in TK:
        a[k] += t[k] * frac
    if cost is None:
        a["unpriced"] += 1
    else:
        a["cost"] += cost * frac


def attribute_session(events, rules, ov, agent_group, mixed):
    """Yield (rec, {group: fraction}, reason) per response."""
    seg_default, prev_default, prev_group = rules["PROMPT_DEFAULT"], rules["PROMPT_DEFAULT"], None
    p_ov = ov.get("prompt_overrides", [])
    t_ov = ov.get("turn_overrides", [])
    out = []
    for ev in events:
        if ev[0] == "prompt":
            _, ts, text = ev
            g = next((o["group"] for o in p_ov if ts.startswith(o["at"])), None)
            reason = "prompt override" if g else None
            if g is None:
                m = re.search(r'agent-message from="(\w+)"|<task-id>(\w+)</task-id>', text)
                aid = m and (m.group(1) or m.group(2))
                if aid and aid in agent_group:
                    g, reason = agent_group[aid], "hand-back from agent-%s" % aid
                elif aid:
                    g, reason = "inherit", "task notification"
            if g is None and not text.strip():
                continue
            if g is None:
                g = first_match(rules["PROMPT_RULES"], text)
                if g is None:
                    g = "inherit" if len(text.strip()) < rules["SHORT_PROMPT_INHERIT"] else rules["PROMPT_DEFAULT"]
                reason = "prompt rule"
            seg_default = prev_default if g == "inherit" else g
            prev_default, prev_group = seg_default, None
            continue
        rec = ev[1]
        weights, why = {}, []
        for name, inp in rec["calls"]:
            s = json.dumps(inp, ensure_ascii=False)
            if name == "Agent":
                g = first_match(rules["AGENT_RULES"], inp.get("description", ""), rules["AGENT_DEFAULT"])
                why.append("Agent(%s)->%s" % (inp.get("description", ""), g))
            else:
                g = first_match(rules["CALL_RULES"], name + " " + s)
                why.append("%s->%s" % (name, g or "default:" + seg_default))
                g = g or seg_default
            weights[g] = weights.get(g, 0) + max(len(s), 1)
        if not weights:
            weights = {prev_group or seg_default: 1}
            why.append("no tool calls -> " + ("previous response" if prev_group else "segment default"))
        o = next((o for o in t_ov if o["from"] <= rec["ts"][:len(o["from"])] and rec["ts"][:len(o["to"])] <= o["to"]), None)
        if o:
            weights, why = {o["group"]: 1}, why + ["turn override"]
        total = float(sum(weights.values()))
        if mixed == "dominant" and len(weights) > 1:
            top = max(weights.values())
            tied = [g for g in GROUPS if weights.get(g) == top]
            win = next((g for g in tied if g != "audit"), tied[0])
            fr = {win: 1.0}
        else:
            fr = {g: w / total for g, w in weights.items()}
        prev_group = max(fr, key=fr.get)
        out.append((rec, fr, "; ".join(why)))
    return out


def fmt_n(x):
    return "{:,}".format(int(round(x)))


def fmt_c(a):
    if a["unpriced"] and not a["cost"]:
        return "n/a"
    return "$%.2f%s" % (a["cost"], " (+unpriced)" if a["unpriced"] else "")


def inc(a):
    return a["input"] + a["cache_read"] + a["cache_write_5m"] + a["cache_write_1h"]


def unknown_report(reason, title="", as_json=False):
    """09-cost for a run whose cost cannot be computed: explicit unknowns plus the reason."""
    reason = " ".join((reason or "").split()) or "unspecified"
    if as_json:
        return json.dumps({"unknown": True, "reason": reason, "pr_total_cost": None, "tokens": None,
                           "groups": {}, "subagents": [], "stages": []}, indent=1)
    return "\n".join([
        "# Cost%s" % (" — " + title if title else ""), "",
        "**Tokens:** unknown", "**Cost:** unknown", "**Reason:** %s" % reason, "",
        "Cost could not be computed for this run, so no figures are shown (none are estimated). "
        "Generated by `cost-report.py --unknown-reason`."])

CURSOR_TK = ("inputTokens", "outputTokens", "cacheWriteTokens", "cacheReadTokens")
CLOUD_BASIS = "Cursor Get Agent Usage, tokens only (cost not reported by this endpoint)"
LOCAL_BASIS = "window-attributed, approximate"


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def _tok(u):
    u = u if isinstance(u, dict) else {}
    return {k: _num(u.get(k)) or 0 for k in CURSOR_TK}


def _ts_ms(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def cursor_normalize(raw):
    """Accept the normalized file or a bare API response; return {cloud: [..], events: [..], window: {}}."""
    if not isinstance(raw, dict):
        raise ValueError("cursor usage file must be a JSON object")
    cloud = raw.get("cloud")
    cloud = [cloud] if isinstance(cloud, dict) else (cloud if isinstance(cloud, list) else [])
    if "totalUsage" in raw or "runs" in raw:
        cloud = cloud + [{"agentId": raw.get("agentId") or "unknown", "totalUsage": raw.get("totalUsage"), "runs": raw.get("runs")}]
    events = raw.get("events") if isinstance(raw.get("events"), list) else raw.get("usageEvents")
    events = [e for e in (events or []) if isinstance(e, dict)]
    return {"cloud": [c for c in cloud if isinstance(c, dict)], "events": events,
            "window": raw.get("window") if isinstance(raw.get("window"), dict) else {}}


def cursor_summary(raw):
    """Per-source rows. Cloud rows: tokens only. Local row: Cursor-reported chargedCents when present."""
    d = cursor_normalize(raw)
    rows, notes = [], []
    agent_ids = set()
    for c in d["cloud"]:
        aid = str(c.get("agentId") or "unknown")
        agent_ids.add(aid)
        tu = c.get("totalUsage")
        if not isinstance(tu, dict):
            tu = {k: sum(_tok(r.get("usage"))[k] for r in (c.get("runs") or []) if isinstance(r, dict)) for k in CURSOR_TK}
        t = _tok(tu)
        rows.append({"kind": "cursor-cloud", "label": "Cursor Cloud Agent %s" % aid, "tokens": t,
                     "total_tokens": sum(t.values()), "runs": len(c.get("runs") or []), "cost_usd": None,
                     "cost_basis": None, "basis": CLOUD_BASIS})
    win = d["window"]
    lo, hi = _ts_ms(win.get("since")), _ts_ms(win.get("until"))
    local, dup, other, outside = [], 0, set(), 0
    for e in d["events"]:
        cid = e.get("cloudAgentId")
        if cid:
            if cid in agent_ids:
                dup += 1
            else:
                other.add(cid)
            continue
        ts = _ts_ms(e.get("timestamp"))
        if ts is not None and ((lo is not None and ts < lo) or (hi is not None and ts > hi)):
            outside += 1
            continue
        local.append(e)
    if dup:
        notes.append("%d usage events for Cloud Agent run(s) already counted from Get Agent Usage were ignored." % dup)
    if other:
        notes.append("%d usage events belong to other cloud agent run(s) and were excluded." % sum(1 for e in d["events"] if e.get("cloudAgentId") in other))
    if outside:
        notes.append("%d usage events fell outside the window and were excluded." % outside)
    if local:
        by_model = {}
        for e in local:
            m = by_model.setdefault(str(e.get("model") or "unknown"), {"events": 0, "priced": 0, "cents": 0.0, **{k: 0 for k in CURSOR_TK}})
            m["events"] += 1
            for k, v in _tok(e.get("tokenUsage")).items():
                m[k] += v
            cc = _num(e.get("chargedCents"))
            if cc is not None:
                m["priced"] += 1
                m["cents"] += cc
        t = {k: sum(m[k] for m in by_model.values()) for k in CURSOR_TK}
        n, p = len(local), sum(m["priced"] for m in by_model.values())
        rows.append({"kind": "cursor-local", "label": "Cursor local sessions", "tokens": t, "total_tokens": sum(t.values()),
                     "events": n, "events_priced": p,
                     "cost_usd": round(sum(m["cents"] for m in by_model.values()) / 100.0, 4) if p else None,
                     "cost_basis": "Cursor-reported" if p else None, "basis": LOCAL_BASIS,
                     "models": {k: dict(v, cost_usd=round(v["cents"] / 100.0, 4) if v["priced"] else None) for k, v in sorted(by_model.items())}})
    return {"rows": rows, "notes": notes, "window": win}


def _cursor_cost(r):
    if r["cost_usd"] is None:
        return "n/a (tokens only)"
    part = "" if r["events_priced"] == r["events"] else ", %d of %d events; the rest tokens only" % (r["events_priced"], r["events"])
    return "$%.2f (Cursor-reported%s)" % (r["cost_usd"], part)


def cursor_total_line(rows):
    """One README `Total:` line; each source keeps its own basis and dollars are never summed across bases."""
    if not rows:
        return None
    parts = []
    for r in rows:
        who = "cloud agent" if r["kind"] == "cursor-cloud" else "local"
        s = "%s %s tokens" % (who, fmt_n(r["total_tokens"]))
        if r["cost_usd"] is not None:
            s += ", $%.2f Cursor-reported" % r["cost_usd"]
        if r["kind"] == "cursor-local":
            s += " (%s)" % LOCAL_BASIS
        parts.append(s)
    return "; ".join(parts)


def cursor_report(raw, title="", as_json=False):
    sm = cursor_summary(raw)
    rows = sm["rows"]
    if as_json:
        return json.dumps({"source": "cursor", "rows": rows, "notes": sm["notes"], "total_line": cursor_total_line(rows),
                           "total_tokens": sum(r["total_tokens"] for r in rows)}, indent=1)
    L = ["# Cost%s" % (" — " + title if title else ""), "",
         "**Source:** Cursor (`--usage-source cursor`). Each source below is shown with its own basis. These are "
         "**not** Bedrock list-price estimates, and dollar figures from different bases are never added together. "
         "No Core / Quality / Audit split: there is no transcript to classify. Generated by `cost-report.py`.", ""]
    if not rows:
        L += ["**Tokens:** unknown", "**Cost:** unknown", "**Reason:** no Cursor usage found in the file", ""]
        return "\n".join(L)
    L += ["## By source", "", "| Source | Tokens | Cost | Basis |", "|--------|--------|------|-------|"]
    for r in rows:
        L.append("| %s | %s | %s | %s |" % (r["label"], fmt_n(r["total_tokens"]),
                                            "n/a (tokens only)" if r["kind"] == "cursor-cloud" else _cursor_cost(r), r["basis"]))
    L.append("")
    for r in rows:
        t = r["tokens"]
        if r["kind"] == "cursor-cloud":
            L += ["## %s" % r["label"], "", "Basis: %s." % r["basis"], "",
                  "| Input | Output | Cache write | Cache read | Total |", "|-------|--------|-------------|------------|-------|",
                  "| %s | %s | %s | %s | %s |" % (fmt_n(t["inputTokens"]), fmt_n(t["outputTokens"]), fmt_n(t["cacheWriteTokens"]),
                                                 fmt_n(t["cacheReadTokens"]), fmt_n(r["total_tokens"])), ""]
        else:
            L += ["## Cursor local sessions (%s)" % LOCAL_BASIS, "",
                  "Attributed by time window and user only, from Cursor's admin usage events, which are aggregated "
                  "hourly and may lag, so this can include other Cursor work in the window or miss the latest hour. "
                  "Cost is the `chargedCents` Cursor reported (Cursor-reported), not an estimate.", "",
                  "| Model | Events | Input | Output | Cache write | Cache read | Cost |", "|-------|--------|-------|--------|-------------|------------|------|"]
            for m, v in r["models"].items():
                c = "n/a (tokens only)" if v["cost_usd"] is None else "$%.2f (Cursor-reported)" % v["cost_usd"]
                L.append("| %s | %s | %s | %s | %s | %s | %s |" % (m, v["events"], fmt_n(v["inputTokens"]), fmt_n(v["outputTokens"]),
                                                                  fmt_n(v["cacheWriteTokens"]), fmt_n(v["cacheReadTokens"]), c))
            L.append("")
    for n in sm["notes"]:
        L.append("- " + n)
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--session")
    ap.add_argument("--subagents")
    ap.add_argument("--rates")
    ap.add_argument("--model-prices", metavar="JSON",
                    help="per-model overrides (user config model_prices): {model: {input, output, cache_read, cache_write}}, USD per 1M tokens")
    ap.add_argument("--check-rates", metavar="CARD", help="validate a rate card and exit 0 (usable) or 1 (reject)")
    ap.add_argument("--overrides")
    ap.add_argument("--title", default="")
    ap.add_argument("--tier", default="standard")
    ap.add_argument("--cache-write", choices=["auto", "5m"], default="auto")
    ap.add_argument("--mixed", choices=["split", "dominant"], default="split")
    ap.add_argument("--subagent-output", choices=["estimate", "recorded"], default="estimate",
                    help="estimate output tokens for responses logged mid-stream (default) or use the logged value")
    ap.add_argument("--unknown-reason", metavar="TEXT",
                    help="emit the 'unknown' 09-cost stage with this reason (no session or rates needed)")
    ap.add_argument("--usage-source", choices=["claude-transcript", "cursor"], default="claude-transcript",
                    help="where usage comes from (default claude-transcript)")
    ap.add_argument("--cursor-usage", metavar="JSON", help="usage fetched from Cursor (see fetch-cursor-usage.py); with --usage-source cursor")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    if a.unknown_reason is not None:
        print(unknown_report(a.unknown_reason, a.title, a.json))
        return
    if a.usage_source == "cursor":
        if not a.cursor_usage:
            ap.error("--usage-source cursor requires --cursor-usage")
        try:
            print(cursor_report(json.load(open(a.cursor_usage)), a.title, a.json))
        except (OSError, ValueError) as e:
            sys.stderr.write("cursor usage file unusable: %s\n" % e)
            sys.exit(1)
        return
    if a.check_rates:
        try:
            bad = card_problems(json.load(open(a.check_rates)))
        except (OSError, ValueError) as e:
            bad = [str(e)]
        for b in bad[:5]:
            sys.stderr.write(b + "\n")
        sys.exit(1 if bad else 0)
    if not a.session or not (a.rates or a.model_prices):
        ap.error("--session and --rates (or --model-prices) are required")

    ov = json.load(open(a.overrides)) if a.overrides else {}
    rules = {"PROMPT_RULES": PROMPT_RULES, "PROMPT_DEFAULT": PROMPT_DEFAULT, "AGENT_RULES": AGENT_RULES,
             "AGENT_DEFAULT": AGENT_DEFAULT, "CALL_RULES": CALL_RULES,
             "SHORT_PROMPT_INHERIT": SHORT_PROMPT_INHERIT}
    rules.update(ov.get("rules", {}))
    card = json.load(open(a.rates)) if a.rates else {"models": {}}
    bad = card_problems(card) if a.rates else []
    if bad:
        sys.stderr.write("rate card rejected (%s); reporting tokens only\n" % "; ".join(bad[:3]))
        card = {"models": {}}
    if a.model_prices:
        card = apply_model_prices(card, json.load(open(a.model_prices)), a.tier)
    pricer = Pricer(card, a.tier)
    sub_dir = a.subagents or os.path.splitext(a.session)[0] + "/subagents"

    # Output tokens per visible char, from the session's finalized responses (includes thinking).
    entries = load_jsonl(a.session)
    sess_events = responses(entries)
    fin = [ev[1] for ev in sess_events if ev[0] == "resp" and ev[1]["final"] and ev[1]["chars"]]
    if fin:
        OUT_PER_CHAR["ratio"] = sum(r["usage"].get("output_tokens") or 0 for r in fin) / float(sum(r["chars"] for r in fin))

    # Subagents
    subs = []
    for f in sorted(glob.glob(os.path.join(sub_dir, "agent-*.jsonl"))):
        aid = os.path.basename(f)[len("agent-"):-len(".jsonl")]
        meta = {}
        mp = f[:-len(".jsonl")] + ".meta.json"
        if os.path.exists(mp):
            meta = json.load(open(mp))
        desc = meta.get("description", aid)
        o = ov.get("agent_overrides", {}).get(aid, {})
        g = o.get("group") or first_match(rules["AGENT_RULES"], desc, rules["AGENT_DEFAULT"])
        acc, models, first_ts, n_est = acc_new(), set(), None, 0
        for ev in responses(load_jsonl(f)):
            if ev[0] != "resp":
                continue
            rec = ev[1]
            first_ts = first_ts or rec["ts"]
            t = tokens(rec, a.cache_write, a.subagent_output == "estimate")
            n_est += 0 if rec["final"] else 1
            models.add(rec["model"])
            acc_add(acc, t, pricer.cost(rec["model"], t))
        subs.append({"id": aid, "description": desc, "group": g, "note": o.get("note", ""),
                     "model": ",".join(sorted(m for m in models if m)) or meta.get("model", ""),
                     "start": first_ts or "", "output_estimated": n_est > 0 and a.subagent_output == "estimate", **acc})
    agent_group = {s["id"]: s["group"] for s in subs}

    # Orchestrator
    attributed = attribute_session(sess_events, rules, ov, agent_group, a.mixed)
    orch = {g: acc_new() for g in GROUPS}
    per_turn = []
    for rec, fr, why in attributed:
        t = tokens(rec, a.cache_write, a.subagent_output == "estimate")
        c = pricer.cost(rec["model"], t)
        for g, f in fr.items():
            acc_add(orch[g], t, c, f)
        per_turn.append({"ts": rec["ts"], "groups": fr, "cost": c, "tokens": t, "why": why,
                         "calls": [n for n, _ in rec["calls"]]})
        if a.verbose:
            gl = ",".join("%s:%.2f" % (g, f) for g, f in fr.items())
            print("\t".join([rec["ts"], gl, "%.4f" % (c or 0), str(t["output"]), why[:300]]), file=sys.stderr)

    groups = {g: acc_new() for g in GROUPS}
    for g in GROUPS:
        for k in TK + ["cost", "turns", "unpriced"]:
            groups[g][k] += orch[g][k]
    for s in subs:
        for k in TK + ["cost", "unpriced"]:
            groups[s["group"]][k] += s[k]
    pr_cost = sum(groups[g]["cost"] for g in PR_GROUPS)
    share = lambda g: (100.0 * groups[g]["cost"] / pr_cost) if pr_cost else 0.0
    # a share of a partly priced total is meaningless: show n/a rather than a misleading 0% / 100%
    partial = any(groups[g]["unpriced"] for g in PR_GROUPS)
    share_s = lambda g: "n/a" if partial else "%.0f%%" % share(g)

    # README rows
    stages = []
    for st in ov.get("stages", []):
        acc = acc_new()
        for p in per_turn:
            if any(w[0] <= p["ts"] < w[1] for w in (st.get("windows") or [[st["from"], st["to"]]])):
                for g, f in p["groups"].items():
                    if g in PR_GROUPS:
                        acc_add(acc, p["tokens"], p["cost"], f)
        names = []
        wins = st.get("windows") or [[st["from"], st["to"]]]
        for s in subs:
            started_in = st.get("agents_in_window") and s["start"] and any(w[0] <= s["start"] < w[1] for w in wins)
            if s["group"] in PR_GROUPS and (started_in or any(re.search(rx, s["description"], re.I) for rx in st.get("agents", []))):
                for k in TK + ["cost", "unpriced"]:
                    acc[k] += s[k]
                names.append(s["description"])
        stages.append({"row": st["row"], "agents": names, "tokens": inc(acc) + acc["output"], **acc})

    if a.json:
        out = {"pr_total_cost": round(pr_cost, 4), "audit_share_pct": round(share("audit"), 2),
               "rates_as_of": card.get("as_of"), "output_tokens_per_char": round(OUT_PER_CHAR["ratio"], 4), "tier": a.tier, "cache_write": a.cache_write, "mixed": a.mixed,
               "groups": {g: dict(groups[g], label=LABEL[g], tokens=inc(groups[g]) + groups[g]["output"])
                          for g in GROUPS},
               "orchestrator": {g: dict(orch[g]) for g in GROUPS},
               "subagents": subs, "stages": stages}
        json.dump(out, sys.stdout, indent=1, default=float)
        print()
        return

    L = []
    L.append("# Cost%s" % (" — " + a.title if a.title else ""))
    L.append("")
    L.append("**Estimate.** AWS Bedrock list price, %s tier, %s, rates as of %s (daily card). Excludes discounts. "
             "Usage from the orchestrator session transcript and per-subagent transcripts, each API response counted "
             "once. Cache writes priced %s. Generated by `cost-report.py`." % (
                 a.tier, card.get("region", "?"), (card.get("as_of") or "?")[:10],
                 "at the 5m or 1h rate per the transcript's cache_creation split" if a.cache_write == "auto"
                 else "at the 5m rate"))
    L.append("")
    L.append("## By group")
    L.append("")
    L.append("| Group | What it covers | Output tokens | Input+cache tokens | Est. cost | Share of PR total |")
    L.append("|-------|----------------|---------------|--------------------|-----------|-------------------|")
    covers = {"core": "dispatch analysis, ticket, plan drafting, implementation, CI, PR description syncs, session notes",
              "quality": "plan review + verifiers, simplify, code-review agents, inline reviews, review/QA fixes, QA and QA test PRs",
              "audit": "ai-sdlc-artifacts uploads, README rewrites, transcript reads, fetch-prices.py, 09-cost"}
    for g in ("core", "quality", "audit"):
        L.append("| %s | %s | %s | %s | %s | %s |" % (LABEL[g], covers[g], fmt_n(groups[g]["output"]),
                                                       fmt_n(inc(groups[g])), fmt_c(groups[g]), share_s(g)))
    tot = acc_new()
    for g in ("core", "quality", "audit"):
        for k in TK + ["cost", "unpriced"]:
            tot[k] += groups[g][k]
    L.append("| **PR total** | | %s | %s | **%s** | %s |" % (fmt_n(tot["output"]), fmt_n(inc(tot)), fmt_c(tot), "n/a" if partial else "100%"))
    L.append("")
    L.append("**Audit overhead (Audit recording only): %s, %s of the PR total.** Quality gates are not audit "
             "overhead; they would run without the audit trail." % (fmt_c(groups["audit"]), share_s("audit")))
    L.append("")
    L.append("## Orchestrator session, split by group (estimate)")
    L.append("")
    L.append("| Group | Turns | Output | Input | Cache read | Cache write | Est. cost |")
    L.append("|-------|-------|--------|-------|------------|-------------|-----------|")
    for g in PR_GROUPS:
        o = orch[g]
        L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            LABEL[g], ("%.1f" % o["turns"]).rstrip("0").rstrip("."),
            fmt_n(o["output"]), fmt_n(o["input"]), fmt_n(o["cache_read"]),
            fmt_n(o["cache_write_5m"] + o["cache_write_1h"]), fmt_c(o)))
    L.append("")
    L.append("Turns are assistant API responses; a mixed response counts fractionally toward each group it is split into.")
    L.append("")
    L.append("## Subagents")
    L.append("")
    L.append("| Agent | Model | Group | Output | Input+cache | Est. cost |")
    L.append("|-------|-------|-------|--------|-------------|-----------|")
    for s in sorted((s for s in subs if s["group"] in PR_GROUPS), key=lambda s: (GROUPS.index(s["group"]), s["start"])):
        L.append("| %s%s | %s | %s | %s | %s | %s |" % (
            s["description"], " (%s)" % s["note"] if s["note"] else "", s["model"].replace("claude-", ""),
            LABEL[s["group"]], fmt_n(s["output"]) + ("*" if s["output_estimated"] else ""), fmt_n(inc(s)), fmt_c(s)))
    L.append("")
    if any(s["output_estimated"] for s in subs if s["group"] in PR_GROUPS):
        L.append("\\* Subagent transcripts log `output_tokens` at stream start, so output is estimated from visible "
                 "content size at this session's observed %.2f output tokens per character (includes thinking). "
                 "Input and cache figures are as logged." % OUT_PER_CHAR["ratio"])
        L.append("")
    if stages:
        L.append("## Per README row")
        L.append("")
        L.append("| Row | Tokens | Est. cost | Sources |")
        L.append("|-----|--------|-----------|---------|")
        for st in stages:
            L.append("| %s | %s | %s | orchestrator turns in the stage window (PR groups only)%s |" % (
                st["row"], fmt_n(st["tokens"]), fmt_c(st), "; " + ", ".join(st["agents"]) if st["agents"] else ""))
        L.append("")
    L.append("## Attribution rules (estimate)")
    L.append("")
    L.append("- Each orchestrator API response is one turn. Its tool calls are classified: artifact-service calls "
             "(`ai-sdlc-artifacts`, `post_artifact`), `fetch-prices.py` / `cost-report.py` runs and transcript reads "
             "-> Audit recording; review / simplify / QA skills and review-type agents -> Quality gates; edits to "
             "skills and agent-skills syncs -> skill development (excluded); implementation agents and anything else -> the prompt segment's default group (set by the latest user prompt).")
    if a.mixed == "split":
        L.append("- **Mixed turns:** cost and tokens are split across groups in proportion to the size of each "
                 "group's tool inputs (a proxy for the output tokens spent on them).")
    else:
        L.append("- **Mixed turns:** the group with the largest tool-input size takes the whole turn; a tie goes "
                 "to the non-audit group.")
    L.append("- Turns with no tool calls follow the previous turn in the same prompt segment.")
    L.append("- A single command that writes artifact content and uploads it (e.g. a revised plan posted inline) "
             "counts as Audit recording, so this group errs high.")
    L.append("- Subagents are assigned by their `.meta.json` description.")
    n_ov = len(ov.get("prompt_overrides", [])) + len(ov.get("turn_overrides", [])) + len(ov.get("agent_overrides", {}))
    if n_ov:
        L.append("- %d manual overrides applied (session-specific prompts the generic rules misread)." % n_ov)
    L.append("")
    sd = groups["skilldev"]
    if sd["cost"] or sd["output"]:
        L.append("Skill-development work (editing and syncing the lifecycle skills and their agents; not work for "
                 "this PR) is excluded from this breakdown: ~%s." % fmt_c(sd))
    print("\n".join(L))


if __name__ == "__main__":
    main()
