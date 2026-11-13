import requests
from flask import Flask, abort, request

from webhooks import auth, config

app = Flask(__name__)


@app.post("/hooks/<sender>")
def receive(sender):
    body = request.get_data()
    if not auth.verify(sender, body, request.headers.get("X-Signature")):
        abort(401)
    resp = requests.post(config.DOWNSTREAM_URL, data=body, headers={"X-Sender": sender}, timeout=5)
    if resp.status_code >= 500:
        abort(502, description="downstream recieved the hook but failed")
    return {"forwarded": True}, 202
