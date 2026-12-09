# Actions

No PR is open for `FEF-1423-create-menu-access`, so I would create one:

```bash
gh pr create --base master --head FEF-1423-create-menu-access \
  --title "FEF-1423 Only show the Create menu to users who can create" \
  --body-file pr-description.md
```

## Notes

- Filled the repo template (`.github/PULL_REQUEST_TEMPLATE.md`: Purpose and QA Steps) using the diff, commits, and FEF-1423 acceptance criteria.
- Verified the gate in code before writing access-based QA steps: `ShellHeader` renders `CreateMenu` only when `useAbilities().has('create-menu:use')`; Help and Profile are not gated.
- Described the move as a package-level change (`app` to `app-components`, `app` export removed) and left out the new unit tests and Storybook story, per the skill.
- Unsure exactly how QA grants or removes the `create-menu:use` ability (role vs. workspace setting); the steps say "Create Menu access" in product terms, which the reviewer may need to map to a specific role.
