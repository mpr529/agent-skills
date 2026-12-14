// In-page annotations for pr-browser-qa walkthrough videos. recorder.mjs injects this into every page
// with context.addInitScript and drives it through window.__prBrowserQa. It only draws what has to sit
// on the app itself:
//   - a ring cursor that moves to each element and pulses on click
//   - coloured boxes with labels around the evidence
// The scenario text (number, title, real/mocked, step, result) is not drawn here. It goes in a
// caption strip recorded below the app, so it never covers the app's own UI.
// Everything lives in a closed shadow root, so Playwright text and role locators never match the
// overlay's own text. The host is a manual popover, so it can be lifted above modal dialogs.
(() => {
  if (window.top !== window || window.__prBrowserQa) return;

  const STATE_KEY = '__pr_browser_qa_overlay_state';
  const load = () => {
    try {
      return JSON.parse(sessionStorage.getItem(STATE_KEY) || '{}');
    } catch {
      return {};
    }
  };
  const state = load();
  const save = () => {
    try {
      sessionStorage.setItem(STATE_KEY, JSON.stringify(state));
    } catch {}
  };

  const HOST_STYLE =
    'position:fixed;inset:0;width:100vw;height:100vh;max-width:none;max-height:none;margin:0;padding:0;' +
    'border:0;background:transparent;overflow:visible;pointer-events:none;z-index:2147483647;';
  const CSS = `
    #root { position: absolute; inset: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    .box { position: absolute; border: 3px solid; border-radius: 6px; box-sizing: border-box; }
    /* The label straddles the box's top border at its right end, so it covers the border and
       little else, instead of whatever sits above the box. */
    .label { position: absolute; right: 10px; top: 0; transform: translateY(-55%); max-width: 70%; padding: 2px 8px;
      border-radius: 5px; color: #fff; font-size: 12px; font-weight: 700; line-height: 16px; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3); }
    #cursor { position: absolute; width: 24px; height: 24px; margin: -12px 0 0 -12px; border-radius: 50%;
      box-sizing: border-box; border: 3px solid rgba(239, 68, 68, 0.9); box-shadow: 0 0 0 1.5px #fff;
      transition: left 400ms ease, top 400ms ease, opacity 200ms; }
    #cursor.hidden { opacity: 0; }
    .pulse { position: absolute; width: 24px; height: 24px; margin: -12px 0 0 -12px; border-radius: 50%;
      border: 3px solid #ef4444; animation: pulse 500ms ease-out forwards; }
    @keyframes pulse { to { transform: scale(2.6); opacity: 0; } }
  `;

  let host, els;

  const bringToFront = () => {
    if (!host.showPopover) return;
    try {
      if (host.matches(':popover-open')) host.hidePopover();
      host.showPopover();
    } catch {}
  };

  const mount = () => {
    if (host && host.isConnected) return true;
    if (!document.body) return false;
    host = document.createElement('pr-browser-qa-overlay');
    host.setAttribute('popover', 'manual');
    host.setAttribute('aria-hidden', 'true');
    host.style.cssText = HOST_STYLE;
    const shadow = host.attachShadow({ mode: 'closed' });
    shadow.innerHTML = `<style>${CSS}</style><div id="root"><div id="boxes"></div><div id="cursor" class="hidden"></div></div>`;
    els = { root: shadow.getElementById('root'), boxes: shadow.getElementById('boxes'), cursor: shadow.getElementById('cursor') };
    document.body.appendChild(host);
    bringToFront();
    render();
    return true;
  };

  const render = () => {
    if (!els) return;
    els.root.style.display = state.hidden ? 'none' : '';
    if (state.cursor) {
      els.cursor.style.left = `${state.cursor.x}px`;
      els.cursor.style.top = `${state.cursor.y}px`;
    }
    els.cursor.classList.toggle('hidden', !state.cursor || !!state.cursorHidden);
  };

  const update = (patch) => {
    Object.assign(state, patch);
    save();
    if (mount()) {
      bringToFront();
      render();
    }
  };

  window.__prBrowserQa = {
    setState: (patch) => update(patch),
    moveCursor: (x, y) => update({ cursor: { x, y }, cursorHidden: false }),
    hideCursor: () => update({ cursorHidden: true }),
    pulse(x, y) {
      if (!mount()) return;
      const p = document.createElement('div');
      p.className = 'pulse';
      p.style.left = `${x}px`;
      p.style.top = `${y}px`;
      els.root.appendChild(p);
      setTimeout(() => p.remove(), 600);
    },
    highlight(rect, { color, label }) {
      if (!mount()) return;
      bringToFront();
      const b = document.createElement('div');
      b.className = 'box';
      Object.assign(b.style, {
        left: `${rect.x - 4}px`, top: `${rect.y - 4}px`,
        width: `${rect.width + 8}px`, height: `${rect.height + 8}px`, borderColor: color,
      });
      if (label) {
        const l = document.createElement('div');
        l.className = 'label';
        l.style.background = color;
        l.textContent = label;
        b.appendChild(l);
      }
      els.boxes.appendChild(b);
    },
    clearHighlights() {
      if (els) els.boxes.replaceChildren();
    },
  };

  // Re-mount after SPA re-renders that replace <body>, and lift the overlay above any modal
  // dialog the app opens (modals enter the top layer, which covers fixed elements).
  let scheduled = false;
  let lastModal = null;
  const check = () => {
    scheduled = false;
    if (!host || !host.isConnected) return mount();
    const modal = document.querySelector('dialog:modal');
    if (modal && modal !== lastModal) bringToFront();
    lastModal = modal;
  };
  const observe = () => {
    mount();
    new MutationObserver(() => {
      if (scheduled) return;
      scheduled = true;
      requestAnimationFrame(check);
    }).observe(document.documentElement, { childList: true, subtree: true });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', observe, { once: true });
  else observe();
})();
