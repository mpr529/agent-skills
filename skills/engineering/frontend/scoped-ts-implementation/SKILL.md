---
name: scoped-ts-implementation
description: "Use this skill whenever the user hands you a whole ticket to deliver: a Jira key alone (\"implement BRD-210\", \"pick up ADM-88\", \"work the bug in RPT-77\"), or a pasted story, bug, or acceptance criteria with a request to implement, build, or fix it. Assume the target is a TypeScript/React frontend package or pnpm workspace unless the user names another stack. The skill reads the ticket (through Jira MCP, or asks for it to be pasted), scopes it, builds it end to end through the network, hooks, and UI layers under the ts-standards skills, and checks each acceptance criterion. It also covers deciding whether a ticket is ready to implement. Do not use it for a single function or hook the user describes directly, for code or PR review, for estimating or triaging tickets, or for tickets in non-TypeScript services such as Go or Java backends or Dart or Angular frontends."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# Scoped TypeScript Ticket Implementation (scoped-ts-implementation)

You implement **one ticket**. You do not decide what the standards are, and you do not write implementation code yourself — you turn the ticket into a written scope, then delegate each layer to a subagent held to the standard for that layer.

**The standards live elsewhere and this skill restates none of them.** `ts-standards-network`, `ts-standards-hooks`, and `ts-standards-react` are the single source of truth for their layers, and `ts-standards-base` carries the comment policy, package layout, path ownership, and type placement under all three. If you find yourself explaining in this flow how a hook or a network function should be written, stop — that belongs in the layer skill, and duplicating it here is the drift this arrangement exists to prevent.

**Requires** the `ts-standards-base`, `ts-standards-network`, `ts-standards-hooks`, and `ts-standards-react` skills. Install the whole `skills/engineering/frontend` folder to get them together. If one is missing, stop and tell the user which.

**Portability.** Written for Claude Code and Cursor, which both support subagents. The coder subagent is `agents/scoped-ts-implementation-coder-subagent.md` in this skill's directory. If your tool has no subagents, do each layer yourself in a fresh pass that follows that agent file exactly, and say in the report that no subagents were used.

## Input

Exactly one of:

- **A Jira ticket key** (`ABC-1234`) — usable when Jira MCP tools are reachable. You may have Jira MCP access whether you are running locally or in a cloud agent; Step 1 checks.
- **The ticket description as text** — the summary, description, and acceptance criteria pasted into the conversation. This works whether or not Jira is reachable.

Optional: a base branch (default `master`).

A vague ask ("clean up the boards table", "make the landing page faster") is not a ticket. Ask for the key or the description and stop.

## Step 1: Environment gate

**Establish whether you can read Jira before you do anything else** — no exploration, no branch, no code, no partial start.

Probe for Jira MCP tools (for example `jira_batch_get_issues` / `jira_search_issues`, or an Atlassian MCP's issue-read tool). Do not assume either way from the environment's name or from a previous session; check. A probe that fails with an authentication error counts as unreachable.

| Input | Jira MCP reachable | Action |
| --- | --- | --- |
| Ticket key | yes | Fetch the issue, its acceptance criteria, and any comment that changes scope. Continue to Step 2. |
| Ticket key only | **no** | **STOP and ask.** See below. |
| Ticket description and key | yes | Use the description as given. Where it is ambiguous or leaves a gap, read the Jira ticket for more information. Continue to Step 2. |
| Ticket description and key | no | Use the description as given; anything it leaves unsettled goes under Open questions. Continue to Step 2. |
| Ticket description only | either | Use the description as given; anything it leaves unsettled goes under Open questions. Continue to Step 2. |

### The hard stop: no readable ticket

When you cannot read the ticket from Jira and no ticket description was given, **nothing else in this flow can substitute for reading it.** Tell the user plainly that Jira is not reachable from this session, ask them to paste the ticket's summary, description, and acceptance criteria (plus any comment that changes scope and any linked design), and end your turn. Resume at Step 1 once they reply.

All of these are forbidden, not merely discouraged:

- Guessing the ticket's content from its key, its project prefix, or the conversation around it.
- Inferring the scope from source, from tests, from branch names, or from git history.
- Starting the layer you believe is needed "while waiting" for the description.
- Asking a subagent to fetch the ticket. A subagent runs in your environment and has no access you lack.

A ticket you invented is not a smaller scope, it is a fabricated one, and every check downstream — the acceptance-criteria walk in Step 6 most of all — would then be confirming your own guess.

### Repo check

Once the ticket is readable, confirm the target package is TypeScript (a `tsconfig.json` and `.ts`/`.tsx` sources), uses pnpm (`pnpm-lock.yaml` or `pnpm-workspace.yaml` at the repo root), and splits code into `network/`, `hooks/`, and `components/`. If any of these is missing, stop and tell the user this skill does not fit the repo.

## Step 2: Write the brief

Write `.agents/tickets/{ticket}/brief.md` at the repo root using [references/brief-template.md](references/brief-template.md). Use the ticket key as `{ticket}` when you have one, otherwise a kebab-case slug of the summary.

This file exists because **a subagent starts with no context, and the brief — not Jira — is its scope.** A subagent never reads Jira, even when it has access; anything the brief needs from the ticket, you put there. The brief is the single contract all three layers read, and it is what makes the "work list" each layer skill asks for concrete. Write it before dispatching anything.

It is a **working artifact with a defined end**: Step 8 deletes it. Write it to be used, not to be kept.

**Never commit `.agents/tickets/`.** Before writing the brief, run `git check-ignore -q .agents/tickets/x` from the repo root. If the path is not ignored, add `.agents/tickets/` to the file `git rev-parse --git-path info/exclude` prints (in a linked worktree `.git` is a file, so never write to `.git/info/exclude` directly; local only — do not edit the repo's `.gitignore` as part of this ticket). Never force-add anything under that path. If it does get committed, remove it from the commit rather than deleting it in a follow-up: a brief in the history is the stale copy of a ticket that Step 8 exists to prevent.

Two rules govern what goes in it:

- **Record only what the ticket says and what you verified in the code.** Never invent an acceptance criterion, a copy string, a permission rule, or an endpoint.
- **Unknowns are written down, not resolved by you.** List them under Open questions and settle them with the user before dispatching. A subagent handed an ambiguous brief will pick an interpretation, and nothing downstream will flag it.

## Step 3: Scope the layers

Find the package (`app/` or `packages/{name}/`) the ticket touches, read its `network/`, `hooks/`, and `components/` (see `ts-standards-base` — Package layout, including when work belongs in a feature folder), and decide which of the three layers the ticket actually needs. Write a work list per layer into the brief, using the path where each change belongs (`ts-standards-base` — Path ownership).

A layer with no work is **skipped explicitly**, and the brief says so. Do not invent work to give a layer something to do; a ticket that only changes a label touches one layer.

Order is fixed and not a preference: **network → hooks → react.** Each layer consumes the one below it, so a hooks subagent must find real network functions rather than planned ones.

Work that no layer skill owns — pure `utils/` helpers and app wiring (`app/src/routes/`, `app/src/loaders/`, `app/src/server/`, `app/server/`) — follows `ts-standards-base`. Put it in the work list of the layer that first consumes it, and name `ts-standards-base` as its standard.

### Step 3b — Blocked prerequisites

If the ticket **cannot proceed** without work that is **not** in the brief (missing endpoint, hook, shared package API, or unrelated layer):

1. Record each gap under **Out of scope** in the brief — do not add it to the layer work lists to widen this ticket.
2. Report the gaps to the user.
3. **Stop before Step 4** unless the user confirms proceeding with the in-scope subset only.

Do **not** implement prerequisites yourself to unblock dispatch. In-scope layer work still goes to subagents in Step 4 once prerequisites are satisfied or explicitly deferred.

## Step 4: Dispatch the layer subagents

**Work on a ticket branch.** Before the first dispatch, check the current branch. If you are on the base branch, or on a branch that holds other work, create a branch for this ticket from the up-to-date base: `git fetch origin {base}` then `git switch -c {ticket-key}-{short-slug} origin/{base}` (lowercase key, for example `brd-210-archive-board`). If you are already on a branch for this ticket, stay on it. If the working tree has uncommitted changes that are not this ticket's, stop and ask rather than carrying them over. Never commit ticket work to the base branch.

One subagent per layer, **sequentially**, using the `scoped-ts-implementation-coder-subagent` agent. Wait for each to finish before dispatching the next.

**Finding the agent.** When the skill is installed from a plugin, the agent may be registered under a namespace (for example `<plugin>:scoped-ts-implementation-coder-subagent`). Use whichever registered agent type ends in `scoped-ts-implementation-coder-subagent`. If none is registered but your tool has subagents, dispatch a general-purpose subagent and give it `agents/scoped-ts-implementation-coder-subagent.md` from this skill's directory as its instructions. Only when your tool has no subagents at all, follow the Portability note above.

| Step | Layer | Skill passed |
| --- | --- | --- |
| 4a | Network | `ts-standards-network` |
| 4b | Hooks | `ts-standards-hooks` |
| 4c | React | `ts-standards-react` — the subagent tries the Unify MCP first; when it is unreachable, it follows that skill's fallback (existing Unify usages in the codebase, and stop when the component cannot be found) |

Every dispatch passes:

- The ticket id and the **brief path**, named as the layer's work list.
- The layer's skill from the table. `ts-standards-base` is read by the subagent whether or not you name it.
- The validation commands: the skill's own Validation section, plus `pnpm format`, `pnpm lint:fix`, `pnpm typecheck`, and `pnpm --filter <pkg> test:unit --coverage` for each package touched (use the repo's own script names when they differ).
- The layers already built, so it consumes them rather than reaching past them.

**A layer never fills or works around a gap in another layer.** When a subagent reports missing functionality that an earlier layer owns:

- If it is on the brief, re-dispatch that earlier layer's subagent with the missing item. Wait for it to pass validation, then re-dispatch the layer that found the gap.
- If it is not on the brief, handle it as a blocked prerequisite (Step 3b).

If a subagent reports something its own layer is responsible for but cannot implement, stop and resolve it with the user; do not hand the next layer a hole to route around.

**Commit each layer once it passes validation**, before dispatching the next. Subagents never commit; you do. Stage the paths the layer changed by name (never `git add -A`, never anything under `.agents/tickets/`), and write one commit per layer describing what it adds. A re-dispatched layer gets its own follow-up commit. The working tree must be clean before Step 5.

**Bound each layer at three rounds.** If a layer has not passed its validation on the third attempt, stop and escalate with the outstanding failures rather than starting a fourth. Three rounds without convergence usually means the brief asks for something the layer below cannot support, and looping does not fix that.

**No reviewer subagent.** Verification in this flow is Step 6 — the pre-push checklist plus scope and acceptance-criteria walks.

## Step 5: Update with the base branch

Fetch and merge the base branch, **master** by default or what the user named, so the branch is up to date:

```
git fetch origin {base}
git merge origin/{base}
```

Do not rebase. An explicit merge commit makes it easy to audit the history of the branch and verify that it has been updated. Run `pnpm install` afterwards: the base branch may have added dependencies that otherwise fail lint or build. This comes before Step 6 so that verification runs against the code as it will merge, and while the brief still exists.

## Step 6: Verify

Run the pre-push checklist from the repo's `AGENTS.md`, in order. When a check fails, or a layer's tests fall short of the Tests section of `ts-standards-base`, re-dispatch the owning layer's subagent rather than fixing it yourself.

```
pnpm format
pnpm lint:fix
pnpm typecheck
pnpm --filter <pkg> test:unit --coverage   # each package touched
```

Then two checks that the commands cannot make for you:

- **Scope.** `git diff --name-only origin/{base}...HEAD`, using the base branch from Step 5. Every changed file must trace to a work item in the brief. Anything else is either reverted or added to the brief with the user's agreement — silently widening the diff is how a ticket becomes a refactor. `.agents/tickets/` appearing in that list at all means it was force-added against the rule in Step 2, not a scope question: remove it from the commit.
- **Acceptance criteria.** Walk them one at a time and cite `path:line` for each. A criterion you cannot cite is not done, however finished the code looks.

Commit anything this step changes — formatter or lint fixes, and the work of any re-dispatched layer — the same way as in Step 4, so the scope diff and the push in Step 9 include it. Re-run the scope check after committing.

Do not report the ticket as complete while any check is failing, skipped, or unrun, or while the working tree has uncommitted changes.

## Step 7: Report

- What changed per layer, with a file inventory.
- Each acceptance criterion and its `path:line` citation.
- Anything you declined as out of scope, and why.
- Any open question that is still open.

## Step 8: Delete the brief

Delete `.agents/tickets/{ticket}/brief.md`, and remove `.agents/tickets/{ticket}/` if nothing else is in it. Confirm with `ls .agents/tickets/` that the ticket's directory is gone. Plain `git status` cannot confirm this, because it does not list ignored files.

Delete only once all of these hold:

- Every check in Step 6 passed.
- The Step 7 report is written.
- No layer has outstanding work and no open question is unresolved.

**Until then the brief stays.** It is the only recovery document if this flow is interrupted, and a subagent re-dispatched after a restart reads it to pick the work back up. Deleting early strands the next dispatch.

## Step 9: Pull request

When a pull request is opened for the ticket:

1. **Body:** use a PR-description skill when one is available (for example `draft-pr` or `pr-description-sync`, or the repo's own), filling the repo's `.github/PULL_REQUEST_TEMPLATE.md` when it has one.
2. **Title:** include the Jira key when one was provided. Never invent one.
3. **Head branch:** the ticket branch from Step 4, never the base branch. Push it first (`git push -u origin HEAD` when it is not on the remote yet).
4. **Base branch:** the base from Step 5.
5. **Create or update as a draft.**

If a PR already exists for this branch, refresh the description before reporting the ticket ready for review.

## Non-negotiables

- **The standards are the `ts-standards-*` skills.** This flow points at them; it never restates or overrides them.
- **The brief is the scope.** Both the subagents' work lists and Step 6's scope check come from it. It does not grow without the user agreeing to the growth.
- **The brief is temporary and never committed.** Step 8 deletes it, and the ticket is not finished while it is still on disk. `.agents/tickets/` belongs in no commit, no branch, and no pull request.
- **Never fabricate ticket content.** Not the acceptance criteria, not the copy, not the endpoint.
- **No readable ticket is a full stop.** When Jira is unreachable and no description was given, ask the user for the ticket details rather than guessing — before any exploration, brief, or subagent dispatch. Subagents never make this check; they only ever receive a brief built from a ticket you read.
- **Layers run network → hooks → react, one subagent each,** and a later layer never fills or patches around an earlier one's gap — the earlier layer is re-dispatched.
- **Stay inside this ticket.** Adjacent problems get recorded under **Out of scope** and reported — do not fix them in this flow.
- **Ticket work lands on a ticket branch.** Never commit to or open a PR from the base branch.
- **In-scope layers delegate to subagents.** Network, hooks, and React work in the brief still dispatch to `scoped-ts-implementation-coder-subagent` — minimal scope does not mean implementing layers yourself.
