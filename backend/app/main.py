"""Circular Simplifier FastAPI application (Phases 1-3)."""

import io
import logging
from typing import Literal
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import pymupdf

from .config import get_settings
from .services.cache import clear_demo_cache
from .services.llm_client import LLMError
from .services.ocr import TARGET_OCR_LANGS, get_tesseract_language_status
from .services.pipeline import process_document_in_memory, simplify_document_in_memory
from .services.upload import MAX_UPLOAD_BYTES, read_and_validate_upload

# Privacy rule: never log document contents, filenames, uploaded bytes, or ID numbers.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("circular_simplifier")

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description="Backend for Circular Simplifier.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict:
    """Return service status and non-sensitive configuration readiness."""
    current = get_settings()
    logger.info("Health check requested")
    return {
        "status": "ok",
        "app": "circular-simplifier",
        "phase": current.phase,
        "llm_provider": current.llm_provider,
        "llm_configured": current.llm_key_configured,
        "supported_languages": ["en", "kn", "hi", "ta", "te"],
    }


@app.get("/api/phase2/capabilities")
def phase2_capabilities() -> dict:
    """Report local PDF/OCR capabilities without exposing host paths or secrets."""
    lang_status = get_tesseract_language_status()
    return {
        "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
        "allowed_extensions": [".pdf", ".png", ".jpg", ".jpeg", ".webp"],
        "pymupdf_version": getattr(pymupdf, "__version__", "installed"),
        "target_ocr_langs": list(TARGET_OCR_LANGS),
        "installed_ocr_langs": lang_status["installed"],
        "available_target_ocr_langs": lang_status["available_targets"],
        "missing_target_ocr_langs": lang_status["missing_targets"],
    }


@app.post("/api/phase2/extract")
async def phase2_extract(
    file: UploadFile = File(...),
    ocr_langs: str = Form(default=""),
) -> dict:
    """Extract numbered sentences, masked text, dates, and amounts in memory."""
    validated = await read_and_validate_upload(file)
    logger.info(
        "Phase 2 extraction started: kind=%s size_bytes=%d",
        validated.kind,
        len(validated.content),
    )

    requested_langs = [
        part.strip()
        for part in ocr_langs.split(",")
        if part.strip()
    ] or None

    result = process_document_in_memory(
        validated,
        requested_ocr_langs=requested_langs,
    )
    logger.info(
        "Phase 2 extraction finished: kind=%s sentences=%d dates=%d amounts=%d",
        validated.kind,
        len(result["sentences"]),
        len(result["dates"]),
        len(result["amounts"]),
    )
    return result


@app.post("/api/simplify")
async def simplify_circular(
    file: UploadFile = File(...),
    language: Literal["en", "kn", "hi", "ta", "te"] = Form(default="en"),
    ocr_langs: str = Form(default=""),
    use_demo_cache: bool = Form(default=False),
) -> dict:
    """Extract, mask in memory, simplify via LLM, and verify with the Two-Key Rule."""
    validated = await read_and_validate_upload(file)
    current = get_settings()
    requested_langs = [
        part.strip()
        for part in ocr_langs.split(",")
        if part.strip()
    ] or None

    logger.info(
        "Simplify request started: kind=%s language=%s demo_cache=%s",
        validated.kind,
        language,
        use_demo_cache,
    )

    try:
        result = simplify_document_in_memory(
            upload=validated,
            language=language,
            provider=current.llm_provider,
            model_name=current.active_llm_model,
            requested_ocr_langs=requested_langs,
            use_demo_cache=use_demo_cache,
        )
    except LLMError as exc:
        logger.warning("Simplify request failed cleanly: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    logger.info(
        "Simplify request finished: language=%s from_cache=%s deadline_status=%s",
        language,
        result["from_cache"],
        result["card"]["deadline"]["status"],
    )
    return result


@app.delete("/api/cache")
def delete_demo_cache() -> dict:
    """Delete any cached demo outputs on disk."""
    removed = clear_demo_cache()
    logger.info("Demo cache cleared: removed=%d", removed)
    return {"deleted_entries": removed}


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)
    language: Literal["en", "kn", "hi", "ta", "te"] = "en"


def _synthesize_gtts_mp3(text: str, language: str) -> bytes:
    from gtts import gTTS

    buf = io.BytesIO()
    tts = gTTS(text=text, lang=language)
    tts.write_to_fp(buf)
    return buf.getvalue()


@app.post("/api/tts")
def text_to_speech_fallback(payload: TTSRequest) -> Response:
    """Generate MP3 audio in memory via gTTS when browser voices are unavailable."""
    logger.info("TTS fallback requested: language=%s chars=%d", payload.language, len(payload.text))
    try:
        audio_bytes = _synthesize_gtts_mp3(payload.text, payload.language)
    except Exception as exc:
        logger.warning("TTS fallback failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Audio synthesis failed.") from exc
    return Response(content=audio_bytes, media_type="audio/mpeg")
