# Error bucket normalization

Normalize each failed run's `errorMessage` into one of the buckets below. Count runs per bucket. Most common bucket = **primary root cause**. Buckets affecting only 1 test = **outlier**.

## Normalization table

| Normalized bucket | Raw pattern |
|-------------------|-------------|
| **Login UI element missing** | `password-field` locator / `#password-field` not found |
| **Page load timeout** | `did not load in less than 120 seconds` |
| **Cannot locate element** | `Cannot locate element` |
| **Sub-test text assertion** | `Page does not contain given text` |
| **Other sub-test failure** | `Sub-test failed` (catch-all) |
| **API assertion failure** | `passed=False` with no `errorMessage` |

## Notes

- **`status` field on browser results:** value `1` = failed in practice; do not rely solely on it — use `passed == false` or step counts.
- **Sub-test failures:** The `errorMessage` wraps the inner sub-test error. Extract the innermost message for bucket assignment.
- **Multiple tests, same error, same time → platform/infra incident** (login page, gateway, DNS). Engage product-SRE + observability together.
- **Single test, recurring error → test definition issue** (stale selector, flaky assertion). Engage the test-owning team + observability.
