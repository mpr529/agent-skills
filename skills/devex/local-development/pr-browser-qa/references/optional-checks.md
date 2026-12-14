# Optional checks

The plan records which of these are on (`planning.md`). They add findings; they never replace a scenario's main check.

## Accessibility pass

For each scenario where it's on, once the state is set up and before the screenshot:

1. **Accessibility tree.** Take `browser_snapshot` (or `page.accessibility.snapshot()` in a script), and check the controls and regions the PR added or changed:
   - every interactive control has a role and an accessible name that matches its visible label;
   - a dialog has `role="dialog"` or `alertdialog`, an accessible name, and `aria-modal="true"` when modal;
   - inline errors are tied to their field (`aria-describedby` or `aria-errormessage`) or announced (`role="alert"` or a live region);
   - a disabled control that explains why (e.g. a tooltip) exposes that reason to assistive tech, not only on hover.
2. **Keyboard.** Tab to each new control and confirm it's reachable in a sensible order, with a visible focus ring. Enter or Space activates it. A dialog moves focus inside when it opens, keeps it there, closes on Escape, and returns focus to the control that opened it.
3. **axe-core, only if the worktree already has it** (`<worktree>/node_modules/axe-core/axe.min.js` exists). Inject it from that file, and never fetch it from the network:
   ```js
   async (page) => {
     await page.addScriptTag({ path: '<worktree>/node_modules/axe-core/axe.min.js' });
     return await page.evaluate(async () => {
       const r = await window.axe.run(document.querySelector('<changed region selector>') || document);
       return r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length }));
     });
   }
   ```
   Report only `serious` and `critical` violations inside the region the PR changed. Pre-existing violations elsewhere go under Environment notes at most.

Each problem is a finding with **Kind:** `a11y`:
- `major` when a control can't be reached or operated by keyboard, or has no accessible name;
- `minor` for everything else.

Set the scenario's `a11y` column to `ok` or `issues`.

## Viewport and colour-scheme matrix

For layout-heavy PRs, re-shoot the scenarios where layout matters in each variant.

- **Viewports:** the config's `checks.viewports`, or by default `desktop` 1440×900 and `narrow` 390×844. Use `browser_resize` (or `page.setViewportSize`).
- **Colour schemes:** the config's `checks.color_schemes`, or by default `light` and `dark`, but only if the app supports a dark theme. Use `page.emulateMedia({ colorScheme })` through `browser_run_code_unsafe`. If the app switches themes with its own setting instead, use that setting in the browser only, and restore it after.
- **Naming:** each variant is another lettered shot of the same scenario, with the variant in the slug, e.g. `pr57-03a-share-dialog-desktop-real.png`, `pr57-03b-share-dialog-narrow-real.png`, `pr57-03c-share-dialog-narrow-dark-real.png`. Group them under one sentence in the comment.
- **What to look for:** clipped or overlapping text, horizontal scroll, controls pushed off-screen, touch targets under about 24×24 px at narrow width, and text or icons that lose contrast in dark mode. Each problem is a finding with **Kind:** `layout`.
- **Restore** the original viewport and colour scheme when done, so the user's tab is back to normal.
