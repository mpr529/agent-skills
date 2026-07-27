# Vite 4 → 5 Migration

Source: https://v5.vite.dev/guide/migration.html

## Prerequisites

Node.js 18 or 20+ is required. Node.js 14, 16, 17, and 19 are no longer supported.

## 1. Update core dependencies

Bump in every `package.json` that references them:

| Package | Old | New |
|---------|-----|-----|
| `vite` | `^4.x` | `^5.0.0` |
| `vitest` | `^1.x` | `^2.0.0` |
| `@vitejs/plugin-react` | `^4.x` | `^4.2.0` |
| `@vitest/coverage-v8` | `^1.x` | `^2.0.0` |

## 2. Migrate to ESM (if still using CJS config)

The CJS Node API is deprecated in Vite 5. If your `vite.config.js` uses `require()` or `module.exports`, migrate to ESM:

Option A: Add `"type": "module"` to `package.json` and use `import`/`export` syntax.

Option B: Rename the config file to `vite.config.mts` or `vite.config.mjs`.

## 3. `worker.plugins` must be a function

If you pass plugins to `worker.plugins`, wrap them in a function:

```ts
// Before
worker: { plugins: [somePlugin()] }

// After
worker: { plugins: () => [somePlugin()] }
```

## 4. Manifest file location changed

Build manifests (`build.manifest`, `build.ssrManifest`) are now written to `.vite/` inside `build.outDir` instead of the root of `build.outDir`. Update any scripts or CI steps that reference `dist/manifest.json` to `dist/.vite/manifest.json`.

## 5. Remove deprecated APIs

- Replace `import.meta.globEager(...)` with `import.meta.glob('...', { eager: true })`
- Replace CSS default imports (`import styles from './foo.css'`) with `import styles from './foo.css?inline'`

## 6. TypeScript: set `moduleResolution`

If you see TypeScript errors after the upgrade, add this to `tsconfig.json`:

```json
{
  "compilerOptions": {
    "moduleResolution": "bundler"
  }
}
```

## 7. Rollup 4 upgrade

Vite 5 uses Rollup 4. If you use `rollupOptions` with import assertions (`assertions` prop), rename to `attributes`. Acorn plugins are no longer supported.

## 8. Install and verify

```bash
pnpm install
pnpm build
pnpm test
```

## Checklist

- [ ] `engines.node` updated to `^18.0.0` in root `package.json` (optional — some teams do this in a separate PR; if updating, prefer `engines` over `.nvmrc`)
- [ ] CI pipeline Node.js version updated (if updating Node)
- [ ] `vite` bumped to `^5.0.0` in all package.json files
- [ ] `vitest` bumped to `^2.0.0` if used
- [ ] `worker.plugins` wrapped in a function if used
- [ ] Manifest path references updated from `dist/manifest.json` → `dist/.vite/manifest.json`
- [ ] `import.meta.globEager` replaced with `import.meta.glob(..., { eager: true })`
- [ ] CSS default imports replaced with `?inline` query
- [ ] `moduleResolution: 'bundler'` added to tsconfig.json if needed
- [ ] Build and tests pass
