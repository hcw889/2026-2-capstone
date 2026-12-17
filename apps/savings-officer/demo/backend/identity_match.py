"""같은 사람의 두배적금 신청 찾기 (묶음 A3, 12-17).

한 사람이 새 탭·다른 기기에서 본인인증할 때 두 번째 신청을 만들지 않고 이미 있는 신청으로 잇는다(api/applications.py
``verify_identity``). 같은 사람의 기준은 본인인증 값 — 성명(공백 제거)·생년월일·휴대폰 번호 11자리 — 이다.

전체 휴대폰 번호는 저장하지 않는다. 세 값을 묶은 SHA-256(``match_key``)만 ``identity_json``에 두고, 신청자·담당자 응답에서는
뺀다(``applicant_identity``). 이 기능 전에 만든 신청(``match_key`` 없음)은 성명·생년월일·가린 번호(``010-****-뒤4자리``)가
모두 같으면 같은 사람으로 본다.

데모 본인인증은 입력값을 그대로 인증 결과로 쓰므로, 남의 성명·생년월일·휴대폰 번호를 아는 사람이 그 사람의 신청을 열 수 있다.
실서비스는 PASS·간편인증의 CI로 찾는다(이 파일의 ``match_key`` 한 곳을 바꾼다). 남는 위험은 PR 본문·handoff에 적는다.
"""
from __future__ import annotations

from hashlib import sha256
from typing import Any

from sqlmodel import select

from .models import STATUS_CANCELLED, STATUS_DRAFT, Application

KEY_VERSION = "savings-identity-v1"


def match_key(name: str, birth_iso: str, phone_digits: str) -> str:
    """성명은 공백을 뺀 값, 생년월일은 YYYY-MM-DD, 휴대폰은 숫자 11자리로 넘긴다."""
    return sha256("\0".join((KEY_VERSION, name, birth_iso, phone_digits)).encode("utf-8")).hexdigest()


def _same_person(identity: dict[str, Any], key: str, name: str, birth_iso: str, masked_phone: str) -> bool:
    stored = identity.get("match_key")
    if stored:
        return stored == key
    return (identity.get("name") == name and identity.get("birth") == birth_iso
            and identity.get("phone") == masked_phone)


def find_existing(session, program_code: str, key: str, *, name: str, birth_iso: str, masked_phone: str,
                  exclude_id: int | None) -> Application | None:
    """같은 사람의 다른 신청. 제출(심사·결정 포함)한 신청을 먼저, 없으면 가장 최근에 고친 작성 중 신청.

    신청자가 취소한 신청(cancelled)은 잇지 않는다. 취소한 사람이 다시 본인인증하면 새 신청에서 처음부터 쓴다.
    """
    rows = session.exec(select(Application).where(Application.program_code == program_code)).all()
    matches = [row for row in rows if row.id != exclude_id and row.identity_json and row.status != STATUS_CANCELLED
               and _same_person(row.identity_json, key, name, birth_iso, masked_phone)]
    if not matches:
        return None
    submitted = [row for row in matches if row.status != STATUS_DRAFT]
    if submitted:
        return max(submitted, key=lambda row: (row.submitted_at or row.created_at, row.id or 0))
    return max(matches, key=lambda row: (row.updated_at or row.created_at, row.id or 0))
