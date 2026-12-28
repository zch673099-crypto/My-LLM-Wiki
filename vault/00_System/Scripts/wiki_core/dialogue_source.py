"""Opt-in acquisition of *public* messages only. No global chat search or agent invocation."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from .io import unique_pairs
from .research_reader import directory_chain, _file_stat, digest, require
from .workflows import manuscript_command

LIMIT = 32 * 1024 * 1024
RESTRICTED = re.compile(
    r"(?i)-----BEGIN [^-]*PRIVATE KEY|(?:sk-|gh[pousr]_)[a-z0-9_-]{14,}|"
    r"(?:api[_ -]?key|token|password|secret|密码|密钥|凭证)[\"']?\s*[:=：]\s*\S+|"
    r"bearer\s+\S{6,}|https?://[^/\s]+:[^/\s]+@|"
    r"(?<![a-z])(?:[a-z]:[\\/]|\\\\[^\\\s]+\\|/(?:Users|home)/)|"
    r"(?:封存答案|受限原表|私人数据|external_only|blind_targets?)\s*[:=：]|"
    r"data:[^,\s]+;base64,")
IDENTIFIER = re.compile(r"[A-Za-z0-9._:-]{1,100}")
MANUSCRIPT = re.compile(
    r"""(?i)(?:07_Writing[/\\]Manuscripts[/\\]|--project-id\s+|["']?project_id["']?\s*[:=]\s*["']?)([a-z0-9_-]+)""")


def source_id(mode, supplied):
    """Non-Codex fallback requires a stable current host conversation ID (never guessed)."""
    live = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CLAUDE_SESSION_ID")
    require(live and (not supplied or supplied == live), "current conversation identity unavailable or mismatched")
    require(IDENTIFIER.fullmatch(live), "invalid conversation identity")
    return digest(["codex" if os.environ.get("CODEX_THREAD_ID") else "claude", live, mode])


def current_file():
    """Constrain a native lookup to date + full UUIDv7. No recursive discovery or arbitrary file input."""
    raw = os.environ.get("CODEX_THREAD_ID", "")
    require(re.fullmatch(r"[0-9a-f-]{36}", raw), "no Codex thread; use visible_only")
    thread = UUID(raw)
    require(thread.version == 7 and str(thread) == raw, "cannot bind current thread")
    instant = datetime.fromtimestamp((thread.int >> 80) / 1000, timezone.utc)
    base = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    require(base.is_absolute() and not str(base).startswith(("//", "\\\\")) and ".." not in base.parts,
            "require local session root")
    matches = []
    for day in {instant.strftime("%Y/%m/%d"), instant.astimezone().strftime("%Y/%m/%d")}:
        folder = base / day
        if folder.is_dir():
            directory_chain(folder)
            matches.extend(folder.glob(f"rollout-*-{thread}.jsonl"))
    require(len(matches) == 1, "no unique current transcript; use visible_only")
    return matches[0], raw


def _backwards(stream, start, end):
    """Seek backwards only to the authorised question, never split on Unicode separators."""
    pending = b""
    while end > start:
        size = min(65536, end - start)
        end -= size
        stream.seek(end)
        part = stream.read(size)
        require(len(part) == size, "truncated session")
        blocks = (part + pending).split(b"\n")
        pos = end + len(part) + len(pending)
        pending = blocks[0]
        require(len(pending) <= LIMIT, "oversized session record")
        for block in reversed(blocks[1:]):
            pos -= len(block)
            if block.strip():
                yield pos, block
            pos -= 1
    if pending.strip():
        yield start, pending


def _public(stream, start, size, thread):
    complete = None
    for offset, line in _backwards(stream, start, size):
        # One projection only. In particular, never merge response_item, tools or private fields.
        if b'"event_msg"' not in line and b'"session_meta"' not in line:
            continue
        event = json.loads(line, object_pairs_hook=unique_pairs)
        require(event.get("type") != "session_meta", "unexpected session boundary")
        if event.get("type") != "event_msg":
            continue
        entry = event["payload"]
        require(all(part.get("thread_id", thread) == thread for part in (entry, event)),
                "thread mismatch")
        kind = entry.get("type")
        if kind in ("thread_rolled_back", "turn_aborted"):
            require(False, "discontinuous thread; use a bounded visible excerpt")
        if kind == "task_complete":
            complete = entry.get("last_agent_message")
            continue
        if kind not in ("user_message", "agent_message"):
            continue
        user = kind == "user_message"
        phase = "user" if user else entry.get("phase")
        if not phase and complete and entry.get("message") == complete:
            phase = "final_answer"
        complete = None
        require(phase in ({"user"} if user else {"commentary", "final_answer"}), "unknown public phase")
        message = entry.get("message")
        require(isinstance(message, str), "not a public text message")
        yield dict(id=f"M{offset}", role="user" if user else "assistant", text=message,
                   phase=phase, attachments=bool(entry.get("images") or entry.get("local_images")))


def _select(root, rows, command, anchor, cursor):
    """The user's current archive command is the upper boundary, not part of the archive."""
    for row in rows:
        if row["role"] == "user":
            require(row["text"].strip() == command.strip(), "current turn is not the requested archive command")
            break
    else:
        raise ValueError("no live command")
    selected, pending = [], []
    found = False
    for row in rows:
        if cursor and row["id"] == cursor["id"] and not anchor:
            require(digest(row) == cursor["hash"], "previous checkpoint changed")
            found = True
            break
        if row["role"] == "assistant":
            pending.append(row)
            continue
        intent = manuscript_command(root, row["text"]) if "存档" in row["text"] else None
        if intent and intent[0] in ("dialogue-archive", "dialogue-status"):
            pending.clear()  # a retry or receipt is not a fresh discussion
            continue
        if not selected:
            require(pending and pending[0]["phase"] == "final_answer", "no completed response")
        selected.extend(pending)
        selected.append(row)
        pending.clear()
        if (anchor and anchor in row["text"]) or (not anchor and not cursor):
            found = True
            break
    require(found, "missing starting question or checkpoint; never reset silently")
    return list(reversed(selected))


def native(root, command, anchor, cursor):
    path, thread = current_file()
    before = _file_stat(path)
    with path.open("rb") as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())), "transcript changed")
        header = json.loads(stream.readline(1024 * 1024), object_pairs_hook=unique_pairs)
        require(header.get("type") == "session_meta" and header["payload"]["id"] == thread
                and not header["payload"].get("forked_from_id")
                and not isinstance(header["payload"].get("source"), dict),
                "wrong source conversation")
        start = stream.tell()
        rows = _public(stream, start, before.st_size, thread)
        result = _select(root, rows, command, anchor, cursor)
        after = _file_stat(path)
        require(os.path.samestat(before, after) and before.st_size == after.st_size and
                before.st_mtime_ns == after.st_mtime_ns, "transcript changed while reading; retry")
    return result


def acquire(root, request, cursor, blocked):
    """Input never selects a filesystem path. Manual excerpts can never assert verification."""
    command = request["command"]
    intent = manuscript_command(root, command)
    require(intent and intent[0] == "dialogue-archive", "explicit archive command required")
    scope = intent[1]
    anchor = scope[1:-2].strip() if scope else ""
    require(not scope or anchor, "empty anchor")
    mode = request.get("source", "current")
    if mode == "current":
        require("messages" not in request, "cannot inject messages into current mode")
        rows = native(root, command, anchor, cursor)
        grade = "verified"
    else:
        require(mode in {"visible_only", "partial", "summary_only"}, "unsupported source")
        rows, grade = [], mode
        for item in request.get("messages", []):
            require(set(item) == {"id", "role", "text"} and re.fullmatch(r"[0-9]{1,18}", item["id"])
                    and item["role"] in ("user", "assistant") and isinstance(item["text"], str)
                    and item["text"], "invalid visible excerpt")
            rows.append(dict(item, id="V" + item["id"]))
        require(mode == "summary_only" or rows, "missing excerpt")
        require(not anchor or (rows and anchor in rows[0]["text"]), "excerpt does not match start")
        require(mode != "summary_only" or not rows, "summary is not an original message")
    ids = {r["id"] for r in rows}
    require(len(ids) == len(rows), "duplicate position")
    exclude = set(request.get("exclude", []))
    require(exclude <= ids, "unknown restricted position")
    gaps = [] if grade == "verified" else [grade]
    safe = []
    foreign = False
    for row in rows:
        projects = set(MANUSCRIPT.findall(row["text"]))
        if projects - {request["project_id"]}:
            foreign = True
        elif projects and row["role"] == "user":
            foreign = False
        if foreign or row["id"] in blocked or row["id"] in exclude or RESTRICTED.search(row["text"]):
            gaps.append(row["id"] + ":restricted")
            continue
        if row.get("attachments"):
            gaps.append(row["id"] + ":attachment")
        safe.append(row)
    require(not foreign, "manuscript switched; specify a safe start or a bounded visible excerpt")
    if gaps and grade != "summary_only" and gaps != ["visible_only"]:
        grade = "partial"
    scanned = None
    if mode == "current" and rows:
        scanned = {"id": rows[-1]["id"], "hash": digest(rows[-1])}
    return safe, grade, gaps, scanned
