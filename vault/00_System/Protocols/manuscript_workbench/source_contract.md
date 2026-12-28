# Manuscript Authoring Source Contract

## Vault-local by default

The shared policy and CLI live in [research_projects.md](../research_projects.md).
Only a named, independently approved source can be previewed. Normal manuscript
init/check/snapshot/compare and reading routes do not probe external repositories.
The legacy summary excludes uncommitted content. For an explicit request for
working documents, code, configuration, data or run products, use ONLY the
independent research_inspection.md grant. No credentials, research-side writes,
execution or fallback to raw shell reads under either mode.
Preserve the denial of runtime directories, _drafts and the D: temporary root.
An existing ignored local_sources.json is a constraint, not read authorization.

## view-research-project

Follow [the shared read-only interface](../research_projects.md) for an explicit request
to inspect a named project's research progress, design or reported findings. Use only
`research_projects.py preview-refresh --view-only`, never raw Git, a direct file read,
or a refresh as fallback. Return cited context in chat, not edits or snapshot approval.
Keep project reports distinct from literature evidence and the researcher's conclusions.


External sources must be registered locally. Context alone never supports a result claim.

## Drift and Refresh

During an authorized preview, stop on a mismatched or changing HEAD. Never
mix commits. Outside of that operation, do not poll for drift or imply freshness.
Snapshots can flag affected claims for revalidation but cannot move manuscript
pins, alter prior versions, or approve results. Re-evaluate claims separately.

## User-Deferred Sources

An allowlisted source may be excluded from the current writing round without
deleting its history:

```text
python manuscript_workspace.py defer-source --project-id <id> --source <name> --reason <text> --confirm-user
```

- The pinned commit, dirty summary, and old references remain recorded.
- The source is not read, refreshed, or checked for HEAD drift while deferred.
- Claims that cite it become `needs_revalidation` and cannot support current prose.
- Result blocking remains an independent workspace rule; it must not depend on
  a deferred project claim.
- Resuming requires explicit `resume-source`; affected claims remain under
  review until the user revalidates them.
