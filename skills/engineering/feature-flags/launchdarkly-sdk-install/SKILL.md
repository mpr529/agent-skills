---
name: launchdarkly-sdk-install
description: "Install and initialize the correct LaunchDarkly SDK during onboarding by running its steps in order: detect, plan, apply. Onboarding Step 4 is the first flag."
metadata:
  author: launchdarkly
  owner: ryanburgett-wk
  version: "0.1.0"
---

# LaunchDarkly SDK Install (onboarding)

Installs and initializes the right LaunchDarkly SDK for the user’s project by following **three steps in order**. **Do not** skip ahead to feature flags here—the parent LaunchDarkly onboarding (`launchdarkly-onboarding`) continues with **Step 4: First flag**.

**Credentials.** Never fetch, read, print, write, or ask for SDK keys, mobile keys, or client-side IDs. Never create, read, or edit `.env` or other secret files. The developer supplies these values through their own config. The one exception is names-only placeholders in `.env.example`.

## Prerequisites

- Project context from `launchdarkly-onboarding` **Step 1: Explore** (reuse it; only re-run deep detection if something is unclear)
- **SDK key / client-side ID / mobile key:** Needed when you reach Apply code changes (`launchdarkly-sdk-apply`) (env wiring). **Do not** ask the user for these during detect or plan. This skill never collects them; the developer supplies them through their own secret store or environment variable.

## Key types (summary)

| SDK Type    | Variable (logical)        | Source in LaunchDarkly        |
|-------------|---------------------------|-------------------------------|
| Server-side | `LAUNCHDARKLY_SDK_KEY`    | Environments → SDK key        |
| Client-side | Client-side ID (bundler-prefixed env names) | Environments → Client-side ID |
| Mobile      | `LAUNCHDARKLY_MOBILE_KEY` | Environments → Mobile key     |

**Never hardcode keys.** Full env rules and bundler tables: Apply code changes (`launchdarkly-sdk-apply`) Step 2.

## Workflow — run these steps in order

Execute **all three** unless the detect decision tree (`launchdarkly-sdk-detect`) short-circuits (e.g. skip to apply only). Each step may contain decision points — some **blocking** (marked `D<N> -- BLOCKING`, where you must call your structured question tool and wait for the user's response before continuing) and some **non-blocking** (where you present information and continue unless the user objects). Do NOT batch tool calls across blocking boundaries.

| Order | Step skill | Role |
|-------|----------------|------|
| 1 | Detect repository stack (`launchdarkly-sdk-detect`) | Language, package manager, monorepo target, entrypoint, existing LD usage |
| 2 | Generate integration plan (`launchdarkly-sdk-plan`) | SDK choice, files to change, env plan -- presented to user (non-blocking; see plan SKILL.md D6) |
| 3 | Apply code changes (`launchdarkly-sdk-apply`) | Install package(s), credential env var names (the developer sets the values), init code, compile check (**both** tracks when dual-SDK plan (`launchdarkly-sdk-plan`)) |

Shared references for all steps: SDK recipes (`references/sdk/recipes.md`), SDK snippets (`references/sdk/snippets`).

### After Step 3 completes

Continue with `launchdarkly-onboarding`:

- **Step 4:** First flag (`launchdarkly-onboarding`)

Do not add standalone “sample flag” evaluation in this skill unless the user explicitly needs a throwaway check; `launchdarkly-onboarding` creates the first flag in order.

## Guidelines

- Match existing codebase conventions for imports, config, and style.
- Prefer TypeScript in TypeScript projects.
- If the project uses a shared config layer, initialize LaunchDarkly there.
- Add placeholder variable names to `.env.example` when the project uses dotenv. Names only, no values.
- **Dependency scope:** Add only LaunchDarkly SDK package(s) from the recipe unless the user **explicitly approves** upgrading or adding other packages (Apply — Permission before changing other dependencies (`launchdarkly-sdk-apply`)).

## Edge cases

- **Multiple environments (e.g. Next.js server + client) or user asked for frontend + backend:** Use a **dual-SDK** plan (`launchdarkly-sdk-plan`) and apply (`launchdarkly-sdk-apply`) **both** packages and **both** inits—never summarize the second SDK as done without lockfile + entrypoint evidence.
- **Monorepo:** Integrate the package the user chose in `launchdarkly-onboarding`; stay within that subtree.
- **SDK already installed and initialized:** Onboarding may skip this handoff, see the **Edge Cases** in `launchdarkly-onboarding` and detect decision tree (`launchdarkly-sdk-detect`).
- **Unsupported or uncommon stack:** Use SDK recipes (`references/sdk/recipes.md`) and the [full SDK catalog](https://launchdarkly.com/docs/sdk).

## References

- Detect repository stack (`launchdarkly-sdk-detect`)
- Generate integration plan (`launchdarkly-sdk-plan`)
- Apply code changes (`launchdarkly-sdk-apply`)
- SDK recipes (`references/sdk/recipes.md`)
- SDK snippets (`references/sdk/snippets`)
- `launchdarkly-onboarding`
