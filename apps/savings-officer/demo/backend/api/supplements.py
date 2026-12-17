"""신청자 본인의 보완 일괄 제출과 담당자의 보완 원본 열람."""

from datetime import datetime
from pathlib import Path
import pymupdf
from uuid import uuid4

from fastapi.responses import FileResponse
from ..document_version import document_version
from .files import _resolve

from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from sqlmodel import select

from .. import upload_journal
from ..application_writes import serialized_application_write
from ..models import async_session_transaction
from ..rules.supplement import message_request
from ..rules.required_docs import upload_slots
from . import supplement_edits
from .common import checklist_for, list_documents
from .documents import _parse_date
from ..models import Application, Review, STATUS_REVIEWING, STATUS_SUBMITTED, SUBMITTED_STATUSES, SupplementFile, get_session, transactional_write
from ..rules.criteria import supplement_for_application
from ..review_revision import update_review
from ..rules.programs import DOUBLE_SAVINGS
from ..rules.supplement import MAX_TARGETS, STATE_OPEN, TRIGGER_OFFICER, stored_targets, supplement_state

router = APIRouter(tags=["supplements"])
MEDIA = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}
MIB = 1024 * 1024


def _validate_original(payload: bytes, kind: str) -> None:
    """판독이나 재채점 없이 담당자가 열 수 있는 원본인지 확인한다."""
    signature = {"pdf": b"%PDF-", "jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}
    try:
        if not payload.startswith(signature["jpg" if kind == "jpeg" else kind]):
            raise ValueError
        with pymupdf.open(stream=payload, filetype=kind) as doc:
            if doc.needs_pass or doc.page_count < 1 or (kind == "pdf") != doc.is_pdf:
                raise ValueError
            for page in doc:
                if page.rect.is_empty or page.rect.is_infinite:
                    raise ValueError
    except Exception as exc:
        raise HTTPException(400, "보완 서류는 암호가 없는 정상적인 PDF·JPG·PNG 파일로 올려 주세요.") from exc


def _open_request(session, application_id: int, requested_at: str, keys: list[str]) -> Review:
    app = session.get(Application, application_id)
    review = session.exec(select(Review).where(Review.application_id == application_id)).first()
    if (not app or app.program_code != DOUBLE_SAVINGS or app.status not in (STATUS_SUBMITTED, STATUS_REVIEWING)
            or supplement_state(review, datetime.now()) != STATE_OPEN
            or requested_at != review.supplement_requested_at.isoformat(timespec="microseconds")):
        raise HTTPException(409, "현재 제출 가능한 보완 요청이 없습니다. 마이페이지를 새로고침해 주세요.")
    policy = supplement_for_application(app)
    if not policy["allowed"] or policy["trigger"] != TRIGGER_OFFICER:
        raise HTTPException(409, "이 신청은 보완 제출 대상이 아닙니다.")
    if message_request(review.supplement_targets_json):
        allowed = {slot.slot_key for slot in upload_slots(checklist_for(app))}
        if len(set(keys)) != len(keys) or not set(keys) <= allowed:
            raise HTTPException(400, "이 신청의 서류만 한 칸에 한 번씩 올려 주세요.")
    elif len(set(keys)) != len(keys) or sorted(keys) != sorted(row["slot_key"] for row in stored_targets(review)):
        raise HTTPException(400, "요청받은 서류를 각각 한 번씩 모두 올려 주세요.")
    return review


@transactional_write
def _save(application_id: int, requested_at: str, originals: dict[str, SupplementFile]):
    with get_session() as session:
        review = _open_request(session, application_id, requested_at, list(originals))
        targets = [{**row, "file_id": originals[row["slot_key"]].id} for row in stored_targets(review)]
        update_review(session, application_id, review.revision, supplement_targets_json=targets,
                      supplement_submitted_at=datetime.now())
        session.add_all(originals.values())
        session.commit()


@router.post("/api/applications/{application_id}/supplement")
@serialized_application_write
async def submit_supplement(application_id: int, requested_at: str = Form(...),
                            slot_keys: list[str] = Form(default=[]), files: list[UploadFile] = File(default=[]),
                            form_changes: str = Form("{}"), issue_dates: list[str] = Form(default=[])):
    if len(slot_keys) != len(files) or (issue_dates and len(issue_dates) != len(files)):
        raise HTTPException(400, "보완 대상 서류와 파일 수를 확인해 주세요.")
    with get_session() as session:
        current = _open_request(session, application_id, requested_at, slot_keys)
        flexible = message_request(current.supplement_targets_json) is not None
        app = session.get(Application, application_id)
        checklist = checklist_for(app)
        revision = current.revision
    if not flexible and (form_changes != "{}" or not 1 <= len(files) <= MAX_TARGETS):
        raise HTTPException(400, "기존 요청은 지정된 서류만 제출할 수 있습니다.")
    patch = supplement_edits.parse_patch(form_changes)
    if patch:
        supplement_edits.edited_form(app, patch)
    originals = {}
    total = 0
    for key, upload in zip(slot_keys, files):
        kind = Path(upload.filename or "").suffix.lower().lstrip(".")
        if kind not in MEDIA:
            raise HTTPException(400, "PDF·JPG·PNG 파일을 올려 주세요.")
        payload = await upload.read(20 * MIB + 1)
        total += len(payload)
        if len(payload) > 20 * MIB or total > 50 * MIB:
            raise HTTPException(413, "서류당 20MB, 전체 50MB 이내로 올려 주세요.")
        await run_in_threadpool(_validate_original, payload, kind)
        if flexible:
            await upload.seek(0)
        else:
            originals[key] = SupplementFile(id=uuid4().hex, application_id=application_id, slot_key=key,
                                            media_type=MEDIA[kind], payload=payload)
    if not flexible:
        await run_in_threadpool(_save, application_id, requested_at, originals)
        return {"state": "submitted"}

    slots = {slot.slot_key: slot for slot in upload_slots(checklist)}
    pending = []
    replacements = {}
    try:
        for i, (key, upload) in enumerate(zip(slot_keys, files)):
            declared = _parse_date(issue_dates[i]) if issue_dates else None
            if slots[key].check_declared_date and not declared:
                raise HTTPException(400, f"{slots[key].label}의 날짜를 입력해 주세요.")
            replacements[key] = await supplement_edits.prepare_document(
                app, checklist, slots[key], upload, declared, pending)
        async with async_session_transaction():
            with get_session() as session:
                current = _open_request(session, application_id, requested_at, slot_keys)
                latest = session.get(Application, application_id)
                if revision != current.revision or latest.model_dump() != app.model_dump():
                    raise HTTPException(409, "신청 내용이 변경되었습니다. 마이페이지를 새로고침해 주세요.")
                supplement_edits.save_edits(session, latest, current, patch, replacements)
                for item in pending:
                    upload_journal.settle(item)
    except BaseException:
        for item in pending:
            upload_journal.discard(item)
        raise
    return {"state": "submitted"}


@router.get("/api/officer/applications/{application_id}/supplement-files/{document_id}")
def view_supplement(application_id: int, document_id: str):
    with get_session() as session:
        app = session.get(Application, application_id)
        if app is None or app.status not in SUBMITTED_STATUSES:
            # 신청자가 취소한 신청은 담당자 화면에서 숨긴다(api/officer.py의 _require_visible과 같은 규칙).
            raise HTTPException(404, "보완 서류를 찾지 못했습니다.")
        if len(document_id) == 64:
            review = session.exec(select(Review).where(Review.application_id == application_id)).first()
            if review:
                return _comparison_file(review, document_id)
        original = session.get(SupplementFile, document_id)
        if not original or original.application_id != application_id:
            raise HTTPException(404, "보완 서류를 찾지 못했습니다.")
        return Response(original.payload, media_type=original.media_type, headers={
            "Content-Disposition": "inline", "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })


def _comparison_file(review: Review, version: str) -> FileResponse:
    """숫자 ID가 재사용돼도 다른 신청이나 다음 보완의 파일을 가리키지 않게 한다."""
    records = [review.supplement_targets_json]
    records.extend(item.get("targets") for item in review.supplement_history_json or [] if isinstance(item, dict))
    for rows in records:
        record = message_request(rows)
        for doc in (record or {}).get("prior_documents", []):
            if doc.get("application_id") == review.application_id and doc.get("version") == version:
                return _original_response(doc["file_path"], doc["file_format"])
    for row in list_documents(review.application_id):
        if document_version(row) == version:
            return _original_response(row.file_path, row.file_format)
    raise HTTPException(404, "보완 서류를 찾지 못했습니다.")


def _original_response(path: str, kind: str) -> FileResponse:
    if kind not in MEDIA:
        raise HTTPException(404, "원본을 열 수 없습니다.")
    return FileResponse(_resolve(path), media_type=MEDIA[kind], headers={
        "Content-Disposition": "inline", "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })
