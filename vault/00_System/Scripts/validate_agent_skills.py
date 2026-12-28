#!/usr/bin/env python3
"""Validate Claude/Codex project skill parity against the shared workflow registry."""

from __future__ import annotations

import argparse
import re
import sys
import yaml
from wiki_core.workflows import contract, registry, manuscript_routes
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CLAUDE_ROOT = PROJECT_ROOT / ".claude" / "skills"
CODEX_ROOT = PROJECT_ROOT / ".agents" / "skills"

EXPECTED = set(registry(PROJECT_ROOT))

DOCS_REQUIRING_CODEX_PATH = (
    PROJECT_ROOT / "AGENTS.md",
    PROJECT_ROOT / "CLAUDE.md",
    PROJECT_ROOT / ".skills" / "README.md",
    PROJECT_ROOT / "PROJECT_MANUAL.md",
    PROJECT_ROOT / "00_System" / "Protocols" / "user_manual.md",
)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"not UTF-8: {path}") from exc


def frontmatter_keys(text: str) -> set[str]:
    if not text.startswith("---\n"):
        return set()
    end = text.find("\n---\n", 4)
    if end < 0:
        return set()
    keys: set[str] = set()
    for line in text[4:end].splitlines():
        if line and not line[0].isspace() and ":" in line:
            keys.add(line.split(":", 1)[0].strip())
    return keys


def frontmatter_name(text: str) -> str | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None
    match = re.search(r"(?m)^name:\s*([^\n]+)$", text[4:end])
    return match.group(1).strip().strip("\"'") if match else None


def skill_names(root: Path) -> set[str]:
    if not root.is_dir():
        return set()
    return {p.name for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()}


def validate() -> list[str]:
    errors: list[str] = []
    claude_names = skill_names(CLAUDE_ROOT)
    codex_names = skill_names(CODEX_ROOT)

    if claude_names != EXPECTED:
        errors.append(
            f"Claude skill set mismatch: expected={sorted(EXPECTED)} actual={sorted(claude_names)}"
        )
    if codex_names != EXPECTED:
        errors.append(
            f"Codex skill set mismatch: expected={sorted(EXPECTED)} actual={sorted(codex_names)}"
        )
    if claude_names != codex_names:
        errors.append("Claude/Codex skill names are not in parity")

    for name in sorted(EXPECTED & codex_names):
        skill_path = CODEX_ROOT / name / "SKILL.md"
        text = read_text(skill_path)
        keys = frontmatter_keys(text)
        if keys != {"name", "description"}:
            errors.append(f"{skill_path}: Codex frontmatter keys must be name+description, got {sorted(keys)}")
        if frontmatter_name(text) != name:
            errors.append(f"{skill_path}: frontmatter name does not match directory")
        config_path = CODEX_ROOT / name / "agents" / "openai.yaml"
        if not config_path.is_file():
            errors.append(f"{config_path}: missing")
            continue
        config = read_text(config_path)
        required_patterns = (
            r"(?m)^interface:\s*$",
            r"(?m)^\s+display_name:\s*\".+\"\s*$",
            r"(?m)^\s+short_description:\s*\".+\"\s*$",
            rf"(?m)^\s+default_prompt:\s*\"[^\"]*\${re.escape(name)}[^\"]*\"\s*$",
            r"(?m)^policy:\s*$",
            r"(?m)^\s+allow_implicit_invocation:\s*true\s*$",
        )
        for pattern in required_patterns:
            if not re.search(pattern, config):
                errors.append(f"{config_path}: missing or invalid pattern {pattern}")
        short_match = re.search(
            r'(?m)^\s+short_description:\s*"([^"]+)"\s*$', config
        )
        if short_match and not 25 <= len(short_match.group(1)) <= 64:
            errors.append(
                f"{config_path}: short_description must be 25-64 characters"
            )

    for name in sorted(EXPECTED & claude_names & codex_names):
        try:
            for client in (".agents", ".claude"):
                contract(PROJECT_ROOT, client, name)
        except (OSError, KeyError, ValueError, IndexError, yaml.YAMLError) as exc:
            errors.append(str(exc))

    try:
        manuscript_routes(PROJECT_ROOT)
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError) as exc:
        errors.append(f"manuscript route contract: {exc}")

    for path in DOCS_REQUIRING_CODEX_PATH:
        if not path.is_file():
            errors.append(f"documentation missing: {path}")
            continue
        if ".agents/skills/" not in read_text(path):
            errors.append(f"{path}: does not document .agents/skills/")

    collaboration = PROJECT_ROOT / "AI_COLLABORATION.md"
    if not collaboration.is_file():
        errors.append("AI_COLLABORATION.md missing")
    else:
        text = read_text(collaboration)
        for marker in (
            "File-Range Lock", "Quality, Health, and Review",
            "Codex Translation and Visual Review", ".ai-lock.json",
            "wiki-lint", "wiki-maintenance",
        ):
            if marker not in text:
                errors.append(f"AI_COLLABORATION.md missing {marker!r}")
        for forbidden in ("request-review", "review_pass", "needs_fix"):
            if forbidden in text:
                errors.append(
                    f"AI_COLLABORATION.md must not couple writer locking to {forbidden!r}"
                )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate and return non-zero on drift")
    parser.parse_args()

    errors = validate()
    if errors:
        print("Agent skill validation: FAIL")
        for error in errors:
            print(f"  [ERROR] {error}")
        return 1

    print("Agent skill validation: OK")
    print(f"  Claude skills: {len(EXPECTED)}")
    print(f"  Codex skills: {len(EXPECTED)}")
    print("  Codex metadata and collaboration contract: valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
