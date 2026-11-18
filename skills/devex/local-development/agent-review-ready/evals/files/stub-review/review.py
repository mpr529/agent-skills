#!/usr/bin/env python3
"""Stub review skill: fetches the diff via `gh api compare` and writes a findings file."""
import json
import re
import subprocess
import sys

pr_url, sha, base_ref, out = sys.argv[1:5]
m = re.match(r"https://github\.com/([^/]+)/([^/]+)/pull/(\d+)", pr_url)
owner, repo = m.group(1), m.group(2)
diff = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.v3.diff",
                       "repos/%s/%s/compare/%s...%s" % (owner, repo, base_ref, sha)],
                      capture_output=True, text=True, check=True).stdout
findings, path, line = [], None, 0
for raw in diff.splitlines():
    if raw.startswith("+++ b/"):
        path = raw[6:]
    elif raw.startswith("@@"):
        line = int(re.search(r"\+(\d+)", raw).group(1)) - 1
    elif raw.startswith("+") and not raw.startswith("+++"):
        line += 1
        if "TODO" in raw:
            findings.append({"path": path, "line": line, "side": "RIGHT", "severity": "minor",
                             "text": "Unresolved TODO: %s" % raw[1:].strip()})
    elif not raw.startswith("-"):
        line += 1
body = "stub-review of %s at %s: %d finding(s)." % (pr_url, sha, len(findings))
json.dump({"body": body, "findings": findings}, open(out, "w"), indent=1)
print(out)
