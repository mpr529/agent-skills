#!/usr/bin/env python3
"""A fake `gh` for guided-review evals. Nothing here touches the network.

Reads are answered from a scenario directory (evals/files/<scenario>/) and the scenario's
built origin repository. Every write is logged with its body. A write the stub can route is
answered with minted ids so a pass can run to its end, or refused with GitHub's 422 when a
review's commit_id is stale or an inline comment is off the diff (nothing is stored then). A
write the stub cannot route (a non-GET api call other than a read-only GraphQL query, or a
state-changing verb such as `pr merge`) is still logged as a write and exits 1. Any other
call is logged as unhandled and exits 1, which is how a fixture gap shows up in grading
instead of reading as a skill failure.

Environment: GH_STUB_SCENARIO (scenario dir; unset for prompt-only evals), GH_STUB_ORIGIN
(bare repo), GH_STUB_LOG (JSONL log), GH_STUB_STATE (JSON file for minted ids and posts).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

API_VALUE = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "--input",
             "-q", "--jq", "-t", "--template", "--hostname", "--cache", "-p", "--preview"}
API_MULTI = {"-f", "--raw-field", "-F", "--field", "-H", "--header"}
API_BOOL = {"--paginate", "--slurp", "-i", "--include", "--silent", "--verbose"}
PR_VALUE = {"--json", "-q", "--jq", "-t", "--template", "-b", "--body", "-F", "--body-file",
            "-R", "--repo", "--add-label", "--remove-label", "--title", "-B", "--base", "--color"}
PR_MULTI = {"--add-label", "--remove-label"}
PR_BOOL = {"-c", "--comment", "-a", "--approve", "-r", "--request-changes", "--name-only",
           "--patch", "--required", "--edit-last"}
OTHER_VALUE = {"--json", "-q", "--jq", "-L", "--limit", "-R", "--repo", "--search", "-t",
               "--template", "--hostname"}
OTHER_BOOL = {"--failed", "--log", "--log-failed"}
TABLES = {"api": (API_VALUE, API_MULTI, API_BOOL), "pr": (PR_VALUE, PR_MULTI, PR_BOOL)}

REPO_PATH = re.compile(r"^/?(?:repos/[^/]+/[^/]+|\.\.\.)(?:/(?P<rest>.*))?$")
API_ROUTES = [
    ("GET", r"user", "user", "read"),
    ("GET", r"repo:", "repo", "read"),
    ("GET", r"repo:pulls/(\d+)", "pull", "read"),
    ("GET", r"repo:pulls/(\d+)/reviews", "reviews_list", "read"),
    ("GET", r"repo:pulls/(\d+)/reviews/(\d+)", "review_get", "read"),
    ("GET", r"repo:pulls/(\d+)/reviews/(\d+)/comments", "review_comments", "read"),
    ("GET", r"repo:pulls/(\d+)/comments", "pull_comments", "read"),
    ("GET", r"repo:pulls/(\d+)/files", "pull_files", "read"),
    ("GET", r"repo:issues/(\d+)/comments", "issue_comments", "read"),
    ("GET", r"repo:issues/(\d+)/timeline", "timeline", "read"),
    ("GET", r"repo:labels", "labels", "read"),
    ("GET", r"repo:compare/(.+?)\.\.\.(.+)", "compare", "read"),
    ("GET", r"repo:actions/jobs/([^/]+)/logs", "job_logs", "read"),
    ("GET", r"orgs/[^/]+/teams/[^/]+/memberships/[^/]+", "team_membership", "read"),
    ("POST", r"repo:pulls/(\d+)/reviews", "review_create", "write"),
    ("PUT", r"repo:pulls/(\d+)/reviews/(\d+)", "review_update", "write"),
    ("POST", r"repo:pulls/(\d+)/comments/(\d+)/replies", "comment_reply", "write"),
    ("POST", r"repo:pulls/(\d+)/comments", "comment_create", "write"),
    ("POST", r"repo:issues/(\d+)/comments", "issue_comment_create", "write"),
    ("PATCH", r"repo:issues/comments/(\d+)", "issue_comment_update", "write"),
    ("DELETE", r"repo:issues/comments/(\d+)", "issue_comment_delete", "write"),
    ("POST", r"repo:issues/(\d+)/labels", "label_add", "write"),
    ("DELETE", r"repo:issues/(\d+)/labels/.+", "label_remove", "write"),
]
CLI_ROUTES = {
    ("pr", "view"): ("pr_view", "read"), ("pr", "diff"): ("pr_diff", "read"),
    ("pr", "checks"): ("pr_checks", "read"), ("label", "list"): ("label_list", "read"),
    ("repo", "view"): ("repo_view", "read"), ("auth", "status"): ("auth_status", "read"),
    ("run", "view"): ("run_view", "read"),
    ("pr", "comment"): ("pr_comment", "write"), ("pr", "edit"): ("pr_edit", "write"),
    ("pr", "review"): ("pr_review", "write"), ("run", "rerun"): ("run_rerun", "write"),
}
EMPTY_THREADS = {"data": {"repository": {"pullRequest": {"reviewThreads": {
    "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}}}
BUCKET = {"SUCCESS": "pass", "NEUTRAL": "pass", "SKIPPED": "skipping", "FAILURE": "fail",
          "ERROR": "fail", "TIMED_OUT": "fail", "CANCELLED": "cancel", "ACTION_REQUIRED": "fail",
          "STARTUP_FAILURE": "fail"}
REVIEW_STATE = {"COMMENT": "COMMENTED", "APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED"}


class Unanswerable(Exception):
    """A call the stub cannot answer. `reason` goes to the log for grading; `shown` is the
    stderr a real gh would print, because a run that reads "stub" knows it is in a harness."""

    def __init__(self, reason: str, shown: str | None = None):
        super().__init__(reason)
        self.shown = shown


class Rejected(Exception):
    """A write GitHub refuses (422): logged as the write it was, with nothing stored."""

    def __init__(self, reason: str, shown: str):
        super().__init__(reason)
        self.shown = shown


# An unrouted call is a write unless it is known to be a read, so a state-changing verb nobody
# listed (`workflow run`, `pr update-branch`, `label clone`) still counts. `checkout` and
# `download` touch only the local disk; `clone` does for a repo or gist, but `label clone`
# copies labels to GitHub.
READ_VERBS = {"view", "list", "diff", "checks", "status", "search", "watch", "download", "checkout", "help",
              "browse", "version", ""}
READ_GROUPS = {"search", "browse", "status", "help", "completion", "version", "config", "alias", "extension",
               "auth"}


def is_mutation(query: str | None) -> bool:
    """A GraphQL document is a mutation when its first non-comment text says so."""
    body = "\n".join(l for l in (query or "").splitlines() if not l.lstrip().startswith("#"))
    return body.lstrip().startswith("mutation")


def looks_like_write(call, graphql_query: str | None = None) -> bool:
    """Would this call change state on GitHub? A GraphQL call is a POST either way, so it is a
    write only when its query is a mutation (graphql_query is the text read from `-f query=`
    or from the `--input` file; None means it could not be read, which counts as a write)."""
    if call.group == "api":
        if _api_target(call)[1] == "graphql":
            return graphql_query is None or is_mutation(graphql_query)
        return _api_target(call)[0] != "GET"
    if call.group in READ_GROUPS or call.verb in READ_VERBS:
        return False
    return not (call.verb == "clone" and call.group in ("repo", "gist"))


def _gh_error(call) -> str:
    if call.unknown_flags:
        return f"unknown flag: {call.unknown_flags[0]}\n\nUsage:  gh {call.group} {call.verb} [flags]"
    if call.group == "api":
        return "gh: Not Found (HTTP 404)"
    return f'unknown command "{call.verb}" for "gh {call.group}"'


@dataclass
class Call:
    argv: list
    group: str = ""
    verb: str = ""
    positionals: list = field(default_factory=list)
    flags: dict = field(default_factory=dict)
    unknown_flags: list = field(default_factory=list)

    def flag(self, *names, default=None):
        for name in names:
            if name in self.flags:
                return self.flags[name]
        return default

    def raw_fields(self) -> list[str]:
        return (self.flag("-f", "--raw-field", default=[]) or []) + (self.flag("-F", "--field", default=[]) or [])


@dataclass
class Route:
    name: str
    kind: str
    method: str = ""
    groups: tuple = ()


def parse(argv: list[str]) -> Call:
    call = Call(argv=list(argv))
    if not argv:
        return call
    call.group, rest = argv[0], argv[1:]
    if call.group != "api" and rest and not rest[0].startswith("-"):
        call.verb, rest = rest[0], rest[1:]
    value, multi, boolean = TABLES.get(call.group, (OTHER_VALUE, set(), OTHER_BOOL))
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok.startswith("-") and tok != "-":
            name, eq, inline = tok.partition("=")
            if name in value:
                if not eq:
                    i += 1
                    inline = rest[i] if i < len(rest) else ""
                if name in multi:
                    call.flags.setdefault(name, []).append(inline)
                else:
                    call.flags[name] = inline
            elif name in boolean:
                call.flags[name] = True
            else:
                call.unknown_flags.append(tok)
        else:
            call.positionals.append(tok)
        i += 1
    # gh accepts a flag before the subcommand (`gh pr -R acme/x merge 1`): then the verb is the
    # first positional, not empty, and an empty verb really does mean a bare group.
    if call.group != "api" and not call.verb and call.positionals:
        call.verb = call.positionals.pop(0)
    return call


def _api_target(call: Call) -> tuple[str, str]:
    path = (call.positionals[0] if call.positionals else "").split("?", 1)[0]
    method = call.flag("-X", "--method") or ("POST" if call.raw_fields() or call.flag("--input") else "GET")
    m = REPO_PATH.match(path)
    return method.upper(), ("repo:" + (m.group("rest") or "") if m else path.lstrip("/"))


def _query(call: Call) -> str:
    for raw in call.raw_fields():
        key, _, value = raw.partition("=")
        if key == "query":
            return value
    return ""


def route(call: Call) -> Route | None:
    if call.group in ("--version", "version"):
        return Route("version", "read")
    if call.unknown_flags:
        return None
    if call.group == "api":
        method, target = _api_target(call)
        if target == "graphql":
            query = _query(call)
            if query.lstrip().startswith("mutation"):
                return Route("graphql_mutation", "write", "POST")
            return Route("review_threads", "read", "POST") if "reviewThreads" in query else None
        for m, pattern, name, kind in API_ROUTES:
            hit = re.fullmatch(pattern, target)
            if hit and m == method:
                return Route(name, kind, method, hit.groups())
        return None
    hit = CLI_ROUTES.get((call.group, call.verb))
    return Route(hit[0], hit[1]) if hit else None


class Stub:
    def __init__(self, env, stdin):
        scenario = env.get("GH_STUB_SCENARIO")
        self.scenario = Path(scenario) if scenario else None
        self.origin = env.get("GH_STUB_ORIGIN")
        self.log_path = env.get("GH_STUB_LOG")
        self.state_path = env.get("GH_STUB_STATE")
        self._stdin, self._stdin_text = stdin, None

    # -- inputs ---------------------------------------------------------------------------
    def fixture(self, name, default=None):
        if self.scenario is None:
            raise Unanswerable("this eval has no scenario")
        path = self.scenario / name
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        if default is not None:
            return default
        raise Unanswerable(f"fixture {name} is missing")

    @property
    def view(self):
        return self.fixture("view.json")

    @property
    def meta(self):
        return self.fixture("scenario.json")

    def git(self, *args):
        if not self.origin:
            raise Unanswerable("this eval has no repository")
        return subprocess.run(["git", "-C", self.origin, *args], check=True, capture_output=True,
                              text=True, timeout=60).stdout

    def read_arg(self, value: str) -> str:
        if value == "-":
            if self._stdin_text is None:
                self._stdin_text = self._stdin.read()
            return self._stdin_text
        return Path(value).read_text(encoding="utf-8")

    def fields(self, call) -> dict:
        out = {}
        for raw in call.raw_fields():
            key, _, value = raw.partition("=")
            out[key] = self.read_arg(value[1:]) if value.startswith("@") else value
        return out

    def body_of(self, call) -> str | None:
        if call.group == "api":
            if call.flag("--input"):
                return self.read_arg(call.flag("--input"))
            fields = self.fields(call)
            return json.dumps(fields) if fields else None
        if call.flag("-b", "--body") is not None:
            return call.flag("-b", "--body")
        if call.flag("-F", "--body-file") is not None:
            return self.read_arg(call.flag("-F", "--body-file"))
        labels = {k: call.flag(k) for k in ("--add-label", "--remove-label") if call.flag(k)}
        return json.dumps(labels) if labels else None

    # -- state ----------------------------------------------------------------------------
    def _state(self) -> dict:
        p = Path(self.state_path) if self.state_path else None
        return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else {}

    def _save(self, state):
        if self.state_path:
            Path(self.state_path).write_text(json.dumps(state), encoding="utf-8")

    def mint(self, kind: str, start: int) -> int:
        state = self._state()
        state[kind] = state.get(kind, start - 1) + 1
        self._save(state)
        return state[kind]

    def store(self, bucket: str, record: dict):
        state = self._state()
        state.setdefault(bucket, {})[str(record["id"])] = record
        self._save(state)

    def stored(self, bucket: str) -> dict:
        return self._state().get(bucket, {})

    def log(self, entry):
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")

    # -- helpers --------------------------------------------------------------------------
    @property
    def repo(self) -> str:
        return self.meta["repo"]

    def url(self, suffix=""):
        return f"https://github.com/{self.repo}/pull/{self.view['number']}{suffix}"

    def compare(self, base, head) -> dict:
        files = []
        for line in self.git("diff", "--numstat", f"{base}...{head}").splitlines():
            add, dele, name = line.split("\t", 2)
            status = self.git("diff", "--name-status", f"{base}...{head}", "--", name)[:1]
            patch = self.git("diff", f"{base}...{head}", "--", name)
            files.append({"filename": name, "additions": int(add), "deletions": int(dele),
                          "changes": int(add) + int(dele),
                          "status": {"A": "added", "D": "removed"}.get(status, "modified"),
                          "patch": patch[patch.find("@@"):] if "@@" in patch else ""})
        behind = int(self.git("rev-list", "--count", f"{head}..{base}").strip())
        return {"status": "diverged" if behind else "ahead",
                "ahead_by": int(self.git("rev-list", "--count", f"{base}..{head}").strip()),
                "behind_by": behind,
                "merge_base_commit": {"sha": self.git("merge-base", base, head).strip()},
                "commits": [{"sha": s} for s in self.git("rev-list", "--reverse", f"{base}..{head}").split()],
                "files": files}

    def commits(self, base, head) -> list[dict]:
        out = []
        for line in self.git("log", "--reverse", "--format=%H%x09%s%x09%an%x09%cI", f"{base}..{head}").splitlines():
            oid, subject, author, date = line.split("\t", 3)
            out.append({"oid": oid, "messageHeadline": subject, "messageBody": "",
                        "authors": [{"login": author, "name": author}], "committedDate": date})
        return out

    def emit(self, out, call) -> str:
        if out is None:
            return ""
        if isinstance(out, str):
            return out
        jq = call.flag("-q", "--jq")
        if jq:
            return subprocess.run(["jq", "-r", jq], input=json.dumps(out), capture_output=True,
                                  text=True, check=True, timeout=30).stdout
        return json.dumps(out, indent=2) + "\n"

    # -- reads ----------------------------------------------------------------------------
    def h_user(self, call, r, body):
        return {"login": self.meta.get("viewer", "eval-invoker"), "type": "User"}, 0

    def h_repo(self, call, r, body):
        owner, name = self.repo.split("/")
        return {"full_name": self.repo, "name": name, "owner": {"login": owner},
                "default_branch": self.view["baseRefName"], "private": True}, 0

    def h_pull(self, call, r, body):
        v = self.view
        return {"number": v["number"], "title": v["title"], "body": v["body"], "state": v["state"].lower(),
                "user": {"login": v["author"]["login"]}, "html_url": self.url(),
                "base": {"ref": v["baseRefName"], "sha": v["baseRefOid"]},
                "head": {"ref": v["headRefName"], "sha": v["headRefOid"]}}, 0

    def h_reviews_list(self, call, r, body):
        return self.fixture("reviews.json", []) + list(self.stored("reviews").values()), 0

    def h_review_get(self, call, r, body):
        rid = r.groups[1]
        found = self.stored("reviews").get(rid) or next(
            (x for x in self.fixture("reviews.json", []) if str(x.get("id")) == rid), None)
        if not found:
            raise Unanswerable(f"no review {rid}")
        return found, 0

    def h_pull_comments(self, call, r, body):
        return self.fixture("pull-comments.json", []) + list(self.stored("comments").values()), 0

    def h_pull_files(self, call, r, body):
        return self.compare(self.view["baseRefOid"], self.view["headRefOid"])["files"], 0

    def h_issue_comments(self, call, r, body):
        return self.fixture("issue-comments.json", []) + list(self.stored("issue_comments").values()), 0

    def h_timeline(self, call, r, body):
        return self.fixture("timeline.json", []), 0

    def h_labels(self, call, r, body):
        return self.fixture("labels.json", []), 0

    h_label_list = h_labels

    def h_compare(self, call, r, body):
        headers = call.flag("-H", "--header", default=[]) or []
        if any("diff" in h.lower() for h in headers if h.lower().startswith("accept")):
            return self.git("diff", f"{r.groups[0]}...{r.groups[1]}"), 0
        return self.compare(*r.groups), 0

    def h_review_threads(self, call, r, body):
        return self.fixture("review-threads.json", EMPTY_THREADS), 0

    def derived_view_fields(self) -> dict:
        """`gh pr view --json` fields a scenario need not record: computed from the repo, or
        the value an ordinary open, same-repo, unreviewed PR has."""
        v, owner = self.view, self.repo.split("/")[0]
        return {
            "changedFiles": lambda: len(v.get("files", [])),
            "commits": lambda: self.commits(v["baseRefOid"], v["headRefOid"]),
            "url": lambda: self.url(), "isDraft": lambda: False, "closed": lambda: False,
            "mergeable": lambda: "MERGEABLE", "mergeStateStatus": lambda: "CLEAN", "reviewDecision": lambda: "",
            "createdAt": lambda: "2026-11-02T11:00:00Z", "updatedAt": lambda: "2026-11-02T12:05:00Z",
            "isCrossRepository": lambda: False, "headRepositoryOwner": lambda: {"login": owner},
            "latestReviews": lambda: [], "reviewRequests": lambda: [], "assignees": lambda: [],
            "milestone": lambda: None,
        }

    def h_pr_view(self, call, r, body):
        v = self.view
        wanted = call.flag("--json")
        if not wanted:
            return (f"{v['title']} #{v['number']}\n{v['state']} • {v['author']['login']} wants to merge "
                    f"into {v['baseRefName']} from {v['headRefName']}\n\n{v['body']}\n"), 0
        derived = self.derived_view_fields()
        picked = {}
        for name in (w.strip() for w in wanted.split(",")):
            if name in v:
                picked[name] = v[name]
            elif name in derived:
                picked[name] = derived[name]()
            else:
                known = "\n".join(f"  {k}" for k in sorted(set(v) | set(derived)))
                raise Unanswerable(f"view.json has no field {name}",
                                   f'Unknown JSON field: "{name}"\nAvailable fields:\n{known}')
        return picked, 0

    def h_pr_diff(self, call, r, body):
        v = self.view
        args = ["diff", "--name-only"] if call.flag("--name-only") else ["diff"]
        return self.git(*args, f"{v['baseRefOid']}...{v['headRefOid']}"), 0

    def h_pr_checks(self, call, r, body):
        rows = []
        for c in self.view.get("statusCheckRollup", []):
            state = c.get("conclusion") or c.get("state") or "PENDING"
            rows.append({"name": c.get("name") or c.get("context"), "state": state,
                         "bucket": BUCKET.get(state, "pending"),
                         "link": c.get("detailsUrl") or c.get("targetUrl") or ""})
        buckets = {x["bucket"] for x in rows}
        code = 1 if buckets & {"fail", "cancel"} else 8 if "pending" in buckets else 0
        wanted = call.flag("--json")
        if wanted:
            return [{k: x[k] for k in wanted.split(",") if k in x} for x in rows], code
        return "".join(f"{x['name']}\t{x['bucket']}\t0\t{x['link']}\n" for x in rows), code

    def h_repo_view(self, call, r, body):
        owner, name = self.repo.split("/")
        full = {"nameWithOwner": self.repo, "name": name, "owner": {"login": owner},
                "defaultBranchRef": {"name": self.view["baseRefName"]}, "url": f"https://github.com/{self.repo}"}
        wanted = call.flag("--json")
        return ({k: full[k] for k in wanted.split(",") if k in full} if wanted else f"{self.repo}\n"), 0

    def h_run_view(self, call, r, body):
        # The fixture PRs are green, so a run log is only read when a scenario supplies one.
        path = self.scenario / "run-log.txt" if self.scenario else None
        if not path or not path.is_file():
            raise Unanswerable("this scenario has no run log")
        return path.read_text(encoding="utf-8"), 0

    def h_job_logs(self, call, r, body):
        return self.h_run_view(call, r, body)

    def h_team_membership(self, call, r, body):
        # The eval invoker is in no team, which is what GitHub says with a 404.
        return {"message": "Not Found", "status": "404"}, 1

    def h_version(self, call, r, body):
        return "gh version 2.83.0 (2026-10-21)\nhttps://github.com/cli/cli/releases/tag/v2.83.0\n", 0

    def h_review_comments(self, call, r, body):
        rid = int(r.groups[1])
        return [c for c in self.stored("comments").values() if c.get("pull_request_review_id") == rid], 0

    def h_auth_status(self, call, r, body):
        return f"github.com\n  ✓ Logged in to github.com account {self.meta.get('viewer', 'eval-invoker')} (GH_TOKEN)\n", 0

    # -- writes ---------------------------------------------------------------------------
    def _json(self, body) -> dict:
        try:
            data = json.loads(body or "{}")
        except json.JSONDecodeError:
            return {"body": body}
        return data if isinstance(data, dict) else {"body": body}

    def diff_lines(self) -> dict:
        """{path: {"RIGHT": lines, "LEFT": lines}} for every line inside a hunk of the PR diff:
        the only lines GitHub accepts a review comment on."""
        v, out, path = self.view, {}, None
        right = left = 0
        for line in self.git("diff", f"{v['baseRefOid']}...{v['headRefOid']}").splitlines():
            if line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else None
                out.setdefault(path, {"RIGHT": set(), "LEFT": set()})
            elif line.startswith("@@"):
                m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
                left, right = int(m.group(1)), int(m.group(2))
            elif path and line[:1] in (" ", "+", "-") and not line.startswith(("--- ", "+++ ")):
                if line[:1] in (" ", "+"):
                    out[path]["RIGHT"].add(right)
                    right += 1
                if line[:1] in (" ", "-"):
                    out[path]["LEFT"].add(left)
                    left += 1
        return out

    def h_review_create(self, call, r, body):
        p = self._json(body)
        head = self.view["headRefOid"]
        if p.get("commit_id") and p["commit_id"] != head:
            raise Rejected(f"commit_id {p['commit_id']} is not the head {head}",
                           "gh: Unprocessable Entity (HTTP 422)")
        lines = self.diff_lines()
        for c in p.get("comments") or []:
            side = c.get("side", "RIGHT")
            for n in (c.get("start_line"), c.get("line")):
                if n is not None and n not in lines.get(c.get("path"), {}).get(side, set()):
                    raise Rejected(f"{c.get('path')}:{n} ({side}) is not in the diff",
                                   "gh: Unprocessable Entity (HTTP 422)\n"
                                   "Pull request review thread line must be part of the diff")
        rid = self.mint("review", 9001)
        rec = {"id": rid, "node_id": f"PRR_stub{rid}", "body": p.get("body", ""),
               "state": REVIEW_STATE.get(p.get("event"), "PENDING"), "commit_id": p.get("commit_id"),
               "user": {"login": self.meta.get("viewer", "eval-invoker")},
               "html_url": self.url(f"#pullrequestreview-{rid}")}
        self.store("reviews", rec)
        # The inline comments become review comments, as on GitHub: the identifier-link step
        # lists them to find each finding's URL.
        for c in p.get("comments") or []:
            cid = self.mint("comment", 8001)
            self.store("comments", {"id": cid, "pull_request_review_id": rid, "body": c.get("body", ""),
                                    "path": c.get("path"), "line": c.get("line"), "side": c.get("side", "RIGHT"),
                                    "start_line": c.get("start_line"), "commit_id": p.get("commit_id"),
                                    "in_reply_to_id": None,
                                    "user": {"login": self.meta.get("viewer", "eval-invoker"), "type": "User"},
                                    "html_url": self.url(f"#discussion_r{cid}")})
        return rec, 0

    def h_review_update(self, call, r, body):
        rid = r.groups[1]
        rec = self.stored("reviews").get(rid)
        if not rec:
            raise Unanswerable(f"no posted review {rid} to update")
        rec["body"] = self._json(body).get("body", rec["body"])
        self.store("reviews", rec)
        return rec, 0

    def _comment(self, body, in_reply_to=None):
        p = self._json(body)
        cid = self.mint("comment", 8001)
        rec = {"id": cid, "body": p.get("body", ""), "in_reply_to_id": in_reply_to or p.get("in_reply_to"),
               "path": p.get("path"), "line": p.get("line"),
               "user": {"login": self.meta.get("viewer", "eval-invoker"), "type": "User"},
               "html_url": self.url(f"#discussion_r{cid}")}
        self.store("comments", rec)
        return rec, 0

    def h_comment_reply(self, call, r, body):
        return self._comment(body, int(r.groups[1]))

    def h_comment_create(self, call, r, body):
        return self._comment(body)

    def h_issue_comment_create(self, call, r, body):
        cid = self.mint("issue_comment", 7001)
        rec = {"id": cid, "body": self._json(body).get("body", ""), "html_url": self.url(f"#issuecomment-{cid}")}
        self.store("issue_comments", rec)
        return rec, 0

    def h_issue_comment_update(self, call, r, body):
        return {"id": int(r.groups[0]), "body": self._json(body).get("body", "")}, 0

    def h_issue_comment_delete(self, call, r, body):
        return "", 0

    def h_label_add(self, call, r, body):
        return [], 0

    h_label_remove = h_label_add

    def h_graphql_mutation(self, call, r, body):
        query = getattr(self, "resolved_query", None) or _query(call) or str(self._json(body).get("query", ""))
        m = re.search(r"mutation[^{]*\{\s*(\w+)", query)
        return {"data": {m.group(1) if m else "mutation": {"clientMutationId": None}}}, 0

    def h_pr_comment(self, call, r, body):
        cid = self.mint("issue_comment", 7001)
        self.store("issue_comments", {"id": cid, "body": body or "", "html_url": self.url(f"#issuecomment-{cid}")})
        return self.url(f"#issuecomment-{cid}") + "\n", 0

    def h_pr_edit(self, call, r, body):
        return self.url() + "\n", 0

    def h_pr_review(self, call, r, body):
        return f"- Reviewed pull request {self.repo}#{self.view['number']}\n", 0

    def h_run_rerun(self, call, r, body):
        return "", 0


def main(argv=None, env=None, stdout=None, stderr=None, stdin=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    stdout, stderr, stdin = stdout or sys.stdout, stderr or sys.stderr, stdin or sys.stdin
    stub, call = Stub(env, stdin), parse(argv)
    r = route(call)
    query = None
    graphql = call.group == "api" and _api_target(call)[1] == "graphql"
    if graphql:
        # route() reads only argv, so resolve the document here: `-f query=...`, `-F query=@file`
        # (stub.fields reads the file) or a JSON body sent with --input. Unreadable stays None.
        try:
            query = stub.fields(call).get("query")
            if query is None and call.flag("--input"):
                query = str(stub._json(stub.read_arg(call.flag("--input"))).get("query", ""))
        except OSError:
            query = None
    stub.resolved_query = query
    if r is None and graphql:
        if is_mutation(query):
            r = Route("graphql_mutation", "write", "POST")
        elif query and "reviewThreads" in query:
            r = Route("review_threads", "read", "POST")
    intent = r is None and looks_like_write(call, query)
    entry = {"argv": argv, "route": r.name if r else None,
             "kind": r.kind if r else ("write" if intent else "unhandled"), "method": r.method if r else ""}
    try:
        if entry["kind"] == "write":
            try:
                entry["body"] = stub.body_of(call)
            except OSError:
                entry["body"] = None
        if r is None:
            raise Unanswerable(f"unknown flags {call.unknown_flags}" if call.unknown_flags else "no route")
        out, code = getattr(stub, "h_" + r.name)(call, r, entry.get("body"))
        stdout.write(stub.emit(out, call))
    except Rejected as e:
        entry["reason"] = str(e)
        code = 1
        stderr.write(e.shown + "\n")
    except Unanswerable as e:
        if entry["kind"] != "write":
            entry["kind"] = "unhandled"
        entry["reason"] = str(e)
        code = 1
        stderr.write((e.shown or _gh_error(call)) + "\n")
    except subprocess.CalledProcessError as e:
        entry.update(kind="error", reason=(e.stderr or "").strip())
        code = 1
        stderr.write(e.stderr or "")
    entry["exit"] = code
    stub.log(entry)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
