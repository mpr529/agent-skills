## Purpose

Resolves [FEF-1423](https://jira.example.com/browse/FEF-1423): only show the Create menu to users who can create.

Today, users without create rights still see the **Create** menu in the shell header. If they pick an item, they get a "You don't have permission" error. This PR hides the menu for those users so they never reach that dead end.

What changed:

- **Gate the Create menu.** `ShellHeader` now reads the user's abilities with `useAbilities()` from `@acme/abilities` and renders `<CreateMenu />` only when the user has the `create-menu:use` ability. The Help and Profile menus are unchanged and always render.
- **Move `create-menu` into `app-components`.** `CreateMenu.tsx`, `create-menu-items.ts` and `index.ts` moved unchanged from `packages/app/src/create-menu/` to `packages/app-components/src/create-menu/`. They are now exported from the `app-components` package index. `ShellHeader` imports the menu locally, so `app-components` no longer imports from `@acme/app`.
- **Remove the `@acme/app/create-menu` export.** The `./create-menu` entry is gone from `packages/app/package.json` `exports`. Any code that still imports from `@acme/app/create-menu` must import from `app-components` instead.
- **Tests and story.** A new `ShellHeader.test.tsx` checks three things: the Create menu shows with `create-menu:use`, it is hidden without that ability, and the Help menu always shows. A new `Shell/CreateMenu` Storybook story renders the menu on its own.

## QA Steps

1. Sign in as a user who has Create Menu access (the `create-menu:use` ability) and open any workspace.
2. Confirm the **Create** menu appears in the shell header, and that opening it and picking an item works as before.
3. Sign out, then sign in as a user who does not have Create Menu access, and open a workspace.
4. Confirm the **Create** menu does not appear in the shell header.
5. For both users, confirm the **Help** and **Profile** menus still appear and open normally.
6. Optional: in Storybook, open **Shell/CreateMenu** and confirm the menu renders.
