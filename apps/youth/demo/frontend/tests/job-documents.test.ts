import assert from 'node:assert/strict'
import test from 'node:test'
import { documentName, fieldDocumentTarget, jobDocumentGroups } from '../src/pages/officer/job-documents.ts'

const files = (...slots: string[]) => slots.map((slot_key, i) => ({ slot_key, document_id: i + 1, label: '예시 원본' }))
const line = (item_type: string, index: number, linked_interview_index: number | null = null) =>
  ({ item_type, index, linked_interview_index })

test('본인확인·계좌와 신청서·동의서를 각각 묶고 입력값에 맞는 원본만 연결한다', () => {
  const grouped = jobDocumentGroups(files('form:job_consent', 'bank_account', 'form:job_application', 'resident_abstract'), [])
  assert.deepEqual(grouped.map(group => group.documents.map(documentName)), [
    ['주민등록초본', '통장 사본'], ['신청서 작성본', '개인정보 동의서'],
  ])
  assert.deepEqual(fieldDocumentTarget('address'), { group: 'identity', slot: 'resident_abstract' })
  assert.deepEqual(fieldDocumentTarget('accountNo'), { group: 'identity', slot: 'bank_account' })
  assert.equal(fieldDocumentTarget('unknown'), null)
})

test('같은 표기와 뒤섞인 제출 순서에도 자격증 회차와 면접사진 영수증이 섞이지 않는다', () => {
  const grouped = jobDocumentGroups(files('certificate_2_receipt', 'certificate_1_exam', 'photo_1_receipt',
    'certificate_2_exam', 'photo_1_photo', 'certificate_1_receipt'), [])
  assert.deepEqual(grouped.map(group => [group.label, group.documents.map(doc => doc.document_id)]), [
    ['면접사진', [5, 3]], ['자격증 1차', [2, 6]], ['자격증 2차', [4, 1]],
  ])
  assert.equal(fieldDocumentTarget('job.certificate.2.exam')?.group, grouped[2].key)
  assert.equal(fieldDocumentTarget('job.photo.cost')?.group, grouped[0].key)
})

test('정장비는 연결된 면접 회차의 확인서를 공유하고 대여 영수증은 자체 회차로 연다', () => {
  const grouped = jobDocumentGroups(files('interview_1_confirmation', 'interview_2_confirmation', 'suit_1_receipt'),
    [line('interview', 1), line('interview', 2), line('suit', 1, 2)])
  assert.deepEqual(grouped.map(group => group.documents.map(doc => doc.document_id)), [[1], [2], [2, 3]])
  assert.equal(fieldDocumentTarget('job.suit.1.detail')?.group, grouped[2].key)
  assert.equal(fieldDocumentTarget('job.interview.2.company')?.group, grouped[1].key)
})

test('정장만 신청하면 별도 면접비를 만들지 않고 미제출 파일은 다른 회차로 대체하지 않는다', () => {
  const grouped = jobDocumentGroups(files('interview_1_confirmation', 'suit_1_receipt', 'certificate_2_exam', 'custom'),
    [line('suit', 1)])
  assert.deepEqual(grouped.map(group => group.key), ['suit_1', 'certificate_2', 'other'])
  assert.deepEqual(grouped[1].documents.map(documentName), ['응시확인서·성적표'])
  assert.equal(documentName(grouped[2].documents[0]), '예시 원본')
  assert.deepEqual(jobDocumentGroups([], []), [])
})

test('서류 묶음 순서는 신청서 입력 내역을 따르고 입력란이 없는 서류도 유지한다', () => {
  const groups = jobDocumentGroups(files('photo_1_photo', 'certificate_1_exam', 'interview_2_confirmation', 'bank_account'),
    [], [{ key: 'job.certificate.1.cost' }, { key: 'job.interview.2.detail' }])
  assert.deepEqual(groups.map(group => group.key), ['identity', 'certificate_1', 'interview_2', 'photo_1'])
})
