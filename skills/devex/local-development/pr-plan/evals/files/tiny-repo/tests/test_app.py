import hashlib
import hmac
from unittest import mock

from webhooks import app as app_module, config


def sign(secret, body):
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_rejects_bad_signature():
    client = app_module.app.test_client()
    with mock.patch.dict(config.SECRETS, {"acme": "s3cret"}):
        assert client.post("/hooks/acme", data=b"{}", headers={"X-Signature": "nope"}).status_code == 401


def test_forwards_signed_hook():
    client = app_module.app.test_client()
    with mock.patch.dict(config.SECRETS, {"acme": "s3cret"}), \
            mock.patch.object(app_module.requests, "post") as post:
        post.return_value.status_code = 200
        r = client.post("/hooks/acme", data=b"{}", headers={"X-Signature": sign("s3cret", b"{}")})
        assert r.status_code == 202
