---
name: wk-fe-migrate-vite7-to-vite8
description: >-
  Migrate a project from Vite 7 to Vite 8. Covers dependency updates,
  removing @vitejs/plugin-react in favor of native JSX support, replacing
  babel-plugin-formatjs with @formatjs/vite-plugin, updating vitest configs,
  and tsdown config changes. Use when upgrading Vite to v8, migrating to
  Vite 8, or removing @vitejs/plugin-react.
metadata:
  author: Matthew Nitschke
  domain: frontend
  version: "1.1"
---

# Migrate to Vite 8

## Overview

Vite 8 includes built-in JSX/React transformation support, eliminating the need for `@vitejs/plugin-react` in most cases. The main migration tasks are updating dependencies, replacing the React plugin with native support, and switching to the dedicated `@formatjs/unplugin` for internationalization.

## Migration Steps

### 1. Update core dependencies in each package.json

Bump versions in every `package.json` that references them:

| Package | Old | New |
|---------|-----|-----|
| `vite` | `^7.x` | `^8.0.0` |
| `vitest` | `^4.0.x` | `^4.1.0` |
| `@vitejs/plugin-react` | `^5.x.x` | `^6.0.1` |
| `@vitest/coverage-v8` | `^4.0.x` | `^4.1.0` |
| `@vitest/eslint-plugin` | `^1.6.9` | `^1.6.11` |

### 2. Remove `babel-plugin-formatjs`

`babel-plugin-formatjs` is no longer needed due to relying on `@formatjs/unplugin` directly

```json
// REMOVE these:
"babel-plugin-formatjs": "^11.2.4",
```

### 3. Add `@formatjs/unplugin`

The formatjs babel integration previously ran through `@vitejs/plugin-react`'s babel config. Replace it with the dedicated Vite plugin:

```bash
pnpm add -D @formatjs/unplugin
```

### 4. Update vite/vitest config files

**Before (Vite 7):**

```typescript
import react from "@vitejs/plugin-react";
import { idGenerator } from "@workiva/w_intl_ts";

export default defineConfig({
  plugins: [
    react({
      babel: {
        plugins: [["formatjs", { ast: true, overrideIdFn: idGenerator }]],
      },
    }),
  ],
});
```

**After (Vite 8):**

```typescript
import react from "@vitejs/plugin-react";
import formatjs from "@formatjs/unplugin/vite";
import { idGenerator } from "@workiva/w_intl_ts";

export default defineConfig({
  plugins: [
    react(),
    formatjs({ ast: true, overrideIdFn: idGenerator }),
  ],
});
```

Apply this transformation in all `vite.config.ts`, `vitest.config.ts`, `tsdown.config.ts` files.

Note, some consumers may have a custom `noteIdContext` call that looks like the following

```ts
overrideIdFn: (...args)=> {
  noteIdContext("pkg_name");
  return idGenerator(...args);
}
```

this is unnecessary and can be fully replaced in favor of the "after Vite 8" code example above

### 6. Clean up knip config

If `knip.jsonc` has `ignoreDependencies` entries for `babel-plugin-formatjs` or `formatjs`, remove them since those packages are no longer used.

### 7. Install and verify

```bash
pnpm install
pnpm build
pnpm test
```

## Checklist

- [ ] `vite` bumped to `^8.0.0` in all package.json files
- [ ] `vitest` and `@vitest/coverage-v8` bumped to `^4.1.0`
- [ ] `@vitejs/plugin-react` removed from all package.json files
- [ ] `babel-plugin-formatjs` removed from all package.json files
- [ ] `@formatjs/unplugin` added wherever formatjs was used
- [ ] All `vite.config.ts` / `vitest.config.ts` updated to use `@formatjs/unplugin` directly
- [ ] `tsdown.config.ts` updated `fromVite: true` to `fromVite: "vitest"` if applicable
- [ ] `knip.jsonc` cleaned up (removed `babel-plugin-formatjs`/`formatjs` ignores)
- [ ] `pnpm install` succeeds
- [ ] Build and tests pass
