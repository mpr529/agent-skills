# Final response

I rewrote `hotkeys.ts`, added the missing `HotkeyUi` export to the barrel, and added a test file beside it. Nothing was typechecked, linted or run, because the eval copy has no package to run them in.

**`packages/shell/src/hotkeys/hotkeys.ts`**
```ts
export interface HotkeyUi {
  description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

/** Returns the key for display, with each `+`-separated part uppercased: `"ctrl+k"` becomes `"CTRL+K"`. */
export function formatHotkey(hotkey: Hotkey): string {
  return hotkey.key
    .split("+")
    .map((part) => part.toUpperCase())
    .join("+");
}
```

**`packages/shell/src/hotkeys/index.ts`**
```ts
export { formatHotkey } from "./hotkeys";
export type { Hotkey, HotkeyUi } from "./hotkeys";
```

**`packages/shell/src/hotkeys/hotkeys.test.ts`** (new)
```ts
import { describe, expect, it } from "vitest";

import { formatHotkey } from "./hotkeys";

describe("formatHotkey", () => {
  it.each([
    { key: "k", expected: "K" },
    { key: "ctrl+k", expected: "CTRL+K" },
    { key: "Ctrl+Shift+p", expected: "CTRL+SHIFT+P" },
  ])("formats $key as $expected", ({ key, expected }) => {
    expect(formatHotkey({ key, ui: null })).toBe(expected);
  });
});
```

## Findings

1. **`HotkeyUi` wasn't exported but appears in the public `Hotkey` type.** Consumers would have to write `Hotkey["ui"]` to name it. It is now exported from the file and the barrel. Fix it now: if consumers start relying on the workaround, removing it later breaks them.
2. **Section banner:** I deleted `// ---- types ----`.
3. **Narration comment:** I deleted `// uppercase the key`, since the next line already says it.
4. **JSDoc rewritten.** The old block had these problems:
   - It opened with a `formatHotkey - …` name-and-description line.
   - It described the implementation ("Uses toUpperCase and joins with '+'").
   - It named callers ("Used by the HotkeyMenu and the help dialog"), which go stale.
   - It had a negative statement ("Does not validate the key") that nobody would assume the opposite of.
   - Its `@param` and `@returns` tags just repeated the types.

   The new one-line JSDoc says what the output looks like, which the name alone doesn't tell you.
5. **Console logging:** I removed `console.log("formatting", …)`. This code runs after `configureLogger()`, so console output isn't allowed. The log was also just noise, so I didn't replace it with a `@workiva/logging` call.
6. **Tests:** `formatHotkey` was edited, so it needs a test file beside it. I added it as a matrix test with `it.each`.
7. **Naming:** I renamed the callback parameter `k` to `part`.

## Check before merging

- If `vitest.config` in `packages/shell` sets `globals: true`, delete the `vitest` import line from the test.
- Run `pnpm typecheck && pnpm lint && pnpm test && pnpm depcheck && pnpm format`, first in `packages/shell` and then from the repo root.

The files are in `evals/files/` in the working directory:
- `hotkeys.ts` (rewritten)
- `index.ts` (the barrel, new)
- `hotkeys.test.ts` (new)