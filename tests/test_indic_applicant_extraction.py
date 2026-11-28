"""Regression tests for B2 Indic & bilingual applicant-name extraction."""
from __future__ import annotations

import json
from pathlib import Path

from docuready.domain.models import DocumentType, EvidenceState
from docuready.ingest.extractor import DocumentExtractor


def test_indic_and_bilingual_applicant_name_patterns(tmp_path: Path) -> None:
    import pymupdf

    ext = DocumentExtractor()

    # 1. English APPLICANT: format
    p1 = tmp_path / "bilingual_income.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), "INCOME_CERT - GOVERNMENT NOTIFICATION\nAPPLICANT: Aarav Sharma\nANNUAL INCOME: INR 180000")
    doc.save(str(p1))
    doc.close()

    res1 = ext.extract_document(str(p1), expected_type=DocumentType.INCOME_CERT)
    assert "applicant_name" in res1.fields
    assert res1.fields["applicant_name"].normalized_value == "AARAV SHARMA"
    assert res1.fields["applicant_name"].provenance.page_number == 1

    # 2. Hindi label (आवेदक का नाम:)
    p2 = tmp_path / "hindi_income.pdf"
    doc2 = pymupdf.open()
    page2 = doc2.new_page()
    # Use raw text injection via extract_document's _find_field_in_pdf_page equivalent by testing _dispatch_type_patterns
    doc2.close()

    extracted_hi: dict = {}

    def _add(field_name, patterns, norm_fn):
        if field_name == "applicant_name":
            import re
            text = "आय प्रमाण पत्र\nआवेदक का नाम: रमेश कुमार नायक\nवार्षिक आय: 150000"
            for pat in patterns:
                m = re.search(pat, text, re.IGNORECASE)
                if m and m.group(1):
                    extracted_hi[field_name] = norm_fn(m.group(1).strip())
                    break

    ext._dispatch_type_patterns(DocumentType.INCOME_CERT, _add)
    assert extracted_hi.get("applicant_name") == "रमेश कुमार नायक"

    # 3. Odia label (ଆବେଦନକାରୀଙ୍କ ନାମ:)
    extracted_or: dict = {}

    def _add_or(field_name, patterns, norm_fn):
        if field_name == "applicant_name":
            import re
            text = "ଆୟ ପ୍ରମାଣ ପତ୍ର\nଆବେଦନକାରୀଙ୍କ ନାମ: ରମେଶ ନାୟକ\nବାର୍ଷିକ ଆୟ: 150000"
            for pat in patterns:
                m = re.search(pat, text, re.IGNORECASE)
                if m and m.group(1):
                    extracted_or[field_name] = norm_fn(m.group(1).strip())
                    break

    ext._dispatch_type_patterns(DocumentType.INCOME_CERT, _add_or)
    assert extracted_or.get("applicant_name") == "ରମେଶ ନାୟକ"

    # 4. Negative control: unrelated labels only -> must NOT capture whole page
    extracted_neg: dict = {}

    def _add_neg(field_name, patterns, norm_fn):
        if field_name == "applicant_name":
            import re
            text = "AUTHORITY: TAHSILDAR CUTTACK\nANNUAL INCOME: INR 150000"
            for pat in patterns:
                m = re.search(pat, text, re.IGNORECASE)
                if m and m.group(1) and m.group(1).strip():
                    extracted_neg[field_name] = norm_fn(m.group(1).strip())
                    break

    ext._dispatch_type_patterns(DocumentType.INCOME_CERT, _add_neg)
    assert "applicant_name" not in extracted_neg


def test_40_synthetic_indic_fixtures_applicant_name_recall() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    gt_path = repo_root / "research" / "loop11_benchmark" / "ground_truth" / "indic_ground_truth.json"
    items = json.loads(gt_path.read_text(encoding="utf-8"))
    assert len(items) == 40

    ext = DocumentExtractor()
    hin_ok = hin_total = ori_ok = ori_total = 0
    for item in items:
        pdf_path = repo_root / "research" / "loop11_benchmark" / item["pdf_path"]
        expected = item["ground_truth"]["fields"]["applicant_name"].upper()
        lang = item["lang"]
        res = ext.extract_document(str(pdf_path))
        got = res.fields.get("applicant_name")
        matched = bool(
            got
            and got.normalized_value == expected
            and got.provenance is not None
            and got.provenance.page_number == 1
        )
        if lang == "hin":
            hin_total += 1
            if matched:
                hin_ok += 1
        elif lang == "ori":
            ori_total += 1
            if matched:
                ori_ok += 1

    assert hin_total > 0 and ori_total > 0
    assert hin_ok == hin_total, f"Hindi recall {hin_ok}/{hin_total}"
    assert ori_ok == ori_total, f"Odia recall {ori_ok}/{ori_total}"
