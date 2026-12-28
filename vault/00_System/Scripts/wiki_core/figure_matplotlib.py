"""Optional Matplotlib renderer. Recipes name approved columns, never executable files."""
from datetime import date
from io import BytesIO
import math
import re
import warnings

from .composition import dimensions
from .data_profile import number
from .figures import label, plan, raster
from .research_reader import require
from .routes import WorkspaceError


def runtime():
    """Trace the implementation without recording host paths or source data."""
    import hashlib
    from importlib.metadata import version
    from pathlib import Path
    import sys

    return {"python": sys.version.split()[0],
            "packages": {name: version(name) for name in ("matplotlib", "numpy", "PyMuPDF", "Pillow")},
            "renderer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def validate(spec):
    """Fail before reading a source if an encoding would be lost."""
    panels = spec["panels"]
    require(not {"code", "script", "callback", "module"} & spec.keys(), "no code in recipes")
    require(not spec.get("style", {}).get("colours"), "use ordered overlay fields and inline keys")
    for p in panels:
        require(p["kind"] in {"series", "scatter"}, "Matplotlib supports series and scatter")
        require(not {"semantic", "zoom", "group", "share_y", "overview"} & p.keys(),
                "unsupported Matplotlib scale or legend option")
        overlay = p.get("overlay", [])
        require(isinstance(overlay, list) and len(overlay) <= 3
                and all(label(k, 36) for k in overlay)
                and len({p["x"], p["y"], *overlay}) == 2 + len(overlay),
                "expected distinct curve fields")
        if p["kind"] == "scatter":
            require(not overlay and not {"bars", "calendar", "step"} & p.keys(),
                    "scatter uses one x/y pair")
        else:
            require(all(type(p.get(k, False)) is bool for k in ("bars", "calendar"))
                    and not (p.get("bars") and overlay), "bars need a separate panel")
            if "step" in p:
                require(not p.get("calendar") and type(p["step"]) in (int, float)
                        and math.isfinite(p["step"]) and p["step"] > 0, "invalid numeric cadence")
    require(type(spec.get("align_x", False)) is bool, "align_x must be boolean")
    if spec.get("align_x"):
        require(all(p["kind"] == "series" for p in panels), "align_x needs series")
        require(len({(p["x_unit"], p.get("calendar", False))
                for p in panels}) == 1, "shared x requires the same units and calendar")


def check_svg(raw):
    """Matplotlib reuses ticks and clip paths by local fragment only."""
    require(raw.lstrip().startswith(b"<svg") and not re.search(
        rb"(?i)<!|<\?|<script|<image|<foreignObject|@import|\son\w+\s*=|"
        rb"href\s*=\s*(?![\"']#)|url\((?!#)", raw), "expected a self-contained static SVG")


def _vector(fig, fmt, **options):
    buf = BytesIO()
    meta = {"Date": None} if fmt == "svg" else {"CreationDate": None, "ModDate": None}
    fig.savefig(buf, format=fmt, metadata=meta, **options)
    raw = buf.getvalue()
    if fmt == "svg":
        raw = raw[raw.index(b"<svg"):]
        raw = re.sub(rb"<!--.*?-->", b"", raw, flags=re.S)
        check_svg(raw)
    require(len(raw) <= 32 * 1024**2, "split large vector artwork")
    return raw


def _axis(p, data):
    raw = data.column(p["x"])
    if p.get("calendar"):
        try:
            xs = [date.fromisoformat(str(v)) for v in raw]
        except ValueError:
            raise WorkspaceError("calendar needs YYYY-MM-DD dates", 3) from None
        require(all((b - a).days == 1 for a, b in zip(xs, xs[1:])),
                "include each day in order, with explicit missing values")
    else:
        xs = [number(v) for v in raw]
        require(None not in xs, "missing x value")
        if p["kind"] == "series":
            require(all(a < b and ("step" not in p or math.isclose(b - a, p["step"]))
                        for a, b in zip(xs, xs[1:])), "check order, duplicates and missing steps")
    return xs


def _panel(ax, p, data, size):
    import numpy as np
    from matplotlib import dates

    require(0 < len(data.rows) <= 20000, "need 1–20000 rows")
    xs = _axis(p, data)
    fields = [p["y"], *p.get("overlay", [])]
    palette = ["#183951", "#BD481C", "#007B73", "#73509C"]
    for i, field in enumerate(fields):
        ys = np.array([number(v) for v in data.column(field)], dtype=float)
        ok = np.isfinite(ys)
        n = int(ok.sum())
        require(n, "empty curve")
        name = f"{field}  {n}/{len(xs)}"
        if p.get("bars"):
            require(not (ys[ok] < 0).any(), "bars require nonnegative amounts")
            spacing = 1 if p.get("calendar") or len(xs) < 2 else min(np.diff(xs))
            ax.bar(np.asarray(xs)[ok], ys[ok], color="#387FA5", label=name, width=.82 * spacing)
            if not ok.all():
                ax.plot(np.asarray(xs)[~ok], np.zeros((~ok).sum()), "x", color=palette[1],
                        ms=4, label="NA", clip_on=False)
        elif p["kind"] == "scatter":
            ax.scatter(np.asarray(xs)[ok], ys[ok], s=9, color=palette[0], label=name)
        else:
            # Never drop missing y rows. An isolated observation still needs a visible mark.
            ax.plot(xs, ys, ["-", "--", "-.", ":"][i], lw=1.1, color=palette[i], label=name)
            isolated = ok & ~np.r_[False, ok[:-1]] & ~np.r_[ok[1:], False]
            if isolated.any():
                ax.plot(np.asarray(xs)[isolated], ys[isolated], "o", ms=3, color=palette[i])
    if p["kind"] == "series" and len(xs) > 1:
        positions = dates.date2num(xs) if p.get("calendar") else xs
        ax.set_xlim(positions[0] - (positions[1] - positions[0]) / 2,
                    positions[-1] + (positions[-1] - positions[-2]) / 2)
    if p.get("calendar"):
        loc = dates.AutoDateLocator(minticks=3, maxticks=6, interval_multiples=True)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(dates.ConciseDateFormatter(loc))
    if "reference" in p:
        if p["reference"] == "identity":
            lo = min(ax.get_xlim()[0], ax.get_ylim()[0])
            hi = max(ax.get_xlim()[1], ax.get_ylim()[1])
            ax.set(xlim=(lo, hi), ylim=(lo, hi), aspect="equal")
            ax.plot([lo, hi], [lo, hi], "--", color="#66737C", lw=.8)
        else:
            ax.axhline(p["reference"], color="#66737C", ls=":", lw=.9)
    ax.set_title(f"({p['id']})  {p['title']}", loc="left", fontsize=size, pad=6)
    ax.set_ylabel(f"{p.get('ylabel', p['y'])} ({p['unit']})")
    if not p.get("calendar"):
        ax.set_xlabel(f"{p['x']} ({p['x_unit']})")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#DDE4E8", lw=.5)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=max(7, size - 1), ncol=4,
              loc="lower right", bbox_to_anchor=(1, 1), borderaxespad=0, columnspacing=.9)


def render(spec, data):
    """Rebuild all vector components from the same artists, retaining live PDF text."""
    require(spec.get("renderer") == "matplotlib" and spec.get("craft") == 2)
    panels = plan(spec)
    w, h, boxes = dimensions(spec)
    try:
        import matplotlib as mpl
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.font_manager import FontProperties, fontManager
    except ImportError:
        raise WorkspaceError("use an existing environment with Matplotlib and NumPy", 3) from None

    style = spec.get("style", {})
    size = style.get("font_pt", 9)
    families = {f.name for f in fontManager.ttflist}
    names = ["DejaVu Sans", "Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", "SimHei"]
    settings = {"font.family": [f for f in names if f in families], "font.size": size,
                "text.usetex": False, "text.parse_math": False, "pdf.fonttype": 42,
                "svg.fonttype": "none", "svg.hashsalt": "wiki-mpl-1", "path.simplify": False,
                "axes.linewidth": .65, "savefig.bbox": None, "savefig.transparent": False}
    with mpl.rc_context(rc=settings), warnings.catch_warnings():
        warnings.filterwarnings("error", message="Glyph .* missing from .*font.*")
        fig = Figure(figsize=(w / 72, h / 72), dpi=72)
        canvas = FigureCanvasAgg(fig)
        axes = []
        for p, (x, y, width, height) in zip(panels, boxes):
            source = data[p["source"]] if "inputs" in spec else data
            ax = fig.add_axes([(x+53)/w, 1-(y+height-40)/h, (width-68)/w, (height-67)/h])
            _panel(ax, p, source, size)
            axes.append(ax)
        if spec.get("align_x"):
            ranges = [a.get_xlim() for a in axes]
            for a in axes:
                a.set_xlim(min(r[0] for r in ranges), max(r[1] for r in ranges))
        if spec.get("synthetic"):
            fig.text(.5, 7/h, "SYNTHETIC DATA   /   DEMONSTRATION ONLY", ha="center", fontsize=8)
        canvas.draw()
        for ax in axes:
            title = ax.get_title(loc="left")
            legend = ax.get_legend().get_window_extent(canvas.get_renderer())
            if ax.bbox.x0 + canvas.get_renderer().get_text_width_height_descent(
                    title, FontProperties(size=size), False)[0] + 10 > legend.x0:
                # Move long keys to a separate line, keeping the plot free of labels.
                pos = ax.get_position()
                ax.set_position([pos.x0, pos.y0, pos.width, pos.height - 17/h])
                ax.set_title(title, loc="left", fontsize=size, pad=23)
                require(legend.width <= ax.bbox.width + 6, "shorten legend fields or widen panel")
        pdf = _vector(fig, "pdf")
        result = {"svg": _vector(fig, "svg"), "pdf": pdf, **raster(pdf, spec)}
        for p, ax, (x, y, width, height) in zip(panels, axes, boxes):
            for item in axes:
                item.set_visible(item is ax)
            if spec.get("synthetic"):
                fig.texts[0].set_text("SYNTHETIC")
                fig.texts[0].set_position(((x+width/2)/w, (h-y-height+2)/h))
            bounds = mpl.transforms.Bbox.from_bounds(x/72, (h-y-height)/72, width/72, height/72)
            result["panel-" + p["id"] + ".svg"] = _vector(fig, "svg", bbox_inches=bounds)
        return result


def example():
    """Reproducible gallery example. No observation, site or research file is used."""
    from datetime import timedelta
    import numpy as np
    from .data_profile import Dataset

    t = np.arange(168)
    rain = np.zeros(len(t))
    rain[[3, 7, 32, 33, 57, 82, 84, 107, 136, 143, 158]] = [7, 11, 19, 8, 12, 15, 4, 22, 9, 5, 14]
    response = np.convolve(rain, np.exp(-t / 6))[:len(t)]
    obs = np.diff(response, prepend=0) + .6 * np.sin(t / 4)
    sim = np.convolve(obs, [.52, .21, .13])[:len(t)]
    obs[67:76] = np.nan
    rain[121:125] = np.nan
    fields = ("Date", "Rain", "Observed", "Model", "Residual")
    rows = tuple(((date(2001, 1, 1) + timedelta(days=int(i))).isoformat(),
                  *(float(v) if np.isfinite(v) else None for v in
                    (rain[i], obs[i], sim[i], sim[i]-obs[i]))) for i in t)
    common = dict(kind="series", x="Date", calendar=True, x_unit="day", unit="mm",
                  mark="one day", comparison="fixed dates", resolution="daily")
    spec = dict(craft=2, renderer="matplotlib", synthetic=True, align_x=True,
                question="When does the model miss a response?", population="168 synthetic days",
                caption="Synthetic daily series. Gaps and crosses indicate missing observations.",
                limitations="Illustration only", style=dict(height_mm=188, font_pt=9),
                design=dict(position="demo", message="Compare timing and amplitude",
                            counterevidence="Unequal coverage"),
                panels=[dict(common, id="a", title="日降雨量", y="Rain", bars=True),
                        dict(common, id="b", title="地下水位日变化", y="Observed",
                             ylabel="Change", overlay=["Model"]),
                        dict(common, id="c", title="残差（模拟减实测）", y="Residual",
                             reference=0)])
    return spec, Dataset(fields, rows, {"columns": list(fields)})
