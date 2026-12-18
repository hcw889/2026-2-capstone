import type { DocStatus, OfficerDocument } from '../../api.ts'

/** 자동 심사 표시 전용. 담당자의 결정, 심사 데이터, 대기열 계산은 원래 값을 사용한다. */
export function automaticStatus(status: DocStatus | null | undefined) {
  if (!status) return { label: '미심사', tone: 'none', icon: '–' }
  if (status === 'PASS') return { label: '적합', tone: 'pass', icon: '✓' }
  return { label: '확인 필요', tone: 'needs_review', icon: '?' }
}

/** 명시된 미충족 사유만 요약한다. OCR 확인 보류 문구를 미충족 근거로 쓰지 않는다. */
export function unmetDocuments(documents: Pick<OfficerDocument, 'label' | 'status' | 'findings' | 'finding_views'>[]): string[] {
  return documents.filter((doc) => doc.status === 'FAIL').map((doc) => {
    const reason = doc.finding_views?.find((item) => item.severity === 'FAIL')
    const text = reason?.title || reason?.explanation || doc.findings.find((item) => item.severity === 'FAIL')?.message
    return text ? `${doc.label} — ${text}` : doc.label
  })
}
