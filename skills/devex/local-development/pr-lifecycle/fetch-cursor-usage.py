#!/usr/bin/env python3
"""Fetch Cursor usage and write the normalized JSON that `cost-report.py --usage-source cursor` reads.

Stdlib only. Usage:
  CURSOR_API_KEY_FILE=~/.env.cursor fetch-cursor-usage.py --agent-id bc-... [--out usage.json]
  CURSOR_API_KEY_FILE=~/.env.cursor fetch-cursor-usage.py --user-email me@co.com \\
      --since 2026-10-02T09:00:00Z --until 2026-10-02T17:00:00Z [--out usage.json]
  (both flag groups may be given together; output has both parts)

The API key is read from the file named by the CURSOR_API_KEY_FILE environment variable (set by
pr-lifecycle from the user-config key `cursor_api_key_source`): a line `CURSOR_API_KEY=<key>`.
It is never accepted as a command-line argument and never printed.

Endpoints (Basic auth, key as username, empty password):
  Cloud Agent  GET  https://api.cursor.com/v1/agents/{id}/usage    (per-run input/output/cache-write/cache-read tokens; no cost)
  Admin API    POST https://api.cursor.com/teams/filtered-usage-events
               body: startDate/endDate (epoch ms, inclusive), email, page (1-indexed), pageSize (<= 1000)
               needs a key with Admin API access; data is aggregated hourly and may lag.

Output: {"source": "cursor", "fetched_at": ISO, "cloud": {"agentId", "totalUsage", "runs"}?,
         "events": [usageEvents...]?, "window": {"since": ms, "until": ms}?}
Exit 0 on success; 2 for usage errors; 3 when the key is not configured; 4 for an API error
(message on stderr starts with `Cursor API error:`).
"""
import argparse, base64, datetime, json, os, re, sys, urllib.error, urllib.request

BASE = "https://api.cursor.com"
MAX_PAGES = 50
PAGE_SIZE = 1000
TIMEOUT = 30


class FetchError(Exception):
    pass


def read_key(env=None):
    env = os.environ if env is None else env
    path = env.get("CURSOR_API_KEY_FILE", "")
    if not path:
        raise FileNotFoundError("Cursor API key not configured")
    try:
        with open(os.path.expanduser(path)) as f:
            for ln in f:
                m = re.match(r"\s*(?:export\s+)?CURSOR_API_KEY=(.*)$", ln)
                if m and m.group(1).strip().strip("'\""):
                    return m.group(1).strip().strip("'\"")
    except OSError:
        pass
    raise FileNotFoundError("Cursor API key not configured")


def http_json(method, url, key, body=None):
    """One JSON request. Raises FetchError with a short message that never contains the key."""
    auth = base64.b64encode(("%s:" % key).encode()).decode()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Basic " + auth, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise FetchError("HTTP %d from %s" % (e.code, url.split("?")[0].replace(BASE, "")))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise FetchError("%s calling %s" % (type(e).__name__, url.split("?")[0].replace(BASE, "")))


def to_ms(v):
    """ISO 8601 (Z or offset; naive = UTC) or epoch milliseconds -> int ms."""
    s = str(v).strip()
    if re.fullmatch(r"\d{10,}", s):
        return int(s)
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("bad time %r (use ISO 8601 or epoch ms)" % v)
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return int(d.timestamp() * 1000)


def fetch_cloud(agent_id, key, run_id=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", agent_id):
        raise ValueError("bad agent id %r" % agent_id)
    url = "%s/v1/agents/%s/usage" % (BASE, agent_id) + ("?runId=%s" % run_id if run_id else "")
    r = http_json("GET", url, key)
    if not isinstance(r, dict) or not isinstance(r.get("totalUsage"), dict):
        raise FetchError("unexpected Get Agent Usage response (no totalUsage)")
    return {"agentId": agent_id, "totalUsage": r["totalUsage"], "runs": r.get("runs") or []}


def fetch_events(email, since_ms, until_ms, key):
    events = []
    for page in range(1, MAX_PAGES + 1):
        r = http_json("POST", BASE + "/teams/filtered-usage-events", key,
                      {"startDate": since_ms, "endDate": until_ms, "email": email, "page": page, "pageSize": PAGE_SIZE})
        if not isinstance(r, dict) or not isinstance(r.get("usageEvents"), list):
            raise FetchError("unexpected filtered-usage-events response (no usageEvents)")
        events += r["usageEvents"]
        if not (r.get("pagination") or {}).get("hasNextPage"):
            return events
    raise FetchError("more than %d pages of usage events; narrow the window" % MAX_PAGES)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--agent-id", help="Cursor Cloud Agent id (bc-...)")
    ap.add_argument("--user-email", help="local Cursor sessions: Admin API events for this user")
    ap.add_argument("--since", help="window start, ISO 8601 or epoch ms (with --user-email)")
    ap.add_argument("--until", help="window end, ISO 8601 or epoch ms (default: now)")
    ap.add_argument("--out", help="write here instead of stdout")
    a = ap.parse_args(argv)
    if not a.agent_id and not a.user_email:
        ap.error("give --agent-id and/or --user-email")
    if a.user_email and not a.since:
        ap.error("--user-email needs --since")
    try:
        since = to_ms(a.since) if a.since else None
        until = to_ms(a.until) if a.until else int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)
    except ValueError as e:
        ap.error(str(e))
    if since is not None and since > until:
        ap.error("--since is after --until")
    try:
        key = read_key()
    except FileNotFoundError as e:
        sys.stderr.write("%s\n" % e)
        return 3
    out = {"source": "cursor", "fetched_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    try:
        if a.agent_id:
            out["cloud"] = fetch_cloud(a.agent_id, key)
        if a.user_email:
            out["events"] = fetch_events(a.user_email, since, until, key)
            out["window"] = {"since": since, "until": until}
    except (FetchError, ValueError) as e:
        sys.stderr.write("Cursor API error: %s\n" % e)
        return 4
    text = json.dumps(out, indent=1)
    if a.out:
        with open(a.out, "w") as f:
            f.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
