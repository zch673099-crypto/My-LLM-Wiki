#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic workspace tooling for evidence-grounded manuscript drafting."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from agent_lock import LockError
from wiki_core.project_sources import RepoSpec, blob, git_run, head, validate_repo
from datetime import datetime, timezone
from pathlib import Path

from wiki_core.routes import LiteratureRoutes, WorkspaceError
from wiki_core.reading import record_for
from wiki_core.io import sources, unique_pairs
from wiki_core import result_scope as scope
from wiki_core.result_scope import CLAIM as CLAIM_MARKER_RE

from wiki_core.io import (atomic_write, frontmatter as parse_frontmatter, local_path,
                          replace_local, sha256_file, write_json, write_text)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKSPACES_REL = Path("07_Writing/Manuscripts")
SCHEMA_VERSION = 1
PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
CLAIM_ID_RE = re.compile(r"^CLM-\d{3,}$")
VERSION_NAME_RE = re.compile(r"^V\d{3}_[a-z0-9][a-z0-9_-]{0,63}$")
PLACEHOLDER_RE = scope.PLACEHOLDER
WINDOWS_PATH_RE = re.compile(r"(?i)(?<![A-Za-z0-9_])[A-Z]:[\\/]")
POSIX_DRIVE_RE = re.compile(r"(?<![A-Za-z0-9_])(?!(?<=[α-ωΑ-Ω])/[A-Za-z]/[A-Za-z](?![A-Za-z0-9_/]))/[a-zA-Z]/")
METRIC_RE = STRONG_RESULT_RE = scope.RISK
VALID_CLAIM_STATUS = {
    "ready", "needs_source", "needs_locator", "needs_revalidation",
    "conflicting", "project_context_only", "blocked_result",
}
VALID_CLAIM_ATTRIBUTE = {
    "paper_evidence", "wiki_synthesis", "project_context",
    "user_hypothesis", "writing_material", "research_result",
}
NON_EVIDENTIARY_ATTRIBUTES = {"project_context", "user_hypothesis", "writing_material"}


MATERIAL_SOURCES = ()  # Personal material is never discovered automatically.


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_project_id(value: str) -> str:
    if not PROJECT_ID_RE.fullmatch(value):
        raise WorkspaceError(
            "project_id must use lowercase letters, digits, and hyphens only", 2
        )
    return value


def parse_claim_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    rows: list[dict[str, str]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not re.match(r"^\|\s*CLM-\d{3,}\s*\|", line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 6:
            raise WorkspaceError(f"invalid claim_map row at line {line_no}")
        rows.append(
            dict(zip(
                ("claim_id", "claim", "evidence_ref", "attribute", "status", "section"),
                cells,
            ))
        )
    return rows


def render_claim_rows(path: Path, rows: list[dict[str, str]], prefix: str | None = None) -> None:
    if prefix is None:
        original = path.read_text(encoding="utf-8") if path.exists() else ""
        table_start = original.find("| Claim ID |")
        prefix = original[:table_start] if table_start >= 0 else "# Claim Map\n\n"
    lines = [
        prefix.rstrip(), "", "| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {claim_id} | {claim} | {evidence_ref} | {attribute} | {status} | {section} |".format(**row)
        )
    write_text(path, "\n".join(lines).rstrip() + "\n")


class ManuscriptWorkspace(LiteratureRoutes):
    def __init__(
        self,
        root: Path = PROJECT_ROOT,
        external_repos: dict[str, RepoSpec] | None = None,
    ):
        self.root = root.resolve()
        self.workspaces = self.root / WORKSPACES_REL
        self.external_repos = external_repos or {}  # explicit dependency injection; no discovery

    def workspace(self, project_id: str) -> Path:
        return local_path(self.root, f"{WORKSPACES_REL.as_posix()}/{validate_project_id(project_id)}")

    def _template(self, name: str, fallback: str) -> str:
        path = self.root / "00_System" / "Templates" / "manuscript_workbench" / name
        return path.read_text(encoding="utf-8") if path.exists() else fallback

    def _capture_repo(self, spec: RepoSpec) -> dict:
        if not spec.available:
            return {
                "name": spec.name, "status": "unavailable", "role": spec.role,
                "commit": None, "branch": None, "dirty": False,
                "dirty_count": 0, "dirty_status": [], "dirty_status_sha256": None,
                "committed_files": [],
            }
        if spec.name not in self.external_repos or not spec.path.is_dir():
            raise WorkspaceError(f"registered external repository unavailable: {spec.name}")
        validate_repo(spec.path)
        pinned = head(spec.path)
        branch = git_run(spec.path, "branch", "--show-current").stdout.strip()
        dirty_lines = [line for line in git_run(spec.path, "status", "--short").stdout.splitlines() if line]
        committed: list[str] = []
        missing: list[str] = []
        for relpath in spec.committed_files:
            if blob(spec.path, pinned, relpath):
                committed.append(relpath)
            else:
                missing.append(relpath)
        if missing:
            raise WorkspaceError(
                f"required committed source missing in {spec.name}@{pinned}: {', '.join(missing)}"
            )
        dirty_bytes = ("\n".join(dirty_lines) + ("\n" if dirty_lines else "")).encode("utf-8")
        return {
            "name": spec.name,
            "status": "commit_pinned",
            "role": spec.role,
            "branch": branch,
            "commit": pinned,
            "dirty": bool(dirty_lines),
            "dirty_count": len(dirty_lines),
            "dirty_status": dirty_lines,
            "dirty_status_sha256": sha256_bytes(dirty_bytes),
            "committed_files": committed,
        }

    def _render_sources(self, bindings: dict[str, dict]) -> str:
        lines = [
            "# Sources", "",
            "> 外部项目仅从固定 commit 的 committed tree 读取。以下未提交改动未被读取，也未纳入稿件证据。",
            "",
        ]
        for name in sorted(bindings):
            item = bindings[name]
            lines.extend([f"## {name}", "", f"- 状态：`{item['status']}`", f"- 角色：{item['role']}"])
            if item["status"] == "unavailable":
                lines.extend(["- 处理：不创建、不扫描替代位置。", ""])
                continue
            if item["status"] == "deferred_by_user":
                lines.extend([
                    "- 本轮处理：用户暂缓；不读取、不刷新、不用于支持当前 Claim。",
                    f"- 暂缓原因：{item.get('deferred_reason') or '未记录'}",
                    f"- 暂缓时间：`{item.get('deferred_at') or 'unknown'}`",
                    "- 历史绑定：保留以下固定 commit 与 dirty 摘要，供未来显式恢复和复核。",
                ])
            lines.extend([
                f"- 固定 commit：`{item['commit']}`",
                f"- 分支：`{item['branch'] or '(detached)'}`",
                f"- 工作区状态：`{'dirty' if item['dirty'] else 'clean'}`",
                f"- 未提交路径数：{item['dirty_count']}",
                f"- dirty 摘要 SHA256：`{item['dirty_status_sha256']}`",
                "- 允许读取的 committed 文件：",
            ])
            lines.extend(f"  - `{entry}`" for entry in item["committed_files"])
            if item["dirty_status"]:
                lines.extend(["", "<details>", "<summary>未纳入证据的 git status --short 摘要</summary>", "", "```text"])
                lines.extend(item["dirty_status"])
                lines.extend(["```", "", "</details>"])
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _claim_references_project(row: dict[str, str], source_name: str) -> bool:
        prefix = f"project:{source_name}@"
        return any(
            ref.strip().startswith(prefix)
            for ref in row.get("evidence_ref", "").split(";")
        )

    def defer_source(
        self,
        project_id: str,
        source_name: str,
        reason: str,
        confirm_user: bool = False,
    ) -> dict:
        if not confirm_user:
            raise WorkspaceError("source deferral requires explicit --confirm-user", 3)
        reason = reason.strip()
        if not reason:
            raise WorkspaceError("source deferral requires a non-empty reason")
        workspace = self.workspace(project_id)
        state = self.load_state(project_id)
        bindings = state.get("source_bindings", {})
        binding = bindings.get(source_name)
        if binding is None:
            raise WorkspaceError(f"source binding not found: {source_name}")
        if binding.get("status") == "unavailable":
            raise WorkspaceError(f"unavailable source cannot be deferred: {source_name}")
        if binding.get("status") == "deferred_by_user":
            return {
                "source": source_name,
                "status": "deferred_by_user",
                "affected_claims": [],
                "changed": False,
            }
        if binding.get("status") != "commit_pinned":
            raise WorkspaceError(
                f"source is not eligible for deferral: {source_name}:{binding.get('status')}"
            )

        now = utc_now()
        binding["status"] = "deferred_by_user"
        binding["deferred_at"] = now
        binding["deferred_reason"] = reason
        rows = parse_claim_rows(workspace / "claim_map.md")
        affected_claims: list[str] = []
        for row in rows:
            if not self._claim_references_project(row, source_name):
                continue
            row["status"] = "needs_revalidation"
            affected_claims.append(row["claim_id"])

        state["source_bindings"] = bindings
        state["updated_at"] = now
        write_json(workspace / "workspace.json", state)
        write_text(workspace / "sources.md", self._render_sources(bindings))
        render_claim_rows(workspace / "claim_map.md", rows)
        return {
            "source": source_name,
            "status": "deferred_by_user",
            "affected_claims": affected_claims,
            "changed": True,
        }

    def resume_source(
        self,
        project_id: str,
        source_name: str,
        confirm_user: bool = False,
    ) -> dict:
        if not confirm_user:
            raise WorkspaceError("source resume requires explicit --confirm-user", 3)
        workspace = self.workspace(project_id)
        state = self.load_state(project_id)
        bindings = state.get("source_bindings", {})
        binding = bindings.get(source_name)
        if binding is None:
            raise WorkspaceError(f"source binding not found: {source_name}")
        if binding.get("status") != "deferred_by_user":
            raise WorkspaceError(f"source is not deferred: {source_name}")
        binding["status"] = "commit_pinned"
        binding["resumed_at"] = utc_now()
        binding.pop("deferred_at", None)
        binding.pop("deferred_reason", None)
        state["source_bindings"] = bindings
        state["updated_at"] = utc_now()
        write_json(workspace / "workspace.json", state)
        write_text(workspace / "sources.md", self._render_sources(bindings))
        return {
            "source": source_name,
            "status": "commit_pinned",
            "claims_require_review": [
                row["claim_id"]
                for row in parse_claim_rows(workspace / "claim_map.md")
                if self._claim_references_project(row, source_name)
            ],
        }

    def init(
        self,
        project_id: str,
        title: str,
        profile: str = "generic",
        source_names: list[str] | None = None,
    ) -> dict:
        workspace = self.workspace(project_id)
        if workspace.exists():
            raise WorkspaceError(f"workspace already exists: {workspace.relative_to(self.root)}", 1)
        source_names = source_names or []
        if len(source_names) != len(set(source_names)):
            raise WorkspaceError("duplicate external source name")
        unknown = sorted(set(source_names) - set(self.external_repos))
        if unknown:
            raise WorkspaceError(f"external source is not allowlisted: {', '.join(unknown)}")

        staging = workspace.with_name(f".{workspace.name}.init-{os.getpid()}")
        if staging.exists():
            raise WorkspaceError(f"staging path already exists: {staging}")
        staging.mkdir(parents=True)
        try:
            bindings = {
                name: self._capture_repo(self.external_repos[name]) for name in source_names
            }
            now = utc_now()
            state = {
                "schema_version": SCHEMA_VERSION,
                "project_id": project_id,
                "title": title,
                "status": "planning",
                "draft_language": "zh-CN",
                "genre": "journal_neutral_research_article",
                "results_authorized": False,
                "current_version": 0,
                "confirmed_sections": [],
                "source_bindings": bindings,
                "created_at": now,
                "updated_at": now,
            }
            write_json(staging / "workspace.json", state)
            local = {
                "schema_version": 1,
                "project_id": project_id,
                "external_paths": {
                    name: str(self.external_repos[name].path) for name in source_names
                },
            }
            write_json(staging / "local_sources.json", local)

            project_template = self._template(
                "project.md",
                "# {{title}}\n\n## 写作定位\n\n## 研究边界\n\n## 只读素材来源\n{{materials}}\n",
            )
            materials = "\n".join(f"- `[[{path[:-3]}]]`" for path in MATERIAL_SOURCES if profile != "generic" and (self.root / path).exists()) or "- 暂无"
            write_text(
                staging / "project.md",
                project_template.replace("{{title}}", title).replace("{{project_id}}", project_id).replace("{{materials}}", materials),
            )
            write_text(staging / "sources.md", self._render_sources(bindings))
            write_text(
                staging / "claim_map.md",
                self._template(
                    "claim_map.md",
                    "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n|---|---|---|---|---|---|\n",
                ),
            )
            write_text(staging / "outline.md", self._outline(profile))
            write_text(
                staging / "decisions.md",
                self._template("decisions.md", "# Decisions\n\n> 仅记录大纲、章节和关键句的用户决定。\n"),
            )
            write_text(staging / "TODO.md", "# TODO\n\n## 证据缺口\n\n## 用户确认\n")
            write_text(staging / "revision_log.md", f"# Revision Log\n\n- {now}: workspace initialized; outline status is proposed.\n")
            (staging / "draft").mkdir()
            (staging / "reviews").mkdir()
            (staging / "versions").mkdir()
            (staging / "literature" / "candidates").mkdir(parents=True)
            (staging / "literature" / "routes").mkdir()
            write_text(staging / "reviews" / "current_review.md", self._template("review.md", "# Current Review\n\n## Must Fix\n\n## Can Keep\n\n## Needs User Decision\n\n## Blocked by Evidence\n"))
            for filename, content in self._draft_files(profile).items():
                write_text(staging / "draft" / filename, content)
            workspace.parent.mkdir(parents=True, exist_ok=True)
            replace_local(staging, workspace)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return state

    def _outline(self, profile: str) -> str:
        if profile != "research-article":
            return "# Outline\n\nstatus: proposed\n\n## O01 Introduction\n\n- 本章作用：待协商\n"
        return self._template("research_outline.md",
                              (PROJECT_ROOT / "00_System/Templates/manuscript_workbench/research_outline.md")
                              .read_text(encoding="utf-8"))

    def _draft_files(self, profile: str) -> dict[str, str]:
        files = {}
        for n, title in re.findall(r"(?m)^## O(\d+) (.+)$", self._outline(profile)):
            slug = re.sub(r"\W+", "_", title.lower()).strip("_")
            marker = ("result_required" if "results" in slug else
                      "interpretation_pending" if scope.ROLE.search(slug) else "experiment_pending")
            name = f"{n}_{slug}.md"
            files[name] = f"# {title.removesuffix(' Placeholder')}\n\n<!-- placeholder: {marker} -->\n"
        return files

    def load_state(self, project_id: str) -> dict:
        path = local_path(self.workspace(project_id), "workspace.json")
        if not path.is_file():
            raise WorkspaceError(f"workspace not found: {project_id}")
        try:
            state = json.loads(scope.read_stable(path), object_pairs_hook=unique_pairs)
            if state.get("project_id") != project_id or state.get("schema_version") != 1:
                raise WorkspaceError("manuscript identity mismatch")
            return state
        except json.JSONDecodeError as exc:
            raise WorkspaceError(f"invalid workspace.json: {exc}") from exc

    def brief_status(self, project_id: str) -> dict:
        """Navigation only. Do not traverse drafts, source bindings or the dialogue archive."""
        from wiki_core.confirmed_copy import outline_titles, selected

        state = self.load_state(project_id)
        ws = self.workspace(project_id)
        decisions = self._decision_blocks(local_path(ws, "decisions.md"))
        outline = local_path(ws, "outline.md").read_text(encoding="utf-8-sig")
        review, hard = self._open_decisions(decisions)
        return {
            "project_id": project_id, "status": state["status"],
            "version": state["current_version"], "view": "navigation_only",
            "outline": outline_titles(outline, {}, {}),
            "reading_map_unverified": list(selected(decisions)),
            "pending_hard": hard, "open_final_review": list(review),
        }

    @staticmethod
    def _open_decisions(decisions):
        review, hard = {}, []
        for key, item in decisions.items():
            if item.get("level") == "final_review" or key.startswith("F"):
                if item.get("status") not in {"accepted", "cancelled"} or not item.get("decision"):
                    review[key] = {field: item.get(field, "") for field in
                                   ("location", "trigger", "question", "interim", "criteria")}
            if item.get("severity") == "hard" and item.get("status") == "pending":
                hard.append(key)
        return review, hard

    def _check_reference(self, ref, cid, registry, errors, warnings):
        name = ref.partition("#")[0]
        if ref.startswith("src_"):
            try:
                record = record_for(self.root, name)
                source = registry[name]
                original = local_path(self.root, record["converted_file"], "03_Raw_Sources/Converted/Papers")
                fm = parse_frontmatter(original, required=True)
                if (record.get("source_id") != name or record.get("record_schema_version") != 1
                        or source["source_id"] != name or source["converted_file"] != record["converted_file"]
                        or source.get("source_role") != "primary_evidence"
                        or fm.get("source_role") != "primary_evidence" or fm.get("source_id", name) != name
                        or record.get("translation_file") == record["converted_file"]):
                    errors.append(f"not_original_evidence:{cid}:{name}")
                if (source.get("evidence_weight") not in {"high", "medium", "low"}
                        or record.get("workflow_mode") == "retain_only"
                        or record.get("registry_status") != "linked" or record.get("registry_ref") != name):
                    errors.append(f"unverified_evidence:{cid}:{name}")
                if record.get("conversion_quality") not in {"A", "B"}:
                    warnings.append(f"review_conversion_quality:{cid}:{name}")
            except (ValueError, KeyError, OSError, TypeError):
                errors.append(f"unknown_literature_source:{cid}:{name}")
        elif ref.startswith("wiki:"):
            path = name[5:]
            try:
                target = local_path(self.root, path)
                if (path.split("/")[0] not in {"references", "methods", "concepts", "synthesis"}
                        or target.suffix != ".md" or not target.is_file()
                        or parse_frontmatter(target).get("evidence_role") in {"none", "reading_aid"}):
                    raise ValueError("inadmissible wiki reference")
            except (ValueError, OSError):
                errors.append(f"unknown_wiki_source:{cid}:{path}")
        elif ref.startswith("project:"):
            errors.append(f"project_context_cannot_prove_claim:{cid}")

    def check(self, project_id: str) -> dict:
        workspace = self.workspace(project_id)
        try:
            inventory = list(scope.workspace_files(workspace))
        except (WorkspaceError, OSError, ValueError):
            return {"project_id": project_id, "status": "FAIL",
                    "errors": ["unsafe_workspace_path"], "warnings": []}
        state = self.load_state(project_id)
        errors: list[str] = []
        warnings: list[str] = []
        claims = parse_claim_rows(workspace / "claim_map.md")
        claim_by_id: dict[str, dict[str, str]] = {}
        grants, stale = scope.authorized(workspace, {row["claim_id"]: row for row in claims})
        errors.extend(f"stale_result_scope:{rid}" for rid in stale)
        registry = sources(local_path(self.root, "_meta/source_registry.yml"))
        for claim in claims:
            cid = claim["claim_id"]
            if not CLAIM_ID_RE.fullmatch(cid):
                errors.append(f"invalid_claim_id:{cid}")
            if cid in claim_by_id:
                errors.append(f"duplicate_claim_id:{cid}")
            claim_by_id[cid] = claim
            if claim["status"] not in VALID_CLAIM_STATUS:
                errors.append(f"invalid_claim_status:{cid}:{claim['status']}")
            if claim["attribute"] not in VALID_CLAIM_ATTRIBUTE:
                errors.append(f"invalid_claim_attribute:{cid}:{claim['attribute']}")
            if claim["status"] == "ready" and not self._valid_evidence_ref(claim["evidence_ref"]):
                errors.append(f"ready_claim_missing_locator:{cid}")
            if claim["status"] == "ready" and claim["attribute"] in NON_EVIDENTIARY_ATTRIBUTES:
                errors.append(f"non_evidentiary_claim_marked_ready:{cid}")
            if claim["status"] == "ready":
                uses_result = any(ref.strip().startswith(("result:", "figure:", "table:"))
                                  for ref in claim["evidence_ref"].split(";"))
                if claim["attribute"] == "research_result" or uses_result:
                    if not any(g["claim_id"] == cid for g in grants.values()):
                        errors.append(f"unapproved_research_result:{cid}")
                for ref in [item.strip() for item in claim["evidence_ref"].split(";")]:
                    self._check_reference(ref, cid, registry, errors, warnings)

        decisions = self._decision_blocks(workspace / "decisions.md")
        final_review, hard = self._open_decisions(decisions)
        errors.extend(f"pending_hard_decision:{key}" for key in hard)

        used_claims: set[str] = set()
        outline = local_path(workspace, "outline.md").read_text(encoding="utf-8")
        protected = {num for num, title in re.findall(r"(?m)^## O(\d+)\s+([^\n]+)", outline)
                     if scope.ROLE.search(title)}
        try:
            for path in scope.draft_paths(workspace):
                rel = path.relative_to(workspace).as_posix()
                text = path.read_text(encoding="utf-8")
                used_claims.update(CLAIM_MARKER_RE.findall(text))
                errors.extend(scope.gate(rel, text, claim_by_id, grants, path.name.split("_")[0] in protected))
        except (WorkspaceError, OSError, ValueError):
            errors.append("unsafe_or_unchecked_draft")
        for claim_id in sorted(used_claims - set(claim_by_id)):
            errors.append(f"unknown_claim_marker:{claim_id}")

        for path in inventory:
            if "versions" in path.relative_to(workspace).parts or path.name == "local_sources.json":
                continue
            if path.suffix.lower() not in {".md", ".json", ".yml", ".yaml"}:
                continue
            text = path.read_text(encoding="utf-8")
            if WINDOWS_PATH_RE.search(text) or POSIX_DRIVE_RE.search(text):
                errors.append(f"local_path_leak:{path.relative_to(workspace).as_posix()}")

        # Paths in local_sources.json are legacy metadata, never authorization.
        binding_file = local_path(workspace, "local_sources.json")
        if state.get("source_bindings") and not binding_file.is_file():
            warnings.append("local_sources_missing:offline")
        elif binding_file.is_file():
            local = json.loads(binding_file.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)
            for name, binding in state.get("source_bindings", {}).items():
                if binding.get("status") != "commit_pinned":
                    continue
                raw_path = local.get("external_paths", {}).get(name)
                if not raw_path:
                    errors.append(f"external_path_missing:{name}")
                    continue
                # Only explicitly injected clients can request legacy live checks.
                if self.external_repos:
                    spec = self.external_repos.get(name)
                    if spec is None or Path(raw_path) != spec.path:
                        errors.append(f"external_path_not_allowlisted:{name}")
                    elif head(validate_repo(spec.path)) != binding.get("commit"):
                        errors.append(f"source_head_drift:{name}:{binding.get('commit')}")

        for row in claims:
            if row.get("status") == "needs_revalidation":
                continue
            for name, binding in state.get("source_bindings", {}).items():
                if binding.get("status") != "deferred_by_user":
                    continue
                if self._claim_references_project(row, name):
                    errors.append(f"deferred_source_claim_active:{row['claim_id']}:{name}")

        version_count = len([p for p in (workspace / "versions").glob("V*") if p.is_dir()])
        version_bytes = sum(p.stat().st_size for p in inventory if p.is_relative_to(workspace / "versions"))
        for version_path in sorted(path for path in (workspace / "versions").glob("V*") if path.is_dir()):
            manifest_path = version_path / "manifest.json"
            if not manifest_path.is_file():
                errors.append(f"version_manifest_missing:{version_path.name}")
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                errors.append(f"version_manifest_invalid:{version_path.name}")
                continue
            expected_files = manifest.get("files")
            if not isinstance(expected_files, dict):
                errors.append(f"version_manifest_files_invalid:{version_path.name}")
                continue
            actual_files = {
                path.relative_to(version_path).as_posix(): path
                for path in inventory if path.is_relative_to(version_path) and path != manifest_path
            }
            for relpath in sorted(set(expected_files) - set(actual_files)):
                errors.append(f"version_file_missing:{version_path.name}:{relpath}")
            for relpath in sorted(set(actual_files) - set(expected_files)):
                errors.append(f"version_file_unexpected:{version_path.name}:{relpath}")
            for relpath in sorted(set(expected_files) & set(actual_files)):
                if sha256_file(actual_files[relpath]) != expected_files[relpath]:
                    errors.append(f"version_file_tampered:{version_path.name}:{relpath}")
        if version_count > 20:
            warnings.append(f"version_count_high:{version_count}")
        if version_bytes > 50 * 1024 * 1024:
            warnings.append(f"version_size_high:{version_bytes}")
        routes_dir = workspace / "literature" / "routes"
        if routes_dir.is_dir() and any(routes_dir.glob("*.md")):
            route_report = self.reading_check(project_id)
            errors.extend(f"literature_route:{item}" for item in route_report["errors"])
            warnings.extend(f"literature_route:{item}" for item in route_report["warnings"])
        return {
            "project_id": project_id,
            "status": "PASS" if not errors else "FAIL",
            "errors": sorted(set(errors)),
            "warnings": sorted(set(warnings)),
            "final_review": final_review,
            "claim_count": len(claims),
            "approved_results": sorted(grants),
            "stale_results": sorted(stale),
            "used_claim_count": len(used_claims),
            "external_check": "injected" if self.external_repos else "local_bindings_only",
            "version_count": version_count,
            "version_bytes": version_bytes,
        }

    @staticmethod
    def _valid_evidence_ref(value: str) -> bool:
        refs = [item.strip() for item in value.split(";") if item.strip()]
        if not refs:
            return False
        patterns = (
            re.compile(r"result:RES-\d{3,}#[\w.-]+"),
            scope.ARTIFACT,
            re.compile(r"^src_[A-Za-z0-9_]+#(?:(?:§|Table |Figure |Appendix ).+|L[1-9]\d*(?:-L[1-9]\d*)?)"),
            re.compile(r"^wiki:[^#]+#.+"),
            re.compile(r"^project:[A-Za-z0-9_-]+@[0-9a-f]{40}:[^#]+#.+"),
        )
        return all(any(pattern.fullmatch(ref) for pattern in patterns) for ref in refs)

    @staticmethod
    def _decision_blocks(path: Path) -> dict[str, dict[str, str]]:
        if not path.exists():
            return {}
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"(?s)<!--.*?-->", "", text)
        matches = list(re.finditer(r"(?m)^##\s+([A-Z]\d{3,})\s*$", text))
        blocks: dict[str, dict[str, str]] = {}
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            body = text[match.end():end]
            fields = {
                key.lower(): value.strip()
                for key, value in re.findall(r"(?m)^-[ \t]+([A-Za-z_]+):[ \t]*(.*)$", body)
            }
            if match[1].startswith("F") and match[1] in blocks:
                raise WorkspaceError(f"duplicate final review decision: {match[1]}")
            blocks[match.group(1)] = fields
        return blocks

    def _result_gate(self, path: Path, text: str, claims: dict[str, dict[str, str]]) -> list[str]:
        return scope.gate(f"draft/{path.name}", text, claims, {})

    def snapshot(self, project_id: str, label: str, confirm_user: bool = False) -> dict:
        if not confirm_user:
            raise WorkspaceError("snapshot requires explicit --confirm-user", 3)
        workspace = self.workspace(project_id)
        frozen = scope.snapshot_content(workspace)
        metadata = (self.load_state(project_id), scope.manifest(workspace))
        report = self.check(project_id)
        blocking_errors = list(report["errors"])
        if label == "outline_confirmed":
            decisions = self._decision_blocks(self.workspace(project_id) / "decisions.md")
            non_outline_pending = {
                decision_id
                for decision_id, decision in decisions.items()
                if decision.get("level") in {"chapter", "sentence"}
            }
            blocking_errors = [
                error
                for error in blocking_errors
                if not (
                    error.startswith("pending_hard_decision:")
                    and error.split(":", 1)[1] in non_outline_pending
                )
            ]
        if blocking_errors:
            raise WorkspaceError("workspace check failed: " + ", ".join(blocking_errors), 3)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", label):
            raise WorkspaceError("snapshot label must be lowercase ASCII with hyphens/underscores")
        workspace = self.workspace(project_id)
        state = self.load_state(project_id)
        version = int(state.get("current_version", 0)) + 1
        version_name = f"V{version:03d}_{label}"
        destination = local_path(workspace, f"versions/{version_name}")
        if destination.exists():
            raise WorkspaceError(f"snapshot already exists: {version_name}", 1)
        staging = destination.with_name(f".{version_name}.staging-{os.getpid()}")
        staging.mkdir(parents=True)
        try:
            if (frozen != scope.snapshot_content(workspace)
                    or metadata != (self.load_state(project_id), scope.manifest(workspace))):
                raise WorkspaceError("snapshot inputs changed", 3)
            for name, data in frozen.items():
                atomic_write(local_path(staging, name), data)
            files = {
                path.relative_to(staging).as_posix(): sha256_file(path)
                for path in sorted(staging.rglob("*")) if path.is_file()
            }
            manifest = {
                "schema_version": 1,
                "project_id": project_id,
                "version": version_name,
                "created_at": utc_now(),
                "source_bindings": state.get("source_bindings", {}),
                "files": files,
                "result_scopes": report["approved_results"],
                "output_registry_sha256": scope.digest(metadata[1]),
            }
            write_json(staging / "manifest.json", manifest)
            replace_local(staging, destination)
            state["current_version"] = version
            if label == "outline_confirmed":
                state["status"] = "outline_confirmed"
            state["updated_at"] = utc_now()
            write_json(workspace / "workspace.json", state)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return {"version": version_name, "path": destination.relative_to(self.root).as_posix()}

    def compare(self, project_id: str, first: str, second: str) -> dict:
        base = self.workspace(project_id) / "versions"
        manifests = []
        for name in (first, second):
            if not VERSION_NAME_RE.fullmatch(name):
                raise WorkspaceError(f"invalid snapshot version name: {name}")
            path = local_path(self.workspace(project_id), f"versions/{name}/manifest.json")
            if not path.is_file():
                raise WorkspaceError(f"snapshot manifest missing: {name}")
            manifests.append(json.loads(scope.read_stable(path), object_pairs_hook=unique_pairs))
        left, right = (item["files"] for item in manifests)
        return {
            "added": sorted(set(right) - set(left)),
            "removed": sorted(set(left) - set(right)),
            "changed": sorted(path for path in set(left) & set(right) if left[path] != right[path]),
        }

    def refresh_sources(self, project_id: str, confirm_user: bool = False) -> dict:
        if not confirm_user:
            raise WorkspaceError("source refresh requires explicit --confirm-user", 3)
        workspace = self.workspace(project_id)
        state = self.load_state(project_id)
        if not self.external_repos and any(b.get("status") == "commit_pinned"
                                            for b in state.get("source_bindings", {}).values()):
            raise WorkspaceError("batch refresh disabled: use research_projects.py preview-refresh with one named source", 3)
        local = json.loads((workspace / "local_sources.json").read_text(encoding="utf-8"))
        rows = parse_claim_rows(workspace / "claim_map.md")
        changes: list[dict] = []
        bindings = state.get("source_bindings", {})
        for name, old in list(bindings.items()):
            if old.get("status") != "commit_pinned":
                continue
            spec = self.external_repos.get(name)
            raw_path = local.get("external_paths", {}).get(name)
            if spec is None or not raw_path or Path(raw_path) != spec.path:
                raise WorkspaceError(f"source path is no longer allowlisted: {name}")
            new = self._capture_repo(spec)
            if new["commit"] == old["commit"]:
                bindings[name] = new
                continue
            changed_claims: list[str] = []
            rebound_claims: list[str] = []
            for row in rows:
                updated, changed = self._refresh_claim_ref(row, name, old["commit"], new["commit"], spec.path)
                if updated:
                    rebound_claims.append(row["claim_id"])
                if changed:
                    changed_claims.append(row["claim_id"])
            changes.append({
                "name": name, "old_commit": old["commit"], "new_commit": new["commit"],
                "rebound_claims": rebound_claims, "needs_revalidation": changed_claims,
            })
            bindings[name] = new
        state["source_bindings"] = bindings
        state["updated_at"] = utc_now()
        write_json(workspace / "workspace.json", state)
        write_text(workspace / "sources.md", self._render_sources(bindings))
        render_claim_rows(workspace / "claim_map.md", rows)
        return {"changes": changes}

    def _refresh_claim_ref(
        self, row: dict[str, str], repo_name: str, old_commit: str, new_commit: str, repo: Path
    ) -> tuple[bool, bool]:
        updated = False
        changed = False
        refs = [item.strip() for item in row["evidence_ref"].split(";")]
        prefix = f"project:{repo_name}@{old_commit}:"
        for index, ref in enumerate(refs):
            if not ref.startswith(prefix):
                continue
            path_with_anchor = ref[len(prefix):]
            relpath = path_with_anchor.split("#", 1)[0]
            old_blob = blob(repo, old_commit, relpath)
            new_blob = blob(repo, new_commit, relpath)
            if old_blob and old_blob == new_blob:
                refs[index] = ref.replace(f"@{old_commit}:", f"@{new_commit}:", 1)
                updated = True
            else:
                row["status"] = "needs_revalidation"
                changed = True
        row["evidence_ref"] = "; ".join(refs)
        return updated, changed


def print_result(data: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        for key, value in data.items():
            print(f"{key}: {value}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    from wiki_core.dialogue import add_commands
    add_commands(sub)
    for name in ("search-record", "search-list"):
        item = sub.add_parser(name)
        item.add_argument("--project-id", required=True)
        item.add_argument("--json", action="store_true")
        if name == "search-list":
            item.add_argument("--unrouted", action="store_true")
            item.add_argument("--pending", action="store_true", help="required papers awaiting route assignment or review")
            item.add_argument("--query", default="")
    init = sub.add_parser("init")
    init.add_argument("--project-id", required=True)
    init.add_argument("--title", required=True)
    init.add_argument("--profile", choices=("generic", "research-article"), default="generic")
    init.add_argument("--source", action="append", default=[])
    init.add_argument("--json", action="store_true")
    for command in ("status", "check", "evidence-check", "submission-check", "argument-map", "references", "figure-set-check"):
        item = sub.add_parser(command)
        item.add_argument("--project-id", required=True)
        item.add_argument("--json", action="store_true")
        if command == "status":
            item.add_argument("--brief", action="store_true",
                              help="local outline and decision pointers only; no verification or grants")
        if command in {"submission-check", "evidence-check"}:
            item.add_argument("--verify-inputs", action="store_true")
        if command == "references":
            item.add_argument("--bibtex", action="store_true")
    for command in ("figure-plan", "figure-design", "figure-audit", "figure-check", "figure-render",
                    "table-plan", "table-render", "table-check"):
        item = sub.add_parser(command)
        item.add_argument("--project-id", required=True)
        if command=="figure-design":
            from wiki_core.figure_design import CHOICES
            choice=item.add_mutually_exclusive_group(required=True)
            choice.add_argument("--asset")
            choice.add_argument("--intent", choices=tuple(CHOICES))
            item.add_argument("--question")
            item.add_argument("--paired", action="store_true")
            item.add_argument("--examples", action="store_true", help="include offline gallery matches")
            item.add_argument("--group-n", type=int)
        else:
            item.add_argument("--asset", required=True)
        item.add_argument("--json", action="store_true")
        if command.endswith("-render"):
            modes = item.add_mutually_exclusive_group()
            modes.add_argument("--save", action="store_true")
            modes.add_argument("--save-private", action="store_true")
    for command in ("result-preview", "result-accept", "result-revoke"):
        item = sub.add_parser(command)
        item.add_argument("--project-id", required=True)
        item.add_argument("--result", action="append", required=True)
        item.add_argument("--json", action="store_true")
        if command == "result-preview":
            item.add_argument("--revoke", action="store_true")
        else:
            item.add_argument("--preview-id", required=True)
            item.add_argument("--confirm-user", action="store_true")
    for command in ("confirmed-copy", "revision-annotations"):
        copy = sub.add_parser(command)
        copy.add_argument("--project-id", required=True)
        copy.add_argument("--save", action="store_true")
        copy.add_argument("--json", action="store_true")
    snap = sub.add_parser("snapshot")
    snap.add_argument("--project-id", required=True)
    snap.add_argument("--label", required=True)
    snap.add_argument("--confirm-user", action="store_true")
    snap.add_argument("--json", action="store_true")
    compare = sub.add_parser("compare")
    compare.add_argument("--project-id", required=True)
    compare.add_argument("--from-version", required=True)
    compare.add_argument("--to-version", required=True)
    compare.add_argument("--json", action="store_true")
    refresh = sub.add_parser("refresh-sources")
    refresh.add_argument("--project-id", required=True)
    refresh.add_argument("--confirm-user", action="store_true")
    refresh.add_argument("--json", action="store_true")
    defer = sub.add_parser("defer-source")
    defer.add_argument("--project-id", required=True)
    defer.add_argument("--source", required=True)
    defer.add_argument("--reason", required=True)
    defer.add_argument("--confirm-user", action="store_true")
    defer.add_argument("--json", action="store_true")
    resume = sub.add_parser("resume-source")
    resume.add_argument("--project-id", required=True)
    resume.add_argument("--source", required=True)
    resume.add_argument("--confirm-user", action="store_true")
    resume.add_argument("--json", action="store_true")
    for command in ("reading-status", "reading-next", "reading-check"):
        item = sub.add_parser(command)
        item.add_argument("--project-id", required=True)
        item.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    manager = ManuscriptWorkspace()
    try:
        if args.command == "init":
            state = manager.init(args.project_id, args.title, args.profile, args.source)
            result = {
                "project_id": state["project_id"],
                "status": state["status"],
                "sources": {
                    name: {
                        "status": binding["status"],
                        "commit": binding["commit"],
                        "dirty_count": binding["dirty_count"],
                    }
                    for name, binding in state["source_bindings"].items()
                },
            }
        elif args.command in {"search-list", "search-record"}:
            from wiki_core.literature_search import run
            result = run(manager, args)
        elif args.command.startswith("dialogue-"):
            from wiki_core.dialogue import run
            result = run(manager, args)
        elif args.command == "status":
            result = (manager.brief_status(args.project_id) if args.brief
                      else manager.load_state(args.project_id))
        elif args.command == "check":
            result = manager.check(args.project_id)
        elif args.command in {"evidence-check", "submission-check", "argument-map", "references"}:
            from wiki_core.evidence import report
            result = report(manager, args.project_id, args.command,
                            verify_inputs=getattr(args, "verify_inputs", False))
            if getattr(args, "bibtex", False):
                print(result["bibtex"])
                return 3 if result["missing"] else 0
        elif args.command == "figure-design" and args.intent:
            from wiki_core.figure_design import shortlist
            manager.workspace(args.project_id)
            result=shortlist(args.question,args.intent,args.paired,args.group_n)
            if args.examples:
                from wiki_core.figure_examples import attach
                attach(result)
        elif args.command == "figure-set-check":
            from wiki_core.figure_design import review_set
            result = review_set(scope.manifest(manager.workspace(args.project_id))["figures"])
        elif args.command.startswith(("figure-", "table-")):
            from wiki_core.outputs import run_output
            family, action = args.command.split("-")
            if not args.asset.startswith("FIG-" if family == "figure" else "TAB-"):
                raise WorkspaceError("asset type mismatch")
            result = run_output(manager, args.project_id, args.asset, action,
                                save=getattr(args, "save", False), private=getattr(args, "save_private", False),
                                token=os.getenv("WIKI_WRITER_TOKEN", ""))
            if getattr(args, "examples", False):
                from wiki_core.figure_examples import attach
                attach(result)
        elif args.command == "result-preview":
            result = scope.preview(manager, args.project_id, args.result, revoke=args.revoke)
        elif args.command in {"result-accept", "result-revoke"}:
            result = scope.decide(manager, args.project_id, args.result, revoke=args.command == "result-revoke",
                                  preview_id=args.preview_id, confirm_user=args.confirm_user,
                                  token=os.getenv("WIKI_WRITER_TOKEN", ""))
        elif args.command == "confirmed-copy":
            from wiki_core.confirmed_copy import render
            result = render(manager, args.project_id, args.save, os.getenv("WIKI_WRITER_TOKEN", ""))
        elif args.command == "revision-annotations":
            from wiki_core.revision_annotations import annotate
            result = annotate(manager, args.project_id, args.save, os.getenv("WIKI_WRITER_TOKEN", ""))
        elif args.command == "snapshot":
            result = manager.snapshot(args.project_id, args.label, args.confirm_user)
        elif args.command == "compare":
            result = manager.compare(args.project_id, args.from_version, args.to_version)
        elif args.command == "refresh-sources":
            result = manager.refresh_sources(args.project_id, args.confirm_user)
        elif args.command == "defer-source":
            result = manager.defer_source(
                args.project_id, args.source, args.reason, args.confirm_user
            )
        elif args.command == "resume-source":
            result = manager.resume_source(args.project_id, args.source, args.confirm_user)
        elif args.command == "reading-status":
            result = manager.reading_status(args.project_id)
        elif args.command == "reading-next":
            result = manager.reading_next(args.project_id)
        elif args.command == "reading-check":
            result = manager.reading_check(args.project_id)
        else:
            raise WorkspaceError("unknown manuscript operation")
        print_result(result, args.json)
        if args.command in {"confirmed-copy", "revision-annotations"} and result["status"] != "PASS":
            return 3
        if args.command in {"check", "reading-check", "evidence-check", "submission-check"} and result["status"] != "PASS":
            return 3
        return 0
    except (WorkspaceError, LockError, ValueError, OSError, KeyError, TypeError, ImportError, RuntimeError) as exc:
        message = str(exc) if isinstance(exc, (WorkspaceError, LockError)) else "missing dependency or invalid local input"
        if args.command.startswith(("figure-", "table-", "result-")) and not isinstance(exc, WorkspaceError):
            message = "check local registration, output specification, optional libraries and writer"
        print(f"[ERROR] {message}", file=sys.stderr)
        return getattr(exc, "exit_code", 2)


if __name__ == "__main__":
    sys.exit(main())
