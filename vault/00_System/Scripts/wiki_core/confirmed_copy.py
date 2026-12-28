"""Produce the vault's reading view, never a second editable draft."""
from __future__ import annotations

import hashlib
import re

from agent_lock import AgentLock
from .io import atomic_write, local_path
from .research_reader import read_stable, require
from .result_scope import draft_paths, PLACEHOLDER

OUTPUT = "reading/已确认稿.md"
MARK = "<!-- accepted-copy:{} -->\n"


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def units(ws):
    """Numbered level-two headings are indivisible acceptance units."""
    for path in draft_paths(ws):
        if path.parent.name != "draft":
            continue
        text = path.read_text(encoding="utf-8-sig").strip()
        number = path.name.partition("_")[0]
        if not number.isdigit():
            continue
        chapter = str(int(number))
        matches = list(re.finditer(r"(?m)^## (\d+\.\d+)\s+[^\n]+$", text))
        if not matches:
            yield chapter, text
            continue
        for i, match in enumerate(matches):
            require(match[1].split(".")[0] == chapter, "inconsistent section number")
            end = matches[i+1].start() if i+1 < len(matches) else len(text)
            yield match[1], text[match.start():end].strip()


def clean(text, layout=False):
    figure = re.findall(r"\[(Figure \d+) 插入位置\]", text)
    gap = '<div class="mlwlt-figure-gap" aria-hidden="true"><br><br></div>\n' if layout else ""
    text = re.sub(r"(?m)^> \*\*\[Figure \d+ 插入位置\]\*\*\n(?:>[^\n]*\n?)*", gap, text)
    text = re.sub(r"<!--[\s\S]*?-->", "", text)
    for name in figure:
        text = text.replace("（" + name + "）", "")
    text = re.sub(r"(?m)^#{1,2} .*\n?", "", text, count=1)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def selected(decisions):
    accepted = {}
    for item in decisions.values():
        if item.get("status") != "accepted" or item.get("level") != "reading_map":
            continue
        for entry in item["reading"].split():
            key, ids, sha = entry.split("/")
            require(all(re.fullmatch(r"[CS]\d{3,}", d) and
                        decisions.get(d, {}).get("status") == "accepted"
                        for d in ids.split(",")), "invalid or withdrawn prose decision: " + key)
            accepted[key] = sha
    return accepted


def outline_titles(outline, blocks, selection):
    """Only an explicit outline row can expose an unaccepted section title."""
    titles = {}
    chapter = None
    for line in outline.splitlines():
        head = re.fullmatch(r"## O(\d+) (.+)", line)
        sub = re.match(r"^\s*- (\d+\.\d+) (.+?)(?:（约|：|$)", line)
        if head:
            chapter = key = str(int(head[1]))
            title = head[2].removesuffix(" Placeholder")
        elif sub:
            key, title = sub.groups()
            require(key.split(".")[0] == chapter, "outline numbering mismatch: " + key)
        else:
            continue
        require(key not in titles, "duplicate outline number: " + key)
        titles[key] = title
    for key in selection:
        require(key.split(".")[0] in titles, "missing chapter: " + key)
        if "." in key:
            titles.setdefault(key, "")
    for key in titles:
        if "." in key and key in blocks:
            titles[key] = blocks[key].splitlines()[0].split(" ", 2)[2]
    return titles


def render(manager, project, save=False, token=""):
    state = manager.load_state(project)
    ws = manager.workspace(project)
    dest = local_path(ws, OUTPUT)
    previous = read_stable(dest).decode("utf-8").replace("\r\n", "\n") if dest.exists() else ""
    blocks = {}
    headings = {}
    for key, text in units(ws):
        require(key not in headings, "duplicate section: " + key)
        headings[key] = text
        if clean(text):
            blocks[key] = text
    hashes = {key: fingerprint(text) for key, text in blocks.items()}
    selection = selected(manager._decision_blocks(local_path(ws, "decisions.md")))
    report = {"sections": hashes, "accepted": list(selection)}
    if not selection:
        require(not save, "no accepted sections")
        return dict(report, status="EMPTY")
    require(manager.check(project)["status"] == "PASS", "workspace check failed")
    changed = [key for key, sha in selection.items() if hashes.get(key) != sha]
    if changed:
        require(not save, "unconfirmed change; kept previous copy: " + ", ".join(changed))
        return dict(report, status="STALE", changed=changed)
    outline = local_path(ws, "outline.md").read_text(encoding="utf-8")
    titles = outline_titles(outline, headings, selection)
    def order(s):
        return tuple(map(int, s.split(".")))

    parts = ["# " + state["title"], "## Abstract", "## Keywords"]
    for key in sorted(titles, key=order):
        prefix = f"### {key}" if "." in key else f"## {key}."
        parts.append(prefix + " " + titles[key])
        if key not in selection:
            continue
        text = blocks[key]
        require(not PLACEHOLDER.search(text), "unresolved placeholder: " + key)
        parts.append(clean(text, layout=True))
    bib = local_path(ws, "bibliography.md")
    if bib.is_file():
        refs = []
        for line in bib.read_text(encoding="utf-8").splitlines():
            match = re.fullmatch(r"<!-- cite: ([\d.,]+) --> (.+)", line)
            if match and selection.keys() & set(match[1].split(",")):
                refs.append(match[2])
        if refs:
            parts.extend(["## References", *refs])
    header = f'---\naccepted_through: "{max(selection, key=order)}"\n---\n\n'
    article = header + "\n\n".join(parts) + "\n"
    output = article + MARK.format(fingerprint(article))
    if previous == output:
        return dict(report, status="PASS")
    if not save:
        return dict(report, status="STALE")
    if previous:
        old = previous.rsplit("<!-- accepted-copy:", 1)[0]
        require(previous == old + MARK.format(fingerprint(old)), "reading copy was edited")
    lock = AgentLock(manager.root)
    with lock._guard():
        require(dest.relative_to(manager.root).as_posix() in lock._owned(token)["allowed_paths"],
                "exact reading copy lock required")
        require((read_stable(dest).decode("utf-8").replace("\r\n", "\n") if dest.exists() else "") == previous,
                "reading copy changed")
        atomic_write(dest, output.encode())
    return dict(report, status="PASS")
