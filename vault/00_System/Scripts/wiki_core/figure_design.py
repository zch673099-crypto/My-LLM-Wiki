"""Decision aids, not natural-language inference or permission to read input files."""

import math
import re
from .figures import CRAFT2_CHARTS, label
from .research_reader import require

# Main, alternative, counterexample. The skill handles unimplemented specialist families.
CHOICES = {
    "comparison": ("paired", "paired", "box", "group means discard within-unit changes"),
    "distribution": ("box", "box", "violin", "a mean alone hides dispersion"),
    "composition": (
        "composition",
        "stacked shares",
        "small multiples",
        "unverified totals are not parts",
    ),
    "relationship": ("scatter", "scatter", "density", "lines imply an order"),
    "trend": ("series", "series", "interval", "bars conceal continuity and gaps"),
    "spatial": ("map", "locator map", "spatial residuals", "row order is not geography"),
    "network": ("network", "network", "flow matrix", "co-occurrence is not a flow"),
    "uncertainty": ("interval", "interval", "box", "stars hide effect sizes"),
    "concept": (
        "schematic",
        "schematic",
        "layered diagram",
        "a sketch cannot demonstrate an effect",
    ),
}
DEFAULTS = {
    "paired": "comparison",
    "box": "distribution",
    "violin": "distribution",
    "density": "relationship",
    "heatmap": "comparison",
    "qualification": "comparison",
}
DEFAULTS.update({row[0]: key for key, row in CHOICES.items()})
DEFAULTS["stacked"] = "composition"


def engine(spec):
    version = spec.get("craft", 1)
    require(type(version) is int and version in (1, 2), "unsupported figure recipe")
    if "renderer" in spec:
        require(version == 2 and spec["renderer"] == "matplotlib", "unsupported figure renderer")
        return "wiki-mpl-1"
    return "wiki-svg-" + str(version)


def validate(spec):
    if engine(spec) == "wiki-mpl-1":
        from .figure_matplotlib import validate as validate_mpl
        validate_mpl(spec)
    else:
        require("align_x" not in spec and not any(
            {"overlay", "bars", "calendar", "step"} & p.keys() for p in spec["panels"]
        ), "these fields require the matplotlib renderer")
    if engine(spec) == "wiki-svg-1":
        require(
            "inputs" not in spec and not any("source" in p for p in spec["panels"]),
            "panel sources require craft 2",
        )
        return
    style = spec.get("style", {})
    colours = style.get("colours", {})
    require(
        isinstance(colours, dict)
        and len(colours) <= 6
        and all(label(k, 32) and re.fullmatch("#[0-9a-fA-F]{6}", v) for k, v in colours.items()),
        "use up to six semantic hex colours",
    )
    require(
        len(set(c.lower() for c in colours.values())) == len(colours), "duplicate semantic colour"
    )
    for key in ("width_mm", "height_mm"):
        if key in style:
            require(60 <= style[key] <= 340, "invalid placement")
    design = spec.get("design", {})
    for key in ("position", "message", "counterevidence"):
        label(design[key], 500)
    require(
        set(colours) == {p["semantic"] for p in spec["panels"] if "semantic" in p},
        "legend must describe the visible series only",
    )
    by_id = {p["id"]: p for p in spec["panels"]}
    for p in spec["panels"]:
        kind = p["kind"]
        require(p.get("intent", DEFAULTS[kind]) in CHOICES, "unknown intent")
        if kind == "schematic":
            require("source" not in p)
            continue
        for key in ("mark", "comparison", "resolution"):
            label(p[key], 160)
        if "ylabel" in p:
            label(p["ylabel"], 40)
        if "zoom" in p:
            parent = by_id.get(p.get("overview"))
            require(
                kind == "scatter"
                and parent
                and parent is not p
                and "zoom" not in parent
                and "group" not in p
                and "reference" not in p
                and all(
                    p.get(k) == parent.get(k)
                    for k in ("source", "x", "y", "x_unit", "unit", "kind")
                )
                and len(p["zoom"]) == 4
                and all(math.isfinite(n) for n in p["zoom"])
                and p["zoom"][0] < p["zoom"][1]
                and p["zoom"][2] < p["zoom"][3],
                "zoom requires matching overview and finite x/y limits",
            )
        if "semantic" in p:
            require(
                p["semantic"] in colours and kind in {"scatter", "series", "interval", "density"},
                "semantic colour requires a compatible panel",
            )
        if "group" in p:
            label(p["group"], 32)
        if kind == "heatmap":
            require(p.get("palette", "signed") in {"signed", "sequential"})
            require(
                p.get("scale") in {"shared", "local"} and (p["scale"] == "local" or p.get("group")),
                "declare matrix scale and group",
            )
        if kind == "density":
            bins = p.get("bins")
            require(
                isinstance(bins, list)
                and len(bins) == 2
                and all(type(b) is int and 2 <= b <= 80 for b in bins),
                "declare data bins",
            )
        if kind == "paired":
            require(p["x_unit"] == p["unit"], "incompatible paired units")
        if "reference" in p:
            require(
                kind in {"series", "scatter", "interval"}
                and (
                    (
                        p["reference"] == "identity"
                        and kind == "scatter"
                        and p["unit"] == p["x_unit"]
                    )
                    or isinstance(p["reference"], (int, float))
                    and math.isfinite(p["reference"])
                ),
                "invalid reference",
            )
        if "whiskers" in p:
            require(kind == "box" and p["whiskers"] in {"range", "tukey"})
    if "journal" in style:
        j = style["journal"]
        require(
            j["source"].startswith("https://")
            and re.fullmatch(r"\d{4}-\d\d-\d\d", j["checked"])
            and 0 < j["min_pt"] <= j["max_pt"]
            and j["max_mb"] > 0
            and j["width_mm"] > 0
            and j["height_mm"] > 0
            and j["min_dpi"] > 0,
            "journal requires dated dimensions, type, resolution and file limits",
        )


def shortlist(question, intent, paired=False, group_n=None):
    """Pre-recipe decision. Inputs are declared design facts, never inferred from a file name."""
    require(intent in CHOICES and question, "provide the question and communication intent")
    require(group_n is None or group_n > 0, "expected positive group size")
    panel = {"intent": intent, "id": "a", "group_n": group_n, "pair": paired}
    result = design(
        {
            "question": label(question, 500),
            "panels": [panel],
            "limitations": "Proposed comparison only; no data or evidence checked.",
        }
    )
    result["next"] = ["mark", "comparison", "resolution", "reference", "counterevidence"]
    return result


def design(spec):
    panels = []
    for p in spec["panels"]:
        kind = p.get("kind")
        intent = p.get("intent", DEFAULTS.get(kind))
        _, main, alt, reason = CHOICES[intent]
        if kind == "stacked":
            main = "stacked"
        warnings = []
        if kind in {"heatmap", "qualification"} and intent == "comparison":
            main, alt, reason = kind, "aligned points", "averages hide cells and failures"
        if intent == "comparison" and not p.get("pair") and main == "paired":
            main, alt, reason = "box", "aligned points", "pairing unverified; avoid connected pairs"
        if intent == "uncertainty" and not p.get("definition"):
            warnings.append("interval needs a stated definition and valid bounds")
        if p.get("scale") == "local":
            warnings.append("pattern only; cannot compare magnitudes by colour")
        n = p.get("group_n")
        if n and n < 20 and intent == "distribution":
            main, alt, reason = (
                "individual points",
                "box",
                "avoid unstable smoothing in a small group",
            )
            warnings.append("show points only if disclosure is permitted")
        if n and n > 5000 and intent == "relationship":
            main, alt, reason = (
                "density",
                "scatter",
                "inspect overplotting before using individual marks",
            )
        if kind and kind not in (main, alt):
            warnings.append("explain departure from default or request a specialist design")
        if kind == "violin":
            warnings.append("check group n before interpreting smoothed shape")
        if kind == "series" and p.get("intent") == "relationship":
            warnings.append("avoid joining unordered points")
        panels.append(
            dict(
                panel=p["id"],
                intent=intent,
                selected=kind,
                candidates=[main, alt],
                directly_supported=[v for v in (main, alt) if v in CRAFT2_CHARTS],
                avoid=reason,
                warnings=warnings,
                encoding={
                    k: p[k]
                    for k in (
                        "mark",
                        "comparison",
                        "resolution",
                        "reference",
                        "scale",
                        "group",
                        "semantic",
                        "x",
                        "y",
                        "bins",
                    )
                    if k in p
                },
            )
        )
    return {
        "external_read": False,
        "question": spec["question"],
        "design": spec.get("design", {}),
        "limitations": spec["limitations"],
        "panels": panels,
        "data_verified": False,
    }


def review_set(items):
    colours, quantities, issues, narrative = {}, {}, [], []
    for aid, spec in items.items():
        validate(spec)
        narrative.append([aid, spec["caption"]])
        for role, code in spec.get("style", {}).get("colours", {}).items():
            if colours.setdefault(role, code.lower()) != code.lower():
                issues.append([aid, "colour", role])
        for p in spec["panels"]:
            if "semantic" in p:
                key = (p["semantic"], p["y"])
                if quantities.setdefault(key, p["unit"]) != p["unit"]:
                    issues.append([aid, "unit", *key])
        if sum(f["question"] == spec["question"] for f in items.values()) > 1:
            issues.append([aid, "check duplicated question"])
    return dict(
        external_read=False,
        captions=narrative,
        issues=issues,
        status="REVIEW" if issues else "UNVERIFIED" if not items else "PASS",
        manual=["caption argument", "claim and counterevidence", "visual reading"],
    )
