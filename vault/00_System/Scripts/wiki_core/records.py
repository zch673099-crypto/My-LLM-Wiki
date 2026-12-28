"""One reader for validation, generated views and active chapter overlays."""
from pathlib import Path

from .io import frontmatter, local_path
from .reading import TERMINAL, read_guard


def load_records(root: Path):
    records, problems = {}, {}
    folder = local_path(root, "_meta/literature_records")
    for path in sorted(folder.glob("*.md")):
        if path.name.startswith("_"):
            continue
        try:
            local_path(root, path.relative_to(root).as_posix())
            meta = frontmatter(path, required=True)
            if meta.get("example_only"):
                continue
            sid = meta.get("source_id")
            if sid != path.stem or sid in records:
                raise ValueError("duplicate or mismatched source_id")
            if meta.get("record_schema_version") != 1:
                raise ValueError("unsupported record_schema_version")
            meta["_record_path"] = path.relative_to(root).as_posix()
            records[sid] = meta
        except (ValueError, OSError) as exc:
            problems[path.name] = [str(exc).removeprefix("Duplicate key ").strip("'")]
    return records, problems


def display_record(root, record):
    """Never promote a workflow or touch the record from a derived view."""
    view = dict(record)
    guard = read_guard(root, record["source_id"])
    if guard and guard["phase"] not in TERMINAL:
        view["deep_read_status"] = "in_progress"
        view["checkpoint"] = {key: guard.get(key) for key in (
            "current_chapter", "next_chapter", "phase", "current_part", "total_parts",
            "awaiting_user", "paused", "updated_at", "workflow_mode", "parent_context")}
        view["next_action"] = "恢复精读：" + (guard.get("current_chapter") or guard["phase"])
    return view
