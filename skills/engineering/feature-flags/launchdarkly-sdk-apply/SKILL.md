---
name: launchdarkly-sdk-apply
description: "Apply LaunchDarkly SDK onboarding: install dependency (or dual-SDK pair), reference credential env var names (the developer sets the values), wire init at entrypoint(s), verify compile. Last step of launchdarkly-sdk-install; onboarding continues afterward."
metadata:
  author: launchdarkly
  owner: ryanburgett-wk
  version: "0.1.0"
---

# Apply code changes (SDK install)

Execute the integration plan. Install the SDK(s) and add the minimal code needed to initialize **each** tracked surface.

This skill is step 3 of `launchdarkly-sdk-install`, **apply**. **Prior:** Generate integration plan (`launchdarkly-sdk-plan`). **Next:** parent onboarding Step 4, First flag (`launchdarkly-onboarding`).

**Dual SDK:** If the approved plan is **dual SDK** (plan: Dual SDK integrations (`launchdarkly-sdk-plan`)), you must complete Steps 1-3 **for both tracks** -- **two** packages in the manifest, **two** install commands run (or equivalent), **two** credential lines where needed, **two** inits in **different** entrypoints per recipe. **Do not** claim the second SDK is set up without performing its real install and init. If the plan only listed one track but the user asked for both, **stop** and return to plan (`launchdarkly-sdk-plan`) -- do not invent the second half from memory.

**Credentials:** This skill never fetches, reads, writes, or asks for an **SDK key, client-side ID, or mobile key**. The developer supplies each value through their own secret store or environment variable, and the code refers to it by name only. Do not ask about account status.

SDK reference files live in the `launchdarkly-sdk-install` skill. Locate it before reading them:

```bash
find_skill_dir() { for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/$1" ] && { echo "$b/$1"; return; }; done; }
SDK_DIR=$(find_skill_dir launchdarkly-sdk-install)   # empty = not installed
```

If `SDK_DIR` is empty, stop and tell the user that `launchdarkly-sdk-install` must be installed. Do not write SDK calls from memory.

**Credentials.** Never fetch, read, print, write, or ask for SDK keys, mobile keys, or client-side IDs. Never create, read, or edit `.env` or other secret files. The developer supplies these values through their own config. The one exception is names-only placeholders in `.env.example`.

## Step 1: Install the SDK dependency

Use the **exact** package or module name and install command from the SDK row you already matched in SDK recipes (`$SDK_DIR/references/sdk/recipes.md`), with the project's package manager. Do not copy a generic install line from elsewhere -- each recipe names the right artifact.

**Dual SDK:** Run the **install command for Track A**, then the **install command for Track B** (from the plan). Confirm **both** package names appear in `package.json` / `requirements.txt` / lockfile (or the correct package manifest for each language). Skipping the second install is **not** optional when the plan says dual.

After installation, verify the dependency appears in the lock file or dependency manifest (**all** LaunchDarkly packages from the plan).

### Permission before changing other dependencies

**Allowed without asking for extra permission (beyond normal repo-edit consent):** Installing **only** the LaunchDarkly SDK package(s) named in the recipe(s) for this integration (e.g. one server SDK, **or** the **exact server + client pair** listed in a dual-SDK plan -- **both** packages count as in-scope LD installs). Use the **minimum** install each recipe specifies (exact package names).

**Requires explicit user approval *before* you run any command or edit manifests:** Any change beyond that scope, including but not limited to:

- Upgrading, downgrading, pinning, or adding **non-LaunchDarkly** packages (peer-dependency "fixes," `npm install X@latest`, `yarn upgrade`, `pnpm update`, bumping React/Node types, transitive lockfile churn, etc.)
- Running **`npm audit fix`**, **bulk updates**, or **replacing** the project's package manager resolution strategy to satisfy the SDK
- Changing **engine** / **packageManager** fields, **resolutions** / **overrides**, or **workspaces** entries for reasons other than adding the LD artifact line

If the package manager reports peer conflicts or install failures:

**D8 -- BLOCKING:** Call your structured question tool now.
- question: "The install reported [specific error]. To fix this, I would need to [specific changes to non-LD packages]. Should I proceed with those additional changes?"
- options:
  - "Yes, make those changes"
  - "No, keep only the LaunchDarkly package -- I'll resolve conflicts myself"
  - "Show me the exact commands first"
- STOP. Do not write the question as text. Do not upgrade an older repo "to match the newest SDK's dependencies" silently. Do not continue until the user selects an option.

If the user **declines** broader changes: keep only the LD package addition if possible, document the conflict, and proceed with placeholders or manual steps.

## Step 2: Reference the credentials by name

**Never hardcode SDK keys, client-side IDs, or mobile keys in application source files.** Code refers to each one only through an environment variable name.

The agent never fetches, reads, writes, prints, or asks for these values. The developer sets each value in their own secret store or environment. Until the developer sets it, the app cannot connect to LaunchDarkly, and the summary to the user must say so.

### Variable names and where the developer finds each value

| SDK Type | Variable name (typical) | Where the developer finds the value |
|----------|-------------------------|-------------------------------------|
| Server-side | `LAUNCHDARKLY_SDK_KEY` | Environment → SDK key (LaunchDarkly UI) |
| Client-side | Logical / bundler-prefixed name (see below) | Environment → Client-side ID (LaunchDarkly UI) |
| Mobile | `LAUNCHDARKLY_MOBILE_KEY` | Environment → Mobile key (LaunchDarkly UI) |

**Client-side (browser) projects:** The LaunchDarkly value is still the Client-side ID. Code reads it through a name the bundler exposes to client code:

| Stack | Variable name | Read in code |
|-------|---------------|--------------|
| Create React App | `REACT_APP_LAUNCHDARKLY_CLIENT_SIDE_ID` | `process.env.REACT_APP_LAUNCHDARKLY_CLIENT_SIDE_ID` |
| Vite | `VITE_LAUNCHDARKLY_CLIENT_SIDE_ID` | `import.meta.env.VITE_LAUNCHDARKLY_CLIENT_SIDE_ID` |
| Next.js | `NEXT_PUBLIC_LAUNCHDARKLY_CLIENT_SIDE_ID` | `process.env.NEXT_PUBLIC_LAUNCHDARKLY_CLIENT_SIDE_ID` |

Other stacks may use different prefixes or plain `LAUNCHDARKLY_CLIENT_SIDE_ID` -- match what the project already uses for public env vars.

### Wiring the names

1. **Server-only:** reference `LAUNCHDARKLY_SDK_KEY`. **Client/browser:** reference the bundler-prefixed client-side ID name. **Full-stack or hybrid (e.g. Next.js, SSR + client):** reference both names when both SDKs are in use. **Mobile:** reference `LAUNCHDARKLY_MOBILE_KEY` when applicable.
2. Do not create, read, or edit `.env` files or any other secret file. If the project loads secrets from a config module or a hosted secrets store, follow the existing pattern there and reference the name.

## Step 3: Add SDK initialization code

Initialization shape **depends on which SDK was chosen** during detection and planning. This skill does not include copy-paste samples per SDK -- using the wrong snippet (e.g. React Web when the recipe is Node server) will mislead you.

**Source of truth (use in order, repeat per track when dual-SDK):**

1. **SDK recipes (`$SDK_DIR/references/sdk/recipes.md`)** -- the row for **this** track's SDK: install is Step 1 above; for init, follow the **SDK detail** / doc links listed there.
2. **SDK detail files** under `snippets/` (`$SDK_DIR/references/sdk/snippets`) (when linked from the recipe) -- curated links and, for many SDKs, a full onboarding sample aligned with that SDK.
3. **LaunchDarkly's official docs** for that SDK (URLs from the recipe or detail file) -- use their entrypoint and async patterns (e.g. React Web: [React Web SDK](https://launchdarkly.com/docs/sdk/client-side/react/react-web)).

Wire credentials using Step 2: server SDKs use `LAUNCHDARKLY_SDK_KEY`; client/browser SDKs use the client-side ID with the **bundler-prefixed** env names from Step 2 where applicable.

Add imports and init to the **application entrypoint** for **that** track (or the target package's entrypoint in a monorepo -- see Detect repository stack (`launchdarkly-sdk-detect`)). **Dual SDK:** server init goes in the **server** entrypoint from the plan; client/provider init goes in the **client** entrypoint -- **never** a single shared block that pretends to cover both unless the official docs for that stack explicitly prescribe one pattern for both.

### Key principles

1. **Import at the top** of the file with other imports
2. **Initialize early** in the application lifecycle **for that runtime** (Node server vs browser)
3. **Wait for initialization** before evaluating flags when the SDK supports it
4. **Handle errors** -- log failures but don't crash the application
5. **Match existing code style** -- same patterns (async/await, callbacks, modules CommonJS vs ESM) as the rest of the codebase
6. **Use the right pattern per surface** -- server-side init from the **server** recipe in server code; client/provider init from the **client** recipe in client code. **Do not** reuse one snippet for both tracks or skip the second track's init when the plan is dual-SDK.

## Step 4: Verify the code compiles

After making changes:

1. Run the project's build or compile step
2. Run the linter if one is configured
3. Fix any import errors or type issues **without** upgrading unrelated dependencies unless the user approved that scope ([Permission before changing other dependencies](#permission-before-changing-other-dependencies))

Do not proceed to the next step if the code doesn't compile.

---

**Upon completion:** return to `launchdarkly-onboarding` Step 4 (first flag). That step starts the dev server.
