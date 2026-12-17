"""Keep explicitly unverified OCR out of downstream factual assertions.

Missing confidence retains the established contract of legacy minimal facts.
Runtime projections always supply confidence; invalid supplied values are unverified.
This predicate does not change extraction, stored verdicts, or independent failures.
"""
import math
import re
from typing import Any

from engine import config as engine_config

_MISSING = object()
_VISIBILITY_REASON = re.compile(r"(?:^|[\s/])(?:TEXT_NOT_SHOWN|TEXT_SHOWN_UNCHECKED)(?::|$)")


def unverified_ocr(confidence: Any = _MISSING, fallback_reason: Any = "") -> bool:
    from engine_v2.pipeline.text_layer_trust import unverified_text_reason
    if _VISIBILITY_REASON.search(str(fallback_reason or "")) or unverified_text_reason(fallback_reason):
        return True
    if confidence is _MISSING:
        return False
    try:
        return (isinstance(confidence, bool) or not math.isfinite(float(confidence)) or
                not engine_config.OCR_CONFIDENCE_THRESHOLD <= float(confidence) <= 1)
    except (TypeError, ValueError, OverflowError):
        return True


def unverified_document(document, *, confidence_key="confidence", reason_key="fallback_reason") -> bool:
    from engine_v2.pipeline.text_layer_trust import source_reason
    # Runtime facts/officer views retain provenance even for historical mixed
    # reads. Minimal legacy fact dictionaries keep their caller-trusted contract.
    reason = document.get(reason_key)
    if "file_format" in document:
        reason = source_reason(document.get("doc_type") or document.get("detected_doc_type"),
            document.get("ocr_tier"), document.get("ocr_engine"), reason, document.get("file_format"))
    return unverified_ocr(document.get(confidence_key, _MISSING), reason)


def project_score_uncertainty(score, documents):
    """Qualify historical score sources at response time, never rewrite the snapshot.

    Age comes from the application birth and has its own identity policy. Only
    document-derived residence/work/income items can carry the affected source.
    """
    unverified = [doc for doc in documents if doc.get("slot_key") != "unassigned"
                  if unverified_document(doc, confidence_key="ocr_confidence", reason_key="ocr_fallback_reason")]
    ids = {doc.get("document_id") for doc in unverified if doc.get("document_id") is not None}
    slots = {doc.get("slot_key") for doc in unverified if doc.get("slot_key")}
    qualification_unverified = any(
        doc.get("slot_key") == "nhis_qualification" or
        "건강보험자격확인서" in {doc.get("detected_doc_type"), doc.get("expected_doc_type")}
        for doc in unverified
    )
    projected = dict(score)
    items = []
    for item in score.get("items", []):
        uncertain_source = (item.get("key") in {"residence", "work", "income"} and
                            (item.get("source_document_id") in ids or item.get("source_slot_key") in slots))
        # Income's primary stored source is the payment, but its household-size
        # denominator comes from qualification; both are required dependencies.
        uncertain_source |= item.get("key") == "income" and qualification_unverified
        if uncertain_source and not item.get("unverified_ocr_source"):
            prefix = ("원본 확인 전 채점 보류" if item.get("incomplete") else
                      "미확인 보조값 기반 심사 기록 — 원본 재확인 필요")
            item = {**item, "unverified_ocr_source": True,
                    "basis": prefix + " · " + str(item.get("basis") or "")}
        items.append(item)
    if "items" in score:
        projected["items"] = items
    income_source_unverified = any(d.get("slot_key") in {"nhis_payment", "nhis_qualification"} or
        bool({d.get("detected_doc_type"), d.get("expected_doc_type")} &
             {"건강보험료납부확인서", "건강보험자격확인서"}) for d in unverified)
    has_income_metadata = any(key in score for key in ("income_status", "income_percent", "income_over_limit"))
    if (any(item.get("key") == "income" and item.get("unverified_ocr_source") for item in items)
            or has_income_metadata and income_source_unverified):
        projected.setdefault("stored_income", {key: score[key] for key in
            ("income_status", "income_percent", "income_over_limit") if key in score})
        projected.update(income_status="UNDETERMINED", income_percent=None,
                         income_over_limit=None, income_unverified=True, incomplete=True)
    return projected


def project_eligibility_uncertainty(rows, documents):
    """Current evidence qualification only; retain historical conclusions explicitly."""
    from .doc_types import DocType
    unverified = [d for d in documents if d.get("slot_key") != "unassigned" and unverified_document(
        d, confidence_key="ocr_confidence", reason_key="ocr_fallback_reason")]
    work_types = {str(DocType.INSURANCE_4), str(DocType.DAILY_WORK_RECORD),
                  str(DocType.BIZ_REG_PROOF), str(DocType.NHIS_ACQUISITION_LOSS)}
    income_types = {str(DocType.NHIS_PAYMENT), str(DocType.NHIS_QUALIFICATION)}
    result = []
    for row in rows:
        types = work_types if row.get("key") == "work" else income_types if row.get("key") == "income" else set()
        sources = set(row.get("source_document_ids") or [])
        affected = any((d.get("detected_doc_type") or d.get("expected_doc_type")) in types
                       and (not sources or d.get("document_id") in sources) for d in unverified)
        if affected:
            label = "근로" if row["key"] == "work" else "소득"
            row = {**row, "stored_ok": row.get("stored_ok", row.get("ok")),
                   "stored_basis": row.get("stored_basis", row.get("basis")),
                   "ok": None, "unverified_ocr_source": True,
                   "basis": f"{label} 심사 근거가 미확인입니다. 원본 대조 후 담당자 확인이 필요합니다."}
        result.append(row)
    return result


def project_historical_reasons(reasons, eligibility, documents=()):
    """Stored derived findings remain history, not current confirmed conclusions."""
    uncertain = {row.get("key") for row in eligibility if row.get("unverified_ocr_source")}
    income_codes = {"INCOME_OVER_THRESHOLD", "INCOME_UNDETERMINED", "INCOME_SCORE_UNAVAILABLE",
                    "HEALTH_INSURANCE_HOUSEHOLD_SIZE_UNCONFIRMED"}
    qualifiers = [d for d in documents if d.get("slot_key") != "unassigned" and (
                  d.get("slot_key") == "nhis_qualification" or
                  "건강보험자격확인서" in {d.get("detected_doc_type"), d.get("expected_doc_type")})]
    household_unverified = not qualifiers or any(unverified_document(d,
        confidence_key="ocr_confidence", reason_key="ocr_fallback_reason") for d in qualifiers)
    # The form comparison depends on the qualification alone. A hold on
    # payment blocks income scoring, not an independent count discrepancy.
    count_unverified = household_unverified or any(
        d.get("status") not in (None, "PASS") for d in qualifiers)
    household_codes = {"HEALTH_INSURANCE_HOUSEHOLD_OVERLAP", "HEALTH_INSURANCE_HOUSEHOLD_RECHECK"}
    result = []
    for reason in reasons:
        code = str(reason.get("code") or "")
        key = ("household" if household_unverified and code in household_codes else
               "income" if count_unverified and code == "APPLICATION_HOUSEHOLD_SIZE_DIFFERS" else
               "work" if "work" in uncertain and code.startswith("WORK_") else
               "income" if "income" in uncertain and code in income_codes else None)
        if key:
            label = {"work": "근로", "income": "소득", "household": "가구 연관"}[key]
            pending = code in {"INCOME_UNDETERMINED", "INCOME_SCORE_UNAVAILABLE",
                               "HEALTH_INSURANCE_HOUSEHOLD_SIZE_UNCONFIRMED", "WORK_CONTINUITY_UNDETERMINED"}
            message = (f"{label} 심사에 필요한 판독값이 미확인입니다. 원본을 대조해 주세요." if pending else
                       f"저장된 {label} 심사 이력의 판독 근거가 미확인입니다. 원본을 재확인하세요.")
            reason = {**reason, "origin": reason.get("origin") or dict(reason),
                      "code": f"HISTORICAL_{key.upper()}_SOURCE_REVIEW", "severity": "NEEDS_REVIEW",
                      "title": f"{label} 근거 확인 필요" if pending else f"저장 이력 · {label} 근거 재확인 필요",
                      "message": message,
                      "explanation": message, "unverified_ocr_source": True}
        result.append(reason)
    return result
