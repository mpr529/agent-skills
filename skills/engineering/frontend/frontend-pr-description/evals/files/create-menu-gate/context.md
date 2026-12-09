# Branch context

Repository: `acme/workspace-frontend` (pnpm monorepo, React + TypeScript)
Template location in the repo: `.github/PULL_REQUEST_TEMPLATE.md` (copy in this folder)
Branch: `FEF-1423-create-menu-access`
Base: `master`
No pull request is open for this branch yet.

## Commits

```
a41c9e2 FEF-1423 hide create menu for users without access
7d02b1f FEF-1423 move create-menu into app-components
c3f8e90 FEF-1423 add tests and story for gated create menu
```

## Ticket FEF-1423: Only show the Create menu to users who can create

Users without create rights see the **Create** menu in the shell header and get a
"You don't have permission" error after picking an item. Hide the menu for them.

Acceptance criteria:

- Users with Create Menu access see the **Create** menu in the shell header.
- Users without Create Menu access do not see the **Create** menu.
- No change for the Help or Profile menus.
