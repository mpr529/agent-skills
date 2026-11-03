# Implementation Plan: PROJ-482

**Model:** claude-opus-4-1
**Reviewer role:** Architect drafting from the ticket and code only. Focuses on approach, interfaces, and test plan; does not judge its own plan's risks.

## Summary
One partner replayed 40k hooks in 6 minutes and took down downstream ingest. This PR adds a per-sender limit and answers 429 over it.

## Value gate
- No rate limiting exists in `webhooks/`.

## Approach
- New limiter module called from `app.receive` after the signature check.
- Count per sender per minute.

## Files to change
- `webhooks/limits.py`: new limiter.
- `webhooks/app.py`: call limiter, return 429.
- `webhooks/config.py`: read the limit from the environment.
- `tests/test_limits.py`: new tests.

## Key decisions
- Count in process memory; each replica keeps its own counters.
- Answer 429 with a Retry-After header.
- Limit from `HOOKRELAY_RATE_PER_MIN`, default 600.
- Use a fixed one-minute window.
- Log each rejected hook at INFO.

## Out of scope
- Per-sender overrides.

## Test plan
- Over the limit returns 429; under the limit forwards.
- Counters reset after a minute.
