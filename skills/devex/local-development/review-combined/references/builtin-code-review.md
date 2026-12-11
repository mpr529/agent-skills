# Built-in code-review brief (pinned 2026-11-24)

Used when the reviewer `code-review` is the Claude Code built-in and no `SKILL.md` for it exists on disk. It is a short statement of what the built-in looks for, kept here so the run does not depend on the host's current wording. Re-check it against the built-in when Claude Code changes `/code-review`.

Review the diff for correctness bugs first, and only report what you can show:

- Logic errors: wrong conditions, off-by-one, inverted checks, wrong operator, unreachable branches.
- Unhandled cases: null or empty input, error paths, timeouts, partial failure, concurrency and ordering.
- Broken contracts: a changed signature, return shape, config key or file format that a caller still relies on; a changed behavior with no matching update to its callers or tests.
- Resource and state problems: leaks, missing cleanup, stale caches, mutation of shared data.
- Security slips: unsanitized input reaching a query, shell or path; secrets in code or logs; missing authorization on a new path.
- Tests: new behavior with no test, or a test that cannot fail.
- Repository rules the changed files themselves state (for example a CLAUDE.md or AGENTS.md among them) that the change breaks.

Skip style preferences and speculative redesigns. Rank by how likely and how costly the failure is. For each problem give the file and line, the claim, and the concrete input and steps that fail.
Do not post comments, apply fixes or pass flags such as `--comment` or `--fix`.
