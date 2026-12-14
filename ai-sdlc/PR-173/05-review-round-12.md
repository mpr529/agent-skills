# Review Round 12

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR."
**Approved:** false
**Fix commit:** 2604de8

### Fixed
- [MINOR] SKILL.md Final gate section: re-run trigger "CRITICAL or MAJOR findings (fixes were applied)" is ambiguous now that MINORs are also fixed — a gate round with only MINOR findings has a non-`n/a` Fix commit but should NOT trigger a re-run; added explicit note clarifying MINOR-only rounds are considered a clean gate pass
- [MINOR] SKILL.md Notes: `Bash(cat:~/.*)`  uses non-POSIX glob semantics (`*` crosses path separators in Claude Code's tool permission system); without this note, readers familiar with shell globbing would assume the pattern only covers direct dotfile children of `~`, not subdirectory paths like `~/.claude/skills/pr-prepare/rounds.yml`; added clarifying note

### Deferred
(none)

### Summary
Extra round 12 (post-cycle). Two MINOR documentation gaps introduced by the MINOR-fix policy change in round 11: the Final gate re-run trigger was ambiguous for MINOR-only fix rounds, and the narrowed `allowed-tools` pattern `Bash(cat:~/.*)`  had non-obvious semantics that differ from POSIX shell globbing. Both clarified. No CRITICAL or MAJOR findings — MINOR-only round, gate passes cleanly.
