import assert from 'node:assert/strict'
import test from 'node:test'
import { receiptDetails } from '../src/lib/receipt.ts'

const submission = {
  application_no: 'TEST-001', submitted_at: '2026-04-07T10:00:00', supplement: null, subsidy: null,
  first_come: { enabled: true, position: 2, quota: null, remaining: null, submitted: true, notice: '안내' },
  next_steps: ['다음 절차'], notice: '일반 안내',
}

test('receipt keeps the same facts on submit and refresh without instructions', () => {
  const result = receiptDetails(submission)
  assert.equal(result.position, 2)
  assert.equal(result.amount, undefined)
  assert.equal(result.application_no, submission.application_no)
  assert.ok(!('notice' in result || 'next_steps' in result))
  const restored = {
    application_no: submission.application_no, submitted_at: submission.submitted_at,
    first_come: submission.first_come, supplement: null, subsidy: null, result_notice: '다른 안내',
  }
  assert.deepEqual(receiptDetails(restored), result)
})

test('rejection is flagged independently of receipt details', () => {
  assert.equal(receiptDetails(submission).rejected, false)
  assert.ok(receiptDetails({ ...submission, rejection: { notice: '확인', decided_at: null } }).rejected)
})
