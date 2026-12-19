import JobSupportSummary from './JobSupportSummary.tsx'
import SheetExportButton from './SheetExportButton.tsx'
import OfficerRoleBar from './OfficerRoleBar.tsx'
import { confirmOfficerLeave } from './review-navigation.ts'
/**
 * 담당자 콘솔 — 접수 목록 ↔ 건별 분할 심사 (P4).
 *
 * 상단의 **역할 전환 토글**이 이 화면의 축이다 (R4.5). 시행지침의 선발 절차가
 * 읍·면·동 → 시군 → 도·청년허브센터로 올라가는데, 같은 화면에서 보이는 범위와
 * 가능한 액션만 달라지는 것을 보여주면 충분하다. 로그인 후 업무 범위를 선택한다.
 *
 * 담당자 전용 주소에 역할과 심사 건 경로가 붙는다 (`/officer/city/review/9`).
 */

import { useCallback, useEffect, useRef, useState } from 'react'

import {

  OFFICER_SORTS,
  fetchOfficerList,
  fetchReviewDetail,
  postDecision,
  fetchOfficerRoles,
  postBulkDecision,
  type DecisionKey,
  type OfficerList,
  type OfficerListQuery,
  type OfficerQueue,
  type OfficerRole,
  type OfficerSort,
} from '../../api.ts'
import ApplicationList, { ApplicationListSkeleton } from './ApplicationList.tsx'
import RejectApplication from './RejectApplication.tsx'
import ReviewDetail from './ReviewDetail.tsx'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'
import { currentParams, routeUrl } from '../../navigation-url.ts'
import { OFFICER_HOME } from '../../officer-session.ts'
import { YOUTH_PROGRAM } from '../../officer-scope.ts'
import { JOB_TABS, SUPPLEMENT_FILTERS } from './list-tabs.ts'
import './officer.css'

/** 취업패키지는 처음 접수한 순서대로 검토한다. */
const DEFAULT_QUERY: OfficerListQuery = {
  role: 'province', program: YOUTH_PROGRAM, sort: 'submitted', queue: 'applied', page: 1, page_size: 20,
}
/** 주소에 그대로 싣는 목록 조건. 구분은 기본값이면 싣지 않으므로 따로 다룬다. */
const QUERY_KEYS = ['region', 'town', 'submitted_from', 'submitted_to', 'q'] as const
const SEARCH_MAX = 50

function savedQueue(params: URLSearchParams): OfficerQueue {
  const status = params.get('status') ?? params.get('o_status')
  const queue = JOB_TABS.find(key => key === params.get('queue'))
  return queue ?? (status === 'reject' ? 'rejected' : status === 'approve' ? 'selected' : 'applied')
}

function savedOfficerPage(basePath: string): {
  query: OfficerListQuery
  open: { id: number; slot: string | null; reject?: boolean } | null
} | null {
  const params = currentParams()
  // 제거된 신청 화면·사업 경로만 목록으로 보낸다. 취업패키지 상세 ID는 그대로 복원한다.
  if (window.location.pathname.startsWith('/apply')
    || /(?:double_savings|doubling_savings|double-savings)/.test(window.location.pathname)
    || (!window.location.pathname.startsWith('/officer') && params.get('mode') === 'applicant')) return null
  // 바닥 경로 뒤에 붙은 부분만 읽는다. 다른 사업의 주소면 아무것도 복원하지 않는다.
  const rest = window.location.pathname.startsWith(basePath) ? window.location.pathname.slice(basePath.length) : null
  const detailRoute = rest === null ? null : /^(?:\/(province|city|town))?(?:\/review\/([1-9]\d*)(\/reject)?)?\/?$/.exec(rest)
  const oldCriteria = rest?.startsWith('/criteria/')
  const legacy = [...QUERY_KEYS.map((key) => `o_${key}`), 'o_status', 'o_ai_status', 'o_role', 'o_page', 'o_page_size', 'o_open', 'o_slot', 'o_criteria', 'o_criteria_program'].some((key) => params.has(key))
  if (!detailRoute && !oldCriteria && !legacy) return null
  const query: OfficerListQuery = {
    ...DEFAULT_QUERY,
    role: detailRoute?.[1] || params.get('role') || params.get('o_role') || DEFAULT_QUERY.role,
  }
  for (const key of QUERY_KEYS) {
    const value = params.get(key) ?? params.get(`o_${key}`)
    if (value) query[key] = value
  }
  query.q = query.q?.trim().slice(0, SEARCH_MAX) || undefined
  query.queue = savedQueue(params)
  if (query.queue === 'supplement') {
    query.supplement_status = SUPPLEMENT_FILTERS.find(({ key }) => key === params.get('supplement_status'))?.key
  }
  const sort = params.get('sort') as OfficerSort
  if (sort !== 'importance' && OFFICER_SORTS.some((item) => item.key === sort)) query.sort = sort
  const page = Number(params.get('page') ?? params.get('o_page'))
  const pageSize = Number(params.get('page_size') ?? params.get('o_page_size'))
  if (Number.isSafeInteger(page) && page > 0) query.page = page
  if (Number.isSafeInteger(pageSize) && pageSize > 0) query.page_size = pageSize
  const openId = Number(detailRoute?.[2] ?? params.get('o_open'))
  return {
    query,
    open: Number.isSafeInteger(openId) && openId > 0 ? { id: openId, slot: params.get('slot') ?? params.get('o_slot'), reject: !!detailRoute?.[3] } : null,
  }
}

export default function OfficerConsole({ initialBase }: { initialBase: string }) {
  const [initialPage] = useState(() => savedOfficerPage(initialBase))
  const initialUrlWrite = useRef(true)
  const [roles, setRoles] = useState<OfficerRole[]>([])
  const [query, setQuery] = useState<OfficerListQuery>(initialPage?.query ?? DEFAULT_QUERY)
  const [list, setList] = useState<OfficerList | null>(null)
  /**
   * 열려 있는 심사 건. `slot`은 목록의 서류 칸을 눌러 들어왔을 때 띄울 서류다 —
   * 행을 눌러 들어오면 null이고 상세가 첫 서류를 연다.
   */
  const [open, setOpen] = useState<{ id: number; slot: string | null; reject?: boolean } | null>(initialPage?.open ?? null)
  const [selected, setSelected] = useState<number[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  /** 일괄 처리 결과 한 줄. 행이 다른 구분으로 옮겨 가 사라진 이유를 알린다. */
  const [notice, setNotice] = useState('')
  /** 가장 최근에 보낸 목록 요청. 늦게 온 예전 응답이 새 목록을 덮지 않게 한다. */
  const latestRequest = useRef(0)
  const [loadedQuery, setLoadedQuery] = useState<OfficerListQuery | null>(null)
  // 새 관할 목록이 준비되면 역할, 주소, 표를 함께 바꾼다.
  const switchingRole = loadedQuery !== null && loadedQuery.role !== query.role
  const visibleQuery = switchingRole ? loadedQuery : query
  const updating = loadedQuery !== query
  const [roleError, setRoleError] = useState(false)
  const [roleAttempt, setRoleAttempt] = useState(0)
  const showListSkeleton = useDelayedFlag(!list && !error && open === null)

  useEffect(() => {
    let current = true
    fetchOfficerRoles().then((result) => {
      if (current) { setRoles(result); setRoleError(false) }
    }).catch(() => { if (current) setRoleError(true) })
    return () => { current = false }
  }, [roleAttempt])

  const reload = useCallback(() => {
    latestRequest.current += 1
    const request = latestRequest.current
    return fetchOfficerList(query)
      .then((body) => {
        if (request !== latestRequest.current) return
        // 처리한 건이 다른 구분으로 옮겨 가면 보고 있던 쪽이 없어질 수 있다. 마지막 쪽을 다시 읽는다.
        if (body.page > body.page_count) {
          setQuery((prev) => ({ ...prev, page: body.page_count }))
          return
        }
        setList(body)
        setLoadedQuery(query)
        setError('')
      })
      .catch(() => {
        if (request !== latestRequest.current) return
        setList(null)
        setLoadedQuery(null)
        setSelected([])
        setError('신청 목록을 불러오지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.')
      })
  }, [query])

  useEffect(() => { void reload() }, [reload])

  // 보완 대기 중에는 재제출을 반영한다. 일괄 처리 중 선택한 행과 버전은 유지한다.
  useEffect(() => {
    if (open || busy || selected.length) return
    let pending = false
    const refresh = async () => {
      if (pending || document.hidden) return
      pending = true
      try { await reload() } finally { pending = false }
    }
    const timer = query.queue === 'supplement' ? window.setInterval(refresh, 15000) : undefined
    window.addEventListener('focus', refresh)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refresh)
    }
  }, [open, busy, selected.length, query.queue, reload])

  useEffect(() => {
    if (switchingRole) return
    const path = open
      ? `${OFFICER_HOME}/${encodeURIComponent(query.role)}/review/${open.id}${open.reject ? '/reject' : ''}`
      : query.role === DEFAULT_QUERY.role ? OFFICER_HOME : `${OFFICER_HOME}/${encodeURIComponent(query.role)}`
    const params: Record<string, string | null> = {
      queue: !query.queue || query.queue === DEFAULT_QUERY.queue ? null : query.queue,
      supplement_status: query.supplement_status ?? null,
      page: query.page === DEFAULT_QUERY.page ? null : String(query.page ?? 1),
      page_size: query.page_size === DEFAULT_QUERY.page_size ? null : String(query.page_size ?? 20),
      sort: !query.sort || query.sort === DEFAULT_QUERY.sort ? null : String(query.sort),
      status: query.status === 'reject' ? 'reject' : null,
      slot: open?.slot ?? null,
    }
    for (const key of QUERY_KEYS) params[key] = query[key] ?? null
    routeUrl(path, params, initialUrlWrite.current)
    initialUrlWrite.current = false
  }, [query, open, switchingRole])

  const patch = (next: Partial<OfficerListQuery>) => {
    setQuery((prev) => {
      const updated = { ...prev, ...next, program: YOUTH_PROGRAM }
      if (updated.queue !== 'supplement') delete updated.supplement_status
      return updated
    })
    setSelected([])
    setNotice('')
  }

  /** 역할을 바꾸면 관할 선택은 백엔드가 다시 정해준다 — 여기서는 비워 보낸다. */
  const switchRole = (role: string) => {
    if (!confirmOfficerLeave()) return
    setOpen(null)
    setQuery({ ...DEFAULT_QUERY, role })
    setSelected([])
    setNotice('')
  }

  /** 고른 건을 한 번에 처리한다. 끝나면(성공이든 실패든) 돌아오는 약속을 낸다. */
  const bulk = (decision: DecisionKey): Promise<void> => {
    if (!list || selected.length === 0) return Promise.resolve()
    setBusy(true)
    setNotice('')
    return postBulkDecision({
      role: list.role.key,
      decision,
      memo: `${list.role.name} 일괄 처리`,
      application_ids: selected,
      expected_revisions: Object.fromEntries(list.rows.filter((row) => selected.includes(row.application_id)).map((row) => [row.application_id, row.revision])),
    })
      .then(({ processed }) => {
        setSelected([])
        setNotice(`${processed}건의 처리 상태를 바꿨습니다.`)
        return reload()
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false))
  }

  const activeRole = list?.role ?? roles.find((r) => r.key === visibleQuery.role) ?? null
  const openId = open?.id
  const loadSummary = useCallback(() => openId ? fetchReviewDetail(openId, query.role) : Promise.reject(new Error('신청 건이 없습니다.')), [openId, query.role])

  return (
    <div className="officer" data-updating={updating && !!list || undefined}>
      <header className="officer__head officer__head--job" hidden={open !== null}>
        <h2 className="officer__title">청년 취업지원패키지 신청 목록</h2>
        {open === null && (
          <OfficerRoleBar roles={roles} current={visibleQuery.role} active={activeRole} disabled={busy || switchingRole} onChange={switchRole}>
            {list && (
              <SheetExportButton key={JSON.stringify(loadedQuery)} list={list} disabled={busy || updating || !!error} />
            )}
          </OfficerRoleBar>
        )}
      </header>

      {roleError && <p className="officer__error" role="alert">
        담당자 역할을 불러오지 못했습니다. <button type="button" className="alist__link" onClick={() => setRoleAttempt((n) => n + 1)}>다시 시도</button>
      </p>}
      {error && <p className="officer__error" role="alert">{error}{' '}
        {!list && <button type="button" className="alist__link" onClick={() => { setError(''); void reload() }}>다시 시도</button>}
      </p>}

      {!open && list?.first_come?.budget && <JobSupportSummary summary={list.first_come} />}
      {open?.reject ? (
        <RejectApplication manual
          key={`reject:${open.id}`}
          applicationId={open.id}
          role={query.role}
          load={loadSummary}
          onCancel={() => { if (confirmOfficerLeave()) setOpen({ id: open.id, slot: open.slot }) }}
          onSubmit={async (notice, memo, expectedRevision) => {
            await postDecision(open.id, { role: query.role, decision: 'reject', memo, notice, expected_revision: expectedRevision })
          }}
          verify={loadSummary}
          onSaved={() => {
            setOpen(null)
            setNotice('반려했습니다. 반려 구분에서 확인할 수 있습니다.')
            void reload()
          }}
        />
      ) : open !== null ? (
        <ReviewDetail
          // 같은 건의 다른 서류로 다시 들어올 때 초기 탭 선택이 확실히 다시 돌게
          // 하는 값싼 보험이다.
          key={`${open.id}:${open.slot ?? ''}`}
          applicationId={open.id}
          role={query.role}
          initialSlotKey={open.slot}
          onBack={() => { if (confirmOfficerLeave()) { setOpen(null); void reload() } }}
          onReject={() => { if (confirmOfficerLeave()) setOpen({ id: open.id, slot: open.slot, reject: true }) }}
          onDecided={reload}
          onReopened={() => patch({ queue: 'applied', status: undefined, page: 1 })}
        />
      ) : list ? (
        <ApplicationList
          key={visibleQuery.role}
          list={list}
          query={visibleQuery}
          switchingRole={switchingRole}
          onQuery={patch}
          onOpen={(id, slot) => setOpen({ id, slot: slot ?? null })}
          selected={selected}
          onSelect={(ids) => {
            setSelected(ids)
            setNotice('')
          }}
          onBulk={bulk}
          busy={busy || updating}
          notice={notice}
        />
      ) : showListSkeleton ? (
        <ApplicationListSkeleton />
      ) : null}
    </div>
  )
}
