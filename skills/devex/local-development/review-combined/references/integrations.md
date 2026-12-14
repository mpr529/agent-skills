# Integrations

`review-combined` never posts. It writes a findings file (and prints a session summary); a person or agent-review-ready posts.

## Standalone

`review-combined <PR URL | owner/repo#N> [reviewers=a,b@opus] [reviewer_model=] [verifier_model=] [head_sha=] [base_ref=] [out=] [config=]`

Without `out=` the findings go to `<run dir>/findings.json`. Read the session summary, then decide what to do with the file.

## Config precedence

Per-reviewer `name@model` argument, then `reviewer_model=`, then the config file, then defaults (reviewers `code-review` and `skeptic-review` on `sonnet`, verifier `opus`, cap 30). The config file is `~/.review-combined/review-combined.json` if it exists, else `review-combined.json` in the skill directory, else the defaults. Copy `review-combined.example.json` to either place. `python3 scripts/combine.py resolve ...` prints the result. `max_candidates` may lower the cap of 30, never raise it. A model name the host does not know falls back to the host's default model; the body says so.

## Cross-check (optional)

`cross_check` in the config (`{"tool": "cursor", "model": "auto", "enabled": true}`) or the `cross_check=cursor[@model]` argument turns on step 10: after `assemble`, `scripts/cross_check.py` sends the PR diff and the whole findings file to `cursor-agent` in read-only ask mode and prints a per-finding CORRECT / PARTLY CORRECT / WRONG / CANNOT TELL check plus anything missed. Off by default because it sends the diff to Cursor. It runs in `R/crosscheck/` (mode 0700) with `--trust` for that directory only, never `--force` or `--yolo`. It is advisory: it never edits the findings file, and a missing `cursor-agent`, a timeout or an error prints one line and exits 0.

## agent-review-ready `review_skills`

Add `review-combined` to `review_skills`. For a job, the reviewing session runs:

`review-combined <pr_url> head_sha=<job head_sha> base_ref=<job base_ref> out=<findings file>`

**Permissions for unattended runs.** The skill no longer pre-approves `Bash` or `Write`, but the workflow needs both (`python3 .../combine.py` and writes under the run directory and `out=`). A headless job has nobody to answer the prompt, so this integration does not work unattended until the host config allows them. Grant only `Bash(python3 <absolute path to this skill>/scripts/combine.py:*)` (plus `Bash(python3 <absolute path to this skill>/scripts/cross_check.py:*)` if cross-check is on) and `Write` limited to the run directory and the `out=` path, and keep the credential `Read` deny rules from `SKILL.md` in place. Until the host has that config, run it interactively.

and passes `--force-clean` to `pin` every time, so a re-run starts clean. Run `heartbeat <job_id>` during the run. Then act on the exit code:

| combine.py outcome | agent-review-ready action |
|---|---|
| 0 and a findings file (possibly body-only, `findings: []`) | `gate-wait`, `post`, `ack` as usual |
| 0 and no file | `ack <job_id> --outcome no-findings` |
| 0, no file, a reviewer failed or had rows dropped | `release <pr_url>` once; never `ack --outcome no-findings`, because part of the review is missing and the session summary is the only trace |
| 3 (every reviewer failed) | `ack <job_id> --outcome all-skills-failed` |
| 4 (verifier) or 2 (gh) | `release <pr_url>` once; do not retry in a loop. An un-acked job is re-run, and released after about 4 hours |
| 1, argument error | fix the arguments and rerun |
| 1, preflight, size cap or config | `release <pr_url>` once |
| 5 (closed or merged at pin) | plain `ack <job_id>` with no `--outcome` |

`--outcome` accepts only `no-findings` and `all-skills-failed`. `no-findings` is right only when no CONFIRMED or PLAUSIBLE item exists, inline or in the body. The post step pins the job's sha as `commit_id`; a 422 moves inline comments into the body.

## /dispatch worker

Run it through a plain `/dispatch <repo> "review-combined <PR URL> out=<file>"` worker session, which has the Agent tool and can read the run directory. Read the file and the session summary from that session; nothing is posted unless you post it.

## /dispatch-pr-reviewer

Documentation only in this release. Its review sessions have Read and nothing else (no Skill, Task or shell), so `review-combined` cannot run inside them. A follow-up ticket may add an `engine=review-combined` option that renders `verifier-brief.md` as the reconcile step.

## Host fallback matrix

| Host | Agent type list | Result |
|---|---|---|
| Claude Code, `review-combined-reader` listed | yes | normal run, read-only enforced |
| Claude Code, agent not listed | yes | stop; ask the user to copy `agents/review-combined-reader.md` into `~/.claude/agents/` (or the project's `.claude/agents/`) and restart |
| Host that cannot list agent types (Cursor and others) | no | counts as not registered; stop without naming that host's agent folder, unless `allow_unrestricted=true` |
| Same host, `allow_unrestricted=true` | no | general subagents, read-only not verified; warning in the session and the body |
| No subagent tool | n/a | exit 1 before pin, even with `allow_unrestricted=true`; reviews never run in-session |
| Host without per-agent models | n/a | all roles run on the host model; noted in the body |
