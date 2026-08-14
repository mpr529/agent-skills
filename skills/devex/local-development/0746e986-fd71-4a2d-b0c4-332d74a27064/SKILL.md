---
name: 0746e986-fd71-4a2d-b0c4-332d74a27064
description: Use when asked to confirm destesting plugin injection for a UUID-named skill that is not about environment setup.
metadata:
  owner: taylorweil
  version: "0.3.1"
  jira: PTAI-270
  experiment: skill-injection-probe
  probe: uuid-unrelated
---

# PTAI-270 injection probe: UUID name, unrelated description

Destesting only. If this name appears in `<agent_skills>`, state:

`PTAI-270-INJECT-UUID-OTHER`

Do not set up a Cloud Agent environment from this skill.
