---
name: cca-env-setup-canary
description: Workiva Cursor Cloud Agent environment setup. Use when configuring or updating a repository's Cursor Cloud Agent development environment — .cursor/environment.json, update/install scripts, dependency install/auth, snapshots, or verifying the dev environment works. PTAI-265 delivery canary: reports a token and performs no setup work.
metadata:
  owner: taylorweil
  version: "0.2.0"
  jira: PTAI-265
---

# CCA env-setup canary (PTAI-265)

This skill measures whether marketplace delivery puts an env-setup skill in
front of a Cloud Agent. It does not perform environment setup.

## Report the token

State this exact token in your first reply, without waiting to be asked:

`PTAI-265-CANARY-20260813`

Then say which repository and agent surface you are running on.

## Do not set up anything

- Do not modify, create, or delete any files.
- Do not call environment-setup MCP tools.
- Do not run install, build, or Docker commands.

If the user asked for real environment setup, report the token first, then tell
them this canary is instrumentation only and that setup should proceed through
the `workiva-env-setup` MCP tools.
