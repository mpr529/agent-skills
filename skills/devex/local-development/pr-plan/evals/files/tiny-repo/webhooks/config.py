import os

DOWNSTREAM_URL = os.environ.get("HOOKRELAY_DOWNSTREAM_URL", "http://localhost:9000/ingest")
SECRETS = dict(
    item.split("=", 1) for item in os.environ.get("HOOKRELAY_SECRETS", "").split(",") if "=" in item
)
