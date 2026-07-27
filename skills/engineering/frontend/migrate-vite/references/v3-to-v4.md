# Vite 3 → 4 Migration

Source: https://v4.vite.dev/guide/migration.html

## 1. Update core dependencies

Bump in every `package.json` that references them:

| Package | Old | New |
|---------|-----|-----|
| `vite` | `^3.x` | `^4.0.0` |
| `vitest` | `^0.x` | `^1.0.0` |
| `@vitejs/plugin-react` | `^2.x` | `^4.0.0` |

## 2. Rollup 3 upgrade

Vite 4 uses Rollup 3 (up from Rollup 2). Review your `build.rollupOptions` against the [Rollup 3 migration guide](https://rollupjs.org/migration/). Most common configs work without changes, but custom plugin or output configurations may need updates.

## 3. CSS default imports deprecated

Direct default imports from CSS files are deprecated (they caused double-loading issues):

```ts
// Before — deprecated, still works but logs a warning
import styles from './global.css'

// After — use the inline query
import styles from './global.css?inline'
```

## 4. Browser target raised to Safari 14

The default `build.target` now requires Safari 14 minimum (up from Safari 13). If you need to support older browsers, add `@vitejs/plugin-legacy`:

```bash
pnpm add -D @vitejs/plugin-legacy
```

## 5. Environment variable quoting

If any `.env` values contain `#` or backticks, they must be quoted:

```bash
# Before (broke in Vite 4 due to dotenv upgrade)
VITE_APP=ab#cd

# After
VITE_APP="ab#cd"
```

## 6. Hot module replacement: replace `hot.decline()` with `hot.invalidate()`

If any HMR handler code calls `import.meta.hot.decline()`, replace it with `import.meta.hot.invalidate()`.

## 7. Plugin authors: `transformIndexHtml` hook syntax

Replace `enforce` with `order` in `transformIndexHtml` hooks (same rename happens again in later versions):

```ts
// Before
{ enforce: 'pre', transform(html) { ... } }

// After
{ order: 'pre', handler(html) { ... } }
```

## 8. Install and verify

```bash
pnpm install
pnpm build
pnpm test
```

## Checklist

- [ ] `vite` bumped to `^4.0.0` in all package.json files
- [ ] CSS default imports replaced with `?inline` if used
- [ ] `.env` values with `#` or backticks quoted
- [ ] `import.meta.hot.decline()` replaced with `hot.invalidate()` if used
- [ ] Legacy browser plugin added if Safari <14 support is needed
- [ ] Build and tests pass
