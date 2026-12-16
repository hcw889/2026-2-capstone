/**
 * 서식3·4 동의와 서식5 행정정보 동의를 `POST /api/applications/{id}/consents` 본문으로 만든다.
 *
 * 서버는 이 요청마다 그 신청의 동의를 모두 지우고 다시 쓰므로, 매번 지금 고른 동의 전체를 보낸다.
 * 2026-12-16(A2)부터 동의를 고르는 즉시 저장하므로 전체 저장(flush)과 즉시 저장이 같은 본문을 쓴다.
 */
import type { ConsentPayload } from '../api.ts'
import type { ConsentValue } from './consent-model.ts'
import type { Form5Value, SignMode } from './form5-model.ts'

export interface ConsentDraft {
  consent: ConsentValue
  form5: Pick<Form5Value, 'agree' | 'signature' | 'signatureScanUploaded'>
  signMode: SignMode
  /** 서식5를 종이(스캔본)로 내면 행정정보 동의는 온라인 기록에서 뺀다. */
  paperAdmin: boolean
}

const CHOSEN = new Set(['동의함', '동의하지 않음'])

export function consentPayloads({ consent, form5, signMode, paperAdmin }: ConsentDraft): ConsentPayload[] {
  const electronic = signMode === '화면에 서명'
  const rows: Array<[string, ConsentPayload]> = [
    [consent.privacy, { consent_type: 'privacy', agreed: consent.privacy === '동의함' }],
    [consent.uniqueId, { consent_type: 'unique_id', agreed: consent.uniqueId === '동의함' }],
    [consent.thirdParty, { consent_type: 'third_party', agreed: consent.thirdParty === '동의함' }],
  ]
  if (!paperAdmin) rows.push([form5.agree, {
    consent_type: 'admin_info',
    agreed: form5.agree === '동의함',
    signature_data_url: electronic ? form5.signature : undefined,
    signature_kind: electronic ? 'electronic' : 'handwritten',
  }])
  return rows.filter(([choice]) => CHOSEN.has(choice)).map(([, payload]) => payload)
}

/**
 * 즉시 저장해도 되는지. 서명 이미지 올리기를 골랐는데 아직 이미지가 없으면 서버가 400으로 거절하므로
 * 이미지를 올릴 때까지 기다린다(저장 전 변경으로 남고, 전체 저장 때 서버 안내가 나온다).
 */
export function canSaveConsentsNow({ form5, signMode, paperAdmin }: ConsentDraft): boolean {
  if (paperAdmin || signMode === '화면에 서명') return true
  return !CHOSEN.has(form5.agree) || form5.signatureScanUploaded
}

/** 서식5 값이 바뀌었을 때 동의 기록에 영향을 주는 값이 바뀌었는지. */
export function adminConsentChanged(
  before: ConsentDraft['form5'],
  after: ConsentDraft['form5'],
): boolean {
  return before.agree !== after.agree || before.signature !== after.signature
    || before.signatureScanUploaded !== after.signatureScanUploaded
}
