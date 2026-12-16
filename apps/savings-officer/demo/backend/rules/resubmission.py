"""신청 기간 안에 제출한 서류를 다시 올릴 수 있는가 (12-17, 묶음 A4).

제출한 신청의 서류는 원래 고칠 수 없다(api/documents.py ``_require_draft``). 다만 센터 관리자가 **켠** 신청 기간이
진행 중이고, 담당자가 아직 판단하지 않았고, 보완 요청도 없으면 신청자가 마이페이지에서 서류를 다시 올릴 수 있다.
새 서류가 그 칸의 최종 서류가 되고(이전 서류 삭제), 신청 단위 판정을 다시 계산한다(api/review.py ``rejudge_submitted``).

기간을 켜지 않았으면(``enabled`` 거짓) 열지 않는다. 기간이 꺼져 있을 때 접수는 늘 열린 것으로 보지만, 그 상태에서 제출 뒤 서류를
열면 언제까지 고칠 수 있는지 신청자도 담당자도 알 수 없다.

보완(PR #77, rules/supplement.py)과는 겹치지 않는다: 보완 요청이 한 번이라도 있으면(open·expired·submitted) 열지 않는다.
업로드 경로와 마이페이지가 이 함수 하나를 같이 쓴다.
"""
from __future__ import annotations

from typing import Any

from ..models import STATUS_SUBMITTED
from .programs import DOUBLE_SAVINGS
from .supplement import STATE_NONE, supplement_state

CLOSED_MESSAGE = "제출한 신청서의 서류는 변경하거나 삭제할 수 없습니다."


def resubmission_window(program_code: str, status: str, review: Any, intake: dict[str, Any]) -> dict[str, Any]:
    """``{"open": bool, "ends_at": "YYYY-MM-DDTHH:MM" | None}``. 신청자에게 그대로 내도 되는 값만 담는다.

    ``intake``: api/intake.py ``current_intake()``의 결과. ``review``: 그 신청의 Review 행(없으면 None).
    """
    opened = (
        program_code == DOUBLE_SAVINGS
        and status == STATUS_SUBMITTED
        and bool(intake.get("enabled"))
        and intake.get("phase") == "open"
        and review is not None
        and not getattr(review, "officer_decision", None)
        and supplement_state(review) == STATE_NONE
        and getattr(review, "supplement_requested_at", None) is None
    )
    return {"open": opened, "ends_at": intake.get("ends_at") if opened else None}
