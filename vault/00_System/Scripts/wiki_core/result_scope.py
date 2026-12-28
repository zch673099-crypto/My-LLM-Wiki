"""Result permissions are scoped decisions, not a global writing mode."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .io import local_path, unique_pairs, write_text
from .research_reader import digest, require, read_stable
from .routes import WorkspaceError

CLAIM = re.compile(r"<!--\s*claim:\s*(CLM-\d{3,})\s*-->")
RESULT = re.compile(r"<!--\s*result:\s*(RES-\d{3,})\s*-->")
PLACEHOLDER = re.compile(
    r"<!--\s*placeholder:\s*(result_required|experiment_pending|interpretation_pending)\s*-->")
ROLE = re.compile(r"(?i)results?|discussion|conclusions?|abstract|captions?|presentation|slides?|"
                  r"summary|findings?|结果|讨论|结论|摘要|图注|表注|汇报")
TITLE = re.compile(r"(?i)(?:[\d.]+\s*)?(?:results?|discussion|conclusions?|abstract|captions?|"
                   r"presentation|slides?|summary|findings?|结果|讨论|结论|摘要|图注|表注|汇报)"
                   r"(?:\s+(?:and|&)\s+(?:discussion|conclusions?))?")
RISK = re.compile(
    r"(?i)(?:RMSE|NSE|KGE|MAE|R(?:\^?2|²)|p\s*[<=>])\s*[=:≈<>]?\s*-?\d|\d\s*[%％]|"
    r"本研究(?:证明|发现|取得|表明|验证了)|(?:结果|实验)表明|显著(?:优于|提高|降低)|证明了|"
    r"(?:我们的?|本模型|模型|校准|预测|误差|精度|性能).{0,15}(?:实现了|降低了|提高了|达到了)|"
    r"\b(?:we (?:found|achieved|demonstrated)|our (?:results?|model|experiment|analysis) "
    r"(?:show|achiev|demonstrat|outperform)|significantly outperforms?|achieved\s+\d)")
ARTIFACT = re.compile(r"(figure:FIG|table:TAB)-\d{3,}#(?:panel|row)-[a-z0-9_-]+")
TARGET = re.compile(r"(?:draft|presentation|submission)/[\w.-]+\.md")
RESULT_ID = re.compile(r"RES-\d{3,}")


def manifest(workspace):
    file = local_path(workspace, "outputs/manifest.json")
    if not file.exists():
        return {"schema_version": 1, "project_id": workspace.name, "results": {}, "figures": {}, "tables": {}}
    data = json.loads(read_stable(file, 1024 * 1024), object_pairs_hook=unique_pairs)
    require(isinstance(data, dict) and data.get("schema_version") == 1
            and data.get("project_id") == workspace.name, "wrong output manifest identity")
    for key, pattern in (("results", RESULT_ID), ("figures", re.compile(r"FIG-\d{3,}")),
                         ("tables", re.compile(r"TAB-\d{3,}"))):
        group = data.setdefault(key, {})
        require(isinstance(group, dict) and all(pattern.fullmatch(k) and isinstance(v, dict)
                                                for k, v in group.items()), "invalid output registry")
    return data


def workspace_files(root):
    """Validate entries before descending (os.walk/rglob can traverse junctions)."""
    from .research_reader import _file_stat, directory_chain
    directory_chain(root)
    stack = [root]
    while stack:
        for path in stack.pop().iterdir():
            info = path.lstat()
            require(not getattr(info, "st_file_attributes", 0) & 1024 and not path.is_symlink(),
                    "redirected manuscript entry")
            if path.is_dir():
                _file_stat(path, directory=True)
                stack.append(path)
            else:
                _file_stat(path)
                yield path


def snapshot_content(workspace):
    """Never copy unchecked directories, auxiliary indexes, data or local bindings."""
    files = {name: read_stable(local_path(workspace, name))
             for name in ("outline.md", "claim_map.md", "decisions.md", "TODO.md")}
    for path in draft_paths(workspace):
        files[path.relative_to(workspace).as_posix()] = read_stable(path)
    review = local_path(workspace, "reviews/current_review.md")
    if review.is_file():
        files["review.md"] = read_stable(review)
    return files


def draft_paths(workspace):
    for folder in ("draft", "presentation", "submission"):
        base = local_path(workspace, folder)
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            rel = f"{folder}/{path.name}"
            checked = local_path(workspace, rel)
            require(checked.is_file() and TARGET.fullmatch(rel) and not path.name.startswith(".")
                    and checked.stat().st_nlink == 1, "unsupported file or nested draft directory")
            yield checked


def _decisions(workspace):
    path = local_path(workspace, "decisions.md")
    text = read_stable(path).decode("utf-8-sig") if path.exists() and path.stat().st_size else ""
    active = {}
    items = re.split(r"(?m)^##[ \t]+", re.sub(r"(?s)<!--.*?-->", "", text))[1:]
    seen = set()
    for item in items:
        code = item.partition("\n")[0].strip()
        if not re.fullmatch(r"R\d{3,}", code):
            continue
        values = re.findall(r"(?m)^- ([a-z_]+): ([^\r\n]+)", item)
        row = dict(values)
        if row.get("level") != "result_scope":
            continue
        require(len(values) == len(row) and code not in seen, "ambiguous approval")
        seen.add(code)
        rid = row.get("result_id", "")
        require(RESULT_ID.fullmatch(rid) and row.get("status") in {"accepted", "revoked"},
                "invalid scoped decision")
        active[rid] = row
    return text, active


def proposal(workspace, data, claims, rid):
    item = data["results"].get(rid)
    require(item and set(item) == {"statement", "claim_id", "metric", "strength", "limits",
                                  "targets", "assets"}, "incomplete result specification")
    cid = item["claim_id"]
    row = claims.get(cid)
    require(row and row["attribute"] == "research_result" and row["status"] in {"blocked_result", "ready"}
            and row["claim"] == item["statement"] and isinstance(item["limits"], str)
            and item["limits"].strip() and item["strength"] in {"high", "medium", "low"}
            and re.fullmatch(r"[\w.-]+", item["metric"]) and item["statement"].strip()
            and not re.search(r"<!--|[\r\n]|!\[", item["statement"]), "invalid result statement")
    targets, refs = item["targets"], item["assets"]
    require(isinstance(targets, list) and targets and len(set(targets)) == len(targets)
            and all(TARGET.fullmatch(name) for name in targets), "explicit result targets required")
    require(isinstance(refs, list) and refs and len(set(refs)) == len(refs)
            and all(ARTIFACT.fullmatch(r) for r in refs), "pin result panels or rows")
    expected = {f"result:{rid}#{item['metric']}", *refs}
    require({x.strip() for x in row["evidence_ref"].split(";")} == expected,
            "result differs from its claim evidence")
    dependencies = {}
    from .outputs import active_grant, bindings, receipt
    for ref in refs:
        asset, locator = ref.split(":")[1].split("#")
        group, part, kind = (("figures", "panels", "panel") if asset.startswith("FIG")
                             else ("tables", "rows", "row"))
        spec = data[group].get(asset)
        require(spec and not spec.get("synthetic") and ("input" in spec or "inputs" in spec) and locator in {
            f"{kind}-{p['id']}" for p in spec[part] if p.get("kind") != "schematic"},
            "missing quantitative result panel or row")
        proof = receipt(workspace, asset, spec)
        for key, part_spec in bindings(spec):
            recorded = proof["input"][key] if "inputs" in spec else proof["input"]
            require(proof["access"]=="shareable" and proof["verified"]
                    and all(k in part_spec["input"] and part_spec["input"][k]==recorded[k]
                            for k in ("sha256","commit")), "private, unpinned or unchecked output")
        dependencies[asset] = {"science": proof["scientific_id"], "grant": active_grant(workspace, spec)}
        if asset.startswith("TAB"):
            dependencies[asset]["table_sha256"] = proof["files"]["md"]
    return {"manuscript": workspace.name, "result_id": rid, **item, "assets": dependencies,
            "locators": refs, "section": row["section"]}


def authorized(workspace, claims):
    _, decisions = _decisions(workspace)
    data = manifest(workspace)
    valid, stale = {}, []
    for rid, row in decisions.items():
        if row["status"] != "accepted":
            continue
        try:
            current = proposal(workspace, data, claims, rid)
            require(row["scope_hash"] == digest(current))
            valid[rid] = current
        except (WorkspaceError, KeyError, TypeError, ValueError, OSError):
            stale.append(rid)
    return valid, stale


def preview(manager, project_id, ids, *, revoke=False):
    from manuscript_workspace import parse_claim_rows
    from .outputs import verify_frozen
    workspace = manager.workspace(project_id)
    ids = sorted(ids)
    require(ids and len(set(ids)) == len(ids) and all(RESULT_ID.fullmatch(r) for r in ids))
    prior, decisions = _decisions(workspace)
    reviewed = {}
    if revoke:
        grants = []
        for rid in ids:
            last = decisions.get(rid)
            require(last and last["status"] == "accepted", "no current approval to revoke")
            grants.append({"result_id": rid, "prior_hash": last["scope_hash"]})
    else:
        basis = _local_input_hashes(workspace)
        rows = parse_claim_rows(local_path(workspace, "claim_map.md"))
        claims = {row["claim_id"]: row for row in rows}
        require(len(rows) == len(claims), "duplicate claims")
        data = manifest(workspace)
        grants = [proposal(workspace, data, claims, rid) for rid in ids]
        for asset in sorted({a for grant in grants for a in grant["assets"]}):
            verify_frozen(manager, project_id, data, asset)
            source = data["figures" if asset.startswith("FIG") else "tables"][asset]
            reviewed[asset] = {k: source[k] for k in (
                "inputs" if "inputs" in source else "input", "population", "question", "limitations", "caption")}
            if source.get("craft")==2:
                reviewed[asset].update(panels=source["panels"], design=source["design"])
    result = {"project_id": project_id, "action": "revoked" if revoke else "accepted",
              "changes": grants, "prior": digest(prior)}
    if not revoke:
        require(basis == _local_input_hashes(workspace), "inputs changed during preview")
        result.update(inputs=basis, evidence=reviewed)
    return {**result, "preview_id": digest(result)}


def _local_input_hashes(workspace):
    return {name: digest(read_stable(local_path(workspace, name)))
            for name in ("claim_map.md", "outputs/manifest.json", "workspace.json")}


def decide(manager, project_id, ids, *, preview_id, confirm_user, token, revoke=False):
    from agent_lock import AgentLock
    from manuscript_workspace import utc_now
    require(confirm_user and preview_id, "confirmed exact preview required")
    workspace = manager.workspace(project_id)
    path = local_path(workspace, "decisions.md")
    lock = AgentLock(manager.root)
    rel = path.relative_to(manager.root).as_posix()
    require(rel in lock._owned(token)["allowed_paths"], "decision path outside lock")
    check = preview(manager, project_id, ids, revoke=revoke)
    require(preview_id == check["preview_id"], "stale or replayed result preview")
    with lock._guard():
        text, _ = _decisions(workspace)
        require(rel in lock._owned(token)["allowed_paths"] and digest(text) == check["prior"],
                "decisions changed")
        if not revoke:
            require(check["inputs"] == _local_input_hashes(workspace), "batch changed; preview again")
            from manuscript_workspace import parse_claim_rows
            claims = {c["claim_id"]: c for c in parse_claim_rows(local_path(workspace, "claim_map.md"))}
            data = manifest(workspace)
            require(all(proposal(workspace, data, claims, g["result_id"]) == g for g in check["changes"]),
                    "scope or files changed after preview")
        last = max([int(n) for n in re.findall(r"(?m)^##\s+R(\d+)", text)] or [0])
        for i, item in enumerate(check["changes"], last + 1):
            text += (f"\n\n## R{i:03d}\n\n- level: result_scope\n- status: {check['action']}\n"
                     f"- result_id: {item['result_id']}\n- scope_hash: {digest(item)}\n"
                     f"- batch: {preview_id}\n- confirmed_at: {utc_now()}\n")
        write_text(path, text)
    return {"project_id": project_id, "action": check["action"], "batch": preview_id, "ids": ids}


def _content(block):
    clean = PLACEHOLDER.sub("", RESULT.sub("", CLAIM.sub("", block)))
    return re.sub(r"<!--\s*paragraph:\s*P\d+\s*-->", "", clean).strip()


def gate(rel, text, claims, grants, protected=False):
    """Never discard non-placeholder words, including embedded metrics and headings."""
    errors = []
    protected = protected or bool(ROLE.search(rel)) or not rel.startswith("draft/")
    protected = protected or any(ROLE.search(x) for x in text.splitlines() if x.lstrip().startswith("#"))
    for block in re.split(r"\r?\n[ \t]*\r?\n", text):
        body = _content(block)
        if not body:
            continue
        if body.startswith("#") and TITLE.fullmatch(body.lstrip("# ").strip()):
            continue
        ids, results = CLAIM.findall(block), RESULT.findall(block)
        marked = any(claims.get(cid, {}).get("attribute") == "research_result" for cid in ids)
        if not (protected or RISK.search(body) or marked or results):
            continue
        if len(results) != 1 or not ids:
            errors.append(f"unauthorized_results_content:{rel}")
            if not ids:
                errors.append(f"result_claim_without_marker:{rel}")
            continue
        grant = grants.get(results[0])
        if not grant or rel not in grant["targets"] or grant["statement"] != body:
            errors.append(f"unauthorized_result_use:{rel}:{results[0]}")
        elif ids != [grant["claim_id"]] or claims[ids[0]]["status"] != "ready":
            errors.append(f"result_claim_not_ready:{rel}:{results[0]}")
    return errors
