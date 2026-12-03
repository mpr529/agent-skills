// Playwright helper for recording annotated QA videos. See SKILL.md for usage.
import { chromium } from 'playwright';
import { execFile, spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const OVERLAY_PATH = fileURLToPath(new URL('./overlay.js', import.meta.url));
export const ARTIFACTS_DIR = '/opt/cursor/artifacts';
const DEFAULT_PIPER_VOICE = fileURLToPath(new URL('./voices/en_US-lessac-medium.onnx', import.meta.url));
const DEFAULT_PIPER_PYTHON = fileURLToPath(new URL('./piper/bin/python', import.meta.url));

const PASS = '#16a34a';
const FAIL = '#dc2626';
const INFO = '#2563eb';

const run = promisify(execFile);

const commandExists = async (cmd, args) => {
  try {
    await run(cmd, args);
    return true;
  } catch {
    return false;
  }
};

/** Picks Piper if its voice is downloaded, else espeak-ng. Throws if neither is installed. */
async function findSpeechEngine() {
  const python = process.env.QA_PIPER_PYTHON || (existsSync(DEFAULT_PIPER_PYTHON) ? DEFAULT_PIPER_PYTHON : 'python3');
  const voice = process.env.QA_PIPER_VOICE || DEFAULT_PIPER_VOICE;
  if (existsSync(voice) && (await commandExists(python, ['-m', 'piper', '--help']))) {
    return { name: 'piper', python, voice };
  }
  if (await commandExists('espeak-ng', ['--version'])) return { name: 'espeak-ng' };
  throw new Error(
    `narrate: true needs Piper (with a voice at ${voice}) or espeak-ng. See "Voice-overs" in SKILL.md.`,
  );
}

function synthesize(engine, text, file) {
  const [cmd, args] =
    engine.name === 'piper'
      ? [engine.python, ['-m', 'piper', '-m', engine.voice, '-f', file]]
      : ['espeak-ng', ['-s', '165', '-w', file, '--stdin']];
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { stdio: ['pipe', 'ignore', 'pipe'] });
    let stderr = '';
    child.stderr.on('data', (d) => (stderr += d));
    child.on('error', reject);
    child.on('close', (code) =>
      code === 0 ? resolve() : reject(new Error(`${engine.name} exited with ${code}: ${stderr}`)),
    );
    child.stdin.end(text);
  });
}

async function durationMs(file) {
  const { stdout } = await run('ffprobe', [
    '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file,
  ]);
  return Math.round(parseFloat(stdout) * 1000);
}

/** Places each clip at its offset and muxes the result into the video as Opus audio. */
async function mixNarration(videoFile, clips, dest) {
  const inputs = clips.flatMap((c) => ['-i', c.file]);
  const delayed = clips.map((c, i) => `[${i + 1}:a]adelay=${c.offsetMs}:all=1[a${i}]`);
  const mix =
    clips.length === 1
      ? delayed[0].replace('[a0]', '[aout]')
      : `${delayed.join(';')};${clips.map((_, i) => `[a${i}]`).join('')}amix=inputs=${clips.length}:normalize=0[aout]`;
  await run('ffmpeg', [
    '-v', 'error', '-y', '-i', videoFile, ...inputs,
    '-filter_complex', mix,
    '-map', '0:v', '-map', '[aout]', '-c:v', 'copy', '-c:a', 'libopus', dest,
  ]);
}

/**
 * Starts a recorded browser session.
 *
 * @param {object} opts
 * @param {string} opts.name File name (without extension) for the video in /opt/cursor/artifacts.
 * @param {string} [opts.baseURL]
 * @param {string|object} [opts.storageState] Logged-in state saved from a non-recorded context.
 * @param {{width:number,height:number}} [opts.viewport]
 * @param {number} [opts.pace] Multiplier for every built-in pause. 1 = default, 0.7 = snappier.
 * @param {boolean} [opts.narrate] Speak every `say` line into the video's audio track. When false,
 *   `say` lines are skipped, so one flow can record both narrated and silent videos.
 * @param {string} [opts.outDir] Defaults to /opt/cursor/artifacts so the video can be linked.
 */
export async function startRecording({
  name,
  baseURL,
  storageState,
  viewport = { width: 1440, height: 900 },
  pace = 1,
  narrate = false,
  headless = true,
  outDir = ARTIFACTS_DIR,
}) {
  const engine = narrate ? await findSpeechEngine() : null;
  const clipDir = narrate ? await fs.mkdtemp(path.join(os.tmpdir(), 'qa-voice-')) : null;
  const clips = [];
  const browser = await chromium.launch({ headless });
  const videoDir = await fs.mkdtemp(path.join(os.tmpdir(), 'qa-video-'));
  const context = await browser.newContext({
    baseURL,
    storageState,
    viewport,
    ignoreHTTPSErrors: true,
    recordVideo: { dir: videoDir, size: viewport },
  });
  await context.addInitScript({ path: OVERLAY_PATH });
  const page = await context.newPage();
  // Playwright starts the video when the page opens, so clip offsets are measured from here.
  const t0 = Date.now();

  const wait = (ms) => page.waitForTimeout(Math.round(ms * pace));
  // Waits out whatever part of a helper's normal pause the narration didn't already fill.
  const waitRest = (ms, spokenMs) => page.waitForTimeout(Math.max(Math.round(ms * pace) - spokenMs, 0));
  const overlay = (fn, ...args) =>
    page.evaluate(({ fn, args }) => window.__qa && window.__qa[fn](...args), { fn, args }).catch(() => {});

  const rectOf = async (locator) => {
    await locator.scrollIntoViewIfNeeded();
    const box = await locator.boundingBox();
    if (!box) throw new Error(`Element is not visible: ${locator}`);
    return box;
  };

  const qa = {
    page,
    context,

    /**
     * Speaks one line into the video and returns how many ms it took, or 0 without `narrate`.
     * The next action waits until the line has finished, so lines never overlap or lag behind.
     */
    async say(text) {
      if (!engine || !text) return 0;
      // The clip is placed where this call started, so the video keeps showing the current
      // screen with the voice over it while the clip is being generated.
      const start = Date.now();
      const file = path.join(clipDir, `${clips.length}.wav`);
      await synthesize(engine, text, file);
      const spokenMs = (await durationMs(file)) + 250;
      clips.push({ file, offsetMs: start - t0, text });
      await page.waitForTimeout(Math.max(spokenMs - (Date.now() - start), 0));
      return Date.now() - start;
    },

    /** High-level goal (top line of the annotation). Usually one per check. */
    async goal(text, { say } = {}) {
      await overlay('setGoal', text);
      await waitRest(1200, await qa.say(say));
    },

    /** Immediate action (second line), shown just before the action happens. */
    async step(text, { say } = {}) {
      if (text) await overlay('setStep', text);
      await waitRest(600, await qa.say(say));
    },

    async pause(ms = 1500) {
      await wait(ms);
    },

    /** Moves the fake cursor to the element so the viewer knows where to look. */
    async point(locator) {
      const box = await rectOf(locator);
      await overlay('moveCursor', box.x + box.width / 2, box.y + box.height / 2);
      await wait(500);
      return box;
    },

    async click(locator, text, { after = 1200, say } = {}) {
      if (text || say) await qa.step(text, { say });
      const box = await qa.point(locator);
      await overlay('pulse', box.x + box.width / 2, box.y + box.height / 2);
      await locator.click();
      await wait(after);
    },

    /** Types visibly. Use fill() for long text the viewer doesn't need to watch. */
    async type(locator, value, text, { delay = 40, after = 900, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await qa.click(locator, null, { after: 200 });
      await locator.pressSequentially(value, { delay });
      await wait(after);
    },

    async fill(locator, value, text, { after = 900, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await qa.point(locator);
      await locator.fill(value);
      await wait(after);
    },

    /**
     * Drags with real mouse events, moving the visible cursor along the path. Works for resize
     * handles, sliders, and HTML5 drag-and-drop (where locator.dragTo often doesn't fire).
     * target is a locator or an offset { dx, dy } from the start point. from/to are points inside
     * the source/target boxes (default: their centers).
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

    async press(key, text, { after = 1000, say } = {}) {
      if (text || say) await qa.step(text, { say });
      await page.keyboard.press(key);
      await wait(after);
    },

    /** Draws a box around an element. hold=0 keeps it until clearCallouts(). */
    async callout(locator, label, { color = INFO, hold = 1800, say } = {}) {
      const box = await rectOf(locator);
      await overlay('highlight', box, { color, label });
      const spokenMs = await qa.say(say);
      if (hold > 0) {
        await waitRest(hold, spokenMs);
        await overlay('clearHighlights');
      }
    },

    async pass(locator, label, opts = {}) {
      await qa.callout(locator, `\u2713 ${label}`, { color: PASS, ...opts });
    },

    async fail(locator, label, opts = {}) {
      await qa.callout(locator, `\u2717 ${label}`, { color: FAIL, hold: 3000, ...opts });
    },

    async clearCallouts() {
      await overlay('clearHighlights');
    },

    /**
     * Closes the browser and returns the saved video path in /opt/cursor/artifacts. With
     * `narrate`, the video includes the spoken lines, and each line's start time is printed.
     */
    async finish({ hold = 1200 } = {}) {
      await wait(hold);
      const video = page.video();
      await context.close();
      await fs.mkdir(outDir, { recursive: true });
      const dest = path.join(outDir, `${name}.webm`);
      if (!clips.length) {
        await video.saveAs(dest);
        await browser.close();
        return dest;
      }
      const silent = path.join(clipDir, 'silent.webm');
      await video.saveAs(silent);
      await browser.close();
      await mixNarration(silent, clips, dest);
      for (const { offsetMs, text } of clips) console.log(`narration ${(offsetMs / 1000).toFixed(1)}s: ${text}`);
      return dest;
    },
  };

  return qa;
}
