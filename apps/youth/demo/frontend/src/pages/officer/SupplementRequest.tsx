import { useEffect, useId, useRef, useState } from 'react'
import Icon from '../../components/Icon.tsx'
import { postSupplementRequest, withdrawSupplement, type SupplementPolicy } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'
import { reviewSaveError } from './review-save.ts'
import { MAX_SUPPLEMENT_REASON, supplementRequestError } from './supplement-model.ts'

export function WithdrawSupplement({ applicationId, role, revision, disabled, reason, setReason, onWithdrawn }: {
  applicationId: number; role: string; revision: number | null; disabled: boolean
  reason: string | null; setReason: (value: string | null) => void
  onWithdrawn: (previousRevision: number) => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const hint = useId()
  const form = useRef<HTMLFieldSetElement>(null)
  const editing = reason !== null
  useEffect(() => {
    if (!editing) return
    form.current?.querySelector('textarea')?.focus({ preventScroll: true })
    form.current?.scrollIntoView({ block: 'nearest' })
  }, [editing])
  async function submit() {
    if (busy || disabled || !reason?.trim() || revision === null) return
    setBusy(true)
    setError('')
    try {
      await withdrawSupplement(applicationId, role, revision, reason.trim())
      setReason(null)
      await onWithdrawn(revision)
    } catch (e) {
      setError(e instanceof HttpError && e.status === 409
        ? '신청 상태가 달라졌습니다. 신청 목록에서 최신 보완 제출 여부를 확인해 주세요.'
        : reviewSaveError(e))
    } finally { setBusy(false) }
  }
  if (reason === null) return <button type="button" className="btn job-review__withdraw"
    disabled={disabled || revision === null} onClick={() => { setError(''); setReason('') }}>
    보완 요청 취소
  </button>
  return <fieldset ref={form} className="supplement-form job-review__confirm" disabled={disabled || busy}>
    <legend>보완 요청 취소</legend>
    <p>최초 순번을 유지하고 신청 탭으로 돌아갑니다.<br />
      마이페이지에는 추가 제출이 필요 없다고 안내합니다.</p>
    <label>취소 사유 <span>필수</span>
      <textarea required aria-describedby={hint} value={reason} onChange={e => setReason(e.target.value)} rows={3} maxLength={MAX_SUPPLEMENT_REASON}
        placeholder="예) 제출한 원본에서 필요한 내용을 확인했습니다." />
    </label>
    <div className="job-review__hint" id={hint}><Icon name="lock" size={15} />담당자만 볼 수 있습니다.<span>{reason.length}/{MAX_SUPPLEMENT_REASON}자</span></div>
    <div className="supplement-form__actions">
      <button type="button" className="btn btn--neutral" onClick={() => setReason(null)}>요청 유지</button>
      <button type="button" className="btn btn--primary" disabled={!reason.trim() || revision === null}
        onClick={() => void submit()}>{busy ? '취소 중…' : '요청 취소 확정'}</button>
    </div>
    {error && <p className="officer__error" role="alert">{error}</p>}
  </fieldset>
}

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
      {draftError && <span className="muted">{draftError}</span>}
      <button type="button" className="btn btn--primary" disabled={Boolean(draftError) || revision === null || disabled || busy} onClick={() => { void send() }}>보완 요청 보내기</button>
    </div>
    {message && <p className="officer__error" role="alert">{message}</p>}
  </fieldset>
}
