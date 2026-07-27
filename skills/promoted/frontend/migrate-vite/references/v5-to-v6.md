# Vite 5 → 6 Migration

Source: https://v6.vite.dev/guide/migration.html

## 1. Update core dependencies

Bump in every `package.json` that references them:

| Package | Old | New |
|---------|-----|-----|
| `vite` | `^5.x` | `^6.0.0` |
| `vitest` | `^2.x` | `^3.0.0` |
| `@vitejs/plugin-react` | `^4.x` | `^4.3.0` |
| `@vitest/coverage-v8` | `^2.x` | `^3.0.0` |

## 2. `resolve.conditions` defaults changed

Vite 6 no longer injects defaults internally. If you have custom `resolve.conditions`, you now need to spread the built-in defaults explicitly or they'll be missing:

```ts
// Before (Vite 5): custom conditions merged with built-in defaults automatically
resolve: { conditions: ['custom-condition'] }

// After (Vite 6): spread defaults manually
import { defaultClientConditions } from 'vite'
resolve: { conditions: ['custom-condition', ...defaultClientConditions] }
```

If your config doesn't set `resolve.conditions` at all, no change is needed.

## 3. CSS library output filename changed

In library mode, the CSS output file no longer defaults to `style.css` — it now uses the `"name"` field from `package.json` (e.g., `my-lib.css`). If your `package.json` exports reference `style.css`, update them or pin the name explicitly:

```ts
build: {
  lib: {
    cssFileName: 'style',  // restore old behavior
  },
}
```

## 4. Sass: modern API is now default

The modern Sass JavaScript API is now the default. The legacy API still works but logs deprecation warnings.

If you hit Sass errors and want to opt back temporarily:
```ts
css: {
  preprocessorOptions: {
    scss: { api: 'legacy' },  // or sass: { api: 'legacy' }
  },
}
```

Plan to remove this before Vite 7, which drops the legacy API entirely.

## 5. PostCSS config: TypeScript requires `tsx` or `jiti`

`postcss-load-config` was bumped from v4 to v6. If you have a `postcss.config.ts`, you now need `tsx` or `jiti` installed (not `ts-node`):

```bash
pnpm add -D tsx
```

## 6. `@rollup/plugin-commonjs` `strictRequires` is now `true`

If you use `@rollup/plugin-commonjs` directly, its `strictRequires` option now defaults to `true`. This can break packages that mix `module.exports` and named exports. Check the build output for errors.

## 7. JSON stringify behavior changed

`json.stringify: true` no longer disables `json.namedExports`. If you relied on this combination, add `json.namedExports: false` explicitly.

## 8. Glob pattern syntax change

Range braces like `{01..03}` and step braces like `{2..8..2}` are no longer supported in glob patterns (e.g., in `build.rollupOptions.input`). Use explicit lists instead.

## 9. Install and verify

```bash
pnpm install
pnpm build
pnpm test
```

## Checklist

- [ ] `vite` bumped to `^6.0.0` in all package.json files
- [ ] `vitest` bumped to `^3.0.0` if used
- [ ] `resolve.conditions` updated to spread `defaultClientConditions` if customized
- [ ] CSS library export paths updated if referencing `style.css` by name
- [ ] `tsx` or `jiti` installed if using `postcss.config.ts`
- [ ] Sass `api: 'legacy'` added if needed (plan to remove before v7)
- [ ] Build and tests pass
