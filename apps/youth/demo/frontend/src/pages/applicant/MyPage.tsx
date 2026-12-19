/**
 * 마이페이지 (계획서 3.1절 [7]).
 *
 *   · 진행 상태 5단계: 접수 → 서류검토 → 자격심사 → 선정심사 → 결과발표
 *   · 제출한 서류의 미리보기와 다운로드 (자동 판독 내용은 보이지 않는다)
 *   · 동의 이력 (수기 서명 없이도 '누가 언제 무엇에 동의했는지'가 남는다)
 *   · 신청 취소: 담당자 결정(승인·반려) 전까지. 취소해도 신청은 '취소한 신청'으로 남고 서류·동의 이력도 그대로 보인다.
 *
 * ⚠️ **심사 점수를 표시하지 않는다** (R5.3 / 공고문 "평가결과는 공개하지 않음").
 *    서버 응답(`/status`)에 애초에 점수가 없고, 이 화면도 점수를 계산하지 않는다.
 *    점수 표시를 추가해 달라는 요청이 오면 공고문 문구를 먼저 확인할 것.
 */

import { useEffect, useRef, useState } from 'react'

import { cancelApplication, fetchStatus, submitSupplement, type ApplicationStatus, type SupplementInfo } from '../../api.ts'
import { formatJobInput } from '../../forms/job-input.ts'
import DocumentPagesDialog from '../../components/DocumentPagesDialog.tsx'
import ConfirmDialog from '../../components/ConfirmDialog.tsx'
import DownloadLink from '../../components/DownloadLink.tsx'
import FileLink from '../../components/ApplicantFileLink.tsx'
import { Skeleton, SkeletonLine } from '../../components/Skeleton.tsx'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'
import Icon from '../../components/Icon.tsx'
import Notice from '../../components/Notice.tsx'
import { friendlyError } from '../../lib/error-copy.ts'
import { formatDateTime } from '../../lib/format.ts'
import { HttpError } from '../../lib/http-error.ts'
import { CANCEL_COPY, canCancel, cancelledText, confirmText, isCancelled, settledStatus } from './cancel-model.ts'
import './my-page.css'

export default function MyPage({ applicationId, onStatus, onRestart }: {
  applicationId: number
  onStatus?: (status: ApplicationStatus) => void
  /** 취소한 신청의 '새로 신청하기'. 그 신청 흐름의 처음(본인인증)부터 새 신청을 연다. 없으면 버튼을 보이지 않는다. */
  onRestart?: () => void
}) {
  const [data, setData] = useState<ApplicationStatus | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [cancelError, setCancelError] = useState('')
  const cancelledNotice = useRef<HTMLDivElement>(null)
  const focusCancelled = useRef(false)
  const showSkeleton = useDelayedFlag(!data && !error)

  // 방금 취소했으면 다시 읽은 화면 맨 위의 취소 안내로 포커스를 옮긴다.
  useEffect(() => {
    if (!focusCancelled.current || !isCancelled(data)) return
    focusCancelled.current = false
    cancelledNotice.current?.focus()
  }, [data])

  // 접수 후 다른 창에서 요청이 오면 이미 열린 마이페이지에서도 제출 칸을 연다. 결정·취소한 신청은 다시 읽지 않는다.
  useEffect(() => {
    if (!data || settledStatus(data.status)) return
    let active = true
    let pending = false
    const refresh = async () => {
      if (pending || document.hidden) return
      pending = true
      try {
        const status = await fetchStatus(applicationId)
        if (active) setData(status)
      } catch {
        // 일시적인 통신 오류로 선택해 둔 파일을 지우지 않는다.
      } finally { pending = false }
    }
    const timer = window.setInterval(refresh, 15000)
    window.addEventListener('focus', refresh)
    return () => {
      active = false
      window.clearInterval(timer)
      window.removeEventListener('focus', refresh)
    }
  }, [applicationId, attempt, data])

  useEffect(() => {
    let active = true
    fetchStatus(applicationId)
      .then(status => { if (active) { setData(status); onStatus?.(status) } })
      .catch((e: unknown) => { if (active) setError(friendlyError(e, '신청 현황을 불러오지 못했습니다. 다시 시도해 주세요.')) })
    return () => { active = false }
  }, [applicationId, attempt, onStatus])

  if (error) return <Notice tone="danger" role="alert">{error}<button type="button" className="btn" onClick={() => { setError(''); setAttempt((value) => value + 1) }}>다시 시도하기</button></Notice>
  if (!data) return showSkeleton ? (
    <Skeleton className="mypage mypage__skeleton">
      <section className="mypage__head">
        <div><SkeletonLine width="240px" /><p>신청번호 <SkeletonLine width="110px" /> · 접수 <SkeletonLine width="140px" /></p></div>
        <p className="mypage__call">문의 <SkeletonLine width="100px" /></p>
      </section>
      <ol className="mypage__progress">
        {['접수', '서류검토', '자격심사', '선정심사', '결과발표'].map((label, index) => <li className="mpstep" key={label}><span className="mpstep__no">{index + 1}</span><span className="mpstep__label">{label}</span></li>)}
      </ol>
      <p className="mypage__notice"><SkeletonLine width="74%" /></p>
      <section className="mypage__box"><h3>제출한 서류</h3><ul className="mypage__files">{[0, 1, 2].map((row) => <li key={row}><SkeletonLine width="48%" /></li>)}</ul></section>
      <section className="mypage__box"><h3>동의 이력</h3><table className="mypage__docs mypage__consents"><thead><tr><th>항목</th><th>동의 여부</th><th>일시</th></tr></thead><tbody>{[0, 1, 2].map((row) => <tr key={row}><td data-label="항목"><SkeletonLine width="70%" /></td><td data-label="동의 여부"><SkeletonLine width="60%" /></td><td data-label="일시"><SkeletonLine width="80%" /></td></tr>)}</tbody></table></section>
    </Skeleton>
  ) : null

  const cancelled = isCancelled(data)

  return (
    <div className="mypage">
      <section className="mypage__head">
        <div>
          <h2>{data.program_name}</h2>
          <p>
            신청번호 <strong>{data.application_no}</strong>
            {data.submitted_at && ` · 접수 ${formatDateTime(data.submitted_at)}`}
          </p>
        </div>
        {data.call_center && <p className="mypage__call">문의 <a href={`tel:${data.call_center.replace(/[^+0-9]/g, '')}`}>{data.call_center}</a></p>}
      </section>

      {cancelled && (
        <Notice ref={cancelledNotice} tabIndex={-1} tone="neutral" title={CANCEL_COPY.doneTitle} className="mypage__cancelled" role="status">
          <p>{cancelledText(data.cancelled_at, formatDateTime)}</p>
          {onRestart && <button type="button" className="btn btn--primary" onClick={onRestart}>{CANCEL_COPY.restart}</button>}
        </Notice>
      )}

      {/* 취소한 신청은 심사하지 않으므로 진행 단계와 심사 안내를 보이지 않는다. */}
      {!cancelled && data.progress.length > 0 && <ol className="mypage__progress">
        {data.progress.map((p, i) => (
          <li key={p.label} className={`mpstep mpstep--${p.state}`} aria-current={p.state === 'current' ? 'step' : undefined}>
            <span className="mpstep__no" aria-hidden="true">{p.state === 'done' ? <Icon name="check" size={16} /> : p.state === 'current' ? null : i + 1}</span>
            <span className="mpstep__label">{p.label}</span>{p.state !== 'todo' && <span className="mpstep__state">{p.state === 'current' ? '진행 중' : '완료'}</span>}
          </li>
        ))}
      </ol>}

      {/* 반려는 다른 안내보다 먼저, 담당자가 쓴 사유 그대로 보인다. */}
      {data.rejection && (
        <Notice tone="danger" title="신청이 반려되었습니다" className="mypage__rejection" role="status">
          <p className="mypage__rejection-text">{data.rejection.notice || '담당자 확인 결과 반려되었습니다. 자세한 내용은 문의처로 연락해 주세요.'}</p>
          {data.rejection.decided_at && <p className="mypage__rejection-date">처리일 {formatDateTime(data.rejection.decided_at)}</p>}
        </Notice>
      )}

      {/* 심사 안내는 접지 않고 바로 보인다. 접수 순번은 혼란을 주므로 보이지 않는다(서버 안내 문구에도 순번이 있어 쓰지 않는다). */}
      {!cancelled && data.result_notice && (
        <Notice tone="info" title="심사 안내" className="mypage__guide">
          <ul>
            <li>{data.result_notice}</li>
          </ul>
        </Notice>
      )}

      {!cancelled && data.supplement_withdrawn && !data.supplement && (
        <Notice tone="info" title="담당자가 보완 요청을 취소했습니다." role="status">
          <p>추가 제출이 필요하지 않습니다. 기존 신청과 접수 순번은 그대로 유지됩니다.</p>
        </Notice>
      )}
      {data.supplement && <SupplementPanel key={data.supplement.requested_at + data.supplement.state} request={data.supplement}
        applicationId={applicationId} refresh={() => setAttempt(value => value + 1)} />}

      {/* 항목별 지급 예정액. 점수와 달리 이 값은 신청자에게 보여 주는 것이 맞다. */}
      {data.subsidy && data.subsidy.lines.length > 0 && (
        <section className="mypage__box">
          <h3>신청한 지원 항목<span className="mypage__count">지급 예정 {data.subsidy.total_granted.toLocaleString('ko-KR')}원</span></h3>
          <table className="mypage__docs">
            <thead>
              <tr>
                <th>항목</th>
                <th>영수증 금액</th>
                <th>지급 예정액</th>
              </tr>
            </thead>
            <tbody>
              {data.subsidy.lines.map((line) => (
                <tr key={`${line.item_type}-${line.index}`}>
                  <td data-label="항목">{line.label}{line.linked_interview_index && <small className="subsidy__link-note">면접 {line.linked_interview_index}회차와 연결</small>}</td>
                  <td data-label="영수증 금액">
                    {line.actual_cost
                      ? line.receipt_amount === null
                        ? '미입력'
                        : `${line.receipt_amount.toLocaleString('ko-KR')}원`
                      : '불요'}
                  </td>
                  <td data-label="지급 예정액">
                    <strong>{line.granted_amount.toLocaleString('ko-KR')}원</strong>
                  </td>
                </tr>
              ))}
              <tr>
                <th colSpan={2}>합계</th>
                <td data-label="지급 예정액">
                  <strong>{data.subsidy.total_granted.toLocaleString('ko-KR')}원</strong>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      )}

      <section className="mypage__box">
        <h3>제출한 서류<span className="mypage__count">{data.documents.length}건</span></h3>
        {/* 신청자에게는 낸 파일만 보여 준다. 자동 판독 결과(서류 종류·읽은 값·판정)는 보이지 않는다. 미비 서류는 담당자 확인 뒤 따로 안내한다. */}
        {data.documents.length === 0 ? <p className="mypage__empty">아직 제출한 서류가 없습니다.</p> : (
          <ul className="mypage__files">
            {data.documents.map((d) => (
              <li key={d.document_id}><FileLink url={d.file_url} name={d.file_name} format={d.file_format} /><DownloadLink url={d.file_url} name={d.file_name} /></li>
            ))}
          </ul>
        )}
      </section>

      <section className="mypage__box">
        <h3>동의 이력<span className="mypage__count">{data.consents.length}건</span></h3>
        {/* 다른 목록과 같은 표: 칸 위치가 글자 길이와 상관없이 줄마다 같고, 폰에서는 줄마다 이름표가 붙은 카드가 된다. */}
        {data.consents.length === 0 ? <p className="mypage__empty">아직 동의한 항목이 없습니다.</p> : (
          <table className="mypage__docs mypage__consents">
            <thead>
              <tr>
                <th>항목</th>
                <th>동의 여부</th>
                <th>일시</th>
              </tr>
            </thead>
            <tbody>
              {data.consents.map((c) => (
                <tr key={c.consent_type}>
                  <td data-label="항목">{c.label}</td>
                  <td data-label="동의 여부" className={c.agreed ? 'mypage__agreed' : 'mypage__declined'}>{c.agreed ? '동의함' : '동의하지 않음'}</td>
                  <td data-label="일시" className="mypage__time">
                    {formatDateTime(c.agreed_at)}
                    {c.signature_kind === 'electronic' && ' · 전자서명'}
                    {c.signature_kind === 'handwritten' && ' · 자필서명 스캔'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {/* 되돌릴 수 없는 동작이라 맨 아래에 따로 둔다. 서버가 취소할 수 있다고 할 때만 보인다. */}
      {canCancel(data) && (
        <CancelPanel applicationId={applicationId} applicationNo={data.application_no}
          onCancelled={() => { setCancelError(''); focusCancelled.current = true; setAttempt((value) => value + 1) }}
          onFailed={(message, stale) => { setCancelError(message); if (stale) setAttempt((value) => value + 1) }} />
      )}
      {/* 실패 안내는 칸 밖에 둔다. 그 사이 담당자가 결정해 칸이 사라져도 이유가 남는다. */}
      {cancelError && <Notice tone="danger" role="alert" className="mypage__cancel-error">{cancelError}</Notice>}
    </div>
  )
}

/** 신청 취소 칸. 확인 대화상자를 거쳐 서버에 보낸다. 결과는 부모가 상태를 다시 읽어 보인다. */
function CancelPanel({ applicationId, applicationNo, onCancelled, onFailed }: {
  applicationId: number
  applicationNo: string
  onCancelled: () => void
  /** `stale`: 서버 상태가 화면과 달라 취소할 수 없었다(409). 부모가 상태를 다시 읽는다. */
  onFailed: (message: string, stale: boolean) => void
}) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const opener = useRef<HTMLButtonElement>(null)
  const confirm = async () => {
    setAsking(false)
    if (busy) return
    setBusy(true)
    try {
      await cancelApplication(applicationId)
      onCancelled()
    } catch (e: unknown) {
      setBusy(false)
      onFailed(friendlyError(e, CANCEL_COPY.failed), e instanceof HttpError && e.status === 409)
    }
  }
  return (
    <section className="mypage__box mypage__cancel" aria-labelledby="mypage-cancel-title">
      <h3 id="mypage-cancel-title">{CANCEL_COPY.heading}</h3>
      <p>{CANCEL_COPY.guide}</p>
      <button ref={opener} type="button" className="btn btn--danger" disabled={busy} aria-busy={busy || undefined}
        onClick={() => setAsking(true)}>
        {busy ? CANCEL_COPY.busy : CANCEL_COPY.button}
      </button>
      {asking && (
        <ConfirmDialog title={CANCEL_COPY.confirmTitle} description={confirmText(applicationNo)} tone="danger"
          confirmLabel={CANCEL_COPY.confirmLabel} cancelLabel={CANCEL_COPY.back}
          onConfirm={() => void confirm()} onCancel={() => setAsking(false)} returnFocus={() => opener.current} />
      )}
    </section>
  )
}

function SupplementPanel({ request, applicationId, refresh }: {
  request: SupplementInfo; applicationId: number; refresh: () => void
}) {
  const [files, setFiles] = useState<Record<string, File>>({})
  const [pages, setPages] = useState<{ key: string; label: string; files: File[] } | null>(null)
  const choose = (key: string, file?: File) => {
    const next = { ...files }
    if (file) next[key] = file
    else delete next[key]
    setFiles(next)
    setError('')
    setPages(null)
  }
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submitted = request.state === 'submitted'
  const open = request.state === 'open'
  const [draft, setDraft] = useState<Record<string, string>>({})
  const changes = Object.fromEntries((request.fields ?? []).filter(field =>
    draft[field.key] !== undefined && draft[field.key] !== field.value).map(field => [field.key, draft[field.key]]))
  const ready = request.message ? Object.keys(changes).length > 0 || Object.keys(files).length > 0
    : request.targets.length > 0 && request.targets.every(target => files[target.slot_key])
  const send = async () => {
    if (!open || !ready || busy) return
    setBusy(true)
    setError('')
    try {
      await submitSupplement(applicationId, request, files, changes)
      refresh()
    } catch (e) {
      if (e instanceof HttpError && e.status === 409) {
        refresh()
        return
      }
      setError(friendlyError(e, '보완 서류를 제출하지 못했습니다. 신청 현황을 확인해 주세요.'))
      setBusy(false)
    }
  }
  return (
    <section className={`mypage__supplement mypage__supplement--${request.state}`} aria-label="서류 보완">
      <div className="mypage__countdown">
        <strong>{submitted ? '보완 제출 완료' : request.expired ? '보완 기한 지남' : `보완 요청 · D-${request.days_left}`}</strong>
        <span>{submitted && request.submitted_at ? formatDateTime(request.submitted_at) : `${formatDateTime(request.deadline)}까지`}</span>
      </div>
      {request.message && <p className="mypage__message"><strong>담당자 요청</strong>{request.message}</p>}
      <p role="status">{request.notice}</p>
      {request.changes?.map(change => <p key={change.label}>{change.label} · {change.after}</p>)}
      {open && request.fields?.length ? <details className="mypage__corrections">
        <summary>신청서 수정하기</summary>
        <p>최초 작성본은 보관됩니다. 바꾼 내용만 담당자에게 전달되며 비용 수정 시 지급 예정액도 다시 계산됩니다.</p>
        {request.fields.map(field => <label key={field.key}>
          <span>{field.group} · {field.label}</span>
          <input disabled={busy} maxLength={250} value={draft[field.key] ?? field.value}
            inputMode={field.kind === 'text' ? 'text' : 'numeric'}
            onChange={event => {
              setError('')
              setDraft({ ...draft, [field.key]: event.target.value })
            }}
            onBlur={event => {
              if (field.kind !== 'text' && draft[field.key] !== undefined) {
                setDraft({ ...draft, [field.key]: formatJobInput(field.kind === 'money' ? 'won' : 'date', event.target.value) })
              }
            }} />
        </label>)}
      </details> : null}
      {open && request.message && <strong>보완할 서류만 선택해 주세요.</strong>}
      {request.targets.map(({ slot_key, label, reason }) => (
        <div key={slot_key} className="mypage__target">
          <strong>{label}</strong>
          {reason && <p>{reason}</p>}
          {open && <>
            <input id={`supplement-${slot_key}`} type="file" className="sr-only" multiple accept=".pdf,.png,.jpg,.jpeg" aria-label={`${label} 보완 파일`} disabled={busy}
              onChange={event => {
                const picked = Array.from(event.currentTarget.files ?? [])
                event.currentTarget.value = ''
                if (picked.length > 1) setPages({ key: slot_key, label, files: picked })
                else if (picked.length) choose(slot_key, picked[0])
              }} />
            {files[slot_key] && <p>{files[slot_key].name} <button type="button" className="btn btn--small"
              disabled={busy} onClick={() => choose(slot_key)}>선택 취소</button></p>}
            <div className="mypage__file-actions">
              <label className="btn btn--small" htmlFor={`supplement-${slot_key}`}>{files[slot_key] ? '다른 파일 선택' : '파일 선택'}</label>
              <button type="button" className="btn btn--small" disabled={busy}
                onClick={() => setPages({ key: slot_key, label, files: files[slot_key] ? [files[slot_key]] : [] })}>
                {files[slot_key] ? '쪽 추가하기' : '여러 장 올리기'}
              </button>
            </div>
          </>}
        </div>
      ))}
      {open && pages && <DocumentPagesDialog label={pages.label} initial={pages.files} maxBytes={20 * 1024 * 1024}
        confirmLabel="선택 완료" onClose={() => setPages(null)} onReady={file => choose(pages.key, file)} />}
      {open && <>
        <small>PDF·JPG·PNG 여러 장을 선택할 수 있습니다. 서류당 20MB, 전체 50MB까지 가능합니다.</small>
        <button type="button" className="btn btn--primary" disabled={!ready || busy} onClick={() => void send()}>
          {busy ? '제출 중…' : '보완 제출'}
        </button>
        {error && <p role="alert">{error} <button type="button" className="btn" onClick={refresh}>신청 현황 확인</button></p>}
      </>}
    </section>
  )
}
