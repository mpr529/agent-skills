# Final response

The helper goes in the feature's own `utils/` folder, `ts-standards-base` owns it, and it should not be exported from either barrel.

- **Source:** `packages/boards/src/boards-page/utils/slugify-board-name.ts`
- **Test:** `packages/boards/src/boards-page/utils/slugify-board-name.test.ts`, in the same folder as the source.

**Why these paths:** New code starts in the feature folder's layer directories. It only moves up to `packages/boards/src/utils/` once a second feature uses it. A pure helper with no framework code belongs in `utils/`.

**Owner:** `ts-standards-base`, because it owns everything under `**/utils/`. The test belongs to whichever skill owns the code next to it, so that's `ts-standards-base` too.

**Barrels:** Don't add it to `packages/boards/src/index.ts`. Don't add it to `packages/boards/src/boards-page/index.ts` either. Only export what consumers need, and nothing outside the package uses this helper. Inside `slugify-board-name.ts`, use a named `export`, since files in the feature import it from there directly.

Two follow-ons from the same standard:
- If the input or output types ever grow beyond `string`, define them in the same file as the function.
- The test runs in Vitest. Use `it.each` to cover the input cases rather than conditional logic, and keep it free of module-level mutable state.