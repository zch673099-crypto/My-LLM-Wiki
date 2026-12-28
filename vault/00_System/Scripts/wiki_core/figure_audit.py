"""Read back landed artwork. No network, source traversal, or automatic scientific approval."""

from itertools import combinations

from .figures import WIDTHS


def luminance(hex_colour):
    c = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(
        w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        for v, w in zip(c, (0.2126, 0.7152, 0.0722))
    )


def audit(spec, pdf):
    import fitz

    issues = []

    def flag(level, message):
        issues.append({"severity": level, "fix": message})

    style = spec.get("style", {})
    journal = style.get("journal", {})
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        page = doc[0]
        w, h = [round(v * 25.4 / 72, 3) for v in (page.rect.width, page.rect.height)]
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
            if span["text"].strip()
        ]
        fonts = {
            f[3]: bool(doc.extract_font(f[0])[3]) and f[2] != "Type3" for f in page.get_fonts()
        }
        sizes = sorted({round(s["size"], 2) for s in spans})
        if not sizes or not fonts or not all(fonts.values()) or page.get_images():
            flag("Critical", "restore embedded live type and vector marks")
        if sizes and (sizes[0] < journal.get("min_pt", 7) or sizes[-1] > journal.get("max_pt", 11)):
            flag("Major", "adjust landed type size or split panels")
        if any(
            "\ufffd" in s["text"] or not page.rect.contains(fitz.Rect(s["bbox"])) for s in spans
        ):
            flag("Major", "check clipped or missing glyphs")
        boxes = sorted((fitz.Rect(s["bbox"]) for s in spans), key=lambda r: r.y0)
        for i, a in enumerate(boxes):
            hit = False
            for b in boxes[i + 1 :]:
                if b.y0 >= a.y1:
                    break
                if (a & b).get_area() > 0.24 * min(a.get_area(), b.get_area()):
                    hit = True
                    break
            if hit:
                flag(
                    "Major", "inspect possible text collision at " + str(tuple(round(v) for v in a))
                )
                break
        strokes = [d["width"] for d in page.get_drawings() if d.get("width")]
        if strokes and min(strokes) < 0.2:
            flag("Minor", "inspect hairline strokes")
    target = journal.get("width_mm", style.get("width_mm", WIDTHS[style.get("width", "double")]))
    if abs(w - target) > 0.05 or h > journal.get("height_mm", 350):
        flag("Major", "adapt final placement dimensions")
    if len(pdf) > journal.get("max_mb", 128) * 1000000 or style.get("dpi", 300) < journal.get(
        "min_dpi", 300
    ):
        flag("Major", "check PDF file limit and raster export DPI")
    colours = {k: luminance(v) for k, v in style.get("colours", {}).items()}
    if any((1.05 / (v + 0.05)) < 3 for v in colours.values()):
        flag("Major", "increase mark contrast against white")
    if any(abs(a - b) < 0.06 for a, b in combinations(colours.values(), 2)):
        flag("Minor", "check greyscale; use direct labels, shape or dash")
    if not journal:
        flag("Unverified", "verify current journal rules before submission")
    if spec.get("craft", 1) == 1:
        flag("Unverified", "legacy design: check panel scales and layout-dependent bins")
    for p in spec["panels"]:
        if p.get("scale") == "local":
            flag("Major", "panel " + p["id"] + ": local scale; compare pattern only")
        if p["kind"] == "interval" and p["interval"] not in spec["caption"]:
            flag("Minor", "check interval definition in caption")
        if p["kind"] == "scatter" and "reference" not in p:
            flag("Minor", "consider a justified reference line")
    issues.sort(key=lambda i: ["Critical", "Major", "Minor", "Unverified"].index(i["severity"]))
    return dict(
        status=(
            "REVIEW"
            if any(i["severity"] in {"Critical", "Major"} for i in issues)
            else "UNVERIFIED" if not journal else "TECHNICAL_ONLY"
        ),
        external_read=False,
        scientific_acceptance=False,
        landed_mm=[w, h],
        landed_pt=sizes,
        embedded=fonts,
        min_stroke=min(strokes, default=None),
        pdf_bytes=len(pdf),
        journal=journal,
        top=issues[:3],
        issues=issues,
        manual=[
            "cold read at target width",
            "counterevidence and denominators",
            "colour vision, glyphs and data occlusion",
            "caption vs accepted result",
        ],
    )
