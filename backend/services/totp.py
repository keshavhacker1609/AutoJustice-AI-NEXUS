"""Two-step sign-in codes (RFC 6238), compatible with common authenticator apps."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import List, Optional
from urllib.parse import quote


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: str, code: str, last_step: Optional[int]) -> Optional[int]:
    """The time step the code belongs to, allowing 30 seconds of clock drift. A used step is never accepted again."""
    now = int(time.time()) // 30
    for step in (now - 1, now, now + 1):
        if step > (last_step or 0) and hmac.compare_digest(code_at(secret, step).encode(), code.strip().encode()):
            return step
    return None


def setup_uri(secret: str, account: str, issuer: str) -> str:
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"


def qr_svg(text: str) -> str:
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    qr = QRCode(None, QRErrorCorrectLevel.M)
    qr.addData(text)
    qr.make()
    n = qr.getModuleCount()
    path = "".join(f"M{c + 2} {r + 2}h1v1h-1z" for r in range(n) for c in range(n) if qr.isDark(r, c))
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n + 4} {n + 4}" role="img" aria-label="QR code"><rect width="100%" height="100%" fill="#fff"/><path d="{path}" fill="#000"/></svg>'


def recovery_codes() -> List[str]:
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(8)]


def hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().lower().encode()).hexdigest()
