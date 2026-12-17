"""메시지 보완 전용 변경분 검증. 일반 신청서·업로드의 제출 후 잠금은 그대로 둔다."""
import json
from datetime import date, datetime
from uuid import uuid4

from fastapi import HTTPException

from .. import ocr_gate, officer_scores, upload_journal
from ..document_version import document_version
from ..forms import coords
from ..models import Application, Document
from ..officer_form_view import FORM1_GROUPS, application_form_view
from ..review_revision import update_review
from ..rules.facts import parse_ymd
from ..rules.identity import identity_of
from ..rules.required_docs import upload_slots
from . import documents, review
from .applications import _normalize_form_values, _validate_period_dates, _ymd
from .common import checklist_for, list_documents

EDITABLE = {key for _, _, fields in FORM1_GROUPS for key, _ in fields} - {
    "name", "birth", "mobile", "bankbookFileName",
} | {"householdSizeCount"}


def parse_patch(raw: str) -> dict:
    try:
        patch = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(400, "신청서 변경 내용을 확인해 주세요.") from None
    if not isinstance(patch, dict) or set(patch) - EDITABLE:
        raise HTTPException(400, "수정할 수 없는 신청 항목입니다.")
    spec = coords.load("서식1")
    if patch and not spec:
        raise HTTPException(503, "신청서 양식을 확인할 수 없습니다.")
    for key, value in patch.items():
        options = {field.split(".", 1)[1] for field in spec.fields if field.startswith(key + ".")}
        if key == "referralPaths":
            if not isinstance(value, list) or any(not isinstance(v, str) or v not in options for v in value):
                raise HTTPException(400, "알게 된 경로를 확인해 주세요.")
            patch[key] = list(dict.fromkeys(value))
            continue
        if not isinstance(value, str) or len(value) > 300:
            raise HTTPException(400, "신청서 항목별로 300자 이내로 입력해 주세요.")
        value = value.strip()
        if options and value and value not in options:
            raise HTTPException(400, "신청서 선택 항목을 확인해 주세요.")
        if key in ("transferIn", "employedAt"):
            try:
                patch[key] = _ymd(date.fromisoformat(value))
            except ValueError:
                raise HTTPException(400, "전입일과 현 직장 입사일을 확인해 주세요.") from None
        else:
            patch[key] = value
    return _normalize_form_values(patch)


def edited_form(app: Application, patch: dict) -> dict:
    _validate_period_dates(patch, parse_ymd((app.identity_json or {}).get("birth")))
    form = {**(app.form1_json or {}), **patch}
    if "householdSize" in patch or "householdSizeCount" in patch:
        if form.get("householdSize") == "10인 이상":
            count = str(form.get("householdSizeCount") or "")
            if len(count) != 2 or not count.isdecimal() or int(count) < 10:
                raise HTTPException(400, "10인 이상 가구의 인원 수를 확인해 주세요.")
        else:
            form.pop("householdSizeCount", None)
    return form


def form_changes(before, after):
    def rows(values):
        return [(group["label"] + " · " + row["label"], row["value"])
                for group in application_form_view(values) for row in group["rows"]]
    return [{"label": label, "before": old, "after": new}
            for (label, old), (_, new) in zip(rows(before), rows(after)) if old != new]


async def prepare_document(app, checklist, req, upload, declared, pending):
    """저장 예약 밖에서 원본을 읽는다. 다음 파일 실패 시 앞 파일도 호출자가 폐기한다."""
    directory = documents.DOCUMENTS / app.application_no / req.slot_key / uuid4().hex
    with ocr_gate.reserve() as ticket:
        item = upload_journal.begin(documents.STORAGE, application_id=app.id, application_no=app.application_no,
                                    slot_key=req.slot_key, directory=directory, name=documents._safe_name(upload.filename))
        try:
            directory.mkdir(parents=True, exist_ok=True)
            documents._place_upload(await documents._receive_upload(upload), item.path)
            ocr, result = await ticket.run(
                upload_journal.durably, item.path, documents.DOCUMENTS, documents.assess_upload,
                item.path, req, declared=declared, checklist=checklist, identity=identity_of(app.identity_json),
                uploaded_loader=lambda: list_documents(app.id),
                paper_admin_consent=bool(((app.doc_context_json or {}).get("paper_forms") or {}).get("서식5")),
                reader=documents.isolated_reader(documents.read_document),
            )
            row = documents.build_document(app, req, req.slot_key, item.path, ocr, declared,
                                           [f.as_dict() for f in result.findings], result.status)
        except BaseException:
            ticket.after_read(lambda: upload_journal.discard(item))
            raise
        pending.append(item)
        return row


def _comparison_link(row: Document) -> str:
    return f"/api/officer/applications/{row.application_id}/supplement-files/{document_version(row)}"


def _summary(status, score):
    return {"status": status, "score": score}


def save_edits(session, app, current, patch, replacements):
    """호출자가 열린 요청과 기한을 재확인한 쓰기 트랜잭션에서 한 번만 재심사한다."""
    form = edited_form(app, patch)
    changes = form_changes(app.form1_json, form)
    if not changes and not replacements:
        raise HTTPException(400, "신청서를 수정하거나 서류를 선택해 주세요.")
    before = {field: getattr(current, field) for field in review.REJUDGED_FIELDS}
    record = {**current.supplement_targets_json[0], "changes": changes,
              "previous": _summary(current.final_status, current.total_score),
              "prior_review": before, "prior_documents": []}
    form_changed = bool(changes)
    if form_changed:
        record["prior_form"] = app.form1_json
        app.form1_json = form
    app.updated_at = datetime.now()
    session.add(app)
    checklist = checklist_for(app)
    slots = {req.slot_key: req for req in upload_slots(checklist)}
    if replacements:
        old = [doc for doc in list_documents(app.id) if doc.slot_key in replacements]
        session.add_all(replacements.values())
        session.flush()  # 새 문서 번호를 발급한 뒤 이전 행을 보관한다.
        for doc in old:
            record["prior_documents"].append({**doc.model_dump(mode="json"), "version": document_version(doc)})
            session.delete(session.get(Document, doc.id))
        for key, doc in replacements.items():
            previous = [_comparison_link(d) for d in old if d.slot_key == key]
            changes.append({"label": slots[key].label, "before": "기존 서류" if previous else "미제출",
                            "after": "보완 서류", "before_urls": previous, "after_url": _comparison_link(doc)})
    session.flush()
    if any(slots[key].doc_type in (documents.DocType.NHIS_PAYMENT, documents.DocType.NHIS_QUALIFICATION)
           for key in replacements):
        documents.refresh_insurance_pair(app.id, app, checklist)
    for issue in review._blockers(app):
        if ((form_changed and issue["kind"] == "form" and issue["target"] != "self_check")
                or (issue["kind"] == "document" and issue["target"] in replacements)):
            raise HTTPException(400, issue["message"])
    values = review.rejudged_values(app)
    record["rejudged"] = _summary(values["final_status"], values["total_score"])
    update_review(session, app.id, current.revision, **values, **officer_scores.on_rejudge(current),
                  supplement_targets_json=[record],
                  supplement_submitted_at=datetime.now())
    session.commit()
