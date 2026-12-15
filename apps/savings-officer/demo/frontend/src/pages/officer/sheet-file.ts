import type { RoleKey } from '../../api.ts'

/**
 * 담당자 신청 목록 표(xlsx, 묶음 B3)의 화면 규칙. 서버(api/officer_export.py)와 같은 역할만 버튼을 보인다.
 * 역할은 화면 범위일 뿐 계정별 권한이 아니다. 서버가 다시 확인한다(읍·면·동 403).
 */
export const SHEET_ROLES: readonly RoleKey[] = ['city', 'province']
export const DEFAULT_SHEET_NAME = '두배적금_신청목록.xlsx'

export function canSaveSheet(role: RoleKey): boolean {
  return SHEET_ROLES.includes(role)
}

/** 응답 헤더의 `filename*=UTF-8''…`에서 파일 이름을 읽는다. 없거나 잘못되면 기본 이름. 경로 문자는 지운다. */
export function sheetFileName(header: string | null | undefined): string {
  const match = /filename\*=UTF-8''([^;]+)/i.exec(header ?? '')
  if (!match) return DEFAULT_SHEET_NAME
  try {
    const name = decodeURIComponent(match[1].trim()).replace(/[\\/:*?"<>|]/g, '_').trim()
    return name.toLowerCase().endsWith('.xlsx') ? name : DEFAULT_SHEET_NAME
  } catch {
    return DEFAULT_SHEET_NAME
  }
}
