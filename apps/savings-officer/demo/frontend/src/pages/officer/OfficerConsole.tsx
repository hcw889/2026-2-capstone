import { confirmOfficerLeave, handleOfficerHistory } from './review-navigation.ts'
import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  fetchOfficerList, fetchOfficerRoles, fetchReviewDetail, isOfficerMockActive, postBulkDecision,
  ROLE_KEYS, type DecisionKey, type OfficerList, type OfficerRole, type RoleKey,
} from '../../api.ts'
import { officerPageUrl, readOfficerPage, type OfficerPage } from '../../navigation-url.ts'
import ApplicationList from './ApplicationList.tsx'
import ReviewDetail from './ReviewDetail.tsx'
import IntakeControl from './IntakeControl.tsx'
import SupplementSettings from './SupplementSettings.tsx'
import SheetExportButton from './SheetExportButton.tsx'
import ArrearsCheck from './ArrearsCheck.tsx'
import { arrearsUrl, canUseArrears, isArrearsPath } from './arrears-model.ts'
import { collectOfficerList, firstDocument } from './list-model.ts'
import { canSaveSheet } from './sheet-file.ts'
import './officer.css'

const PROGRAM_TITLE = '전북청년 함께 두배적금'
const ROLE_STORAGE = 'officer-role'

function readRole(): RoleKey {
  try {
    const saved = window.sessionStorage.getItem(ROLE_STORAGE)
    return ROLE_KEYS.includes(saved as RoleKey) ? saved as RoleKey : 'province'
  } catch { return 'province' }
}

export default function OfficerConsole() {
  const [page, setPage] = useState(() => readOfficerPage(new URL(window.location.href)))
  // 목록 보기와 적립금 납입 확인 보기(묶음 B4). 신청 상세를 연 동안에는 상세가 보인다.
  const [view, setView] = useState<'list' | 'arrears'>(() => isArrearsPath(window.location.pathname) ? 'arrears' : 'list')
  const [roles, setRoles] = useState<OfficerRole[]>([])
  const [roleKey, setRoleKey] = useState<RoleKey>(readRole)
  const [scope, setScope] = useState<{ region?: string; town?: string }>({})
  const [list, setList] = useState<OfficerList | null>(null)
  const [roleBar, setRoleBar] = useState<HTMLDivElement | null>(null)
  const [loadedKey, setLoadedKey] = useState('')
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const mock = isOfficerMockActive()

  useEffect(() => {
    const onHistory = (event: PopStateEvent) => {
      if (handleOfficerHistory(event)) return
      setPage(readOfficerPage(new URL(window.location.href)))
      setView(isArrearsPath(window.location.pathname) ? 'arrears' : 'list')
    }
    window.addEventListener('popstate', onHistory)
    return () => window.removeEventListener('popstate', onHistory)
  }, [])
  useEffect(() => {
    const url = view === 'arrears' && !mock && page.applicationId === null ? arrearsUrl(false) : officerPageUrl(page, mock)
    if (`${window.location.pathname}${window.location.search}` !== url) window.history.replaceState({ ...window.history.state, officerIndex: Number(window.history.state?.officerIndex ?? 0) }, '', url)
  }, [page, mock, view])
  useEffect(() => {
    let active = true
    fetchOfficerRoles().then((data) => { if (active) setRoles(data) }).catch(() => { /* 역할 이름은 목록 응답으로도 알 수 있다 */ })
    return () => { active = false }
  }, [])
  useEffect(() => {
    if (page.applicationId !== null || !list?.rows.some(row => row.supplement_state === 'open')) return
    const refresh = () => setReload(value => value + 1)
    window.addEventListener('focus', refresh)
    return () => window.removeEventListener('focus', refresh)
  }, [page.applicationId, list])
  const requestKey = `${roleKey}|${scope.region ?? ''}|${scope.town ?? ''}|${reload}`
  const loading = loadedKey !== requestKey
  useEffect(() => {
    let active = true
    collectOfficerList((next) => fetchOfficerList({ role: roleKey, ...scope }, next)).then((data) => {
      if (active) { setList(data); setError(''); setLoadedKey(requestKey) }
    }).catch((reason: unknown) => {
      if (active) { setError(reason instanceof Error ? reason.message : String(reason)); setLoadedKey(requestKey) }
    })
    return () => { active = false }
  }, [roleKey, scope, requestKey])

  const navigate = (next: OfficerPage) => {
    if (next.applicationId !== page.applicationId && !confirmOfficerLeave()) return
    window.history.pushState({ ...window.history.state, officerIndex: Number(window.history.state?.officerIndex ?? 0) + 1 }, '', officerPageUrl(next, mock))
    setPage(next)
    window.dispatchEvent(new Event('officer:route'))
    window.scrollTo({ top: 0 })
  }
  const switchView = (next: 'list' | 'arrears') => {
    if (next === view) return
    window.history.pushState({ ...window.history.state, officerIndex: Number(window.history.state?.officerIndex ?? 0) + 1 }, '', next === 'arrears' ? arrearsUrl(mock) : officerPageUrl({ applicationId: null, documentId: null, slotKey: null }, mock))
    setView(next)
    window.scrollTo({ top: 0 })
  }
  const switchRole = (next: RoleKey) => {
    if (next === roleKey || !confirmOfficerLeave()) return
    try { window.sessionStorage.setItem(ROLE_STORAGE, next) } catch { /* 저장 못 해도 전환은 된다 */ }
    setRoleKey(next)
    setScope({})
    setNotice('')
  }
  const bulk = async (ids: number[], decision: DecisionKey) => {
    setBusy(true)
    setNotice('')
    try {
      const { processed } = await postBulkDecision(ids, decision, `${list?.role?.name ?? ''} 일괄 처리`.trim(), roleKey, Object.fromEntries((list?.rows ?? []).filter((row) => ids.includes(row.application_id)).map((row) => [row.application_id, row.revision])))
      setNotice(`${processed}건을 처리했습니다.`)
      setReload((value) => value + 1)
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason))
    } finally { setBusy(false) }
  }

  const activeRole = list?.role?.key === roleKey ? list.role : roles.find((role) => role.key === roleKey) ?? null
  const arrearsView = view === 'arrears' && !mock
  const roleOptions = roles.length ? roles : activeRole ? [activeRole] : []

  return <main className="officer">
    <header className="officer__program">
      <h1>{PROGRAM_TITLE}</h1>
      {!mock && <div className="intake">
        <IntakeControl showSettings={page.applicationId === null} />
        {page.applicationId === null && roleKey === 'province' && <SupplementSettings />}
      </div>}
    </header>
    {mock && <p className="officer__mock">
      <strong>목업 데이터</strong> 합성 신청 건으로 채운 화면입니다. 판단 버튼은 눌리지만 브라우저 메모리에만 남고 새로고침하면 되돌아갑니다.
      주소에서 <code>?mock=1</code>을 지우면 실제 데이터만 봅니다.
    </p>}

    {page.applicationId !== null ? <ReviewDetail
      key={`${page.applicationId}:${roleKey}`}
      role={roleKey}
      applicationId={page.applicationId} documentId={page.documentId} slotKey={page.slotKey}
      onBack={() => { setReload((value) => value + 1); navigate({ applicationId: null, documentId: null, slotKey: null }) }}
      onSelect={(documentId, slotKey) => navigate({ ...page, documentId, slotKey })}
    /> : null}
    <div hidden={page.applicationId !== null} inert={page.applicationId !== null}>
      {!mock && canUseArrears(roleKey) && <nav className="officer__views" aria-label="담당자 화면 고르기">
        <button type="button" aria-pressed={!arrearsView} className={arrearsView ? 'officer__view' : 'officer__view officer__view--on'}
          onClick={() => switchView('list')}>신청 심사</button>
        <button type="button" aria-pressed={arrearsView} className={arrearsView ? 'officer__view officer__view--on' : 'officer__view'}
          onClick={() => switchView('arrears')}>적립금 납입 확인</button>
      </nav>}
      <div className="officer__role-bar" ref={setRoleBar}>
        <div className="officer__roles" role="group" aria-label="역할 전환">
          {roleOptions.map((role) => <button key={role.key} type="button" aria-pressed={role.key === roleKey}
            className={role.key === roleKey ? 'officer__role officer__role--on' : 'officer__role'}
            onClick={() => switchRole(role.key as RoleKey)}>{role.name}</button>)}
        </div>
        {activeRole && <p className="officer__scope">
          <strong>{activeRole.stage ?? activeRole.name}</strong>{activeRole.scope && <> · 보이는 범위: {activeRole.scope}</>}
          {list?.scope?.region && activeRole.requires_region && !arrearsView && <> · {list.scope.region}{activeRole.requires_town && list.scope.town ? ` ${list.scope.town}` : ''}</>}
        </p>}
      </div>
      {arrearsView ? <ArrearsCheck key={roleKey} role={roleKey} regions={list?.scope?.regions ?? []}
        defaultRegion={list?.scope?.region || undefined} onBack={() => switchView('list')} /> : <>
      <p className="officer__desc">{activeRole?.notes?.length ? activeRole.notes.join(' ') : '두배적금 신청 서류와 심사표 점수를 확인합니다.'}</p>

      {error ? <p className="officer__error" role="alert">
        {error} <button type="button" className="alist__link" onClick={() => setReload((value) => value + 1)}>다시 시도</button>
      </p> : list === null ? <p className="officer__loading" role="status">신청 목록을 불러오는 중입니다.</p> : <div aria-busy={loading || undefined} className={loading ? 'officer__list officer__list--loading' : 'officer__list'}>
        <ApplicationList
          key={roleKey}
          rows={list.rows}
          renderListAction={shown => roleBar && !mock && canSaveSheet(roleKey) && createPortal(
            <SheetExportButton query={{ role: roleKey, region: list.scope?.region, town: list.scope?.town }}
              shown={shown} disabled={loading || busy} />, roleBar,
          )}
          role={activeRole}
          scope={list.scope ?? null}
          busy={busy}
          notice={notice}
          onScope={(next) => setScope(next)}
          onBulk={bulk}
          loadReasons={(id) => fetchReviewDetail(id, roleKey)}
          onOpen={(row) => {
            const doc = firstDocument(row)
            navigate({ applicationId: row.application_id, documentId: doc?.documentId ?? null, slotKey: doc?.slotKey ?? null })
          }}
        />
      </div>}
      </>}
    </div>
  </main>
}
