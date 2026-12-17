import assert from 'node:assert/strict'
import test from 'node:test'

import { CONSENT_STATE_TEXT, groupConsents, type ConsentRecord } from '../src/pages/applicant/consent-history.ts'

// 서버(`api/review.py`의 CONSENT_LABELS)가 주는 이름 그대로.
const LABELS: Record<string, string> = {
  privacy: '서식3 개인정보 수집·이용 동의',
  unique_id: '서식3 고유식별정보 수집·이용 동의',
  third_party: '서식4 개인(신용)정보 제3자 제공 동의',
  admin_info: '서식5 행정정보 공동이용 사전동의',
}

function row(consentType: string, agreed: boolean, agreedAt: string, signatureKind: string | null = null): ConsentRecord {
  return {
    consent_type: consentType,
    label: LABELS[consentType] ?? consentType,
    agreed,
    agreed_at: agreedAt,
    signature_kind: signatureKind,
  }
}

test('form 3 shows once even though it holds two consents', () => {
  const groups = groupConsents([
    row('privacy', true, '2026-12-17T21:00:05'),
    row('unique_id', true, '2026-12-17T21:00:05'),
    row('third_party', true, '2026-12-17T21:00:05'),
    row('admin_info', true, '2026-12-17T21:00:05', 'electronic'),
  ])
  assert.deepEqual(groups.map((group) => group.key), ['서식3', '서식4', '서식5'])
  assert.equal(groups[0].label, '서식3 개인정보 수집·이용 동의, 고유식별정보 수집·이용 동의')
  assert.equal(groups[1].label, '서식4 개인(신용)정보 제3자 제공 동의')
  assert.equal(groups[2].label, '서식5 행정정보 공동이용 사전동의')
  assert.equal(groups.filter((group) => group.label.startsWith('서식3')).length, 1)
  assert.deepEqual(groups.map((group) => group.state), ['agreed', 'agreed', 'agreed'])
  assert.deepEqual(groups.map((group) => group.signatureKind), [null, null, 'electronic'])
  assert.deepEqual(groups.map((group) => group.declined), [[], [], []])
})

test('forms follow the apply flow order whatever order the server saved them in', () => {
  const groups = groupConsents([
    row('admin_info', true, '2026-12-17T21:00:01', 'handwritten'),
    row('unique_id', true, '2026-12-17T21:00:02'),
    row('third_party', true, '2026-12-17T21:00:03'),
    row('privacy', true, '2026-12-17T21:00:04'),
  ])
  assert.deepEqual(groups.map((group) => group.key), ['서식3', '서식4', '서식5'])
  // 서식3 안에서도 개인정보가 먼저다(서식의 순서).
  assert.equal(groups[0].label, '서식3 개인정보 수집·이용 동의, 고유식별정보 수집·이용 동의')
  assert.equal(groups[2].signatureKind, 'handwritten')
})

test('a form shows the latest time any of its consents was saved', () => {
  const [form3] = groupConsents([
    row('privacy', true, '2026-12-17T21:00:05'),
    row('unique_id', true, '2026-12-17T21:03:40'),
  ])
  assert.equal(form3.agreedAt, '2026-12-17T21:03:40')
})

test('a half-answered form says which consent was not given', () => {
  const [form3, form4] = groupConsents([
    row('privacy', true, '2026-12-17T21:00:05'),
    row('unique_id', false, '2026-12-17T21:00:06'),
    row('third_party', false, '2026-12-17T21:00:07'),
  ])
  assert.equal(form3.state, 'partial')
  assert.deepEqual(form3.declined, ['고유식별정보 수집·이용 동의'])
  assert.equal(CONSENT_STATE_TEXT[form3.state], '일부 동의')
  assert.equal(form4.state, 'declined')
  assert.deepEqual(form4.declined, [])
  assert.equal(CONSENT_STATE_TEXT[form4.state], '동의하지 않음')
})

test('a repeated consent row counts once, using the last one saved', () => {
  const [form3] = groupConsents([
    row('privacy', false, '2026-12-17T21:00:05'),
    row('unique_id', true, '2026-12-17T21:00:05'),
    row('privacy', true, '2026-12-17T21:05:00'),
  ])
  assert.equal(form3.label, '서식3 개인정보 수집·이용 동의, 고유식별정보 수집·이용 동의')
  assert.equal(form3.state, 'agreed')
  assert.equal(form3.agreedAt, '2026-12-17T21:05:00')
})

test('a consent without a form number keeps its own line after the forms', () => {
  const groups = groupConsents([
    row('marketing', true, '2026-12-17T21:00:01'),
    row('third_party', true, '2026-12-17T21:00:02'),
  ])
  assert.deepEqual(groups.map((group) => [group.key, group.label]), [
    ['서식4', '서식4 개인(신용)정보 제3자 제공 동의'],
    ['marketing', 'marketing'],
  ])
})

test('no consents, no lines', () => {
  assert.deepEqual(groupConsents([]), [])
})
