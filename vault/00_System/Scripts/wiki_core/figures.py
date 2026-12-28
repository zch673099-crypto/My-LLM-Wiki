"""Deterministic, offline plotting from declarative specifications; no code or URL inputs."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
from io import BytesIO
import math
import re
from statistics import fmean, median
import unicodedata

from .data_profile import blank, number
from .research_reader import DENY, SECRET, require

BLUE, RUST, INK, FAINT, GREY = "#006da3", "#bb4b00", "#172d40", "#dee6eb", "#64748b"
COLORS = {"qualified": "#157e72", "not_qualified": "#b45309", "failed": "#ae3535",
          "unknown": "#8b8f95", "not_started": "#dce0e4", "missing": "#ffffff"}
CHARTS = {"scatter", "density", "series", "paired", "interval", "box", "violin",
          "heatmap", "qualification", "schematic"}
CRAFT2_CHARTS = CHARTS | {"stacked"}
WIDTHS = {"single": 89, "double": 183}
ENGINE = "wiki-svg-1"


def label(value, maximum=100):
    require(isinstance(value, str) and value.strip() and len(value) <= maximum
            and not DENY.search(value) and not SECRET.search(value)
            and not any(ord(c) < 32 for c in value) and "://" not in value
            and not re.search(r"[A-Za-z]:[\\/]|<!--", value), "invalid plot label")
    return value


def plan(spec, table=False):
    panels = spec["rows" if table else "panels"]
    require(isinstance(panels, list) and 1 <= len(panels) <= (18 if table else 8),
            "unexpected panel or row count")
    ids = [p["id"] for p in panels]
    require(len(ids) == len(set(ids)) and all(re.fullmatch(r"[a-z0-9_-]{1,20}", x) for x in ids),
            "duplicate or invalid panel/row id")
    for key in ("caption", "question", "limitations", "population"):
        label(spec[key], 900)
    style = spec.get("style", {})
    extra = {"colours", "layout", "width_mm", "height_mm", "journal"} if spec.get("craft")==2 else set()
    require(set(style) <= {"width", "dpi", "font_pt", "columns"} | extra and
            style.get("width", "double") in WIDTHS and 7 <= style.get("font_pt", 8) <= 11
            and style.get("dpi", 300) in {300, 600} and style.get("columns", 1) in {1, 2})
    for p in panels:
        label(p["label" if table else "title"], 80)
        if table:
            require(p["stat"] in {"mean", "mean_absolute", "median", "count", "zeros"})
            label(p["unit"])
            label(p["field"])
            continue
        kind = p["kind"]
        require(kind in (CRAFT2_CHARTS if spec.get("craft") == 2 else CHARTS), "unknown plot type")
        if kind == "stacked":
            require(spec.get("craft") == 2 and p.get("exclusive") is True,
                    "stacked needs craft 2 and mutually exclusive categories")
            parts = p.get("parts")
            require(isinstance(parts, list) and 2 <= len(parts) <= 6
                    and len(set(parts + [p["x"], p["y"]])) == len(parts)+2
                    and p["unit"] in {"count", "%"}
                    and not {"group", "share_y", "semantic"} & p.keys(),
                    "declare distinct categories and denominator")
            for part in parts:
                label(part, 24)
            require(all(q["parts"] == parts and q["unit"] == p["unit"]
                        for q in panels if q["kind"] == kind), "inconsistent categories")
        if kind == "schematic":
            require(2 <= len(p["steps"]) <= 6)
            for step in p["steps"]:
                label(step, 50)
            continue
        for key in ("x", "y", "x_unit", "unit"):
            label(p[key], 36)
        if kind == "interval":
            require(p.get("interval") in {"range", "confidence", "prediction", "credible"})
            label(p["lower"])
            label(p["upper"])
            label(p["definition"], 280)
        if kind in {"qualification", "heatmap"}:
            label(p["value"])
        if kind == "paired":
            label(p["pair"])
    if not table:
        from .figure_design import validate
        validate(spec)
    return panels


def fmt(x):
    return f"{x:.3g}" if x is not None else "NA"


def table_bytes(data, rows):
    """Aggregate table only; never emit observation rows."""
    header = "| ID | Metric | Statistic | Unit | Value | Valid | Missing | Total |\n"
    output = [header, "|---|---|---|---|---:|---:|---:|---:|\n"]
    for row in rows:
        column = data.column(row["field"])
        values = [number(x) for x in column if not blank(x)]
        require(len(values) >= data.minimum, "small cell in table")
        stat = row["stat"]
        value = {"mean": fmean, "mean_absolute": lambda x: fmean(map(abs, x)),
                 "median": median, "count": len, "zeros": lambda x: x.count(0)}[stat](values)
        require(not re.search(r"[|<>\[\]!]", row["label"] + row["unit"]))
        output.append(f"| {row['id']} | {row['label']} | {stat} | {row['unit']} | {fmt(value)} "
                      f"| {len(values)} | {len(column)-len(values)} | {len(column)} |\n")
    return "".join(output).encode()


@dataclass
class Panel:
    elements: list
    font: float
    x: float
    y: float
    width: float
    height: float

    def mark(self, tag, **options):
        params = " ".join(f'{k.replace("_","-")}="{escape(str(v), quote=True)}"'
                          for k, v in options.items())
        self.elements.append(f"<{tag} {params}/>")

    def text(self, x, y, value, *, align="start", space=None, bold=False, color=INK):
        units = sum(1 if unicodedata.east_asian_width(c) in "WF" else 0.56 for c in value)
        require(space is None or units * self.font <= space, "label too long at publication size")
        weight = "bold" if bold else "normal"
        self.elements.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-weight="{weight}" '
                             f'font-size="{self.font}" fill="{color}">{escape(value)}</text>')

    def line(self, x, y, u, v, color=INK, width=.8):
        self.mark("line", x1=x, y1=y, x2=u, y2=v, stroke=color, stroke_width=width)

    def point(self, x, y, color=BLUE):
        self.mark("circle", cx=x, cy=y, r=2.25, fill=color, stroke="#ffffff", stroke_width=.3)

    def box(self, x, y, w, h, fill):
        self.mark("rect", x=x, y=y, width=w, height=h, fill=fill, stroke=INK, stroke_width=.45)

    def schematic(self, steps):
        count = len(steps)
        pitch = self.height / count
        for i, step in enumerate(steps):
            top = self.y + i * pitch
            self.box(self.x + 5, top, self.width - 10, pitch - 10, FAINT)
            middle = self.x + self.width / 2
            self.text(middle, top+(pitch-10)/2+3, step, align="middle", space=self.width-16)
            if i < count-1:
                bottom = top + pitch
                self.line(middle, bottom-10, middle, bottom, BLUE)
                self.line(middle-3, bottom-4, middle, bottom, BLUE)
                self.line(middle+3, bottom-4, middle, bottom, BLUE)

    def axes(self, p, xs, ys, categorical=False):
        left, top, w, h = self.x+45, self.y+19, self.width-61, self.height-51
        def axis(items, cat=False):
            a, b = min(items), max(items)
            pad = .5 if cat else .07*(b-a) if b > a else max(.5, abs(a)*.1)
            require(math.isfinite(b-a) and b-a+pad*2 > 0, "unsafe axis span")
            return a-pad, b+pad
        low, high = axis(xs, categorical)
        bottom, ceiling = axis(ys)
        def u(x):
            return left+w*(x-low)/(high-low)
        def v(y):
            return top+h*(ceiling-y)/(ceiling-bottom)
        for i in range(5):
            z = bottom+(ceiling-bottom)*i/4
            self.line(left, v(z), left+w, v(z), FAINT)
            self.text(left-4, v(z)+2, fmt(z), align="end", space=40)
            if not categorical and i % 2 == 0:
                z = low+(high-low)*i/4
                self.text(u(z), top+h+12, fmt(z), align="middle", space=45)
        if bottom < 0 < ceiling:
            self.line(left, v(0), left+w, v(0), GREY)
        self.line(left, top, left, top+h)
        self.line(left, top+h, left+w, top+h)
        self.text(left, top-6, f"{p['y']} ({p['unit']})", space=w)
        self.text(left+w/2, top+h+27, f"{p['x']} ({p['x_unit']})", align="middle", space=w)
        return u, v, w

    def matrix(self, p, rows):
        xs, ys = [list(dict.fromkeys(row[k] for row in rows)) for k in (0, 1)]
        require(len(rows) == len(xs)*len(ys) == len({tuple(row[:2]) for row in rows})
                and len(xs) <= 12 and len(ys) <= 10, "matrix needs a unique, complete grid")
        categorical = p["kind"] == "qualification"
        values = [r[2] for r in rows if not blank(r[2])]
        if categorical:
            require(all(v in COLORS for v in values), "unknown status code")
            scale = dict(zip(COLORS, ("P", "N", "F", "?", "-", "NA")))
        else:
            maximum = getattr(self, "maximum", None) or max(abs(number(v)) for v in values) or 1
        w, h = (self.width - 48) / len(xs), (self.height - 56) / len(ys)
        caption = f"{p['value']} ({p['unit']})"
        if hasattr(self, "maximum"):
            caption = f"{p.get('ylabel',p['value'])} ({p['unit']})    |    {p['y']} × {p['x']}"
            require(h>=self.font+2,"split matrix rows")
        self.text(self.x+5, self.y+11, caption, space=self.width-10)
        for k, name in enumerate(xs):
            self.text(self.x+40+(k+.5)*w, self.y+28, label(str(name)),
                      align="middle", space=w-2)
        for k, name in enumerate(ys):
            self.text(self.x+36, self.y+33+(k+.5)*h+3, label(str(name)), align="end", space=34)
        for a, b, value in rows:
            x, y = self.x+40+xs.index(a)*w, self.y+33+ys.index(b)*h
            if blank(value):
                fill, text = "#ffffff", "NA"
            elif categorical:
                fill, text = COLORS[value], scale[value]
            else:
                val = number(value)
                tone = int(255-145*abs(val)/maximum)
                fill = f"#ff{tone:02x}{tone:02x}" if val > 0 else f"#{tone:02x}{tone:02x}ff"
                if hasattr(self,"maximum") and p.get("palette")=="sequential":
                    require(val>=0, "sequential scale expects nonnegative values")
                    fill=f"#{tone:02x}{(tone+255)//2:02x}ff"
                text = fmt(val)
            self.box(x, y, w, h, fill)
            light = categorical and fill not in {"#ffffff", "#dce0e4", "#8b8f95"}
            self.text(x+w/2, y+h/2+3, text, align="middle", space=w-1, color="#fff" if light else INK)
        legend = "P pass · N unqualified · F failed · ? unknown · - not started · NA missing"
        if categorical and len(legend)*self.font*.56 > self.width-5:
            legend = "P pass  N no  F fail  ? unknown  - idle  NA"
        if hasattr(self, "maximum"):
            legend = "P pass  N unqualified  F failed  ? unknown  - not started  NA missing" if categorical else (
                f"{p['scale']}   blue -{fmt(maximum)}   0   red +{fmt(maximum)}   NA missing")
            if not categorical and p.get("palette")=="sequential":
                legend=f"{p['scale']}   white 0   blue {fmt(maximum)}   NA missing"
            self.text(self.x+5,self.y+self.height-4,legend,space=self.width-5)
            return
        self.text(self.x+5, self.y+self.height-4,
                  legend if categorical else "Blue: negative   White: 0   Red: positive   NA: missing",
                  space=self.width-5)

    def distribution(self, grouped, u, v, width, violin):
        for i, (key, values) in enumerate(grouped.items()):
            center = u(i)
            pad = width / len(grouped) * .31
            self.text(center, self.y+self.height-20, label(str(key)), align="middle", space=pad*2.8)
            vals = sorted(values)
            if violin and vals[0] != vals[-1]:
                bandwidth = (vals[-1] - vals[0]) * .15
                levels = [vals[0]+(vals[-1]-vals[0])*j/40 for j in range(41)]
                densities = [sum(math.exp(-.5*((y-t)/bandwidth)**2) for t in vals) for y in levels]
                contour = [(pad*d/max(densities), v(z)) for d, z in zip(densities, levels)]
                points = [f"{center+off},{y}" for off, y in contour]
                points += [f"{center-off},{y}" for off, y in reversed(contour)]
                self.mark("polygon", points=" ".join(points), fill=FAINT, stroke=BLUE)
            else:
                mid = len(vals)//2
                q1, q3 = median(vals[:mid]), median(vals[-mid:])
                lo, hi = vals[0], vals[-1]
                if getattr(self, "tukey", False):
                    span = (q3-q1)*1.5
                    lo = next(a for a in vals if a >= q1-span)
                    hi = next(a for a in reversed(vals) if a <= q3+span)
                    for outlier in vals:
                        if outlier < lo or outlier > hi:
                            self.point(center, v(outlier), RUST)
                self.line(center, v(hi), center, v(lo))
                self.box(center-pad, v(q3), 2*pad, max(.1, v(q1)-v(q3)), FAINT)
            self.line(center-pad, v(median(vals)), center+pad, v(median(vals)), RUST, 1.6)

    def plot(self, p, data):
        kind = p["kind"]
        raw_x, raw_y = data.column(p["x"]), data.column(p["y"])
        count = len(raw_x)
        if kind in {"qualification", "heatmap"}:
            vals = data.column(p["value"])
            require(not any(blank(x) for x in raw_x+raw_y))
            self.matrix(p, list(zip(raw_x, raw_y, vals)))
            return count-sum(map(blank, vals))
        ys = list(map(number, raw_y))
        if kind in {"box", "violin"}:
            groups = {}
            for key, val in zip(raw_x, ys):
                require(not blank(key), "missing group")
                groups.setdefault(key, [])
                if val is not None:
                    groups[key].append(val)
            require(len(groups) <= 16 and all(len(g) >= data.minimum for g in groups.values()),
                    "small group or too many groups")
            if hasattr(self, "order"):
                groups = {k:groups[k] for k in self.order}
            axes = self.axes(p, range(len(groups)), [y for y in ys if y is not None], True)
            self.distribution(groups, *axes, kind == "violin")
            return sum(map(len, groups.values()))
        xs = list(map(number, raw_x))
        valid = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
        require(len(valid) >= data.minimum, "too few observations")
        if kind in {"series", "interval"}:
            require(all(x is not None for x in xs) and all(a < b for a, b in zip(xs, xs[1:])),
                    "strictly ordered numeric time required")
        if kind == "paired":
            pairs = data.column(p["pair"])
            require(len(set(pairs)) == count and not any(map(blank, pairs)), "duplicate or missing pair")
            u, v, _ = self.axes({**p, "x": p["x"]+" / "+p["y"], "y": "Value",
                                 "x_unit": "paired"}, [0, 1], [z for pair in valid for z in pair], True)
            for i, name in enumerate((p["x"], p["y"])):
                self.text(u(i), self.y+self.height-20, name, align="middle", space=80)
            for a, b in valid:
                self.line(u(0), v(a), u(1), v(b), GREY)
                self.point(u(0), v(a))
                self.point(u(1), v(b), RUST)
            return len(valid)
        bounds = []
        if kind == "interval":
            lower, upper = (list(map(number, data.column(p[k]))) for k in ("lower", "upper"))
            for lo, mid, hi in zip(lower, ys, upper):
                if mid is None:
                    require(lo is None and hi is None)
                else:
                    require(lo is not None and hi is not None and lo <= mid <= hi, "invalid interval")
                    bounds.extend([lo, hi])
        u, v, w = self.axes(p, [x for x in xs if x is not None], [y for _, y in valid]+bounds)
        if kind == "density":
            if hasattr(self, "density"):
                self.density(p, valid, u, v)
                return len(valid)
            # Fixed grid, no subsampling. Area encodes count; all pairs contribute.
            bins = {}
            size = 8
            for x, y in valid:
                cell = (int((u(x)-self.x)//size), int((v(y)-self.y)//size))
                bins[cell] = bins.get(cell, 0)+1
            maximum = max(bins.values())
            for (i, j), n in bins.items():
                self.mark("circle", cx=self.x+size*(i+.5), cy=self.y+size*(j+.5),
                          r=3.8*math.sqrt(n/maximum), fill=BLUE)
            self.text(self.x+w+45, self.y+12, f"max n={maximum}", align="end")
        elif kind == "scatter":
            for a, b in valid:
                self.point(u(a), v(b))
        else:
            for i, (x, y) in enumerate(zip(xs, ys)):
                if y is None:
                    continue  # never join a line across an explicit gap
                join = i and ys[i-1] is not None
                if kind == "interval":
                    self.line(u(x), v(lower[i]), u(x), v(upper[i]), GREY)
                    if join:
                        band = [(u(xs[j]), v(arr[j])) for j, arr in
                                ((i-1, lower), (i, lower), (i, upper), (i-1, upper))]
                        self.mark("polygon", points=" ".join(f"{a},{b}" for a, b in band), fill=FAINT)
                if join:
                    self.line(u(xs[i-1]), v(ys[i-1]), u(x), v(y), BLUE, 1.2)
                self.point(u(x), v(y))
        return len(valid)


def render_artifacts(spec, data=None):
    """Both engines use the same output lifecycle and scoped Dataset objects."""
    if spec.get("renderer") == "matplotlib":
        from .figure_matplotlib import render
        return render(spec, data)
    return export(draw(spec, data), spec)


def draw(spec, data=None):
    panels = plan(spec)
    require("renderer" not in spec, "use render_artifacts for native vector output")
    if spec.get("craft") == 2:
        from .composition import compose
        return compose(spec, data)
    style = spec.get("style", {})
    width = WIDTHS[style.get("width", "double")] * 72 / 25.4
    cols = style.get("columns", 1)
    font = style.get("font_pt", 8)
    height = 238 * math.ceil(len(panels)/cols)
    require(210 <= width/cols and height <= 960, "split panels to retain legibility")
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}pt" height="{height}pt" '
             f'viewBox="0 0 {width:.3f} {height}" font-family="sans-serif">',
             '<rect width="100%" height="100%" fill="#ffffff"/>']
    for index, p in enumerate(panels):
        left, top = (index%cols)*width/cols+4, index//cols*238+6
        panel = Panel(parts, font, left, top+22, width/cols-10, 184)
        parts.append(f'<g id="panel-{p["id"]}">')
        panel.text(left, top+10, p["id"]+"   "+p["title"], space=panel.width, bold=True)
        if p["kind"] == "schematic":
            panel.schematic(p["steps"])
            note = "Conceptual only / not to scale"
        else:
            require(data is not None and len(data.rows) <= 20000, "large input needs pre-aggregation")
            valid = panel.plot(p, data)
            count = len(data.rows)
            note = f"n={valid}/{count}   missing or incomplete={count-valid}"
            if p["kind"] == "qualification":
                values = data.column(p["value"])
                note = (f"total={count} P={values.count('qualified')} N={values.count('not_qualified')} "
                        f"F={values.count('failed')} ?={values.count('unknown')} "
                        f"-={values.count('not_started')} NA={count-valid}")
            if p["kind"] == "interval":
                note += "   " + p["interval"]
        panel.text(left, top+222, note, space=panel.width, color=GREY)
        parts.append("</g>")
    return ("\n".join(parts)+"\n</svg>\n").encode()


def export(svg, spec):
    """Re-open the actual exports. Structural checks do not replace human visual QA."""
    import fitz
    with fitz.open(stream=svg, filetype="svg") as source:
        pdf = source.convert_to_pdf()
    # MuPDF generates random trailer IDs. Canonicalize just the two trailer IDs,
    # retaining their exact length so the cross-reference offsets do not change.
    pdf = re.sub(rb"/ID\s*\[\s*<[a-fA-F0-9]{32}>\s*<[a-fA-F0-9]{32}>\s*\]",
                 lambda m: re.sub(rb"[a-fA-F0-9]{32}", b"0"*32, m[0]), pdf)
    result = {"svg": svg, "pdf": pdf, **raster(pdf, spec)}
    if spec.get("craft") == 2:
        from .composition import split_components
        result.update(split_components(svg))
    return result


def raster(pdf, spec):
    """Use the actual vector PDF for both raster exports and receipt replay."""
    import fitz
    from PIL import Image
    dpi = spec.get("style", {}).get("dpi", 300)
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        require(len(doc) == 1 and not doc[0].get_images(), "expected one vector page")
        page = doc[0]
        require(page.rect.width * page.rect.height * (dpi/72)**2 <= 36_000_000,
                "split large raster export")
        rendered = page.get_pixmap(dpi=dpi, alpha=False)
        png = rendered.tobytes("png")
    stream = BytesIO()
    with Image.open(BytesIO(png)) as image:
        require(min(image.size) > 400 and image.convert("L").getextrema()[0] < 200,
                "blank or low-resolution image")
        # libtiff can leave a nondeterministic alignment byte before the IFD.
        # Keep the legacy encoder for old receipts. Raw RGB stays under 108 MB.
        image.save(stream, format="TIFF", dpi=(dpi, dpi),
                   compression="raw" if spec.get("craft")==2 else "tiff_lzw")
    with Image.open(BytesIO(stream.getvalue())) as tiff:
        tiff.verify()
    return {"png": png, "tiff": stream.getvalue()}
