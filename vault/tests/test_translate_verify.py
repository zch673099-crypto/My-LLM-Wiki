"""测试 translate_verify.py — 精简 LTC 翻译管线的机械层。

覆盖：章节检测（HESS 拆行/LTC Markdown）、slot 缺失/重复/错序、
References 变化、CRLF/LF 归一化、重复页眉、图片不存在、
Table fallback、source SHA 不匹配、assemble 章节缺失/重复、
block SHA 改变拒绝、双扩展名拒绝自动选择。
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "00_System/Scripts")
import translate_verify as tv

_HESS_SPLIT = """1
Introduction

Alpine karst introduction text.

2
Study Site

The study area is located in the Rocky Mountains.

3
Methods

3.1
Stream discharge and physical parameters

The WKS was continuously monitored from 2017 to 2023.

3.2
Water sampling and analysis

A total of 125 spring water samples were collected.

4
Results

4.1
Dye tracer tests

Tracer breakthrough curves were analyzed.

5
Discussion

Residence time of groundwater is discussed.

6
Conclusion

The conduit network controls the response.
"""

_EN_BODY = """## 1. Introduction

Intro text with citation (Smith, 2020).

$$ E = mc^2 $$

```python
x = 1
```

## 2. Methods

Methods text with citation (Jones, 2021).

Figure 1. First figure caption.

Body paragraph after figure.

Table 1. First table caption.

## 3. Results

Results text.

## References

Smith, A., 2020. Reference one.
Jones, B., 2021. Reference two.
"""

_ZH_GOOD = """---
type: converted_translation
source_role: reading_aid
language: zh
translation_status: draft
translation_quality: acceptable
translation_date: "2026-08-08"
source_id: test
translation_of: "en.md"
authoritative_source: "en.md"
authoritative_source_sha256: "REPLACED"
---

## §1 引言

引言正文，引用 (Smith, 2020)。

$$ E = mc^2 $$

```python
x = 1
```

## §2 方法

方法正文，引用 (Jones, 2021)。

![[fig_1.png]]

> **图 1. 第一个图题**

图表后正文。

（原图见 PDF 表 1）

## §3 结果

结果正文。

## References

Smith, A., 2020. Reference one.
Jones, B., 2021. Reference two.
"""


def _make_workdir(td: Path) -> Path:
    work = td / "work"
    (work / "source_blocks").mkdir(parents=True, exist_ok=True)
    (work / "sections").mkdir(parents=True, exist_ok=True)
    return work


class TestSectionDetection(unittest.TestCase):
    """章节检测：HESS 拆行 + LTC Markdown 两种标题。"""

    def test_hess_split_headings(self):
        sections = tv.detect_sections(_HESS_SPLIT)
        numbers = [n for n, _ in sections]
        self.assertEqual(
            numbers,
            ["1", "2", "3", "3.1", "3.2", "4", "4.1", "5", "6"])

    def test_ltc_markdown_headings(self):
        body = "## 1. Introduction\n\ntext\n\n## 2. Methods\n\ntext"
        sections = tv.detect_sections(body)
        self.assertEqual([n for n, _ in sections], ["1", "2"])

    def test_year_and_date_not_sections(self):
        body = "2024\n\n31 October because snow accumulation\n\n1. Intro"
        sections = tv.detect_sections(body)
        self.assertEqual([n for n, _ in sections], ["1"])


class TestReferences(unittest.TestCase):
    """References 检测与归一化。"""

    def test_ref_heading_variants(self):
        for heading in ["References", "## References", "references", "Bibliography"]:
            body, refs, start = tv.separate_references(
                f"text\n\n{heading}\n\nSmith, 2020.")
            self.assertIsNotNone(refs, f"heading {heading} not detected")
            self.assertIn("Smith, 2020.", refs)

    def test_final_references_selected_when_appendix_follows_bibliography(self):
        text = (
            "Main text\n\nREFERENCES\n\nMain reference.\n\n"
            "APPENDIX A: DETAILS\n\nAppendix body.\n\n"
            "References\n\nAppendix reference."
        )
        body, refs, start = tv.separate_references(text)
        self.assertIn("APPENDIX A: DETAILS", body)
        self.assertIn("Main reference.", body)
        self.assertNotIn("Appendix reference.", body)
        self.assertEqual("References\n\nAppendix reference.", refs)
        self.assertEqual(10, start)

    def test_normalization_crlf_and_trailing(self):
        a = "Line one\r\nLine two  \r\n"
        b = "Line one\nLine two\n"
        self.assertEqual(tv._normalize_refs(a), tv._normalize_refs(b))

    def test_references_changed_detected(self):
        en = _EN_BODY
        zh = _ZH_GOOD.replace("Reference two.", "Reference TWO changed.")
        # verify 应报 references_mismatch（且仅此阻断，无图片噪音）
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            (td / "zh.md").write_text(
                zh.replace("REPLACED", hashlib.sha256(en.encode()).hexdigest()),
                encoding="utf-8")
            (td / "imgs").mkdir()
            (td / "imgs" / "fig_1.png").write_bytes(b"img")
            code = tv.cmd_verify(type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": str(td / "imgs"), "json": True}))
            self.assertEqual(2, code)
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)


class TestSlots(unittest.TestCase):
    """visual slot 缺失/重复/错序。"""

    def _plan(self, td: Path, body: str = _EN_BODY) -> Path:
        (td / "en.md").write_text(body, encoding="utf-8")
        (td / "imgs").mkdir(exist_ok=True)
        (td / "imgs" / "fig_1.png").write_bytes(b"img")
        work = _make_workdir(td)
        code = tv.cmd_plan(type("A", (), {
            "input": str(td / "en.md"), "work_dir": str(work),
            "images_dir": str(td / "imgs"), "json": False}))
        self.assertEqual(0, code)
        return work

    def _fragments(self, work: Path, plan: dict) -> None:
        """按 plan 生成合法 fragment。"""
        for b in plan["blocks"]:
            src = work / b["source_path"]
            text = src.read_text(encoding="utf-8")
            frag = f"<!-- source-block:{b['block_id']} sha256:{b['source_sha256']} -->\n\n" + text
            out = work / b["output_path"]
            out.write_text(frag, encoding="utf-8")

    def test_missing_figure_image_uses_pdf_fallback(self):
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(
                "Text\n\nFigure 1: Caption.\n\nReferences\n\nRef.",
                encoding="utf-8",
            )
            work = _make_workdir(td)
            code = tv.cmd_plan(type("A", (), {
                "input": str(td / "en.md"), "work_dir": str(work),
                "images_dir": None, "json": False}))
            self.assertEqual(0, code)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self.assertEqual("pdf_fallback", plan["visuals"]["fig_01"]["mode"])
            self.assertEqual("figure-slot:fig_01", plan["visuals"]["fig_01"]["slot"])
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_missing_slot_blocks_assembly(self):
        td = Path(tempfile.mkdtemp())
        try:
            work = self._plan(td)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self._fragments(work, plan)
            # 删除一个 figure slot（从 fragment 中移除槽位行）
            for b in plan["blocks"]:
                frag = work / b["output_path"]
                t = frag.read_text(encoding="utf-8")
                if "figure-slot" in t:
                    frag.write_text(t.replace(
                        "<!-- figure-slot:fig_01 -->", ""), encoding="utf-8")
                    break
            code = tv.cmd_assemble(type("A", (), {
                "work_dir": str(work), "output": str(td / "out.md"),
                "source_id": "test_source",
                "translation_date": "2026-08-08", "translator": "codex",
                "images_dir": None}))
            self.assertEqual(2, code, "missing slot must block assembly")
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_duplicate_slot_blocks_assembly(self):
        td = Path(tempfile.mkdtemp())
        try:
            work = self._plan(td)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self._fragments(work, plan)
            # 在某 fragment 复制一个 slot
            for b in plan["blocks"]:
                frag = work / b["output_path"]
                t = frag.read_text(encoding="utf-8")
                if "figure-slot" in t:
                    frag.write_text(
                        t + "\n<!-- figure-slot:fig_01 -->\n", encoding="utf-8")
                    break
            code = tv.cmd_assemble(type("A", (), {
                "work_dir": str(work), "output": str(td / "out.md"),
                "source_id": "test_source",
                "translation_date": "2026-08-08", "translator": "codex",
                "images_dir": None}))
            self.assertEqual(2, code, "duplicate slot must block assembly")
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_source_block_sha_change_rejected(self):
        td = Path(tempfile.mkdtemp())
        try:
            work = self._plan(td)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self._fragments(work, plan)
            # 修改一个 source block 内容
            b0 = work / plan["blocks"][0]["source_path"]
            b0.write_text(b0.read_text(encoding="utf-8") + "changed", encoding="utf-8")
            code = tv.cmd_assemble(type("A", (), {
                "work_dir": str(work), "output": str(td / "out.md"),
                "source_id": "test_source",
                "translation_date": "2026-08-08", "translator": "codex",
                "images_dir": None}))
            self.assertEqual(2, code, "changed source block SHA must be rejected")
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_missing_fragment_blocks_assembly(self):
        td = Path(tempfile.mkdtemp())
        try:
            work = self._plan(td)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self._fragments(work, plan)
            # 删除一个 fragment
            (work / plan["blocks"][-1]["output_path"]).unlink()
            code = tv.cmd_assemble(type("A", (), {
                "work_dir": str(work), "output": str(td / "out.md"),
                "source_id": "test_source",
                "translation_date": "2026-08-08", "translator": "codex",
                "images_dir": None}))
            self.assertEqual(2, code, "missing fragment must block assembly")
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_assemble_writes_source_id_frontmatter(self):
        td = Path(tempfile.mkdtemp())
        try:
            body = """1
Introduction

Plain text.

2
Methods

Plain text.

## References

Smith, A., 2020. Reference.
"""
            work = self._plan(td, body)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self._fragments(work, plan)
            out = td / "out.md"
            code = tv.cmd_assemble(type("A", (), {
                "work_dir": str(work), "output": str(out),
                "source_id": "src_test_roundtrip",
                "translation_date": "2026-08-08", "translator": "codex",
                "images_dir": None}))
            self.assertEqual(0, code)
            assembled = out.read_text(encoding="utf-8")
            self.assertIn("source_id: src_test_roundtrip", assembled)
            self.assertIn("translator: codex (lean LTC)", assembled)
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)


class TestImages(unittest.TestCase):
    """图片路径/扩展名/存在性。"""

    def test_scan_images_dir_unique_per_number(self):
        td = Path(tempfile.mkdtemp())
        try:
            (td / "fig_1.png").write_bytes(b"a")
            (td / "fig_2.jpeg").write_bytes(b"b")
            result = tv.scan_images_dir(td)
            self.assertEqual(2, len(result))
            self.assertEqual("fig_02", result["fig_02"]["ext"] and "fig_02")
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_dual_extension_rejected(self):
        td = Path(tempfile.mkdtemp())
        try:
            (td / "fig_2.png").write_bytes(b"a")
            (td / "fig_2.jpeg").write_bytes(b"b")
            result = tv.scan_images_dir(td)
            self.assertEqual({}, result,
                             "same visual id with two extensions must be rejected")
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_plan_uses_zero_padded_visual_ids(self):
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(_EN_BODY, encoding="utf-8")
            (td / "fig_1.png").write_bytes(b"a")
            work = _make_workdir(td)
            code = tv.cmd_plan(type("A", (), {
                "input": str(td / "en.md"), "work_dir": str(work),
                "images_dir": str(td), "json": False}))
            self.assertEqual(0, code)
            plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
            self.assertIn("fig_01", plan["visuals"])
            slots = [v["slot"] for v in plan["visuals"].values()]
            self.assertIn("figure-slot:fig_01", slots)
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_compact_standalone_captions_create_all_slots(self):
        td = Path(tempfile.mkdtemp())
        try:
            body = """1
Introduction

Fig.1. First caption.

Fig. 2. Second caption.

Figure 3. Third caption.

| converted column | Fig.4. Caption inside a Markdown table cell. |

| body text in Fig. | 5. | must not become a caption |

Body reference: Fig. 6a shows a sensitivity result.

2
Methods

## References

Smith, A., 2020. Reference.
"""
            (td / "en.md").write_text(body, encoding="utf-8")
            work = _make_workdir(td)
            code = tv.cmd_plan(type("A", (), {
                "input": str(td / "en.md"), "work_dir": str(work),
                "images_dir": None, "json": False}))
            self.assertEqual(0, code)
            block_text = "\n".join(
                p.read_text(encoding="utf-8")
                for p in (work / "source_blocks").glob("*.md")
            )
            self.assertEqual(1, block_text.count("figure-slot:fig_01"))
            self.assertEqual(1, block_text.count("figure-slot:fig_02"))
            self.assertEqual(1, block_text.count("figure-slot:fig_03"))
            self.assertEqual(1, block_text.count("figure-slot:fig_04"))
            self.assertNotIn("figure-slot:fig_05", block_text)
            self.assertNotIn("figure-slot:fig_06", block_text)
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_repeated_inline_fig_reference_does_not_insert_second_slot(self):
        td = Path(tempfile.mkdtemp())
        try:
            body = """1
Introduction

Figure 1. Real caption.

Body text.

Fig. 1. This gives a rough estimate of the effective catchment.

2
Methods

Figure 2. Second caption.

## References

Smith, A., 2020. Reference.
"""
            (td / "en.md").write_text(body, encoding="utf-8")
            work = _make_workdir(td)
            code = tv.cmd_plan(type("A", (), {
                "input": str(td / "en.md"), "work_dir": str(work),
                "images_dir": None, "json": False}))
            self.assertEqual(0, code)
            block_text = "\n".join(
                p.read_text(encoding="utf-8")
                for p in (work / "source_blocks").glob("*.md")
            )
            self.assertEqual(1, block_text.count("figure-slot:fig_01"))
            self.assertEqual(1, block_text.count("figure-slot:fig_02"))
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_missing_image_blocked_in_verify(self):
        en = _EN_BODY
        zh = _ZH_GOOD.replace("![[fig_1.png]]", "![[fig_99.png]]")
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            (td / "zh.md").write_text(
                zh.replace("REPLACED", hashlib.sha256(en.encode()).hexdigest()),
                encoding="utf-8")
            (td / "imgs").mkdir()
            (td / "imgs" / "fig_1.png").write_bytes(b"img")
            code = tv.cmd_verify(type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": str(td / "imgs"), "json": True}))
            self.assertEqual(2, code)
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_figure_pdf_fallback_satisfies_verify(self):
        en = _EN_BODY
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            source_sha = hashlib.sha256((td / "en.md").read_bytes()).hexdigest()
            zh = _ZH_GOOD.replace(
                "![[fig_1.png]]", "（原图见 PDF 图 1）"
            ).replace("REPLACED", source_sha)
            (td / "zh.md").write_text(zh, encoding="utf-8")
            args = type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": None, "manifest": None,
                "json": False, "promote_quality": False,
            })
            self.assertEqual(0, tv.cmd_verify(args))
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_compact_caption_is_mandatory_in_verify(self):
        en = _EN_BODY.replace(
            "Figure 1. First figure caption.",
            "Fig.1. First figure caption.\n\nFig.2. Second figure caption.",
        )
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            source_sha = hashlib.sha256((td / "en.md").read_bytes()).hexdigest()
            zh = _ZH_GOOD.replace(
                "![[fig_1.png]]", "（原图见 PDF 图 1）"
            ).replace("REPLACED", source_sha)
            (td / "zh.md").write_text(zh, encoding="utf-8")
            args = type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": None, "manifest": None,
                "json": False, "promote_quality": False,
            })
            self.assertEqual(2, tv.cmd_verify(args))
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)


class TestHeadersAndSha(unittest.TestCase):
    """重复页眉 / source SHA / 残留 marker。"""

    def test_repeated_headers_detected(self):
        text = ("Hydrol. Earth Syst. Sci., 30, 3121-3143, 2026\n"
                "intro\n"
                "Hydrol. Earth Syst. Sci., 30, 3121-3143, 2026\n")
        noise = tv.repeated_running_headers(text)
        self.assertEqual(1, len(noise))
        self.assertEqual(2, noise[0]["count"])

    def _verify_with_images(self, en: str, zh: str) -> tuple[int, dict]:
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            (td / "zh.md").write_text(zh, encoding="utf-8")
            (td / "imgs").mkdir()
            (td / "imgs" / "fig_1.png").write_bytes(b"img")
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = tv.cmd_verify(type("A", (), {
                    "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                    "images_dir": str(td / "imgs"), "json": False}))
            return code, json.loads(buf.getvalue()) if False else {}
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_source_sha_mismatch_blocked(self):
        en = _EN_BODY
        zh = _ZH_GOOD.replace("REPLACED", "0" * 64)
        code, _ = self._verify_with_images(en, zh)
        self.assertEqual(2, code)

    def test_marker_residue_blocked(self):
        en = _EN_BODY
        zh = _ZH_GOOD + "\n<!-- source-block:B001 sha256:" + "a" * 64 + " -->\n"
        zh = zh.replace("REPLACED", hashlib.sha256(en.encode()).hexdigest())
        code, _ = self._verify_with_images(en, zh)
        self.assertEqual(2, code, "source-block residue must block")

    def test_pending_quality_requires_explicit_promotion(self):
        en = _EN_BODY
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            source_sha = hashlib.sha256((td / "en.md").read_bytes()).hexdigest()
            zh = _ZH_GOOD.replace(
                "translation_quality: acceptable",
                "translation_quality: pending_verification",
            ).replace("REPLACED", source_sha)
            (td / "zh.md").write_text(zh, encoding="utf-8")
            (td / "imgs").mkdir()
            (td / "imgs" / "fig_1.png").write_bytes(b"img")
            args = type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": str(td / "imgs"), "manifest": None,
                "json": False, "promote_quality": False,
            })
            self.assertEqual(2, tv.cmd_verify(args))
            self.assertIn(
                "translation_quality: pending_verification",
                (td / "zh.md").read_text(encoding="utf-8"),
            )
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_successful_verify_atomically_promotes_quality(self):
        en = _EN_BODY
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            source_sha = hashlib.sha256((td / "en.md").read_bytes()).hexdigest()
            zh = _ZH_GOOD.replace(
                "translation_quality: acceptable",
                "translation_quality: pending_verification",
            ).replace("REPLACED", source_sha)
            (td / "zh.md").write_text(zh, encoding="utf-8")
            (td / "imgs").mkdir()
            (td / "imgs" / "fig_1.png").write_bytes(b"img")
            args = type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": str(td / "imgs"), "manifest": None,
                "json": False, "promote_quality": True,
            })
            self.assertEqual(0, tv.cmd_verify(args))
            promoted = (td / "zh.md").read_text(encoding="utf-8")
            self.assertIn("translation_quality: acceptable", promoted)
            self.assertNotIn("pending_verification", promoted)
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_failed_verify_does_not_promote_quality(self):
        en = _EN_BODY
        zh = _ZH_GOOD.replace(
            "translation_quality: acceptable",
            "translation_quality: pending_verification",
        ).replace("REPLACED", "0" * 64)
        td = Path(tempfile.mkdtemp())
        try:
            (td / "en.md").write_text(en, encoding="utf-8")
            (td / "zh.md").write_text(zh, encoding="utf-8")
            (td / "imgs").mkdir()
            (td / "imgs" / "fig_1.png").write_bytes(b"img")
            args = type("A", (), {
                "en": str(td / "en.md"), "zh": str(td / "zh.md"),
                "images_dir": str(td / "imgs"), "manifest": None,
                "json": False, "promote_quality": True,
            })
            self.assertEqual(2, tv.cmd_verify(args))
            self.assertIn(
                "translation_quality: pending_verification",
                (td / "zh.md").read_text(encoding="utf-8"),
            )
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)


def test_signed_quantity_signal():
    source = "Flux −0.20 m/s; p < 0.05; 5%; 20 m³/s."
    same = "通量 -0.2 m/s；p < 0.05；5％；20 m3/s。"
    assert not tv.quantitative_review(source, same)["requires_review"]
    for old, new in [("-0.2", "0.2"), ("<", ">"), ("5％", "50％"), ("m/s", "mm/d")]:
        assert tv.quantitative_review(source, same.replace(old, new))["requires_review"]


if __name__ == "__main__":
    unittest.main()
