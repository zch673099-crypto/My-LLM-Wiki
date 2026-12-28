"""Author review. Approved rounds append a private child, never edit frozen manuscripts."""
import argparse
import difflib
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone

from agent_lock import AgentLock, PROJECT_ROOT


def require(ok):
    if not ok:
        raise ValueError("批注范围、版本或指纹不匹配，请重新核对")


def safe(root, path):
    require(path.resolve(strict=True) == path.absolute() and path.is_relative_to(root))
    return path


def frozen(root, folder, shelf, vid):
    row, = [v for v in shelf["versions"] if v["id"] == vid]
    parent = row["parent"]
    for key in [vid] + ([parent] if parent else []):
        require(re.fullmatch(r"[0-9]{8}-[0-9]{2,}", key))
    name = vid + ("_from_" + parent if parent else "_initial")
    require(name == row["folder"])

    def checked(filename, digest):
        raw = safe(root, folder / name / filename).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == digest)
        return raw.decode("utf8")

    meta = json.loads(checked("manifest.json", row["hash"]))
    require(all(meta[k] == row[k] for k in ("id", "uid", "parent")))
    checked("修改说明.md", meta["changes"])
    return dict(json.loads(checked("批注.json", meta["comments"])),
                text=checked("稿件.md", meta["text"]), parent=parent, version=vid)


def respond(w, args, data):
    require(w.get("rev") == args.rev and w["parent"] == args.base and args.id)
    c, = [c for c in w["comments"] if c["id"] == args.id]
    require(not c.get("orphan") and c["status"] != "resolved")
    a, b = c["start"], c["end"]
    raw = w["text"].encode("utf-16-le")
    require(0 <= a <= b <= len(raw)//2 and raw[2*a:2*b].decode("utf-16-le") == c["quote"])
    require(isinstance(data, dict) and isinstance(data.get("text"), str) and data["text"].strip())
    if "after" in data:
        require(isinstance(data["after"], str) and data["after"] != c["quote"]
                and isinstance(data.get("reason"), str) and data["reason"].strip())
        w["suggestions"].append(dict(id="S"+uuid.uuid4().hex, commentId=c["id"],
            start=a, end=b, before=c["quote"], after=data["after"], reason=data["reason"], status="pending"))
    c["replies"].append(dict(author="AI", text=data["text"], date=datetime.now(timezone.utc).isoformat()))
    w["rev"] += 1


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def round_context(root, folder, shelf, vid):
    w = frozen(root, folder, shelf, vid)
    base = frozen(root, folder, shelf, w["parent"])
    # Keep line endings: a final paragraph break is a real author edit.
    a, b = [v["text"].splitlines(True) for v in (base, w)]
    edits = {}
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            edits[f"D{len(edits)+1}"] = dict(line=k+1, before="".join(a[i:j]), after="".join(b[k:l]))
    comments = {c["id"]: c for c in w["comments"]}
    require(len(comments) == len(w["comments"]))
    notes = {f"N{i}": n for i, n in enumerate(w.get("revisionNotes", []), 1) if n.get("published")}
    require(len(set(edits) | set(comments) | set(notes)) == len(edits)+len(comments)+len(notes))
    return w, dict(version=vid, parent=w["parent"], comments=comments,
                   published=notes, changes=edits, suggestions=w["suggestions"],
                   report=w.get("report"), source=digest(encoded([base, w])))


def revise(w, packet, plan, stamp):
    items = plan["items"]
    require(plan["source"] == packet["source"] and isinstance(items, dict))
    require(set(items) == set(packet["comments"]) | set(packet["published"]) | set(packet["changes"]))
    require(items and isinstance(plan["edits"], list))
    for item in items.values():
        require(item["decision"] in ("修改", "保留", "待核", "延期", "不同意") and
                isinstance(item["reason"], str) and item["reason"].strip())
    text = w["text"]
    spans = []
    covered = set()
    for edit in plan["edits"]:
        old, new = edit["before"], edit["after"]
        require(isinstance(old, str) and old and text.find(old) >= 0 and text.find(old, text.find(old)+1) < 0 and isinstance(new, str)
                and new != old and "\r" not in new and isinstance(edit["ids"], list) and edit["ids"])
        for key in edit["ids"]:
            require(items[key]["decision"] == "修改")
            covered.add(key)
        start = text.index(old)
        spans.append((start, start+len(old), new))
    require(covered == {k for k, v in items.items() if v["decision"] == "修改"})
    boundary = len(text)
    for a, b, new in sorted(spans, reverse=True):
        require(b <= boundary)
        text = text[:a] + new + text[b:]
        boundary = a
    require(text.strip())
    # Original anchors are UTF-16 offsets; ambiguous moves stay unlocated.
    raw = w["text"].encode("utf-16-le")
    for rec in w["comments"] + w["suggestions"]:
        if "quote" in rec:
            item = items[rec["id"]]
            rec["replies"].append(dict(author="AI", date=stamp, text=item["decision"]+"："+item["reason"]))
        if rec.get("orphan"):
            continue
        quote = rec.get("quote", rec.get("before"))
        a, b = rec["start"], rec["end"]
        require(0 <= a <= b <= len(raw)//2 and raw[2*a:2*b].decode("utf-16-le") == quote)
        start = len(raw[:2*a].decode("utf-16-le"))
        end = start+len(quote)
        for i, j, new in sorted(spans, reverse=True):
            if j <= start:
                start += len(new)-(j-i)
                end += len(new)-(j-i)
            elif i < end:
                rec["orphan"] = True
                break
        if not rec.get("orphan"):
            require(text[start:end] == quote)
            rec["start"], rec["end"] = [len(text[:x].encode("utf-16-le"))//2 for x in (start, end)]
    return text


def handle_round(root, folder, index, snapshot, shelf, args):
    vid = args.version or shelf["current"]
    row, = [v for v in shelf["versions"] if v["id"] == vid]
    require(row["sourceRev"] > 0 or row.get("roundDraft"))
    w, packet = round_context(root, folder, shelf, vid)
    if args.action == "round":
        return packet
    require(vid == shelf["current"] and not row.get("roundDraft") and not shelf.get("seeding"))
    work = safe(root, folder / "working.json")
    state = work.read_bytes()
    require(json.loads(state).get("closed") is True)
    plan = json.load(sys.stdin)
    require(isinstance(plan, dict) and set(plan) == {"source", "items", "edits"})
    now = datetime.now(timezone.utc)
    stamp = now.isoformat()
    text = revise(w, packet, plan, stamp)
    day = now.astimezone(timezone(timedelta(hours=8))).strftime("%Y%m%d")
    seq = max([int(m[1]) for path in folder.iterdir()
               if (m := re.match(day+r"-(\d+)_", path.name))] or [0])+1
    new_id = f"{day}-{seq:02}"
    require(not any(v["id"] == new_id for v in shelf["versions"]))
    name = new_id+"_from_"+vid
    target = folder / name
    require(not target.exists())
    parent, = [v for v in shelf["versions"] if v["id"] == w["parent"]]
    generation = parent.get("roundDraft", 1)+1
    title = f"第{generation}稿 · 整改待审"
    summary = f"依据作者批注稿 {vid} · {len(plan['items'])} 项 · {len(plan['edits'])} 处修改"
    entry = dict(id=new_id, parent=vid, folder=name, uid=uuid.uuid4().hex, date=stamp,
                 sourceRev=-1, title=title, summary=summary, roundDraft=generation)
    approval = digest(encoded([args.project_id, digest(snapshot), digest(state), new_id, plan]))
    plates = folder / "交接" / (vid+".figures.json")
    next_plates = plates.with_name(new_id+".figures.json")
    overlay = None
    require(not next_plates.exists())
    if plates.exists():
        overlay = safe(root, plates).read_bytes()
        info = json.loads(overlay)
        require(re.fullmatch(r"Fig\d+_R\d+", info["folder"]) and
                all(type(i) is int and 1 <= i <= 99 for i in info["ids"]))
        approval = digest(encoded([approval, digest(overlay)]))
    report = dict(approval=approval, **{k: plan[k] for k in ("source", "items", "edits")})
    md = ["# "+title, summary]
    for key, item in plan["items"].items():
        md.append(f"{key} · {item['decision']}：{item['reason']}")
    for e in plan["edits"]:
        md.append("、".join(e["ids"])+"\n\n    − "+json.dumps(e["before"], ensure_ascii=False)
                  +"\n    + "+json.dumps(e["after"], ensure_ascii=False))
    parts = {"稿件.md": text.encode(), "修改说明.md": ("\n\n".join(md)+"\n").encode(),
             "批注.json": encoded(dict(comments=w["comments"], suggestions=w["suggestions"],
                                      revisionNotes=[], report=report))}
    parts["manifest.json"] = encoded(dict(entry, text=digest(parts["稿件.md"]),
        changes=digest(parts["修改说明.md"]), comments=digest(parts["批注.json"])))
    entry["hash"] = digest(parts["manifest.json"])
    paths = [p.relative_to(root).as_posix() for p in [index, *(target / f for f in parts)]]
    if overlay:
        paths.append(next_plates.relative_to(root).as_posix())
    result = dict(version=new_id, parent=vid, approval=approval, paths=paths, title=title)
    if args.action == "preview":
        return dict(result, items=plan["items"], edits=plan["edits"])
    require(args.confirm_user and args.approval == approval)
    lock = AgentLock(root)
    with lock._guard():
        allowed = lock._owned(os.environ["WIKI_WRITER_TOKEN"])["allowed_paths"]
        require(set(paths) <= set(allowed) and index.read_bytes() == snapshot and work.read_bytes() == state)
        target.mkdir()
        for filename, content in parts.items():
            with (target / filename).open("xb") as out:
                out.write(content)
        if overlay:
            require(plates.read_bytes() == overlay)
            with next_plates.open("xb") as out:
                out.write(overlay)
        shelf["versions"].append(entry)
        shelf["current"] = new_id
        frozen(root, folder, shelf, new_id)
        tmp = tempfile.NamedTemporaryFile(dir=folder, delete=False)
        try:
            with tmp:
                tmp.write(encoded(shelf))
                tmp.flush()
                os.fsync(tmp.fileno())
            require(index.read_bytes() == snapshot and work.read_bytes() == state)
            os.replace(tmp.name, index)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
    return result



def handoff(args, root, folder, index, snapshot, path, raw, w):
    """Only queue scoped, explicit edits. Obsidian owns the author's work."""
    require(args.base == w["parent"] and args.rev == w["rev"])
    incoming = sys.stdin.read(1000001)
    require(len(incoming) <= 1000000)
    data = json.loads(incoming)
    require(isinstance(data, dict))
    packet = dict(project=args.project_id, parent=args.base, rev=args.rev,
                  started=w.get("started", ""), confirmed=args.action in ("plan-edit", "apply-edit"))
    if args.id:
        c, = [c for c in w["comments"] if c["id"] == args.id]
        require(not c.get("orphan") and c["status"] != "resolved")
        require(w["text"].encode("utf-16-le")[2*c["start"]:2*c["end"]].decode("utf-16-le")==c["quote"])
        packet.update(commentId=args.id, commentDigest=digest(c["text"].encode()), quote=c["quote"])
    if packet["confirmed"]:
        require(set(data)=={"before","after","reason"})
        before=data["before"]
    else:
        require(args.id and set(data) in ({"text"},{"text","after","reason"}))
        require(isinstance(data["text"], str) and data["text"].strip())
        packet.update(reply=data["text"])
        before=packet["quote"]
    if "after" in data:
        require(isinstance(before,str) and before and isinstance(data["after"],str)
                and data["after"] != before and "\r" not in data["after"]
                and isinstance(data["reason"],str) and data["reason"].strip())
        s=w["text"]
        at=s.find(before)
        require(at>=0 and s.find(before,at+1)<0 and s.replace(before,data["after"]).strip())
        packet.update(before=before, after=data["after"], reason=data["reason"],
                      prefix=s[s.rfind("\n",0,at)+1:at],suffix=s[at+len(before):].split("\n",1)[0])
    payload=encoded(packet)
    require(len(payload)<=1000000)
    key=digest(payload)
    target=folder/"incoming"/(key+".json")
    rel=target.relative_to(root).as_posix()
    result=dict(path=rel, approval=key, rev=args.rev, parent=args.base)
    if args.action in ("plan-edit","plan-response"):
        return dict(result, preview=data)
    if packet["confirmed"]:
        require(args.confirm_user and args.approval==key)
    lock=AgentLock(root)
    with lock._guard():
        require(rel in lock._owned(os.environ["WIKI_WRITER_TOKEN"])["allowed_paths"])
        require(index.read_bytes()==snapshot and path.read_bytes()==raw)
        target.parent.mkdir(exist_ok=True)
        safe(root,target.parent)
        if not target.exists():
            with target.open("xb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        require(safe(root,target).read_bytes()==payload)
    return dict(result, status="queued")


def run(args, root=PROJECT_ROOT):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", args.project_id))
    folder = root / "07_Writing/Manuscripts" / args.project_id / "reviews/改稿"
    index = safe(root, folder / "current.json")
    snapshot = index.read_bytes()
    shelf = json.loads(snapshot)
    if args.action in ("round", "preview", "deliver"):
        return handle_round(root, folder, index, snapshot, shelf, args)
    if args.action == "compare":
        require(args.base and args.version)
        texts = [frozen(root, folder, shelf, k)["text"].splitlines() for k in (args.base, args.version)]
        return list(difflib.unified_diff(*texts, args.base, args.version, lineterm=""))
    if args.version:
        require(args.action == "show")
        w = frozen(root, folder, shelf, args.version)
    else:
        path = safe(root, folder / "working.json")
        raw = path.read_bytes()
        w = json.loads(raw)
        if w.get("closed") or any(v["sourceRev"] == w["rev"] and v["parent"] == w["parent"]
                                  for v in shelf["versions"]):
            require(args.action == "show")
            w = frozen(root, folder, shelf, shelf["current"])
        else:
            require(any(v["id"] == w["parent"] for v in shelf["versions"]))
    if args.action in ("plan-edit","apply-edit","plan-response","respond"):
        return handoff(args, root, folder, index, snapshot, path, raw, w)
    if args.action == "receipts":
        return dict(parent=w["parent"],rev=w.get("rev"),received=w.get("received",[]))
    comments = [c for c in w["comments"] if not args.id or c["id"] == args.id]
    require(not args.id or len(comments) == 1)
    return dict(parent=w["parent"], version=w.get("version"), rev=w.get("rev"), comments=comments,
                suggestions=[s for s in w["suggestions"] if not args.id or s.get("commentId") == args.id])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["show", "compare", "plan-response", "respond", "plan-edit",
                                      "apply-edit", "receipts", "round", "preview", "deliver"])
    p.add_argument("--approval")
    p.add_argument("--confirm-user", action="store_true")
    p.add_argument("--project-id", required=True)
    for k in ("id", "base", "version"):
        p.add_argument("--"+k)
    p.add_argument("--rev", type=int)
    try:
        print(json.dumps(run(p.parse_args()), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        p.error("读取或写回失败，请核对版本、锁和批注定位。")

