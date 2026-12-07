name: pr-description
description: Fills out the wdesk_ts pull request template with Purpose and QA Steps sections. Use when creating or updating a pull request description, writing a PR body, or when the user asks for help with PR descriptions in this repo.
disable-model-invocation: true
---

# Pull Request Description (pr-description)

Fill out the PR template at `.github/PULL_REQUEST_TEMPLATE.md`. If none exists, use this template:

```markdown
## Purpose

## QA Steps

-
```

## Purpose

One or two sentences: what user problem or ticket this change addresses and why it matters.

Follow with a short summary of **what changed functionally** and any **major reorganization or architectural changes** (moved modules, new layer boundaries, renamed packages).

**Do not mention tests.** Do not describe unit tests, Vitest coverage, Storybook stories, Playwright specs, or test files added. QA validates behavior in the application, not in test files or Storybook.

**Do not mention commands that run in CI.** Lint, format, typecheck, unit tests, and build are covered by CI and are never listed.

Good:

- "Shows the Create menu in the shell only for users with the Create Menu module enabled in their workspace."
- "Moves the profile menu admin checks from `@wdesk-ts/app` into `@wdesk-ts/app-components`."

Bad:

- "Added unit tests for the profile menu admin options."
- "Moved `hooks/use-this-thing.ts` to `feature/hooks/use-this-this.ts`
- `pnpm typecheck` passes

## QA Steps
### For .md or test only changes
Unless otherwise instructed by the user's prompt, CI passing is the only QA needed.

### For functional changes
Steps for a **human QA reviewer** to verify the change in the **real Workiva application**. Every step must be actionable in the product UI or through observable product behavior. 

#### Required rules

1. **Always test in the real application.** Navigate to the page, open menus, click buttons, and confirm visible outcomes.
2. **Never use tests as the source of truth.** Do not instruct QA to run tests, Storybook, or verify behavior in isolated tests. 
3. **Number steps** in execution order. Include setup preconditions (workspace, user role, workspace configuration) before the action under test.
4. **State expected results** after each step or group of steps so QA can pass or fail clearly.
5. **Never include "CI passes" as a QA step** unless there is no manual QA to be done in the application. 

#### Ability, access, and permission gates
This section is optional. **Only include gating configurating steps when code confirms the gate.**

**Always verify in code before writing enable/disable instructions.** Do not assume a feature is behind an access gate because the menu label or a similar feature uses one. Search the diff and the feature entry point for `IamActions`,`IamAbilities`, `canUser`/`canUsers` checks (IAM SDK `accessEvaluation` calls, ability checks, entity access) that **hide or disable the feature**. 

Good (gate verified in code -- `useShouldShowCreateMenu` hides the Create menu unless `IamActions.accessCreateMenu` is granted):

```markdown
1. Sign in as a user who has `IamActions.accessCreateMenu` granted.
2. Open the workspace home page and confirm the **Create** menu is visible in the shell.
3. Sign in as a user whose workspace does not grant Create Menu access.
4. Open the workspace home page and confirm the **Create** menu is hidden.
```

Bad (no gate in code -- the app never checks for access before showing Dashboards, so these steps test a gate that does not exist):

```markdown
1. Sign in as a user whose workspace grants Dashboards access.
2. Open the workspace home page and confirm the boards widget is visible.
3. Remove Dashboards access, reload, and confirm the boards widget is hidden.
```

#### What to include

- Navigation path (page, menu, workspace)
- User actions (click, type, select, drag)
- Expected UI state (dialog title, button labels, error messages, toasts)
- Negative cases when relevant (missing access → feature hidden or error shown)
- Edge cases (empty state, failed load, partial data)


## Workflow
When creating or updating a PR:

1. Review the diff and ticket acceptance criteria.
2. **Verify access/ability gates in code** before drafting QA Steps that mention enabling or disabling workspace access or abilities.
3. Draft all sections following the rules above.