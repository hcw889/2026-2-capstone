"""신청자 본인의 보완 일괄 제출과 담당자의 보완 원본 열람."""

from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from sqlmodel import select

from ..models import (Application, CANCELLED_OFFICER_MESSAGE, Review, STATUS_CANCELLED, STATUS_REVIEWING, STATUS_SUBMITTED,
                      SupplementFile, get_session, transactional_write)
from ..receipt_review import validate_original
from ..review_revision import update_review
from ..rules.programs import JOB_PACKAGE
from ..rules.supplement import MAX_TARGETS, STATE_OPEN, supplement_state

router = APIRouter(tags=["supplements"])
MEDIA = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}
MIB = 1024 * 1024


def _open_request(session, application_id: int, requested_at: str, keys: list[str]) -> Review:
    app = session.get(Application, application_id)
    review = session.exec(select(Review).where(Review.application_id == application_id)).first()
    if (not app or app.program_code != JOB_PACKAGE or app.status not in (STATUS_SUBMITTED, STATUS_REVIEWING)
            or supplement_state(review, datetime.now()) != STATE_OPEN
            or requested_at != review.supplement_requested_at.isoformat(timespec="microseconds")):
        raise HTTPException(409, "현재 제출 가능한 보완 요청이 없습니다. 마이페이지를 새로고침해 주세요.")
    if sorted(keys) != sorted(row["slot_key"] for row in review.supplement_targets_json):
        raise HTTPException(400, "요청받은 서류를 각각 한 번씩 모두 올려 주세요.")
    return review


@transactional_write
def _save(application_id: int, requested_at: str, originals: dict[str, SupplementFile]):
    with get_session() as session:
        review = _open_request(session, application_id, requested_at, list(originals))
        targets = [{**row, "file_id": originals[row["slot_key"]].id} for row in review.supplement_targets_json]
        update_review(session, application_id, review.revision, supplement_targets_json=targets,
                      supplement_submitted_at=datetime.now())
        session.add_all(originals.values())
        session.commit()


@router.post("/api/applications/{application_id}/supplement")
def submit_supplement(application_id: int, requested_at: str = Form(...),
                      slot_keys: list[str] = Form(...), files: list[UploadFile] = File(...)):
    if len(slot_keys) != len(files) or not 1 <= len(files) <= MAX_TARGETS:
        raise HTTPException(400, "보완 대상 서류와 파일 수를 확인해 주세요.")
    with get_session() as session:
        _open_request(session, application_id, requested_at, slot_keys)
    # 파일 검사는 쓰기 잠금 밖에서 진행하고, 저장 직전에 요청과 기한을 다시 확인한다.
    originals = {}
    total = 0
    for key, upload in zip(slot_keys, files):
        kind = Path(upload.filename or "").suffix.lower().lstrip(".")
        if kind not in MEDIA:
            raise HTTPException(400, "PDF·JPG·PNG 파일을 올려 주세요.")
        payload = upload.file.read(20 * MIB + 1)
        total += len(payload)
        if len(payload) > 20 * MIB or total > 50 * MIB:
            raise HTTPException(413, "서류당 20MB, 전체 50MB 이내로 올려 주세요.")
        with NamedTemporaryFile(suffix=f".{kind}") as temp:
            temp.write(payload)
            temp.flush()
            try:
                validate_original(Path(temp.name))
            except HTTPException as exc:
                raise HTTPException(400, "보완 서류는 암호가 없는 정상적인 PDF·JPG·PNG 파일로 올려 주세요.") from exc
        originals[key] = SupplementFile(id=uuid4().hex, application_id=application_id, slot_key=key,
                                        media_type=MEDIA[kind], payload=payload)
    _save(application_id, requested_at, originals)
    return {"state": "submitted"}


@router.get("/api/officer/applications/{application_id}/supplement-files/{document_id}")
def view_supplement(application_id: int, document_id: str):
    with get_session() as session:
        app = session.get(Application, application_id)
        if app is not None and app.status == STATUS_CANCELLED:
            raise HTTPException(404, CANCELLED_OFFICER_MESSAGE, headers={"Cache-Control": "private, no-store"})
        original = session.get(SupplementFile, document_id)
        if not original or original.application_id != application_id:
            raise HTTPException(404, "보완 서류를 찾지 못했습니다.")
        return Response(original.payload, media_type=original.media_type, headers={
            "Content-Disposition": "inline", "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })
