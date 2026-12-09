## Command

PR #318 is already open, so update its body instead of creating a new PR:

```bash
gh pr edit 318 --repo acme/workspace-frontend --body-file pr-description.md
```

Optionally, if the title is still a placeholder:

```bash
gh pr edit 318 --repo acme/workspace-frontend --title "FEF-1502 Boards widget empty and error states"
```

## Notes

- I read `diff.patch` and `context.md` and mapped each acceptance criterion in the ticket to the code and the new tests. All three are covered.
- Since there's no PR template, I used a plain structure: summary, changes, acceptance criteria, how to test, and notes for reviewers.
- I flagged that the **New dashboard** button has no permission check. `HomePage` gates the Reports widget by ability, but nothing gates dashboard creation. I wasn't sure whether that's intended.
- I didn't verify the `/dashboards/new` route or the exact test command (`pnpm --filter home test`). Neither appears in the inputs.
- The Jira link uses a placeholder host (`jira.example.com`) because the real Jira URL isn't in the inputs. Swap in the real base URL, or keep just the plain key.
