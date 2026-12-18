/** 취업패키지 담당자가 제출 원본과 신청서 입력 내역을 함께 확인한다. */
import { JOB_LABEL } from './list-tabs.ts'
import { formatDayTime } from '../../posting-format.ts'
import { useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import {
  fetchReviewDetail,
  postDecision,
  type SupplementInfo,
  type DecisionKey,
  type FormExport,
  type OfficerDocument,
} from '../../api.ts'
import { Skeleton, SkeletonBlock, SkeletonLine } from '../../components/Skeleton.tsx'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'
import DocumentViewer from './DocumentViewer.tsx'
import { documentName, fieldDocumentTarget, jobDocumentGroups } from './job-documents.ts'
import './job-documents.css'
import { DecisionHistory, ReopenReview } from './ReopenReview.tsx'
import { SupplementRequestForm } from './SupplementRequest.tsx'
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
  const [reopenReason, setReopenReason] = useState('')
  const draft = useReviewDraft({
    hasPendingInput: Boolean(requestText.trim() || reopenReason.trim()),
    load: () => fetchReviewDetail(applicationId, role),
    write: (decision, memo, expectedRevision) => postDecision(applicationId, { role, decision: decision as DecisionKey, memo, expected_revision: expectedRevision }),
    errorText: reviewSaveError, onSaved: onDecided,
  })
  const { data: detail, memo, busy: saving, loadError: error, editor } = draft
  const [selection, setSelection] = useState<{ group: string; id: number; fromField: boolean } | null>(null)
  const viewer = useRef<HTMLElement>(null)
  const viewerId = useId()
  const fieldPane = useRef<HTMLElement>(null)
  const showSkeleton = useDelayedFlag(!detail && !error)
  const documentGroups = useMemo(() => detail ? jobDocumentGroups(
    [...detail.documents, ...detail.forms.map(asViewerDoc)], detail.subsidy?.lines ?? [], detail.job_fields,
  ) : [], [detail])

  // 서류에서 입력 내역으로 갈 때만 오른쪽을 움직인다. 입력 내역에서 고르면 읽던 위치를 유지한다.
  useLayoutEffect(() => {
    const pane = fieldPane.current
    if (!pane || selection?.fromField || (!selection && !initialSlotKey) || window.matchMedia('(max-width: 1100px)').matches) return
    const button = pane.querySelector('.job-docs__links button[aria-pressed="true"]')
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
    // 좁은 화면은 원본이 입력 내역 위에 있어 바로 보이도록 이동한다.
    if (window.matchMedia('(max-width: 1100px)').matches) {
      viewer.current?.focus({ preventScroll: true })
      viewer.current?.scrollIntoView({ block: 'start' })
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
  const groups = [...new Set(fields.map(field => field.group))]
  const final = detail.job_queue === 'selected' || detail.job_queue === 'rejected'
  const state = JOB_LABEL[detail.job_queue ?? 'applied']

  return (
    <div className="review">
      <header className="review__head">
        <button type="button" className="review__back" onClick={onBack}>
          ← 신청 목록
        </button>
        <strong className="review__name">{detail.name}</strong>
        <span className="review__no">{detail.application_no}</span>
        {detail.criteria_version != null && <span className="review__criteria">적용 기준 v{detail.criteria_version}</span>}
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
        <span className="review__where">
          {detail.region} {detail.town}
        </span>
        <span className="review__when">접수 {formatDayTime(detail.submitted_at)}</span>
        <strong className="review__job-state">{state}</strong>
        <span className="review__spacer" />
        <span className="review__role">{detail.role.name} 화면</span>
      </header>

      {activeGroup && <nav className="job-docs__groups" aria-label="제출 서류 묶음">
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
          {detail.supplement && <Panel title="보완 내역">
            <div className={`supplement supplement--${detail.supplement.state}`}>
              <strong>{detail.supplement.state === 'submitted'
                ? `보완 제출 · ${formatDayTime(detail.supplement.submitted_at)}`
                : `${detail.supplement.expired ? '기한 지남' : '보완요청'} · ${formatDayTime(detail.supplement.deadline)}까지`}</strong>
              <RequestRecord record={detail.supplement} />
              {detail.supplement.history?.length ? <details>
                <summary>이전 보완 요청 {detail.supplement.history.length}건</summary>
                {detail.supplement.history.map(record => <RequestRecord key={record.requested_at} record={record} />)}
              </details> : null}
            </div>
          </Panel>}
          <Panel title="신청서 입력 내역">
            {shortcuts('forms')}
            {groups.map(group => {
              const values = fields.filter(field => field.group === group)
              const target = fieldDocumentTarget(values[0].key)
              return <div className="review__job-group" key={group}>
                <div className="job-docs__heading"><h4>{group}</h4>{target && shortcuts(target.group, target.slot)}</div>
                <dl>{values.map(field =>
                  <div key={field.key}><dt>{field.label}</dt><dd>{field.value || '입력 없음'}</dd></div>)}</dl>
              </div>
            })}
            {!fields.length && <p>신청서 작성본에서 입력 내용을 확인해 주세요.</p>}
          </Panel>

          {detail.subsidy && detail.subsidy.lines.length > 0 && (
            <Panel title="지원 항목별 지급 내역">
              <table className="subsidy-view">
                <thead>
                  <tr>
                    <th>항목</th>
                    <th>신청 금액</th>
                    <th>지급 예정액</th>
                    <th>근거</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.subsidy.lines.map((line) => (
                    <tr key={`${line.item_type}-${line.index}`}>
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
                      <td className="muted">{line.calculation}</td>
                    </tr>
                  ))}
                  <tr>
                    <th colSpan={2}>합계</th>
                    <td colSpan={2}>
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
                  disabled={saving || draft.needsCheck || (a.key === 'approve' && detail.supplement_policy?.can_request && !!requestText.trim())}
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
                revision={detail.revision} policy={detail.supplement_policy} disabled={saving || draft.needsCheck}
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

function RequestRecord({ record }: { record: Pick<SupplementInfo, 'requested_at' | 'message' | 'changes' | 'targets'> }) {
  return <section className="review__request-record">
    <small>{formatDayTime(record.requested_at)} 요청</small>
    {record.message && <p>{record.message}</p>}
    {record.changes?.map(change => <p key={change.label}><b>{change.label}</b> {change.before || '입력 없음'} → {change.after}</p>)}
    {record.targets.map(target => <p key={target.slot_key}>
      <b>{target.label}</b> {target.reason}{' '}
      {target.file_url && <a href={target.file_url} target="_blank" rel="noopener noreferrer">보완 원본 보기</a>}
    </p>)}
  </section>
}
