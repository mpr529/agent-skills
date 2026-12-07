#!/usr/bin/env python3
"""Subprocess tests for review_payload.py assemble, verify, and link subcommands."""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Honours GUIDED_REVIEW_SKILL so this suite -- which check.py's F14 runs as a
# subprocess -- actually exercises a mutated skill copy when one is pointed at,
# rather than always testing the real repo's script regardless of the override.
SKILL = Path(os.environ.get("GUIDED_REVIEW_SKILL",
                            HERE.parents[1] / "skills" / "devex" / "local-development" / "guided-review")).resolve()
SCRIPT = SKILL / "scripts" / "review_payload.py"
# Every call is a fast local script run (the whole suite takes seconds); a hang is a bug.
SUBPROCESS_TIMEOUT = 60
COMMIT_ID = "a" * 40
WATERMARK_IDENTITY = {
    "github_user": "tomdeering",
    "skill": "guided-review",
    "tool": "Cursor",
    "model_selection": "Auto",
    "model": "Opus 5.5",
}


def _load_review_payload_module():
    """Load review_payload.py as a module for direct (non-subprocess) calls.

    The CLI's own `--mode` argparse `choices` already rejects an invalid string
    before either `assemble` or `verify`'s body runs -- so a subprocess test can
    never reach their own internal defenses. These direct calls do, honouring
    `GUIDED_REVIEW_SKILL` the same way the subprocess helpers above do.
    """
    spec = importlib.util.spec_from_file_location(
        "review_payload_under_test", SCRIPT,
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _watermark_identity_args(identity=None):
    identity = identity or WATERMARK_IDENTITY
    args = [
        "--github-user", identity["github_user"],
        "--skill", identity["skill"],
    ]
    if identity.get("tool"):
        args.extend(["--tool", identity["tool"]])
    if identity.get("model_selection"):
        args.extend(["--model-selection", identity["model_selection"]])
    if identity.get("model"):
        args.extend(["--model", identity["model"]])
    return args


def _wt(module, body, **kwargs):
    """watermark_text with the required harness/model defaulted.

    A test names a field only when it is the thing under test; the stamper
    itself refuses to run without all of them.
    """
    defaults = {
        "tool": WATERMARK_IDENTITY["tool"],
        "model": WATERMARK_IDENTITY["model"],
    }
    return module.watermark_text(body, **{**defaults, **kwargs})


def stamp_test_watermark(body, identity=None):
    """Stamp valid fixtures with production watermark_text."""
    module = _load_review_payload_module()
    identity = identity or WATERMARK_IDENTITY
    kwargs = {
        "github_user": identity["github_user"],
        "skill": identity["skill"],
    }
    if identity.get("tool"):
        kwargs["tool"] = identity["tool"]
    if identity.get("model_selection"):
        kwargs["model_selection"] = identity["model_selection"]
    if identity.get("model"):
        kwargs["model"] = identity["model"]
    return module.watermark_text(body, **kwargs)


def write_payload(
    payload_path,
    body,
    *,
    event="COMMENT",
    commit_id=COMMIT_ID,
    comments=None,
    watermark=True,
):
    if watermark:
        if isinstance(body, str) and body.strip():
            body = stamp_test_watermark(body)
        comments = [
            {**comment, "body": stamp_test_watermark(comment["body"])}
            if isinstance(comment.get("body"), str) and comment["body"].strip()
            else comment
            for comment in (comments if comments is not None else [])
        ]
    payload = {
        "event": event,
        "commit_id": commit_id,
        "body": body,
        "comments": comments if comments is not None else [],
    }
    payload_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def build_auto_signoffs_body(*aspects):
    rows = "\n".join(
        f"| {aspect} | **WITHHELD — auto mode (informational)** |"
        for aspect in aspects
    )
    return f"| Aspect | Status |\n|---|---|\n{rows}\n"


def build_signoffs_body(
    *,
    post_code=False,
    post_qa=False,
    post_security=False,
    code_consent="no",
    qa_consent="no",
    security_consent="no",
    extra="",
):
    rows = []
    if post_code:
        if code_consent == "yes":
            rows.append(("Code review", "**GRANTED** — approved"))
        else:
            rows.append(("Code review", "**WITHHELD — TD-001 blocks approval**"))
    if post_qa:
        if qa_consent == "yes":
            rows.append(("QA", "**GRANTED** — QA +1"))
        else:
            rows.append(("QA", "**WITHHELD — tests pending**"))
    if post_security:
        if security_consent == "yes":
            rows.append(("Security review", "**GRANTED** — security +1"))
        else:
            rows.append(("Security review", "**WITHHELD — not a trained security reviewer**"))

    if rows:
        lines = ["| Aspect | Status |", "|---|---|"]
        lines.extend(f"| {aspect} | {status} |" for aspect, status in rows)
        body = "\n".join(lines) + "\n"
        # B22: a withheld row may name only findings the review carries.
        if post_code and code_consent != "yes":
            body += "\n🔴 **TD-001 · Finding(CR):** Return early when the input is empty.\n"
    else:
        body = "Findings reviewed.\n"
    if extra:
        body += ("\n" if body else "") + extra
    if not body.endswith("\n"):
        body += "\n"
    return body


def run_verify(
    payload_path,
    *,
    code_consent="no",
    qa_consent="no",
    security_consent="no",
    post_code="no",
    post_qa="no",
    post_security="no",
    allow_reference=None,
    mode="guided",
    on_page_id=None,
):
    cmd = [
        sys.executable,
        str(SCRIPT),
        "verify",
        "--payload",
        str(payload_path),
        "--code-consent",
        code_consent,
        "--qa-consent",
        qa_consent,
        "--security-consent",
        security_consent,
        "--post-code",
        post_code,
        "--post-qa",
        post_qa,
        "--post-security",
        post_security,
        "--mode",
        mode,
    ]
    for reference in allow_reference or []:
        cmd.extend(["--allow-reference", reference])
    for ident in on_page_id or []:
        cmd.extend(["--on-page-id", ident])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)


def run_link(body_path, links_path, output_path, allow_unlinked=None, identifiers=None):
    cmd = [
        sys.executable,
        str(SCRIPT),
        "link",
        "--body",
        str(body_path),
        "--links",
        str(links_path),
        "--output",
        str(output_path),
    ]
    for identifier in allow_unlinked or []:
        cmd.extend(["--allow-unlinked", identifier])
    for identifier in identifiers or []:
        cmd.extend(["--identifier", identifier])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)


def run_check_anchors(diff_path, comments_path):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "check-anchors",
            "--diff",
            str(diff_path),
            "--comments",
            str(comments_path),
        ],
        capture_output=True,
        text=True,
        timeout=SUBPROCESS_TIMEOUT,
    )


def run_link_from_comments(
    body_path,
    output_path,
    *,
    from_comments=None,
    links_path=None,
    review_id=None,
    allow_unlinked=None,
    identifiers=None,
):
    cmd = [
        sys.executable,
        str(SCRIPT),
        "link",
        "--body",
        str(body_path),
        "--output",
        str(output_path),
    ]
    if links_path is not None:
        cmd.extend(["--links", str(links_path)])
    if from_comments is not None:
        cmd.extend(["--from-comments", str(from_comments)])
    if review_id is not None:
        cmd.extend(["--review-id", str(review_id)])
    for identifier in allow_unlinked or []:
        cmd.extend(["--allow-unlinked", identifier])
    for identifier in identifiers or []:
        cmd.extend(["--identifier", identifier])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)


def run_assemble(
    body_path,
    comments_path,
    output_path,
    event="COMMENT",
    commit_id=COMMIT_ID,
    mode="guided",
):
    cmd = [
        sys.executable,
        str(SCRIPT),
        "assemble",
        "--body",
        str(body_path),
        "--comments",
        str(comments_path),
        "--event",
        event,
        "--commit-id",
        commit_id,
        "--output",
        str(output_path),
        "--mode",
        mode,
    ]
    cmd.extend(_watermark_identity_args())
    return subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)


def run_watermark(body_path, output_path, append_path=None, **identity):
    merged = dict(WATERMARK_IDENTITY)
    merged.update(identity)
    cmd = [
        sys.executable,
        str(SCRIPT),
        "watermark",
        "--body",
        str(body_path),
        "--output",
        str(output_path),
    ]
    if append_path is not None:
        cmd.extend(["--append", str(append_path)])
    cmd.extend(_watermark_identity_args(merged))
    return subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)


class TestAssemble(unittest.TestCase):
    def test_paths_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="guided review ") as tmp:
            root = Path(tmp)
            body_path = root / "review body.md"
            comments_path = root / "inline comments.json"
            output_path = root / "review payload.json"

            body_path.write_text("Review with spaced paths.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertIn("Review with spaced paths.", payload["body"])
            self.assertIn("<!-- ai-review-watermark:", payload["body"])
            self.assertEqual(payload["comments"], [])

    def test_unicode_body_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Sign-offs: café · 日本語 · 🔴\n", encoding="utf-8")
            comments_path.write_text(
                json.dumps(
                    [
                        {
                            "path": "src/文件.go",
                            "line": 1,
                            "side": "RIGHT",
                            "body": "Finding: naïve ümlaut",
                        }
                    ],
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            text = output_path.read_text(encoding="utf-8")
            self.assertIn("café", text)
            self.assertIn("日本語", text)
            self.assertIn("🔴", text)
            self.assertIn("naïve ümlaut", text)
            self.assertIn("文件.go", text)

    def test_crlf_body_normalized_to_lf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_bytes(b"line one\r\nline two\r\n")
            comments_path.write_text("[]\n", encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertIn("line one\nline two", payload["body"])
            self.assertIn("<!-- ai-review-watermark:", payload["body"])
            self.assertNotIn("\r", payload["body"])

    def test_deterministic_key_order_and_indentation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Deterministic body\n", encoding="utf-8")
            comments_path.write_text(
                json.dumps(
                    [
                        {
                            "path": "a.go",
                            "line": 10,
                            "side": "RIGHT",
                            "body": "note",
                        }
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            first = output_path.read_text(encoding="utf-8")
            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            second = output_path.read_text(encoding="utf-8")
            self.assertEqual(first, second)
            self.assertTrue(first.endswith("\n"))

            payload = json.loads(first)
            self.assertEqual(payload["event"], "COMMENT")
            self.assertEqual(payload["commit_id"], COMMIT_ID)
            self.assertIn("Deterministic body", payload["body"])
            self.assertIn("<!-- ai-review-watermark:", payload["body"])
            self.assertEqual(payload["comments"][0]["path"], "a.go")
            self.assertEqual(payload["comments"][0]["line"], 10)
            self.assertEqual(payload["comments"][0]["side"], "RIGHT")
            self.assertIn("note", payload["comments"][0]["body"])
            self.assertIn("<!-- ai-review-watermark:", payload["comments"][0]["body"])

    def test_invalid_comments_json_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Body\n", encoding="utf-8")
            comments_path.write_text("{not json", encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("STOP:", result.stderr)
            self.assertIn("invalid comments JSON", result.stderr)

    def test_accepts_request_changes_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Body with blocking changes requested.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path, event="REQUEST_CHANGES")
            self.assertEqual(result.returncode, 0, result.stderr)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["event"], "REQUEST_CHANGES")

    def test_missing_body_file_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            comments_path = root / "comments.json"
            output_path = root / "out.json"
            comments_path.write_text("[]\n", encoding="utf-8")
            missing = root / "does-not-exist.md"

            result = run_assemble(missing, comments_path, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot read body " + re.escape(str(missing)),
            )
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output_path.exists())

    def test_missing_comments_file_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            output_path = root / "out.json"
            body_path.write_text("Body.\n", encoding="utf-8")
            missing = root / "does-not-exist.json"

            result = run_assemble(body_path, missing, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot read comments " + re.escape(str(missing)),
            )
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output_path.exists())

    def test_unwritable_output_path_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "no-such-dir" / "out.json"
            body_path.write_text("Body.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot write output " + re.escape(str(output_path)),
            )
            self.assertNotIn("Traceback", result.stderr)


class TestVerify(unittest.TestCase):
    def _verify(self, body, *, event="COMMENT", comments=None, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload.json"
            write_payload(payload_path, body, event=event, comments=comments)
            return run_verify(payload_path, **kwargs), payload_path

    def test_code_consent_requires_approve_event(self):
        body = build_signoffs_body(
            post_code=True,
            post_qa=True,
            qa_consent="yes",
            code_consent="yes",
        )
        result, _ = self._verify(
            body,
            event="COMMENT",
            code_consent="yes",
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*code consent is yes but event")

    def test_code_consent_forbids_approve_without_consent(self):
        body = build_signoffs_body(post_code=True, post_qa=True)
        result, _ = self._verify(
            body,
            event="APPROVE",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*code consent is not yes but event is APPROVE")

    def test_marker_count_matches_qa_consent(self):
        body = build_signoffs_body(
            post_code=True,
            post_qa=True,
            qa_consent="yes",
        ).replace("QA +1", "QA +1 QA +1", 1)
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*qa consent is yes but QA \+1 count")

        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body = body.replace("QA +1", "QA withheld", 1)
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*qa consent is yes but QA \+1 count")

        body = build_signoffs_body(post_code=True, post_qa=True)
        body += "\nMentioning QA +1 in prose.\n"
        result, _ = self._verify(
            body,
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*qa consent is not yes but QA \+1 count")

    def test_marker_count_matches_security_consent(self):
        body = build_signoffs_body(
            post_code=True,
            post_security=True,
            security_consent="yes",
        ).replace("security +1", "security +1 security +1", 1)
        result, _ = self._verify(
            body,
            security_consent="yes",
            post_code="yes",
            post_security="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*security consent is yes but security \+1 count")

    def test_security_marker_and_signoff_rows_cannot_span_lines(self):
        bodies = [
            (
                "| Aspect | Status |\n"
                "|---|---|\n"
                "| Security review | **GRANTED** — security\n"
                "+1 |\n"
            ),
            (
                "| Aspect | Status |\n"
                "|---|---|\n"
                "| Security review\n"
                "| **GRANTED** — security +1 |\n"
            ),
        ]
        for body in bodies:
            with self.subTest(body=body):
                result, _ = self._verify(
                    body,
                    security_consent="yes",
                    post_security="yes",
                )
                self.assertEqual(result.returncode, 1, result.stderr)

    def test_requires_bare_plus_one_token_when_marker_granted(self):
        body = build_signoffs_body(
            post_code=True,
            post_qa=True,
            qa_consent="yes",
        ).replace("**GRANTED** — QA +1", "**GRANTED — QA +1**", 1)
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*bare whitespace-delimited token")

    def test_decorated_qa_marker_is_not_hidden_by_bare_security_marker(self):
        # A bare security token used to satisfy the one global token search,
        # so a wrapped QA marker passed while Rosie read no QA marker at all.
        qa_marker = "QA " + "+" + "1"
        body = build_signoffs_body(
            post_code=True, post_qa=True, post_security=True,
            qa_consent="yes", security_consent="yes",
        )
        self.assertIn(f"— {qa_marker} |", body)
        body = body.replace(f"— {qa_marker} |", f"— `{qa_marker}` |", 1)
        result, _ = self._verify(
            body,
            qa_consent="yes",
            security_consent="yes",
            post_code="yes",
            post_qa="yes",
            post_security="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*bare whitespace-delimited token")

    def test_token_gate_is_rosies_alone(self):
        qa_marker = "QA " + "+" + "1"
        security_marker = "security " + "+" + "1"
        # Raven reads security untokenized, so a decorated security marker is
        # a valid grant and must not trip Rosie's gate.
        body = build_signoffs_body(
            post_code=True, post_security=True, security_consent="yes",
        ).replace(f"— {security_marker} |", f"— **{security_marker}** |", 1)
        result, _ = self._verify(
            body, security_consent="yes", post_code="yes", post_security="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        # On an APPROVE-event review the approval path skips the gate for QA too.
        body = build_signoffs_body(
            post_code=True, post_qa=True, code_consent="yes", qa_consent="yes",
        ).replace(f"— {qa_marker} |", f"— `{qa_marker}` |", 1)
        result, _ = self._verify(
            body, event="APPROVE", code_consent="yes", qa_consent="yes",
            post_code="yes", post_qa="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_plus_ten(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body += "\nLegacy +10 note.\n"
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*\+10 count")

    def test_signoffs_rows_match_present_aspects(self):
        body = build_signoffs_body(post_code=True, post_qa=True)
        result, _ = self._verify(
            body,
            post_code="yes",
            post_qa="yes",
            post_security="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*POST_SECURITY=yes but no Security review row")

        body = build_signoffs_body(
            post_code=True,
            post_qa=True,
            post_security=True,
        )
        result, _ = self._verify(
            body,
            post_code="yes",
            post_qa="yes",
            post_security="no",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*POST_SECURITY=no but Security review row is present")

        body = build_signoffs_body(post_code=True, post_qa=True)
        body = body.replace("**WITHHELD — tests pending**", "pending")
        result, _ = self._verify(
            body,
            qa_consent="no",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*qa consent is not yes but QA row is not WITHHELD")

    def test_withheld_row_must_carry_a_reason(self):
        """B22: a withheld sign-off tells the author why, or the post stops."""
        for status, error in (
            ("**WITHHELD**", r"QA row is WITHHELD with no reason"),
            ("**WITHHELD —**", r"QA row is WITHHELD with no reason"),
            ("**WITHHELD — not selected at Gate 2**", r"QA row gives no reason the author can act on"),
            ("**WITHHELD — not selected at  Gate 2**", r"QA row gives no reason the author can act on"),
            ("**WITHHELD** — not selected", r"QA row gives no reason the author can act on"),
            ("**WITHHELD** — Unticked.", r"QA row gives no reason the author can act on"),
        ):
            with self.subTest(status=status):
                body = build_signoffs_body(post_code=True, post_qa=True)
                body = body.replace("**WITHHELD — tests pending**", status)
                result, _ = self._verify(body, qa_consent="no", post_code="yes", post_qa="yes")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(result.stderr, rf"STOP:.*{error}")

        for status in (
            "**WITHHELD** — would like TD-003 (timeout is hard-coded) addressed first",
            "**WITHHELD** — *Reviewer's note:* We forgot to test the empty case.",
        ):
            with self.subTest(status=status):
                body = build_signoffs_body(post_code=True, post_qa=True)
                body = body.replace("**WITHHELD — tests pending**", status)
                body += "\n🔵 **TD-003 · Finding(CR):** Make the timeout configurable.\n"
                result, _ = self._verify(body, qa_consent="no", post_code="yes", post_qa="yes")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_hold_names_only_findings_the_author_can_find(self):
        """B22 (review of #266, AUTO-001): an identifier in a WITHHELD row must be on the page."""
        hold = "**WITHHELD** — would like TD-004 (rename res to resp) addressed first"
        body = build_signoffs_body(post_code=True, post_qa=True)
        body = body.replace("**WITHHELD — tests pending**", hold)
        result, _ = self._verify(body, qa_consent="no", post_code="yes", post_qa="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*QA row names TD-004, which this review does not carry")

        # Carried by an inline comment in this review, or on an earlier round's thread: fine.
        comment = {"path": "merge.go", "line": 30, "side": "RIGHT",
                   "body": "🔵 **TD-004 · Finding(CR):** Rename `res` to `resp`."}
        result, _ = self._verify(body, comments=[comment], qa_consent="no", post_code="yes", post_qa="yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        result, _ = self._verify(body, qa_consent="no", post_code="yes", post_qa="yes", on_page_id=["TD-004"])
        self.assertEqual(result.returncode, 0, result.stderr)

        # A ticket key in the reviewer's note is free text, not a held finding.
        noted = body.replace(hold, "**WITHHELD** — *Reviewer's note:* LK-9021 needs to land first.")
        result, _ = self._verify(noted, qa_consent="no", post_code="yes", post_qa="yes")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_absent_aspect_cannot_have_consent(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="no",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*POST_QA=no but qa consent is yes")

    def test_rejects_accidental_references(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body += "\ncollides share #2 with #1.\n"
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*accidental reference")

        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body += "\n@Column omits group_id.\n"
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*accidental reference")

    def test_rejects_bare_references_adjacent_to_backticks(self):
        bodies = [
            "collides `#1`#2 here.",
            "unbackticked annotation `@Column`@realuser also noted.",
        ]
        for extra in bodies:
            with self.subTest(extra=extra):
                body = build_signoffs_body(
                    post_code=True,
                    post_qa=True,
                    qa_consent="yes",
                    extra=extra,
                )
                result, _ = self._verify(
                    body,
                    qa_consent="yes",
                    post_code="yes",
                    post_qa="yes",
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(result.stderr, r"STOP:.*accidental reference")

    def test_rejects_accidental_references_in_comment_bodies(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        comments = [
            {
                "path": "models/user.go",
                "line": 12,
                "side": "RIGHT",
                "body": "@Column omits group_id.",
            }
        ]
        result, _ = self._verify(
            body,
            comments=comments,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*comments\[0\].*accidental reference")

        comments = [
            {
                "path": "sync.go",
                "line": 40,
                "side": "RIGHT",
                "body": "Collides share #4231 with #1.",
            }
        ]
        result, _ = self._verify(
            body,
            comments=comments,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*comments\[0\].*accidental reference")

    def test_allow_reference_permits_declared_mentions(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body += "\nCredit to @reviewer-a for generalizing this.\n"
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
            allow_reference=["@reviewer-a"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        # An unlisted reference right alongside it still fails.
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*accidental reference '@reviewer-a'")

    def test_allow_reference_does_not_license_other_references(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body += "\nCredit to @reviewer-a; collides share #2 with #1.\n"
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
            allow_reference=["@reviewer-a"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*accidental reference '#2'")
        self.assertNotRegex(result.stderr, r"accidental reference '@reviewer-a'")

    def test_request_changes_event_is_valid_but_not_code_consent(self):
        body = build_signoffs_body(post_code=True)
        result, _ = self._verify(
            body,
            event="REQUEST_CHANGES",
            code_consent="no",
            post_code="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_request_changes_event_cannot_carry_code_consent(self):
        body = build_signoffs_body(post_code=True, code_consent="yes")
        result, _ = self._verify(
            body,
            event="REQUEST_CHANGES",
            code_consent="yes",
            post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*code consent is yes but event is REQUEST_CHANGES")

    def test_request_changes_event_cannot_carry_qa_consent(self):
        # Raven never reads a review body posted with the REQUEST_CHANGES event, so a
        # granted QA marker inside one would silently grant nothing on GitHub while this
        # tool reported it verified -- verify must fail closed on that mismatch itself.
        body = build_signoffs_body(post_qa=True, qa_consent="yes")
        result, _ = self._verify(
            body,
            event="REQUEST_CHANGES",
            qa_consent="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr, r"STOP:.*qa consent is yes but event is REQUEST_CHANGES",
        )

    def test_request_changes_event_cannot_carry_security_consent(self):
        body = build_signoffs_body(post_security=True, security_consent="yes")
        result, _ = self._verify(
            body,
            event="REQUEST_CHANGES",
            security_consent="yes",
            post_security="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr,
            r"STOP:.*security consent is yes but event is REQUEST_CHANGES",
        )

    def test_request_changes_event_allows_withheld_qa_and_security(self):
        # The new REQUEST_CHANGES/QA/security rule must not fire on the ordinary withheld
        # case -- only a granted marker under an event Raven never reads is the problem.
        body = build_signoffs_body(post_qa=True, post_security=True)
        result, _ = self._verify(
            body,
            event="REQUEST_CHANGES",
            post_qa="yes",
            post_security="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unused_allow_reference_fails(self):
        # A licensed reference that never appears is a stale entry -- left in place, it
        # would silently pre-authorize a future, unrelated accidental reference that
        # happens to reuse the same token, with no one having reviewed that decision.
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
            allow_reference=["@reviewer-a"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr, r"STOP:.*unused --allow-reference.*'@reviewer-a'",
        )

    def test_missing_payload_file_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist.json"
            result = run_verify(missing)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot read payload " + re.escape(str(missing)),
            )
            self.assertNotIn("Traceback", result.stderr)

    def test_accepts_backticks_and_links(self):
        body = build_signoffs_body(post_code=True, post_qa=True, qa_consent="yes")
        body += (
            "\nBackticked `#123` and `@Column` are fine.\n"
            "Linked [thread](https://github.com/Workiva/example/pull/1#issuecomment-1).\n"
        )
        result, _ = self._verify(
            body,
            qa_consent="yes",
            post_code="yes",
            post_qa="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())

    def test_validates_payload_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload.json"
            payload_path.write_text('{"event": "COMMENT"}\n', encoding="utf-8")
            result = run_verify(payload_path)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertRegex(result.stderr, r"STOP:.*commit_id")

            write_payload(payload_path, "Body\n", commit_id="short")
            result = run_verify(payload_path)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertRegex(result.stderr, r"STOP:.*commit_id")

            write_payload(payload_path, "", comments=[])
            result = run_verify(payload_path)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertRegex(result.stderr, r"STOP:.*body")

    def test_validates_comment_fields(self):
        body = build_signoffs_body(post_code=True)
        comments = [{"path": "a.go", "line": 1, "side": "RIGHT", "body": "note"}]
        result, _ = self._verify(body, comments=comments, post_code="yes")
        self.assertEqual(result.returncode, 0, result.stderr)

        comments = [{"line": 1, "side": "RIGHT", "body": "note"}]
        result, _ = self._verify(body, comments=comments, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*path")

        comments = [{"path": "a.go", "line": "1", "side": "RIGHT", "body": "note"}]
        result, _ = self._verify(body, comments=comments, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*line")

        comments = [{"path": "a.go", "line": 1, "side": "MIDDLE", "body": "note"}]
        result, _ = self._verify(body, comments=comments, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*side")

        comments = [
            {
                "path": "a.go",
                "start_line": 40,
                "start_side": "RIGHT",
                "line": 47,
                "side": "RIGHT",
                "body": "range note",
            }
        ]
        result, _ = self._verify(body, comments=comments, post_code="yes")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_success_for_all_valid_consent_presence_combinations(self):
        cases = [
            {
                "post_code": "yes",
                "post_qa": "yes",
                "post_security": "no",
                "code_consent": "no",
                "qa_consent": "yes",
                "security_consent": "no",
            },
            {
                "post_code": "yes",
                "post_qa": "yes",
                "post_security": "yes",
                "code_consent": "yes",
                "qa_consent": "yes",
                "security_consent": "yes",
            },
            {
                "post_code": "yes",
                "post_qa": "yes",
                "post_security": "yes",
                "code_consent": "no",
                "qa_consent": "no",
                "security_consent": "no",
            },
            {
                "post_code": "no",
                "post_qa": "no",
                "post_security": "no",
                "code_consent": "no",
                "qa_consent": "no",
                "security_consent": "no",
            },
            {
                "post_code": "yes",
                "post_qa": "no",
                "post_security": "no",
                "code_consent": "yes",
                "qa_consent": "no",
                "security_consent": "no",
            },
        ]
        for case in cases:
            with self.subTest(**case):
                body = build_signoffs_body(
                    post_code=case["post_code"] == "yes",
                    post_qa=case["post_qa"] == "yes",
                    post_security=case["post_security"] == "yes",
                    code_consent=case["code_consent"],
                    qa_consent=case["qa_consent"],
                    security_consent=case["security_consent"],
                )
                event = "APPROVE" if case["code_consent"] == "yes" else "COMMENT"
                result, _ = self._verify(body, event=event, **case)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout.strip())


class TestAutoMode(unittest.TestCase):
    def _verify(self, body, *, event="COMMENT", comments=None, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload.json"
            write_payload(payload_path, body, event=event, comments=comments)
            return run_verify(payload_path, **kwargs), payload_path

    def test_assemble_auto_rejects_non_comment_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Body.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            result = run_assemble(
                body_path, comments_path, output_path,
                event="APPROVE", mode="auto",
            )
            self.assertEqual(result.returncode, 1)
            self.assertRegex(result.stderr, r"STOP:.*auto mode requires COMMENT")

    def test_verify_auto_accepts_all_withheld_comment(self):
        body = build_auto_signoffs_body(
            "Code review", "QA", "Security review",
        )
        result, _ = self._verify(
            body, mode="auto", post_code="yes",
            post_qa="yes", post_security="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_verify_auto_rejects_marker_in_inline_comment(self):
        body = build_auto_signoffs_body("Code review")
        comments = [{
            "path": "a.py", "line": 1, "side": "RIGHT",
            "body": "Finding text.\n\nImpact: mentions QA +1.",
        }]
        result, _ = self._verify(
            body, comments=comments, mode="auto", post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"comments\[0\].*forbids sign-off markers")

    def test_verify_auto_rejects_security_marker_in_inline_comment(self):
        body = build_auto_signoffs_body("Security review")
        comments = [{
            "path": "a.py", "line": 1, "side": "RIGHT",
            "body": "Finding text.\n\nImpact: mentions security +1.",
        }]
        result, _ = self._verify(
            body, comments=comments, mode="auto", post_security="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"comments\[0\].*forbids sign-off markers")

    def test_verify_auto_stops_on_mention_between_lone_and_double_backticks(self):
        # A lone backtick is literal text, so the mention after it is live even
        # though a double-backtick span follows. The unattended gate must stop.
        at = "@"
        body = build_auto_signoffs_body("Code review")
        body += f"\nA stray ` here, cc {at}octocat, then ``code``.\n"
        result, _ = self._verify(body, mode="auto", post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr, rf"STOP:.*accidental reference '{at}octocat'",
        )

        comments = [{
            "path": "a.py", "line": 1, "side": "RIGHT",
            "body": f"A stray ` here, cc {at}octocat, then ``code``.",
        }]
        result, _ = self._verify(
            build_auto_signoffs_body("Code review"),
            comments=comments, mode="auto", post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr, rf"STOP:.*comments\[0\].*accidental reference '{at}octocat'",
        )

    def test_verify_auto_rejects_blocks_line_in_body_or_comment(self):
        body = build_auto_signoffs_body("Code review")
        body += "\n_Blocks:_ my approval.\n"
        result, _ = self._verify(body, mode="auto", post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"body.*forbids.*_Blocks:_")

        body = build_auto_signoffs_body("Code review")
        comments = [{
            "path": "a.py", "line": 1, "side": "RIGHT",
            "body": "Finding text.\n\n_Blocks:_ my approval.",
        }]
        result, _ = self._verify(
            body, comments=comments, mode="auto", post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"comments\[0\].*forbids.*_Blocks:_")

    def test_verify_auto_blocks_line_is_case_insensitive_label_only(self):
        body = build_auto_signoffs_body("Code review")
        body += "\n_blocks:_ my approval.\n"
        result, _ = self._verify(body, mode="auto", post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"body.*forbids.*_Blocks:_")

        body = build_auto_signoffs_body("Code review")
        body += "\nProse may discuss the _Blocks:_ token without using it as a line label.\n"
        result, _ = self._verify(body, mode="auto", post_code="yes")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_verify_auto_requires_exact_informational_status_per_posted_aspect(self):
        cases = [
            (
                "| Aspect | Status |\n|---|---|\n"
                "| Code review | **WITHHELD — tests pending** |\n",
                "post_code",
            ),
            (
                "| Aspect | Status |\n|---|---|\n"
                "| QA | **WITHHELD — tests pending** |\n",
                "post_qa",
            ),
            (
                "| Aspect | Status |\n|---|---|\n"
                "| Security review | **WITHHELD — tests pending** |\n",
                "post_security",
            ),
        ]
        for body, post_flag in cases:
            with self.subTest(post_flag=post_flag):
                kwargs = {
                    "mode": "auto",
                    "post_code": "no",
                    "post_qa": "no",
                    "post_security": "no",
                    post_flag: "yes",
                }
                result, _ = self._verify(body, **kwargs)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(
                    result.stderr,
                    r"WITHHELD — auto mode \(informational\)",
                )

    def test_verify_auto_rejects_any_consent_yes(self):
        body = build_signoffs_body(
            post_code=True, post_qa=True, post_security=True,
        )
        for aspect, consent_kwarg in [
            ("code", "code_consent"),
            ("qa", "qa_consent"),
            ("security", "security_consent"),
        ]:
            with self.subTest(aspect=aspect):
                kwargs = {
                    "mode": "auto",
                    "post_code": "yes",
                    "post_qa": "yes",
                    "post_security": "yes",
                    "code_consent": "no",
                    "qa_consent": "no",
                    "security_consent": "no",
                }
                kwargs[consent_kwarg] = "yes"
                result, _ = self._verify(body, **kwargs)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(
                    result.stderr,
                    r"STOP:.*auto mode requires all consent.*no",
                )

    def test_verify_auto_rejects_marker_even_if_consent_is_no(self):
        qa_body = build_auto_signoffs_body("Code review", "QA")
        qa_body += "\nMentioning QA +1 in prose.\n"
        result, _ = self._verify(
            qa_body, mode="auto", post_code="yes", post_qa="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr, r"STOP:.*body.*forbids sign-off markers",
        )

        sec_body = build_auto_signoffs_body("Code review", "Security review")
        sec_body += "\nMentioning security +1 in prose.\n"
        result, _ = self._verify(
            sec_body, mode="auto", post_code="yes", post_security="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr, r"STOP:.*body.*forbids sign-off markers",
        )

    def test_verify_auto_rejects_marker_whitespace_variants(self):
        # Rosie splits on any whitespace and Raven matches `security\s*\+1`,
        # so a line break, tab or second space is still a grant. Built from
        # parts so this file never carries a literal marker.
        plus_one = "+" + "1"
        variants = [
            ("QA", "\n"), ("QA", "  "), ("QA", "\t"),
            ("security", "\n"), ("security", "  "), ("security", "\t"),
        ]
        for word, gap in variants:
            marker = word + gap + plus_one
            with self.subTest(carrier="body", marker=marker):
                body = build_auto_signoffs_body("Code review")
                body += f"\nProse mentioning {marker} here.\n"
                result, _ = self._verify(body, mode="auto", post_code="yes")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(
                    result.stderr, r"STOP:.*body.*forbids sign-off markers",
                )
            with self.subTest(carrier="inline", marker=marker):
                body = build_auto_signoffs_body("Code review")
                comments = [{
                    "path": "a.py", "line": 1, "side": "RIGHT",
                    "body": f"Finding text.\n\nImpact: mentions {marker}.",
                }]
                result, _ = self._verify(
                    body, comments=comments, mode="auto", post_code="yes",
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(
                    result.stderr, r"STOP:.*comments\[0\].*forbids sign-off markers",
                )

    def test_verify_auto_still_rejects_plus_ten_after_qa(self):
        # The QA marker now carries a digit guard so it matches what scan-pr
        # reads; the combined convention must stay refused by the +10 check.
        body = build_auto_signoffs_body("Code review")
        body += "\nProse mentioning " + "QA +" + "10" + " here.\n"
        result, _ = self._verify(body, mode="auto", post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*\+10 count")

    def test_verify_auto_rejects_approve_event(self):
        # A payload built directly with an APPROVE event -- not routed through
        # `assemble --mode auto`, which already rejects this earlier -- proves
        # `verify`'s own auto-mode check catches it independently, on whatever
        # payload it is actually handed.
        body = build_signoffs_body(post_code=True)
        result, _ = self._verify(
            body, event="APPROVE", mode="auto", post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*auto mode requires COMMENT event")


class TestModeValidation(unittest.TestCase):
    """`assemble` and `verify` called directly, bypassing the CLI's own
    `--mode` argparse `choices`, which already blocks an invalid string before
    either function's body ever runs. `verify` must reject an invalid mode
    exactly as `assemble` already does, rather than silently falling through
    to guided-mode checks for a typo'd mode string."""

    def setUp(self):
        self.module = _load_review_payload_module()

    def test_assemble_rejects_invalid_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"
            body_path.write_text("Body.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            with self.assertRaises(ValueError) as ctx:
                self.module.assemble(
                    body_path,
                    comments_path,
                    "COMMENT",
                    COMMIT_ID,
                    output_path,
                    mode="bogus",
                    github_user="tomdeering",
                    skill="guided-review",
                    tool="Cursor",
                    model="Opus 5.5",
                )
            self.assertIn("invalid mode", str(ctx.exception))
            self.assertFalse(output_path.exists())

    def test_verify_rejects_invalid_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload.json"
            write_payload(payload_path, build_signoffs_body(post_code=True))

            errors = self.module.verify(
                payload_path,
                code_consent=False,
                qa_consent=False,
                security_consent=False,
                post_code=True,
                post_qa=False,
                post_security=False,
                mode="bogus",
            )
            self.assertTrue(
                any("invalid mode" in message for message in errors),
                errors,
            )


class TestCliModeDefault(unittest.TestCase):
    """The CLI's own `--mode` default, exercised by omitting the flag entirely
    from the command line -- every other test in this file passes `--mode`
    explicitly via the `run_assemble`/`run_verify` helpers, which would not
    catch a regression in argparse's own `default="guided"`."""

    def test_cli_assemble_without_mode_flag_defaults_to_guided(self):
        # Auto mode rejects a non-COMMENT event at assemble time; guided does
        # not. Omitting --mode and still accepting APPROVE proves the CLI
        # itself defaults to guided, not just the test helpers around it.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"
            body_path.write_text("Approving.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            cmd = [
                sys.executable,
                str(SCRIPT),
                "assemble",
                "--body",
                str(body_path),
                "--comments",
                str(comments_path),
                "--event",
                "APPROVE",
                "--commit-id",
                COMMIT_ID,
                "--output",
                str(output_path),
            ]
            cmd.extend(_watermark_identity_args())
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["event"], "APPROVE")

    def test_cli_verify_without_mode_flag_defaults_to_guided(self):
        # Auto mode forbids any consent value of yes; guided does not. A
        # payload with code_consent yes and an APPROVE event verifying clean
        # with no --mode flag proves the CLI defaults to guided, not auto.
        body = build_signoffs_body(post_code=True, code_consent="yes")
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload.json"
            write_payload(payload_path, body, event="APPROVE")

            cmd = [
                sys.executable,
                str(SCRIPT),
                "verify",
                "--payload",
                str(payload_path),
                "--code-consent",
                "yes",
                "--qa-consent",
                "no",
                "--security-consent",
                "no",
                "--post-code",
                "yes",
                "--post-qa",
                "no",
                "--post-security",
                "no",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
            self.assertEqual(result.returncode, 0, result.stderr)


class TestLink(unittest.TestCase):
    TD_URL = "https://github.com/Workiva/example/pull/1#discussion_r1"
    KC_URL = "https://github.com/Workiva/example/pull/1#discussion_r2"

    def _link(self, body, links, *, allow_unlinked=None, identifiers=None, body_name="body.md"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / body_name
            links_path = root / "links.json"
            output_path = root / "linked body.md"

            body_path.write_text(stamp_test_watermark(body), encoding="utf-8")
            links_path.write_text(
                json.dumps(links, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            result = run_link(
                body_path,
                links_path,
                output_path,
                allow_unlinked=allow_unlinked,
                identifiers=identifiers,
            )
            if output_path.exists():
                stamped_output = output_path.read_text(encoding="utf-8")
                output, _suffix = _load_review_payload_module()._split_trailing_watermark(
                    stamped_output,
                )
                output = output.rstrip() + ("\n" if body.endswith(("\n", "\r")) else "")
            else:
                output = None
            return result, output, output_path

    def test_links_live_bare_identifiers(self):
        body = "🔴 **TD-001 · Finding:** Details here.\n"
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            output,
            f"🔴 **[TD-001]({self.TD_URL}) · Finding:** Details here.\n",
        )

    def test_links_repeated_occurrences(self):
        body = "See TD-001 and TD-001 again.\n"
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            output,
            f"See [TD-001]({self.TD_URL}) and [TD-001]({self.TD_URL}) again.\n",
        )

    def test_preserves_already_linked_references(self):
        body = (
            f"Prior [TD-001]({self.TD_URL}) stays put.\n"
            "New TD-002 needs linking.\n"
        )
        result, output, _ = self._link(
            body,
            {"TD-002": self.KC_URL},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.TD_URL})", output)
        self.assertIn(f"[TD-002]({self.KC_URL})", output)
        self.assertNotIn(f"[TD-001]({self.TD_URL})](", output)

    def test_allow_unlinked_backticked_exceptions(self):
        body = (
            "Dismissed `TD-001` in footer.\n"
            "Example format: `KC-004`.\n"
        )
        result, output, _ = self._link(
            body,
            {},
            allow_unlinked=["TD-001", "KC-004"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output, body)

    def test_unknown_mapped_identifier_fails_without_output(self):
        body = "Only TD-001 appears here.\n"
        result, output, _ = self._link(
            body,
            {
                "TD-001": self.TD_URL,
                "TD-999": self.KC_URL,
            },
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*TD-999")
        self.assertIsNone(output)

    def test_remaining_unlinked_live_identifier_fails(self):
        # TD-002 is not in the URL map, but it is declared explicitly via
        # --identifier -- the caller's own record of every finding identifier
        # assigned this pass -- so a forgotten mapping is still caught.
        body = "TD-001 is mapped but TD-002 is not.\n"
        result, output, _ = self._link(
            body,
            {"TD-001": self.TD_URL},
            identifiers=["TD-002"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*TD-002")
        self.assertIsNone(output)

    def test_undeclared_identifier_shaped_token_is_ignored(self):
        # A bare TD-002 that nobody declared is not necessarily a finding --
        # it could be anything shaped like one. Without --identifier and
        # without a links entry, it is left alone rather than failing.
        body = "TD-001 is mapped. TD-002 is not declared at all.\n"
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TD-002", output)
        self.assertIn(f"[TD-001]({self.TD_URL})", output)

    def test_reports_skipped_undeclared_identifier_shaped_tokens_on_stdout(self):
        # Leaving an undeclared identifier-shaped token untouched must not also leave it
        # silent -- a forgotten --identifier for a real finding looks identical to a
        # harmless ticket key or technical token unless the omission is visible at the
        # mandatory read-back before PUT.
        body = (
            "🔴 **TD-001 · Finding(CR):** Details here.\n\n"
            "TD-002 looks like a finding but was never declared this pass.\n\n"
            "**Context:** LK-15361 (no acceptance criteria) · branch "
            "`LK-15361-merge-empty-ranges` · Explicit UTF-8 encoding is missing.\n"
        )
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        # The declared identifier is still linked, and the undeclared tokens are still
        # left exactly as found -- this finding does not reinstate the old hard failure.
        self.assertIn(f"[TD-001]({self.TD_URL})", output)
        self.assertIn("TD-002", output)
        self.assertNotIn("[TD-002]", output)
        self.assertIn("LK-15361", output)
        self.assertNotIn("[LK-15361]", output)
        self.assertIn("UTF-8", output)
        self.assertNotIn("[UTF-8]", output)
        # But the omission is now printed to stdout, once per distinct token with its
        # occurrence count -- LK-15361 appears bare once and again inside the backticked
        # branch name, for a count of 2.
        self.assertRegex(result.stdout, r"skipped-undeclared TD-002:\s*1")
        self.assertRegex(result.stdout, r"skipped-undeclared LK-15361:\s*2")
        self.assertRegex(result.stdout, r"skipped-undeclared UTF-8:\s*1")

    def test_allow_unlinked_never_hides_bare_occurrence(self):
        body = "Live TD-001 and dismissed `TD-001`.\n"
        result, output, _ = self._link(
            body,
            {},
            allow_unlinked=["TD-001"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*TD-001")
        self.assertIsNone(output)

        result, output, _ = self._link(
            body,
            {"TD-001": self.TD_URL},
            allow_unlinked=["TD-001"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.TD_URL})", output)
        self.assertIn("`TD-001`", output)

    def test_backticked_without_allow_fails(self):
        # TD-001 is declared (this pass's own identifier) but appears only
        # backticked, with no --allow-unlinked licence for it.
        body = "Footer example `TD-001`.\n"
        result, output, _ = self._link(body, {}, identifiers=["TD-001"])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*TD-001")
        self.assertIsNone(output)

    def test_ignores_ticket_keys_and_technical_tokens(self):
        # The skill's own canonical footer Context line (posting.md) names a
        # Jira ticket key, LK-15361, that is syntactically identical to a
        # finding identifier -- same shape as a technical token like UTF-8.
        # Neither is declared as a finding identifier, so `link` must not
        # reject them, bare or backticked, while still linking the one
        # identifier that actually is declared.
        body = (
            "🔴 **TD-001 · Finding(CR):** Explicit UTF-8 encoding is missing on write.\n\n"
            "**Suggestion:** Pass `encoding=\"utf-8\"` explicitly.\n\n"
            "**Context:** LK-15361 (no acceptance criteria — cases derived from the "
            "description and the diff) · branch `LK-15361-merge-empty-ranges` · "
            "repo `AGENTS.md`\n"
        )
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("LK-15361", output)
        self.assertIn("UTF-8", output)
        self.assertIn(f"[TD-001]({self.TD_URL})", output)
        # Neither the ticket key nor the technical token was turned into a link.
        self.assertNotIn("[LK-15361]", output)
        self.assertNotIn("[UTF-8]", output)

    def test_preserves_identifiers_inside_link_destinations(self):
        # An identifier-shaped substring embedded in an existing link's URL
        # must never be rewrapped into a nested link -- only the label and a
        # genuinely bare occurrence elsewhere are in scope.
        body = (
            f"See [prior evidence]({self.TD_URL}/ref-TD-001) and confirm "
            "TD-001 again.\n"
        )
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[prior evidence]({self.TD_URL}/ref-TD-001)", output)
        self.assertIn(f"and confirm [TD-001]({self.TD_URL}) again.", output)

    def test_requires_https_urls(self):
        body = "See TD-001.\n"
        result, output, _ = self._link(body, {"TD-001": "http://example.com"})
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*HTTPS")
        self.assertIsNone(output)

    def test_unicode_body(self):
        body = "Café TD-001 · 日本語 KC-004 · 🔴\n"
        result, output, _ = self._link(
            body,
            {
                "TD-001": self.TD_URL,
                "KC-004": self.KC_URL,
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("café", output.lower())
        self.assertIn("日本語", output)
        self.assertIn("🔴", output)
        self.assertIn(f"[TD-001]({self.TD_URL})", output)
        self.assertIn(f"[KC-004]({self.KC_URL})", output)

    def test_crlf_body_normalized_to_lf(self):
        body = "Line one\r\nSee TD-001\r\n"
        result, output, _ = self._link(body, {"TD-001": self.TD_URL})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output, f"Line one\nSee [TD-001]({self.TD_URL})\n")
        self.assertNotIn("\r", output)

    def test_paths_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="guided review ") as tmp:
            root = Path(tmp)
            body_path = root / "review body.md"
            links_path = root / "identifier map.json"
            output_path = root / "linked review body.md"

            body_path.write_text(
                stamp_test_watermark("Spaced paths TD-001.\n"),
                encoding="utf-8",
            )
            links_path.write_text(
                json.dumps({"TD-001": self.TD_URL}) + "\n",
                encoding="utf-8",
            )

            result = run_link(body_path, links_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(
                output_path.read_text(encoding="utf-8").startswith(
                    f"Spaced paths [TD-001]({self.TD_URL}).\n\n<sub>",
                ),
            )

    def test_reports_per_identifier_substitution_counts_on_stdout(self):
        # The orchestrator inspects these counts (and the linked body) before
        # the PUT that follows -- the read-back this restores.
        body = "See TD-001 and TD-001 again, plus KC-004 once.\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            links_path = root / "links.json"
            output_path = root / "linked.md"

            body_path.write_text(stamp_test_watermark(body), encoding="utf-8")
            links_path.write_text(
                json.dumps({"TD-001": self.TD_URL, "KC-004": self.KC_URL}) + "\n",
                encoding="utf-8",
            )

            result = run_link(body_path, links_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertRegex(result.stdout, r"TD-001:\s*2")
            self.assertRegex(result.stdout, r"KC-004:\s*1")

            linked_body = output_path.read_text(encoding="utf-8")
            # The counts report must not leak into the posted body.
            self.assertNotIn("TD-001: 2", linked_body)
            self.assertNotIn("KC-004: 1", linked_body)

    def test_missing_body_file_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            links_path = root / "links.json"
            output_path = root / "linked.md"
            links_path.write_text("{}\n", encoding="utf-8")
            missing = root / "does-not-exist.md"

            result = run_link(missing, links_path, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot read body " + re.escape(str(missing)),
            )
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output_path.exists())

    def test_missing_links_file_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            output_path = root / "linked.md"
            body_path.write_text(stamp_test_watermark("Body.\n"), encoding="utf-8")
            missing = root / "does-not-exist.json"

            result = run_link(body_path, missing, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot read links " + re.escape(str(missing)),
            )
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output_path.exists())

    def test_unwritable_output_path_stops_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            links_path = root / "links.json"
            output_path = root / "no-such-dir" / "out.md"
            body_path.write_text(stamp_test_watermark("Body.\n"), encoding="utf-8")
            links_path.write_text("{}\n", encoding="utf-8")

            result = run_link(body_path, links_path, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr, r"^STOP: cannot write output " + re.escape(str(output_path)),
            )
            self.assertNotIn("Traceback", result.stderr)


class TestCodeProtectedWatermarkCounting(unittest.TestCase):
    OPENER = "<!-- ai-review-watermark:"

    def setUp(self):
        self.module = _load_review_payload_module()

    def test_opener_count_outside_code_cases(self):
        cases = [
            (
                "bare opener",
                f"Review text.\n\n{self.OPENER}{{\"version\":1}} -->\n",
                1,
            ),
            (
                "inline quoted opener",
                f"Docs show `{self.OPENER}` as an example.\n",
                0,
            ),
            (
                "closed fence quoted opener",
                (
                    "Example:\n"
                    f"```markdown\n{self.OPENER}{{\"version\":1}} -->\n```\n"
                ),
                0,
            ),
            (
                "paired inline plus bare trailing opener",
                f"prefix `{self.OPENER}` suffix and trailing {self.OPENER}tail -->",
                1,
            ),
            (
                "paired inline around opener",
                f"See `{self.OPENER}tag` in docs.\n",
                0,
            ),
        ]
        for name, body, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(
                    self.module._count_outside_code(body, self.OPENER),
                    expected,
                )

    def test_stray_backtick_in_fence_cannot_hide_second_live_watermark(self):
        earlier = _wt(
            self.module,
            "Earlier review body.\n",
            github_user="other-user",
            skill="other-skill",
        )
        earlier_suffix = earlier[earlier.index("<sub>🤖 AI-generated"):]
        body = (
            "```markdown\n"
            "` stray backtick inside the fence\n"
            "```\n"
            f"{earlier_suffix}\n"
            "`later inline code`\n"
            "Current review body.\n"
        )
        double_stamped = _wt(
            self.module,
            body,
            github_user="current-user",
            skill="guided-review",
        )

        self.assertEqual(double_stamped.count(self.OPENER), 2)
        self.assertEqual(
            self.module.validate_watermark(double_stamped),
            ["watermark tag must appear exactly once"],
        )


class TestUnbalancedCodeFence(unittest.TestCase):
    QUOTED_VISIBLE = (
        "<sub>🤖 AI-generated · GitHub user: quoted · Skill: guided-review</sub>"
    )
    QUOTED_TAG = (
        '<!-- ai-review-watermark:{"version":1,"github_user":"quoted",'
        '"skill":"guided-review"} -->'
    )
    UNBALANCED_LOOKALIKE_BODY = (
        "Review findings here.\n\n"
        "```markdown\n"
        f"Example footer:\n\n{QUOTED_VISIBLE}\n{QUOTED_TAG}\n"
    )

    def setUp(self):
        self.module = _load_review_payload_module()

    def test_inline_quoted_fence_markers_do_not_count_as_block_fences(self):
        bodies = (
            "Never emit a ```` ```suggestion ```` block.\n",
            "Write ` ``` ` when referring to a triple-backtick fence.\n",
        )
        for body in bodies:
            with self.subTest(body=body):
                stamped = _wt(
            self.module,
                    body,
                    github_user="tomdeering",
                    skill="guided-review",
                )
                self.assertEqual(self.module.validate_watermark(stamped), [])

    def test_longer_fence_can_quote_shorter_fence_lines(self):
        body = (
            "````markdown\n"
            "```suggestion\n"
            "quoted code\n"
            "```\n"
            "````\n"
        )
        stamped = _wt(
            self.module,
            body,
            github_user="tomdeering",
            skill="guided-review",
        )
        self.assertEqual(self.module.validate_watermark(stamped), [])

    def test_watermark_text_raises_on_unbalanced_fence(self):
        with self.assertRaises(ValueError) as ctx:
            _wt(
            self.module,
                self.UNBALANCED_LOOKALIKE_BODY,
                github_user="tomdeering",
                skill="guided-review",
            )
        self.assertIn("unbalanced code fence", str(ctx.exception).lower())

    def test_validate_watermark_fails_closed_on_unbalanced_fence(self):
        errors = self.module.validate_watermark(self.UNBALANCED_LOOKALIKE_BODY)
        self.assertEqual(errors, ["body has an unbalanced code fence"])

    def _trailing_suffix_from_valid_body(self):
        stamped = stamp_test_watermark("anchor\n")
        return stamped.split("anchor", 1)[1]

    def test_validate_watermark_fails_closed_on_stamped_unbalanced_input(self):
        poisoned = (
            self.UNBALANCED_LOOKALIKE_BODY.rstrip("\n")
            + self._trailing_suffix_from_valid_body()
        )
        errors = self.module.validate_watermark(poisoned)
        self.assertEqual(errors, ["body has an unbalanced code fence"])

    def test_restamp_never_yields_clean_double_watermark(self):
        with self.assertRaises(ValueError):
            _wt(
            self.module,
                self.UNBALANCED_LOOKALIKE_BODY,
                github_user="tomdeering",
                skill="guided-review",
            )
        poisoned = (
            self.UNBALANCED_LOOKALIKE_BODY.rstrip("\n")
            + self._trailing_suffix_from_valid_body()
        )
        with self.assertRaises(ValueError):
            _wt(
            self.module,
                poisoned,
                github_user="other-user",
                skill="guided-review",
            )
        self.assertEqual(
            self.module.validate_watermark(poisoned),
            ["body has an unbalanced code fence"],
        )

    def test_watermark_cli_stops_on_unbalanced_fence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            output_path = root / "out.md"
            body_path.write_text(self.UNBALANCED_LOOKALIKE_BODY, encoding="utf-8")

            result = run_watermark(body_path, output_path)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(
                result.stderr,
                r"STOP:.*unbalanced code fence",
            )
            self.assertFalse(output_path.exists())


class TestWatermarkText(unittest.TestCase):
    def setUp(self):
        self.module = _load_review_payload_module()

    def test_stamps_visible_footer_and_hidden_tag(self):
        stamped = _wt(
            self.module,
            "Review body.\n",
            github_user="@tomdeering",
            skill="guided-review",
            tool="Cursor",
            model_selection="Auto",
        )
        visible_line = stamped.splitlines()[-2]
        self.assertNotIn("GitHub user:", visible_line)
        self.assertNotIn("tomdeering", visible_line)
        self.assertIn("Tool: Cursor", visible_line)
        self.assertTrue(stamped.endswith(
            '<!-- ai-review-watermark:{"version":1,"github_user":"tomdeering",'
            '"tool":"Cursor","model_selection":"Auto","model":"Opus 5.5",'
            '"skill":"guided-review"} -->\n'
        ))
        self.assertEqual(
            visible_line,
            "<sub>🤖 AI-generated · Tool: Cursor · Model selection: Auto · "
            "Model: Opus 5.5 · Skill: guided-review</sub>",
        )

    def test_names_harness_model_and_skill_without_model_selection(self):
        stamped = _wt(
            self.module,
            "Body only.\n",
            github_user="tomdeering",
            skill="guided-review",
            tool="Claude Code",
            model="Opus 5.5",
        )
        self.assertEqual(
            stamped.splitlines()[-2],
            "<sub>🤖 AI-generated · Tool: Claude Code · Model: Opus 5.5 · "
            "Skill: guided-review</sub>",
        )
        self.assertNotIn("Model selection:", stamped)
        self.assertNotIn("ffort", stamped)

    def test_refuses_to_stamp_without_tool_or_model(self):
        full = {
            "github_user": "tomdeering",
            "skill": "guided-review",
            "tool": "Claude Code",
            "model": "Opus 5.5",
        }
        for missing in ("tool", "model"):
            for value in (None, "", "  "):
                with self.subTest(missing=missing, value=value):
                    kwargs = {**full, missing: value}
                    with self.assertRaises(ValueError) as ctx:
                        _wt(self.module, "Body.\n", **kwargs)
                    self.assertIn(missing, str(ctx.exception))

    def test_includes_model_after_model_selection(self):
        stamped = _wt(
            self.module,
            "Body.\n",
            github_user="tomdeering",
            skill="guided-review",
            tool="Cursor",
            model_selection="Auto",
            model="cursor-grok-4.6",
        )
        self.assertIn("Model selection: Auto", stamped)
        self.assertIn("Model: cursor-grok-4.6", stamped)
        self.assertTrue(stamped.endswith(
            '<!-- ai-review-watermark:{"version":1,"github_user":"tomdeering",'
            '"tool":"Cursor","model_selection":"Auto","model":"cursor-grok-4.6",'
            '"skill":"guided-review"} -->\n'
        ))

    def test_crlf_body_normalized_to_lf(self):
        stamped = _wt(
            self.module,
            "line one\r\nline two\r\n",
            github_user="tomdeering",
            skill="guided-review",
        )
        self.assertNotIn("\r", stamped)
        self.assertTrue(stamped.startswith("line one\nline two\n\n"))

    def test_rejects_blank_required_fields(self):
        for kwargs in (
            {"github_user": "", "skill": "guided-review"},
            {"github_user": "tomdeering", "skill": ""},
            {"github_user": "   ", "skill": "guided-review"},
            {"github_user": "tomdeering", "skill": "  \t"},
            {"github_user": "@", "skill": "guided-review"},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    _wt(self.module, "Body.\n", **kwargs)

    def test_rejects_whitespace_only_identity_fields(self):
        for field, value in (
            ("tool", "   "),
            ("model_selection", "\t"),
            ("model", "   "),
        ):
            with self.subTest(field=field, value=value):
                kwargs = {
                    "github_user": "tomdeering",
                    "skill": "guided-review",
                    field: value,
                }
                with self.assertRaises(ValueError):
                    _wt(self.module, "Body.\n", **kwargs)

    def test_rejects_identity_values_containing_watermark_tag_opener(self):
        opener = "<!-- ai-review-watermark:"
        for field, value in (
            ("tool", f"Cursor {opener}"),
            ("skill", opener),
            ("github_user", f"tom{opener}"),
        ):
            with self.subTest(field=field):
                kwargs = {
                    "github_user": "tomdeering",
                    "skill": "guided-review",
                    field: value,
                }
                with self.assertRaises(ValueError):
                    _wt(self.module, "Body.\n", **kwargs)

    def test_rejects_empty_and_whitespace_only_bodies(self):
        for body in ("", "   ", "\n", "\t\n  "):
            with self.subTest(body=body):
                with self.assertRaises(ValueError) as ctx:
                    _wt(
            self.module,
                        body,
                        github_user="tomdeering",
                        skill="guided-review",
                    )
                self.assertIn("empty", str(ctx.exception).lower())

    def test_rejects_trailing_visible_footer_without_hidden_tag(self):
        body = (
            "Copied review body.\n\n"
            "<sub>🤖 AI-generated · GitHub user: copied · "
            "Skill: guided-review</sub>\n"
        )

        with self.assertRaises(ValueError) as ctx:
            _wt(
            self.module,
                body,
                github_user="tomdeering",
                skill="guided-review",
            )

        self.assertIn("visible watermark footer has no hidden tag", str(ctx.exception))

    def test_rejects_identity_values_with_newlines_or_html_breakout(self):
        bad_values = [
            ("github_user", "tom\ndeering"),
            ("skill", "guided-review-->"),
            ("tool", "Cur\nsor"),
            ("model", "model</sub>outside"),
        ]
        for field, value in bad_values:
            with self.subTest(field=field, value=value):
                kwargs = dict(
                    github_user="tomdeering",
                    skill="guided-review",
                    tool="Cursor",
                    model_selection="Auto",
                )
                kwargs[field] = value
                with self.assertRaises(ValueError):
                    _wt(self.module, "Body.\n", **kwargs)

    def test_rejects_sign_off_marker_text_in_identity(self):
        for value in ("QA +1", "security +1", "+10", "_Blocks:_"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    _wt(
            self.module,
                        "Body.\n",
                        github_user="tomdeering",
                        skill="guided-review",
                        tool=value,
                    )

    def test_replaces_existing_trailing_watermark_without_duplication(self):
        first = _wt(
            self.module,
            "Review body.\n",
            github_user="tomdeering",
            skill="guided-review",
            tool="Cursor",
            model_selection="Auto",
        )
        second = _wt(
            self.module,
            first,
            github_user="tomdeering",
            skill="guided-review",
            tool="Claude Code",
            model_selection="Opus",
        )
        self.assertEqual(second.count("<!-- ai-review-watermark:"), 1)
        self.assertIn("Tool: Claude Code", second)
        self.assertNotIn("Tool: Cursor", second)
        self.assertTrue(second.startswith("Review body.\n\n"))

    def test_tolerates_trailing_blank_lines_from_jq_redirect(self):
        stamped = _wt(
            self.module,
            "Review body.\n",
            github_user="tomdeering",
            skill="guided-review",
        )
        with_extra_newline = stamped + "\n"
        self.assertEqual(self.module.validate_watermark(with_extra_newline), [])
        body, suffix = self.module._split_trailing_watermark(with_extra_newline)
        self.assertEqual(body, "Review body.")
        self.assertIsNotNone(suffix)

    def test_ignores_quoted_visible_footer_when_splitting_trailing_watermark(self):
        body = (
            "Docs mention a quoted footer:\n"
            "<sub>🤖 AI-generated · GitHub user: example</sub>\n"
            "Real content ends here.\n"
        )
        stamped = _wt(
            self.module,
            body,
            github_user="tomdeering",
            skill="guided-review",
        )
        restamped = _wt(
            self.module,
            stamped,
            github_user="tomdeering",
            skill="guided-review",
            tool="Cursor",
        )
        self.assertEqual(restamped.count("<!-- ai-review-watermark:"), 1)
        self.assertIn("quoted footer", restamped)
        self.assertIn("Real content ends here.", restamped)
        self.assertIn("Tool: Cursor", restamped)

    def test_restamp_preserves_body_after_quoted_visible_footer(self):
        body = (
            "Example visible line:\n"
            "<sub>🤖 AI-generated · GitHub user: old</sub>\n"
            "Keep this paragraph.\n"
        )
        first = _wt(
            self.module,
            body,
            github_user="tomdeering",
            skill="guided-review",
        )
        second = _wt(
            self.module,
            first,
            github_user="other-user",
            skill="guided-review",
        )
        self.assertIn("Keep this paragraph.", second)
        self.assertNotIn("GitHub user:", second.splitlines()[-2])
        self.assertIn('"github_user":"other-user"', second.splitlines()[-1])
        self.assertEqual(second.count("<!-- ai-review-watermark:"), 1)


class TestWatermarkCli(unittest.TestCase):
    def test_watermark_cli_appends_before_replacing_trailing_watermark(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "old-review.md"
            append_path = root / "supersession.md"
            output_path = root / "superseded-review.md"
            body_path.write_text(
                stamp_test_watermark("Original review body.\n"),
                encoding="utf-8",
            )
            append_path.write_text(
                "Superseded by [the new review](https://example.com/review).\n",
                encoding="utf-8",
            )

            result = run_watermark(
                body_path,
                output_path,
                append_path=append_path,
                github_user="current-user",
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            output = output_path.read_text(encoding="utf-8")
            self.assertIn("Original review body.", output)
            self.assertIn("Superseded by [the new review]", output)
            self.assertEqual(output.count("<!-- ai-review-watermark:"), 1)
            self.assertIn('"github_user":"current-user"', output)
            self.assertLess(
                output.index("Superseded by [the new review]"),
                output.index("<sub>🤖 AI-generated"),
            )

    def test_watermark_cli_stops_on_orphan_visible_footer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "rendered-copy.md"
            output_path = root / "out.md"
            body_path.write_text(
                "Copied body.\n\n"
                "<sub>🤖 AI-generated · GitHub user: copied · "
                "Skill: guided-review</sub>\n",
                encoding="utf-8",
            )

            result = run_watermark(body_path, output_path)

            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(
                "STOP: visible watermark footer has no hidden tag",
                result.stderr,
            )
            self.assertFalse(output_path.exists())

    def test_watermark_cli_leaves_source_body_unstamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            output_path = root / "out.md"
            source = "Claim pointer body.\n"
            body_path.write_text(source, encoding="utf-8")

            result = run_watermark(body_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(body_path.read_text(encoding="utf-8"), source)
            self.assertIn("ai-review-watermark", output_path.read_text(encoding="utf-8"))

    def test_watermark_cli_can_stamp_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            source = "Pointer body to edit in place.\n"
            body_path.write_text(source, encoding="utf-8")

            result = run_watermark(body_path, body_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            output = body_path.read_text(encoding="utf-8")
            self.assertIn("Pointer body to edit in place.", output)
            self.assertIn("ai-review-watermark", output)

    def test_watermark_cli_writes_stamped_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            output_path = root / "out.md"
            body_path.write_text("Claim pointer body.\n", encoding="utf-8")

            result = run_watermark(body_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            output = output_path.read_text(encoding="utf-8")
            self.assertNotIn("GitHub user:", output.splitlines()[-2])
            self.assertIn('"github_user":"tomdeering"', output.splitlines()[-1])
            self.assertIn("<!-- ai-review-watermark:", output)

    def test_watermark_cli_requires_github_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            output_path = root / "out.md"
            body_path.write_text("Body.\n", encoding="utf-8")

            cmd = [
                sys.executable,
                str(SCRIPT),
                "watermark",
                "--body",
                str(body_path),
                "--output",
                str(output_path),
                "--skill",
                "guided-review",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
            self.assertNotEqual(result.returncode, 0)
            stderr = result.stderr
            self.assertRegex(stderr, r"STOP:.*required --github-user")
            self.assertFalse(output_path.exists())


class TestWatermarkAssemble(unittest.TestCase):
    def test_assemble_stamps_summary_and_every_inline_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Summary body.\n", encoding="utf-8")
            comments_path.write_text(
                json.dumps(
                    [
                        {
                            "path": "a.go",
                            "line": 10,
                            "side": "RIGHT",
                            "body": "Inline note.\n",
                        }
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertIn("<!-- ai-review-watermark:", payload["body"])
            self.assertIn("<!-- ai-review-watermark:", payload["comments"][0]["body"])
            for stamped_text in (payload["body"], payload["comments"][0]["body"]):
                self.assertNotIn("GitHub user:", stamped_text.splitlines()[-2])
                self.assertIn(
                    '"github_user":"tomdeering"',
                    stamped_text.splitlines()[-1],
                )

    def test_assemble_leaves_source_body_file_unstamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            source_body = "Summary body.\n"
            body_path.write_text(source_body, encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(body_path.read_text(encoding="utf-8"), source_body)
            self.assertIn("ai-review-watermark", output_path.read_text(encoding="utf-8"))

    def test_assemble_leaves_source_comments_file_unstamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"

            body_path.write_text("Summary body.\n", encoding="utf-8")
            source_comments = [
                {
                    "path": "a.go",
                    "line": 10,
                    "side": "RIGHT",
                    "body": "Inline note.\n",
                }
            ]
            comments_path.write_text(
                json.dumps(source_comments, indent=2) + "\n",
                encoding="utf-8",
            )
            source_before = comments_path.read_text(encoding="utf-8")

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(comments_path.read_text(encoding="utf-8"), source_before)
            self.assertNotIn("ai-review-watermark", source_before)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertIn("ai-review-watermark", payload["comments"][0]["body"])

    def test_assemble_fails_without_github_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"
            body_path.write_text("Body.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            cmd = [
                sys.executable,
                str(SCRIPT),
                "assemble",
                "--body",
                str(body_path),
                "--comments",
                str(comments_path),
                "--event",
                "COMMENT",
                "--commit-id",
                COMMIT_ID,
                "--output",
                str(output_path),
                "--skill",
                "guided-review",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
            self.assertNotEqual(result.returncode, 0)
            stderr = result.stderr
            self.assertRegex(stderr, r"STOP:.*required --github-user")
            self.assertFalse(output_path.exists())

    def test_assemble_fails_without_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "out.json"
            body_path.write_text("Body.\n", encoding="utf-8")
            comments_path.write_text("[]\n", encoding="utf-8")

            cmd = [
                sys.executable,
                str(SCRIPT),
                "assemble",
                "--body",
                str(body_path),
                "--comments",
                str(comments_path),
                "--event",
                "COMMENT",
                "--commit-id",
                COMMIT_ID,
                "--output",
                str(output_path),
                "--github-user",
                "tomdeering",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
            self.assertNotEqual(result.returncode, 0)
            stderr = result.stderr
            self.assertRegex(stderr, r"STOP:.*required --skill")
            self.assertFalse(output_path.exists())


class TestWatermarkValidate(unittest.TestCase):
    def setUp(self):
        self.module = _load_review_payload_module()

    def _body_with_watermark_json(self, payload: dict) -> str:
        payload = {
            "tool": "Cursor",
            "model": "Opus 5.5",
            **payload,
        }
        github_user = payload.get("github_user", "tomdeering")
        skill = payload.get("skill", "guided-review")
        visible_parts = [f"GitHub user: {github_user}", f"Skill: {skill}"]
        visible = f"<sub>🤖 AI-generated · {' · '.join(visible_parts)}</sub>"
        tag = (
            "<!-- ai-review-watermark:"
            + json.dumps({"version": 1, **payload}, ensure_ascii=False, separators=(",", ":"))
            + " -->"
        )
        return f"Review body.\n\n{visible}\n{tag}\n"

    def test_validate_watermark_rejects_non_string_identity_values(self):
        cases = [
            {"github_user": 123, "skill": "guided-review"},
            {"github_user": "tomdeering", "skill": ["guided-review"]},
            {"github_user": "tomdeering", "skill": "guided-review", "tool": {}},
            {"github_user": "tomdeering", "skill": "guided-review", "model_selection": True},
            {"github_user": "tomdeering", "skill": "guided-review", "model": False},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                body = self._body_with_watermark_json(payload)
                errors = self.module.validate_watermark(body)
                self.assertTrue(errors, payload)
                self.assertTrue(
                    any("identity" in message for message in errors),
                    errors,
                )

    def test_validate_watermark_rejects_missing_tool_or_model(self):
        full = {
            "github_user": "tomdeering",
            "skill": "guided-review",
            "tool": "Cursor",
            "model": "Opus 5.5",
        }
        for missing in ("tool", "model"):
            with self.subTest(missing=missing):
                payload = {k: v for k, v in full.items() if k != missing}
                visible = "<sub>🤖 AI-generated · Skill: guided-review</sub>"
                tag = (
                    "<!-- ai-review-watermark:"
                    + json.dumps({"version": 1, **payload}, separators=(",", ":"))
                    + " -->"
                )
                body = f"Review body.\n\n{visible}\n{tag}\n"
                self.assertEqual(
                    self.module.validate_watermark(body),
                    [f"watermark JSON is missing required keys: {missing}"],
                )

    def test_validate_payload_rejects_non_string_identity_without_exception(self):
        body = self._body_with_watermark_json(
            {"github_user": 123, "skill": "guided-review"},
        )
        payload = {
            "event": "COMMENT",
            "commit_id": COMMIT_ID,
            "body": body,
            "comments": [],
        }
        errors = self.module.validate_payload(payload)
        self.assertTrue(errors)
        self.assertTrue(any("body" in message and "watermark" in message for message in errors))


class TestWatermarkVerify(unittest.TestCase):
    def _verify(self, body, *, event="COMMENT", comments=None, watermark=True, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload.json"
            write_payload(
                payload_path,
                body,
                event=event,
                comments=comments,
                watermark=watermark,
            )
            return run_verify(payload_path, **kwargs), payload_path

    def test_rejects_missing_watermark_in_summary(self):
        body = build_signoffs_body(post_code=True)
        result, _ = self._verify(body, watermark=False, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*watermark")

    def test_rejects_missing_watermark_in_inline_comment(self):
        body = stamp_test_watermark(build_signoffs_body(post_code=True))
        comments = [{
            "path": "a.go",
            "line": 1,
            "side": "RIGHT",
            "body": "Finding note.\n",
        }]
        result, _ = self._verify(
            body, comments=comments, watermark=False, post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*comments\[0\].*watermark")

    def test_rejects_duplicate_watermark(self):
        body = build_signoffs_body(post_code=True)
        body += "\n<!-- ai-review-watermark:{\"version\":1} -->\n"
        result, _ = self._verify(body, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*watermark")

    def test_allows_watermark_tag_opener_quoted_in_inline_code(self):
        body = build_signoffs_body(post_code=True)
        body += "\nDocs show `` `<!-- ai-review-watermark:` `` as an example.\n"
        result, _ = self._verify(body, post_code="yes")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_allows_watermark_tag_opener_quoted_in_fenced_code(self):
        body = build_signoffs_body(post_code=True)
        body += (
            "\n```markdown\n"
            "<!-- ai-review-watermark:{\"version\":1}\n"
            "```\n"
        )
        result, _ = self._verify(body, post_code="yes")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_malformed_watermark_json(self):
        body = build_signoffs_body(post_code=True)
        body = body.rstrip("\n") + (
            "\n\n<sub>🤖 AI-generated</sub>\n"
            "<!-- ai-review-watermark:{not json} -->\n"
        )
        result, _ = self._verify(body, watermark=False, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*watermark")

    def test_rejects_non_v1_watermark(self):
        body = build_signoffs_body(post_code=True)
        body = body.rstrip("\n") + (
            "\n\n<sub>🤖 AI-generated · GitHub user: tomdeering · "
            "Skill: guided-review</sub>\n"
            '<!-- ai-review-watermark:{"version":2,"github_user":"tomdeering",'
            '"skill":"guided-review"} -->\n'
        )
        result, _ = self._verify(body, watermark=False, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*watermark")

    def test_rejects_visible_json_mismatch_in_summary(self):
        body = build_signoffs_body(post_code=True)
        body = body.rstrip("\n") + (
            "\n\n<sub>🤖 AI-generated · GitHub user: tomdeering · Tool: Cursor · "
            "Skill: guided-review</sub>\n"
            '<!-- ai-review-watermark:{"version":1,"github_user":"tomdeering",'
            '"skill":"guided-review"} -->\n'
        )
        result, _ = self._verify(body, watermark=False, post_code="yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*watermark")

    def test_rejects_visible_json_mismatch_in_inline_comment(self):
        body = stamp_test_watermark(build_signoffs_body(post_code=True))
        comments = [{
            "path": "a.go",
            "line": 1,
            "side": "RIGHT",
            "body": (
                "Finding note.\n\n"
                "<sub>🤖 AI-generated · GitHub user: tomdeering · Tool: Cursor · "
                "Skill: guided-review</sub>\n"
                '<!-- ai-review-watermark:{"version":1,"github_user":"tomdeering",'
                '"skill":"guided-review"} -->\n'
            ),
        }]
        result, _ = self._verify(
            body, comments=comments, watermark=False, post_code="yes",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"STOP:.*comments\[0\].*watermark")

    def test_auto_mode_passes_with_valid_watermark(self):
        body = build_auto_signoffs_body(
            "Code review", "QA", "Security review",
        )
        result, _ = self._verify(
            body,
            mode="auto",
            post_code="yes",
            post_qa="yes",
            post_security="yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class TestWatermarkLink(unittest.TestCase):
    TD_URL = "https://github.com/Workiva/example/pull/1#discussion_r1"

    def test_link_stops_when_input_has_no_valid_watermark(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            links_path = root / "links.json"
            output_path = root / "linked.md"
            body_path.write_text("Unstamped TD-001 body.\n", encoding="utf-8")
            links_path.write_text(
                json.dumps({"TD-001": self.TD_URL}) + "\n",
                encoding="utf-8",
            )

            result = run_link(body_path, links_path, output_path)

            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("STOP: body watermark is missing", result.stderr)
            self.assertFalse(output_path.exists())

    def test_leaves_watermark_suffix_byte_identical(self):
        identity = {
            **WATERMARK_IDENTITY,
            "model": "GPT-5",
        }
        body = (
            "🔴 **TD-001 · Finding:** Details here.\n"
        )
        stamped = stamp_test_watermark(body, identity)
        watermark_start = stamped.index("\n\n<sub>")
        prefix = stamped[:watermark_start + 2]
        suffix = stamped[watermark_start + 2:]
        linked_prefix = prefix.replace("TD-001", f"[TD-001]({self.TD_URL})")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            links_path = root / "links.json"
            output_path = root / "linked.md"
            body_path.write_text(stamped, encoding="utf-8")
            links_path.write_text(
                json.dumps({"TD-001": self.TD_URL}) + "\n",
                encoding="utf-8",
            )

            result = run_link(body_path, links_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            output = output_path.read_text(encoding="utf-8")
            self.assertTrue(output.startswith(linked_prefix))
            self.assertTrue(output.endswith(suffix))
            self.assertIn('"model":"GPT-5"', output)
            self.assertNotIn("[GPT-5]", output)
            self.assertNotRegex(result.stdout, r"skipped-undeclared GPT-5")

    def test_validated_watermark_span_starts_at_visible_footer_without_trailing_newline(
        self,
    ):
        module = _load_review_payload_module()
        identity = {**WATERMARK_IDENTITY, "model": "GPT-5"}
        stamped = stamp_test_watermark("Body.\n", identity)
        unstripped = stamped.rstrip("\n")

        span = module._validated_watermark_span(unstripped)
        self.assertIsNotNone(span)
        start, end = span
        self.assertTrue(unstripped[start:].startswith("<sub>🤖 AI-generated"))
        self.assertEqual(end, len(unstripped))
        self.assertEqual(unstripped[start - 2:start], "\n\n")

    def test_link_protects_watermark_without_trailing_newline(self):
        identity = {
            **WATERMARK_IDENTITY,
            "model": "GPT-5",
        }
        body = "🔴 **TD-001 · Finding:** Details here.\n"
        stamped = stamp_test_watermark(body, identity).rstrip("\n")
        watermark_start = stamped.index("<sub>")
        prefix = stamped[:watermark_start]
        suffix = stamped[watermark_start:]
        linked_prefix = prefix.replace("TD-001", f"[TD-001]({self.TD_URL})")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            links_path = root / "links.json"
            output_path = root / "linked.md"
            body_path.write_text(stamped, encoding="utf-8")
            links_path.write_text(
                json.dumps({"TD-001": self.TD_URL}) + "\n",
                encoding="utf-8",
            )

            result = run_link(body_path, links_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            output = output_path.read_text(encoding="utf-8")
            self.assertTrue(output.startswith(linked_prefix))
            self.assertTrue(output.endswith(suffix))
            self.assertIn('"model":"GPT-5"', output)
            self.assertNotIn("[GPT-5]", output)
            self.assertNotRegex(result.stdout, r"skipped-undeclared GPT-5")


DIFF = """diff --git a/merge.go b/merge.go
index 1111111..2222222 100644
--- a/merge.go
+++ b/merge.go
@@ -85,6 +85,9 @@ func mergeRanges(in []Range) []Range {
 \tsort.Slice(in, func(i, j int) bool {
 \t\treturn in[i].Start < in[j].Start
 \t})
+\tif len(in) == 0 {
+\t\treturn nil
+\t}
 \tout := in[:1]
 \treturn out
 }
diff --git a/old.go b/old.go
deleted file mode 100644
--- a/old.go
+++ /dev/null
@@ -1,2 +0,0 @@
-package old
-// gone
"""


class TestCheckAnchors(unittest.TestCase):
    """check-anchors is the mechanical half of step 5's anchor verification.

    One bad anchor 422s the whole submit and takes every other comment down
    with it, and a wrong-but-in-diff anchor posts silently onto unrelated
    code -- so both checks fail closed rather than warning.
    """

    ADDED_LINE = "\tif len(in) == 0 {"

    def _check(self, comments, diff=DIFF):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            diff_path = root / "pr.diff"
            comments_path = root / "comments.json"
            diff_path.write_text(diff, encoding="utf-8")
            comments_path.write_text(
                json.dumps(comments, ensure_ascii=False), encoding="utf-8",
            )
            return run_check_anchors(diff_path, comments_path)

    def _comment(self, **overrides):
        comment = {
            "path": "merge.go",
            "line": 88,
            "side": "RIGHT",
            "body": "🔴 **TD-001 · Finding(CR):** empty input panics",
            "anchor_line": self.ADDED_LINE,
        }
        comment.update(overrides)
        return comment

    def test_added_line_on_right_verifies(self):
        result = self._check([self._comment()])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("anchors verified", result.stdout)

    def test_context_line_is_commentable(self):
        # A context line inside a hunk is a legal GitHub anchor, so it must
        # not be rejected merely for being unchanged.
        result = self._check([self._comment(line=91, anchor_line="\tout := in[:1]")])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_removed_line_on_left_verifies(self):
        result = self._check([
            self._comment(path="old.go", line=1, side="LEFT",
                          anchor_line="package old"),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_line_outside_every_hunk_fails(self):
        result = self._check([self._comment(line=400)])
        self.assertEqual(result.returncode, 1)
        self.assertIn("merge.go:400 is not in the diff", result.stderr)

    def test_untouched_path_fails(self):
        result = self._check([self._comment(path="nosuch.go")])
        self.assertEqual(result.returncode, 1)
        self.assertIn("nosuch.go is not in the diff", result.stderr)

    def test_quote_mismatch_fails_and_shows_both(self):
        result = self._check([self._comment(anchor_line="\tif len(in) == 1 {")])
        self.assertEqual(result.returncode, 1)
        self.assertIn("anchor_line does not match the diff", result.stderr)
        self.assertIn("len(in) == 1", result.stderr)
        self.assertIn("len(in) == 0", result.stderr)

    def test_trailing_whitespace_difference_is_tolerated(self):
        result = self._check([self._comment(anchor_line=self.ADDED_LINE + "   ")])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_anchor_line_fails(self):
        comment = self._comment()
        del comment["anchor_line"]
        result = self._check([comment])
        self.assertEqual(result.returncode, 1)
        self.assertIn("has no anchor_line", result.stderr)

    def test_diagnostic_names_the_finding_identifier(self):
        result = self._check([self._comment(line=400)])
        self.assertIn("comments[0] (TD-001)", result.stderr)

    def test_right_side_line_numbers_are_not_the_left_side_ones(self):
        # The added block shifts the new file's numbering past the old
        # file's; anchoring by old-file number must not accidentally pass.
        result = self._check([self._comment(line=85, anchor_line=self.ADDED_LINE)])
        self.assertEqual(result.returncode, 1)
        self.assertIn("anchor_line does not match", result.stderr)

    def test_start_line_is_checked_too(self):
        result = self._check([self._comment(start_line=400, start_side="RIGHT")])
        self.assertEqual(result.returncode, 1)
        self.assertIn("start_line merge.go:400 is not in the diff", result.stderr)

    def test_every_bad_anchor_is_reported_not_just_the_first(self):
        result = self._check([
            self._comment(line=400),
            self._comment(path="nosuch.go"),
        ])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.count("STOP:"), 2)

    def test_empty_diff_fails_rather_than_passing_everything(self):
        result = self._check([self._comment()], diff="")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no hunks found", result.stderr)

    def test_side_must_be_valid(self):
        result = self._check([self._comment(side="MIDDLE")])
        self.assertEqual(result.returncode, 1)
        self.assertIn("side must be RIGHT or LEFT", result.stderr)

    def test_content_starting_with_dashes_is_not_a_file_header(self):
        # AUTO-005: a removed line reading `-- note` arrives as `--- note`.
        # Reading it as a header truncates the hunk and files later lines
        # under a garbage path.
        diff = (
            "diff --git a/q.sql b/q.sql\n"
            "--- a/q.sql\n"
            "+++ b/q.sql\n"
            "@@ -1,3 +1,3 @@\n"
            " SELECT 1;\n"
            "--- old comment\n"
            "+-- new comment\n"
        )
        result = self._check(
            [self._comment(path="q.sql", line=2, anchor_line="-- new comment")],
            diff=diff,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_content_starting_with_pluses_is_not_a_file_header(self):
        diff = (
            "diff --git a/x.cc b/x.cc\n"
            "--- a/x.cc\n"
            "+++ b/x.cc\n"
            "@@ -1,2 +1,3 @@\n"
            " int a;\n"
            "+++ x;\n"
            " int b;\n"
        )
        result = self._check(
            [self._comment(path="x.cc", line=3, anchor_line=" int b;"[1:])],
            diff=diff,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_second_hunk_after_dash_content_still_numbers_correctly(self):
        diff = (
            "diff --git a/q.sql b/q.sql\n"
            "--- a/q.sql\n"
            "+++ b/q.sql\n"
            "@@ -1,2 +1,2 @@\n"
            "--- first\n"
            "+-- second\n"
            "@@ -10,2 +10,2 @@\n"
            " keep\n"
            "+added\n"
        )
        result = self._check(
            [
                # The LEFT side is what the pre-fix parser got wrong: it read
                # `--- first` as a file header and filed this line under the
                # garbage path `first`. A RIGHT anchor on the second hunk
                # passes either way, because that hunk header resets the
                # numbering.
                self._comment(path="q.sql", line=1, side="LEFT",
                              anchor_line="-- first"),
                self._comment(path="q.sql", line=11, anchor_line="added"),
            ],
            diff=diff,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unparsed_hunk_header_invents_no_anchors(self):
        # AUTO-025: a combined-diff `@@@` header does not match
        # HUNK_HEADER_RE. Falling through and recording against the previous
        # hunk's stale numbers would invent an anchor at a real path:line and
        # stop the empty-map guard from ever firing.
        diff = (
            "diff --git a/m.go b/m.go\n"
            "--- a/m.go\n"
            "+++ b/m.go\n"
            "@@@ -1,2 -1,2 +1,3 @@@\n"
            "++added by a merge\n"
            " context\n"
        )
        result = self._check(
            [self._comment(path="m.go", line=1, anchor_line="added by a merge")],
            diff=diff,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("no hunks found", result.stderr)

    def test_trailing_junk_after_a_hunk_invents_no_anchors(self):
        diff = (
            "diff --git a/m.go b/m.go\n"
            "--- a/m.go\n"
            "+++ b/m.go\n"
            "@@ -1,1 +1,1 @@\n"
            "+only line\n"
            "some trailing narrative that is not diff content\n"
            "+not a real added line\n"
        )
        result = self._check(
            [self._comment(path="m.go", line=2,
                           anchor_line="not a real added line")],
            diff=diff,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("not in the diff", result.stderr)

    def test_reversed_multiline_range_fails(self):
        # AUTO-006: both ends in the diff, impossible range, 422 at submit.
        result = self._check([
            self._comment(line=88, start_line=89, start_side="RIGHT",
                          anchor_line=self.ADDED_LINE),
        ])
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not before line", result.stderr)

    def test_equal_start_and_end_fails(self):
        result = self._check([
            self._comment(line=88, start_line=88, start_side="RIGHT",
                          anchor_line=self.ADDED_LINE),
        ])
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not before line", result.stderr)

    def test_valid_multiline_range_passes(self):
        result = self._check([
            self._comment(line=90, start_line=88, start_side="RIGHT",
                          anchor_line="\t}"),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_empty_comment_list_passes_on_a_hunkless_diff(self):
        # JP-004: a summary-only review has no anchor to check, and GitHub
        # accepts the payload.
        result = self._check([], diff="")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_empty_comment_list_passes_on_a_normal_diff(self):
        result = self._check([])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_comments_must_be_a_list(self):
        result = self._check({"path": "merge.go"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("comments must be a JSON list", result.stderr)


class TestAssembleDropsAnchorLine(unittest.TestCase):
    """`anchor_line` is local provenance, so it must not reach GitHub."""

    def test_anchor_line_is_not_in_the_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            comments_path = root / "comments.json"
            output_path = root / "review.json"
            body_path.write_text("Verdict: fine.\n", encoding="utf-8")
            comments_path.write_text(
                json.dumps([{
                    "path": "merge.go",
                    "line": 88,
                    "side": "RIGHT",
                    "body": "🔴 **TD-001 · Finding(CR):** x",
                    "anchor_line": "\tif len(in) == 0 {",
                }]),
                encoding="utf-8",
            )

            result = run_assemble(body_path, comments_path, output_path)
            self.assertEqual(result.returncode, 0, result.stderr)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            comment = payload["comments"][0]
            self.assertNotIn("anchor_line", comment)
            self.assertEqual(comment["path"], "merge.go")
            self.assertEqual(comment["line"], 88)
            self.assertIn("TD-001", comment["body"])


class TestLinkFromComments(unittest.TestCase):
    """The identifier map is derived from the listing, not matched by hand."""

    R1 = "https://github.com/Workiva/example/pull/1#discussion_r1"
    R2 = "https://github.com/Workiva/example/pull/1#discussion_r2"
    OLD = "https://github.com/Workiva/example/pull/1#discussion_r0"

    def _run(self, listing, body, *, review_id=None, links=None, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            listing_path = root / "listing.json"
            output_path = root / "linked.md"
            body_path.write_text(stamp_test_watermark(body), encoding="utf-8")
            listing_path.write_text(
                json.dumps(listing, ensure_ascii=False), encoding="utf-8",
            )
            links_path = None
            if links is not None:
                links_path = root / "links.json"
                links_path.write_text(json.dumps(links), encoding="utf-8")

            result = run_link_from_comments(
                body_path,
                output_path,
                from_comments=listing_path,
                links_path=links_path,
                review_id=review_id,
                **kwargs,
            )
            output = (
                output_path.read_text(encoding="utf-8")
                if output_path.exists() else None
            )
            return result, output

    def _listing(self, review_id=555):
        return [
            {"html_url": self.R1, "pull_request_review_id": review_id,
             "body": "🔴 **TD-001 · Finding(CR):** empty input panics"},
            {"html_url": self.R2, "pull_request_review_id": review_id,
             "body": "🟡 **TD-002 · Finding(QA):** retry gap"},
        ]

    def test_map_is_derived_from_the_listing(self):
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval; TD-002 is a gap.",
            review_id=555,
            identifiers=["TD-001", "TD-002"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.R1})", output)
        self.assertIn(f"[TD-002]({self.R2})", output)

    def test_ticket_keys_are_still_left_alone(self):
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval, per LK-15361.",
            review_id=555,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("per LK-15361.", output)
        self.assertNotIn("[LK-15361]", output)

    def test_review_id_excludes_an_earlier_rounds_comment(self):
        listing = self._listing() + [
            {"html_url": self.OLD, "pull_request_review_id": 111,
             "body": "🔴 **TD-001 · Finding(CR):** the same id, last round"},
        ]
        result, output = self._run(
            listing,
            "TD-001 blocks approval; TD-002 is a gap.",
            review_id=555,
            identifiers=["TD-001", "TD-002"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.R1})", output)
        self.assertNotIn(self.OLD, output)

    def test_omitting_review_id_fails_closed(self):
        # A stale listing carrying only last round's comment is not a
        # duplicate, so the duplicate guard cannot be the backstop.
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval; TD-002 is a gap.",
            identifiers=["TD-001", "TD-002"],
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("--from-comments needs --review-id", result.stderr)
        self.assertIsNone(output)

    def test_duplicate_identifier_within_one_review_fails_closed(self):
        listing = self._listing() + [
            {"html_url": self.OLD, "pull_request_review_id": 555,
             "body": "🔴 **TD-001 · Finding(CR):** the same id twice"},
        ]
        result, output = self._run(
            listing,
            "TD-001 blocks approval; TD-002 is a gap.",
            review_id=555,
            identifiers=["TD-001", "TD-002"],
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("appears on two comments", result.stderr)
        self.assertIsNone(output)

    def test_conflicting_links_and_listing_fails_closed(self):
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval; TD-002 is a gap.",
            links={"TD-001": self.OLD},
            review_id=555,
            identifiers=["TD-001", "TD-002"],
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("resolve the conflict", result.stderr)
        self.assertIsNone(output)

    def test_links_and_listing_merge_when_they_agree(self):
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval; TD-002 is a gap; KC-003 was theirs.",
            links={"TD-001": self.R1, "KC-003": self.OLD},
            review_id=555,
            identifiers=["TD-001", "TD-002", "KC-003"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[KC-003]({self.OLD})", output)
        self.assertIn(f"[TD-002]({self.R2})", output)

    def test_listing_with_no_identifiers_is_an_empty_contribution(self):
        # A summary-only review has no inline comment to derive from; the
        # hand-built map still carries the link, and the note says what the
        # filter saw so a wrong --review-id is not mistaken for this.
        result, output = self._run(
            [{"html_url": self.R1, "pull_request_review_id": 555,
              "body": "a reply with no leading identifier"}],
            "TD-001 blocks approval.",
            links={"TD-001": self.R1},
            review_id=555,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.R1})", output)
        self.assertIn("derived no links", result.stdout)
        self.assertIn("1 comment(s) matched review 555", result.stdout)

    def test_wrong_review_id_says_the_filter_matched_nothing(self):
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval.",
            links={"TD-001": self.R1},
            review_id=999,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 comment(s) matched review 999", result.stdout)

    def test_uncited_derived_identifier_is_dropped(self):
        # JP-003: the listing carries two findings, the body cites one. The
        # uncited entry must not be required to resolve.
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval.",
            review_id=555,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.R1})", output)
        self.assertNotIn("no bare occurrence", result.stderr)

    def test_a_ticket_key_before_the_identifier_does_not_capture_the_map(self):
        # AUTO-009: bind on the posted label shape, not the first
        # identifier-shaped token on the line.
        result, output = self._run(
            [{"html_url": self.R1, "pull_request_review_id": 555,
              "body": "per LK-15361 — 🔴 **TD-001 · Finding(CR):** x"}],
            "TD-001 blocks approval.",
            review_id=555,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"[TD-001]({self.R1})", output)
        self.assertNotIn("[LK-15361]", output)

    def test_wrong_review_id_names_the_filter_on_the_failing_path(self):
        # AUTO-028: with no --links to rescue it, a wrong id stops on
        # "unlinked bare identifier", which names the symptom. The note has
        # to reach the failing path too, or it only ever explains a run that
        # already succeeded.
        result, output = self._run(
            self._listing(),
            "TD-001 blocks approval.",
            review_id=999,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("0 comment(s) matched review 999", result.stderr)
        self.assertIn("unlinked bare identifier", result.stderr)
        self.assertIsNone(output)

    def test_malformed_comments_json_stops_rather_than_raising(self):
        # AUTO-024: the JSON guards returned 2-tuples into a 3-tuple unpack.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            listing_path = root / "listing.json"
            body_path.write_text(stamp_test_watermark("TD-001."), encoding="utf-8")
            listing_path.write_text("{not json", encoding="utf-8")
            result = run_link_from_comments(
                body_path, root / "out.md",
                from_comments=listing_path, review_id=555,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("STOP: invalid comments JSON", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_comments_listing_must_be_a_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            listing_path = root / "listing.json"
            body_path.write_text(stamp_test_watermark("TD-001."), encoding="utf-8")
            listing_path.write_text('{"a": 1}', encoding="utf-8")
            result = run_link_from_comments(
                body_path, root / "out.md",
                from_comments=listing_path, review_id=555,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("STOP: comments must be a JSON list", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_link_needs_one_of_the_two_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            body_path.write_text(stamp_test_watermark("TD-001."), encoding="utf-8")
            result = run_link_from_comments(body_path, root / "out.md")
            self.assertEqual(result.returncode, 1)
            self.assertIn("needs --links, --from-comments, or both", result.stderr)

    def test_review_id_without_from_comments_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body_path = root / "body.md"
            links_path = root / "links.json"
            body_path.write_text(stamp_test_watermark("TD-001."), encoding="utf-8")
            links_path.write_text(json.dumps({"TD-001": self.R1}), encoding="utf-8")
            result = run_link_from_comments(
                body_path, root / "out.md",
                links_path=links_path, review_id=555,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("--review-id only applies", result.stderr)

    def test_derived_link_still_validates_https(self):
        result, output = self._run(
            [{"html_url": "http://example.com/x", "pull_request_review_id": 555,
              "body": "🔴 **TD-001 · Finding(CR):** x"}],
            "TD-001 blocks approval.",
            review_id=555,
            identifiers=["TD-001"],
        )
        self.assertEqual(result.returncode, 1)
        self.assertIsNone(output)


class TestScanPr(unittest.TestCase):
    """Four conventions grant sign-offs; two near-misses do not, silently."""

    HEAD = "d" * 40
    OLD = "8" * 40

    def _scan(self, pr=None, inline=None, head=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cmd = [sys.executable, str(SCRIPT), "scan-pr"]
            if pr is not None:
                pr_path = root / "pr.json"
                pr_path.write_text(json.dumps(pr, ensure_ascii=False),
                                   encoding="utf-8")
                cmd.extend(["--pr", str(pr_path)])
            if inline is not None:
                inline_path = root / "inline.json"
                inline_path.write_text(json.dumps(inline, ensure_ascii=False),
                                       encoding="utf-8")
                cmd.extend(["--inline-comments", str(inline_path)])
            if head is not None:
                cmd.extend(["--head", head])
            return subprocess.run(cmd, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)

    def _pr(self, reviews=None, comments=None, head=None):
        return {
            "headRefOid": head or self.HEAD,
            "reviews": reviews or [],
            "comments": comments or [],
        }

    def _review(self, body, *, who="reviewer-a", state="COMMENTED", commit=None):
        return {
            "author": {"login": who},
            "state": state,
            "submittedAt": "2026-09-01T10:00:00Z",
            "commit": {"oid": commit or self.HEAD},
            "body": body,
        }

    def test_approval_grants_code(self):
        result = self._scan(self._pr([self._review("", state="APPROVED")]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("grant  code ", result.stdout)

    def test_qa_marker_grants_qa(self):
        result = self._scan(self._pr([self._review("| QA | **GRANTED** — QA +1 |")]))
        self.assertIn("grant  qa ", result.stdout)

    def test_security_marker_grants_security(self):
        result = self._scan(self._pr([self._review("security +1 from me")]))
        self.assertIn("grant  security", result.stdout)

    def test_plus_ten_grants_code_and_qa_on_an_approval(self):
        result = self._scan(self._pr([
            self._review("Looks good. +10", state="APPROVED"),
        ]))
        self.assertIn("grant  code+qa", result.stdout)

    def test_plus_ten_on_a_comment_review_grants_nothing(self):
        # AUTO-004: both documents say the convention is an *approval* whose
        # body contains it. A timeline comment cannot grant code review.
        result = self._scan(self._pr([self._review("Looks good. +10")]))
        self.assertNotIn("grant  code+qa", result.stdout)

    def test_plus_ten_is_not_read_as_a_qa_marker(self):
        # The naive `+1` substring search inside `+10` is the trap.
        result = self._scan(self._pr([
            self._review("Looks good. +10", state="APPROVED"),
        ]))
        self.assertNotIn("grant  qa ", result.stdout)

    def test_qa_marker_regex_does_not_fire_inside_plus_ten(self):
        # AUTO-005 (#57): the near-miss regex matched inside the combined
        # marker, so one body reported a grant of both AND "QA not signed off".
        result = self._scan(self._pr([
            self._review("code and QA +10", state="APPROVED"),
        ]))
        self.assertIn("grant  code+qa", result.stdout)
        self.assertNotIn("TRAP", result.stdout)

    def test_qa_marker_digit_guard_holds_in_scan_pr(self):
        # AUTO-018: on a COMMENTED review the grant comes from the token pair,
        # not from QA_MARKER_RE, so this pins the other scan-pr path that reads
        # the guard: the near-miss trap, which uses QA_TOKEN_RE. Without the
        # `(?!\d)` guard the combined convention would print a false "present
        # but not a bare token" trap. The grant-path guard is pinned by the
        # APPROVED-review test below. Built from parts so this file never
        # carries the literal string.
        result = self._scan(self._pr([self._review("QA +" + "10" + " from me")]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("grant  qa", result.stdout)
        self.assertNotIn("grant  code+qa", result.stdout)
        self.assertNotIn("not a bare token", result.stdout)

    def test_qa_marker_digit_guard_holds_on_an_approved_review(self):
        # AUTO-018: on an APPROVED review the grant is read straight from
        # QA_TOKEN_RE with no tokenizing, so this is the scan-pr path where the
        # `(?!\d)` guard decides the grant. Without it the combined convention
        # also prints `grant  qa`.
        result = self._scan(self._pr([
            self._review("QA +" + "10" + " from me", state="APPROVED"),
        ]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("grant  code+qa", result.stdout)
        self.assertNotIn("grant  qa ", result.stdout)

    def test_qa_marker_regex_has_a_digit_guard(self):
        rp = _load_review_payload_module()
        self.assertIsNotNone(rp.QA_MARKER_RE.search("QA +" + "1"))
        self.assertIsNotNone(rp.QA_MARKER_RE.search("QA\n+" + "1"))
        self.assertIsNone(rp.QA_MARKER_RE.search("QA +" + "10"))
        self.assertIsNone(rp.QA_MARKER_RE.search("QA +" + "12"))

    def test_reversed_security_marker_is_a_trap_not_a_grant(self):
        result = self._scan(self._pr([self._review("+1 security, fine by me")]))
        self.assertNotIn("grant  security", result.stdout)
        self.assertIn("TRAP", result.stdout)
        self.assertIn("reversed", result.stdout)

    def test_backticked_qa_marker_outside_an_approval_is_a_trap(self):
        # F12: Rosie tokenizes, so a backticked marker is an unread marker --
        # but only where the token gate applies, which is not an approval.
        result = self._scan(self._pr([self._review("Ran it. `QA +1`")]))
        self.assertNotIn("grant  qa ", result.stdout)
        self.assertIn("not a bare token", result.stdout)
        # This is the body that emitted two near-miss lines, one of which
        # described the other's case -- so the count assertion belongs here.
        self.assertEqual(result.stdout.count("TRAP"), 1)

    def test_decorated_security_marker_is_a_grant_because_raven_is_untokenized(self):
        # AUTO-002 (#57): Raven matches `security\s*\+1` case-insensitively
        # anywhere in the body. Reporting a bolded marker as unread said the
        # opposite of what the merge tooling does.
        result = self._scan(self._pr([self._review("**security +1**")]))
        self.assertIn("grant  security", result.stdout)
        self.assertNotIn("TRAP", result.stdout)

    def test_backticked_qa_marker_on_an_approval_is_a_grant(self):
        # AUTO-003 (#57): the approval path skips Rosie's token gate (F12).
        result = self._scan(self._pr([
            self._review("| QA | **GRANTED** — `QA +1` |", state="APPROVED"),
        ]))
        self.assertIn("grant  qa ", result.stdout)
        self.assertNotIn("TRAP", result.stdout)

    def test_a_changes_requested_body_grants_nothing(self):
        # AUTO-001 (#57): Raven reads reviews only in APPROVED or COMMENTED.
        result = self._scan(self._pr([
            self._review("security +1 and QA +1", state="CHANGES_REQUESTED"),
        ]))
        self.assertNotIn("grant  security", result.stdout)
        self.assertNotIn("grant  qa ", result.stdout)
        self.assertIn("never reads that body", result.stdout)

    def test_a_changes_requested_body_still_yields_identifiers(self):
        result = self._scan(self._pr([
            self._review("🔴 **TD-009 · Finding(CR):** x",
                         state="CHANGES_REQUESTED"),
        ]))
        self.assertIn("TD-009", result.stdout)

    def test_emphasis_inside_the_qa_pair_is_a_near_miss(self):
        # AUTO-007 (#57): a wrapper inside the pair reads as a grant and is
        # invisible to the token check.
        result = self._scan(self._pr([self._review("QA **+1** from me")]))
        self.assertNotIn("grant  qa ", result.stdout)
        self.assertIn("not a bare token", result.stdout)
        # AUTO-009: one near-miss per marker. Two lines, one of which
        # described the other's case, is worse than one correct line.
        self.assertEqual(result.stdout.count("TRAP"), 1)

    def test_decorated_plus_ten_on_an_approval_is_a_grant(self):
        # AUTO-007 (round 2): the approval path skips the token gate for the
        # QA marker, so applying it to the combined marker made the scan
        # disagree with itself and with SKILL.md on the same body.
        result = self._scan(self._pr([
            self._review("Looks good. `+10`", state="APPROVED"),
        ]))
        self.assertIn("grant  code+qa", result.stdout)
        self.assertNotIn("TRAP", result.stdout)

    def test_plus_ten_outside_an_approval_is_a_near_miss(self):
        result = self._scan(self._pr([self._review("Looks good. +10")]))
        self.assertNotIn("grant  code+qa", result.stdout)
        self.assertIn("outside an approval", result.stdout)

    def test_short_head_is_rejected(self):
        # AUTO-006 (#57): an abbreviated sha silently marked everything stale.
        result = self._scan(self._pr([self._review("QA +1")]), head="d4e5f6a1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("40-character", result.stderr)

    def test_stale_signoff_is_marked_against_the_head(self):
        result = self._scan(self._pr([
            self._review("QA +1", commit=self.OLD),
        ]))
        self.assertIn("STALE", result.stdout)

    def test_current_signoff_is_marked_current(self):
        result = self._scan(self._pr([self._review("QA +1")]))
        self.assertIn("current", result.stdout)

    def test_a_timeline_comment_has_no_commit_to_claim(self):
        result = self._scan(self._pr(comments=[
            {"author": {"login": "reviewer-c"}, "createdAt": "2026-09-03T10:00:00Z",
             "body": "QA +1"},
        ]))
        self.assertIn("grant  qa ", result.stdout)
        self.assertIn("commit-unknown", result.stdout)

    def test_no_signoffs_says_so_rather_than_printing_nothing(self):
        result = self._scan(self._pr([self._review("nice work")]))
        self.assertIn("grant  none", result.stdout)

    def test_identifier_high_water_mark_from_label_position(self):
        result = self._scan(self._pr([
            self._review("🔴 **TD-001 · Finding(CR):** x\n🟡 **TD-003 · Finding(QA):** y"),
        ]))
        self.assertIn("TD-003", result.stdout)

    def test_ticket_keys_do_not_set_the_high_water_mark(self):
        # A five-digit ticket suffix counted as an identifier would mint
        # TD-15362 next.
        result = self._scan(self._pr([
            self._review("🔴 **TD-001 · Finding(CR):** per LK-15361"),
        ]))
        self.assertIn("highest per prefix: TD-001", result.stdout)
        self.assertIn("not counted", result.stdout)
        self.assertIn("LK-15361", result.stdout)

    def test_identifiers_are_read_from_inline_comments_too(self):
        result = self._scan(
            self._pr(),
            inline=[{"body": "🔴 **KC-007 · Finding(CR):** x"}],
        )
        self.assertIn("KC-007", result.stdout)

    def test_two_prefixes_each_get_their_own_high_water_mark(self):
        result = self._scan(self._pr([
            self._review("**TD-001 · Finding(CR):** a\n**KC-004 · Finding(QA):** b"),
        ]))
        self.assertIn("KC-004", result.stdout)
        self.assertIn("TD-001", result.stdout)

    def test_head_override_wins_over_the_fetch(self):
        result = self._scan(self._pr([self._review("QA +1")]), head=self.OLD)
        self.assertIn("STALE", result.stdout)

    def test_an_edited_comment_withholds_only_the_security_marker(self):
        # AUTO-008 (#57): Raven takes a comment marker only when unedited.
        # That rule is Raven's, so it must not zero Rosie's markers too -- a
        # typo fix on a timeline QA grant still counts for Rosie.
        result = self._scan(self._pr(comments=[
            {"author": {"login": "reviewer-c"}, "createdAt": "2026-09-03T10:00:00Z",
             "includesCreatedEdit": True, "body": "security +1 and QA +1"},
        ]))
        self.assertNotIn("grant  security", result.stdout)
        self.assertIn("edited timeline comment", result.stdout)
        self.assertIn("grant  qa ", result.stdout)

    def test_an_edited_comment_with_only_a_qa_marker_traps_nothing(self):
        result = self._scan(self._pr(comments=[
            {"author": {"login": "reviewer-c"}, "createdAt": "2026-09-03T10:00:00Z",
             "includesCreatedEdit": True, "body": "QA +1"},
        ]))
        self.assertIn("grant  qa ", result.stdout)
        self.assertNotIn("TRAP", result.stdout)

    def test_an_unedited_comment_still_grants(self):
        result = self._scan(self._pr(comments=[
            {"author": {"login": "reviewer-c"}, "createdAt": "2026-09-03T10:00:00Z",
             "includesCreatedEdit": False, "body": "security +1"},
        ]))
        self.assertIn("grant  security", result.stdout)

    def test_qa_marker_split_across_lines_on_an_approval_is_a_grant(self):
        # AUTO-003 (round 2): the approval branch matched a literal space, so
        # it was stricter than the token gate it is meant to relax.
        result = self._scan(self._pr([
            self._review("| QA |\n**GRANTED** — QA\n+1 |", state="APPROVED"),
        ]))
        self.assertIn("grant  qa ", result.stdout)

    def test_qa_marker_split_across_lines_outside_an_approval_is_a_grant(self):
        # `_tokens` splits on any whitespace, so a break between the two
        # words was always a grant here. The table promised a near-miss.
        result = self._scan(self._pr([self._review("Ran it.\nQA\n+1")]))
        self.assertIn("grant  qa ", result.stdout)
        self.assertNotIn("TRAP", result.stdout)

    def test_scan_signoffs_is_unit_tested_against_its_trap_list(self):
        module = _load_review_payload_module()
        # An approval reads both markers untokenized and traps neither.
        found = module.scan_signoffs("`QA +1` and `+10`", state="APPROVED")
        self.assertTrue(found["qa"])
        self.assertTrue(found["plus10"])
        self.assertEqual(found["traps"], [])
        # A decorated security marker is a grant with no trap, anywhere.
        found = module.scan_signoffs("**security +1**", state="COMMENTED")
        self.assertTrue(found["security"])
        self.assertEqual(found["traps"], [])
        # The reversed form is a trap and not a grant.
        found = module.scan_signoffs("+1 security", state="COMMENTED")
        self.assertFalse(found["security"])
        self.assertEqual(len(found["traps"]), 1)

    def test_needs_at_least_one_source(self):
        result = self._scan()
        self.assertEqual(result.returncode, 1)
        self.assertIn("needs --pr, --inline-comments, or both", result.stderr)


class TestAccidentalReferenceGuard(unittest.TestCase):
    """References GitHub renders live, and the code that hides them."""

    def setUp(self):
        self.module = _load_review_payload_module()
        # Split so this file never carries a live mention or issue reference.
        self.at = "@"
        self.hash = "#"

    def _flagged(self, text):
        errors, _used = self.module.find_accidental_references(text)
        return errors

    def test_controls_are_flagged(self):
        self.assertTrue(self._flagged(f"cc {self.at}octocat please look"))
        self.assertTrue(self._flagged("see #12"))

    def test_login_may_start_with_a_digit(self):
        errors = self._flagged(f"cc {self.at}1password-dev for this")
        self.assertEqual(errors, [f"accidental reference '{self.at}1password-dev'"])

    def test_cross_repo_reference_is_flagged(self):
        errors = self._flagged("see Workiva/agent-skills#12 for context")
        self.assertEqual(errors, ["accidental reference 'Workiva/agent-skills#12'"])

    def test_cross_repo_reference_can_be_licensed(self):
        errors, used = self.module.find_accidental_references(
            "see Workiva/agent-skills#12",
            frozenset({"Workiva/agent-skills#12"}),
        )
        self.assertEqual((errors, used), ([], {"Workiva/agent-skills#12"}))

    def test_cross_repo_shape_inside_urls_and_code_is_not_flagged(self):
        for text in (
            "see https://example.com/docs#12 for the page",
            "see https://github.com/Workiva/agent-skills#12 for the page",
            "see `Workiva/agent-skills#12` quoted",
        ):
            with self.subTest(text=text):
                self.assertEqual(self._flagged(text), [])

    def test_lone_backticks_in_separate_paragraphs_hide_nothing(self):
        text = (
            "The `foo helper is odd.\n\n"
            f"cc {self.at}octocat please look.\n\n"
            "Use the bar` form."
        )
        self.assertEqual(
            self._flagged(text), [f"accidental reference '{self.at}octocat'"],
        )

    def test_double_backtick_quote_is_not_flagged(self):
        # A span closes with a run of its own length, so GitHub renders these as
        # plain code and the guard must not stop them.
        for text in (
            f"see ``octocat/Hello-World{self.hash}1`` quoted",
            f"see ``{self.at}octocat`` quoted",
            f"see ``a`b {self.at}octocat`` quoted",
        ):
            with self.subTest(text=text):
                self.assertEqual(self._flagged(text), [])

    def test_lone_backtick_before_double_span_does_not_hide_a_mention(self):
        for text, token in (
            (f"a ` b {self.at}octocat ``c``", f"{self.at}octocat"),
            (f"it` is {self.hash}5 and ``code``", f"{self.hash}5"),
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    self._flagged(text), [f"accidental reference '{token}'"],
                )

    def test_lone_backtick_before_a_fence_does_not_hide_a_mention(self):
        fence = "`" * 3
        text = (
            f"a stray ` here\n{fence}\ncode\n{fence}\n"
            f"cc {self.at}octocat then `y`"
        )
        self.assertEqual(
            self._flagged(text), [f"accidental reference '{self.at}octocat'"],
        )

    def test_backtick_whose_closer_is_inside_a_fence_is_lone(self):
        fence = "`" * 3
        text = (
            f"stray ` and {self.at}octocat here\n{fence}\nx ` y\n{fence}\n"
        )
        self.assertEqual(
            self._flagged(text), [f"accidental reference '{self.at}octocat'"],
        )

    def test_cross_repo_reference_after_colon_or_dot_is_flagged(self):
        for prefix in ("ref:", "x.", "a.b."):
            with self.subTest(prefix=prefix):
                self.assertEqual(
                    self._flagged(f"{prefix}octocat/Hello-World{self.hash}1"),
                    [f"accidental reference 'octocat/Hello-World{self.hash}1'"],
                )

    def test_cross_repo_shape_inside_url_or_www_host_is_not_flagged(self):
        for text in (
            f"see https://example.com/docs{self.hash}12 here",
            f"see (https://example.com/docs{self.hash}12) here",
            f"see www.example.com/octocat{self.hash}12 here",
            f"see foo_octocat/Hello-World{self.hash}1 here",
        ):
            with self.subTest(text=text):
                self.assertEqual(self._flagged(text), [])

    def test_inline_and_fenced_code_still_protect_references(self):
        for text in (
            f"annotation `{self.at}Column` and `#12` stay quiet",
            f"two paragraphs\n\nwith `{self.at}Column`\n\neach quoted `#12` fine",
            f"```\nsome code\n\ncc {self.at}octocat in a fence with a blank line\n```\n",
            f"a stray ` in a fence:\n```\ncc {self.at}octocat\n```\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(self._flagged(text), [])


class TestNonUtf8Input(unittest.TestCase):
    """A file that is not UTF-8 stops with a `STOP:` line, not a traceback."""

    def test_reads_report_stop_instead_of_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = root / "bad.bin"
            bad.write_bytes(b"\xff\xfe not utf-8")
            good = root / "good.json"
            good.write_text("[]\n", encoding="utf-8")
            output = root / "out.md"
            cases = {
                "verify": [
                    "verify", "--payload", bad,
                    "--code-consent", "no", "--qa-consent", "no",
                    "--security-consent", "no", "--post-code", "no",
                    "--post-qa", "no", "--post-security", "no",
                ],
                "scan-pr --pr": ["scan-pr", "--pr", bad],
                "scan-pr --inline-comments": ["scan-pr", "--inline-comments", bad],
                "check-anchors diff": [
                    "check-anchors", "--diff", bad, "--comments", good,
                ],
                "check-anchors comments": [
                    "check-anchors", "--diff", good, "--comments", bad,
                ],
                "link --body": [
                    "link", "--body", bad, "--links", root / "links.json",
                    "--output", output,
                ],
                "link --links": [
                    "link", "--body", good, "--links", bad, "--output", output,
                ],
                "link --from-comments": [
                    "link", "--body", good, "--from-comments", bad,
                    "--review-id", "1", "--output", output,
                ],
            }
            (root / "links.json").write_text("{}\n", encoding="utf-8")
            for name, args in cases.items():
                with self.subTest(command=name):
                    result = subprocess.run(
                        [sys.executable, str(SCRIPT), *map(str, args)],
                        capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT,
                    )
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertRegex(result.stderr, r"STOP: cannot read")
                    self.assertNotIn("Traceback", result.stderr)


class TestEscapedBackticks(unittest.TestCase):
    """A backslash-escaped backtick is literal, so it hides nothing."""

    def setUp(self):
        self.module = _load_review_payload_module()
        # Split so this file never carries a live mention.
        self.at = "@"

    def _flagged(self, text):
        return self.module.find_accidental_references(text)[0]

    def test_escaped_backticks_do_not_hide_a_mention(self):
        text = "cc \\`" + self.at + "octocat\\` please"
        self.assertEqual(
            self._flagged(text), [f"accidental reference '{self.at}octocat'"],
        )

    def test_real_code_span_still_hides_a_mention(self):
        self.assertEqual(self._flagged(f"cc `{self.at}octocat` please"), [])

    def test_escaped_backslash_before_a_backtick_still_opens_a_span(self):
        # `\\` is a literal backslash, so the backtick after it is a real opener.
        text = "path \\\\`" + self.at + "octocat` here"
        self.assertEqual(self._flagged(text), [])

    def test_backslash_inside_a_span_does_not_stop_it_closing(self):
        text = "`a\\` then " + self.at + "octocat"
        self.assertEqual(
            self._flagged(text), [f"accidental reference '{self.at}octocat'"],
        )

    def test_escaped_first_backtick_of_a_longer_run_leaves_the_rest_as_opener(self):
        # The escaped first backtick is literal; the second opens a one-tick
        # span that the single closing tick ends.
        text = "x \\``" + self.at + "octocat` y"
        self.assertEqual(self._flagged(text), [])
        # A two-tick closer does not match a one-tick opener, so nothing hides it.
        text = "x \\``" + self.at + "octocat`` y"
        self.assertEqual(
            self._flagged(text), [f"accidental reference '{self.at}octocat'"],
        )


class TestCommitIdRegex(unittest.TestCase):
    def setUp(self):
        self.module = _load_review_payload_module()

    def test_trailing_newline_is_rejected(self):
        self.assertIsNone(self.module.COMMIT_ID_RE.match(COMMIT_ID + "\n"))

    def test_plain_sha_is_accepted(self):
        self.assertIsNotNone(self.module.COMMIT_ID_RE.match(COMMIT_ID))

    def test_assemble_rejects_a_sha_with_a_trailing_newline(self):
        errors = self.module.validate_payload({
            "event": "COMMENT",
            "commit_id": COMMIT_ID + "\n",
            "body": stamp_test_watermark("Body.\n"),
            "comments": [],
        })
        self.assertTrue(any("invalid commit_id" in e for e in errors), errors)


class TestVerifyReply(unittest.TestCase):
    """verify-reply gives a lone thread reply the checks a review gets."""

    def setUp(self):
        self.module = _load_review_payload_module()
        self.at = "@"
        self.lead = self.module.AUTO_REPLY_LEAD_IN

    def _check(self, text, mode="guided", stamp=True, allow=()):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reply.md"
            path.write_text(
                stamp_test_watermark(text) if stamp else text, encoding="utf-8",
            )
            return self.module.verify_reply(path, mode, frozenset(allow))

    def _cli(self, text, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reply.md"
            path.write_text(stamp_test_watermark(text), encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(SCRIPT), "verify-reply", "--body", str(path), *extra],
                capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT,
            )

    def test_plain_guided_reply_passes(self):
        self.assertEqual(self._check("Retry covers 5xx now.\n"), [])

    def test_auto_reply_with_lead_in_passes(self):
        self.assertEqual(self._check(f"{self.lead}\n\nRetry covers 5xx.\n", "auto"), [])

    def test_auto_reply_without_lead_in_fails(self):
        errors = self._check("Retry covers 5xx now.\n", "auto")
        self.assertTrue(any("must open with" in e for e in errors), errors)

    def test_auto_reply_with_lead_in_not_on_the_first_line_fails(self):
        errors = self._check(f"Retry covers 5xx.\n\n{self.lead}\n", "auto")
        self.assertTrue(any("must open with" in e for e in errors), errors)

    def test_unstamped_reply_fails(self):
        errors = self._check("Retry covers 5xx now.\n", stamp=False)
        self.assertTrue(any("watermark is missing" in e for e in errors), errors)

    def test_mention_in_reply_fails(self):
        errors = self._check(f"cc {self.at}octocat please\n")
        self.assertTrue(any("accidental reference" in e for e in errors), errors)

    def test_escaped_backtick_mention_in_reply_fails(self):
        errors = self._check("cc \\`" + self.at + "octocat\\` please\n")
        self.assertTrue(any("accidental reference" in e for e in errors), errors)

    def test_licensed_mention_passes_and_stale_licence_fails(self):
        ok = self._check(f"cc {self.at}octocat\n", allow=[f"{self.at}octocat"])
        self.assertEqual(ok, [])
        stale = self._check("No mention.\n", allow=[f"{self.at}octocat"])
        self.assertTrue(any("unused --allow-reference" in e for e in stale), stale)

    def test_sign_off_markers_fail_in_both_modes(self):
        for mode in ("guided", "auto"):
            for marker in ("QA +1", "security +1", "+1 security"):
                with self.subTest(mode=mode, marker=marker):
                    lead = f"{self.lead}\n\n" if mode == "auto" else ""
                    errors = self._check(f"{lead}Looks fine. {marker}\n", mode)
                    self.assertIn("reply forbids sign-off markers", errors)

    def test_blocks_line_fails_only_in_auto(self):
        body = "Still blocking.\n\n_Blocks:_ code review\n"
        self.assertEqual(self._check(body), [])
        errors = self._check(f"{self.lead}\n\n{body}", "auto")
        self.assertIn("reply forbids _Blocks:_ line in auto mode", errors)

    def test_cli_exit_codes_and_no_traceback(self):
        ok = self._cli("Fine.\n")
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, "reply verified"))
        bad = self._cli("Fine.\n", "--mode", "auto")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("STOP:", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)

    def test_missing_file_stops_cleanly(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "verify-reply", "--body", "/nonexistent/x.md"],
            capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("STOP: cannot read", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
