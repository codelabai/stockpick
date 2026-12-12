"""Knowledge Lake: 3층 파이프라인·분류·마스킹·OCR·공시 날짜. (Day024~029, Day095~098)"""
import re

from app.lake.runtime import lake

PHONE = re.compile(r"(?<!\d)01[016789]-\d{3,4}-\d{4}(?!\d)")


def test_layers_report():
    s = lake().report.summary()
    assert s["raw_files"] == s["clean_docs"] == 16 and s["failed"] == []
    assert s["by_class"] == {"public": 10, "internal": 5, "restricted": 1}
    assert set(s["by_format"]) == {"md", "html", "xlsx", "hwpx", "scan"}
    assert s["masked"].get("휴대전화") == 2 and s["masked"].get("계좌번호") == 1


def test_no_raw_pii_in_index():
    assert not any(PHONE.search(c.text) for c in lake().chunks)


def test_paragraph_class_cannot_widen():
    c = lake().get("RPT-HANBIT#c4")
    assert c.cls == "internal" and "목표주가 산정" in c.heading
    assert lake().get("RPT-HANBIT#c5").cls == "public"         # 다음 문단 주석으로 다시 공개


def test_classification_filter_first():
    pub = lake().search("솔빛바이오 임상 결과", "public", ["900030"], k=8)
    assert pub and all(h["class"] == "public" for h in pub)
    assert any(h["class"] == "restricted" for h in lake().search("솔빛바이오 임상 결과", "restricted", ["900030"], k=8))


def test_ocr_damaged_excluded_and_disclosure_dates():
    assert all(not h["text"].count("□") for h in lake().search("한빛반도체 사업보고서 매출", "public", ["900010"], k=8))
    rows = {c.text.split("공시유형: ")[1].split(" /")[0]: c.date for c in lake().chunks if c.doc_id == "DIS-RECENT"}
    assert rows["유상증자 결정"] != rows["단일판매·공급계약"]


def test_stale_flag():
    h = next(h for h in lake().search("솔빛바이오", "public", ["900030"], k=8) if h["doc_id"] == "RPT-SOLBIT")
    assert h["stale"] and h["age_days"] == 41


def test_committed_raw_matches_generator(tmp_path):
    import datetime as dt
    import hashlib
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "data"
    spec = importlib.util.spec_from_file_location("make_data", root / "make_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.generate(dt.date(2027, 6, 15), tmp_path)
    for f in (root / "raw").rglob("*"):
        if f.is_file():
            g = tmp_path / "raw" / f.relative_to(root / "raw")
            assert hashlib.sha256(f.read_bytes()).hexdigest() == hashlib.sha256(g.read_bytes()).hexdigest(), f.name
