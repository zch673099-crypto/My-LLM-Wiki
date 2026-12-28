#!/usr/bin/env python3
"""Knowledge-side project desk. List/status/check never dereference an external path."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys

from agent_lock import AgentLock, LockError
from manuscript_workspace import (ManuscriptWorkspace, PROJECT_ROOT, WorkspaceError,
                                  parse_claim_rows, utc_now, validate_project_id)
from wiki_core.io import frontmatter, local_path, unique_pairs, write_json
from wiki_core.project_sources import SOURCE, fixed_snapshot

REGISTRY = "30_Projects/Registry"


def read_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_pairs)
    if not isinstance(value, dict):
        raise WorkspaceError(f"expected an object in {path.name}")
    return value


def identifiers(items, *, sources=False):
    if not isinstance(items, list) or not all(isinstance(s, str) for s in items):
        raise WorkspaceError("expected an identifier list")
    if len(set(map(str.casefold, items))) != len(items):
        raise WorkspaceError("duplicate identifiers")
    for item in items:
        if sources:
            if not SOURCE.fullmatch(item):
                raise WorkspaceError("invalid source name")
        else:
            validate_project_id(item)
    return items


class Projects:
    def __init__(self, root: Path = PROJECT_ROOT):
        self.root = root.resolve()
        self.papers = ManuscriptWorkspace(root)

    def card(self, key):
        file = local_path(self.root, f"{REGISTRY}/{validate_project_id(key)}.md")
        info = frontmatter(file, required=True)
        if (info.get("type") != "research_project" or info.get("research_project_id") != key
                or info.get("sync_mode") not in {"manual_readonly", "paused", "manual_import"}
                or not isinstance(info.get("title"), str) or not info["title"].strip()
                or not isinstance(info.get("status"), str)):
            raise WorkspaceError(f"invalid project card: {key}")
        return {"id": key, "title": info["title"], "status": info["status"],
                "card": file.relative_to(self.root).as_posix(), "sync_mode": info["sync_mode"],
                "manuscripts": identifiers(info.get("manuscripts", [])),
                "source_bindings": identifiers(info.get("source_bindings", []), sources=True)}

    def list(self):
        folder = local_path(self.root, REGISTRY)
        items, errors = [], []
        for path in sorted(folder.glob("*.md")):
            try:
                items.append(self.card(path.stem))
            except (WorkspaceError, ValueError, OSError):
                errors.append(f"invalid_card:{path.name}")
        return {"projects": items, "errors": errors}

    def _history(self, key, name):
        path = local_path(self.root, f"_meta/project_snapshots/{key}/{name}.json")
        data = read_object(path) if path.exists() else {
            "schema_version": 1, "project": key, "source": name, "snapshots": []}
        if (data.get("schema_version") != 1 or data.get("project") != key
                or data.get("source") != name or not isinstance(data.get("snapshots"), list)
                or any(not isinstance(item, dict) or not item.get("commit") for item in data["snapshots"])):
            raise WorkspaceError("invalid local snapshot history")
        return path, data

    def _linked(self, info):
        for mid in info["manuscripts"]:
            workspace = self.papers.workspace(mid)
            state = read_object(local_path(workspace, "workspace.json"))
            if state.get("project_id") != mid or state.get("schema_version") != 1:
                raise WorkspaceError(f"invalid manuscript identity: {mid}")
            yield mid, state, parse_claim_rows(local_path(workspace, "claim_map.md"))

    def status(self, key, *, check=False):
        info = self.card(key)
        papers, sources, errors = [], {}, []
        linked = list(self._linked(info))
        for name in info["source_bindings"]:
            _, history = self._history(key, name)
            current = history["snapshots"][-1] if history["snapshots"] else {}
            pins = {mid: state["source_bindings"][name] for mid, state, _ in linked
                    if name in state.get("source_bindings", {})}
            flags = {b.get("status") for b in pins.values()}
            status = "commit_pinned" if pins else "unbound"
            if "deferred_by_user" in flags or info["sync_mode"] == "paused":
                status = "deferred_by_user"
            elif "unavailable" in flags:
                status = "unavailable"
            elif flags - {"commit_pinned"}:
                status = "invalid"
                errors.append(f"invalid_binding:{name}")
            sources[name] = {"binding_status": status,
                             "manuscript_pins": {mid: b.get("commit") for mid, b in pins.items()},
                             "snapshot": current.get("commit"), "captured_at": current.get("captured_at")}
        for mid, state, rows in linked:
            counts = Counter(row["status"] for row in rows)
            pending = {row["claim_id"] for row in rows if row["status"] == "needs_revalidation"}
            for name, binding in sources.items():
                if binding["snapshot"]:
                    pending.update(row["claim_id"] for row in rows
                                   if self._affected(row, name, binding["snapshot"]))
            entry = {"id": mid, "stage": state["status"], "results_authorized": state.get("results_authorized") is True,
                     "claims": dict(counts), "effective_revalidation": sorted(pending)}
            if check:
                report = self.papers.check(mid)
                errors.extend(f"{mid}:{e}" for e in report["errors"])
                entry["warnings"] = report["warnings"]
            papers.append(entry)
        return {**info, "papers": papers, "sources": sources, "view": "local_only",
                "check": ("FAIL" if errors else "PASS") if check else None, "errors": errors}

    @staticmethod
    def _affected(row, name, commit):
        prefix = f"project:{name}@"
        return any(ref.strip().startswith(prefix) and not ref.strip().startswith(f"{prefix}{commit}:")
                   for ref in row.get("evidence_ref", "").split(";"))

    def _approval(self, key, name):
        info = self.card(key)
        if info["sync_mode"] != "manual_readonly" or name not in info["source_bindings"]:
            raise WorkspaceError("source not registered for manual read", 3)
        linked = list(self._linked(info))
        pins = [state["source_bindings"][name] for _, state, _ in linked
                if name in state.get("source_bindings", {})]
        if any(pin.get("status") != "commit_pinned" for pin in pins):
            raise WorkspaceError("paused or unavailable source; no probe", 3)
        config = local_path(self.root, f"{REGISTRY}/{key}.local.json")
        if not config.is_file():
            raise WorkspaceError("local authorization missing", 3)
        data = read_object(config)
        sources = data.get("sources")
        auth = sources.get(name) if isinstance(sources, dict) else None
        if (data.get("schema_version") != 1 or data.get("project_id") != key
                or not isinstance(auth, dict) or auth.get("approved") is not True
                or not isinstance(auth.get("path"), str)):
            raise WorkspaceError("named source lacks explicit authorization", 3)
        # Lexical comparisons only. Do not probe a path before every scope check.
        repo = Path(auth["path"])
        if not repo.is_absolute() or repo.is_relative_to(self.root) or self.root.is_relative_to(repo):
            raise WorkspaceError("repository must be separate from the knowledge vault")
        for mid, state, _ in linked:
            if name not in state.get("source_bindings", {}):
                continue
            legacy = local_path(self.papers.workspace(mid), "local_sources.json")
            if legacy.is_file():
                pinned_path = read_object(legacy).get("external_paths", {}).get(name)
                if not pinned_path or Path(pinned_path) != repo:
                    raise WorkspaceError("repository differs from legacy registration", 3)
        files = auth.get("files", [])
        if not isinstance(files, list) or any(not isinstance(p, str) for p in files):
            raise WorkspaceError("invalid document list")
        if any(not set(files).issubset(pin.get("committed_files", [])) for pin in pins):
            raise WorkspaceError("document exceeds existing source scope", 3)
        return repo, auth, linked

    def view(self, key, name, *, document=None, section=None):
        """One transient read. Do not load snapshot history or issue a save preview."""
        scope = self._approval(key, name)
        repo, auth, _ = scope
        files = auth.get("files", [])
        if document is not None:
            if document not in files:
                raise WorkspaceError("document not approved for this source", 3)
            files = [document]
        selected = None
        summaries = auth.get("summary_lines", {})
        if section is not None:
            sections = auth.get("view_sections", {})
            allowed = sections.get(document) if isinstance(sections, dict) else None
            if not document or not isinstance(allowed, dict) or section not in allowed:
                raise WorkspaceError("section not approved for this document", 3)
            selected = (section, allowed[section])
            summaries = {}
        elif document is not None and isinstance(summaries, dict):
            summaries = {document: summaries[document]} if document in summaries else {}

        data = fixed_snapshot(repo, auth.get("commit"), files, summaries, section=selected)
        if self._approval(key, name) != scope:
            raise WorkspaceError("project scope changed during read; discarded", 3)
        return {"view": "read_only", "project": key, "source": name, "commit": data["commit"],
                "documents": files, "section": section, "approved_lines": data["approved_lines"],
                "evidence_role": "project_context", "results_granted": False}

    def preview(self, key, name):
        scope = self._approval(key, name)
        return self._preview(key, name, scope)

    def _preview(self, key, name, scope):
        repo, auth, linked = scope
        path, history = self._history(key, name)
        previous = history["snapshots"][-1] if history["snapshots"] else {}
        snapshot = fixed_snapshot(repo, auth.get("commit"), auth.get("files"), auth.get("summary_lines", {}))
        old, new = previous.get("blobs", {}), snapshot["blobs"]
        compare = {"snapshot": snapshot, "previous_commit": previous.get("commit"),
                   "changed_documents": sorted(d for d in set(old) | set(new) if old.get(d) != new.get(d)),
                   "requires_review": {mid: [r["claim_id"] for r in rows
                                            if self._affected(r, name, snapshot["commit"])]
                                       for mid, _, rows in linked},
                   "project": key, "source": name, "target": path.relative_to(self.root).as_posix(),
                   "evidence_role": "project_context", "results_granted": False}
        # Bind the private allowlist too, without exporting repository paths.
        signature = hashlib.sha256(json.dumps([auth, compare], sort_keys=True).encode()).hexdigest()
        return {**compare, "preview_id": signature}

    def refresh(self, key, name, *, confirm_user=False, owner_token="", preview_id=None):
        if not confirm_user:
            raise WorkspaceError("snapshot requires --confirm-user", 3)
        if name not in self.card(key)["source_bindings"]:
            raise WorkspaceError("unknown source", 3)
        path, history = self._history(key, name)
        lock = AgentLock(self.root)
        rel = path.relative_to(self.root).as_posix()
        if rel not in lock._owned(owner_token)["allowed_paths"]:
            raise WorkspaceError("exact snapshot path not covered by active writer", 3)
        if not preview_id:
            raise WorkspaceError("confirmed preview ID required", 3)
        scope = self._approval(key, name)
        report = self._preview(key, name, scope)
        if preview_id != report["preview_id"]:
            raise WorkspaceError("preview changed; confirm new scope", 3)
        prior = history["snapshots"][-1] if history["snapshots"] else {}
        item = report["snapshot"]
        if all(prior.get(k) == v for k, v in item.items()):
            return {**report, "written": False}
        with lock._guard():
            if rel not in lock._owned(owner_token)["allowed_paths"] or self._history(key, name)[1] != history:
                raise WorkspaceError("concurrent change to writer or snapshot", 3)
            if self._approval(key, name) != scope:
                raise WorkspaceError("project scope changed; preview again", 3)
            history["snapshots"].append({**item, "captured_at": utc_now(), "evidence_role": "project_context"})
            write_json(path, history)
        return {**report, "written": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for op in ("list", "status", "check", "preview-refresh", "refresh", "inspect", "profile-data"):
        action = sub.add_parser(op)
        action.add_argument("--json", action="store_true")
        if op != "list":
            action.add_argument("--project-id", required=True)
        if op.endswith("refresh") or op in {"inspect", "profile-data"}:
            action.add_argument("--source", required=True)
        if op in {"inspect", "profile-data"}:
            inputs = action.add_mutually_exclusive_group(required=op == "profile-data")
            inputs.add_argument("--file", help="registered relative input")
            if op == "inspect":
                inputs.add_argument("--directory", help="one registered directory with list_names")
        if op == "profile-data":
            action.add_argument("--for-figure", action="store_true")
            action.add_argument("--sheet", help="one Excel worksheet or NumPy member")
        if op == "preview-refresh":
            action.add_argument("--view-only", action="store_true",
                                help="show approved context without creating a save preview")
            action.add_argument("--document", help="limit --view-only to one approved Markdown path")
            action.add_argument("--section", help="exact separately approved heading in --document")
        if op == "refresh":
            action.add_argument("--confirm-user", action="store_true")
            action.add_argument("--preview-id", required=True)
    args = parser.parse_args()
    projects = Projects()
    try:
        if args.command == "list":
            report = projects.list()
        elif args.command in {"status", "check"}:
            report = projects.status(args.project_id, check=args.command == "check")
        elif args.command == "inspect" and args.directory:
            from wiki_core.research_reader import inventory
            report = inventory(projects, args.project_id, args.source, args.directory)
        elif args.command in {"inspect", "profile-data"}:
            from wiki_core.research_reader import inspect
            report = inspect(projects, args.project_id, args.source, args.file,
                             profile=args.command == "profile-data", sheet=getattr(args, "sheet", None),
                             for_figure=getattr(args, "for_figure", False))
        elif args.command == "preview-refresh":
            if (args.document is not None or args.section is not None) and not args.view_only:
                parser.error("--document and --section require --view-only")
            if args.section is not None and not args.document:
                parser.error("--section requires --document")
            if args.view_only:
                report = projects.view(args.project_id, args.source, document=args.document, section=args.section)
            else:
                report = projects.preview(args.project_id, args.source)
        else:
            report = projects.refresh(args.project_id, args.source, confirm_user=args.confirm_user,
                                      owner_token=os.getenv("WIKI_WRITER_TOKEN", ""), preview_id=args.preview_id)
    except (WorkspaceError, LockError, OSError, ValueError, TypeError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, (WorkspaceError, LockError)) else "invalid local project data"
        if args.command in {"inspect", "profile-data"}:
            reason = "input unavailable, restricted, invalid or changed; check the local research grant"
        print(json.dumps({"error": reason}, ensure_ascii=False), file=sys.stderr)
        return getattr(exc, "exit_code", 2)
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.json else None))
    return 3 if report.get("errors") else 0


if __name__ == "__main__":
    sys.exit(main())
