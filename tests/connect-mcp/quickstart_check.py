#!/usr/bin/env python3
"""Gates skills/engineering/agent-tooling/connect-mcp/quickstart.md on verify statuses and on what the text must not paste.

Usage: python3 tests/connect-mcp/quickstart_check.py [selftest]
"""

import importlib.util
import re
import sys
from pathlib import Path
from typing import Any, get_args
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[2]
QUICKSTART = REPO / "skills/engineering/agent-tooling/connect-mcp/quickstart.md"
CONNECT = REPO / "skills/engineering/agent-tooling/connect-mcp/scripts/connect.py"
SERVERS = REPO / "skills/engineering/agent-tooling/connect-mcp/references/servers.json"

MISSING = "quickstart: missing skills/engineering/agent-tooling/connect-mcp/quickstart.md"
STATUS_HEADING = "## How to read each verify status"
BULLET_RE = re.compile(r"- `([^`]+)` means\b")
PHRASE_RE = re.compile(r"\bstatus(?:[ \t]+(?:is|means))?[ \t]+`([^`\s]+)`", re.IGNORECASE)
HEADING_RE = re.compile(r"#{1,2} ")
URL_RE = re.compile(r"https?://")
ACCOUNT_RE = re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+")
TOKEN_RE = re.compile(r"\b(token|sign[ -]in|signed[ -]in|admin|desktop app|authenticate|re-authorize)\b", re.IGNORECASE)


def load_inputs() -> tuple[tuple[str, ...], list[Any]]:
    spec = importlib.util.spec_from_file_location("connect", CONNECT)
    connect = importlib.util.module_from_spec(spec)
    sys.modules["connect"] = connect
    spec.loader.exec_module(connect)
    hosted = [s for s in connect.load(SERVERS).servers if isinstance(s, connect.Hosted)]
    return get_args(connect.Status), hosted


def read_text() -> str | None:
    return QUICKSTART.read_text(encoding="utf-8") if QUICKSTART.exists() else None


def section(lines: list[str]) -> range:
    heads = [i for i, line in enumerate(lines) if line.strip() == STATUS_HEADING]
    if not heads:
        return range(0)
    start = heads[0] + 1
    end = next((i for i in range(start, len(lines)) if HEADING_RE.match(lines[i])), len(lines))
    return range(start, end)


def bullets(lines: list[str]) -> list[str]:
    matches = (BULLET_RE.match(lines[i]) for i in section(lines))
    return [m.group(1) for m in matches if m]


def blocks(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    name, body = "(top)", []
    for line in text.split("\n"):
        if line.startswith(("## ", "### ")):
            out.append((name, "\n".join(body)))
            name, body = line.lstrip("#").strip(), []
        body.append(line)
    out.append((name, "\n".join(body)))
    return out


def rule_status_emitted(text: str, statuses: tuple[str, ...]) -> list[str]:
    names = dict.fromkeys(bullets(text.split("\n")) + PHRASE_RE.findall(text))
    return [f"status-not-emitted: {n} is not a status verify emits" for n in names if n not in statuses]


def rule_status_undocumented(text: str, statuses: tuple[str, ...]) -> list[str]:
    documented = bullets(text.split("\n"))
    return [
        f"status-undocumented: {s} has no bullet under How to read each verify status"
        for s in statuses
        if s not in documented
    ]


def rule_unconfirmed(text: str) -> list[str]:
    return ["unconfirmed-named: the quickstart names unconfirmed"] if "unconfirmed" in text.lower() else []


def rule_server_urls(text: str, hosted: list[Any]) -> list[str]:
    pasted: list[str] = []
    for server in hosted:
        host = urlparse(server.url).netloc
        pasted += [v for v in (server.url, host) if v and v in text][:1]
    return [f"server-url-pasted: {v} from servers.json" for v in dict.fromkeys(pasted)]


def rule_url(text: str) -> list[str]:
    return ["url-pasted: a URL scheme appears"] if URL_RE.search(text) else []


def rule_account(text: str) -> list[str]:
    return ["account-pasted: an email-like account appears"] if ACCOUNT_RE.search(text) else []


def rule_token(text: str) -> list[str]:
    return [f"token-step-unmarked: {name} needs an UNVERIFIED line" for name, body in blocks(text)
            if TOKEN_RE.search(body) and "UNVERIFIED" not in body]


def check(text: str, statuses: tuple[str, ...], hosted: list[Any]) -> list[str]:
    return (
        rule_status_emitted(text, statuses) + rule_status_undocumented(text, statuses)
        + rule_unconfirmed(text) + rule_server_urls(text, hosted) + rule_url(text)
        + rule_account(text) + rule_token(text)
    )


def mutations(text: str, hosted: list[Any]) -> list[tuple[str, str]]:
    lines = text.split("\n")
    first = next((i for i in section(lines) if BULLET_RE.match(lines[i])), None)
    fake = ["- `timed-out` means the server did not answer in time."]
    grown = lines if first is None else lines[: first + 1] + fake + lines[first + 1 :]
    dropped = [line for line in lines if not line.startswith("- `ok` means")]
    return [
        ("status-not-emitted", "\n".join(grown)),
        ("status-undocumented", "\n".join(dropped)),
        ("unconfirmed-named", text + "\nThe server stays unconfirmed.\n"),
        ("server-url-pasted", text + f"\n{hosted[0].url}\n"),
        ("url-pasted", text + "\nSee https://example.com/mcp for details.\n"),
        ("account-pasted", text + "\nContact owner@example.com for access.\n"),
        ("token-step-unmarked", text.replace("UNVERIFIED", "checked")),
    ]


def main() -> int:
    text = read_text()
    if text is None:
        print(MISSING)
        return 1
    problems = check(text, *load_inputs())
    if problems:
        for problem in problems:
            print(problem)
        return 1
    print("quickstart: ok (7 rules)")
    return 0


def selftest() -> int:
    text = read_text()
    if text is None:
        print(MISSING)
        print("selftest: FAILED")
        return 1
    statuses, hosted = load_inputs()
    problems = check(text, statuses, hosted)
    documented = bullets(text.split("\n"))
    for problem in problems:
        print(problem)
    results = [not problems and bool(documented)]
    if results[0]:
        print("ok: quickstart passes every rule")
    for rule, mutated in mutations(text, hosted):
        caught = any(p.startswith(f"{rule}:") for p in check(mutated, statuses, hosted))
        print(f"bite {rule}: {'caught' if caught else 'MISSED'}")
        results.append(caught)
    if all(results):
        print(f"selftest: ok ({len(results)} checks)")
        return 0
    print("selftest: FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["selftest"] else main())
