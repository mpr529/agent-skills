## Purpose

Resolves FEF-1423. Users without create rights currently see the **Create** menu in the shell header and only get a "You don't have permission" error after picking an item; this change hides the menu for them.

- Shows the **Create** menu in the shell header only for users who have Create Menu access. The Help and Profile menus are unchanged.
- Moves the Create menu from the `app` package into the `app-components` package, alongside the other shell menus. `app` no longer exports `create-menu`.

## QA Steps

1. Sign in as a user who has Create Menu access.
2. Open the workspace home page and confirm the **Create** menu is visible in the shell header, next to the **Help** and **Profile** menus.
3. Open the **Create** menu, pick an item, and confirm it opens normally with no "You don't have permission" error.
4. Sign out, then sign in as a user without Create Menu access.
5. Open the workspace home page and confirm the **Create** menu is not shown in the shell header.
6. Confirm the **Help** and **Profile** menus are still visible and open normally for this user.
