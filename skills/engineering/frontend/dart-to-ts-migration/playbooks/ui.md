# UI

Load when a slice owns React, the design system, DOM, accessibility, or browser
behavior.

The design system is contract-driven. Read the `designSystem` block from the
campaign contract: `designSystem.name` and `designSystem.package` name the
target design system (default `Unify` / `@workiva/unify`); `designSystem.legacy`
names the legacy design system the migration moves away from. Reference these
keys, not hardcoded library names.

## Grounding

- Inspect the exact current surface before changing it. Use an already-running
  app when available; otherwise read the rendering code, tests, styles, and
  surrounding layout.
- Reuse an established pattern in this order: the same surface in this
  repository, a sibling surface, the applicable pattern in the configured design
  system, then cross-repository precedent. Do not invent a new composition when
  one exists.
- Verify component names, props, states, accessibility behavior, and tokens in
  the configured design system against current documentation. Record unresolved
  claims as assumptions.
- Dart UI modernization is a campaign prerequisite. Stop at the plan gate if
  the selected surface still needs RTL, functional-component, or
  `designSystem.legacy`-to-`designSystem.name` migration work.

## Slice boundary

- Convert one cohesive user-visible surface: a panel, dialog, menu, or complete
  tab. Do not leave mixed old/new design-system controls in the same view.
- Preserve the current user flow and observable behavior unless
  `MIGRATION.md` records a named accepted difference.
- TypeScript UI uses the configured design system (`designSystem.package`,
  default `@workiva/unify`) and existing shared components. Do not hand-roll
  markup or CSS the design system already provides.

## Implementation and evidence

- Preserve accessibility semantics, focus order, keyboard behavior, disabled
  and read-only behavior, loading, empty, error, and fallback states.
- Internationalize every user-facing string and preserve established copy
  unless an approved difference says otherwise.
- Treat StrictMode remount, callback identity, effect cleanup, late async work,
  and idempotent renderer teardown as lifecycle risks.
- Prefer focused React Testing Library coverage for component behavior. Use
  roles, labels, and visible outcomes rather than implementation details.
- Compare Dart and TypeScript at the same state and viewport when a live app is
  available. Record the component mapping, accepted differences, and evidence
  in campaign state.
- Run the frozen application-oracle cases (the configured `oracle`, default
  Puppeteer) through the production loader with the selection flag off and on.
  Off is the full Dart implementation. On is the full TypeScript
  implementation. Bound browser readiness, actions, and assertions so failures
  are diagnostic.

Playwright conversion of application cases is out of campaign scope.
