"""라우터들이 같이 쓰는 조회·직렬화 도우미.

업로드(`documents.py`)와 제출·마이페이지(`review.py`)가 같은 체크리스트와 같은
서류 표현을 봐야 한다. 두 곳에 각각 두면 화면마다 판정이 달라 보이는 사고가 난다.
"""

from datetime import date
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlmodel import select

from ..models import Application, Consent, Document, SubsidyItem, get_session
from ..rules.criteria import for_application, issue_bounds, issue_rule_label, read_criteria
from ..rules.months import format_month_ranges
from ..rules.programs import ProgramConfig, get_program
from ..rules.required_docs import (
    ApplicantDocInput,
    DocRequirement,
    WorkCategory,
    build_checklist,
)
from ..rules.subsidy import ITEM_ORDER, Selection, estimate as estimate_subsidy

STORAGE = Path(__file__).resolve().parents[2] / "storage"


def load_application(application_id: int) -> Application:
    with get_session() as s:
        app = s.get(Application, application_id)
        if app is None:
            raise HTTPException(404, "신청 건을 찾을 수 없습니다.")
        return app


def subsidy_rows(application_id: int) -> list[SubsidyItem]:
    """고른 지원 항목 전부. 회차 순서를 보장한다."""
    with get_session() as s:
        rows = list(
            s.exec(
                select(SubsidyItem).where(SubsidyItem.application_id == application_id)
            ).all()
        )
    return sorted(rows, key=lambda r: (r.item_type, r.count_index))


def subsidy_selections(application_id: int) -> list[Selection]:
    """DB 행 → `rules/subsidy.Selection`. 체크리스트와 실비 계산이 같은 값을 본다."""
    grouped: dict[str, list[SubsidyItem]] = {}
    for row in subsidy_rows(application_id):
        grouped.setdefault(row.item_type, []).append(row)

    selections: list[Selection] = []
    # 사업계획서 지원내용 표의 순서(면접비 → 정장비 → 사진비 → 자격증)를 따른다.
    # DB 조회 순서를 그대로 쓰면 체크리스트 순서가 알파벳순으로 뒤바뀐다.
    for key in ITEM_ORDER:
        rows = grouped.get(str(key))
        if not rows:
            continue
        ordered = sorted(rows, key=lambda r: r.count_index)
        selections.append(
            Selection(
                item_type=key,
                count=len(ordered),
                receipts=[r.receipt_amount for r in ordered],
                linked_interview_indices=[r.linked_interview_index for r in ordered],
            )
        )
    return selections


def subsidy_estimate(application_id: int) -> dict[str, Any]:
    """예상 지원금. 신청자 화면·최종 확인·담당자 화면이 같은 계산을 쓴다."""
    app = load_application(application_id)
    criteria = read_criteria(for_application(app))
    return estimate_subsidy(subsidy_selections(application_id), criteria["subsidy_catalog"]).as_dict()


def doc_context(app: Application) -> ApplicantDocInput:
    raw = app.doc_context_json or {}
    category = raw.get("work_category")
    try:
        work_category = WorkCategory(category) if category else None
    except ValueError:
        work_category = None
    return ApplicantDocInput(
        work_category=work_category,
        admin_fixed_term=bool(raw.get("admin_fixed_term")),
        workplace_count=int(raw.get("workplace_count") or 1),
        handwritten_admin_consent=bool(raw.get("handwritten_admin_consent")),
        paper_admin_consent=bool((raw.get("paper_forms") or {}).get("서식5")),
        subsidy_selections=subsidy_selections(app.id or 0),
    )


def checklist_from_inputs(
    program: ProgramConfig,
    context: ApplicantDocInput,
    criteria: dict[str, Any],
    application_date: date,
) -> list[DocRequirement]:
    """Build the upload checklist without database lookup or persistence."""
    rows = build_checklist(program, context, criteria["subsidy_catalog"])
    for req in rows:
        basis = criteria["document_date_bases"].get(req.slot_key, req.date_basis)
        if req.slot_key not in {"resident_abstract"} and not any(
            req.slot_key.startswith(f"{item}_") for item in ("interview", "suit", "photo", "certificate")
        ):
            for key, value in criteria["document_date_bases"].items():
                if req.slot_key == key or req.slot_key.endswith(f"_{key}"):
                    basis = value
                    break
        req.date_basis = basis
        req.check_declared_date = req.upload and basis != "none"
        req.min_issue_date, req.max_issue_date = (
            issue_bounds(criteria, req.slot_key, application_date) if basis != "none" else (None, None)
        )
        if req.slot_key == "admin_info_consent" and context.paper_admin_consent:
            req.check_declared_date = False
            req.min_issue_date = req.max_issue_date = None
            req.date_basis = "none"
        if req.slot_key == "nhis_payment":
            req.premium_months = list(criteria["nhis_payment_months"])
        if req.slot_key == "nhis_acquisition_loss":
            req.recent_years = int(criteria["nhis_acquisition_loss_years"])
        req.notes = [n for n in req.notes if not n.startswith(("최근 ", "조회기간에 "))]
        req.notes.insert(0, issue_rule_label(criteria, req.slot_key, basis))
        if req.slot_key == "nhis_payment":
            months = criteria["nhis_payment_months"]
            years = sorted({month[:4] for month in months})
            prefix = f"{years[0]}년 " if len(years) == 1 else ""
            req.label = f"{prefix}건강보험료 납부확인서"
            req.notes.extend([
                f"조회기간에 {format_month_ranges(months)}이 포함되어야 합니다.",
                "실납부액이 아니라 고지금액 기준으로 심사합니다.",
            ])
        elif req.slot_key == "nhis_acquisition_loss":
            req.notes.append(f"최근 {criteria['nhis_acquisition_loss_years']}년 변동내역이 포함되어야 합니다.")
    return rows


def checklist_for(app: Application) -> list[DocRequirement]:
    return checklist_from_inputs(
        get_program(app.program_code),
        doc_context(app),
        read_criteria(for_application(app)),
        (app.submitted_at or app.created_at).date(),
    )


def list_documents(application_id: int) -> list[Document]:
    with get_session() as s:
        return list(
            s.exec(select(Document).where(Document.application_id == application_id)).all()
        )


def list_documents_bulk(application_ids: list[int]) -> dict[int, list[Document]]:
    """여러 신청 건의 서류를 한 번에.

    담당자 목록은 행마다 서류 상태를 보여준다. 행마다 `list_documents`를 부르면
    한 페이지(20행)에 쿼리가 20번 나간다. 목록은 행 수가 정해진 자리이므로
    `IN` 하나로 읽고 신청 건별로 묶는다.
    """
    ids = [i for i in application_ids if i]
    if not ids:
        return {}
    with get_session() as s:
        rows = list(
            s.exec(select(Document).where(Document.application_id.in_(ids))).all()  # type: ignore[attr-defined]
        )
    grouped: dict[int, list[Document]] = {i: [] for i in ids}
    for d in rows:
        grouped.setdefault(d.application_id, []).append(d)
    return grouped


def list_consents(application_id: int) -> list[Consent]:
    with get_session() as s:
        return list(
            s.exec(select(Consent).where(Consent.application_id == application_id)).all()
        )


# Applicant upload repair policy, independent from stored engine decisions.
REUPLOAD_CODES = frozenset({
    "DOCUMENT_ISSUED_TOO_EARLY", "DOCUMENT_ISSUED_AFTER_APPLICATION",
    "IDENTITY_MISMATCH", "IMAGE_RESOLUTION_TOO_LOW", "LOW_IMAGE_QUALITY",
    "PAGES_INCOMPLETE", "UNREADABLE_FILE", "MISSING_ADDRESS_DATES",
    "MISSING_BILLING_MONTHS", "WRONG_DOCUMENT_TYPE", "DECLARED_DATE_MISMATCH",
    "MISSING_REQUIRED_FIELD",
})


def applicant_findings(findings: list[Any] | None) -> list[dict[str, Any]]:
    """Expose only confirmed, actionable reupload failures; never mutate evidence."""
    from ..rules.doc_check import OFFICER_ONLY_CODES

    return [
        {key: finding[key] for key in ("code", "message", "how_to_fix", "link", "severity")
         if key in finding}
        for finding in (findings or [])
        if isinstance(finding, dict) and isinstance(finding.get("code"), str)
        and finding["code"] in REUPLOAD_CODES
        and finding["code"] not in OFFICER_ONLY_CODES
        and finding.get("severity", "FAIL") == "FAIL"
    ]


def document_dict(d: Document) -> dict[str, Any]:
    """업로드 서류 한 건의 신청자 화면 표현.

    신청자는 자기 파일과 공개 상태(UPLOADED / REUPLOAD_REQUIRED), 확정 부적합의 재업로드 안내만 받는다.
    담당자 확인 필요 여부, 자동 판독값, 판독한 서류 종류, 점수는 응답에 싣지 않는다 — 화면에서 숨기는 것만으로는
    개발자 도구에 그대로 보인다. 담당자 화면은 officer.py가 따로 만들므로 전부 보인다.
    """
    from engine_v2.pipeline.privacy import mask_data

    findings = applicant_findings(d.findings_json)
    from ..ocr.base import without_storage_paths

    # 11-28: 신청자에게 나가는 저장 값도 서버 저장 경로로 보이는 토막은 가린다(과거 행에 대한 방어, 값이 깨끗하면 그대로다).
    result = without_storage_paths(mask_data({
        "document_id": d.id,
        "slot_key": d.slot_key,
        "file_name": Path(d.file_path.replace("\\", "/")).name,
        "file_format": d.file_format,
        # 신청자가 자기 서류를 다시 열어 보는 주소. 담당자 뷰어와 같은 인라인 스트리밍이다.
        "file_url": f"/api/files/{d.id}",
        "expected_doc_type": d.expected_doc_type,
        "declared_issue_date": (
            d.declared_issue_date.isoformat() if d.declared_issue_date else None
        ),
        "status": "REUPLOAD_REQUIRED" if findings else "UPLOADED",
        "findings": findings,
        "page_index": d.page_index,
        "uploaded_at": d.uploaded_at.isoformat(timespec="seconds"),
    }))

    from ..document_version import document_version
    version = document_version(d)
    result.update(document_version=version, file_url=f"/api/files/{d.id}?version={version}")
    return result


def document_fact(d: Document) -> dict[str, Any]:
    """채점·엔진 변환에 쓰는 표현. 판독 원값(fields·bboxes·신뢰도)을 그대로 싣는다."""
    from engine_v2.pipeline.privacy import mask_data

    from engine_v2.pipeline.text_layer_trust import source_reason
    from ..rules.verified_quality import verified_small_print
    ocr = mask_data(d.ocr_json or {})
    issue_date = ocr.get("issue_date")
    parsed_issue = None
    if isinstance(issue_date, str):
        try:
            parsed_issue = date.fromisoformat(issue_date)
        except ValueError:
            parsed_issue = None
    return {
        "document_id": d.id,
        "slot_key": d.slot_key,
        "file_name": Path(d.file_path).name,
        "file_format": d.file_format,
        "doc_type": d.doc_type,
        "expected_doc_type": d.expected_doc_type,
        "confidence": ocr.get("confidence"),
        "image_quality": ocr.get("image_quality"),
        "verified_small_print": verified_small_print(ocr, d.file_format or ""),
        "has_signature": ocr.get("has_signature"),
        "issue_date": parsed_issue,
        "ocr_tier": ocr.get("tier"),
        "ocr_engine": ocr.get("engine"),
        "fallback_reason": source_reason(d.doc_type, ocr.get("tier"), ocr.get("engine"),
                                         ocr.get("fallback_reason"), d.file_format),
        "declared_issue_date": d.declared_issue_date,
        "fields": ocr.get("fields") or {},
        "bboxes": ocr.get("bboxes") or {},
        "is_encrypted": bool(ocr.get("is_encrypted")),
        "status": d.stage1_status,
        "findings": mask_data(d.findings_json or []),
    }
