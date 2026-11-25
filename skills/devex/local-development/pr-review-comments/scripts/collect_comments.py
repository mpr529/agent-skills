#!/usr/bin/env python3
"""Collect and bucket the review feedback on a GitHub PR as JSON.

Usage:
  collect_comments.py --repo owner/name --pr 123
  collect_comments.py --repo owner/name --pr 123 --from-file fixture.json
  collect_comments.py --repo owner/name --pr 123 --compare snapshot.json

Live mode shells out to `gh api graphql` and pages through review threads,
issue comments and reviews 100 at a time. `--from-file` reads a saved GraphQL
response (optionally under a "graphql" key) instead of calling gh.

Output: {"pr", "viewer", "buckets": {name: [item]}}. Exit 2 on a gh or input error.
`--compare <snapshot>` re-collects and prints {"changed": [{"id", "reason"}]} for threads that
resolved, vanished or gained/lost a comment since the saved snapshot (any author), threads
that appeared since ("new_thread"), plus "top-level" when a new non-mine top-level comment or review body appeared.
Stdlib only; gh is always invoked with list arguments, never through a shell.
"""
import argparse
import json
import subprocess
import sys
import urllib.parse

EXCERPT = 200

QUERY = """
query($owner:String!, $name:String!, $pr:Int!, $threadsAfter:String, $commentsAfter:String, $reviewsAfter:String) {
  viewer { login }
  repository(owner:$owner, name:$name) {
    pullRequest(number:$pr) {
      author { login __typename }
      reviewThreads(first:100, after:$threadsAfter) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line originalLine
          comments(first:100) {
            totalCount
            nodes { id databaseId body url path line isMinimized author { login __typename } }
          }
        }
      }
      comments(first:100, after:$commentsAfter) {
        pageInfo { hasNextPage endCursor }
        nodes { id databaseId body url isMinimized author { login __typename } }
      }
      reviews(first:100, after:$reviewsAfter) {
        pageInfo { hasNextPage endCursor }
        nodes { id databaseId body url state author { login __typename } }
      }
    }
  }
}
"""

BUCKETS = ["open_threads", "resolved", "outdated", "answered",
           "top_level_comments", "review_bodies", "bot_status"]
CONNECTIONS = (("reviewThreads", "threadsAfter"), ("comments", "commentsAfter"),
               ("reviews", "reviewsAfter"))


class CollectError(Exception):
    pass


def gh_runner(args):
    """Run `gh` with list args; return stdout text. Raises CollectError on failure."""
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True)
    except OSError as e:
        raise CollectError(f"cannot run gh: {e}")
    if r.returncode != 0:
        raise CollectError(f"gh failed (rc={r.returncode}): {r.stderr.strip()}")
    return r.stdout


def parse_response(resp):
    """Return (viewer login, pullRequest node) from a GraphQL response."""
    try:
        node = resp["data"]["repository"]["pullRequest"]
        viewer = resp["data"]["viewer"]["login"]
    except (KeyError, TypeError):
        node = None
    if node is None:
        raise CollectError("unexpected GraphQL response shape (PR not found?)")
    return viewer, node


def fetch_all(repo, pr, runner=gh_runner):
    """Page through the GraphQL query; return {viewer, pr} with full node lists."""
    owner, _, name = repo.partition("/")
    if not owner or not name:
        raise CollectError("--repo must be owner/name")
    cursors = {}
    pending = [c for c, _ in CONNECTIONS]
    acc = {c: [] for c, _ in CONNECTIONS}
    viewer = author = None
    while pending:
        # -f keeps strings as strings; -F would coerce a repo named "2048" or "null".
        args = ["api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}",
                "-f", f"name={name}", "-F", f"pr={pr}"]
        for var, cur in cursors.items():
            args += ["-f", f"{var}={cur}"]
        try:
            resp = json.loads(runner(args))
        except json.JSONDecodeError as e:
            raise CollectError(f"gh returned invalid JSON: {e}")
        if not isinstance(resp, dict):
            raise CollectError("gh returned a non-object JSON response")
        if resp.get("errors"):
            raise CollectError(f"graphql errors: {json.dumps(resp['errors'])[:500]}")
        viewer, pr_node = parse_response(resp)
        author = author or pr_node.get("author")
        for conn, var in CONNECTIONS:
            if conn not in pending:
                continue
            c = pr_node.get(conn)
            if not isinstance(c, dict):
                raise CollectError(f"response has no {conn} connection")
            acc[conn].extend(c["nodes"])
            if c["pageInfo"]["hasNextPage"]:
                cur = c["pageInfo"]["endCursor"]
                if not cur or cursors.get(var) == cur:
                    raise CollectError(f"{conn} pagination did not advance")
                cursors[var] = cur
            else:
                pending.remove(conn)
    return {"viewer": viewer, "pr": {"author": author, **acc}}


def normalize_file(raw):
    """Turn a saved GraphQL response into the same {viewer, pr} shape as fetch_all."""
    try:
        viewer, node = parse_response(raw.get("graphql", raw))
        return {"viewer": viewer,
                "pr": {"author": node.get("author"),
                       **{c: node[c]["nodes"] for c, _ in CONNECTIONS}}}
    except (KeyError, TypeError, AttributeError):
        raise CollectError("fixture is not a GraphQL response with data.repository.pullRequest")


def login(author):
    return (author or {}).get("login") or "ghost"


def is_bot(author):
    a = author or {}
    return a.get("__typename") == "Bot" or login(a).endswith("[bot]")


def contents_path(path):
    """Percent-encode a repo path for the contents API, keeping '/'.

    Output charset is [A-Za-z0-9._~/%-], safe inside single quotes. None when the
    path is missing or has an empty, '.' or '..' segment.
    """
    if not isinstance(path, str) or not path:
        return None
    if any(seg in ("", ".", "..") for seg in path.split("/")):
        return None
    try:
        return urllib.parse.quote(path, safe="/")
    except UnicodeEncodeError:  # lone surrogate in a hostile path
        return None


def item(node, thread_id=None, **extra):
    author = node.get("author")
    out = {
        "id": thread_id or node.get("id"),
        "databaseId": node.get("databaseId"),
        "author": login(author),
        "isBot": is_bot(author),
        "path": node.get("path"),
        "line": node.get("line"),
        "url": node.get("url"),
        "body": node.get("body") or "",
        "truncated": False,
    }
    out.update(extra)
    return out


def bucket(collected):
    pr = collected["pr"]
    viewer = collected["viewer"]
    # Raw logins: a deleted account has none and must not match another deleted account.
    mine = {(pr.get("author") or {}).get("login"), viewer} - {None}

    def is_mine(node):
        return (node.get("author") or {}).get("login") in mine
    buckets = {name: [] for name in BUCKETS}

    for t in pr["reviewThreads"]:
        fetched = t["comments"]["nodes"]
        # Hidden comments are not feedback; the thread survives if any visible comment remains.
        comments = [c for c in fetched if not c.get("isMinimized")]
        if not comments:
            continue
        root = comments[0]
        total = t["comments"].get("totalCount", len(fetched))
        truncated = total > len(fetched)
        thread_path = t.get("path") or root.get("path")
        # Last fetched comment, minimized included: a delete-then-add keeps the count.
        last_fetched = fetched[-1]
        it = item(root, thread_id=t["id"], truncated=truncated,
                  path=thread_path, contentsPath=contents_path(thread_path),
                  line=t.get("line") or root.get("line") or t.get("originalLine"),
                  commentCount=total, lastCommentId=last_fetched.get("databaseId"),
                  isMine=is_mine(root))
        last = comments[-1]
        if t.get("isResolved"):
            buckets["resolved"].append(it)
        elif t.get("isOutdated"):
            buckets["outdated"].append(it)
        elif not truncated and is_mine(last) and len(comments) > 1:
            # Last comment is the author's or viewer's, so no reviewer comment follows it.
            it["lastReply"] = {"author": login(last.get("author")),
                               "excerpt": (last.get("body") or "")[:EXCERPT]}
            buckets["answered"].append(it)
        else:
            if len(comments) > 1:
                # The root is only the opening note; the outstanding request may be a later reply.
                it["lastReply"] = {"author": login(last.get("author")),
                                   "excerpt": (last.get("body") or "")[:EXCERPT]}
            buckets["open_threads"].append(it)

    for c in pr["comments"]:
        if c.get("isMinimized"):
            continue
        if is_bot(c.get("author")):
            buckets["bot_status"].append(item(c))
        else:
            buckets["top_level_comments"].append(
                item(c, isMine=is_mine(c)))

    for r in pr["reviews"]:
        # An empty CHANGES_REQUESTED review is still a blocking request.
        if r.get("state") in ("PENDING", "DISMISSED"):
            continue
        if (r.get("body") or "").strip() or r.get("state") == "CHANGES_REQUESTED":
            buckets["review_bodies"].append(
                item(r, state=r.get("state"), isMine=is_mine(r)))
    return buckets


THREAD_BUCKETS = ("open_threads", "resolved", "outdated", "answered")


def compare(snapshot, current):
    """List changes between two collector outputs (dicts with a "buckets" key)."""
    def threads(out):
        found = {}
        for name in THREAD_BUCKETS:
            for it in out["buckets"].get(name, []):
                found[it["id"]] = (name, it)
        return found
    old, new = threads(snapshot), threads(current)
    changed = []
    for tid, (old_bucket, o) in old.items():
        if tid not in new:
            changed.append({"id": tid, "reason": "missing"})
            continue
        new_bucket, n = new[tid]
        if new_bucket == "resolved" and old_bucket != "resolved":
            changed.append({"id": tid, "reason": "resolved"})
        elif (n.get("commentCount"), n.get("lastCommentId")) != \
                (o.get("commentCount"), o.get("lastCommentId")):
            changed.append({"id": tid, "reason": "new_comment"})
    for tid, (new_bucket, _) in new.items():
        if tid not in old and new_bucket != "resolved":
            changed.append({"id": tid, "reason": "new_thread"})
    seen = {it["id"] for name in ("top_level_comments", "review_bodies")
            for it in snapshot["buckets"].get(name, [])}
    if any(it["id"] not in seen and not it.get("isMine")
           for name in ("top_level_comments", "review_bodies")
           for it in current["buckets"].get(name, [])):
        changed.append({"id": "top-level", "reason": "new_top_level"})
    return changed


def main(argv=None, runner=gh_runner):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--pr", required=True, type=int)
    ap.add_argument("--from-file", help="read a saved GraphQL response instead of calling gh")
    ap.add_argument("--compare", metavar="SNAPSHOT",
                    help="saved collector output; list threads changed since it was taken")
    a = ap.parse_args(argv)
    try:
        if a.from_file:
            try:
                with open(a.from_file) as f:
                    collected = normalize_file(json.load(f))
            except (OSError, json.JSONDecodeError) as e:
                raise CollectError(f"cannot read {a.from_file}: {e}")
        else:
            collected = fetch_all(a.repo, a.pr, runner)
        out = {"pr": a.pr, "viewer": collected["viewer"], "buckets": bucket(collected)}
        if a.compare:
            try:
                with open(a.compare) as f:
                    snapshot = json.load(f)
                for name in THREAD_BUCKETS:
                    for it in snapshot["buckets"].get(name, []):
                        it["commentCount"], it["lastCommentId"]
            except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as e:
                raise CollectError(f"cannot read snapshot {a.compare}: {e!r}")
            if snapshot.get("pr") != a.pr:
                raise CollectError(f"snapshot is for PR {snapshot.get('pr')}, not {a.pr}")
            out = {"changed": compare(snapshot, out)}
    except CollectError as e:
        print(f"collect_comments: {e}", file=sys.stderr)
        return 2
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
