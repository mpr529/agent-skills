"""Rebuild who-spawned-whom and who-messaged-whom from a session's transcripts."""
import fnmatch
import glob
import json
import os
import re
from collections import Counter
from datetime import datetime

LEAD = "team-lead"  # name teammates use to address the main session
IDLE_GAP_MS = 120_000
TICKS = [(m * 60_000, f"{m}minute") for m in (1, 5, 10, 15, 30)] + \
        [(h * 3_600_000, f"{h}hour") for h in (1, 2, 3, 6, 12)] + [(86_400_000, "1day"), (2 * 86_400_000, "2day")]
WAIT_TOOLS = {"Monitor", "ScheduleWakeup"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def _ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000 if s else None


def _jsonl(path):
    if not path or not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _usage_units(u):
    cc = u.get("cache_creation") or {}
    w1h, w5m = cc.get("ephemeral_1h_input_tokens"), cc.get("ephemeral_5m_input_tokens")
    if w1h is None and w5m is None:
        w1h, w5m = u.get("cache_creation_input_tokens", 0), 0
    return {"input": u.get("input_tokens", 0), "cache_write_5m": w5m or 0, "cache_write_1h": w1h or 0,
            "cache_read": u.get("cache_read_input_tokens", 0), "output": u.get("output_tokens", 0)}


def _text_len(content):
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(c.get("text", "")) for c in content if isinstance(c, dict))
    return 0


def _scan(inst, wt):
    """Fill one instance's activity from its transcript; return its spawn calls and outgoing messages."""
    spawns, pending, sends, by_msg, texts = [], {}, [], {}, []
    tools, files, skills = Counter(), set(), set()
    spans, turn_over = [], False
    for o in _jsonl(inst["file"]):
        ts = _ts(o.get("timestamp"))
        if ts and inst["first_ts"] is None:
            inst["first_ts"] = ts
        t = o.get("type")
        msg = o.get("message") or {}
        if ts and t in ("assistant", "user"):
            # A gap after a finished turn or a wait tool is idle; a gap after any other tool call is a long-running tool.
            if not spans or (turn_over and ts - spans[-1][1] > IDLE_GAP_MS):
                spans.append([ts, ts])
            spans[-1][1] = ts
        if t == "assistant":
            inst["last_ts"] = ts or inst["last_ts"]
            calls = [c.get("name") for c in msg.get("content") or [] if isinstance(c, dict) and c.get("type") == "tool_use"]
            turn_over = all(n in WAIT_TOOLS for n in calls)
        elif t == "user":
            turn_over = False
        if t == "assistant":
            if o.get("isApiErrorMessage"):
                inst["api_errors"] += 1
            if msg.get("usage") and msg.get("model") != "<synthetic>":
                key = msg.get("id") or id(o)
                prev_sig = by_msg[key][1].get("thinking_sig", 0) if key in by_msg else 0
                u = _usage_units(msg["usage"])
                # Thinking messages keep their starting output_tokens in the transcript; signature length is
                # the only per-message trace of thinking volume, used later to place the missing output.
                u["thinking_sig"] = prev_sig + sum(len(c.get("signature") or "") for c in msg.get("content") or []
                                                   if isinstance(c, dict) and c.get("type") == "thinking")
                by_msg[key] = (msg.get("model", "unknown"), u)
            for c in msg.get("content") or []:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "text" and c.get("text", "").strip():
                    texts.append(c["text"].strip())
                if c.get("type") != "tool_use":
                    continue
                name, inp = c.get("name"), c.get("input") or {}
                tools[name] += 1
                if name in ("Agent", "Task"):
                    pending[c.get("id")] = (ts, inp)
                elif name == "SendMessage":
                    body = inp.get("message") or inp.get("content") or ""
                    sends.append((ts, inp.get("to") or inp.get("recipient"), len(body) if isinstance(body, str) else len(json.dumps(body))))
                elif name == "Skill":
                    skills.add(inp.get("skill"))
                elif name in EDIT_TOOLS and inp.get("file_path"):
                    p = inp["file_path"]
                    files.add(os.path.relpath(p, wt) if wt and p.startswith(wt) else p)
        elif t == "user":
            for c in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in pending:
                    ts0, inp = pending.pop(c["tool_use_id"])
                    spawns.append((ts0, inp, o.get("toolUseResult") if isinstance(o.get("toolUseResult"), dict) else {},
                                   _text_len(c.get("content"))))
    inst["active"] = spans
    contexts = [u["input"] + u["cache_read"] + u["cache_write_5m"] + u["cache_write_1h"] for _, u in by_msg.values()]
    read = sum(u["cache_read"] for _, u in by_msg.values())
    written = sum(u["cache_write_5m"] + u["cache_write_1h"] for _, u in by_msg.values())
    inst["context"] = ({"calls": len(contexts), "median": sorted(contexts)[len(contexts) // 2], "peak": max(contexts),
                        "final": contexts[-1], "mean": sum(contexts) / len(contexts),
                        "prompt_tokens": sum(contexts), "cache_read": read, "cache_write": written,
                        "cache_hit": read / sum(contexts) if sum(contexts) else 0} if contexts else {})
    models = {}
    for model, u in by_msg.values():
        m = models.setdefault(model, {k: 0 for k in u} | {"calls": 0})
        for k, n in u.items():
            m[k] += n
        m["calls"] += 1
    inst.update(models=models, tools=dict(tools.most_common()), files_edited=sorted(files),
                skills=sorted(s for s in skills if s), first_text=texts[0] if texts else "",
                final_text=texts[-1] if texts else "",
                model=inst["model"] or (max(models, key=lambda m: models[m]["calls"]) if models else None))
    return spawns, sends


def build_graph(tpath, wt=None):
    sub_dir = os.path.join(tpath[:-len(".jsonl")], "subagents")
    metas = {}
    for m in glob.glob(os.path.join(sub_dir, "*.meta.json")):
        with open(m) as f:
            meta = json.load(f)
        metas[m[:-len(".meta.json")] + ".jsonl"] = meta
    claimed = set()

    def new(file, type_, name, parent, spawned_ts, desc, model, teammate):
        return {"id": f"n{len(insts)}", "file": file, "type": type_, "name": name, "parent": parent,
                "spawned_ts": spawned_ts, "description": desc, "model": model, "teammate": teammate,
                "first_ts": None, "last_ts": None, "api_errors": 0}

    insts = []
    main = new(tpath, "main", LEAD, None, None, "main session", None, False)
    insts.append(main)
    edges = {}

    def edge(a, b, kind, chars=0):
        e = edges.setdefault((a, b), Counter())
        e[kind] += 1
        e["payload_tokens"] += chars // 4  # rough chars→tokens; only used for relative handoff size

    queue, sends_all, events = [main], [], []
    while queue:
        inst = queue.pop(0)
        spawns, sends = _scan(inst, wt)
        sends_all += [(ts, inst, to, size) for ts, to, size in sends]
        for ts, inp, res, result_chars in spawns:
            if res.get("agentId"):
                file = os.path.join(sub_dir, f"agent-{res['agentId']}.jsonl")
                teammate, name = False, inp.get("name")
            elif res.get("agent_id"):
                # Teammate files are named after the instance, not the agent id; match on name + task description.
                teammate, name = True, res.get("name") or inp.get("name")
                cands = [f for f, m in metas.items() if f not in claimed and m.get("name") == name]
                cands.sort(key=lambda f: metas[f].get("description") != inp.get("description"))
                file = cands[0] if cands else None
            else:
                continue  # spawn failed
            if file in claimed:
                continue
            claimed.add(file)
            meta = metas.get(file, {})
            type_ = inp.get("subagent_type") or res.get("agentType") or res.get("agent_type") or meta.get("agentType") or "general-purpose"
            child = new(file, type_, name, inst["id"], ts, inp.get("description") or meta.get("description"),
                        res.get("resolvedModel") or res.get("model") or meta.get("model"), teammate)
            child["agent_id"] = res.get("agentId") or res.get("agent_id")
            insts.append(child)
            edge(inst["id"], child["id"], "spawn", len(inp.get("prompt") or ""))
            events.append({"ts": ts, "kind": "spawn", "from": inst["id"], "to": child["id"]})
            if not teammate:
                edge(child["id"], inst["id"], "result", result_chars)
                events.append({"ts": None, "kind": "result", "from": child["id"], "to": inst["id"], "of": child["id"]})
            if file and os.path.exists(file):
                queue.append(child)

    # Transcripts with no spawn call we could match (older runtimes): hang them off main.
    for file, meta in sorted(metas.items()):
        if file not in claimed and os.path.exists(file):
            orphan = new(file, meta.get("agentType", "unknown"), meta.get("name") or meta.get("agentType"), "n0",
                         None, meta.get("description"), meta.get("model"), meta.get("taskKind") == "in_process_teammate")
            insts.append(orphan)
            _scan(orphan, wt)
            edge("n0", orphan["id"], "spawn")

    by_name, groups = {}, {}
    for i in insts:
        if i["name"]:
            by_name.setdefault(i["name"], []).append(i)
        # Unnamed one-shot agents are resumed by SendMessage to their agent id.
        if i.get("agent_id"):
            by_name.setdefault(i["agent_id"], []).append(i)
        groups.setdefault(i["name"] or ("unnamed", i["type"]), []).append(i)
    for same in groups.values():
        same.sort(key=lambda i: i["spawned_ts"] or 0)
        for n, i in enumerate(same, 1):
            i["ordinal"], i["of"] = n, len(same)
    for i in insts:
        i["received"], i["sent"] = 0, 0

    unresolved = Counter()
    for ts, src, to, size in sorted(sends_all, key=lambda s: s[0] or 0):
        targets = insts if to == "*" else ([main] if to in (LEAD, "main") else by_name.get(to, []))
        live = [i for i in targets if i is not src and (i["spawned_ts"] or 0) <= (ts or 0)]
        if to != "*":
            # A name addresses the most recent instance holding it at send time.
            live = live[-1:]
        if not live:
            unresolved[to] += 1
            continue
        src["sent"] += 1
        for dst in live:
            dst["received"] += 1
            edge(src["id"], dst["id"], "msg", size)
            events.append({"ts": ts, "kind": "msg", "from": src["id"], "to": dst["id"]})

    depth = {"n0": 0}
    for i in insts[1:]:
        depth[i["id"]] = depth.get(i["parent"], 0) + 1
    for i in insts:
        i["depth"] = depth[i["id"]]
        i["wall_ms"] = (i["last_ts"] - i["first_ts"]) if i["first_ts"] and i["last_ts"] else 0
        i["active_ms"] = sum(b - a for a, b in i.get("active") or [])
    for ev in events:
        if ev["kind"] == "result":  # a one-shot's result lands when it finishes
            src = ev.pop("of")
            ev["ts"] = next(i["last_ts"] for i in insts if i["id"] == src)
    events.sort(key=lambda e: e["ts"] or 0)
    g = {"instances": insts, "events": events,
         "edges": [{"from": a, "to": b, **dict(c)} for (a, b), c in edges.items()],
         "unresolved_recipients": dict(unresolved)}
    g["by_type"] = type_rollup(g)
    return g


METRIC_KINDS = ("msgs", "spawns", "turns", "instances", "respawns")


def derive_metric(g, source, main_as=None):
    """Evaluate a metrics.md Source expression against the graph, e.g. msgs:reviewer->implementor, spawns:architect->*, respawns:*.

    Types are agent types; `main` is the lead session and `*` matches any type. instances/respawns never count main.
    `main_as` also matches main under that type, for sessions run as an agent (--as-agent).
    """
    kind, _, arg = source.partition(":")
    if kind not in METRIC_KINDS:
        raise ValueError(f"unknown metric source {source!r}; expected one of {', '.join(METRIC_KINDS)}")
    by_id = {i["id"]: i for i in g["instances"]}
    match = lambda t, pat: fnmatch.fnmatchcase(t, pat) or (t == "main" and pat == main_as)
    if kind in ("instances", "respawns"):
        insts = [i for i in g["instances"][1:] if match(i["type"], arg.strip() or "*")]
        if kind == "instances":
            return len(insts)
        return sum(1 for i in insts if i["name"] and i["ordinal"] > 1)
    frm, sep, to = arg.partition("->")
    if not sep:
        raise ValueError(f"metric source {source!r} needs FROM->TO")
    total = 0
    for e in g["edges"]:
        if match(by_id[e["from"]]["type"], frm.strip()) and match(by_id[e["to"]]["type"], to.strip()):
            total += e.get("msg", 0) if kind == "msgs" else e.get("spawn", 0) if kind == "spawns" \
                else e.get("spawn", 0) + e.get("msg", 0) + e.get("result", 0)
    return total


def type_rollup(g):
    by_id = {i["id"]: i for i in g["instances"]}
    turns = {}
    for e in g["edges"]:
        key = f"{by_id[e['from']]['type']} → {by_id[e['to']]['type']}"
        t = turns.setdefault(key, Counter())
        for k in ("spawn", "msg", "result", "payload_tokens"):
            t[k] += e.get(k, 0)
        t["turns"] += e.get("spawn", 0) + e.get("msg", 0) + e.get("result", 0)
    ctx = {}
    for i in g["instances"]:
        if not i["context"]:
            continue
        c = ctx.setdefault(i["type"], {"instances": 0, "calls": 0, "peak": 0, "median_of_medians": [], "final": [],
                                       "prompt_tokens": 0, "cache_read": 0, "cache_write": 0})
        c["instances"] += 1
        for k in ("prompt_tokens", "cache_read", "cache_write"):
            c[k] += i["context"][k]
        c["calls"] += i["context"]["calls"]
        c["peak"] = max(c["peak"], i["context"]["peak"])
        c["median_of_medians"].append(i["context"]["median"])
        c["final"].append(i["context"]["final"])
    for c in ctx.values():
        c["median"] = sorted(c.pop("median_of_medians"))[len(c["final"]) // 2]
        c["final_max"] = max(c.pop("final"))
        c["cache_hit"] = c["cache_read"] / c["prompt_tokens"] if c["prompt_tokens"] else 0
        c["cache_write_share"] = c["cache_write"] / c["prompt_tokens"] if c["prompt_tokens"] else 0
    return {"turns": {k: dict(v) for k, v in turns.items()}, "context": ctx}


# ---------- rendering ----------

def _esc(s):
    return re.sub(r"[\"<>{}\[\]|`]", "", str(s or "")).replace("\n", " ")


def _short_model(m):
    return re.sub(r"^claude-|-\d{8}$|\[1m\]$", "", m or "?")


def _dur(ms):
    s = (ms or 0) / 1000
    return f"{s:.0f}s" if s < 60 else f"{int(s // 60)}m{s % 60:02.0f}s"


def _tok(n):
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}K" if n >= 1e3 else str(int(n))


def _ord(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def instance_label(i):
    if i["id"] == "n0":
        return "main"
    if not i["name"]:
        return f"{i['type']} (one-shot" + (f" #{i['ordinal']})" if i["of"] > 1 else ")")
    tag = f"{i['name']}" + (f" ({_ord(i['ordinal'])} instance)" if i["of"] > 1 else "")
    return f"{i['type']} · {tag}"


def mermaid_flow(g):
    lines = ["flowchart TD"]
    for i in g["instances"]:
        if i["id"] == "n0":
            head = "<b>main session</b>"
        elif i["name"]:
            head = f"<b>{_esc(i['type'])}</b><br/>name: {_esc(i['name'])}"
        else:
            head = f"<b>{_esc(i['type'])}</b><br/>one-shot: {_esc(_clip(i['description'], 40))}"
        if i["of"] > 1 and i["id"] != "n0" and i["name"]:
            head += f" · new instance {i['ordinal']}/{i['of']}"
        stats = f"{_short_model(i['model'])} · {_time(i)}"
        if i.get("cost_est_usd") is not None:
            stats += f" · ${i['cost_est_usd']:.2f}"
        extra = f"<br/>received {i['received']} msg(s)" if i["received"] else ""
        if i["context"]:
            extra += (f"<br/>ctx median {_tok(i['context']['median'])} · peak {_tok(i['context']['peak'])}"
                      f" · {i['context']['cache_hit']:.0%} cached")
        shape = ('["', '"]') if i["teammate"] or i["id"] == "n0" else ('("', '")')
        lines.append(f"  {i['id']}{shape[0]}{head}<br/>{stats}{extra}{shape[1]}")
    for e in g["edges"]:
        parts = []
        if e.get("spawn"):
            parts.append("spawn")
        if e.get("msg"):
            parts.append(f"{e['msg']} msg" + ("s" if e["msg"] > 1 else ""))
        if e.get("result"):
            parts.append("result")
        turns = e.get("spawn", 0) + e.get("msg", 0) + e.get("result", 0)
        arrow = "-->" if e.get("spawn") else "-.->"
        size = f" · ~{_tok(e.get('payload_tokens', 0))} tok" if e.get("payload_tokens") else ""
        lines.append(f"  {e['from']} {arrow}|\"{turns} turn{'s' if turns != 1 else ''}: {' + '.join(parts)}{size}\"| {e['to']}")
    return "\n".join(lines)


ROLE_STYLES = [("architect", "#dbeafe", "#2563eb"), ("implement", "#dcfce7", "#16a34a"),
               ("review", "#fef3c7", "#d97706"), ("security", "#fee2e2", "#dc2626")]


def _role(i):
    if i["id"] == "n0":
        return "main", "#f3f4f6", "#4b5563"
    key = f"{i['name'] or ''} {i['type']}".lower()
    return next(((k, bg, fg) for k, bg, fg in ROLE_STYLES if k in key), ("other", "#ffffff", "#6b7280"))


def _short_label(i):
    if i["id"] == "n0":
        return "main"
    base = i["name"] or i["type"]
    return base + (f" #{i['ordinal']}" if i["of"] > 1 else "")


def mermaid_topology(g):
    """Who-spawned-whom at a glance: short node labels, role colors, and message counts only on the dotted edges."""
    lines = ["flowchart LR"]
    for i in g["instances"]:
        cost = f"<br/>${i['cost_est_usd']:.2f}" if i.get("cost_est_usd") is not None else ""
        shape = ('["', '"]') if i["teammate"] or i["id"] == "n0" else ('("', '")')
        lines.append(f"  {i['id']}{shape[0]}<b>{_esc(_short_label(i))}</b><br/>{_short_model(i['model'])}{cost}{shape[1]}")
    for e in g["edges"]:
        if e.get("spawn"):
            lines.append(f"  {e['from']} -->" + (f"|+{e['msg']} msg|" if e.get("msg") else "") + f" {e['to']}")
        elif e.get("msg"):
            lines.append(f"  {e['from']} -.->|{e['msg']}| {e['to']}")
    seen = set()
    for i in g["instances"]:
        role, bg, fg = _role(i)
        if role not in seen:
            seen.add(role)
            lines.append(f"  classDef {role} fill:{bg},stroke:{fg},color:#111")
        lines.append(f"  class {i['id']} {role}")
    return "\n".join(lines)


def mermaid_sequence(g, max_rows=60):
    """Time-ordered spawns/messages/results; consecutive repeats of the same arrow collapse to ×N."""
    evs = g.get("events")
    if not evs:
        return ""
    lines = ["sequenceDiagram", "  autonumber"]
    for i in g["instances"]:
        lines.append(f"  participant {i['id']} as {_esc(_short_label(i))}")
    arrows = {"spawn": ("->>", "spawn"), "msg": ("-)", "msg"), "result": ("-->>", "result")}
    rows = []
    for e in evs:
        key = (e["kind"], e["from"], e["to"])
        if rows and rows[-1][0] == key:
            rows[-1][1] += 1
        else:
            rows.append([key, 1])
    for (kind, a, b), n in rows[:max_rows]:
        arrow, label = arrows[kind]
        lines.append(f"  {a}{arrow}{b}: {label}" + (f" ×{n}" if n > 1 else ""))
    if len(rows) > max_rows:
        lines.append(f"  Note over n0: {len(rows) - max_rows} more steps not shown")
    return "\n".join(lines)


def agent_table(g):
    rows = ["| Agent | Model | Time | Cost | Median ctx | Msgs in/out |", "|---|---|---|---|---|---|"]
    for i in g["instances"]:
        cost = f"${i['cost_est_usd']:.2f}" if i.get("cost_est_usd") is not None else "?"
        ctx = _tok(i["context"]["median"]) if i["context"] else "?"
        rows.append(f"| {instance_label(i)} | {_short_model(i['model'])} | {_time(i)} | {cost} | {ctx} | "
                    f"{i['received']}/{i['sent']} |")
    return "\n".join(rows)


def render_dot(g):
    """Graphviz source: edge width scales with turns, node border/fill by role, cost in the label."""
    out = ['digraph agents {', '  rankdir=LR; nodesep=0.5; ranksep=0.9;',
           '  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11];',
           '  edge [fontname="Helvetica", fontsize=10];']
    for i in g["instances"]:
        _, bg, fg = _role(i)
        cost = f"\\n${i['cost_est_usd']:.2f}" if i.get("cost_est_usd") is not None else ""
        label = f"{_esc(_short_label(i))}\\n{_short_model(i['model'])} · {_time(i)}{cost}"
        shape = "box" if i["teammate"] or i["id"] == "n0" else "ellipse"
        out.append(f'  {i["id"]} [label="{label}", shape={shape}, fillcolor="{bg}", color="{fg}"];')
    for e in g["edges"]:
        turns = e.get("spawn", 0) + e.get("msg", 0) + e.get("result", 0)
        width = min(1 + turns * 0.6, 6)
        if e.get("spawn"):
            label = "spawn" + (f" + {e['msg']} msg" if e.get("msg") else "")
            out.append(f'  {e["from"]} -> {e["to"]} [penwidth={width:.1f}, label="{label}"];')
        elif e.get("msg"):
            out.append(f'  {e["from"]} -> {e["to"]} [penwidth={width:.1f}, style=dashed, label="{e["msg"]} msg"];')
    out.append("}")
    return "\n".join(out)


def render_dot_svg(dot_src):
    """SVG from the DOT source, or None when graphviz isn't installed."""
    import shutil
    import subprocess
    if not shutil.which("dot"):
        return None
    r = subprocess.run(["dot", "-Tsvg"], input=dot_src, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def _time(i):
    if i.get("active_ms") is not None and i["wall_ms"] - i["active_ms"] > IDLE_GAP_MS:
        return f"active {_dur(i['active_ms'])} of {_dur(i['wall_ms'])}"
    return _dur(i["wall_ms"])


def _spans(i):
    return i.get("active") or ([[i["first_ts"], i["last_ts"]]] if i["first_ts"] and i["last_ts"] else [])


def gantt_window(g):
    """Time window for the timeline: the team's working period, so a lead that keeps polling for days doesn't flatten it."""
    rows = [(i, _spans(i)) for i in g["instances"] if _spans(i)]
    if not rows:
        return None
    t0 = min(sp[0][0] for _, sp in rows)
    end_all = max(sp[-1][1] for _, sp in rows)
    sub = [sp[-1][1] for i, sp in rows if i["id"] != "n0"]
    t1 = end_all
    if sub and end_all - max(sub) > (max(sub) - t0):
        t1 = max(sub) + (max(sub) - t0) * 0.05
    return t0, t1, end_all


def mermaid_gantt(g):
    w = gantt_window(g)
    if not w:
        return "gantt"
    t0, t1, _ = w
    span = t1 - t0
    # Bars get a minimum visible width; merging gaps narrower than it keeps compact mode from stacking overlaps onto extra rows.
    merge_gap = max(IDLE_GAP_MS, span / 250)
    axis = "%H:%M" if span < 20 * 3_600_000 else "%a %H:%M" if span < 6 * 86_400_000 else "%b %d"
    tick = next((t for ms, t in TICKS if span / ms <= 8), "1week")
    labels = [(i, _esc(instance_label(i)).replace(":", " ")) for i in g["instances"] if _spans(i)]
    gutter = 20 + 8 * max(len(l) for _, l in labels)
    lines = ["---", "displayMode: compact", "config:", "  gantt:", f"    leftPadding: {gutter}", "---",
             "gantt", "  dateFormat x", f"  axisFormat {axis}", f"  tickInterval {tick}"]
    for i, label in labels:
        merged = []
        for a, b in _spans(i):
            if a >= t1:
                break
            b = min(b, t1)
            if merged and a - merged[-1][1] <= merge_gap:
                merged[-1][1] = b
            else:
                merged.append([a, b])
        lines.append(f"  section {label}")
        for k, (a, b) in enumerate(merged):
            # Compact mode draws every bar's name on the bar; a zero-width name keeps the row clean.
            lines.append(f"  \u200b :{i['id']}_{k}, {int(a)}, {int(max(b, a + span / 250, a + 1000))}")
    return "\n".join(lines)


def gantt_note(g):
    w = gantt_window(g)
    if not w or w[2] <= w[1]:
        return ""
    return f"_Clipped to the team's working period; the main session stayed active (mostly polling) for {_dur(w[2] - w[1])} more._"


def _clip(s, n):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n] + "…"


def instance_log(g, i):
    by_id = {x["id"]: x for x in g["instances"]}
    out_e = [e for e in g["edges"] if e["from"] == i["id"] and e.get("msg")]
    in_e = [e for e in g["edges"] if e["to"] == i["id"] and e.get("msg")]
    lines = [f"### {instance_label(i)}", ""]
    if i["id"] != "n0":
        lines.append(f"- Spawned by **{instance_label(by_id[i['parent']])}**"
                     + (" as a teammate" if i["teammate"] else " as a one-shot sub-agent")
                     + f": {_clip(i['description'], 160)}")
    cost = f"${i['cost_est_usd']:.4f}" if i.get("cost_est_usd") is not None else "?"
    calls = sum(m["calls"] for m in i.get("models", {}).values())
    lines.append(f"- Model `{i['model']}` · {_time(i)} · {cost} est. · {calls} API calls · depth {i['depth']}")
    if i["context"]:
        c = i["context"]
        lines.append(f"- Context per call: median {_tok(c['median'])}, peak {_tok(c['peak'])}, final {_tok(c['final'])}"
                     f" · {c['cache_hit']:.0%} read from cache, {c['cache_write'] / c['prompt_tokens']:.0%} newly cached")
    if i["tools"]:
        lines.append("- Tools: " + ", ".join(f"{k}×{v}" for k, v in i["tools"].items()))
    if i["files_edited"]:
        lines.append("- Files edited: " + ", ".join(f"`{f}`" for f in i["files_edited"][:15])
                     + (f" (+{len(i['files_edited']) - 15} more)" if len(i["files_edited"]) > 15 else ""))
    if i["skills"]:
        lines.append("- Skills: " + ", ".join(f"`{s}`" for s in i["skills"]))
    if out_e:
        lines.append("- Messaged: " + ", ".join(f"{instance_label(by_id[e['to']])} ×{e['msg']}" for e in out_e))
    if in_e:
        lines.append("- Messaged by: " + ", ".join(f"{instance_label(by_id[e['from']])} ×{e['msg']}" for e in in_e))
    if i["api_errors"]:
        lines.append(f"- API errors: {i['api_errors']}")
    if i["final_text"]:
        lines.append(f"- Last reply: {_clip(i['final_text'], 400)}")
    return "\n".join(lines)


def render_markdown(g, title, narrative=None, svg=None):
    parts = [f"# Agent interaction: {title}", ""]
    if narrative:
        parts += ["## Narrative", "", narrative.strip(), ""]
    parts += ["## Topology", "",
              "_Who spawned whom. Rectangles are teammates (persistent), rounded nodes one-shot sub-agents; solid arrows "
              "are spawns, dotted arrows are messages (number = count). Color = role._", "",
              "```mermaid", mermaid_topology(g), "```", ""]
    if svg:
        parts += ["Graphviz layout (edge width = turns):", "", f"![agent graph]({svg})", ""]
    seq = mermaid_sequence(g)
    if seq:
        parts += ["## Conversation flow", "", "_Time-ordered spawns, messages and results; repeats collapse to ×N._", "",
                  "```mermaid", seq, "```", ""]
    parts += ["## Agents", "", agent_table(g), "",
              "## Timeline", "", "```mermaid", mermaid_gantt(g), "```", "", gantt_note(g), ""]
    if g["unresolved_recipients"]:
        parts += ["Messages to names with no live instance: "
                  + ", ".join(f"`{k}` ×{v}" for k, v in g["unresolved_recipients"].items()), ""]
    bt = g["by_type"]
    if bt["turns"]:
        parts += ["## Turns by agent type", "", "| From → To | Turns | Spawns | Msgs | Results | Handoff tokens (est.) |",
                  "|---|---|---|---|---|---|"]
        parts += [f"| {k} | {v['turns']} | {v.get('spawn', 0)} | {v.get('msg', 0)} | {v.get('result', 0)} | {_tok(v.get('payload_tokens', 0))} |"
                  for k, v in sorted(bt["turns"].items(), key=lambda kv: -kv[1]["turns"])]
        parts.append("")
    if bt["context"]:
        parts += ["## Context size by agent type", "",
                  "_Context = tokens sent per API call (input + cache read + cache write). Cached = share of all "
                  "prompt tokens read from cache (0.1× price); newly cached = share written to cache (1.25–2× price); "
                  "the rest is uncached input (1×)._", "",
                  "| Type | Instances | API calls | Median ctx | Peak ctx | Largest final ctx | Cached | Newly cached |",
                  "|---|---|---|---|---|---|---|---|"]
        parts += [f"| {k} | {v['instances']} | {v['calls']} | {_tok(v['median'])} | {_tok(v['peak'])} | {_tok(v['final_max'])} "
                  f"| {v['cache_hit']:.0%} | {v['cache_write_share']:.0%} |"
                  for k, v in sorted(bt["context"].items(), key=lambda kv: -kv[1]["calls"])]
        parts.append("")
    parts += ["## Per-agent log", ""] + [instance_log(g, i) + "\n" for i in g["instances"]]
    return "\n".join(parts)


def digest(g, per_agent_chars=1200):
    """Compact text for the narrator: the per-agent log plus each agent's first and last words."""
    ins = g["instances"]
    calls = sum((i["context"] or {}).get("calls", 0) for i in ins)
    chunks = [f"Run totals (all agents): {len(ins)} instances · {calls} API calls · wall-clock {_dur(ins[0]['wall_ms'])}. "
              "Figures under each agent below are for that agent alone.", ""]
    for i in ins:
        chunks.append(instance_log(g, i))
        if i["first_text"] and i["first_text"] != i["final_text"]:
            chunks.append(f"First words: {_clip(i['first_text'], per_agent_chars // 2)}")
        if i["final_text"]:
            chunks.append(f"Final words: {_clip(i['final_text'], per_agent_chars)}")
        chunks.append("")
    return "\n".join(chunks)
