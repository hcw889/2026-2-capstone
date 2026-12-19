import type { OfficerList } from '../../api.ts'

export const SHEET_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

export function canSaveSheet(role: string): boolean {
  return role === 'city' || role === 'province'
}

type SheetList = Pick<OfficerList, 'page' | 'page_size' | 'total' | 'job_sheet_version'> & {
  role: Pick<OfficerList['role'], 'key'>
  scope: Pick<OfficerList['scope'], 'region' | 'town'>
  filters: Pick<OfficerList['filters'], 'applied'>
  rows: Pick<OfficerList['rows'][number], 'application_id' | 'revision'>[]
}

/** 서버가 실제로 적용한 목록 조건과 현재 쪽의 버전만 보낸다. */
export function sheetRequest(list: SheetList, allStatuses = false) {
  const { program, status, ai_status, submitted_from, submitted_to, sort, queue, q } = list.filters.applied
  const { supplement_status } = list.filters.applied
  return {
    ...(supplement_status ? { supplement_status } : {}),
    ...(allStatuses ? { all_statuses: true, job_sheet_version: list.job_sheet_version } : {}),
    role: list.role.key, region: list.scope.region, town: list.scope.town,
    program, status, ai_status, submitted_from, submitted_to, sort, queue, q,
    page: list.page, page_size: list.page_size, total: list.total,
    visible: list.rows.map(({ application_id, revision }) => ({ application_id, revision: revision ?? null })),
  }
}

export function sheetFileName(header: string | null): string {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header ?? '')?.[1]
  try {
    const name = decodeURIComponent(encoded ?? '')
    if (/^[가-힣a-zA-Z0-9_-]+\.xlsx$/.test(name)) return name
  } catch { /* 잘못된 응답 이름은 사용하지 않는다. */ }
  return '신청목록.xlsx'
}
