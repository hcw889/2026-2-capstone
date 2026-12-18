import SheetExportButton from './SheetExportButton.tsx'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  OFFICER_QUEUES, fetchOfficerList, fetchOfficerRoles, postBulkDecision,
  type DecisionKey, type OfficerList, type OfficerListQuery, type OfficerRole,
} from '../../api.ts'
import { bulkActionsFor } from './bulk-actions.ts'
import ApplicationList from './ApplicationList.tsx'
import OfficerRoleBar from './OfficerRoleBar.tsx'

export default function GenericApplicationList({ postingId, onOpen = () => undefined }: { postingId: number; onOpen?: (id: number) => void }) {
  const [query, setQuery] = useState<OfficerListQuery>({ role: 'province', program: `posting_${postingId}`, sort: 'importance', queue: 'needs_check', page: 1, page_size: 20 })
  const [list, setList] = useState<OfficerList | null>(null)
  const [roles, setRoles] = useState<OfficerRole[]>([])
  const [rolesError, setRolesError] = useState('')
  const [rolesAttempt, setRolesAttempt] = useState(0)
  const [selected, setSelected] = useState<number[]>([])
  const [busy, setBusy] = useState(false)
  const [loadedQuery, setLoadedQuery] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [memo, setMemo] = useState('')
  const request = useRef(0)
  useEffect(() => {
    let current = true
    fetchOfficerRoles().then((next) => { if (current) { setRoles(next); setRolesError('') } }).catch(() => { if (current) setRolesError('담당 역할을 불러오지 못했습니다.') })
    return () => { current = false }
  }, [rolesAttempt])
  const queryKey = JSON.stringify(query)
  const loading = loadedQuery !== queryKey
  const reload = useCallback(() => {
    const version = ++request.current
    return fetchOfficerList(query).then((next) => {
      if (version !== request.current) return
      if (next.page > Math.max(1, next.page_count)) { setQuery((current) => ({ ...current, page: Math.max(1, next.page_count) })); return }
      setList(next); setError('')
    }).catch(() => {
      if (version !== request.current) return
      setList(null)
      setSelected([])
      setError('신청 목록을 불러오지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.')
    }).finally(() => { if (version === request.current) setLoadedQuery(queryKey) })
  }, [query, queryKey])
  useEffect(() => { void reload(); return () => { request.current += 1 } }, [reload])
  const queue = query.queue || 'needs_check'
  const shownQueue = OFFICER_QUEUES.find((key) => key === list?.filters.applied.queue) || queue
  const blocked = busy || loading
  const change = (patch: Partial<OfficerListQuery>) => {
    setQuery((current) => ({ ...current, ...patch, program: `posting_${postingId}` }))
    setSelected([])
    setNotice('')
    setMemo('')
    if (patch.role) setList(null)
  }
  const bulk = async (decision: DecisionKey) => {
    if (blocked || !selected.length || !list?.role.can_bulk || !bulkActionsFor(shownQueue, list.role.actions).some((action) => action.key === decision)) return
    if (decision !== 'approve' && !memo.trim()) { setError('일괄 보류·반려 사유를 입력해 주세요.'); return }
    setBusy(true); setError(''); setNotice('')
    try { const result = await postBulkDecision({ role: query.role, decision, memo: memo.trim(), application_ids: selected, expected_revisions: Object.fromEntries(list.rows.filter((row) => selected.includes(row.application_id)).map((row) => [row.application_id, row.revision])) }); setSelected([]); setMemo(''); setNotice(`${result.processed}건을 처리했습니다.`); await reload() }
    catch (problem: unknown) { setError(problem instanceof Error ? problem.message : '처리하지 못했습니다.') }
    finally { setBusy(false) }
  }
  const role = list?.role ?? roles.find((item) => item.key === query.role)
  const active = role && { ...role, stage: '신청 서류 검토', notes: ['이 공고의 심사 기준과 제출 서류를 확인합니다.'] }
  return <section className="officer" aria-label="사업 신청 목록">
    <header className="officer__head">
      <OfficerRoleBar roles={roles} current={query.role} active={active} disabled={blocked}
        onChange={(role) => change({ role, region: undefined, town: undefined, page: 1 })}>
        {list && !loading && list.filters.applied.program === query.program && (
          <SheetExportButton key={queryKey} list={list} disabled={blocked || !!error} />
        )}
      </OfficerRoleBar>
    </header>
    {(error || rolesError) && (
      <p className="officer__error" role="alert">
        {error || rolesError}{' '}
        <button type="button" className="alist__link" disabled={blocked}
          onClick={() => { setRolesAttempt((value) => value + 1); setLoadedQuery(''); void reload() }}>
          다시 시도
        </button>
      </p>
    )}
    {!list && !error && <p role="status">신청 목록을 불러오는 중입니다.</p>}
    {list && (
      <ApplicationList
        key={list.role.key}
        list={list}
        query={query}
        onQuery={change}
        onOpen={onOpen}
        selected={selected}
        onSelect={setSelected}
        onBulk={bulk}
        showAllReasons
        bulkMemo={{ value: memo, onChange: setMemo }}
        busy={blocked}
        notice={notice}
      />
    )}
  </section>
}
