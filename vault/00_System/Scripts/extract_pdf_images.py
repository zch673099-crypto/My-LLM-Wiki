#!/usr/bin/env python3
"""Extract embedded images from a PDF using PyMuPDF (fitz).

Two modes:

1. Basic mode (backward-compatible):
   python extract_pdf_images.py --input <pdf> --output-dir <dir> [--prefix <name>] [--min-size <bytes>]
   → Extracts all images, names them {prefix}_p{page:02d}_img{idx:02d}.{ext}

2. Auto-figures mode (new):
   python extract_pdf_images.py --input <pdf> --output-dir <dir> --auto-figures --figure-count N [--skip-pages 1,2]
   → Filters non-figure images (branding, logos, duplicates), validates count matches N,
     names output Fig_01.ext, Fig_02.ext... in sequential order.
     On mismatch: outputs JSON diagnostic, exit 2, writes NO figure files.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

try:
    import fitz
except ImportError:
    print("ERROR: PyMuPDF (fitz) not installed.", file=sys.stderr)
    sys.exit(1)


def md5(data):
    return hashlib.md5(data).hexdigest()


def aspect_ratio_from_bytes(img_bytes, ext):
    """Estimate aspect ratio from image bytes. Returns (w, h) or (0,0) if unparseable."""
    try:
        import struct
        if ext in ("jpeg", "jpg"):
            # Scan for SOF marker
            data = img_bytes
            i = 0
            while i < len(data) - 9:
                if data[i] == 0xFF and data[i+1] == 0xC0:  # SOF0
                    h = struct.unpack(">H", data[i+5:i+7])[0]
                    w = struct.unpack(">H", data[i+7:i+9])[0]
                    return (w, h)
                i += 1
        elif ext == "png":
            w = struct.unpack(">I", img_bytes[16:20])[0]
            h = struct.unpack(">I", img_bytes[20:24])[0]
            return (w, h)
    except Exception:
        pass
    return (0, 0)


def is_banner_aspect(w, h, size_threshold=50000):
    """Detect extreme aspect ratios typical of header/footer banners."""
    if w <= 0 or h <= 0:
        return False
    ratio = max(w, h) / (min(w, h) + 1)
    return ratio > 10


def extract_images(pdf_path, output_dir, prefix=None, min_size=3000,
                   auto_figures=False, figure_count=None, skip_pages=None):
    """Extract images from PDF.

    Returns dict with keys:
      success: bool
      saved: list of (page, filename, size_bytes)  [if success]
      diagnostic: dict  [if not success in auto_figures mode]
    """
    output_dir = Path(output_dir)
    skip_pages = set(skip_pages or [])

    if prefix is None:
        prefix = Path(pdf_path).stem

    doc = fitz.open(pdf_path)
    raw_images = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        images = page.get_images(full=True)
        for img_idx, img in enumerate(images):
            xref = img[0]
            try:
                base = doc.extract_image(xref)
                img_bytes = base["image"]
                ext = base["ext"]
            except Exception:
                continue
            if len(img_bytes) < min_size:
                continue
            fname = f"{prefix}_p{page_num+1:02d}_img{img_idx:02d}.{ext}"
            raw_images.append({
                "page": page_num + 1,
                "idx": img_idx,
                "fname": fname,
                "ext": ext,
                "bytes": img_bytes,
                "size": len(img_bytes),
                "md5": md5(img_bytes),
            })

    doc.close()

    # In basic mode, just write all images
    if not auto_figures:
        output_dir.mkdir(parents=True, exist_ok=True)
        saved = []
        for img in raw_images:
            fpath = output_dir / img["fname"]
            fpath.write_bytes(img["bytes"])
            saved.append((img["page"], img["fname"], img["size"]))
        return {"success": True, "saved": saved}

    # ── Auto-figures mode: multi-layer filtering ──

    pipeline = {"raw_extracted": len(raw_images)}
    images = raw_images[:]

    # Layer 1: Dedup by MD5
    seen = set()
    deduped = []
    for img in images:
        if img["md5"] not in seen:
            seen.add(img["md5"])
            deduped.append(img)
    pipeline["after_dedup"] = len(deduped)
    images = deduped

    # Layer 2: Skip specified pages
    if skip_pages:
        images = [img for img in images if img["page"] not in skip_pages]
    pipeline["after_skip_pages"] = len(images)

    # Layer 3: Min size (already applied above, just tracking)
    pipeline["after_min_size"] = len(images)

    # Layer 4: Banner aspect ratio
    non_banner = []
    for img in images:
        w, h = aspect_ratio_from_bytes(img["bytes"], img["ext"])
        if is_banner_aspect(w, h, 50000) and img["size"] < 50000:
            img["filter"] = "aspect-ratio"
            img["kept"] = False
        else:
            img["kept"] = True
            non_banner.append(img)
    pipeline["after_aspect_ratio"] = len(non_banner)
    images = non_banner

    pipeline["final"] = len(images)

    # ── Count validation ──
    if figure_count is not None and len(images) != figure_count:
        # Build diagnostic
        all_imgs = []
        for img in raw_images:
            entry = {
                "page": img["page"],
                "file": img["fname"],
                "bytes": img["size"],
                "kept": img.get("kept", False),
            }
            if not entry["kept"]:
                # Determine which filter excluded it
                if img["size"] < min_size:
                    entry["filter"] = "min-size"
                elif img["page"] in skip_pages:
                    entry["filter"] = "skip-page"
                elif img.get("filter"):
                    entry["filter"] = img["filter"]
                else:
                    entry["filter"] = "dedup"
            all_imgs.append(entry)

        # Suggest a fix
        suggested = None
        if skip_pages and pipeline["after_skip_pages"] < figure_count:
            # Adding back pages might help — try reducing skip_pages
            suggested = {
                "action": "retry",
                "change": "skip_pages",
                "from": sorted(list(skip_pages)),
                "to": sorted(list(skip_pages))[:-1] or [0],
                "reason": f"Reducing skip_pages may recover {pipeline['after_skip_pages'] - figure_count + len(skip_pages)} missing image(s)"
            }
        elif pipeline["raw_extracted"] >= figure_count:
            suggested = {
                "action": "retry",
                "change": "skip_pages",
                "from": sorted(list(skip_pages)) if skip_pages else [],
                "to": [],
                "reason": "Try skip_pages=[] (no pages skipped) to see if missing images are on early pages"
            }

        diagnostic = {
            "status": "mismatch",
            "expected": figure_count,
            "pipeline": pipeline,
            "skip_pages_used": sorted(list(skip_pages)) if skip_pages else [],
            "min_size_used": min_size,
            "images": all_imgs,
            "suggested_fix": suggested,
        }
        return {"success": False, "diagnostic": diagnostic}

    # ── Success: write with Fig_NN naming ──
    output_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for i, img in enumerate(images):
        fig_num = i + 1
        fname = f"Fig_{fig_num:02d}.{img['ext']}"
        fpath = output_dir / fname
        fpath.write_bytes(img["bytes"])
        saved.append((img["page"], fname, img["size"]))

    return {"success": True, "saved": saved}


def caption_nums(captions_md: str) -> list[int]:
    """提取英文 Converted MD 中的独立图注编号（standalone 行）。

    排除正文引用：
      - "Fig. 3a), (2) applying..."（编号后跟字母，不匹配）
      - "Fig. 1. This gives a rough estimate..."（编号重复正文句，
        图注编号必须严格递增，重复/回退行跳过）
    返回按出现顺序、严格递增的图号列表。
    """
    text = Path(captions_md).read_text(encoding="utf-8")
    lines = text.split("\n")
    nums = []
    for i, line in enumerate(lines):
        m = re.match(r'^(?:Figure|Fig\.)\s+([S]?)(\d+)[\.:：]?(?:\s|$)', line.strip())
        if not m:
            continue
        n = int(m.group(2))
        prev = lines[i - 1].strip() if i > 0 else ""
        # 段落起始：前行为空或纯数字页码（PDF 转换噪声）
        starts_para = (not prev) or bool(re.fullmatch(r'\d{1,4}', prev))
        if nums and n <= nums[-1]:
            # 编号回退：独立段落的回退是真实错序/异常（保留以触发
            # mismatch → Codex）；段落中间的回退是正文引用行
            # （如 "Fig. 1. This gives a rough estimate..."）跳过。
            if starts_para:
                nums.append(n)
            continue
        nums.append(n)
    return nums


def _check_captions(captions_md: str, result: dict, figure_count: int) -> dict:
    """图注交叉校验（确定性，不宣称语义匹配）。

    只验证：
      - 图注编号集合（数量 + 是否连续/符合源文实际序列）
      - 提取图片数量
      - 提取文件顺序（按页遍历）
      - 基本尺寸与重复 checksum（已有过滤链）

    返回 {"ok": bool, "mismatch_type": ..., ...}；不一致时 exit 2 触发
    Codex 视觉复核。
    """
    expected = caption_nums(captions_md)
    extracted = [fname for _, fname, _ in result.get("saved", [])]

    check = {
        "ok": True,
        "expected_captions": expected,
        "expected_count": len(expected),
        "extracted_sequence": extracted,
        "extracted_count": len(extracted),
        "pipeline": result.get("diagnostic", {}).get("pipeline", {}),
    }

    if not expected:
        check.update({"ok": False, "mismatch_type": "no_captions_found",
                      "details": "no standalone Figure/Fig. N captions in source"})
        return check

    # 数量
    if len(expected) != figure_count or len(extracted) != figure_count:
        check.update({
            "ok": False, "mismatch_type": "count",
            "details": (f"captions={len(expected)} expected_count={figure_count} "
                        f"extracted={len(extracted)}"),
        })
        return check

    # 顺序：提取序列（PDF 页序）图号应严格递增
    if expected != sorted(expected):
        check.update({
            "ok": False, "mismatch_type": "caption_order",
            "details": f"caption numbers not sequential: {expected}",
        })
        return check

    # 提取文件序列（按 PDF 页遍历命名 Fig_01..Fig_NN）与图号一一对应
    extracted_nums = []
    for fname in extracted:
        m = re.match(r'^Fig_(\d+)\.[a-zA-Z]+$', fname)
        if not m:
            check.update({
                "ok": False, "mismatch_type": "order",
                "details": f"unexpected filename pattern: {fname}",
            })
            return check
        extracted_nums.append(int(m.group(1)))
    if extracted_nums != list(range(1, len(expected) + 1)):
        check.update({
            "ok": False, "mismatch_type": "order",
            "details": (f"extracted sequence {extracted_nums} does not align "
                        f"with caption sequence 1..{len(expected)}"),
        })
        return check

    return check


def main():
    parser = argparse.ArgumentParser(
        description="Extract embedded images from a PDF using PyMuPDF"
    )
    parser.add_argument("--input", required=True, help="Path to source PDF")
    parser.add_argument("--output-dir", required=True,
                        help="Directory to save extracted images")
    parser.add_argument("--prefix", default=None,
                        help="Filename prefix (default: derived from PDF stem)")
    parser.add_argument("--min-size", type=int, default=3000,
                        help="Minimum image size in bytes (default: 3000)")
    parser.add_argument("--auto-figures", action="store_true",
                        help="Enable auto-figure detection, filtering, and sequential naming")
    parser.add_argument("--figure-count", type=int, default=None,
                        help="Expected number of figures (required for --auto-figures validation)")
    parser.add_argument("--captions-file", default=None,
                        help="English Converted MD for caption cross-check "
                             "(only with --auto-figures)")
    parser.add_argument("--skip-pages", type=str, default=None,
                        help="Comma-separated page numbers to skip (e.g. '1,2')")
    parser.add_argument("--json", action="store_true",
                        help="Output diagnostic as JSON (for Claude Code consumption)")
    args = parser.parse_args()

    pdf_path = Path(args.input)
    if not pdf_path.exists():
        print(f"ERROR: PDF not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)
    if not pdf_path.suffix.lower() == ".pdf":
        print(f"ERROR: Not a PDF: {pdf_path}", file=sys.stderr)
        sys.exit(1)

    output_dir = Path(args.output_dir)

    if args.prefix is None:
        args.prefix = pdf_path.stem

    skip_pages = None
    if args.skip_pages:
        skip_pages = [int(x.strip()) for x in args.skip_pages.split(",") if x.strip()]

    if args.auto_figures and args.figure_count is None:
        print("ERROR: --auto-figures requires --figure-count", file=sys.stderr)
        sys.exit(1)

    # ── 原子提取：先写临时 staging 目录，验证（数量/caption）PASS 后才
    #    发布到真实 output_dir；失败时 staging 自动清理，不留下错误图片 ──
    import shutil as _shutil
    import tempfile as _tempfile
    staging = Path(_tempfile.mkdtemp(prefix="extract_staging_"))
    try:
        result = extract_images(
            pdf_path, staging, args.prefix, args.min_size,
            auto_figures=args.auto_figures,
            figure_count=args.figure_count,
            skip_pages=skip_pages,
        )

        # ── Caption cross-check (only claims: caption number set, count,
        #    extraction order, basic size/checksum — NOT semantic matching) ──
        caption_check = None
        if args.auto_figures and args.captions_file:
            cap_path = Path(args.captions_file)
            if not cap_path.exists():
                print(f"ERROR: captions file not found: {cap_path}",
                      file=sys.stderr)
                sys.exit(1)
            caption_check = _check_captions(
                cap_path, result, args.figure_count)

        if result["success"] and (caption_check is None or caption_check["ok"]):
            # 验证通过 → 原子发布到 output_dir
            output_dir.mkdir(parents=True, exist_ok=True)
            for f in staging.iterdir():
                if f.is_file():
                    _shutil.move(str(f), output_dir / f.name)
            saved = result["saved"]
            print(f"PDF: {pdf_path}")
            print(f"Output: {output_dir}")
            if args.auto_figures:
                print(f"Mode: auto-figures (expected {args.figure_count})")
                if args.captions_file:
                    print(f"Caption cross-check: OK "
                          f"({len(caption_nums(args.captions_file))} captions)")
                if skip_pages:
                    print(f"Skip pages: {skip_pages}")
            print(f"\nExtracted {len(saved)} image(s):")
            for page, fname, size in saved:
                print(f"  Page {page:2d}: {fname:30s} ({size/1024:.0f} KB)")
            return 0
        elif caption_check is not None and not caption_check["ok"]:
            # Caption mismatch: exit 2, trigger Codex handoff; staging
            # 目录自动清理，错误图片不会落盘
            if args.json:
                print(json.dumps(caption_check, indent=2, ensure_ascii=False))
            else:
                print("=== CAPTION CROSS-CHECK MISMATCH ===", file=sys.stderr)
                print(f"Type: {caption_check['mismatch_type']}", file=sys.stderr)
                print(f"Expected captions: {caption_check['expected_captions']}",
                      file=sys.stderr)
                print(f"Extracted sequence: {caption_check['extracted_sequence']}",
                      file=sys.stderr)
            return 2
        else:
            diag = result["diagnostic"]
            if args.json:
                print(json.dumps(diag, indent=2, ensure_ascii=False))
            else:
                # Human-readable summary (for terminal use)
                print(f"=== FIGURE COUNT MISMATCH ===", file=sys.stderr)
                print(f"Expected: {diag['expected']}", file=sys.stderr)
                print(f"Pipeline: raw={diag['pipeline']['raw_extracted']}",
                      f"→ dedup={diag['pipeline']['after_dedup']}",
                      f"→ skip_pages={diag['pipeline']['after_skip_pages']}",
                      f"→ min_size={diag['pipeline']['after_min_size']}",
                      f"→ aspect={diag['pipeline']['after_aspect_ratio']}",
                      f"→ final={diag['pipeline']['final']}", file=sys.stderr)
                if diag.get("suggested_fix"):
                    fix = diag["suggested_fix"]
                    print(f"\nSuggested fix: {fix['change']} {fix['from']} → {fix['to']}",
                          file=sys.stderr)
                    print(f"  {fix['reason']}", file=sys.stderr)
            return 2
    finally:
        _shutil.rmtree(staging, ignore_errors=True)

if __name__ == "__main__":
    sys.exit(main())
