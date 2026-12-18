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

test('접수증에 회차별 한도 적용액과 서버 합계를 표시하고 보완 후 금액을 다시 읽는다', () => {
  const line = {
    item_type: 'suit', index: 1, label: '면접정장비 1회차', actual_cost: true,
    unit_cap: 50000, receipt_amount: 73000, granted_amount: 50000, pending: false,
    linked_interview_index: 1, calculation: '',
  }
  const second = { ...line, index: 2, label: '면접정장비 2회차', receipt_amount: 34000, granted_amount: 34000 }
  const subsidy = { lines: [line, second], total_granted: 84000, pending: false, warnings: [] }
  const result = receiptDetails({ ...submission, subsidy })
  assert.deepEqual(result.items, [
    { key: 'suit-1', label: line.label, amount: 50000 },
    { key: 'suit-2', label: second.label, amount: 34000 },
  ])
  assert.equal(result.amount, 84000)
  const updated = receiptDetails({ ...submission, subsidy: {
    ...subsidy, lines: [line, { ...second, granted_amount: 22000 }], total_granted: 72000,
  } })
  assert.equal(updated.items[1].amount, 22000)
  assert.equal(updated.amount, 72000)
  assert.deepEqual(receiptDetails(submission).items, [])
})
