# SDK Track Patterns

How to call `track()` in each LaunchDarkly SDK. Use this reference to match the patterns already in use in the codebase — and to add the right call when starting fresh.

The key distinction across all SDKs: **server-side SDKs require a context per call; client-side SDKs do not.**

---

SDK reference files live in the `launchdarkly-sdk-install` skill. Locate it before reading them:

```bash
find_skill_dir() { for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/$1" ] && { echo "$b/$1"; return; }; done; }
SDK_DIR=$(find_skill_dir launchdarkly-sdk-install)   # empty = not installed
```

If `SDK_DIR` is empty, stop and tell the user that `launchdarkly-sdk-install` must be installed. Do not write SDK calls from memory.

## SDK call signatures

Call names, argument order, and credential types for every SDK are in `$SDK_DIR/references/sdk-api-matrix.md`. Use it for each call this skill writes. Do not copy call signatures from this file or from memory.

## Common Wrapper Patterns

Many teams abstract LaunchDarkly calls behind a service or utility. Search for these patterns before adding a raw `ldClient.track()` call:

```typescript
// Service wrappers
analyticsService.track('event-key');
featureFlagService.trackEvent('event-key', context);
tracking.record('event-key', metricValue);

// Module-level wrappers
import { trackEvent } from '../lib/launchdarkly';
trackEvent('event-key', context, metricValue);

// Class-based
this.ldService.track('event-key');
LDWrapper.getInstance().track('event-key');
```

If any of these exist, add the new call through the same wrapper — don't bypass it.

---

## `metricValue` Quick Reference

| Metric type | Pass `metricValue`? | Example |
|-------------|---------------------|---------|
| `count` | No — omit it | `client.track('button-clicked', context)` |
| `occurrence` | No — omit it | `client.track('signup-completed', context)` |
| `value` (average) | Yes — the measurement | `client.track('page-load', context, null, 342)` |
| `value` (sum) | Yes — the per-event amount | `client.track('revenue', context, null, 49.99)` |

The `data` parameter (before `metricValue`) is for arbitrary metadata — order IDs, category names, etc. It does not affect metric calculations.
