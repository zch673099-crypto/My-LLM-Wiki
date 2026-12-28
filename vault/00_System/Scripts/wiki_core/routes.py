"""Markdown-ordered, manuscript-owned literature routes. No external I/O."""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from .io import frontmatter as parse_frontmatter, local_path, sources
from .reading import TERMINAL, identity, read_guard, readiness, record_for

LITERATURE_ROUTE_SCHEMA_VERSION = 2


class WorkspaceError(RuntimeError):
    def __init__(self, message: str, exit_code: int = 2):
        super().__init__(message)
        self.exit_code = exit_code


def normalized_title(value: str) -> str:
    return "".join(char for char in value.casefold() if char.isalnum())


def lineage(source, target, label):
    """Normalize only explicit directions. This is annotation, not verified citation."""
    if "并行" in label:
        return (*sorted((source, target)), "parallel_foundation")
    if "前驱" in label or "延伸自" in label:
        return target, source, "extends"
    if "派生自" in label:
        return target, source, "derived_from"
    if "派生关系（指向）" in label:
        return source, target, "derived_from"
    if "后继" in label or label in {"后续延伸", "直接延伸"}:
        return source, target, "extends"
    if label in {"后续汇合", "汇合到"}:
        return source, target, "converges_to"
    return source, target, "pending"


class LiteratureRoutes:
    root: Path

    def _literature_root(self, project_id: str) -> Path:
        return self.workspace(project_id) / "literature"

    @staticmethod
    def _markdown_section(text: str, heading: str) -> str:
        match = re.search(
            rf"(?ms)^##\s+{re.escape(heading)}\s*$\n(.*?)(?=^##\s+|\Z)",
            text,
        )
        return match.group(1).strip() if match else ""

    @staticmethod
    def _candidate_link(line: str) -> tuple[str, str] | None:
        for target, label in re.findall(
            r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]", line
        ):
            stem = PurePosixPath(target.replace("\\", "/")).name
            if stem.startswith("cand_"):
                return stem, (label.strip() or stem)
        return None

    @classmethod
    def _route_candidate_links(cls, text: str, heading: str, ordered: bool) -> list[tuple[str, str]]:
        section = cls._markdown_section(text, heading)
        links: list[tuple[str, str]] = []
        for line in section.splitlines():
            pattern = r"^\s*\d+\.\s+" if ordered else r"^\s*[-*]\s+"
            if not re.match(pattern, line):
                continue
            item = cls._candidate_link(line)
            if item:
                links.append(item)
        return links

    @staticmethod
    def _heading_title(text: str, fallback: str) -> str:
        match = re.search(r"(?m)^#\s+(.+?)\s*$", text)
        return match.group(1).strip() if match else fallback

    def _load_literature_routes(self, project_id: str) -> dict:
        literature = self._literature_root(project_id)
        routes_dir = literature / "routes"
        candidates_dir = literature / "candidates"
        if not routes_dir.is_dir():
            raise WorkspaceError(
                f"literature routes not found: {routes_dir.relative_to(self.root)}"
            )

        routes: list[dict] = []
        citation_by_candidate: dict[str, str] = {}
        for path in sorted(routes_dir.glob("*.md")):
            text = path.read_text(encoding="utf-8-sig")
            frontmatter = parse_frontmatter(path)
            ordered = self._route_candidate_links(text, "阅读顺序", ordered=True)
            related = self._route_candidate_links(text, "相关但非阻塞", ordered=False)
            for candidate_id, citation in ordered + related:
                citation_by_candidate.setdefault(candidate_id, citation)
            lock_id = str(frontmatter.get("locked_until_route_id") or "").strip() or None
            routes.append({
                "route_id": str(frontmatter.get("route_id") or "").strip(),
                "title": self._heading_title(text, path.stem),
                "kind": str(frontmatter.get("route_kind") or "").strip(),
                "parent_route_id": str(frontmatter.get("parent_route_id") or "").strip() or None,
                "locked_until": (
                    {"type": "route_closed", "route_id": lock_id} if lock_id else None
                ),
                "origin_source_id": str(frontmatter.get("origin_source_id") or "").strip() or None,
                "route_page": f"routes/{path.name}",
                "candidate_ids": [item[0] for item in ordered],
                "related_candidate_ids": [item[0] for item in related],
                "_schema_version": frontmatter.get("schema_version"),
                "_project_id": frontmatter.get("project_id"),
                "_type": frontmatter.get("type"),
                "_text": text,
            })
        routes.sort(key=lambda item: (str(item.get("route_id") or "").count("."), str(item.get("route_id") or "")))

        memberships: dict[str, list[str]] = {}
        for route in routes:
            for candidate_id in route["candidate_ids"] + route["related_candidate_ids"]:
                memberships.setdefault(candidate_id, []).append(route["route_id"])

        candidates: list[dict] = []
        candidate_text: dict[str, str] = {}
        if candidates_dir.is_dir():
            for path in sorted(candidates_dir.glob("*.md")):
                frontmatter = parse_frontmatter(path)
                text = path.read_text(encoding="utf-8-sig")
                candidate_id = str(frontmatter.get("candidate_id") or path.stem).strip()
                candidate_text[candidate_id] = text
                override = None
                if str(frontmatter.get("closure_override") or "") == "waived":
                    override = {
                        "status": "waived",
                        "confirmed_by_user": frontmatter.get("closure_override_confirmed") is True,
                        "reason": str(frontmatter.get("closure_override_reason") or "").strip(),
                    }
                candidates.append({
                    "candidate_id": candidate_id,
                    "citation": citation_by_candidate.get(candidate_id) or self._heading_title(text, candidate_id),
                    "title": self._heading_title(text, candidate_id),
                    "doi": frontmatter.get("doi"),
                    "source_id": frontmatter.get("source_id"),
                    "candidate_note": f"candidates/{path.name}",
                    "route_ids": memberships.get(candidate_id, []),
                    "closure_override": override,
                    "_frontmatter": frontmatter,
                    "_text": text,
                })

        candidate_ids = {item["candidate_id"] for item in candidates}
        edges = {}
        for source, text in candidate_text.items():
            for line in self._markdown_section(text, "学术谱系").splitlines():
                label = re.split(r"[:：]", line.lstrip(" -*"), 1)[0].strip()
                for link in re.findall(r"\[\[[^]]+\]\]", line):
                    target = self._candidate_link(link)
                    if not target or target[0] not in candidate_ids or target[0] == source:
                        continue
                    key = lineage(source, target[0], label)
                    edge = edges.setdefault(key, {
                        "from_candidate_id": key[0], "to_candidate_id": key[1],
                        "relation": key[2], "annotations": [],
                    })
                    edge["annotations"].append({"origin": source, "label": label})
        lineage_edges = list(edges.values())

        return {
            "schema_version": LITERATURE_ROUTE_SCHEMA_VERSION,
            "project_id": project_id,
            "routes": routes,
            "candidates": candidates,
            "lineage_edges": lineage_edges,
        }

    def _candidate_runtime(self, candidate: dict, registry=None) -> dict:
        sid = str(candidate.get("source_id") or "").strip()
        guard = None

        def result(status, delegate="none", gate=None, closed=False):
            return {
                "candidate_id": candidate.get("candidate_id") or "unknown",
                "status": status, "closed": closed, "delegated_skill": delegate,
                "blocking_gate": gate, "record": sid or None,
                "guard_phase": guard.get("phase") if guard else None,
                "current_chapter": guard.get("current_chapter") if guard else None,
                "awaiting_user": guard.get("awaiting_user") if guard else None,
                "paused": bool(guard and guard.get("paused")),
            }

        override = candidate.get("closure_override") or {}
        if (override.get("status") == "waived" and override.get("confirmed_by_user") is True
                and str(override.get("reason", "")).strip()):
            return result("closed_waived", closed=True)
        if not sid:
            return result("accepted", "paper-ingest", "formal literature record missing")
        try:
            record = record_for(self.root, sid)
            if not record or record.get("source_id") != sid:
                return result("registered_record_missing", "paper-ingest", "record identity missing")
            guard = read_guard(self.root, sid)
        except (ValueError, OSError) as exc:
            return result("blocked", gate=str(exc))
        if record.get("workflow_mode") == "retain_only" or record.get("ingest_mode") == "retain_only":
            return result("registered_needs_preparation", gate="retain_only")
        if guard and guard["phase"] not in TERMINAL:
            return result("deep_read_in_progress", "deep-read", f"Deep Read guard phase: {guard['phase']}")
        if guard and guard["phase"] == "abandoned":
            return result("blocked", gate="abandoned: explicit decision required")
        if record.get("deep_read_status") == "completed":
            if record.get("audit_status") not in {"completed", "passed"}:
                return result("needs_audit", "paper-note-audit", "evidence audit not completed")
            if record.get("wiki_status") != "ingested":
                return result("needs_wiki_writeback", "paper-ingest", "Wiki ingest not completed")
            return result("closed", closed=True)
        if guard or record.get("deep_read_status") == "in_progress":
            return result("blocked", gate="reconcile_record_and_guard")
        reason = readiness(self.root, sid, record, registry=registry,
                           original_only=record.get("original_only_confirmed") is True)
        if reason:
            delegate = "paper-ingest"
            if reason.startswith("translation_"):
                delegate = "translate-paper"
            elif reason in {"retain_only", "note_confirmation_required"}:
                delegate = "none"
            return result("registered_needs_preparation", delegate, reason)
        return result("ready_for_deep_read", "deep-read")

    def _reading_state(self, project_id: str, data: dict | None = None) -> dict:
        data = data or self._load_literature_routes(project_id)
        candidates = {
            item.get("candidate_id"): item
            for item in data.get("candidates", [])
            if isinstance(item, dict) and item.get("candidate_id")
        }
        registry = sources(local_path(self.root, "_meta/source_registry.yml"))
        runtime = {candidate_id: self._candidate_runtime(item, registry) for candidate_id, item in candidates.items()}
        route_states: list[dict] = []
        closed_by_route: dict[str, bool] = {}
        for route in data.get("routes", []):
            if not isinstance(route, dict):
                continue
            route_id = str(route.get("route_id") or "")
            ids = [item for item in route.get("candidate_ids", []) if isinstance(item, str)]
            closed = bool(ids) and all(runtime.get(item, {}).get("closed") for item in ids)
            lock = route.get("locked_until") if isinstance(route.get("locked_until"), dict) else None
            parent = route.get("parent_route_id")
            required_route = (lock or {}).get("route_id") or parent
            invalid = (route.get("kind") == "derived_line" and not parent) or (
                parent and required_route != parent)
            locked = bool(invalid or (required_route and not closed_by_route.get(str(required_route), False)))
            state = {
                "route_id": route_id,
                "title": route.get("title"),
                "parent_route_id": parent,
                "candidate_count": len(ids),
                "closed_count": sum(1 for item in ids if runtime.get(item, {}).get("closed")),
                "closed": closed,
                "locked": locked,
                "locked_until": required_route if locked else None,
                "candidate_ids": ids,
            }
            route_states.append(state)
            closed_by_route[route_id] = closed and not locked

        current_route = next(
            (item for item in route_states if not item["locked"] and not item["closed"]),
            None,
        )
        active = None
        if current_route:
            active = next(
                (
                    runtime[candidate_id]
                    for candidate_id in current_route["candidate_ids"]
                    if candidate_id in runtime and not runtime[candidate_id]["closed"]
                ),
                None,
            )
            if active:
                candidate = candidates[active["candidate_id"]]
                active = {
                    **active,
                    "title": candidate.get("title"),
                    "citation": candidate.get("citation"),
                    "source_id": candidate.get("source_id"),
                    "route_id": current_route["route_id"],
                    "candidate_note": candidate.get("candidate_note"),
                }
        return {
            "project_id": project_id,
            "current_route": current_route,
            "active_candidate": active,
            "routes": route_states,
            "runtime": runtime,
            "all_closed": bool(route_states) and all(item["closed"] and not item["locked"] for item in route_states),
        }

    def reading_status(self, project_id: str) -> dict:
        state = self._reading_state(project_id)
        state.pop("runtime", None)
        return state

    def reading_next(self, project_id: str) -> dict:
        state = self._reading_state(project_id)
        return {
            "project_id": project_id,
            "route": state["current_route"],
            "next": state["active_candidate"],
            "all_closed": state["all_closed"],
            "locked_routes": [item for item in state["routes"] if item["locked"]],
        }

    def _validate_literature_routes(self, project_id: str) -> dict:
        literature = self._literature_root(project_id)
        data = self._load_literature_routes(project_id)
        errors: list[str] = []
        warnings: list[str] = []

        routes = data.get("routes")
        candidates = data.get("candidates")
        edges = data.get("lineage_edges")
        if not isinstance(routes, list):
            errors.append("routes_not_list")
            routes = []
        if not isinstance(candidates, list):
            errors.append("candidates_not_list")
            candidates = []
        if not isinstance(edges, list):
            errors.append("lineage_edges_not_list")
            edges = []

        route_by_id: dict[str, dict] = {}
        route_pages: set[str] = set()
        for route in routes:
            if not isinstance(route, dict):
                errors.append("route_not_object")
                continue
            route_id = str(route.get("route_id") or "")
            if not route_id:
                errors.append("route_id_missing")
                continue
            if route_id in route_by_id:
                errors.append(f"duplicate_route_id:{route_id}")
            route_by_id[route_id] = route
            if route.get("_schema_version") != LITERATURE_ROUTE_SCHEMA_VERSION:
                errors.append(f"invalid_schema_version:{route_id}:{route.get('_schema_version')}")
            if route.get("_project_id") != project_id:
                errors.append(f"project_id_mismatch:{route_id}:{route.get('_project_id')}")
            if route.get("_type") != "literature_route":
                errors.append(f"invalid_route_type:{route_id}:{route.get('_type')}")
            if route.get("kind") not in {"mainline", "derived_line"}:
                errors.append(f"invalid_route_kind:{route_id}:{route.get('kind')}")
            page = str(route.get("route_page") or "")
            if not page.startswith("routes/") or not page.endswith(".md") or ".." in PurePosixPath(page).parts:
                errors.append(f"invalid_route_page:{route_id}:{page}")
            elif page in route_pages:
                errors.append(f"duplicate_route_page:{page}")
            route_pages.add(page)
            ids = route.get("candidate_ids")
            if not isinstance(ids, list):
                errors.append(f"candidate_ids_not_list:{route_id}")
            elif len(ids) != len(set(ids)):
                errors.append(f"duplicate_candidate_in_route:{route_id}")
            related_ids = route.get("related_candidate_ids", [])
            if not isinstance(related_ids, list):
                errors.append(f"related_candidate_ids_not_list:{route_id}")
            elif len(related_ids) != len(set(related_ids)):
                errors.append(f"duplicate_related_candidate_in_route:{route_id}")
            elif set(ids or []) & set(related_ids):
                errors.append(f"ordered_related_candidate_overlap:{route_id}")
            parent = route.get("parent_route_id")
            if route.get("kind") == "derived_line" and not parent:
                errors.append(f"derived_route_without_parent:{route_id}")
            if parent and parent == route_id:
                errors.append(f"route_self_parent:{route_id}")
            text = str(route.get("_text") or "")
            for heading in ("路线定位", "阅读顺序", "学术谱系", "解锁条件", "稿件用途"):
                if not self._markdown_section(text, heading):
                    errors.append(f"route_section_missing:{route_id}:{heading}")

        for route_id, route in route_by_id.items():
            parent = route.get("parent_route_id")
            if parent and parent not in route_by_id:
                errors.append(f"unknown_parent_route:{route_id}:{parent}")
            elif parent:
                parent_stem = PurePosixPath(route_by_id[parent]["route_page"]).stem
                if parent_stem not in str(route.get("_text") or ""):
                    errors.append(f"parent_route_link_missing:{route_id}:{parent}")
            lock = route.get("locked_until")
            if lock is not None:
                if not isinstance(lock, dict) or lock.get("type") != "route_closed":
                    errors.append(f"invalid_locked_until:{route_id}")
                elif lock.get("route_id") not in route_by_id:
                    errors.append(f"unknown_lock_route:{route_id}:{lock.get('route_id')}")
                elif parent and lock.get("route_id") != parent:
                    errors.append(f"route_lock_parent_mismatch:{route_id}")
            origin_source_id = route.get("origin_source_id")
            if origin_source_id and origin_source_id not in str(route.get("_text") or ""):
                errors.append(f"origin_source_link_missing:{route_id}:{origin_source_id}")
            seen: set[str] = set()
            cursor = route_id
            while cursor:
                if cursor in seen:
                    errors.append(f"route_parent_cycle:{route_id}")
                    break
                seen.add(cursor)
                parent_route = route_by_id.get(cursor, {}).get("parent_route_id")
                cursor = str(parent_route) if parent_route else ""

        candidate_by_id: dict[str, dict] = {}
        dois: dict[str, str] = {}
        titles: dict[str, str] = {}
        for candidate in candidates:
            if not isinstance(candidate, dict):
                errors.append("candidate_not_object")
                continue
            candidate_id = str(candidate.get("candidate_id") or "")
            if not candidate_id:
                errors.append("candidate_id_missing")
                continue
            if candidate_id in candidate_by_id:
                errors.append(f"duplicate_candidate_id:{candidate_id}")
            candidate_by_id[candidate_id] = candidate
            note = str(candidate.get("candidate_note") or "")
            note_path = PurePosixPath(note)
            if not note.startswith("candidates/") or not note.endswith(".md") or ".." in note_path.parts:
                errors.append(f"invalid_candidate_note:{candidate_id}:{note}")
            doi = str(candidate.get("doi") or "").strip().casefold()
            if doi:
                if doi in dois:
                    errors.append(f"duplicate_doi:{candidate_id}:{dois[doi]}:{doi}")
                dois[doi] = candidate_id
            title_key = normalized_title(str(candidate.get("title") or ""))
            if title_key:
                if title_key in titles:
                    errors.append(f"duplicate_title:{candidate_id}:{titles[title_key]}")
                titles[title_key] = candidate_id
            route_ids = candidate.get("route_ids")
            if not isinstance(route_ids, list) or not route_ids:
                errors.append(f"route_ids_missing:{candidate_id}")
                route_ids = []
            for route_id in route_ids:
                if route_id not in route_by_id:
                    errors.append(f"unknown_candidate_route:{candidate_id}:{route_id}")
                elif (
                    candidate_id not in route_by_id[route_id].get("candidate_ids", [])
                    and candidate_id not in route_by_id[route_id].get("related_candidate_ids", [])
                ):
                    errors.append(f"candidate_route_mismatch:{candidate_id}:{route_id}")
            memberships = {
                route_id for route_id, route in route_by_id.items()
                if candidate_id in route.get("candidate_ids", [])
                or candidate_id in route.get("related_candidate_ids", [])
            }
            if memberships != set(route_ids):
                errors.append(f"candidate_membership_mismatch:{candidate_id}")
            source_id = str(candidate.get("source_id") or "").strip()
            if source_id:
                record = local_path(self.root, f"_meta/literature_records/{identity(source_id)}.md")
                if not record.is_file():
                    errors.append(f"formal_record_missing:{candidate_id}:{source_id}")
            override = candidate.get("closure_override")
            if override is not None:
                valid_override = (
                    isinstance(override, dict)
                    and override.get("status") == "waived"
                    and override.get("confirmed_by_user") is True
                    and bool(str(override.get("reason", "")).strip())
                )
                if not valid_override:
                    errors.append(f"invalid_closure_override:{candidate_id}")

            candidate_path = literature / note
            if not candidate_path.is_file():
                errors.append(f"candidate_note_missing:{candidate_id}:{note}")
                continue
            frontmatter = candidate["_frontmatter"]
            if frontmatter.get("candidate_id") != candidate_id:
                errors.append(f"candidate_note_id_mismatch:{candidate_id}")
            if frontmatter.get("project_id") != project_id:
                errors.append(f"candidate_note_project_mismatch:{candidate_id}")
            if frontmatter.get("evidence_role") != "none":
                errors.append(f"candidate_note_evidence_role:{candidate_id}")
            note_route_ids = frontmatter.get("route_ids")
            if isinstance(note_route_ids, list) and set(note_route_ids) != set(route_ids):
                errors.append(f"candidate_note_route_ids_mismatch:{candidate_id}")
            text = candidate["_text"]
            if "发现来源：[[" not in text:
                errors.append(f"candidate_discovery_link_missing:{candidate_id}")
            for route_id in route_ids:
                route_page = str(route_by_id.get(route_id, {}).get("route_page") or "")
                if route_page and PurePosixPath(route_page).stem not in text:
                    errors.append(f"candidate_route_link_missing:{candidate_id}:{route_id}")
            if source_id and source_id not in text:
                errors.append(f"candidate_record_link_missing:{candidate_id}:{source_id}")

        for route_id, route in route_by_id.items():
            for candidate_id in route.get("candidate_ids", []) + route.get("related_candidate_ids", []):
                if candidate_id not in candidate_by_id:
                    errors.append(f"unknown_route_candidate:{route_id}:{candidate_id}")
            ordered_ids = route.get("candidate_ids", [])
            for index, candidate_id in enumerate(ordered_ids):
                candidate = candidate_by_id.get(candidate_id)
                if not candidate:
                    continue
                text = str(candidate.get("_text") or "")
                if index > 0 and ordered_ids[index - 1] not in text:
                    errors.append(
                        f"candidate_previous_link_missing:{route_id}:{candidate_id}:{ordered_ids[index - 1]}"
                    )
                if index + 1 < len(ordered_ids) and ordered_ids[index + 1] not in text:
                    errors.append(
                        f"candidate_next_link_missing:{route_id}:{candidate_id}:{ordered_ids[index + 1]}"
                    )

        valid_relations = {
            "derived_from", "extends", "parallel_foundation", "converges_to", "pending",
        }
        for edge in edges:
            if not isinstance(edge, dict):
                errors.append("lineage_edge_not_object")
                continue
            relation = edge.get("relation")
            source = edge.get("from_candidate_id")
            target = edge.get("to_candidate_id")
            if relation not in valid_relations:
                errors.append(f"invalid_lineage_relation:{relation}")
            if source not in candidate_by_id:
                errors.append(f"unknown_lineage_source:{source}")
            if target not in candidate_by_id:
                errors.append(f"unknown_lineage_target:{target}")

        return {
            "project_id": project_id,
            "status": "PASS" if not errors else "FAIL",
            "errors": sorted(set(errors)),
            "warnings": sorted(set(warnings)),
            "route_count": len(route_by_id),
            "candidate_count": len(candidate_by_id),
            "lineage_edge_count": len(edges),
            "pending_lineage": sum(edge["relation"] == "pending" for edge in edges),
        }

    def reading_check(self, project_id: str) -> dict:
        return self._validate_literature_routes(project_id)
