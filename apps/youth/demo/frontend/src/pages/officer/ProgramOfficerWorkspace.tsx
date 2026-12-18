import { confirmOfficerLeave } from './review-navigation.ts'
import { useCallback, useId, useRef, useState, type KeyboardEvent } from 'react'
import { fetchOfficerPosting, type OfficerPosting } from '../../api.ts'
import { routeUrl } from '../../navigation-url.ts'
import GenericApplicationList from './GenericApplicationList.tsx'
import GenericReviewDetail from './GenericReviewDetail.tsx'
import RejectApplication from './RejectApplication.tsx'
import { decideGeneric, fetchGenericReview } from '../../generic-officer-api.ts'
import BuiltinProgramSettings from './BuiltinProgramSettings.tsx'
import ProgramPreviewEditor from './ProgramPreviewEditor.tsx'
import { OfficerDrawer } from './OfficerModern.tsx'
import { officerLabel } from './officer-modern-model.ts'
import { programTab, programTabs, type OfficerTab } from './officer-shell-context.ts'
import './program-officer-workspace.css'
import './program-modern-workspace.css'

export function ProgramHeading({ posting }: { posting: OfficerPosting }) {
  return <header className="officer__program">
    <h1>{posting.title}</h1>
    <span className={posting.builtin && posting.phase === 'open' ? 'om-chip om-chip--success' : 'om-chip'}>
      {posting.builtin ? posting.phase_label : officerLabel(posting.status)}
    </span>
  </header>
}

export default function ProgramOfficerWorkspace({ posting, onBack }: {
  posting: OfficerPosting; onBack: () => void
}) {
  const base = `/officer/programs/${posting.id}`
  const [savedInfo, setInfo] = useState<OfficerPosting | null>(null)
  const info = savedInfo ?? posting
  const availableTabs = programTabs(posting.builtin)
  const [tab, setTab] = useState(() => programTab(posting.builtin, new URLSearchParams(window.location.search).get('tab')))
  const [application, setApplication] = useState<number | null>(() => { const match = /\/applications\/([1-9]\d*)(?:\/reject)?\/?$/.exec(window.location.pathname); return match ? Number(match[1]) : null })
  const [rejecting, setRejecting] = useState(() => /\/applications\/[1-9]\d*\/reject\/?$/.test(window.location.pathname))
  const id = useId()
  const tabs = useRef<Partial<Record<OfficerTab, HTMLButtonElement | null>>>({})
  const [infoError, setInfoError] = useState('')
  const refreshInfo = () => { setInfoError(''); void fetchOfficerPosting(posting.id).then(setInfo).catch(() => setInfoError('사업 정보를 새로 불러오지 못했습니다.')) }
  const select = (next: OfficerTab, verified = false) => {
    if (posting.builtin && next === 'applications') return
    if (!verified && !confirmOfficerLeave()) return
    setTab(next)
    setApplication(null)
    setRejecting(false)
    routeUrl(base, { tab: next })
    window.scrollTo({ top: 0 })
    if (next === 'info') refreshInfo()
  }
  const review = (id: number, reject: boolean) => { if (!confirmOfficerLeave()) return; setApplication(id); setRejecting(reject); routeUrl(`${base}/applications/${id}${reject ? '/reject' : ''}`, {}); window.scrollTo({ top: 0 }) }
  const loadSummary = useCallback(() => application ? fetchGenericReview(posting.id, application) : Promise.reject(new Error('신청 건이 없습니다.')), [posting.id, application])
  // 사업 기준 중 충족이 아닌 것도 반려 사유 후보다. 서류 사유는 반려 페이지가 따로 읽는다.
  const criterionReasons = useCallback(() => application ? fetchGenericReview(posting.id, application).then((data) => data.criteria
    .filter((item) => item.result !== 'PASS').map((item) => `${item.label}: ${item.basis || '공고문 기준을 충족하지 못했습니다.'}`)) : Promise.resolve([]), [posting.id, application])
  const tabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const at = availableTabs.findIndex(([key]) => key === tab)
    const next = event.key === 'ArrowRight' ? (at + 1) % availableTabs.length : event.key === 'ArrowLeft' ? (at + availableTabs.length - 1) % availableTabs.length : event.key === 'Home' ? 0 : event.key === 'End' ? availableTabs.length - 1 : -1
    if (next < 0) return
    event.preventDefault(); const key = availableTabs[next][0]; select(key); tabs.current[key]?.focus()
  }
  const chipTabs = <div className="om-chips om-workspace__tabs" role="tablist" aria-label="사업 작업 공간">{availableTabs.map(([key, label]) => <button ref={(element) => { tabs.current[key] = element }} type="button" role="tab" id={`${id}-${key}`} aria-selected={tab === key} aria-controls={`${id}-panel`} tabIndex={tab === key ? 0 : -1} className="om-chip" key={key} onClick={() => select(key)} onKeyDown={tabKey}>{label}</button>)}</div>
  const infoCard = <section className="om-card om-workspace__info"><h2>사업 정보</h2>
    {posting.builtin && <p className="om-subtle">신청서 심사는 취업지원패키지 전용 담당자 화면에서 진행합니다.</p>}
    {infoError && <p className="om-notice" role="alert">{infoError} <button type="button" className="om-text" onClick={refreshInfo}>다시 시도</button></p>}<dl><dt>신청 기간</dt><dd>{info.apply_start} ~ {info.apply_end}</dd><dt>상태</dt><dd>{posting.builtin ? info.phase_label : officerLabel(info.status)}</dd><dt>신청 수</dt><dd>{info.application_count}건</dd><dt>{posting.builtin ? '검토 대기' : '확인 필요'}</dt><dd>{posting.builtin ? info.pending_count : info.needs_check_count}건</dd></dl></section>
  const heading = <div className="om om-workspace program-officer-workspace__top">
    <OfficerDrawer postingId={posting.id} current={tab} onList={onBack} onTab={select} />
    <ProgramHeading posting={info} />
    {tab !== 'applications' && chipTabs}
  </div>
  const panelProps = tab === 'applications'
    ? { 'aria-label': '신청 관리' }
    : { id: `${id}-panel`, role: 'tabpanel', 'aria-labelledby': `${id}-${tab}` }

  if (posting.builtin) return <div className="program-officer-workspace">
    {heading}
    <div {...panelProps}>
      {tab === 'settings' && <BuiltinProgramSettings posting={info} onSaved={setInfo} />}
      {tab === 'info' && <div className="om om-workspace">{infoCard}</div>}
    </div>
  </div>
  if (application && rejecting) return <RejectApplication key={`${posting.id}:${application}`} applicationId={application} role="province" load={loadSummary} extraReasons={criterionReasons}
    onCancel={() => review(application, false)}
    verify={loadSummary}
    onSubmit={async (notice, memo, expectedRevision) => { await decideGeneric(posting.id, application, 'reject', memo, expectedRevision, notice) }}
    onSaved={() => select('applications', true)} />
  if (application) return <GenericReviewDetail postingId={posting.id} applicationId={application} onBack={() => select('applications')} onReject={() => review(application, true)} />
  if (tab === 'settings') return <ProgramPreviewEditor postingId={posting.id} onBack={onBack} onPostingChanged={setInfo} focusHeadingOnLoad />
  return <main className="program-officer-workspace">
    {heading}
    <div {...panelProps}>
      {tab === 'applications' ? <GenericApplicationList postingId={posting.id} onOpen={(applicationId) => review(applicationId, false)} /> : <div className="om om-workspace">{infoCard}</div>}
    </div>
  </main>
}
