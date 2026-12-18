import { useState } from 'react'
import { postSupplementRequest, type SupplementPolicy } from '../../api.ts'
import { MAX_SUPPLEMENT_REASON, supplementRequestError } from './supplement-model.ts'

export function SupplementRequestForm({ applicationId, role, revision, policy, disabled, reason, setReason, onRequested }: {
  applicationId: number; role: string; revision: number | null; policy: SupplementPolicy; disabled: boolean
  reason: string; setReason: (value: string) => void
  onRequested: (previousRevision: number) => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const draftError = !reason.trim() ? '요청 내용을 입력해 주세요.' : ''
  const send = async () => {
    if (draftError || revision === null || busy) return
    setBusy(true); setMessage('')
    try {
      await postSupplementRequest(applicationId, reason.trim(), role, revision)
      setReason('')
      await onRequested(revision)
    } catch (error) {
      setMessage(supplementRequestError(error))
    } finally { setBusy(false) }
  }
  return <fieldset className="supplement-form" disabled={disabled || busy}>
    <legend>보완 요청</legend>
    <p className="muted">신청자는 요청 후 {policy.days}일 동안 마이페이지에서 신청서를 수정하거나 필요한 서류만 다시 올릴 수 있습니다.</p>
    <label>신청자에게 보낼 메시지
      <textarea rows={3} maxLength={MAX_SUPPLEMENT_REASON} value={reason}
        placeholder="예) 시험비용을 영수증과 대조해 수정해 주세요."
        onChange={event => setReason(event.target.value)} />
    </label>
    <small>{reason.length}/{MAX_SUPPLEMENT_REASON}자 · 신청자에게 그대로 표시됩니다.</small>
    <div className="supplement-form__actions">
      <button type="button" className="btn btn--primary" disabled={Boolean(draftError) || revision === null || disabled || busy} onClick={() => { void send() }}>보완 요청 보내기</button>
      {draftError && <span className="muted">{draftError}</span>}
    </div>
    {message && <p className="officer__error" role="alert">{message}</p>}
  </fieldset>
}
