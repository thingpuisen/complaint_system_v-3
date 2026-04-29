import json
import mimetypes
import os
import re
from dataclasses import dataclass
from typing import Optional

from .models import DEPARTMENT_CHOICES, Complaint


@dataclass(frozen=True)
class RouteSuggestion:
    department: str
    confidence: float = 0.0
    rationale: str = ""


_DEPT_SLUGS = {slug for slug, _ in DEPARTMENT_CHOICES}


def _extract_json_object(text: str) -> Optional[dict]:
    """
    Best-effort JSON extraction from LLM output.
    Accepts plain JSON or fenced blocks; returns the first top-level JSON object found.
    """
    if not text:
        return None

    # Prefer fenced ```json ... ``` if present
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, re.IGNORECASE)
    candidates = [fence.group(1)] if fence else []

    # Fallback: first {...} blob
    if not candidates:
        blob = re.search(r"(\{[\s\S]*\})", text)
        if blob:
            candidates.append(blob.group(1))

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except Exception:
            continue
    return None


def _build_gemini_payload(complaint: Complaint):
    department_choices = [{"slug": s, "name": n} for s, n in DEPARTMENT_CHOICES]
    prompt = (
        "You are an assistant that routes city complaints to the correct department.\n"
        "Return ONLY valid JSON with keys: department, confidence, rationale.\n"
        "Rules:\n"
        "- department MUST be one of the provided department slugs.\n"
        "- confidence is a number 0..1.\n"
        "- If unsure, choose 'admin'.\n"
        "\n"
        f"Departments: {json.dumps(department_choices, ensure_ascii=False)}\n"
        "\n"
        f"Complaint category: {complaint.category}\n"
        f"Title: {complaint.title}\n"
        f"Description: {complaint.description}\n"
        f"Location: {complaint.location or ''}\n"
        "If an image is provided, use it as additional context.\n"
    )

    payload = [prompt]
    photo_field = getattr(complaint, "photo", None)
    if not photo_field:
        return payload

    try:
        photo_field.open("rb")
        image_bytes = photo_field.read()
    except Exception:
        return payload
    finally:
        try:
            photo_field.close()
        except Exception:
            pass

    if not image_bytes:
        return payload

    max_image_bytes = int(os.environ.get("GEMINI_MAX_IMAGE_BYTES", 4 * 1024 * 1024))
    if len(image_bytes) > max_image_bytes:
        return payload

    guessed_mime, _ = mimetypes.guess_type(getattr(photo_field, "name", "") or "")
    mime_type = guessed_mime or "image/jpeg"
    if not mime_type.startswith("image/"):
        return payload

    payload.append({"mime_type": mime_type, "data": image_bytes})
    return payload


def suggest_department_with_gemini(complaint: Complaint) -> Optional[RouteSuggestion]:
    """
    Uses Gemini to suggest an assigned department slug (one of DEPARTMENT_CHOICES).

    Controlled by env:
    - GEMINI_API_KEY (required)
    - GEMINI_MODEL (default: gemini-1.5-pro; gemini-pro also supported)
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model_name = (os.environ.get("GEMINI_MODEL") or "gemini-1.5-pro").strip()

    try:
        import google.generativeai as genai  # type: ignore
    except Exception:
        # Dependency not installed
        return None

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(model_name)

    payload = _build_gemini_payload(complaint)

    try:
        resp = model.generate_content(payload)
    except Exception:
        return None

    text = getattr(resp, "text", "") or ""
    data = _extract_json_object(text)
    if not isinstance(data, dict):
        return None

    dept = str(data.get("department", "")).strip()
    if dept not in _DEPT_SLUGS:
        dept = "admin"

    try:
        confidence = float(data.get("confidence", 0.0))
    except Exception:
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))

    rationale = str(data.get("rationale", "")).strip()

    return RouteSuggestion(department=dept, confidence=confidence, rationale=rationale)


def try_auto_route_complaint(complaint: Complaint) -> Optional[RouteSuggestion]:
    """
    Assigns complaint.assigned_department if currently empty.
    Never raises; returns the suggestion if assignment happened.
    """
    if complaint.assigned_department:
        return None

    suggestion = suggest_department_with_gemini(complaint)
    if not suggestion:
        return None

    complaint.assigned_department = suggestion.department
    complaint.save(update_fields=["assigned_department", "updated_at"])
    return suggestion

