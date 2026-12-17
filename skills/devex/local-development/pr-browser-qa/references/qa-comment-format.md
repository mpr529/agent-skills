# QA comment format

In video mode (`Evidence: video` or `video, narrated` in the plan), the comment takes the shape in `video-walkthrough.md` instead. This file's wording rules still apply.

The comment is written so the user can paste it straight into a GitHub PR comment, delete each `[upload …]` placeholder line, and drag the named screenshot onto the spot where that line was. GitHub inserts the image markdown right there.

## File

- The comment is the whole file, raw markdown. Don't wrap it in a code fence or add anything before or after it.
- Every placeholder line is exactly `[upload <filename>]`, on its own line, naming a file that exists in the screenshots folder.

## Shape

```
## QA

Tested #<PR> head `<short sha>` on <environment, e.g. "staging" or "local dev server against the dev environment">. Mocked states used Playwright network mocks.

<One sentence describing what was observed for scenario 1.>
[upload pr<PR>-01-<slug>-real.png]

<One sentence for scenario 2> (mocked).
[upload pr<PR>-02a-<slug>-mocked.png]
[upload pr<PR>-02b-<slug>-mocked.png]

...

<Optional short closing lines: what's covered by automated tests instead of screenshots, anything skipped and why, and environment notes a reviewer needs.>
```

## Writing each scenario line

- Describe what was **observed**, as plain fact: "A 404 disables Pull with the refresh reason." Don't write "Verified that…" or "✅".
- Quote user-facing copy exactly as it appeared, including curly apostrophes.
- End with "(mocked)" when any part of the state came from a network mock. When only part was mocked, say which part: "(compute mocked)".
- Group related shots under one sentence with letter suffixes (`02a`, `02b`).
- A scenario that failed gets its own sentence saying what happened and what was expected. Don't soften it.
- A scenario that was skipped or couldn't be reached gets one sentence saying why (e.g. "The flag-off state is covered by `flag-off.spec.ts`; the flag couldn't be overridden in the browser.").
- Keep the comment proportionate. A few lines per scenario at most, and no restating of the PR description.

## Screenshot naming

`pr<PR>-<NN>[a-z]-<short-kebab-slug>-<real|mocked>.png`

The user uploads the screenshots by going down the folder sorted by name and dragging each file onto the next `[upload …]` line. So **sorting the folder by name must give exactly the order the placeholders appear in the comment**.
- `NN` is the scenario's position in the comment: `01`, `02`, `03`, … across the whole comment. Zero-pad it so `10` sorts after `09`.
- Don't restart or switch the numbering per section, area, or app (no `t1…` then `d1…`, no `ts-01` then `dart-01`). Plan scenario ids like `T1` or `D1` never go into file names.
- When a scenario has more than one shot, add letters in the order the placeholders appear: `02a`, `02b`.
- The slug comes after the number and only describes the shot.
- `real` means everything on screen came from real services. `mocked` means at least one response was mocked.
- Lowercase with hyphens, no spaces.
- Example sequence: `pr1234-01-modal-shows-real.png`, `pr1234-02a-tab-open-real.png`, `pr1234-02b-tab-closed-real.png`, `pr1234-03-delete-forbidden-tooltip-mocked.png`.
- Viewport and colour-scheme variants (`optional-checks.md`) are more lettered shots of the same scenario, with the variant in the slug: `pr1234-04a-banner-desktop-real.png`, `pr1234-04b-banner-narrow-real.png`.
- If you reorder the comment, rename the files so the order still matches.

## Screenshot content

- Capture enough of the page to show where the state is (the banner, the dialog over the page), not only a tight crop of one element.
- Show tooltips, focus rings, and inline errors while they're visible.
- Never include real user data that shouldn't be in a PR (other customers' names, tokens, emails beyond the test user's). Crop or pick a different record.

## Cloud mode

The skill posts the comment itself, so no one drags screenshots in. Each `[upload <file>]` line becomes `[<file>](<artifact link>)`, or `` `<file>` `` when there's no artifact host. The naming and ordering rules above still apply. See `cloud-mode.md`.
