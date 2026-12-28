"""Small registered paper; no link to the actual library."""
import json
from pathlib import Path

from wiki_core.io import sha256_file

def paper(root: Path, sid: str, *, english=False):
    def write(path, data):
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("---\n" + json.dumps(data) + "\n---\n", encoding="utf-8")
        return file

    note = f"04_Source_Notes/Reading_Notes/{sid}.md"
    converted = f"03_Raw_Sources/Converted/Papers/{sid}_zh.md"
    aid = f"03_Raw_Sources/Converted/Translations/{sid}_zh.md"
    info = dict(source_id=sid, conversion_status="checked", conversion_quality="A")
    text = write(converted, dict(**info, language="en" if english else "zh", source_role="primary_evidence"))
    write(aid, dict(source_id=sid, source_role="reading_aid", translation_quality="acceptable",
                    authoritative_source=converted, authoritative_source_sha256=sha256_file(text)))
    rec = dict(**info, record_schema_version=1, registry_ref=sid, registry_status="linked",
               reading_note_status="present", reading_note=note, converted_file=converted,
               translation_status="draft", translation_file=aid)
    write(f"_meta/literature_records/{sid}.md", rec)
    (root / "_meta/source_registry.yml").write_text(json.dumps({"sources": {sid: {
        "source_id": sid, "converted_file": converted}}}), encoding="utf-8")
    return write(note, {"source_id":sid}), rec
