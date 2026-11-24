---
name: draft-pr
description: Create a draft pull request against master with proper formatting. Use when the user wants to create a PR for their current branch.
allowed-tools: Bash(pnpm:*), Bash(git:*), Bash(gh:*), AskUserQuestion, Skill
metadata:
  owner: scottnedderman-wk
  version: "1.0.0"
---

# Draft Pull Request Creator

Create a draft pull request for the current branch against master with proper code formatting and PR description.

## Current Context

- Current branch: !`git branch --show-current`
- Recent commits: !`git log --oneline -10`
- Staged changes: !`git diff --cached --stat`
- Unstaged changes: !`git diff --stat`
- Status: !`git status --short`

## Your Task

1. **Check for uncommitted changes**: First, verify the working tree is clean:
    - Run `git status --short` to check for any uncommitted changes
    - If there are uncommitted or unstaged changes, **STOP** and inform the user they need to commit all changes first
    - Only proceed if the working tree is clean

2. **Format the code**:
    - Check `package.json` scripts for a `format` or `prettier` command and run it
    - If any format changes were made, **STOP** and inform the user they need to review and commit the formatting changes first

2. **Lint the code**:
    - Check `package.json` scripts for a `lint:fix` or similar autofix command and run it
    - If any changes were made, **STOP** and inform the user they need to review and commit the lint changes first

3. **Push the branch**: Ensure the branch is available on remote:
    - Get the current branch name
    - Run `git push -u origin <branch-name>` to push any unpushed commits and set up tracking
    - This is safe since we've already verified all changes are committed
    - Inform the user that the branch was pushed

4. **Analyze changes**: Review all commits and changes on the current branch compared to master to understand:
    - What features/fixes were implemented
    - Which areas were affected
    - Key files and components modified

5. **Generate PR title**: Create a concise, descriptive title based on the commit messages and changes

6. **Create PR description**: Using the template from `.github/PULL_REQUEST_TEMPLATE.md`, create a PR body with:

   ```markdown
   ### Problem / Feature
   [Describe what problem this solves or what feature this adds in a single paragraph]

   ### Solution
   [Explain the technical approach and implementation very briefly – focus on high-level design]

   ### Areas of Impact
   - [List the modules, layers, or components affected]
   - [Note any architectural changes]

   ### Test Overview (QA Instructions)
   - [ ] [List testing steps and scenarios]
   - [ ] [Include any manual testing done]

   🤖 Generated with [Claude Code](https://claude.com/claude-code)
   ```

7. **Create draft PR**: Use `gh pr create --draft --base master` to create the pull request as a draft

8. **Ask about a recording (frontend changes only)**: Decide whether the PR changes the UI. Only a frontend change gives something to record, so a backend-only PR skips this step without asking.
    - Run `git diff origin/master --name-only` and look for UI source changes: `.tsx`, `.jsx`, `.css`, `.scss`, `.less` or `.html` files, excluding tests (`*.test.*`, `*.spec.*`, `test/`, `__tests__/`) and generated files (`*.generated.*`).
    - If there are none, or the repo is not `sus-management-frontend` (the only repo `pr-recording` supports), stop here without asking.
    - Otherwise ask the user with AskUserQuestion whether to add a video recording of the change to the PR ("Yes, record it" / "No, skip"). Never record without asking.
    - If the user says no, stop here. If yes, invoke the `pr-recording` skill for the PR you just created. It records the flow, then adds the video to the PR description.

**Important**:
- Always target the `master` branch as the base
- Mark the PR as draft so it can be reviewed before marking ready
- Ensure the PR description follows the template structure exactly
