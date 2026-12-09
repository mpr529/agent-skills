# Final response

Put it inside the feature folder and don't export it from the barrel. The working directory is empty, so I couldn't check this against your repo's actual layout, and the paths below follow common practice.

- **Helper:** `packages/boards/src/boards-page/utils/slugify-board-name.ts`. If the feature has no `utils/` folder yet, `packages/boards/src/boards-page/slugify-board-name.ts` is fine too.
- **Test:** put it next to the helper as `packages/boards/src/boards-page/utils/slugify-board-name.test.ts`.
- **Barrel:** no. Leave it out of `packages/boards/src/index.ts`. Only the boards page uses it, so exporting it would turn an internal detail into public package API that you'd then have to maintain. Import it within the feature with a relative path, e.g. `./utils/slugify-board-name`. If another feature or package needs it later, move it to `packages/boards/src/utils/` and only then think about exporting it.
- **Which ts-standards skill owns it:** I can't tell you. I don't know your team's ts-standards skills, so you'll need to check that rulebook for the owner. It may also have rules on placement or JSDoc that differ from the general advice above.