# Triage: interruptions, fixes and reviews

Start from the parsed `results.md` (`results-format.md`).

## Resuming an interrupted run

`Stopped early` is `signed-out`, `browser-closed` or `app-unreachable`. These are interruptions, not PR defects. Don't count `not-run` as a fail, and don't start a new run.

1. Tell the user what happened, and how to fix it:
   - `signed-out`: the session expired. Sign back in, in the same Chrome window, as the same test user, and leave the tab on the app.
   - `browser-closed`: the CDP browser went away. Re-run `"$SKILL_DIR/scripts/launch-debug-chrome.sh" "<app url>"`, sign in again, and check the MCP is attached (`browser_tabs`).
   - `app-unreachable`: check the dev servers, restart any you started, and confirm the app URL responds.
2. Wait for the user to say it's ready, and confirm with `browser_tabs` that the tab is on the app.
3. Spawn a fresh tester for the **same run directory**. Give it the ids of the `not-run` scenarios, and tell it to keep the finished rows and their screenshots (in video mode, their replay notes in `video/replay-notes.md`) as they are. It tests only those scenarios, updates their rows and the counts, sets `Stopped early` back to `no`, and then writes `qa-comment.md` for the whole run.
4. If the same interruption happens twice in a row, ask the user whether to keep going or to finish with the remaining scenarios marked `skipped`.

## Fails on the user's own PR (isAuthor)

Show each finding: title, severity, expected vs actual, and screenshot path (a still in `video/stills/` in video mode). Then ask (AskUserQuestion):
- **Fix all of them:** spawn the fixer.
- **Fix some:** they name which, then spawn the fixer for those.
- **Don't fix; write the comment as-is:** go to final outputs. The comment states the failures.

Also ask whether the fixer may make local commits in the worktree, or should leave the changes uncommitted.

The fixer's brief: the worktree path, the PR number and base branch, the `results.md` path, the finding ids to fix, the screenshots folder (or `video/stills/` in video mode), and whether it may commit.

After the fixer finishes:
1. Relay its summary.
2. Prepare the re-run:
   - Make sure the dev servers serve the new code: hot reload, or restart them if the fixer says so (ask the user if they run the servers).
   - Confirm the tab is still signed in with `browser_tabs`.
3. Copy `qa-plan.md` into `run-<K+1>/`, adding scenarios for any new behaviour the fixes introduced.
4. Go back to "Run the tester" with a new tester that tests everything again.

Repeat until a run has no fails, or the user chooses to stop. After 3 fix rounds, ask before starting another.

When it passes after fixes, the tested code includes changes that aren't on GitHub yet:
- Ask whether to push them (`git -C <worktree> push origin HEAD:<headRefName>` for a same-repo PR). For a fork PR, the user pushes.
- If the user pushes, the comment's SHA must match what was pushed.
- If not, the comment's first line says the tested commit is local and unpushed.
- Never push without an explicit yes.

## Fails on someone else's PR

Don't offer the fixer. First produce the final outputs (step 11), so the user has the QA comment, which states the failures, whatever they decide about a review. Then show the findings, and offer to leave a review for the author:
- **Draft it.** A short summary, then one inline comment per finding at its suspected `file:line`, each with repro, expected vs actual, and the screenshot file name. A finding whose location is `unknown` goes in the review body, unless you can pin it to a line in the PR's diff yourself; then comment inline there and say the location is your inference.
- **Suggest the event.** `REQUEST_CHANGES` when any finding is a blocker or major, `COMMENT` for minor-only. The user picks.
- **Show the full draft, and post only after an explicit yes**, with `gh api repos/<owner>/<repo>/pulls/<N>/reviews` and `event`, `body`, `commit_id` (the tested head SHA) and `comments[]` (`path`, `line`, `side: "RIGHT"`, `body`).
- The GitHub API can't attach images. Tell the user they can edit the review to drag in the named screenshots or stills.

`env` items never go in the review as defects. Report them to the user separately.
