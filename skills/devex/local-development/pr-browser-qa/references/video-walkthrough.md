# Video walkthrough

Follow this when the plan says `Evidence: video` or `video, narrated` (the second adds a voice-over for failures; see [Narration](#narration)). Locally the user picks it; in a Cursor Cloud Agent it's the default (see [In cloud mode](#in-cloud-mode)). Instead of one screenshot per scenario, the QA run produces **one annotated video** that walks through every scenario (or a few, for a long or wide PR; see [Splitting into several videos](#splitting-into-several-videos)). The user drags the file into the PR comment (in cloud mode, the comment links it). The details a screenshot comment would carry in text go into on-screen annotations:

| In a screenshot comment | In the video |
|---|---|
| "Tested #N head `sha` on <env>" | Intro card, plus the caption strip's footer line on every frame |
| One sentence per scenario | Caption strip: "Scenario 3 of 9" and the scenario title |
| "(mocked)" and what was mocked | Caption badge: `Real data`, or `Mocked: 409 from POST …/workspaces` |
| What was observed, with exact copy | Result in the caption strip (`✓ Pass: Inline error: "…"`), plus a green/red/amber box around the evidence on the app |
| Skipped and automated-test notes | Short skipped entries, and lines on the closing summary card |
| Failures | A red `✗ Fail` result showing what happened, and its line on the summary card |

The text annotations go in a **caption strip below the app** (the video is the app's viewport plus 150 px), so they never cover the app's own UI. Only the cursor and the evidence boxes are drawn on the app. The recorder records the app and the caption strip as two videos and stacks them with ffmpeg.

The comment itself becomes a header line, the video placeholder, a chapter table, and a sentence for each failure (see [The comment](#the-comment)).

**Testing doesn't change.** Test every scenario through the Playwright MCP in the signed-in tab, exactly as in screenshot mode, and judge each one. The video is recorded afterwards: a script replays the flows you've already proved work, in a separate headless Chrome that starts with a copy of the signed-in session. That keeps the recording clean, with no retries or dead ends, and never drives or resizes the user's tab.

## Order of work

1. Test every scenario through the MCP and judge it. Take working screenshots only if they help you judge (save them to `<run dir>/working/`). They aren't deliverables.
2. As you finish each scenario, add its replay notes to `<run dir>/video/replay-notes.md`: the URL to start from, the exact locators and steps, the mocks (routes, bodies, hit counts), and the observed copy. Also note every real write (see [Real writes](#real-writes-must-not-be-sent-twice)). Write them as you go, not at the end, so a tester resuming an interrupted run can record scenarios it didn't test.
3. Once every scenario has a final status, write `<run dir>/video/record.mjs`. If the run stops early (`signed-out`, `browser-closed` or `app-unreachable`), don't record. A resumed run reads `replay-notes.md` for the finished scenarios, tests the `not-run` ones, and then records the whole video.
4. Capture the session, then run the script right away (session tokens expire).
5. Delete the session file, and confirm the user's tab is still signed in.
6. Review the video. Re-record only for a real problem.
7. Write `qa-comment.md` and `results.md`.

## Recorder setup

The main session has already run `scripts/setup-recorder.sh` (with `--narrate` for `video, narrated`). Your prompt gives you the recorder directory it printed (default `~/.cache/pr-browser-qa-recorder`), which holds `recorder.mjs`, `capture-session.mjs`, and a pinned Playwright. If the directory is missing, run the script yourself: `<skill dir>/scripts/setup-recorder.sh`. Import the recorder by its absolute path. Don't install anything into the worktree.

## Capture the signed-in session

```bash
node <recorder dir>/capture-session.mjs --app "<app url>" --out "<run dir>/session/session.json" --cdp "http://127.0.0.1:<port>"
```

- It attaches to the user's debug browser, finds the tab whose URL starts with `--app`, and saves its cookies, `localStorage`, and `sessionStorage`. It also saves the browser's user agent. Then it disconnects without navigating, reloading, or closing anything.
- `sessionStorage` is restored into the recording tab before the app's scripts run. Some apps keep state there that the replay depends on, e.g. an app that keeps its active org in `sessionStorage`. So put the tab in the state the plan needs (the right org, tenant or workspace) **before** you capture.
- Add `--indexeddb` only if the app keeps sign-in state in IndexedDB.
- The file holds live session tokens. It's written with mode 600 inside `.pr-browser-qa/`, which git ignores. Never copy it anywhere else, print it, or quote it. Delete it as soon as recording is done: `rm -rf "<run dir>/session"`.
- After recording, run `browser_tabs` and check the user's tab is still signed in. If refresh-token rotation in the recording browser signed it out, report that as an `env` note so the main session can ask the user to sign in again.
- If the recording opens on a sign-in page, the session didn't carry over. Check that `--app` matched the right tab, and try `--indexeddb`. If it still fails, say so in `results.md` and fall back to screenshot mode: create `screenshots/`, re-take each scenario's screenshot through the MCP, and follow the comment format reference.

## The recording script

```js
import { startRecording } from '<recorder dir>/recorder.mjs';

const qa = await startRecording({
  name: 'pr<PR>-qa-walkthrough',
  outDir: '<run dir>/video',
  session: '<run dir>/session/session.json',
  header: 'PR #<PR> · <short sha> · <environment>',
  total: <number of scenarios>,
});
const { page } = qa;

try {
  await qa.intro({
    title: 'PR #<PR>: <PR title>',
    lines: ['Head <short sha> on <environment>', 'Mocked states use Playwright network mocks', '<N> scenarios'],
  });

  await qa.scenario(1, 'Duplicate name is flagged as you type');
  await page.goto('<app url>/<route>');
  await qa.type(page.getByLabel('Workspace name'), 'Finance', 'Typing a name already used in the sandbox org');
  const error = page.getByText('A workspace with this name already exists');
  await error.waitFor();
  await qa.result('pass', 'Inline error: "A workspace with this name already exists in this sandbox."', { locator: error });

  await qa.scenario(2, 'Create rejected with 409 shows the reason', { mocked: '409 from POST …/sandboxes' });
  let hits = 0;
  await page.route('**/v1/sandboxes', (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    hits++;
    return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ /* real error shape */ }) });
  });
  // ...steps...
  if (hits !== 1) throw new Error(`409 mock hit ${hits} times`);
  await qa.result('pass', '…', { locator: … });
  await qa.resetMocks();

  await qa.skipped(3, 'Flag-off state', 'Covered by CreateDialog.test.tsx; the flag can’t be flipped in this env');

  await qa.summary({ notes: ['Covered by automated tests: …'] });
  console.log(await qa.finish());
} catch (e) {
  await qa.discard();
  throw e;
}
```

| Helper | What it does |
|---|---|
| `intro({ title, lines })` | Full-screen title card. Call it first, before any navigation. |
| `scenario(n, title, { mocked })` | Starts a chapter and sets the caption: "Scenario n of total", the title, and a `Real data` or `Mocked: …` badge. Clears the previous step, result, and boxes. `mocked` is `false`, `true`, or a short note of what was mocked. |
| `step(text)` | The caption's step line, e.g. "Clicking Create". |
| `click` / `hover` / `type` / `fill` / `select` / `press` / `drag` | Show the step (when given text), move the visible cursor, do the action, then pause briefly. `type` types visibly and clears the field first. Use `fill` for long text the viewer doesn't need to watch. |
| `drag(locator, target, text, { from, to })` | Real mouse drag with the cursor following it. `target` is a locator or `{ dx, dy }`. Use it for resize handles, sliders, and drag-and-drop, where `locator.dragTo` often doesn't fire. |
| `callout(locator, label)` | Neutral blue box. `hold: 0` keeps it until `clearCallouts()`. |
| `result(status, observed, { locator, label, keep })` | `status` is `pass`, `fail`, `env`, or `skipped`. Shows `✓ Pass: <observed>` in the caption, boxes the locator in that colour, hides the cursor, and saves a still (app plus caption) to `video/stills/`. The box is cleared after its hold, so it never frames whatever replaces the element; `keep: true` leaves it up until the next `scenario()` or `clearCallouts()`. Call it more than once for a scenario with several checks. The chapter takes the worst status. |
| `skipped(n, title, reason)` | A short chapter for a scenario that can't be shown. |
| `resetMocks()` | `page.unrouteAll()`, between scenarios. |
| `summary({ notes })` | Closing card: pass/fail counts, one line per scenario, then your notes. A list too long for one screen is split across slides ("Summary (1 of 2)"), each held long enough to read, with the notes kept together. Don't drop notes to make it fit. |
| `say(text)` | With `narrate: true`, speaks `text` over the video and waits until it's done. Without it, does nothing. |
| `{ say }` option | `scenario`, `step`, the actions, `callout` and `result` all take `{ say: '…' }`: the line is spoken as that caption appears, and the call waits for the longer of its usual pause and the speech. |
| `finish()` | Stacks the app and caption videos into `<name>.mp4`, mixes in any narration, writes `<name>.chapters.json`, and prints each chapter's start time (and each narration line's, plus any line the speech engine couldn't speak). |
| `discard()` | Closes without saving, when the script throws. |
| `qa.page`, `qa.context` | The Playwright page and context, for anything else (routes, `waitForResponse`, `clock`). |

Options for `startRecording`: `viewport` (the app's size, default 1440×900; the video is 150 px taller for the caption strip), `pace` (multiplies every built-in pause; 0.8 is snappier), and `narrate` (`true` for `video, narrated`; see [Narration](#narration)). Keep `observed` to what fits in four lines of the caption, about 300 characters.

### Rules for the script

- **One chapter per plan scenario, in comment order**, numbered 1, 2, 3 across the whole video. Use the same titles in `scenario()`, the chapter table, and `results.md`.
- **The recording must show what you observed when testing.** Each scenario asserts its expected state (`await locator.waitFor()`, then compare the text) before calling `result()`, and throws if it isn't there. If the replay disagrees with your MCP testing, find out why before recording again. A flaky state isn't a pass.
- **Failing scenarios are recorded too**, with `result('fail', <what actually happened>)` and a box around the wrong state. Assert that the wrong state appears, so the video shows the defect reliably.
- **Port the mocks exactly** as you used them through the MCP (same routes, methods, and bodies with real ids), and check each one's hit count before `result()`. `references/network-mocking.md` still applies: install routes before the request, match narrowly, and fulfil CORS preflights for cross-origin APIs.
- **Start each scenario from a direct URL** where you can, instead of clicking through navigation already shown in an earlier chapter. One clear setup per scenario is enough.
- **Keep it short.** Aim for under 3 minutes a video; split a longer run (see below). Use `pace: 0.8` for long runs. Don't add pauses beyond the built-in ones unless the viewer needs time to read something.
- **Wait on conditions, not fixed sleeps.** Wait for the state you need (`await locator.waitFor()`, `page.waitForResponse(...)`, `page.waitForURL(...)`) instead of `qa.pause()` or `page.waitForTimeout()`. When something genuinely takes a while, such as a save or an import, call `qa.step('Waiting for the export to finish')` first, so the viewer knows why nothing is moving.

### Splitting into several videos

One video is the default and usually right. Split only when a single one would run past about 3 minutes, or when the scenarios cover unrelated parts of the app (say a settings page and a separate export flow).

- Record one video per area or time slice, each with its own `startRecording({ name: 'pr<PR>-qa-walkthrough-<area>' })`, intro card, summary and `finish()`. Use a short lowercase `<area>`, e.g. `settings`, `export`. Run them one after another from the same `record.mjs`, each from a fresh `startRecording`.
- Scenario numbers continue across the videos (1–5 in the first, 6–9 in the second), and every video gets the same `total`, so "Scenario 6 of 9" is right and stills never collide.
- Each `finish()` writes its own `<name>.chapters.json`, and chapter times are relative to that video.
- Keep each file under 10 MB. Splitting also means less re-encoding.

### Real writes must not be sent twice

The replay repeats every request your testing sent. A read is harmless. A write that changed real state (it created, deleted, or changed something) must not be sent again, because the replay would create a second sandbox, delete a second record, and so on.

- While testing, capture the real response of every such write (status and body, as in "Capture real responses first" in the mocking reference).
- In the recording, fulfil that request with the captured response, and mark the scenario's badge to say so, e.g. `mocked: 'Create replayed from the tested response'`.
- Writes the user's plan says are safe to repeat (idempotent saves, or a toggle that the scenario turns back) can go through for real. Say why in `results.md`.

### Narration

Only for `video, narrated`. A reviewer skimming the video should hear what went wrong without reading the caption, so narrate the failures and leave everything else silent.

- Pass `narrate: true` to `startRecording`. The recorder speaks with Piper, set up by `setup-recorder.sh --narrate`, and falls back to macOS `say` or `espeak-ng`. If it finds none, it prints a warning and records without sound: say so in `results.md` and in the comment's closing lines.
- For each `fail` scenario, speak two lines: what should happen, as the scenario starts, and what happened instead, as the result appears:
  ```js
  await qa.scenario(2, 'Create rejected with 409 shows the reason', {
    mocked: 'POST /sandboxes returns 409',
    say: 'Scenario 2. Creating a duplicate sandbox should show why it was rejected.',
  });
  // ... steps ...
  await qa.result('fail', 'Dialog closed with no message; the 409 reason was not shown', {
    locator: dialog,
    say: 'Instead, the dialog closes and the reason is never shown.',
  });
  ```
- Passing, `env` and `skipped` scenarios, the intro and the summary stay silent.
- One short sentence per line, in plain words a listener can follow: no ids, URLs, selectors or status codes unless they're the point. It's a summary of the caption, not a reading of it.
- `finish()` prints each narration line with its time in the video, for the review below. If the speech engine fails on a line, the recording carries on without it, and `finish()` lists it under "couldn't be spoken" (and returns it in `unspoken`). Re-record once; if it fails again, deliver the video without narration and say so in the comment.

## Review the video

```bash
ffprobe -v error -show_entries format=duration -of csv=p=0 "<run dir>/video/pr<PR>-qa-walkthrough.mp4"   # once per video
ls -l "<run dir>/video/"
```

- Look at every still in `video/stills/`: each one should show the evidence boxed and the result line readable.
- Extract a frame a second after each chapter starts (times in that video's `<name>.chapters.json`), plus the first and last frames, and look at them:
  ```bash
  ffmpeg -v error -y -ss <seconds> -i <video> -frames:v 1 "<run dir>/video/frames/<n>.png"
  ```
  Check that each chapter starts on the right page, signed in, with the caption showing the right scenario at the same moment as the app (the two are recorded separately and stacked), and that no box label hides something a viewer needs.
- **Size:** GitHub comment uploads allow up to 100 MB on paid plans and 10 MB on free ones. Keep the video under 10 MB. If it's bigger, re-encode it with a higher CRF, or shorten it:
  ```bash
  ffmpeg -v error -y -i in.mp4 -c:v libx264 -crf 33 -preset slow -pix_fmt yuv420p -movflags +faststart -an out.mp4
  ```
  For a narrated video, use `-c:a copy` instead of `-an`, so the voice-over survives.
- **Narration** (`video, narrated` with at least one failed scenario): check the video has an audio track and that it isn't silent, then extract a frame at each narration line's time and check the screen matches what's being said:
  ```bash
  ffprobe -v error -show_entries stream=codec_type -of csv=p=0 <video>   # lists "audio"
  ffmpeg -v info -i <video> -af volumedetect -f null - 2>&1 | grep mean_volume   # well above -90 dB
  ```
  When every scenario passed, nothing is spoken, so the video correctly has no audio track. That isn't a problem.
- Re-record only for a real problem: wrong state, signed out, evidence hidden, a scenario missing, or a failure without its narration.

## The comment

In video mode, `qa-comment.md` takes this shape instead of the one in `qa-comment-format.md`. The rules for raw markdown, observed-fact wording, and exact copy still apply.

```
## QA

Tested #<PR> head `<short sha>` on <environment>. Mocked states used Playwright network mocks. The video walks through every scenario, with its setup, real or mocked data, and result annotated on screen.

[upload pr<PR>-qa-walkthrough.mp4]

| Time | Scenario | Result |
|---|---|---|
| 0:06 | 1. Duplicate name is flagged as you type | ✅ |
| 0:24 | 2. Create rejected with 409 shows the reason (mocked) | ❌ |
| 0:51 | 3. Flag-off state | ⏭️ skipped |

<One sentence per failure: what happened, and what was expected. Don't soften it.>

<Optional short closing lines: what's covered by automated tests, anything skipped and why, environment notes a reviewer needs.>
```

- `Time` is the chapter start from the video's `<name>.chapters.json`, as `m:ss`.
- Results: ✅ pass, ❌ fail, ⚠️ env, ⏭️ skipped. Add "(mocked)" to the scenario's title cell when it used a mock.
- The placeholder is exactly `[upload pr<PR>-qa-walkthrough.mp4]`, on its own line, and it names the file in `video/`.
- **Several videos:** one placeholder per video, each named `[upload pr<PR>-qa-walkthrough-<area>.mp4]` and followed by its own `Time | Scenario | Result` table, so times are relative to that video. Scenario numbers continue across the tables. Put a short line above each placeholder saying what that video covers, e.g. "Settings page (scenarios 1–5):". Closing lines and failure sentences go after the last table.

## Outputs in video mode

All in the run directory:
- `video/pr<PR>-qa-walkthrough.mp4` and `video/pr<PR>-qa-walkthrough.chapters.json` (one pair per video, named `-<area>` when split), `video/stills/`, `video/replay-notes.md`, and `video/record.mjs` (so a later run can re-record it)
- `qa-comment.md` in the shape above
- `results.md`, in the format of `results-format.md`, with the video-mode changes listed there: stills instead of screenshot names, and each scenario's chapter time
- no `session/` directory: it's deleted after recording
- no `screenshots/` directory is needed

## In cloud mode

Everything above applies, with these differences (`cloud-mode.md` has the rest of the cloud flow). Nobody is watching, and there's no signed-in tab to copy.

- **Setup:** `setup-recorder.sh --into "$QA_TMP"` (plus `--narrate` for `video, narrated`, which puts Piper in `$QA_TMP/piper`) has already copied the recorder next to the Playwright the tests use. Your prompt gives you `$QA_TMP` as the recorder directory. Import `$QA_TMP/recorder.mjs`, and run the script from `$QA_TMP`. Install nothing else.
- **Session:** skip `capture-session.mjs`. Pass the login script's `$QA_TMP/auth.json` as `session`. It's a bare Playwright `storageState`, which the recorder accepts. Log in once, unrecorded, so the video never shows the login page. If the replay opens on a sign-in page, re-run the login command once and record again.
- **No session to delete or tab to check.** `auth.json` stays in `$QA_TMP` and is deleted at the end of the run (`cloud-mode.md`, section 10).
- **Write the script** in `$QA_TMP/record.mjs`, and keep a copy at `<run dir>/video/record.mjs`. Everything else (replay notes, assertions before `result()`, real writes replayed from captured responses, splitting) is the same.
- **Delivery:** in a Cursor Cloud Agent, copy each MP4 to `/opt/cursor/artifacts/` and link it as `[<file>.mp4](https://cursor.com/agents/<agent-id>/artifacts?path=%2Fopt%2Fcursor%2Fartifacts%2F<file>.mp4)`. The comment's `[upload …]` lines become those links, and the chapter table stays. The 10 MB upload limit doesn't apply, but keep each video reasonably small.
- **Failure:** if the recorder setup or the recording fails after a real attempt, take the scenario screenshots with `page.screenshot` instead, change the plan's `Evidence` line to `screenshots`, and say in the comment that the video couldn't be recorded and why.
