---
name: find-owner
description: >
  Resolve who owns a repository. Walks CODEOWNERS, wk owners, fans.csv, and CID in order,
  stops at the first high-confidence result, and writes .agents/owner.json. Use when you need
  to know who to assign a PR to, who to escalate a stale PR to, or whether ownership data
  exists for a repo at all.
user_invocable: true
allowed-tools: Bash, Read, Write, mcp__github
metadata:
  owner: edward.weymouth@workiva.com
  version: "0.1.0"
---

# Find Owner

Resolve the owner of a repository and write `.agents/owner.json`. Stateless — never prompts
interactively. All state is written to files so a cloud agent can invoke this skill
non-interactively.

**Arguments:** `$ARGUMENTS` (optional: path to target repo — defaults to current directory)

---

## Step 1 — Locate the target

```bash
TARGET="${ARGUMENTS:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
REPO_NAME=$(basename "$TARGET")
echo "Resolving owner for: $REPO_NAME ($TARGET)"
mkdir -p "$TARGET/.agents"
```

---

## Step 2 — Try CODEOWNERS

Read `$TARGET/CODEOWNERS` or `$TARGET/.github/CODEOWNERS`.

Parse the file for a `*` or top-level glob entry. Extract GitHub user handles (lines starting
with `@`) and team slugs (lines containing `/`).

**Confidence rules:**
- One or more `@user` handles present → `high`
- Only a `@org/team` slug (no individual) → `medium`
- File exists but no `*` or top-level entry → skip to Step 3

If confidence is `high` or `medium`: populate `owner.json` (see Step 6) and exit.

---

## Step 3 — Try `wk owners`

```bash
wk owners "$REPO_NAME" 2>/dev/null
```

Parse stdout for owner name and team. If the command returns a result: confidence is `high`.
Populate `owner.json` and exit.

If the command is not found or returns nothing: continue to Step 4.

---

## Step 4 — Try fans.csv

Read `~/Documents/Workiva/coding/fan-repo-ownership.csv`.

Columns: `Package, Repo, Team, TPM/Team Contact, FAN(s), Notes, GH Handle(s)`

Fuzzy-match `$REPO_NAME` against the `Repo` column (case-insensitive, allow partial match).
If a row matches: extract Team, TPM/Team Contact, FAN(s), GH Handle(s). Confidence: `medium`
(data may be stale — note this in owner.json).

Populate `owner.json` and exit.

If no match: continue to Step 5.

---

## Step 5 — Try CID (read-only)

Attempt a CID lookup for the repo. This is a last resort — confidence is always `low` from CID.

If CID returns an owner: populate `owner.json` with `confidence: "low"`.

If nothing found: write `owner.json` with `confidence: "none"`.

---

## Step 6 — Write owner.json

Write `$TARGET/.agents/owner.json`:

```json
{
  "repo": "<repo-name>",
  "resolved_via": "<codeowners|wk-owners|fans-csv|cid|none>",
  "owner": {
    "name": "<full name or empty string>",
    "github": "<@handle or empty string>",
    "email": "<email or empty string>"
  },
  "team": "<team name or empty string>",
  "tpm": "<tpm name or empty string>",
  "escalation_chain": ["owner", "tpm", "pm", "dm"],
  "confidence": "<high|medium|low|none>",
  "mend_pr": null,
  "escalation_log": []
}
```

`resolved_via` is a single string — the source that produced the result. If `confidence` is
`none`, all fields inside `owner` are empty strings.

---

## Step 7 — Print summary and exit

```
Owner resolved: <repo-name>
  Owner:      <github handle or "(unknown)">
  Team:       <team or "(unknown)">
  Via:        <resolved_via>
  Confidence: <high|medium|low|none>
  Written to: .agents/owner.json
```

If `confidence` is `none`:
```
No owner found for <repo-name>. Run /mend-owner to open a CODEOWNERS PR.
```
