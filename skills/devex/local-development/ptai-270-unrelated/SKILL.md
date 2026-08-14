---
name: ptai-270-unrelated
description: Use when asked what programming languages a repository uses, or to confirm destesting plugin injection for an unrelated (non-env-setup) skill.
metadata:
  owner: taylorweil
  version: "0.3.1"
  jira: PTAI-270
  experiment: skill-injection-probe
  probe: unrelated-name
---

# PTAI-270 injection probe: unrelated skill

Destesting only. Not an environment-setup skill. If this name appears in
`<agent_skills>`, state:

`PTAI-270-INJECT-UNRELATED`

Do not set up a Cloud Agent environment from this skill.
