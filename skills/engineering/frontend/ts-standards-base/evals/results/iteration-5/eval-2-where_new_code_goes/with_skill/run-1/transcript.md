# Final response

Put it in the boards-page feature's `utils/` folder, with the test file next to it. `ts-standards-base` owns it, and it should not go in the package barrel.

| What | Path |
| --- | --- |
| Source | `packages/boards/src/boards-page/utils/slugify-board-name.ts` |
| Test | `packages/boards/src/boards-page/utils/slugify-board-name.test.ts` |
| Owning skill | `ts-standards-base`, which owns pure, framework-free helpers in `**/utils/`. Base's rule is that a test file belongs to whichever skill owns the code beside it, so the test falls under base too. |

**Why the feature folder:** new code starts in the feature's layer folders. It moves up to `packages/boards/src/utils/` only once a second feature uses it, and today only boards-page does.

**Exports:**
- Put `export` on the function in `slugify-board-name.ts`, because the feature's code that calls it and the test both import it.
- Don't re-export it from `packages/boards/src/index.ts`. That barrel is the package's public API, and consumers outside the package don't need this helper.
- Also leave it out of the feature barrel `packages/boards/src/boards-page/index.ts`. Files inside the feature should import it directly from `./utils/slugify-board-name`.

**Writing it:**
- Its signature is only `string → string`, so no types need moving.
- Skip JSDoc unless the slug rules would surprise someone, for example how it handles empty input or Unicode.
- Write the test in Vitest. Use `it.each` for the input/output cases instead of conditional logic, and add no skipped tests.