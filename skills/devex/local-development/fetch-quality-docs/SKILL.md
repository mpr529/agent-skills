---
name: fetch-quality-docs
description: >-
  Fetch and read Workiva's internal QE documentation from quality.workiva.dev.
  Use whenever the user asks about Playwright testing at Workiva, references a
  quality.workiva.dev URL, asks about Playwright test utilities or page objects,
  CI test image setup, the playwright-image-builder GitHub Action, creating or
  publishing Playwright test utility packages, @workiva/playwright-utils, or
  Workiva-specific Playwright patterns. Also use when the user mentions
  functional testing setup, signal tests, or Playwright Docker images at
  Workiva, even if they don't mention quality docs directly.
metadata:
  owner: wesleybalvanz-wf
  version: "1.0.0"
---

# Fetch Quality Docs

Workiva's internal QE documentation lives at `quality.workiva.dev`. It is a
VitePress site deployed as GitHub Pages from the private repo
**Workiva/quality_docs**. The site is not reachable via HTTP — access it by
downloading the latest build artifact from GitHub Actions.

These docs contain Workiva-specific guidance that goes beyond general Playwright
knowledge: internal Docker image registries, Workiva npm package conventions,
CI pipeline integration, and shared utility APIs.

## How to fetch content

Run the bundled fetch script using its full path (the skill's base directory
is shown in the system message when this skill loads):

```bash
QUALITY_DOCS_DIR=$(bash <this-skill-directory>/scripts/fetch-docs.sh)
```

Replace `<this-skill-directory>` with the actual base directory path shown
above. The script downloads the latest github-pages artifact, extracts it, and
prints the extraction directory. If `QUALITY_DOCS_DIR` is already set and
valid, the script reuses it without re-downloading.

After fetching, read the page you need:

```bash
cat "$QUALITY_DOCS_DIR/playwright/test-utility.md"
```

## Topic-to-page map

Pick the right page based on what the user is asking about:

| User is asking about... | Page to read |
|---|---|
| Playwright overview at Workiva, which framework to use, the decision record | `playwright.md` |
| Building/publishing a test utility package, page objects, `@workiva/*-test` packages, package.json setup, tsconfig for utilities | `playwright/test-utility.md` |
| Available shared utilities, `@workiva/playwright-utils`, accessibility helpers, PDF comparison, Datadog reporter, what functions exist | `playwright/utilities/test-utilities.md` |
| Docker images for CI, `playwright-image-builder`, browser binaries, signal test images, `docker.workiva.net` | `playwright/image-builder.md` |
| Recent QE updates, what's new | `latest-updates.md` |

When unsure which page is relevant, list all available pages:

```bash
find "$QUALITY_DOCS_DIR" -name "*.md" | sort
```

## URL-to-path mapping

When the user provides a `quality.workiva.dev` URL, strip the domain and
replace `.html` with `.md`.

**Example:**
`quality.workiva.dev/playwright/test-utility.html` -> `playwright/test-utility.md`

## Prerequisites

- `gh` CLI must be authenticated (`gh auth status`)
- The user needs access to the Workiva/quality_docs repository
