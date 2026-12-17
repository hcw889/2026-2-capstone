"""두배적금 담당자 보완 요청의 상태 규칙 (묶음 B1, 2026-12-15).

담당자 쪽(`api/officer.py`)과 신청자 쪽(묶음 A)이 같은 규칙으로 읽도록 한 곳에 둔다.
계약은 `.trellis/tasks/12-15-officer-bundle-b/보완_계약.md`에 있다.

- 상태는 저장하지 않고 Review 칸에서 계산한다.
  - none: 요청 시각이 없다.
  - open: 요청했고, 보완을 제출하지 않았고, 기한 전이다.
  - expired: 요청했고, 제출하지 않았고, 기한이 지났다.
  - submitted: 신청자가 보완을 제출했다.
- 기한은 기존 `Review.supplement_deadline`을 쓴다. 취업패키지는 지금처럼 제출 때 자동으로 붙는다(trigger=submission).
  두배적금은 담당자가 요청할 때만 붙는다(trigger=officer).
- 요청할 수 있는 역할은 화면 범위일 뿐 계정별 권한이 아니다(handoff/05 §1). 기본은 도청 주무관 요청대로 시군만이다.
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from .roles import DECISION_APPROVE, DECISION_REJECT, ROLE_CITY

STATE_NONE = "none"
STATE_OPEN = "open"
STATE_EXPIRED = "expired"
STATE_SUBMITTED = "submitted"

TRIGGER_SUBMISSION = "submission"
TRIGGER_OFFICER = "officer"

#: 보완 요청 버튼을 보이는 역할. 도청 결정(요청 주체: 읍·면·동/시군) 전 기본값이다.
SUPPLEMENT_REQUEST_ROLES = frozenset({ROLE_CITY})
#: 한 번에 요청할 수 있는 서류 칸 수와 사유 길이.
MAX_TARGETS = 10
MAX_REASON_LENGTH = 300


def message_request(rows: Any) -> dict[str, Any] | None:
    """메시지 요청은 파일 슬롯이 없는 단일 항목이다. 이전 서류 지정 요청과 섞지 않는다."""
    if isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict):
        row = rows[0]
        if not row.get("slot_key") and isinstance(row.get("message"), str) and row["message"].strip():
            return row
    return None


def supplement_state(review: Any, now: datetime | None = None) -> str:
    """Review의 보완 칸 → none·open·expired·submitted. Review가 없으면 none이다."""
    if review is None or getattr(review, "supplement_requested_at", None) is None:
        return STATE_NONE
    if not review.supplement_deadline or not (stored_targets(review) or message_request(getattr(review, "supplement_targets_json", None))):
        return STATE_NONE
    if getattr(review, "supplement_submitted_at", None) is not None:
        return STATE_SUBMITTED
    if getattr(review, "officer_decision", None) in (DECISION_APPROVE, DECISION_REJECT):
        return STATE_NONE
    deadline = review.supplement_deadline
    if deadline is not None and (now or datetime.now()) >= deadline:
        return STATE_EXPIRED
    return STATE_OPEN


def countdown(deadline: datetime, now: datetime | None = None) -> dict[str, Any]:
    seconds = (deadline - (now or datetime.now())).total_seconds()
    return {
        "deadline": deadline.isoformat(timespec="seconds"),
        "days_left": max(0, math.ceil(seconds / 86400)),
        "hours_left": max(0, int(seconds // 3600)),
        "expired": seconds <= 0,
    }


def stored_targets(review: Any) -> list[dict[str, Any]]:
    """저장된 대상 서류 `[{slot_key, label, reason, document_id}]`. 잘못된 행은 건너뛴다."""
    rows = getattr(review, "supplement_targets_json", None) or []
    targets = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("slot_key"):
            targets.append({
                "slot_key": str(row["slot_key"]),
                "label": str(row.get("label") or row["slot_key"]),
                "reason": str(row.get("reason") or ""),
                "document_id": row.get("document_id") if isinstance(row.get("document_id"), int) else None,
            })
    return targets


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def applicant_supplement_view(review: Any, policy: dict[str, Any]) -> dict[str, Any] | None:
    """신청자에게는 담당자가 요청한 서류명과 공개 사유만 보인다."""
    now = datetime.now()
    state = supplement_state(review, now)
    if state == STATE_NONE or not policy["allowed"]:
        return None
    message = message_request(review.supplement_targets_json)
    targets = [{key: target[key] for key in ("slot_key", "label", "reason")}
               for target in stored_targets(review)]
    return {
        **countdown(review.supplement_deadline, now),
        "state": state, "expired": state == STATE_EXPIRED,
        "days": policy["days"], "days_note": policy.get("days_note"),
        "requested_at": review.supplement_requested_at.isoformat(timespec="microseconds"),
        "submitted_at": _iso(review.supplement_submitted_at),
        "targets": targets,
        **({"message": message["message"]} if message else {}),
        "notice": {
            STATE_OPEN: "신청서를 수정하거나 필요한 서류만 교체한 뒤 보완 제출을 눌러 주세요.",
            STATE_EXPIRED: "보완 기한이 지나 수정할 수 없습니다.",
            STATE_SUBMITTED: "보완 내용이 접수되었습니다.",
        }[state] if message else {
            STATE_OPEN: "기한 안에 아래 서류를 모두 올린 뒤 보완 제출을 눌러 주세요. 최초 제출 서류는 그대로 보관됩니다.",
            STATE_EXPIRED: "보완 기한이 지나 서류를 제출할 수 없습니다.",
            STATE_SUBMITTED: "보완 서류가 접수되었습니다.",
        }[state],
    }


def _officer_changes(row: dict[str, Any]) -> dict[str, Any]:
    # 이전 심사 원문·파일 경로 등 보관용 자료는 내보내지 않는다.
    return {key: row[key] for key in ("message", "changes", "previous", "rejudged") if key in row}


def officer_supplement_view(review: Any, policy: dict[str, Any], now: datetime | None = None) -> dict[str, Any] | None:
    """담당자 상세의 `supplement` (trigger=officer). 요청이 없으면 None이다."""
    state = supplement_state(review, now)
    if state == STATE_NONE:
        return None
    deadline = review.supplement_deadline
    timing = countdown(deadline, now) if deadline else {"deadline": None, "days_left": 0, "hours_left": 0, "expired": False}
    targets = stored_targets(review)
    message = message_request(review.supplement_targets_json)
    history = []
    for entry in getattr(review, "supplement_history_json", None) or []:
        if isinstance(entry, dict) and (old := message_request(entry.get("targets"))):
            history.append({**_officer_changes(old), "requested_at": entry.get("requested_at"),
                            "submitted_at": entry.get("submitted_at")})
    if state == STATE_SUBMITTED:
        files = {row["slot_key"]: row["file_id"] for row in review.supplement_targets_json
                 if isinstance(row, dict) and row.get("slot_key") and row.get("file_id")}
        for target in targets:
            file_id = files.get(target["slot_key"])
            if file_id:
                target["file_url"] = f"/api/officer/applications/{review.application_id}/supplement-files/{file_id}"
    days = policy.get("days")
    notice = {
        STATE_OPEN: f"보완 요청 중입니다. {days}일 안에 보완하지 않으면 서류 미비로 선발에서 제외됩니다.",
        STATE_EXPIRED: "보완 기한이 지났습니다. 서류 미비로 선발에서 제외할 수 있습니다.",
        STATE_SUBMITTED: "신청자가 보완 서류를 제출했습니다. 대상 서류의 원본을 다시 확인해 주세요.",
    }[state]
    return {
        "days": days,
        **timing,
        **(_officer_changes(message) if message else {}),
        **({"history": history} if history else {}),
        "notice": "보완 내용에 따라 다시 심사했습니다. 변경 내역을 확인해 주세요."
                  if message and state == STATE_SUBMITTED else notice,
        "state": state,
        "targets": targets,
        "requested_at": _iso(review.supplement_requested_at),
        "requested_role": review.supplement_requested_role,
        "submitted_at": _iso(getattr(review, "supplement_submitted_at", None)),
        "days_note": policy.get("days_note"),
    }


def history_entry(review: Any) -> dict[str, Any]:
    """다시 요청할 때 앞 요청을 통째로 옮겨 둔다(감사용)."""
    return {
        "targets": review.supplement_targets_json,
        "requested_at": _iso(review.supplement_requested_at),
        "requested_role": review.supplement_requested_role,
        "deadline": _iso(review.supplement_deadline),
        "submitted_at": _iso(getattr(review, "supplement_submitted_at", None)),
    }
