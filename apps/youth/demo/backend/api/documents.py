"""서류 체크리스트 · 업로드 즉시 판정 (P2).

이 저장소(youth)의 취업지원패키지는 제출 뒤 **7일 보완 안내가 있는 사업**이다(rules/programs.py supplement_days=7,
담당자 화면 _supplement_view). 그래도 신청자가 제출 전에 바로잡을 수 있게 업로드하는 순간 서류 단계 판정
(적합/부적합/확인필요, stage1_status)을 돌려준다. 결제영수증·담당자 정의 서류(UNKNOWN)는 판독하지 않고 원본만 보관해
확인필요로 둔다(receipt_review, upload_assessment.reads_document). 두배적금(보완 없음, officer 저장소)의 신청자 응답 정책과 다르다.

판정 로직은 `rules/doc_check.py`(엔진 단건 검사 재사용)에, 판독은 `ocr.read_document`의 판독 계층(fixture[서버에서 꺼짐] →
전북AI[설정 시] → LocalOcr → PdfText → 상용 스텁)에 맡긴다. 판독은 `ocr_gate`의 판독 차례·격리된 작업 프로세스
(`isolated_reader`)에서 돌고, 저장은 업로드 저널(`upload_journal`)과 신청 쓰기 순서(`application_writes`) 안에서 한다.
여기서는 파일을 받아 저장하고 둘을 이어붙이는 일만 한다.
"""

import re
import logging
import pymupdf
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from functools import partial

from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import select

from ..document_version import require_document_version
from ..models import transactional_write, async_session_transaction, stage_file_deletion
from ..upload_assessment import assess_nhis_identity, assess_upload, reads_document
from ..models import UNASSIGNED_SLOT, Application, Document, SubsidyItem, get_session, session_transaction
from ..application_writes import guarded_write
from .. import ocr_gate, upload_journal
from ..models import _session_bind
from .. import generic_programs as generic
from ..ocr import isolated_reader, read_document, split_pdf_pages
from ..rules.identity import identity_of
from ..ocr.base import OcrResult
from engine_v2.pipeline.privacy import mask_data
from ..rules.doc_check import CheckFinding, CheckResult, THRESHOLD_NOTES, check_document
from ..rules.doc_types import DocType
from ..receipt_review import RECEIPT_REVIEW_TIER
from ..rules.criteria import for_application, read_criteria
from ..rules.programs import JOB_PACKAGE, get_program
from ..rules.required_docs import (
    ACCEPTED_FORMATS,
    WORK_CATEGORIES,
    DocRequirement,
    WorkCategory,
    find_slot,
)
from .common import (
    STORAGE,
    checklist_for,
    document_dict,
    list_documents as load_documents,
    load_application,
)

router = APIRouter(prefix="/api/applications", tags=["documents"])

DOCUMENTS = STORAGE / "documents"
_LOG = logging.getLogger(__name__)

#: 예전 병합 PDF 자동 분리 업로드의 슬롯 키. 지금은 이 값(또는 빈 값)으로 올리면 처리 전에 400으로 거절한다
#: (upload_document; 시험 officer test_auto_upload_rejection / youth test_auto_upload_policy, CI 필수). _upload_merged는 호출 경로가 없다.
AUTO_SLOT = "auto"

#: 파일명에서 경로 구분자와 제어문자를 제거한다. 원래 이름은 담당자 화면 표시와 합성 시험의 fixture 키 대조를 위해 유지한다(서버에서는 fixture가 꺼져 있다).
_UNSAFE = re.compile(r"[\\/:*?\"<>|\x00-\x1f]")


class DocContextRequest(BaseModel):
    """체크리스트를 결정하는 입력. 근로유형이 바뀌면 목록이 실제로 바뀐다."""

    work_category: str | None = None
    admin_fixed_term: bool = False
    workplace_count: int = 1
    handwritten_admin_consent: bool = False
    paper_forms: dict[str, bool] = Field(default_factory=dict)


#: 다른 라우터와 같은 조회·직렬화를 쓴다 (`api/common.py` 참고).
_load = load_application
_checklist = checklist_for
_document_dict = document_dict
_list_documents = load_documents



def _require_draft(application_id: int) -> Application:
    current = _load(application_id)
    if current.status != "draft":
        raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
    return current

def _requirement_dict(
    req: DocRequirement, uploaded: list[Document], *, job_package: bool = False,
) -> dict[str, Any]:
    mine = [d for d in uploaded if d.slot_key == req.slot_key]
    # 취업패키지의 추가 증빙에는 발급일을 직접 적지 않는다. 업로드 화면용 안내만
    # 조정하고 기존 신청의 날짜 대조 규칙이나 별도 설정한 결제일 등은 유지한다.
    hide_issue = (
        job_package and req.upload
        and req.slot_key != "resident_abstract" and req.date_basis == "issue_date"
    )
    return {
        "slot_key": req.slot_key,
        "doc_type": str(req.doc_type),
        "doc_type_choices": [str(d) for d in req.doc_type_choices],
        "required_fields": req.required_fields,
        "label": req.label,
        "required": req.required,
        "upload": req.upload,
        "fulfilled_by": req.fulfilled_by,
        "requires_signature": req.requires_signature,
        "check_declared_date": req.check_declared_date and not hide_issue,
        "date_basis": req.date_basis,
        "date_basis_label": {"issue_date": "발급일", "payment_date": "결제일", "interview_date": "면접일", "exam_date": "응시일", "none": "없음"}.get(req.date_basis, "발급일"),
        "min_issue_date": req.min_issue_date.isoformat() if req.min_issue_date else None,
        "max_issue_date": req.max_issue_date.isoformat() if req.max_issue_date else None,
        "issue_rule_label": "" if hide_issue else (req.notes[0] if req.notes else "날짜 기준 없음"),
        "issuer": req.issuer,
        "issuer_url": req.issuer_url,
        "notes": req.notes[1:] if hide_issue else req.notes,
        "warnings": req.warnings,
        "alternatives": req.alternatives,
        "accept": req.accept,
        "documents": [_document_dict(d) for d in mine],
    }


def _checklist_response(app: Application) -> dict[str, Any]:
    checklist = _checklist(app)
    if generic.is_generic(app.program_code):
        return generic.checklist_response(app)
    program = get_program(app.program_code)
    criteria_version = for_application(app)
    criteria = read_criteria(criteria_version)
    uploaded = _list_documents(app.id or 0)
    items = [_requirement_dict(r, uploaded, job_package=program.code == JOB_PACKAGE) for r in checklist]
    upload_items = [i for i in items if i["upload"]]
    done = [i for i in upload_items if i["documents"]]
    unassigned = [d for d in uploaded if d.slot_key == UNASSIGNED_SLOT]
    return {
        "context": app.doc_context_json or {},
        "work_categories": [str(c) for c in WORK_CATEGORIES],
        "accepted_formats": ACCEPTED_FORMATS,
        # 화면이 사업 코드로 분기하지 않도록, 무엇을 물어야 하는지를 여기서 알려준다.
        "program": {
            "code": program.code,
            "name": program.name,
            "selection": program.selection,
            "allows_supplement": criteria["supplement"]["allowed"],
            "supplement_days": criteria["supplement"]["days"],
            "announcement_date": criteria["announcement_date"],
            "application_period": criteria["application_period"],
            "application_period_2": criteria.get("application_period_2"),
            "criteria_version": criteria_version.version,
            "paper_forms": criteria["paper_forms"],
            "nhis_payment_months": criteria["nhis_payment_months"],
            "nhis_acquisition_loss_years": criteria["nhis_acquisition_loss_years"],
            #: 근로확인서류가 있는 사업에서만 근로유형을 묻는다.
            "asks_work_category": program.has_work_requirement,
            #: 지원 항목을 먼저 골라야 추가서류가 생기는 사업인가.
            "has_subsidy_items": program.has_subsidy_items,
        },
        "items": items,
        "upload_total": len(upload_items),
        "upload_done": len(done),
        "unassigned": [_document_dict(d) for d in unassigned],
        # 판정 컷라인은 TF 미확정 가정값이다. 화면에도 같은 라벨로 노출한다.
        "assumption_notes": list(THRESHOLD_NOTES),
    }


@router.get("/{application_id}/required-documents")
def required_documents(application_id: int) -> dict[str, Any]:
    """저장된 근로유형 기준의 맞춤 체크리스트 (R3.2)."""
    return _checklist_response(_load(application_id))


@router.put("/{application_id}/doc-context")
@transactional_write
def set_doc_context(application_id: int, body: DocContextRequest) -> dict[str, Any]:
    """근로유형 등을 저장하고, 바뀐 체크리스트를 바로 돌려준다."""
    candidate = _load(application_id)
    if generic.is_generic(candidate.program_code):
        if candidate.status != "draft":
            raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
        return generic.checklist_response(candidate)
    if body.work_category:
        try:
            WorkCategory(body.work_category)
        except ValueError:
            raise HTTPException(400, f"알 수 없는 근로유형: {body.work_category}") from None

    with get_session() as s:
        app = s.get(Application, application_id)
        if app is None:
            raise HTTPException(404, "신청 건을 찾을 수 없습니다.")
        from ..models import STATUS_DRAFT
        if app.status != STATUS_DRAFT:
            raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
        criteria = read_criteria(for_application(app))
        for form_no, enabled in body.paper_forms.items():
            if form_no not in criteria["paper_forms"] or not isinstance(enabled, bool):
                raise HTTPException(400, "스캔본 제출 서식 설정이 올바르지 않습니다.")
            if enabled and not criteria["paper_forms"][form_no]:
                raise HTTPException(400, "이 서식은 스캔본 제출을 허용하지 않습니다.")
        old = app.doc_context_json or {}
        new_context = body.model_dump()
        if old.get("applicant_flow_version") == 1:
            new_context["applicant_flow_version"] = 1
        # Partial client updates preserve other independent choices.
        if not body.paper_forms:
            new_context["paper_forms"] = old.get("paper_forms", {})
        from engine_v2.pipeline.privacy import mask_data
        app.doc_context_json = mask_data(new_context)
        app.updated_at = datetime.now()
        s.add(app)
        s.commit()
        s.refresh(app)
        return _checklist_response(app)


#: 업로드 본문을 옮겨 적는 조각 크기.
_UPLOAD_CHUNK_BYTES = 1024 * 1024


async def _store_upload(file: UploadFile, path: Path) -> None:
    """업로드 파일을 조각 단위로 옮겨 적는다 (11-27 자원 보호).

    전에는 `await file.read()`로 파일 전체를 메모리에 올린 뒤 썼다. 판독 서류의 업로드 크기 계약은 그대로 두고
    (프런트는 20MB부터 '시간이 더 걸릴 수 있다'고만 알린다), 서버 메모리가 파일 크기만큼 늘지 않게 한다.
    """
    with path.open("wb") as out:
        while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
            out.write(chunk)


#: 저장하는 파일 이름의 최대 길이(UTF-8 바이트). 파일 시스템 한도(255)를 넘는 이름은 저장 단계에서 OS 오류가 되고,
#: 그 오류 문장(저장 경로 전체 포함)이 서버 로그에 남는다. 넘는 이름은 확장자를 지키고 앞부분만 쓴다.
_MAX_NAME_BYTES = 200


def _safe_name(name: str) -> str:
    cleaned = _UNSAFE.sub("_", Path(name).name).strip() or "upload"
    if len(cleaned.encode("utf-8")) > _MAX_NAME_BYTES:
        suffix = Path(cleaned).suffix[-16:]
        stem = cleaned[:len(cleaned) - len(suffix)] if suffix else cleaned
        room = _MAX_NAME_BYTES - len(suffix.encode("utf-8"))
        cleaned = stem.encode("utf-8")[:room].decode("utf-8", "ignore").rstrip() + suffix
    return cleaned


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    from ..rules.document_dates import document_date

    parsed = document_date({"발급일": value}, "issue_date")
    if parsed is None:
        raise HTTPException(400, "발급일은 YYYY-MM-DD 형식으로 입력해 주세요.")
    return parsed


def _ocr_json(ocr: OcrResult) -> dict[str, Any]:
    if ocr.tier in (RECEIPT_REVIEW_TIER, "manual_evidence"):
        # No fabricated detection, confidence, quality, dates or extracted values.
        return {"tier": ocr.tier, "fields": {}, "bboxes": {}}
    return mask_data({
        "detected_doc_type": str(ocr.detected_doc_type) if ocr.detected_doc_type else None,
        "confidence": ocr.confidence,
        "image_quality": ocr.image_quality,
        "issue_date": ocr.issue_date.isoformat() if ocr.issue_date else None,
        "fields": dict(ocr.fields),
        "bboxes": ocr.bboxes_as_dict(),
        "is_encrypted": ocr.is_encrypted,
        "is_screen_capture": ocr.is_screen_capture,
        "page_count": ocr.page_count,
        "tier": ocr.tier,
        # 판독 엔진·대체 사유는 담당자 화면(officer.py)만 읽는다. 신청자 응답(document_dict)에는 없다.
        "engine": ocr.engine,
        "fallback_reason": ocr.fallback_reason,
        "quality_note": ocr.quality_note,
        "classification_evidence": ocr.classification_evidence,
        "classification_confidence": ocr.classification_confidence,
        "elapsed_ms": ocr.elapsed_ms,
    })


@guarded_write
@transactional_write
def _save_row(
    app: Application,
    req: DocRequirement | None,
    slot_key: str,
    path: Path,
    ocr: OcrResult,
    declared: date | None,
    findings: list[dict[str, str]],
    status: str,
    *,
    page_index: int | None = None,
    source_file_path: str | None = None,
    replace_existing: bool = False,
) -> Document:
    row = Document(
        application_id=app.id or 0,
        slot_key=slot_key,
        doc_type=str(ocr.detected_doc_type) if ocr.detected_doc_type else None,
        expected_doc_type=str(req.doc_type) if req else None,
        file_path=str(path.relative_to(STORAGE.parent)),
        file_format=path.suffix.lstrip(".").lower(),
        declared_issue_date=declared,
        ocr_json=_ocr_json(ocr),
        stage1_status=status,
        findings_json=mask_data(findings),
        page_index=page_index,
        source_file_path=source_file_path,
    )
    with get_session() as s:
        current = s.get(Application, app.id)
        if current is None or current.status != "draft":
            raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
        # 이전 행 삭제와 새 행 추가를 한 번의 flush로 보낸다. SQLAlchemy 작업 단위는 INSERT를 DELETE보다 먼저 보내므로 새 행은
        # 이전 행의 번호(가장 큰 번호)를 다시 받지 않는다(11-29 교체 확인; test_upload_replacement_ids, CI 필수).
        # 삭제를 먼저 flush·commit하도록 바꾸지 않는다.
        if replace_existing:
            for previous in s.exec(select(Document).where(
                    Document.application_id == app.id, Document.slot_key == slot_key)).all():
                s.delete(previous)
        s.add(row)
        s.commit()
        s.refresh(row)
        return row


@guarded_write
@transactional_write
def _refresh_nhis_identity(application_id: int, app: Application, checklist: list[DocRequirement]) -> None:
    """건강보험 납부·자격확인서는 짝 서류가 도착할 때마다 함께 다시 대조한다."""
    _require_draft(application_id)
    all_rows = _list_documents(application_id)
    for row, result in assess_nhis_identity(identity_of(app.identity_json), checklist, all_rows):
        with get_session() as session:
            saved = session.get(Document, row.id)
            if saved is not None:
                saved.stage1_status = result.status
                saved.findings_json = mask_data([finding.as_dict() for finding in result.findings])
                session.add(saved)
                session.commit()


@guarded_write
@transactional_write
def _replace_existing(application_id: int, slot_key: str) -> None:
    """같은 슬롯에 다시 올리면 이전 것을 지운다. 재업로드가 기본 동선이다."""
    _require_draft(application_id)
    with get_session() as s:
        for old in s.exec(
            select(Document)
            .where(Document.application_id == application_id)
            .where(Document.slot_key == slot_key)
        ).all():
            s.delete(old)
        s.commit()


@router.post("/{application_id}/documents")
@guarded_write
async def upload_document(
    application_id: int,
    file: UploadFile = File(...),
    slot_key: str = Form(""),
    declared_issue_date: str | None = Form(None),
    request: Request = None,
) -> dict[str, Any]:
    """파일 1개를 받아 즉시 1단계 판정을 돌려준다 (R2.1).

    명시적인 업로드 슬롯이 필요하다. 검증되지 않은 병합 자동 분류는
    정식 OCR·품질 판정을 우회하므로 파일 처리 전에 거부한다.
    ``request``: 서버가 넣는다. 요청을 보낸 쪽이 연결을 끊으면 처리를 취소하는 데만 쓴다(직접 부르는 도구는 None).
    """
    if not slot_key or slot_key == AUTO_SLOT:
        raise HTTPException(
            400,
            "자동 서류 분류 업로드는 현재 지원하지 않습니다. "
            "서류 종류에 맞는 업로드 항목을 선택해 다시 제출해 주세요.",
        )
    app = _require_draft(application_id)
    checklist = _checklist(app)
    req = find_slot(checklist, slot_key)
    # bank_account is displayed as fulfilled in the checklist, but has its own
    # validated upload flow. No other non-upload slot is accepted.
    if req is None or (not req.upload and slot_key != "bank_account"):
        raise HTTPException(400, f"업로드 대상이 아닌 슬롯입니다: {slot_key}")
    if generic.is_generic(app.program_code):
        data = await file.read(20 * 1024 * 1024 + 1)
        if not data or len(data) > 20 * 1024 * 1024:
            raise HTTPException(400, "서류는 내용이 있는 20MB 이하 파일로 올려 주세요.")
        await file.seek(0)

    suffix = Path(file.filename or "").suffix.lstrip(".").lower()
    if suffix not in ACCEPTED_FORMATS:
        raise HTTPException(
            400,
            f"pdf, jpg, png 파일만 올릴 수 있습니다. (올리신 형식: {suffix or '알 수 없음'})",
        )

    if slot_key == "bank_account":
        return await _upload_bankbook(app, file)

    declared = _parse_date(declared_issue_date)
    if not reads_document(req):
        # 11-28: 영수증 원본·담당자 정의 서류는 자동 판독을 하지 않는다. 다른 신청자의 판독 차례를 기다리지 않고
        # (대기열 503도 받지 않고) 요청 스레드풀에서 파일 확인만 한다.
        return await _assess_and_save(application_id, app, checklist, req, file, declared, None)
    # 11-28: 판독 자리를 먼저 잡는다. 판독 대기열이 가득하면 저장소에 쓰기 전에 503으로 거절한다.
    with ocr_gate.reserve() as reading:
        # 11-28: 신청자가 연결을 끊었을 때 아직 판독을 시작하지 않았으면 이 업로드를 취소한다(읽지 않고, 저장하지 않는다).
        # 이미 시작한 판독은 끝까지 읽고 저장한다(ocr_gate.unless_disconnected).
        return await ocr_gate.unless_disconnected(
            request, _assess_and_save(application_id, app, checklist, req, file, declared, reading), reading)


def _no_reader(file_path: str, expected: DocType | None = None) -> OcrResult:
    """판독 차례를 거치지 않는 업로드에 넘기는 판독기. 불리면 판독 없는 칸이라는 전제가 깨진 것이다."""
    raise RuntimeError("this upload was routed around the OCR gate and must not be read")


async def _assess_and_save(
    application_id: int,
    app: Application,
    checklist: list[DocRequirement],
    req: DocRequirement,
    file: UploadFile,
    declared: date | None,
    reading: ocr_gate.OcrTicket | None,
) -> dict[str, Any]:
    """본문을 저장소에 두고, 판독·판정(작업 스레드)한 뒤 초안 상태를 다시 확인해 한 번에 저장한다.

    ``reading``이 None이면 자동 판독이 없는 칸이다(`reads_document`): 판독 차례 없이 요청 스레드풀에서 파일 확인만 한다.
    """
    dest_dir = DOCUMENTS / app.application_no / req.slot_key / uuid4().hex
    # 11-28: 저장소에 무엇이든 만들기 전에 저널 항목을 남긴다. 저장 전에 서버가 강제 종료되면 다음 기동이 이 항목을
    # 근거로 행 없는 파일을 지운다(upload_journal, 초안 신청만). 항목은 행 커밋 **직전**(같은 트랜잭션의 마지막 일, 아래 settle)
    # 또는 저장하지 못했을 때의 정리(discard) 뒤에 없어진다 — 커밋 뒤로 옮기지 않는다(upload_journal.settle 설명).
    pending = upload_journal.begin(STORAGE, application_id=application_id, application_no=app.application_no,
                                   slot_key=req.slot_key, directory=dest_dir, name=_safe_name(file.filename or "upload"))
    path = pending.path
    committed = False
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        await _store_upload(file, path)

        def receipt_amount_loader() -> int | None:
            parts = req.slot_key.split("_")
            try:
                item_type, index = parts[0], int(parts[1])
            except (IndexError, ValueError):
                item_type, index = "", 0
            with get_session() as session:
                item = session.exec(select(SubsidyItem)
                                    .where(SubsidyItem.application_id == application_id)
                                    .where(SubsidyItem.item_type == item_type)
                                    .where(SubsidyItem.count_index == index)).first()
            return item.receipt_amount if item is not None else None

        prepared_inputs = app.model_dump()
        with get_session() as session:
            prepared_items = [item.model_dump() for item in session.exec(
                select(SubsidyItem).where(SubsidyItem.application_id == application_id)
                .order_by(SubsidyItem.id)).all()]
        # 11-28: 판독·판정은 이벤트 루프가 아니라 판독 작업 스레드에서 돈다(ocr_gate: 프로세스당 한 건씩, 대기 상한).
        # 기다리는 동안 다른 요청이 처리되므로, 아래에서 초안 상태와 입력값을 지금까지처럼 다시 확인한 뒤 저장한다.
        # 쓰기 예약을 쥔 채 읽는 것은 ocr_gate.inline_reads()를 켠 단일 스레드 명령줄 도구뿐이다. 판독 없는 칸(reading 없음)은
        # 요청 스레드풀로 가므로 그 예외도 없다: 예약 연결이 다른 스레드로 넘어가면 안 된다.
        if _session_bind.get() is not None and not (reading is not None and ocr_gate.reads_inline()):
            raise RuntimeError("document reads must be dispatched outside the SQLite writer reservation")
        # 원본을 디스크에 내리는 일(행 커밋보다 먼저)도 판독·요청 스레드에서 한다: 이벤트 루프가 파일 크기만큼 멈추지 않는다.
        assessment = partial(
            upload_journal.durably, path, DOCUMENTS, assess_upload,
            path, req,
            identity=identity_of(app.identity_json),
            declared=declared,
            checklist=checklist,
            uploaded_loader=lambda: _list_documents(application_id),
            paper_admin_consent=bool(((app.doc_context_json or {}).get("paper_forms") or {}).get("서식5")),
            receipt_amount_loader=receipt_amount_loader,
            # 11-28: 올린 파일을 여는 판독은 격리된 작업 프로세스에서 돈다(서버가 켰을 때). 판정·DB 조회는 이 프로세스.
            reader=isolated_reader(read_document) if reading is not None else _no_reader,
        )
        ocr, result = await (reading.run(assessment) if reading is not None else run_in_threadpool(assessment))

        async with async_session_transaction():
            current = _require_draft(application_id)
            with get_session() as session:
                current_items = [item.model_dump() for item in session.exec(
                    select(SubsidyItem).where(SubsidyItem.application_id == application_id)
                    .order_by(SubsidyItem.id)).all()]
            if current.model_dump() != prepared_inputs or current_items != prepared_items:
                raise HTTPException(409, "신청 내용이 바뀌었습니다. 서류를 다시 업로드해 주세요.")
            app = current
            row = _save_row(
                app,
                req,
                req.slot_key,
                path,
                ocr,
                declared,
                [f.as_dict() for f in result.findings],
                result.status,
                replace_existing=True,
            )
            if req.doc_type in (DocType.NHIS_PAYMENT, DocType.NHIS_QUALIFICATION) or ocr.detected_doc_type in (
                DocType.NHIS_PAYMENT, DocType.NHIS_QUALIFICATION,
            ):
                _refresh_nhis_identity(application_id, app, checklist)
                row = next((d for d in _list_documents(application_id) if d.id == row.id), row)
            # 커밋 직전의 마지막 일: 저널 항목을 없앤다. '항목이 남아 있다 = 행이 커밋된 적 없다'가 항상 참이 되게 한다
            # (커밋 뒤에 없애면, 그 사이에 죽은 업로드가 다른 서버 프로세스에서 교체된 뒤 복구가 이전 원본을 지울 수 있다).
            upload_journal.settle(pending)
        committed = True
        return _document_dict(row)
    finally:
        if not committed:
            # 취소된 요청의 판독이 아직 돌고 있으면 그 판독이 끝난(중단된) 뒤에 지운다(읽는 중인 파일을 지우지 않는다).
            if reading is not None:
                reading.after_read(lambda: upload_journal.discard(pending))
            else:
                upload_journal.discard(pending)


@guarded_write
async def _upload_bankbook(app: Application, file: UploadFile) -> dict[str, Any]:
    """Bankbook copy uses the document store and inline viewer, without OCR claims."""
    from ..models import STATUS_DRAFT

    app = _require_draft(app.id or 0)
    if app.status != STATUS_DRAFT:
        raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
    data = await file.read(20 * 1024 * 1024 + 1)
    if not data:
        raise HTTPException(400, "파일 내용이 비어 있습니다. 통장 사본을 다시 선택해 주세요.")
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "통장 사본은 20MB 이하로 올려 주세요.")
    suffix = Path(file.filename or "").suffix.lstrip(".").lower()
    actual = ("pdf" if data.startswith(b"%PDF-") else "png" if data.startswith(b"\x89PNG\r\n\x1a\n")
              else "jpg" if data.startswith(b"\xff\xd8\xff") else None)
    if actual is None or (suffix if suffix != "jpeg" else "jpg") != actual:
        raise HTTPException(400, "통장 사본은 정상적인 PDF·JPG·PNG 파일만 올릴 수 있습니다.")
    try:
        # 서버 프로세스에서 여는 형식 확인(열기·쪽 수)뿐 — 판독 격리의 알려진 예외(spec ocr-execution '남은 제약'). 렌더링을 더하지 않는다.
        with pymupdf.open(stream=data, filetype=actual) as document:
            if document.needs_pass:
                raise HTTPException(400, "암호가 걸린 PDF입니다. 암호를 해제한 통장 사본을 올려 주세요.")
            if document.page_count < 1:
                raise ValueError("empty")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "통장 사본 파일을 열 수 없습니다. 다시 저장한 파일을 올려 주세요.") from None
    dest_dir = DOCUMENTS / app.application_no / "bank_account" / uuid4().hex
    # 11-28: 판독 서류와 같은 저널(강제 종료 뒤 행 없는 통장 사본 파일을 근거를 갖고 지운다).
    pending = upload_journal.begin(STORAGE, application_id=app.id or 0, application_no=app.application_no,
                                   slot_key="bank_account", directory=dest_dir,
                                   name=_safe_name(file.filename or f"bankbook.{actual}"))
    path = pending.path
    committed = False
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        await run_in_threadpool(upload_journal.durable, path, DOCUMENTS)  # 행 커밋 전에 원본을 디스크에 내린다
        async with async_session_transaction():
            with get_session() as session:
                saved = session.get(Application, app.id)
                if saved is None:
                    raise HTTPException(404, "신청 건을 찾을 수 없습니다.")
                if saved.status != STATUS_DRAFT:
                    raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
                for previous in session.exec(select(Document).where(
                        Document.application_id == app.id, Document.slot_key == "bank_account")).all():
                    session.delete(previous)
                row = Document(application_id=app.id or 0, slot_key="bank_account", doc_type="통장사본",
                               file_path=str(path.relative_to(STORAGE.parent)), file_format=suffix,
                               stage1_status="NEEDS_REVIEW", ocr_json={}, findings_json=[{
                                   "code": "ACCOUNT_COPY_REVIEW", "severity": "NEEDS_REVIEW",
                                   "message": "예금주와 계좌번호는 담당자가 통장 사본 원본으로 확인합니다.",
                                   "how_to_fix": "예금주와 계좌번호가 보이는 본인 명의 통장 사본을 첨부해 주세요.",
                                   "link": ""}])
                saved.form1_json = {**(saved.form1_json or {}), "bankbookFileName": path.name}
                saved.doc_context_json = {**(saved.doc_context_json or {}), "applicant_flow_version": 1}
                saved.updated_at = datetime.now()
                session.add(saved)
                session.add(row)
                session.commit()
                session.refresh(row)
                response = _document_dict(row)
            upload_journal.settle(pending)  # 커밋 직전의 마지막 일(위 업로드와 같은 이유)
        committed = True
        return response
    except BaseException:
        if not committed:
            upload_journal.discard(pending)
        raise


@guarded_write
async def _upload_merged(
    app: Application, checklist: list[DocRequirement], file: UploadFile
) -> dict[str, Any]:
    """병합 PDF를 페이지 단위로 쪼개 슬롯에 자동 배정한다 (R3.5).

    공고문은 "1개의 파일로 압축하여 올려야 함"을 요구한다. 기존 방식대로 합쳐
    올린 신청자도 그대로 받되, 페이지별 판별 결과로 슬롯을 채운다. 배정되지 않은
    페이지만 신청자에게 되묻는다.

    지금은 이 함수를 부르는 경로가 없다(자동·병합 업로드는 처리 전에 거절한다: test_auto_upload_policy). 다시 연결하려면
    먼저 판독 차례·격리(ocr_gate — 이 함수는 split_pdf_pages·read_document를 직접 부른다)와 업로드 저널을 갖춘다.
    """
    app = _require_draft(app.id or 0)
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "여러 서류를 한 파일로 올리는 기능은 pdf만 지원합니다.")

    base = DOCUMENTS / app.application_no / "_merged" / uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    source = base / _safe_name(file.filename or "merged.pdf")
    await _store_upload(file, source)

    pages = split_pdf_pages(str(source), base, source.stem)
    if not pages:
        # 암호 PDF 등으로 쪼개지 못한 경우. 판독을 돌려 사유를 그대로 보여준다.
        ocr = read_document(str(source), None)
        placeholder = DocRequirement(
            slot_key=UNASSIGNED_SLOT,
            doc_type=DocType.RESIDENT_ABSTRACT,
            label="병합 업로드 파일",
            check_declared_date=False,
        )
        result = check_document(placeholder, ocr, None, "pdf")
        row = _save_row(
            app,
            None,
            UNASSIGNED_SLOT,
            source,
            ocr,
            None,
            [f.as_dict() for f in result.findings],
            result.status,
        )
        return {
            "mode": "merged",
            "source_file": source.name,
            "page_count": 0,
            "assigned": [],
            "unassigned": [_document_dict(row)],
        }

    taken = {d.slot_key for d in _list_documents(app.id or 0)}
    assigned: list[dict[str, Any]] = []
    unassigned: list[dict[str, Any]] = []
    rel_source = str(source.relative_to(STORAGE.parent))

    for index, page_path, ocr in pages:
        req = None
        if ocr.detected_doc_type is not None:
            for candidate in checklist:
                if (
                    candidate.upload
                    and candidate.accepts(ocr.detected_doc_type)
                    and candidate.slot_key not in taken
                ):
                    req = candidate
                    break

        if req is None:
            row = _save_row(
                app,
                None,
                UNASSIGNED_SLOT,
                page_path,
                ocr,
                None,
                [],
                "NEEDS_REVIEW",
                page_index=index,
                source_file_path=rel_source,
            )
            unassigned.append(_document_dict(row))
            continue

        taken.add(req.slot_key)
        if req.doc_type == DocType.UNKNOWN:
            result = CheckResult('NEEDS_REVIEW', [CheckFinding(
                code='MANUAL_DOCUMENT_REVIEW', message='담당자가 제출 서류의 원본과 사업 기준을 확인합니다.',
                severity='NEEDS_REVIEW')])
        else:
            result = check_document(req, ocr, None, "pdf", identity_of(app.identity_json))
        row = _save_row(
            app,
            req,
            req.slot_key,
            page_path,
            ocr,
            None,
            [f.as_dict() for f in result.findings],
            result.status,
            page_index=index,
            source_file_path=rel_source,
            replace_existing=True,
        )
        assigned.append(_document_dict(row))

    if any(doc["slot_key"] in {"nhis_payment", "nhis_qualification"} for doc in assigned):
        _refresh_nhis_identity(app.id or 0, app, checklist)
        refreshed = {d.id: d for d in _list_documents(app.id or 0)}
        assigned = [
            _document_dict(refreshed[doc["document_id"]])
            if doc["document_id"] in refreshed else doc
            for doc in assigned
        ]

    return {
        "mode": "merged",
        "source_file": source.name,
        "page_count": len(pages),
        "assigned": assigned,
        "unassigned": unassigned,
    }


@router.get("/{application_id}/documents")
def list_documents(application_id: int) -> list[dict[str, Any]]:
    _load(application_id)
    return [_document_dict(d) for d in _list_documents(application_id)]


@router.delete("/{application_id}/documents/{document_id}")
@guarded_write
def delete_document(application_id: int, document_id: int, request: Request = None) -> dict[str, str]:
    """재업로드를 위한 삭제. 파일도 같이 지운다."""
    app = _require_draft(application_id)
    checklist = _checklist(app)
    nhis_types = {str(DocType.NHIS_PAYMENT), str(DocType.NHIS_QUALIFICATION)}
    refresh_nhis = False
    staged = None
    target = None
    journal = None
    try:
        with session_transaction(), get_session() as s:
            app = _require_draft(application_id)
            checklist = _checklist(app)
            row = s.get(Document, document_id)
            if row is None or row.application_id != application_id:
                raise HTTPException(404, "서류를 찾을 수 없습니다.")
            require_document_version(row, request.headers.get("if-match") if request is not None else None)
            refresh_nhis = row.doc_type in nhis_types or row.expected_doc_type in nhis_types
            if row.slot_key == "bank_account":
                from ..models import STATUS_DRAFT

                saved = s.get(Application, application_id)
                if saved is None or saved.status != STATUS_DRAFT:
                    raise HTTPException(409, "제출한 신청서는 수정할 수 없습니다.")
                values = dict(saved.form1_json or {})
                values.pop("bankbookFileName", None)
                saved.form1_json = values
                saved.doc_context_json = {**(saved.doc_context_json or {}), "applicant_flow_version": 1}
                saved.updated_at = datetime.now()
                s.add(saved)
            target = STORAGE.parent / row.file_path
            s.delete(row)
            s.commit()
            if refresh_nhis:
                _refresh_nhis_identity(application_id, app, checklist)
            # Stage the removal reversibly. A failed DB commit restores its path.
            if target.exists():
                staged = target.with_name("." + uuid4().hex + ".pending-delete")
                # 11-28: 이름을 바꾸기 전에 삭제 저널 항목을 남긴다(원래 경로와 임시 경로). 커밋 전후 어느 시점에 서버가
                # 강제 종료돼도 다음 기동이 이 항목과 행의 유무로 되돌리거나(행 있음) 남은 파일을 지운다(행 없음).
                if target.is_relative_to(DOCUMENTS):
                    journal = upload_journal.begin_delete(STORAGE, application_id=application_id,
                                                          application_no=app.application_no, original=target, staged=staged)
                stage_file_deletion(target, staged)
    except BaseException:
        if staged is not None and staged.exists():
            staged.rename(target)
        upload_journal.end_delete(journal)
        raise
    if staged is not None:
        try:
            staged.unlink()
        except OSError:
            # The committed delete remains successful; never return an error
            # suggesting the document still exists. The journal entry stays, so
            # the next start-up recovery removes this leftover.
            _LOG.warning("Deferred cleanup of deleted applicant document")
            return {"deleted": str(document_id)}
    upload_journal.end_delete(journal)
    return {"deleted": str(document_id)}
