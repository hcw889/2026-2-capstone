import assert from 'node:assert/strict'
import test from 'node:test'

import { adminConsentChanged, canSaveConsentsNow, consentPayloads, type ConsentDraft } from '../src/forms/consent-payload.ts'

const empty: ConsentDraft = {
  consent: { privacy: '', uniqueId: '', thirdParty: '' },
  form5: { agree: '', signature: '', signatureScanUploaded: false },
  signMode: '화면에 서명',
  paperAdmin: false,
}

test('only chosen consents are sent, each with its agreement flag', () => {
  // 재현: 서식3에서 '동의함'만 고르고 새로고침하면 동의가 비어 있었다. 고르는 즉시 이 본문으로 저장한다.
  const draft = { ...empty, consent: { privacy: '동의함', uniqueId: '동의하지 않음', thirdParty: '' } }
  assert.deepEqual(consentPayloads(draft), [
    { consent_type: 'privacy', agreed: true },
    { consent_type: 'unique_id', agreed: false },
  ])
  assert.deepEqual(consentPayloads(empty), [])
})

test('the administrative consent carries the on-screen signature or the handwritten kind', () => {
  const signed = { ...empty, form5: { agree: '동의함', signature: 'data:image/png;base64,AAAA', signatureScanUploaded: false } }
  assert.deepEqual(consentPayloads(signed), [{
    consent_type: 'admin_info', agreed: true, signature_data_url: 'data:image/png;base64,AAAA', signature_kind: 'electronic',
  }])
  const handwritten = { ...signed, signMode: '서명 이미지 올리기' as const }
  assert.deepEqual(consentPayloads(handwritten), [{
    consent_type: 'admin_info', agreed: true, signature_data_url: undefined, signature_kind: 'handwritten',
  }])
  assert.deepEqual(consentPayloads({ ...signed, paperAdmin: true }), [])
})

test('a handwritten consent waits for its uploaded image before an immediate save', () => {
  const waiting = { ...empty, signMode: '서명 이미지 올리기' as const, form5: { agree: '동의함', signature: '', signatureScanUploaded: false } }
  assert.equal(canSaveConsentsNow(waiting), false)
  assert.equal(canSaveConsentsNow({ ...waiting, form5: { ...waiting.form5, signatureScanUploaded: true } }), true)
  assert.equal(canSaveConsentsNow({ ...waiting, paperAdmin: true }), true)
  assert.equal(canSaveConsentsNow({ ...waiting, form5: { ...waiting.form5, agree: '' } }), true)
  assert.equal(canSaveConsentsNow({ ...waiting, signMode: '화면에 서명' }), true)
})

test('only agreement and signature changes in form 5 trigger a consent save', () => {
  const before = { agree: '동의함', signature: 'a', signatureScanUploaded: false }
  assert.equal(adminConsentChanged(before, { ...before }), false)
  assert.equal(adminConsentChanged(before, { ...before, agree: '동의하지 않음' }), true)
  assert.equal(adminConsentChanged(before, { ...before, signature: '' }), true)
  assert.equal(adminConsentChanged(before, { ...before, signatureScanUploaded: true }), true)
})
