"""건강보험 자격확인서 가구원 증거를 읽고 신청서끼리 대조한다."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from .doc_types import DocType
from .ocr_trust import unverified_document


def _normalized_name(value: Any) -> str:
    return re.sub(r"\s+", "", value) if isinstance(value, str) else ""


def _normalized_birth(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 8:
        return ""
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8])).isoformat()
    except ValueError:
        return ""


def parse_household_members(value: Any) -> list[dict[str, str]] | None:
    """가구원목록을 정규화한다. 하나라도 식별 정보가 불완전하면 None."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, list) or not value:
        return None

    members: dict[tuple[str, str], dict[str, str]] = {}
    for item in value:
        if not isinstance(item, dict):
            return None
        name = _normalized_name(item.get("성명"))
        birth = _normalized_birth(item.get("생년월일"))
        if not name or not birth:
            return None
        members[(name, birth)] = {"성명": name, "생년월일": birth}
    return list(members.values())


def missing_household_source(documents: list[dict[str, Any]]) -> bool:
    """과거 PDF에 출처가 없으면 판독한 이름과 생년월일로 신청을 연결할 수 없다."""
    return any(
        row.get("doc_type") == str(DocType.NHIS_QUALIFICATION)
        and "PROVENANCE_MISSING" in str(row.get("fallback_reason") or "")
        for row in documents
    )


def household_source_warning() -> dict[str, Any]:
    return {
        "stage": "stage2_eligibility", "code": "HOUSEHOLD_SOURCE_UNVERIFIED",
        "severity": "NEEDS_REVIEW", "unverified_ocr_source": True,
        "doc_type": str(DocType.NHIS_QUALIFICATION),
        "message": "건강보험 자격확인서의 판독 출처가 없어 가구원 중복 여부를 자동 대조할 수 없습니다. 원본을 확인해 주세요.",
    }


def qualification_members(documents: list[dict[str, Any]]) -> list[dict[str, str]] | None:
    """건강보험 자격확인서의 가구원 목록만 반환한다."""
    qualification = next(
        (row for row in documents if row.get("doc_type") == str(DocType.NHIS_QUALIFICATION)),
        None,
    )
    if qualification is None or unverified_document(qualification):
        return None
    fields = qualification.get("fields") or {}
    return parse_household_members(fields.get("가구원목록"))


def overlap_members(
    left: list[dict[str, str]] | None,
    right: list[dict[str, str]] | None,
) -> list[dict[str, str]]:
    """주소는 보지 않고 이름·생년월일이 모두 같은 가구원만 찾는다."""
    if not left or not right:
        return []
    right_keys = {(row["성명"], row["생년월일"]) for row in right}
    return [row for row in left if (row["성명"], row["생년월일"]) in right_keys]
