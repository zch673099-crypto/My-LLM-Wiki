# AI Collaboration Protocol

> Project-local coordination rules for Claude Code, Codex, and other coding agents working in My_LLM_Wiki.

## Purpose

This protocol prevents agents from overwriting each other while keeping routine
knowledge work lightweight. It applies only inside this repository and does not
change user-level Claude, Codex, VS Code, or other-project settings.

## Roles

- **Executor**: the only agent allowed to write for the active task.
- **User**: owns scientific direction, evidence acceptance, Wiki writeback, file
  replacement, and Git commit decisions.

Claude Code and Codex are peer executors. Both may run all nine project skills.
No permanent code-versus-writing division is imposed.

## Preflight

Before a write task:

1. Read `AGENTS.md`, this file, `.ai-working.md`, and `git status --short`.
2. Inventory pre-existing changes. Do not revert or absorb them.
3. Acquire the machine lock with `agent_lock.py acquire`; declare exact
   `allowed_paths` and explicitly claim any pre-existing dirty target.
4. Stop if another agent is active, or if an allowed path overlaps an
   unexplained pre-existing change.
5. Preserve the returned owner token and run `verify-paths` before completion.

Read-only work does not acquire the lock.

## File-Range Lock

`.ai-lock.json` is the atomic machine lock and is intentionally gitignored.
It is created with exclusive-create semantics. `.ai-working.md` is only its
human-readable projection; editing that Markdown file never acquires a lock.
`.ai-working.example.md` is the tracked template.

Allowed states:

```text
idle            no writer
active          one executor may write only allowed_paths
handoff         current executor stopped; named agent may take over
```

Rules:

- Only one writer at a time.
- Every mutation, heartbeat, handoff, resume, verification, and release requires
  the current owner token. The token is never written to the Markdown projection.
- Unrelated dirty files may coexist when listed under `preexisting_changes`.
- A dirty target must be explicitly supplied through `--claim-existing`.
- New unrelated changes discovered during execution are not claimed.
- A handoff records `handoff_to` and `handoff_reason`; the original executor
  stops writing before the next agent starts.
- Final release returns the lock to `idle`.
- PID is diagnostic only. A missing process never permits automatic takeover.
- Recovery requires the exact task ID and explicit user confirmation.
- The lock does not evaluate scientific quality, Wiki health, test results, or
  review status. It only prevents concurrent writers and enforces path scope.

Canonical commands:

```powershell
python 00_System/Scripts/agent_lock.py status --json
python 00_System/Scripts/agent_lock.py acquire --task-id <id> --agent <agent> `
  --allow-path <path> [--claim-existing <path>]
python 00_System/Scripts/agent_lock.py heartbeat --owner-token <token>
python 00_System/Scripts/agent_lock.py extend --owner-token <token> --allow-path <path>
python 00_System/Scripts/agent_lock.py verify-paths --owner-token <token>
python 00_System/Scripts/agent_lock.py release --owner-token <token>
```

## Quality, Health, and Review

Coordination and quality control are separate systems:

- `agent_lock.py` only answers who may write and which paths may change.
- `wiki-lint` owns Wiki structural and evidence-health reporting.
- `wiki-maintenance` orchestrates repository health checks on demand or on a schedule chosen by the user.
- `deep_read_guard.py`, `translate_verify.py`, `paper-ingest`, and
  `paper-note-audit` own their workflow-specific gates.
- User confirmation remains mandatory where the relevant Skill requires it.
- A user-requested peer review is read-only and does not change lock state.

Read-only work does not acquire the lock. Every write task uses the same lock
flow regardless of size: acquire, write within scope, verify paths, then
release. Git add/commit, destructive Git commands, dependency installation,
and raw-file mutation still require explicit user authorization.

## Skill and Evidence Rules

- Claude skills live in `.claude/skills/`; Codex skills live in
  `.agents/skills/`. They share scripts and protocols in `00_System/`.
- Paper workflows use the common Handoff Packet.
- English or original-language Converted text is authoritative. Chinese
  translation is a `reading_aid`, not final evidence.
- `daily-papers`, `wiki-lint`, and `wiki-maintenance` remain report-only.
- Deep Read remains chapter-gated. File archival does not authorize advancing.
- Wiki writeback and replacement of a formal translation require user
  confirmation.

## Codex Translation and Visual Review

Codex may run the complete lean LTC translation flow in its current session.
It must not spawn Claude CLI or create Claude Code conversations.

For visual QA, Codex may inspect extracted images and rendered PDF pages itself.
It checks caption identity, crop completeness, readability, surrounding page
noise, and placement in source order. Clear unchanged audited images may be
reused. Ambiguous items are shown to the user; they are not handed to Claude
Code by default.

## Completion and Handoff

Every write task reports:

```yaml
task_id:
executor:
changed_files:
validation:
unresolved:
lock_status:
recommended_next_action:
```

Important workflow decisions are appended to `log.md`. Do not create a second
research-journal system for routine Wiki maintenance.

## Encoding and Git

- Read and write project text as UTF-8.
- Do not copy terminal mojibake into source files.
- Review `git diff --check`, focused diffs, and relevant tests before claiming
  completion.
- Never commit, amend, merge, rebase, reset, or force-push without explicit user
  instruction.


Use a local Git root belonging to this vault. Never publish the user vault. No remote is needed. If not configured, offer a read-only answer. Run wiki.py doctor before enabling AI writes. Access to an AI client does not imply consent to transmit a source. One writer, one approved set of paths. Never edit the active working copy directly.
