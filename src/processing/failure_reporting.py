from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(password|passwd|pwd|token|access[_ -]?token|client[_ -]?secret|"
    r"authorization|api[_ -]?key|connection[_ -]?string)\b\s*[:=]\s*([^\s;,]+)"
)
_CONNECTION_VALUE = re.compile(
    r"(?i)\b(server|data source|database|initial catalog|uid|user id)\s*=\s*([^;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_URL_CREDENTIALS = re.compile(r"(?i)(https?://)[^\s/@:]+:[^\s/@]+@")
_SAFE_ERROR_TYPE = re.compile(r"[^A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class RecordFailure:
    url: str | None
    model_number: str | None
    manufacturer_sku: str | None
    product_title: str | None
    stage: str
    error_type: str
    message: str
    manual_review_action: str | None = None
    queue_id: int | None = None
    retryable: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_record_failure(
    *,
    url: str | None,
    stage: str,
    error: BaseException | str,
    error_type: str | None = None,
    model_number: str | None = None,
    manufacturer_sku: str | None = None,
    product_title: str | None = None,
    manual_review_action: str | None = None,
    queue_id: int | None = None,
    retryable: bool | None = None,
) -> RecordFailure:
    resolved_type = error_type or (
        type(error).__name__ if isinstance(error, BaseException) else "RecordError"
    )
    message = sanitize_error_message(str(error))
    return RecordFailure(
        url=_optional_text(url),
        model_number=_optional_text(model_number),
        manufacturer_sku=_optional_text(manufacturer_sku),
        product_title=_optional_text(product_title),
        stage=stage,
        error_type=_safe_error_type(resolved_type),
        message=message,
        manual_review_action=_optional_text(manual_review_action),
        queue_id=int(queue_id) if queue_id is not None else None,
        retryable=(
            classify_retryable(stage, error, message)
            if retryable is None
            else bool(retryable)
        ),
    )


def sanitize_error_message(message: str, max_length: int = 500) -> str:
    """Return a concise single-line error safe for logs and JSON output."""
    rendered = " ".join(str(message).split())
    rendered = _BEARER_TOKEN.sub("Bearer [REDACTED]", rendered)
    rendered = _URL_CREDENTIALS.sub(r"\1[REDACTED]@", rendered)
    rendered = _SECRET_ASSIGNMENT.sub(
        lambda match: f"{match.group(1)}=[REDACTED]", rendered
    )
    rendered = _CONNECTION_VALUE.sub(
        lambda match: f"{match.group(1)}=[REDACTED]", rendered
    )
    if not rendered:
        rendered = "record processing failed without an error message"
    return rendered[:max_length]


def classify_retryable(
    stage: str, error: BaseException | str, message: str | None = None
) -> bool:
    normalized_stage = stage.casefold()
    rendered = (message or str(error)).casefold()
    if normalized_stage in {
        "parsing",
        "normalization",
        "identity resolution",
        "validation",
        "manual-review/blocking validation",
    }:
        return False
    if normalized_stage == "collection":
        if any(
            marker in rendered
            for marker in ("http 401", "http 403", "captcha", "access challenge")
        ):
            return False
        return True
    if normalized_stage == "database ingestion":
        non_retryable_types = {
            "DataError",
            "IntegrityError",
            "LookupError",
            "ProgrammingError",
            "ValidationError",
            "ValueError",
        }
        return not (
            isinstance(error, (LookupError, ValueError))
            or type(error).__name__ in non_retryable_types
        )
    return False


def _safe_error_type(value: str) -> str:
    rendered = _SAFE_ERROR_TYPE.sub("", str(value))[:100]
    return rendered or "RecordError"


def _optional_text(value: object | None) -> str | None:
    if value is None:
        return None
    rendered = str(value).strip()
    return rendered or None
