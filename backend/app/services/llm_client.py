"""LLM prompt contract and provider client (Gemini primary, Groq optional).

Strictly sends ONLY masked numbered sentences + glossary. Never sends raw text,
unmasked IDs, or images. Never logs prompts or document contents.
"""

import json
import os
import re
from typing import Callable

from pydantic import ValidationError

from .card_schema import CircularCard, validate_card_source_ids
from .glossary import format_glossary_for_prompt

LANGUAGE_NAMES = {
    "en": "English",
    "kn": "Kannada",
    "hi": "Hindi",
    "ta": "Tamil",
    "te": "Telugu",
}


class LLMError(RuntimeError):
    """Raised when the LLM call or response validation fails."""


def build_simplification_prompt(
    masked_sentences: list[dict],
    target_language: str,
    retry_reason: str | None = None,
) -> str:
    """Build the Section 9 plain-language prompt contract."""
    lang_name = LANGUAGE_NAMES.get(target_language, "English")
    glossary_block = format_glossary_for_prompt(target_language)
    sentences_block = "\n".join(
        f"[{s['id']}] (Page {s['page']}): {s['text']}" for s in masked_sentences
    )

    retry_note = (
        f"\nPREVIOUS OUTPUT ERROR (fix this): {retry_reason}\n"
        if retry_reason
        else ""
    )

    return f"""You are a plain-language assistant for official and government documents.
Translate and simplify the document into {lang_name} ({target_language}) at roughly a 6th-grade reading level.

STRICT RULES:
1. Use ONLY the numbered sentences provided below. Do not add outside facts, legal advice, or predictions.
2. Every item in applies_to, documents, steps, money, warnings, and deadline MUST cite valid source_ids from [S1..Sn].
3. If a field has no support in the document, leave it as an empty list [] (or empty deadline value ""). Never invent facts.
4. Keep dates and monetary amounts in their original numerals/format as written in the circular.
5. DEADLINE RULE: Never treat a date as the deadline just because it is the only date. Ignore circular issue dates, older/superseded dates, and programme start/commencement dates (e.g. if a deadline was "extended from X to Y", Y is the deadline, not X). If no clear deadline exists, set deadline.value to "" and deadline.source_ids to []. If unclear or conflicting, set deadline.status to "check".
6. Keep steps to at most 6 clear, informative numbered actions. Write complete, helpful plain-language points for applies_to, documents, steps, and warnings rather than terse fragments.
7. Write an elaborative, thorough audio_script in {lang_name} (roughly 220 to 380 words, about 2 to 3 minutes when read aloud) in natural spoken prose. Cover: (a) what the circular is about and who issued it, (b) the deadline first if one exists, (c) who this applies to, (d) every required document and any details mentioned, (e) each step in order, (f) any fees, amounts, or penalties, and (g) all important warnings or conditions — using ONLY facts from the numbered sentences.
8. Return ONLY valid JSON matching this exact schema (no markdown fences, no commentary):
{{
  "language": "{target_language}",
  "title": "",
  "issuing_body": "",
  "deadline": {{"value": "", "source_ids": [], "status": "verified"}},
  "applies_to": [{{"text": "", "source_ids": []}}],
  "documents": [{{"text": "", "source_ids": []}}],
  "steps": [{{"text": "", "source_ids": []}}],
  "money": [{{"text": "", "amount": "", "source_ids": [], "status": "verified"}}],
  "warnings": [{{"text": "", "source_ids": []}}],
  "audio_script": ""
}}

APPROVED GLOSSARY ({lang_name}):
{glossary_block}
{retry_note}
MASKED NUMBERED SENTENCES:
{sentences_block}
"""


def _extract_json_object(raw_text: str) -> str:
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def call_gemini_text(prompt: str, model_name: str) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("GEMINI_API_KEY is not configured in .env.")
    from google import genai

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
    except Exception as exc:
        raise LLMError(f"Gemini API request failed: {exc}") from exc
    text = getattr(response, "text", None) or ""
    if not text.strip():
        raise LLMError("Gemini returned an empty response.")
    return text


def call_groq_text(prompt: str, model_name: str) -> str:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise LLMError("GROQ_API_KEY is not configured in .env.")
    from groq import Groq

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
        )
    except Exception as exc:
        raise LLMError(f"Groq API request failed: {exc}") from exc
    text = (completion.choices[0].message.content or "") if completion.choices else ""
    if not text.strip():
        raise LLMError("Groq returned an empty response.")
    return text


def generate_validated_card(
    masked_sentences: list[dict],
    target_language: str,
    provider: str,
    model_name: str,
    caller: Callable[[str, str], str] | None = None,
) -> CircularCard:
    """Call the LLM and validate schema + source_ids, retrying once on invalid JSON/schema."""
    if not masked_sentences:
        raise LLMError("No sentences extracted from document.")

    if caller is None:
        caller = call_groq_text if provider == "groq" else call_gemini_text

    valid_ids = {s["id"] for s in masked_sentences}
    retry_reason: str | None = None
    last_error = "Invalid LLM output"

    for attempt in range(2):
        prompt = build_simplification_prompt(
            masked_sentences=masked_sentences,
            target_language=target_language,
            retry_reason=retry_reason,
        )
        raw = caller(prompt, model_name)
        try:
            payload = json.loads(_extract_json_object(raw))
            payload["language"] = target_language
            card = CircularCard.model_validate(payload)
            id_errors = validate_card_source_ids(card, valid_ids)
            if id_errors:
                raise ValueError("; ".join(id_errors))
            return card
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = str(exc)
            retry_reason = f"{type(exc).__name__}: {last_error}"
            if attempt == 1:
                break

    raise LLMError(f"LLM failed schema/citation validation after retry: {last_error}")
