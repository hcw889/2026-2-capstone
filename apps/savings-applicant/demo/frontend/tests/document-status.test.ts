import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { APPLICANT_DOCUMENT_STATUS, uploadAnnouncement } from '../src/lib/document-status.ts'

// #23: UPLOADED는 자동 확인 적합(PASS)과 담당자 확인 필요(NEEDS_REVIEW)를 함께 담는다.
// 서버가 둘을 구별해 보내지 않으므로 UPLOADED를 적합 판정처럼 보이면 안 된다.
const APPROVAL_WORDS = /완료|적합|통과|승인|확인됨|문제\s*없/

test('UPLOADED is a neutral "uploaded" state, never a success verdict', () => {
  const uploaded = APPLICANT_DOCUMENT_STATUS.UPLOADED
  assert.equal(uploaded.label, '업로드됨')
  assert.doesNotMatch(uploaded.label, APPROVAL_WORDS)
  assert.notEqual(uploaded.icon, 'checkCircle')
  assert.notEqual(uploaded.icon, 'check')
  // 공용 CSS의 .status-badge--uploaded는 성공색(초록 채움)이다. 쓰지 않는다.
  assert.doesNotMatch(uploaded.className, /--uploaded|success/)
  assert.equal(uploaded.className, 'status-badge')
})

test('confirmed reupload keeps its danger badge and guidance', () => {
  assert.deepEqual(APPLICANT_DOCUMENT_STATUS.REUPLOAD_REQUIRED,
    { label: '다시 올려 주세요', icon: 'refresh', className: 'status-badge status-badge--reupload_required' })
  assert.equal(uploadAnnouncement('주민등록초본', 'REUPLOAD_REQUIRED'), '주민등록초본 다시 올려야 합니다. 안내를 확인해 주세요.')
})

test('announcement does not imply approval', () => {
  assert.equal(uploadAnnouncement('주민등록초본', 'UPLOADED'), '주민등록초본 업로드됨')
  assert.doesNotMatch(uploadAnnouncement('주민등록초본', 'UPLOADED'), APPROVAL_WORDS)
})

test('upload cards and progress no longer paint or count uploads as completed approvals', () => {
  const css = readFileSync(new URL('../src/pages/applicant/document-upload.css', import.meta.url), 'utf8')
  const card = /\.dslot--uploaded\s*\{([^}]*)\}/.exec(css)?.[1] ?? ''
  assert.ok(card, '.dslot--uploaded rule exists')
  assert.doesNotMatch(card, /success/)
  const page = readFileSync(new URL('../src/pages/applicant/DocumentUpload.tsx', import.meta.url), 'utf8')
  assert.doesNotMatch(page, /종 완료|업로드 완료/)
})

const SCREENS = ['FinalCheck.tsx', 'MyPage.tsx', 'DocumentUpload.tsx']
const screenSource = (name: string) => readFileSync(new URL(`../src/pages/applicant/${name}`, import.meta.url), 'utf8')

test('applicants get exactly two document states: uploaded and confirmed reupload', () => {
  assert.deepEqual(Object.keys(APPLICANT_DOCUMENT_STATUS).sort(), ['REUPLOAD_REQUIRED', 'UPLOADED'])
})

test('no applicant screen shows officer-review needs or automatically read values', () => {
  for (const screen of SCREENS) {
    assert.doesNotMatch(screenSource(screen), /원본 확인 필요|담당자가 원본|review_notices|\bextracted\b|detected_doc_type|자동으로 읽은/, screen)
  }
})

test('every applicant document list offers preview and download of the own file', () => {
  for (const screen of SCREENS) {
    assert.match(screenSource(screen), /<DownloadLink url=\{doc\.file_url\} name=\{doc\.file_name\}/, `${screen} download`)
    assert.match(screenSource(screen), /<FilePreview|<FileLink/, `${screen} preview`)
  }
})
