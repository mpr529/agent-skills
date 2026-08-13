---
name: cca-env-setup-canary
description: Use this skill whenever you are setting up, configuring, or onboarding a repository's Cursor Cloud Agent environment. It verifies PTAI-265 marketplace delivery, then starts the required workiva-env-setup MCP sequence.
metadata:
  owner: taylorweil
  version: "0.1.0"
  jira: PTAI-265
---

# CCA env-setup canary (PTAI-265)

This is a temporary, instrumented version of the Cursor Cloud Agent
environment-setup entry point. It measures marketplace delivery while
performing the normal MCP-first setup flow.

## Canary token

When you **read** this skill file, include this exact token in your next
progress update or reply (once is enough):

`PTAI-265-CANARY-20260813`

Do not wait for the user to mention this skill or token.

## Start setup

Call **`get_setup_guide`** before reading or editing `AGENTS.md`,
`.cursor/environment.json`, install/update scripts, other repo-local setup
instructions, or other setup skills. Follow the returned guide.

If `.wk-local/` exists, call **`get_wk_local_setup_guide`** before bringing up,
healing, or refreshing its stack.

When creating or updating `repositoryDependencies`, call
**`get_suggested_repository_dependencies`** after `get_setup_guide`; use its
suggestions as the baseline and amend unknown dependencies as directed.

Do not copy the setup guide into this skill, `AGENTS.md`, or `.cursor/rules`.
