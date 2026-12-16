import { useState } from 'react'
import { postSupplementRequest, type SupplementPolicy } from '../../api.ts'
import { emptyPicks, MAX_SUPPLEMENT_REASON, supplementDraftError, supplementRequestError, supplementTargets, type SupplementPicks } from './supplement-model.ts'

/**
 * 담당자 처리 칸의 '보완 요청'(B1). 서류 칸을 고르고 서류마다 사유를 적어 보낸다.
 * 화면이 보여 준 revision으로만 보내고(CAS), 보낸 뒤에는 서버 상태를 다시 읽는다.
 */
export function SupplementRequestForm({ applicationId, role, revision, policy, disabled, onRequested }: {
  applicationId: number; role: string; revision: number | null; policy: SupplementPolicy; disabled: boolean
  onRequested: (previousRevision: number) => Promise<void>
}) {
  const [picks, setPicks] = useState<SupplementPicks>(() => emptyPicks(policy.slots))
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const draftError = supplementDraftError(policy.slots, picks)
  const pick = (slotKey: string, change: Partial<SupplementPicks[string]>) =>
    setPicks((current) => ({ ...current, [slotKey]: { ...(current[slotKey] ?? { checked: false, reason: '' }), ...change } }))
  const send = async () => {
    if (draftError || revision === null || busy) return
    setBusy(true); setMessage('')
    try {
      await postSupplementRequest(applicationId, supplementTargets(policy.slots, picks), role, revision)
      setPicks(emptyPicks(policy.slots))
      await onRequested(revision)
    } catch (error) {
      setMessage(supplementRequestError(error))
    } finally { setBusy(false) }
  }
  return <fieldset className="supplement-form" disabled={disabled || busy}>
    <legend>보완 요청</legend>
    <p className="muted">보완할 서류를 고르고 서류마다 사유를 적어 주세요. 사유는 신청자에게 그대로 안내됩니다.
      요청한 시각부터 {policy.days}일 동안 제출할 수 있습니다.</p>
    <ul className="supplement-form__slots">{policy.slots.map((slot) => {
      const current = picks[slot.slot_key] ?? { checked: false, reason: '' }
      const id = `supplement-${applicationId}-${slot.slot_key}`
      return <li key={slot.slot_key}>
        <label htmlFor={id}><input id={id} type="checkbox" checked={current.checked}
          onChange={(event) => pick(slot.slot_key, { checked: event.target.checked })} /> {slot.label}{slot.document_id === null && <small className="muted"> (미제출)</small>}</label>
        {current.checked && <input type="text" aria-label={`${slot.label} 보완 사유`} maxLength={MAX_SUPPLEMENT_REASON} value={current.reason}
          placeholder="예) 주소 변동 내역이 포함된 초본을 다시 올려 주세요."
          onChange={(event) => pick(slot.slot_key, { reason: event.target.value })} />}
      </li>
    })}</ul>
    <div className="supplement-form__actions">
      <button type="button" className="btn btn--primary" disabled={Boolean(draftError) || revision === null || disabled || busy} onClick={() => { void send() }}>보완 요청 보내기</button>
      {draftError && <span className="muted">{draftError}</span>}
    </div>
    {message && <p className="officer__error" role="alert">{message}</p>}
  </fieldset>
}
