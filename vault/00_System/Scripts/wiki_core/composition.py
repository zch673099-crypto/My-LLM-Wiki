"""Vector composition. Derive comparison domains in data units before laying out panels."""

from collections import Counter, defaultdict
import re
import math

from .data_profile import blank, number
from .figures import BLUE, FAINT, GREY, INK, WIDTHS, Panel, fmt, label
from .research_reader import require


def dimensions(spec):
    style = spec.get("style", {})
    panels = spec["panels"]
    cols = style.get("columns", 1)
    cells = style.get("layout", [[i % cols, i // cols, 1, 1] for i in range(len(panels))])
    require(len(cells) == len(panels), "one rectangle per panel")
    occupied = set()
    for x, y, w, h in cells:
        require(
            all(type(n) is int for n in (x, y, w, h))
            and min(x, y) >= 0
            and min(w, h) > 0
            and x + w <= 8
            and y + h <= 8,
            "invalid layout",
        )
        area = {(i, j) for i in range(x, x + w) for j in range(y, y + h)}
        require(not occupied.intersection(area), "overlapping panels")
        occupied.update(area)
    cols = max(i for i, j in occupied) + 1
    rows = max(j for i, j in occupied) + 1
    legend = bool(style.get("colours"))
    width = style.get("width_mm", WIDTHS[style.get("width", "double")]) * 72 / 25.4
    footer = (30 if legend else 0) + (20 if spec.get("synthetic") else 0)
    height = style.get("height_mm", (rows * 218 + footer) * 25.4 / 72) * 72 / 25.4
    require(height <= 970, "split tall figure")
    dx, dy = width / cols, (height - footer) / rows
    boxes = [(x * dx, y * dy, w * dx, h * dy) for x, y, w, h in cells]
    require(all(w >= 208 and h >= 160 for x, y, w, h in boxes), "split or enlarge cramped figure")
    return width, height, boxes


def limits(vals):
    require(vals, "empty plotting domain")
    low, high = min(vals), max(vals)
    return low, high


def bins_for(valid, bounds, bins):
    # Half-open cells except for the inclusive right end. Never use pixel coordinates.
    def index(x, limits, n):
        a, b = limits
        return min(n - 1, int((x - a) / (b - a) * n)) if b > a else n // 2

    return Counter((index(x, bounds[0], bins[0]), index(y, bounds[1], bins[1])) for x, y in valid)


def domains(panels, sources):
    ranges = defaultdict(lambda: ([], []))
    keys, types, category, maxima = {}, {}, {}, {}
    shared_y = {}
    for p in panels:
        k, name = p["kind"], p["id"]
        if k == "schematic":
            continue
        d = sources[p.get("source", "default")]
        require(0 < len(d.rows) <= 20000, "need 1–20000 rows")
        key = ("group", p["group"]) if "group" in p else ("panel", name)
        keys[name] = key
        signature = (
            k,
            p["unit"],
            p["x_unit"],
            p.get("bins"),
            p.get("scale"),
            p.get("palette", "signed"),
        )
        require(types.setdefault(key, signature) == signature, "incompatible comparison group")
        if k == "stacked":
            ranges[key]
            continue
        x, y = d.column(p["x"]), d.column(p["y"])
        xs, ys = ranges[key]
        if "share_y" in p:
            require(
                k in {"box", "violin", "paired", "series", "interval", "scatter"}
                and "group" not in p
                and "zoom" not in p,
                "choose full or y-only sharing",
            )
            unit, ys = shared_y.setdefault(label(p["share_y"], 32), (p["unit"], []))
            require(unit == p["unit"], "shared y requires same units")
            ranges[key] = xs, ys
        if k in {"heatmap", "qualification", "box", "violin"}:
            cats = list(dict.fromkeys(x))
            rows = list(dict.fromkeys(y)) if k in {"heatmap", "qualification"} else []
            old = category.setdefault(key, (cats, rows))
            require(set(cats) == set(old[0]) and set(rows) == set(old[1]), "category sets differ")
        if k in {"heatmap", "qualification"}:
            if k == "heatmap":
                values = [abs(number(v)) for v in d.column(p["value"]) if not blank(v)]
                require(values, "empty heatmap")
                maxima[key] = max(max(values), maxima.get(key, 0))
            continue
        ys.extend(number(v) for v in y if not blank(v))
        if k in {"box", "violin"}:
            xs.extend(range(len(cats)))
        elif k == "paired":
            xs.extend([0, 1])
            ys.extend(number(v) for v in x if not blank(v))
        else:
            xs.extend(number(v) for v in x if not blank(v))
        if "zoom" in p:
            xs[:], ys[:] = p["zoom"][:2], p["zoom"][2:]
        if k == "interval":
            for bound in ("lower", "upper"):
                ys.extend(number(v) for v in d.column(p[bound]) if not blank(v))
        if "reference" in p:
            if p["reference"] == "identity":
                xs.extend(limits(ys))
                ys.extend(limits(xs))
            else:
                ys.append(p["reference"])
    for p in panels:
        if p["kind"] == "density":
            key = keys[p["id"]]
            d = sources[p.get("source", "default")]
            valid = [
                (number(a), number(b))
                for a, b in zip(d.column(p["x"]), d.column(p["y"]))
                if not blank(a) and not blank(b)
            ]
            require(len(valid) >= d.minimum, "too few observations")
            counts = bins_for(valid, [limits(z) for z in ranges[key]], p["bins"])
            maxima[key] = max(maxima.get(key, 0), max(counts.values()))
    return {name: (ranges[key], category.get(key), maxima.get(key)) for name, key in keys.items()}


class DataPanel(Panel):
    def schematic(self, steps):
        if not self.parallel:
            return super().schematic(steps)
        require(len(steps) >= 4, "parallel diagram needs at least two branches")
        mid = self.x + self.width / 2
        dy = self.height / 3
        for i in (0, 2):
            self.box(self.x + 5, self.y + i * dy + 6, self.width - 10, dy - 12, FAINT)
            self.text(
                mid,
                self.y + (i + 0.5) * dy + 3,
                steps[0 if i == 0 else -1],
                align="middle",
                bold=True,
                space=self.width - 18,
            )
        dx = self.width / (len(steps) - 2)
        for i, step in enumerate(steps[1:-1]):
            x = self.x + (i + 0.5) * dx
            self.line(x, self.y + dy - 6, x, self.y + 2 * dy + 6, BLUE)
            self.box(x - dx / 2 + 5, self.y + dy + 6, dx - 10, dy - 12, "#f5fafb")
            self.text(x, self.y + 1.5 * dy + 3, step, align="middle", space=dx - 15, color=BLUE)

    def axes(self, p, xs, ys, categorical=False):
        x, y = self.domain
        left, top, w, h = self.x + 42, self.y + 19, self.width - 57, self.height - 52

        def scale(values, cat=False):
            a, b = limits(values)
            delta = b - a
            pad = 0.5 if cat else 0.055 * delta if delta else max(0.5, abs(a) * 0.1)
            require(math.isfinite(delta + 2 * pad), "invalid span")
            return a - pad, b + pad

        def ticks(values):
            a, b = limits(values)
            if a == b:
                return [a]
            rough = (b - a) / 4
            mag = 10 ** math.floor(math.log10(rough))
            step = next(mag * q for q in (1, 2, 2.5, 5, 10) if mag * q >= rough)
            result = [i * step for i in range(math.ceil(a / step), math.floor(b / step) + 1)]
            require(len(set(map(fmt, result))) == len(result), "rescale indistinguishable ticks")
            return result

        a, b = scale(x, categorical)
        c, d = scale(y)
        u = lambda z: left + (z - a) * w / (b - a)
        v = lambda z: top + (d - z) * h / (d - c)
        self.transform = (u, v)
        for z in ticks(y):
            self.line(left, v(z), left + w, v(z), FAINT if z else GREY, 0.6)
            self.text(left - 5, v(z) + 3, fmt(z), align="end", space=37)
        if not categorical:
            for z in ticks(x):
                self.text(u(z), top + h + 12, fmt(z), align="middle", space=w / 5)
        self.line(left, top, left, top + h)
        self.line(left, top + h, left + w, top + h)
        self.text(left, top - 6, p.get("ylabel", p["y"]) + " (" + p["unit"] + ")", space=w)
        if not categorical:
            self.text(
                left + w / 2,
                top + h + 27,
                p["x"] + " (" + p["x_unit"] + ")",
                align="middle",
                space=w,
            )
        if "reference" in p:
            ref = p["reference"]
            start, end = limits(x)
            low, high = (start, end) if ref == "identity" else (ref, ref)
            self.mark(
                "line",
                x1=u(start),
                y1=v(low),
                x2=u(end),
                y2=v(high),
                stroke=INK,
                stroke_dasharray="4 3",
                stroke_width=0.9,
            )
        return u, v, w

    def zoom(self, p, d):
        a, b, c, e = p["zoom"]
        u, v, _ = self.axes(p, [], [])
        pairs = [
            (number(x), number(y))
            for x, y in zip(d.column(p["x"]), d.column(p["y"]))
            if not blank(x) and not blank(y)
        ]
        visible = [(x, y) for x, y in pairs if a <= x <= b and c <= y <= e]
        require(len(visible) >= d.minimum, "insufficient points in zoom")
        for x, y in visible:
            self.point(u(x), v(y))
        return f"zoom {p['overview']}   n={len(visible)}/{len(pairs)}   missing={len(d.rows)-len(pairs)}"

    def matrix(self, p, rows):
        xx, yy = self.categories
        require(len(xx) <= 12 and len(yy) <= 10)
        rows.sort(key=lambda t: (yy.index(t[1]), xx.index(t[0])))
        super().matrix(p, rows)

    def density(self, p, valid, u, v):
        bounds = [limits(z) for z in self.domain]
        bins = bins_for(valid, bounds, p["bins"])
        peak = self.maximum

        def centre(idx, r, n):
            return r[0] + (idx + 0.5) * (r[1] - r[0]) / n

        for (i, j), count in sorted(bins.items()):
            self.mark(
                "circle",
                cx=u(centre(i, bounds[0], p["bins"][0])),
                cy=v(centre(j, bounds[1], p["bins"][1])),
                r=4 * (count / peak) ** 0.5,
                fill=BLUE,
                data_count=count,
            )
        self.peak = peak


def svg(width, height, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}pt" height="{height:.3f}pt" '
        f'viewBox="0 0 {width:.3f} {height:.3f}" font-family="Helvetica">'
        '<rect width="100%" height="100%" fill="#ffffff"/>\n' + body + "\n</svg>\n"
    ).encode()


def group(name, box, parts):
    x, y, w, h = box
    content = "\n".join(parts)
    return (
        f'<g id="{name}" data-width="{w}" data-height="{h}" '
        f'transform="translate({x} {y})">\n{content}\n</g>\n'
    )


def split_components(raw):
    pieces = {}
    for k, w, h, body in re.findall(
        r'<g id="(panel-[a-z0-9_-]+|legend)" data-width="([\d.]+)" '
        r'data-height="([\d.]+)" transform="[^"]+">\n(.*?)\n</g>\n\n',
        raw.decode(),
        re.S,
    ):
        pieces[k + ".svg"] = svg(float(w), float(h), body)
    return pieces


def stacked(pane, p, data, maximum):
    """One complete row per group. Never infer a missing part or a denominator."""
    names = [label(x, 24) for x in data.column(p["x"])]
    require(names and len(names) == len(set(names)), "missing or duplicate group")
    fields = p["parts"]
    colors = ["#285775", "#d77a37", "#669d92", "#c4b4d6", "#8e99aa", "#dfd4b1"]
    percent = p["unit"] == "%"
    top = pane.y + 4
    step = (pane.height-24) / len(names)
    require(step >= 22, "too many groups")
    left = pane.x + 0.27*pane.width
    width = pane.width*.71
    values = zip(data.column(p["y"]), *(data.column(k) for k in fields))
    for i, row in enumerate(values):
        total, *counts = map(number, row)
        require(all(v is not None and 0 <= v < 2**53 and int(v)==v for v in [total,*counts])
                and total >= data.minimum and total > 0 and sum(map(int, counts)) == total,
                "missing, invalid or non-closing counts")
        y = top + i*step
        pane.text(pane.x, y+8, names[i], space=left-pane.x-5)
        pane.text(pane.x, y+18, f"n={int(total)}", space=left-pane.x-5)
        x = left
        for j, count in enumerate(counts):
            size = width * count / (total if percent else maximum)
            if count:
                pane.box(x,y,size,16,colors[j])
                value = f"{100*count/total:.1f}%" if percent else str(int(count))
                if size >= (len(value)+1)*pane.font*.6:
                    pane.text(x+size/2,y+11,value,align="middle",color="#ffffff" if not j else INK)
            x += size
    slot = pane.width/len(fields)
    for j, field in enumerate(fields):
        x = pane.x+j*slot
        pane.box(x,top+pane.height-19,8,8,colors[j])
        pane.text(x+12,top+pane.height-11,field,space=slot-14)
    return "0 to 100%" if percent else f"0 to {int(maximum)} counts"


def compose(spec, data):
    style = spec.get("style", {})
    sources = data if "inputs" in spec else {"default": data}
    panels = spec["panels"]
    width, height, boxes = dimensions(spec)
    font = style.get("font_pt", 9)
    colours = style.get("colours", {})
    shared = domains(panels, sources)
    totals = [number(v) for p in panels if p["kind"] == "stacked"
              for v in sources[p.get("source","default")].column(p["y"])]
    require(None not in totals, "missing denominator")
    parts = []
    for p, box in zip(panels, boxes):
        _, _, w, h = box
        k, name = p["kind"], p["id"]
        marks, notes = [], []
        pane = DataPanel(marks, font, 6, 25, w - 12, h - 51)
        text = Panel(notes, font, 0, 0, w, h)
        text.text(8, 14, name + "   " + p["title"], bold=True, space=w - 16)
        if k == "schematic":
            pane.parallel = p.get("parallel", False)
            pane.schematic(p["steps"])
            note = "Concept only / not to scale"
        else:
            d = sources[p.get("source", "default")]
            pane.domain, pane.categories, pane.maximum = shared[name]
            if k == "heatmap" and p["scale"] == "local":
                pane.maximum = None
            if pane.categories:
                pane.order = pane.categories[0]
            pane.tukey = p.get("whiskers") == "tukey"
            if k == "stacked":
                note = stacked(pane, p, d, max(totals))
            elif "zoom" in p:
                note = pane.zoom(p, d)
            else:
                valid = pane.plot(p, d)
                n = len(d.rows)
                note = f"n={valid}/{n}    missing={n-valid}"
            for sub in panels:
                if "zoom" in sub and sub["overview"] == name:
                    a, b, c, e = sub["zoom"]
                    x, y = pane.domain
                    require(
                        min(x) <= a < b <= max(x) and min(y) <= c < e <= max(y),
                        "zoom outside overview",
                    )
                    u, v = pane.transform
                    pane.mark(
                        "rect",
                        x=u(a),
                        y=v(e),
                        width=u(b) - u(a),
                        height=v(c) - v(e),
                        fill="none",
                        stroke=INK,
                        stroke_dasharray="3 2",
                    )
            if k == "qualification":
                counts = Counter(d.column(p["value"]))
                note = (
                    "  ".join(
                        f"{c}:{counts[v]}"
                        for c, v in zip(
                            ["P", "N", "F", "?", "idle"],
                            ("qualified", "not_qualified", "failed", "unknown", "not_started"),
                        )
                    )
                    + f"  NA:{n-valid}  total:{n}"
                )
            if k == "interval":
                note += "   " + p["interval"]
            if k == "density":
                note += f"   area=count, max {pane.peak}"
            if k == "box":
                note += "   " + p.get("whiskers", "range")
            if "semantic" in p:
                colour = colours[p["semantic"]]
                marks = [line.replace('="' + BLUE + '"', '="' + colour + '"') for line in marks]
        text.text(8, h - 7, note, space=w - 16, color=GREY)
        parts.append(
            group(
                "panel-" + name,
                box,
                ['<g class="data">', *marks, "</g>", '<g class="annotations">', *notes, "</g>"],
            )
        )
    if spec.get("synthetic"):
        stamp = []
        Panel(stamp, font, 0, 0, width, 20).text(8, height - 6, "SYNTHETIC / 非研究结果", bold=True)
        parts.extend(stamp)
    if colours:
        legend = []
        key = Panel(legend, font, 0, 0, width, 30)
        dx = width / len(colours)
        for i, (role, colour) in enumerate(sorted(colours.items())):
            key.box(i * dx + 10, 8, 12, 10, colour)
            key.text(i * dx + 27, 17, label(role, 32), space=dx - 30)
        parts.append(
            group("legend", (0, height - (50 if spec.get("synthetic") else 30), width, 30), legend)
        )
    return svg(width, height, "\n".join(parts))
