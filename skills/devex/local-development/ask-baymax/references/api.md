# Baymax dev REST API (distilled)

Origin: Slack canvas F0CH9S95RT3, last synced from the Slack canvas 2026-11-13. This file holds everything the skill needs, so users need no canvas access. Re-check the canvas if behavior seems to have drifted.

Base URL (dev): `https://h.wk-dev.wdesk.org/s/baymax`. Endpoints live under `/api/v1`. Override with `--base-url` or `BAYMAX_BASE_URL`.

## Authentication

1. `POST /api/v1/auth/initiate` with `{"email": "you@example.com"}`. Baymax DMs a pairing code like `XXXX-XXXX-XXXXX` in Slack.
   - The response is identical whether or not the email exists. If no DM arrives, the email is probably wrong.
   - Rate limit: about 1 request per minute (5 per minute per IP).
2. `POST /api/v1/auth/verify` with `{"code": "XXXX-XXXX-XXXXX"}` returns `{"token": "..."}`.
   - The code is single use. An empty token means the code was wrong or already used; request a new one.
3. The token is a session good for about 30 days. Store it under `umask 077` in a mode-600 file. Never put it in a repo, chat or shell history.

## Ask

`POST /api/v1/ask` with header `Authorization: Bearer <token>` and body `{"query": "..."}`.

Follow-ups add `thread_context`, a list of `{"role": "user"|"assistant", "content": "..."}` objects.

Response keys: `query_id`, `response.format`, `response.text`, `model`, `tools_used`, `stop_reason`. `response.text` is standard Markdown, not Slack formatting.

## Limits

- Request body: 64 KB.
- `query`: 16,000 characters.
- `thread_context`: 50 items, 48,000 characters total.
- Run time is cut off at 240 s (`stop_reason: "deadline"`); use a client timeout of at least 270 s.
- 4 in-flight requests per user, 10 globally.
- Long tool chains can stop early (20 tool rounds max); split big questions.
- Answers are limited to what your role can access; there is no way to widen it.

## Status codes

- 401: token missing, expired or revoked. Repeat initiate and verify.
- 403: the token has no linked Slack identity (for example a machine token). Use a session token from initiate and verify.
- 429: busy, a concurrency cap was hit. Back off and retry.
- 503: pod not ready, shutting down, or model rate limited. Retry after a few seconds.

## READ-ONLY prefix

Prepend this text, verbatim, to every query unless the user explicitly wants write actions:

```
READ-ONLY TASK: do not post, create, edit or react to anything.
```

## Logout

`DELETE /api/v1/auth/logout` with the bearer token, then remove the local token file.

## curl reference

The script `scripts/baymax_ask.py` does all of this; these are for debugging only.

```bash
BASE=https://h.wk-dev.wdesk.org/s/baymax
curl -sS -X POST "$BASE/api/v1/auth/initiate" -H 'Content-Type: application/json' -d '{"email":"you@example.com"}'
curl -sS -X POST "$BASE/api/v1/auth/verify"   -H 'Content-Type: application/json' -d '{"code":"XXXX-XXXX-XXXXX"}'
# put the token in a mode-600 file, then:
curl -sS -X POST "$BASE/api/v1/ask" -H "Authorization: Bearer $(cat ~/.baymax_token)" \
  -H 'Content-Type: application/json' --max-time 270 -d '{"query":"READ-ONLY TASK: do not post, create, edit or react to anything.\n\nYour question"}'
```

## Support

Ask in #support-baymax-bot.
