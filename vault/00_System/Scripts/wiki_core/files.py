"""Small shared primitives for local files. Importing never discovers or changes a vault."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import tempfile
import time

def local_path(root: Path, relative: str, under: str = "") -> Path:
    """Require an actual relative path; reject traversal, symlinks and junctions."""
    value = str(relative or "").replace("\\", "/")
    segments = value.split("/")
    if (not value or ":" in value or any(p in {"", ".", ".."} or
            p.rstrip(" .") != p or PureWindowsPath(p).is_reserved() for p in segments)):
        raise ValueError(f"Unsafe relative path: {value!r}")
    base = root.resolve()
    target = base / value
    if not target.is_relative_to(base / under):
        raise ValueError(f"Outside {under}: {value}")
    check = base
    for part in segments:
        check = check / part
        if check.is_symlink() or check.resolve() != check:
            raise ValueError(f"Redirected path: {value}")
    return target


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compute_sha256(filepath: Path) -> str | None:
    try:
        return sha256_file(filepath)
    except FileNotFoundError:
        return None


def replace_local(source, target) -> None:
    """Bounded retry for transient Windows sharing violations; no copy/delete fallback."""
    for delay in (0.02, 0.06, 0.15, None):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            if delay is None or getattr(exc, "winerror", None) not in {5, 32}:
                raise
            time.sleep(delay)


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".wiki-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        replace_local(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write_text(path: Path, text: str) -> None:
    atomic_write(path, text.encode("utf-8"))


def write_json(path: Path, data: dict) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
