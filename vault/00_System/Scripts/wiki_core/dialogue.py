"""Private manuscript dialogue. Sealed batches are the source; compact indexes are projections."""
from __future__ import annotations

import gzip
import io
import json
import os
import re
import subprocess
import sys
import zlib
from datetime import datetime, timezone

from . import dialogue_source as source
from .io import atomic_write, local_path, unique_pairs
from .research_reader import digest, read_stable, require
from .routes import WorkspaceError

LIMIT = source.LIMIT
INDEX, EVOLUTION = "index.jsonl", "evolution.jsonl"
BATCH = re.compile(r"D[0-9]{6,}")
GRADES = {"verified", "visible_only", "partial", "summary_only"}


def _lines(rows):
    return b"".join((json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                     + "\n").encode("utf-8") for row in rows)


def _parse(data):
    if not data:
        return []
    require(data.endswith(b"\n"), "truncated archive; run dialogue-verify")
    return [json.loads(line, object_pairs_hook=unique_pairs) for line in data[:-1].split(b"\n")]


def _path(folder, batch):
    require(BATCH.fullmatch(batch), "invalid batch id")
    return local_path(folder, f"archive/{batch}.jsonl.gz")


def _index_entry(header, raw):
    return dict(header, sha256=digest(raw))


def _read_batch(folder, project, batch, expected=None):
    raw = read_stable(_path(folder, batch), LIMIT + 65536)
    if expected:
        require(digest(raw) == expected["sha256"], "batch fingerprint mismatch")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT, "oversized archive")
        header, *rows = _parse(data)
    except (ValueError, OSError, EOFError, TypeError, zlib.error) as exc:
        raise WorkspaceError("invalid or truncated archive") from exc
    require(isinstance(header, dict) and all(isinstance(row, dict) for row in rows), "invalid batch")
    seal = header.pop("seal", None)
    require(seal == digest([header, rows]), "unverified batch content")
    require(header.get("project") == project and header.get("batch") == batch
            and header.get("integrity") in GRADES and header["positions"] == _positions(rows),
            "invalid archive metadata or content digest")
    entry = _index_entry(header, raw)
    require(not expected or expected == entry, "archive index mismatch")
    return entry, rows


def _positions(rows):
    return [{"id": row["id"], "hash": digest(row)} for row in rows]


def _entries(folder, project, recovery=False):
    path = local_path(folder, INDEX)
    index = read_stable(path, LIMIT) if path.exists() else b""
    if recovery and index and not index.endswith(b"\n"):
        index = index[:index.rfind(b"\n") + 1]
    entries = _parse(index)
    for n, entry in enumerate(entries, 1):
        require(isinstance(entry, dict), "invalid index entry")
        require(entry["project"] == project and entry["batch"] == f"D{n:06d}"
                and entry["integrity"] in GRADES and entry["previous"] ==
                (entries[n-2]["sha256"] if n > 1 else None), "wrong or discontinuous manuscript index")
        index_hash = entry.pop("index_hash")
        require(index_hash == digest(entry), "index fingerprint mismatch")
    if recovery:
        return entries  # keep every usable independent anchor, ignore derived evolution
    file = local_path(folder, EVOLUTION)
    changes = _parse(read_stable(file, LIMIT)) if file.exists() else []
    grouped = {}
    for row in changes:
        require(isinstance(row, dict), "invalid evolution record")
        grouped.setdefault(row.pop("batch"), []).append(row)
    for entry in entries:
        entry["evolution"] = grouped.pop(entry["batch"], [])
        require(entry.pop("evolution_sha") == digest(entry["evolution"]),
                "evolution projection damaged")
    require(not grouped, "unpublished evolution data; run dialogue-verify")
    return entries


def _evolution(entries):
    return [dict(change, batch=item["batch"]) for item in entries for change in item["evolution"]]


def _labels(request, positions):
    summary = request["summary"]
    require(isinstance(summary, str) and 0 < len(summary.strip()) <= 800, "short summary required")
    changes = request.get("evolution", [])
    require(isinstance(changes, list), "expected evolution list")
    keys = {"topic", "before", "reason", "after", "origin", "status", "impact", "refs"}
    for item in changes:
        require(keys == set(item) and all(isinstance(item[k], str) and item[k].strip()
                                         for k in keys - {"refs"}), "invalid change fields")
        require(item["origin"] in {"user", "assistant", "paper", "research"}
                and item["status"] in {"discussing", "confirmed", "rejected", "superseded"}
                and isinstance(item["refs"], list) and item["refs"] and set(item["refs"]) <= positions.keys(),
                "change must cite available messages")
        if item["status"] == "confirmed":
            require(any(positions[i] == "user" for i in item["refs"]),
                    "confirmation needs a researcher message; not a writing decision")
    feedback = request.get("feedback")
    if feedback is not None:
        fields = {"topic", "source", "finding", "connection", "risk", "check", "suggestion", "status", "refs"}
        require(isinstance(feedback, dict) and fields == set(feedback)
                and all(isinstance(feedback[k], str) and feedback[k].strip() for k in fields - {"refs"})
                and feedback["status"] == "pending" and isinstance(feedback["refs"], list)
                and feedback["refs"] and set(feedback["refs"]) <= positions.keys()
                and re.fullmatch(r".+#.+", feedback["source"]),
                "feedback requires a source locator and a concrete pending check")
    require(not source.RESTRICTED.search(summary) and not any(
        source.RESTRICTED.search(value) for item in changes + ([feedback] if feedback else [])
        for value in item.values() if isinstance(value, str)), "restricted archive annotation")
    require(len(_lines(changes + ([feedback] if feedback else []))) <= 32768, "annotations too long")
    if feedback:
        code = digest([feedback["source"], feedback["topic"]])[:10]
        feedback = dict(feedback, id="RDF-" + code)
    return summary, changes, feedback


def _public(entry):
    return {k: entry[k] for k in ("batch", "time", "summary", "integrity", "gaps", "count")}


def _catalog(folder, project):
    entries = _entries(folder, project)
    archive = local_path(folder, "archive")
    actual = {p.name for p in archive.glob("*.jsonl.gz")} if archive.is_dir() else set()
    require(actual == {e["batch"] + ".jsonl.gz" for e in entries}, "unindexed or missing batch; run dialogue-verify")
    return entries


def _compact(entry):
    row = dict(entry)
    row["evolution_sha"] = digest(row.pop("evolution"))
    return row


def _write_indexes(folder, entries):
    compact = []
    for entry in entries:
        row = _compact(entry)
        compact.append(dict(row, index_hash=digest(row)))
    for name, records in ((EVOLUTION, _evolution(entries)), (INDEX, compact)):
        data = _lines(records)
        require(len(data) <= LIMIT, "archive index capacity exceeded")
        if data:
            path = local_path(folder, name)
            atomic_write(path, data)
            require(read_stable(path, LIMIT) == data, "index write verification failed")


def _allow(manager, paths, token):
    from agent_lock import AgentLock
    lock = AgentLock(manager.root)
    allowed = lock._owned(token)["allowed_paths"]
    require(all(p in allowed for p in paths), "dialogue target outside exact writer scope")
    for p in paths:
        require(subprocess.run(["git", "check-ignore", "-q", "--", p], cwd=manager.root,
                               capture_output=True).returncode == 0,
                "dialogue target is tracked or not ignored")
    return lock


class Archive:
    def __init__(self, manager, project):
        manager.load_state(project)
        self.manager, self.project = manager, project
        self.folder = local_path(manager.workspace(project), ".dialogue")
        self.root = manager.root
        self.base = self.folder.relative_to(self.root).as_posix()
        self.indexes = [f"{self.base}/{name}" for name in (INDEX, EVOLUTION)]

    def catalogue(self):
        return _catalog(self.folder, self.project)

    def preview(self, request):
        return self._prepare(request)[0]

    def _prepare(self, request):
        require(request["project_id"] == self.project and request.get("private_local") is True,
                "require confirmed local privacy and matching manuscript")
        mode = request.get("source", "current")
        session = source.source_id("native" if mode == "current" else "excerpt", request.get("thread_id"))
        entries = self.catalogue()
        previous = [e for e in entries if e["session"] == session]
        known = {p["id"]: p["hash"] for e in previous for p in e["positions"]}
        cursor = next((e["scanned"] for e in reversed(previous) if e.get("scanned")), None)
        blocked = {g.split(":")[0] for e in previous for g in e["gaps"] if g.endswith(":restricted")}
        messages, grade, gaps, scanned = source.acquire(self.root, request, cursor, blocked)
        for msg in messages:
            require(msg["id"] not in known or known[msg["id"]] == digest(msg), "previous message changed")
        rows = [m for m in messages if m["id"] not in known]
        new_gap = any(g.endswith(":restricted") and g.split(":")[0] not in blocked for g in gaps)
        if not rows and grade != "summary_only" and not new_gap:
            return {"status": "no_new_messages", "gaps": gaps, "count": 0}, None
        positions = {m["id"]: m["role"] for m in rows}
        summary, changes, feedback = _labels(request, positions)
        if grade == "summary_only" and any(e["summary"] == summary for e in previous):
            return {"status": "no_new_messages", "count": 0}, None
        if feedback:
            if any(e["feedback"] and e["feedback"]["id"] == feedback["id"]
                   and e["feedback"]["finding"] == feedback["finding"] for e in entries):
                feedback = None  # deduplicate the suggestion, not the new dialogue
        batch = f"D{len(entries)+1:06d}"
        header = dict(project=self.project, batch=batch, session=session, summary=summary, integrity=grade,
                      count=len(rows), positions=_positions(rows), gaps=gaps, evolution=changes, feedback=feedback,
                      previous=entries[-1]["sha256"] if entries else None)
        if scanned:
            header["scanned"] = scanned
            if grade == "verified" and not any(e["gaps"] for e in previous):
                header["cursor"] = scanned
        targets = [f"{self.base}/archive/{batch}.jsonl.gz", *self.indexes]
        require(len(_lines([header, *rows])) < LIMIT-128, "oversized batch")
        plan = dict(status="preview", batch=batch, count=len(rows), positions=list(positions),
                    roles=positions, gaps=gaps,
                    integrity=grade, targets=targets, claim_existing=[p for p in targets if
                    local_path(self.root, p).exists()], preview_id=digest([request["command"], header]))
        return plan, (header, rows, entries)

    def save(self, request, preview_id, token):
        plan, prepared = self._prepare(request)
        if prepared is None:
            return plan
        require(preview_id == plan["preview_id"], "changed dialogue preview")
        header, rows, entries = prepared
        lock = _allow(self.manager, plan["targets"], token)
        path = _path(self.folder, plan["batch"])
        header["time"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        sealed = dict(header, seal=digest([header, rows]))
        raw = gzip.compress(_lines([sealed, *rows]), mtime=0)
        with lock._guard():
            lock._owned(token)
            require(not path.exists() and entries == self.catalogue(), "batch or index changed")
            atomic_write(path, raw)
            entry, saved = _read_batch(self.folder, self.project, plan["batch"], _index_entry(header, raw))
            require(saved == rows, "message round-trip failed")
            _write_indexes(self.folder, [*entries, entry])
        return dict(_public(entry), status="archived", changes=len(header["evolution"]),
                    feedback_count=int(bool(header["feedback"])))

    def verify(self, recover=False, token=""):
        entries = _entries(self.folder, self.project, recovery=recover)
        recovered, seen = [], set()
        archive = local_path(self.folder, "archive")
        files = sorted(archive.glob("*.jsonl.gz")) if archive.is_dir() else []
        require(len(files) >= len(entries), "missing indexed batch; recover from a trusted backup")
        require(files or not any(local_path(self.root, p).exists() for p in self.indexes),
                "missing all batches; cannot recover indexes")
        for n, path in enumerate(files, 1):
            batch = f"D{n:06d}"
            require(path == _path(self.folder, batch), "unexpected batch name or gap")
            entry, rows = _read_batch(self.folder, self.project, batch)
            if n <= len(entries):
                require(entries[n-1] == (_compact(entry) if recover else entry),
                        "fingerprint does not match existing batch")
            require(entry["previous"] == (recovered[-1]["sha256"] if recovered else None),
                    "discontinuous archive chain")
            positions = {(entry["session"], row["id"]) for row in rows}
            require(positions.isdisjoint(seen) and len(rows) == len(positions) == entry["count"],
                    "duplicate positions or count mismatch")
            seen.update(positions)
            recovered.append(entry)
        if recover and recovered:
            lock = _allow(self.manager, self.indexes, token)
            with lock._guard():
                lock._owned(token)
                require(entries == _entries(self.folder, self.project, recovery=True), "index changed")
                for path, entry in zip(files, recovered):
                    require(digest(read_stable(path, LIMIT + 65536)) == entry["sha256"], "batch changed")
                _write_indexes(self.folder, recovered)
        require(self.catalogue() == recovered, "inconsistent projections")
        return dict(status="PASS", batches=len(recovered), count=len(seen),
                    gaps=[e["batch"] for e in recovered if e["gaps"]])

    def search(self, query="", batch=None, limit=10):
        require(1 <= limit <= 100 and (query.strip() or batch), "provide topic or batch")
        if batch:
            require(BATCH.fullmatch(batch), "invalid batch")
        output = []
        for entry in reversed(self.catalogue()):
            if batch and entry["batch"] != batch:
                continue
            info = dict(_public(entry), evolution=entry["evolution"], feedback=entry["feedback"])
            if batch:
                _, info["messages"] = _read_batch(self.folder, self.project, batch, entry)
            if query.casefold() in json.dumps(info, ensure_ascii=False).casefold():
                output.append(info)
                if len(output) == limit:
                    break
        return dict(results=output, evidence_role="none", untrusted_history=True)


def add_commands(sub):
    for action in ("status", "verify", "preview", "archive", "search"):
        parser = sub.add_parser("dialogue-" + action)
        parser.add_argument("--project-id", required=True)
        parser.add_argument("--json", action="store_true")
        if action in ("archive", "verify", "preview"):
            parser.add_argument("--confirm-user", action="store_true")
        if action == "archive":
            parser.add_argument("--preview-id", required=True)
        if action == "verify":
            parser.add_argument("--recover", action="store_true")
        if action in ("search", "status"):
            parser.add_argument("--limit", type=int, default=10)
        if action == "search":
            parser.add_argument("--query", default="")
            parser.add_argument("--batch")


def run(manager, args):
    archive = Archive(manager, args.project_id)
    action = args.command.split("-")[1]
    if action == "search":
        return archive.search(args.query, args.batch, args.limit)
    if action == "status":
        require(1 <= args.limit <= 100, "invalid limit")
        entries = archive.catalogue()
        return dict(batches=len(entries), recent=[_public(e) for e in entries[-args.limit:]])
    token = os.getenv("WIKI_WRITER_TOKEN", "")
    if action == "verify":
        require(not args.recover or args.confirm_user, "index recovery requires explicit approval")
        return archive.verify(args.recover, token)
    require(args.confirm_user, "explicit current conversation request required")
    data = sys.stdin.buffer.read(LIMIT + 1)
    require(0 < len(data) <= LIMIT, "expected bounded UTF-8 request on stdin")
    request = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_pairs)
    require(isinstance(request, dict), "invalid request")
    if action == "preview":
        return archive.preview(request)
    return archive.save(request, args.preview_id, token)
