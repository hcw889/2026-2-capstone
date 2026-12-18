import test from 'node:test'
import assert from 'node:assert/strict'
import { readingNotes, ocrFieldCaution, ocrSourceNote, sourceReviewStatus, storedReviewStatus } from '../src/pages/officer/ocr-field-caution.ts'

test('visibility reasons stay explicit even for historical high-confidence rows', () => {
  assert.match(ocrFieldCaution('FIXTURE_DISABLED / TEXT_NOT_SHOWN:2', 0.99)!, /원본 화면에서 보이지 않는 글자/)
  assert.match(ocrFieldCaution('TEXT_SHOWN_UNCHECKED:PAGE_LIMIT', 1)!, /확인하지 못/)
  assert.match(ocrFieldCaution('TEXT_NOT_SHOWN:1', 0.4)!, /미확인 보조값/)
})

test('ordinary read results and unrelated diagnostic substrings are not visibility warnings', () => {
  assert.equal(ocrFieldCaution('', 0.99), null)
  assert.equal(ocrFieldCaution(null, 0.85), null)
  assert.equal(ocrFieldCaution('NOT_TEXT_NOT_SHOWN:1', 0.9), null)
  assert.match(ocrFieldCaution('', 0.4)!, /판독이 불확실/)
  assert.match(ocrFieldCaution('', Number.NaN)!, /미확인 보조값/)
})


test('D10-b text trust is distinct from OCR confidence', () => {
  assert.match(ocrFieldCaution('PDF_TEXT_UNVERIFIED', 0.99)!, /미확인 보조값/)
  assert.match(ocrFieldCaution('RENDER_RETRY:X / PDF_TEXT_UNVERIFIED:UNCHECKED', 1)!, /원본에서 직접 확인/)
  assert.equal(ocrFieldCaution('NOT_PDF_TEXT_UNVERIFIED', 0.99), null)
})


test('unverified historical PASS is pending in the UI while independent FAIL stays FAIL', () => {
  const stored = { status: 'PASS' as const, reason: 'PDF_TEXT_UNVERIFIED:PROVENANCE_MISSING', confidence: 0.99 }
  assert.equal(sourceReviewStatus(stored.status, stored.reason, stored.confidence), 'NEEDS_REVIEW')
  assert.equal(stored.status, 'PASS')
  assert.equal(sourceReviewStatus('FAIL', stored.reason, 0.99), 'FAIL')
  assert.equal(sourceReviewStatus('PASS', '', 0.99), 'PASS')
  assert.equal(sourceReviewStatus(null, stored.reason, 0.99), null)
})


test('stored uploaded OCR without a usable confidence is visibly unverified', () => {
  for (const confidence of [null, undefined, false, '0.99'] as const) {
    assert.match(ocrFieldCaution(null, confidence as unknown as number | null)!, /미확인 보조값/)
    assert.equal(sourceReviewStatus('PASS', null, confidence as unknown as number | null), 'NEEDS_REVIEW')
    assert.equal(sourceReviewStatus('FAIL', null, confidence as unknown as number | null), 'FAIL')
  }
})

test('API historical evidence flag qualifies only stored PASS, preserving independent FAIL', () => {
  assert.equal(storedReviewStatus('PASS', true), 'NEEDS_REVIEW')
  assert.equal(storedReviewStatus('PASS', false), 'PASS')
  assert.equal(storedReviewStatus('FAIL', true), 'FAIL')
  assert.equal(storedReviewStatus('NEEDS_REVIEW', true), 'NEEDS_REVIEW')
  assert.equal(storedReviewStatus(null, true), null)
  assert.equal(storedReviewStatus('PENDING', true), 'PENDING')
})

test('describe only exact OCR source markers', () => {
  assert.match(ocrSourceNote('RESIDENT_PRINT_SCAN_MATCH_V1')!, /주소이력이 일치/)
  assert.match(ocrSourceNote('PDF_RASTER_ONLY')!, /글자층이 없는/)
  assert.equal(ocrSourceNote('RESIDENT_PRINT_SCAN_MATCH_V1 / TEXT_NOT_SHOWN:1'), null)
  assert.equal(sourceReviewStatus('NEEDS_REVIEW', 'RESIDENT_PRINT_SCAN_MATCH_V1', .95), 'NEEDS_REVIEW')
})

const notice = '열람용 문서입니다(VIEWING_COPY). 발급일과 원본 여부를 담당자가 확인합니다.'
const payment = {
  findings: [{ code: 'VIEW_ONLY_DOCUMENT', severity: 'NEEDS_REVIEW' as const, message: '열람용 문서입니다.', how_to_fix: '', link: '' }],
  ocr_quality_note: '추가 경고 / ' + notice, ocr_confidence: .95, ocr_fallback_reason: 'PDF_TEXT_UNVERIFIED',
  detected_doc_type: '건강보험료납부확인서', extracted: { 판독검증실패: 'insurance_type_found' },
  payment_retry_note: '열람용 납부확인서의 월별 금액과 합계는 두 번의 화면 판독과 글자층에서 일치합니다. 직장·지역 가입 구분과 제출용 원본을 확인해 주세요.',
}

test('keep the viewing reason, all other warnings and uncertainty even with matched amounts', () => {
  const notes = readingNotes(payment)
  assert.equal(notes.quality, '추가 경고')
  assert.equal(notes.source, null)
  assert.match(notes.caution!, /금액 대조는 끝났지만.*미확인 보조값/)
  assert.equal(readingNotes({ ...payment, finding_views: [] }).quality, payment.ocr_quality_note)
  assert.equal(readingNotes({ ...payment, ocr_quality_note: notice }).quality, '')
})

test('do not infer amount agreement from a viewing mark or from a partial check', () => {
  for (const change of [{ payment_retry_note: null }, { findings: [] }, { detected_doc_type: '건강보험자격확인서' },
    { extracted: { 판독검증실패: 'insurance_type_found, monthly_amounts_numeric' } },
    { ocr_fallback_reason: 'TEXT_NOT_SHOWN:1 / PDF_TEXT_UNVERIFIED' },
    { findings: [{ ...payment.findings[0], severity: 'FAIL' as const }] }]) {
    const notes = readingNotes({ ...payment, ...change })
    assert.match(notes.caution!, /미확인 보조값/)
    assert.doesNotMatch(notes.caution!, /금액 대조는 끝/)
  }
})
