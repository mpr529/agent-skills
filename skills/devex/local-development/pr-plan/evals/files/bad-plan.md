# Implementation Plan: PROJ-482

Ticket: PROJ-482 | Repo: example/hookrelay
- **Model:** claude-opus-5-5

## Review these first
- [ ] **D1. Count in Redis, not per replica.** Three replicas would each allow the full limit. *Default: Redis.*
- [ ] **D2. Answer 429 with Retry-After.** Partners see a new status code.
- [ ] **D3. Limit from `HOOKRELAY_RATE_PER_MIN`, default 600.** *Default: 600/minute.*
- [ ] **D4. Fixed one-minute windows.** *Default: fixed windows.*
- [ ] **D5. Fail open when Redis is down.** *Default: fail open and log.*
- [ ] **D6. Bad-signature requests count toward the limit.** *Default: they count.*
- [ ] **D7. Log rejections at INFO.** *Default: INFO.*

## Scope facts
| | |
|---|---|
| Files | 5 |

## Risks and assumptions
- **Risk:** Redis outage blocks hooks.

## [DECIDE] Summary
One partner replayed 40k hooks in 6 minutes and took down downstream ingest. This PR adds a per-sender limit.

## [DECIDE] Value gate
- No rate limiting exists in `webhooks/`.

## [CHECK] Approach
- New limiter module called after the signature check.

## [CHECK] Files to change
- `webhooks/limits.py`: new limiter.
- The app module, to call the limiter.
- `tests/test_limits.py`: new tests.

## [OPTIONAL] Out of scope
- Per-sender overrides.

**Reviewer role:** Architect drafting from the ticket and code only.
