# Repo config: `.claude/pr-browser-qa.yml`

Optional. A repo commits it so each QA run doesn't rediscover how to install, serve and sign in. The skill reads it from the **base branch** (`git show "origin/<base>:.claude/pr-browser-qa.yml"`), never from the PR head. Every key is optional; anything missing is discovered from the repo's docs.

```yaml
# The app URL the tester opens, and the environment name for the comment's first line.
app_url: http://localhost:4300
environment: local dev server against the dev environment

# Run from the worktree root, in order, after the worktree is created.
install:
  - pnpm install --frozen-lockfile
  - pnpm run codegen

# Started from the worktree (cwd is relative to it). ready_url is polled until it responds.
dev_servers:
  - name: web
    command: pnpm dev
    cwd: .
    ready_url: http://localhost:4300
  - name: api-proxy
    command: pnpm run proxy
    cwd: tools/proxy
    ready_url: http://localhost:4301/health

sign_in:
  # Local mode: shown to the user at the sign-in pause.
  hint: Sign in to the dev environment as a test user with the Workspace Admin role.
  # How the tester tells the session is still valid.
  signed_in_check: the account menu button is visible
  login_url_pattern: /login
  # Cloud mode: env var names (never values) for the test account, and the login page.
  cloud:
    login_url: http://localhost:4300/login
    username_env: QA_TEST_USER
    password_env: QA_TEST_PASSWORD

# Defaults for the optional checks (see optional-checks.md). The plan can still turn them on for a PR.
checks:
  a11y: true
  viewports:
    - { name: desktop, width: 1440, height: 900 }
    - { name: narrow, width: 390, height: 844 }
  color_schemes: [light, dark]
```

## How each step uses it

| Key | Step |
|---|---|
| `install` | 4. Worktree: run instead of reading the docs |
| `dev_servers` | 6. Dev servers: the commands shown and started |
| `app_url` | 6–9: the readiness check, the browser start URL, the tester's URL |
| `environment` | 9. The tester's brief, for the comment's first line |
| `sign_in.hint`, `signed_in_check`, `login_url_pattern` | 5. Plan's signed-in check; 8. Sign-in pause |
| `sign_in.cloud` | Cloud mode's automated sign-in (`cloud-mode.md`) |
| `checks` | 5. Plan's optional checks |

## When it's missing

Discover each value as the steps describe. At the end of the run, offer a config file with the values this run used, for the user to review and commit. Never commit it yourself.
