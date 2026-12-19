"""취업지원 보완 요청의 상태를 목록, 상세, 마이페이지에서 같은 기준으로 계산한다."""

import math
from datetime import datetime
from typing import Any

from engine_v2.pipeline.privacy import mask_rrn

from ..models import Review
from ..ocr.base import without_storage_paths
from .roles import DECISION_APPROVE, DECISION_REJECT, ROLE_CITY, ROLE_PROVINCE

SUPPLEMENT_REQUEST_ROLES = frozenset({ROLE_CITY, ROLE_PROVINCE})
FINAL_DECISIONS = frozenset({DECISION_APPROVE, DECISION_REJECT})
MAX_TARGETS = 10
MAX_REASON_LENGTH = 300
STATE_OPEN = "open"
MESSAGE_SLOT = "__message__"


def supplement_state(review: Review | None, now: datetime) -> str:
    # 이전 버전이 접수 때 자동으로 만든 기한만으로는 요청이 성립하지 않는다.
    if not (review and review.supplement_requested_at and review.supplement_deadline
            and review.supplement_targets_json):
        return "none"
    if review.supplement_submitted_at:
        return "submitted"
    if review.officer_decision in FINAL_DECISIONS:
        return "none"
    return "expired" if now >= review.supplement_deadline else STATE_OPEN


def supplement_summary(review: Review | None, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    state = supplement_state(review, now)
    deadline = review.supplement_deadline if review and state != "none" else None
    return {
        "supplement_state": state,
        "supplement_deadline": deadline.isoformat(timespec="seconds") if deadline else None,
        "supplement_days_left": math.ceil((deadline - now).total_seconds() / 86400)
        if state == STATE_OPEN else None,
    }


def _record(rows, application_id, officer):
    message, changes, targets = "", [], []
    for row in rows:
        reason = without_storage_paths(mask_rrn(row["reason"]))
        if row["slot_key"] == MESSAGE_SLOT:
            message, changes = reason, row.get("changes", [])
            continue
        target = {"slot_key": row["slot_key"], "label": row["label"], "reason": reason}
        if officer and row.get("file_id"):
            target["file_url"] = f"/api/officer/applications/{application_id}/supplement-files/{row['file_id']}"
        targets.append(target)
    if message:
        if officer:
            targets = [target for target in targets if "file_url" in target]
        return {"message": message, "changes": changes, "targets": targets}
    return {"targets": targets}


def officer_supplement_history(review: Review) -> list[dict[str, Any]]:
    """결정 회수 전에는 아직 이력으로 이동하지 않은 미제출 요청도 종료 건으로 표시한다."""
    entries = list(review.supplement_history_json or [])
    if (review.officer_decision in FINAL_DECISIONS and review.supplement_requested_at
            and review.supplement_targets_json and not review.supplement_submitted_at):
        entries.append(history_entry(review))
    history = []
    for entry in reversed(entries):
        record = _record(entry["targets"], review.application_id, True)
        record.update(requested_at=entry["requested_at"], submitted_at=entry.get("submitted_at"))
        if entry.get("withdrawn_at"):
            record.update(withdrawn_at=entry["withdrawn_at"], withdrawn_role=entry["withdrawn_role"],
                          withdraw_reason=without_storage_paths(mask_rrn(entry["withdraw_reason"])))
        history.append(record)
    return history


def archive_request(review: Review, **event: str) -> dict[str, Any]:
    """현재 요청과 종료 정보를 함께 보존하고, 제출 가능한 요청만 비운다."""
    entry = {**history_entry(review), **event}
    return dict(supplement_history_json=[*(review.supplement_history_json or []), entry],
                supplement_requested_at=None, supplement_targets_json=None, supplement_submitted_at=None,
                supplement_deadline=None, supplement_requested_role=None)


def supplement_view(review: Review | None, policy: dict[str, Any], *, officer: bool = False) -> dict[str, Any] | None:
    now = datetime.now()
    state = supplement_state(review, now)
    if not policy["allowed"] or state == "none":
        return None
    seconds = (review.supplement_deadline - now).total_seconds()
    record = _record(review.supplement_targets_json, review.application_id, officer)
    if officer and review.supplement_history_json:
        record["history"] = officer_supplement_history(review)
    notice = {
        STATE_OPEN: "신청자의 보완 서류 제출을 기다리고 있습니다." if officer else
                    "기한 안에 아래 서류를 모두 올린 뒤 보완 제출을 눌러 주세요. 미제출 시 지원 대상에서 제외될 수 있습니다.",
        "expired": "보완 기한이 지났습니다.",
        "submitted": "제출된 보완 서류를 확인해 주세요." if officer else "보완 서류가 접수되었습니다.",
    }[state]
    if record.get("message"):
        if state == STATE_OPEN:
            notice = ("신청자의 보완 제출을 기다리고 있습니다." if officer else
                      "기한 안에 신청서를 수정하거나 필요한 서류만 다시 올린 뒤 보완 제출을 눌러 주세요.")
        if state == "submitted":
            notice = "제출된 보완 내용을 확인해 주세요." if officer else "보완 내용이 접수되었습니다."
    return {
        "state": state, "days": policy["days"],
        "deadline": review.supplement_deadline.isoformat(timespec="seconds"),
        "days_left": max(0, math.ceil(seconds / 86400)), "hours_left": max(0, int(seconds // 3600)),
        "expired": state == "expired", "notice": notice, **record,
        "requested_at": review.supplement_requested_at.isoformat(timespec="microseconds"),
        "submitted_at": review.supplement_submitted_at.isoformat(timespec="seconds") if review.supplement_submitted_at else None,
    }


def history_entry(review: Review) -> dict[str, Any]:
    return {
        "targets": review.supplement_targets_json,
        "requested_at": review.supplement_requested_at.isoformat(),
        "requested_role": review.supplement_requested_role,
        "deadline": review.supplement_deadline.isoformat() if review.supplement_deadline else None,
        "submitted_at": review.supplement_submitted_at.isoformat() if review.supplement_submitted_at else None,
    }
