"""Writes a client's MCP config safely: a sibling lock, an atomic replace, and a refusal when the file changed."""

from __future__ import annotations

import contextlib
import json
import os
import stat
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO

from models import CatalogError, Refused


try:
    import fcntl
except ImportError:
    fcntl = None


_LOCK_TIMEOUT_S = 5.0


def _target(path: Path) -> Path:
    return path.resolve() if path.is_symlink() else path


def _current_text(config: Path) -> str | None:
    return config.read_text(encoding="utf-8") if config.is_file() else None


def _indent_unit(raw: str | None) -> int | str:
    for line in (raw or "").splitlines():
        body = line.lstrip(" \t")
        if body and body != line:
            lead = line[: len(line) - len(body)]
            return "\t" if lead.startswith("\t") else len(lead)
    return 2


def _render(data: dict, raw: str | None) -> str:
    text = json.dumps(data, indent=_indent_unit(raw))
    return text + "\n" if raw is None or raw.endswith("\n") else text


def _write_atomic(path: Path, text: str, expect: str | None, label: str) -> None:
    target = _target(path)
    tmp: str | None = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=target.parent,
            prefix="." + target.name + ".",
            suffix=".tmp",
        )
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if target.exists():
            os.chmod(tmp, stat.S_IMODE(target.stat().st_mode))
        # Claude Code writes this file without our lock, so the target can change
        # while we merge.
        if _current_text(target) != expect:
            raise Refused(
                f"{label} changed while apply was running; nothing written to it, run apply again"
            )
        # os.replace is atomic on one filesystem; a crash leaves the old or new file intact.
        os.replace(tmp, target)
        tmp = None
    except Exception:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _wait_or_refuse(deadline: float, refusal: str) -> None:
    if time.monotonic() >= deadline:
        raise Refused(refusal)
    time.sleep(0.05)


@contextlib.contextmanager
def _config_lock(config: Path, label: str) -> Iterator[None]:
    target = _target(config)
    target.parent.mkdir(parents=True, exist_ok=True)
    # A sibling, not the target: os.replace swaps the target's inode, so a lock
    # held on the target would stop guarding it after the first write.
    lock = target.with_name(target.name + ".lock")
    refusal = f"{label} is locked by another apply ({lock.name}); nothing written, run apply again"
    deadline = time.monotonic() + _LOCK_TIMEOUT_S
    if fcntl is None:
        while True:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except FileExistsError:
                _wait_or_refuse(deadline, refusal)
        try:
            yield
        finally:
            lock.unlink()
        return
    handle = _acquire_flock(lock, deadline, refusal)
    try:
        yield
    finally:
        if _lock_is_current(lock, handle):
            lock.unlink()
        handle.close()


def _acquire_flock(lock: Path, deadline: float, refusal: str) -> TextIO:
    while True:
        handle = open(lock, "a", encoding="utf-8")
        try:
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    _wait_or_refuse(deadline, refusal)
        except BaseException:
            handle.close()
            raise
        if _lock_is_current(lock, handle):
            return handle
        handle.close()
        _wait_or_refuse(deadline, refusal)


def _lock_is_current(lock: Path, handle: TextIO) -> bool:
    try:
        return os.path.samestat(os.stat(lock), os.fstat(handle.fileno()))
    except FileNotFoundError:
        return False


def _read_config_object(config: Path, label: str) -> tuple[dict[str, Any], str | None]:
    if not config.is_file():
        return {}, None
    try:
        raw = config.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogError([f"cannot read {label}"]) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogError([f"cannot read {label}"]) from exc
    if not isinstance(data, dict):
        raise CatalogError([f"cannot read {label}"])
    return data, raw
