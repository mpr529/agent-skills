# Vite 7 → 8 Migration

Source: https://v8.vite.dev/guide/migration.html
Workiva additions: see notes marked **[Workiva]** below.

## Overview

Vite 8 replaces esbuild and Rollup with **Rolldown** and **Oxc**. This is the biggest architectural change in Vite's history. Most projects will just work after updating config properties, but the shift from esbuild to Oxc for transforms, and Rollup to Rolldown for bundling, requires some config key renames.

## 1. Update core dependencies

Bump in every `package.json` that references them:

| Package | Old | New |
|---------|-----|-----|
| `vite` | `^7.x` | `^8.0.0` |
| `vitest` | `^4.0.x` | `^4.1.0` |
| `@vitejs/plugin-react` | `^5.x` | `^6.0.1` |
| `@vitest/coverage-v8` | `^4.0.x` | `^4.1.0` |
| `@vitest/eslint-plugin` | `^1.6.9` | `^1.6.11` |

## 2. Replace `optimizeDeps.esbuildOptions` with `optimizeDeps.rolldownOptions`

The dependency pre-bundler now uses Rolldown instead of esbuild.

```ts
// Before
optimizeDeps: {
  esbuildOptions: { define: { 'process.env.NODE_ENV': '"production"' } }
}

// After
optimizeDeps: {
  rolldownOptions: { transform: { define: { 'process.env.NODE_ENV': '"production"' } } }
}
```

Common option mappings:

| esbuild option | rolldown equivalent |
|----------------|---------------------|
| `minify` | `output.minify` |
| `define` | `transform.define` |
| `loader` | `moduleTypes` |
| `resolveExtensions` | `resolve.extensions` |
| `conditions` | `resolve.conditionNames` |

## 3. Replace `esbuild` transform config with `oxc`

JSX and TypeScript transformation now uses Oxc instead of esbuild.

```ts
// Before
esbuild: {
  jsx: 'automatic',
  jsxImportSource: 'my-lib',
}

// After
oxc: {
  jsx: { runtime: 'automatic', importSource: 'my-lib' },
}
```

## 4. Rename `build.rollupOptions` → `build.rolldownOptions`

```ts
// Before
build: {
  rollupOptions: { output: { manualChunks: ... } }
}

// After
build: {
  rolldownOptions: { output: { manualChunks: ... } }
}
```

Same rename applies to `worker.rollupOptions` → `worker.rolldownOptions`.

Note: `build.rollupOptions` still works with a deprecation warning; migrate proactively.

## 5. CSS minification: now Lightning CSS by default

Vite 8 uses Lightning CSS for CSS minification by default (replaces esbuild's CSS minifier). No config change needed for most projects — the output should be equivalent. If you see CSS differences, check your `build.cssMinify` config.

## 6. CJS interop consistency change

Default imports from CommonJS modules now resolve uniformly in dev and build. If your code does `import lib from 'some-cjs-package'` and it worked differently in dev vs prod before, behavior may change. Use `legacy.inconsistentCjsInterop: true` temporarily to restore the old behavior while you migrate.

## 7. Remove unsupported output formats

`format: 'system'` and `format: 'amd'` are no longer supported in `build.rolldownOptions.output.format`. If you use either, switch to `'esm'`, `'cjs'`, or `'iife'`.

## 8. [Workiva] Replace `babel-plugin-formatjs` with `@formatjs/unplugin`

The Babel formatjs integration previously ran through `@vitejs/plugin-react`'s babel config. In Vite 8 projects at Workiva, replace it with the dedicated Vite plugin.

Remove `babel-plugin-formatjs`:
```json
// Remove from package.json:
"babel-plugin-formatjs": "^11.x"
```

Add `@formatjs/unplugin`:
```bash
pnpm add -D @formatjs/unplugin
```

Update `vite.config.ts` / `vitest.config.ts`:
```ts
// Before
import react from "@vitejs/plugin-react";
import { idGenerator } from "@workiva/w_intl_ts";

plugins: [
  react({
    babel: {
      plugins: [["formatjs", { ast: true, overrideIdFn: idGenerator }]],
    },
  }),
]

// After
import react from "@vitejs/plugin-react";
import formatjs from "@formatjs/unplugin/vite";
import { idGenerator } from "@workiva/w_intl_ts";

plugins: [
  react(),
  formatjs({ ast: true, overrideIdFn: idGenerator }),
]
```

If the formatjs plugin's `overrideIdFn` is wrapped with a `noteIdContext` call specifically, remove that wrapper — just use `overrideIdFn: idGenerator`. Do not remove `noteIdContext` usage elsewhere (e.g. inside a TypeScript transformer or other plugin) without verifying it's safe.

## 9. [Workiva] `tsdown.config.ts` update

If any packages use `tsdown`, update `fromVite`:
```ts
// Before
fromVite: true

// After
fromVite: "vitest"
```

## 10. [Workiva] Clean up knip config

Remove `babel-plugin-formatjs` and `formatjs` from `ignoreDependencies` in `knip.jsonc` if present.

## 11. Install and verify

```bash
pnpm install
pnpm build
pnpm test
```

## Checklist

> **Note:** If any dependency is already at or above the target version, skip that bump — it's already satisfied.

- [ ] `vite` bumped to `^8.0.0` in all package.json files
- [ ] `vitest` and `@vitest/coverage-v8` bumped to `^4.1.0` (skip if already `^4.1.x` or higher)
- [ ] `@vitejs/plugin-react` bumped to `^6.0.1`
- [ ] `optimizeDeps.esbuildOptions` replaced with `optimizeDeps.rolldownOptions`
- [ ] `esbuild` transform config replaced with `oxc`
- [ ] `build.rollupOptions` renamed to `build.rolldownOptions`
- [ ] `worker.rollupOptions` renamed to `worker.rolldownOptions`
- [ ] `format: 'system'` or `format: 'amd'` replaced if used
- [ ] [Workiva] `babel-plugin-formatjs` removed
- [ ] [Workiva] `@formatjs/unplugin` added and wired up
- [ ] [Workiva] `tsdown.config.ts` updated if present
- [ ] [Workiva] `knip.jsonc` cleaned up
- [ ] Build and tests pass
