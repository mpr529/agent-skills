#!/usr/bin/env python3
"""Build the pr-lifecycle `07-cost` artifact from Claude Code transcripts (stdlib only).

Usage:
  cost-report.py --session <session>.jsonl --rates <card>.json
                 [--subagents <session>/subagents] [--overrides overrides.json]
                 [--title QAF-1234] [--tier standard] [--cache-write auto|5m]
                 [--mixed split|dominant] [--json] [--verbose]

Prints the 07-cost markdown on stdout (or per-group totals as JSON with --json).
--verbose prints one TSV line per orchestrator API response to stderr
(timestamp, group, cost, output tokens, calls) so the attribution can be checked.

GROUPS
  core     Core work: dispatch analysis, ticket, plan drafting, implementation,
           CI, PR description.
  quality  Quality gates: plan review + verifiers, simplify, code-review rounds
           (agents and inline skeptic reviews), fixes for review findings, QA.
           These would exist without an audit trail.
  audit    Audit recording: artifact uploads to ai-sdlc-artifacts, README
           rewrites, usage/cost tracking (transcript reads, fetch-prices.py,
           cost-report.py, 07-cost generation). "Audit overhead" means this
           group only.
  nonpr    Non-PR work (skill edits, agent-skills syncs, consuming-repo audits,
           memory writes, unrelated chat). Excluded from the PR total and shown
           under "Not counted".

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
        "stages":           [{"row": "02 — Plan", "from": ts, "to": ts,
                              "agents": ["<description regex>"]}],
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

GROUPS = ["core", "quality", "audit", "nonpr"]
LABEL = {"core": "Core work", "quality": "Quality gates",
         "audit": "Audit recording", "nonpr": "Non-PR work"}

PROMPT_RULES = [
    ["inherit", r"^This session is being continued|^\[Image"],
    ["quality", r"^Base directory for this skill: \S*/(pr-prepare|pr-qa|simplify)\b"],
    ["core", r"^Base directory for this skill: \S*/(pr-lifecycle|pr-description-sync|jira-ticket)\b|^<command-message>pr-description-sync|^The user wants to create a Jira ticket"],
    ["quality", r"^Review ONLY the changes|skeptic-review|external (code )?review|plan reviews?\b.*(keep going|another round)"],
    ["nonpr", r"\bskills?\b|agent-skill|codeowners|\bcosts?\b|pricing|rate card"],
    ["audit", r"\breadme\b|07-cost"],
    ["core", r"\bPR #?\d+\b"],
]
PROMPT_DEFAULT = "core"
SHORT_PROMPT_INHERIT = 60  # an unmatched prompt shorter than this ("yes", "keep going") keeps the previous default

AGENT_RULES = [
    ["nonpr", r"\bskills?\b|cost tracking|07-cost|QA test PRs?|scout"],
    ["audit", r"artifact|README|audit trail"],
    ["quality", r"review|verif|critique|simplify|skeptic|\bQA\b"],
    ["core", r"implement"],
]
AGENT_DEFAULT = "core"

CALL_RULES = [
    ["nonpr", r"^(Edit|Write|Read|NotebookEdit) .*\"file_path\": \"[^\"]*/\.claude/(skills|commands)/|cd (~|/Users/[^/\s]+)/\.claude/skills\b"],
    ["audit", r"curl[^\n]*(/s/ai-sdlc-artifacts|\$\{?(B|U|BASE|BASE_URL)\b)|post_artifact|\bpost\s*\(\)\s*\{"],
    ["nonpr", r"\.claude/projects/[^\s\"']*/memory\b"],
    ["nonpr", r"agent-skills"],
    ["nonpr", r"gh search code"],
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
                                   "usage": u, "calls": [], "call_ids": set(), "final": False, "chars": 0}
                events.append(("resp", rec))
            elif (u.get("output_tokens") or 0) > (rec["usage"].get("output_tokens") or 0):
                rec["usage"] = u
            rec["final"] = rec["final"] or m.get("stop_reason") is not None
            for b in m.get("content") or []:
                if isinstance(b, dict):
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--session", required=True)
    ap.add_argument("--subagents")
    ap.add_argument("--rates", required=True)
    ap.add_argument("--overrides")
    ap.add_argument("--title", default="")
    ap.add_argument("--tier", default="standard")
    ap.add_argument("--cache-write", choices=["auto", "5m"], default="auto")
    ap.add_argument("--mixed", choices=["split", "dominant"], default="split")
    ap.add_argument("--subagent-output", choices=["estimate", "recorded"], default="estimate",
                    help="estimate output tokens for responses logged mid-stream (default) or use the logged value")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    ov = json.load(open(a.overrides)) if a.overrides else {}
    rules = {"PROMPT_RULES": PROMPT_RULES, "PROMPT_DEFAULT": PROMPT_DEFAULT, "AGENT_RULES": AGENT_RULES,
             "AGENT_DEFAULT": AGENT_DEFAULT, "CALL_RULES": CALL_RULES,
             "SHORT_PROMPT_INHERIT": SHORT_PROMPT_INHERIT}
    rules.update(ov.get("rules", {}))
    card = json.load(open(a.rates))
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
    pr_cost = sum(groups[g]["cost"] for g in ("core", "quality", "audit"))
    share = lambda g: (100.0 * groups[g]["cost"] / pr_cost) if pr_cost else 0.0

    # README rows
    stages = []
    for st in ov.get("stages", []):
        acc = acc_new()
        for p in per_turn:
            if st["from"] <= p["ts"] < st["to"]:
                for g, f in p["groups"].items():
                    if g != "nonpr":
                        acc_add(acc, p["tokens"], p["cost"], f)
        names = []
        for s in subs:
            if s["group"] != "nonpr" and any(re.search(rx, s["description"], re.I) for rx in st.get("agents", [])):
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
    covers = {"core": "dispatch analysis, ticket, plan drafting, implementation, CI, PR description",
              "quality": "plan review + verifiers, simplify, code-review agents, inline reviews, review/QA fixes",
              "audit": "ai-sdlc-artifacts uploads, README rewrites, transcript reads, fetch-prices.py, 07-cost"}
    for g in ("core", "quality", "audit"):
        L.append("| %s | %s | %s | %s | %s | %.0f%% |" % (LABEL[g], covers[g], fmt_n(groups[g]["output"]),
                                                       fmt_n(inc(groups[g])), fmt_c(groups[g]), share(g)))
    tot = acc_new()
    for g in ("core", "quality", "audit"):
        for k in TK + ["cost", "unpriced"]:
            tot[k] += groups[g][k]
    L.append("| **PR total** | | %s | %s | **%s** | 100%% |" % (fmt_n(tot["output"]), fmt_n(inc(tot)), fmt_c(tot)))
    L.append("")
    L.append("**Audit overhead (Audit recording only): %s, %.0f%% of the PR total.** Quality gates are not audit "
             "overhead; they would run without the audit trail. Non-PR work (%s) is excluded; see Not counted." % (
                 fmt_c(groups["audit"]), share("audit"), fmt_c(groups["nonpr"])))
    L.append("")
    L.append("## Orchestrator session, split by group (estimate)")
    L.append("")
    L.append("| Group | Turns | Output | Input | Cache read | Cache write | Est. cost |")
    L.append("|-------|-------|--------|-------|------------|-------------|-----------|")
    for g in GROUPS:
        o = orch[g]
        L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            LABEL[g] + (" (not counted)" if g == "nonpr" else ""), ("%.1f" % o["turns"]).rstrip("0").rstrip("."),
            fmt_n(o["output"]), fmt_n(o["input"]), fmt_n(o["cache_read"]),
            fmt_n(o["cache_write_5m"] + o["cache_write_1h"]), fmt_c(o)))
    L.append("")
    L.append("Turns are assistant API responses; a mixed response counts fractionally toward each group it is split into.")
    L.append("")
    L.append("## Subagents")
    L.append("")
    L.append("| Agent | Model | Group | Output | Input+cache | Est. cost |")
    L.append("|-------|-------|-------|--------|-------------|-----------|")
    for s in sorted(subs, key=lambda s: (GROUPS.index(s["group"]), s["start"])):
        L.append("| %s%s | %s | %s | %s | %s | %s |" % (
            s["description"], " (%s)" % s["note"] if s["note"] else "", s["model"].replace("claude-", ""),
            LABEL[s["group"]], fmt_n(s["output"]) + ("*" if s["output_estimated"] else ""), fmt_n(inc(s)), fmt_c(s)))
    L.append("")
    if any(s["output_estimated"] for s in subs):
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
             "-> Audit recording; review / simplify / QA skills and review-type agents -> Quality gates; skill, "
             "memory and agent-skills edits and consuming-repo code searches -> Non-PR; implementation agents and "
             "anything else -> the prompt segment's default group (set by the latest user prompt).")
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
    L.append("## Not counted (non-PR work)")
    L.append("")
    L.append("| Item | Output | Input+cache | Est. cost |")
    L.append("|------|--------|-------------|-----------|")
    no = orch["nonpr"]
    L.append("| Orchestrator turns unrelated to this PR (%s turns: skill edits, agent-skills syncs, consuming-repo "
             "audits, memory writes, other chat) | %s | %s | %s |" % (
                 ("%.1f" % no["turns"]).rstrip("0").rstrip("."), fmt_n(no["output"]), fmt_n(inc(no)), fmt_c(no)))
    for s in subs:
        if s["group"] == "nonpr":
            L.append("| Subagent: %s%s | %s | %s | %s |" % (s["description"], " (%s)" % s["note"] if s["note"] else "",
                                                            fmt_n(s["output"]), fmt_n(inc(s)), fmt_c(s)))
    L.append("| **Total not counted** | %s | %s | **%s** |" % (fmt_n(groups["nonpr"]["output"]),
                                                            fmt_n(inc(groups["nonpr"])), fmt_c(groups["nonpr"])))
    print("\n".join(L))


if __name__ == "__main__":
    main()
