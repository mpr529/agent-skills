// Injected into every page via context.addInitScript. Exposes window.__qa for the recorder.
(() => {
  if (window.top !== window || window.__qa) return;

  const STATE_KEY = '__qa_overlay_state';
  const loadState = () => {
    try {
      return JSON.parse(sessionStorage.getItem(STATE_KEY) || '{}');
    } catch {
      return {};
    }
  };
  const saveState = () => {
    try {
      sessionStorage.setItem(STATE_KEY, JSON.stringify(state));
    } catch {}
  };
  const state = loadState();

  // The host lives in the page; everything else is in a closed shadow root so Playwright
  // text/role locators never match the overlay's own text.
  const HOST_STYLE = 'position:fixed;inset:0;width:100vw;height:100vh;margin:0;padding:0;border:0;' +
    'background:transparent;overflow:visible;pointer-events:none;z-index:2147483647;';
  const CSS = `
    #__qa-root { position: absolute; inset: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    #__qa-panel { position: absolute; right: 20px; bottom: 20px; max-width: 480px; padding: 12px 16px;
      border-radius: 10px; background: rgba(17, 24, 39, 0.9); color: #fff;
      box-shadow: 0 6px 24px rgba(0, 0, 0, 0.35); transition: opacity 150ms; }
    #__qa-panel.__qa-empty { opacity: 0; }
    #__qa-goal { font-size: 19px; font-weight: 650; line-height: 1.3; }
    #__qa-step { margin-top: 4px; font-size: 16px; line-height: 1.35; color: #d1d5db; }
    #__qa-step:not(:empty)::before { content: "\\25B8  "; color: #60a5fa; }
    .__qa-box { position: absolute; border: 3px solid; border-radius: 6px; box-sizing: border-box; }
    .__qa-label { position: absolute; left: -3px; bottom: calc(100% + 6px); white-space: nowrap;
      padding: 4px 8px; border-radius: 6px; color: #fff; font-size: 14px; font-weight: 600; }
    .__qa-box.__qa-below .__qa-label { bottom: auto; top: calc(100% + 6px); }
    #__qa-cursor { position: absolute; width: 22px; height: 22px; margin: -11px 0 0 -11px;
      border-radius: 50%; background: rgba(239, 68, 68, 0.45); border: 2px solid #fff;
      box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.4); transition: left 450ms ease, top 450ms ease; }
    #__qa-cursor.__qa-hidden { display: none; }
    .__qa-pulse { position: absolute; width: 22px; height: 22px; margin: -11px 0 0 -11px;
      border-radius: 50%; border: 3px solid #ef4444; animation: __qa-pulse 500ms ease-out forwards; }
    @keyframes __qa-pulse { to { transform: scale(2.6); opacity: 0; } }
  `;

  let host, root, panel, goalEl, stepEl, boxes, cursor;

  // Re-showing a popover moves it to the top of the top layer, above modal dialogs.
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
    host = document.createElement('div');
    host.setAttribute('aria-hidden', 'true');
    host.style.cssText = HOST_STYLE;
    if ('popover' in HTMLElement.prototype) host.setAttribute('popover', 'manual');
    const shadow = host.attachShadow({ mode: 'closed' });
    shadow.innerHTML = `
      <style>${CSS}</style>
      <div id="__qa-root">
        <div id="__qa-boxes"></div>
        <div id="__qa-cursor" class="__qa-hidden"></div>
        <div id="__qa-panel" class="__qa-empty"><div id="__qa-goal"></div><div id="__qa-step"></div></div>
      </div>`;
    document.body.appendChild(host);
    root = shadow.querySelector('#__qa-root');
    panel = root.querySelector('#__qa-panel');
    goalEl = root.querySelector('#__qa-goal');
    stepEl = root.querySelector('#__qa-step');
    boxes = root.querySelector('#__qa-boxes');
    cursor = root.querySelector('#__qa-cursor');
    render();
    return true;
  };

  const render = () => {
    if (!mount()) return;
    goalEl.textContent = state.goal || '';
    stepEl.textContent = state.step || '';
    panel.classList.toggle('__qa-empty', !state.goal && !state.step);
    if (state.cursor) {
      cursor.classList.remove('__qa-hidden');
      cursor.style.left = `${state.cursor.x}px`;
      cursor.style.top = `${state.cursor.y}px`;
    }
    bringToFront();
  };

  window.__qa = {
    setGoal(text) {
      state.goal = text;
      state.step = '';
      saveState();
      render();
    },
    setStep(text) {
      state.step = text;
      saveState();
      render();
    },
    moveCursor(x, y) {
      state.cursor = { x, y };
      saveState();
      render();
    },
    pulse(x, y) {
      if (!mount()) return;
      const el = document.createElement('div');
      el.className = '__qa-pulse';
      el.style.left = `${x}px`;
      el.style.top = `${y}px`;
      root.appendChild(el);
      setTimeout(() => el.remove(), 600);
    },
    highlight(rect, { color = '#2563eb', label = '' } = {}) {
      if (!mount()) return;
      const pad = 4;
      const box = document.createElement('div');
      box.className = '__qa-box';
      box.style.cssText = `left:${rect.x - pad}px;top:${rect.y - pad}px;width:${rect.width + pad * 2}px;` +
        `height:${rect.height + pad * 2}px;border-color:${color};background:${color}1a;`;
      if (rect.y < 40) box.classList.add('__qa-below');
      if (label) {
        const tag = document.createElement('div');
        tag.className = '__qa-label';
        tag.style.background = color;
        tag.textContent = label;
        box.appendChild(tag);
      }
      boxes.appendChild(box);
      bringToFront();
    },
    clearHighlights() {
      if (boxes) boxes.replaceChildren();
    },
    clear() {
      state.goal = '';
      state.step = '';
      saveState();
      this.clearHighlights();
      render();
    },
  };

  if (!mount()) document.addEventListener('DOMContentLoaded', mount, { once: true });
})();
