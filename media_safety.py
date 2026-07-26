from __future__ import annotations

import hashlib
import io
import logging
import os
import tempfile
from dataclasses import dataclass
from typing import Iterable

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from moderation import detect_contact_info

logger = logging.getLogger("dostino.media_safety")


class MediaSafetyError(ValueError):
    """Raised when uploaded media is unsafe or cannot be validated safely."""


@dataclass(frozen=True)
class ImageScanResult:
    clean_bytes: bytes
    mime_type: str
    sha256: str
    width: int
    height: int
    qr_detected: bool
    contact_detected: bool
    scan_reason: str | None


def _decode_qr(image_bgr: np.ndarray) -> tuple[bool, list[str]]:
    detector = cv2.QRCodeDetector()
    decoded: list[str] = []
    detected = False

    try:
        result = detector.detectAndDecodeMulti(image_bgr)
        # OpenCV has returned both 3- and 4-item variants across versions.
        if isinstance(result, tuple) and len(result) >= 3:
            retval = bool(result[0])
            decoded_info = result[1] or ()
            points = result[2]
            if retval or points is not None:
                detected = True
            decoded.extend(str(item) for item in decoded_info if item)
    except Exception:
        logger.debug("QR multi-detection failed", exc_info=True)

    try:
        data, points, _ = detector.detectAndDecode(image_bgr)
        if points is not None:
            detected = True
        if data:
            decoded.append(str(data))
    except Exception:
        logger.debug("QR single-detection failed", exc_info=True)

    return detected, decoded


def _ocr_text(image_rgb: np.ndarray, languages: str = "eng+fas") -> str:
    # OCR is intentionally a single bounded call. It is used only to detect
    # Latin URL/contact markers in user-uploaded images, not to transcribe content.
    import pytesseract

    gray = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2GRAY)
    # Upscale small images and increase contrast enough for URL/handle detection.
    if min(gray.shape[:2]) < 900:
        scale = min(2.0, 900 / max(1, min(gray.shape[:2])))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
    requested = [item.strip() for item in str(languages or "eng").replace(",", "+").split("+") if item.strip()]
    try:
        installed = set(pytesseract.get_languages(config=""))
    except Exception:
        installed = {"eng"}
    selected = [item for item in requested if item in installed]
    if not selected:
        if "eng" in installed:
            selected = ["eng"]
        else:
            raise RuntimeError("No requested Tesseract language is installed")
    text = pytesseract.image_to_string(gray, lang="+".join(selected), config="--psm 11")
    return str(text or "")[:12000]


def _contains_forbidden_ocr_text(texts: Iterable[str]) -> tuple[bool, str | None]:
    joined = "\n".join(str(item or "") for item in texts)
    detection = detect_contact_info(joined)
    if detection.has_contact:
        return True, detection.reason
    # QR payloads can be identifiers even without a conventional URL.
    lowered = joined.lower()
    if any(marker in lowered for marker in ("mailto:", "tel:", "sms:", "whatsapp:", "instagram.com", "discord.gg")):
        return True, "embedded_contact_payload"
    return False, None


def scan_and_sanitize_image(
    data: bytes,
    *,
    max_pixels: int = 24_000_000,
    max_dimension: int = 2048,
    ocr_enabled: bool = True,
    fail_closed: bool = True,
    ocr_languages: str = "eng+fas",
) -> ImageScanResult:
    """Validate, scan, resize, strip metadata, and re-encode a user image.

    The image is blocked when a QR code, URL, handle, phone number, email, or
    obfuscated contact marker is detected. The returned JPEG contains no EXIF.
    """
    if not data:
        raise MediaSafetyError("empty_image")

    try:
        with Image.open(io.BytesIO(data)) as source:
            source.verify()
        with Image.open(io.BytesIO(data)) as source:
            source = ImageOps.exif_transpose(source)
            width, height = source.size
            if width < 64 or height < 64:
                raise MediaSafetyError("image_too_small")
            if width * height > max_pixels:
                raise MediaSafetyError("image_too_large")
            image = source.convert("RGB")
            image.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
            width, height = image.size
            rgb = np.asarray(image)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        if isinstance(exc, MediaSafetyError):
            raise
        raise MediaSafetyError("invalid_image") from exc

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    qr_detected, qr_payloads = _decode_qr(bgr)
    if qr_detected:
        raise MediaSafetyError("qr_code_detected")

    ocr_text = ""
    if ocr_enabled:
        try:
            ocr_text = _ocr_text(rgb, ocr_languages)
        except Exception as exc:
            logger.warning("Image OCR safety scan failed: %s", exc)
            if fail_closed:
                raise MediaSafetyError("ocr_unavailable") from exc

    has_contact, reason = _contains_forbidden_ocr_text([*qr_payloads, ocr_text])
    if has_contact:
        raise MediaSafetyError(reason or "contact_text_detected")

    output = io.BytesIO()
    image.save(output, format="JPEG", quality=88, optimize=True, progressive=True)
    clean = output.getvalue()
    return ImageScanResult(
        clean_bytes=clean,
        mime_type="image/jpeg",
        sha256=hashlib.sha256(clean).hexdigest(),
        width=width,
        height=height,
        qr_detected=False,
        contact_detected=False,
        scan_reason=None,
    )


def validate_ocr_runtime(languages: str = "eng+fas") -> dict[str, object]:
    """Return installed/requested OCR languages and fail if Tesseract is unusable."""
    import pytesseract

    version = str(pytesseract.get_tesseract_version())
    installed = sorted(set(pytesseract.get_languages(config="")))
    requested = [item.strip() for item in str(languages or "eng").replace(",", "+").split("+") if item.strip()]
    selected = [item for item in requested if item in installed]
    if not selected:
        raise MediaSafetyError("ocr_language_unavailable")
    return {"version": version, "installed": installed, "selected": selected}


def scan_video_frames_for_contact(
    data: bytes,
    *,
    ocr_enabled: bool = True,
    fail_closed: bool = True,
    ocr_languages: str = "eng+fas",
    max_frames: int = 10,
) -> None:
    """Sample video frames and reject QR/contact information before storage.

    This does not transcribe speech. Audio introductions therefore remain
    pending until human review, while video frames are scanned automatically.
    """
    if not data:
        raise MediaSafetyError("empty_video")
    path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
            tmp.write(data)
            path = tmp.name
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            raise MediaSafetyError("invalid_video")
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        samples = max(1, min(max_frames, total if total > 0 else max_frames))
        positions = [int(i * max(1, total - 1) / max(1, samples - 1)) for i in range(samples)] if total > 0 else list(range(samples))
        checked = 0
        for pos in positions:
            if total > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            checked += 1
            qr_detected, payloads = _decode_qr(frame)
            if qr_detected:
                raise MediaSafetyError("qr_code_detected")
            texts = list(payloads)
            if ocr_enabled:
                try:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    texts.append(_ocr_text(rgb, ocr_languages))
                except Exception as exc:
                    logger.warning("Video OCR safety scan failed: %s", exc)
                    if fail_closed:
                        raise MediaSafetyError("ocr_unavailable") from exc
            has_contact, reason = _contains_forbidden_ocr_text(texts)
            if has_contact:
                raise MediaSafetyError(reason or "contact_text_detected")
        if checked == 0:
            raise MediaSafetyError("video_frames_unreadable")
    finally:
        try:
            if path:
                os.unlink(path)
        except OSError:
            pass
