import hashlib
import hmac

from webhooks import config


def verify(sender, body, signature):
    """True when `signature` is the hex HMAC-SHA256 of `body` under the sender's shared secret."""
    secret = config.SECRETS.get(sender)
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
