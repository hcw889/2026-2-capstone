import assert from 'node:assert/strict'
import test from 'node:test'
import { addSecondRound, canAddSecondRound, formatJobInput, jobInputType, validJobInput } from '../src/forms/job-input.ts'
import type { SubsidyState } from '../src/api.ts'

test('only the two exam dates, photo payment date and photo cost are formatted', () => {
  for (const key of ['job.photo.paymentDate', 'job.certificate.1.date', 'job.certificate.2.date']) {
    assert.equal(jobInputType(key), 'date')
  }
  assert.equal(jobInputType('job.photo.cost'), 'won')
  for (const key of ['accountNo', 'job.certificate.1.exam', 'birth', 'job.applicationDay']) {
    assert.equal(jobInputType(key), undefined)
  }
})

test('typing a date never fills a partial day, and pasted dates use two digits', () => {
  let value = ''
  for (const digit of '2026030') value = formatJobInput('date', value + digit)
  assert.equal(value, '2026.03.0')
  assert.equal(formatJobInput('date', value + '4'), '2026.03.04')
  assert.equal(formatJobInput('date', '2026-3-4'), '2026.03.04')
  assert.equal(formatJobInput('date', '2026년 3월 4일'), '2026.03.04')
  assert.ok(validJobInput('date', '2024.02.29'))
  assert.ok(!validJobInput('date', '2026.02.29'))
  assert.ok(!validJobInput('date', '2026.03.0'))
  assert.ok(validJobInput('date', ''))
})

test('won formatting groups thousands without converting other units or rounding', () => {
  assert.equal(formatJobInput('won', '15000'), '15,000원')
  assert.equal(formatJobInput('won', '001,234,567원'), '1,234,567원')
  assert.equal(formatJobInput('won', '0'), '0원')
  assert.equal(formatJobInput('won', '원'), '')
  assert.ok(!validJobInput('won', '1만원'))
  assert.ok(!validJobInput('won', '-1,000원'))
})

function rounds(item_type = 'certificate', remaining_count = 2) {
  return {
    catalog: [{ item_type, remaining_count, max_count: 2 }],
    selections: [
      { item_type, count: 1, receipts: [32000], linked_interview_indices: [2] },
      { item_type: 'photo', count: 1, receipts: [7000], linked_interview_indices: [null] },
    ],
  } as SubsidyState
}

test('second exam retains the first receipt and other items and does not assign a second amount', () => {
  const state = rounds()
  const selections = addSecondRound(state, 'certificate')
  assert.equal(selections[0].count, 2)
  assert.deepEqual(selections[0].receipts, [32000, null])
  assert.deepEqual(selections[1], state.selections[1])
  assert.equal(state.selections[0].count, 1)
  assert.ok(!canAddSecondRound({ ...state, selections }, 'certificate'))
  assert.ok(!canAddSecondRound({ ...state, selections: [] }, 'certificate'))
  assert.throws(() => addSecondRound(rounds('certificate', 1), 'certificate'))
  assert.throws(() => addSecondRound(state, 'photo'))
})

test('second suit uses the other interview even when the first was linked to interview two', () => {
  assert.deepEqual(addSecondRound(rounds('suit'), 'suit')[0].linked_interview_indices, [2, 1])
})
