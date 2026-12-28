"""Small shared primitives for local files. Importing never discovers or changes a vault."""
from __future__ import annotations

from pathlib import Path

import yaml

from .files import (atomic_write, compute_sha256, local_path, replace_local, sha256_file,
                    write_json, write_text)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key {key!r}")
        result[key] = value
    return result


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        return unique_pairs(self.construct_pairs(node, deep=deep))


def mapping(text: str) -> dict:
    try:
        result = yaml.load(text, Loader=StrictLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML at {getattr(exc, 'problem_mark', None)}") from exc
    if not isinstance(result, dict):
        raise ValueError("Expected a YAML mapping")
    return result


def frontmatter(path: Path, *, required=False) -> dict:
    if not required and not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig") as stream:
        if stream.readline().rstrip() == "---":
            lines = []
            for line in stream:
                if line.rstrip() == "---":
                    return mapping("".join(lines))
                lines.append(line)
    if required:
        raise ValueError(f"Missing frontmatter: {path.name}")
    return {}


def sources(path: Path) -> dict:
    return mapping(path.read_text(encoding="utf-8-sig"))["sources"] if path.is_file() else {}
