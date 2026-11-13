#!/usr/bin/env python3
"""One-command cost refresh for pr-lifecycle (stdlib only), replacing the old `refresh_cost` shell function.

Usage:
  refresh-cost.py --refresh --repo REPO --pr N [--ticket QAF-1234] [--final [--result TEXT | --draft | --config-failed]]
                  [--overrides stages.json] [--session <session>.jsonl] [--since ISO]
  refresh-cost.py --check-fresh --repo REPO --pr N

--refresh does everything in one process, so nothing has to survive between Bash calls:
  1. reads the artifacts base URL and key file from the USER config ($SKILL_DIR/pr-lifecycle.yml, the
     directory this script lives in; a repo config is never read, so it cannot redirect the key),
  2. picks the usage source: --session, else the newest Claude Code transcript that mentions the PR (the cwd's
     project up to the git toplevel first, then any project from the last 14 days), else Cursor when
     cursor_agent_id / CURSOR_AGENT_ID or cursor_user_email is configured, else `unknown` with a reason,
  3. loads today's rate card from the artifacts service (validated with cost-report.py's card check, fetched
     with fetch-prices.py when missing, then a 7-day look-back), applying model_prices from the user config,
  4. runs cost-report.py (and fetch-cursor-usage.py for Cursor) and POSTs the `09-cost` stage,
  5. fetches the README, rewrites the `Total:` line and the per-row Tokens / Est. cost cells, and POSTs it.
--final drops the `interim` marker and ends the README with the `**Result:**` and `**Cost:**` paragraphs.
--draft (with --final) sets the Result to DRAFT_RESULT, for a Finalization that leaves the PR undrafted
(`auto_ready` false); --config-failed sets CONFIG_FAILED_RESULT, for when the config couldn't be loaded. --result,
--draft and --config-failed are mutually exclusive and need --final. A --final with none of them keeps the existing
Result, except that a DRAFT_RESULT or CONFIG_FAILED_RESULT becomes READY_RESULT: that run is the one that undrafts.
It is idempotent and cumulative: 09-cost keeps a per-session ledger, each --session is repriced and replaces only its
own entry (never with a lower figure), sessions not given keep their recorded figure, a 09-cost without a ledger
contributes its README Total as a floor, and a refresh that cannot price anything (unknown / Cursor) keeps the recorded
figure instead of overwriting it (--allow-decrease starts over; --drop-session ID removes one wrongly recorded session). 09-cost and the README are otherwise overwrites, and
it never fails a step: on any error it exits 0 after printing `Cost: unknown (reason)`. The LAST line printed
is always the `Cost:` line. The API keys are read from files and sent only in request headers; they are never
placed on a command line or printed.

--check-fresh is the pre-ready gate: exit 1 with a message when the newest `09-cost` is older than the newest
stage artifact other than README / 09-cost, or when the README `Total:` line is missing or still `interim`.
It fails closed (exit 1) when the service cannot be reached, because freshness could not be verified.

Row cells (the same rules the skill documents): `—` for steps that run no model (00, 01, 06); `unknown` when
09-cost is the unknown stage or a model-work row cannot be windowed; windowed figures from the `stages`
overrides (`--overrides` / COST_OVERRIDES, rows named exactly like the README rows) for transcript sources;
`n/a` for Cursor sources, which cannot be windowed. Figures already written by /pr-prepare or /pr-qa are kept
when within 10% of the computed ones, otherwise replaced. Rows still `pending` are left alone.
"""
import argparse, datetime, glob, importlib.util, json, os, re, subprocess, sys, tempfile, urllib.error, urllib.request, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 30
NO_MODEL_ROWS = ("00", "01", "06")
SKIP_STAGES = ("README", "09-cost")


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cost = _load("cost_report", "cost-report.py")
fetch = _load("fetch_cursor_usage", "fetch-cursor-usage.py")


class ServiceError(Exception):
    pass


# ------------------------------------------------------------------ HTTP (monkeypatch `http` in tests)
def http(method, url, key, body=None):
    """One request to the artifacts service -> (status, text). Raises ServiceError on transport errors."""
    headers = {"Authorization": "Bearer " + key}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ServiceError("%s calling the artifacts service" % type(e).__name__)


class Service:
    def __init__(self, base, key, repo, pr):
        self.base, self.key, self.repo, self.pr = base.rstrip("/"), key, str(repo), str(pr)

    def get(self, stage, repo=None, pr=None):
        """Raw stage body, or None when the stage does not exist."""
        st, text = http("GET", "%s/artifacts/%s/%s/%s" % (self.base, repo or self.repo, pr or self.pr, stage), self.key)
        if st == 404:
            return None
        if st != 200:
            raise ServiceError("GET %s returned HTTP %s" % (stage, st))
        return text

    def post(self, stage, content, repo=None, pr=None, content_type="text/markdown"):
        body = {"repo": repo or self.repo, "pr": str(pr or self.pr), "stage": stage, "content": content, "contentType": content_type}
        st, text = http("POST", self.base + "/artifacts", self.key, body)
        try:
            ok = 200 <= st < 300 and json.loads(text).get("ok") is True   # the service answers 201 Created
        except ValueError:
            ok = False
        if not ok:
            raise ServiceError("POST %s failed (HTTP %s)" % (stage, st))

    def list(self):
        st, text = http("GET", "%s/artifacts/%s/%s" % (self.base, self.repo, self.pr), self.key)
        if st != 200:
            raise ServiceError("listing stages returned HTTP %s" % st)
        try:
            return json.loads(text).get("artifacts") or []
        except (ValueError, AttributeError):
            raise ServiceError("listing stages returned unreadable JSON")


# ------------------------------------------------------------------ config (user config only)
def _scalar(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    if v == "{}":
        return {}
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return v


def simple_yaml(text):
    """Tiny YAML subset (nested maps, scalars, comments) used only when PyYAML is not installed."""
    root, stack = {}, [(-1, None)]
    stack[0] = (-1, root)
    for raw in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if not line.strip():
            continue
        m = re.match(r"(\s*)([^:\s][^:]*?):(?:\s+(.*))?$", line)
        if not m:
            continue
        indent, k, v = len(m.group(1)), m.group(2).strip().strip("'\""), m.group(3)
        while stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if v is None or v == "":
            d = {}
            parent[k] = d
            stack.append((indent, d))
        else:
            parent[k] = _scalar(v)
    return root


def load_config(path):
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        return {}
    try:
        import yaml  # optional; not in the standard library
        return yaml.safe_load(text) or {}
    except ImportError:
        return simple_yaml(text)
    except Exception:
        return simple_yaml(text)


def expand(p):
    return os.path.expanduser(p) if p else ""


def read_api_key(path):
    try:
        with open(expand(path)) as f:
            for ln in f:
                m = re.match(r"\s*(?:export\s+)?API_KEY=(.*)$", ln)
                if m and m.group(1).strip().strip("'\""):
                    return m.group(1).strip().strip("'\"")
    except OSError:
        pass
    return ""


# ------------------------------------------------------------------ helpers
def short(msg, key=""):
    s = " ".join(str(msg).split())
    if key:
        s = s.replace(key, "***")
    return s[:200]


def utc_today():
    return datetime.datetime.now(datetime.timezone.utc).date()


def utc_now_ms():
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def fetch_prices_card(region):
    """Public AWS Price List via fetch-prices.py -> card JSON text, or None."""
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "fetch-prices.py"), region or "us-east-1"],
                           capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 and r.stdout.strip() else None


def valid_card(text):
    try:
        card = json.loads(text)
        return card if isinstance(card, dict) and not cost.card_problems(card) else None
    except (TypeError, ValueError):
        return None


def get_card(svc, region):
    """Today's card, else a fresh fetch (posted to the shared slot), else the newest valid card of the last 7 days."""
    today = utc_today()
    try:
        card = valid_card(svc.get(today.isoformat(), "_shared", "0"))
    except ServiceError:
        card = None
    if card:
        return card
    text = fetch_prices_card(region)
    card = valid_card(text) if text else None
    if card:
        try:
            svc.post(today.isoformat(), text, "_shared", "0", "application/json")
        except ServiceError:
            pass
        return card
    for n in range(1, 8):
        try:
            card = valid_card(svc.get((today - datetime.timedelta(days=n)).isoformat(), "_shared", "0"))
        except ServiceError:
            card = None
        if card:
            return card
    return None


SESSION_LOOKBACK_DAYS = 14


def project_key(d):
    """Claude Code's project directory name for a cwd: every non-alphanumeric character becomes `-`."""
    return re.sub(r"[^A-Za-z0-9-]", "-", d)


def git_toplevel(cwd):
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return os.path.abspath(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def pr_ref(repo, pr):
    """Matches `{repo}/pull/{pr}` (PR URLs), `{repo}/{pr}` (artifact paths) and the refresh call's own
    `--repo {repo} --pr {pr}`, not `x{repo}/{pr}` or `{repo}/{pr}0`."""
    r, n = re.escape(repo.encode()), re.escape(str(pr).encode())
    # `(?<=\\[ntr])`: transcripts are JSONL, so a reference after a newline sits right after a literal backslash-n
    path = rb"(?:(?<![\w.-])|(?<=\\[ntr]))" + r + rb"/(?:pull/)?" + n
    q = rb"\\*[\"']?"   # flags may be quoted or continued over lines (`\` + newline, seen in raw JSONL as backslash-n)
    flags = rb"--repo[ =]+" + q + r + q + rb"(?:\s|\\+[ntr]?)+--pr[ =]+" + q + n
    return re.compile(rb"(?:" + path + rb"|" + flags + rb")(?!\d)")


def mentions(path, pat):
    try:
        with open(path, "rb") as f:
            tail = b""
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    return False
                buf = tail + chunk
                if pat.search(buf):
                    return True
                tail = buf[-512:]
    except OSError:
        return False


def find_session(explicit, projects_dir=None, repo="", pr="", cwd=None, top=None, now=None):
    """The transcript to price: --session, else the newest one that mentions this PR.

    Candidates are first the project dirs for the cwd and its parents up to the git toplevel (never above it, so a
    checkout with no session of its own does not fall through to an unrelated session under `~`), then any project's
    transcript modified in the last SESSION_LOOKBACK_DAYS days (the session may have started in another repo).
    A transcript that never mentions the PR (see `pr_ref`) is never used."""
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    if not repo or not pr:
        return None
    root = projects_dir or os.path.expanduser("~/.claude/projects")
    pat = pr_ref(repo, pr)
    d = os.path.abspath(cwd or os.getcwd())
    top = top if top is not None else git_toplevel(d)
    local = []
    while True:
        local += glob.glob(os.path.join(root, project_key(d), "*.jsonl"))
        parent = os.path.dirname(d)
        if not top or d == top or parent == d or not d.startswith(top + os.sep):
            break
        d = parent
    newest = lambda fs: sorted(set(fs), key=os.path.getmtime, reverse=True)
    for f in newest(local):
        if mentions(f, pat):
            return f
    cutoff = (now or datetime.datetime.now().timestamp()) - SESSION_LOOKBACK_DAYS * 86400
    recent = [f for f in glob.glob(os.path.join(root, "*", "*.jsonl")) if f not in local and os.path.getmtime(f) >= cutoff]
    for f in newest(recent):
        if mentions(f, pat):
            return f
    return None


# `(?!\))`: a README row links the stage as `](…/08-review-round-NN)`; rewriting the README is not working on that round
REVIEW_STAGE = re.compile(r"\b(05|08)-review-round-(\d{2})\b(?!\))")
EARLIER_STAGE = re.compile(r"\b0[0-7]-(?!review-round)[a-z]")   # dispatch, ticket, plan, implement, CI, QA: not review rounds
AGENT_TOOLS = ("Agent", "Task")


def review_stages(session, repo, pr):
    """`stages` entries for the `08 — Code Review N` rows, derived from the orchestrator transcript.

    A round's window runs from the end of the previous round (round 1: the first turn that mentions the PR, or the
    turn after the last earlier-stage artifact call such as plan/implement/QA when that is later, so those rows' cost
    is not counted twice) to the first turn after the last tool call that names its `08-review-round-NN` stage before round N+1 starts. Subagent
    prompts are not scanned (a reviewer told to read the previous round's artifact would stretch that round), and
    subagents count toward the round whose window they started in. /pr-prepare rounds get per-row figures this way
    without hand-written overrides."""
    pat = re.compile(pr_ref(repo, pr).pattern.decode())
    turns, first_pr, mentions_by_round, prefix, earlier = [], None, {}, {}, []
    try:
        with open(session, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                ts = e.get("timestamp") or ""
                if e.get("type") != "assistant" or not ts:
                    continue
                turns.append(ts)
                content = (e.get("message") or {}).get("content")
                for c in content if isinstance(content, list) else []:
                    if not isinstance(c, dict) or c.get("type") != "tool_use" or c.get("name") in AGENT_TOOLS:
                        continue
                    blob = json.dumps(c.get("input"), ensure_ascii=False)
                    if first_pr is None and pat.search(blob):
                        first_pr = ts
                    if EARLIER_STAGE.search(blob):
                        earlier.append(ts)
                    for m in REVIEW_STAGE.finditer(blob):
                        n = int(m.group(2))
                        mentions_by_round.setdefault(n, []).append(ts)
                        prefix.setdefault(n, m.group(1))
    except OSError:
        return []
    if not mentions_by_round:
        return []
    turns.sort()
    after = lambda ts: next((t for t in turns if t > ts), ts + "~")   # `~` sorts after any ISO suffix
    rounds = sorted(mentions_by_round)
    first_round = min(mentions_by_round[rounds[0]])
    out, start = [], first_pr if first_pr and first_pr < first_round else first_round   # the refresh call itself mentions the PR, late
    prior = [t for t in earlier if t < first_round]
    if prior:
        start = max(start, after(max(prior)))
    for i, n in enumerate(rounds):
        nxt = min(mentions_by_round[rounds[i + 1]]) if i + 1 < len(rounds) else None
        own = [t for t in mentions_by_round[n] if nxt is None or t < nxt]
        if not own:
            continue   # first named in the same turn as the next round (e.g. one command touching both): no window of its own
        end = after(max(own))
        if end > start:
            out.append({"row": "%s — Code Review %d" % (prefix[n], n), "from": start, "to": end, "agents": [],
                        "agents_in_window": True})
        start = max(start, end)
    return out


def with_review_stages(ov_path, session, repo, pr, tmp):
    """The overrides file to pass to cost-report.py: the caller's, plus auto review-round stages for rows it lacks."""
    ov = {}
    if ov_path:
        try:
            with open(ov_path) as f:
                ov = json.load(f)
        except (OSError, ValueError):
            return ov_path   # leave a broken file to cost-report.py, which reports it
        if not isinstance(ov, dict):
            return ov_path
    if not isinstance(ov.get("stages") or [], list):
        return ov_path
    have = {norm_label(st.get("row", "")) for st in ov.get("stages") or [] if isinstance(st, dict)}
    extra = [st for st in review_stages(session, repo, pr) if norm_label(st["row"]) not in have]
    if not extra:
        return ov_path
    ov = dict(ov, stages=list(ov.get("stages") or []) + extra)
    p = os.path.join(tmp, "overrides.json")
    with open(p, "w") as f:
        json.dump(ov, f)
    return p


def first_commit_time(default_branch=None):
    """Committer time of the branch's first commit (window start for local Cursor sessions)."""
    bases = ["origin/" + default_branch] if default_branch else []
    if not bases:
        try:
            r = subprocess.run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], capture_output=True, text=True, timeout=15)
            if r.returncode == 0 and r.stdout.strip():
                bases.append(r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
        bases += ["origin/main", "origin/master"]
    for b in bases:
        try:
            r = subprocess.run(["git", "log", "--reverse", "--format=%cI", "%s..HEAD" % b], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.split()[0]
    return None


def run_cost_report(args):
    r = subprocess.run([sys.executable, os.path.join(HERE, "cost-report.py")] + args, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


# ------------------------------------------------------------------ outcome of a refresh
def unknown_outcome(reason, title):
    reason = short(reason) or "unspecified"
    return {"kind": "unknown", "reason": reason, "md": cost.unknown_report(reason, title), "stages": {},
            "body": "unknown (%s)" % reason}


def transcript_body(j):
    groups = j.get("groups") or {}
    pr_groups = [groups.get(g) or {} for g in cost.PR_GROUPS]
    tokens = sum(g.get("tokens") or 0 for g in pr_groups)
    if any(g.get("unpriced") for g in pr_groups):
        return "%s tokens (est., tokens only: some models have no price; skill development excluded)" % cost.fmt_n(tokens)
    audit = (groups.get("audit") or {}).get("cost") or 0
    return ("~$%.2f (est., PR total = core + quality gates + audit recording; audit overhead ~$%.2f, %.0f%%; "
            "skill development excluded)" % (j.get("pr_total_cost") or 0, audit, j.get("audit_share_pct") or 0))


def compute(args, cfg, svc):
    title = args.ticket or ""
    session = find_session(args.session, args.projects_dir, args.repo, args.pr)
    agent_id = os.environ.get("CURSOR_AGENT_ID") or cfg.get("cursor_agent_id") or ""
    email = cfg.get("cursor_user_email") or ""
    tmp = tempfile.mkdtemp(prefix="refresh-cost-")
    if session:
        model_prices = cfg.get("model_prices") if isinstance(cfg.get("model_prices"), dict) and cfg.get("model_prices") else None
        card = get_card(svc, cfg.get("price_region") or "us-east-1")
        if not card and not model_prices:
            return unknown_outcome("no rates", title)
        argv = ["--session", session, "--title", title, "--tier", str(cfg.get("price_tier") or "standard")]
        if card:
            p = os.path.join(tmp, "card.json")
            json.dump(card, open(p, "w"))
            argv += ["--rates", p]
        if model_prices:
            p = os.path.join(tmp, "model_prices.json")
            json.dump(model_prices, open(p, "w"))
            argv += ["--model-prices", p]
        ov = with_review_stages(args.overrides or os.environ.get("COST_OVERRIDES") or "", session, args.repo, args.pr, tmp)
        if ov:
            argv += ["--overrides", ov]
        rc, md, err = run_cost_report(argv)
        rcj, js, _ = run_cost_report(argv + ["--json"])
        if rc != 0 or rcj != 0:
            return unknown_outcome("script error: " + short(err), title)
        j = json.loads(js)
        stages = {}
        for st in j.get("stages") or []:
            stages[norm_label(st.get("row", ""))] = st
        priced = not any((j.get("groups") or {}).get(g, {}).get("unpriced") for g in cost.PR_GROUPS)
        return {"kind": "transcript", "reason": "", "md": md.rstrip("\n"), "stages": stages, "body": transcript_body(j),
                "session": os.path.splitext(os.path.basename(session))[0], "session_path": os.path.abspath(session),
                "cost": float(j.get("pr_total_cost") or 0) if priced else None}
    if agent_id or email:
        key_file = expand(cfg.get("cursor_api_key_source"))
        if not key_file:
            return unknown_outcome("Cursor API key not configured", title)
        since = args.since or os.environ.get("CURSOR_SINCE") or ""
        if email and not since:
            since = first_commit_time(args.default_branch) or ""
        if email and not since:
            return unknown_outcome("Cursor local window unknown (no commits on the branch yet)", title)
        try:
            ckey = fetch.read_key({"CURSOR_API_KEY_FILE": key_file})
        except FileNotFoundError:
            return unknown_outcome("Cursor API key not configured", title)
        data = {"source": "cursor", "fetched_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        try:
            if agent_id:
                data["cloud"] = fetch.fetch_cloud(agent_id, ckey)
            if email:
                s_ms, u_ms = fetch.to_ms(since), utc_now_ms()
                data["events"] = fetch.fetch_events(email, s_ms, u_ms, ckey)
                data["window"] = {"since": s_ms, "until": u_ms}
        except (fetch.FetchError, ValueError) as e:
            return unknown_outcome("Cursor API error: " + short(e, ckey), title)
        p = os.path.join(tmp, "cursor.json")
        json.dump(data, open(p, "w"))
        argv = ["--usage-source", "cursor", "--cursor-usage", p, "--title", title]
        rc, md, err = run_cost_report(argv)
        rcj, js, _ = run_cost_report(argv + ["--json"])
        if rc != 0 or rcj != 0:
            return unknown_outcome("script error: " + short(err, ckey), title)
        line = json.loads(js).get("total_line")
        if not line:
            return unknown_outcome("no Cursor usage found in the file", title)
        return {"kind": "cursor", "reason": "", "md": md.rstrip("\n"), "stages": {}, "body": line}
    return unknown_outcome("no Claude Code transcript and Cursor not configured", title)


# ------------------------------------------------------------------ README rewrite (pure functions)
def norm_label(s):
    s = re.sub(r"[\u2013\u2014-]+", "-", s or "")
    return " ".join(s.lower().split())


def strip_link(cell):
    m = re.match(r"\[([^\]]*)\]\([^)]*\)\s*$", cell.strip())
    return m.group(1) if m else cell.strip()


def parse_tokens(s):
    m = re.fullmatch(r"\s*([\d,]*\.?\d+)\s*([kKmM]?)\s*(?:tokens?)?\s*", s or "")
    if not m:
        return None
    return float(m.group(1).replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()]


def parse_cost(s):
    m = re.fullmatch(r"\s*~?\$([\d,]*\.?\d+).*", s or "")
    return float(m.group(1).replace(",", "")) if m else None


def fmt_tok(n):
    n = int(round(n))
    if n >= 1000000:
        return "%.1fM" % (n / 1e6)
    return "%dk" % int(round(n / 1000.0)) if n >= 1000 else str(n)


def close(a, b):
    return abs(a - b) <= 0.1 * max(abs(b), 1e-9)


def row_cells(label, status, existing, out):
    """(Tokens, Est. cost) for one README row."""
    num = re.match(r"\s*(\d+)", label)
    if "pending" in status.lower():
        return existing if any(existing) else ("—", "—")
    if num and num.group(1).zfill(2) in NO_MODEL_ROWS:
        return ("—", "—")
    if out["kind"] == "unknown":
        return ("unknown", "unknown")
    old_t, old_c = parse_tokens(existing[0]), parse_cost(existing[1])
    have_old = old_t is not None
    if out["kind"] == "cursor":
        return existing if have_old else ("n/a", "n/a")
    st = out["stages"].get(norm_label(label))
    if st is None or not st.get("tokens"):
        return existing if have_old else ("unknown", "unknown")
    new_t = st["tokens"]
    new_c = cost.fmt_c(st)
    new_cv = parse_cost(new_c)
    tok = existing[0] if have_old and close(old_t, new_t) else fmt_tok(new_t)
    if old_c is not None and new_cv is not None and close(old_c, new_cv):
        c = existing[1]
    else:
        c = new_c
    if out.get("grow_only") and have_old and old_t > new_t * 1.1:
        # this session priced only part of the PR; the row keeps its larger recorded figure
        return existing
    return (tok, c)


def split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def join_row(cells):
    return "| " + " | ".join(cells) + " |"


def is_sep(line):
    return bool(re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", line)) and "-" in line


def rewrite_table(lines, out):
    """Return (lines, index_after_table or None). Adds Tokens / Est. cost columns if the header lacks them."""
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and is_sep(lines[i + 1]):
            hdr = split_row(lines[i])
            if len(hdr) >= 3 and "status" in hdr[2].lower():
                break
        i += 1
    else:
        return lines, None
    hdr = split_row(lines[i])
    add = len(hdr) < 5
    if add:
        hdr = hdr[:3] + ["Tokens", "Est. cost"]
        lines[i] = join_row(hdr)
        lines[i + 1] = join_row(["------"] * 3 + ["--------", "-----------"])
    j = i + 2
    while j < len(lines) and lines[j].lstrip().startswith("|"):
        c = split_row(lines[j])
        c += [""] * (5 - len(c)) if len(c) < 5 else []
        label = strip_link(c[0])
        c[3], c[4] = row_cells(label, c[2], (c[3], c[4]), out)
        lines[j] = join_row(c[:5] + c[5:])
        j += 1
    return lines, j


def paragraphs_without(text, prefixes):
    """Drop paragraphs (blank-line separated) that start with one of the prefixes; return (text, removed list)."""
    kept, removed = [], []
    for p in re.split(r"\n\s*\n", text.rstrip("\n")):
        (removed if p.lstrip().startswith(prefixes) else kept).append(p)
    return "\n\n".join(kept), removed


READY_RESULT = "✅ Ready for external review"
DRAFT_RESULT = "✅ Pre-review complete — not marked ready for review (auto_ready: false)"
CONFIG_FAILED_RESULT = "⚠️ Pre-review complete — not marked ready for review (the pr-lifecycle config could not be loaded)"
NOT_READY_RESULTS = ("**Result:** " + DRAFT_RESULT, "**Result:** " + CONFIG_FAILED_RESULT)


def rewrite_readme(text, out, total_line, final, result=None):
    lines = text.rstrip("\n").split("\n")
    lines, after = rewrite_table(lines, out)
    # exactly one Total line: replace the first, drop any others
    idx = [k for k, ln in enumerate(lines) if ln.startswith("Total:")]
    if idx:
        lines[idx[0]] = total_line
        for k in reversed(idx[1:]):
            del lines[k]
    else:
        pos = len(lines) if after is None else min(after, len(lines))
        block = [total_line]
        if pos > 0 and lines[pos - 1].strip():
            block.insert(0, "")
        if pos < len(lines) and lines[pos].strip():
            block.append("")
        lines[pos:pos] = block
    body = "\n".join(lines)
    cost_par = "**Cost:** " + out["body"]
    if final:
        body, removed = paragraphs_without(body, ("**Result:**", "**Cost:**"))
        old = next((p for p in removed if p.lstrip().startswith("**Result:**")), None)
        if result:
            res = "**Result:** " + result
        elif old and old.strip() not in NOT_READY_RESULTS:
            res = old.strip()
        else:  # no Result yet, or a not-ready one from an earlier run that this run replaces
            res = "**Result:** " + READY_RESULT
        return body.rstrip("\n") + "\n\n" + res + "\n\n" + cost_par + "\n"
    if re.search(r"(?m)^\*\*Cost:\*\*", body):
        body = re.sub(r"(?m)^\*\*Cost:\*\*.*$", lambda m: cost_par, body)
    return body.rstrip("\n") + "\n"


def total_line_for(out, base, repo, pr, final):
    line = "Total: %s — [09 — Cost](%s/%s/%s/09-cost)" % (out["body"], base.rstrip("/"), repo, pr)
    return line if final else line + " — interim"


# ------------------------------------------------------------------ modes
def setup(args):
    cfg_path = args.config or os.path.join(HERE, "pr-lifecycle.yml")
    cfg = load_config(cfg_path)
    base = args.base_url or cfg.get("artifacts_base_url") or ""
    key_file = args.key_file or cfg.get("artifacts_api_key_source") or ""
    if not base:
        raise ServiceError("artifacts service not configured (no artifacts_base_url in the user config)")
    key = read_api_key(key_file)
    if not key:
        raise ServiceError("artifacts API key not found (artifacts_api_key_source in the user config)")
    return cfg, Service(base, key, args.repo, args.pr)


# ------------------------------------------------------------------ cumulative cost (per-session ledger)
LEDGER = re.compile(r"<!--\s*cost-ledger:\s*(\{.*?\})\s*-->")


def parse_ledger(cost_md, readme):
    """Previously recorded cost -> {"sessions": {id: usd}, "legacy": usd|None}. A 09-cost with no ledger (written before
    the ledger existed) contributes its README `Total:` figure as a `legacy` floor, since its sessions are unknown."""
    m = LEDGER.search(cost_md or "")
    if m:
        try:
            d = json.loads(m.group(1))
            sess = {str(k): float(v) for k, v in (d.get("sessions") or {}).items()}
            leg = d.get("legacy")
            return {"sessions": sess, "legacy": float(leg) if leg is not None else None}
        except (ValueError, TypeError, AttributeError):
            pass
    line = next((ln for ln in (readme or "").splitlines() if ln.startswith("Total:")), "")
    leg = parse_cost(line[len("Total:"):]) if cost_md else None
    return {"sessions": {}, "legacy": leg}


def merge_ledger(prior, new):
    """Cost never regresses: a session keeps the higher of its recorded and newly priced figure, sessions not priced
    this run keep their recorded figure, and the total is never below the legacy floor. A bare-stem entry whose stem now
    collides is one of the new pair but can't be told which, so its figure moves into the floor instead of vanishing.
    -> (sessions, total, legacy)."""
    sessions = dict(prior["sessions"])
    legacy = prior["legacy"]
    for sid in new:
        if "@" in sid and sid.split("@", 1)[0] not in new:
            bare = sessions.pop(sid.split("@", 1)[0], None)  # recorded before this stem collided: re-priced below under its hashed key
            if bare is not None:
                legacy = max(legacy or 0.0, bare)
    for sid, c in new.items():
        sessions[sid] = max(c, sessions.get(sid, 0.0))
    return sessions, max(sum(sessions.values()), legacy or 0.0), legacy


def drop_sessions(recorded, ids):
    """Recorded ledger without the given sessions. An id is a ledger key, or a bare stem that names exactly one entry.
    The legacy floor stays: its sessions are unknown. Raises ValueError for an id that matches nothing or several."""
    sessions = dict(recorded["sessions"])
    for i in ids:
        hits = [k for k in sessions if k == i] or [k for k in sessions if k.split("@", 1)[0] == i]
        if len(hits) != 1:
            raise ValueError("--drop-session %s: %s (recorded: %s)" % (i, "matches several sessions, use the full key" if hits else "no such session", ", ".join(sorted(sessions)) or "none"))
        del sessions[hits[0]]
    return {"sessions": sessions, "legacy": recorded["legacy"]}


def ledger_md(md, sessions, legacy, total):
    """The report is priced from the primary session only; its PR total row is rewritten to the cumulative total so the
    stage the README links to never shows a lower number than the ledger under it."""
    row = "| **PR total (all sessions)** | | | | **~$%.2f** | n/a |\n\n_The group rows above price the primary session only; the cumulative total is the sum of the sessions below._" % total
    md, n = re.subn(r"^\| \*\*PR total\*\* \|.*$", lambda m: row, md, count=1, flags=re.M)
    rows = "\n".join("| `%s` | $%.2f |" % (sid, c) for sid, c in sorted(sessions.items()))
    if legacy is not None:
        rows += "\n| (earlier sessions, recorded total) | $%.2f floor |" % legacy
    blob = json.dumps({"v": 1, "sessions": {k: round(v, 4) for k, v in sessions.items()}, "legacy": legacy}, sort_keys=True)
    return "%s\n\n## Sessions (cumulative PR total)\n\n| Session | PR total |\n|---|---|\n%s\n\n<!-- cost-ledger: %s -->" % (md.rstrip("\n"), rows, blob)


def compute_all(args, cfg, svc, known=()):
    """Price every --session (default: the one find_session picks). The first is primary: it supplies the report and the row cells.
    A session is identified by its file stem. Two files with the same stem are kept apart by a path hash, used whenever the
    stems collide in this run or the recorded ledger already holds a hashed entry for that stem (`known`), so a later
    refresh of just one of them still lands on its own entry."""
    outs = []
    for s in args.session or [""]:
        a = argparse.Namespace(**dict(vars(args), session=s))
        try:
            outs.append(compute(a, cfg, svc))
        except Exception as e:
            outs.append(unknown_outcome("script error: " + short(e, svc.key), args.ticket or ""))
    stems = [o["session"] for o in outs if o.get("session")]
    hashed = {k.split("@", 1)[0] for k in known if "@" in k}
    for o in outs:
        if o.get("session") and (stems.count(o["session"]) > 1 or o["session"] in hashed):
            o["session"] += "@" + format(zlib.crc32(o["session_path"].encode()), "08x")
    return outs


def do_refresh(args):
    cfg, svc = setup(args)
    existing, readme = svc.get("09-cost"), svc.get("README")
    recorded = parse_ledger(existing, readme)
    if args.drop_session:
        recorded = drop_sessions(recorded, args.drop_session)
    outs = compute_all(args, cfg, svc, known=recorded["sessions"])
    out = outs[0]
    floor = max(sum(recorded["sessions"].values()), recorded["legacy"] or 0.0)
    prior = {"sessions": {}, "legacy": None} if args.allow_decrease else recorded
    if args.drop_session and not any(o["kind"] == "transcript" and o.get("cost") is not None for o in outs):
        raise ValueError("--drop-session needs a priced session in the same run to rewrite 09-cost; pass --session <good transcript>")
    priced = {o["session"]: o["cost"] for o in outs if o["kind"] == "transcript" and o.get("cost") is not None}
    kept = ""
    if not priced:
        if floor > 0:   # nothing priceable this run: never replace a recorded figure with `unknown` / Cursor / tokens-only
            gave = out["body"]
            m = re.search(r"^Total:\s*(.*?)\s+\u2014\s+\[09", readme or "", re.M)
            out = {"kind": "kept", "stages": {}, "md": existing, "reason": "",
                   "body": m.group(1) if m else "~$%.2f (est., recorded PR total)" % floor}
            if existing is not None:   # same content, newer version: keeps 09-cost fresh for --check-fresh
                svc.post("09-cost", existing)
            kept = " (kept: this refresh gave %s; pass --allow-decrease to overwrite)" % gave
    else:
        sessions, total, legacy = merge_ledger(prior, priced)
        if total > sum(priced.values()) + 0.005:
            kept = " (kept: recorded ~$%.2f from sessions not priced this run)" % (total - sum(priced.values()))
        out = dict(outs[0] if outs[0].get("cost") is not None else next(o for o in outs if o.get("cost") is not None))
        out["body"] = re.sub(r"^~\$[\d,]*\.?\d+", "~$%.2f" % total, out["body"])
        out["md"] = ledger_md(out["md"], sessions, legacy, total)
        out["grow_only"] = not args.drop_session and (bool(kept) or len(sessions) > 1)   # the rows price the primary session only: they must not fall below a recorded figure covering several
    if out["kind"] != "kept":
        svc.post("09-cost", out["md"])
    if readme is None:
        note = " (no README stage to update)"
    else:
        svc.post("README", rewrite_readme(readme, out, total_line_for(out, svc.base, svc.repo, svc.pr, args.final), args.final, result_text(args)))
        note = ""
    return "Cost: %s%s%s%s" % (out["body"], "" if args.final else " (interim)", note, kept)


def parse_ts(v):
    if isinstance(v, (int, float)):
        return datetime.datetime.fromtimestamp(v / 1000.0 if v > 1e11 else v, datetime.timezone.utc)
    d = datetime.datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def do_check_fresh(args):
    """-> list of problems (empty = fresh)."""
    _, svc = setup(args)
    latest = {}
    for a in svc.list():
        if not isinstance(a, dict) or not a.get("stage"):
            continue
        try:
            t = parse_ts(a.get("createdAt"))
        except (ValueError, TypeError):
            raise ServiceError("stage %s has no readable createdAt" % a["stage"])
        if a["stage"] not in latest or t > latest[a["stage"]]:
            latest[a["stage"]] = t
    problems = []
    if "09-cost" not in latest:
        problems.append("no 09-cost artifact exists")
    else:
        newer = sorted((t, s) for s, t in latest.items() if s not in SKIP_STAGES and t > latest["09-cost"])
        if newer:
            problems.append("09-cost (%s) is older than %s (%s)" % (
                latest["09-cost"].strftime("%Y-%m-%dT%H:%M:%SZ"), ", ".join(s for _, s in newer), newer[-1][0].strftime("%Y-%m-%dT%H:%M:%SZ")))
    readme = svc.get("README")
    line = next((ln for ln in (readme or "").splitlines() if ln.startswith("Total:")), None)
    if readme is None:
        problems.append("README stage does not exist")
    elif line is None:
        problems.append("README has no `Total:` line")
    elif re.search(r"\binterim\b", line):
        problems.append("README `Total:` line is still marked interim")
    return problems


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)

    def parse_args(self, *a, **kw):
        args = super().parse_args(*a, **kw)
        if not args.final and (args.result or args.draft or args.config_failed):
            self.error("--result, --draft and --config-failed need --final")
        return args


def result_text(args):
    return DRAFT_RESULT if args.draft else CONFIG_FAILED_RESULT if args.config_failed else args.result


def build_parser():
    ap = Parser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--refresh", action="store_true", help="regenerate 09-cost and the README cost cells")
    g.add_argument("--check-fresh", action="store_true", help="pre-ready gate: 09-cost newer than the steps, README Total final")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--pr", required=True)
    ap.add_argument("--ticket", default="", help="Jira key or PR title for the 09-cost heading")
    ap.add_argument("--final", action="store_true", help="drop `interim`; add the Result / Cost footer paragraphs")
    res = ap.add_mutually_exclusive_group()
    res.add_argument("--result", default="", help="with --final: text of the **Result:** paragraph (default: keep, else READY_RESULT; a not-ready Result becomes READY_RESULT)")
    res.add_argument("--draft", action="store_true", help="with --final: Result is DRAFT_RESULT (auto_ready false)")
    res.add_argument("--config-failed", action="store_true", help="with --final: Result is CONFIG_FAILED_RESULT (the config couldn't be loaded)")
    ap.add_argument("--overrides", default="", help="stages overrides JSON (default: $COST_OVERRIDES)")
    ap.add_argument("--session", action="append", default=[], help="Claude Code session .jsonl; repeat for each session that worked on the PR (default: newest transcript that mentions this PR, see find_session)")
    ap.add_argument("--allow-decrease", action="store_true", help="ignore the recorded cumulative total and start over from the sessions given")
    ap.add_argument("--drop-session", action="append", default=[], metavar="ID", help="remove a wrongly recorded session from the ledger (its key, or its file stem if unambiguous) and lower the total accordingly; the run must still price a --session. The legacy floor stays")
    ap.add_argument("--projects-dir", default="", help=argparse.SUPPRESS)
    ap.add_argument("--since", default="", help="Cursor local window start (default: $CURSOR_SINCE, else the branch's first commit)")
    ap.add_argument("--default-branch", default="")
    ap.add_argument("--config", default="", help=argparse.SUPPRESS)
    ap.add_argument("--base-url", default="", help=argparse.SUPPRESS)
    ap.add_argument("--key-file", default="", help=argparse.SUPPRESS)
    return ap


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    checking = "--check-fresh" in argv
    try:
        args = build_parser().parse_args(argv)
    except ValueError as e:
        if checking:
            print("cost check failed: %s" % e, file=sys.stderr)
            return 2
        print("Cost: unknown (script error: %s)" % short(e))
        return 0
    if checking:
        try:
            problems = do_check_fresh(args)
        except Exception as e:
            print("cost NOT fresh: cannot verify (%s)" % short(e), file=sys.stderr)
            return 1
        if problems:
            for p in problems:
                print("cost NOT fresh: %s. Run `refresh-cost.py --refresh --final` and check again." % p, file=sys.stderr)
            return 1
        print("cost fresh: 09-cost is current and the README Total is final")
        return 0
    try:
        print(do_refresh(args))
    except Exception as e:
        print("Cost: unknown (%s)" % short(e if isinstance(e, ServiceError) else "script error: %s" % e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
