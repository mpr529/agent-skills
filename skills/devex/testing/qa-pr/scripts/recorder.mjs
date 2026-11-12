// Playwright helper for recording annotated QA videos. See SKILL.md for usage.
import { chromium } from 'playwright';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const OVERLAY_PATH = fileURLToPath(new URL('./overlay.js', import.meta.url));
export const ARTIFACTS_DIR = '/opt/cursor/artifacts';

const PASS = '#16a34a';
const FAIL = '#dc2626';
const INFO = '#2563eb';

/**
 * Starts a recorded browser session.
 *
 * @param {object} opts
 * @param {string} opts.name File name (without extension) for the video in /opt/cursor/artifacts.
 * @param {string} [opts.baseURL]
 * @param {string|object} [opts.storageState] Logged-in state saved from a non-recorded context.
 * @param {{width:number,height:number}} [opts.viewport]
 * @param {number} [opts.pace] Multiplier for every built-in pause. 1 = default, 0.7 = snappier.
 * @param {string} [opts.outDir] Defaults to /opt/cursor/artifacts so the video can be linked.
 */
export async function startRecording({
  name,
  baseURL,
  storageState,
  viewport = { width: 1440, height: 900 },
  pace = 1,
  headless = true,
  outDir = ARTIFACTS_DIR,
}) {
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

  const wait = (ms) => page.waitForTimeout(Math.round(ms * pace));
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

    /** High-level goal (top line of the annotation). Usually one per check. */
    async goal(text) {
      await overlay('setGoal', text);
      await wait(1200);
    },

    /** Immediate action (second line), shown just before the action happens. */
    async step(text) {
      await overlay('setStep', text);
      await wait(600);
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

    async click(locator, text, { after = 1200 } = {}) {
      if (text) await qa.step(text);
      const box = await qa.point(locator);
      await overlay('pulse', box.x + box.width / 2, box.y + box.height / 2);
      await locator.click();
      await wait(after);
    },

    /** Types visibly. Use fill() for long text the viewer doesn't need to watch. */
    async type(locator, value, text, { delay = 40, after = 900 } = {}) {
      if (text) await qa.step(text);
      await qa.click(locator, null, { after: 200 });
      await locator.pressSequentially(value, { delay });
      await wait(after);
    },

    async fill(locator, value, text, { after = 900 } = {}) {
      if (text) await qa.step(text);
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
    async drag(locator, target, text, { from, to, steps = 20, after = 1000 } = {}) {
      if (text) await qa.step(text);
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

    async press(key, text, { after = 1000 } = {}) {
      if (text) await qa.step(text);
      await page.keyboard.press(key);
      await wait(after);
    },

    /** Draws a box around an element. hold=0 keeps it until clearCallouts(). */
    async callout(locator, label, { color = INFO, hold = 1800 } = {}) {
      const box = await rectOf(locator);
      await overlay('highlight', box, { color, label });
      if (hold > 0) {
        await wait(hold);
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

    /** Closes the browser and returns the saved video path in /opt/cursor/artifacts. */
    async finish({ hold = 1200 } = {}) {
      await wait(hold);
      const video = page.video();
      await context.close();
      await fs.mkdir(outDir, { recursive: true });
      const dest = path.join(outDir, `${name}.webm`);
      await video.saveAs(dest);
      await browser.close();
      return dest;
    },
  };

  return qa;
}
