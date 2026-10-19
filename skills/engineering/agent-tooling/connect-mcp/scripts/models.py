"""Shared types for connect-mcp: verdict, status, transport, and the catalog and refusal errors."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal


Status = Literal["ok", "needs-auth", "broken", "unreachable"]


Transport = Callable[[str, dict[str, str], bytes], tuple[int, dict[str, str], bytes]]


ClientRun = Callable[[list[str], Mapping[str, str]], tuple[int, str]]


PATH_ENV_TOKEN = "env-token"


PATH_CLIENT = "client-native"


PATH_NONE = "none"


class CatalogError(Exception):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("\n".join(errors))


class Refused(Exception):
    pass


@dataclass(frozen=True)
class Verdict:
    server: str
    status: Status
    path: str
    detail: str
