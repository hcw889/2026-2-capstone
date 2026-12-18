import { useState } from 'react'
import { reopenReview, type ReviewDetailData } from '../../api.ts'
import { formatDayTime } from '../../posting-format.ts'
import { reviewSaveError } from './review-save.ts'

export function ReopenReview({ detail, disabled, reason, setReason, onChanged }: {
  detail: ReviewDetailData
  disabled: boolean
  reason: string
  setReason: (value: string) => void
  onChanged: (revision: number) => Promise<void>
}) {
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const revision = detail.revision
  async function submit() {
    if (!reason.trim() || busy || disabled || revision === null) return
    setBusy(true)
    setError('')
    try {
      await reopenReview(detail.application_id, detail.role.key, revision, reason.trim())
      setReason('')
      await onChanged(revision)
    } catch (e) {
      setError(reviewSaveError(e))
    } finally {
      setBusy(false)
    }
  }
  if (!detail.can_reopen) return <p className="muted">결과를 처리한 담당자 역할에서 변경할 수 있습니다.</p>
  if (!editing) return <button type="button" className="btn btn--neutral" disabled={disabled || revision === null}
    onClick={() => setEditing(true)}>심사 결과 변경</button>
  return <fieldset className="supplement-form" disabled={disabled || busy}>
    <legend>심사 결과 변경</legend>
    <p>{detail.application_no} 건을 {detail.job_queue === 'selected' ? '선정' : '반려'} 상태에서 신청 탭으로 되돌립니다. 보완 요청은 변경 후 별도로 보내 주세요.</p>
    <label>변경 사유 (필수)
      <textarea rows={3} value={reason} maxLength={300} onChange={e => setReason(e.target.value)}
        placeholder="예) 증빙 보완이 필요한 건을 잘못 처리했습니다." />
    </label>
    <small>기존 결과와 변경 사유는 담당자 이력에만 남습니다. {reason.length}/300자</small>
    <div className="supplement-form__actions">
      <button type="button" className="btn btn--primary" disabled={!reason.trim() || revision === null}
        onClick={() => void submit()}>{busy ? '변경 중…' : '신청으로 되돌리기'}</button>
      <button type="button" className="btn btn--neutral" onClick={() => { setReason(''); setEditing(false); setError('') }}>취소</button>
    </div>
    {error && <p className="officer__error" role="alert">{error} 신청 목록에서 최신 결과를 확인해 주세요.</p>}
  </fieldset>
}

export function DecisionHistory({ history }: { history: ReviewDetailData['decision_history'] }) {
  if (!history?.length) return null
  return <details className="supplement">
    <summary>심사 결과 변경 이력 {history.length}건</summary>
    {history.map(item => <section key={item.revision} className="review__request-record">
      <strong>{item.decision === 'approve' ? '선정' : '반려'} → 신청 · {formatDayTime(item.reopened_at)}</strong>
      <p>변경 사유 · {item.reason}</p>
      <small>{item.role === 'province' ? '도·청년허브센터' : item.role === 'city' ? '시군' : '읍·면·동'}
        {item.decided_at && ' · 기존 처리 ' + formatDayTime(item.decided_at)}</small>
      {item.memo && <p>이전 메모 · {item.memo}</p>}
      {item.notice && <p>이전 반려 안내 · {item.notice}</p>}
    </section>)}
  </details>
}
