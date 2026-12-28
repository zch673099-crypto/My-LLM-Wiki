"""Opt-in research inspection. A file is an input, never executable instructions."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import unicodedata

from .project_sources import COMMIT, git_run, head, validate_repo
from .routes import WorkspaceError

DATA = {".csv", ".tsv", ".xlsx", ".json", ".jsonl", ".npy", ".npz"}
SUFFIXES = {
    "data": DATA, "output": DATA,
    "document": {".md", ".txt", ".rst"}, "code": {".py", ".r", ".jl", ".ts", ".js", ".f90", ".m"},
    "config": {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg"},
}
DENY = re.compile(
    r"(?i)private|password|passphrase|credential|secrets?|token|api[-_ ]?key|ssh|"
    r"hold[-_ ]?out|held[-_ ]?out|sealed|external[-_ ]?(only|targets?)|blind[-_ ]?test|"
    r"(?:^|[ /_-])(?:auth|keys?|id_rsa|env|pii|targets?)(?:[ ./_-]|$)|"
    r"密钥|密碼|密码|凭据|个人隐私|私有|封存|盲测|留出|外部目标")
SECRET = re.compile(
    r"(?i)(?:https?://|[a-z]:[\\/]|[/\\]{2}|@|BEGIN .*KEY|eyJ[\w-]{16,}|"
    r"bearer\s|sk-[\w-]+|[A-Za-z0-9+/=_-]{36,}|\d{10,}|[-+]?\d+\.\d{5,}|"
    r"(?:\d+[,;\t ]+){3,}|latitude|longitude|坐标|手机号|身份证)")
LIMIT = 32 * 1024 * 1024


def digest(value) -> str:
    data = value if isinstance(value, bytes) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


def require(ok, message="research scope denied"):
    if not ok:
        raise WorkspaceError(message, 3)


def relative(name):
    require(isinstance(name, str) and 0 < len(name) <= 320 and not DENY.search(name)
            and all(re.fullmatch(r"[\w][\w. ()+-]*", p) and p.rstrip(" .") == p
                    and not PureWindowsPath(p).is_reserved() for p in name.split("/")),
            "restricted or invalid project-relative name")
    return name


def validate_root(root):
    require(root.is_absolute() and root != Path(root.anchor) and not str(root).startswith(("//", "\\\\"))
            and not any(DENY.search(p) for p in root.parts[1:]) and all(
                p not in {".", ".."} and ":" not in p and not PureWindowsPath(p).is_reserved()
                and p.rstrip(" .") == p and p.lower() != ".git" and "~" not in p for p in root.parts[1:])
            and not root.name.startswith("."),
            "restricted research root")


def _file_stat(path, directory=False):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 1024)
            and (stat.S_ISDIR(info.st_mode) if directory else
                 stat.S_ISREG(info.st_mode) and info.st_nlink == 1), "redirected or unsafe file")
    return info


def directory_chain(path):
    if os.name == "nt":
        import ctypes
        require(ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) == 3,
                "only fixed local volumes are supported")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        _file_stat(current, directory=True)
    require(path.resolve(strict=True) == path, "redirected directory")


def _id(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def read_stable(path, limit=LIMIT):
    """Hash and analyze exactly the bytes from the checked descriptor."""
    directory_chain(path.parent)
    before = _file_stat(path)
    require(0 < before.st_size <= limit, "empty or oversized input")
    with path.open("rb") as stream:
        require(_id(os.fstat(stream.fileno())) == _id(before), "input replaced before read")
        data = stream.read(limit + 1)
        require(len(data) == before.st_size and _id(os.fstat(stream.fileno())) == _id(before),
                "input changed during read")
    directory_chain(path.parent)
    require(_id(_file_stat(path)) == _id(before), "input replaced during read")
    return data


def _revision(repo, mode):
    directory_chain(repo)
    if mode == "files":
        require(not (repo / ".git").exists(), "Git sources require Git versioning")
        return None
    return head(validate_repo(repo))


def _version(repo, commit, name, data):
    if commit is None:
        return "file_only"
    item = git_run(repo, "ls-tree", "-z", commit, "--", name).stdout
    if not item:
        return "untracked"
    meta, _, path = item.rstrip("\0").partition("\t")
    mode, kind, oid = meta.split()
    require(mode in {"100644", "100755"} and kind == "blob" and path == name and COMMIT.fullmatch(oid),
            "not a plain working file")
    raw = b"blob %d\0" % len(data) + data
    blob = hashlib.new("sha1" if len(oid) == 40 else "sha256", raw).hexdigest()
    return "committed" if blob == oid else "worktree_differs"


@dataclass(frozen=True)
class Input:
    meta: dict
    policy: dict = field(repr=False)
    content: bytes = field(repr=False)

    def inspect(self):
        result = dict(self.meta)
        if self.meta["kind"] in {"document", "code", "config"}:
            # No arbitrary line requests. Excerpts require separate exact, approved ranges.
            text = self.content.decode("utf-8-sig").replace("\r\n", "\n")
            require(not any(unicodedata.category(ch) in {"Cf", "Cc", "Zl", "Zp"} and ch not in "\n\t"
                            for ch in text), "ambiguous line boundaries")
            lines = text.split("\n")
            out = []
            for number in self.policy.get("excerpt_lines", []):
                require(type(number) is int and 1 <= number <= len(lines), "invalid line grant")
                line = lines[number - 1]
                require(len(line) <= 260 and not DENY.search(line) and not SECRET.search(line),
                        "withheld potentially sensitive excerpt")
                out.append({"line": number, "text": line})
            result.update(lines=len(lines), untrusted_excerpts=out)
            if self.policy.get("outline") is True:
                result["outline"] = _outline(self.meta["kind"], lines)
        return result


def _outline(kind, lines):
    """Opted-in headings and identifiers, no code bodies or configuration values."""
    pattern = {
        "document": r"^#{1,6}[ \t]+(.{1,110})$",
        "code": r"^\s*(?:async\s+)?(?:def|function|class|subroutine|module)\s+([A-Za-z_]\w*)",
        "config": r"""^\s*["']?([A-Za-z_][\w.-]{0,64})["']?\s*[:=]""",
    }[kind]
    names = []
    fence = False
    for n, line in enumerate(lines, 1):
        if kind == "document" and line.strip().startswith(("~~~", "\x60\x60\x60")):
            fence = not fence
        match = re.match(pattern, line)
        if not match or fence:
            continue
        value = match[1]
        if DENY.search(value) or SECRET.search(value) or re.search(r"[|=\[\]]|\d+\.\d+", value):
            continue
        names.append({"line": n, "name": value})
        if len(names) == 100:
            break
    return names


def scope(projects, key, name, manuscript=None):
    """Only read the local registration here. Never inherit a legacy snapshot grant."""
    repo, auth, linked = projects._approval(key, name)
    validate_root(repo)
    policy = auth.get("research")
    require(isinstance(policy, dict) and policy.get("approved") is True
            and policy.get("mode") in {"git", "files"} and policy.get("version") == 1,
            "explicit research permission required")
    allowed = policy.get("manuscripts", [])
    require(isinstance(allowed, list) and all(isinstance(x, str) for x in allowed)
            and len(allowed) == len(set(allowed)), "invalid manuscript list")
    if manuscript is not None:
        require(manuscript in {mid for mid, _, _ in linked}
                and manuscript in allowed, "manuscript not bound to input")
    rules = policy.get("allow")
    require(isinstance(rules, list) and 0 < len(rules) <= 512)
    for rule in rules:
        require(isinstance(rule, dict) and rule.get("kind") in SUFFIXES
                and (("file" in rule) != ("directory" in rule)))
        relative(rule.get("file", rule.get("directory")))
        if "excerpt_lines" in rule:
            require("file" in rule and rule["kind"] in {"document", "code", "config"}
                    and isinstance(rule["excerpt_lines"], list) and len(rule["excerpt_lines"]) <= 60
                    and re.fullmatch("[0-9a-f]{64}", str(rule.get("sha256", ""))),
                    "excerpts require a frozen single file")
    return repo, policy, digest([str(repo), key, name, policy, [[mid, st] for mid, st, _ in linked]])


def match(policy, path):
    relative(path)
    rules = [r for r in policy["allow"] if r.get("file") == path or
             ("directory" in r and path.startswith(r["directory"] + "/")
              and (r.get("recursive") is True or path.rsplit("/", 1)[0] == r["directory"]))]
    require(len(rules) == 1, "unregistered or ambiguous input")
    rule = rules[0]
    require(Path(path).suffix.lower() in SUFFIXES[rule["kind"]], "unsupported input type")
    return rule


def inspect_file(projects, key, name, path, manuscript=None, *, kind=None):
    repo, policy, ticket = scope(projects, key, name, manuscript)
    rule = match(policy, path)
    if kind == "data":
        require(rule["kind"] in {"data", "output"}, "data grant required")
    try:
        commit = _revision(repo, policy["mode"])
        data = read_stable(repo / path)
        actual = digest(data)
        if "sha256" in rule:
            require(actual == rule["sha256"], "frozen input changed")
        status = _version(repo, commit, path, data)
        require(_revision(repo, policy["mode"]) == commit, "revision changed")
        require(scope(projects, key, name, manuscript)[2] == ticket, "registration changed")
        return Input({"research_project": key, "source": name, "file": path, "kind": rule["kind"],
                      "commit": commit, "version": status, "sha256": actual, "bytes": len(data),
                      "evidence_role": "draft", "frozen": "sha256" in rule}, rule, data)
    except (OSError, ValueError, UnicodeError) as exc:
        raise WorkspaceError("research input unavailable or invalid", 3) from exc


def inventory(projects, key, name, directory):
    """List one named folder. Never open files, descend, or report exclusions."""
    repo, policy, ticket = scope(projects, key, name)
    relative(directory)
    rules = [r for r in policy["allow"] if r.get("directory") == directory
             and r.get("list_names") is True]
    require(len(rules) == 1, "directory listing not registered")
    folder = repo / directory
    revision = _revision(repo, policy["mode"])
    directory_chain(folder)
    names = []
    with os.scandir(folder) as entries:
        for index, entry in enumerate(entries):
            require(index < 2000, "narrow the registered directory")
            if SECRET.search(entry.name) or DENY.search(entry.name):
                continue
            try:
                filename = directory + "/" + entry.name
                if match(policy, filename) is not rules[0]:
                    continue
                _file_stat(Path(entry.path))
            except (OSError, WorkspaceError):
                continue
            names.append(filename)
    require(len(names) <= 200, "narrow the registered directory")
    directory_chain(folder)
    require(_revision(repo, policy["mode"]) == revision and scope(projects, key, name)[2] == ticket,
            "binding or commit changed")
    return {"source": name, "project": key, "commit": revision, "files": sorted(names),
            "view": "approved_names_only"}


def inspect(projects, key, name, path=None, *, profile=False, for_figure=False, **options):
    if not path:
        require(not profile, "choose one registered input")
        _, policy, _ = scope(projects, key, name)
        return {"project": key, "source": name, "mode": policy["mode"], "view": "registration_only",
                "allow": [{k: r[k] for k in ("file", "directory", "kind") if k in r}
                          for r in policy["allow"]]}
    item = inspect_file(projects, key, name, path, kind="data" if profile else None)
    if profile:
        from .data_profile import dataset
        rows = dataset(item, **options)
        return {**item.meta, **(rows.figure_profile() if for_figure else rows.summary())}
    return item.inspect()
