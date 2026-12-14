# Implementation Plan: PROJ-482

**Model:** claude-opus-5-5
Ticket: PROJ-482 | Repo: example/hookrelay (PR #57) | The top block takes about 2 min to read

## Review these first
Four items need your call. If you approve without comment, you accept the default shown.

- [ ] **D1. Count in Redis, not per replica.** Three replicas behind the load balancer would each allow the full limit in memory, tripling it. Adds a Redis client and a new runtime dependency. *Default: Redis, shared across replicas.*
- [ ] **D2. Over the limit, answer 429 with `Retry-After`.** Partners see a new status code; the webhook docs get a section. *Default: 429 plus Retry-After in seconds.*
- [ ] **D3. Limit comes from `HOOKRELAY_RATE_PER_MIN`, default 600.** One limit for all senders; no per-sender overrides in this PR. *Default: one global limit, 600/minute.*
- [ ] **D4. Fixed one-minute windows, not a sliding window.** Simpler and one Redis key per sender per minute. *Default: fixed windows.*

## Scope facts
<!-- scope-facts:begin -->
| | |
|---|---|
| Files | 2 new, 3 changed |
| Size | no diff yet; 5 files declared |
| Protected paths touched | none |
| Shared code changed | `webhooks/app.py` (2 files name it) |
| New dependencies | `requirements.txt` (declared; package names not yet known) |
| Network writes | not yet known (no diff) |
<!-- scope-facts:end -->

## Risks and assumptions
- **Risk:** Redis outage blocks all hooks. Mitigation: fail open and log.
- **Assumption:** sender names are stable identifiers from the URL path.

## Open questions
None.

---

## [DECIDE] Summary
One partner replayed 40k hooks in 6 minutes and took down downstream ingest for every sender. This PR adds a per-sender rate limit, counted in Redis so it holds across replicas, and answers 429 over the limit. The trade-off is a new Redis dependency on the request path, softened by failing open.

## Value gate
- No rate limiting exists: `grep -rn "limit\|429" webhooks/` finds nothing.

## [CHECK] Approach
- New `webhooks/limits.py` with `allow(sender) -> (bool, retry_after)`.
- `app.receive` calls `limits.allow` after the signature check.
- Redis key `rl:{sender}:{epoch_minute}`, INCR plus EXPIRE 60.

## [CHECK] Files to change
- `webhooks/limits.py`: new, the limiter.
- `webhooks/app.py`: changed, call the limiter, return 429.
- `webhooks/config.py`: changed, read `HOOKRELAY_RATE_PER_MIN` and `HOOKRELAY_REDIS_URL`.
- `requirements.txt`: changed, add `redis`.
- `tests/test_limits.py`: new, limit and reset tests.

## [CHECK] Out of scope
- Per-sender limit overrides.
- Rate-limit metrics dashboards.

## [REFERENCE] Edge-case rules
- Requests with a bad signature count toward the sender's limit.
- Redis errors: allow the request and log a warning.
- Window boundary: counts reset at the top of each minute.

## [REFERENCE] Test plan
- Over the limit returns 429 with Retry-After.
- Under the limit forwards as today.
- Redis down: request forwarded, warning logged.

---
**Reviewer role:** Architect drafting from the ticket and code only. Focuses on approach, interfaces, and test plan; does not judge its own plan's risks.
**Usage:** unknown
