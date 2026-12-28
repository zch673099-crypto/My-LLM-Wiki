"""Append-only history: normalize legacy events and the plugin v2 envelope."""
import json
import sys
import uuid
from collections import defaultdict


READING_LEVEL_MAP = {
    "received": 0, "abstract_read": 1, "skimmed": 2,
    "methods_read": 3, "full_read": 4, "deep_read": 5,
}
BADGE_EVENTS = {"audited", "translated", "wiki_updated"}
WORKFLOW_EVENTS = {"converted"}
# v2 plugin audit event field → legacy event mapping
V2_FIELD_EVENT_MAP = {
    "reading_status": {
        "abstract": "abstract_read", "skimmed": "skimmed",
        "methods": "methods_read", "full": "full_read",
    },
}
V2_FIELD_TO_EVENT = {
    "deep_read_status": {"completed": "deep_read"},
    "audit_status": {"completed": "audited", "passed": "audited"},
    "translation_status": {"completed": "translated", "draft": "translated"},
    "wiki_status": {"ingested": "wiki_updated"},
    "reading_note_status": {"present": "note_created"},
}

def load_jsonl(path):
    if not path.exists():
        return []
    events = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"ERROR {path}:{lineno}: bad JSON: {e}", file=sys.stderr)
                return None
    return events


def append_jsonl(path, record):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def generate_event_id():
    return "evt_" + uuid.uuid4().hex[:12]


# ── Event normalization ─────────────────────────────────────

def normalize_events(events):
    """Convert v2 plugin audit events to legacy-compatible format.

    Plugin writes {timestamp, field, from, to, actor, ...} v2 events.
    Legacy pipeline expects {occurred_at, event, source_id, ...}.
    This function normalizes both formats so check/write/stats/migrate
    all read a uniform event stream.
    """
    result = []
    for e in events:
        # Already legacy format — ensure occurred_at exists
        if "event" in e:
            if "occurred_at" not in e:
                e = dict(e)
                e["occurred_at"] = e.get("timestamp", "")
            result.append(e)
            continue

        # v2 format: {timestamp, field, from, to, actor, record_schema_version, ...}
        if "field" not in e:
            result.append(e)  # unknown — pass through
            continue

        ts = e.get("timestamp", "")
        field = e.get("field", "")
        to_val = str(e.get("to", ""))
        from_val = str(e.get("from", ""))
        sid = e.get("source_id", "")

        event_type = None
        extra = {}

        # reading_status: map to reading-level events
        if field == "reading_status":
            event_type = V2_FIELD_EVENT_MAP.get("reading_status", {}).get(to_val)
        # one-shot status milestones
        elif field in V2_FIELD_TO_EVENT:
            event_type = V2_FIELD_TO_EVENT[field].get(to_val)
        # research_value
        elif field == "research_value":
            event_type = "research_value_set"
            try:
                extra["value"] = int(to_val)
            except (ValueError, TypeError):
                pass

        # Unmapped field — generic status_update (still visible in timeline)
        if event_type is None:
            event_type = "status_updated"
            extra["changed_field"] = field
            extra["changed_to"] = to_val
            extra["changed_from"] = from_val

        normalized = {
            "event_id": e.get("event_id") or generate_event_id(),
            "occurred_at": ts,
            "source_id": sid,
            "event": event_type,
            "_v2_source": True,
        }
        if e.get("voided"):
            normalized["voided"] = True
        normalized.update(extra)
        result.append(normalized)

    return result


# ── Active events ───────────────────────────────────────────

def visible_history(events):
    """Remove revoked events without changing legacy and plugin envelope names."""
    voided = {e["target_event_id"] for e in events
              if e.get("event") == "event_voided" and not e.get("voided") and e.get("target_event_id")}
    return [e for e in events if e.get("event_id") not in voided and not e.get("voided")]


def active_events(events):
    return normalize_events(visible_history(events))


# ── State computation ───────────────────────────────────────

def build_source_states(active, registry):
    """Returns dict: source_id -> computed state (merged registry + events)."""
    states = defaultdict(lambda: {
        "reading_level": 0, "research_value": 0, "badges": set(),
        "last_read_date": None, "wiki_event_pages": [],
        "dates": [], "events_by_date": defaultdict(list),
    })

    for e in active:
        sid = e.get("source_id", "")
        if not sid:
            continue
        s = states[sid]
        date = (e.get("occurred_at", "") or "")[:10]
        ev = e.get("event", "")

        if ev in READING_LEVEL_MAP:
            s["reading_level"] = max(s["reading_level"], READING_LEVEL_MAP[ev])
        elif ev == "reread":
            lv = e.get("level", 0)
            if isinstance(lv, (int, float)):
                s["reading_level"] = max(s["reading_level"], int(lv))
        elif ev == "research_value_set":
            s["research_value"] = max(0, min(5, int(e.get("value", 0))))
        elif ev == "wiki_updated":
            s["wiki_event_pages"].extend(e.get("pages", []))
            s["badges"].add("wiki_updated")  # fixed: badge was never added
        elif ev in BADGE_EVENTS:
            s["badges"].add(ev)

        if date:
            s["last_read_date"] = max(s["last_read_date"] or "", date)
            s["dates"].append(date)
            s["events_by_date"][date].append(e)

    # Deduplicate wiki pages
    for s in states.values():
        s["wiki_event_pages"] = list(dict.fromkeys(s["wiki_event_pages"]))

    for sid in registry:
        states[sid]  # populate empty registered states through the same factory
    return dict(states)
