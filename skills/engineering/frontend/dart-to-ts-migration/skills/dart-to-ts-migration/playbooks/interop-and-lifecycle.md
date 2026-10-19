# Interop and lifecycle

Load when a slice crosses Dart/TypeScript, activation, registration, rendering,
disposal, or state seams.

- For every resource, record where it is created, its owner and lifetime, the
  disposer, construction/teardown ordering, late-completion behavior, and proof
  that disposal is idempotent. Document-scoped resources dispose symmetrically.
- Register correlated surfaces atomically or roll back partial registration.
  Prove add, update, remove, rejection, and late-callback behavior as relevant.
- Normalize nullability, numeric semantics, error shape, and asynchronous
  failure at the boundary rather than leaking language differences.
- Review every real consumer route, including external construction and
  teardown ordering.
- Prove both flag states through production routing. Flag off runs the full
  Dart implementation of the seam. Flag on runs the full TypeScript
  implementation. The flag defaults to false, including when it is missing.
  Do not delete the Dart implementation or the flag checks. Do not add a
  failure fallback to Dart unless the approved plan records that exception.
  Avoid dual ownership; one flag state leaves one observable owner.
- Generated bindings are outputs, not proof. Verify the owning source,
  generated diff cleanliness, and behavior across the boundary.

Use one candidate-local aggregate feature object, key, wrapper, and disposer by
default. A shared API needs a second production consumer, a compatibility
baseline, an independent owner/reviewer, and a separate promotion plan.

## State

Apply these when a slice relocates stores, reducers, selectors, subscriptions,
or derived state.

- Establish one owner and explicit initialization, update, and disposal
  semantics. Do not expose the implementation store as the public contract.
- Characterize ordering, batching, identity, mutation visibility, fallback
  transitions, nullability, and rounding from executable Dart behavior.
- Test transitions and observable outputs, including repeated updates and
  teardown. Avoid tests coupled only to private target structure.
- Preserve live-versus-copied collection behavior deliberately.
- Review subscription cleanup and rejected asynchronous disposal so later
  cleanup still runs.
