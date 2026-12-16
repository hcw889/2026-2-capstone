/**
 * 마이페이지 '서류 다시 올리기'(묶음 A4)의 판단만 모은 곳. 화면은 MyPage.tsx의 ResubmitForm.
 *
 * 서버(`/status`의 `resubmission`)가 열어 줄 때만 쓴다: 센터 관리자가 켠 신청 기간이 진행 중이고, 담당자 판단 전이며,
 * 보완 요청이 없을 때. 새로 올린 서류가 그 칸의 최종 제출 서류가 되고 이전 서류는 지워진다.
 */

import type { DocRequirementRow, UploadedDocument } from '../../api.ts'
import { fileExtension, ACCEPTED_EXTENSIONS, PRECHECK_MESSAGES } from '../../lib/file-precheck.ts'
import { formatDateTime } from '../../lib/format.ts'

export interface Resubmission {
  open: boolean
  ends_at: string | null
}

export function resubmissionOpen(value: Resubmission | null | undefined): boolean {
  return value?.open === true
}

/** "2027년 1월 5일 18:00까지 다시 올릴 수 있습니다." 마감 시각이 없으면 빈 문자열. */
export function deadlineText(endsAt: string | null | undefined): string {
  return endsAt ? `${formatDateTime(endsAt)}까지 다시 올릴 수 있습니다.` : ''
}

/** 다시 올릴 수 있는 칸: 직접 올리는 칸 가운데 이미 서류가 있는 칸. 체크리스트 순서를 따른다. */
export function resubmitSlots(checklist: DocRequirementRow[]): Map<string, DocRequirementRow> {
  return new Map(checklist.filter((row) => row.upload && row.documents.length > 0).map((row) => [row.slot_key, row]))
}

/** 보내기 전에 화면에서 막는 파일. 문제없으면 빈 문자열. 암호 PDF 같은 나머지는 서버가 알려 준다. */
export function pickProblem(file: Pick<File, 'name' | 'size'>): string {
  const extension = fileExtension(file.name)
  if (extension === 'heic' || extension === 'heif') return PRECHECK_MESSAGES.heic
  if (!(ACCEPTED_EXTENSIONS as readonly string[]).includes(extension)) return PRECHECK_MESSAGES.format
  if (file.size === 0) return PRECHECK_MESSAGES.empty
  return ''
}

/**
 * 응답을 놓친 업로드(시간 초과·통신 끊김)가 실제로 저장됐는지: 그 칸의 서류 번호가 바뀌었으면 저장된 것이다.
 * 서버는 교체할 때 반드시 새 번호를 준다(api/documents.py `_replace_existing`).
 */
export function landedDocument(beforeId: number, documents: UploadedDocument[], slotKey: string): UploadedDocument | null {
  return documents.find((doc) => doc.slot_key === slotKey && doc.document_id !== beforeId) ?? null
}

export type SendPhase = 'sending' | 'reading'

export function progressText(phase: SendPhase, sent: number, total: number): string {
  if (phase === 'reading') return '서류를 확인하고 있습니다…'
  const percent = total > 0 ? Math.min(100, Math.floor((sent / total) * 100)) : 0
  return `올리는 중 ${percent}%`
}

export const REPLACE_WARNING = '올리면 지금 서류는 지워지고, 새 서류가 최종 제출 서류가 됩니다. 되돌릴 수 없습니다.'
