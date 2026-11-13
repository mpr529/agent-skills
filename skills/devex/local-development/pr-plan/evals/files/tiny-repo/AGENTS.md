# Agent notes for hookrelay
- Keep `webhooks/app.py` thin; helpers go in their own module under `webhooks/`.
- Every behavior change needs a test in `tests/`.
- Config comes from environment variables read in `webhooks/config.py`.
