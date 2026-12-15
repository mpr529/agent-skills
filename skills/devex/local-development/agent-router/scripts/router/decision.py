from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Literal, Mapping, get_args

Tool = Literal["cursor"]
Fallback = Literal["none", "unknown_class"]

PROMPT_BEARING_KEYS = frozenset(
    {"prompt", "prompts", "usertext", "userprompt", "usermessage", "message", "messages"}
)

_KEY_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def _require_member(name: str, value: object, allowed: object) -> None:
    options = get_args(allowed)
    if value not in options:
        raise ValueError(f"{name} must be one of {options}, got {value!r}")


def _is_filled(value: object) -> bool:
    return isinstance(value, str) and any(c.isprintable() and not c.isspace() for c in value)


def _plain_str(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string, got {type(value).__name__}")
    return str.__str__(value)


def _is_prompt_bearing(key: str) -> bool:
    if not key.isascii():
        return True
    words = [w.casefold() for w in _KEY_WORD.findall(key)]
    names = {"".join(words), *words, *(a + b for a, b in zip(words, words[1:]))}
    return not PROMPT_BEARING_KEYS.isdisjoint(names)


def _string_pairs(extra: Mapping[str, str] | Iterable[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    if isinstance(extra, (str, bytes)):
        raise TypeError("RunMeta extra must be a mapping or (key, value) pairs, not a bare string")
    items = list(extra.items()) if isinstance(extra, Mapping) else list(extra)
    pairs = []
    for item in items:
        if not isinstance(item, tuple) or len(item) != 2:
            raise TypeError("RunMeta extra entries must be (key, value) pairs")
        pairs.append((_plain_str("RunMeta extra key", item[0]), _plain_str("RunMeta extra value", item[1])))
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("RunMeta extra keys must be unique")
    return tuple(sorted(pairs))


@dataclass(frozen=True)
class Turn:
    """The user's first prompt, exactly as it arrived on stdin."""

    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("Turn text must be a string")
        if self.text == "":
            raise ValueError("the turn is empty, so there is no prompt to route")


@dataclass(frozen=True)
class Proposal:
    """The classifier's pick: a work-type class ID from the model table, or another ID that falls back."""

    work_class: str
    reason: str

    def __post_init__(self) -> None:
        if not _is_filled(self.work_class):
            raise ValueError("work_class must be a non-empty string")
        if not _is_filled(self.reason):
            raise ValueError("reason must be a non-empty string")


@dataclass(frozen=True)
class ModelChoice:
    """The class the router settled on and the model it runs on. Inherit means the current model keeps the task."""

    work_class: str
    model: str
    effort: str
    fallback: Fallback = "none"

    def __post_init__(self) -> None:
        _require_member("fallback", self.fallback, Fallback)
        if not _is_filled(self.work_class) or not _is_filled(self.model):
            raise ValueError("a model choice needs a class and a model")
        if self.model == "inherit" and self.effort != "":
            raise ValueError("inherit carries no effort, because the current model keeps its own")


@dataclass(frozen=True)
class Dispatch:
    """The model choice plus the prompt, forwarded byte for byte."""

    choice: ModelChoice
    prompt: str
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, str) or self.prompt == "":
            raise ValueError("a dispatch forwards a non-empty prompt")


@dataclass(frozen=True)
class RunMeta:
    run_id: str
    tool: Tool
    model_id: str | None = None
    table_sha: str | None = None
    router_sha: str | None = None
    extra: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not _is_filled(self.run_id):
            raise ValueError("run_id must be a non-empty string")
        _require_member("tool", self.tool, Tool)
        for name in ("model_id", "table_sha", "router_sha"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        pairs = _string_pairs(self.extra)
        banned = [key for key, _ in pairs if _is_prompt_bearing(key)]
        if banned:
            raise ValueError(f"RunMeta cannot carry user text, rejected keys: {banned}")
        object.__setattr__(self, "extra", pairs)
