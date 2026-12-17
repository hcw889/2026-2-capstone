"""서류 체크리스트 · 업로드 즉시 판정 (P2).

두배적금은 **보완 요청이 없는 사업**이다. 제출 후에 미비를 알려주면 이미 늦다.
업로드 판정은 원래대로 저장하고, 신청자에게는 업로드 완료 또는 지정된 재업로드 사유만 돌려준다.

판정 로직은 `rules/doc_check.py`(엔진 단건 검사 재사용)에, 판독은 `ocr.read_document`의 판독 계층(fixture[서버에서 꺼짐] →
전북AI[설정 시] → LocalOcr → PdfText → 상용 스텁)에 맡긴다. 판독은 `ocr_gate`의 판독 차례·격리된 작업 프로세스
(`isolated_reader`)에서 돌고, 저장은 업로드 저널(`upload_journal`)과 신청 쓰기 순서(`application_writes`) 안에서 한다.
여기서는 파일을 받아 저장하고 둘을 이어붙이는 일만 한다.
"""

import re
import logging
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import select

from ..document_version import require_document_version
from ..models import transactional_write, async_session_transaction, stage_file_deletion
from ..application_writes import serialized_application_write
from .. import ocr_gate, upload_journal
from ..models import _session_bind
from ..upload_assessment import assess_nhis_identity, assess_upload
from ..models import UNASSIGNED_SLOT, Application, Document, SubsidyItem, get_session, session_transaction, STATUS_DRAFT
from ..ocr import isolated_reader, read_document, split_pdf_pages
from ..rules.identity import identity_of
from ..ocr.base import OcrResult
from engine_v2.pipeline.privacy import mask_data
from ..rules.doc_check import check_document
from ..rules.doc_types import DocType
from ..rules.criteria import for_application, read_criteria
from ..rules.programs import get_program
from .intake import public_period
from .review import rejudge_submitted, resubmission_for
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


def _requirement_dict(req: DocRequirement, uploaded: list[Document]) -> dict[str, Any]:
    mine = [d for d in uploaded if d.slot_key == req.slot_key]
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
        "check_declared_date": req.check_declared_date,
        "date_basis": req.date_basis,
        "date_basis_label": {"issue_date": "발급일", "payment_date": "결제일", "interview_date": "면접일", "exam_date": "응시일", "none": "없음"}.get(req.date_basis, "발급일"),
        "min_issue_date": req.min_issue_date.isoformat() if req.min_issue_date else None,
        "max_issue_date": req.max_issue_date.isoformat() if req.max_issue_date else None,
        "issue_rule_label": req.notes[0] if req.notes else "날짜 기준 없음",
        "issuer": req.issuer,
        "issuer_url": req.issuer_url,
        "notes": req.notes,
        "warnings": req.warnings,
        "alternatives": req.alternatives,
        "accept": req.accept,
        "documents": [_document_dict(d) for d in mine],
    }


def _checklist_response(app: Application) -> dict[str, Any]:
    checklist = _checklist(app)
    program = get_program(app.program_code)
    criteria_version = for_application(app)
    criteria = read_criteria(criteria_version)
    uploaded = _list_documents(app.id or 0)
    items = [_requirement_dict(r, uploaded) for r in checklist]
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
            **public_period(program.code, criteria),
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
        # Preserve response shape without exposing internal verdict thresholds.
        "assumption_notes": [],
    }


@router.get("/{application_id}/required-documents")
def required_documents(application_id: int) -> dict[str, Any]:
    """저장된 근로유형 기준의 맞춤 체크리스트 (R3.2)."""
    return _checklist_response(_load(application_id))


@router.put("/{application_id}/doc-context")
@transactional_write
def set_doc_context(application_id: int, body: DocContextRequest) -> dict[str, Any]:
    """근로유형 등을 저장하고, 바뀐 체크리스트를 바로 돌려준다."""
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
        # Partial client updates preserve other independent choices.
        if not body.paper_forms:
            new_context["paper_forms"] = old.get("paper_forms", {})
        app.doc_context_json = new_context
        app.updated_at = datetime.now()
        s.add(app)
        s.commit()
        s.refresh(app)
        return _checklist_response(app)


#: 업로드 본문을 옮겨 적는 조각 크기.
_UPLOAD_CHUNK_BYTES = 1024 * 1024


async def _receive_upload(file: UploadFile) -> Path:
    """업로드 본문을 조각 단위로 신청 저장소 **밖**의 임시 파일에 받는다 (11-27 자원 보호).

    전에는 `await file.read()`로 파일 전체를 메모리에 올렸다(크기 제한 없는 계약은 그대로 둔다: 프런트는 20MB부터
    '시간이 더 걸릴 수 있다'고만 알린다). 본문을 기다리는 동안 신청이 제출될 수 있으므로 저장소에는 아직 아무것도 만들지
    않는다 — 호출하는 쪽이 초안 상태를 다시 확인한 뒤 `_place_upload`로 옮긴다(제출된 신청의 저장소 불변).
    """
    import os
    import tempfile

    # 11-28: 이름에 이 서버 프로세스의 id를 넣는다. 강제 종료로 남으면 다음 기동의 복구가 주인을 확인하고 지운다.
    descriptor, name = tempfile.mkstemp(prefix=upload_journal.staged_prefix(STORAGE))
    staged = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as out:
            while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
                out.write(chunk)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _place_upload(staged: Path, path: Path) -> None:
    """임시 파일을 저장 위치로 옮겨 적고 임시 파일을 지운다 (기다림 없음: 초안 확인과 저장 사이에 다른 요청이 끼지 않는다)."""
    import shutil

    try:
        with staged.open("rb") as source, path.open("wb") as out:
            shutil.copyfileobj(source, out, _UPLOAD_CHUNK_BYTES)
    finally:
        staged.unlink(missing_ok=True)


async def _store_upload(file: UploadFile, path: Path) -> None:
    """업로드 파일을 조각 단위로 `path`에 바로 옮겨 적는다 (저장 위치를 이미 만든 흐름용)."""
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
        **({"payment_retry_note": ocr.payment_retry_note} if ocr.payment_retry_note else {}),
        "classification_evidence": ocr.classification_evidence,
        "classification_confidence": ocr.classification_confidence,
        "elapsed_ms": ocr.elapsed_ms,
    })


def _require_draft(application_id: int) -> Application:
    # Read the current row, not an Application detached before lock acquisition.
    app = _load(application_id)
    if app.status != STATUS_DRAFT:
        raise HTTPException(409, "제출한 신청서의 서류는 변경하거나 삭제할 수 없습니다.")
    return app


def _require_writable(application_id: int) -> Application:
    """단일 칸 업로드 경로 전용. 작성 중이면 ``_require_draft``와 같다.

    제출한 신청은 신청 기간 안 다시 올리기가 열려 있을 때만 통과한다(rules/resubmission.py: 켠 기간이 진행 중·제출 상태·
    담당자 판단 전·보완 요청 없음). 삭제·병합 업로드·근로유형·서식·동의는 계속 ``_require_draft``다.
    매번 지금 행을 다시 읽으므로 판독을 기다리는 사이 마감되거나 담당자가 판단하면 저장 직전 확인에서 409가 된다.
    """
    app = _load(application_id)
    if app.status != STATUS_DRAFT and not resubmission_for(app)["open"]:
        raise HTTPException(409, "제출한 신청서의 서류는 변경하거나 삭제할 수 없습니다.")
    return app


@serialized_application_write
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
) -> Document:
    _require_writable(app.id or 0)
    row = build_document(app, req, slot_key, path, ocr, declared, findings, status,
                         page_index=page_index, source_file_path=source_file_path)
    with get_session() as s:
        s.add(row)
        s.commit()
        s.refresh(row)
        return row


def build_document(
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
) -> Document:
    return Document(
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


@serialized_application_write
@transactional_write
def _refresh_nhis_identity(application_id: int, app: Application, checklist: list[DocRequirement]) -> None:
    """건강보험 납부·자격확인서는 짝 서류가 도착할 때마다 함께 다시 대조한다."""
    _require_writable(application_id)
    refresh_insurance_pair(application_id, app, checklist)


def refresh_insurance_pair(application_id: int, app: Application, checklist: list[DocRequirement]) -> None:
    """호출자가 쓰기 권한을 확인하고 트랜잭션 안에서 새 서류를 모두 저장한 뒤 실행한다."""
    all_rows = _list_documents(application_id)
    for row, result in assess_nhis_identity(identity_of(app.identity_json), checklist, all_rows):
        with get_session() as session:
            saved = session.get(Document, row.id)
            if saved is not None:
                saved.stage1_status = result.status
                saved.findings_json = mask_data([finding.as_dict() for finding in result.findings])
                session.add(saved)
                session.commit()


@serialized_application_write
@transactional_write
def _replace_existing(application_id: int, slot_key: str, *, keep: int | None = None) -> None:
    """같은 슬롯에 다시 올리면 이전 것을 지운다. 재업로드가 기본 동선이다.

    ``keep``: 방금 넣은 새 행(지우지 않는다). 11-29: 새 행을 **먼저** 넣고 이전 행을 지운다. 이전 행을 먼저 지우면 SQLite가
    그 번호를 새 행에 다시 준다(가장 큰 번호의 행을 지운 경우) — 신청 화면은 '칸의 문서 번호가 바뀌었는가'로 응답을 놓친
    업로드가 저장됐는지 판단하고 미리 본 파일을 문서 번호로 묶으므로, 교체된 서류는 반드시 새 번호여야 한다.
    시험: tests/test_upload_replacement_ids.py (CI 필수).
    """
    _require_writable(application_id)
    with get_session() as s:
        query = select(Document).where(Document.application_id == application_id).where(Document.slot_key == slot_key)
        if keep is not None:
            query = query.where(Document.id != keep)
        for old in s.exec(query).all():
            s.delete(old)
        s.commit()


@router.post("/{application_id}/documents")
@serialized_application_write
async def upload_document(
    application_id: int,
    file: UploadFile = File(...),
    slot_key: str = Form(AUTO_SLOT),
    declared_issue_date: str | None = Form(None),
    request: Request = None,
) -> dict[str, Any]:
    """파일 1개를 받아 즉시 1단계 판정을 돌려준다 (R2.1).

    자동 분류 업로드는 지원하지 않으므로 서류 종류에 맞는 슬롯을 명시해야 한다.
    ``request``: 서버가 넣는다. 요청을 보낸 쪽이 연결을 끊으면 처리를 취소하는 데만 쓴다(직접 부르는 도구는 None).
    """
    if not slot_key or slot_key == AUTO_SLOT:
        raise HTTPException(
            400,
            "자동 서류 분류 업로드는 현재 지원하지 않습니다. 서류 종류에 맞는 업로드 항목을 선택해 다시 제출해 주세요.",
        )

    app = _load(application_id)
    checklist = _checklist(app)

    suffix = Path(file.filename or "").suffix.lstrip(".").lower()
    if suffix not in ACCEPTED_FORMATS:
        raise HTTPException(
            400,
            f"pdf, jpg, png 파일만 올릴 수 있습니다. (올리신 형식: {suffix or '알 수 없음'})",
        )

    target_slot = slot_key
    req = find_slot(checklist, target_slot)
    if req is None or not req.upload:
        raise HTTPException(400, f"업로드 대상이 아닌 슬롯입니다: {target_slot}")

    _require_writable(application_id)
    declared = _parse_date(declared_issue_date)
    # 11-28: 판독 자리를 먼저 잡는다. 판독 대기열이 가득하면 본문을 옮기거나 저장소에 쓰기 전에 503으로 거절한다.
    with ocr_gate.reserve() as reading:
        # 11-28: 신청자가 연결을 끊었을 때 아직 판독을 시작하지 않았으면 이 업로드를 취소한다(읽지 않고, 저장하지 않는다).
        # 이미 시작한 판독은 끝까지 읽고 저장한다(ocr_gate.unless_disconnected).
        return await ocr_gate.unless_disconnected(
            request, _assess_and_save(application_id, app, checklist, req, file, declared, reading), reading)


async def _assess_and_save(
    application_id: int,
    app: Application,
    checklist: list[DocRequirement],
    req: DocRequirement,
    file: UploadFile,
    declared: date | None,
    reading: ocr_gate.OcrTicket,
) -> dict[str, Any]:
    """본문을 받아 저장소에 두고, 판독·판정(작업 스레드)한 뒤 초안 상태를 다시 확인해 한 번에 저장한다."""
    # Keep the original basename (officer display; fixture keys in synthetic tests only — fixture OCR is off in the
    # server), but stage each version in a unique directory so existing bytes are never overwritten.
    staged = await _receive_upload(file)
    pending = None
    try:
        _require_writable(application_id)
        dest_dir = DOCUMENTS / app.application_no / req.slot_key / uuid4().hex
        name = _safe_name(file.filename or "upload")
        # 11-28: 저장소에 무엇이든 만들기 전에 저널 항목을 남긴다. 저장 전에 서버가 강제 종료되면 다음 기동이 이 항목을
        # 근거로 행 없는 파일을 지운다(upload_journal, 초안 신청만). 항목은 행 커밋 **직전**(같은 트랜잭션의 마지막 일, 아래 settle)
        # 또는 저장하지 못했을 때의 정리(discard) 뒤에 없어진다 — 커밋 뒤로 옮기지 않는다(upload_journal.settle 설명).
        pending = upload_journal.begin(STORAGE, application_id=application_id, application_no=app.application_no,
                                       slot_key=req.slot_key, directory=dest_dir, name=name)
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = pending.path
    except BaseException:
        staged.unlink(missing_ok=True)
        if pending is not None:
            upload_journal.discard(pending)
        raise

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

    committed = False
    try:
        _place_upload(staged, path)
        prepared_inputs = app.model_dump()
        with get_session() as session:
            prepared_items = [item.model_dump() for item in session.exec(
                select(SubsidyItem).where(SubsidyItem.application_id == application_id)
                .order_by(SubsidyItem.id)).all()]
        # 11-28: 판독·판정은 이벤트 루프가 아니라 판독 작업 스레드에서 돈다(ocr_gate: 프로세스당 한 건씩, 대기 상한).
        # 기다리는 동안 다른 요청이 처리되므로, 아래에서 초안 상태와 입력값을 지금까지처럼 다시 확인한 뒤 저장한다.
        # 쓰기 예약을 쥔 채 읽는 것은 ocr_gate.inline_reads()를 켠 단일 스레드 명령줄 도구(합성 시드)뿐이다.
        if _session_bind.get() is not None and not ocr_gate.reads_inline():
            raise RuntimeError("document reads must be dispatched outside the SQLite writer reservation")
        # 원본을 디스크에 내리는 일(행 커밋보다 먼저)도 판독 스레드에서 한다: 이벤트 루프가 파일 크기만큼 멈추지 않는다.
        ocr, result = await reading.run(
            upload_journal.durably, path, DOCUMENTS, assess_upload,
            path, req,
            identity=identity_of(app.identity_json),
            declared=declared,
            checklist=checklist,
            uploaded_loader=lambda: _list_documents(application_id),
            paper_admin_consent=bool(((app.doc_context_json or {}).get("paper_forms") or {}).get("서식5")),
            receipt_amount_loader=receipt_amount_loader,
            # 11-28: 올린 파일을 여는 판독은 격리된 작업 프로세스에서 돈다(서버가 켰을 때). 판정·DB 조회는 이 프로세스.
            reader=isolated_reader(read_document),
        )

        async with async_session_transaction():
            current = _require_writable(application_id)
            with get_session() as session:
                current_items = [item.model_dump() for item in session.exec(
                    select(SubsidyItem).where(SubsidyItem.application_id == application_id)
                    .order_by(SubsidyItem.id)).all()]
            if current.model_dump() != prepared_inputs or current_items != prepared_items:
                raise HTTPException(409, "신청 내용이 바뀌었습니다. 서류를 다시 업로드해 주세요.")
            app = current
            _require_writable(application_id)
            # 새 행을 먼저 넣고 같은 칸의 이전 행을 지운다(교체된 서류가 이전 서류의 번호를 다시 받지 않게: _replace_existing).
            row = _save_row(
                app,
                req,
                req.slot_key,
                path,
                ocr,
                declared,
                [f.as_dict() for f in result.findings],
                result.status,
            )
            _replace_existing(application_id, req.slot_key, keep=row.id)
            if req.doc_type in (DocType.NHIS_PAYMENT, DocType.NHIS_QUALIFICATION) or ocr.detected_doc_type in (
                DocType.NHIS_PAYMENT, DocType.NHIS_QUALIFICATION,
            ):
                _refresh_nhis_identity(application_id, app, checklist)
                row = next((d for d in _list_documents(application_id) if d.id == row.id), row)
            if app.status != STATUS_DRAFT:
                # 신청 기간 안 다시 올리기(묶음 A4): 새 서류가 최종 서류다. 같은 트랜잭션에서 신청 단위 판정을 다시 계산한다.
                rejudge_submitted(application_id)
            response = _document_dict(row)
            # 커밋 직전의 마지막 일: 저널 항목을 없앤다. '항목이 남아 있다 = 행이 커밋된 적 없다'가 항상 참이 되게 한다
            # (커밋 뒤에 없애면, 그 사이에 죽은 업로드가 다른 서버 프로세스에서 교체된 뒤 복구가 이전 원본을 지울 수 있다).
            upload_journal.settle(pending)
        committed = True
        return response
    finally:
        if not committed:
            # 취소된 요청의 판독이 아직 돌고 있으면 그 판독이 끝난(중단된) 뒤에 지운다(읽는 중인 파일을 지우지 않는다).
            reading.after_read(lambda: upload_journal.discard(pending))


@serialized_application_write
async def _upload_merged(
    app: Application, checklist: list[DocRequirement], file: UploadFile
) -> dict[str, Any]:
    """병합 PDF를 페이지 단위로 쪼개 슬롯에 자동 배정한다 (R3.5).

    공고문은 "1개의 파일로 압축하여 올려야 함"을 요구한다. 기존 방식대로 합쳐
    올린 신청자도 그대로 받되, 페이지별 판별 결과로 슬롯을 채운다. 배정되지 않은
    페이지만 신청자에게 되묻는다.

    지금은 이 함수를 부르는 경로가 없다(자동·병합 업로드는 처리 전에 거절한다: test_auto_upload_rejection). 다시 연결하려면
    먼저 판독 차례·격리(ocr_gate — 이 함수는 split_pdf_pages·read_document를 직접 부른다), 업로드 저널, 교체 때 새 행 먼저 넣기
    (_replace_existing(keep=…))를 갖춘다.
    """
    _require_draft(app.id or 0)
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "여러 서류를 한 파일로 올리는 기능은 pdf만 지원합니다.")

    base = DOCUMENTS / app.application_no / "_merged"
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
        result = check_document(req, ocr, None, "pdf", identity_of(app.identity_json))
        _replace_existing(app.id or 0, req.slot_key)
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
@serialized_application_write
def delete_document(application_id: int, document_id: int, request: Request = None) -> dict[str, str]:
    """재업로드를 위한 삭제. 파일도 같이 지운다."""
    app = _require_draft(application_id)
    checklist = _checklist(app)
    nhis_types = {str(DocType.NHIS_PAYMENT), str(DocType.NHIS_QUALIFICATION)}
    refresh_nhis = False
    target = None
    staged = None
    journal = None
    try:
        with session_transaction():
            app = _require_draft(application_id)
            checklist = _checklist(app)
            with get_session() as s:
                row = s.get(Document, document_id)
                if row is None or row.application_id != application_id:
                    raise HTTPException(404, "서류를 찾을 수 없습니다.")
                require_document_version(row, request.headers.get("if-match") if request is not None else None)
                refresh_nhis = row.doc_type in nhis_types or row.expected_doc_type in nhis_types
                target = STORAGE.parent / row.file_path
                if target.exists():
                    staged = target.with_name(target.name + ".deleting-" + uuid4().hex)
                    # 11-28: 이름을 바꾸기 전에 삭제 저널 항목을 남긴다. 커밋 전후 어느 시점에 서버가 강제 종료돼도 다음
                    # 기동이 이 항목과 행의 유무로 되돌리거나(행 있음) 남은 파일을 지운다(행 없음).
                    if target.is_relative_to(DOCUMENTS):
                        journal = upload_journal.begin_delete(STORAGE, application_id=application_id,
                                                              application_no=app.application_no, original=target, staged=staged)
                    stage_file_deletion(target, staged)
                s.delete(row)
                s.commit()
            if refresh_nhis:
                _refresh_nhis_identity(application_id, app, checklist)
    except BaseException:
        if staged is not None and staged.exists():
            staged.rename(target)
        upload_journal.end_delete(journal)
        raise
    if staged is not None:
        try:
            staged.unlink(missing_ok=True)
        except OSError:
            # The logical deletion has committed. Retain the tombstone for
            # operational cleanup; do not turn a committed delete into a 500.
            logging.getLogger(__name__).warning("문서 삭제 후 임시 파일 정리를 완료하지 못했습니다.")
            return {"deleted": str(document_id)}  # 저널 항목을 남겨 둔다: 다음 기동의 복구가 남은 파일을 지운다
    upload_journal.end_delete(journal)
    return {"deleted": str(document_id)}
