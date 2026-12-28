"""Local-only, immutable Git objects. No working-tree contents, hooks or network."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess

from .io import local_path
from .routes import WorkspaceError


@dataclass(frozen=True)
class RepoSpec:
    name: str
    path: Path
    role: str
    committed_files: tuple[str, ...]
    available: bool = True


COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
SOURCE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}")


def validate_document(value: str) -> str:
    # Only approved, committed, non-sensitive documentation; no wildcards/pathspecs.
    if not isinstance(value, str) or not re.fullmatch(r"[\w -]+(?:/[\w -]+)*\.md", value, re.I):
        raise WorkspaceError("invalid documentation path")
    if re.search(r"(?i)(?:^|[/ _-])(private|secrets?|tokens?|keys?|credentials?|raw|data|runtime|drafts?|holdout|"
                 r"assets?|vectors?|parameters?|targets?|observations?|passwords?)(?:[ /_.-]|$)", value):
        raise WorkspaceError("restricted source path")
    if any(part.strip() != part or PureWindowsPath(part).is_reserved() for part in value.split("/")):
        raise WorkspaceError("ambiguous source path")
    return value


def validate_repo(repo: Path) -> Path:
    if (not repo.is_absolute() or str(repo).startswith(("//", "\\\\")) or ".." in repo.parts
            or repo == Path(repo.anchor) or (os.name == "nt" and repo.parts[1].casefold() == "tmp")):
        raise WorkspaceError("external repository path is not permitted")
    if any(p.casefold().endswith(("_runtime", "_assets"))
           or p.casefold() in {"runtime", "_drafts", "assets", "holdout", ".git"} for p in repo.parts):
        raise WorkspaceError("restricted external root")
    try:
        git = local_path(Path(repo.anchor), repo.relative_to(repo.anchor).as_posix() + "/.git")
        if not git.is_dir():
            raise WorkspaceError("expected a local Git directory, not a linked worktree")
        for name in ("objects", "refs", "HEAD", "config", "objects/info/alternates",
                     "objects/info/http-alternates", "commondir"):
            target = local_path(git, name)
            if name in {"objects/info/alternates", "objects/info/http-alternates", "commondir"} and target.exists():
                raise WorkspaceError("indirect Git object sources are not allowed")
    except (ValueError, OSError) as exc:
        raise WorkspaceError("invalid or redirected Git root") from exc
    return repo


def git_run(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Call only read operations on a prevalidated root. Never inherit a Git redirect."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1")
    command = ["git", "--no-optional-locks", "--literal-pathspecs", "-c", f"safe.directory={repo}",
               "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
               "-c", "protocol.allow=never", "-c", "maintenance.auto=false",
               "--git-dir", str(repo / ".git"), "--work-tree", str(repo), *args]
    try:
        result = subprocess.run(command, text=True, encoding="utf-8", capture_output=True,
                                timeout=20, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
        raise WorkspaceError("local Git read failed") from exc
    if check and result.returncode:
        raise WorkspaceError("requested committed object is unavailable")
    return result


def head(repo: Path) -> str:
    value = git_run(repo, "rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    if not COMMIT.fullmatch(value):
        raise WorkspaceError("unresolved HEAD")
    return value


def blob(repo: Path, commit: str, document: str) -> str | None:
    if not COMMIT.fullmatch(commit):
        raise WorkspaceError("full fixed commit required")
    validate_document(document)
    result = git_run(repo, "ls-tree", "-z", commit, "--", document)
    if not result.stdout:
        return None
    row, _, name = result.stdout.rstrip("\0").partition("\t")
    mode, kind, oid = row.split()
    if mode not in {"100644", "100755"} or kind != "blob" or name != document or not COMMIT.fullmatch(oid):
        raise WorkspaceError("committed document is redirected or ambiguous")
    return oid


def _section_lines(section: tuple[str, list[int]]) -> range:
    """An exact pre-approved interval, never a search extending to the next heading."""
    title, span = section
    if (not isinstance(title, str) or not title.strip() or not isinstance(span, list)
            or len(span) != 2 or not all(type(i) is int for i in span)
            or not 1 <= span[0] <= span[1] < span[0] + 80):
        raise WorkspaceError("section requires an approved heading and 1–80 consecutive lines", 3)
    return range(span[0], span[1] + 1)


def _check_section(title: str, lines: list[str]) -> None:
    first = re.fullmatch(r" {0,3}#{1,6}[ \t]+(.+)", lines[0].lstrip("\ufeff"))
    if not first or first[1].strip() != title:
        raise WorkspaceError("approved heading not found at the approved line", 3)
    if any(re.match(r" {0,3}(?:#{1,6}(?:\s|$)|(?:=+|-+)\s*$)", line) for line in lines[1:]):
        raise WorkspaceError("approved excerpt crosses another heading; narrow the scope", 3)


def fixed_snapshot(repo: Path, commit: str, files: list[str], excerpts: dict, *,
                   section: tuple[str, list[int]] | None = None) -> dict:
    """Inspect authorized Git blobs. A view-only section replaces, never extends, summaries."""
    if (not isinstance(commit, str) or not COMMIT.fullmatch(commit) or not isinstance(files, list)
            or not files or len(files) > 32 or not all(isinstance(p, str) for p in files)
            or len(set(files)) != len(files) or not isinstance(excerpts, dict)
            or not set(excerpts).issubset(files)):
        raise WorkspaceError("missing or invalid commit/document allowlist")
    for doc in files:
        validate_document(doc)
    if section is not None:
        if len(files) != 1 or excerpts:
            raise WorkspaceError("a section view requires one document and no summaries", 3)
        excerpts = {files[0]: _section_lines(section)}
    else:
        for lines in excerpts.values():
            if (not isinstance(lines, list) or not 1 <= len(lines) <= 6
                    or not all(type(i) is int and i > 0 for i in lines)):
                raise WorkspaceError("allow only 1–6 approved, sanitized lines per document")
    validate_repo(repo)
    if head(repo) != commit:
        raise WorkspaceError("HEAD differs from approved commit; no binding changed")
    hashes, summaries = {}, {}
    for doc in files:
        oid = blob(repo, commit, doc)
        if not oid:
            raise WorkspaceError("approved document is missing")
        hashes[doc] = oid
        if doc in excerpts:
            lines = excerpts[doc]
            if int(git_run(repo, "cat-file", "-s", oid).stdout) > 128 * 1024:
                raise WorkspaceError("summary document exceeds size bound")
            # Match editor line numbers. Extra Unicode line separators must not shift an approval.
            content = git_run(repo, "cat-file", "blob", oid).stdout.split("\n")
            if not content[-1]:
                content.pop()
            if max(lines) > len(content):
                raise WorkspaceError("approved document line is missing")
            selected = {str(i): content[i - 1] for i in lines}
            if section is not None:
                _check_section(section[0], list(selected.values()))
            for line in selected.values():
                if len(line) > 300 or re.search(
                    r"(?i)secret|password|credential|private|token|api[_ -]?key|密钥|口令|私有|原始数据|"
                    r"[a-z]:[\\/]|\\\\|(?:^|[\s(])/(?:home|users|root|tmp)/|https?://|!\[\[|<script|"
                    r"[\x00-\x08\x0b-\x1f\x85\u2028\u2029]|[A-Za-z0-9_-]{32,}", line
                ):
                    raise WorkspaceError("use a manually sanitized summary instead")
            summaries[doc] = selected
    if head(repo) != commit:
        raise WorkspaceError("HEAD changed while reading; discarded")
    return {"commit": commit, "blobs": hashes, "approved_lines": summaries}
