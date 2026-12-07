"""Local OCR using OpenCV preprocessing and Tesseract.

Images are processed strictly in memory. Never sent to any online model or logged.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import cv2
import numpy as np
import pytesseract


def _configure_tesseract_cmd() -> None:
    """Point pytesseract at Tesseract on Windows if it is not on PATH."""
    if shutil.which("tesseract"):
        return
    for candidate in (
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")),
    ):
        if candidate.is_file():
            pytesseract.pytesseract.tesseract_cmd = str(candidate)
            return


_configure_tesseract_cmd()

TARGET_OCR_LANGS = ("eng", "kan", "hin", "tam", "tel")
LOW_CONFIDENCE_THRESHOLD = 55.0
MIN_READABLE_WORDS = 3


@dataclass(frozen=True)
class OCRLine:
    text: str
    bbox: dict[str, float]  # normalized [0..1]: x0, y0, x1, y1
    confidence: float


@dataclass(frozen=True)
class OCRResult:
    lines: list[OCRLine]
    mean_confidence: float
    used_langs: list[str]
    missing_target_langs: list[str]
    low_quality_warning: str | None


def get_tesseract_language_status() -> dict[str, list[str]]:
    """Return installed languages and missing target Indic/English packs."""
    try:
        installed = sorted(pytesseract.get_languages(config=""))
    except Exception:
        installed = []
    missing = [lang for lang in TARGET_OCR_LANGS if lang not in installed]
    available_targets = [lang for lang in TARGET_OCR_LANGS if lang in installed]
    return {
        "installed": installed,
        "available_targets": available_targets,
        "missing_targets": missing,
    }


def preprocess_image_for_ocr(image_bgr: np.ndarray) -> np.ndarray:
    """Upscale, grayscale, denoise, deskew, and binarize a document photo."""
    height, width = image_bgr.shape[:2]
    if width < 1200:
        scale = 1200.0 / max(width, 1)
        image_bgr = cv2.resize(
            image_bgr,
            (int(width * scale), int(height * scale)),
            interpolation=cv2.INTER_CUBIC,
        )

    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    denoised = cv2.medianBlur(gray, 3)

    # Estimate skew from foreground pixels and rotate back if noticeably tilted
    _, otsu_inv = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(otsu_inv > 0))
    if len(coords) > 100:
        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle
        if 0.5 < abs(angle) < 15.0:
            h, w = denoised.shape[:2]
            matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
            denoised = cv2.warpAffine(
                denoised,
                matrix,
                (w, h),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_REPLICATE,
            )

    binary = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    return binary


def run_local_ocr_on_bgr(
    image_bgr: np.ndarray,
    requested_langs: list[str] | None = None,
) -> OCRResult:
    """Run OpenCV preprocessing + Tesseract image_to_data on an in-memory image."""
    lang_status = get_tesseract_language_status()
    available = lang_status["available_targets"]

    if requested_langs:
        chosen = [lang for lang in requested_langs if lang in available]
    else:
        chosen = list(available)

    if not chosen:
        chosen = ["eng"] if "eng" in lang_status["installed"] else lang_status["installed"][:1]
    if not chosen:
        raise RuntimeError("No Tesseract language packs are installed.")

    processed = preprocess_image_for_ocr(image_bgr)
    img_h, img_w = processed.shape[:2]

    lang_arg = "+".join(chosen)
    data = pytesseract.image_to_data(
        processed,
        lang=lang_arg,
        config="--psm 6",
        output_type=pytesseract.Output.DICT,
    )

    grouped: dict[tuple[int, int, int], dict] = {}
    confidences: list[float] = []

    n_items = len(data.get("text", []))
    for i in range(n_items):
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf >= 0:
            confidences.append(conf)

        key = (
            int(data["block_num"][i]),
            int(data["par_num"][i]),
        )
        left = int(data["left"][i])
        top = int(data["top"][i])
        width = int(data["width"][i])
        height = int(data["height"][i])

        entry = grouped.setdefault(
            key,
            {
                "words": [],
                "x0": left,
                "y0": top,
                "x1": left + width,
                "y1": top + height,
                "confs": [],
            },
        )
        entry["words"].append(word)
        entry["x0"] = min(entry["x0"], left)
        entry["y0"] = min(entry["y0"], top)
        entry["x1"] = max(entry["x1"], left + width)
        entry["y1"] = max(entry["y1"], top + height)
        if conf >= 0:
            entry["confs"].append(conf)

    lines: list[OCRLine] = []
    for entry in grouped.values():
        line_text = " ".join(entry["words"]).strip()
        if not line_text:
            continue
        mean_line_conf = (
            sum(entry["confs"]) / len(entry["confs"]) if entry["confs"] else 0.0
        )
        lines.append(
            OCRLine(
                text=line_text,
                bbox={
                    "x0": round(max(0.0, entry["x0"] / img_w), 4),
                    "y0": round(max(0.0, entry["y0"] / img_h), 4),
                    "x1": round(min(1.0, entry["x1"] / img_w), 4),
                    "y1": round(min(1.0, entry["y1"] / img_h), 4),
                },
                confidence=round(mean_line_conf, 1),
            )
        )

    mean_conf = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
    low_quality_warning: str | None = None
    if len(confidences) < MIN_READABLE_WORDS or mean_conf < LOW_CONFIDENCE_THRESHOLD:
        low_quality_warning = (
            f"OCR confidence is low ({mean_conf}%); please upload a clearer, well-lit photo."
        )

    return OCRResult(
        lines=lines,
        mean_confidence=mean_conf,
        used_langs=chosen,
        missing_target_langs=lang_status["missing_targets"],
        low_quality_warning=low_quality_warning,
    )


def run_local_ocr_on_bytes(
    image_bytes: bytes,
    requested_langs: list[str] | None = None,
) -> OCRResult:
    """Decode uploaded image bytes in memory and run local OCR."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    image_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise ValueError("Could not decode image bytes.")
    return run_local_ocr_on_bgr(image_bgr, requested_langs=requested_langs)
