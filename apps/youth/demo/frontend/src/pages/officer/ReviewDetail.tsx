/** 취업패키지 담당자가 제출 원본과 신청서 입력 내역을 함께 확인한다. */
import { JOB_LABEL } from './list-tabs.ts'
import { formatDayTime } from '../../posting-format.ts'
import Icon from '../../components/Icon.tsx'
import { Fragment, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import {
  fetchReviewDetail,
  postDecision,
  type SupplementRecord,
  type DecisionKey,
  type FormExport,
  type OfficerDocument,
} from '../../api.ts'
import { Skeleton, SkeletonBlock, SkeletonLine } from '../../components/Skeleton.tsx'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'
import DocumentViewer from './DocumentViewer.tsx'
import { changedFieldDocument, documentName, fieldDocumentTarget, jobDocumentGroups } from './job-documents.ts'
import './job-documents.css'
import { DecisionHistory, ReopenReview } from './ReopenReview.tsx'
import { SupplementRequestForm, WithdrawSupplement } from './SupplementRequest.tsx'
import { useReviewDraft } from './useReviewDraft.ts'
import ReviewSaveStatus from './ReviewSaveStatus.tsx'
import { reviewSaveError } from './review-save.ts'
interface Props {
  applicationId: number
  role: string
  onBack: () => void
  /** 반려는 여기서 바로 처리하지 않고 반려 페이지로 넘긴다. */
  onReject: () => void
  /** 판단이 기록되면 목록을 다시 읽어야 한다. */
  onDecided: () => void
  onReopened: () => void
  /**
   * 열자마자 띄울 서류의 슬롯 키. 목록의 서류 칸을 눌러 들어온 경우에 온다.
   *
   * 없거나 그 슬롯의 서류가 없으면 지금까지처럼 첫 서류를 연다 — 행을 눌러
   * 들어온 경로와 같다.
   */
  initialSlotKey?: string | null
}

/**
 * 작성 서식을 업로드 서류와 같은 모양으로 감싼다 (P7 / R9.3).
 *
 * 뷰어는 `file_url`만 있으면 되므로 판독 결과 자리는 비운다. 서식은 신청자가 화면에
 * 입력한 값이라 판독할 것이 없다. 음수 id를 쓰는 이유는 업로드 서류 id와 섞이지
 * 않게 하기 위해서다 — 탭을 옮길 때 뷰어가 쪽수를 되돌리는 기준이 id다.
 */
function asViewerDoc(form: FormExport, index: number): OfficerDocument {
  return {
    document_id: -(index + 1),
    slot_key: `form:${form.form_no}`,
    label: form.label,
    expected_doc_type: null,
    detected_doc_type: null,
    status: null,
    findings: [],
    file_url: form.file_url,
    file_name: form.file_name,
    file_format: 'pdf',
    page_index: null,
    extracted: {},
    bboxes: {},
    ocr_confidence: null,
    ocr_tier: null,
    ocr_engine: null,
    ocr_fallback_reason: null,
    ocr_quality_note: null,
    declared_issue_date: null,
    uploaded_at: '',
  }
}

export default function ReviewDetail(props: Props) {
  // A draft and every pending response belong to exactly one application and role.
  return <ReviewDetailContent key={`${props.applicationId}:${props.role}`} {...props} />
}

function ReviewDetailContent({
  applicationId,
  role,
  onBack,
  onDecided,
  onReopened,
  onReject,
  initialSlotKey,
}: Props) {
  const [requestText, setRequestText] = useState('')
  const [withdrawReason, setWithdrawReason] = useState<string | null>(null)
  const [reopenReason, setReopenReason] = useState('')
  const draft = useReviewDraft({
    hasPendingInput: Boolean(requestText.trim() || reopenReason.trim() || withdrawReason?.trim()),
    load: () => fetchReviewDetail(applicationId, role),
    write: (decision, memo, expectedRevision) => postDecision(applicationId, { role, decision: decision as DecisionKey, memo, expected_revision: expectedRevision }),
    errorText: reviewSaveError, onSaved: onDecided,
  })
  const { data: detail, memo, busy: saving, loadError: error, editor } = draft
  const [selection, setSelection] = useState<{ group: string; id: number; fromField: boolean } | null>(null)
  const viewer = useRef<HTMLElement>(null)
  const viewerId = useId()
  const [showOriginal, setShowOriginal] = useState(!!initialSlotKey)
  const sections = useRef<HTMLElement>(null)
  const fieldPane = useRef<HTMLElement>(null)
  const showSkeleton = useDelayedFlag(!detail && !error)
  const documentGroups = useMemo(() => detail ? jobDocumentGroups(
    [...detail.documents, ...detail.forms.map(asViewerDoc)], detail.subsidy?.lines ?? [], detail.job_fields,
  ) : [], [detail])

  // 서류에서 입력 내역으로 갈 때만 오른쪽을 움직인다. 입력 내역에서 고르면 읽던 위치를 유지한다.
  useLayoutEffect(() => {
    const pane = fieldPane.current
    if (!pane || selection?.fromField || (!selection && !initialSlotKey) || window.matchMedia('(max-width: 1100px)').matches) return
    const button = pane.querySelector('.panel__body > .job-docs__links button[aria-pressed="true"], .review__job-group .job-docs__links button[aria-pressed="true"]')
    const target = button?.closest('.review__job-group') ?? button?.closest('.panel')
    if (!target) return
    const box = target.getBoundingClientRect()
    const bounds = pane.getBoundingClientRect()
    if (box.top < bounds.top || box.bottom > Math.min(bounds.bottom, window.innerHeight)) {
      pane.scrollTop += box.top - bounds.top - 16
    }
  }, [selection, initialSlotKey, documentGroups])

  if (error) return <div><button type="button" className="review__back" onClick={onBack}>← 신청 목록</button><p className="officer__error" role="alert">{error} <button type="button" className="btn" onClick={() => void editor.check()}>다시 시도</button></p></div>
  if (!detail) return showSkeleton ? (
    <Skeleton className="review__skeleton">
      <div className="review__head review__skeleton-header">
        <button type="button" className="review__back" disabled aria-disabled="true">← 신청 목록</button>
        <span>접수번호 <SkeletonLine width="94px" /></span><span>신청자 <SkeletonLine width="118px" /></span><span>지역 <SkeletonLine width="88px" /></span><span>접수 <SkeletonLine width="124px" /></span>
      </div>
      <div className="review__skeleton-split">
        <div className="review__left review__skeleton-left"><nav className="review__tabs review__skeleton-tabs">{Array.from({ length: 5 }, (_, i) => <button key={i} type="button" className="review__tab" disabled aria-disabled="true"><SkeletonLine width="68%" /></button>)}</nav><SkeletonBlock className="review__skeleton-page" /></div>
        <div className="review__right review__skeleton-right">{['신청서 입력 내역', '지원 항목별 지급 내역', '담당자 처리'].map((title, index) => <section className="panel" key={title}><h3 className="panel__title">{title}</h3><div className="panel__body review__skeleton-panel">{Array.from({ length: index === 1 ? 6 : index === 4 ? 5 : 3 }, (_, i) => <SkeletonLine key={i} width={i % 3 ? '82%' : '96%'} />)}</div></section>)}</div>
      </div>
    </Skeleton>
  ) : null

  const selectedGroup = documentGroups.find(group => group.key === selection?.group)
  const activeGroup = selectedGroup ?? documentGroups.find(group =>
    group.documents.some(doc => doc.slot_key === initialSlotKey)) ?? documentGroups[0]
  const viewing = activeGroup?.documents.find(doc => selectedGroup
    ? doc.document_id === selection?.id
    : doc.slot_key === initialSlotKey) ?? activeGroup?.documents[0]
  const showDocument = (group: string, doc: OfficerDocument, fromField = false) => {
    setSelection({ group, id: doc.document_id, fromField })
    if (fromField && window.matchMedia('(max-width: 1100px)').matches) {
      setShowOriginal(true)
      requestAnimationFrame(() => {
        sections.current?.scrollIntoView({ block: 'start' })
        viewer.current?.focus({ preventScroll: true })
      })
    }
  }
  const shortcuts = (key: string, slot?: string) => {
    const group = documentGroups.find(item => item.key === key)
    const docs = group?.documents.filter(doc => !slot || doc.slot_key === slot)
    if (!group || !docs?.length) return null
    return <div className="job-docs__links" role="group" aria-label={`${group.label} 서류 열기`}>
      {docs.map(doc => <button type="button" key={doc.document_id} aria-controls={viewerId}
        aria-label={`${group.label} ${documentName(doc)} 열기`}
        aria-pressed={activeGroup === group && viewing?.document_id === doc.document_id}
        onClick={() => showDocument(group.key, doc, true)}>{documentName(doc)} 열기</button>)}
    </div>
  }
  const fields = detail.job_fields ?? []
  const changeButton = (key?: string) => {
    const source = key && changedFieldDocument(documentGroups, key)
    return source ? shortcuts(source.group, source.doc.slot_key) : null
  }
  const supplement = detail.supplement
  const previousRequests = supplement?.history ?? detail.closed_supplement_history ?? []
  const groups = [...new Set(fields.map(field => field.group))]
  const final = detail.job_queue === 'selected' || detail.job_queue === 'rejected'

  return (
    <div className="review job-review" data-pane={showOriginal && activeGroup ? 'original' : 'fields'}>
      <header className="review__head">
        <button type="button" className="review__back" onClick={onBack}>
          <Icon name="chevronLeft" size={17} />신청 목록
        </button>
        <div className="job-review__identity">
          <div className="job-review__applicant">
            <strong className="review__name">{detail.name}</strong>
            <span className="review__job-state alist__chip alist__chip--job">{JOB_LABEL[detail.job_queue ?? 'applied']}</span>
          </div>
          <span className="review__no">{detail.application_no}</span>
        </div>
        <div className="job-review__meta">
          <span>{detail.region} {detail.town}</span>
          <span>접수 {formatDayTime(detail.submitted_at)}</span>
          {detail.criteria_version != null && <span>적용 기준 v{detail.criteria_version}</span>}
          {detail.identity && (
            <span
              className={
                detail.identity.verified ? 'review__id review__id--ok' : 'review__id review__id--none'
              }
            >
              {detail.identity.verified
                ? `본인인증 완료${detail.identity.method === 'demo' ? '(데모)' : ''}${
                    detail.identity.pledge_signed
                      ? detail.identity.pledge_kind === 'uploaded'
                        ? ' · 서약 서명(파일)'
                        : ' · 서약 서명'
                      : ''
                  }`
                : '본인인증 없음'}
            </span>
          )}
        </div>
        <span className="review__spacer" />
        <span className="review__role">{detail.role.name}</span>
      </header>

      {activeGroup && <nav ref={sections} className="job-review__switch" aria-label="검토 화면 전환">
        <button type="button" aria-pressed={!showOriginal} onClick={() => setShowOriginal(false)}>
          <Icon name="pencil" size={17} />검토 내역
        </button>
        <button type="button" aria-pressed={showOriginal} aria-controls={viewerId} onClick={() => setShowOriginal(true)}>
          <Icon name="file" size={17} />제출 원본
        </button>
      </nav>}
      {activeGroup && documentGroups.length > 1 && <nav className="job-docs__groups" aria-label="제출 서류 묶음">
        {documentGroups.map(group => <button type="button" key={group.key}
          aria-controls={viewerId} aria-pressed={group === activeGroup}
          onClick={() => showDocument(group.key, group === activeGroup ? viewing : group.documents[0])}>
          {group.label}<span aria-label={`${group.documents.length}개`}>{group.documents.length}</span>
        </button>)}
      </nav>}
      <div className="review__split">
        <section className="review__left" id={viewerId} ref={viewer} tabIndex={-1} aria-label="제출 원본">
          {activeGroup && <nav className="job-docs__files" aria-label="묶음 안의 서류">
            <strong>{activeGroup.label}</strong>
            {activeGroup.documents.map(doc => <button type="button" key={doc.document_id}
              aria-pressed={viewing === doc} onClick={() => showDocument(activeGroup.key, doc)}>
              {documentName(doc)}
            </button>)}
          </nav>}
          {viewing ? <DocumentViewer
            doc={viewing}
            iconOnlySave
            highlight={null}
          /> : <p className="muted">확인할 원본 서류가 없습니다.</p>}
        </section>

        <section className="review__right" ref={fieldPane}>
          {(supplement || previousRequests.length > 0) && <Panel title="보완 내역">
            {supplement && <div className={`supplement supplement--${supplement.state}`}>
              <div className="job-review__request-status">
                <strong className="job-review__deadline">
                  <Icon name={supplement.state === 'submitted' ? 'checkCircle' : 'clock'} size={17} />
                  {supplement.state === 'submitted' ? '제출 완료'
                    : supplement.state === 'expired' ? '기한 지남' : '신청자 보완 대기 중'}
                </strong>
                {supplement.state === 'submitted'
                  ? <span>제출 일시 · {formatDayTime(supplement.submitted_at)}</span>
                  : <span className="job-review__due">
                    제출 기한 · {formatDayTime(supplement.deadline)}
                    {supplement.state === 'open' && <strong aria-label={`제출 기한까지 ${supplement.days_left}일 남음`}>D-{supplement.days_left}</strong>}
                  </span>}
              </div>
              <RequestRecord record={supplement} changeButton={changeButton} />
            </div>}
            {supplement && detail.supplement_policy?.can_withdraw && <div className="job-review__request-footer">
              <WithdrawSupplement key={detail.revision} applicationId={applicationId} role={role}
                revision={detail.revision} disabled={saving || draft.needsCheck || !!requestText.trim()}
                reason={withdrawReason} setReason={setWithdrawReason}
                onWithdrawn={async revision => {
                  await editor.adoptOwnWrite(revision, '보완 요청을 취소하고 신청 탭으로 되돌렸습니다.',
                    (before, after) => after.job_queue === 'applied' && !after.supplement
                      && !!after.closed_supplement_history?.[0]?.withdrawn_at
                      && JSON.stringify(after.decision) === JSON.stringify(before.decision))
                  onReopened()
                }} />
            </div>}
            {previousRequests.length > 0 && <details className="review__request-history">
              <summary>이전 보완 요청 {previousRequests.length}건</summary>
              {previousRequests.map(record => <RequestRecord key={record.requested_at} record={record} changeButton={changeButton} archived />)}
            </details>}
          </Panel>}
          <Panel title="신청서 입력 내역">
            {shortcuts('forms')}
            {groups.map(group => {
              const values = fields.filter(field => field.group === group)
              const target = fieldDocumentTarget(values[0].key)
              return <div className="review__job-group" key={group}>
                <div className="job-docs__heading"><h4>{group}</h4>{target && shortcuts(target.group, target.slot)}</div>
                <dl>{values.map(field =>
                  <div key={field.key}>
                    <dt>{field.label}</dt><dd>{field.value || '입력 없음'}</dd>
                  </div>)}</dl>
              </div>
            })}
            {!fields.length && <p>신청서 작성본에서 입력 내용을 확인해 주세요.</p>}
          </Panel>

          {detail.subsidy && detail.subsidy.lines.length > 0 && (
            <Panel title="지원 항목별 지급 예정액">
              <table className="subsidy-view">
                <thead>
                  <tr>
                    <th>항목</th>
                    <th>신청 금액</th>
                    <th>지급 예정액</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.subsidy.lines.map((line) => (
                    <Fragment key={`${line.item_type}-${line.index}`}>
                      <tr>
                        <td>{line.label}{line.linked_interview_index && <small className="subsidy__link-note">면접 {line.linked_interview_index}회차와 연결</small>}</td>
                        <td>
                          {line.actual_cost
                            ? line.receipt_amount === null
                              ? '미입력'
                              : `${line.receipt_amount.toLocaleString('ko-KR')}원`
                            : '불요'}
                        </td>
                        <td>
                          <strong>{line.granted_amount.toLocaleString('ko-KR')}원</strong>
                        </td>
                      </tr>
                      {line.calculation && <tr className="job-review__calculation">
                        <td colSpan={3}>산정 근거 · {line.calculation}</td>
                      </tr>}
                    </Fragment>
                  ))}
                  <tr className="job-review__total">
                    <th colSpan={2}>합계</th>
                    <td>
                      <strong>
                        {detail.subsidy.total_granted.toLocaleString('ko-KR')}원
                      </strong>
                    </td>
                  </tr>
                </tbody>
              </table>
            </Panel>
          )}

          <Panel title="담당자 처리">
            <p className="muted">
              {detail.role.name} · {detail.role.stage} — {detail.role.scope}
            </p>
            {detail.decision.decision && (
              <p className="decided">
                현재 처리 상태: <strong>{detail.decision.label}</strong>{' '}
                <em>{detail.decision.decided_at}</em>
              </p>
            )}
            <DecisionHistory history={detail.decision_history} />
            {final && !draft.needsCheck ? <>
              {detail.decision.memo && <p>담당자 메모 · {detail.decision.memo}</p>}
              <ReopenReview detail={detail} disabled={saving} reason={reopenReason} setReason={setReopenReason}
                onChanged={async revision => {
                  await editor.adoptOwnWrite(revision, '신청으로 되돌렸습니다. 필요한 경우 아래에서 보완 요청을 보내세요.',
                    (before, after) => after.job_queue === 'applied' && after.decision.decision === null
                      && after.decision.memo === before.decision.memo && after.decision_history?.[0]?.revision === revision)
                  onReopened()
                }} />
            </> : <>
              <textarea
                className="memo"
                value={memo}
                rows={3}
                placeholder="담당자 메모 (판단 근거·확인 사항)"
                aria-label="담당자 메모"
                onChange={(e) => editor.edit(e.target.value)}
              />
              <ReviewSaveStatus editor={editor} state={draft} />
            </>}
            {saving && <p role="status">처리 결과와 메모를 저장하고 있습니다.</p>}
            {!final && <div className="actions" aria-busy={saving}>
              {detail.role.actions.filter(a => a.key !== 'hold').map((a) => (
                <button
                  key={a.key}
                  type="button"
                  className={`btn btn--${a.tone}`}
                  disabled={saving || draft.needsCheck || withdrawReason !== null || (a.key === 'approve' && detail.supplement_policy?.can_request && !!requestText.trim())}
                  onClick={() => (a.key === 'reject' ? onReject() : void editor.save(a.key))}
                >
                  {a.key === 'approve' && role === 'province' ? '선정' : a.label}
                </button>
              ))}
            </div>}
            {detail.supplement_policy?.can_request && requestText.trim() && <p className="muted">보완 요청을 보내거나 작성 중인 요청을 지우면 선정할 수 있습니다.</p>}
            {detail.supplement_policy?.can_request && (
              <SupplementRequestForm key={detail.revision} applicationId={applicationId} role={role}
                reason={requestText} setReason={setRequestText}
                revision={detail.revision} policy={detail.supplement_policy} disabled={saving || draft.needsCheck || withdrawReason !== null}
                onRequested={async (previousRevision) => {
                  await editor.adoptOwnWrite(previousRevision, '보완 요청을 보냈습니다. 신청자 마이페이지에 메시지가 표시됩니다.')
                  onDecided()
                }} />
            )}
          </Panel>
        </section>
      </div>
    </div>
  )
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <h3 className="panel__title">{title}</h3>
      <div className="panel__body">{children}</div>
    </section>
  )
}

function RequestRecord({ record, archived = false, changeButton }: {
  record: SupplementRecord
  archived?: boolean
  changeButton: (key?: string) => ReactNode
}) {
  const targets = record.targets.map(target => <p key={target.slot_key}>
    <b>{target.label}</b> {target.reason}{' '}
    {target.file_url && <a href={target.file_url} target="_blank" rel="noopener noreferrer">보완 원본 보기</a>}
  </p>)
  return <section className="review__request-record">
    {archived && <small>{formatDayTime(record.requested_at)} 요청
      {record.withdrawn_at ? ` · ${formatDayTime(record.withdrawn_at)} 요청 취소`
        : record.submitted_at ? ` · ${formatDayTime(record.submitted_at)} 제출` : ' · 미제출 종료'}
    </small>}
    {(record.message || record.targets.length > 0) && <div className="job-review__request-box">
      <div className="job-review__message-head">
        <strong>{record.message ? '신청자에게 보낸 메시지' : '신청자에게 요청한 서류'}</strong>
        {!archived && <span>요청 일시 · {formatDayTime(record.requested_at)}</span>}
      </div>
      {record.message ? <p>{record.message}</p> : targets}
    </div>}
    {record.withdrawn_at && <p><b>취소 사유 · {record.withdrawn_role === 'city' ? '시군' : '도·청년허브센터'}</b> {record.withdraw_reason}</p>}
    {!!record.changes?.length && <div className="job-review__changes">
      <strong>신청자가 보완한 내용</strong>
      {record.changes.map(change => <div className="job-review__change" key={change.key ?? change.label}>
        <div className="job-docs__heading">
          <b>{change.label}</b>
          {changeButton(change.key)}
        </div>
        <p><span>변경 전</span>{change.before || '이전 값 기록 없음'}</p>
        <p><span>변경 후</span>{change.after}</p>
      </div>)}
    </div>}
    {record.message && targets}
  </section>
}
