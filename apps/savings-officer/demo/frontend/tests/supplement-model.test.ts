import assert from 'node:assert/strict'
import test from 'node:test'
import type { SupplementPolicy, SupplementSlot } from '../src/api.ts'
import { HttpError } from '../src/lib/http-error.ts'
import { supplementChip } from '../src/pages/officer/list-model.ts'
import {
  deadlinePreview, emptyPicks, supplementDraftError, supplementRequestError, supplementStatusText, supplementTargets,
} from '../src/pages/officer/supplement-model.ts'

const SLOTS: SupplementSlot[] = [
  { slot_key: 'resident_abstract', label: '주민등록초본', document_id: 11, required: true },
  { slot_key: 'nhis_payment', label: '건강보험료 납부확인서', document_id: null, required: true },
]
const POLICY: SupplementPolicy = { allowed: true, days: 7, trigger: 'officer', days_note: '데모 추정치', can_request: true, request_roles: ['city'], slots: SLOTS }

test('draft needs at least one slot and a reason for every chosen slot', () => {
  const picks = emptyPicks(SLOTS)
  assert.equal(supplementDraftError(SLOTS, picks), '보완할 서류를 하나 이상 골라 주세요.')
  picks.nhis_payment = { checked: true, reason: '   ' }
  assert.equal(supplementDraftError(SLOTS, picks), '건강보험료 납부확인서의 보완 사유를 적어 주세요.')
  picks.nhis_payment = { checked: true, reason: '가'.repeat(301) }
  assert.match(supplementDraftError(SLOTS, picks) ?? '', /300자 이내/)
  picks.nhis_payment = { checked: true, reason: ' 2025년 10~12월 납부 내역이 보이게 다시 올려 주세요. ' }
  assert.equal(supplementDraftError(SLOTS, picks), null)
  assert.deepEqual(supplementTargets(SLOTS, picks), [{ slot_key: 'nhis_payment', reason: '2025년 10~12월 납부 내역이 보이게 다시 올려 주세요.' }])
})

test('status line keeps the old warning when the policy is off and labels the demo estimate when on', () => {
  assert.equal(supplementStatusText(null, undefined), null)
  assert.equal(supplementStatusText(null, { ...POLICY, allowed: false }), null)
  assert.match(supplementStatusText(null, POLICY) ?? '', /요청하면 7일 안에 보완.*데모 추정치/)
  const open = { days: 7, deadline: '2026-12-22T10:00:00', days_left: 7, hours_left: 168, expired: false, notice: '', state: 'open' as const, days_note: '데모 추정치' }
  assert.equal(supplementStatusText(open, POLICY), '보완 요청 중 · D-7 (2026-12-22 10:00까지, 데모 추정치)')
  assert.equal(supplementStatusText({ ...open, state: 'expired', expired: true, days_left: 0 }, POLICY), '보완 기한 지남 (2026-12-22 10:00까지)')
  assert.equal(supplementStatusText({ ...open, state: 'submitted', submitted_at: '2026-12-20T09:30:00' }, POLICY), '보완 제출됨 (2026-12-20 09:30)')
})

test('list chip shows D-n from the deadline and nothing without a request', () => {
  const now = new Date('2026-12-15T12:00:00')
  assert.deepEqual(supplementChip({ supplement_state: 'open', supplement_deadline: '2026-12-22T11:00:00' }, now), { label: '보완 D-7', tone: 'needs_review' })
  assert.deepEqual(supplementChip({ supplement_state: 'expired', supplement_deadline: '2026-12-14T11:00:00' }, now), { label: '보완 기한 지남', tone: 'fail' })
  assert.deepEqual(supplementChip({ supplement_state: 'submitted', supplement_deadline: null }, now), { label: '보완 제출', tone: 'hold' })
  assert.equal(supplementChip({ supplement_state: 'none', supplement_deadline: null }, now), null)
  assert.equal(supplementChip({}, now), null)
})

test('deadline preview adds whole days in local time', () => {
  assert.equal(deadlinePreview(7, new Date(2026, 11, 15, 9, 5)), '2026-12-22 09:05')
})

test('request errors name the business reason and never claim success', () => {
  assert.match(supplementRequestError(new HttpError(409, 'x', 'SUPPLEMENT_ALREADY_OPEN')), /이미 진행 중/)
  assert.match(supplementRequestError(new HttpError(409, 'x', 'SUPPLEMENT_AFTER_DECISION')), /승인·반려/)
  assert.match(supplementRequestError(new HttpError(409, 'x', 'SUPPLEMENT_NOT_ALLOWED')), /심사 기준에는 보완 요청이 없습니다/)
  assert.match(supplementRequestError(new HttpError(409, 'x', 'REVIEW_REVISION_CONFLICT')), /충돌/)
  assert.match(supplementRequestError(new HttpError(428, 'x')), /428/)
  assert.match(supplementRequestError(new HttpError(403, 'x')), /이 역할에서는/)
  assert.match(supplementRequestError(new HttpError(400, 'x')), /대상과 사유/)
})
