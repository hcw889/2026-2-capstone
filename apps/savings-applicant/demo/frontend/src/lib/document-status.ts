/**
 * 신청자 서류 상태 표시 (#23, 11-27).
 *
 * 신청자 공개 상태는 파일 수신(UPLOADED)과 확정 부적합(REUPLOAD_REQUIRED) 둘뿐이다.
 * 담당자 확인 필요 여부와 자동 판독값은 서버가 보내지 않는다. UPLOADED는 적합 판정이 아니다.
 */
import type { DocStatus } from '../api.ts'
import type { IconName } from '../components/Icon.tsx'

export interface DocumentStatusPresentation {
  label: string
  icon: IconName
  /** 배지 클래스. UPLOADED는 공용 `.status-badge` 기본(회색 중립)만 쓴다. */
  className: string
}

export const APPLICANT_DOCUMENT_STATUS = {
  UPLOADED: { label: '업로드됨', icon: 'file', className: 'status-badge' },
  REUPLOAD_REQUIRED: { label: '다시 올려 주세요', icon: 'refresh', className: 'status-badge status-badge--reupload_required' },
} satisfies Record<DocStatus, DocumentStatusPresentation>

/** 화면 읽기 프로그램에 알리는 업로드 결과. */
export function uploadAnnouncement(label: string, status: DocStatus | null): string {
  return status === 'REUPLOAD_REQUIRED' ? `${label} 다시 올려야 합니다. 안내를 확인해 주세요.` : `${label} 업로드됨`
}
