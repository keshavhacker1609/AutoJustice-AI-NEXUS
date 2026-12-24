"""
Text extraction from evidence: images, PDFs (digital and scanned) and text files.
Uses Tesseract; Gemini transcription is tried only if enabled and Tesseract finds nothing.
"""
import logging
import re
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import ExifTags, Image, ImageOps, ImageStat

from config import IMAGE_EXTENSIONS, settings
from services import ai_assist

logger = logging.getLogger(__name__)

try:
    import pytesseract
    if settings.tesseract_path and settings.tesseract_path != "tesseract":
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_path
except ImportError:
    pytesseract = None

# A greyscale page of this size takes about 5 MB, while keeping small phone text legible.
MAX_PIXELS = 5_000_000
MIN_WIDTH = 1200
MAX_PDF_PAGES = 15
MAX_SCANNED_PAGES = 5
MIN_WORD_CONFIDENCE = 30
GOOD_ENOUGH = 0.80

# Tesseract's English model has no rupee sign: it reads "₹45,000" as "%45,000" with
# very low confidence, though the digits are right. Comma grouping identifies these.
_AMOUNT = re.compile(r"^([^\w\s]?)(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?)$")

Image.MAX_IMAGE_PIXELS = 80_000_000   # refuse decompression bombs


class OCRService:
    _available: Optional[bool] = None
    _lang = "eng"

    @classmethod
    def available(cls) -> bool:
        """True when the Tesseract binary can actually be run."""
        if cls._available is None:
            try:
                pytesseract.get_tesseract_version()
                cls._lang = "eng+hin" if "hin" in pytesseract.get_languages(config="") else "eng"
                cls._available = True
            except Exception:
                cls._available = False
                logger.warning("Tesseract is not available; text will not be read from images")
        return cls._available

    def extract_text(self, file_path, every_word: bool = False) -> Tuple[str, float]:
        """Return (text, confidence 0-1). Empty text means nothing could be read.

        every_word keeps words read with low confidence, such as document numbers, which match no dictionary."""
        path = Path(file_path)
        suffix = path.suffix.lower()
        try:
            if suffix == ".txt":
                return self._clean(path.read_text(encoding="utf-8", errors="replace")), 1.0
            if suffix == ".pdf":
                return self._read_pdf(path)
            if suffix in IMAGE_EXTENSIONS:
                text, confidence = "", 0.0
                if self.available():
                    with Image.open(path) as image:
                        text, confidence = self._read_image(image, 0 if every_word else MIN_WORD_CONFIDENCE)
                if not text:
                    transcript = ai_assist.read_text(path)
                    if transcript:
                        return self._clean(transcript), 0.75
                return text, confidence
        except Exception:
            logger.exception("Text extraction failed for %s", path.name)
        return "", 0.0

    @staticmethod
    def _prepare(image: Image.Image) -> Image.Image:
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA", "P"):
            rgba = image.convert("RGBA")
            background = Image.new("RGBA", rgba.size, "white")
            image = Image.alpha_composite(background, rgba)
        grey = image.convert("L")
        width, height = grey.size
        scale = 1.0
        if width < MIN_WIDTH:
            scale = min(MIN_WIDTH / width, 3.0)
        if width * height * scale * scale > MAX_PIXELS:
            scale = (MAX_PIXELS / (width * height)) ** 0.5
        if abs(scale - 1.0) > 0.05:
            grey = grey.resize((max(1, int(width * scale)), max(1, int(height * scale))), Image.LANCZOS)
        if ImageStat.Stat(grey).median[0] < 110:      # dark-mode screenshot
            grey = ImageOps.invert(grey)
        return ImageOps.autocontrast(grey, cutoff=1)

    def _read_image(self, image: Image.Image, lowest: float = MIN_WORD_CONFIDENCE) -> Tuple[str, float]:
        prepared = self._prepare(image)
        best_text, best_confidence, best_score = "", 0.0, 0.0
        for mode in (3, 11, 6):
            try:
                data = pytesseract.image_to_data(
                    prepared, lang=self._lang, output_type=pytesseract.Output.DICT, config=f"--oem 3 --psm {mode}", timeout=40)
            except RuntimeError:
                logger.warning("OCR timed out (layout mode %s)", mode)
                continue
            lines, confidences, last = [], [], None
            for i, word in enumerate(data["text"]):
                confidence = float(data["conf"][i])
                amount = _AMOUNT.match(word.strip())
                if not word.strip() or (confidence < lowest and not amount):
                    continue
                if amount and amount.group(1) and confidence < 60:
                    word = "₹" + amount.group(2)
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                if key != last:
                    lines.append([])
                    last = key
                lines[-1].append(word)
                confidences.append(confidence)
            if not confidences:
                continue
            average = sum(confidences) / len(confidences) / 100
            score = average * len(confidences)
            if score > best_score:
                best_text, best_confidence, best_score = "\n".join(" ".join(line) for line in lines), average, score
            if average >= GOOD_ENOUGH and len(confidences) >= 8:
                break
        return self._clean(best_text), round(best_confidence, 3)

    def _read_pdf(self, path: Path) -> Tuple[str, float]:
        import pdfplumber
        pages: List[str] = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages[:MAX_PDF_PAGES]:
                pages.append(page.extract_text() or "")
        text = self._clean("\n".join(pages))
        if len(text) > 20:
            return text, 0.95
        return self._read_scanned_pdf(path)

    def _read_scanned_pdf(self, path: Path) -> Tuple[str, float]:
        if not self.available():
            return "", 0.0
        import pypdfium2
        texts, confidences = [], []
        document = pypdfium2.PdfDocument(str(path))
        try:
            for index in range(min(len(document), MAX_SCANNED_PAGES)):
                text, confidence = self._read_image(document[index].render(scale=200 / 72).to_pil())
                if text:
                    texts.append(text)
                    confidences.append(confidence)
        finally:
            document.close()
        return "\n".join(texts), round(sum(confidences) / len(confidences), 3) if confidences else 0.0

    @staticmethod
    def _clean(text: str) -> str:
        text = re.sub(r"[^\n\x20-\x7E\u0900-\u097F\u20B9]", " ", text or "")
        text = re.sub(r"[ \t]+", " ", text)
        return re.sub(r"\s*\n\s*", "\n", text).strip()

    @staticmethod
    def extract_exif_metadata(file_path) -> dict:
        """Readable EXIF tags, for display to the officer."""
        try:
            with Image.open(file_path) as image:
                exif = image.getexif()
                tags = dict(exif.items())
                tags.update(exif.get_ifd(ExifTags.IFD.Exif))
        except Exception:
            return {}
        return {
            ExifTags.TAGS.get(tag, str(tag)): str(value).strip("\x00 ")[:200]
            for tag, value in tags.items()
            if not isinstance(value, (bytes, dict)) and tag != ExifTags.IFD.Exif
        }
