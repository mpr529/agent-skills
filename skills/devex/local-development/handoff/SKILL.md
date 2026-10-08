---
name: handoff
description: Captures session state so the next session can resume without rebuilding context. Updates a small set of tracking files (open PRs, to-do list) in place and prints a terse resume summary. Use at the end of a session, before switching away for more than 15 minutes, or when the user says "handoff", "wrap up", or "save where we are".
allowed-tools: Bash(git:*), Bash(gh:*), Bash(date:*), Bash(ls:*), Bash(cat:*)
metadata:
  owner: jeffrudnick-wk
  version: "1.0.0"
---

# Skill: handoff

Works in Claude Code, Cursor and other Agent-Skills tools. It edits tracking files in place and never creates a separate handoff document per session. It does not commit, push, or run anything beyond read-only `git` and `gh` queries.

## Where the tracking files live

Pick the first that applies:

1. **Claude Code memory directory** if it exists: `~/.claude/projects/<path-slug>/memory/`, where `<path-slug>` is the absolute working directory with `/` replaced by `-`. Files: `project_open_prs.md` and `project_todo.md`. Keep each file's frontmatter, and update its `description` date to today. If a new memory file is created, add one line to `MEMORY.md`.
2. **Otherwise** `HANDOFF.md` at the repo root, with the sections `## Open PRs` and `## To-do`. If it does not exist, ask the user before creating it, and suggest adding it to `.gitignore` if they don't want it committed.

If the user names other files, use those.

## Steps

1. **Read current state.** Read the tracking files. Run `git status` and `git log --oneline -10`. If `gh` is installed and authenticated, also run `gh pr view` for the current branch (skip silently when there is no PR or no `gh`).
2. **Reconstruct the session** from the conversation. Look for:
   - commits made and PRs opened, updated or merged
   - questions the user never answered, and decisions deferred
   - blockers found (CI failures, missing credentials, external dependencies)
   - tasks that were open at the start and are now done
3. **Update open PRs.** For the current branch's PR, update its status (pushed, review state, CI state), add newly committed changes, and note anything not yet pushed. For other PRs mentioned this session, update their status if it changed. Name the repo for PRs outside the current one.
4. **Update the to-do list.**
   - Mark finished items `[x]` and move them to a `Completed today (YYYY-MM-DD)` section, replacing any older one.
   - Add each unanswered question under a `## Pending decisions` section:
     `- [ ] **<label>** — <what needs deciding>. Context: <why it matters>. Next step: <who does what>.`
   - Update a blocker's note in place when its cause or status changed.
   - Add newly discovered work that is not already tracked.
5. **Print the resume summary** (not saved to a file, under 15 lines, omit empty sections):

   ```
   **Handoff — <date>**

   **Last commit:** <hash> <message>
   **Branch:** <branch> | **PR:** #<number> (<status>)

   **Pending decisions:**
   - <one line each>

   **Next action:** <the single most important thing to do on resume>

   **Blocked on:** <CI, review, someone else's action>
   ```

## Rules

- Edit only the tracking files. Never commit or push them.
- Skip any update for something already recorded and unchanged.
- If unsure whether an item is done, leave it open.
- Record only what happened in the session or what `git`/`gh` report. Do not invent status.
- Do not write secrets, tokens, or private message contents into the tracking files.
