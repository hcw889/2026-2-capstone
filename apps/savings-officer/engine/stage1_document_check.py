"""
1단계: 서류 적합/부적합 판단

사용자 플로우(Notion) 기준:
"업로드시 적합부적합 판단 (등본인데 초본을 올린다) / (사진의 화질 알아볼수있나)"
여기서 끝내는 게 목표. 자격(소득/횟수)은 건드리지 않는다 -> 2단계 몫.
"""

from __future__ import annotations

from . import config
from .models import (
    Applicant, Document, Finding, ReasonCode, Status, StageResult,
)
from .reason_messages import render


IMAGE_QUALITY_REVIEW_MESSAGE = "화질이 권장 기준에 미달하여 담당자가 원본을 확인합니다."


def image_quality_status(
    image_quality_score: float,
    *,
    classification_succeeded: bool | None = None,
    required_fields_readable: bool | None = None,
    verified_small_print: bool = False,
) -> Status:
    """Grade measured quality using the existing document-reading assessment."""
    if verified_small_print and image_quality_score in (.5, .55):
        return Status.PASS
    if not image_quality_score < config.IMAGE_QUALITY_THRESHOLD:
        return Status.PASS
    # 11-18 S5: the resolution score alone never forces a re-upload (FAIL); people could read every
    # labeled LOW_IMAGE_QUALITY FAIL. Unreadable fields keep their own findings, and the absolute
    # floor IMAGE_RESOLUTION_TOO_LOW (demo doc_check) stays FAIL.
    del classification_succeeded, required_fields_readable
    return Status.NEEDS_REVIEW


def _find_confusion_group(doc_type: str) -> set[str] | None:
    for group in config.DOCUMENT_TYPE_CONFUSION_GROUPS:
        if doc_type in group:
            return group
    return None


def check_single_document(doc: Document, spec) -> list[Finding]:
    findings: list[Finding] = []
    date_confidence = doc.ocr_confidence if doc.date_confidence is None else doc.date_confidence

    if doc.is_encrypted_or_corrupted:
        findings.append(Finding(ReasonCode.UNREADABLE_FILE,
                                 render(ReasonCode.UNREADABLE_FILE, doc_type=spec.doc_type),
                                 doc_type=spec.doc_type))
        return findings  # 파일을 못 열면 이후 검사는 의미 없음

    quality_status = image_quality_status(
        doc.image_quality_score,
        classification_succeeded=doc.classification_succeeded,
        required_fields_readable=doc.required_fields_readable,
        verified_small_print=doc.verified_small_print,
    )
    if quality_status != Status.PASS:
        message = (IMAGE_QUALITY_REVIEW_MESSAGE if quality_status == Status.NEEDS_REVIEW else
                   render(ReasonCode.LOW_IMAGE_QUALITY, doc_type=spec.doc_type))
        findings.append(Finding(ReasonCode.LOW_IMAGE_QUALITY,
                                 message,
                                 doc_type=spec.doc_type))

    if spec.requires_signature and doc.has_signature is False:
        findings.append(Finding(ReasonCode.MISSING_SIGNATURE,
                                 render(ReasonCode.MISSING_SIGNATURE, doc_type=spec.doc_type),
                                 doc_type=spec.doc_type))

    # Upload already treats uncertain date bounds as review. Retain that meaning at submission.
    if (spec.min_issue_date is not None and doc.issue_date is not None
            and date_confidence >= config.OCR_CONFIDENCE_THRESHOLD):
        if doc.issue_date < spec.min_issue_date:
            findings.append(Finding(
                ReasonCode.DOCUMENT_ISSUED_TOO_EARLY,
                render(ReasonCode.DOCUMENT_ISSUED_TOO_EARLY, doc_type=spec.doc_type,
                       issue_date=doc.issue_date.isoformat(), cutoff=spec.min_issue_date.isoformat()),
                doc_type=spec.doc_type))
    if (spec.max_issue_date is not None and doc.issue_date is not None
            and date_confidence >= config.OCR_CONFIDENCE_THRESHOLD):
        if doc.issue_date > spec.max_issue_date:
            findings.append(Finding(
                ReasonCode.DOCUMENT_ISSUED_AFTER_APPLICATION,
                render(ReasonCode.DOCUMENT_ISSUED_AFTER_APPLICATION, doc_type=spec.doc_type,
                       issue_date=doc.issue_date.isoformat(), cutoff=spec.max_issue_date.isoformat()),
                doc_type=spec.doc_type))

    if spec.check_declared_date and doc.declared_issue_date is not None and doc.issue_date is not None:
        if doc.declared_issue_date != doc.issue_date:
            # 2차 검증: 신청자가 직접 입력한 발급일 vs 서류에서 읽은 발급일.
            # 판독이 확실할 때만 '불일치'로 단정한다. 판독 신뢰도가 낮으면 OCR이 잘못 읽었을
            # 수 있으므로, 올바르게 입력한 신청자에게 틀린 안내를 하지 않도록 담당자 확인으로 보낸다.
            code = (ReasonCode.DECLARED_DATE_MISMATCH
                    if date_confidence >= config.OCR_CONFIDENCE_THRESHOLD
                    else ReasonCode.DECLARED_DATE_UNCERTAIN)
            findings.append(Finding(
                code,
                render(code, doc_type=spec.doc_type,
                       declared=doc.declared_issue_date.isoformat(), actual=doc.issue_date.isoformat()),
                doc_type=spec.doc_type))

    if (doc.ocr_confidence < config.OCR_CONFIDENCE_THRESHOLD
            or doc.required_evidence_review
            or (doc.date_confidence is not None
                and date_confidence < config.OCR_CONFIDENCE_THRESHOLD)):
        findings.append(Finding(ReasonCode.LOW_OCR_CONFIDENCE,
                                 render(ReasonCode.LOW_OCR_CONFIDENCE, doc_type=spec.doc_type),
                                 doc_type=spec.doc_type))

    return findings


def run_stage1(applicant: Applicant, documents: list[Document], required_documents=None) -> StageResult:
    specs = required_documents if required_documents is not None else config.REQUIRED_DOCUMENTS.get(applicant.program, [])
    submitted_by_type = {d.doc_type: d for d in documents}
    submitted_by_slot = {d.slot_key: d for d in documents if d.slot_key}
    quality_checks = [
        (doc, image_quality_status(
            doc.image_quality_score,
            classification_succeeded=doc.classification_succeeded,
            required_fields_readable=doc.required_fields_readable,
            verified_small_print=doc.verified_small_print,
        ))
        for doc in documents
        if doc.classification_succeeded is not None or doc.required_fields_readable is not None
    ]

    findings: list[Finding] = []
    hard_fail = any(
        status == Status.FAIL or status == Status.NEEDS_REVIEW and doc.has_confirmed_document_failure
        for doc, status in quality_checks
    )
    needs_review = any(status == Status.NEEDS_REVIEW for _, status in quality_checks)
    checked_documents: set[int] = set()

    for spec in specs:
        candidates = ({d.doc_type: d for d in documents if d.slot_key == spec.slot_key}
                      if spec.slot_key else submitted_by_type)
        doc = submitted_by_slot.get(spec.slot_key) if spec.slot_key else candidates.get(spec.doc_type)
        if doc is not None and doc.doc_type != spec.doc_type:
            doc = None

        if doc is None:
            # 정확히 일치하는 서류가 없을 때, 혼동군 내 다른 서류가 잘못 올라왔는지 확인
            confusion_group = _find_confusion_group(spec.doc_type)
            wrong_doc = None
            if confusion_group:
                for other_type in confusion_group - {spec.doc_type}:
                    if other_type in candidates:
                        wrong_doc = other_type
                        break
            if wrong_doc:
                findings.append(Finding(ReasonCode.WRONG_DOCUMENT_TYPE,
                                         render(ReasonCode.WRONG_DOCUMENT_TYPE, doc_type=spec.doc_type),
                                         doc_type=spec.doc_type))
            else:
                findings.append(Finding(ReasonCode.MISSING_REQUIRED_DOC,
                                         render(ReasonCode.MISSING_REQUIRED_DOC, doc_type=spec.doc_type),
                                         doc_type=spec.doc_type))
            hard_fail = True
            continue

        checked_documents.add(id(doc))
        doc_findings = check_single_document(doc, spec)
        quality_status = image_quality_status(
            doc.image_quality_score,
            classification_succeeded=doc.classification_succeeded,
            required_fields_readable=doc.required_fields_readable,
            verified_small_print=doc.verified_small_print,
        )
        for f in doc_findings:
            findings.append(f)
            if (f.code in (ReasonCode.LOW_OCR_CONFIDENCE, ReasonCode.DECLARED_DATE_UNCERTAIN)
                    or f.code == ReasonCode.LOW_IMAGE_QUALITY and quality_status == Status.NEEDS_REVIEW):
                needs_review = True
            else:
                hard_fail = True

    for doc, quality_status in quality_checks:
        if id(doc) not in checked_documents and quality_status != Status.PASS:
            message = (IMAGE_QUALITY_REVIEW_MESSAGE if quality_status == Status.NEEDS_REVIEW else
                       render(ReasonCode.LOW_IMAGE_QUALITY, doc_type=doc.doc_type))
            findings.append(Finding(ReasonCode.LOW_IMAGE_QUALITY, message, doc_type=doc.doc_type))

    if hard_fail:
        status = Status.FAIL
    elif needs_review:
        status = Status.NEEDS_REVIEW
    else:
        status = Status.PASS
        findings.append(Finding(ReasonCode.ALL_CLEAR, render(ReasonCode.ALL_CLEAR)))

    return StageResult(stage="stage1_document", status=status, findings=findings)
