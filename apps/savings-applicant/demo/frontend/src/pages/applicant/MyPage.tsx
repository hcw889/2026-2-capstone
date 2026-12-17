/**
 * 마이페이지 (계획서 3.1절 [7]).
 *
 *   · 진행 상태 5단계: 접수 → 서류검토 → 자격심사 → 선정심사 → 결과발표
 *   · 올린 서류의 상태, 미리보기와 다운로드 (자동 판독 내용은 보이지 않는다)
 *   · 동의 이력 (수기 서명 없이도 '누가 언제 무엇에 동의했는지'가 남는다). 서식 한 장에 한 줄: 서식3의 두 동의도
 *     한 줄로 묶는다(12-17, `consent-history.ts`).
 *   · 신청 취소 (12-17): 담당자가 승인·반려를 저장하기 전까지. 지우지 않고 '취소'로 남기며 담당자 화면에서 빠진다.
 *
 * 주의: **심사 점수를 표시하지 않는다** (R5.3 / 공고문 "평가결과는 공개하지 않음").
 *    서버 응답(`/status`)에 애초에 점수가 없고, 이 화면도 점수를 계산하지 않는다.
 *    점수 표시를 추가해 달라는 요청이 오면 공고문 문구를 먼저 확인할 것.
 *
 * 단계 표식(.step-marker)과 항목 목록(.fact-list)의 모양은 신청 화면 틀(apply-flow.css)과 함께 쓴다.
 */

import { Fragment, useEffect, useRef, useState } from 'react'

import {
  ApiError, cancelApplication, fetchChecklist, fetchStatus, submitSupplement, uploadDocumentWithProgress,
  type ApplicationStatus, type DocRequirementRow, type SupplementInfo, type UploadedDocument,
} from '../../api.ts'
import ConfirmDialog from '../../components/ConfirmDialog.tsx'
import DownloadLink from '../../components/DownloadLink.tsx'
import FileLink from '../../components/FileLink.tsx'
import Icon from '../../components/Icon.tsx'
import Notice from '../../components/Notice.tsx'
import PhoneLink from '../../components/PhoneLink.tsx'
import StatusBadge from '../../components/StatusBadge.tsx'
import { Skeleton, SkeletonLine } from '../../components/Skeleton.tsx'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'
import { friendlyError } from '../../lib/error-copy.ts'
import { formatBytes, formatDateTime } from '../../lib/format.ts'
import { DateTriple } from '../../forms/FormSheet.tsx'
import { EMPTY_YMD, isCompleteYMD, ymdToISO, type YMD } from '../../forms/ymd.ts'
import { REUPLOAD_GUIDANCE, reuploadFindings } from './reupload-guidance.ts'
import {
  CANCEL_BUSY, CANCEL_BUTTON, CANCEL_DIALOG_TITLE, CANCEL_ERROR_COPY, CANCEL_GUIDE, CANCEL_KEEP, CANCEL_SECTION_TITLE,
  CANCELLED_TITLE, RESTART_BUTTON, canCancel, cancelDialogText, cancelledText, isCancelled,
} from './cancel-model.ts'
import { CONSENT_STATE_TEXT, groupConsents } from './consent-history.ts'
import {
  REPLACE_WARNING, deadlineText, landedDocument, pickProblem, progressText, resubmissionOpen, resubmitSlots,
  type SendPhase,
} from './resubmit-model.ts'
import { SupplementEditor } from './SupplementEditor.tsx'
import './my-page.css'

const LOAD_ERROR_COPY = '신청 내용을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'

type ProgressState = ApplicationStatus['progress'][number]['state']

/** 진행 단계의 상태는 색과 함께 글자로도 알린다. 아직 오지 않은 단계는 글자 없이 번호만 둔다. */
const PROGRESS_STATE: Record<ProgressState, { marker: 'complete' | 'current' | 'waiting'; text: string }> = {
  done: { marker: 'complete', text: '완료' },
  current: { marker: 'current', text: '진행 중' },
  todo: { marker: 'waiting', text: '' },
}

export default function MyPage({ applicationId, onRestart, onCancelled }: {
  applicationId: number
  /** 취소한 뒤 '새로 신청하기': 새 신청으로 처음부터(머리줄 '처음으로'와 같다). */
  onRestart?: () => void
  /** 이 화면에서 신청을 취소했을 때. 신청 화면이 작성 단계로 돌아가는 길을 닫는다. */
  onCancelled?: () => void
}) {
  const [data, setData] = useState<ApplicationStatus | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const showSkeleton = useDelayedFlag(!data && !error)

  // 접수 후 다른 창에서 요청이 오면 이미 열린 마이페이지에서도 제출 칸을 연다.
  useEffect(() => {
    if (!data || data.status === 'draft' || data.status === 'decided' || isCancelled(data)) return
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
      .then((status) => {
        if (active) setData(status)
      })
      .catch((e: unknown) => {
        if (active) setError(friendlyError(e, LOAD_ERROR_COPY))
      })
    return () => {
      active = false
    }
  }, [applicationId, attempt])

  const retry = () => {
    setError('')
    setAttempt((value) => value + 1)
  }

  const draft = data?.status === 'draft'
  const cancelled = isCancelled(data)

  // 신청 취소(12-17). 실패 안내는 버튼이 사라져도(담당자 결정이 먼저 저장된 경우) 남도록 이 화면이 갖는다.
  const [confirmingCancel, setConfirmingCancel] = useState(false)
  const [cancelBusy, setCancelBusy] = useState(false)
  const [cancelError, setCancelError] = useState('')
  const [justCancelled, setJustCancelled] = useState(false)
  const cancelButton = useRef<HTMLButtonElement>(null)
  const cancelledNotice = useRef<HTMLDivElement>(null)
  const confirmCancel = async () => {
    if (cancelBusy) return
    setConfirmingCancel(false)
    setCancelBusy(true)
    setCancelError('')
    try {
      await cancelApplication(applicationId)
      setJustCancelled(true)
      onCancelled?.()
      retry()
    } catch (e) {
      setCancelError(friendlyError(e, CANCEL_ERROR_COPY))
      // 409: 그사이 담당자 결정이 저장됐다. 최신 상태로 다시 그린다(취소 버튼이 사라진다).
      if (e instanceof ApiError && e.status === 409) retry()
    } finally {
      setCancelBusy(false)
    }
  }
  useEffect(() => {
    if (justCancelled && cancelled) cancelledNotice.current?.focus()
  }, [justCancelled, cancelled])

  // 신청 기간 안 다시 올리기(묶음 A4): 서버가 열어 줄 때만 칸 정보(발급일 입력 여부·이름)를 읽는다.
  const canResubmit = resubmissionOpen(data?.resubmission)
  const [slots, setSlots] = useState<Map<string, DocRequirementRow> | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [replaced, setReplaced] = useState<{ label: string; doc: UploadedDocument; recovered: boolean } | null>(null)
  const replacedRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // 닫히면 칸 정보는 그대로 두고 쓰지 않는다(아래 canResubmit으로 거른다).
    if (!canResubmit) return
    let active = true
    fetchChecklist(applicationId)
      .then((checklist) => { if (active) setSlots(resubmitSlots(checklist.items)) })
      .catch(() => { if (active) setSlots(new Map()) })
    return () => { active = false }
  }, [applicationId, canResubmit, attempt])
  useEffect(() => {
    if (replaced) replacedRef.current?.focus()
  }, [replaced])

  return (
    <div className="mypage">
      <section className="card mypage__head" aria-labelledby="mypage-title">
        <h2 id="mypage-title" tabIndex={-1}>마이페이지</h2>
        {data && (
          <>
            <p className="mypage__program">{data.program_name}</p>
            <dl className="dl-inline">
              <div>
                <dt>신청번호</dt>
                <dd>{data.application_no}</dd>
              </div>
              {data.submitted_at && (
                <div>
                  <dt>접수 일시</dt>
                  <dd>{formatDateTime(data.submitted_at)}</dd>
                </div>
              )}
              {data.call_center && (
                <div>
                  <dt>문의</dt>
                  <dd><PhoneLink number={data.call_center} /></dd>
                </div>
              )}
            </dl>
          </>
        )}
      </section>

      {error && (
        <Notice tone="danger" role="alert" title="마이페이지를 열지 못했습니다">
          <p>{error}</p>
          <button type="button" className="btn btn--small" onClick={retry}>
            <Icon name="refresh" size={18} />
            다시 시도
          </button>
        </Notice>
      )}

      {!data && !error && showSkeleton && (
        <Skeleton className="mypage__skeleton" label="신청 내용을 불러오는 중">
          {[0, 1].map((card) => (
            <div className="card mypage__skeleton-card" key={card}>
              <SkeletonLine width="32%" />
              <SkeletonLine width="88%" />
              <SkeletonLine width="64%" />
            </div>
          ))}
        </Skeleton>
      )}

      {data && (
        <>
          {cancelled && (
            <div ref={cancelledNotice} tabIndex={-1} className="mypage__cancelled">
              <Notice tone="neutral" role="status" title={CANCELLED_TITLE}>
                <p>{cancelledText(data.cancelled_at)}</p>
                {onRestart && (
                  <button type="button" className="btn btn--primary btn--small" onClick={onRestart}>{RESTART_BUTTON}</button>
                )}
              </Notice>
            </div>
          )}

          {draft && (
            <Notice tone="info" title="아직 제출하지 않은 신청입니다.">
              신청 화면으로 돌아가 서식 작성과 서류 업로드를 마친 뒤 제출해 주세요. 제출하면 이곳에서 진행 상황을 확인할 수 있습니다.
            </Notice>
          )}

          {!cancelled && <section className="card mypage__section" aria-labelledby="mypage-progress-title">
            <h3 id="mypage-progress-title">진행 상황</h3>
            <ol className="mypage__progress">
              {data.progress.map((step, index) => {
                const { marker, text } = PROGRESS_STATE[step.state] ?? PROGRESS_STATE.todo
                return (
                  <li key={step.label} className={`mpstep is-${marker}`} aria-current={step.state === 'current' ? 'step' : undefined}>
                    <span className={`step-marker step-marker--${marker}`} aria-hidden="true">
                      {marker === 'complete' ? <Icon name="check" size={18} /> : marker === 'waiting' ? index + 1 : null}
                    </span>
                    <span className="mpstep__copy">
                      <span className="mpstep__label">{step.label}</span>
                      {text && <span className="mpstep__state">{text}</span>}
                    </span>
                  </li>
                )
              })}
            </ol>
            {data.result_notice && <Notice tone="neutral">{data.result_notice}</Notice>}
          </section>}

          {data.supplement && <SupplementPanel key={data.supplement.requested_at + data.supplement.state}
            request={data.supplement} applicationId={applicationId} refresh={retry} />}

          <section className="card mypage__section" aria-labelledby="mypage-docs-title">
            <h3 id="mypage-docs-title">{draft || !data.submitted_at ? '올린 서류' : '제출한 서류'}</h3>
            {canResubmit && (
              <Notice tone="info" title="신청 기간 안에는 서류를 다시 올릴 수 있습니다.">
                <p>{deadlineText(data.resubmission?.ends_at)} 다시 올린 서류가 최종 제출 서류가 되고, 이전 서류는 지워집니다.</p>
              </Notice>
            )}
            {replaced && (
              <div ref={replacedRef} tabIndex={-1} className="mypage__replaced" role="status">
                <Notice tone={replaced.doc.status === 'REUPLOAD_REQUIRED' ? 'warning' : 'success'}
                  title={replaced.recovered ? `${replaced.label} 칸에 새 서류가 저장되어 있습니다.` : `${replaced.label}을(를) 새 서류로 바꿨습니다.`}>
                  {replaced.doc.status === 'REUPLOAD_REQUIRED' ? (
                    <>
                      <p>새 서류에서 확인이 필요한 부분이 있습니다. 서류를 확인해 다시 올려 주세요.</p>
                      <ul>
                        {reuploadFindings(replaced.doc.findings).map((finding) => (
                          <li key={finding.code}>{REUPLOAD_GUIDANCE[finding.code]?.title ?? finding.message}</li>
                        ))}
                      </ul>
                    </>
                  ) : <p>이 서류가 최종 제출 서류입니다.</p>}
                </Notice>
              </div>
            )}
            {data.documents.length === 0 ? (
              <p className="mypage__empty">아직 올린 서류가 없습니다.</p>
            ) : (
              <table className="mypage__docs">
                <thead>
                  <tr>
                    <th scope="col">파일</th>
                    <th scope="col">서류 종류</th>
                    <th scope="col">상태</th>
                    <th scope="col">{canResubmit ? '내려받기·다시 올리기' : '다운로드'}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.documents.map((doc) => {
                    const slot = canResubmit ? slots?.get(doc.slot_key) : undefined
                    const label = slot?.label ?? doc.expected_doc_type ?? '서류'
                    return (
                      <Fragment key={doc.document_id}>
                      <tr>
                        <td data-label="파일">
                          <FileLink url={doc.file_url} name={doc.file_name} format={doc.file_format} />
                        </td>
                        <td data-label="서류 종류">{doc.expected_doc_type ?? '-'}</td>
                        <td data-label="상태">
                          <StatusBadge status={doc.status ?? 'UPLOADED'} />
                        </td>
                        <td data-label={canResubmit ? '관리' : '다운로드'}>
                          <div className="mypage__doc-actions">
                            <DownloadLink url={doc.file_url} name={doc.file_name} />
                            {slot && (
                              <button type="button" className="btn btn--small" aria-expanded={editing === doc.slot_key}
                                aria-controls={`resubmit-${doc.slot_key}`} aria-label={`${label} 다시 올리기`}
                                disabled={editing !== null && editing !== doc.slot_key}
                                onClick={() => { setReplaced(null); setEditing(editing === doc.slot_key ? null : doc.slot_key) }}>
                                <Icon name="upload" size={18} />
                                다시 올리기
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                      {slot && editing === doc.slot_key && (
                        <tr className="mypage__resubmit-row">
                          <td colSpan={4}>
                            <ResubmitForm applicationId={applicationId} item={slot} current={doc}
                              onCancel={() => setEditing(null)}
                              onClosed={() => { setEditing(null); retry() }}
                              onDone={(saved, recovered) => { setEditing(null); setReplaced({ label, doc: saved, recovered }); retry() }} />
                          </td>
                        </tr>
                      )}
                      </Fragment>
                    )
                  })}
                </tbody>
              </table>
            )}
          </section>

          <section className="card mypage__section" aria-labelledby="mypage-consents-title">
            <h3 id="mypage-consents-title">동의 이력</h3>
            {data.consents.length === 0 ? (
              <p className="mypage__empty">아직 동의한 항목이 없습니다.</p>
            ) : (
              <ul className="mypage__consents">
                {groupConsents(data.consents).map((group) => (
                  <li key={group.key}>
                    <span className="mypage__consent-label">
                      {group.label}
                      {group.declined.length > 0 && (
                        <span className="mypage__consent-note">동의하지 않은 항목: {group.declined.join(', ')}</span>
                      )}
                    </span>
                    <span className={group.state === 'agreed' ? 'badge badge--success' : 'badge badge--neutral'}>
                      <Icon name={group.state === 'agreed' ? 'check' : 'minus'} size={16} />
                      {CONSENT_STATE_TEXT[group.state]}
                    </span>
                    <span className="mypage__time">
                      {formatDateTime(group.agreedAt)}
                      {group.signatureKind === 'electronic' && ' · 전자서명'}
                      {group.signatureKind === 'handwritten' && ' · 자필서명 스캔'}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {(canCancel(data) || cancelError) && (
            <section className="card mypage__section mypage__cancel" aria-labelledby="mypage-cancel-title">
              <h3 id="mypage-cancel-title">{CANCEL_SECTION_TITLE}</h3>
              {canCancel(data) && <p>{CANCEL_GUIDE}</p>}
              {cancelError && <Notice tone="danger" role="alert">{cancelError}</Notice>}
              {canCancel(data) && (
                <div>
                  <button ref={cancelButton} type="button" className="btn" disabled={cancelBusy}
                    onClick={() => setConfirmingCancel(true)}>
                    {cancelBusy ? CANCEL_BUSY : CANCEL_BUTTON}
                  </button>
                </div>
              )}
            </section>
          )}
          {confirmingCancel && (
            <ConfirmDialog title={CANCEL_DIALOG_TITLE} description={cancelDialogText(data.application_no)}
              confirmLabel={CANCEL_BUTTON} cancelLabel={CANCEL_KEEP} tone="danger"
              onConfirm={() => void confirmCancel()} onCancel={() => setConfirmingCancel(false)}
              returnFocus={() => cancelButton.current} />
          )}
        </>
      )}
    </div>
  )
}

/**
 * 제출한 서류 한 칸을 새 서류로 바꾼다(묶음 A4). 발급일 → 파일 고르기 → 바꾼다는 확인 → 올리기·판독 진행 → 결과.
 * 업로드는 신청 화면과 같은 요청(`uploadDocumentWithProgress`)이고 서버도 같은 판정을 한다.
 * 응답을 놓치면(시간 초과·통신 끊김) 그 칸의 서류 번호가 바뀌었는지 다시 읽어 저장 여부를 판단한다.
 */
function ResubmitForm({ applicationId, item, current, onCancel, onClosed, onDone }: {
  applicationId: number
  item: DocRequirementRow
  current: UploadedDocument
  onCancel: () => void
  onClosed: () => void
  /** `recovered`: 응답을 놓쳤지만 칸의 서류 번호가 바뀐 것을 확인했다(방금 고른 파일이라고 단정하지 않는다). */
  onDone: (saved: UploadedDocument, recovered: boolean) => void
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const [declared, setDeclared] = useState<YMD>(EMPTY_YMD)
  const [file, setFile] = useState<File | null>(null)
  const [problem, setProblem] = useState('')
  const [phase, setPhase] = useState<SendPhase | null>(null)
  const [sent, setSent] = useState({ loaded: 0, total: 0 })
  const [error, setError] = useState('')
  useEffect(() => { heading.current?.focus() }, [])

  const basisLabel = item.date_basis_label || '발급일'
  const dateFilled = !!(declared.y && declared.m && declared.d)
  const dateReady = !item.check_declared_date || isCompleteYMD(declared)
  const dateError = item.check_declared_date && dateFilled && !isCompleteYMD(declared)
    ? `${basisLabel}을 다시 확인해 주세요. 연도 네 자리와 달력에 있는 날짜를 입력해 주세요.` : ''
  const busy = phase !== null
  const formId = `resubmit-${item.slot_key}`

  const send = async () => {
    if (!file || !dateReady || busy) return
    setError('')
    setPhase('sending')
    setSent({ loaded: 0, total: file.size })
    try {
      const saved = await uploadDocumentWithProgress(applicationId, item.slot_key, file,
        item.check_declared_date ? ymdToISO(declared) : '', {
          onProgress: (loaded, total) => setSent({ loaded, total }),
          onSent: () => setPhase('reading'),
        })
      onDone(saved, false)
    } catch (e) {
      const missed = (e instanceof ApiError && e.status === 0) || (e instanceof DOMException && e.name === 'TimeoutError')
      if (missed) {
        try {
          const landed = landedDocument(current.document_id, (await fetchStatus(applicationId)).documents, item.slot_key)
          if (landed) { onDone(landed, true); return }
        } catch { /* 다시 읽지 못하면 아래 안내로 다시 올리게 한다. */ }
        setError('서버의 응답을 받지 못했습니다. 지금 서류는 그대로입니다. 다시 올려 주세요.')
      } else if (e instanceof ApiError && e.status === 409) {
        setError('신청 기간이 끝났거나 담당자 검토가 시작되어 서류를 바꿀 수 없습니다. 지금 서류가 그대로 제출됩니다.')
        setPhase(null)
        onClosed()
        return
      } else {
        setError(friendlyError(e, '서류를 다시 올리지 못했습니다. 지금 서류는 그대로입니다. 잠시 후 다시 시도해 주세요.'))
      }
      setPhase(null)
    }
  }

  return (
    <div className="mypage__resubmit" id={formId}>
      <h4 ref={heading} tabIndex={-1}>{item.label} 다시 올리기</h4>
      <p className="mypage__resubmit-now">지금 서류: {current.file_name}</p>
      {item.check_declared_date && (
        <div className="field">
          <span className="field__label">서류에 적힌 {basisLabel}</span>
          <DateTriple variant="ui" value={declared} onChange={setDeclared} ariaPrefix={`${item.label} ${basisLabel}`}
            idPrefix={`${formId}-date`} invalid={!!dateError} describedBy={dateError ? `${formId}-date-error` : undefined}
            readOnly={busy} />
          {dateError && <p className="field__error" id={`${formId}-date-error`}><Icon name="alertCircle" size={18} />{dateError}</p>}
        </div>
      )}
      <input ref={input} type="file" hidden accept={item.accept.map((format) => `.${format}`).join(',')}
        onChange={(event) => {
          const picked = event.target.files?.[0] ?? null
          event.target.value = ''
          if (!picked) return
          const reason = pickProblem(picked)
          setProblem(reason)
          setFile(reason ? null : picked)
          setError('')
        }} />
      {!file ? (
        <div className="mypage__resubmit-actions">
          <button type="button" className="btn" disabled={!dateReady} onClick={() => input.current?.click()}>
            <Icon name="upload" size={18} />
            {dateReady ? '새 파일 선택' : `${basisLabel}을 먼저 입력해 주세요`}
          </button>
          <button type="button" className="btn btn--quiet" onClick={onCancel}>취소</button>
        </div>
      ) : (
        <>
          <p className="mypage__resubmit-file">새 파일: <strong>{file.name}</strong> ({formatBytes(file.size)})</p>
          <Notice tone="warning">{REPLACE_WARNING}</Notice>
          <div className="mypage__resubmit-actions">
            <button type="button" className="btn btn--primary" disabled={busy || !dateReady} onClick={() => void send()}>
              {busy ? '바꾸는 중…' : '이 파일로 바꾸기'}
            </button>
            <button type="button" className="btn" disabled={busy} onClick={() => input.current?.click()}>다른 파일 선택</button>
            <button type="button" className="btn btn--quiet" disabled={busy} onClick={onCancel}>취소</button>
          </div>
        </>
      )}
      <p className="mypage__resubmit-progress" role="status" aria-live="polite">
        {phase ? progressText(phase, sent.loaded, sent.total) : ''}
      </p>
      {problem && <Notice tone="danger" role="alert">{problem}</Notice>}
      {error && <Notice tone="danger" role="alert">{error}</Notice>}
      <small>PDF 권장 · JPG, PNG 가능. 올리면 신청할 때와 같은 방식으로 서류를 확인합니다.</small>
    </div>
  )
}

function SupplementPanel({ request, applicationId, refresh }: {
  request: SupplementInfo; applicationId: number; refresh: () => void
}) {
  const [files, setFiles] = useState<Record<string, File>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submitted = request.state === 'submitted'
  const open = request.state === 'open'
  const ready = request.targets.length > 0 && request.targets.every(target => files[target.slot_key])
  const send = async () => {
    if (!open || !ready || busy) return
    setBusy(true)
    setError('')
    try {
      await submitSupplement(applicationId, request, files)
      refresh()
    } catch (e) {
      setError(friendlyError(e, '보완 서류를 제출하지 못했습니다. 신청 현황을 확인해 주세요.'))
      setBusy(false)
    }
  }
  return (
    <section className={`mypage__supplement mypage__supplement--${request.state}`} aria-label="신청 보완">
      <div className="mypage__countdown">
        <strong>{submitted ? '보완 제출 완료' : request.expired ? '보완 기한 지남' : `보완 요청 · D-${request.days_left}`}</strong>
        <span>{submitted && request.submitted_at ? formatDateTime(request.submitted_at) : `${formatDateTime(request.deadline)}까지`}</span>
      </div>
      {open && request.days_note && <small>보완 기간 {request.days}일 ({request.days_note})</small>}
      {request.message && <p className="mypage__message"><strong>담당자 요청</strong> {request.message}</p>}
      <p role="status">{request.notice}</p>
      {open && request.message && <SupplementEditor applicationId={applicationId} request={request} refresh={refresh} />}
      {request.targets.map(({ slot_key, label, reason }) => (
        <div key={slot_key} className="mypage__target">
          <strong>{label}</strong>
          <p>{reason}</p>
          {open && <input type="file" accept=".pdf,.png,.jpg,.jpeg" aria-label={`${label} 보완 파일`} disabled={busy}
            onChange={event => {
              const file = event.currentTarget.files?.[0]
              const next = { ...files }
              if (file) next[slot_key] = file
              else delete next[slot_key]
              setFiles(next)
              setError('')
            }} />}
        </div>
      ))}
      {open && !request.message && <>
        <small>PDF·JPG·PNG 파일을 서류당 1개씩 올려 주세요. 파일당 20MB, 전체 50MB까지 가능합니다.</small>
        <button type="button" className="btn btn--primary" disabled={!ready || busy} onClick={() => void send()}>
          {busy ? '제출 중…' : '보완 제출'}
        </button>
        {error && <p role="alert">{error} <button type="button" className="btn" onClick={refresh}>신청 현황 확인</button></p>}
      </>}
    </section>
  )
}
