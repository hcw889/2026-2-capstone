import type { OfficerDocument } from '../../api.ts'

type Reading = Pick<OfficerDocument, 'findings' | 'finding_views' | 'ocr_quality_note' |
  'ocr_fallback_reason' | 'ocr_confidence' | 'payment_retry_note' | 'detected_doc_type' | 'extracted'>

const viewingNotice = '열람용 문서입니다(VIEWING_COPY). 발급일과 원본 여부를 담당자가 확인합니다.'
const verifiedTable = '열람용 납부확인서의 월별 금액과 합계는 두 번의 화면 판독과 글자층에서 일치합니다. 직장·지역 가입 구분과 제출용 원본을 확인해 주세요.'

/** 열람용 사유가 이미 표시된 경우에만 같은 메모를 덜어낸다. 원래 판정과 필드 경고는 유지한다. */
export function readingNotes(doc: Reading) {
  const findings = doc.finding_views ?? doc.findings
  const viewing = findings.some(f => f.code === 'VIEW_ONLY_DOCUMENT' && f.severity === 'NEEDS_REVIEW')
  const reason = doc.ocr_fallback_reason
  const quality = viewing ? doc.ocr_quality_note?.split(' / ').filter(part => part !== viewingNotice).join(' / ') : doc.ocr_quality_note
  let caution = ocrFieldCaution(reason, doc.ocr_confidence)
  if (viewing && reason === 'PDF_TEXT_UNVERIFIED' && doc.detected_doc_type === '건강보험료납부확인서'
      && doc.payment_retry_note === verifiedTable && doc.extracted.판독검증실패 === 'insurance_type_found'
      && !doc.extracted.가입구분 && !findings.some(f => f.severity === 'FAIL')) {
    caution = '금액 대조는 끝났지만 서류 전체 검증은 보류됐습니다. 추출값은 미확인 보조값입니다. 제출용 원본에서 가입 구분과 명의, 발급일을 확인해 주세요.'
  }
  return { quality, caution, source: reason && reason !== 'PDF_TEXT_UNVERIFIED' ? ocrSourceNote(reason) ?? reason : null }
}

/** Stored OCR evidence is a suggestion for original-document review. */
export function ocrFieldCaution(reason: string | null | undefined, confidence?: number | null): string | null {
  if (/(?:^|[\s/])PDF_TEXT_UNVERIFIED(?::|$)/.test(reason ?? '')) {
    return 'PDF 표시 내용과 글자층의 일치가 검증되지 않았습니다. 추출값은 미확인 보조값이며 성명·날짜·금액·이력을 원본에서 직접 확인해 주세요.'
  }
  if (/(?:^|[\s/])TEXT_NOT_SHOWN(?::|$)/.test(reason ?? '')) {
    return '원본 화면에서 보이지 않는 글자가 감지되었습니다. 추출값은 화면과 다를 수 있는 미확인 보조값입니다. 원본에서 직접 확인해 주세요.'
  }
  if (/(?:^|[\s/])TEXT_SHOWN_UNCHECKED(?::|$)/.test(reason ?? '')) {
    return '추출한 글자가 원본 화면에 보이는지 확인하지 못했습니다. 추출값은 미확인 보조값이며 원본 대조가 필요합니다.'
  }
  if (typeof confidence !== 'number' || !Number.isFinite(confidence) || confidence < 0.85 || confidence > 1) {
    return '판독이 불확실합니다. 추출값은 미확인 보조값이며 원본에서 직접 확인해 주세요.'
  }
  return null
}


/** Qualify a stored PASS for display without rewriting its persisted verdict. */
export function sourceReviewStatus(
  status: 'PASS' | 'FAIL' | 'NEEDS_REVIEW' | null,
  reason: string | null | undefined,
  confidence?: number | null,
): 'PASS' | 'FAIL' | 'NEEDS_REVIEW' | null {
  return storedReviewStatus(status, !!ocrFieldCaution(reason, confidence))
}

/** Stored PASS is not current certainty when the API flags unverified evidence. */
export function storedReviewStatus<T extends string | null>(
  status: T,
  evidenceReviewRequired: boolean,
): T | 'NEEDS_REVIEW' {
  return status === 'PASS' && evidenceReviewRequired ? 'NEEDS_REVIEW' : status
}

/** Describe an exact source marker without implying authenticity or approval. */
export function ocrSourceNote(reason: string | null | undefined): string | null {
  if (reason === 'RESIDENT_PRINT_SCAN_MATCH_V1') return '초본 본문과 PDF 전체 화면에서 읽은 신청인, 발급일, 쪽번호와 주소이력이 일치합니다.'
  if (reason === 'PDF_RENDER_MATCH_V1') return 'PDF 글자층과 화면에서 읽은 심사 항목이 일치합니다.'
  if (reason === 'PDF_RASTER_ONLY') return '글자층이 없는 PDF로, 이미지에서 내용을 읽었습니다.'
  return null
}
