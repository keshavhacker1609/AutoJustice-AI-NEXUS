"""
Image integrity checks.

Findings are separated by how much they prove:

  conclusive   the file itself declares a generator or generative edit
               (embedded prompt, C2PA/IPTC digital source type, generator name)
  indicative   the file records use of an editing program, or one region was
               compressed differently from the rest
  information  context only: no camera data, screenshot, dates

Missing metadata, image dimensions, file type and smoothness are never treated
as evidence of tampering. Messaging apps strip metadata from every photo and
phone screenshots are PNG files, so those would flag ordinary evidence.
"""
import io
import logging
import re
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import ExifTags, Image, ImageChops

from config import settings
from services import ai_assist

logger = logging.getLogger(__name__)

SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}
GENERATORS = re.compile(
    r"stable diffusion|midjourney|dall[\s·.-]?e\b|firefly|dreamstudio|comfyui|automatic1111|invokeai|novelai|leonardo\.ai|"
    r"bing image creator|ideogram|made with google ai|imagen \d|flux\.\d|gpt-image|openai", re.I)
EDITORS = re.compile(r"photoshop|gimp|snapseed|picsart|pixlr|canva|affinity|facetune|lightroom|remini|inshot|paint\.net|photopea", re.I)
PROMPT_KEYS = {"parameters", "prompt", "workflow", "sd-metadata", "invokeai_metadata", "dream", "generation_data"}
# IPTC digital source type values, written by C2PA-aware generators and editors.
SOURCE_TYPE = re.compile(rb"compositeWithTrainedAlgorithmicMedia|trainedAlgorithmicMedia")
HEAD_BYTES = 2_000_000

CONCLUSIVE, EDITED, REGION, ASSISTED = 0.95, 0.45, 0.35, 0.75


class ImageForensicsService:
    def analyze(self, file_path) -> dict:
        path = Path(file_path)
        if path.suffix.lower() not in SUPPORTED:
            return self._result(0.0, [], "This file type is not checked for editing.", analysed=False)
        try:
            with Image.open(path) as image:
                image.load()
                return self._analyse(path, image)
        except Exception:
            logger.exception("Image checks failed for %s", path.name)
            return self._result(0.0, ["The image could not be opened; it may be damaged"], "Image could not be checked.", analysed=False)

    def _analyse(self, path: Path, image: Image.Image) -> dict:
        flags: List[str] = []
        score, synthetic = 0.0, False
        exif, gps = self._exif(image)
        described = " ".join(str(exif.get(k, "")) for k in ("Software", "ProcessingSoftware", "ImageDescription", "Artist", "Make", "Model"))
        chunks = {str(k).lower(): str(v) for k, v in (image.info or {}).items() if isinstance(v, str)}
        with open(path, "rb") as handle:
            head = handle.read(HEAD_BYTES)

        # Conclusive: the file says how it was made.
        declared = SOURCE_TYPE.search(head)
        generator = GENERATORS.search(described + " " + " ".join(chunks.values())[:5000])
        prompt_keys = PROMPT_KEYS & set(chunks)
        if declared and declared.group(0).startswith(b"composite"):
            score, synthetic = CONCLUSIVE, True
            flags.append("SYNTHETIC: embedded content credentials state that part of this image was computer-generated")
        elif declared:
            score, synthetic = CONCLUSIVE, True
            flags.append("SYNTHETIC: embedded content credentials state that this image was computer-generated")
        elif generator:
            score, synthetic = CONCLUSIVE, True
            flags.append(f"SYNTHETIC: file metadata names an image generator ({generator.group(0)})")
        elif prompt_keys:
            score, synthetic = CONCLUSIVE, True
            flags.append("SYNTHETIC: file contains image-generation settings")

        # Indicative: an editor was used, or one area does not match the rest.
        xmp = " ".join(re.findall(r"CreatorTool[^\w]{1,4}([^<\"]{2,60})", head.decode("latin-1", "ignore")))
        editor = EDITORS.search(described + " " + xmp)
        if editor and not synthetic:
            score = max(score, EDITED)
            flags.append(f"EDITED: saved with {editor.group(0).title()}; ask the complainant for the original file")
        region, stats = self._inconsistent_region(image)
        if region and not synthetic:
            score = min(max(score, REGION) + (0.15 if editor else 0.0), 0.60)
            flags.append(f"EDITED: compression differs in one area ({region}); compare with the original")

        # Information only.
        original, modified = exif.get("DateTimeOriginal"), exif.get("DateTime")
        if original:
            flags.append(f"INFO: camera date {original}" + (f", last saved {modified}" if modified and modified != original else ""))
        if exif.get("Make") or exif.get("Model"):
            flags.append(f"INFO: device {str(exif.get('Make', '')).strip()} {str(exif.get('Model', '')).strip()}".strip())
        elif not synthetic:
            flags.append("INFO: no camera details in the file; this is normal for screenshots and images shared through messaging apps")

        if not synthetic:
            opinion = ai_assist.looks_generated(path)
            if opinion and opinion["generated"] and opinion["confidence"] >= 0.80:
                score, synthetic = max(score, ASSISTED), True
                flags.append("SYNTHETIC (external opinion, not proof): " + ("; ".join(opinion["reasons"]) or "image appears generated"))

        if synthetic:
            summary = "Evidence identified as computer-generated or altered."
        elif score >= REGION:
            summary = "Signs of editing. Obtain the original file before relying on this image."
        else:
            summary = "No sign of editing found. This does not prove the image is original."
        result = self._result(score, flags, summary)
        result.update(ela_stats=stats, gps_lat=gps[0], gps_lon=gps[1], synthetic=synthetic)
        return result

    @staticmethod
    def _inconsistent_region(image: Image.Image) -> Tuple[Optional[str], dict]:
        """
        Error level analysis on the original pixels of a JPEG.

        Areas pasted in after the last save re-compress differently. Residuals are
        compared only between blocks of similar texture, since detailed areas always
        have higher residuals. Reports only a compact group of strong outliers.
        """
        if image.format != "JPEG" or min(image.size) < 256:
            return None, {}
        rgb = image.convert("RGB")
        if max(rgb.size) > 4000:
            return None, {}
        buffer = io.BytesIO()
        rgb.save(buffer, "JPEG", quality=settings.ela_quality)
        residual = np.asarray(ImageChops.difference(rgb, Image.open(buffer).convert("RGB")), dtype=np.float32).mean(axis=2)
        grey = np.asarray(rgb.convert("L"), dtype=np.float32)
        size = 32
        rows, cols = grey.shape[0] // size, grey.shape[1] // size

        def blocks(array):
            return array[:rows * size, :cols * size].reshape(rows, size, cols, size).swapaxes(1, 2).reshape(rows, cols, -1)

        level = blocks(residual).mean(axis=2)
        detail = np.log1p(blocks(np.abs(np.gradient(grey)[0]) + np.abs(np.gradient(grey)[1])).mean(axis=2))
        x, y = detail.ravel(), np.log1p(level.ravel())
        slope, intercept = np.polyfit(x, y, 1)
        deviation = (y - (slope * x + intercept)).reshape(rows, cols)
        centre = np.median(deviation)
        spread = 1.4826 * np.median(np.abs(deviation - centre)) + 1e-6
        z = (deviation - centre) / spread
        stats = {"mean_difference": round(float(level.mean()), 2), "std_difference": round(float(level.std()), 2), "strongest_region": round(float(z.max()), 1)}
        ys, xs = np.nonzero(z > 6)
        share = len(ys) / (rows * cols)
        if len(ys) < 6 or share > 0.25:
            return None, stats
        area = (np.ptp(ys) + 1) * (np.ptp(xs) + 1)
        if len(ys) / area < 0.5:       # scattered outliers are texture, not a pasted region
            return None, stats
        vertical = ("top", "middle", "bottom")[min(int(ys.mean() / rows * 3), 2)]
        horizontal = ("left", "centre", "right")[min(int(xs.mean() / cols * 3), 2)]
        return f"{vertical} {horizontal}", stats

    @staticmethod
    def _exif(image: Image.Image) -> Tuple[dict, Tuple[Optional[float], Optional[float]]]:
        try:
            raw = image.getexif()
            tags = dict(raw.items())
            tags.update(raw.get_ifd(ExifTags.IFD.Exif))
            gps = raw.get_ifd(ExifTags.IFD.GPSInfo)
        except Exception:
            return {}, (None, None)

        def degrees(value, ref):
            try:
                d = float(value[0]) + float(value[1]) / 60 + float(value[2]) / 3600
                return round(-d if str(ref).upper() in ("S", "W") else d, 6)
            except Exception:
                return None

        return ({ExifTags.TAGS.get(k, k): v for k, v in tags.items()}, (degrees(gps.get(2), gps.get(1)), degrees(gps.get(4), gps.get(3))))

    @staticmethod
    def _result(score: float, flags: List[str], summary: str, analysed: bool = True) -> dict:
        return {
            "tamper_score": round(score, 3), "is_tampered": score >= settings.ela_tamper_threshold, "synthetic": False,
            "flags": flags, "summary": summary, "ela_stats": {}, "gps_lat": None, "gps_lon": None, "analysed": analysed,
        }
