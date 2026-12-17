// Records one annotated pr-browser-qa walkthrough video. See references/video-walkthrough.md for usage.
//
// The recording runs in its own headless Chrome, started from session.json, which
// capture-session.mjs saved from the user's signed-in debug browser. So the video opens signed
// in, and the user's own tab is never driven or resized.
//
// Two videos are recorded at once and stacked with ffmpeg:
//   - the app, with only the cursor and the evidence boxes drawn on it (overlay.js)
//   - a caption strip below it with the scenario number, title, real/mocked badge, step, result,
//     and a PR / commit / environment line
// So the annotation text never covers the app's own UI.
//
// With narrate: true, `say` lines are spoken with a local text-to-speech engine and mixed into the
// MP4 as an audio track. Without it they're skipped, so one script can record either way.
import { chromium } from 'playwright';
import { execFile, spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const run = promisify(execFile);
const OVERLAY_PATH = fileURLToPath(new URL('./overlay.js', import.meta.url));
const CAPTION_HEIGHT = 150;
// setup-recorder.sh --narrate installs Piper and its voice next to this file.
const PIPER_PYTHON = fileURLToPath(new URL('./piper/bin/python', import.meta.url));
const PIPER_VOICE = fileURLToPath(new URL('./voices/en_US-lessac-medium.onnx', import.meta.url));

const STATUS = {
  pass: { color: '#15803d', icon: '✓', word: 'Pass' },
  fail: { color: '#b91c1c', icon: '✗', word: 'Fail' },
  env: { color: '#b45309', icon: '!', word: 'Environment issue' },
  skipped: { color: '#4b5563', icon: '–', word: 'Skipped' },
};
const RANK = { pass: 0, skipped: 1, env: 2, fail: 3 };
const INFO = '#2563eb';

const slugify = (s) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 48) || 'shot';
const clock = (ms) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};
const escapeHtml = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

const CAPTION_HTML = `<!doctype html><html><head><meta charset="utf-8"><style>
  html, body { margin: 0; height: 100%; background: #0b1220; color: #fff; overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  #bar { position: relative; height: 100%; box-sizing: border-box; border-top: 2px solid #1e293b;
    display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: 28px; padding: 14px 28px 28px; }
  #meta { display: flex; align-items: center; gap: 10px; font-size: 12px; font-weight: 600; color: #94a3b8;
    text-transform: uppercase; letter-spacing: .7px; }
  #label { white-space: nowrap; }
  #badge { padding: 2px 8px; border-radius: 999px; font-size: 12px; letter-spacing: .3px; text-transform: none;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #badge.real { background: #1e3a8a; color: #dbeafe; } #badge.mocked { background: #78350f; color: #fef3c7; }
  #badge:empty { display: none; }
  #title { margin-top: 6px; font-size: 21px; font-weight: 650; line-height: 1.25;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  #step { margin-top: 6px; font-size: 15px; line-height: 1.35; color: #cbd5e1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #step:not(:empty)::before { content: "\\25B8  "; color: #60a5fa; }
  #result { align-self: center; padding: 9px 13px; border-radius: 7px; font-size: 15px; font-weight: 600; line-height: 1.38;
    display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
  #result:empty { display: none; }
  #footer { position: absolute; left: 28px; right: 28px; bottom: 8px; font-size: 12px; color: #64748b;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style></head><body><div id="bar">
  <div><div id="meta"><span id="label"></span><span id="badge"></span></div><div id="title"></div><div id="step"></div></div>
  <div style="display:flex;align-items:center;min-width:0"><div id="result"></div></div>
  <div id="footer"></div>
</div><script>
  window.render = (s) => {
    const $ = (id) => document.getElementById(id);
    $('label').textContent = s.label || '';
    $('badge').textContent = s.badge || '';
    $('badge').className = s.badgeKind || '';
    $('title').textContent = s.title || '';
    $('step').textContent = s.step || '';
    $('result').textContent = s.result ? s.result.text : '';
    $('result').style.background = s.result ? s.result.color : '';
    $('footer').textContent = s.header || '';
  };
</script></body></html>`;

async function launch(headless) {
  // Prefer the installed Chrome: it matches the browser the user signed in with, and needs no
  // Playwright browser download. Fall back to Playwright's Chromium if it was installed.
  try {
    return await chromium.launch({ channel: 'chrome', headless });
  } catch (chromeError) {
    try {
      return await chromium.launch({ headless });
    } catch {
      throw new Error(`Couldn't launch Chrome for recording: ${chromeError.message}`);
    }
  }
}

async function requireFfmpeg() {
  try {
    await run('ffmpeg', ['-version']);
  } catch {
    throw new Error('Video mode needs ffmpeg on PATH (brew install ffmpeg) to stack the caption strip under the app.');
  }
}

const works = async (cmd, args) => {
  try {
    await run(cmd, args);
    return true;
  } catch {
    return false;
  }
};

/** Piper if setup-recorder.sh --narrate installed it, else macOS `say`, else espeak-ng, else null. */
async function findSpeechEngine() {
  const python = process.env.PR_BROWSER_QA_PIPER_PYTHON || PIPER_PYTHON;
  const voice = process.env.PR_BROWSER_QA_PIPER_VOICE || PIPER_VOICE;
  // Piper also needs the voice's config, which sits next to the model as <voice>.onnx.json.
  if (existsSync(python) && existsSync(voice) && existsSync(`${voice}.json`) && (await works(python, ['-m', 'piper', '--help']))) {
    return { name: 'piper', python, voice, ext: 'wav' };
  }
  if (process.platform === 'darwin' && (await works('say', ['-v', '?']))) return { name: 'say', ext: 'aiff' };
  if (await works('espeak-ng', ['--version'])) return { name: 'espeak-ng', ext: 'wav' };
  return null;
}

function synthesize(engine, text, file) {
  const [cmd, args] = {
    piper: [engine.python, ['-m', 'piper', '-m', engine.voice, '-f', file]],
    say: ['say', ['-o', file, '-f', '-']],
    'espeak-ng': ['espeak-ng', ['-s', '165', '-w', file, '--stdin']],
  }[engine.name];
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { stdio: ['pipe', 'ignore', 'pipe'] });
    let stderr = '';
    child.stderr.on('data', (d) => (stderr += d));
    child.on('error', reject);
    child.on('close', (code) => (code === 0 ? resolve() : reject(new Error(`${engine.name} exited with ${code}: ${stderr}`))));
    child.stdin.end(text);
  });
}

async function durationMs(file) {
  const { stdout } = await run('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file]);
  return Math.round(parseFloat(stdout) * 1000);
}

/**
 * Starts a recorded browser session.
 *
 * @param {object} opts
 * @param {string} opts.name   File name without extension, e.g. "pr1234-qa-walkthrough".
 * @param {string} opts.outDir Directory for the video, <name>.chapters.json, and stills/.
 * @param {string|object} opts.session Path to session.json from capture-session.mjs (or its contents), or,
 *   in cloud mode, a Playwright storageState file (like auth.json) or object.
 * @param {string} opts.header Caption footer line, on every frame, e.g. "PR #1234 · abc1234 · local dev server".
 * @param {number} opts.total  Number of scenarios in the whole plan, for "Scenario 3 of 9". When the
 *   walkthrough is split across videos, give every video the same total and keep numbering scenarios
 *   across them, so stills never collide.
 * @param {{width:number,height:number}} [opts.viewport] The app's viewport. The video is this wide
 *   and 150 px taller, for the caption strip.
 * @param {number} [opts.pace]  Multiplier for every built-in pause. 1 = default, 0.7 = snappier.
 * @param {boolean} [opts.narrate] Speak every `say` line into the video's audio track. When false,
 *   `say` lines are skipped. When no speech engine is installed, it warns and records silently;
 *   finish() then returns narrated: false.
 * @param {boolean} [opts.headless]
 */
export async function startRecording({
  name,
  outDir,
  session,
  header = '',
  total,
  viewport = { width: 1440, height: 900 },
  pace = 1,
  narrate = false,
  headless = true,
}) {
  if (!name || !outDir || !session) throw new Error('startRecording needs name, outDir, and session');
  await requireFfmpeg();
  const engine = narrate ? await findSpeechEngine() : null;
  if (narrate && !engine) {
    console.warn('narrate: no speech engine found (run setup-recorder.sh --narrate); recording without narration.');
  }
  const clips = [];
  const unspoken = [];
  const raw = typeof session === 'string' ? JSON.parse(await fs.readFile(session, 'utf8')) : session;
  // capture-session.mjs wraps the storageState; a cloud login script saves it bare.
  const saved = raw.storageState ? raw : { storageState: raw };
  await fs.mkdir(outDir, { recursive: true });
  const stillsDir = path.join(outDir, 'stills');
  await fs.mkdir(stillsDir, { recursive: true });
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'pr-browser-qa-video-'));
  const captionSize = { width: viewport.width, height: CAPTION_HEIGHT };

  const browser = await launch(headless);

  // The caption strip gets its own context, so it shares no storage with the app.
  const captionContext = await browser.newContext({
    viewport: captionSize,
    deviceScaleFactor: 1,
    recordVideo: { dir: path.join(tmp, 'caption'), size: captionSize },
  });
  const caption = await captionContext.newPage();
  const tCaption = Date.now();
  // A real navigation, not setContent: until the first one, headless Chrome sends short frames
  // that show up as a grey band in the recording.
  await caption.goto(`data:text/html;charset=utf-8,${encodeURIComponent(CAPTION_HTML)}`);

  const context = await browser.newContext({
    storageState: saved.storageState,
    // The signed-in browser's own user agent, so the app sees the same client it signed in with.
    userAgent: saved.userAgent,
    viewport,
    deviceScaleFactor: 1,
    ignoreHTTPSErrors: true,
    recordVideo: { dir: path.join(tmp, 'app'), size: viewport },
  });

  // storageState has cookies and localStorage, not sessionStorage. Restore the signed-in tab's
  // sessionStorage once per tab, before the app's own scripts run (e.g. for an app that keeps its
  // active org selection there).
  if (saved.sessionStorage && Object.keys(saved.sessionStorage.items || {}).length) {
    await context.addInitScript(({ origin, items }) => {
      if (location.origin !== origin) return;
      try {
        if (sessionStorage.getItem('__pr_browser_qa_restored')) return;
        for (const [k, v] of Object.entries(items)) sessionStorage.setItem(k, v);
        sessionStorage.setItem('__pr_browser_qa_restored', '1');
      } catch {}
    }, saved.sessionStorage);
  }
  await context.addInitScript({ path: OVERLAY_PATH });

  const page = await context.newPage();
  // Playwright starts each video when its page opens. Chapter times are measured from the app
  // page, and the caption video is trimmed by the head start it got.
  const t0 = Date.now();
  const captionLead = t0 - tCaption;
  // Until the first real navigation, headless Chrome sends short frames that show up as a grey
  // strip along the bottom of the video. A data: navigation fixes it before the intro card.
  await page.goto('data:text/html,<body style="margin:0;background:%230f172a">');
  const now = () => Date.now() - t0;

  const captionState = { header };
  const setCaption = async (patch) => {
    Object.assign(captionState, patch);
    await caption.evaluate((s) => window.render(s), captionState);
  };
  await setCaption({});

  const overlayState = {};
  const overlay = (fn, ...args) =>
    page.evaluate(({ fn, args }) => window.__prBrowserQa && window.__prBrowserQa[fn](...args), { fn, args }).catch(() => {});
  page.on('load', () => overlay('setState', overlayState));
  const setOverlay = async (patch) => {
    Object.assign(overlayState, patch);
    await overlay('setState', patch);
  };

  const wait = (ms) => page.waitForTimeout(Math.round(ms * pace));
  // Waits out whatever part of a helper's usual pause the narration didn't already fill.
  const waitRest = (ms, spokenMs) => page.waitForTimeout(Math.max(Math.round(ms * pace) - spokenMs, 0));
  const rectOf = async (locator) => {
    await locator.scrollIntoViewIfNeeded();
    const box = await locator.boundingBox();
    if (!box) throw new Error(`Element is not visible: ${locator}`);
    return box;
  };

  const chapters = [];
  let current = null;

  // Renders a full-screen card and returns how many of its lines fit on screen.
  async function renderCard({ kicker = '', title, lines = [], bullets = true }) {
    const items = lines.map((l) => `<li>${escapeHtml(l)}</li>`).join('');
    await setOverlay({ hidden: true });
    await overlay('clearHighlights');
    await setCaption({ label: '', title: '', badge: '', badgeKind: '', step: '', result: null });
    await page.setContent(`<!doctype html><html><head><meta charset="utf-8"><style>
      html,body{margin:0;height:100%;background:#0f172a;color:#e2e8f0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
      main{height:100%;display:flex;flex-direction:column;justify-content:safe center;padding:24px 9vw;box-sizing:border-box}
      .k{font-size:18px;font-weight:600;letter-spacing:1.5px;text-transform:uppercase;color:#93c5fd}
      h1{margin:14px 0 26px;font-size:38px;line-height:1.2;font-weight:700;color:#fff;max-width:1100px}
      ul{margin:0;padding:0;list-style:none;font-size:21px;line-height:1.65;max-width:1100px}
      ul.b li::before{content:"\\2022";color:#60a5fa;margin-right:12px}
    </style></head><body><main><div class="k">${escapeHtml(kicker)}</div><h1>${escapeHtml(title)}</h1><ul class="${bullets ? 'b' : ''}">${items}</ul></main></body></html>`);
    return page.evaluate(() => {
      const bottom = innerHeight - parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom);
      return [...document.querySelectorAll('li')].filter((li) => li.getBoundingClientRect().bottom <= bottom).length;
    });
  }

  async function card({ hold = 4000, ...content }) {
    await renderCard(content);
    await wait(hold);
  }

  function closeChapter() {
    if (!current) return;
    current.endMs = now();
    current = null;
  }

  async function saveStill(file) {
    const appShot = path.join(tmp, 'still-app.png');
    const captionShot = path.join(tmp, 'still-caption.png');
    await page.screenshot({ path: appShot });
    await caption.screenshot({ path: captionShot });
    await run('ffmpeg', ['-v', 'error', '-y', '-i', appShot, '-i', captionShot, '-filter_complex', 'vstack=inputs=2', file]);
  }

  const qa = {
    page,
    context,

    /**
     * Speaks one line into the video and returns how many ms it took, or 0 without narration.
     * The next action waits until the line has finished, so lines never overlap or lag the screen.
     * If the speech engine fails, the line is skipped with a warning and the recording carries on;
     * finish() lists the skipped lines.
     */
    async say(text) {
      if (!engine || !text) return 0;
      // The clip is placed where this call started, so the screen keeps showing the current state
      // with the voice over it while the clip is being generated.
      const start = Date.now();
      const file = path.join(tmp, `say-${clips.length}.${engine.ext}`);
      let spokenMs;
      try {
        await synthesize(engine, text, file);
        spokenMs = (await durationMs(file)) + 250;
      } catch (err) {
        console.warn(`narrate: ${engine.name} couldn't speak "${text}": ${err.message}`);
        unspoken.push({ atMs: start - t0, text });
        return 0;
      }
      clips.push({ file, offsetMs: start - t0, text });
      await page.waitForTimeout(Math.max(spokenMs - (Date.now() - start), 0));
      return Date.now() - start;
    },

    /** Full-screen title card. Use once at the start, before the first navigation. */
    async intro({ title, lines = [], hold = 4500 }) {
      await card({ kicker: 'QA walkthrough', title, lines, hold });
    },

    /**
     * Starts a scenario: sets the caption's "Scenario N of M", title, and real/mocked badge, and
     * opens a chapter in <name>.chapters.json. `mocked` is false for real data, true, or a short note of
     * what was mocked ("403 from the sandboxes API").
     */
    async scenario(n, title, { mocked = false, hold = 1600, say } = {}) {
      closeChapter();
      await overlay('clearHighlights');
      current = { n, title, mocked: Boolean(mocked), startMs: now(), results: [], status: null };
      chapters.push(current);
      await setOverlay({ hidden: false, cursorHidden: true });
      await setCaption({
        label: total ? `Scenario ${n} of ${total}` : `Scenario ${n}`,
        title,
        badge: mocked ? (mocked === true ? 'Mocked' : `Mocked: ${mocked}`) : 'Real data',
        badgeKind: mocked ? 'mocked' : 'real',
        step: '',
        result: null,
      });
      await waitRest(hold, await qa.say(say));
    },

    /**
     * Sets the caption's step line, just before an action, e.g. "Typing a name that's taken".
     * With only `say`, the step line is left as it is.
     */
    async step(text, { hold = 700, say } = {}) {
      if (text || !say) await setCaption({ step: text || '' });
      await waitRest(hold, await qa.say(say));
    },

    async pause(ms = 1500) {
      await wait(ms);
    },

    /** Moves the visible cursor to the element. */
    async point(locator) {
      const box = await rectOf(locator);
      await overlay('moveCursor', box.x + box.width / 2, box.y + box.height / 2);
      await wait(450);
      return box;
    },

    async click(locator, text, { after = 1000, say } = {}) {
      if (text || say) await qa.step(text, { say });
      const box = await qa.point(locator);
      await overlay('pulse', box.x + box.width / 2, box.y + box.height / 2);
      await locator.click();
      await wait(after);
    },

    async hover(locator, text, { after = 1200, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await qa.point(locator);
      await locator.hover();
      await wait(after);
    },

    /** Types visibly. Use fill() for long text the viewer doesn't need to watch. */
    async type(locator, value, text, { delay = 45, after = 900, clear = true, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await qa.click(locator, null, { after: 150 });
      if (clear) await locator.fill('');
      await locator.pressSequentially(value, { delay });
      await wait(after);
    },

    async fill(locator, value, text, { after = 900, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await qa.point(locator);
      await locator.fill(value);
      await wait(after);
    },

    async select(locator, value, text, { after = 900, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await qa.point(locator);
      await locator.selectOption(value);
      await wait(after);
    },

    async press(key, text, { after = 900, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await page.keyboard.press(key);
      await wait(after);
    },

    /**
     * Drags with real mouse events, moving the visible cursor along the path. Works for resize
     * handles, sliders, and HTML5 drag-and-drop, where locator.dragTo often doesn't fire.
     * `target` is a locator or an offset { dx, dy } from the start point. `from` and `to` are points
     * inside the source and target boxes (default: their centers).
     */
    async drag(locator, target, text, { from, to, steps = 20, after = 1000, say } = {}) {
      if (text || say) await qa.step(text, { say });
      const box = await qa.point(locator);
      const start = {
        x: box.x + (from ? from.x : box.width / 2),
        y: box.y + (from ? from.y : box.height / 2),
      };
      let end;
      if (typeof target.boundingBox === 'function') {
        const t = await rectOf(target);
        end = { x: t.x + (to ? to.x : t.width / 2), y: t.y + (to ? to.y : t.height / 2) };
      } else {
        end = { x: start.x + (target.dx || 0), y: start.y + (target.dy || 0) };
      }
      await page.mouse.move(start.x, start.y);
      await page.mouse.down();
      // A small first move lets drag-and-drop libraries recognise the gesture as a drag.
      await page.mouse.move(start.x + 3, start.y + 3, { steps: 3 });
      for (let i = 1; i <= steps; i++) {
        const x = start.x + ((end.x - start.x) * i) / steps;
        const y = start.y + ((end.y - start.y) * i) / steps;
        await page.mouse.move(x, y);
        await overlay('moveCursor', x, y);
        await page.waitForTimeout(25);
      }
      await page.waitForTimeout(200);
      await page.mouse.up();
      await wait(after);
    },

    /** Neutral blue box around an element. hold = 0 keeps it until clearCallouts(). */
    async callout(locator, label, { color = INFO, hold = 1800, say } = {}) {
      const box = await rectOf(locator);
      await overlay('highlight', box, { color, label });
      const spokenMs = await qa.say(say);
      if (hold > 0) {
        await waitRest(hold, spokenMs);
        await overlay('clearHighlights');
      }
    },

    async clearCallouts() {
      await overlay('clearHighlights');
    },

    /**
     * Records the outcome of the current scenario, or one check within it: shows it in the
     * caption, boxes the evidence in green/red/amber/grey, and saves a still for triage.
     * `observed` is what was actually seen, the same sentence the QA comment would carry, e.g.
     * 'Inline error: "A workspace with this name already exists in this sandbox."'.
     * The box is cleared after `hold`; pass keep: true to leave it up until the next clear.
     */
    async result(status, observed, { locator, label, hold = 2800, keep = false, say } = {}) {
      const s = STATUS[status];
      if (!s) throw new Error(`result status must be one of ${Object.keys(STATUS).join(', ')}`);
      if (!current) throw new Error('Call scenario() before result()');
      // Hide the cursor so it doesn't sit on top of the evidence (often the button just clicked).
      await overlay('hideCursor');
      if (locator) {
        const box = await rectOf(locator);
        await overlay('highlight', box, { color: s.color, label: `${s.icon} ${label || s.word}` });
      }
      await setCaption({ step: '', result: { text: `${s.icon} ${s.word}: ${observed}`, color: s.color } });
      await page.waitForTimeout(250);
      const n = String(current.n).padStart(2, '0');
      const suffix = current.results.length ? String.fromCharCode(97 + current.results.length) : '';
      const still = path.join(stillsDir, `${n}${suffix}-${status}-${slugify(current.title)}.png`);
      await saveStill(still);
      current.results.push({ status, observed, atMs: now(), still: path.basename(still) });
      if (current.status === null || RANK[status] > RANK[current.status]) current.status = status;
      await waitRest(hold, await qa.say(say));
      // Clear the box after its hold: if the page changes before the next check, a box left at
      // its old coordinates would frame whatever moves there. The still is already saved.
      if (!keep) await overlay('clearHighlights');
    },

    /** A scenario that wasn't recorded: a short caption entry saying why. */
    async skipped(n, title, reason, { hold = 2600 } = {}) {
      await qa.scenario(n, title, { hold: 400 });
      await qa.result('skipped', reason, { hold });
    },

    /** Removes every network mock, e.g. between scenarios. */
    async resetMocks() {
      await page.unrouteAll({ behavior: 'ignoreErrors' });
    },

    /**
     * Full-screen closing card. Built from chapters unless `lines` is given. A list too long for
     * one screen is split across slides ("Summary (1 of 2)"), each held long enough to read.
     */
    async summary({ title = 'Summary', lines, notes = [], hold = 6000 } = {}) {
      closeChapter();
      const counts = { pass: 0, fail: 0, env: 0, skipped: 0 };
      for (const c of chapters) if (c.status) counts[c.status]++;
      const tally = Object.entries(counts)
        .filter(([, v]) => v)
        .map(([k, v]) => `${v} ${STATUS[k].word.toLowerCase()}`)
        .join(' · ');
      const body =
        lines ||
        chapters.map((c) => `${c.status ? STATUS[c.status].icon : '?'}  ${c.n}. ${c.title}${c.mocked ? ' (mocked)' : ''}`);
      const noteLines = notes.map((n) => `•  ${n}`);
      const all = [...body, ...noteLines];
      const kicker = tally || 'Summary';
      // Page by measuring what fits (titles can wrap), with a worst-case "(99 of 99)" suffix.
      const pages = [];
      for (let start = 0; start < all.length; ) {
        const fit = await renderCard({ kicker, title: `${title} (99 of 99)`, lines: all.slice(start), bullets: false });
        let end = Math.min(all.length, start + Math.max(1, fit));
        // Keep the notes together: break before them rather than through them, when they fit.
        if (end > body.length && end < all.length && body.length > start && fit >= noteLines.length) end = body.length;
        pages.push(all.slice(start, end));
        start = end;
      }
      if (!pages.length) pages.push([]);
      for (const [i, slide] of pages.entries()) {
        const pageTitle = pages.length > 1 ? `${title} (${i + 1} of ${pages.length})` : title;
        // About 0.4 s a line, so a full slide stays up long enough to read.
        const pageHold = pages.length > 1 ? Math.max(hold, 1500 + 400 * slide.length) : hold;
        await card({ kicker, title: pageTitle, lines: slide, bullets: false, hold: pageHold });
      }
    },

    /** Closes the browser without saving a video, e.g. when an assertion failed mid-run. */
    async discard() {
      await browser.close().catch(() => {});
      await fs.rm(tmp, { recursive: true, force: true });
    },

    /**
     * Closes the browser, stacks the app and caption videos into one MP4 (with the spoken lines as
     * its audio track, when narrated), and writes <name>.chapters.json. Prints each chapter's start
     * time and each spoken line's. Returns { video, chapters, stillsDir, narrated, narration, unspoken },
     * where unspoken lists the lines the speech engine failed on.
     */
    async finish({ hold = 1200, crf = 28 } = {}) {
      closeChapter();
      await wait(hold);
      const appVideo = page.video();
      const captionVideo = caption.video();
      await context.close();
      await captionContext.close();
      const appWebm = await appVideo.path();
      const captionWebm = await captionVideo.path();
      await browser.close();

      const dest = path.join(outDir, `${name}.mp4`);
      // Inputs 0 and 1 are the app and caption videos; each spoken clip follows, placed at the time
      // it was spoken (measured from the app video's start, like the chapter times).
      let filter =
        `[0:v]setpts=PTS-STARTPTS[a];[1:v]setpts=PTS-STARTPTS,scale=${viewport.width}:${CAPTION_HEIGHT}[c];` +
        `[a][c]vstack=inputs=2:shortest=1,scale=trunc(iw/2)*2:trunc(ih/2)*2[v]`;
      let audio = ['-an'];
      if (clips.length) {
        const delayed = clips.map((c, i) => `[${i + 2}:a]adelay=${c.offsetMs}:all=1[s${i}]`);
        const mix =
          clips.length === 1
            ? delayed[0].replace('[s0]', '[aout]')
            : `${delayed.join(';')};${clips.map((_, i) => `[s${i}]`).join('')}amix=inputs=${clips.length}:normalize=0[aout]`;
        filter += `;${mix}`;
        audio = ['-map', '[aout]', '-c:a', 'aac', '-b:a', '96k'];
      }
      await run('ffmpeg', [
        '-v', 'error', '-y',
        '-i', appWebm,
        '-ss', (captionLead / 1000).toFixed(3), '-i', captionWebm,
        ...clips.flatMap((c) => ['-i', c.file]),
        '-filter_complex', filter,
        '-map', '[v]', '-c:v', 'libx264', '-preset', 'slow', '-crf', String(crf), '-pix_fmt', 'yuv420p',
        ...audio,
        '-movflags', '+faststart', dest,
      ]);
      await fs.rm(tmp, { recursive: true, force: true });

      const out = chapters.map((c) => ({
        n: c.n,
        title: c.title,
        mocked: c.mocked,
        status: c.status,
        start: clock(c.startMs),
        startMs: c.startMs,
        endMs: c.endMs,
        results: c.results,
      }));
      await fs.writeFile(path.join(outDir, `${name}.chapters.json`), JSON.stringify(out, null, 2));
      const { size } = await fs.stat(dest);
      console.log(`video ${dest} (${(size / 1024 / 1024).toFixed(1)} MB)`);
      for (const c of out) console.log(`${c.start}  ${c.n}. ${c.title}  [${c.status ?? 'no result'}]`);
      const narration = clips.map((c) => ({ atMs: c.offsetMs, text: c.text }));
      if (narrate) {
        console.log(engine ? `narration (${engine.name}):` : 'narration: none (no speech engine)');
        for (const l of narration) console.log(`  ${(l.atMs / 1000).toFixed(1)}s  ${l.text}`);
        if (unspoken.length) console.log(`narration: ${unspoken.length} line(s) couldn't be spoken:`);
        for (const l of unspoken) console.log(`  ${(l.atMs / 1000).toFixed(1)}s  ${l.text}`);
      }
      return { video: dest, chapters: out, stillsDir, narrated: clips.length > 0, narration, unspoken };
    },
  };

  return qa;
}
