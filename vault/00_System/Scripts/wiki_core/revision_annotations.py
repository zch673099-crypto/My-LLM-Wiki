"""Lossless paragraph/character comparisons; store pointers, never a third manuscript."""
import json
import re
import sys
from difflib import SequenceMatcher

from agent_lock import AgentLock
from .confirmed_copy import render, OUTPUT, fingerprint
from .io import local_path, atomic_write
from .research_reader import read_stable, require

PROPOSAL = "reviews/全稿优化讨论稿.md"
REPORT = "reviews/revision_annotations.json"
SECTION = re.compile(r"^#{2,3} (\d+(?:\.\d+)?)\.? ")
CATEGORIES = ("语言润色", "逻辑与衔接", "概念与科学表述", "证据与引用", "结构调整")


def spans(old, new):
    """Unicode scalar offsets; a change never swallows unchanged punctuation."""
    changes = []
    i = j = 0
    for tag, a, b, c, d in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag != "equal":
            require(old[i:a] == new[j:c], "unaligned edits")
            changes.append([a, b, c, d])
            i, j = b, d
    require(old[i:] == new[j:], "unaligned tail")
    return changes


def sections(lines, proposal=False):
    out = {}
    key = None
    for i, line in enumerate(lines):
        if line.startswith("# "):
            key = "title"
        elif key and proposal and line == "---" and lines[i+1:i+3] == ["", "### 审阅说明（不入正文）"]:
            break
        elif line.startswith("## "):
            match = SECTION.match(line)
            key = match[1] if match else line[3:]
        elif line.startswith("### "):
            match = SECTION.match(line)
            require(match, "unnumbered subheading")
            key = match[1]
        elif key:
            if line.strip() and not line.startswith(("<!--", '<div class="mlwlt-figure-gap"')):
                if not (proposal and key == "title" and line.startswith("> 连续审阅稿")):
                    out[key].append(i)
            continue
        else:
            continue
        require(key not in out, "duplicate heading: " + key)
        out[key] = [i]
    require("title" in out, "missing title")
    return out


def pairs(left, right, a, b):
    """Anchor on exact paragraphs; keep moved paragraphs and split/merge blocks intact."""
    x, y = [a[i] for i in left], [b[i] for i in right]
    ops = SequenceMatcher(None, x, y, autojunk=False).get_opcodes()
    old = {i for t, l, h, _, _ in ops if t != "equal" for i in range(l, h)}
    moves = {}
    for t, _, _, l, h in ops:
        if t == "equal":
            continue
        for j in range(l, h):
            hits = [i for i in old if x[i] == y[j]]
            if len(hits) == 1:
                moves[j] = hits[0]
                old.remove(hits[0])
    for t, l, h, u, v in ops:
        before = [i for i in range(l, h) if i not in moves.values()]
        after = [j for j in range(u, v) if j not in moves]
        group = before and after and len(before) != len(after)
        for j in range(u, v):
            if j in moves:
                i = moves[j]
                yield [left[i]], [right[j]], f"移动 P{i+1} → P{j+1}"
            elif group:
                if j == after[0]:
                    yield [left[i] for i in before], [right[k] for k in after], (
                        "拆分" if len(before) == 1 else "合并" if len(after) == 1 else "重组")
                    before.clear()
            elif before:
                yield [left[before.pop(0)]], [right[j]], ""
            else:
                yield [], [right[j]], "新增"
        for i in before:
            yield [left[i]], [], "删除"


def compare(base, proposal, notes, bibliography=""):
    a, b = base.split("\n"), proposal.split("\n")
    left, right = sections(a), sections(b, True)
    require(right.keys() <= left.keys(), "review contains section outside outline")
    rows, counts = [], {}
    for key, lines in left.items():
        other = right.get(key, [])
        rows.append(dict(section=key, old=lines[:1], new=other[:1], heading=True))
        if not other:
            for i in lines[1:]:
                rows.append(dict(section=key, old=[i], new=[]))
            continue
        for x, y, kind in pairs(lines[1:], other[1:], a, b):
            rows.append(dict(section=key, old=x, new=y, kind=kind))
    # Include references belonging exclusively to newly drafted sections. The
    # accepted bibliography stays intact until a manuscript decision is made.
    if "References" in left and "References" not in right:
        existing = {a[i] for i in left["References"][1:]}
        for line, entry in enumerate(bibliography.split("\n")):
            match = re.fullmatch(r"<!-- cite: ([\d.,]+) --> (.+)", entry)
            if not match or match[2] in existing or not any(
                len(right.get(k, [])) > 1 and len(left[k]) == 1 for k in match[1].split(",")
            ):
                continue
            existing.add(match[2])
            rows.append(dict(section="References", old=[], new=[], ref=line, kind="新增"))
    n = 0
    for row in rows:
        key = row["section"]
        if not row["new"] and "ref" not in row and row.get("kind") != "删除":
            continue  # outside the proposed scope, preserve the accepted text
        old = "\n".join(a[i] for i in row["old"])
        new = "\n".join(b[j] for j in row["new"])
        if "ref" in row:
            new = bibliography.split("\n")[row["ref"]].partition("--> ")[2]
        edits = spans(old, new)
        if row.get("kind", "").startswith("移动"):
            edits = [[0, len(old), 0, len(new)]]
        if not edits:
            continue
        pos = counts.get(key, 0)
        counts[key] = pos + 1
        choices = notes.get(key, [])
        if pos < len(choices):
            category, reason = choices[pos]
            require(category in CATEGORIES and isinstance(reason, str) and reason.strip(), "invalid note")
            row["note"] = pos
        row.update(start=n+1, edits=edits)
        n += len(edits)
    for side, index in [("old", left), ("new", right)]:
        require(sorted(i for r in rows for i in r[side]) == sorted(i for ids in index.values() for i in ids),
                "missing or repeated text: " + side)
    return rows, counts, n


def annotate(manager, project, save=False, token=""):
    require(render(manager, project)["status"] == "PASS", "refresh confirmed-copy first")
    ws = manager.workspace(project)
    src, dst, out = [local_path(ws, path) for path in (OUTPUT, PROPOSAL, REPORT)]

    def read(path):
        return read_stable(path).decode("utf-8").replace("\r\n", "\n") if path.exists() else ""

    base, proposal, previous = read(src), read(dst), read(out)
    bib = local_path(ws, "bibliography.md")
    bibliography = read(bib)
    ids = [fingerprint(base), fingerprint(proposal), fingerprint(bibliography)]
    data = json.loads(previous) if previous else {}
    if save:
        # Never carry editorial judgements across revisions by paragraph index.
        review = json.load(sys.stdin)
        require(review["sources"] == ids, "review inputs changed")
        notes = review["notes"]
    else:
        notes = data.get("notes", {}) if data.get("sources") == ids else {}
    rows, counts, n = compare(base, proposal, notes, bibliography)
    report = {"version": 1, "sources": ids, "notes": notes, "rows": rows}
    complete = {k: len(v) for k, v in notes.items()} == counts
    response = dict(sources=ids, paragraphs=counts, changes=n, status="STALE")
    if complete and data == report:
        return dict(response, status="PASS")
    if not save:
        return response
    require(complete, "each changed paragraph requires a reason")
    lock = AgentLock(manager.root)
    with lock._guard():
        require(out.relative_to(manager.root).as_posix() in lock._owned(token)["allowed_paths"],
                "exact annotations lock required")
        require((base, proposal, previous, bibliography) == (read(src), read(dst), read(out), read(bib)), "review inputs changed")
        atomic_write(out, (json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
    return dict(response, status="PASS")
