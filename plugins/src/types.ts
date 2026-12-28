export interface LiteratureRecord {
  type: "literature_progress";
  record_schema_version: number;

  source_id: string;
  registry_ref: string | null;
  registry_status: "linked" | "missing" | "provisional";
  metadata_status: "verified" | "partial" | "inferred";

  title: string;
  authors: string[];
  year: number | null;
  source_type: string;
  priority: "none" | "low" | "medium" | "high";
  workflow_mode?: string;
  ingest_mode?: string;
  venue?: string;
  venue_tier?: number | null;
  sci_quartile?: string | null;
  zh_title?: string;

  raw_status: "unknown" | "present" | "missing" | "external";
  conversion_status: "not_started" | "converted" | "checked" | "failed";
  conversion_quality: "unchecked" | "A" | "B" | "C" | "D";
  translation_status: "not_started" | "draft" | "checked" | "revised";
  reading_status: "unread" | "abstract" | "skimmed" | "methods" | "full";
  reading_note_status: "missing" | "present" | "revised";
  deep_read_status: "not_started" | "in_progress" | "completed" | "needs_revision";
  audit_status: "not_started" | "pending" | "completed" | "needs_revision";
  source_note_status: "missing" | "draft" | "completed";
  wiki_status: "not_ingested" | "candidate" | "partially_ingested" | "ingested";

  raw_file: string | null;
  converted_file: string | null;
  translation_file: string | null;
  reading_note: string | null;
  audit_report: string | null;
  source_note: string | null;
  wiki_pages: string[];

  added_date: string | null;
  converted_date: string | null;
  translation_date: string | null;
  reading_note_date: string | null;
  deep_read_date: string | null;
  audit_date: string | null;
  source_note_date: string | null;
  wiki_ingested_date: string | null;

  next_action: string | null;
  last_updated: string;

  _record_path?: string;
  checkpoint?: Checkpoint;
  warning?: string;
}

export const SUPPORTED_SCHEMA_VERSION = 1;

/** Compatibility alias. Personal changes are limited to two named fields. */
export type MutableLiteratureRecord = LiteratureRecord & { [key: string]: unknown };

export interface Checkpoint {
  schema_version?: number;
  source_id?: string;
  phase: string;
  current_chapter?: string;
  next_chapter?: string;
  updated_at?: string;
  awaiting_user?: boolean;
  paused?: boolean;
  parent_context?: { project_id: string; line_id: string; evidence_need?: string };
}

export type Language = "zh" | "en";
export type Paper = MutableLiteratureRecord;
export type Activity = { source_id: string; date: string; event: string };
export type PersonalField = "priority" | "reading_status";
export type Page = "home" | "daily" | "all" | "stats" | "knowledge" | "projects" | "writing" | "settings";
