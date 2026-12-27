from __future__ import annotations

import re
from typing import Sequence

from core.contracts import Rect

_FIELD_LABEL_ONLY = re.compile(
    r"(?:your\s+)?(?:account\s+summary|(?:account\s+|available\s+)?balance|"
    r"account\s+(?:number|no\.?|name)|card\s+number|"
    r"pan(?:\s+card)?|aadhaar(?:\s+number)?|email(?:\s+address)?|"
    r"(?:phone|mobile)(?:\s+number)?|password|passcode|otp|"
    r"pin|cvv|ifsc(?:\s+code)?|routing\s+number|iban)"
    r"(?:\s+is)?\s*[:：]?\s*", re.IGNORECASE,
)


def is_field_label_only(text: str) -> bool:
    return bool(_FIELD_LABEL_ONLY.fullmatch(text.strip()))


# --- Compiled regex patterns ---

_PRIVATE_KEY_RE = re.compile(
    r"-----\s*BEGIN\s+(?:[A-Z0-9]+\s+)*PRIVATE\s+KEY\s*-----",
    re.IGNORECASE,
)

_DB_URL_RE = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|mssql|oracle)"
    r"://[^\s:@/]+:[^\s@/]+@[^\s]+",
    re.IGNORECASE,
)

# API keys — tolerate occasional OCR spaces inside tokens
_API_KEY_PATTERNS = (
    # OpenAI / Anthropic style sk-...
    re.compile(r"\bsk\s*[-_]\s*(?:[A-Za-z0-9]\s*[-_]?\s*){16,}"),
    # AWS access key ID AKIA...
    re.compile(r"\bAKIA\s*(?:[0-9A-Z]\s*){16}\b"),
    # GitHub classic personal access token ghp_...
    re.compile(r"\bghp\s*_\s*(?:[A-Za-z0-9]\s*){20,}"),
    # Google API key AIza...
    re.compile(r"\bAIza\s*(?:[0-9A-Za-z\-_]\s*){30,}"),
)

# JWT: eyJ... . eyJ... . sig (tolerate spaces around dots)
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_\-]{6,}\s*\.\s*eyJ[A-Za-z0-9_\-]{6,}\s*\.\s*[A-Za-z0-9_\-]{6,}"
)

_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)

# PAN: 5 letters, 4 digits, 1 letter (allow optional single OCR space groups)
_PAN_RE = re.compile(
    r"\b[A-Z]{5}\s*\d{4}\s*[A-Z]\b"
)

# Card candidate: 13-19 digits with optional spaces/hyphens
_CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)")

# Aadhaar-like: 12 digits starting with 2-9, optionally grouped 4-4-4 (not part of a 16-digit number)
_AADHAAR_RE = re.compile(
    r"(?<!\d)(?<!\d[\s\-])[2-9]\d{3}[\s\-]?\d{4}[\s\-]?\d{4}(?![\s\-]?\d)"
)

# Indian phone: optional +91/91, 10 digits starting 6-9
_IN_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\s*91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)"
)

# International phone: +<country> followed by 7-14 digits (with spaces/hyphens/parens)
_INTL_PHONE_RE = re.compile(
    r"(?<!\w)\+\d{1,3}[\s\-]?(?:\(\d{1,4}\)[\s\-]?)?(?:\d[\s\-]?){6,13}\d(?!\d)"
)

# Credential keywords WITH a nearby value on the same line
_CREDENTIAL_LABEL_VALUE_RE = re.compile(
    r"\b(?:password|passwd|pwd|passcode|otp|one[\s\-]time[\s\-]password|pin|upi\s*pin|cvv|cvc)\b"
    r"(?:\s*(?:is|code|no\.?|number|:|=|-)\s*|\s+)"
    r"([A-Za-z0-9!@#$%^&*._\-]{4,})",
    re.IGNORECASE,
)

# Financial amount paired with a financial word
_FIN_WORD_RE = re.compile(
    r"\b(?:balance|available\s+bal(?:ance)?|account\s+bal(?:ance)?|closing\s+bal(?:ance)?|"
    r"salary|payroll|income|deposit|withdrawal|debited|credited|account\s*(?:no|number)|"
    r"savings|checking|ledger|net\s+worth|statement|outstanding|amount\s+due|total\s+due)\b",
    re.IGNORECASE,
)

_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr|\$|usd|eur|€|£|gbp)\s*\d[\d,]*(?:\.\d{1,2})?"
    r"|\b\d[\d,]*(?:\.\d{1,2})?\s*(?:rs\.?|inr|usd|eur|gbp|rupees?|dollars?)\b",
    re.IGNORECASE,
)

# Standalone labels used by context() to flag adjacent values
_CONTEXT_LABEL_CATEGORIES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:password|passwd|pwd|passcode|otp|one[\s\-]time[\s\-]password|"
            r"pin|upi\s*pin|cvv|cvc|secret(?:\s+key)?|api[\s\-]?key|access[\s\-]?token|"
            r"auth[\s\-]?token|client[\s\-]?secret)\b",
            re.IGNORECASE,
        ),
        "credential",
    ),
    (
        re.compile(
            r"\b(?:balance|available\s+balance|account\s+balance|account\s*(?:no\.?|number)|"
            r"a/c\s*(?:no\.?|number)?|salary|net\s+worth|credit\s+limit|card\s+number|"
            r"routing\s+number|ifsc(?:\s+code)?|iban)\b",
            re.IGNORECASE,
        ),
        "financial",
    ),
)


def _luhn_ok(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse = digits[::-1]
    for i, ch in enumerate(reverse):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _collapse_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def detect(text: str) -> str | None:
    """Return a sensitive category name if text matches a rule, else None."""
    if not text or not text.strip():
        return None

    clean = text.strip()
    collapsed = _collapse_spaces(clean)

    if _PRIVATE_KEY_RE.search(collapsed):
        return "private_key"

    if _DB_URL_RE.search(re.sub(r"\s+", "", clean)):
        return "db_url"

    if _JWT_RE.search(clean):
        return "jwt"

    for pat in _API_KEY_PATTERNS:
        if pat.search(clean):
            return "api_key"

    if _EMAIL_RE.search(collapsed):
        return "email"

    if _PAN_RE.search(collapsed):
        return "pan"

    for m in _CARD_CANDIDATE_RE.finditer(collapsed):
        digits = re.sub(r"\D", "", m.group(0))
        if _luhn_ok(digits):
            return "card"

    if _AADHAAR_RE.search(collapsed):
        return "aadhaar"

    if _INTL_PHONE_RE.search(collapsed) or _IN_PHONE_RE.search(collapsed):
        return "phone"

    if _CREDENTIAL_LABEL_VALUE_RE.search(collapsed):
        return "credential"

    if _FIN_WORD_RE.search(collapsed) and _CURRENCY_AMOUNT_RE.search(collapsed):
        return "financial"

    return None


def _label_category(text: str) -> str | None:
    for pattern, category in _CONTEXT_LABEL_CATEGORIES:
        if pattern.search(text):
            return category
    return None


def context(lines: Sequence[tuple[Rect, str, float]]) -> dict[int, str]:
    """Return {line_index: category} for values next to or below sensitive labels."""
    hits: dict[int, str] = {}

    for i, (label_rect, label_text, _conf) in enumerate(lines):
        cat = _label_category(label_text)
        if cat is None:
            continue

        # Only treat short-ish label lines as keys for neighboring value boxes.
        if len(label_text.strip()) > 48:
            continue

        label_cy = label_rect.y + label_rect.h / 2.0
        label_right = label_rect.x + label_rect.w
        label_bottom = label_rect.y + label_rect.h

        for j, (val_rect, val_text, _vconf) in enumerate(lines):
            if i == j or not val_text.strip():
                continue

            val_cy = val_rect.y + val_rect.h / 2.0
            val_right = val_rect.x + val_rect.w

            # Same row, to the right of the label
            row_tol = max(label_rect.h, val_rect.h) * 0.7
            same_row = (
                abs(val_cy - label_cy) <= row_tol
                and val_rect.x >= label_rect.x
                and val_right > label_right
                and (val_rect.x - label_right) <= max(240, label_rect.h * 12)
            )

            # Directly below the label with horizontal proximity/overlap
            vert_gap = val_rect.y - label_bottom
            h_margin = max(24, label_rect.h * 2)
            below = (
                -label_rect.h * 0.25 <= vert_gap <= max(48, label_rect.h * 2.5)
                and val_rect.x <= label_right + h_margin
                and val_right >= label_rect.x - h_margin
            )

            if below and not same_row and is_field_label_only(val_text):
                # A following label with its own value is a new row, not the
                # preceding label's value. Without that evidence stay cautious.
                for k, (other, other_text, _) in enumerate(lines):
                    if k == i or k == j or not other_text.strip():
                        continue
                    other_cy = other.y + other.h / 2.0
                    if (abs(other_cy - val_cy) <= max(val_rect.h, other.h) * .7 and
                            other.x >= val_right - max(2, val_rect.h * .1) and
                            other.x - val_right <= max(240, val_rect.h * 12)):
                        below = False
                        break

            if same_row or below:
                hits.setdefault(j, cat)

    return hits
