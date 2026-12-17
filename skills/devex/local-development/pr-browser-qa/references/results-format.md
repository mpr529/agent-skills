# `results.md` format

The tester writes `results.md` in the run directory. The main session parses it during triage, so keep the headings, field labels and table columns exactly as shown.

````markdown
# QA results: PR #<N>, run <K>

- **Head:** <40-char sha tested>
- **Environment:** <e.g. local dev server against the dev environment>
- **Counts:** pass=<n> fail=<n> env=<n> skipped=<n> not-run=<n>
- **Stopped early:** no | signed-out | browser-closed | app-unreachable

## Scenarios

| id | status | screenshots | a11y | note |
|---|---|---|---|---|
| S1 | pass | pr57-01-share-button-real.png | ok | |
| S2 | fail | pr57-02-conflict-toast-mocked.png | n/a | See F1 |
| S3 | not-run | | | Session expired before this scenario |

## Findings

### F1: <title>
- **Scenario:** S2
- **Severity:** blocker | major | minor
- **Kind:** functional | a11y | layout
- **Repro:**
  1. <step>
- **Expected:** <…>
- **Actual:** <…>
- **Screenshots:** pr57-02-conflict-toast-mocked.png
- **Suspected location:** src/share/ShareDialog.tsx:88 | unknown

## Environment notes

- <what was seen, and why it isn't the PR's fault>
````

## Rules

- **One row per plan scenario**, in plan order, plus a row for any extra scenario the tester added (ids `X1`, `X2`, …).
- **The counts equal the number of rows with each status.**
- **Statuses:**
  - `pass`: matches the plan's expected result.
  - `fail`: a defect in the PR's changes.
  - `env`: blocked or skewed by the environment or test data, not the PR.
  - `skipped`: couldn't be reached at all. The note says why and names any automated test that covers it.
  - `not-run`: not attempted, because the run stopped early.
- **`a11y` column:** `ok`, `issues` (there's an a11y finding for this scenario), or `n/a` (the pass is off, or doesn't apply).
- **Severity:** `blocker` breaks the feature; `major` is wrong behaviour or copy the PR claims; `minor` is polish.
- Every `fail` row has at least one finding that names its scenario. Extra findings outside the plan can name an `X` scenario.
- **Stopped early:** when it isn't `no`, every scenario not finished is `not-run`. `qa-comment.md` is written only once every scenario has a final status.

## Video mode

When the plan says `Evidence: video` or `video, narrated` (`video-walkthrough.md`), the headings, fields and columns stay the same, with these changes:
- The `screenshots` column, and each finding's **Screenshots** field, name stills from `video/stills/` (e.g. `video/stills/02-fail-conflict-toast.png`) instead of screenshots.
- Each scenario's `note` starts with its chapter start time from that video's `video/<name>.chapters.json` (e.g. `0:24`), then any other note.
- A run that stopped early has no video yet, so `not-run` rows and the rows tested so far have no stills. Their replay notes are in `video/replay-notes.md`.
