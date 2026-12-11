# Ratchet ledger

Pattern used in wdesk_ts (FRESH-4340): turn type-aware on immediately, record every failing rule as an `off` override, and let each fix PR delete its own rows. The ledger only ever shrinks.

## Shape

```ts
import workiva from "@workiva/oxlint-config";

const testFiles = [
  "**/*.{test,spec,stories}.{ts,tsx}",
  "**/test-utils/**",
  "**/__mocks__/**",
  "**/test/**",
  "**/.storybook/**",
];

// One row per rule x scope x package, one row per line, so parallel PRs
// delete independent lines and never conflict.
// In a single-package repo use "." as pkg ("" gives "/**", which matches nothing).
const ledger: [rule: string, scope: "test" | "source", pkg: string][] = [
  ["typescript/no-floating-promises", "source", "app"],
  ["typescript/no-unsafe-type-assertion", "test", "packages/shell"],
  ["typescript/no-unsafe-type-assertion", "source", "packages/shell"],
];

const ledgerOverrides = ledger.map(([rule, scope, pkg]) => ({
  files:
    scope === "test"
      ? testFiles.map((glob) => `${pkg}/${glob}`)
      : [`${pkg}/**`],
  ...(scope === "source" && {
    excludeFiles: testFiles.map((glob) => `${pkg}/${glob}`),
  }),
  rules: { [rule]: "off" as const },
}));

export default workiva({
  options: { typeAware: true },
  overrides: [...ledgerOverrides],
});
```

Adapt `testFiles` to the repo's real test globs (check with `git ls-files`).

## Build it

1. `pnpm exec oxlint -f json > findings.json` (each diagnostic has `code` like `typescript(no-floating-promises)` and a filename). Group by rule, package, test|source. Convert the code to the config spelling: `typescript(no-floating-promises)` is `typescript/no-floating-promises`.
2. A rule with both test and source findings gets two rows. A rule present in a package gets a row only if it fails there, so clean packages are checked immediately.
3. Generate the rows rather than typing them; keep them sorted by rule so the diff reads as a list.
4. Verify: `pnpm exec oxlint` exits 0 with type-aware on. Then delete one row and confirm findings reappear (the row is real, not dead).
5. Open the ratchet PR from master. No code fixes in it.

## Burn it down

- Size PRs by risk first, then by package (SKILL.md rule 5): the less CI can prove a change is safe, the smaller the PR. Test rows can be burned down in larger PRs; auto-fixes are medium; source rows, above all behavior-changing ones (`no-floating-promises`, `no-unsafe-type-assertion` in source, React effect rules), go one rule and one package at a time with owner review. This is a suggestion; the team decides. The PR deletes its rows in the same change that fixes the findings; CI proves the rows were enough and not too many.
- Order: auto-fixes, then tests, then source (small source rules such as `consistent-return` first).
- Write a ticket per row group with scope, method, behavior risk, `Done when: the ledger has no <rule> <scope> rows`.
- Optional: keep a draft "end state" PR whose config is `workiva()` plus guardrails and no ledger. Its failing CI is the live TODO list; finish and merge it last.

## Rules of the ledger

- A row is allowed only because the finding exists today. Never add a row for a finding in new code; fix it.
- Rows with no clean fix get a comment saying why and which ticket owns them (for example generated code, or runtime validation needed). Ask the preset owners (FEDX, #support-frontend-dx) when the rule is wrong for a framework, such as testing-library rules applied to Playwright `page.getBy*`.
- The migration is done when `oxlint.config.ts` is `workiva()` plus repo guardrails, type-aware runs in `pnpm lint` and CI, and no inline disable or relaxation remains.
