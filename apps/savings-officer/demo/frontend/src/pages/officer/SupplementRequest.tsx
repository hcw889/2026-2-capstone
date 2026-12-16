import { useState } from 'react'
import { postSupplementRequest, type OfficerSupplement, type RoleKey, type SupplementPolicy } from '../../api.ts'
import { deadlinePreview, emptyPicks, MAX_SUPPLEMENT_REASON, supplementDraftError, supplementRequestError, supplementStatusText, supplementTargets, type SupplementPicks } from './supplement-model.ts'

/**
 * 최종 판정 칸의 보완 상태 줄(B1). 정책이 꺼져 있으면 기존 '보완 요청이 없는 사업' 경고를 그대로 보인다.
 */
export function SupplementStatus({ supplement, policy }: { supplement: OfficerSupplement | null | undefined; policy: SupplementPolicy | undefined }) {
  const text = supplementStatusText(supplement, policy)
  if (text === null) {
    return <p className="notice notice--warning" role="note">
      <span className="notice__icon" aria-hidden="true">!</span>
      <span>보완 요청이 없는 사업입니다. 서류가 미비하면 보완 없이 선발에서 제외됩니다.</span>
    </p>
  }
  const tone = supplement?.state === 'expired' ? 'notice--danger' : supplement?.state ? 'notice--warning' : 'notice--info'
  return <div className={`notice ${tone} supplement-status`} role="note" data-supplement-state={supplement?.state ?? 'none'}>
    <span className="notice__icon" aria-hidden="true">!</span>
    <div>
      <strong>{text}</strong>
      {supplement?.notice && <p>{supplement.notice}</p>}
      {supplement?.targets && supplement.targets.length > 0 && <ul className="supplement-status__targets">
        {supplement.targets.map((target) => <li key={target.slot_key}><b>{target.label}</b> {target.reason}{' '}
          {target.file_url && <a href={target.file_url} target="_blank" rel="noopener noreferrer">보완 원본 보기</a>}
        </li>)}
      </ul>}
    </div>
  </div>
}

/**
 * 담당자 처리 칸의 '보완 요청'(B1). 서류 칸을 고르고 서류마다 사유를 적어 보낸다.
 * 화면이 보여 준 revision으로만 보내고(CAS), 보낸 뒤에는 서버 상태를 다시 읽는다.
 */
export function SupplementRequestForm({ applicationId, role, revision, policy, disabled, onRequested }: {
  applicationId: number; role: RoleKey; revision: number | null; policy: SupplementPolicy; disabled: boolean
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
      요청하면 {policy.days ?? '-'}일 뒤({policy.days ? deadlinePreview(policy.days) : '-'}경)까지 보완해야 합니다{policy.days_note ? ` (${policy.days_note})` : ''}.</p>
    <ul className="supplement-form__slots">{policy.slots.map((slot) => {
      const current = picks[slot.slot_key] ?? { checked: false, reason: '' }
      const id = `supplement-${applicationId}-${slot.slot_key}`
      return <li key={slot.slot_key}>
        <label htmlFor={id}><input id={id} type="checkbox" checked={current.checked}
          onChange={(event) => pick(slot.slot_key, { checked: event.target.checked })} /> {slot.label}{slot.document_id === null && <small className="muted"> (미제출)</small>}</label>
        {current.checked && <input type="text" aria-label={`${slot.label} 보완 사유`} maxLength={MAX_SUPPLEMENT_REASON} value={current.reason}
          placeholder="예: 발급일이 공고일 이전입니다. 공고일 이후 발급분으로 다시 올려 주세요."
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
