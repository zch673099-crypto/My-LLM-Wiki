"""Manuscript output registry, rendering and local integrity receipts."""
from __future__ import annotations

from contextlib import nullcontext
import os
import json
from pathlib import Path
import re

from . import figures, figure_design
from .data_profile import dataset
from .io import local_path, unique_pairs
from .research_reader import (digest, directory_chain, inspect_file, read_stable, require,
                              scope, validate_root)
from .result_scope import manifest
from .routes import WorkspaceError


def bindings(spec):
    if "inputs" in spec:
        for key, inp in spec["inputs"].items():
            yield key, {"input": inp, "panels":[p for p in spec["panels"] if p.get("source")==key]}
    elif "input" in spec:
        yield "default", spec


def _spec(data, asset):
    require(re.fullmatch(r"(?:FIG|TAB)-\d{3,}", asset), "invalid output id")
    table = asset.startswith("TAB")
    spec = data["tables" if table else "figures"][asset]
    panels = figures.plan(spec, table)
    need_data = table or any(p["kind"] != "schematic" for p in panels)
    if "inputs" in spec:
        items = spec["inputs"]
        require(not table and spec.get("craft")==2 and "input" not in spec and isinstance(items,dict)
                and items and all(re.fullmatch("[a-z0-9_-]{1,32}", k) for k in items)
                and set(items)=={p.get("source") for p in panels if p["kind"]!="schematic"},
                "each data panel needs one registered source")
    else:
        require(("input" in spec)==need_data and not any("source" in p for p in panels),
                "data charts need a registered source")
    if spec.get("craft")==2:
        require(not table)
        from .composition import dimensions
        dimensions(spec)
    for _,part in bindings(spec):
        inp = part["input"]
        require({"project", "source", "file"} <= set(inp) <=
                {"project", "source", "file", "sha256", "commit", "sheet"}, "invalid input descriptor")
    return spec


def _exts(asset, spec):
    if asset.startswith("TAB"):
        return ("md",)
    keys=["svg","pdf","png","tiff"]
    if spec.get("craft")==2:
        keys.extend("panel-"+p["id"]+".svg" for p in spec["panels"])
        if spec.get("style",{}).get("colours"):
            keys.append("legend.svg")
    return tuple(keys)


def paths(workspace, asset, spec):
    stem = f"outputs/rendered/{asset}-{digest(spec)[:16]}"
    return {ext: local_path(workspace, stem+"."+ext) for ext in (*_exts(asset, spec), "receipt.json")}


def _science(project, asset, spec, version):
    # Layout does not change a scientific decision; transformations, units and captions do.
    semantic = {k: v for k, v in spec.items() if k != "style"}
    return digest([project, asset, semantic, version, figure_design.engine(spec)])


def _source(manager, project, spec, frozen=False):
    if "inputs" in spec:
        parts = {key:_source(manager,project,sub,frozen) for key,sub in bindings(spec)}
        access = "shareable" if all(v[2]=="shareable" for v in parts.values()) else "private"
        return {k:v[0] for k,v in parts.items()}, {k:v[1] for k,v in parts.items()}, access
    if "input" not in spec:
        require(not frozen, "schematics cannot prove results")
        return None, None, "shareable"
    from research_projects import Projects
    inp = spec["input"]
    item = inspect_file(Projects(manager.root), inp["project"], inp["source"], inp["file"],
                        project, kind="data")
    policy = item.policy
    require(policy.get("plot") is True, "local visualization not granted")
    for name in ("sha256", "commit"):
        if frozen or name in inp:
            require(name in inp and inp[name] == item.meta[name], "pin current input and revision")
    return item, dataset(item, sheet=inp.get("sheet")), _access(policy, spec)


def _access(policy, spec):
    require(policy.get("plot") is True, "plot grant revoked")
    access = "private"
    if policy.get("display") == "shareable":
        kinds = {p["kind"] for p in spec.get("panels", [])}
        if "rows" in spec:
            require(all(r["field"] in policy.get("summaries", []) for r in spec["rows"]),
                    "table aggregation not granted")
        if kinds - {"schematic", "box", "violin"} or any(
                p.get("whiskers")=="tukey" for p in spec.get("panels",[])):
            require(policy.get("allow_points") is True, "point-level figure exposure not granted")
        if kinds.intersection({"heatmap", "qualification", "violin", "box", "stacked"}):
            require(policy.get("allow_labels") is True, "category disclosure not granted")
        access = "shareable"
    return access


def active_grant(workspace, spec):
    """Local metadata only. Changing or pausing a binding prevents silent reuse."""
    if "inputs" in spec:
        return digest({k:active_grant(workspace,sub) for k,sub in bindings(spec)})
    from research_projects import Projects
    from .research_reader import match
    inp = spec["input"]
    root, policy, _ = scope(Projects(workspace.parents[2]), inp["project"], inp["source"], workspace.name)
    rule = match(policy, inp["file"])
    require(rule["kind"] in {"data", "output"} and _access(rule, spec) == "shareable",
            "figure scope withdrawn")
    return digest([str(root), policy["mode"], rule])


def _legacy_tiff_equivalent(original, regenerated):
    """Only for replay after the saved bytes have already passed their exact SHA-256."""
    from io import BytesIO
    from PIL import Image
    with Image.open(BytesIO(original)) as a, Image.open(BytesIO(regenerated)) as b:
        return (a.format==b.format=="TIFF" and a.mode==b.mode=="RGB" and a.size==b.size
                and a.n_frames==b.n_frames==1 and dict(a.tag_v2)==dict(b.tag_v2)
                and a.tobytes()==b.tobytes())


def receipt(workspace, asset, spec):
    files = paths(workspace, asset, spec)
    proof = json.loads(read_stable(files["receipt.json"], 16384), object_pairs_hook=unique_pairs)
    require(proof["project_id"] == workspace.name and proof["asset"] == asset
            and proof["engine"] == figure_design.engine(spec) and proof["recipe"] == digest(spec)
            and proof["access"] == "shareable" and proof["verified"] is True
            and proof["scientific_id"] == _science(workspace.name, asset, spec, proof["input"])
            and set(proof["files"]) == set(_exts(asset,spec)), "invalid output receipt")
    for ext, expected in proof["files"].items():
        require(digest(read_stable(files[ext], 128*1024*1024)) == expected, "artifact changed")
    if proof["engine"] == "wiki-mpl-1":
        from .figure_matplotlib import check_svg
        for ext, path in files.items():
            if ext.endswith("svg"):
                check_svg(read_stable(path))
        pdf = read_stable(files["pdf"])
        for key, content in figures.raster(pdf, spec).items():
            require(digest(content) == proof["files"][key], "export differs from frozen PDF")
    elif asset.startswith("FIG"):
        svg = read_stable(files["svg"])
        require(not re.search(rb"(?i)href|<!|<script|url\(|<image|<foreignObject", svg),
                "not an internal static SVG")
        derived = figures.export(svg, spec)
        require(set(derived)==set(proof["files"]), "incomplete figure components")
        for key, content in derived.items():
            if digest(content)!=proof["files"][key]:
                require(key=="tiff" and proof["engine"]=="wiki-svg-1" and
                        _legacy_tiff_equivalent(read_stable(files[key],128*1024*1024),content),
                        "export differs from frozen vector source")
    return proof


def _version(item):
    if isinstance(item, dict):
        return {k:_version(v) for k,v in item.items()}
    return None if not item else {key: item.meta[key] for key in ("sha256", "commit", "version")}


def verify_frozen(manager, project, data, asset):
    spec = _spec(data, asset)
    proof = receipt(manager.workspace(project), asset, spec)
    item, rows, access = _source(manager, project, spec, frozen=True)
    require(access == "shareable" and proof["input"] == _version(item), "input or permission changed")
    if proof["engine"] == "wiki-mpl-1":
        rebuilt = figures.render_artifacts(spec, rows)
        require({k: digest(v) for k, v in rebuilt.items()} == proof["files"],
                "output differs from recomputation")
        return
    ext = "svg" if asset.startswith("FIG") else "md"
    raw = figures.draw(spec, rows) if ext == "svg" else figures.table_bytes(rows, spec["rows"])
    require(digest(raw) == proof["files"][ext], "output differs from recomputation")


def _private_targets(manager, project, spec, targets):
    """Only for an explicit, separately registered local export, never the vault."""
    if "inputs" in spec:
        destinations = [_private_targets(manager,project,part,targets) for _,part in bindings(spec)]
        require(all(d==destinations[0] for d in destinations), "private destinations differ")
        return destinations[0]
    from research_projects import Projects, REGISTRY, read_object
    desk = Projects(manager.root)
    src = spec["input"]
    _, policy, _ = scope(desk, src["project"], src["source"], project)
    grant = policy.get("private_export", {})
    require(grant.get("approved") is True and grant.get("non_synced") is True
            and grant.get("manuscript") == project, "private export not configured; memory only")
    dest = Path(grant["directory"])
    validate_root(dest)
    roots = [manager.root]
    for local in local_path(manager.root, REGISTRY).glob("*.local.json"):
        info = read_object(local_path(manager.root, f"{REGISTRY}/{local.name}"))
        roots.extend(Path(source["path"]) for source in info["sources"].values())
    for local in local_path(manager.root, "07_Writing/Manuscripts").glob("*/local_sources.json"):
        info = read_object(local_path(manager.root, local.relative_to(manager.root).as_posix()))
        roots.extend(Path(p) for p in info.get("external_paths", {}).values() if p)
    require(not any(dest.is_relative_to(root) or root.is_relative_to(dest) for root in roots)
            and not re.search(r"(?i)onedrive|dropbox|google drive|icloud|syncthing", str(dest)),
            "invalid private export destination")
    directory_chain(dest)
    require(not any((d / ".git").exists() for d in (dest, *dest.parents)), "not a private destination")
    return {ext: local_path(dest, path.name) for ext, path in targets.items()}


def _persist(manager, paths_by_type, rendered, token, private):
    """Exclusive creation, receipt last; existing evidence is never overwritten."""
    from agent_lock import AgentLock
    lock = AgentLock(manager.root)
    with lock._guard() if not private else nullcontext():
        if not private:
            allowed = set(lock._owned(token)["allowed_paths"])
            require(all(p.relative_to(manager.root).as_posix() in allowed for p in paths_by_type.values()),
                    "exact output paths not covered by writer")
        for path in paths_by_type.values():
            require(not path.exists(), "output already exists; check receipt or version the spec")
        created = {}
        try:
            for ext, path in paths_by_type.items():
                if not path.parent.exists():
                    directory_chain(path.parent.parent)
                    path.parent.mkdir()
                directory_chain(path.parent)
                with path.open("xb") as file:
                    created[path] = os.fstat(file.fileno())
                    file.write(rendered[ext])
                    file.flush()
                    os.fsync(file.fileno())
                require(digest(read_stable(path, 128*1024*1024)) == digest(rendered[ext]),
                        "incomplete output")
        except Exception:
            # Only remove still-identical exclusive creations from this failed call.
            for path, origin in reversed(created.items()):
                try:
                    directory_chain(path.parent)
                    info = path.lstat()
                    if info.st_nlink == 1 and os.path.samestat(origin, info):
                        path.unlink()
                except (OSError, WorkspaceError):
                    pass
            raise


def run_output(manager, project, asset, action, *, save=False, private=False, token=""):
    workspace = manager.workspace(project)
    spec = _spec(manifest(workspace), asset)
    files = paths(workspace, asset, spec)
    plan = {"asset": asset, "recipe": digest(spec), "project_id": project,
            "question": spec["question"], "caption": spec["caption"], "limitations": spec["limitations"]}
    if action=="design":
        return figure_design.design(spec)
    if action=="audit":
        from .figure_audit import audit
        receipt(workspace, asset, spec)
        return audit(spec, read_stable(files["pdf"],128*1024*1024))
    if action == "plan":
        return {**plan, "prospective_shareable_paths":
                [p.relative_to(manager.root).as_posix() for p in files.values()], "external_read": False}
    if action == "check":
        proof = receipt(workspace, asset, spec)
        return {**plan, "status": "PASS", "verified": proof["verified"], "external_read": False}
    require(action == "render" and not (save and private))
    item, rows, access = _source(manager, project, spec)
    require(not save or access == "shareable", "restricted figures stay out of the vault")
    require(not private or access == "private", "expected a private render")
    if asset.startswith("FIG"):
        rendered = figures.render_artifacts(spec, rows)
    else:
        rendered = {"md": figures.table_bytes(rows, spec["rows"])}
    version = _version(item)
    require(set(rendered)==set(_exts(asset,spec)), "missing output components")
    proof = {"project_id": project, "asset": asset, "engine": figure_design.engine(spec),
             "recipe": digest(spec), "verified": True, "access": access, "input": version,
             "scientific_id": _science(project, asset, spec, version),
             "files": {ext: digest(content) for ext, content in rendered.items()}}
    if proof["engine"] == "wiki-mpl-1":
        from .figure_matplotlib import runtime
        proof["runtime"] = runtime()
    if save or private:
        require(_spec(manifest(workspace), asset) == spec, "output specification changed")
        again, _, current = _source(manager, project, spec)
        require(_version(again) == version and current == access, "input or permission changed")
        rendered["receipt.json"] = json.dumps(proof, sort_keys=True, indent=2).encode()
        if private:
            files = _private_targets(manager, project, spec, files)
        _persist(manager, files, rendered, token, private)
    return {"asset": asset, "status": "PASS", "access": access, "verified": True,
            "scientific_acceptance": False, "storage": "private" if private else "vault" if save else "memory",
            "formats": list(_exts(asset,spec)), "input": version}
