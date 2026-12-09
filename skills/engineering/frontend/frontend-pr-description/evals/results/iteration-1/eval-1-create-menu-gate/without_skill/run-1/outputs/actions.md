# Actions

No PR exists for this branch yet, so I would create one:

```bash
gh pr create \
  --repo acme/workspace-frontend \
  --base master \
  --head FEF-1423-create-menu-access \
  --title "FEF-1423 Hide the Create menu for users without access" \
  --body-file pr-description.md
```

Notes:

- I read the diff, the commits and ticket in `context.md`, and the repo template. I filled in the template's two sections (Purpose, QA Steps) and kept its headings as written.
- I mapped the ticket's "Create Menu access" to the `create-menu:use` ability that the code checks. QA needs test users with and without that ability. I don't know how QA grants it, so the steps describe the ability rather than a specific admin screen.
- The diff removes the `./create-menu` export from `@acme/app`. The diff shows no other importers, but I couldn't check the rest of the repo. Before merging, search for `@acme/app/create-menu` to make sure nothing else breaks.
- `ShellHeader` now imports `@acme/abilities`, but the diff does not change `packages/app-components/package.json`. If `app-components` doesn't already depend on `@acme/abilities` (and on `@acme/abilities/testing` for the tests), that dependency needs to be added.
- The Jira link uses a placeholder host (`jira.example.com`) because I don't have the real Jira base URL. Swap in the real one before submitting.
