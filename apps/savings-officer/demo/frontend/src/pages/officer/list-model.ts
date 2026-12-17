import type { OfficerDocument, OfficerList, OfficerRow } from '../../api.ts'

/** 신청 목록의 탭. 저장값을 바꾸지 않고 화면 분류만 만든다. */
export type Queue = 'needs_review' | 'pass' | 'done' | 'rejected'

export const QUEUES: { key: Queue; label: string; empty: string }[] = [
  { key: 'needs_review', label: '확인 필요', empty: '확인이 필요한 신청이 없습니다.' },
  { key: 'pass', label: '적합', empty: '적합으로 판정된 미처리 신청이 없습니다.' },
  { key: 'done', label: '처리 완료', empty: '처리를 마친 신청이 없습니다.' },
  { key: 'rejected', label: '반려', empty: '반려한 신청이 없습니다.' },
]

/** 정렬 프리셋(버튼). 열 머리글 정렬과 같은 SortState로 풀린다. */
export type SortKey = 'importance' | 'latest' | 'oldest'

export const SORTS: { key: SortKey; label: string }[] = [
  { key: 'importance', label: '중요도순' },
  { key: 'latest', label: '최신순' },
  { key: 'oldest', label: '등록순' },
]

/** 정렬 기준. importance는 확인할 서류 수, score는 심사표 총점(담당자 화면 전용)이다. */
export type SortField = 'importance' | 'application_no' | 'name' | 'region' | 'submitted_at' | 'score' | 'status'
export type SortDirection = 'asc' | 'desc'
export interface SortState { field: SortField; direction: SortDirection }

export const SORT_PRESETS: Record<SortKey, SortState> = {
  importance: { field: 'importance', direction: 'desc' },
  latest: { field: 'submitted_at', direction: 'desc' },
  oldest: { field: 'submitted_at', direction: 'asc' },
}

/**
 * 머리글로 정렬할 수 있는 열. first는 처음 눌렀을 때의 방향이다:
 * 글자 열은 가나다·번호 순, 접수일시는 최신부터, 점수는 높은 점수부터.
 */
export const SORT_COLUMNS: { field: Exclude<SortField, 'importance'>; label: string; first: SortDirection }[] = [
  { field: 'application_no', label: '신청번호', first: 'asc' },
  { field: 'name', label: '성명', first: 'asc' },
  { field: 'region', label: '시군·읍면동', first: 'asc' },
  { field: 'submitted_at', label: '접수일시', first: 'desc' },
  { field: 'score', label: '점수', first: 'desc' },
  { field: 'status', label: '처리상태', first: 'asc' },
]

/** 같은 열을 다시 누르면 방향만 바꾸고, 다른 열은 그 열의 처음 방향으로 시작한다. */
export function nextSort(current: SortState, field: SortField): SortState {
  if (current.field === field) return { field, direction: current.direction === 'asc' ? 'desc' : 'asc' }
  const first = SORT_COLUMNS.find((column) => column.field === field)?.first ?? 'asc'
  return { field, direction: first }
}

/** 지금 정렬이 프리셋 버튼과 같으면 그 키(버튼 강조용), 아니면 null. */
export function presetOf(sort: SortState): SortKey | null {
  const hit = (Object.keys(SORT_PRESETS) as SortKey[]).find((key) =>
    SORT_PRESETS[key].field === sort.field && SORT_PRESETS[key].direction === sort.direction)
  return hit ?? null
}

export interface ListFilters {
  search: string
  /** YYYY-MM-DD. 빈 문자열이면 조건 없음. */
  from: string
  to: string
}

export const EMPTY_FILTERS: ListFilters = { search: '', from: '', to: '' }

/**
 * 담당자가 반려한 건은 반려 탭, 그 밖의 판단(선정·완비 확인·보류)이 있으면 처리 완료다.
 * 판단이 없으면 AI 판정이 적합인 건만 적합 탭에, 나머지(확인필요·부적합·미심사)는
 * 확인 필요 탭에 둔다.
 */
export function queueOf(row: OfficerRow): Queue {
  if (row.decision === 'reject') return 'rejected'
  if (row.decision) return 'done'
  return row.ai_status === 'PASS' ? 'pass' : 'needs_review'
}

/** 검색어(신청번호·성명)와 접수일 범위. 탭과 무관한 조건만 거른다. */
export function matchesFilters(row: OfficerRow, filters: ListFilters): boolean {
  const keyword = filters.search.trim().toLowerCase()
  if (keyword && !`${row.application_no} ${row.name}`.toLowerCase().includes(keyword)) return false
  const day = row.submitted_at?.slice(0, 10) ?? ''
  if (filters.from && (!day || day < filters.from)) return false
  if (filters.to && (!day || day > filters.to)) return false
  return true
}

export function queueCounts(rows: OfficerRow[]): Record<Queue, number> {
  const counts: Record<Queue, number> = { needs_review: 0, pass: 0, done: 0, rejected: 0 }
  for (const row of rows) counts[queueOf(row)] += 1
  return counts
}

/**
 * 중요도 = 담당자가 확인해야 할 서류 수. 적합이 아닌 원본(확인필요·부적합)과
 * 제출되지 않은 필수 서류를 센다. 저장된 판정은 읽기만 한다.
 */
export function importanceOf(row: OfficerRow): number {
  return (row.documents ?? []).filter((doc) => doc.status !== 'PASS' && (doc.document_id !== null || doc.required)).length
}

/** 처리상태 정렬 순서: 확인필요 → 부적합 → 미심사 → 적합 → 보류 → 승인(선정·완비 확인) → 반려. */
const STATUS_RANK: Record<string, number> = { NEEDS_REVIEW: 0, FAIL: 1, none: 2, PASS: 3, hold: 4, approve: 5, reject: 6 }

export function statusRank(row: Pick<OfficerRow, 'decision' | 'ai_status'>): number {
  if (row.decision) return STATUS_RANK[row.decision] ?? 7
  return STATUS_RANK[row.ai_status ?? 'none'] ?? STATUS_RANK.none
}

const korean = new Intl.Collator('ko', { numeric: true, sensitivity: 'base' })

/** 정렬 값. null은 값이 없는 행이라 방향과 상관없이 맨 아래로 간다. */
function sortValue(row: OfficerRow, field: SortField): string | number | null {
  switch (field) {
    case 'importance': return importanceOf(row)
    case 'application_no': return row.application_no || null
    case 'name': return row.name?.trim() || null
    case 'region': return row.region ? `${row.region} ${row.town ?? ''}`.trim() : null
    case 'submitted_at': return row.submitted_at || null
    case 'score': return typeof row.total_score === 'number' && Number.isFinite(row.total_score) ? row.total_score : null
    case 'status': return statusRank(row)
  }
}

function compareValues(a: string | number, b: string | number, field: SortField): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  // 성명·시군은 가나다순, 신청번호·접수일시(ISO)는 글자 순서가 곧 번호·시간 순서다.
  if (field === 'name' || field === 'region') return korean.compare(String(a), String(b))
  return String(a) < String(b) ? -1 : String(a) > String(b) ? 1 : 0
}

/**
 * 프리셋(중요도순·최신순·등록순)이나 열 머리글 정렬로 줄을 세운다. 원래 배열은 바꾸지 않는다.
 * - 값이 없는 줄(접수일시·점수·시군 없음)은 방향과 상관없이 맨 아래.
 * - 값이 같으면 먼저 접수한 건이 위(접수일시 없는 건은 아래), 그다음 신청번호 순.
 * 중요도순은 확인할 서류가 많은 건이 위, 같으면 먼저 접수한 건이 위다.
 */
export function sortRows(rows: OfficerRow[], sort: SortKey | SortState): OfficerRow[] {
  const state = typeof sort === 'string' ? SORT_PRESETS[sort] : sort
  const sign = state.direction === 'asc' ? 1 : -1
  const time = (row: OfficerRow) => row.submitted_at || null
  return [...rows].sort((a, b) => {
    const left = sortValue(a, state.field)
    const right = sortValue(b, state.field)
    if (left === null || right === null) {
      if (left !== right) return left === null ? 1 : -1
    } else {
      const order = compareValues(left, right, state.field) * sign
      if (order) return order
    }
    if (state.field !== 'submitted_at') {
      const [ta, tb] = [time(a), time(b)]
      if (ta !== tb) return ta === null ? 1 : tb === null ? -1 : ta < tb ? -1 : 1
    }
    return compareValues(a.application_no, b.application_no, 'application_no')
  })
}

/** 목록에서 행을 열 때 먼저 보여 줄 서류: 적합이 아닌 첫 원본, 없으면 첫 원본. */
export function firstDocument(row: OfficerRow): { documentId: number; slotKey: string } | null {
  const docs = (row.documents ?? []).filter((doc) => doc.document_id !== null)
  const pick = docs.find((doc) => doc.status !== 'PASS') ?? docs[0]
  return pick && pick.document_id !== null ? { documentId: pick.document_id, slotKey: pick.slot_key } : null
}

/** 신청 건 API의 모든 페이지를 모은다. 역할·관할 정보는 첫 페이지 값을 쓴다. */
export async function collectOfficerList(loadPage: (page: number) => Promise<OfficerList>): Promise<OfficerList> {
  const first = await loadPage(1)
  const rows = [...first.rows]
  for (let page = 2; page <= first.page_count; page += 1) {
    rows.push(...(await loadPage(page)).rows)
  }
  return { ...first, rows, page: 1, page_count: 1, total: rows.length }
}

/** 슬롯이 같은 미배정 페이지는 ID로 구별한다. 없는 항목을 다른 원본으로 대체하지 않는다. */
export function selectOfficerDocument(documents: OfficerDocument[], documentId: number | null, slotKey: string | null) {
  if (documentId !== null) return documents.find((doc) => doc.document_id === documentId) ?? null
  if (slotKey !== null) return documents.find((doc) => doc.slot_key === slotKey) ?? null
  return null
}

/**
 * 신청 목록 펼친 행의 "신청 전체" 줄 (11-27). 이미 서류 줄로 보이는 서류가 같은 코드의 사유를 저장하고 있으면
 * 되풀이하지 않는다. 저장 사유 없는 엔진 사유(예: '자동 적합 확정 안 됨')는 숨기지 않는다.
 * 사유의 document_id는 백엔드 review_reasons가 응답 때 붙인다.
 */
export function generalReasons<T extends { code?: string | null; document_id?: number | null }>(
  reasons: readonly T[],
  shownDocuments: readonly { document_id: number; findings: readonly { code?: string | null }[] }[],
): T[] {
  return reasons.filter((reason) => {
    if (reason.document_id == null) return true
    const doc = shownDocuments.find((item) => item.document_id === reason.document_id)
    return !doc || !doc.findings.some((finding) => finding.code === reason.code)
  })
}

/** 목록 처리 상태 옆 보완 칩(B1). 탭 분류와 무관하다. 요청이 없으면 null. D-n은 목록을 그린 시각 기준이다. */
export function supplementChip(row: Pick<OfficerRow, 'supplement_state' | 'supplement_deadline'>, now: Date = new Date()): { label: string; tone: string } | null {
  if (row.supplement_state === 'open') {
    const deadline = row.supplement_deadline ? Date.parse(row.supplement_deadline) : Number.NaN
    const days = Number.isFinite(deadline) ? Math.max(0, Math.ceil((deadline - now.getTime()) / 86_400_000)) : null
    return { label: days === null ? '보완 중' : `보완 D-${days}`, tone: 'needs_review' }
  }
  if (row.supplement_state === 'expired') return { label: '보완 기한 지남', tone: 'fail' }
  if (row.supplement_state === 'submitted') return { label: '보완 제출', tone: 'hold' }
  return null
}
