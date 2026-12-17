"""3단계 제출 준비 · 최종 제출 · 마이페이지 (P3).

여기서 세 가지가 이어진다.

  1. `GET  /final-check` — 필수 입력·업로드·재업로드 항목을 모은다. 두배적금의 제출 후 보완은 기준에서 허용하고 담당자가 요청한 경우에만 가능하다.
  2. `POST /submit`       — 엔진 전체 파이프라인 + 심사표 100점 채점 → `review` 저장.
  3. `GET  /status`       — 마이페이지. **점수는 절대 싣지 않는다** (R5.3).

점수가 신청자에게 새어나가지 않게 하는 것이 이 파일의 유일한 금칙이다. 공고문
원문이 "평가결과는 공개하지 않음"이다. `/submit`과 `/status` 응답에는 점수·구간·
채점 근거가 들어가지 않는다 — 전부 `review` 테이블에만 남아 담당자 화면으로 간다.
"""

import math

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlmodel import select
from engine_v2.pipeline.privacy import mask_data

from .. import officer_scores
from ..models import transactional_write
from .intake import current_intake, require_open, unavailable_message
from ..application_writes import serialized_application_write
from ..engine_adapter import (
    electronic_consent_row,
    inject_file_refs,
    run_pipeline,
    to_engine_applicant,
    to_engine_documents,
)
from ..forms import values as form_values
from ..forms.email import is_valid_email, normalize_email
from ..models import (
    CANCELLABLE_STATUSES,
    STATUS_CANCELLED,
    STATUS_DECIDED,
    STATUS_DRAFT,
    STATUS_REVIEWING,
    STATUS_SUBMITTED,
    SUBMITTED_STATUSES,
    UNASSIGNED_SLOT,
    Application,
    Document,
    Review,
    get_session,
)
from ..rules.facts import build_facts, eligibility_region, parse_ymd
from ..rules.age_eligibility import assess_age
from ..rules.work_continuity import assess_work
from ..rules.household import household_source_warning, missing_household_source, overlap_members, qualification_members
from ..rules.doc_types import DocType
from ..rules.supplement import TRIGGER_OFFICER, applicant_supplement_view
from ..rules.resubmission import resubmission_window
from ..review_revision import update_review
from ..rules.criteria import for_application, read_criteria, supplement_for_application
from ..rules.programs import DOUBLE_SAVINGS, JOB_PACKAGE, ProgramConfig, get_program
from ..rules.self_check import item_numbers
from ..forms import coords as form_coords
from ..rules.required_docs import DocRequirement, WorkCategory, upload_slots
from ..rules.scoring import ScoreSheet, score_application, work_band_index
from ..rules.subsidy import get_limit
from .common import (
    applicant_findings,
    checklist_for,
    document_dict,
    document_fact,
    list_consents,
    list_documents,
    load_application,
    subsidy_estimate,
    subsidy_rows,
)

router = APIRouter(prefix="/api/applications", tags=["review"])

#: 마이페이지 진행 표시 5단계 (계획서 3.1절 [7]). 두배적금의 선발절차다.
PROGRESS_STEPS = ["접수", "서류검토", "자격심사", "선정심사", "결과발표"]

#: 사업별 진행 단계. 취업패키지는 사업계획서 「3. 추진체계」를 그대로 따른다
#: (접수 → 서류검토 → 지원대상자 및 보완 안내(1차) → 보완서류 검토 → 지원금 지급).
PROGRESS_STEPS_BY_PROGRAM: dict[str, list[str]] = {
    DOUBLE_SAVINGS: PROGRESS_STEPS,
    JOB_PACKAGE: ["접수", "서류검토", "지원대상자·보완 안내", "보완서류 검토", "지원금 지급"],
}

NEXT_STEPS_DEFAULT = [
    "읍·면·동에서 구비서류 완비 여부를 확인합니다.",
    "자격요건(소득·거주·근로·연령)과 제외대상을 확인합니다.",
    "시군이 심사표를 취합해 도에 제출하고, 도·청년허브센터가 최종 선정합니다.",
]

#: 제출 직후 안내하는 다음 절차. 사업의 추진체계가 그대로 들어간다.
NEXT_STEPS: dict[str, list[str]] = {
    DOUBLE_SAVINGS: NEXT_STEPS_DEFAULT,
    JOB_PACKAGE: [
        "전북청년허브센터가 항목별 제출서류를 검토합니다.",
        "선착순에 따라 지원대상자를 안내하고, 서류가 미비하면 7일 내 보완을 안내합니다.",
        "미보완 시 지원대상에서 제외되고 후순위자가 선정됩니다.",
        "보완서류 검토 후 최종 지원대상자를 안내하고, 월별 취합해 10일 내 본인 명의 계좌로 지급합니다.",
    ],
}

#: 동의 종류 → 서식 표기. 어느 동의를 받아야 하는지는 사업이 정한다
#: (`ProgramConfig.consent_types`) — 취업패키지에는 서식5가 없다.
CONSENT_LABELS = {
    "privacy": "서식3 개인정보 수집·이용 동의",
    "unique_id": "서식3 고유식별정보 수집·이용 동의",
    "third_party": "서식4 개인(신용)정보 제3자 제공 동의",
    "admin_info": "서식5 행정정보 공동이용 사전동의",
}

#: 년·월·일 3분할로 받는 입력값. 요약에서 ISO 날짜로 합쳐 보여준다.
DATE_FIELDS = {"birth", "transferIn", "employedAt"}


def _has_value(value: Any) -> bool:
    if isinstance(value, dict):
        return bool(value) and all(str(value.get(k) or "").strip() for k in ("y", "m", "d"))
    if isinstance(value, list):
        return False
    return bool(str(value or "").strip())


def document_blockers(
    checklist: Sequence[DocRequirement], documents: Sequence[Document],
) -> list[dict[str, Any]]:
    """Project missing/failed upload blockers without application lookups."""
    items: list[dict[str, Any]] = []
    by_slot = {d.slot_key: d for d in documents}

    for req in upload_slots(checklist):
        doc = by_slot.get(req.slot_key)
        if doc is None:
            if req.required:
                items.append(
                    {
                        "kind": "document",
                        "target": req.slot_key,
                        "label": req.label,
                        "message": f"'{req.label}'을(를) 아직 올리지 않았습니다.",
                        "goto": "upload",
                    }
                )
            continue
        findings = applicant_findings(doc.findings_json)
        if findings:
            reasons = list(dict.fromkeys(
                finding["message"] for finding in findings
                if finding.get("severity", "FAIL") == "FAIL"
                and isinstance(finding.get("message"), str) and finding["message"].strip()
            ))
            reason = "\n".join(reasons) or "서류를 다시 올려 주세요."
            items.append(
                {
                    "kind": "document",
                    "target": req.slot_key,
                    "label": req.label,
                    "message": reason,
                    "goto": "upload",
                }
            )

    return items


def _blockers(app: Application) -> list[dict[str, Any]]:
    """제출을 막는 항목들. 각 항목에 '어디로 가면 고칠 수 있는지'를 같이 넣는다.

    사유만 나열하면 신청자는 화면을 처음부터 다시 훑는다. `goto`가 그걸 없앤다.
    """
    items: list[dict[str, Any]] = []
    program = get_program(app.program_code)
    form1 = app.form1_json or {}
    email = form1.get("email")
    normalized_email = normalize_email(email) if isinstance(email, str) else ""
    invalid_email = _has_value(email) and not (isinstance(email, str) and is_valid_email(normalized_email))

    required_fields = list(program.required_form_fields)
    if program.code == DOUBLE_SAVINGS:
        birth = parse_ymd((app.identity_json or {}).get("birth"))
        for key, label in (("transferIn", "전북 연속 거주 시작일"), ("employedAt", "취업일")):
            day = parse_ymd(form1.get(key))
            if birth and day and day < birth:
                items.append({"kind": "form", "target": key, "label": label, "goto": "form1",
                              "message": f"{label}은 생년월일보다 빠를 수 없습니다."})
        required_fields.extend([
            ("email", "이메일"), ("savingPurpose", "저축목적"), ("priorJoined", "이전 참여 여부"),
            ("gender", "성별"), ("householdType", "가구 특성"), ("workType", "근로유형"),
            ("workplaceRegion", "근무지역"), ("accountHolder", "예금주"),
        ])
        spec = form_coords.load("서식1")
        for rule in (spec.requirements if spec else []) or []:
            fields = rule.get("fields", [])
            if rule.get("kind") == "all_or_none" and any(_has_value(form1.get(k)) for k in fields):
                required_fields.extend((key, key) for key in fields)
            elif rule.get("kind") == "when_choice" and form1.get(rule.get("field")) == rule.get("equals"):
                required_fields.extend((key, key) for key in rule.get("required", []))

    for key, label in dict(required_fields).items():
        value = form1.get(key)
        if key == "email" and invalid_email:
            items.append({
                "kind": "form",
                "target": key,
                "label": label,
                "message": "이메일 형식을 확인해 주세요.",
                "goto": "form1",
            })
        elif not _has_value(value) or (key not in DATE_FIELDS and isinstance(value, dict)):
            # 서식 안에서 첨부하는 서류(통장 사본 등)는 '입력'이 아니라 '첨부'다.
            verb = "첨부" if key.endswith("FileName") else "입력"
            items.append(
                {
                    "kind": "form",
                    "target": key,
                    "label": label,
                    "message": f"{label}을(를) {verb}해 주세요.",
                    "goto": "form1",
                }
            )

    if invalid_email and not any(key == "email" for key, _ in required_fields):
        items.append({
            "kind": "form",
            "target": "email",
            "label": "이메일",
            "message": "이메일 형식을 확인해 주세요.",
            "goto": "form1",
        })

    if program.code == DOUBLE_SAVINGS:
        from .forms import _valid_phone
        if _has_value(form1.get("mobile")) and not _valid_phone(form1.get("mobile")):
            items.append({"kind": "form", "target": "mobile", "label": "휴대전화",
                          "message": "010으로 시작하는 휴대전화 번호를 확인해 주세요.", "goto": "form1"})
        answers = app.self_check_json or {}
        if any(answers.get(str(index), answers.get(index)) not in ("예", "아니오")
               for index in item_numbers(program.code)):
            items.append({"kind": "form", "target": "self_check", "label": "자가진단",
                          "message": "자가진단의 모든 문항에 답해 주세요.", "goto": "form1"})
        spec = form_coords.load("서식1")
        emergency_fields = next((rule.get("fields", []) for rule in (spec.requirements if spec else []) or []
                                 if rule.get("kind") == "all_or_none" and "ecContact" in rule.get("fields", [])), [])
        if emergency_fields and _has_value(form1.get("ecContact")):
            if not _valid_phone(form1.get("ecContact")):
                items.append({"kind": "form", "target": "ecContact", "label": "비상연락처",
                              "message": "비상연락처 형식을 확인해 주세요.", "goto": "form1"})

    # 지원 항목을 고르는 사업은 항목 선택이 곧 신청 내용이다. 하나도 고르지
    # 않았으면 제출할 것이 없다.
    if program.has_subsidy_items:
        rows = subsidy_rows(app.id or 0)
        if not rows:
            items.append(
                {
                    "kind": "subsidy",
                    "target": "subsidy_items",
                    "label": "지원 항목",
                    "message": "지원받을 항목을 최소 1개 이상 선택해 주세요.",
                    "goto": "subsidy",
                }
            )
        for row in rows:
            criteria = read_criteria(for_application(app))
            limit = get_limit(row.item_type, criteria["subsidy_catalog"])
            if limit.actual_cost and not row.receipt_amount:
                items.append(
                    {
                        "kind": "subsidy",
                        "target": row.item_type,
                        "label": f"{limit.label} {row.count_index}회차",
                        "message": (
                            f"{limit.label} {row.count_index}회차의 결제영수증 금액을 "
                            "입력해야 지급액이 확정됩니다."
                        ),
                        "goto": "subsidy",
                    }
                )

    agreed = {c.consent_type for c in list_consents(app.id or 0) if c.agreed}
    paper_admin_consent = bool(((app.doc_context_json or {}).get("paper_forms") or {}).get("서식5"))
    for consent_type in program.consent_types:
        if consent_type == "admin_info" and paper_admin_consent:
            continue
        label = CONSENT_LABELS.get(consent_type, consent_type)
        if consent_type not in agreed:
            items.append(
                {
                    "kind": "consent",
                    "target": consent_type,
                    "label": label,
                    "message": f"{label}에 동의해야 제출할 수 있습니다.",
                    "goto": "consent",
                }
            )

    if program.code == DOUBLE_SAVINGS and not paper_admin_consent:
        from .forms import _form_is_complete
        if not _form_is_complete(app, "서식5"):
            items.append({"kind": "consent", "target": "signature", "label": "서식5 서명",
                          "message": "서식5에 서명해 주세요.", "goto": "consent"})

    checklist = checklist_for(app)
    documents = list_documents(app.id or 0)
    items.extend(document_blockers(checklist, documents))

    # 근로확인서류가 있는 사업에서만 근로유형을 묻는다. 취업패키지는 근로요건이
    # 없으므로 이 항목 자체가 없다.
    selected_category = (app.doc_context_json or {}).get("work_category")
    if program.has_work_requirement and selected_category not in tuple(str(category) for category in WorkCategory):
        items.append(
            {
                "kind": "context",
                "target": "work_category",
                "label": "근로유형",
                "message": "근로유형을 선택해야 근로확인서류가 확정됩니다.",
                "goto": "upload",
            }
        )

    return items


def _warnings(app: Application, documents: list[Any]) -> list[str]:
    """제출을 막지는 않지만 반드시 읽혀야 하는 경고."""
    supplement = supplement_for_application(app)
    notes: list[str] = []
    if not supplement["allowed"]:
        notes.append(
            "이 사업은 서류 미비 시 별도의 보완(추가서류) 요청 없이 선발에서 제외됩니다. "
            "제출 전에 아래 내용을 반드시 확인해 주세요."
        )
    else:
        notes.append(
            f"보완 요청을 받으면 요청 시각부터 {supplement['days']}일 이내에 마이페이지에서 신청서를 수정하거나 서류를 보완해 주세요."
            if app.program_code == DOUBLE_SAVINGS else f"서류 미비 시 {supplement['days']}일 내 보완 안내가 발송됩니다."
        )
    return notes


def _form_summary(app: Application) -> list[dict[str, str]]:
    """최종 확인 화면에 그대로 뿌리는 입력값 요약. 점수와 무관한 값만 담는다.

    항목과 순서는 사업 설정(`summary_fields`)에서 나온다. 취업패키지는 거주기간·
    가구원수·근로사항을 아예 묻지 않으므로 요약에도 뜨지 않는다.
    """
    program = get_program(app.program_code)
    form1 = app.form1_json or {}

    def value_of(key: str) -> str:
        if key == "account":
            return " ".join(
                str(form1.get(k) or "")
                for k in ("bankName", "accountNo", "accountHolder")
            ).strip()
        if key in DATE_FIELDS:
            parsed = parse_ymd(form1.get(key))
            return parsed.isoformat() if parsed else ""
        return str(form1.get(key) or "")

    return [
        {"label": label, "value": value_of(key)}
        for key, label in program.summary_fields
    ]


def _queue_position(app: Application) -> int:
    """선착순 접수 순번.

    같은 사업에서 이 건보다 먼저(또는 같은 시각에) 제출된 건의 수다. 아직 제출
    전이면 '지금 내면 몇 번째인가'를 보여주기 위해 다음 순번을 돌려준다.
    """
    with get_session() as s:
        rows = list(
            s.exec(
                select(Application)
                .where(Application.program_code == app.program_code)
                .where(Application.status.in_(SUBMITTED_STATUSES))
            ).all()
        )
    submitted = [r for r in rows if r.submitted_at is not None]
    if app.submitted_at is None:
        return len(submitted) + 1
    return sum(
        1
        for r in submitted
        if r.submitted_at is not None and r.submitted_at <= app.submitted_at
    )


def _first_come(app: Application, program: ProgramConfig) -> dict[str, Any] | None:
    """선착순 안내 (R6).

    두배적금은 선착순이 아니므로 None이다. 취업패키지는 "예산 소진 시 조기 마감,
    총 900건"이라 접수 순번이 곧 선정 순서다.
    """
    if not program.is_first_come:
        return None
    position = _queue_position(app)
    quota = program.quota_total
    remaining = max(0, quota - position) if quota is not None else None
    return {
        "enabled": True,
        "position": position,
        "quota": quota,
        "remaining": remaining,
        "submitted": app.submitted_at is not None,
        "notice": (
            f"이 사업은 선착순입니다. 접수 순번 {position}번 / 총 지원규모 "
            f"{quota:,}건 (예산 소진 시 조기 마감)"
            if quota is not None
            else "이 사업은 선착순입니다. 예산 소진 시 조기 마감됩니다."
        ),
    }


def _supplement(
    app: Application, program: ProgramConfig, review: Review | None
) -> dict[str, Any] | None:
    """두배적금은 담당자가 명시적으로 요청한 서류만 보완할 수 있다."""
    policy = supplement_for_application(app)
    if not policy["allowed"]:
        return None
    if app.program_code == DOUBLE_SAVINGS:
        return applicant_supplement_view(review, policy)
    deadline = review.supplement_deadline if review else None
    if deadline is None:
        return None

    seconds = (deadline - datetime.now()).total_seconds()
    expired = seconds <= 0
    days_left = max(0, math.ceil(seconds / 86400))
    hours_left = max(0, int(seconds // 3600))

    documents = list_documents(app.id or 0)
    by_slot = {d.slot_key: d for d in documents}
    targets: list[dict[str, str]] = []
    for req in upload_slots(checklist_for(app)):
        doc = by_slot.get(req.slot_key)
        if doc is None and req.required:
            targets.append({"label": req.label, "reason": "아직 올리지 않았습니다."})
        elif doc is not None:
            for finding in applicant_findings(doc.findings_json):
                targets.append({"label": req.label, "reason": finding.get("message", "서류를 다시 올려 주세요.")})

    if not targets:
        # A deadline derived only from hidden internal findings would reveal
        # that judgment even when its reasons are absent from the response.
        return None

    return {
        "days": policy["days"],
        "deadline": deadline.isoformat(timespec="seconds"),
        "days_left": days_left,
        "hours_left": hours_left,
        "expired": expired,
        "targets": targets,
        "notice": (
            "보완 기한이 지났습니다. 미보완 시 후순위자가 선정됩니다."
            if expired
            else f"{policy['days']}일 내에 보완하지 않으면 지원대상에서 제외되고 "
            "후순위자가 선정됩니다."
        ),
    }


def _load_review(application_id: int) -> Review | None:
    with get_session() as s:
        return s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()


@router.get("/{application_id}/final-check")
def final_check(application_id: int) -> dict[str, Any]:
    """3단계 제출 준비: 현재 저장 내용의 입력·업로드 완성도를 확인한다."""
    app = load_application(application_id)
    program = get_program(app.program_code)
    supplement = supplement_for_application(app)
    documents = list_documents(application_id)
    blockers = _blockers(app)
    intake_message = (unavailable_message(current_intake())
                      if app.status == STATUS_DRAFT and program.code == DOUBLE_SAVINGS else None)
    return {
        "application_no": app.application_no,
        "program_code": program.code,
        "program_name": program.name,
        "allows_supplement": supplement["allowed"],
        "supplement_days": supplement["days"],
        "selection": program.selection,
        "first_come": _first_come(app, program),
        "subsidy": (
            subsidy_estimate(application_id) if program.has_subsidy_items else None
        ),
        "status": app.status,
        "can_submit": not blockers and not intake_message and app.status == STATUS_DRAFT,
        "intake_message": intake_message,
        "already_submitted": app.status != STATUS_DRAFT,
        "blockers": blockers,
        "warnings": _warnings(app, documents),
        "form_summary": _form_summary(app),
        "documents": [document_dict(d) for d in documents],
    }


def resubmission_for(app: Application, review: Review | None = None) -> dict[str, Any]:
    """신청 기간 안 서류 다시 올리기가 지금 열려 있는가(rules/resubmission.py). 업로드 경로와 마이페이지가 같이 쓴다."""
    if review is None:
        review = _load_review(app.id or 0)
    return resubmission_window(app.program_code, app.status, review, current_intake())


#: 다시 올리기로 다시 계산하는 칸. 담당자 판단·메모·보완 칸·신청 상태·제출 시각·서식 보관본은 쓰지 않는다.
REJUDGED_FIELDS = (
    "final_status", "stage1_status", "stage2_status", "score_json", "total_score", "tiebreak_json",
    "review_payload_json",
)


def rejudge_submitted(application_id: int) -> None:
    """제출 뒤 서류를 다시 올린 직후(같은 쓰기 트랜잭션 안) 신청 단위 판정을 같은 Review 행에서 다시 계산한다.

    ``_run_review``로 값만 계산하고 새 행은 만들지 않는다. revision이 오르므로 담당자가 열어 둔 상세의 저장은
    기존 CAS 규칙대로 409가 되어 새로 읽게 된다. 가구 중복 확인(``_link_overlapping_households``)도 제출 때처럼 새 서류로 다시
    돌린다: 이 신청의 payload만 바꾸고 다른 신청·심사는 건드리지 않는다(spec review-integrity). 돌리지 않으면 제출 때 붙은
    같은 가구 경고가 새 payload에서 사라진다.
    """
    app = load_application(application_id)
    values = rejudged_values(app)
    with get_session() as session:
        current = session.exec(select(Review).where(Review.application_id == application_id)).first()
        if current is None:
            raise HTTPException(409, "심사 기록이 없는 신청 건입니다.")
        update_review(session, application_id, current.revision, **values, **officer_scores.on_rejudge(current))
        session.commit()


def rejudged_values(app: Application) -> dict[str, Any]:
    fresh = _run_review(app)
    _link_overlapping_households(app, fresh)
    return {field: getattr(fresh, field) for field in REJUDGED_FIELDS}


def _period_reviews(sheet, facts, work, basis):
    """Compare scoring bands only. Insurance enrollment and hiring need not coincide."""

    def warning(code, message, kind):
        return {"stage": "stage2_eligibility", "severity": "NEEDS_REVIEW",
                "code": code, "message": message, "doc_type": str(kind) if kind else None}

    for item in sheet.items:
        if item.key == "residence" and item.incomplete:
            yield warning("RESIDENCE_PERIOD_UNCONFIRMED",
                          "공고일 기준 전북 거주기간을 계산할 수 없습니다. 초본의 전북 연속 거주 시작일을 확인하세요.",
                          DocType.RESIDENT_ABSTRACT)
        if item.key != "work":
            continue
        if item.incomplete:
            yield warning("EMPLOYMENT_PERIOD_UNCONFIRMED",
                          "공고일 기준 근로기간을 계산할 수 없습니다. 현 직장 취업일을 확인하세요.",
                          item.source.doc_type)
            continue
        dates = {parse_ymd(value) for doc in work.evidence
                 if doc["status"] == "MET" and doc["doc_type"] == str(DocType.INSURANCE_4)
                 for value in doc.get("acquired_dates", [])}
        if not dates or work.status != "MET":
            continue

        if all(work_band_index(facts.employment_date, basis) != work_band_index(day, basis)
               for day in dates if day):
            message = ("신청서 취업일과 4대보험 자격취득일의 근로기간 점수 구간이 다릅니다. "
                       "현 직장 입사일과 자격취득일을 대조하세요.")
            item.basis += " · 신청서 기준 잠정 점수 · " + message
            yield warning("EMPLOYMENT_BAND_MISMATCH", message, DocType.INSURANCE_4)


def _run_review(app: Application) -> Review:
    """엔진 파이프라인 + 심사표 채점을 한 번에 돌리고 `Review` 행을 만든다."""
    program = get_program(app.program_code)
    form1 = app.form1_json or {}
    documents = list_documents(app.id or 0)
    criteria_version = for_application(app)
    criteria = read_criteria(criteria_version)

    # 병합 PDF의 미배정 페이지는 심사 대상이 아니다. 담당자 확인용으로만 남는다.
    rows = [document_fact(d) for d in documents if d.slot_key != UNASSIGNED_SLOT]

    # 서식5는 파일이 아니라 전자서명 + 동의 로그로 갈음한다 (R1.2 / E4).
    consents = list_consents(app.id or 0)
    admin_consent = next(
        (c for c in consents if c.consent_type == "admin_info" and c.agreed), None
    )
    paper_admin_consent = bool(((app.doc_context_json or {}).get("paper_forms") or {}).get("서식5"))
    if admin_consent and not paper_admin_consent and not any(r["slot_key"] == "admin_info_consent" for r in rows):
        rows.append(
            electronic_consent_row(
                admin_consent.agreed_at.date(), admin_consent.signature_path
            )
        )

    # --- 심사표 채점 (엔진에 점수 기능이 없다 — E9) ---
    #
    # 점수제 사업만 채점한다. 취업패키지는 **선착순**이라 심사표 자체가 없고,
    # 억지로 0점짜리 심사표를 만들면 담당자 목록에서 최하위로 줄을 서게 된다.
    facts = build_facts(form1, rows, criteria.get("nhis_payment_months"))
    announcement = datetime.fromisoformat(criteria["announcement_date"]).date()
    sheet: ScoreSheet | None = None
    if program.selection == "scored":
        sheet = score_application(
            facts,
            announcement_date=announcement,
            age_basis_date=program.age_basis_date,
        )

    # --- 엔진 파이프라인 ---
    applicant = to_engine_applicant(
        application_no=app.application_no,
        name=str(form1.get("name") or ""),
        birth_date=facts.birth_date,
        residence_region=eligibility_region(
            form1.get("address") or "", program.target_regions, rows
        ),
        program=program,
        # 소득요건이 없는 사업은 소득값을 넘기지 않는다. 엔진 2단계가 소득분위
        # 검사를 건너뛴다.
        income_percent=sheet.income_percent if sheet and program.has_income_requirement else None,
        income_over_limit=sheet.income_over_limit if sheet and program.has_income_requirement else None,
    )
    requirements = checklist_for(app)
    result = run_pipeline(applicant, to_engine_documents(rows, requirements), requirements)
    payload = inject_file_refs(result.review_payload, rows)

    if payload is None:
        # PASS면 엔진이 payload를 만들지 않는다. 담당자 화면은 항상 같은 모양을
        # 기대하므로 최소 형태로 채워 둔다.
        payload = {
            "applicant_id": app.application_no,
            "name": applicant.name,
            "program": applicant.program,
            "submitted_at": datetime.now().isoformat(timespec="seconds"),
            "final_status": result.status.value,
            "documents": [
                {
                    "doc_type": r.get("doc_type"),
                    "file_format": r.get("file_format"),
                    "ocr_confidence": round(float(r.get("confidence") or 0.0), 3),
                    "file_ref": None,
                }
                for r in rows
            ],
            "reasons": [],
            "recommended_action": "자동 승인",
        }
        inject_file_refs(payload, rows)

    final_status = result.status.value
    stage2_status = result.stage2.status.value if result.stage2 else None
    household_needs_review = bool(program.has_income_requirement and facts.household_size_issue)
    income_needs_review = bool(
        program.has_income_requirement and (sheet is None or sheet.income_status == "UNDETERMINED")
    )
    if household_needs_review:
        payload.setdefault("reasons", []).append({
            "stage": "stage2_eligibility",
            "code": "HEALTH_INSURANCE_HOUSEHOLD_SIZE_UNCONFIRMED",
            "message": facts.household_size_issue,
            "doc_type": str(DocType.NHIS_QUALIFICATION),
        })
    if income_needs_review:
        income_item = next((item for item in sheet.items if item.key == "income"), None) if sheet else None
        payload.setdefault("reasons", []).append({
            "stage": "stage2_eligibility",
            "code": "INCOME_UNDETERMINED",
            "detail_codes": sheet.income_reason_codes if sheet else ["INCOME_SCORE_UNAVAILABLE"],
            "message": income_item.basis if income_item else "소득 요건 판정 근거를 확인하지 못했습니다.",
            "doc_type": str(DocType.NHIS_PAYMENT),
        })
    age = assess_age(program, form1.get("birth"), app.identity_json)
    payload["age_eligibility"] = age.as_dict()
    if age.reason_code:
        payload.setdefault("reasons", []).append({
            "stage": "stage2_eligibility",
            "code": age.reason_code,
            "message": age.basis,
            "doc_type": None,
        })
    work = assess_work(program, announcement,
                       (app.doc_context_json or {}).get("work_category"), rows, app.identity_json)
    if program.has_work_requirement:
        payload["work_continuity"] = work.as_dict()
        if work.reason_code:
            payload.setdefault("reasons", []).append({
                "stage": "stage2_eligibility", "code": work.reason_code,
                "detail_codes": work.detail_codes, "message": work.basis, "doc_type": None,
            })
    period_reviews = list(_period_reviews(sheet, facts, work, announcement)) if sheet else []
    # An unreadable scan already has its own, more precise document warning.
    scan_on_hold = any(row.get("doc_type") == DocType.RESIDENT_ABSTRACT and
                       row.get("status") == "NEEDS_REVIEW" and
                       (row.get("fields") or {}).get("주소이력불확실사유") for row in rows)
    payload.setdefault("reasons", []).extend(
        r for r in period_reviews if not (scan_on_hold and r["code"] == "RESIDENCE_PERIOD_UNCONFIRMED")
    )
    # The documents still determine the score. Discrepancies require officer
    # review even if both values fall into the same scoring band.
    form_reviews = []
    if app.program_code == DOUBLE_SAVINGS:
        if facts.household_size_form_mismatch:
            form_count, certificate_count = facts.household_size_form_mismatch
            note = {
                "code": "APPLICATION_HOUSEHOLD_SIZE_DIFFERS",
                "message": "신청서와 건강보험 자격확인서의 가구원 수가 다릅니다. 소득 심사 기준인 자격확인서의 가구원 목록을 대조해 주세요.",
                "application_count": form_count,
                "certificate_count": certificate_count,
            }
            payload["household_reference_note"] = note
            form_reviews.append({**note, "doc_type": str(DocType.NHIS_QUALIFICATION)})
        if facts.transfer_in_form_mismatch:
            form_reviews.append({
                "code": "APPLICATION_TRANSFER_IN_DIFFERS",
                "message": "신청서와 주민등록초본의 전북 연속 거주 시작일이 다릅니다. 초본에서 전북 거주가 끊기지 않고 이어진 시작일을 확인해 주세요.",
                "doc_type": str(DocType.RESIDENT_ABSTRACT),
            })
    payload["reasons"].extend(
        {"stage": "stage2_eligibility", "severity": "NEEDS_REVIEW", **reason} for reason in form_reviews
    )
    additional_statuses = (
        "NEEDS_REVIEW" if period_reviews or form_reviews else "PASS",
        "NEEDS_REVIEW" if household_needs_review else "PASS",
        "NEEDS_REVIEW" if income_needs_review else "PASS",
        age.status,
        work.review_status,
    )
    final_status = _merge_statuses(final_status, *additional_statuses)
    stage2_status = _merge_statuses(stage2_status, *additional_statuses)

    payload["final_status"] = final_status
    payload["recommended_action"] = {
        "PASS": "자동 승인", "FAIL": "반려/보완요청 안내", "NEEDS_REVIEW": "담당자 재검토 필요",
    }[final_status]

    # 보완이 허용되는 사업에서 미비가 남은 채로 접수되면, 그 순간부터 기한이 돈다.
    # (추진체계: 지원대상자 및 서류보완 안내(1차) → 7일 내 서류 보완안내)
    supplement_deadline: datetime | None = None
    supplement = supplement_for_application(app)
    if supplement["allowed"] and supplement.get("trigger") != TRIGGER_OFFICER and final_status != "PASS":
        supplement_deadline = datetime.now() + timedelta(days=supplement["days"] or 0)

    score = sheet.as_dict() if sheet else {}
    if sheet and any(r.get("code") == "REGION_UNCONFIRMED" for r in payload["reasons"]):
        score["region_pending"] = True
    if sheet and (period_reviews or score.get("region_pending")):
        score["ranking_pending"] = True

    return Review(
        application_id=app.id or 0,
        final_status=final_status,
        stage1_status=result.stage1.status.value,
        stage2_status=stage2_status,
        score_json=mask_data(score),
        total_score=sheet.total if sheet else None,
        tiebreak_json=mask_data(sheet.tiebreak) if sheet else [],
        supplement_deadline=supplement_deadline,
        review_payload_json=mask_data(payload),
    )


def _merge_statuses(*statuses: str | None) -> str | None:
    """모든 출처 중 엄한 상태를 유지한다. 미실행 단계(None)는 기여하지 않는다."""
    priority = {"PASS": 0, "NEEDS_REVIEW": 1, "FAIL": 2}
    return max((status for status in statuses if status is not None),
               key=priority.__getitem__, default=None)


def _append_household_link(
    review: Review,
    other: Application,
    shared: list[dict[str, str]],
) -> None:
    payload = dict(review.review_payload_json or {})
    related = list(payload.get("related_applications") or [])
    link = {"application_id": other.id, "application_no": other.application_no}
    if link not in related:
        related.append(link)
    payload["related_applications"] = related

    matches = list(payload.get("household_overlap_details") or [])
    detail = {
        "application_id": other.id,
        "application_no": other.application_no,
        "members": shared,
        "basis": "같은 사업·같은 연도 신청서의 건강보험 자격확인서 가구원 목록에서 성명과 생년월일이 일치했습니다.",
    }
    if not any(row.get("application_id") == other.id for row in matches):
        matches.append(detail)
    payload["household_overlap_details"] = matches

    reasons = list(payload.get("reasons") or [])
    if not any(
        row.get("code") == "HEALTH_INSURANCE_HOUSEHOLD_OVERLAP"
        and row.get("related_application_id") == other.id
        for row in reasons
    ):
        reasons.append({
            "stage": "stage2_eligibility",
            "code": "HEALTH_INSURANCE_HOUSEHOLD_OVERLAP",
            "message": f"같은 사업·같은 연도 연관 신청 {other.application_no}의 건강보험 자격확인서 가구원 정보가 일부 겹쳐 담당자 재검토가 필요합니다.",
            "doc_type": str(DocType.NHIS_QUALIFICATION),
            "related_application_id": other.id,
            "related_application_no": other.application_no,
            "matched_members": shared,
        })
    payload["reasons"] = reasons
    _require_household_review(review, payload)


def _require_household_review(review: Review, payload: dict[str, Any]) -> None:
    review.final_status = _merge_statuses(review.final_status, "NEEDS_REVIEW")
    review.stage2_status = _merge_statuses(review.stage2_status, "NEEDS_REVIEW")
    payload["final_status"] = review.final_status
    payload["recommended_action"] = {
        "PASS": "자동 승인", "FAIL": "반려/보완요청 안내", "NEEDS_REVIEW": "담당자 재검토 필요",
    }[review.final_status]
    review.review_payload_json = mask_data(payload)


def _link_overlapping_households(app: Application, current_review: Review) -> None:
    """겹치는 가구원을 새 심사에만 기록한다. 기존 심사와 결정은 변경하지 않는다."""
    if get_program(app.program_code).selection != "scored":
        return
    with get_session() as s:
        current_docs = list(s.exec(
            select(Document).where(Document.application_id == app.id, Document.slot_key != UNASSIGNED_SLOT)
        ).all())
        facts = [document_fact(d) for d in current_docs]
        if missing_household_source(facts):
            payload = dict(current_review.review_payload_json or {})
            reasons = list(payload.get("reasons") or [])
            warning = household_source_warning()
            if not any(row.get("code") == warning["code"] for row in reasons):
                reasons.append(warning)
            _require_household_review(current_review, {**payload, "reasons": reasons})
            return
        current_members = qualification_members(facts)
        if not current_members:
            return
        candidates = list(s.exec(
            select(Application).where(Application.program_code == app.program_code)
        ).all())
        candidates = [
            candidate for candidate in candidates
            if candidate.id != app.id and candidate.created_at.year == app.created_at.year
            and candidate.status in SUBMITTED_STATUSES
        ]
        if not candidates:
            return
        candidate_ids = [candidate.id for candidate in candidates if candidate.id is not None]
        docs = list(s.exec(
            select(Document).where(Document.application_id.in_(candidate_ids), Document.slot_key != UNASSIGNED_SLOT)
        ).all())
        docs_by_app: dict[int, list[Any]] = {}
        for document in docs:
            docs_by_app.setdefault(document.application_id, []).append(document)

        for candidate in candidates:
            candidate_docs = docs_by_app.get(candidate.id or 0, [])
            candidate_members = qualification_members([document_fact(d) for d in candidate_docs])
            shared = overlap_members(current_members, candidate_members)
            if not shared:
                continue
            # The applicant owns only this submission. Even a candidate without
            # a Review still requires overlap checking; never auto-PASS it.
            _append_household_link(current_review, candidate, shared)


#: 취소한 신청에 쓰기를 시도할 때와 마이페이지 안내에 쓰는 문장.
CANCELLED_MESSAGE = "취소한 신청입니다. 다시 신청하려면 처음부터 새로 작성해 주세요."
CANCELLED_NOTICE = "취소한 신청입니다. 이 신청은 심사하지 않습니다."
DECIDED_CANCEL_MESSAGE = "담당자 결정이 끝난 신청은 취소할 수 없습니다. 문의처로 연락해 주세요."


@router.post("/{application_id}/submit")
@serialized_application_write
@transactional_write
def submit(application_id: int) -> dict[str, Any]:
    """최종 제출 → 전체 파이프라인 + 채점 → `review` 저장.

    응답에는 **점수를 넣지 않는다**. 접수됐다는 사실과 다음 절차만 돌려준다.
    """
    app = load_application(application_id)
    if app.status == STATUS_CANCELLED:
        raise HTTPException(409, CANCELLED_MESSAGE)
    if app.status != STATUS_DRAFT:
        raise HTTPException(400, "이미 제출된 신청입니다.")

    require_open(app.program_code)
    blockers = _blockers(app)
    if blockers:
        rejection_messages = [item["message"] for item in blockers]
        raise HTTPException(
            400,
            f"아직 제출할 수 없습니다. 확인이 필요한 항목이 {len(blockers)}건 있습니다. "
            + " ".join(rejection_messages),
        )

    review = _run_review(app)
    _link_overlapping_households(app, review)

    with get_session() as s:
        row = s.get(Application, application_id)
        if row is None:
            raise HTTPException(404, "신청 건을 찾을 수 없습니다.")
        row.status = STATUS_SUBMITTED
        row.submitted_at = form_values.submission_timestamp()
        row.updated_at = row.submitted_at
        from .forms import snapshot_written_pdf

        archive_path, archive_count = snapshot_written_pdf(row)
        row.written_forms_archive_path = archive_path
        row.written_forms_archive_count = archive_count
        s.add(row)
        # A draft must never replace an existing review or reset its revision.
        if s.exec(select(Review).where(Review.application_id == application_id)).first():
            raise HTTPException(409, "이미 심사 기록이 있는 신청 건입니다.")
        s.add(review)
        s.commit()
        submitted_at = row.submitted_at

    program = get_program(app.program_code)
    app = load_application(application_id)
    saved = _load_review(application_id)
    return {
        "application_no": app.application_no,
        "submitted_at": submitted_at.isoformat(timespec="seconds") if submitted_at else None,
        "status": STATUS_SUBMITTED,
        "message": "신청이 접수되었습니다.",
        "next_steps": list(NEXT_STEPS.get(program.code, NEXT_STEPS_DEFAULT)),
        "first_come": _first_come(app, program),
        "supplement": _supplement(app, program, saved),
        "subsidy": (
            subsidy_estimate(application_id) if program.has_subsidy_items else None
        ),
        "notice": (
            "선착순 사업입니다. 접수 순서대로 심사하며 예산 소진 시 조기 마감됩니다."
            if program.is_first_come
            else "최종 선정 여부만 결과발표 시 확인할 수 있습니다."
        ),
    }


@router.post("/{application_id}/cancel")
@serialized_application_write
@transactional_write
def cancel(application_id: int) -> dict[str, Any]:
    """신청자가 마이페이지에서 자기 신청을 취소한다.

    지우지 않고 상태만 `cancelled`로 바꾸고 취소한 때를 남긴다. 제출한 신청의 심사 기록은 보호 트리거로 지울 수 없고
    (심사 기록 보존), 서류·동의·서식 기록과 파일도 그대로 둔다. 취소한 신청은 담당자 목록·상세·엑셀·AI 종합의견에서
    빠지고(`SUBMITTED_STATUSES`), 같은 사람이 다시 본인인증하면 새 신청이 생긴다(`identity_match`).

    담당자가 승인·반려를 저장한 뒤(decided)에는 409다. 상태는 이 쓰기 트랜잭션 안에서 읽으므로 담당자 판단과 겹쳐도
    결정된 신청을 취소하거나 취소된 신청에 판단을 덮어쓰지 않는다. 이미 취소한 신청이면 같은 결과를 다시 돌려준다(응답을
    놓친 신청자가 다시 눌러도 된다).
    """
    with get_session() as s:
        row = s.get(Application, application_id)
        if row is None:
            raise HTTPException(404, "신청 건을 찾을 수 없습니다.")
        if row.status != STATUS_CANCELLED:
            if row.status not in CANCELLABLE_STATUSES:
                raise HTTPException(409, DECIDED_CANCEL_MESSAGE)
            now = datetime.now()
            row.status = STATUS_CANCELLED
            row.cancelled_at = now
            row.updated_at = now
            s.add(row)
            s.commit()
            s.refresh(row)
        return {
            "application_no": row.application_no,
            "status": STATUS_CANCELLED,
            "cancelled_at": row.cancelled_at.isoformat(timespec="seconds") if row.cancelled_at else None,
            "message": "신청을 취소했습니다.",
        }


@router.get("/{application_id}/status")
def status(application_id: int) -> dict[str, Any]:
    """마이페이지 (R5.3).

    ⚠️ 이 응답에는 점수·구간·채점 근거가 **절대** 들어가지 않는다. `review` 테이블을
    읽더라도 진행 단계를 정하는 데만 쓴다.
    """
    app = load_application(application_id)
    program = get_program(app.program_code)
    documents = list_documents(application_id)

    with get_session() as s:
        review = s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()

    cancelled = app.status == STATUS_CANCELLED
    if app.status == STATUS_DRAFT or cancelled:
        current = -1
    elif app.status == STATUS_DECIDED:
        current = 4
    elif app.status == STATUS_REVIEWING or (review and review.officer_decision):
        current = 2
    else:
        current = 1  # 제출 완료 → 서류검토 진행 중

    consents = [
        {
            "consent_type": c.consent_type,
            "label": CONSENT_LABELS.get(c.consent_type, c.consent_type),
            "agreed": c.agreed,
            "agreed_at": c.agreed_at.isoformat(timespec="seconds"),
            "signature_kind": c.signature_kind,
        }
        for c in list_consents(application_id)
    ]

    steps = PROGRESS_STEPS_BY_PROGRAM.get(program.code, PROGRESS_STEPS)
    if cancelled:
        result_notice = CANCELLED_NOTICE
    elif program.is_first_come:
        result_notice = ("선착순 사업입니다. 접수 순서대로 심사하며 예산 소진 시 조기 마감되고, "
                         "선정 결과는 문자·전화로 개별 안내됩니다.")
    else:
        result_notice = "최종 선정 여부만 결과발표 시 확인할 수 있습니다."
    return {
        "application_no": app.application_no,
        "program_code": program.code,
        "program_name": program.name,
        "status": app.status,
        "submitted_at": (
            app.submitted_at.isoformat(timespec="seconds") if app.submitted_at else None
        ),
        "progress": [
            {"label": label, "state": _step_state(i, current)}
            for i, label in enumerate(steps)
        ],
        "result_notice": result_notice,
        # 신청자 취소: 언제 취소했는지, 지금 취소할 수 있는지(담당자가 승인·반려를 저장하기 전까지).
        "cancelled_at": (
            app.cancelled_at.isoformat(timespec="seconds") if app.cancelled_at else None
        ),
        "can_cancel": app.status in CANCELLABLE_STATUSES,
        # 두배적금은 허용된 기준에서 담당자가 보완을 요청한 경우에만 기한을 안내한다. 취소한 신청에는 안내하지 않는다.
        "first_come": None if cancelled else _first_come(app, program),
        "supplement": None if cancelled else _supplement(app, program, review),
        # 신청 기간 안 서류 다시 올리기(묶음 A4). 열려 있는지와 마감 시각만 낸다.
        "resubmission": resubmission_for(app, review),
        "subsidy": (
            subsidy_estimate(application_id) if program.has_subsidy_items else None
        ),
        "documents": [document_dict(d) for d in documents],
        "consents": consents,
        "call_center": program.call_center,
    }


def _step_state(index: int, current: int) -> str:
    if current < 0:
        return "todo"
    if index < current:
        return "done"
    if index == current:
        return "current"
    return "todo"
