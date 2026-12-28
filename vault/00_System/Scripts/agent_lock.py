#!/usr/bin/env python3
"""Atomic project-local writer coordination for My_LLM_Wiki agents."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
from wiki_core.files import atomic_write, local_path, sha256_file, write_text
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCK_NAME = ".ai-lock.json"
GUARD_NAME = ".ai-lock.guard"
PROJECTION_NAME = ".ai-working.md"
VALID_STATES = {"idle", "active", "handoff"}


class LockError(RuntimeError):
    """Expected coordination failure with a stable exit code."""

    def __init__(self, message: str, exit_code: int = 3):
        super().__init__(message)
        self.exit_code = exit_code


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_relpath(value: str) -> str:
    raw = value.replace("\\", "/").strip()
    path = PurePosixPath(raw)
    windows_absolute = ":" in raw or raw.startswith("//") or re.search(r"[\x00-\x1f*?]", raw)
    if not raw or windows_absolute or path.is_absolute() or ".." in path.parts:
        raise LockError(f"unsafe project-relative path: {value!r}", 2)
    normalized = path.as_posix().rstrip("/")
    if normalized in {"", "."}:
        raise LockError(f"unsafe project-relative path: {value!r}", 2)
    return normalized


def path_covers(parent: str, child: str) -> bool:
    parent, child = (os.path.normcase(p).replace("\\", "/") for p in (parent, child))
    return child == parent or child.startswith(parent.rstrip("/") + "/")


def _json_bytes(data: dict) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


class AgentLock:
    def __init__(self, root: Path = PROJECT_ROOT):
        self.root = root.resolve()
        self.lock_path = self.root / LOCK_NAME
        self.guard_path = self.root / GUARD_NAME
        self.projection_path = self.root / PROJECTION_NAME

    def _read(self) -> dict | None:
        if not self.lock_path.exists():
            return None
        try:
            data = json.loads(self.lock_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LockError(f"cannot parse {LOCK_NAME}: {exc}") from exc
        if data.get("status") not in VALID_STATES - {"idle"}:
            raise LockError(f"invalid lock status: {data.get('status')!r}")
        return data

    @contextmanager
    def _guard(self):
        try:
            fd = os.open(self.guard_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise LockError("lock transition already in progress", 1) from exc
        try:
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.fsync(fd)
            yield
        finally:
            os.close(fd)
            self.guard_path.unlink(missing_ok=True)

    def _persist(self, state: dict) -> dict:
        state["updated_at"] = now_utc()
        atomic_write(self.lock_path, _json_bytes(state))
        self._write_projection(state)
        return state

    def _write_projection(self, state: dict | None, note: str | None = None) -> None:
        if state is None:
            text = (
                "---\nstatus: idle\ntask_id: null\nagent: none\n"
                "allowed_paths: []\nstarted_at: null\nupdated_at: null\n---\n\n"
                "# Local AI Working State\n\nNo active writer.\n"
            )
        else:
            lines = [
                "---",
                f"status: {state['status']}",
                f"task_id: {state['task_id']}",
                f"agent: {state['agent']}",
                f"owner_id: {state['owner_id']}",
                f"pid: {state.get('pid')}",
                "allowed_paths:",
            ]
            lines.extend(f"  - {path}" for path in state.get("allowed_paths", []))
            lines.extend([
                f"started_at: {state['created_at']}",
                f"updated_at: {state['updated_at']}",
                f"handoff_to: {state.get('handoff_to') or 'null'}",
                "---",
                "",
                "# Local AI Working State",
                "",
                "Machine lock: `.ai-lock.json`. This file is a human-readable projection only.",
            ])
            if note:
                lines.extend(["", f"Note: {note}"])
            text = "\n".join(lines) + "\n"
        write_text(self.projection_path, text)

    def _dirty_paths(self) -> list[str]:
        try:
            top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=self.root, capture_output=True, check=True)
            if Path(top.stdout.decode("utf-8").strip()).resolve() != self.root.resolve():
                raise LockError("Use a dedicated Git root for this vault", 2)
            result = subprocess.run(
                ["git", "--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                cwd=self.root, capture_output=True, check=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise LockError("cannot inventory Git working tree", 2) from exc
        entries = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
        paths: list[str] = []
        skip_rename_source = False
        for entry in entries:
            if not entry:
                continue
            if skip_rename_source:
                skip_rename_source = False
                continue
            if len(entry) < 4:
                continue
            status = entry[:2]
            path = entry[3:].replace("\\", "/")
            if path not in {LOCK_NAME, PROJECTION_NAME, GUARD_NAME}:
                paths.append(path)
            if "R" in status or "C" in status:
                skip_rename_source = True
        return sorted(set(paths))

    @staticmethod
    def _validate_unique(values: list[str], label: str) -> list[str]:
        normalized = [normalize_relpath(value) for value in values]
        if len(normalized) != len(set(map(os.path.normcase, normalized))):
            raise LockError(f"duplicate {label} path", 2)
        return normalized

    def _signature(self, name: str) -> str:
        try:
            path = local_path(self.root, name)
        except ValueError:
            return "redirected"  # never follow a link into another workspace
        if path.is_file():
            return sha256_file(path)
        return "directory" if path.exists() else "absent"

    def _check_claims(self, allowed: list[str], claims: list[str]) -> tuple[list[str], list[str]]:
        if not allowed:
            raise LockError("at least one allowed path is required", 2)
        for name in allowed + claims:
            try:
                local_path(self.root, name)
            except ValueError as exc:
                raise LockError(str(exc), 2) from exc
            if name.split("/")[0].casefold() in {".git", LOCK_NAME, PROJECTION_NAME, GUARD_NAME}:
                raise LockError(f"reserved path: {name}", 2)
        for claim in claims:
            if not any(path_covers(parent, claim) for parent in allowed):
                raise LockError(f"claimed path is outside allowed paths: {claim}", 2)
        dirty = self._dirty_paths()
        try:
            listing = subprocess.run(
                ["git", "--literal-pathspecs", "ls-files", "-z", "--others", "--ignored",
                 "--exclude-standard", "--", *allowed], cwd=self.root, capture_output=True, check=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise LockError("cannot inventory ignored targets", 2) from exc
        ignored = list(filter(None, listing.stdout.decode("utf-8").split("\0")))
        overlaps = {p for p in dirty if any(path_covers(a, p) or path_covers(p, a) for a in allowed)}
        missing = sorted(p for p in overlaps.union(ignored) if not any(path_covers(c, p) for c in claims))
        if missing:
            raise LockError("dirty/ignored targets require --claim-existing: " + ", ".join(missing), 1)
        return dirty, ignored

    def acquire(
        self,
        task_id: str,
        agent: str,
        allowed_paths: list[str],
        claim_existing: list[str] | None = None,
    ) -> dict:
        if (self.root / ".wiki-updating").exists():
            raise LockError("Upgrade in progress", 2)
        if not task_id.strip() or not agent.strip():
            raise LockError("task-id and agent are required", 2)
        allowed = self._validate_unique(allowed_paths, "allowed")
        claims = self._validate_unique(claim_existing or [], "claim-existing")
        dirty, ignored = self._check_claims(allowed, claims)
        timestamp = now_utc()
        token = secrets.token_urlsafe(32)
        state = {
            "schema_version": 2,
            "status": "active",
            "task_id": task_id.strip(),
            "agent": agent.strip(),
            "owner_id": secrets.token_hex(16),
            "owner_token": token,
            "pid": os.getpid(),
            "allowed_paths": allowed,
            "claimed_existing": claims,
            "baseline_dirty_paths": dirty,
            "baseline_signatures": {p: self._signature(p) for p in dirty + ignored},
            "created_at": timestamp,
            "updated_at": timestamp,
            "handoff_to": None,
        }
        try:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            existing = self._read() or {}
            raise LockError(
                f"writer lock held by {existing.get('agent', '?')} for {existing.get('task_id', '?')}", 1
            ) from exc
        with os.fdopen(fd, "wb") as stream:
            stream.write(_json_bytes(state))
            stream.flush()
            os.fsync(stream.fileno())
        self._write_projection(state)
        return {**state, "owner_token": token}

    @staticmethod
    def _require_owner(state: dict, token: str) -> None:
        if not token or not secrets.compare_digest(str(state.get("owner_token", "")), token):
            raise LockError("owner token mismatch", 1)

    def _owned(self, token: str) -> dict:
        state = self._read()
        if state is None:
            raise LockError("no active lock", 1)
        self._require_owner(state, token)
        if state["status"] != "active":
            raise LockError(f"operation not allowed from {state['status']}", 1)
        return state

    def _owner_update(self, token: str, **changes) -> dict:
        with self._guard():
            state = self._owned(token)
            state.update(changes)
            return self._persist(state)

    def heartbeat(self, token: str) -> dict:
        return self._owner_update(token)

    def handoff(self, token: str, target: str) -> dict:
        if not target.strip():
            raise LockError("handoff target is required", 2)
        return self._owner_update(token, status="handoff", handoff_to=target.strip())

    def extend(self, token: str, allowed_paths: list[str], claim_existing: list[str] | None = None) -> dict:
        additions = self._validate_unique(allowed_paths, "allowed")
        claims = self._validate_unique(claim_existing or [], "claim-existing")
        with self._guard():
            state = self._owned(token)
            combined = self._validate_unique(state["allowed_paths"] + additions, "allowed")
            _, ignored = self._check_claims(additions, claims)
            state["allowed_paths"] = combined
            state["claimed_existing"] = sorted(set(state["claimed_existing"] + claims))
            for path in ignored + claims:
                state.setdefault("baseline_signatures", {}).setdefault(path, self._signature(path))
            return self._persist(state)

    def takeover(self, task_id: str, agent: str) -> dict:
        with self._guard():
            state = self._read()
            if state is None or state.get("status") != "handoff":
                raise LockError("no handoff is available", 1)
            if state.get("task_id") != task_id or state.get("handoff_to") != agent:
                raise LockError("handoff identity mismatch", 1)
            token = secrets.token_urlsafe(32)
            state.update({
                "status": "active",
                "agent": agent,
                "owner_id": secrets.token_hex(16),
                "owner_token": token,
                "pid": os.getpid(),
                "handoff_to": None,
                "updated_at": now_utc(),
            })
            return self._persist(state)

    def verify_paths(self, token: str) -> dict:
        state = self._owned(token)
        baseline = set(state.get("baseline_dirty_paths", []))
        current = set(self._dirty_paths())
        new_paths = sorted(current - baseline)
        changed = {p for p, old in state.get("baseline_signatures", {}).items()
                   if not any(path_covers(a, p) for a in state["allowed_paths"])
                   and self._signature(p) != old}
        violations = sorted(p for p in (current ^ baseline) | changed
                            if not any(path_covers(a, p) for a in state["allowed_paths"]))
        if violations:
            raise LockError("new changes outside allowed paths: " + ", ".join(violations), 1)
        return {"ok": True, "new_paths": new_paths, "violations": []}

    def release(self, token: str) -> dict:
        with self._guard():
            state = self._owned(token)
            self.lock_path.unlink()
            self._write_projection(None, note=f"Released task {state['task_id']}")
            return {"released": True, "task_id": state["task_id"]}

    def recover(self, task_id: str, confirm_user: bool) -> dict:
        if not confirm_user:
            raise LockError("recovery requires --confirm-user", 2)
        with self._guard():
            state = self._read()
            if state is None:
                raise LockError("no active lock", 1)
            if state.get("task_id") != task_id:
                raise LockError("recovery task mismatch", 1)
            self.lock_path.unlink()
            self._write_projection(None, note=f"User-confirmed recovery of task {task_id}")
            return {"recovered": True, "task_id": task_id}

    def status(self) -> dict:
        state = self._read()
        if state is None:
            return {"status": "idle"}
        public = dict(state)
        public.pop("owner_token", None)
        public.pop("baseline_signatures", None)
        return public


def _emit(data: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in data.items() if key != "baseline_dirty_paths"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status")
    status.add_argument("--json", action="store_true")

    acquire = sub.add_parser("acquire")
    acquire.add_argument("--task-id", required=True)
    acquire.add_argument("--agent", required=True)
    acquire.add_argument("--allow-path", action="append", required=True)
    acquire.add_argument("--claim-existing", action="append", default=[])
    acquire.add_argument("--json", action="store_true")

    for name in ("heartbeat", "release", "verify-paths"):
        command = sub.add_parser(name)
        command.add_argument("--owner-token", required=True)
        command.add_argument("--json", action="store_true")

    handoff = sub.add_parser("handoff")
    handoff.add_argument("--owner-token", required=True)
    handoff.add_argument("--to", required=True)
    handoff.add_argument("--json", action="store_true")

    extend = sub.add_parser("extend")
    extend.add_argument("--owner-token", required=True)
    extend.add_argument("--allow-path", action="append", required=True)
    extend.add_argument("--claim-existing", action="append", default=[])
    extend.add_argument("--json", action="store_true")

    takeover = sub.add_parser("takeover")
    takeover.add_argument("--task-id", required=True)
    takeover.add_argument("--agent", required=True)
    takeover.add_argument("--json", action="store_true")

    recover = sub.add_parser("recover")
    recover.add_argument("--task-id", required=True)
    recover.add_argument("--confirm-user", action="store_true")
    recover.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    lock = AgentLock(args.root)
    try:
        if args.command == "status":
            result = lock.status()
        elif args.command == "acquire":
            result = lock.acquire(args.task_id, args.agent, args.allow_path, args.claim_existing)
        elif args.command == "heartbeat":
            result = lock.heartbeat(args.owner_token)
        elif args.command == "handoff":
            result = lock.handoff(args.owner_token, args.to)
        elif args.command == "extend":
            result = lock.extend(args.owner_token, args.allow_path, args.claim_existing)
        elif args.command == "takeover":
            result = lock.takeover(args.task_id, args.agent)
        elif args.command == "verify-paths":
            result = lock.verify_paths(args.owner_token)
        elif args.command == "release":
            result = lock.release(args.owner_token)
        elif args.command == "recover":
            result = lock.recover(args.task_id, args.confirm_user)
        else:
            raise LockError(f"unknown command: {args.command}", 2)
        _emit(result, getattr(args, "json", False))
        return 0
    except LockError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
