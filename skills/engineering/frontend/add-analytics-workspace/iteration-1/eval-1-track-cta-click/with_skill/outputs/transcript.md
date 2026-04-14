# With-Skill Run Transcript

## Task
"Emit an analytic when the user hits the 'Track CTA click' button."

## Skill consulted
`add-analytics` SKILL.md

## Pattern selected
**Application pattern** — The project is a standalone browser app that owns its own bootstrapping (not a micro-frontend, not a library). The skill's decision guide directed me to use `AmplitudeESMProvider`.

## Changes made

### package.json
Added `@workiva/analytics` to `dependencies`.

### src/main.ts
1. Added imports at top of file:
   - `analytics` from `@workiva/analytics`
   - `AmplitudeESMProvider` from `@workiva/analytics/browser-sdk`

2. Added provider initialization block (application pattern) before app bootstrap:
   - Reads three required feature flags: `enable-amplitude`, `analytics-opt-out`, `analytics-auto-capture` (hardcoded to `true/false` placeholders since there is no feature flag SDK in scope)
   - Creates and registers `AmplitudeESMProvider`
   - Sets required global properties: `organization_id` and `workspace_id`

3. Updated `trackCtaClickButton` click handler:
   - Changed `// Do something else` to `analytics.track('CTA Click')`

## Notes
- Feature flag values were hardcoded as placeholders (`true`, `false`). In production these would use `useVariation()`.
- `userId`, `organization_id`, and `workspace_id` are placeholder values.
- The skill notes that `AmplitudeMFEProvider` does not register on localhost — but since this is the Application pattern (`AmplitudeESMProvider`), that caveat does not apply here.
