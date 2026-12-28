"""Offline examples. All inputs and cutoffs here are invented, never project evidence."""
from .data_profile import Dataset
from .figures import draw

TITLES = ("配对变化", "等值线与阈值", "同尺度分面", "共享色标矩阵", "区间与零线", "互斥构成")


def example(code):
    panels = []

    def panel(kind, title, x="before", y="after", x_unit="mm", unit="mm", **options):
        panels.append(dict(id="ab"[len(panels)], kind=kind, title="Demo / " + title,
                           x=x, y=y, x_unit=x_unit, unit=unit, mark="case",
                           comparison="baseline", resolution="case", **options))

    fields = ("case", "before", "after", "other")
    rows = tuple((i, i+1, a, b) for i, (a,b) in enumerate(
        [(2,3),(1,4),(4,5),(2,2),(3,6),(5,4),(4,3),(7,5)]))
    if code == "T01":
        panel("paired", "Within-case change", pair="case")
    elif code == "T02":
        panel("scatter", "Equality", reference="identity", group="error")
        panel("scatter", "Threshold = 4 mm", reference=4, group="error")
    elif code == "T03":
        panel("scatter", "Test A", group="error", reference="identity")
        panel("scatter", "Test B", y="other", group="error", reference="identity")
    elif code == "T04":
        fields = ("site", "run", "A", "B")
        rows = tuple((x,y,i-4,2*i-6) for i,(x,y) in enumerate(
            (x,y) for x in "XYZ" for y in "123"))
        for name in ("A","B"):
            panel("heatmap", "Residual "+name, "site", "run", "id",
                  group="error", scale="shared", value=name)
    elif code == "T05":
        fields = ("time", "change", "lo", "hi")
        rows = tuple((i,a-b,a-b-2,a-b+1) for i,a,b,_ in rows)
        panel("interval", "Observed range", "time", "change", "day", lower="lo",
              upper="hi", interval="range", definition="min to max", reference=0)
        panels[0].update(mark="day", resolution="daily")
    elif code == "T06":
        fields = ("arm", "total", "Pass", "Reject", "Unknown", "Failed")
        rows = (("Control",40,15,10,10,5), ("Test",50,15,20,5,10))
        panel("stacked", "All decisions", "arm", "total", "group", "%",
              parts=list(fields[2:]), exclusive=True)
        panels[0]["mark"] = "arm"
    else:
        raise ValueError(code)
    spec = dict(craft=2, question=TITLES[int(code[1:])-1], caption="Synthetic example",
                population="demo", limitations="Not research evidence",
                design=dict(position="main", message="demo", counterevidence="overlap"),
                style=dict(columns=len(panels)), panels=panels)
    return spec, Dataset(fields, rows, {"columns": list(fields)})


def previews():
    return [draw(*example(f"T{i:02}")) for i in range(1, len(TITLES)+1)]
