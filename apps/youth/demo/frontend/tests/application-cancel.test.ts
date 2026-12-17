import assert from 'node:assert/strict'
import test from 'node:test'

import { formatDateTime } from '../src/lib/format.ts'
import {
  CANCEL_COPY, canCancel, cancelledText, confirmText, isCancelled, settledStatus,
} from '../src/pages/applicant/cancel-model.ts'

test('the cancel card appears only when the server says the application can be cancelled', () => {
  assert.equal(canCancel({ status: 'submitted', can_cancel: true }), true)
  assert.equal(canCancel({ status: 'draft', can_cancel: true }), true)
  assert.equal(canCancel({ status: 'decided', can_cancel: false }), false)
  assert.equal(canCancel({ status: 'cancelled', can_cancel: false }), false)
  // 예전 응답(칸 없음)이나 잘못 온 값에서는 보이지 않는다.
  assert.equal(canCancel({ status: 'submitted' }), false)
  assert.equal(canCancel({ status: 'cancelled', can_cancel: true }), false)
  assert.equal(canCancel(null), false)
})

test('a cancelled application is recognised and no longer polled', () => {
  assert.equal(isCancelled({ status: 'cancelled' }), true)
  assert.equal(isCancelled({ status: 'reviewing' }), false)
  assert.equal(isCancelled(undefined), false)
  assert.deepEqual(['draft', 'submitted', 'reviewing', 'decided', 'cancelled'].map(settledStatus),
    [true, false, false, true, true])
})

test('the confirm dialog names the application and states what cannot be undone', () => {
  const text = confirmText('JP-2026-000123')
  assert.equal(text, '신청번호 JP-2026-000123을(를) 취소합니다. 취소하면 되돌릴 수 없고, 이 신청은 심사하지 않습니다. 다시 신청하려면 처음부터 새로 작성해야 합니다.')
  assert.equal(CANCEL_COPY.confirmTitle, '신청을 취소할까요?')
  assert.deepEqual([CANCEL_COPY.back, CANCEL_COPY.confirmLabel, CANCEL_COPY.button], ['돌아가기', '신청 취소하기', '신청 취소하기'])
  assert.match(CANCEL_COPY.guide, /^담당자 결정\(승인·반려\) 전까지는 신청을 취소할 수 있습니다\./)
})

test('the cancelled notice shows when it was cancelled, or says so without a time', () => {
  assert.equal(cancelledText('2026-12-17T23:05:09', formatDateTime),
    '2026. 12. 17. 오후 11:05에 신청을 취소했습니다. 이 신청은 심사하지 않습니다.')
  assert.equal(cancelledText(null, formatDateTime), '신청을 취소했습니다. 이 신청은 심사하지 않습니다.')
  assert.equal(CANCEL_COPY.doneTitle, '취소한 신청입니다.')
})

test('no score, rank or internal wording leaks into the applicant copy', () => {
  const copy = [...Object.values(CANCEL_COPY), confirmText('X'), cancelledText(null, (v) => v)].join(' ')
  assert.doesNotMatch(copy, /점수|배점|순위|판정|신뢰도/)
})
