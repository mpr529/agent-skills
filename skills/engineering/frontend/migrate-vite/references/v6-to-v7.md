# Vite 6 → 7 Migration

Source: https://v7.vite.dev/guide/migration.html

## Prerequisites

Node.js 20.19+ or 22.12+ is required. Node.js 18 is no longer supported.

Update the `engines` field in the root `package.json` (required per [ADR 12](https://frontend.workiva.dev/topics/typescript/adrs/12.nodejs-version-requirements)):

```json
{
  "engines": {
    "node": "^20.19.0"
  }
}
```

Also update the Node.js version in your CI pipeline (GitHub Actions, etc.).

**Node.js update cadence:** Some teams prefer to update the Node version in a separate PR rather than bundling it with a Vite upgrade. That's fine — skip this section if the Node requirement is already met or if you'd rather track it separately. If you do update it here, follow the current ADR guidance: set `engines.node` in `package.json` (not `.nvmrc`). ADR 13 is under revision toward `engines` + `packageManager` as the primary approach — if the project has a `.nvmrc`, consider removing it in favor of the `engines` field, which is where the golden path is heading.

## 1. Update core dependencies

Bump in every `package.json` that references them:

| Package | Old | New |
|---------|-----|-----|
| `vite` | `^6.x` | `^7.0.0` |
| `vitest` | `^3.x` | `^4.0.0` |
| `@vitejs/plugin-react` | `^4.x` | `^5.0.0` |
| `@vitest/coverage-v8` | `^3.x` | `^4.0.0` |

## 2. Remove Sass legacy API config

Vite 7 drops the Sass legacy API entirely. Remove any `api: 'legacy'` option that may have been added during the v6 migration:

```ts
// Remove this:
css: {
  preprocessorOptions: {
    scss: { api: 'legacy' },
    sass: { api: 'legacy' },
  },
}
```

If your Sass code uses legacy syntax that doesn't work with the modern API, migrate it now (or upgrade to `sass` 1.57+).

## 3. Browser target changes

The default `build.target` minimum versions have been raised:

| Browser | v6 min | v7 min |
|---------|--------|--------|
| Chrome | 87 | 107 |
| Edge | 88 | 107 |
| Firefox | 78 | 104 |
| Safari | 14.0 | 16.0 |

If you explicitly set `build.target` to `'modules'`, replace it with `'baseline-widely-available'` — the `'modules'` target alias was removed.

## 4. Remove `splitVendorChunkPlugin`

If your config imports or uses `splitVendorChunkPlugin` from `vite`, remove it. Use `build.rollupOptions.output.manualChunks` directly:

```ts
// Before
import { splitVendorChunkPlugin } from 'vite'
plugins: [splitVendorChunkPlugin()]

// After
build: {
  rollupOptions: {
    output: {
      manualChunks: { vendor: ['react', 'react-dom'] },
    },
  },
}
```

## 5. Update `transformIndexHtml` hook syntax (plugin authors only)

If you maintain a Vite plugin that uses the `transformIndexHtml` hook, update the option names:

```ts
// Before
transformIndexHtml: {
  enforce: 'pre',
  transform(html) { ... }
}

// After
transformIndexHtml: {
  order: 'pre',
  handler(html) { ... }
}
```

## 6. Remove `legacy.proxySsrExternalModules`

If your config has `legacy.proxySsrExternalModules: true`, remove it — it's been a no-op since v6.

## 7. Install and verify

```bash
pnpm install
pnpm build
pnpm test
```

## Checklist

> **Note:** If any dependency is already at or above the target version (e.g. the catalog has `vitest: ^4.1.0` when this hop only requires `^4.0.0`), skip that bump — it's already satisfied.

- [ ] `engines.node` updated to `^20.19.0` in root `package.json` (optional — some teams do this in a separate PR; if updating, prefer `engines` over `.nvmrc`)
- [ ] CI pipeline Node.js version updated (if updating Node)
- [ ] `vite` bumped to `^7.0.0` in all package.json files
- [ ] `vitest` bumped to `^4.0.0` if used (skip if already `^4.x`)
- [ ] `@vitejs/plugin-react` bumped to `^5.0.0`
- [ ] Sass `api: 'legacy'` config removed
- [ ] `splitVendorChunkPlugin` removed if present
- [ ] `build.target: 'modules'` replaced with `'baseline-widely-available'` if used
- [ ] `legacy.proxySsrExternalModules` removed if present
- [ ] Build and tests pass
