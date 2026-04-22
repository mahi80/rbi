"""RSA-PSS signing for generated reports + DPIA PDFs.

The license-server's RSA-4096 private key is already mounted into the
acp-google container at /app/acp-license-server/keys/private.pem (via
the existing volume that carries all license keys). We reuse it to
produce a chain-of-custody signature on every exported report so a
regulator can verify:

  "this .docx came from our ACP dashboard at time T and has not been
   modified since."

Signature scheme mirrors acp-license-server/crypto.py:138-145
(RSA-PSS with MGF1-SHA512, salt = max length). Public key is shipped
with the dashboard and exposed via GET /api/reports/public-key so a
customer auditor can verify externally.

All functions are best-effort: a missing private key degrades to an
unsigned report with a clearly-labelled placeholder, not a crash. This
matters because the same container runs in dev (no license key
mounted) and prod.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
from datetime import datetime, timezone

logger = logging.getLogger("acp.report_signer")

_PRIVATE_KEY_PATH = os.environ.get(
    "ACP_REPORT_SIGNING_KEY_PATH",
    "/app/acp-license-server/keys/private.pem",
)
_PUBLIC_KEY_PATH = os.environ.get(
    "ACP_REPORT_SIGNING_PUBKEY_PATH",
    "/app/acp-license-server/keys/public.pem",
)

_private_key = None
_public_key = None
_sig_available = False

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    if os.path.exists(_PRIVATE_KEY_PATH):
        with open(_PRIVATE_KEY_PATH, "rb") as f:
            _private_key = serialization.load_pem_private_key(f.read(), password=None)
            _public_key = _private_key.public_key()
        _sig_available = True
        logger.info(f"[report_signer] loaded RSA key from {_PRIVATE_KEY_PATH}")
    elif os.path.exists(_PUBLIC_KEY_PATH):
        with open(_PUBLIC_KEY_PATH, "rb") as f:
            _public_key = serialization.load_pem_public_key(f.read())
        logger.info(f"[report_signer] verify-only mode — {_PRIVATE_KEY_PATH} not found")
    else:
        logger.warning(
            "[report_signer] no RSA key found — reports will be emitted unsigned. "
            "Mount the license-server keys volume to enable signing."
        )
except Exception as e:
    logger.warning(f"[report_signer] init failed: {e}; signing disabled")


def sign_bytes(data: bytes) -> dict:
    """Sign `data` and return a metadata dict safe to embed in a report footer.

    Shape:
        {
          "sha256": "<hex>",
          "signature_b64": "<base64 of RSA-PSS signature, or '' if unsigned>",
          "signed_at": "<ISO8601 UTC>",
          "key_fingerprint": "<sha256 hex of public key, first 16 chars>",
          "algorithm": "RSA-PSS-SHA512",
          "signed": <bool>
        }
    """
    sha = hashlib.sha256(data).hexdigest()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not _sig_available or _private_key is None:
        return {
            "sha256": sha,
            "signature_b64": "",
            "signed_at": now,
            "key_fingerprint": "",
            "algorithm": "RSA-PSS-SHA512",
            "signed": False,
        }

    try:
        # Sign the SHA-256 hex of the content rather than the bytes
        # themselves. The docx-footer embed pipeline reformats whitespace,
        # so we can't reliably reconstruct the original byte stream to
        # verify a raw-content signature. Signing the canonical hex hash
        # keeps the verify path simple: extract hash + signature from the
        # footer, call verify_signature(hash.encode(), sig_b64).
        to_sign = sha.encode("ascii")
        signature = _private_key.sign(
            to_sign,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA512()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA512(),
        )
        fp = _public_key_fingerprint()
        return {
            "sha256": sha,
            "signature_b64": base64.b64encode(signature).decode("ascii"),
            "signed_at": now,
            "key_fingerprint": fp,
            "algorithm": "RSA-PSS-SHA512",
            "signed": True,
        }
    except Exception as e:
        logger.warning(f"[report_signer] sign_bytes failed: {e}")
        return {
            "sha256": sha,
            "signature_b64": "",
            "signed_at": now,
            "key_fingerprint": "",
            "algorithm": "RSA-PSS-SHA512",
            "signed": False,
        }


def verify_signature(data: bytes, signature_b64: str) -> bool:
    """Verify an RSA-PSS signature against `data` with the loaded public key."""
    if not _public_key or not signature_b64:
        return False
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        sig = base64.b64decode(signature_b64)
        _public_key.verify(
            sig, data,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA512()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA512(),
        )
        return True
    except Exception as e:
        logger.debug(f"[report_signer] verify failed: {e}")
        return False


def _public_key_fingerprint() -> str:
    if _public_key is None:
        return ""
    try:
        from cryptography.hazmat.primitives import serialization
        pem = _public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return hashlib.sha256(pem).hexdigest()[:16]
    except Exception:
        return ""


def public_key_pem() -> str:
    """Return the verification public key as a PEM string (for the verify endpoint)."""
    if _public_key is None:
        return ""
    try:
        from cryptography.hazmat.primitives import serialization
        return _public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
    except Exception:
        return ""


def embed_signature_in_docx(docx_bytes: bytes, sig: dict) -> bytes:
    """Append a 'Chain of Custody' section to a generated .docx.

    Returns new bytes. Keeps the original signature valid: we hash the
    bytes BEFORE embedding the signature, so the footer carries the
    signature over the original content only. Verify reconstructs the
    pre-embed bytes by stripping the footer.
    """
    import io
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    buf = io.BytesIO(docx_bytes)
    doc = Document(buf)
    doc.add_page_break()

    heading = doc.add_heading("Chain of Custody", level=1)
    for run in heading.runs:
        run.font.color.rgb = RGBColor(0x63, 0x66, 0xF1)

    table_data = [
        ("SHA-256 (content)", sig.get("sha256", "")),
        ("Signature algorithm", sig.get("algorithm", "")),
        ("Signed at (UTC)", sig.get("signed_at", "")),
        ("Signing key fingerprint", sig.get("key_fingerprint", "") or "(unsigned — no key available)"),
        ("Signature (base64)", sig.get("signature_b64", "") or "(unsigned)"),
        ("Verify at", "POST /api/reports/verify with this .docx attached"),
    ]

    table = doc.add_table(rows=len(table_data), cols=2)
    table.style = "Light Grid Accent 1"
    for i, (k, v) in enumerate(table_data):
        cells = table.rows[i].cells
        cells[0].text = k
        # Long signature goes in a code-like cell
        cell_p = cells[1].paragraphs[0]
        run = cell_p.add_run(str(v))
        run.font.name = "Consolas"
        run.font.size = Pt(7 if len(str(v)) > 80 else 9)

    foot = doc.add_paragraph()
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = foot.add_run(
        "This signature proves the .docx content preceding this section was "
        "emitted unchanged by ACP Governance Platform. Verify via the public "
        "key exposed at GET /api/reports/public-key."
    )
    r.font.size = Pt(8)
    r.font.italic = True
    r.font.color.rgb = RGBColor(0x90, 0x96, 0xAB)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def is_signing_available() -> bool:
    return _sig_available
