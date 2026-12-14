# hookrelay

Receives webhooks from partner systems at `POST /hooks/<sender>`, checks the
shared-secret signature (`webhooks/auth.py`) and forwards the payload to the
downstream ingest API (`webhooks/app.py`).

Run tests: `python3 -m pytest tests`
