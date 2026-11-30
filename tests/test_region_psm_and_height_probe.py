"""Focused regression tests for region-specific PSM 6 and height-guarded script probing."""

from __future__ import annotations

from PIL import Image, ImageDraw

from docuready.ingest import adaptive_ocr


def test_short_region_uses_height_guarded_probe_without_vertical_slice(monkeypatch):
    """For short/cropped regions (h < 250), profile_document must probe full region instead of 0.25..0.45 slice."""
    img = Image.new("RGB", (400, 80), "white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "Application Number 12345", fill="black")

    seen_heights = []

    def fake_recognize_gray(thumb, **kwargs):
        seen_heights.append(thumb.height)
        return "Application Number 12345"

    monkeypatch.setattr(adaptive_ocr._PROBE_ENGINE, "recognize_gray", fake_recognize_gray)
    monkeypatch.setattr(adaptive_ocr.pytesseract, "image_to_string", adaptive_ocr._ORIG_PYTESSERACT_IMAGE_TO_STRING)

    prof = adaptive_ocr.profile_document(img)
    assert prof.primary_script == "LATIN"
    assert prof.is_mixed_script is False
    assert seen_heights and seen_heights[0] >= 75


def test_execute_adaptive_ocr_selects_psm6_for_short_regions_and_psm3_for_full_page(monkeypatch):
    """execute_adaptive_ocr must pass psm=6 for short/cropped regions and psm=3 for full pages."""
    recorded_psms = []

    def fake_recognize_tsv(target_img, lang="eng", psm=3):
        recorded_psms.append((target_img.size, psm))
        return {
            "text": ["SAMPLE", "TEXT", "LINE"],
            "conf": [95.0, 94.0, 93.0],
            "left": [10, 80, 140],
            "top": [10, 10, 10],
            "width": [50, 40, 40],
            "height": [20, 20, 20],
        }

    def fake_recognize_gray(thumb, **kwargs):
        return "SAMPLE TEXT LINE"

    monkeypatch.setattr(adaptive_ocr._PROBE_ENGINE, "recognize_tsv", fake_recognize_tsv)
    monkeypatch.setattr(adaptive_ocr._PROBE_ENGINE, "recognize_gray", fake_recognize_gray)
    monkeypatch.setattr(adaptive_ocr.pytesseract, "image_to_string", adaptive_ocr._ORIG_PYTESSERACT_IMAGE_TO_STRING)
    monkeypatch.setattr(adaptive_ocr.pytesseract, "image_to_data", adaptive_ocr._ORIG_PYTESSERACT_IMAGE_TO_DATA)

    # Short cropped region -> PSM 6
    short_img = Image.new("RGB", (400, 80), "white")
    ImageDraw.Draw(short_img).text((10, 20), "SAMPLE TEXT", fill="black")
    adaptive_ocr.execute_adaptive_ocr(short_img, dpi=200)

    # Full page with sufficient ink density (>= 0.003) -> PSM 3
    full_img = Image.new("RGB", (800, 1000), "white")
    d_full = ImageDraw.Draw(full_img)
    for y in range(100, 800, 40):
        d_full.rectangle([100, y, 650, y + 12], fill="black")
    adaptive_ocr.execute_adaptive_ocr(full_img, dpi=200)

    assert len(recorded_psms) == 2
    assert recorded_psms[0][1] == 6
    assert recorded_psms[1][1] == 3


def test_abstain_unreadable_still_triggers_on_blank_image():
    """Conservative abstention on blank/near-blank images must remain intact."""
    blank = Image.new("RGB", (400, 80), "white")
    data, dec = adaptive_ocr.execute_adaptive_ocr(blank, dpi=200)
    assert dec.selected_strategy == "ABSTAIN_UNREADABLE"
    assert dec.ocr_model_invocations == 0
    assert data["text"] == []
