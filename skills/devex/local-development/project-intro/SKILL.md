---
name: project-intro
description: Introduce the user to an unfamiliar project. Gives a concise description of what the project does, its tech stack, structure overview, and how to run things.
allowed-tools: Bash(ls:*), Bash(tree:*), Bash(git:*), Read, Glob, Grep, Agent
metadata:
  owner: scottnedderman-wk
  version: "1.0.0"
---

# Project Introduction

Give the user a concise, well-structured introduction to the project in the current working directory.

## Gathering Context

Use the following sources to understand the project. Read what exists — skip any that are missing:

1. **Package/project manifests**: `package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod`, `pom.xml`, `build.gradle`, `Gemfile`, `*.csproj`, etc.
2. **README**: `README.md` or `README.*` at the repo root
3. **Top-level directory structure**: `ls` the repo root and key subdirectories (src, lib, app, etc.)
4. **Config files**: Look for `tsconfig.json`, `webpack.config.*`, `vite.config.*`, `docker-compose.*`, `Dockerfile`, `.env.example`, `Makefile`, CI configs (`.github/workflows`, `.circleci`, etc.)
5. **Scripts section**: Check the `scripts` block in `package.json` or equivalent task runner config
6. **Entry points**: Identify main entry files (`index.ts`, `main.py`, `main.go`, `App.tsx`, etc.)

Do NOT read every file — skim broadly and read selectively. Use Glob and Grep to find things quickly. Use an Explore agent if the structure is non-obvious.

## Output Format

Present your findings in this structure:

### What This Project Does
A 2-3 sentence plain-language summary of the project's purpose. What problem does it solve? Who is it for?

### Tech Stack
A bulleted list of the key technologies, organized by category:
- **Language/Runtime**: e.g. TypeScript, Node.js 20
- **Framework**: e.g. Next.js 14, FastAPI
- **Database**: e.g. PostgreSQL via Prisma
- **Testing**: e.g. Jest, Playwright
- **Build/Tooling**: e.g. Vite, ESLint, Docker
- **Other notable deps**: anything important or unusual

Only include categories that apply. Keep it factual — versions where visible.

### Project Structure
A brief annotated tree of the top-level directories and what they contain. Example:

```
src/
  components/   — React UI components
  api/          — Backend API routes
  lib/          — Shared utilities
tests/          — Test suites
scripts/        — Build and deploy scripts
```

Go one level deep into the main source directory if it helps clarify the architecture. Don't list every file.

### How to Run

Provide the key commands for:
- **Install dependencies**: e.g. `npm install`
- **Run dev server**: e.g. `npm run dev`
- **Run tests**: e.g. `npm test`
- **Build for production**: e.g. `npm run build`
- **Other useful scripts**: linting, formatting, database setup, etc.

Only list commands that actually exist in the project config. Do not guess.

## Guidelines

- Be concise. This is an orientation, not documentation.
- Stick to facts found in the repo. Do not speculate about things you cannot verify.
- If something is unclear or the project is unusual, say so — don't paper over gaps.
- If the project is a monorepo, briefly describe the workspace structure and focus on the top-level organization.
