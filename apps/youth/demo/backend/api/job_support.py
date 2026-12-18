"""취업지원패키지 사업 전체 집계. 신청서 순번, 지원 회차, 선정액을 구분한다."""

from typing import Any

from sqlalchemy import and_, func
from sqlmodel import select

from ..models import Application, Review, STATUS_DECIDED, SUBMITTED_STATUSES, SubsidyItem, get_session
from ..rules.programs import JOB_PACKAGE
from ..rules.roles import DECISION_APPROVE, ROLE_PROVINCE
from ..rules.subsidy import (
    ITEM_ORDER, LIMITS, PERFORMANCE_TARGETS, PROGRAM_BUDGET, SUPPORT_BUDGET,
)


def _final_selection():
    # 읍면동 서류 확인과 시군 1차 선발도 approve를 사용한다.
    return and_(
        Application.status == STATUS_DECIDED,
        Review.officer_decision == DECISION_APPROVE,
        Review.officer_role == ROLE_PROVINCE,
    )


def remaining_cases(quota: int) -> int:
    """신청자에게는 선정 기준 잔여 회차만 반환하고 예산 내역은 제공하지 않는다."""
    with get_session() as session:
        count = session.exec(
            select(func.count(SubsidyItem.id))
            .select_from(Application)
            .join(Review, Review.application_id == Application.id)
            .join(SubsidyItem, SubsidyItem.application_id == Application.id)
            .where(Application.program_code == JOB_PACKAGE, _final_selection())
        ).one()
    return max(0, quota - count)


def job_support_summary(quota: int) -> dict[str, Any]:
    """검색·페이지와 무관한 도 전체 현황. 신청 당시 한도를 적용한 저장액을 합한다."""
    items = {
        key: dict(item_type=str(key), label=LIMITS[key].label, target=PERFORMANCE_TARGETS[key],
                  requested_cases=0, selected_cases=0, selected_amount=0)
        for key in ITEM_ORDER
    }
    final = _final_selection()
    # 신청서에 항목이 없는 경우에도 신청서 수는 유지한다. 행 하나가 한 회차다.
    with get_session() as session:
        rows = session.exec(
            select(Application.id, final, SubsidyItem.item_type,
                   func.count(SubsidyItem.id), func.sum(SubsidyItem.granted_amount))
            .select_from(Application)
            .outerjoin(Review, Review.application_id == Application.id)
            .outerjoin(SubsidyItem, SubsidyItem.application_id == Application.id)
            .where(Application.program_code == JOB_PACKAGE, Application.status.in_(SUBMITTED_STATUSES))
            .group_by(Application.id, final, SubsidyItem.item_type)
        ).all()

    applications = set()
    selected = set()
    for app_id, approved, kind, cases, amount in rows:
        applications.add(app_id)
        if approved:
            selected.add(app_id)
        if not cases:
            continue
        item = items[kind]
        item["requested_cases"] += cases
        if approved:
            item["selected_cases"] += cases
            item["selected_amount"] += amount

    selected_cases = sum(item["selected_cases"] for item in items.values())
    selected_amount = sum(item["selected_amount"] for item in items.values())
    return {
        "applied": len(applications),
        "selected": len(selected),
        "requested_cases": sum(item["requested_cases"] for item in items.values()),
        "selected_cases": selected_cases,
        "remaining": max(0, quota - selected_cases),
        "rate_percent": round(selected_cases / quota * 100, 1) if quota else 0.0,
        "items": list(items.values()),
        "budget": {
            "total": PROGRAM_BUDGET,
            "operations": PROGRAM_BUDGET - SUPPORT_BUDGET,
            "support": SUPPORT_BUDGET,
            "selected_amount": selected_amount,
            "balance": SUPPORT_BUDGET - selected_amount,
        },
    }
