"""Tests for the general-skill-creator eval review server (stdlib unittest, localhost only).

Run: python3 -m unittest discover -s tests/general-skill-creator   (from the repo root)
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from functools import partial
from http.server import HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent.parent / "skills" / "devex" / "local-development" / "general-skill-creator"
VIEWER = SKILL / "eval-viewer"
sys.path.insert(0, str(VIEWER))

import generate_review as gr  # noqa: E402

TOKEN = "test-token-123"


def make_workspace(root: Path) -> Path:
    ws = root / "ws"
    out = ws / "eval-0" / "with_skill" / "outputs"
    out.mkdir(parents=True)
    (out / "result.txt").write_text("hello")
    (ws / "eval-0" / "eval_metadata.json").write_text(json.dumps({"prompt": "do it", "eval_id": 0}))
    return ws.resolve()


class ReviewServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.ws = make_workspace(self.root)
        self.feedback = self.ws / "feedback.json"
        handler = partial(gr.ReviewHandler, self.ws, "demo", self.feedback, {}, None, TOKEN)
        self.server = HTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        self.host = f"127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers={"Host": self.host, **(headers or {})})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def api_headers(self, **extra):
        return {gr.TOKEN_HEADER: TOKEN, "Content-Type": "application/json", **extra}

    def post(self, payload, headers):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return self.request("POST", "/api/feedback", body, headers)

    def test_page_embeds_token_and_outputs(self):
        status, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(TOKEN.encode(), data)
        self.assertIn(b"result.txt", data)

    def test_page_rejects_foreign_host(self):
        status, _ = self.request("GET", "/", headers={"Host": f"evil.example:{self.port}"})
        self.assertEqual(status, 403)

    def test_localhost_host_is_allowed(self):
        status, _ = self.request("GET", "/", headers={"Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200)

    def test_get_feedback_requires_token(self):
        self.assertEqual(self.request("GET", "/api/feedback")[0], 403)
        status, data = self.request("GET", "/api/feedback", headers={gr.TOKEN_HEADER: TOKEN})
        self.assertEqual((status, data), (200, b"{}"))

    def test_post_requires_token(self):
        status, _ = self.post({"reviews": []}, {"Content-Type": "application/json"})
        self.assertEqual(status, 403)
        status, _ = self.post({"reviews": []}, self.api_headers(**{gr.TOKEN_HEADER: "wrong"}))
        self.assertEqual(status, 403)
        self.assertFalse(self.feedback.exists())

    def test_post_rejects_foreign_origin_and_host(self):
        status, _ = self.post({"reviews": []}, self.api_headers(Origin="https://evil.example"))
        self.assertEqual(status, 403)
        status, _ = self.post({"reviews": []}, self.api_headers(Host=f"evil.example:{self.port}"))
        self.assertEqual(status, 403)
        self.assertFalse(self.feedback.exists())

    def test_post_rejects_wrong_content_type(self):
        status, _ = self.post({"reviews": []}, self.api_headers(**{"Content-Type": "text/plain"}))
        self.assertEqual(status, 415)

    def test_post_rejects_oversized_body(self):
        headers = self.api_headers(**{"Content-Length": str(gr.MAX_FEEDBACK_BYTES + 1)})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", "/api/feedback", skip_host=True)
        for key, value in {"Host": self.host, **headers}.items():
            conn.putheader(key, value)
        conn.endheaders()
        status = conn.getresponse().status
        conn.close()
        self.assertEqual(status, 413)

    def test_post_rejects_invalid_payload(self):
        self.assertEqual(self.post(b"not json", self.api_headers())[0], 400)
        self.assertEqual(self.post({"no": "reviews"}, self.api_headers())[0], 400)

    def test_valid_post_saves_feedback(self):
        payload = {"reviews": [{"run_id": "r", "feedback": "good"}], "status": "complete"}
        status, _ = self.post(payload, self.api_headers(Origin=f"http://{self.host}"))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(self.feedback.read_text()), payload)

    def test_post_refuses_symlinked_feedback_file(self):
        target = self.root / "outside.txt"
        target.write_text("original")
        self.feedback.symlink_to(target)
        status, _ = self.post({"reviews": []}, self.api_headers())
        self.assertEqual(status, 409)
        self.assertEqual(target.read_text(), "original")
        status, data = self.request("GET", "/api/feedback", headers={gr.TOKEN_HEADER: TOKEN})
        self.assertEqual((status, data), (200, b"{}"))


class SymlinkContainmentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.ws = make_workspace(self.root)
        self.outside = self.root / "outside"
        (self.outside / "run" / "outputs").mkdir(parents=True)
        self.secret = self.outside / "creds.txt"
        self.secret.write_text("SECRET")
        (self.outside / "run" / "outputs" / "leak.txt").write_text("SECRET")

    def tearDown(self):
        self.tmp.cleanup()

    def all_text(self, runs):
        return json.dumps(runs)

    def test_symlinked_output_file_is_not_embedded(self):
        (self.ws / "eval-0" / "with_skill" / "outputs" / "creds.txt").symlink_to(self.secret)
        runs = gr.find_runs(self.ws)
        self.assertEqual(len(runs), 1)
        names = {o["name"]: o["type"] for o in runs[0]["outputs"]}
        self.assertEqual(names, {"result.txt": "text", "creds.txt": "error"})
        self.assertNotIn("SECRET", self.all_text(runs))

    def test_symlinked_run_and_outputs_dirs_are_skipped(self):
        (self.ws / "linked-run").symlink_to(self.outside / "run")
        other = self.ws / "eval-1" / "with_skill"
        other.mkdir(parents=True)
        (other / "outputs").symlink_to(self.outside / "run" / "outputs")
        runs = gr.find_runs(self.ws)
        self.assertEqual([r["id"] for r in runs], ["eval-0-with_skill"])
        self.assertNotIn("SECRET", self.all_text(runs))

    def test_symlinked_metadata_and_grading_are_ignored(self):
        run = self.ws / "eval-0" / "with_skill"
        (run / "grading.json").symlink_to(self.secret)
        (run / "transcript.md").symlink_to(self.secret)
        meta = self.ws / "eval-0" / "eval_metadata.json"
        meta.unlink()
        meta.symlink_to(self.secret)
        runs = gr.find_runs(self.ws)
        self.assertIsNone(runs[0]["grading"])
        self.assertEqual(runs[0]["prompt"], "(No prompt found)")

    def test_embed_file_refuses_paths_outside_root(self):
        self.assertEqual(gr.embed_file(self.secret, self.ws)["type"], "error")
        self.assertEqual(gr.embed_file(self.secret)["content"], "SECRET")

    def test_build_run_outside_root_returns_none(self):
        self.assertIsNone(gr.build_run(self.ws, self.outside / "run"))

    def test_previous_feedback_symlink_is_ignored(self):
        (self.ws / "feedback.json").symlink_to(self.secret)
        previous = gr.load_previous_iteration(self.ws)
        self.assertEqual(previous["eval-0-with_skill"]["feedback"], "")


class ViewerUrlFileTest(unittest.TestCase):
    def test_busy_port_url_is_written_to_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = make_workspace(Path(tmp))
            busy = socket.socket()
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            busy_port = busy.getsockname()[1]
            env = {**os.environ, "BROWSER": "true"}
            proc = subprocess.Popen(
                [sys.executable, str(VIEWER / "generate_review.py"), str(ws), "--port", str(busy_port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env,
            )
            try:
                url_file = ws / gr.URL_FILE_NAME
                url = ""
                deadline = time.time() + 15
                while not url.endswith("\n") and time.time() < deadline:
                    time.sleep(0.1)
                    url = url_file.read_text() if url_file.exists() else ""
                url = url.strip()
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                port = int(url.rsplit(":", 1)[1])
                self.assertNotEqual(port, busy_port)
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request("GET", "/")
                self.assertEqual(conn.getresponse().status, 200)
                conn.close()
            finally:
                proc.terminate()
                proc.communicate(timeout=10)
                busy.close()


if __name__ == "__main__":
    unittest.main()
