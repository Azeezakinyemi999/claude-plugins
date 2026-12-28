"""JSON state files: atomic writes, an exclusive lock and canonical hashes.

Standard library only, Python 3.8+, so the guard hook can import it on any
machine. Nothing here talks to the network.
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import os
import secrets
import re
import tempfile
from pathlib import Path
from typing import Any, Iterator, Optional

try:  # POSIX only; on Windows the lock degrades to a no-op.
    import fcntl  # type: ignore
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore


def now() -> str:
    """UTC timestamp, second precision, ISO 8601 with Z."""
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str, nbytes: int = 4) -> str:
    return f"{prefix}-{secrets.token_hex(nbytes)}"


def _drop_nulls(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _drop_nulls(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_drop_nulls(v) for v in obj]
    return obj


def canonical(obj: Any) -> str:
    """Stable text form: nulls dropped from objects, keys sorted, no spaces."""
    return json.dumps(_drop_nulls(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(obj: Any) -> str:
    return sha256_text(canonical(obj))


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def short_tool_name(tool: str) -> str:
    """'mcp__heygen__create_video_from_avatar' -> 'create_video_from_avatar'.

    MCP tool names differ by how the server is attached (direct or through a
    plugin), so approvals store the bare tool name.
    """
    return tool.rsplit("__", 1)[-1] if "__" in tool else tool


def request_sha256(tool: str, tool_input: Any) -> str:
    """The hash an approval is bound to: tool name plus its exact input."""
    return sha256_json({"tool": short_tool_name(tool), "input": tool_input})


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


_CREDENTIAL = re.compile(
    r"(?i)\b(?:bearer\s+(?!of\b)[^\s]+|(?:api[_-]?key|(?:access|refresh|id)[_-]?token|token|password|"
    r"client_secret|x-amz-signature|signature|sig)\s*[:=]\s*[^\s]+|https?://[^/\s]+:[^/\s]+@)"
)


def check_private_fields(value: Any) -> None:
    """Refuse common credentials in workspace state without echoing the value."""
    if isinstance(value, dict):
        for key, child in value.items():
            if child and _CREDENTIAL.search(str(key) + "=value"):
                raise ValueError("Remove credential fields before saving workspace data")
            check_private_fields(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            check_private_fields(child)
    elif isinstance(value, str) and _CREDENTIAL.search(value):
        raise ValueError("Remove credentials or signed links before saving workspace data")


def write_json(path: Path, data: Any) -> None:
    """Write atomically: temp file in the same folder, fsync, rename."""
    check_private_fields(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def append_jsonl(path: Path, record: dict) -> None:
    check_private_fields(record)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


@contextlib.contextmanager
def locked(lock_path: Path, timeout_s: Optional[float] = None) -> Iterator[None]:
    """Exclusive advisory lock on a lock file, released on exit. The wait is
    30 s unless GRADVAULT_LOCK_TIMEOUT_S says otherwise; then TimeoutError.
    The operating system drops the lock when its holder exits, so a crash
    never leaves a stale lock behind."""
    import time

    if timeout_s is None:
        try:
            timeout_s = float(os.environ.get("GRADVAULT_LOCK_TIMEOUT_S", "30"))
        except ValueError:
            timeout_s = 30.0
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+") as fh:
        if fcntl is None:  # pragma: no cover
            yield
            return
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"could not lock {lock_path} within {timeout_s:.0f}s")
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
