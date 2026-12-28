"""Resolve a client entry into the same workflow contract. No file mutations."""
from dataclasses import dataclass
from pathlib import Path
import re

import yaml


def registry(root: Path) -> dict:
    path = root / "00_System/Protocols/workflow_registry.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data["version"] != 1 or not data["workflows"]:
        raise ValueError("Unsupported or empty workflow registry")
    return data["workflows"]


def contract(root: Path, client: str, skill: str) -> dict:
    policy = registry(root)[skill]
    if client not in {".agents", ".claude"} or not re.fullmatch(r"[a-z0-9-]+", skill):
        raise ValueError("Unknown client or skill")
    entry = root / client / "skills" / skill / "SKILL.md"
    text = entry.read_text(encoding="utf-8")
    meta = yaml.safe_load(text.split("---\n", 2)[1])
    reference = Path("00_System/Protocols") / policy["protocol"]
    if (meta.get("name") != skill or not meta.get("description")
            or reference.as_posix() not in text or "workflow_registry.yml" not in text
            or not (root / reference).resolve().is_relative_to((root / "00_System/Protocols").resolve())
            or not (root / reference).is_file()):
        raise ValueError(f"{entry}: workflow identity or reference mismatch")
    if policy["gate"] == "report":
        if any(t in ("Edit", "Write") for t in meta.get("allowed-tools", [])) or "只读" not in text:
            raise ValueError(f"{entry}: report-only contract broken")
    elif "AI_COLLABORATION.md" not in text:
        raise ValueError(f"{entry}: no writer contract")
    return policy


@dataclass(frozen=True)
class Scope:
    source: str
    revision: str
    operation: str
    target: str
    phase: str


def manuscript_routes(root: Path):
    directory = root / "00_System/Protocols/manuscript_workbench"
    routes = yaml.safe_load((directory / "routes.yml").read_text(encoding="utf-8"))
    order, rules = routes["priority"], routes["routes"]
    if (routes["schema_version"] != 1 or not rules or len(order) != len(set(order))
            or set(order) != set(rules)):
        raise ValueError("inconsistent manuscript routes")
    aliases = set()
    for name in order:
        rule = rules[name]
        refs = rule["references"]
        if not refs or refs[0] != "core_boundaries" or not rule["examples"]:
            raise ValueError(f"missing entry contract: {name}")
        for ref in refs:
            if not re.fullmatch("[a-z_]+", ref) or not (directory / f"{ref}.md").is_file():
                raise ValueError(f"{name}: missing reference {ref}")
        for example in rule["examples"]:
            if example in aliases or not example.strip():
                raise ValueError(f"ambiguous manuscript trigger: {example}")
            aliases.add(example)
    return {name: rules[name] for name in order}


def manuscript_command(root: Path, text: str, rules=None):
    """A standalone command with an optional opaque scope; never parse its payload as actions."""
    rules = rules or manuscript_routes(root)
    # A long research question is read-only. Never loosen the capture command.
    for alias in rules["research-feedback"]["examples"]:
        head, sep, body = text.strip().partition(alias)
        if sep and not head and body.startswith((":", "：", "，", ",", "\n", "\r\n")):
            return "research-feedback", body[1:].strip()
    match = re.fullmatch(r"([^:：\r\n]+)(?:[:：](.+))?", text.strip())
    if not match:
        return None
    head, scope = match[1].strip(), (match[2] or "").strip()
    for name, rule in rules.items():
        if rule.get("command_only") and head in rule["examples"]:
            if name == "dialogue-archive" and scope and not re.fullmatch(
                r"从.{1,250}开始", scope
            ):
                return None
            return name, scope
    return None


def manuscript_intents(root: Path, client: str, text: str):
    """Suggest only the minimum protocol set. A match is never authorization."""
    if contract(root, client, "manuscript-authoring")["gate"] != "manuscript":
        raise ValueError("invalid manuscript gate")
    rules = manuscript_routes(root)
    command = manuscript_command(root, text, rules)
    if command:
        name, _ = command
        return [(name, tuple(rules[name]["references"]))]
    if any(alias in text for rule in rules.values() if rule.get("command_only")
           for alias in rule["examples"]):
        return []  # ambiguous mention, quotation, negation or mixed request
    return [(route, tuple(spec["references"])) for route, spec in rules.items()
            if not spec.get("command_only")
            and (text == route or any(trigger in text for trigger in spec["examples"]))]


def manuscript_route(root: Path, client: str, text: str):
    return next(iter(manuscript_intents(root, client, text)), None)


def decision(policy: dict, request: Scope, approvals=(), *, read_only=False,
             explicit=False, report_presented=False) -> str:
    """Return a gate, not a grant of filesystem permissions."""
    gate = policy["gate"]
    if read_only or gate == "report":
        return "report"
    if not all(v.strip() for v in vars(request).values()):
        return "incomplete"
    if gate == "audit":
        if request.operation != "annotate" or not explicit or not report_presented:
            return "report"
        return "scoped_append"
    if request.operation in {"delete", "commit", "publish_external", "payment", "external_write",
                             "external_run", "send_raw", "upload", "unseal"}:
        return "outside_workflow"
    if gate == "manuscript" and request.operation in {
            "inspect", "profile-data", "figure-render", "result-accept", "result-revoke", "verify-inputs",
            "dialogue-archive"}:
        if not explicit:
            return "confirm"
        return "verify_local_grant" if request in approvals else "confirm"
    if gate not in {"chapter", "plan", "publish", "route", "manuscript"}:
        raise ValueError(f"Unknown gate {gate}")
    return "approved_scope" if request in approvals else "confirm"
