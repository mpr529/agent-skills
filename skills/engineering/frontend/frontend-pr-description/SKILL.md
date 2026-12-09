---
name: frontend-pr-description
description: Writes or updates a frontend pull request description by filling out the repo's PR template with Purpose and QA Steps sections. Use when creating a pull request, writing or updating a PR body or description, or when the user asks for help describing a frontend change for review or QA.
metadata:
  owner: lauracallahan-wk
  version: "1.0.0"
---

# Frontend Pull Request Description

Fill out the repo's PR template. GitHub reads `pull_request_template.md` (any case) from `.github/`, the repo root, or `docs/`, and also supports multiple templates in a `PULL_REQUEST_TEMPLATE/` folder in any of those places; check all of them. If there are several templates, pick the one that fits the change or ask the user. If none exists, use this template:

```markdown
## Purpose

## QA Steps

1.
```

## Purpose

One or two sentences: what user problem or ticket this change addresses and why it matters.

Follow with a short summary of **what changed functionally** and any **major reorganization or architectural changes** (moved packages, new layer boundaries, renamed packages). Describe changes at the package, module, or layer level, not individual file moves.

**Do not mention tests.** Do not describe unit tests, coverage, Storybook stories, end-to-end specs, or test files added. QA validates behavior in the application, not in test files or Storybook. (Exception: for test-only changes, state plainly that the change is test-only.)

**Do not mention commands that run in CI.** Lint, format, typecheck, unit tests, and build are covered by CI and are never listed.

Good:

- "Shows the Create menu in the shell only for users who have access to the Create Menu feature."
- "Moves the profile menu admin checks from the app package into the app-components package."

Bad:

- "Added unit tests for the profile menu admin options." (mentions tests)
- "Moved `hooks/use-this-thing.ts` to `feature/hooks/use-this-thing.ts`." (file-level detail, not an architectural change)
- "`pnpm typecheck` passes." (CI command)

## QA Steps

### For docs-only or test-only changes

Unless the user's prompt says otherwise, CI passing is the only QA needed. Write "CI passing" as the sole QA step.

### For functional changes

Steps for a **human QA reviewer** to verify the change in the **real application**. Every step must be actionable in the product UI or through observable product behavior.

#### Required rules

1. **Always test in the real application.** Navigate to the page, open menus, click buttons, and confirm visible outcomes.
2. **Never use tests as the source of truth.** Do not instruct QA to run tests, open Storybook, or verify behavior in isolated tests.
3. **Number steps** in execution order. Include setup preconditions (workspace, user role, configuration) before the action under test.
4. **State expected results** after each step or group of steps so QA can pass or fail clearly.
5. **Do not include "CI passes" as a QA step** for functional changes.

#### Ability, access, and permission gates

This section is optional. **Only include gating or configuration steps when code confirms the gate.**

Always verify in code before writing enable/disable instructions. Do not assume a feature is gated because its menu label or a similar feature is. Search the diff and the feature entry point for permission, ability, feature-flag, or entitlement checks that **hide or disable the feature**. Write the QA steps in product terms (role, workspace setting, flag name QA can toggle), not code symbols.

Good (gate verified in code: the Create menu is hidden unless the user has Create Menu access):

```markdown
1. Sign in as a user who has Create Menu access.
2. Open the workspace home page and confirm the **Create** menu is visible in the shell.
3. Sign in as a user without Create Menu access.
4. Open the workspace home page and confirm the **Create** menu is hidden.
```

Bad (no gate in code: the app never checks access before showing the boards widget, so these steps test a gate that does not exist):

```markdown
1. Sign in as a user whose workspace grants Dashboards access.
2. Open the workspace home page and confirm the boards widget is visible.
3. Remove Dashboards access, reload, and confirm the boards widget is hidden.
```

#### What to include

- Navigation path (page, menu, workspace)
- User actions (click, type, select, drag)
- Expected UI state (dialog title, button labels, error messages, toasts)
- Negative cases when relevant (missing access: feature hidden or error shown)
- Edge cases (empty state, failed load, partial data)

## Workflow

When creating or updating a PR:

1. Review the diff and the linked ticket's acceptance criteria (from the branch name, commit messages, or PR body; ask the user if none is found).
2. Verify access/ability gates in code before drafting QA Steps that mention enabling or disabling access.
3. Draft Purpose and QA Steps following the rules above.
4. If a PR already exists, update its body (for example with `gh pr edit --body`); otherwise use the draft as the body of the new PR.
