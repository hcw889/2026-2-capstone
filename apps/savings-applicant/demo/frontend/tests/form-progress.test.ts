import assert from 'node:assert/strict'
import test from 'node:test'

import { formCompletion } from '../src/forms/form-progress.ts'

const FORMS = ['서식2', '서식1', '서식3', '서식4', '서식5'] as const
const base = { formNo: '서식1', formNos: FORMS, mode: 'edit' as const, readOnly: false, paper: false, remaining: 0 }

test('the first character of the last required field only shows a completion notice', () => {
  // 재현 R1: 참여 신청서(코드 서식1)에서 예금주가 마지막 필수 칸일 때 '홍' 한 글자로 남은 항목이 1 → 0이 된다.
  assert.deepEqual(formCompletion({ ...base, remaining: 1 }), { kind: 'hidden' })
  assert.deepEqual(formCompletion({ ...base, remaining: 0 }), { kind: 'complete', next: '서식3' })
})

test('the notice names the next form in public order and null after the last form', () => {
  assert.deepEqual(formCompletion({ ...base, formNo: '서식2' }), { kind: 'complete', next: '서식1' })
  assert.deepEqual(formCompletion({ ...base, formNo: '서식5' }), { kind: 'complete', next: null })
})

test('no notice while incomplete, in preview, read-only, paper mode or for an unknown form', () => {
  assert.equal(formCompletion({ ...base, remaining: 3 }).kind, 'hidden')
  assert.equal(formCompletion({ ...base, mode: 'preview' }).kind, 'hidden')
  assert.equal(formCompletion({ ...base, readOnly: true }).kind, 'hidden')
  assert.equal(formCompletion({ ...base, paper: true }).kind, 'hidden')
  assert.equal(formCompletion({ ...base, formNo: '서식9' }).kind, 'hidden')
})
