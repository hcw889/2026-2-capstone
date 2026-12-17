import assert from 'node:assert/strict'
import test from 'node:test'

import {
  CANCEL_GUIDE, canCancel, cancelDialogText, cancelledText, isCancelled,
} from '../src/pages/applicant/cancel-model.ts'

test('the cancel button follows the server: only while it says can_cancel', () => {
  assert.equal(canCancel({ status: 'submitted', can_cancel: true }), true)
  assert.equal(canCancel({ status: 'draft', can_cancel: true }), true)
  assert.equal(canCancel({ status: 'decided', can_cancel: false }), false)
  // 예전 서버 응답에는 값이 없다: 버튼을 보이지 않는다.
  assert.equal(canCancel({ status: 'submitted' }), false)
  assert.equal(canCancel({ status: 'cancelled', can_cancel: true }), false)
  assert.equal(canCancel(null), false)
})

test('a cancelled application is recognised only by its status', () => {
  assert.equal(isCancelled({ status: 'cancelled' }), true)
  assert.equal(isCancelled({ status: 'submitted' }), false)
  assert.equal(isCancelled(undefined), false)
})

test('the notice says when it was cancelled in Korean local time, and works without a time', () => {
  assert.equal(cancelledText('2026-12-17T22:41:25'), '2026. 12. 17. 오후 10:41에 신청을 취소했습니다. 이 신청은 심사하지 않습니다.')
  assert.equal(cancelledText(null), '신청을 취소했습니다. 이 신청은 심사하지 않습니다.')
})

test('the dialog names the application and both texts warn it cannot be undone', () => {
  const text = cancelDialogText('DS-2026-000001')
  assert.match(text, /^신청번호 DS-2026-000001을\(를\) 취소합니다\./)
  for (const copy of [text, CANCEL_GUIDE]) {
    assert.match(copy, /되돌릴 수 없고/)
    assert.match(copy, /처음부터 새로 작성/)
    assert.doesNotMatch(copy, /점수|배점|순위/)
  }
})
