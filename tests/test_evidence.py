import io

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

from services.image_forensics_service import ImageForensicsService
from services.jurisdiction_service import jurisdiction_service
from services.ocr_service import OCRService
from services.upload_check import problem_with

forensics = ImageForensicsService()


def photo(seed=0, size=(900, 700)):
    """A smooth scene with sensor-like noise."""
    rng = np.random.default_rng(seed)
    coarse = Image.fromarray(rng.integers(0, 255, (9, 12, 3), dtype=np.uint8)).resize(size, Image.BICUBIC)
    return Image.fromarray(np.clip(np.asarray(coarse, float) + rng.normal(0, 4, (size[1], size[0], 3)), 0, 255).astype("uint8"))


@pytest.mark.parametrize("name,options", [("a.jpg", {"quality": 80}), ("a.png", {}), ("a.jpg", {"quality": 60})])
def test_ordinary_images_are_not_flagged(tmp_path, name, options):
    photo().save(tmp_path / name, **options)
    result = forensics.analyze(tmp_path / name)
    assert result["tamper_score"] < 0.3 and not result["synthetic"]


def test_common_generator_dimensions_are_not_evidence(tmp_path):
    photo(size=(1024, 1024)).save(tmp_path / "square.png")
    assert forensics.analyze(tmp_path / "square.png")["tamper_score"] == 0


def test_declared_generation_is_conclusive(tmp_path):
    info = PngImagePlugin.PngInfo()
    info.add_text("parameters", "a cat, Steps: 30, Sampler: Euler a")
    photo().save(tmp_path / "gen.png", pnginfo=info)
    result = forensics.analyze(tmp_path / "gen.png")
    assert result["synthetic"] and result["is_tampered"]


def test_editor_metadata_is_indicative_only(tmp_path):
    exif = Image.Exif()
    exif[0x0131] = "Adobe Photoshop 25.0"
    photo().save(tmp_path / "ps.jpg", exif=exif)
    result = forensics.analyze(tmp_path / "ps.jpg")
    assert 0.3 <= result["tamper_score"] < 0.55 and not result["synthetic"]


def test_damaged_image_is_reported(tmp_path):
    (tmp_path / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\n broken")
    assert "damaged" in forensics.analyze(tmp_path / "bad.png")["flags"][0]


@pytest.mark.skipif(not OCRService.available(), reason="Tesseract not installed")
@pytest.mark.parametrize("dark", [False, True])
def test_reads_payment_screenshot(tmp_path, dark):
    image = Image.new("RGB", (1080, 1600), "#111b21" if dark else "white")
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(44)
    for i, line in enumerate(["Transaction successful", "Rs 45,000", "UPI ID fraud.help@ybl", "Transaction ID 412345678901", "Mobile 9876501234"]):
        draw.text((60, 120 + i * 110), line, font=font, fill="#e9edef" if dark else "#202124")
    image.save(tmp_path / "s.png")
    text, confidence = OCRService().extract_text(tmp_path / "s.png")
    assert all(w in text for w in ("45,000", "412345678901", "9876501234")) and confidence > 0.7


def test_amount_beside_an_unreadable_rupee_sign_is_kept(monkeypatch):
    import pytesseract
    words = {"text": ["Paid", "%45,000", "~~"], "conf": [95, 12, 5], "block_num": [1, 1, 1], "par_num": [1, 1, 1], "line_num": [1, 1, 1]}
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: words)
    assert OCRService()._read_image(Image.new("RGB", (400, 200), "white"))[0] == "Paid \u20b945,000"


@pytest.mark.parametrize("name,content,ok", [
    ("a.txt", b"hello", True), ("a.pdf", b"%PDF-1.7", True), ("a.pdf", b"MZ\x90", False), ("a.exe", b"MZ", False),
    ("a.jpg", b"<html>", False), ("a.txt", b"", False), ("a.mp4", b"\x00\x00\x00\x18ftypmp42", True)])
def test_upload_check(name, content, ok):
    assert (problem_with(name, content) is None) is ok


@pytest.mark.parametrize("args,state,forward", [
    (("Delhi",), "Delhi", True), (("Pune",), "Maharashtra", False), (("WhatsApp", "Sagar cheated me", "Lucknow"), "Uttar Pradesh", True), (("WhatsApp", "I met Sagar"), "Maharashtra", False)])
def test_jurisdiction(args, state, forward):
    result = jurisdiction_service.detect(*args)
    assert (result.detected_state, result.requires_forwarding) == (state, forward)
