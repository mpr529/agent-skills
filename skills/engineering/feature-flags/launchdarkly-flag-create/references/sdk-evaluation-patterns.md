# SDK Evaluation Patterns

How to evaluate feature flags in each LaunchDarkly SDK. Use this reference to match the patterns already in use in the codebase.

SDK reference files live in the `launchdarkly-sdk-install` skill. Locate it before reading them:

```bash
find_skill_dir() { for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/$1" ] && { echo "$b/$1"; return; }; done; }
SDK_DIR=$(find_skill_dir launchdarkly-sdk-install)   # empty = not installed
```

If `SDK_DIR` is empty, stop and tell the user that `launchdarkly-sdk-install` must be installed. Do not write SDK calls from memory.

## SDK call signatures

Call names, argument order, and credential types for every SDK are in `$SDK_DIR/references/sdk-api-matrix.md`. Use it for each call this skill writes. Do not copy call signatures from this file or from memory.

## Common Wrapper Patterns

Many teams build abstraction layers over the SDK. Search for these in addition to direct SDK calls:

```typescript
// Service/utility wrappers
featureFlagService.isEnabled('flag-key');
featureFlagService.getValue('flag-key');
FeatureFlags.isEnabled('flag-key');
flagsClient.check('flag-key');

// Constants/enums for flag keys
FLAGS.NEW_CHECKOUT_FLOW
FeatureFlag.NEW_CHECKOUT_FLOW
FEATURE_FLAGS['flag-key']
const FLAG_KEY = 'flag-key';

// Decorator patterns (Python/Java)
@feature_flag('flag-key')
@FeatureFlag("flag-key")

// React context/provider patterns
<FeatureFlagProvider flags={['flag-key']}>
  <ConditionalFeature flag="flag-key">
    <NewFeature />
  </ConditionalFeature>
</FeatureFlagProvider>

// Configuration files (YAML, JSON)
feature_flags:
  flag-key: true
```

## Adding a New Flag Evaluation

When adding flag evaluation code, follow this pattern:

1. **Import/access the client** the same way existing code does
2. **Define the flag key** following the project's convention (constants file, inline, etc.)
3. **Choose the right evaluation method** based on the flag type
4. **Set a safe default value**: the behavior when LaunchDarkly is unreachable
5. **Add the conditional logic** for each variation

### Example: Adding a boolean flag (Node.js)

```typescript
// If the codebase uses constants:
// In flags.ts / constants.ts
export const NEW_CHECKOUT_FLOW = 'new-checkout-flow';

// In the feature code:
import { NEW_CHECKOUT_FLOW } from '../flags';

const showNewCheckout = await ldClient.boolVariation(
  NEW_CHECKOUT_FLOW,
  context,
  false  // default: keep old behavior if LD is unreachable
);

if (showNewCheckout) {
  return renderNewCheckout();
} else {
  return renderOldCheckout();
}
```

### Example: Adding a boolean flag (React)

```tsx
import { useFlags } from 'launchdarkly-react-client-sdk';

function CheckoutPage() {
  const { newCheckoutFlow } = useFlags();

  if (newCheckoutFlow) {
    return <NewCheckout />;
  }
  return <OldCheckout />;
}
```
