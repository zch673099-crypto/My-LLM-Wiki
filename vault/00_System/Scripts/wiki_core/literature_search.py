"""Manuscript-local discovery history. Never a source registry or a reading route."""
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date
from urllib.parse import urlsplit

from agent_lock import AgentLock
from .io import atomic_write, frontmatter, local_path, sources, unique_pairs
from .research_reader import read_stable, require

LOG = "literature/search_log.jsonl"
LIMIT = 32 * 1024 * 1024
FIELDS = {"title", "authors", "year", "venue", "doi", "url", "source_id", "locator", "kind"}
PRIVATE = re.compile(r"(?i)[a-z]:[\\/](?!/)|\\|/(?:users|home)/|(?:token|password|api[_-]?key|密钥)\s*[:=]|[\x00-\x1f]")


def clean(value, limit=1024):
    require(isinstance(value, str) and len(value) <= limit and not PRIVATE.search(value),
            "expected a short public bibliographic field")
    return value.strip()


def doi_key(doi):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi.strip().casefold())


def title_key(title):
    return "".join(c for c in unicodedata.normalize("NFKC", title).casefold() if c.isalnum())


# Only explicitly non-paper materials are exempt. Unknown and uncited works stay due.
NON_PAPER = {"期刊指南", "技术备忘录", "章节", "非论文", "软件", "数据集", "网页说明"}


def mark(row):
    required = row.get("kind") not in NON_PAPER
    require(row.setdefault("candidate_required", required) is required,
            "inconsistent candidate marker")
    return row


def hit(item, registry):
    require(isinstance(item, dict) and item.keys() <= FIELDS, "unknown hit fields")
    row = dict(item)
    if "source_id" in row:
        sid = row["source_id"]
        require(isinstance(sid, str) and sid in registry, "unknown source_id")
        meta = registry[sid]
        authors = meta.get("authors") or []
        if isinstance(authors, list):
            authors = "; ".join(str(a.get("family", "")) if isinstance(a, dict) else str(a)
                                for a in authors)
        for key in ("title", "authors", "year", "venue", "doi"):
            value = authors if key == "authors" else meta.get(key)
            if value:
                if row.get(key) and key in {"doi", "title"}:
                    norm = doi_key if key == "doi" else title_key
                    require(isinstance(row[key], str) and norm(row[key]) == norm(value),
                            "source identity conflict")
                row[key] = value
    if type(row.get("year")) is int:
        row["year"] = str(row["year"])
    row = {k: clean(v, 4096 if k == "authors" else 1024) for k, v in row.items() if v is not None}
    if row.get("year"):
        require(re.fullmatch(r"\d{4}", row["year"]), "invalid publication year")
    if row.get("doi"):
        row["doi"] = doi_key(row["doi"])
        require(re.fullmatch(r"10\.\d{4,9}/[^\s?#]+", row["doi"]), "invalid DOI")
    if row.get("url"):
        u = urlsplit(row["url"])
        require(u.scheme in {"http", "https"} and u.hostname and "@" not in u.netloc
                and not u.query and not u.fragment, "use a public landing URL without credentials or query")
    require(row.get("doi") or title_key(row.get("title", "")), "missing title or DOI")
    return mark(row)


def batch(data, registry):
    keys = {"batch", "date", "channel", "topic", "hits"}
    require(isinstance(data, dict) and data.keys() == keys, "invalid search batch keys")
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", clean(data["batch"])), "invalid batch")
    date.fromisoformat(clean(data["date"]))
    require(data["channel"] in ("local", "web", "backfill") and clean(data["topic"], 240),
            "missing search context")
    require(isinstance(data["hits"], list) and len(data["hits"]) <= 500, "expected at most 500 hits")
    return {**data, "hits": [hit(row, registry) for row in data["hits"]], "evidence_role": "none"}


def history(path, project):
    raw = read_stable(path, LIMIT) if path.exists() else b""
    require(not raw or raw.endswith(b"\n"), "truncated search log")
    entries = {}
    for line in raw.splitlines():
        event = json.loads(line, object_pairs_hook=unique_pairs)
        require(isinstance(event, dict) and event.get("project_id") == project
                and event.get("evidence_role") == "none" and event["batch"] not in entries,
                "invalid search history")
        for row in event["hits"]:
            mark(row)  # Legacy batches compare identically on replay.
        entries[event["batch"]] = event
    return raw, entries


def record(manager, project, request, token):
    manager.load_state(project)
    path = local_path(manager.workspace(project), LOG)
    registry = sources(local_path(manager.root, "_meta/source_registry.yml"))
    event = dict(batch(request, registry), project_id=project)
    lock = AgentLock(manager.root)
    with lock._guard():
        require(path.relative_to(manager.root).as_posix() in lock._owned(token)["allowed_paths"],
                "exact search log lock required")
        raw, entries = history(path, project)
        previous = entries.get(event["batch"])
        require(previous is None or previous == event, "batch already exists with different contents")
        if previous is None:
            line = json.dumps(event, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            content = raw + line.encode() + b"\n"
            require(len(content) <= LIMIT, "search log capacity exceeded")
            atomic_write(path, content)
            require(read_stable(path, LIMIT) == content, "search log verification failed")
    return {"status": "unchanged" if previous else "recorded", "batch": event["batch"],
            "hits": len(event["hits"]), "evidence_role": "none"}


def route_memberships(manager, ws, project):
    memberships = defaultdict(set)
    folder = local_path(ws, "literature/routes")
    for file in sorted(folder.glob("*.md")):
        path = local_path(folder, file.name)
        meta = frontmatter(path)
        route = meta.get("route_id")
        if not route or meta.get("project_id") != project:
            continue
        text = path.read_text(encoding="utf-8-sig")
        for heading, ordered in (("阅读顺序", True), ("相关但非阻塞", False)):
            for cid, _ in manager._route_candidate_links(text, heading, ordered):
                memberships[cid].add(route)
    return memberships


def listing(manager, project, query="", unrouted=False, pending=False):
    manager.load_state(project)
    ws = manager.workspace(project)
    _, entries = history(local_path(ws, LOG), project)
    hits = [(b, r) for b in entries.values() for r in b["hits"]]
    # Title fallback is safe only when the title has no competing DOI versions.
    titles = defaultdict(set)
    candidates = []
    folder = local_path(ws, "literature/candidates")
    for file in sorted(folder.glob("cand_*.md")):
        path = local_path(folder, file.name)
        heading = re.search(r"(?m)^#\s+(.+)", path.read_text(encoding="utf-8"))
        meta = frontmatter(path)
        if meta.get("project_id", project) != project:
            continue
        candidates.append((file.stem, {"title": heading[1] if heading else "",
                                       "doi": meta.get("doi") or "",
                                       "source_id": meta.get("source_id") or ""}))
    by_source = defaultdict(set)
    for _, row in hits + candidates:
        if row.get("source_id") and row.get("doi"):
            by_source[row["source_id"]].add(doi_key(row["doi"]))
        if row.get("title") and row.get("doi"):
            titles[title_key(row["title"])].add(doi_key(row["doi"]))

    def identity(row):
        sid = row.get("source_id")
        if sid and len(by_source[sid]) == 1:
            return next(iter(by_source[sid]))
        key = title_key(row.get("title", ""))
        if row.get("doi"):
            return doi_key(row["doi"])
        return next(iter(titles[key])) if len(titles[key]) == 1 else "title:" + key

    bound = defaultdict(list)
    for cid, row in candidates:
        bound[identity(row)].append(cid)
    papers = {}
    for b, row in hits:
        key = identity(row)
        ref = papers.setdefault(key, {"candidate_ids": bound.get(key, []), "searches": []})
        ref["candidate_required"] = ref.get("candidate_required", False) or row["candidate_required"]
        ref.update({k: v for k, v in row.items() if v and k not in {"locator", "candidate_required"}})
        context = {k: b[k] for k in ("batch", "date", "topic", "channel")}
        if row.get("locator"):
            context["locator"] = row["locator"]
        if context not in ref["searches"]:
            ref["searches"].append(context)
        if key.startswith("title:") and len(titles[key[6:]]) > 1:
            ref["ambiguous_version"] = True
    memberships = route_memberships(manager, ws, project)
    for ref in papers.values():
        ids = ref["candidate_ids"]
        ref["route_ids"] = sorted({rid for cid in ids for rid in memberships[cid]})
        if not ref["candidate_required"]:
            status = "not_applicable"
        elif ref.get("ambiguous_version") or len(ids) > 1:
            status = "needs_review"
        elif ref["route_ids"]:
            status = "routed"
        else:
            status = "pending"
        ref["candidate_status"] = status
    selected = [p for p in papers.values() if not (unrouted and p["candidate_ids"])
                and (not pending or p["candidate_status"] in {"pending", "needs_review"})
                and query.casefold() in json.dumps(p, ensure_ascii=False).casefold()]
    return {"project_id": project, "batches": len(entries), "hits": len(hits), "papers": selected,
            "count": len(selected), "evidence_role": "none"}


def run(manager, args):
    if args.command == "search-list":
        return listing(manager, args.project_id, args.query, args.unrouted, args.pending)
    data = sys.stdin.buffer.read(LIMIT + 1)
    require(0 < len(data) <= LIMIT, "expected one UTF-8 search batch on stdin")
    request = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_pairs)
    return record(manager, args.project_id, request, os.getenv("WIKI_WRITER_TOKEN", ""))
