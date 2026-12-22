"""
Video integrity checks: container metadata, and optional Gemini review of frames.

Low bit rate, a missing creation date and re-encoding are normal for videos sent
through messaging apps, so they are recorded but never raise the score.
"""
import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import List

from config import settings
from services import ai_assist

logger = logging.getLogger(__name__)

FACE_SWAP_TOOLS = re.compile(r"faceswap|deepfacelab|deepfake|reface|avatarify|wav2lip|heygen|synthesia|runway|\bsora\b|pika labs", re.I)
SOURCE_TYPE = re.compile(rb"trainedAlgorithmicMedia", re.I)


class VideoForensicsService:
    def analyze(self, file_path) -> dict:
        path = Path(file_path)
        flags: List[str] = []
        score, synthetic = 0.0, False
        metadata = self._probe(path)
        tags = " ".join(str(v) for v in metadata.get("tags", {}).values())
        with open(path, "rb") as handle:
            head = handle.read(4_000_000)

        tool = FACE_SWAP_TOOLS.search(tags)
        if tool or SOURCE_TYPE.search(head):
            score, synthetic = 0.95, True
            flags.append(f"SYNTHETIC: video metadata names a generation tool ({tool.group(0)})" if tool else "SYNTHETIC: embedded content credentials state that this video was computer-generated")
        if metadata.get("duration"):
            flags.append(f"INFO: duration {float(metadata['duration']):.0f} seconds")
        created = metadata.get("tags", {}).get("creation_time")
        flags.append(f"INFO: created {created}" if created else "INFO: no creation date; normal for videos shared through messaging apps")

        if not synthetic and ai_assist.enabled():
            opinions = self._review_frames(path)
            positive = [o for o in opinions if o["generated"] and o["confidence"] >= 0.80]
            if len(positive) >= 2:
                score, synthetic = 0.75, True
                flags.append("SYNTHETIC (external opinion, not proof): " + "; ".join(positive[0]["reasons"]))

        summary = "Video identified as computer-generated or altered." if synthetic else "No sign of synthetic content found. This does not prove the video is original."
        return {
            "tamper_score": score, "is_tampered": score >= settings.ela_tamper_threshold, "synthetic": synthetic, "flags": flags,
            "summary": summary, "metadata": metadata, "format": path.suffix.lower(), "layer_scores": {},
        }

    @staticmethod
    def _probe(path: Path) -> dict:
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                capture_output=True, text=True, timeout=20)
            data = json.loads(result.stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return {}
        info = data.get("format", {})
        tags = {str(k).lower(): str(v)[:200] for k, v in info.get("tags", {}).items()}
        for stream in data.get("streams", []):
            for key, value in stream.get("tags", {}).items():
                tags.setdefault(str(key).lower(), str(value)[:200])
        return {"duration": info.get("duration"), "bit_rate": info.get("bit_rate"), "format_name": info.get("format_name"), "tags": tags}

    @staticmethod
    def _review_frames(path: Path) -> List[dict]:
        opinions = []
        try:
            import cv2
            capture = cv2.VideoCapture(str(path))
            total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            with tempfile.TemporaryDirectory() as folder:
                for i in range(1, 4):
                    capture.set(cv2.CAP_PROP_POS_FRAMES, total * i // 4)
                    ok, frame = capture.read()
                    if ok:
                        target = Path(folder) / f"{i}.jpg"
                        cv2.imwrite(str(target), frame)
                        opinion = ai_assist.looks_generated(target)
                        if opinion:
                            opinions.append(opinion)
            capture.release()
        except Exception:
            logger.exception("Frame review failed for %s", path.name)
        return opinions


video_forensics_service = VideoForensicsService()
