"""
SHA-256 hashing of evidence files, reports and complaint text.
A hash value is required in the certificate under Section 63 of the Bharatiya Sakshya Adhiniyam 2023.
"""
import hashlib
import json
from pathlib import Path


class HashService:
    """
    Cryptographic integrity layer for all evidence and generated documents.
    Hashes are recorded on receipt and can be checked at any time.
    """

    @staticmethod
    def hash_file(file_path: str | Path) -> str:
        """Compute SHA-256 hash of a file. Used for evidence files and FIR PDFs."""
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256.update(chunk)
        return sha256.hexdigest()

    @staticmethod
    def hash_bytes(data: bytes) -> str:
        """Compute SHA-256 hash of raw bytes."""
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def hash_text(text: str) -> str:
        """Compute SHA-256 hash of a text string (UTF-8 encoded)."""
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def hash_report_content(description: str, extracted_text: str, complainant: str) -> str:
        """
        Canonical content hash for a report submission.
        Combines key immutable fields — used to detect duplicate submissions.
        """
        canonical = json.dumps({
            "complainant": complainant.strip().lower(),
            "description": description.strip(),
            "extracted_text": extracted_text.strip() if extracted_text else "",
        }, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def verify_file_integrity(file_path: str | Path, expected_hash: str) -> bool:
        """Verify a file's current hash matches its recorded hash. Detects tampering."""
        current_hash = HashService.hash_file(file_path)
        return current_hash == expected_hash
