"""Small, bounded, local-only tabular adapters. Never serialize rows or examples."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from io import BytesIO, StringIO
import json
import math
from pathlib import Path
import re
from statistics import fmean
from zipfile import ZipFile
import warnings

from .io import unique_pairs
from .research_reader import DENY, SECRET, require
from .routes import WorkspaceError

CELLS = 1_000_000
EXPANDED = 64 * 1024 * 1024
MISSING = {"", "null", "na", "n/a", "nan", "none", "missing", "缺失"}
FIELD = re.compile(r"[\w][\w %°µ/().+-]{0,63}")


def blank(value):
    return value is None or (isinstance(value, str) and value.strip().lower() in MISSING)


def number(value):
    if blank(value):
        return None
    require(not isinstance(value, bool), "boolean not numeric")
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        raise WorkspaceError("expected a numeric field", 3) from None
    require(math.isfinite(result), "nonfinite observation")
    return result


@dataclass(frozen=True)
class Dataset:
    fields: tuple
    rows: tuple = field(repr=False)
    policy: dict = field(repr=False)

    def column(self, key):
        require(key in self.fields and key in self.policy.get("columns", []),
                "field missing or not authorized")
        idx = self.fields.index(key)
        return [r[idx] for r in self.rows]

    @property
    def minimum(self):
        size = self.policy.get("min_group", 5)
        require(type(size) is int and size >= 3, "unsafe minimum group")
        return size

    def summary(self):
        display = self.policy.get("columns", [])
        numeric = self.policy.get("summaries", [])
        require(isinstance(numeric, list) and set(numeric) <= set(display) <= set(self.fields))
        info = {}
        for key in display:
            column = self.column(key)
            missing = sum(blank(x) for x in column)
            report = {"missing": missing, "nonmissing": len(column) - missing}
            if key in numeric:
                vals = [number(x) for x in column if not blank(x)]
                if len(vals) >= self.minimum:
                    report.update(mean=fmean(vals), mean_absolute=fmean(map(abs, vals)),
                                  zeros=vals.count(0))
                else:
                    report.update(suppressed=True)
            info[key] = report
        return {"rows": len(self.rows), "fields": info, "raw_exported": False}

    def figure_profile(self):
        """Suggestions use only permitted aggregates. Extra releases are opt-in."""
        report = self.summary()
        insights = []
        for name in self.policy.get("summaries", []):
            item = report["fields"][name]
            if item.get("suppressed"):
                continue
            item["type"] = "numeric"
            if abs(item["mean"]) < item["mean_absolute"] * .8:
                insights.append({"field": name, "test": "signed cancellation; compare paired magnitudes",
                                 "mean": item["mean"], "mae": item["mean_absolute"]})
            if item["missing"]:
                insights.append({"field": name, "test": "check selection and gaps",
                                 "valid": item["nonmissing"], "planned_rows": report["rows"]})
            if self.policy.get("figure_stats") is not True:
                continue
            from statistics import median
            values = [number(x) for x in self.column(name) if not blank(x)]
            mid = median(values)
            item.update(median=mid, distinct=len(set(values)),
                        ordered=all(a <= b for a,b in zip(values,values[1:])))
            if mid != item["mean"]:
                insights.append({"field": name, "test": "compare centre and distribution",
                                 "mean": item["mean"], "median": mid})
        # Explicit pairs of existing aggregation levels, no invented thresholds or row joins.
        scales = []
        for measure, coarse, fine in self.policy.get("figure_scales", []):
            require(measure in self.policy["summaries"] and self.policy.get("figure_stats") is True
                    and coarse != fine and measure not in (coarse, fine))
            col = self.column(measure)
            for key in (coarse, fine):
                groups = {}
                for category, value in zip(self.column(key), col):
                    if not blank(value):
                        require(not blank(category), "unknown grouping")
                        groups.setdefault(category, []).append(number(value))
                row = {"measure": measure, "group": key}
                if not groups or min(map(len, groups.values())) < self.minimum:
                    row["suppressed"] = True
                else:
                    means = list(map(fmean, groups.values()))
                    row.update(group_count=len(groups), spread=max(means)-min(means))
                scales.append(row)
        return dict(report, exploratory=True, candidates=insights[:5], scales=scales,
                    unresolved=["physical units", "independence", "validation role"])


def _zip(data, excel):
    with ZipFile(BytesIO(data)) as archive:
        names = set()
        total = 0
        for item in archive.infolist():
            name = item.filename
            total += item.file_size
            require(total <= EXPANDED and len(names) < 1024 and name not in names
                    and not name.startswith(("/", "\\")) and ".." not in name.split("/")
                    and not item.flag_bits & 1 and not item.is_dir(), "invalid archive")
            names.add(name)
            if excel:
                require(not re.search("vbaproject|externallinks|embeddings|connections|activex", name, re.I))
                raw = archive.read(item)
                require(not re.search(rb"<!DOCTYPE|<!ENTITY|TargetMode\s*=\s*['\"]External", raw, re.I))
            else:
                require(re.fullmatch(r"[\w-]+\.npy", name))
        return names


def _excel(data, sheet):
    import openpyxl
    _zip(data, True)
    book = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        require(sheet in book.sheetnames or (not sheet and len(book.sheetnames) == 1),
                "choose a worksheet")
        page = book[sheet] if sheet else book.worksheets[0]
        require(not page.max_column or page.max_column <= 512)
        page.reset_dimensions()
        rows = []
        for i, cells in enumerate(page.iter_rows()):
            require(len(cells) <= 512 and (i+1) * max(1, len(cells)) <= CELLS)
            require(not any(c.data_type in {"f", "e"} for c in cells), "formulas/errors not supported")
            rows.append([c.value for c in cells])
        width = len(rows[0])
        return rows[0], (row + [None] * (width - len(row)) for row in rows[1:])
    finally:
        book.close()


def _array(data, packed, member):
    import numpy as np
    if packed:
        names = _zip(data, False)
        key = member + ".npy" if member else next(iter(names)) if len(names) == 1 else ""
        require(key in names, "choose an array")
        with ZipFile(BytesIO(data)) as archive:
            data = archive.read(key)
    stream = BytesIO(data)
    version = np.lib.format.read_magic(stream)
    require(version in {(1, 0), (2, 0)})
    read = (np.lib.format.read_array_header_1_0 if version == (1, 0)
            else np.lib.format.read_array_header_2_0)
    shape, _, dtype = read(stream)
    require(dtype.kind in "fiu" and len(shape) in (1, 2) and 0 < math.prod(shape) <= CELLS
            and math.prod(shape) * dtype.itemsize == len(data) - stream.tell(), "invalid numeric array")
    values = np.load(BytesIO(data), allow_pickle=False).reshape(shape[0], -1)
    require(not np.isinf(values).any())
    return [f"c{i}" for i in range(values.shape[1])], (
        [None if math.isnan(x) else x for x in row] for row in values.tolist())


def _text(data, suffix):
    text = data.decode("utf-8-sig")
    if suffix in {".csv", ".tsv"}:
        parser = csv.reader(StringIO(text, newline=""), delimiter="," if suffix == ".csv" else "\t",
                            strict=True)
        return next(parser), parser
    def parse(line):
        return json.loads(line, object_pairs_hook=unique_pairs)
    records = parse(text) if suffix == ".json" else [parse(line) for line in text.splitlines() if line.strip()]
    require(isinstance(records, list) and records and isinstance(records[0], dict), "expected record array")
    cols = list(records[0])
    require(all(isinstance(item, dict) and item.keys() == records[0].keys() for item in records),
            "inconsistent record fields")
    return cols, ([item[key] for key in cols] for item in records)


def dataset(item, sheet=None):
    try:
        suffix = Path(item.meta["file"]).suffix.lower()
        require(not sheet or suffix in {".npz", ".xlsx"})
        if "sheet" in item.policy:
            require(not sheet or sheet == item.policy["sheet"], "different sheet requested")
            sheet = item.policy["sheet"]
        if suffix == ".xlsx":
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                names, records = _excel(item.content, sheet)
        elif suffix in {".npy", ".npz"}:
            names, records = _array(item.content, suffix == ".npz", sheet)
        else:
            require(suffix in {".csv", ".tsv", ".json", ".jsonl"})
            names, records = _text(item.content, suffix)
        require(0 < len(names) <= 512 and all(isinstance(key, str) and FIELD.fullmatch(key)
                and not key.isdecimal() and not DENY.search(key) and not SECRET.search(key)
                for key in names) and len(set(k.casefold() for k in names)) == len(names), "unsafe field")
        require("columns" not in item.policy or isinstance(item.policy["columns"], list))
        rows = []
        for row in records:
            require(len(row) == len(names) and (len(rows)+1)*len(row) <= CELLS,
                    "row width or size limit")
            require(not any(isinstance(x, (list, dict)) or
                            (isinstance(x, float) and not math.isfinite(x)) for x in row))
            rows.append(tuple(row))
        require(rows, "no observations")
        return Dataset(tuple(names), tuple(rows), item.policy)
    except ImportError:
        raise WorkspaceError("optional NumPy or openpyxl dependency unavailable", 3) from None
    except Exception:
        # Parser errors often include entire offending fields. Do not relay them.
        raise WorkspaceError("invalid, restricted or unsupported data; check schema and local grant", 3) from None
