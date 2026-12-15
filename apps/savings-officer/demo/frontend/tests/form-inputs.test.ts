import assert from 'node:assert/strict'
import test from 'node:test'
import { EMPTY_INPUT, formInputSections } from '../src/pages/officer/form-inputs.ts'

test('applicant form groups keep backend order and show blanks as 입력 없음', () => {
  const sections = formInputSections([
    { key: 'account', label: '계좌', rows: [
      { key: 'bankName', label: '은행', value: '합성은행' },
      { key: 'accountNo', label: '계좌번호', value: ' 000-0000-0000-00 ' },
      { key: 'bankbookFileName', label: '통장 사본 파일명', value: null },
    ] },
    { key: 'other', label: '기타', rows: [{ key: 'priorName', label: '참여 사업명', value: '   ' }] },
  ])
  assert.deepEqual(sections.map((section) => section.key), ['account', 'other'])
  assert.deepEqual(sections[0].lines, [
    { key: 'bankName', label: '은행', text: '합성은행', empty: false },
    { key: 'accountNo', label: '계좌번호', text: '000-0000-0000-00', empty: false },
    { key: 'bankbookFileName', label: '통장 사본 파일명', text: EMPTY_INPUT, empty: true },
  ])
  assert.equal(sections[0].filled, 2)
  assert.equal(sections[1].filled, 0)
  assert.equal(sections[1].lines[0].text, EMPTY_INPUT)
})

test('older responses without application_form render no sections', () => {
  assert.deepEqual(formInputSections(undefined), [])
  assert.deepEqual(formInputSections(null), [])
  assert.deepEqual(formInputSections([]), [])
})
