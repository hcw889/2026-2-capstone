"""담당자 판독값 수정(12-17, 도청 회의 요청).

OCR이 원본과 다르게 읽은 값(예: 성명 한 글자, 주소의 아파트 동)을 담당자가 고쳐 남긴다.

- 원래 판독값(`Document.ocr_json`)과 서류 판정·심사표 점수는 바꾸지 않는다. 판정을 다시 계산하지 않으며,
  최종 판단은 지금처럼 담당자가 한다.
- 고친 값은 `Review.field_corrections_json`에 덧붙이기만 한다. 같은 서류의 같은 칸은 마지막 기록이 화면 값이고,
  `value`가 None인 기록은 '판독값으로 되돌림'이다. 앞 기록은 감사용으로 남는다.
- 글자 한 줄 값만 고친다. 표·목록처럼 구조가 있는 값(주소 이력, 납부 내역 등)은 원본에서 확인한다.
- 저장할 때 주민등록번호 모양은 가린다(`mask_data`, 응답과 같은 규칙). 새 원문 번호를 DB에 늘리지 않는다.
- 저장은 Review CAS(`review_revision.update_review`)를 거친다: 버전 없이 보내면 428, 다른 변경과 겹치면 409.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from engine_v2.pipeline.privacy import mask_data

#: 한 칸에 넣을 수 있는 글자 수.
MAX_VALUE_LENGTH = 200
#: 한 신청에 쌓을 수 있는 수정 기록 수(되돌림 포함).
MAX_ENTRIES = 500


def is_editable(raw: Any) -> bool:
    """글자 한 줄로 고칠 수 있는 판독값인가.

    못 읽은 값(None·빈 글자)과 글자·숫자 값은 고칠 수 있다. 참/거짓 표시와 JSON 표·목록은 고치지 않는다.
    화면(`field-format.ts`의 `editableField`)도 같은 기준으로 '수정' 단추를 보인다.
    """
    if raw is None:
        return True
    if isinstance(raw, bool):
        return False
    if isinstance(raw, (int, float)):
        return True
    if not isinstance(raw, str):
        return False
    text = raw.strip()
    if text in ("true", "false"):
        return False
    if text[:1] in ("[", "{"):
        try:
            json.loads(text)
        except ValueError:
            return True
        return False
    return True


def normalize_value(value: str | None) -> str | None:
    """앞뒤 공백·줄바꿈을 지우고 연속 공백을 한 칸으로. None은 되돌림이라 그대로 둔다."""
    if value is None:
        return None
    return mask_data(" ".join(value.split()))


def shown_original(raw: Any) -> str | None:
    """기록에 남길 '고치기 전 판독값'. 화면에 보이던 값과 같게 가려서 남긴다."""
    if raw is None or raw == "":
        return None
    return mask_data(str(raw))


def effective(entries: list[Any] | None) -> dict[int, dict[str, dict[str, Any]]]:
    """서류 ID → 칸 → 지금 화면에 보일 고친 값. 되돌린 칸과 깨진 기록은 빠진다."""
    out: dict[int, dict[str, dict[str, Any]]] = {}
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        document_id, field = entry.get("document_id"), entry.get("field")
        if not isinstance(document_id, int) or isinstance(document_id, bool) or not isinstance(field, str):
            continue
        fields = out.setdefault(document_id, {})
        value = entry.get("value")
        if value is None:
            fields.pop(field, None)
            continue
        fields[field] = {
            "value": mask_data(str(value)),
            "original": mask_data(entry["original"]) if isinstance(entry.get("original"), str) else None,
            "role": entry.get("role") if isinstance(entry.get("role"), str) else None,
            "at": entry.get("at") if isinstance(entry.get("at"), str) else None,
        }
    return {document_id: fields for document_id, fields in out.items() if fields}


def current_value(entries: list[Any] | None, document_id: int, field: str) -> str | None:
    """그 칸의 지금 고친 값. 고친 적이 없거나 되돌렸으면 None."""
    return effective(entries).get(document_id, {}).get(field, {}).get("value")


def new_entry(document_id: int, field: str, value: str | None, original: Any, role: str, now: datetime) -> dict[str, Any]:
    return {
        "document_id": document_id,
        "field": field,
        "value": value,
        "original": shown_original(original),
        "role": role,
        "at": now.isoformat(timespec="seconds"),
    }
