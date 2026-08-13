---
name: cca-env-setup
description: Use whenever setting up, configuring, or onboarding a repository's Cursor Cloud Agent environment (environment.json, install/update scripts, private deps, wk-local on CCA). Sequences workiva-env-setup MCP tools — does not replace them.
metadata:
  owner: taylorweil
  version: "0.1.0"
  jira: PTAI-265
---

# Cursor Cloud Agent env setup (MCP sequencer)

Thin sequencing layer over the **workiva-env-setup** MCP. Org policy and shared facts live in those tools — not in this skill body.

## Do not dual-write

- Do **not** paste `get_setup_guide` (or any setup-guide prose) into `AGENTS.md`, `.cursor/rules`, or this skill.
- Do **not** invent a second copy of Workiva CCA policy. If the guide and the repo disagree, the MCP guide wins for org constraints; keep repo docs for repo-unique facts only.

## Sequence

### 1. Always first — taught policy

On any CCA env-setup task, call **`get_setup_guide`** before reading or editing:

- `AGENTS.md`
- `.cursor/environment.json`
- install / update scripts
- other repo-local setup instructions
- other skills about setup

Follow the returned guide. High cost of being wrong stays in the MCP.

### 2. Conditional — wk-local stack

If the repo has **`.wk-local/`**, call **`get_wk_local_setup_guide`** before bringing up, healing, or refreshing the Docker stack on a Cloud Agent.

If there is no `.wk-local/`, skip this tool.

### 3. Hybrid — repositoryDependencies

When creating or updating `repositoryDependencies` in `.cursor/environment.json`, call **`get_suggested_repository_dependencies`** after `get_setup_guide`:

- Pass every `go.mod` and `**/parsimony.yml` (skip `vendor/`) as `{path, content}` blobs, plus install/update scripts or Makefiles if Parsimony may be installed from GitHub.
- Treat the tool output as the **baseline**.
- Follow `agentGuidance`: **ADD** unknowns the script cannot see (e.g. Python `git+` / Dart `git:`); **DROP** scripted hits only with a stated reason.

## Agent-owned nuance

Repo-specific HOW (which profile, which hello-world proof, product quirks) stays with you after the tools return. Do not encode that policy into this skill.
