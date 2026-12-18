import { automaticStatus, unmetDocuments } from './automatic-status.ts'
import { useState } from 'react'
import type { DecisionKey } from '../../api.ts'
import { fetchGenericReview, saveGenericChecks, decideGeneric } from '../../generic-officer-api.ts'
import ReviewDocumentButton from './ReviewDocumentButton.tsx'
import { formatDayTime } from '../../posting-format.ts'
import DocumentViewer from './DocumentViewer.tsx'
import { OfficerDrawer } from './OfficerModern.tsx'
import { officerDestination, officerLabel } from './officer-modern-model.ts'
import { useReviewDraft } from './useReviewDraft.ts'
import { reviewSaveError } from './review-save.ts'
import ReviewSaveStatus from './ReviewSaveStatus.tsx'
import { ocrFieldCaution, ocrSourceNote, sourceReviewStatus } from './ocr-field-caution.ts'
import { fieldDisplay } from './reason-labels.ts'
import './ocr-field-caution.css'
import './generic-review.css'
import './program-modern-workspace.css'

type Props = { postingId: number; applicationId: number; onBack: () => void; onReject: () => void }
export default function GenericReviewDetail(props: Props) {
  return <GenericReviewContent key={`${props.postingId}:${props.applicationId}`} {...props} />
}
function GenericReviewContent({ postingId, applicationId, onBack, onReject }: Props) {
  const draft = useReviewDraft({
    load: () => fetchGenericReview(postingId, applicationId),
    write: (decision, memo, expectedRevision) => decideGeneric(postingId, applicationId, decision as DecisionKey, memo, expectedRevision),
    errorText: reviewSaveError,
  })
  const { data, memo, busy, loadError: error, editor } = draft
  const [active, setActive] = useState<number | null>(null)
  const document = active === null ? data?.documents[0] : data?.documents.find((item) => item.document_id === active)
  const viewerDocument = document?.page_image_url
    ? { ...document, file_url: document.page_image_url, file_format: 'png' }
    : document
  const toggle = (kind: 'document_ids' | 'checklist_ids', id: string, checked: boolean) => {
    if (!data) return
    const prior = data.checks.current ? data.checks[kind] : []
    const checks = { document_ids: data.checks.current ? data.checks.document_ids : [],
      checklist_ids: data.checks.current ? data.checks.checklist_ids : [], fingerprint: data.checks.fingerprint,
      [kind]: checked ? [...new Set([...prior, id])] : prior.filter((key) => key !== id) }
    void editor.run(() => saveGenericChecks(postingId, applicationId, checks))
  }
  const decide = (decision: DecisionKey) => {
    if (!data || busy || data.status === 'decided' || (decision === 'approve' ? !data.can_approve : !memo.trim())) return
    void editor.save(decision)
  }
  const unmet = data ? [
    ...data.criteria.filter((item) => item.result === 'FAIL').map((item) => item.label),
    ...unmetDocuments(data.documents),
  ] : []
  return <main className="program-officer-workspace generic-review">
    {error && <div className="om"><p className="om-notice" role="alert">{error} <button type="button" className="om-text" onClick={() => void editor.check()}>다시 조회</button></p></div>}
    {!data ? !error && <div className="om"><p role="status">심사 정보를 불러오는 중입니다.</p></div> : <>
      <OfficerDrawer postingId={postingId} current="applications" disabled={busy} onTab={(tab) => {
        if (tab === 'applications') onBack()
        else window.location.assign(officerDestination(`/officer/programs/${postingId}`, tab))
      }} />
      <header className="officer__program"><h1>{data.program_name}</h1></header>
      <div className="review__head">
        <button type="button" className="review__back" disabled={busy} onClick={onBack}>← 신청 목록</button>
        <strong className="review__name">{data.name}</strong>
        <span className="review__no">{data.application_no}</span>
        <span className="review__when">접수 {formatDayTime(data.submitted_at)}</span>
        <span className="review__spacer" />
        <span className="review__role">{data.role.name} 화면</span>
      </div>
      <nav className="review__tabs" aria-label="제출 서류">
        {data.documents.map((item) => (
          <ReviewDocumentButton key={item.document_id} label={item.label}
            selected={document?.document_id === item.document_id}
            status={item.slot_key === 'written' && item.document_id < 0 ? item.status
              : sourceReviewStatus(item.status, item.ocr_fallback_reason, item.ocr_confidence)}
            onSelect={() => setActive(item.document_id)} />
        ))}
      </nav>
      <div className="review__split">
      <section className="review__left" aria-label="제출 원본">
        {viewerDocument ? <DocumentViewer doc={viewerDocument} highlight={null} /> : <p>제출 서류가 없습니다.</p>}
      </section><aside className="om om-review review__right generic-review__findings" aria-label="판정과 확인">
        <div className="panel">
          <h2 className="panel__title">최종 판정</h2>
          <div className="verdict"><strong>자동 판정</strong> {automaticStatus(data.ai.final_status).label}</div>
          {unmet.length > 0 && <div className="review__unmet">
              <strong>기준 미충족 근거</strong>
              <ul>{[...new Set(unmet)].map((reason) => <li key={reason}>{reason}</li>)}</ul>
            </div>}
          <p className="review__decision"><strong>담당자 판단</strong> {data.decision.decision ? officerLabel(data.decision.decision) : '미처리'}</p>
        </div>
        <div className="panel"><h2 className="panel__title">서류별 판정과 확인</h2><p className="om-subtle">원본을 읽고 항목별로 확인해 주세요.</p>
          {data.documents.map((item) => {
            const id = item.slot_key === 'written' ? 'written' : String(item.document_id)
            const reason = item.findings[0]?.message || '제출 원본을 확인해 주세요.'
            const authoredForm = item.slot_key === 'written' && item.document_id < 0
            const caution = authoredForm ? null : ocrFieldCaution(item.ocr_fallback_reason, item.ocr_confidence)
            const status = authoredForm ? item.status : sourceReviewStatus(item.status, item.ocr_fallback_reason, item.ocr_confidence)
            return <section className="om-review__card" key={item.document_id}>
              <div className="om-review__card-head"><strong>{item.label}</strong><span className={`om-chip${status === 'PASS' ? ' om-chip--success' : ' om-chip--warning'}`}>{automaticStatus(status).label}</span></div>
              <p className="om-review__reason" title={reason}>{reason}</p>
              {(item.ocr_engine || item.findings.length > 0 || item.ocr_fallback_reason || Object.keys(item.extracted).length > 0) && <details><summary>자세히</summary><div className="om-review__details">
                {item.findings.map((finding, index) => <p key={index}>{finding.message}</p>)}
                {item.ocr_engine && <p>판독 방식: {officerLabel(item.ocr_engine, '기타 판독 방식')}</p>}
                {item.ocr_quality_note && <p>{item.ocr_quality_note}</p>}
                {caution ? <p className="ocr-field-caution" role="note" data-ocr-field-caution>{caution}</p>
                  : ocrSourceNote(item.ocr_fallback_reason) ? <p>{ocrSourceNote(item.ocr_fallback_reason)}</p>
                  : item.ocr_fallback_reason && <p>{/[가-힣]/.test(item.ocr_fallback_reason) ? item.ocr_fallback_reason : '보조 판독 경로를 사용했습니다.'}</p>}
                {Object.keys(item.extracted).length > 0 && <>
                  <button type="button" className="generic-review__doc-link" onClick={() => setActive(item.document_id)}>{item.label} 원본 보기</button>
                  <dl className="generic-review__ocr-fields" data-generic-ocr-fields aria-label={`${item.label} 판독 보조값`}>{Object.entries(item.extracted).map(([key, value]) => {
                    const shown = fieldDisplay(key, value)
                    return <div key={key}><dt>{shown.label}</dt><dd>{shown.items.join(' · ')}{caution && <small className="ocr-field-tag">미확인 보조값</small>}
                      {shown.diagnostic && <details><summary>감사·진단 정보</summary><p>저장값: <code>{shown.diagnostic}</code></p></details>}
                    </dd></div>
                  })}</dl>
                </>}
              </div></details>}
              <label className="om-review__check"><input type="checkbox" disabled={busy || draft.needsCheck || data.status === 'decided'} checked={data.checks.current && data.checks.document_ids.includes(id)} onChange={(event) => toggle('document_ids', id, event.target.checked)} />{item.label} 원본 확인함</label>
            </section>
          })}
        </div>
        <div className="panel">
          <h2 className="panel__title">이 사업의 기준</h2>{data.criteria.map((criterion) => {
            const reason = criterion.basis || (criterion.requires_check ? '공고문 기준과 제출 원본을 확인해 주세요.' : '이 기준의 자동 판정 결과입니다.')
            return <section className="om-review__card" key={criterion.id}>
              <div className="om-review__card-head"><strong>{criterion.label}</strong><span className={`om-chip${criterion.result === 'PASS' ? ' om-chip--success' : criterion.result === 'FAIL' ? ' om-chip--danger' : ' om-chip--warning'}`}>{officerLabel(criterion.result)}</span></div>
              <p className="om-review__reason" title={reason}>{reason}</p>
              <details><summary>자세히</summary><div className="om-review__details"><p>판정 방식: {criterion.type === 'checklist' ? '담당자 확인' : '자동 판정'}</p>{criterion.basis && <p>{criterion.basis}</p>}{criterion.quote && <blockquote>{criterion.quote}</blockquote>}{!!criterion.source_document_ids.length && <div className="om-chips" aria-label="근거 서류">{criterion.source_document_ids.map((id) => <button type="button" className="om-chip" key={id} onClick={() => setActive(id)}>{data.documents.find((item) => item.document_id === id)?.label || '근거 서류'}</button>)}</div>}</div></details>
              {criterion.requires_check && <label className="om-review__check"><input type="checkbox" disabled={busy || draft.needsCheck || data.status === 'decided'} checked={data.checks.current && data.checks.checklist_ids.includes(criterion.id)} onChange={(event) => toggle('checklist_ids', criterion.id, event.target.checked)} />{criterion.label} 확인함</label>}
            </section>
          })}
        </div>
        <div className="panel om-review__process"><h2 className="panel__title">담당자 처리</h2><label htmlFor="generic-review-memo">처리 사유 <span className="om-subtle">(보류 시 필수 · 반려는 다음 화면에서 씁니다)</span></label><textarea id="generic-review-memo" maxLength={2000} value={memo} disabled={busy || draft.needsCheck || data.status === 'decided'} onChange={(event) => editor.edit(event.target.value)} />
          {!!data.approval_blockers.length && <details className="om-review__blockers"><summary>선정 전 남은 확인 {data.approval_blockers.length}개</summary><ul>{data.approval_blockers.map((item) => <li key={item}>{item}</li>)}</ul></details>}
          <ReviewSaveStatus editor={editor} state={draft} /><div className="generic-review__actions"><button type="button" className="btn btn--primary" disabled={busy || draft.needsCheck || !data.can_approve || data.status === 'decided'} onClick={() => decide('approve')}>최종 선정</button><button type="button" className="btn" disabled={busy || draft.needsCheck || !memo.trim() || data.status === 'decided'} onClick={() => decide('hold')}>보류</button><button type="button" className="btn" disabled={busy || draft.needsCheck || data.status === 'decided'} onClick={onReject}>반려</button></div>
        </div>
      </aside></div>
    </>}
  </main>
}
