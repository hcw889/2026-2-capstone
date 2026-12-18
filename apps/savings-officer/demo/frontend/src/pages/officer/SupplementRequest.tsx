import { useState } from 'react'
import { postSupplementRequest, type OfficerSupplement, type SupplementRecord, type RoleKey, type SupplementPolicy } from '../../api.ts'
import { deadlinePreview, MAX_SUPPLEMENT_REASON, supplementRequestError, supplementStatusText } from './supplement-model.ts'

function resultText(result: NonNullable<SupplementRecord['previous']>) {
  const label = result.status === 'PASS' ? '적합' : result.status === 'FAIL' ? '확인 필요 (기준 미충족)' : '확인 필요'
  return result.score === null ? label : label + ' (' + result.score + '점)'
}

function RequestRecord({ record }: { record: SupplementRecord }) {
  return <div className="supplement-record">
    <p><b>요청 내용</b> {record.message}</p>
    {record.previous && record.rejudged && <p><b>자동 심사</b> {resultText(record.previous)} → {resultText(record.rejudged)}</p>}
    {record.changes?.length ? <ul className="supplement-status__targets">
      {record.changes.map(change => <li key={change.label}>
        <b>{change.label}</b>{' '}
        {change.before_urls?.length ? change.before_urls.map((url, index) =>
          <a key={url} href={url} target="_blank" rel="noopener noreferrer">기존 원본{index ? ' ' + (index + 1) : ''}</a>
        ) : change.before || '입력 없음'} → {change.after_url
          ? <a href={change.after_url} target="_blank" rel="noopener noreferrer">보완 원본</a>
          : change.after || '입력 없음'}
      </li>)}
    </ul> : null}
  </div>
}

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
      {supplement?.message && <RequestRecord record={supplement} />}
      {supplement?.history?.length ? <details>
        <summary>이전 보완 요청 {supplement.history.length}건</summary>
        {supplement.history.map((record, index) => <div key={index}>
          <strong>{record.requested_at?.replace('T', ' ')} 요청 · {record.submitted_at ? '제출 완료' : '기한 만료'}</strong>
          <RequestRecord record={record} />
        </div>)}
      </details> : null}
      {supplement?.targets && supplement.targets.length > 0 && <ul className="supplement-status__targets">
        {supplement.targets.map((target) => <li key={target.slot_key}><b>{target.label}</b> {target.reason}{' '}
          {target.file_url && <a href={target.file_url} target="_blank" rel="noopener noreferrer">보완 원본 보기</a>}
        </li>)}
      </ul>}
    </div>
  </div>
}

/**
 * 담당자 처리 칸의 '보완 요청'(B1). 신청자에게 공개할 메시지를 보낸다.
 * 화면이 보여 준 revision으로만 보내고(CAS), 보낸 뒤에는 서버 상태를 다시 읽는다.
 */
export function SupplementRequestForm({ applicationId, role, revision, policy, disabled, onRequested }: {
  applicationId: number; role: RoleKey; revision: number | null; policy: SupplementPolicy; disabled: boolean
  onRequested: (previousRevision: number) => Promise<void>
}) {
  const [reason, setReason] = useState('')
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
    <p className="muted">신청자는 마이페이지에서 신청서를 수정하거나 필요한 서류만 교체할 수 있습니다.
      요청하면 {policy.days ?? '-'}일 뒤({policy.days ? deadlinePreview(policy.days) : '-'}경)까지 보완해야 합니다{policy.days_note ? ` (${policy.days_note})` : ''}.</p>
    <label>신청자에게 보낼 메시지
      <textarea rows={3} maxLength={MAX_SUPPLEMENT_REASON} value={reason}
        placeholder="신청서의 가구원 수를 건강보험 자격확인서와 대조해 수정해 주세요."
        onChange={event => setReason(event.target.value)} />
    </label>
    <small className="muted">{reason.length}/{MAX_SUPPLEMENT_REASON}자 · 작성한 내용이 신청자에게 그대로 표시됩니다.</small>
    <div className="supplement-form__actions">
      <button type="button" className="btn btn--primary" disabled={Boolean(draftError) || revision === null || disabled || busy} onClick={() => { void send() }}>보완 요청 보내기</button>
      {draftError && <span className="muted">{draftError}</span>}
    </div>
    {message && <p className="officer__error" role="alert">{message}</p>}
  </fieldset>
}
