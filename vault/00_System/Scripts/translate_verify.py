"""
translate_verify.py — 精简 LTC 翻译管线的确定性机械层。

三个命令，各司其职，零模型调用，只依赖标准库 + PyYAML：
  plan     --input <en_md> --work-dir <dir> [--images-dir <dir>] [--json]
           切块 + 生成 figure/table slot + 记录 SHA + 视觉路径映射
  assemble --work-dir <dir> --output <assembled_zh.md> --translator <agent>
           校验 fragment → 拼接 → 替换 slot → 复制 References → frontmatter
  verify   --en <en_md> --zh <assembled_zh.md> [--images-dir <dir>] [--json]
           只读检查；显式 --promote-quality 时仅原子提升已通过候选的质量状态

退出码：0 通过 / 1 通过但有警告 / 2 失败（阻断项）
"""
import argparse
import hashlib
import json
import re
import sys
from wiki_core.files import sha256_file, write_text
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

TARGET_CHARS = (8000, 12000)   # 目标块大小
HARD_MAX_CHARS = 16000         # 硬上限


def standalone_caption_number(line: str, kind: str) -> int | None:
    """Return the number of a standalone numbered figure/table caption.

    Compact and spaced forms are both valid (``Fig.3.``, ``Fig. 3.``,
    ``Figure 3.``).  Requiring caption punctuation immediately after the
    number prevents ordinary body references such as ``Fig. 3a shows`` from
    becoming mandatory visual slots.
    """
    if kind == "figure":
        prefix = r"(?:Figure|Fig\.)"
    elif kind == "table":
        prefix = r"Table"
    else:
        raise ValueError(f"unsupported caption kind: {kind}")
    # Two-column PDF conversion can place a caption at the beginning of a
    # Markdown table cell instead of at the beginning of the physical line.
    # Inspect cell starts as well, while still rejecting mid-sentence mentions.
    candidates = [line]
    if "|" in line:
        candidates.extend(cell.strip() for cell in line.split("|") if cell.strip())
    for candidate in candidates:
        match = re.match(
            rf"^\s*{prefix}\s*([S]?\d+)\s*[\.:：]",
            candidate,
            re.IGNORECASE,
        )
        if not match:
            continue
        token = match.group(1)
        if token.upper().startswith("S"):
            return None
        return int(token)
    return None


def standalone_caption_numbers(text: str, kind: str) -> list[int]:
    """Return sorted unique caption numbers using the shared line rule."""
    return sorted({
        number
        for line in text.splitlines()
        if (number := standalone_caption_number(line, kind)) is not None
    })

# ── 章节检测（精简自旧 document.py 的语义守卫）───────────────────────────
_NUMBERED_SECTION_RE = re.compile(
    r'^(?P<number>[1-9]\d?(?:\.[1-9]\d?){0,2})\.?\s+'
    r'(?P<title>[^\W\d_][^\n]{1,119})$'
)
_YEAR_PATTERN = re.compile(r'^\d{4}$')
_MONTH_NAMES = frozenset({
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
})
_MAX_SECTION_NUMBER = 50


def _plausible_numbered_heading(number: str, title: str) -> bool:
    if not number or not title:
        return False
    if _YEAR_PATTERN.match(number.split('.')[0]):
        return False
    if len(title) > 100:
        return False
    if re.search(r'\bet al\.?\s*,?\s*\d{4}', title):
        return False
    if re.match(r'^\d+\s*$', title):
        return False
    if title[0] in ')]},;':
        return False
    if title[0].islower():
        return False
    if re.search(r'[.;].*\S', title):
        return False
    if ',' in title and not re.search(r',\s*(?:and|or)\b', title):
        return False
    if title.split()[0].lower() in _MONTH_NAMES:
        return False
    # 图注/正文续行守卫：标题含谓语动词（"The solid line indicates a
    # power function..."）是图注续行，不是节标题。
    if re.search(
        r'\b(?:indicates?|shows?|illustrates?|depicts?|represents?|'
        r'demonstrates?|displays?|presents?|compares?|plots?|'
        r'determined|calculated)\b',
        title, re.IGNORECASE,
    ):
        return False
    try:
        if int(number.split('.')[0]) > _MAX_SECTION_NUMBER:
            return False
    except ValueError:
        return False
    return True


def detect_sections(body: str) -> list[tuple[str, int]]:
    """返回 [(number, level)]，level: "1"→1, "3.1"→2。语义守卫与旧版一致。

    支持三种标题格式：
      - HESS 拆行（"1\\nIntroduction"、"3.1\\nStream discharge"）
      - LTC Markdown（"## 1. Introduction" / "### 3.1 Methods"）
      - 同行编号（"1. Introduction" / "3.1 Methods"）
    """
    sections = []
    seen: list[str] = []
    lines = body.split("\n")
    standalone_num_re = re.compile(r'^\d+(?:\.\d+)*\.?\s*$')
    for idx, line in enumerate(lines):
        stripped = re.sub(r'^#{1,6}\s*', '', line.strip())
        # LTC 中文译文锚点：## §1 引言 / ### §3.1 方法
        stripped = re.sub(r'^§\s*', '', stripped)
        if not stripped or len(stripped) > 120:
            continue
        nm = _NUMBERED_SECTION_RE.match(stripped)
        if not nm and standalone_num_re.match(stripped):
            # HESS 拆行：独立编号行 + 连续非空行拼接为标题（硬换行
            # 可能把标题截断成多行，如 "Seasonal dynamics of spring
            # discharge, water" + "temperature, and EC"）
            title_parts = []
            j = idx + 1
            while j < len(lines):
                t = lines[j].strip()
                if not t:
                    break
                # 独立编号行（子节/下一章节起始）→ 标题结束
                if standalone_num_re.match(t):
                    break
                # 正文段落行特征：长（≥50，PDF 硬换行约 55-65 字符）且
                # 大写开头 → 标题拼接结束（标题行通常 <50 字符）
                if title_parts and len(t) >= 50 and t[0].isupper():
                    break
                title_parts.append(t)
                j += 1
                if sum(len(p) for p in title_parts) > 120:
                    break
            nxt = " ".join(title_parts)
            if nxt:
                # 表格守卫：拼接标题含独立符号/单位词（"Mean transit
                # time tm day"、"Time to peak tp day"）→ 表格数值行
                if re.search(r'\b(?:tm|tp|day|km|kg)\b', nxt):
                    continue
                if _plausible_numbered_heading(
                    stripped.rstrip('.'), nxt
                ):
                    nm = _NUMBERED_SECTION_RE.match(
                        f"{stripped} {nxt}")
        if not nm:
            continue
        number = nm.group("number")
        title = nm.group("title").strip()
        if not _plausible_numbered_heading(number, title):
            continue
        depth = number.count('.') + 1
        if '.' not in number:
            top = int(number)
            if seen:
                last_top = int(seen[-1].split('.')[0])
                if top != last_top + 1:
                    continue
            seen.append(number)
            sections.append((number, depth))
        else:
            parent = number.rsplit('.', 1)[0]
            if parent not in seen:
                continue
            seen.append(number)
            sections.append((number, depth))
    return sections


# ── References 检测 ────────────────────────────────────────────────────
_REF_HEADING_RE = re.compile(
    r'^(?:#{1,6}\s+)?(?:References|Bibliography|参考文献)\s*$', re.IGNORECASE
)


def separate_references(text: str) -> tuple[str, str | None, int | None]:
    """返回 (body, refs_text, refs_start_line)。支持 References/## References/大小写变体。"""
    # Use the final references heading. Reports and monographs can place
    # appendices after a main bibliography, with another bibliography at the
    # end. Selecting the first heading would silently exclude those appendices
    # from a full-translation plan.
    lines = text.split("\n")
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        if _REF_HEADING_RE.match(line.strip()):
            return "\n".join(lines[:i]), "\n".join(lines[i:]), i
    return text, None, None


# ── 重复运行页眉（DOI/期刊引文/作者 running title）──────────────────────
_RUNNING_HEADER_SHAPES = [
    re.compile(r'^https?://\S+\s*$'),
    re.compile(r'^[^\n]+?,\s*\d{1,4}\s*,\s*\d+(?:\s*[–-]\s*\d+)?\s*,\s*\d{4}\s*$'),
    re.compile(
        r'^[A-Z]\.\s+[A-Z][a-z]+(?:\s+[A-Za-z.]+)*\s+and\s+'
        r'[A-Z]\.\s+[A-Z][a-z]+(?:\s+[A-Za-z.]+)*:\s*.+$'
    ),
]


def repeated_running_headers(text: str) -> list[dict]:
    """返回 [{text, count}]，重复≥2 且匹配页眉形状的行。"""
    from collections import Counter
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    counts = Counter(lines)
    result = []
    for line, n in counts.items():
        if n >= 2 and any(s.match(line) for s in _RUNNING_HEADER_SHAPES):
            result.append({"text": line, "count": n})
    return result


# ── 视觉 slot ──────────────────────────────────────────────────────────
FIGURE_SLOT_RE = re.compile(r'<!--\s*figure-slot:fig_(\d+)\s*-->')
TABLE_SLOT_RE = re.compile(r'<!--\s*table-slot:table_(\d+)\s*-->')
SOURCE_BLOCK_RE = re.compile(r'<!--\s*source-block:(\w+)\s+sha256:([0-9a-f]{64})\s*-->')


def scan_images_dir(images_dir: Path | None) -> dict[str, dict]:
    """扫描 images-dir，按编号 → {visual_id: {path, ext}}。每编号恰好一个文件，否则返回空。"""
    if images_dir is None or not images_dir.exists():
        return {}
    result = {}
    for p in sorted(images_dir.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        m = re.match(r'^(fig|table|Fig|Table)_(\d+)\.(png|jpe?g|gif|webp)$', p.name, re.I)
        if not m:
            continue
        vid = f"{m.group(1).lower()}_{int(m.group(2)):02d}"
        if vid in result:
            return {}  # 双扩展名/重复编号 → 拒绝自动选择（Codex handoff）
        result[vid] = {"path": p.as_posix(), "ext": m.group(3)}
    return result


# ═══════════════════════════════════════════════════════════════════════
# plan
# ═══════════════════════════════════════════════════════════════════════

def _strip_frontmatter(text: str) -> str:
    if text.startswith("---"):
        idx = text.find("\n---", 3)
        if idx != -1:
            return text[idx + 4:]
    return text


def cmd_plan(args) -> int:
    src = Path(args.input)
    if not src.exists():
        print(f"ERROR: input not found: {src}")
        return 2
    raw_bytes = src.read_bytes()
    raw = raw_bytes.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    full_sha = hashlib.sha256(raw_bytes).hexdigest()

    body = _strip_frontmatter(raw)
    body, refs_text, refs_start = separate_references(body)

    # 预处理：删除重复运行页眉（记录清单）
    removed = []
    for item in repeated_running_headers(body):
        removed.append(item)
        for line in body.split("\n"):
            if line.strip() == item["text"]:
                break
    # 实际删除（保留第一处之外的重复？——LTC 要求正文无页眉，全删）
    body_lines = []
    seen_hdr: set[str] = set()
    for line in body.split("\n"):
        t = line.strip()
        if t and any(s.match(t) for s in _RUNNING_HEADER_SHAPES):
            if t in seen_hdr:
                continue
            seen_hdr.add(t)
        body_lines.append(line)
    cleaned = "\n".join(body_lines)

    # 图注行定位（插入 slot）
    caption_nums: list[int] = []
    last_caption_num = 0
    out_lines = []
    for line in cleaned.split("\n"):
        fig_num = standalone_caption_number(line, "figure")
        table_num = standalone_caption_number(line, "table")
        if fig_num is not None:
            if fig_num <= last_caption_num:
                out_lines.append(line)
                continue
            last_caption_num = fig_num
            caption_nums.append(fig_num)
            out_lines.append(f"<!-- figure-slot:fig_{fig_num:02d} -->")
            out_lines.append(line)
        elif table_num is not None:
            out_lines.append(f"<!-- table-slot:table_{table_num:02d} -->")
            out_lines.append(line)
        else:
            out_lines.append(line)
    slotted = "\n".join(out_lines)

    # 切块（P0-3 规则：目标 8-12k，硬上限 16k，优先边界 顶级章节→子章节→空行）
    blocks = _split_blocks(slotted)

    # 视觉路径映射（P0-1）：只映射正文实际有 slot 的图号，
    # 与 images-dir 扫描结果取交集（images-dir 可能含多余图）
    visuals = {}
    images = scan_images_dir(Path(args.images_dir)) if args.images_dir else {}
    fig_slots_in_body = sorted(
        {int(m.group(1)) for m in FIGURE_SLOT_RE.finditer(slotted)})
    for fnum in fig_slots_in_body:
        vid = f"fig_{fnum:02d}"
        if vid in images:
            visuals[vid] = {"visual_id": vid, "path": images[vid]["path"],
                            "slot": f"figure-slot:{vid}", "mode": "embed"}
        else:
            visuals[vid] = {"visual_id": vid, "path": "",
                            "slot": f"figure-slot:{vid}",
                            "mode": "pdf_fallback"}
    # Table slots（无可靠图片 → PDF fallback；有图 → embed）
    table_nums = sorted({int(m.group(1)) for m in TABLE_SLOT_RE.finditer(slotted)})
    for tnum in table_nums:
        vid = f"table_{tnum:02d}"
        if vid in images:
            visuals[vid] = {"visual_id": vid, "path": images[vid]["path"],
                            "slot": f"table-slot:{vid}", "mode": "embed"}
        else:
            visuals[vid] = {"visual_id": vid, "path": "",
                            "slot": f"table-slot:{vid}", "mode": "pdf_fallback"}

    work = Path(args.work_dir)
    (work / "source_blocks").mkdir(parents=True, exist_ok=True)

    plan = {
        "authoritative_source_sha256": full_sha,
        "removed_running_headers": removed,
        "reference_start_line": refs_start,
        "blocks": [],
        "visuals": visuals,
        "source_path": src.as_posix(),
        "work_dir": work.as_posix(),
    }
    for i, (start, end) in enumerate(blocks):
        bid = f"B{i:03d}"
        block_text = slotted[start:end].strip("\n")
        bsrc = work / "source_blocks" / f"{bid}.md"
        write_text(bsrc, block_text + "\n")
        block_sha = sha256_file(bsrc)
        plan["blocks"].append({
            "block_id": bid,
            "source_sha256": block_sha,
            "source_path": f"source_blocks/{bid}.md",
            "output_path": f"sections/{bid}_zh.md",
            "char_count": len(block_text),
        })

    (work / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.json:
        print(json.dumps({
            "status": "ok", "blocks": len(blocks),
            "full_sha": full_sha, "removed_headers": removed,
            "visuals": list(visuals),
        }, ensure_ascii=False, indent=1))
    else:
        print(f"plan: {len(blocks)} blocks, {len(visuals)} visuals, "
              f"refs at line {refs_start}")
        for b in plan["blocks"]:
            print(f"  {b['block_id']}: {b['char_count']} chars "
                  f"sha={b['source_sha256'][:12]}")
    return 0


def _split_blocks(text: str) -> list[tuple[int, int]]:
    """按 P0-3 规则切块。返回 [(start, end)] 行号边界（基于字符偏移）。"""
    # 简化实现：按段落（\n\n）累积，优先在章节边界断开
    paras = text.split("\n\n")
    blocks = []
    current = []
    current_len = 0
    for para in paras:
        plen = len(para)
        if current and (current_len + plen > HARD_MAX_CHARS):
            blocks.append(("\n\n".join(current)))
            current, current_len = [para], plen
        elif current and current_len + plen > TARGET_CHARS[1]:
            # 检查是否以章节边界结尾
            blocks.append("\n\n".join(current))
            current, current_len = [para], plen
        else:
            current.append(para)
            current_len += plen
    if current:
        blocks.append("\n\n".join(current))
    # 转为字符偏移
    result = []
    offset = 0
    for b in blocks:
        start = text.find(b, offset)
        end = start + len(b)
        result.append((start, end))
        offset = end
    return result


# ═══════════════════════════════════════════════════════════════════════
# assemble
# ═══════════════════════════════════════════════════════════════════════

def cmd_assemble(args) -> int:
    work = Path(args.work_dir)
    plan_path = work / "plan.json"
    if not plan_path.exists():
        print("ERROR: plan.json not found — run plan first")
        return 2
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    # 整篇 SHA 校验
    src = Path(plan["source_path"])
    if not src.exists():
        print(f"ERROR: source missing: {src}")
        return 2
    current_full = sha256_file(src)
    if current_full != plan["authoritative_source_sha256"]:
        print("ERROR: authoritative source SHA changed — re-run plan")
        return 2

    # block SHA + fragment 声明校验
    fragments = []
    seen_bids = set()
    for b in plan["blocks"]:
        bid = b["block_id"]
        bsrc = work / b["source_path"]
        if not bsrc.exists():
            print(f"ERROR: missing source block {bid}")
            return 2
        current_block_sha = sha256_file(bsrc)
        if current_block_sha != b["source_sha256"]:
            print(f"ERROR: source block {bid} SHA changed")
            return 2
        frag = work / b["output_path"]
        if not frag.exists():
            print(f"ERROR: missing fragment {bid} ({frag})")
            return 2
        frag_text = frag.read_text(encoding="utf-8")
        m = SOURCE_BLOCK_RE.match(frag_text)
        if not m:
            print(f"ERROR: fragment {bid} missing source-block marker")
            return 2
        if m.group(1) != bid or m.group(2) != b["source_sha256"]:
            print(f"ERROR: fragment {bid} marker mismatch "
                  f"(declared={m.group(1)}/{m.group(2)[:12]})")
            return 2
        if bid in seen_bids:
            print(f"ERROR: duplicate block {bid}")
            return 2
        seen_bids.add(bid)
        # 移除 marker 行（不进入正式译文）
        frag_body = frag_text[len(m.group(0)):].lstrip("\n")
        fragments.append(frag_body)

    # 槽位校验：无缺失/重复/错序
    slot_re = re.compile(r'<!--\s*(?:figure|table)-slot:[\w]+\s*-->')
    seen_slots = []
    for frag in fragments:
        for sm in slot_re.finditer(frag):
            # 规范化：去掉 <!-- --> 包裹，与 plan.json 的 slot 字段值一致
            seen_slots.append(re.sub(r'^<!--\s*|\s*-->$', '', sm.group(0)))
    dup_slots = {s for s in seen_slots if seen_slots.count(s) > 1}
    if dup_slots:
        print(f"ERROR: duplicate slots: {dup_slots}")
        return 2
    expected_slots = [v["slot"] for v in plan["visuals"].values()]
    if sorted(seen_slots) != sorted(expected_slots):
        print(f"ERROR: slot set mismatch — expected {expected_slots}, got {seen_slots}")
        return 2

    # 替换 slot → 图片链接 / PDF fallback
    body = "\n\n".join(fragments)
    for vid, v in plan["visuals"].items():
        slot = v["slot"]
        if v["mode"] == "embed":
            replacement = f"![[{v['path']}]]"
        else:
            num = vid.split("_")[1].lstrip("0") or "1"
            kind = "图" if vid.startswith("fig") else "表"
            replacement = f"（原图见 PDF {kind} {num}）"
        body = body.replace(f"<!-- {slot} -->", replacement)

    # References 复制（规则：不复制源标题；只输出一个 ## References；统一 LF）
    raw = src.read_text(encoding="utf-8")
    raw_body, refs_text, _ = separate_references(_strip_frontmatter(raw))
    if refs_text:
        refs_lines = refs_text.split("\n")
        # 排除源 References 标题行（避免双重标题）
        if refs_lines and _REF_HEADING_RE.match(refs_lines[0].strip()):
            refs_lines = refs_lines[1:]
        refs_normalized = "\n".join(l.rstrip() for l in refs_lines).strip("\n")
        refs_section = "\n\n## References\n\n" + refs_normalized
    else:
        refs_section = ""

    translator = getattr(args, "translator", None)
    if translator not in {"claude-code", "codex"}:
        print("ERROR: translator must be explicitly set to claude-code or codex")
        return 2

    # frontmatter（quality: pending_verification）
    fm = (
        "---\n"
        "type: converted_translation\n"
        "source_role: reading_aid\n"
        "language: zh\n"
        "translation_mode: semantic_full\n"
        "translation_status: draft\n"
        "translation_quality: pending_verification\n"
        "translation_date: \"" + args.translation_date + "\"\n"
        f"source_id: {args.source_id}\n"
        f"translator: {translator} (lean LTC)\n"
        f"translation_of: \"{plan['source_path']}\"\n"
        f"authoritative_source: \"{plan['source_path']}\"\n"
        f"authoritative_source_sha256: \"{plan['authoritative_source_sha256']}\"\n"
        "notes: >-\n"
        "  Paragraph-level mirror translation via lean LTC flow.\n"
        "  Reading aid only. Original English MD is the authoritative source.\n"
        "---\n"
    )

    assembled = fm + "\n" + body + refs_section
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_text(out, assembled)
    print(f"assemble: OK → {out} ({len(assembled)} chars, "
          f"{len(seen_slots)} slots replaced)")
    return 0


# ═══════════════════════════════════════════════════════════════════════
# verify
# ═══════════════════════════════════════════════════════════════════════

def _normalize_refs(text: str) -> str:
    """统一 LF + 去行尾空白 + 去首尾空行 + 排除 References 标题行；
    不删内部空行、不改内部文本。"""
    lines = text.split("\n")
    if lines and _REF_HEADING_RE.match(lines[0].strip()):
        lines = lines[1:]
    return "\n".join(l.rstrip() for l in lines).strip("\n")


def _promote_translation_quality(path: Path) -> bool:
    """Atomically promote one verified candidate from pending to acceptable."""
    raw = path.read_text(encoding="utf-8")
    pending = "translation_quality: pending_verification"
    acceptable = "translation_quality: acceptable"
    if acceptable in raw and pending not in raw:
        return False
    if raw.count(pending) != 1:
        raise ValueError("expected exactly one pending translation_quality field")

    updated = raw.replace(pending, acceptable, 1)
    write_text(path, updated)
    return True


def quantitative_review(original: str, translation: str) -> dict:
    """Review signal only: compare signed scientific quantities outside references."""
    from collections import Counter
    from decimal import Decimal
    pattern = re.compile(
        r"(?<![A-Za-z0-9_.])([<>≤≥]=?|≈|=)?\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)"
        r"\s*(%|°C|m[³3]/s|mm/d|mg/L|m/s|mm|km|cm|m|s|h|d|days?)?(?![A-Za-z0-9_])")
    def scan(text):
        text = re.sub(r"!\[\[.*?\]\]|<!--.*?-->", "", text, flags=re.S)
        for op, val, unit in pattern.findall(text.replace("−", "-").replace("％", "%")):
            if unit or op or "." in val or "e" in val.lower() or val.startswith("-"):
                yield op + str(Decimal(val).normalize()) + unit.replace("³", "3")
    a, b = Counter(scan(original)), Counter(scan(translation))
    return {"missing_or_changed": dict(a-b), "added_or_changed": dict(b-a),
            "requires_review": a != b}


def cmd_verify(args) -> int:
    en_path, zh_path = Path(args.en), Path(args.zh)
    blocking: list[str] = []
    warnings: list[str] = []
    promote_quality = bool(getattr(args, "promote_quality", False))
    quality_promoted = False

    en_raw = en_path.read_text(encoding="utf-8")
    zh_raw = zh_path.read_text(encoding="utf-8")

    # 1. frontmatter
    if yaml is None:
        blocking.append("yaml not available")
    else:
        try:
            parts = zh_raw.split("---", 2)
            fm = yaml.safe_load(parts[1]) if len(parts) >= 3 else {}
            for key in ("type", "source_role", "language", "translation_status",
                        "translation_quality", "source_id", "translation_date",
                        "translation_of", "authoritative_source_sha256"):
                if key not in fm:
                    blocking.append(f"frontmatter_missing: {key}")
            quality = fm.get("translation_quality")
            if quality not in {"pending_verification", "acceptable"}:
                blocking.append(f"translation_quality_invalid: {quality}")
            # pending 只能由本次成功验证显式提升，不能作为正式译文发布。
            if quality == "pending_verification" and not promote_quality:
                blocking.append("translation_quality_pending")
        except Exception as e:
            blocking.append(f"frontmatter_unparsable: {e}")

    # 2. 章节锚点对应
    en_body, _, _ = separate_references(_strip_frontmatter(en_raw))
    zh_body, zh_refs, _ = separate_references(_strip_frontmatter(zh_raw))
    en_sections = detect_sections(en_body)
    zh_sections = detect_sections(zh_body)
    # A single detected source anchor is not a reliable outline: long reports
    # with unnumbered headings often contain numbered list/table rows that look
    # like one section. Only enforce outline parity when the source exposes at
    # least two coherent numbered anchors.
    if len(en_sections) >= 2 and en_sections != zh_sections:
        en_only = [s for s in en_sections if s not in zh_sections]
        zh_only = [s for s in zh_sections if s not in en_sections]
        if en_only:
            blocking.append(f"section_missing: {[s[0] for s in en_only]}")
        if zh_only:
            blocking.append(f"section_unexpected: {[s[0] for s in zh_only]}")
    elif len(en_sections) < 2 and en_sections != zh_sections:
        warnings.append("section_check_skipped_insufficient_source_anchors")

    # 3. 公式/代码块计数
    for name in ("$$", "```"):
        en_n = en_body.count(name)
        zh_n = zh_body.count(name)
        if name == "```" and (zh_n % 2 != 0 or zh_n != en_n):
            blocking.append(f"code_block_mismatch: en={en_n} zh={zh_n}")
        elif name == "$$" and zh_n != en_n:
            blocking.append(f"formula_block_mismatch: en={en_n} zh={zh_n}")

    # 4. References 归一化 SHA（排除标题）
    en_refs_sha = hashlib.sha256(
        _normalize_refs(refs_of(en_raw)).encode()).hexdigest() if refs_of(en_raw) else ""
    zh_refs_sha = hashlib.sha256(
        _normalize_refs(refs_of(zh_raw)).encode()).hexdigest() if refs_of(zh_raw) else ""
    if en_refs_sha and zh_refs_sha and en_refs_sha != zh_refs_sha:
        blocking.append("references_mismatch")
    elif bool(en_refs_sha) != bool(zh_refs_sha):
        blocking.append("references_presence_mismatch")

    # 5. 引文计数
    # 支持半角 (Author, Year) 与全角 （Author, Year）——引用内容不变，
    # 仅括号形式随译文语言本地化
    cite_re = re.compile(r'[（(][A-Z][A-Za-z]+.*?\d{4}[）)]')
    en_cites = len(cite_re.findall(en_body))
    zh_cites = len(cite_re.findall(zh_body))
    if zh_cites < en_cites - 2:
        blocking.append(f"citation_count: en={en_cites} zh={zh_cites}")

    # 6. 字符比 warning
    en_chars = len(re.sub(r'\s', '', en_body))
    zh_chars = len(re.sub(r'\s', '', zh_body))
    ratio = zh_chars / en_chars if en_chars else 0
    if not (0.25 <= ratio <= 1.20):
        warnings.append(f"char_ratio_out_of_range: {ratio:.3f} (0.25-1.20)")

    # 7. 每个图表编号有嵌入或 fallback + 无 slot 残留
    #    支持 Figure/Fig. 双前缀与 S 前缀图号（补充图 S1/S5）；防 int("S5") 异常
    embeds = re.findall(r'!\[\[([^\]]+)\]\]', zh_body)
    embedded_fig_nums = {int(m.group(1)) for m in
                         re.finditer(r'fig_(\d+)', " ".join(embeds))}
    fallback_fig_nums = {int(m.group(1)) for m in re.finditer(
        r'原图见\s*PDF\s*图\s*(\d+)', zh_body)}
    fig_nums = sorted(embedded_fig_nums | fallback_fig_nums)
    expected_figs = standalone_caption_numbers(en_body, "figure")
    if fig_nums != expected_figs:
        missing = [n for n in expected_figs if n not in fig_nums]
        blocking.append(f"figure_embed_mismatch: expected={expected_figs} "
                        f"represented={fig_nums} missing={missing}")
    # 多表逐一检查：每张表必须有对应 fallback 注记（"原图见 PDF 表 N"）
    expected_tables = standalone_caption_numbers(en_body, "table")
    for tnum in expected_tables:
        if f"原图见 PDF 表 {tnum}" not in zh_body and \
           f"原图见 PDF 表{tnum}" not in zh_body:
            blocking.append(f"table_fallback_missing: {tnum}")
    for pat, name in [(FIGURE_SLOT_RE, "figure-slot"), (TABLE_SLOT_RE, "table-slot"),
                      (SOURCE_BLOCK_RE, "source-block")]:
        if pat.search(zh_raw):
            blocking.append(f"{name}_residue")

    # 8. 图片文件存在 + manifest checksum 门（--manifest 提供时强制校验）
    images_dir = Path(args.images_dir) if args.images_dir else None
    manifest_checksums = {}
    if getattr(args, "manifest", None):
        mpath = Path(args.manifest)
        if not mpath.exists():
            blocking.append(f"manifest_missing: {mpath}")
        else:
            try:
                mdata = json.loads(mpath.read_text(encoding="utf-8"))
                for item in mdata.get("visuals", []):
                    vid = item.get("visual_id", "")
                    if item.get("checksum"):
                        manifest_checksums[vid] = item["checksum"]
            except Exception as e:
                blocking.append(f"manifest_unparsable: {e}")
    for emb in embeds:
        p = Path(emb)
        if images_dir:
            p = images_dir / p.name
        if not p.exists():
            blocking.append(f"image_missing: {emb}")
            continue
        if manifest_checksums:
            # 从嵌入路径推导 visual_id（fig_1.png → fig_01 / fig_1 兼容）
            m = re.match(r'^(fig|table)_(\d+)\.', p.name, re.I)
            if m:
                kind, num = m.group(1).lower(), int(m.group(2))
                vid = f"{kind}_{num:02d}"
                # 兼容 v3.7 遗留 manifest（fig_1）与新格式（fig_01）
                expected = manifest_checksums.get(
                    vid) or manifest_checksums.get(f"{kind}_{num}")
                if expected:
                    actual = sha256_file(p)[:16]
                    if actual != expected:
                        blocking.append(
                            f"image_checksum_mismatch: {p.name} "
                            f"(manifest={expected} actual={actual})")

    # 9. 页眉噪声
    noise = repeated_running_headers(zh_body)
    if noise:
        noise_desc = ", ".join(
            f"{n['text'][:30]}x{n['count']}" for n in noise)
        blocking.append(f"running_header_noise: {noise_desc}")

    # 10. source SHA（按磁盘字节计算，与 plan/assemble 一致）
    en_sha = sha256_file(en_path)
    try:
        parts = zh_raw.split("---", 2)
        fm = yaml.safe_load(parts[1]) if len(parts) >= 3 else {}
        declared = fm.get("authoritative_source_sha256", "")
        if declared and declared != en_sha:
            blocking.append("authoritative_source_sha_mismatch")
        elif not declared:
            warnings.append("authoritative_source_sha256_missing (legacy)")
    except Exception:
        pass

    numeric = quantitative_review(en_body, zh_body)
    if getattr(args, "review_quantities", False) and numeric["requires_review"]:
        warnings.append("quantitative_review_needed: inspect signs, exponents, units and inequalities")
        if promote_quality:
            blocking.append("separate_manual_quantitative_review_before_promotion")
    if not blocking and promote_quality:
        try:
            quality_promoted = _promote_translation_quality(zh_path)
        except (OSError, ValueError) as exc:
            blocking.append(f"translation_quality_promotion_failed: {exc}")

    status = "FAIL" if blocking else ("PASS_WARN" if warnings else "PASS")
    code = 2 if blocking else (1 if warnings else 0)
    if args.json:
        print(json.dumps({
            "status": status, "blocking": blocking, "warnings": warnings,
            "quantity_review": numeric,
            "stats": {"en_chars": en_chars, "zh_chars": zh_chars,
                      "char_ratio": round(ratio, 3),
                      "en_cites": en_cites, "zh_cites": zh_cites,
                      "sections": len(en_sections),
                      "quality_promoted": quality_promoted},
        }, ensure_ascii=False, indent=1))
    else:
        print(f"verify: {status} ({code})")
        for b in blocking:
            print(f"  BLOCK: {b}")
        for w in warnings:
            print(f"  WARN : {w}")
    return code


def refs_of(text: str) -> str | None:
    _, refs, _ = separate_references(_strip_frontmatter(text))
    return refs


# ═══════════════════════════════════════════════════════════════════════
def main() -> int:
    ap = argparse.ArgumentParser(description="translate-verify: lean LTC mechanical layer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan")
    p.add_argument("--input", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--images-dir")
    p.add_argument("--json", action="store_true")

    a = sub.add_parser("assemble")
    a.add_argument("--work-dir", required=True)
    a.add_argument("--output", required=True)
    a.add_argument("--source-id", required=True)
    a.add_argument("--translation-date", required=True)
    a.add_argument("--translator", required=True,
                   choices=("claude-code", "codex"))
    a.add_argument("--images-dir")

    v = sub.add_parser("verify")
    v.add_argument("--en", required=True)
    v.add_argument("--zh", required=True)
    v.add_argument("--images-dir")
    v.add_argument("--manifest",
                   help="visual_manifest.json — 校验嵌入图 checksum")
    v.add_argument(
        "--promote-quality", action="store_true",
        help="after all gates pass, atomically set pending_verification to acceptable",
    )
    v.add_argument("--review-quantities", action="store_true",
                   help="flag changed signed quantities, inequalities or units for human review")
    v.add_argument("--json", action="store_true")

    args = ap.parse_args()
    if args.cmd == "plan":
        return cmd_plan(args)
    if args.cmd == "assemble":
        return cmd_assemble(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
