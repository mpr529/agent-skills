"""Shared setup for the plugin tests.

Every test runs git under the same configuration, whatever the host has. A
cloud VM's global config can sign each commit through an external program and
run a filesystem monitor, which turns this suite from seconds into minutes, and
a host with no identity makes every commit fail.
"""

import pytest


@pytest.fixture(autouse=True, scope="session")
def hermetic_git(tmp_path_factory):
    config = tmp_path_factory.mktemp("git") / "config"
    config.write_text(
        "[user]\n\tname = Plugin Tests\n\temail = plugin-tests@example.com\n",
        encoding="utf-8",
    )
    patch = pytest.MonkeyPatch()
    patch.setenv("GIT_CONFIG_GLOBAL", str(config))
    patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    yield
    patch.undo()
