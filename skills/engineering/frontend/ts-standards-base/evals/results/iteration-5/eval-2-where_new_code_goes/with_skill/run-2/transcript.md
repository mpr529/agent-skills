# Final response

Put it in the feature's own `utils/` folder. `ts-standards-base` owns it, and it should not be exported from either barrel.

- **Source:** `packages/boards/src/boards-page/utils/slugify-board-name.ts`
- **Test:** `packages/boards/src/boards-page/utils/slugify-board-name.test.ts`, next to the source file. The skill wants one test file per source file, written in Vitest. It says no conditional logic in tests, so use `it.each` for the input/slug cases.
- **Owning skill:** `ts-standards-base`. It owns `**/utils/`, which holds pure helpers with no framework code, and a test file belongs to the same skill as the code next to it.
- **Barrels:** don't export it from `packages/boards/src/index.ts` or `packages/boards/src/boards-page/index.ts`. The rule is to export only what consumers need, and files inside `boards-page/` can import it directly. Leave off `export` entirely until a second file needs it. Since it lives in its own file and boards-page code will import it, you'll need `export` in `slugify-board-name.ts` itself, just not in any barrel.
- **If another feature needs it later:** move it to `packages/boards/src/utils/slugify-board-name.ts` and move its test with it. Even then it only goes in the package barrel if code outside the package uses it.

It also doesn't need JSDoc, because the name and signature already say what it does. The working directory was empty, so all of this comes from the skill's rules, not from your actual repo.