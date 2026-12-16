import assert from 'node:assert/strict'
import test from 'node:test'

import { LOCK_REASONS, lockReason } from '../src/forms/locked-field.ts'

const verified = { identityVerified: true, householdSize: '1인' }

test('automatic period and deposit checkboxes explain where their value comes from', () => {
  // 재현 R2: 서식2의 거주기간 6칸, 근무기간 4칸, 월 납입액 1칸은 눌러도 반응이 없었다.
  assert.equal(lockReason('residencePeriod.1년 미만', verified), LOCK_REASONS.residencePeriod)
  assert.equal(lockReason('residencePeriod.5년 이상', verified), LOCK_REASONS.residencePeriod)
  assert.equal(lockReason('workPeriod.3년 이상', verified), LOCK_REASONS.workPeriod)
  assert.equal(lockReason('monthlyDeposit.월 10만원', verified), LOCK_REASONS.monthlyDeposit)
})

test('the household count opens only for ten or more members', () => {
  // 재현 R3: '10인 이상(' 괄호 칸은 가구원 수를 고르기 전까지 글자가 들어가지 않았다.
  assert.equal(lockReason('householdSizeCount', verified), LOCK_REASONS.householdSizeCount)
  assert.equal(lockReason('householdSizeCount', { ...verified, householdSize: '' }), LOCK_REASONS.householdSizeCount)
  assert.equal(lockReason('householdSizeCount', { ...verified, householdSize: '10인 이상' }), null)
})

test('name and birth are locked only after identity verification', () => {
  assert.equal(lockReason('name', verified), LOCK_REASONS.identity)
  assert.equal(lockReason('birth', verified), LOCK_REASONS.identity)
  assert.equal(lockReason('name', { ...verified, identityVerified: false }), null)
})

test('written dates are automatic and ordinary fields are not locked', () => {
  assert.equal(lockReason('writtenName', verified), LOCK_REASONS.writtenDate)
  assert.equal(lockReason('written.year', verified), LOCK_REASONS.writtenDate)
  for (const key of ['accountHolder', 'bankName', 'address', 'householdSize.1인', 'gender.남', 'transferIn', 'self_check.1.예']) {
    assert.equal(lockReason(key, verified), null, key)
  }
})
