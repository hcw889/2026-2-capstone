"""Upload assessment shared by the API and the read-only verification tool.

Persistence and application lookups belong to callers. Decision ordering here is
extracted from the explicit-slot upload API without changing document rules.
"""

import re
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .ocr import read_document
from .models import Document
from .ocr.base import BBox, OcrResult
from .rules.doc_check import CheckFinding, CheckResult, check_document
from .rules.doc_types import DocType
from .rules.ocr_trust import unverified_ocr
from .rules.identity import Identity
from .rules.required_docs import DocRequirement, find_slot
from .receipt_review import is_receipt, validate_original, assessment as receipt_assessment


def suggested_other_slot_label(
    req: DocRequirement,
    checklist: Sequence[DocRequirement],
    uploaded: Sequence[Any],
    detected: DocType | None,
) -> str | None:
    if detected is None:
        return None
    occupied = {row.slot_key for row in uploaded if row.slot_key != req.slot_key}
    for candidate in checklist:
        if (
            candidate.upload
            and candidate.slot_key != req.slot_key
            and candidate.slot_key not in occupied
            and candidate.accepts(detected)
        ):
            return candidate.label
    return None


def reads_document(req: DocRequirement) -> bool:
    """이 칸의 업로드를 자동 판독(OCR·글자층 판독)하는가.

    False: 취업패키지 항목별 증빙, 결제영수증 원본(수동 검토, receipt_review)과 담당자가 정의한 서류(DocType.UNKNOWN). 이 둘은 판독기를 부르지
    않으므로 업로드 처리(api/documents.py)가 판독 차례(ocr_gate)를 기다리지 않는다. `assess_upload`와 같은 조건이다.
    """
    return not req.manual_evidence and not is_receipt(req) and req.doc_type != DocType.UNKNOWN


#: 동의서 스캔 검사를 하지 못했을 때의 관측값(검사 함수가 스스로 실패했을 때 돌려주는 값과 같다).
CONSENT_SCAN_UNKNOWN = {"동의여부": "확인필요", "서명잉크확인": "확인필요", "동의표시판독": "불확실"}


def assess_upload(
    path: Path,
    req: DocRequirement,
    *,
    identity: Identity | None = None,
    identity_from_ocr: Callable[[OcrResult], Identity | None] | None = None,
    declared: date | None = None,
    checklist: Sequence[DocRequirement] = (),
    uploaded: Sequence[Any] = (),
    uploaded_loader: Callable[[], Sequence[Any]] | None = None,
    paper_admin_consent: bool = False,
    receipt_amount: int | None = None,
    receipt_amount_loader: Callable[[], int | None] | None = None,
    reader: Callable[[str, DocType | None], OcrResult] = read_document,
) -> tuple[OcrResult, CheckResult]:
    """Read the original path and run the same explicit-slot upload assessment."""
    if is_receipt(req):
        validate_original(path)
        return receipt_assessment()
    if req.manual_evidence:
        try:
            validate_original(path)
        except HTTPException as exc:
            raise HTTPException(400, "암호가 없는 정상적인 PDF·JPG·PNG 파일을 올려 주세요.") from exc
        return OcrResult(tier="manual_evidence"), CheckResult("NEEDS_REVIEW", [CheckFinding(
            code="JOB_EVIDENCE_REVIEW", message="담당자가 신청 내역과 첨부 원본을 대조합니다.",
            severity="NEEDS_REVIEW")])
    if req.doc_type == DocType.UNKNOWN:
        # An officer-defined document has no established reader or type rule.
        # Keep its original for inline inspection without sending it to OCR or
        # manufacturing a type result from its name or arbitrary printed text.
        return OcrResult(tier='none'), CheckResult('NEEDS_REVIEW', [CheckFinding(
            code='MANUAL_DOCUMENT_REVIEW',
            message='담당자가 제출 서류의 원본과 사업 기준을 확인합니다.',
            how_to_fix='내용을 읽을 수 있는 원본을 올려 주세요.', severity='NEEDS_REVIEW')])
    ocr = reader(str(path), req.doc_type)
    if identity_from_ocr is not None:
        identity = identity_from_ocr(ocr)
    if req.slot_key == "admin_info_consent" and paper_admin_consent and ocr.detected_doc_type is DocType.ADMIN_INFO_CONSENT:
        from .ocr import isolated_file_check
        from .ocr.admin_consent_scan import inspect_admin_consent_scan

        # 11-28: 올린 파일을 열어 그리는 검사다. 판독과 같이 격리된 작업 프로세스에서 돌린다(서버가 켰을 때). 중단·오류면
        # '확인하지 못함' 관측값 → 아래에서 담당자 확인이 된다.
        observations = isolated_file_check(inspect_admin_consent_scan, str(path), CONSENT_SCAN_UNKNOWN)
        ocr.fields.update(observations)
        ocr.has_signature = True if observations["서명잉크확인"] == "있음" else None
    suggested_slot_label = suggested_other_slot_label(
        req, checklist, uploaded_loader() if uploaded_loader else uploaded, ocr.detected_doc_type,
    )
    result = check_document(
        req, ocr, declared, path.suffix.lstrip(".").lower(), identity,
        suggested_slot_label=suggested_slot_label,
    )
    if req.slot_key == "admin_info_consent" and paper_admin_consent and ocr.detected_doc_type is DocType.ADMIN_INFO_CONSENT:
        consent_value = ocr.fields.get("동의여부")
        if consent_value == "동의하지 않음":
            result.findings.append(CheckFinding(
                "ADMIN_CONSENT_NOT_GIVEN", "행정정보 공동이용에 동의하지 않은 것으로 확인됩니다. 서류를 확인해 주세요.", severity="FAIL"
            ))
            result.status = "FAIL"
        elif consent_value != "동의함":
            result.findings.append(CheckFinding(
                "ADMIN_CONSENT_MARK_UNREADABLE", "동의 표시를 자동 판독하지 못했습니다. 담당자가 원본을 확인합니다.", severity="NEEDS_REVIEW"
            ))
            if result.status == "PASS":
                result.status = "NEEDS_REVIEW"
        if ocr.fields.get("서명잉크확인") != "있음":
            result.findings.append(CheckFinding(
                "ADMIN_CONSENT_SIGNATURE_UNREADABLE", "서명란을 자동 확인하지 못했습니다. 담당자가 원본을 확인합니다.", severity="NEEDS_REVIEW"
            ))
            if result.status == "PASS":
                result.status = "NEEDS_REVIEW"
    # PAYMENT_RECEIPT 칸은 위(is_receipt)에서 이미 수동 검토로 끝난다. 아래 '_receipt' 분기는 칸 이름만 _receipt인 다른 종류
    # 칸에만 닿는다(test_receipt_manual_review.test_nonreceipt_with_receipt_suffix_still_uses_existing_reader).
    if req.slot_key.endswith("_receipt") and ocr.tier == "none" and not ocr.is_encrypted:
        # Recognition absence stays review. Keep independently confirmed FAILs
        # even when resolution itself is now review-only.
        preserved = [f for f in result.findings if f.severity == "FAIL" or f.code in {
            "LOW_IMAGE_QUALITY", "IMAGE_RESOLUTION_TOO_LOW",
        }]
        result.findings[:] = preserved + [CheckFinding(
            code="RECEIPT_OCR_UNAVAILABLE",
            message="영수증을 자동 판독하지 못했습니다. 담당자가 원본을 확인합니다.",
            how_to_fix="영수증 원본을 확인할 수 있도록 담당자에게 제출해 주세요.",
            severity="NEEDS_REVIEW",
        )]
        result.status = "FAIL" if any(f.severity == "FAIL" for f in preserved) else "NEEDS_REVIEW"
    if req.slot_key.endswith("_receipt") and req.accepts(ocr.detected_doc_type):
        if receipt_amount_loader is not None:
            receipt_amount = receipt_amount_loader()
        raw_amount = str(ocr.fields.get("결제금액") or "")
        digits = re.sub(r"[^0-9]", "", raw_amount)
        read_amount = int(digits) if digits else None
        if read_amount is None and not any(f.code == "RECEIPT_AMOUNT_UNREADABLE" for f in result.findings):
            result.findings.append(CheckFinding(
                code="RECEIPT_AMOUNT_UNREADABLE",
                message="영수증 결제금액을 자동으로 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
                how_to_fix="영수증에 표시된 결제금액을 확인할 수 있도록 담당자에게 원본을 제출해 주세요.",
                severity="NEEDS_REVIEW",
            ))
            if result.status == "PASS":
                result.status = "NEEDS_REVIEW"
        elif receipt_amount is not None and receipt_amount != read_amount:
            result.findings.append(CheckFinding(
                code="RECEIPT_AMOUNT_MISMATCH",
                message=(f"입력한 금액은 {receipt_amount:,}원이고, 영수증 판독 금액은 "
                         f"{read_amount:,}원입니다. 금액을 확인해 주세요."),
                how_to_fix="입력 금액을 영수증에 적힌 결제금액과 맞춰 주세요.",
                severity="NEEDS_REVIEW",
            ))
            if result.status == "PASS":
                result.status = "NEEDS_REVIEW"

    return ocr, result



def assess_nhis_identity(
    identity: Identity | None,
    checklist: Sequence[DocRequirement],
    all_rows: Sequence[Document],
) -> list[tuple[Document, CheckResult]]:
    """Rehydrate and reassess paired NHIS uploads without persisting results."""
    from engine_v2.pipeline.text_layer_trust import source_reason
    def reading_reason(d):
        raw = d.ocr_json or {}
        return source_reason(d.doc_type, raw.get("tier"), raw.get("engine"),
                             raw.get("fallback_reason"), d.file_format)

    nhis_types = {str(DocType.NHIS_PAYMENT), str(DocType.NHIS_QUALIFICATION)}
    rows = [d for d in all_rows if d.doc_type in nhis_types]
    assessments: list[tuple[Document, CheckResult]] = []
    # Exclude unverified supporting fields without changing the stored extraction.
    related = [(d.doc_type or "", (d.ocr_json or {}).get("fields") or {}) for d in rows
               if not unverified_ocr((d.ocr_json or {}).get("confidence"),
                                     reading_reason(d))]
    for row in rows:
        req = find_slot(checklist, row.slot_key)
        if req is None:
            continue
        raw = row.ocr_json or {}
        issue_text = raw.get("issue_date")
        try:
            issue_date = date.fromisoformat(issue_text) if issue_text else None
        except ValueError:
            issue_date = None
        bbox_values = raw.get("bboxes") or {}
        bboxes = {
            key: BBox(**value)
            for key, value in bbox_values.items()
            if isinstance(value, dict) and {"page", "x0", "y0", "x1", "y1"} <= value.keys()
        }
        try:
            detected = DocType(row.doc_type or "")
        except ValueError:
            detected = None
        raw_quality = raw.get("image_quality")
        ocr = OcrResult(
            detected_doc_type=detected,
            confidence=float(raw.get("confidence") or 0.0),
            image_quality=float(1.0 if raw_quality is None else raw_quality or 0.0),
            issue_date=issue_date,
            fields=dict(raw.get("fields") or {}),
            bboxes=bboxes,
            is_encrypted=bool(raw.get("is_encrypted")),
            is_screen_capture=bool(raw.get("is_screen_capture")),
            page_count=int(raw.get("page_count") or 1),
            tier=str(raw.get("tier") or "none"),
            engine=str(raw.get("engine") or ""),
            fallback_reason=reading_reason(row),
            classification_evidence=str(raw.get("classification_evidence") or ""),
            classification_confidence=float(raw.get("classification_confidence") or 0.0),
        )
        result = check_document(
            req, ocr, row.declared_issue_date, row.file_format, identity,
            related_nhis_docs=related,
            suggested_slot_label=suggested_other_slot_label(
                req, checklist, all_rows, detected,
            ),
        )
        assessments.append((row, result))
    return assessments
