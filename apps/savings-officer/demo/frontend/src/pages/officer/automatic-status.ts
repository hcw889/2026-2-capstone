import type { DocStatus } from '../../api.ts'

/** 자동 심사 표시 전용. 담당자의 결정, 심사 데이터, 대기열 계산은 원래 값을 사용한다. */
export function automaticStatus(status: DocStatus | null | undefined) {
  if (!status) return { label: '미심사', tone: 'none', icon: '–' }
  if (status === 'PASS') return { label: '적합', tone: 'pass', icon: '✓' }
  return { label: '확인 필요', tone: 'needs_review', icon: '?' }
}
