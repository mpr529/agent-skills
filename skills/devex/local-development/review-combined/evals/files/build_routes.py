#!/usr/bin/env python3
"""Build a fake-gh routes.json for a PR whose changed files are all new.

Usage: build_routes.py <pr-dir> <owner/repo> <number> <head sha> > routes.json
Every file under <pr-dir> becomes an added file in the diff and in the contents API.
`make_routes` is also imported by tests/review-combined.
"""
import base64
import json
import os
import sys


def added_file_diff(path, text):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    head = "diff --git a/%s b/%s\nnew file mode 100644\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1,%d @@\n" % (path, path, path, len(lines))
    return head + "".join("+%s\n" % ln for ln in lines)


def make_routes(owner_repo, number, sha, files, base_ref="master", diff=None, state="open", merged=False, head_repo=None):
    pr_path = "repos/%s/pulls/%d" % (owner_repo, number)
    head_repo = head_repo or owner_repo
    routes = {pr_path: {"json": {"state": state, "merged": merged, "changed_files": len(files),
                                 "head": {"sha": sha, "repo": {"full_name": head_repo}}, "base": {"ref": base_ref}}}}
    basehead = "%s...%s" % (base_ref, sha)
    if head_repo.lower() != owner_repo.lower():
        basehead = "%s:%s" % (owner_repo.split("/")[0], basehead)
    routes["repos/%s/compare/%s" % (head_repo, basehead)] = {
        "text": diff if diff is not None else "".join(added_file_diff(p, t) for p, t in sorted(files.items()))}
    for path, text in files.items():
        raw = text.encode()
        routes["repos/%s/contents/%s?ref=%s" % (head_repo, path, sha)] = {"json": {
            "type": "file", "encoding": "base64", "size": len(raw), "content": base64.b64encode(raw).decode()}}
    return {"routes": routes}


def main(argv):
    pr_dir, owner_repo, number, sha = argv[1], argv[2], int(argv[3]), argv[4]
    files = {}
    for root, _, names in os.walk(pr_dir):
        for name in names:
            full = os.path.join(root, name)
            files[os.path.relpath(full, pr_dir).replace(os.sep, "/")] = open(full).read()
    json.dump(make_routes(owner_repo, number, sha, files), sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main(sys.argv)
