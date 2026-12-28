"""Read-only claim-to-source and manuscript-to-output audit. No external reads by default."""
from __future__ import annotations

from collections import Counter, defaultdict
import re
import unicodedata

from .io import local_path, sources
from .research_reader import digest, read_stable, require
from .result_scope import CLAIM, PLACEHOLDER, RESULT, authorized, draft_paths, manifest
from .routes import WorkspaceError


def normalize(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[\s\W_]+", " ", text).strip()


def locate(text, locator):
    """No substring matches, TOC references or arbitrary mentions of table numbers."""
    if re.fullmatch(r"L[1-9]\d*(?:-L[1-9]\d*)?", locator):
        bounds = [int(x) for x in re.findall(r"\d+", locator)]
        lines = text.split("\n")
        if 1 <= bounds[0] <= bounds[-1] <= len(lines) and bounds[-1]-bounds[0] < 80:
            return bounds[0], bounds[-1]
        return None
    want = normalize(locator.removeprefix("§"))
    matches = []
    fenced = False
    front = text.startswith("---\n")
    lines = text.split("\n")  # form feed in OCR is a page marker, not an editor newline
    for index, line in enumerate(lines, 1):
        if front:
            if index > 1 and line.strip() == "---":
                front = False
            continue
        if line.startswith(("~~~", "'''", "\x60\x60\x60")):
            fenced = not fenced
            continue
        if fenced or len(line) > 400 or "...." in line:
            continue
        body = re.sub(r"^[#*\s]+|[#*\s]+$", "", line)
        heading = line.lstrip().startswith("#")
        value = normalize(body)
        if locator.startswith("§") or not re.match(r"(?:Table|Figure|Appendix) ", locator):
            if not heading and (len(body) > 160 or not body or body.endswith((".", "。", ";", "；"))):
                continue
            if index > 1 and re.fullmatch(r"\d+(?:\.\d+)*\.?", lines[index-2].strip()):
                value = normalize(lines[index-2] + " " + body)
            unnumbered = re.sub(r"^(?:\d+\s+)+", "", value)
            num = re.match(r"^(?:§\s*)?(\d+(?:\.\d+)*)(?![\d.])", body)
            if (want in {value, unnumbered} or
                    (heading and num and locator.removeprefix("§") == num.group(1))):
                matches.append(index)
        else:
            value = re.sub(r"^fig ", "figure ", value)
            if value == want or (value.startswith(want+" ") and
                                 re.match(r"(?i)^(table|fig(?:ure)?\.?|appendix)\s+[\w.-]+", body)):
                matches.append(index)
    return (matches[0], matches[0]) if len(matches) == 1 else None


def references(registry, rows):
    ids = sorted({ref.strip().split("#")[0] for row in rows for ref in row["evidence_ref"].split(";")
                  if ref.strip().startswith("src_")})
    items, missing, bib, used_dois = [], [], [], {}
    def clean(s):
        return re.sub(r"([&%$#_{}])", r"\\\1", str(s).replace("\\", " ").replace("\n", " "))
    for sid in ids:
        meta = registry.get(sid, {})
        names = meta.get("authors", [])
        authors = ["{}, {}".format(a["family"], a.get("given", "")).rstrip(", ")
                   if isinstance(a, dict) and a.get("family") else a if isinstance(a, str) else ""
                   for a in names] if isinstance(names, list) else []
        fields = {"author": " and ".join(authors), "title": meta.get("title"),
                  "year": meta.get("year"), "journal": meta.get("venue")}
        doi = str(meta.get("doi") or "")
        if not all(fields.values()) or not all(authors) or meta.get("metadata_status") != "verified":
            missing.append(f"metadata:{sid}")
        if doi:
            if not re.fullmatch(r"10\.\d{4,9}/\S+", doi, re.I):
                missing.append(f"invalid_doi:{sid}")
            elif doi.casefold() in used_dois:
                missing.append(f"duplicate_doi:{sid}:{used_dois[doi.casefold()]}")
            else:
                fields["doi"] = doi
                used_dois[doi.casefold()] = sid
        kind = "article" if meta.get("venue_type") in {"journal", "journal_article"} else "misc"
        if kind == "misc":
            fields["howpublished"] = fields.pop("journal")
        items.append({"source_id": sid, "type": kind, **fields})
        body = ",\n".join(f"  {key} = {{{clean(v)}}}" for key, v in fields.items() if v)
        bib.append(f"@{kind}{{{sid},\n{body}\n}}")
    return {"items": items, "missing": missing, "bibtex": "\n\n".join(bib),
            "verification": "local metadata only; no DOI resolution"}


def _sections(text):
    headings = list(re.finditer(r"(?m)^## O(\d+)[ \t]+([^\n]+)", text))
    for i, match in enumerate(headings):
        body = text[match.end():headings[i+1].start() if i+1 < len(headings) else len(text)]
        fields = dict(re.findall(r"(?m)^- ([^:：\n]+)[:：](.*)$", body))
        allowed = set()
        rule = fields.get("可用 Claim IDs", fields.get("claims"))
        for first, last in re.findall(r"CLM-(\d+)(?:\s*[–—~-]\s*(?:CLM-)?(\d+))?", rule or ""):
            span = int(last or first) - int(first)
            require(0 <= span <= 500, "invalid outline claim range")
            allowed.update(f"CLM-{v:03d}" for v in range(int(first), int(first)+span+1))
        yield match[1], {"title": match[2].strip(), "allowed": sorted(allowed) if rule is not None else None,
                         "question": fields.get("核心问题"), "position": fields.get("核心论点"),
                         "limits": fields.get("明确不写"), "risk": fields.get("证据风险")}


def visible_citation(body, meta):
    """Author-year in prose, not a source marker, URL, or bibliography entry."""
    authors = meta.get("authors") or []
    if not isinstance(authors, list) or not authors or not meta.get("year"):
        return False
    first = authors[0]
    family = first.get("family") if isinstance(first, dict) else str(first).split(",")[0]
    if not family:
        return False
    name = re.escape(unicodedata.normalize("NFKC", family.strip()))
    year = re.escape(str(meta["year"]))
    text = unicodedata.normalize("NFKC", body)
    text = re.sub(r"https?://[^\s)]+|<!--.*?-->", "", text, flags=re.S)
    other = r"(?:et\s+al\.?|等人?|(?:and|&|和|与)\s*[\w’'.-]+)"
    return bool(re.search(rf"(?<![a-z0-9_]){name}(?![a-z])\s*(?:{other})?"
                          rf"(?:\s*[, (]\s*|\s+){year}[a-z]?(?![a-z0-9])", text, re.I))


def _trace(workspace, sections, by_id, registry):
    uses, pending, issues = defaultdict(list), [], []
    citation_gaps = []
    files = set()
    for path in draft_paths(workspace):
        rel = path.relative_to(workspace).as_posix()
        part = path.name.split("_")[0] if path.parent.name == "draft" else None
        files.add(part)
        rule = sections.get(part, {}).get("allowed")
        text = path.read_text(encoding="utf-8")
        if PLACEHOLDER.search(text) or not text.strip():
            pending.append(rel)
        for i, block in enumerate(re.split(r"\n[ \t]*\n", text), 1):
            name = re.search(r"<!--\s*paragraph:\s*(P\d+)\s*-->", block)
            pos = rel+"#"+(name[1] if name else f"block{i}")
            body = re.sub(r"(?m)^#.*?$|<!--.*?-->", "", block).strip()
            for cid in CLAIM.findall(block):
                uses[cid].append(pos)
                ids = {ref.strip().partition("#")[0]
                       for ref in by_id.get(cid, {}).get("evidence_ref", "").split(";")
                       if ref.strip().startswith("src_")}
                if ids and not any(visible_citation(body, registry.get(sid, {})) for sid in ids):
                    citation_gaps.append({"claim": cid, "paragraph": pos, "sources": sorted(ids)})
                if by_id.get(cid, {}).get("status") != "ready":
                    issues.append(f"not_ready:{cid}:{pos}")
                if rule is not None and cid not in rule:
                    issues.append(f"outside_outline:{cid}:{pos}")
            if body and not CLAIM.search(block):
                issues.append(f"unmapped_paragraph:{pos}")
    pending.extend("O"+part for part in sections.keys()-files)
    return dict(uses), sorted(pending), issues, citation_gaps


def _proof(manager, ref, registry, cache):
    name, _, tag = ref.partition("#")
    if name not in cache:
        if name.startswith("src_"):
            path = local_path(manager.root, registry[name]["converted_file"], "03_Raw_Sources/Converted/Papers")
        else:
            path = local_path(manager.root, name.removeprefix("wiki:"))
        content = read_stable(path)
        cache[name] = (content.decode("utf-8-sig").replace("\r\n", "\n"), digest(content))
    text, fingerprint = cache[name]
    span = locate(text, tag)
    return {"source": name, "locator": tag, "lines": span, "sha256": fingerprint,
            "status": "located" if span else "unresolved_or_ambiguous"}


def report(manager, project, action, *, verify_inputs=False):
    from manuscript_workspace import parse_claim_rows
    workspace = manager.workspace(project)
    from .result_scope import workspace_files
    list(workspace_files(workspace))
    rows = parse_claim_rows(local_path(workspace, "claim_map.md"))
    registry = sources(local_path(manager.root, "_meta/source_registry.yml"))
    bibliography = references(registry, rows)
    if action == "references":
        return bibliography
    check = manager.check(project)
    by_id = {r["claim_id"]: r for r in rows}
    outline = local_path(workspace, "outline.md").read_text(encoding="utf-8")
    sections = dict(_sections(outline))
    uses, placeholders, issues, citation_gaps = _trace(workspace, sections, by_id, registry)
    strengths, proofs, cache = {}, {}, {}
    issues.extend(check["errors"])
    issues.extend(w for w in check["warnings"] if w.startswith("review_conversion_quality:"))
    for row in rows:
        cid = row["claim_id"]
        if row["status"] != "ready":
            continue
        refs = [r.strip() for r in row["evidence_ref"].split(";")]
        strengths[cid] = []
        for ref in refs:
            if not ref.startswith(("src_", "wiki:")):
                continue
            name = ref.partition("#")[0]
            if any(f":{cid}" in item for item in check["errors"]):
                continue
            strengths[cid].append(registry.get(name, {}).get("evidence_weight", "unverified"))
            try:
                record = _proof(manager, ref, registry, cache)
                proofs.setdefault(cid, []).append(record)
                if not record["lines"]:
                    issues.append(f"unresolved:{cid}:{ref}")
            except (ValueError, KeyError, OSError, WorkspaceError):
                issues.append(f"unavailable:{cid}:{name}")

    grants, _ = authorized(workspace, by_id)
    for rid, grant in grants.items():
        strengths[grant["claim_id"]] = [grant["strength"]]
    assets = sorted({aid for grant in grants.values() for aid in grant["assets"]})
    if verify_inputs:
        from .outputs import verify_frozen
        for asset in assets:
            try:
                verify_frozen(manager, project, manifest(workspace), asset)
            except (ValueError, KeyError, OSError, WorkspaceError, TypeError):
                issues.append("input_changed_or_unavailable:"+asset)
    if action == "submission-check":
        issues.extend(f"unresolved_final_review:{key}" for key in check["final_review"])
        issues.extend(f"missing_visible_citation:{gap['claim']}:{gap['paragraph']}"
                      for gap in citation_gaps)
        issues.extend(f"unfinished:{item}" for item in placeholders)
        issues.extend(bibliography["missing"])
        if not sections or not uses:
            issues.append("no_auditable_draft")
        if grants and not verify_inputs:
            issues.append("verify_frozen_inputs_explicitly")
        for row in rows:
            if row["status"] != "ready" and row["claim_id"] in uses:
                issues.append("unresolved_claim:"+row["claim_id"])
    counts = Counter(row["status"] for row in rows)
    review = local_path(workspace, "reviews/current_review.md")
    advisories = []
    if review.is_file():
        old = re.search(r"(\d+)\s*条\s*ready", review.read_text(encoding="utf-8"))
        if old and int(old[1]) != counts["ready"]:
            advisories.append(f"stale_review_count:{old[1]}->{counts['ready']}")

    result = {"project_id": project, "status": "BLOCKED" if issues else "PASS",
              "mode": "requested_input_check" if verify_inputs else "vault_only",
              "claim_status": dict(counts), "used_at": uses, "placeholders": placeholders,
              "issues": sorted(set(issues)), "advisories": advisories, "evidence": proofs,
              "strengths": strengths, "approved_results": sorted(grants),
              "citation_gaps": citation_gaps,
              "final_review": check["final_review"],
              "human_review": ["sentence-level citation scope and author-year ambiguity",
                               "entailment", "alternatives", "uncertainty", "data permissions",
                               "visual proof", "journal-specific policies"]}
    if action == "argument-map":
        result.update(sections=sections, claims=[{**r, "uses": uses.get(r["claim_id"], [])}
                                               for r in rows])
    return result
