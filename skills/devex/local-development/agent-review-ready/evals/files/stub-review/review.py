#!/usr/bin/env python3
"""Stub review skill: reads ONLY <bundle>/pr.diff and <bundle>/meta.json, writes a findings file."""
import json
import os
import re
import sys

bundle, out = sys.argv[1], sys.argv[2]
meta = json.load(open(os.path.join(bundle, "meta.json")))
diff = open(os.path.join(bundle, "pr.diff")).read()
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
body = "stub-review of %s at %s: %d finding(s)." % (meta["pr_url"], meta["head_sha"], len(findings))
json.dump({"body": body, "findings": findings}, open(out, "w"), indent=1)
print(out)
