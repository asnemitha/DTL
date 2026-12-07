"""Phase 2 end-to-end in-memory text extraction, masking, and regex pipeline."""

from dataclasses import asdict
from typing import Callable

from .cache import load_demo_cache, save_demo_cache
from .card_schema import CircularCard
from .extractors import extract_amounts, extract_dates
from .glossary import GLOSSARY_REVIEW_STATUS
from .llm_client import generate_validated_card
from .masking import mask_sensitive_text
from .ocr import OCRLine, get_tesseract_language_status, run_local_ocr_on_bytes
from .pdf_extract import ExtractedBlock, extract_pdf_blocks
from .sentences import build_sentences
from .two_key import apply_two_key_rule
from .upload import ValidatedUpload


_UNVERIFIED_AUDIO_PREFIX = {
    "en": "Note: Some dates or monetary amounts could not be fully verified; please confirm them directly with the issuing office. ",
    "kn": "ಗಮನಿಸಿ: ಕೆಲವು ದಿನಾಂಕಗಳು ಅಥವಾ ಹಣದ ಮೊತ್ತಗಳನ್ನು ಸಂಪೂರ್ಣವಾಗಿ ದೃಢೀಕರಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ; ದಯವಿಟ್ಟು ಕಚೇರಿಯಲ್ಲಿ ಪರಿಶೀಲಿಸಿ. ",
    "hi": "ध्यान दें: कुछ तिथियों या राशियों की पूरी पुष्टि नहीं हो सकी है; कृपया संबंधित कार्यालय से इनकी पुष्टि करें। ",
    "ta": "கவனிக்கவும்: சில தேதிகள் அல்லது பணத் தொகைகளை முழுமையாக உறுதிப்படுத்த முடியவில்லை; அலுவலகத்தில் சரிபார்க்கவும். ",
    "te": "గమనిక: కొన్ని తేదీలు లేదా డబ్బు మొత్తాలను పూర్తిగా నిర్ధారించలేకపోయాము; దయచేసి కార్యాలయంలో సరిచూసుకోండి. ",
}

_VERIFY_OFFICE_PHRASE = {
    "en": "(verify with the office)",
    "kn": "(ಕಚೇರಿಯಲ್ಲಿ ಪರಿಶೀಲಿಸಿ)",
    "hi": "(कार्यालय से पुष्टि करें)",
    "ta": "(அலுவலகத்தில் சரிபார்க்கவும்)",
    "te": "(కార్యాలయంలో సరిచూడండి)",
}


def _hide_unverified_critical(card: CircularCard) -> CircularCard:
    safe = card.model_copy(deep=True)
    lang = safe.language if safe.language in _UNVERIFIED_AUDIO_PREFIX else "en"
    verify_phrase = _VERIFY_OFFICE_PHRASE[lang]
    unverified_tokens: list[str] = []
    flagged = False

    if safe.deadline.status == "check":
        if safe.deadline.value.strip():
            unverified_tokens.append(safe.deadline.value.strip())
        safe.deadline.value = ""
        flagged = True

    for item in safe.money:
        if item.status == "check":
            if item.amount.strip():
                unverified_tokens.append(item.amount.strip())
            item.amount = ""
            item.text = ""
            flagged = True

    if flagged and safe.audio_script.strip():
        script = safe.audio_script
        for tok in unverified_tokens:
            if len(tok) >= 2 and tok in script:
                script = script.replace(tok, verify_phrase)
        prefix = _UNVERIFIED_AUDIO_PREFIX[lang]
        if not script.startswith(prefix):
            script = prefix + script
        safe.audio_script = script

    return safe


def process_document_in_memory(
    upload: ValidatedUpload,
    requested_ocr_langs: list[str] | None = None,
) -> dict:
    """Run PDF/OCR extraction, sentence splitting, PII masking, and date/amount regexes.

    All buffers and mask mappings remain strictly in memory for this call.
    """
    ocr_warnings: list[str] = []
    ocr_langs_used: list[str] = []
    lang_status = get_tesseract_language_status()
    missing_ocr_langs: list[str] = list(lang_status["missing_targets"])

    if upload.kind == "pdf":
        pdf_res = extract_pdf_blocks(
            upload.content, requested_ocr_langs=requested_ocr_langs
        )
        blocks = pdf_res.blocks
        page_sources = pdf_res.page_sources
        ocr_warnings.extend(pdf_res.ocr_warnings)
        ocr_langs_used = pdf_res.ocr_langs_used
    else:
        ocr_res = run_local_ocr_on_bytes(
            upload.content, requested_langs=requested_ocr_langs
        )
        page_sources = {1: "ocr"}
        ocr_langs_used = ocr_res.used_langs
        if ocr_res.low_quality_warning:
            ocr_warnings.append(ocr_res.low_quality_warning)
        blocks = [
            ExtractedBlock(page=1, source="ocr", text=line.text, bbox=line.bbox)
            for line in ocr_res.lines
        ]

    sentence_items = build_sentences(blocks)

    # Mask sentence by sentence, tracking cumulative in-memory mapping & counts
    mask_map: dict[str, str] = {}
    counts = {"aadhaar": 0, "phone": 0, "pan": 0, "account": 0}
    sentence_dicts: list[dict] = []

    for item in sentence_items:
        masked = mask_sensitive_text(item.text, existing_map=mask_map, counters=counts)
        mask_map = masked.mask_map
        counts = masked.counts
        sentence_dicts.append(
            {
                "id": item.id,
                "page": item.page,
                "source": item.source,
                "text": item.text,
                "masked_text": masked.masked_text,
                "bbox": item.bbox,
            }
        )

    # Extract dates & amounts (keep original text, sentence ID, and masked context)
    dates = [asdict(d) for d in extract_dates(sentence_dicts)]
    amounts = [asdict(a) for a in extract_amounts(sentence_dicts)]

    # Explicitly drop in-memory mask_map reference before returning
    mask_map.clear()

    return {
        "file_kind": upload.kind,
        "page_sources": page_sources,
        "ocr_langs_used": ocr_langs_used,
        "missing_ocr_langs": missing_ocr_langs,
        "ocr_warnings": ocr_warnings,
        "sentences": [
            {
                "id": s["id"],
                "page": s["page"],
                "source": s["source"],
                "text": s["masked_text"],
                "bbox": s["bbox"],
            }
            for s in sentence_dicts
        ],
        "masked_text": "\n".join(f"[{s['id']}] {s['masked_text']}" for s in sentence_dicts),
        "mask_counts": counts,
        "dates": dates,
        "amounts": amounts,
    }


def simplify_document_in_memory(
    upload: ValidatedUpload,
    language: str,
    provider: str,
    model_name: str,
    requested_ocr_langs: list[str] | None = None,
    use_demo_cache: bool = False,
    llm_caller: Callable[[str, str], str] | None = None,
) -> dict:
    """Run Phase 2 extraction/masking + Phase 3 LLM, Two-Key, and opt-in demo cache."""
    extracted = process_document_in_memory(
        upload=upload,
        requested_ocr_langs=requested_ocr_langs,
    )
    sentences = extracted["sentences"]
    masked_text = extracted["masked_text"]

    from_cache = False
    if use_demo_cache:
        cached = load_demo_cache(masked_text=masked_text, language=language)
        if cached is not None:
            from_cache = True
            return {
                **extracted,
                "card": _hide_unverified_critical(CircularCard.model_validate(cached["card"])).model_dump(),
                "two_key_notes": cached.get("two_key_notes", []),
                "from_cache": True,
                "review_status": GLOSSARY_REVIEW_STATUS,
                "disclaimer": "A simplified aid, not the official text. Check the original before acting.",
                "training_notice": (
                    "Free-tier AI services may use submitted text for model training. "
                    "Upload only public circulars (personal IDs are masked before sending)."
                ),
            }

    raw_card = generate_validated_card(
        masked_sentences=sentences,
        target_language=language,
        provider=provider,
        model_name=model_name,
        caller=llm_caller,
    )
    sentence_lookup = {s["id"]: s for s in sentences}
    verified_card, two_key_notes = apply_two_key_rule(
        card=raw_card,
        regex_dates=extracted["dates"],
        regex_amounts=extracted["amounts"],
        sentence_lookup=sentence_lookup,
    )
    card_dict = _hide_unverified_critical(verified_card).model_dump()

    if use_demo_cache:
        save_demo_cache(
            masked_text=masked_text,
            language=language,
            payload={"card": card_dict, "two_key_notes": two_key_notes},
        )

    return {
        **extracted,
        "card": card_dict,
        "two_key_notes": two_key_notes,
        "from_cache": from_cache,
        "review_status": GLOSSARY_REVIEW_STATUS,
        "disclaimer": "A simplified aid, not the official text. Check the original before acting.",
        "training_notice": (
            "Free-tier AI services may use submitted text for model training. "
            "Upload only public circulars (personal IDs are masked before sending)."
        ),
    }
