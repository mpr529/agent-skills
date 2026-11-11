"""The suite runs git under a configuration it controls.

``conftest.py`` replaces the host's git configuration for the whole session.
These tests pin that, because the failure it prevents is slow rather than loud:
a host that signs every commit or runs a filesystem monitor makes each of the
suite's git calls pay for it, and a host with no identity makes commits fail.
"""

import os
import subprocess


def _git(*args, cwd=None):
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True
    )


def test_global_git_config_holds_only_the_test_identity():
    listed = _git("config", "--global", "--list")

    assert listed.stdout.splitlines() == [
        "user.name=Plugin Tests",
        "user.email=plugin-tests@example.com",
    ]


def test_system_git_config_is_not_read():
    assert os.environ.get("GIT_CONFIG_NOSYSTEM") == "1"


def test_a_commit_uses_the_test_identity_and_is_not_signed(tmp_path):
    _git("init", cwd=tmp_path)
    committed = _git("commit", "--allow-empty", "-m", "probe", cwd=tmp_path)
    assert committed.returncode == 0, committed.stderr

    raw = _git("cat-file", "commit", "HEAD", cwd=tmp_path).stdout
    assert "author Plugin Tests <plugin-tests@example.com>" in raw
    assert "gpgsig" not in raw
