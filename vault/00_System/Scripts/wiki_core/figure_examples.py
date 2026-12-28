"""Optional offline design references. No fetching, importing or executing gallery entries."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "00_System/Examples/gallery"
KINDS = {"paired": "T01", "scatter": "T02", "heatmap": "T04",
         "interval": "T05", "stacked": "T06"}
TAGS = {"T01": ("配对", "paired"), "T02": ("阈值", "等值", "threshold"),
        "T03": ("分面", "多面板"), "T04": ("矩阵", "热图", "heatmap"),
        "T05": ("区间", "置信"), "T06": ("构成", "堆叠")}


def catalog():
    rows = [json.loads(line) for line in (ROOT/"catalog.jsonl").read_text("utf-8").splitlines()]
    seen = set()
    for row in rows:
        if (not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in
                ("id", "source", "title", "intent", "template", "use", "url", "code", "license"))
                or not re.fullmatch(r"G[0-9]{2,}", row["id"])
                or row["id"] in seen or not row["url"].startswith("https://")
                or (row["code"] and not row["code"].startswith("https://"))
                or (row["template"] and row["template"] not in TAGS)):
            raise ValueError("Invalid gallery entry")
        seen.add(row["id"])
    return rows


def attach(report):
    report["examples"] = []
    try:
        rows = catalog()
    except (ValueError, OSError):
        report["gallery_warning"] = "Offline gallery unavailable"
        return
    question = report["question"].lower()
    intents = {p["intent"] for p in report["panels"]}
    preferred = {KINDS.get(p["selected"] or p["candidates"][0]) for p in report["panels"]}
    def score(row):
        key = row["template"]
        return (any(tag in question for tag in row.get("keywords", [])),
                any(tag in question for tag in TAGS.get(key, ())),
                any(tag in question and tag in row["use"] for tag in ("剖面","井位","月度","分组")),
                bool(key and key in preferred), row["source"] == "Matplotlib")
    matches = (r for r in rows if r["intent"] in intents)
    for row in sorted(matches, key=score, reverse=True)[:3]:
        key = row["template"]
        preview = ROOT/"previews"/(key+".svg")
        local = {name: (ROOT / (row["id"] + suffix)).relative_to(ROOT.parents[2]).as_posix()
                 for name, suffix in (("original", ".png"), ("source_text", ".py.txt"))
                 if (ROOT / (row["id"] + suffix)).is_file()}
        report["examples"].append(dict(row, **local, synthetic_preview=(
            preview.relative_to(ROOT.parents[2]).as_posix() if key and preview.is_file() else None)))


def page():
    from .figure_templates import TITLES
    lines = ["# 科研绘图参考｜先找判断，再看画法", "",
             "下列小图全是本地模拟数据，不是论文原图或研究结果。T 编号表示可借鉴的表达，不保证复刻原图。", "",
             "[模板代码](../../../00_System/Scripts/wiki_core/figure_templates.py) · [来源索引](catalog.jsonl)", ""]
    for i, title in enumerate(TITLES, 1):
        key = f"T{i:02}"
        lines.extend([f"## {key} {title}", "", f"![模拟示例](previews/{key}.svg)", ""])
    lines.extend(["## 参考图与代码导航", "",
                  "|编号|来源与图件|读图任务|相关模板|许可或出处|","|---|---|---|---|---|"])
    for r in catalog():
        extra = (" [目录或许可]("+r["code"]+")") if r["code"] else ""
        lines.append("|{id}|{source} · [{title}]({url})|{use}|{template}|{license}".format(**r)+extra+"|")
    return "\n".join(lines).rstrip() + "\n"
