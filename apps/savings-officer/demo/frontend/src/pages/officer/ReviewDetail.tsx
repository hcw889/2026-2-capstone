import { useRef, useState } from 'react'
import { fetchReviewDetail, postDecision, type BBox, type DecisionKey, type DocStatus, type OfficerDocument, type RoleKey, type ScoreItemRow } from '../../api.ts'
import StatusBadge from '../../components/StatusBadge.tsx'
import AiSummaryCard from './AiSummaryCard.tsx'
import ApplicationFormPanel from './ApplicationFormPanel.tsx'
import DocumentViewer from './DocumentViewer.tsx'
import ScoreCorrection from './ScoreCorrection.tsx'
import ScoreSheet6 from './ScoreSheet6.tsx'
import { editableField, fieldLabel, formatField, plainText, type FieldView } from './field-format.ts'
import FieldCorrectionEditor, { CorrectedValue } from './FieldCorrection.tsx'
import { selectOfficerDocument } from './list-model.ts'
import { useReviewDraft } from './useReviewDraft.ts'
import { reviewSaveError } from './review-save.ts'
import ReviewSaveStatus from './ReviewSaveStatus.tsx'
import { readingNotes, sourceReviewStatus } from './ocr-field-caution.ts'
import './ocr-field-caution.css'
import { tiebreakParts } from './tiebreak.ts'
import { groupedReasons, primaryReason, reasonView, type ReasonLike } from './reason-view.ts'
import { readingSourceLine } from './reading-source.ts'
import { SupplementRequestForm, SupplementStatus } from './SupplementRequest.tsx'

interface Props {
  role: RoleKey
  applicationId: number
  documentId: number | null
  slotKey: string | null
  onBack: () => void
  onSelect: (documentId: number, slotKey: string) => void
}

const TAB_STATUS: Record<DocStatus, { icon: string; label: string }> = {
  PASS: { icon: '✓', label: '적합' },
  NEEDS_REVIEW: { icon: '?', label: '확인필요' },
  FAIL: { icon: '!', label: '부적합' },
}

const BUTTON_TONE: Record<string, string> = {
  primary: 'btn btn--primary',
  danger: 'btn btn--danger',
  neutral: 'btn',
}

/** 판독 결과 한 칸. JSON 값은 field-format에서 문장·목록·표로 풀어 온다. */
function FieldValue({ view }: { view: Exclude<FieldView, { kind: 'hidden' }> }) {
  const notes = view.notes?.length ? <ul className="field-value__notes">{view.notes.map((note) => <li key={note}>{note}</li>)}</ul> : null
  if (view.kind === 'text') return <div className="field-value"><span>{view.text}</span>{notes}</div>
  if (view.kind === 'list') return <div className="field-value"><ul className="field-value__list">{view.items.map((item, index) => <li key={index}>{item}</li>)}</ul>{notes}</div>
  if (view.kind === 'pairs') return <div className="field-value"><dl className="field-value__pairs">{view.rows.map(([name, value], index) => <div key={index}>
    <dt>{name}</dt><dd>{value}</dd>
  </div>)}</dl>{notes}</div>
  return <div className="field-value">
    <div className="field-value__scroll"><table className="field-value__table">
      <thead><tr>{view.head.map((head) => <th key={head} scope="col">{head}</th>)}</tr></thead>
      <tbody>{view.rows.map((row, index) => <tr key={index}>{row.map((cell, column) => <td key={column}>{cell}</td>)}</tr>)}</tbody>
    </table></div>
    {notes}
  </div>
}

export default function ReviewDetail({ role, applicationId, documentId, slotKey, onBack, onSelect }: Props) {
  const draft = useReviewDraft({
    load: async () => {
      const data = await fetchReviewDetail(applicationId, role)
      if (data.program_code !== 'double_savings') throw new Error('두배적금 신청 건이 아닙니다.')
      return data
    },
    write: (decision, memo, expectedRevision) => postDecision(applicationId, decision as DecisionKey, memo, role, expectedRevision),
    errorText: reviewSaveError,
  })
  const { data: detail, memo, busy: saving, loadError: error, editor } = draft
  const [focus, setFocus] = useState<{ documentId: number; bbox: BBox; label: string; scoreKey: string | null } | null>(null)
  const [formNo, setFormNo] = useState<string | null>(null)

  const activeDoc = detail && formNo === null ? selectOfficerDocument(detail.documents, documentId, slotKey) : null
  const activeForm = detail?.forms.find((form) => form.form_no === formNo)
  const viewerDoc = activeForm ? { ...activeForm, file_format: 'pdf' } : activeDoc
  const selectOriginal = (id: number, slot: string) => {
    setFormNo(null)
    onSelect(id, slot)
  }
  const focusScore = (item: ScoreItemRow) => {
    if (!detail || item.source_document_id === null) return
    const doc = detail.documents.find((candidate) => candidate.document_id === item.source_document_id)
    if (!doc) return
    setFocus(item.bbox ? {
      documentId: doc.document_id, bbox: item.bbox, label: item.label, scoreKey: item.key,
    } : null)
    selectOriginal(doc.document_id, doc.slot_key)
  }
  // AI 종합의견의 확인 포인트 → 원본. 같은 서류가 이미 열려 있어도 반응이 보이도록
  // 위치가 있으면 강조하고, 없으면 원본 영역을 잠깐 표시한다.
  const [pulse, setPulse] = useState(0)
  const leftRef = useRef<HTMLElement>(null)
  const jumpToOriginal = (doc: OfficerDocument, field: string | null, label: string) => {
    const bbox = field ? doc.bboxes[field] : undefined
    setFocus(bbox ? { documentId: doc.document_id, bbox, label, scoreKey: null } : null)
    setPulse((n) => n + 1)
    leftRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    selectOriginal(doc.document_id, doc.slot_key)
  }
  const notes = activeDoc ? readingNotes(activeDoc) : null
  const fieldCaution = notes?.caution
  const readingLine = activeDoc ? readingSourceLine(activeDoc) : null
  const tiebreak = detail?.score_sheet.items?.length ? tiebreakParts(detail.score_sheet) : null
  // 담당자가 먼저 볼 사유와 그 서류. 사유 순서·우선순위는 백엔드(review_reasons)가 정한다.
  const primary = detail ? primaryReason(detail.ai.reasons) : null
  const primaryDoc = primary?.document_id != null ? detail?.documents.find((doc) => doc.document_id === primary.document_id) : undefined
  // 서류 버튼 줄: ←/→로 이전·다음 서류, Home/End로 처음·마지막 서류를 연다. 포커스도 함께 옮긴다.
  const moveTab = (event: React.KeyboardEvent<HTMLElement>) => {
    if (!detail || !detail.documents.length) return
    const docs = detail.documents
    const current = Math.max(0, docs.findIndex((doc) => doc.document_id === activeDoc?.document_id))
    const next = event.key === 'ArrowRight' ? (current + 1) % docs.length
      : event.key === 'ArrowLeft' ? (current - 1 + docs.length) % docs.length
        : event.key === 'Home' ? 0 : event.key === 'End' ? docs.length - 1 : null
    if (next === null) return
    event.preventDefault()
    selectOriginal(docs[next].document_id, docs[next].slot_key)
    event.currentTarget.querySelectorAll<HTMLButtonElement>('.review__tab')[next]?.focus()
  }

  return <div className="review">
    <header className="review__head">
      <button type="button" className="btn btn--sm" onClick={onBack}>← 신청 목록</button>
      {detail && <><strong>{detail.name}</strong><span>{detail.application_no}</span><span>{detail.region} {detail.town}</span></>}
    </header>
    {error ? <p className="officer__error" role="alert">{error} <button type="button" className="btn" onClick={() => void editor.check()}>다시 시도</button></p> : !detail ? <p role="status">서류를 불러오는 중입니다.</p> : <>
      <nav className="review__tabs" aria-label="신청 서류 (← → 키로 이동)" onKeyDown={moveTab}>
        {detail.documents.map((doc) => {
          const displayStatus = sourceReviewStatus(doc.status, doc.ocr_fallback_reason, doc.ocr_confidence)
          const status = displayStatus ? TAB_STATUS[displayStatus] : null
          const on = activeDoc?.document_id === doc.document_id
          return <button key={doc.document_id} type="button" aria-current={on ? 'true' : undefined}
            className={`review__tab review__tab--${displayStatus?.toLowerCase() ?? 'none'}${on ? ' review__tab--on' : ''}`}
            onClick={() => selectOriginal(doc.document_id, doc.slot_key)}>
            <span className={`review__tab-status review__tab-status--${displayStatus?.toLowerCase() ?? 'none'}`} aria-hidden="true">{status?.icon ?? '–'}</span>
            {doc.label}
            <span className="sr-only">({status?.label ?? '판정 없음'})</span>
          </button>
        })}
      </nav>
      {detail.forms.length > 0 && <nav className="review__tabs" aria-label="작성서식">
        <strong>작성서식</strong>
        {detail.forms.map((form) => <button key={form.form_no} type="button"
          className={`review__tab${formNo === form.form_no ? ' review__tab--on' : ''}`}
          aria-current={formNo === form.form_no ? 'true' : undefined}
          onClick={() => { setFormNo(form.form_no); setFocus(null) }}>{form.label}</button>)}
      </nav>}
      <div className="review__split">
        <section className="review__left" aria-label="신청자 원본 서류" ref={leftRef}>
          {pulse > 0 && <div key={pulse} className="review__pulse" aria-hidden="true" />}
          {viewerDoc ? <DocumentViewer doc={viewerDoc}
            highlight={activeDoc && focus?.documentId === activeDoc.document_id ? focus.bbox : null}
            highlightLabel={activeDoc && focus?.documentId === activeDoc.document_id ? focus.label : undefined} /> : <p className="empty-state">
            {slotKey ? '이 항목은 원본 서류가 없습니다. 미제출 또는 삭제 여부를 확인해 주세요.' : '확인할 서류를 선택해 주세요.'}
          </p>}
        </section>
        <section className="review__right" aria-label="판독 결과">
          <section className="panel verdict" aria-labelledby="panel-verdict">
            <div className="panel__head"><h2 id="panel-verdict"><span className="panel__step">1</span>최종 판정</h2></div>
            {detail.score_adjustment?.points && <p className="ocr-field-caution">AI 의견은 정정 전 자동 점수 기준입니다. 아래 심사표에서 담당자 정정 점수를 확인하세요.</p>}
            <AiSummaryCard key={applicationId} applicationId={applicationId} role={role}
              documents={detail.documents} finalStatus={detail.ai.final_status} evidenceReviewRequired={detail.ai.evidence_review_required}
              recommendedAction={detail.ai.recommended_action} onJump={jumpToOriginal} />
            <div className="verdict__box verdict__box--officer">
              <span className="verdict__tag">담당자 판단</span>
              <span className="verdict__value">{detail.decision.label}</span>
              <p>최종 판단은 담당자가 합니다.</p>
            </div>
            <SupplementStatus supplement={detail.supplement} policy={detail.supplement_policy} />
            {primary && <div className="verdict__primary" role="note">
              <span className="verdict__primary-tag">우선 확인</span>
              <ReasonItem reason={primary} docType={primary.doc_type}
                onOpen={primaryDoc ? () => jumpToOriginal(primaryDoc, null, primaryDoc.label) : undefined} />
            </div>}
            <details className="verdict__reasons" open={detail.ai.reasons.length > 0}>
              <summary>신청 전체 사유 {detail.ai.reasons.length}건</summary>
              {detail.ai.reasons.length ? <ul className="reasons">{groupedReasons(detail.ai.reasons).map((group, index) => {
                if (group.length > 1) return <li key={index}>
                  <strong className="reasons__title">건강보험 열람용 서류 {group.length}건</strong>{' '}
                  각 서류의 발급일과 제출용 원본을 확인해 주세요.
                  <div>{group.map(item => {
                    const doc = detail.documents.find(d => d.document_id === item.document_id)
                    return doc ? <button type="button" key={item.document_id} className="btn btn--sm reasons__open"
                      onClick={() => jumpToOriginal(doc, null, doc.label)}>{item.doc_type} 원본 보기</button>
                      : <span key={item.document_id}>{item.doc_type} </span>
                  })}</div>
                  <details className="reasons__audit"><summary>서류별 사유와 감사 기록</summary>
                    {group.map(item => <div key={item.document_id}><ReasonItem reason={item} docType={item.doc_type} /></div>)}
                  </details>
                </li>
                const [reason] = group
                const doc = reason.document_id != null ? detail.documents.find((item) => item.document_id === reason.document_id) : undefined
                return <li key={index}><ReasonItem reason={reason} docType={reason.doc_type}
                  onOpen={doc ? () => jumpToOriginal(doc, null, doc.label) : undefined} /></li>
              })}</ul> : <p className="muted">저장된 신청 전체 사유가 없습니다.</p>}
            </details>
          </section>

          <ApplicationFormPanel groups={detail.application_form} />

          {(detail.score_sheet.items?.length ?? 0) > 0 && <section className="panel" aria-labelledby="panel-score">
            <div className="panel__head"><h2 id="panel-score"><span className="panel__step">3</span>심사표<small>서식6 · 100점</small></h2></div>
            <ScoreCorrection key={`${applicationId}-${detail.revision}`} sheet={detail.score_sheet}
              adjustment={detail.score_adjustment} role={role} applicationId={applicationId}
              revision={detail.revision ?? null} disabled={saving || draft.needsCheck}
              onSaved={(rev) => { void editor.adoptOwnWrite(rev, '점수 정정을 저장했습니다.') }} />
            {tiebreak && <>
              <p className="tiebreak__label">동점자 비교 값 (우선순위 순)</p>
              <ul className="tiebreak">{tiebreak.map((part) => <li key={part}>{part}</li>)}</ul>
            </>}
            <ScoreSheet6 sheet={detail.score_sheet} points={detail.score_adjustment?.points} activeKey={focus?.scoreKey ?? null} onSelect={focusScore} />
          </section>}

          <section className="panel" aria-labelledby="panel-ocr">
            <div className="panel__head">
              <h2 id="panel-ocr"><span className="panel__step">4</span>판독 결과{activeDoc && <small>{activeDoc.label}</small>}</h2>
              {activeDoc?.status && <StatusBadge status={sourceReviewStatus(activeDoc.status, activeDoc.ocr_fallback_reason, activeDoc.ocr_confidence)!} />}
            </div>
            {activeDoc ? <>
              {readingLine && <p className="ocr-note reading-source" data-reading-source>{readingLine}</p>}
              {activeDoc.findings.length ? <ul className="reasons">{(activeDoc.finding_views ?? activeDoc.findings).map((finding, index) => <li key={index}>
                <ReasonItem reason={finding} />
                {finding.how_to_fix && <p>{plainText(finding.how_to_fix)}</p>}
                {finding.link && /^https?:\/\//.test(finding.link) && <a href={finding.link} target="_blank" rel="noreferrer">기존 안내 보기</a>}
              </li>)}</ul> : <p className="muted">이 서류에 저장된 확인 사유가 없습니다.</p>}
              {activeDoc.payment_retry_note && <p className="ocr-note" role="note">{activeDoc.payment_retry_note}</p>}
              {notes?.quality && <p className="ocr-note">{notes.quality}</p>}
              {notes?.source && <p className="ocr-note">{notes.source}</p>}
              {fieldCaution && <p className="ocr-field-caution" role="note" data-ocr-field-caution>{fieldCaution}</p>}
              {Object.entries(activeDoc.extracted).some(([key, value]) => formatField(key, value).kind !== 'hidden' && editableField(key, value))
                && <p className="field-fix__note">값이 원본과 다르면 '수정'을 눌러 고칠 수 있습니다. 고친 값은 역할·시각과 함께 기록으로 남고, 원래 판독값과 자동 판정·점수는 바뀌지 않습니다.</p>}
              <dl className="fields">{Object.entries(activeDoc.extracted).map(([key, value]) => {
                const view = formatField(key, value)
                if (view.kind === 'hidden') return null
                const label = fieldLabel(key)
                const correction = activeDoc.corrections?.[key]
                return <div key={key}>
                  <dt>{label}</dt><dd>
                    {correction ? <CorrectedValue correction={correction} originalText={view.kind === 'text' ? view.text : '표·목록 값'} /> : <FieldValue view={view} />}
                    {fieldCaution && !correction && <small className="ocr-field-tag">미확인 보조값</small>}
                    {activeDoc.bboxes[key] && <button type="button" className="btn btn--sm" onClick={() => setFocus({ documentId: activeDoc.document_id, bbox: activeDoc.bboxes[key], label, scoreKey: null })}>원본 위치</button>}
                    {editableField(key, value) && <FieldCorrectionEditor key={`${activeDoc.document_id}-${key}`}
                      applicationId={applicationId} documentId={activeDoc.document_id} field={key} label={label} raw={value}
                      correction={correction} role={role} revision={detail.revision ?? null} disabled={saving || draft.needsCheck}
                      onSaved={(previousRevision, notice) => { void editor.adoptOwnWrite(previousRevision, notice) }} />}
                  </dd>
                </div>
              })}</dl>
            </> : <p className="muted">{activeForm ? '작성서식의 입력 내용은 원본 열람 영역의 PDF에서 확인해 주세요.' : '원본 없는 항목의 기존 저장 사유는 위 신청 전체 사유에서 확인할 수 있습니다.'}</p>}
          </section>

          <section className="panel decision" aria-labelledby="panel-decision">
            <div className="panel__head">
              <h2 id="panel-decision"><span className="panel__step">5</span>담당자 처리</h2>
              <span className="muted">현재 상태: {detail.decision.label}</span>
            </div>
            <label>검토 메모<textarea value={memo} onChange={(event) => editor.edit(event.target.value)} /></label>
            <div className="decision__actions">{detail.role.actions.map((action) => <button key={action.key} type="button"
              className={BUTTON_TONE[action.tone] ?? 'btn'} disabled={saving || draft.needsCheck}
              onClick={() => { void editor.save(action.key) }}>{action.label}</button>)}</div>
            <ReviewSaveStatus editor={editor} state={draft} />
            {detail.supplement_policy?.can_request && <SupplementRequestForm key={`${applicationId}-${detail.revision}`}
              applicationId={applicationId} role={role} revision={detail.revision} policy={detail.supplement_policy}
              disabled={saving || draft.needsCheck}
              onRequested={(previousRevision) => editor.adoptOwnWrite(previousRevision, '보완 요청을 보냈습니다. 신청자 마이페이지에서 메시지 확인과 보완 제출이 가능합니다.')} />}
          </section>
        </section>
      </div>
    </>}
  </div>
}

/** 확인 사유 한 건: 분류 · 제목 · 설명. 엔진 원문은 '감사·진단'에 접어 둔다. 코드는 보이지 않는다. */
function ReasonItem({ reason, docType, onOpen }: { reason: ReasonLike; docType?: string | null; onOpen?: () => void }) {
  const view = reasonView(reason)
  return <>
    {view.category && <span className="reasons__category">{view.category}</span>}
    {view.title && <strong className="reasons__title">{view.title}</strong>}{' '}
    {view.body}{docType && <em> ({docType})</em>}
    {view.details.length > 0 && <ul className="reasons__details">{view.details.map((item) => <li key={item}>{item}</li>)}</ul>}
    {onOpen && <button type="button" className="btn btn--sm reasons__open" onClick={onOpen}>원본 보기</button>}
    {view.audit.length > 0 && <details className="reasons__audit"><summary>감사·진단 정보</summary>
      {view.audit.map((line) => <p key={line}>{line}</p>)}
    </details>}
  </>
}
